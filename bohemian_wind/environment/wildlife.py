"""Stops for wildlife as a timetable: when the user's own rules hold in every record of a farm's hourly output, and how much
time and energy they take.

A rule is what an ecologist or an authority writes down: months, from when to when (by the clock, or so many hours before or
after sunset and sunrise), wind below, temperature above, rain below, and which share of the turbines. The program holds no
rule of its own and says nothing about what a rule does for any animal.

Sunset and sunrise are when the top of the sun touches a level horizon (its middle 0.833 degrees below it), worked out for
the place and every day. A window that starts in the evening and ends in the morning is one night, and belongs to the month
it starts in. A record is cut into short pieces, so that an hour in which the sun sets counts for the part after sunset.

Values that are missing count against the output: where the wind, the temperature or the rain of a record is not known, the
condition on it is taken as met, and the number of such records is given. A condition on rain is left out when the file has
no rain at all, which stops more, not less.

The share of each record that is lost (share) is an array that any other loss calculation can take: output left = output
x (1 - share). clock_orders writes the same rules by whole clock hours and month, for tools that know no sunset.

[COMPLIANCE] A timetable and its cost in energy, from the figures the user types. No statement about any species, no
environmental assessment, and not for financing decisions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from . import solar
from .. import tables

SUN_EDGE_DEG = -0.833
PIECE_MIN = 5                                            # a record is cut into pieces of this many minutes, or less


class RuleError(ValueError):
    """Something in a rule that the user can put right."""


@dataclass(frozen=True)
class Rule:
    name: str
    months: tuple | None = None
    start: tuple | None = None                           # ("sunset", hours after), ("sunrise", hours after) or ("clock", hour)
    end: tuple | None = None
    wind_below: float | None = None                      # m/s at the hub, not included
    temp_above: float | None = None                      # degrees C
    rain_below: float | None = None                      # mm an hour
    turbines_pct: float = 100.0
    dates: tuple | None = None                           # ((4, 15), (10, 31)): from and to these days of the year, both included


def moment(text) -> tuple | None:
    """"sunset", "sunset-0.5", "sunrise+1h" or "18:30" as ("sunset", -0.5) or ("clock", 18.5)."""
    t = str(text or "").strip().lower().replace(" ", "")
    if not t:
        return None
    m = re.fullmatch(r"(sunset|sunrise)(?:([+-])(\d+(?:[.,]\d+)?)h?)?", t)
    if m:
        v = float((m.group(3) or "0").replace(",", ".")) * (-1 if m.group(2) == "-" else 1)
        if abs(v) > 6:
            raise RuleError(f"'{text}' is more than six hours from {m.group(1)}.")
        return m.group(1), v
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?", t)
    if m and int(m.group(1)) <= 24 and int(m.group(2) or 0) < 60 and int(m.group(1)) * 60 + int(m.group(2) or 0) <= 1440:
        return "clock", int(m.group(1)) + int(m.group(2) or 0) / 60.0
    raise RuleError(f"'{text}' is not understood. Write sunset, sunset-0.5, sunrise+1 or a time such as 18:30.")


def months(text) -> tuple | None:
    """"4-10", "11-2" (over the turn of the year) or "3;4;5"."""
    t = str(text or "").strip()
    if not t:
        return None
    out = []
    for part in re.split(r"[;,\s]+", t):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        a, b = (int(m.group(1)), int(m.group(2) or m.group(1))) if m else (0, 0)
        if not (1 <= a <= 12 and 1 <= b <= 12):
            raise RuleError(f"The months '{t}' are not understood. Write 4-10, 11-2 or 3;4;5.")
        out += [(a - 1 + i) % 12 + 1 for i in range((b - a) % 12 + 1)]
    return tuple(sorted(set(out)))


def months_text(m) -> str:
    """Months as a person writes them: "months 4 to 10", "months 11 to 2", "month 6", "months 3, 5 and 9"."""
    m = sorted(m)
    if len(m) == 1:
        return f"month {m[0]}"
    gaps = [k for k in range(len(m)) if m[k] % 12 + 1 != m[(k + 1) % len(m)]]            # where a run of months ends, over the new year too
    if len(m) < 12 and len(gaps) == 1:
        return f"months {m[(gaps[0] + 1) % len(m)]} to {m[gaps[0]]}"
    return "every month" if len(m) == 12 else f"months {', '.join(map(str, m[:-1]))} and {m[-1]}"


def rule(name="", months_=None, start=None, end=None, wind_below=None, temp_above=None, rain_below=None, turbines_pct=100.0) -> Rule:
    """A rule, checked. Numbers may come as text."""
    def num(v, what, lo, hi, default=None):
        if v in (None, ""):
            return default
        try:
            x = float(str(v).replace(",", "."))
        except ValueError:
            raise RuleError(f"{what} is not a number ({v!r}).") from None
        if not lo <= x <= hi:
            raise RuleError(f"{what} is {x:g}: it must be from {lo:g} to {hi:g}.")
        return x
    a, b = moment(start), moment(end)
    if (a is None) != (b is None):
        raise RuleError(f"The rule '{name}' has a start without an end, or an end without a start.")
    r = Rule(str(name or "Rule").strip(), months(months_), a, b, num(wind_below, "The wind speed", 0, 40), num(temp_above, "The temperature", -40, 50), num(rain_below, "The rain", 0, 200), num(turbines_pct, "The share of the turbines", 0, 100, 100.0))
    if r.months is None and r.start is None and r.wind_below is None and r.temp_above is None and r.rain_below is None:
        raise RuleError(f"The rule '{r.name}' has no condition at all: it would stop the turbines all year.")
    return r


COLUMNS = {"name": "name", "months": "months_", "from": "start", "to": "end", "wind_below": "wind_below", "temp_above": "temp_above", "rain_below": "rain_below", "turbines_pct": "turbines_pct"}


def read_rules(path) -> list:
    """Rules from a CSV with the columns name, months, from, to, wind_below, temp_above, rain_below, turbines_pct."""
    p = Path(path)
    rows = tables.rows(p)
    if not rows:
        raise RuleError(f"{p.name} holds no rule.")
    unknown = sorted(set(rows[0]) - set(COLUMNS))
    if unknown:
        raise RuleError(f"{p.name} has a column '{unknown[0]}' the program does not know. Its columns are: {', '.join(COLUMNS)}.")
    out = []
    for i, r in enumerate(rows, 1):
        try:
            out.append(rule(**{COLUMNS[k]: v for k, v in r.items()} | {"name": r.get("name") or f"Rule {i}"}))
        except RuleError as e:
            raise RuleError(f"{p.name}, row {i}: {e}") from None
    return out


# ---------- the sun and the clock ----------

def sun_times(days: np.ndarray, lat: float, lon: float, offset_h: float) -> tuple:
    """(sunrise, sunset) in UTC for days on the local clock; NaT where the sun stays up or down all day."""
    days = np.asarray(days, dtype="datetime64[D]")
    start = days.astype("datetime64[s]") - np.timedelta64(int(round(offset_h * 3600)), "s")
    step = np.arange(0, 86400 + 1, 300)
    t = start[:, None] + step[None, :].astype("timedelta64[s]")
    e = solar.position(t.ravel(), lat, lon, refraction=False)[0].reshape(t.shape) - SUN_EDGE_DEG

    def cross(up):
        c = (e[:, :-1] < 0) & (e[:, 1:] >= 0) if up else (e[:, :-1] >= 0) & (e[:, 1:] < 0)
        k = c.argmax(axis=1)
        n = np.arange(len(days))
        f = e[n, k] / np.where(e[n, k] == e[n, k + 1], 1.0, e[n, k] - e[n, k + 1])
        at = start + np.round(step[k] + 300 * f).astype("timedelta64[s]")
        return np.where(c.any(axis=1), at, np.datetime64("NaT"))
    return cross(True), cross(False)


def windows(r: Rule, days: np.ndarray, lat: float, lon: float, offset_h: float) -> tuple:
    """(start, end) in UTC of the rule's window that begins on each local day; the end is the first one after the start."""
    days = np.asarray(days, dtype="datetime64[D]")
    more = np.append(days, days[-1] + 1)
    rise, sets = sun_times(more, lat, lon, offset_h)

    def at(m):
        kind, v = m
        if kind == "clock":
            return more.astype("datetime64[s]") + np.timedelta64(int(round((v - offset_h) * 3600)), "s")
        return (rise if kind == "sunrise" else sets) + np.timedelta64(int(round(v * 3600)), "s")
    a, b = at(r.start), at(r.end)
    start, same, nxt = a[:-1], b[:-1], b[1:]
    return start, np.where(same > start, same, nxt)


def share(r: Rule, start_utc: np.ndarray, step_h: float, lat: float, lon: float, offset_h: float, ws=None, temp=None, rain=None) -> tuple:
    """(share of each record in which the rule holds, records in which a value was missing and the condition taken as met)."""
    t = np.asarray(start_utc, dtype="datetime64[s]")
    n, off = len(t), np.timedelta64(int(round(offset_h * 3600)), "s")
    k = max(1, int(np.ceil(step_h * 60 / PIECE_MIN)))
    mid = t[:, None] + np.round((np.arange(k) + 0.5) / k * step_h * 3600).astype("timedelta64[s]")[None, :]
    if r.start is not None:
        day = (t + off).astype("datetime64[D]")
        days = np.arange(day.min() - 1, day.max() + 2)
        a, b = windows(r, days, lat, lon, offset_h)
        ok = ~np.isnat(a) & ~np.isnat(b)
        a, b, begins = a[ok], b[ok], days[ok]
        if not len(a):
            return np.zeros(n), np.zeros(n, bool)
        i = np.searchsorted(a, mid.ravel(), side="right") - 1
        on = (i >= 0) & (mid.ravel() < b[np.maximum(i, 0)])
        month = begins[np.maximum(i, 0)].astype("datetime64[M]").astype("int64") % 12 + 1                # a night belongs to the month it begins in
        on, month, day = on.reshape(mid.shape), month.reshape(mid.shape), begins[np.maximum(i, 0)].reshape(mid.shape)
    else:
        on, month, day = np.ones(mid.shape, bool), (mid + off).astype("datetime64[M]").astype("int64") % 12 + 1, (mid + off).astype("datetime64[D]")
    if r.months:
        on = on & np.isin(month, r.months)
    if r.dates:                                          # a night belongs to the date it begins on
        (m1, d1), (m2, d2) = r.dates
        v = month * 100 + (day - day.astype("datetime64[M]")).astype(int) + 1
        a, b = m1 * 100 + d1, m2 * 100 + d2
        on = on & ((v >= a) & (v <= b) if a <= b else (v >= a) | (v <= b))
    out, blind = on.mean(axis=1), np.zeros(n, bool)
    for v, limit, holds, what in ((ws, r.wind_below, np.less, "wind speed"), (temp, r.temp_above, np.greater, "air temperature"), (rain, r.rain_below, np.less, "rain")):
        if limit is None:
            continue
        if v is None:
            if what == "rain":
                continue                                                                                 # said by the caller: without rain in the file the rule stops more
            raise RuleError(f"The rule '{r.name}' needs the {what} of every record, and the file has none.")
        v = np.asarray(v, dtype=float)
        known = np.isfinite(v)
        out = np.where(known & ~holds(np.nan_to_num(v), limit), 0.0, out)
        blind |= ~known
    return out * r.turbines_pct / 100.0, blind & (out > 0)


def together(shares: list) -> np.ndarray:
    """Several rules on the same turbines: the rule that takes most of a record counts, so that nothing is taken twice."""
    return np.max(np.stack(shares), axis=0)


def clock_orders(r: Rule, lat: float, lon: float, offset_h: float, year: int) -> list:
    """The rule by whole clock hours, a row for each month, widened so that no minute of the window in that month is left
    out: the columns of a table of curtailment orders (months, hours, ws_to, temp_from, max_power_pct, turbines_pct)."""
    out = []
    for m in r.months or range(1, 13):
        hours = ""
        if r.start is not None:
            days = np.arange(np.datetime64(f"{year}-{m:02d}-01"), np.datetime64(f"{year + (m == 12)}-{m % 12 + 1:02d}-01"))
            a, b = windows(r, days, lat, lon, offset_h)
            ok = ~np.isnat(a) & ~np.isnat(b)
            if not ok.any():
                continue
            off = np.timedelta64(int(round(offset_h * 3600)), "s")
            first = ((a[ok] + off) - days[ok].astype("datetime64[s]")).astype(float).min() / 3600.0
            last = ((b[ok] + off) - days[ok].astype("datetime64[s]")).astype(float).max() / 3600.0
            lo, hi = int(np.floor(first + 1e-9)), int(np.ceil(last - 1e-9))
            hours = "0-24" if hi - lo >= 24 else f"{lo % 24}-{(hi - 1) % 24 + 1}"
        out.append({"name": f"{r.name}, month {m}", "kind": "wildlife", "months": str(m), "hours": hours, "ws_from": "", "ws_to": "" if r.wind_below is None else f"{r.wind_below:g}", "wd_from": "", "wd_to": "",
                    "temp_from": "" if r.temp_above is None else f"{r.temp_above:g}", "temp_to": "", "max_power_pct": "0", "turbines_pct": f"{r.turbines_pct:g}"})
    return out
