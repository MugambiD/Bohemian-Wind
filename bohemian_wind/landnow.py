"""The land left for turbines by the project's rules as they stand now, before any turbine is placed.

The layout works the land out as well, and its result stays the one a layout rests on. This is the same calculation
(Project.land_rules) on the ground that the project has by now: the wind map, else the terrain without its wind, else a
plain without heights. What could not be applied is said beside the figure ("before slope"). It is worked out once for each
state of the rules, homes and files, and kept on this computer beside the pictures of the project's map.
"""
from __future__ import annotations

import json
import threading
import types

import numpy as np

from . import mapdata

# the settings of the layout that decide where a turbine may stand; the number of turbines, the spacing and the costs do not
RULES = ("rules", "turbine", "hub_m", "rated_kw", "rotor_m", "baseline_file", "baseline_buffers", "baseline_start", "baseline_open",
         "exclusions_file", "boundary_file", "receptors_file", "buildings_file")
PLAIN_M = 50.0                      # cells of the plain, where the project holds no terrain yet
_LOCK = threading.Lock()


def plain(project, half_km: float | None = None):
    """A flat plan round the site, to place things on by their distance; None when the site has no position yet."""
    from . import terrain  # noqa: PLC0415
    from .project import ProjectError  # noqa: PLC0415
    try:
        site = project.site()
        half = min(max(float(half_km if half_km is not None else project.s["map"]["half_km"]), 2.0), 30.0)
    except (ProjectError, KeyError, TypeError, ValueError):
        return None
    if site.get("lat") is None or site.get("lon") is None:
        return None
    return terrain.from_function(lambda x, y: np.zeros_like(x, dtype=float), float(site["lat"]), float(site["lon"]), half_km=half,
                                 res=max(PLAIN_M, half * 1000.0 / 200.0), source="flat")


def ground(project):
    """(what the rules are applied on: its grid and, where there is a wind map for this turbine, its mean wind; the marks of the
    files it comes from). None when the site has no position yet. Nothing is downloaded and no wind is computed for it."""
    from .project import ProjectError  # noqa: PLC0415
    from .terrain import Grid  # noqa: PLC0415
    try:
        wf, store = project.stored_wind(float(project.turbine().hub_m))
    except ProjectError:
        wf, store = None, None
    if wf is not None:
        return types.SimpleNamespace(grid=wf.grid, mean_ws=wf.mean_ws), mapdata._seen(store)      # noqa: SLF001
    f = project.folder / "terrain" / "grid.npz"
    seen = mapdata._seen(f)         # noqa: SLF001
    if f.is_file():
        g, p = Grid.load(f), plain(project)
        if p is not None and abs(g.lat0 - p.lat0) < 1e-6 and abs(g.lon0 - p.lon0) < 1e-6:          # the terrain of another place is of no use here
            return types.SimpleNamespace(grid=g.crop(float(project.s["map"]["half_km"]) * 1000.0), mean_ws=None), seen
    g = plain(project)
    return (types.SimpleNamespace(grid=g, mean_ws=None), []) if g is not None else (None, [])


def _mark(project, seen: list, grid) -> str:
    from . import register  # noqa: PLC0415
    from .project import _canon, _file_mark  # noqa: PLC0415
    L = project.s["layout"]
    names = [k for k in RULES if k.endswith("_file")]
    reg = register.file_now(project)
    return mapdata._mark("land now 1", json.dumps(_canon({k: L.get(k) for k in RULES}), sort_keys=True), json.dumps(_canon(project.s.get("study") or {}), sort_keys=True),       # noqa: SLF001
                         [_file_mark(project.folder / L[k]) if L.get(k) else "" for k in names], _file_mark(reg) if reg else "", seen, grid.shape, grid.res, grid.lat0, grid.lon0, grid.source)


def _before(project, on) -> str:
    """The rules that could not be applied, in words."""
    R = project.s["layout"].get("rules") or {}
    flat = on.grid.source == "flat"
    set_ = lambda k: R.get(k) not in (None, "")      # noqa: E731
    out = (["slope"] if flat else []) + (["height"] if flat and set_("elevation_max_m") else []) + (["wind"] if on.mean_ws is None and set_("min_mean_ws") else [])
    return " and ".join([", ".join(out[:-1]), out[-1]] if len(out) > 1 else out)


def now(project) -> dict | None:
    """{"report", "before", "mark", "file" (the mask and its place), "receptor_origin", "receptors_in_area"} for the rules as they stand,
    or None when the site has no position yet. Raises ProjectError as the layout would."""
    on, seen = ground(project)
    if on is None:
        return None
    folder = mapdata.kept(project)
    note, cells = folder / "land_now.json", folder / "land_now.npz"
    mark = _mark(project, seen, on.grid)
    with _LOCK:
        d = mapdata._held(note)      # noqa: SLF001
        if d.get("mark") == mark and cells.is_file():
            return {**d, "file": cells}
        got = project.land_rules(on, project.turbine(), lambda m: None)
        rep = got["report"]
        before = _before(project, on)
        if on.grid.source == "flat":        # a plain has no slope: a rule that could not be applied is not listed as one that took nothing
            rep["steps"] = [s for s in rep["steps"] if not s["rule"].startswith(("Slope above", "Ground above"))]
        d = {"mark": mark, "report": rep, "before": before, "receptor_origin": got["origin"], "receptors_in_area": len(got["receptors"]), "bounds": mapdata.bounds_of(on.grid)}
        mapdata._put(cells, lambda p: np.savez_compressed(p, mask=got["mask"], seen=got["seen"]))      # noqa: SLF001
        mapdata._put(note, lambda p: p.write_text(json.dumps(d), encoding="utf-8"))      # noqa: SLF001
    return {**d, "file": cells}


def empty(d: dict) -> bool:
    """Whether nothing that takes land is known yet: no terrain, no boundary, no homes, no closed area. The whole circle would then stand
    there as land left, and say that a place nobody has looked at is free."""
    return d["before"].startswith("slope") and len(d["report"]["steps"]) < 2


def told(project) -> dict:
    """What the page of the land shows before a layout, or beside one that is out of date."""
    d = now(project)
    if d is None:
        return {"land": None, "why": "The land left needs the position of the site: check the mast data or enter it first."}
    if empty(d):
        return {"land": None, "why": "Nothing is loaded yet that takes land: no terrain, boundary, homes or closed areas. Give one of them, or press Get buildings, and the land left shows here."}
    return {"land": {"constraints": d["report"], "before": d["before"], "receptor_origin": d["receptor_origin"], "receptors_in_area": d["receptors_in_area"]}, "why": ""}


def words(d: dict) -> str:
    """"by the rules as they stand now, before slope"."""
    return "by the rules as they stand now" + (f", before {d['before']}" if d["before"] else "")
