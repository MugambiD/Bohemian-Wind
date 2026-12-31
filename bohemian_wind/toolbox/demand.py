"""Generation against a demand profile, hour by hour, with an export limit."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from . import Param, Tool, ToolError, common, register
from .. import tables
from ..energy import A_YEAR

HOURS = 8760
MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _column(path, names: tuple, what: str) -> np.ndarray:
    p = Path(path)
    rows = tables.cells(tables.text_of(p))
    if not rows:
        raise ToolError(f"{p.name} is empty.")
    head = [c.strip().lower() for c in rows[0]]
    col = next((head.index(n) for n in names if n in head), None)
    body = rows[1:]
    if col is None:
        try:                                     # no header: one column of numbers
            float(rows[0][-1])
            col, body = len(rows[0]) - 1, rows
        except ValueError:
            raise ToolError(f"{p.name} has no column named {' or '.join(names)} ({what}).") from None
    try:
        v = np.array([float(r[col]) for r in body], dtype=float)
    except (ValueError, IndexError) as e:
        raise ToolError(f"{p.name} has a value in its {what} column that is not a number ({e}).") from e
    if not v.size:
        raise ToolError(f"{p.name} holds no hour under its heading ({what}).")
    if not np.all(np.isfinite(v)) or v.min() < 0:
        raise ToolError(f"{p.name} has a negative or missing value in its {what} column.")
    return v


OUTPUT = ("net_mw", "generation_mw", "mw")
TIMES = ("time", "timestamp", "datetime", "date_time", "time_logger", "time_utc")
OFF_PCT = 1.0                 # a layout's own hours that hold more or less than its energy by this much are no year of that layout


def in_order(path) -> bool:
    """Whether the hours of a file follow each other. Known by a column hour_of_year or by times written as 2025-01-01 00:00; True without either."""
    rows = tables.cells(tables.text_of(Path(path)))
    head = [c.strip().lower() for c in rows[0]] if rows else []
    if "hour_of_year" in head:
        k = head.index("hour_of_year")
        try:
            v = [float(r[k]) for r in rows[1:]]
        except (ValueError, IndexError):
            return True
        return all(b > a for a, b in zip(v, v[1:]))
    k = next((head.index(n) for n in TIMES if n in head), None)
    t = [r[k].strip() for r in rows[1:]] if k is not None else []
    return not (t and all(re.match(r"\d{4}-\d\d-\d\d", x) for x in t)) or all(b >= a for a, b in zip(t, t[1:]))


def output_of(path, what: str = "generation") -> np.ndarray:
    """A year of hourly output as it ran. What a demand, a battery or a line sees is the real order of the hours, so hours that were sorted are
    refused, and so are those of a layout that could not be brought to its energy: nothing is put in order, filled or scaled here."""
    name = Path(path).name
    v = _column(path, OUTPUT, what)
    if v.size != HOURS:
        raise ToolError(f"{name} holds {v.size:,} hours of {what}; a year of 8,760 is needed (Layout and energy's hourly_output_typical_year.csv is one).")
    steps = np.diff(v)
    if v.max() > v.min() and (np.all(steps <= 0) or np.all(steps >= 0)) or not in_order(path):
        raise ToolError(f"The hours of {name} do not stand in the order in which they ran" + (": they are sorted by size, as in a load duration curve." if np.all(steps <= 0) or np.all(steps >= 0) else ".")
                        + " This tool goes from hour to hour, so it needs the series from 1 January 00:00 on.")
    lay = _layout_of(path)
    if lay:
        there, asked = float(v.sum()) / 1000.0, float(lay["p50_gwh"]) * HOURS / 8766.0
        if abs(there / asked - 1.0) * 100.0 > OFF_PCT:
            raise ToolError(f"{name} holds {there:.1f} GWh a year, and the layout it was made for gives {asked:.1f} GWh in 8,760 hours: its hours could not be brought to the energy of the layout. "
                            "Nothing is worked out on it, and it is not scaled without your word. Look at Layout and energy, which says why, or give an hourly series of your own.")
    return v


def _layout_of(path) -> dict | None:
    """The layout whose typical year this file is; None for a file of somebody's own."""
    from ..project import Project, ProjectError  # noqa: PLC0415
    home = Path(path).resolve().parent.parent
    if not (home / "project.json").is_file():
        return None
    try:
        lay = Project.open(home).result("layout") or {}
        own = (lay.get("hourly") or {}).get("typical_csv")
        return lay if own and lay.get("p50_gwh") and (home / own).resolve() == Path(path).resolve() else None
    except (ProjectError, OSError):
        return None


def year_of(v: np.ndarray, name: str, what: str) -> np.ndarray:
    """8,760 hourly values from 8,760, from 24 (a typical day, repeated) or from 12 x 24 (a typical day for each month)."""
    if v.size == HOURS:
        return v
    if v.size == 24:
        return np.tile(v, 365)
    if v.size == 288:
        return np.concatenate([np.tile(v[m * 24:(m + 1) * 24], d) for m, d in enumerate(MONTH_DAYS)])
    raise ToolError(f"{name} holds {v.size:,} values of {what}. It needs 8,760 (every hour of a year from 1 January 00:00), "
                    "24 (a typical day) or 288 (a typical day for each month, January first).")


def balance(gen: np.ndarray, dem: np.ndarray, export_limit_mw: float | None) -> dict:
    """Hour by hour: what the site uses itself, what it exports up to the limit, what is curtailed, what it imports."""
    used = np.minimum(gen, dem)
    surplus = gen - used
    exported = surplus if export_limit_mw is None else np.minimum(surplus, float(export_limit_mw))
    curtailed = surplus - exported
    imported = dem - used
    return {"used": used, "exported": exported, "curtailed": curtailed, "imported": imported}


def _example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    h = np.arange(HOURS)
    wind = np.clip(18 + 10 * np.sin(2 * np.pi * (h % 24 - 2) / 24) + 9 * np.sin(2 * np.pi * h / HOURS) + rng.normal(0, 7, HOURS), 0, 45)
    g = folder / "hourly_generation.csv"
    g.write_text("hour_of_year,net_mw\n" + "".join(f"{i + 1},{v:.3f}\n" for i, v in enumerate(wind)), encoding="utf-8")
    day = [14, 13, 13, 13, 14, 16, 20, 24, 26, 27, 27, 27, 26, 27, 27, 26, 25, 24, 24, 23, 21, 19, 17, 15]     # a works running two shifts
    d = folder / "demand_typical_day.csv"
    d.write_text("demand_mw\n" + "".join(f"{v}\n" for v in day), encoding="utf-8")
    return {"generation": str(g), "demand": str(d), "export_limit_mw": 10.0}


def run(a: dict, out: Path, log) -> dict:
    gen = output_of(a["generation"])
    if a.get("demand"):
        dem = year_of(_column(a["demand"], ("demand_mw", "load_mw", "mw"), "demand"), Path(a["demand"]).name, "demand")
    elif a.get("constant_demand_mw") is not None:
        dem = np.full(HOURS, float(a["constant_demand_mw"]))
    else:
        raise ToolError("Give a demand file, or a constant demand in MW.")
    shift = int(round(float(a["generation_utc_offset_h"]) - float(a["demand_utc_offset_h"])))
    if shift:                                   # the demand is moved onto the generation's clock
        dem = np.roll(dem, shift)
        log(f"The demand is moved by {shift:+d} h onto the generation's clock.")
    limit = None if a.get("export_limit_mw") is None else float(a["export_limit_mw"])
    b = balance(gen, dem, limit)
    tot = {k: float(v.sum()) / 1000.0 for k, v in b.items()}           # GWh
    g_gwh, d_gwh = float(gen.sum()) / 1000.0, float(dem.sum()) / 1000.0
    check_g = abs(tot["used"] + tot["exported"] + tot["curtailed"] - g_gwh)
    check_d = abs(tot["used"] + tot["imported"] - d_gwh)
    edges = np.cumsum((0,) + MONTH_DAYS) * 24
    monthly = [[MONTHS[m]] + [round(float(x[edges[m]:edges[m + 1]].sum()) / 1000.0, 2) for x in (gen, dem, b["used"], b["exported"], b["curtailed"], b["imported"])]
               for m in range(12)]
    common.write_csv(out / "hourly_balance.csv", ["hour_of_year", "generation_mw", "demand_mw", "used_on_site_mw", "exported_mw", "curtailed_mw", "imported_mw"],
                     [[i + 1, round(float(gen[i]), 3), round(float(dem[i]), 3), round(float(b["used"][i]), 3), round(float(b["exported"][i]), 3),
                       round(float(b["curtailed"][i]), 3), round(float(b["imported"][i]), 3)] for i in range(HOURS)])
    common.write_csv(out / "monthly_balance.csv", ["month", "generation_gwh", "demand_gwh", "used_on_site_gwh", "exported_gwh", "curtailed_gwh", "imported_gwh"], monthly)
    met = 100.0 * tot["used"] / d_gwh if d_gwh else 0.0
    cautions = []
    if tot["curtailed"] > 0.05 * g_gwh:
        cautions.append(f"{100 * tot['curtailed'] / g_gwh:.0f} % of the generation has nowhere to go under the export limit: a larger "
                        "connection, a smaller farm or storage would change that.")
    if a.get("demand") and _column(a["demand"], ("demand_mw", "load_mw", "mw"), "demand").size != HOURS:
        cautions.append("The demand is a typical day repeated: weekends, holidays and seasons are not in it.")
    return {
        "headline": f"The farm covers {met:.0f} % of the demand over the year; {tot['exported']:.1f} GWh is exported"
                    + (f" and {tot['curtailed']:.1f} GWh curtailed under the {limit:g} MW export limit." if limit is not None else "."),
        "tiles": [{"k": "Generation", "v": f"{g_gwh:.1f} GWh", "s": "a year"}, {"k": "Demand", "v": f"{d_gwh:.1f} GWh", "s": "a year"},
                  {"k": "Used on site", "v": f"{tot['used']:.1f} GWh", "s": f"{met:.0f} % of the demand; {100 * tot['used'] / g_gwh if g_gwh else 0:.0f} % of the generation"},
                  {"k": "Exported", "v": f"{tot['exported']:.1f} GWh", "s": "no limit" if limit is None else f"limit {limit:g} MW"},
                  {"k": "Curtailed", "v": f"{tot['curtailed']:.1f} GWh", "s": "above the export limit"},
                  {"k": "Imported", "v": f"{tot['imported']:.1f} GWh", "s": f"in {int((b['imported'] > 1e-9).sum()):,} hours"}],
        "tables": [{"title": "Month by month, GWh", "head": ["Month", "Generation", "Demand", "Used on site", "Exported", "Curtailed", "Imported"], "rows": monthly, "note": A_YEAR}],
        "cautions": cautions,
        "notes": [f"Every hour balances: generation = used + exported + curtailed (off by {check_g:.6f} GWh over the year); demand = used + imported (off by {check_d:.6f} GWh).",
                  f"Clocks: the generation is at UTC{float(a['generation_utc_offset_h']):+g} h and the demand at UTC{float(a['demand_utc_offset_h']):+g} h; the demand was moved by {shift:+d} h.",
                  "No storage, no losses between the farm and the load, and a demand that never bends to the wind."],
        "files": [{"file": "hourly_balance.csv", "what": "Every hour: generation, demand, used, exported, curtailed, imported"},
                  {"file": "monthly_balance.csv", "what": "The same by month"}],
        "data": {"generation_gwh": g_gwh, "demand_gwh": d_gwh, **{f"{k}_gwh": v for k, v in tot.items()}, "demand_met_pct": met,
                 "shift_h": shift, "reconcile_generation_gwh": check_g, "reconcile_demand_gwh": check_d},
        "models_used": [],
    }


register(Tool(
    "generation_vs_demand", "Generation against demand", "Decide",
    "A year of hourly generation set against a demand profile: what the site uses itself, exports, curtails under an export limit, and imports.",
    [Param("generation", "Hourly generation", "file", required=True, help="8,760 hours with a column net_mw: a layout's hourly_output_typical_year.csv."),
     Param("demand", "Demand profile", "file", help="A column demand_mw with 8,760 hours, 24 hours (a typical day) or 288 (a typical day for each month)."),
     Param("constant_demand_mw", "Or a constant demand", "number", unit="MW", low=0, high=100000),
     Param("export_limit_mw", "Export limit", "number", unit="MW", low=0, high=100000, help="Leave empty for no limit; 0 for no export at all."),
     Param("generation_utc_offset_h", "Clock of the generation, hours from UTC", "number", default=0.0, low=-12, high=14, advanced=True,
           help="The hourly output is on the logger's clock. Give both clocks when they differ: the demand is moved onto the generation's."),
     Param("demand_utc_offset_h", "Clock of the demand, hours from UTC", "number", default=0.0, low=-12, high=14, advanced=True)],
    run, gives="Used on site, exported, curtailed and imported energy by year and month, and every hour in a file.", label="Experimental",
    example=_example))
