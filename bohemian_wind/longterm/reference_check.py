"""What a long-term reference is worth for a mast: does it follow the mast, and does it hold still over the years?

A reference must do two things. It must see the same wind as the mast over the hours both have, or nothing can be learned
from it. And it must be the same instrument from its first year to its last: a reanalysis that takes in new satellites, or a
second mast whose cup was changed, can step or drift, and the step goes straight into the long-term mean. The first can be
checked against the mast; the second only against the reference itself, or against another reference.

What is looked at
- Correlation, hour by hour, day by day and month by month, with the range it could lie in (Fisher's transformation; for
  days, with the number of days cut down for the weather's memory), and day by day inside each quarter of the year.
- The daily correlation with each month's mean taken out: a reference can score well by knowing summer from winter alone.
- The day and the year: the mean ratio mast over reference in each calendar month, the mean day of the two side by side.
- Distribution overlap: the share two histograms have in common once both have the same mean.
- The reference's own years: trend (Theil and Sen's slope, Mann and Kendall's test) and the likeliest step (Pettitt's
  test), on the means of its complete years. The chance of seeing as much in years that are only shuffled is counted by
  shuffling them 2,000 times, not taken from a formula. A test on twenty years finds large steps only.
- Its last months: NASA POWER ends the MERRA-2 series with another model's latest weeks (longterm.broken_tail).
- With two references: a trend or a step in the ratio of the two, which shows a change in one of them far sooner than
  either shows it alone. It does not say which one changed.
- Coverage of the calendar months, distance and difference in ground height, where they are known.

The verdict is one of three words with its reasons: usable, uncertain, rejected. A reference that runs against the mast (a
correlation of nothing or less, by month or by day) is rejected: it is tested and shown like the others, and never carried.
Nothing is left out in silence.

Sources: H. B. Mann, Econometrica 13 (1945) 245-259; P. K. Sen, J. Am. Stat. Assoc. 63 (1968) 1379-1389; A. N. Pettitt,
Applied Statistics 28 (1979) 126-135; effective number of days: C. S. Bretherton et al., J. Climate 12 (1999) 1990-2009.

[COMPLIANCE] A screening check by a developer. "Usable" is about this check only: not an accredited or bankable assessment.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from . import MIN_R2, broken_tail, evidence
from .mcp import MIN_DAYS, Hours, correlation

USABLE, UNCERTAIN, REJECTED = "usable", "uncertain", "rejected"
MIN_MONTH_SHARE = 0.70       # a month counts with this share of its steps (climate.MIN_MONTH_SHARE)
DAILY_R = 0.60               # below this the reference sees other weather
LONG_YEARS = 10              # complete years a reference should have to say what a usual year is
CHANCE = 0.05                # a trend or step this unlikely in shuffled years is called one
TREND_PCT, STEP_PCT = 2.0, 3.0      # per decade, and at once: smaller ones are said, but do not make a reference uncertain
RATIO_STEP_PCT = 2.0         # the same for the ratio of two references
MIN_OVERLAP = 80.0           # %
SEASON_SPREAD = 15.0         # %: the ratio mast over reference swings this much round the year (standard deviation)
FAR_KM = 100.0
LAG_H, LAG_GAIN = 2.0, 0.02  # a better fit this many hours away points at a clock
QUARTERS = (("December to February", (12, 1, 2)), ("March to May", (3, 4, 5)), ("June to August", (6, 7, 8)), ("September to November", (9, 10, 11)))
SHUFFLES = 2000


# ---------- the reference on its own ----------

def monthly_means(ws: pd.Series, step_h: float, share: float = MIN_MONTH_SHARE) -> pd.Series:
    """Monthly means, for months holding this share of their steps."""
    g = ws.dropna().groupby(ws.dropna().index.to_period("M"))
    n = g.count()
    full = np.array([p.days_in_month * 24.0 / step_h for p in n.index])
    return g.mean()[n.to_numpy() >= share * full]


def yearly_means(monthly: pd.Series) -> pd.Series:
    """Means of the years that have all twelve months."""
    g = monthly.groupby(monthly.index.year)
    return g.mean()[g.count() == 12]


def kendall(x) -> float:
    """Mann and Kendall's S: pairs that rise less pairs that fall."""
    x = np.asarray(x, dtype=float)
    return float(sum(np.sign(x[i + 1:] - x[i]).sum() for i in range(len(x) - 1)))


def sen_slope(x) -> float:
    """The middle one of the slopes between every two years, per year."""
    x = np.asarray(x, dtype=float)
    i, j = np.triu_indices(len(x), 1)
    return float(np.median((x[j] - x[i]) / (j - i)))


def pettitt(x) -> tuple:
    """(K, position): Pettitt's statistic, and how many values stand before the likeliest step."""
    x = np.asarray(x, dtype=float)
    ranks = pd.Series(x).rank().to_numpy()
    u = 2.0 * np.cumsum(ranks)[:-1] - np.arange(1, len(x)) * (len(x) + 1)
    k = int(np.argmax(np.abs(u)))
    return float(abs(u[k])), k + 1


def _by_chance(x: np.ndarray, s: float, k: float, seed: int = 0) -> tuple:
    """How often shuffled years give an S and a K as large as these: (chance of the trend, chance of the step)."""
    n = len(x)
    ranks = pd.Series(x).rank().to_numpy()
    rng = np.random.default_rng(seed)
    r = np.array([rng.permutation(ranks) for _ in range(SHUFFLES)])
    i, j = np.triu_indices(n, 1)
    trend = np.abs(np.sign(r[:, j] - r[:, i]).sum(axis=1))
    step = np.abs(2.0 * np.cumsum(r, axis=1)[:, :-1] - np.arange(1, n) * (n + 1)).max(axis=1)
    return tuple(float((np.sum(v >= abs(seen) - 1e-9) + 1) / (SHUFFLES + 1)) for v, seen in ((trend, s), (step, k)))


def steadiness(years: pd.Series) -> dict | None:
    """Trend and likeliest step in yearly means, each with the chance of seeing as much in shuffled years. None below 8 years."""
    if len(years) < 8:
        return None
    x = years.to_numpy(dtype=float)
    s, (k, at) = kendall(x), pettitt(x)
    trend, step = _by_chance(x, s, k)
    return {"years": int(len(x)), "first": int(years.index[0]), "last": int(years.index[-1]),
            "trend_pct_decade": round(float(1000.0 * sen_slope(x) / x.mean()), 2), "trend_chance": round(trend, 4),
            "step_after": int(years.index[at - 1]), "step_pct": round(float(100.0 * (x[at:].mean() / x[:at].mean() - 1.0)), 2),
            "step_chance": round(step, 4), "year_to_year_pct": round(float(100.0 * x.std(ddof=1) / x.mean()), 2)}


def window_spread(monthly: pd.Series, months: int) -> float | None:
    """How far a stretch of so many months lies from what those calendar months usually bring, in the reference: the standard
    deviation over every stretch of that length, in %. It is what a campaign of that length can be off by for the luck of its
    years. None below twice that length, or with fewer than five complete years."""
    s = monthly.sort_index()
    s = s.reindex(pd.period_range(s.index[0], s.index[-1], freq="M"))
    if len(yearly_means(monthly)) < 5 or len(s) < 2 * months:
        return None
    usual = s.groupby(s.index.month).transform("mean")
    ratio = s.rolling(months).mean() / usual.where(s.notna()).rolling(months).mean() - 1.0
    return float(100.0 * ratio.dropna().std(ddof=1)) if ratio.notna().sum() >= 10 else None


def season_gap(monthly: pd.Series, calendar_months) -> float:
    """How far the mean of these calendar months lies from the mean of the year, in the reference, in %."""
    by = monthly.groupby(monthly.index.month).mean()
    return float(100.0 * (by.reindex(sorted(calendar_months)).mean() / by.mean() - 1.0))


def between(a: pd.Series, b: pd.Series) -> dict | None:
    """The ratio of two references' yearly means, tested as one series: whichever of them changed, the ratio shows it."""
    ya, yb = yearly_means(a), yearly_means(b)
    both = ya.index.intersection(yb.index)
    return steadiness((ya[both] / yb[both]).sort_index()) if len(both) >= 8 else None


# ---------- the reference against the mast ----------

def _memory(a: np.ndarray, b: np.ndarray) -> float:
    """The share of days that count as independent, from the day-to-day memory of both series."""
    ra, rb = (correlation(v[1:], v[:-1]) or 0.0 for v in (a, b))
    p = max(0.0, ra * rb)
    return (1.0 - p) / (1.0 + p)


def distance_km(lat1, lon1, lat2, lon2) -> float:
    a, b, c, d = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((c - a) / 2) ** 2 + math.cos(a) * math.cos(c) * math.sin((d - b) / 2) ** 2
    return 2.0 * 6371.0 * math.asin(math.sqrt(h))


def overlap(y, x) -> float:
    """The share, in %, two speed distributions have in common in classes of 1 m/s after x is scaled to y's mean."""
    x = np.asarray(x, dtype=float) * (np.mean(y) / np.mean(x))
    bins = np.arange(0.0, max(np.max(y), np.max(x)) + 1.0001, 1.0)
    p, q = np.histogram(y, bins)[0] / len(y), np.histogram(x, bins)[0] / len(x)
    return float(100.0 * np.minimum(p, q).sum())


def assess(c: Hours, name: str, ref_monthly: pd.Series | None = None, lag: dict | None = None, mast_site: dict | None = None,
           ref_site: dict | None = None) -> dict:
    """c: the hours mast and reference share (one reference). ref_monthly: the reference's monthly means over its whole
    record. lag: from mcp.lag. mast_site, ref_site: lat, lon, elevation_m where known. Returns every figure, the verdict and
    its reasons."""
    c = c.only(name)
    x, y, per_day = c.X[:, 0], c.y, 24.0 / c.step_h
    f = pd.DataFrame({"y": y, "x": x}, index=c.t)
    days = f.groupby(f.index.normalize()).agg(["mean", "count"])
    days = days[days[("y", "count")] >= 0.75 * per_day]
    dy, dx = days[("y", "mean")].to_numpy(), days[("x", "mean")].to_numpy()
    my, mx = monthly_means(f["y"], c.step_h), monthly_means(f["x"], c.step_h)
    left = [v - pd.Series(v).groupby(days.index.strftime("%Y-%m")).transform("mean").to_numpy() for v in (dy, dx)] if len(days) else [dy, dx]
    r_h, r_d = correlation(y, x), correlation(dy, dx)
    r_m = correlation(my.to_numpy(), mx.to_numpy()) if len(my) >= 3 else None
    out = {"name": name, "steps": len(c), "step_h": c.step_h, "days": c.days, "first": f"{c.t[0]:%Y-%m-%d}", "last": f"{c.t[-1]:%Y-%m-%d}", "months": int(len(my)),
           "calendar_months": sorted({int(p.month) for p in my.index}), "r_step": _r2(r_h), "r_day": _r2(r_d), "r_month": _r2(r_m),
           "r_day_within_months": _r2(correlation(*left)),
           "r_day_range": evidence.interval(r_d, int(len(dy) * _memory(dy, dx))) if r_d is not None and len(dy) >= 10 else None,
           "r_month_range": evidence.interval(r_m, len(my)) if r_m is not None else None, "by_quarter": {}, "lag": lag, "overlap_pct": round(overlap(y, x), 1),
           "ratio": round(float(y.mean() / x.mean()), 3)}
    for q, ms in QUARTERS:
        w = np.isin(days.index.month, ms) if len(days) else np.zeros(0, dtype=bool)
        out["by_quarter"][q] = {"days": int(w.sum()), "r_day": _r2(correlation(dy[w], dx[w])) if w.sum() >= 30 else None}
    ratio = (my / mx).groupby(my.index.month).mean() if len(my) else pd.Series(dtype=float)
    out["ratio_by_calendar_month"] = {int(k): round(float(v), 3) for k, v in ratio.items()}
    out["ratio_spread_pct"] = round(100.0 * float(ratio.std(ddof=1) / ratio.mean()), 1) if len(ratio) >= 3 else None
    out["mean_day"] = None
    if c.step_h <= 3:
        g = f.groupby(f.index.hour).mean()
        out["mean_day"] = {"hours": [int(h) for h in g.index], "mast": [round(float(v), 2) for v in g["y"]], "reference": [round(float(v), 2) for v in g["x"]],
                           "r": _r2(correlation(g["y"], g["x"])), "mast_swing_pct": round(100.0 * float(np.ptp(g["y"]) / g["y"].mean()), 1),
                           "reference_swing_pct": round(100.0 * float(np.ptp(g["x"]) / g["x"].mean()), 1)}
    out["steadiness"], out["complete_years"], out["tail"] = None, None, []
    if ref_monthly is not None and len(ref_monthly):
        years = yearly_means(ref_monthly)
        out["complete_years"] = int(len(years))
        out["steadiness"] = steadiness(years)
        out["tail"] = broken_tail(my, ref_monthly.sort_index())
    out["distance_km"] = out["ground_difference_m"] = None
    a, b = mast_site or {}, ref_site or {}
    if all(s.get(k) is not None for s in (a, b) for k in ("lat", "lon")):
        out["distance_km"] = round(distance_km(a["lat"], a["lon"], b["lat"], b["lon"]), 1)
    if a.get("elevation_m") is not None and b.get("elevation_m") is not None:
        out["ground_difference_m"] = round(float(b["elevation_m"]) - float(a["elevation_m"]))
    out["verdict"], out["reasons"] = _verdict(out)
    return out


def _r2(v) -> float | None:
    return None if v is None else round(float(v), 3)


def _verdict(o: dict) -> tuple:
    no, doubt, fine = [], [], []
    r_h, r_d, r_m = o["r_step"], o["r_day"], o["r_month"]
    if o["days"] < MIN_DAYS:
        no.append(f"Mast and reference share {o['days']} days; {MIN_DAYS} are needed before anything can be learned.")
    if r_m is not None and r_m <= 0:
        no.append(f"It runs against the mast: when its months rise, the mast's do not (r {r_m:.2f} over {o['months']} months). It can say nothing about other years.")
    if r_d is None or r_d <= 0:
        no.append("Day by day it does not follow the mast" + ("." if r_d is None else f" (r {r_d:.2f})."))
    elif r_d < DAILY_R:
        doubt.append(f"Day by day it follows the mast only loosely (r {r_d:.2f}): it sees other weather much of the time.")
    if r_m is not None and 0 < r_m and r_m ** 2 < MIN_R2:
        doubt.append(f"Month by month it explains {100 * r_m ** 2:.0f} % of the mast's changes (r {r_m:.2f} over {o['months']} months). The monthly index asks for {100 * MIN_R2:.0f} % before its factor is applied.")
    if r_m is None and not no:
        doubt.append("Fewer than three whole months are shared: nothing can be said month by month.")
    if len(o["calendar_months"]) < 12:
        doubt.append(f"The shared time holds {len(o['calendar_months'])} of the 12 calendar months: how the two go together in the others is not known.")
    if o["complete_years"] is not None and o["complete_years"] < LONG_YEARS:
        doubt.append(f"It has {o['complete_years']} complete years: too few to say what a usual year is ({LONG_YEARS} are asked for).")
    s = o["steadiness"]
    if s:
        moved = []
        if s["trend_chance"] < CHANCE:
            moved.append((abs(s["trend_pct_decade"]) >= TREND_PCT, f"Its yearly means {'rise' if s['trend_pct_decade'] > 0 else 'fall'} by {abs(s['trend_pct_decade']):.1f} % a decade from {s['first']} to {s['last']} (chance alone: {_chance(s['trend_chance'])}). The climate may have changed, or the reference."))
        if s["step_chance"] < CHANCE:
            moved.append((abs(s["step_pct"]) >= STEP_PCT, f"Its yearly means stand {abs(s['step_pct']):.1f} % {'higher' if s['step_pct'] > 0 else 'lower'} after {s['step_after']} than before (chance alone: {_chance(s['step_chance'])}). A long-term period on both sides of that year mixes two references."))
        for big, text in moved:
            (doubt if big else fine).append(text)
        if not moved:
            fine.append(f"No trend or step shows in its {s['years']} complete years ({s['first']} to {s['last']}); a small one would not be seen.")
    for m in o["tail"]:
        doubt.append(f"Its month {m['month']} breaks the usual ratio to the mast ({m['ratio']:.2f} against {m['usual_ratio']:.2f}): the end of the series may be another model.")
    if o["ratio_spread_pct"] is not None and o["ratio_spread_pct"] >= SEASON_SPREAD:
        doubt.append(f"The ratio of mast to reference changes with the season (by {o['ratio_spread_pct']:.0f} % round its mean).")
    d = o["mean_day"]
    if d and d["r"] is not None and d["r"] < 0 and min(d["mast_swing_pct"], d["reference_swing_pct"]) >= 10:
        doubt.append(f"Its mean day runs against the mast's (r {d['r']:.2f}): it is windy at the hours when the mast is calm. Usual for a reference near the ground beside a high mast; hourly output from it would stand at the wrong hours.")
    if o["overlap_pct"] < MIN_OVERLAP:
        doubt.append(f"Brought to the same mean, the two distributions share {o['overlap_pct']:.0f} %: the shape of the wind differs.")
    g = o["lag"]
    if g and g["r_best"] is not None and abs(g["lag_h"]) >= LAG_H and g["r_best"] - g["r_now"] >= LAG_GAIN:
        doubt.append(f"Moved by {abs(g['lag_h']):g} hours it fits better (r {g['r_best']:.2f} against {g['r_now']:.2f}; the reference comes {'later' if g['lag_h'] > 0 else 'earlier'}). Check the clock of the mast against UTC first.")
    if o["ground_difference_m"] is not None and abs(o["ground_difference_m"]) >= evidence.GROUND_GAP_M:
        doubt.append(f"Its ground lies {abs(o['ground_difference_m']):,} m {'above' if o['ground_difference_m'] > 0 else 'below'} the mast's: a valley or a ridge smaller than its cell is not in it.")
    if o["distance_km"] is not None and o["distance_km"] >= FAR_KM:
        doubt.append(f"It stands {o['distance_km']:.0f} km from the mast.")
    if no:
        return REJECTED, no + doubt
    if doubt:
        return UNCERTAIN, doubt + fine
    return USABLE, [f"It follows the mast day by day (r {r_d:.2f})" + (f" and month by month (r {r_m:.2f} over {o['months']} months)." if r_m is not None else ".")] + fine


def _chance(p: float) -> str:
    return "less than 1 in 1,000" if p < 0.001 else f"about {100 * p:.1f} %" if p >= 0.01 else f"about {1000 * p:.0f} in 1,000"
