"""What the tools for roads, earthworks, foundations and cables share: the site and its terrain, line files, an invented site."""
from __future__ import annotations

import json
from pathlib import Path
from xml.sax.saxutils import escape

import numpy as np

from .. import terrain
from . import Param, ToolError, common

COLOURS = {"Road": "ff2a6fd6", "Existing road": "ff888888", "Cable": "ffb07a1f", "Export line": "ff1f1fb0", "Pad": "ff2ca02c", "Crossing": "ffd6a02a", "Point": "ff222222"}

TERRAIN = Param("terrain", "Terrain heights", "choice", default="srtm", choices=("srtm", "project", "flat"), words=common.heights("srtm", "project", "flat"),
                help=f"{common.HEIGHTS_KEPT} The other two work offline.")
PROJECT = Param("project", "Project folder", "folder", advanced=True, help="Only for the terrain of a project.")
TURBINES = Param("turbines", "Turbine positions", "file", required=True, help=f"One point per turbine: {common.POINT_FILES}.")


def pair(a: dict, stem: str, what: str) -> dict | None:
    """A place typed as latitude and longitude: both, or neither."""
    la, lo = a.get(f"{stem}_lat"), a.get(f"{stem}_lon")
    if (la is None) != (lo is None):
        raise ToolError(f"Give both the latitude and the longitude of {what}, or neither.")
    return None if la is None else {"name": what, "lat": float(la), "lon": float(lo)}


def site(a: dict, extra: list = (), *, res: float = 30.0, margin_km: float = 1.5, log=print) -> tuple:
    """(turbines with x and y, the other points with x and y, the terrain) for a tool's inputs."""
    from .infrastructure import own_terrain  # noqa: PLC0415
    turbines = common.latlon_points(a["turbines"], "T", "turbines")
    extra = [p for p in extra if p]
    pts = turbines + extra
    lat0, lon0 = common.centre_of(pts)
    mx, my = terrain.metres_per_degree(lat0)
    half = max(max(abs(p["lat"] - lat0) * my, abs(p["lon"] - lon0) * mx) for p in pts) / 1000.0 + margin_km
    if half > 45:
        raise ToolError("The points spread over more than 80 km: are latitude and longitude the right way round?")
    grid = own_terrain(a.get("project"), pts) if a["terrain"] == "project" else common.grid_for(lat0, lon0, half, res, a["terrain"], log=log)
    return common.locate(turbines, grid), common.locate(extra, grid), grid


def lines_of(path, what: str) -> list:
    """The lines of a file: [(name, [(lat, lon), ...])]; the outline of an area counts as a line."""
    out = []
    for f in common.features(path):
        if f.kind == "line":
            out.append((f.name, f.coords))
        elif f.kind == "polygon":
            out += [(f.name, r) for r in f.coords]
    if not out:
        raise ToolError(f"No line was found in {Path(path).name}: the {what} file needs lines (GeoJSON, KML, KMZ, a shapefile or a GeoPackage).")
    return out


def segments(lines: list, grid) -> tuple:
    """(x1, y1, x2, y2) of every stretch of the lines in local metres, and the line each belongs to."""
    segs, of = [], []
    for i, (_, c) in enumerate(lines):
        x, y = grid.to_xy([p[0] for p in c], [p[1] for p in c])
        segs.append(np.column_stack([x[:-1], y[:-1], x[1:], y[1:]]))
        of += [i] * (len(c) - 1)
    return (np.vstack(segs) if segs else np.zeros((0, 4))), np.array(of, dtype=int)


def line_feature(grid, x, y, props: dict, z=None) -> dict:
    la, lo = grid.to_latlon(np.asarray(x), np.asarray(y))
    xyz = np.column_stack([np.round(lo, 7), np.round(la, 7)] + ([np.round(z, 2)] if z is not None else []))
    return {"type": "Feature", "properties": props, "geometry": {"type": "LineString", "coordinates": xyz.tolist()}}


def ring_feature(grid, xy, props: dict) -> dict:
    la, lo = grid.to_latlon(np.asarray(xy)[:, 0], np.asarray(xy)[:, 1])
    ring = np.column_stack([np.round(lo, 7), np.round(la, 7)]).tolist()
    return {"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": [ring + ring[:1]]}}


def point_feature(lat, lon, props: dict) -> dict:
    return {"type": "Feature", "properties": props, "geometry": {"type": "Point", "coordinates": [round(float(lon), 7), round(float(lat), 7)]}}


def write_map(out: Path, stem: str, title: str, feats: list) -> list:
    """The features as GeoJSON and as KML; the names of the two files."""
    (out / f"{stem}.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}, ensure_ascii=False), encoding="utf-8")
    k = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>', f"<name>{escape(title)}</name>"]
    for name, colour in COLOURS.items():
        k.append(f'<Style id="{name.replace(" ", "_")}"><LineStyle><color>{colour}</color><width>3</width></LineStyle><PolyStyle><color>55{colour[2:]}</color></PolyStyle></Style>')
    two = lambda pts: " ".join(f"{p[0]:.7f},{p[1]:.7f}" for p in pts)      # noqa: E731
    for f in feats:
        g, pr = f["geometry"], f["properties"]
        geo = {"Point": lambda c: f"<Point><coordinates>{two([c])}</coordinates></Point>",
               "LineString": lambda c: f"<LineString><tessellate>1</tessellate><coordinates>{two(c)}</coordinates></LineString>",
               "Polygon": lambda c: f"<Polygon><tessellate>1</tessellate><outerBoundaryIs><LinearRing><coordinates>{two(c[0])}</coordinates></LinearRing></outerBoundaryIs></Polygon>"}
        info = "".join(f'<Data name="{escape(str(a))}"><value>{escape(str(b))}</value></Data>' for a, b in pr.items() if b not in (None, ""))
        k.append(f"<Placemark><name>{escape(str(pr.get('name') or pr.get('part') or ''))}</name><styleUrl>#{str(pr.get('part', 'Road')).replace(' ', '_')}</styleUrl>"
                 f"<ExtendedData>{info}</ExtendedData>{geo[g['type']](g['coordinates'])}</Placemark>")
    k.append("</Document></kml>")
    (out / f"{stem}.kml").write_text("\n".join(k), encoding="utf-8")
    return [f"{stem}.geojson", f"{stem}.kml"]


def axes(title: str, xlabel: str, ylabel: str, size=(9.0, 4.2)):
    """A plain figure for a tool's picture."""
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    fig, ax = plt.subplots(figsize=size, dpi=130, constrained_layout=True)
    ax.set_title(title, loc="left", fontsize=10, fontweight="bold")
    ax.set_xlabel(xlabel, fontsize=8.5)
    ax.set_ylabel(ylabel, fontsize=8.5)
    ax.tick_params(labelsize=8)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    return fig, ax


def save(fig, path: Path) -> str:
    import matplotlib.pyplot as plt  # noqa: PLC0415
    fig.savefig(path)
    plt.close(fig)
    return path.name


def contours(ax, grid, x0, x1, y0, y1) -> None:
    """Height lines of the window, in km."""
    c, r = (grid.x >= x0) & (grid.x <= x1), (grid.y >= y0) & (grid.y <= y1)
    z = grid.elev[np.ix_(r, c)]
    if z.size and np.ptp(z) > 2:
        span = float(np.ptp(z))
        step = 5 if span < 60 else 10 if span < 150 else 25 if span < 400 else 50 if span < 1000 else 100
        ax.contour(grid.x[c] / 1000, grid.y[r] / 1000, z, levels=np.arange(np.floor(z.min() / step) * step, z.max() + step, step), colors="#9a8f7a", linewidths=0.5, alpha=0.7)
    ax.set_aspect("equal")


def invented_ground(x, y):
    """A steep ridge 160 m high running north to south, with a stream valley across its western foot: invented."""
    ridge = 160.0 * np.exp(-((x - 900.0) / 380.0) ** 2) * (0.75 + 0.25 * np.cos(y / 900.0))
    valley = -14.0 * np.exp(-((x + 1200.0) / 160.0) ** 2)
    return 1200.0 + ridge + valley - 0.004 * y + 6.0 * np.sin(x / 340.0) * np.cos(y / 410.0)


def invented_site(folder: Path) -> dict:
    """Five turbines on the ridge, the way in to the west, and the terrain, as the files a tool takes."""
    folder.mkdir(parents=True, exist_ok=True)
    g = terrain.from_function(invented_ground, -5.0, 35.0, half_km=3.6, res=30.0, source="invented hills")
    (folder / "invented site" / "terrain").mkdir(parents=True, exist_ok=True)
    g.save(folder / "invented site" / "terrain" / "grid.npz")
    t = folder / "turbines.csv"
    rows = []
    for i, (x, y) in enumerate(((820, -1300), (930, -650), (900, 0), (960, 650), (850, 1300))):
        la, lo = g.to_latlon(x, y)
        rows.append(f"T{i + 1:02d},{float(la):.7f},{float(lo):.7f}\n")
    t.write_text("name,latitude,longitude\n" + "".join(rows), encoding="utf-8")
    la, lo = g.to_latlon(-2200.0, -300.0)
    return {"turbines": str(t), "terrain": "project", "project": str(folder / "invented site"), "entrance_lat": round(float(la), 6), "entrance_lon": round(float(lo), 6)}


def three(v: float) -> str:
    """A figure to three digits, as a range that comes from chance deserves: 25,297 is 25,300."""
    if not v:
        return "0"
    d = 2 - int(np.floor(np.log10(abs(float(v)))))
    r = round(float(v), d)
    return f"{r:,.0f}" if d <= 0 or r == int(r) else f"{r:,.{min(d, 2)}f}"


def span(low: float, high: float, unit: str = "") -> str:
    """A range in words, "25,300 to 36,300 m³"; one figure where both ends round to the same."""
    a, b = three(low), three(high)
    return (a if a == b else f"{a} to {b}") + (f" {unit}" if unit else "")
