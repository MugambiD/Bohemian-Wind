"""Surface roughness that changes across the map: what forest, crops, towns and water upwind do to the wind.

The linear flow model bends the wind over hills and takes one roughness length for the whole map. On flat ground
nothing is left for it to say, although a mast behind ten kilometres of bush and one behind ten kilometres of bare
soil do not record the same wind. This module adds that part.

Method (published; no code of another program is used)
1. A land-cover map gives every cell a roughness length z0 (TABLE, or the user's own table or roughness raster).
   The mean of a patch is the mean of ln z0.
2. Seen from a point, each wind sector is cut into rings of distance, from 100 m to 20 km. Each ring has its mean
   roughness; where it changes from one ring to the next, an internal boundary layer starts to grow.
3. Its height h at fetch x follows (h/z0m) (ln(h/z0m) - 1) = 0.9 x/z0m, with z0m the larger of the two roughness
   lengths. The friction velocities on the two sides are matched at h: u2/u1 = ln(h/z01) / ln(h/z02).
4. The wind profile downwind keeps the old profile above 0.3 h, is logarithmic with the new roughness below 0.09 h,
   and is joined between the two. That gives a factor on the wind for one change; the factors of all changes, from
   the farthest ring to the nearest, are multiplied.
5. Far from a change the whole boundary layer has adjusted, and the friction velocity follows the geostrophic drag
   law instead of the matching at h. The step passes from one to the other with a distance scale of 10 km. The drag
   law is used in its simple form, u* proportional to z0 to the power 0.07.
Steps 3 to 5: Troen and Petersen (1989), European Wind Atlas, chapter 8; Sempreviva, Larsen, Mortensen and Troen
(1990), Boundary-Layer Meteorology 50. The power 0.07: EN 1991-1-4 and the drag law with A = 1.8 and B = 4.5.

What it leaves out
- Neutral air only. At night the layers grow more slowly, by day faster.
- Without tree heights a forest is a high roughness and no more. With a map of them (from_rasters, trees=) the
  roughness length is a tenth of the height and the wind is lifted by two thirds of it (Garratt, 1992; Floors and others,
  2018, Wind Energ. Sci. 3, and 2021, Wind Energ. Sci. 6), felt over ten times that lift upwind. The rolling air just
  behind a forest edge, and the first tree heights above the crowns, stay beyond this model.
- Land cover is a class, not a measured roughness: each class spans a range (TABLE), and the season changes crops.
- Heat: a lake or an irrigated field changes the air's stability as well as its drag.

[COMPLIANCE] A developer screening model, labelled Experimental. Not an accredited or bankable flow model.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import stopping, tables
from ..paths import last_name

KARMAN = 0.4
__version__ = "0.2.0-dev"

# ESA WorldCover class: (name, z0 used, low, high), metres. The values follow the Davenport classes as revised by
# Wieringa (1992, J. Wind Eng. Ind. Aerodyn. 41) and lie inside published conversions of the same map. They are
# provisional screening values: the low and high columns are what the class can hold.
TABLE = {10: ("tree cover", 1.0, 0.4, 1.6), 20: ("shrubland", 0.10, 0.05, 0.25), 30: ("grassland", 0.03, 0.01, 0.06),
         40: ("cropland", 0.10, 0.03, 0.20), 50: ("built-up", 0.5, 0.3, 1.0), 60: ("bare or sparse vegetation", 0.01, 0.002, 0.03),
         70: ("snow and ice", 0.003, 0.001, 0.006), 80: ("water", 0.0002, 0.0001, 0.001), 90: ("wetland", 0.10, 0.03, 0.20),
         95: ("mangroves", 0.7, 0.3, 1.2), 100: ("moss and lichen", 0.01, 0.005, 0.03)}
WORLDCOVER = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_{tile}_Map.tif"
CREDIT = ("Land cover: ESA WorldCover 10 m 2021 v200, (c) ESA WorldCover project, contains modified Copernicus Sentinel data (2021) "
          "processed by the ESA WorldCover consortium; CC BY 4.0.")
# Tree heights: Canopy Height Maps v2 of Meta and the World Resources Institute, 10 m cells, whole metres, 255 = nothing known.
TREES = "https://dataforgood-fb-data.s3.amazonaws.com/forests/v2/global/dinov3_global_chm_v2_ml3_10m_{stat}/chm/{key}.tif"
TREES_CREDIT = ("Tree heights: Canopy Height Maps v2, Meta and World Resources Institute (2026), 10 m; source imagery (c) 2016 Vantor; CC BY 4.0.")
WOODED = (10, 95)              # land-cover classes that are trees
TREE_M = 3.0                   # from this height on, a cell is trees and no longer its land-cover class
TREE_Z0, TREE_D = 0.1, 2.0 / 3.0   # roughness length and displacement height over tree height (Garratt 1992; Floors et al. 2018, 2021)
FELT = 10.0                    # the displacement is felt over this many displacement heights upwind (Floors et al. 2021)
RINGS = np.array([0, 100, 200, 350, 550, 850, 1300, 2000, 3000, 4500, 7000, 10000, 15000, 20000], dtype=float)
REACH_M = float(RINGS[-1])
RAYS = 5                       # directions across a sector whose rings are averaged
ADJUST_M = 10000.0             # distance over which the whole boundary layer adjusts
DRAG_POWER = 0.07
TOP, BOTTOM = 0.3, 0.09        # shares of the internal boundary layer's height that bound the joined part
Z0_FLOOR, Z0_CEIL = 1e-5, 3.0


class RoughnessError(RuntimeError):
    """A problem the user can fix; the message says how."""


@dataclass
class RoughnessMap:
    """ln z0 on a grid in metres round the project's reference point (rows south to north)."""
    x: np.ndarray
    y: np.ndarray
    ln_z0: np.ndarray
    source: str = ""
    shares: dict = field(default_factory=dict)       # land-cover class: share of the map
    missing_share: float = 0.0
    d: np.ndarray | None = None                      # displacement height of each cell, m, where tree heights are known
    tree_share: float = 0.0                          # share of the map under trees of TREE_M or more
    tree_height: float = float("nan")                # their mean height, m
    trees_missing: float = 0.0                       # share of the map without a tree height

    def at(self, x, y) -> np.ndarray:
        """ln z0 of the cell under each point; beyond the map's edge, the nearest cell."""
        c = np.clip(np.rint((np.asarray(x) - self.x[0]) / (self.x[1] - self.x[0])).astype(int), 0, self.x.size - 1)
        r = np.clip(np.rint((np.asarray(y) - self.y[0]) / (self.y[1] - self.y[0])).astype(int), 0, self.y.size - 1)
        return self.ln_z0[r, c]

    def displaced(self, x, y, centre: float, width: float, rays: int = 5) -> np.ndarray:
        """Displacement height felt at each point for wind from one sector, m: the mean of the cells upwind, weighted from
        1 at the point to 0 at FELT displacement heights of the point's own cell (Floors et al. 2021)."""
        x, y = np.atleast_1d(np.asarray(x, dtype=float)).ravel(), np.atleast_1d(np.asarray(y, dtype=float)).ravel()
        if self.d is None:
            return np.zeros(x.size)
        look = RoughnessMap(self.x, self.y, self.d)
        reach = np.maximum(FELT * look.at(x, y), 1.0)
        th = np.deg2rad(centre + (np.arange(rays) + 0.5) / rays * width - width / 2)
        share = (np.arange(10) + 0.5) / 10.0
        total = np.zeros(x.size)
        for f in share:
            for ax, ay in zip(np.sin(th), np.cos(th)):
                total += (1.0 - f) * look.at(x + f * reach * ax, y + f * reach * ay)
        return total / (rays * float((1.0 - share).sum()))

    def covers(self, half_m: float) -> bool:
        return bool(self.x[0] <= -half_m and self.x[-1] >= half_m and self.y[0] <= -half_m and self.y[-1] >= half_m)


def uniform(z0: float, half_m: float = 25000.0, res: float = 500.0) -> RoughnessMap:
    a = np.arange(-half_m, half_m + res / 2, res)
    return RoughnessMap(a, a.copy(), np.full((a.size, a.size), np.log(z0)), source=f"one roughness length of {z0:g} m")


# ---------------------------------------------------------------- the boundary layer

def layer_height(x, z0m):
    """Height of the internal boundary layer at fetch x: (h/z0m)(ln(h/z0m) - 1) = 0.9 x/z0m, by Newton iteration."""
    x, z0m = np.broadcast_arrays(np.asarray(x, dtype=float), np.asarray(z0m, dtype=float))
    rhs = 0.9 * np.maximum(x, 1e-6) / z0m
    q = np.maximum(rhs / np.maximum(np.log(np.maximum(rhs, 3.0)), 1.0), np.e * 1.0001)
    for _ in range(40):
        q = np.maximum(q - (q * (np.log(q) - 1.0) - rhs) / np.log(q), np.e * 1.0001)
    return q * z0m


def stress_ratio(x, z01, z02):
    """Friction velocity after a change of roughness over the one before it, at fetch x."""
    z01, z02 = np.asarray(z01, dtype=float), np.asarray(z02, dtype=float)
    h = layer_height(x, np.maximum(z01, z02))
    near = np.log(h / z01) / np.log(h / z02)
    far = (z02 / z01) ** DRAG_POWER
    w = np.exp(-np.asarray(x, dtype=float) / ADJUST_M)
    return near ** w * far ** (1.0 - w)


def step_factor(z, x, z01, z02):
    """Wind speed at height z, a fetch x downwind of a change of roughness from z01 to z02, over what it would be there
    without the change (a logarithmic profile over z01)."""
    z, x, z01, z02 = np.broadcast_arrays(*(np.asarray(v, dtype=float) for v in (z, x, z01, z02)))
    h = layer_height(x, np.maximum(z01, z02))
    us = stress_ratio(x, z01, z02)
    least = 1.05 * np.maximum(z01, z02)
    top, low = np.maximum(TOP * h, 1.02 * least), np.maximum(BOTTOM * h, least)
    zz = np.maximum(z, least)
    before = np.log(zz / z01)
    u_top, u_low = np.log(top / z01), us * np.log(low / z02)
    t = np.log(zz / low) / np.log(top / low)
    after = np.where(zz <= low, us * np.log(zz / z02), np.where(zz >= top, before, u_low + (u_top - u_low) * t))
    return after / before


def speeds(ln_z0_rings: np.ndarray, heights, edges=RINGS) -> np.ndarray:
    """Wind speed at `heights` above ground for upwind roughness given ring by ring.

    ln_z0_rings: [..., ring], ring 0 at the point, the last the farthest. `heights` is one list for all points, or
    [..., height] with its own for each. Returns [..., height], in units of the
    friction velocity over a ground of z0 = 1 m far upwind: only ratios between points mean anything. Each change
    multiplies the wind the ones before it left (step_factor), so ground that does not change changes nothing."""
    z0 = np.clip(np.exp(np.asarray(ln_z0_rings, dtype=float)), Z0_FLOOR, Z0_CEIL)
    z = np.atleast_1d(np.asarray(heights, dtype=float))
    back = z0[..., -1, None]
    u = back ** DRAG_POWER / KARMAN * np.log(np.maximum(z, 1.05 * back) / back)
    for k in range(z0.shape[-1] - 2, -1, -1):                 # the change lies at the outer edge of ring k
        u = u * step_factor(z, float(edges[k + 1]), z0[..., k + 1, None], z0[..., k, None])
    return u


def rings_upwind(rmap: RoughnessMap, x, y, centre: float, width: float, rays: int = RAYS) -> np.ndarray:
    """[point, ring]: mean ln z0 upwind of each point in one wind sector, ring by ring."""
    x, y = np.atleast_1d(np.asarray(x, dtype=float)).ravel(), np.atleast_1d(np.asarray(y, dtype=float)).ravel()
    th = np.deg2rad(centre + (np.arange(rays) + 0.5) / rays * width - width / 2)
    ex, ey = np.sin(th), np.cos(th)                           # towards where the wind comes from
    step = 0.7 * (rmap.x[1] - rmap.x[0])
    out = np.empty((x.size, RINGS.size - 1))
    for k in range(RINGS.size - 1):
        m = int(np.clip(np.ceil((RINGS[k + 1] - RINGS[k]) / step), 1, 8))
        total = np.zeros(x.size)
        for d in RINGS[k] + (np.arange(m) + 0.5) / m * (RINGS[k + 1] - RINGS[k]):
            for ax, ay in zip(ex, ey):
                total += rmap.at(x + d * ax, y + d * ay)
        out[:, k] = total / (m * rays)
    return out


def ratios(rmap: RoughnessMap, x, y, ref_xy, centres, height_m: float) -> np.ndarray:
    """[sector, point] wind speed at each point over the wind speed at the reference point, both at height_m, from
    roughness (and, where the map holds tree heights, the displacement of the wind by the trees) alone."""
    x, y = np.atleast_1d(np.asarray(x, dtype=float)).ravel(), np.atleast_1d(np.asarray(y, dtype=float)).ravel()
    X, Y = np.append(x, ref_xy[0]), np.append(y, ref_xy[1])
    width = 360.0 / len(centres)
    out = []
    for c in np.asarray(centres, dtype=float):
        stopping.check()
        z = height_m if rmap.d is None else (height_m - rmap.displaced(X, Y, float(c), width))[:, None]
        u = speeds(rings_upwind(rmap, X, Y, float(c), width), z)[:, 0]
        out.append(u[:-1] / u[-1])
    return np.array(out)


def ratio_grid(rmap: RoughnessMap, grid, ref_xy, centres, height_m: float, step_m: float = 200.0) -> np.ndarray:
    """[sector, row, col] of ratios() on a terrain grid. Worked out every step_m metres and joined between: at hub
    height the wind feels the roughness of kilometres, not of one cell. The displacement of the wind by trees is felt
    over some hundred metres only: it is taken in every cell of the grid."""
    from scipy.interpolate import RegularGridInterpolator  # noqa: PLC0415
    k = max(int(round(step_m / grid.res)), 1)
    xs, ys = np.unique(np.append(grid.x[::k], grid.x[-1])), np.unique(np.append(grid.y[::k], grid.y[-1]))
    X, Y = np.meshgrid(xs, ys)
    GX, GY = np.meshgrid(grid.x, grid.y)
    if rmap.d is None:
        some = ratios(rmap, X, Y, ref_xy, centres, height_m).reshape((len(centres),) + X.shape)
        return np.array([RegularGridInterpolator((ys, xs), s)((GY, GX)) for s in some])
    width, out = 360.0 / len(centres), []
    steps = np.linspace(0.0, max(float(rmap.d.max()), 0.1), 5)             # the wind for a few displacements, joined between
    for c in np.asarray(centres, dtype=float):
        stopping.check()
        u = speeds(rings_upwind(rmap, X, Y, float(c), width), height_m - steps).reshape(X.shape + (steps.size,))
        ref = speeds(rings_upwind(rmap, ref_xy[0], ref_xy[1], float(c), width), height_m - rmap.displaced(ref_xy[0], ref_xy[1], float(c), width))[0, 0]
        d = rmap.displaced(GX, GY, float(c), width).reshape(GX.shape)
        out.append(RegularGridInterpolator((ys, xs, steps), u)((GY, GX, d)) / ref)
    return np.array(out)


# ---------------------------------------------------------------- land cover to roughness

def tiles_for(lat0: float, lon0: float, half_km: float) -> list:
    """Names of the 3 by 3 degree tiles of ESA WorldCover that hold a square round a point."""
    dlat, dlon = half_km / 111.0, half_km / (111.0 * max(np.cos(np.deg2rad(lat0)), 0.05))
    out = []
    for la in range(int(np.floor((lat0 - dlat) / 3.0)) * 3, int(np.floor((lat0 + dlat) / 3.0)) * 3 + 1, 3):
        for lo in range(int(np.floor((lon0 - dlon) / 3.0)) * 3, int(np.floor((lon0 + dlon) / 3.0)) * 3 + 1, 3):
            out.append(f"{'N' if la >= 0 else 'S'}{abs(la):02d}{'E' if lo >= 0 else 'W'}{abs(lo):03d}")
    return out


def read_table(path) -> dict:
    """A user's own table: a CSV with the columns class and z0_m (and, if known, low_m, high_m, name)."""
    rows = {}
    for i, r in enumerate(tables.rows(path), 2):
        try:
            c, z = int(float(r["class"])), float(r["z0_m"])
            rows[c] = ((r.get("name") or f"class {c}").strip(), z, float(r.get("low_m") or z), float(r.get("high_m") or z))
        except (KeyError, TypeError, ValueError):
            raise RoughnessError(f"{Path(path).name}, line {i}: a roughness table needs the columns class and z0_m, with numbers.") from None
        if not Z0_FLOOR <= rows[c][1] <= Z0_CEIL:
            raise RoughnessError(f"{Path(path).name}, line {i}: a roughness length of {z:g} m is outside {Z0_FLOOR:g} to {Z0_CEIL:g} m.")
    if not rows:
        raise RoughnessError(f"{Path(path).name} holds no classes.")
    return rows


def from_rasters(paths, lat0: float, lon0: float, half_km: float, cell_m: float = 100.0, table: dict | None = None,
                 what: str = "land cover", bound: str = "", trees=None) -> RoughnessMap:
    """A roughness map round a point from GeoTIFFs in latitude and longitude: land-cover classes (turned into z0 by
    `table`) or, with what="roughness", roughness lengths in metres. `bound` "low" or "high" takes the ends of each
    class's range instead. Cells are the mean of ln z0 of what lies in them.

    `trees`: a GeoTIFF of tree heights in metres, in any map projection. Where trees stand TREE_M or higher, their
    height gives the roughness length in place of the class (a user's own roughness lengths stay as they are) and a
    displacement height; a cell the land cover calls trees and the heights call lower counts as shrubland, or as a
    tenth of its height if that is more."""
    try:
        import rasterio  # noqa: PLC0415
        from rasterio.windows import Window, from_bounds  # noqa: PLC0415
        from rasterio.windows import transform as window_transform  # noqa: PLC0415
    except ImportError as e:
        raise RoughnessError("Reading a land-cover map needs the rasterio package (pip install rasterio).") from e
    from ..terrain import metres_per_degree  # noqa: PLC0415
    table = table or TABLE
    mx, my = metres_per_degree(lat0)
    for p in paths:                                            # a coarse file fills coarse cells: never cells left empty between its own
        try:
            src = rasterio.open(p)
        except rasterio.errors.RasterioIOError as e:
            raise RoughnessError(f"{Path(str(p)).name} is not a map the program can read: a GeoTIFF is needed.") from e
        with src:
            cell_m = max(cell_m, 1.5 * abs(src.transform.a) * mx, 1.5 * abs(src.transform.e) * my)
    axis = np.arange(-half_km * 1000.0, half_km * 1000.0 + cell_m / 2, cell_m)
    n = axis.size
    total, count, seen = np.zeros(n * n), np.zeros(n * n), {}
    lift, known, wood, tall = np.zeros(n * n), np.zeros(n * n), 0, 0.0
    heights = _Heights(trees) if trees else None
    edge = half_km * 1000.0 + cell_m / 2
    west, east, south, north = lon0 - edge / mx, lon0 + edge / mx, lat0 - edge / my, lat0 + edge / my
    column = {"": 1, "low": 2, "high": 3}[bound]
    for p in paths:
        with rasterio.open(p) as src:
            if src.crs is not None and src.crs.to_epsg() != 4326:
                raise RoughnessError(f"{Path(str(p)).name} is not in latitude and longitude (EPSG:4326).")
            b = src.bounds
            if b.right <= west or b.left >= east or b.top <= south or b.bottom >= north:
                continue
            win = from_bounds(max(west, b.left), max(south, b.bottom), min(east, b.right), min(north, b.top), transform=src.transform)
            win = win.round_offsets().round_lengths()
            rows0, cols0, h, w = int(win.row_off), int(win.col_off), int(win.height), int(win.width)
            tf = src.transform
            c = np.clip(np.floor(((tf.c + (cols0 + np.arange(w) + 0.5) * tf.a - lon0) * mx + edge) / cell_m).astype(int), 0, n - 1)
            for start in range(0, h, 2048):                    # in strips: a 10 m map of 60 km is 36 million cells
                stopping.check()
                hh = min(2048, h - start)
                a = src.read(1, window=((rows0 + start, rows0 + start + hh), (cols0, cols0 + w)))
                r = np.clip(np.floor(((tf.f + (rows0 + start + np.arange(hh) + 0.5) * tf.e - lat0) * my + edge) / cell_m).astype(int), 0, n - 1)
                if what == "roughness":
                    v = a.astype(float)
                    good = np.isfinite(v) & (v > 0) & (v < 10)
                    v = np.log(np.clip(np.where(good, v, 1.0), Z0_FLOOR, Z0_CEIL))
                else:
                    if a.dtype.kind == "f":
                        a = np.nan_to_num(a, nan=0.0).astype(int)
                    v, good = np.zeros(a.shape), np.zeros(a.shape, dtype=bool)
                    for k in np.unique(a):
                        mask = a == k
                        seen[int(k)] = seen.get(int(k), 0) + int(mask.sum())
                        if int(k) in table:
                            v[mask], good[mask] = np.log(table[int(k)][column]), True
                if heights is not None:
                    ht = heights.read(window_transform(Window(cols0, rows0 + start, w, hh), tf), hh, w)
                    ok = np.isfinite(ht)
                    under = ok & (ht >= TREE_M)
                    if what != "roughness":
                        called = ok & ~under & np.isin(a, WOODED)
                        v = np.where(under, np.log(np.clip(TREE_Z0 * np.where(under, ht, 1.0), Z0_FLOOR, Z0_CEIL)), v)
                        v = np.where(called, np.log(np.maximum(TREE_Z0 * np.where(called, ht, 1.0), table.get(20, TABLE[20])[column])), v)
                        good = good | under
                    every = (r[:, None] * n + c[None, :])
                    lift += np.bincount(every[ok], weights=np.where(under, TREE_D * np.nan_to_num(ht), 0.0)[ok], minlength=n * n)
                    known += np.bincount(every[ok], minlength=n * n)
                    wood, tall = wood + int(under.sum()), tall + float(ht[under].sum())
                idx = (r[:, None] * n + c[None, :])[good]
                total += np.bincount(idx, weights=v[good], minlength=n * n)
                count += np.bincount(idx, minlength=n * n)
    if not count.any():
        raise RoughnessError(f"The {what} map holds nothing for this place.")
    missing = float((count == 0).mean())
    ln = np.where(count > 0, total / np.maximum(count, 1), np.nan).reshape(n, n)
    if missing:
        ln = np.where(np.isfinite(ln), ln, np.nanmean(ln))
    cells = sum(seen.values())
    if heights is not None:
        heights.close()
        if not known.any():
            raise RoughnessError("The map of tree heights holds nothing for this place.")
    names = {(table[k][0] if k in table else "no data" if k == 0 else f"class {k}, not in the table"): v / cells for k, v in seen.items()} if cells else {}
    return RoughnessMap(axis, axis.copy(), ln, source=", ".join(Path(str(p)).name for p in paths), shares=dict(sorted(names.items(), key=lambda t: -t[1])),
                        missing_share=missing,
                        **({} if heights is None else {"d": np.where(known > 0, lift / np.maximum(known, 1), 0.0).reshape(n, n), "tree_share": wood / max(known.sum(), 1.0),
                                                       "tree_height": tall / wood if wood else float("nan"), "trees_missing": float((known == 0).mean())}))


class _Heights:
    """Tree heights on the cells of another raster, piece by piece."""

    def __init__(self, path):
        import rasterio  # noqa: PLC0415
        try:
            self.src = rasterio.open(path)
        except rasterio.errors.RasterioIOError as e:
            raise RoughnessError(f"{Path(str(path)).name} is not a map the program can read: a GeoTIFF of tree heights is needed.") from e
        if self.src.crs is None:
            self.src.close()
            raise RoughnessError(f"{Path(str(path)).name} does not say which map projection it is in.")

    def read(self, transform, rows: int, cols: int) -> np.ndarray:
        from rasterio.enums import Resampling  # noqa: PLC0415
        from rasterio.vrt import WarpedVRT  # noqa: PLC0415
        with WarpedVRT(self.src, crs="EPSG:4326", transform=transform, height=rows, width=cols, resampling=Resampling.nearest,
                       add_alpha=self.src.nodata is None) as v:
            a = v.read(1).astype("float32")
            a[v.read_masks(1) == 0] = np.nan
        a[(a < 0) | (a > 130)] = np.nan
        return a

    def close(self):
        self.src.close()


def quadkey(lat: float, lon: float, level: int = 7) -> str:
    """Name of the web-map tile of a level that holds a place."""
    n = 2 ** level
    x = min(int((lon + 180.0) / 360.0 * n), n - 1)
    sn = np.sin(np.deg2rad(lat))
    y = min(max(int((0.5 - np.log((1 + sn) / (1 - sn)) / (4 * np.pi)) * n), 0), n - 1)
    return "".join(str((1 if x & (1 << i) else 0) + (2 if y & (1 << i) else 0)) for i in range(level - 1, -1, -1))


@stopping.patient
def fetch_trees(lat0: float, lon0: float, half_km: float, dest_dir, log=print, stat: str = "mean") -> Path:
    """The part of the open world map of tree heights round a point, downloaded once and kept as a small GeoTIFF."""
    ca = os.environ.get("CURL_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE")
    if ca:
        os.environ.setdefault("GDAL_CURL_CA_BUNDLE", ca)
    try:
        import rasterio  # noqa: PLC0415
        from rasterio.merge import merge  # noqa: PLC0415
        from rasterio.warp import transform_bounds  # noqa: PLC0415
    except ImportError as e:
        raise RoughnessError("Downloading tree heights needs the rasterio package (pip install rasterio).") from e
    from ..terrain import metres_per_degree  # noqa: PLC0415
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"trees_{stat}_{lat0:.4f}_{lon0:.4f}_{half_km:g}km.tif"
    if out.is_file():
        return out
    mx, my = metres_per_degree(lat0)
    e = half_km * 1000.0 + 200.0
    box = (lon0 - e / mx, lat0 - e / my, lon0 + e / mx, lat0 + e / my)
    keys = sorted({quadkey(la, lo) for la in (box[1], lat0, box[3]) for lo in (box[0], lon0, box[2])})
    log(f"Downloading tree heights (Canopy Height Maps v2) round the site: {len(keys)} tile{'s' if len(keys) != 1 else ''} in part ...")
    opened = []
    env = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif", "GDAL_HTTP_TIMEOUT": "60", "GDAL_HTTP_MAX_RETRY": "3"}
    try:
        with rasterio.Env(**env):
            for k in keys:
                stopping.check()
                try:
                    opened.append(rasterio.open("/vsicurl/" + TREES.format(stat=stat, key=k)))
                except rasterio.errors.RasterioIOError as err:         # a tile of open sea or ice does not exist
                    if "404" not in str(err) and "not exist" not in str(err):
                        raise
            if not opened:
                raise RoughnessError("The map of tree heights holds nothing here.")
            data, tf = merge(opened, bounds=transform_bounds("EPSG:4326", "EPSG:3857", *box), nodata=255)
            meta = {"driver": "GTiff", "height": data.shape[1], "width": data.shape[2], "count": 1, "dtype": "uint8", "crs": "EPSG:3857",
                    "transform": tf, "compress": "deflate", "nodata": 255, "tiled": True}
            tmp = out.with_suffix(".part.tif")
            stopping.check()
            with rasterio.open(tmp, "w", **meta) as dst:
                dst.write(data[0], 1)
            last_name(tmp, out)
    except rasterio.errors.RasterioError as err:
        raise RoughnessError(f"The tree heights could not be downloaded ({err}). Try again later, or go on without them.") from err
    finally:
        for d in opened:
            d.close()
    return out


@stopping.patient
def fetch_worldcover(lat0: float, lon0: float, half_km: float, dest_dir, log=print) -> Path:
    """The part of ESA WorldCover round a point, downloaded once and kept as a small GeoTIFF. Only the part asked for
    is read from the project's public store (a few MB). It is asked for by the user, never by itself."""
    ca = os.environ.get("CURL_CA_BUNDLE") or os.environ.get("SSL_CERT_FILE")
    if ca:                                                      # a company network with its own certificate: rasterio brings its own list
        os.environ.setdefault("GDAL_CURL_CA_BUNDLE", ca)
    try:
        import rasterio  # noqa: PLC0415
        from rasterio.merge import merge  # noqa: PLC0415
    except ImportError as e:
        raise RoughnessError("Downloading land cover needs the rasterio package (pip install rasterio).") from e
    from ..terrain import metres_per_degree  # noqa: PLC0415
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / f"worldcover_{lat0:.4f}_{lon0:.4f}_{half_km:g}km.tif"
    if out.is_file():
        return out
    mx, my = metres_per_degree(lat0)
    e = half_km * 1000.0 + 200.0
    box = (lon0 - e / mx, lat0 - e / my, lon0 + e / mx, lat0 + e / my)
    names, opened = tiles_for(lat0, lon0, half_km + 0.5), []
    log(f"Downloading land cover (ESA WorldCover 2021) round the site: {len(names)} tile{'s' if len(names) != 1 else ''} in part ...")
    env = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif", "GDAL_HTTP_TIMEOUT": "60", "GDAL_HTTP_MAX_RETRY": "3"}
    try:
        with rasterio.Env(**env):
            for t in names:
                stopping.check()
                try:
                    opened.append(rasterio.open("/vsicurl/" + WORLDCOVER.format(tile=t)))
                except rasterio.errors.RasterioIOError as err:         # a tile of open sea does not exist
                    if "404" not in str(err) and "not exist" not in str(err):
                        raise
            if not opened:
                raise RoughnessError("ESA WorldCover has no land here: this is open sea.")
            data, tf = merge(opened, bounds=box)
            meta = {"driver": "GTiff", "height": data.shape[1], "width": data.shape[2], "count": 1, "dtype": "uint8", "crs": "EPSG:4326",
                    "transform": tf, "compress": "deflate", "nodata": 0}
            tmp = out.with_suffix(".part.tif")
            stopping.check()
            with rasterio.open(tmp, "w", **meta) as dst:
                dst.write(data[0], 1)
            last_name(tmp, out)
    except rasterio.errors.RasterioError as err:
        raise RoughnessError(f"The land cover could not be downloaded ({err}). Try again later, or give your own land-cover GeoTIFF.") from err
    finally:
        for d in opened:
            d.close()
    return out
