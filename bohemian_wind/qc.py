"""Quality checks on merged met mast data.

Each sensor gets boolean flag series. A record is valid for analysis when none of
its flags (FLAG_ORDER) is set. Thresholds are screening
defaults set here in one place; the method statement should fix them per site.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import points
from .points import Sensor, kind_of  # noqa: F401  (re-exported for callers)
from .sympro import Dataset

# Plausible ranges for 10-minute averages, by measured quantity
RANGES = {
    "wind_speed": (0.0, 75.0),
    "wind_direction": (0.0, 360.0),
    "temperature": (-40.0, 60.0),
    "humidity": (0.0, 105.0),
    "pressure": (500.0, 1100.0),  # hPa; scaled for kPa below
    "voltage": (0.0, 30.0),
}
PRESSURE_BAND_HPA = 60.0  # with a site elevation: standard-atmosphere pressure ± this
# v0.1.4: the range check also covers the other statistics of a record, not the average alone. A logger glitch can
# leave a believable 10-minute average next to a gust and a standard deviation that no wind can have (seen on real
# masts); the average of such a record is contaminated, so the whole record is flagged 'range'.
GUST_MAX_MS = 90.0  # highest believable Max / Gust of a cup: above the 70 m/s extreme gust of IEC class I
SD_MAX = {"wind_speed": 15.0, "wind_direction": 105.0}  # 10-minute SD; a vane's SD cannot pass about 104 deg
STAT_RANGE_KINDS = ("wind_speed", "temperature", "pressure", "humidity")  # Min / Max / Gust checked against the range
NO_SIGNAL_V = {"humidity": 0.05, "pressure": 0.05, "temperature": 0.02}  # sensor output, V
SPIKE_LIMIT = {"wind_speed": 8.0, "temperature": 8.0, "pressure": 10.0}  # departure from 5-record median
STUCK_RECORDS = {"wind_speed": 6, "wind_direction": 6, "temperature": 36, "pressure": 144, "humidity": 72}
REF_WS_MOVING = 3.0  # m/s: other cups say the wind is blowing
# v0.3.11: a cup is set against the cups at other heights. Over a week, the median of the speed ratios gives the shear
# exponent the cup implies; one far outside what wind does (PROFILE_ALPHA) is a scaling, wiring or labelling fault, not
# weather. Without it, a top cup reading ten times its twin would be taken, as the cup that reads higher, for the one
# outside the mast's wake, and the top-height wind would come out several times too high.
PROFILE_ALPHA = (-0.3, 1.0)   # implied power-law exponent, median over the cups at other heights
PROFILE_MIN_RATIO = 1.15      # only cups this far apart in height are compared (two cups 2 m apart say nothing of shear)
PROFILE_MIN_WS = 3.0          # m/s at both cups
PROFILE_DAYS = 7              # days in the moving median
PROFILE_MIN_DAY_RECORDS = 12  # records in a day for its median to count
# v0.3.11: a LiDAR rates each ten minutes itself: the share of the time its line of sight returned a valid measurement
# (fog, rain, clean air and obstacles lower it). A record below LIDAR_MIN_AVAILABILITY_PCT at a height is left out at that
# height, as a cup's record in a flagged spell is. A provisional working value: no record of the device's own advice.
LIDAR_MIN_AVAILABILITY_PCT = 80.0
FLAG_ORDER = ("missing", "conflict", "maintenance", "no_signal", "range", "inconsistent", "stuck", "spike", "profile",
              "availability", "other_heights")
FLAG_TEXT = {
    "missing": "No value recorded",
    "conflict": "Overlapping logger files hold different records for this timestamp (part-interval records "
                "written when a file restarted); none is used",
    "maintenance": "Recorded while the logger configuration was being changed (site visit)",
    "no_signal": "Sensor output at its zero value: unpowered, disconnected or failed",
    "range": "Outside the plausible range: the average, or the record's Min, Max or gust (cups: gust above 90 m/s), "
             "or its standard deviation (cups above 15 m/s, vanes above 105 deg). Pressure: within 60 hPa of the "
             "standard atmosphere at the site elevation",
    "inconsistent": "Min/Max/SD inconsistent with the average",
    "stuck": "Sensor not responding: flat signal while the wind blows (cups, vanes) or for 6-24 h (other sensors)",
    "spike": "Sudden jump away from neighbouring records",
    "profile": "Disagrees grossly with the cups at other heights over a week: the shear it implies lies outside "
               "-0.3 to 1.0, which wind does not do (a scaling, wiring or height-label fault)",
    "availability": f"LiDAR: valid data for less than {LIDAR_MIN_AVAILABILITY_PCT:g} % of the ten minutes at this height, as the "
                    "instrument itself reports",
    "other_heights": "Does not fit the other heights: for an hour or more a cup read less than half of the others, or more than double, "
                     "while they agreed among themselves (ice, wear, a stuck bearing). The check can be switched off",
}


def build_sensors(ds: Dataset) -> list[Sensor]:
    """Measurement points across configuration changes (see points.py). Replaces ds.data
    with one column per point and statistic; the logger columns stay in ds.raw."""
    return points.build(ds)


def _runs(mask: pd.Series) -> list[tuple]:
    """(start, end, n_records) for each run of True values."""
    m = mask.to_numpy(dtype=bool)
    if not m.any():
        return []
    idx = mask.index
    edges = np.diff(np.concatenate(([0], m.astype(np.int8), [0])))
    starts, ends = np.where(edges == 1)[0], np.where(edges == -1)[0] - 1
    return [(idx[s], idx[e], int(e - s + 1)) for s, e in zip(starts, ends)]


def _long_runs(cond: pd.Series, min_len: int) -> pd.Series:
    out = pd.Series(False, index=cond.index)
    for s, e, n in _runs(cond):
        if n >= min_len:
            out.loc[s:e] = True
    return out


def timestamp_qc(index: pd.DatetimeIndex) -> dict:
    diffs = pd.Series(index[1:] - index[:-1]).dt.total_seconds()
    interval = int(diffs[diffs > 0].mode().iloc[0]) if len(diffs) else 600
    freq = pd.Timedelta(seconds=interval)
    grid = pd.date_range(index[0].floor(freq), index[-1], freq=freq)
    missing = grid.difference(index)
    # consecutive missing grid timestamps form one gap
    gap_list, cur = [], None
    for t in missing:
        if cur and t - cur[1] == freq:
            cur[1] = t
            cur[2] += 1
        else:
            if cur:
                gap_list.append(tuple(cur))
            cur = [t, t, 1]
    if cur:
        gap_list.append(tuple(cur))
    off_grid = int(((index - index[0].floor(freq)) % freq != pd.Timedelta(0)).sum())
    return {"interval_s": interval, "grid": grid, "expected": len(grid), "present": len(index),
            "missing": len(missing), "gaps": gap_list, "off_grid": off_grid,
            "start": index[0], "end": index[-1]}


def site_pressure(site: dict) -> float | None:
    """Standard-atmosphere pressure at the site elevation, hPa."""
    try:
        elev = float(str(site.get("Elevation", "")).strip())
    except ValueError:
        return None
    if not np.isfinite(elev) or not -500 < elev < 6000:
        return None
    return 1013.25 * (1 - 2.25577e-5 * elev) ** 5.25588


def plausible_range(s: Sensor, site: dict) -> tuple[float, float]:
    lo, hi = RANGES.get(s.kind, (-np.inf, np.inf))
    if s.kind == "pressure":
        p0 = site_pressure(site)
        if p0 is not None:
            lo, hi = p0 - PRESSURE_BAND_HPA, p0 + PRESSURE_BAND_HPA
        if s.units.lower() == "kpa":
            lo, hi = lo / 10, hi / 10
    return lo, hi


def no_signal(s: Sensor, x: pd.Series) -> pd.Series:
    """True where an analog sensor reads its zero-output value (scale factor and offset known)."""
    lim = NO_SIGNAL_V.get(s.kind)
    slope, off = points._num(s.meta.get("Scale Factor")), points._num(s.meta.get("Offset"))
    if lim is None or not slope or off is None:
        return pd.Series(False, index=x.index)
    return ((x - off) / slope).abs() < lim


def maintenance_mask(index: pd.DatetimeIndex, windows) -> pd.Series:
    m = pd.Series(False, index=index)
    for a, b, _n in windows:
        m.loc[a:b] = True
    return m


def profile_check(data: pd.DataFrame, sensors: list[Sensor], valid: dict) -> dict:
    """{label: flags}: the days on which a cup's speed, set against each cup at another height, implies a shear exponent
    outside PROFILE_ALPHA, as the median over those cups of a PROFILE_DAYS moving median of daily medians. The median over
    the other cups keeps one faulty cup from condemning the good ones: it is outvoted."""
    cups = [s for s in sensors if s.kind == "wind_speed" and s.height and s.avg_col in data and s.label in valid]
    out = {}
    if len(cups) < 2:
        return out
    days = data.index.floor("D")
    lo, hi = PROFILE_ALPHA
    for s in cups:
        refs = [r for r in cups if r is not s and max(s.height, r.height) / min(s.height, r.height) >= PROFILE_MIN_RATIO]
        xs = data[s.avg_col].where(valid[s.label])
        per_ref = []
        for r in refs:
            xr = data[r.avg_col].where(valid[r.label])
            m = ((xs >= PROFILE_MIN_WS) & (xr >= PROFILE_MIN_WS)).to_numpy()
            if m.sum() < 100:
                continue
            lr = np.log(xs[m] / xr[m])
            g = lr.groupby(days[m])
            daily = g.median().where(g.size() >= PROFILE_MIN_DAY_RECORDS).dropna()
            if daily.empty:
                continue
            full = daily.reindex(pd.date_range(daily.index.min(), daily.index.max(), freq="D"))
            per_ref.append(full.rolling(PROFILE_DAYS, center=True, min_periods=3).median() / np.log(s.height / r.height))
        if not per_ref:
            continue
        alpha = pd.concat(per_ref, axis=1).median(axis=1).reindex(pd.date_range(days.min(), days.max(), freq="D"))
        verdict = ((alpha < lo) | (alpha > hi)).astype(float).where(alpha.notna())
        # a day with too few records left to judge (the first days of a faulty campaign, a spell cut up by the other checks)
        # goes with the judged days beside it, unless those on its other side are good
        near = PROFILE_DAYS // 2
        before, after = verdict.ffill(limit=near), verdict.bfill(limit=near)
        verdict = verdict.fillna(pd.concat([before, after], axis=1).min(axis=1))
        bad = verdict.index[verdict == 1.0]
        if len(bad):
            out[s.label] = pd.Series(days.isin(bad), index=data.index) & data[s.avg_col].notna()
    return out


def run_qc(ds: Dataset, sensors: list[Sensor]) -> dict:
    data = ds.data
    ws_avgs = [data[s.avg_col] for s in sensors if s.kind == "wind_speed" and s.avg_col in data]
    visits = maintenance_mask(data.index, ds.points.get("visits", []))
    conflict = pd.Series(data.index.isin(ds.conflict_times), index=data.index)
    flags, valid = {}, {}
    for s in sensors:
        if not s.avg_col or s.avg_col not in data:
            continue
        x = data[s.avg_col]
        f = {}
        f["missing"] = x.isna() & ~conflict
        f["conflict"] = conflict.copy()
        f["maintenance"] = visits & x.notna()
        f["no_signal"] = no_signal(s, x) & x.notna()
        lo, hi = plausible_range(s, ds.site)
        rng = (x < lo) | (x > hi)
        if s.kind in STAT_RANGE_KINDS:
            top = GUST_MAX_MS if s.kind == "wind_speed" else hi
            for stat in ("Min", "Max", "Gust"):
                c = s.cols.get(stat)
                if c is not None and c in data:
                    rng |= (data[c] < lo) | (data[c] > top)
        if s.kind in SD_MAX and s.cols.get("SD") in data:
            rng |= data[s.cols["SD"]] > SD_MAX[s.kind]
        f["range"] = x.notna() & rng
        inc = pd.Series(False, index=x.index)
        if "Min" in s.cols and s.cols["Min"] in data:
            inc |= data[s.cols["Min"]] > x + 1e-6
        if "Max" in s.cols and s.cols["Max"] in data:
            inc |= data[s.cols["Max"]] < x - 1e-6
        if "SD" in s.cols and s.cols["SD"] in data:
            inc |= data[s.cols["SD"]] < 0
        f["inconsistent"] = inc & x.notna()
        flat = x.diff().abs() < 1e-6
        if s.kind in ("wind_speed", "wind_direction"):
            sd = data[s.cols["SD"]] if "SD" in s.cols and s.cols["SD"] in data else None
            still = (sd.abs() < 1e-6) if sd is not None else flat
            others = [w for w in ws_avgs if w.name != s.avg_col]
            if others:
                ref = pd.concat(others, axis=1).median(axis=1)
                cond = still & (ref >= REF_WS_MOVING)
                f["stuck"] = _long_runs(cond.fillna(False), STUCK_RECORDS[s.kind])
            else:
                f["stuck"] = _long_runs(still.fillna(False), 36)
        elif s.kind in ("temperature", "pressure", "humidity"):
            cond = flat.fillna(False)
            if s.kind == "humidity":
                cond &= x < 99.5  # saturated air legitimately sits at 100 %
            f["stuck"] = _long_runs(cond, STUCK_RECORDS[s.kind])
        else:
            f["stuck"] = pd.Series(False, index=x.index)
        if s.kind in SPIKE_LIMIT:
            med = x.rolling(5, center=True, min_periods=3).median()
            f["spike"] = (x - med).abs() > SPIKE_LIMIT[s.kind]
        else:
            f["spike"] = pd.Series(False, index=x.index)
        f["profile"] = pd.Series(False, index=x.index)          # set below, once every cup has its other flags
        av = s.cols.get("Avail")
        if av is not None and av in data:
            f["availability"] = x.notna() & (data[av] < LIDAR_MIN_AVAILABILITY_PCT)
        else:
            f["availability"] = pd.Series(False, index=x.index)
        f["other_heights"] = pd.Series(False, index=x.index)    # set after every other check (odd_cup.flag)
        for k in f:
            f[k] = f[k].fillna(False).astype(bool)
        bad = pd.Series(False, index=x.index)
        for name in FLAG_ORDER:
            bad |= f[name]
        flags[s.label] = f
        valid[s.label] = ~bad
    for label, hit in profile_check(data, sensors, valid).items():
        flags[label]["profile"] = hit.fillna(False).astype(bool)
        valid[label] = valid[label] & ~flags[label]["profile"]
    return {"flags": flags, "valid": valid, "time": timestamp_qc(data.index)}


def recovery_by_month(qc: dict, sensors: list[Sensor]) -> pd.DataFrame:
    """Share of expected records that are valid, per sensor and calendar month."""
    grid = qc["time"]["grid"]
    expected = pd.Series(1, index=grid).groupby(grid.to_period("M")).sum()
    rows = {}
    for s in sensors:
        if s.label not in qc["valid"]:
            continue
        v = qc["valid"][s.label]
        rows[s.label] = v.groupby(v.index.to_period("M")).sum().reindex(expected.index, fill_value=0) / expected
    out = pd.DataFrame(rows).T
    out.columns = [str(c) for c in out.columns]
    return out * 100.0


def _flag_names(f: dict) -> tuple:
    """The checks' flags in their order, then any a later layer added (exclusions.py: "engineer")."""
    return FLAG_ORDER + tuple(k for k in f if k not in FLAG_ORDER)


def flag_periods(qc: dict, top: int = 200, join_gap_h: float = 24.0) -> pd.DataFrame:
    """Flagged periods per sensor and flag; runs less than join_gap_h apart are merged into one."""
    rows, gap = [], pd.Timedelta(hours=join_gap_h)
    for label, f in qc["flags"].items():
        for name in _flag_names(f):
            if name not in f:
                continue
            cur = None
            for s, e, n in _runs(f[name]):
                if cur and s - cur["end"] <= gap:
                    cur["end"], cur["flagged_records"] = e, cur["flagged_records"] + n
                else:
                    if cur:
                        rows.append(cur)
                    cur = {"sensor": label, "flag": name, "start": s, "end": e, "flagged_records": n}
            if cur:
                rows.append(cur)
    df = pd.DataFrame(rows, columns=["sensor", "flag", "start", "end", "flagged_records"])
    df["span_days"] = (df["end"] - df["start"]).dt.total_seconds() / 86400.0 if len(df) else []
    # ties broken by sensor, flag and start, so every platform lists the same rows in the same order
    df = df.sort_values(["flagged_records", "sensor", "flag", "start"], ascending=[False, True, True, True], kind="stable")
    return df.head(top).reset_index(drop=True)


def flag_summary(qc: dict) -> pd.DataFrame:
    rows = []
    for label, f in qc["flags"].items():
        n = len(f["missing"])
        row = {"sensor": label, "records": n}
        for name in _flag_names(f):
            row[name] = int(f[name].sum()) if name in f else 0
        row["valid_%"] = 100.0 * qc["valid"][label].sum() / max(qc["time"]["expected"], 1)
        rows.append(row)
    return pd.DataFrame(rows)
