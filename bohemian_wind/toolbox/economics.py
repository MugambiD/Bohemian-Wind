"""Project economics from the user's own figures: cost of energy, the tariff that breaks even, and the price of a choice.

    cost of energy = (capital cost x capital recovery factor + yearly running cost) / yearly energy
    recovery factor = r (1 + r)^n / ((1 + r)^n - 1) for the return r you set and a life of n years

The cost of energy at the return you set is the tariff at which the project just earns that return. With a tariff, the
return it gives is the r at which the yearly income after running costs repays the capital over the life.
The program holds no price list: every cost is the user's.

Turbines of different makers cost very different amounts, while the rest of a wind farm (roads, foundations, cables,
cranes, the grid line) costs much the same. So the turbine's own price can be given apart, and a second turbine priced
beside the first with everything else unchanged.

[COMPLIANCE] A developer's first figure for comparing options. It is not a financial model: no tax, debt, inflation,
ageing or grid charges. It must not be used for financing decisions.
"""
from __future__ import annotations

from pathlib import Path

from .. import layouts
from ..energy import cost
from . import Param, Tool, ToolError, common, register
from .review import open_project


def recovery(return_pct: float, years: float) -> float:
    return cost.Costs(1.0, years=years, discount_pct=return_pct).recovery


def price(mw: float, gwh: float, capex_per_mw: float, other_capex: float, opex_mw_year: float, opex_mwh: float, years: float, return_pct: float) -> dict:
    mwh = 1000.0 * gwh
    capital = capex_per_mw * mw + other_capex
    running = opex_mw_year * mw + opex_mwh * mwh
    yearly = capital * recovery(return_pct, years) + running
    return {"capital": capital, "running": running, "yearly_cost": yearly, "cost_per_mwh": yearly / mwh}


def return_of(capital: float, income: float, years: float) -> float | None:
    """The yearly return (%) at which a level income repays the capital over the life; None when it never repays it."""
    if income <= 0 or income * years < capital:
        return None
    lo, hi = 0.0, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        if capital * recovery(mid, years) < income:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def _example(folder: Path) -> dict:
    return {"capacity_mw": 60.0, "energy_gwh": 200.0, "capex_per_mw": 1_400_000.0, "opex_per_mw_year": 40_000.0, "other_capex": 6_000_000.0, "tariff_per_mwh": 80.0}


def run(a: dict, out: Path, log) -> dict:
    cur = str(a.get("currency") or "USD")[:8]
    works = None
    if a.get("civil_bill"):                                     # the user's own bill of the civil works, added to the other capital cost
        from .quantities import read_total  # noqa: PLC0415
        works, theirs = read_total(a["civil_bill"])
        if theirs and theirs != cur:
            raise ToolError(f"The bill of the civil works is in {theirs} and this run is in {cur}: set the same currency.")
        a = {**a, "other_capex": float(a["other_capex"]) + works}
    p = open_project(a["project"]) if a.get("project") else None
    lay = p.result("layout") if p else None
    if p and not lay and (a.get("capacity_mw") is None or a.get("energy_gwh") is None):
        raise ToolError("This project has no layout yet: run Layout and energy, or give the capacity and the yearly energy here.")
    mw = float(a["capacity_mw"]) if a.get("capacity_mw") is not None else float(lay["capacity_mw"]) if lay else None
    gwh = float(a["energy_gwh"]) if a.get("energy_gwh") is not None else float(lay["p50_gwh"]) if lay else None
    if not mw or not gwh:
        raise ToolError("Give a project, or the capacity in MW and the yearly energy in GWh.")
    capex, opex, var = float(a["capex_per_mw"]), float(a["opex_per_mw_year"]), float(a["opex_per_mwh"])
    n, r, tariff = float(a["years"]), float(a["return_pct"]), a.get("tariff_per_mwh")
    link_rate = float(a["link_per_m"])
    own = a.get("capacity_mw") is None and a.get("energy_gwh") is None and lay is not None
    link_m = cost.tree_length([q["x"] for q in lay["positions"]], [q["y"] for q in lay["positions"]]) if own else 0.0
    extra = float(a["other_capex"]) + link_rate * link_m
    m = price(mw, gwh, capex, extra, opex, var, n, r)
    money = lambda v: f"{v:,.0f} {cur}"      # noqa: E731
    per = lambda v: f"{v:,.1f} {cur}"        # noqa: E731
    head = f"The project breaks even at {per(m['cost_per_mwh'])} per MWh: that earns {r:g} % a year over {n:g} years, on the costs you gave."
    tiles = [{"k": "Break-even tariff", "v": f"{per(m['cost_per_mwh'])} per MWh", "s": f"the cost of energy at a return of {r:g} %"},
             {"k": "Capital cost", "v": money(m["capital"]), "s": f"{mw:g} MW"}, {"k": "Running cost", "v": money(m["running"]), "s": "a year"},
             {"k": "Energy used here", "v": f"{gwh:,.1f} GWh", "s": ("a year, the P50" if p.measured() else "a year, an indication: no wind measured") if own else "a year, as given"}]
    got = None
    if tariff is not None:
        income = float(tariff) * 1000.0 * gwh
        left = income - m["running"]
        got = return_of(m["capital"], left, n)
        tiles += [{"k": f"At {per(float(tariff))} per MWh", "v": f"{got:.1f} % a year" if got is not None else "not repaid", "s": "return before tax and debt" if got is not None else f"the income does not repay the capital in {n:g} years"},
                  {"k": "Simple payback", "v": f"{m['capital'] / left:.1f} years" if left > 0 else "never", "s": "capital over yearly income after running costs"}]
        head += (f" At {per(float(tariff))} it returns {got:.1f} % a year." if got is not None else f" At {per(float(tariff))} it does not repay its capital in {n:g} years.")
    second, a_name, b_name = None, str(a.get("turbine_name") or "First turbine")[:40], str(a.get("second_name") or "Second turbine")[:40]
    first_price, b_price = a.get("turbine_per_mw"), a.get("second_per_mw")
    if first_price is not None and float(first_price) > capex:
        raise ToolError("The turbine's price per MW is more than the capital cost per MW, which holds everything built.")
    if b_price is not None:
        if first_price is None:
            raise ToolError("To price a second turbine, give the first turbine's own price per MW too: the program needs to know what the rest costs.")
        rest = capex - float(first_price)
        b_gwh = float(a["second_energy_gwh"]) if a.get("second_energy_gwh") is not None else gwh
        b_opex = float(a["second_opex_per_mw_year"]) if a.get("second_opex_per_mw_year") is not None else opex
        q = price(mw, b_gwh, rest + float(b_price), extra, b_opex, var, n, r)
        second = {"name": b_name, "turbine_per_mw": float(b_price), "energy_gwh": b_gwh, **q}
        less = 100 * (q["cost_per_mwh"] / m["cost_per_mwh"] - 1)
        tiles.insert(1, {"k": f"With {b_name}", "v": f"{per(q['cost_per_mwh'])} per MWh", "s": f"{less:+.0f} % against {a_name}"})
        head += f" With {b_name} at {money(float(b_price))} per MW it breaks even at {per(q['cost_per_mwh'])} per MWh ({less:+.0f} %)."
    change = []
    for label, kw in (("Yearly energy", "gwh"), ("Capital cost", "cap"), ("Running cost", "run")):
        row = [label]
        for f in (0.8, 0.9, 1.0, 1.1, 1.2):
            q = price(mw, gwh * (f if kw == "gwh" else 1), capex * (f if kw == "cap" else 1), extra * (f if kw == "cap" else 1),
                      opex * (f if kw == "run" else 1), var * (f if kw == "run" else 1), n, r)
            row.append(f"{q['cost_per_mwh']:,.1f}")
        change.append(row)
    returns = [[f"{x:g} %", f"{price(mw, gwh, capex, extra, opex, var, n, x)['cost_per_mwh']:,.1f}"] for x in sorted({max(0.0, r - 4), max(0.0, r - 2), r, r + 2, r + 4})]
    tables = [{"title": f"What moves the break-even tariff, {cur} per MWh", "head": ["If this changes by", "−20 %", "−10 %", "as given", "+10 %", "+20 %"], "rows": change},
              {"title": "For another return", "head": ["Return a year", f"Break-even tariff, {cur} per MWh"], "rows": returns}]
    if second:
        f0 = float(first_price)
        tables.insert(0, {"title": f"Two turbines side by side, {cur}", "head": ["", a_name, b_name],
                          "rows": [["Turbine, per MW", f"{f0:,.0f}", f"{second['turbine_per_mw']:,.0f}"],
                                   ["Everything else, per MW", f"{capex - f0:,.0f}", f"{capex - f0:,.0f}"],
                                   ["Capital cost, in all", f"{m['capital']:,.0f}", f"{second['capital']:,.0f}"],
                                   ["Running cost a year", f"{m['running']:,.0f}", f"{second['running']:,.0f}"],
                                   ["Energy a year, GWh", f"{gwh:,.1f}", f"{second['energy_gwh']:,.1f}"],
                                   ["Break-even tariff per MWh", f"{m['cost_per_mwh']:,.1f}", f"{second['cost_per_mwh']:,.1f}"]],
                          "note": "Both prices are yours. Ask each maker for a quote for this site: prices differ by region, contract scope and transport."})
    scen = []
    if own:
        for x in layouts.listing(p):
            k = layouts.kept(p, x["name"])
            f = (k or {}).get("figures") or {}
            if not f.get("p50_gwh"):
                continue
            length = cost.tree_length([q["x"] for q in k["positions"]], [q["y"] for q in k["positions"]])
            q = price(f["capacity_mw"], f["p50_gwh"], capex, float(a["other_capex"]) + link_rate * length, opex, var, n, r)
            scen.append({"name": x["name"], "mw": f["capacity_mw"], "gwh": f["p50_gwh"], "cost_per_mwh": q["cost_per_mwh"], "yearly_cost": q["yearly_cost"]})
        if len(scen) > 1:
            first = scen[0]
            rows = [[s["name"], f"{s['mw']:,.1f}", f"{s['gwh']:,.1f}", f"{s['cost_per_mwh']:,.1f}", "–" if s is first else f"{s['gwh'] - first['gwh']:+,.1f}",
                     "–" if s is first else (f"{(float(tariff) * 1000 * (s['gwh'] - first['gwh'])) - (s['yearly_cost'] - first['yearly_cost']):+,.0f}" if tariff is not None else "give a tariff")] for s in scen]
            tables.append({"title": "The price of a choice: the kept scenarios", "head": ["Scenario", "MW", "GWh a year", f"Cost of energy, {cur} per MWh", f"Energy against {first['name']}, GWh",
                           f"Worth against {first['name']}, {cur} a year"], "rows": rows,
                           "note": "Worth: the change in yearly income at your tariff, less the change in yearly cost at the return you set."})
    common.write_csv(out / "economics.csv", ["figure", "value", "unit"],
                     [["capacity", mw, "MW"], ["energy", gwh, "GWh a year"], ["capital_cost", round(m["capital"], 2), cur], ["running_cost", round(m["running"], 2), f"{cur} a year"],
                      ["break_even_tariff", round(m["cost_per_mwh"], 4), f"{cur} per MWh"], ["return_set", r, "% a year"], ["life", n, "years"]]
                     + ([["second_turbine_break_even_tariff", round(second["cost_per_mwh"], 4), f"{cur} per MWh"], ["second_turbine_capital_cost", round(second["capital"], 2), cur]] if second else [])
                     + ([["tariff", float(tariff), f"{cur} per MWh"], ["return_at_tariff", "" if got is None else round(got, 4), "% a year"]] if tariff is not None else []))
    cautions = ["This is not a financial model: no tax, debt, inflation, ageing or grid charges are in it. It must not be used for financing decisions."]
    if second and a.get("second_energy_gwh") is None:
        cautions.append(f"{b_name} is given the same energy as {a_name}. Another turbine has another power curve, noise and availability: run the layout with it, then give its own energy here.")
    if second and a.get("second_opex_per_mw_year") is None:
        cautions.append(f"{b_name} is given the same running cost as {a_name}. Service, spare parts and warranty differ between makers.")
    if works is not None:
        cautions.append(f"The bill of the civil works adds {works:,.0f} {cur}. The capital cost per MW must then hold everything but those works, or they are counted twice.")
    if lay and own and not lay.get("uncertainty"):
        cautions.append("Nobody measured the wind here: the energy is an indication, and so is every figure that rests on it.")
    if p and own and p.status("layout") != "done":
        cautions.append("The layout is out of date with its settings: run Layout and energy again before using these figures.")
    return {"headline": head, "tiles": tiles, "tables": tables, "cautions": cautions,
            "notes": ["Every cost is yours: the program holds no price list. Costs and tariff stay level over the life, in today's money.",
                      f"Capital recovery factor {recovery(r, n):.5f} ({r:g} % over {n:g} years)."
                      + (f" Cables and roads: {link_m / 1000:.1f} km along the shortest tree between the turbines, at {link_rate:g} {cur} a metre." if link_rate and link_m else "")],
            "files": [{"file": "economics.csv", "what": "The figures"}],
            "data": {**m, "capacity_mw": mw, "energy_gwh": gwh, "return_at_tariff_pct": got, "scenarios": scen, "currency": cur, "second": second}, "models_used": []}


register(Tool(
    "project_economics", "Cost of energy and break-even tariff", "Decide",
    "From your own costs: the tariff at which a project breaks even, the return a tariff gives, what moves it, and what each kept scenario costs.",
    [Param("project", "Project folder", "folder", help="Optional: takes the capacity, the P50 energy and the kept scenarios from it."),
     Param("capacity_mw", "Capacity", "number", unit="MW", low=0.01, high=100000, help="Leave empty to take the project's."),
     Param("energy_gwh", "Energy a year", "number", unit="GWh", low=0.001, high=1000000, help="After every loss. Leave empty to take the project's P50."),
     Param("capex_per_mw", "Capital cost per MW", "number", required=True, low=0, high=1e9, help="Everything built, for each MW installed, in your currency."),
     Param("turbine_per_mw", "Of that, the turbine itself, per MW", "number", low=0, high=1e9, help="Optional: the maker's price. Needed to price a second turbine."),
     Param("second_per_mw", "A second turbine, price per MW", "number", low=0, high=1e9, help="Optional: another maker's price, with everything else unchanged."),
     Param("turbine_name", "Name of the first turbine", "text", default="First turbine", advanced=True),
     Param("second_name", "Name of the second turbine", "text", default="Second turbine", advanced=True),
     Param("second_energy_gwh", "Energy a year with the second turbine", "number", unit="GWh", low=0.001, high=1000000, advanced=True, help="Leave empty to use the same."),
     Param("second_opex_per_mw_year", "Running cost of the second turbine, per MW and year", "number", low=0, high=1e8, advanced=True, help="Leave empty to use the same."),
     Param("opex_per_mw_year", "Running cost per MW and year", "number", default=0.0, low=0, high=1e8),
     Param("tariff_per_mwh", "Tariff per MWh", "number", low=0, high=1e6, help="Optional: gives the return and the payback at that tariff."),
     Param("return_pct", "Return you want, a year", "number", default=8.0, unit="%", low=0, high=40, help="Before tax and debt. A provisional starting value."),
     Param("years", "Life", "number", default=25.0, unit="years", low=1, high=60),
     Param("other_capex", "Other capital cost, in all", "number", default=0.0, low=0, high=1e12, help="For example the grid line and the substation."),
     Param("civil_bill", "Bill of the civil works", "file", advanced=True, help="Optional: the bill_of_quantities.csv of the civil quantities tool. Its total is added to the other capital cost."),
     Param("link_per_m", "Cables and roads, per metre", "number", default=0.0, low=0, high=1e6, help="With a project: costed along the shortest tree between the turbines."),
     Param("opex_per_mwh", "Running cost per MWh", "number", default=0.0, low=0, high=1e5, advanced=True),
     Param("currency", "Currency", "text", default="USD", advanced=True)],
    run, gives="The break-even tariff, the return and payback at a tariff, what moves them, and the kept scenarios priced side by side.",
    label="Experimental", example=_example))
