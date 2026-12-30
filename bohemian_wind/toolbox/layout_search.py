"""Layouts looked for by the program: a better one, one without an owner, one on signed land only, and how many turbines pay."""
from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np

from .. import land, layouts
from ..optimise import OptimiseError, drawing, owners, search, several
from ..optimise import site as _site
from . import Param, Tool, ToolError, common, register
from .parcels import PARCELS, RENT_ON, SETBACKS, TERMS, WORDS, load, record_cautions
from .review import PROJECT, open_project

GOAL_NAMES = {v[0]: k for k, v in search.GOALS.items()}
NONE = "nothing else"
COSTS = [Param("capex_per_mw", "Capital cost per MW", "number", low=0, high=1e9, help="Yours; leave empty to take the project's. Without it no cost of energy is given: the program holds no price list."),
         Param("opex_per_mw_year", "Running cost per MW and year", "number", low=0, high=1e8, advanced=True),
         Param("link_per_m", "Cables and roads, per metre", "number", low=0, high=1e6, advanced=True),
         Param("other_capex", "Capital cost that does not depend on the turbines", "number", default=0.0, low=0, high=1e12, advanced=True, help="For example the grid line and the substation: it weighs more on fewer turbines."),
         Param("tariff_per_mwh", "Tariff per MWh", "number", low=0, high=1e6, help="Needed for the net present value and for a rent that is a share of the revenue."),
         Param("return_pct", "Return you want, a year", "number", unit="%", low=0, high=40, advanced=True), Param("years", "Life", "number", unit="years", low=1, high=60, advanced=True),
         Param("currency", "Currency", "text", advanced=True)]
SEARCH = [Param("effort", "Effort", "choice", default="quick", choices=tuple(search.EFFORT), help="How many starts and moves: more take longer and find a little more."),
          Param("seed", "Seed", "integer", default=1, low=0, high=10**9, advanced=True, help="The same seed gives the same layout."),
          Param("seconds", "Stop after", "number", default=240.0, unit="s", low=5, high=7200, advanced=True)]
HOMES = Param("homes_rule", "Noise and flicker at homes", "choice", default=owners.HOMES[0], choices=owners.HOMES,
              help="No worse than today: neither the number of homes over a limit nor the amount over it, all homes added up, may grow. The limits are the project's own.")
CAPS = [Param("per_parcel", "Most turbines on one parcel", "integer", default=0, low=0, high=500, help="0: no limit.", advanced=True),
        Param("per_owner", "Most turbines on one owner's land", "integer", default=0, low=0, high=500, help="0: no limit.", advanced=True)]
ACCESS = [Param("access_lat", "Where the road reaches the site, latitude", "number", low=-90, high=90, advanced=True), Param("access_lon", "Where the road reaches the site, longitude", "number", low=-180, high=180, advanced=True)]
KEEP = Param("keep_drafts", "Keep the layouts found as drafts in the project", "bool", default=False,
             help="They then stand under Scenarios, to be used and run in full. Nothing kept before is changed.")
WHO = Param("taking_part", "Who takes part today", "choice", default="all but refused", choices=land.TAKING_PART)


def study(a: dict, parcels: list | None, clear=None) -> owners.Study:
    p = open_project(a["project"])
    try:
        s = _site.with_costs(_site.from_project(p), a.get("capex_per_mw"), a.get("opex_per_mw_year"), a.get("link_per_m"), a.get("years"), a.get("return_pct"), a.get("currency"))
        access = None
        if a.get("access_lat") is not None and a.get("access_lon") is not None:
            access = tuple(float(v) for v in s.grid.to_xy(a["access_lat"], a["access_lon"]))
        near = clear(s) if clear else None
        S = owners.Study(s, parcels, a.get("setback_m"), a.get("between_m") or 0.0, a.get("outside_m"), a.get("_goal", "net"), a.get("tariff_per_mwh"), a.get("other_capex") or 0.0,
                         a.get("fixed_rent_on") or "every parcel taking part", a["homes_rule"], a.get("per_parcel") or 0, a.get("per_owner") or 0, access_xy=access, clear=None,
                         **({"link_m": a["link_m"] or None} if a.get("link_m") is not None else {}), min_cluster=a.get("min_cluster") or 0)
        if near is not None:
            S.clear = near(S.x, S.y)
        S.project = p
        return S
    except (OptimiseError, land.LandError) as e:
        raise ToolError(str(e)) from e


def _f(v, digits=1, plus=False) -> str:
    return "–" if v is None else f"{v:{'+' if plus else ''},.{digits}f}"


def rows_of(S: owners.Study, cols: list) -> list:
    """The table of the answers side by side: (label, unit figure of each, digits). None where an answer does not exist."""
    cur, money_ = S.site.costs.currency if S.site.costs else "", S.site.costs is not None
    h = lambda k: lambda f: f["homes"].get(k)      # noqa: E731
    out = [("Turbines", lambda f: f["turbines"], 0), ("Capacity, MW", lambda f: f["capacity_mw"], 1), ("Energy before wakes, GWh a year", lambda f: f["gross_gwh"], 1),
           ("Wake loss, %", lambda f: f["wake_loss_pct"], 2), ("Net energy, GWh a year", lambda f: f["net_gwh"], 1), ("Road and cable over the ground, km", lambda f: f["road_km"], 1),
           ("The same, straight, km", lambda f: f["straight_km"], 1)]
    if S.site.homes:
        out += [("Homes over the noise limit", h("noise_over"), 0), ("Loudest home, dB(A)", h("noise_highest"), 1), ("Homes over a flicker limit (worst case)", h("flicker_over"), 0)]
    if any(f and f.get("rent") is not None for f in cols):
        out += [(f"Rent a year{', ' + cur if cur else ''}", lambda f: f["rent"], 0)]
    if money_:
        out += [(f"Cost of energy, {cur} per MWh", lambda f: f["cost_per_mwh"], 1)]
        if S.tariff is not None:
            out += [(f"Net present value at the tariff, {cur}", lambda f: f["value"], 0)]
    if S.land is not None:
        out += [("Pieces the project falls into, over land taking part only", lambda f: (f.get("pieces") or {}).get("pieces"), 0)]
        if S.access_xy is not None:
            out += [("Turbines the road cannot reach over that land", lambda f: (f.get("pieces") or {}).get("cut_off"), 0)]
    return [(label, [None if f is None or not f["turbines"] and label not in ("Turbines", "Capacity, MW") else fn(f) for f in cols], d) for label, fn, d in out]


def side_by_side(S, heads: list, cols: list, base: int | None = 0) -> tuple:
    """(rows for the screen with the difference to the base in brackets, rows of plain figures for the CSV)."""
    show, plain = [], []
    for label, v, d in rows_of(S, cols):
        b = v[base] if base is not None else None
        show.append([label] + [_f(x, d) + (f" ({_f(x - b, d, True)})" if base is not None and i != base and x is not None and b is not None and round(x - b, d) else "") for i, x in enumerate(v)])
        plain.append([label] + v)
    return show, plain


def named_points(S, f: dict) -> list:
    lat, lon = S.site.grid.to_latlon(f["x"], f["y"])
    P = S.land.parcels if S.land else None
    return [{"id": n[0], "x": float(x), "y": float(y), "lat": float(a), "lon": float(o), "moved_m": n[1], "net_mwh": float(e), "parcel": P[h].id if P and h >= 0 else None,
             "owner": P[h].owner if P and h >= 0 else None} for n, x, y, a, o, e, h in zip(f["names"], f["x"], f["y"], np.atleast_1d(lat), np.atleast_1d(lon), f["net_mwh"], f["host"])]


def write_points(out: Path, stem: str, pts: list, title: str) -> list:
    gj = {"type": "FeatureCollection", "name": title, "features": [
        {"type": "Feature", "properties": {"name": q["id"], **({"parcel": q["parcel"], "owner": q["owner"]} if q["parcel"] else {}), "net_mwh_a_year": round(q["net_mwh"])},
         "geometry": {"type": "Point", "coordinates": [round(q["lon"], 7), round(q["lat"], 7)]}} for q in pts]}
    (out / f"{stem}.geojson").write_text(json.dumps(gj, indent=1), encoding="utf-8")
    marks = "".join(f"<Placemark><name>{escape(q['id'])}</name><description>{escape('Parcel ' + q['parcel'] + ', ' + q['owner'] if q['parcel'] else '')}</description>"
                    f"<Point><coordinates>{q['lon']:.7f},{q['lat']:.7f},0</coordinates></Point></Placemark>" for q in pts)
    (out / f"{stem}.kml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<kml xmlns="http://www.opengis.net/kml/2.2"><Document><name>{escape(title)}</name>{marks}</Document></kml>', encoding="utf-8")
    return [{"file": f"{stem}.geojson", "what": f"{title}: the positions, for a GIS program or the project"}, {"file": f"{stem}.kml", "what": f"{title}: the same for Google Earth"}]


def keep(S, name: str, pts: list, change: str) -> str:
    """Put an answer among the project's drafts, under a name not taken by a kept scenario."""
    p, base = S.project, name[:52]
    for k in range(1, 100):
        try:
            layouts.add(p, base if k == 1 else f"{base} {k}", [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in pts], layouts.current(p), [change])
            return base if k == 1 else f"{base} {k}"
        except layouts.LayoutError as e:
            if "choose another name" not in str(e):
                raise ToolError(str(e)) from e
    raise ToolError("The project holds too many drafts of this name already.")


def common_cautions(S, answers: dict) -> list:
    """What the answers have in common that a reader must know. answers: {name: figures}."""
    out = []
    for name, f in answers.items():
        if not f or not f["turbines"]:
            continue
        r = f.get("search")
        if r and r["stopped"]:
            out.append(f"{name}: the search was stopped by the time limit. The same seed may give another layout on another computer: allow more time.")
        h, t = f.get("homes") or {}, S.today(np.ones(len(S.land.parcels), bool) if S.land else None).get("homes") or {}
        if S.homes == owners.HOMES[0] and h and t and (h["noise_over"] > t["noise_over"] or h["flicker_over"] > t["flicker_over"]):
            out.append(f"{name}: worked out in full, {h['noise_over']} homes are over the noise limit and {h['flicker_over']} over a flicker limit, against {t['noise_over']} and {t['flicker_over']} today. "
                       "The search counts flicker from a table on flat ground, which can differ by a few homes.")
        if f.get("blocked"):
            out.append(f"{name}: no way was found for {f['blocked']} stretch{'es' if f['blocked'] != 1 else ''} of road (steep ground or land that does not take part): the straight length is counted, expect more.")
        q = f.get("pieces")
        if q and q["pieces"] > 1:
            r2 = f["pieces_round"]["pieces"]
            out.append(f"{name}: over the land that takes part alone, the turbines fall into {q['pieces']} pieces. "
                       + ("A road round over ground outside the parcels would join them: it needs that owner's agreement." if r2 == 1 else "The land that does not take part separates them."))
        if q and q.get("cut_off"):
            out.append(f"{name}: {q['cut_off']} turbine{'s' if q['cut_off'] != 1 else ''} cannot be reached from the road over land taking part.")
        if f.get("share_missing") and not any("share of the revenue" in c for c in out):
            out.append("A share of the revenue is in the parcel file, but no tariff was given: that part of the rent is missing from the figures.")
    lay = S.project.result("layout") or {}
    out += [w for w in lay.get("warnings") or [] if "Complex terrain" in w or "No wind was measured" in w]
    return out


NOTE_SEARCH = ("The search tries layouts with a fast model that reads each wake from the project's own wake model. Every figure in the tables is worked out again with the full wake model.")
NOTE_LINKS = ("The road and cable of a search is one line over the ground that links the turbines with each other. The road from the entrance, the roads that are there and the pads are not in it: "
              "“Access roads” and “From the layout to its cost in one go” work out the roads themselves, and their lengths differ from this one.")
NOTE_FULL = ("Uncertainty, the two other wake models and the hourly output are not here: keep the layout as a draft, use it under Scenarios, and run Layout and energy, then Noise and shadow flicker.")


def spread_note(name: str, f: dict) -> str:
    r = f.get("search")
    if not r:
        return ""
    s = r["spread_pct"]
    return (f"{name}: {len([q for q in r['starts'] if q['start']])} starts, {r['seconds']:.0f} s"
            + (f"; they end {s:.2f} % of the energy apart, the best two {r['best_two_pct']:.2f} %. A difference between two layouts that is no larger than this may be chance." if s is not None else "."))


def starts_table(answers: dict) -> dict | None:
    rows = [[name, str(q["start"]) if q["start"] else "–", q["from"], q["turbines"], f"{q['net_gwh']:.2f}", f"{q['wake_loss_pct']:.2f}", f"{q['moves']:,}", f"{q['seconds']:.0f}", ", ".join(q["breaks"]) or "none"]
            for name, f in answers.items() if f and f.get("search") for q in f["search"]["starts"]]
    return {"title": "The starts of the search", "head": ["Layout", "Start", "Begins from", "Turbines", "Net energy, GWh", "Wake loss, %", "Moves tried", "Seconds", "Rules broken"], "rows": rows,
            "note": "Each start ends where it ends: when they agree, the layout is as good as this search gets."} if rows else None


# ---------- an owner leaves or joins ----------

def run_owner(a: dict, out: Path, log) -> dict:
    P = load(a)
    gone, come = land.names(a.get("out")), land.names(a.get("added"))
    if not gone and not come:
        raise ToolError("Name at least one owner or parcel that leaves or joins. The owners in the file are: " + "; ".join(list(land.owners(P))[:30]) + ".")
    S = study(a, P)
    try:
        before = land.taking_part(P, a["taking_part"])
        after = land.taking_part(P, a["taking_part"], gone, come)
    except land.LandError as e:
        raise ToolError(str(e)) from e
    if (before == after).all():
        raise ToolError("Nothing changes: the owners named to leave do not take part today, and those named to join already do. See 'Who takes part today'.")
    n0 = len(S.tx)
    n = int(a["n_turbines"]) if a.get("n_turbines") else n0
    if n < 1:
        raise ToolError("At least one turbine is needed.")
    starts, moves = search.EFFORT[a["effort"]]
    try:
        z = S.change(before, after, n, starts, moves, int(a["seed"]), float(a["seconds"]), log)
    except OptimiseError as e:
        raise ToolError(str(e)) from e
    who = "; ".join(gone) + (" out" if gone else "") + ("; " if gone and come else "") + ("; ".join(come) + " in" if come else "")
    heads = ["Today", "Those turbines lost", "Placed again on the land left", "A new layout"] if gone else ["Today", "No turbine moved", "More placed on the land added", "A new layout"]
    cols = [z["today"], z["lost"], z["again"], z["anew"]]
    names = dict(zip(heads, cols))
    show, plain = side_by_side(S, heads, cols)
    t, l_, g_, w_ = cols
    moved = ["–"] + [("–" if f is None else str(sum(1 for q in f["names"] if q[1] is None or q[1] > owners.MOVED_M))) for f in cols[1:]]
    show.insert(1, ["Turbines moved or new"] + moved)
    plain.insert(1, ["Turbines moved or new"] + moved)
    cautions = common_cautions(S, names) + record_cautions(S.land, S.site.grid.to_latlon)
    odd = S.already_wrong(before)
    if odd:
        cautions.insert(0, "Already today: " + "; ".join(f"{', '.join(i for i, w in odd.items() if w == why)} {why}" for why in dict.fromkeys(odd.values())) + ".")
    if z["kept_wrong"]:
        cautions.append(f"{', '.join(z['kept_wrong'])} {'stay' if len(z['kept_wrong']) != 1 else 'stays'} in the first two answers although the setbacks would not allow a new turbine there; a new layout keeps the setbacks.")
    short = [(h, f) for h, f in list(names.items())[2:] if f and f["turbines"] < n]
    for h, f in short:
        cautions.append(f"{h}: only {f['turbines']} of the {n} turbines fit on the land left with these rules.")
    if g_ and w_ and w_["turbines"] == g_["turbines"] and w_["net_gwh"] < g_["net_gwh"] and S.goal == "net":
        cautions.append("The new layout gives less energy than the one with the turbines placed again: " + ("it has to keep setbacks that some of today's turbines do not keep." if z["kept_wrong"] else "the search did not find a better one."))
    worth = S.worth(before, log) if a["owner_table"] else []
    pts = {h: named_points(S, f) for h, f in names.items() if f and f["turbines"]}
    tables = [{"title": f"What changes: {who}", "head": ["Figure"] + heads, "rows": show, "note": "In brackets: the difference to today."}]
    by = {h: {q["id"]: q for q in v} for h, v in pts.items()}

    def cell(h, i):
        q = by.get(h, {}).get(i)
        return "gone" if q is None else "stays" if q["moved_m"] is not None and q["moved_m"] <= owners.MOVED_M else f"{q['lat']:.5f}, {q['lon']:.5f}" + (f" ({q['moved_m']:,.0f} m away)" if q["moved_m"] is not None else " (new)")
    ids = list(dict.fromkeys(i for v in by.values() for i in v))
    tables.append({"title": "Turbine by turbine", "head": ["Turbine", "Stands today on", "Owner", heads[1], heads[2], heads[3]],
                   "rows": [[i, (by[heads[0]].get(i) or {}).get("parcel") or "–", (by[heads[0]].get(i) or {}).get("owner") or "–",
                             "gone: " + z["why"][i] if i in z["why"] else cell(heads[1], i), cell(heads[2], i), cell(heads[3], i)] for i in ids]})
    if worth:
        cur = S.site.costs.currency if S.site.costs else ""
        extra = S.site.costs is not None
        tables.append({"title": "What each owner is worth to the project (fast model)",
                       "head": ["If this owner alone leaves", "Status", "Turbines lost", "Net energy, GWh a year", "Placed again: turbines", "Net energy then, GWh", "Buildable land lost, km²"] + ([f"Cost of energy, {cur} per MWh"] if extra else []) + ["Access"],
                       "rows": [[r["owner"], ", ".join(r["status"]), ", ".join(r["turbines_lost"]) or "none", f"{r['change_gwh']:+.1f}", f"{r['placed_again']} of {len(r['turbines_lost'])}" if r["turbines_lost"] else "–",
                                 f"{r['net_again_gwh']:.1f}", f"{r['buildable_lost_km2']:.2f}"] + ([_f(r["cost_per_mwh"])] if extra else [])
                                + ["; ".join(x for x in ("splits the project" if r["splits"] else "", "cuts turbines off from the road" if r["cuts_access"] else "") if x) or "no change"] for r in worth],
                       "note": "Each line is one owner leaving while all the others stay. The energy is the fast model's, brought to the level of today's full figure, and the roads are straight: "
                               "use it to see whom to talk to first, then run that owner here for the full figures. It is not the value of anybody's land."})
        key = [r["owner"] for r in worth if r["splits"] or r["cuts_access"]]
        if key:
            cautions.append(f"Without {'any one of these owners' if len(key) > 1 else 'this owner'} the project splits or loses its access: {', '.join(key)}.")
    st = starts_table(names)
    if st:
        tables.append(st)
    common.write_csv(out / "what_changes.csv", ["figure"] + heads, plain)
    files = [{"file": "what_changes.csv", "what": "The answers side by side, plain figures"}]
    stems, images, kept = {heads[1]: "turbines_lost", heads[2]: "placed_again", heads[3]: "new_layout"}, [], []
    allowed = np.zeros(S.site.grid.shape, bool)
    ok = S.field.allowed(after)[:S.nc]
    r_, c_ = S.site.grid.index(S.cx[ok], S.cy[ok])
    allowed[r_, c_] = True
    base_pts = [(q["id"], q["x"], q["y"]) for q in pts[heads[0]]]
    for h, stem in stems.items():
        if h not in pts or (h == heads[2] and z["again"] is z["lost"]):
            continue
        files += write_points(out, stem, pts[h], h)
        if h != heads[1]:
            drawing.layout_map(out / f"{stem}.png", S.site, h, who, S.land, after, base_pts, [(q["id"], q["x"], q["y"]) for q in pts[h]], names[h]["lines"], allowed)
            images.append({"file": f"{stem}.png", "alt": f"Map: {h.lower()}, with today's positions and the parcels"})
        if a["keep_drafts"]:
            kept.append(keep(S, f"{who[:30]}, {h.lower()}", pts[h], who))
    fin = lambda f: "" if not f or not f["turbines"] else f"{f['net_gwh']:.1f} GWh"      # noqa: E731
    if gone:
        off = [i for i in z["gone"] if "does not take part" in odd.get(i, "")]
        head = (f"{len(z['gone'])} of {n0} turbines are lost" + (f" ({len(off)} of them {'stand' if len(off) != 1 else 'stands'} where nobody takes part already)" if off else "") + f": {t['net_gwh']:.1f} GWh a year become {l_['net_gwh']:.1f}. " + (f"With {g_['turbines'] - l_['turbines']} placed again on the land left it is {fin(g_)}" if g_ is not l_ else "None finds a new place on the land left")
                + (f", with a new layout {fin(w_)}." if w_ else ".")) if z["gone"] else f"No turbine is lost: none stands on that land or inside the setback to it. A new layout on the land left gives {fin(w_)}."
    else:
        head = f"With the land added: {fin(t)} a year today, {fin(g_)} with {g_['turbines'] - n0} more turbines on it, {fin(w_)} with a new layout of up to {n}." if n > n0 else f"With the land added a new layout of the same number of turbines gives {fin(w_)} a year, against {fin(t)} today."
    data = {k: None if f is None else {q: v for q, v in f.items() if q not in ("x", "y", "host", "net_mwh", "lines", "names", "trace")} for k, f in zip(("today", "lost", "again", "anew"), cols)}
    return {"headline": head,
            "tiles": [{"k": h, "v": "not possible" if f is None or not f["turbines"] else f"{f['net_gwh']:.1f} GWh", "s": "" if f is None else f"{f['turbines']} turbines, {f['capacity_mw']:.1f} MW, {f['road_km']:.1f} km of road and cable between them"} for h, f in names.items()],
            "tables": tables, "cautions": cautions,
            "notes": [x for x in [NOTE_SEARCH, *(spread_note(h, f) for h, f in list(names.items())[2:] if f), *z["notes"], NOTE_LINKS,
                                  f"Kept as drafts: {', '.join(repr(k) for k in kept)}. Open Scenarios, or: bohemian-wind layout use FOLDER NAME." if kept else "", NOTE_FULL] if x],
            "files": files, "images": images,
            "data": {**data, "gone": z["gone"], "why": z["why"], "owners": worth, "positions": {stems.get(h, "today"): [{k: q[k] for k in ("id", "lat", "lon", "moved_m", "parcel", "owner")} for q in v] for h, v in pts.items()},
                     "drafts": kept, "taking_part": [q.id for q, k in zip(P, after) if k]},
            "models_used": ["layout:annealing", "layout:fast_wakes", f"wake:{S.site.wake}"]}


# ---------- signed land ----------

def run_signed(a: dict, out: Path, log) -> dict:
    P = load(a)
    S = study(a, P)
    n = int(a["n_turbines"]) if a.get("n_turbines") else len(S.tx)
    starts, moves = search.EFFORT[a["effort"]]
    groups = (("Signed only", "signed"), ("Signed and in negotiation", "signed and in negotiation"), ("All but refused", "all but refused"), ("All parcels", "all"))
    sets, cols, heads, last, notes = [], [], [], None, []
    for h, rule in groups:
        take = land.taking_part(P, rule)
        if sets and (take == sets[-1]).all():
            continue                                                  # the same parcels as the group before
        sets.append(take)
        heads.append(h)
        try:
            p, _ = S.problem(take, n)
            begin = None
            if last is not None:
                at = {(round(float(x), 2), round(float(y), 2)): k for k, (x, y) in enumerate(zip(p.x, p.y))}
                b = [at.get((round(float(x), 2), round(float(y), 2))) for x, y in zip(last["x"], last["y"])]
                begin = [b] if None not in b and not p.broken(b) else None
            log(f"{h} ({int(take.sum())} parcels) ...")
            last = search.run(p, starts, moves, int(a["seed"]), float(a["seconds"]) / 4.0, begin, log)
            cols.append(S._answer(last, take, p))      # noqa: SLF001
        except OptimiseError as e:
            cols.append(None)
            notes.append(f"{h}: {e}")
    if not any(cols):
        raise ToolError("No turbine can be placed on any of the land: " + " ".join(notes))
    show, plain = side_by_side(S, heads, cols)
    km2 = [float(S.field.allowed(t)[:S.nc].sum()) * S.site.grid.res ** 2 / 1e6 for t in sets]
    show.insert(0, ["Buildable land, km²"] + [f"{v:.2f}" for v in km2])
    plain.insert(0, ["Buildable land, km²"] + km2)
    signed, next_ = sets[0], []
    if len(sets) > 1:
        base_n, base_net = _quick(S, signed, n)
        for name, idx in S.land.owners.items():
            if signed[idx].all() or all(P[i].status == land.REFUSED for i in idx):
                continue
            more = signed.copy()
            more[idx] = True
            k, e = _quick(S, more, n)
            next_.append([name, ", ".join(sorted({P[i].status for i in idx})), f"{sum(S.land.area_m2[i] for i in idx) / 1e4:,.0f}", k, f"{k - base_n:+d}", f"{e - base_net:+.1f}"])
        next_.sort(key=lambda r: -float(r[5]))
    tables = [{"title": "Layouts by the state of the agreements", "head": ["Figure"] + heads, "rows": show, "note": f"Each layout is looked for anew, with up to {n} turbines. In brackets: the difference to the first column."}]
    if next_:
        tables.append({"title": "What the next signature would bring (fast model)", "head": ["Owner not signed yet", "Status", "Hectares", "Turbines that fit then", "More than on signed land", "More energy, GWh a year"], "rows": next_,
                       "note": "One owner at a time joins the signed land and the turbines are placed one by one, best place first. A first idea of whom to see next."})
    st = starts_table(dict(zip(heads, cols)))
    if st:
        tables.append(st)
    common.write_csv(out / "by_agreement.csv", ["figure"] + heads, plain)
    files, images, kept, pos = [{"file": "by_agreement.csv", "what": "The layouts side by side, plain figures"}], [], [], {}
    for h, f, t in zip(heads, cols, sets):
        if f:
            stem = h.lower().replace(" ", "_")
            pts = named_points(S, f)
            pos[h] = [{k: q[k] for k in ("id", "lat", "lon", "parcel", "owner")} for q in pts]
            files += write_points(out, stem, pts, h)
            allowed = np.zeros(S.site.grid.shape, bool)
            ok = S.field.allowed(t)[:S.nc]
            allowed[S.site.grid.index(S.cx[ok], S.cy[ok])] = True
            drawing.layout_map(out / f"{stem}.png", S.site, h, f"{f['turbines']} turbines, {f['net_gwh']:.1f} GWh a year", S.land, t, [(i, x, y) for i, x, y in zip(S.ids, S.tx, S.ty)], [(q["id"], q["x"], q["y"]) for q in pts], f["lines"], allowed)
            images.append({"file": f"{stem}.png", "alt": f"Map: layout on {h.lower()} land"})
            if a["keep_drafts"]:
                kept.append(keep(S, f"Land {h.lower()}", pts, f"on land {h.lower()}"))
    c0, c1 = cols[0], next((c for c in reversed(cols) if c), None)
    head = (f"On signed land alone {c0['turbines']} turbines give {c0['net_gwh']:.1f} GWh a year" if c0 else "No turbine can stand on signed land alone") + f"; with every parcel of '{heads[-1].lower()}' {c1['turbines']} give {c1['net_gwh']:.1f} GWh."
    return {"headline": head, "tiles": [{"k": h, "v": f"{f['net_gwh']:.1f} GWh" if f else "none", "s": f"{f['turbines']} turbines, {f['capacity_mw']:.1f} MW" if f else ""} for h, f in zip(heads, cols)],
            "tables": tables, "cautions": common_cautions(S, dict(zip(heads, cols))) + record_cautions(S.land, S.site.grid.to_latlon),
            "notes": [x for x in [NOTE_SEARCH, *notes, *(spread_note(h, f) for h, f in zip(heads, cols) if f), NOTE_LINKS, f"Kept as drafts: {', '.join(repr(k) for k in kept)}." if kept else "", NOTE_FULL] if x],
            "files": files, "images": images, "data": {"groups": [{"name": h, "parcels": [q.id for q, k in zip(P, t) if k], "buildable_km2": v, **({k: x for k, x in f.items() if k not in ("x", "y", "host", "net_mwh", "lines", "names", "trace")} if f else {"turbines": 0})}
                                                              for h, t, v, f in zip(heads, sets, km2, cols)], "next": next_, "positions": pos, "drafts": kept},
            "models_used": ["layout:annealing", "layout:fast_wakes", f"wake:{S.site.wake}"]}


def _quick(S, take, n: int) -> tuple:
    """(turbines that find a place, GWh a year by the fast model): best free place first, wakes counted, no search."""
    was, S.homes = S.homes, "report only"
    try:
        p, _ = S.problem(take, n, goal="net")
        idx = search.build(p, np.random.default_rng(0))
        return len(idx), float(p.farm.energy(idx).sum()) * S.site.other / 1000.0
    except OptimiseError:
        return 0, 0.0
    finally:
        S.homes = was


# ---------- examples ----------

def example_project(folder: Path) -> tuple:
    """The invented demo project with a layout, and an invented parcel file over it."""
    from .. import demo, terrain  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        if p.status(step) != "done":
            p.run(step, log=lambda m: None)
    g = terrain.Grid.load(p.folder / "terrain" / "grid.npz")
    return p, land.invented(folder / "parcels_invented.geojson", g.to_latlon)


def _example_owner(folder: Path) -> dict:
    p, f = example_project(folder)
    return {"project": str(p.folder), "parcels": str(f), "out": "Baraka (invented)"}


def _example_signed(folder: Path) -> dict:
    p, f = example_project(folder)
    return {"project": str(p.folder), "parcels": str(f)}


register(Tool(
    "owner_change", "An owner leaves or joins", "Explore",
    "Takes one or more landowners out of a project's layout, or adds them: the turbines lost, those that can be placed again, and a new layout, side by side, with energy, roads, homes, rent and cost; and what each owner is worth to the project.",
    [PROJECT, PARCELS, Param("out", "Owners or parcels that leave", "text", help="Names as in the file, with ';' between them. An owner leaves with every parcel."),
     Param("added", "Owners or parcels that join", "text", help="Names as in the file, with ';' between them."), WHO, TERMS,
     Param("n_turbines", "Turbines wanted", "integer", low=1, high=300, help="Leave empty to keep today's number."), HOMES, *SETBACKS, *COSTS, *CAPS, *ACCESS, RENT_ON, WORDS,
     Param("owner_table", "Show what each owner is worth", "bool", default=True), *SEARCH, KEEP],
    run_owner, gives="Three answers beside today's layout, turbine by turbine, the worth of each owner, maps, and the positions as GeoJSON and KML.", label="Experimental", example=_example_owner))

register(Tool(
    "signed_land", "Layouts on signed land", "Explore",
    "The layout the signed land allows, the one with the land in negotiation, and the one with every parcel, side by side; and what the next signature would bring.",
    [PROJECT, PARCELS, TERMS, Param("n_turbines", "Most turbines", "integer", low=1, high=300, help="Leave empty for today's number."), HOMES, *SETBACKS, *COSTS, *CAPS, *ACCESS, RENT_ON, WORDS, *SEARCH, KEEP],
    run_signed, gives="One table across the states of the agreements, maps, the positions as files, and the owners to see next.", label="Experimental", example=_example_signed))
