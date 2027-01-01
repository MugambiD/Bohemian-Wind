"""What the program's map shows, wherever it stands: the ground, and on it what a project or a run of a tool holds.

One list of layers serves every map: the site map, the page of a module, a calculation's page and a tool's result. Each
layer has a key, a name, a group and its shapes; the page draws them all in one way, with one legend (static/map.js).
MODULE_LAYERS says which of them each module starts with (TOOL_LAYERS where a tool is about one of them); the user switches any of them on or off.

The map works with no connection. The ground is the relief and the contour lines of the terrain the project already
holds, or, for a tool on its own files, of terrain tiles that are already on this computer. Nothing is downloaded here.
Pictures and lines that take a moment are made once and kept in the program's cache on this computer, never in the project:
a project that is only looked at stays as it was. The cache can be deleted at any time.

[COMPLIANCE] The map shows screening results and what people have entered. A layer that is empty or missing is never
evidence that nothing is there.
"""
from __future__ import annotations

import contextlib
import csv
import hashlib
import json
import math
import os
import re
import shutil
import threading
from pathlib import Path

import numpy as np

from . import mapmade, paths

MOST_POINTS = 30000                # homes drawn on a map: more are counted, not drawn
_LOCK = threading.RLock()          # one picture at a time: two windows may ask for the same one

# the letter a point of the site baseline carries on the map, so that two kinds of one colour can be told apart
SIGNS = {"settlement": "V", "school": "S", "health": "+", "worship": "W", "lodge": "L", "workplace": "P", "building": "B", "ruin": "R", "farm_structure": "F", "water_point": "w", "tower": "T",
         "met_mast": "M", "survey_beacon": "x", "small_windmill": "m", "existing_turbine": "E", "substation": "U", "cemetery": "C", "sacred_site": "*", "heritage": "H", "water_body": "D",
         "biodiversity": "N", "viewpoint": "v", "quarry": "Q", "airfield": "A", "radar": "O", "public_facility": "I", "other": "?"}
GROUPS = ("Ground", "Wind", "Design", "Other layouts", "People", "Screening", "Land", "Site baseline", "Result")
OSM = "© OpenStreetMap contributors"
MICROSOFT = "Microsoft building footprints (CDLA Permissive 2.0)"

# the layers each module's map starts with; what a project does not hold is simply not in its list
MODULE_LAYERS = {
    "prospecting": ("relief", "contours", "boundary", "zones", "mast", "baseline"),
    "land": ("relief", "boundary", "zones", "no_turbine", "no_build", "land_left", "baseline", "homes", "mast"),
    "campaign": ("relief", "contours", "boundary", "turbines", "mast", "candidates"),
    "measurement": ("relief", "contours", "boundary", "mast", "candidates"),
    "flow": ("relief", "contours", "wind", "turbines", "mast", "boundary"),
    "turbines": ("relief", "wind", "boundary", "land_left", "turbines", "mast"),
    "environment": ("relief", "boundary", "turbines", "homes_noise", "homes", "noise_lines", "no_turbine", "baseline"),
    "baseline": ("relief", "boundary", "study_area", "no_turbine", "no_build", "study_left", "baseline", "stated", "stated_not_kept", "restrictions", "restrictions_not_kept", "restrictions_open", "turbines", "mast"),
    "infrastructure": ("relief", "contours", "boundary", "turbines", "roads", "cables", "substation", "line", "mast"),
    "grid": ("relief", "boundary", "turbines", "cables", "substation", "line", "baseline"),
    "economics": ("relief", "boundary", "turbines", "roads", "cables", "substation", "line", "mast"),
    "reviews": ("relief", "boundary", "turbines", "mast", "homes"),
    "reporting": ("relief", "boundary", "turbines", "mast"),
    "sitemap": ("relief", "wind", "boundary", "zones", "homes", "turbines", "mast"),
    "overview": ("relief", "wind", "boundary", "turbines", "mast"),
}
# a tool whose subject is one of the layers starts with that one in full view, and not with what lies over it
_AGREEMENTS = ("relief", "boundary", "parcels", "homes", "turbines", "mast")
TOOL_LAYERS = {"parcels": _AGREEMENTS, "signed_land": _AGREEMENTS, "owner_change": _AGREEMENTS}


# ---------- small helpers ----------

def _put(path: Path, write) -> Path:
    """A file made in one piece: a reader never finds half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.stem}.part{os.getpid()}{path.suffix}")
    write(part)
    paths.put_in_place(part, path)
    return path


def _seen(path) -> list:
    """What tells one state of a file from the next. Taken before the file is read: when a run replaces the file while a picture is
    made of it, that picture does not pass for one of the new file."""
    try:
        st = Path(path).stat()
        return [st.st_mtime_ns, st.st_size]
    except OSError:
        return [0, 0]


def _held(path: Path) -> dict:
    """The note kept beside a picture; {} when there is none that can be read."""
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _mark(*parts) -> str:
    return hashlib.sha256("|".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:12]


def bounds_of(grid) -> list:
    """[[south, west], [north, east]] of a grid, to the outer edge of its cells."""
    half = grid.res / 2.0
    s, w = grid.to_latlon(float(grid.x[0]) - half, float(grid.y[0]) - half)
    n, e = grid.to_latlon(float(grid.x[-1]) + half, float(grid.y[-1]) + half)
    return [[float(s), float(w)], [float(n), float(e)]]


def _ll(lat, lon) -> list:
    return np.round(np.column_stack([np.atleast_1d(lat), np.atleast_1d(lon)]), 6).tolist()


def _thin(xy: np.ndarray, tol: float) -> np.ndarray:
    """The points of a line that matter: none of those left out lies farther than tol from what is kept (Douglas and
    Peucker)."""
    if len(xy) < 3:
        return xy
    keep = np.zeros(len(xy), bool)
    keep[[0, -1]] = True
    todo = [(0, len(xy) - 1)]
    while todo:
        i, j = todo.pop()
        if j <= i + 1:
            continue
        a, b, p = xy[i], xy[j], xy[i + 1:j]
        d = b - a
        L2 = float(d @ d)
        t = np.clip((p - a) @ d / L2, 0, 1) if L2 > 0 else np.zeros(len(p))
        off = np.hypot(*(p - (a + t[:, None] * d)).T)
        k = int(np.argmax(off))
        if off[k] > tol:
            m = i + 1 + k
            keep[m] = True
            todo += [(i, m), (m, j)]
    return xy[keep]


# ---------- the ground ----------

def relief_picture(grid, path: Path) -> dict:
    """The ground as a quiet picture: light from the north-west, low land greenish, high land pale. Flat ground looks flat:
    heights are drawn at most five times as steep as they are."""
    from PIL import Image  # noqa: PLC0415
    from scipy import ndimage  # noqa: PLC0415
    z = np.asarray(grid.elev, dtype=float)
    k = int(np.clip(round(900 / max(z.shape)), 1, 4))
    if k > 1:                                                   # smoother than the cells: the page enlarges the picture
        z = ndimage.zoom(z, k, order=1)
        z = ndimage.gaussian_filter(z, 0.6 * k)
    lo, hi = float(np.nanmin(z)), float(np.nanmax(z))
    span = max(hi - lo, 1e-6)
    steep = float(np.clip(260.0 / span, 1.2, 5.0))
    gy, gx = np.gradient(z * steep, grid.res / k)
    az, alt = math.radians(315.0), math.radians(45.0)           # the usual light of a relief map
    nz = 1.0 / np.sqrt(gx * gx + gy * gy + 1.0)
    light = np.clip((-gx * math.sin(az) - gy * math.cos(az)) * nz * math.cos(alt) + nz * math.sin(alt), 0, 1) / math.sin(alt)
    h = (z - lo) / span if span > 3.0 else np.full(z.shape, 0.25)
    stops = np.array([0.0, 0.35, 0.7, 1.0])
    ramp = np.array([[216, 226, 211], [230, 231, 214], [238, 232, 219], [247, 245, 240]], dtype=float)
    rgb = np.stack([np.interp(h, stops, ramp[:, c]) for c in range(3)], axis=-1)
    rgb = np.clip(rgb * (0.52 + 0.48 * np.clip(light, 0, 1.25))[..., None], 0, 255).astype(np.uint8)
    _put(path, lambda f: Image.fromarray(np.flipud(rgb), "RGB").save(f))
    rim = max(1, min(z.shape) // 30)                            # its colour goes on beyond the picture, where the project holds no heights
    edge = np.ones(z.shape, bool)
    edge[rim:-rim, rim:-rim] = False
    return {"low_m": round(lo), "high_m": round(hi), "tone": "#" + "".join(f"{int(round(v)):02x}" for v in rgb[edge].mean(axis=0))}


STEPS_M = (1, 2, 5, 10, 20, 25, 50, 100, 200, 500)
LEAST_STEP_SRTM_M = 5.0            # heights from radar are good to several metres: closer lines would show its noise


def contour_lines(grid, path: Path) -> dict:
    """Lines of equal height, about a dozen from the lowest to the highest ground, kept as [height, [[lat, lon], ...]]."""
    from contourpy import contour_generator  # noqa: PLC0415  (comes with matplotlib)
    from scipy import ndimage  # noqa: PLC0415
    z = ndimage.gaussian_filter(np.asarray(grid.elev, dtype=float), 1.0)
    lo, hi = float(z.min()), float(z.max())
    least = LEAST_STEP_SRTM_M if "SRTM" in (grid.source or "") else 0.0
    step = next((s for s in STEPS_M if s >= least and (hi - lo) / s <= 16), STEPS_M[-1])
    gen, out = contour_generator(grid.x, grid.y, z), []
    for lv in np.arange(math.ceil(lo / step) * step, hi, step):
        for line in gen.lines(float(lv)):
            size = np.ptp(line, axis=0)
            if max(size) < 6 * grid.res:                         # a ring of a few cells is a bump, not a hill
                continue
            lat, lon = grid.to_latlon(*_thin(line, 0.2 * grid.res).T)
            out.append([round(float(lv), 1), np.round(np.column_stack([lat, lon]), 5).tolist()])
    d = {"step_m": step, "lines": out}
    _put(path, lambda f: f.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8"))
    return {"step_m": step, "n": len(out)}


def _ground(grid, folder: Path, source: Path | None, seen: list | None = None) -> tuple:
    """(relief overlay, contour layer) of a grid, made once and kept in folder, one of scratch(). seen: the state of the file source when
    the grid was read from it. When a run has replaced it since, nothing is made of the old one: the page asks again."""
    pic, lines, about = folder / "ground.png", folder / "contours.json", folder / "ground.json"
    seen = seen or (_seen(source) if source else [])
    mark = _mark("ground, with its tone", *seen)
    with _LOCK:
        if source and _seen(source) != seen:
            return ()
        info = _held(about)
        if info.get("mark") != mark or not pic.is_file() or not lines.is_file():
            info = {"mark": mark, **relief_picture(grid, pic), **contour_lines(grid, lines)}
            _put(about, lambda f: f.write_text(json.dumps(info), encoding="utf-8"))
    b, credit = bounds_of(grid), f"Terrain: {grid.source}" if grid.source else ""
    relief = {"key": "relief", "group": "Ground", "name": "Relief", "kind": "picture", **_at(pic, mark), "bounds": b, "tone": info["tone"], "credit": credit,
              "note": f"{info['low_m']:,} to {info['high_m']:,} m above sea level"}
    contours = {"key": "contours", "group": "Ground", "name": f"Contour lines, every {info['step_m']:g} m", "kind": "lines", **_at(lines, mark), "n": info["n"], "step": info["step_m"], "credit": credit}
    return relief, contours


# ---------- shapes ----------

def _geometry(f) -> dict:
    if f.kind == "point":
        return {"type": "Point", "coordinates": [f.coords[0][1], f.coords[0][0]]}
    if f.kind == "line":
        return {"type": "LineString", "coordinates": [[p[1], p[0]] for p in f.coords]}
    return {"type": "Polygon", "coordinates": [[[p[1], p[0]] for p in ring] for ring in f.coords]}


def shapes(feats, **props) -> list:
    """Features read from a file, as the page draws them: a name to show, and what sets them apart."""
    return [{"type": "Feature", "properties": {"name": f.name, **props}, "geometry": _geometry(f)} for f in feats]


def polygons(polys: list, name: str) -> list:
    return [{"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [[[round(p[1], 6), round(p[0], 6)] for p in r] for r in rings]}}
            for rings in polys]


def layer(key: str, group: str, name: str, kind: str, features: list | None = None, **more) -> dict:
    out = {"key": key, "group": group, "name": name, "kind": kind, **more}
    if features is not None:
        out.update(features=features, n=len(features))
    return out


def _credits(sources) -> str:
    """The credit of the open data among some sources, as a baseline or a buildings file names them."""
    said = {str(s or "").lower() for s in sources}
    return "; ".join([*([OSM] if any(s == "osm" or "openstreetmap" in s for s in said) else []), *([MICROSOFT] if any("microsoft" in s for s in said) else [])])


def _home_layers(rows: list, noise: dict | None, flicker: dict | None, limits: dict) -> list:
    """The homes as points [lat, lon, name], and, once they are screened, those listed with their noise and flicker."""
    unsaid = [str(r.get("source") or "") in ("osm", "microsoft") or r.get("use_known") is False for r in rows]      # nobody has said that it is a home
    word = "Mapped building" if 2 * sum(unsaid) > len(rows) else "Home"
    credit = _credits([*(r.get("source") for r in rows), *(r.get("given") for r in rows)])
    out, n = [], len(rows)
    mapped = bool(rows) and any(unsaid)
    if rows:
        out.append(layer("homes", "People", ("Mapped buildings" if all(unsaid) else "Homes and mapped buildings" if mapped else "Homes") + f" ({n:,})", "points",
                         points=[[round(r["lat"], 6), round(r["lon"], 6), r.get("name") or ""] for r in rows[:MOST_POINTS]], n=n, credit=credit,
                         note=("A building on a map is not a home until somebody says so." if mapped else "")
                         + (f" The first {MOST_POINTS:,} are drawn." if n > MOST_POINTS else "")))
    for key, what, res, value, unit, over in (("homes_noise", "Noise at homes", noise, "level_dba", "dB(A)", "over_limit"),
                                              ("homes_flicker", "Shadow flicker at homes", flicker, "hours_per_year", "hours a year", "over_limit")):
        got = [r for r in (res or {}).get("receptors") or [] if r.get("lat") is not None and r.get("lon") is not None]
        if got:
            near = "over_limit_with_uncertainty"
            out.append(layer(key, "Screening", what, "states", credit=credit, n=len(got), limit=limits.get(key), unit=unit, word=word,
                             points=[[round(r["lat"], 6), round(r["lon"], 6), str(r["name"]), round(float(r.get(value) or 0.0), 1),
                                      2 if r.get(over) else 1 if r.get(near) else 0, *([r.get("called") or r["what"]] if r.get("where") else [])] for r in got],
                             note=f"The {len(got)} most affected of {res['n_receptors']:,} are drawn." if (res.get("n_receptors") or 0) > len(got) else ""))
    return out


# ---------- a project ----------

def _last_run(project, *keys) -> tuple:
    """The newest run in the project among some tools, with its folder: (record, folder), or (None, None)."""
    from . import workflows  # noqa: PLC0415
    runs = [r for r in (workflows.latest_tool_run(project, k) for k in keys) if r]
    if not runs:
        return None, None
    rec = max(runs, key=lambda r: str(r.get("at") or ""))
    folder = Path(str(rec.get("folder") or ""))
    if not folder.is_dir():                                      # the project has been moved since
        folder = project.folder / "tools" / folder.name
    return rec, folder


def _geojson(path) -> list:
    try:
        return [f for f in (json.loads(Path(path).read_text(encoding="utf-8")).get("features") or []) if f.get("geometry")]
    except (OSError, ValueError, AttributeError):
        return []


def _flat(features: list) -> list:
    """Heights left out of the coordinates: the page draws a plan."""
    def two(c):
        return [round(c[0], 6), round(c[1], 6)] if c and isinstance(c[0], (int, float)) else [two(q) for q in c]
    return [{"type": "Feature", "properties": {k: v for k, v in (f.get("properties") or {}).items() if isinstance(v, (str, int, float, bool))},
             "geometry": {"type": f["geometry"]["type"], "coordinates": two(f["geometry"]["coordinates"])}} for f in features if f["geometry"].get("coordinates")]


def works_files(project) -> dict:
    """{"roads" | "collector" | "routes": (the map file, when it was made, the run's record)} of the newest runs of the tools that lay them out."""
    chain, folder = _last_run(project, "design_chain")
    made = {}
    if chain:
        for d in sorted(folder.glob("*")) if folder.is_dir() else []:
            for stem in ("roads", "collector"):
                if d.is_dir() and (d / f"{stem}.geojson").is_file():
                    made[stem] = (d / f"{stem}.geojson", chain.get("at"), chain)
    for tool, stem in (("access_roads", "roads"), ("collector_network", "collector"), ("lengths", "routes")):
        rec, folder = _last_run(project, tool)
        f = folder / f"{stem}.geojson" if rec else None
        if f is not None and f.is_file() and (stem not in made or str(rec.get("at") or "") > str(made[stem][1] or "")):
            made[stem] = (f, rec.get("at"), rec)
    return made


def cables_of(path) -> tuple:
    """(the stretches of the last cable layout that the tool compared, the substation as [lat, lon, name] or None) of a collector map."""
    feats = _flat(_geojson(path))
    points = [f for f in feats if f["geometry"]["type"] == "Point" and "ubstation" in str(f["properties"].get("name") or "")]
    lines = [f for f in feats if f["geometry"]["type"] == "LineString"]
    kinds = list(dict.fromkeys(str(f["properties"].get("layout") or "") for f in lines))
    c = points[0]["geometry"]["coordinates"] if points else None
    return [f for f in lines if str(f["properties"].get("layout") or "") == kinds[-1]] if kinds else [], [c[1], c[0], "Substation"] if c else None


def _works(project) -> list:
    """Roads, cables, the substation and the line to the grid, from the newest runs of the tools that lay them out."""
    out, made = [], works_files(project)
    if "roads" in made:
        feats = [f for f in _flat(_geojson(made["roads"][0])) if f["geometry"]["type"] == "LineString"]
        if feats:
            out.append(layer("roads", "Design", "Roads", "shapes", feats, note=f"Run of {made['roads'][1]}"))
    if "collector" in made:
        feats, station = cables_of(made["collector"][0])
        if feats:
            out.append(layer("cables", "Design", "Cables", "shapes", feats, note=f"Run of {made['collector'][1]}"))
        if station:
            out += _station(station, made["collector"])
    if "routes" in made:
        feats = _flat(_geojson(made["routes"][0]))
        for key, name, words in (("cables", "Cables between turbines", "between turbines"), ("roads", "Roads", "road|entrance"), ("line", "Line to the grid", "connection|grid|export")):
            part = [f for f in feats if re.search(words, " ".join(str(v) for v in f["properties"].values()), re.IGNORECASE)]
            if part and not any(x["key"] == key for x in out):
                out.append(layer(key, "Design", name, "shapes", part, note=f"Run of {made['routes'][1]}"))
    return out


def _station(at: list, made: tuple) -> list:
    """The substation, and the way from it to the grid where the run was given the place of the connection. Nobody has laid a route out: the line
    is drawn straight and says so. Where only its length is known, the note says it."""
    given = made[2].get("inputs") or {}
    lat, lon, km = given.get("connection_lat"), given.get("connection_lon"), given.get("line_km")
    feats = [{"type": "Feature", "properties": {"name": "Substation", "category": "Where the cables of the farm meet"}, "geometry": {"type": "Point", "coordinates": [at[1], at[0]]}}]
    if lat is not None and lon is not None:
        feats += [{"type": "Feature", "properties": {"name": "Line to the grid", "category": "Drawn straight: no route has been laid out"}, "geometry": {"type": "LineString", "coordinates": [[at[1], at[0]], [float(lon), float(lat)]]}},
                  {"type": "Feature", "properties": {"name": "Connection to the grid", "category": "The place given in the run"}, "geometry": {"type": "Point", "coordinates": [float(lon), float(lat)]}}]
        note = "The line is drawn straight: no route has been laid out."
    else:
        note = f"The line to the grid is {float(km):g} km long by the run; its way is not known." if km else "The way to the grid is not known."
    return [layer("substation", "Design", "Substation" + (" and line to the grid" if len(feats) > 1 else ""), "shapes", feats, note=f"{note} Run of {made[1]}")]


def _kept_layouts(project) -> list:
    """Every kept scenario but the one in use, as rings beside the turbines of now: a second layout to compare with."""
    from . import layouts  # noqa: PLC0415
    now, out = layouts.current(project), []
    for r in layouts.listing(project):
        if r["name"] == now:
            continue
        pts = [[q["lat"], q["lon"], str(q["id"]), r["name"]] for q in layouts.kept(project, r["name"])["positions"]]
        out.append(layer(f"kept:{r['name']}", "Other layouts", f"{r['name']} ({len(pts)})", "kept", n=len(pts), points=pts, hue=len(out)))
    return out


def _candidates(project) -> list:
    rec, folder = _last_run(project, "mast_position")
    f = folder / "candidates.csv" if rec else None
    if f is None or not f.is_file():
        return []
    pts = candidates_from(f)
    return [layer("candidates", "Design", "Candidate places for a mast", "marks", points=pts, n=len(pts), note=f"Run of {rec.get('at')}")] if pts else []


def candidates_from(path) -> list:
    """[[lat, lon, name], ...] of the table the mast-position tool writes."""
    try:
        rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))      # noqa: SIM115
    except (OSError, ValueError):
        return []
    out = []
    for r in rows:
        low = {str(k).strip().lower(): v for k, v in r.items() if k}
        try:
            out.append([float(low.get("latitude") or low["lat"]), float(low.get("longitude") or low["lon"]), str(low.get("candidate") or low.get("name") or "")])
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _parcels(project) -> list:
    """The land parcels the project's tools worked with last, by the state of their agreement."""
    from . import land  # noqa: PLC0415
    got, _ = land.in_project(project)
    return [_by_agreement(got)] if got else []


def _by_agreement(parcels: list) -> dict:
    feats = [{"type": "Feature", "properties": {"name": p.id, "state": p.status}, "geometry":
              {"type": "Polygon", "coordinates": [[[round(q[1], 6), round(q[0], 6)] for q in r] for r in part]}} for p in parcels for part in p.parts]
    return layer("parcels", "Land", f"Land parcels ({len(parcels)})", "states_area", feats, note="Your record of the agreements, not a title search.")


def _baseline_layers(project, out_=None) -> list:
    """The features of the site baseline, a layer a category, and the areas drawn from their distances. out_: the project as it may be
    passed on (confidential.Outward), for a map that leaves the program as a picture."""
    from .environment import baseline  # noqa: PLC0415
    try:
        b = project.baseline() if out_ is None else out_.b
    except Exception:  # noqa: BLE001  (a file that cannot be read is said on the land page; the map shows the rest)
        return []
    if b is None:
        return []
    out = [layer("study_area", "Land", "Study area", "outline", polygons(baseline._study_hull(b) if b.study_made else b.study_area, "Study area"))]      # noqa: SLF001
    for c in baseline.CATEGORIES:
        its = [i for i in b.items if i.category == c.key]
        if its:
            feats = [{"type": "Feature", "properties": {"name": i.name, "id": i.id, "category": c.label, "status": i.status}, "geometry": _geometry(i)} for i in its[:MOST_POINTS]]
            out.append(layer(f"baseline:{c.key}", "Site baseline", f"{c.label} ({len(its):,})", "baseline", feats, family=c.group, code=SIGNS.get(c.key, ""),
                             credit=_credits(i.given or i.source for i in its)))
    return out + _baseline_areas(project, b, out_) + _withheld(out_)


def _withheld(o) -> list:
    """What stands on the map in the place of the confidential entries."""
    if o is None or not o.veil.entries:
        return []
    from . import confidential  # noqa: PLC0415
    polys = [q for a in o.places["areas"] for q in a["polygons"]]
    return [layer(k, "Land", name, "area", polygons(p, name)) for k, name, p in (("withheld", confidential.WITHHELD, polys), ("withheld_cells", confidential.CELLS, o.places["cells"])) if p]


def _study_layers(project, out_=None) -> list:
    """What the baseline assessment adds to the map: the land left after the baseline, and the distances somebody has stated, those
    the present layout does not keep on a layer of their own."""
    if not project.s["layout"].get("baseline_file"):
        return _stated(project, project.stated_distances(), {}) if (project.s.get("study") or {}).get("stated") and out_ is None else []
    from PIL import Image  # noqa: PLC0415

    from . import baselines  # noqa: PLC0415
    from .environment.baseline import unknown_text  # noqa: PLC0415
    a, land, b = baselines.assessment(project) if out_ is None else (out_.a, out_.land, out_.b)
    tag = "" if out_ is None else "_out"
    pic, mark_ = kept(project) / f"study_left{tag}.png", kept(project) / f"study_left{tag}.json"
    left, grid = land.left, land.grid
    now = _mark(left.shape, hashlib.sha1(np.packbits(left).tobytes()).hexdigest(), grid.res, grid.lat0, grid.lon0, float(grid.x[0]), float(grid.y[0]))
    with _LOCK:
        try:
            was = json.loads(mark_.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            was = None
        if was != now or not pic.is_file():
            rgba = np.zeros(left.shape + (4,), np.uint8)
            rgba[left] = (0, 122, 116, 105)
            _put(pic, lambda p: Image.fromarray(np.flipud(rgba), "RGBA").save(p))
            _put(mark_, lambda p: p.write_text(json.dumps(now), encoding="utf-8"))
    out = [layer("study_left", "Land", f"Land left by the baseline ({a['left_km2']:.1f} km², before slope and wind" + (f"; {unknown_text(a['not_known']['n'])}" if a["not_known"]["n"] else "") + ")", "picture", **_at(pic, now), bounds=bounds_of(grid), swatch="land_left",
                 note="After the distances of the baseline and the stated ones. Slope, wind and the search radius come on top in Micrositing and energy.")]
    from .environment import restrictions as restr  # noqa: PLC0415
    out += _register_layers(project, a, land, project.restrictions(b) if out_ is None else out_.rows)
    return out + _stated(project, project.stated_distances(b) if out_ is None else [restr.to_stated(r) for r in out_.rows if restr.is_plain(r)], {s["id"]: next((x for x in s["layouts"] if x["now"]), None) for s in a["stated"]})


def _register_layers(project, a: dict, land, rows: list) -> list:
    """The other entries of the restrictions register: the ground each one rules out as the program works it out, those the present
    layout does not keep on a layer of their own, and the places of entries whose value is not known or that are only recorded."""
    from . import baselines  # noqa: PLC0415
    by: dict = {"kept": [], "not kept": [], "open": []}
    at = lambda p: [round(p[1], 6), round(p[0], 6)]      # noqa: E731
    for e in baselines.register_shapes(project, a, land, rows):
        props = {"name": e["name"], "id": e["id"], "category": e["text"]}
        by[e["state"]].append([{"type": "Feature", "properties": dict(props), "geometry": {"type": "Point", "coordinates": at(c[0])} if k == "point" else {"type": "LineString", "coordinates": [at(p) for p in c]} if k == "line"
                                else {"type": "Polygon", "coordinates": [[at(p) for p in ring] for ring in c]}} for k, c in e["shapes"]])
    return [layer(k, "Land", f"{n} ({len(by[s])})", "shapes", [q for g in by[s] for q in g]) for k, n, s in
            (("restrictions", "Other restrictions", "kept"), ("restrictions_not_kept", "Other restrictions not kept", "not kept"), ("restrictions_open", "Restrictions without land: not known, or recorded only", "open")) if by[s]]


def _stated(project, stated: list, kept: dict) -> list:
    """Each stated distance as the line it draws round its place."""
    from .environment import baseline, baseline_study, desk_baseline  # noqa: PLC0415
    good, bad = [], []
    for s in stated:
        m = float(s["distance_m"])
        flat = [q for r in (s["coords"] if s["kind"] == "polygon" else [s["coords"]]) for q in r]
        b = baseline.Baseline(path=Path("s"), origin=(float(np.mean([q[0] for q in flat])), float(np.mean([q[1] for q in flat]))))
        if s["kind"] == "point":
            polys = [desk_baseline._round(b, *s["coords"][0], m, 96)]          # noqa: SLF001
        else:
            b.items = [baseline.Item("stated", "", s["kind"], s["coords"], "other", s["id"], buffer_file=m)]
            polys = baseline.area_polygons(b, None, 0.0, 0.0, res=max(10.0, m / 100.0))
        row = kept.get(s["id"])
        words = f"{m / 1000:g} km" if m >= 1000 else f"{m:g} m"
        name = f"{words} from {s['place']}"
        for q in polygons(polys, name):
            q["properties"].update(category=f"Stated by {s['who'] or baseline_study.ROLES[s['role']]}" + (f". Not kept: {', '.join(str(t['id']) for t in row['too_near'][:6])}" if row and row["kept"] is False else ""))
            (bad if row and row["kept"] is False else good).append(q)
    return [layer(k, "Land", f"{n} ({len(v)})", "shapes", v) for k, n, v in (("stated", "Stated distances", good), ("stated_not_kept", "Stated distances not kept", bad)) if v]


def _baseline_areas(project, b, out_=None) -> list:
    """The no-build area and the no-turbine area of the baseline, traced once for these distances and this turbine."""
    from .environment import baseline  # noqa: PLC0415
    L = project.s["layout"]
    t = project.turbine()
    tip, rotor, over = t.hub_m + t.rotor_m / 2.0, t.rotor_m, project.distances()
    f = kept(project) / ("baseline_areas.json" if out_ is None else "baseline_areas_out.json")
    mark = _mark([] if out_ is None else sorted(out_.veil.of_feature), L.get("baseline_file"), Path(b.path).stat().st_mtime_ns if Path(b.path).is_file() else "", json.dumps(over.all(), sort_keys=True), tip, rotor)
    with _LOCK:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if d.get("mark") != mark:
            d = {"mark": mark, "no_build": polygons(baseline.area_polygons(b, over, tip, rotor, nobuild_only=True, res=10.0), "Nothing may be built here"),
                 "no_turbine": polygons(baseline.area_polygons(b, over, tip, rotor, res=10.0), "No turbine here")}
            _put(f, lambda p: p.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8"))
    return [layer(k, "Land", name, "area", d[k], note="Distances are provisional screening values you can change.") for k, name in
            (("no_turbine", "No-turbine area"), ("no_build", "No-build area")) if d.get(k)]


def _land_picture(mask, folder: Path, name: str, mark: str) -> Path:
    """The land left as a picture, made again only for another mark."""
    from PIL import Image  # noqa: PLC0415
    pic, about = folder / f"{name}.png", folder / f"{name}_picture.json"
    if _held(about).get("mark") != mark or not pic.is_file():
        rgba = np.zeros(mask.shape + (4,), np.uint8)
        rgba[mask] = (0, 122, 116, 105)
        _put(pic, lambda p: Image.fromarray(np.flipud(rgba), "RGBA").resize((mask.shape[1] * 3, mask.shape[0] * 3), Image.NEAREST).save(p))
        _put(about, lambda p: p.write_text(json.dumps({"mark": mark}), encoding="utf-8"))
    return pic


def _land_now(project, out_=None) -> list:
    """The land left by the rules as they stand, while no layout stands for them (landnow)."""
    from . import landnow  # noqa: PLC0415
    from .environment.baseline import unknown_text  # noqa: PLC0415
    d = landnow.now(project)
    if d is None or landnow.empty(d):
        return []
    with np.load(d["file"]) as z:
        mask = z["mask"] if out_ is None else z["seen"]
    tag = "" if out_ is None else "_out"
    with _LOCK:
        pic = _land_picture(mask, kept(project), f"land_now{tag}", d["mark"] + tag)
    unknown = f"; {unknown_text(d['report']['not_known'])}" if d["report"].get("not_known") else ""
    return [layer("land_left", "Land", f"Land left for turbines ({d['report']['buildable_km2']:.1f} km², {landnow.words(d)}{unknown})", "picture", **_at(pic, d["mark"] + tag), bounds=d["bounds"],
                  swatch="land_left", note="No turbine is placed on it yet." if not project.result("layout") else "The layout is out of date: this is the land that its next run will use.")]


def _land_left(project, grid, out_=None) -> list:
    """The land the layout's rules left for turbines, as a picture over the wind map's area; before a layout, and beside one that is out
    of date, the land left by the rules as they stand."""
    from .environment.baseline import unknown_text  # noqa: PLC0415
    f, lay = project.folder / "layout" / "buildable.npz", project.result("layout")
    if not lay or not f.is_file() or grid is None or project.stale_reason("layout"):
        return _land_now(project, out_)
    seen = _seen(f)
    with np.load(f) as z:
        mask = z["seen"] if out_ is not None and "seen" in z.files else z["mask"]
    half = float(project.s["map"]["half_km"]) * 1000.0
    g = grid.crop(half)
    if g.shape != mask.shape:                                    # the wind map has another size by now
        return []
    tag = "" if out_ is None else "_out"
    mark = _mark("land", *seen)
    with _LOCK:
        if _seen(f) != seen:                                     # a run has placed the turbines anew since: the page asks again
            return []
        pic = _land_picture(mask, kept(project), f"land_left{tag}", mark)
    km2 = (lay.get("constraints") or {}).get("buildable_km2")
    return [layer("land_left", "Land", "Land left for turbines" + (f" ({km2:.1f} km², after slope and wind" + (f"; {unknown_text(lay['constraints']['not_known'])}" if lay["constraints"].get("not_known") else "") + ")" if km2 is not None else ""), "picture", **_at(pic, mark), bounds=bounds_of(g),
                  swatch="land_left", note="What the siting rules of the last layout left.")]


def wind_picture(field, path: Path) -> dict:
    """The wind field in the classes and colours of every wind map of the program, see-through so that the relief shows."""
    from PIL import Image  # noqa: PLC0415
    from scipy import ndimage  # noqa: PLC0415
    from . import windcolours as wc  # noqa: PLC0415
    v = np.asarray(field.mean_ws, dtype=float)
    on = np.isfinite(v)
    k = int(np.clip(round(700 / max(v.shape)), 1, 5))
    fine = ndimage.zoom(np.where(on, v, float(np.nanmin(v))), k, order=1) if k > 1 else np.where(on, v, 0.0)
    seen = ndimage.zoom(on.astype(float), k, order=0) > 0.5 if k > 1 else on
    table = np.array([[int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in wc.WIND_COLOURS], dtype=np.uint8)
    cls = wc.wind_class(fine)
    rgba = np.dstack([table[cls], np.where(seen, 178, 0).astype(np.uint8)])
    _put(path, lambda f: Image.fromarray(np.flipud(rgba), "RGBA").save(f))
    labels, there = wc.wind_class_labels(), np.unique(wc.wind_class(v[on]))
    return {"low": round(float(v[on].min()), 2), "high": round(float(v[on].max()), 2), "classes": [[labels[i], wc.WIND_COLOURS[i]] for i in there]}


def _wind(project, grid) -> list:
    """The wind map as a picture."""
    res = project.result("map")
    if not res or project.stale_reason("map"):
        return []
    from .flow.fields import WindField  # noqa: PLC0415
    h = float(res.get("height_m") or project.s["map"]["height_m"])
    store = project.folder / "maps" / f"windfield_{h:g}m.npz"
    if not store.is_file():
        return []
    seen = _seen(store)
    wf = WindField.load(store)
    pic, about, mark = kept(project) / f"wind_{h:g}m.png", kept(project) / f"wind_{h:g}m.json", _mark("wind", *seen)
    with _LOCK:
        if _seen(store) != seen:                                 # a run has mapped the wind anew since: the page asks again
            return []
        d = _held(about)
        if d.get("mark") != mark or not pic.is_file():
            d = {"mark": mark, **wind_picture(wf, pic)}
            _put(about, lambda f: f.write_text(json.dumps(d), encoding="utf-8"))
    return [layer("wind", "Wind", f"Mean wind speed at {h:g} m", "picture", **_at(pic, mark), bounds=bounds_of(wf.grid), classes=d["classes"], low=d["low"], high=d["high"], unit="m/s")]


def _noise_lines(project, grid) -> list:
    """Lines of equal noise round the farm, by the method and the settings of the last screening."""
    env, lay = project.result("environment"), project.result("layout")
    if not env or not lay or project.stale_reason("environment"):
        return []
    from .environment import contours, noise  # noqa: PLC0415
    E = project.s["environment"]
    try:
        lw, limit = float(E["sound_power_dba"]), float(env["noise"]["limit_dba"])
    except (KeyError, TypeError, ValueError):
        return []
    f = kept(project) / "noise_lines.json"
    mark = _mark(env.get("at"), lay.get("at"), lw, limit, bool(E.get("terrain_corrections")))
    with _LOCK:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        if d.get("mark") != mark:
            v = noise.on_grid(grid, lay["positions"], float(env["hub_m"]), lw, terrain_corrections_on=bool(E.get("terrain_corrections")), rotor_m=float(env["rotor_m"]))
            got = contours.isolines(grid, v, sorted({35.0, 40.0, 45.0, 50.0, limit}), "level", "{:g} dB(A)")
            d = {"mark": mark, "features": got["features"]}
            _put(f, lambda p: p.write_text(json.dumps(d, separators=(",", ":")), encoding="utf-8"))
    return [layer("noise_lines", "Screening", "Lines of equal noise", "levels", d["features"], limit=limit, unit="dB(A)",
                  note="A-weighted level outdoors, one figure for the sound power; screening only.")] if d["features"] else []


def _flicker_reach(project, grid) -> list:
    """How far shadow flicker is worked out round each turbine: ten rotor diameters."""
    from .environment import contours, flicker  # noqa: PLC0415
    lay = project.result("layout")
    if not lay or not project.result("environment"):
        return []
    rotor = float((lay.get("turbine") or {}).get("rotor_m") or 0.0)
    if rotor <= 0:
        return []
    X, Y = grid.mesh()
    near = np.full(X.shape, np.inf)
    for q in lay["positions"]:
        near = np.minimum(near, np.hypot(X - q["x"], Y - q["y"]))
    r = flicker.MAX_DISTANCE_ROTORS * rotor
    return [layer("flicker_reach", "Screening", f"Shadow flicker looked for up to here ({flicker.MAX_DISTANCE_ROTORS:g} rotor diameters)", "outline",
                  contours.isolines(grid, near, [r], "metres", "{:g} m")["features"])]


def raster_picture(path, out: Path, hues=((217, 236, 233), (0, 84, 80))) -> dict | None:
    """A grid file (GeoTIFF or .asc in latitude and longitude) as a picture over its own area: light for little, dark for
    much, nothing where the value is nought or missing. {"bounds", "low", "high"}, or None when it holds nothing."""
    from PIL import Image  # noqa: PLC0415

    from . import gridfile  # noqa: PLC0415
    g, v = gridfile.read(path)
    on = np.isfinite(v) & (v > 0)
    if not on.any():
        return None
    lo, hi = float(v[on].min()), float(v[on].max())
    t = np.clip((np.nan_to_num(v) - lo) / max(hi - lo, 1e-9), 0, 1)
    rgba = np.zeros(v.shape + (4,), np.uint8)
    for c in range(3):
        rgba[..., c] = np.round(hues[0][c] + t * (hues[1][c] - hues[0][c]))
    rgba[..., 3] = np.where(on, 165, 0)
    lat, lon = gridfile.cell_centres(g)
    lat, lon = np.atleast_1d(np.asarray(lat, float)), np.atleast_1d(np.asarray(lon, float))
    dy, dx = abs(lat[1] - lat[0]) / 2, abs(lon[1] - lon[0]) / 2
    if lat[0] < lat[-1]:                                         # rows from the south: a picture begins at the north
        rgba = np.flipud(rgba)
    _put(out, lambda p: Image.fromarray(rgba, "RGBA").save(p))
    return {"bounds": [[float(lat.min() - dy), float(lon.min() - dx)], [float(lat.max() + dy), float(lon.max() + dx)]], "low": lo, "high": hi}


def _visibility(project) -> list:
    rec, folder = _last_run(project, "visibility")
    if not rec:
        return []
    f = next((folder / f"tips_in_view{e}" for e in (".tif", ".asc") if (folder / f"tips_in_view{e}").is_file()), None)
    if f is None:
        return []
    pic, about, mark = kept(project) / "visibility.png", kept(project) / "visibility.json", _mark("visibility", f, *_seen(f))
    with _LOCK:
        try:
            d = _held(about)
            if d.get("mark") != mark or (d.get("bounds") and not pic.is_file()):
                d = {"mark": mark, **(raster_picture(f, pic) or {})}
                _put(about, lambda p: p.write_text(json.dumps(d), encoding="utf-8"))
        except Exception:  # noqa: BLE001  (a raster nobody can read leaves the layer out)
            return []
    return [layer("visibility", "Screening", "Blade tips in view", "picture", **_at(pic, mark), bounds=d["bounds"], swatch="visibility", low=round(d["low"]), high=round(d["high"]),
                  unit="tips", note=f"Run of {rec.get('at')}")] if d.get("bounds") else []


def project_layers(project, grid, notes: list, seen: list | None = None, outward=None) -> list:
    """Every layer the project can show, in the order of the list on the map. What cannot be drawn is named in notes. outward: the
    project as it may be passed on (confidential.Outward), for a picture that is saved."""
    out = []

    def add(what: str, make) -> None:
        try:
            out.extend(make() or [])
        except Exception as e:  # noqa: BLE001  (one layer that fails never takes the map away)
            notes.append(f"{what} could not be drawn on the map: {e}")
    lay, env = project.result("layout"), project.result("environment")
    if grid is not None:
        add("The relief", lambda: _ground(grid, kept(project), project.folder / "terrain" / "grid.npz", seen))
        add("The wind map", lambda: _wind(project, grid))
    if lay:
        out.append({"key": "turbines", "group": "Design", "name": f"Turbines ({len(lay['positions'])})", "kind": "turbines", "n": len(lay["positions"])})
    add("The candidate masts", lambda: _candidates(project))
    add("Roads and cables", lambda: _works(project))
    add("The other layouts", lambda: _kept_layouts(project))
    add("The slope, the land cover and the wakes", lambda: mapmade.layers(project, grid))

    def land() -> list:
        got = []
        if project.baseline() is not None:
            b = project.baseline()
            got.append(layer("boundary", "Land", "Project area", "outline", polygons(b.project_area, "Project area")))
        else:
            for kind, key, name in (("boundary", "boundary", "Site boundary"), ("exclusions", "zones", "Exclusion zones, roads and lines")):
                feats = project.features(kind)
                if feats:
                    got.append(layer(key, "Land", name, "outline" if key == "boundary" else "area", shapes(feats)))
        return got
    add("The site's outlines", land)
    add("The land parcels", lambda: _parcels(project))
    add("The land left", lambda: _land_left(project, grid, outward))
    add("The site baseline", lambda: _baseline_layers(project, outward))
    add("The baseline assessment", lambda: _study_layers(project, outward))

    def homes() -> list:
        from . import landnow  # noqa: PLC0415
        far: list = []
        plan = grid if grid is not None else landnow.plain(project)      # fetched buildings and homes are shown before there is a map of the terrain
        if plan is None:
            rows = [{"lat": f.coords[0][0], "lon": f.coords[0][1], "name": f.name, "source": "own"} for f in project.features("receptors") if f.kind == "point"]
        else:
            rows, _ = project.receptors(plan, far, (lay or {}).get("positions"))
        if outward is not None:
            from . import confidential  # noqa: PLC0415
            rows, far = ([r for r in q if not confidential.is_dark(r)] for q in (rows, far))
        fresh = env if env and not project.stale_reason("environment") else None
        limits = {"homes_noise": (env or {}).get("noise", {}).get("limit_dba"), "homes_flicker": project.s["environment"].get("flicker_hours_limit")}
        return _home_layers(rows + far, (fresh or {}).get("noise"), (fresh or {}).get("flicker"), limits)
    add("The homes", homes)
    if grid is not None:
        add("The noise lines", lambda: _noise_lines(project, grid))
        add("The reach of shadow flicker", lambda: _flicker_reach(project, grid))
    add("Where the turbines are seen", lambda: _visibility(project))
    order = {g: i for i, g in enumerate(GROUPS)}
    return sorted(out, key=lambda x: order.get(x["group"], 99))


# ---------- a tool on its own files ----------

# inputs that hold places, by the name every tool gives them: the layer they make
PLACES = {"boundary": ("boundary", "Land", "Boundary", "outline"), "boundaries": ("boundary", "Land", "Boundaries", "outline"), "parcels": ("parcels", "Land", "Land parcels", "area"),
          "first": ("earlier", "Land", "The earlier studies", "area"), "second": ("later", "Land", "The later studies", "area"),
          "baseline": ("zones", "Land", "Site baseline", "area"), "clear_file": ("clear", "Land", "Kept clear of", "area"),
          "hard_ground": ("hard", "Ground", "Hard ground", "area"), "streams": ("streams", "Ground", "Streams", "shapes"),
          "roads": ("roads_given", "Design", "Roads given", "shapes"), "existing_roads": ("roads_given", "Design", "Existing roads", "shapes"),
          "homes": ("homes", "People", "Homes", "points"), "viewpoints": ("viewpoints", "People", "Viewpoints", "marks"),
          "turbines": ("turbines", "Design", "Turbines", "turbines"), "neighbours": ("neighbours", "Design", "Turbines of neighbouring farms", "marks"),
          "candidates": ("candidates", "Design", "Candidate places for a mast", "marks"), "masts": ("masts", "Design", "Masts", "marks")}
POSITION = (("lat", "lon"), ("latitude", "longitude"))


def holds_places(params) -> bool:
    """Whether a tool asks for anything that has a place. params: (name, kind) of each of its inputs."""
    files, numbers = {k for k, kind in params if kind == "file"}, {k for k, kind in params if kind == "number"}
    return bool(files & set(PLACES)) or any(a in numbers and b in numbers for a, b in POSITION)


def _read_places(path, prefix: str) -> list:
    """Points, lines and areas of a map file, or the rows of a table with latitude and longitude."""
    from .environment import constraints  # noqa: PLC0415
    from .toolbox import common  # noqa: PLC0415
    if str(path).lower().endswith((".zip", ".gpkg", ".kmz")):
        try:
            from .environment import baseline  # noqa: PLC0415
            b = baseline.read(path, check_name=False)
            if b.items or b.project_area:
                return [constraints.Feature("polygon", p, "Project area") for p in b.project_area] + [constraints.Feature(i.kind, i.coords, i.id) for i in b.items]
        except Exception:  # noqa: BLE001  (not a baseline: read as any other map file)
            pass
    try:
        return constraints.read_features(path)
    except constraints.ConstraintError:
        return [constraints.Feature("point", [(p["lat"], p["lon"])], p["name"]) for p in common.latlon_points(path, prefix, "places")]


def input_layers(values: dict, leave_out=()) -> tuple:
    """(layers, turbines) of the places in a tool's inputs, as far as their files can be read. A file that cannot be read is
    left out here: the tool itself says what is wrong with it when it runs."""
    out, turbines, used = [], [], set(leave_out)
    for k, (key, group, name, kind) in PLACES.items():
        v = values.get(k)
        if not v or key in used or not Path(str(v)).is_file():
            continue
        prefix = {"turbines": "T", "homes": "H", "candidates": "M", "viewpoints": "V", "neighbours": "N"}.get(k, "P")
        if k == "parcels":                               # with the state of each agreement, as the project's own map shows them
            from . import land  # noqa: PLC0415
            try:
                terms = values.get("terms")
                out.append(_by_agreement(land.read(v, terms if terms and Path(str(terms)).is_file() else None, land.read_words(values.get("status_words")))))
                used.add(key)
                continue
            except (land.LandError, OSError, ValueError):
                pass                                     # the outlines at least
        try:
            feats = _read_places(v, prefix)
        except Exception:  # noqa: BLE001
            continue
        pts = [[round(f.coords[0][0], 6), round(f.coords[0][1], 6), f.name or f"{prefix}{i + 1:02d}"] for i, f in enumerate(f for f in feats if f.kind == "point")]
        if kind == "turbines" and len(pts) > 300:
            kind = "marks"
        if kind == "turbines":
            if pts:
                turbines = [{"id": q[2], "lat": q[0], "lon": q[1]} for q in pts]
                out.append({"key": "turbines", "group": group, "name": f"Turbines ({len(pts)})", "kind": "turbines", "n": len(pts)})
        elif kind in ("marks", "points"):
            if pts:
                out.append(layer(key, group, f"{name} ({len(pts):,})", kind, points=pts[:MOST_POINTS], n=len(pts)))
        elif feats:
            out.append(layer(key, group, name, kind, shapes(feats)))
        used.add(key)
    if not out:
        for a, b in POSITION:
            try:
                lat, lon = float(values.get(a)), float(values.get(b))
            except (TypeError, ValueError):
                continue
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                out.append(layer("place", "Design", "The place", "marks", points=[[lat, lon, ""]], n=1))
                break
    return out, turbines


def _table_layers(name: str, path: Path) -> list:
    """The points of a table a tool wrote, where each row has a name and a place: homes with their noise or their shadow
    flicker, candidate masts with their figures."""
    try:
        with open(path, encoding="utf-8-sig", newline="") as fh:
            rows = list(csv.DictReader(fh))[:MOST_POINTS]
    except (OSError, ValueError, csv.Error):
        return []
    if not rows or not rows[0]:
        return []
    cols = {str(c).strip().lower(): c for c in rows[0] if c}
    lat, lon = cols.get("latitude") or cols.get("lat"), cols.get("longitude") or cols.get("lon")
    who = next((cols[c] for c in ("home", "name", "candidate", "viewpoint", "id") if c in cols), None)
    if not (lat and lon and who):
        return []

    def num(r, c):
        try:
            return float(r[cols[c]])
        except (KeyError, TypeError, ValueError):
            return None
    pts = [(r, num(r, lat.strip().lower()), num(r, lon.strip().lower())) for r in rows]
    pts = [(r, a, b) for r, a, b in pts if a is not None and b is not None]
    yes = lambda r, c: str(r.get(cols.get(c, ""), "")).strip().lower() in ("yes", "true", "1", "over")      # noqa: E731
    for col, key, what, unit, near in (("level_dba", "homes_noise", "Noise at homes", "dB(A)", "over_with_uncertainty"),
                                       ("hours_per_year_worst_case", "homes_flicker", "Shadow flicker at homes", "hours a year", "")):
        if col in cols:
            got = [[round(a, 6), round(b, 6), str(r[who]), round(num(r, col) or 0.0, 1), 2 if yes(r, "over_limit") else 1 if near and yes(r, near) else 0] for r, a, b in pts]
            return [layer(key, "Result", what, "states", points=got, n=len(got), unit=unit, word="Home", limit=None)]
    figures = [c for c in cols if c not in ("lat", "lon", "latitude", "longitude") and cols[c] != who][:6]
    key, title = ("candidates", "Candidate places for a mast") if name.startswith("candidates") else (name.rsplit(".", 1)[0], name.rsplit(".", 1)[0].replace("_", " ").capitalize())
    got = [[round(a, 6), round(b, 6), str(r[who]), "; ".join(f"{c.replace('_', ' ')} {r[cols[c]]}" for c in figures if str(r[cols[c]]).strip())] for r, a, b in pts]
    return [layer(key, "Result", f"{title} ({len(got):,})", "marks", points=got, n=len(got))] if got else []


PART_NAMES = {"tree": "Cables, shortest tree", "branches": "Cables in branches", "strings": "Cables in strings", "point": "Substation", "road": "Roads", "crossing": "Stream crossings",
              "protected": "Protected areas", "roads": "Roads", "homes": "Homes", "substations": "Substations", "power_lines": "Power lines"}


# areas a tool sets apart that every map draws the same way: the key their look goes by
AREAS = {"no-turbine area": "no_turbine", "no-build area": "no_build", "land left": "land_free", "land it frees": "land_freed"}


def result_layers(rec: dict, folder: Path) -> list:
    """What a tool's run wrote as map files: a layer a file, and one for each layout or part it sets apart."""
    out, files = [], [f for f in ((rec.get("result") or {}).get("files") or []) if isinstance(f, dict)]
    for i, f in enumerate(files):
        name = str(f.get("file") or "")
        p = folder / name
        if not name.endswith(".geojson") or not p.is_file():
            continue
        feats = _flat(_geojson(p))
        if not feats:
            continue
        what = str(f.get("what") or name).split(", for ")[0].split(": the positions")[0]
        levels = [q["properties"].get("level_dba", q["properties"].get("level")) for q in feats]
        if all(isinstance(x, (int, float)) for x in levels):
            out.append(layer(f"result{i}", "Result", "Lines of equal noise", "levels", feats, limit=(rec.get("inputs") or {}).get("limit_dba"), unit="dB(A)"))
            continue
        if any("status" in q["properties"] for q in feats) and all("Polygon" in q["geometry"]["type"] for q in feats):
            out.append(layer("parcels", "Result", f"Land parcels ({len(feats)})", "states_area", [{**q, "properties": {**q["properties"], "state": q["properties"].get("status")}} for q in feats]))
            continue
        part = lambda q: str(q["properties"].get("layout") or q["properties"].get("part") or q["properties"].get("layer") or "")      # noqa: E731
        parts = list(dict.fromkeys(part(q) for q in feats))
        layouts = [c for c in parts if any(q["properties"].get("layout") == c for q in feats)]
        for j, one in enumerate(parts if 1 < len(parts) <= 14 or parts == ["boundary"] else [None]):
            mine = feats if one is None else [q for q in feats if part(q) == one]
            if one == "boundary":
                if not any(x["key"] == "boundary" for x in out):
                    out.append(layer("boundary", "Land", "Boundary", "outline", mine))
                continue
            if one in AREAS:
                if any(x["key"] == AREAS[one] for x in out):
                    continue
                out.append(layer(AREAS[one], "Land", one[:1].upper() + one[1:], "area", mine))
                continue
            title = PART_NAMES.get(str(one).lower()) or (one or what).replace("_", " ")
            title = title[:1].upper() + title[1:]
            off = {"off": True} if one in layouts[:-1] else {}       # several layouts side by side: the last one shows, the others wait in the list
            if all(q["geometry"]["type"] == "Point" for q in mine):
                pts = [[q["geometry"]["coordinates"][1], q["geometry"]["coordinates"][0], str(q["properties"].get("name") or q["properties"].get("id") or "")] for q in mine]
                out.append(layer(f"result{i}_{j}", "Result", f"{title} ({len(pts):,})", "points" if one in ("homes", "buildings") else "marks", n=len(pts), points=pts))
            else:
                out.append(layer(f"result{i}_{j}", "Result", title, "result", mine, hue=i + j, **off))
    if not any(x["kind"] in ("marks", "points") for x in out):
        for f in files:
            name = str(f.get("file") or "")
            if name.endswith(".csv") and (folder / name).is_file() and (folder / name).stat().st_size < 4e6:
                got = [x for x in _table_layers(name, folder / name) if not any(y["key"] == x["key"] for y in out)]
                out += got
    f = next((folder / f"tips_in_view{e}" for e in (".tif", ".asc") if (folder / f"tips_in_view{e}").is_file()), None)
    if f is not None:
        home = scratch(folder, f.stat().st_mtime_ns)
        try:
            about = home / "tips_in_view.json"
            if not about.is_file():
                d = raster_picture(f, home / "tips_in_view.png")
                _put(about, lambda q: q.write_text(json.dumps(d), encoding="utf-8"))
            d = json.loads(about.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            d = None
        if d:
            out.append(layer("visibility", "Result", "Blade tips in view", "picture", **_at(home / "tips_in_view.png"), bounds=d["bounds"], swatch="visibility",
                             low=round(d["low"]), high=round(d["high"]), unit="tips"))
    return out


def scratch_home() -> Path:
    """The pictures and lines of the maps, kept on this computer beside the program's other downloads."""
    root = os.environ.get("BOHEMIAN_WIND_CACHE")
    return (Path(root) if root else Path.home() / ".bohemian-wind" / "cache") / "map layers"


def scratch(*what) -> Path:
    """The folder for the pictures of one place or one project, by what they are made from. Only the forty used last are kept."""
    home = scratch_home()
    d = home / _mark(*what)
    if d.is_dir():
        with contextlib.suppress(OSError):
            os.utime(d)                                          # in use: the last to be taken away
        return d
    d.mkdir(parents=True, exist_ok=True)
    old = sorted((x for x in home.iterdir() if x.is_dir()), key=lambda x: x.stat().st_mtime, reverse=True)[40:]
    for x in old:
        shutil.rmtree(x, ignore_errors=True)
    return d


def kept(project) -> Path:
    """The folder for the pictures of a project's own map: on this computer and not in the project, which stays as it was when somebody
    only looks at it. Each picture carries the mark of what it was made from, so one of an earlier state is never shown."""
    return scratch("project", os.path.normcase(str(project.folder.resolve())))


def _at(path: Path, mark: str = "") -> dict:
    """Where the page finds a picture of the cache, and in which state it is: another state is another address."""
    return {"file": f"{path.parent.name}/{path.name}", "where": "scratch", **({"v": mark} if mark else {})}


def around(place: dict, half_km) -> list:
    """The square a wind map covers round a place: the first look where there is nothing yet but the mast."""
    try:
        half = min(max(float(half_km), 2.0), 30.0)
    except (TypeError, ValueError):
        half = 4.0
    dy = half / 111.2
    dx = dy / max(math.cos(math.radians(place["lat"])), 0.05)
    return [[place["lat"] - dy, place["lon"] - dx], [place["lat"] + dy, place["lon"] + dx]]


def extent(layers: list, turbines: list = ()) -> list | None:
    """[[south, west], [north, east]] of everything the layers hold, pictures of the ground left out."""
    lat, lon = [t["lat"] for t in turbines], [t["lon"] for t in turbines]

    def walk(c):
        if c and isinstance(c[0], (int, float)):
            lon.append(c[0])
            lat.append(c[1])
        else:
            for q in c:
                walk(q)
    for x in layers:
        for p in x.get("points") or []:
            lat.append(p[0])
            lon.append(p[1])
        for f in x.get("features") or []:
            walk(f["geometry"]["coordinates"])
    return [[min(lat), min(lon)], [max(lat), max(lon)]] if lat else None


def ground_near(box: list, project=None) -> list:
    """The ground under a tool's places, from what is on this computer already: the open project's terrain when it covers
    them, else terrain tiles fetched for an earlier run. Empty when there is neither: the map then stands on plain ground."""
    from .terrain import Grid, from_srtm, needed_tiles  # noqa: PLC0415
    from .toolbox import common  # noqa: PLC0415
    (s, w), (n, e) = box
    if project is not None and (project.folder / "terrain" / "grid.npz").is_file():
        gfile = project.folder / "terrain" / "grid.npz"
        seen = _seen(gfile)
        grid = Grid.load(gfile)
        (a, b), (c, d) = bounds_of(grid)
        if s >= a and w >= b and n <= c and e <= d:
            return list(_ground(grid, kept(project), gfile, seen))
    lat0, lon0 = round((s + n) / 2, 3), round((w + e) / 2, 3)
    half = max((n - s) * 110.6 / 2, (e - w) * 111.3 * math.cos(math.radians(lat0)) / 2) * 1.3 + 1.5
    half = next((h for h in (3, 5, 8, 12, 18, 27, 40, 60) if h >= half), None)
    tiles = common.tiles_home()
    if half is None or not all((tiles / f"{t}.hgt").is_file() for t in needed_tiles(lat0, lon0, half)):
        return []
    home = scratch("ground", lat0, lon0, half)
    if not (home / "ground.json").is_file():
        grid = from_srtm(tiles, lat0, lon0, half, max(30.0, half * 2000.0 / 400))
        out = _ground(grid, home, None)
        _put(home / "layers.json", lambda p: p.write_text(json.dumps(out), encoding="utf-8"))
    return json.loads((home / "layers.json").read_text(encoding="utf-8"))


def tool_map(key: str, values: dict, rec: dict | None = None, project=None) -> dict:
    """The map of a tool: the places in its inputs before it runs, and what it found after. On a run of the open project it
    is the project's own map with the tool's result on it. No layers when nothing in it has a place."""
    from . import modules, toolbox  # noqa: PLC0415
    inputs = dict((rec or {}).get("inputs") or values or {})
    found = result_layers(rec, Path(str(rec.get("folder")))) if rec else []
    none = {"layers": [], "turbines": [], "notes": [], "bounds": None, "view": None, "on": []}
    if not found and not any(t["places"] for t in toolbox.listing() if t["key"] == key):
        return none
    here = None
    if project is not None and not (rec and toolbox.is_example(rec)):
        root = project.folder.resolve()

        def inside(v) -> bool:
            try:
                return bool(v) and Path(str(v)).resolve().is_relative_to(root)
            except (OSError, ValueError):
                return False
        mine = [k for k in PLACES if inside(inputs.get(k))]
        if inside(inputs.get("project")) or mine:
            here = project_map(project)
    if here is not None:
        have = {x["key"] for x in here["layers"]}
        leave = {PLACES[k][0] for k in mine if PLACES[k][0] in have or (PLACES[k][0] == "zones" and any(h.startswith("baseline:") for h in have))}
        given, turbines = input_layers({k: v for k, v in inputs.items() if k not in ("lat", "lon", "latitude", "longitude")}, leave)
        here["own"] = not turbines                       # the turbines on the map are the project's own
        if turbines:                                     # positions of the user's own in place of the project's
            here["turbines"], here["rotor_m"] = turbines, inputs.get("rotor_m") or here.get("rotor_m")
        new = [x for x in given if x["key"] != "turbines" or "turbines" not in have] + found
        for x in new:
            x["mine"] = True                             # of the tool, not of the project
        taken = {x["key"] for x in new}
        here["layers"] = [x for x in here["layers"] if x["key"] not in taken] + new
        module = modules.of(f"tool:{key}")
        here["on"] = [*TOOL_LAYERS.get(key, MODULE_LAYERS.get(module, MODULE_LAYERS["reporting"]))] + [x["key"] for x in new if not x.get("off")]
        here["view"] = extent(new, here["turbines"]) or here["view"]
        return here
    given, turbines = input_layers(inputs, {x["key"] for x in found})
    layers = given + found
    box = extent(layers, turbines)
    if box is None:
        return none
    invented, ground = bool(rec and toolbox.is_example(rec)), []
    if not invented:
        try:
            ground = ground_near(box, project)
        except Exception:  # noqa: BLE001  (no ground is plain ground, never a missing map)
            ground = []
    return {"layers": ground + layers, "turbines": turbines, "rotor_m": inputs.get("rotor_m"), "bounds": ground[0]["bounds"] if ground else None, "view": box, "point": None,
            "notes": [] if ground else [INVENTED if invented else NO_GROUND_TOOL], "on": [x["key"] for x in ground + layers if not x.get("off")]}


# ---------- the whole of a project's map ----------

NO_GROUND = "No terrain yet: the map stands on plain ground. Run the wind map, or noise and shadow flicker, to get the relief."
NO_GROUND_TOOL = "The terrain of this place is not on this computer yet: the map stands on plain ground."
INVENTED = "The places of an example are made up, so the map shows no real ground under them."


def mark(project) -> str:
    """What the map of a project and the table of its layouts depend on, in one word: it changes when the project does, when a tool has run in it, and when a
    layout is kept, renamed, deleted or marked as chosen."""
    from . import layouts  # noqa: PLC0415
    seen = []
    for f in (project.folder / "project.json", *(project.folder / n for n in ("tools", "constraints", "turbines")), project.folder / layouts.FOLDER / layouts.REGISTRY):
        try:
            seen.append(f.stat().st_mtime_ns)
        except OSError:
            seen.append(0)
    return _mark(*seen)


def project_map(project, outward: bool = False) -> dict:
    """Everything a map of the open project draws, from what the project already holds. Nothing is downloaded here. outward: without the
    confidential entries, and with what stands in their place: for a picture that is saved."""
    from . import confidential  # noqa: PLC0415
    from .project import ProjectError  # noqa: PLC0415
    form, veiled = None, False
    if project.s["layout"].get("baseline_file"):
        try:
            veiled = confidential.is_veiled(project)
            form = confidential.outward(project) if veiled and outward else None
        except ProjectError:
            if outward:                                          # a picture is not saved while it cannot be said what must stay out of it
                raise
    out = {"centre": None, "bounds": None, "view": None, "turbines": [], "point": None, "notes": [], "defaults": {k: list(v) for k, v in MODULE_LAYERS.items()}}
    site = project.site(need_position=False) if project.result("data") else project.s["site"]
    if site.get("lat") is not None and site.get("lon") is not None:
        measured = bool(project.result("data")) and project.measured()
        out["centre"] = [float(site["lat"]), float(site["lon"])]
        out["point"] = {"lat": float(site["lat"]), "lon": float(site["lon"]), "label": "Met mast" if measured else "Reference point (no mast)"}
    gfile, grid, seen = project.folder / "terrain" / "grid.npz", None, None
    if gfile.is_file():
        from .terrain import Grid  # noqa: PLC0415
        seen = _seen(gfile)
        grid = Grid.load(gfile)
        out["bounds"] = bounds_of(grid)
    else:
        out["notes"].append(NO_GROUND)
    lay = project.result("layout")
    if lay:
        out["turbines"] = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"], "p50_mwh": q.get("p50_mwh"), "wake_loss_pct": q.get("wake_loss_pct")} for q in lay["positions"]]
        out["layout_stale"] = bool(project.stale_reason("layout"))
        out["rotor_m"], out["hub_m"] = (lay.get("turbine") or {}).get("rotor_m"), (lay.get("turbine") or {}).get("hub_m")
    out["layers"] = project_layers(project, grid, out["notes"], seen, form)
    out["confidential"] = veiled
    out["said"] = form.veil.said if form is not None else ""
    if out["point"]:
        out["layers"].append({"key": "mast", "group": "Design", "name": out["point"]["label"], "kind": "mast"})
        order = {g: i for i, g in enumerate(GROUPS)}
        out["layers"].sort(key=lambda x: order.get(x["group"], 99))
    about = [x for x in out["layers"] if x["key"] in ("boundary", "candidates")]
    if out["point"] and not out["turbines"] and not about:
        out["view"] = around(out["point"], project.s["map"].get("half_km"))
    else:
        out["view"] = extent(about, out["turbines"] + ([out["point"]] if out["point"] else []))
    return out
