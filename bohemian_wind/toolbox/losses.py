"""The losses of a wind farm as one checked table, and the ones that follow the hours worked out from an hourly output.

The method is in energy/losses.py. This tool reads the inputs, refuses a loss that would be taken off twice, and writes
the table back in a form that can be changed and given again.

[COMPLIANCE] A developer's table of losses, most of them assumed: not for financing decisions. The project's own table
in Layout and energy is not changed by it.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from ..energy import A_YEAR, EnergyError, budget, losses, record, series
from . import Param, Tool, ToolError, common, register, remark
from .demand import _column, year_of
from .. import tables

NOUGHTS = ("outages of the grid", "orders to export nothing")


def invented_year(folder: Path) -> Path:
    """A year of an invented 42 MW wind farm at a windy, hot site: for the examples of the energy tools."""
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(23)
    n = series.HOURS_YEAR
    e = rng.normal(size=n)
    z = np.empty(n)
    z[0] = e[0]
    for i in range(1, n):                                        # an hour looks like the one before it
        z[i] = 0.93 * z[i - 1] + np.sqrt(1 - 0.93 ** 2) * e[i]
    from scipy.special import ndtr  # noqa: PLC0415
    h, month = np.tile(np.arange(24), 365), np.repeat(np.arange(1, 13), np.array(series.MONTH_DAYS) * 24)
    ws = 10.2 * (-np.log(np.clip(1 - ndtr(z), 1e-12, 1))) ** (1 / 2.0) * (1 + 0.12 * np.cos(2 * np.pi * (h - 2) / 24)) * (1 + 0.15 * np.sin(2 * np.pi * (month - 1) / 12))
    wd = (70 + 45 * np.interp(np.arange(n), np.arange(0, n, 24), rng.normal(size=365)) + rng.normal(0, 10, n)) % 360
    temp = 29 + 5 * np.sin(2 * np.pi * (month - 3) / 12) + 8 * np.sin(2 * np.pi * (h - 9) / 24) + rng.normal(0, 1, n)
    one = np.where((ws < 3) | (ws >= 25), 0.0, np.minimum((ws ** 3 - 27) / (12.0 ** 3 - 27), 1.0))
    wake = 1 - 0.12 * np.clip((13 - ws) / 6, 0, 1)
    gross = 42.0 * one
    f = folder / "invented_hourly_output.csv"
    pd.DataFrame({"hour_of_year": np.arange(1, n + 1), "month": month, "day": np.concatenate([np.repeat(np.arange(1, d + 1), 24) for d in series.MONTH_DAYS]), "hour": h,
                  "wind_speed_hub_ms": ws.round(2), "direction_deg": wd.round(0), "temperature_c": temp.round(1), "gross_mw": gross.round(3),
                  "after_wake_mw": (gross * wake).round(3), "net_mw": (gross * wake * budget.loss_factor()).round(3)}).to_csv(f, index=False, lineterminator="\n")
    return f


def _example(folder: Path) -> dict:
    g = invented_year(folder)
    d, r = folder / "invented_derating.csv", folder / "invented_curtailment.csv"
    d.write_text("temperature_c,max_power_pct\n35,100\n40,85\n45,0\n", encoding="utf-8")
    r.write_text(",".join(losses.RULE_COLUMNS) + "\nBats at dusk and night (invented),wildlife,3-5;9-11,18-6,,6,,,15,,0,\n"
                                                 "Quiet nights for the nearest homes (invented),noise,,22-6,5,12,,,,,50,40\n", encoding="utf-8")
    return {"generation": str(g), "capacity_mw": 42.0, "restart_ms": 21.0, "derating": str(d), "curtailment": str(r), "export_limit_mw": 36.0,
            "degradation_pct_year": 0.4, "years": 25}


def _numbers(path, names: tuple, what: str) -> np.ndarray:
    """A column that may hold negative values and gaps (temperatures)."""
    rows = tables.rows(path)
    col = next((c for c in (rows[0] if rows else ()) if c in names), None)
    if col is None:
        raise ToolError(f"{Path(path).name} has no column named {' or '.join(names)} ({what}).")
    return pd.to_numeric(pd.Series([r[col] for r in rows]), errors="coerce").to_numpy(dtype=float)


def _project(folder) -> dict:
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(folder)
    except ProjectError as e:
        raise ToolError(str(e)) from e
    lay = p.result("layout")
    if not lay:
        raise ToolError("This project has no layout yet: run Layout and energy first, or leave the project out and give the figures.")
    return {"table": record.losses_of(p), "capacity_mw": lay["capacity_mw"], "after_wake_gwh": lay.get("after_wake_gwh"), "gross_gwh": lay["gross_gwh"],
            "wake_pct": lay["wake_loss_pct"], "carry": h["carry"] * h["factor"] if (h := lay.get("hourly") or {}).get("carry") and h.get("factor") else None,
            "height_m": p.climate().get("height_m")}


def _fine(a: dict, p: dict, s, timed) -> tuple | None:
    """High-wind stops on the mast's own records, which are finer than the hours: (per cent, in words)."""
    from .energy_methods import read_mast  # noqa: PLC0415
    k = a.get("timeseries_factor") or p.get("carry")
    if not k:
        raise ToolError("The mast's records need a factor that carries them to the hub: give one, or a project whose layout has it.")
    if s.ws is None:
        raise ToolError(f"{s.name} has no wind speed: the farm's output curve cannot be read from it.")
    m = read_mast(a["timeseries"], p.get("height_m"))
    v = m["ws"].to_numpy(dtype=float) * float(k)
    step = float(np.median(np.diff(m["ws"].index.values).astype("timedelta64[s]").astype(float))) / 60.0
    if step / 60.0 >= s.step_h:
        return None                                              # no finer than the output itself
    pct = losses.hysteresis_pct(v, series.farm_curve(s.ws, s.mw), timed.cut_out, timed.restart)
    return pct, f"stop at {timed.cut_out:g} m/s, start again below {timed.restart:g} m/s, on the mast's {step:g}-minute records at the hub (x {float(k):.3f})"


def _pct(v, d=2) -> str:
    return "" if v is None else f"{v:.{d}f}"


def run(a: dict, out: Path, log) -> dict:
    try:
        return _run(a, out, log)
    except EnergyError as e:
        raise ToolError(str(e)) from e


def _run(a: dict, out: Path, log) -> dict:
    p = _project(a["project"]) if a.get("project") else {}
    if a.get("losses"):
        items, table = losses.read(a["losses"]), Path(a["losses"]).name
    else:
        items, table = losses.from_budget(p.get("table")), "the project's own table" if p else "the program's starting values, all assumed"
    starts = a["starts_from"]
    column = {v: k for k, v in {"gross_mw": losses.GROSS, "after_wake_mw": losses.AFTER_WAKES, "net_mw": losses.NET}.items()}[starts]
    s = series.read(a["generation"], column) if a.get("generation") else None
    if s and s.gaps:
        remark(s.gaps)
    cap = a.get("capacity_mw") or p.get("capacity_mw")
    timed = losses.Timed(cut_out=float(a["cut_out_ms"]), restart=a.get("restart_ms"), outage_wind_link=float(a["outage_wind_link"]))
    zeros = False
    if a.get("derating"):
        t = _numbers(a["derating"], ("temperature_c", "temp_c"), "air temperature")
        m = _numbers(a["derating"], ("max_power_pct", "power_pct"), "highest power in per cent of rated")
        if not (np.isfinite(t).all() and np.isfinite(m).all()):
            raise ToolError(f"{Path(a['derating']).name} has a cell that is not a number.")
        timed.derating = list(zip(t, m))
    if a.get("curtailment"):
        timed.rules = losses.read_rules(a["curtailment"])
    if a.get("export_limits"):
        timed.export_limit_mw = year_of(_column(a["export_limits"], ("export_limit_mw", "limit_mw", "mw"), "export limit"), Path(a["export_limits"]).name, "export limit")
        zeros = bool((timed.export_limit_mw == 0).any()) and a["noughts_are"] == NOUGHTS[0]
        if a.get("export_limit_mw") is not None:
            timed.export_limit_mw = np.minimum(timed.export_limit_mw, float(a["export_limit_mw"]))
    elif a.get("export_limit_mw") is not None:
        timed.export_limit_mw = float(a["export_limit_mw"])
    if s is None and (timed.categories() or timed.outage_wind_link):
        raise ToolError("Losses that follow the hours need the hourly output: give the generation file (a layout's hourly_output_typical_year.csv).")
    if s is not None:
        if not cap:
            raise ToolError("Give the capacity of the farm in MW: limits and deratings are shares of it.")
        if np.nanmax(s.mw) > float(cap) * 1.02:
            raise ToolError(f"The output goes up to {np.nanmax(s.mw):.1f} MW, above the capacity given ({float(cap):g} MW). It is not brought to another size without your word: give the capacity of the farm whose output this is.")
        if a.get("temperature"):
            s.temp = _numbers(a["temperature"], series.NAMES["temp"], "air temperature")
            if s.temp.size != s.mw.size:
                raise ToolError(f"{Path(a['temperature']).name} holds {s.temp.size:,} temperatures and the output {s.mw.size:,} records: they must match, record for record.")
        if a.get("timeseries") and timed.restart is not None:
            timed.hysteresis = _fine(a, p, s, timed)
        if timed.export_limit_mw is not None and np.ndim(timed.export_limit_mw) and s.mw.size != series.HOURS_YEAR:
            raise ToolError("An export limit by the hour goes with a year of 8,760 hours.")
    if a.get("wake_loss_pct") is not None and starts == losses.GROSS and not any(i.category == "wake_internal" for i in items):
        items.insert(0, losses.item("wake_internal", None, a["wake_loss_pct"], losses.CALCULATED, "wake loss given for this layout"))
    elif starts == losses.GROSS and p and not any(i.category == "wake_internal" for i in items):
        items.insert(0, losses.item("wake_internal", None, p["wake_pct"], losses.CALCULATED, "the layout's own wake calculation"))
    calc = timed.categories() + (("degradation",) if a.get("degradation_pct_year") else ())
    old = [i for i in items if i.time != losses.CONSTANT and i.category in calc]       # rows this tool wrote in an earlier run
    items = [i for i in items if i not in old]
    found = losses.check(items, starts_from=starts, calculated=calc, noise_mode_curve=a["noise_mode_curve"], neighbours_in_wakes=a["neighbours_in_wakes"], export_zeros=zeros)
    losses.refuse(found)
    given = losses.total_pct(items)
    if a.get("degradation_pct_year"):
        rate, years = float(a["degradation_pct_year"]), float(a["years"])
        items.append(losses.item("degradation", "Degradation over the life", losses.degradation_mean_pct(rate, years), losses.ASSUMED,
                                 f"{rate:g} % a year on the year before (a rate you gave), mean over {years:g} years", time=losses.YEARLY))
    rows, cautions, energy, files = [], [], None, []
    if s is not None:
        r = losses.sequence(s, items, timed, float(cap))
        cautions += r["cautions"]
        rows, total, energy = r["rows"], r["total_pct"], (r["start_mwh"] / 1000.0, r["end_mwh"] / 1000.0)
        frame = pd.DataFrame({k: v for k, v in (("month", s.month), ("hour", s.hour)) if v is not None})
        frame.insert(0, "record", np.arange(1, s.mw.size + 1))
        frame["before_mw"], frame["after_every_loss_mw"] = np.round(s.mw, 3), np.round(r["mw"], 3)
        frame.to_csv(out / "output_after_losses.csv", index=False, lineterminator="\n")
        files.append({"file": "output_after_losses.csv", "what": "Every record before and after the losses"})
        calculated = [losses.item(x["category"], x["item"], min(x["pct"], 99.999), losses.CALCULATED, x["source"], None, losses.HOURLY)
                      for x in rows if x["basis"] == losses.CALCULATED and x["time"] == losses.HOURLY]
        shown = losses.in_order(items + calculated)
    else:
        total, shown = losses.total_pct(items), losses.in_order(items)
        g = a.get("energy_gwh") or (p.get("gross_gwh") if starts == losses.GROSS else p.get("after_wake_gwh") if starts == losses.AFTER_WAKES else None)
        if g:
            rows = [{**w, "alone_pct": w["pct"], "records": None} for w in losses.waterfall(items, float(g) * 1000.0)]
            energy = (float(g), float(g) * (1 - total / 100.0))
    sig, silent = losses.sigma_pct(items)
    missing = losses.not_considered(shown, dealt_with=("wake_internal",) if starts != losses.GROSS else ())
    losses.to_csv(shown, out / "losses.csv")
    losses.to_json(shown, out / "losses.json")
    files = [{"file": "losses.csv", "what": "The table, to change in a spreadsheet and give again"}, {"file": "losses.json", "what": "The same for programs"}] + files
    year = s is None or s.is_year
    unit = "GWh a year" if year else "GWh over the records"
    by = {b: sum(x["loss"] for x in rows if x["basis"] == b) for b in (losses.CALCULATED, losses.MEASURED, losses.ASSUMED)} if rows else {}
    tables = [{"title": "The losses, in the order they are taken off", "head": ["Loss", "Category", "%", "Basis", "Where the figure comes from", "1 sigma, points", "Changes with"],
               "rows": [[i.item, losses.NAMES[i.category], _pct(i.pct), i.basis, i.source, _pct(i.sigma_pct), {"constant": "nothing"}.get(i.time, i.time.replace("follows ", "").replace("grows with ", ""))]
                        for i in shown],
               "note": "Each per cent is of the energy that reaches that row, so they multiply and do not add."}]
    if rows:
        tables.append({"title": "What each takes", "head": ["Loss", f"Before, {unit}", "Lost, GWh", "%", "% if it were the only one", "Records touched"],
                       "rows": [[x["item"], f"{x['before'] / 1000:.2f}", f"{x['loss'] / 1000:.2f}", _pct(x["pct"]), _pct(x["alone_pct"]), "all" if x["records"] is None else f"{x['records']:,}"] for x in rows],
                       "note": "Losses that follow the hours meet each other: one taken later finds less to take than it would alone." + (f" {A_YEAR}" if s is not None and s.is_year else "")})
    tables.append({"title": "Not considered", "head": ["Loss", "What that means"], "rows": [[losses.NAMES[k], "counted as nought; nobody looked"] for k in missing],
                   "note": "A loss that was not looked at is not a loss that is not there."})
    if found:
        tables.append({"title": "Could be counted twice", "head": ["Row", "Why"], "rows": [[f["what"], f["why"]] for f in found]})
        cautions.append(f"{len(found)} thing{'s' if len(found) != 1 else ''} in the table could be counted twice: see 'Could be counted twice'.")
    if silent:
        cautions.append(f"{silent} of {sum(i.pct is not None for i in items)} rows state no uncertainty, so the uncertainty of the losses ({sig:.1f} %) is too low." if sig else
                        "No row states its uncertainty: none can be given for the losses.")
    if timed.restart is not None:
        cautions.append("Every turbine is taken to stop and start with the one wind speed of the series. In a real farm they do so one by one.")
    n_assumed = sum(1 for i in shown if i.basis == losses.ASSUMED and i.pct)
    after = {losses.GROSS: "from the gross energy", losses.AFTER_WAKES: "after wakes", losses.NET: "from the net energy"}[starts]
    return {
        "headline": f"The losses take {total:.1f} % {after}" + (f": {energy[0]:.1f} becomes {energy[1]:.1f} {unit}." if energy else ".")
                    + f" {n_assumed} of the {sum(1 for i in shown if i.pct)} rest on an assumption.",
        "tiles": [{"k": "All losses", "v": f"{total:.1f} %", "s": after}] + ([{"k": "Energy left", "v": f"{energy[1]:.1f} GWh", "s": unit.replace("GWh ", "")}] if energy else [])
                 + ([{"k": "Calculated or measured", "v": f"{(by[losses.CALCULATED] + by[losses.MEASURED]) / 1000:.1f} GWh", "s": "of the energy lost"},
                     {"k": "Assumed", "v": f"{by[losses.ASSUMED] / 1000:.1f} GWh", "s": "of the energy lost"}] if by else [])
                 + [{"k": "Not considered", "v": str(len(missing)), "s": f"of {len(losses.CATEGORIES)} kinds of loss"}],
        "tables": tables, "cautions": cautions,
        "notes": ([f"Worked out again, in place of what the table held from an earlier run: {', '.join(i.item for i in old)}."] if old else []) + [
                  f"The table read: {table}. Its fixed percentages leave a loss of {given:.2f} %; the program's starting table gives {100 * (1 - budget.loss_factor()):.2f} %.",
                  "Order: " + ", ".join(n.lower() if i else n for i, (_, n) in enumerate(losses.CATEGORIES)) + ".",
                  "Nothing in the project changes: to use a figure there, set it in Layout and energy."],
        "files": files,
        "data": {"total_pct": total, "table_pct": given, "energy_before_gwh": energy[0] if energy else None, "energy_after_gwh": energy[1] if energy else None, "is_a_year": bool(year),
                 "sigma_pct_of_energy": sig if sig else None, "rows_without_uncertainty": silent, "losses": [i.as_row() for i in shown], "steps": rows,
                 "not_considered": missing, "double_counting": found, "starts_from": starts},
        "models_used": [],
    }


register(Tool(
    "loss_budget", "Losses of the wind farm", "Design",
    "Every loss in one table that says what is calculated, measured, assumed or not considered, refuses a loss counted twice, and works out the ones that follow the hours.",
    [Param("generation", "Hourly output", "file", help="A layout's hourly_output_typical_year.csv (or hourly_output_measured.csv). Needed for losses that follow the hours."),
     Param("losses", "Table of losses", "file", help="A losses.csv or losses.json this tool wrote, changed by you. Empty: the project's own table, or the program's starting values."),
     Param("project", "Project folder", "folder", help="Optional: takes the layout's own losses, capacity and energy."),
     Param("starts_from", "The energy given is", "choice", default=losses.AFTER_WAKES, choices=losses.STARTS, help="What has been taken off it already, so that nothing is taken off twice."),
     Param("energy_gwh", "Energy, when there is no hourly output", "number", unit="GWh a year", low=0.001, high=1000000),
     Param("capacity_mw", "Capacity of the farm", "number", unit="MW", low=0.01, high=100000),
     Param("wake_loss_pct", "Wake loss, when starting from gross", "number", unit="%", low=0, high=99),
     Param("restart_ms", "Restart after high wind below", "number", unit="m/s", low=5, high=40, help="Empty: high-wind hysteresis is not worked out."),
     Param("timeseries", "Time series of the mast", "file", help="timeseries_by_height.csv of the mast data run: stops after high wind are then worked out on its 10-minute records and not on hours."),
     Param("timeseries_factor", "Mast wind speeds times, to reach the hub", "number", low=0.5, high=3, advanced=True, help="Taken from the project's layout when one is given."),
     Param("cut_out_ms", "Cut-out wind speed", "number", default=25.0, unit="m/s", low=10, high=40, advanced=True),
     Param("derating", "High-temperature derating", "file", help="A CSV with temperature_c and max_power_pct (highest power in per cent of rated). Yours to give: none comes with the program."),
     Param("temperature", "Air temperature", "file", advanced=True, help="A column temperature_c, one value a record, when the hourly output has none."),
     Param("curtailment", "Curtailment orders", "file", help="A CSV with the columns " + ", ".join(losses.RULE_COLUMNS) + ". Kind: noise, flicker, wildlife or operational. Hours 18-6 means 18:00 to 06:00 on the series' own clock."),
     Param("export_limit_mw", "Export limit", "number", unit="MW", low=0, high=100000),
     Param("export_limits", "Export limit by the hour", "file", advanced=True, help="A column export_limit_mw with 8,760, 24 or 288 values."),
     Param("noughts_are", "Hours with an export limit of nought are", "choice", default=NOUGHTS[0], choices=NOUGHTS, advanced=True),
     Param("degradation_pct_year", "Degradation", "number", unit="% a year", low=0, high=10, help="Each year on the year before. Empty: only what the table says."),
     Param("years", "Life of the project", "number", default=25.0, unit="years", low=1, high=60),
     Param("outage_wind_link", "Outages follow the wind", "number", default=0.0, low=0, high=5, advanced=True,
           help="0: as likely in any wind. 1: in proportion to the wind speed. An assumption, for seeing what it does."),
     Param("noise_mode_curve", "The energy already uses a noise mode's power curve", "bool", default=False, advanced=True),
     Param("neighbours_in_wakes", "Neighbouring farms stood in the wake calculation", "bool", default=False, advanced=True)],
    run, gives="The table with its basis, what each loss takes in the order given, what was not considered, and a file to change and give again.", label="Experimental",
    example=_example))
