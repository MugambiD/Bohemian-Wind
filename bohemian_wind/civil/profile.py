"""The level line of a road: how high the road runs above or below the ground along its length.

    least   sum over the stations of cost(cut or fill depth)
    so that |rise between two stations| <= steepest gradient x their distance
            |change of gradient between two stretches| <= their mean length / vertical radius

A linear programme (scipy, HiGHS). The cost of a metre of depth grows with the depth, because the side slopes widen the
section: three straight pieces stand for the curve (0 to 1 m, 1 to 3 m, deeper). The gradient limit is never broken: where
the ground is steeper than the limit, the road goes into cut or onto fill and the depth says how far.

To balance cut and fill, cut is made a little dearer or cheaper than fill until what is dug fills what is needed.

[COMPLIANCE] A first level line for quantities, not a design."""
from __future__ import annotations

import numpy as np

STEPS = ((0.0, 1.0), (1.0, 3.0), (3.0, None))        # depth ranges, m, each with its own price per metre


def _prices(width: float, side: float) -> list:
    """What a metre more of depth moves at the middle of each range: width + 2 x side x depth, relative to the width."""
    mids = (0.5, 2.0, 6.0)
    return [1.0 + 2.0 * side * d / width for d in mids]


def grade_line(s, ground, max_grade: float, *, width: float = 5.0, side_cut: float = 1.0, side_fill: float = 1.5, vertical_radius_m: float = 450.0,
               start: float | None = None, end: float | None = None, cut_weight: float = 0.5) -> np.ndarray:
    """Levels of the road at the stations s (m along it) over the ground levels there. max_grade: as a ratio (0.12).
    start, end: levels the ends must meet (default: the ground there, as near as the gradient allows).
    cut_weight: 0 to 1, what cut costs against fill (0.5: the same)."""
    from scipy.optimize import linprog  # noqa: PLC0415
    from scipy.sparse import coo_matrix  # noqa: PLC0415
    s, z = np.asarray(s, dtype=float), np.asarray(ground, dtype=float)
    n = len(s)
    if n < 2:
        return z.copy()
    ds = np.diff(s)
    k = len(STEPS)
    zero = float(z.mean())
    # unknowns: h (n), then cut pieces (k x n), then fill pieces (k x n): h - z = fill - cut
    c = np.zeros(n * (1 + 2 * k))
    tail = np.ones(n)
    tail[0] = tail[-1] = 50.0                                        # the ends tie in with the ground where they can
    dl = np.zeros(n)
    dl[:-1] += ds / 2
    dl[1:] += ds / 2
    w = float(np.clip(cut_weight, 0.02, 0.98))
    for j in range(k):
        c[n * (1 + j):n * (2 + j)] = 2 * w * _prices(width, side_cut)[j] * dl * tail
        c[n * (1 + k + j):n * (2 + k + j)] = 2 * (1 - w) * _prices(width, side_fill)[j] * dl * tail
    i = np.arange(n)
    rows = np.concatenate([i] * (1 + 2 * k))
    cols = np.concatenate([i + n * j for j in range(1 + 2 * k)])
    vals = np.concatenate([np.ones(n)] + [np.ones(n)] * k + [-np.ones(n)] * k)
    A_eq = coo_matrix((vals, (rows, cols)), shape=(n, len(c))).tocsr()
    m = np.arange(n - 1)
    up = coo_matrix((np.concatenate([np.ones(n - 1), -np.ones(n - 1)]), (np.concatenate([m, m]), np.concatenate([m + 1, m]))), shape=(n - 1, len(c)))
    A, b = [up, -up], [max_grade * ds, max_grade * ds]
    if n > 2 and vertical_radius_m > 0:
        q = np.arange(n - 2)
        a1, a2 = 1.0 / ds[:-1], 1.0 / ds[1:]
        bend = coo_matrix((np.concatenate([a1, -(a1 + a2), a2]), (np.concatenate([q, q, q]), np.concatenate([q, q + 1, q + 2]))), shape=(n - 2, len(c)))
        lim = (ds[:-1] + ds[1:]) / 2 / vertical_radius_m
        A += [bend, -bend]
        b += [lim, lim]
    from scipy.sparse import vstack  # noqa: PLC0415
    lo = np.concatenate([np.full(n, -np.inf)] + [np.zeros(n)] * (2 * k))
    hi = np.concatenate([np.full(n, np.inf)] + [np.full(n, np.inf if t is None else t - f) for f, t in STEPS] * 2)
    for at, level in ((0, start), (n - 1, end)):
        if level is not None:
            lo[at] = hi[at] = float(level) - zero
    r = linprog(c, A_ub=vstack(A).tocsr(), b_ub=np.concatenate(b), A_eq=A_eq, b_eq=z - zero, bounds=np.column_stack([lo, hi]), method="highs")
    if r.x is None:                                                  # both ends held at levels no legal gradient joins
        if end is not None:
            return grade_line(s, z, max_grade, width=width, side_cut=side_cut, side_fill=side_fill, vertical_radius_m=vertical_radius_m, start=start, cut_weight=cut_weight)
        raise ValueError(f"No level line was found: {r.message}")
    return r.x[:n] + zero


def gradients(s, level) -> np.ndarray:
    """Per cent along each stretch, uphill positive in the direction of the stations."""
    return 100.0 * np.diff(np.asarray(level, dtype=float)) / np.diff(np.asarray(s, dtype=float))
