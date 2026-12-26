"""Gaps in a mast's record as a tool: how well each way of rebuilding does on this mast, and a rebuilt series beside the measured one."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .. import gaps as gp
from .. import models as _models
from .. import tables as tablefile
from . import Param, Tool, ToolError, common, register

CHOICES = {"tested": "The one the test proposes", **{k: gp.SAYS[k][0].upper() + gp.SAYS[k][1:] for k in gp.ORDER}}
LEAST_BLOCKS = 6                    # hidden blocks before a method is proposed
FAR_OFF = 5.0                       # % in the mean of a hidden stretch: beyond it the cups do not agree, and a fault is likelier than wind


def _example(folder: Path) -> dict:
    """An invented mast of eight months: three cups and a vane, with a dead cup for nine days and two shorter gaps."""
    from ..ai import diagnostics as dg  # noqa: PLC0415
    folder.mkdir(parents=True, exist_ok=True)
    df = dg.invented_mast(3, 240)[["ws_80m", "ws_60m", "ws_40m"]]
    rng = np.random.default_rng(3)
    df["wd_78m"] = np.round((90 + 40 * np.sin(np.arange(len(df)) / 900.0) + rng.normal(0, 6, len(df))) % 360.0, 1)
    df.loc[df.index[12000:13300], "ws_80m"] = np.nan
    df.loc[df.index[20000:20040], "ws_80m"] = np.nan
    df.loc[df.index[26000:26200], "ws_60m"] = np.nan
    df.iloc[30000:30072] = np.nan
    f = folder / "timeseries_invented.csv"
    df.rename_axis("Timestamp").to_csv(f)
    return {"timeseries": str(f)}


def read(path) -> gp.Mast:
    """The mast in a table with a time column, wind speeds named ws_80m and directions named wd_78m."""
    name = Path(path).name
    try:
        raw = pd.read_csv(tablefile.source(path), index_col=0, low_memory=False)
    except (OSError, ValueError) as e:
        raise ToolError(f"{name} could not be read as a time series: {e}") from e
    raw.index = pd.DatetimeIndex(tablefile.times(raw.index, name))
    raw = raw[raw.index.notna()].sort_index()
    raw = raw[~raw.index.duplicated()]
    heights = {c: float(m.group(1)) for c in raw.columns if (m := re.fullmatch(r"ws_(\d+(?:\.\d+)?)m", str(c)))}
    if len(heights) < 2:
        raise ToolError("The file needs wind speeds at two or more heights, named like ws_80m and ws_60m (the mast data check writes timeseries_by_height.csv in its run folder).")
    if len(raw) < 2:
        raise ToolError(f"{name} holds no records with a time.")
    step = pd.Series(raw.index).diff().median()
    if step != gp.STEP:
        raise ToolError(f"{name} holds a record every {step / pd.Timedelta('1min'):g} minutes. This tool needs ten-minute records.")
    vane = sorted((c for c in raw.columns if re.fullmatch(r"wd_\d+(?:\.\d+)?m", str(c))), key=lambda c: -raw[c].notna().sum())
    grid = pd.date_range(raw.index[0].ceil("10min"), raw.index[-1], freq=gp.STEP)
    if raw.index.isin(grid).mean() < 0.9:
        raise ToolError(f"{name}: most time stamps do not sit on full ten minutes, so gaps cannot be told from shifted records. The mast data check puts them on one clock.")
    q = raw.reindex(grid)
    df = q[list(heights)].apply(pd.to_numeric, errors="coerce")
    return gp.Mast(df, heights, pd.to_numeric(q[vane[0]], errors="coerce") if vane else None)


def run(a: dict, out: Path, log) -> dict:
    m = read(a["timeseries"])
    cups = sorted(m.heights, key=lambda c: -m.heights[c])
    if a.get("height"):
        want = [c for c in cups if abs(m.heights[c] - a["height"]) < 0.51]
        if not want:
            raise ToolError(f"No wind speed at {a['height']:g} m. The file has " + ", ".join(f"{m.heights[c]:g} m" for c in cups) + ".")
    else:
        want = cups
    longest = int(round(a["longest_days"] * 144))
    tables, notes, cautions, data, frame = [], [], [], {}, {}
    tests, listed = [], []
    for c in want:
        h = f"{m.heights[c]:g} m"
        y = m.speeds[c]
        if y.notna().sum() < gp.LEAST:
            cautions.append(f"{h}: {int(y.notna().sum()):,} records measured. Too few to learn from: left as it is.")
            continue
        log(f"{h}: hiding stretches of its record and rebuilding them")
        got = gp.judge(gp.try_out(m, c, per_length=a["blocks"]))
        most = max((x["blocks"] for x in got["methods"].values()), default=0)
        method = got["propose"] if a["method"] == "tested" else a["method"]
        if most < LEAST_BLOCKS:
            cautions.append(f"{h}: the record is too short, or too full of gaps, for a fair test. Nothing was rebuilt.")
            continue
        off = got["methods"][method]["mean_abs_error_pct"]
        if off > FAR_OFF and a["method"] == "tested":
            cautions.append(f"{h}: rebuilt from the others, its hidden stretches come out {off:.0f} % off on average. The cups of this mast do not agree with it, so look for a fault in the record before anything is rebuilt. "
                            "Nothing was rebuilt at this height. To do it all the same, choose the way yourself.")
            tests += [[h, gp.SAYS[k], f"{x['mean_abs_error_pct']:.1f} %", f"{x['bias_pct']:+.1f} %", f"{x['worst_pct']:.1f} %", f"{x['rmse_ms']:.2f}", "not used"] for k, x in got["methods"].items()]
            continue
        holes = gp.gaps(y, m.speeds.drop(columns=c))
        done = gp.fill(m, c, method, longest)
        frame[c], frame[f"{c}_with_rebuilt"], frame[f"{c}_is_rebuilt"] = y, done["with_rebuilt"], done["rebuilt"].astype(int)
        n = int(done["rebuilt"].sum())
        q = got["methods"][method]
        tests += [[h, gp.SAYS[k], f"{x['mean_abs_error_pct']:.1f} %", f"{x['bias_pct']:+.1f} %", f"{x['worst_pct']:.1f} %", f"{x['rmse_ms']:.2f}", "used" if k == method else ""] for k, x in got["methods"].items()]
        for g in holes:
            part = done.loc[g["from"]:g["to"], "rebuilt"]
            why = "" if part.all() else "whole mast silent" if not g["others_turned"] else f"longer than {a['longest_days']:g} days" if g["records"] > longest else "partly: no other cup, or too few like it"
            listed.append([h, f"{g['from']:%Y-%m-%d %H:%M}", f"{g['to']:%Y-%m-%d %H:%M}", f"{g['records']:,}", f"{int(part.sum()):,}", why, g["records"]])
        mean0, mean1 = float(y.mean()), float(done["with_rebuilt"].mean())
        data[c] = {"height_m": m.heights[c], "method": method, "tested": got, "gaps": len(holes), "missing": int(y.isna().sum()), "rebuilt": n, "recovery_pct": gp.recovery(y),
                   "mean_measured_ms": mean0, "mean_with_rebuilt_ms": mean1, "error_pct": q["mean_abs_error_pct"]}
    if not frame:
        raise ToolError("No height could be tested: " + " ".join(cautions))
    rows = [[f"{d['height_m']:g} m", f"{d['recovery_pct']:.1f} %", f"{d['missing']:,}", f"{d['rebuilt']:,}", f"{d['mean_measured_ms']:.2f}", f"{d['mean_with_rebuilt_ms']:.2f}", f"{d['error_pct']:.1f} %", gp.SAYS[d["method"]]] for d in data.values()]
    tables.append({"title": "Each height", "head": ["Height", "Recovery, measured", "Records missing", "Rebuilt", "Mean measured, m/s", "Mean with rebuilt, m/s", "Usual error of a rebuilt stretch", "Rebuilt by"], "rows": rows,
                   "note": "Recovery counts measured records only. Rebuilding never raises it. The error is that of the mean over a stretch, from stretches of 6 hours to 3 months that were hidden and rebuilt on this mast."})
    tables.append({"title": "How each way did on hidden stretches of this mast", "head": ["Height", "Way", "Error of the mean", "Leaning", "Worst stretch", "Ten-minute error, m/s", ""], "rows": tests,
                   "note": f"The simplest way is used unless a finer one is better by {gp.WORTH:g} percentage points."})
    listed.sort(key=lambda r: -r[-1])
    tables.append({"title": "The gaps, longest first", "head": ["Height", "From", "To", "Records", "Rebuilt", "Why not all"], "rows": [r[:-1] for r in listed[:60]],
                   "note": "" if len(listed) <= 60 else f"{len(listed) - 60} shorter ones are in gaps.csv."})
    res = pd.DataFrame(frame).rename_axis("time")
    res.to_csv(out / "series_with_rebuilt.csv", date_format="%Y-%m-%d %H:%M", float_format="%.3f")
    common.write_csv(out / "gaps.csv", ["height", "from", "to", "records", "rebuilt", "why_not_all"], [[*(str(x).replace(",", "") if i in (3, 4) else x for i, x in enumerate(r[:-1]))] for r in listed])
    total, made = sum(d["missing"] for d in data.values()), sum(d["rebuilt"] for d in data.values())
    top = next(iter(data.values()))
    learned = [f"{d['height_m']:g} m" for d in data.values() if d["method"] == "similar records"]
    if learned:
        notes.append("The learned way was the best on this mast at " + ", ".join(learned) + ". It ran on this computer with plain arithmetic.")
    big = [d for d in data.values() if abs(d["mean_with_rebuilt_ms"] / d["mean_measured_ms"] - 1) > 0.01]
    if big:
        cautions.append("Rebuilding moves the mean by more than 1 % at " + ", ".join(f"{d['height_m']:g} m ({100 * (d['mean_with_rebuilt_ms'] / d['mean_measured_ms'] - 1):+.1f} %)" for d in big)
                        + ". The gaps fell in a windier or calmer time than the rest. Say which mean you use.")
    return {
        "headline": f"{made:,} of {total:,} missing records rebuilt from the other cups, each one marked. The measured record is as it was." if total else
                    "No record is missing at the heights shown, so nothing was rebuilt. The test below says how well it would work.",
        "tiles": [{"k": "Recovery", "v": f"{top['recovery_pct']:.1f} %", "s": f"at {top['height_m']:g} m, measured records only"}, {"k": "Usual error", "v": f"{top['error_pct']:.1f} %", "s": f"of a rebuilt stretch's mean at {top['height_m']:g} m"},
                  {"k": "Gaps", "v": str(len(listed)), "s": "in all heights shown"}],
        "tables": tables, "cautions": cautions,
        "notes": ["Rebuilt records are estimates, not measurements. In the file the measured column stays as it was, so another calculation that reads the file sees measured records only.",
                  "A gap in which the whole mast is silent stays a gap: only another mast or a long-term reference can speak of it."] + notes,
        "files": [{"file": "series_with_rebuilt.csv", "what": "Measured, with the rebuilt records, and a mark on each rebuilt one"}, {"file": "gaps.csv", "what": "Every gap"}],
        "data": {"heights": data, "longest_days": a["longest_days"]}, "models_used": ["measurement:gap_filling"],
    }


_models.register(_models.Model(
    "gap_filling", "measurement", "Gaps rebuilt from the other cups of the mast",
    "One factor, a straight line, a factor by sector and part of the day, least squares on all cups, or the mean of the most similar records: each tested on hidden stretches of the same mast.",
    "Ten-minute wind speeds at two heights or more; wind direction if there is a vane.",
    "The other cups were right while the gap lasted, and the wind profile was one the mast has seen. Icing or a shaded sector breaks that.",
    "Up to a minute or two for each height.", "MIT (part of Bohemian Wind)", "bohemian_wind/gaps.py", label="Experimental",
    evidence_ref="docs/methods/gap-filling.md", evidence="Hidden stretches of the user's own mast, in every run. Invented masts with known answers (tests/test_gap_filling.py).",
    default=False, bundled=True, version=lambda: "1"))

register(Tool(
    "gap_filling", "Gaps in the record", "Measure",
    "Rebuilds the gaps of a cup from the other cups of the mast, and says first how well that works on this very mast: it hides stretches of the record, rebuilds them five ways and shows the error of each. "
    "The measured record is never changed, every rebuilt record is marked, and data recovery counts measured records only.",
    [Param("timeseries", "Time series of the mast", "file", required=True, help="A CSV with a time column and wind speeds named ws_80m, ws_60m, ...: timeseries_by_height.csv from a mast data run folder."),
     Param("height", "Only this height", "number", unit="m", help="Leave empty for every height."),
     Param("longest_days", "Longest gap to rebuild", "number", default=31, unit="days", low=0.01, high=366),
     Param("method", "Way of rebuilding", "choice", default="tested", choices=tuple(CHOICES), words=CHOICES, advanced=True),
     Param("blocks", "Hidden stretches of each length", "integer", default=6, low=2, high=30, advanced=True, help="More make the test steadier and slower.")],
    run, gives="The error of each way on this mast, the gaps, and a file with the measured and the rebuilt series side by side.", label="Experimental", example=_example))
