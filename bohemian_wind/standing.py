"""What each result rests on, and whether it still stands. The one place that decides it, for the calculations of a project and for every tool.

A result keeps a mark of each thing it was worked out from: the turbines, the wind, the land, a file, a setting, a run of another tool. It
is up to date when each of these is today what it was then, and when what it rests on is up to date itself. The clock decides nothing:
a calculation that ran again and gave the same leaves everything after it standing, and a turbine that is moved and moved back finds its
earlier results again.

    Now(project)                the project as it stands at this moment
    Now(project).why(record)    the reasons why a run no longer stands; an empty list when it does
    Now(project).run_of(tool)   the run of a tool that counts: the newest one that stands, else the newest
    listing(project)            every result of the project with where it stands
    plan(project)               what an update runs, in the order in which one rests on the other
    update(project)             runs them; earlier runs stay in their folders

Runs of 0.8.0-dev and before kept no such marks. For them the program looks at what they did keep: the turbines they were given, and the
SHA-256 of every file. Where that does not tell, a run from before the last run of a calculation it rests on is taken to be out of date, and
the reason says so. Such a run never comes before a later one that kept its marks.
"""
from __future__ import annotations

import csv
import contextlib
import contextvars
import functools
import hashlib
import json
import os
import re
import shutil
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path

from .economics import terms

KEPT_AS = "rests_on"             # where a run's record holds its marks
CHAIN = "design_chain"           # the tool whose stages are runs of other tools, in folders of their own
LONG_S = 180.0                   # a calculation that took longer the last time is named, and runs only when it is asked for by name


# ---------- marks ----------

def mark(v) -> str:
    """A short mark of a value: 3, 3.0 and "3", an empty text and nothing, and the order of names give the same one."""
    from .project import _canon  # noqa: PLC0415
    return hashlib.sha1(json.dumps(_canon(v), sort_keys=True, default=str).encode("utf-8")).hexdigest()[:16]  # noqa: S324 (a change mark, not a secret)


_LOOKING: contextvars.ContextVar = contextvars.ContextVar("looking", default=None)       # the files that the project of a moment is judged by


def _looked_at(path) -> None:
    seen = _LOOKING.get()
    if seen is not None:
        seen[str(path)] = _stat(str(path))


def file_mark(path) -> str:
    """The mark of a file's content, "" when it is not there."""
    from .project import _file_mark  # noqa: PLC0415
    _looked_at(path)
    return _file_mark(path)


def _arrays(path) -> list | None:
    """The mark of a file of arrays: what it holds, and not when it was written, which the file notes too."""
    _looked_at(path)
    try:
        with zipfile.ZipFile(path) as z:
            return sorted([i.filename, i.CRC, i.file_size] for i in z.infolist())
    except (OSError, zipfile.BadZipFile, ValueError):
        return None


_PLACES: dict = {}


def places_of(path) -> list | None:
    """[(name, latitude, longitude)] of a file of turbines, to a tenth of a metre, or None. What else stands in such a file, the energy of
    each for one, is another matter: a tool that is given the file for the places does not rest on it."""
    key = (str(path), file_mark(path))
    if not key[1]:
        return None
    if key not in _PLACES:
        got = None
        try:
            with open(path, encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
            name = next((k for k in ("id", "name") if rows and k in rows[0]), None)
            if rows and {"latitude", "longitude"} <= set(rows[0]):
                got = [[str(r.get(name) or "") if name else "", round(float(r["latitude"]), 6), round(float(r["longitude"]), 6)] for r in rows]
        except (OSError, ValueError, KeyError, csv.Error, UnicodeDecodeError):
            got = None
        if len(_PLACES) > 200:
            _PLACES.clear()
        _PLACES[key] = got
    return _PLACES[key]


# ---------- the parts of a project ----------
# name: (in words, the calculations it comes from, what it is as the project stands). A part is what other results rest on.

VOLATILE = ("at", "made_with", "based_on", "inputs", "settings_used", "kmz", "seconds", "run_dir", "run_id", "report", "excel", "signature", "saved", KEPT_AS)


def _climate_of(p) -> dict | None:
    r = p.result("data") or {}
    try:
        c = json.loads(p.path(r["climate"]).read_text(encoding="utf-8"))
    except (KeyError, OSError, ValueError, TypeError):
        return None
    c["site"] = {k: v for k, v in (c.get("site") or {}).items() if k != "name"}            # the name of a project changes no result
    return c


def _wind(p, lay) -> dict | None:
    lt = p.result("longterm") or {}
    return {"climate": _climate_of(p), "long_term": {k: v for k, v in lt.items() if k in ("factor", "applied", "long_term", "height_m", "months", "calendar_months", "carried", "min_r2")},
            "second": (lt.get("second") or {}).get("difference_pct"), "offset": p.s["data"].get("direction_offset_deg") or 0.0, "alpha": p.s["data"].get("shear_alpha")}


def _records(p, lay) -> str:
    from . import checked  # noqa: PLC0415
    r = p.result("data") or {}
    f = checked.find(p.folder / r["run_dir"]) if r.get("run_dir") else None
    return file_mark(f) if f else ""


def _wind_map(p, lay) -> dict | None:
    m = p.result("map")
    if not m:
        return None
    try:
        h = f"{float(m['height_m']):g}"
    except (KeyError, TypeError, ValueError):
        h = "*"
    return {"height": m.get("height_m"), "engine": m.get("engine"), "arrays": [_arrays(f) for f in sorted((p.folder / "maps").glob(f"windfield_{h}m.npz"))]}


def _turbine(p, lay) -> dict | None:
    t = (lay or {}).get("turbine")
    if not isinstance(t, dict):
        return None
    from .turbines import library  # noqa: PLC0415
    f = library.file_of(p.folder, t.get("library"))                    # the same turbine, whether the project carries its copy yet or not
    return {**{k: t.get(k) for k in ("name", "rated_kw", "rotor_m", "hub_m", "cut_in", "cut_out", "library")}, "curve": [file_mark(f)] if f else None}


def _positions(p, lay) -> list | None:
    return [[str(q.get("id")), round(float(q["lat"]), 6), round(float(q["lon"]), 6)] for q in lay["positions"]] if lay and lay.get("positions") else None


ENERGY = ("gross_gwh", "wake_loss_pct", "after_wake_gwh", "other_loss_pct", "p50_gwh", "capacity_mw", "wake_model", "ti", "rho_hub", "energy_per_speed", "hours_per_year")


def _energy(p, lay) -> dict | None:
    if not lay:
        return None
    return {**{k: lay.get(k) for k in ENERGY}, "losses": [[r.get("group"), r.get("item"), r.get("pct")] for r in lay.get("losses") or []], "uncertainty": (lay.get("uncertainty") or {}).get("terms_energy_pct"),
            "each": [[q.get("id"), q.get("free_ws"), q.get("gross_mwh"), q.get("wake_loss_pct"), q.get("p50_mwh")] for q in lay.get("positions") or []]}


def _hours(p, lay) -> list:
    h = (lay or {}).get("hourly") or {}
    return [file_mark(p.folder / str(h[k])) if h.get(k) else "" for k in ("typical_csv", "measured_csv")]


def _year(p, lay) -> dict | None:
    """What enters the cables, and what it is spread over the hours of a year by (energy/spread.py). The electrical loss is no part of it: it is
    what the cables and the line are worked out for."""
    from .energy import record  # noqa: PLC0415
    if not lay:
        return None
    h = lay.get("hourly") or {}
    return {"into_the_cables": record.into_the_cables(lay), "mw": lay.get("capacity_mw"), "records": _records(p, lay), "months": [h.get(k) for k in ("months_used", "missing_months", "filled_months", "filled_with", "measured_hours")],
            "wind": [mark(_wind(p, lay)), mark(_turbine(p, lay)), [q.get("free_ws") for q in lay.get("positions") or []]]}


def _output(p, lay) -> dict | None:
    """The energy of the layout before its electrical loss, and what its table assumes for that loss."""
    from .energy import record  # noqa: PLC0415
    if not lay:
        return None
    others = [[r.get("group"), r.get("item"), r.get("pct")] for r in lay.get("losses") or [] if not str(r.get("group") or "").lower().startswith(record.GROUP)]
    return {"into_the_cables": record.into_the_cables(lay), "assumed": [[r.get("item"), r.get("pct")] for r in record.assumed_rows(lay)], "others": others, "mw": lay.get("capacity_mw"), "wake": lay.get("wake_loss_pct")}


def _marked(p, feed: dict) -> dict:
    """Settings with the content of the files they name beside them."""
    return {**feed, "files": {k: file_mark(p.resolve(v)) for k, v in feed.items() if k.endswith("_file") and v}}


def _siting(p, lay) -> dict:
    """The rules, the turbine and the losses that a search for a layout works with; not where the turbines stand."""
    from .energy import record  # noqa: PLC0415
    from .project import FEEDS  # noqa: PLC0415
    return {**_marked(p, {k: v for k, v in FEEDS["layout"](p.s).items() if k not in ("positions_file", "n_turbines", "objective", "hourly", "losses", "electrical")}),
            "losses": [[r.get("group"), r.get("item"), r.get("pct")] for r in record.losses_of(p)]}


def _map_settings(p, lay) -> dict:
    """All but the method: a tool that takes these has methods of its own."""
    return _marked(p, {k: v for k, v in p.s["map"].items() if k != "engine"})


def _closed(p, lay) -> dict:
    from . import register  # noqa: PLC0415
    L = p.s["layout"]
    book = register.file_now(p)
    return {**_marked(p, {k: L.get(k) for k in ("baseline_file", "baseline_buffers", "baseline_open", "baseline_start")}), "register": file_mark(book) if book else ""}


def _homes(p, lay) -> dict:
    return _marked(p, {k: p.s["layout"].get(k) for k in ("receptors_file", "buildings_file", "baseline_file")})


def _environment(p, lay) -> dict:
    from .project import FEEDS  # noqa: PLC0415
    return _marked(p, dict(FEEDS["environment"](p.s)))


def _of_environment(what: str):
    def inner(p, lay):
        r = p.result("environment") or {}
        return file_mark(p.folder / str(r[f"{what}_csv"])) if r.get(f"{what}_csv") else ""
    return inner


def _shut(p, lay) -> dict:
    """The ground that is closed to turbines: by the register, the baseline, the zones, the boundary and the homes."""
    L = p.s["layout"]
    rules = L.get("rules") or {}
    return {"closed": _closed(p, lay), "homes": _homes(p, lay), **_marked(p, {k: L.get(k) for k in ("exclusions_file", "boundary_file")}),
            **{k: rules.get(k) for k in ("exclusion_buffer_m", "line_buffer_m", "receptor_setback_m")}}


def _parcels(p, lay) -> list | None:
    """The parcels that the tools of the project worked with last, with their agreements."""
    from . import land  # noqa: PLC0415
    one = next(iter(land.given(p)), None)
    return [file_mark(one["path"]), file_mark(one["terms"]) if one["terms"] else "", one["words"] or ""] if one else None


def _register(p, lay) -> dict:
    study = p.s.get("study") or {}
    return {**{k: v for k, v in study.items() if k != "register"}, "book": _closed(p, lay)["register"]}


def _scenarios(p, lay) -> list:
    from . import layouts  # noqa: PLC0415
    out = []
    for f in sorted((p.folder / layouts.FOLDER).glob("*.json")) if (p.folder / layouts.FOLDER).is_dir() else []:
        if f.name != layouts.REGISTRY:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                out.append([d.get("name"), d.get("figures"), d.get("cost"), d.get("screening"), _positions(p, d)])
            except (OSError, ValueError, KeyError, TypeError):
                out.append([f.name, file_mark(f)])
    return out


def _money(p, lay) -> dict:
    return {**(p.s["layout"].get("costs") or {}), **_terms(p, terms.KEYS)}


def _terms(p, names) -> dict:
    held = terms.of(p)
    return {k: file_mark(held[k]) if k in terms.FILES else held[k] for k in names if k in held and not terms.same(held[k], terms.PLAIN.get(k))}


def _lengths(p, lay) -> list:
    """What each scenario that is kept is priced on: the files of its design, or nothing where its lengths are rough."""
    from . import layouts  # noqa: PLC0415
    from .economics import record  # noqa: PLC0415
    out = []
    for x in layouts.listing(p):
        folder = record.design_of(p, layouts.layout_of(p, x["name"]))
        out.append([x["name"], [file_mark(folder / n) for n in (record.LENGTHS, record.BILL)] if folder else None])
    return out


def _cost(p, lay) -> dict | None:
    from .economics import record  # noqa: PLC0415
    return record.figure(p, None if lay is p.result("layout") else lay)


def _under(p, lay) -> dict | None:
    from . import landstates  # noqa: PLC0415
    return (landstates.of(p, lay) or {}).get("states")


def _pricing(p, lay) -> dict:
    """What moves the cost of energy: the amounts, the return, the life and the years of construction. A tariff does not."""
    return {**(p.s["layout"].get("costs") or {}), **_terms(p, [k for k in terms.KEYS if k not in terms.PAID])}


def _amounts(p, lay) -> dict:
    """What a first cost of energy on amounts per MW and per metre rests on, beside what the form of a tool asks for."""
    return {**(p.s["layout"].get("costs") or {}), **_terms(p, ("ageing_pct", "build_pct"))}


PARTS = {
    "mast": ("the wind climate of the mast", ("data",), lambda p, lay: _climate_of(p)),
    "records": ("the checked records of the mast", ("data",), _records),
    "wind": ("the wind at the mast", ("data", "longterm"), _wind),
    "wind_map": ("the wind map", ("map",), _wind_map),
    "ground": ("the terrain", (), lambda p, lay: _arrays(p.folder / "terrain" / "grid.npz")),
    "land_left": ("the land left for turbines", ("layout",), lambda p, lay: _arrays(p.folder / "layout" / "buildable.npz")),
    "positions": ("the places of the turbines", ("layout",), _positions),
    "turbine": ("the turbine and its hub height", ("layout",), _turbine),
    "energy": ("the energy of the layout", ("layout",), _energy),
    "hours": ("the hourly output of the layout", ("layout",), _hours),
    "year": ("the output of the layout through the year", ("layout",), _year),
    "output": ("the energy of the layout", ("layout",), _output),
    "siting": ("the rules, the turbine or the losses for the layout", (), _siting),
    "map_settings": ("the settings of the wind map", (), _map_settings),
    "closed": ("the ground that is kept clear", (), _closed),
    "shut": ("the ground that is closed to turbines", (), _shut),
    "parcels": ("the land parcels and their agreements", (), _parcels),
    "homes": ("the homes", (), _homes),
    "noise_rules": ("the settings for noise and shadow flicker", (), _environment),
    "noise": ("the noise at the homes", ("environment",), _of_environment("noise")),
    "flicker": ("the shadow flicker at the homes", ("environment",), _of_environment("flicker")),
    "register": ("the restrictions register", (), _register),
    "scenarios": ("the scenarios that are kept", (), _scenarios),
    "money": ("the costs and terms of the project", (), _money),
    "pricing": ("the costs and terms of the project", (), _pricing),
    "amounts": ("the costs and terms of the project", (), _amounts),
    "cost": ("the cost of energy of the layout", ("layout",), _cost),
    "under": ("the ground under the turbines", ("layout",), _under),
    "terms": ("the economic terms of the project", (), lambda p, lay: _terms(p, terms.MORE)),
    "lengths": ("the lengths of roads, cables and line of the layouts that are kept", (), _lengths),
    "evidence": ("what a person has checked", (), lambda p, lay: p.s.get("evidence") or {}),
    "place": ("the place of the mast", (), lambda p, lay: [p.s["site"].get(k) for k in ("lat", "lon", "elevation_m")]),
}
SEARCH = ("wind", "wind_map", "ground", "land_left", "siting", "homes", "noise_rules")
PRICED = ("positions", "turbine", "energy")
ALL = tuple(k for k in PARTS if k not in ("mast", "land_left", "year", "output", "place", "map_settings", "terms", "lengths", "pricing", "amounts"))

# What a tool takes from the project it is given, beside its other inputs. Every tool with an input "project" stands here (a test holds it). "ground"
# counts only for a run on the project's own terrain.
READS = {
    "access_roads": ("closed", "ground"), "earthworks": ("ground",), "civil_quantities": ("ground",), "foundations": ("ground",), "lengths": ("closed",), "mast_position": ("ground",),
    "collector_network": ("year", "closed"), "grid_connection": ("year",), CHAIN: ("positions", "turbine", "output", "year", "closed", "ground", "terms"),
    "mcp_compare": ("records", "place"), "cfd_cell_check": ("wind", "ground", "map_settings", "positions", "turbine"),
    "wake_compare": ("wind", "positions", "turbine", "energy"), "wake_study": ("wind", "records", "wind_map", "positions", "turbine", "energy"), "flow_compare": ("wind", "ground", "map_settings", "positions"),
    "model_lineup": ("wind", "wind_map", "ground", "positions", "turbine", "siting", "homes"), "map_confidence": ("wind", "wind_map", "positions"), "several_masts": ("wind", "ground", "map_settings", "positions"),
    "turbine_count": (*SEARCH, "amounts"), "layout_search": (*SEARCH, "amounts"), "layout_quiet_modes": SEARCH, "signed_land": (*SEARCH, "amounts"), "owner_change": (*SEARCH, "positions", "amounts"),
    "parcels": ("wind", "wind_map", "land_left", "positions", "turbine", "shut"), "scenarios": ("scenarios", "parcels", "shut", "pricing", "lengths"), "land_cover": ("place",),
    "loss_budget": ("energy", "hours", "records"), "uncertainty_budget": ("energy", "hours"), "production_tables": ("wind", "wind_map", "positions", "turbine", "energy", "hours"),
    "turbine_worth": ("wind", "wind_map", "positions", "turbine", "energy", "money"),
    "turbine_operation": ("wind", "records"), "turbine_density": ("wind",), "turbine_suitability": ("wind", "records", "positions", "turbine", "ground"), "turbine_compare": ("wind",), "turbine_import": (),
    "cost_table": PRICED, "cash_flow": PRICED, "economics_study": PRICED, "project_economics": (*PRICED, "scenarios"), "compare_projects": ("scenarios", "lengths", "wind", "parcels", "shut"),
    "restrictions_register": ("register", "positions", "turbine", "homes", "noise", "flicker"), "baseline_assessment": (), "data_rights": (),
    "decision_record": ALL, "project_report": ALL,
}
# inputs that count for a tool only beside another one: without costs the life and the return change nothing
ONLY_WITH = {**{t: (("years", "return_pct", "currency"), "loss_value") for t in ("collector_network", "grid_connection")}, "loss_budget": (("years",), "degradation_pct_year"),
             **{t: (("years", "return_pct", "tariff_per_mwh", "currency"), "capex_per_mw") for t in ("owner_change", "signed_land", "turbine_count", "layout_search")}}
# the files that say where nothing may stand or run: a project can get them after a run, and a run without them is not one of the project any more
KEPT_CLEAR = ("baseline", "restrictions", "homes")
# the runs of other tools that a tool reads in the project without being given them
RUNS_READ = {"decision_record": ("parcels", "scenarios", CHAIN), "project_report": ("parcels", "scenarios", CHAIN), "grid_connection": ("collector_network",)}
# and only where this input holds what that run gives
READ_FOR = {("grid_connection", "collector_network"): "collector_loss_pct"}
# what a calculation of the project takes from the ones before it, beside its settings (project.py, FEEDS)
STEP_READS = {"longterm": ("mast",), "map": ("wind",), "layout": ("wind", "wind_map", "records", "homes"), "environment": ("positions", "turbine", "wind", "homes")}
# a tool that sums up what stands in the project at its day: written anew, last of all
SUMS_UP = ("decision_record", "project_report")
# a view of the site that takes its time and that nothing rests on: after the results somebody waits for
LOOKS_ON = ("model_lineup",)


# ---------- the runs that are kept ----------

_LIGHT: dict = {}
KEEP = ("tool", "title", "method", "at", "given_at", "seconds", "folder", "example", "inputs", "input_files", "versions", "models", "label", KEPT_AS, "result_mark", "question")


def result_mark(result: dict) -> str:
    """The mark of what a run found: its figures, without its files and its pictures."""
    r = result or {}
    return mark({"data": r.get("data"), "headline": r.get("headline"), "tables": r.get("tables") if not r.get("data") else None})


def _light(f: Path) -> dict | None:
    """The record of a run without its tables: small enough to keep all of them at hand."""
    try:
        st = f.stat()
        key = (st.st_mtime_ns, st.st_size)
        hit = _LIGHT.get(str(f))
        if hit is None or hit[0] != key:
            d = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(d, dict) or not d.get("tool"):
                return None
            hit = (key, {"folder": str(f.parent), **{k: d[k] for k in KEEP if k in d}, "headline": (d.get("result") or {}).get("headline"), "result_mark": d.get("result_mark") or result_mark(d.get("result"))})
            if len(_LIGHT) > 3000:
                _LIGHT.clear()
            _LIGHT[str(f)] = hit
        return hit[1]
    except (OSError, ValueError):
        return None


def _at_home(f: Path) -> dict | None:
    """The same, as it reads where its folder stands now: a project that was moved took its runs along."""
    from . import places  # noqa: PLC0415
    rec = _light(f)
    return places.at_home(rec, f.parent) if rec else None


def runs(project, tool: str | None = None, stages: bool = False) -> list:
    """[(folder, record without its tables)] of the runs kept in a project, the newest first. stages: with the stages of a chain, which are
    runs of their own tools. Runs on invented data say nothing about the project and are passed over."""
    from .toolbox import is_example  # noqa: PLC0415
    root = project.folder / "tools"
    if not root.is_dir():
        return []
    files = [*root.glob(f"{tool or '*'}_*/run.json"), *(root.glob(f"{CHAIN}_*/*/run.json") if stages else ())]
    out = []
    for f in files:
        _looked_at(f)
        rec = _at_home(f)
        if rec and (tool is None or rec["tool"] == tool) and not is_example(rec) and not _elsewhere(project, rec):
            out.append((f.parent, rec))
    return sorted(out, key=lambda q: (str(q[1].get("at") or ""), str(q[0])), reverse=True)


def given_at(rec: dict) -> str:
    """When somebody gave a run its inputs: an update that makes it anew changes nothing in that, so it is never taken for the last word on them."""
    return str(rec.get("given_at") or rec.get("at") or "")


def counted(rows: list) -> list:
    """Of the runs of one tool, the newest first: without those that kept no marks and are older than one that did. What such a run rests on is
    known in part only, so it never stands for the project where a later one says what it rests on."""
    first = next((i for i, (_, r) in enumerate(rows) if isinstance(r.get(KEPT_AS), dict)), len(rows))
    return [q for i, q in enumerate(rows) if i < first or isinstance(q[1].get(KEPT_AS), dict)]


def stages_of(folder: Path) -> list:
    """The records of the stages of a chain, from its folder."""
    return [r for f in sorted(Path(folder).glob("*/run.json")) if (r := _at_home(f))]


def _elsewhere(project, rec: dict) -> bool:
    """A run that names another project than the one it lies in: put there from somewhere else."""
    named = (rec.get("inputs") or {}).get("project")
    if not named:
        return False
    try:
        return Path(str(named)).resolve() != project.folder.resolve()
    except OSError:
        return False


def _in_tools(project, path) -> tuple | None:
    """(tool, the folder of its run, the rest of the path) for a file that a run of this project made. A file of a stage is its stage's."""
    root = project.folder / "tools"
    try:
        rel = Path(str(path)).resolve().relative_to(root.resolve())
    except (ValueError, OSError):
        return None
    m = re.match(r"(.+)_\d{8}-\d{6}(?:_\d+)?$", rel.parts[0]) if rel.parts else None
    if not m or len(rel.parts) < 2:
        return None
    if len(rel.parts) > 2 and (stage := _light(root / rel.parts[0] / rel.parts[1] / "run.json")):
        return stage["tool"], root / rel.parts[0] / rel.parts[1], Path(*rel.parts[2:]).as_posix()
    return m.group(1), root / rel.parts[0], Path(*rel.parts[1:]).as_posix()


def whole(rec: dict | None) -> dict | None:
    """The record of a run with its tables, from its folder."""
    from . import places  # noqa: PLC0415
    if not rec:
        return None
    folder = Path(str(rec["folder"]))
    try:
        return places.at_home(json.loads((folder / "run.json").read_text(encoding="utf-8")), folder)
    except (OSError, ValueError):
        return None


# ---------- the project as it stands ----------

_ONE = threading.RLock()                             # the window asks while a run is going on: one at a time


def _alone(fn):
    @functools.wraps(fn)
    def inner(*a, **k):
        with _ONE:
            return fn(*a, **k)
    return inner


class Now:
    """The project at this moment. Each mark is worked out when it is asked for, and once. lay: a layout that is judged in place of the
    project's own, such as a scenario that is kept."""

    def __init__(self, project, lay: dict | None = None):
        self.p, self.other = project, lay is not None
        self.lay = lay if lay is not None else project.result("layout")
        self._part, self._given, self._why, self._memo, self._current, self._after, self.seen = {}, {}, {}, {}, {}, {}, {}

    @contextlib.contextmanager
    def _look(self):
        token = _LOOKING.set(self.seen)
        try:
            yield
        finally:
            _LOOKING.reset(token)

    # what the project is
    @_alone
    def part(self, name: str):
        if name not in self._part:
            try:
                with self._look():
                    v = PARTS[name][2](self.p, self.lay)
            except Exception:  # noqa: BLE001  (a part that cannot be read is no part: the tool that needs it says why)
                v = None
            self._part[name] = None if v is None else mark(v)
        return self._part[name]

    @_alone
    def given(self, tool: str) -> dict:
        """What the project itself gives this tool for its inputs, as it stands."""
        if tool not in self._given:
            from . import workflows  # noqa: PLC0415
            try:
                self._given[tool] = workflows._from_the_project(self.p, tool)      # noqa: SLF001
            except Exception:  # noqa: BLE001
                self._given[tool] = {}
        return self._given[tool]

    @_alone
    def step(self, step: str) -> str | None:
        """Why a calculation of the project is out of date, None when it is not."""
        return None if self.other and step in ("layout", "environment") else self.p.stale_reason(step, self._memo)

    @_alone
    def run_of(self, tool: str, stages: bool = False) -> tuple | None:
        """(folder, record, reasons) of the run that counts: the newest one that stands, else the newest. None when the tool has not run here.
        stages: a run inside a chain counts too."""
        key = (tool, stages)
        if key not in self._current:
            self._current[key] = None                                    # a run that rests on its own tool is not asked twice
            with self._look():
                rows = counted(runs(self.p, tool, stages))
            stand = [(f, r) for f, r in rows if not self.why(r)]
            best = next(((f, r, []) for f, r in stand if not self.apart(r)), None)                                   # on the project's own terms
            left = next(((f, r, self.apart(r)) for f, r in rows if not self.apart(r) or (f, r) in stand), None)      # else one that is behind, before one that somebody tried with others
            self._current[key] = best or ((left[0], left[1], self.why(left[1]) or left[2]) if left else (*rows[0], self.why(rows[0][1])) if rows else None)
        return self._current[key]

    @_alone
    def apart(self, rec: dict) -> list:
        """The economic terms that this run took of its own, beside those of the project: it stands for what somebody tried, and not for the
        project's cost. A run of a version without a field for a term worked with its starting value."""
        from . import toolbox  # noqa: PLC0415
        inputs, names = rec.get("inputs") or {}, terms.of_tool(rec["tool"])
        if not names or not inputs.get("project") or (rec["tool"] in ONLY_WITH and inputs.get(ONLY_WITH[rec["tool"]][1]) in (None, "")) or ("costs" in names and not inputs.get("costs")):
            return []
        here, words, out = terms.of(self.p), {p["key"]: p for t in toolbox.listing() if t["key"] == rec["tool"] for p in t["params"]}, []
        for k in names:
            then, now = inputs.get(k), here.get(k)
            then = terms.START.get(k, terms.PLAIN.get(k)) if then in (None, "") else then
            if k in terms.FILES and k in words and then and now and not _same_path(then, now) and "" not in (a := file_mark(then), b := file_mark(now)) and a != b:
                out.append(f"{words[k]['label']}: {_named(then)} in this run, {_named(now)} in the project.")
            if k in terms.FILES or k not in words or now is None or terms.same(then, now) or (then is None and rec["tool"] not in (*terms.WHOLE, CHAIN)):
                continue
            unit = f" {words[k]['unit']}" if words[k].get("unit") else ""
            out.append(f"{words[k]['label']}: {_said(then)}{unit if then not in (None, '') else ''} in this run, {_said(now)}{unit} in the project.")
        return out

    # whether a run stands
    @_alone
    def after(self, rec: dict) -> set:
        """What this run rests on and is out of date itself, by its key: a calculation or a tool that has to run first."""
        self.why(rec)
        return self._after.get(_name(rec), set())

    @_alone
    def why(self, rec: dict) -> list:
        """The reasons why this run no longer stands, each a sentence; empty when it does."""
        key = _name(rec)
        if key not in self._why:
            self._why[key] = []                                          # two runs that name each other end here
            with self._look():
                self._why[key] = list(dict.fromkeys(self._reasons(rec)))
        return self._why[key]

    def _reasons(self, rec: dict) -> list:
        from . import models  # noqa: PLC0415
        out = [f"An earlier version of the program {w}." for w in self.earlier(rec)] + models.changed(rec.get("models")) + self._lengths_of_the_design(rec)
        marks = rec.get(KEPT_AS)
        return out + (self._by_marks(rec, marks) if isinstance(marks, dict) else self._by_what_is_known(rec))

    def _lengths_of_the_design(self, rec: dict) -> list:
        """A cost that was worked out on rough lengths before the roads and cables were laid out, or on the lengths of a design in which a turbine has no road."""
        from . import carried, toolbox  # noqa: PLC0415
        inputs, title = rec.get("inputs") or {}, f"“{toolbox.title(CHAIN)}”"
        if rec["tool"] not in carried.MADE or not inputs.get("project") or Path(str(rec.get("folder") or "-")).parent.name.startswith(f"{CHAIN}_"):
            return []
        given = [q for k in carried.LENGTHS_IN if inputs.get(k) for q in [_in_tools(self.p, inputs[k])]]
        if any(q and carried.no_road_in(q[1]) for q in given):
            return [f"It priced the roads too low: {title} had found no road to some of the turbines."]
        got = None if given else self.run_of(CHAIN)
        return [f"{title} has laid out the roads and the cables since, and this run rests on rough lengths."] if got and self.file_stands(got[1], LENGTHS_OF_IT) and not carried.without_a_road(got[1]) else []

    def earlier(self, rec: dict) -> list:
        """What this run did in another way than its tool does today. A cost inside a chain that was given the energy after the chain's own
        losses rests on those losses."""
        from . import methods  # noqa: PLC0415
        out = methods.earlier(rec)
        if not out and rec.get("tool") == CHAIN:                  # a chain is as old as its stages
            out = list(dict.fromkeys(w for r in stages_of(Path(str(rec.get("folder") or "-"))) for w in methods.earlier(r)))
        chain = Path(str(rec.get("folder") or "-")).parent
        if not out and chain.name.startswith(CHAIN) and (rec.get("inputs") or {}).get("energy_gwh") is not None:
            if any(methods.earlier(r) for f in chain.glob("*/run.json") if (r := _at_home(f))):
                out = ["took the energy after the losses that this version worked out"]
        return out

    def _by_marks(self, rec: dict, marks: dict) -> list:
        from . import toolbox  # noqa: PLC0415
        out, waits, inputs, first = [], [], rec.get("inputs") or {}, self._after.setdefault(_name(rec), set())

        def waiting(steps) -> bool:
            """Whether a calculation it comes from has to run first: what it gives then is not known yet."""
            pending = [s for s in steps if self.step(s)]
            waits.extend(pending), first.update(pending)
            return bool(pending)
        for name, was in (marks.get("parts") or {}).items():
            if name in PARTS and not waiting(PARTS[name][1]) and self.part(name) != was:
                out.append(has_changed(name))
        given = self.given(rec["tool"]) if marks.get("given") else {}
        words = {p["key"]: p for t in toolbox.listing() if t["key"] == rec["tool"] for p in t["params"]}
        label = lambda k: (words.get(k) or {}).get("label") or k      # noqa: E731
        for key, was in (marks.get("given") or {}).items():
            if waiting(FROM_STEP.get(key, ())):
                continue
            kind, then, today = (words.get(key) or {}).get("kind"), inputs.get(key), given.get(key)
            if key == "turbines" and kind == "file":
                if self.part("positions") != was:
                    out.append("The turbines stand in other places now.")
            elif self._value(words.get(key), today) != was:
                unit = f" {words[key]['unit']}" if (words.get(key) or {}).get("unit") else ""
                out.append(f"{label(key)}: the project has a file for it now, {_named(today)}." if key in KEPT_CLEAR and was is None else
                           f"{label(key)}: the project has another file for it now, or none." if kind in ("file", "folder") and today != then else
                           f"{label(key)}: {Path(str(then)).name} has changed since." if kind in ("file", "folder") else
                           f"{label(key)}: {_said(then)}{unit} then, {_said(today)}{unit if today not in (None, '') else ''} in the project now.")
        for key, was in (marks.get("files") or {}).items():
            now = file_mark(inputs[key]) if inputs.get(key) else ""
            if now and now != was:                                        # a file that is gone says nothing: the run stands on what it read
                out.append(f"{label(key)}: {Path(str(inputs[key])).name} has changed since.")
        for key, was in (marks.get("runs") or {}).items():
            out += self._other_run(rec, was, label(key))
        stage = Path(str(rec.get("folder") or "-")).parent.name.startswith(f"{CHAIN}_")
        for tool, was in ((marks.get("read") or {}).items() if not stage else ()):       # a stage was given what it needs by its chain
            got = self.run_of(tool, True)
            if got and got[2]:
                first.add(tool)
                out.append(f"It rests on “{toolbox.title(tool)}”, which is out of date.")
            elif got and got[1].get("result_mark") != was:
                out.append(f"“{toolbox.title(tool)}” gave something else since.")
        return ([_waits(waits)] if waits else []) + out

    def _behind(self, folder: Path, rec: dict, file: str) -> list:
        """Why a file of a run no longer stands. A chain is out of date as a whole for a tariff too, and its lengths are not: a file of the chain
        rests on the stages it comes from."""
        stage = _at_home(folder / file.split("/")[0] / "run.json") if rec["tool"] == CHAIN and "/" in file else None
        if stage:
            return self.why(stage)
        stages = [r for f in folder.glob("*/run.json") if (r := _at_home(f))] if rec["tool"] == CHAIN and file in OF_THE_CHAIN else []
        return [w for r in stages if r["tool"] in OF_THE_CHAIN[file] for w in self.why(r) if file != LENGTHS_OF_IT or w not in self._in_another_way(r)] if stages else self.why(rec)

    def _in_another_way(self, rec: dict) -> list:
        """The reasons of a run that are a change of its method alone. The cables and the line lose another share of the energy since, and are as long as they were."""
        from . import methods  # noqa: PLC0415
        return [f"An earlier version of the program {w}." for w in methods.earlier(rec)] if rec["tool"] in ("collector_network", "grid_connection") else []

    @_alone
    def file_stands(self, rec: dict, file: str) -> bool:
        """Whether a file that this run made is there and can be handed to the next tool."""
        folder = Path(str(rec.get("folder") or "-"))
        return (folder / file).is_file() and not self._behind(folder, rec, file)

    def _other_run(self, rec: dict, was: dict, label: str) -> list:
        """A file that another run of this project made. A stage of a chain rests on the stages of its own chain: a road that somebody tries by
        itself with another entrance leaves the chain as it is."""
        from . import toolbox  # noqa: PLC0415
        chain = Path(str(rec.get("folder") or "-")).parent
        title, now = toolbox.title(was["tool"]), None
        if chain.name.startswith(f"{CHAIN}_"):
            if was["tool"] == CHAIN and was["file"] in OF_THE_CHAIN:
                now = (chain, {"tool": CHAIN, "folder": str(chain)})
            else:
                now = next(((f.parent, r) for f in sorted(chain.glob("*/run.json")) if (r := _at_home(f)) and r["tool"] == was["tool"]), None)
        now = now or self.run_of(was["tool"], True)
        if now is None:
            return []
        if self._behind(now[0], now[1], was["file"]):
            self._after.setdefault(_name(rec), set()).add(was["tool"])
            return [f"It rests on “{title}”, which is out of date."]
        mark_now = now[1].get("result_mark") if was["file"] == "run.json" else file_mark(now[0] / was["file"])
        return [] if mark_now == was["mark"] else [f"{label}: “{title}” ran again and gives other figures."]

    @staticmethod
    def _value(param: dict | None, v):
        """The mark of an input that the project gives."""
        if v in (None, ""):
            return None
        kind = (param or {}).get("kind")
        if kind == "file":
            return file_mark(v)
        return mark(Path(str(v)).name if kind == "folder" else v)            # a folder that was moved with the project is the same one

    def _by_what_is_known(self, rec: dict) -> list:
        """A run from before the marks were kept."""
        tool, inputs, at = rec["tool"], rec.get("inputs") or {}, str(rec.get("at") or "")
        needs, same_turbines, files = set(), False, self._by_its_files(rec)
        for part in READS.get(tool, ()) if inputs.get("project") else ():
            if part == "map_settings":                                        # which settings it had nobody noted: those of the wind map that ran before it
                needs.add("map")
            if part in TAKEN_ALONG:                                           # nor which homes, rules and closed ground: those of the calculation that takes the same
                needs.add(TAKEN_ALONG[part])
            if part in NOT_BY_THE_CLOCK or (part == "ground" and inputs.get("terrain") not in (None, "project")):
                continue
            needs |= set(PARTS[part][1])
        f = inputs.get("turbines")
        if f and self.lay and Path(str(f)).suffix.lower() == ".csv":
            then = places_of(f) if _in_tools(self.p, f) else None         # the copy that a chain gave its stages says which turbines it was
            if then is not None:
                if mark(then) != self.part("positions"):
                    return ["The turbines stand in other places now.", *files]
                same_turbines = True
            elif Path(str(f)).name == "turbines.csv":
                sha = ((rec.get("input_files") or {}).get("turbines") or {}).get("sha256")
                same_turbines = bool(sha) and sha == _sha256(f)
                needs |= set() if same_turbines else {"layout"}
        for key, steps in FROM_STEP.items():
            if key != "turbines" and inputs.get(key) and home_file(self.p, inputs[key]):
                needs |= set(steps)
        for s in (CHAIN_STEP if tool == CHAIN else ()):
            needs.add(s)
        pending = [s for s in STEPS if s in (needs | {"layout"} if same_turbines else needs) and self.step(s)]
        if pending:
            self._after.setdefault(_name(rec), set()).update(pending)
            return [_waits(pending), *files]
        later = [s for s in STEPS if s in needs and str((self._result(s) or {}).get("at") or "") > at]
        if later:
            return [f"It was made before “{STEPS[later[-1]]}” ran last, by a version that did not keep what it rested on.", *files]
        return files + self._by_the_runs_it_read(rec, at)

    def _by_its_files(self, rec: dict) -> list:
        """What a run from before the marks tells of its input files: it kept the SHA-256 of each, and a file that another run of the project
        made lies in the folder of that run as it was."""
        from . import places, toolbox  # noqa: PLC0415
        out, tool, inputs = [], rec["tool"], rec.get("inputs") or {}
        words, given = {p["key"]: p for t in toolbox.listing() if t["key"] == tool for p in t["params"]}, None
        for key, was in (rec.get("input_files") or {}).items():
            v, then, label = inputs.get(key), str((was or {}).get("sha256") or ""), (words.get(key) or {}).get("label") or key
            if key == "project" or v in (None, "") or (key == "turbines" and Path(str(v)).suffix.lower() == ".csv" and (_in_tools(self.p, v) or Path(str(v)).name == "turbines.csv")):
                continue
            own = _in_tools(self.p, v)
            if own and own[0] != tool:
                made = _light(Path(str(v))) if own[2] == "run.json" else None
                kept = made.get("result_mark") if made else file_mark(v)
                out += self._other_run(rec, {"tool": own[0], "file": own[2], "mark": kept}, label) if kept else []
                continue
            if any(self.step(s) for s in FROM_STEP.get(key, ())):         # what the calculation gives then is not known yet
                continue
            given = self.given(tool) if given is None else given
            today = given.get(key) if home_file(self.p, v) and key not in terms.FILES else None      # the project's own file, whichever it is today
            if then:
                here = str(today or v) if Path(str(today or v)).is_file() else str(places.look(self.p, str(v)) or "")
                now = _sha256(here) if here else ""
                if now and now != then:                                   # a file that is gone says nothing: the run stands on what it read
                    out.append(f"{label}: {_named(v)} has changed since." if not today or _same_path(today, v) else f"{label}: the project has another file for it now, or none.")
            elif today and _named(today) != _named(v):
                out.append(f"{label}: the project has another one for it now.")
        if "amounts" in READS.get(tool, ()) and not inputs.get("capex_per_mw") and (self.p.s["layout"].get("costs") or {}).get("capex_per_mw"):
            out.append("It took its costs from the project, and did not keep which.")
        for key in KEPT_CLEAR:
            if key in words and inputs.get(key) in (None, ""):
                given = self.given(tool) if given is None else given
                out += [f"{words[key]['label']}: nothing in this run, {_named(given[key])} in the project."] if given.get(key) else []
        if tool == CHAIN:                                                 # its roads, laid by a version that did not hand them on
            out += [w for r in stages_of(Path(str(rec.get("folder") or "-"))) if r["tool"] == "access_roads" and not isinstance(r.get(KEPT_AS), dict) for w in self.why(r) if "nothing in this run" in w]
        return out

    def _by_the_runs_it_read(self, rec: dict, at: str) -> list:
        """Runs that a tool looks up by itself in the project: a run from before the marks read those that were there on its day."""
        from . import toolbox  # noqa: PLC0415
        out, inputs, tool = [], rec.get("inputs") or {}, rec["tool"]
        for read in RUNS_READ.get(tool, ()) if inputs.get("project") else ():
            only = READ_FOR.get((tool, read))
            got = self.run_of(read, True) if only is None or inputs.get(only) not in (None, "") else None
            if got and got[2]:
                self._after.setdefault(_name(rec), set()).add(read)
                out.append(f"It rests on “{toolbox.title(read)}”, which is out of date.")
            elif got and str(got[1].get("at") or "") > at:
                out.append(f"“{toolbox.title(read)}” ran again since.")
        return out

    def _result(self, step: str) -> dict | None:
        return self.lay if step == "layout" else self.p.result(step)

    # what a run is given to keep
    @_alone
    def stamp(self, tool: str, inputs: dict) -> dict:
        """The marks that a run with these inputs rests on. "given": what the project itself gave; "files": files of the user's own; "runs":
        files that another run of the project made; "parts": what the tool reads of the project; "read": runs that it looks up by itself."""
        from . import toolbox  # noqa: PLC0415
        words = {p["key"]: p for t in toolbox.listing() if t["key"] == tool for p in t["params"]}
        given = self.given(tool)
        out: dict = {"parts": {}, "given": {}, "files": {}, "runs": {}, "read": {}, "own": {}}
        if inputs.get("project"):
            out["parts"] = {k: self.part(k) for k in READS.get(tool, ALL) if not (k == "ground" and inputs.get("terrain") not in (None, "project")) and not (k == "terms" and not inputs.get("costs"))
                            and not (k == "parcels" and inputs.get("parcels"))                      # with parcels of its own it does not look at the project's
                            and not (k == "amounts" and not inputs.get("capex_per_mw") and not (self.p.s["layout"].get("costs") or {}).get("capex_per_mw"))}
            out["given"] = {k: None for k in (*terms.of_tool(tool), *KEPT_CLEAR) if k in words and k not in given and inputs.get(k) in (None, "")}          # what the project has not got yet
        for tool_read in RUNS_READ.get(tool, ()) if inputs.get("project") else ():
            now, only = self.run_of(tool_read, True), READ_FOR.get((tool, tool_read))
            if now and (only is None or (inputs.get(only) not in (None, "") and mark(inputs[only]) == mark(given.get(only)))):
                out["read"][tool_read] = now[1].get("result_mark")
        for key, v in inputs.items():
            kind = (words.get(key) or {}).get("kind")
            if key in ("project", "name") or v in (None, "", False) or kind is None:            # a name changes no figure
                continue
            if key in ONLY_WITH.get(tool, ((), ""))[0] and inputs.get(ONLY_WITH[tool][1]) in (None, ""):
                continue
            if key == "turbines" and kind == "file" and self.part("positions") and mark(places_of(v)) == self.part("positions"):
                out["given"][key] = self.part("positions")               # the project's own, whichever file they were read from
            elif kind == "file":
                own = _in_tools(self.p, v)
                if own and own[0] != tool:
                    rec = _light(Path(str(v))) if own[2] == "run.json" else None
                    out["runs"][key] = {"tool": own[0], "file": own[2], "mark": rec.get("result_mark") if rec else file_mark(v)}
                elif key in given and _same_path(given[key], v):
                    out["given"][key] = self._value(words[key], v)
                else:
                    out["files"][key] = file_mark(v)
            elif key in given:
                same = _same_path(given[key], v) if kind == "folder" else mark(given[key]) == mark(v)
                out["given" if same else "own"][key] = self._value(words[key], given[key])
        return {k: v for k, v in out.items() if v}


def _name(rec: dict) -> str:
    """What tells one run from another."""
    return f"{rec.get('folder')}|{rec.get('at')}|{rec.get('tool')}"


PLURAL = ("turbine", "records", "positions", "homes", "parcels", "pricing", "amounts", "noise_rules", "scenarios", "siting", "money", "map_settings", "terms", "lengths")
NOT_BY_THE_CLOCK = ("land_left", "money", "pricing", "amounts", "cost", "under", "terms", "lengths", "evidence", "homes", "closed", "shut", "parcels", "siting", "noise_rules", "register", "scenarios", "ground", "place", "map_settings")
CHAIN_STEP = ("layout",)
# the calculation that takes the same of the project as these parts are: when it is out of date for them, so is a run that did not note them
TAKEN_ALONG = {"homes": "layout", "closed": "layout", "shut": "layout", "siting": "layout", "land_left": "layout", "noise_rules": "environment"}
# the files that the chain writes itself, and the stages they come from
LENGTHS_OF_IT = "quantities.csv"
OF_THE_CHAIN = {LENGTHS_OF_IT: ("access_roads", "collector_network", "grid_connection"), "losses.csv": ("collector_network", "grid_connection"), "turbines.csv": ()}
STEPS = {"data": "Mast data", "longterm": "Long-term correction", "map": "Wind map", "layout": "Layout and energy", "environment": "Noise and shadow flicker"}
# the calculation of the project that makes an input
FROM_STEP = {"turbines": ("layout",), "generation": ("layout",), "wind": ("layout",), "timeseries": ("data",), "farm_mw": ("layout",), "rated_mw": ("layout",)}


def _same_path(a, b) -> bool:
    try:
        return str(a) == str(b) or Path(str(a)).resolve() == Path(str(b)).resolve()
    except OSError:
        return False


_SHA: dict = {}


def _sha256(path) -> str:
    """The SHA-256 of a file, read once per version of it; "" when it is not there."""
    from .toolbox import file_mark as whole  # noqa: PLC0415
    _looked_at(path)
    key = (str(path), file_mark(path))                                    # its own mark tells two versions apart, written within one tick of the clock too
    if not key[1]:
        return ""
    if key not in _SHA:
        try:
            got = str(whole(Path(str(path))).get("sha256") or "")
        except OSError:
            return ""
        if len(_SHA) > 300:
            _SHA.clear()
        _SHA[key] = got
    return _SHA[key]


def _named(path) -> str:
    """The name of a file, whichever system its path is of."""
    return re.split(r"[\\/]", str(path))[-1]


def _said(v) -> str:
    return "nothing" if v in (None, "") else f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v)


_KEPT: dict = {}


def _signature(project) -> tuple:
    """What tells that a project stands as it stood a moment ago: its settings, when its calculations ran, and the runs in its folder."""
    s, root = project.s, project.folder / "tools"
    at = [(k, r.get("at"), len(r)) if isinstance(r, dict) else (k, r) for k, r in (s.get("results") or {}).items()]
    lay = project.result("layout") or {}
    try:
        kept = sorted((d.name, d.stat().st_mtime_ns) for d in os.scandir(root)) if root.is_dir() else []
        kept += [(d.name, d.stat().st_mtime_ns) for d in os.scandir(project.folder / "layouts")] if (project.folder / "layouts").is_dir() else []
    except OSError:
        kept = [time.time()]
    return mark({k: v for k, v in s.items() if k != "results"}), tuple(at), mark(_positions(project, lay)), lay.get("p50_gwh"), tuple(kept)


@_alone
def now(project) -> Now:
    """The project at this moment. What was worked out a moment ago serves again while nothing has changed: neither the project, nor a run
    in it, nor a file that was looked at."""
    sig, key = _signature(project), str(project.folder)
    hit = _KEPT.get(key)
    if hit and hit[0] == sig and all(_stat(f) == was for f, was in hit[1].seen.items()):
        hit[1].p = project
        return hit[1]
    got = Now(project)
    if len(_KEPT) > 8:
        _KEPT.clear()
    _KEPT[key] = (sig, got)
    return got


def _stat(f: str):
    try:
        st = os.stat(f)
        return st.st_mtime_ns, st.st_size
    except OSError:
        return None


def has_changed(part: str) -> str:
    return f"{PARTS[part][0][0].upper()}{PARTS[part][0][1:]} {'have' if part in PLURAL else 'has'} changed since."


def _waits(steps: list) -> str:
    names = [f"“{STEPS[s]}”" for s in STEPS if s in steps]
    return f"It rests on {_and(names)}, which {'is' if len(names) == 1 else 'are'} out of date."


def _and(names: list) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def home_file(project, path) -> bool:
    """A file or folder that lies in the project's own folder."""
    try:
        return Path(str(path)).resolve().is_relative_to(project.folder.resolve())
    except OSError:
        return False


def home_of(out) -> Path | None:
    """The folder of the project that a run is kept in, None for a run that is kept elsewhere."""
    for p in list(Path(out).resolve().parents)[:3]:
        if p.name == "tools" and (p.parent / "project.json").is_file():
            return p.parent
    return None


def stamp(tool: str, inputs: dict, out) -> dict | None:
    """The marks for a run that is about to start: of the project it is given, or of the one whose folder keeps it. None without a project,
    and None when they cannot be worked out: a run never fails for them."""
    from .project import Project  # noqa: PLC0415
    folder = inputs.get("project") or home_of(out)
    if not folder:
        return None
    try:
        return Now(Project.open(folder)).stamp(tool, inputs)
    except Exception:  # noqa: BLE001
        return None


# ---------- the same question twice ----------

_PROGRAM: list = []


def _program() -> str:
    """The mark of the program itself: its version, and the files it consists of. Another build may answer the same question in another way."""
    if not _PROGRAM:
        from . import trial  # noqa: PLC0415
        home = Path(__file__).parent
        _PROGRAM.append(mark([trial.version(), sorted([f.relative_to(home).as_posix(), f.stat().st_size, f.stat().st_mtime_ns] for f in home.rglob("*.py"))]))
    return _PROGRAM[0]


def question(tool: str, inputs: dict, marks: dict | None, params) -> str:
    """The mark of what a run is asked: its tool and the method of today, every number it is given, the content of its files, and what it rests on in
    the project. Two runs with the same one give the same answer. Empty for a run outside a project."""
    from . import methods, models  # noqa: PLC0415
    if not marks:
        return ""
    files = {p.key for p in params if p.kind in ("file", "folder")}
    came = [x for p in params for f in p.models if (x := models.mark_of(f, inputs.get(p.key)))]          # the state of the files of added models
    return mark([_program(), tool, methods.number(tool), {k: v for k, v in inputs.items() if k not in files}, marks.get("parts"), {k: v for k, v in (marks.get("given") or {}).items() if k in files}, marks.get("files"),
                 {k: [v.get("file"), v.get("mark")] for k, v in (marks.get("runs") or {}).items()}, marks.get("read"), *([came] if came else [])])


def answered(tool: str, asked: str, out) -> dict | None:
    """The run of this project that was asked the very same, copied to the folder of a new run: nothing is worked out twice. None when there is
    none, when one of its files is gone, or when it was made in the way of an earlier version. A chain is not copied as one: its stages are runs
    of their own, and each answers for itself."""
    from . import methods  # noqa: PLC0415
    from .project import Project  # noqa: PLC0415
    folder = home_of(out)
    if not asked or not folder or tool == CHAIN:
        return None
    try:
        for f, rec in runs(Project.open(folder), tool, True):
            if rec.get("question") != asked or f.resolve() == Path(out).resolve() or methods.earlier(rec):
                continue
            full = json.loads((f / "run.json").read_text(encoding="utf-8"))
            named = [q["file"] for k in ("files", "images") for q in (full.get("result") or {}).get(k) or []]
            if any(not (f / n).is_file() for n in named):
                continue
            shutil.copytree(f, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns("run.json"))
            return {**full, "result": _moved(full["result"], str(full.get("folder") or f), str(Path(out).resolve())), "taken_from": f.relative_to(folder).as_posix()}
    except (OSError, ValueError, KeyError, shutil.Error):
        return None
    return None


def _moved(v, was: str, now: str):
    """A result as it reads in another folder."""
    if isinstance(v, dict):
        return {k: _moved(x, was, now) for k, x in v.items()}
    if isinstance(v, list):
        return [_moved(x, was, now) for x in v]
    return v.replace(was, now) if isinstance(v, str) else v


# ---------- the reports ----------

# what a calculation gives to a report, and what a report holds beside the calculations it names (reporting.py, REPORTS)
STEP_GIVES = {"data": ("mast", "records"), "longterm": ("wind",), "map": ("wind_map",), "layout": ("positions", "turbine", "energy", "hours", "cost", "under"), "environment": ("noise", "flicker")}
REPORT_READS = {"site_baseline": ("closed", "homes", "register"), "restrictions_record": ("register", "closed", "positions"), "layout_energy": ("homes", "closed"), "environment": ("register", "closed", "homes"),
                "scenarios": ("scenarios", "parcels", "shut"), "decision": ALL, "summary": ("evidence",), "full": ALL}
REPORT_RUNS = {"site_check": ("site_check",), "flow": ("model_lineup",), "decision": RUNS_READ["decision_record"], "full": RUNS_READ["project_report"]}


def report_marks(project, key: str, steps=(), tools=()) -> dict:
    """The marks of what a report is written from, kept with it: so it can be told later whether it holds today's results."""
    at = now(project)
    parts = [q for s in steps for q in STEP_GIVES.get(s, ())] + list(REPORT_READS.get(key, ()))
    runs_ = {t: got[1].get("result_mark") for t in (*REPORT_RUNS.get(key, ()), *tools) if (got := at.run_of(t, True))}
    return {"parts": {q: at.part(q) for q in dict.fromkeys(parts)}, "runs": runs_}


# ---------- every result of the project ----------

def listing(project, now: Now | None = None) -> list:
    """Every result of the project, the calculations in their order and then the tools: {"key", "title", "kind", "state", "why", "at", "seconds",
    "folder"}. state: "done", "stale", or "none" for a calculation that has not run."""
    from . import toolbox  # noqa: PLC0415
    now = now or globals()["now"](project)
    out = []
    for s, title in STEPS.items():
        r = project.result(s)
        why = now.step(s) if r else None
        out.append({"key": s, "title": title, "kind": "calc", "state": "none" if not r else "stale" if why else "done", "why": [why] if why else [], "at": (r or {}).get("at"), "seconds": None, "folder": None})
    known = {t["key"]: t["title"] for t in toolbox.listing()}
    ran = {r["tool"] for _, r in runs(project)}                 # a stage of a chain is told with its chain
    for t in [k for k in known if k in ran]:
        folder, rec, why = now.run_of(t)
        out.append({"key": t, "title": known[t], "kind": "tool", "state": "stale" if why else "done", "why": why, "at": rec.get("at"), "seconds": rec.get("seconds"), "folder": str(folder)})
    return out


def plan(project, now: Now | None = None) -> list:
    """What an update runs, in order: [{"key", "title", "kind", "why", "seconds", "long", "after"}]. long: it took minutes the last time, or solves the
    wind by CFD, so it runs only when somebody asks for it. after: what of the list has to run before it."""
    from . import carried  # noqa: PLC0415
    from .project import RESTS_ON  # noqa: PLC0415
    now = now or globals()["now"](project)
    rows = {r["key"]: r for r in listing(project, now) if r["state"] == "stale"}
    first = {}
    for k, r in rows.items():
        if r["kind"] == "calc":
            first[k] = {s for s in RESTS_ON[k] if s in rows}
            continue
        rec = now.run_of(k)[1]
        marks = rec.get(KEPT_AS) or {}
        on = now.after(rec) | {m["tool"] for m in (marks.get("runs") or {}).values()} | set(marks.get("read") or {}) | set(RUNS_READ.get(k, ()))
        on |= {q[0] for v in (rec.get("inputs") or {}).values() if isinstance(v, str) for q in [_in_tools(project, v)] if q}
        if "parcels" in READS.get(k, ()) and not (rec.get("inputs") or {}).get("parcels"):         # it takes the parcels that another tool was given last
            on |= {t for t in carried.LAND if t in rows and (now.run_of(t)[1].get("inputs") or {}).get("parcels")}
        # a stage of the chain is brought up to date with its chain
        first[k] = {q for q in ({CHAIN if q not in rows and CHAIN in rows and k != CHAIN and q not in STEPS else q for q in on}) if q in rows and q != k}
    order = [s for s in STEPS if s in rows]
    tools = [k for k in rows if k not in order]
    while len(order) < len(rows):
        free = [k for k in tools if k not in order and first[k] <= set(order)] or [k for k in tools if k not in order][:1]
        free = [k for k in free if k not in (*LOOKS_ON, *SUMS_UP)] or [k for k in free if k in LOOKS_ON] or free
        order += sorted(free, key=lambda k: k != CHAIN)
    slow = {"map"} if project.s["map"].get("engine") == "cfd" else set()
    return [{**{k: rows[q][k] for k in ("key", "title", "kind", "why", "seconds")}, "long": q in slow or bool((rows[q]["seconds"] or 0) > LONG_S), "after": [k for k in order if k in first[q]]} for q in order]


def chosen(rows: list, also=(), only=None) -> list:
    """The rows of a plan that run: all but the long ones that nobody asked for, and but those that rest on one that is left out."""
    out: list = []
    for r in rows:
        here = r["key"] in only if only is not None else not r["long"] or r["key"] in also
        if here and set(r["after"]) <= {q["key"] for q in out}:
            out.append(r)
    return out


def long_words(row: dict) -> str:
    """Why a result does not run with the others."""
    return f"It took {row['seconds'] / 60:.0f} minutes the last time" if row.get("seconds") else "It solves the wind by CFD, which takes from minutes to hours"


def behind(project, now: Now | None = None) -> dict:
    """What is out of date, for a screen: the plan of an update, its sentence and about how long it takes, by what each took the last time."""
    rows = plan(project, now)
    known = [r["seconds"] for r in chosen(rows) if r["seconds"]]
    return {"rows": rows, "says": in_words(rows), "seconds": round(sum(known)) if known else None}


def bring(project, key: str, log=print, stop=None, begins=None) -> bool:
    """Brings one result up to date: a calculation of the project, or a tool with the inputs of its run that counts. False when it stands after
    all: a calculation before it gave the same again. The run it replaces stays in its folder. begins: see toolbox.run."""
    from . import toolbox, workflows  # noqa: PLC0415
    from .project import CANCELLED, RunCancelled  # noqa: PLC0415
    now = Now(project)
    title = STEPS.get(key) or toolbox.title(key)
    why = [now.step(key)] if key in STEPS else (now.run_of(key) or (None, None, []))[2]
    if not any(why):
        log(f"{title}: it stands, nothing it rests on has changed.")
        return False
    if key in STEPS:
        project.run(key, log=log)
        return True
    log(f"--- {title} ---")
    out = project.folder / "tools" / f"{key}_{datetime.now():%Y%m%d-%H%M%S}"
    while out.exists():
        time.sleep(0.2)
        out = project.folder / "tools" / f"{key}_{datetime.now():%Y%m%d-%H%M%S}"
    try:
        toolbox.run(key, workflows.again(project, key), out=out, log=log, stop=stop or project.halt, reuse=True, fill=False, given=given_at(now.run_of(key)[1]), begins=begins)
    except toolbox.Stopped as e:
        raise RunCancelled(CANCELLED) from e
    return True


def once_more(project, ran: list, only=None, also=()) -> list:
    """What is out of date again after an update, by what the update itself brought: a layout that counts the electrical loss of the project's own
    cables and line runs once more when these give another loss, and what rests on its energy after it. So does a cost that stood on rough lengths
    until the update laid out the roads."""
    return [r for r in chosen(plan(project), also, only) if r["key"] == "layout" or "layout" in ran or r["key"] not in ran] if CHAIN in ran or {"collector_network", "grid_connection"} & set(ran) else []


def update(project, log=print, only: list | None = None, stop=None) -> dict:
    """Brings what is out of date up to date, in the order in which one rests on the other. After each result the project is looked at again:
    what stands after all is not run. only: the keys to run, None for all that do not take long. Returns {"ran", "stood", "failed", "left"}."""
    from . import aside, toolbox, workflows  # noqa: PLC0415
    from .project import ProjectError, RunCancelled  # noqa: PLC0415
    rows = plan(project)
    todo = chosen(rows, only=only)
    done: dict = {"ran": [], "stood": [], "failed": [], "left": [r["title"] for r in rows if r not in todo and (only is None or r["key"] in only)]}
    ran: list = []
    todo, helper = aside.begin(project, todo)
    with project.reports_at_end(log), helper or contextlib.nullcontext():
        for go in (0, 1):
            for n, r in enumerate(todo):
                try:
                    if helper and not go:
                        helper.when(q["key"] for q in todo[:n])
                    if helper.bring(project, log, stop) if helper and not go and r["key"] == aside.KEY else bring(project, r["key"], log, stop):
                        ran.append(r["key"])
                        done["ran"].append(r["title"])
                    elif not go:
                        done["stood"].append(r["title"])
                except RunCancelled:
                    raise
                except (toolbox.ToolError, ProjectError, workflows.WorkflowError) as e:
                    log(f"  {r['title']}: {e}")
                    done["failed"].append({"title": r["title"], "why": str(e)})
                    if r["kind"] == "calc":
                        return done                                       # nothing is built on a calculation that is out of date
            todo = once_more(project, ran, only) if not go and not done["failed"] else []
    done["ran"] = list(dict.fromkeys(done["ran"]))
    return done


def in_words(rows: list) -> str:
    """The results that are out of date, in one line."""
    n = len(rows)
    return "" if not n else f"{n} result{' is' if n == 1 else 's are'} out of date: {_and([r['title'] for r in rows[:4]] + ([f'{n - 4} more'] if n > 4 else []))}."


def main(argv, say=print) -> int:
    """bohemian-wind update FOLDER [--list] [--only KEY,KEY] [--long]: what is out of date and why, and all of it brought up to date in order."""
    from . import APP_NOTICE  # noqa: PLC0415
    from .project import Project, ProjectError  # noqa: PLC0415
    only = next((argv[i + 1] for i, a in enumerate(argv[:-1]) if a == "--only"), None)
    folder = next((a for a in argv if not a.startswith("-") and a != only), None)
    if not folder:
        say("Usage: bohemian-wind update FOLDER [--list] [--only KEY,KEY] [--long]")
        return 2
    try:
        project = Project.open(folder)
        rows = plan(project)
        if not rows:
            say("Every result of this project is up to date.")
            return 0
        say(f"{len(rows)} out of date:")
        for r in rows:
            say(f"  {r['title']} [{r['key']}]: {' '.join(r['why'])}" + (f" {long_words(r)}: name it with --only, or give --long." if r["long"] else ""))
        if "--list" in argv:
            return 0
        keys = [k.strip() for k in only.split(",") if k.strip()] if only else [r["key"] for r in rows if not r["long"] or "--long" in argv]
        done = update(project, log=say, only=keys if only or "--long" in argv else None)
    except ProjectError as e:
        say(f"ERROR: {e}")
        return 2
    say("Ran: " + (", ".join(done["ran"]) or "nothing") + "." + (f" Stood after all: {', '.join(done['stood'])}." if done["stood"] else "") + (f" Left: {', '.join(done['left'])}." if done["left"] else ""))
    for f in done["failed"]:
        say(f"Could not run: {f['title']}: {f['why']}")
    say("\n" + APP_NOTICE)
    return 1 if done["failed"] else 0
