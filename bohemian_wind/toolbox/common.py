"""What several tools share: reading points and boundaries, terrain for a place, and writing tables."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from .. import terrain
from . import ToolError

POINT_FILES = "CSV with latitude and longitude, GeoJSON, KML, KMZ, a shapefile (.shp or zipped) or a GeoPackage"


def tiles_home() -> Path:
    p = Path.home() / ".bohemian-wind" / "terrain tiles"
    p.mkdir(parents=True, exist_ok=True)
    return p


def features(path) -> list:
    from ..environment import constraints  # noqa: PLC0415
    try:
        return constraints.read_features(path)
    except constraints.ConstraintError as e:
        raise ToolError(str(e)) from e


def latlon_points(path, prefix: str, what: str) -> list:
    """Points of a file as [{"name", "lat", "lon"}]; unnamed points are numbered."""
    out = []
    for f in features(path):
        if f.kind != "point":
            continue
        lat, lon = f.coords[0]
        out.append({"name": f.name or f"{prefix}{len(out) + 1:02d}", "lat": float(lat), "lon": float(lon)})
    if not out:
        raise ToolError(f"No points were found in {Path(path).name}: the {what} file needs one point each ({POINT_FILES}).")
    names = [p["name"] for p in out]
    if len(set(names)) != len(names):                      # the same name twice: keep them apart
        seen: dict = {}
        for p in out:
            seen[p["name"]] = seen.get(p["name"], 0) + 1
            if names.count(p["name"]) > 1:
                p["name"] = f"{p['name']} ({seen[p['name']]})"
    return out


def boundary(path) -> list:
    """The polygons of a boundary file, each [(lat, lon), ...]."""
    polys = [f.coords for f in features(path) if f.kind == "polygon"]
    if not polys:
        raise ToolError(f"No outline was found in {Path(path).name}: a boundary is a closed area (polygon), drawn for "
                        "example in Google Earth and saved as KML or KMZ.")
    return polys


def centre_of(points: list) -> tuple:
    lat = np.array([p["lat"] for p in points], dtype=float)
    lon = np.array([p["lon"] for p in points], dtype=float)
    return float((lat.min() + lat.max()) / 2), float((lon.min() + lon.max()) / 2)


def grid_for(lat0: float, lon0: float, half_km: float, res: float, source: str, flat_elev: float = 0.0, log=print):
    """The terrain round a point: 'flat' (no heights), or 'srtm' (downloaded once and kept on this computer)."""
    half_km = float(max(half_km, 1.0))
    cells = (2 * half_km * 1000.0 / res) ** 2
    if cells > 4.0e6:
        res = float(np.ceil(2 * half_km * 1000.0 / 2000.0 / 10.0) * 10.0)
    if source == "flat":
        return terrain.from_function(lambda x, y: np.zeros_like(x, dtype=float) + flat_elev, lat0, lon0, half_km=half_km, res=res,
                                     source="flat ground assumed (no terrain heights)")
    tiles = terrain.needed_tiles(lat0, lon0, half_km)
    tdir = tiles_home()
    missing = [t for t in tiles if not (tdir / f"{t}.hgt").is_file()]
    if missing:
        log(f"Downloading terrain heights ({', '.join(missing)}) ...")
    try:
        terrain.fetch_tiles(tiles, tdir, log=log)
        return terrain.from_srtm(tdir, lat0, lon0, half_km=half_km, res=res)
    except terrain.TerrainError as e:
        raise ToolError(f"{e} To work without terrain heights, choose flat ground.") from e


def locate(points: list, grid) -> list:
    """Add local x, y (metres on the grid) to points with lat, lon; say which lie outside the grid."""
    out = []
    for p in points:
        x, y = grid.to_xy(p["lat"], p["lon"])
        out.append({**p, "x": float(x), "y": float(y)})
    return out


def write_csv(path: Path, head: list, rows: list) -> str:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(head)
        w.writerows(rows)
    return path.name


def span_km(a: list, b: list, lat0: float, lon0: float) -> float:
    """Half-width in km that holds every point of a and b round the centre."""
    mx, my = terrain.metres_per_degree(lat0)
    d = [max(abs((p["lat"] - lat0) * my), abs((p["lon"] - lon0) * mx)) for p in list(a) + list(b)]
    return float(max(d) / 1000.0) if d else 1.0
