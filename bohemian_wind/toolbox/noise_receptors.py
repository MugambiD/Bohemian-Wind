"""Noise at homes from several farms, by wind speed and time of day, against limits you give, and the quieter modes that keep within them."""
from __future__ import annotations

from collections import Counter
from pathlib import Path

import numpy as np

from . import Param, Tool, ToolError, common, places, register
from .noise_bands import hard_cells, hills_words
from .screening import HOMES, TERRAIN, TURBINES, _HUB, _MAP, _ROTOR, _maps

NO_EXAMPLE = "none"
SPLIT = (12.0, 4.0, 8.0)                          # hours of day, evening and night when nobody says


def _example(folder: Path) -> dict:
    """Six turbines in two rows, two of a neighbour, homes to the west, three modes: invented, on flat ground."""
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0 = -5.0, 35.0
    at = lambda east, north: f"{lat0 + north / 110_575.0:.6f},{lon0 + east / 110_900.0:.6f}"      # noqa: E731
    write = lambda name, text: (folder / name).write_text(text, encoding="utf-8")                  # noqa: E731
    write("turbines.csv", "name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{at(e, n)}\n" for i, (e, n) in enumerate([(0, 0), (0, 500), (0, 1000), (700, 0), (700, 500), (700, 1000)])))
    write("neighbours.csv", "name,latitude,longitude,farm,hub_m\n" + "".join(f"N{i + 1:02d},{at(e, n)},North farm,90\n" for i, (e, n) in enumerate([(-300, 2300), (300, 2300)])))
    write("homes.csv", "name,latitude,longitude,class\n" + "".join(f"{nm},{at(e, n)},{c}\n" for nm, e, n, c in [("Home A", -500, 500, ""), ("Home B", -700, 100, ""), ("Home C", -900, 1300, ""),
                                                                                                        ("Home D", -400, 1650, ""), ("Farmhouse", 350, 500, "landowner")]))
    rows = []
    for mode, cut, less in (("full", 0.0, 1.0), ("quiet 1", 2.0, 0.95), ("quiet 2", 4.0, 0.86)):
        for ws, lw, kw in ((4, 96.0, 240), (6, 101.0, 950), (8, 104.5, 2300), (10, 105.5, 3800), (12, 105.5, 4200)):
            rows.append(f"{mode},{ws},{lw - (cut if ws >= 8 else cut / 2 if ws >= 6 else 0):.1f},{kw * (less if ws >= 8 else 1 - (1 - less) / 2 if ws >= 6 else 1):.0f}")
    write("modes.csv", "mode,wind_speed,sound_power_dba,power_kw\n" + "\n".join(rows) + "\n")
    write("background.csv", "period,wind_speed,background_dba\n" + "".join(f"{p},{ws},{b + 1.6 * (ws - 4):.1f}\n" for p, b in (("day", 33), ("evening", 31), ("night", 27)) for ws in (4, 6, 8, 10, 12)))
    write("limits.csv", "period,limit_dba,background_plus_db,class,source\n" + "day,45,5,,invented for this example\nevening,43,5,,invented for this example\nnight,40,5,,invented for this example\n"
          "all,50,,landowner,invented for this example\n")
    return {**{k: str(folder / f"{k}.csv") for k in ("turbines", "neighbours", "homes", "modes", "background", "limits")}, "neighbour_sound_power_dba": 102.0, "weibull_a": 8.0, "weibull_k": 2.2, "terrain": "flat"}


def _limits(a: dict, rc) -> tuple:
    """(limits, in words, hours of each time of day)"""
    hours = SPLIT
    if a.get("limits"):
        lim, words = rc.read_limits(a["limits"]), f"your table {Path(a['limits']).name}"
    elif a["limit_example"] != NO_EXAMPLE:
        ex = rc.EXAMPLES[a["limit_example"]]
        lim, words = [rc.Limit(x.period, x.fixed, x.over_background, x.ws, x.group, ex.document) for x in ex.limits], ex.words()
        hours = {"kenya_2009": (14.0, 0.0, 10.0), "world_bank_2007": (15.0, 0.0, 9.0), "etsu_1996": (16.0, 0.0, 8.0)}.get(ex.key, SPLIT)
    else:
        given = {"day": a["limit_day_dba"], "evening": a["limit_evening_dba"], "night": a["limit_night_dba"]}
        given["evening"] = given["day"] if given["evening"] is None else given["evening"]
        plus = a["background_plus_db"]
        lim, words = [rc.Limit(p, v, plus, source="typed in") for p, v in given.items()], "the figures you typed" + ("" if plus is None else f", or the background noise plus {plus:g} dB if that is higher")
    if a.get("hours"):
        try:
            hours = tuple(float(x) for x in str(a["hours"]).replace(";", ",").split(","))
        except ValueError:
            hours = ()
        if len(hours) != 3 or min(hours) < 0 or abs(sum(hours) - 24.0) > 0.01:
            raise ToolError("The hours of day, evening and night are three figures that add up to 24, such as 12,4,8.")
    return lim, words, dict(zip(rc.PERIODS, hours))


def run(a: dict, out: Path, log) -> dict:
    from ..environment import noise_bands as nb, receptors as rc  # noqa: PLC0415
    m = nb.METHODS[a["method"]]
    turbs = places.turbines(a["turbines"], a.get("neighbours"), a["hub_m"], a["rotor_m"])
    homes = places.read(a["homes"], "H", "homes")
    grid, turbs, homes = places.on_the_ground(turbs, homes, a["terrain"], log)
    flat = a["terrain"] == "flat"
    try:
        tables = rc.read_modes(a["modes"], "none" if a["weighting"] == "not weighted" else "A") if a.get("modes") else {}
        limits, words, hours = _limits(a, rc)
        background = rc.read_background(a["background"]) if a.get("background") else None
    except ValueError as e:
        raise ToolError(str(e)) from e
    plain = rc.one_mode(nb.generic(a["sound_power_dba"]))
    theirs = rc.one_mode(nb.generic(a["neighbour_sound_power_dba"] if a["neighbour_sound_power_dba"] is not None else a["sound_power_dba"]))

    def modes_of(t):
        for key in (t["type"], t["farm"].lower(), "" if t["own"] else None):
            if key is not None and key in tables:
                return tables[key]
        lw = places.number(t, "sound_power_dba", 60, 130)
        return rc.one_mode(nb.generic(lw)) if lw is not None else plain if t["own"] else theirs
    mine = [modes_of(t) for t in turbs]
    own = np.array([t["own"] for t in turbs])
    speeds = sorted({float(v) for q, o in zip(mine, own) if o and q.ws is not None for v in q.ws}) or sorted({x.ws for x in limits if x.ws is not None}) or [None]
    periods = [p for p in rc.PERIODS if hours[p] > 0]
    log(f"Working out {len(homes):,} homes against {len(turbs)} turbines of {len({t['farm'] for t in turbs})} farms, at {len(speeds)} wind speeds and {len(periods)} times of day ...")
    rcv = m.receiver_m if a["receiver_m"] is None else float(a["receiver_m"])
    hard = hard_cells(grid, a.get("hard_ground"))
    way = nb.paths(grid, turbs, homes, a["hub_m"], a["rotor_m"], rcv, hills=not flat, hard=hard, cnossos_g=nb.own_ground(m, a["ground_factor"]))
    gain = 10.0 ** (nb.transfer(way, m, g=a["ground_factor"]) / 10.0)
    off, allow, unc = float(a["la90_db"]), float(a["allowance_db"]), float(a["uncertainty_db"])
    groups = [str(h["more"].get("class") or "").lower() for h in homes]
    stops = bool(a["may_stop"])
    H, V, P = len(homes), len(speeds), len(periods)
    total, own_e, after = np.zeros((H, V)), np.zeros((H, V)), np.zeros((P, H, V))
    limit = np.full((P, H, V), np.nan)
    why = {}
    plans, kw_lost, kw_full = {}, np.zeros((P, V)), np.zeros(V)
    each = np.zeros((H, len(turbs), V))
    has_kw = all(q.kw is not None for q, o in zip(mine, own) if o)
    seen = {}
    for v, ws in enumerate(speeds):
        at = [q.at(ws) for q in mine]
        each[:, :, v] = rc.energies(gain, np.array([lw[0] for lw, _ in at])) * 10.0 ** (-off / 10.0)
        total[:, v], own_e[:, v] = each[:, :, v].sum(axis=1), each[:, own, v].sum(axis=1)
        mode_lw = [np.vstack([lw, np.full((1, 8), nb.NONE)]) if stops else lw for (lw, _), o in zip(at, own) if o]
        mode_kw = [np.r_[kw, 0.0] if stops else kw for (_, kw), o in zip(at, own) if o] if has_kw else None
        kw_full[v] = sum(k[0] for k in mode_kw) if has_kw else 0.0
        for p, period in enumerate(periods):
            for h, group in enumerate(groups):
                key = (period, ws, group)
                if key not in why:
                    why[key] = rc.limit_for(limits, background, period, ws, group)
                limit[p, h, v] = np.nan if why[key][0] is None else why[key][0]
            top = limit[p, :, v] - allow + off                            # the search works on levels before the step to LA90
            mark = (v, np.round(np.nan_to_num(top, nan=-1.0), 9).tobytes())
            if a["find_modes"]:
                if mark not in seen:
                    seen[mark] = rc.plan(gain, own, mode_lw, mode_kw, each[:, ~own, v].sum(axis=1) * 10.0 ** (off / 10.0), top, seconds=max(2.0, 90.0 / max(P * V, 1)))
                r = plans[(p, v)] = seen[mark]
                after[p, :, v] = r["after"] * 10.0 ** (-off / 10.0)
                kw_lost[p, v] = sum(k[0] - k[s] for k, s in zip(mode_kw, r["state"])) if has_kw else 0.0
            else:
                after[p, :, v] = total[:, v]
    if not np.isfinite(limit).any():
        raise ToolError("No limit could be set for any home: " + "; ".join(sorted({w for x, w in why.values() if x is None})) + ".")
    level, level_after = rc.db(total), rc.db(after)
    margin = limit - level[None]
    names = [t["name"] for t in turbs]
    label = lambda v: "every speed" if speeds[v] is None else f"{speeds[v]:g} m/s"      # noqa: E731
    one = lambda x: f"{x:.1f}"                                                            # noqa: E731
    own_names, own_modes = [n for n, o in zip(names, own) if o], [q.names + ([rc.STOP] if stops else []) for q, o in zip(mine, own) if o]
    rows = []
    for h, home in enumerate(homes):
        q = np.where(np.isfinite(margin[:, h]), margin[:, h], np.inf)
        p, v = np.unravel_index(int(q.argmin()), q.shape)
        bare = not np.isfinite(q[p, v])
        if bare:
            p, v = 0, int(level[h].argmax())
        loud = int(each[h, :, v].argmax())
        others = total[h, v] - own_e[h, v]
        rows.append({"name": home["name"], "lat": home["lat"], "lon": home["lon"], "x": home["x"], "y": home["y"], "class": groups[h], "p": p, "v": v, "period": periods[p], "ws": speeds[v], "level_dba": float(level[h, v]),
                     "own_dba": float(rc.db(own_e[h, v])), "neighbours_dba": float(rc.db(others)) if (~own).any() else None, "limit_dba": None if bare else float(limit[p, h, v]),
                     "margin_db": None if bare else float(q[p, v]), "over_limit": bool(not bare and q[p, v] < 0), "over_with_uncertainty": bool(not bare and q[p, v] < unc),
                     "over_after": bool((level_after[:, h] > limit[:, h] + 1e-6).any()), "neighbours_alone_over": bool((~own).any() and (rc.db(total[h] - own_e[h])[None] > limit[:, h]).any()),
                     "loudest_turbine": names[loud], "loudest_share_pct": float(100 * each[h, loud, v] / total[h, v]), "nearest_turbine": names[int(way["dp"][h].argmin())], "distance_m": float(way["dp"][h].min()), "h": h})
    rows.sort(key=lambda r: (np.inf if r["margin_db"] is None else r["margin_db"], -r["level_dba"]))
    over, more, left = (sum(r[k] for r in rows) for k in ("over_limit", "over_with_uncertainty", "over_after"))
    helpless = [r["name"] for r in rows if r["neighbours_alone_over"]]

    # energy: the share of the time near each wind speed, the same by day and by night
    energy = None
    if has_kw and speeds[0] is not None and a["weibull_a"] is not None:
        w = rc.speed_weights(np.array(speeds), a["weibull_a"], a["weibull_k"])
        share = np.array([hours[p] for p in periods]) / 24.0
        whole = 8.76 * float((w * kw_full).sum())
        energy = {"full_mwh": whole, "lost_mwh": 8.76 * float((share[:, None] * w[None] * kw_lost).sum())}
        energy["lost_pct"] = 100.0 * energy["lost_mwh"] / whole if whole > 0 else 0.0
    written = common.write_csv
    written(out / "homes.csv", ["home", "latitude", "longitude", "class", "least_margin_db", "at_time_of_day", "at_wind_speed", "level_dba", "limit_dba", "over_limit", "over_with_uncertainty", "own_farm_dba", "neighbours_dba",
                                "over_with_the_plan", "nearest_turbine", "distance_m", "loudest_turbine", "loudest_turbine_share_pct"],
            [[r["name"], r["lat"], r["lon"], r["class"], "" if r["margin_db"] is None else round(r["margin_db"], 2), r["period"], "" if r["ws"] is None else r["ws"], round(r["level_dba"], 2), "" if r["limit_dba"] is None else round(r["limit_dba"], 2),
              "yes" if r["over_limit"] else "no", "yes" if r["over_with_uncertainty"] else "no", round(r["own_dba"], 2), "" if r["neighbours_dba"] is None else round(r["neighbours_dba"], 2), "yes" if r["over_after"] else "no",
              r["nearest_turbine"], round(r["distance_m"]), r["loudest_turbine"], round(r["loudest_share_pct"], 1)] for r in rows])
    num = lambda x: "" if x is None or not np.isfinite(x) else round(float(x), 2)       # noqa: E731
    written(out / "levels_by_wind_speed.csv", ["home", "time_of_day", "wind_speed", "level_dba", "own_farm_dba", "neighbours_dba", "background_dba", "limit_dba", "limit_from", "margin_db", "level_with_the_plan_dba"],
            [[r["name"], period, "" if speeds[v] is None else speeds[v], num(level[r["h"], v]), num(rc.db(own_e[r["h"], v])), num(rc.db(total[r["h"], v] - own_e[r["h"], v])) if (~own).any() else "", num(rc.background_at(background, period, speeds[v])),
              num(limit[p, r["h"], v]), why[(period, speeds[v], groups[r["h"]])][1], num(margin[p, r["h"], v]), num(level_after[p, r["h"], v])] for r in rows for p, period in enumerate(periods) for v in range(V)])
    written(out / "what_each_turbine_adds.csv", ["home", "time_of_day", "wind_speed", "turbine", "farm", "level_dba", "share_pct", "distance_m"],
            [[r["name"], r["period"], "" if r["ws"] is None else r["ws"], names[t], turbs[t]["farm"], num(rc.db(each[r["h"], t, r["v"]])), round(float(100 * each[r["h"], t, r["v"]] / total[r["h"], r["v"]]), 2), round(float(way["dp"][r["h"], t]))]
             for r in rows[:300] for t in np.argsort(-each[r["h"], :, r["v"]])])
    files = [{"file": "homes.csv", "what": "Every home where its margin is least"}, {"file": "levels_by_wind_speed.csv", "what": "Every home at every wind speed and time of day, with its limit"},
             {"file": "what_each_turbine_adds.csv", "what": "What each turbine adds at each home"}]
    told, proven = [], True
    if a["find_modes"] and over:
        written(out / "mode_plan.csv", ["time_of_day", "wind_speed", "turbine", "mode", "power_given_up_kw"],
                [[periods[p], "" if speeds[v] is None else speeds[v], own_names[i], own_modes[i][s], num(mode_loss(mine, own, i, s, speeds[v], stops)) if has_kw else ""] for (p, v), r in sorted(plans.items()) for i, s in enumerate(r["state"]) if s > 0])
        files.append({"file": "mode_plan.csv", "what": "Which turbine runs in which mode, by time of day and wind speed"})
        for (p, v), r in sorted(plans.items()):
            if (r["state"] > 0).any():
                proven = proven and r["best"]
                n = Counter(own_modes[i][s] for i, s in enumerate(r["state"]) if s > 0)
                told.append([periods[p], label(v), int((r["state"] > 0).sum()), "; ".join(f"{k}: {', '.join(own_names[i] for i, s in enumerate(r['state']) if s > 0 and own_modes[i][s] == k)}" for k in n), f"{kw_lost[p, v]:,.0f}" if has_kw else "–",
                             f"{100 * kw_lost[p, v] / kw_full[v]:.1f}" if has_kw and kw_full[v] > 0 else "–", "yes" if r["kept"] else "no"])
    images = []
    if a["map"]:
        from .. import gridfile, jsonout  # noqa: PLC0415
        from ..environment import contours  # noqa: PLC0415
        w = rows[0]
        lw = np.array([q.at(w["ws"])[0][0] for q in mine])
        field = nb.on_grid(grid, turbs, lw, a["hub_m"], a["rotor_m"], m, receiver_m=rcv, hard=hard, g=a["ground_factor"]) - off
        lv = w["limit_dba"] if w["limit_dba"] is not None else 45.0
        images = _maps("noise", out, grid, turbs, rows, levels=field, limit=lv, subtitle=f"{len(turbs)} turbines of {len({t['farm'] for t in turbs})} farms, {w['period']}, {label(w['v'])}, full mode; homes by their own limits")
        (out / "noise_lines.geojson").write_text(jsonout.dumps(contours.isolines(grid, field, sorted({30.0, 35.0, 40.0, 45.0, 50.0, 55.0, round(lv, 2)}), "level_dba", "{:g} dB(A)")), encoding="utf-8")
        r = gridfile.write_geo(out / "noise_level", gridfile.geometry(grid), field, quantity="A-weighted sound pressure level", units="dB(A)")
        files += [{"file": i["file"], "what": "The map"} for i in images] + [{"file": "noise_lines.geojson", "what": "Lines of equal level, for a GIS program"}, {"file": r.name, "what": "The level in every cell, for a GIS program"}]
    w = rows[0]
    no_limit = sorted({f"{p}, {'every speed' if s is None else f'{s:g} m/s'}: {x[1]}" for (p, s, _), x in why.items() if x[0] is None})
    generic = not a.get("modes") or not any(q.lw.shape[2] == 8 and (q.lw[..., 7] > nb.NONE).any() for q in mine)
    cautions = [c for c in (
        f"The neighbours alone bring {len(helpless)} home{'s' if len(helpless) != 1 else ''} over the limit ({', '.join(helpless[:5])}): no mode of your own turbines can change that, and the plan leaves them out." if helpless else "",
        "Flat ground was assumed: a valley between a turbine and a home raises the level, a hill between them lowers it." if flat else "",
        hills_words(way, m, {"g": a["ground_factor"]}, np.array([q.at(w["ws"])[0][0] for q in mine]), rc.db(rc.energies(gain, np.array([q.at(w["ws"])[0][0] for q in mine])).sum(axis=1))).replace("A limit can be set under 'Most that hills may take off'.", "Another method can be chosen."),
        f"No limit for {len(no_limit)} cases, which were not judged: {'; '.join(no_limit[:4])}{' ...' if len(no_limit) > 4 else ''}." if no_limit else "",
        "The search for modes ran out of time in some cases: the plan keeps the homes within their limits, but a cheaper one may exist." if told and not proven else "",
        "No octave bands were given: a generic spectrum was scaled to each level. Large turbines often have more low sound, which travels further." if generic else "",
        "The neighbours were given the sound power of your own turbines: find out theirs." if (~own).any() and a["neighbour_sound_power_dba"] is None and not any(t["farm"].lower() in tables for t in turbs if not t["own"])
        and any(places.number(t, "sound_power_dba", 60, 130) is None for t in turbs if not t["own"]) else "") if c]
    plan_says = ""
    if a["find_modes"] and over:
        plan_says = f" Quieter modes{' and stops' if any(rc.STOP in t[3] for t in told) else ''} would bring {'all of them' if not left else f'all but {left}'} within" + (f", for {energy['lost_pct']:.1f} % of the energy." if energy else ".")
    table_homes = [[r["name"], "–" if r["margin_db"] is None else f"{r['margin_db']:+.1f}", r["period"], "every" if r["ws"] is None else f"{r['ws']:g}", one(r["level_dba"]), "–" if r["limit_dba"] is None else one(r["limit_dba"]), one(r["own_dba"]),
                    "–" if r["neighbours_dba"] is None else one(r["neighbours_dba"]), f"{r['loudest_turbine']} ({r['loudest_share_pct']:.0f} %)", "over" if r["over_limit"] else "over with uncertainty" if r["over_with_uncertainty"] else "within"] for r in rows[:200]]
    order = np.argsort(-each[w["h"], :, w["v"]])[:10]
    tables_out = [{"title": "Homes, least margin first", "head": ["Home", "Margin, dB", "Time of day", "Wind, m/s", "Level, dB(A)", "Limit, dB(A)", "Your farm", "Neighbours", "Loudest turbine (its share)", "Against the limit"], "rows": table_homes,
                   "note": f"Each home at the time of day and wind speed where its margin is least. Limits: {words}"},
                  {"title": f"What each turbine adds at {w['name']}, {w['period']}, {label(w['v'])}", "head": ["Turbine", "Farm", "Level, dB(A)", "Share, %", "Distance, m"],
                   "rows": [[names[t], turbs[t]["farm"], one(float(rc.db(each[w["h"], t, w["v"]]))), f"{100 * each[w['h'], t, w['v']] / total[w['h'], w['v']]:.0f}", f"{way['dp'][w['h'], t]:.0f}"] for t in order]}]
    if told:
        tables_out.insert(1, {"title": "The quieter modes that keep every home within its limit", "head": ["Time of day", "Wind", "Turbines told", "Modes", "Output given up, kW", "%", "Homes kept"], "rows": told,
                              "note": ("The least output lost" if has_kw else "The fewest turbines told, then the fewest decibels") + (", proven best for each line." if proven else "; not proven best in every line.")
                              + (f" An allowance of {allow:g} dB is kept below each limit." if allow else "")})
    return {
        "headline": f"{over} of {len(rows)} homes over a limit at some wind speed or time of day; the least margin is {'–' if w['margin_db'] is None else format(w['margin_db'], '+.1f')} dB at {w['name']}." + plan_says,
        "tiles": [{"k": "Homes over a limit", "v": str(over), "s": f"of {len(rows)}"}, {"k": "Least margin", "v": "–" if w["margin_db"] is None else f"{w['margin_db']:+.1f} dB", "s": f"{w['name']}, {w['period']}, {label(w['v'])}"},
                  {"k": "Over with the uncertainty added", "v": str(more), "s": f"+{unc:g} dB"}]
        + ([{"k": "Over with the plan of modes", "v": str(left), "s": f"{len(told)} cases with quieter modes"}] if a["find_modes"] else [])
        + ([{"k": "Energy the plan costs", "v": f"{energy['lost_pct']:.2f} %", "s": f"{energy['lost_mwh']:,.0f} MWh a year"}] if energy and told else []),
        "tables": tables_out, "cautions": cautions,
        "notes": [f"Limits: {words}", f"The way to each home: {m.name} ({m.source}); receiver {rcv:g} m above the ground. Downwind of every turbine at once.",
                  "Every wind speed must be meant at the same height in all your tables (modes, background, limits): the program does not convert between hub height and 10 m."]
        + ([f"{off:g} dB was taken off every calculated level, as the step from LAeq to LA90."] if off else [])
        + ([f"Energy: Weibull A {a['weibull_a']:g} m/s and k {a['weibull_k']:g} at the height of the table's wind speeds, the same by day and night, {', '.join(f'{hours[p]:g} h {p}' for p in periods)}; wakes and losses are not in it."] if energy else [])
        + ["A noise study for a permit follows the country's own rules; this is a screening."],
        "files": files, "images": images, "models_used": ["noise:octave_bands"],
        "data": {"method": m.key, "over_limit": over, "over_limit_with_uncertainty": more, "over_with_the_plan": left, "least_margin_db": w["margin_db"], "n_receptors": len(rows), "neighbours_alone_over": helpless, "energy": energy, "proven_best": proven,
                 "homes": [{k: r[k] for k in ("name", "margin_db", "period", "ws", "level_dba", "limit_dba", "own_dba", "neighbours_dba", "over_limit", "over_after", "loudest_turbine")} for r in rows[:500]],
                 "plan": [{"period": periods[p], "ws": speeds[v], "modes": {own_names[i]: own_modes[i][s] for i, s in enumerate(r["state"]) if s > 0}, "kept": r["kept"]} for (p, v), r in sorted(plans.items()) if (r["state"] > 0).any()]}}


def mode_loss(mine, own, i, s, ws, stops):
    """Output given up by the user's turbine i in its mode s, kW."""
    kw = [q for q, o in zip(mine, own) if o][i].at(ws)[1]
    return float(kw[0] - (np.r_[kw, 0.0] if stops else kw)[s])


def _params():
    from ..environment.noise_bands import DEFAULT, METHODS  # noqa: PLC0415
    from ..environment.receptors import EXAMPLES  # noqa: PLC0415
    return [TURBINES, HOMES, _HUB, _ROTOR, places.NEIGHBOURS,
            Param("modes", "Modes: sound power and output by wind speed", "file",
                  help="CSV with a row for each mode and wind speed: mode, wind_speed, sound_power_dba (or a column for each band, 63 to 8000), power_kw if known, type if the farm has several."),
            Param("sound_power_dba", "Or one sound power level", "number", default=105.0, unit="dB(A)", low=60, high=130), Param("neighbour_sound_power_dba", "Sound power level of the neighbours", "number", unit="dB(A)", low=60, high=130),
            Param("limits", "Limits", "file", help="CSV: period (day, evening, night, all), limit_dba, background_plus_db, wind_speed, class (of home), source. The higher of the fixed figure and the background plus the allowance counts."),
            Param("limit_example", "Or limits as a document prints them", "choice", default=NO_EXAMPLE, choices=(NO_EXAMPLE, *EXAMPLES), help=" ".join(f"{k}: {e.name}." for k, e in EXAMPLES.items()) + " Examples to try: check the current rule."),
            Param("limit_day_dba", "Or a limit by day", "number", default=45.0, unit="dB(A)", low=10, high=90, help="A working figure of this program, no rule."),
            Param("limit_evening_dba", "Limit in the evening", "number", unit="dB(A)", low=10, high=90, help="Empty: as by day."), Param("limit_night_dba", "Limit at night", "number", default=45.0, unit="dB(A)", low=10, high=90),
            Param("background_plus_db", "Or the background noise plus", "number", unit="dB", low=0, high=30, help="With the typed limits: the higher of the two counts. Needs the background noise."),
            Param("background", "Background noise at homes", "file", help="CSV: wind_speed, background_dba, and period if it differs."), TERRAIN,
            Param("method", "Method", "choice", default=DEFAULT, choices=tuple(METHODS), help=" ".join(f"{k}: {m.name}." for k, m in METHODS.items())),
            Param("find_modes", "Find quieter modes", "bool", default=True), Param("may_stop", "Turbines may be stopped", "bool", default=True),
            Param("weibull_a", "Wind: Weibull A", "number", unit="m/s", low=1, high=30, help="At the height of the wind speeds in the table. Empty: no energy is worked out."), Param("weibull_k", "Wind: Weibull k", "number", default=2.0, low=0.8, high=6),
            Param("hours", "Hours of day, evening and night", "text", advanced=True, help="Three figures that add up to 24. Empty: 12,4,8, or those of the document chosen."),
            Param("uncertainty_db", "Uncertainty added for the second verdict", "number", default=2.0, unit="dB", low=0, high=10, advanced=True),
            Param("allowance_db", "Allowance the plan keeps below the limits", "number", default=0.0, unit="dB", low=0, high=10, advanced=True),
            Param("la90_db", "Taken off for LA90", "number", default=0.0, unit="dB", low=0, high=5, advanced=True, help="The UK guide takes 2 dB off a calculated level before it is set against a limit in LA90."),
            Param("weighting", "Bands in the table of modes are", "choice", default="A-weighted", choices=("A-weighted", "not weighted"), advanced=True),
            Param("ground_factor", "Ground factor", "number", low=0, high=1, advanced=True, help="Empty: as the method says."), Param("hard_ground", "Areas of hard ground", "file", advanced=True),
            Param("receiver_m", "Receiver height", "number", unit="m", low=0.5, high=30, advanced=True, help="Empty: as the method says."), _MAP]


register(Tool(
    "noise_receptors", "Noise limits, neighbours and quiet modes", "Design",
    "Every home against limits by wind speed and time of day, with neighbouring farms added, what each turbine contributes, and the quieter modes that would keep every home within its limit.",
    _params(), run, gives="Each home's least margin and when it occurs, what each turbine adds, a plan of modes with the energy it costs, a map, lines of equal level and a raster.", label="Experimental", example=_example))
