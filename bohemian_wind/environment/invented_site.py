"""An invented site for the examples and the tests of the restrictions register: nothing here is real.

It lies in the open ocean, so that no feature, office, paper or distance on it can be taken for one of a real place. The project area is
a rectangle of 6 by 8 km, with a gentle ridge from south to north, twelve features, eight turbines, and one restriction for every kind
of limit and every form of rule.
"""
from __future__ import annotations

import datetime as _dt
import math
from pathlib import Path

import numpy as np

from .. import terrain
from . import baseline as bl
from . import restrictions as restr

LAT, LON = -2.0, -20.0
NAME, CODE = "Invented site", "INVENT"
TIP, ROTOR = 195.0, 150.0
DAY = _dt.date(2026, 12, 1)
OFFICE = {k: f"{w} (invented)" for k, w in {"nature": "Nature office", "heritage": "Heritage office", "air": "Air office", "links": "Link operator", "water": "Water office", "birds": "Bird office",
                                            "bats": "Bat office", "council": "Valley council", "bank": "Example bank", "mine": "Mining office"}.items()}


def at(x: float, y: float) -> tuple:
    """The place x metres east and y metres north of the middle."""
    m_lon, m_lat = terrain.metres_per_degree(LAT)
    return LAT + y / m_lat, LON + x / m_lon


def ground(x, y):
    """Metres above the sea: a ridge along the middle, 1,400 m at its crest and 1,250 m beside it."""
    return 1250.0 + 150.0 * np.exp(-(np.asarray(x, dtype=float) / 900.0) ** 2) + 0.0 * np.asarray(y, dtype=float)


def grid(half_km: float = 8.0, res: float = 100.0) -> terrain.Grid:
    return terrain.from_function(ground, LAT, LON, half_km, res, source="invented ground")


def ring(x0: float, y0: float, x1: float, y1: float) -> list:
    c = [at(x0, y0), at(x1, y0), at(x1, y1), at(x0, y1)]
    return c + c[:1]


def turbines() -> list:
    return [{"id": f"T{k}", "lat": at(x, y)[0], "lon": at(x, y)[1]} for k, (x, y) in enumerate(((0, 3000), (0, 2300), (0, 1600), (0, 900), (0, 200), (0, -500), (0, -1200), (0, -1900)), 1)]


# (ID, category, kind, places in metres, name, how high it stands)
FEATURES = (
    ("H1", "house", "point", ((-1500, 1000),), "West farm"),
    ("H2", "house", "point", ((900, -1200),), "East farm"),
    ("G1", "cemetery", "point", ((-2300, -3000),), "Old graves"),
    ("S1", "sacred_site", "polygon", ((1800, 2400), (2100, 2400), (2100, 2700), (1800, 2700)), "Round hill"),
    ("N1", "biodiversity", "point", ((2400, -400),), "Eagle nest"),
    ("P1", "protected_area", "polygon", ((-2900, 3000), (-2200, 3000), (-2200, 3900), (-2900, 3900)), "Quiet woods"),
    ("A1", "airfield", "line", ((2300, -3600), (2900, -3000)), "Grass strip"),
    ("M1", "radar", "point", ((-2700, -1500),), "Weather mast"),
    ("Q1", "quarry", "polygon", ((-2600, 200), (-2300, 200), (-2300, 500), (-2600, 500)), "Stone pit"),
    ("R1", "stream", "line", ((-3000, -2300), (0, -2500), (3000, -2300)), "Reed stream"),
    ("W1", "main_road", "line", ((-3000, 1900), (-1300, 1900), (-1300, 4000)), "Valley road"),
    ("F1", "forest", "polygon", ((600, 700), (1100, 700), (1100, 1300), (600, 1300)), "Pine wood"),
)


def baseline(n: str | None = None) -> bl.Baseline:
    """The invented baseline, in memory: "1A" (the usual one) and "1B" of format 2, "1" and "2" of format 1, with its starting distances."""
    fmt = 1 if str(n) in ("1", "2") else 2
    tag = str(n or "1A").upper()
    b = bl.Baseline(path=Path(f"{DAY:%Y%m%d}_{CODE}_Baseline{tag}_Rev01.zip"), format=fmt, origin=(LAT, LON), project_area=[[ring(-3000, -4000, 3000, 4000)]])
    b.name = bl.parse_name(b.path.name)
    for fid, cat, kind, pts, name in FEATURES:
        c = bl.BY_KEY[cat]
        co = [at(*p) for p in pts]
        b.items.append(bl.Item(kind, "", kind, [co + co[:1]] if kind == "polygon" else co, cat, fid, source="Field survey", given="Invented", nobuild=c.nobuild, receptor=c.receptor, status="Verified", name=name, date="2026-11-20", fmt=fmt))
    return b


def restrictions() -> list:
    """One entry or more for each of the eleven limits and each of the ten forms, as a form or a table gives them."""
    paper = lambda office, title, day, clause="": {"office": OFFICE[office], "paper": title + " (invented)", "date": day, "clause": clause, "country": "Nowhere"}      # noqa: E731
    return [
        {"id": "R1", "name": "Old graves", "features": "G1", "limit": "no works", "form": "distance", "value": 150, "from": "works", "to": "nearest", "set_by": "authority", "maturity": "condition", "stage": 10, **paper("heritage", "Permit 4", "2026-10-02", "section 3"),
         "until": "2028-10-01"},
        {"id": "R2", "name": "Eagle nest", "features": "N1", "limit": "no turbine", "form": "distance", "value": 1000, "from": "tip_plan", "to": "nearest", "set_by": "specialist", "maturity": "proposal", "stage": 6, "species": "an eagle",
         **paper("birds", "Bird study, draft", "2026-09-12", "page 41")},
        {"id": "R3", "name": "Pine wood", "features": "F1", "domain": "05", "limit": "no turbine", "form": "distance", "value": 50, "from": "tip_3d", "to": "nearest", "feature_height_m": 15, "set_by": "specialist", "maturity": "agreed", "stage": 6, **paper("bats", "Bat study", "2026-08-30", "page 12")},
        {"id": "R4", "name": "Weather mast, looking east", "features": "M1", "limit": "no turbine", "form": "distance", "value": 2000, "from": "tower", "to": "centre", "bearing_from": 60, "bearing_to": 120, "set_by": "authority", "maturity": "proposal", "status": "disputed", "stage": 5,
         **paper("air", "Letter 7", "2026-07-15")},
        {"id": "R5", "name": "Round hill, as the council drew it", "domain": "02", "shapes": [{"kind": "polygon", "coords": [ring(1600, 2200, 2300, 2900)]}], "limit": "no works", "form": "outline", "set_by": "promise", "maturity": "agreed", "asked": "agreed in writing", "stage": 5,
         **paper("council", "Minutes of the meeting", "2026-06-20")},
        {"id": "R6", "name": "Bird path along the stream", "features": "R1", "domain": "04", "limit": "no turbine", "form": "corridor", "value": 300, "from": "tower", "set_by": "specialist", "maturity": "proposal", "stage": 6, **paper("birds", "Bird study, draft", "2026-09-12", "page 47")},
        {"id": "R7", "name": "Approach to the grass strip", "domain": "08", "shapes": [{"kind": "polygon", "coords": [ring(-3000, -4000, 3000, -1500)]}], "limit": "height", "form": "height surface", "height_m": 1590, "datum": "sea", "set_by": "authority", "maturity": "proposal", "stage": 8,
         **paper("air", "Letter 9", "2026-10-11")},
        {"id": "R8", "name": "Radio link over the ridge", "domain": "11", "shapes": [{"kind": "line", "coords": [at(-2900, 1250), at(2900, 1250)]}], "limit": "no turbine", "form": "three-dimensional volume", "height_a_m": 1450, "height_b_m": 1450, "datum": "sea", "value": 25, "from": "tip_3d",
         "set_by": "authority", "maturity": "proposal", "stage": 5, **paper("links", "Reply to our question", "2026-05-04")},
        {"id": "R9", "name": "Runway surfaces", "features": "A1", "shapes": [{"kind": "polygon", "coords": [ring(1500, -4000, 3000, -2500)]}], "limit": "height", "form": "height surface", "sloped": "yes", "set_by": "authority", "known": "yes", "maturity": "proposal", "stage": 5,
         **paper("air", "Letter 9", "2026-10-11")},
        {"id": "R10", "name": "Old workings", "shapes": [{"kind": "polygon", "coords": [ring(-2700, 100, -2200, 600)]}], "domain": "10", "limit": "hold until investigated", "form": "outline", "set_by": "developer", "stage": 2, "notes": "Nobody knows how far the shafts reach."},
        {"id": "R11", "name": "Quiet woods, outer zone", "features": "P1", "limit": "only with a named agreement or permit", "form": "distance", "value": 400, "set_by": "authority", "maturity": "proposal", "asked": "asked", "ask": OFFICE["nature"], "stage": 5, **paper("nature", "Letter 2", "2026-04-18")},
        {"id": "R12", "name": "Navigation beacon", "features": "M1", "limit": "no turbine", "form": "distance", "known": "no", "ask": OFFICE["air"], "asked": "asked", "set_by": "authority", **paper("air", "", "")},
        {"id": "R13", "name": "Noise at homes", "features": "H1; H2", "limit": "limit at a receptor", "form": "threshold at a receptor", "value": 45, "unit": "dB(A)", "domain": "13", "set_by": "authority", "maturity": "condition", "stage": 10, **paper("nature", "Permit 4", "2026-10-02", "section 8")},
        {"id": "R14", "name": "Bats after sunset", "domain": "05", "limit": "operating rule", "form": "time window", "applies": "turbines", "months": "10-4", "hour_from": "sunset-0.5", "hour_to": "sunrise", "wind_below": 5.5, "temp_above": 12, "set_by": "specialist", "maturity": "proposal",
         "stage": 6, **paper("bats", "Bat study", "2026-08-30", "page 15")},
        {"id": "R15", "name": "No works while the eagles breed", "features": "N1", "limit": "construction rule", "form": "time window", "dates": "15 April to 31 October", "applies": "all works", "set_by": "specialist", "maturity": "proposal", "stage": 6,
         **paper("birds", "Bird study, draft", "2026-09-12", "page 44")},
        {"id": "R16", "name": "A stop when an eagle comes near", "features": "N1", "limit": "operating rule", "form": "condition", "event": "an eagle is seen within 600 m of a turbine", "set_by": "financier", "maturity": "proposal", "stage": 11, **paper("bank", "Review, first draft", "2026-11-02", "point 6")},
        {"id": "R17", "name": "Ground that may be disturbed", "domain": "03", "limit": "construction rule", "form": "allowance", "value": 25, "applies": "all works", "set_by": "authority", "maturity": "condition", "stage": 10, **paper("nature", "Permit 4", "2026-10-02", "section 9")},
        {"id": "R18", "name": "Search for dead birds and bats", "domain": "04", "limit": "monitoring with a trigger", "form": "condition on the whole project", "watched": "dead birds and bats under every turbine, for two years", "trigger": "more than two eagles in a year",
         "follows": "the operating rules are written again with the bird office", "set_by": "authority", "maturity": "condition", "stage": 10, "until": "2027-02-15", **paper("nature", "Permit 4", "2026-10-02", "section 12")},
        {"id": "R19", "name": "The way to Round hill", "shapes": [{"kind": "line", "coords": [at(-1300, 2100), at(1800, 2550)]}], "domain": "02", "limit": "access kept open", "form": "corridor", "value": 5, "set_by": "promise", "maturity": "agreed", "asked": "agreed in writing", "stage": 5,
         **paper("council", "Minutes of the meeting", "2026-06-20")},
        {"id": "R20", "name": "Lights that only burn when an aircraft is near", "domain": "08", "limit": "design rule", "form": "condition on the whole project", "applies": "turbines", "set_by": "authority", "maturity": "proposal", "stage": 8, **paper("air", "Letter 9", "2026-10-11")},
        {"id": "R21", "name": "Permit for the whole project", "domain": "15", "limit": "conditional", "form": "condition on the whole project", "together": "a neighbour's wind farm (invented)", "set_by": "authority", "maturity": "condition", "stage": 10, "starts": "2026-10-02", "until": "2026-11-30",
         "notes": "Runs out unless it is renewed.", **paper("nature", "Permit 4", "2026-10-02")},
        {"id": "R22", "name": "Eagle nest, first draft", "features": "N1", "limit": "no turbine", "form": "distance", "value": 3000, "set_by": "specialist", "maturity": "proposal", "status": "superseded", "settled_by": "Bird study, draft of 12 September 2026 (invented)", "stage": 5,
         **paper("birds", "Note on the nest", "2026-05-30")},
    ]


def records(b: bl.Baseline | None = None) -> list:
    return [restr.read(d, b or baseline()) for d in restrictions()]


def tower_at(m: float) -> tuple:
    """A place m metres due east of the middle, for a hand check."""
    return at(m, 0.0) if math.isfinite(m) else at(0.0, 0.0)
