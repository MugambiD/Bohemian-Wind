"""From where the turbines can be seen: hubs and blade tips in view from every cell, with neighbouring farms and from single viewpoints."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import Param, Tool, ToolError, common, places, register
from .screening import TERRAIN, TURBINES, _HUB, _MAP, _ROTOR

BANDS_KM = (2, 5, 10, 15, 20, 25, 30, 35)


def _example(folder: Path) -> dict:
    """Six turbines, a neighbour's three and four viewpoints at an invented place; flat ground, so only the curve of the earth hides."""
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0 = -5.0, 35.0
    at = lambda east, north: f"{lat0 + north / 110_575.0:.6f},{lon0 + east / 110_900.0:.6f}"      # noqa: E731
    write = lambda name, text: (folder / name).write_text(text, encoding="utf-8")                  # noqa: E731
    write("turbines.csv", "name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{at(600 * (i % 3), 700 * (i // 3))}\n" for i in range(6)))
    write("neighbours.csv", "name,latitude,longitude,farm,hub_m,rotor_m\n" + "".join(f"N{i + 1:02d},{at(5000 + 500 * i, 3000)},East farm,90,110\n" for i in range(3)))
    write("viewpoints.csv", "name,latitude,longitude\n" + "".join(f"{n},{at(e, m)}\n" for n, e, m in (("Village", -1500, 500), ("Market", 3000, -4000), ("Main road", 0, 9000), ("Lake lodge", -9500, -2000))))
    return {**{k: str(folder / f"{k}.csv") for k in ("turbines", "neighbours", "viewpoints")}, "terrain": "flat", "radius_km": 10.0, "cell_m": 100.0}


def _cover(grid, path):
    """Metres of trees and buildings on the cells of the grid, from a raster in latitude and longitude; None without a file."""
    if not path:
        return None
    from .. import gridfile  # noqa: PLC0415
    try:
        g, v = gridfile.read(path)
    except gridfile.GridFileError as e:
        raise ToolError(str(e)) from e
    X, Y = grid.mesh()
    lat, lon = grid.to_latlon(X, Y)
    r, c = np.floor((lat - g["south"]) / g["dlat"]).astype(int), np.floor((lon - g["west"]) / g["dlon"]).astype(int)
    ok = (r >= 0) & (r < g["ny"]) & (c >= 0) & (c < g["nx"])
    out = np.zeros(grid.shape)
    out[ok] = np.nan_to_num(v[r[ok], c[ok]])
    if not ok.any():
        raise ToolError(f"{Path(path).name} does not reach the area: is it in latitude and longitude?")
    if out.max() > 150 or out.min() < -5:
        raise ToolError(f"{Path(path).name} goes from {out.min():.0f} to {out.max():.0f}: heights of trees and buildings above the ground are asked for, not heights above the sea.")
    return np.maximum(out, 0.0)


def _picture(grid, field, edges, colours, labels, turbs, points, path: Path, title: str, subtitle: str, radius_m: float, reach) -> None:
    from matplotlib.colors import BoundaryNorm, ListedColormap  # noqa: PLC0415
    from matplotlib.lines import Line2D  # noqa: PLC0415
    from matplotlib.patches import Circle, Patch  # noqa: PLC0415
    from .. import maps  # noqa: PLC0415
    fig, ax, t = maps._figure(grid, "light", title, subtitle)                                       # noqa: SLF001
    ax.set_position([0.085, 0.085, 0.80, 0.80])
    shade = maps.hillshade(grid)
    ax.imshow(np.clip(0.80 + 0.20 * np.repeat(shade[..., None], 3, axis=2), 0, 1), origin="lower", extent=maps._extent(grid), interpolation="bilinear", zorder=1)      # noqa: SLF001
    ax.imshow(np.ma.masked_where((field < edges[0]) | ~reach, field), origin="lower", extent=maps._extent(grid), interpolation="nearest", cmap=ListedColormap(colours), norm=BoundaryNorm(edges, len(colours)), alpha=0.72, zorder=2)      # noqa: SLF001
    own = [q for q in turbs if q["own"]]
    cx, cy = np.mean([q["x"] for q in own]) / 1000, np.mean([q["y"] for q in own]) / 1000
    for km in [b for b in (5, 10, 15, 20, 25, 30, 35) if b * 1000 <= radius_m + 1]:
        ax.add_patch(Circle((cx, cy), km, fill=False, ec=t["ink"], lw=0.5, ls=(0, (4, 4)), alpha=0.6, zorder=4))
        ax.annotate(f"{km} km", (cx, cy + km), xytext=(2, 2), textcoords="offset points", fontsize=7, color=t["ink2"], zorder=6)
    for group, colour in ((own, t["ink"]), ([q for q in turbs if not q["own"]], t["mast"])):
        if group:
            ax.plot([q["x"] / 1000 for q in group], [q["y"] / 1000 for q in group], ls="none", marker="o", ms=3.4, mfc=colour, mec=t["surface"], mew=0.5, zorder=7)
    for p in points:
        ax.plot([p["x"] / 1000], [p["y"] / 1000], marker="^", ms=6, mfc=t["home"], mec=t["surface"], mew=0.8, zorder=8)
        ax.annotate(p["name"], (p["x"] / 1000, p["y"] / 1000), xytext=(5, 3), textcoords="offset points", fontsize=7.5, color=t["ink"], zorder=9)
    handles = [Patch(facecolor=c, alpha=0.72, label=lab) for c, lab in zip(colours, labels)] + [Line2D([], [], ls="none", marker="o", ms=4, color=t["ink"], label="Turbine")]
    if any(not q["own"] for q in turbs):
        handles.append(Line2D([], [], ls="none", marker="o", ms=4, color=t["mast"], label="Neighbour's turbine"))
    if points:
        handles.append(Line2D([], [], ls="none", marker="^", ms=6, color=t["home"], label="Viewpoint"))
    maps._legend(ax, t, handles)                                                                    # noqa: SLF001
    ax.set_xlabel("km east of the middle of the farm", color=t["ink2"], fontsize=8.5)
    ax.set_ylabel("km north of the middle of the farm", color=t["ink2"], fontsize=8.5)
    rows, cols = np.nonzero(reach)
    half = max(np.ptp(grid.x[cols]), np.ptp(grid.y[rows])) / 2000.0 + 0.3
    mx, my = (grid.x[cols].min() + grid.x[cols].max()) / 2000.0, (grid.y[rows].min() + grid.y[rows].max()) / 2000.0
    ax.set_xlim(mx - half, mx + half)
    ax.set_ylim(my - half, my + half)
    ax.set_aspect("equal")
    maps._save(fig, path)                                                                           # noqa: SLF001


def bands_of(n: int, most: int = 6) -> list:
    """Whole numbers 1 to n in at most so many bands, the odd one out in the lowest: [(from, to), ...]."""
    k = min(n, most)
    size, more = divmod(n, k)
    out, a = [], 1
    for i in range(k):
        b = a + size - 1 + (1 if i < more else 0)
        out.append((a, b))
        a = b + 1
    return out


def run(a: dict, out: Path, log) -> dict:
    from .. import gridfile, maps  # noqa: PLC0415
    from ..environment import visibility as vs  # noqa: PLC0415
    radius, cell = float(a["radius_km"]) * 1000.0, float(a["cell_m"])
    if radius / cell > 450:
        raise ToolError(f"{a['radius_km']:g} km at {cell:g} m is too much for one map: use cells of {np.ceil(radius / 450 / 10) * 10:g} m or more, or a smaller distance.")
    turbs = places.turbines(a["turbines"], a.get("neighbours"), a["hub_m"], a["rotor_m"])
    if len(turbs) > 300:
        raise ToolError(f"{len(turbs)} turbines are more than this map is made for (300).")
    points = places.read(a["viewpoints"], "V", "viewpoints") if a.get("viewpoints") else []
    for p in points:
        p["eye_m"] = places.number(p, "eye_m", 0.5, 300)
    grid, turbs, points = places.on_the_ground(turbs, points, a["terrain"], log, margin_km=radius / 1000.0, most_km=120.0, res=cell)
    flat = a["terrain"] == "flat"
    cover = _cover(grid, a.get("cover"))
    eye = float(a["eye_m"])
    log(f"Looking from {len(turbs)} turbines over {radius / 1000:g} km, in cells of {grid.res:g} m ...")
    z = vs.zone(grid, turbs, radius, eye, cover=cover, log=log)
    own = np.array([t["own"] for t in turbs])
    both = bool((~own).any())
    n_own = int(own.sum())
    near = z["distance"]
    mine, theirs = z["own_tips"] > 0, z["tips"] - z["own_tips"] > 0
    km2 = grid.res ** 2 / 1e6
    rows, lo = [], 0.0
    for hi in [b for b in BANDS_KM if b * 1000 < radius] + [radius / 1000]:
        m = (near > lo * 1000) & (near <= hi * 1000) if lo else near <= hi * 1000
        n = int(m.sum())
        if n:
            pc = lambda v: f"{100 * (v & m).sum() / n:.0f}"      # noqa: B023, E731
            rows.append([f"{lo:g} to {hi:g} km", f"{n * km2:,.0f}", pc(mine), pc(z["own_tips"] == n_own), f"{np.median(z['angle'][m & (z['tips'] > 0)]):.1f}" if (m & (z["tips"] > 0)).any() else "–"] + ([pc(theirs), pc(mine & theirs), pc(theirs & ~mine)] if both else []))
        lo = hi
    whole = z["reach"]
    share = 100.0 * (mine & whole).sum() / whole.sum()
    g = gridfile.geometry(grid)
    nan = lambda v: np.where(z["reach"], v, np.nan)      # noqa: E731
    files = []
    for name, v, what, unit in (("tips_in_view", z["tips"], "How many blade tips are in view", "count"), ("hubs_in_view", z["hubs"], "How many hubs are in view", "count"), ("largest_angle", z["angle"], "The largest angle one turbine takes up, degrees", "degrees")):
        f = gridfile.write_geo(out / name, g, nan(v.astype(float)), quantity=what, units=unit)
        files.append({"file": f.name, "what": f"{what}, in every cell, for a GIS program"})
    if both:
        f = gridfile.write_geo(out / "whose_turbines", g, nan(mine * 1.0 + theirs * 2.0), quantity="1 your farm only, 2 neighbours only, 3 both", units="class")
        files.append({"file": f.name, "what": "Whose tips are in view: 1 yours, 2 neighbours', 3 both"})
    images = []
    if a["map"]:
        n = int(len(turbs))
        b = bands_of(n)
        ramp = maps.THEMES["light"]["wind"]
        colours = [ramp[int(round(1 + i * (len(ramp) - 2) / max(len(b) - 1, 1)))] for i in range(len(b))] if len(b) > 1 else [ramp[4]]
        ground = "flat ground assumed" if flat else grid.source or "terrain"
        _picture(grid, z["tips"], [x[0] - 0.5 for x in b] + [n + 0.5], colours, [f"{x[0]} tip{'s' if x[0] > 1 else ''}" if x[0] == x[1] else f"{x[0]} to {x[1]} tips" for x in b], turbs, points, out / "tips_in_view.png",
                 "Blade tips in view", f"{n} turbines; eye {eye:g} m; {ground}; {'trees and buildings as given' if cover is not None else 'trees and buildings left out'}", radius, z["reach"])
        images.append({"file": "tips_in_view.png", "alt": "Map of how many blade tips are in view from each place round the farm"})
        if both:
            _picture(grid, mine * 1.0 + theirs * 2.0, [0.5, 1.5, 2.5, 3.5], [maps.THEMES["light"]["wind"][5], maps.THEMES["light"]["home"], maps.THEMES["light"]["built"]], ["Your farm only", "Neighbours only", "Both"], turbs, points,
                     out / "whose_turbines.png", "Whose turbines are in view", f"Blade tips; eye {eye:g} m; {ground}", radius, z["reach"])
            images.append({"file": "whose_turbines.png", "alt": "Map of where your farm, the neighbours or both are in view"})
        files += [{"file": i["file"], "what": "The map"} for i in images]
    seen = vs.from_points(grid, points, turbs, eye, cover=cover) if points else []
    tables = [{"title": "How much of the land sees the farm, by distance from your nearest turbine",
               "head": ["Distance", "Land, km²", "At least one tip, %", "Every tip, %", "Median size of the largest turbine, degrees"] + (["A neighbour's tip, %", "Both, %", "Neighbours only, %"] if both else []), "rows": rows,
               "note": "Every turbine is looked for from every place, however far it is from it. The size is the angle from the lowest height that shows to the blade tip. The full moon is half a degree; a fist at arm's length is about ten."}]
    if seen:
        tables.append({"title": "From the viewpoints", "head": ["Viewpoint", "Tips in view", "Hubs in view", "Nearest in view, km", "Largest, degrees", "Across the horizon, degrees"] + (["Of your farm"] if both else []) + ["Turbines in view"],
                       "rows": [[p["name"], f"{p['tips']} of {len(p['turbines'])}", p["hubs"], "–" if p["nearest_m"] is None else f"{p['nearest_m'] / 1000:.1f}", f"{p['angle']:.1f}", f"{p['width_deg']:.0f}"] + ([p["own_tips"]] if both else [])
                                + [" ".join(q["id"] for q in p["turbines"] if q["tip"]) or "none"] for p in seen], "note": "Each line of sight is walked over the terrain."})
        common.write_csv(out / "viewpoints.csv", ["viewpoint", "turbine", "farm", "tip_in_view", "hub_in_view", "distance_m", "bearing_deg", "angle_deg", "shows_from_m_above_its_foot"],
                         [[p["name"], q["id"], q["farm"], "yes" if q["tip"] else "no", "yes" if q["hub"] else "no", round(q["distance_m"]), round(q["bearing"], 1), round(q["angle"], 2), "" if q["shows_from_m"] is None else round(q["shows_from_m"])] for p in seen for q in p["turbines"]])
        files.append({"file": "viewpoints.csv", "what": "Every viewpoint and turbine: seen or not, distance, direction and size"})
    tip = max(q["hub_m"] + q["rotor_m"] / 2 for q in turbs)
    cautions = [c for c in (
        "Flat ground was assumed: only the curve of the earth hides anything. Choose terrain heights for a map that means something." if flat else "",
        "Trees, hedges and buildings are left out: many places in view here are not in view on the ground." if cover is None else "Where your raster of trees and buildings holds nothing, none was taken. Trees grow and are felled.",
        "The terrain heights come from radar, which partly sees treetops and roofs: a forest can hide a little already, and the eye then stands on it." if not flat else "",
        f"The land beyond {radius / 1000:g} km was not looked at. A tip {tip:.0f} m high can be seen over a level plain from {(vs.horizon_m(tip) + vs.horizon_m(eye)) / 1000:.0f} km." if vs.horizon_m(tip) + vs.horizon_m(eye) > radius else "") if c]
    return {
        "headline": f"At least one of your {n_own} turbines is in view from {share:.0f} % of the land within {radius / 1000:g} km" + (f"; {sum(p['own_tips'] > 0 for p in seen)} of {len(seen)} viewpoints see one of them." if seen else "."),
        "tiles": [{"k": "Land with your turbines in view", "v": f"{share:.0f} %", "s": f"of {whole.sum() * km2:,.0f} km² within {radius / 1000:g} km"}, {"k": "Every one of them in view", "v": f"{100 * ((z['own_tips'] == n_own) & whole).sum() / whole.sum():.0f} %", "s": f"all {n_own} blade tips"}]
        + ([{"k": "Newly in view", "v": f"{100 * (mine & ~theirs & whole).sum() / whole.sum():.0f} %", "s": "yours in view, no neighbour's"}, {"k": "Both in view", "v": f"{100 * (mine & theirs & whole).sum() / whole.sum():.0f} %", "s": "yours and a neighbour's"}] if both else [])
        + ([{"k": "Viewpoints with your turbines in view", "v": str(sum(p["own_tips"] > 0 for p in seen)), "s": f"of {len(seen)}" + (f"; {sum(p['tips'] > 0 for p in seen)} with any turbine" if both else "")}] if seen else []),
        "tables": tables, "cautions": cautions,
        "notes": [f"Eye {eye:g} m above the ground, cells of {grid.res:g} m, the curve of the earth and the bending of light included (k = {vs.REFRACTION:g}). In view means the blade tip at its highest, in clear air.",
                  "Being in view is not the same as being disturbed. A landscape and visual assessment asks people, and looks from the ground."],
        "files": files, "images": images, "models_used": [],
        "data": {"radius_m": radius, "cell_m": grid.res, "share_in_view_pct": share, "share_every_tip_pct": float(100 * ((z["own_tips"] == n_own) & whole).sum() / whole.sum()),
                 "share_newly_in_view_pct": float(100 * (mine & ~theirs & whole).sum() / whole.sum()) if both else None, "by_distance": rows, "viewpoints": seen}}


register(Tool(
    "visibility", "Where the turbines can be seen", "Design",
    "A map of how many hubs and blade tips are in view from every place round the farm, on the terrain and the curve of the earth, with neighbouring farms, and what is seen from the viewpoints you name.",
    [TURBINES, _HUB, _ROTOR, places.NEIGHBOURS,
     Param("viewpoints", "Viewpoints", "file", help=f"Villages, roads, lodges: {common.POINT_FILES}. A column eye_m sets another eye height."),
     Param("radius_km", "Distance to look at", "number", default=20.0, unit="km", low=1, high=35), TERRAIN,
     Param("cell_m", "Cell size", "number", default=90.0, unit="m", low=30, high=250, advanced=True, help="Smaller cells take longer: half the size, about four times the time."),
     Param("eye_m", "Height of the eye", "number", default=2.0, unit="m", low=0.5, high=300, advanced=True, help="2 m is what the Scottish guidance of 2017 uses."),
     Param("cover", "Heights of trees and buildings", "file", advanced=True, help="A raster in latitude and longitude, metres above the ground (GeoTIFF or .asc). Empty: bare terrain."), _MAP],
    run, gives="Maps and rasters of hubs and tips in view and of how large they look, the share of the land by distance, and a table for the viewpoints.", label="Experimental", example=_example))
