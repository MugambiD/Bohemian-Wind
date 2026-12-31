"""What the economics tools share: the cost table, the quantities it is priced on, the project it may come from, and an invented example."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .. import layouts
from ..economics import cashflow, costs, study, terms
from ..energy import cost, exceedance
from . import Param, ToolError
from .review import open_project

NOTICE = "A developer's comparison of options from your own figures. It is not a financial model for a lender, and it must not be used for financing decisions."
QUANTITY_FILES = (("quantities", "Lengths and quantities"), ("civil_bill", "Civil bill of quantities"), ("collector", "Collector quantities"), ("grid", "Grid quantities"))
_CSV = "CSV with item, quantity and unit."

COSTS = Param("costs", "Your cost table", "file", required=True, help="CSV or JSON. The tool Cost table writes an empty one to fill in.")
SIZE = [Param("project", "Project folder", "folder", help="Optional: takes the capacity, the turbines, the rotor, the lengths and the P50 energy from its layout."),
        Param("capacity_mw", "Capacity", "number", unit="MW", low=0.01, high=100000, help="Leave empty to take the project's."),
        Param("turbines", "Number of turbines", "number", low=1, high=10000),
        Param("rotor_m", "Rotor diameter", "number", unit="m", low=1, high=400, help="Needed only for a price per square metre of rotor."),
        Param("energy_gwh", "Energy a year", "number", unit="GWh", low=0.001, high=1000000, help="Net, after every loss, in a normal year. Leave empty to take the project's P50.")]
FILES = [Param("quantities", "Lengths and quantities", "file", help=f"Optional. {_CSV} The lengths.csv of Road, cable and grid line lengths is read too."),
         Param("civil_bill", "Civil bill of quantities", "file", advanced=True, help=f"Optional. {_CSV} For example concrete, 4200, m3. The totals of the whole wind farm."),
         Param("collector", "Collector quantities", "file", advanced=True, help=f"Optional. {_CSV}"), Param("grid", "Grid quantities", "file", advanced=True, help=f"Optional. {_CSV}")]

TERMS = {"real": "above inflation", "nominal": "with inflation in it"}


def money_params(tariff_help: str = "Optional: gives the present value, the return and the payback.") -> list:
    """The inputs of a cash flow beside the costs."""
    P = Param      # noqa: N806
    return [P("tariff_per_mwh", "Tariff per MWh", "number", low=0, high=1e6, help=tariff_help + " In money of the price year."),
            P("return_pct", "Return you want, a year", "number", default=terms.START["return_pct"], unit="%", low=0, high=40, help="Before tax and debt; above inflation in real terms. A provisional starting value."),
            P("years", "Life", "integer", default=terms.START["years"], unit="years", low=1, high=60),
            P("ageing_pct", "Energy lost to ageing, a year", "number", default=terms.START["ageing_pct"], unit="%", low=0, high=5, help="0: none considered. Published: 1.6 % a year in the United Kingdom, 0.17 % for newer plants in the United States."),
            P("build_pct", "Capital spent in each year of construction", "text", default=terms.START["build_pct"], help="In per cent, for example 30, 70. The last figure is the year before operation starts."),
            P("first_years_pct", "Energy of the first years", "text", advanced=True, help="In per cent of a normal year, for example 85, 95. Leave empty when every year is normal."),
            P("curtailment_pct", "Energy curtailed and not paid", "number", default=terms.PLAIN["curtailment_pct"], unit="%", low=0, high=90, advanced=True, help="Only what is not already in the energy."),
            P("tariff_years", "Years the tariff is paid", "integer", unit="years", low=1, high=60, advanced=True, help="Leave empty for the whole life."),
            P("after_per_mwh", "Price of the energy after that, per MWh", "number", low=0, high=1e6, advanced=True, help="Yours to assume, in money of the price year. The program has no price forecast."),
            P("tariff_table", "Tariff year by year", "file", advanced=True, help="Optional, in place of one tariff: a CSV with year (1, 2, ...) and tariff."),
            P("tariff_rise_pct", "Rise of the tariff, a year", "number", unit="%", low=-20, high=30, advanced=True, help="Its own rise from the price year on, 0 for none. Leave empty when it follows inflation."),
            P("inflation_pct", "Inflation, a year", "number", unit="%", low=-5, high=50, advanced=True, help="Needed for nominal terms, and for a tariff that does not follow inflation."),
            P("terms", "Terms", "choice", default=terms.PLAIN["terms"], choices=("real", "nominal"), words={"real": "Real: money of the price year", "nominal": "Nominal: money of each year"}, advanced=True, help="A return in nominal terms has inflation in it."),
            P("running_rise_pct", "Rise of the yearly costs above inflation", "number", default=terms.PLAIN["running_rise_pct"], unit="%", low=-10, high=20, advanced=True),
            P("start_year", "First year of operation", "integer", low=1990, high=2150, advanced=True, help="For example 2030. With an inflation it dates the prices.")]


STARTS = {p.key: p.default for p in money_params()}
TERM = {p.key: p for p in money_params()}                   # one term of the project, for a tool that takes only some of them


@dataclass
class Inputs:
    table: costs.Table
    quantities: dict
    energy_gwh: float | None = None
    energy_from: str = ""
    project: object = None
    layout: dict | None = None
    notes: list = field(default_factory=list)
    cautions: list = field(default_factory=list)


def guarded(fn):
    """The program's own refusals as a tool says them."""
    def inner(a, out, log):
        try:
            return fn(a, out, log)
        except (costs.CostTableError, cashflow.CashflowError, study.StudyError, cost.CostError, layouts.LayoutError) as e:
            raise ToolError(str(e)) from None
    return inner


def quantities_from(files: dict, notes: list) -> dict:
    """{alternative: {name: Quantity}} of several files. The same quantity in two files is refused: one of the two is a mistake."""
    by: dict = {}
    for f in files.values():
        got, said = costs.read_quantities(f)
        notes += said
        for alt, q in got.items():
            mine = by.setdefault(alt, {})
            for name, v in q.items():
                if name in mine:
                    raise ToolError(f"The quantity '{name}' is in {mine[name].source} and in {v.source}. Keep it in one of the two.")
                mine[name] = v
    return by


def rotor_area(q: dict, source: str = "") -> dict:
    """A rotor diameter and a number of turbines in the quantities give the rotor area."""
    d = q.pop("rotor diameter", None)
    if d is not None and "turbine" in q and "rotor" not in q:
        q.update({"rotor": costs.basics(None, q["turbine"].value, d.value, source or d.source)["rotor"]})
    return q


def of_layout(positions: list, capacity_mw, turbines, rotor_m, source: str) -> dict:
    """The quantities a layout gives by itself: its size, and the shortest straight tree between its turbines."""
    q = costs.basics(capacity_mw, turbines, rotor_m, source)
    km = cost.tree_length([p["x"] for p in positions], [p["y"] for p in positions]) / 1000.0
    for n in ("road", "cable"):
        q[n] = costs.Quantity(n, km, "km", f"{source}, shortest straight tree between the turbines")
    return q


def inputs(a: dict, table: costs.Table | None = None) -> Inputs:
    table = table or costs.read(a["costs"])
    names = sorted({n for i in table.items for n in i.alternatives})
    if names:
        raise ToolError(f"The cost table holds alternatives ({', '.join(names)}). Compare alternatives reads it; this tool takes one project at a time.")
    r = Inputs(table, {}, notes=list(table.notes))
    p = open_project(a["project"]) if a.get("project") else None
    lay = p.result("layout") if p else None
    if p and not lay and a.get("capacity_mw") is None:
        raise ToolError("This project has no layout yet: run Layout and energy, or give the capacity and the yearly energy here.")
    if lay:
        lay = exceedance.hold_back(lay)
        r.project, r.layout = p, lay
        r.quantities = of_layout(lay["positions"], lay["capacity_mw"], lay["n_placed"], (lay.get("turbine") or {}).get("rotor_m"), "the project's layout")
        if p.status("layout") != "done":
            r.cautions.append("The layout is out of date with its settings: run Layout and energy again before using these figures.")
    by = quantities_from({k: a[k] for k, _ in QUANTITY_FILES if a.get(k)}, r.notes)
    if set(by) - {""}:
        raise ToolError(f"The quantities are given for alternatives ({', '.join(sorted(set(by) - {''}))}). Compare alternatives reads them; this tool takes one project at a time.")
    r.quantities.update(rotor_area(by.get("", {})))
    e = r.quantities.pop("energy", None)
    for k, name in (("capacity_mw", "MW"), ("turbines", "turbine")):
        if a.get(k) is not None:
            r.quantities[name] = costs.Quantity(name, float(a[k]), "MW" if name == "MW" else "", "as given")
    if a.get("turbines") is not None and a.get("rotor_m") is None and lay:              # another number of the project's own turbine
        a = {**a, "rotor_m": (lay.get("turbine") or {}).get("rotor_m")}
    if a.get("rotor_m") is not None and "turbine" in r.quantities:
        r.quantities.update({"rotor": costs.basics(None, r.quantities["turbine"].value, a["rotor_m"])["rotor"]})
    if a.get("energy_gwh") is not None:
        r.energy_gwh, r.energy_from = float(a["energy_gwh"]), "as given"
    elif e is not None:
        r.energy_gwh, r.energy_from = e.value * costs._factor(e.unit or "GWh", "GWh", "energy"), e.source      # noqa: SLF001
    elif lay:
        r.energy_gwh, r.energy_from = float(lay["p50_gwh"]), "the project's P50" if p.measured() else "the project's layout: an indication, no wind was measured"
        if a.get("capacity_mw") is not None or a.get("turbines") is not None:
            r.cautions.append("The energy is the layout's, and the capacity or the number of turbines was typed. Give the energy that goes with them.")
    return r


def shares(text, what: str) -> tuple:
    """A list of per cents as typed: 30, 70 or 30; 70."""
    parts = [x for x in str(text or "").replace("%", " ").replace(";", ",").replace(" ", ",").split(",") if x]
    try:
        return tuple(float(x) / 100.0 for x in parts)
    except ValueError:
        raise ToolError(f"{what}: {text!r} was not understood. Write per cents with commas between them, for example 30, 70.") from None


def tariff_table(path, start_year) -> dict:
    rows, comma = costs.rows_of(costs.text_of(path), Path(path).name)
    key = next((k for k in ("tariff", "tariff_per_mwh", "price", "price_per_mwh") if rows and k in rows[0]), None)
    if not key or "year" not in rows[0]:
        raise ToolError(f"{Path(path).name} needs the columns year and tariff.")
    out = {}
    for r in rows:
        where = f"{Path(path).name}, line {r['_line']}"
        y, v = costs.number(r["year"], where), costs.number(r[key], where, comma)
        if y is None or v is None or y != int(y):
            raise ToolError(f"{where}: a whole year and a tariff are needed.")
        if y >= 1900:
            if not start_year:
                raise ToolError(f"{Path(path).name} has calendar years: give the first year of operation too.")
            y = y - start_year + 1
        if int(y) in out:
            raise ToolError(f"{where}: year {int(y)} is there twice.")
        out[int(y)] = v
    return out


def case(a: dict, r: Inputs) -> cashflow.Case:
    if not r.energy_gwh:
        raise ToolError("Give the energy a year in GWh, or a project with a layout.")
    table = tariff_table(a["tariff_table"], a.get("start_year")) if a.get("tariff_table") else None
    opt = lambda k: None if a.get(k) is None else float(a[k])      # noqa: E731
    c = cashflow.Case(1000.0 * r.energy_gwh, int(a["years"]), float(a["return_pct"]), a["terms"], opt("inflation_pct"), opt("tariff_per_mwh"), a.get("tariff_years"), opt("after_per_mwh"), table,
                      opt("tariff_rise_pct"), float(a["ageing_pct"]), shares(a.get("first_years_pct"), "Energy of the first years"), float(a["curtailment_pct"]),
                      shares(a.get("build_pct"), "Capital spent in each year of construction") or (1.0,), float(a["running_rise_pct"]), r.table.price_year, a.get("start_year"))
    c.check()
    return c


def case_words(c: cashflow.Case, cur: str) -> tuple:
    """(the unit money is in, notes on how the case was read)."""
    when = f"of {c.price_year}" if c.price_year else "of the price year"
    unit = f"{cur} {when}" if c.terms == "real" else f"{cur} of the day"
    notes = [f"Every amount is in money {when}, and the return is above inflation (real terms)." if c.terms == "real" else
             f"Every amount is in money of its own year, with {c.inflation_pct:g} % inflation, and the return has inflation in it (nominal terms). Above inflation it is {100 * ((1 + c.rate_pct / 100) / (1 + c.inflation_pct / 100) - 1):.2f} %.",
             "Year 0 is the last year of construction. Money moves at the end of each year, and present values stand at the end of year 0."]
    if c.terms == "nominal" and c.lag:
        notes.append(f"Present values are in money of {c.start_year - 1}, the prices in the table in money of {c.price_year}.")
    if c.inflation_pct is not None and c.start_year is None:
        notes.append("No first year of operation was given, so the prices are taken as those of year 0.")
    if c.paid and c.tariff_rise_pct is None:
        notes.append("The tariff is taken to follow inflation.")
    elif c.paid and c.inflation_pct is None:
        notes.append(f"No inflation was typed, so the tariff's rise of {c.tariff_rise_pct:g} % a year counts as one above inflation.")
    return unit, notes


def case_cautions(c: cashflow.Case, r: Inputs) -> list:
    out = [NOTICE] + r.cautions
    if not c.ageing_pct:
        out.append("No ageing is in it: the last year gives as much energy as the first. Published losses run from 0.17 % a year (newer plants, United States) to 1.6 % a year (United Kingdom).")
    if r.layout is not None and not r.project.measured():
        out.append("Nobody measured the wind here: the energy is an indication, and so is every figure that rests on it.")
    gone = costs.missing(r.table)
    if gone:
        out.append(f"{len(gone)} item{'s are' if len(gone) != 1 else ' is'} not considered: {', '.join(n for n, _ in gone[:6])}{' and more' if len(gone) > 6 else ''}.")
    return out


P90_PARAMS = [Param("p90_gwh", "P90 of the yearly energy", "number", unit="GWh", low=0.001, high=1000000, advanced=True, help="For the mean of the whole life. A project's own is taken when it may have one."),
              Param("wind_measured", "Was the wind measured at the site?", "choice", choices=("yes", "no"), advanced=True, help="Without a project. Without measurements there is no P90."),
              Param("complex_terrain", "Is the terrain complex (steep)?", "choice", choices=("no", "yes"), advanced=True, help="Without a project. Over complex terrain there is no P90: it needs an independent flow study.")]
NOT_MEASURED = "no P90: wind not measured"


def p90_of(a: dict, r: Inputs) -> dict:
    """The P90 of the energy where the project may have one, or the program's words in its place (energy/exceedance.py)."""
    lay, own = r.layout, a.get("p90_gwh")
    if lay is not None:
        if not lay.get("uncertainty"):
            return {"p90": None, "allowed": False, "words": NOT_MEASURED, "why": "Nobody measured the wind here."}
        reason = exceedance.held_back(lay)
        if reason:
            return {"p90": None, "allowed": False, "words": f"no P90: {exceedance.instead(reason)}", "why": exceedance.why(lay, reason)}
        got = float(own) if own is not None else r.energy_gwh * lay["uncertainty"]["p90_long_term"] / lay["p50_gwh"]
        where = "as given" if own is not None else "the project's P90 of the long-term mean"
    else:
        if a.get("wind_measured") == "no":
            return {"p90": None, "allowed": False, "words": NOT_MEASURED, "why": "You said that nobody measured the wind."}
        if a.get("complex_terrain") == "yes":
            return {"p90": None, "allowed": False, "words": f"no P90: {exceedance.INSTEAD}", "why": "You said that the terrain is complex."}
        if a.get("wind_measured") != "yes" or a.get("complex_terrain") != "no":
            return {"p90": None, "allowed": False, "words": "no P90: say whether the wind was measured and whether the terrain is complex", "why": "The two answers decide whether the energy may have a P90."}
        if own is None:
            return {"p90": None, "allowed": True, "words": "none given", "why": ""}
        got, where = float(own), "as given"
    if got >= r.energy_gwh:
        raise ToolError(f"The P90 ({got:g} GWh) must be below the energy of a normal year ({r.energy_gwh:g} GWh).")
    return {"p90": got, "allowed": True, "words": where, "why": ""}


def used_straight_tree(r: Inputs, bill: costs.Bill) -> bool:
    return any("straight tree" in ln.source for ln in bill.lines)


def open_items(table: costs.Table) -> dict:
    """The table every result carries: what no amount was given for."""
    rows = [[n, w] for n, w in costs.missing(table)]
    return {"title": "Not considered", "head": ["Item", "Why"], "rows": rows or [["Nothing: every item of the list has an amount", ""]],
            "note": "Not in any figure here. Leaving an item out does not make it free: the true cost may be higher."}


def num(v) -> str:
    """An amount as people write it: 1,400,000, 380 or 0.35."""
    v = float(v)
    return f"{v:,.0f}" if abs(v) >= 1000 or v == int(v) else f"{v:,.4g}"


def money(v, cur: str) -> str:
    return f"{float(v):,.0f} {cur}"


def example_table() -> costs.Table:
    """An invented wind farm of ten turbines of 4.5 MW. Every amount is made up."""
    src = "invented for the example"
    I = costs.Item      # noqa: E741
    return costs.Table([
        I("turbines", "capital", 900000.0, "MW", costs.QUOTE, source=src, date="2026-11", low=840000.0, high=1000000.0),
        I("transport", "capital", 420000.0, "turbine", costs.ESTIMATE, source=src, low=340000.0, high=600000.0),
        I("foundations", "capital", 380.0, "m3 of concrete", costs.ESTIMATE, "concrete with its steel", source=src, low=320.0, high=480.0),
        I("roads", "capital", 210000.0, "km of road", costs.ESTIMATE, source=src, low=150000.0, high=330000.0),
        I("pads", "capital", 60000.0, "turbine", costs.ASSUMED, source=src, low=40000.0, high=95000.0),
        I("collector", "capital", 95000.0, "km of cable", costs.ESTIMATE, source=src, low=80000.0, high=130000.0),
        I("substation", "capital", 5200000.0, "in all", costs.ESTIMATE, source=src, low=4400000.0, high=6500000.0),
        I("export_line", "capital", 180000.0, "km of line", costs.ESTIMATE, source=src, low=150000.0, high=250000.0),
        I("grid_connection", "capital", None, "in all", costs.NOT, source="the grid company has not answered"),
        I("development", "capital", 1500000.0, "in all", costs.ESTIMATE, years="-2; -1", source=src, low=1200000.0, high=2200000.0),
        I("owners_costs", "capital", 3.0, "% of capital", costs.ASSUMED, source=src),
        I("contingency", "capital", 7.0, "% of capital", costs.ASSUMED, source=src, low=4.0, high=12.0),
        I("om_fixed", "yearly", 26000.0, "MW", costs.QUOTE, "service contract", "1 to 10", src, "2026-11", 24000.0, 29000.0),
        I("om_fixed", "yearly", 36000.0, "MW", costs.ASSUMED, "after the contract", "11 on", src, "", 28000.0, 48000.0),
        I("om_variable", "yearly", 2.0, "MWh", costs.ASSUMED, source=src),
        I("land_rent", "yearly", 9000.0, "turbine", costs.ESTIMATE, source=src),
        I("insurance", "yearly", 0.35, "% of capital", costs.ASSUMED, source=src),
        I("community", "yearly", 1.0, "% of revenue", costs.ASSUMED, source=src),
        I("replacements", "replacement", 260000.0, "turbine", costs.ASSUMED, "a large part of the drive train", "13", src, "", 150000.0, 450000.0),
        I("decommissioning", "end", 90000.0, "turbine", costs.ASSUMED, source=src, low=50000.0, high=160000.0),
        I("residual", "end", 40000.0, "turbine", costs.ASSUMED, "scrap", source=src)], "USD", 2026)


def example(folder: Path, energy: bool = True) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    costs.write_csv(example_table(), folder / "costs_invented.csv")
    q = folder / "quantities_invented.csv"
    q.write_text("item,quantity,unit\nroad,8.4,km\ncable,9.6,km\nline,14,km\n", encoding="utf-8")
    c = folder / "civil_bill_invented.csv"
    c.write_text("item,quantity,unit\nconcrete,5600,m3\nsteel,620,t\n", encoding="utf-8")
    return {"costs": str(folder / "costs_invented.csv"), "quantities": str(q), "civil_bill": str(c), "capacity_mw": 45.0, "turbines": 10, "rotor_m": 163.0,
            **({"energy_gwh": 158.0} if energy else {})}


def axes(n: int = 1, size=(9, 4.2), **more):
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    return plt.subplots(1, n, figsize=size, dpi=110, **more)


def save(fig, path: Path, axs) -> dict:
    import matplotlib.pyplot as plt  # noqa: PLC0415
    from ..notices import FOOT  # noqa: PLC0415
    for ax in axs:
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    fig.text(0.01, 0.01, FOOT, fontsize=7, color="#666666")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path)
    plt.close(fig)


BLUE, ORANGE, GREY = "#2a6f97", "#c26a2d", "#9aa5ab"
