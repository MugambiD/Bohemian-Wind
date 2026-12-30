"""What the site map saves back into a project.

What the map shows comes from mapdata.py, for this map and for every other one. A turbine dragged on the map, or a
boundary drawn on it, is saved as a file of the project and the layout step then runs from it. Full GIS work belongs in
QGIS, through the plugin.
"""
from __future__ import annotations

import json
import math
import re

import numpy as np

MOVED_NAME = "Moved on the map"
DRAWN_BOUNDARY = "constraints/boundary_drawn_on_the_map.geojson"


class SiteMapError(ValueError):
    pass


def data(project, outward: bool = False) -> dict:
    """Everything the map draws, from what the project already holds. Nothing is downloaded here. One list of layers serves
    this map, the maps of the modules and those of the tools (mapdata.py)."""
    from . import mapdata  # noqa: PLC0415
    return mapdata.project_map(project, outward)


def reach_km(project) -> float:
    """How far from the mast a turbine is given the mast's wind: the search radius, and never beyond the wind map."""
    return min(float(project.s["layout"]["rules"].get("radius_km") or 8.0), float(project.s["map"].get("half_km") or 8.0))


def too_far(project, turbines: list) -> list:
    """The turbines beyond it, the farthest first: [{"id", "km"}]. The layout leaves them out."""
    from .terrain import metres_per_degree  # noqa: PLC0415
    site = project.site()
    m_lon, m_lat = metres_per_degree(site["lat"])
    far = [{"id": str(t["id"]), "km": round(float(np.hypot((float(t["lon"]) - site["lon"]) * m_lon, (float(t["lat"]) - site["lat"]) * m_lat)) / 1000.0, 2)} for t in turbines]
    return sorted((t for t in far if t["km"] * 1000.0 > reach_km(project) * 1000.0 + 1.0), key=lambda t: -t["km"])


def wider(project, far: list) -> dict | None:
    """What keeps these turbines: the search radius out to the farthest, to the next tenth of a kilometre, and a wind map as wide.
    None where that is farther than the program looks."""
    to = math.ceil(max(t["km"] for t in far) * 10.0 + 0.5) / 10.0
    return {"to_km": to, "map": to > float(project.s["map"].get("half_km") or 8.0)} if to <= 30.0 else None


def widen(project, to_km: float) -> dict:
    """Search radius and, where needed, the wind map go out to to_km. Returns the settings as they were."""
    was = {"layout": {"rules": {"radius_km": project.s["layout"]["rules"].get("radius_km")}}, "map": {"half_km": project.s["map"].get("half_km")}}
    if float(was["map"]["half_km"] or 0.0) < to_km:
        project.update("map", {"half_km": to_km})
    project.update("layout", {"rules": {"radius_km": to_km}})
    return was


def save_turbines(project, turbines: list, far: str = "") -> dict:
    """Turbines as they stand on the map become the positions step 4 takes as given. Returns how far each moved. Where one stands
    farther from the mast than the layout looks, it would be left out: nothing is saved then before somebody has said what is to
    happen (far: "keep" widens the search and the map, "leave" lets it be left out), and the answer holds the question."""
    from . import layouts  # noqa: PLC0415
    lay = project.result("layout")
    if not lay:
        raise SiteMapError("There is no layout yet: run Layout and energy first, then move its turbines.")
    was = {q["id"]: q for q in lay["positions"]}
    known = [t for t in turbines or [] if not t.get("new")]
    extra = [t for t in turbines or [] if t.get("new")]
    if not known or {str(t.get("id")) for t in known} != set(was) or len(known) != len(was):
        raise SiteMapError("The turbines sent do not match the layout: reload the map.")
    from .terrain import metres_per_degree  # noqa: PLC0415
    moved, pos, added = [], [], []
    for t in known:
        try:
            lat, lon = float(t["lat"]), float(t["lon"])
        except (KeyError, TypeError, ValueError):
            raise SiteMapError(f"The position of {t.get('id')} is not a latitude and longitude.") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise SiteMapError(f"The position of {t['id']} is off the globe.")
        q = was[str(t["id"])]
        m_lon, m_lat = metres_per_degree(q["lat"])
        d = float(np.hypot((lon - q["lon"]) * m_lon, (lat - q["lat"]) * m_lat))
        if d > 1.0:
            moved.append({"id": q["id"], "moved_m": round(d)})
        pos.append({"id": q["id"], "lat": lat, "lon": lon})
    taken = set(was)
    width = max((len(m.group(1)) for m in (re.match(r"^T(\d+)$", i) for i in was) if m), default=2)
    nxt = max((int(m.group(1)) for m in (re.match(r"^T(\d+)$", i) for i in was) if m), default=0)
    for t in extra:                                  # a turbine added on the map: the next free name, T11 after T10
        try:
            lat, lon = float(t["lat"]), float(t["lon"])
        except (KeyError, TypeError, ValueError):
            raise SiteMapError("The position of an added turbine is not a latitude and longitude.") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise SiteMapError("An added turbine is off the globe.")
        nxt += 1
        while f"T{nxt:0{width}d}" in taken:
            nxt += 1
        name = f"T{nxt:0{width}d}"
        taken.add(name)
        added.append({"id": name, "was": str(t.get("id"))})
        pos.append({"id": name, "lat": lat, "lon": lon})
    if not moved and not added:
        return {"moved": [], "added": [], "file": None}
    out_ = too_far(project, pos)
    if out_ and far not in ("keep", "leave"):
        return {"ask": {"far": out_, "reach_km": reach_km(project), "of": len(pos), "wider": wider(project, out_), "engine": project.s["map"].get("engine")}}
    before = None
    if out_ and far == "keep":
        w = wider(project, out_)
        if w is None:
            raise SiteMapError(f"{out_[0]['id']} stands {out_[0]['km']:.1f} km from the mast: the program looks 30 km at most.")
        before = widen(project, w["to_km"])
    f = layouts._path(project, MOVED_NAME, "geojson")      # noqa: SLF001
    f.write_text(json.dumps(layouts._geojson(pos), indent=1), encoding="utf-8")      # noqa: SLF001
    project.update("layout", {"positions_file": project.rel(f)})
    return {"moved": moved, "added": added, "file": project.rel(f), **({"settings_before": before} if before else {})}


def save_boundary(project, ring: list) -> dict:
    """A boundary drawn on the map becomes the project's site boundary."""
    try:
        pts = [(float(p[0]), float(p[1])) for p in ring]
    except (TypeError, ValueError, IndexError):
        raise SiteMapError("The boundary is not a list of latitude and longitude pairs.") from None
    if len(pts) < 3:
        raise SiteMapError("A boundary needs at least three corners.")
    if any(not (-90 <= a <= 90 and -180 <= b <= 180) for a, b in pts):
        raise SiteMapError("A corner of the boundary is off the globe.")
    if pts[0] != pts[-1]:
        pts.append(pts[0])
    f = project.path(*DRAWN_BOUNDARY.split("/"))
    f.write_text(json.dumps({"type": "FeatureCollection", "name": "Site boundary drawn on the map", "features": [
        {"type": "Feature", "properties": {"name": "Drawn on the map"}, "geometry": {"type": "Polygon", "coordinates": [[[b, a] for a, b in pts]]}}]}, indent=1),
        encoding="utf-8")
    project.update("layout", {"boundary_file": DRAWN_BOUNDARY})
    return {"file": DRAWN_BOUNDARY, "corners": len(pts) - 1}
