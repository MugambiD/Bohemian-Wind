"""A first look at a site from its boundary alone: wind indication, slope, homes, roads, power lines, substations and
protected areas, with what is known about each said in evidence states (evidence.py).

The map layers come from OpenStreetMap (ODbL, (c) OpenStreetMap contributors) through the public Overpass servers, or
from a saved Overpass answer; the buildings from a second source as well (with_second), and no capacity is given before
two have been asked; the wind from Global Wind Atlas files when a folder is given; the slope from SRTM. Nothing
here is a constraint study: it says what public sources show, what they do not show, and what nobody asked.
"""
from __future__ import annotations

import json
import math
import textwrap
import time
import urllib.error
import urllib.parse
from pathlib import Path

import numpy as np

from . import assumptions as assume
from . import evidence as ev
from . import stopping
from .definitions import start
from .environment import constraints
from .environment.constraints import Feature
from .notices import MAP_FOOT
from .terrain import Grid, metres_per_degree

OSM_NAME = "OpenStreetMap"
OSM_CREDIT = "Map data (c) OpenStreetMap contributors, ODbL"
MARGIN_KM = 2.0                   # looked at beyond the boundary: a home just outside still hears the turbines
ROADS = "motorway|trunk|primary|secondary|tertiary"       # what the map is asked for; road_classes narrows what is applied
DEFAULTS = {k: v[1] for k, v in assume.SHIPPED.items() if v[3] == "site_check"}
DEFAULTS.update(slope_exclude=False, road_classes=ROADS.replace("|", ","), rotor_diameter_m=None, turbine_mw=None, prevailing_deg=None)
# buildings the map itself calls something other than a home; anything else, "yes" included, is treated as a home
NOT_HOMES = {"industrial", "warehouse", "barn", "shed", "garage", "garages", "farm_auxiliary", "commercial", "retail", "cowshed",
             "stable", "sty", "greenhouse", "hangar", "storage_tank", "silo", "service", "roof", "carport", "transformer_tower",
             "kiosk", "toilets", "ruins"}
SENSITIVE = {"school", "kindergarten", "college", "university", "hospital", "clinic", "doctors", "place_of_worship", "community_centre",
             "nursing_home", "social_facility"}
LAYERS = (("homes", "Homes and other buildings"), ("roads", "Main roads"), ("power_lines", "Power lines"),
          ("substations", "Substations"), ("protected", "Protected areas"))


class SiteCheckError(ValueError):
    busy = False                    # a map server was there, and had no room or no answer: worth another go in a few minutes


def overpass_query(south: float, west: float, north: float, east: float) -> str:
    box = f"{south:.6f},{west:.6f},{north:.6f},{east:.6f}"
    return (f'[out:json][timeout:120];(way["building"]({box});relation["building"]({box});node["building"]({box}););'
            f'out meta center qt;(way["highway"~"^({ROADS})$"]({box});way["power"~"^(line|minor_line)$"]({box});'
            f'node["power"="substation"]({box});way["power"="substation"]({box});'
            f'way["boundary"~"^(protected_area|national_park)$"]({box});relation["boundary"~"^(protected_area|national_park)$"]({box});'
            f'way["leisure"="nature_reserve"]({box});relation["leisure"="nature_reserve"]({box}););out meta geom qt;')


def fetch(south: float, west: float, north: float, east: float, timeout: float = 90.0, log=print) -> dict:
    """The Overpass answer for the box, from the first public server that gives one. Needs internet."""
    return ask(overpass_query(south, west, north, east), timeout, log)


def ask(query: str, timeout: float = 90.0, log=print, check=None, again: tuple = ()) -> dict:
    """The answer to a question in Overpass's language, from the first public server that gives one. Needs internet.
    check: raises when the user has stopped the run (project.check_cancelled). again: when a server said that it has no room
    now, the seconds to wait before each further round, as the servers ask."""
    from .environment import buildings  # noqa: PLC0415
    data = urllib.parse.urlencode({"data": query}).encode()
    failure, waits, there = None, list(again), False
    while True:
        busy = False
        for url in buildings.OVERPASS_URLS:
            host = urllib.parse.urlsplit(url).netloc

            def one(url=url) -> dict:
                with buildings._open(url, data=data, timeout=timeout) as r:      # noqa: SLF001
                    return json.loads(r.read())
            try:
                obj = stopping.patiently(one, check)          # a server that does not answer holds nobody up
                if isinstance(obj, dict) and "elements" in obj and "error" not in str(obj.get("remark") or "").lower():
                    obj["_server"] = host
                    return obj
                failure = ValueError(str(obj.get("remark") or "no list in the answer") if isinstance(obj, dict) else "not an answer")
            except (urllib.error.URLError, OSError, ValueError) as e:
                failure, busy = e, busy or getattr(e, "code", 0) in buildings.OSM_BUSY
                there = there or isinstance(e, (urllib.error.HTTPError, ValueError)) or buildings._silent(e)      # noqa: SLF001
            log(f"  no usable answer from {host}")
        if not busy or not waits:
            e = SiteCheckError(f"OpenStreetMap could not be reached ({buildings._short(failure)}).")      # noqa: SLF001
            e.busy = there
            raise e
        wait = waits.pop(0)
        log(f"  the map servers are busy: asking once more in {wait:g} s")
        stopping.patiently(lambda s=wait: time.sleep(s), check)


def _ring(geom) -> list:
    return [(float(p["lat"]), float(p["lon"])) for p in geom or [] if p and "lat" in p]


def parse(obj: dict) -> dict:
    """{layer: [Feature]} from an Overpass answer made with overpass_query."""
    if not isinstance(obj, dict):
        raise SiteCheckError("The map answer is not one of OpenStreetMap's (Overpass JSON).")
    out = {k: [] for k, _ in LAYERS}
    seen = set()
    for e in obj.get("elements") or []:
        ident = (e.get("type"), e.get("id"))
        if ident in seen and ident[1] is not None:
            continue
        seen.add(ident)
        t = e.get("tags") or {}
        name = str(t.get("name") or "")
        if "building" in t and t.get("building") != "no":
            c = e.get("center") or e
            if "lat" in c:
                kind = str(t["building"]).lower()
                use = "home" if (t.get("amenity") in SENSITIVE or kind in SENSITIVE or kind not in NOT_HOMES) else "other"
                out["homes"].append(Feature("point", [(float(c["lat"]), float(c["lon"]))], name, {"building": t["building"], "use": use}))
        elif "highway" in t:
            line = _ring(e.get("geometry"))
            if len(line) >= 2:
                out["roads"].append(Feature("line", line, name or str(t.get("ref") or ""), {"highway": t["highway"]}))
        elif t.get("power") in ("line", "minor_line"):
            line = _ring(e.get("geometry"))
            if len(line) >= 2:
                out["power_lines"].append(Feature("line", line, name, {"voltage": str(t.get("voltage") or "")}))
        elif t.get("power") == "substation":
            ring = _ring(e.get("geometry"))
            c = e if "lat" in e else ({"lat": float(np.mean([p[0] for p in ring])), "lon": float(np.mean([p[1] for p in ring]))} if ring else None)
            if c:
                out["substations"].append(Feature("point", [(float(c["lat"]), float(c["lon"]))], name, {"voltage": str(t.get("voltage") or "")}))
        elif t.get("boundary") in ("protected_area", "national_park") or t.get("leisure") == "nature_reserve":
            rings = [_ring(e.get("geometry"))] if e.get("type") == "way" else [
                _ring(m.get("geometry")) for m in e.get("members") or [] if m.get("role") in ("outer", "") and m.get("type") == "way"]
            for ring in rings:
                if len(ring) >= 3:
                    out["protected"].append(Feature("polygon", [ring], name, {"protect_class": str(t.get("protect_class") or "")}))
    return out


def answer_meta(obj: dict) -> dict:
    """What a map answer says about itself: how many things, and when they were last edited (where the answer carries
    dates). These describe the source; they do not say how complete it is."""
    els = obj.get("elements") or []
    years = sorted(int(str(e["timestamp"])[:4]) for e in els if str(e.get("timestamp") or "")[:4].isdigit())
    newest = max((str(e["timestamp"])[:10] for e in els if e.get("timestamp")), default="")
    return {"elements": len(els), "dated": len(years), "newest_edit": newest,
            "median_edit_year": years[len(years) // 2] if years else None, "oldest_edit_year": years[0] if years else None,
            "server": str(obj.get("_server") or "")}


def fit_turbines(grid: Grid, free: np.ndarray, rotor_m: float, down_d: float, cross_d: float, prevailing_deg: float | None) -> dict:
    """How many turbines of one rotor diameter fit on the free land at a regular spacing: rows across the prevailing wind,
    every other row shifted by half a position. Without a prevailing direction the downwind spacing is kept both ways.
    A count for a first look: a layout run places turbines by energy and wakes instead."""
    a = float(down_d) * float(rotor_m)
    b = (float(cross_d) if prevailing_deg is not None else float(down_d)) * float(rotor_m)
    th = math.radians(float(prevailing_deg or 0.0))
    u, c = (math.sin(th), math.cos(th)), (math.cos(th), -math.sin(th))            # along and across the wind (x east, y north)
    half = float(grid.x[-1]) * 1.5
    ni, nj = int(half // a) + 1, int(half // b) + 2
    I, J = np.meshgrid(np.arange(-ni, ni + 1), np.arange(-nj, nj + 1), indexing="ij")
    best = 0
    for oa, ob in [(i / 4, j / 4) for i in range(4) for j in range(4)]:        # where the pattern starts: the best of sixteen
        along = (I + oa) * a
        across = (J + ob + 0.5 * (I % 2)) * b
        x, y = along * u[0] + across * c[0], along * u[1] + across * c[1]
        ix = np.rint((x - grid.x[0]) / grid.res).astype(int)
        iy = np.rint((y - grid.y[0]) / grid.res).astype(int)
        ok = (ix >= 0) & (ix < free.shape[1]) & (iy >= 0) & (iy < free.shape[0])
        best = max(best, int(free[iy[ok], ix[ok]].sum()))
    return {"turbines": best, "rotor_m": float(rotor_m), "along_m": round(a, 0), "across_m": round(b, 0),
            "prevailing_deg": None if prevailing_deg is None else float(prevailing_deg)}


def rings_of(area: list) -> list:
    """An area as its rings: the outline first, its holes after it. A plain ring of corners is an area without a hole."""
    return [list(r) for r in area] if area and isinstance(area[0][0], (list, tuple)) else [list(area)]


def _grid(polys: list, res_m: float | None, elev=None) -> tuple:
    lat = np.array([p[0] for area in polys for p in rings_of(area)[0]], dtype=float)
    lon = np.array([p[1] for area in polys for p in rings_of(area)[0]], dtype=float)
    if lat.size < 3:
        raise SiteCheckError("The boundary has fewer than three corners.")
    lat0, lon0 = float((lat.min() + lat.max()) / 2), float((lon.min() + lon.max()) / 2)
    m_lon, m_lat = metres_per_degree(lat0)
    half_km = max((lat.max() - lat.min()) * m_lat, (lon.max() - lon.min()) * m_lon) / 2000.0 + MARGIN_KM
    if half_km > 60:
        raise SiteCheckError(f"The boundary spans about {2 * (half_km - MARGIN_KM):.0f} km: too large for a site check. Is it one site, "
                             "with latitude and longitude the right way round?")
    res = float(res_m or max(30.0, math.ceil(2 * half_km * 1000.0 / 600.0 / 10.0) * 10.0))
    return lat0, lon0, half_km, res


def area_km2(polys: list) -> float:
    """The land of the areas, without their holes, on the ellipsoid's local metres."""
    def one(ring: list) -> float:
        lat0 = float(np.mean([p[0] for p in ring]))
        m_lon, m_lat = metres_per_degree(lat0)
        x = np.array([p[1] for p in ring]) * m_lon
        y = np.array([p[0] for p in ring]) * m_lat
        return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))
    return sum(one(rings[0]) - sum(one(h) for h in rings[1:]) for rings in map(rings_of, polys)) / 1e6


def _wind(gwa_dir, grid: Grid, inside: np.ndarray, height_m: float) -> dict | None:
    from .flow import fields  # noqa: PLC0415
    layers = fields.find_gwa_layers(gwa_dir)
    if not layers:
        raise SiteCheckError(f"No Global Wind Atlas wind-speed files were found in {gwa_dir} (names like KEN_wind-speed_100m.tif).")
    h = min(layers, key=lambda v: abs(v - height_m))
    X, Y = grid.mesh()
    step = max(1, int(round(250.0 / grid.res)))                # the atlas's own grid is 250 m
    sel = np.zeros(grid.shape, bool)
    sel[::step, ::step] = True
    sel &= inside
    if not sel.any():
        sel = inside
    lat, lon = grid.to_latlon(X[sel], Y[sel])
    v = fields._gwa_layer(layers[h], np.asarray(lat), np.asarray(lon))    # noqa: SLF001
    v = v[np.isfinite(v)]
    if not v.size:
        return None
    return {"height_m": float(h), "mean_ms": float(v.mean()), "low_ms": float(np.percentile(v, 10)), "high_ms": float(np.percentile(v, 90)),
            "points": int(v.size)}


def check(boundary: list, grid: Grid, layers: dict | None, asked: bool, settings: dict | None = None, gwa_dir=None,
          wind_height_m: float = 100.0, confirmed: dict | None = None, terrain_known: bool = True, source: str = OSM_NAME,
          map_meta: dict | None = None, second: dict | None = None) -> dict:
    """boundary: areas, each a ring [(lat, lon), ...] or its rings with the holes after the outline. layers: parse()'s result, or None when
    the map was not asked.
    confirmed: {layer key: {"state": "absent" or "present", "by", "date", "note"}}: what a person checked.
    map_meta: answer_meta()'s result, when the map answer is at hand.
    second: what a second source of buildings said (with_second), or None when only the map was asked. No capacity is given then: the map
    often holds none of the homes of the countryside, and a site full of them reads as free land."""
    s = {**DEFAULTS, **{k: v for k, v in (settings or {}).items() if v is not None}}
    other_setback = s["home_setback_m"] if s.get("other_building_setback_m") is None else float(s["other_building_setback_m"])
    confirmed = confirmed or {}
    unknown_keys = set(confirmed) - {k for k, _ in LAYERS}
    if unknown_keys:
        raise SiteCheckError(f"A confirmation names {sorted(unknown_keys)[0]!r}; the topics are: {', '.join(k for k, _ in LAYERS)}.")
    classes = {c.strip().lower() for c in str(s["road_classes"]).replace("|", ",").split(",") if c.strip()}
    if not classes:
        raise SiteCheckError("No road class is named: give at least one (for example primary, secondary), or set the road distance to 0.")
    cell = grid.res ** 2 / 1e6
    inside = np.zeros(grid.shape, bool)
    for area in boundary:
        inside |= constraints.polygon_mask(grid, Feature("polygon", rings_of(area)))
    if not inside.any():
        raise SiteCheckError("The boundary encloses no area on the grid: is it a closed outline?")
    site_km2 = float(inside.sum() * cell)
    layers = layers or {k: [] for k, _ in LAYERS}
    X, Y = grid.mesh()
    half = float(grid.x[-1])
    asked_km2 = (2 * half / 1000.0) ** 2

    def xy(feats):
        pts = [grid.to_xy(*f.coords[0]) for f in feats]
        return np.array([[float(a), float(b)] for a, b in pts]) if pts else np.zeros((0, 2))

    def in_area(feats):                       # those within the area looked at (the boundary and its margin)
        keep = []
        for f in feats:
            pts = f.coords[0] if f.kind == "polygon" else f.coords
            px, py = grid.to_xy(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
            if px.min() <= half and px.max() >= -half and py.min() <= half and py.max() >= -half:      # its extent meets the area
                keep.append(f)
        return keep

    L = {k: in_area(layers.get(k) or []) for k, _ in LAYERS}
    roads_all = L["roads"]
    L["roads"] = [f for f in roads_all if not f.props.get("highway") or str(f.props["highway"]).lower() in classes]
    total_mapped = sum(len(v) for v in L.values()) - sum(1 for f in L["homes"] if f.props.get("source"))      # what the map holds, without the second source
    homes = [f for f in L["homes"] if f.props.get("use", "home") == "home"]
    others = [f for f in L["homes"] if f.props.get("use") == "other"]
    masks = {}

    def near(feats, dist):
        pts = xy(feats)
        return constraints.near_points(grid, pts, dist) if len(pts) and dist > 0 else np.zeros(grid.shape, bool)

    masks["homes"] = near(homes, s["home_setback_m"])
    masks["other_buildings"] = near(others, other_setback)
    all_xy = xy(L["homes"])
    homes_inside = int(sum(1 for a, b in all_xy if grid.inside(a, b) and inside[grid.index(a, b)])) if len(all_xy) else 0
    for key, setback in (("roads", s["road_setback_m"]), ("power_lines", s["line_setback_m"])):
        m = np.zeros(grid.shape, bool)
        for f in L[key]:
            if setback > 0:
                m |= constraints.near_line(grid, f, setback)
        masks[key] = m
    m = np.zeros(grid.shape, bool)
    for f in L["protected"]:
        m |= constraints.polygon_mask(grid, f)
    masks["protected"] = constraints.grow(m, grid.res, s["protected_buffer_m"]) if s["protected_buffer_m"] > 0 and m.any() else m
    steep = (grid.slope_pct > s["slope_max_pct"]) if terrain_known else np.zeros(grid.shape, bool)
    slope_words = f"{s['slope_max_pct']:g} % ({assume.slope_degrees(s['slope_max_pct']):.1f}°)"
    rules = ([("slope", f"Slope above {slope_words}, ruled out at the user's choice", steep)] if s["slope_exclude"] else []) + [
        ("homes", f"Within {s['home_setback_m']:g} m of a mapped home or sensitive building", masks["homes"]),
        ("other_buildings", f"Within {other_setback:g} m of a mapped building that is not a home", masks["other_buildings"]),
        ("roads", f"Within {s['road_setback_m']:g} m of a main road ({', '.join(sorted(classes))})", masks["roads"]),
        ("power_lines", f"Within {s['line_setback_m']:g} m of a power line", masks["power_lines"]),
        ("protected", "Inside a protected area" + (f" or within {s['protected_buffer_m']:g} m of one" if s["protected_buffer_m"] else ""),
         masks["protected"])]
    ruled = np.zeros(grid.shape, bool)
    steps = []
    for key, label, mask in rules:
        own = inside & mask
        new = own & ~ruled
        ruled |= own
        steps.append({"key": key, "rule": label, "alone_km2": round(float(own.sum() * cell), 3),
                      "added_km2": round(float(new.sum() * cell), 3)})        # added: land not already ruled out by a rule above
    excluded_km2 = float(ruled.sum() * cell)                                  # every cell once, however many rules cover it
    left_km2 = site_km2 - excluded_km2
    free = inside & ~ruled
    challenging = {"limit_pct": s["slope_max_pct"], "limit_deg": round(assume.slope_degrees(s["slope_max_pct"]), 1),
                   "known": bool(terrain_known), "excluded": bool(s["slope_exclude"]),
                   "site_km2": round(float((inside & steep).sum() * cell), 3) if terrain_known else None,
                   "of_land_left_km2": round(float((free & steep).sum() * cell), 3) if terrain_known else None}
    # the map as a source: described, not judged
    quality = {"assessed": False, "verdict": "not assessed",
               "indicators": {"things_mapped": total_mapped, "per_km2": round(total_mapped / asked_km2, 3) if asked else None,
                              "area_asked_km2": round(asked_km2, 1), **({k: v for k, v in (map_meta or {}).items() if k != "elements"})},
               "note": "How complete the map is here has not been assessed. That takes a comparison with recent imagery or with an "
                       "independent building and road dataset, which this check does not make. A count says how much the source holds, "
                       "not how much it misses." if not second else
                       f"Of the {second['n']:,} buildings in {second['name']} here, {second['n'] - second['added']:,} are on the map: that is how much of them the map "
                       "holds. Its roads, power lines and protected areas were compared with nothing."} if asked else {"assessed": False, "verdict": "not asked", "indicators": {}, "note": ""}
    # evidence, one line a topic
    lines = []
    for key, topic in LAYERS:
        item = ev.mapped(topic, len(L[key]) if asked or (key == "homes" and second) else None, source, asked or (key == "homes" and bool(second)), key, f"the boundary and {MARGIN_KM:g} km round it")
        if key == "homes" and asked and L[key]:
            item["note"] += f" {len(homes):,} are treated as homes or sensitive buildings and {len(others):,} as other buildings, by the map's own tag."
        if key == "homes" and second:
            item["source"] = f"{source} and {second['name']}" if asked else second["name"]
            item["note"] = (f"Two sources were asked. {source} shows {second['n_map']:,} in the area looked at, {second['name']} {second['n']:,}, of which {second['added']:,} are not on the map." if asked else
                            f"{second['n']:,} stand in {second['name']} for the area looked at. The map was not asked.") + (
                                f" {len(homes):,} are treated as homes or sensitive buildings: a footprint does not say what it is." + (f" {len(others):,} are other buildings by the map's own tag." if others else "")
                                if L[key] else " Neither shows one: that is no proof that nobody lives here." if asked else " It shows none: that is no proof that nobody lives here.")
        if key == "roads" and asked and len(roads_all) != len(L[key]):
            item["note"] += f" {len(roads_all) - len(L[key]):,} mapped roads of other classes are not applied."
        lines.append(ev.with_person(item, confirmed.get(key)))
    lines.append(ev.line("Slope", ev.PRESENT if terrain_known else ev.UNKNOWN, "SRTM terrain heights (30 m)" if terrain_known else "",
                         "the whole boundary" if terrain_known else "not asked", ev.MODERATE if terrain_known else ev.UNASSESSED,
                         (f"{100 * float((inside & steep).sum()) / float(inside.sum()):.0f} % of the land is steeper than {slope_words}: "
                          + ("ruled out, as asked." if s["slope_exclude"] else "marked as challenging ground, not ruled out."))
                         if terrain_known else "No terrain heights were used: the slope is not known.", None, "slope"))
    wind = None
    if gwa_dir:
        wind = _wind(gwa_dir, grid, inside, wind_height_m)
    allowance = start("atlas_allowance")
    lines.append(ev.line("Wind", ev.PRESENT if wind else ev.UNKNOWN, "Global Wind Atlas (a model, not a measurement)" if wind else "",
                         "the whole boundary" if wind else "not asked", ev.LOW if wind else ev.UNASSESSED,
                         (f"{wind['mean_ms']:.1f} m/s at {wind['height_m']:g} m as the atlas models it; a mast may stand {allowance:g} % or more from it."
                          if wind else "No atlas files were given: the wind is not known."), None, "wind"))
    subs = xy(L["substations"])
    centre = np.array([float(X[inside].mean()), float(Y[inside].mean())])
    nearest_sub = float(np.hypot(*(subs - centre).T).min() / 1000.0) if len(subs) else None
    weak = [x["key"] for x in ev.weakest(lines)]
    cap = left_km2 * s["density_mw_km2"]
    spacing = None
    if s.get("rotor_diameter_m") and s.get("turbine_mw"):
        spacing = fit_turbines(grid, free, s["rotor_diameter_m"], s["spacing_downwind_d"], s["spacing_crosswind_d"], s.get("prevailing_deg"))
        spacing.update(turbine_mw=float(s["turbine_mw"]), mw=round(spacing["turbines"] * float(s["turbine_mw"]), 1),
                       density_mw_km2=round(spacing["turbines"] * float(s["turbine_mw"]) / left_km2, 2) if left_km2 > 0 else None)
    common_notes = ["only the rules listed are applied, with the distances shown",
                    "land the map does not show as taken is counted as free: a map that shows nothing is not evidence that nothing is there"]
    if challenging["known"] and not s["slope_exclude"] and challenging["of_land_left_km2"]:
        common_notes.append(f"{challenging['of_land_left_km2']:.1f} km² of the land left is steeper than {slope_words}: counted, and marked as challenging ground")
    if weak:
        common_notes.append(f"not yet known and so not applied: {', '.join(weak)}")
    if spacing:
        way = (f"{s['spacing_downwind_d']:g} rotor diameters along a prevailing wind from {s['prevailing_deg']:g}° and {s['spacing_crosswind_d']:g} across it"
               if s.get("prevailing_deg") is not None else f"{s['spacing_downwind_d']:g} rotor diameters in every direction (no prevailing wind direction given)")
        notes = [f"{spacing['turbines']} turbines of {s['turbine_mw']:g} MW and {s['rotor_diameter_m']:g} m rotor fit at {way}: a count on a regular "
                 "pattern, an assumption until a layout is run"] + common_notes
    else:
        notes = [f"{s['density_mw_km2']:g} MW for each km2 of land left (an assumption for a first look: give a rotor diameter and a rated power "
                 "and the capacity is counted from turbine spacing instead)"] + common_notes
    known = bool(second) or "homes" in confirmed                               # a second source, or a person who has looked
    held = "" if known else ("the buildings were asked of one source only, and it often misses the homes of the countryside" if asked else "nobody was asked where the homes are")
    if str((confirmed.get("homes") or {}).get("state") or "").strip().lower() == "present" and not homes:      # known to be there, and no distance kept from any
        held = "somebody has seen homes here and none of them has a place yet, so no distance is kept from them"
    return {
        "site_km2": round(site_km2, 3), "excluded_km2": round(excluded_km2, 3), "left_km2": round(left_km2, 3),
        "left_share_pct": round(100.0 * left_km2 / site_km2, 1), "steps": steps, "challenging": challenging,
        "capacity": {"mw": None if held else spacing["mw"] if spacing else round(cap, 0), "held_back": held, "basis": "turbine spacing" if spacing else "capacity density",
                     "by_density_mw": round(cap, 0), "density_mw_km2": s["density_mw_km2"], "by_spacing": spacing, "assumptions": notes},
        "counts": {**{k: len(v) for k, v in L.items()}, "homes_sensitive": len(homes), "other_buildings": len(others),
                   "roads_not_applied": len(roads_all) - len(L["roads"])},
        "homes_inside": homes_inside, "second_source": second,
        "nearest_substation_km": None if nearest_sub is None else round(nearest_sub, 1),
        "wind": wind, "evidence": lines, "evidence_counts": ev.counts(lines), "map_quality": quality, "asked": bool(asked),
        "settings": s, "credit": OSM_CREDIT if asked else "", "_inside": inside, "_ruled": ruled, "_layers": L, "_steep": steep,
    }


ROUND_KM = 10.0         # a list of buildings that holds none in the area looked at speaks of it only when some stand on every side, the nearest within this


def speaks_of(points: list, grid: Grid) -> tuple:
    """(whether a list of places, [(lat, lon), ...], can say anything about the area of this grid, how many km from its edge the nearest
    stands). A list made for another place holds none here either, and that is no answer."""
    if not points:
        return False, None
    x, y = grid.to_xy(np.array([p[0] for p in points], dtype=float), np.array([p[1] for p in points], dtype=float))
    x, y, half = np.atleast_1d(x), np.atleast_1d(y), float(grid.x[-1])
    away = float(np.hypot(np.maximum(np.abs(x) - half, 0.0), np.maximum(np.abs(y) - half, 0.0)).min()) / 1000.0
    round_it = x.min() < -half and x.max() > half and y.min() < -half and y.max() > half
    return bool(away == 0.0 or (round_it and away <= ROUND_KM)), away


def with_second(layers: dict | None, points: list, grid: Grid, name: str) -> tuple:
    """(layers with the buildings of a second source, what it said). points: (lat, lon, ...). A building within 30 m of one on the map is the
    same building; the others are taken for homes, because a footprint does not say what it is."""
    from .environment import buildings  # noqa: PLC0415
    layers = {k: list((layers or {}).get(k) or []) for k, _ in LAYERS}
    half = float(grid.x[-1])
    x, y = grid.to_xy(np.array([p[0] for p in points], dtype=float), np.array([p[1] for p in points], dtype=float)) if points else (np.zeros(0), np.zeros(0))
    near = [p for p, a, b in zip(points, np.atleast_1d(x), np.atleast_1d(y)) if abs(a) <= half and abs(b) <= half]
    own = [grid.to_xy(*f.coords[0]) for f in layers["homes"]]
    n_map = sum(1 for a, b in own if abs(a) <= half and abs(b) <= half)
    rows, counts, _ = buildings.merge([(f.coords[0][0], f.coords[0][1], "") for f in layers["homes"]], [(p[0], p[1], "") for p in near], grid.lat0, grid.lon0, half / 1000.0)
    layers["homes"] += [Feature("point", [(r["lat"], r["lon"])], "", {"building": "footprint", "use": "home", "source": name}) for r in rows if r["source"] == "microsoft"]
    return layers, {"name": name, "n": len(near), "n_map": n_map, "added": counts["n_added_from_microsoft"]}


def geojson(boundary: list, layers: dict) -> dict:
    """The boundary and what was found, for a GIS program or the next tool."""
    feats = [{"type": "Feature", "properties": {"layer": "boundary"},
              "geometry": {"type": "Polygon", "coordinates": [[[p[1], p[0]] for p in ring] + ([[ring[0][1], ring[0][0]]] if ring[0] != ring[-1] else []) for ring in rings_of(area)]}}
             for area in boundary]
    for key, fs in (layers or {}).items():
        for f in fs:
            if f.kind == "point":
                g = {"type": "Point", "coordinates": [f.coords[0][1], f.coords[0][0]]}
            elif f.kind == "line":
                g = {"type": "LineString", "coordinates": [[p[1], p[0]] for p in f.coords]}
            else:
                g = {"type": "Polygon", "coordinates": [[[p[1], p[0]] for p in ring] for ring in f.coords]}
            feats.append({"type": "Feature", "properties": {"layer": key, "name": f.name, **f.props}, "geometry": g})
    return {"type": "FeatureCollection", "features": feats}


def draw(path, grid: Grid, res: dict, boundary: list, title: str = "Site check") -> None:
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    from matplotlib.colors import ListedColormap  # noqa: PLC0415
    fig, ax = plt.subplots(figsize=(8.4, 7.6), dpi=110)
    ext = [grid.x[0] / 1000, grid.x[-1] / 1000, grid.y[0] / 1000, grid.y[-1] / 1000]
    show = np.where(res["_inside"], np.where(res["_ruled"], 1.0, 2.0), np.nan)
    ax.imshow(show, origin="lower", extent=ext, cmap=ListedColormap(["#e7c9a0", "#a8d5a2"]), vmin=1, vmax=2, interpolation="nearest")
    L = res["_layers"]
    steep = res.get("_steep")
    if steep is not None and steep.any() and not res["challenging"]["excluded"]:
        ax.contourf(np.linspace(ext[0], ext[1], steep.shape[1]), np.linspace(ext[2], ext[3], steep.shape[0]),
                    (steep & res["_inside"] & ~res["_ruled"]).astype(float), levels=[0.5, 1.5], colors="none", hatches=["...."])
    for f in L["protected"]:
        px, py = grid.to_xy(np.array([p[0] for p in f.coords[0]]), np.array([p[1] for p in f.coords[0]]))
        ax.fill(px / 1000, py / 1000, facecolor="none", edgecolor="#2b7a4b", hatch="///", lw=1)
    for key, colour, lw in (("roads", "#555555", 1.2), ("power_lines", "#b0413e", 1.2)):
        for f in L[key]:
            px, py = grid.to_xy(np.array([p[0] for p in f.coords]), np.array([p[1] for p in f.coords]))
            ax.plot(px / 1000, py / 1000, color=colour, lw=lw, ls="-" if key == "roads" else "--")
    for key, marker, colour, size in (("homes", "s", "#1f5fbf", 7), ("substations", "^", "#b0413e", 46)):
        if L[key]:
            px, py = grid.to_xy(np.array([f.coords[0][0] for f in L[key]]), np.array([f.coords[0][1] for f in L[key]]))
            ax.scatter(px / 1000, py / 1000, s=size, marker=marker, color=colour, zorder=4)
    for ring in (r for area in boundary for r in rings_of(area)):
        px, py = grid.to_xy(np.array([p[0] for p in ring] + [ring[0][0]]), np.array([p[1] for p in ring] + [ring[0][1]]))
        ax.plot(px / 1000, py / 1000, color="#111", lw=1.8)
    handles = [plt.Rectangle((0, 0), 1, 1, color="#a8d5a2"), plt.Rectangle((0, 0), 1, 1, color="#e7c9a0"),
               plt.Line2D([], [], color="#111", lw=1.8), plt.Line2D([], [], color="#555", lw=1.2),
               plt.Line2D([], [], color="#b0413e", lw=1.2, ls="--"), plt.Line2D([], [], color="#1f5fbf", marker="s", ls=""),
               plt.Line2D([], [], color="#b0413e", marker="^", ls=""), plt.Rectangle((0, 0), 1, 1, fc="none", ec="#2b7a4b", hatch="///"),
               plt.Rectangle((0, 0), 1, 1, fc="#a8d5a2", ec="#444", hatch="....")]
    ax.legend(handles, ["Land left by the rules", "Ruled out", "Boundary", "Main road", "Power line", "Mapped building", "Substation",
                        "Protected area", "Challenging ground (steep), counted"], loc="upper left", fontsize=7.5, framealpha=0.9)
    ax.set_xlim(ext[0], ext[1])
    ax.set_ylim(ext[2], ext[3])
    ax.set_aspect("equal")
    ax.set_xlabel("km east of the centre of the boundary")
    ax.set_ylabel("km north of the centre of the boundary")
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
    foot = "\n".join(textwrap.wrap(MAP_FOOT + " " + (res.get("credit") or ""), 175))
    fig.text(0.01, 0.01, foot, fontsize=6.5, color="#555")
    fig.tight_layout(rect=(0, 0.02 * (1 + foot.count("\n")), 1, 1))
    fig.savefig(path)
    plt.close(fig)
