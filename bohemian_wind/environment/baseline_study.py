"""The baseline assessment: what is there, and what it rules out.

It takes a site baseline (environment.baseline), the distances kept round its features and the distances that somebody has
stated for a named place, and says for the project area:

- the no-build area (features on which nothing may be built), the no-turbine area (those, and the distance kept round every
  feature) and the land left;
- for every category what it takes, and what it alone takes: the land that nothing else rules out, which is the land that
  comes free when that one constraint is taken out;
- what is known: each category is confirmed present, confirmed absent, none mapped, conflicting or unknown (evidence.py).
  "None mapped" is never read as none;
- which stated distances a layout keeps and which it does not, with the turbines to move or drop.

How the land is counted. On cells of 10 m (larger for a very large area), by the same rules as the layout's: a cell is ruled
out when its middle lies on a feature where nothing may be built or within the distance kept round it, measured exactly from
the feature itself. The rotor stays inside the project area. A turbine is checked by its own exact distances, not by cells.

Which distance is used is not decided here: baseline.buffer_of() is the one place, and its order is unchanged (a value set in
the project for a category, then the feature's own, then the category's starting value). A stated distance comes on top of all
of them and always holds: it is never made smaller by a category's value.

What is left to others. An outer zone of a protected place (a buffer zone, a protection zone, a corridor) is taken as the
outline its authority gives, never worked out from the core. Birds and bats stay "unknown" until a survey by a named expert.
Whose land it is, and who must agree, is recorded as stated; what is not known is said to be not known. The assessment
manages no titles, no agreements and no tasks, and it gives no score.

[COMPLIANCE] The assessment is a screening record prepared by the user. It is not an environmental impact assessment, and no
screen or report made from it says that a legal requirement is met. Distances the program proposes are provisional working
values, never legal requirements: local law comes first.
"""
from __future__ import annotations

import datetime as _dt
import math
import re
from dataclasses import dataclass, field

import numpy as np

from .. import assumptions as assume
from .. import evidence as ev
from ..terrain import Grid
from . import baseline as bl
from .constraints import Feature, near_line, polygon_mask

NOTICE = ("A screening record prepared by its user. It is not an environmental impact assessment, and it does not say that anything the law "
          "asks for has been done.")
MAX_CELLS = 1.5e6
CELL_M = 10.0
OLD_YEARS = 3
_TOPIC = {"homes": "Homes and other buildings", "protected": "Protected areas", "heritage": "Graves, shrines and heritage sites",
          "aviation": "Airfields, radar and flight paths", "telecom": "Telecom masts and radio links"}
ROLES = {"authority": "an authority", "expert": "an expert", "neighbour": "a neighbour", "developer": "the developer, in public"}
LOOKING = ("lodge", "viewpoint", "heritage")                      # places that look at the site
SURVEY_ONLY = ("biodiversity",)                                    # unknown until somebody who knows has looked
POSSIBLE_HOMES = ("building_unknown",)
GROUND = ("Verified", "Changed", "New")                            # statuses that say somebody has been there
# who is asked about a constraint, as a rule of thumb for the open points; the user writes the name of the office or person
WHO = {"highway": "the road authority", "main_road": "the road authority", "minor_road": "the local road office", "railway": "the railway's owner",
       "transmission_line": "the grid's owner", "distribution_line": "the distribution company", "substation": "the grid's owner", "tower": "the tower's operator",
       "telecom_line": "the line's operator", "water_pipeline": "the pipeline's operator", "fuel_pipeline": "the pipeline's operator", "airfield": "the civil aviation authority",
       "radar": "its owner", "military": "the ministry of defence", "protected_area": "the protected area's authority", "outer_zone": "the authority that drew it",
       "wildlife_corridor": "the wildlife authority", "biodiversity": "a named bird or bat expert", "heritage": "the heritage authority", "sacred_site": "the community",
       "cemetery": "the families and the community", "river": "the water authority", "stream": "the water authority", "water_body": "the water authority",
       "wetland": "the environment authority", "canal": "the water authority", "quarry": "the holder of the licence", "existing_turbine": "its owner",
       "met_mast": "its owner", "survey_beacon": "the survey office", "land_unavailable": "the landowner"}


class StudyError(bl.BaselineError):
    pass


# ---------- the land, cell by cell ----------

@dataclass
class Land:
    """The project area on cells, and what each category, each feature and each stated distance rules out of it."""
    grid: Grid
    inside: np.ndarray                       # the project area
    edge: np.ndarray                         # its rim, where the rotor would reach over
    cats: dict = field(default_factory=dict)           # {category: cells}
    n_cats: np.ndarray = None                # how many categories rule a cell out
    n_items: np.ndarray = None               # how many features do
    last: np.ndarray = None                  # the last of them: the only one where n_items is 1
    stated: dict = field(default_factory=dict)         # {id of a stated distance: cells}
    n_stated: np.ndarray = None
    no_build: np.ndarray = None
    cell_km2: float = 0.0                    # what one cell counts for: the cells of the project area add up to its size by its corners

    def km2(self, mask: np.ndarray) -> float:
        return float(mask.sum() * self.cell_km2)

    @property
    def no_turbine(self) -> np.ndarray:
        return (self.n_cats > 0) | (self.n_stated > 0)

    @property
    def left(self) -> np.ndarray:
        return self.inside & ~self.edge & ~self.no_turbine

    def freed_by(self, category: str) -> np.ndarray:
        """The cells that come free when one category is taken out: those that nothing else rules out."""
        m = self.cats.get(category)
        return np.zeros(self.grid.shape, bool) if m is None else m & self.inside & ~self.edge & (self.n_cats == 1) & (self.n_stated == 0)

    def freed_by_stated(self, sid: str) -> np.ndarray:
        m = self.stated.get(sid)
        return np.zeros(self.grid.shape, bool) if m is None else m & self.inside & ~self.edge & (self.n_cats == 0) & (self.n_stated == 1)

    def freed_by_item(self, k: int) -> np.ndarray:
        return self.inside & ~self.edge & (self.n_stated == 0) & (self.n_items == 1) & (self.last == k)


def study_grid(b: bl.Baseline, lat0: float | None = None, lon0: float | None = None, res: float | None = None) -> Grid:
    """Flat cells over the project area, measured from lat0, lon0: in a project the place its wind map is measured from, so that
    every distance is the same number there and here."""
    if not b.project_area:
        raise StudyError("There is no project area: give its outline first.")
    lat0, lon0 = (b.origin if lat0 is None else (float(lat0), float(lon0)))
    g = Grid(x=np.array([0.0, 1.0]), y=np.array([0.0, 1.0]), elev=np.zeros((2, 2)), lat0=lat0, lon0=lon0, source="flat")
    pts = np.array([q for p in b.project_area for q in p[0]])
    x, y = g.to_xy(pts[:, 0], pts[:, 1])
    if res is None:
        res = max(CELL_M, 5.0 * math.ceil(math.sqrt(max(float(np.ptp(x)), 1.0) * max(float(np.ptp(y)), 1.0) / MAX_CELLS) / 5.0))
    xs = np.arange(math.floor(x.min() / res) - 1, math.ceil(x.max() / res) + 2) * res
    ys = np.arange(math.floor(y.min() / res) - 1, math.ceil(y.max() / res) + 2) * res
    return Grid(x=xs, y=ys, elev=np.zeros((len(ys), len(xs)), np.float32), lat0=lat0, lon0=lon0, source="flat")


def _place(s: dict) -> bl.Item:
    return bl.Item("stated", "", s.get("kind") or "point", s["coords"], "other", s.get("id") or "")


def land(b: bl.Baseline, grid: Grid, tip_m: float, rotor_m: float, overrides: dict | None = None, stated: list | None = None) -> Land:
    shape = grid.shape
    inside, edge = np.zeros(shape, bool), np.zeros(shape, bool)
    for p in b.project_area:
        inside |= polygon_mask(grid, Feature("polygon", p))
        for ring in p:
            if rotor_m > 0:
                edge |= near_line(grid, Feature("line", list(ring)), rotor_m / 2.0)
    L = Land(grid, inside, edge & inside, n_cats=np.zeros(shape, np.int16), n_items=np.zeros(shape, np.int32), last=np.full(shape, -1, np.int32),
             n_stated=np.zeros(shape, np.int16), no_build=np.zeros(shape, bool), cell_km2=grid.res ** 2 / 1e6)
    n, size = int(inside.sum()), bl.project_area_km2(b)
    if n and size > 0:                       # one figure for the project area on every page, and parts that add up to it
        L.cell_km2 = size / n
    for k, it in enumerate(b.items):
        got = bl.window_mask(it, grid, bl.buffer_of(it, overrides, tip_m, rotor_m)[0])
        if got is not None:
            rows, cols, m = got
            L.cats.setdefault(it.category, np.zeros(shape, bool))[rows, cols] |= m
            L.n_items[rows, cols] += m
            L.last[rows, cols] = np.where(m, k, L.last[rows, cols])
        if it.nobuild:                       # its own ground: a line or a point has a width of its own
            wide = 0.0 if it.kind == "polygon" else (it.nobuild_m or bl.FEATURE_HALF_M)
            own = bl.window_mask(bl.Item(it.role, "", it.kind, it.coords, it.category, it.id, nobuild=True, nobuild_m=wide or None), grid, 0.0)
            if own is not None:
                L.no_build[own[0], own[1]] |= own[2]
    for m in L.cats.values():
        L.n_cats += m
    for s in stated or []:
        got = bl.window_mask(_place(s), grid, float(s["distance_m"]))
        m = np.zeros(shape, bool)
        if got is not None:
            m[got[0], got[1]] = got[2]
        L.stated[s["id"]] = m
        L.n_stated += m
    return L


def stated_layers(stated: list, grid: Grid) -> list:
    """The stated distances as rules of the layout: one (label, cells ruled out) each (environment.constraints.buildable)."""
    out = []
    for s in stated:
        m = np.zeros(grid.shape, bool)
        got = bl.window_mask(_place(s), grid, float(s["distance_m"]))
        if got is not None:
            m[got[0], got[1]] = got[2]
        out.append((f"Within {float(s['distance_m']):,.0f} m of {s['place']} (stated by {s['who'] or ROLES[s['role']]})", m))
    return out


# ---------- distances ----------

def point_gaps(it: bl.Item, x: np.ndarray, y: np.ndarray, to_xy) -> np.ndarray:
    """The distance from each point to a feature, metres; 0 on it (inside an area)."""
    rings = [np.column_stack(to_xy(np.array([p[0] for p in r], dtype=float), np.array([p[1] for p in r], dtype=float))) for r in (it.coords if it.kind == "polygon" else [it.coords])]
    d = np.full(np.shape(x), np.inf)
    for r in rings:
        d = np.minimum(d, bl._dist_to_line(x, y, r))          # noqa: SLF001
    if it.kind == "polygon":
        d = np.where(bl._in_poly(x, y, rings), 0.0, d)         # noqa: SLF001
    return d


def check_stated(stated: list, turbines: list, to_xy) -> list:
    """Every stated distance against one set of turbines ({"id", "lat", "lon"}): the nearest turbine, how far it stands, whether
    the distance is kept (counted from the tower to the nearest point of the place), and the turbines that stand too near."""
    out = []
    if turbines:
        x, y = to_xy(np.array([t["lat"] for t in turbines], dtype=float), np.array([t["lon"] for t in turbines], dtype=float))
        x, y = np.atleast_1d(x), np.atleast_1d(y)
    for s in stated:
        row = {"id": s["id"], "place": s["place"], "distance_m": float(s["distance_m"]), "nearest": None, "nearest_m": None, "kept": None, "too_near": []}
        if turbines:
            d = point_gaps(_place(s), x, y, to_xy)
            i = int(np.argmin(d))
            row.update(nearest=turbines[i]["id"], nearest_m=round(float(d[i])), kept=bool(d[i] >= row["distance_m"] - 0.5),
                       too_near=[{"id": turbines[k]["id"], "m": round(float(d[k])), "short_m": int(math.ceil(row["distance_m"] - float(d[k])))} for k in np.argsort(d, kind="stable")
                                 if d[k] < row["distance_m"] - 0.5])
        out.append(row)
    return out


def not_kept_text(s: dict, row: dict, where: str) -> str:
    """The finding for one stated distance that a layout does not keep, with the turbines to move or drop."""
    said = ", ".join(x for x in (s.get("who") or ROLES[s["role"]], s.get("document"), s.get("date")) if x)
    near = row["too_near"]
    ids = ", ".join(f"{t['id']} ({_km(t['m'], s['distance_m'])})" for t in near[:12]) + (f" and {len(near) - 12} more" if len(near) > 12 else "")
    return (f"A stated distance is not kept: {_km(s['distance_m'])} from {s['place']}, stated by {said}. In {where} the nearest turbine is {row['nearest']}, at {_km(row['nearest_m'], s['distance_m'])}. "
            f"To move or drop: {ids}.")


def not_kept(stated: list, rows: list, where: str = "this layout") -> list:
    """not_kept_text for every stated distance of check_stated's rows that is not kept."""
    by = {s["id"]: s for s in stated}
    return [not_kept_text(by[r["id"]], r, where) for r in rows if r["kept"] is False]


def check_turbines(b: bl.Baseline, turbines: list, to_xy, tip_m: float, rotor_m: float, overrides: dict | None = None) -> list:
    """The turbines that stand where the baseline rules them out, by their exact distance to each feature:
    [{"turbine", "feature", "category", "m", "distance_m"}]."""
    if not turbines:
        return []
    x, y = to_xy(np.array([t["lat"] for t in turbines], dtype=float), np.array([t["lon"] for t in turbines], dtype=float))
    x, y = np.atleast_1d(x), np.atleast_1d(y)
    out, centre = [], bl.middle(b)
    for it in b.items:
        buf = bl.buffer_of(it, overrides, tip_m, rotor_m)[0]
        if buf <= 0 and not it.nobuild:
            continue
        reach = max(buf, 0.0) if it.kind == "polygon" else max(buf, it.nobuild_m or 5.0)
        pts = np.array([p for r in (it.coords if it.kind == "polygon" else [it.coords]) for p in r], dtype=float)
        px, py = to_xy(pts[:, 0], pts[:, 1])
        near = (x >= px.min() - reach) & (x <= px.max() + reach) & (y >= py.min() - reach) & (y <= py.max() + reach)
        if not near.any():
            continue
        d = point_gaps(it, x[near], y[near], to_xy)
        hit = [(k, m) for k, m in zip(np.flatnonzero(near), d) if m <= reach - 1e-6 or (m == 0 and it.kind == "polygon")]
        where = bl.whereabouts(b, it, centre) if hit else ""
        out += [{"turbine": turbines[k]["id"], "feature": it.id, "name": it.name, "category": it.category, "label": bl.BY_KEY[it.category].label, "where": where, "m": round(float(m)), "distance_m": round(reach)}
                for k, m in hit]
    return sorted(out, key=lambda r: (r["m"] - r["distance_m"], str(r["turbine"])))


def check_edge(b: bl.Baseline, turbines: list, to_xy, rotor_m: float) -> list:
    """The turbines that stand outside the project area, and those inside it whose rotor would reach over its edge:
    [{"turbine", "outside", "m"}], m from that edge. A border between two outlines of the area is no edge."""
    polys = [[np.column_stack(to_xy(*np.array(r, dtype=float).T)) for r in p] for p in b.project_area]
    if not turbines or not polys:
        return []
    x, y = to_xy(np.array([t["lat"] for t in turbines], dtype=float), np.array([t["lon"] for t in turbines], dtype=float))
    x, y = np.atleast_1d(x), np.atleast_1d(y)

    def within(X, Y):
        return np.any([bl._in_poly(np.ravel(X), np.ravel(Y), p) for p in polys], axis=0).reshape(np.shape(X))      # noqa: SLF001
    inside, half, out = within(x, y), rotor_m / 2.0, []
    m = np.min([bl._dist_to_line(x, y, r) for p in polys for r in p], axis=0)                                      # noqa: SLF001
    turn, reach = np.radians(np.arange(0.0, 360.0, 5.0)), np.arange(1, 41)[:, None] / 40.0 * half
    for k, t in enumerate(turbines):
        if not inside[k]:
            out.append({"turbine": t["id"], "outside": True, "m": round(float(m[k]))})
        elif m[k] < half - 0.5:
            over = ~within(x[k] + reach * np.sin(turn), y[k] + reach * np.cos(turn)).all(axis=1)
            if len(polys) == 1 or over.any():
                out.append({"turbine": t["id"], "outside": False, "m": round(float(m[k] if len(polys) == 1 else reach[int(over.argmax()), 0]))})
    return sorted(out, key=lambda r: (not r["outside"], -r["m"] if r["outside"] else r["m"], str(r["turbine"])))


def where_they_stand(on: list, edge: list, stated: list, rotor_m: float) -> list:
    """One line for each turbine that stands where the baseline does not want it, with every reason, for the page and the record:
    [{"turbine", "text", "features"}]. on: check_turbines' rows; edge: check_edge's; stated: check_stated's."""
    rows: dict = {}
    for r in edge:
        if r["outside"]:
            rows.setdefault(r["turbine"], {"text": [], "features": []})["text"].append(f"outside the project area, {_km(r['m'])} from its edge")
    for s in stated:
        for t in s["too_near"]:
            rows.setdefault(t["id"], {"text": [], "features": []})["text"].append(f"{_km(t['m'], s['distance_m'])} from {s['place']} ({_km(s['distance_m'])} is stated)")
    by: dict = {}
    for r in on:
        by.setdefault(r["turbine"], []).append(r)
    for t, its in by.items():
        what = [(f"inside {bl.said(r['name'], r['label'], r['where'])}" if r["m"] == 0 else f"{_km(r['m'], r['distance_m'])} from {bl.said(r['name'], r['label'], r['where'])}")
                + (f" ({_km(r['distance_m'])} is kept)" if r["distance_m"] else "") for r in its[:2]]
        q = rows.setdefault(t, {"text": [], "features": []})
        q["text"].append("; ".join(what) + (f"; and {len(its) - 2} more" if len(its) > 2 else ""))
        q["features"] = [r["feature"] for r in its[:2]]
    for r in edge:
        if not r["outside"]:
            rows.setdefault(r["turbine"], {"text": [], "features": []})["text"].append(f"{_km(r['m'])} from the edge of the project area, inside it: the rotor reaches {_km(rotor_m / 2.0)}")
    return [{"turbine": t, "text": "; ".join(q["text"]), "features": q["features"]} for t, q in rows.items()]


# ---------- what is known ----------

def said_word(said: dict | None) -> dict | None:
    """A person's word on a category, as evidence.with_person takes it; None when nothing was said."""
    return said if said and said.get("state") in ("absent", "present") else None


def evidence_line(b: bl.Baseline, c: bl.Category, said: dict | None = None) -> dict:
    """What is known about one category: one of the five states, with where it is known from."""
    its = [i for i in b.items if i.category == c.key and i.status != "Not found"]
    gone = [i for i in b.items if i.category == c.key and i.status == "Not found"] + [g for g in b.about.get("gone") or [] if g.get("category") == c.key]
    asked = c.key in (b.about.get("asked") or [])
    src = "; ".join(sorted({i.given or i.source or "source not given" for i in its})) if its else (b.about.get("source") or "")
    seen = [i for i in its if i.status in GROUND]
    if c.key in POSSIBLE_HOMES:
        if its:
            item = ev.line(c.label, ev.UNKNOWN, src, "the study area", ev.LOW, f"{len(its):,} building{'s' if len(its) != 1 else ''} on the map. Whether anybody lives in "
                           f"{'them' if len(its) != 1 else 'it'} is not known until somebody has looked.", len(its), c.key)
        else:
            item = ev.mapped(c.label, 0 if asked else None, src, asked, c.key, "the study area")
        return item
    if its:
        if seen:
            note = f"Seen on the ground: {len(seen):,} of {len(its):,}." if len(seen) < len(its) else "Seen on the ground."
            item = ev.line(c.label, ev.PRESENT, src, "the study area", ev.HIGH if len(seen) == len(its) else ev.MODERATE, note, len(its), c.key)
        else:
            item = ev.mapped(c.label, len(its), src, True, c.key, "the study area")
            item["note"] = "In the baseline, and nobody has checked it on the ground."
    elif gone:
        item = ev.line(c.label, ev.CONFLICTING, src, "the study area", ev.LOW, f"The desk study had {len(gone):,}, and the visit did not find "
                       f"{'them' if len(gone) != 1 else 'it'}. Say “confirmed absent” when the whole study area has been looked at.", 0, c.key)
    elif c.key in SURVEY_ONLY:
        item = ev.line(c.label, ev.UNKNOWN, "", "no survey", ev.UNASSESSED, "Birds and bats are unknown until somebody who knows them has looked: a distance by species, from a named expert.",
                       None, c.key)
    elif asked:
        item = ev.mapped(c.label, 0, src, True, c.key, "the study area")
    else:
        item = ev.line(c.label, ev.UNKNOWN, "", "not asked", ev.UNASSESSED, "Nobody has recorded a look for it.", None, c.key)
    word = said_word(said)
    if word and word["state"] == "absent" and c.key in SURVEY_ONLY and not (word.get("by") and word.get("date")):
        return item                                            # an absence of birds and bats rests on a survey: by whom, and when
    return ev.with_person(item, word)


def topic_line(b: bl.Baseline, cats: list, said: dict | None, source: str, key: str) -> dict:
    """The evidence of several categories in one line: the strongest thing known. "Confirmed absent" only when every one of them is."""
    rows = [(c, evidence_line(b, c, (said or {}).get(c.key))) for c in cats]
    def of(state):
        return [(c, r) for c, r in rows if r["state"] == state]
    there, clash, empty, away = of(ev.PRESENT), of(ev.CONFLICTING), of(ev.NONE_MAPPED), of(ev.ABSENT)
    maybe = [(c, r) for c, r in of(ev.UNKNOWN) if r.get("count")]
    def names(some):
        return ", ".join(f"{r['count']:,} {bl.low(c.label)}" if r.get("count") else bl.low(c.label) for c, r in some)
    if there:
        seen = all(r["confidence"] == ev.HIGH for _, r in there)
        note = f"In the baseline: {names(there)}." + ("" if seen else " Not all of it has been checked on the ground.") + (f" Not known: {names(maybe)}." if maybe else "")
        return ev.line(_TOPIC[key], ev.PRESENT, source, "the study area", ev.HIGH if seen else ev.MODERATE, note, sum(r.get("count") or 0 for _, r in there), key)
    if clash:
        return ev.line(_TOPIC[key], ev.CONFLICTING, source, "the study area", ev.LOW, "The desk study and the visit differ: " + names(clash) + ".", None, key)
    if maybe:
        n = sum(r["count"] for _, r in maybe)
        return ev.line(_TOPIC[key], ev.UNKNOWN, source, "the study area", ev.LOW, f"{n:,} building{'s' if n != 1 else ''} on the map. Whether anybody lives there is not known until somebody has looked.", n, key)
    if away and len(away) == len(rows):
        return ev.line(_TOPIC[key], ev.ABSENT, source, "the study area", ev.MODERATE, away[0][1].get("note") or "", 0, key)
    if empty:
        return ev.mapped(_TOPIC[key], 0, source, True, key, "the study area")
    return ev.line(_TOPIC[key], ev.UNKNOWN, source, "not asked", ev.UNASSESSED, "The baseline holds none, and nobody has recorded a look.", None, key)


def distance_basis(row: dict, basis: dict | None) -> dict:
    """Where the distance of a category comes from and what kind of value it is (assumptions.py). row: categories_used's."""
    b = (basis or {}).get(row["key"]) or {}
    if row["from"] == "yours":
        kind = b.get("kind") if b.get("kind") in assume.KINDS else assume.USER
        src = b.get("source") or (f"profile “{b['profile']}”" if b.get("profile") else "set in this project")
    elif row["from"] == "file":
        kind, src = assume.USER, "given for each feature in the baseline"
    elif row["from"] == "mixed":
        kind, src = "mixed", "some features give their own; the others take the program's starting value"
    else:
        kind, src = assume.ENGINEERING, f"the program's starting value: {row['default']}"
    return {"kind": kind, "source": src, "provisional": kind in (assume.ENGINEERING, "mixed")}


# ---------- stated distances ----------

def read_stated(d: dict, b: bl.Baseline | None = None) -> dict:
    """One stated distance, checked: the place, its shape, the distance, who stated it, when and in which document."""
    place = str(d.get("place") or "").strip()[:120]
    fid = str(d.get("feature") or "").strip()
    kind, coords = str(d.get("kind") or "point"), d.get("coords")
    if fid and b is not None:
        its = [i for i in b.items if i.id == fid]
        if not its and not coords:
            raise StudyError(f"The baseline has no feature called {fid}.")
        if its:
            it = its[0]
            kind, coords, place = it.kind, it.coords, (place or it.name or bl.said("", bl.BY_KEY[it.category].label, bl.whereabouts(b, it)))[:120]
    if not coords and d.get("lat") not in (None, "") and d.get("lon") not in (None, ""):
        try:
            coords = [(float(d["lat"]), float(d["lon"]))]
        except (TypeError, ValueError):
            raise StudyError("The place of a stated distance needs a latitude and a longitude.") from None
    if not coords:
        raise StudyError("A stated distance belongs to one place: choose a feature of the baseline, or give a point.")
    if kind not in ("point", "line", "polygon"):
        raise StudyError(f"Unknown shape {kind!r}.")
    try:
        if kind == "polygon":
            coords = [[(float(p[0]), float(p[1])) for p in r] for r in coords]
            flat = [p for r in coords for p in r]
        else:
            coords = [(float(p[0]), float(p[1])) for p in coords]
            flat = coords
        if not flat or any(not (-90 <= p[0] <= 90 and -180 <= p[1] <= 180) for p in flat):
            raise ValueError
    except (TypeError, ValueError, IndexError):
        raise StudyError("The place of a stated distance needs a latitude and a longitude.") from None
    if not place:
        raise StudyError("Name the place the distance was stated for.")
    try:
        m = float(str(d.get("distance_m")).replace(",", "").replace(" ", ""))
        if not 1.0 <= m <= 50000.0:
            raise ValueError
    except (TypeError, ValueError):
        raise StudyError("The distance stated is a number of metres from 1 to 50,000.") from None
    who, role = str(d.get("who") or "").strip()[:120], str(d.get("role") or "authority")
    if role not in ROLES:
        raise StudyError(f"A distance is stated by {', '.join(ROLES.values())}.")
    if not who and role != "developer":
        raise StudyError("Say who stated the distance: the authority, the expert or the neighbour.")
    day = bl._date(d.get("date"))                              # noqa: SLF001
    if d.get("date") and not day:
        raise StudyError("The date is written as 2026-12-24.")
    return {"id": str(d.get("id") or ""), "place": place, "feature": fid, "kind": kind, "coords": coords, "distance_m": m, "who": who, "role": role, "date": day,
            "document": str(d.get("document") or "").strip()[:200], "species": str(d.get("species") or "").strip()[:80]}


def stated_now(stated: list, b: bl.Baseline | None) -> list:
    """The stated distances with the outline their feature has in the baseline as it stands. One whose feature is no longer there,
    or has moved by more than a kilometre, keeps the place it was stated for."""
    if b is None:
        return [dict(s) for s in stated or []]
    by_id: dict = {}
    for i in b.items:
        by_id.setdefault(i.id, i)
    out = []
    for s in stated or []:
        s, it = dict(s), by_id.get(s.get("feature") or "")
        if it is not None:
            a, c = (np.array(k, dtype=float).mean(axis=0) for k in ([p for r in (it.coords if it.kind == "polygon" else [it.coords]) for p in r],
                                                                    [p for r in (s["coords"] if s["kind"] == "polygon" else [s["coords"]]) for p in r]))
            (ax, ay), (cx, cy) = b.xy(*a), b.xy(*c)
            if math.hypot(float(ax - cx), float(ay - cy)) <= 1000.0:
                s["kind"], s["coords"] = it.kind, it.coords
        out.append(s)
    return out


# ---------- the whole of it ----------

def age_years(day: str, today: _dt.date) -> float | None:
    """How old a date is, counted from the end of the time it names (a year alone: its last day)."""
    m = re.match(r"^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?$", day or "")
    if not m:
        return None
    y, mo, d = int(m.group(1)), int(m.group(2) or 12), int(m.group(3) or 28)
    return (today - _dt.date(y, mo, min(d, 28) if not m.group(3) else d)).days / 365.25


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n:,} {one if n == 1 else many or one + 's'}"


def _names(rows: list, most: int = 4) -> str:
    return ", ".join(rows[:most]) + (f" and {len(rows) - most} more" if len(rows) > most else "")


def _told(rows: list, most: int = 4) -> str:
    """Features by what they are and where: rows with "name", "label" and "where"."""
    return "; ".join(bl.said(r["name"], r["label"], r["where"]) for r in rows[:most]) + (f"; and {len(rows) - most} more" if len(rows) > most else "")


def _km(m: float, beside: float | None = None) -> str:
    """A distance in words; in metres where its kilometres would read the same as those of the distance it is set beside."""
    if m >= 1000 and (beside is None or m == beside or f"{m / 1000:.1f}" != f"{beside / 1000:.1f}"):
        return f"{m / 1000:.1f} km"
    return f"{m:,.0f} m"


def assess(b: bl.Baseline, tip_m: float = 200.0, rotor_m: float = 160.0, overrides: dict | None = None, basis: dict | None = None, stated: list | None = None,
           said: dict | None = None, asked: dict | None = None, areas: dict | None = None, layouts: list | None = None, origin: tuple | None = None, res: float | None = None,
           other_counts: list | None = None, today: _dt.date | None = None) -> tuple:
    """(the assessment as figures and words, the Land it was counted on).

    said: {category: {"state": "absent" or "present", "by", "date", "note"}}; asked: {category: {"state", "who", "note"}};
    areas: {id of an outline of the project area: {"tenure", "agree", "asked"}}: what was entered in the program, which comes before
    what the file says. layouts: [{"name", "turbines": [{"id", "lat", "lon"}], "now": bool}]: the present layout first.
    other_counts: [{"what", "n"}] of buildings in the study area by another source."""
    today = today or _dt.date.today()
    said, asked, areas = said or {}, asked or {}, areas or {}
    stated = stated_now(stated or [], b)
    grid = study_grid(b, *(origin or (None, None)), res=res)
    L = land(b, grid, tip_m, rotor_m, overrides, stated)
    left, area = L.km2(L.left), L.km2(L.inside)
    nm = b.name or bl.parse_name(b.path.name) or {}
    out = {"file": b.path.name, "name": nm, "notice": NOTICE, "cell_m": grid.res, "tip_m": round(float(tip_m), 1), "rotor_m": round(float(rotor_m), 1),
           "area_km2": round(area, 4), "no_build_km2": round(L.km2(L.no_build & L.inside), 4), "no_turbine_km2": round(L.km2(L.no_turbine & L.inside), 4),
           "edge_km2": round(L.km2(L.edge), 4), "edge_alone_km2": round(L.km2(L.edge & ~L.no_turbine), 4), "left_km2": round(left, 4),
           "left_pct": round(100.0 * left / area, 2) if area else None}
    # the categories that are there
    used = {r["key"]: r for r in bl.categories_used(b, overrides, tip_m, rotor_m)}
    rows, empty = [], []
    for c in bl.CATEGORIES:
        if c.key in ("other", "own_zone") and c.key not in used:
            continue
        line = evidence_line(b, c, said.get(c.key))
        state = {"state": line["state"], "confidence": line["confidence"], "note": line["note"], "from": line["source"]}
        if c.key not in used:
            empty.append({"key": c.key, "label": c.label, "group": c.group, **state})
            continue
        u = used[c.key]
        m = L.cats.get(c.key)
        a = asked.get(c.key) or {}
        its = [i for i in b.items if i.category == c.key]
        words = [i.asked for i in its if i.asked]
        word = a.get("state") or (words[0] if words and len(set(words)) == 1 and len(words) == len(its) else "asked" if words and any(w != "not asked" for w in words) else "not asked")
        rows.append({"key": c.key, "label": c.label, "group": c.group, "n": u["n"], "receptors": u["receptors"], "nobuild": u["nobuild"], **state,
                     "distances_m": u["buffers_m"], "distance_from": u["from"], "yours": u["yours"], "default": u["default"], "default_m": u["default_m"], **{
                         f"distance_{k}": v for k, v in distance_basis(u, basis).items()},
                     "takes_km2": round(L.km2(m & L.inside), 4) if m is not None else 0.0, "alone_km2": round(L.km2(L.freed_by(c.key)), 4),
                     "asked": word, "asked_who": a.get("who") or next((i.agree for i in its if i.agree), ""), "ask": WHO.get(c.key, ""), "asked_note": a.get("note") or ""})
    out["categories"], out["empty"] = rows, empty
    # the stated distances, against every layout
    layouts = layouts or []
    checks = [{"layout": x["name"], "now": bool(x.get("now")), "turbines": len(x["turbines"]), "rows": check_stated(stated, x["turbines"], grid.to_xy)} for x in layouts if x.get("turbines")]
    out["stated"] = [{**{k: v for k, v in s.items() if k != "coords"}, "role_text": ROLES[s["role"]], "takes_km2": round(L.km2(L.stated[s["id"]] & L.inside), 4),
                      "alone_km2": round(L.km2(L.freed_by_stated(s["id"])), 4),
                      "layouts": [{"layout": k["layout"], "now": k["now"], **next(r for r in k["rows"] if r["id"] == s["id"])} for k in checks]} for s in stated]
    # what costs the most, by category and by feature
    ranked = sorted((r for r in rows if r["alone_km2"] > 0), key=lambda r: (-r["alone_km2"], -r["takes_km2"], r["label"]))
    out["costs_most"] = {k: ranked[0][k] for k in ("key", "label", "takes_km2", "alone_km2")} if ranked else None
    solo = L.last[(L.n_items == 1) & L.inside & ~L.edge & (L.n_stated == 0)]
    counts = np.bincount(solo, minlength=len(b.items)) if len(solo) else np.zeros(len(b.items), int)
    top = [k for k in np.argsort(-counts, kind="stable")[:10] if counts[k] > 0]
    centre = bl.middle(b)
    out["features_alone"] = [{"id": b.items[k].id, "name": b.items[k].name, "category": b.items[k].category, "label": bl.BY_KEY[b.items[k].category].label, "where": bl.whereabouts(b, b.items[k], centre),
                              "distance_m": round(bl.buffer_of(b.items[k], overrides, tip_m, rotor_m)[0], 1), "alone_km2": round(float(counts[k]) * L.cell_km2, 4)} for k in top]
    out["receptors"] = receptors(b)
    out["replaced"] = bl.replaced(b, overrides)
    out["beyond"] = beyond_study(b, overrides, tip_m, rotor_m)
    out["areas"] = area_rows(b, areas)
    out["dates"] = ages(b, today)
    out["counts_differ"], out["by_source"] = _counts(out["receptors"], other_counts or []), _by_source(b)
    now = next((x for x in layouts if x.get("now") and x.get("turbines")), None)
    out["layout_turbines"] = len(now["turbines"]) if now else 0
    out["turbines_out"] = check_turbines(b, now["turbines"], grid.to_xy, tip_m, rotor_m, overrides) if now else []
    out["turbines_edge"] = check_edge(b, now["turbines"], grid.to_xy, rotor_m) if now else []
    out["turbines_stand"] = where_they_stand(out["turbines_out"], out["turbines_edge"], next((k["rows"] for k in checks if k["now"]), []), rotor_m)
    out["stage"] = "field" if nm.get("n") == 2 or any(i.status in GROUND for i in b.items) else "desk"
    out["about"], out["joined"] = {k: v for k, v in b.about.items() if k != "gone"}, joined_text(_joined_now(b))
    out["gone"] = list(b.about.get("gone") or [])
    out["not_found"] = [{"id": i.id, "name": i.name, "label": bl.BY_KEY[i.category].label, "where": bl.whereabouts(b, i, centre)} for i in b.items if i.status == "Not found"]
    out["findings"], out["open"] = findings(b, out), open_points(b, out)
    return out, L


def receptors(b: bl.Baseline) -> dict:
    """The receptors handed to the noise and shadow flicker screening, one a home: how many somebody has said to be homes, and how
    many are only on a map (buildings of unknown use, and villages of which open data show no more than the name or the outline)."""
    from .desk_baseline import INVENTED, OSM_NAME  # noqa: PLC0415
    groups = bl.receptor_groups(b) if b.items else []
    seen = {i.id for i in b.items if i.status in GROUND}
    by: dict = {}
    homes = possible = 0
    for g in groups:
        by[g["category"]] = by.get(g["category"], 0) + 1
        if g["category"] in POSSIBLE_HOMES or (g["category"] == "settlement" and g.get("given") in (OSM_NAME, INVENTED) and g["id"] not in seen):
            possible += 1
        elif g["category"] in ("house", "settlement"):
            homes += 1
    return {"n": len(groups), "homes": homes, "possible_homes": possible, "others": len(groups) - homes - possible,
            "by_category": [{"key": k, "label": bl.BY_KEY[k].label, "n": n} for k, n in sorted(by.items(), key=lambda q: -q[1])]}


def beyond_study(b: bl.Baseline, overrides: dict | None, tip_m: float, rotor_m: float) -> list:
    """The features wholly outside the study area whose own distance still reaches the project area: kept, and named."""
    from .desk_baseline import areas_xy, gap_m  # noqa: PLC0415
    out, polys = [], None
    for it in b.items:
        pts = np.array([p for r in (it.coords if it.kind == "polygon" else [it.coords]) for p in r], dtype=float)
        if b.in_study_area(pts[:, 0], pts[:, 1]).any():
            continue
        if polys is None:
            polys = areas_xy(b.project_area, b.xy)
        gap, reach = gap_m(it, polys, b.xy), bl.buffer_of(it, overrides, tip_m, rotor_m)[0]
        if gap < reach:
            out.append({"id": it.id, "name": it.name, "category": it.category, "label": bl.BY_KEY[it.category].label, "km": round(gap / 1000.0, 2), "distance_m": reach})
    return out


def area_rows(b: bl.Baseline, areas: dict) -> list:
    """Each outline of the project area: its size, whose land it is and who must agree. What nobody has said is "not known"."""
    out = []
    given = b.areas if len(b.areas) == len(b.project_area) else [{} for _ in b.project_area]
    for k, (p, r) in enumerate(zip(b.project_area, given), 1):
        aid = r.get("id") or f"PA{k}"
        mine = areas.get(aid) or {}
        tenure = mine.get("tenure") if mine.get("tenure") is not None else r.get("tenure") or ""
        name = r.get("name") or ("" if re.fullmatch(r"[A-Za-z]{0,4}[-_ ]?\d+", aid) else aid)              # a boundary file's own name stands as the ID
        out.append({"id": aid, "name": name, "called": name or ("The whole project area" if len(given) == 1 else f"Outline {k} of {len(given)}"),
                    "km2": round(bl.outline_km2(b, p), 4), "tenure": tenure, "tenure_text": tenure or "not known",
                    "agree": mine.get("agree") if mine.get("agree") is not None else r.get("agree") or "", "asked": mine.get("asked") or r.get("asked") or "not asked", "notes": r.get("notes") or ""})
    return out


def ages(b: bl.Baseline, today: _dt.date) -> dict:
    """How old the sources are: every feature carries the date of the picture, survey or edit it was drawn from."""
    old, none, days = [], 0, []
    homes_old = homes = 0
    for i in b.items:
        a = age_years(i.date, today)
        home = i.category in ("house", "settlement", *POSSIBLE_HOMES)
        homes += home
        if a is None:
            none += 1
            continue
        days.append(i.date)
        if a > OLD_YEARS and i.status not in GROUND:
            old.append(i)
            homes_old += home
    return {"dated": len(days), "undated": none, "oldest": min(days) if days else "", "newest": max(days) if days else "", "old": len(old), "homes": homes, "homes_old": homes_old,
            "years": OLD_YEARS}


def _counts(rec: dict, others: list) -> list:
    """Where another source counts the buildings of the study area differently by more than a tenth (and by more than three)."""
    n = rec["homes"] + rec["possible_homes"] + rec["others"]
    return [{**o, "n": int(o["n"]), "here": n} for o in others if abs(int(o["n"]) - n) > max(3, 0.1 * max(int(o["n"]), n))]


def _by_source(b: bl.Baseline) -> dict | None:
    """Where the open map that was asked holds far fewer buildings than the pictures from above do: {"map", "machine"}. The baseline
    counts both."""
    from .desk_baseline import MS_NAME, OSM_NAME  # noqa: PLC0415
    if not (b.about or {}).get("asked_at"):
        return None
    built = [i.given for i in b.items if i.category in ("building_unknown", "house", "building", "workplace", "farm_structure", "ruin")]
    n, m = built.count(OSM_NAME), built.count(MS_NAME)
    return {"map": n, "machine": m} if m > max(3, 0.1 * (n + m)) else None


def _joined_now(b: bl.Baseline) -> dict:
    """How many features of the baseline came from the project's own files."""
    from .desk_baseline import MS_NAME, OSM_NAME, OWN_NAME, ZONES_NAME  # noqa: PLC0415
    if "joined" not in (b.about or {}):
        return {}
    given = [i.given for i in b.items]
    return {"yours": given.count(OWN_NAME), "zones": given.count(ZONES_NAME), "microsoft": given.count(MS_NAME),
            "osm": sum(1 for i in b.items if i.given == OSM_NAME and (not b.about.get("asked_at") or "when the buildings were fetched" in i.notes))}


def joined_text(n: dict) -> str:
    """What joined the baseline from the project's own files, in words."""
    parts = [f"{_plural(n['yours'], 'home')} of your own file" if n.get("yours") else "", f"{_plural(n['zones'], 'zone or line', 'zones and lines')} of your own file" if n.get("zones") else "",
             f"{_plural(n['microsoft'], 'building')} from Microsoft's footprints" if n.get("microsoft") else "",
             f"{_plural(n['osm'], 'building')} from OpenStreetMap" if n.get("osm") else ""]
    parts = [p for p in parts if p]
    return ", ".join(parts[:-1]) + (" and " if len(parts) > 1 else "") + parts[-1] if parts else ""


def findings(b: bl.Baseline, a: dict) -> list:
    """What the reader has to see first, the most serious at the top. level: "act" (a promise or a rule is not kept), "look" (a
    figure may mislead), "know" (what the record rests on), "fine" (looked at, and nothing is wrong)."""
    out = []
    for s in a["stated"]:                               # the present layout first, then every scenario that does not keep it, in one sentence
        bad = [x for x in s["layouts"] if x["kept"] is False]
        now, rest = next((x for x in bad if x["now"]), None), [x for x in bad if not x["now"]]
        if not bad:
            continue
        text = not_kept_text(s, now or rest[0], "the present layout" if now else f"the scenario “{rest[0]['layout']}”")
        more = rest if now else rest[1:]
        if more:
            text += " Not kept either in: " + "; ".join(f"“{x['layout']}” ({_names([str(t['id']) for t in x['too_near']], 8)})" for x in more) + "."
        out.append({"level": "act", "key": f"stated:{s['id']}", "now": bool(now), "text": text})
    out.sort(key=lambda f: not f["now"])
    away, over = [r for r in a["turbines_edge"] if r["outside"]], [r for r in a["turbines_edge"] if not r["outside"]]
    if away:
        out.append({"level": "act", "key": "turbines_outside", "text": f"{_plural(len(away), 'turbine')} of the present layout stand{'s' if len(away) == 1 else ''} outside the project area: "
                    f"{_names([str(r['turbine']) + ', ' + _km(r['m']) + ' from its edge' if len(away) == 1 else str(r['turbine']) + ' (' + _km(r['m']) + ')' for r in away], 12)}. "
                    "Place the turbines again, or draw the project area as it is."})
    if a["turbines_out"]:
        ids = list(dict.fromkeys(str(r["turbine"]) for r in a["turbines_out"]))
        first = a["turbines_out"][0]
        what = bl.said(first["name"], first["label"], first["where"])
        out.append({"level": "act", "key": "turbines_out", "text": f"{_plural(len(ids), 'turbine')} of the present layout stand{'s' if len(ids) == 1 else ''} in the no-turbine area: {_names(ids, 12)}. "
                    + (f"The worst: {first['turbine']}, " if len(ids) > 1 else f"{first['turbine']} is ") + (f"inside {what}" if first["m"] == 0 else f"{_km(first['m'], first['distance_m'])} from {what}")
                    + (f"; {_km(first['distance_m'])} is kept. " if first["distance_m"] else ". ") + "Place the turbines again, or look at the distance."})
    if over:
        out.append({"level": "look", "key": "turbines_edge", "text": f"The rotor{'s' if len(over) > 1 else ''} of {_plural(len(over), 'turbine')} of the present layout would reach over the edge of the project area: "
                    f"{_names([str(r['turbine']) + ' (' + _km(r['m']) + ' from it)' for r in over], 12)}. Half the rotor, {_km(a['rotor_m'] / 2.0)}, is kept inside."})
    if a["replaced"]:
        out.append({"level": "look", "key": "replaced", "text": bl.replaced_text(a["replaced"])})
    if a["counts_differ"]:
        c = a["counts_differ"][0]
        out.append({"level": "look", "key": "counts", "text": f"Two sources differ in their count of buildings: {c['here']:,} here, {c['n']:,} in {c['what']}. Find out which is right before relying on either.{c.get('then') or ''}"})
    elif a["by_source"]:
        c = a["by_source"]
        out.append({"level": "look", "key": "counts", "text": f"Two sources differ in their count of buildings: OpenStreetMap holds {c['map']:,} here, and a machine found {c['machine']:,} more in pictures from above "
                    "(Microsoft's footprints, from the buildings this project had fetched). All of them are counted here. Find out which is right before relying on either."})
    if a["not_found"]:
        out.append({"level": "look", "key": "not_found", "text": f"{_plural(len(a['not_found']), 'feature')} marked as not found still take{'s' if len(a['not_found']) == 1 else ''} land here: "
                    f"{_told(a['not_found'])}. Take {'it' if len(a['not_found']) == 1 else 'them'} out in the next revision."})
    if a["beyond"]:
        out.append({"level": "know", "key": "beyond", "text": "Beyond the study area, and kept because the distance still reaches the project area: "
                    + "; ".join(f"{r['name'] or r['label']} at {r['km']:g} km, {_km(r['distance_m'])} kept" for r in a["beyond"][:5]) + (f"; and {len(a['beyond']) - 5} more" if len(a["beyond"]) > 5 else "") + "."})
    if a["layout_turbines"] and not a["turbines_stand"]:
        n = a["layout_turbines"]
        out.append({"level": "fine", "key": "turbines_fine", "text": f"{'The one turbine' if n == 1 else f'All {n:,} turbines'} of the present layout stand{'s' if n == 1 else ''} inside the project area and outside the no-turbine area."})
    return out


def open_points(b: bl.Baseline, a: dict) -> list:
    """What nobody has settled yet, in words, for the page and the record. Nothing here is a task list: each line says what is not known."""
    have = {r["key"]: r for r in a["categories"]}
    out = []

    def add(key: str, text: str) -> None:
        out.append({"key": key, "text": text})
    rec = a["receptors"]
    if rec["possible_homes"]:
        n = rec["possible_homes"]
        add("homes", f"{_plural(n, 'building or settlement', 'buildings and settlements')} known only from a map: whether anybody lives in {'it' if n == 1 else 'them'} is not known. Until somebody has looked, {'it is' if n == 1 else 'they are'} kept as far away as "
            "homes and screened as possible homes.")
    d = a["dates"]
    if d["homes_old"]:
        add("dates", f"{d['homes_old']:,} of {_plural(d['homes'], 'home and building', 'homes and buildings')} were drawn from a source more than {d['years']} years old (the oldest is of {d['oldest'][:4]}). Homes come and go: "
            "look at recent imagery, or at the site.")
    if d["undated"]:
        add("undated", f"{_plural(d['undated'], 'feature')} {'does' if d['undated'] == 1 else 'do'} not say how old {'its' if d['undated'] == 1 else 'their'} source is.")
    if "tower" in have:
        add("tower", f"{_plural(have['tower']['n'], 'tower')}: ask the operator about the radio links to other towers. A turbine must stay out of the line between two of them, and that line is on no map here.")
    air = have.get("airfield")
    if air:
        add("airfield", "Airfields: ask the civil aviation authority. The surfaces it keeps clear can reach 15 km and more, far past the distance kept here.")
    far = (b.about or {}).get("airfields_that_do_not_reach") or []
    if far:
        add("airfield_far", "Airfields that do not reach the site by the distance kept here, and that the civil aviation authority still has to be asked about: "
            + "; ".join(f"{r['name'] or 'an airfield without a name on the map'}, {r['km']:g} km away" for r in far[:5]) + (f"; and {len(far) - 5} more" if len(far) > 5 else "") + ".")
    if "protected_area" in have and "outer_zone" not in have:
        add("outer_zone", "Protected areas: ask their authority for the outer zones (a buffer zone, a protection zone, a wildlife corridor). They are taken as outlines from the authority and never worked out from the core.")
    if (b.about or {}).get("round_asked") is False:
        add("round", "Whether the whole site lies inside a protected or a military area could not be asked: ask again, or look at an official map.")
    nests = [i for i in b.items if i.category == "biodiversity"]
    expert = {s["feature"] for s in a["stated"] if s["role"] == "expert"}
    bare = [i for i in nests if i.id not in expert and i.buffer_file is None]
    if bare:
        add("species", "Nests, roosts and colonies without a distance of their own: "
            f"{_told([{'name': i.name, 'label': bl.BY_KEY[i.category].label, 'where': bl.whereabouts(b, i)} for i in bare])}. The distance goes by species and comes from a named expert.")
    elif not nests and next((e for e in a["empty"] if e["key"] == "biodiversity"), {}).get("state") == ev.UNKNOWN:
        add("species", "Birds and bats are unknown: nobody has surveyed the site. That is not the same as none.")
    unknown = [r for r in a["areas"] if not r["tenure"]]
    if unknown:
        size = a["area_km2"] if len(unknown) == len(a["areas"]) else sum(r["km2"] for r in unknown)          # all of it: the size of the project area, as everywhere
        which = "" if len(a["areas"]) == 1 and not unknown[0]["name"] else f" for {_names([r['called'] for r in unknown])}"
        add("tenure", f"Whose land it is, is not known{which} ({bl.km2_text(size)} km²): private, customary, state or trust, or protected. Who must agree depends on it.")
    quiet = [r for r in a["categories"] if r["asked"] == "not asked" and r["ask"]]
    if quiet:
        add("asked", "Nobody has been asked yet about: " + "; ".join(f"{bl.low(r['label'])} ({r['ask']})" for r in quiet[:8]) + (f"; and {len(quiet) - 8} more" if len(quiet) > 8 else "") + ".")
    none = [bl.low(r["label"]) for r in a["empty"] if r["state"] == ev.NONE_MAPPED]
    if none:
        add("none_mapped", f"None mapped, which is not the same as none there: {'; '.join(none)}.")
    unk = [bl.low(r["label"]) for r in a["empty"] if r["state"] == ev.UNKNOWN and r["key"] not in SURVEY_ONLY]
    if unk:
        add("unknown", f"Unknown, because nobody has looked: {'; '.join(unk)}.")
    return out


# ---------- desk against field ----------

def visit_effect(b1: bl.Baseline, b2: bl.Baseline, tip_m: float, rotor_m: float, overrides: dict | None = None, stated: list | None = None, origin: tuple | None = None) -> dict:
    """The land left before and after a visit, counted as the assessment counts it (every distance, every stated distance, the edge),
    and what each feature that was added, changed or taken out gives or takes of it on its own."""
    from ..toolbox.baseline_compare import what_changed  # noqa: PLC0415
    both, centre = bl.Baseline(path=b2.path, project_area=[*b1.project_area, *b2.project_area], origin=b2.origin), bl.middle(b2)
    grid = study_grid(both, *(origin or b2.origin))
    held = stated_now(stated or [], b2)
    L1, L2 = land(b1, grid, tip_m, rotor_m, overrides, held), land(b2, grid, tip_m, rotor_m, overrides, held)
    k1, k2 = ({i.id: k for k, i in enumerate(b.items) if i.id} for b in (b1, b2))
    rows = []
    for fid in sorted(set(k1) | set(k2)):
        a, b = (b1.items[k1[fid]] if fid in k1 else None), (b2.items[k2[fid]] if fid in k2 else None)
        if a is not None and b is not None:
            what = what_changed(a, b, tip_m, rotor_m, overrides)
            if not what:
                continue
        else:
            what = ["new"] if a is None else ["gone"]
        was, now = (L1.km2(L1.freed_by_item(k1[fid])) if a is not None else 0.0), (L2.km2(L2.freed_by_item(k2[fid])) if b is not None else 0.0)
        it = b or a
        rows.append({"id": fid, "name": it.name, "category": it.category, "label": bl.BY_KEY[it.category].label, "where": bl.whereabouts(b2, it, centre), "change": "; ".join(what),
                     "land_effect_km2": round(was - now, 4)})
    rows.sort(key=lambda r: (r["land_effect_km2"], r["id"]))
    left1, left2 = L1.km2(L1.left), L2.km2(L2.left)
    return {"left_desk_km2": round(left1, 4), "left_field_km2": round(left2, 4), "change_km2": round(left2 - left1, 4), "rows": rows}


# ---------- one constraint out ----------

def outlines(mask: np.ndarray, grid: Grid, most: int = 400) -> list:
    """Cells as areas for a map: polygons of rings of (lat, lon), the largest first."""
    import contourpy  # noqa: PLC0415
    if not mask.any():
        return []
    pad = np.pad(mask.astype(float), 1)
    x = np.r_[grid.x[0] - grid.res, grid.x, grid.x[-1] + grid.res]
    y = np.r_[grid.y[0] - grid.res, grid.y, grid.y[-1] + grid.res]
    polys, codes = contourpy.contour_generator(x, y, pad, fill_type=contourpy.FillType.OuterCode).filled(0.5, 2.0)
    out = []
    for pts, cd in zip(polys, codes):
        starts = [*np.nonzero(cd == 1)[0], len(pts)]
        rings = []
        for s, e in zip(starts[:-1], starts[1:]):
            lat, lon = grid.to_latlon(pts[s:e, 0], pts[s:e, 1])
            rings.append([(round(float(p), 7), round(float(q), 7)) for p, q in zip(lat, lon)])
        out.append((abs(bl.gis._signed_area(pts[:starts[1]])), rings))      # noqa: SLF001
    return [r for _, r in sorted(out, key=lambda q: -q[0])[:most]]


def take_out(a: dict, L: Land, b: bl.Baseline, key: str, density_mw_km2: float | None = None, shape: bool = False) -> dict:
    """What comes free when one constraint is taken out: a category ("river"), one feature ("feature:R12") or a stated distance
    ("stated:S1"). In land; the capacity that would fit by the rule of thumb of the site check, said to be one."""
    kind, _, name = key.partition(":")
    if kind == "feature" and name:
        ks = [k for k, i in enumerate(b.items) if i.id == name]
        if not ks:
            raise StudyError(f"The baseline has no feature called {name}.")
        m = np.zeros(L.grid.shape, bool)
        for k in ks:
            m |= L.freed_by_item(k)
        it = b.items[ks[0]]
        what, where = bl.BY_KEY[it.category].label, bl.whereabouts(b, it)
        label = f"{what}: {it.name}" if it.name else f"{what}, {where}" if where else what
    elif kind == "stated" and name:
        s = next((s for s in a["stated"] if s["id"] == name), None)
        if s is None:
            raise StudyError("There is no such stated distance.")
        m, label = L.freed_by_stated(name), f"The stated distance from {s['place']}"
    elif key in bl.BY_KEY:
        if key not in L.cats:
            raise StudyError(f"The baseline holds no {bl.low(bl.BY_KEY[key].label)} that takes land.")
        m, label = L.freed_by(key), bl.BY_KEY[key].label
    else:
        raise StudyError(f"Unknown constraint {key!r}.")
    km2 = L.km2(m)
    out = {"key": key, "label": label, "freed_km2": round(km2, 4), "left_km2": a["left_km2"], "left_without_km2": round(a["left_km2"] + km2, 4)}
    if density_mw_km2:
        out["freed_mw"], out["density_mw_km2"] = round(km2 * density_mw_km2, 1), density_mw_km2
    if shape:
        out["shape"] = outlines(m, L.grid)
    return out


# ---------- places that look at the site ----------

def looked_at(b: bl.Baseline, terrain_grid: Grid, turbines: list, hub_m: float, rotor_m: float) -> list:
    """For each lodge, viewpoint and heritage site: how many turbines can be seen from it over the bare ground, and how far the
    nearest one in view stands (environment.visibility)."""
    from . import visibility  # noqa: PLC0415
    pts, centre = [], bl.middle(b)
    for it in b.items:
        if it.category not in LOOKING or it.status == "Not found":
            continue
        flat = [p for r in (it.coords if it.kind == "polygon" else [it.coords]) for p in r]
        lat, lon = float(np.mean([p[0] for p in flat])), float(np.mean([p[1] for p in flat]))
        x, y = (float(v) for v in terrain_grid.to_xy(lat, lon))
        pts.append({"name": it.name, "id": it.id, "category": it.category, "where": bl.whereabouts(b, it, centre), "lat": lat, "lon": lon, "x": x, "y": y, "inside": bool(terrain_grid.inside(x, y))})
    if not pts or not turbines:
        return [{"id": p["id"], "name": p["name"], "label": bl.BY_KEY[p["category"]].label, "where": p["where"], "seen": None, "of": len(turbines), "nearest_km": None, "why": "no layout yet"} for p in pts]
    T = []
    for t in turbines:
        x, y = (float(v) for v in terrain_grid.to_xy(t["lat"], t["lon"]))
        T.append({"id": t["id"], "x": x, "y": y, "hub_m": float(hub_m), "rotor_m": float(rotor_m)})
    out = []
    on_map = [p for p in pts if p["inside"]]
    seen = {p["id"]: r for p, r in zip(on_map, visibility.from_points(terrain_grid, on_map, T))} if on_map else {}
    for p in pts:
        d = [math.hypot(t["x"] - p["x"], t["y"] - p["y"]) for t in T]
        row = {"id": p["id"], "name": p["name"], "label": bl.BY_KEY[p["category"]].label, "where": p["where"], "of": len(T), "nearest_km": round(min(d) / 1000.0, 2), "seen": None, "why": "beyond the terrain of this project"}
        r = seen.get(p["id"])
        if r is not None:
            row.update(seen=int(r["tips"]), nearest_seen_km=None if r["nearest_m"] is None else round(r["nearest_m"] / 1000.0, 2), why="")
        out.append(row)
    return out
