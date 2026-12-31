"""Measure, correlate, predict: ways of carrying a short measurement campaign to the long term with a reference.

A mast measures a year or two. A reference (a reanalysis, or a second mast) covers those same hours and many years
beside them. Every method here learns how the mast's wind goes with the reference's over the hours both have, and then
gives the mast's wind for the hours only the reference has. All of them share one shape:

    pairs = concurrent(mast, {"MERRA-2": reference})        the hours both have, on the reference's time step, in UTC
    fitted = fit("linear", pairs)                           learns from those hours, or refuses and says why
    speed, direction = fitted.predict(hours_of(...))        the mast's wind, hour by hour, from the reference alone

The methods, from the simplest:

none             no correction: the measured year stands for every other year
monthly_index    the program's own long-term correction: the measured year times one factor, the reference's mean over the
                 years wanted by its mean over the months measured (see bohemian_wind.longterm.monthly_index)
variance_ratio   a line that gives the reference the mast's mean and the mast's spread (Rogers, Rogers and Manwell, 2005)
linear           ordinary least squares, with the scatter round the line given back, taken from the residuals of the same
                 tenth of the reference's speed. Without the scatter a regression narrows the distribution and loses energy
total_least_sq   the line with the least distance square to itself, for noise in both series (Deming, equal noise)
quantile_map     the reference's 5th, 50th, 95th ... percentile becomes the mast's
weibull_scale    a Weibull distribution fitted to both; scale and shape carried in proportion
sector_linear    one regression for every 30 degrees of the reference's direction
sector_variance  one variance ratio for every 30 degrees
matrix           the joint distribution: for each class of reference speed and direction, the mast hours that went with it
several          one regression on two or more references together
learned          gradient-boosted trees (scikit-learn, an optional package): learned, shown beside the simple ones

Wind direction: the turn between reference and mast in each sector, with its spread; the matrix keeps speed and
direction of the same hour together; no correction and the monthly index keep the measured directions.

Nothing here changes a project. How the methods are tested out of time, and which one the evidence supports, is in
longterm/testing.py; what a reference is worth, in longterm/reference_check.py.

Sources: A. L. Rogers, J. W. Rogers, J. F. Manwell, "Comparison of the performance of four measure-correlate-predict
algorithms", J. Wind Eng. Ind. Aerodyn. 93 (2005) 243-264. J. A. Carta, S. Velazquez, P. Cabrera, "A review of
measure-correlate-predict (MCP) methods used to estimate long-term wind characteristics at a target site", Renewable and
Sustainable Energy Reviews 27 (2013) 362-400. W. E. Deming, "Statistical Adjustment of Data" (1943).

[COMPLIANCE] Screening estimates by a developer. A long-term correction from this module is not a bankable or accredited
one, and must not be used for financing decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Callable

import numpy as np
import pandas as pd

from .. import models

SECTORS = 12
MIN_STEP_SHARE = 2.0 / 3.0     # a step of the reference counts when this share of the mast's records in it is valid
MIN_DAYS = 90                  # distinct days both have, for a method with one line
MIN_DAYS_FINE = 180            # for a method that divides the hours by direction or learns freely
MIN_SECTOR = 200               # hours a sector needs for a line of its own; fewer, and it takes the line of all directions
MIN_CELL = 20                  # hours a speed and direction class needs; fewer, and it takes the whole speed class, then the line
MIN_MONTH_DAYS = 5             # measured days a calendar month needs before it stands for itself in a repeated year
WHOLE_MONTH_DAYS = 25          # in a test that takes weeks out: a month with fewer days left is filled in from the months beside it
SPEED_CLASS = 1.0              # m/s, the matrix method
SCATTER_CLASSES = 10           # tenths of the reference's speed, each with its own scatter
VEER_MIN_WS = 3.0              # below this the direction is mostly noise
MIN_VEER = 50                  # hours a sector needs for a turn of its own
MAX_LAG_H = 14                 # a logger on local time is at most this far from UTC
MOST_MS = 90.0                 # no hour of wind anywhere was stronger: a method that says so is wrong
CLOCK_STEP_H, CLOCK_GAIN = 2.0, 0.05      # a logger clock was changed: by this many hours, and the daily correlation gains this much


class Refusal(ValueError):
    """A method that will not work on these data; the message says why."""


# ---------- the hours both have ----------

@dataclass
class Hours:
    """Time steps with one or more references (X speed, D direction, one column each) and, where measured, the mast."""
    t: pd.DatetimeIndex
    X: np.ndarray
    D: np.ndarray
    names: tuple
    y: np.ndarray | None = None
    yd: np.ndarray | None = None
    step_h: float = 1.0
    holes: bool = False             # weeks were taken out of the campaign to test on them (see _Year)

    def __len__(self) -> int:
        return len(self.t)

    def take(self, mask) -> "Hours":
        return replace(self, t=self.t[mask], X=self.X[mask], D=self.D[mask], y=None if self.y is None else self.y[mask], yd=None if self.yd is None else self.yd[mask])

    def only(self, *names) -> "Hours":
        """The same steps with these references alone."""
        i = [self.names.index(n) for n in names]
        return self if tuple(names) == self.names else replace(self, X=self.X[:, i], D=self.D[:, i], names=tuple(names))

    @property
    def days(self) -> int:
        return int(self.t.normalize().nunique())


def average(ws: pd.Series, wd: pd.Series | None = None, step_h: float = 1.0, utc_offset_h: float = 0.0) -> pd.DataFrame:
    """The mast's records as means over the reference's time steps, in UTC. utc_offset_h: how far the logger's clock is
    ahead of UTC. A step counts when two thirds of its records are there. The direction is the vector mean weighted by speed."""
    if step_h <= 0 or step_h > 24:
        raise ValueError("The reference must have a value at least once a day.")
    ws = pd.to_numeric(ws, errors="coerce").astype(float)
    ws = ws.where(ws >= 0)
    ws.index = pd.DatetimeIndex(ws.index) - pd.Timedelta(hours=float(utc_offset_h))
    ws = ws[ws.index.notna()].sort_index()
    ws = ws[~ws.index.duplicated(keep="first")]
    t = ws.dropna().index
    if len(t) < 2:
        raise ValueError("The mast's series holds no valid wind speed.")
    gap = float(np.median(np.diff(t.values).astype("timedelta64[s]").astype(float)))
    if gap > 3600.0 * step_h * 1.01:
        raise ValueError(f"The mast has a value every {gap / 3600:g} hours, the reference every {step_h:g}: give a mast series at least as fine as the reference.")
    per = max(1, int(round(3600.0 * step_h / gap)))
    need = max(1, int(np.ceil(per * MIN_STEP_SHARE)))
    rule = f"{int(round(step_h * 60))}min"
    out = pd.DataFrame({"ws": ws.resample(rule, origin="start_day").mean().where(ws.resample(rule, origin="start_day").count() >= need)})
    out["wd"] = np.nan
    if wd is not None:
        d = pd.to_numeric(wd, errors="coerce").astype(float)
        d.index = pd.DatetimeIndex(d.index) - pd.Timedelta(hours=float(utc_offset_h))
        d = d[d.index.notna()].sort_index()
        d = d[~d.index.duplicated(keep="first")].reindex(ws.index)
        m = ws.notna() & d.notna()
        if m.any():
            rad = np.radians(d[m])
            g = pd.DataFrame({"u": ws[m] * np.sin(rad), "v": ws[m] * np.cos(rad), "n": 1.0}).resample(rule, origin="start_day").sum()
            deg = (np.degrees(np.arctan2(g["u"], g["v"])) % 360.0).where(g["n"] >= need)
            out["wd"] = deg.reindex(out.index)
    out.loc[out["ws"].isna(), "wd"] = np.nan
    return out


def step_of(index) -> float:
    """Hours between the values of a series (the usual gap)."""
    return round(float(np.median(np.diff(pd.DatetimeIndex(index).values).astype("timedelta64[s]").astype(float))) / 3600.0, 4)


def hours_of(refs: dict, first=None, last=None) -> Hours:
    """The steps for which every reference has a speed. refs: name -> table with ws and, where known, wd, in UTC."""
    if not refs:
        raise ValueError("No reference was given.")
    names = tuple(refs)
    ws = pd.concat([refs[n]["ws"].rename(n) for n in names], axis=1, join="inner").dropna().sort_index()
    if first is not None:
        ws = ws[ws.index >= pd.Timestamp(first)]
    if last is not None:
        ws = ws[ws.index < pd.Timestamp(last)]
    wd = [refs[n]["wd"].reindex(ws.index).to_numpy(dtype=float) if "wd" in refs[n] else np.full(len(ws), np.nan) for n in names]
    return Hours(pd.DatetimeIndex(ws.index), ws.to_numpy(dtype=float), np.column_stack(wd) if len(ws) else np.empty((0, len(names))), names,
                 step_h=step_of(ws.index) if len(ws) > 1 else 1.0)


def concurrent(mast: pd.DataFrame, refs: dict) -> Hours:
    """The steps the mast (from average) and every reference share."""
    h = hours_of(refs)
    m = mast.reindex(h.t)
    keep = m["ws"].notna().to_numpy()
    h = replace(h, y=m["ws"].to_numpy(dtype=float), yd=m["wd"].to_numpy(dtype=float) if "wd" in m else np.full(len(h), np.nan)).take(keep)
    if len(h) < 3:
        raise Refusal("The mast and the reference share no time: check the dates, and the clock of the mast.")
    return h


def correlation(a, b) -> float | None:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    return float(np.corrcoef(a, b)[0, 1]) if len(a) >= 3 and a.std() > 1e-12 and b.std() > 1e-12 else None


def lag(mast: pd.DataFrame, ref: pd.DataFrame, most_h: float = MAX_LAG_H) -> dict:
    """How the correlation changes when the reference is moved in time. lag_h: hours by which the reference comes later
    than the mast at the best fit (0: together). It is reported; nothing is moved unless the user asks (shifted)."""
    step = step_of(ref.index)
    y = mast["ws"].dropna()
    x = ref["ws"]
    rs = {}
    for k in range(-int(most_h / step), int(most_h / step) + 1):
        r = correlation(y.to_numpy(), x.reindex(y.index + pd.Timedelta(hours=k * step)).to_numpy(dtype=float))
        if r is not None:
            rs[k * step] = r
    if 0.0 not in rs:
        return {"lag_h": 0.0, "r_now": None, "r_best": None, "by_lag": {}}
    best = max(rs, key=lambda k: (round(rs[k], 4), -abs(k)))
    return {"lag_h": float(best), "r_now": rs[0.0], "r_best": rs[best], "by_lag": {float(k): round(v, 4) for k, v in rs.items()}}


def clock(mast: pd.Series, ref: pd.Series, offsets=range(-12, 15)) -> dict | None:
    """How far the mast's clock is ahead of UTC, and whether it was changed once on the way. Read off the rise and fall inside each
    day of something mast and reference (in UTC) both have: the temperature where there is one, for its day is the sun's; else the
    wind. For every offset, each day's own correlation; then the one offset that fits all days best, and the best two with the day
    between them. A change counts when the two lie CLOCK_STEP_H apart or more and raise the mean daily correlation by CLOCK_GAIN.
    A thermometer high on a mast runs up to two hours behind the air near the ground, so a figure can be an hour or two too large; a
    change is not touched by that. Nothing is moved here. None with fewer than 60 days."""
    m = pd.to_numeric(mast, errors="coerce").dropna().sort_index()
    whole = all(float(h).is_integer() for h in offsets)
    hourly = m.resample("h").mean() if whole else None
    days = {}
    for h in offsets:
        if whole:
            a = hourly.copy()
            a.index = a.index - pd.Timedelta(hours=int(h))
        else:
            a = m.copy()
            a.index = a.index - pd.Timedelta(hours=float(h))
            a = a.resample("h").mean()
        f = pd.DataFrame({"a": a, "b": ref.reindex(a.index)}).dropna()
        g = f.groupby(f.index.normalize())
        d = f - g.transform("mean")
        d["ab"], d["aa"], d["bb"] = d["a"] * d["b"], d["a"] ** 2, d["b"] ** 2
        q = d.groupby(d.index.normalize())[["ab", "aa", "bb"]].sum()[g.size() >= 18]
        days[float(h)] = (q["ab"] / np.sqrt(q["aa"] * q["bb"]).replace(0.0, np.nan)).dropna()
    s = pd.DataFrame(days).dropna().sort_index()
    if len(s) < 60:
        return None
    best = float(s.mean().idxmax())
    run, total = s.cumsum(), s.sum()
    parts = (run.max(axis=1) + (total - run).max(axis=1)).iloc[19:-20]                       # twenty days at least on both sides
    day = parts.idxmax()
    before, after = float(run.loc[day].idxmax()), float((total - run.loc[day]).idxmax())
    gain = float(parts.max() - total.max()) / len(s)
    out = {"ahead_h": best, "r": round(float(s.mean().max()), 3), "days": int(len(s)), "change": None}
    if abs(before - after) >= CLOCK_STEP_H and gain >= CLOCK_GAIN:
        out["change"] = {"last_day_before": f"{day:%Y-%m-%d}", "before_h": before, "after_h": after, "gain": round(gain, 3)}
    return out


def on_utc(series: pd.Series | None, before_h: float, change=None, after_h: float | None = None) -> pd.Series | None:
    """A mast's series moved to UTC from a clock before_h ahead of it and, from the moment of the change (as the logger wrote it), after_h."""
    if series is None:
        return None
    out, t = series.copy(), pd.DatetimeIndex(series.index)
    ahead = np.full(len(t), float(before_h))
    if change is not None and after_h is not None:
        ahead[t >= pd.Timestamp(change)] = float(after_h)
    out.index = t - pd.to_timedelta(ahead, unit="h")
    return out[~out.index.duplicated(keep="last")].sort_index()


def shifted(ref: pd.DataFrame, lag_h: float) -> pd.DataFrame:
    """The reference moved earlier by lag_h, so that its value for a moment stands at the mast's moment."""
    out = ref.copy()
    out.index = out.index - pd.Timedelta(hours=float(lag_h))
    return out


# ---------- drawing without noise of our own ----------

def balanced(groups: np.ndarray, pools: dict, rng) -> np.ndarray:
    """For each target step, the position of one record from the pool of its group. Every part of a pool is drawn equally
    often: a pool of 50 drawn 200 times gives each record 4 times. The mean of what is drawn is then the mean of the
    pool, and no luck of the draw enters the comparison of methods. Pools must be sorted by the value drawn."""
    out = np.zeros(len(groups), dtype=int)
    order = np.argsort(groups, kind="stable")
    values, start = np.unique(groups[order], return_index=True)
    for g, a, b in zip(values, start, np.append(start[1:], len(order))):
        pool = pools[int(g)]
        n = b - a
        k = ((rng.permutation(n) + rng.random(n)) / n * len(pool)).astype(int)
        out[order[a:b]] = pool[np.minimum(k, len(pool) - 1)]
    return out


def sector_of(deg, n: int = SECTORS) -> np.ndarray:
    """0 is centred on north, clockwise; -1 where the direction is not known."""
    d = np.asarray(deg, dtype=float)
    ok = np.isfinite(d)
    return np.where(ok, np.floor(((np.nan_to_num(d) % 360.0) + 180.0 / n) / (360.0 / n)).astype(int) % n, -1)


class Turn:
    """The mast's direction from the reference's: in each sector, the turns seen in the concurrent hours, drawn evenly."""

    def __init__(self, c: Hours):
        ok = np.isfinite(c.yd) & np.isfinite(c.D[:, 0]) & (c.y >= VEER_MIN_WS) & (c.X[:, 0] >= VEER_MIN_WS)
        self.known = int(ok.sum()) >= MIN_VEER
        if not self.known:
            return
        diff = (c.yd[ok] - c.D[ok, 0] + 180.0) % 360.0 - 180.0
        self.sec = sector_of(c.D[ok, 0])
        rad = np.radians(diff)
        self.centre = float(np.degrees(np.arctan2(np.sin(rad).mean(), np.cos(rad).mean())))
        self.diff = (diff - self.centre + 180.0) % 360.0 - 180.0                        # round the usual turn, so that sorting makes sense
        everywhere = np.argsort(self.diff)
        self.pools = {-1: everywhere}
        for s in range(SECTORS):
            own = np.flatnonzero(self.sec == s)
            self.pools[s] = own[np.argsort(self.diff[own])] if len(own) >= MIN_VEER else everywhere

    def predict(self, d: np.ndarray, rng) -> np.ndarray:
        if not self.known:
            return np.full(len(d), np.nan)
        k = balanced(sector_of(d), self.pools, rng)
        return np.where(np.isfinite(d), (np.nan_to_num(d) + self.centre + self.diff[k]) % 360.0, np.nan)


# ---------- the methods ----------

@dataclass
class Fitted:
    """A method that has learned from the concurrent hours. info: what it found, for the tables."""
    key: str
    _speed: Callable
    info: dict = field(default_factory=dict)

    def predict(self, target: Hours, draws: int = 1, seed: int = 0) -> tuple:
        """(speed, direction) for every step of the target, each of shape (draws, steps). draws: how many series are
        made; their scatter differs, their distribution does not."""
        if not len(target):
            return np.empty((draws, 0)), np.empty((draws, 0))
        rng = np.random.default_rng(seed)
        big = target if draws == 1 else replace(target, t=target.t.append([target.t] * (draws - 1)), X=np.tile(target.X, (draws, 1)), D=np.tile(target.D, (draws, 1)), y=None, yd=None)
        ws, wd = self._speed(big, target, rng)
        return np.maximum(ws, 0.0).reshape(draws, len(target)), wd.reshape(draws, len(target))


@dataclass(frozen=True)
class Method:
    key: str
    title: str
    what: str
    assumes: str
    refuses: str
    order: int                      # from the simplest: the tie goes to the lower number
    make: Callable = field(repr=False, default=None)
    needs_days: int = MIN_DAYS
    needs_direction: bool = False
    several: bool = False           # takes two or more references together
    learned: bool = False
    slow: bool = False
    added: bool = False             # came in a file of its own (models.py): tested and shown beside the others, never recommended by itself


METHODS: dict = {}


def _method(key, title, what, assumes, refuses, order, **kw):
    def put(fn):
        METHODS[key] = Method(key, title, what, assumes, refuses, order, fn, **kw)
        return fn
    return put


def fit(key: str, c: Hours, seed: int = 0) -> Fitted:
    """Fit a method on the hours both have. Raises Refusal, with the reason, where the method should not be used."""
    m = METHODS[key]
    if m.several and c.X.shape[1] < 2:
        raise Refusal("it needs two or more references")
    if not m.several and not m.learned and c.X.shape[1] != 1:
        raise ValueError(f"{m.title} takes one reference: choose it with Hours.only(name).")
    if c.days < m.needs_days:
        raise Refusal(f"it needs {m.needs_days} days that mast and reference share; there are {c.days}")
    if m.needs_direction and np.isfinite(c.D[:, 0]).mean() < 0.9:
        raise Refusal("it needs the reference's wind direction")
    if key not in ("none", "monthly_index"):
        for i, name in enumerate(c.names):
            r = correlation(c.y, c.X[:, i])
            if r is None or r <= 0:
                raise Refusal(f"when {name} rises, the mast does not (r {0.0 if r is None else r:.2f} hour by hour): nothing can be learned from it")
    f = m.make(c, seed)
    f.key = key
    return f


# --- the measured year repeated: no correction, and the monthly index

def _momm(v: np.ndarray, month: np.ndarray) -> float:
    return float(np.mean([v[month == m].mean() for m in np.unique(month)]))


class _Year:
    """The measured records by calendar month and hour of the day, to stand for the same hours of other years. Where weeks were
    taken out for a test (c.holes), the three weeks left of a month say little about the fourth: the months on both sides
    then help, as anyone would fill a gap. Without that, no correction would be set up to lose."""

    def __init__(self, c: Hours):
        self.y, self.yd = c.y, c.yd
        self.month, self.hour = c.t.month.to_numpy(), c.t.hour.to_numpy()
        days = pd.Series(c.t.normalize()).groupby(self.month).nunique()
        self.covered = {int(m) for m, n in days.items() if n >= MIN_MONTH_DAYS}
        order = np.argsort(c.y, kind="stable")
        self.pools = {}
        self.by_hour = {}
        for h in range(24):
            own = order[self.hour[order] == h]
            self.by_hour[h] = own if len(own) >= 5 else order
        for m in self.covered:
            beside = {m} if not c.holes or days[m] >= WHOLE_MONTH_DAYS else {m, (m - 2) % 12 + 1, m % 12 + 1}
            whole = order[np.isin(self.month[order], list(beside))]
            for h in range(24):
                own = whole[self.hour[whole] == h]
                self.pools[m * 100 + h] = own if len(own) >= 5 else whole

    def split(self, target: Hours) -> bool:
        """Whether the campaign holds every calendar month the target asks for."""
        return set(np.unique(target.t.month)) <= self.covered

    def draw(self, big: Hours, same_months: bool, rng) -> np.ndarray:
        month, hour = big.t.month.to_numpy(), big.t.hour.to_numpy()
        return balanced(month * 100 + hour, self.pools, rng) if same_months else balanced(hour, self.by_hour, rng)


@_method("none", "No correction", "The measured year stands for every other year, calendar month by calendar month.",
         "The campaign's year was a usual one.", "Never, but it has nothing for a calendar month that was not measured: the mean of the others stands there.", 0)
def _none(c: Hours, seed: int) -> Fitted:
    year = _Year(c)

    def speed(big, target, rng):
        k = year.draw(big, year.split(target), rng)
        return year.y[k], year.yd[k]
    return Fitted("none", speed, {"mean_of_months": _momm(c.y, c.t.month.to_numpy())})


@_method("monthly_index", "Monthly index (used today)", "The measured year times one factor: the reference's mean over the years wanted, over its mean in the months measured.",
         "Mast and reference rise and fall in the same proportion from year to year.",
         "Only with too few days. With some calendar months not measured, it leans on the reference for those seasons.", 1)
def _monthly_index(c: Hours, seed: int) -> Fitted:
    year, x, month = _Year(c), c.X[:, 0], c.t.month.to_numpy()

    def factors(target):
        """One factor when every calendar month wanted was measured (over the same calendar months on both sides);
        otherwise the reference's mean in each month wanted over its mean in all the months measured."""
        tm, tx = target.t.month.to_numpy(), target.X[:, 0]
        if year.split(target):
            months = np.unique(tm)
            now = np.mean([x[month == m].mean() for m in months])
            return {int(m): np.mean([tx[tm == k].mean() for k in months]) / now for m in months}
        return {int(m): tx[tm == m].mean() / _momm(x, month) for m in np.unique(tm)}

    def speed(big, target, rng):
        same = year.split(target)
        k = year.draw(big, same, rng)
        if same and c.holes:                                         # the same factor, over the very records that were drawn
            return year.y[k] * target.X[:, 0].mean() / x[k].mean(), year.yd[k]
        f = factors(target)
        by = np.ones(13)
        for m, v in f.items():
            by[m] = v
        level = 1.0 if same else _momm(year.y, year.month) / float(year.y.mean())     # the index works on the mean of the months measured,
        return year.y[k] * level * by[big.t.month.to_numpy()], year.yd[k]                # every month weighing the same
    return Fitted("monthly_index", speed, {"factors": factors})


# --- lines

def _tenths(x: np.ndarray, n: int = SCATTER_CLASSES) -> np.ndarray:
    return np.unique(np.quantile(x, np.linspace(0, 1, n + 1)[1:-1]))


class _Line:
    """y = a + b x with, where asked, the scatter given back: residuals of the same tenth of the line's value, less their
    mean, so that the scatter widens the distribution and leaves the line where it is."""

    def __init__(self, y, fitted_value, scatter: bool = True, residual=None):
        self.edges = _tenths(fitted_value) if scatter else None
        self.res = None
        if scatter:
            res = (y - fitted_value) if residual is None else residual
            cls = np.searchsorted(self.edges, fitted_value, side="right")
            self.res = res - pd.Series(res).groupby(cls).transform("mean").to_numpy()
            order = np.argsort(self.res, kind="stable")
            self.pools = {int(g): order[cls[order] == g] for g in range(len(self.edges) + 1) if (cls == g).any()}
            self.near = np.array([min(self.pools, key=lambda g, j=j: abs(g - j)) for j in range(len(self.edges) + 1)])

    def around(self, value, rng):
        if self.res is None:
            return value
        return value + self.res[balanced(self.near[np.searchsorted(self.edges, value, side="right")], self.pools, rng)]


def ordinary(x, y) -> tuple:
    """Intercept and slope of the ordinary least squares line of y on x."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    b = float(np.mean((x - x.mean()) * (y - y.mean())) / np.mean((x - x.mean()) ** 2))
    return float(y.mean() - b * x.mean()), b


def ratio_of_spreads(x, y) -> tuple:
    """Intercept and slope of the variance ratio method: the slope is the mast's standard deviation over the reference's."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    b = float(y.std() / x.std())
    return float(y.mean() - b * x.mean()), b


def total(x, y) -> tuple:
    """Intercept and slope of the total least squares (orthogonal) line: least distance square to the line."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    sxx, syy, sxy = float(np.var(x)), float(np.var(y)), float(np.mean((x - x.mean()) * (y - y.mean())))
    if abs(sxy) < 1e-12:
        raise Refusal("mast and reference do not vary together")
    b = (syy - sxx + np.sqrt((syy - sxx) ** 2 + 4.0 * sxy ** 2)) / (2.0 * sxy)
    return float(y.mean() - b * x.mean()), float(b)


def _one_line(c: Hours, how: Callable, scatter: bool, key: str) -> Fitted:
    x, turn = c.X[:, 0], Turn(c)
    a, b = how(x, c.y)
    line = _Line(c.y, a + b * x, scatter)

    def speed(big, target, rng):
        return line.around(a + b * big.X[:, 0], rng), turn.predict(big.D[:, 0], rng)
    r = correlation(x, c.y)
    return Fitted(key, speed, {"intercept": a, "slope": b, "r": r, "scatter_ms": float(np.std(c.y - a - b * x))})


@_method("variance_ratio", "Variance ratio", "A line that gives the reference the mast's mean and the mast's spread.",
         "The two distributions have the same shape once centred and scaled.", "Below 90 shared days, or when the reference runs against the mast.", 2)
def _variance_ratio(c, seed):
    return _one_line(c, ratio_of_spreads, False, "variance_ratio")


@_method("linear", "Linear regression, scatter given back", "Ordinary least squares on the shared hours; the residuals are given back so that the distribution keeps its width.",
         "One straight line serves every direction and season; the scatter of an hour does not hang on the hour before.",
         "Below 90 shared days, or when the reference runs against the mast.", 3)
def _linear(c, seed):
    return _one_line(c, ordinary, True, "linear")


@_method("total_least_sq", "Total least squares", "The line with the least distance square to itself, for noise in both series.",
         "Mast and reference carry the same noise. No scatter is given back. Where the two follow each other loosely, its line turns steep and the result runs away.", "Below 90 shared days, or when the reference runs against the mast.", 4)
def _total(c, seed):
    return _one_line(c, total, False, "total_least_sq")


@_method("quantile_map", "Quantile mapping", "Each percentile of the reference becomes the same percentile of the mast.",
         "An hour that is windy for the reference is as windy, in rank, for the mast. Beyond the 1st and 99th percentile the last ratio is kept.",
         "Below 90 shared days, or when the reference runs against the mast.", 5)
def _quantile_map(c, seed):
    q = np.linspace(0.01, 0.99, 99)
    x, turn = c.X[:, 0], Turn(c)
    qx, qy = np.quantile(x, q), np.quantile(c.y, q)
    keep = np.append(True, np.diff(qx) > 0)
    qx, qy = qx[keep], qy[keep]
    if len(qx) < 10 or qx[-1] <= 0:
        raise Refusal("the reference takes too few different values")

    def speed(big, target, rng):
        v = big.X[:, 0]
        low = v * (qy[0] / qx[0]) if qx[0] > 0 else np.full(len(v), qy[0])
        return np.where(v < qx[0], low, np.where(v > qx[-1], v * (qy[-1] / qx[-1]), np.interp(v, qx, qy))), turn.predict(big.D[:, 0], rng)
    return Fitted("quantile_map", speed, {"median_ratio": float(np.interp(0.5, q[keep], qy) / np.interp(0.5, q[keep], qx))})


@_method("weibull_scale", "Weibull scale", "A Weibull distribution fitted to both; the mast's scale and shape change in the proportion the reference's do.",
         "Both winds follow a Weibull distribution, and its scale and shape move together at mast and reference.",
         "Below 90 shared days, when the reference runs against the mast, or when no Weibull distribution fits.", 6)
def _weibull_scale(c, seed):
    from ..analysis import weibull_fit  # noqa: PLC0415
    x, turn = c.X[:, 0], Turn(c)
    Ay, ky = weibull_fit(c.y)
    Ax, kx = weibull_fit(x)
    if not all(np.isfinite(v) and v > 0 for v in (Ay, ky, Ax, kx)):
        raise Refusal("no Weibull distribution fits these records")

    def speed(big, target, rng):
        AL, kL = weibull_fit(target.X[:, 0])
        if not (np.isfinite(AL) and np.isfinite(kL)):                       # a handful of hours: their own fit says nothing
            AL, kL = Ax, kx
        return Ay * AL / Ax * (np.maximum(big.X[:, 0], 0.0) / AL) ** (kx / ky), turn.predict(big.D[:, 0], rng)
    return Fitted("weibull_scale", speed, {"A_mast": Ay, "k_mast": ky, "A_reference": Ax, "k_reference": kx})


def _by_sector(c: Hours, how: Callable, scatter: bool, key: str) -> Fitted:
    x, turn, sec = c.X[:, 0], Turn(c), sector_of(c.D[:, 0])
    a0, b0 = how(x, c.y)
    lines, own = {-1: (a0, b0, _Line(c.y, a0 + b0 * x, scatter))}, []
    for s in range(SECTORS):
        m = sec == s
        r = correlation(x[m], c.y[m]) if m.sum() >= MIN_SECTOR else None
        if r is not None and r > 0:
            a, b = how(x[m], c.y[m])
            lines[s] = (a, b, _Line(c.y[m], a + b * x[m], scatter))
            own.append(s)
    if not own:
        raise Refusal(f"no direction sector holds {MIN_SECTOR} shared hours")

    def speed(big, target, rng):
        out, s = np.empty(len(big)), sector_of(big.D[:, 0])
        s = np.where(np.isin(s, own), s, -1)
        for g in np.unique(s):
            a, b, line = lines[int(g)]
            m = s == g
            out[m] = line.around(a + b * big.X[m, 0], rng)
        return out, turn.predict(big.D[:, 0], rng)
    return Fitted(key, speed, {"sectors_with_their_own_line": len(own), "sectors_on_the_common_line": [int(s * 360 / SECTORS) for s in range(SECTORS) if s not in own],
                               "hours_on_the_common_line_pct": round(100.0 * float(np.mean(~np.isin(sec, own))), 1),
                               "slopes": {int(s * 360 / SECTORS): round(lines[s][1], 4) for s in own}})


@_method("sector_linear", "Linear regression by direction", "One regression for every 30 degrees of the reference's direction, scatter given back.",
         "The reference's direction tells which way the wind crosses the site. A sector below 200 hours takes the line of all directions.",
         "Below 180 shared days, without the reference's direction, when no sector has 200 hours, or when the reference runs against the mast.", 7,
         needs_days=MIN_DAYS_FINE, needs_direction=True)
def _sector_linear(c, seed):
    return _by_sector(c, ordinary, True, "sector_linear")


@_method("sector_variance", "Variance ratio by direction", "One variance ratio for every 30 degrees of the reference's direction.",
         "As the variance ratio, in each direction. A sector below 200 hours takes the line of all directions.",
         "Below 180 shared days, without the reference's direction, when no sector has 200 hours, or when the reference runs against the mast.", 8,
         needs_days=MIN_DAYS_FINE, needs_direction=True)
def _sector_variance(c, seed):
    return _by_sector(c, ratio_of_spreads, False, "sector_variance")


@_method("matrix", "Matrix (speed and direction together)", "For each class of reference speed (1 m/s) and direction (30 degrees), the mast hours that went with it are drawn, speed and direction of the same hour.",
         "What the mast did in a class during the campaign is what it does in that class in other years. A class below 20 hours takes its whole speed class, then the regression line.",
         "Below 180 shared days, without the reference's direction, or when the reference runs against the mast.", 9, needs_days=MIN_DAYS_FINE, needs_direction=True)
def _matrix(c, seed):
    x, d = c.X[:, 0], c.D[:, 0]
    sec, cls = sector_of(d), np.floor(x / SPEED_CLASS).astype(int)
    order = np.argsort(c.y, kind="stable")
    a, b = ordinary(x, c.y)
    line, turn = _Line(c.y, a + b * x), Turn(c)
    diff = np.where(np.isfinite(c.yd), c.yd - d, np.nan)
    pools, wide, cells = {}, {}, 0
    for k in np.unique(cls):
        w = order[cls[order] == k]
        if len(w) >= MIN_CELL:
            wide[int(k)] = w
            for s in range(SECTORS):
                own = w[sec[w] == s]
                pools[int(k) * 100 + s] = own if len(own) >= MIN_CELL else w
                cells += len(own) >= MIN_CELL

    def speed(big, target, rng):
        k, s = np.floor(big.X[:, 0] / SPEED_CLASS).astype(int), sector_of(big.D[:, 0])
        known = np.isin(k, list(wide)) & (s >= 0)
        ws = np.empty(len(big))
        wd = turn.predict(big.D[:, 0], rng)
        if known.any():
            rec = balanced(k[known] * 100 + s[known], pools, rng)
            ws[known] = c.y[rec]
            own = (big.D[known, 0] + diff[rec]) % 360.0
            wd[known] = np.where(np.isfinite(own), own, wd[known])
        if (~known).any():
            ws[~known] = line.around(a + b * big.X[~known, 0], rng)
        return ws, wd
    return Fitted("matrix", speed, {"classes_of_their_own": int(cells), "speed_classes": len(wide),
                                    "hours_beyond_the_classes_pct": round(100.0 * float(np.mean(~np.isin(cls, list(wide)))), 2)})


@_method("several", "Regression on several references", "One least squares regression on all the references together, scatter given back.",
         "Each reference adds something the others do not hold. References that say almost the same make its weights loose, and one may come out negative.",
         "With one reference, below 90 shared days, or when a reference runs against the mast.", 10, several=True)
def _several(c, seed):
    A = np.column_stack([np.ones(len(c)), c.X])
    w, *_ = np.linalg.lstsq(A, c.y, rcond=None)
    value, turn = A @ w, Turn(c)
    line = _Line(c.y, value)

    def speed(big, target, rng):
        return line.around(np.column_stack([np.ones(len(big)), big.X]) @ w, rng), turn.predict(big.D[:, 0], rng)
    between = np.corrcoef(c.X, rowvar=False)
    return Fitted("several", speed, {"intercept": float(w[0]), "weights": {n: float(v) for n, v in zip(c.names, w[1:])}, "r": correlation(value, c.y),
                                     "r_between_references": float(np.max(between[np.triu_indices(len(c.names), 1)])),
                                     "negative_weight": [n for n, v in zip(c.names, w[1:]) if v < 0]})


def _features(h: Hours) -> np.ndarray:
    turn = 2.0 * np.pi * h.t.hour.to_numpy() / 24.0
    rad = np.radians(np.nan_to_num(h.D))
    return np.column_stack([h.X, np.where(np.isfinite(h.D), np.sin(rad), 0.0), np.where(np.isfinite(h.D), np.cos(rad), 0.0), np.sin(turn), np.cos(turn)])


def has_learner() -> bool:
    import importlib.util  # noqa: PLC0415
    return importlib.util.find_spec("sklearn") is not None


def _trees(F, y) -> Callable:
    """Trees with fixed settings fitted to F and y; returns what gives their values for another table. One thread: on tables this
    small many threads wait for each other (seconds in place of half a second)."""
    if not has_learner():
        raise Refusal("it needs the optional package scikit-learn (pip install scikit-learn)")
    from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: PLC0415
    from threadpoolctl import threadpool_limits  # noqa: PLC0415  (comes with scikit-learn)
    with threadpool_limits(1):
        m = HistGradientBoostingRegressor(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=100, early_stopping=False, random_state=0).fit(F, y)

    def value(table):
        with threadpool_limits(1):
            return m.predict(table)
    return value


@_method("learned", "Gradient boosting (learned)", "Decision trees fitted one after another to speed, direction and hour of the day of the references (scikit-learn).",
         "Freely shaped: it can follow what is there and what is chance alike. It knows no wind above the strongest it was shown. The scatter given back is measured on weeks it did not see.",
         "Without scikit-learn, below 180 shared days, or when a reference runs against the mast.", 20, needs_days=MIN_DAYS_FINE, learned=True, slow=True)
def _learned(c, seed):
    return _learn_with(_trees, "learned", c, seed)


def _learn_with(learner: Callable, key: str, c: Hours, seed: int) -> Fitted:
    """Any learner of the shape learner(table, values) -> function of a table. The scatter given back is that of weeks it did not see."""
    F, turn = _features(c), Turn(c)
    part = (np.arange(len(c)) * 3 // len(c))                                  # three runs of weeks, each predicted from the other two
    unseen = np.empty(len(c))
    for p in range(3):
        unseen[part == p] = learner(F[part != p], c.y[part != p])(F[part == p])
    line, whole = _Line(c.y, unseen), learner(F, c.y)

    def speed(big, target, rng):
        return line.around(np.tile(whole(_features(target)), len(big) // len(target)), rng), turn.predict(big.D[:, 0], rng)
    return Fitted(key, speed, {"r_on_hours_not_seen": correlation(unseen, c.y), "learned": True})


def _added(model, c: Hours, seed: int) -> Fitted:
    """A method that was added: what it learned gives the speed for any hours, and the direction turns as for the program's own."""
    turn = Turn(c)
    try:
        speeds = model.adapter(c, seed)
        if not callable(speeds):
            raise models.ModelError(f"{model.name} gave no function that says the wind of other hours.")
    except models.ModelError as e:
        raise Refusal(str(e)) from e

    def speed(big, target, rng):
        try:
            return models.checked(model, speeds(big, rng), (len(big),), "the wind of the hours asked for", 0.0, MOST_MS), turn.predict(big.D[:, 0], rng)
        except models.ModelError as e:
            raise Refusal(str(e)) from e
    return Fitted(model.key, speed, {"r": correlation(c.X[:, 0], c.y)})


def _added_learner(model) -> Callable:
    """A learned method that was added, with its answers looked at before they are used."""
    def learn(F, y):
        try:
            value = model.adapter(F, y)
        except models.ModelError as e:
            raise Refusal(str(e)) from e

        def said(table):
            try:
                return models.checked(model, value(table), (len(table),), "the hours asked for")
            except models.ModelError as e:
                raise Refusal(str(e)) from e
        return said
    return learn


def take_in(model) -> None:
    """A method that was added (models.py): of the long term itself, or a learned one, which learns the mast's wind from the references' speed,
    direction and hour of the day. It then stands beside the others: chosen by name, tested on time it has not seen, and refused where it should
    not be used. It is never recommended by itself (testing.recommend)."""
    m = model.more
    refuses = str(m.get("refuses") or "Below the days it needs, or when a reference runs against the mast.")
    if model.family == "ai":
        METHODS[model.key] = Method(model.key, model.name, model.method, model.assumptions, refuses, int(m.get("order") or 60), lambda c, seed: _learn_with(_added_learner(model), model.key, c, seed),
                                    needs_days=int(m.get("needs_days") or MIN_DAYS_FINE), learned=True, slow=True, added=True)
    else:
        METHODS[model.key] = Method(model.key, model.name, model.method, model.assumptions, refuses, int(m.get("order") or 50), lambda c, seed: _added(model, c, seed),
                                    needs_days=int(m.get("needs_days") or MIN_DAYS), needs_direction=bool(m.get("needs_direction")), several=bool(m.get("several")), slow=bool(m.get("slow")), added=True)


def ordered(learned: bool = True) -> list:
    """The methods from the simplest on."""
    return sorted((m for m in METHODS.values() if learned or not m.learned), key=lambda m: m.order)


# ---------- the catalogue ----------

def _register() -> None:
    checked = {"linear": "Intercept and slope agree with statsmodels 0.15.0 and brightwind 2.8.0 to ten figures. The regression only: not the scatter given back.",
               "total_least_sq": "Intercept and slope agree with SciPy's orthogonal distance regression to seven figures and with brightwind 2.8.0 to four (its search stops earlier). The line only.",
               "several": "The weights agree with statsmodels 0.15.0 to ten figures. The regression only: not the scatter given back."}
    for m in METHODS.values():
        if m.key in ("none", "monthly_index"):              # no model, and one that is in the catalogue already
            continue
        models.register(models.Model(
            m.key, "longterm", m.title + (" (measure, correlate, predict)" if not m.learned else ""), m.what,
            "The mast's records and one reference with hourly to daily wind speed" + (", with its direction" if m.needs_direction else "") + ("; two or more references" if m.several else "") + ".",
            f"{m.assumes} Refuses: {m.refuses[0].lower() + m.refuses[1:]}", "Seconds." if not m.slow else "Seconds a fit; about a minute with every test.",
            "Program code MIT" + ("; scikit-learn BSD-3-Clause (optional, not shipped)" if m.learned else ""), "docs/methods/measure-correlate-predict.md",
            label="Experimental", evidence=checked.get(m.key, ""),
            evidence_ref="tests/test_measure_correlate_predict.py" if m.key in checked else "", version=lambda: "1",
            available=(lambda: (has_learner(), "scikit-learn is not installed (pip install scikit-learn)")) if m.learned else None))


_register()
