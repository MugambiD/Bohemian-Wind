"""A restriction: what a study, an authority, a neighbour or the developer rules out or asks for, by what rule, and on which paper.

The baseline says what is there. A restriction says what follows from it, and it never changes the baseline: it points to the
features it belongs to by their IDs, or has a shape of its own, or belongs to the whole project. Each one is a record with the
fields of FIELDS. Two lists classify it: what is limited (LIMITS), and the form of the rule (FORMS).

What the program works out, and what it only records, is said by how(). A restriction that is only recorded says "recorded, not
checked by the program" wherever it appears, and is never counted as kept.

How a distance is counted. Every distance says from where and to where (FROM, TO):

- from the tower: the distance itself;
- from the edge of the foundation: its half width is added. Where nobody has given it, the rotor's radius is taken in its place:
  that asks for more, never for less, and it is said;
- from the blade tip in plan: the rotor's radius is added;
- from the blade tip in three dimensions: the rotor is a ball round the hub, and the feature reaches from the ground to a height
  of its own. The tower stands far enough when the ball stays the distance away from the feature;
- from the edge of any works: for a turbine the crane pad and the foundation, taken as the rotor's radius in plan unless given.

Heights stand above the ground or above sea level, and say which. Where the project holds no ground height, the answer is "not
known", never "kept".

A value that nobody knows yet is stored as "not known", with the body to ask and whether it was asked. It takes no land round the
feature, and it is counted beside the land left.

[COMPLIANCE] A record of what others have set, prepared by the user. The program states no country's law, settles no contradiction
and never says that a legal, professional or financing requirement is met. Not an environmental impact assessment.
"""
from __future__ import annotations

import datetime as _dt
import math
import re

import numpy as np

from . import baseline as bl
from .wildlife import RuleError, moment, months

RECORDED = "recorded, not checked by the program"
NOT_KNOWN = "Distance not known: ask"
SOON_DAYS = 180

# ---------- the fixed lists: here and nowhere else ----------

LIMITS = {
    "no_works": ("No works at all", "Nothing may be built here: no turbine, road, cable, line, pad or camp."),
    "no_turbine": ("No turbine", "No turbine may stand here. A road or a cable may cross it."),
    "height": ("Height", "Nothing may reach higher than a stated height."),
    "conditional": ("Only with a named agreement or permit", "Kept clear until the agreement or permit is there in writing."),
    "hold": ("Hold until investigated", "Kept clear until somebody has looked, and a paper says what was found."),
    "receptor": ("Limit at a receptor", "A level at a home or another place, such as noise or shadow flicker."),
    "construction": ("Construction rule", "How, when or where something may be built."),
    "operating": ("Operating rule", "When a turbine stands still or runs slower."),
    "monitoring": ("Monitoring with a trigger", "What is watched, and what follows when a number is reached."),
    "access": ("Access kept open", "A way that people or animals go on using."),
    "design": ("Design rule", "How a thing must be built: lights and marking, bird-safe poles, a buried cable."),
}
FORMS = {
    "distance": ("Distance", "So far from a feature: fixed, or by a formula of the turbine's size, and on one side only where a direction is given."),
    "outline": ("Outline as the authority gives it", "An area with its own edge."),
    "corridor": ("Corridor", "So far each side of a line."),
    "surface": ("Height surface", "One height over an area. A sloped surface, such as those round a runway, is recorded only: ask the authority."),
    "volume": ("Three-dimensional volume", "An area with a lower and an upper height, or a straight link between two points with a half width."),
    "threshold": ("Threshold at a receptor", "A level that is not passed at a home or another place."),
    "window": ("Time window", "Months, dates and hours on the site's clock."),
    "condition": ("Condition", "Weather, or something that is detected."),
    "allowance": ("Allowance", "The largest area that may be disturbed."),
    "project": ("Condition on the whole project", "Belongs to no single place."),
}
WORKS = {"turbines": "turbines", "roads": "roads", "cables": "cables", "line": "the overhead line", "substation": "the substation", "storage": "storage", "temporary": "temporary works"}
ALL_WORKS = "all"
FROM = {
    "tower": "the tower", "foundation": "the edge of the foundation", "tip_plan": "the blade tip in plan", "tip_3d": "the blade tip in three dimensions",
    "works": "the edge of any works",
}
TO = {
    "nearest": "the nearest point of the feature", "centre": "the centre of the feature", "bank": "a bank or a flood line", "threshold": "a runway threshold",
    "surface": "a surface or a volume given by its heights",
}
SET_BY = {
    "law": "a law", "authority": "an authority, for this project", "financier": "a financier's standard", "specialist": "a specialist",
    "promise": "a promise or agreement", "developer": "the developer's working value",
}
MATURITY = {"working": "working value", "proposal": "proposal", "agreed": "agreed", "condition": "condition"}
STATUS = {"active": "active", "disputed": "disputed", "superseded": "superseded"}
STAGES = (
    "site screening", "desk baseline", "field check", "mast permits", "screening and category", "scoping", "specialist studies", "impact assessment",
    "alternatives and layout", "disclosure", "decision and permits", "lender's review", "walk-down before building", "building", "operation",
    "repowering or decommissioning",
)
CONFIDENTIAL = {
    "": "No", "area": "Area without the reason", "generalised": "Generalised", "left_out": "Left out",
}
CONFIDENTIAL_TEXT = {
    "area": "The restricted area is shown, with no category, name or source.",
    "generalised": "No outline of its own: its area is merged into the land that is not available, on coarse cells.",
    "left_out": "Nothing of it is shown.",
}
DATUM = {"ground": "above the ground", "sea": "above sea level"}
UNITS = {"m": "m", "db": "dB(A)", "h_year": "hours a year", "min_day": "minutes on the worst day", "ha": "hectares"}

# the fifteen domains: the order of the page and of the records. What to look for: domains.json
DOMAINS = {
    "01": "Settlements and receptors", "02": "Cultural heritage", "03": "Protected areas and habitats", "04": "Birds", "05": "Bats", "06": "Land animals", "07": "Water",
    "08": "Aviation and airspace", "09": "Land and livelihoods", "10": "Mining and competing uses", "11": "Infrastructure and utilities", "12": "Ground and natural hazards",
    "13": "Noise, flicker and views", "14": "Safety and construction", "15": "Cumulative effects",
}
# every category of the baseline has one domain
DOMAIN_OF = {
    "house": "01", "building_unknown": "01", "settlement": "01", "school": "01", "health": "01", "worship": "01", "lodge": "01", "workplace": "01", "building": "01", "ruin": "01",
    "public_facility": "01", "cemetery": "02", "sacred_site": "02", "heritage": "02", "protected_area": "03", "outer_zone": "03", "forest": "03", "biodiversity": "04",
    "wildlife_corridor": "06", "river": "07", "stream": "07", "drainage": "07", "water_body": "07", "wetland": "07", "water_point": "07", "airfield": "08", "radar": "08", "military": "08",
    "farm_structure": "09", "plantation": "09", "cropland": "09", "fence": "09", "survey_beacon": "09", "land_unavailable": "09", "quarry": "10", "tower": "11", "met_mast": "11",
    "small_windmill": "11", "existing_turbine": "11", "substation": "11", "highway": "11", "main_road": "11", "minor_road": "11", "track": "11", "railway": "11",
    "transmission_line": "11", "distribution_line": "11", "telecom_line": "11", "water_pipeline": "11", "fuel_pipeline": "11", "canal": "07", "viewpoint": "13", "own_zone": "09",
    "other": "09",
}

IN_PUBLIC = "the developer, in public"
# what the four roles of a stated distance (before December 2026) become
ROLE_TO = {"authority": ("authority", "proposal"), "expert": ("specialist", "proposal"), "neighbour": ("promise", "proposal"), "developer": ("promise", "agreed")}

# the record: (key, column in the file, what it holds)
FIELDS = (
    ("id", "id", "A lasting ID"), ("name", "name", "What it is called"), ("domain", "domain", "One of the fifteen domains"), ("features", "features", "The IDs of the features it belongs to; none for the whole project"),
    ("limit", "limited", "What is limited"), ("form", "form", "The form of the rule"), ("value", "value", "Its value; empty where it is not known"), ("unit", "unit", "The unit of the value"),
    ("formula", "formula", "A distance by the turbine's size: tip*1.5 or rotor*3"), ("known", "value_known", "no: the value is not known yet"), ("ask", "ask", "The body to ask"), ("asked", "asked", "Not asked, asked, or agreed in writing"),
    ("bearing_from", "bearing_from", "On one side only: from this bearing"), ("bearing_to", "bearing_to", "clockwise to this one"),
    ("height_m", "height_m", "The height limit, or the upper height of a volume"), ("height_low_m", "height_low_m", "The lower height of a volume"), ("height_a_m", "height_a_m", "The height of the first end of a link"),
    ("height_b_m", "height_b_m", "The height of its other end"), ("datum", "datum", "Heights above the ground or above sea level"), ("sloped", "sloped", "yes: a sloped surface, recorded only"),
    ("feature_height_m", "feature_height_m", "How high the feature itself stands, such as a tree line"), ("applies", "applies_to", "What it holds for: turbines, roads, cables, the line, the substation, storage, temporary works, or all works"),
    ("together", "together_with", "Other projects it is counted together with"), ("from", "measured_from", "Counted from"), ("to", "measured_to", "Counted to"),
    ("set_by", "set_by", "Who set it"), ("office", "office", "The office or firm, never a private person"), ("maturity", "maturity", "Working value, proposal, agreed or condition"), ("status", "status", "Active, disputed or superseded"),
    ("settled_by", "settled_by", "The paper that settled or replaced it"), ("paper", "paper", "Title of the paper"), ("author", "paper_author", "Its author"), ("date", "paper_date", "Its date"), ("revision", "paper_revision", "Its revision"),
    ("clause", "paper_clause", "Page or clause"), ("country", "paper_country", "Country"), ("link", "paper_link", "A link to the file on your computer"), ("stage", "stage", "The stage at which it became known"),
    ("starts", "in_force_from", "In force from"), ("until", "valid_until", "Valid until"), ("months", "months", "Months, such as 10-4"), ("dates", "dates", "Dates, such as 04-15 to 10-31"),
    ("hour_from", "hour_from", "From: a time, sunset or sunrise with hours before or after"), ("hour_to", "hour_to", "To"), ("wind_below", "wind_below", "Wind at the hub below, m/s"), ("temp_above", "temp_above", "Air warmer than, °C"),
    ("rain_below", "rain_below", "Rain below, mm an hour"), ("turbines_pct", "turbines_pct", "Share of the turbines, %"), ("event", "event", "What sets it off"), ("watched", "watched", "What is watched"), ("trigger", "trigger", "The trigger"),
    ("follows", "what_follows", "What follows"), ("confidential", "confidential", "How it is shown on what leaves the project"), ("species", "species", "Species"), ("notes", "notes", "Notes"),
)
KEYS = tuple(k for k, *_ in FIELDS)
TEXTS = {"name": 160, "ask": 160, "together": 200, "office": 160, "settled_by": 240, "paper": 240, "author": 160, "revision": 40, "clause": 80, "country": 80, "link": 400, "event": 240, "watched": 240, "trigger": 240, "follows": 240,
         "species": 80, "notes": 1000}
NUMBERS = {"height_m": (0, 9000), "height_low_m": (0, 9000), "height_a_m": (-500, 9000), "height_b_m": (-500, 9000), "feature_height_m": (0, 700), "bearing_from": (0, 360), "bearing_to": (0, 360), "wind_below": (0, 40), "temp_above": (-40, 50),
           "rain_below": (0, 200), "turbines_pct": (0, 100)}
CLEARS = ("no_works", "no_turbine", "height", "conditional", "hold")                     # the limits that keep something off the land
PLACED = ("distance", "outline", "corridor", "surface", "volume")                        # the forms that have a place on the map


class RestrictionError(bl.BaselineError):
    """Something in a restriction that the user can put right."""


# ---------- one record ----------

def _choice(d: dict, key: str, words: dict, empty: str | None = None) -> str:
    """A choice of a fixed list, by its key or by its words as a table writes them."""
    v = str(d.get(key) if d.get(key) is not None else "").strip()
    if not v:
        if empty is None:
            raise RestrictionError(f"{LABEL[key]}: choose one of {', '.join(_say(x) for x in words.values())}.")
        return empty
    if v in words:
        return v
    bare = lambda s: re.sub(r"^(a|an|the) ", "", re.sub(r"\s+", " ", s.lower().replace("’", "'")).strip())      # noqa: E731
    for k, w in words.items():
        w = _say(w)
        if bare(v) in (bare(w), bare(w.split(",")[0]), k.replace("_", " ")):
            return k
    raise RestrictionError(f"{LABEL[key]}: “{v}” is not one of {', '.join(_say(x) for x in words.values())}.")


def _say(w) -> str:
    return (w[0] if isinstance(w, tuple) else w).lower()


LABEL = {"limit": "What is limited", "form": "The form of the rule", "from": "Counted from", "to": "Counted to", "set_by": "Who set it", "maturity": "Maturity", "status": "Status", "confidential": "Confidential", "datum": "Heights"}


def _number(d: dict, key: str, lo: float, hi: float, what: str) -> float | None:
    v = d.get(key)
    if v in (None, ""):
        return None
    try:
        x = float(str(v).replace(",", "").replace(" ", ""))
    except ValueError:
        raise RestrictionError(f"{what} is a number, not “{v}”.") from None
    if not lo <= x <= hi:
        raise RestrictionError(f"{what} is {x:g}: it must be from {lo:g} to {hi:g}.")
    return x


def _day(d: dict, key: str, what: str) -> str:
    day = bl._date(d.get(key))                                 # noqa: SLF001
    if d.get(key) and not day:
        raise RestrictionError(f"{what} is written as 2026-12-24.")
    return day


def yes(v) -> bool:
    return bl.yes_no(v) is True


def shape(kind, coords) -> dict:
    """A place: {"kind", "coords", "feature"}, checked."""
    kind = str(kind or "point")
    if kind not in ("point", "line", "polygon"):
        raise RestrictionError(f"Unknown shape {kind!r}.")
    try:
        if kind == "polygon":
            if coords and not isinstance(coords[0][0], (list, tuple)):      # one ring of corners, as it is drawn on the map
                coords = [coords]
            c = [[(float(p[0]), float(p[1])) for p in r] for r in coords]
            flat = [p for r in c for p in r]
            if not c or len({tuple(p) for p in c[0]}) < 3:
                raise RestrictionError("An area needs at least three corners.")
            c = [r if r[0] == r[-1] else [*r, r[0]] for r in c]
        else:
            c = flat = [(float(p[0]), float(p[1])) for p in coords]
            if kind == "line" and len(c) < 2:
                raise RestrictionError("A line needs at least two points.")
        if not flat or any(not (-90 <= p[0] <= 90 and -180 <= p[1] <= 180) for p in flat):
            raise ValueError
    except (TypeError, ValueError, IndexError, KeyError):
        raise RestrictionError("The place of a restriction needs a latitude and a longitude.") from None
    return {"kind": kind, "coords": c, "feature": ""}


def _of_feature(it: bl.Item) -> dict:
    return {"kind": it.kind, "coords": it.coords, "feature": it.id}


def ids_of(v) -> list:
    """The IDs of features, from a list or from a text with ; between them."""
    parts = v if isinstance(v, (list, tuple)) else re.split(r"[;\n]+", str(v or ""))
    return list(dict.fromkeys(str(x).strip() for x in parts if str(x).strip()))


def works_of(v) -> list:
    """What a restriction holds for, from a list or a text: ["all"], or some of WORKS in their order."""
    parts = [str(x).strip().lower() for x in (v if isinstance(v, (list, tuple)) else re.split(r"[;,\n]+", str(v or ""))) if str(x).strip()]
    if any(p in ("all", "all works", "any works", "everything") for p in parts):
        return [ALL_WORKS]
    names = {**{k: k for k in WORKS}, **{re.sub(r"^the ", "", w): k for k, w in WORKS.items()}, **{w: k for k, w in WORKS.items()}, "turbine": "turbines", "road": "roads", "cable": "cables", "overhead line": "line", "power line": "line"}
    bad = [p for p in parts if p not in names]
    if bad:
        raise RestrictionError(f"Applies to: “{bad[0]}” is not one of {', '.join(WORKS.values())}, or all works.")
    got = {names[p] for p in parts}
    return [k for k in WORKS if k in got]


def dates_of(v) -> str:
    """A span of dates in a year as "04-15 to 10-31", from what people write; "" for none."""
    t = str(v or "").strip()
    if not t:
        return ""
    words = {m: k for k, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}

    def one(s: str) -> tuple:
        s = s.strip().lower()
        m = re.fullmatch(r"(?:\d{4}-)?(\d{1,2})-(\d{1,2})", s)
        if m:
            mo, d = int(m.group(1)), int(m.group(2))
        else:
            m = re.fullmatch(r"(\d{1,2})\.?\s+([a-z]{3})[a-z]*", s) or re.fullmatch(r"([a-z]{3})[a-z]*\s+(\d{1,2})", s)
            if not m:
                raise ValueError
            a, b = m.groups()
            mo, d = (words[b], int(a)) if a.isdigit() else (words[a], int(b))
        _dt.date(2028, mo, d)
        return mo, d
    parts = re.split(r"\s+to\s+|\s*(?:–|—|\.\.|/)\s*|\s+-\s+", t)
    try:
        if len(parts) != 2:
            raise ValueError
        a, b = one(parts[0]), one(parts[1])
    except (KeyError, ValueError):
        raise RestrictionError(f"The dates “{t}” are not understood. Write 04-15 to 10-31, or 15 April to 31 October.") from None
    return f"{a[0]:02d}-{a[1]:02d} to {b[0]:02d}-{b[1]:02d}"


def dates_text(v: str) -> str:
    """"04-15 to 10-31" as 15 April to 31 October."""
    m = re.fullmatch(r"(\d{2})-(\d{2}) to (\d{2})-(\d{2})", v or "")
    if not m:
        return v or ""
    names = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
    a, b, c, d = (int(x) for x in m.groups())
    return f"{b} {names[a - 1]} to {d} {names[c - 1]}"


def empty() -> dict:
    return {**{k: "" for k in KEYS}, "features": [], "applies": [], "known": True, "sloped": False, "value": None, "stage": None, **{k: None for k in NUMBERS}, "shapes": []}


def read(d: dict, b: bl.Baseline | None = None) -> dict:
    """One restriction as entered in a form, drawn on the map or read from a table: checked, with every field of FIELDS.
    Its places: the outlines of its features in the baseline, or the shape it brings ("kind" and "coords", "shapes", or "lat" and "lon")."""
    r = empty()
    r["id"] = str(d.get("id") or "").strip()[:40]
    for k, most in TEXTS.items():
        r[k] = str(d.get(k) if d.get(k) is not None else "").strip()[:most]
    r["limit"], r["form"] = _choice(d, "limit", LIMITS), _choice(d, "form", FORMS)
    for k, (lo, hi) in NUMBERS.items():
        r[k] = _number(d, k, lo, hi, dict((x[0], x[2]) for x in FIELDS)[k])
    r["domain"] = domain_key(d.get("domain"))
    # its places
    r["features"] = ids_of(d.get("features") if d.get("features") is not None else d.get("feature"))
    shapes = []
    if r["form"] != "project":
        by: dict = {}
        for i in b.items if b is not None else []:
            by.setdefault(i.id, []).append(i)
        given = {s.get("feature"): s for s in d.get("shapes") or [] if s.get("feature")}
        for fid in r["features"]:
            if fid in by:
                n = sum(1 for s in d.get("shapes") or [] if s.get("feature") == fid)            # an entry that has its places keeps their number
                shapes += [_of_feature(i) for i in by[fid][:n or None]]
                r["domain"] = r["domain"] or DOMAIN_OF.get(by[fid][0].category, "")
                r["name"] = r["name"] or by[fid][0].name or bl.said("", bl.BY_KEY[by[fid][0].category].label, bl.whereabouts(b, by[fid][0]))
            elif fid in given:
                shapes.append({**shape(given[fid]["kind"], given[fid]["coords"]), "feature": fid})
            elif b is not None and not d.get("coords") and d.get("lat") in (None, ""):
                raise RestrictionError(f"The baseline has no feature called {fid}.")
        shapes += [shape(s.get("kind"), s.get("coords")) for s in d.get("shapes") or [] if not s.get("feature")]
        if d.get("coords"):
            shapes.append(shape(d.get("kind"), d["coords"]))
        elif d.get("lat") not in (None, "") and d.get("lon") not in (None, "") and not shapes:
            shapes.append(shape("point", [(d["lat"], d["lon"])]))
    else:
        r["features"] = []
    r["shapes"] = shapes
    if not r["name"]:
        raise RestrictionError("Give the restriction a name: the place, or what it is about.")
    # the value
    f, unit = r["form"], str(d.get("unit") or "").strip()
    r["known"] = d.get("known") not in (False, "no", "No", "NO", 0, "0", "false")
    formula = str(d.get("formula") or "").strip().lower().replace(" ", "").replace("×", "*")
    if formula:
        m = re.fullmatch(r"(tip|rotor)\*?([0-9.]+)|([0-9.]+)\*?(tip|rotor)(?:height|diameter)?s?", formula)
        if not m or f not in ("distance", "corridor"):
            raise RestrictionError("A distance by the turbine's size is written tip*1.5 or rotor*3.")
        r["formula"] = f"{m.group(1) or m.group(4)}*{float(m.group(2) or m.group(3)):g}"
    if f in ("distance", "corridor"):
        r["value"], r["unit"] = _number(d, "value", 0.0 if f == "distance" else 1.0, 60000.0, "The distance" if f == "distance" else "The half width"), "m"
        if r["known"] and r["value"] is None and not r["formula"]:
            raise RestrictionError("Give the distance in metres, or say that it is not known yet.")
    elif f == "threshold":
        units = {"db(a)": "db", "db": "db", "hours a year": "h_year", "hours": "h_year", "h/year": "h_year", "minutes on the worst day": "min_day", "minutes a day": "min_day", "minutes": "min_day", "min/day": "min_day"}
        r["unit"] = unit if unit in UNITS else units.get(unit.lower(), unit[:40])
        r["value"] = _number(d, "value", 0.0, 1e6, "The threshold")
        if r["known"] and r["value"] is None:
            raise RestrictionError("Give the threshold with its unit, or say that it is not known yet.")
    elif f == "allowance":
        r["value"], r["unit"] = _number(d, "value", 0.0, 1e6, "The area"), "ha"
        if r["known"] and r["value"] is None:
            raise RestrictionError("Give the largest area that may be disturbed, in hectares, or say that it is not known yet.")
    elif f in ("surface", "volume"):
        r["datum"], r["sloped"] = _choice(d, "datum", DATUM, "ground"), yes(d.get("sloped"))
        link = f == "volume" and any(s["kind"] == "line" for s in shapes)
        if link:
            r["value"], r["unit"] = _number(d, "value", 0.0, 5000.0, "The half width of the link"), "m"
            if r["known"] and not r["sloped"] and (r["value"] is None or r["height_a_m"] is None or r["height_b_m"] is None):
                raise RestrictionError("A link between two points needs the height of both ends and its half width, or say that they are not known yet.")
        elif r["known"] and not r["sloped"] and (r["height_m"] is None or (f == "volume" and r["height_low_m"] is None)):
            raise RestrictionError("Give the height, or say that it is not known yet." if f == "surface" else "Give the lower and the upper height, or say that they are not known yet.")
        if f == "volume" and r["height_low_m"] is not None and r["height_m"] is not None and r["height_low_m"] > r["height_m"]:
            raise RestrictionError("The lower height of the volume is above the upper one.")
    else:
        r["value"], r["unit"] = _number(d, "value", 0.0, 1e9, "The value"), unit[:40]
    if not r["known"]:
        r["value"], r["formula"] = None, ""
        for k in ("height_m", "height_low_m", "height_a_m", "height_b_m"):
            r[k] = None
    if (r["bearing_from"] is None) != (r["bearing_to"] is None):
        raise RestrictionError("A direction needs two bearings: from and to, clockwise.")
    # what it holds for, and from where to where
    r["applies"] = works_of(d.get("applies"))
    if r["limit"] == "no_turbine":
        r["applies"] = ["turbines"]
    elif r["limit"] == "no_works":
        r["applies"] = [ALL_WORKS]
    elif not r["applies"]:
        r["applies"] = ["turbines"] if r["limit"] in ("height", "receptor", "operating") else [ALL_WORKS]
    r["from"] = _choice(d, "from", FROM, "tower")
    r["to"] = _choice(d, "to", TO, "surface" if f in ("surface", "volume") else "nearest")
    # who, how firm, and where it stands
    r["set_by"] = _choice(d, "set_by", SET_BY)
    if not r["office"] and r["set_by"] not in ("developer", "law", "promise"):
        raise RestrictionError("Say who set it: the office of the authority, or the firm. Never a private person.")
    if r["set_by"] == "law" and not (r["paper"] and r["clause"]):
        raise RestrictionError("A law says where it is written: its title, and the section.")
    asked = str(d.get("asked") or "").strip().lower()
    r["asked"] = asked if asked in bl.ASKED else bl._asked(asked) or "not asked"                # noqa: SLF001
    r["maturity"] = _choice(d, "maturity", MATURITY, {"developer": "working", "law": "condition"}.get(r["set_by"], "proposal"))
    if r["asked"] == "agreed in writing" and r["maturity"] in ("working", "proposal"):
        r["maturity"] = "agreed"
    r["status"] = _choice(d, "status", STATUS, "active")
    if r["status"] == "superseded" and not r["settled_by"]:
        raise RestrictionError("Name the paper that replaced it: a newer date alone settles nothing.")
    r["stage"] = stage_no(d.get("stage"))
    r["confidential"] = _choice(d, "confidential", {k: v for k, v in CONFIDENTIAL.items() if k}, "")
    # its dates
    r["date"], r["starts"], r["until"] = _day(d, "date", "The date of the paper"), _day(d, "starts", "“In force from”"), _day(d, "until", "“Valid until”")
    try:
        months(d.get("months"))
        for k in ("hour_from", "hour_to"):
            moment(d.get(k))
    except RuleError as e:
        raise RestrictionError(str(e)) from None
    r["months"], r["dates"] = str(d.get("months") or "").strip()[:60], dates_of(d.get("dates"))
    r["hour_from"], r["hour_to"] = str(d.get("hour_from") or "").strip()[:20], str(d.get("hour_to") or "").strip()[:20]
    if bool(r["hour_from"]) != bool(r["hour_to"]):
        raise RestrictionError("Hours need a start and an end.")
    if f in PLACED and not shapes:
        raise RestrictionError("A restriction of this form has a place: choose a feature of the baseline, draw it on the map, or give a latitude and a longitude.")
    if f in ("outline", "surface") and not any(s["kind"] == "polygon" for s in shapes):
        raise RestrictionError(f"{FORMS[f][0]}: draw the area, or choose a feature that is one.")
    if f == "corridor" and not any(s["kind"] == "line" for s in shapes):
        raise RestrictionError("A corridor runs along a line: draw it, or choose a feature that is one.")
    if f == "window" and not (r["months"] or r["dates"] or r["hour_from"]) and r["known"]:
        raise RestrictionError("A time window needs months, dates or hours.")
    return r


def domain_key(v) -> str:
    t = str(v or "").strip()
    if not t:
        return ""
    m = re.match(r"^(\d{1,2})\b", t)
    if m and f"{int(m.group(1)):02d}" in DOMAINS:
        return f"{int(m.group(1)):02d}"
    got = next((k for k, w in DOMAINS.items() if w.lower() == t.lower()), None)
    if got is None:
        raise RestrictionError(f"The domain “{t}” is not one of the fifteen: {', '.join(DOMAINS.values())}.")
    return got


def stage_no(v) -> int | None:
    t = str(v if v is not None else "").strip()
    if not t:
        return None
    m = re.match(r"^(\d{1,2})(?:\.0)?\b", t)
    if m and int(m.group(1)) < len(STAGES):
        return int(m.group(1))
    got = next((k for k, w in enumerate(STAGES) if w.lower() == t.lower()), None)
    if got is None:
        raise RestrictionError(f"The stage “{t}” is not one of the sixteen.")
    return got


def from_stated(s: dict, b: bl.Baseline | None = None) -> dict:
    """A stated distance of an earlier version as a record, with nothing lost: no turbine, that distance, from the tower to the nearest
    point. A public promise of the developer counts as agreed; everything else as a proposal, until the user says more."""
    set_by, maturity = ROLE_TO.get(s.get("role") or "authority", ROLE_TO["authority"])
    r = empty()
    fid = str(s.get("feature") or "")
    cat = next((i.category for i in b.items if i.id == fid), "") if b is not None and fid else ""
    r.update(id=str(s.get("id") or ""), name=str(s.get("place") or ""), domain=DOMAIN_OF.get(cat, ""), features=[fid] if fid else [], limit="no_turbine", form="distance", value=float(s["distance_m"]), unit="m", applies=["turbines"],
             **{"from": "tower", "to": "nearest"}, set_by=set_by, office=str(s.get("who") or "") or (IN_PUBLIC if s.get("role") == "developer" else ""), maturity=maturity, status="active", paper=str(s.get("document") or ""), date=str(s.get("date") or ""), asked="not asked",
             species=str(s.get("species") or ""), shapes=[{"kind": s.get("kind") or "point", "coords": s["coords"], "feature": fid}])
    return r


def is_plain(r: dict) -> bool:
    """Whether a record is what an earlier version calls a stated distance: one place, one fixed distance, from the tower to the
    nearest point, for turbines, and kept by the layout. Those stay where that version looks for them."""
    return (r["limit"] == "no_turbine" and r["form"] == "distance" and r["known"] and r["value"] is not None and r["value"] >= 1.0 and not r["formula"] and r["bearing_from"] is None and r["from"] == "tower" and r["to"] in ("nearest", "bank")
            and r["status"] != "superseded" and len(r["shapes"]) == 1)


def to_stated(r: dict) -> dict:
    """The same record as an earlier version keeps it."""
    public = r["office"] in ("", IN_PUBLIC)
    role = {"authority": "authority", "specialist": "expert", "promise": "developer" if r["maturity"] == "agreed" and public else "neighbour", "developer": "developer"}.get(r["set_by"], "authority")
    s = r["shapes"][0]
    return {"id": r["id"], "place": r["name"][:120], "feature": s["feature"], "kind": s["kind"], "coords": s["coords"], "distance_m": float(r["value"]), "who": "" if role == "developer" and public else (r["office"] or SET_BY[r["set_by"]])[:120], "role": role, "date": r["date"], "document": r["paper"][:200],
            "species": r["species"]}


def now(rows: list, b: bl.Baseline | None) -> list:
    """The records with the outlines their features have in the baseline as it stands. One whose feature is no longer there, or has moved
    by more than a kilometre, keeps the place it was set for."""
    if b is None:
        return [dict(r) for r in rows]
    by: dict = {}
    for i in b.items:
        by.setdefault(i.id, []).append(i)
    out = []
    for r in rows:
        r, shapes, seen = dict(r), [], {}
        for s in r["shapes"]:
            its = by.get(s["feature"]) if s["feature"] else None
            if its:
                k = seen[s["feature"]] = seen.get(s["feature"], -1) + 1
                it = its[min(k, len(its) - 1)]
                a, c = (np.array(_flat(k, q), dtype=float).mean(axis=0) for k, q in ((it.kind, it.coords), (s["kind"], s["coords"])))
                (ax, ay), (cx, cy) = b.xy(*a), b.xy(*c)
                if math.hypot(float(ax - cx), float(ay - cy)) <= 1000.0:
                    s = _of_feature(it)
            shapes.append(s)
        r["shapes"] = shapes
        out.append(r)
    return out


def _flat(kind: str, coords: list) -> list:
    return [p for r in coords for p in r] if kind == "polygon" else list(coords)


# ---------- in words ----------

def m_text(m: float) -> str:
    return f"{m:,.0f} m" if m >= 10 or m == int(m) else f"{m:g} m"


def rule_text(r: dict) -> str:
    """The rule in one line: what, from where to where, on which side, at what height."""
    f = r["form"]
    if not r["known"]:
        return NOT_KNOWN + (f" ({r['ask']})" if r["ask"] else "")
    side = f", between the bearings {r['bearing_from']:g}° and {r['bearing_to']:g}°" if r["bearing_from"] is not None else ""
    if f in ("distance", "corridor"):
        d = bl.buffer_rule_text(r["formula"]) if r["formula"] else m_text(r["value"])
        if r["limit"] not in CLEARS:
            return f"{d} round it{side}" if f == "distance" else f"{d} each side of the line"
        where = f"from {FROM[r['from']]} to {TO[r['to']]}" if f == "distance" else f"each side of the line, counted from {FROM[r['from']]}"
        return f"{d}, {where}{side}"
    if f == "outline":
        return "the outline given" + ("" if r["from"] == "tower" else f", kept clear by {FROM[r['from']]}")
    if f in ("surface", "volume"):
        at = DATUM.get(r["datum"], DATUM["ground"])
        if r["sloped"]:
            return "a sloped surface: ask the authority"
        if f == "surface":
            return f"nothing higher than {r['height_m']:,.0f} m {at}"
        if any(s["kind"] == "line" for s in r["shapes"]):
            return f"a straight link from {r['height_a_m']:,.0f} m to {r['height_b_m']:,.0f} m {at}, {m_text(r['value'])} each side"
        return f"from {r['height_low_m']:,.0f} m to {r['height_m']:,.0f} m {at}"
    if f == "threshold":
        return f"{r['value']:g} {UNITS.get(r['unit'], r['unit'])}".strip()
    if f == "allowance":
        return f"at most {r['value']:,.1f} hectares disturbed"
    if f in ("window", "condition"):
        return window_text(r) or r["event"] or "as the paper says"
    watch = "; ".join(x for x in (r["watched"], f"at {r['trigger']}" if r["trigger"] else "", r["follows"]) if x)
    return r["event"] or watch or r["notes"][:160] or "as the paper says"


def window_text(r: dict) -> str:
    parts = [f"months {r['months']}" if r["months"] else "", dates_text(r["dates"]), f"{r['hour_from']} to {r['hour_to']}" if r["hour_from"] else "", "" if r["wind_below"] is None else f"wind below {r['wind_below']:g} m/s",
             "" if r["temp_above"] is None else f"warmer than {r['temp_above']:g} °C", "" if r["rain_below"] is None else f"rain below {r['rain_below']:g} mm an hour",
             "" if r["turbines_pct"] in (None, 100.0) else f"{r['turbines_pct']:g} % of the turbines", r["event"]]
    return ", ".join(p for p in parts if p)


def applies_text(r: dict) -> str:
    t = "all works" if ALL_WORKS in r["applies"] else ", ".join(WORKS[k] for k in r["applies"])
    return t + (f"; together with {r['together']}" if r["together"] else "")


def who_text(r: dict) -> str:
    return f"{r['office']} ({SET_BY[r['set_by']]})" if r["office"] else SET_BY[r["set_by"]]


def paper_text(r: dict) -> str:
    """The paper as it is cited: title, author, revision, clause, date, country."""
    return ", ".join(x for x in (r["paper"], r["author"], f"revision {r['revision']}" if r["revision"] else "", r["clause"], r["date"], r["country"]) if x)


def place_text(r: dict) -> str:
    return "the whole project" if r["form"] == "project" or not (r["shapes"] or r["features"]) else r["name"]


# ---------- time ----------

def in_time(r: dict, today: _dt.date, soon_days: int = SOON_DAYS) -> dict:
    """Where a record stands by its dates: {"state": "in force", "not yet in force", "past its date" or "ends soon", "days"}. A mark
    only: nothing is taken out of the register by a date."""
    def day(v: str, last: bool) -> _dt.date | None:
        m = re.match(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$", v or "")
        if not m:
            return None
        y, mo = int(m.group(1)), int(m.group(2) or (12 if last else 1))
        if m.group(3):
            return _dt.date(y, mo, int(m.group(3)))
        return (_dt.date(y + (mo == 12), mo % 12 + 1, 1) - _dt.timedelta(days=1)) if last else _dt.date(y, mo, 1)
    until, starts = day(r["until"], True), day(r["starts"], False)
    if until is not None and today > until:
        return {"state": "past its date", "days": (today - until).days}
    if until is not None and (until - today).days <= soon_days:
        return {"state": "ends soon", "days": (until - today).days}
    if starts is not None and today < starts:
        return {"state": "not yet in force", "days": (starts - today).days}
    return {"state": "in force", "days": (until - today).days if until is not None else None}


# ---------- what the program works out ----------

def how(r: dict) -> tuple:
    """(whether the program works it out, why not). Recorded only: said wherever it appears, and never counted as kept."""
    f, limit = r["form"], r["limit"]
    if f == "project":
        return False, "a condition on the whole project"
    if not r["known"]:
        return False, "its value is not known"
    if f in PLACED:
        if limit not in CLEARS:
            return False, f"{LIMITS[limit][0].lower()}: it keeps no land clear"
        if r["sloped"]:
            return False, "a sloped surface: ask the authority"
        if r["to"] == "threshold" and any(s["kind"] == "polygon" for s in r["shapes"]):
            return False, "the runway threshold has to be drawn as a point or a line"
        if f == "volume" and any(s["kind"] == "line" and len(s["coords"]) != 2 for s in r["shapes"]):
            return False, "a link is a straight line between two points"
        if f == "volume" and any(s["kind"] == "point" for s in r["shapes"]):
            return False, "a volume is an area or a link between two points"
        return True, ""
    if f == "threshold":
        return (True, "") if r["unit"] in ("db", "h_year", "min_day") else (False, "only noise and shadow flicker are worked out")
    if f == "allowance":
        return True, ""
    if limit == "operating" and (r["months"] or r["dates"] or r["hour_from"] or r["wind_below"] is not None or r["temp_above"] is not None or r["rain_below"] is not None):
        return (False, "a stop on something that is detected: enter its hours as a scenario") if r["event"] and not (r["months"] or r["dates"] or r["hour_from"]) else (True, "")
    return False, "a rule for the works" if limit == "construction" else "nothing the program can count"


def holds_for(r: dict, works: str) -> bool:
    return ALL_WORKS in r["applies"] or works in r["applies"]


def kept_by_layout(r: dict, works: str = "turbines") -> bool:
    """Whether the land rules keep it: worked out, with a place, for this kind of works, and not superseded. A disputed one is kept until a
    person settles it. One that waits for an agreement is kept until the agreement is there in writing."""
    if r["status"] == "superseded" or r["form"] not in PLACED or not holds_for(r, works) or not how(r)[0]:
        return False
    return not (r["limit"] == "conditional" and r["asked"] == "agreed in writing")


# ---------- distances ----------

class Turbine:
    """The size of the turbine, as the distances need it."""

    def __init__(self, tip_m: float = 200.0, rotor_m: float = 160.0, foundation_m: float | None = None, half: dict | None = None):
        """half: half the width of the other works by their kind, for their own edge."""
        self.tip, self.rotor, self.foundation = float(tip_m), float(rotor_m), foundation_m
        self.radius = self.rotor / 2.0
        self.hub = self.tip - self.radius
        self.half = half or {}


def distance_m(r: dict, T: Turbine) -> float:
    """The distance of a rule as it is written, in metres: without what the measuring line adds."""
    if r["form"] == "outline":
        return 0.0
    return float(bl.buffer_rule_m(r["formula"], T.tip, T.rotor) if r["formula"] else r["value"] or 0.0)


def added_m(r: dict, T: Turbine, works: str = "turbines") -> float:
    """What the measuring line adds to the distance, in plan: a turbine is larger than its tower."""
    if works != "turbines":
        return float(T.half.get(works, 0.0)) if r["from"] != "tower" or r["form"] == "outline" else 0.0      # by its own edge
    if r["from"] == "foundation":
        return float(T.foundation) if T.foundation else T.radius
    return T.radius if r["from"] in ("tip_plan", "tip_3d", "works") else 0.0


def reach_m(r: dict, T: Turbine, works: str = "turbines", height_m: float | None = None) -> float:
    """How far from the feature the tower has to stand, on flat ground."""
    full = distance_m(r, T) + added_m(r, T, works)
    if r["from"] == "tip_3d" and works == "turbines":
        gap = max(0.0, T.hub - float(r["feature_height_m"] or 0.0 if height_m is None else height_m))
        return math.sqrt(max(0.0, full * full - gap * gap))
    return full


def _rings(s: dict, to_xy) -> list:
    return [np.column_stack(to_xy(np.array([p[0] for p in r], dtype=float), np.array([p[1] for p in r], dtype=float))) for r in (s["coords"] if s["kind"] == "polygon" else [s["coords"]])]


def _centre(rings: list, kind: str) -> np.ndarray:
    a = rings[0]
    if kind != "polygon":
        return (a.min(0) + a.max(0)) / 2.0 if len(a) > 1 else a[0]
    x, y = a[:, 0], a[:, 1]
    q = x[:-1] * y[1:] - x[1:] * y[:-1]
    s = q.sum()
    return np.array([((x[:-1] + x[1:]) * q).sum(), ((y[:-1] + y[1:]) * q).sum()]) / (3.0 * s) if s else a.mean(0)


def _gap(s: dict, r: dict, x: np.ndarray, y: np.ndarray, to_xy) -> tuple:
    """(distance in plan from each point to the place, its middle)."""
    rings = _rings(s, to_xy)
    mid = _centre(rings, s["kind"])
    if r["to"] == "centre":
        return np.hypot(x - mid[0], y - mid[1]), mid
    d = np.full(np.shape(x), np.inf)
    for q in rings:
        d = np.minimum(d, bl._dist_to_line(x, y, q))                                               # noqa: SLF001
    if s["kind"] == "polygon":
        d = np.where(bl._in_poly(np.ravel(x), np.ravel(y), rings).reshape(np.shape(x)), 0.0, d)    # noqa: SLF001
    return d, mid


def _on_side(r: dict, x, y, mid) -> np.ndarray:
    """The points that lie, seen from the middle of the place, between the two bearings."""
    if r["bearing_from"] is None:
        return np.ones(np.shape(x), bool)
    a, b = r["bearing_from"] % 360.0, r["bearing_to"] % 360.0
    brg = np.degrees(np.arctan2(np.asarray(x) - mid[0], np.asarray(y) - mid[1])) % 360.0
    return (brg - a) % 360.0 <= (b - a) % 360.0 if a != b else np.ones(np.shape(x), bool)


def _link_gap(s: dict, r: dict, x, y, z, T: Turbine, to_xy, ground) -> tuple:
    """How far the rotor's ball, and the tower, stay from a straight link between two points at their heights: (the smaller of the two
    distances, not known where a ground height is missing)."""
    a, b = _rings(s, to_xy)[0][:2]
    za, zb = float(r["height_a_m"]), float(r["height_b_m"])
    if r["datum"] == "ground":
        ga, gb = (float(ground(*p)) for p in (a, b)) if ground is not None else (0.0, 0.0)
        za, zb = za + ga, zb + gb
    v = np.array([b[0] - a[0], b[1] - a[1], zb - za])
    base = z if z is not None else np.zeros(np.shape(x))
    P = [x - a[0], y - a[1], base + T.hub - za]
    L2 = float(v @ v) or 1.0
    t = np.clip((P[0] * v[0] + P[1] * v[1] + P[2] * v[2]) / L2, 0, 1)
    ball = np.sqrt((P[0] - t * v[0]) ** 2 + (P[1] - t * v[1]) ** 2 + (P[2] - t * v[2]) ** 2) - T.radius
    h2 = v[0] ** 2 + v[1] ** 2 or 1.0
    u = np.clip((P[0] * v[0] + P[1] * v[1]) / h2, 0, 1)
    plan, high = np.hypot(P[0] - u * v[0], P[1] - u * v[1]), za + u * v[2]
    tower = np.where(high <= base + T.hub, plan, np.inf)                                            # the tower stands from the ground to the hub
    gap = np.minimum(ball, tower)
    return gap, ~np.isfinite(gap) if z is not None or r["datum"] == "ground" else np.ones(np.shape(x), bool)


def spots(r: dict, x, y, to_xy, T: Turbine, z=None, ground=None, works: str = "turbines") -> dict:
    """One record against points in metres (the towers, or points along a road): {"bad": where it is not kept, "unknown": where it
    cannot be said, "m": how far each stands by the rule's own measuring line, "need": what the rule asks for}. z: the ground height
    of each point, or None where the project holds none; ground: the ground height at any place, as ground(x, y)."""
    x, y = np.atleast_1d(np.asarray(x, dtype=float)), np.atleast_1d(np.asarray(y, dtype=float))
    n = np.shape(x)
    bad, unknown, best, need = np.zeros(n, bool), np.zeros(n, bool), np.full(n, np.inf), distance_m(r, T) if r["form"] in ("distance", "corridor", "outline") else None
    zz = None if z is None else np.atleast_1d(np.asarray(z, dtype=float))
    f, R = r["form"], T.radius
    for s in r["shapes"]:
        if f == "volume" and s["kind"] == "line":
            if works != "turbines":
                continue
            gap, blind = _link_gap(s, r, x, y, zz, T, to_xy, ground)
            hit = gap < float(r["value"]) - 1e-6
            bad |= hit & ~blind
            unknown |= blind
            best, need = np.minimum(best, np.where(np.isfinite(gap), gap, best)), float(r["value"])
            continue
        if f == "corridor" and s["kind"] != "line":
            continue
        d, mid = _gap(s, r, x, y, to_xy)
        side = _on_side(r, x, y, mid)
        if f in ("surface", "volume"):
            near = d < (R if works == "turbines" else 1e-9)
            near |= d == 0
            base, blind = (np.zeros(n) if zz is None else zz), np.zeros(n, bool)
            if r["datum"] == "sea":
                blind = near & (np.ones(n, bool) if zz is None else ~np.isfinite(zz))
            else:
                base = np.zeros(n)                                         # above the ground: the turbine's own height decides
            half = np.sqrt(np.maximum(0.0, R * R - np.minimum(d, R) ** 2))
            top = np.where(d == 0, T.tip, T.hub + half) if works == "turbines" else np.zeros(n)
            low = np.where(d == 0, 0.0, T.hub - half) if works == "turbines" else np.zeros(n)
            over = base + top - float(r["height_m"])
            hit = near & (over > 1e-6) if f == "surface" else near & (base + top >= float(r["height_low_m"])) & (base + low <= float(r["height_m"]))
            bad |= hit & side & ~blind
            unknown |= blind & side
            best = np.where(near & ~blind & side, np.minimum(best, -over), best)
            continue
        full = distance_m(r, T) + added_m(r, T, works)
        if r["from"] == "tip_3d" and works == "turbines":
            foot, high = 0.0, float(r["feature_height_m"] or 0.0)
            here = np.zeros(n) if zz is None or ground is None else np.where(np.isfinite(zz), zz, 0.0)
            if zz is not None and ground is not None:
                g = float(ground(*mid))
                foot = g if math.isfinite(g) else 0.0
            hub = here + T.hub
            gap = np.where(hub > foot + high, hub - foot - high, np.where(hub < foot, foot - hub, 0.0))
            far = np.sqrt(d * d + gap * gap) - R
            hit = far < distance_m(r, T) - 1e-6
        else:
            far = d - added_m(r, T, works)
            hit = d <= full if full > 0 else d == 0
        bad |= hit & side
        best = np.where(side, np.minimum(best, far), best)
    return {"bad": bad, "unknown": unknown & ~bad, "m": best, "need": need}


def cells(r: dict, grid, T: Turbine, heights: np.ndarray | None = None, ground=None, works: str = "turbines") -> tuple:
    """(the cells of the grid that a record rules out, the cells where it cannot be said). heights: the ground height of each cell."""
    bad, blind = np.zeros(grid.shape, bool), np.zeros(grid.shape, bool)
    if works == "turbines" and is_plain(r) or (r["form"] in ("distance", "outline", "corridor") and r["bearing_from"] is None and r["to"] != "centre" and not (r["from"] == "tip_3d" and heights is not None and works == "turbines")):
        for s in r["shapes"]:                                                                       # by the same cells as every feature of the baseline
            if r["form"] == "corridor" and s["kind"] != "line":
                continue
            reach = reach_m(r, T, works)
            got = bl.window_mask(bl.Item("stated", "", s["kind"], s["coords"], "other", r["id"], nobuild=reach <= 0), grid, reach)
            if got is not None:
                bad[got[0], got[1]] |= got[2]
        return bad, blind
    far = 0.0 if r["form"] in ("surface", "volume") else distance_m(r, T)
    far += max(T.radius, added_m(r, T, works)) + (float(r["value"] or 0.0) if r["form"] == "volume" else 0.0)
    for s in r["shapes"]:
        xy = np.vstack(_rings(s, grid.to_xy))
        c0, c1 = np.searchsorted(grid.x, xy[:, 0].min() - far - grid.res), np.searchsorted(grid.x, xy[:, 0].max() + far + grid.res)
        r0, r1 = np.searchsorted(grid.y, xy[:, 1].min() - far - grid.res), np.searchsorted(grid.y, xy[:, 1].max() + far + grid.res)
        if c1 <= c0 or r1 <= r0:
            continue
        X, Y = np.meshgrid(grid.x[c0:c1], grid.y[r0:r1])
        got = spots({**r, "shapes": [s]}, X.ravel(), Y.ravel(), grid.to_xy, T, None if heights is None else heights[r0:r1, c0:c1].ravel(), ground, works)
        bad[r0:r1, c0:c1] |= got["bad"].reshape(X.shape)
        blind[r0:r1, c0:c1] |= got["unknown"].reshape(X.shape)
    return bad, blind & ~bad


QUIET = "A confidential entry of the restrictions register"


def layer_label(r: dict, T: Turbine) -> str:
    """What the rule is called among the rules of a layout."""
    if r["confidential"]:
        return QUIET
    if is_plain(r):
        return f"Within {r['value']:,.0f} m of {r['name']} (stated by {r['office'] or SET_BY[r['set_by']]})"
    return f"{LIMITS[r['limit']][0]}: {r['name']}, {rule_text(r)} ({r['office'] or SET_BY[r['set_by']]})"


def layers(rows: list, grid, T: Turbine, heights=None, ground=None, works: str = "turbines") -> list:
    """The restrictions that keep land clear, as rules of the layout: [(label, cells ruled out)], one each."""
    return [(layer_label(r, T), cells(r, grid, T, heights, ground, works)[0]) for r in rows if kept_by_layout(r, works)]


# ---------- one record against the works ----------

ROUND_M = 0.5                                    # a position is given to a metre or so: a plain distance is kept when it is short by less


def against(rows: list, turbines: list, to_xy, T: Turbine, z=None, ground=None) -> list:
    """Every record against one set of turbines ({"id", "lat", "lon"}), by the exact distance of each and not by cells:
    [{"id", "state", "why", "nearest", "nearest_m", "need_m", "too_near": [{"id", "m", "short_m"}], "unknown": [ids], "blades": [{"id", "m"}]}].
    blades: the turbines whose tower keeps out of an outline while their blades reach so many metres into it.

    state: "kept", "not kept", "not known" (a value or a ground height is missing), "recorded" (the program does not check it), or ""
    where it asks nothing of a turbine: it holds for other works, was replaced, or waits for nothing any more."""
    out = []
    if turbines:
        x, y = to_xy(np.array([t["lat"] for t in turbines], dtype=float), np.array([t["lon"] for t in turbines], dtype=float))
        x, y = np.atleast_1d(np.asarray(x, dtype=float)), np.atleast_1d(np.asarray(y, dtype=float))
    for r in rows:
        ok, why = how(r)
        row = {"id": r["id"], "state": "", "why": why, "nearest": None, "nearest_m": None, "need_m": None, "too_near": [], "unknown": [], "blades": []}
        out.append(row)
        if r["status"] == "superseded":
            row["why"] = "superseded"
            continue
        if not holds_for(r, "turbines"):
            row["why"] = "it does not hold for turbines"
            continue
        if not r["known"]:
            row["state"] = "not known"
            continue
        if not ok:
            row["state"] = "recorded"
            continue
        if r["form"] not in PLACED:
            row.update(state="", why="worked out by the studies of noise, flicker and stops, not by a distance")
            continue
        if not kept_by_layout(r):
            row["why"] = "agreed in writing"
            continue
        if not turbines:
            row["why"] = "no layout yet"
            continue
        got = spots(r, x, y, to_xy, T, z, ground)
        slack = ROUND_M if is_plain(r) else 0.05
        m, need = got["m"], got["need"]
        # what is let pass is a little of a distance; a tower that stands on the ground itself is never let pass
        bad = got["bad"] & ((m < need - slack) | (m <= 0.0)) if need is not None else got["bad"]
        i = int(np.argmin(m)) if np.isfinite(m).any() else None
        if i is not None and need is not None:
            row.update(nearest=turbines[i]["id"], nearest_m=round(float(m[i]), 0 if is_plain(r) else 1))
        row["need_m"] = need
        row["too_near"] = [{"id": turbines[k]["id"], "m": round(float(m[k]), 0 if is_plain(r) else 1), "short_m": int(math.ceil((need if need is not None else 0.0) - float(m[k])))}
                           for k in np.argsort(np.where(bad, m, np.inf), kind="stable") if bad[k]]
        row["unknown"] = [turbines[k]["id"] for k in np.flatnonzero(got["unknown"])]
        if r["form"] == "outline" and added_m(r, T) < T.radius:
            over = T.radius - added_m(r, T) - m                                            # how far the blade tip reaches in, in plan
            row["blades"] = [{"id": turbines[k]["id"], "m": round(float(over[k]))} for k in np.argsort(-over, kind="stable") if over[k] >= 0.5 and not bad[k]]
        row["state"] = "not kept" if row["too_near"] else "not known" if row["unknown"] else "kept"
        row["why"] = "the project holds no ground height there" if row["state"] == "not known" else ""
    return out


def at_text(r: dict) -> str:
    """What is limited and where, in a sentence: "no turbine at Old camp", or "Approach surface (height)"."""
    what = LIMITS[r["limit"]][0].lower()
    return f"{what} at {r['name']}" if r["limit"] in ("no_works", "no_turbine") else f"{r['name']} ({what})"


def far_text(m: float) -> str:
    """How far a turbine stands by the rule's own measuring line. Counted from the blade tip it can be less than nothing."""
    return f"reaches {m_text(-m)} in" if m < 0 else m_text(m)


def not_kept_text(r: dict, row: dict, where: str) -> str:
    """One record that a layout does not keep, with the turbines to move or drop."""
    near = row["too_near"]
    ids = ", ".join(str(t["id"]) + ("" if row["need_m"] is None else f" ({far_text(t['m'])})") for t in near[:12]) + (f" and {len(near) - 12} more" if len(near) > 12 else "")
    paper = ", ".join(x for x in (who_text(r), r["paper"], r["date"]) if x)
    return f"A restriction is not kept in {where}: {at_text(r)}, {rule_text(r)}, by {paper}." + (" It is disputed." if r["status"] == "disputed" else "") + f" To move or drop: {ids}."


def heights_of(grid) -> tuple:
    """(the ground height of every cell, ground(x, y)) of a map of the terrain; (None, None) where it is a flat plan without heights."""
    if grid is None or getattr(grid, "source", "") == "flat" or grid.elev is None:
        return None, None

    def ground(x, y) -> float:
        return float(np.asarray(grid.sample(x, y))) if bool(np.all(grid.inside(x, y))) else math.nan
    return grid.elev, ground


def check(rows: list, turbines: list, grid, T: Turbine) -> list:
    """against(), with the ground heights that a map of the terrain holds. A turbine beyond it has no known height."""
    _, ground = heights_of(grid)
    z = None
    if ground is not None and turbines:
        x, y = grid.to_xy(np.array([t["lat"] for t in turbines], dtype=float), np.array([t["lon"] for t in turbines], dtype=float))
        z = np.array([ground(a, b) for a, b in zip(np.atleast_1d(x), np.atleast_1d(y))])
    return against(rows, turbines, grid.to_xy, T, z, ground)
