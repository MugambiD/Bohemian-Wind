"""All stops and quiet modes of a farm on one clock, each step of time counted once.

Every rule says for each turbine and each short step of time which share of the output it takes: a stop all of it, a quiet mode a part.
Where several rules hold for a turbine in the same step, the one that takes most counts, so nothing is taken twice across wildlife, shadow
flicker and noise. Three figures for each rule and for each kind of rule:

- by itself: what it would take if it were the only one;
- only this one: what comes back when it alone is taken out;
- all together: what every rule takes, each step counted once.

A predicted loss. What a farm really loses is measured at the turbines and is not mixed with it.

[COMPLIANCE] An estimate of time and energy from the user's own rules. No statement about any requirement or any species, and not for
financing decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

KINDS = {"wildlife": "Stops for wildlife", "flicker": "Shadow flicker stops", "noise": "Quiet modes for noise", "register": "Operating rules of the register"}
PERIODS = ("day", "evening", "night")


@dataclass
class Rule:
    """share: the same for every turbine (an array over the steps), or a function of the turbine's number that gives one or None."""
    name: str
    kind: str
    share: object
    key: str = ""
    when: str = ""


@dataclass
class Clock:
    """The records of an output, cut into short steps. t: when each step begins, on the site's clock."""
    t: np.ndarray
    mw: np.ndarray                 # of the farm, for each step
    step_h: float
    pieces: int                    # steps in one record
    more: dict = field(default_factory=dict)


def clock(start, mw, step_h: float, finest_min: float, **more) -> Clock:
    """The records of a series in steps of at most finest_min minutes. more: other values of each record (the wind, the temperature)."""
    k = max(1, int(np.ceil(step_h * 60.0 / finest_min - 1e-9)))
    t = np.asarray(start, dtype="datetime64[s]")
    fine = (t[:, None] + np.round(np.arange(k) / k * step_h * 3600.0).astype("timedelta64[s]")[None, :]).ravel()
    return Clock(fine, np.repeat(np.nan_to_num(np.asarray(mw, dtype=float)), k), step_h / k, k, {n: None if v is None else np.repeat(np.asarray(v, dtype=float), k) for n, v in more.items()})


def in_years(when: np.ndarray, years) -> list:
    """Times of one calendar year moved to each of the years, by month, day and clock. The 29th of February falls out where there is none."""
    when = np.asarray(when, dtype="datetime64[s]")
    month = when.astype("datetime64[M]")
    rest = when - month.astype("datetime64[s]")
    out = []
    for y in years:
        m = month.astype("int64") % 12 + (int(y) - 1970) * 12
        got = m.astype("datetime64[M]").astype("datetime64[s]") + rest
        out.append((got, got.astype("datetime64[M]").astype("int64") == m))
    return out


def stops(c: Clock, starts: np.ndarray, ends: np.ndarray) -> np.ndarray:
    """The share of each step that lies inside any of the stops [start, end), on the same clock."""
    years = np.unique(c.t.astype("datetime64[Y]").astype("int64") + 1970)
    out, dt = np.zeros(len(c.t), np.float32), c.step_h * 3600.0
    length = np.asarray(ends, dtype="datetime64[s]") - np.asarray(starts, dtype="datetime64[s]")
    spans = []
    for got, ok in in_years(starts, years):
        spans += [(a, a + n) for a, n in zip(got[ok], length[ok])]
    last = None
    for a, b in sorted(spans):
        a = a if last is None or a > last else last                               # two stops that overlap count once
        if b <= a:
            continue
        last = b
        i, j = int(np.searchsorted(c.t, a, side="right")) - 1, int(np.searchsorted(c.t, b, side="left"))
        for k in range(max(i, 0), j):
            lo, hi = max((a - c.t[k]) / np.timedelta64(1, "s"), 0.0), min((b - c.t[k]) / np.timedelta64(1, "s"), dt)
            if hi > lo:
                out[k] += (hi - lo) / dt
    return np.minimum(out, 1.0)


def period_of(c: Clock, day_from: float, hours: tuple) -> np.ndarray:
    """0 for day, 1 for evening, 2 for night, for each step. hours: how long each lasts; the day begins at day_from."""
    h = ((c.t - c.t.astype("datetime64[D]")) / np.timedelta64(1, "s") / 3600.0 + c.step_h / 2.0 - day_from) % 24.0
    return np.where(h < hours[0], 0, np.where(h < hours[0] + hours[1], 1, 2)).astype(np.int8)


def nearest_speed(ws: np.ndarray, speeds) -> np.ndarray:
    """The number of the speed of a table that each wind speed belongs to: half way to the neighbours on each side; -1 where none is known."""
    s = np.asarray(speeds, dtype=float)
    return np.where(np.isfinite(ws), np.searchsorted((s[1:] + s[:-1]) / 2.0, np.nan_to_num(ws), side="right"), -1).astype(np.int16)


def count(c: Clock, turbines: list, weights, rules: list) -> dict:
    """The three figures of every rule and every kind of rule. weights: each turbine's part of the farm's output (they add up to 1).

    {"rules": [{"key", "name", "kind", "when", "hours" (turbine-hours), "by_itself_mwh", "only_mwh"}], "kinds": the same by kind, "all_mwh", "all_hours", "whole_mwh",
    "share": of the farm's output in each record}, all over the length of the series."""
    n, w = len(c.t), np.asarray(weights, dtype=float)
    kinds = list(dict.fromkeys(r.kind for r in rules))
    R, K = len(rules), len(kinds)
    e = (c.mw * c.step_h).astype(np.float64)
    own, own_h, only, kown, kown_h, konly = np.zeros(R), np.zeros(R), np.zeros(R), np.zeros(K), np.zeros(K), np.zeros(K)
    farm, all_h, total = np.zeros(n), 0.0, 0.0
    same = {k: np.asarray(r.share, dtype=np.float32) for k, r in enumerate(rules) if not callable(r.share)}
    for i in range(len(turbines)):
        top, second, who = np.zeros(n, np.float32), np.zeros(n, np.float32), np.full(n, -1, np.int16)
        by_kind = {}
        for k, r in enumerate(rules):
            s = same.get(k)
            if s is None:
                s = r.share(i)
                if s is None:
                    continue
                s = np.asarray(s, dtype=np.float32)
            own[k] += w[i] * float(e @ s)
            own_h[k] += float(s.sum(dtype=np.float64)) * c.step_h
            more = s > top
            second = np.where(more, top, np.maximum(second, s))
            who[more] = k
            top = np.where(more, s, top)
            q = kinds.index(r.kind)
            by_kind[q] = s if q not in by_kind else np.maximum(by_kind[q], s)
        back = e * (top - second)
        got = np.bincount(np.maximum(who, 0), weights=np.where(who >= 0, back, 0.0), minlength=R)
        only += w[i] * got[:R]
        for q, s in by_kind.items():
            kown[q] += w[i] * float(e @ s)
            kown_h[q] += float(s.sum(dtype=np.float64)) * c.step_h
            rest = [v for p, v in by_kind.items() if p != q]
            konly[q] += w[i] * float(e @ (top - (np.max(np.stack(rest), axis=0) if rest else 0.0)))
        farm += w[i] * top
        all_h += float(top.sum(dtype=np.float64)) * c.step_h
        total += w[i] * float(e @ top)
    rows = [{"key": r.key, "name": r.name, "kind": r.kind, "when": r.when, "hours": own_h[k], "by_itself_mwh": own[k], "only_mwh": only[k]} for k, r in enumerate(rules)]
    return {"rules": rows, "kinds": [{"kind": k, "name": KINDS.get(k, k), "n": sum(r.kind == k for r in rules), "hours": kown_h[q], "by_itself_mwh": kown[q], "only_mwh": konly[q]} for q, k in enumerate(kinds)],
            "all_mwh": total, "all_hours": all_h, "whole_mwh": float(e.sum()), "share": farm.reshape(-1, c.pieces).mean(axis=1)}
