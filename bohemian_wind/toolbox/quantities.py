"""The bill of quantities of the civil works, priced with the user's own rates (civil/bill.py)."""
from __future__ import annotations

import csv
from dataclasses import replace
from pathlib import Path

import numpy as np

from ..civil import bill
from . import Param, Tool, ToolError, civilkit, common, earthworks, foundations, register

RATES = (("rate_road_m", "Road formation and drainage", "a metre"), ("rate_stone_m3", "Stone, placed", "a m³"), ("rate_topsoil_m3", "Topsoil, stripped and kept", "a m³"), ("rate_cut_m3", "Cut", "a m³"),
         ("rate_fill_m3", "Fill, compacted", "a m³"), ("rate_away_m3", "Soil taken away", "a m³ in the ground"), ("rate_bring_m3", "Soil brought in", "a m³ in the ground"), ("rate_concrete_m3", "Concrete, placed", "a m³"),
         ("rate_steel_t", "Steel, fixed", "a tonne"), ("rate_crossing", "Stream crossing", "each"))
BILL = "bill_of_quantities.csv"
TOTAL = "Total with contingency"


def read_total(path) -> tuple:
    """(total with contingency, currency) of a bill this tool wrote."""
    p = Path(path)
    with p.open(newline="", encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    got = next((r for r in rows if (r.get("item") or "").strip() == TOTAL), None)
    if got is None or not got.get("amount"):
        raise ToolError(f"{p.name} is not a bill of quantities with a total: run the civil quantities tool with your rates and give its {BILL}.")
    return float(got["amount"]), (got.get("currency") or "").strip()


def _example(folder: Path) -> dict:
    a = earthworks._example(folder)                                         # noqa: SLF001
    invented = dict(zip((k for k, *_ in RATES), (100.0, 40.0, 5.0, 8.0, 10.0, 6.0, 15.0, 250.0, 2000.0, 20000.0)))
    return {**a, "rated_mw": 6.0, "rotor_m": 150.0, "hub_m": 105.0, "crossings": 2, "redraws": 5, "contingency_pct": 20.0, **invented}


def run(a: dict, out: Path, log) -> dict:
    turbines, _, grid = civilkit.site(a, log=log)
    n, cur = len(turbines), str(a.get("currency") or "USD")[:8]
    e = earthworks.compute(a, turbines, grid, log)
    soil, pad = e["soil"], e["pad"]
    add = lambda works, k: float(sum(np.sum(w[k]) for w in works))      # noqa: E731
    road = {k: add(e["works"], k) for k in ("cut", "fill", "strip")} if e["works"] else None
    pads = {k: add(e["pads"].values(), k) for k in ("cut", "fill", "strip")}
    size = None
    if a.get("concrete_m3") is not None or a.get("steel_t") is not None:
        if a.get("concrete_m3") is None or a.get("steel_t") is None:
            raise ToolError("Give both the concrete and the steel of a foundation, or neither.")
        size = {"concrete_m3": float(a["concrete_m3"]), "steel_t": float(a["steel_t"]), "pit_m3": 0.0, "backfill_m3": 0.0}
    elif a.get("moment_mnm") is not None or a.get("diameter_m") is not None or a.get("rated_mw") is not None:
        size = foundations.quantities(foundations.solve(a)[3], float(a["steel_kg_m3"]))
    found = 0
    if a.get("roads"):
        found = sum(f.kind == "point" and str(f.props.get("part", "")) == "Crossing" for f in common.features(a["roads"]))
    crossings = int(a["crossings"]) if a.get("crossings") is not None else found
    road_m = sum(float(w["road"]["s"][-1]) for w in e["works"])
    level = pad.distance(*np.meshgrid(np.arange(-120, 120, 0.5) + 0.25, np.arange(-120, 120, 0.5) + 0.25), 0.0) <= 0
    pad_m2 = float(level.sum()) * 0.25
    spare = sum(v["cut"] - v["fill"] / (1 - soil.shrink) for v in (road, pads) if v)
    if size:                                                                # what the concrete displaces is left over too
        spare += n * (size["pit_m3"] - size["backfill_m3"] / (1 - soil.shrink))
    lines = bill.quantities(roads=road, pads=pads, foundations=size, turbines=n, crossings=crossings, road_m=road_m, width_m=float(a["width_m"]), road_stone_m=float(a["road_stone_m"]), pad_m2=pad_m2,
                            pad_stone_m=float(a["pad_stone_m"]), spare_m3=spare)
    lines = [replace(x, rate=None if a.get(x.rate_key) is None else float(a[x.rate_key])) for x in lines]
    s = bill.add_up(lines, float(a["contingency_pct"]))
    priced = any(x.rate is not None for x in lines)
    money = lambda v: f"{v:,.0f}"      # noqa: E731
    ranges = _earth(e, spare, sum(v["cut"] - v["fill"] / (1 - soil.shrink) for v in (road, pads) if v))
    more = lambda x: [ranges.get((x.part, x.what), "")] if ranges else []      # noqa: E731
    rows = [[x.part, x.what, x.unit, f"{x.quantity:,.0f}", *more(x), "no rate" if x.rate is None else f"{x.rate:,.2f}", "–" if x.amount is None else money(x.amount)] for x in lines]
    table = [[x.part, x.what, x.unit, round(x.quantity, 2), "" if x.rate is None else x.rate, "" if x.amount is None else round(x.amount, 2), cur] for x in lines]
    if priced:
        gap = [""] * (1 + bool(ranges))
        rows += [["", "Works", "", *gap, "", money(s["works"])], ["", f"Contingency, {float(a['contingency_pct']):g} %", "", *gap, "", money(s["contingency"])], ["", TOTAL, "", *gap, "", money(s["total"])]]
        table += [["", "Works", "", "", "", round(s["works"], 2), cur], ["", "Contingency", "%", float(a["contingency_pct"]), "", round(s["contingency"], 2), cur], ["", TOTAL, "", "", "", round(s["total"], 2), cur]]
    common.write_csv(out / BILL, ["part", "item", "unit", "quantity", "rate", "amount", "currency"], table)
    band = None
    if priced and len(e["draws"]) and any(a.get(k) is not None for k in ("rate_cut_m3", "rate_fill_m3", "rate_away_m3", "rate_bring_m3")):
        rate = lambda k: float(a[k]) if a.get(k) is not None else 0.0      # noqa: E731
        d = e["draws"]
        cut, fill = d[:, 0] + d[:, 2], d[:, 1] + d[:, 3]
        left = cut - fill / (1 - soil.shrink) + (n * (size["pit_m3"] - size["backfill_m3"] / (1 - soil.shrink)) if size else 0.0)
        soil_cost = lambda c, f, q: c * rate("rate_cut_m3") + f * rate("rate_fill_m3") + np.maximum(q, 0) * rate("rate_away_m3") + np.maximum(-q, 0) * rate("rate_bring_m3")      # noqa: E731
        c0, f0 = pads["cut"] + (road["cut"] if road else 0.0), pads["fill"] + (road["fill"] if road else 0.0)
        move = (soil_cost(cut, fill, left) - soil_cost(c0, f0, spare)) * (1 + float(a["contingency_pct"]) / 100.0)
        band = [float(s["total"] + np.quantile(move, q)) for q in (0.1, 0.9)]
    cautions = []
    if not priced:
        cautions.append("No rate was typed: these are quantities alone. The program holds no price list.")
    elif s["without_rate"]:
        cautions.append("Not in the sum, for want of a rate: " + "; ".join(s["without_rate"]) + ".")
    if not e["works"]:
        cautions.append("No roads were given: the bill holds none. Give the roads.geojson of the access roads tool.")
    if size is None:
        cautions.append("No foundations are in the bill: give the loads or the size of the turbine, or type the concrete and steel of one.")
    if a["terrain"] == "flat":
        cautions.append("No terrain heights were used, so there is no cut or fill.")
    elif band:
        cautions.append(f"The range of the total is that of 8 of 10 redraws of the heights with their published error, and of nothing else: not of your rates. The amounts in the bill stand on the heights as given, {money(s['total'])} {cur}"
                        + (", which are smooth between their cells: a lower figure." if s["total"] < band[0] else "."))
    else:
        cautions.append(f"The cut and fill come from heights with cells of {grid.res:.0f} m" + (": the bill gives the range of 8 of 10 redraws with their published error beside each." if ranges else
                                                                                               ": see the earthworks tool for how far they can be trusted."))
    tables = [{"title": "Bill of quantities", "head": ["Part", "Item", "Unit", "Quantity", *(["With the error of the heights"] if ranges else []), f"Your rate, {cur}", f"Amount, {cur}"], "rows": rows,
               "note": ("The quantities and the amounts stand on the heights as given. " if ranges else "") + "Every rate is yours. Left out: land, public roads and bridges, fences, buildings, cables and their trenches, the substation, design, supervision and tax."}]
    if priced:
        tables.append({"title": "By part", "head": ["Part", f"Amount, {cur}", "Share, %"], "rows": [[k, money(v), f"{100 * v / s['works']:.0f}" if s["works"] else "–"] for k, v in s["parts"].items()]})
    tables.append(assumptions(a))
    total = f"{civilkit.span(*band)} {cur}" if band else f"{money(s['total'])} {cur}"
    return {"headline": (f"The civil works for {n} turbines come to {total} with your rates and {float(a['contingency_pct']):g} % contingency" + (", without the items that have no rate" if s["without_rate"] else "")
                         + (f": the range is that of the heights, which as given make {money(s['total'])} {cur}." if band else ".")) if priced else
            f"Quantities of the civil works for {n} turbines: {road_m / 1000:.1f} km of road beside the pads, {n} crane pads" + (f" and {n * size['concrete_m3']:,.0f} m³ of concrete." if size else "."),
            "tiles": [{"k": "Roads", "v": f"{road_m / 1000:.2f} km", "s": f"without the stretch on each pad; {crossings} stream crossing(s)"}, {"k": "Stone", "v": f"{sum(x.quantity for x in lines if x.rate_key == 'rate_stone_m3'):,.0f} m³", "s": "roads and pads"},
                      {"k": "Concrete", "v": f"{n * size['concrete_m3']:,.0f} m³" if size else "not given", "s": f"{n * size['steel_t']:,.0f} t of steel" if size else ""},
                      {"k": "Total", "v": total if priced else "no rates typed", "s": (f"{money(s['total'])} on the heights as given" if band else f"{money(s['total'] / n)} a turbine") if priced else ""}],
            "tables": tables, "cautions": cautions, "files": [{"file": BILL, "what": "The bill, for a spreadsheet and for the cost of energy tool"}],
            "notes": [f"The cost of energy tool can add this total to the capital cost: give it this {BILL}. Then leave the civil works out of the cost per MW you type there."],
            "data": {"lines": [{**x.__dict__, "amount": x.amount} for x in lines], **s, "currency": cur, "band": band, "road_m": road_m, "crossings": crossings, "pad_m2": pad_m2, "turbines": n},
            "models_used": ["civil:earthworks"] + (["civil:gravity_base"] if size and a.get("concrete_m3") is None else [])}


def _earth(e: dict, spare: float, ground: float) -> dict:
    """The range of the lines that rest on the heights, in words: {(part, item): text}. spare: the soil left over in all; ground: the share
    of it that the roads and pads leave, for the rest does not change with the heights."""
    d = e["draws"]
    if not len(d):
        return {}
    left = d[:, 0] + d[:, 2] - (d[:, 1] + d[:, 3]) / (1 - e["soil"].shrink) + spare - ground
    of = {("Roads", "Cut"): d[:, 0], ("Roads", "Fill, compacted"): d[:, 1], ("Crane pads", "Cut"): d[:, 2], ("Crane pads", "Fill, compacted"): d[:, 3],
          ("Soil", "Taken away"): np.maximum(left, 0.0), ("Soil", "Brought in"): np.maximum(-left, 0.0)}
    return {k: civilkit.span(np.quantile(v, 0.1), np.quantile(v, 0.9)) for k, v in of.items()}


def assumptions(a: dict) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    lab = "The pavement design, from the bearing strength of the ground."
    return rows_table([rule_row("Stone on the roads", 0.30, "m", "The thin end of the 0.3 to 0.9 m in a published wind farm assessment (Ballycar, Ireland, 2024).", lab, run_value=float(a["road_stone_m"])),
                       rule_row("Stone on the crane pads", 0.50, "m", "Within the same range.", lab, run_value=float(a["pad_stone_m"])),
                       rule_row("Contingency", 20.0, "per cent", "For what a first look cannot see.", "A design and tenders.", run_value=float(a["contingency_pct"]))])


register(Tool(
    "civil_quantities", "Civil works: quantities and your rates", "Design",
    "The bill of quantities of roads, crane pads, foundations and stream crossings, times the rates you type, with a contingency. The program holds no price list.",
    [civilkit.TURBINES, *[replace(p, default=10) if p.key == "redraws" else p for p in earthworks.WORK_PARAMS],
     *[Param(k, f"{t}, {u}", "number", low=0, high=1e7, help="Your rate. Empty: the quantity is listed and left out of the sum.") for k, t, u in RATES],
     Param("contingency_pct", "Contingency", "number", default=20.0, unit="%", low=0, high=200),
     Param("currency", "Currency", "text", default="USD"),
     Param("crossings", "Stream crossings", "integer", low=0, high=1000, help="Empty: those marked in the roads file."),
     Param("road_stone_m", "Stone on the roads", "number", default=0.30, unit="m", low=0, high=2, advanced=True),
     Param("pad_stone_m", "Stone on the crane pads", "number", default=0.50, unit="m", low=0, high=2, advanced=True),
     Param("concrete_m3", "Concrete of one foundation", "number", unit="m³", low=0, high=10000, help="Optional: type it with the steel instead of working out a size."),
     Param("steel_t", "Steel of one foundation", "number", unit="t", low=0, high=2000),
     *foundations.SIZE_PARAMS], run,
    gives="Every item with its quantity, your rate and the amount, the total with contingency, and the bill as a file the cost of energy tool reads.", label="Experimental", example=_example))
