"""Layers of the map that are worked out only when somebody switches them on: the slope of the ground, the land cover, and the wakes.

The list of layers names them, with their classes and colours (layers). The page asks for the picture when the layer is switched on, and it is made
then, once, and kept with the other pictures of the map until what it rests on changes (make). So the map opens as fast as it did without them.

    slope        the slope of every cell of the project's terrain, the same slope that the siting rules read
    land_cover   the land cover that the project's roughness rests on, or the one fetched last by Land cover and roughness
    wakes        how much slower the wind is behind the turbines, by the wake model of the layout, for the one direction and the mean speed that bring
                 the most energy. One direction says who stands in whose wake; the yearly loss is in Layout and energy

[COMPLIANCE] Pictures to look at. The figures of a calculation never come from here.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np

SLOPE = ((5.0, "5 to 10", "#f1e2ae"), (10.0, "10 to 15", "#e8bd66"), (15.0, "15 to 20", "#d68b3a"), (20.0, "20 to 30", "#b45424"), (30.0, "over 30", "#74260f"))
WAKE = ((2.0, "2 to 5", "#d9e6f5"), (5.0, "5 to 10", "#a9c5e8"), (10.0, "10 to 15", "#7a9fd6"), (15.0, "15 to 20", "#5a78bf"), (20.0, "20 to 30", "#4a4fa0"), (30.0, "over 30", "#3b2a78"))
COVER = {10: "#1f6b3a", 20: "#a7b053", 30: "#dbe38a", 40: "#e2a6d4", 50: "#c5432f", 60: "#cfc7b4", 70: "#eef3f7", 80: "#2f7dc4", 90: "#4fb3ad", 95: "#0f8f76", 100: "#e6dfc3"}
KEYS = ("slope", "land_cover", "wakes")
MOST_PIXELS = 900                 # along the longer side of a picture
ROUND_M = 2500.0                  # the wakes are drawn this far beyond the outermost turbines


def _rgb(c: str) -> tuple:
    return tuple(int(c[i:i + 2], 16) for i in (1, 3, 5))


def _classed(v, classes, alpha: int = 170):
    """A picture of a grid (rows from the south) in classes from their lower edge on; below the first class nothing is drawn."""
    rgba = np.zeros(v.shape + (4,), np.uint8)
    for low, _, colour in classes:
        rgba[np.isfinite(v) & (v >= low)] = (*_rgb(colour), alpha)
    return np.flipud(rgba)


def _terrain(project) -> Path:
    return project.folder / "terrain" / "grid.npz"


def cover_file(project) -> tuple:
    """(the land-cover raster of the project, its table of classes), or (None, None): the file of the settings, the one fetched into the project, or
    the one of the newest run of Land cover and roughness. A raster of roughness lengths has no classes to show."""
    from . import mapdata  # noqa: PLC0415
    from .flow import roughness  # noqa: PLC0415
    s = project.roughness_settings()
    f, table = s.get("landcover_file"), roughness.TABLE
    if f and s.get("landcover_kind") == "roughness":
        return None, None
    if s.get("roughness_table"):
        try:
            table = roughness.read_table(s["roughness_table"])
        except (roughness.RoughnessError, OSError, ValueError):
            pass
    if not f:
        rec, folder = mapdata._last_run(project, "land_cover")      # noqa: SLF001
        f = next(iter(sorted(folder.glob("*.tif"))), None) if rec and folder else None
    return (Path(f), table) if f and Path(f).is_file() else (None, None)


def _read_cover(path: Path, box: list, most: int):
    """(the classes as a grid with rows from the north, its bounds), read thinned out, for the part of the raster inside the box."""
    import rasterio  # noqa: PLC0415
    from rasterio.enums import Resampling  # noqa: PLC0415
    from rasterio.windows import bounds as window_bounds  # noqa: PLC0415
    from rasterio.windows import from_bounds  # noqa: PLC0415
    (s, w), (n, e) = box
    with rasterio.open(path) as src:
        if src.crs is not None and src.crs.to_epsg() != 4326:
            return None, None
        b = src.bounds
        w, e, s, n = max(w, b.left), min(e, b.right), max(s, b.bottom), min(n, b.top)
        if w >= e or s >= n:
            return None, None
        win = from_bounds(w, s, e, n, transform=src.transform).round_offsets().round_lengths()
        k = max(1.0, max(win.width, win.height) / most)
        v = src.read(1, window=win, out_shape=(max(1, int(win.height / k)), max(1, int(win.width / k))), resampling=Resampling.nearest)
        x0, y0, x1, y1 = window_bounds(win, src.transform)
    return v, [[y0, x0], [y1, x1]]


def _wind(project) -> dict | None:
    """The one wind the wakes are drawn for: the direction that brings the most energy, and its mean speed, at the hub."""
    from . import climate as _climate  # noqa: PLC0415
    lay = project.result("layout")
    clim = project.climate()
    centres, f, A, k = (np.asarray(v, float) for v in _climate.at_height(clim, float(lay["turbine"]["hub_m"]), alpha=project.alpha(clim)[0], factor=project.speed_scale(clim)["scale"]))
    e = f * A ** 3 * np.array([math.gamma(1.0 + 3.0 / x) for x in k])
    i = int(np.nanargmax(e))
    return {"wd": round(float(centres[i]) + float(project.vane_offset()[0] or 0.0)) % 360, "ws": float(np.clip(round(2.0 * A[i] * math.gamma(1.0 + 1.0 / k[i])) / 2.0, 6.0, 12.0))}


def _drawn_by(project) -> str | None:
    """The wake model of the layout when it can draw a map of its wakes: PyWake's own three; an added model gives the turbines alone."""
    from .energy import wakes  # noqa: PLC0415
    lay = project.result("layout")
    return lay["wake_model"] if lay and lay.get("wake_model") in wakes.WAKE_MODELS and lay.get("turbine") and lay.get("ti") else None


def _mark(project, key: str) -> str:
    from . import mapdata  # noqa: PLC0415
    if key == "slope":
        return mapdata._mark("slope", *mapdata._seen(_terrain(project)))                                          # noqa: SLF001
    if key == "land_cover":
        f, table = cover_file(project)
        return mapdata._mark("cover", str(f), *mapdata._seen(f), *mapdata._seen(_terrain(project)), sorted(table.items(), key=str) if table else "")      # noqa: SLF001
    lay = project.result("layout")
    return mapdata._mark("wakes", lay.get("at"), lay["wake_model"], _wind(project))                               # noqa: SLF001


def _at(project, key: str) -> dict:
    return {"file": f"{key}.png", "where": "made", "v": _mark(project, key), "waits": True}


def layers(project, grid) -> list:
    """The three as the list of layers names them, each where the project has what it needs. Nothing is worked out here."""
    from . import mapdata  # noqa: PLC0415
    out = []
    if grid is not None:
        most = project.s["layout"]["rules"].get("slope_max_pct")
        out.append(mapdata.layer("slope", "Ground", "Slope of the ground", "picture", **_at(project, "slope"), bounds=mapdata.bounds_of(grid), classes=[[t, c] for _, t, c in SLOPE], unit="%",
                                 note=f"Under 5 % nothing is drawn. The layout uses ground up to {most:g} %." if most is not None else "Under 5 % nothing is drawn."))
        f, table = cover_file(project)
        if f is not None:
            v, box = _read_cover(f, mapdata.bounds_of(grid), 240)
            there = [int(c) for c in np.unique(v)] if v is not None else []
            known = [[str(table[c][0]), COVER.get(c, "#9aa3ad")] for c in there if c in table]
            if known:
                from .flow import roughness  # noqa: PLC0415
                out.append(mapdata.layer("land_cover", "Ground", "Land cover", "picture", **_at(project, "land_cover"), bounds=box, classes=known, unit="",
                                         note=f"From {f.name}. The roughness of the ground rests on it only where the wind map uses the roughness model.",
                                         credit=roughness.CREDIT if "worldcover" in f.name.lower() or f.name == "landcover.tif" else ""))
    if _drawn_by(project) and not project.stale_reason("layout"):
        w, lay = _wind(project), project.result("layout")
        lat, lon = [q["lat"] for q in lay["positions"]], [q["lon"] for q in lay["positions"]]
        dy = ROUND_M / 111200.0
        dx = dy / max(math.cos(math.radians(sum(lat) / len(lat))), 0.05)
        out.append(mapdata.layer("wakes", "Wind", f"Wakes, wind from {w['wd']}° at {w['ws']:g} m/s", "picture", **_at(project, "wakes"), bounds=[[min(lat) - dy, min(lon) - dx], [max(lat) + dy, max(lon) + dx]],
                                 classes=[[t, c] for _, t, c in WAKE], unit="% slower",
                                 note="The direction that brings the most energy, at its mean speed, by the wake model of the layout. To look at: the loss of a year is in Layout and energy."))
    return out


def make(project, key: str) -> Path:
    """The picture of one of the three, made now or the time before."""
    from PIL import Image  # noqa: PLC0415

    from . import mapdata  # noqa: PLC0415
    home, mark = mapdata.kept(project), _mark(project, key)
    pic, about = home / f"made_{key}.png", home / f"made_{key}.json"
    with mapdata._LOCK:                                            # noqa: SLF001
        if mapdata._held(about).get("mark") == mark and pic.is_file():                                            # noqa: SLF001
            return pic
    rgba = {"slope": _slope, "land_cover": _cover, "wakes": _wakes}[key](project)
    with mapdata._LOCK:                                            # noqa: SLF001
        mapdata._put(pic, lambda p: Image.fromarray(rgba, "RGBA").save(p))                                        # noqa: SLF001
        mapdata._put(about, lambda p: p.write_text(json.dumps({"mark": mark}), encoding="utf-8"))                 # noqa: SLF001
    return pic


def _slope(project):
    from .terrain import Grid  # noqa: PLC0415
    v = Grid.load(_terrain(project)).slope_pct
    k = max(1, math.ceil(max(v.shape) / (2 * MOST_PIXELS)))
    rgba = _classed(v[::k, ::k], SLOPE)
    n = max(1, round(MOST_PIXELS / max(rgba.shape[:2])))
    return np.repeat(np.repeat(rgba, n, axis=0), n, axis=1) if n > 1 else rgba


def _cover(project):
    from . import mapdata  # noqa: PLC0415
    from .terrain import Grid  # noqa: PLC0415
    f, table = cover_file(project)
    v, _ = _read_cover(f, mapdata.bounds_of(Grid.load(_terrain(project))), MOST_PIXELS)
    rgba = np.zeros(v.shape + (4,), np.uint8)
    for c in np.unique(v):
        if int(c) in table:
            rgba[v == c] = (*_rgb(COVER.get(int(c), "#9aa3ad")), 165)
    return rgba


def deficit(project, cell_m: float = 40.0) -> tuple:
    """(x, y, per cent slower) round the layout for the wind of _wind, by the layout's own wake model, in metres round the reference point."""
    import warnings  # noqa: PLC0415

    from py_wake import HorizontalGrid  # noqa: PLC0415

    from . import climate as _climate  # noqa: PLC0415
    from .energy import wakes  # noqa: PLC0415
    from .energy.turbine import from_dict, generic_model  # noqa: PLC0415
    lay, w, clim = project.result("layout"), _wind(project), project.climate()
    t = from_dict(lay["turbine"])
    x, y = (np.array([float(q[k]) for q in lay["positions"]]) for k in ("x", "y"))
    centres, f, A, k = _climate.at_height(clim, t.hub_m, alpha=project.alpha(clim)[0], factor=project.speed_scale(clim)["scale"])
    site = wakes.site_for(np.ones((len(x), len(centres))), centres, f, A, k, float(lay["ti"]))
    span = max(np.ptp(x), np.ptp(y)) + 2 * ROUND_M
    cell = max(cell_m, span / 320.0)
    gx, gy = (np.arange(v.min() - ROUND_M, v.max() + ROUND_M + cell / 2, cell) for v in (x, y))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sim = wakes.wake_model(lay["wake_model"], site, generic_model(t, float(lay.get("rho_hub") or 1.225), float(lay["ti"])))(x, y, wd=[w["wd"]], ws=[w["ws"]])
        flow = sim.flow_map(HorizontalGrid(x=gx, y=gy, h=t.hub_m))
        v = np.asarray(flow.WS_eff.squeeze(), dtype=float)
    return gx, gy, 100.0 * (1.0 - v / w["ws"])


def _wakes(project):
    from .terrain import Grid  # noqa: PLC0415
    gx, gy, v = deficit(project)
    lay = project.result("layout")
    # the picture lies between latitudes and longitudes, the wakes between metres: each pixel takes the nearest place of the plan
    (s, w), (n, e) = next(x for x in layers(project, None) if x["key"] == "wakes")["bounds"]
    H = min(MOST_PIXELS, 2 * len(gy))
    W = max(1, round(H * (e - w) * math.cos(math.radians((s + n) / 2)) / (n - s)))
    lat, lon = s + (np.arange(H) + 0.5) / H * (n - s), w + (np.arange(W) + 0.5) / W * (e - w)
    if _terrain(project).is_file():
        grid = Grid.load(_terrain(project))
        LON, LAT = np.meshgrid(lon, lat)
        px, py = grid.to_xy(LAT, LON)
    else:
        q0 = lay["positions"][0]
        my = 111200.0
        px, py = np.meshgrid(q0["x"] + (lon - q0["lon"]) * my * math.cos(math.radians(q0["lat"])), q0["y"] + (lat - q0["lat"]) * my)
    i = np.rint((np.asarray(py) - gy[0]) / (gy[1] - gy[0])).astype(int)
    j = np.rint((np.asarray(px) - gx[0]) / (gx[1] - gx[0])).astype(int)
    on = (i >= 0) & (i < len(gy)) & (j >= 0) & (j < len(gx))
    out = np.where(on, v[np.clip(i, 0, len(gy) - 1), np.clip(j, 0, len(gx) - 1)], np.nan)
    return _classed(out, WAKE, 185)
