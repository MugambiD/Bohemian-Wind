"""Candidate labels of instrument faults, from what a campaign itself published: a list for an engineer to confirm.

Four sources, none of them one of this program's checks:
- the header sheet, where the campaign writes which periods it cleaned out and why;
- the sensors that the header sheet lists as replaced;
- the remarks of the checked file ("a80V_wind_speed_mean (erroneous - all zeros)");
- the records that stand in the raw file and are gone from the checked one, or were changed there.

A candidate is a suggestion. Nothing here is confirmed, and a time without a candidate is not a healthy time: a
campaign cleans out what it notices. The engineer confirms, rejects or leaves open each line of the review queue.

  python -m bohemian_wind.ai.labels <campaign folder> --masts <prepared masts> --out <folder> [--roles roles.csv]
"""
from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from . import masts

LEAST_RECORDS = 6                      # an hour taken out before it is worth a label
JOIN = pd.Timedelta("24h")             # stretches of one sensor closer than this are one event
CALM_MS = 1.0                          # with the other cups below this, a cup at zero is a calm and not a fault
LIGHT_MS = 2.0                         # below this a cup may stand still from friction alone: too little to call it a fault
WHOLE_MAST = 0.8                       # share of the time in which the other cups were taken out too
CHANGED_MS = 0.02                      # a kept reading that differs by more was changed by the campaign
HEAD = ["mast", "sensor", "start", "end", "kind", "status", "confirmed_by", "confirmed_on", "source", "note", "records", "sensor_ms", "others_ms", "at_zero"]
WAS = re.compile(r"([^;()]+?)\s*\(([^()]*)\)")


def _middle(frame: np.ndarray) -> np.ndarray:
    """The median across the columns, blank where none has a value."""
    out = np.full(len(frame), np.nan)
    ok = np.isfinite(frame).any(axis=1)
    if ok.any():
        out[ok] = np.nanmedian(frame[ok], axis=1)
    return out


def _spans(mask: np.ndarray, index: pd.DatetimeIndex) -> list:
    e = np.flatnonzero(np.diff(np.r_[0, np.asarray(mask, bool).astype(np.int8), 0]))
    out: list = []
    for a, b in zip(e[::2], e[1::2]):
        if out and index[a] - index[out[-1][1] - 1] < JOIN:
            out[-1][1] = b
        else:
            out.append([a, b])
    return out


def header_periods(path) -> list:
    """[(sensor, start, end, words)] that the header sheet says were cleaned out. Dates stand there as dates or as
    text with the day first."""
    if path is None or Path(path).suffix.lower() != ".xlsx":
        return []
    import openpyxl  # noqa: PLC0415
    rows = [[c for c in r if c is not None] for r in openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True)]
    out, on = [], False
    for r in (r for r in rows if r):
        key = str(r[0]).strip()
        if key.lower().startswith("comments"):
            on = True
            continue
        if not on or len(r) < 3 or key.lower() == "sensor":
            continue
        a, b = (pd.Timestamp(x) if hasattr(x, "strftime") else pd.to_datetime(str(x).strip(), dayfirst=not re.match(r"\d{4}-", str(x).strip()), errors="coerce") for x in r[1:3])
        if pd.isna(a) or pd.isna(b):
            continue
        out.append((key, a, b, ". ".join(str(x).strip().rstrip(".") for x in r[3:])))
    return out


def replaced(path) -> list:
    """[(kind of sensor, height, boom, day)] of sensors that the header lists twice: the day the first one ended."""
    if path is None:
        return []
    rows = []
    if Path(path).suffix.lower() == ".csv":
        raw = Path(path).read_bytes().decode("utf-8-sig", "replace").splitlines()
        on = False
        for line in raw:
            bits = [b.strip() for b in line.split(";")]
            if bits[0].lower().startswith("sensor manufacturer"):
                on = True
            elif on and len(bits) >= 7:
                rows.append((bits[3], bits[1], bits[2], bits[5], bits[6], bits[7] if len(bits) > 7 else ""))
            elif on:
                break
    else:
        import openpyxl  # noqa: PLC0415
        on = False
        for r in openpyxl.load_workbook(path, read_only=True, data_only=True).worksheets[0].iter_rows(values_only=True):
            r = [c for c in r if c is not None]
            if r and str(r[0]).lower().startswith("sensor manufacturer"):
                on = True
            elif on and len(r) >= 8:
                rows.append((str(r[3]), str(r[1]), str(r[2]), str(r[5]), str(r[6]), str(r[7])))
            elif on:
                break
    out = []
    for kind, h, boom, _, end, serial in rows:
        day = pd.to_datetime(end, errors="coerce")
        after = [x for x in rows if x[:3] == (kind, h, boom) and x[5] != serial]          # the same serial again is a new setting, not a new sensor
        if not pd.isna(day) and after and re.match(r"[\d.]+", h):
            out.append((kind, float(re.match(r"[\d.]+", h).group(0)), boom, day))
    return out


def candidates(name: str, prepared: pd.DataFrame, checked: pd.DataFrame, remarks: pd.Series | None, header=None) -> tuple:
    """(rows for the review queue, facts) of one mast."""
    q = checked.reindex(prepared.index)
    inside = (prepared.index >= checked.index.min()) & (prepared.index <= checked.index.max())
    cups = [c for c in prepared.columns if c in q.columns]
    gone = {c: (prepared[c].notna() & q[c].isna()).to_numpy() & inside for c in cups}
    said = header_periods(header)
    rows, calm, whole = [], 0, []
    share = np.mean([gone[c] | prepared[c].isna().to_numpy() for c in cups], axis=0) if cups else np.zeros(len(prepared))
    for c in cups:
        x = prepared[c].to_numpy(float)
        others = _middle(prepared[[k for k in cups if k != c]].to_numpy(float))
        for a, b in _spans(gone[c], prepared.index):
            m = gone[c][a:b]
            n = int(m.sum())
            if n < LEAST_RECORDS:
                continue
            mine, rest = x[a:b][m], others[a:b][m]
            rest_ms = float(np.nanmedian(rest)) if np.isfinite(rest).any() else np.nan
            start, end = prepared.index[a], prepared.index[b - 1]
            if len(cups) > 1 and float((share[a:b][m] >= 1.0 - 1e-9).mean()) >= WHOLE_MAST:
                whole.append((start, end))
                continue
            if np.isfinite(rest_ms) and rest_ms < CALM_MS:
                calm += 1
                continue
            zero = float((mine <= 0.05).mean())
            words = sorted({w for k, s, e, w in said if k == c and s <= end and e >= start})
            source = "raw against checked" + (" and header sheet" if words else "")
            if remarks is not None:
                r = remarks.reindex(prepared.index[a:b]).dropna().astype(str)
                why = {m2.group(2).strip() for t in r.unique() for m2 in WAS.finditer(t) if m2.group(1).strip().startswith(f"{c}_wind_speed")}
                if why:
                    words += sorted(why)
                    source += " and the checked file's remarks"
            steady = float((np.abs(np.diff(mine)) < 1e-9).mean()) if n > 1 else 1.0
            kind = "dead" if zero >= 0.95 else "stuck" if steady >= 0.9 else "comes and goes"
            light = np.isfinite(rest_ms) and rest_ms < LIGHT_MS
            if light:
                words.append(f"light wind: the other cups read {rest_ms:.1f} m/s")
            rows.append([name, c, start, end, kind, "uncertain" if light else "candidate", "", "", source, "; ".join(words), n, round(float(np.nanmedian(mine)), 2),
                         round(rest_ms, 2) if np.isfinite(rest_ms) else "", round(zero, 2)])
        diff = (prepared[c] - q[c]).abs().to_numpy()
        e = np.isfinite(diff) & (diff > CHANGED_MS)
        if e.sum() >= LEAST_RECORDS:
            at = prepared.index[e]
            r = (q[c].to_numpy() / np.where(x > 2, x, np.nan))[e]
            r = r[np.isfinite(r)]
            low, mid, high = np.percentile(r, (10, 50, 90)) if len(r) else (np.nan,) * 3
            scale = bool(len(r) and high - low < 0.03)          # one factor, or one line, all along: a new calibration
            rows.append([name, c, at[0], at[-1], "wrong scale" if scale else "", "uncertain", "", "", "raw against checked: kept readings were changed",
                         "; ".join(sorted({w for k, s, e2, w in said if k == c and e2 >= at[0] - pd.Timedelta("60D") and s <= at[-1]})
                                   + [f"checked reading over raw reading: {mid:.4f}" if scale else "no one factor fits: the two files hold different records for the same times"]),
                         int(e.sum()), round(float(np.nanmedian(x[e])), 2), "", ""])
    outside = [x for x in said if x[2] < prepared.index[0] or x[1] > prepared.index[-1]]
    for k, s, e, w in said:
        if (k, s, e, w) in outside:
            continue                                    # a slip in the sheet's dates: the period lies outside the record
        if k in cups and not any(r[1] == k and r[2] <= e and r[3] >= s for r in rows):
            rows.append([name, k, s, e, "comes and goes", "uncertain", "", "", "header sheet only", w, "", "", "", ""])
    for kind, h, boom, day in replaced(header):
        if "anemometer" in kind.lower():
            rows.append([name, f"anemometer at {h:g} m, boom {boom}", day, day, "", "uncertain", "", "", "header sheet: sensor replaced", "What was wrong is not said. Look at the weeks before.", "", "", "", ""])
    rows.sort(key=lambda r: (str(r[1]), r[2]))
    joined: list = []
    for a, b in sorted(set(whole)):
        if joined and a <= joined[-1][1]:
            joined[-1][1] = max(b, joined[-1][1])
        else:
            joined.append([a, b])
    return rows, {"calm_left_out": calm, "whole_mast_taken_out": [[str(a), str(b)] for a, b in joined], "header_periods": len(said), "header_periods_outside_the_record": len(outside)}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bohemian_wind.ai.labels", description="Candidate labels of instrument faults from a published campaign, as a review queue for an engineer.")
    p.add_argument("input", help="folder with the published files, searched with its subfolders")
    p.add_argument("--masts", required=True, help="folder of prepared masts")
    p.add_argument("--out", required=True, help="folder for labels.csv")
    p.add_argument("--roles", help="CSV with the columns mast and role; held-back masts are left closed")
    p.add_argument("--open-held-back", action="store_true", help="for the person who keeps the test, once")
    a = p.parse_args(argv)
    roles = masts.read_roles(a.roles) if a.roles else None
    rows = []
    for name, files in masts.files_of(a.input).items():
        folder = Path(a.masts) / name
        if not (folder / "mast.json").is_file():
            continue
        try:
            for f in (name, *files.values()):
                masts.check_open(f, roles, a.open_held_back)
        except masts.HeldBack:
            print(f"{name}: {masts.role_of(name, roles) or 'no role'}, not opened")
            continue
        if "checked" not in files:
            print(f"{name}: no checked file, so no candidates")
            continue
        df, _ = masts.read(folder)
        got, facts = candidates(name, df, *masts.read_checked(files["checked"]), files.get("header"))
        rows += got
        print(f"{name}: {sum(r[5] == 'candidate' for r in got)} candidates, {sum(r[5] == 'uncertain' for r in got)} to look at; left out {facts['calm_left_out']} calm spells "
              f"and {len(facts['whole_mast_taken_out'])} periods taken out of the whole mast", flush=True)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "labels.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(HEAD)
        w.writerows(rows)
    print(f"{len(rows)} lines in {out / 'labels.csv'}. None is confirmed: that is an engineer's work.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
