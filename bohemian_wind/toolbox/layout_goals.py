"""A layout for the goal the user names, or between several; how many turbines pay; and positions chosen together with quiet modes."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import land
from ..environment import modes, noise
from ..optimise import OptimiseError, drawing, search, several
from . import Param, Tool, ToolError, common, register
from .layout_search import (ACCESS, CAPS, COSTS, GOAL_NAMES, HOMES, KEEP, NONE, NOTE_FULL, NOTE_LINKS, NOTE_SEARCH, SEARCH, WHO, common_cautions, example_project, keep, named_points, side_by_side, spread_note,
                            starts_table, study, write_points)
from .parcels import PARCELS, RENT_ON, SETBACKS, TERMS, WORDS, load, record_cautions
from .review import PROJECT

LAND = [Param("parcels", "Land parcels", "file", help="Optional: turbines then stand only on land that takes part. " + PARCELS.help), WHO,
        Param("out", "Owners or parcels taken out", "text", advanced=True, help="Names as in the file, with ';' between them."), TERMS, WORDS, *SETBACKS, RENT_ON]


def _clear(path, distance: float):
    """[place]: metres short of the distance wanted from every feature of a file (points, lines, areas)."""
    feats = common.features(path)

    def near(site):
        to_xy = site.grid.to_xy
        segs, dots, areas = [], [], []
        for f in feats:
            if f.kind == "point":
                dots.append([float(v) for v in to_xy(*f.coords[0])])
                continue
            for ring in f.coords if f.kind == "polygon" else [f.coords]:
                q = np.column_stack(to_xy([c[0] for c in ring], [c[1] for c in ring]))
                segs.append(np.column_stack([q[:-1], q[1:]]))
                if f.kind == "polygon":
                    segs.append(np.r_[q[-1], q[0]][None])
            if f.kind == "polygon":
                areas.append(land.Parcel(f.name or "area", "", parts=[f.coords]))

        def short(x, y):
            d2 = land._seg_dist2(np.asarray(x, dtype=float), np.asarray(y, dtype=float), np.vstack(segs)) if segs else np.full(len(x), np.inf)      # noqa: SLF001
            for a, b in dots:
                d2 = np.minimum(d2, (x - a) ** 2 + (y - b) ** 2)
            d = np.sqrt(d2)
            if areas:
                d[land.Land(areas, to_xy).hosts(x, y) >= 0] = 0.0
            return np.maximum(distance - d, 0.0)
        return short
    return near


def _prepare(a: dict, goal="net") -> tuple:
    """(study, who takes part, the number of turbines, the parcels)."""
    P = load(a) if a.get("parcels") else None
    clear = None
    if a.get("clear_file"):
        clear = _clear(a["clear_file"], float(a["clear_m"]))
    S = study({**a, "_goal": goal}, P, clear)
    try:
        take = land.taking_part(P, a["taking_part"], land.names(a.get("out"))) if P else None
    except land.LandError as e:
        raise ToolError(str(e)) from e
    return S, take, P


def _stay(S, text) -> list:
    if str(text or "").strip().lower() == "all":
        return list(range(len(S.ids)))
    out = []
    for n in land.names(str(text or "").replace(",", ";")):
        if n not in S.ids:
            raise ToolError(f"The layout has no turbine {n!r}. It has: {', '.join(S.ids)}.")
        out.append(S.ids.index(n))
    return out


def _begin(S, p, where) -> list | None:
    b = [where[i] for i in range(len(S.ids)) if where[i] is not None]
    return [b] if b and len(b) <= p.rules.n and not p.broken(b) else None


def _allowed(S, take):
    m = np.zeros(S.site.grid.shape, bool)
    ok = S.field.allowed(take)[:S.nc] if S.land else np.ones(S.nc, bool)
    m[S.site.grid.index(S.cx[ok], S.cy[ok])] = True
    return m


def _plain(f: dict) -> dict:
    return {k: v for k, v in f.items() if k not in ("x", "y", "host", "net_mwh", "lines", "names", "trace")}


# ---------- one goal, or several ----------

def run_goal(a: dict, out: Path, log) -> dict:
    goals = list(dict.fromkeys(GOAL_NAMES[g] for g in (a["goal"], a["second_goal"], a["third_goal"]) if g != NONE))
    if "places" in goals and not a.get("clear_file"):
        raise ToolError("The goal 'Farthest from the places to keep clear of' needs a file of those places.")
    S, take, P = _prepare(a, goals[0])
    if {"cost", "value"} & set(goals) and S.site.costs is None:
        raise ToolError("To search by cost, enter your costs first (at least the capital cost per MW). The program holds no price list.")
    if "value" in goals and a.get("tariff_per_mwh") is None:
        raise ToolError("The net present value needs the tariff per MWh.")
    S.goals = set(goals)
    stay = _stay(S, a.get("stay"))
    rated = S.site.rated_mw
    n = int(a["n_turbines"]) if a.get("n_turbines") else 300 if goals[0] == "capacity" else len(S.ids)
    if a.get("export_limit_mw") is not None:
        most = int(float(a["export_limit_mw"]) / rated + 1e-9)
        if most < 1:
            raise ToolError(f"The export limit is less than one turbine ({rated:g} MW).")
        n = min(n, most)
    free = a["number"] == "up to this many" or a["number"] == "as the goal needs" and goals[0] in ("capacity", "value")
    starts, moves = search.EFFORT[a["effort"]]
    secs, seed = float(a["seconds"]), int(a["seed"])
    try:
        p, where = S.problem(take, n, stay, 1 if free else None, goals[0])
        begin = _begin(S, p, where) if goals != ["capacity"] else None                 # for the most turbines, packing starts afresh
        today = S.today(take)
        if len(goals) == 1:
            r = search.run(p, starts, moves, seed, secs, begin, log)
            answers = {"The layout found": S._answer(r, take, p)}      # noqa: SLF001
            front = None
        else:
            front = several.front(p, goals, points=4, starts=2, moves=min(moves, 5000), seed=seed, seconds=secs, begin=begin, log=log)
            answers = {}
            for k, f in enumerate(front):
                g = S.figures(f["x"], f["y"], take, f["full"])
                g.update(names=S.named(f["x"], f["y"]), breaks=p.broken(f["idx"]), found=f["from"])
                answers[f"Layout {chr(65 + k)}"] = g
    except OptimiseError as e:
        raise ToolError(str(e)) from e
    heads, cols = ["Today"] + list(answers), [today] + list(answers.values())
    show, plain = side_by_side(S, heads, cols)

    def extra(label, fn, digits):
        v = [fn(np.asarray(f["x"]), np.asarray(f["y"])) for f in cols]
        show.append([label] + [f"{q:,.{digits}f}" for q in v])
        plain.append([label] + v)
    if "homes" in goals and S.site.homes:
        N = noise.propagation
        near = [h for h in S.site.homes if np.min(np.hypot(h["x"] - S.tx, h["y"] - S.ty)) < 5000.0]
        extra("The noise at all homes within 5 km added up, dB(A)", lambda x, y: 10 * np.log10((10 ** ((S.site.noise["lw"] + N(S.site.ground, [{"x": float(u), "y": float(v)} for u, v in zip(x, y)], near, S.site.turbine.hub_m)) / 10)).sum()) if near else 0.0, 1)
    if a.get("clear_file"):
        short = _clear(a["clear_file"], float(a["clear_m"]))(S.site)
        extra(f"Turbines nearer than {float(a['clear_m']):g} m to a place to keep clear of", lambda x, y: float((short(x, y) > 0).sum()), 0)
    tables = [{"title": "Side by side", "head": ["Figure"] + heads, "rows": show, "note": "In brackets: the difference to today."
               + ("" if front is None else " None of the layouts is better than another on every goal: which one to take is your decision.")}]
    if front is not None:
        tables.append({"title": "Between the goals", "head": ["Layout"] + [f"{search.MEASURED[g]}, {search.GOALS[g][1] or S.site.costs.currency}" for g in goals] + ["Turbines", "How it was found"],
                       "rows": [[h] + [f"{f[g]:,.1f}" for g in goals] + [len(f["idx"]), f["from"]] for h, f in zip(answers, front)],
                       "note": "Roads here are the straight tree the search uses; the table above has them over the ground."})
    if P:
        by = {}
        for h, f in answers.items():
            for i in f["host"]:
                by.setdefault(P[i].owner if i >= 0 else "on no parcel", {}).setdefault(h, 0)
                by[P[i].owner if i >= 0 else "on no parcel"][h] += 1
        tables.append({"title": "Turbines on each owner's land", "head": ["Owner"] + list(answers), "rows": [[o] + [v.get(h, 0) for h in answers] for o, v in sorted(by.items())]})
    st = starts_table(answers)
    if st:
        tables.append(st)
    common.write_csv(out / "side_by_side.csv", ["figure"] + heads, plain)
    files, images, kept, pos = [{"file": "side_by_side.csv", "what": "The figures, plain"}], [], [], {}
    old = [(i, x, y) for i, x, y in zip(S.ids, S.tx, S.ty)]
    for h, f in answers.items():
        stem = h.lower().replace(" ", "_").replace("the_", "")
        pts = named_points(S, f)
        pos[h] = [{k: q[k] for k in ("id", "lat", "lon", "moved_m", "parcel", "owner")} for q in pts]
        files += write_points(out, stem, pts, h)
        drawing.layout_map(out / f"{stem}.png", S.site, h, f"{f['turbines']} turbines, {f['net_gwh']:.1f} GWh a year", S.land, take, old, [(q["id"], q["x"], q["y"]) for q in pts], f["lines"], _allowed(S, take))
        images.append({"file": f"{stem}.png", "alt": f"Map: {h.lower()} and today's positions"})
        if a["keep_drafts"]:
            kept.append(keep(S, h if h != "The layout found" else f"Search for {a['goal'].lower()}"[:40], pts, f"looked for: {', '.join(search.GOALS[g][0].lower() for g in goals)}"))
    cautions = common_cautions(S, answers)
    first = next(iter(answers.values()))
    if front is None:
        k = 1000.0 if goals[0] in ("net", "gross") else 1.0
        drawing.curve(out / "search.png", "How the search got better", "moves tried", search.MEASURED[goals[0]] + (", GWh a year (fast model)" if k > 1 else " (as the search counts it)"),
                      [(f"start {i + 1}", [q[0] for q in t if np.isfinite(q[1])], [abs(q[1]) / k for q in t if np.isfinite(q[1])]) for i, t in enumerate(first["trace"])])
        images.append({"file": "search.png", "alt": "The best layout of each start against the moves tried"})
        spread = first["search"]["spread_pct"]
        gain = 100.0 * (first["net_gwh"] / today["net_gwh"] - 1.0)
        if goals[0] == "net" and first["turbines"] == today["turbines"] and spread is not None and abs(gain) <= spread:
            cautions.insert(0, f"The gain over today's layout ({gain:+.2f} %) is no larger than the spread between the starts ({spread:.2f} %): today's positions are as good as this search can tell.")
    else:
        unit = lambda g: search.GOALS[g][1] or S.site.costs.currency      # noqa: E731
        drawing.curve(out / "between_goals.png", "Between the goals", f"{search.MEASURED[goals[0]]}, {unit(goals[0])}", f"{search.MEASURED[goals[1]]}, {unit(goals[1])}",
                      [("layouts", [f[goals[0]] for f in front], [f[goals[1]] for f in front])], [(f[goals[0]], h[-1]) for h, f in zip(answers, front)])
        images.append({"file": "between_goals.png", "alt": "The first goal against the second, one point a layout"})
    if first["turbines"] < n and not free:
        cautions.append(f"Only {first['turbines']} of the {n} turbines asked for fit with these rules.")
    if not begin and goals != ["capacity"]:
        cautions.append("Today's layout breaks one of the rules set here, so the search did not start from it.")
    if P:
        cautions += record_cautions(S.land, S.site.grid.to_latlon)
    if goals[0] == "wake":
        cautions.append("The least wake loss is not the most energy: turbines are spread to calmer places to avoid each other.")
    head = (f"{first['turbines']} turbines, {first['net_gwh']:.1f} GWh a year net, wake loss {first['wake_loss_pct']:.1f} %, against {today['net_gwh']:.1f} GWh from {today['turbines']} today."
            if front is None else f"{len(front)} layouts between {' and '.join(search.GOALS[g][0].lower() for g in goals)}: from {min(f['net_gwh'] for f in answers.values()):.1f} to {max(f['net_gwh'] for f in answers.values()):.1f} GWh a year.")
    return {"headline": head, "tiles": [{"k": h, "v": f"{f['net_gwh']:.1f} GWh", "s": f"{f['turbines']} turbines, wake loss {f['wake_loss_pct']:.1f} %, {f['road_km']:.1f} km of road and cable between them"} for h, f in zip(heads, cols)],
            "tables": tables, "cautions": cautions,
            "notes": [x for x in [NOTE_SEARCH, *(spread_note(h, f) for h, f in answers.items()), "The search looks for a good layout under the rules given. It does not prove that no better one exists.", NOTE_LINKS,
                                  f"Kept as drafts: {', '.join(repr(k) for k in kept)}. Open Scenarios, or: bohemian-wind layout use FOLDER NAME." if kept else "", NOTE_FULL] if x],
            "files": files, "images": images, "data": {"today": _plain(today), "layouts": {h: _plain(f) for h, f in answers.items()}, "positions": pos, "goals": goals, "drafts": kept},
            "models_used": ["layout:annealing", "layout:fast_wakes", f"wake:{S.site.wake}"]}


# ---------- how many turbines pay ----------

def run_count(a: dict, out: Path, log) -> dict:
    S, take, P = _prepare(a)
    lo, hi, step = int(a["fewest"]), int(a["most"]), int(a["step"])
    if hi <= lo:
        raise ToolError("The most turbines must be more than the fewest.")
    counts = list(range(lo, hi + 1, step))
    if len(counts) > 40:
        raise ToolError(f"{len(counts)} layouts would be looked for: take a larger step (40 at most).")
    starts, moves = search.EFFORT[a["effort"]]
    rows, last, S.homes = [], None, a["homes_rule"]
    try:
        for n in counts:
            p, _ = S.problem(take, n)
            begin = None
            if last is not None:                                       # the layout before, and one more turbine at a time
                at = {(round(float(x), 2), round(float(y), 2)): k for k, (x, y) in enumerate(zip(p.x, p.y))}
                b = [at.get((round(float(x), 2), round(float(y), 2))) for x, y in zip(last["x"], last["y"])]
                begin = [b] if None not in b and not [w for w in p.broken(b)] else None
            r = search.run(p, starts, moves, int(a["seed"]), float(a["seconds"]) / len(counts), begin)
            k = len(r["idx"])
            if rows and k <= rows[-1]["turbines"]:
                log(f"No more than {rows[-1]['turbines']} turbines fit.")
                break
            f = S.figures(r["x"], r["y"], take, r["full"], homes=False)
            rows.append({"turbines": k, "mw": f["capacity_mw"], "net_gwh": f["net_gwh"], "wake": f["wake_loss_pct"], "road_km": f["road_km"], "cost": f["cost_per_mwh"], "value": f["value"], "stopped": r["stopped"]})
            log(f"{k} turbines: {f['net_gwh']:.1f} GWh a year, wake loss {f['wake_loss_pct']:.1f} %.")
            last = r
            if k < n:
                break
    except OptimiseError as e:
        if not rows:
            raise ToolError(str(e)) from e
        log(str(e))
    for i, q in enumerate(rows):
        b = rows[i - 1] if i else None
        q["each_more"] = (q["net_gwh"] - b["net_gwh"]) / (q["turbines"] - b["turbines"]) if b else q["net_gwh"] / q["turbines"]
        q["value_more"] = (q["value"] - b["value"]) / (q["turbines"] - b["turbines"]) if b and q["value"] is not None else None
    least = a.get("least_gwh")
    pays = None
    if least is not None:
        for q in rows:                                                    # up to the first step whose turbines fall short
            if q["each_more"] < float(least):
                break
            pays = q["turbines"]
    cur = S.site.costs.currency if S.site.costs else ""
    head = ["Turbines", "MW", "Net energy, GWh a year", "Wake loss, %", "Each turbine more adds, GWh a year", "Road and cable, km"] + ([f"Cost of energy, {cur} per MWh"] if S.site.costs else []) + ([f"Net present value, {cur}", "Each more adds"] if S.tariff is not None and S.site.costs else [])
    table = [[q["turbines"], f"{q['mw']:.1f}", f"{q['net_gwh']:.1f}", f"{q['wake']:.1f}", f"{q['each_more']:.2f}", f"{q['road_km']:.1f}"] + ([f"{q['cost']:.1f}"] if S.site.costs else [])
             + ([f"{q['value']:,.0f}", "–" if q["value_more"] is None else f"{q['value_more']:+,.0f}"] if S.tariff is not None and S.site.costs else []) for q in rows]
    common.write_csv(out / "turbines_and_energy.csv", list(rows[0]), [list(q.values()) for q in rows])
    series = [("each turbine more adds", [q["turbines"] for q in rows], [q["each_more"] for q in rows]), ("mean of all turbines", [q["turbines"] for q in rows], [q["net_gwh"] / q["turbines"] for q in rows])]
    drawing.curve(out / "turbines_and_energy.png", "What one turbine more adds", "turbines", "GWh a year", series, [(pays, f"{pays} turbines")] if pays else None)
    text = f"{rows[0]['turbines']} turbines give {rows[0]['net_gwh']:.1f} GWh a year and {rows[-1]['turbines']} give {rows[-1]['net_gwh']:.1f}; the last ones add {rows[-1]['each_more']:.1f} GWh each."
    if least is not None:
        text += f" Up to {pays} turbines, each one more adds at least {float(least):g} GWh." if pays else f" Even the first {rows[0]['turbines']} do not give {float(least):g} GWh each."
    cautions = ["The time limit cut some of the searches short: allow more time for a smoother curve."] if any(q["stopped"] for q in rows) else []
    if rows[-1]["turbines"] < hi:
        cautions.append(f"No more than {rows[-1]['turbines']} turbines fit with these rules.")
    return {"headline": text, "tiles": [{"k": f"{q['turbines']} turbines", "v": f"{q['net_gwh']:.1f} GWh", "s": f"each more adds {q['each_more']:.1f}"} for q in rows[:6]],
            "tables": [{"title": "Turbines and energy", "head": head, "rows": table, "note": "Every line is a layout looked for anew with that many turbines. 'Each more adds' counts the wakes it casts on the others."}],
            "cautions": cautions, "notes": [NOTE_SEARCH, "The curve bends when the best places are taken and the wakes grow. The figure below which a turbine is not worth building is yours to set."],
            "files": [{"file": "turbines_and_energy.csv", "what": "The curve"}], "images": [{"file": "turbines_and_energy.png", "alt": "Energy added by each further turbine"}],
            "data": {"curve": rows, "pays_up_to": pays}, "models_used": ["layout:annealing", "layout:fast_wakes", f"wake:{S.site.wake}"]}


# ---------- positions and quiet modes together ----------

def _modes(a: dict, S, lw: float) -> list:
    raw = []
    for k, part in enumerate(land.names(a.get("modes"))):
        try:
            level, share = part.split(":")
            raw.append({"name": f"mode {k + 1}", "sound_power_dba": float(level), "energy_pct": float(share)})
        except ValueError:
            raise ToolError(f"Quiet modes are written as 'sound power : energy in %', for example 103:97; 101:92. Not understood: {part!r}.") from None
    raw = raw or S.project.s["environment"].get("noise_modes")
    if not raw:
        raise ToolError("No quiet modes are known: enter them here, from the turbine's maker, or in the project's noise settings.")
    try:
        return modes.read_modes(raw, lw)
    except modes.ModesError as e:
        raise ToolError(str(e)) from e


def run_modes(a: dict, out: Path, log) -> dict:
    probe, take, P = _prepare({**a, "homes_rule": "report only"})
    if not probe.site.homes:
        raise ToolError("The project has no homes: get the buildings or give a homes file, and run Layout and energy again.")
    lw = float(a.get("sound_power_dba") or probe.site.noise["lw"])
    limit = float(a.get("limit_dba") or probe.site.noise["limit"])
    table = _modes(a, probe, lw)
    n = int(a["n_turbines"]) if a.get("n_turbines") else len(probe.ids)
    starts, moves = search.EFFORT[a["effort"]]
    deepest = lw - table[-1]["sound_power_dba"]
    steps = sorted({0.0, *[round(min(d, deepest), 1) for d in (1.0, 2.0, 3.0, 4.5)], round(deepest, 1)})
    rows, best, S = [], None, probe
    S.homes, S.lw, S.noise_limit, S.watch_flicker = "within the limits", lw, limit, False
    for extra in steps:
        S.noise_limit = limit + extra
        if S._noise is not None:                                       # noqa: SLF001  (the paths to the homes are walked once for all the lines)
            S._noise.limit = limit + extra      # noqa: SLF001
        try:
            p, _ = S.problem(take, n)
            r = search.run(p, starts, moves, int(a["seed"]), float(a["seconds"]) / len(steps), None)
        except OptimiseError as e:
            log(f"{extra:g} dB over the limit: {e}")
            continue
        near = [h for h in S.site.homes if np.min(np.hypot(h["x"] - r["x"], h["y"] - r["y"])) < 5000.0]
        ts = [{"x": float(x), "y": float(y)} for x, y in zip(r["x"], r["y"])]
        if near:
            m = modes.strategy(noise.propagation(S.site.ground, ts, near, S.site.turbine.hub_m, terrain_corrections_on=bool(S.site.noise.get("terrain")), rotor_m=S.site.turbine.rotor_m), limit, table, r["full"]["net"])
        else:
            m = {"energy_loss_pct": 0.0, "turbines_in_quiet_mode": 0, "homes_over_after": 0, "modes": ["full"] * len(ts), "within_limit": True}
        share = np.array([next(q["energy_pct"] for q in table if q["name"] == k) for k in m["modes"]]) / 100.0
        after = float((r["full"]["net"] * share).sum() / 1000.0)
        loudest = max((h["level_dba_precise"] for h in noise.at_receptors(S.site.ground, ts, near, S.site.turbine.hub_m, lw, limit=limit, terrain_corrections_on=bool(S.site.noise.get("terrain")),
                                                                          rotor_m=S.site.turbine.rotor_m)["receptors"]), default=0.0) if near else 0.0
        q = {"allowed_over_db": extra, "turbines": len(ts), "net_before_gwh": r["full"]["net_gwh"], "quiet": m["turbines_in_quiet_mode"], "net_gwh": after, "over": m["homes_over_after"]}
        rows.append(q)
        log(f"Positions up to {extra:g} dB over the limit, then quiet modes: {after:.2f} GWh a year, {m['turbines_in_quiet_mode']} turbines quieter.")
        if m["within_limit"] and (best is None or (len(ts), after) > (best[0]["turbines"], best[0]["net_gwh"])):
            best = (q, r, m)
        if loudest < limit + extra - 0.5:                              # the rule no longer holds anything back: louder steps give the same
            break
    if best is None:
        raise ToolError("No layout with these quiet modes brings every home within the limit. Try fewer turbines.")
    q, r, m = best
    S.noise_limit = limit
    if S._noise is not None:      # noqa: SLF001
        S._noise.limit = limit      # noqa: SLF001
    f = S._answer(r, take, S.problem(take, n)[0])      # noqa: SLF001
    pts = named_points(S, f)
    share = {k["name"]: k["energy_pct"] for k in table}
    common.write_csv(out / "positions_and_modes.csv", ["turbine", "latitude", "longitude", "mode", "sound_power_dba", "energy_pct", "net_mwh_a_year"],
                     [[t["id"], round(t["lat"], 7), round(t["lon"], 7), k, s, share[k], round(t["net_mwh"] * share[k] / 100.0, 1)] for t, k, s in zip(pts, m["modes"], m.get("sound_power_dba") or [lw] * len(pts))])
    drawing.layout_map(out / "positions_and_modes.png", S.site, "Positions with quiet modes", f"{q['net_gwh']:.1f} GWh a year, {q['quiet']} of {q['turbines']} turbines quieter", S.land, take,
                       [(i, x, y) for i, x, y in zip(S.ids, S.tx, S.ty)], [(t["id"] + ("" if k == "full" else f" ({k})"), t["x"], t["y"]) for t, k in zip(pts, m["modes"])], f["lines"], _allowed(S, take))
    files = [{"file": "positions_and_modes.csv", "what": "Every turbine with its mode"}] + write_points(out, "positions", pts, "Positions with quiet modes")
    kept = keep(S, "Quiet modes", pts, "positions chosen with quiet modes") if a["keep_drafts"] else None
    only = next((x for x in rows if x["allowed_over_db"] == 0.0), None)
    return {"headline": f"{q['turbines']} turbines give {q['net_gwh']:.1f} GWh a year with every home within {limit:g} dB(A) and {q['quiet']} of them in a quiet mode"
                        + (f"; with positions alone and no quiet mode it is {only['net_gwh']:.1f} GWh from {only['turbines']}." if only and only is not q else "; no quiet mode is needed." if not q["quiet"] else "."),
            "tiles": [{"k": "Net energy", "v": f"{q['net_gwh']:.1f} GWh", "s": "a year, quiet modes taken off"}, {"k": "In a quiet mode", "v": f"{q['quiet']} of {q['turbines']}", "s": "turbines"}],
            "tables": [{"title": "Positions a little too loud, then quiet modes", "head": ["Homes allowed over the limit while the positions are looked for, dB", "Turbines", "Net energy before the modes, GWh", "Turbines in a quiet mode", "Net energy after, GWh", "Homes over the limit after"],
                        "rows": [[f"{x['allowed_over_db']:g}", x["turbines"], f"{x['net_before_gwh']:.2f}", x["quiet"], f"{x['net_gwh']:.2f}", x["over"]] for x in rows],
                        "note": "The first line keeps the limit by the positions alone. Each further line takes windier, louder positions and then runs as many turbines quieter as it takes."},
                       {"title": "The turbines", "head": ["Turbine", "Latitude", "Longitude", "Mode"], "rows": [[t["id"], f"{t['lat']:.6f}", f"{t['lon']:.6f}", k] for t, k in zip(pts, m["modes"])]}],
            "cautions": ["One sound power for each mode and one limit for all hours: a real curtailment goes by wind speed, direction and time of day, with the maker's own data."] + common_cautions(S, {"The layout": f}),
            "notes": [x for x in [NOTE_SEARCH, "The quiet modes are yours: the program holds none.", f"Kept as a draft: '{kept}'." if kept else "", NOTE_FULL] if x], "files": files,
            "images": [{"file": "positions_and_modes.png", "alt": "Map: the positions and the mode of each turbine"}],
            "data": {"tried": rows, "modes": dict(zip([t["id"] for t in pts], m["modes"])), "net_gwh": q["net_gwh"], "positions": [{k: t[k] for k in ("id", "lat", "lon")} for t in pts]},
            "models_used": ["layout:annealing", "layout:fast_wakes", "noise:iso9613", f"wake:{S.site.wake}"]}


def _example(folder: Path) -> dict:
    p, _ = example_project(folder)
    return {"project": str(p.folder)}


def _example_count(folder: Path) -> dict:
    return {**_example(folder), "fewest": 5, "most": 20, "step": 5, "least_gwh": 15.0}


def _example_modes(folder: Path) -> dict:
    return {**_example(folder), "limit_dba": 40.0, "modes": "103:97; 101:92; 99:85"}


_GOALS = tuple(GOAL_NAMES)
register(Tool(
    "layout_search", "Search for a better layout", "Design",
    "Looks for turbine positions with the most energy, the most turbines, the least wake loss, the lowest cost of energy, the greatest value, the shortest roads or the least noise at homes, or for the layouts between two or three of these.",
    [PROJECT, Param("goal", "What to look for", "choice", default=_GOALS[0], choices=_GOALS), Param("second_goal", "Weighed against", "choice", default=NONE, choices=(NONE, *_GOALS)),
     Param("third_goal", "And against", "choice", default=NONE, choices=(NONE, *_GOALS), advanced=True), Param("n_turbines", "Turbines", "integer", low=1, high=300, help="Leave empty for today's number (for the most turbines: as many as fit)."),
     Param("number", "The number is", "choice", default="as the goal needs", choices=("as the goal needs", "exactly this many", "up to this many"), advanced=True, help="As the goal needs: free for the most turbines and the greatest value, exact for the others."),
     Param("export_limit_mw", "Export limit", "number", unit="MW", low=0.1, high=100000, help="The turbines together stay within it."),
     Param("stay", "Turbines that stay where they are", "text", help="Their names, with ';' between them, or: all."), *LAND, HOMES, *CAPS,
     Param("link_m", "Every turbine within this distance of another", "number", unit="m", low=0, high=20000, advanced=True, help="Leave empty for the project's own; 0 for no such rule."),
     Param("min_cluster", "Or in groups of at least", "integer", default=0, low=0, high=100, advanced=True, help="0: all turbines in one piece."),
     Param("clear_file", "Places to keep clear of", "file", help="Points, lines or areas: nests, sacred sites, a flight path. For the goal 'Farthest from the places to keep clear of', or to count the turbines near them."),
     Param("clear_m", "The distance wanted from them", "number", default=1000.0, unit="m", low=1, high=50000), *COSTS, *ACCESS, *SEARCH, KEEP],
    run_goal, gives="The layout found beside today's, or a set of layouts none of which is better than another on every goal; the spread between the starts; maps and positions.", label="Experimental", example=_example))

register(Tool(
    "turbine_count", "How many turbines are worth it", "Design",
    "The best layout found for each number of turbines, and what each further turbine adds once the best places are taken and the wakes grow.",
    [PROJECT, Param("fewest", "From", "integer", default=5, low=1, high=299, unit="turbines"), Param("most", "To", "integer", default=20, low=2, high=300, unit="turbines"), Param("step", "In steps of", "integer", default=5, low=1, high=50),
     Param("least_gwh", "A turbine is worth it from", "number", unit="GWh a year", low=0, high=100, help="Yours. The answer then says how many turbines each add at least this."), *LAND, HOMES, *COSTS, *SEARCH],
    run_count, gives="Turbines against energy, wake loss, roads and cost, with what each further turbine adds.", label="Experimental", example=_example_count))

register(Tool(
    "layout_quiet_modes", "Positions and quiet modes together", "Design",
    "Looks for positions that keep every home within the noise limit, by their place alone and by letting some turbines run quieter, and says which gives more energy.",
    [PROJECT, Param("modes", "Quiet modes", "text", help="From the turbine's maker: sound power in dB(A) : energy in % of the full mode, for example 103:97; 101:92. Leave empty for the project's own."),
     Param("limit_dba", "Noise limit", "number", unit="dB(A)", low=20, high=80, help="Leave empty for the project's."), Param("sound_power_dba", "Sound power of the full mode", "number", unit="dB(A)", low=85, high=120, help="Leave empty for the project's."),
     Param("n_turbines", "Turbines", "integer", low=1, high=300, help="Leave empty for today's number."), *LAND, *SEARCH, KEEP],
    run_modes, gives="The energy with positions alone and with quiet modes, the mode of every turbine, a map and the positions.", label="Experimental", example=_example_modes))
