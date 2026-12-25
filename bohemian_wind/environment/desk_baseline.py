"""A desk baseline from open data: what OpenStreetMap holds round a project area, put into the categories of the site
baseline (environment.baseline) and written as a file by its rules, with the source and the date of every feature.

What it is. The first of the two stages of a baseline: made from a desk, before anybody has been to the site. It says what
volunteers have mapped, never what is there. Three rules follow from that:

- A building from open data is not a home until somebody says so. It is kept as "Building, use not known": as far away as
  a home, and a possible home in the noise and shadow flicker screening, but never counted as a home.
- A kind of feature that was asked for and is not in the answer is "none mapped", never "none".
- A kind of feature nobody asked for stays "unknown". Nests and roosts, corridors, buffer zones round protected places and
  viewpoints are not asked for here: they come from their authorities and from named experts.

What is asked for (KINDS): buildings, settlements, schools, clinics, places of worship, lodges and camps, roads by class,
tracks, railways, power lines, substations, towers, pipelines, rivers, streams and drainage lines, lakes and dams, wetlands,
protected areas, heritage sites, cemeteries, airfields, military areas and quarries. The question goes to a public server of
OpenStreetMap (Overpass) when the user asks for it, and carries the corners of the area looked at and nothing else.

The study area is the project area and 2 km round it, or as far as the user sets. A feature beyond it is kept when its own
distance still reaches the project area. Airfields are looked for within 30 km and protected areas within 20 km: nobody can
say from a desk what distance they ask for, so they stay in the baseline, take no land, and are named among the open points.

[COMPLIANCE] Map data (c) OpenStreetMap contributors, under the Open Database Licence (ODbL): the credit goes into the file,
the map and every report made from it. A desk baseline is a screening record. It is not an environmental impact assessment,
and it does not say that anything the law asks for has been done.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

from . import baseline as bl

OSM_NAME = "OpenStreetMap"
NOT_KNOWN = "; whether anybody lives in it is not known"
INVENTED = "an invented map, for the demonstration"             # the answer that comes with Demo Ridge: nothing in it is real
MS_NAME = "Microsoft building footprints"                         # buildings the project fetched before (environment.buildings), where OpenStreetMap has none
OWN_NAME = "the homes file of the project"
ZONES_NAME = "the zones file of the project"
CREDIT = "Map data (c) OpenStreetMap contributors, Open Database Licence (ODbL) 1.0, https://www.openstreetmap.org/copyright"
FORMAT = "bohemian-wind-desk-baseline/1"
FAR_KM = {"airfields": 30.0, "protected areas": 20.0}      # looked for this far out, to be asked about: their distances are not known from here, and can be counted in kilometres
DOT_M = 50.0                 # a place mapped only as a point where the category is an area: drawn this far round it
STRIP_M = 5.0                # a dam or a wall mapped as a line: drawn this far each side of it
OLD_YEARS = 3                # a source older than this is said to be old


class DeskError(bl.BaselineError):
    pass


# ---------- the question ----------

# the kinds asked for: (what it is called, the filters, the categories whose whole kind is asked for)
KINDS = (
    ("buildings", ('nwr["building"]["building"!="no"]',), ("building_unknown",)),
    ("settlements", ('nwr["place"~"^(city|town|village|hamlet|isolated_dwelling|suburb|neighbourhood|farm)$"]', 'nwr["landuse"="residential"]'), ("settlement",)),
    ("schools", ('nwr["amenity"~"^(school|kindergarten|college|university)$"]',), ("school",)),
    ("clinics", ('nwr["amenity"~"^(hospital|clinic|doctors|health_post)$"]', 'nwr["healthcare"]'), ("health",)),
    ("places of worship", ('nwr["amenity"="place_of_worship"]',), ("worship",)),
    ("lodges and camps", ('nwr["tourism"~"^(hotel|motel|guest_house|hostel|chalet|apartment|camp_site|caravan_site|alpine_hut|wilderness_hut)$"]',), ("lodge",)),
    ("roads and tracks", ('way["highway"~"^((motorway|trunk|primary|secondary|tertiary)(_link)?|unclassified|residential|living_street|road|service|track)$"]',),
     ("highway", "main_road", "minor_road", "track")),
    ("railways", ('way["railway"~"^(rail|light_rail|narrow_gauge|tram|preserved|construction|disused)$"]',), ("railway",)),
    ("power lines", ('way["power"~"^(line|minor_line)$"]',), ("transmission_line", "distribution_line")),
    ("substations", ('nwr["power"~"^(substation|sub_station)$"]',), ("substation",)),
    ("towers", ('nwr["man_made"~"^(tower|mast|communications_tower|antenna)$"]',), ("tower",)),
    ("pipelines", ('way["man_made"="pipeline"]',), ("water_pipeline", "fuel_pipeline")),
    ("rivers, streams and drainage lines", ('way["waterway"~"^(river|stream|tidal_channel|wadi|drain|ditch|canal)$"]', 'nwr["waterway"="riverbank"]'),
     ("river", "stream", "drainage", "canal")),
    ("lakes and dams", ('nwr["natural"="water"]', 'nwr["landuse"~"^(reservoir|basin)$"]', 'nwr["waterway"~"^(dam|weir)$"]'), ("water_body",)),
    ("wetlands", ('nwr["natural"="wetland"]',), ("wetland",)),
    ("protected areas", ('nwr["boundary"~"^(protected_area|national_park)$"]', 'nwr["leisure"="nature_reserve"]'), ("protected_area",)),
    ("heritage sites", ('nwr["historic"]["historic"!="no"]', 'nwr["heritage"]["heritage"!="no"]'), ("heritage",)),
    ("cemeteries", ('nwr["landuse"="cemetery"]', 'nwr["amenity"="grave_yard"]'), ("cemetery",)),
    ("airfields", ('nwr["aeroway"~"^(aerodrome|airstrip|runway|helipad|heliport)$"]',), ("airfield",)),
    ("military areas", ('nwr["landuse"="military"]', 'nwr["military"]["military"!="no"]'), ("military",)),
    ("quarries", ('nwr["landuse"="quarry"]',), ("quarry",)),
)
ASKED = tuple(k for _, _, cats in KINDS for k in cats)
# an area that holds the whole site has no line near it, and a question about the corners does not find it: asked apart
ROUND_THE_SITE = ('["boundary"~"^(protected_area|national_park)$"]', '["leisure"="nature_reserve"]', '["landuse"="military"]')


def box_of(b: bl.Baseline, km: float) -> tuple:
    """(south, west, north, east) of the project area and km round it."""
    pts = np.array([q for poly in b.project_area for q in poly[0]])
    x, y = b.xy(pts[:, 0], pts[:, 1])
    lat, lon = b.latlon(np.array([x.min() - km * 1000.0, x.max() + km * 1000.0]), np.array([y.min() - km * 1000.0, y.max() + km * 1000.0]))
    return float(lat[0]), float(lon[0]), float(lat[1]), float(lon[1])


def margin_km(kind: str, cats: tuple, study_km: float, overrides: dict | None, tip_m: float, rotor_m: float) -> float:
    """How far out a kind is asked for: the study area, the distance kept round it where that is larger, or the reach of FAR_KM."""
    far = max([bl.buffer_of(bl.Item("point", "", "point", [], c, ""), overrides, tip_m, rotor_m)[0] for c in cats] + [0.0]) / 1000.0
    return max(study_km, far, FAR_KM.get(kind, 0.0))


def question(b: bl.Baseline, study_km: float = bl.STUDY_KM, overrides: dict | None = None, tip_m: float = 200.0, rotor_m: float = 160.0) -> str:
    """What is sent to the server: the filters above for boxes round the project area. Nothing else is in it."""
    def boxed(filters: tuple, km: float) -> str:
        return "".join(f"{f}({','.join(f'{v:.6f}' for v in box_of(b, km))});" for f in filters)
    homes = boxed(KINDS[0][1], margin_km("buildings", KINDS[0][2], study_km, overrides, tip_m, rotor_m))
    rest = "".join(boxed(f, margin_km(k, c, study_km, overrides, tip_m, rotor_m)) for k, f, c in KINDS[1:])
    return f"[out:json][timeout:{seconds(b, study_km)}];({homes});out meta center qt;({rest});out meta geom qt;"


def seconds(b: bl.Baseline, study_km: float) -> int:
    """How long a server may work on the question. A small site needs a few seconds, and a server with little room takes a
    question that asks for less time sooner."""
    s, w, n, e = box_of(b, study_km)
    x, y = b.xy(np.array([s, n]), np.array([w, e]))
    return 60 if max(x[1] - x[0], y[1] - y[0]) < 30_000.0 else 180


WAITS_S = (10.0, 30.0, 60.0)      # every public server has no room now: the seconds to wait before each further round, longer each time


def question_round(b: bl.Baseline) -> str:
    """The second, small question: the protected and military areas in which the middle of the site lies."""
    s, w, n, e = box_of(b, 0.0)
    asks = "".join(f"way(pivot.a){f};rel(pivot.a){f};" for f in ROUND_THE_SITE)
    return f"[out:json][timeout:60];is_in({(s + n) / 2:.6f},{(w + e) / 2:.6f})->.a;({asks});out meta geom qt;"


def fetch(b: bl.Baseline, study_km: float = bl.STUDY_KM, overrides: dict | None = None, tip_m: float = 200.0, rotor_m: float = 160.0, log=print, check=None) -> dict:
    """The answer of the first public server that gives one, to both questions. Needs the internet. check: raises when the user has stopped it."""
    from ..sitecheck import SiteCheckError, ask  # noqa: PLC0415
    try:
        obj = ask(question(b, study_km, overrides, tip_m, rotor_m), timeout=seconds(b, study_km) + 15.0, log=log, check=check, again=WAITS_S)
    except SiteCheckError as e:
        what = "Its public servers are busy at times: ask again in a few minutes." if e.busy else "Look at this computer's connection to the internet, and ask again."
        raise DeskError(f"{e} {what} Nothing in the project has changed.") from e
    try:
        more = ask(question_round(b), timeout=60.0, log=log, check=check)
        obj["elements"] = list(obj.get("elements") or []) + list(more.get("elements") or [])
        obj["_round"] = True
    except SiteCheckError:
        obj["_round"] = False
        log("  whether the whole site lies inside a protected or military area could not be asked")
    obj["_asked_at"] = f"{_dt.datetime.now():%Y-%m-%d %H:%M}"
    return obj


# ---------- from the map's words to the categories ----------

HOMES = {"house", "detached", "semidetached_house", "residential", "apartments", "bungalow", "hut", "cabin", "farm", "terrace", "dormitory", "static_caravan", "ger",
         "stilt_house", "village", "homestead"}
WORK = {"industrial", "commercial", "retail", "office", "manufacture", "supermarket", "kiosk", "public", "civic", "government", "fire_station", "train_station", "hangar"}
FARM = {"cowshed", "stable", "sty", "silo", "barn", "farm_auxiliary", "greenhouse", "slurry_tank", "livestock"}
STORES = {"warehouse", "shed", "garage", "garages", "storage_tank", "service", "roof", "carport", "transformer_tower", "toilets", "water_tower", "bunker", "digester"}
SCHOOLS = {"school", "kindergarten", "college", "university"}
CLINICS = {"hospital", "clinic", "doctors", "health_post"}
WORSHIP = {"church", "cathedral", "chapel", "mosque", "temple", "shrine", "synagogue", "monastery", "religious", "kingdom_hall", "presbytery"}
FUEL = {"oil", "gas", "fuel", "petroleum", "natural_gas", "cng", "lpg", "crude", "crude_oil", "gasoline", "diesel", "hydrocarbons"}
WATER = {"water", "sewage", "wastewater", "rainwater", "hot_water", "steam", "heat", "irrigation"}
UNPAVED = {"unpaved", "gravel", "dirt", "earth", "ground", "sand", "compacted", "fine_gravel", "mud", "grass", "pebblestone"}


def _volts(t: dict) -> float | None:
    vals = [float(v) for v in re.findall(r"\d+(?:\.\d+)?", str(t.get("voltage") or ""))]
    return max(vals) if vals else None


def _building(t: dict) -> tuple:
    kind = str(t.get("building") or "").lower()
    said = f"the map calls it {kind.replace('_', ' ')}" if kind not in ("yes", "") else "the map only says that it is a building"
    if kind in ("ruins", "collapsed", "ruin") or t.get("ruins") == "yes" or t.get("abandoned") == "yes":
        return "ruin", said
    if kind in SCHOOLS:
        return "school", said
    if kind in CLINICS:
        return "health", said
    if kind in WORSHIP:
        return "worship", said
    if kind == "hotel":
        return "lodge", said
    if kind in WORK:
        return "workplace", said
    if kind in FARM:
        return "farm_structure", said
    if kind in STORES:
        return "building", said
    return "building_unknown", said + NOT_KNOWN


def categorise(t: dict) -> list:
    """[(category, what the map says)] of one thing on the map: the first is what it is taken for. A second one is given
    where the map also calls it a heritage site."""
    out = []
    amenity, highway, power, waterway, man = (str(t.get(k) or "").lower() for k in ("amenity", "highway", "power", "waterway", "man_made"))
    titles = " ".join(str(t.get(k) or "") for k in ("protection_title", "designation", "name", "name:en")).lower()
    if t.get("landuse") == "military" or (t.get("military") and t.get("military") != "no"):
        out.append(("military", str(t.get("military") or "military land").replace("_", " ")))
    elif t.get("aeroway"):
        out.append(("airfield", str(t["aeroway"]).replace("_", " ")))
    elif t.get("boundary") in ("protected_area", "national_park") or t.get("leisure") == "nature_reserve":
        what = str(t.get("protection_title") or t.get("designation") or t.get("boundary") or t.get("leisure")).replace("_", " ")
        key = "outer_zone" if re.search(r"buffer zone|protection zone|transition zone", titles) else "wildlife_corridor" if re.search(r"corridor|dispersal", titles) else "protected_area"
        out.append((key, what + (f", class {t['protect_class']}" if t.get("protect_class") else "")))
    elif t.get("landuse") == "cemetery" or amenity == "grave_yard":
        out.append(("cemetery", "cemetery"))
    elif amenity in SCHOOLS:
        out.append(("school", amenity))
    elif amenity in CLINICS or t.get("healthcare"):
        out.append(("health", amenity if amenity in CLINICS else str(t["healthcare"]).replace("_", " ")))
    elif amenity == "place_of_worship":
        out.append(("worship", str(t.get("religion") or "place of worship")))
    elif str(t.get("tourism") or "") in ("hotel", "motel", "guest_house", "hostel", "chalet", "apartment", "camp_site", "caravan_site", "alpine_hut", "wilderness_hut"):
        out.append(("lodge", str(t["tourism"]).replace("_", " ")))
    elif power in ("substation", "sub_station"):
        v = _volts(t)
        out.append(("substation", f"substation{f', {v / 1000:g} kV' if v else ''}"))
    elif power in ("line", "minor_line"):
        v = _volts(t)
        high = v >= 66000 if v else power == "line"
        out.append(("transmission_line" if high else "distribution_line", f"{v / 1000:g} kV" if v else f"voltage not mapped, taken as {'66 kV or more' if high else 'below 66 kV'}"))
    elif man in ("tower", "mast", "communications_tower", "antenna"):
        out.append(("tower", " ".join(str(v).replace("_", " ") for v in (t.get("tower:type"), man) if v)))
    elif man == "pipeline":
        sub = str(t.get("substance") or t.get("type") or "").lower()
        key = "water_pipeline" if sub in WATER else "fuel_pipeline"
        out.append((key, sub.replace("_", " ") if sub in WATER | FUEL else "what it carries is not mapped, taken as oil or gas"))
    elif t.get("landuse") == "quarry":
        out.append(("quarry", str(t.get("resource") or "quarry")))
    elif highway:
        base = highway.replace("_link", "")
        surface = str(t.get("surface") or "").lower()
        said = f"{base} road" if base not in ("track", "road") else base
        said += f", {surface.replace('_', ' ')}" if surface else ", surface not mapped"
        if base in ("motorway", "trunk"):
            out.append(("highway", said))
        elif base in ("track", "service"):
            out.append(("track", said))
        elif base in ("primary", "secondary"):
            out.append(("minor_road" if surface in UNPAVED else "main_road", said))
        else:
            out.append(("main_road" if surface and surface not in UNPAVED else "minor_road", said))
    elif t.get("railway"):
        out.append(("railway", str(t["railway"]).replace("_", " ")))
    elif waterway in ("dam", "weir"):
        out.append(("water_body", waterway))
    elif waterway:
        dry = t.get("intermittent") == "yes" or t.get("seasonal") not in (None, "no")
        key = {"river": "stream" if dry else "river", "riverbank": "river", "stream": "stream", "wadi": "stream", "tidal_channel": "stream", "canal": "canal"}.get(waterway, "drainage")
        out.append((key, waterway.replace("_", " ") + (", not flowing all year" if dry else "")))
    elif t.get("natural") == "wetland":
        out.append(("wetland", str(t.get("wetland") or "wetland").replace("_", " ")))
    elif t.get("natural") == "water" or t.get("landuse") in ("reservoir", "basin"):
        kind = str(t.get("water") or t.get("landuse") or "water").replace("_", " ")
        out.append(("river" if kind == "river" else "water_body", kind))
    elif t.get("building") and t.get("building") != "no":
        out.append(_building(t))
    elif t.get("place") or t.get("landuse") == "residential":
        out.append(("settlement", str(t.get("place") or "residential area").replace("_", " ")))
    old = str(t.get("historic") or "").lower()
    if (old and old != "no") or (t.get("heritage") and t.get("heritage") != "no"):
        out.append(("heritage", (old or "listed heritage").replace("_", " ")))
    return out


def _date(e: dict) -> str:
    """When the feature was drawn from: the date of its picture or survey where the mapper gave one, else its last edit."""
    t = e.get("tags") or {}
    for k in ("source:date", "survey:date", "imagery:date", "source_date"):
        d = bl._date(str(t.get(k) or "").split(";")[0].split("..")[-1].strip())      # noqa: SLF001
        if d:
            return d
    return str(e.get("timestamp") or "")[:10]


# ---------- from the map's shapes to the baseline's ----------

def _line(geom) -> list:
    return [(float(p["lat"]), float(p["lon"])) for p in geom or [] if p and "lat" in p]


def join_rings(lines: list) -> list:
    """Closed rings from the ways of an outline, which may come in any order and direction. Pieces that do not close are left out."""
    left = [list(q) for q in lines if len(q) >= 2]
    rings = []
    while left:
        ring = left.pop(0)
        grown = True
        while ring[0] != ring[-1] and grown:
            grown = False
            for i, q in enumerate(left):
                if q[0] == ring[-1]:
                    ring += q[1:]
                elif q[-1] == ring[-1]:
                    ring += q[::-1][1:]
                elif q[-1] == ring[0]:
                    ring = q[:-1] + ring
                elif q[0] == ring[0]:
                    ring = q[::-1][:-1] + ring
                else:
                    continue
                left.pop(i)
                grown = True
                break
        if ring[0] == ring[-1] and len(ring) >= 4:
            rings.append(ring)
    return rings


def _shapes(e: dict) -> list:
    """[(kind, coordinates)] of one element: a point, a line, or areas with their holes."""
    if e.get("type") == "node":
        return [("point", [(float(e["lat"]), float(e["lon"]))])] if "lat" in e else []
    if e.get("type") == "way":
        g = _line(e.get("geometry"))
        if len(g) >= 4 and g[0] == g[-1]:
            return [("polygon", [g])]
        if len(g) >= 2:
            return [("line", g)]
    if e.get("type") == "relation" and e.get("members"):
        ways = [m for m in e["members"] if m.get("type") == "way"]
        outer = join_rings([_line(m.get("geometry")) for m in ways if m.get("role") in ("outer", "", None)])
        inner = join_rings([_line(m.get("geometry")) for m in ways if m.get("role") == "inner"])
        if outer:
            polys = [[r] for r in outer]
            for h in inner:
                home = next((p for p in polys if _holds(p[0], h[0])), None)
                if home is not None:
                    home.append(h)
            return [("polygon", p) for p in polys]
        return [("line", g) for g in (_line(m.get("geometry")) for m in ways) if len(g) >= 2]      # an outline that does not close: its lines are kept
    c = e.get("center")
    return [("point", [(float(c["lat"]), float(c["lon"]))])] if c else []


def _holds(ring: list, pt: tuple) -> bool:
    r = np.array(ring, dtype=float)
    return bool(bl._in_poly(np.array([pt[1]]), np.array([pt[0]]), [r[:, ::-1]])[0])      # noqa: SLF001


def _round(b: bl.Baseline, lat: float, lon: float, r: float, corners: int = 16) -> list:
    x, y = (float(v) for v in b.xy(lat, lon))
    a = np.linspace(0.0, -2.0 * math.pi, corners + 1)
    la, lo = b.latlon(x + r * np.cos(a), y + r * np.sin(a))
    ring = [(float(p), float(q)) for p, q in zip(la, lo)]
    ring[-1] = ring[0]
    return [ring]


def _middle(pts: list) -> tuple:
    return float(np.mean([p[0] for p in pts])), float(np.mean([p[1] for p in pts]))


def _fit(b: bl.Baseline, key: str, kind: str, coords: list) -> tuple:
    """(kind, coordinates, a word on how it was drawn) in a shape the category allows and the check takes; (None, ..) to leave out."""
    allowed = bl.BY_KEY[key].kinds
    note = ""
    if kind == "polygon":
        xy = np.column_stack(b.xy(*np.array(coords[0]).T))
        if len({tuple(p) for p in coords[0]}) < 3 or abs(bl.gis._signed_area(xy)) < 1.0:      # noqa: SLF001
            kind, coords = "point", [coords[0][0]]
        elif "A" not in allowed:
            kind, coords = ("line", coords[0]) if "L" in allowed else ("point", [_middle(coords[0][:-1])])
        else:
            bad = [k for k, r in enumerate(coords) if bl._self_crossing(np.column_stack(b.xy(*np.array(r).T)))]      # noqa: SLF001
            if 0 in bad:                                        # an outline that crosses itself: the shape that holds all of it
                hull = bl._convex_hull(xy)                      # noqa: SLF001
                la, lo = b.latlon(hull[:, 0], hull[:, 1])
                ring = [(float(p), float(q)) for p, q in zip(la, lo)]
                coords, note = [ring + ring[:1]], "its outline on the map crosses itself: the shape round all of it is used"
            elif bad:
                coords = [r for k, r in enumerate(coords) if k not in bad]
            return "polygon", coords, note
    if kind == "line":
        xy = np.column_stack(b.xy(*np.array(coords).T))
        if float(np.hypot(*np.diff(xy, axis=0).T).sum()) < 1.0:
            kind, coords = "point", [coords[0]]
        elif "L" in allowed:
            return "line", coords, note
        elif "A" in allowed:
            tmp = bl.Baseline(path=Path("x"), origin=b.origin, items=[bl.Item("line", "", "line", coords, "canal", "", buffer_file=STRIP_M)])
            polys = bl.area_polygons(tmp, None, 0.0, 0.0, res=2.0)
            if polys:
                return "polygon", [polys[0][0]], f"mapped as a line: drawn {STRIP_M:g} m each side of it"
            kind, coords = "point", [_middle(coords)]
        else:
            kind, coords = "point", [_middle(coords)]
    if "P" in allowed:
        return "point", coords[:1], note
    if "A" in allowed:
        return "polygon", _round(b, *coords[0], DOT_M), f"only a point is mapped: drawn {DOT_M:g} m round it, its true outline is not known"
    return None, [], ""


# ---------- how far a feature is from the project area ----------

def _segments(rings: list) -> tuple:
    a = np.vstack([r[:-1] if len(r) > 1 else r for r in rings])
    c = np.vstack([r[1:] if len(r) > 1 else r for r in rings])
    return a, c


def _points_to_segments(P: np.ndarray, a: np.ndarray, c: np.ndarray) -> float:
    """The least distance from any of the points to any of the segments."""
    best = np.inf
    d = c - a
    L2 = np.maximum((d ** 2).sum(axis=1), 1e-12)
    step = max(1, int(2_000_000 // max(len(a), 1)))
    for i in range(0, len(P), step):
        q = P[i:i + step]
        t = np.clip(((q[:, None, 0] - a[None, :, 0]) * d[None, :, 0] + (q[:, None, 1] - a[None, :, 1]) * d[None, :, 1]) / L2[None, :], 0.0, 1.0)
        dx = q[:, None, 0] - (a[None, :, 0] + t * d[None, :, 0])
        dy = q[:, None, 1] - (a[None, :, 1] + t * d[None, :, 1])
        best = min(best, float(np.sqrt((dx * dx + dy * dy).min())))
    return best


def _cross(a: np.ndarray, c: np.ndarray, p: np.ndarray, q: np.ndarray) -> bool:
    """Whether any segment a-c crosses any segment p-q."""
    for i in range(len(p)):
        r, s = c - a, q[i] - p[i]
        den = r[:, 0] * s[1] - r[:, 1] * s[0]
        w = p[i] - a
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (w[:, 0] * s[1] - w[:, 1] * s[0]) / den
            u = (w[:, 0] * r[:, 1] - w[:, 1] * r[:, 0]) / den
        if bool(((np.abs(den) > 1e-12) & (t >= 0) & (t <= 1) & (u >= 0) & (u <= 1)).any()):
            return True
    return False


def gap_m(it: bl.Item, polys_xy: list, to_xy) -> float:
    """The distance from a feature to the nearest of some areas, 0 where they touch: exact, between the lines themselves."""
    rings = [np.column_stack(to_xy(*np.array(r, dtype=float).T)) for r in (it.coords if it.kind == "polygon" else [it.coords])]
    P = np.vstack(rings)
    best = np.inf
    for poly in polys_xy:
        if bl._in_poly(P[:, 0], P[:, 1], poly).any():            # noqa: SLF001
            return 0.0
        edge = np.vstack(poly)
        if it.kind == "polygon" and bl._in_poly(edge[:, 0], edge[:, 1], rings).any():      # noqa: SLF001
            return 0.0
        a, c = _segments(poly)
        if len(P) > 1:
            fa, fc = _segments(rings)
            near = (np.minimum(fa, fc) <= edge.max(axis=0)).all(axis=1) & (np.maximum(fa, fc) >= edge.min(axis=0)).all(axis=1)
            if near.any() and _cross(fa[near], fc[near], a, c):
                return 0.0
            best = min(best, _points_to_segments(edge, fa, fc))
        best = min(best, _points_to_segments(P, a, c))
    return best


def areas_xy(polys: list, to_xy) -> list:
    return [[np.column_stack(to_xy(*np.array(r, dtype=float).T)) for r in p] for p in polys]


# ---------- the baseline ----------

def from_boundary(polys: list, ids: list | None = None, source: str = "") -> bl.Baseline:
    """A baseline that holds a project area and nothing else yet. polys: lists of rings of (lat, lon)."""
    clean = []
    for p in polys:
        rings = [[(float(a), float(c)) for a, c in r] for r in p if len(r) >= 3]
        rings = [r if r[0] == r[-1] else [*r, r[0]] for r in rings]
        if rings:
            clean.append(rings)
    if not clean:
        raise DeskError("The project area has no outline: give a file with at least one polygon.")
    pts = np.array([q for p in clean for q in p[0]])
    b = bl.Baseline(path=Path("baseline.zip"), project_area=clean, origin=(float(pts[:, 0].mean()), float(pts[:, 1].mean())), study_made=True)
    ids = ids or [f"PA{i}" for i in range(1, len(clean) + 1)]
    b.areas = [{"id": str(i or f"PA{k}"), "name": "", "source": source, "notes": "", "date": "", "tenure": "", "agree": "", "asked": ""} for k, i in enumerate(ids, 1)]
    for k, p in enumerate(clean, 1):
        if not bl._check_polygon(b, p, "ProjectArea", f"outline {k}"):      # noqa: SLF001
            raise DeskError("The project area cannot be used: " + b.issues[-1]["text"])
    return b


def make(area: bl.Baseline, answer: dict, study_km: float = bl.STUDY_KM, overrides: dict | None = None, tip_m: float = 200.0, rotor_m: float = 160.0,
         code: str = "PROJECT", date: _dt.date | None = None) -> bl.Baseline:
    """The desk baseline of a project area from an answer of OpenStreetMap (as fetch gives it, or stored). The same answer
    gives the same baseline, feature by feature. area: a baseline whose project area is used (from_boundary)."""
    if not isinstance(answer, dict) or not isinstance(answer.get("elements"), list):
        raise DeskError("The map answer is not one of OpenStreetMap's (Overpass JSON).")
    if not 0.2 <= float(study_km) <= 20.0:
        raise DeskError("The study area reaches 0.2 to 20 km round the project area.")
    b = bl.Baseline(path=Path("desk.zip"), project_area=area.project_area, areas=[dict(r) for r in area.areas], origin=area.origin)
    b.study_area = bl._study_hull(b, float(study_km))          # noqa: SLF001
    polys = areas_xy(b.project_area, b.xy)
    name = INVENTED if answer.get("_invented") else OSM_NAME
    best: dict = {}
    for e in answer["elements"]:                               # an element can come twice: with its middle only, and with its shape
        k = (str(e.get("type")), int(e.get("id") or 0))
        if k not in best or (("geometry" in e or "members" in e) and not ("geometry" in best[k] or "members" in best[k])):
            best[k] = e
    beyond, to_ask, no_shape = [], [], 0
    far = {c: FAR_KM[k] for k, _, cats in KINDS if k in FAR_KM for c in cats}
    for (typ, num), e in sorted(best.items()):
        t = e.get("tags") or {}
        for n, (key, what) in enumerate(categorise(t)):
            shapes = _shapes(e)
            if key == "building_unknown" or key in ("building", "farm_structure", "ruin", "workplace"):       # a building stands as its middle
                shapes = [("point", [_middle(c[0][:-1] if k == "polygon" else c)]) for k, c in shapes[:1]]
            if not shapes:
                no_shape += 1
                continue
            for part, (kind, coords) in enumerate(shapes):
                kind, coords, drawn = _fit(b, key, kind, coords)
                if kind is None:
                    continue
                c = bl.BY_KEY[key]
                fid = f"{typ[0]}{num}" + (f"-{key}" if n else "") + (f"-{part}" if part else "")
                it = bl.Item(role=kind, layer="", kind=kind, coords=coords, category=key, id=fid, source="Public data", given=name,
                             nobuild=c.nobuild, receptor=c.receptor, name=str(t.get("name") or t.get("name:en") or t.get("ref") or "")[:80], date=_date(e),
                             notes="; ".join(x for x in (what, drawn) if x)[:200], status="Not visited")
                gap = gap_m(it, polys, b.xy)
                reach = bl.buffer_of(it, overrides, tip_m, rotor_m)[0]
                if gap > float(study_km) * 1000.0:
                    row = {"id": fid, "name": it.name, "category": key, "km": round(gap / 1000.0, 2), "distance_m": reach}
                    if gap > reach:
                        if gap > far.get(key, 0.0) * 1000.0:
                            continue
                        to_ask.append(row)                 # it takes no land here; its authority is asked about it
                    else:
                        beyond.append(row)
                b.items.append(it)
    _one_receptor_each(b)
    asked_at = str(answer.get("_asked_at") or "")
    b.about = {"format": FORMAT, "stage": "desk", "source": name, "credit": CREDIT if name == OSM_NAME else "", "server": str(answer.get("_server") or ""), "asked_at": asked_at,
               "data_as_of": str((answer.get("osm3s") or {}).get("timestamp_osm_base") or ""), "study_km": float(study_km), "asked": list(ASKED),
               "kinds": [k for k, _, _ in KINDS], "round_asked": bool(answer.get("_round", True)), "far_km": dict(FAR_KM), "beyond": beyond,
               "to_ask": to_ask, "without_a_shape": no_shape}
    day = date or (_dt.date.fromisoformat(asked_at[:10]) if re.match(r"\d{4}-\d{2}-\d{2}", asked_at) else _dt.date.today())
    b.path = Path(f"{day:%Y%m%d}_{re.sub(r'[^A-Za-z0-9-]', '', code) or 'PROJECT'}_Baseline1A_Rev01.zip")
    b.name = bl.parse_name(b.path.name) or {}
    return b


def join_homes(b: bl.Baseline, rows: list, marks: list = ()) -> dict:
    """Takes into a baseline that is begun in the program what the project knew of homes before: the homes of its own file, and
    the buildings it fetched from open data. Inside the study area the baseline stands for all of them from then on, so none may
    be lost on the way. rows and marks: as environment.buildings.combine gives and takes them; a home of the file is a home, and
    the map's building within 30 m of it gives way to it; a building marked "not a home" is one that nobody lives in. A fetched
    building that today's answer of the map does not hold stays until somebody has looked. Returns how many joined."""
    from .baseline_study import GROUND  # noqa: PLC0415
    from .buildings import MERGE_M, _near  # noqa: PLC0415

    def xy(pts: list) -> np.ndarray:
        return np.column_stack(b.xy(np.array([p[0] for p in pts], dtype=float), np.array([p[1] for p in pts], dtype=float))) if pts else np.zeros((0, 2))

    def add(row: dict, key: str, fid: str, given: str, source: str, note: str) -> None:
        c = bl.BY_KEY[key]
        while fid in used:
            fid += "a"
        used.add(fid)
        b.items.append(bl.Item(role="point", layer="", kind="point", coords=[(float(row["lat"]), float(row["lon"]))], category=key, id=fid, source=source, given=given,
                               nobuild=c.nobuild, receptor=c.receptor, name=str(row["name"])[:80] if given == OWN_NAME else "", notes=note, status="Not visited"))
    rows = [r for r, k in zip(rows, b.in_study_area(np.array([r["lat"] for r in rows]), np.array([r["lon"] for r in rows])).tolist()) if k] if rows else []
    used = {i.id for i in b.items} | {str(g.get("id")) for g in b.about.get("gone") or []}
    mapped = [i for i in b.items if i.kind == "point" and i.category in ("building_unknown", "house") and of_the_map(i) and i.status not in GROUND]
    # what the user's file says of a building on the map
    for m in marks:
        if not mapped or not m.coords:
            continue
        P = xy([i.coords[0] for i in mapped])
        hit = _near(P, xy([m.coords[0]]), MERGE_M) if m.kind == "point" else bl._in_poly(P[:, 0], P[:, 1], [xy(list(r)) for r in m.coords])      # noqa: SLF001
        c = bl.BY_KEY["building"]
        for i, h in zip(mapped, hit.tolist()):
            if h:
                i.category, i.nobuild, i.receptor, i.notes = "building", c.nobuild, c.receptor, (i.notes + "; not a home, by the homes file of the project").strip("; ")[:200]
        mapped = [i for i, h in zip(mapped, hit.tolist()) if not h]
    own = [r for r in rows if r["source"] == "yours"]
    here = {i.id for i in b.items if i.given == OWN_NAME}
    there = xy([i.coords[0] for i in b.items if i.category == "house" and i.kind == "point" and not of_the_map(i)])      # homes the baseline has already
    own = [r for r, k in zip(own, _near(xy([(r["lat"], r["lon"]) for r in own]), there, 1.0).tolist()) if not k]
    if own and mapped:
        gone = {id(i) for i, k in zip(mapped, _near(xy([i.coords[0] for i in mapped]), xy([(r["lat"], r["lon"]) for r in own]), MERGE_M).tolist()) if k}
        b.items = [i for i in b.items if id(i) not in gone]
        used = {i.id for i in b.items} | {str(g.get("id")) for g in b.about.get("gone") or []}
    n = {"yours": 0, "microsoft": 0, "osm": 0}
    for r in own:
        fid = "h" + _place_id(r["lat"], r["lon"])
        if fid not in used and fid not in here:
            add(r, "house", fid, OWN_NAME, "Other", "from the homes file of the project")
            n["yours"] += 1
    built = xy([i.coords[0] for i in b.items if i.kind == "point" and i.category in ("building_unknown", "house", "building", "farm_structure", "ruin", "workplace")])
    more = [r for r in rows if r["source"] in ("microsoft", "osm")]
    old = "on the map when the buildings were fetched, and not in its answer now" if b.about.get("asked_at") else "a building on the map"
    for r, near in zip(more, _near(xy([(r["lat"], r["lon"]) for r in more]), built, MERGE_M).tolist()):
        fid = r["name"].split()[-1] if r["source"] == "osm" else "m" + _place_id(r["lat"], r["lon"])
        if not near and fid not in used:
            add(r, "building_unknown", fid, OSM_NAME if r["source"] == "osm" else MS_NAME, "Public data", "found by a machine in a picture from above" if r["source"] == "microsoft" else old)
            n[r["source"]] += 1
    _one_receptor_each(b)
    b.about = {**b.about, "joined": {**(b.about.get("joined") or {}), **n}}
    return n


def join_zones(b: bl.Baseline, zones: list, zone_m: float, line_m: float) -> int:
    """Takes the project's own zones and lines (environment.constraints.read_features) into a baseline that is begun in the
    program, each with the distance the project kept from it: the baseline takes the place of the zones file in the layout, and
    no land may come free by that. Nothing is built on a zone. Those that reach nowhere near the project area are left out."""
    polys, used, n = areas_xy(b.project_area, b.xy), {i.id for i in b.items} | {str(g.get("id")) for g in b.about.get("gone") or []}, 0
    for k, f in enumerate((f for f in zones if f.kind in ("polygon", "line")), 1):
        if f.kind == "polygon":
            rings = [[(float(p[0]), float(p[1])) for p in r] for r in f.coords if len(r) >= 3]
            coords = [r if r[0] == r[-1] else [*r, r[0]] for r in rings]
        else:
            coords = [(float(p[0]), float(p[1])) for p in f.coords]
        if not coords:
            continue
        m = float(zone_m if f.kind == "polygon" else line_m)
        kind, coords, drawn = _fit(b, "own_zone", f.kind, coords)
        if kind is None:
            continue
        first = coords[0][0] if kind == "polygon" else coords[0]
        fid = "z" + _place_id(*first)
        while fid in used:
            fid += "a"
        it = bl.Item(role=kind, layer="", kind=kind, coords=coords, category="own_zone", id=fid, source="Other", given=ZONES_NAME, buffer_file=m, nobuild=kind == "polygon", receptor=False,
                     name=str(f.name or f"{'Zone' if kind == 'polygon' else 'Line'} {k}")[:80], notes="; ".join(x for x in ("from the zones file of the project", drawn) if x)[:200], status="Not visited")
        if gap_m(it, polys, b.xy) > max(m, 1.0):
            continue
        used.add(fid)
        b.items.append(it)
        n += 1
    b.about = {**b.about, "joined": {**(b.about.get("joined") or {}), "zones": n}}
    return n


def _place_id(lat: float, lon: float) -> str:
    """The same place, the same name: eight letters and figures from its coordinates."""
    return hashlib.sha1(f"{lat:.6f},{lon:.6f}".encode()).hexdigest()[:8]


def _one_receptor_each(b: bl.Baseline) -> None:
    """One receptor a building. The outline of a village whose buildings are mapped is not counted beside them, and a building
    inside the grounds of a school, clinic, place of worship or lodge is counted with those grounds."""
    points = [i for i in b.items if i.kind == "point" and i.receptor and i.category in ("building_unknown", "house")]
    if not points:
        return
    P = np.column_stack(b.xy([i.coords[0][0] for i in points], [i.coords[0][1] for i in points]))
    for it in b.items:
        if it.kind != "polygon" or it.category not in ("settlement", "school", "health", "worship", "lodge"):
            continue
        rings = [np.column_stack(b.xy(*np.array(r).T)) for r in it.coords]
        if it.category == "settlement" and "only a point is mapped" in it.notes:
            middle = rings[0][:-1].mean(axis=0)
            inside = np.hypot(P[:, 0] - middle[0], P[:, 1] - middle[1]) <= 300.0
        else:
            inside = bl._in_poly(P[:, 0], P[:, 1], rings)      # noqa: SLF001
        if not inside.any():
            continue
        if it.category == "settlement":
            it.receptor = False
            if "counted one by one" not in it.notes:
                it.notes = (it.notes + "; its buildings are counted one by one")[:200]
        else:
            for k in np.flatnonzero(inside & np.array([i.receptor for i in points])):
                points[k].receptor = False
                points[k].notes = (points[k].notes + f"; inside {it.name or 'the grounds of a ' + bl.BY_KEY[it.category].label.lower()}, which stands for it")[:200]


def of_the_map(it: bl.Item) -> bool:
    """Whether a feature came from the map that was asked, and not from the user."""
    return it.given in (OSM_NAME, INVENTED)


def renewed(it: bl.Item) -> bool:
    """Whether a feature is made anew each time the map is asked: from the map, the fetched buildings, or the project's own files."""
    return of_the_map(it) or it.given in (MS_NAME, OWN_NAME, ZONES_NAME)


def from_osm(b: bl.Baseline) -> bool:
    return any(i.given == OSM_NAME for i in b.items)


def open_data(b: bl.Baseline) -> bool:
    """Whether the baseline holds anything a credit is owed for (or the invented map, whose file says that it is invented)."""
    return any(of_the_map(i) or i.given == MS_NAME for i in b.items)


def credit_line(b: bl.Baseline) -> str:
    """The credit under a printed map of the baseline."""
    return " ".join([*(["© OpenStreetMap contributors, ODbL."] if from_osm(b) else []), *(["Buildings: Microsoft, CDLA Permissive 2.0."] if any(i.given == MS_NAME for i in b.items) else [])])


def sources_text(b: bl.Baseline) -> str:
    """The text beside the layers: where the data are from, and under which licence."""
    from .buildings import ATTRIBUTION  # noqa: PLC0415
    a = b.about
    if any(i.given == INVENTED for i in b.items):
        return "Site baseline, made with Bohemian Wind from an invented map, for the demonstration. Nothing in it is real.\n"
    machine = [ATTRIBUTION["microsoft"], "These buildings were found by a machine in pictures from above. Some may not be buildings, and the date of a picture is not given.", ""] if any(
        i.given == MS_NAME for i in b.items) else []
    if not from_osm(b):
        return "\n".join(["Site baseline, made with Bohemian Wind.", "", *machine]) + "\n" if machine else ""
    return "\n".join([
        "Site baseline, made at a desk from open data with Bohemian Wind.", "",
        f"Source: {OSM_NAME}, asked {a.get('asked_at') or 'at a time not recorded'}" + (f" on {a['server']}" if a.get("server") else "")
        + (f"; the server's data as of {a['data_as_of']}" if a.get("data_as_of") else "") + ".",
        CREDIT + ".", "This file is made from that database and is under the same licence when it is passed on.", "",
        *machine,
        *(["Asked for: " + ", ".join(a.get("kinds") or []) + "."] if a.get("kinds") else []),
        "Not asked for: everything else. A kind that is not in the answer is not mapped; that does not mean that there is none.",
        "Nobody has checked any of it on the ground. A building is not a home until somebody has said so.", "",
        "[COMPLIANCE] A screening record. Not an environmental impact assessment, and no statement that anything the law asks for has been done."]) + "\n"


def write(b: bl.Baseline, folder) -> Path:
    """The desk baseline as one file by the rules, in folder, with its sources."""
    path = Path(folder) / b.path.name
    bl.write(b, path, sources_text(b))
    return path


def read_answer(path) -> dict:
    """An answer of OpenStreetMap that was kept in a file (.json, or .json.gz as the program keeps it)."""
    p = Path(path)
    try:
        if p.suffix.lower() == ".gz":
            import gzip  # noqa: PLC0415
            text = gzip.decompress(p.read_bytes()).decode("utf-8")
        else:
            text = p.read_text(encoding="utf-8-sig")
        obj = json.loads(text)
    except (OSError, ValueError, EOFError) as e:
        raise DeskError(f"The map answer {p.name} cannot be read: {e}.") from e
    if not isinstance(obj, dict) or not isinstance(obj.get("elements"), list):
        raise DeskError(f"{p.name} is not an answer of OpenStreetMap (Overpass JSON).")
    return obj


def keep_answer(obj: dict, path) -> Path:
    """The answer as it came, compressed, so that the same baseline can be made again."""
    import gzip  # noqa: PLC0415
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(gzip.compress(json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8"), mtime=0))
    return path
