"""How far a CFD result can be trusted as a solution: has it settled, and does it depend on the size of the cells?

A CFD run gives a picture whether or not it has finished, and a coarse mesh gives a picture as smooth as a fine one.
Two checks belong to every run before its wind is used:

settled       the wind round hub height has stopped moving between the last two results written. A direction that has
              not settled is counted with the share of the year's energy its wind brings.
cell size     one wind direction is solved on two or three cell sizes. From three, the observed order of convergence,
              the value an endlessly fine mesh would give and the grid convergence index (GCI) follow; from two, the
              difference between them with a wide safety factor. The method is Roache's, in the form of Celik and
              others (2008), Journal of Fluids Engineering 130, 078001.

Neither check says that the model is right for the site: a settled solution on a fine mesh can still be wrong about
the wind. Only measurements say that.
"""
from __future__ import annotations

import math

import numpy as np

SAFETY_THREE, SAFETY_TWO = 1.25, 3.0
ORDER_TWO = 1.0                   # the order assumed when only two meshes were run: turbulence is solved first-order upwind
ORDER_LIMITS = (0.5, 3.0)         # an observed order outside this is not used as found
SOME_PCT, MUCH_PCT = 5.0, 20.0    # share of energy in directions that did not settle
GOOD_PCT, FAIR_PCT = 2.0, 5.0     # cell-size uncertainty of the wind ratio


def gci(fine, middle, coarse, h) -> dict:
    """Grid convergence from three meshes. h: the three cell sizes, fine first. All values may be arrays."""
    f1, f2, f3 = (np.asarray(v, dtype=float) for v in (fine, middle, coarse))
    h1, h2, h3 = (float(v) for v in h)
    if not h1 < h2 < h3:
        raise ValueError("The cell sizes must grow from the first to the third.")
    r21, r32 = h2 / h1, h3 / h2
    e21, e32 = f2 - f1, f3 - f2
    with np.errstate(divide="ignore", invalid="ignore"):
        q = np.where(np.abs(e21) > 0, e32 / np.where(e21 == 0, np.nan, e21), np.nan)
    s = np.sign(q)
    p = np.full(np.broadcast(f1, f2, f3).shape, 2.0)
    for _ in range(200):
        with np.errstate(divide="ignore", invalid="ignore"):
            p = np.abs(np.log(np.abs(q)) + np.log((r21 ** p - s) / (r32 ** p - s))) / math.log(r21)
        p = np.where(np.isfinite(p), p, np.nan)
    used = np.clip(np.where(np.isfinite(p), p, ORDER_TWO), *ORDER_LIMITS)
    with np.errstate(divide="ignore", invalid="ignore"):
        ext = (r21 ** used * f1 - f2) / (r21 ** used - 1.0)
        rel = np.abs((f1 - f2) / f1)
        index = 100.0 * SAFETY_THREE * rel / (r21 ** used - 1.0)
    return {"order": p, "order_used": used, "extrapolated": ext, "change_pct": 100.0 * rel, "gci_pct": index, "oscillating": s < 0}


def two_mesh(fine, coarse, h_fine: float, h_coarse: float) -> np.ndarray:
    """The same index from two meshes: the order is assumed and the safety factor is 3."""
    r = float(h_coarse) / float(h_fine)
    if r <= 1.0:
        raise ValueError("The second mesh must be coarser than the first.")
    f1, f2 = np.asarray(fine, dtype=float), np.asarray(coarse, dtype=float)
    return 100.0 * SAFETY_TWO * np.abs((f1 - f2) / f1) / (r ** ORDER_TWO - 1.0)


def settled(infos: list, energy_share=None) -> dict:
    """What of a run has settled. infos: how each direction's solution went (cfd.json). energy_share: the share of the
    wind's energy from each direction; equal shares when not given."""
    n = len(infos)
    w = np.full(n, 1.0 / max(n, 1)) if energy_share is None else np.asarray(energy_share, dtype=float) / max(float(np.sum(energy_share)), 1e-12)
    bad = [i for i, s in enumerate(infos) if s is not None and not s.get("stable", s.get("converged"))]
    gone = [i for i, s in enumerate(infos) if s is None]
    share = 100.0 * float(w[bad + gone].sum()) if bad or gone else 0.0
    state = "settled" if not bad and not gone else "mostly settled" if share <= SOME_PCT else "partly settled" if share <= MUCH_PCT else "not settled"
    text = {"settled": "Every wind direction settled.",
            "mostly settled": f"{len(bad) + len(gone)} of {n} wind directions had not settled; they bring {share:.0f} % of the wind's energy.",
            "partly settled": f"{len(bad) + len(gone)} of {n} wind directions had not settled, and they bring {share:.0f} % of the wind's energy: use this map to look, not to choose positions.",
            "not settled": f"This run has not settled: {len(bad) + len(gone)} of {n} wind directions were still moving, with {share:.0f} % of the wind's energy. Its figures are not a result. "
                           "Run it longer or on smaller cells."}[state]
    return {"state": state, "energy_share_pct": share, "directions": bad + gone, "text": text}


def mesh_words(gci_pct: float) -> str:
    return ("little affected by the size of the cells" if gci_pct <= GOOD_PCT else "somewhat affected by the size of the cells" if gci_pct <= FAIR_PCT
            else "still governed by the size of the cells: a finer run may give another answer")
