"""Access roads to the turbines, routed over the terrain with a limit on the gradient along the road (civil/roads.py)."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..civil import CivilError
from ..civil import roads as road
from . import Param, Tool, ToolError, civilkit, common, keepout, register

CLASSES = (4.0, 8.0, 10.0, 12.0)


def limits(a: dict) -> tuple:
    """(the limits of the roads, a sentence on the blade or nothing)."""
    lim = road.Limits(grade_pct=float(a["max_gradient_pct"]), radius_m=float(a["min_radius_m"]), width_m=float(a["width_m"]), cross_pct=float(a["max_cross_pct"]),
                      hairpins=bool(a["hairpins"]), smooth_m=a.get("smooth_m"), side_cut=float(a["side_cut"]), side_fill=float(a["side_fill"]))
    if not a.get("blade_m"):
        return lim, ""
    b, steer = float(a["blade_m"]), float(a["rear_steering"])
    L = float(a["bogie_share"]) * b
    try:
        need = road.radius_for(float(a["clear_width_m"]), L, b - L, steer=steer)
    except CivilError as e:
        raise ToolError(str(e)) from None
    lim.radius_m = max(lim.radius_m, float(np.ceil(need)))
    return lim, (f"A blade of {b:g} m, held {L:.0f} m apart, needs a curve of about {need:.0f} m to stay inside a cleared strip {float(a['clear_width_m']):g} m wide on a full circle; "
                 f"the roads use {lim.radius_m:.0f} m.")


def assumptions(a: dict, lim, cell: float) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    maker = "The transport and crane requirements of the turbine chosen."
    d = road.Limits()
    rows = [rule_row("Steepest gradient along the road", d.grade_pct, "%", "As in a published wind farm assessment (Ballycar, Ireland, 2024: 12 % or less on most of the site).", maker, run_value=lim.grade_pct),
            rule_row("Least radius of the centre line", d.radius_m, "m", "A working value; give the blade length to work it out.", maker, run_value=lim.radius_m),
            rule_row("Running width", d.width_m, "m", "As in the same assessment.", maker, run_value=lim.width_m),
            rule_row("Steepest ground across the road", d.cross_pct, "%", "FAO Conservation Guide 13/5 cuts the whole width into the hill above 50 to 55 %.", "The civil works contractor.", run_value=lim.cross_pct),
            rule_row("Cells the ground is searched on", 30.0, "m", "The spacing of the public heights.", "A survey.", run_value=round(cell, 1)),
            rule_row("Gradient allowed in a hairpin", d.hairpin_grade_pct, "%", "Gentler than the road, for the pull of a long load.", maker),
            rule_row("A metre of existing road against a new one", d.reuse, "", "Widening and a new surface, not a new road.", "A visit to the road."),
            rule_row("A stream crossing counts as", d.crossing_m, "m of road", "Makes the route avoid needless crossings.", "The drainage design.")]
    return rows_table(rows)


def existing(a: dict, key: str, grid, what: str):
    if not a.get(key):
        return None, None, []
    lines = civilkit.lines_of(a[key], what)
    segs, of = civilkit.segments(lines, grid)
    return segs, of, lines


def plan(a: dict, turbines: list, entrance, grid, log) -> dict:
    """The roads of a site for the tool's inputs: shared by the tools that need them."""
    lim, blade = limits(a)
    closed, kept, rows = None, [], []
    if a.get("baseline"):
        from ..environment import baseline as bl  # noqa: PLC0415
        try:
            base = bl.read(a["baseline"])
        except bl.BaselineError as e:
            raise ToolError(str(e)) from None
        if not base.ok:
            raise ToolError("The baseline has errors: " + bl.first_errors(base))
    elif a.get("restrictions"):
        base = keepout.empty_base()
    if a.get("baseline") or a.get("restrictions"):
        from .infrastructure import constraint_masks  # noqa: PLC0415
        over, rows = keepout.kept_clear(a, base)
        rows = rows + (keepout.of_baseline(a["baseline"], base, over, 170.0, 140.0) if a.get("baseline") else [])
        ends = [(t["x"], t["y"]) for t in turbines + ([entrance] if entrance else [])]
        closed, _, _, kept = constraint_masks(base, grid, 170.0, 140.0, over, rows, float(a["cell_m"]), ends, lim.width_m / 2)
    ex_segs, _, ex_lines = existing(a, "existing_roads", grid, "existing roads")
    st_segs, st_of, st_lines = existing(a, "streams", grid, "streams")
    pts = [(t["x"], t["y"]) for t in turbines]
    start = (entrance["x"], entrance["y"]) if entrance else None
    window = pts + ([start] if start else [])
    kw = dict(cell_m=float(a["cell_m"]), closed=closed, roads=ex_segs, streams=st_segs, stream_km2=0.0 if a["terrain"] == "flat" else float(a["stream_km2"]))
    try:
        g = road.Ground(grid, window, lim, **kw)
        done, net = road.routes(g, pts, [t["name"] for t in turbines], start=start, log=log)
    except CivilError as e:
        raise ToolError(str(e)) from None
    road.give_levels(g, done)
    cut = [r for r in done if r.line is None and not r.joins]
    if cut:
        log("Some turbines have no way in: looking for the reason ...")
        where = {t["name"]: (t["x"], t["y"]) for t in turbines}
        for r, why in zip(cut, road.why_not(grid, window, lim, start if start or ex_segs is not None else pts[0], [where[r.name] for r in cut], **kw)):
            r.why = why
    found = []
    for r in done:
        if r.line is None:
            continue
        for c in road.crossings(r.line.x, r.line.y, r.line.s, g.segs, info=g.seg_info):
            la, lo = grid.to_latlon(c["x"], c["y"])
            found.append({"road": r.name, "s": c["s"], "lat": float(la), "lon": float(lo), "x": c["x"], "y": c["y"],
                          "stream": (st_lines[st_of[c["i"]]][0] or "stream") if g.stream_from == "file" else "drainage line", "area_km2": float(g.seg_info[c["i"]]) if g.seg_info is not None else None})
    return {"limits": lim, "blade": blade, "ground": g, "routes": done, "unreached": cut, "crossings": found, "kept_out": kept, "rows": rows, "existing": ex_lines, "net": net}


def _example(folder: Path) -> dict:
    return civilkit.invented_site(folder)


def _pictures(out: Path, p: dict, turbines: list, entrance, grid) -> list:
    g = p["ground"]
    fig, ax = civilkit.axes("Access roads over the ground", "km east", "km north", size=(8.0, 7.4))
    civilkit.contours(ax, grid, g.x[0], g.x[-1], g.y[0], g.y[-1])
    for q in g.segs:
        ax.plot(q[[0, 2]] / 1000, q[[1, 3]] / 1000, color="#3f8fc4", lw=0.9)
    if g.road.any():
        r, c = np.nonzero(g.road)
        ax.plot(g.x[c] / 1000, g.y[r] / 1000, "s", ms=2, color="#888888", label="Existing road")
    for r in p["routes"]:
        if r.line is not None:
            grade = np.abs(road.profile.gradients(r.line.s, r.line.level))
            ax.plot(r.line.x / 1000, r.line.y / 1000, color="#c8541a", lw=1.8)
            steep = np.append(grade >= 0.8 * p["limits"].grade_pct, False)
            ax.plot(np.where(steep, r.line.x, np.nan) / 1000, np.where(steep, r.line.y, np.nan) / 1000, color="#8c1010", lw=2.6)
    for c in p["crossings"]:
        ax.plot(c["x"] / 1000, c["y"] / 1000, "o", ms=6, mfc="none", mec="#1d5f8a", mew=1.4)
    for t in turbines:
        ax.plot(t["x"] / 1000, t["y"] / 1000, "o", ms=6, color="#222952")
        ax.annotate(t["name"], (t["x"] / 1000, t["y"] / 1000), xytext=(6, 4), textcoords="offset points", fontsize=8)
    if entrance:
        ax.plot(entrance["x"] / 1000, entrance["y"] / 1000, "^", ms=8, color="#008781")
        ax.annotate("Entrance", (entrance["x"] / 1000, entrance["y"] / 1000), xytext=(6, 4), textcoords="offset points", fontsize=8)
    imgs = [{"file": civilkit.save(fig, out / "roads.png"), "alt": "Map of the access roads over the height lines, the stretches near the steepest gradient darker"}]
    lines = [r for r in p["routes"] if r.line is not None]
    if lines:
        r = max(lines, key=lambda q: q.line.length)
        fig, ax = civilkit.axes(f"Along the longest road, to {r.name}", "m along the road", "height, m")
        ax.plot(r.line.s, r.line.ground, color="#8a7a5a", lw=1.2, label="Ground")
        ax.plot(r.line.s, r.line.level, color="#c8541a", lw=1.6, label="Road")
        ax.fill_between(r.line.s, r.line.ground, r.line.level, color="#c8541a", alpha=0.15)
        ax.legend(fontsize=8, frameon=False)
        imgs.append({"file": civilkit.save(fig, out / "profile.png"), "alt": "Height of the ground and of the road along the longest road"})
    return imgs


def run(a: dict, out: Path, log) -> dict:
    gate = civilkit.pair(a, "entrance", "the entrance")
    turbines, extra, grid = civilkit.site(a, [gate], log=log)
    entrance = extra[0] if extra else None
    if entrance is None and not a.get("existing_roads") and len(turbines) < 2:
        raise ToolError("Give the entrance of the site, a file of existing roads, or more than one turbine: a road needs somewhere to come from.")
    p = plan(a, turbines, entrance, grid, log)
    lim, g, done = p["limits"], p["ground"], p["routes"]
    lines = [r for r in done if r.line is not None]
    L = float(a["wheelbase_m"])
    rows, curves, prof, feats = [], [], [], []
    for r in done:
        if r.line is None:
            rows.append([r.name, r.joins or "no route", "–" if r.joins else "none", "–", "–", "–", "–", "–", "–", "–"])
            continue
        ln = r.line
        grade = road.profile.gradients(ln.s, ln.level)
        gap = ln.level - ln.ground
        bends = [c for c in ln.curves if c["angle_deg"] >= 3.0]
        n_x = sum(c["road"] == r.name for c in p["crossings"])
        rows.append([r.name, r.joins, round(ln.length), round(float(np.abs(grade).max()), 1), round(float(np.clip(np.diff(ln.level), 0, None).sum())), round(float(max(0.0, -gap.min())), 1),
                     round(float(max(0.0, gap.max())), 1), sum(c["hairpin"] for c in bends), n_x, "–" if r.turn_deg is None else round(r.turn_deg)])
        for c in bends:
            x, y = ln.at((c["from"] + c["to"]) / 2)
            la, lo = grid.to_latlon(x, y)
            R = c["radius_m"]
            extra_w = road.widening(R, L, c["angle_deg"]) if R > L else None
            sw = road.sweep(R, float(a["bogie_share"]) * float(a["blade_m"]), (1 - float(a["bogie_share"])) * float(a["blade_m"]), steer=float(a["rear_steering"])) if a.get("blade_m") else None
            curves.append([r.name, round(c["from"]), round(c["to"]), round(float(la), 6), round(float(lo), 6), round(R, 1), round(c["angle_deg"]), "hairpin" if c["hairpin"] else "curve",
                           "tighter than asked" if R < 0.98 * lim.radius_m else "", "" if extra_w is None else round(extra_w, 1), "" if sw is None else round(sw["inside"], 1), "" if sw is None else round(sw["outside"], 1)])
        cross = np.abs(-g.gx.ravel()[g.cell_of(ln.x, ln.y)] * np.gradient(ln.y, ln.s) + g.gy.ravel()[g.cell_of(ln.x, ln.y)] * np.gradient(ln.x, ln.s)) * 100.0
        la, lo = grid.to_latlon(ln.x, ln.y)
        gr = np.append(grade, grade[-1])
        prof += [[r.name, round(float(ln.s[i]), 1), round(float(la[i]), 7), round(float(lo[i]), 7), round(float(ln.ground[i]), 2), round(float(ln.level[i]), 2), round(float(gr[i]), 2), round(float(gap[i]), 2), round(float(cross[i]), 1)]
                 for i in range(len(ln.s))]
        feats.append(civilkit.line_feature(grid, ln.x, ln.y, {"part": "Road", "name": f"Road to {r.name}", "to": r.name, "from": r.joins, "length_m": round(ln.length), "steepest_pct": round(float(np.abs(grade).max()), 1)}, z=ln.level))
    for c in p["crossings"]:
        feats.append(civilkit.point_feature(c["lat"], c["lon"], {"part": "Crossing", "name": c["stream"], "road": c["road"], "chainage_m": round(c["s"]), "drains_km2": c["area_km2"] and round(c["area_km2"], 2)}))
    common.write_csv(out / "profile.csv", ["road_to", "chainage_m", "latitude", "longitude", "ground_m", "road_m", "gradient_pct", "road_above_ground_m", "ground_slope_across_pct"], prof)
    common.write_csv(out / "curves.csv", ["road_to", "from_m", "to_m", "latitude", "longitude", "radius_m", "angle_deg", "kind", "check", "widening_m", "blade_sweeps_inside_m", "blade_sweeps_outside_m"], curves)
    common.write_csv(out / "crossings.csv", ["road_to", "chainage_m", "latitude", "longitude", "stream", "drains_km2"],
                     [[c["road"], round(c["s"]), round(c["lat"], 6), round(c["lon"], 6), c["stream"], "" if c["area_km2"] is None else round(c["area_km2"], 2)] for c in p["crossings"]])
    names = civilkit.write_map(out, "roads", "Access roads", feats)
    total = sum(r.line.length for r in lines)
    edges = tuple(e for e in CLASSES if e < lim.grade_pct - 1e-9) + (lim.grade_pct,)
    by = road.classes([r.line for r in lines], edges)
    by = [b for b in by if b[1] is not None or b[2] > 1.0]
    tight = [c for c in curves if c[8]]
    reused = 0.0
    for r in lines:
        on = g.road.ravel()[g.cell_of(r.line.x, r.line.y)]
        reused += float((np.diff(r.line.s) * (on[1:] & on[:-1])).sum())
    deepest = max((float(np.abs(r.line.level - r.line.ground).max()) for r in lines), default=0.0)
    worst = max((float(np.abs(road.profile.gradients(r.line.s, r.line.level)).max()) for r in lines), default=0.0)
    cautions = []
    if p["unreached"]:
        by_why: dict = {}
        for r in p["unreached"]:
            by_why.setdefault(r.why, []).append(r.name)
        cautions += [f"No road was found to {', '.join(names)}: {why}." for why, names in by_why.items()]
        if entrance is None and not a.get("existing_roads"):
            cautions.append(f"The roads were started at {turbines[0]['name']}, for want of an entrance. Give the entrance: that turbine may be the one that is cut off.")
    if p["rows"]:
        from ..environment.restrictions import Turbine  # noqa: PLC0415
        cautions += keepout.still_met(p["rows"], "roads", [(f"The road to {r.name}", np.column_stack([r.line.x, r.line.y])) for r in lines], grid, Turbine(170.0, 140.0, half={"roads": lim.width_m / 2}))
    if a["terrain"] == "flat":
        cautions.append("No terrain heights were used: the lengths are those of flat, open ground.")
    if tight:
        cautions.append(f"{len(tight)} curve(s) came out tighter than {lim.radius_m:.0f} m: see curves.csv.")
    sharp = [r for r in lines if r.turn_deg is not None and r.turn_deg > road.SHARP_DEG + 5]
    if sharp:
        cautions.append("A long load cannot swing into these side roads without turning round first: " + ", ".join(f"{r.name} ({r.turn_deg:.0f}°)" for r in sharp) + ". A turning head or another junction is needed.")
    if deepest > 5:
        cautions.append(f"The road runs up to {deepest:.0f} m above or below the ground to keep its gradient: a longer way or a gentler hairpin may be cheaper than that earthwork.")
    if g.stream_from == "terrain" and p["crossings"]:
        cautions.append(f"The crossings are drainage lines worked out from the terrain (more than {float(a['stream_km2']):g} km² draining to them), not mapped streams. A dry channel counts, and a small one is missed.")
    if grid.res > 35 and a["terrain"] != "flat":
        cautions.append(f"The terrain has cells of {grid.res:.0f} m: gradients and depths are smoother than the ground.")
    notes = ["The gradient is that along the road. The ground across it may be steeper, up to the limit in the table below."]
    if p["blade"]:
        notes.append(p["blade"] + " A tilting blade trailer needs less; junctions, bridges and public roads are not looked at.")
    if g.stream_from == "none" and a["terrain"] != "flat":
        notes.append("No streams were given or found on the terrain: that does not mean that there are none.")
    if p["kept_out"]:
        notes.append("Kept out of: " + "; ".join(p["kept_out"]) + ".")
    tables = [{"title": "The road to each turbine", "head": ["Turbine", "Leaves from", "Length, m", "Steepest, %", "Climb, m", "Deepest cut, m", "Highest fill, m", "Hairpins", "Crossings", "Turn into it, °"], "rows": rows,
               "note": "Each road is counted from where it leaves the entrance or a road already placed, so the lengths add up."},
              {"title": "Length by gradient", "head": ["Gradient, %", "Length, m", "Share, %"],
               "rows": [[f"{x:g} to {y:g}" if y is not None else f"over {x:g}", round(m), round(100 * m / total) if total else 0] for x, y, m in by]}]
    if p["crossings"]:
        tables.append({"title": "Streams crossed", "head": ["Road to", "At, m", "Latitude", "Longitude", "Stream", "Drains, km²"],
                       "rows": [[c["road"], round(c["s"]), round(c["lat"], 5), round(c["lon"], 5), c["stream"], None if c["area_km2"] is None else round(c["area_km2"], 1)] for c in p["crossings"]]})
    tables.append(assumptions(a, lim, g.cell))
    straight = sum(float(np.hypot(r.line.x[-1] - r.line.x[0], r.line.y[-1] - r.line.y[0])) for r in lines)
    n_ok = len(turbines) - len(p["unreached"])
    return {
        "headline": f"{total / 1000:.1f} km of access road reach {n_ok} of {len(turbines)} turbines at no more than {lim.grade_pct:g} % along the road"
                    + (f", with {len(p['crossings'])} stream crossing(s)." if p["crossings"] else "."),
        "tiles": [{"k": "Road in all", "v": f"{total / 1000:.2f} km", "s": (f"{100 * (total / straight - 1):+.0f} % over the straight lines; " if straight else "") + "with the stretch on each pad"},
                  {"k": "Steepest stretch", "v": f"{worst:.1f} %", "s": f"limit {lim.grade_pct:g} %"},
                  {"k": "On existing road", "v": f"{reused / 1000:.2f} km" if g.road.any() else "none given", "s": ""},
                  {"k": "Turbines without a road", "v": str(len(p["unreached"])), "s": "see the reasons" if p["unreached"] else ""},
                  {"k": "Deepest cut or fill", "v": f"{deepest:.1f} m", "s": "at the centre line"}],
        "tables": tables, "cautions": cautions, "notes": notes, "images": _pictures(out, p, turbines, entrance, grid),
        "files": [{"file": names[0], "what": "The roads and crossings, for a GIS program and for the earthworks tool"}, {"file": names[1], "what": "The same for Google Earth"},
                  {"file": "profile.csv", "what": "Every 10 m: ground, road level, gradient, cut or fill"}, {"file": "curves.csv", "what": "Every curve, with its widening and the room a blade takes"},
                  {"file": "crossings.csv", "what": "Where streams are crossed"}],
        "data": {"total_m": total, "straight_m": straight, "steepest_pct": worst, "reused_m": reused, "crossings": p["crossings"], "radius_m": lim.radius_m,
                 "roads": [{"to": r.name, "from": r.joins, "length_m": None if r.line is None else r.line.length, "why": r.why} for r in done],
                 "classes": [[x, y, m] for x, y, m in by], "tight_curves": len(tight), "unreached": [r.name for r in p["unreached"]]},
        "models_used": ["civil:access_roads"]}


ROAD_PARAMS = [
    Param("entrance_lat", "Entrance, latitude", "number", low=-90, high=90, help="Where the road comes in from outside."),
    Param("entrance_lon", "Entrance, longitude", "number", low=-180, high=180),
    Param("existing_roads", "Existing roads", "file", help="Optional: lines a delivery could use. New roads may leave from any of them, and running along one costs less."),
    Param("streams", "Streams and rivers", "file", help="Optional: mapped streams, as lines. Without them, drainage lines are worked out from the terrain."),
    Param("baseline", "Site baseline", "file", help="Optional: roads keep out of nests, sacred sites, wetlands and the like."),
    keepout.param("Roads keep out of its areas without any works."),
    civilkit.TERRAIN, civilkit.PROJECT,
    Param("max_gradient_pct", "Steepest gradient along the road", "number", default=12.0, unit="%", low=2, high=25, help="Provisional. The transport manual of the turbine chosen gives its own."),
    Param("min_radius_m", "Least radius of the curves", "number", default=50.0, unit="m", low=10, high=300, help="On the centre line."),
    Param("blade_m", "Blade length", "number", unit="m", low=10, high=150, help="Optional: works out the radius a blade on a trailer needs, and uses it when it is larger."),
    Param("width_m", "Running width", "number", default=5.0, unit="m", low=2.5, high=15),
    Param("clear_width_m", "Strip kept clear on bends", "number", default=15.0, unit="m", low=5, high=60, advanced=True, help="With a blade length: the strip its whole sweep must stay inside."),
    Param("bogie_share", "Blade held between, share of its length", "number", default=0.6, low=0.3, high=0.95, advanced=True, help="From the front support to the rear axles."),
    Param("rear_steering", "Steering of the rear axles", "number", default=1.0, low=0, high=1, advanced=True, help="1: they follow the front support's circle. 0: fixed axles."),
    Param("wheelbase_m", "Wheelbase of the delivery truck, in all", "number", default=15.0, unit="m", low=4, high=60, advanced=True, help="For the widening of the running surface on curves."),
    Param("max_cross_pct", "Steepest ground across the road", "number", default=50.0, unit="%", low=5, high=120, advanced=True),
    Param("hairpins", "Hairpin bends", "bool", default=True, advanced=True),
    Param("stream_km2", "Land draining to a stream, at least", "number", default=1.0, unit="km²", low=0, high=1000, advanced=True, help="For drainage lines worked out from the terrain; 0 leaves them out."),
    Param("cell_m", "Cells the ground is searched on", "number", default=30.0, unit="m", low=10, high=200, advanced=True),
    Param("smooth_m", "Ground smoothed over", "number", unit="m", low=0, high=500, advanced=True, help="What cut and fill levels out before the gradient is judged. Empty: two cells. 0: not smoothed."),
    Param("side_cut", "Cut slopes, horizontal to 1 vertical", "number", default=1.0, low=0, high=5, advanced=True),
    Param("side_fill", "Fill slopes, horizontal to 1 vertical", "number", default=1.5, low=0.5, high=5, advanced=True)]

register(Tool(
    "access_roads", "Access roads over the terrain", "Design",
    "Roads to every turbine with a limit on the gradient along the road, room for long blades on bends, streams counted and existing roads used again: lengths, profiles, curves, and where no road fits and why.",
    [civilkit.TURBINES, *ROAD_PARAMS], run,
    gives="The roads as GIS files, their profiles and curves, length by gradient, stream crossings, and the turbines no road reaches.", label="Experimental", example=_example))
