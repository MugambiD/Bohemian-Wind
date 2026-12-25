"""Three libraries of values, kept apart: rules checked for a country, published reference values, and your own working values.

1. Rules checked for a country (environment/country_rules.json). The program ships none: it states no country's law. The user enters a
   rule with the law, its section, what it says, from where to where it counts, who is exempt, and the day it was checked. It is kept
   on the user's own computer, beside the screening profiles.
2. Published reference values (environment/reference_values.json). Each was found in its source's own text: the file says where, on
   which day, what kind of value it is and how it is measured. What could not be opened is named there and holds no value.
3. The user's own working values: assumptions.py and the screening profiles.

A reference value is offered and never applied. The user takes it as a working value of their own, tries it as a scenario, or leaves
it. A reach for asking or for a study is never drawn as an area without turbines: it only widens what the page asks about.

[COMPLIANCE] Published figures and what they were written for. None is a requirement of the place the user works in, and none takes land
until the user has said that it applies. Local law, the authorities and the specialists of the site come first.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .environment import baseline as bl

HERE = Path(__file__).with_name("environment")
KINDS = ("limit at a receptor", "screening level or reach", "safety setback", "consultation or assessment reach", "protection zone of a facility", "species guidance", "criterion without a distance")
REACH_KIND = KINDS[3]
CAN_BE_TRIED = (KINDS[2], KINDS[4], KINDS[5])                    # a distance that keeps turbines away; a reach for asking is none
OFFERED = "A published value, offered and not applied. It is no requirement."

# how far out something is looked for and asked about: starting values, in km. A screening profile can change each for a country
REACHES = {
    "airfield": ("Aerodromes", 30.0, "Practice of the United Kingdom for aerodromes with a radar (CAP 764, edition 7, paragraph 3.6)"),
    "radar": ("Navigation aids and air traffic radar", 15.0, "Zone for a detailed study round an air traffic radar in Europe (EUROCONTROL, edition 1.2, table 1); for navigation aids our own practice"),
    "weather_radar": ("Weather radar", 45.0, "The range in which turbines still show (World Meteorological Organization, 2009, section 2.1.2)"),
    "protected_area": ("Protected areas, bird areas, wetlands of world importance", 20.0, "Our own practice of a first look"),
    "nest": ("Nests of large eagles", 10.0, "How far nests are looked for in South Africa (BirdLife South Africa, 2021, pages 19 and 20)"),
}
WORLD_HERITAGE = "World Heritage: its buffer zone, and the views to and from it. The guidance gives no distance."
MAP_KM = {"airfields": 30.0, "protected areas": 20.0}             # as far as the open map may be asked for these two kinds, and for no other


class LibraryError(bl.BaselineError):
    pass


_SHIPPED: dict = {}


def shipped(name: str) -> dict:
    if name not in _SHIPPED:
        _SHIPPED[name] = json.loads((HERE / name).read_text(encoding="utf-8"))
    return _SHIPPED[name]


# ---------- library 2: published reference values ----------

def values(category: str | None = None) -> list:
    """The published values, or those that could inform one category of the baseline."""
    return [dict(v) for v in shipped("reference_values.json")["values"] if category is None or category in v["for"]]


def value(vid: str) -> dict:
    for v in values():
        if v["id"] == vid:
            return v
    raise LibraryError(f"There is no published value called {vid}.")


def not_opened() -> list:
    return [dict(x) for x in shipped("reference_values.json")["not_opened"]]


def source_text(v: dict) -> str:
    return f"{v['by']}, {v['source']} ({v['edition']}), {v['where']}"


def value_text(v: dict) -> str:
    if v["value"] is None:
        return "no number"
    if v["unit"] == "m":
        return f"{v['value'] / 1000:g} km" if v["value"] >= 1000 else f"{v['value']:g} m"
    if v["unit"].startswith("%"):
        return f"{v['value']:g} {v['unit']}"
    return f"{v['value']:g} {v['unit']}"


def can_be_tried(v: dict) -> bool:
    """Whether a value can be tried as a scenario or taken as a working distance: a distance that keeps turbines away."""
    return v["kind"] in CAN_BE_TRIED and v["value"] is not None and v["from"] != "works" and (v["unit"] == "m" or bool(v.get("formula")))


def shown(v: dict) -> dict:
    """A value for the page and the record, with everything that has to stand beside it."""
    return {**v, "text": value_text(v), "source_text": source_text(v), "can_be_tried": can_be_tried(v), "offered": OFFERED}


def as_restriction(v: dict, features: list, name: str) -> dict:
    """The fields of a restriction with a published value: the developer's own working value until somebody else has set it."""
    return {"name": name, "features": features, "limit": "no_turbine", "form": "distance", "value": v["value"] if v["unit"] == "m" else None, "formula": v.get("formula") or "", "from": v["from"] if v["from"] != "works" else "tower",
            "to": v["to"], "set_by": "developer", "maturity": "working", "paper": v["source"], "author": v["by"], "date": "", "revision": v["edition"][:40], "clause": v["where"], "link": v["link"],
            "notes": f"A published value taken as a working value. {v['measured'][:1].upper() + v['measured'][1:]}. {v['note']}".strip()}


# ---------- library 1: rules checked for a country ----------

RULE_FIELDS = (("country", "Country"), ("law", "The law or regulation"), ("section", "Section or clause"), ("says", "What it says, in your own words"), ("value", "Distance, m"), ("category", "Category it is about"), ("measured", "From where to where it counts"),
               ("exempt", "Who is exempt"), ("checked", "The day it was checked"), ("how", "How it was read"), ("link", "Link"))
HOW_READ = ("the law's own text", "an official page", "second-hand")


def home() -> Path:
    return Path.home() / ".bohemian-wind" / "country_rules.json"


def rules(path: Path | None = None) -> list:
    """The rules the user has entered on this computer. The program adds none of its own."""
    p = Path(path) if path else home()
    mine = []
    if p.exists():
        try:
            mine = list(json.loads(p.read_text(encoding="utf-8")).get("rules") or [])
        except (OSError, ValueError, AttributeError) as e:
            raise LibraryError(f"The rules of this computer could not be read ({p}): {e}") from e
    return [*shipped("country_rules.json")["rules"], *mine]


def save_rule(d: dict, path: Path | None = None) -> dict:
    """A rule of a country's law as the user has checked it."""
    r = {k: str(d.get(k) if d.get(k) is not None else "").strip()[:400] for k, _ in RULE_FIELDS}
    for k in ("country", "law", "section", "says", "measured"):
        if not r[k]:
            raise LibraryError(f"{dict(RULE_FIELDS)[k]}: a rule says it.")
    r["checked"] = bl._date(r["checked"])                                  # noqa: SLF001
    if len(r["checked"]) != 10:
        raise LibraryError("The day the rule was checked is written as 2026-12-24.")
    if r["how"] not in HOW_READ:
        raise LibraryError(f"How it was read is one of: {', '.join(HOW_READ)}.")
    if not r["exempt"]:
        raise LibraryError("Say who is exempt, or write that you found nobody exempt.")
    if r["category"] and r["category"] not in bl.BY_KEY:
        raise LibraryError(f"Unknown category {r['category']!r}.")
    if r["value"]:
        try:
            r["value"] = float(r["value"].replace(",", ""))
            if not 0 <= r["value"] <= 20000:
                raise ValueError
        except ValueError:
            raise LibraryError("The distance is a number of metres from 0 to 20,000.") from None
    else:
        r["value"] = None
    r["id"] = re.sub(r"[^a-z0-9]+", "-", f"{r['country']} {r['law']} {r['section']}".lower()).strip("-")[:80]
    p = Path(path) if path else home()
    mine = [x for x in rules(p) if x["id"] != r["id"] and x not in shipped("country_rules.json")["rules"]]
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"format": "bohemian-wind-country-rules/1", "rules": [*mine, r]}, indent=1, ensure_ascii=False), encoding="utf-8")
    return r


def drop_rule(rid: str, path: Path | None = None) -> None:
    p = Path(path) if path else home()
    mine = [x for x in rules(p) if x not in shipped("country_rules.json")["rules"]]
    if not any(x["id"] == rid for x in mine):
        raise LibraryError("There is no such rule on this computer.")
    p.write_text(json.dumps({"format": "bohemian-wind-country-rules/1", "rules": [x for x in mine if x["id"] != rid]}, indent=1, ensure_ascii=False), encoding="utf-8")


def rule_source(r: dict) -> str:
    age = (date.today() - date.fromisoformat(r["checked"])).days // 365
    return f"{r['country']}: {r['law']}, {r['section']}; checked {r['checked']} ({r['how']})" + (f", {age} years ago" if age >= 2 else "") + f"; exempt: {r['exempt']}"


# ---------- how far something is looked for and asked about ----------

def reaches(own: dict | None = None) -> dict:
    """{what: km}: the starting reaches, with those of the project or of a screening profile in their place."""
    return {k: float((own or {}).get(k) if (own or {}).get(k) not in (None, "") else v[1]) for k, v in REACHES.items()}


def reach_of(it: bl.Item) -> str | None:
    """Which reach a feature of the baseline falls under, or None."""
    t = f"{it.name} {it.notes}".lower()
    if it.category == "radar":
        return "weather_radar" if re.search(r"weather|meteo|rain", t) else "radar"
    if it.category == "biodiversity":
        return "protected_area" if re.search(r"bird area|biodiversity area|\biba\b|\bkba\b|ramsar", t) else "nest"
    if it.category == "wetland":
        return "protected_area" if "ramsar" in t else None
    return {"airfield": "airfield", "protected_area": "protected_area", "outer_zone": "protected_area"}.get(it.category)


def within(b: bl.Baseline, own: dict | None = None) -> list:
    """The features that lie within the reach for asking, the nearest first: [{"id", "name", "label", "category", "km", "reach", "reach_km"}]."""
    from .environment.desk_baseline import areas_xy, gap_m  # noqa: PLC0415
    km, polys, out = reaches(own), None, []
    for it in b.items:
        k = reach_of(it) if it.status != "Not found" else None
        if k is None:
            continue
        if polys is None:
            polys = areas_xy(b.project_area, b.xy)
        gap = gap_m(it, polys, b.xy) / 1000.0
        if gap <= km[k]:
            out.append({"id": it.id, "name": it.name, "label": bl.BY_KEY[it.category].label, "category": it.category, "km": round(gap, 1), "reach": k, "reach_km": km[k]})
    return sorted(out, key=lambda r: (r["km"], r["id"]))
