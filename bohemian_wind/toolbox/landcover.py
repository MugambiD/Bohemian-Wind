"""Land cover round a site, and the roughness of the ground it stands for."""
from __future__ import annotations

import shutil
from pathlib import Path

import numpy as np

from ..flow import roughness as R
from . import Param, Tool, ToolError, common, register


def _example(folder: Path) -> dict:
    """An invented land-cover map: bare soil to the west, forest to the east, a lake in the north."""
    folder.mkdir(parents=True, exist_ok=True)
    import rasterio  # noqa: PLC0415
    from rasterio.transform import from_origin  # noqa: PLC0415
    n, d, lat0, lon0 = 600, 0.001, 1.0, 36.0
    a = np.full((n, n), 60, dtype="uint8")
    a[:, 330:] = 10
    a[60:160, 180:300] = 80
    f = folder / "invented_land_cover.tif"
    with rasterio.open(f, "w", driver="GTiff", height=n, width=n, count=1, dtype="uint8", crs="EPSG:4326",
                       transform=from_origin(lon0 - n * d / 2, lat0 + n * d / 2, d, d), nodata=0) as dst:
        dst.write(a, 1)
    return {"lat": lat0, "lon": lon0, "source": "file", "file": str(f), "half_km": 8, "height_m": 100}


def _picture(rmap, reach_km: float, half_km: float, path: Path) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: PLC0415
    from matplotlib.colors import LogNorm  # noqa: PLC0415
    from matplotlib.figure import Figure  # noqa: PLC0415
    fig = Figure(figsize=(7.0, 6.0), dpi=110)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    e = (rmap.x[0] / 1000, rmap.x[-1] / 1000, rmap.y[0] / 1000, rmap.y[-1] / 1000)
    im = ax.imshow(np.exp(rmap.ln_z0), origin="lower", extent=e, norm=LogNorm(1e-3, 2.0), cmap="YlGn")
    ax.plot([-half_km, half_km, half_km, -half_km, -half_km], [-half_km, -half_km, half_km, half_km, -half_km], color="black", lw=1)
    ax.plot(0, 0, "k+", ms=12)
    ax.set_xlabel("km east of the point")
    ax.set_ylabel("km north")
    ax.set_title("Roughness length of the ground, m (box: the map area)", fontsize=10)
    fig.colorbar(im, ax=ax, shrink=0.85, label="roughness length, m")
    fig.tight_layout()
    fig.savefig(path)


def run(a: dict, out: Path, log) -> dict:
    lat, lon, project = a.get("lat"), a.get("lon"), None
    if a.get("project"):
        from ..project import Project, ProjectError  # noqa: PLC0415
        try:
            project = Project.open(a["project"])
            site = project.site()
        except ProjectError as e:
            raise ToolError(str(e)) from e
        lat, lon = float(site["lat"]), float(site["lon"])
        a["half_km"] = max(float(a["half_km"]), float(project.s["map"]["half_km"]))
    if lat is None or lon is None:
        raise ToolError("Give a latitude and longitude, or a project.")
    half, height = float(a["half_km"]), float(a["height_m"])
    reach = half + R.REACH_M / 1000.0
    try:
        table = R.read_table(a["table"]) if a.get("table") else R.TABLE
        if a["source"] == "file":
            if not a.get("file"):
                raise ToolError("Choose the land-cover file (GeoTIFF), or let the tool download ESA WorldCover.")
            tif, credit = Path(a["file"]), ""
        else:
            tif, credit = R.fetch_worldcover(lat, lon, float(np.ceil(reach)) + 1.0, common.tiles_home().parent / "land cover", log), R.CREDIT
        what = "roughness" if a["holds"] == "roughness length" else "land cover"
        trees = Path(a["trees_file"]) if a.get("trees_file") else None
        if trees is None and a.get("trees"):
            trees = R.fetch_trees(lat, lon, float(np.ceil(reach)) + 1.0, common.tiles_home().parent / "land cover", log)
        plain = R.from_rasters([tif], lat, lon, reach, table=table, what=what) if trees else None
        maps = {b: R.from_rasters([tif], lat, lon, reach, table=table, what=what, bound=b, trees=trees) for b in (("", "low", "high") if what == "land cover" else ("",))}
    except R.RoughnessError as e:
        raise ToolError(str(e)) from e
    rmap = maps[""]
    centres = np.arange(12) * 30.0
    lifted = np.array([float(rmap.displaced(0.0, 0.0, float(c), 30.0)[0]) for c in centres])
    ways = {b: np.array([R.speeds(R.rings_upwind(m, 0.0, 0.0, float(c), 30.0), [height - d])[0, 0] for c, d in zip(centres, lifted)]) for b, m in maps.items()}
    rel = {b: 100.0 * (w / w.mean() - 1.0) for b, w in ways.items()}
    near = np.array([[np.exp(R.rings_upwind(rmap, 0.0, 0.0, float(c), 30.0)[0][k].mean()) for k in (slice(0, 4), slice(4, 9), slice(9, None))] for c in centres])
    grid_like = np.array([[x, y] for x in (-half * 500, 0, half * 500) for y in (-half * 500, 0, half * 500)])
    spread = 100.0 * (R.ratios(rmap, grid_like[:, 0], grid_like[:, 1], (0.0, 0.0), centres, height) - 1.0)
    shares = [[k, f"{100 * v:.1f}", *(next(([f"{t[1]:g}", f"{t[2]:g} to {t[3]:g}"] for t in table.values() if t[0] == k), ["–", "–"]))] for k, v in rmap.shares.items()]
    if trees and what == "land cover":                          # where heights speak, the class does not
        wooded = {t[0] for k, t in table.items() if k in R.WOODED}
        shares = [[r[0], r[1], "a tenth of the tree height", "–"] if r[0] in wooded else r for r in shares]
    common.write_csv(out / "roughness_by_direction.csv", ["direction_deg", "z0_to_550_m", "z0_550_to_4500_m", "z0_beyond", f"wind_at_{height:g}m_against_mean_pct", *(["lifted_by_trees_m"] if trees else [])],
                     [[int(c), *[round(float(v), 4) for v in n], round(float(r), 2), *([round(float(d), 2)] if trees else [])] for c, n, r, d in zip(centres, near, rel[""], lifted)])
    _picture(rmap, reach, half, out / "roughness_map.png")
    files = [{"file": "roughness_by_direction.csv", "what": "Roughness upwind and its effect, by direction"}]
    if a["source"] != "file":
        shutil.copy2(tif, out / "land_cover.tif")
        files.append({"file": "land_cover.tif", "what": "The land cover of ESA WorldCover round the site, for the wind map or QGIS"})
    if trees and not a.get("trees_file"):
        shutil.copy2(trees, out / "tree_heights.tif")
        files.append({"file": "tree_heights.tif", "what": "Heights of the trees round the site, m, for the wind map or QGIS"})
    if project is not None and what == "land cover":
        shutil.copy2(tif, project.path("terrain", "landcover.tif"))
        if trees:
            shutil.copy2(trees, project.path("terrain", "trees.tif"))
    big = float(np.max(np.abs(spread)))
    cautions = []
    if rmap.missing_share > 0.05:
        cautions.append(f"The file holds nothing for {100 * rmap.missing_share:.0f} % of the {2 * reach:g} km square: the mean roughness stands in there.")
    if trees and rmap.trees_missing > 0.05:
        cautions.append(f"The map of tree heights holds nothing for {100 * rmap.trees_missing:.0f} % of the square: only the land cover speaks there.")
    if trees and lifted.max() > 0.25 * height:
        cautions.append(f"The trees lift the wind by up to {lifted.max():.0f} m at a height of {height:g} m. That close to the crowns this model says little: measure there.")
    if not trees and sum(v for k, v in rmap.shares.items() if k in ("tree cover", "mangroves")) > 0.10:
        cautions.append("Trees cover more than a tenth of the area. Their height is not in the map, and near a forest edge the wind is less certain.")
    rows = [[f"{int(c)}", *[f"{v:.3f}" for v in n], *([f"{lifted[i]:.1f}"] if trees else []), f"{rel[''][i]:+.1f}", *([f"{min(rel['low'][i], rel['high'][i]):+.1f} to {max(rel['low'][i], rel['high'][i]):+.1f}"] if "low" in rel else ["–"])]
            for i, (c, n) in enumerate(zip(centres, near))]
    return {
        "headline": f"Mean roughness length {np.exp(rmap.ln_z0.mean()):.3f} m within {reach:g} km. Between points {half / 2:g} km apart, {'roughness and trees change' if trees else 'roughness alone changes'} the wind at "
                    f"{height:g} m by up to {big:.1f} %.",
        "tiles": [{"k": "Mean roughness", "v": f"{np.exp(rmap.ln_z0.mean()):.3f} m", "s": f"mean of ln z0 within {reach:g} km"},
                  {"k": "Largest cover", "v": next(iter(rmap.shares), "–"), "s": f"{100 * next(iter(rmap.shares.values()), 0):.0f} % of the area"},
                  *([{"k": "Trees", "v": f"{100 * rmap.tree_share:.0f} %", "s": f"of the ground, {rmap.tree_height:.0f} m high on average" if rmap.tree_share else f"no trees of {R.TREE_M:g} m or more"},
                     {"k": "Wind lifted at the point", "v": f"{lifted.mean():.1f} m", "s": f"mean of 12 directions, at most {lifted.max():.1f} m"}] if trees else []),
                  {"k": "Effect across the site", "v": f"{big:.1f} %", "s": f"largest, nine points, 12 directions, {height:g} m"}],
        "tables": [{"title": "Land cover and the roughness taken for it", "head": ["Cover", "Share, %", "Roughness length used, m", "What the class can hold, m"], "rows": shares,
                    "note": "A land-cover class is not a measured roughness. Your own table replaces these values."},
                   {"title": "Upwind of the point, by direction", "head": ["Wind from, °", "To 550 m", "550 m to 4.5 km", "Beyond", *(["Lifted by trees, m"] if trees else []), f"Wind at {height:g} m against the mean of all directions, %",
                                                                           "With the ends of the ranges, %"], "rows": rows,
                    "note": "Roughness lengths in metres. The last column shows how far the choice of values moves the answer."}],
        "cautions": cautions,
        "notes": ["Neutral air. The method: internal boundary layers grow from every change of roughness upwind, ring by ring to 20 km.",
                  *([credit] if credit else []),
                  *([f"Trees of {R.TREE_M:g} m or more: a tenth of their height is the roughness length, and they lift the wind by two thirds of it, felt over ten times that lift upwind. "
                     f"Without tree heights the mean roughness length would be {np.exp(plain.ln_z0.mean()):.3f} m."] if trees else []),
                  *([R.TREES_CREDIT] if trees and not a.get("trees_file") else []),
                  "Do not take the shear from the ground: at 41 public masts the land cover upwind did not foretell the shear they measured. Still air at night did more. Measure it.",
                  *(["The land cover" + (" and the tree heights are" if trees else " is") + " kept in the project (terrain folder). The wind map uses " + ("them" if trees else "it") + " when its method is the linear model with a land-cover roughness map."] if project is not None else [])],
        "images": [{"file": "roughness_map.png", "alt": "Map of the roughness length of the ground"}], "files": files,
        "data": {"mean_z0_m": float(np.exp(rmap.ln_z0.mean())), "shares": rmap.shares, "by_direction": [dict(zip(("deg", "near", "middle", "far", "effect_pct"), [float(c), *map(float, n), float(r)]))
                                                                                                 for c, n, r in zip(centres, near, rel[""])], "largest_effect_pct": big,
                 **({"trees": {"share": rmap.tree_share, "height_m": rmap.tree_height if rmap.tree_share else None, "missing_share": rmap.trees_missing, "lifted_m": [round(float(v), 3) for v in lifted],
                               "mean_z0_without_m": float(np.exp(plain.ln_z0.mean()))}} if trees else {}),
                 "missing_share": rmap.missing_share}, "models_used": ["flow:roughness"],
    }


register(Tool(
    "land_cover", "Land cover and roughness", "Design",
    "What covers the ground round a site, how rough it is, and what that does to the wind at hub height, by direction. Gives the wind map its roughness.",
    [Param("project", "Project", "folder", help="Takes the site's position, and keeps the land cover in the project for the wind map."),
     Param("lat", "Latitude", "number", low=-60, high=83), Param("lon", "Longitude", "number", low=-180, high=180),
     Param("source", "Land cover from", "choice", default="ESA WorldCover (download)", choices=("ESA WorldCover (download)", "file"), words={"ESA WorldCover (download)": "ESA WorldCover, downloaded now", "file": "A file of mine"},
           help="The download reads a few MB of a free, open map and is kept on this computer. Or give your own GeoTIFF."),
     Param("file", "Land-cover file", "file", help="A GeoTIFF in latitude and longitude, with ESA WorldCover classes, or with your own classes and table, or with roughness lengths."),
     Param("holds", "The file holds", "choice", default="land-cover classes", choices=("land-cover classes", "roughness length"), advanced=True),
     Param("trees", "Tree heights as well (download)", "bool", default=False,
           help="A free, open world map of tree heights, 10 m cells, a few MB. Forests then have a height and lift the wind, and are no longer only rough ground."),
     Param("trees_file", "Your own map of tree heights", "file", help="A GeoTIFF of heights above the ground in metres, in any map projection.", advanced=True),
     Param("table", "Your own table of roughness lengths", "file", help="CSV with the columns class and z0_m; low_m and high_m if known."),
     Param("half_km", "Half-width of the map area", "number", default=10.0, unit="km", low=2, high=30, help="The land cover is read 20 km beyond it: the wind brings its past along."),
     Param("height_m", "Height", "number", default=100.0, unit="m", low=10, high=300)],
    run, gives="Shares of land cover, roughness by direction, its effect on the wind at the height, and a file for the wind map.", label="Experimental", example=_example))
