"""Instrument diagnostics: each anemometer set against what the others say it should read.

A cup that drags, ices up or drifts still gives plausible numbers, so range and stuck-value rules pass it. Its
neighbours on the mast give it away: for each cup a straight-line relation to every other cup is learned from the
mast's own records (medians, so the fault itself hardly moves it), and a stretch of records that sits well off that
relation is suggested for a look. Nothing is removed from the data: a suggestion is a suggestion.

The experiment (experiment()) plants faults in invented masts the method has not seen and counts, for this method and
for two baselines (simple rules; a physical check on the ratio between heights), the events found and the false
alerts. Its figures are the evidence the catalogue quotes; they are from invented data and prove no more than that.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .. import models as _models

MIN_RUN = 6                # records in a row (an hour at ten minutes) before a stretch is suggested
K_SIGMA = 4.0              # how far off the learned relation, in robust standard deviations
MIN_SPEED = 3.0            # below this cups disagree for honest reasons
MIN_RECORDS = 2000         # to learn a relation from
SHEAR = (-0.1, 0.6)        # the shear exponents that the physical check takes as possible


def _runs(flag: np.ndarray, min_len: int) -> np.ndarray:
    """True where flag holds for at least min_len records in a row."""
    out = np.zeros(len(flag), bool)
    edges = np.flatnonzero(np.diff(np.r_[0, flag.astype(np.int8), 0]))
    for a, b in zip(edges[::2], edges[1::2]):
        if b - a >= min_len:
            out[a:b] = True
    return out


def _fit(x: np.ndarray, y: np.ndarray) -> tuple:
    """Slope and intercept by medians of two halves of the speed range (resistant to a faulty stretch), and the robust
    spread of what is left."""
    ok = np.isfinite(x) & np.isfinite(y) & (x >= MIN_SPEED)
    if ok.sum() < MIN_RECORDS:
        return None
    xs, ys = x[ok], y[ok]
    mid = np.median(xs)
    lo, hi = xs <= mid, xs > mid
    slope = (np.median(ys[hi]) - np.median(ys[lo])) / max(np.median(xs[hi]) - np.median(xs[lo]), 1e-6)
    icpt = np.median(ys - slope * xs)
    res = ys - (slope * xs + icpt)
    sigma = 1.4826 * np.median(np.abs(res - np.median(res)))
    return float(slope), float(icpt), float(max(sigma, 0.05))


def learned(df: pd.DataFrame) -> pd.DataFrame:
    """Suggestions from the learned relations: a boolean frame like df. A cup is suggested where it sits off its
    relation to most of the other cups; with two cups only, both are suggested (which one is wrong cannot be told)."""
    cols = list(df.columns)
    v = {c: df[c].to_numpy(dtype=float) for c in cols}
    votes = {c: np.zeros(len(df), int) for c in cols}
    pairs = {c: 0 for c in cols}
    for c in cols:
        for o in cols:
            if o == c:
                continue
            fit = _fit(v[o], v[c])
            if fit is None:
                continue
            slope, icpt, sigma = fit
            off = np.abs(v[c] - (slope * v[o] + icpt)) > K_SIGMA * sigma
            off &= np.isfinite(v[c]) & np.isfinite(v[o]) & ((v[o] >= MIN_SPEED) | (v[c] >= MIN_SPEED))
            votes[c] += off
            pairs[c] += 1
    out = {}
    for c in cols:
        need = max(1, int(np.ceil(pairs[c] / 2.0 + 0.01))) if pairs[c] > 1 else 1
        out[c] = _runs(votes[c] >= need, MIN_RUN) if pairs[c] else np.zeros(len(df), bool)
    return pd.DataFrame(out, index=df.index)


def simple_rules(df: pd.DataFrame) -> pd.DataFrame:
    """Baseline 1: a value outside 0 to 60 m/s, or the very same value for an hour while it is not calm."""
    out = {}
    for c in df.columns:
        x = df[c].to_numpy(dtype=float)
        same = np.r_[False, np.abs(np.diff(x)) < 1e-9]
        stuck = _runs(same, MIN_RUN) & (np.nan_to_num(x) > 0.5)
        dead = _runs(np.nan_to_num(x, nan=1.0) <= 0.05, MIN_RUN)
        out[c] = stuck | dead | (x < 0) | (x > 60)
    return pd.DataFrame(out, index=df.index)


def physical(df: pd.DataFrame, heights: dict, shear: tuple = SHEAR) -> pd.DataFrame:
    """Baseline 2: the ratio between two heights against what a power law allows (shear exponent -0.1 to 0.6), for an
    hour or more, above 4 m/s. Both cups of the pair are suggested."""
    out = {c: np.zeros(len(df), bool) for c in df.columns}
    cols = sorted(df.columns, key=lambda c: heights[c])
    for i, lo in enumerate(cols):
        for hi in cols[i + 1:]:
            if heights[hi] <= heights[lo]:
                continue
            a, b = df[lo].to_numpy(dtype=float), df[hi].to_numpy(dtype=float)
            ok = np.isfinite(a) & np.isfinite(b) & ((a >= 4.0) | (b >= 4.0))
            ratio = np.where(ok, b / np.maximum(a, 0.1), np.nan)
            h = heights[hi] / heights[lo]
            bad = _runs(ok & ((ratio < h ** shear[0]) | (ratio > h ** shear[1])), MIN_RUN)
            out[lo] |= bad
            out[hi] |= bad
    return pd.DataFrame(out, index=df.index)


def stretches(flags: pd.DataFrame) -> list:
    """[{"sensor", "from", "to", "records"}] for every suggested stretch."""
    out = []
    for c in flags.columns:
        f = flags[c].to_numpy()
        edges = np.flatnonzero(np.diff(np.r_[0, f.astype(np.int8), 0]))
        for a, b in zip(edges[::2], edges[1::2]):
            out.append({"sensor": c, "from": str(flags.index[a]), "to": str(flags.index[b - 1]), "records": int(b - a)})
    return sorted(out, key=lambda s: s["from"])


# ---------- the experiment: planted faults in invented masts the method has not seen ----------

FAULTS = ("dead for 20 hours", "stuck for 30 hours", "dragging: 12 % low for 5 days", "offset: +0.8 m/s for 3 days", "iced: 40 % low for 12 hours")
HEIGHTS = {"ws_100m": 100.0, "ws_80m": 80.0, "ws_60m": 60.0, "ws_40m": 40.0}


def invented_mast(seed: int, days: int = 120) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    idx = pd.date_range("2025-01-01", periods=days * 144, freq="10min")
    n = len(idx)
    base = np.empty(n)
    base[0] = 7.0
    noise = rng.normal(0, 0.35, n)
    for i in range(1, n):                                     # a wind that wanders round 7.5 m/s
        base[i] = base[i - 1] + 0.02 * (7.5 - base[i - 1]) + noise[i]
    base = np.clip(base + 1.5 * np.sin(2 * np.pi * (idx.hour.to_numpy() - 15) / 24), 0.3, 28)
    alpha = np.clip(0.16 + 0.08 * np.sin(2 * np.pi * (idx.hour.to_numpy() - 3) / 24) + rng.normal(0, 0.02, n), 0.02, 0.4)
    return pd.DataFrame({c: np.round(np.clip(base * (h / 100.0) ** alpha * (1 + rng.normal(0, 0.012, n)), 0, None), 2) for c, h in HEIGHTS.items()}, index=idx)


def plant(df: pd.DataFrame, seed: int) -> tuple:
    """Plant each kind of fault once, in different cups and at different times. Returns (frame, events)."""
    rng = np.random.default_rng(seed + 1000)
    out, events = df.copy(), []
    n, cols = len(df), list(df.columns)
    slots = np.linspace(0.08, 0.86, len(FAULTS))
    for k, kind in enumerate(FAULTS):
        c = cols[int(rng.integers(len(cols)))]
        a = int(slots[k] * n) + int(rng.integers(0, 144))
        length = {0: 120, 1: 180, 2: 720, 3: 432, 4: 72}[k]
        s = slice(a, a + length)
        x = out[c].to_numpy().copy()
        if k == 0:
            x[s] = 0.0
        elif k == 1:
            x[s] = x[a]
        elif k == 2:
            x[s] = x[s] * 0.88
        elif k == 3:
            x[s] = x[s] + 0.8
        else:
            x[s] = x[s] * 0.60
        out[c] = np.round(x, 2)
        events.append({"kind": kind, "sensor": c, "a": a, "b": a + length})
    return out, events


def score(flags: pd.DataFrame, events: list) -> dict:
    """Events found (at least a fifth of the event's records suggested on its own cup) and false alerts (records
    suggested outside every event, any cup, as a share of all records)."""
    found = {}
    inside = {c: np.zeros(len(flags), bool) for c in flags.columns}
    for e in events:
        f = flags[e["sensor"]].to_numpy()[e["a"]:e["b"]]
        found[e["kind"]] = bool(f.mean() >= 0.2)
        for c in flags.columns:                               # a pair check may rightly point at the partner cup too
            inside[c][e["a"]:e["b"]] = True
    false = sum(int((flags[c].to_numpy() & ~inside[c]).sum()) for c in flags.columns)
    return {"found": found, "false_alert_pct": 100.0 * false / (len(flags) * len(flags.columns))}


def experiment(seeds=range(101, 109)) -> dict:
    """Eight invented masts with every fault planted, and the same eight with none: events found and false alerts for
    the learned method and the two baselines; and for each kind of fault whether the learned method does better, the
    same or worse than the better baseline."""
    methods = {"learned": learned, "simple rules": simple_rules, "physical": lambda d: physical(d, HEIGHTS)}
    found = {m: {k: 0 for k in FAULTS} for m in methods}
    false_faulty, false_clean = {m: [] for m in methods}, {m: [] for m in methods}
    n = 0
    for seed in seeds:
        clean = invented_mast(seed)
        faulty, events = plant(clean, seed)
        n += 1
        for m, fn in methods.items():
            s = score(fn(faulty), events)
            for k, hit in s["found"].items():
                found[m][k] += int(hit)
            false_faulty[m].append(s["false_alert_pct"])
            false_clean[m].append(score(fn(clean), [])["false_alert_pct"])
    verdict = {}
    for k in FAULTS:
        best = max(found["simple rules"][k], found["physical"][k])
        verdict[k] = "improved" if found["learned"][k] > best else "worse" if found["learned"][k] < best else "no change"
    return {"masts": n, "faults": list(FAULTS), "found": found, "verdict": verdict,
            "false_alert_pct": {m: round(float(np.mean(false_faulty[m])), 3) for m in methods},
            "false_alert_clean_pct": {m: round(float(np.mean(false_clean[m])), 3) for m in methods},
            "note": "Invented masts, not seen when the method's settings were chosen. No real measurements are in this test."}


_models.register(_models.Model(
    "cup_consistency", "ai", "Instrument diagnostics: each cup against the others",
    "A straight-line relation between every pair of anemometers, learned from the mast's own records by medians; stretches well off it are suggested for a look.",
    "Ten-minute mean wind speeds at two or more heights of one mast.",
    "Suggests, never removes. With two cups it cannot say which is wrong. Honest differences between heights (a low-level jet, a wake) can be suggested too.",
    "Seconds.", "MIT (part of Bohemian Wind)", "bohemian_wind/ai/diagnostics.py", label="Experimental",
    evidence="Planted faults in invented masts against two baselines (the tool's own example prints the count). No test on real measurements yet.",
    default=False, bundled=True, version=lambda: "1"))
