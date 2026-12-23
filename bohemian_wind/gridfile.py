"""The wind map as a GIS raster: values to click, contour and style in QGIS or any GIS program.

The map's grid is regular in latitude and longitude (terrain.Grid: metres from a reference point, at that point's
metres per degree), so it is written as it is, on WGS84 latitude and longitude (EPSG:4326), with no resampling: a GeoTIFF
when the rasterio package is there (the Windows setup program carries it), otherwise an ESRI ASCII grid with its .prj,
which every GIS program reads. Cells without a value hold -9999.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .terrain import metres_per_degree

NODATA = -9999.0
WGS84_PRJ = ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
             'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')


def geometry(grid) -> dict:
    """West and north edges and the cell size in degrees of a terrain.Grid."""
    m_lon, m_lat = metres_per_degree(grid.lat0)
    res = float(grid.res)
    dlon, dlat = res / m_lon, res / m_lat
    west = grid.lon0 + float(grid.x[0]) / m_lon - dlon / 2.0
    south = grid.lat0 + float(grid.y[0]) / m_lat - dlat / 2.0
    ny, nx = grid.shape
    return {"west": west, "south": south, "north": south + ny * dlat, "east": west + nx * dlon, "dlon": dlon, "dlat": dlat,
            "nx": nx, "ny": ny}


def write(stem, grid, values, use_rasterio: bool | None = None) -> Path:
    """stem: the path without its suffix. values[row, col] on the grid, row 0 the southern edge. Returns the file written."""
    return write_geo(stem, geometry(grid), values, use_rasterio)


def write_geo(stem, g: dict, values, use_rasterio: bool | None = None, quantity: str = "mean wind speed", units: str = "m/s") -> Path:
    """As write, for a grid given by its geometry (west, south, north, dlon, dlat, nx, ny): values[row, col], row 0 the
    southern edge."""
    stem = Path(stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    values = np.asarray(values, dtype=float)
    if values.shape != (g["ny"], g["nx"]):
        raise ValueError(f"values are {values.shape}, the grid is {(g['ny'], g['nx'])}")
    top_down = np.where(np.isfinite(values), values, NODATA)[::-1, :].astype("float32")
    if use_rasterio is None:
        use_rasterio = has_rasterio()
    if use_rasterio:
        import rasterio  # noqa: PLC0415
        from rasterio.transform import from_origin  # noqa: PLC0415
        path = stem.with_suffix(".tif")
        north = g.get("north", g["south"] + g["ny"] * g["dlat"])
        with rasterio.open(path, "w", driver="GTiff", height=g["ny"], width=g["nx"], count=1, dtype="float32",
                           crs="EPSG:4326", transform=from_origin(g["west"], north, g["dlon"], g["dlat"]),
                           nodata=NODATA, compress="deflate") as dst:
            dst.write(top_down, 1)
            dst.update_tags(1, units=units, quantity=quantity)
        return path
    path = stem.with_suffix(".asc")
    head = (f"ncols {g['nx']}\nnrows {g['ny']}\nxllcorner {g['west']:.10f}\nyllcorner {g['south']:.10f}\n"
            f"dx {g['dlon']:.12f}\ndy {g['dlat']:.12f}\nNODATA_value {NODATA:g}\n")
    with open(path, "w", encoding="ascii") as fh:
        fh.write(head)
        for row in top_down:
            fh.write(" ".join(f"{v:.3f}" for v in row) + "\n")
    stem.with_suffix(".prj").write_text(WGS84_PRJ, encoding="ascii")
    return path


def has_rasterio() -> bool:
    try:
        import rasterio  # noqa: F401, PLC0415
        return True
    except ImportError:
        return False


class GridFileError(RuntimeError):
    """A raster the program cannot use; the message says why."""


def read(path) -> tuple:
    """(geometry, values[row, col] with row 0 the southern edge, NaN where empty) of a wind-speed raster in latitude and
    longitude: a GeoTIFF (needs rasterio) or an ESRI ASCII grid (cellsize, or dx and dy; corner or centre origin)."""
    path = Path(path)
    if path.suffix.lower() in (".tif", ".tiff"):
        if not has_rasterio():
            raise GridFileError(f"{path.name}: reading a GeoTIFF needs the 'rasterio' package (the Windows setup program "
                                "carries it). An ESRI ASCII grid (.asc) can be read without it.")
        import rasterio  # noqa: PLC0415
        with rasterio.open(path) as src:
            epsg = src.crs.to_epsg() if src.crs is not None else None
            if epsg not in (4326, None):
                raise GridFileError(f"{path.name} is not in latitude and longitude (EPSG:4326) but EPSG:{epsg}: reproject it "
                                    "first, for example with QGIS.")
            tf = src.transform
            if abs(tf.b) > 1e-12 or abs(tf.d) > 1e-12 or tf.e >= 0:
                raise GridFileError(f"{path.name} is rotated or stored bottom-up: the program reads north-up rasters only.")
            data = src.read(1).astype(float)
            nodata = src.nodata
        if nodata is not None:
            data[data == nodata] = np.nan
        ny, nx = data.shape
        g = {"west": tf.c, "north": tf.f, "dlon": tf.a, "dlat": -tf.e, "nx": nx, "ny": ny}
        g["south"], g["east"] = g["north"] - ny * g["dlat"], g["west"] + nx * g["dlon"]
        return g, data[::-1, :]
    if path.suffix.lower() == ".asc":
        lines = path.read_text(encoding="ascii", errors="replace").splitlines()
        head, i = {}, 0
        while i < len(lines) and lines[i].split() and lines[i].split()[0][0].isalpha():
            k, v = lines[i].split()[:2]
            head[k.lower()] = float(v)
            i += 1
        try:
            nx, ny = int(head["ncols"]), int(head["nrows"])
            dlon = head.get("dx", head.get("cellsize"))
            dlat = head.get("dy", head.get("cellsize"))
            if dlon is None or dlat is None:
                raise KeyError("cellsize")
            if "xllcorner" in head:
                west = head["xllcorner"]
            else:
                west = head["xllcenter"] - dlon / 2.0
            if "yllcorner" in head:
                south = head["yllcorner"]
            else:
                south = head["yllcenter"] - dlat / 2.0
        except KeyError as e:
            raise GridFileError(f"{path.name}: the ESRI ASCII header lacks {e.args[0]}.") from e
        vals = np.array([[float(x) for x in ln.split()] for ln in lines[i:i + ny] if ln.strip()], dtype=float)
        if vals.shape != (ny, nx):
            raise GridFileError(f"{path.name}: the header says {ny} rows of {nx} values, the file holds {vals.shape}.")
        nod = head.get("nodata_value")
        if nod is not None:
            vals[vals == nod] = np.nan
        if abs(west) > 360 or abs(south) > 90:
            raise GridFileError(f"{path.name} is not in latitude and longitude: reproject it to WGS84 first.")
        g = {"west": west, "south": south, "dlon": dlon, "dlat": dlat, "nx": nx, "ny": ny,
             "north": south + ny * dlat, "east": west + nx * dlon}
        return g, vals[::-1, :]
    raise GridFileError(f"{path.name}: give a GeoTIFF (.tif) or an ESRI ASCII grid (.asc).")


def cell_centres(g: dict) -> tuple:
    """(lat of each row, lon of each column), row 0 the southern edge."""
    lat = g["south"] + (np.arange(g["ny"]) + 0.5) * g["dlat"]
    lon = g["west"] + (np.arange(g["nx"]) + 0.5) * g["dlon"]
    return lat, lon


def value_at(g: dict, values, lat: float, lon: float) -> float:
    """The value of the cell that holds the point (NaN outside the grid or in an empty cell)."""
    c = int(np.floor((lon - g["west"]) / g["dlon"]))
    r = int(np.floor((lat - g["south"]) / g["dlat"]))
    if 0 <= r < g["ny"] and 0 <= c < g["nx"]:
        return float(values[r, c])
    return float("nan")


def read_asc(path) -> tuple:
    """(header, values top-down) of an ESRI ASCII grid this module wrote: for the tests."""
    lines = Path(path).read_text(encoding="ascii").splitlines()
    head = {k.lower(): float(v) for k, v in (ln.split() for ln in lines[:7])}
    vals = np.array([[float(x) for x in ln.split()] for ln in lines[7:]])
    return head, vals
