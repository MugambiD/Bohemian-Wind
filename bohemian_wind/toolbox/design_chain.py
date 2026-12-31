"""From a layout to the cost of energy in one go: each tool hands its files to the next.

Roads lead to the turbines, the soil is moved along those roads, the foundations are sized, the cables follow the
roads, the substation gets its line to the grid, and the quantities of all of it are priced with the user's own cost
table. Every stage is a run of its own tool, with its own folder and record, so that any of them can be opened, changed
and run again on its own. Where a stage cannot run, the chain says why and goes on with what it has.

Nothing here is new engineering: the methods, limits and tests are those of the tools it runs. What it adds is that no
figure is typed twice, and that what the layout assumed stands beside what the design gives.

[COMPLIANCE] A first sketch for comparing options. Not a design, not a cost estimate for a lender, and not for
financing decisions.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..economics import terms
from ..energy.cost import ROUGH
from . import Param, Tool, ToolError, common, econkit, register
from .review import open_project

STAGES = (("roads", "Access roads", "access_roads"), ("soil", "Earthworks", "earthworks"), ("foundations", "Foundations", "foundations"), ("bill", "Civil quantities", "civil_quantities"),
          ("cables", "Cables between the turbines", "collector_network"), ("grid", "Line to the grid", "grid_connection"), ("costs", "Cost table", "cost_table"), ("cash", "Cost of energy", "cash_flow"))
ELECTRICAL = "electrical"
KEEP, DESIGN = "as the layout assumed", "as this design gives"
CABLE_LAYOUT = "strings"            # the layout most wind farms are built with; the tool shows the others beside it


def _example(folder: Path) -> dict:
    from datetime import date  # noqa: PLC0415

    from ..terrain import metres_per_degree  # noqa: PLC0415
    p = common.example_project(folder, "data", "longterm", "map", "layout", today=date(2026, 11, 18))
    lay = p.result("layout")["positions"]
    mx, my = metres_per_degree(lay[0]["lat"])
    south, west = min(q["lat"] for q in lay), min(q["lon"] for q in lay)
    costs = econkit.example_files(folder)["costs"] if hasattr(econkit, "example_files") else _costs_example(folder)
    return {"project": str(p.folder), "entrance_lat": round(south - 1200.0 / my, 6), "entrance_lon": round(west - 900.0 / mx, 6),
            "connection_lat": round(south - 9000.0 / my, 6), "connection_lon": round(west - 7000.0 / mx, 6), "costs": str(costs), "tariff_per_mwh": 70}


def _costs_example(folder: Path) -> str:
    from . import get  # noqa: PLC0415
    ex = get("cash_flow").example
    made = ex(folder / "costs") if callable(ex) else ex
    return made["costs"]


def _loss_assumed(lay: dict) -> float | None:
    from ..energy import record  # noqa: PLC0415
    rows = [float(r["pct"]) for r in record.assumed_rows(lay)]
    return sum(rows) if rows else None


def _own_losses(lay: dict, cables_pct: float, grid_pct: float, line: str) -> list:
    """The layout's table of losses with its electrical rows replaced by what this design gives. The other rows stay as they are."""
    from ..energy import losses, record  # noqa: PLC0415
    items = losses.from_budget(lay.get("losses"))
    ours = [losses.item("electrical", record.CABLES, cables_pct, losses.CALCULATED, f"load flow over the year, {CABLE_LAYOUT}"),
            losses.item("electrical", record.GRID, grid_pct, losses.CALCULATED, f"load flow over the year, {line}")]
    at = next((i for i, x in enumerate(items) if x.category == ELECTRICAL), len(items))
    return [x for x in items[:at] if x.category != ELECTRICAL] + ours + [x for x in items[at:] if x.category != ELECTRICAL]


def run(a: dict, out: Path, log) -> dict:
    from . import run as run_tool  # noqa: PLC0415
    from ..energy import record  # noqa: PLC0415
    p = open_project(a["project"])
    lay = p.result("layout")
    if not lay:
        raise ToolError("This project has no layout yet: run Layout and energy first.")
    if p.stale_reason("layout"):
        raise ToolError(f"The layout is out of date ({p.stale_reason('layout')}). Run Layout and energy again first.")
    t, pos = lay["turbine"], lay["positions"]
    folder = str(p.folder)
    common.write_csv(out / "turbines.csv", ["name", "latitude", "longitude"], [[q["id"], f"{q['lat']:.6f}", f"{q['lon']:.6f}"] for q in pos])
    turbines = str((out / "turbines.csv").resolve())
    from ..energy import spread  # noqa: PLC0415
    from ..project import ProjectError  # noqa: PLC0415
    try:                                                              # how the layout's own energy is spread over the year: the losses in cables and line rest on it
        year, no_year = spread.of_project(p).source, ""
    except (ProjectError, ValueError, KeyError) as e:
        year, no_year = "", str(e)
    output = {"project": folder} if year else {}
    made, why = {}, {}

    def stage(key: str, values: dict, needs: str = "") -> dict | None:
        i = [s[0] for s in STAGES].index(key)
        title, tool = STAGES[i][1:]
        if needs:
            why[key] = needs
            return None
        log(f"--- {title} ---")
        try:
            rec = run_tool(tool, {k: v for k, v in values.items() if v not in (None, "")}, out=out / f"{i + 1} {title}", log=log, reuse=True, fill=False)
        except (ToolError, ValueError, RuntimeError, OSError) as e:
            why[key] = str(e)
            log(f"  {title}: {e}")
            return None
        made[key] = rec["result"]
        return rec["result"]

    # 1 roads, 2 soil, 3 foundations, 4 their quantities
    from ..workflows import from_project  # noqa: PLC0415
    held = from_project(p)
    kept = {"restrictions": held.get("restrictions")}
    entrance = a.get("entrance_lat") is not None and a.get("entrance_lon") is not None
    ground = {"project": folder, "terrain": a["terrain"]}
    r = stage("roads", {"turbines": turbines, "entrance_lat": a.get("entrance_lat"), "entrance_lon": a.get("entrance_lon"), "existing_roads": a.get("existing_roads"), "max_gradient_pct": a["max_gradient_pct"],
                        "blade_m": float(t["rotor_m"]) / 2.0, "baseline": held.get("baseline"), **kept, **ground},
              "" if entrance or a.get("existing_roads") else "Give the entrance of the site, or a file of existing roads.")
    missed = list(r["data"]["unreached"]) if r else []
    roads = str(out / f"1 {STAGES[0][1]}" / "roads.geojson") if r and r["data"]["total_m"] > 0 else None
    size = {"rated_mw": float(t["rated_kw"]) / 1000.0, "rotor_m": t["rotor_m"], "hub_m": t["hub_m"]}
    soil = {"bearing_kpa": a.get("bearing_kpa"), "friction_deg": a["friction_deg"]}
    stage("soil", {"turbines": turbines, "roads": roads, "max_gradient_pct": a["max_gradient_pct"], **ground})
    stage("foundations", {"turbines": turbines, "roads": roads, **size, **soil, **ground})
    b = stage("bill", {"turbines": turbines, "roads": roads, "max_gradient_pct": a["max_gradient_pct"], "crossings": len(r["data"]["crossings"]) if r else None, **size, **soil, **ground})

    # 5 cables, 6 the line to the grid
    c = stage("cables", {"turbines": turbines, "rated_mw": size["rated_mw"], "substation_lat": a.get("substation_lat"), "substation_lon": a.get("substation_lon"), **output, **kept})
    cab = (c or {}).get("data", {}).get("layouts", {}).get(CABLE_LAYOUT) if c else None
    g, km = None, a.get("line_km")
    if km is None and c and a.get("connection_lat") is not None and a.get("connection_lon") is not None:
        s = c["data"]["substation"]
        from ..terrain import metres_per_degree  # noqa: PLC0415
        mx, my = metres_per_degree(s["lat"])
        km = 1.1 * (((a["connection_lat"] - s["lat"]) * my) ** 2 + ((a["connection_lon"] - s["lon"]) * mx) ** 2) ** 0.5 / 1000.0          # a line is seldom straight: the grid tool's own factor
    g = stage("grid", {"farm_mw": lay["capacity_mw"], "length_km": km, "voltages_kv": a["voltages_kv"], **output, "collector_mvar": cab["charging_mvar"] if cab else None, "collector_loss_pct": cab["loss_year_pct"] if cab else None},
              "" if km else "Give the connection point, or the length of the line.")
    con = record.best_line(g["data"]["connections"]) if g else None

    # the layout's energy with the electrical losses of this design in place of the assumed ones
    held = float(con[1]["held_back_mwh"]) if con else 0.0
    own_gwh = None
    if cab and con and not held:
        from ..energy import losses  # noqa: PLC0415
        own_gwh = record.with_design(lay, cab["loss_year_pct"], con[1]["loss_year_pct"])
        losses.to_csv(_own_losses(lay, cab["loss_year_pct"], con[1]["loss_year_pct"], con[0]), out / "losses.csv")
    as_assumed = record.with_assumed(lay)
    counts = own_gwh if a["losses"] == DESIGN and own_gwh else as_assumed
    given = None if abs(counts / float(lay["p50_gwh"]) - 1.0) < 1e-9 else counts          # the project's own P50 is taken from the project
    counts = counts if given else lay["p50_gwh"]

    # 7 and 8 what it costs, on the user's own table
    quantities = [["road", f"{r['data']['total_m'] / 1000:.3f}", "km"]] if r else []
    quantities += [["cable", f"{cab['cable_m'] / 1000:.3f}", "km"]] if cab else []
    quantities += [["line", f"{km:.3f}", "km"]] if km else []
    qf = out / common.write_csv(out / "quantities.csv", ["item", "quantity", "unit"], quantities) if quantities else None
    bill = str(out / f"4 {STAGES[3][1]}" / "bill_of_quantities.csv") if b else None
    money = {"costs": a.get("costs"), "project": folder, "quantities": str(qf) if qf else None, "civil_bill": bill, "energy_gwh": given}
    no_road = f"No road reaches {', '.join(str(u) for u in missed[:6])}{' and more' if len(missed) > 6 else ''}: a cost without {'it' if len(missed) == 1 else 'them'} would be too low." if missed else ""
    no_costs = no_road if a.get("costs") and no_road else "" if a.get("costs") else "Give your cost table: the tool Cost table writes an empty one to fill in. The program holds no prices."
    k = stage("costs", money, no_costs)
    of_project = {k_: v for k_, v in terms.of(p).items() if k_ in terms.MORE}          # what this form has no field for: every other term of the project
    m = stage("cash", {**of_project, **money, **{k_: a.get(k_) for k_ in (*terms.START, "tariff_per_mwh")}}, no_costs or ("The cost table could not be priced." if not k else ""))

    straight = ((k or {}).get("data", {}).get("quantities", {}).get("road") or {}).get("value") if k and not r else None
    if straight:
        why["roads"] += f" The costs take the layout's shortest straight length instead, {straight:.1f} km: real roads are longer."

    # what the layout assumed, and what the design gives
    beside = []
    assumed = _loss_assumed(lay)
    if cab or con:
        parts = [("cables", cab["loss_year_pct"])] if cab else []
        parts += [("transformers and line", con[1]["loss_year_pct"])] if con else []
        beside.append(["Electrical losses, % of the energy", f"{assumed:g}" if assumed is not None else "not in the table", f"{sum(v for _, v in parts):.2f}", " + ".join(f"{n} {v:.2f}" for n, v in parts)])
    if own_gwh:
        beside.append(["Energy at the grid connection, GWh a year", f"{as_assumed:.2f}", f"{own_gwh:.2f}", f"of {record.into_the_cables(lay):.2f} that enter the cables: the same layout and wakes, and every other loss as it was"])
    rows = []
    for key, title, _tool in STAGES:
        rows.append([title, made[key]["headline"] if key in made else "Not run", why.get(key, "") if key not in made else ""])
    cautions = [f"{title}: {why[key]}" for key, title, _ in STAGES if key in why]
    for key, title, _ in STAGES:
        for w in (made.get(key) or {}).get("cautions") or []:
            cautions.append(f"{title}: {w}")
    if a["losses"] == DESIGN and not own_gwh:
        cautions.append("The electrical losses stay as the layout assumed them: " + ("the line would hold energy back, and that is no loss of a cable." if held else "they need both the cables and the line to the grid."))
    typed = "" if year or not (cab or con) else " The electrical losses do not rest on this project's output but on a wind of A 8 m/s and k 2."
    if typed:
        cautions.insert(0, f"The output of this layout through the year could not be read ({no_year}). The losses in the cables and the line stand on a wind that is not this project's.")
    cur = m["data"]["currency"] if m else ""
    done = [title for key, title, _ in STAGES if key in made]
    figures = {"turbines": len(pos), "capacity_mw": lay["capacity_mw"], "energy_gwh": lay["p50_gwh"], "road_km": r["data"]["total_m"] / 1000 if r else None, "unreached": r["data"]["unreached"] if r else None,
               "cable_km": cab["cable_m"] / 1000 if cab else None, "cable_loss_pct": cab["loss_year_pct"] if cab else None, "line_km": km, "line": con[0] if con else None,
               "line_loss_pct": con[1]["loss_year_pct"] if con else None, "electrical_assumed_pct": assumed, "energy_own_losses_gwh": own_gwh, "energy_for_costs_gwh": counts, "into_the_cables_gwh": record.into_the_cables(lay), "concrete_m3": made["foundations"]["data"]["concrete_m3"] * len(pos) if "foundations" in made else None,
               "terms": {k_: a.get(k_) for k_ in (*terms.START, "tariff_per_mwh")} | of_project if m else None, "lengths": (ROUGH if straight or not cab else "routed lengths") if m else None, "capital": m["data"]["capital"] if m else None, "cost_of_energy": m["data"]["cost_of_energy"] if m else None, "irr_pct": m["data"]["irr_pct"] if m else None, "currency": cur or None}
    end = f"{figures['cost_of_energy']:.1f} {cur} per MWh on your costs{f', with {ROUGH}' if straight or not cab else ''}" if m else "no cost of energy yet, the table below says why"
    bits = [("no road to any turbine" if len(missed) == len(pos) else f"{figures['road_km']:.1f} km of road" + (f", and none to {len(missed)} of the turbines" if missed else "")) if r else "", f"{figures['cable_km']:.1f} km of cable" if cab else "", f"{km:.1f} km of line" if g else ""]
    return {"headline": f"{len(pos)} turbines, {lay['capacity_mw']:.1f} MW: " + ", ".join(x for x in bits if x) + ("; " if any(bits) else "") + end + "." + typed,
            "tiles": [{"k": "Net energy, P50" if lay.get("uncertainty") else "Net energy, indication", "v": f"{counts:.0f} GWh a year", "s": f"{len(pos)} turbines, {lay['capacity_mw']:.1f} MW"},
                      *([{"k": "Roads", "v": f"{figures['road_km']:.1f} km", "s": f"steepest stretch {r['data']['steepest_pct']:.0f} %"}] if r else []),
                      *([{"k": "Cables", "v": f"{figures['cable_km']:.1f} km", "s": f"{cab['loss_year_pct']:.2f} % of the energy lost"}] if cab else []),
                      *([{"k": "Line to the grid", "v": f"{km:.1f} km", "s": f"{con[0]}: {con[1]['loss_year_pct']:.2f} % lost with the transformers"}] if con else []),
                      *([{"k": "Cost of energy", "v": f"{figures['cost_of_energy']:.1f} {cur}/MWh", "s": f"capital {figures['capital'] / 1e6:.1f} million, your costs"}] if m else [])],
            "tables": [{"title": "Stage by stage", "head": ["Stage", "What came out", "Why not"], "rows": rows, "note": "Each stage is a run of its own tool, with its own folder, figures and limits."},
                       *([{"title": "What the layout assumed, and what this design gives", "head": ["Figure", "Assumed in the layout", "This design", "Made of"], "rows": beside,
                           "note": f"The costs rest on {'this design' if a['losses'] == DESIGN and own_gwh else 'the assumed figure'}: one of the two, never both." + (" Layout and energy can count this design's losses in place of the assumed one. The table losses.csv holds them for the tool Losses of the wind farm." if own_gwh else "")}] if beside else [])],
            "cautions": cautions, "notes": ["Example cables, conductors and transformers stand in where you gave none of your own.", "The foundation rests on a rough rule for the loads and on the soil you gave: a geotechnical study decides.",
                                            "The costs are yours. The program holds no price list."],
            "files": [{"file": "turbines.csv", "what": "The positions every stage was given"}, *([{"file": "losses.csv", "what": "The layout's losses with the electrical ones of this design"}] if own_gwh else []), *([{"file": "quantities.csv", "what": "Lengths handed to the cost table"}] if quantities else [])]
            + [{"file": f"{i + 1} {title}/run.json", "what": f"{title}: the full record"} for i, (key, title, _) in enumerate(STAGES) if key in made],
            "data": {**figures, "year_from": year or None, "stages": {key: key in made for key, *_ in STAGES}, "not_run": why, "done": done}}


register(Tool(
    "design_chain", "From the layout to its cost in one go", "Design",
    "Roads, earthworks, foundations, cables, the line to the grid and your own costs, one after the other from a project's layout, each handing its files to the next.",
    [Param("project", "Project", "folder", required=True, help="A project with an up-to-date layout."),
     Param("entrance_lat", "Entrance, latitude", "number", low=-90, high=90, help="Where the road comes in from outside."),
     Param("entrance_lon", "Entrance, longitude", "number", low=-180, high=180),
     Param("existing_roads", "Or existing roads", "file", help="Lines a delivery could use, in place of an entrance."),
     Param("connection_lat", "Connection point, latitude", "number", low=-90, high=90, help="Where the farm meets the grid. Or give the length of the line below."),
     Param("connection_lon", "Connection point, longitude", "number", low=-180, high=180),
     Param("line_km", "Or the length of the line", "number", unit="km", low=0.05, high=500),
     Param("costs", "Your cost table", "file", help="CSV or JSON. The tool Cost table writes an empty one to fill in. Without it the chain stops at the quantities."),
     replace(econkit.TERM["tariff_per_mwh"], help="Optional: gives the return as well."), econkit.TERM["return_pct"],
     *(replace(econkit.TERM[k], advanced=True) for k in ("years", "ageing_pct", "build_pct")),
     Param("losses", "Electrical losses in the costs", "choice", default=KEEP, choices=(KEEP, DESIGN), help="The design needs its cables and its line to the grid for this. The layout itself is not changed."),
     Param("terrain", "Terrain heights", "choice", default="project", choices=("project", "srtm"), words=common.heights("project", "srtm"), advanced=True, help=f"The terrain of the project works offline. Take the public heights when the entrance lies outside it. {common.HEIGHTS_KEPT}"),
     Param("voltages_kv", "Voltages of the line", "text", default="66, 132", advanced=True),
     Param("max_gradient_pct", "Steepest road", "number", default=12.0, unit="%", low=2, high=30, advanced=True),
     Param("substation_lat", "Substation, latitude", "number", low=-90, high=90, advanced=True, help="Leave empty to put it nearest to all the turbines together."),
     Param("substation_lon", "Substation, longitude", "number", low=-180, high=180, advanced=True),
     Param("friction_deg", "Friction angle of the soil", "number", default=30.0, unit="°", low=0, high=50, advanced=True),
     Param("bearing_kpa", "Or the soil's allowable pressure", "number", unit="kPa", low=10, high=5000, advanced=True)],
    run, gives="Every stage's result in one table, the quantities of the whole farm, the losses beside those the layout assumed, and the cost of energy on your costs.", label="Experimental", example=_example))
