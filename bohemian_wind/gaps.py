"""Gaps in a mast's record, rebuilt from its other cups: with the error each way of doing it makes on this very mast.

A gap at one height can be rebuilt while other cups of the mast turn. How well depends on the mast, so nothing is
assumed: blocks of complete records are hidden, each method rebuilds them from what it is allowed to see, and what
comes out is set against what was measured. The method with the smallest error in the mean of a hidden block is the one
proposed; where a simpler method does as well, the simpler one is.

Two things are kept honest. A cup that reads a small part of its neighbours for hours still counts as measured, and
teaches nothing (odd_cup.py): a relation learned from it is a relation to a fault. And where another cup was silent in
the real gaps, it is hidden in the test as well, so that the error shown is that of the cups that were left.

A gap before a cup's first good record, or after its last, is listed like any other. It is rebuilt only when asked for,
and its records carry a mark of their own: nothing on the far side of it shows that the cup came back as it was.

The measured record is never touched. A rebuilt series is a series of its own, every rebuilt record is marked, and data
recovery is counted from the measured records alone. A gap in which the whole mast is silent stays a gap here: only
another mast or a long-term reference can speak of it.

[COMPLIANCE] A screening aid. Rebuilt records are estimates, not measurements, and not for financing decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

import numpy as np
import pandas as pd

from . import models as _models
from . import odd_cup

STEP = pd.Timedelta("10min")
LEAST = 2000                        # records in common before a relation is trusted: two weeks
CALM = 0.5                          # m/s: below this a ratio says nothing
SECTORS, PARTS = 12, 4              # the finer ratio: twelve wind sectors, four parts of the day
HOLD = 300                          # records that weigh as much as the one factor in a sector and part of the day
NEAR = 40                           # most similar records that are averaged
SAMPLE = 20_000                     # records kept to look for similar ones in
MARGIN = pd.Timedelta("1D")         # what lies this close to a hidden block is hidden from the methods too
LENGTHS = {"6 hours": 36, "1 day": 144, "1 week": 1008, "1 month": 4320, "3 months": 12960}
WORTH = 0.25                        # percentage points of the block's mean that a finer method must win to be proposed
ORDER = ("one factor", "straight line", "sector and hour", "all cups", "similar records")          # from simple to fine; the last is learned
SAYS = {"one factor": "one factor to the nearest cup", "straight line": "a straight line to the nearest cup", "sector and hour": "a factor by wind sector and part of the day",
        "all cups": "least squares on every cup of the mast", "similar records": "the mean of the most similar records (learned)"}
LEARNERS: dict = {}                 # {key: model}: learned methods that were added (models.py)


class GapError(ValueError):
    pass


def order() -> tuple:
    """Every way of rebuilding, from simple to fine, with those that were added at the end."""
    return (*ORDER, *LEARNERS)


def take_in(model) -> None:
    """A learned method that was added: it learns the target cup's share of the nearest cup from the shape of the profile, the hour and the direction."""
    LEARNERS[model.key] = model
    SAYS[model.key] = f"{model.name} (learned, added)"


@dataclass
class Mast:
    """Wind speeds by cup, their heights, and one direction, on a regular clock."""
    speeds: pd.DataFrame
    heights: dict
    direction: pd.Series | None = None
    part: np.ndarray = field(init=False)
    sector: np.ndarray = field(init=False)

    def __post_init__(self):
        t = self.speeds.index
        self.part = (t.hour.to_numpy() * PARTS // 24).astype(int)
        d = self.direction.reindex(t).to_numpy(float) if self.direction is not None else np.full(len(t), np.nan)
        self.sector = np.where(np.isfinite(d), np.round(d / (360.0 / SECTORS)) % SECTORS, -1).astype(int)
        self.wd = d

    @cached_property
    def doubt(self) -> pd.DataFrame:
        """The records that count as measured and teach nothing: worked out at the first use, and once."""
        return odd_cup.doubtful(self.speeds, self.heights)

    @cached_property
    def good(self) -> pd.DataFrame:
        """The speeds without them."""
        return self.speeds.mask(self.doubt)


def companions(m: Mast, target: str) -> list:
    """The other cups, the nearest in height first; of two as near, the one with more records."""
    n = m.good.notna().sum()
    return sorted((c for c in m.speeds.columns if c != target), key=lambda c: (abs(m.heights[c] - m.heights[target]), -int(n[c])))


# ---------- the methods: each learns from the records it is given and answers for the others ----------

def _one_factor(x, y, learn):
    ok = learn & np.isfinite(x) & np.isfinite(y) & (x >= CALM)
    if ok.sum() < LEAST:
        return None
    return float(y[ok].sum() / x[ok].sum())


def rebuild(m: Mast, target: str, learn: np.ndarray, want: np.ndarray, method: str, seed: int = 1, silent: tuple = ()) -> np.ndarray:
    """The target cup's speeds at the wanted records, learned from the records in learn. Blank where the method cannot say.
    silent: cups that are taken as silent at the wanted records, whatever they measured there."""
    v = m.good
    y = v[target].to_numpy(float)
    out = np.full(len(y), np.nan)
    for c in companions(m, target):                                    # the nearest cup first; what it cannot say is left to the next
        left = want & np.isnan(out)
        if not left.any():
            break
        x = v[c].to_numpy(float)
        if c in silent:
            x = np.where(want, np.nan, x)
        f = _one_factor(x, y, learn)
        if f is None:
            continue
        ok = learn & np.isfinite(x) & np.isfinite(y)
        if method == "one factor":
            est = f * x
        elif method == "straight line":
            xm, ym = x[ok].mean(), y[ok].mean()
            slope = float(((x[ok] - xm) * (y[ok] - ym)).sum() / ((x[ok] - xm) ** 2).sum())
            est = ym + slope * (x - xm)
        elif method == "sector and hour":
            key = np.where(m.sector >= 0, m.sector * PARTS + m.part, -1)
            use = ok & (key >= 0) & (x >= CALM)
            n = SECTORS * PARTS
            sx, sy, k = (np.bincount(key[use], w, n) for w in (x[use], y[use], None))
            fine = (sy + HOLD * f * (sx / np.maximum(k, 1))) / np.maximum(sx + HOLD * (sx / np.maximum(k, 1)), 1e-9)
            fine = np.where(k > 0, fine, f)
            est = np.where(key >= 0, fine[np.maximum(key, 0)], f) * x
        else:
            est = _many(m, target, learn, left, method, seed, silent)
        got = left & np.isfinite(est)
        out[got] = np.maximum(est[got], 0.0)
    return out


def _many(m: Mast, target: str, learn: np.ndarray, want: np.ndarray, method: str, seed: int, silent: tuple = ()) -> np.ndarray:
    """The two methods that look at every cup at once, for each set of cups that turns where a value is wanted."""
    v, others = m.good, companions(m, target)
    X, y = v[others].to_numpy(float), v[target].to_numpy(float)
    est = np.full(len(y), np.nan)
    there = np.isfinite(X)
    for i, c in enumerate(others):
        if c in silent:
            there[:, i] &= ~want
    t = m.speeds.index
    turn = 2 * np.pi * (t.hour.to_numpy() + t.minute.to_numpy() / 60.0) / 24.0
    codes = there @ (1 << np.arange(len(others)))
    for code in np.unique(codes[want]):
        if code == 0:
            continue
        cols = [i for i in range(len(others)) if code >> i & 1]
        rows = want & (codes == code)
        ok = learn & np.isfinite(y) & there[:, cols].all(axis=1)
        if ok.sum() < LEAST:
            continue
        wd = np.radians(np.where(np.isfinite(m.wd), m.wd, 0.0))
        if method == "all cups":
            A = np.column_stack([np.ones(len(y)), X[:, cols], X[:, cols[0]] * np.cos(turn), X[:, cols[0]] * np.sin(turn)])
            coef, *_ = np.linalg.lstsq(A[ok], y[ok], rcond=None)
            est[rows] = A[rows] @ coef
        else:
            from scipy.spatial import cKDTree  # noqa: PLC0415
            first = X[:, cols[0]]
            base = np.maximum(first, CALM)
            shape = np.column_stack([np.log(base), *(X[:, i] / base for i in cols[1:]), 0.15 * np.cos(turn), 0.15 * np.sin(turn), 0.15 * np.cos(wd), 0.15 * np.sin(wd)])
            pick = np.flatnonzero(ok & (first >= CALM))
            if len(pick) < LEAST:
                continue
            if len(pick) > SAMPLE:
                pick = np.sort(np.random.default_rng(seed).choice(pick, SAMPLE, replace=False))
            ratio = y[pick] / base[pick]
            if method in LEARNERS:
                own = LEARNERS[method]
                est[rows] = _models.checked(own, own.adapter(shape[pick], ratio)(shape[rows]), (int(rows.sum()),), "the records to rebuild", 0.0) * base[rows]
                continue
            tree = cKDTree(shape[pick])
            _, near = tree.query(shape[rows], k=NEAR)
            est[rows] = ratio[near].mean(axis=1) * base[rows]
    return est


# ---------- the test on hidden blocks ----------

def blocks(y: np.ndarray, length: int, n: int, seed: int = 1, full: float = 0.9) -> list:
    """Starts of n blocks with measured records in nine tenths of them at least, spread evenly over the record."""
    if len(y) < 3 * length:
        return []
    have = np.concatenate([[0], np.cumsum(np.isfinite(y))])
    share = (have[length:] - have[:-length]) / length
    good = np.flatnonzero(share >= full)
    if not len(good):
        return []
    rng = np.random.default_rng(seed)
    edges = np.linspace(0, len(good), n + 1).astype(int)
    return sorted({int(good[rng.integers(a, b)]) for a, b in zip(edges[:-1], edges[1:]) if b > a})


def silences(m: Mast, target: str, want: np.ndarray, most: int = 3) -> list:
    """Which other cups were silent at the wanted records: [(the silent cups, share of the records)], the commonest first, the
    rare ones left out. A record in which every other cup was silent cannot be rebuilt and is not counted."""
    others = companions(m, target)
    codes = m.good[others].notna().to_numpy() @ (1 << np.arange(len(others)))
    codes = codes[want & (codes > 0)]
    if not len(codes):
        return [((), 1.0)]
    k, n = np.unique(codes, return_counts=True)
    top = [i for i in np.argsort(-n, kind="stable")[:most] if n[i] >= 0.05 * len(codes)] or [int(np.argmax(n))]
    return [(tuple(c for i, c in enumerate(others) if not k[j] >> i & 1), float(n[j] / n[top].sum())) for j in top]


def _dealt(shares: list, n: int) -> list:
    """The silent cups for each of n blocks, by their shares and spread over the record."""
    due, out = [0.0] * len(shares), []
    for _ in range(n):
        due = [d + s for d, (_, s) in zip(due, shares)]
        i = int(np.argmax(due))
        due[i] -= 1.0
        out.append(shares[i][0])
    return out


def try_out(m: Mast, target: str, lengths: dict | None = None, per_length: int = 12, methods=ORDER, seed: int = 1, like: list | None = None) -> list:
    """Every hidden block with what each method makes of it: [{"length", "from", "method", "error_pct", "rmse", …}].
    like: silences() of the real gaps. In each hidden block the same cups are silent as in one of them, by their shares."""
    y = m.good[target].to_numpy(float)
    t = m.speeds.index
    rows = []
    margin = int(MARGIN / STEP)
    for name, length in (lengths or LENGTHS).items():
        at = blocks(y, length, per_length, seed)
        for a, silent in zip(at, _dealt(like or [((), 1.0)], len(at))):
            hide = np.zeros(len(y), bool)
            hide[a:a + length] = True
            near = np.zeros(len(y), bool)
            near[max(a - margin, 0):a + length + margin] = True
            learn, want = ~near & np.isfinite(y), hide & np.isfinite(y)
            got = {k: rebuild(m, target, learn, want, k, seed, silent) for k in methods}
            both = want & np.logical_and.reduce([np.isfinite(g) for g in got.values()])            # every method judged on the same records
            if both.sum() < 0.5 * length:
                continue
            true = y[both]
            mean = float(true.mean())
            if mean < CALM:
                continue
            for k, g in got.items():
                e = g[both]
                rows.append({"length": name, "from": str(t[a]), "method": k, "records": int(both.sum()), "measured_ms": mean, "error_pct": 100.0 * (float(e.mean()) / mean - 1.0),
                             "cube_error_pct": 100.0 * (float((e ** 3).mean()) / float((true ** 3).mean()) - 1.0), "rmse_ms": float(np.sqrt(((e - true) ** 2).mean())),
                             "month": int(t[a + length // 2].month), "silent": list(silent)})
    return rows


def judge(rows: list) -> dict:
    """{method: {"mean_abs_error_pct", "worst_pct", "rmse_ms", "by_length"}} and the method to propose: the simplest that no
    finer one beats by more than what is worth having. One that was added is shown beside them and never proposed by itself."""
    if not rows:
        return {"methods": {}, "propose": None}
    d = pd.DataFrame(rows)
    d["abs"] = d["error_pct"].abs()
    out = {}
    for k in order():
        q = d[d["method"] == k]
        if len(q):
            out[k] = {"blocks": len(q), "mean_abs_error_pct": float(q.groupby("length")["abs"].mean().mean()), "bias_pct": float(q["error_pct"].mean()), "worst_pct": float(q["abs"].max()),
                      "cube_abs_error_pct": float(q["cube_error_pct"].abs().mean()), "rmse_ms": float(q["rmse_ms"].mean()), "by_length": {n: float(v) for n, v in q.groupby("length", sort=False)["abs"].mean().items()}}
    best = None
    for k in (k for k in out if k not in LEARNERS):                    # in the order from simple to fine
        if best is None or out[k]["mean_abs_error_pct"] < out[best]["mean_abs_error_pct"] - WORTH:
            best = k
    return {"methods": out, "propose": best}


# ---------- the gaps of a record ----------

INSIDE, START, END = "", "start", "end"


def gaps(y: pd.Series, others: pd.DataFrame) -> list:
    """Every gap of a cup in the record of its mast: from, to, records missing, how many of them another cup measured, and "edge": "start"
    before the cup's first good record, "end" after its last, "" between them."""
    miss = y.isna().to_numpy()
    e = np.flatnonzero(np.diff(np.r_[0, miss.astype(np.int8), 0]))
    some = others.reindex(y.index).notna().any(axis=1).to_numpy()
    n = len(y)
    return [{"from": y.index[a], "to": y.index[b - 1], "records": int(b - a), "others_turned": int(some[a:b].sum()), "edge": START if a == 0 else END if b == n else INSIDE} for a, b in zip(e[::2], e[1::2])]


def wanted(m: Mast, target: str, longest: int | None = None, edges: bool = False) -> np.ndarray:
    """The records of the gaps that are to be rebuilt: those up to the longest, and at the two ends of the cup's record only when asked for."""
    y = m.speeds[target]
    want = np.zeros(len(y), bool)
    for g in gaps(y, m.good.drop(columns=target)):
        if (longest is None or g["records"] <= longest) and (edges or not g["edge"]):
            want[y.index.get_loc(g["from"]):y.index.get_loc(g["to"]) + 1] = True
    return want


def fill(m: Mast, target: str, method: str, longest: int | None = None, seed: int = 1, edges: bool = False) -> pd.DataFrame:
    """A series of its own: measured where measured, rebuilt where another cup turned, blank elsewhere, with a mark on every rebuilt record
    ("rebuilt"), and a second one on those before the cup's first good record or after its last ("at_edge")."""
    if method not in order():
        raise GapError(f"Unknown method: {method}")
    y = m.speeds[target]
    want = wanted(m, target, longest, edges)
    est = rebuild(m, target, m.good[target].notna().to_numpy(), want, method, seed)
    made = want & np.isfinite(est)
    first, last = y.first_valid_index(), y.last_valid_index()
    edge = np.ones(len(y), bool) if first is None else np.asarray((y.index < first) | (y.index > last))
    return pd.DataFrame({"measured": y, "with_rebuilt": np.where(made, np.round(est, 3), y.to_numpy(float)), "rebuilt": made, "at_edge": made & edge}, index=y.index)


def recovery(y: pd.Series) -> float:
    """Data recovery in per cent of the record's span, from measured records alone. A rebuilt record is never counted."""
    return 100.0 * float(y.notna().mean()) if len(y) else 0.0
