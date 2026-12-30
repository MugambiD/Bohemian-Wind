"""Mast analysis on its own: logger files in, checked statistics out, with no project and no later step."""
from __future__ import annotations

from pathlib import Path

from .. import climate
from . import Param, Tool, ToolError, register

PUBLIC_DATA = ("Public measurements to try it on: the World Bank's wind measurement campaign in Zambia (ENERGYDATA.info, "
               "CC BY 4.0). Download a mast's two files (the _qc.csv and the _header.xlsx) in a browser, put them alone in "
               "a folder and choose that folder. For the Mpika mast the program should find 6.11 m/s at 80 m as the mean of "
               "monthly means and 6.06 m/s as the mean of all valid records.")


def _example(folder: Path) -> dict:
    """Invented mast records with five planted faults (the demo project's mast), written as logger files."""
    from datetime import date  # noqa: PLC0415

    import pandas as pd  # noqa: PLC0415

    from .. import demo  # noqa: PLC0415
    today = date.today()
    end = pd.Timestamp(today.year, today.month, 1)
    demo.write_toa5(demo.mast_frame(end - pd.DateOffset(months=14), end), folder / "invented mast")
    return {"data": str(folder / "invented mast"), "name": "Invented mast (five faults planted)"}


def run(a: dict, out: Path, log) -> dict:
    from .. import intake  # noqa: PLC0415
    src = Path(a["data"])
    settings = None
    vals = {k: a[v] for k, v in (("elevation_m", "elevation_m"), ("latitude", "lat"), ("longitude", "lon")) if a.get(v) is not None}
    if vals:
        import json  # noqa: PLC0415
        if ("latitude" in vals) != ("longitude" in vals):
            raise ToolError("Give both the latitude and the longitude, or neither.")
        vals["source"] = "entered for this run"
        settings = out / "site_settings.json"
        settings.write_text(json.dumps(vals, indent=1), encoding="utf-8")
    try:
        r = intake.run_checks(src, out, site_name=a.get("name") or None, settings_path=settings, log=log, work_height=a.get("work_height_m"),
                              exclusions=a.get("exclusions"), other_heights=a.get("other_heights") is not False)
    except intake.IntakeError as e:
        raise ToolError(str(e)) from e
    if not r.get("climate"):
        raise ToolError("The checks ran, but there were too few valid wind records to describe the wind. Open the report "
                        "in the run folder for the reasons.")
    run_dir = Path(r["run_dir"])
    rel = lambda p: str(Path(p).resolve().relative_to(out.resolve()).as_posix())  # noqa: E731
    both = r.get("momm_ws") is not None
    tiles = [{"k": "Mean wind speed", "v": f"{r['mean_ws']:.2f} m/s", "s": f"at {r['top_height_m']:g} m, mean of all valid records"},
             {"k": "Mean of monthly means", "v": f"{r['momm_ws']:.2f} m/s" if both else "not given",
              "s": "every calendar month weighed the same" if both else "needs all twelve calendar months"},
             {"k": "Valid data", "v": f"{r['recovery_pct']:.1f} %", "s": f"{r['records']:,} records at {r['top_height_m']:g} m"},
             {"k": "Period", "v": climate.length_words(r["period"]), "s": f"{r['period'][0][:10]} to {r['period'][1][:10]}; {r['months_usable']} calendar months with at least {100 * climate.MIN_MONTH_SHARE:.0f} % valid data"},
             {"k": "Shear exponent", "v": "none measured" if r.get("shear_alpha") is None else f"{r['shear_alpha']:.3f}",
              "s": r.get("shear_basis") or ""},
             {"k": "Turbulence at 15 m/s", "v": "not given" if r.get("ti15") is None else f"{r['ti15']:.3f}", "s": "representative intensity"}]
    f1 = lambda v, d=2: "" if v is None else f"{v:.{d}f}"  # noqa: E731
    tables = [{"title": "By height", "head": ["Height, m", "Mean of all valid records, m/s", "Mean of monthly means, m/s", "Valid, %",
                                                "Weibull A", "k"],
               "rows": [[f"{h['height_m']:g}", f1(h.get("mean_ws")), f1(h.get("momm_ws")), f1(h.get("recovery_pct"), 1),
                         f1(h.get("weibull_A")), f1(h.get("weibull_k"))] for h in r.get("heights") or []]}]
    x = r.get("exclusions")
    if x:                                                            # both figures side by side: with what the engineer decided, and without
        tables.append({"title": "With and without the engineer's exclusions", "head": ["Height, m", "Mean without, m/s", "Mean with, m/s", "Change, %",
                                                                                       "Valid records without", "Valid records with"],
                       "rows": [[f"{e['height_m']:g}", f1(e["mean_without"], 3), f1(e["mean_with"], 3), "" if e["change_pct"] is None else f"{e['change_pct']:+.2f}",
                                 f"{e['records_without']:,}", f"{e['records_with']:,}"] for e in x["effect"]],
                       "note": f"{x['file']}, applied after the automatic checks. The logger files are unchanged. Delete a line, or put # in front of it, and its effect is gone."})
        tables.append({"title": "What each line did", "head": ["Line", "Sensor", "Action", "From", "To", "Records", "In use before", "Reason", "Who", "Date"],
                       "rows": [[e["line"], e["applies_to"], e["action"] + ("" if e["factor"] is None else f" x {e['factor']:g}")
                                 + ("" if not e["offset"] else f" {e['offset']:+g}"), e["from"][:16], e["to"][:16], f"{e['records_logged']:,}",
                                 f"{e['in_use_before']:,}", e["reason"], e["who"], e["date"]] for e in x["lines"]]})
    files = [{"file": rel(r[k]), "what": w} for k, w in (("report", "The report of the checks (open in a browser)"),
                                                            ("excel", "Every table as a spreadsheet"),
                                                            ("climate", "The wind climate, for the later steps")) if r.get(k)]
    for name, what in (("timeseries_by_height.csv", "The checked records, one column a height"),
                       ("timeseries_with_flags.csv", "The records with the checks' flags"),
                       ("exclusions_applied.csv", "The engineer's lines with the records each one touched")):
        if (run_dir / name).is_file():
            files.append({"file": rel(run_dir / name), "what": what})
    cautions = [w for w in (r.get("height_warning"), r.get("shear_warning")) if w] + (x["cautions"] if x else [])
    if r.get("no_direction"):
        cautions.append("No wind direction was measured.")
    return {"headline": f"{r.get('format') or 'Logger files'}: {r['mean_ws']:.2f} m/s at {r['top_height_m']:g} m over "
                        f"{climate.length_words(r['period'])}, {r['recovery_pct']:.1f} % valid.",
            "tiles": tiles, "tables": tables, "findings": r.get("findings") or [], "cautions": cautions,
            "notes": ["The two means differ when some calendar months were measured more often than others; the mean of "
                      "monthly means is the one to set against another report's annual mean."],
            "files": files, "images": [{"file": rel(f), "alt": Path(f).stem.replace("_", " ")} for f in (r.get("figures") or [])[:8]],
            "data": {k: r.get(k) for k in ("format", "period", "records", "recovery_pct", "top_height_m", "mean_ws", "momm_ws",
                                           "calendar_months", "months_usable", "shear_alpha", "ti15", "density", "weibull_A",
                                           "weibull_k", "lat", "lon", "elevation_m", "heights", "height_choice")} | ({"exclusions": x} if x else {}),
            "climate_file": rel(r["climate"])}


register(Tool(
    "mast", "Mast analysis", "Measure",
    "Check a mast's logger files and describe the wind that was measured. No project needed.",
    [Param("data", "Logger files: a folder, or one file", "folder", required=True, or_file=True,
           help="One mast per folder, zipped or not: Campbell TOA5, NRG text exports or SymphoniePRO, Nomad2, WindPRO or "
                "ESMAP files, or a plain table (CSV or Excel) with a time and names such as ws_80m or Speed 80 m [m/s]."),
     Param("name", "Name on the report", "text"),
     Param("lat", "Latitude of the mast", "number", low=-90, high=90, advanced=True, help="Only if the files do not carry it."),
     Param("lon", "Longitude of the mast", "number", low=-180, high=180, advanced=True),
     Param("work_height_m", "Height to work from", "number", unit="m", low=1, high=300, advanced=True,
           help="Leave empty for the highest. The result says when another height has the better record."),
     Param("other_heights", "Leave out records that do not fit the other heights", "bool", default=True, advanced=True,
           help="Ice or wear can leave a cup turning at a small part of the wind for weeks. Such records are named either way."),
     Param("elevation_m", "Ground elevation", "number", unit="m", low=-430, high=6000, advanced=True),
     Param("exclusions", "Exclusions and corrections you decided", "file", advanced=True,
           help="A CSV with one decision a line: from, to, sensor, action (leave out, use other cup, scale, vane offset), factor, offset, "
                "direction_from, direction_to, reason, who, date. It is applied after the automatic checks and never changes the logger files.")],
    run, gives="Mean wind speed (both means), valid data, shear, turbulence, the faults found, a report and a spreadsheet.",
    label="Calculation-verified", example=_example))
