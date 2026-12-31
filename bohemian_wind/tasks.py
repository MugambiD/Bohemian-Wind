"""The sixteen tasks: what a developer comes to do, and the shortest way into the program for each.

A task is a door and no step: each opens by itself, in any order. The twelve modules (modules.py) stay underneath, and every calculation,
screen and tool of the program is reached from exactly one task, at one of three levels:

    guided       what most users need first: the inputs that matter, and a starting method that runs on any computer
    advanced     methods, the choice of models, further settings and sensitivity
    expert       what stands only in the toolbox: checks of the models and of the data

A level hides nothing: the toolbox holds every tool and every model, free to everybody. This is the one list of the tasks, read by the screens,
the command line (`bohemian-wind tasks`) and the assistant.

[COMPLIANCE] Every result is a screening estimate: not an accredited or bankable assessment, and not for financing decisions.
"""
from __future__ import annotations

import json

from . import modules

LEVELS = ("guided", "advanced", "expert")
LEVEL_NAMES = {"guided": "Guided", "advanced": "Advanced", "expert": "Expert toolbox"}
LEVEL_WORDS = {"guided": "The inputs that matter, the assumptions by name, and a result that can be understood.",
               "advanced": "The methods, the choice of models, every setting, and what moves the result.",
               "expert": "Every tool and every model of the program, to search and to run on its own."}

# key, title, short name, workspace, items by level, and how the task starts: the item it opens with in a project, the one without a project, and why
TASKS = (
    {"key": "site", "title": "Assess a potential site", "short": "Assess a site", "workspace": "Explore",
     "guided": ("tool:site_check", "tool:wind_climate"), "advanced": ("tool:compare_sites",), "expert": (),
     "first": "tool:site_check", "why": "It needs the outline of a place and nothing else, and says at once what is not known."},
    {"key": "land", "title": "Manage land parcels and land availability", "short": "Land and parcels", "workspace": "Explore",
     "guided": ("land", "tool:parcels"), "advanced": ("tool:signed_land", "tool:owner_change"), "expert": (),
     "first": "land", "alone": "tool:parcels", "why": "The boundary and the distances kept decide how much land is left, whoever owns it."},
    {"key": "baseline", "title": "Establish the environmental and social baseline and restrictions", "short": "Baseline and restrictions", "workspace": "Explore",
     "guided": ("baseline", "tool:baseline_assessment", "tool:restrictions_register"), "advanced": ("tool:baseline_compare",), "expert": ("tool:screening_profiles",),
     "first": "baseline", "alone": "tool:baseline_assessment", "why": "It begins at a desk, from open data, and names what somebody has to look at on the ground."},
    {"key": "campaign", "title": "Plan a wind measurement campaign", "short": "Measurement campaign", "workspace": "Measure",
     "guided": ("tool:mast_position",), "advanced": (), "expert": (),
     "first": "tool:mast_position", "why": "It compares places for the mast by how well each stands for the turbines."},
    {"key": "mast", "title": "Import and analyse measurement data", "short": "Measurement data", "workspace": "Measure",
     "guided": ("data", "tool:mast", "tool:wind_profiles"), "advanced": ("tool:gap_filling",), "expert": ("tool:data_rights",),
     "first": "data", "alone": "tool:mast", "why": "It reads the logger files as they are, and marks what cannot be trusted before a mean is taken."},
    {"key": "quality", "title": "Assess data quality and sensor performance", "short": "Data quality", "workspace": "Measure",
     "guided": ("tool:sensor_health",), "advanced": ("tool:sensor_uncertainty", "tool:instrument_watch"), "expert": ("tool:instrument_diagnostics",),
     "first": "tool:sensor_health", "why": "It sets the instruments of the mast against one another, and needs no other data."},
    {"key": "longterm", "title": "Establish the long-term wind climate", "short": "Long-term wind", "workspace": "Measure",
     "guided": ("longterm",), "advanced": ("tool:mcp_compare",), "expert": (),
     "first": "longterm", "alone": "tool:mcp_compare", "why": "The monthly index is simple and needs one reference series. At twenty public masts no finer method was found to be better."},
    {"key": "wind", "title": "Model the wind resource and generate wind maps", "short": "Wind maps", "workspace": "Design",
     "guided": ("map", "tool:land_cover", "tool:map_confidence"), "advanced": ("compare", "tool:model_lineup", "tool:several_masts", "tool:map_correction", "tool:flow_compare"),
     "expert": ("tool:mast_cross_check", "tool:cfd_cell_check", "tool:cfd_solvers"),
     "first": "map", "alone": "tool:land_cover", "why": "The program's own linear model runs in seconds on any computer. Over steep ground set another model beside it."},
    {"key": "turbines", "title": "Select and compare turbines", "short": "Turbines", "workspace": "Design",
     "guided": ("tool:turbine_library", "tool:turbine_compare"), "advanced": ("tool:turbine_import", "tool:turbine_density", "tool:turbine_suitability"), "expert": ("tool:energy_methods",),
     "first": "tool:turbine_compare", "why": "It shows what each turbine makes of the wind of this very site."},
    {"key": "layout", "title": "Design and optimise a wind farm layout", "short": "Layout", "workspace": "Design",
     "guided": ("layout", "scenarios", "tool:layout_search"), "advanced": ("tool:turbine_count", "tool:turbine_worth", "tool:layout_quiet_modes"), "expert": (),
     "first": "layout", "alone": "tool:layout_search", "why": "It places turbines where the wind is best and the rules allow it. Your own positions can be read in, and any turbine moved on the map."},
    {"key": "impacts", "title": "Assess environmental and social impacts", "short": "Noise, flicker, views", "workspace": "Design",
     "guided": ("environment", "tool:noise", "tool:flicker", "tool:visibility"), "advanced": ("tool:noise_bands", "tool:noise_receptors", "tool:flicker_schedule", "tool:wildlife_stops", "tool:stops_one_clock"),
     "expert": (), "first": "environment", "alone": "tool:noise", "why": "It takes every home at once for noise and shadow flicker, with the general method of ISO 9613-2."},
    {"key": "works", "title": "Design preliminary civil and electrical infrastructure", "short": "Roads and cables", "workspace": "Design",
     "guided": ("tool:design_chain",), "advanced": ("tool:access_roads", "tool:earthworks", "tool:foundations", "tool:civil_quantities", "tool:collector_network", "tool:lengths"), "expert": (),
     "first": "tool:design_chain", "why": "One run lays out roads, foundations, cables and the line, one after the other, and brings them to a cost."},
    {"key": "energy", "title": "Assess energy production, losses and uncertainty", "short": "Energy and losses", "workspace": "Decide",
     "guided": ("tool:loss_budget", "tool:uncertainty_budget", "tool:production_tables"), "advanced": ("tool:wake_study", "tool:wake_compare", "tool:turbine_operation"), "expert": (),
     "first": "tool:loss_budget", "why": "The energy comes from Layout and energy. This takes it apart, loss by loss."},
    {"key": "costs", "title": "Assess project costs and economics", "short": "Costs", "workspace": "Decide",
     "guided": ("costs", "tool:cost_table", "tool:cash_flow"), "advanced": ("tool:economics_study", "tool:project_economics"), "expert": (),
     "first": "costs", "alone": "tool:project_economics", "why": "The return, the life and the tariff are settings of the project, and every cost tool reads them there."},
    {"key": "options", "title": "Compare alternatives, including grid, demand and storage options", "short": "Alternatives and grid", "workspace": "Decide",
     "guided": ("tool:scenarios", "tool:compare_projects", "tool:grid_connection", "tool:generation_vs_demand"), "advanced": ("tool:storage", "tool:hybrid_connection", "tool:line_rating"), "expert": (),
     "first": "tool:scenarios", "alone": "tool:grid_connection", "why": "It sets the layouts you kept beside one another: energy, land and homes, with no score."},
    {"key": "reports", "title": "Prepare reports, stage reviews and decision records", "short": "Reports and reviews", "workspace": "Decide",
     "guided": ("still_open", "reports", "tool:project_report", "tool:decision_record"), "advanced": (), "expert": ("tool:repeat_run",),
     "first": "reports", "alone": "tool:project_report", "why": "It lists every report this project can have, with what is still open in each."},
)
KEYS = tuple(t["key"] for t in TASKS)
EVERYWHERE = ("sitemap",)                # the map of the site belongs to every task
# What somebody can do from the first page, without a project and without another step before it: key, what it is called there, the task, a line,
# and how it starts. A tool opens at once on files of its own. The other two need the wind and the terrain, which a project keeps: the program
# makes a small one by itself (begin), runs what the job needs in it, and everything can go on from there.
JOBS = (("mast", "Analyse a met mast", "mast", "Logger files or a table in, checked records and the wind out.", {"opens": "tool:mast"}),
        ("noise", "Calculate noise", "impacts", "Turbines and homes in, the level at every home out.", {"opens": "tool:noise"}),
        ("windmap", "Make a wind map", "wind", "A measured wind in, the wind across the terrain out.", {"runs": ("data", "map"), "shows": "map"}),
        ("existing", "Assess an existing layout", "layout", "Turbine positions and a wind in, wakes and yearly energy out.", {"runs": ("data", "map", "layout"), "shows": "layout"}))
WINDS = {"mast": "A met mast (logger files)", "table": "A table of sectors", "atlas": "Global Wind Atlas files"}


class TaskError(ValueError):
    """An unknown task; the message says which exist."""


def get(key: str) -> dict:
    for t in TASKS:
        if t["key"] == key:
            return t
    raise TaskError(f"Unknown task {key!r}. The tasks are: {', '.join(KEYS)}.")


def items(task: dict, upto: str = "expert") -> list:
    """[(item, level)] of a task, from the first level up to this one."""
    return [(i, lv) for lv in LEVELS[:LEVELS.index(upto) + 1] for i in task[lv]]


def of(item: str) -> str | None:
    """The task a calculation, a screen or a tool ("tool:<key>") is reached from."""
    return next((t["key"] for t in TASKS if any(item == i for i, _ in items(t))), None)


def level_of(item: str) -> str | None:
    return next((lv for t in TASKS for i, lv in items(t) if i == item), None)


def listing() -> list:
    """The sixteen tasks with everything in them, for the screens, the command line and the assistant."""
    from . import toolbox  # noqa: PLC0415
    tools = {t["key"]: t for t in toolbox.listing()}
    return [{"key": t["key"], "number": n, "title": t["title"], "short": t["short"], "workspace": t["workspace"], "first": t["first"], "alone": t.get("alone", t["first"]), "why": t["why"],
             "modules": list(dict.fromkeys(m for i, _ in items(t) if (m := modules.of(i)))),
             "items": [{**modules._item(i, tools), "level": lv, "module": modules.of(i)} for i, lv in items(t)]} for n, t in enumerate(TASKS, 1)]      # noqa: SLF001


def jobs() -> list:
    return [{"key": k, "title": t, "task": of_, "text": x, **{a: list(b) if isinstance(b, tuple) else b for a, b in how.items()}} for k, t, of_, x, how in JOBS]


def begin(home, key: str, given: dict) -> tuple:
    """A small project for one job of the first page, with all that the job needs set: (project, what to run, the page to open). home: the folder
    for projects. What is missing or cannot be read is said before anything is made, and a project that could not be set up is not left behind."""
    import shutil  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from .folders import safe_name  # noqa: PLC0415
    from .project import Project, ProjectError  # noqa: PLC0415
    job = next((j for j in jobs() if j["key"] == key and j.get("runs")), None)
    if job is None:
        raise TaskError(f"No job of the first page is called {key!r}.")
    v = {k: str(x).strip() for k, x in given.items() if x is not None}
    wind = v.get("wind") or "mast"
    if wind not in WINDS:
        raise TaskError(f"The wind comes from one of these: {', '.join(WINDS)}.")
    field, what = {"mast": ("folder", "the logger files of the mast: a folder, or one file"), "table": ("table_file", "the table of sectors"), "atlas": ("atlas_dir", "the folder with the Global Wind Atlas files")}[wind]
    source = v.get("source") or ""
    if not source:
        raise TaskError(f"Choose {what}.")
    if not Path(source).expanduser().exists():
        raise TaskError(f"There is nothing at {source}. Choose {what}.")
    if wind != "mast" and not (v.get("lat") and v.get("lon")):
        raise TaskError("Give the latitude and the longitude of the place: a table or an atlas file does not say which place is meant.")
    if key == "existing" and not v.get("positions"):
        raise TaskError("Choose the file with the turbine positions.")
    name = v.get("name") or _day_name(key)
    n, folder = 1, Path(home) / safe_name(name)
    while folder.exists():
        n += 1
        folder = Path(home) / safe_name(f"{name} {n}")
    p = Project.create(folder, name if n == 1 else f"{name} {n}", v.get("lat") or None, v.get("lon") or None)
    try:
        p.update("data", {"source": wind, field: source, **({"atlas_height_m": float(v["height_m"])} if wind == "atlas" and v.get("height_m") else {})})
        if key == "existing":
            p.attach("positions", v["positions"])
            size = {k: float(v[k]) for k in ("rated_kw", "rotor_m", "hub_m") if v.get(k)}
            p.update("layout", {**({"turbine": v["turbine"]} if v.get("turbine") else {}), **size})
            if size.get("hub_m"):
                p.update("map", {"height_m": size["hub_m"]})
    except (ProjectError, ValueError, OSError):
        shutil.rmtree(folder, ignore_errors=True)
        raise
    return p, job["runs"], job["shows"]


def _day_name(key: str) -> str:
    from datetime import date  # noqa: PLC0415
    d = date.today()
    return ("Wind map" if key == "windmap" else "Existing layout") + f", {d.day} {d:%B %Y}"


def fact(project, key: str) -> str:
    """The one figure a task has to show for the open project, in a few words, or nothing."""
    of_module = {"land": "land", "wind": "flow", "layout": "turbines", "impacts": "environment", "costs": "economics"}.get(key)
    if of_module:
        return modules.fact(project, of_module)
    d, lt, lay = project.result("data"), project.result("longterm"), project.result("layout")
    if key == "mast" and d:
        return f"{d['mean_ws']:.2f} m/s at {d.get('top_height_m') or d['height_m']:.0f} m" + (", not measured" if d.get("measured") is False else "")
    if key == "longterm" and lt and lt.get("long_term"):
        return f"{lt['long_term']:.2f} m/s at {lt['height_m']:.0f} m"
    if key == "energy" and lay:
        return f"{lay['p50_gwh']:.0f} GWh a year"
    return ""


def states(project) -> dict:
    """{task: {"state", "text", "fact", "line", "ran"}} of the open project: which of its calculations are up to date and which of its tools have
    run. It counts work done; it scores nothing."""
    from . import standing  # noqa: PLC0415
    memo, now, out = {}, standing.now(project), {}
    for t in TASKS:
        got = modules.state_of(project, [i for i, _ in items(t)], memo, now)
        says = fact(project, t["key"])
        if says and t["key"] in ("land", "energy", "costs"):                       # what these say comes out of the layout
            if project.status("layout", memo) != "done":
                got.update(state="stale", text="Out of date")
            elif not got["ran"]:
                got.update(state="done", text="Up to date")
        if t["key"] == "reports" and not got["ran"]:
            made = any((project.folder / d).is_dir() and any((project.folder / d).iterdir()) for d in ("decision", "reports", "permitting"))
            got.update(state="done" if made else "ready" if project.result("data") else "none", text="Reports in the project" if made else "Can be written" if project.result("data") else "Not started")
        out[t["key"]] = {**got, "fact": says, "line": got["text"] if not says else f"Out of date: {says}" if got["text"] == "Out of date" else f"{says} · {got['text']}" if got["state"] == "stale" else says}
    return out


def main(argv, say=print) -> int:
    """bohemian-wind tasks [FOLDER]: the sixteen tasks and what is in each, or where a project stands in them."""
    from . import APP_NOTICE  # noqa: PLC0415
    folder = next((a for a in argv if not a.startswith("-")), None)
    rows, st = listing(), {}
    if folder:
        from .project import Project, ProjectError  # noqa: PLC0415
        try:
            st = states(Project.open(folder))
        except ProjectError as e:
            say(str(e))
            return 2
    if "--json" in argv:
        say(json.dumps({"tasks": [{**r, **({"project": st[r["key"]]} if st else {})} for r in rows], "levels": LEVEL_WORDS, "notice": APP_NOTICE}, indent=1, ensure_ascii=False))
        return 0
    ws = None
    for r in rows:
        if r["workspace"] != ws:
            ws = r["workspace"]
            say(("" if ws == "Explore" else "\n") + ws)
        say(f"  {r['number']:>2}. {r['title']}" + (f"  [{st[r['key']]['text']}]" if st else ""))
        for lv in LEVELS:
            named = [i["title"] for i in r["items"] if i["level"] == lv]
            if named:
                say(f"      {LEVEL_NAMES[lv]}: " + " · ".join(named))
    say("\nEach task opens on its own, in any order. Every tool is free, at every level.\n" + APP_NOTICE)
    return 0
