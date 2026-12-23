"""Wind fields on the site grid: how the wind at every cell compares with the wind at the mast.

Two engines give the ratio "wind speed here / wind speed at the mast" at one height above ground:

linear   Bohemian linear flow model (bohemian_wind.flow.linear): terrain speed-up per wind direction sector.
         Needs only terrain. Terrain only: no roughness changes; not valid on steep ground.
atlas    Global Wind Atlas pattern: the atlas value at each cell over the atlas value at the mast (the same ratio
         for every direction). Needs GWA GeoTIFFs and the rasterio package. It keeps the atlas's own pattern,
         which was itself made with a linear model.
cfd      Steady RANS per sector with OpenFOAM (bohemian_wind.flow.cfd), run beforehand and stored: the speed at
         each cell over the speed at the mast at the same height. Resolves steep ground better than linear
         theory, at hours rather than seconds of computing.
roughness  The linear model for the terrain, times what a land-cover map says about the roughness upwind of every
         cell (bohemian_wind.flow.roughness). For ground where forest, crops, water and bare soil lie side by side.

The mast's sector wind climate (long-term corrected, carried to the height with the measured shear) times these
ratios gives the wind at every cell. Both are screening tools.
[COMPLIANCE] Not an accredited or bankable flow model; complex-terrain flow modelling belongs with an independent
assessor.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import climate as _climate
from .. import models as _models
from ..terrain import Grid
from . import linear

RATIO_LIMITS = (0.4, 1.8)        # ratios outside this are not believable from either engine; they are clipped and counted
VERSION = 2                  # of what a stored wind field holds: raise it and stored fields are worked out again
MAST_SPREAD_LIMIT = 0.02     # atlas at its nearest grid point against interpolated to the mast: more apart is said
STEEP_LIMIT_PCT = 30.0           # slope above which linear theory over-predicts (17 degrees)
GWA_CREDIT = ("Wind atlas: data obtained from the Global Wind Atlas 4.0, a free, web-based application developed, owned "
              "and operated by the Technical University of Denmark (DTU). The Global Wind Atlas 4.0 is released in "
              "partnership with the World Bank Group, utilizing data provided by Vortex, using funding provided by the "
              "Energy Sector Management Assistance Program (ESMAP). globalwindatlas.info; CC BY 4.0; Davis et al. "
              "(2023), Bull. Amer. Meteor. Soc., doi:10.1175/BAMS-D-21-0075.1. Changed: scaled to mast measurements by "
              "the user of this software.")


class FlowError(RuntimeError):
    pass


@dataclass
class WindField:
    grid: Grid
    height_m: float
    centres: np.ndarray           # sector centres, degrees
    ratio: np.ndarray             # [sector, row, col]: wind speed relative to the mast, same height
    mean_ws: np.ndarray           # [row, col]: mean wind speed at height_m
    mast_mean_ws: float
    engine: str
    notes: list = field(default_factory=list)
    steep_share: float = 0.0      # share of cells steeper than 30 %
    clipped_share: float = 0.0
    cautions: list = field(default_factory=list)      # what to check before relying on the field

    def ratio_at(self, x, y) -> np.ndarray:
        """[sector, point] ratios at points (nearest cell)."""
        r, c = self.grid.index(x, y)
        return self.ratio[:, r, c]

    def save(self, path) -> None:
        np.savez_compressed(path, x=self.grid.x, y=self.grid.y, elev=self.grid.elev.astype("float32"),
                            lat0=self.grid.lat0, lon0=self.grid.lon0, source=self.grid.source,
                            height_m=self.height_m, centres=self.centres, ratio=self.ratio.astype("float32"),
                            mean_ws=self.mean_ws.astype("float32"), mast_mean_ws=self.mast_mean_ws, engine=self.engine,
                            notes=np.array(self.notes, dtype=str), steep_share=self.steep_share,
                            clipped_share=self.clipped_share, cautions=np.array(self.cautions, dtype=str))

    @classmethod
    def load(cls, path) -> "WindField":
        d = np.load(path, allow_pickle=False)
        g = Grid(x=d["x"], y=d["y"], elev=d["elev"].astype(float), lat0=float(d["lat0"]), lon0=float(d["lon0"]),
                 source=str(d["source"]))
        return cls(grid=g, height_m=float(d["height_m"]), centres=d["centres"], ratio=d["ratio"].astype(float),
                   mean_ws=d["mean_ws"].astype(float), mast_mean_ws=float(d["mast_mean_ws"]), engine=str(d["engine"]),
                   notes=[str(n) for n in d["notes"]], steep_share=float(d["steep_share"]),
                   clipped_share=float(d["clipped_share"]),
                   cautions=[str(n) for n in d["cautions"]] if "cautions" in d.files else [])


def linear_ratios(grid: Grid, centres, height_m: float, z0_m: float, mast_xy=(0.0, 0.0)) -> np.ndarray:
    """One run of the linear flow model per sector; each run divided by its value at the mast."""
    r0, c0 = grid.index(*mast_xy)
    out = np.empty((len(centres),) + grid.shape)
    for i, d in enumerate(centres):
        s = 1.0 + linear.speedup(grid.elev, grid.res, float(d), height_m, z0_m).speedup
        out[i] = s / s[r0, c0]
    return out


WIDE_HALF_KM, WIDE_BEYOND_KM, WIDE_RES_M = 30.0, 20.0, 100.0     # how far the terrain round a map is taken, and its cells


def wide_terrain(grid: Grid, settings: dict | None) -> Grid | None:
    """The terrain far around the map: given ready (wide_grid), or cut from the SRTM tiles in tiles_dir. None when the
    settings name neither. Tiles that are missing are fetched only when the settings say so (fetch_tiles)."""
    st = settings or {}
    if st.get("wide_grid") is not None:
        return st["wide_grid"]
    if not st.get("tiles_dir"):
        return None
    from .. import terrain  # noqa: PLC0415
    half = max(WIDE_HALF_KM, max(abs(float(grid.x[0])), abs(float(grid.x[-1])), abs(float(grid.y[0])), abs(float(grid.y[-1]))) / 1000.0 + WIDE_BEYOND_KM)
    try:
        if st.get("fetch_tiles"):
            terrain.fetch_tiles(terrain.needed_tiles(grid.lat0, grid.lon0, half), st["tiles_dir"], log=st.get("log") or (lambda m: None))
        return terrain.from_srtm(st["tiles_dir"], grid.lat0, grid.lon0, half_km=half, res=WIDE_RES_M)
    except terrain.TerrainError as e:
        raise FlowError(f"The terrain far around the map is needed ({half:.0f} km each way). {e}") from e


def nested_ratios(grid: Grid, wide: Grid, centres, height_m: float, z0_m: float, mast_xy=(0.0, 0.0)) -> np.ndarray:
    """linear_ratios with the terrain far around the map in it (linear.Nested)."""
    model = linear.Nested(grid, wide)
    r0, c0 = grid.index(*mast_xy)
    out = np.empty((len(centres),) + grid.shape)
    for i, d in enumerate(centres):
        s = 1.0 + model.speedup(float(d), height_m, z0_m).speedup
        out[i] = s / s[r0, c0]
    return out


def find_gwa_layers(folder) -> dict:
    """{height in m: path} of the Global Wind Atlas wind-speed GeoTIFFs in a folder (names like
    KEN_wind-speed_100m.tif)."""
    out = {}
    for p in sorted(Path(folder).glob("*.tif")) + sorted(Path(folder).glob("*.tiff")):
        m = re.search(r"wind[-_ ]?speed[-_ ]?(\d+)\s*m", p.name, re.I)
        if m:
            out[float(m.group(1))] = p
    return out


def _gwa_layer(path, lat, lon) -> np.ndarray:
    """Atlas values at the atlas grid points nearest to each (lat, lon). The atlas computes a wind climate at
    points 250 m apart; interpolating between them on a hill mixes in points down the slope."""
    try:
        import rasterio  # noqa: PLC0415
        from rasterio.windows import from_bounds  # noqa: PLC0415
    except ImportError as e:  # pragma: no cover
        raise FlowError("The atlas engine needs the 'rasterio' package (pip install rasterio).") from e
    pad = 0.01
    with rasterio.open(path) as src:
        if src.crs is not None and src.crs.to_epsg() not in (4326, None):
            raise FlowError(f"{Path(path).name} is not in latitude/longitude (EPSG:4326).")
        win = from_bounds(lon.min() - pad, lat.min() - pad, lon.max() + pad, lat.max() + pad, transform=src.transform)
        win = win.round_offsets().round_lengths()
        data = src.read(1, window=win, boundless=True, fill_value=np.nan).astype(float)
        tf = src.window_transform(win)
        nodata = src.nodata
    if nodata is not None:
        data[data == nodata] = np.nan
    data[data <= 0] = np.nan
    col = np.clip(np.floor((lon - tf.c) / tf.a).astype(int), 0, data.shape[1] - 1)
    row = np.clip(np.floor((lat - tf.f) / tf.e).astype(int), 0, data.shape[0] - 1)
    return data[row, col]


def _gwa_point(path, lat: float, lon: float) -> tuple:
    """(atlas value at its grid point nearest the position, value interpolated between the four points round it)."""
    import rasterio  # noqa: PLC0415
    from rasterio.windows import Window  # noqa: PLC0415
    with rasterio.open(path) as src:
        fc = (lon - src.transform.c) / src.transform.a - 0.5
        fr = (lat - src.transform.f) / src.transform.e - 0.5
        c0, r0 = int(math.floor(fc)), int(math.floor(fr))
        q = src.read(1, window=Window(c0, r0, 2, 2), boundless=True, fill_value=np.nan).astype(float)
        nodata = src.nodata
    if nodata is not None:
        q[q == nodata] = np.nan
    q[q <= 0] = np.nan
    tx, ty = fc - c0, fr - r0
    w = np.array([[(1 - tx) * (1 - ty), tx * (1 - ty)], [(1 - tx) * ty, tx * ty]])
    ok = np.isfinite(q)
    interp = float((q[ok] * w[ok]).sum() / w[ok].sum()) if ok.any() else float("nan")
    return float(q[1 if ty >= 0.5 else 0, 1 if tx >= 0.5 else 0]), interp


def atlas_at(layers: dict, height_m: float, lat: float, lon: float) -> tuple:
    """(nearest, interpolated) atlas wind speed at a position and height: see _gwa_point. On a ridge the two can
    differ by several per cent, and the whole pattern is tied to whichever is taken at the mast."""
    hs = sorted(layers)
    lo = max([h for h in hs if h <= height_m], default=hs[0])
    hi = min([h for h in hs if h >= height_m], default=hs[-1])
    a = np.array(_gwa_point(layers[lo], lat, lon))
    if lo != hi:
        b = np.array(_gwa_point(layers[hi], lat, lon))
        a = a * (height_m / lo) ** (np.log(b / a) / math.log(hi / lo))
    return float(a[0]), float(a[1])


def atlas_ratio(grid: Grid, layers: dict, height_m: float, mast_xy=(0.0, 0.0)) -> np.ndarray:
    """[row, col] ratio of the atlas at each cell to the atlas at the mast, at height_m (power law between the two
    atlas layers that bracket the height, as the atlas itself is layered)."""
    if not layers:
        raise FlowError("No Global Wind Atlas wind-speed GeoTIFFs found (file names like KEN_wind-speed_100m.tif).")
    X, Y = grid.mesh()
    lat, lon = grid.to_latlon(X, Y)
    hs = sorted(layers)
    lo = max([h for h in hs if h <= height_m], default=hs[0])
    hi = min([h for h in hs if h >= height_m], default=hs[-1])
    a = _gwa_layer(layers[lo], lat, lon)
    if lo != hi:
        b = _gwa_layer(layers[hi], lat, lon)
        a = a * (height_m / lo) ** (np.log(b / a) / math.log(hi / lo))
    if not np.isfinite(a).any():
        raise FlowError("The Global Wind Atlas files hold no data for this area.")
    r0, c0 = grid.index(*mast_xy)
    if not np.isfinite(a[r0, c0]):
        raise FlowError("The Global Wind Atlas has no value at the mast position.")
    return a / a[r0, c0]


@dataclass
class FlowContext:
    """What every flow adapter is handed: the grid, the sector centres and the height, and the settings of the map."""
    grid: Grid
    centres: np.ndarray
    height_m: float
    z0_m: float = 0.05
    mast_xy: tuple = (0.0, 0.0)
    keep_half_m: float | None = None
    gwa_dir: object = None
    cfd_dir: object = None
    settings: dict = field(default_factory=dict)       # an outside model's own settings
    energy_share: object = None                        # [sector] share of the wind's energy, to weigh what a direction is worth


@dataclass
class FlowResult:
    """What a flow adapter returns. ratio[sector, row, col]: speed at the cell over speed at the reference point, on
    `grid` (the adapter may have cropped it; then keep_half_m is None)."""
    ratio: np.ndarray
    grid: Grid
    keep_half_m: float | None = None
    notes: list = field(default_factory=list)
    cautions: list = field(default_factory=list)


def _flow_cfd(c: FlowContext) -> FlowResult:
    from . import cfd  # noqa: PLC0415
    grid, centres, notes, cautions = c.grid, c.centres, [], []
    if c.cfd_dir is None or not (Path(c.cfd_dir) / "cfd.npz").is_file():
        raise FlowError("No CFD run is stored for this map: run the wind map with the CFD engine first.")
    speeds, heights, stored, meta = cfd.load(c.cfd_dir)
    half = float(meta["core_half_m"])
    if c.keep_half_m is not None and abs(half - c.keep_half_m) > 1.0:
        raise FlowError("The stored CFD run covers another area than the map: run the wind map again.")
    if len(stored) != len(centres) or np.max(np.abs((np.asarray(stored) - centres + 180.0) % 360.0 - 180.0)) > 0.5:
        raise FlowError("The stored CFD run was made for other wind directions (sectors or vane correction): run the wind map again.")
    grid = grid.crop(half)
    if tuple(speeds.shape[2:]) != grid.shape:
        raise FlowError("The stored CFD run was made on another terrain grid: run the wind map again.")
    try:
        ratio = cfd.ratios(speeds, heights, c.height_m, grid, c.mast_xy)
    except cfd.CfdError as e:
        raise FlowError(str(e)) from e
    from . import cfd_quality  # noqa: PLC0415
    how = cfd_quality.settled(meta.get("sectors") or [], c.energy_share if c.energy_share is not None and len(c.energy_share) == len(meta.get("sectors") or []) else None)
    notes.append(f"CFD (OpenFOAM, steady RANS k-epsilon, neutral surface layer): terrain only, roughness length "
                 f"{meta['settings']['z0_m']:g} m everywhere, {meta['settings']['cell_m']:g} m cells over the map, "
                 f"{len(stored)} wind directions. No forest canopy, stability or Coriolis turning.")
    notes.append(cfd.CREDIT)
    if how["state"] != "settled":
        cautions.append(f"In {len(how['directions'])} of the {len(stored)} wind directions the CFD solution was still moving when it reached the "
                        "iteration limit (often behind steep ground, where the real flow is unsteady): their pattern is less "
                        "certain. A finer or longer run may settle it. " + how["text"])
    return FlowResult(ratio, grid, None, notes, cautions)             # already on the map area


def _flow_linear(c: FlowContext) -> FlowResult:
    ratio = linear_ratios(c.grid, c.centres, c.height_m, c.z0_m, c.mast_xy)
    return FlowResult(ratio, c.grid, c.keep_half_m,
                      [f"Bohemian linear flow model v{linear.__version__}: terrain only, roughness length {c.z0_m:g} m "
                       "everywhere. No roughness changes, obstacles, stability or flow separation."])


def _flow_atlas(c: FlowContext) -> FlowResult:
    grid, notes, cautions = c.grid, [], []
    layers = find_gwa_layers(c.gwa_dir) if c.gwa_dir else {}
    ratio2d = atlas_ratio(grid, layers, c.height_m, c.mast_xy)
    ratio2d = np.where(np.isfinite(ratio2d), ratio2d, 1.0)
    ratio = np.broadcast_to(ratio2d, (len(c.centres),) + grid.shape).copy()
    notes.append("Global Wind Atlas pattern scaled to the mast: the same ratio for every wind direction. "
                 "It is not a flow model; far from the mast and in complex terrain it is only as good as the atlas.")
    notes.append(GWA_CREDIT)
    near, interp = atlas_at(layers, c.height_m, *[float(v) for v in grid.to_latlon(*c.mast_xy)])
    if np.isfinite(near) and np.isfinite(interp) and abs(near / interp - 1.0) > MAST_SPREAD_LIMIT:
        d = 100.0 * abs(near / interp - 1.0)
        cautions.append(
            f"The atlas has {near:.2f} m/s at its grid point nearest the mast and {interp:.2f} m/s interpolated to "
            f"the mast's position, {d:.0f} % apart: its points are about 250 m apart and the mast stands between "
            f"them. The pattern is tied to the nearest point. Tied to the interpolated value, every wind speed away "
            f"from the mast would be about {d:.0f} % {'higher' if near > interp else 'lower'}.")
    return FlowResult(ratio, grid, c.keep_half_m, notes, cautions)


def _flow_linear_wide(c: FlowContext) -> FlowResult:
    wide = wide_terrain(c.grid, c.settings)
    if wide is None:
        raise FlowError("This model needs the terrain far around the map, from SRTM: open the project where it has an internet connection once.")
    return FlowResult(nested_ratios(c.grid, wide, c.centres, c.height_m, c.z0_m, c.mast_xy), c.grid, c.keep_half_m,
                      [f"Bohemian linear flow model v{linear.__version__} with the terrain out to {wide.x[-1] / 1000:.0f} km on {wide.res:g} m cells and the map's own cells for the "
                       f"detail. Roughness length {c.z0_m:g} m everywhere. No roughness changes, obstacles, stability or flow separation."])


def roughness_map(c: FlowContext):
    """The roughness map a run asks for: a land-cover or roughness GeoTIFF of the user's, or the land cover fetched
    for this project before. Nothing is downloaded from here."""
    from . import roughness  # noqa: PLC0415
    st = c.settings or {}
    f = st.get("landcover_file")
    if not f or not Path(str(f)).is_file():
        raise FlowError("This model needs a land-cover map: run the tool \"Land cover and roughness\" once for the site, or give your own GeoTIFF.")
    x, y = c.grid.x, c.grid.y
    half = max(abs(float(x[0])), abs(float(x[-1])), abs(float(y[0])), abs(float(y[-1]))) / 1000.0
    if c.keep_half_m is not None:
        half = min(half, c.keep_half_m / 1000.0 + 1.0)
    try:
        table = roughness.read_table(st["roughness_table"]) if st.get("roughness_table") else None
        return roughness.from_rasters([f], c.grid.lat0, c.grid.lon0, half + roughness.REACH_M / 1000.0, table=table,
                                      what="roughness" if st.get("landcover_kind") == "roughness" else "land cover", bound=str(st.get("roughness_bound") or ""))
    except (roughness.RoughnessError, OSError) as e:
        raise FlowError(str(e)) from e


def _flow_roughness(c: FlowContext) -> FlowResult:
    from . import roughness  # noqa: PLC0415
    rmap = roughness_map(c)
    grid, keep = c.grid, c.keep_half_m
    z0 = float(np.exp(rmap.ln_z0.mean()))
    wide = wide_terrain(grid, c.settings)
    hill = linear_ratios(grid, c.centres, c.height_m, z0, c.mast_xy) if wide is None else nested_ratios(grid, wide, c.centres, c.height_m, z0, c.mast_xy)
    if keep is not None:                                   # the hills need the margin, the roughness does not
        ry, rx = grid.crop_slices(keep)
        grid, hill, keep = grid.crop(keep), hill[:, ry, rx], None
    rough = roughness.ratio_grid(rmap, grid, c.mast_xy, c.centres, c.height_m)
    top = ", ".join(f"{k} {100 * v:.0f} %" for k, v in list(rmap.shares.items())[:4] if v >= 0.01)
    notes = [f"Bohemian linear flow model v{linear.__version__} for the terrain, times the effect of changing roughness (internal boundary layers, "
             f"v{roughness.__version__}). Mean roughness length of the map {z0:.3f} m" + (f"; land cover: {top}." if top else ".")
             + " Neutral air; a forest is a high roughness, not a canopy with a height.",
             f"Roughness alone changes the wind at {c.height_m:g} m by {100 * (float(np.percentile(rough, 1)) - 1):+.0f} to "
             f"{100 * (float(np.percentile(rough, 99)) - 1):+.0f} % of the reference point's, over directions and cells."]
    if "worldcover" in rmap.source.lower():
        notes.append(roughness.CREDIT)
    cautions = []
    if rmap.missing_share > 0.05:
        cautions.append(f"The land-cover map holds nothing for {100 * rmap.missing_share:.0f} % of the area the wind comes over: the mean roughness stands in there.")
    trees = sum(v for k, v in rmap.shares.items() if k in ("tree cover", "mangroves"))
    if trees > 0.10:
        cautions.append(f"Trees cover {100 * trees:.0f} % of the area. Their height is not in the map: near forest edges and low over trees the wind is less certain.")
    return FlowResult(hill * rough, grid, keep, notes, cautions)


REGIONAL_SIGMA_M = 3000.0      # one cell of the atlas's mesoscale model: only what is wider than this is taken from the atlas


def regional_factor(grid: Grid, local: np.ndarray, layers: dict, height_m: float, mast_xy=(0.0, 0.0), share=None, sigma_m: float = REGIONAL_SIGMA_M) -> np.ndarray:
    """[row, col] slow correction, 1 at the reference: how the atlas's wind changes across the map beyond what the
    local model already says, with everything narrower than sigma_m smoothed away. The atlas's own terrain detail is
    left out: the local model gives it direction by direction."""
    from scipy.ndimage import gaussian_filter  # noqa: PLC0415
    w = np.ones(local.shape[0]) / local.shape[0] if share is None else np.asarray(share, dtype=float) / float(np.sum(share))
    gap = np.log(atlas_ratio(grid, layers, height_m, mast_xy)) - np.log(np.tensordot(w, local, axes=1))
    ok = np.isfinite(gap)
    s = sigma_m / grid.res
    c = gaussian_filter(np.where(ok, gap, 0.0), s, mode="constant") / np.maximum(gaussian_filter(ok.astype(float), s, mode="constant"), 1e-9)
    r0, c0 = grid.index(*mast_xy)
    return np.exp(c - c[r0, c0])


def _flow_regional(c: FlowContext) -> FlowResult:
    layers = find_gwa_layers(c.gwa_dir) if c.gwa_dir else {}
    if not layers:
        raise FlowError("This model needs a folder of Global Wind Atlas wind-speed GeoTIFFs (names like KEN_wind-speed_100m.tif): give it as 'gwa_dir'.")
    r = _flow_roughness(c)
    f = regional_factor(r.grid, r.ratio, layers, c.height_m, c.mast_xy, c.energy_share)
    return FlowResult(r.ratio * f, r.grid, r.keep_half_m, r.notes + [
        f"The slow change of the wind across the map is the Global Wind Atlas's: {100 * (float(f.min()) - 1):+.0f} to {100 * (float(f.max()) - 1):+.0f} % of the reference point's wind, "
        f"smoothed over {REGIONAL_SIGMA_M / 1000:g} km. The terrain and the ground by direction are the program's own."],
        r.cautions + (["The atlas changes the wind across this map by more than 10 % beyond what terrain and ground explain. Only a second measurement tells whether that is so."]
                      if max(float(f.max()) - 1.0, 1.0 - float(f.min())) > 0.10 else []))


def _openfoam_state() -> tuple:
    from . import cfd  # noqa: PLC0415
    return (True, "") if cfd.available() else (False, "OpenFOAM was not found on this computer")


def _openfoam_version() -> str:
    from . import cfd  # noqa: PLC0415
    f = cfd.find_openfoam() or {}
    return str(f.get("version") or "")


def _rasterio_state() -> tuple:
    import importlib.util  # noqa: PLC0415
    return (True, "") if importlib.util.find_spec("rasterio") else (False, "the rasterio package is not installed")


_models.register(_models.Model(
    "linear", "flow", "Own linear flow model (terrain speed-up)",
    "Linear theory of flow over low hills (Jackson and Hunt, 1975), solved per wind direction sector on the terrain grid.",
    "Terrain grid, one roughness length, the reference point.",
    "Terrain only, neutral air, gentle slopes: not valid where the ground is steeper than about 30 % (17 degrees).",
    "Seconds on a laptop.", "MIT (part of Bohemian Wind)", "bohemian_wind/flow/linear.py", label="Experimental",
    evidence="Set against the measured Askervein hill (0.85 against 0.88 on the hill top at 10 m, wrong behind it) and five public mast "
             "pairs, where it was no better than carrying the wind unchanged for energy (docs/validation/flow-models.md). It knows only the terrain of the map.",
    evidence_ref="docs/validation/flow-models.md",
    default=True, version=lambda: linear.__version__, adapter=_flow_linear))
_models.register(_models.Model(
    "linear_wide", "flow", "Own linear flow model with the terrain far around",
    "The same linear theory, solved on two grids that add up: the broad terrain out to 30 km or more, and the detail of the map.",
    "Terrain grid of the map, SRTM terrain round it, one roughness length, the reference point.",
    "As the linear model: terrain only, neutral air, gentle slopes. It no longer depends on where the map ends.",
    "Seconds on a laptop.", "MIT (part of Bohemian Wind)", "bohemian_wind/flow/linear.py", label="Experimental",
    evidence="Within 0.4 % of one fine grid over the whole wide area, where the linear model cut off at the map's edge differs by 1 to 27 % "
    "(docs/validation/flow-models.md). Set against the Askervein hill and five public mast pairs.",
    version=lambda: linear.__version__, adapter=_flow_linear_wide))
_models.register(_models.Model(
    "roughness", "flow", "Own linear flow model with a land-cover roughness map",
    "The terrain speed-up of the linear model, times the effect of roughness that changes upwind: internal boundary layers ring by ring in "
    "each wind sector, relaxing to the geostrophic drag law (Troen and Petersen, 1989; Sempreviva and others, 1990).",
    "Terrain grid, a land-cover or roughness GeoTIFF reaching 20 km beyond the map, a table of roughness lengths, the reference point.",
    "Neutral air, gentle slopes, one roughness length for each land-cover class; no canopy height, stability or obstacles.",
    "Under a minute on a laptop.", "MIT (part of Bohemian Wind); ESA WorldCover land cover is CC BY 4.0", "bohemian_wind/flow/roughness.py",
    label="Experimental", evidence="Hand-worked single changes, uniform ground and the far limit (the program's tests). On five public mast pairs it "
    "changed the linear model's error by 0.1 points only: land cover round them is nearly uniform (docs/validation/flow-models.md).",
    version=lambda: _roughness_version(), available=_rasterio_state, adapter=_flow_roughness))
_models.register(_models.Model(
    "regional", "flow", "Own linear flow model with roughness, inside the atlas's regional pattern",
    "The linear model with a roughness map, direction by direction, times the slow change of the wind across the map from the Global Wind Atlas, smoothed over 3 km.",
    "As the model with a roughness map, and Global Wind Atlas GeoTIFF files for the area.",
    "As both: neutral air, gentle slopes, and the atlas's regional pattern taken as it is, the same for every direction.",
    "Under a minute on a laptop.", "MIT (part of Bohemian Wind); atlas data CC BY 4.0; ESA WorldCover land cover is CC BY 4.0", "bohemian_wind/flow/fields.py",
    label="Experimental", evidence="Turbines of operating farms and five public mast pairs (docs/validation/flow-models.md).",
    version=lambda: _roughness_version(), available=_rasterio_state, adapter=_flow_regional))
_models.register(_models.Model(
    "atlas", "flow", "Global Wind Atlas pattern scaled to the reference",
    "The atlas value at each cell over the atlas value at the reference point; the same ratio for every direction.",
    "Global Wind Atlas GeoTIFF files for the area (the user's download), the reference point.",
    "Not a flow model: it repeats the atlas's own pattern, made with a linear model on cells of about 250 m.",
    "Seconds.", "Program code MIT; atlas data CC BY 4.0 (DTU, World Bank Group, Vortex, ESMAP)", "globalwindatlas.info",
    label="Experimental", evidence="Unit and coordinate checks; no comparison with measurements published.",
    version=lambda: "Global Wind Atlas 4.0 files", available=_rasterio_state, adapter=_flow_atlas))
_models.register(_models.Model(
    "cfd", "flow", "CFD with OpenFOAM (steady RANS)",
    "Steady Reynolds-averaged Navier-Stokes, k-epsilon, neutral surface layer, one run per wind direction sector.",
    "Terrain grid, one roughness length, cell size; OpenFOAM installed (it comes with the Windows setup program).",
    "Terrain only; no forest canopy, stability or Coriolis turning. A screening run, not a flow study.",
    "Hours of computing; several GB of memory.",
    "OpenFOAM is GPL-3.0 and runs as a separate, unmodified program; the set-up files are MIT", "openfoam.org / openfoam.com",
    label="Experimental", evidence="Invented hills with known behaviour; no public comparison with a second mast.",
    version=_openfoam_version, available=_openfoam_state, adapter=_flow_cfd))


def _roughness_version() -> str:
    from . import roughness  # noqa: PLC0415
    return roughness.__version__


def engines() -> tuple:
    """The flow models that can be chosen for a wind map."""
    return tuple(_models.keys("flow"))


ENGINES = ("linear", "linear_wide", "roughness", "regional", "atlas", "cfd")       # those that come with the program; engines() also names those added


def wind_field(grid: Grid, clim: dict, height_m: float, engine: str = "linear", z0_m: float = 0.05,
               lt_factor: float = 1.0, alpha: float | None = None, gwa_dir=None, mast_xy=(0.0, 0.0),
               keep_half_m: float | None = None, rotate_deg: float = 0.0, cfd_dir=None, settings: dict | None = None) -> WindField:
    """Wind at every cell of the grid at height_m, from the mast's wind climate. lt_factor multiplies the climate's
    speeds (climate.speed_scale: the long-term mean, or the seasonally balanced measured mean).

    The engine is a flow model of the catalogue (bohemian_wind.models): its adapter turns the shared inputs into the
    ratios. keep_half_m: the result is cropped to this half-width. Run the engine on a grid about a quarter wider
    than the area wanted: the linear model fades the terrain out near the edges of its domain."""
    try:
        model = _models.get("flow", engine)
    except _models.ModelError:
        raise FlowError(f"Unknown engine '{engine}'. Choose one of: {', '.join(engines())}.") from None
    centres, f, A, k = _climate.at_height(clim, height_m, alpha=alpha, factor=lt_factor)
    if rotate_deg:
        centres = (centres + rotate_deg) % 360.0
    energy = np.asarray(f) * np.asarray(A) ** 3 * np.array([math.gamma(1.0 + 3.0 / max(float(v), 0.5)) for v in np.broadcast_to(k, np.shape(f))])
    res = model.adapter(FlowContext(grid=grid, centres=centres, height_m=float(height_m), z0_m=float(z0_m), mast_xy=mast_xy,
                                    keep_half_m=keep_half_m, gwa_dir=gwa_dir, cfd_dir=cfd_dir, settings=dict(settings or {}),
                                    energy_share=energy / energy.sum() if energy.sum() > 0 else None))
    ratio, grid, keep_half_m = res.ratio, res.grid, res.keep_half_m
    notes, cautions = list(res.notes), list(res.cautions)
    if model.label == "Experimental" and engine not in ENGINES:
        cautions.append(f"{model.name} is listed as Experimental: it runs and its inputs are documented, but its results "
                        "have not been compared with published cases in this program. Set it beside another method.")
    clipped = (ratio < RATIO_LIMITS[0]) | (ratio > RATIO_LIMITS[1])
    clipped_share = float(clipped.mean())
    ratio = np.clip(ratio, *RATIO_LIMITS)
    if keep_half_m is not None:
        ry, rx = grid.crop_slices(keep_half_m)
        grid, ratio = grid.crop(keep_half_m), ratio[:, ry, rx]
    steep = float((grid.slope_pct > STEEP_LIMIT_PCT).mean())
    if steep > 0.02 and engine != "cfd":
        notes.append(f"{100 * steep:.0f} % of the area is steeper than {STEEP_LIMIT_PCT:.0f} % (17 degrees). "
                     + ("Linear flow models over-predict speed-ups on steep ground" if engine in ("linear", "linear_wide", "roughness") else
                        "Neither the atlas nor a linear flow model resolves the wind on ground this steep" if engine == "atlas"
                        else "Check that this model is meant for ground this steep")
                     + ": treat the windiest cells with care.")
    if clipped_share > 0.001:
        notes.append(f"{100 * clipped_share:.1f} % of the ratios fell outside {RATIO_LIMITS[0]:g}-{RATIO_LIMITS[1]:g} "
                     "and were limited to that range.")
    sector_means = f * _climate.weibull_mean(A, k)
    mean_ws = np.tensordot(sector_means, ratio, axes=(0, 0))
    return WindField(grid=grid, height_m=float(height_m), centres=centres, ratio=ratio, mean_ws=mean_ws,
                     mast_mean_ws=float(sector_means.sum()), engine=engine, notes=notes, steep_share=steep,
                     clipped_share=clipped_share, cautions=cautions)
