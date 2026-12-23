"""How far the wind map can be trusted, cell by cell: distance from the mast, height difference, steep ground.

The rule is the one the energy calculation uses for each turbine (energy.budget.horizontal_pct): so much for every
kilometre from the mast, for every 50 m of height between them and for the speed-up the map gives, and three times
as much where the ground round the mast or the cell is steep. Here it is drawn over the whole map, so that a
position is seen to be uncertain before a turbine is put there. With more than one mast, the cell takes the mast that
serves it best.

The terrain is put in one of four classes by two plain figures: the share of the ground within 3.5 km steeper than
30 %, and the height between its 5th and 95th percentile.

The rule's constants are developer assumptions for a screening flow model. They are not measured for the site: a
second mast, set against the first with "Test the flow models on your masts", says how large the error really is.
[COMPLIANCE] A screening aid. It is no uncertainty assessment for a lender.
"""
from __future__ import annotations

import numpy as np

from ..energy import budget

BANDS = (4.0, 6.0, 8.0, 12.0)            # per cent of wind speed, one standard deviation
CLASSES = (("flat", "Less than 1 % of the ground is steep and the heights lie within 50 m."),
           ("rolling", "Less than 2 % is steep."),
           ("hilly", "Up to 10 % is steep: a linear flow model is near its limit."),
           ("complex", "More than 10 % is steep: a linear flow model is outside its range, and an independent flow study is needed."))


def steep_share_map(grid, radius_m: float = budget.STEEP_RADIUS_M, limit_pct: float = budget.STEEP_LIMIT_PCT) -> np.ndarray:
    """Per cent of the ground within radius_m of every cell steeper than limit_pct, counting only cells of the map."""
    from scipy.signal import fftconvolve  # noqa: PLC0415
    n = int(radius_m // grid.res)
    d = np.arange(-n, n + 1) * grid.res
    disk = (np.hypot(d[None, :], d[:, None]) <= radius_m).astype(float)
    steep = (grid.slope_pct > limit_pct).astype(float)
    part, whole = fftconvolve(steep, disk, mode="same"), fftconvolve(np.ones(grid.shape), disk, mode="same")
    return np.clip(100.0 * part / np.maximum(whole, 1.0), 0.0, 100.0)


def terrain_class(steep_pct: float, relief_m: float) -> str:
    if steep_pct > budget.COMPLEX_SHARE_PCT:
        return "complex"
    if steep_pct >= 2.0:
        return "hilly"
    return "flat" if steep_pct < 1.0 and relief_m <= 50.0 else "rolling"


def relief_round(grid, x: float, y: float, radius_m: float = budget.STEEP_RADIUS_M) -> float:
    X, Y = grid.mesh()
    e = grid.elev[np.hypot(X - x, Y - y) <= radius_m]
    return float(np.percentile(e, 95) - np.percentile(e, 5)) if e.size else 0.0


def uncertainty_map(grid, mean_ws: np.ndarray, masts: list, steep: np.ndarray | None = None) -> dict:
    """One standard deviation, per cent of wind speed, of carrying the wind from the masts to every cell.
    masts: [{"x", "y"}] in metres on the grid. mean_ws: the wind map. Returns pct, nearest (index of the mast that
    serves each cell best), steep, distance_km and height_m to that mast."""
    X, Y = grid.mesh()
    steep = steep_share_map(grid) if steep is None else steep
    best = None
    for i, m in enumerate(masts):
        r, c = grid.index(m["x"], m["y"])
        dist, dz = np.hypot(X - m["x"], Y - m["y"]) / 1000.0, np.abs(grid.elev - float(grid.sample(m["x"], m["y"])))
        speed = np.abs(np.asarray(mean_ws) / float(np.asarray(mean_ws)[r, c]) - 1.0) * 100.0
        pct = np.sqrt(budget.H_BASE_PCT ** 2 + (budget.H_PER_KM_PCT * dist) ** 2 + (budget.H_PER_50M_PCT * dz / 50.0) ** 2 + (budget.H_SPEEDUP_SHARE * speed) ** 2)
        pct = np.where((steep > budget.COMPLEX_SHARE_PCT) | (steep[r, c] > budget.COMPLEX_SHARE_PCT), budget.H_COMPLEX_FACTOR * pct, pct)
        if best is None:
            best = {"pct": pct, "nearest": np.zeros(grid.shape, int), "distance_km": dist, "height_m": dz}
        else:
            w = pct < best["pct"]
            best = {"pct": np.where(w, pct, best["pct"]), "nearest": np.where(w, i, best["nearest"]), "distance_km": np.where(w, dist, best["distance_km"]),
                    "height_m": np.where(w, dz, best["height_m"])}
    best["steep"] = steep
    return best
