"""Where the wind map can be trusted, and where a second mast would help most."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import gridfile
from ..energy import budget
from ..flow import confidence as cf
from . import Param, Tool, ToolError, common, register


def _example(folder: Path) -> dict:
    from .models_compare import _lineup_example  # noqa: PLC0415
    return {"project": _lineup_example(folder)["project"]}


def _picture(grid, r: dict, masts: list, turbines: list, path: Path) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: PLC0415
    from matplotlib.colors import BoundaryNorm, ListedColormap  # noqa: PLC0415
    from matplotlib.figure import Figure  # noqa: PLC0415
    fig = Figure(figsize=(7.2, 6.0), dpi=110)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    edges = [0, *cf.BANDS, max(cf.BANDS[-1] + 4, float(np.nanmax(r["pct"])) + 0.1)]
    cmap = ListedColormap(["#1a5e4c", "#5a9c7c", "#c9d8a5", "#e3b45c", "#b5483a"])
    e = (grid.x[0] / 1000, grid.x[-1] / 1000, grid.y[0] / 1000, grid.y[-1] / 1000)
    im = ax.imshow(r["pct"], origin="lower", extent=e, cmap=cmap, norm=BoundaryNorm(edges, cmap.N))
    if (r["steep"] > budget.COMPLEX_SHARE_PCT).any():
        ax.contour(grid.x / 1000, grid.y / 1000, r["steep"], levels=[budget.COMPLEX_SHARE_PCT], colors="black", linewidths=1, linestyles="dashed")
    for m in masts:
        ax.plot(m["x"] / 1000, m["y"] / 1000, "w^", mec="black", ms=9)
    if turbines:
        ax.plot([t["x"] / 1000 for t in turbines], [t["y"] / 1000 for t in turbines], "ko", ms=3)
    ax.set_xlabel("km east of the mast")
    ax.set_ylabel("km north")
    ax.set_title("Uncertainty of carrying the wind here, % of wind speed (one sigma)\ntriangles: masts; dots: turbines; dashed: complex terrain", fontsize=9)
    fig.colorbar(im, ax=ax, shrink=0.85)
    fig.tight_layout()
    fig.savefig(path)


def run(a: dict, out: Path, log) -> dict:
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(a["project"])
        lay = p.result("layout") if p.status("layout") == "done" else None
        height = float(((lay or {}).get("turbine") or {}).get("hub_m") or p.s["map"]["height_m"])
        wf = p.wind_field(height, log)
        measured = p.measured(p.climate())
    except ProjectError as e:
        raise ToolError(str(e)) from e
    grid = wf.grid
    if not measured:
        raise ToolError("This project has no mast: the uncertainty of an atlas wind is not one of distance. See its provisional range instead.")
    masts = [{"name": "The project's mast", "x": 0.0, "y": 0.0}]
    outside = []
    if a.get("masts"):
        for m in common.latlon_points(a["masts"], "Mast ", "mast"):
            x, y = (float(v) for v in grid.to_xy(m["lat"], m["lon"]))
            if bool(np.all(grid.inside(x, y))):
                masts.append({"name": m["name"], "x": x, "y": y})
            else:
                outside.append(m["name"])
    log("Looking at the ground round every cell ...")
    r = cf.uncertainty_map(grid, wf.mean_ws, masts)
    turbines = [{"name": t["id"], "x": t["x"], "y": t["y"]} for t in (lay or {}).get("positions") or []]
    r0, c0 = grid.index(0.0, 0.0)
    relief = cf.relief_round(grid, 0.0, 0.0)
    klass = cf.terrain_class(float(r["steep"][r0, c0]), relief)
    pct = r["pct"]
    bands, lo = [], 0.0
    for hi in (*cf.BANDS, np.inf):
        share = 100.0 * float(((pct > lo) & (pct <= hi)).mean()) if lo else 100.0 * float((pct <= hi).mean())
        bands.append([f"up to {hi:g} %" if not lo else f"{lo:g} to {hi:g} %" if np.isfinite(hi) else f"above {lo:g} %", f"{share:.0f}", f"{share / 100 * pct.size * grid.res ** 2 / 1e6:.0f}"])
        lo = hi
    rows = []
    for t in turbines:
        i, j = grid.index(t["x"], t["y"])
        rows.append([t["name"], f"{float(r['distance_km'][i, j]):.1f}", f"{float(r['height_m'][i, j]):.0f}", f"{float(r['steep'][i, j]):.0f}", f"{float(pct[i, j]):.1f}", masts[int(r["nearest"][i, j])]["name"]])
    # where one more mast would help most: the cell that lowers the mean over the turbines (or the map) the most
    better = None
    if a["suggest"]:
        step = max(int(round(500.0 / grid.res)), 1)
        ys, xs = np.arange(0, grid.y.size, step), np.arange(0, grid.x.size, step)
        TI = [tuple(int(v) for v in grid.index(t["x"], t["y"])) for t in turbines] or [(int(i), int(j)) for i in ys[::2] for j in xs[::2]]
        ti, tj = np.array([v[0] for v in TI]), np.array([v[1] for v in TI])
        now, best = pct[ti, tj], (0.0, None)
        slope = grid.slope_pct
        for i in ys:
            for j in xs:
                if slope[i, j] > 20.0:                                # nobody puts a mast on such ground
                    continue
                d = np.hypot(grid.x[tj] - grid.x[j], grid.y[ti] - grid.y[i]) / 1000.0
                dz = np.abs(grid.elev[ti, tj] - grid.elev[i, j])
                sp = np.abs(wf.mean_ws[ti, tj] / wf.mean_ws[i, j] - 1.0) * 100.0
                v = np.sqrt(budget.H_BASE_PCT ** 2 + (budget.H_PER_KM_PCT * d) ** 2 + (budget.H_PER_50M_PCT * dz / 50.0) ** 2 + (budget.H_SPEEDUP_SHARE * sp) ** 2)
                v = np.where((r["steep"][ti, tj] > budget.COMPLEX_SHARE_PCT) | (r["steep"][i, j] > budget.COMPLEX_SHARE_PCT), budget.H_COMPLEX_FACTOR * v, v)
                gain = float((now - np.minimum(now, v)).mean())
                if gain > best[0]:
                    best = (gain, (int(i), int(j)))
        if best[1]:
            i, j = best[1]
            la, lo_ = (float(v) for v in grid.to_latlon(grid.x[j], grid.y[i]))
            better = {"lat": la, "lon": lo_, "x": float(grid.x[j]), "y": float(grid.y[i]), "mean_now_pct": float(now.mean()), "mean_then_pct": float(now.mean() - best[0]), "over": "turbines" if turbines else "map"}
    f = gridfile.write(out / f"wind_map_uncertainty_{height:g}m", grid, pct)
    _picture(grid, r, masts, turbines, out / "wind_map_uncertainty.png")
    cautions = []
    if klass == "complex":
        cautions.append("The ground round the mast is complex: every figure on this map is three times the plain rule, and no P75 or P90 is given for turbines here. An independent flow study is needed.")
    elif (r["steep"] > budget.COMPLEX_SHARE_PCT).any():
        cautions.append(f"{100 * float((r['steep'] > budget.COMPLEX_SHARE_PCT).mean()):.0f} % of the map is complex terrain (inside the dashed line).")
    if outside:
        cautions.append(f"Outside the map and left out: {', '.join(outside)}.")
    tables = [{"title": "How much of the map", "head": ["Uncertainty, % of wind speed", "Share of the map, %", "km²"], "rows": bands},
              {"title": "The four classes of terrain", "head": ["Class", "Meaning"], "rows": [[k, t] for k, t in cf.CLASSES], "note": "Provisional classes of this program, not those of a standard."}]
    if rows:
        tables.insert(1, {"title": "Each turbine", "head": ["Turbine", "Distance, km", "Height difference, m", "Steep ground near it, %", "Uncertainty, %", "Mast that serves it best"], "rows": rows})
    notes = ["One standard deviation, in per cent of wind speed, for carrying the wind sideways only. Measurement, height and long-term uncertainty come on top.",
             "The rule: 2 % beside the mast, 1 % for each km, 1 % for each 50 m of height, a quarter of the speed-up, added as squares; three times as much over steep ground. These are developer "
             "assumptions. A second mast shows the real error."]
    if better:
        notes.append(f"One more mast would help most near {better['lat']:.5f}, {better['lon']:.5f}: the mean over the {'turbines' if turbines else 'map'} would go from {better['mean_now_pct']:.1f} to "
                     f"{better['mean_then_pct']:.1f} %, by this rule. Land, access and permission are not in it.")
    share_low = 100.0 * float((pct <= cf.BANDS[1]).mean())
    return {"headline": f"The ground round the mast is {klass}. {share_low:.0f} % of the map lies within {cf.BANDS[1]:g} % of wind speed by the program's rule"
                        + (f"; the turbines lie between {min(float(q[4]) for q in rows):.1f} and {max(float(q[4]) for q in rows):.1f} %." if rows else "."),
            "tiles": [{"k": "Terrain round the mast", "v": klass, "s": f"{float(r['steep'][r0, c0]):.0f} % steep, {relief:.0f} m between low and high ground"},
                      {"k": f"Within {cf.BANDS[1]:g} %", "v": f"{share_low:.0f} %", "s": "of the map"}, {"k": "Masts", "v": str(len(masts)), "s": f"wind map at {height:g} m"}],
            "tables": tables, "cautions": cautions, "notes": notes, "images": [{"file": "wind_map_uncertainty.png", "alt": "Map of the uncertainty of carrying the wind from the masts"}],
            "files": [{"file": f.name, "what": "The uncertainty as a GIS raster (WGS84), % of wind speed"}],
            "data": {"terrain_class": klass, "steep_share_mast_pct": float(r["steep"][r0, c0]), "relief_m": relief, "within": {f"{b:g}": 100.0 * float((pct <= b).mean()) for b in cf.BANDS},
                     "turbines": [dict(zip(("name", "distance_km", "height_m", "steep_pct", "uncertainty_pct", "mast"), q)) for q in rows], "next_mast": better}, "models_used": []}


register(Tool(
    "map_confidence", "Where the wind map can be trusted", "Design",
    "The uncertainty of carrying the mast's wind to every point of the map, the class of the terrain, what it means for each turbine, and where one more mast would help most.",
    [Param("project", "Project", "folder", required=True, help="With mast data; its wind map is used as it is."),
     Param("masts", "Other masts", "file", help=f"Points of masts that measured too: {common.POINT_FILES}."),
     Param("suggest", "Look for the best place for one more mast", "bool", default=True)],
    run, gives="A map and a GIS raster of the uncertainty, a figure for each turbine, the terrain class, and a place for a second mast.", label="Experimental", example=_example))
