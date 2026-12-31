"""Two wind maps of one site set against each other: where two flow methods agree, where they part, and by how much.

Both maps are brought to the same cells at the same height. A cell that one of them does not cover is left blank,
never filled. A difference says that the methods disagree there; it does not say which is right. Only a measurement
that neither map was tied to can say that.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

import numpy as np

from ..definitions import start
from ..notices import FOOT

AGREE_PCT = start("maps_agree")          # within this: close agreement
LOOK_PCT = start("maps_differ")          # between the two: review; beyond this: investigate (a second mast, a finer model)
# Both are provisional screening bands. Two maps that agree may both be wrong: agreement between
# models is not accuracy against measurements.


class CompareError(RuntimeError):
    pass


def on_grid_of(a, b) -> np.ndarray:
    """b's mean wind speed on a's cells; NaN where b has no cell."""
    X, Y = np.meshgrid(a.grid.x, a.grid.y)
    half = b.grid.res / 2.0
    inside = (X >= b.grid.x[0] - half) & (X <= b.grid.x[-1] + half) & (Y >= b.grid.y[0] - half) & (Y <= b.grid.y[-1] + half)
    out = np.full(X.shape, np.nan)
    xi = np.clip(X[inside], b.grid.x[0], b.grid.x[-1])
    yi = np.clip(Y[inside], b.grid.y[0], b.grid.y[-1])
    out[inside] = b.grid.sample(xi, yi, b.mean_ws)
    return out


def compare(a, b, points: list | None = None, name_a: str = "A", name_b: str = "B") -> dict:
    """a, b: flow.fields.WindField. points: [{"name", "x", "y"}] to read both maps at (turbines, a second mast)."""
    if abs(a.height_m - b.height_m) > 0.5:
        raise CompareError(f"The two maps are at different heights ({a.height_m:g} m and {b.height_m:g} m): compare them at one height.")
    wb = on_grid_of(a, b)
    wa = np.where(np.isfinite(a.mean_ws), a.mean_ws, np.nan)
    both = np.isfinite(wa) & np.isfinite(wb)
    if not both.any():
        raise CompareError("The two maps do not overlap anywhere.")
    diff = np.where(both, wb - wa, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        pct = np.where(both, 100.0 * (wb - wa) / wa, np.nan)
    v = pct[both]
    rows = []
    for p in points or []:
        if not a.grid.inside(p["x"], p["y"]):
            rows.append({"name": p["name"], "a": None, "b": None, "diff_ms": None, "diff_pct": None})
            continue
        va = float(a.grid.sample(p["x"], p["y"], a.mean_ws))
        r, c = a.grid.index(p["x"], p["y"])
        vb = float(wb[r, c]) if np.isfinite(wb[r, c]) else None
        rows.append({"name": p["name"], "a": round(va, 3), "b": None if vb is None else round(vb, 3),
                     "diff_ms": None if vb is None else round(vb - va, 3),
                     "diff_pct": None if vb is None else round(100.0 * (vb - va) / va, 2)})
    return {"name_a": name_a, "name_b": name_b, "height_m": float(a.height_m), "cells": int(both.size),
            "cells_compared": int(both.sum()), "blank_share_pct": round(100.0 * float((~both).mean()), 2),
            "mean_a": float(np.nanmean(wa[both])), "mean_b": float(np.nanmean(wb[both])),
            "mean_diff_pct": float(v.mean()), "mean_abs_diff_pct": float(np.abs(v).mean()),
            "p5_pct": float(np.percentile(v, 5)), "p95_pct": float(np.percentile(v, 95)), "max_abs_pct": float(np.abs(v).max()),
            "max_abs_ms": float(np.nanmax(np.abs(diff))),
            "agree_share_pct": round(100.0 * float((np.abs(v) <= AGREE_PCT).mean()), 1),
            "look_share_pct": round(100.0 * float((np.abs(v) > LOOK_PCT).mean()), 1),
            "review_share_pct": round(100.0 * float(((np.abs(v) > AGREE_PCT) & (np.abs(v) <= LOOK_PCT)).mean()), 1),
            "points": rows, "_pct": pct, "_b_on_a": wb}


def difference_map(a, result: dict, path, turbines: list | None = None) -> Path:
    """B minus A in per cent of A, blank where either is missing."""
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    pct = result["_pct"]
    lim = float(max(LOOK_PCT, min(30.0, np.nanpercentile(np.abs(pct), 99)))) if np.isfinite(pct).any() else LOOK_PCT
    g = a.grid
    ext = [g.x[0] / 1000 - g.res / 2000, g.x[-1] / 1000 + g.res / 2000, g.y[0] / 1000 - g.res / 2000, g.y[-1] / 1000 + g.res / 2000]
    fig, ax = plt.subplots(figsize=(8.4, 7.2), dpi=120)
    ax.set_facecolor("#e9e9ec")                                    # blank cells show as grey, not as agreement
    im = ax.imshow(pct, origin="lower", extent=ext, cmap="RdBu_r", vmin=-lim, vmax=lim, interpolation="nearest")
    try:
        ax.contour(g.x / 1000, g.y / 1000, g.elev, levels=8, colors="#555", linewidths=0.4, alpha=0.5)
    except Exception:  # noqa: BLE001
        pass
    for t in turbines or []:
        ax.plot(t["x"] / 1000, t["y"] / 1000, "o", ms=5, mfc="white", mec="black", mew=1.2)
    ax.plot(0, 0, "^", ms=8, mfc="black", mec="white")
    ax.set_xlabel("km east of the reference point")
    ax.set_ylabel("km north of the reference point")
    title = f"{result['name_b']} minus {result['name_a']}, at {result['height_m']:g} m"
    ax.set_title("\n".join(textwrap.wrap(title, 58)), loc="left", fontsize=12, fontweight="bold")     # long model names wrap
    cb = fig.colorbar(im, ax=ax, shrink=0.8)
    cb.set_label("Difference, % of the first map (grey: not covered by both)")
    fig.text(0.01, 0.01, FOOT + " "
             "A difference shows where the methods part, not which is right.", fontsize=7, color="#555")
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    fig.savefig(path)
    plt.close(fig)
    return Path(path)
