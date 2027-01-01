"""The ground under each turbine of a layout, in six states. One record, for every page, tool and report.

    signed            the agreement for the parcel is signed
    in negotiation    talks go on
    unknown           nobody has recorded where the agreement stands, or the project holds no parcels
    refused           the owner has refused
    restricted        turbines are kept away from this ground: by the restrictions register, a distance of the site baseline, a closed zone or the
                      distance to a home
    needs a check     the records leave it open: two owners claim the ground, no parcel holds it, it lies outside the project area, an agreement
                      has ended or is disputed, the file uses words that the program does not know, or a place is on hold until somebody has looked

A turbine stands in one state, so the six add up to the layout. Where more than one holds, the first of restricted, refused, needs a check,
unknown, in negotiation and signed counts, and the turbine's row still names its parcel and the agreement. What counts is the ground under the
tower: whose land the blades reach over is a question for the tool Land parcels and owners.

The record is worked out by the parcels, the register, the zones and the homes as they stand now, for the layout of the project and for every
kept one alike. It is never stored: a parcel that is signed today counts as signed under every layout from then on.

[COMPLIANCE] The parcels, agreements and restrictions are the developer's own record. This is no title search and no legal advice.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import land, standing

STATES = (land.SIGNED, land.TALKS, land.UNKNOWN, land.REFUSED, land.RESTRICTED, land.CHECK)
WORST = (land.RESTRICTED, land.REFUSED, land.CHECK, land.UNKNOWN, land.TALKS, land.SIGNED)          # the first that holds is the one that counts
NAMES = {s: s[0].upper() + s[1:] for s in STATES}
ON = {land.SIGNED: "on signed land", land.TALKS: "on land in negotiation", land.UNKNOWN: "on land with no agreement on record", land.REFUSED: "on refused land",
      land.RESTRICTED: "on restricted ground", land.CHECK: "on ground that needs a check"}
OWN = "It is your own record of the agreements and restrictions, and no title search."
RECORD = "The agreements and restrictions are the developer's own record. This is not a title search."          # for a paper that others read
TOWER = "What counts is the ground under the tower. “Land parcels and owners” says where the blades reach over a neighbour's land."
WITHHELD = "a restricted area, reason withheld"
NO_PARCELS = "No land parcels have been given, so nobody can say where the agreements stand."


def _km(m: float, beside: float | None = None) -> str:
    from .environment.baseline_study import _km as km  # noqa: PLC0415
    return km(m, beside)


class Ground:
    """What a project knows of whose ground it is, and of the ground that is closed to turbines, as it stands now."""

    def __init__(self, project, parcels: list | None = None, source: str = ""):
        from . import baselines, confidential  # noqa: PLC0415
        from .environment import baseline as bl  # noqa: PLC0415
        from .environment import restrictions as restr  # noqa: PLC0415
        self.p, self.lost = project, ""
        if parcels is None:
            parcels, one = land.held(project)
            source, self.lost = (one["name"], one["lost"]) if one else ("", "")
        self.parcels, self.source = parcels, source
        self.b, L = project.baseline(), project.s["layout"]
        book = project.restrictions(self.b)
        self.f_ways, self.r_ways = confidential.ways(project, self.b, book)
        self.book, self.held = book, [r for r in book if restr.kept_by_layout(r)]
        self.over, self.foundation = project.distances(), project.foundation_m()
        flat = baselines._flat(project, self.b)                                        # noqa: SLF001
        terrain = baselines._terrain(project) if any(not restr.is_plain(r) for r in self.held) else None      # noqa: SLF001  (only a height needs it)
        self.grid, self.to_xy = terrain, terrain.to_xy if terrain is not None else flat
        self.land = land.Land(parcels, self.to_xy) if parcels else None
        rules = L.get("rules") or {}
        self.zones: list = []
        self.area = self.b
        if self.b is None:                                                             # a project without a baseline keeps its zones and its boundary in files
            for f in project.features("exclusions"):
                reach = float(rules.get("exclusion_buffer_m" if f.kind == "polygon" else "line_buffer_m") or 0.0)
                if f.kind == "point" or (f.kind == "line" and reach <= 0):
                    continue
                pts = np.array([q[:2] for r in (f.coords if f.kind == "polygon" else [f.coords]) for q in r], dtype=float)
                x, y = self.to_xy(pts[:, 0], pts[:, 1])
                self.zones.append((f, reach, (x.min() - reach, x.max() + reach, y.min() - reach, y.max() + reach)))
            self.area = bl.Baseline(path=Path("none"), project_area=[f.coords for f in project.features("boundary") if f.kind == "polygon"])
        self.setback, self.homes = float(rules.get("receptor_setback_m") or 0.0), None
        if self.setback > 0 and (L.get("receptors_file") or L.get("buildings_file")):
            from .landnow import plain  # noqa: PLC0415
            far: list = []
            near, _ = project.receptors(plain(project), far)
            at = np.array([[r["x"], r["y"]] for r in near + far if r.get("source") != "baseline"], dtype=float)           # those of a baseline have distances of their own
            if len(at):
                self.homes = at
        self._done: dict = {}

    # ---------- one layout ----------

    def under(self, lay: dict) -> dict:
        """The record of one layout: a result of the project's, or a kept one in its shape (layouts.layout_of)."""
        key = json.dumps([[q["lat"], q["lon"], str(q["id"])] for q in lay["positions"]] + [lay.get("turbine"), lay.get("capacity_mw")], sort_keys=True, default=str)
        if key not in self._done:
            if len(self._done) > 60:
                self._done.clear()
            self._done[key] = self._under(lay)
        return self._done[key]

    def _under(self, lay: dict) -> dict:
        t, pos = dict(lay.get("turbine") or {}), lay["positions"]
        if not t.get("hub_m") or not t.get("rotor_m"):
            own = self.p.turbine()
            t = {"hub_m": own.hub_m, "rotor_m": own.rotor_m, "rated_kw": own.rated_kw, **{k: v for k, v in t.items() if v}}
        each = float(lay["capacity_mw"]) / len(pos) if lay.get("capacity_mw") else float(t["rated_kw"]) / 1000.0
        said, hosts = self._reasons([{"id": i, "lat": float(q["lat"]), "lon": float(q["lon"])} for i, q in enumerate(pos)], float(t["hub_m"]), float(t["rotor_m"]))
        rows, states = [], {s: {"turbines": 0, "mw": 0.0} for s in STATES}
        for q, why, host in zip(pos, said, hosts):
            s = next(w for w in WORST if w in why)
            told = [x for x, dark in why[s] if not dark]
            states[s]["turbines"] += 1
            rows.append({"id": str(q["id"]), "state": s, "why": "; ".join(dict.fromkeys(told)), "withheld": not told,
                         "parcel": " and ".join(self.parcels[i].id for i in host), "agreement": " and ".join(dict.fromkeys(self.parcels[i].status for i in host))})
        for s in states.values():
            s["mw"] = round(s["turbines"] * each, 3)
        notes = [] if self.parcels else [NO_PARCELS]
        if self.lost:
            notes.append(f"The table of agreements {self.lost} is not there any more: the map file {self.source} alone speaks for the parcels.")
        waits = self._not_known(float(t["hub_m"]) + float(t["rotor_m"]) / 2.0, float(t["rotor_m"]))
        if waits:
            notes.append(f"{waits}: no turbine is counted as restricted for it.")
        return {"states": states, "turbines": rows, "n": len(rows), "mw": round(len(rows) * each, 3), "source": self.source, "parcels": len(self.parcels), "parcels_used": len({i for h in hosts for i in h}),
                "withheld": sum(1 for r in rows if r["withheld"]), "said": words(states), "notes": notes}

    def _not_known(self, tip: float, rotor: float) -> str:
        from .environment import baseline_study as bs  # noqa: PLC0415
        n = len(bs.distances_not_known(self.b, self.over, tip, rotor, self.book)) if self.b is not None or self.book else 0
        return bs.not_known_text(n) if n else ""

    def _reasons(self, spots: list, hub: float, rotor: float) -> tuple:
        """([{state: [(reason, whether it may not be told outside the project)]}], [the parcels that hold it]) of each place."""
        from . import confidential  # noqa: PLC0415
        from .environment import baseline as bl  # noqa: PLC0415
        from .environment import baseline_study as bs  # noqa: PLC0415
        from .environment import restrictions as restr  # noqa: PLC0415
        out: list = [{} for _ in spots]
        tip = hub + rotor / 2.0

        def add(i: int, state: str, text: str, way: str = "") -> None:
            dark = way in (confidential.GENERALISED, confidential.LEFT_OUT)
            out[i].setdefault(state, []).append((WITHHELD if way else text, dark))
        x, y = (np.atleast_1d(np.asarray(v, dtype=float)) for v in self.to_xy(np.array([q["lat"] for q in spots]), np.array([q["lon"] for q in spots])))
        if self.held:
            grid = self.grid if self.grid is not None else _Flat(self.to_xy)
            for r, q in zip(self.held, restr.check(self.held, spots, grid, restr.Turbine(tip, rotor, self.foundation))):
                way, what = self.r_ways.get(r["id"], ""), land.CHECK if r["limit"] == "hold" else land.RESTRICTED
                disputed = " (disputed)" if r["status"] == "disputed" else ""
                for t in q["too_near"]:
                    if restr.is_plain(r):
                        text = f"{_km(t['m'], r['value'])} from {r['name']} ({_km(r['value'])} is stated){disputed}"
                    else:
                        text = f"{restr.at_text(r)}: {restr.rule_text(r)}" + ("" if q["need_m"] is None else f" ({restr.far_text(t['m'])}{'' if t['m'] < 0 else ' here'})") + disputed
                    add(t["id"], what, text, way)
                for i in q["unknown"]:
                    add(i, land.CHECK, f"{restr.at_text(r)}: the project holds no ground height there", way)
        if self.b is not None:
            for r in bs.check_turbines(self.b, spots, self.to_xy, tip, rotor, self.over):
                what = bl.said(r["name"], r["label"], r["where"])
                add(r["turbine"], land.RESTRICTED, f"inside {what}" if r["m"] == 0 else f"{_km(r['m'], r['distance_m'])} from {what} ({_km(r['distance_m'])} is kept)", self.f_ways.get(r["feature"], ""))
        for f, reach, (x0, x1, y0, y1) in self.zones:
            near = np.flatnonzero((x >= x0) & (x <= x1) & (y >= y0) & (y <= y1))
            if len(near):
                d, name = bs.point_gaps(f, x[near], y[near], self.to_xy), f.name or ("a closed zone" if f.kind == "polygon" else "a road or line")
                for i, m in zip(near, d):
                    if m <= reach:
                        add(int(i), land.RESTRICTED, f"inside {name}" if m == 0 else f"{_km(m, reach)} from {name} ({_km(reach)} is kept)")
        if self.homes is not None:
            for i, m in enumerate([float(np.hypot(self.homes[:, 0] - a, self.homes[:, 1] - b).min()) for a, b in zip(x, y)]):
                if m <= self.setback:
                    add(i, land.RESTRICTED, f"{_km(float(m), self.setback)} from the nearest home ({_km(self.setback)} is kept)")
        for r in bs.check_edge(self.area, spots, self.to_xy, rotor):
            if r["outside"]:
                add(r["turbine"], land.CHECK, f"outside the {'project area' if self.b is not None else 'site boundary'}, {_km(r['m'])} from its edge")
        hosts: list = [[] for _ in spots]
        if self.land is None:
            for i in range(len(spots)):
                add(i, land.UNKNOWN, "no land parcels have been given")
            return out, hosts
        for i, inside in enumerate((self.land.distances(x, y, 1.0) <= 0).T):
            hosts[i] = [int(k) for k in np.flatnonzero(inside)]
            own = [self.parcels[k] for k in hosts[i]]
            if not own:
                add(i, land.CHECK, "no parcel of the file holds this place")
            for q in own:
                why = land.doubt(q.status, q.status_said)
                add(i, land.CHECK if why else q.status, f"parcel {q.id}: {why or (f'the file says “{q.status_said}”' if q.status_said else 'the file says nothing of an agreement')}")
            if len({q.owner.strip().lower() for q in own}) > 1:
                add(i, land.CHECK, f"parcels {' and '.join(q.id for q in own)} both hold this ground")
        return out, hosts


class _Flat:
    """A plan without heights, to measure on."""
    source, elev = "flat", None

    def __init__(self, to_xy):
        self.to_xy = to_xy


# ---------- the record ----------

_HELD: dict = {}
_ONE = standing._ONE          # noqa: SLF001   one lock for both: each asks the other, and with a lock of its own either could wait for the other for ever


def ground(project) -> Ground:
    """The ground of a project as it stands now, made once for one state of its parcels, its register, its zones and its homes."""
    from . import confidential  # noqa: PLC0415
    now = standing.now(project)
    mark = json.dumps([now.part("parcels"), now.part("shut"), now.part("ground"), now.part("place"), project.foundation_m(), confidential.settings(project)], sort_keys=True, default=str)
    with _ONE:
        hit = _HELD.get(str(project.folder))
        if hit is None or hit[0] != mark:
            hit = (mark, Ground(project))
            if len(_HELD) > 4:
                _HELD.clear()
            _HELD[str(project.folder)] = hit
        hit[1].p = project
        return hit[1]


def of(project, lay: dict | None = None) -> dict | None:
    """The record of the ground under a layout: the project's own, or one that is given. None without a layout. {"why"} where the files of the
    project cannot be read: then no figure is given."""
    from .project import ProjectError  # noqa: PLC0415
    lay = lay or project.result("layout")
    if not lay or not lay.get("positions"):
        return None
    try:
        with _ONE:
            return ground(project).under(lay)
    except (ProjectError, land.LandError, OSError, ValueError, KeyError) as e:
        return {"why": f"The ground under the turbines could not be looked at: {e}"}


def outward(rec: dict) -> dict:
    """The record as it may leave the project. Where a turbine stands on ground that is kept confidential without its area, the turbines are
    counted and not named: a list that leaves some out would tell where they stand."""
    if not rec.get("withheld"):
        return rec
    n = rec["withheld"]
    return {**rec, "turbines": [], "notes": [*rec["notes"], f"{n} turbine{'s stand' if n != 1 else ' stands'} on ground that is not shown here, so the turbines are counted and not listed."]}


def _and(parts: list) -> str:
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} and {parts[-1]}"


def words(states: dict) -> str:
    """"7 turbines (43.4 MW) signed, 5 (31.0 MW) in negotiation and 2 (12.4 MW) unknown"."""
    some = [(s, v) for s, v in states.items() if v["turbines"]]
    return _and([f"{v['turbines']}{' turbine' + ('s' if v['turbines'] != 1 else '') if i == 0 else ''} ({v['mw']:,.1f} MW) {s if s != land.CHECK or v['turbines'] == 1 else 'need a check'}" for i, (s, v) in enumerate(some)])


def cell(rec: dict | None, state: str) -> str:
    """One state of one layout in a table: "7 (43.4 MW)"."""
    if not rec or "states" not in rec:
        return "not looked at"
    v = rec["states"][state]
    return f"{v['turbines']} ({v['mw']:,.1f} MW)" if v["turbines"] else "0"


def rows(records: list) -> list:
    """The six rows of a table, one column a layout; none without a layout."""
    return [[f"Turbines {ON[s]} (MW)"] + [cell(r, s) for r in records] for s in STATES] if records else []


def listed(rec: dict, blades: str = "") -> dict:
    """The table of one layout, turbine by turbine. blades: what is said of the ground they reach over, in place of the tool that looks at it."""
    return {"title": "The ground under each turbine", "head": ["Turbine", "Counted as", "Parcel", "Agreement", "Why"],
            "rows": [[r["id"], r["state"], r["parcel"] or "none", r["agreement"] or "none on record", r["why"] or "not shown here"] for r in rec["turbines"]],
            "note": blades or TOWER}
