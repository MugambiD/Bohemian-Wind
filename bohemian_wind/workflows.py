"""Workflows by goal: what the user wants to do is the path.

The six tasks of the home screen are the workflows, with the same keys and names: the card a user picks is the
workflow they get. A seventh is the user's own choice of steps. One list, read by the screen, the command line
(`bohemian-wind workflows`, `bohemian-wind run FOLDER --workflow NAME`) and the assistant interface.

A workflow is the modules a goal touches, each with what it holds for that goal: a calculation of the project, a
screen of the project, or a tool. The modules and their order come from modules.py, the one list the menus, the
project panel and the overview read. A module is a question, not a step: none has to come before another, and nothing
is numbered. A calculation that cannot run yet names the one it waits for. Every item opens a screen or a tool that
exists. A report can be written at the end; it is never asked for. The choice is kept in the project file; no calculation reads it,
so changing it puts nothing out of date. Every workflow uses the same engines, project files and evidence labels.

[COMPLIANCE] Every result is a developer-prepared screening estimate: not an accredited or bankable assessment, and
not for financing decisions.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import checked, definitions, modules, standing
from .economics import terms
from .reporting import REPORTS

CALCS = ("data", "longterm", "map", "layout", "environment")     # the project's calculations, in order

# key: (title, kind, what it opens, the calculations it needs). kind: "calc" (a calculation of the project),
# "screen" (a screen of the project) or "tool" (a tool of the toolbox, opened with the project's files filled in).
# In the order of the twelve modules (a test holds this).
ITEMS = {
    "sitemap": ("Site map", "screen", "sitemap", ()),
    "tool:site_check": ("Site check from a boundary", "tool", "tool:site_check", ()),
    "tool:compare_sites": ("Several sites side by side", "tool", "tool:compare_sites", ()),
    "tool:wind_climate": ("Wind at a place without a mast", "tool", "tool:wind_climate", ()),
    "land": ("Land rules of this project", "screen", "mod:land", ()),
    "tool:parcels": ("Land parcels and owners", "tool", "tool:parcels", ()),
    "tool:scenarios": ("Layouts and land side by side", "tool", "tool:scenarios", ("layout",)),
    "tool:mast_position": ("Where to put the mast", "tool", "tool:mast_position", ()),
    "data": ("Mast data", "calc", "data", ()),
    "longterm": ("Long-term correction", "calc", "longterm", ("data",)),
    "tool:instrument_diagnostics": ("Instrument diagnostics", "tool", "tool:instrument_diagnostics", ("data",)),
    "tool:sensor_health": ("Sensor health", "tool", "tool:sensor_health", ()),
    "tool:instrument_watch": ("Instrument watch", "tool", "tool:instrument_watch", ()),
    "tool:gap_filling": ("Gaps in the record", "tool", "tool:gap_filling", ("data",)),
    "map": ("Wind map", "calc", "map", ("data",)),
    "compare": ("Model comparison", "screen", "compare", ("map",)),
    "tool:mast_cross_check": ("Test the flow models on your masts", "tool", "tool:mast_cross_check", ()),
    "tool:map_confidence": ("Where the wind map can be trusted", "tool", "tool:map_confidence", ("map",)),
    "tool:map_correction": ("Correct a wind map with masts", "tool", "tool:map_correction", ()),
    "layout": ("Layout and energy", "calc", "layout", ("map",)),
    "scenarios": ("Scenarios", "screen", "scenarios", ("layout",)),
    "tool:layout_search": ("Search for a better layout", "tool", "tool:layout_search", ("layout",)),
    "baseline": ("Baseline assessment", "screen", "baseline", ()),
    "environment": ("Noise and shadow flicker", "calc", "environment", ("layout",)),
    "tool:visibility": ("Where the turbines can be seen", "tool", "tool:visibility", ("layout",)),
    "tool:design_chain": ("From the layout to its cost in one go", "tool", "tool:design_chain", ("layout",)),
    "tool:lengths": ("Road, cable and grid line lengths", "tool", "tool:lengths", ("layout",)),
    "tool:generation_vs_demand": ("Generation against demand", "tool", "tool:generation_vs_demand", ("layout",)),
    "tool:grid_connection": ("Substation and line to the grid", "tool", "tool:grid_connection", ("layout",)),
    "costs": ("Costs of this project", "screen", "mod:economics", ()),
    "tool:project_economics": ("Cost of energy and break-even tariff", "tool", "tool:project_economics", ("layout",)),
    "tool:compare_projects": ("Alternatives side by side, with their costs", "tool", "tool:compare_projects", ()),
    "still_open": ("What is still open", "screen", "home", ()),
    "tool:decision_record": ("Decision record", "tool", "tool:decision_record", ()),
    "reports": ("Reports", "screen", "reports", ()),
}

# The report each workflow ends with (the Reports screen writes them; a report is never a step)
REPORT_TITLES = {r[0]: r[1] for r in REPORTS}       # the one list of reports, in reporting.py

# (item, optional), in the order of the modules. An optional item adds nothing to what "Run workflow" runs.
WORKFLOWS = (
    {"key": "explore", "title": "Explore a site", "text": "Screen land, slopes and access",
     "items": (("sitemap", False), ("tool:site_check", False), ("tool:compare_sites", True), ("tool:wind_climate", False), ("land", False),
               ("tool:parcels", True), ("tool:mast_position", True), ("baseline", False)),
     "report": "site_check", "next": "measure"},
    {"key": "measure", "title": "Analyse wind data", "text": "Import logger data and assess measurement quality",
     "items": (("data", False), ("longterm", False), ("tool:instrument_diagnostics", True), ("tool:sensor_health", True),
               ("tool:instrument_watch", True), ("tool:gap_filling", True)),
     "report": "wind_resource", "next": "farm"},
    {"key": "flow", "title": "Compare wind flow", "text": "Compare wind maps and modelling methods",
     "items": (("data", False), ("longterm", False), ("map", False), ("compare", False), ("tool:mast_cross_check", True),
               ("tool:map_confidence", True), ("tool:map_correction", True)),
     "report": "flow", "next": "farm"},
    {"key": "farm", "title": "Design a wind farm", "text": "Start or open a complete wind project",
     "items": (("sitemap", False), ("tool:site_check", True), ("land", False), ("tool:parcels", True), ("tool:mast_position", True),
               ("data", False), ("longterm", False), ("tool:sensor_health", True), ("map", False), ("compare", True),
               ("layout", False), ("scenarios", False), ("tool:layout_search", True), ("baseline", False), ("environment", False),
               ("tool:design_chain", True), ("tool:generation_vs_demand", True), ("tool:grid_connection", True), ("costs", False),
               ("tool:project_economics", True), ("still_open", False), ("tool:decision_record", True), ("reports", False)),
     "report": "layout_energy", "next": "compare"},
    {"key": "impact", "title": "Noise and flicker", "text": "Check noise and shadow flicker at every home",
     "items": (("layout", False), ("scenarios", False), ("baseline", False), ("environment", False), ("tool:visibility", True)),
     "report": "environment", "next": "compare"},
    {"key": "compare", "title": "Compare scenarios", "text": "Compare layouts by energy, homes, land and cost",
     "items": (("tool:scenarios", True), ("scenarios", False), ("tool:lengths", False), ("tool:generation_vs_demand", False),
               ("tool:compare_projects", True), ("still_open", False), ("tool:decision_record", False)),
     "report": "full", "next": None},
    {"key": "own", "title": "My own choice", "text": "Only what you tick, module by module",
     "items": (), "report": "full", "next": None},
)
KEYS = tuple(w["key"] for w in WORKFLOWS)
DEFAULT = "farm"           # a project made before workflows opens on this one
JOURNEY = ("explore", "measure", "farm", "compare")       # the full developer's journey, one workflow after another


class WorkflowError(ValueError):
    """An unknown workflow or part of one; the message says which exist."""


def get(key: str) -> dict:
    for w in WORKFLOWS:
        if w["key"] == key:
            return w
    raise WorkflowError(f"Unknown workflow {key!r}. The workflows are: {', '.join(KEYS)}.")


def _item(key: str, optional: bool = False) -> dict:
    title, kind, opens, needs = ITEMS[key]
    return {"key": key, "title": title, "kind": kind, "opens": opens, "needs": list(needs), "optional": optional, "module": modules.of(key)}


def listing() -> list:
    """Every workflow with its items and report, for the screen, the command line and the assistant."""
    return [{"key": w["key"], "title": w["title"], "text": w["text"], "items": [_item(k, o) for k, o in w["items"]],
             "report": {"key": w["report"], "title": REPORT_TITLES[w["report"]]}, "next": w["next"]} for w in WORKFLOWS]


def chosen(project) -> str:
    """The project's workflow: the one chosen, else a demonstration's own, else Design a wind farm."""
    key = project.s.get("workflow")
    if key in KEYS:
        return key
    from . import demos  # noqa: PLC0415
    site = project.s.get("demo_site")
    return next((d.get("workflow") for d in demos.SITES if d["key"] == site and d.get("workflow")), DEFAULT)


def own_steps(project) -> list:
    """What is ticked for "My own choice", in the order of the modules (by default the five calculations)."""
    picked = [k for k in project.s.get("workflow_steps") or [] if k in ITEMS]
    return [k for k in ITEMS if k in picked] or list(CALCS)


def items(project, key: str | None = None) -> list:
    key = key or chosen(project)
    w = get(key)
    return [(k, False) for k in own_steps(project)] if key == "own" else list(w["items"])


def choose(project, key: str, steps: list | None = None) -> dict:
    """Keep the project's workflow (and, for "own", what is ticked). Nothing is run and nothing goes out of date."""
    get(key)
    project.s["workflow"] = key
    if steps is not None:
        bad = [s for s in steps if s not in ITEMS]
        if bad:
            raise WorkflowError(f"Unknown item {bad[0]!r}. A workflow can hold: {', '.join(ITEMS)}.")
        project.s["workflow_steps"] = [k for k in ITEMS if k in steps]
    project.save()
    return guide(project)


# ---------- what has been run ----------

def latest_tool_run(project, tool_key: str) -> dict | None:
    """The record of the run of a tool that counts in this project (tools/<tool>_<time>/run.json): the newest one that still stands, else the
    newest. "out_of_date": why it no longer stands, an empty list when it does (standing.py). A run on a tool's invented data says nothing
    about the project and is passed over."""
    got = standing.now(project).run_of(tool_key)
    rec = standing.whole(got[1]) if got else None
    return {**rec, "out_of_date": got[2]} if rec else None


def lineup_state(project) -> str:
    """The model comparison as a calculation: done, stale, ready or blocked."""
    if not project.result("map"):
        return "blocked"
    got = standing.now(project).run_of("model_lineup")
    return "ready" if not got else "stale" if got[2] else "done"


def _skipped(project, calc: str) -> bool:
    """A site without a mast has nothing to correct to the long term: that calculation is passed over."""
    return calc == "longterm" and project.source() != "mast"


def calculations(project, key: str | None = None) -> list:
    """The calculations the workflow needs, the ones its items need first included, in the order they run. The model
    comparison counts as one when the workflow opens it (it runs in seconds and is never started for hours)."""
    from .project import NEEDS  # noqa: PLC0415
    want: set = set()

    def add(c):
        for n in NEEDS.get(c, ()):
            add(n)
        want.add(c)
    lineup = False
    for k, optional in items(project, key):
        title, kind, opens, needs = ITEMS[k]
        if kind == "calc":
            add(k)
        for n in () if optional else needs:        # what an optional item needs is run when somebody wants that item
            add(n)
        lineup = lineup or (k == "compare" and not optional)
    out = [c for c in CALCS if c in want and not _skipped(project, c)]
    return out + (["compare"] if lineup else [])


def calc_state(project, calc: str, memo: dict | None = None) -> str:
    return lineup_state(project) if calc == "compare" else project.status(calc, memo)


def todo(project, key: str | None = None, again: bool = False) -> list:
    """What "Run workflow" runs: the workflow's calculations that are missing or out of date, in order (all of them
    when run again). Never a report."""
    memo: dict = {}
    calcs = calculations(project, key)
    return calcs if again else [c for c in calcs if calc_state(project, c, memo) != "done"]


def run(project, key: str | None = None, log=print, again: bool = False) -> list:
    """Run the workflow's calculations that are missing or out of date; returns what ran."""
    done = []
    with project.reports_at_end(log):
        for c in todo(project, key, again):
            log(f"--- {ITEMS[c][0]} ---")
            run_one(project, c, log)
            done.append(c)
    return done


def run_one(project, calc: str, log=print) -> None:
    if calc != "compare":
        project.run(calc, log=log)
        return
    from datetime import datetime  # noqa: PLC0415

    from . import toolbox  # noqa: PLC0415
    from .project import CANCELLED, RunCancelled  # noqa: PLC0415
    out = project.folder / "tools" / f"model_lineup_{datetime.now():%Y%m%d-%H%M%S}"
    try:
        toolbox.run("model_lineup", {"project": str(project.folder)}, out=out, log=log, stop=project.halt)
    except toolbox.Stopped as e:
        raise RunCancelled(CANCELLED) from e


def progress(project, key: str | None = None) -> dict:
    """How many calculations are up to date: those the workflow needs, and any other this project has run. No per
    cent and no score: a calculation up to date says the run matches its inputs, not that anything is settled."""
    memo: dict = {}
    calcs = calculations(project, key)
    calcs += [c for c in CALCS if c not in calcs and project.result(c)]
    if "compare" not in calcs and latest_tool_run(project, "model_lineup"):
        calcs.append("compare")
    rows = [{"key": c, "title": ITEMS[c][0], "state": calc_state(project, c, memo)} for c in calcs]
    return {"total": len(rows), "up_to_date": sum(r["state"] == "done" for r in rows), "calculations": rows}


def _tool_state(project, tool_key: str) -> dict:
    got = standing.now(project).run_of(tool_key)
    return {"status": "ready", "ran_at": None} if not got else {"status": "stale" if got[2] else "done", "ran_at": got[1].get("at"), "why": got[2]}


def _screen_state(project, k: str) -> dict:
    """What a screen without a calculation of its own has to say, in a few words. "open": there is nothing to finish."""
    L = project.s.get("layout") or {}
    if k == "land":
        return {"status": "done", "says": "The project area is set"} if L.get("boundary_file") else {"status": "ready", "says": "No project area yet"}
    if k == "baseline":
        return {"status": "done", "says": "In use"} if L.get("baseline_file") else {"status": "ready", "says": "Not started"}
    if k == "costs":
        given = any(v not in (None, "", 0) for f, v in (L.get("costs") or {}).items() if f in ("capex_per_mw", "opex_per_mw_year"))
        return {"status": "done", "says": "Your costs are entered"} if given else {"status": "ready", "says": "No costs entered"}
    return {"status": "open", "says": {"sitemap": "Terrain, wind, homes and turbines on one map", "still_open": "What no calculation has settled",
                                       "reports": "Each with its open points"}[k]}


def guide(project, key: str | None = None) -> dict:
    """The guided workflow as the screen shows it: the modules the goal touches, each with its question and its items;
    each item with where it stands and, when it cannot run yet, the calculation it waits for; what "Run workflow" would
    run, the report it can end with and the workflow after it. A calculation an item needs that has not run is listed
    too, under its own module."""
    key = key or chosen(project)
    w = get(key)
    memo: dict = {}
    listed, rows = set(), []

    def state_of(k):
        title, kind, opens, needs = ITEMS[k]
        if kind == "calc" or k == "compare":
            return {"status": "skipped" if _skipped(project, k) else calc_state(project, k, memo), "ran_at": (project.result(k) or {}).get("at") if kind == "calc" else (latest_tool_run(project, "model_lineup") or {}).get("at")}
        if k == "scenarios":
            from . import layouts  # noqa: PLC0415
            n = len(layouts.table(project)["scenarios"])
            return {"status": "done" if n else ("ready" if project.result("layout") else "blocked"), "kept": n}
        return _tool_state(project, k[5:]) if kind == "tool" else _screen_state(project, k)

    def waits_for(k, status):
        """The first calculation that has to run before this one can: its name, or None when nothing holds it."""
        if status in ("done", "stale", "skipped", "open") or (ITEMS[k][1] == "screen" and not ITEMS[k][3]):
            return None
        first = _needs_all(k) if ITEMS[k][1] == "calc" else set().union(*(_needs_all(n) | {n} for n in ITEMS[k][3]))
        return next((ITEMS[c][0] for c in CALCS if c in first and not project.result(c) and not _skipped(project, c)), None)

    def put(k, optional=False, first=False):
        if k in listed:
            return
        title, kind, opens, needs = ITEMS[k]
        pre = _needs_all(k) if kind == "calc" else set()
        for n in needs:
            pre |= _needs_all(n) | {n}
        for m in CALCS if not optional else ():     # a calculation it needs that has not run is listed too, in order
            if m in pre and m not in listed and project.status(m, memo) != "done" and not _skipped(project, m):
                put(m, first=True)
        listed.add(k)
        at = state_of(k)
        rows.append(dict(_item(k, optional), **at, first=first, waits_for=waits_for(k, at["status"])))
        rows[-1]["word"] = said(rows[-1])
    for k, o in items(project, key):
        put(k, o)
    prog = progress(project, key)
    mods = [{**{f: m[f] for f in ("key", "title", "short", "workspace", "question")}, "items": [r["key"] for r in rows if r["module"] == m["key"]]} for m in modules.MODULES]
    return {"key": key, "title": w["title"], "text": w["text"], "items": rows, "modules": [m for m in mods if m["items"]], "todo": todo(project, key),
            "progress": prog, "report": {"key": w["report"], "title": REPORT_TITLES[w["report"]]},
            "next": None if not w["next"] else {"key": w["next"], "title": get(w["next"])["title"]},
            "own_steps": own_steps(project) if key == "own" else None}


SAID = {"done": "Up to date", "stale": "Out of date", "ready": "Not run", "blocked": "Not run", "skipped": "Passed over: no mast to correct"}


def said(it: dict) -> str:
    """Where an item of the guide stands, in words: the same on the screen and on the command line."""
    if it.get("says"):
        return it["says"]
    if it["waits_for"]:
        return f"Needs: {it['waits_for']}"
    if it["kind"] == "tool":
        return (f"Run {it['ran_at'][:16]}" + (", out of date" if it["status"] == "stale" else "")) if it.get("ran_at") else "Not run"
    if it["key"] == "scenarios":
        return f"{it['kept']} kept" if it.get("kept") else "None kept yet"
    return SAID[it["status"]]


def _needs_all(calc: str) -> set:
    from .project import NEEDS  # noqa: PLC0415
    out: set = set()
    for n in NEEDS.get(calc, ()):
        out |= _needs_all(n) | {n}
    return out


# ---------- a tool opened from a project starts with the project's files ----------

def _file(project, rel) -> str | None:
    if not rel:
        return None
    p = project.resolve(rel) if hasattr(project, "resolve") else project.folder / rel
    return str(p) if p and Path(p).exists() else None


WHOLE_YEAR = ("collector_network", "grid_connection", "storage", "generation_vs_demand", "line_rating")


def _whole_year(project) -> bool:
    return bool(_file(project, ((project.result("layout") or {}).get("hourly") or {}).get("typical_csv")))


# What a project knows and a tool does not take from it, with the reason. All other quantities that a project holds (definitions.py) stand in the form.
_FIRST = "A first look at a place comes before its turbine is chosen."
NOT_TAKEN = {
    "turbine_import": dict.fromkeys(("name", "rotor_m", "rated_kw"), "The turbine that is brought in is another one: what is filled in would win over its file."),
    "screening_profiles": {"name": "It is the name of a profile to keep, and a filled one would keep an entry nobody asked for."},
    "data_rights": {"name": "It is the name of a data set to add, and a filled one would add an entry nobody asked for."},
    "site_check": {"wind_height_m": _FIRST}, "compare_sites": {"wind_height_m": _FIRST},
    "noise_bands": {"altitude_m": "The methods work with the air at sea level. Another height is a trial of its own."},
    "stops_one_clock": dict.fromkeys(("latitude", "longitude", "year"), "It takes them from the runs whose stops it brings together."),
}


def prefill(project, tool_key: str) -> dict:
    """The inputs a tool can take from the project, and from the tools that ran in it before. Only what exists is given; the user can
    change any of it before running the tool."""
    out = _from_the_project(project, tool_key)
    start = {k: out[k] for k in terms.of_tool(tool_key) if k in out and not terms.is_set(project, k)}         # a starting value gives way to what a run was given
    given = {**start, **carried_over(project, tool_key)[0], **{k: v for k, v in out.items() if k not in start}}
    seen = set()
    for k in ("reference_1", "reference_2", "reference_3"):      # the same file once, whether the project names it or an earlier run was given it
        if k in given and given[k] in seen:
            given.pop(k)
        seen.add(given.get(k))
    return given


# what the project gives as a file or a folder (from_project)
PATHS = ("project", "turbines", "homes", "boundary", "baseline", "restrictions", "wildlife_run", "flicker_run", "noise_run", "atlas_dir", "data", "timeseries", "generation")


def _from_the_project(project, tool_key: str) -> dict:
    from . import toolbox  # noqa: PLC0415
    params = {p["key"]: p for t in toolbox.listing() if t["key"] == tool_key for p in t["params"]}
    keys, held = {k: p["kind"] for k, p in params.items()}, definitions.known(project)

    def fits(k: str, v) -> bool:                   # "turbines" is a file of positions in one tool, their number in another and their names in a third
        if k in PATHS and keys[k] not in ("file", "folder"):
            return False
        if keys[k] not in ("number", "integer"):
            return True
        try:
            return float(v) == float(v)
        except (TypeError, ValueError):
            return False
    has = {**from_project(project, held), **{k: held[p["of"]] for k, p in params.items() if p["of"] in held}}      # by the quantity, where a name stands for several
    out = {k: v for k, v in has.items() if k in keys and k not in NOT_TAKEN.get(tool_key, ()) and (not params[k]["of"] or params[k]["of"] in held) and fits(k, v)}
    if tool_key in ("collector_network", "grid_connection"):
        out.pop("generation", None)                # they take the project's own output by themselves, before the electrical loss (energy/spread.py)
    if "generation" in out and tool_key in WHOLE_YEAR and not _whole_year(project):
        out.pop("generation")                      # only the measured months: these tools need every hour of a year, or take the project's own load instead
    if tool_key == "mast_position" and (project.folder / "terrain" / "grid.npz").is_file():
        out["terrain"] = "project"                 # the terrain its energy rests on: the uncertainty then is the one the energy step would give
    out.update({k: v for k, v in _of_the_layout(project, tool_key).items() if k in keys})
    out.update({k: v for k, v in terms.of(project).items() if k in terms.of_tool(tool_key) and k in keys and not (k in terms.FILES and not Path(v).is_file())})
    return out


# numbers of the layout: a run of before the marks were kept took them from the project
OF_THE_LAYOUT = ("hub_m", "rotor_m", "farm_mw", "rated_mw", "capacity_mw", "turbine")


def again(project, tool_key: str) -> dict:
    """The inputs of a tool's run in this project, to run it once more: what the project gave it as it stands now, a file that another run made
    from the run that counts now, the files of the user's own where they are now. What was typed for this run stays. An input that this version
    does not know, or a file that is gone, is left out."""
    from . import carried, land, places, toolbox  # noqa: PLC0415
    now = standing.now(project)
    got = now.run_of(tool_key)
    if not got:
        raise WorkflowError(f"“{toolbox.title(tool_key)}” has not run in this project.")
    rec, given = got[1], _from_the_project(project, tool_key)
    kinds, out = {p["key"]: p["kind"] for t in toolbox.listing() if t["key"] == tool_key for p in t["params"]}, {}
    marks = rec.get(standing.KEPT_AS)
    for k, v in (rec.get("inputs") or {}).items():
        if k not in kinds or v in (None, ""):
            continue
        made = ((marks or {}).get("runs") or {}).get(k) or (standing._in_tools(project, v) if kinds[k] == "file" else None)      # noqa: SLF001
        if k == "project":
            v = str(project.folder)
        elif k in given and (k in (marks.get("given") or {}) if marks else kinds[k] in ("file", "folder") and standing.home_file(project, v) or k in OF_THE_LAYOUT):
            v = given[k]
        elif made and k != "turbines":
            tool, rest = (made["tool"], made["file"]) if isinstance(made, dict) else (made[0], made[2])
            by = now.run_of(tool, True)
            if tool_key in carried.MADE and by and carried.no_road_in(by[0]):        # its lengths would price the roads too low
                continue
            v = str(by[0] / rest) if by and (by[0] / rest).is_file() else str(v) if Path(str(v)).is_file() else ""
        elif kinds[k] in ("file", "folder"):
            v = str(v) if Path(str(v)).exists() else str(places.look(project, str(v)) or "")
        if v != "":
            out[k] = v
    if tool_key in carried.MADE and "project" in out and not any(out.get(k) for k in carried.LENGTHS_IN):          # the roads and cables have been laid out since
        out.update(carried.made(project, tool_key)[0])
    new = [k for k in standing.KEPT_CLEAR if k in kinds and k in given and k not in out and (marks is None or k in (marks.get("given") or {}))]
    out.update({k: given[k] for k in new})                                                               # where nothing may stand or run: the project has had it since
    if out.get("parcels") and "terms" in kinds and "terms" not in (rec.get("inputs") or {}):             # a version that did not ask for the agreements: those that the same parcels came with
        one = next((q for q in land.given(project) if standing.file_mark(q["path"]) == standing.file_mark(out["parcels"])), None)
        out.update({k: str(one[q]) for k, q in (("terms", "terms"), ("status_words", "words")) if one and one[q] and k in kinds})
    out.update({k: given[k] for k in terms.of_tool(tool_key) if k in given and k in kinds})             # its costs stand for the project on all of the project's terms
    if marks is None or "turbines" in (marks.get("given") or {}):
        if kinds.get("turbines") == "file" and "turbines" in out and "turbines" in given:
            out["turbines"] = given["turbines"]
    return out


def carried_over(project, tool_key: str, own: dict | None = None) -> tuple:
    """({input: value}, {input: from which run}) of what earlier runs in the project were given or found (carried.py)."""
    from . import carried  # noqa: PLC0415
    try:
        return carried.of(project, tool_key, [k for k in _from_the_project(project, tool_key) if terms.is_set(project, k) or k not in terms.of_tool(tool_key)] if own is None else own)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):       # a run record of another version, or cut off: the form opens without it
        return {}, {}


def whence(project, tool_key: str) -> dict:
    """{input: where a form's value is from}, for what the project's own settings and earlier runs gave."""
    own = _from_the_project(project, tool_key)
    return {**{k: "As set in Project economics" for k in terms.of_tool(tool_key) if k in own and terms.is_set(project, k)}, **carried_over(project, tool_key)[1]}


def _of_the_layout(project, tool_key: str) -> dict:
    """The size of the farm, its turbine and the references of the long-term step, for the tools that ask for them by a name of their own."""
    lay = project.result("layout") or {}
    t = lay.get("turbine") or {}
    out = {}
    if tool_key == "grid_connection" and lay.get("capacity_mw"):
        out["farm_mw"] = round(float(lay["capacity_mw"]), 3)
        cab = standing.now(project).run_of("collector_network", True)      # what is lost, and made, in the cables before the substation
        if cab and not cab[2]:
            from .energy import record  # noqa: PLC0415
            net = (record.data_of(cab[0]).get("layouts") or {}).get(record.LAYOUT) or {}
            out.update({"collector_loss_pct": net.get("loss_year_pct"), "collector_mvar": net.get("charging_mvar")})
    if tool_key == "design_chain" and project.s["layout"].get("electrical") == "calculated":
        out["losses"] = "as this design gives"
    if tool_key in ("turbine_operation", "turbine_density", "turbine_suitability") and str(project.s["layout"].get("turbine") or "").endswith("]"):
        out["turbine"] = project.s["layout"]["turbine"]
    if tool_key == "mcp_compare":                          # the references of the project's own long-term step
        refs = [q for q in (_file(project, (project.s.get("longterm") or {}).get(k)) for k in ("second_file", "daily_file")) if q]
        out.update({f"reference_{i + 1}": q for i, q in enumerate(refs)})
    if tool_key == "wake_compare" and lay.get("wake_model") == "jensen075":      # the form opens with this one as the second: another then
        out["second"] = "niayifar"
    return {k: v for k, v in out.items() if v not in (None, "")}


def not_filled(project, tool_key: str) -> dict:
    """{input: why the project cannot fill it}, for an input that a tool cannot do without and that the project could have."""
    lay = project.result("layout")
    from . import carried  # noqa: PLC0415
    if why := carried.not_whole(project, tool_key):
        return {"quantities": why}
    if tool_key not in WHOLE_YEAR or tool_key in ("collector_network", "grid_connection") or not lay or _whole_year(project):
        return {}
    gone = (lay.get("hourly") or {}).get("missing_months") or []
    return {"generation": f"The mast has no hour in {' and '.join(gone) if len(gone) < 3 else str(len(gone)) + ' calendar months'}, so this layout has no year of hours. Have it filled from the long-term reference under Layout and energy, Hour by hour."
            if gone else "This layout has no year of hours. Layout and energy says why, under Hour by hour."}


def from_project(project, held: dict | None = None) -> dict:
    """What the project has for the tools: its folder, turbines, homes, hourly output, time series, boundary, position
    and settings, by the names the tools use for their inputs. held: what definitions.known gives, where it is at hand."""
    s, f = project.s, project.folder
    lay, d = project.result("layout"), project.result("data")
    found = {"project": str(f), "name": s.get("name")}
    if lay and (f / "layout" / "turbines.csv").is_file():
        found["turbines"] = str(f / "layout" / "turbines.csv")
    homes = _file(project, s["layout"].get("receptors_file")) or _file(project, s["layout"].get("buildings_file"))
    if homes:
        found["homes"] = homes
    found["boundary"] = _file(project, s["layout"].get("boundary_file"))
    found["baseline"] = _file(project, s["layout"].get("baseline_file"))
    from . import register  # noqa: PLC0415
    book = register.file_now(project)
    found["restrictions"] = str(book) if book else None
    for key, tool in (("wildlife_run", "wildlife_stops"), ("flicker_run", "flicker_schedule"), ("noise_run", "noise_receptors")):
        rec = latest_tool_run(project, tool)                     # its record, in the project's folder wherever that stands now
        p = f / "tools" / re.split(r"[\\/]", str(rec["folder"]).rstrip("\\/"))[-1] / "run.json" if rec and rec.get("folder") else None
        found[key] = str(p) if p is not None and p.is_file() else None
    found.update(definitions.by_name(definitions.known(project) if held is None else held))
    found["atlas_dir"] = _file(project, (s.get("map") or {}).get("gwa_dir")) or _file(project, (s.get("data") or {}).get("atlas_dir"))
    if s.get("data", {}).get("other_heights") is False:            # switched off in the project: off in its tools too
        found["other_heights"] = False
    if s.get("data", {}).get("folder"):
        found["data"] = _file(project, s["data"]["folder"])
    records = checked.find(f / d["run_dir"]) if d and d.get("run_dir") else None
    if records:
        found["timeseries"] = str(records)
    h = (lay or {}).get("hourly") or {}
    found["generation"] = _file(project, h.get("typical_csv")) or _file(project, h.get("measured_csv"))
    return {k: v for k, v in found.items() if v not in (None, "")}


def main(argv, say=print) -> int:
    """bohemian-wind workflows [FOLDER]: the workflows, or the guide of a project's workflow."""
    if not argv:
        for w in listing():
            say(f"{w['key']:<8} {w['title']}: " + " · ".join(dict.fromkeys(modules.get(i["module"])["title"] for i in w["items"]))
                + (f"  [report: {w['report']['title']}]" if w["items"] else "what you tick, from any of the twelve modules"))
        return 0
    from .project import Project, ProjectError  # noqa: PLC0415
    try:
        g = guide(Project.open(argv[0]))
    except (ProjectError, WorkflowError) as e:
        say(f"ERROR: {e}")
        return 2
    say(f"{g['title']}: {g['progress']['up_to_date']} of {g['progress']['total']} calculations up to date")
    rows, ws = {i["key"]: i for i in g["items"]}, None
    for m in g["modules"]:
        if m["workspace"] != ws:
            ws = m["workspace"]
            say(ws)
        say(f"  {m['title']}: {m['question']}")
        for it in (rows[k] for k in m["items"]):
            say(f"    {it['title']}: {said(it)}")
    say("Run workflow would run: " + (", ".join(ITEMS[c][0] for c in g["todo"]) or "nothing, all up to date"))
    return 0
