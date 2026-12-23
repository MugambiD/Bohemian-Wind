"""Sensor health: what the instruments of a mast say about each other.

The record checks (qc.py) find what no wind can have done. This module looks for what a wind could have done, but one
sensor did not: a cup that stands in the shadow of the mast, one that was swapped or knocked, one whose bearing wears,
a vane that slipped. Each of these leaves believable numbers. A companion on the same mast gives them away.

What is compared
- Two cups at one height, by their ratio. Both see the same wind, so outside the mast's shadow the ratio is a constant.
  - By direction: where one cup reads low, it stands downwind of the mast. Sector, width and depth are measured.
  - By week, in the undisturbed sectors only and with each sector's own ratio taken out: a level that jumps is a step
    (a swap, a knock, a new slope); one that slides is wear.
  - At low wind: a worn bearing costs little speed in a strong wind and much in a light one.
- Which of the two cups changed is told by a third at another height, or not at all.
- Two vanes, by their difference in degrees. The shadow of the mast helps here too: the mast does not turn, so when the
  shadow moves in a vane's readings, the vane did.

How a change is told from noise
- The weekly values are described in four ways: no change, one step, a slope, a slope that starts at some date. The one
  with the lowest Bayesian information criterion is kept.
- Weekly values of a real mast wander (temperature, season). So the largest step is set against the largest step found
  in 500 invented series of the same length that wander as much (first-order autoregression, fixed random seed). It
  counts below a chance of 1 %. The method is the standard normal homogeneity test of Alexandersson (1986) with its
  significance worked out for each series, instead of a table that supposes independent values.
- After a step is found, the parts before and after are searched again.
- A change smaller than MIN_STEP_PCT, or MIN_TURN_DEG for a vane, is not reported as a finding.

Nothing is applied. The findings recommend, and a draft of exclusions can be written for a person to sign.

The clock
- The sun drives a twice-daily wave of air pressure that peaks near 10 and 22 h local solar time in low latitudes (Dai and
  Wang 1999). Weather hardly moves it, so a barometer tells the logger's time zone, and the day it was changed, to an hour.
  Without a barometer the warmest hour of the day must do, which a cloudy season moves by one or two hours.

Sources: A. Dai and J. Wang, Diurnal and semidiurnal tides in global surface pressure fields, J. Atmospheric Sciences 56
(1999) 3874-3891; H. Alexandersson, A homogeneity test applied to precipitation data, J. Climatology 6 (1986) 661-675;
P. K. Sen, Estimates of the regression coefficient based on Kendall's tau, JASA 63 (1968) 1379-1389; IEA Wind
Recommended Practice 11, Wind Speed Measurement and Use of Cup Anemometry, 2nd print (2003), on shadow, boom and friction.
[COMPLIANCE] Screening of instruments for the user's own look: not a calibration, not an accredited or bankable
assessment, and not for financing decisions.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from . import models as _models
from .analysis import direction_series

MIN_WS = 4.0                 # m/s at both cups: below it a cup's start and friction show, not its slope
BIN_DEG = 5.0                # direction bins of the ratio
MIN_BIN = 30                 # records in a bin
SHADOW_PCT = 2.0             # a sector counts as shadow where a cup reads this much below its companion's level
SHADOW_EDGE_PCT = 0.7        # and reaches as far as it reads this much below
MERGE_DEG = 25.0             # two dips this close are the shadows of two legs of one mast
BOOM_TOL_DEG = 20.0          # shadow against boom: within this they agree (as analysis.wake_check)
WEEK = "7D"
MIN_WEEK = 60                # undisturbed records in a week (ten hours) for its value to count
MIN_WEEKS = 8
MIN_STEP_PCT = 0.5           # half the 1 % a good calibration is known to (IEA Recommended Practice 11, 7.3)
MIN_HEIGHT_STEP_PCT = 2.0    # between two heights, where the shear moves the ratio too
MIN_TURN_DEG = 3.0
WANDER_DEG = 20.0            # two vanes of one mast whose weekly difference runs over more than this: one of them is not held
CHANCE = 0.01                # a step this unlikely in a wandering series with no step is taken as real
SIMULATIONS = 500
LOW_WS = (1.0, 3.0)          # the light winds in which friction shows
ODDS = 20.0                  # how much likelier one cup's fault must be than the other's before it is named
CLOCK_TOL_H = 2.5            # hours the warmest time of day may lie from its usual place before the clock is doubted: a cloudy season moves it by one or two
TIDE_LST = 10.0              # local solar hour of the morning peak of the twice-daily pressure wave (Dai and Wang 1999)
TIDE_TOL_H = 1.1             # hours it may lie from there
MIN_TIDE_HPA = 0.4           # a weaker wave (high latitudes, a coarse barometer) is no clock
WARMEST_LST = 14.5           # local solar hour of the peak of the daily temperature wave near the ground


# ---------- small tools ----------

def circ_diff(a, b):
    """a - b in degrees, between -180 and 180."""
    return (np.asarray(a, dtype=float) - np.asarray(b, dtype=float) + 180.0) % 360.0 - 180.0


def circ_median(d) -> float:
    """The median of angles, taken round their vector mean, so that 359 and 1 lie side by side."""
    d = np.asarray(d, dtype=float)
    d = d[np.isfinite(d)]
    if not len(d):
        return np.nan
    r = np.radians(d)
    c = np.degrees(np.arctan2(np.sin(r).mean(), np.cos(r).mean()))
    return float((c + np.median(circ_diff(d, c))) % 360.0)


def span_text(lo: float, hi: float) -> str:
    return f"{lo % 360:.0f} to {hi % 360:.0f} deg"


def _mad(x) -> float:
    x = np.asarray(x, dtype=float)
    return float(1.4826 * np.median(np.abs(x - np.median(x)))) if len(x) else np.nan


# ---------- the mast's shadow ----------

def ratio_by_direction(xa: pd.Series, xb: pd.Series, wd: pd.Series, min_ws: float = MIN_WS, width: float = BIN_DEG) -> pd.DataFrame:
    """Median ratio A / B and records in direction bins of `width` degrees; the index is the centre of the bin."""
    ok = ((xa >= min_ws) & (xb >= min_ws) & wd.notna()).to_numpy()
    r = (xa.to_numpy()[ok] / xb.to_numpy()[ok])
    b = (np.floor((wd.to_numpy()[ok] % 360.0 + width / 2) / width) % (360.0 / width)).astype(int)
    g = pd.Series(r).groupby(b)
    out = pd.DataFrame({"ratio": g.median(), "records": g.size()}).reindex(range(int(360 / width)))
    out.index = np.arange(int(360 / width)) * width
    out.index.name = "direction_deg"
    out["records"] = out["records"].fillna(0).astype(int)
    return out


def _background(y: np.ndarray, ok: np.ndarray, width: float) -> np.ndarray:
    """The smooth part of 100 ln(A / B) against direction: a level and one or two waves round the compass. Outside the
    shadow the ratio of two cups on a lattice mast is not a constant: the one that faces the wind is slowed a little by the
    mast behind it. Fitted to least absolute distances, so that a shadow, which is narrow, does not pull it."""
    n = len(y)
    a = np.radians(np.arange(n) * width)
    waves = 2 if ok.mean() >= 0.8 else 1 if ok.mean() >= 0.55 else 0      # with part of the compass missing a wave would swing free
    X = np.column_stack([np.ones(n)] + [f(k * a) for k in range(1, waves + 1) for f in (np.cos, np.sin)])
    w = np.ones(int(ok.sum()))
    for _ in range(60):
        s = np.sqrt(w)[:, None]
        c, *_ = np.linalg.lstsq(X[ok] * s, y[ok] * s[:, 0], rcond=None)
        w = 1.0 / np.maximum(np.abs(y[ok] - X[ok] @ c), 0.05)
    return X @ c


def _dips(low: np.ndarray, ok: np.ndarray, records: np.ndarray, width: float, peak: float, edge: float) -> list:
    """The sectors in which a cup reads low: [{centre, from, to, width, depth, records}], the deepest first. A lattice mast
    casts the shadow of its legs: two dips with less than MERGE_DEG between them are one."""
    n = len(low)
    seen = np.zeros(n, bool)
    parts = []
    for p in np.argsort(-np.where(ok, low, -np.inf)):
        if not ok[p] or low[p] < peak:
            break
        if seen[p]:
            continue
        lo = hi = int(p)
        while hi - lo < n // 3 and ok[(lo - 1) % n] and low[(lo - 1) % n] > edge:
            lo -= 1
        while hi - lo < n // 3 and ok[(hi + 1) % n] and low[(hi + 1) % n] > edge:
            hi += 1
        seen[np.arange(lo, hi + 1) % n] = True
        if hi == lo and records[p] < 3 * MIN_BIN:                 # one thin bin on its own is chance
            continue
        parts.append([lo, hi])
    joined = True
    while joined and len(parts) > 1:
        joined = False
        for i in range(len(parts)):
            for j in range(len(parts)):
                if i == j:
                    continue
                gap = (parts[j][0] - parts[i][1]) % n
                if gap * width <= MERGE_DEG and (parts[j][1] - parts[i][0]) % n < n // 3:
                    a, b = parts[i][0], parts[i][1] + gap + (parts[j][1] - parts[j][0])
                    parts = [q for k, q in enumerate(parts) if k not in (i, j)] + [[a, b]]
                    joined = True
                    break
            if joined:
                break
    out = []
    for lo, hi in parts:
        idx = np.arange(lo, hi + 1) % n
        w = np.where(ok[idx], np.clip(low[idx], 0, None), 0.0)
        ang = np.radians(idx * width)
        out.append({"centre_deg": float(np.degrees(np.arctan2((w * np.sin(ang)).sum(), (w * np.cos(ang)).sum())) % 360.0),
                    "from_deg": float((lo - 0.5) * width % 360), "to_deg": float((hi + 0.5) * width % 360), "width_deg": float(len(idx) * width),
                    "depth_pct": float(100.0 * (1.0 - np.exp(-np.nanmax(np.where(ok[idx], low[idx], np.nan)) / 100.0))), "records": int(records[idx].sum()),
                    "weight": float((w * records[idx]).sum())})
    return sorted(out, key=lambda d: -d["depth_pct"])


def tower_shadow(xa: pd.Series, xb: pd.Series, wd: pd.Series, boom_a: float | None = None, boom_b: float | None = None) -> dict | None:
    """Where each cup of a pair stands in the shadow of the mast, found from the data alone and then set against the
    booms when they are given: a cup is shadowed when the wind comes from the side opposite its boom."""
    tab = ratio_by_direction(xa, xb, wd)
    ok = (tab["records"] >= MIN_BIN).to_numpy()
    if ok.sum() < 18:                                              # a quarter of the compass
        return None
    y = 100.0 * np.log(tab["ratio"].to_numpy(dtype=float))
    back = _background(y, ok, BIN_DEG)
    d = np.where(ok, y - back, np.nan)
    calm = np.abs(d) < 1.5
    sigma = _mad(d[calm]) if calm.sum() >= 6 else 0.5
    peak, edge = max(SHADOW_PCT, 5.0 * sigma), max(SHADOW_EDGE_PCT, 3.0 * sigma)
    rec = tab["records"].to_numpy()
    out = {"table": tab, "level": float(np.exp(np.median(back[ok]) / 100.0)), "scatter_pct": sigma, "swing_pct": float(np.ptp(back[ok]) / 2.0),
           "directions_seen_pct": 100.0 * float(ok.mean())}
    for k, low, boom in (("a", np.where(ok, -d, 0.0), boom_a), ("b", np.where(ok, d, 0.0), boom_b)):
        dips = _dips(low, ok, rec, BIN_DEG, peak, edge)
        main = dips[0] if dips else None
        want = None if boom is None else (boom + 180.0) % 360.0
        near = int(rec[np.abs(circ_diff(tab.index.to_numpy(), want)) <= 15].sum()) if want is not None else None
        v = {"dips": dips, "shadow": main, "boom_deg": boom, "expected_deg": want, "records_expected": near, "difference_deg": None}
        if main is None:
            v["verdict"] = ("no shadow found" if want is None else "too few records from that side" if near < 6 * MIN_BIN else "no shadow where the boom puts one")
        elif want is None:
            v["verdict"] = "found; no boom direction to set it against"
            v["implied_boom_deg"] = (main["centre_deg"] + 180.0) % 360.0
        else:
            best = min(dips, key=lambda x: abs(circ_diff(x["centre_deg"], want)))
            if abs(circ_diff(best["centre_deg"], want)) <= BOOM_TOL_DEG:       # the dip on the boom's own side is the shadow, even if another is deeper
                v["shadow"] = main = best
            v["difference_deg"] = float(circ_diff(main["centre_deg"], want))
            v["implied_boom_deg"] = (main["centre_deg"] + 180.0) % 360.0
            v["verdict"] = "agrees with the boom" if abs(v["difference_deg"]) <= BOOM_TOL_DEG else "does not fit the boom"
        # what the shadow takes from this cup's mean when nothing stands in for it
        v["mean_loss_pct"] = float((np.concatenate([low[_inside(tab.index.to_numpy(), x["from_deg"], x["to_deg"])] * rec[_inside(tab.index.to_numpy(), x["from_deg"], x["to_deg"])]
                                                    for x in dips]).clip(min=0).sum()) / max(rec.sum(), 1)) if dips else 0.0
        out[k] = v
    shade = {k: np.zeros(len(tab), bool) for k in "ab"}
    for k in "ab":
        for x in out[k]["dips"]:
            shade[k] |= _inside(tab.index.to_numpy(), x["from_deg"], x["to_deg"])
    out["undisturbed"] = ok & ~shade["a"] & ~shade["b"]
    tab["off_smooth_pct"], tab["smooth_pct"] = d, back - np.median(back[ok])
    tab["use"] = np.where(~ok, "too few records", np.where(shade["a"] & ~shade["b"], "b", np.where(shade["b"] & ~shade["a"], "a",
                                                                                                          np.where(shade["a"] & shade["b"], "neither is clear", "either"))))
    return out


def _inside(deg, lo: float, hi: float) -> np.ndarray:
    span = (hi - lo) % 360.0 or 360.0
    return ((np.asarray(deg, dtype=float) - lo) % 360.0) <= span


# ---------- change with time ----------

def _bin_of(wd, n: int) -> np.ndarray:
    """The direction bin of every record, -1 where the direction is not known."""
    d = wd.to_numpy(dtype=float)
    w = 360.0 / n
    return np.where(np.isfinite(d), np.floor((np.nan_to_num(d) % 360.0 + w / 2) / w) % n, -1).astype(int)


def clear_of_mast(wd, shadow: dict | None, n: int) -> np.ndarray:
    """True for the records in which neither cup of the pair stands behind the mast. With no vane: every record."""
    if wd is None or shadow is None:
        return np.ones(n, bool)
    k = _bin_of(wd, len(shadow["table"]))
    return np.where(k >= 0, shadow["undisturbed"][k], False)


def clean_ratio(xa: pd.Series, xb: pd.Series, wd: pd.Series | None, shadow: dict | None, min_ws: float = MIN_WS) -> pd.Series:
    """100 ln(A / B) of every record clear of the mast, with each direction bin's own ratio taken out: a season with other
    winds then moves nothing. The bins' ratios and the weekly levels are found together (_two_way), or a fault that fell in the
    season of one wind would leak into the ratio of that direction."""
    a, b = xa.to_numpy(dtype=float), xb.to_numpy(dtype=float)
    ok = np.isfinite(a) & np.isfinite(b) & clear_of_mast(wd, shadow, len(a))
    ok[ok] = (a[ok] >= min_ws) & (b[ok] >= min_ws)
    r = np.full(len(a), np.nan)
    r[ok] = 100.0 * np.log(a[ok] / b[ok])
    if wd is None or shadow is None or not ok.any():
        return pd.Series(r, index=xa.index)
    k = _bin_of(wd, len(shadow["table"]))[ok]
    week = ((xa.index[ok] - xa.index[0]) // pd.Timedelta(WEEK)).to_numpy()
    r[ok] = r[ok] - _two_way(r[ok], week, k)
    return pd.Series(r, index=xa.index)


def _two_way(v: np.ndarray, week: np.ndarray, k: np.ndarray) -> np.ndarray:
    """The part of v that belongs to its direction bin, when every value is a week's level + a bin's level + noise. Solved for
    all weeks and bins at once, on the medians of the cells, to least absolute distances. A site with one wind in each
    season is held together by the weeks in which both blow."""
    cell = pd.Series(v).groupby([week, k]).agg(["median", "size"])
    cell = cell[cell["size"] >= 3]
    if not len(cell):
        return np.zeros(len(v))
    weeks, iw = np.unique(cell.index.get_level_values(0), return_inverse=True)
    bins, ib = np.unique(cell.index.get_level_values(1), return_inverse=True)
    y, n = cell["median"].to_numpy(), np.sqrt(cell["size"].to_numpy(dtype=float))
    W, B = len(weeks), len(bins)
    w = n.copy()
    sol = np.zeros(W + B)
    for _ in range(25):
        A = np.zeros((W + B, W + B))
        A[np.arange(W), np.arange(W)] = np.bincount(iw, w, W)
        A[W + np.arange(B), W + np.arange(B)] = np.bincount(ib, w, B) + 1e-3 * n.mean()        # the bins lean, very lightly, to nought: it fixes the zero
        A[iw, W + ib] = w
        A[W + ib, iw] = w
        new = np.linalg.solve(A, np.r_[np.bincount(iw, w * y, W), np.bincount(ib, w * y, B)])
        done = np.abs(new - sol).max() < 1e-3
        sol = new
        if done:
            break
        w = n / np.maximum(np.abs(y - sol[iw] - sol[W + ib]), 0.05)
    level = dict(zip(bins, sol[W:]))
    return np.array([level.get(b, np.nan) for b in range(int(k.max()) + 1)])[k]



def weekly_ratio(ratio: pd.Series) -> pd.DataFrame:
    """The clean ratio week by week, in per cent off its own middle. Columns pct, records."""
    g = ratio.resample(WEEK)
    out = pd.DataFrame({"pct": g.median(), "records": g.count()})
    out = out[out["records"] >= MIN_WEEK]
    out["pct"] -= out["pct"].median()
    return out


def _rho(e: np.ndarray) -> float:
    """How much a value follows the one before it (lag-1 autocorrelation), between 0 and 0.9."""
    if len(e) < 6 or not np.var(e) > 0:
        return 0.0
    e = e - e.mean()
    r = float((e[1:] * e[:-1]).sum() / (e ** 2).sum())
    return float(np.clip(r + 1.0 / len(e), 0.0, 0.9))              # small samples read it low


def _snht(y: np.ndarray, edge: int) -> tuple:
    """(statistic, position) of the largest step in each row of y: position k means the step lies before value k."""
    y = np.atleast_2d(y)
    n = y.shape[1]
    s = y.std(axis=1, ddof=1)
    z = (y - y.mean(axis=1, keepdims=True)) / np.where(s > 0, s, 1.0)[:, None]
    c = np.cumsum(z, axis=1)[:, :-1]
    k = np.arange(1, n)
    t = c ** 2 / k + c ** 2 / (n - k)                              # k z1^2 + (n - k) z2^2, with the two sums adding to nothing
    t[:, :edge - 1] = -1
    t[:, n - edge:] = -1
    at = t.argmax(axis=1)
    return t[np.arange(len(t)), at], at + 1


def step_test(y, edge: int = 4, seed: int = 1) -> dict | None:
    """The largest step of a series: where, how big, and how often a series that merely wanders shows one as large."""
    y = np.asarray(y, dtype=float)
    n = len(y)
    if n < 2 * edge or not np.std(y) > 0:
        return None
    t, k = _snht(y, edge)
    k = int(k[0])
    size = float(np.median(y[k:]) - np.median(y[:k]))
    e = np.r_[y[:k] - y[:k].mean(), y[k:] - y[k:].mean()]
    rho = _rho(e)
    rng = np.random.default_rng(seed)
    w = rng.normal(size=(SIMULATIONS, n + 20))
    for i in range(1, n + 20):
        w[:, i] = rho * w[:, i - 1] + np.sqrt(1 - rho ** 2) * w[:, i]
    null, _ = _snht(w[:, 20:], edge)
    return {"at": k, "size": size, "statistic": float(t[0]), "chance": float((1 + (null >= t[0]).sum()) / (SIMULATIONS + 1)), "rho": rho}


def slope(x, y) -> dict:
    """The slope of y on x by the median of all pairwise slopes (Sen 1968), with a 95 % interval from the scatter about
    it, widened for values that follow each other."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    i, j = np.triu_indices(len(x), 1)
    b = float(np.median((y[j] - y[i]) / (x[j] - x[i])))
    e = y - b * x
    e = e - np.median(e)
    rho = _rho(e)
    se = float(np.sqrt((e ** 2).sum() / max(len(x) - 2, 1) / ((x - x.mean()) ** 2).sum()) * np.sqrt((1 + rho) / (1 - rho)))
    return {"slope": b, "low": b - 1.96 * se, "high": b + 1.96 * se, "se": se}


def _bic(rss: float, n: int, p: int) -> float:
    return n * np.log(max(rss, 1e-12) / n) + p * np.log(n)


def _shape(t: np.ndarray, y: np.ndarray, k: int) -> dict:
    """The four descriptions of a series and their criterion: flat, a step before value k, a slope, a slope from some date."""
    n = len(y)
    fits = {"flat": (_bic(((y - y.mean()) ** 2).sum(), n, 1), None)}
    e = np.r_[y[:k] - y[:k].mean(), y[k:] - y[k:].mean()]
    fits["step"] = (_bic((e ** 2).sum(), n, 3), k)
    c = np.polyfit(t, y, 1)
    fits["slope"] = (_bic(((y - np.polyval(c, t)) ** 2).sum(), n, 2), None)
    best = (np.inf, None)
    for h in range(4, n - 6):
        x = np.maximum(t - t[h], 0.0)
        A = np.c_[np.ones(n), x]
        sol, *_ = np.linalg.lstsq(A, y, rcond=None)
        rss = float(((y - A @ sol) ** 2).sum())
        if rss < best[0]:
            best = (rss, h)
    if best[1] is not None:
        fits["late slope"] = (_bic(best[0], n, 3), best[1])
    return fits


def odd_weeks(y: np.ndarray, least: float) -> np.ndarray:
    """Values that stand alone, far from those on either side: a week of ice or of a cable half out, not a step."""
    s = pd.Series(y)
    d = (s - s.rolling(7, center=True, min_periods=4).median()).abs()
    usual = 1.4826 * float(d.median()) if len(d) else 0.0
    return (d > max(8.0 * usual, 3.0 * least)).to_numpy()


def changes(series: pd.Series, min_size: float, unit: str = "%", depth: int = 3) -> dict:
    """What a weekly series did: {"kind": none / steps / gradual, "steps": [{"at", "size", "chance"}], "per_year", "low",
    "high", "from", "total", "weeks"}. Sizes are in the unit of the series."""
    odd = odd_weeks(series.to_numpy(dtype=float), min_size) if len(series) >= MIN_WEEKS else np.zeros(len(series), bool)
    alone = [{"at": a, "size": float(v)} for a, v in series[odd].items()]
    series = series[~odd]
    y, t = series.to_numpy(dtype=float), (series.index - series.index[0]).total_seconds().to_numpy() / 86400.0 / 365.25 if len(series) else np.array([])
    out = {"kind": "none", "steps": [], "odd": alone, "weeks": int(len(y)), "unit": unit, "per_year": None, "low": None, "high": None, "from": None, "total": None,
           "span_days": float((t[-1] - t[0]) * 365.25) if len(t) else 0.0, "noise": _mad(np.diff(y)) / np.sqrt(2) if len(y) > 2 else None}
    if len(y) < MIN_WEEKS:
        out["kind"] = "too short"
        return out
    whole = slope(t, y)
    out.update(per_year=whole["slope"], low=whole["low"], high=whole["high"])
    first = step_test(y)
    if first is None or first["chance"] > CHANCE:
        # nothing that jumps: a slide too gentle for the step test may still stand clear of nothing
        if (whole["low"] > 0 or whole["high"] < 0) and abs(whole["slope"] * (t[-1] - t[0])) >= min_size and abs(whole["slope"]) > 3.0 * whole["se"]:
            out.update(kind="gradual", **{"from": series.index[0], "total": float(whole["slope"] * (t[-1] - t[0]))})
        return out
    fits = _shape(t, y, first["at"])
    kind = min(fits, key=lambda k: fits[k][0])
    if kind in ("slope", "late slope"):
        h = fits[kind][1] or 0
        part = slope(t[h:], y[h:]) if len(y) - h >= 6 else whole
        total = float(np.median(y[-4:]) - np.median(y[:h] if h >= 4 else y[:4]))
        if abs(total) >= min_size:
            out.update(kind="gradual", per_year=part["slope"], low=part["low"], high=part["high"], total=total, **{"from": series.index[h]})
        return out

    def split(a: int, b: int, level: int) -> list:
        s = step_test(y[a:b])
        if s is None or s["chance"] > CHANCE or abs(s["size"]) < min_size or level == 0:
            return []
        k = a + s["at"]
        return split(a, k, level - 1) + [k] + split(k, b, level - 1)

    cuts = split(0, len(y), depth)
    edges = [0] + cuts + [len(y)]
    level = [float(np.median(y[a:b])) for a, b in zip(edges[:-1], edges[1:])]
    for i, k in enumerate(cuts):
        size = level[i + 1] - level[i]
        if abs(size) >= min_size:
            s = step_test(y[edges[i]:edges[i + 2]])
            out["steps"].append({"at": series.index[k], "after": series.index[k - 1], "size": float(size), "chance": s["chance"] if s else None})
    if out["steps"]:
        out["kind"] = "steps"
        out["total"] = float(level[-1] - level[0])
    return out


def exact_time(ratio: pd.Series, at: pd.Timestamp) -> pd.Timestamp:
    """A weekly step brought to the day: the split of the daily medians round it that leaves the least scatter."""
    g = ratio.loc[at - pd.Timedelta(days=28):at + pd.Timedelta(days=28)].dropna().resample("D")
    day = g.median()[g.count() >= 10].dropna()
    if len(day) < 10:
        return at
    y = day.to_numpy()
    cost = [np.abs(y[:k] - np.median(y[:k])).sum() + np.abs(y[k:] - np.median(y[k:])).sum() if 3 <= k <= len(y) - 3 else np.inf for k in range(len(y))]
    return day.index[int(np.argmin(cost))]


# ---------- which of the two ----------

def _against_thirds(xa: pd.Series, xb: pd.Series, thirds: list, clear: np.ndarray, wd) -> tuple | None:
    """(weekly A, weekly B, names): each cup, in per cent, off what the cups at other heights say the pair should read. One
    cup below cannot say it well, because the shear comes and goes. Two can, since their own ratio carries the shear. The
    rule is learned from the mast's records by least squares: ln(speed) of the pair on ln(speed) of the others, with a level
    for every 10 degrees of direction. The same rule serves both cups, so it cannot favour one."""
    both = clear & xa.notna().to_numpy() & xb.notna().to_numpy()
    use = [(lab, c) for lab, c in thirds if (both & c.notna().to_numpy()).sum() >= 0.6 * max(both.sum(), 1)]
    if not use:
        return None
    M = np.column_stack([xa.to_numpy(dtype=float), xb.to_numpy(dtype=float)] + [c.to_numpy(dtype=float) for _, c in use])
    ok = both & np.isfinite(M).all(axis=1)
    ok[ok] = (M[ok] >= MIN_WS).all(axis=1)
    if ok.sum() < 2000:
        return None
    L = 100.0 * np.log(M[ok])
    y, X = L[:, :2].mean(axis=1), L[:, 2:]
    k = _bin_of(wd, 36)[ok] if wd is not None else np.zeros(int(ok.sum()), int)
    G = pd.DataFrame(np.column_stack([y, X])).groupby(k)
    mean = G.transform("mean").to_numpy()
    beta, *_ = np.linalg.lstsq(X - mean[:, 1:], y - mean[:, 0], rcond=None)
    ref = mean[:, 0] + (X - mean[:, 1:]) @ beta
    idx = xa.index[ok]
    out = []
    for i in (0, 1):
        g = pd.Series(L[:, i] - ref, index=idx).resample(WEEK)
        out.append(g.median()[g.count() >= MIN_WEEK // 2])
    j = pd.concat(out, axis=1, join="inner").dropna()
    return j.iloc[:, 0], j.iloc[:, 1], [lab for lab, _ in use]


def who_changed(xa: pd.Series, xb: pd.Series, thirds: list, change: dict, wd=None, shadow=None, weeks: int = 6) -> dict:
    """Which of two cups changed, by the cups at other heights: {"who": "a", "b" or None, "odds", "by"}.

    If A changed, B kept to what the others say it should read, and the other way round. What the others say wanders a
    little too, so the two readings are weighed against how much they move together at other times. thirds: [(label, series)]."""
    step = change["kind"] == "step"
    none = {"who": None, "odds": None, "by": [], "a_moved": None, "b_moved": None,
            "why": "no third cup measured beside them long enough on both sides of the change" if step else
                   "a third cup measured beside them for a year or more is needed to tell wear from season"}
    got = _against_thirds(xa, xb, thirds, clear_of_mast(wd, shadow, len(xa)), wd)
    if got is None or len(got[0]) < 6:
        return none
    a, b, used = got
    m = ((a + b) / 2).to_numpy()
    if step:
        t = change["at"]
        pre, post = (a.index < t) & (a.index >= t - pd.Timedelta(weeks=weeks)), (a.index >= t) & (a.index < t + pd.Timedelta(weeks=weeks))
        w = int(min(pre.sum(), post.sum()))
        if w < 3:
            return none
        da, db = float(a[post].median() - a[pre].median()), float(b[post].median() - b[pre].median())
        pos = int(np.searchsorted(a.index, t))
        other = [np.median(m[i:i + w]) - np.median(m[i - w:i]) for i in range(w, len(m) - w + 1) if abs(i - pos) >= w]
        if len(other) < 3:
            return none
        s = float(np.sqrt(np.mean(np.square(other))))              # how much such a difference moves where nothing happened
    else:
        tt = (a.index - a.index[0]).total_seconds().to_numpy() / 86400.0 / 365.25
        if tt[-1] < 1.0:                                           # less than a year: the season and the wear cannot be told apart
            return none
        H = np.c_[np.cos(2 * np.pi * tt), np.sin(2 * np.pi * tt), np.ones(len(tt)), tt]
        fit = lambda v: np.linalg.lstsq(H, v, rcond=None)[0]       # noqa: E731
        da, db = float(fit(a.to_numpy())[3]), float(fit(b.to_numpy())[3])
        e = m - H @ fit(m)
        rho = _rho(e)
        s = float(np.sqrt(np.linalg.inv(H.T @ H)[3, 3] * (e ** 2).sum() / max(len(e) - 4, 1) * (1 + rho) / (1 - rho)))
    s = max(s, 0.05)
    lr = float(np.clip((da * da - db * db) / (2 * s * s), -50, 50))
    odds = float(np.exp(abs(lr)))
    who = ("a" if lr > 0 else "b") if odds >= ODDS else None
    return {"who": who, "odds": odds, "by": used, "a_moved": da, "b_moved": db, "usual_move": s,
            "why": "" if who else "against the cups at other heights both moved, by amounts their own ups and downs could explain"}


# ---------- light winds and friction ----------

def light_wind(xa: pd.Series, xb: pd.Series, wd=None, shadow=None) -> dict | None:
    """Two cups in light wind: a straight line between them over 4 to 16 m/s, how far each lies off it at 1 to 3 m/s,
    and how often one stands still while the other turns."""
    clear = clear_of_mast(wd, shadow, len(xa))
    a, b = xa.to_numpy(dtype=float), xb.to_numpy(dtype=float)
    ok = clear & np.isfinite(a) & np.isfinite(b)
    m = (a + b) / 2
    hi, lo = ok & (m >= MIN_WS) & (m <= 16), ok & (m >= LOW_WS[0]) & (m <= LOW_WS[1])
    if hi.sum() < 500 or lo.sum() < 200:
        return None
    x, y = b[hi], a[hi]
    cov = np.cov(x, y)
    d = cov[1, 1] - cov[0, 0]                                      # both cups carry the same noise: the line of least squares across, not up
    s = float((d + np.sqrt(d * d + 4 * cov[0, 1] ** 2)) / (2 * cov[0, 1]))
    o = float(y.mean() - s * x.mean())
    r = float(np.median(y / x))
    off = a[lo] - r * b[lo]
    fa, fb = (float(np.nanpercentile(v[ok], 0.1)) for v in (a, b))  # what a cup reads when it stands still: its offset, or 0
    stands = lambda u, f, w: float(100.0 * np.mean(u[(w >= 1.5) & (w <= 3.0) & ok] <= f + 0.1)) if ((w >= 1.5) & (w <= 3.0) & ok).sum() else np.nan   # noqa: E731
    t = pd.Series(np.where(lo, a - r * b, np.nan), index=xa.index).resample("30D")
    month = t.median()[t.count() >= 60]
    return {"slope": s, "offset_ms": o, "ratio": r, "low_wind_difference_ms": float(np.median(off)), "records_low": int(lo.sum()),
            "stands_still_a_pct": stands(a, fa, b), "stands_still_b_pct": stands(b, fb, a), "monthly": month}


# ---------- vanes ----------

def vane_difference(da: pd.Series, db: pd.Series, ws: pd.Series | None = None) -> pd.DataFrame:
    """Vane A less vane B, week by week (circular median), with the wind at 4 m/s or more. Columns deg, records."""
    ok = (da.notna() & db.notna()).to_numpy() & ((ws >= MIN_WS).to_numpy() if ws is not None else True)
    d = pd.Series(np.where(ok, circ_diff(da, db), np.nan), index=da.index)
    ref = circ_median(d)
    e = pd.Series(circ_diff(d, ref), index=d.index).where(d.notna())       # round its own middle, so that 180 does not split it
    g = e.resample(WEEK)
    out = pd.DataFrame({"deg": g.median(), "records": g.count()})
    out = out[out["records"] >= MIN_WEEK]
    out.attrs["offset"] = float(circ_diff(ref, 0.0))
    out.attrs["spread"] = float(e.dropna().quantile(0.75) - e.dropna().quantile(0.25)) if e.notna().any() else np.nan
    return out


def shadow_turn(xa: pd.Series, xb: pd.Series, wd: pd.Series, at: pd.Timestamp) -> dict | None:
    """How far the mast's shadow moved in a vane's readings between the time before `at` and after it, in degrees. The
    mast and its booms do not turn: if the shadow did, the vane did (+: the vane reads higher after). The two curves of
    the cup ratio against direction are laid over each other."""
    curves = []
    for part in (wd.index < at, wd.index >= at):
        tab = ratio_by_direction(xa[part], xb[part], wd[part])
        ok = (tab["records"] >= MIN_BIN).to_numpy()
        if ok.sum() < 36:
            return None
        y = 100.0 * np.log(tab["ratio"].to_numpy(dtype=float))
        curves.append((y - np.median(y[ok]), ok))
    (y0, k0), (y1, k1) = curves
    deg = np.arange(360.0)
    centres = np.arange(len(y0)) * BIN_DEG

    def dense(y, k):
        c = centres[k]
        return np.interp(deg, np.r_[c - 360, c, c + 360], np.tile(y[k], 3))
    f0, f1 = dense(y0, k0), dense(y1, k1)
    if min(np.ptp(f0), np.ptp(f1)) < 1.5 * SHADOW_PCT:             # nothing in the curves to line up
        return None
    shifts = np.arange(-90, 91)
    cost = np.array([np.mean((np.roll(f0, s) - f1) ** 2) for s in shifts])
    s = int(shifts[cost.argmin()])
    return {"turn_deg": float(s), "fit": float(1.0 - cost.min() / max(np.var(f1), 1e-9)), "better_than_none": float(1.0 - cost.min() / max(cost[90], 1e-9))}


def direction_gaps(d: pd.Series, ws: pd.Series | None = None, width: float = 4.0) -> list:
    """Directions a vane hardly ever gives although it gives those beside them (a dead band, or a worn track), and
    directions it gives far too often (a vane that sticks): [{"from_deg", "to_deg", "records", "expected", "kind"}].
    A gap must stand in both halves of the record: a wind that never blew from there in one season is not a fault."""
    x = d.where(ws >= MIN_WS) if ws is not None else d
    x = x.dropna().to_numpy() % 360.0
    n = int(360 / width)
    if len(x) < 100 * n:
        return []
    side = [k for k in range(-6, 7) if abs(k) >= 2]
    parts = []
    for y in (x, x[:len(x) // 2], x[len(x) // 2:]):
        h = np.bincount((y // width).astype(int) % n, minlength=n).astype(float)
        near = np.array([[h[(i + k) % n] for k in side] for i in range(n)])
        parts.append((h, np.median(near, axis=1), near))
    (h, want, near), halves = parts[0], parts[1:]
    out = []
    for i in range(n):
        kind = None
        if want[i] >= 150 and h[i] < 0.2 * want[i] and (near[i] >= 0.4 * want[i]).mean() > 0.7 and all(w[i] >= 50 and g[i] < 0.25 * w[i] for g, w, _ in halves):
            kind = "gap"
        elif h[i] > 4.0 * want[i] + 100 and h[i] > 0.01 * len(x):
            kind = "pile"
        if kind and out and out[-1]["kind"] == kind and out[-1]["to_deg"] == i * width:                # neighbours are one gap
            out[-1].update(to_deg=(i + 1) * width, records=out[-1]["records"] + int(h[i]), expected=out[-1]["expected"] + int(want[i]))
        elif kind:
            out.append({"from_deg": i * width, "to_deg": (i + 1) * width, "records": int(h[i]), "expected": int(want[i]), "kind": kind})
    if len(out) > 1 and out[0]["from_deg"] == 0 and out[-1]["to_deg"] == 360 and out[0]["kind"] == out[-1]["kind"]:      # one gap across north
        last = out.pop()
        out[0].update(from_deg=last["from_deg"], records=out[0]["records"] + last["records"], expected=out[0]["expected"] + last["expected"])
    return out


# ---------- the record itself ----------

def spells(bad: pd.Series) -> list:
    """[(start, end, records)] of each run of True."""
    m = bad.to_numpy(dtype=bool)
    e = np.flatnonzero(np.diff(np.r_[0, m.astype(np.int8), 0]))
    return [(bad.index[a], bad.index[b - 1], int(b - a)) for a, b in zip(e[::2], e[1::2])]


def dropouts(x: pd.Series, everyone_missing: pd.Series) -> dict:
    """Records a sensor alone lost (others logged): how many spells, how long, how much of it in short ones, and whether
    they fall by night, which points to the power supply."""
    lost = x.isna() & ~everyone_missing
    s = spells(lost)
    n = int(lost.sum())
    night = float(np.isin(x.index[lost.to_numpy()].hour, (20, 21, 22, 23, 0, 1, 2, 3, 4, 5)).mean()) if n else 0.0
    return {"records": n, "spells": len(s), "longest": max((k[2] for k in s), default=0), "in_short_spells": sum(k[2] for k in s if k[2] <= 6),
            "at_night": night, "worst": max(s, key=lambda k: k[2]) if s else None}


def repeats(frame: pd.DataFrame, min_run: int = 3) -> dict:
    """Whole records that repeat the one before them in every sensor and statistic: a logger or a file that copied itself.
    Rows with fewer than three values, or in which nothing varies, are not judged."""
    v = frame.to_numpy(dtype=float)
    same = np.zeros(len(v), bool)
    if len(v) > 1:
        a, b = v[1:], v[:-1]
        both = np.isfinite(a) & np.isfinite(b)
        eq = (a == b) | (np.isnan(a) & np.isnan(b))
        same[1:] = eq.all(axis=1) & (both.sum(axis=1) >= 3)
    runs = [s for s in spells(pd.Series(same, index=frame.index)) if s[2] >= min_run - 1]
    return {"records": int(sum(r[2] for r in runs)), "spells": runs}


def copied_blocks(x: pd.Series, block: int = 36) -> list:
    """Stretches of six hours or more that stand twice in the record, value for value: [(first, second, records)]. A file
    imported twice with other times, or a gap someone filled. Judged on one cup's averages."""
    v = x.to_numpy(dtype=float)
    n = len(v)
    if n < 2 * block:
        return []
    ok = np.isfinite(v)
    q = np.where(ok, np.round(v * 1000), 0).astype(np.int64)
    marks: dict = {}                                               # the first four values of every sixth-hour block -> where it starts
    for s in range(0, n - block + 1, block):
        if ok[s:s + block].all() and len(np.unique(q[s:s + block])) >= block // 2:
            marks.setdefault(tuple(q[s:s + 4]), []).append(s)
    firsts = np.array(sorted({k[0] for k in marks}), dtype=np.int64)
    out, done = [], 0
    for i in np.flatnonzero(np.isin(q, firsts) & ok) if len(firsts) else []:
        if i < done or i + 4 > n:
            continue
        for s in marks.get(tuple(q[i:i + 4]), ()):
            if s + block > i:
                continue
            m = 0
            while i + m < n and s + m < i and ok[i + m] and ok[s + m] and q[i + m] == q[s + m]:
                m += 1
            back = 0
            while s - back > 0 and i - back - 1 > s + m and ok[i - back - 1] and ok[s - back - 1] and q[i - back - 1] == q[s - back - 1]:
                back += 1
            if m >= block:
                out.append((x.index[s - back], x.index[i - back], int(m + back)))
                done = i + m
                break
    return out


def equation_of_time_h(day_of_year) -> np.ndarray:
    """Hours the sun is ahead of the mean clock (Spencer 1971's form, good to about half a minute)."""
    g = 2 * np.pi * (np.asarray(day_of_year, dtype=float) - 1) / 365.0
    return (229.18 / 60.0) * (0.000075 + 0.001868 * np.cos(g) - 0.032077 * np.sin(g) - 0.014615 * np.cos(2 * g) - 0.040849 * np.sin(2 * g))


def warm_hour(t: pd.Series, days: int = 14) -> pd.Series:
    """The logger hour at which the daily wave of temperature peaks (its first harmonic), over stretches of `days`."""
    h = t.index.hour.to_numpy() + t.index.minute.to_numpy() / 60.0
    out = {}
    for p, g in t.groupby(pd.Grouper(freq=f"{days}D")):
        ok = g.notna()
        hh = h[t.index.get_indexer(g.index[ok])] if ok.any() else np.array([])
        if ok.sum() < 0.5 * days * 144 or len(np.unique(hh.astype(int))) < 24:
            continue
        # the mean of each hour first, so that a gap in part of the day does not lean on the fit
        m = pd.Series(g[ok].to_numpy()).groupby(hh.astype(int)).mean()
        a = 2 * np.pi * (m.index.to_numpy() + 0.42) / 24.0         # stamps of an hour, 00 to 50, have their middle at 25 minutes
        c, s = (m.to_numpy() * np.cos(a)).sum() / 12.0, (m.to_numpy() * np.sin(a)).sum() / 12.0
        if np.hypot(c, s) < 1.0:                                   # under 1 degree the wave is too flat to read a clock from
            continue
        out[p] = float((np.degrees(np.arctan2(s, c)) / 15.0) % 24.0)
    return pd.Series(out, dtype=float)


def tide_hour(p: pd.Series, days: int = 14) -> pd.Series:
    """The logger hour, 0 to 12, at which the twice-daily wave of air pressure peaks, over stretches of `days`. The sun drives
    this wave through the whole atmosphere, so weather hardly moves it: in low latitudes it is the best clock on a mast."""
    h = p.index.hour.to_numpy() + p.index.minute.to_numpy() / 60.0
    out = {}
    for t, g in p.groupby(pd.Grouper(freq=f"{days}D")):
        ok = g.notna().to_numpy()
        if ok.sum() < 0.5 * days * 144:
            continue
        at = p.index.get_indexer(g.index[ok])
        x = g[ok] - g[ok].groupby(g.index[ok].floor("D")).transform("mean")               # each day about its own mean: the weather goes
        m = pd.Series(x.to_numpy()).groupby(h[at].astype(int)).mean()
        if len(m) < 24:
            continue
        a = 2 * np.pi * (m.index.to_numpy() + 0.42) / 12.0
        c, s = (m.to_numpy() * np.cos(a)).sum() / 12.0, (m.to_numpy() * np.sin(a)).sum() / 12.0
        if np.hypot(c, s) >= MIN_TIDE_HPA:
            out[t] = float((np.degrees(np.arctan2(s, c)) / 30.0) % 12.0)
    return pd.Series(out, dtype=float)


def _circ_mean(v, period: float) -> float:
    a = np.asarray(v, dtype=float) * 2 * np.pi / period
    return float((np.arctan2(np.sin(a).mean(), np.cos(a).mean()) * period / 2 / np.pi) % period)


def clock_check(t: pd.Series | None, lon: float | None, utc_offset_h: float | None, p: pd.Series | None = None) -> dict:
    """The logger's clock against the sun: by the pressure tide where there is a barometer (good to an hour), else by the
    warmest time of day (good to about two and a half). "parts": the clock of each stretch, when it was changed."""
    out = {"warmest_logger_hour": None, "tide_logger_hour": None, "by": None, "steps": [], "parts": [], "suggested_utc_offset_h": None, "difference_h": None,
           "verdict": "too little temperature or pressure data to check the clock"}
    warm = warm_hour(t) if t is not None else pd.Series(dtype=float)
    tide = tide_hour(p) if p is not None else pd.Series(dtype=float)
    if len(warm) >= 3:
        out["warmest_logger_hour"] = _circ_mean(warm, 24.0)
    if len(tide) >= 3:
        out["tide_logger_hour"] = _circ_mean(tide, 12.0)
    jumps = pd.Series(((warm - out["warmest_logger_hour"] + 12) % 24 - 12).to_numpy(), index=warm.index) if len(warm) >= MIN_WEEKS else pd.Series(dtype=float)
    outlived = len(tide) >= 3 and len(warm) >= len(tide) + 4 and changes(jumps, CLOCK_TOL_H, "h")["steps"]          # the barometer stopped, and the clock jumped after it had
    if len(tide) >= 3 and not (outlived and max(s["at"] for s in outlived) > tide.index[-1]):
        w, period, usual, tol, least, by = tide, 12.0, TIDE_LST, TIDE_TOL_H, 0.75, "tide"
    elif len(warm) >= 3:
        w, period, usual, tol, least, by = warm, 24.0, WARMEST_LST, CLOCK_TOL_H, CLOCK_TOL_H, "temperature"
    else:
        return out
    out["by"] = by
    eot = pd.Series(equation_of_time_h(w.index.dayofyear), index=w.index)
    sun = w + eot                                                  # hours against the true sun: its own yearly wander taken out
    mid = _circ_mean(sun, period)
    rel = pd.Series(((sun - mid + period / 2) % period - period / 2).to_numpy(), index=w.index)
    ch = changes(rel, least, "h") if len(rel) >= MIN_WEEKS else {"steps": []}
    out["steps"] = ch["steps"]
    edges = [w.index[0]] + [s["at"] for s in ch["steps"]] + [w.index[-1] + pd.Timedelta(days=14)]
    how = "by the twice-daily wave of air pressure" if by == "tide" else "by the warmest time of day"

    def offset(hours) -> float:
        """The UTC offset that puts the peak where the sun puts it; of two answers 12 h apart, the one the temperature sides with."""
        u = _circ_mean(hours, period) - usual + lon / 15.0
        u = (u + period / 2) % period - period / 2
        if period == 12.0:
            near = None
            if out["warmest_logger_hour"] is not None:
                seen = warm.reindex(hours.index).dropna()
                near = _circ_mean(seen if len(seen) else warm, 24.0) - WARMEST_LST + lon / 15.0
            elif utc_offset_h is not None:
                near = utc_offset_h
            if near is not None and abs((u - near + 12) % 24 - 12) > 6:
                u += 12.0
        return float((u + 12) % 24 - 12)
    if lon is None:
        out["verdict"] = (f"{'the pressure tide peaks' if by == 'tide' else 'it is warmest'} at {_circ_mean(w, period):.1f} h by the logger's clock; "
                          "without the mast's longitude the time zone cannot be checked")
        return out
    for a, b in zip(edges[:-1], edges[1:]):
        part = sun[(sun.index >= a) & (sun.index < b)]
        if len(part):
            out["parts"].append({"from": a, "to": b, "utc_offset_h": offset(part)})
    if ch["steps"]:
        out["verdict"] = (f"{how} it was changed: " + "; then ".join(f"about UTC{x['utc_offset_h']:+.0f} from {x['from']:%d %b %Y}" for x in out["parts"]))
        return out
    u = offset(sun)
    out["suggested_utc_offset_h"] = u
    if utc_offset_h is None:
        out["verdict"] = f"{how} it runs about UTC{u:+.0f} (the files do not say; good to {'an hour' if by == 'tide' else 'two or three hours'})"
        return out
    off = float((u - utc_offset_h + 12) % 24 - 12)
    out["difference_h"] = off
    out["verdict"] = (f"{how} it agrees with UTC{utc_offset_h:+g}, which the files give" if abs(off) <= tol else
                      f"{how} it does not fit UTC{utc_offset_h:+g}, which the files give: it seems about {abs(off):.0f} h {'ahead of' if off > 0 else 'behind'} that")
    return out


# ---------- everything at once ----------

def health(m) -> dict:
    """The whole look at one mast (mastdata.Mast): {"pairs", "heights", "vanes", "single_vanes", "records", "clock",
    "findings": [{"level", "what", "text", "do"}], "draft": [rows for exclusions.draft]}."""
    ds, q = m.ds, m.qc
    cups, vanes = m.cups(), m.vanes()
    data = ds.data
    F, draft = [], []
    say = lambda level, what, text, do="": F.append({"level": level, "what": what, "text": text, "do": do})      # noqa: E731
    by_h: dict = {}
    for s in cups:
        by_h.setdefault(round(s.height, 1), []).append(s)
    last = data.index[-1]
    pairs = []
    for h in sorted(by_h, reverse=True):
        group = sorted(by_h[h], key=lambda s: -int(q["valid"][s.label].sum()))
        wd = direction_series(data, q["valid"], h, vanes)
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                a, b = group[i], group[j]
                xa, xb = m.series(a), m.series(b)
                if int((xa.notna() & xb.notna()).sum()) < 1000:
                    continue
                sh = tower_shadow(xa, xb, wd, m.booms.get(a.label), m.booms.get(b.label)) if wd is not None else None
                ratio = clean_ratio(xa, xb, wd, sh)
                week = weekly_ratio(ratio)
                ch = changes(week["pct"], MIN_STEP_PCT)
                thirds = [(c.label, m.series(c)) for c in cups if c.height != h and max(c.height, h) / min(c.height, h) >= 1.1]
                rec = {"height_m": h, "a": a.label, "b": b.label, "shadow": sh, "week": week, "change": ch, "who": [], "light": light_wind(xa, xb, wd, sh)}
                _say_shadow(say, rec)
                _say_change(say, draft, rec, ratio, xa, xb, wd, sh, thirds, last)
                _say_light(say, rec)
                pairs.append(rec)
    heights = _between_heights(m, by_h, vanes, say)
    vane_rows = _vanes(m, cups, vanes, pairs, say, draft, last)
    records = _records(m, say, draft)
    temps = sorted((s for s in m.of_kind("temperature") if s.height), key=lambda s: s.height)
    baro = m.of_kind("pressure")
    p = None if not baro else m.series(baro[0]) * (10.0 if baro[0].units.lower() == "kpa" else 1.0)
    clock = clock_check(m.series(temps[0]) if temps else None, m.lon, m.utc_offset_h, p)
    if clock["steps"]:
        for s in clock["steps"]:
            say("look", "Clock", f"The logger's clock moved by {-s['size']:+.1f} h against the sun about {s['at'] + pd.Timedelta(days=7):%d %b %Y}, "
                f"{'by the twice-daily wave of air pressure' if clock['by'] == 'tide' else 'by the warmest time of day'}."
                + (f" The clock {clock['verdict'].split('it ', 1)[1]}." if clock["parts"] else ""),
                "Correct the clock of one part in the mast data settings before anything is compared by the hour. Check the day in the site log.")
    elif "does not fit" in clock["verdict"]:
        say("look", "Clock", f"The logger's clock: {clock['verdict']}.",
            "Check the time zone set in the logger. A reanalysis or a neighbour's records would be compared at the wrong hours.")
    if not any(f["level"] == "look" for f in F):
        say("info", "Summary", "No fault was found that these comparisons can find. That is not proof that there is none: a fault both cups share, "
            "such as a wrong certificate, shows in no ratio.")
    order = {"look": 0, "advice": 1, "info": 2}
    F.sort(key=lambda f: order[f["level"]])
    return {"pairs": pairs, "heights": heights, "vanes": vane_rows, "records": records, "clock": clock, "findings": F, "draft": draft}


def _say_shadow(say, rec) -> None:
    sh = rec["shadow"]
    if sh is None:
        say("info", rec["a"], f"{rec['a']} and {rec['b']}: too little direction data to look for the mast's shadow.")
        return
    for k, me, other in (("a", rec["a"], rec["b"]), ("b", rec["b"], rec["a"])):
        v, d = sh[k], sh[k]["shadow"]
        if d is None:
            if v["verdict"].startswith("no shadow where"):
                say("look", me, f"{me}: its boom puts it in the mast's shadow with wind from {v['expected_deg']:.0f} deg, yet it reads no lower than {other} there, "
                    f"over {v['records_expected']:,} records.", "Check the boom direction, the vane's north and how the cup is mounted.")
            continue
        base = (f"{me} reads up to {d['depth_pct']:.0f} % low with wind from {span_text(d['from_deg'], d['to_deg'])} (deepest near {d['centre_deg']:.0f} deg): "
                f"it stands behind the mast there.")
        if v["verdict"] == "does not fit the boom" and abs(v["difference_deg"]) >= 160:
            say("look", me, base + f" That is the side its boom points to ({v['boom_deg']:.0f} deg), not the side opposite.",
                "The boom may have been written as the direction from the cup to the mast, the two cups may be swapped, or the vane may be half a turn out. The site photographs tell.")
        elif v["verdict"] == "does not fit the boom":
            say("look", me, base + f" Its boom, at {v['boom_deg']:.0f} deg, would put the shadow at {v['expected_deg']:.0f} deg, {abs(v['difference_deg']):.0f} deg away.",
                "Check the vane's north mark and the boom direction: one of the two is wrong.")
        else:
            say("advice", me, base + (" The boom direction agrees." if v["verdict"].startswith("agrees") else f" So its boom points to about {v['implied_boom_deg']:.0f} deg."),
                f"Use {other} in that sector. The mast analysis already takes, in each direction, the cup that reads higher."
                + (f" Alone, {me} would give a mean {v['mean_loss_pct']:.1f} % too low." if v["mean_loss_pct"] >= 0.05 else ""))
    if sh["swing_pct"] >= 1.0:
        say("info", rec["a"], f"{rec['a']} and {rec['b']}: outside the shadow their ratio still swings by {sh['swing_pct']:.1f} % either way as the wind goes round. The cup that has the mast "
            "behind it is slowed a little, and longer booms are the only cure. It is a fair measure of what the mounting costs in accuracy.")
    da, db = sh["a"]["difference_deg"], sh["b"]["difference_deg"]
    if da is not None and db is not None and min(abs(da), abs(db)) > BOOM_TOL_DEG and abs(circ_diff(da, db)) < BOOM_TOL_DEG:
        say("look", "Vane north", f"Both shadows at {rec['height_m']:g} m lie {(da + db) / 2:+.0f} deg from where the booms put them. One turn shared by both cups points to "
            "the vane's north mark, not to the booms.", "Check the vane's north against the site record.")


def _say_change(say, draft, rec, ratio, xa, xb, wd, sh, thirds, last) -> None:
    ch, a, b = rec["change"], rec["a"], rec["b"]
    if ch["kind"] == "too short":
        say("info", a, f"{a} and {b}: {ch['weeks']} usable weeks together, too few to look for a change.")
        return
    if ch["odd"]:
        w = max(ch["odd"], key=lambda o: abs(o["size"]))
        say("look", f"{a} or {b}", f"{a} and {b} part for {len(ch['odd'])} week{'s' if len(ch['odd']) != 1 else ''} standing alone, most from {w['at']:%d %b %Y} ({w['size']:+.0f} %).",
            "Ice, a bird or a loose cable does this. Look at the records of that week.")
    if ch["kind"] == "none":
        say("info", a, f"{a} and {b} kept their ratio over {ch['weeks']} weeks: no step or slide of {MIN_STEP_PCT:g} % or more. The slope is "
            f"{ch['per_year']:+.2f} % a year ({ch['low']:+.2f} to {ch['high']:+.2f}).")
        return
    if ch["kind"] == "steps":
        for i, s in enumerate(ch["steps"]):
            s["at"] = exact_time(ratio, s["at"])
            until = ch["steps"][i + 1]["at"] if i + 1 < len(ch["steps"]) else None
            w = who_changed(xa, xb, thirds, {"kind": "step", "at": s["at"]}, wd, sh)
            rec["who"].append(w)
            text = (f"{a} against {b}: a step of {s['size']:+.1f} % at {rec['height_m']:g} m about {s['at']:%d %b %Y} (a series with no step shows one as large in "
                    f"{100 * (s['chance'] or 0):.1f} % of cases). A jump like this is a swap, a knock, a new slope in the logger or a lost cup, not wear.")
            _name_it(say, draft, rec, w, text, s["at"], until or last, s["size"], "step")
        return
    w = who_changed(xa, xb, thirds, {"kind": "slope"}, wd, sh)
    rec["who"].append(w)
    text = (f"{a} against {b}: a slow slide of {ch['total']:+.1f} % at {rec['height_m']:g} m from about {ch['from']:%b %Y}, {ch['per_year']:+.2f} % a year "
            f"({ch['low']:+.2f} to {ch['high']:+.2f}). A slide, with no jump in it, is how a worn bearing shows.")
    if ch["span_days"] < 365:
        text += " Under a year of records, a season can look the same."
    _name_it(say, draft, rec, w, text, ch["from"], last, ch["total"], "slide")


def _name_it(say, draft, rec, w, text, start, end, size, kind) -> None:
    a, b = rec["a"], rec["b"]
    if w["who"]:
        bad, good, moved, kept = (a, b, w["a_moved"], w["b_moved"]) if w["who"] == "a" else (b, a, w["b_moved"], w["a_moved"])
        unit = "%" if kind == "step" else "% a year"
        text += (f" It is {bad} that changed: against {', '.join(w['by'])} it moved {moved:+.1f} {unit} and {good} {kept:+.1f} {unit} "
                 f"(at least {min(w['odds'], 1000):.0f} to 1).")
        sh, k = rec["shadow"], "b" if w["who"] == "a" else "a"
        dark = sh[k]["shadow"] if sh else None
        share = 100.0 * dark["records"] / max(int(sh["table"]["records"].sum()), 1) if dark else 0.0
        say("look", bad, text, f"Look at the site log round that date. Until it is explained, use {good} from then on, or up to then if the change was a repair. "
            "The draft file holds a line for it." + (f" {good} then stands in its own shadow with nothing to stand in for it, {span_text(dark['from_deg'], dark['to_deg'])}, "
                                                     f"in {share:.0f} % of the records: the mean will read a little low." if share >= 1 else ""))
        line = {"from": f"{start:%Y-%m-%d %H:%M}", "to": f"{end:%Y-%m-%d %H:%M}", "sensor": bad,
                "reason": f"A {kind} of {abs(size):.1f} % against {good} from about {start:%d %b %Y}; {' and '.join(w['by'])} side{'s' if len(w['by']) == 1 else ''} with {good}"}
        draft.append({**line, "action": "use other cup"})
        if kind == "step":                                       # the ratio before the step, restored: right when a slope was changed, wrong when a cup broke
            draft.append({**line, "action": "scale", "factor": f"{np.exp((-size if w['who'] == 'a' else size) / 100.0):.4f}", "instead": True})
    else:
        say("look", f"{a} or {b}", text + f" Which of the two changed cannot be told: {w['why']}.",
            "Look at the site log and the certificates. No line was drafted, because the records do not say which cup to leave out.")


def _say_light(say, rec) -> None:
    lw = rec["light"]
    if not lw:
        return
    a, b, d = rec["a"], rec["b"], lw["low_wind_difference_ms"]
    lw["change"] = changes(lw["monthly"], 0.05, "m/s") if len(lw["monthly"]) >= MIN_WEEKS else None
    slow, other = (a, b) if d < 0 else (b, a)
    if abs(d) >= 0.1:
        say("advice", slow, f"{slow} reads {abs(d):.2f} m/s less than {other} in light wind ({LOW_WS[0]:g} to {LOW_WS[1]:g} m/s), beyond what their ratio in stronger wind explains. "
            "Friction in the bearing, or a wrong offset in the logger, does this.", "Compare the offset in the logger with the certificate. If it is right, have the bearing checked.")
    for me, v, o in ((a, lw["stands_still_a_pct"], lw["stands_still_b_pct"]), (b, lw["stands_still_b_pct"], lw["stands_still_a_pct"])):
        if np.isfinite(v) and v >= 5.0 and v > 3.0 * max(o, 0.5):
            say("look", me, f"{me} stands still in {v:.0f} % of the records in which its companion turns at 1.5 to 3 m/s: it starts late.", "A stiff bearing or ice does this. Have it checked.")
    c = lw["change"]
    if c and c["kind"] in ("gradual", "steps") and c["total"] is not None and abs(c["total"]) >= 0.1:
        slow = a if c["total"] < 0 else b
        say("look", slow, f"In light wind {slow} lost {abs(c['total']):.2f} m/s against its companion over the record. Friction shows there first.", "Have the bearing checked at the next visit.")


def _between_heights(m, by_h, vanes, say) -> list:
    """Cups at neighbouring heights, for masts with one cup a height. The shear moves this ratio with the seasons, so only large steps are named."""
    out = []
    hs = sorted(by_h, reverse=True)
    best = {h: max(by_h[h], key=lambda s: int(m.qc["valid"][s.label].sum())) for h in hs}
    for hi, lo in zip(hs[:-1], hs[1:]):
        a, b = best[hi], best[lo]
        if hi / lo < 1.1:
            continue
        xa, xb = m.series(a), m.series(b)
        week = weekly_ratio(clean_ratio(xa, xb, None, None, min_ws=6.0))
        if len(week) < 26:
            continue
        t = (week.index - week.index[0]).total_seconds().to_numpy() / 86400.0 / 365.25
        y = week["pct"].to_numpy()
        if t[-1] >= 1.0:                                           # the yearly round of the shear, taken out
            H = np.c_[np.cos(2 * np.pi * t), np.sin(2 * np.pi * t), np.ones(len(t))]
            y = y - H @ np.linalg.lstsq(H, y, rcond=None)[0]
        ch = changes(pd.Series(y, index=week.index), MIN_HEIGHT_STEP_PCT)
        out.append({"a": a.label, "b": b.label, "week": week, "change": ch})
        if ch["kind"] == "steps" and min(len(by_h[hi]), len(by_h[lo])) == 1:
            for s in ch["steps"]:
                say("look", f"{a.label} or {b.label}", f"{a.label} against {b.label}: a step of {s['size']:+.1f} % about {s['at']:%d %b %Y}, in winds of 6 m/s or more. "
                    "Between two heights a change of season can do part of this.", "Look at the site log round that date.")
    return out


def _vanes(m, cups, vanes, pairs, say, draft, last) -> list:
    rows = []
    top = max(cups, key=lambda s: (s.height, int(m.qc["valid"][s.label].sum())))
    ws = m.series(top)
    deep = [p for p in pairs if p["shadow"] is not None]
    by = {s.label: s for s in cups}
    for v in vanes:
        d = m.series(v)
        n = int(d.notna().sum())
        gaps = direction_gaps(d, ws)
        stuck = int(m.qc["flags"][v.label]["stuck"].sum())
        rows.append({"vane": v.label, "records": n, "gaps": gaps, "stuck_records": stuck})
        for g in gaps:
            if g["kind"] == "gap":
                say("look", v.label, f"{v.label} gives almost no wind from {span_text(g['from_deg'], g['to_deg'])}: {g['records']:,} records where its neighbours have about {g['expected']:,}. "
                    "A dead band, or a worn track in the vane, does this.", "Fill that sector from another vane if there is one. Do not read it as a gap in the wind rose.")
            else:
                say("look", v.label, f"{v.label} gives {span_text(g['from_deg'], g['to_deg'])} in {g['records']:,} records where its neighbours suggest about {g['expected']:,}: "
                    "it sticks there, or a missing value was written as a direction.", "Look at those records and leave them out if the vane stood still.")
        if stuck * 1.0 > 0.02 * max(n, 1):
            say("info", v.label, f"{v.label}: the checks found it standing still in {stuck:,} records and left them out.")
    for i in range(len(vanes)):
        for j in range(i + 1, len(vanes)):
            a, b = vanes[i], vanes[j]
            da, db = m.series(a), m.series(b)
            week = vane_difference(da, db, ws)
            if len(week) < MIN_WEEKS:
                continue
            ch = changes(week["deg"], MIN_TURN_DEG, "deg")
            off = week.attrs["offset"]
            r = {"vane": f"{a.label} less {b.label}", "offset_deg": off, "spread_deg": week.attrs["spread"], "change": ch, "week": week}
            rows.append(r)
            if abs(off) >= 2 * MIN_TURN_DEG:
                say("look", f"{a.label} or {b.label}", f"{a.label} and {b.label} differ by {off:+.0f} deg over the whole record. The wind turns a little with height, seldom so much between two "
                    "heights of one mast.", "Check the north marks of both. The mast's shadow against the boom directions tells which one is right.")
            lo, hi = (float(v) for v in week["deg"].quantile([0.05, 0.95]))
            r["wander_deg"] = hi - lo
            loose = hi - lo >= WANDER_DEG and len(ch["steps"]) not in (1, 2)       # one or two jumps are jumps; more, or none, and it swings
            for k, s in enumerate([] if loose else ch["steps"]):
                until = ch["steps"][k + 1]["at"] if k + 1 < len(ch["steps"]) else last
                turns = {}
                for v, d in ((a, da), (b, db)):
                    got = [shadow_turn(m.series(by[p["a"]]), m.series(by[p["b"]]), d, s["at"]) for p in deep]
                    got = [g for g in got if g and g["fit"] > 0.5]
                    if got:
                        turns[v.label] = float(np.median([g["turn_deg"] for g in got]))
                r.setdefault("turns", []).append(turns)
                text = f"{a.label} against {b.label}: the difference steps by {s['size']:+.0f} deg about {s['at']:%d %b %Y}. A vane slipped, was turned, or its offset was changed."
                near = {a.label: abs(turns.get(a.label, np.nan) - s["size"]), b.label: abs(turns.get(b.label, np.nan) + s["size"])}
                still = {k2: abs(v2) for k2, v2 in turns.items()}
                bad = None
                if len(turns) == 2:                                # the one whose shadow moved by the step, while the other's stayed
                    tol = max(5.0, 0.35 * abs(s["size"]))
                    fits = [x for x, y in ((a.label, b.label), (b.label, a.label)) if near[x] <= tol and still[y] <= tol and still[x] > still[y]]
                    bad = fits[0] if len(fits) == 1 else None
                if bad:
                    turn = s["size"] if bad == a.label else -s["size"]
                    say("look", bad, text + f" It is {bad}: the mast's shadow moved by {turns[bad]:+.0f} deg in its readings, and by {turns[b.label if bad == a.label else a.label]:+.0f} deg in the other's. "
                        "The mast does not turn.", f"Add {-turn:+.0f} deg to {bad} from then on, if the site log agrees. The draft file holds a line for it.")
                    draft.append({"from": f"{s['at']:%Y-%m-%d %H:%M}", "to": f"{until:%Y-%m-%d %H:%M}", "sensor": bad, "action": "vane offset", "offset": f"{-turn:.0f}",
                                  "reason": f"Turned by {turn:+.0f} deg about {s['at']:%d %b %Y}; the mast's shadow moved with it"})
                else:
                    say("look", f"{a.label} or {b.label}", text + " Which one moved cannot be told from the records.", "Look at the site log round that date.")
            if loose:
                say("look", f"{a.label} or {b.label}", f"{a.label} and {b.label} wander against each other: week by week the difference runs from {off + lo:+.0f} to {off + hi:+.0f} deg. "
                    "One of the two is loose on its boom, or sticks.", "Do not read a wind rose, or a sector result, from this mast before it is settled. Set each vane against a reanalysis, month by month, to see which one moves.")
            elif ch["kind"] == "gradual":
                say("look", f"{a.label} or {b.label}", f"{a.label} against {b.label}: the difference slides by {ch['total']:+.0f} deg over the record.", "A clamp that works loose does this. Check both at the next visit.")
    if len(vanes) == 1 and deep:
        d, week = m.series(vanes[0]), None
        t0, t1 = d.first_valid_index(), d.last_valid_index()
        p = deep[0]
        mid = t0 + (t1 - t0) / 2
        g = shadow_turn(m.series(by[p["a"]]), m.series(by[p["b"]]), d, mid) if t0 is not None else None
        if g and g["fit"] > 0.5 and abs(g["turn_deg"]) >= 2 * MIN_TURN_DEG:
            say("look", vanes[0].label, f"{vanes[0].label}, the only vane: the mast's shadow lies {g['turn_deg']:+.0f} deg elsewhere in the second half of the record than in the first. "
                "The mast does not turn, so the vane did.", "Look at the site log for the day it moved.")
    return rows


def _records(m, say, draft) -> dict:
    ds, tq = m.ds, m.qc["time"]
    data = ds.data
    step = tq["interval_s"] / 3600.0
    names = [s for s in m.sensors if s.avg_col in data]
    logged = pd.DataFrame({s.label: data[s.avg_col] for s in names})
    nobody = logged.isna().all(axis=1)
    rows = []
    for s in names:
        d = dropouts(logged[s.label], nobody)
        rows.append({"sensor": s.label, **d})
        if d["spells"] >= 20 and d["in_short_spells"] >= 0.5 * d["records"] and d["records"] >= 50:
            say("look", s.label, f"{s.label} drops out {d['spells']:,} times by itself, mostly for an hour or less ({d['records']:,} records in all"
                + (f", {100 * d['at_night']:.0f} % of them at night" if d["at_night"] >= 0.7 else "") + ").",
                "A loose cable or connector does this" + (", or a battery that fails before dawn" if d["at_night"] >= 0.7 else "") + ". Check it at the next visit.")
    stats = [c for s in names if s.kind in ("wind_speed", "wind_direction") for c in s.cols.values() if c in data and not str(c).endswith("Avail")]
    rep = repeats(data[stats]) if stats else {"records": 0, "spells": []}
    if rep["records"]:
        a, b, n = max(rep["spells"], key=lambda r: r[2])
        say("look", "Records", f"{rep['records']:,} records repeat the one before them in every wind sensor and statistic; the longest run is {n + 1:,}, from {a:%d %b %Y %H:%M}. The logger or a file copied itself.",
            "Leave those runs out. The draft file holds the longest ones.")
        for a, b, n in sorted(rep["spells"], key=lambda r: -r[2])[:10]:
            draft.append({"from": f"{a:%Y-%m-%d %H:%M}", "to": f"{b:%Y-%m-%d %H:%M}", "sensor": "all", "action": "leave out",
                          "reason": f"{n:,} records in a row repeat the one before them in every wind sensor"})
    top = max(m.cups(), key=lambda s: (s.height, int(m.qc["valid"][s.label].sum())))
    twice = copied_blocks(m.series(top))
    for a, b, n in twice[:5]:
        say("look", "Records", f"{n:,} records from {a:%d %b %Y %H:%M} stand again from {b:%d %b %Y %H:%M}, value for value ({top.label}).",
            "A file imported twice, or a gap that was filled. Keep the ones with the right times.")
        end = b + pd.Timedelta(seconds=(n - 1) * tq["interval_s"])
        draft.append({"from": f"{b:%Y-%m-%d %H:%M}", "to": f"{end:%Y-%m-%d %H:%M}", "sensor": "all", "action": "leave out",
                      "reason": f"The same {n:,} values stand from {a:%Y-%m-%d %H:%M}: a copy"})
    gaps = sorted(tq["gaps"], key=lambda g: -g[2])
    if tq["off_grid"]:
        say("look", "Time stamps", f"{tq['off_grid']:,} records do not sit on the {tq['interval_s'] / 60:g}-minute grid of the rest.", "The clock was reset, or two files with different settings were joined.")
    return {"sensors": rows, "repeats": rep, "copies": twice, "gaps": gaps, "missing": tq["missing"], "expected": tq["expected"], "off_grid": tq["off_grid"],
            "interval_h": step, "duplicates": m.duplicates}


_models.register(_models.Model(
    "sensor_health", "measurement", "Sensor health: shadow, steps, wear and slipped vanes from the records",
    "Ratios of cup pairs by direction and by week, differences of vanes by week, steps by the standard normal homogeneity test with a significance simulated for each series, slopes by Sen's estimator.",
    "Ten-minute records of single sensors: two cups at one height, better a third; a vane. Boom directions if known.",
    "Two cups share the same wind outside the mast's shadow. A fault common to both is not seen. Which cup changed is named only when a third cup sides with one of them at 20 to 1.",
    "Seconds.", "MIT (part of Bohemian Wind)", "bohemian_wind/sensors.py", label="Experimental",
    evidence_ref="docs/methods/sensor-health.md", evidence="Planted faults on invented masts (tests/test_sensors.py) and planted in the records of public masts (docs/methods/sensor-health.md).",
    default=False, bundled=True, version=lambda: "1"))
