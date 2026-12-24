"""Workflows by goal: what the user wants to do is the path.

The six tasks of the home screen are the workflows, with the same keys and names: the card a user picks is the
workflow they get. A seventh is the user's own choice of steps. One list, read by the screen, the command line
(`bohemian-wind workflows`, `bohemian-wind run FOLDER --workflow NAME`) and the assistant interface.

A workflow is a list of things to open: a calculation of the project, a screen of the project, or a tool. Every item
opens a screen or a tool that exists. A calculation an item needs that has not run is listed before it. A workflow
ends with an optional report, which is never a step. The choice is kept in the project file; no calculation reads it,
so changing it puts nothing out of date. Every workflow uses the same engines, project files and evidence labels.

[COMPLIANCE] Every result is a developer-prepared screening estimate: not an accredited or bankable assessment, and
not for financing decisions.
"""
from __future__ import annotations

import json
from pathlib import Path

from .reporting import REPORTS

CALCS = ("data", "longterm", "map", "layout", "environment")     # the project's calculations, in order

# key: (title, kind, what it opens, the calculations it needs). kind: "calc" (a calculation of the project),
# "screen" (a screen of the project) or "tool" (a tool of the toolbox, opened with the project's files filled in).
ITEMS = {
    "data": ("Mast data", "calc", "data", ()),
    "longterm": ("Long-term correction", "calc", "longterm", ("data",)),
    "map": ("Wind map", "calc", "map", ("data",)),
    "layout": ("Layout and energy", "calc", "layout", ("map",)),
    "environment": ("Noise and shadow flicker", "calc", "environment", ("layout",)),
    "compare": ("Model comparison", "screen", "compare", ("map",)),
    "scenarios": ("Scenarios", "screen", "scenarios", ("layout",)),
    "tool:site_check": ("Site check from a boundary", "tool", "tool:site_check", ()),
    "tool:wind_climate": ("Wind at a place without a mast", "tool", "tool:wind_climate", ()),
    "tool:mast_position": ("Where to put the mast", "tool", "tool:mast_position", ()),
    "tool:instrument_diagnostics": ("Instrument diagnostics", "tool", "tool:instrument_diagnostics", ("data",)),
    "tool:map_correction": ("Correct a wind map with masts", "tool", "tool:map_correction", ()),
    "tool:lengths": ("Road, cable and grid line lengths", "tool", "tool:lengths", ("layout",)),
    "tool:generation_vs_demand": ("Generation against demand", "tool", "tool:generation_vs_demand", ("layout",)),
    "tool:decision_record": ("Decision record", "tool", "tool:decision_record", ()),
}

# The report each workflow ends with (the Reports screen writes them; a report is never a step)
REPORT_TITLES = {r[0]: r[1] for r in REPORTS}       # the one list of reports, in reporting.py

# (item, optional). The order is the order of work.
WORKFLOWS = (
    {"key": "explore", "title": "Explore a site", "text": "Screen land, slopes and access",
     "items": (("tool:site_check", False), ("tool:wind_climate", False), ("tool:mast_position", True)),
     "report": "site_check", "next": "measure"},
    {"key": "measure", "title": "Analyse wind data", "text": "Import logger data and assess measurement quality",
     "items": (("data", False), ("tool:instrument_diagnostics", True), ("longterm", False)),
     "report": "wind_resource", "next": "farm"},
    {"key": "flow", "title": "Compare wind flow", "text": "Compare wind maps and modelling methods",
     "items": (("data", False), ("longterm", False), ("map", False), ("compare", False), ("tool:map_correction", True)),
     "report": "flow", "next": "farm"},
    {"key": "farm", "title": "Design a wind farm", "text": "Start or open a complete wind project",
     "items": (("data", False), ("longterm", False), ("map", False), ("layout", False), ("environment", False),
               ("scenarios", False)),
     "report": "layout_energy", "next": "compare"},
    {"key": "impact", "title": "Noise and flicker", "text": "Check noise and shadow flicker at every home",
     "items": (("layout", False), ("environment", False), ("scenarios", False)),
     "report": "environment", "next": "compare"},
    {"key": "compare", "title": "Compare scenarios", "text": "Compare layouts by energy, homes, land and cost",
     "items": (("scenarios", False), ("tool:lengths", False), ("tool:generation_vs_demand", False),
               ("tool:decision_record", False)),
     "report": "full", "next": None},
    {"key": "own", "title": "Choose my own steps", "text": "Only the steps you tick, in the program's order",
     "items": (), "report": "full", "next": None},
)
KEYS = tuple(w["key"] for w in WORKFLOWS)
DEFAULT = "farm"           # a project made before workflows opens on this one
JOURNEY = ("explore", "measure", "farm", "compare")       # the full developer's journey, one workflow after another


class WorkflowError(ValueError):
    """An unknown workflow or step; the message says which exist."""


def get(key: str) -> dict:
    for w in WORKFLOWS:
        if w["key"] == key:
            return w
    raise WorkflowError(f"Unknown workflow {key!r}. The workflows are: {', '.join(KEYS)}.")


def _item(key: str, optional: bool = False) -> dict:
    title, kind, opens, needs = ITEMS[key]
    return {"key": key, "title": title, "kind": kind, "opens": opens, "needs": list(needs), "optional": optional}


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
    """The steps ticked for "Choose my own steps", in the program's order (by default the five calculations)."""
    picked = [k for k in project.s.get("workflow_steps") or [] if k in ITEMS]
    return [k for k in ITEMS if k in picked] or list(CALCS)


def items(project, key: str | None = None) -> list:
    key = key or chosen(project)
    w = get(key)
    return [(k, False) for k in own_steps(project)] if key == "own" else list(w["items"])


def choose(project, key: str, steps: list | None = None) -> dict:
    """Keep the project's workflow (and, for "own", its steps). Nothing is run and nothing goes out of date."""
    get(key)
    project.s["workflow"] = key
    if steps is not None:
        bad = [s for s in steps if s not in ITEMS]
        if bad:
            raise WorkflowError(f"Unknown step {bad[0]!r}. The steps are: {', '.join(ITEMS)}.")
        project.s["workflow_steps"] = [k for k in ITEMS if k in steps]
    project.save()
    return guide(project)


# ---------- what has been run ----------

def latest_tool_run(project, tool_key: str) -> dict | None:
    """The newest record of a tool run inside the project folder (tools/<tool>_<time>/run.json). A run on a tool's
    invented data says nothing about the project and is passed over."""
    from .toolbox import is_example  # noqa: PLC0415
    folder = project.folder / "tools"
    if not folder.is_dir():
        return None
    for d in sorted(folder.glob(f"{tool_key}_*"), reverse=True):
        try:
            rec = json.loads((d / "run.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not is_example(rec):
            return rec
    return None


def lineup_state(project) -> str:
    """The model comparison as a calculation: done, stale (the wind map or the layout ran since), ready or blocked."""
    mp, lay = project.result("map"), project.result("layout")
    if not mp:
        return "blocked"
    rec = latest_tool_run(project, "model_lineup")
    if not rec:
        return "ready"
    at = rec.get("at") or ""
    return "stale" if (mp.get("at") or "") > at or (lay and (lay.get("at") or "") > at) or project.stale_reason("map") else "done"


def _skipped(project, calc: str) -> bool:
    """A site without a mast has nothing to correct to the long term: the step is passed over."""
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
    for k, _ in items(project, key):
        title, kind, opens, needs = ITEMS[k]
        if kind == "calc":
            add(k)
        for n in needs:
            add(n)
        lineup = lineup or k == "compare"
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
    rec = latest_tool_run(project, tool_key)
    return {"status": "done" if rec else "ready", "ran_at": (rec or {}).get("at")}


def guide(project, key: str | None = None) -> dict:
    """The guided workflow as the screen shows it: each item with where it stands, a calculation it needs listed before
    it when it has not run, what "Run workflow" would run, the report it ends with and the workflow after it."""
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
        return _tool_state(project, k[5:])

    def put(k, optional=False, first=False):
        if k in listed:
            return
        title, kind, opens, needs = ITEMS[k]
        pre = _needs_all(k) if kind == "calc" else set()
        for n in needs:
            pre |= _needs_all(n) | {n}
        for m in CALCS:                    # a calculation it needs that has not run comes first, in order
            if m in pre and m not in listed and project.status(m, memo) != "done" and not _skipped(project, m):
                put(m, first=True)
        listed.add(k)
        rows.append(dict(_item(k, optional), **state_of(k), first=first))
    for k, o in items(project, key):
        put(k, o)
    prog = progress(project, key)
    return {"key": key, "title": w["title"], "text": w["text"], "items": rows, "todo": todo(project, key),
            "progress": prog, "report": {"key": w["report"], "title": REPORT_TITLES[w["report"]]},
            "next": None if not w["next"] else {"key": w["next"], "title": get(w["next"])["title"]},
            "own_steps": own_steps(project) if key == "own" else None}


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


def prefill(project, tool_key: str) -> dict:
    """The inputs a tool can take from the project. Only what exists is given; the user can change any of it before
    running the tool."""
    from . import toolbox  # noqa: PLC0415
    keys = {p["key"] for t in toolbox.listing() if t["key"] == tool_key for p in t["params"]}
    out = {k: v for k, v in from_project(project).items() if k in keys}
    if tool_key == "mast_position" and (project.folder / "terrain" / "grid.npz").is_file():
        out["terrain"] = "project"                 # the terrain its energy rests on: the uncertainty then is the one the energy step would give
    return out


def from_project(project) -> dict:
    """What the project has for the tools: its folder, turbines, homes, hourly output, time series, boundary, position
    and settings, by the names the tools use for their inputs."""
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
    L, E = s.get("layout") or {}, s.get("environment") or {}
    found.update({"hub_m": L.get("hub_m"), "rotor_m": L.get("rotor_m"), "sound_power_dba": E.get("sound_power_dba"),
                  "limit_dba": E.get("noise_limit_dba"), "limit_hours_year": E.get("flicker_hours_limit"),
                  "limit_min_day": E.get("flicker_minutes_limit")})
    C = L.get("costs") or {}
    found.update({"capex_per_mw": C.get("capex_per_mw"), "opex_per_mw_year": C.get("opex_per_mw_year"), "link_per_m": C.get("link_per_m"),
                  "years": C.get("years"), "return_pct": C.get("discount_pct"), "currency": C.get("currency")})
    if s.get("data", {}).get("folder"):
        found["data"] = _file(project, s["data"]["folder"])
    if d and d.get("run_dir") and (f / d["run_dir"] / "timeseries_by_height.csv").is_file():
        found["timeseries"] = str(f / d["run_dir"] / "timeseries_by_height.csv")
    h = (lay or {}).get("hourly") or {}
    found["generation"] = _file(project, h.get("typical_csv")) or _file(project, h.get("measured_csv"))
    try:
        site = project.site(need_position=False)
        found.update({"lat": site.get("lat"), "lon": site.get("lon")})
    except Exception:  # noqa: BLE001  (a project with no wind yet has no position to give)
        pass
    return {k: v for k, v in found.items() if v not in (None, "")}


def main(argv, say=print) -> int:
    """bohemian-wind workflows [FOLDER]: the workflows, or the guide of a project's workflow."""
    if not argv:
        for w in listing():
            say(f"{w['key']:<8} {w['title']}: " + " · ".join(i["title"] + (" (optional)" if i["optional"] else "") for i in w["items"])
                + (f"  [report: {w['report']['title']}]" if w["items"] else "  [the steps you tick]"))
        return 0
    from .project import Project, ProjectError  # noqa: PLC0415
    try:
        g = guide(Project.open(argv[0]))
    except (ProjectError, WorkflowError) as e:
        say(f"ERROR: {e}")
        return 2
    say(f"{g['title']}: {g['progress']['up_to_date']} of {g['progress']['total']} calculations up to date")
    for it in g["items"]:
        say(f"  {it['title']}{' (optional)' if it['optional'] else ''}{' (needed first)' if it['first'] else ''}: {it['status']}")
    say("Run workflow would run: " + (", ".join(ITEMS[c][0] for c in g["todo"]) or "nothing, all up to date"))
    return 0
