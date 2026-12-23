"""Does the CFD map depend on the size of its cells? One wind direction solved on two or three meshes."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..flow import cfd
from ..flow import cfd_quality as q
from . import Param, Tool, ToolError, common, register

STEP = 1.41                     # each mesh this much coarser than the one before


def run(a: dict, out: Path, log) -> dict:
    from .. import climate as _climate  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    if not cfd.available():
        raise ToolError("OpenFOAM was not found on this computer. The Windows setup program brings it with Bohemian Wind.")
    try:
        p = Project.open(a["project"])
        clim, grid = p.climate(), p.grid()
        m = p.s["map"]
        height = float(((p.result("layout") or {}).get("turbine") or {}).get("hub_m") or m["height_m"])
        offset, _ = p.vane_offset()
        lay = p.result("layout") if p.status("layout") == "done" else None
    except ProjectError as e:
        raise ToolError(str(e)) from e
    centres, f, A, k = _climate.sector_arrays(clim)
    if a.get("direction_deg") is None:
        direction = float((centres[int(np.argmax(np.asarray(f) * np.asarray(A) ** 3))] + offset) % 360.0)
        why = "the direction that brings the most energy"
    else:
        direction, why = float(a["direction_deg"]) % 360.0, "the direction asked for"
    fine = cfd.RESOLUTIONS[a["finest"]]
    sizes = [fine * STEP ** i for i in range(int(a["meshes"]))]
    half = min(float(a["half_km"]), float(m["half_km"])) * 1000.0
    turbines = [t for t in (lay or {}).get("positions") or [] if max(abs(t["x"]), abs(t["y"])) < 0.95 * half]
    names = [t["id"] for t in turbines]
    x, y = np.array([t["x"] for t in turbines], float), np.array([t["y"] for t in turbines], float)
    if not names:                                    # no turbines yet: nine points spread over the map
        g = np.array([-0.6, 0.0, 0.6]) * half
        x, y = (v.ravel() for v in np.meshgrid(g, g))
        keep = np.hypot(x, y) > 1.0
        x, y = x[keep], y[keep]
        names = [f"{abs(yy) / 1000:.1f} km {'north' if yy > 0 else 'south' if yy < 0 else ''} {abs(xx) / 1000:.1f} km {'east' if xx > 0 else 'west' if xx < 0 else ''}".replace("0.0 km  ", "").replace(" 0.0 km ", "").strip()
                 for xx, yy in zip(x, y)]
    rows, runs = [], []
    for s in sizes:
        st = cfd.Settings(cell_m=s, z0_m=float(m["z0_m"]), workers=1)
        log(f"Cells of {s:.0f} m, wind from {direction:.0f}° ...")
        try:
            meta = cfd.run(grid, [direction], out / f"cells_{s:.0f}m", half, st, log=log)
            sp, hs, _, _ = cfd.load(out / f"cells_{s:.0f}m")
            r = cfd.ratios(sp, hs, height, grid.crop(half))[0]
        except cfd.CfdError as e:
            raise ToolError(str(e)) from e
        info = meta["sectors"][0]
        runs.append({"cell_m": s, "cells": info["cells"], "iterations": info["iterations"], "minutes": info["seconds"] / 60.0, "stable": info["stable"], "moved_pct": info["moved_pct"]})
        rows.append(np.asarray(grid.crop(half).sample(x, y, r), float))
    got = np.array(rows)
    if len(sizes) == 3:
        g3 = q.gci(got[0], got[1], got[2], sizes)
        index, order, ext = np.asarray(g3["gci_pct"]), np.asarray(g3["order"]), np.asarray(g3["extrapolated"])
        how = "three meshes: the order is observed, the safety factor 1.25"
    else:
        index, order, ext = q.two_mesh(got[0], got[1], sizes[0], sizes[1]), np.full(len(names), np.nan), np.full(len(names), np.nan)
        how = "two meshes: the order is taken as 1, the safety factor is 3"
    med, worst = float(np.nanmedian(index)), float(np.nanmax(index))
    common.write_csv(out / "cell_size_check.csv", ["point", "x_m", "y_m", *[f"ratio_{s:.0f}m" for s in sizes], "order_observed", "ratio_extrapolated", "cell_size_uncertainty_pct"],
                     [[n, round(float(x[i]), 1), round(float(y[i]), 1), *[round(float(v), 5) for v in got[:, i]], "" if not np.isfinite(order[i]) else round(float(order[i]), 2),
                       "" if not np.isfinite(ext[i]) else round(float(ext[i]), 5), round(float(index[i]), 2)] for i, n in enumerate(names)])
    cautions = [f"The run on {r['cell_m']:.0f} m cells had not settled: the comparison mixes the size of the cells with an unfinished solution." for r in runs if not r["stable"]]
    if len(sizes) == 3 and bool(np.any(g3["oscillating"])):
        cautions.append("At some points the wind goes up and then down as the cells get smaller. The index is weak there.")
    used = str(m.get("cfd_resolution") or "quick")
    if cfd.RESOLUTIONS.get(used, 0) > fine * 1.01:
        cautions.append(f"The project's CFD map uses {cfd.RESOLUTIONS[used]:.0f} m cells, coarser than the finest mesh here: its own cell-size uncertainty is larger than the figures above.")
    return {
        "headline": f"Wind from {direction:.0f}°, {height:g} m: the CFD wind ratio is {q.mesh_words(worst)} (median {med:.1f} %, largest {worst:.1f} %, on {fine:.0f} m cells).",
        "tiles": [{"k": "Median", "v": f"{med:.1f} %", "s": f"cell-size uncertainty, {len(names)} points"}, {"k": "Largest", "v": f"{worst:.1f} %", "s": names[int(np.nanargmax(index))]},
                  {"k": "Direction", "v": f"{direction:.0f}°", "s": why}],
        "tables": [{"title": "The runs", "head": ["Cells, m", "Number of cells", "Iterations", "Minutes", "Settled"],
                    "rows": [[f"{r['cell_m']:.0f}", f"{r['cells']:,}", r["iterations"], f"{r['minutes']:.0f}", "yes" if r["stable"] else "no"] for r in runs]},
                   {"title": "Wind at each point over the wind at the mast", "head": ["Point", *[f"{s:.0f} m cells" for s in sizes], "Endlessly fine", "Cell-size uncertainty, %"],
                    "rows": [[n, *[f"{v:.3f}" for v in got[:, i]], "–" if not np.isfinite(ext[i]) else f"{ext[i]:.3f}", f"{index[i]:.1f}"] for i, n in enumerate(names)], "note": how[0].upper() + how[1:] + "."}],
        "cautions": cautions,
        "notes": ["One wind direction only. A small figure says that the cells are small enough for it, not that the model is right about the wind.", cfd.CREDIT],
        "files": [{"file": "cell_size_check.csv", "what": "Every point on every mesh"}],
        "data": {"direction_deg": direction, "height_m": height, "sizes_m": sizes, "runs": runs, "points": names, "ratios": got.tolist(), "uncertainty_pct": index.tolist(), "median_pct": med, "largest_pct": worst},
        "models_used": ["flow:cfd"],
    }


register(Tool(
    "cfd_cell_check", "CFD: does the size of the cells matter?", "Design",
    "One wind direction of a project solved on two or three cell sizes, and what that says about the CFD wind map: how much of it is the site and how much the mesh.",
    [Param("project", "Project", "folder", required=True, help="With mast data and terrain. Its wind map settings are used."),
     Param("finest", "Smallest cells", "choice", default="quick", choices=tuple(cfd.RESOLUTIONS), help="quick 200 m, standard 100 m, fine 50 m. The other meshes are 1.4 and 2 times coarser."),
     Param("meshes", "Number of meshes", "integer", default=3, low=2, high=3),
     Param("direction_deg", "Wind direction", "number", unit="°", low=0, high=360, help="Leave empty for the direction that brings the most energy."),
     Param("half_km", "Half-width of the area", "number", default=4.0, unit="km", low=1, high=15, help="Smaller than the map is fine for this test and saves time.")],
    run, gives="The wind ratio at each turbine on each mesh, the value a finer mesh would tend to, and the uncertainty left by the cells.", label="Calculation-verified"))
