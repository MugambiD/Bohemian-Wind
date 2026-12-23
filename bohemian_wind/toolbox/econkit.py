"""What the economics tools share: the cost table, the quantities it is priced on, the project it may come from, and an invented example."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .. import layouts
from ..economics import costs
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
        except (costs.CostTableError, cost.CostError, layouts.LayoutError) as e:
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
    names = sorted({i.alternative for i in table.items if i.alternative})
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
