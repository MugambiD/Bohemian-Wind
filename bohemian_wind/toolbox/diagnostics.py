"""Instrument diagnostics as a tool: a learned check beside the rules, with its own scoreboard."""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from ..ai import diagnostics as dg
from . import Param, Tool, ToolError, common, register
from .. import tables as tablefile


LEAST_RECORDS = 1000                # a week of ten-minute records


def _example(folder: Path) -> dict:
    """An invented mast with five planted faults, written as a time series file."""
    folder.mkdir(parents=True, exist_ok=True)
    df, _ = dg.plant(dg.invented_mast(7), 7)
    f = folder / "timeseries_invented.csv"
    df.rename_axis("Timestamp").to_csv(f)
    return {"timeseries": str(f), "scoreboard": True}


def run(a: dict, out: Path, log) -> dict:
    try:
        raw = pd.read_csv(tablefile.source(a["timeseries"]), index_col=0)
    except (OSError, ValueError) as e:
        raise ToolError(f"{Path(a['timeseries']).name} could not be read as a time series: {e}") from e
    raw.index = pd.DatetimeIndex(tablefile.times(raw.index, Path(a["timeseries"]).name))
    raw = raw[raw.index.notna()].sort_index()                         # a row without a time belongs to no stretch
    raw = raw[~raw.index.duplicated()]
    heights = {c: float(m.group(1)) for c in raw.columns if (m := re.fullmatch(r"ws_(\d+(?:\.\d+)?)m", str(c)))}
    if len(heights) < 2:
        raise ToolError("The file needs wind speed columns at two or more heights, named like ws_80m and ws_60m (the mast data check writes "
                        "timeseries_by_height.csv in its run folder).")
    df = raw[list(heights)].apply(pd.to_numeric, errors="coerce")
    both = int((df.notna().sum(axis=1) >= 2).sum())
    if both < LEAST_RECORDS:
        raise ToolError(f"{Path(a['timeseries']).name} holds {both:,} records with two wind speeds or more; {LEAST_RECORDS} are needed. With fewer, no suggestion would not mean that the cups are well.")
    flags = {"Learned (each cup against the others)": dg.learned(df), "Simple rules": dg.simple_rules(df), "Physical (ratio between heights)": dg.physical(df, heights)}
    rows = []
    for name, f in flags.items():
        for s in dg.stretches(f):
            rows.append([name, s["sensor"], s["from"], s["to"], s["records"]])
    rows.sort(key=lambda r: (r[2], r[1]))
    common.write_csv(out / "suggestions.csv", ["method", "sensor", "from", "to", "records"], rows)
    only = [r for r in rows if r[0].startswith("Learned") and not any(o[1] == r[1] and o[0] != r[0] and o[2] <= r[3] and o[3] >= r[2] for o in rows)]
    tables = [{"title": "Stretches suggested for a look", "head": ["Method", "Sensor", "From", "To", "Records"], "rows": rows[:200],
               "note": "Nothing was removed from the data. A suggestion is a reason to look at the record, the site log and the neighbouring sensors."}]
    notes = ["The learned check is Experimental. It suggests and never replaces: the records and the rule-based checks stand as they are.",
             "It runs on this computer with plain arithmetic: no outside service, no data leaves the machine."]
    data = {"suggestions": len(rows), "learned_only": len(only), "sensors": list(heights)}
    if a.get("scoreboard"):
        ex = dg.experiment()
        data["experiment"] = ex
        tables.append({"title": f"Scoreboard: planted faults found on {ex['masts']} invented masts it had not seen",
                       "head": ["Fault", "Learned", "Simple rules", "Physical", "Learned against the better baseline"],
                       "rows": [[k, f"{ex['found']['learned'][k]} of {ex['masts']}", f"{ex['found']['simple rules'][k]} of {ex['masts']}",
                                 f"{ex['found']['physical'][k]} of {ex['masts']}", ex["verdict"][k]] for k in ex["faults"]]
                       + [["False alerts, % of records"] + [f"{ex['false_alert_pct'][m]:.2f}" for m in ("learned", "simple rules", "physical")] + [""]],
                       "note": ex["note"] + " Where the learned check does worse than a baseline, that is shown, not hidden."})
    return {
        "headline": f"{len(rows)} stretch{'es' if len(rows) != 1 else ''} suggested across {len(heights)} anemometers; "
                    f"{len(only)} of them by the learned check alone. Nothing was removed.",
        "tiles": [{"k": name.split(" (")[0], "v": str(sum(1 for r in rows if r[0] == name)), "s": "stretches suggested"} for name in flags],
        "tables": tables, "cautions": [], "notes": notes,
        "files": [{"file": "suggestions.csv", "what": "Every suggested stretch, by method"}], "data": data, "models_used": ["ai:cup_consistency"],
    }


register(Tool(
    "instrument_diagnostics", "Instrument diagnostics (learned check)", "Measure",
    "Each anemometer set against what the others say it should read: finds a cup that drags or ices while its numbers still look plausible. Optional and offline; it suggests, it never changes the data.",
    [Param("timeseries", "Time series of the mast", "file", required=True, help="A CSV with a time column and wind speeds named ws_80m, ws_60m, ...: timeseries_by_height.csv from a mast data run folder."),
     Param("scoreboard", "Show how the check scores on planted faults", "bool", default=False, advanced=True)],
    run, gives="The stretches each method suggests, side by side, and a file of them.", label="Experimental", example=_example))
