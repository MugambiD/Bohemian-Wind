"""A restrictions register for the invented Demo Ridge: one entry of nearly every kind, each beside the turbines of its layout."""
import math

from bohemian_wind import register


def off(c, north: float, east: float) -> tuple:
    return c[0] + north / 110574.0, c[1] + east / (111320.0 * math.cos(math.radians(c[0])))


def around(c, d: float, k: int = 8) -> list:
    return [off(c, d * math.cos(2 * math.pi * i / k), d * math.sin(2 * math.pi * i / k)) for i in range(k)]


def entries(positions: list) -> list:
    t = lambda i: (positions[i]["lat"], positions[i]["lon"])      # noqa: E731
    return [
        {"name": "Eagle nest on the cliff (invented)", "domain": "04", "limit": "no_turbine", "form": "distance", "value": 600, "from": "tip_plan", "kind": "point", "coords": [off(t(2), 350, 250)], "set_by": "specialist",
         "office": "Bird specialist (invented)", "maturity": "proposal", "paper": "Bird study, draft 2", "date": "2026-10-02", "clause": "p. 31", "species": "Eagle", "stage": "6"},
        {"name": "Graves by the old path (invented)", "domain": "02", "limit": "no_works", "form": "outline", "kind": "polygon", "coords": around(off(t(5), 60, 120), 90), "set_by": "authority", "office": "Heritage office (invented)",
         "maturity": "condition", "paper": "Letter 14", "date": "2026-09-12"},
        {"name": "Height limit east of the ridge (invented)", "domain": "08", "limit": "height", "form": "surface", "height_m": 60, "datum": "ground", "kind": "polygon", "coords": around(t(7), 300), "set_by": "authority",
         "office": "Civil aviation authority (invented)", "status": "disputed", "paper": "Answer to our letter", "date": "2026-11-03"},
        {"name": "Radio link across the site (invented)", "domain": "11", "limit": "no_turbine", "form": "volume", "known": "no", "kind": "line", "coords": [off(t(0), -300, -500), off(t(9), 200, 600)], "set_by": "authority",
         "office": "Operator of the link (invented)", "ask": "the operator of the link"},
        {"name": "Stops for bats in the warm months (invented)", "domain": "05", "limit": "operating", "form": "condition", "months": "4-10", "hour_from": "sunset", "hour_to": "sunrise", "wind_below": 5, "set_by": "specialist",
         "office": "Bat specialist (invented)", "maturity": "proposal", "paper": "Bat study", "date": "2026-10-20", "kind": "point", "coords": [t(1)]},
        {"name": "Environmental approval of the site (invented)", "domain": "09", "limit": "conditional", "form": "project", "set_by": "authority", "office": "Environmental agency (invented)", "maturity": "condition", "paper": "Decision 7 of 2025",
         "date": "2025-01-20", "until": "2026-12-01"},
        {"name": "Quiet promised to the school (invented)", "domain": "13", "limit": "receptor", "form": "threshold", "value": 45, "unit": "db", "set_by": "promise", "office": "Village council (invented)", "maturity": "agreed",
         "paper": "Minutes of the meeting", "date": "2026-08-14", "kind": "point", "coords": [off(t(4), -900, 0)]},
        {"name": "Land that may be opened up (invented)", "domain": "09", "limit": "construction", "form": "allowance", "value": 12, "set_by": "financier", "office": "Lender (invented)", "maturity": "proposal", "paper": "Term sheet annex",
         "date": "2026-11-20", "kind": "polygon", "coords": around(t(5), 4000)},
        {"name": "Old quarry road (invented)", "limit": "no_turbine", "form": "distance", "value": 200, "kind": "point", "coords": [off(t(9), -900, 700)], "set_by": "specialist", "office": "Surveyor (invented)", "status": "superseded",
         "settled_by": "Letter 15", "paper": "Letter 3", "date": "2026-03-01"},
    ]


def fill(project) -> list:
    """Every entry into the project's register: the entries as they are kept."""
    return [register.put(project, d) for d in entries(project.result("layout")["positions"])]
