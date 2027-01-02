"""Where wind turbines can be seen from: the zone of theoretical visibility.

For every cell of the terrain round a wind farm: how many hubs and how many blade tips stand in view of a person there,
how much of the largest turbine shows, and how large it looks. It works on bare terrain with the curve of the earth and the
bending of light. Trees, hedges and buildings are left out unless a surface model is given, so more is shown than most
people would see: theoretical visibility says where a turbine cannot be seen, and where it might be.

Method. Light travels both ways: a tip that can be seen from a cell is a tip that can see the eye in that cell. So each
turbine is taken as the viewpoint, once for each height on it. Rays go out from it, half a cell apart at the edge of the
map, with the ground read every half cell. Along a ray the steepest line up to any ground so far is kept (one running maximum). A cell sees the point when the
line from the point to the eye there passes above it. That is one pass over the terrain for a turbine instead of one line
for every cell, and it is as exact as the terrain between the cells.

  drop of the ground below a level line at distance s:   s² (1 - 2 k) / (2 r),  r the radius of the earth (6,367 km), k the
  bending of light in the air: 0.075, both as the Scottish guidance on wind farms has them. That is 6.7 m at 10 km

The size of a turbine is the angle from the lowest height on it that shows to the blade tip, seen from the eye. It is known
in steps: LEVELS heights are tried. Heights between two of them are not told apart, and the lower one counts.

The lines from single viewpoints (from_points) are walked directly over the terrain, half a cell at a time.

Sources: Scottish Natural Heritage, Visual representation of wind farms, version 2.2, February 2017 (eye at 2 m, curve and
refraction, annex D). The radial sweep: W. R. Franklin, C. K. Ray and S. Mehta, Geometric algorithms for siting of air
defense missile batteries, 1994 (the R3 and R2 methods).

[COMPLIANCE] A screening on terrain heights of 30 m cells or coarser. It says nothing about how a view is valued, and it is
no landscape and visual assessment.
"""
from __future__ import annotations

import hashlib
from collections import OrderedDict

import numpy as np

EARTH_M = 6_367_000.0
REFRACTION = 0.075
EYE_M = 2.0
LEVELS = 8
STEP_CELLS = 0.5                          # along a ray, and from ray to ray at the edge, in cells


def drop(s, k: float = REFRACTION):
    """How far the ground lies below a level line at a distance, metres."""
    return np.asarray(s, dtype=float) ** 2 * (1.0 - 2.0 * k) / (2.0 * EARTH_M)


def horizon_m(height_m: float, k: float = REFRACTION) -> float:
    """How far away the sea or a level plain meets the sky from a height."""
    return float(np.sqrt(2.0 * EARTH_M * height_m / (1.0 - 2.0 * k)))


def _heights(hub_m: float, rotor_m: float, n: int = LEVELS) -> np.ndarray:
    """The heights tried on a turbine, from the foot to the blade tip; the hub is the third from the top."""
    below = np.linspace(0.0, hub_m, n - 2)
    return np.r_[below, hub_m + rotor_m / 4.0, hub_m + rotor_m / 2.0]


def seen_from_cells(grid, x0: float, y0: float, heights, radius_m: float, eye_m: float = EYE_M, k: float = REFRACTION, cover=None) -> tuple:
    """For one turbine at (x0, y0): (rows, columns, seen[height, row, column], distance[row, column]) for the part of the
    grid within reach. heights: metres above the ground at the turbine, rising. cover: metres of trees or buildings on
    each cell of the grid; they hide what is behind them, and the eye stands on the ground in its own cell."""
    res = grid.res
    rows, cols = np.flatnonzero(np.abs(grid.y - y0) <= radius_m), np.flatnonzero(np.abs(grid.x - x0) <= radius_m)
    rs, cs = slice(rows[0], rows[-1] + 1), slice(cols[0], cols[-1] + 1)
    dx, dy = grid.x[cs][None, :] - x0, grid.y[rs][:, None] - y0
    s = np.hypot(dx, dy)
    gap = STEP_CELLS * res                                                    # from ring to ring; a crest between two rings would be missed
    n_ring = int(np.ceil(radius_m / gap))
    n_ray = max(16, int(np.ceil(2.0 * np.pi * radius_m / gap)))
    r = np.arange(1, n_ring + 1) * gap
    th = np.arange(n_ray) * 2.0 * np.pi / n_ray
    px, py = x0 + r[None, :] * np.sin(th)[:, None], y0 + r[None, :] * np.cos(th)[:, None]
    top = grid.elev if cover is None else grid.elev + cover
    ground = grid.sample(px, py, top) - drop(r, k)[None, :]
    ground[~grid.inside(px, py)] = -np.inf                                   # past the edge of the map nothing is known, and nothing is judged
    base = float(grid.sample(x0, y0))
    ray = (np.arctan2(dx, dy) % (2.0 * np.pi)) / (2.0 * np.pi) * n_ray
    a = np.floor(ray).astype(int) % n_ray
    b, w = (a + 1) % n_ray, ray - np.floor(ray)
    ring = np.floor((s - 0.5 * res) / gap).astype(int)                        # rings that end half a cell before the eye, or nearer
    near = ring < 1
    ring = np.clip(ring - 1, 0, n_ring - 1)
    eye = grid.elev[rs, cs] + eye_m - drop(s, k)
    within = s <= radius_m
    seen = np.zeros((len(heights),) + s.shape, bool)
    for i, h in enumerate(heights):
        z = base + float(h)
        up = np.maximum.accumulate((ground - z) / r[None, :], axis=1)         # the steepest line to any ground so far
        limit = (1.0 - w) * up[a, ring] + w * up[b, ring]
        with np.errstate(divide="ignore", invalid="ignore"):
            seen[i] = within & (near | ((eye - z) / s >= limit))
    return rs, cs, seen, s


_KEPT: OrderedDict = OrderedDict()        # what each turbine was seen from, for the turbines worked out last
KEPT_MB = 64.0


def _ground_mark(grid, cover) -> str:
    h = hashlib.sha1()  # noqa: S324 (a change mark, not a secret)
    for v in (grid.x, grid.y, grid.elev, *([cover] if cover is not None else [])):
        h.update(np.ascontiguousarray(v).tobytes())
    return h.hexdigest()


def _seen_once(ground: str, grid, x0: float, y0: float, heights, radius_m: float, eye_m: float, k: float, cover) -> tuple:
    """seen_from_cells, taken from the last time when this very turbine stood there already: after one turbine of a farm was moved, the view of most of
    the others is what it was. One byte a cell is kept, and no more than KEPT_MB in all."""
    key = (ground, float(x0), float(y0), tuple(float(h) for h in heights), float(radius_m), float(eye_m), float(k))
    hit = _KEPT.pop(key, None)
    if hit is None:
        rs, cs, seen, s = seen_from_cells(grid, x0, y0, heights, radius_m, eye_m, k, cover)
        if len(heights) > 8:
            return rs, cs, seen, s
        hit = (rs, cs, np.packbits(seen, axis=0)[0], len(heights))
    _KEPT[key] = hit
    while len(_KEPT) > 1 and sum(v[2].nbytes for v in _KEPT.values()) > KEPT_MB * 2 ** 20:
        _KEPT.popitem(last=False)
    rs, cs, bits, n = hit
    return rs, cs, np.unpackbits(bits[None], axis=0, count=n).astype(bool), np.hypot(grid.x[cs][None, :] - x0, grid.y[rs][:, None] - y0)


def zone(grid, turbines: list, radius_m: float, eye_m: float = EYE_M, k: float = REFRACTION, cover=None, levels: int = LEVELS, log=None) -> dict:
    """turbines: x, y, hub_m, rotor_m and own. The land within radius_m of the user's own turbines is judged, and from every
    cell of it every turbine is looked for, however far. Returns maps on the grid: reach (the cells judged), distance (m to
    the nearest own turbine), hubs and tips (how many are seen), own_tips (of the user's farm) and angle (the largest angle
    one turbine takes up, from the lowest height that shows to the tip, degrees)."""
    shape = grid.shape
    X, Y = grid.mesh()
    mine = [q for q in turbines if q.get("own", True)]
    near = np.full(shape, np.inf)
    for q in mine:
        near = np.minimum(near, np.hypot(X - q["x"], Y - q["y"]))
    reach = near <= radius_m
    ground = _ground_mark(grid, cover)
    out = {"reach": reach, "distance": near, "hubs": np.zeros(shape, np.int16), "tips": np.zeros(shape, np.int16), "own_tips": np.zeros(shape, np.int16), "angle": np.zeros(shape)}
    for i, q in enumerate(turbines):
        h = _heights(q["hub_m"], q["rotor_m"], levels)
        far = radius_m + max(float(np.hypot(q["x"] - o["x"], q["y"] - o["y"])) for o in mine)
        rs, cs, seen, s = _seen_once(ground, grid, q["x"], q["y"], h, far, eye_m, k, cover)
        seen &= reach[rs, cs]
        tip, hub = seen[-1], seen[levels - 3]
        out["tips"][rs, cs] += tip
        out["hubs"][rs, cs] += hub
        if q.get("own", True):
            out["own_tips"][rs, cs] += tip
        low = np.where(tip, seen.argmax(axis=0), levels - 1)                    # the lowest height that shows; higher ones then do too
        base = float(grid.sample(q["x"], q["y"]))
        eye = grid.elev[rs, cs] + eye_m - drop(s, k)
        s1 = np.maximum(s, 1.0)
        angle = np.degrees(np.arctan((base + h[-1] - eye) / s1) - np.arctan((base + h[low] - eye) / s1))
        out["angle"][rs, cs] = np.maximum(out["angle"][rs, cs], np.where(tip, angle, 0.0))
        if log and (i + 1) % 20 == 0:
            log(f"{i + 1} of {len(turbines)} turbines ...")
    return out


def line_clear(grid, x1, y1, z1, x2, y2, z2, k: float = REFRACTION, cover=None, step_cells: float = STEP_CELLS) -> np.ndarray:
    """Whether nothing stands in the straight line between points 1 and 2 (heights above sea level): the same from either
    end. The ground is looked at every step_cells of a cell, not within half a cell of the ends. Arrays of pairs."""
    x1, y1, z1, x2, y2, z2 = np.broadcast_arrays(*(np.atleast_1d(np.asarray(v, dtype=float)) for v in (x1, y1, z1, x2, y2, z2)))
    top = grid.elev if cover is None else grid.elev + cover
    out = np.ones(x1.shape, bool)
    d = np.hypot(x2 - x1, y2 - y1)
    for i in np.ndindex(x1.shape):
        n = int(np.ceil(d[i] / (step_cells * grid.res)))
        s = (np.arange(n) + 0.5) * d[i] / max(n, 1)
        s = s[(s >= 0.5 * grid.res) & (s <= d[i] - 0.5 * grid.res)]
        if len(s):
            f = s / d[i]
            bulge = s * (d[i] - s) * (1.0 - 2.0 * k) / (2.0 * EARTH_M)                # how far the ground stands above the straight line between the ends
            out[i] = bool((grid.sample(x1[i] + f * (x2[i] - x1[i]), y1[i] + f * (y2[i] - y1[i]), top) + bulge <= z1[i] + f * (z2[i] - z1[i]) + 1e-9).all())
    return out


def from_points(grid, points: list, turbines: list, eye_m: float = EYE_M, k: float = REFRACTION, cover=None) -> list:
    """What is seen from each viewpoint: [{"name", "turbines": [{"id", "hub", "tip", "distance_m", "bearing", "angle"}], ...}].
    angle: from the lowest height that shows to the blade tip, degrees, with the height found to about a metre."""
    out = []
    for p in points:
        eye = float(grid.sample(p["x"], p["y"])) + float(p.get("eye_m") or eye_m)
        rows = []
        for q in turbines:
            dx, dy = q["x"] - p["x"], q["y"] - p["y"]
            s = float(np.hypot(dx, dy))
            base, hub, tip = float(grid.sample(q["x"], q["y"])), q["hub_m"], q["hub_m"] + q["rotor_m"] / 2.0
            clear = lambda h: bool(line_clear(grid, p["x"], p["y"], eye, q["x"], q["y"], base + h, k, cover)[0])      # noqa: B023, E731
            sees_tip, sees_hub = clear(tip), clear(hub)
            low = tip
            if sees_tip:
                a, b = (0.0, tip) if not clear(0.0) else (0.0, 0.0)                # halve the stretch until the lowest height that shows is known
                while b - a > 1.0:
                    m = (a + b) / 2.0
                    a, b = (a, m) if clear(m) else (m, b)
                low = b
            below = float(drop(s, k))
            at = lambda h: np.degrees(np.arctan((base + h - below - eye) / max(s, 1.0)))      # noqa: B023, E731
            rows.append({"id": q["id"], "farm": q.get("farm", ""), "own": q.get("own", True), "tip": sees_tip, "hub": sees_hub, "distance_m": s, "bearing": float(np.degrees(np.arctan2(dx, dy)) % 360.0),
                         "angle": float(at(tip) - at(low)) if sees_tip else 0.0, "shows_from_m": low if sees_tip else None})
        seen = [r for r in rows if r["tip"]]
        out.append({"name": p["name"], "turbines": rows, "tips": len(seen), "hubs": sum(r["hub"] for r in rows), "own_tips": sum(r["own"] for r in seen), "nearest_m": min((r["distance_m"] for r in seen), default=None),
                    "angle": max((r["angle"] for r in seen), default=0.0), "width_deg": spread([r["bearing"] for r in seen])})
    return out


def spread(bearings: list) -> float:
    """The part of the horizon, degrees, that holds all the bearings: the full circle less the widest gap."""
    if len(bearings) < 2:
        return 0.0
    b = np.sort(np.asarray(bearings, dtype=float))
    return float(360.0 - np.diff(np.r_[b, b[0] + 360.0]).max())
