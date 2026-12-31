"""Gaps in a mast's record as a tool: how well each way of rebuilding does on this mast, and a rebuilt series beside the measured one."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from .. import checked
from .. import gaps as gp
from .. import models as _models
from .. import odd_cup
from .. import tables as tablefile
from ..definitions import setting
from . import Param, Tool, ToolError, common, register

CHOICES = {"tested": "The one the test proposes", **{k: gp.SAYS[k][0].upper() + gp.SAYS[k][1:] for k in gp.ORDER}}
LEAST_BLOCKS = 6                    # hidden blocks before a method is proposed
HOURS = 0.75                        # a way is named for single hours when its ten-minute error is this share or less of that of the way used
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
        raw = checked.read(path)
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


def _why(g: dict, rebuilt: int, longest: int, days: float, edges: bool, none: str) -> str:
    """Why a gap was not rebuilt, or not whole."""
    where = {gp.START: "before the first good record", gp.END: "after the last good record", gp.INSIDE: ""}[g["edge"]]
    why = ("whole mast silent" if not g["others_turned"] else none or "; ".join(x for x in ("rebuilt only when asked for" if g["edge"] and not edges else "", f"longer than {days:g} days" if g["records"] > longest else "") if x)
           or ("partly: " if rebuilt else "") + "no other good cup, or too few records like it")
    return f"{where}: {why}" if where else why


def run(a: dict, out: Path, log) -> dict:
    m = read(a["timeseries"])
    cups = sorted(m.heights, key=lambda c: -m.heights[c])
    if a.get("height"):
        want = [c for c in cups if abs(m.heights[c] - a["height"]) < 0.51]
        if not want:
            raise ToolError(f"No wind speed at {a['height']:g} m. The file has " + ", ".join(f"{m.heights[c]:g} m" for c in cups) + ".")
    else:
        want = cups
    longest, edges = int(round(a["longest_days"] * 144)), bool(a["edges"])
    tables, notes, cautions, data, frame = [], [], [], {}, {}
    tests, listed, silent, offer = [], [], [], []

    def listing(c: str, done, why_none: str = "") -> list:
        """Every gap of a cup into the table, with the reason where it was not rebuilt whole. Returns them."""
        holes = gp.gaps(m.speeds[c], m.good.drop(columns=c))
        for g in holes:
            n = int(done.loc[g["from"]:g["to"], "rebuilt"].sum()) if done is not None else 0
            listed.append([f"{m.heights[c]:g} m", f"{g['from']:%Y-%m-%d %H:%M}", f"{g['to']:%Y-%m-%d %H:%M}", f"{g['records']:,}", f"{n:,}", "" if n == g["records"] else _why(g, n, longest, a["longest_days"], edges, why_none), g["records"]])
            if g["edge"] and g["others_turned"] >= gp.LENGTHS["1 day"] and not n and not why_none:
                offer.append((c, g))
        return holes
    for c in want:
        h = f"{m.heights[c]:g} m"
        y = m.speeds[c]
        if odd := int(m.doubt[c].sum()):
            beside = m.good.drop(columns=c)[m.doubt[c]].median(axis=1)
            runs = odd_cup.spells(m.doubt[c])
            cautions.append(f"{h}: {odd:,} records do not fit the other cups: {y[m.doubt[c]].median():.1f} m/s where they read {beside.median():.1f}, between {runs[0][0]:%Y-%m-%d %H:%M} and {runs[-1][1]:%Y-%m-%d %H:%M}. "
                            "They count as measured, as in the file, and nothing was learned from them. Look at this cup before you use its mean.")
        if m.good[c].notna().sum() < gp.LEAST:
            cautions.append(f"{h}: {int(m.good[c].notna().sum()):,} good records measured. Too few to learn from: left as it is.")
            listing(c, None, "too few records to learn from")
            continue
        log(f"{h}: hiding stretches of its record and rebuilding them")
        like = gp.silences(m, c, gp.wanted(m, c, longest, edges))
        got = gp.judge(gp.try_out(m, c, per_length=a["blocks"], like=like, methods=(*gp.ORDER, *({a["method"]} & set(gp.LEARNERS)))))
        most = max((x["blocks"] for x in got["methods"].values()), default=0)
        method = got["propose"] if a["method"] == "tested" else a["method"]
        if most < LEAST_BLOCKS:
            cautions.append(f"{h}: the record is too short, or too full of gaps, for a fair test. Nothing was rebuilt.")
            listing(c, None, "no fair test was possible")
            continue
        off = got["methods"][method]["mean_abs_error_pct"]
        if off > FAR_OFF and a["method"] == "tested":
            cautions.append(f"{h}: rebuilt from the others, its hidden stretches come out {off:.0f} % off on average. The cups of this mast do not agree with it, so look for a fault in the record before anything is rebuilt. "
                            "Nothing was rebuilt at this height. To do it all the same, choose the way yourself.")
            tests += [[h, gp.SAYS[k], f"{x['mean_abs_error_pct']:.1f} %", f"{x['bias_pct']:+.1f} %", f"{x['worst_pct']:.1f} %", f"{x['rmse_ms']:.2f}", "not used"] for k, x in got["methods"].items()]
            listing(c, None, "the cups do not agree")
            continue
        done = gp.fill(m, c, method, longest, edges=edges)
        holes = listing(c, done)
        frame[c], frame[f"{c}_with_rebuilt"], frame[f"{c}_is_rebuilt"] = y, done["with_rebuilt"], done["rebuilt"].astype(int) + done["at_edge"].astype(int)
        n = int(done["rebuilt"].sum())
        q = got["methods"][method]
        tests += [[h, gp.SAYS[k], f"{x['mean_abs_error_pct']:.1f} %", f"{x['bias_pct']:+.1f} %", f"{x['worst_pct']:.1f} %", f"{x['rmse_ms']:.2f}", "used" if k == method else ""] for k, x in got["methods"].items()]
        if len(like) > 1 or like[0][0]:
            silent.append(f"{h}: " + ", ".join((" and ".join(f"{m.heights[x]:g} m" for x in s) + " silent" if s else "every other cup turning") + f" in {100 * w:.0f} %" for s, w in like))
        closer = min(got["methods"], key=lambda k: got["methods"][k]["rmse_ms"])
        if n and got["methods"][closer]["rmse_ms"] < HOURS * q["rmse_ms"] and got["methods"][closer]["mean_abs_error_pct"] < q["mean_abs_error_pct"] + gp.WORTH:
            notes.append(f"{h}: for single hours and strong winds {gp.SAYS[closer]} comes closer on this mast, {got['methods'][closer]['rmse_ms']:.2f} m/s off against {q['rmse_ms']:.2f}. The choice is made by the mean of a stretch. To use the other, choose it under “Way of rebuilding”.")
        mean0, mean1 = float(y.mean()), float(done["with_rebuilt"].mean())
        data[c] = {"height_m": m.heights[c], "method": method, "tested": got, "gaps": len(holes), "missing": int(y.isna().sum()), "rebuilt": n, "rebuilt_at_edge": int(done["at_edge"].sum()), "missing_at_edge": sum(g["records"] for g in holes if g["edge"]), "left_out_of_learning": odd, "silent_in_the_test": [[list(s), w] for s, w in like], "recovery_pct": gp.recovery(y),
                   "mean_measured_ms": mean0, "mean_with_rebuilt_ms": mean1, "error_pct": q["mean_abs_error_pct"]}
    for c, g in offer:
        days = g["records"] / 144.0
        cautions.append(f"{m.heights[c]:g} m: no good record {'from the first day of the mast' if g['edge'] == gp.START else 'to the last day of the mast'}, {g['from']:%Y-%m-%d} to {g['to']:%Y-%m-%d} ({days:.0f} days), while other cups turned. It is not rebuilt. "
                        f"To have it rebuilt, tick “Also before a cup began and after it ended”" + (f" and set the longest gap to {int(np.ceil(days))} days or more" if g["records"] > longest else "") + ". Those records then carry a mark of their own.")
    if not frame:
        raise ToolError("No height could be tested: " + " ".join(cautions))
    rows = [[f"{d['height_m']:g} m", f"{d['recovery_pct']:.1f} %", f"{d['missing']:,}", f"{d['rebuilt']:,}" + (f" ({d['rebuilt_at_edge']:,} at an end)" if d["rebuilt_at_edge"] else ""), f"{d['mean_measured_ms']:.2f}", f"{d['mean_with_rebuilt_ms']:.2f}", f"{d['error_pct']:.1f} %", gp.SAYS[d["method"]]] for d in data.values()]
    tables.append({"title": "Each height", "head": ["Height", "Recovery, measured", "Records missing", "Rebuilt", "Mean measured, m/s", "Mean with rebuilt, m/s", "Usual error of a rebuilt stretch", "Rebuilt by"], "rows": rows,
                   "note": "Recovery counts measured records only. Rebuilding never raises it. The error is that of the mean over a stretch, from stretches of 6 hours to 3 months that were hidden and rebuilt on this mast."})
    tables.append({"title": "How each way did on hidden stretches of this mast", "head": ["Height", "Way", "Error of the mean", "Leaning", "Worst stretch", "Ten-minute error, m/s", ""], "rows": tests,
                   "note": f"The simplest way is used unless a finer one is better by {gp.WORTH:g} percentage points." + (" In the hidden stretches the same cups were silent as in the real gaps. " + ". ".join(silent) + "." if silent else "")})
    listed.sort(key=lambda r: -r[-1])
    tables.append({"title": "The gaps, longest first", "head": ["Height", "From", "To", "Records", "Rebuilt", "Why not all"], "rows": [r[:-1] for r in listed[:60]],
                   "note": "Every gap of each height, also before a cup's first good record and after its last." + ("" if len(listed) <= 60 else f" {len(listed) - 60} shorter ones are in gaps.csv.")})
    res = pd.DataFrame(frame).rename_axis("time")
    res.to_csv(out / "series_with_rebuilt.csv", date_format="%Y-%m-%d %H:%M", float_format="%.3f")
    common.write_csv(out / "gaps.csv", ["height", "from", "to", "records", "rebuilt", "why_not_all"], [[*(str(x).replace(",", "") if i in (3, 4) else x for i, x in enumerate(r[:-1]))] for r in listed])
    at_ends, left = sum(d["rebuilt_at_edge"] for d in data.values()), sum(d["missing_at_edge"] for d in data.values())
    total, made = sum(d["missing"] for d in data.values()), sum(d["rebuilt"] for d in data.values())
    top = next(iter(data.values()))
    learned = [f"{d['height_m']:g} m" for d in data.values() if d["method"] == "similar records"]
    cautions += [_models.untested(_models.get("ai", k)) for k in sorted({d["method"] for d in data.values()} & set(gp.LEARNERS))]
    if learned:
        notes.append("The learned way was the best on this mast at " + ", ".join(learned) + ". It ran on this computer with plain arithmetic.")
    big = [d for d in data.values() if abs(d["mean_with_rebuilt_ms"] / d["mean_measured_ms"] - 1) > 0.01]
    if big:
        cautions.append("Rebuilding moves the mean by more than 1 % at " + ", ".join(f"{d['height_m']:g} m ({100 * (d['mean_with_rebuilt_ms'] / d['mean_measured_ms'] - 1):+.1f} %)" for d in big)
                        + ". The gaps fell in a windier or calmer time than the rest. Say which mean you use.")
    return {
        "headline": f"{made:,} of {total:,} missing records rebuilt from the other cups, each one marked. The measured record is as it was."
                    + (f" {left - at_ends:,} of the others lie before a cup began or after it ended." if left > at_ends else "") if total else
                    "No record is missing at the heights shown, so nothing was rebuilt. The test below says how well it would work.",
        "tiles": [{"k": "Recovery", "v": f"{top['recovery_pct']:.1f} %", "s": f"at {top['height_m']:g} m, measured records only"}, {"k": "Usual error", "v": f"{top['error_pct']:.1f} %", "s": f"of a rebuilt stretch's mean at {top['height_m']:g} m"},
                  {"k": "Gaps", "v": str(len(listed)), "s": "in all heights shown"}],
        "tables": tables, "cautions": cautions,
        "notes": ["Rebuilt records are estimates, not measurements. In the file the measured column stays as it was, so another calculation that reads the file sees measured records only.",
                  "A gap in which the whole mast is silent stays a gap: only another mast or a long-term reference can speak of it."]
        + ([f"{at_ends:,} records were rebuilt before a cup began or after it ended. They carry the mark 2, the others 1. Nothing on the far side of such a gap shows that the cup would have read as it did later."] if at_ends else []) + notes,
        "files": [{"file": "series_with_rebuilt.csv", "what": "Measured, with the rebuilt records, and a mark on each rebuilt one (1; 2 before a cup began or after it ended)"}, {"file": "gaps.csv", "what": "Every gap"}],
        "data": {"heights": data, "longest_days": a["longest_days"], "edges": edges}, "models_used": ["measurement:gap_filling"] + (["measurement:third_height"] if any(d["left_out_of_learning"] for d in data.values()) else []) + [f"ai:{k}" for k in sorted({d["method"] for d in data.values()} & set(gp.LEARNERS))],
    }


_models.register(_models.Model(
    "gap_filling", "measurement", "Gaps rebuilt from the other cups of the mast",
    "One factor, a straight line, a factor by sector and part of the day, least squares on all cups, or the mean of the most similar records: each tested on hidden stretches of the same mast.",
    "Ten-minute wind speeds at two heights or more; wind direction if there is a vane.",
    "The other cups were right while the gap lasted, and the wind profile was one the mast has seen. Icing or a shaded sector breaks that. Records in which a cup reads a small part of its neighbours for an hour or more teach nothing.",
    "Up to a minute or two for each height.", "MIT (part of Bohemian Wind)", "bohemian_wind/gaps.py", label="Experimental",
    evidence_ref="docs/methods/gap-filling.md", evidence="Hidden stretches of the user's own mast, in every run, with the same cups silent as in the real gaps. Invented masts with known answers (tests/test_gap_filling.py).",
    default=False, bundled=True, version=lambda: "1"))

register(Tool(
    "gap_filling", "Gaps in the record", "Measure",
    "Rebuilds the gaps of a cup from the other cups of the mast, and says first how well that works on this very mast: it hides stretches of the record, rebuilds them five ways and shows the error of each. "
    "The measured record is never changed, every rebuilt record is marked, and data recovery counts measured records only.",
    [Param("timeseries", "Time series of the mast", "file", required=True, help="A CSV with a time column and wind speeds named ws_80m, ws_60m, ...: timeseries_by_height.csv from a mast data run folder."),
     Param("height", "Only this height", "number", unit="m", help="Leave empty for every height."),
     setting("longest_days"),
     Param("edges", "Also before a cup began and after it ended", "bool", default=False, help="While other cups of the mast turned. These records carry a mark of their own: nothing on the far side shows that the cup came back as it was."),
     setting("method", of="way_of_rebuilding", choices=tuple(CHOICES), words=CHOICES, models=("ai",), advanced=True),
     setting("blocks", advanced=True, help="More make the test steadier and slower.")],
    run, gives="The error of each way on this mast, the gaps, and a file with the measured and the rebuilt series side by side.", label="Experimental", example=_example))
