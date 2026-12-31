"""A battery beside the wind farm, hour by hour: what it saves from curtailment, what it brings to the demand, what it loses.

A plain rule, not an optimiser: the battery charges when there is energy to spare and gives it back when it is needed.

  charge     from what the export limit would curtail, or from every hour's surplus, up to the power and the room left
  give back  to the demand the wind does not meet and, when asked to, through the connection when it has room
  losses     the round-trip efficiency, half on the way in and half on the way out (its square root each way)

[COMPLIANCE] A first figure for comparing sizes. No price, ageing, reserve or grid service is in it, and it must not be
used for financing decisions.
"""
from __future__ import annotations

from math import sqrt
from pathlib import Path

import numpy as np

from ..energy import A_YEAR
from . import Param, Tool, ToolError, common, register
from .demand import HOURS, _column, year_of
from .demand import _example as demand_example

SIZES = (0.25, 0.5, 1.0, 2.0, 4.0)


def dispatch(gen, dem, limit_mw: float | None, power_mw: float, energy_mwh: float, round_trip: float, every_surplus: bool = False,
             to_export: bool = False, start_mwh: float = 0.0) -> dict:
    """Every hour of the battery. Powers in MW over one hour, so MW and MWh carry the same number."""
    eff = sqrt(round_trip)
    n = len(gen)
    used, exported, curtailed, imported, charged, to_load, to_grid, soc = (np.zeros(n) for _ in range(8))
    level = float(start_mwh)
    for i in range(n):
        g, d = float(gen[i]), float(dem[i])
        u = min(g, d)
        spare, miss = g - u, d - u
        ex = spare if limit_mw is None else min(spare, limit_mw)
        cut = spare - ex
        c = min(cut + (ex if every_surplus else 0.0), power_mw, max(0.0, (energy_mwh - level) / eff))
        if c > 0:
            level += c * eff
            from_cut = min(c, cut)
            cut -= from_cut
            ex -= c - from_cut
        elif level > 0:
            a = min(miss, power_mw, level * eff)
            miss -= a
            level -= a / eff
            b = 0.0
            if to_export and not every_surplus and limit_mw is not None:
                b = min(limit_mw - ex, power_mw - a, level * eff)
                level -= b / eff
            to_load[i], to_grid[i] = a, b
        used[i], exported[i], curtailed[i], imported[i], charged[i], soc[i] = u, ex, cut, miss, c, level
    return {"used": used, "exported": exported, "curtailed": curtailed, "imported": imported, "charged": charged, "to_load": to_load,
            "to_grid": to_grid, "level": soc, "start_mwh": float(start_mwh), "end_mwh": level}


def summary(r: dict, energy_mwh: float) -> dict:
    s = {k: float(r[k].sum()) for k in ("used", "exported", "curtailed", "imported", "charged", "to_load", "to_grid")}
    s["given_back"] = s["to_load"] + s["to_grid"]
    s["lost"] = s["charged"] - s["given_back"] - (r["end_mwh"] - r["start_mwh"])
    s["cycles"] = s["given_back"] / energy_mwh if energy_mwh > 0 else 0.0
    return s


def _example(folder: Path) -> dict:
    a = demand_example(folder)
    return {**a, "export_limit_mw": 5.0, "power_mw": 10.0, "energy_mwh": 40.0}


def run(a: dict, out: Path, log) -> dict:
    gen = _column(a["generation"], ("net_mw", "generation_mw", "mw"), "generation")
    if gen.size != HOURS:
        raise ToolError(f"{Path(a['generation']).name} holds {gen.size:,} hours; a year of 8,760 is needed (Layout and energy's "
                        "hourly_output_typical_year.csv is one).")
    if a.get("demand"):
        dem = year_of(_column(a["demand"], ("demand_mw", "load_mw", "mw"), "demand"), Path(a["demand"]).name, "demand")
    else:
        dem = np.full(HOURS, float(a.get("constant_demand_mw") or 0.0))
    limit = None if a.get("export_limit_mw") is None else float(a["export_limit_mw"])
    if limit is None and not dem.any():
        raise ToolError("A battery needs something to do: give a demand, a constant demand or an export limit.")
    shift = int(round(float(a["generation_utc_offset_h"]) - float(a["demand_utc_offset_h"])))
    if shift:
        dem = np.roll(dem, shift)
    P, E, rt = float(a["power_mw"]), float(a["energy_mwh"]), float(a["round_trip_pct"]) / 100.0
    every, to_export = a["charge_from"] == "every surplus", a["give_back_to"] == "demand, then export"
    none = summary(dispatch(gen, dem, limit, 0.0, 0.0, rt), 0.0)
    r = dispatch(gen, dem, limit, P, E, rt, every, to_export)
    s = summary(r, E)
    g, d = float(gen.sum()), float(dem.sum())
    off_g = abs(s["used"] + s["exported"] + s["curtailed"] + s["charged"] - g)
    off_d = abs(s["used"] + s["to_load"] + s["imported"] - d)
    gwh = lambda v: f"{v / 1000.0:,.2f}"      # noqa: E731
    sizes = []
    for k in SIZES:
        q = s if k == 1.0 else summary(dispatch(gen, dem, limit, P, k * E, rt, every, to_export), k * E)
        sizes.append([f"{k * E:g}", f"{k * E / P:.1f}", gwh(q["given_back"]), gwh(q["curtailed"]), gwh(q["imported"]), f"{q['cycles']:.0f}"])
    common.write_csv(out / "battery_hourly.csv", ["hour_of_year", "generation_mw", "demand_mw", "used_directly_mw", "charged_mw", "battery_to_demand_mw",
                                                  "battery_to_export_mw", "exported_directly_mw", "curtailed_mw", "imported_mw", "stored_mwh"],
                     [[i + 1] + [round(float(x[i]), 3) for x in (gen, dem, r["used"], r["charged"], r["to_load"], r["to_grid"], r["exported"], r["curtailed"], r["imported"], r["level"])]
                      for i in range(HOURS)])
    cautions = []
    if s["cycles"] < 50:
        cautions.append(f"The battery is used little: {s['cycles']:.0f} full cycles a year. A smaller one would do almost as much.")
    if a.get("demand") and _column(a["demand"], ("demand_mw", "load_mw", "mw"), "demand").size != HOURS:
        cautions.append("The demand is a typical day repeated: weekends, holidays and seasons are not in it.")
    before_after = [["Used directly, GWh", gwh(none["used"]), gwh(s["used"])], ["From the battery to the demand, GWh", "0.00", gwh(s["to_load"])],
                    ["Imported, GWh", gwh(none["imported"]), gwh(s["imported"])], ["Exported directly, GWh", gwh(none["exported"]), gwh(s["exported"])],
                    ["From the battery to the grid, GWh", "0.00", gwh(s["to_grid"])], ["Curtailed, GWh", gwh(none["curtailed"]), gwh(s["curtailed"])],
                    ["Lost in the battery, GWh", "0.00", gwh(s["lost"])]]
    return {
        "headline": f"A {P:g} MW, {E:g} MWh battery gives back {gwh(s['given_back'])} GWh a year: imports go from {gwh(none['imported'])} to {gwh(s['imported'])} GWh "
                    f"and curtailment from {gwh(none['curtailed'])} to {gwh(s['curtailed'])} GWh.",
        "tiles": [{"k": "Given back", "v": f"{gwh(s['given_back'])} GWh", "s": "a year"}, {"k": "Full cycles", "v": f"{s['cycles']:.0f}", "s": "a year"},
                  {"k": "Imports", "v": f"{gwh(s['imported'])} GWh", "s": f"{gwh(none['imported'])} without the battery"},
                  {"k": "Curtailed", "v": f"{gwh(s['curtailed'])} GWh", "s": f"{gwh(none['curtailed'])} without the battery"},
                  {"k": "Lost in the battery", "v": f"{gwh(s['lost'])} GWh", "s": f"{100 * rt:g} % round trip"}],
        "tables": [{"title": "Without and with the battery", "head": ["A year", "Without", "With"], "rows": before_after, "note": A_YEAR},
                   {"title": "Other sizes at the same power", "head": ["Energy, MWh", "Hours at full power", "Given back, GWh", "Curtailed, GWh", "Imported, GWh", "Full cycles a year"], "rows": sizes}],
        "cautions": cautions,
        "notes": [f"Every hour balances: generation = used + exported + curtailed + charged (off by {off_g:.6f} MWh over the year); demand = used + battery + imported (off by {off_d:.6f} MWh).",
                  "A plain rule: charge when there is energy to spare, give it back when it is needed. No forecast, price, ageing or grid service is in it.",
                  "The power, the energy and the efficiency are yours to set. The 85 % round trip is a provisional starting value."],
        "files": [{"file": "battery_hourly.csv", "what": "Every hour of the year, with what is stored"}],
        "data": {"without": none, "with": s, "sizes": sizes, "reconcile_generation_mwh": off_g, "reconcile_demand_mwh": off_d}, "models_used": [],
    }


register(Tool(
    "storage", "Battery beside the wind farm", "Decide",
    "A battery hour by hour against a demand or an export limit: energy given back, imports and curtailment with and without it, and other sizes side by side.",
    [Param("generation", "Hourly generation", "file", required=True, help="8,760 hours with a column net_mw: a layout's hourly_output_typical_year.csv."),
     Param("power_mw", "Battery power", "number", required=True, unit="MW", low=0.001, high=10000),
     Param("energy_mwh", "Battery energy", "number", required=True, unit="MWh", low=0.001, high=100000, help="What it can hold. 10 MW and 40 MWh is four hours at full power."),
     Param("demand", "Demand profile", "file", help="A column demand_mw with 8,760 hours, 24 hours (a typical day) or 288 (a typical day for each month)."),
     Param("constant_demand_mw", "Or a constant demand", "number", unit="MW", low=0, high=100000),
     Param("export_limit_mw", "Export limit", "number", unit="MW", low=0, high=100000, help="Leave empty for no limit; 0 for no export at all."),
     Param("charge_from", "Charge from", "choice", default="curtailed energy", choices=("curtailed energy", "every surplus"),
           help="Curtailed energy: only what the export limit would waste. Every surplus: also what could have been exported."),
     Param("give_back_to", "Give back to", "choice", default="demand", choices=("demand", "demand, then export"),
           help="Demand, then export: when the connection has room, stored energy goes out through it."),
     Param("round_trip_pct", "Round-trip efficiency", "number", default=85.0, unit="%", low=30, high=100, help="A provisional starting value: use the battery maker's figure."),
     Param("generation_utc_offset_h", "Clock of the generation, hours from UTC", "number", default=0.0, low=-12, high=14, advanced=True),
     Param("demand_utc_offset_h", "Clock of the demand, hours from UTC", "number", default=0.0, low=-12, high=14, advanced=True)],
    run, gives="Energy given back, imports, curtailment, losses and cycles for a year, other sizes side by side, and every hour in a file.",
    label="Experimental", example=_example))
