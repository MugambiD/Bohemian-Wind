"""When and from where the farm produces: month by hour, month by month with its range, and by direction, for the farm and
for every turbine.

The sums are in energy/production.py; each table is checked against the energy of the file it came from.

[COMPLIANCE] Tables of a developer's estimate for a generic turbine: not for financing decisions.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..energy import A_YEAR, EnergyError, production, series
from ..notices import FOOT
from . import Param, Tool, ToolError, common, register, remark

WHAT = {"net, after every loss": "net_mw", "after wakes": "after_wake_mw", "gross": "gross_mw"}
COMPASS = {12: ("N", "NNE", "ENE", "E", "ESE", "SSE", "S", "SSW", "WSW", "W", "WNW", "NNW"),
           16: ("N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW")}


def _example(folder: Path) -> dict:
    from .losses import invented_year  # noqa: PLC0415
    return {"generation": str(invented_year(folder)), "capacity_mw": 42.0}


def _names(n: int, centres: list) -> list:
    return [f"{c:g}°" + (f" {COMPASS[n][i]}" if n in COMPASS else "") for i, c in enumerate(centres)]


def _picture(path: Path, mw: np.ndarray) -> None:
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    fig, ax = plt.subplots(figsize=(9, 4.2), dpi=110)
    im = ax.imshow(mw, aspect="auto", cmap="viridis", vmin=0)
    ax.set_yticks(range(12), series.MONTHS)
    ax.set_xticks(range(0, 24, 3), [f"{h:02d}:00" for h in range(0, 24, 3)])
    ax.set_xlabel("Hour of the day, on the clock of the file")
    ax.set_title("Mean output by month and hour, MW", loc="left", fontsize=10)
    fig.colorbar(im, ax=ax, pad=0.02)
    fig.text(0.01, 0.01, FOOT, fontsize=7, color="#666666")
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(path)
    plt.close(fig)


def run(a: dict, out: Path, log) -> dict:
    try:
        return _run(a, out, log)
    except EnergyError as e:
        raise ToolError(str(e)) from e


def _run(a: dict, out: Path, log) -> dict:
    p, lay = None, {}
    if a.get("project"):
        from ..project import Project, ProjectError  # noqa: PLC0415
        try:
            p = Project.open(a["project"])
        except ProjectError as e:
            raise ToolError(str(e)) from e
        lay = p.result("layout") or {}
        if not lay:
            raise ToolError("This project has no layout yet: run Layout and energy first, or leave the project out.")
    h = lay.get("hourly") or {}
    own = lambda key: str(p.folder / h[key]) if p and h.get(key) and (p.folder / h[key]).is_file() else None  # noqa: E731
    gen, measured = a.get("generation") or own("typical_csv"), a.get("measured") or own("measured_csv")
    if not gen:
        raise ToolError("Give the hourly output of the farm (a layout's hourly_output_typical_year.csv), or a project whose layout has one.")
    column = WHAT[a["what"]]
    s = series.read(gen, column)
    if s.gaps:
        remark(s.gaps)
    cap = a.get("capacity_mw") or lay.get("capacity_mw")
    if not cap:
        raise ToolError("Give the capacity of the farm in MW: the capacity factors are shares of it.")
    if np.nanmax(s.mw) > cap * 1.001:
        raise ToolError(f"The output goes up to {np.nanmax(s.mw):.1f} MW, above the capacity given ({cap:g} MW).")
    if lay.get("capacity_mw") and any(o and Path(str(gen)).resolve() == Path(o).resolve() for o in (own("typical_csv"), own("measured_csv"))) and abs(cap / float(lay["capacity_mw"]) - 1.0) > 0.02:
        raise ToolError(f"The output is that of the project's layout, which has {float(lay['capacity_mw']):g} MW, and {cap:g} MW are given here. It is not brought to another size: leave the capacity empty.")
    n = int(a["sectors"])
    total = s.mwh() / 1000.0
    grid, months = production.month_by_hour(s), production.monthly(s, cap)
    off = {"month by hour": abs(grid["mwh"].sum() / 1000.0 - total), "months": abs(sum(m["gwh"] for m in months) - total)}
    unit = "GWh a year" if s.is_year else "GWh over the records"
    ranges = production.month_ranges(series.read(measured, column), cap) if measured else None
    pc = lambda v: "" if v is None else f"{100 * v:.0f}"  # noqa: E731
    head = ["Month", "Energy, GWh", "Capacity factor, %", "Poor day, %", "Good day, %"] + (["Measured years", "Lowest, %", "Highest, %"] if ranges else [])
    rows = [[m["month"], f"{m['gwh']:.2f}", pc(m["capacity_factor"]), pc(m["poor_day"]), pc(m["good_day"])]
            + ([len(ranges[i]["years"]), pc(ranges[i]["low"]), pc(ranges[i]["high"])] if ranges else []) for i, m in enumerate(months)]
    mean = s.mwh() / (np.isfinite(s.mw).sum() * s.step_h) / cap
    rows.append(["All", f"{total:.2f}", pc(mean), "", ""] + (["", "", ""] if ranges else []))
    tables = [{"title": f"Month by month ({s.column.replace('_mw', '').replace('_', ' ')})", "head": head, "rows": rows,
               "note": "Capacity factors. A poor day is passed on nine days of ten, a good one on one day of ten." + (
                   f" The lowest and the highest are the same calendar month in different years of the record, months with {100 * production.MONTH_SHARE:.0f} % of their hours or more." if ranges else "") + (f" {A_YEAR}" if s.is_year else "")},
              {"title": "Mean output by month and hour of the day, MW", "head": ["Month"] + [f"{i:02d}" for i in range(24)],
               "rows": [[series.MONTHS[i]] + ["" if np.isnan(v) else f"{v:.1f}" for v in grid["mw"][i]] for i in range(12)]}]
    common.write_csv(out / "month_by_hour_mw.csv", ["month"] + [f"h{i:02d}" for i in range(24)], [[i + 1] + ["" if np.isnan(v) else f"{v:.6f}" for v in grid["mw"][i]] for i in range(12)])
    common.write_csv(out / "monthly.csv", ["month", "gwh", "records", "capacity_factor", "poor_day_capacity_factor", "good_day_capacity_factor", "measured_low", "measured_high"],
                     [[i + 1, f"{m['gwh']:.6f}", m["records"]] + ["" if v is None else f"{v:.5f}" for v in (m["capacity_factor"], m["poor_day"], m["good_day"], *((ranges[i]["low"], ranges[i]["high"]) if ranges else (None, None)))]
                      for i, m in enumerate(months)])
    files = [{"file": "month_by_hour_mw.csv", "what": "Mean output, 12 months by 24 hours"}, {"file": "monthly.csv", "what": "Every month with its range"}]
    cautions, notes, best, data = [], [], None, {}
    if s.wd is not None:
        d = production.by_direction(s, n)
        names = _names(n, d["centres"])
        off["directions"] = abs((d["mwh"].sum() + d["no_direction_mwh"]) / 1000.0 - total)
        dr = [[nm, f"{e / 1000:.2f}", f"{100 * e / 1000 / total if total else 0:.1f}", f"{100 * q / (d['hours'].sum() + d['no_direction_hours']):.1f}"] for nm, e, q in zip(names, d["mwh"], d["hours"])]
        if d["no_direction_hours"]:
            dr.append(["No direction measured", f"{d['no_direction_mwh'] / 1000:.2f}", f"{100 * d['no_direction_mwh'] / 1000 / total:.1f}", f"{100 * d['no_direction_hours'] / (d['hours'].sum() + d['no_direction_hours']):.1f}"])
        tables.append({"title": "The farm by wind direction", "head": ["Wind from", unit, "% of the energy", "% of the time"], "rows": dr, "note": A_YEAR if s.is_year else ""})
        common.write_csv(out / "farm_by_direction.csv", ["sector_centre_deg", "gwh", "hours"], [[f"{c:g}", f"{e / 1000:.6f}", f"{q:g}"] for c, e, q in zip(d["centres"], d["mwh"], d["hours"])]
                         + [["none", f"{d['no_direction_mwh'] / 1000:.6f}", f"{d['no_direction_hours']:g}"]])
        files.append({"file": "farm_by_direction.csv", "what": "The farm's energy by wind direction"})
        best = names[int(np.argmax(d["mwh"]))]
        data["by_direction_gwh"] = (d["mwh"] / 1000).tolist()
        data["no_direction_gwh"] = d["no_direction_mwh"] / 1000
    if p:
        from ..project import ProjectError  # noqa: PLC0415
        log("Every turbine by direction, with the layout's own wake model ...")
        try:
            t = production.by_direction_and_turbine(p, n, log)
        except ProjectError as e:
            raise ToolError(str(e)) from e
        sums, p50 = t["mwh"].sum(axis=1), np.array(t["p50_mwh"])
        off["turbines against the layout"] = float(abs(sums.sum() - p50.sum()) / 1000.0)
        rel = float(np.abs(sums / p50 - 1).max())
        if rel > 0.002:
            cautions.append(f"The turbines by direction add to {sums.sum() / 1000:.1f} GWh and the layout says {p50.sum() / 1000:.1f} GWh: the wind or the settings changed since the layout ran. Run Layout and energy again.")
        names = _names(n, t["centres"])
        tables.append({"title": "Every turbine by wind direction, MWh a year after every loss", "head": ["Turbine"] + names + ["All"],
                       "rows": [[i] + [f"{v:,.0f}" for v in r] + [f"{r.sum():,.0f}"] for i, r in zip(t["ids"], t["mwh"])] + [["All"] + [f"{v:,.0f}" for v in t["mwh"].sum(axis=0)] + [f"{sums.sum():,.0f}"]],
                       "note": "From the layout's own wake calculation on the fitted wind climate, not from the hours: its split over the directions can differ a little from the farm's table above."})
        common.write_csv(out / "turbines_by_direction_mwh.csv", ["turbine"] + [f"{c:g}" for c in t["centres"]] + ["all"], [[i] + [f"{v:.3f}" for v in r] + [f"{r.sum():.3f}"] for i, r in zip(t["ids"], t["mwh"])])
        files.append({"file": "turbines_by_direction_mwh.csv", "what": "Every turbine by wind direction"})
        data["turbines_by_direction_mwh"] = dict(zip(t["ids"], t["mwh"].tolist()))
        data["turbines_off_pct"] = 100 * rel
    _picture(out / "month_by_hour.png", grid["mw"])
    if s.source is not None:
        filled = float(100.0 * np.mean([not str(x).startswith("measured") for x in s.source]))
        if filled > 10:
            cautions.append(f"{filled:.0f} % of the hours were filled and not measured in the month chosen for them.")
    if not s.is_year:
        cautions.append("The records are not one whole year: the energies are of the records, and a calendar month measured twice counts twice.")
    top, low = max(months, key=lambda m: m["capacity_factor"] or 0), min(months, key=lambda m: m["capacity_factor"] if m["capacity_factor"] is not None else 9)
    day = np.nansum(grid["mwh"], axis=0) / np.maximum(grid["records"].sum(axis=0) * s.step_h, 1e-9)
    notes += ["Every table closes: its parts add to the energy of the file (" + "; ".join(f"{k} off by {v:.6f} GWh" for k, v in off.items()) + ").",
              "Hours are those of the file's own clock (the logger's), which can be UTC and not local time."]
    if not ranges:
        notes.append("No range from year to year: give the measured hours (hourly_output_measured.csv) of a record of two years or more.")
    elif max(len(r["years"]) for r in ranges) < 2:
        notes.append("Every calendar month was measured in one year only: the lowest and the highest are the same.")
    return {
        "headline": f"{total:.1f} {unit}: {top['month']} gives the most for its length (capacity factor {pc(top['capacity_factor'])} %), {low['month']} the least ({pc(low['capacity_factor'])} %)"
                    + (f"; the most energy comes with wind from {best}." if best else "."),
        "tiles": [{"k": "Energy", "v": f"{total:.1f} GWh", "s": f"{unit.replace('GWh ', '')}, {s.column.replace('_mw', '').replace('_', ' ')}"}, {"k": "Capacity factor", "v": f"{100 * mean:.1f} %", "s": f"of {cap:g} MW"},
                  {"k": "Best month", "v": top["month"], "s": f"{pc(top['capacity_factor'])} %"}, {"k": "Poorest month", "v": low["month"], "s": f"{pc(low['capacity_factor'])} %"},
                  {"k": "Best hour of the day", "v": f"{int(np.argmax(day)):02d}:00", "s": f"{day.max():.1f} MW on average; the poorest is {int(np.argmin(day)):02d}:00 with {day.min():.1f}"}],
        "tables": tables, "cautions": cautions, "notes": notes, "images": [{"file": "month_by_hour.png", "alt": "Mean output of the farm by month and hour of the day"}],
        "files": files + [{"file": "month_by_hour.png", "what": "The picture"}],
        "data": {"energy_gwh": total, "is_a_year": s.is_year, "monthly": months, "ranges": ranges, "month_by_hour_mw": grid["mw"].tolist(), "off_gwh": off, **data}, "models_used": [f"wake:{lay['wake_model']}"] if p else [],
    }


register(Tool(
    "production_tables", "Output by month, hour and direction", "Design",
    "A layout's output by month and hour of the day, month by month with its range, and by wind direction, for the farm and for every turbine. Every table adds up to the energy.",
    [Param("project", "Project folder", "folder", help="Takes the layout's own hourly output, and adds every turbine by wind direction."),
     Param("generation", "Hourly output", "file", help="A layout's hourly_output_typical_year.csv, or any table with an output in MW and its time."),
     Param("measured", "Hourly output of the measured period", "file", help="hourly_output_measured.csv: how much the same month differs from one year to the next."),
     Param("capacity_mw", "Capacity of the farm", "number", unit="MW", low=0.01, high=100000),
     Param("what", "Output", "choice", default="net, after every loss", choices=tuple(WHAT)),
     Param("sectors", "Direction sectors", "choice", default="12", choices=("12", "16", "36"))],
    run, gives="Twelve months by 24 hours, monthly energy with its range, energy by wind direction for the farm and each turbine, as tables and files.", label="Experimental", example=_example))
