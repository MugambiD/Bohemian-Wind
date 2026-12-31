"""One record of the cost of a layout, on the user's own cost table: for the layout of the project and for every scenario that is kept.

    energy      the energy at the grid connection, from the record of the layout's energy (energy/record.py)
    lengths     the roads, cables and line that the design laid out for these very turbines (From the layout to its cost). Where nobody has
                laid them out, the shortest straight tree between the turbines, and the line to the grid of the last design in the project: the
                figure then says "rough lengths"
    terms       the return, the life, the ageing, the years of construction and the tariff of the project (economics/terms.py)
    costs       the project's cost table, priced as the tool Cost table prices it and counted over the years as Yearly cash flow does

So the same settings give one cost of energy, whichever tool is asked.

[COMPLIANCE] The user's own costs, and unchecked. A comparison of options, not a financial model and not for financing decisions.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from ..energy.cost import ROUGH

ROUTED = "routed lengths"
CHAIN = "design_chain"
LENGTHS, BILL = "quantities.csv", "4 Civil quantities/bill_of_quantities.csv"           # what the design hands to the costs
BORROWED = "the line of the last design in this project"           # its length, for a layout that has no design of its own
_KEPT: dict = {}


def line_of(project):
    """The length of the line to the grid that the newest design of this project worked with, whichever layout it was made for: turbines that move
    within a site change it little. None without one."""
    from .. import standing  # noqa: PLC0415
    from . import costs  # noqa: PLC0415
    for folder, _ in standing.runs(project, CHAIN):
        try:
            q = costs.read_quantities(folder / LENGTHS)[0].get("", {}).get("line") if (folder / LENGTHS).is_file() else None
        except (costs.CostTableError, OSError):
            continue
        if q is not None:
            return replace(q, source=BORROWED)
    return None


def design_of(project, lay: dict | None = None) -> Path | None:
    """The folder of the newest design that laid out roads, cables and line for these very turbines, over the ground and round the closed areas
    as they are now. None when there is none, or when no road reached one of the turbines. lay: a scenario that is kept, in place of the
    project's own layout."""
    from .. import methods, standing  # noqa: PLC0415
    from ..energy.record import data_of  # noqa: PLC0415
    now = standing.Now(project, lay) if lay is not None else standing.now(project)
    here = now.part("positions")
    for folder, rec in standing.runs(project, CHAIN) if here else ():
        try:
            if not (folder / LENGTHS).is_file() or standing.mark(standing.places_of(folder / "turbines.csv")) != here:
                continue
        except (OSError, ValueError):
            continue
        stages = [r for r in standing.stages_of(folder) if r["tool"] in ("access_roads", "collector_network")]
        kept = [kv for r in stages for kv in ((r.get(standing.KEPT_AS) or {}).get("parts") or {}).items() if kv[0] in ("closed", "ground")]
        if stages and not data_of(folder).get("unreached") and all(now.part(k) == v for k, v in kept) and not any(methods.earlier(r) for r in stages if r["tool"] == "access_roads"):
            return folder
    return None


def quantities(project, lay: dict, source: str = "the project's layout", own: bool = True) -> tuple:
    """({name: Quantity}, "routed lengths" or "rough lengths", the folder of the design or None) of a layout. own: the layout that the project holds."""
    from ..toolbox import econkit  # noqa: PLC0415
    from . import costs  # noqa: PLC0415
    q = econkit.of_layout(lay["positions"], lay["capacity_mw"], lay["n_placed"], (lay.get("turbine") or {}).get("rotor_m"), source)
    folder = design_of(project, None if own else lay)
    if folder is None:
        line = line_of(project)
        return {**q, **({"line": line} if line is not None else {})}, ROUGH, None
    for name in (LENGTHS, BILL):
        if (folder / name).is_file():
            q.update(econkit.rotor_area(costs.read_quantities(folder / name)[0].get("", {})))
    return q, ROUTED if {"road", "cable"} <= {n for n, v in q.items() if "straight tree" not in v.source} else ROUGH, folder


def figure(project, lay: dict | None = None, name: str = "") -> dict | None:
    """The one cost of energy that stands beside a layout, wherever it is shown: on the project's cost table where there is one, else the first
    figure on the amounts per MW and per metre (energy/cost.py), always on the terms of the project. None where nobody has given costs; "why"
    alone where the cost table cannot be priced and there is no other."""
    got, lay = of(project, lay, name), lay or project.result("layout")
    if got and got.get("cost_of_energy") is not None:
        return {"cost_of_energy": got["cost_of_energy"], "currency": got["currency"], "capital": got["capital"], "lengths": got["lengths"], "km": got["km"], "on": f"your cost table {got['table']}", "first": False, "irr_pct": got.get("irr_pct"), "npv": got.get("npv")}
    first = project.first_cost(lay) if lay and lay.get("positions") else None
    if first and first["cost_of_energy_per_mwh"] is not None:
        return {"cost_of_energy": first["cost_of_energy_per_mwh"], "currency": first["currency"], "capital": first["capex"], "lengths": ROUGH, "km": {"road and cable": first["link_m"] / 1000.0},
                "on": "the amounts per MW and per metre that you entered", "first": True}
    return {"why": got["why"]} if got else None


def in_words(c: dict) -> str:
    """What the figure rests on: "on your cost table costs.csv, routed lengths: road 12.8 km, cable 19.3 km, line 38.6 km"."""
    return f"on {c['on']}, {c['lengths']}: " + ", ".join(f"{n} {v:,.1f} km" for n, v in c["km"].items())


def of(project, lay: dict | None = None, name: str = "") -> dict | None:
    """The cost of the project's layout, or of a scenario that is kept (its layout, and its name). None without a cost table or a layout; with
    "why" and no figure when the table cannot be priced."""
    from .. import standing  # noqa: PLC0415
    from ..toolbox import ToolError, econkit  # noqa: PLC0415
    from . import cashflow, costs, terms  # noqa: PLC0415
    own, t = lay is None, terms.of(project)
    lay = lay or project.result("layout")
    if not lay or not t.get("costs"):
        return None
    if not Path(t["costs"]).is_file():
        return {"why": f"Your cost table is not where it was: {t['costs']}.", "table": Path(t["costs"]).name}
    folder = design_of(project, None if own else lay)
    key = (str(project.folder), standing.mark([lay["positions"], lay["p50_gwh"], lay["capacity_mw"], t]), standing.file_mark(t["costs"]), str(folder), standing.file_mark(t["tariff_table"]) if t.get("tariff_table") else "")
    if key in _KEPT:
        return dict(_KEPT[key])
    try:
        table = costs.read(t["costs"])
        q, how, folder = quantities(project, lay, f"layout '{name}'" if name else "the project's layout", own)
        case = econkit.case({**dict.fromkeys(terms.KEYS), **econkit.STARTS, **t}, econkit.Inputs(table, q, float(lay["p50_gwh"])))
        bill = costs.price(table, q)
        f = cashflow.flows(bill, case)
        m = cashflow.measures(f, case)
        back = cashflow.irr(f.net) if case.paid else {"irr_pct": None}
        out = {"cost_of_energy": float(m["cost_of_energy"]), "currency": table.currency, "capital": float(bill.capital), "npv": float(m["npv"]) if m["npv"] is not None else None, "irr_pct": back["irr_pct"],
               "energy_gwh": float(lay["p50_gwh"]), "lengths": how, "km": {n: float(q[n].value) for n in ("road", "cable", "line") if n in q}, "table": Path(t["costs"]).name,
               "terms": {k: v for k, v in t.items() if k not in terms.FILES}, "missing": [n for n, _ in costs.missing(table)], "design": folder.relative_to(project.folder).as_posix() if folder else None}
    except (costs.CostTableError, cashflow.CashflowError, ToolError, OSError) as e:
        out = {"why": str(e), "table": Path(t["costs"]).name}
    if len(_KEPT) > 60:
        _KEPT.clear()
    _KEPT[key] = out
    return dict(out)
