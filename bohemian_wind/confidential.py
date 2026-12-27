"""Confidential entries: what a file, a picture or a report that leaves the project may show of a nest, a grave or a shrine.

A feature of the baseline or an entry of the restrictions register is marked with one of three ways:

- area without the reason (the starting choice): its area is shown, with no category, name, source or note;
- generalised: no outline of its own. The cells of 1 km (they can be set) that its area touches are shown as land that is not available,
  together with those of every other generalised entry;
- left out: nothing of it.

An entry of the register that belongs to a confidential feature is treated at least as strictly as the feature.

Every figure stays true: land, megawatts and energy are worked out with every restriction. What leaves the project says how many entries
it does not show as they are, and that the land it shows as free is then more than the land left. Inside the project the full record
stays, so the project folder itself is not a thing to pass on.
"""
from __future__ import annotations

import copy
import dataclasses
import json
from pathlib import Path

import numpy as np

from .environment import baseline as bl
from .environment import baseline_study as bs
from .environment import restrictions as R
from .environment.constraints import Feature, polygon_mask
from .terrain import Grid

AREA, GENERALISED, LEFT_OUT = "area", "generalised", "left_out"
ORDER = {"": 0, AREA: 1, GENERALISED: 2, LEFT_OUT: 3}
CELL_M = 1000.0
WITHHELD = "Restricted area, reason withheld"
CELLS = "Land that is not available, in cells"
SAID = "Not shown here: "
FOLDER = ("The project folder holds everything, the confidential entries too. Pass on what is written out, not the folder. A file that was written before an entry was marked stays as it was: write it again.")


def settings(project) -> dict:
    d = (project.s.get("study") or {}).get("confidential") or {}
    return {"features": dict(d.get("features") or {}), "codes": dict(d.get("codes") or {}), "cell_m": float(d.get("cell_m") or CELL_M)}


def _put(project, d: dict) -> None:
    from . import baselines  # noqa: PLC0415
    baselines._put(project, confidential={k: v for k, v in {**d, "cell_m": None if d["cell_m"] == CELL_M else d["cell_m"]}.items() if v} or None)      # noqa: SLF001


def set_feature(project, fid: str, way: str) -> None:
    """Mark a feature of the baseline, or, with "", take the mark away. The baseline file itself is not touched."""
    from .project import ProjectError  # noqa: PLC0415
    if way not in ORDER:
        raise ProjectError(f"One of {', '.join(R.CONFIDENTIAL.values())}.")
    b = project.baseline()
    if way and (b is None or not any(i.id == fid for i in b.items)):
        raise ProjectError(f"The baseline has no feature called {fid}.")
    d = settings(project)
    d["features"].pop(fid, None)
    if way:
        d["features"][fid] = way
    _put(project, d)
    if way:
        _codes(project, [f"feature:{fid}"])


def set_cell(project, metres) -> None:
    from .project import ProjectError  # noqa: PLC0415
    try:
        v = float(str(metres).replace(",", ".")) if metres not in (None, "") else CELL_M
        if not 250.0 <= v <= 10000.0:
            raise ValueError
    except ValueError:
        raise ProjectError("The cells of the generalised way are 250 to 10,000 m wide.") from None
    _put(project, {**settings(project), "cell_m": v})


def _strict(*ways) -> str:
    return max(ways, key=lambda w: ORDER[w or ""]) or ""


@dataclasses.dataclass
class Entry:
    """One thing that is not shown as it is."""
    code: str
    way: str
    feature: str = ""                    # the ID of a feature, or
    record: dict | None = None           # an entry of the register
    placed: bool = True


class Veil:
    """What may leave the project: the baseline and the register without the confidential entries, and the areas shown in their place."""

    def __init__(self, project, b: bl.Baseline | None, rows: list, entries: list, cell_m: float):
        self.project, self.entries, self.cell_m = project, entries, cell_m
        self.of_feature, self.of_record = {e.feature: e for e in entries if e.feature}, {e.record["id"]: e for e in entries if e.record}
        self.rows = [r for r in rows if r["id"] not in self.of_record]
        self.full, self.b = b, None
        if b is not None:
            self.b = copy.copy(b)
            self.b.items = [i for i in b.items if i.id not in self.of_feature]
            self.b.about = {**b.about, "gone": [g for g in b.about.get("gone") or [] if str(g.get("id")) not in self.of_feature]} if b.about.get("gone") else b.about
            self.b.issues = [i for i in b.issues if str(i.get("id")) not in self.of_feature]

    def n(self, way: str) -> int:
        return sum(1 for e in self.entries if e.way == way)

    @property
    def said(self) -> str:
        """The sentence on everything that leaves the project; "" where nothing is confidential."""
        a, g, o = self.n(AREA), self.n(GENERALISED), self.n(LEFT_OUT)
        if not self.entries:
            return ""
        out = SAID + "; ".join(x for x in (f"the reason of {a} restricted area{'s' if a != 1 else ''}" if a else "", f"{g} entr{'ies' if g != 1 else 'y'} generalised to cells of {self.cell_m / 1000:g} km" if g else "",
                                           f"{o} entr{'ies' if o != 1 else 'y'} left out" if o else "") if x) + "."
        return out + (" Every figure is worked out with all of them, so the land shown here as free is more than the land left." if g or o else " Every figure is worked out with all of them.")

    # ---------- masks ----------

    def _mask(self, e: Entry, grid: Grid, turbine: R.Turbine, over, high: tuple, works: str = "turbines") -> np.ndarray:
        """The cells an entry rules out, and its own ground where it rules out none."""
        m = np.zeros(grid.shape, bool)
        if e.record is not None:
            r = e.record
            if R.kept_by_layout(r, works):
                m |= R.cells(r, grid, turbine, *(high if works == "turbines" and not R.is_plain(r) else (None, None)), works)[0]
            return m
        for it in self.full.items:
            if it.id == e.feature:
                keep = bl.buffer_of(it, over, turbine.tip, turbine.rotor)[0] if works == "turbines" else 0.0
                if keep <= 0 and not it.nobuild:
                    continue
                got = bl.window_mask(it, grid, keep)
                if got is not None:
                    m[got[0], got[1]] |= got[2]
        return m

    def _all_works(self, e: Entry) -> list:
        return [w for w in R.WORKS if w != "turbines" and R.kept_by_layout(e.record, w)] if e.record is not None else []

    def hidden(self, L: bs.Land, T: R.Turbine) -> dict:
        """What the land counts for the confidential entries, taken from the land that was counted with all of them."""
        out = {}
        for e in self.entries:
            if e.feature:
                its = [i for i in self.full.items if i.id == e.feature]
                m, own = np.zeros(L.grid.shape, bool), np.zeros(L.grid.shape, bool)
                for it in its:
                    if it.category in L.cats:
                        m |= L.reach_of(it)
                    if it.nobuild:
                        own |= L.own_ground(it)
                out[e.code] = {"turbines": m & L.cats[its[0].category] if its and its[0].category in L.cats else m, "own": own, "works": {}}
            else:
                i = e.record["id"]
                out[e.code] = {"turbines": L.stated.get(i), "own": None, "works": {w: L.others[i] for w in self._all_works(e)} if i in L.others else {}}
        return out

    # ---------- what is shown in their place ----------

    def places(self, turbine: R.Turbine, over, origin: tuple, terrain: Grid | None = None) -> dict:
        """{"areas": [{"code", "polygons"}], "cells": polygons, "origin"}: the areas without a reason, and the cells of the generalised entries, as
        rings of (lat, lon). The cells lie on a net of their own, laid from the place the project is measured from."""
        areas, squares = [], set()
        net = bl.Baseline(path=Path("net"), origin=origin)
        for e in self.entries:
            if e.way == LEFT_OUT:
                continue
            g = self._window(e, turbine, over, origin)
            if g is None:
                e.placed = False
                continue
            high = bs.heights_on(g, terrain) if e.record is not None and not R.is_plain(e.record) else (None, None)
            m = self._mask(e, g, turbine, over, high)
            for w in self._all_works(e):
                m |= self._mask(e, g, turbine, over, (None, None), w)
            if not m.any():
                e.placed = False
                continue
            if e.way == AREA:
                areas.append({"code": e.code, "polygons": bs.outlines(m, g)})
            else:
                i, j = np.nonzero(m)
                h = g.res / 2.0
                for dx in (-h, h):
                    for dy in (-h, h):
                        squares |= set(zip(np.floor((g.x[j] + dx) / self.cell_m).astype(int).tolist(), np.floor((g.y[i] + dy) / self.cell_m).astype(int).tolist()))
        cells = []
        for cx, cy in sorted(squares):
            x, y = np.array([cx, cx + 1, cx + 1, cx, cx]) * self.cell_m, np.array([cy, cy, cy + 1, cy + 1, cy]) * self.cell_m
            la, lo = net_latlon(net, x, y)
            cells.append([[(round(float(p), 7), round(float(q), 7)) for p, q in zip(la, lo)]])
        return {"areas": areas, "cells": cells, "squares": sorted(squares), "origin": origin}

    def _window(self, e: Entry, T: R.Turbine, over, origin: tuple) -> Grid | None:
        """Flat cells round one entry, wide enough for all that it rules out."""
        shapes = e.record["shapes"] if e.record is not None else [{"kind": i.kind, "coords": i.coords} for i in self.full.items if i.id == e.feature]
        pts = [q for s in shapes for q in R._flat(s["kind"], s["coords"])]                    # noqa: SLF001
        if not pts:
            return None
        far = 30.0
        if e.record is not None:
            r = e.record
            far += R.distance_m(r, T) + T.radius if r["form"] in ("distance", "corridor") and r["known"] else T.radius + float(r["value"] or 0.0) if r["form"] in ("volume", "surface") else 0.0
        else:
            far += max((bl.buffer_of(i, over, T.tip, T.rotor)[0] for i in self.full.items if i.id == e.feature), default=0.0)
        flat = Grid(x=np.array([0.0, 1.0]), y=np.array([0.0, 1.0]), elev=np.zeros((2, 2)), lat0=origin[0], lon0=origin[1], source="flat")
        x, y = flat.to_xy(np.array([p[0] for p in pts], dtype=float), np.array([p[1] for p in pts], dtype=float))
        x0, x1, y0, y1 = float(x.min()) - far, float(x.max()) + far, float(y.min()) - far, float(y.max()) + far
        res = max(5.0, np.ceil(max(x1 - x0, y1 - y0) / 600.0))
        xs, ys = np.arange(np.floor(x0 / res) - 1, np.ceil(x1 / res) + 2) * res, np.arange(np.floor(y0 / res) - 1, np.ceil(y1 / res) + 2) * res
        return Grid(x=xs, y=ys, elev=np.zeros((len(ys), len(xs)), np.float32), lat0=origin[0], lon0=origin[1], source="flat")

    def layer(self, grid: Grid, T: R.Turbine, over) -> tuple:
        """(a name without a reason, the cells of every confidential entry) among the rules of a layout."""
        high = R.heights_of(grid)
        m = np.zeros(grid.shape, bool)
        for e in self.entries:
            m |= self._mask(e, grid, T, over, high)
        return f"Restricted areas, reason withheld ({len(self.entries)})", m

    def not_kept(self, rows: list) -> list:
        """The warnings of a layout for the confidential entries it does not keep. rows: restrictions.check on them. The turbines are named only
        where the area is shown."""
        out = []
        for q in rows:
            e = self.of_record[q["id"]]
            if q["state"] == "not kept":
                ids = [str(t["id"]) for t in q["too_near"]]
                out.append(f"A confidential entry of the restrictions register ({e.code}) is not kept in this layout"
                           + (f". To move or drop: {', '.join(ids[:12])}" + (f" and {len(ids) - 12} more" if len(ids) > 12 else "") if e.way == AREA else f" by {len(ids)} turbine{'s' if len(ids) != 1 else ''}. The page on environment and homes names {'them' if len(ids) != 1 else 'it'}") + ".")
        return out

    def shown(self, grid: Grid, places: dict) -> np.ndarray:
        """The cells of a map on which something stands in the place of the confidential entries: the areas and the cells."""
        m = np.zeros(grid.shape, bool)
        for poly in [q for a in places["areas"] for q in a["polygons"]] + places["cells"]:
            m |= polygon_mask(grid, Feature("polygon", poly))
        return m

    def name(self, kind: str, ident: str) -> str:
        """What an entry is called outside the project."""
        e = (self.of_feature if kind == "feature" else self.of_record).get(ident)
        return f"{WITHHELD} ({e.code})" if e is not None else ident


def receptors(project, rows: list) -> None:
    """The confidential places among the homes of a baseline: named by their code, in every result."""
    d = settings(project)
    for r in rows:
        way = d["features"].get(r["name"])
        if way:
            r.update(name=d["codes"][f"feature:{r['name']}"], called="", where="", category="A place, reason withheld", feature_source="", given="", withheld=way)


def is_dark(r: dict) -> bool:
    """Whether a place is kept out of tables, maps and reports altogether."""
    return r.get("withheld") in (GENERALISED, LEFT_OUT)


def net_latlon(net: bl.Baseline, x, y) -> tuple:
    flat = Grid(x=np.array([0.0, 1.0]), y=np.array([0.0, 1.0]), elev=np.zeros((2, 2)), lat0=net.origin[0], lon0=net.origin[1], source="flat")
    return flat.to_latlon(x, y)


def ways(project, b: bl.Baseline | None, rows: list) -> tuple:
    """({feature: way}, {entry of the register: way}): an entry is at least as confidential as the features it belongs to."""
    marked = settings(project)["features"]
    there = {i.id for i in b.items} | {str(g.get("id")) for g in b.about.get("gone") or []} if b is not None else set()
    f = {k: w for k, w in marked.items() if k in there and w}
    r = {q["id"]: w for q in rows if (w := _strict(q.get("confidential") or "", *(f.get(i, "") for i in q["features"])))}
    return f, r


def veil(project, b: bl.Baseline | None = None, rows: list | None = None) -> Veil:
    """What may leave the project as it stands. Without a confidential entry it is the project itself."""
    b = b if b is not None else project.baseline()
    rows = rows if rows is not None else project.restrictions(b)
    f, r = ways(project, b, rows)
    codes = _codes(project, [*(f"feature:{k}" for k in f), *(f"restriction:{k}" for k in r)])
    entries = [Entry(codes[f"feature:{k}"], w, feature=k) for k, w in f.items()] + [Entry(codes[f"restriction:{q['id']}"], r[q["id"]], record=q) for q in rows if q["id"] in r]
    return Veil(project, b, rows, sorted(entries, key=lambda e: int(e.code[1:])), settings(project)["cell_m"])


def _codes(project, keys: list) -> dict:
    """A neutral name for each entry, A1, A2 and so on, kept in the project so that it stays the same in every file."""
    d = settings(project)
    new = [k for k in keys if k not in d["codes"]]
    if new:
        n = max((int(v[1:]) for v in d["codes"].values()), default=0)
        d["codes"] |= {k: f"A{n + i}" for i, k in enumerate(new, 1)}
        _put(project, d)
    return d["codes"]


def mark(project) -> dict:
    """{a mark of each confidential entry: how strict it is}, kept with a result: which of them it was made without naming."""
    import hashlib  # noqa: PLC0415
    if not is_veiled(project):
        return {}
    b = project.baseline()
    f, r = ways(project, b, project.restrictions(b))
    return {hashlib.sha256(f"{k}:{i}".encode()).hexdigest()[:12]: ORDER[w] for k, q in (("feature", f), ("restriction", r)) for i, w in q.items()}


def guard(project) -> None:
    """Refuses to pass on a layout or a screening that was made before an entry became confidential: it may still name it."""
    from .project import ProjectError  # noqa: PLC0415
    now = mark(project)
    for step, name in (("layout", "Layout and energy"), ("environment", "Noise and shadow flicker")):
        res = project.result(step)
        if res and any(v > (res.get("confidential") or {}).get(k, 0) for k, v in now.items()):
            raise ProjectError(f"{name} was run before an entry of the baseline or the register became confidential, and its result may still name it. Run it again, then write the report.")


def is_veiled(project) -> bool:
    """Whether anything in the project is confidential, without counting any land."""
    from . import register  # noqa: PLC0415
    return bool(settings(project)["features"]) or any(r.get("confidential") for r in register.register(project)["records"])


# ---------- the assessment as it may leave the project ----------

@dataclasses.dataclass
class Outward:
    """What a file, a picture or a report is made from. Without a confidential entry these are the project's own."""
    a: dict
    land: bs.Land
    b: bl.Baseline
    rows: list
    veil: Veil
    places: dict


_LAST: list = []                         # the last one made: (the assessment it was made from, what was marked then, itself)


def outward(project) -> Outward:
    """Made once for an assessment and its marks: the stage reviews, the map and the files ask for the same one."""
    from . import baselines  # noqa: PLC0415
    a, land, b = baselines.assessment(project)
    rows = project.restrictions(b)
    marks = json.dumps([str(project.folder), settings(project), [(r["id"], r["confidential"], r["features"]) for r in rows]], sort_keys=True, default=str)
    was = _LAST[0] if _LAST else None
    if was is None or was[0] is not a or was[1] != marks:
        was = (a, marks, _outward(project, a, land, b, rows))
        _LAST[:] = [was]
    o = was[2]
    return dataclasses.replace(o, a={**o.a})


def _outward(project, a: dict, land, b: bl.Baseline, rows: list) -> Outward:
    from . import baselines, register  # noqa: PLC0415
    v = veil(project, b, rows)
    none = {"areas": [], "cells": [], "squares": [], "origin": (land.grid.lat0, land.grid.lon0)}
    if not v.entries:
        return Outward({**a, "withheld": None}, land, b, rows, v, none)
    tip, rotor = project._tip_rotor()                                                                     # noqa: SLF001
    T = R.Turbine(tip, rotor, project.foundation_m())
    reg = register.register(project)
    out, counted = baselines._assemble(project, v.b, {**reg, "records": v.rows}, v.hidden(land, T))              # noqa: SLF001
    places = v.places(T, project.distances(), (land.grid.lat0, land.grid.lon0), baselines._terrain(project))      # noqa: SLF001
    # the figures of the whole are those with everything counted
    for k in ("area_km2", "no_build_km2", "no_turbine_km2", "edge_km2", "edge_alone_km2", "left_km2", "left_pct", "left_without_disputed_km2"):
        out[k] = a[k]
    out["not_known"] = {**out["not_known"], "n": a["not_known"]["n"], "text": a["not_known"]["text"]}
    for r in out["empty"]:
        if r["state"] == "none mapped":                       # there may be one that is not shown
            r["state"], r["note"] = "none shown here", ""
    if out.get("visit"):
        keep = [r for r in out["visit"]["rows"] if str(r["id"]) not in v.of_feature]
        out["visit"] = {**out["visit"], "rows": keep, "rows_all": out["visit"]["rows_all"] - (len(out["visit"]["rows"]) - len(keep))}
    # the register is counted whole as well: a record that leaves entries out of its number says that there are none
    out["register"] = {**out["register"], **{k: a["register"][k] for k in ("n", "active", "disputed", "superseded")}}
    out["withheld"] = {"n": len(v.entries), "entries": entries_of(a, v), "area": v.n(AREA), "generalised": v.n(GENERALISED), "left_out": v.n(LEFT_OUT), "cell_m": v.cell_m, "text": v.said,
                       "areas": [{"code": q["code"], "name": f"{WITHHELD} ({q['code']})", "km2": round(land.km2(_poly_mask(land.grid, q["polygons"]) & land.inside), 4)} for q in places["areas"]], "cells": len(places["cells"])}
    # the turbines that stand where one of them does not want them: named where the area is shown, counted where it is not
    stand = {str(r["turbine"]) for r in out["turbines_stand"]}
    more = [r for r in a["turbines_stand"] if str(r["turbine"]) not in stand]
    lay = {str(t["id"]): t for x in baselines.layouts_of(project) if x["now"] for t in x["turbines"]}
    dark, inside = set(), {}
    for r in more:
        t = lay.get(str(r["turbine"]))
        at = [q["code"] for q in places["areas"] if t and _poly_mask(land.grid, q["polygons"])[land.grid.index(*land.grid.to_xy(t["lat"], t["lon"]))]]
        for code in at:
            inside.setdefault(code, []).append(str(r["turbine"]))
        if at:
            out["turbines_stand"].append({"turbine": r["turbine"], "text": f"in a restricted area, reason withheld ({', '.join(at)})", "features": at})
        else:
            dark.add(str(r["turbine"]))
    full = {f["key"] for f in a["findings"]}
    out["findings"] = _not_kept_outside(a, v, dark, inside) + [f for f in out["findings"] if f["level"] != "fine" or f["key"] in full]      # "all is well" only where it is so with everything counted
    _blades_outside(out, a, v)
    out["open"].append({"key": "withheld", "text": v.said})
    seen = dataclasses.replace(counted)
    seen.n_stated = seen.n_stated.copy()
    for code in [k for k in seen.stated if k.startswith("not shown: ")]:
        seen.n_stated -= seen.stated[code]
    seen.stated = {k: m for k, m in seen.stated.items() if not k.startswith("not shown: ")}
    seen.n_stated += v.shown(land.grid, places)
    own = np.zeros(land.grid.shape, bool)
    for it in v.b.items:
        if it.nobuild:
            own |= seen.own_ground(it)
    for e in v.entries:
        if e.feature and e.way == AREA:
            for it in b.items:
                if it.id == e.feature and it.nobuild:
                    own |= land.own_ground(it)
    seen.no_build = own
    return Outward(out, seen, v.b, v.rows, v, places)


def _blades_outside(out: dict, a: dict, v: Veil) -> None:
    """The blades that reach over closed ground, with the confidential areas by their code, and counted only where the ground is not shown."""
    dark, unseen = {f"feature:{i}": e for i, e in v.of_feature.items()} | {f"restriction:{i}": e for i, e in v.of_record.items()}, set()
    for r in a.get("blades") or []:
        e = dark.get(r["id"])
        if e is not None and e.way == AREA:
            out["blades"].append({**r, "id": e.code, "place": f"{WITHHELD[0].lower()}{WITHHELD[1:]} ({e.code})"})
        elif e is not None:
            unseen.add(str(r["turbine"]))
    out["blades"].sort(key=lambda r: (-r["m"], str(r["turbine"])))
    if out["blades"] or unseen:
        out["findings"] = [f for f in out["findings"] if f["key"] != "blades"]
        out["findings"].insert(sum(1 for f in out["findings"] if f["level"] == "act"), {"level": "look", "key": "blades", "text": bs.blades_text(out["blades"], len(unseen))})


def entries_of(a: dict, v: Veil) -> dict:
    """The confidential entries of the register for a count and for the map: {"n", "live", "text", "areas": {code: {"state", "turbines", "works"}}}. How the
    present layout stands to one is said only where its area is shown."""
    mine = [e for e in v.entries if e.record is not None]
    codes, g, o = [e.code for e in mine if e.way == AREA], sum(e.way == GENERALISED for e in mine), sum(e.way == LEFT_OUT for e in mine)
    text = [f"{len(codes)} of them shown without {'its' if len(codes) == 1 else 'their'} reason ({', '.join(codes)})" if codes else "", f"{g} of them generalised" if g else "", f"{o} of them left out" if o else ""]
    rows, areas = {r["id"]: r for r in a.get("restrictions") or []}, {}
    for e in mine:
        r = rows.get(e.record["id"])
        if r is None or e.way != AREA or r["status"] == "superseded":
            continue
        now = next((x for x in r["layouts"] if x["now"]), None)
        near, works = [str(t["id"]) for t in now["too_near"]] if now else [], [w["works"] for w in r.get("works") or [] if w["state"] == "not kept"]
        value = (r.get("value_check") or {}).get("state") == "not kept"
        areas[e.code] = {"state": "not kept" if near or works or value else "kept" if now and now["state"] == "kept" else "", "turbines": near, "works": works}
    return {"n": len(mine), "live": sum(e.record["status"] != "superseded" for e in mine), "text": ", ".join(t for t in text if t), "areas": areas}


def drawn(o: Outward) -> list:
    """The areas shown without their reason, for a printed map: [{"code", "polygons", "state"}]. The state is empty for a feature of the baseline."""
    told = ((o.a.get("withheld") or {}).get("entries") or {}).get("areas") or {}
    return [{"code": q["code"], "polygons": q["polygons"], "state": (told.get(q["code"]) or {}).get("state", "")} for q in o.places["areas"]]


def _ids(ids: list) -> str:
    return ", ".join(ids[:12]) + (f" and {len(ids) - 12} more" if len(ids) > 12 else "")


def _not_kept_outside(a: dict, v: Veil, dark: set, inside: dict) -> list:
    """The findings on the confidential entries that are not kept, in the words that may leave the project. A record that left them out would say
    that all is kept. The turbines are named where the area is shown, and counted where it is not.
    dark: turbines of the present layout on ground that is not shown; inside: {code of an area: its turbines of the present layout}."""
    found, told, more, works, values = [], set(), {}, set(), set()
    for r in a.get("restrictions") or []:
        e = v.of_record.get(r["id"])
        if e is None:
            continue
        bad = [(x["layout"], bool(x["now"]), [str(t["id"]) for t in x["too_near"]]) for x in r["layouts"] if x["state"] == "not kept"]
        ways = [w["label"].lower() for w in r.get("works") or [] if w["state"] == "not kept"]
        value = (r.get("value_check") or {}).get("state") == "not kept"
        if e.way != AREA:
            for name, now, ids in bad:
                dark.update(ids) if now else more.setdefault(name, set()).update(ids)
            works.update(ways)
            values.update([e.code] if value else [])
            continue
        parts = [("in the present layout" if now else f"in the scenario “{name}”") + f" ({_ids(ids)} to move or drop)" for name, now, ids in sorted(bad, key=lambda x: not x[1])]
        parts += [f"by {w}" for w in ways] + (["in the value it sets"] if value else [])
        if parts:
            told.add(e.code)
            found.append({"level": "act", "key": f"withheld:{e.code}", "now": any(x[1] for x in bad) or bool(ways) or value, "text": f"{WITHHELD} ({e.code}): not kept " + ", ".join(parts) + "."})
    for code, ids in inside.items():
        if code not in told:
            found.append({"level": "act", "key": f"withheld:{code}", "now": True, "text": f"{_ids(ids)} of the present layout stand{'s' if len(ids) == 1 else ''} in a restricted area, reason withheld ({code})."})
    where = "where an entry that is not shown here does not want"
    if dark:
        one = len(dark) == 1
        found.append({"level": "act", "key": "withheld", "now": True, "text": f"{len(dark)} turbine{'' if one else 's'} of the present layout stand{'s' if one else ''} {where} {'it' if one else 'them'}. The program names {'it' if one else 'them'}."})
    for name, ids in more.items():
        one = len(ids) == 1
        found.append({"level": "act", "key": "withheld", "now": False, "text": f"In the scenario “{name}” {len(ids)} turbine{'' if one else 's'} stand{'s' if one else ''} {where} {'it' if one else 'them'}. The program names {'it' if one else 'them'}."})
    if works:
        found.append({"level": "act", "key": "withheld", "now": True, "text": f"Other works stand {where} them: {', '.join(sorted(works))}. The program names the places."})
    if values:
        found.append({"level": "act", "key": "withheld", "now": True, "text": f"{len(values)} entr{'y' if len(values) == 1 else 'ies'} that {'is' if len(values) == 1 else 'are'} not shown here, with a value to keep, {'is' if len(values) == 1 else 'are'} not kept. The program names {'it' if len(values) == 1 else 'them'}."})
    return sorted(found, key=lambda f: not f["now"])


def _poly_mask(grid: Grid, polygons: list) -> np.ndarray:
    m = np.zeros(grid.shape, bool)
    for p in polygons:
        m |= polygon_mask(grid, Feature("polygon", p))
    return m


def write_places(folder, places: dict, v: Veil, origin: tuple, stem: str = "restricted_areas") -> list:
    """The areas without a reason and the cells of the generalised entries as shapefiles and a KMZ. [] where there is nothing to draw."""
    import zipfile  # noqa: PLC0415

    from . import gis  # noqa: PLC0415
    folder = Path(folder)
    for ext in ("zip", "kmz"):
        (folder / f"{stem}.{ext}").unlink(missing_ok=True)
    feats = [gis.GFeature("polygon", p, {"ID": q["code"] + (f"-{k}" if k > 1 else ""), "What": WITHHELD}) for q in places["areas"] for k, p in enumerate(q["polygons"], 1)]
    feats += [gis.GFeature("polygon", p, {"ID": f"C{k}", "What": CELLS}) for k, p in enumerate(places["cells"], 1)]
    if not feats:
        return []
    parts = gis.write_shapefile(folder / stem, "polygon", feats, [("ID", "C", 12, 0), ("What", "C", 80, 0)], gis.crs_for(*origin))
    with zipfile.ZipFile(folder / f"{stem}.zip", "w", zipfile.ZIP_DEFLATED) as z:
        for f in parts:
            z.write(f, f.name)
            f.unlink()
        z.writestr("READ_ME.txt", v.said + "\n")
    bl.write_kmz(folder / f"{stem}.kmz", stem, {"exclusion": feats}, {"exclusion": WITHHELD}, v.said)
    return [{"file": f"{stem}.zip", "what": "The areas shown without their reason, and the cells of the generalised entries, for QGIS"}, {"file": f"{stem}.kmz", "what": "The same for Google Earth"}]
