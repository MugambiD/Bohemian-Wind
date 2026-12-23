"""Size and quantities of a gravity foundation, and how hard each turbine's position is to build on (civil/foundations.py)."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..civil import CivilError
from ..civil import earthworks as ew
from ..civil import foundations as fd
from . import Param, Tool, ToolError, civilkit, common, register


def assumptions(a: dict) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    r, g = fd.Rules(), fd.Ground()
    maker, soil = "The turbine maker's foundation loads.", "A soil investigation at every position."
    rows = []
    if a.get("moment_mnm") is None:
        rows.append(rule_row("Extreme load over the steady thrust at rated wind", 2.0, "times", "A rough rule for gusts and dynamics.", maker, run_value=float(a["gust_factor"])))
    rows += [rule_row("Safety against overturning", r.overturning, "", "Common in published foundation sizing.", "The design standard of the country."),
             rule_row("Largest eccentricity under the extreme load", r.contact, "of the radius", "Leaves half the base in contact.", "The design standard of the country."),
             rule_row("Safety on the soil's strength", r.bearing, "", "Used when no bearing pressure is typed.", soil, run_value=float(a["bearing_safety"])),
             rule_row("Friction angle of the soil", g.friction_deg, "°", "A medium sand. Your soil may be weaker.", soil, run_value=float(a["friction_deg"])),
             rule_row("Weight of the soil", g.weight_kn_m3, "kN/m³", "Common soil.", soil, run_value=float(a["soil_weight_kn_m3"])),
             rule_row("Depth of the underside", 3.0, "m", "As in a published wind farm assessment (Ballycar, Ireland, 2024).", "The foundation design.", run_value=float(a["depth_m"])),
             rule_row("Steel for each m³ of concrete", 110.0, "kg", "The same assessment: about 100 t for 900 m³.", "The foundation design.", run_value=float(a["steel_kg_m3"]))]
    return rows_table(rows)


def loads_of(a: dict) -> fd.Loads:
    if a.get("moment_mnm") is not None:
        if a.get("vertical_kn") is None or a.get("horizontal_kn") is None:
            raise ToolError("With the moment, give the vertical and the horizontal load too: the maker's foundation loads list all three.")
        return fd.Loads(1000.0 * float(a["moment_mnm"]), float(a["horizontal_kn"]), float(a["vertical_kn"]), "typed", normal=float(a["normal_share"]))
    missing = [k for k in ("rated_mw", "rotor_m", "hub_m") if a.get(k) is None]
    if missing:
        raise ToolError("Give the foundation loads of the turbine, or its rated power, rotor diameter and hub height for a rough rule.")
    return fd.rough_loads(float(a["rated_mw"]), float(a["rotor_m"]), float(a["hub_m"]), float(a["gust_factor"]))


def solve(a: dict) -> tuple:
    """(loads, soil, rules, shape, checks) for a tool's inputs."""
    loads = loads_of(a)
    ground = fd.Ground(a.get("bearing_kpa"), float(a["friction_deg"]), float(a["cohesion_kpa"]), float(a["soil_weight_kn_m3"]), bool(a["water_at_surface"]))
    rules = fd.Rules(bearing=float(a["bearing_safety"]))
    try:
        if a.get("diameter_m") is not None:
            s = fd.shaped(float(a["diameter_m"]), float(a["depth_m"]), float(a["pedestal_m"]))
            return loads, ground, rules, s, fd.check(s, loads, ground, rules)
        return (loads, ground, rules, *fd.size(loads, ground, rules, float(a["depth_m"]), float(a["pedestal_m"])))
    except CivilError as e:
        raise ToolError(str(e)) from None


def quantities(s: fd.Shape, steel_kg_m3: float) -> dict:
    return {"concrete_m3": s.concrete_m3, "steel_t": s.concrete_m3 * steel_kg_m3 / 1000.0, "pit_m3": s.pit_m3(), "backfill_m3": s.pit_m3() - (s.concrete_m3 - np.pi * (s.pedestal_m / 2) ** 2 * s.above_m)}


def positions(a: dict, log) -> tuple:
    """(rows of how hard each position is to build on, the figures)."""
    turbines, _, grid = civilkit.site(a, log=log)
    pad = ew.Pad()
    segs = None
    if a.get("roads"):
        lines = civilkit.lines_of(a["roads"], "roads")
        segs, of = civilkit.segments(lines, grid)
    rows, out = [], []
    for t in turbines:
        slope = float(grid.slope_at(t["x"], t["y"]))
        ax, ay = np.meshgrid(np.arange(-90, 91, 5.0), np.arange(-90, 91, 5.0))
        ring = np.hypot(ax, ay) <= 45.0
        z = grid.sample(t["x"] + ax[ring], t["y"] + ay[ring])
        fall = float(np.ptp(z))
        works = ew.pad_works(lambda x, y, t=t: grid.sample(t["x"] + x, t["y"] + y), pad, ew.Soil(), cell=3.0) if a["terrain"] != "flat" else None
        far = steep = None
        if segs is not None:
            d = segs[:, 2:] - segs[:, :2]
            L2 = np.maximum((d ** 2).sum(axis=1), 1e-9)
            q = np.clip(((t["x"] - segs[:, 0]) * d[:, 0] + (t["y"] - segs[:, 1]) * d[:, 1]) / L2, 0, 1)
            gap = np.hypot(segs[:, 0] + q * d[:, 0] - t["x"], segs[:, 1] + q * d[:, 1] - t["y"])
            far = float(gap.min())
            if far <= 60.0:                                            # the road that serves it: its steepest 100 m
                near = np.array(lines[int(of[int(np.argmin(gap))])][1])
                x, y = grid.to_xy(near[:, 0], near[:, 1])
                s = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
                e = np.arange(0.0, max(s[-1], 100.0) + 1e-9, 100.0)
                zz = grid.sample(np.interp(e, s, x), np.interp(e, s, y))
                steep = float(np.abs(np.diff(zz)).max()) if len(zz) > 1 else 0.0
        fig = {"name": t["name"], "pad_slope_pct": slope, "fall_90m": fall, "road_m": far, "access_gradient_pct": steep, "pad_soil_m3": None if works is None else works["cut"] + works["fill"]}
        out.append(fig)
        rows.append([t["name"], round(slope, 1), fd.class_of("pad_slope_pct", slope), round(fall, 1), "–" if works is None else f"{fig['pad_soil_m3']:,.0f}",
                     "–" if far is None else round(far), fd.class_of("road_m", far), "–" if steep is None else round(steep, 1), fd.class_of("access_gradient_pct", steep)])
    return rows, out


def _example(folder: Path) -> dict:
    a = civilkit.invented_site(folder)
    return {"turbines": a["turbines"], "terrain": "project", "project": a["project"], "rated_mw": 6.0, "rotor_m": 150.0, "hub_m": 105.0, "friction_deg": 30.0}


def _picture(s: fd.Shape, out: Path) -> dict:
    fig, ax = civilkit.axes(f"The size found: {s.diameter_m:.1f} m across, {s.depth_m:g} m deep", "m", "m", size=(8.0, 3.0))
    R, r, d = s.diameter_m / 2, s.pedestal_m / 2, s.depth_m
    x = np.array([-R, R, R, r, r, -r, -r, -R])
    y = np.array([-d, -d, -d + s.edge_m, -d + s.centre_m, s.above_m, s.above_m, -d + s.centre_m, -d + s.edge_m])
    ax.fill_between([-R - 4, R + 4], -d - 1, 0, color="#d9cdb4", alpha=0.6, lw=0)
    ax.fill(x, y, color="#8d949c")
    ax.plot([-R - 4, R + 4], [0, 0], color="#7a6a48", lw=1.0)
    ax.set_aspect("equal")
    return {"file": civilkit.save(fig, out / "foundation.png"), "alt": "Section through the round foundation at the size found"}


def run(a: dict, out: Path, log) -> dict:
    loads, ground, rules, s, c = solve(a)
    q = quantities(s, float(a["steel_kg_m3"]))
    rows, places = positions(a, log) if a.get("turbines") else ([], [])
    n = len(places)
    word = {"overturning": "Overturning", "contact": "Contact under the extreme load", "contact in operation": "Contact in normal operation", "pressure": "Pressure on the soil", "sliding": "Sliding"}
    e_r = c["eccentricity_m"] / (s.diameter_m / 2)
    how = {"overturning": (f"{c['overturning']:.2f}", f"at least {rules.overturning:g}"), "contact": (f"{e_r:.2f} of the radius", f"at most {rules.contact:g}"),
           "contact in operation": (f"{loads.normal * e_r:.2f} of the radius", "at most 0.25"), "pressure": (f"{c['pressure_kpa']:,.0f} kPa", f"at most {c['allowed_kpa']:,.0f} kPa"),
           "sliding": (f"{c['sliding']:.2f}", f"at least {rules.sliding:g}")}
    checks = [[word[k], *how[k], f"{100 * v:.0f} %"] for k, v in c["used"].items()]
    tables = [{"title": "The checks behind the size", "head": ["Check", "Here", "Limit", "Used"], "rows": checks,
               "note": f"Loads at the foot of the tower ({loads.source}): {loads.moment_knm / 1000:,.0f} MNm, {loads.horizontal_kn:,.0f} kN sideways, {loads.vertical_kn:,.0f} kN down. {word[c['governs']]} decides the size."},
              {"title": "Quantities", "head": ["", "Each foundation", "All turbines"], "rows":
               [[k, f"{v:,.0f}", f"{v * n:,.0f}" if n else "–"] for k, v in (("Concrete, m³", q["concrete_m3"]), ("Steel, t", q["steel_t"]), ("Pit, m³", q["pit_m3"]), ("Backfill, m³", q["backfill_m3"]))]}]
    if rows:
        tables.append({"title": "How hard each position is to build on", "head": ["Turbine", "Ground slope, %", "Slope class", "Fall within 45 m, m", "Soil moved for its pad, m³", "To a road, m", "Road class", "Steepest 100 m of its road, %", "Gradient class"], "rows": rows,
                       "note": "Classes: slope up to 10 % gentle, up to 20 % moderate, then steep; road up to 500 m near, up to 2 km some way off, then far; gradient up to 8 % gentle, up to 12 % moderate, then steep. "
                               "Working classes of this program. Each stands on its own: there is no overall score."})
    tables.append(assumptions(a))
    common.write_csv(out / "foundation.csv", ["figure", "value", "unit"],
                     [["diameter", round(s.diameter_m, 2), "m"], ["depth", s.depth_m, "m"], ["thickness_rim", round(s.edge_m, 2), "m"], ["thickness_centre", round(s.centre_m, 2), "m"], ["concrete", round(q["concrete_m3"], 1), "m3"],
                      ["steel", round(q["steel_t"], 1), "t"], ["pit", round(q["pit_m3"], 1), "m3"], ["backfill", round(q["backfill_m3"], 1), "m3"], ["moment", round(loads.moment_knm), "kNm"], ["horizontal", round(loads.horizontal_kn), "kN"],
                      ["vertical", round(loads.vertical_kn), "kN"], ["weight_in_all", round(c["weight_kn"]), "kN"], ["eccentricity", round(c["eccentricity_m"], 3), "m"], ["effective_area", round(c["area_m2"], 1), "m2"],
                      ["pressure", round(c["pressure_kpa"], 1), "kPa"], ["allowed_pressure", round(c["allowed_kpa"], 1), "kPa"]] + [[f"used_{k.replace(' ', '_')}", round(v, 3), "of the limit"] for k, v in c["used"].items()])
    files = [{"file": "foundation.csv", "what": "The size, the loads and every check"}]
    if places:
        common.write_csv(out / "positions.csv", ["turbine", "ground_slope_pct", "slope_class", "fall_within_45m_m", "pad_soil_m3", "to_road_m", "road_class", "road_steepest_pct", "gradient_class"], [[str(v).replace(",", "").replace("–", "") for v in r] for r in rows])
        files.append({"file": "positions.csv", "what": "Every position with its classes"})
    cautions = ["This is a size and a quantity for comparing options, not a foundation design. Fatigue, reinforcement, settlement, stiffness and earthquakes are not checked."]
    if loads.source != "typed":
        cautions.append("The loads come from a rough rule. The maker's foundation loads can differ by half or more: type them when you have them.")
    if a.get("bearing_kpa") is None:
        cautions.append("The strength of the soil comes from the friction, cohesion and weight typed or assumed here. Nobody has tested this ground.")
    if not c["passes"]:
        cautions.append(f"The diameter you set does not pass: {word[c['governs']].lower()} is at {100 * c['used'][c['governs']]:.0f} % of its limit.")
    if not ground.water_at_surface:
        cautions.append("Dry ground is assumed. With water at the surface the foundation weighs less and must be larger: tick the box to see how much.")
    return {
        "headline": f"A round foundation about {s.diameter_m:.1f} m across and {s.depth_m:g} m deep, with {q['concrete_m3']:,.0f} m³ of concrete and {q['steel_t']:,.0f} t of steel" + (f" for each of {n} turbines." if n else "."),
        "tiles": [{"k": "Diameter", "v": f"{s.diameter_m:.1f} m", "s": f"{word[c['governs']].lower()} decides"}, {"k": "Concrete", "v": f"{q['concrete_m3']:,.0f} m³", "s": "each"}, {"k": "Steel", "v": f"{q['steel_t']:,.0f} t", "s": f"{float(a['steel_kg_m3']):g} kg for each m³"},
                  {"k": "Moment at the foot", "v": f"{loads.moment_knm / 1000:,.0f} MNm", "s": loads.source}, {"k": "Pressure on the soil", "v": f"{c['pressure_kpa']:,.0f} kPa", "s": f"{c['allowed_kpa']:,.0f} kPa allowed"}],
        "tables": tables, "cautions": cautions, "images": [_picture(s, out)], "files": files,
        "notes": ["Only a round gravity base is sized. Piles, rock anchors and stiffer or softer ground are other designs.", "Pressure is the load over the effective area of Meyerhof, the part of the base centred on the load."],
        "data": {**{k: float(v) for k, v in q.items()}, "diameter_m": s.diameter_m, "depth_m": s.depth_m, "loads": loads.__dict__, "checks": {k: v for k, v in c.items()}, "positions": places, "turbines": n},
        "models_used": ["civil:gravity_base"]}


SIZE_PARAMS = [
    Param("moment_mnm", "Extreme overturning moment at the foot of the tower", "number", unit="MNm", low=0.01, high=3000, help="From the maker's foundation loads, without load factors. Leave empty for a rough rule."),
    Param("horizontal_kn", "Extreme horizontal load", "number", unit="kN", low=0, high=50000, help="With the moment."),
    Param("vertical_kn", "Weight of the turbine and tower", "number", unit="kN", low=0, high=200000, help="With the moment."),
    Param("rated_mw", "Rated power", "number", unit="MW", low=0.01, high=30, help="For the rough rule."),
    Param("rotor_m", "Rotor diameter", "number", unit="m", low=5, high=400, help="For the rough rule."),
    Param("hub_m", "Hub height", "number", unit="m", low=10, high=300, help="For the rough rule."),
    Param("bearing_kpa", "Pressure the soil may carry", "number", unit="kPa", low=10, high=20000, help="Optional, from a soil report. Empty: worked out from the friction, cohesion and weight below."),
    Param("friction_deg", "Friction angle of the soil", "number", default=30.0, unit="°", low=0, high=50),
    Param("cohesion_kpa", "Cohesion of the soil", "number", default=0.0, unit="kPa", low=0, high=2000),
    Param("soil_weight_kn_m3", "Weight of the soil", "number", default=18.0, unit="kN/m³", low=10, high=28),
    Param("water_at_surface", "Water at the surface", "bool", default=False, help="The foundation then floats in part, and must be larger."),
    Param("depth_m", "Depth of the underside", "number", default=3.0, unit="m", low=1, high=8, advanced=True),
    Param("pedestal_m", "Diameter of the pedestal", "number", default=6.0, unit="m", low=1, high=15, advanced=True),
    Param("diameter_m", "Check this diameter instead", "number", unit="m", low=3, high=60, advanced=True, help="Empty: the least diameter that passes."),
    Param("steel_kg_m3", "Steel for each m³ of concrete", "number", default=110.0, unit="kg", low=0, high=400, advanced=True),
    Param("gust_factor", "Extreme load over the steady thrust at rated wind", "number", default=2.0, low=1, high=5, advanced=True, help="For the rough rule."),
    Param("normal_share", "Load in normal operation, share of the extreme", "number", default=0.5, low=0, high=1, advanced=True, help="With typed loads. In normal operation no edge may lift."),
    Param("bearing_safety", "Safety on the soil's strength", "number", default=3.0, low=1, high=5, advanced=True)]

register(Tool(
    "foundations", "Foundation size and hard positions", "Design",
    "The size, concrete and steel of a round gravity foundation from the turbine's loads and your soil, and each position classed by its slope, its road and its access gradient.",
    [Param("turbines", "Turbine positions", "file", help=f"Optional: classes every position. One point per turbine: {common.POINT_FILES}."), *SIZE_PARAMS,
     Param("roads", "Roads", "file", help="Optional: the roads.geojson of the access roads tool, or existing roads."), civilkit.TERRAIN, civilkit.PROJECT], run,
    gives="Diameter, concrete, steel and pit of a foundation with the check that decides it, and the classes of every position with no overall score.", label="Experimental", example=_example))
