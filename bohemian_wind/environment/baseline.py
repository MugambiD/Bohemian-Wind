"""The site baseline: every feature of a site that limits where a wind farm can go, in one file.

A baseline holds the project area, the study area round it, the features of the site (homes, roads, rivers, power
lines, protected areas and the rest), each with its category, its own buffer, whether nothing may be built on it,
and whether it counts for noise and shadow flicker. Bohemian Wind reads it in step 4 (a buffer for each feature, the
project area as the boundary, the rotor kept inside it) and step 5 (the receptors, by their IDs), and writes it back
in the permitting pack with exclusion and buffer layers made from it.

The rules of the file (docs/site-baseline.md has them in full, with the reasons):

R1  One file: a zip of shapefiles, a GeoPackage, or a KMZ, named YYYYMMDD_CODE_Baseline1_RevNN (or Baseline2).
R2  Layers by role, from their names: ProjectArea (required), StudyArea, Point, Line, Polygon, Receptor; optionally
    Exclusion and Buffer (only compared with what Bohemian Wind makes) and Survey (GPS tracks, not used for siting).
R3  A shapefile comes with its .shp, .shx, .dbf and .prj parts.
R4  WGS 84 latitude and longitude, or WGS 84 / UTM. Nothing more than 50 km from the project area.
R5  Fields: Category and ID (required), Source, Buffer_m, NoBuild, NoBuild_m, Receptor, Status, Photo, Notes.
R6  Categories from the list below; each has a default buffer, set in metres or from the turbine (its tip height or
    rotor diameter), that the project can change. A value the file gives for a feature (Buffer_m) comes before the
    default; a value set in the project for a category comes before both.
R7  Polygons closed, with an area, not crossing themselves; lines with a length; features inside the study area.
R8  One receptor per ID: several points with one ID (corners of a building, for example) are one receptor, and step 5
    uses its point nearest the turbines. A receptor drawn as an outline only gets one the same way.
R9  Buffers are drawn from each feature's own value; the rotor is kept inside the project area by step 4.
R10 A check list: an error stops the file being used, a warning does not. Each names the rule, layer and feature.

The default buffers are screening values chosen for Bohemian Wind. They are not any country's rules: replace them
with the setbacks that apply at the site, and with specialist advice where the list says so.
"""
from __future__ import annotations

import csv
import datetime as _dt
import difflib
import io
import json
import math
import pickle
import re
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np

from .. import gis, paths
from ..terrain import metres_per_degree

FORMAT_VERSION = "2"         # what the program writes. Format 1 is read as it always was, its starting distances included
ABOUT = "baseline.json"      # beside the layers of a file the program made: which kinds of feature it asked open data for, and when
MAX_KM = 50.0                # a feature farther than this from the project area: its coordinates are wrong
STUDY_KM = 2.0               # the study area reaches at least this far round the project area
MERGE_M = 10.0               # a receptor point this close to a receptor outline is the same receptor
FEATURE_HALF_M = 7.5         # a no-build line or point, drawn as an area: this far each side of it
NAME_RE = re.compile(r"^(?P<date>\d{8})_(?P<code>[A-Za-z0-9][A-Za-z0-9-]*)_Baseline[ _-]?(?P<n>1A|1B|[12])_Rev(?P<rev>\d{2,3})"
                     r"(?:_[^.]*)?\.(?P<ext>zip|gpkg|kmz)$", re.IGNORECASE)
FILE_TYPES = (".zip", ".gpkg", ".kmz")


class BaselineError(RuntimeError):
    pass


# ---------- categories ----------

@dataclass(frozen=True)
class Category:
    key: str
    label: str
    group: str
    kinds: str                 # the geometries it may be drawn as: P point, L line, A area (polygon)
    buffer: str                # "500" metres, "tip*1.1" times the tip height, "rotor*0.5" times the rotor diameter, "" none
    nobuild: bool
    receptor: bool
    aliases: tuple = ()
    note: str = ""


def _c(key, label, group, kinds, buffer, nobuild, receptor, aliases=(), note=""):
    return Category(key, label, group, kinds, buffer, nobuild, receptor, tuple(aliases), note)


CATEGORIES = [
    # people: homes and places where people spend long hours
    _c("house", "Home, lived in", "People", "PA", "500", False, True,
       ("home", "dwelling", "residence", "homestead", "hut", "houses inhabited", "house inhabited", "inhabited house",
        "residential", "farmhouse", "farm house", "worker house", "workers house", "staff house", "staff houses"),
       "Draw a home on its own as a point, or as its outline. A noise and shadow flicker receptor."),
    _c("building_unknown", "Building, use not known", "People", "PA", "500", False, True,
       ("building of unknown use", "building from open data"),
       "Nobody has said yet what it is. Kept as far away as a home and counted as a possible home until somebody has looked: "
       "then give it its own category."),
    _c("settlement", "Village or settlement", "People", "A", "500", False, True,
       ("village", "town", "trading centre", "trading center", "commercial centre", "commercial center", "market",
        "homesteads", "worker settlement", "workers settlement", "labour camp", "manyatta"),
       "A group of homes as one outline. Add receptor points on its edge facing the site, or the noise and flicker screening takes the nearest "
       "point of the outline."),
    _c("school", "School", "People", "PA", "500", False, True, ("college", "nursery", "kindergarten", "polytechnic")),
    _c("health", "Clinic or hospital", "People", "PA", "500", False, True,
       ("clinic", "hospital", "health centre", "health center", "dispensary", "health post")),
    _c("worship", "Place of worship", "People", "PA", "500", False, True,
       ("church", "mosque", "temple", "chapel", "place of worship", "holy place")),
    _c("lodge", "Lodge, hotel or camp", "People", "PA", "500", False, True,
       ("hotel", "camp", "guest house", "guesthouse", "tented camp", "campsite")),
    _c("workplace", "Workplace with staff", "People", "PA", "300", False, True,
       ("office", "shop", "workshop", "workspace", "factory", "mill", "school office", "police post", "police station",
        "farm office"),
       "Occupied by day. Whether it counts for noise and flicker depends on the local rules: set Receptor to no where "
       "it does not."),
    # buildings and structures that are not lived in
    _c("building", "Building, not lived in", "Structures", "PA", "tip*1.0", False, False,
       ("store", "storage house", "storage", "shed", "barn", "warehouse", "garage", "stores", "outbuilding"),
       "Kept a tip height away, so that a turbine falling over cannot reach it."),
    _c("ruin", "Ruin or abandoned building", "Structures", "PA", "rotor*0.5", False, False,
       ("abandoned house", "abandoned building", "derelict building", "derelict", "ruins", "collapsed building"),
       "Only the blades must not swing over it. Check in the field that nobody lives there."),
    _c("farm_structure", "Farm structure", "Structures", "PA", "rotor*0.5", False, False,
       ("kraal", "cattle dip", "dip", "trough", "watering trough", "molasses trough", "feeding trough", "pen",
        "cattle pen", "boma", "stockyard", "crush", "cattle crush", "silo", "grain store"),
       "Kraals, dips, troughs and pens."),
    _c("water_point", "Borehole, well, spring or water tank", "Structures", "PA", "rotor*0.5", True, False,
       ("borehole", "well", "spring", "water tank", "tank", "water reservoir", "reservoir tank", "water point",
        "standpipe", "water kiosk")),
    _c("tower", "Telecom or radio tower", "Structures", "PA", "tip*1.1", True, False,
       ("telecommunication tower", "telecom tower", "communication tower", "radio mast", "cell tower", "antenna",
        "mobile mast", "repeater"),
       "Microwave links between towers need their own check with the operator."),
    _c("met_mast", "Met mast or lidar", "Structures", "P", "rotor*2", True, False,
       ("metmast", "meteorological mast", "measurement mast", "lidar", "sodar", "wind mast"),
       "A mast kept for testing the turbines later must stay out of their wakes: agree the distance with the "
       "assessor."),
    _c("survey_beacon", "Survey beacon or trig point", "Structures", "P", "rotor*0.5", True, False,
       ("trig point", "trigonometric station", "trignometric station", "beacon", "survey mark", "benchmark",
        "boundary beacon", "survey pillar"),
       "Protected by law in most countries."),
    _c("small_windmill", "Water-pumping windmill or small turbine", "Structures", "P", "rotor*1.0", True, False,
       ("windmill", "wind pump", "windpump", "small wind turbine")),
    _c("existing_turbine", "Wind turbine, existing or approved", "Structures", "P", "rotor*3", True, False,
       ("wind turbine", "wtg", "turbine", "existing turbine"),
       "Three rotor diameters is a minimum for wakes: the neighbour's agreement may ask for more."),
    _c("substation", "Substation", "Structures", "PA", "tip*1.1", True, False, ("sub station", "switching station")),
    _c("cemetery", "Grave or cemetery", "Structures", "PA", "100", True, False,
       ("graveyard", "grave", "graves", "burial site", "burial ground", "tomb")),
    _c("sacred_site", "Sacred or cultural site", "Structures", "PA", "200", True, False,
       ("sacred site", "shrine", "sacred forest", "sacred tree", "kaya", "cultural site", "initiation site"),
       "Agree the area and its buffer with the community."),
    _c("heritage", "Archaeological or heritage site", "Structures", "PA", "100", True, False,
       ("archaeological site", "archaeological zone", "heritage site", "monument", "historic site", "rock art")),
    # lines
    _c("highway", "Highway or trunk road", "Roads and lines", "LA", "tip*1.1", True, False,
       ("trunk road", "motorway", "expressway", "national road", "freeway", "dual carriageway")),
    _c("main_road", "Paved road", "Roads and lines", "LA", "tip*1.0", True, False,
       ("paved road", "tarmac road", "tarred road", "main road", "primary road", "secondary road", "asphalt road")),
    _c("minor_road", "Unpaved public road", "Roads and lines", "L", "tip*1.0", True, False,
       ("unpaved road", "gravel road", "murram road", "dirt road", "earth road", "district road", "feeder road",
        "rural road", "public road"),
       "A public road that people travel on. A farm track goes under Track."),
    _c("track", "Track or farm road", "Roads and lines", "L", "rotor*0.5", False, False,
       ("farm road", "farm track", "footpath", "path", "internal road", "internal access road", "access road", "trail",
        "cattle track", "jeep track", "tracks"),
       "Can be moved for a turbine, so only the blades are kept off it."),
    _c("railway", "Railway", "Roads and lines", "LA", "tip*1.1", True, False,
       ("railroad", "rail line", "railway line", "train line", "rail")),
    _c("transmission_line", "Power line, 66 kV and above", "Roads and lines", "L", "tip*1.5", True, False,
       ("transmission line", "hv line", "high voltage line", "overhead transmission line", "power line hv",
        "330 kv line", "220 kv line", "132 kv line", "88 kv line", "66 kv line"),
       "Grid owners often ask for more (three rotor diameters, for example) because of the wakes on the conductors."),
    _c("distribution_line", "Power line below 66 kV", "Roads and lines", "L", "tip*1.1", False, False,
       ("distribution line", "mv line", "lv line", "medium voltage line", "low voltage line", "33 kv line",
        "11 kv line", "power line", "electricity line", "overhead line")),
    _c("telecom_line", "Telephone or fibre line, overhead", "Roads and lines", "L", "tip*1.0", False, False,
       ("telephone line", "telecom line", "fibre line", "fiber line", "communication line")),
    _c("water_pipeline", "Water pipeline", "Roads and lines", "L", "rotor*0.5", False, False,
       ("pipeline", "water pipe", "pipe", "aqueduct")),
    _c("fuel_pipeline", "Oil or gas pipeline", "Roads and lines", "L", "tip*1.5", True, False,
       ("oil pipeline", "gas pipeline", "fuel pipeline", "petroleum pipeline", "product pipeline")),
    _c("fence", "Fence, wall or hedge", "Roads and lines", "L", "", False, False,
       ("wall", "boundary fence", "hedge", "game fence", "electric fence"),
       "Recorded for the record: no buffer."),
    # water
    _c("river", "River, flowing all year", "Water", "LA", "100", True, False,
       ("perennial river", "perennial stream", "main river")),
    _c("stream", "Seasonal river or stream", "Water", "LA", "50", True, False,
       ("seasonal river", "seasonal stream", "ephemeral river", "ephemeral stream", "watercourse", "lugga", "drift",
        "intermittent stream", "creek")),
    _c("drainage", "Gully, runoff or drainage line", "Water", "LA", "30", True, False,
       ("gully", "runoff", "run off", "drainage line", "drain", "erosion gully", "donga", "flood channel",
        "runoffs", "drainage channel"),
       "Kept clear for the water: a crossing for a road is designed later."),
    _c("canal", "Canal or irrigation channel", "Water", "LA", "rotor*0.5", True, False,
       ("irrigation canal", "irrigation channel", "furrow", "ditch")),
    _c("water_body", "Lake, dam or pond", "Water", "PA", "100", True, False,
       ("dam", "lake", "pond", "reservoir", "lagoon", "water body", "waterbody", "pan", "weir"),
       "A dam's wall and spillway are part of it."),
    _c("wetland", "Wetland, swamp or dambo", "Water", "A", "50", True, False,
       ("swamp", "marsh", "dambo", "vlei", "floodplain", "flood plain", "mangrove", "bog")),
    # nature and land
    _c("protected_area", "Protected area", "Nature and land", "A", "500", True, False,
       ("national park", "game reserve", "forest reserve", "nature reserve", "conservancy", "wildlife area",
        "game management area", "gma", "marine park", "sanctuary", "ramsar site"),
       "Use the gazetted boundary. The buffer follows the area's own rules and the ESIA."),
    _c("outer_zone", "Outer zone of a protected place", "Nature and land", "A", "", True, False,
       ("buffer zone", "protection zone", "outer zone", "world heritage buffer zone", "transition zone"),
       "The outline its authority gives for a buffer or protection zone. Never drawn from the core area: ask for it."),
    _c("wildlife_corridor", "Wildlife corridor or dispersal area", "Nature and land", "A", "", True, False,
       ("wildlife corridor", "migration corridor", "migration route", "dispersal area", "animal corridor"),
       "The outline given by the wildlife authority or a named expert."),
    _c("biodiversity", "Sensitive habitat, nest or roost", "Nature and land", "PA", "500", True, False,
       ("important bird area", "iba", "key biodiversity area", "kba", "nest", "raptor nest", "eagle nest", "roost",
        "bat roost", "colony", "bird exclusion area", "critical habitat", "habitat"),
       "The ecologist sets the buffer: for a large eagle's nest it can be several kilometres."),
    _c("forest", "Natural forest or woodland", "Nature and land", "A", "", False, False,
       ("woodland", "miombo", "bush", "thicket", "tree cover", "riverine forest", "vegetation", "thick vegetation"),
       "Turbines may stand here, at the cost of clearing: it also slows the wind."),
    _c("plantation", "Plantation or woodlot", "Nature and land", "A", "", False, False,
       ("woodlot", "eucalyptus", "pine plantation", "orchard", "tea", "coffee", "timber plantation")),
    _c("cropland", "Cropland or irrigated field", "Nature and land", "A", "", False, False,
       ("crop", "crops", "field", "farmland", "irrigated field", "centre pivot", "center pivot", "pivot",
        "sugarcane", "cultivation", "agriculture", "agricultural area", "arable land", "garden"),
       "Turbines may stand here: the landowner's wishes go in the land agreement."),
    _c("quarry", "Quarry or mine", "Nature and land", "PA", "300", True, False,
       ("mine", "mining area", "borrow pit", "gravel pit", "sand pit", "open pit", "mining licence"),
       "Blasting and a mining licence can ask for more."),
    _c("military", "Military area", "Nature and land", "A", "500", True, False,
       ("barracks", "army", "firing range", "military zone")),
    _c("airfield", "Airport or airstrip", "Nature and land", "PAL", "3000", True, False,
       ("airstrip", "airport", "landing strip", "runway", "aerodrome", "local landing strip", "helipad"),
       "Ask the civil aviation authority: its obstacle surfaces can reach 15 km and more."),
    _c("radar", "Radar or navigation aid", "Nature and land", "PA", "5000", True, False,
       ("radar station", "vor", "ndb", "navigation aid", "weather radar"),
       "Case by case with its owner."),
    _c("viewpoint", "Viewpoint or lookout", "Nature and land", "P", "", False, False,
       ("viewpoint", "view point", "lookout", "look out", "scenic viewpoint"),
       "Recorded for what is seen from it: no distance is kept."),
    _c("public_facility", "Public facility", "Nature and land", "PA", "tip*1.0", False, False,
       ("sports ground", "football pitch", "playing field", "stadium", "playground", "community hall",
        "social hall", "sports facility")),
    _c("land_unavailable", "Land not available", "Nature and land", "A", "", True, False,
       ("excluded land", "no go area", "no-go area", "red zone", "landowner exclusion", "not available",
        "land not available"),
       "Land the project cannot use, for any reason: no buffer beyond it."),
    _c("own_zone", "Zone or line of your own", "Other", "LA", "", False, False, (),
       "From the zones file of a project, when a baseline is begun in it: each keeps the distance the project kept from it (Buffer_m)."),
    _c("other", "Other", "Other", "PLA", "", False, False, (),
       "Anything else: give its buffer in Buffer_m and say what it is in Notes."),
]
BY_KEY = {c.key: c for c in CATEGORIES}
KIND_LETTER = {"point": "P", "line": "L", "polygon": "A"}
KIND_WORD = {"P": "point", "L": "line", "A": "area"}


def _norm(text) -> str:
    t = str(text or "").lower()
    t = re.sub(r"[_\-/\\.,;:()\[\]#]+", " ", t)
    return " ".join(t.split())


def _strip_number(t: str) -> str:
    """'house 011 1 1' and 'dam02' to 'house' and 'dam'."""
    words = t.split()
    while words and re.fullmatch(r"\d+[a-z]?", words[-1]):
        words.pop()
    if words:
        words[-1] = re.sub(r"\d+$", "", words[-1]) or words[-1]
    return " ".join(words)


_ALIASES: dict = {}
for _cat in CATEGORIES:
    for _a in (_cat.key.replace("_", " "), _cat.label.lower(), *_cat.aliases):
        _ALIASES.setdefault(_norm(_a), _cat.key)
for _k, _a in (("house", "house"), ("house", "houses"), ("track", "track")):
    _ALIASES[_a] = _k


def match_category(text) -> tuple:
    """(category key or None, how): how is 'exact', 'name' (a feature's name such as House_011 or Dam02), 'ends'
    (the last words name a category, as 'molasses trough'), 'close' (a misspelling such as Runofff), or 'none'."""
    t = _norm(text)
    if not t:
        return None, "none"
    if t in _ALIASES:
        return _ALIASES[t], "exact"
    base = _strip_number(t)
    if base in _ALIASES:
        return _ALIASES[base], "name"
    words = base.split()
    for i in range(1, len(words)):
        tail = " ".join(words[i:])
        if tail in _ALIASES:
            return _ALIASES[tail], "ends"
    close = difflib.get_close_matches(base, list(_ALIASES), n=1, cutoff=0.86)
    if close:
        return _ALIASES[close[0]], "close"
    return None, "none"


def low(label: str) -> str:
    """A category's name inside a sentence: "Power line, 66 kV and above" becomes "power line, 66 kV and above"."""
    return label[:1].lower() + label[1:]


def said(name: str, label: str, where: str = "") -> str:
    """A feature in a sentence: by its name when it has one, and always by what it is and where. Its ID says neither."""
    what = low(label)
    if name:
        return f"{name} ({what}{', ' + where if where else ''})"
    one = "" if what.startswith(("land ", "cropland", "other")) else "an " if what[:1] in "aeiou" else "a "
    return f"{one}{what}{', ' + where if where else ''}"


def buffer_rule_m(rule: str, tip_m: float, rotor_m: float) -> float | None:
    if not rule:
        return 0.0
    m = re.fullmatch(r"(tip|rotor)\*([0-9.]+)", rule)
    if m:
        return float(m.group(2)) * (tip_m if m.group(1) == "tip" else rotor_m)
    return float(rule)


def buffer_rule_text(rule: str) -> str:
    if not rule:
        return "none"
    m = re.fullmatch(r"(tip|rotor)\*([0-9.]+)", rule)
    if m:
        k = float(m.group(2))
        if m.group(1) == "rotor" and k == 0.5:
            return "rotor radius"
        what = "tip height" if m.group(1) == "tip" else ("rotor diameter" if k == 1 else "rotor diameters")
        return f"{k:g} × {what}" if k != 1 else f"1 × {what}"
    return f"{float(rule):g} m"


# The nine categories whose distance is asked and never proposed, from format 2 on: nature, heritage, aviation and defence, and mining.
# In format 1 each had the starting distance that stands in its line above; a file of that format keeps it.
ASK_FIRST = ("protected_area", "biodiversity", "cemetery", "sacred_site", "heritage", "airfield", "radar", "military", "quarry")
NOT_KNOWN_TEXT = "Distance not known: ask"


def start_text(key: str, fmt: int = 2) -> str:
    """The starting distance of a category in words: none is proposed for the nine from format 2 on."""
    return "not known: ask" if fmt >= 2 and key in ASK_FIRST else buffer_rule_text(BY_KEY[key].buffer)


def unknown_text(n: int) -> str:
    """How many distances nobody has given, as it stands beside a figure for the land left."""
    return f"{n:,} distance{'' if n == 1 else 's'} not known"


class Distances(dict):
    """A project's own distances by category. start: what it keeps of the starting distances of format 1, where a feature gives none of
    its own: a project made before format 2 loses no distance when its baseline is written again. open: the categories somebody has
    chosen to ask about and leave open, where the baseline in use is still one of format 1."""

    def __init__(self, values=None, start: dict | None = None, open_=()):
        super().__init__(values or {})
        self.start = {k: float(v) for k, v in (start or {}).items() if v not in (None, "")}
        self.open = {k for k in open_ or () if k in ASK_FIRST}

    def __bool__(self) -> bool:
        return bool(len(self)) or bool(self.start) or bool(self.open)

    def all(self) -> list:
        """Everything a distance can depend on here, for the mark of a picture or a figure that is kept."""
        return [dict(self), self.start, sorted(self.open)]


# ---------- fields ----------

FIELDS = {     # role of a field: the names it is found under, lower case without spaces or underscores
    "category": ("category", "categ", "cat", "featuretype", "featuretyp", "class", "type"),
    "description": ("descriptio", "description", "desc"),
    "id": ("id", "featid", "featureid", "fid_", "code", "ref", "name", "label"),
    "source": ("source", "src", "datasource"),
    "buffer": ("bufferm", "buffer", "buff", "bufm", "setback", "setbackm", "bufferdist"),
    "nobuild": ("nobuild", "nobuilding", "noconstruction", "exclusion", "exclude", "excluded"),
    "nobuild_m": ("nobuildm", "exclusionm", "nobuilddist", "exclusiondist", "exclusionwidth"),
    "receptor": ("receptor", "immission", "imission", "emission", "sensitive", "noisereceptor"),
    "notes": ("notes", "note", "addinfo", "remarks", "remark", "comment", "comments"),
    "status": ("status", "verified", "fieldcheck", "checked"),
    "photo": ("photo", "photos", "pic", "picture", "picname", "picsname", "image"),
    # optional, since December 2026: what the assessment shows beside a feature. None of them changes a distance.
    "name": ("name", "placename", "title"),
    "date": ("srcdate", "sourcedate", "imagedate", "imagerydate", "surveydate", "asof", "date"),
    "tenure": ("tenure", "landtenure"),
    "agree": ("agreewith", "mustagree", "whomustagree"),
    "asked": ("asked", "agreed", "consent"),
}
TEMPLATE_FIELDS = [("Category", "C", 40, 0), ("ID", "C", 40, 0), ("Source", "C", 40, 0), ("Buffer_m", "N", 10, 1),
                   ("NoBuild", "C", 3, 0), ("NoBuild_m", "N", 8, 1), ("Receptor", "C", 3, 0), ("Status", "C", 16, 0), ("Photo", "C", 80, 0),
                   ("Notes", "C", 200, 0)]
AREA_FIELDS = [("ID", "C", 40, 0), ("Source", "C", 40, 0), ("Notes", "C", 200, 0)]
# the optional fields as the program writes them: in the files it makes itself, and where a baseline already carries one
MORE_FIELDS = [("Name", "C", 80, 0), ("Src_date", "C", 10, 0), ("Tenure", "C", 24, 0), ("Agree_with", "C", 60, 0), ("Asked", "C", 20, 0)]
TENURE = ("private", "customary", "state or trust", "protected")          # and "" for not known: never guessed
ASKED = ("not asked", "asked", "agreed in writing")
SOURCES = (("Satellite imagery", ("google earth", "satellite", "satelite", "bing", "esri", "imagery", "sentinel",
                                  "planet", "maxar", "aerial photo", "ortho photo")),
           ("Field visit", ("site visit", "field", "gps", "ground", "visit", "community")),
           ("Drone survey", ("drone", "uav", "orthomosaic", "lidar survey")),
           ("Topographic survey", ("topo", "topographic", "surveyor", "survey")),
           ("Public data", ("osm", "openstreetmap", "open street map", "government", "national", "cadastre", "census",
                            "wdpa", "protected planet", "ministry", "authority", "public", "atlas", "open buildings")),
           ("Other", ("other", "landowner", "client", "consultant")))
STATUS = (("Not visited", ("not visited", "no access", "not reached", "desk", "unverified", "not verified", "unconfirmed", "not confirmed",
                           "unchecked", "not checked")),
          ("Not found", ("not found", "gone", "removed", "absent", "not seen")),
          ("Verified", ("verified", "confirmed", "yes", "checked", "seen")), ("Changed", ("changed", "updated", "moved")),
          ("New", ("new", "added", "new feature")))


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9_]", "", str(name).lower()).replace("_", "")


def _field_map(fields: list) -> dict:
    keys = {_key(f): f for f in fields}
    out = {}
    for role, names in FIELDS.items():
        for n in names:
            k = n.replace("_", "")
            if k in keys and keys[k] not in out.values():
                out[role] = keys[k]
                break
    return out


def yes_no(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return None if (isinstance(v, float) and math.isnan(v)) else bool(v) if v in (0, 1) else None
    t = str(v).strip().lower()
    if t in ("yes", "y", "true", "t", "1", "ja", "si", "sí", "oui", "ndiyo"):
        return True
    if t in ("no", "n", "false", "f", "0", "nein", "non", "hapana"):
        return False
    return None


def _source(v) -> tuple:
    """(the sources named, in the list's words; recognised?)."""
    t = _norm(v)
    if not t:
        return "", False
    found = [name for name, keys in SOURCES if any(k in t for k in keys)]
    return "; ".join(found) if found else str(v).strip(), bool(found)


def _status(v) -> str:
    t = _norm(v)
    for name, keys in STATUS:
        if any(k == t or (k in t and k != "new") for k in keys):
            return name
    return str(v).strip() if v not in (None, "") else ""


def _date(v) -> str:
    """A date of a source as YYYY-MM-DD, YYYY-MM or YYYY, from what people write; "" where none can be read."""
    if v in (None, ""):
        return ""
    if isinstance(v, (_dt.date, _dt.datetime)):
        return f"{v:%Y-%m-%d}"
    t = str(v).strip()
    m = re.match(r"^(\d{4})[-/. ]?(\d{2})[-/. ]?(\d{2})(?!\d)", t)
    if m:
        try:
            return f"{_dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))):%Y-%m-%d}"
        except ValueError:
            return ""
    m = re.match(r"^(\d{1,2})[-/. ](\d{1,2})[-/. ](\d{4})$", t)       # day first, as in the region the guide is written for
    if m:
        try:
            return f"{_dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))):%Y-%m-%d}"
        except ValueError:
            return ""
    m = re.match(r"^(\d{4})-(\d{2})$", t)
    if m and 1 <= int(m.group(2)) <= 12:
        return t
    m = re.match(r"^((?:19|20)\d{2})(?:\.0)?$", t)
    return m.group(1) if m else ""


def _tenure(v) -> str:
    t = _norm(v)
    for name, keys in (("customary", ("customary", "communal", "community", "traditional", "tribal")),
                       ("state or trust", ("state", "public", "government", "trust", "county", "municipal")),
                       ("protected", ("protected", "reserve", "park")), ("private", ("private", "freehold", "leasehold", "titled"))):
        if any(re.search(rf"\b{k}\b", t) for k in keys):
            return name
    return ""


def _asked(v) -> str:
    """not asked, asked or agreed in writing; "" where the file does not say."""
    b = yes_no(v)
    if b is not None:
        return "agreed in writing" if b else "not asked"
    t = _norm(v)
    if not t:
        return ""
    if "not asked" in t:
        return "not asked"
    if "writing" in t or "written" in t or "signed" in t:
        return "agreed in writing"
    return "asked" if any(k in t for k in ("asked", "requested", "sent", "talks", "discussed")) else ""


# ---------- layers ----------

ROLE_LABEL = {"project_area": "ProjectArea", "study_area": "StudyArea", "point": "Point", "line": "Line",
              "polygon": "Polygon", "receptor": "Receptor", "exclusion": "Exclusion", "buffer": "Buffer",
              "survey": "Survey"}
ROLE_GEOMETRY = {"project_area": {"polygon"}, "study_area": {"polygon"}, "point": {"point"}, "line": {"line"},
                 "polygon": {"polygon"}, "receptor": {"point"}, "exclusion": {"polygon", "line", "point"},
                 "buffer": {"polygon"}, "survey": {"line", "point"}}


def role_of(layer_name: str) -> str | None:
    t = _norm(layer_name)
    t = re.sub(r"\b\d{8}\b", " ", t)
    t = re.sub(r"\brev\s*\d+\b", " ", t)
    s = " " + " ".join(t.split()) + " "
    compact = s.replace(" ", "")
    if "studyarea" in compact or ("projectarea" in compact and re.search(r" buffer |\d\s?km ", s)):
        return "study_area"
    if "projectarea" in compact or " site boundary " in s or " boundary " in s or "projectboundary" in compact:
        return "project_area"
    if re.search(r" (immission|imission|receptor|receptors|emission points) ", s):
        return "receptor"
    if re.search(r" (exclusion|exclusions|no build|nobuild|no go) ", s):
        return "exclusion"
    if " buffer " in s or " buffers " in s:
        return "buffer"
    if re.search(r" (gps|survey track|survey tracks|tracklog|tracks log|survey) ", s):
        return "survey"
    if re.search(r" (polygon|polygons|areas|area features) ", s):
        return "polygon"
    if re.search(r" (line|lines|linear) ", s):
        return "line"
    if re.search(r" (point|points) ", s):
        return "point"
    return None


# ---------- the baseline ----------

@dataclass
class Item:
    role: str
    layer: str
    kind: str
    coords: list
    category: str | None
    id: str
    source: str = ""
    buffer_file: float | None = None
    nobuild: bool = False
    nobuild_m: float | None = None      # how far round a point or along a line nothing may be built (each side)
    receptor: bool = False
    notes: str = ""
    status: str = ""
    photo: str = ""
    record: int = 0
    name: str = ""                      # the feature's name on the ground, where the file gives one beside its ID
    given: str = ""                     # its source in the file's own words ("OpenStreetMap"); source is the list's word for it
    date: str = ""                      # the date of the picture, survey or map it was drawn from
    tenure: str = ""                    # one of TENURE; "" not known
    agree: str = ""                     # who must agree
    asked: str = ""                     # one of ASKED; "" where the file does not say
    fmt: int = 2                        # the format of the baseline it was read from: 1 keeps the starting distances of that format


@dataclass
class Baseline:
    path: Path
    name: dict = field(default_factory=dict)      # date, code, n, rev from the file name
    layers: list = field(default_factory=list)    # [{"name", "role", "geometry", "features", "crs", "source"}]
    items: list = field(default_factory=list)     # site features (Point, Line, Polygon and Receptor layers)
    project_area: list = field(default_factory=list)   # rings lists, as polygons
    study_area: list = field(default_factory=list)
    study_made: bool = False
    given_exclusion: list = field(default_factory=list)
    given_buffer: list = field(default_factory=list)
    survey: list = field(default_factory=list)          # the tracks of the field work, as given
    survey_km: float = 0.0
    areas: list = field(default_factory=list)           # one a project area outline: {"id", "source", "notes", "tenure", "agree", "asked", "date"}
    about: dict = field(default_factory=dict)           # what the program wrote beside the layers: which kinds of feature open data were asked for, and when
    issues: list = field(default_factory=list)
    origin: tuple = (0.0, 0.0)                    # lat, lon of the project area's centre (local metres)
    format: int = 2                               # 1 for a file named Baseline1 or Baseline2, 2 for Baseline1A or Baseline1B

    # -- the check list
    def add(self, level: str, code: str, text: str, layer: str = "", fid: str = "") -> None:
        self.issues.append({"level": level, "code": code, "layer": layer, "id": fid, "text": text})

    @property
    def errors(self) -> list:
        return [i for i in self.issues if i["level"] == "error"]

    @property
    def warnings(self) -> list:
        return [i for i in self.issues if i["level"] == "warning"]

    @property
    def ok(self) -> bool:
        return not self.errors

    # -- local metres round the project area, by the same metres of a degree as the maps: an area or a distance is one figure everywhere
    def xy(self, lat, lon) -> tuple:
        (lat0, lon0), (m_lon, m_lat) = self.origin, metres_per_degree(self.origin[0])
        lat, lon = np.asarray(lat, dtype=float), np.asarray(lon, dtype=float)
        return (lon - lon0) * m_lon, (lat - lat0) * m_lat

    def latlon(self, x, y) -> tuple:
        (lat0, lon0), (m_lon, m_lat) = self.origin, metres_per_degree(self.origin[0])
        return lat0 + np.asarray(y) / m_lat, lon0 + np.asarray(x) / m_lon

    def receptor_items(self) -> list:
        return [i for i in self.items if i.receptor]

    def in_study_area(self, lat, lon) -> np.ndarray:
        """True where a point lies in the study area (as given, or within 2 km of the project area)."""
        x, y = (np.atleast_1d(v) for v in self.xy(lat, lon))
        out = np.zeros(len(x), bool)
        if self.study_area and not self.study_made:
            for poly in self.study_area:
                out |= _in_poly(x, y, [np.column_stack(self.xy(*np.array(r).T)) for r in poly])
            return out
        return _dist_to_polys(x, y, [[np.column_stack(self.xy(*np.array(r).T)) for r in p] for p in self.project_area]) \
            <= STUDY_KM * 1000.0


def _in_poly(x: np.ndarray, y: np.ndarray, rings: list) -> np.ndarray:
    from matplotlib.path import Path as MplPath
    pts = np.column_stack([x, y])
    inside = MplPath(rings[0]).contains_points(pts)
    for h in rings[1:]:
        inside &= ~MplPath(h).contains_points(pts)
    return inside


def _seg_dist(px: np.ndarray, py: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    t = np.zeros_like(px) if L2 == 0 else np.clip(((px - a[0]) * dx + (py - a[1]) * dy) / L2, 0, 1)
    return np.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy))


def _dist_to_line(x, y, xy: np.ndarray) -> np.ndarray:
    """The distance of each point to the nearest place of a line. For few points all stretches are taken in one go: a map asks this
    for every feature, and thousands of short calls were most of the time it took. The figures are the same to the last digit."""
    if len(xy) == 1:
        return np.hypot(x - xy[0, 0], y - xy[0, 1])
    d, at_once = np.full(np.shape(x), np.inf), 20_000 // max(np.size(x), 1)
    if at_once > 1 and len(xy) > 2:
        px, py = np.asarray(x, dtype=float)[..., None], np.asarray(y, dtype=float)[..., None]
        for i in range(0, len(xy) - 1, at_once):
            a, b = xy[i:i + at_once + 1][:-1], xy[i:i + at_once + 1][1:]
            dx, dy = b[:, 0] - a[:, 0], b[:, 1] - a[:, 1]
            L2 = dx * dx + dy * dy
            t = np.where(L2 == 0, 0.0, np.clip(((px - a[:, 0]) * dx + (py - a[:, 1]) * dy) / np.where(L2 == 0, 1.0, L2), 0, 1))
            d = np.minimum(d, np.hypot(px - (a[:, 0] + t * dx), py - (a[:, 1] + t * dy)).min(axis=-1))
        return d
    for a, b in zip(xy[:-1], xy[1:]):
        d = np.minimum(d, _seg_dist(x, y, a, b))
    return d


def _plan(b: "Baseline", rings: list) -> list:
    """Rings of (lat, lon) as x, y in metres of the baseline's own plan."""
    return [np.column_stack(b.xy(*np.array(r, dtype=float).T)) for r in rings]


def outline_km2(b: "Baseline", rings: list) -> float:
    """The size of one outline by its corners, holes left out."""
    xy = _plan(b, rings)
    return (abs(gis._signed_area(xy[0])) - sum(abs(gis._signed_area(h)) for h in xy[1:])) / 1e6


def project_area_km2(b: "Baseline") -> float:
    """The size of the project area, one figure for every page and report: each outline by its corners, and land that two outlines share
    counted once."""
    total = sum(outline_km2(b, p) for p in b.project_area)
    polys = [_plan(b, p) for p in b.project_area]
    boxes = [(*p[0].min(0), *p[0].max(0)) for p in polys]
    if any(p[0] < q[2] and q[0] < p[2] and p[1] < q[3] and q[1] < p[3] for i, p in enumerate(boxes) for q in boxes[:i]):
        lo, hi = np.min([q[:2] for q in boxes], 0), np.max([q[2:] for q in boxes], 0)
        X, Y = np.meshgrid(*(lo[k] + (np.arange(300) + 0.5) / 300 * (hi[k] - lo[k]) for k in (0, 1)))
        times = sum(_in_poly(X.ravel(), Y.ravel(), p).astype(int) for p in polys)
        if times.sum():
            total *= float((times > 0).sum()) / float(times.sum())
    return total


def km2_text(v: float) -> str:
    """An area in words: one decimal from 10 km² up, two below. The project area is written by this everywhere."""
    return f"{v:,.1f}" if v >= 9.995 else f"{v:.2f}"


COMPASS = ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")
SMALL_M = 200.0                          # an area smaller than this across is told by its middle, as a house is


def middle(b: "Baseline") -> tuple | None:
    """The middle of the project area in metres of the baseline's plan: places are told from there. None without an area."""
    polys = [_plan(b, p)[0] for p in b.project_area or []]
    sums = np.zeros(3)
    for r in polys:
        x, y = r[:, 0], r[:, 1]
        cross = x[:-1] * y[1:] - x[1:] * y[:-1]
        a = cross.sum() / 2.0
        if a:
            sums += np.sign(a) * np.array([((x[:-1] + x[1:]) * cross).sum() / 6.0, ((y[:-1] + y[1:]) * cross).sum() / 6.0, a])
    return (float(sums[0] / sums[2]), float(sums[1] / sums[2])) if sums[2] > 0 else None


def told(name: str, called: str, where: str) -> str:
    """A place in a sentence: what it is called or what it is, where it is, and its ID; the name alone where nothing more is known."""
    return f"{called}, {where} ({name})" if called and where else name


def whereabouts(b: "Baseline", it: "Item", centre: tuple | None = None) -> str:
    """Where a feature is, in words, from the middle of the project area: "1.2 km north-east of the middle of the site". A line is told
    by the point where it passes nearest, a large area by its near edge, and a small one, such as a house, by its own middle."""
    c = centre or middle(b)
    if c is None:
        return ""
    c, rings = np.array(c, dtype=float), _plan(b, it.coords if it.kind == "polygon" else [it.coords])
    wide = float(np.hypot(*(rings[0].max(0) - rings[0].min(0))))
    if it.kind == "point" or (it.kind == "polygon" and wide < SMALL_M):
        d, how = (rings[0].min(0) + rings[0].max(0)) / 2.0 - c, ""
    elif it.kind == "polygon" and _in_poly(c[:1], c[1:], rings)[0]:
        return "covering the middle of the site"
    else:
        near = []
        for r in rings:
            p, v = (r[:-1], np.diff(r, axis=0)) if len(r) > 1 else (r, np.zeros((1, 2)))
            L2 = (v ** 2).sum(1)
            t = np.clip(((c - p) * v).sum(1) / np.where(L2 > 0, L2, 1.0), 0.0, 1.0)
            q = p + t[:, None] * v - c
            near.append(q[int(np.argmin((q ** 2).sum(1)))])
        d, how = min(near, key=lambda q: float(q @ q)), "passing " if it.kind == "line" else "its near edge "
    m = float(np.hypot(*d))
    if m < 25:
        return "passing through the middle of the site" if it.kind == "line" else "in the middle of the site"
    far = f"{m / 1000:.1f} km" if m >= 995 else f"{round(m, -1):.0f} m"
    return f"{how}{far} {COMPASS[int(round(math.degrees(math.atan2(d[0], d[1])) / 45.0)) % 8]} of the middle of the site"


def _dist_to_polys(x, y, polys: list) -> np.ndarray:
    """Distance to the nearest polygon (0 inside); polys: lists of rings as x, y arrays."""
    d = np.full(np.shape(x), np.inf)
    for rings in polys:
        inside = _in_poly(x, y, rings)
        e = np.full(np.shape(x), np.inf)
        for r in rings:
            e = np.minimum(e, _dist_to_line(x, y, r))
        d = np.minimum(d, np.where(inside, 0.0, e))
    return d


def _self_crossing(xy: np.ndarray) -> bool:
    """Whether a closed ring crosses itself (segments that are not neighbours intersect)."""
    n = len(xy) - 1
    if n < 4 or n > 4000:
        return False
    a, b = xy[:-1], xy[1:]
    for i in range(n - 2):
        j = np.arange(i + 2, n if i > 0 else n - 1)
        if not len(j):
            continue
        p, r = a[i], b[i] - a[i]
        q, s = a[j], b[j] - a[j]
        den = r[0] * s[:, 1] - r[1] * s[:, 0]
        qp = q - p
        with np.errstate(divide="ignore", invalid="ignore"):
            t = (qp[:, 0] * s[:, 1] - qp[:, 1] * s[:, 0]) / den
            u = (qp[:, 0] * r[1] - qp[:, 1] * r[0]) / den
        hit = (np.abs(den) > 1e-12) & (t > 1e-9) & (t < 1 - 1e-9) & (u > 1e-9) & (u < 1 - 1e-9)
        if hit.any():
            return True
    return False


TAGS = {1: "1A", 2: "1B"}                                    # the two stages of the baseline studies: from the desk, and checked in the field
STAGE = {1: "Baseline studies, desk", 2: "Baseline studies, field"}


def parse_name(name: str) -> dict | None:
    """What a file name says. n: 1 for a baseline made from the desk (Baseline1A, or Baseline1 of format 1), 2 for one checked in the
    field (Baseline1B, or Baseline2 of format 1)."""
    m = NAME_RE.match(name)
    if not m:
        return None
    tag = m.group("n").upper()
    return {"date": m.group("date"), "code": m.group("code"), "n": {"1A": 1, "1B": 2}.get(tag) or int(tag), "rev": int(m.group("rev")),
            "ext": m.group("ext").lower(), **({"format": 2} if tag in ("1A", "1B") else {})}


_READ: dict = {}                         # the last baselines read, each as it came out of its file


def read_again(path, mark: str) -> Baseline:
    """read() of a project's own baseline, for the many who ask for it in a moment: one map asks four times, and a file of some hundred
    features takes a third of a second each time. mark: what tells this content of the file from another one. Everybody gets a copy
    of his own, to change as he likes."""
    key = (str(path), mark)
    kept = _READ.get(key) if mark else None
    if kept is None:
        b = read(path, check_name=False)
        if not mark:
            return b
        kept = pickle.dumps(b, protocol=pickle.HIGHEST_PROTOCOL)
        for old in list(_READ)[:-3]:
            _READ.pop(old, None)
        _READ[key] = kept
    return pickle.loads(kept)            # noqa: S301  (written two lines above, in this memory)


def read(path, check_name: bool = True) -> Baseline:
    """Read and check a baseline file. Never raises for a problem of the file: every problem is in the check list
    (b.issues), and b.ok says whether it can be used. check_name=False for a copy the project has renamed."""
    p = Path(path)
    b = Baseline(path=p)
    if p.suffix.lower() not in FILE_TYPES:
        b.add("error", "E01", f"A baseline is one file: a zip of shapefiles, a GeoPackage (.gpkg) or a KMZ. {p.name} is "
                              "not one of them." + (" Zip the .shp file with its .shx, .dbf and .prj parts and the other "
                                                    "layers." if p.suffix.lower() == ".shp" else ""))
        return b
    if check_name:
        nm = parse_name(p.name)
        if nm is None:
            b.add("error", "E02", f"The file name {p.name} does not follow the rule YYYYMMDD_CODE_Baseline1A_RevNN "
                                  "(Baseline1B once it is checked in the field), for example 20260610_XX001_Baseline1B_Rev03.zip: the date of the newest "
                                  "change, the project code, the baseline and its revision. Files named Baseline1 or Baseline2 are read as before.")
        else:
            try:
                d = _dt.datetime.strptime(nm["date"], "%Y%m%d").date()
                if d > _dt.date.today() + _dt.timedelta(days=1):
                    b.add("error", "E02", f"The date in the file name, {d:%d %B %Y}, is in the future.")
            except ValueError:
                b.add("error", "E02", f"The date in the file name, {nm['date']}, is not a date (YYYYMMDD).")
            b.name = nm
    try:
        layers = gis.read_layers(p)
    except gis.GisError as e:
        b.add("error", "E03", f"The file cannot be read: {e}.")
        return b
    if not layers:
        b.add("error", "E03", "The file holds no layers (no shapefile, GeoPackage table or KML folder).")
        return b
    roles: dict = {}
    for lay in layers:
        role = role_of(lay.name)
        info = {"name": lay.name, "role": role, "geometry": lay.geometry, "features": len(lay.features),
                "records": lay.records, "crs": lay.crs.name if lay.crs else None, "source": lay.source}
        b.layers.append(info)
        for q in lay.problems:
            b.add(q["level"], q["code"], q["text"], lay.name)
        if role is None:
            b.add("error", "E06", f"Layer {lay.name} is not one of the layers of a baseline. Name each layer after its "
                                  "role: ProjectArea, StudyArea, Point, Line, Polygon or Receptor (and Exclusion, Buffer "
                                  "or Survey). Contours, photos and other files are not part of the baseline file.",
                  lay.name)
            continue
        if role in roles:
            b.add("error", "E07", f"Layers {roles[role].name} and {lay.name} are both the {ROLE_LABEL[role]} layer. A "
                                  "baseline file holds one revision of each layer: take the older one out.", lay.name)
            continue
        roles[role] = lay
        if lay.records == 0 and not lay.features:
            b.add("warning", "W13", "The layer is empty: leave it out of the file.", lay.name)
            continue
        bad = {f.kind for f in lay.features} - ROLE_GEOMETRY[role]
        if bad:
            b.add("error", "E09", f"Layer {lay.name} is the {ROLE_LABEL[role]} layer but holds "
                                  f"{' and '.join(sorted(bad))} features: it takes "
                                  f"{' or '.join(sorted(ROLE_GEOMETRY[role]))} features only.", lay.name)
    if "project_area" not in roles or not any(f.kind == "polygon" for f in roles["project_area"].features):
        b.add("error", "E08", "There is no project area: a ProjectArea layer with the outline of the land the project "
                              "can use.")
        return b
    b.project_area = [f.coords for f in roles["project_area"].features if f.kind == "polygon"]
    b.areas = _area_rows(roles["project_area"])
    b.about = _about(p)
    named = parse_name(p.name)
    b.format = named.get("format", 1) if named else (2 if b.about.get("baseline_format") == 2 else 1)      # a file of another name: the careful reading, with the distances of format 1
    pts = np.array([pt for poly in b.project_area for pt in poly[0]])
    b.origin = (float(pts[:, 0].mean()), float(pts[:, 1].mean()))
    for i, poly in enumerate(b.project_area, 1):
        _check_polygon(b, poly, roles["project_area"].name, f"outline {i}")
    if "study_area" in roles and any(f.kind == "polygon" for f in roles["study_area"].features):
        b.study_area = [f.coords for f in roles["study_area"].features if f.kind == "polygon"]
        _check_study_area(b, roles["study_area"].name)
    else:
        b.study_made = True
        b.add("warning", "W16", f"There is no study area: the area within {STUDY_KM:g} km of the project area is used.")
    # features
    for role in ("point", "line", "polygon", "receptor"):
        if role in roles:
            _read_items(b, roles[role], role)
    for role, attr in (("exclusion", "given_exclusion"), ("buffer", "given_buffer")):
        if role in roles:
            setattr(b, attr, [f for f in roles[role].features])
    if "survey" in roles:
        km = 0.0
        for f in roles["survey"].features:
            if f.kind == "line" and len(f.coords) > 1:
                x, y = b.xy(*np.array(f.coords).T)
                km += float(np.hypot(np.diff(x), np.diff(y)).sum()) / 1000.0
        b.survey, b.survey_km = list(roles["survey"].features), km
        b.add("info", "W14", f"Survey layer {roles['survey'].name}: {km:.1f} km of tracks, kept as the record of the field "
                             "work and not used for siting.", roles["survey"].name)
    for it in b.items:
        it.fmt = b.format
    _check_items(b)
    _check_given(b)
    if not b.receptor_items():
        b.add("warning", "W18", "No feature is a receptor (a home or other place where people live or work): the noise and flicker screening will "
                                "have nothing to assess. Add a Receptor layer, or set Receptor to yes where it applies.")
    if b.name.get("n") == 2 and not any(i.status for i in b.items):
        b.add("warning", "W19", "This baseline is checked in the field by its name, but no feature has a Status: record for each "
                                "whether it was verified, changed, not found or not visited.")
    return b


def _area_rows(lay) -> list:
    """What the file says of each outline of the project area: whose land it is and who must agree, "" where it does not say."""
    fm, out = _field_map(lay.fields), []

    def of(f, role):
        return str(f.props.get(fm[role]) or "").strip() if fm.get(role) else ""
    for i, f in enumerate((f for f in lay.features if f.kind == "polygon"), 1):
        out.append({"id": of(f, "id") or f"PA{i}", "name": of(f, "name"), "source": of(f, "source"), "notes": of(f, "notes"), "date": _date(of(f, "date")),
                    "tenure": _tenure(of(f, "tenure")), "agree": of(f, "agree"), "asked": _asked(of(f, "asked"))})
    return out


def _about(path: Path) -> dict:
    """What the program wrote beside the layers of a file it made (baseline.json in the zip); {} for any other file."""
    if path.suffix.lower() != ".zip":
        return {}
    try:
        with zipfile.ZipFile(path) as z:
            name = next((n for n in z.namelist() if n.rsplit("/", 1)[-1] == ABOUT), None)
            d = json.loads(z.read(name).decode("utf-8")) if name else {}
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, zipfile.BadZipFile):
        return {}


def _check_polygon(b: Baseline, rings: list, layer: str, fid: str) -> bool:
    if not rings or len({tuple(p) for p in rings[0]}) < 3:
        b.add("error", "E13", "The outline has fewer than three distinct corners.", layer, fid)
        return False
    xy = np.column_stack(b.xy(*np.array(rings[0]).T))
    if abs(gis._signed_area(xy)) < 1.0:
        b.add("error", "E13", "The outline has no area.", layer, fid)
        return False
    for r in rings:
        rxy = np.column_stack(b.xy(*np.array(r).T))
        if _self_crossing(rxy):
            b.add("error", "E13", "The outline crosses itself. Redraw it, or run Fix Geometries in QGIS.", layer, fid)
            return False
    return True


def _check_study_area(b: Baseline, layer: str) -> None:
    sa = [[np.column_stack(b.xy(*np.array(r).T)) for r in p] for p in b.study_area]
    pa_pts = np.vstack([np.column_stack(b.xy(*np.array(p[0]).T)) for p in b.project_area])
    # it must hold the project area and reach about 2 km beyond it
    inside = np.zeros(len(pa_pts), bool)
    for rings in sa:
        inside |= _in_poly(pa_pts[:, 0], pa_pts[:, 1], rings)
    if not inside.all():
        b.add("error", "E13", "The study area does not hold the whole project area.", layer)
        return
    edge = np.vstack([r for rings in sa for r in rings[:1]])
    d = _dist_to_polys(edge[:, 0], edge[:, 1], [[np.column_stack(b.xy(*np.array(r).T)) for r in p] for p in b.project_area])
    if d.min() < STUDY_KM * 1000.0 * 0.9:
        b.add("warning", "W16", f"The study area comes within {d.min() / 1000:.1f} km of the project area: it should reach "
                                f"at least {STUDY_KM:g} km round it, so that every home that could hear or see the turbines "
                                "is in the baseline.", layer)


def _read_items(b: Baseline, lay, role: str) -> None:
    fm = _field_map(lay.fields)
    used = set(fm.values())
    extra = [f for f in lay.fields if f not in used and _key(f) not in ("fid", "ogcfid", "objectid", "shapelength",
                                                                        "shapearea", "shapeleng", "area", "length")]
    if extra:
        b.add("info", "W15", f"Fields not used: {', '.join(extra[:8])}{' and more' if len(extra) > 8 else ''}.", lay.name)
    nb_metres = False                  # a NoBuild (or Exclusion) field of distances: the width of the no-build area
    if fm.get("nobuild") and not fm.get("nobuild_m"):
        nums = set()
        for f in lay.features:
            v = f.props.get(fm["nobuild"])
            try:
                nums.add(float(str(v).replace(",", ".")))
            except (TypeError, ValueError):
                pass
        if nums - {0.0, 1.0}:
            nb_metres = True
            fm["nobuild_m"] = fm.pop("nobuild")
            b.add("info", "W17", f"{fm['nobuild_m']} holds distances (such as {max(nums):g}): it is read as NoBuild_m, the width "
                                 "of the no-build area round each point or along each line, each side.", lay.name)
    cat_field = fm.get("category") or fm.get("description")
    if not cat_field and role != "receptor":
        b.add("error", "E10", "The layer has no Category field.", lay.name)
        return
    if not fm.get("category") and fm.get("description"):
        b.add("warning", "W01", f"Categories are read from the {fm['description']} field. Give each feature a Category "
                                "from the list, and its name in ID.", lay.name)
    by_name, closes, gen_ids = [], [], 0
    ids: dict = {}
    for f in lay.features:
        props = f.props
        raw_cat = props.get(cat_field) if cat_field else None
        raw_id = props.get(fm["id"]) if fm.get("id") else None
        fid = str(raw_id).strip() if raw_id not in (None, "") else ""
        cat, how = match_category(raw_cat)
        if raw_cat in (None, "") and role == "receptor":
            cat, how = "house", "exact"
            b.add("info", "W01", "A receptor point without a category is taken as a home.", lay.name, fid)
        if not fid:
            if how == "name" or (how == "close" and re.search(r"\d$", str(raw_cat).strip())):
                fid = str(raw_cat).strip()          # a name such as House_011, or Runofff_015 misspelt
            else:
                gen_ids += 1
                fid = f"{ROLE_LABEL[role][:2].upper()}{f.record:03d}" + (f"-{f.part}" if f.part else "")
        if how == "name":
            by_name.append(str(raw_cat))
        elif how in ("ends", "close"):
            closes.append((str(raw_cat), cat))
        if raw_cat in (None, "") and role != "receptor":
            b.add("error", "E10", "The feature has no category.", lay.name, fid)
            continue
        if cat is None:
            near = difflib.get_close_matches(_strip_number(_norm(raw_cat)), list(_ALIASES), n=3, cutoff=0.6)
            hint = f" Nearest in the list: {', '.join(BY_KEY[_ALIASES[n]].label for n in dict.fromkeys(near))}." if near else ""
            b.add("error", "E11", f"The category '{raw_cat}' is not in the list. Use one of the list, or Other with its "
                                  f"buffer in Buffer_m.{hint}", lay.name, fid)
            continue
        c = BY_KEY[cat]
        letter = KIND_LETTER[f.kind]
        if letter not in c.kinds and role != "receptor":       # a receptor point may stand for any category
            b.add("error", "E12", f"A {c.label.lower()} is drawn as a {KIND_WORD[letter]} here: it is drawn as "
                                  f"{' or '.join('an area' if k == 'A' else 'a ' + KIND_WORD[k] for k in c.kinds)}.",
                  lay.name, fid)
            continue
        if f.kind == "polygon" and not _check_polygon(b, f.coords, lay.name, fid):
            continue
        if f.kind == "line":
            xy = np.column_stack(b.xy(*np.array(f.coords).T)) if len(f.coords) else np.zeros((0, 2))
            if len(xy) < 2 or float(np.hypot(*np.diff(xy, axis=0).T).sum()) < 1.0:
                b.add("error", "E14", "The line has no length.", lay.name, fid)
                continue
        if f.closed_by_reader:
            b.add("warning", "W06", "The outline was not closed: it is closed from its last corner to its first.", lay.name, fid)
        buf = None
        if fm.get("buffer"):
            v = props.get(fm["buffer"])
            if v not in (None, ""):
                try:
                    buf = float(str(v).replace(",", "."))
                    if not (0.0 <= buf <= 20000.0):
                        raise ValueError
                except ValueError:
                    b.add("error", "E17", f"Buffer_m is '{v}': it takes a distance in metres from 0 to 20000.", lay.name, fid)
                    continue
        if cat in ("other", "own_zone") and buf is None:
            b.add("error", "E16", f"A feature of category {c.label} needs its buffer in Buffer_m.", lay.name, fid)
            continue
        nb = yes_no(props.get(fm["nobuild"])) if fm.get("nobuild") else None
        nb_m = None
        if fm.get("nobuild_m") and props.get(fm["nobuild_m"]) not in (None, ""):
            try:
                nb_m = float(str(props.get(fm["nobuild_m"])).replace(",", "."))
                if not (0.0 <= nb_m <= 5000.0):
                    raise ValueError
            except ValueError:
                b.add("warning", "W21", f"{fm['nobuild_m']} is '{props.get(fm['nobuild_m'])}': it takes a distance in metres from "
                                        "0 to 5000. It is not used.", lay.name, fid)
                nb_m = None
            if nb_m is not None and nb is None:
                nb = nb_m > 0 if nb_metres else (True if nb_m > 0 else None)
        rc = yes_no(props.get(fm["receptor"])) if fm.get("receptor") else None
        for fld, val in (("nobuild", nb), ("receptor", rc)):
            v = props.get(fm[fld]) if fm.get(fld) else None
            if v not in (None, "") and val is None:
                b.add("warning", "W21", f"{fm[fld]} is '{v}': it takes yes or no. The category's value is used.",
                      lay.name, fid)
        src, _known = _source(props.get(fm["source"]) if fm.get("source") else None)

        def said(what):
            return str(props.get(fm[what]) or "").strip() if fm.get(what) else ""
        b.items.append(Item(
            name=said("name"), given=said("source"), date=_date(props.get(fm["date"])) if fm.get("date") else "", tenure=_tenure(said("tenure")),
            agree=said("agree"), asked=_asked(said("asked")),
            role=role, layer=lay.name, kind=f.kind, coords=f.coords, category=cat, id=fid, source=src, buffer_file=buf,
            nobuild=c.nobuild if nb is None else nb, nobuild_m=nb_m if nb_m else None,
            receptor=(True if role == "receptor" else c.receptor) if rc is None else rc,
            notes=str(props.get(fm["notes"]) or "").strip() if fm.get("notes") else
            (str(props.get(fm["description"]) or "").strip() if fm.get("description") and fm.get("category") else ""),
            status=_status(props.get(fm["status"])) if fm.get("status") else "",
            photo=str(props.get(fm["photo"]) or "").strip() if fm.get("photo") else "", record=f.record))
        ids.setdefault(fid, []).append(f.record)
    if by_name:
        ex = ", ".join(dict.fromkeys(by_name[:3]))
        b.add("warning", "W01", f"{len(by_name)} categories are read from feature names (such as {ex}): the names are "
                                "kept as IDs. Give the category alone in Category.", lay.name)
    seen: dict = {}
    for raw, cat in closes:                       # one warning a word, however many features carry it
        seen.setdefault((_strip_number(_norm(raw)), cat), []).append(raw)
    for (_, cat), raws in seen.items():
        many = f" ({len(raws)} features, such as {raws[0]})" if len(raws) > 1 else ""
        b.add("warning", "W02", f"'{re.sub(r'[ _-]*[0-9]+$', '', raws[0]) or raws[0]}'{many} is not a category of the list: it is "
                                f"read as {BY_KEY[cat].label}. Use the list's name, or Other with its buffer in Buffer_m.", lay.name)
    if gen_ids:
        b.add("warning", "W03", f"{gen_ids} features have no ID: they are numbered from their record.", lay.name)
    dup = {k: v for k, v in ids.items() if len(set(v)) > 1}
    if dup and role != "receptor":
        ex = ", ".join(list(dup)[:4])
        b.add("warning", "W04", f"{len(dup)} IDs are used by more than one feature ({ex}): each feature needs its own ID. "
                                "They are kept as parts of one feature.", lay.name)
    if not fm.get("source"):
        b.add("warning", "W05", "The layer has no Source field: say where each feature comes from (satellite imagery, "
                                "field visit, drone survey, topographic survey or public data).", lay.name)
    else:
        missing = sum(1 for i in b.items if i.layer == lay.name and not i.source)
        odd = sorted({i.source for i in b.items if i.layer == lay.name and i.source and not any(
            i.source.startswith(n) for n, _ in SOURCES)})
        if missing:
            b.add("warning", "W05", f"{missing} features have no Source.", lay.name)
        if odd:
            b.add("warning", "W05", f"Sources not in the list: {', '.join(odd[:4])}.", lay.name)


def _check_items(b: Baseline) -> None:
    pa = [[np.column_stack(b.xy(*np.array(r).T)) for r in p] for p in b.project_area]
    far = []
    for it in b.items:
        pts = it.coords[0] if it.kind == "polygon" else it.coords
        x, y = b.xy(*np.array(pts).T)
        d = float(np.min(_dist_to_polys(np.atleast_1d(x), np.atleast_1d(y), pa)))
        if d > MAX_KM * 1000.0:
            far.append(it)
            b.add("error", "E15", f"The feature lies {d / 1000:.0f} km from the project area: its coordinates are wrong "
                                  "(another coordinate system, or latitude and longitude swapped).", it.layer, it.id)
    for it in far:
        b.items.remove(it)
    # outside the study area
    outside = []
    for it in b.items:
        pts = it.coords[0] if it.kind == "polygon" else it.coords
        lat, lon = np.array(pts).T
        if not b.in_study_area(lat, lon).any() and not (it.fmt >= 2 and it.category in ASK_FIRST):       # those are kept from far, to be asked about
            outside.append(it)
    if outside:
        b.add("warning", "W07", f"{len(outside)} features lie wholly outside the study area (such as "
                                f"{', '.join(i.id for i in outside[:3])}): they are used, but check them.")
    # receptors: one per ID
    groups: dict = {}
    for it in b.items:
        if it.role == "receptor":
            groups.setdefault(base_id(it.id), []).append(it)
    many = {k: v for k, v in groups.items() if len(v) > 1}
    if many:
        k, v = max(many.items(), key=lambda kv: len(kv[1]))
        corners = len(v) >= 4             # four or more points to one ID: the corners of an outline, as a rule
        b.add("warning" if corners else "info", "W08",
              f"{sum(len(v) for v in many.values())} receptor points share {len(many)} IDs ({k} has {len(v)}): each ID is one "
              "receptor, assessed at its point nearest the turbines."
              + (" Points at the corners of outlines are not receptors: draw one point for each home, on the side facing the "
                 "site." if corners else ""))
    outlines = [i for i in b.items if i.receptor and i.kind == "polygon" and i.role != "receptor"]
    pts_ids = set(groups)
    lonely = [i for i in outlines if base_id(i.id) not in pts_ids]
    if lonely:
        b.add("info", "W09", f"{len(lonely)} receptor outlines have no receptor point (such as "
                             f"{', '.join(i.id for i in lonely[:3])}): each is assessed at the point of its outline "
                             "nearest the turbines.")
    # buffers that differ inside a category
    by_cat: dict = {}
    for it in b.items:
        if it.buffer_file is not None:
            by_cat.setdefault(it.category, set()).add(round(it.buffer_file, 1))
    for cat, vals in by_cat.items():
        if len(vals) > 1:
            b.add("warning", "W12", f"{BY_KEY[cat].label}: the file gives buffers of "
                                    f"{', '.join(f'{v:g}' for v in sorted(vals))} m. If one rule applies, give one value.")


def _check_given(b: Baseline) -> None:
    """A given Buffer layer must hold every no-build feature and every receptor (the mistake the micrositing teams
    meet most: a river or a power line left out of it)."""
    if not b.given_buffer:
        return
    polys = [[np.column_stack(b.xy(*np.array(r).T)) for r in f.coords] for f in b.given_buffer if f.kind == "polygon"]
    left = []
    for it in b.items:
        if not (it.nobuild or it.receptor):
            continue
        pts = np.array([p for r in (it.coords if it.kind == "polygon" else [it.coords]) for p in r])
        x, y = b.xy(*pts.T)
        inside = np.zeros(len(pts), bool)
        for rings in polys:
            inside |= _in_poly(np.atleast_1d(x), np.atleast_1d(y), rings)
        if not inside.all():                                # an area drawn along the feature's own outline is off by its tracing
            inside |= _dist_to_polys(np.atleast_1d(x), np.atleast_1d(y), polys) <= 10.0
        if not inside.all():
            left.append(it.id)
    if left:
        b.add("warning", "W11", f"The Buffer layer given leaves out all or part of {len(left)} no-build features or "
                                f"receptors (such as {', '.join(left[:4])}). Bohemian Wind draws the buffers from each "
                                "feature itself; the layer given is only compared.")


def base_id(fid: str) -> str:
    """The receptor an ID belongs to: 'House_011-3-3' belongs to 'House_011'."""
    return re.sub(r"(?:[-–]\d+)+$", "", str(fid).strip()) or str(fid)


# ---------- buffers, for step 4 ----------

def buffer_of(it: Item, overrides: dict | None, tip_m: float, rotor_m: float) -> tuple:
    """(buffer in metres, where it comes from: 'yours', 'file', 'default', 'kept' or 'not known'). 'kept': the starting distance of
    format 1, held on by a project made before format 2. 'not known': nobody has given a distance and none is proposed; the metres are
    then 0 and mean nothing: what is not known takes no land round the feature and is never shown as clear."""
    ov = (overrides or {}).get(it.category)
    if ov not in (None, ""):
        return float(ov), "yours"
    if it.buffer_file is not None:
        return float(it.buffer_file), "file"
    if it.fmt >= 2 and it.category in ASK_FIRST:
        kept = getattr(overrides, "start", {}).get(it.category)
        return (0.0, "not known") if kept is None else (float(kept), "kept")
    if it.category in getattr(overrides, "open", ()):
        return 0.0, "not known"
    return float(buffer_rule_m(BY_KEY[it.category].buffer, tip_m, rotor_m) or 0.0), "default"


def replaced(b: Baseline, overrides: dict | None) -> list:
    """The features whose own distance, in the file, is larger than the value set for their category in the project. The
    category's value is the one used (buffer_of), so each is named: [{"id", "name", "category", "label", "where", "own_m", "used_m"}]."""
    out, centre = [], middle(b)
    for it in b.items:
        ov = (overrides or {}).get(it.category)
        if ov in (None, "") or it.buffer_file is None or float(it.buffer_file) <= float(ov):
            continue
        out.append({"id": it.id, "name": it.name, "category": it.category, "label": BY_KEY[it.category].label, "where": whereabouts(b, it, centre),
                    "own_m": float(it.buffer_file), "used_m": float(ov)})
    return sorted(out, key=lambda r: (-(r["own_m"] - r["used_m"]), r["label"], r["id"]))


def replaced_text(rows: list, most: int = 6) -> str:
    """The warning for replaced(), naming the features."""
    if not rows:
        return ""
    each = "; ".join(f"{said(r['name'], r['label'], r['where'])}: {r['own_m']:,.0f} m of its own, {r['used_m']:,.0f} m used" for r in rows[:most])
    n = len(rows)
    return (f"A smaller value set for a category takes the place of the larger distance that {'this feature gives' if n == 1 else f'{n} features give'} "
            f"for {'itself' if n == 1 else 'themselves'}. {each[0].upper() + each[1:]}" + (f"; and {n - most} more" if n > most else "")
            + ". Empty the category's value to keep each feature's own.")


def categories_used(b: Baseline, overrides: dict | None, tip_m: float, rotor_m: float) -> list:
    """One row a category of the baseline: how many features, the buffers used and where they come from."""
    rows = []
    for c in CATEGORIES:
        its = [i for i in b.items if i.category == c.key]
        if not its:
            continue
        vals = [buffer_of(i, overrides, tip_m, rotor_m) for i in its]
        bufs = sorted({round(v, 1) for v, s in vals if s != "not known"})
        frm = sorted({s for _, s in vals})
        fmt = max(i.fmt for i in its)
        rows.append({"key": c.key, "label": c.label, "group": c.group, "n": len(its),
                     "receptors": sum(1 for i in its if i.receptor), "nobuild": sum(1 for i in its if i.nobuild),
                     "buffers_m": bufs, "from": frm[0] if len(frm) == 1 else "mixed",
                     "default": start_text(c.key, fmt), "default_m": None if fmt >= 2 and c.key in ASK_FIRST else round(buffer_rule_m(c.buffer, tip_m, rotor_m) or 0.0, 1),
                     "yours": (overrides or {}).get(c.key), "not_known": sum(1 for _, s in vals if s == "not known"), "ask_first": c.key in ASK_FIRST, "format": fmt})
    return rows


def window_mask(it: Item, grid, buf: float) -> tuple | None:
    """The cells of the grid one feature rules out: (rows, columns, cells of that window), or None where it rules out
    none. Its own area when it is drawn as one, and everything within its distance; a line or a point on which nothing may
    be built is at least NoBuild_m wide each side, or 5 m."""
    from .constraints import Feature, _window, near_line, polygon_mask
    if buf <= 0 and not it.nobuild:
        return None
    reach = max(buf, 0.0) if it.kind == "polygon" else max(buf, it.nobuild_m or 5.0)
    rings = it.coords if it.kind == "polygon" else [it.coords]
    xy = np.vstack([np.column_stack(grid.to_xy([p[0] for p in r], [p[1] for p in r])) for r in rings if len(r)])
    r0, r1, c0, c1 = _window(grid, xy[:, 0].min() - reach, xy[:, 0].max() + reach, xy[:, 1].min() - reach, xy[:, 1].max() + reach)
    if r1 <= r0 or c1 <= c0:
        return None
    part = _Part(grid, r0, r1, c0, c1)
    if it.kind == "polygon":
        m = polygon_mask(part, Feature("polygon", it.coords))
        if buf > 0:
            for ring in it.coords:
                m |= near_line(part, Feature("line", list(ring)), buf)
    elif it.kind == "line":
        m = near_line(part, Feature("line", it.coords), reach)
    else:
        X, Y = np.meshgrid(part.x, part.y)
        m = (X - xy[0, 0]) ** 2 + (Y - xy[0, 1]) ** 2 <= reach ** 2
    return slice(r0, r1), slice(c0, c1), m


class _Part:
    """A window of a grid, for the rules that ask a grid where its cells are."""

    def __init__(self, grid, r0: int, r1: int, c0: int, c1: int):
        self.x, self.y, self.to_xy, self.res = grid.x[c0:c1], grid.y[r0:r1], grid.to_xy, grid.res
        self.shape = (r1 - r0, c1 - c0)


def siting_layers(b: Baseline, grid, tip_m: float, rotor_m: float, overrides: dict | None = None) -> list:
    """The rules a baseline adds to step 4: one (label, mask of ruled-out cells) a category, in the list's order.
    A feature rules out its own area when nothing may be built on it, and everything within its buffer."""
    out = []
    for c in CATEGORIES:
        its = [i for i in b.items if i.category == c.key]
        if not its:
            continue
        mask = np.zeros(grid.shape, bool)
        bufs, n_used, unknown = set(), 0, 0
        for it in its:
            buf, src = buffer_of(it, overrides, tip_m, rotor_m)
            unknown += src == "not known"
            if buf <= 0 and not it.nobuild:
                continue
            n_used += 1
            bufs.add(round(buf, 1))
            got = window_mask(it, grid, buf)
            if got is not None:
                mask[got[0], got[1]] |= got[2]
        if not n_used:
            continue
        bt = (f"{min(bufs):g} m" if len(bufs) == 1 else f"{min(bufs):g} to {max(bufs):g} m") if max(bufs) > 0 else "no buffer"
        if unknown:
            bt = "its own ground only, distance not known" if unknown == n_used else f"{bt}; distance not known for {unknown}"
        out.append((f"{c.label}: {bt} ({n_used})", mask))
    return out


# ---------- receptors, for step 5 ----------

def _densify(xy: np.ndarray, step: float = 20.0) -> np.ndarray:
    out = [xy[:1]]
    for a, bb in zip(xy[:-1], xy[1:]):
        n = max(1, int(np.ceil(np.hypot(*(bb - a)) / step)))
        t = np.linspace(0, 1, n + 1)[1:, None]
        out.append(a + t * (bb - a))
    return np.vstack(out)


def receptor_groups(b: Baseline) -> list:
    """One entry a receptor: {"id", "category", "points": [(lat, lon), ...]} (an outline gives its edge)."""
    groups: dict = {}
    outlines = []
    for it in b.items:
        if not it.receptor:
            continue
        key = base_id(it.id) if it.role == "receptor" else it.id
        g = groups.setdefault(key, {"id": key, "category": it.category, "points": [], "outline": None, "source": it.source, "given": it.given, "called": ""})
        g["called"] = g["called"] or it.name
        if it.kind == "point":
            g["points"].append(tuple(it.coords[0]))
        elif it.kind == "polygon":
            xy = np.column_stack(b.xy(*np.array(it.coords[0]).T))
            lat, lon = b.latlon(*_densify(xy).T)
            g["points"].extend(zip(lat.tolist(), lon.tolist()))
            g["outline"] = xy
            g["category"] = it.category
            outlines.append(key)
        else:
            xy = np.column_stack(b.xy(*np.array(it.coords).T))
            lat, lon = b.latlon(*_densify(xy).T)
            g["points"].extend(zip(lat.tolist(), lon.tolist()))
    # receptor points named differently but standing on an outline: the same receptor
    loose = [k for k, g in groups.items() if g["outline"] is None and g["points"]]
    if loose and outlines:                     # every point against each outline at once; the first outline that holds all points of a receptor has it
        x, y = b.xy(*np.array([p for k in loose for p in groups[k]["points"]]).T)
        first = np.concatenate([[0], np.cumsum([len(groups[k]["points"]) for k in loose])[:-1]]).astype(int)
        stands = np.full(len(loose), -1)
        for j, ok_ in enumerate(outlines):
            o = groups[ok_]["outline"]
            on = np.logical_and.reduceat(_in_poly(x, y, [o]) | (_dist_to_line(x, y, o) <= MERGE_M), first)
            stands[(stands < 0) & on] = j
        for key, j in zip(loose, stands.tolist()):
            if j >= 0:
                g, to = groups.pop(key), groups[outlines[j]]
                to["points"].extend(g["points"])
                to["called"] = to["called"] or g["called"]
    return [g for g in groups.values() if g["points"]]


def receptor_rows(b: Baseline, to_xy, turbines_xy=None) -> list:
    """Receptors as step 4 and 5 take them (name, lat, lon, x, y, source, category): each at its point nearest the
    turbines when they are given, else at the middle of its points. "name" is the ID; "called" and "where" say it in words."""
    rows, centre = [], middle(b)
    T = None if turbines_xy is None or not len(turbines_xy) else np.asarray(turbines_xy, dtype=float).reshape(-1, 2)
    for g in receptor_groups(b):
        pts = np.array(g["points"], dtype=float)
        x, y = to_xy(pts[:, 0], pts[:, 1])
        x, y = np.atleast_1d(np.asarray(x, dtype=float)), np.atleast_1d(np.asarray(y, dtype=float))
        if T is not None:
            d = np.min(np.hypot(x[:, None] - T[None, :, 0], y[:, None] - T[None, :, 1]), axis=1)
            k = int(np.argmin(d))
            lat, lon, px, py = pts[k, 0], pts[k, 1], x[k], y[k]
        else:
            lat, lon = float(pts[:, 0].mean()), float(pts[:, 1].mean())
            px, py = to_xy(lat, lon)
        rows.append({"name": g["id"], "lat": float(lat), "lon": float(lon), "x": float(px), "y": float(py),
                     "source": "baseline", "category": BY_KEY[g["category"]].label, "n_points": len(g["points"]),
                     "feature_source": g.get("source", ""), "given": g.get("given", ""), "use_known": g["category"] != "building_unknown",
                     "called": g["called"], "where": whereabouts(b, Item("point", "", "point", [(float(lat), float(lon))], g["category"], g["id"]), centre)})
    return rows


def home_told(r: dict) -> str:
    """A home of a result in words: one of a baseline by its name or what it is, with where it is and its ID; any other by the name
    it has in its own file."""
    return f"{said(r.get('called') or '', r['what'], r['where'])} ({r['name']})" if r.get("where") and r.get("what") else str(r["name"])


# ---------- exclusion and buffer areas as polygons ----------

MOST_CELLS = 9e6                         # of the grid the areas are traced on


def _stretches(xs: np.ndarray, ys: np.ndarray, ring: np.ndarray, reach: float):
    """(rows, columns, distance) for each stretch of a line, in the window of the cells that lie within reach of it: a line of many
    kilometres and corners costs little that way."""
    for a, b in zip(ring[:-1], ring[1:]) if len(ring) > 1 else [(ring[0], ring[0])]:
        c0, c1 = np.searchsorted(xs, min(a[0], b[0]) - reach), np.searchsorted(xs, max(a[0], b[0]) + reach) + 1
        r0, r1 = np.searchsorted(ys, min(a[1], b[1]) - reach), np.searchsorted(ys, max(a[1], b[1]) + reach) + 1
        x, y = xs[c0:c1], ys[r0:r1]
        if len(x) and len(y):
            yield slice(r0, r1), slice(c0, c1), _seg_dist(np.broadcast_to(x, (len(y), len(x))), np.broadcast_to(y[:, None], (len(y), len(x))), a, b)


def site_frame(b: Baseline, boxes: list, pad: float) -> tuple | None:
    """(west, east, south, north) round the study area, and round every feature that is no larger than it: where a road or a line
    across half a country would make the grid too coarse to draw the site, only this much of it is drawn."""
    polys = b.study_area or b.project_area
    if not polys:
        return None
    pts = np.array([q for p in polys for q in p[0]])
    x, y = b.xy(pts[:, 0], pts[:, 1])
    w = [x.min(), x.max(), y.min(), y.max()]
    most = max(w[1] - w[0], w[3] - w[2])
    for q in boxes:
        if q[1] - q[0] <= most and q[3] - q[2] <= most and q[0] <= w[1] + most and q[1] >= w[0] - most and q[2] <= w[3] + most and q[3] >= w[2] - most:
            w = [min(w[0], q[0]), max(w[1], q[1]), min(w[2], q[2]), max(w[3], q[3])]
    return w[0] - pad, w[1] + pad, w[2] - pad, w[3] + pad


def _field_slack(b: Baseline, overrides, tip_m, rotor_m, nobuild_only: bool, res: float, pad: float) -> tuple:
    """How far each cell of a grid lies outside every feature with its distance (negative: inside one). Right next to the line where
    it is 0, which is all that is read of it."""
    feats = []
    for it in b.items:
        buf, _ = buffer_of(it, overrides, tip_m, rotor_m)
        if nobuild_only:
            if not it.nobuild:
                continue
            buf = 0.0
        elif buf <= 0 and not it.nobuild:
            continue
        rings = [np.column_stack(b.xy(*np.array(r).T)) for r in (it.coords if it.kind == "polygon" else [it.coords])]
        every = np.concatenate(rings)
        box = (every[:, 0].min() - buf, every[:, 0].max() + buf, every[:, 1].min() - buf, every[:, 1].max() + buf)
        feats.append((it, buf, rings, box))
    if not feats:
        return None
    a = np.array([f[3] for f in feats])
    x0, x1, y0, y1 = a[:, 0].min() - pad, a[:, 1].max() + pad, a[:, 2].min() - pad, a[:, 3].max() + pad
    if (x1 - x0) / res * (y1 - y0) / res > 12.0 * MOST_CELLS:             # the grid would be more than three times coarser than asked for
        w = site_frame(b, [f[3] for f in feats], pad)
        if w:
            x0, x1, y0, y1 = max(x0, w[0]), min(x1, w[1]), max(y0, w[2]), min(y1, w[3])
    while (x1 - x0) / res * (y1 - y0) / res > MOST_CELLS:
        res *= 1.5
    xs, ys = np.arange(x0, x1 + res, res), np.arange(y0, y1 + res, res)
    S = np.full((len(ys), len(xs)), np.inf)
    for it, buf, xy, _ in feats:
        eff = buf if buf > 0 else (it.nobuild_m or (FEATURE_HALF_M if it.kind != "polygon" else 0.0))
        if it.kind != "polygon":
            for r in xy:
                for rows, cols, d in _stretches(xs, ys, r, eff + 2 * res):
                    S[rows, cols] = np.minimum(S[rows, cols], d - eff)
            continue
        bx0, bx1 = min(r[:, 0].min() for r in xy) - eff - 2 * res, max(r[:, 0].max() for r in xy) + eff + 2 * res
        by0, by1 = min(r[:, 1].min() for r in xy) - eff - 2 * res, max(r[:, 1].max() for r in xy) + eff + 2 * res
        x, y = xs[np.searchsorted(xs, bx0):np.searchsorted(xs, bx1) + 1], ys[np.searchsorted(ys, by0):np.searchsorted(ys, by1) + 1]
        if not len(x) or not len(y):
            continue
        d = np.full((len(y), len(x)), np.inf)
        for r in xy:
            for rows, cols, e in _stretches(x, y, r, eff + 2 * res):
                d[rows, cols] = np.minimum(d[rows, cols], e)
        X, Y = np.meshgrid(x, y)
        d = np.where(_in_poly(X.ravel(), Y.ravel(), xy).reshape(X.shape), -np.minimum(d, 1e8), d)
        rows, cols = slice(np.searchsorted(ys, by0), np.searchsorted(ys, by0) + len(y)), slice(np.searchsorted(xs, bx0), np.searchsorted(xs, bx0) + len(x))
        S[rows, cols] = np.minimum(S[rows, cols], d - eff)
    return xs, ys, S


def area_polygons(b: Baseline, overrides=None, tip_m: float = 200.0, rotor_m: float = 160.0,
                  nobuild_only: bool = False, res: float = 5.0) -> list:
    """The buffer area (every feature with its buffer, united) or, with nobuild_only, the exclusion area (the
    no-build features themselves), as polygons in latitude and longitude, traced on a grid of res metres.
    Where the features reach so far that the grid would have to be coarser, only the site and what lies round it is drawn."""
    import contourpy
    got = _field_slack(b, overrides, tip_m, rotor_m, nobuild_only, res, pad=4 * res)
    if got is None:
        return []
    xs, ys, S = got
    S = np.where(np.isfinite(S), S, 1e9)
    gen = contourpy.contour_generator(xs, ys, S, fill_type=contourpy.FillType.OuterCode)
    polys, codes = gen.filled(-1e12, 0.0)
    out = []
    for pts, cd in zip(polys, codes):
        starts = list(np.nonzero(cd == 1)[0]) + [len(pts)]
        rings = []
        for s, e in zip(starts[:-1], starts[1:]):
            r = pts[s:e]
            if len(r) >= 4:
                lat, lon = b.latlon(r[:, 0], r[:, 1])
                ring = [(float(a), float(c)) for a, c in zip(lat, lon)]
                if ring[0] != ring[-1]:
                    ring.append(ring[0])
                rings.append(ring)
        if rings:
            out.append(rings)
    return out


# ---------- the check list ----------

LEVEL_WORD = {"error": "Error", "warning": "Warning", "info": "Note"}
FROM_WORD = {"yours": "yours", "file": "file", "default": "default", "kept": "working value of the earlier format", "not known": "not known", "mixed": "mixed"}


def summary(b: Baseline, overrides=None, tip_m: float = 200.0, rotor_m: float = 160.0) -> dict:
    groups = receptor_groups(b) if b.items else []
    return {"file": b.path.name, "format": str(b.format), "name": b.name, "ok": b.ok,
            "errors": len(b.errors), "warnings": len(b.warnings),
            "notes": sum(1 for i in b.issues if i["level"] == "info"),
            "layers": b.layers, "features": len(b.items), "receptors": len(groups),
            "project_area_km2": round(project_area_km2(b), 4) if b.project_area else None,
            "study_area_made": b.study_made, "survey_km": round(b.survey_km, 1),
            "categories": categories_used(b, overrides, tip_m, rotor_m) if b.items else [],
            "issues": b.issues}


def write_checklist(b: Baseline, folder, overrides=None, tip_m: float = 200.0, rotor_m: float = 160.0) -> dict:
    """baseline_check.md and baseline_check.csv in folder. Returns their paths."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    s = summary(b, overrides, tip_m, rotor_m)
    md = folder / "baseline_check.md"
    lines = [f"# Site baseline check: {b.path.name}", "",
             f"Checked {_dt.datetime.now():%d %B %Y %H:%M} by Bohemian Wind (baseline rules, format {b.format}). "
             f"{s['errors']} errors, {s['warnings']} warnings, {s['notes']} notes. "
             + ("The file can be used." if b.ok else "**The file cannot be used until the errors are put right.**"), "",
             "| Layer | Role | Geometry | Features | Coordinates |", "|---|---|---|---|---|"]
    for L in b.layers:
        lines.append(f"| {L['name']} | {ROLE_LABEL.get(L['role'], 'not recognised')} | {L['geometry']} | {L['features']} | "
                     f"{L['crs'] or 'unknown'} |")
    if s["categories"]:
        lines += ["", "| Category | Features | Receptors | No-build | Buffer used, m | From | Default |", "|---|---|---|---|---|---|---|"]
        for r in s["categories"]:
            used = ", ".join([*(f"{v:g}" for v in r["buffers_m"]), *(["not known: ask"] if r["not_known"] else [])])
            lines.append(f"| {r['label']} | {r['n']} | {r['receptors']} | {r['nobuild']} | {used} | {FROM_WORD[r['from']]} | {r['default']} |")
    lines += ["", "| Level | Rule | Layer | Feature | What |", "|---|---|---|---|---|"]
    order = {"error": 0, "warning": 1, "info": 2}
    for i in sorted(b.issues, key=lambda q: (order[q["level"]], q["code"])):
        lines.append(f"| {LEVEL_WORD[i['level']]} | {i['code']} | {i['layer']} | {i['id']} | {i['text'].replace('|', '/')} |")
    from .. import APP_NOTICE  # noqa: PLC0415
    lines += ["", "The default buffers are screening values chosen for Bohemian Wind, not any country's rules: the setbacks "
                  "that apply at the site come first. " + APP_NOTICE]
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cs = folder / "baseline_check.csv"
    with open(cs, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["level", "rule", "layer", "feature", "what"])
        for i in sorted(b.issues, key=lambda q: (order[q["level"]], q["code"])):
            w.writerow([i["level"], i["code"], i["layer"], i["id"], i["text"]])
    return {"md": md, "csv": cs}


def first_errors(b: Baseline, n: int = 5) -> str:
    errs = b.errors
    out = "; ".join(f"{e['code']}{' ' + e['layer'] if e['layer'] else ''}{' ' + e['id'] if e['id'] else ''}: {e['text']}"
                    for e in errs[:n])
    return out + (f"; and {len(errs) - n} more" if len(errs) > n else "")


# ---------- writing a baseline ----------

def _props(it: Item, buf: float) -> dict:
    return {"Category": BY_KEY[it.category].label, "ID": it.id, "Source": it.source, "Buffer_m": round(buf, 1),
            "NoBuild": "yes" if it.nobuild else "no", "NoBuild_m": it.nobuild_m, "Receptor": "yes" if it.receptor else "no", "Status": it.status,
            "Photo": it.photo, "Notes": it.notes}


def _own_props(it: Item) -> dict:
    """The feature as its file gives it: its own distance only where it has one, so that a new revision says what the last one said."""
    return {"Category": BY_KEY[it.category].label, "ID": it.id, "Source": it.given or it.source, "Buffer_m": it.buffer_file,
            "NoBuild": "yes" if it.nobuild else "no", "NoBuild_m": it.nobuild_m, "Receptor": "yes" if it.receptor else "no",
            "Status": it.status, "Photo": it.photo, "Notes": it.notes, "Name": it.name, "Src_date": it.date, "Tenure": it.tenure,
            "Agree_with": it.agree, "Asked": it.asked}


def next_name(b: Baseline, date: _dt.date | None = None, n: int | None = None, code: str = "PROJECT") -> str:
    """The name of the next revision of a baseline: the same project code, the date, and the revision one higher, always in format 2. n: 2
    for the first file checked in the field that is made from the desk baseline (its revisions begin again at 01)."""
    nm = b.name or parse_name(Path(b.path).name) or {}
    kind = int(n or nm.get("n") or 1)
    rev = int(nm.get("rev") or 0) + 1 if kind == nm.get("n") else 1
    return f"{date or _dt.date.today():%Y%m%d}_{nm.get('code') or code}_Baseline{TAGS[kind]}_Rev{rev:02d}.zip"


def write(b: Baseline, path, sources: str = "") -> Path:
    """A baseline as one file by the rules of this format: a zip of shapefiles in latitude and longitude, with everything a
    feature says of itself. Used for a baseline the program makes and for the next revision of one: the file it came from is
    not touched. sources: who the data are from, and their licence, for the text file beside the layers."""
    path = Path(path)
    stem = path.stem
    fields, areas = TEMPLATE_FIELDS + MORE_FIELDS, AREA_FIELDS + MORE_FIELDS
    parts: list = []
    with tempfile.TemporaryDirectory(prefix="bw_baseline_") as tmp:
        work = Path(tmp)

        def put(role: str, geometry: str, feats: list, flds: list) -> None:
            if feats:
                parts.extend(gis.write_shapefile(work / f"{stem}_{ROLE_LABEL[role]}", geometry, feats, flds, gis.GEOGRAPHIC))

        rows = b.areas if len(b.areas) == len(b.project_area) else [{} for _ in b.project_area]
        put("project_area", "polygon", [gis.GFeature("polygon", p, {
            "ID": r.get("id") or f"PA{i}", "Source": r.get("source") or "", "Notes": r.get("notes") or "", "Name": r.get("name") or "", "Src_date": r.get("date") or "",
            "Tenure": r.get("tenure") or "", "Agree_with": r.get("agree") or "", "Asked": r.get("asked") or ""}) for i, (p, r) in enumerate(zip(b.project_area, rows), 1)], areas)
        if b.study_area and not b.study_made:
            put("study_area", "polygon", [gis.GFeature("polygon", p, {"ID": f"SA{i}", "Source": "", "Notes": ""}) for i, p in enumerate(b.study_area, 1)], areas)
        for role, geom in (("point", "point"), ("line", "line"), ("polygon", "polygon"), ("receptor", "point")):
            its = [i for i in b.items if (i.role == "receptor" if role == "receptor" else i.role != "receptor" and i.kind == geom)]
            put(role, geom, [gis.GFeature(it.kind, it.coords, _own_props(it)) for it in its], fields)
        for role, feats in (("exclusion", b.given_exclusion), ("buffer", b.given_buffer), ("survey", b.survey)):
            for geom in ("polygon", "line", "point"):                   # one layer a role: the geometry most of it has
                mine = [f for f in feats if f.kind == geom]
                if mine and len(mine) >= len(feats) - len(mine):
                    put(role, geom, [gis.GFeature(geom, f.coords, {"ID": str(f.props.get("ID") or f"{ROLE_LABEL[role][:2].upper()}{k}")[:40],
                                                                   "Source": str(f.props.get("Source") or "")[:40], "Notes": str(f.props.get("Notes") or "")[:200]})
                                     for k, f in enumerate(mine, 1)], AREA_FIELDS)
                    break
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp_zip = path.with_name(path.name + ".part")
        with zipfile.ZipFile(tmp_zip, "w", zipfile.ZIP_DEFLATED) as z:
            def add(name: str, data) -> None:           # one date for every part: the same baseline gives the same file
                z.writestr(zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0)), data, zipfile.ZIP_DEFLATED)
            for f in parts:
                add(f.name, f.read_bytes())
            add(ABOUT, json.dumps({**b.about, "baseline_format": 2}, indent=1, sort_keys=True, ensure_ascii=False))
            if sources:
                add("SOURCES.txt", sources)
        paths.last_name(tmp_zip, path)
    return path


def export(b: Baseline, folder, stem: str, overrides=None, tip_m: float = 200.0, rotor_m: float = 160.0,
           turbines_latlon=None, crs: gis.Crs | None = None, with_areas: bool = True, note: str = "") -> dict:
    """The baseline as Bohemian Wind used it: a zip of shapefiles (ProjectArea, StudyArea, Point, Line, Polygon,
    Receptor with one point a receptor, and the Exclusion and Buffer areas drawn from the features) and a KMZ for
    Google Earth, in folder, named stem. note: a sentence that both carry. Returns {"zip", "kmz", "layers"}."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="bw_baseline_") as work:       # the parts of the zip: their long names have no room in a deep project folder
        return _export(b, folder, Path(work), stem, overrides, tip_m, rotor_m, turbines_latlon, crs or gis.crs_for(*b.origin), with_areas, note)


def _export(b: Baseline, folder: Path, work: Path, stem: str, overrides, tip_m: float, rotor_m: float, turbines_latlon, crs: gis.Crs, with_areas: bool, note: str) -> dict:
    written: list = []
    layers_out: dict = {}

    def put(role: str, geometry: str, feats: list, fields: list) -> None:
        if feats:
            written.extend(gis.write_shapefile(work / f"{stem}_{ROLE_LABEL[role] if role in ROLE_LABEL else role}",
                                               geometry, feats, fields, crs))
            layers_out[role] = feats

    more = MORE_FIELDS if any(i.name or i.date or i.tenure or i.agree or i.asked for i in b.items) else []
    put("project_area", "polygon", [gis.GFeature("polygon", p, {"ID": f"PA{i}", "Source": "", "Notes": ""})
                                    for i, p in enumerate(b.project_area, 1)], AREA_FIELDS)
    study = _study_hull(b) if b.study_made else b.study_area
    put("study_area", "polygon", [gis.GFeature("polygon", p, {"ID": f"SA{i}", "Source": "",
                                                              "Notes": f"Made by Bohemian Wind: {STUDY_KM:g} km round the "
                                                                       "project area" if b.study_made else ""})
                                  for i, p in enumerate(study, 1)], AREA_FIELDS)
    for role, geom in (("point", "point"), ("line", "line"), ("polygon", "polygon")):
        feats = [gis.GFeature(it.kind, it.coords, {**_props(it, buffer_of(it, overrides, tip_m, rotor_m)[0]),
                                                   **({k: _own_props(it)[k] for k, *_ in more} if more else {})})
                 for it in b.items if it.role != "receptor" and it.kind == geom]
        put(role, geom, feats, TEMPLATE_FIELDS + more)
    T = None
    if turbines_latlon is not None and len(turbines_latlon):
        tl = np.asarray(turbines_latlon, dtype=float)
        T = np.column_stack(b.xy(tl[:, 0], tl[:, 1]))
    rows = receptor_rows(b, b.xy, T)
    put("receptor", "point", [gis.GFeature("point", [(r["lat"], r["lon"])],
                                           {"Category": r["category"], "ID": r["name"], "Source": r["feature_source"], "Buffer_m": None,
                                            "NoBuild": "no", "Receptor": "yes", "Status": "", "Photo": "",
                                            "Notes": f"the point of {r['n_points']} nearest the turbines" if T is not None and
                                            r["n_points"] > 1 else ""}) for r in rows], TEMPLATE_FIELDS)
    if with_areas:
        ex = area_polygons(b, overrides, tip_m, rotor_m, nobuild_only=True)
        put("exclusion", "polygon", [gis.GFeature("polygon", p, {"ID": f"EX{i}", "Source": "Bohemian Wind",
                                                                 "Notes": f"no-build features (lines and points {2 * FEATURE_HALF_M:g} m wide unless NoBuild_m says)"})
                                     for i, p in enumerate(ex, 1)], AREA_FIELDS)
        bf = area_polygons(b, overrides, tip_m, rotor_m)
        put("buffer", "polygon", [gis.GFeature("polygon", p, {"ID": f"BU{i}", "Source": "Bohemian Wind",
                                                              "Notes": "every feature with its buffer"})
                                  for i, p in enumerate(bf, 1)], AREA_FIELDS)
    zpath = folder / f"{stem}.zip"
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for p in written:
            z.write(p, p.name)
        z.writestr("categories.csv", categories_csv(tip_m, rotor_m))
        if note:
            z.writestr("READ_ME.txt", note + "\n")
    kmz = folder / f"{stem}.kmz"
    write_kmz(kmz, stem, layers_out, note=note)
    return {"zip": zpath, "kmz": kmz, "layers": {k: len(v) for k, v in layers_out.items()}}


def _study_hull(b: Baseline, km: float = STUDY_KM) -> list:
    """The study area made when none is given: the convex hull of the project area, widened by STUDY_KM (or by km)."""
    pts = np.vstack([np.column_stack(b.xy(*np.array(p[0]).T)) for p in b.project_area])
    hull = _convex_hull(pts)
    r = km * 1000.0
    out = []
    n = len(hull)
    for i in range(n):
        p, q, nx = hull[i - 1], hull[i], hull[(i + 1) % n]
        a0 = math.atan2(q[1] - p[1], q[0] - p[0]) + math.pi / 2        # the hull runs clockwise: outside is to its left
        a1 = math.atan2(nx[1] - q[1], nx[0] - q[0]) + math.pi / 2
        while a1 > a0:
            a1 -= 2 * math.pi
        for a in np.linspace(a0, a1, max(2, int(abs(a1 - a0) / (math.pi / 36)) + 1)):
            out.append((q[0] + r * math.cos(a), q[1] + r * math.sin(a)))
    xy = np.array(out + out[:1])
    lat, lon = b.latlon(xy[:, 0], xy[:, 1])
    return [[[(float(a), float(c)) for a, c in zip(lat, lon)]]]


def _convex_hull(pts: np.ndarray) -> np.ndarray:
    """Clockwise hull (Andrew's monotone chain)."""
    P = sorted(set(map(tuple, pts.round(3))))
    if len(P) < 3:
        return np.array(P)

    def cross(o, a, c):
        return (a[0] - o[0]) * (c[1] - o[1]) - (a[1] - o[1]) * (c[0] - o[0])
    lower, upper = [], []
    for p in P:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    for p in reversed(P):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    ccw = lower[:-1] + upper[:-1]
    return np.array(ccw[::-1])


KML_STYLE = {"project_area": ("ff00a5ff", "00ffffff", 3), "study_area": ("ff999999", "00ffffff", 1),
             "exclusion": ("ff0000c0", "660000c0", 1), "buffer": ("ff0080ff", "330080ff", 1),
             "polygon": ("ff808000", "55808000", 1), "line": ("ff00ffff", "00ffffff", 2),
             "point": ("ffffffff", "00ffffff", 1), "receptor": ("ff0000ff", "00ffffff", 1)}


def write_kmz(path: Path, title: str, layers: dict, labels: dict | None = None, note: str = "") -> Path:
    from xml.sax.saxutils import escape
    out = ['<?xml version="1.0" encoding="UTF-8"?>', '<kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
           f"<name>{escape(title)}</name>" + (f"<description>{escape(note)}</description>" if note else "")]
    for role, (line, fill, width) in KML_STYLE.items():
        out.append(f'<Style id="{role}"><LineStyle><color>{line}</color><width>{width}</width></LineStyle>'
                   f'<PolyStyle><color>{fill}</color></PolyStyle><IconStyle><scale>0.7</scale></IconStyle></Style>')
    order = ("study_area", "project_area", "buffer", "exclusion", "polygon", "line", "point", "receptor")
    for role in order:
        feats = layers.get(role) or []
        if not feats:
            continue
        out.append(f"<Folder><name>{escape((labels or {}).get(role) or ROLE_LABEL[role])}</name>")
        for f in feats:
            pr = f.props
            data = "".join(f'<Data name="{escape(str(k))}"><value>{escape(str(v))}</value></Data>'
                           for k, v in pr.items() if v not in (None, ""))
            nm = escape(str(pr.get("ID") or ""))
            if f.kind == "point":
                g = f"<Point><coordinates>{f.coords[0][1]:.7f},{f.coords[0][0]:.7f}</coordinates></Point>"
            elif f.kind == "line":
                g = "<LineString><tessellate>1</tessellate><coordinates>" + " ".join(
                    f"{b_:.7f},{a:.7f}" for a, b_ in f.coords) + "</coordinates></LineString>"
            else:
                rings = ["<outerBoundaryIs><LinearRing><coordinates>" + " ".join(f"{b_:.7f},{a:.7f}" for a, b_ in r)
                         + "</coordinates></LinearRing></outerBoundaryIs>" if k == 0 else
                         "<innerBoundaryIs><LinearRing><coordinates>" + " ".join(f"{b_:.7f},{a:.7f}" for a, b_ in r)
                         + "</coordinates></LinearRing></innerBoundaryIs>" for k, r in enumerate(f.coords)]
                g = "<Polygon><tessellate>1</tessellate>" + "".join(rings) + "</Polygon>"
            out.append(f"<Placemark><name>{nm}</name><styleUrl>#{role}</styleUrl><ExtendedData>{data}</ExtendedData>{g}</Placemark>")
        out.append("</Folder>")
    out.append("</Document></kml>")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("doc.kml", "\n".join(out))
    return path


# ---------- the category list and an empty template ----------

def categories_csv(tip_m: float | None = None, rotor_m: float | None = None) -> str:
    """The list of categories as a table. default_buffer: what a baseline of format 2 starts from; format_1_buffer: the starting distance a
    file of format 1 keeps, where the two differ."""
    buf = io.StringIO()
    w = csv.writer(buf)
    metres = tip_m is not None and rotor_m is not None
    w.writerow(["category", "group", "drawn_as", "default_buffer"] + (["default_buffer_m"] if metres else [])
               + ["no_build", "receptor", "also_read_as", "note", "format_1_buffer"])
    for c in CATEGORIES:
        ask = c.key in ASK_FIRST
        w.writerow([c.label, c.group, " or ".join("area" if k == "A" else KIND_WORD[k] for k in c.kinds), start_text(c.key)]
                   + ([("" if ask else f"{buffer_rule_m(c.buffer, tip_m, rotor_m):g}")] if metres else [])
                   + ["yes" if c.nobuild else "no", "yes" if c.receptor else "no",
                      "; ".join((c.key.replace('_', ' '),) + c.aliases), c.note, buffer_rule_text(c.buffer) if ask else ""])
    return buf.getvalue()


def guide_table() -> str:
    """The list of categories as the site baseline guide prints it (docs/site-baseline.md, section 5.2), one line a category."""
    from .restrictions import DOMAIN_OF, DOMAINS  # noqa: PLC0415
    rows = ["| Domain | Category | Drawn as | Default buffer | No-build | Receptor | Notes |", "|---|---|---|---|---|---|---|"]
    for c in sorted(CATEGORIES, key=lambda c: DOMAIN_OF[c.key]):
        start = f"not known: ask ({buffer_rule_text(c.buffer)} in format 1)" if c.key in ASK_FIRST else buffer_rule_text(c.buffer)
        rows.append(f"| {DOMAIN_OF[c.key]} {DOMAINS[DOMAIN_OF[c.key]]} | **{c.label}** | {', '.join('area' if k == 'A' else KIND_WORD[k] for k in c.kinds)} | {start} | {'yes' if c.nobuild else ''} | {'yes' if c.receptor else ''} | {c.note} |")
    return "\n".join(rows)


TEMPLATE_README = """Bohemian Wind site baseline, format {ver}

This zip is an empty baseline: one shapefile for each layer, with the fields ready, in {crs}.
Open the layers in QGIS (or ArcGIS), draw the features of the site, fill in the fields, save, and zip the
layers again under a name of the same pattern: YYYYMMDD_CODE_Baseline1A_RevNN.zip (Baseline1B once checked in the field;
the date of the newest change; a new revision number for every change).

Layers
  ProjectArea   the land the project can use (required)
  StudyArea     the area mapped: at least 2 km round the project area
  Point         features drawn as points: single homes, boreholes, towers, graves
  Line          roads, tracks, power lines, rivers, streams, drainage lines, fences
  Polygon       areas: villages, dams, wetlands, protected areas, quarries, airstrips, fields
  Receptor      one point for each home or other place that counts for noise and shadow flicker
  Survey        GPS tracks of the field visit (not used for siting)
Delete a layer you do not need: an empty layer is reported.

Fields
  Category   one of categories.csv (required)
  ID         the feature's own name, unique in its layer, e.g. House_012 (required)
  Source     Satellite imagery, Field visit, Drone survey, Topographic survey, Public data or Other
  Buffer_m   the distance somebody has given, in metres; empty: the category's default. Nine categories have none: nature, heritage,
             aviation and defence, and mining. Their distance is not known until its authority or a named expert has given it
  NoBuild    yes where nothing may be built (no turbine, road, cable or crane pad); empty: the category's value
  NoBuild_m  for a no-build point or line: how far round it, or each side of it, nothing may be built, in metres
  Receptor   yes where the feature counts for noise and shadow flicker; empty: the category's value
  Status     Once checked in the field: Verified, Changed, Not found or Not visited
  Photo      the file names of its photos
  Notes      anything else

Check the file before sending it:  bohemian-wind baseline check YOURFILE.zip
The full guide: https://github.com/MugambiD/bohemian-wind/blob/main/docs/site-baseline.md

The default buffers are screening values chosen for Bohemian Wind, not any country's rules: replace them with the
setbacks that apply at the site.
"""


def template(folder, code: str, n: int = 1, crs: gis.Crs = gis.GEOGRAPHIC, date: _dt.date | None = None) -> Path:
    """An empty baseline zip, named after today's date, the project code and revision 00."""
    code = re.sub(r"[^A-Za-z0-9-]", "", str(code)) or "PROJECT"
    d = date or _dt.date.today()
    stem = f"{d:%Y%m%d}_{code}_Baseline{TAGS[int(n)]}_Rev00"
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f"{stem}.zip"
    # written on the computer's own short path for passing files: long names in a deep folder pass what Windows opens
    with tempfile.TemporaryDirectory(prefix="bw-") as side, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for role, geom, fields in (("project_area", "polygon", AREA_FIELDS), ("study_area", "polygon", AREA_FIELDS),
                                   ("point", "point", TEMPLATE_FIELDS), ("line", "line", TEMPLATE_FIELDS),
                                   ("polygon", "polygon", TEMPLATE_FIELDS), ("receptor", "point", TEMPLATE_FIELDS),
                                   ("survey", "line", [("ID", "C", 40, 0), ("Date", "C", 10, 0), ("Notes", "C", 200, 0)])):
            for p in gis.write_shapefile(Path(side) / f"{stem}_{ROLE_LABEL[role]}", geom, [], fields, crs):
                z.write(p, p.name)
        z.writestr("categories.csv", categories_csv())
        z.writestr("README.txt", TEMPLATE_README.format(ver=FORMAT_VERSION, crs=crs.name))
    return out


# ---------- command line ----------

def main(argv=None) -> int:
    """bohemian-wind baseline check FILE [--json] | template CODE [--utm 35S] [--baseline 1B] [--out DIR] | categories |
    example [--out DIR]"""
    import argparse
    ap = argparse.ArgumentParser(prog="bohemian-wind baseline", description="Check a site baseline file, or make an empty one.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="check a baseline file against the rules and write its check list beside it")
    c.add_argument("file")
    c.add_argument("--json", action="store_true", help="print the result as JSON")
    c.add_argument("--no-write", action="store_true", help="do not write baseline_check.md and .csv")
    t = sub.add_parser("template", help="make an empty baseline zip with the layers and fields ready")
    t.add_argument("code", help="the project code, e.g. XX001")
    t.add_argument("--utm", help="a UTM zone such as 35S (default: latitude and longitude)")
    t.add_argument("--baseline", type=str.upper, choices=("1A", "1B", "1", "2"), default="1A", help="1A from the desk, 1B checked in the field")
    t.add_argument("--out", default=".")
    sub.add_parser("categories", help="print the categories with their default buffers, as CSV")
    e = sub.add_parser("example", help="write the invented baseline of the demo site, to try the rules on")
    e.add_argument("--out", default=".")
    a = ap.parse_args(argv)
    if a.cmd == "categories":
        print(categories_csv(), end="")
        return 0
    if a.cmd == "example":
        from ..demo import baseline_example  # noqa: PLC0415
        print(f"Invented example baseline: {baseline_example(a.out)}")
        return 0
    if a.cmd == "template":
        crs = gis.GEOGRAPHIC
        if a.utm:
            m = re.fullmatch(r"(\d{1,2})\s*([NSns])", a.utm.strip())
            if not m or not 1 <= int(m.group(1)) <= 60:
                print("--utm takes a zone such as 35S or 37N.")
                return 2
            crs = gis.utm_crs(int(m.group(1)), m.group(2).upper() == "S")
        p = template(a.out, a.code, 2 if a.baseline in ("1B", "2") else 1, crs)
        print(f"Empty baseline: {p}")
        return 0
    b = read(a.file)
    if a.json:
        print(json.dumps(summary(b), indent=1, default=str))
    else:
        print(f"{Path(a.file).name}: {len(b.errors)} errors, {len(b.warnings)} warnings.")
        for i in sorted(b.issues, key=lambda q: ({"error": 0, "warning": 1, "info": 2}[q["level"]], q["code"])):
            where = " ".join(x for x in (i["layer"], i["id"]) if x)
            print(f"  {LEVEL_WORD[i['level']]:<7} {i['code']} {where + ': ' if where else ''}{i['text']}")
    if not a.no_write:
        try:
            w = write_checklist(b, Path(a.file).resolve().parent)
            if not a.json:
                print(f"Check list: {w['md']}")
        except OSError as e:
            print(f"The check list could not be written: {e}")
    return 0 if b.ok else 1
