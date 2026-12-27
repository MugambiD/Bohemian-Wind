"""Instrument watch: what the checks would have said about a mast on the day, one alert at a time."""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

from .. import models as _models
from .. import odd_cup, paths
from ..ai import comparison as cmp
from ..ai import diagnostics as dg
from ..ai import pair_checks as pc
from . import Param, Tool, ToolError, common, register
from .sensor_health import open_for

CHECKS = {"rules": "Rules: at zero, or the very same value, for an hour or more; a value out of range", "silent": "Silence: no record for a day or more, while other sensors of the mast wrote",
          "odd": "Third height: two heights beyond any wind profile for an hour or more, and the others say which cup is wrong", "ratio": "Ratio between two heights: the same, where no third cup could say", "drop": "Drop: a cup at a quarter or less of its twin at the same height",
          "level": "Level: eight hours low against its twin, by more than the pair ever wandered", "vane turned": "Vanes: another angle between the two than before", "vane still": "A vane that stood still while the other turned"}
SEEN = {"rules": "at zero, stuck or out of range", "silent": "gave no record while others did", "odd": "does not fit the other heights, which agree among themselves", "ratio": "no wind profile gives this ratio between two heights, and no third cup says which is wrong", "drop": "read a quarter or less of its twin", "level": "read low against its twin",
        "vane turned": "the angle between the two vanes changed", "vane still": "stood still while the other vane turned"}


def _example(folder: Path) -> dict:
    """Invented logger files with a cup that comes and goes, one that drags, and a vane that turns on its clamp."""
    from .. import demo  # noqa: PLC0415
    end = pd.Timestamp(2026, 11, 1)
    df = demo.mast_frame(end - pd.DateOffset(months=5), end)
    n = len(df)
    rng = np.random.default_rng(5)
    a = int(0.45 * n)
    out = a + np.sort(rng.choice(288, 14, replace=False))
    for st in ("Avg", "Min", "Max", "Std"):
        x = df[f"V1_80m_{st}"].to_numpy().copy()
        x[out] = 0.0
        df[f"V1_80m_{st}"] = x
        y = df[f"V2_80m_{st}"].to_numpy().copy()
        b = int(0.62 * n)
        y[b:b + 432] = np.round(y[b:b + 432] * 0.90, 3)
        df[f"V2_80m_{st}"] = y
    d = df["D2_58m_Avg"].to_numpy().copy()
    c = int(0.8 * n)
    d[c:] = np.round((d[c:] + 35.0) % 360.0, 1)
    df["D2_58m_Avg"] = d
    demo.write_toa5(df, folder / "invented mast")
    return {"data": str(folder / "invented mast")}


def raw(m, s) -> pd.Series:
    """A sensor as the logger wrote it: the checks of a day do not wait for the cleaning."""
    c = s.cols.get("Avg")
    return pd.to_numeric(m.ds.data[c], errors="coerce") if c in m.ds.data else pd.Series(np.nan, index=m.ds.data.index)


def on_the_clock(q: pd.DataFrame) -> pd.DataFrame:
    q = q[~q.index.duplicated()].sort_index()
    step = pd.Series(q.index).diff().median()
    if step != cmp.STEP:
        raise ToolError(f"The logger wrote a record every {step / pd.Timedelta('1min'):g} minutes. These checks need ten-minute records.")
    return q.reindex(pd.date_range(q.index[0].ceil("10min"), q.index[-1], freq=cmp.STEP))


def run(a: dict, out: Path, log) -> dict:
    paths.tidy(a["data"])
    m = open_for(a, out, log)
    cups = [s for s in m.sensors if s.kind == "wind_speed" and s.height]
    wanes = [s for s in m.sensors if s.kind == "wind_direction"]
    if len(cups) < 2 or m.lidar:
        raise ToolError("This needs a mast with two cup anemometers or more." if not m.lidar else "These checks are for the cups and vanes of a mast, not for a LiDAR.")
    q = on_the_clock(pd.DataFrame({s.label: raw(m, s) for s in [*cups, *wanes]}))
    df, dirs = q[[s.label for s in cups]], q[[s.label for s in wanes]]
    if df.notna().sum(axis=1).ge(2).sum() < 1000:
        raise ToolError("Fewer than 1,000 records hold two cups at once: a week is the least. With fewer, no alert would not mean that the cups are well.")
    heights = {s.label: float(s.height) for s in cups}
    log(f"{len(cups)} cups, {len(wanes)} vane{'' if len(wanes) == 1 else 's'}, {len(q):,} records: looking at each week with what was known before it")
    pairs = pc.twins(heights)
    odd, ratio = odd_cup.on_the_day(df, heights, lambda x, y: dg.physical(df[[x, y]], heights, cmp.SHEAR[cmp.JUDGED])[x].to_numpy())
    flags = {"rules": dg.simple_rules(df), "odd": odd, "ratio": ratio, "drop": pc.drops(df, heights), "level": pc.level(df, heights, pc.one_direction(dirs))}
    if len(wanes) >= 2:
        flags.update(pc.vanes(dirs, df[max(heights, key=heights.get)]))
    months = float(df.notna().sum(axis=1).ge(2).sum() / cmp.MONTH_RECORDS)
    alerts = []
    for what, f in flags.items():
        for c in f.columns:
            for x in cmp.alerts(f[c]):
                alerts.append({"check": what, "sensor": c, "raised": x["raised"][0], "from": x["from"], "to": x["to"], "records": x["records"]})
    alerts += [{"check": "silent", **x} for x in odd_cup.silences(q)]
    alerts.sort(key=lambda x: (x["raised"], x["sensor"], x["check"]))
    # one line for a sensor and a time, with every check that spoke
    lines = []
    for x in alerts:
        near = next((y for y in reversed(lines) if y["sensor"] == x["sensor"] and x["from"] - y["to"] < pd.Timedelta("1D")), None)
        if near:
            near["to"], near["records"] = max(near["to"], x["to"]), max(near["records"], x["records"])
            near["checks"] += [x["check"]] if x["check"] not in near["checks"] else []
        else:
            lines.append({**x, "checks": [x["check"]]})
    common.write_csv(out / "alerts.csv", ["raised", "sensor", "check", "from", "to", "records"],
                     [[f"{x['raised']:%Y-%m-%d %H:%M}", x["sensor"], x["check"], f"{x['from']:%Y-%m-%d %H:%M}", f"{x['to']:%Y-%m-%d %H:%M}", x["records"]] for x in alerts])
    together = pc.lost_together(q)
    lengthy = sorted(lines, key=lambda x: -x["records"])[:200]
    keep = {id(x) for x in lengthy}
    tables = [{"title": "Alerts, in the order they would have come", "head": ["Raised", "Sensor", "What was seen", "Until", "Records"],
               "rows": [[f"{x['raised']:%Y-%m-%d %H:%M}", x["sensor"], "; ".join(SEEN[k] for k in x["checks"]), f"{x['to']:%Y-%m-%d %H:%M}", f"{x['records']:,}"] for x in lines if id(x) in keep],
               "note": ("" if len(lines) <= 200 else f"The 200 longest of {len(lines):,}. Every one is in alerts.csv. ") + "Alerts on one sensor less than a day apart are one line. Nothing was removed from the data."},
              {"title": "What each check said", "head": ["Check", "Alerts", "In a month", "Runs here"],
               "rows": [[CHECKS[k], str(sum(x["check"] == k for x in alerts)) if k in flags or k == "silent" else "", f"{sum(x['check'] == k for x in alerts) / months:.2f}" if k in flags or k == "silent" else "",
                         "yes" if k in ("rules", "silent", "ratio") or (k == "odd" and len(set(heights.values())) >= 3) or (k in ("drop", "level") and pairs) or (k.startswith("vane") and len(wanes) >= 2) else "no: it needs " + ("two vanes" if k.startswith("vane") else "cups at three heights" if k == "odd" else "two cups at one height")] for k in CHECKS]}]
    if together:
        together.sort(key=lambda x: -x["records"])
        tables.append({"title": "Sensors lost together", "head": ["From", "To", "Records", "Sensors"], "rows": [[f"{x['from']:%Y-%m-%d %H:%M}", f"{x['to']:%Y-%m-%d %H:%M}", f"{x['records']:,}", ", ".join(x["sensors"])] for x in together[:40]],
                       "note": "Sensors that go silent at the same record point to a cable, a connector or the logger, rather than to the sensors."})
    cautions = [] if pairs else ["No two cups stand at one height, so the two newest checks could not run. A cup that drops out for ten minutes, or reads some per cent low, would pass."]
    worst = {}
    for x in lines:
        worst[x["sensor"]] = worst.get(x["sensor"], 0) + 1
    top = max(worst, key=worst.get) if worst else None
    where = "" if not worst else f", all on {top}" if len(worst) == 1 else f", most of them on {top}" if 2 * worst[top] > len(lines) else f", on {len(worst)} sensors"
    return {
        "headline": (f"{len(lines)} alert{'' if len(lines) == 1 else 's'} in {months:.1f} months of records{where}. Nothing was changed." if lines else
                     f"No alert in {months:.1f} months of records. That is not proof that every instrument was well."),
        "tiles": [{"k": "Alerts", "v": str(len(lines)), "s": "less than a day apart count as one"}, {"k": "In a month", "v": f"{len(lines) / months:.1f}", "s": "over all sensors"},
                  {"k": "Twin cups", "v": str(len(pairs)), "s": f"pair{'' if len(pairs) == 1 else 's'} at one height"}],
        "tables": tables, "cautions": cautions,
        "notes": ["Each check used only what was on record at its own time, so this is what would have been seen while the mast stood.",
                  "An alert is a reason to look at the record, the site log and the other instruments. Of twin cups the lower one is named; a twin that reads high looks the same. Of two heights that cannot both be right, the one is named that the others speak against, and both where no other cup turned.",
                  "Experimental. The settings were chosen on public masts whose faults no person has confirmed yet. Sensor health looks at the whole record at once, and sees smaller changes."] + m.notes,
        "files": [{"file": "alerts.csv", "what": "Every alert of every check"}],
        "data": {"alerts": len(lines), "months": months, "by_check": {k: sum(x["check"] == k for x in alerts) for k in ("silent", *flags)}, "twins": [list(p) for p in pairs], "lost_together": len(together)},
        "models_used": ["ai:pair_checks", "measurement:third_height"],
    }


_models.register(_models.Model(
    "third_height", "measurement", "Which of two heights is wrong, told by a third",
    "Two heights whose ratio no wind profile gives cannot both be right. The one that agreed with the other cups less than half as often over the day before is named, or the one they spoke against in the last hour.",
    "Ten-minute wind speeds at three heights or more.",
    "Most cups of the mast are right. Where most of them are wrong, a healthy one can be named. Two cups at one height that freeze together pass.",
    "Seconds.", "MIT (part of Bohemian Wind)", "bohemian_wind/odd_cup.py", label="Experimental",
    evidence_ref="docs/methods/instrument-watch.md", evidence="Planted faults on invented masts (tests/test_which_cup_is_wrong.py, tests/test_a_cup_against_the_other_heights.py). Its limits were chosen on public masts whose faults no engineer has confirmed yet. In the check of the mast data it moved a mean on 4 of 37 public masts.",
    default=False, bundled=True, version=lambda: "1"))

register(Tool(
    "instrument_watch", "Instrument watch", "Measure",
    "Goes through the logger files as they came in and says what a daily check of the mast would have reported, and when: a cup that is dead or silent, does not fit the other heights, drops out now and then or reads low against its twin, a vane that turned or stood still. It suggests, it never changes the data.",
    [Param("data", "Logger files: a folder, or one file", "folder", required=True, or_file=True, help="One mast per folder: the same files the mast analysis reads.")],
    run, gives="The alerts in the order they would have come, what each check said, sensors that went silent together, and a file of them.", label="Experimental", example=_example))
