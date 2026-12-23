"""Several goals at once: not one 'best' layout but the set of those where nothing gets better without something getting worse.

  two goals     each alone first, for the two ends; then the second goal is searched while the first may not fall below a
                floor, at even steps between the ends (the epsilon-constraint method, Haimes et al. 1971)
  three or more a weighted sum of the goals, each counted over its own span between the ends, for every even mix of weights

Every layout found is worked out again in full, and those that another one beats on every goal are left out. No goal is put
above another, and none of the layouts is marked as the best: that choice is the developer's.

[COMPLIANCE] Screening estimates for comparing layouts; not for financing decisions.
"""
from __future__ import annotations

import copy

import numpy as np

from . import OptimiseError, search


def better(goal: str, a: float, b: float) -> bool:
    return a < b if search.GOALS[goal][2] else a > b


def undominated(rows: list, goals: list, slack: float = 1e-9) -> list:
    """The rows (dicts with a figure for each goal) that no other row equals or beats on every goal, and beats on one."""
    sign = np.array([-1.0 if search.GOALS[g][2] else 1.0 for g in goals])
    v = np.array([[r[g] for g in goals] for r in rows], dtype=float) * sign
    keep = []
    for i in range(len(rows)):
        others = np.delete(v, i, axis=0)
        eps = slack * np.maximum(np.abs(v[i]), 1.0)
        beaten = ((others >= v[i] - eps).all(axis=1) & (others > v[i] + eps).any(axis=1)).any() if len(others) else False
        if not beaten and not any(np.allclose(v[i], v[k], rtol=slack, atol=slack) for k in keep):
            keep.append(i)
    return [rows[i] for i in keep]


def mixes(n: int, steps: int = 3) -> list:
    """Every way of sharing `steps` equal parts of weight among n goals."""
    if n == 1:
        return [(steps,)]
    return [(k, *rest) for k in range(steps, -1, -1) for rest in mixes(n - 1, steps - k)]


def front(problem: search.Problem, goals: list, points: int = 5, starts: int = 2, moves: int = 1500, seed: int = 1, seconds: float = 240.0, begin=None,
          log=lambda m: None) -> list:
    """The layouts between the goals: [{goal: figure, ..., "idx", "x", "y", "full", "from"}], first goal's best first."""
    goals = list(dict.fromkeys(goals))
    if not 2 <= len(goals) <= 4:
        raise OptimiseError("Choose two to four goals.")
    found, given = [], [list(b) for b in begin or []]
    parts = len(goals) + (points if len(goals) == 2 else len(mixes(len(goals))) - len(goals))
    each = seconds / parts

    def look(goal, floor, name, scales=None):
        q = copy.copy(problem)
        bars = problem.bars
        q.goal, q.floor, q.scales = goal, floor, scales or {}
        q.__post_init__()
        q.bars = bars
        worth = lambda b: q.score(np.array(b, int), float(q.farm.energy(b).sum()), float(q.points.free[b].sum()))      # noqa: E731
        warm = [f["idx"].tolist() for f in found] + given
        if floor or isinstance(goal, dict):                   # begin from the layouts already found that keep the floor, the best first
            warm = sorted((b for b in warm if np.isfinite(worth(b))), key=lambda b: -worth(b))
        r = search.run(q, starts=starts, moves=moves, seed=seed, seconds=each, begin=warm[:max(1, starts - 1)])
        full, idx = r["full"], r["idx"]
        m = problem.measures(idx, float(full["wake"].sum()), float(full["gross"].sum()), goals)
        # the floors are set with the fast model's own figures: they are kept with the same model
        f = problem.measures(idx, float(problem.farm.energy(idx).sum()), float(problem.points.free[idx].sum()), goals)
        found.append({**m, "fast": f, "idx": idx, "x": r["x"], "y": r["y"], "full": full, "from": name})
        log(f"{name}: " + ", ".join(f"{search.GOALS[g][0].lower()} {m[g]:,.1f}" for g in goals) + ".")

    for g in goals:
        look(g, {}, search.GOALS[g][0])
    a, b = goals[:2]
    if len(goals) == 2:
        top, low = found[0]["fast"][a], found[1]["fast"][a]
        for k in range(1, points + 1):
            v = top + (low - top) * k / (points + 1)
            try:
                look(b, {a: v}, f"{search.GOALS[b][0]}, keeping {100.0 * v / top if top else 0:.1f} % of the first goal" if not search.GOALS[a][2] else
                     f"{search.GOALS[b][0]}, the first goal at most {v:,.1f}")
            except OptimiseError:                             # no layout keeps this floor: the front has one point fewer
                log(f"Nothing found that keeps the first goal at {v:,.1f}.")
    else:
        spans = {g: max(abs(max(f[g] for f in found) - min(f[g] for f in found)), 1e-9) for g in goals}
        for w in mixes(len(goals)):
            if max(w) == sum(w):
                continue                                          # one goal alone: done above
            look({g: k / sum(w) for g, k in zip(goals, w) if k}, {}, "Weights " + " : ".join(str(k) for k in w), spans)
    out = undominated(found, goals)
    return sorted(out, key=lambda r: r[goals[0]], reverse=not search.GOALS[goals[0]][2])
