"""The checked records of a mast in one shape, whatever logger they came from.

The mast data check leaves them as timeseries_by_height.csv in its run folder, and every tool that works on records reads that
file: a time column; ws_80m and sd_80m for each height, the cups of one height together; wd_78m for each vane; the other sensors by
channel, what they measure and height (TA2_T_77_m, Ch15_T_77_m); and a column valid_... of 1 and 0 for each sensor.

Until 0.8.0-dev the reader of NRG's logger files left only timeseries_with_flags.csv, with the logger's own channel names, and the
long-term methods, the gaps, the cross-check between masts and the sensor tools refused such a project. It writes both files now.
A run folder that holds only the older one is read in the same shape here, so nobody has to check a mast again.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from . import tables

NAME = "timeseries_by_height.csv"
FLAGS = "timeseries_with_flags.csv"                   # NRG's channel names, every statistic, and "valid | <sensor>"
OTHERS = ("temperature", "humidity", "pressure")
_LABEL = re.compile(r"(WS|WD|T|RH|P) ([\d.]+) m(?: [NESW]+)?(?: .*)? \(Ch(\d+)\)")


def column(label: str) -> str:
    """A sensor's name as it stands in a column: "Ch15_T_77_m" for "T 77 m N (Ch15)", "TA2_T_77_m" for "TA2 T 77 m"."""
    m = _LABEL.fullmatch(label)
    return f"Ch{m.group(3)}_{m.group(1)}_{m.group(2)}_m" if m else label.replace(" ", "_")


def table(data: pd.DataFrame, heights: dict, sensors: list, valid: dict, used: list | None = None) -> pd.DataFrame:
    """The records in that shape. heights: {height: {"ws", "sd"}} of the analysis; valid: {sensor label: true where the checks passed};
    used: the sensors whose temperature, humidity and pressure are written, when some are left out of the analysis."""
    ts = pd.DataFrame(index=data.index)
    for h in sorted(heights, reverse=True):
        ts[f"ws_{h:g}m"] = heights[h]["ws"].round(3)
        if heights[h].get("sd") is not None:
            ts[f"sd_{h:g}m"] = heights[h]["sd"].round(3)
    for s in sensors:
        if s.kind == "wind_direction" and s.height is not None:
            ts[f"wd_{s.height:g}m"] = data[s.avg_col].where(valid[s.label]).round(1)
    for s in sensors if used is None else used:
        if s.kind in OTHERS:
            ts[column(s.label)] = data[s.avg_col].where(valid[s.label]).round(2)
    for s in sensors:
        ts[f"valid_{column(s.label)}"] = valid[s.label].astype(int)
    ts.index.name = "Timestamp"
    return ts


def write(path, ts: pd.DataFrame) -> Path:
    path = Path(path)
    with open(path, "wb") as fh:
        fh.write(ts.to_csv(lineterminator="\n").encode("utf-8"))
    return path


def find(run_dir) -> Path | None:
    """The checked records in the folder of a mast data run; None when it left none (monthly summary tables have no records)."""
    return next((f for n in (NAME, FLAGS) if (f := Path(run_dir) / n).is_file()), None)


def newest(folder) -> Path | None:
    """The checked records written last, anywhere under a folder."""
    runs = {f.parent for n in (NAME, FLAGS) for f in Path(folder).rglob(n)}
    return max((find(d) for d in runs), key=lambda f: f.stat().st_mtime, default=None)


def of_kind(names, what: str) -> list:
    """The columns of one kind of sensor by the loggers' usual names: "T" for the air temperature, "P" for the pressure, "RH"."""
    own = {"T": "TA", "P": "PA", "RH": "RH"}[what]
    return [c for c in names if not str(c).startswith("valid") and (re.match(rf"{own}\d*_", str(c)) or re.fullmatch(rf"\w+_{what}_[\d.]+_m", str(c)))]


def read(path) -> pd.DataFrame:
    """A table of records as it stands in its file, the first column as the index; the older file of an NRG mast in the shape above."""
    df = pd.read_csv(tables.source(Path(path)), index_col=0, low_memory=False)
    return _in_shape(df) if any(re.fullmatch(r"WS_[\d.]+m_combined", str(c)) for c in df.columns) else df


def _in_shape(df: pd.DataFrame) -> pd.DataFrame:
    num = lambda c: pd.to_numeric(df[c], errors="coerce")      # noqa: E731
    heights = sorted((float(m.group(1)) for c in df.columns if (m := re.fullmatch(r"WS_([\d.]+)m_combined", str(c)))), reverse=True)
    out = pd.DataFrame(index=df.index)
    for h in heights:
        out[f"ws_{h:g}m"] = num(f"WS_{h:g}m_combined").round(3)
        out[f"sd_{h:g}m"] = num(f"SD_{h:g}m_combined").round(3) if f"SD_{h:g}m_combined" in df else float("nan")
    labels = [str(c)[len("valid | "):] for c in df.columns if str(c).startswith("valid | ")]
    known = {lab: m for lab in labels if (m := _LABEL.fullmatch(lab)) and f"{lab}|Avg" in df}
    good = {lab: num(f"valid | {lab}") == 1 for lab in labels}
    for lab, m in known.items():
        if m.group(1) == "WD":
            out[f"wd_{float(m.group(2)):g}m"] = num(f"{lab}|Avg").where(good[lab]).round(1)
    if not any(c.startswith("wd_") for c in out):                          # no vane by its name: the direction the analysis used at each height
        for h in heights:
            if f"WD_{h:g}m_combined" in df:
                out[f"wd_{h:g}m"] = num(f"WD_{h:g}m_combined").round(1)
    for lab, m in known.items():
        if m.group(1) in ("T", "RH", "P"):
            out[column(lab)] = num(f"{lab}|Avg").where(good[lab]).round(2)
    for lab in labels:
        out[f"valid_{column(lab)}"] = good[lab].astype(int)
    return out
