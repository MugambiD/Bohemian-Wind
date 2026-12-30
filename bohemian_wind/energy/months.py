"""A calendar month that the mast did not measure, made from the long-term reference, so that a typical year can be written.

A typical year needs every calendar month. A mast that stood from January to November gives none, and with it goes everything that
wants 8,760 hours: hybrid design, storage, supply against demand. When the user asks for it, the missing month is made here, and every
hour of it is marked as filled in the file and on the page. Nothing is filled unasked.

  With an hourly reference (ERA5, NASA POWER hourly): the hours that mast and reference share teach a line with the mast's mean and
  the mast's spread (the variance ratio, longterm/mcp.py). The month then comes from the year of the reference whose month lies
  nearest to its long-term mean. The reference is moved by whole hours to the logger's clock where the two fit better so.
  With monthly means only: the hours of the nearest calendar month that was measured, times the ratio of the two months in the
  reference.

[COMPLIANCE] Filled hours are an estimate for the shape of a year. They are no measurement, and they do not change the P50.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from ..longterm import mcp

NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
METHOD = "variance_ratio"
LAG_GAIN = 0.02                # the reference is moved in time only when that raises the hourly correlation by this much
LEAST_R = 0.4                  # below this hourly correlation the hours of the reference say little about the hours at the mast


class CannotFill(ValueError):
    """Why a month cannot be made, in words for the user."""


def missing(h: pd.DataFrame) -> list:
    """The calendar months without one valid hour. h: ws by the hour."""
    there = set(h.index[h["ws"].notna()].month)
    return [m for m in range(1, 13) if m not in there]


def in_words(months: list) -> str:
    n = [NAMES[m - 1] for m in months]
    return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1]


def _typical(by_year: pd.Series) -> int:
    """The year whose value lies nearest to the mean of all of them; the later one on a tie."""
    d = (by_year - by_year.mean()).abs()
    return int(max(d.index[d <= d.min() + 1e-9]))


def from_hours(h: pd.DataFrame, ref: pd.DataFrame, months: list) -> tuple:
    """({month: ws and wd for its hours, by day and hour}, {month: where it came from}, facts). h: the mast's hours at hub height, on the
    logger's clock. ref: ws and wd of the reference in UTC, by the hour."""
    mast = h[["ws", "wd"]].astype(float)
    ref = ref[["ws", "wd"]].astype(float) if "wd" in ref else ref[["ws"]].assign(wd=np.nan)
    at = mcp.lag(mast, ref, most_h=14.0)
    if at["r_best"] is None:
        raise CannotFill("Mast and reference share too few hours.")
    move = at["lag_h"] if (at["r_best"] - (at["r_now"] or 0.0)) > LAG_GAIN else 0.0
    ref = mcp.shifted(ref, move)
    try:
        c = mcp.concurrent(mast, {"reference": ref})
        fitted = mcp.fit(METHOD, c)
    except mcp.Refusal as e:
        raise CannotFill(f"The reference cannot stand in for the mast: {e}.") from e
    r = mcp.correlation(c.y, c.X[:, 0])
    if r is None or r < LEAST_R:
        raise CannotFill(f"Hour by hour the reference follows the mast too loosely (correlation {0 if r is None else r:.2f}) to make a month from it.")
    made, said = {}, {}
    for m in months:
        q = ref[(ref.index.month == m)]
        n = q["ws"].notna().groupby(q.index.year).sum()
        whole = n.index[n >= 0.98 * 24 * DAYS[m - 1]]
        if not len(whole):
            raise CannotFill(f"The reference holds no whole {NAMES[m - 1]}.")
        year = _typical(q["ws"].groupby(q.index.year).mean()[whole])
        q = q[q.index.year == year]
        ws, wd = fitted.predict(mcp.hours_of({"reference": q}))
        t = q["ws"].dropna().index
        got = pd.DataFrame({"ws": ws[0], "wd": wd[0]}, index=pd.MultiIndex.from_arrays([t.day, t.hour]))
        made[m], said[m] = got[~got.index.duplicated()], f"reference {year}-{m:02d}"
    return made, said, {"way": "hours", "r": round(float(r), 3), "moved_h": move, "shared_days": c.days}


def from_months(h: pd.DataFrame, ref: pd.Series, months: list) -> tuple:
    """The same from monthly means of a reference: the hours of the nearest calendar month that was measured, times the ratio of the two."""
    by = ref.groupby(ref.index.month).mean()
    there = [m for m in range(1, 13) if m not in missing(h)]
    if not there:
        raise CannotFill("The mast has no valid hour.")
    count = h["ws"].notna().groupby(h.index.month).sum()
    made, said = {}, {}
    for m in months:
        near = min(there, key=lambda k: (min((k - m) % 12, (m - k) % 12), -int(count.get(k, 0))))
        if m not in by.index or near not in by.index or not by[near] > 0:
            raise CannotFill(f"The reference holds no mean for {NAMES[m - 1]}.")
        q, ratio = h[(h.index.month == near) & h["ws"].notna()], float(by[m] / by[near])
        q = q[q.index.year == q.index.year.value_counts().idxmax()]
        got = pd.DataFrame({"ws": q["ws"].to_numpy(dtype=float) * ratio, "wd": q["wd"].to_numpy(dtype=float)}, index=pd.MultiIndex.from_arrays([q.index.day, q.index.hour]))
        made[m], said[m] = got[~got.index.duplicated()], f"{q.index[0].year}-{near:02d} x {ratio:.3f}"
    return made, said, {"way": "months"}
