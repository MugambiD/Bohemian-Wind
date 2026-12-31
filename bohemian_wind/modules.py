"""The twelve modules: what Bohemian Wind covers, from a first look at a place to the hand-over of a project.

Four workspaces hold twelve modules. A module is a question a developer has, with everything in the program that
helps to answer it: calculations of the project, screens, tools that run on their own, and the reports it can give.
It is not a step: no module has to come before another, and each opens on its own. One list, read by the screens (the
menus, the project panel, the home screen, the overview and each module's page), the command line
(`bohemian-wind modules`) and the assistant interface.

Every calculation, screen, tool and report of the program belongs to exactly one module (a test holds this).

[COMPLIANCE] Every result is a screening estimate: not an accredited or bankable assessment, and not for financing
decisions. No module gives an overall score for a site.
"""
from __future__ import annotations

import json

from .reporting import REPORTS

# "calc": a calculation of the project. "screen": a screen of the project. "tool": a tool that also runs on its own.
CALCS = ("data", "longterm", "map", "layout", "environment")
SCREENS = {"sitemap": ("Site map", "Terrain, wind, boundary, zones, homes and turbines on one map you can work on. No connection needed."),
           "land": ("Land rules of this project", "The boundary, the zones and homes kept clear, the buffers, and the land each rule takes."),
           "baseline": ("Baseline assessment: what is there, and what it rules out",
                        "Homes, roads, lines, water and protected places from open data, a file or the map: the land each takes, what is not known, and the distances somebody has stated."),
           "compare": ("Model comparison", "Every wind map and wake model that can run here, side by side. Nothing is ranked."),
           "scenarios": ("Scenarios", "Layouts kept with their results: change one, compare, and go back without running it again."),
           "costs": ("Costs of this project", "Your own costs, for a cost of energy beside every layout."),
           "still_open": ("What is still open", "The points no calculation has settled, and the next thing to look into."),
           "reports": ("Reports", "Every report the project can have, with its open points and one button to create it.")}

# Environmental and social screening in its seven parts: key, title, the calculations and tools reached from each. The parts are no steps.
# This is the one list of them: the module page, the page itself, the Word record and the guide take it from here
ENVIRONMENT_PARTS = (
    ("there", "Baseline studies: what is there", ("baseline", "tool:baseline_assessment")),
    ("ask", "Whom to ask, and what to study", ()),
    ("studies", "Studies", ("environment", "tool:noise", "tool:noise_bands", "tool:flicker", "tool:visibility")),
    ("rules", "Environmental studies: what they rule out", ("tool:restrictions_register",)),
    ("layout", "The layout against them", ()),
    ("stops", "Stops and quiet modes", ("tool:noise_receptors", "tool:flicker_schedule", "tool:wildlife_stops", "tool:stops_one_clock")),
    ("standards", "Standards, conditions and promises", ()),
)

# What each part holds, in a line under its name
ENVIRONMENT_WORDS = {
    "there": "What stands, runs, flows and is protected here: first from a desk, then checked on the ground, with the distance kept from each.",
    "ask": "Where no distance is known, the program proposes none: it names whom to ask, what has been published elsewhere, and what to look for in each of fifteen domains.",
    "studies": "The program's own screenings of noise, shadow flicker and views. What a specialist finds comes in as an entry of the register, with its paper.",
    "rules": "Every restriction once, with who set it, how firm it is and on which paper: from an authority, a specialist, a financier, a neighbour, or promised by you.",
    "layout": "Each turbine, road and cable that stands where the baseline or a restriction does not want it, and the land, megawatts and energy that are left.",
    "stops": "The rules that stop or quieten turbines, for wildlife, shadow flicker and noise, on one clock: each step of time is counted once.",
    "standards": "Four published numbers beside the layout, what a reviewer will ask, and every condition and promise with its paper and its end date.",
}

MODULES = (
    {"key": "prospecting", "title": "Wind site prospecting", "short": "Site prospecting", "workspace": "Explore",
     "question": "Is this place worth a closer look?",
     "items": ("sitemap", "tool:site_check", "tool:compare_sites", "tool:wind_climate"), "reports": ("site_check",),
     "outside": "No single score for a site: wind, land, grid and what is unknown are shown apart."},
    {"key": "land", "title": "Land and constraints", "short": "Land and constraints", "workspace": "Explore",
     "question": "Where can turbines stand, and whose land is it?",
     "items": ("land", "tool:parcels", "tool:owner_change", "tool:signed_land", "tool:baseline_compare", "tool:scenarios", "tool:screening_profiles"), "reports": (),
     "outside": "Legal title and land agreements. The rights in a parcel file are your record, not a title search."},
    {"key": "campaign", "title": "Measurement campaign design", "short": "Campaign design", "workspace": "Measure",
     "question": "Where should the mast go, and what must it carry?",
     "items": ("tool:mast_position",), "reports": (),
     "outside": "The mast's structural design and the installation itself."},
    {"key": "measurement", "title": "Measurement analysis and monitoring", "short": "Measurement analysis", "workspace": "Measure",
     "question": "What did the mast really record, and is it typical?",
     "items": ("data", "longterm", "tool:mast", "tool:instrument_diagnostics", "tool:sensor_health", "tool:instrument_watch", "tool:gap_filling", "tool:sensor_uncertainty", "tool:wind_profiles",
               "tool:data_rights", "tool:mcp_compare"), "reports": ("wind_resource", "measurements"),
     "outside": "Calibration of the instruments."},
    {"key": "flow", "title": "Wind flow modelling", "short": "Wind flow", "workspace": "Design",
     "question": "How does the wind change across the site?",
     "items": ("map", "compare", "tool:model_lineup", "tool:flow_compare", "tool:mast_cross_check", "tool:several_masts", "tool:land_cover", "tool:cfd_cell_check", "tool:cfd_solvers", "tool:map_confidence", "tool:map_correction"), "reports": ("flow",),
     "outside": "An independent flow study, which steep ground needs."},
    {"key": "turbines", "title": "Micrositing and energy", "short": "Micrositing and energy", "workspace": "Design",
     "question": "How many turbines, where, and how much energy?",
     "items": ("layout", "scenarios", "tool:layout_search", "tool:turbine_count", "tool:turbine_worth", "tool:layout_quiet_modes",
               "tool:turbine_library", "tool:turbine_import", "tool:turbine_compare", "tool:turbine_density", "tool:turbine_operation", "tool:turbine_suitability",
               "tool:wake_compare", "tool:wake_study", "tool:loss_budget", "tool:uncertainty_budget", "tool:production_tables", "tool:energy_methods"), "reports": ("layout_energy", "scenarios"),
     "outside": "Loads and the maker's own site suitability check. No maker's curve comes with the program: you bring in your own."},
    {"key": "environment", "title": "Environmental and social screening", "short": "Environment and homes", "workspace": "Design",
     "question": "What is there, what does it rule out, and who says so?",
     "items": tuple(i for _, _, items in ENVIRONMENT_PARTS for i in items), "reports": ("site_baseline", "restrictions_record", "environment"),
     "outside": "The environmental and social studies a permit asks for."},
    {"key": "infrastructure", "title": "Preliminary civil and electrical works", "short": "Roads and cables", "workspace": "Design",
     "question": "How much road, cable and line would it take?",
     "items": ("tool:design_chain", "tool:lengths", "tool:access_roads", "tool:earthworks", "tool:foundations", "tool:civil_quantities", "tool:collector_network"), "reports": (),
     "outside": "Detailed road, foundation and electrical design."},
    {"key": "grid", "title": "Grid, storage and offtake", "short": "Grid, storage, offtake", "workspace": "Decide",
     "question": "Who takes the energy, and when?",
     "items": ("tool:generation_vs_demand", "tool:storage", "tool:grid_connection", "tool:line_rating", "tool:hybrid_connection"), "reports": (),
     "outside": "Grid studies: being near a line says nothing about its capacity."},
    {"key": "economics", "title": "Project economics", "short": "Project economics", "workspace": "Decide",
     "question": "At what tariff does it break even, on your own costs?",
     "items": ("costs", "tool:project_economics", "tool:cost_table", "tool:cash_flow", "tool:economics_study", "tool:compare_projects"), "reports": ("works_costs",),
     "outside": "A financial model for a lender: tax and a loan come only as an illustration you ask for. Not for financing decisions."},
    {"key": "reviews", "title": "Development stage reviews", "short": "Stage reviews", "workspace": "Decide",
     "question": "What is known, what is open, and what comes next?",
     "items": ("still_open", "tool:decision_record", "tool:project_report"), "reports": ("decision",),
     "outside": "The decision itself, which stays yours."},
    {"key": "reporting", "title": "Reporting and handover", "short": "Reports", "workspace": "Decide",
     "question": "What can I hand to someone else today?",
     "items": ("reports", "tool:repeat_run"), "reports": ("summary", "full"),
     "outside": "An assessment for a lender, which only an independent accredited assessor can give."},
)
KEYS = tuple(m["key"] for m in MODULES)
# tools that do on their own files what a calculation or a screen does inside a project: not listed twice in a project
ALONE = ("tool:mast", "tool:model_lineup", "tool:noise", "tool:flicker", "tool:baseline_assessment")
WORKSPACES = ("Explore", "Measure", "Design", "Decide")
CALC_TITLES = {"data": ("Mast data", "Reads the logger files, flags what cannot be trusted and describes the wind that was measured."),
               "longterm": ("Long-term correction", "Sets the measured months against 20 years, so a windy or a calm campaign is put in proportion."),
               "map": ("Wind map", "Carries the wind from the mast across the terrain around it."),
               "layout": ("Layout and energy", "Places turbines inside the rules and estimates wakes, losses and yearly energy."),
               "environment": ("Noise and shadow flicker", "Screens every home for turbine noise and shadow flicker, against the limits you set.")}
# what a calculation or a screen of the project needs and what it gives, as the tools say it (toolbox/listed.py)
HANDS = {"data": ("Logger files of a mast, or a table of the wind", "Checked records, the mean wind, its rose, shear and turbulence"),
         "longterm": ("Mast data, and a reference: downloaded or your own", "The long-term mean, and how the measured months stand to it"),
         "map": ("Mast data, and the terrain round it", "The wind at hub height over the whole site"),
         "layout": ("A wind map and a turbine; a boundary and homes if you have them", "Positions, wake loss and yearly energy, turbine by turbine"),
         "environment": ("A layout and homes", "Noise and shadow flicker at every home, beside your limits"),
         "sitemap": ("A project", "The site on one map, a boundary drawn by hand, and a first figure for a turbine you move"),
         "baseline": ("The project area; open data, a baseline file, or what you add on the map", "The no-build and no-turbine areas, the land left, what each constraint costs, and what nobody has checked"),
         "compare": ("A wind map; a layout adds energy and wakes", "What each model says of the wind and the energy, turbine by turbine"),
         "scenarios": ("A layout", "Layouts kept with their results, side by side"),
         "still_open": ("A project", "The open points of every topic, and what to look into next"),
         "reports": ("A project with mast data", "Word and PDF files with their open points on the first page")}


# what a mast and the place it stands on need: on the page of the campaign design, and printed by the tool "Where to put the mast"
MAST_CHECKLIST = (
    "Land: written consent of the landholder for the mast, its guy anchors and the access track, for the whole campaign.",
    "Permits: the aviation authority's height clearance and any marking or lighting it asks for; the environmental screening the country requires.",
    "Access: a vehicle can reach the spot with the mast sections in the wet season as well as the dry.",
    "Ground: room for the guy radius on every side, no power line within falling distance, soil the anchors will hold in.",
    "Position: recorded with GPS at the mast foot once it stands, with the ground elevation; photos to all eight compass points.",
    "Instruments: two anemometers at the top height on opposite booms, more at two lower heights well apart, two wind vanes, temperature, pressure and humidity.",
    "Booms: their compass bearings measured and written down; the vane's north mark set and its offset recorded.",
    "Calibration: a certificate for every anemometer, its serial number and its slope and offset entered in the logger.",
    "Logger: clock set to a stated time zone that never changes with the seasons; ten-minute means, standard deviations, maxima and minima.",
    "Power and data: solar panel and battery sized for the cloudiest month; a daily data transfer, and somebody who looks at it.",
    "Security: fence or guard as the place requires; a contact person nearby.",
    "Record: an installation report with all of the above, signed and dated, kept with the data.",
)
# what the page of a module with few tools says beside them: lines of "What: more about it"
CARDS = {"campaign": {"title": "What a mast and its place need", "lines": MAST_CHECKLIST, "note": "A working list of a developer's own. It replaces no standard and no authority's requirement."},
         "reporting": {"title": "The reports there are", "lines": tuple(f"{r[1]}: {r[2]}" for r in REPORTS),
                       "note": "The page Reports says which of them this project can have now, and what is still open in each."}}


class ModuleError(ValueError):
    """An unknown module; the message says which exist."""


def get(key: str) -> dict:
    for m in MODULES:
        if m["key"] == key:
            return m
    raise ModuleError(f"Unknown module {key!r}. The modules are: {', '.join(KEYS)}.")


def of(item: str) -> str | None:
    """The module a calculation, a screen or a tool ("tool:<key>") belongs to."""
    return next((m["key"] for m in MODULES if item in m["items"]), None)


def title(key: str) -> str:
    """What a calculation, a screen or a tool ("tool:<key>") is called on the screens. Never the key itself."""
    if key in CALC_TITLES:
        return CALC_TITLES[key][0]
    if key in SCREENS:
        return SCREENS[key][0]
    if key.startswith("tool:"):
        from . import toolbox  # noqa: PLC0415
        return toolbox.title(key[5:])
    return {"buildings": "Buildings from open data", "desk": "Desk baseline from open data", "pack": "Environmental and permitting evidence"}.get(key, "A calculation")


def _item(key: str, tools: dict) -> dict:
    if key.startswith("tool:"):
        t = tools[key[5:]]
        return {"key": key, "kind": "tool", "title": t["title"], "text": t["summary"], "label": t["label"], "alone": key in ALONE,
                "needs": t["needs"], "gives": t["gives"], "asks": [p["key"] for p in t["params"] if p["required"]]}
    kind, (title, text) = ("calc", CALC_TITLES[key]) if key in CALCS else ("screen", SCREENS[key])
    needs, gives = HANDS.get(key, ("", ""))
    return {"key": key, "kind": kind, "title": title, "text": text, "label": "", "needs": needs, "gives": gives}


def parts() -> list:
    """The seven parts of Environmental and social screening, for the screens: key, title, what it holds, and the items reached from it."""
    return [{"key": k, "title": t, "text": ENVIRONMENT_WORDS[k], "items": list(i)} for k, t, i in ENVIRONMENT_PARTS]


def listing() -> list:
    """The twelve modules with everything in them, for the screens, the command line and the assistant. No tool and no
    calculation library is loaded for it."""
    from . import toolbox  # noqa: PLC0415
    tools = {t["key"]: t for t in toolbox.listing()}
    names = {r[0]: r[1] for r in REPORTS}
    return [{**{k: m[k] for k in ("key", "title", "short", "workspace", "question", "outside")}, "items": [_item(i, tools) for i in m["items"]],
             "reports": [{"key": r, "title": names[r]} for r in m["reports"]], **({"parts": parts()} if m["key"] == "environment" else {}), **({"card": CARDS[m["key"]]} if m["key"] in CARDS else {})} for m in MODULES]


def fact(project, key) -> str:
    """The one figure a module has to show for the open project, in a few words, or nothing."""
    r = project.result
    d, lt, m, lay, env = r("data"), r("longterm"), r("map"), r("layout"), r("environment")
    if key == "land" and lay:
        left = (lay.get("constraints") or {}).get("buildable_km2")
        open_ = (lay.get("constraints") or {}).get("not_known")
        from .environment.baseline import unknown_text  # noqa: PLC0415
        return f"{left:.1f} km² left for turbines" + (f"; {unknown_text(open_)}" if open_ else "") if left is not None else ""
    if key == "measurement" and d:
        if d.get("measured") is False:
            return f"{d['mean_ws']:.2f} m/s at {d['height_m']:.0f} m, not measured"
        return f"{lt['long_term']:.2f} m/s at {lt['height_m']:.0f} m, long term" if lt and lt.get("long_term") else f"{d['mean_ws']:.2f} m/s at {d['top_height_m']:.0f} m"
    if key == "flow" and m:
        return f"{m['min_ws']:.1f} to {m['max_ws']:.1f} m/s at {m['height_m']:.0f} m"
    if key == "turbines" and lay:
        return f"{lay['n_placed']} turbines, {lay['capacity_mw']:.1f} MW"
    if key == "environment" and env:
        return f"Homes over a limit: {env['noise']['over_limit']:,} noise, {env['flicker']['over_limit']:,} flicker"
    if key == "economics" and lay:
        from .economics import record  # noqa: PLC0415
        c = record.figure(project) or {}
        return f"{c['cost_of_energy']:.0f} {c['currency']} per MWh, {c['lengths']}" if "cost_of_energy" in c else ""
    return ""


def state_of(project, items, memo: dict | None = None, now=None) -> dict:
    """Where the open project stands in a set of calculations and tools: {"state", "text", "ran"}. A tool's run counts as much as a calculation:
    each is somebody's figure."""
    from . import standing, workflows  # noqa: PLC0415
    memo, now = {} if memo is None else memo, now or standing.now(project)
    calcs = [i for i in items if i in CALCS and not workflows._skipped(project, i)]      # noqa: SLF001
    st = [project.status(c, memo) for c in calcs]
    ran = {i: got for i in items if i.startswith("tool:") and (got := now.run_of(i[5:]))}
    done, run_ = st.count("done"), [s for s in st if s in ("done", "stale")]
    old = [i for i, got in ran.items() if got[2]]
    if "stale" in st or old:
        state, text = "stale", "Out of date" if "stale" in st or len(old) == len(ran) and not run_ else f"{len(old)} tool run{'' if len(old) == 1 else 's'} out of date"
    elif calcs and done == len(calcs):
        state, text = "done", "Up to date"
    elif run_:
        state, text = "part", f"{done} of {len(calcs)} up to date"
    elif ran:
        state, text = "done", "1 tool run here" if len(ran) == 1 else f"{len(ran)} tools run here"
    elif calcs:
        state, text = ("ready", "Ready to run") if "ready" in st else ("none", "Not started")
    else:
        state, text = "none", "Not used yet"
    return {"state": state, "text": text, "ran": {i[5:]: {"at": rec.get("at"), "headline": rec.get("headline"), "folder": str(folder), "state": "stale" if why else "done", "why": why} for i, (folder, rec, why) in ran.items()}}


def states(project) -> dict:
    """Where the open project stands in each module: how many of its calculations are up to date, and which of its
    tools have been run in the project. It counts work done; it settles nothing and it scores nothing."""
    from . import standing  # noqa: PLC0415
    memo, now, out = {}, standing.now(project), {}
    for m in MODULES:
        got = state_of(project, m["items"], memo, now)
        state, text, ran = got["state"], got["text"], got["ran"]
        says = fact(project, m["key"])
        if says and m["key"] in ("land", "economics"):                  # what both say comes out of the layout run
            if project.status("layout", memo) != "done":
                state, text = "stale", "Out of date"
            elif not ran:
                state, text = "done", "Up to date"
        if m["key"] in ("reviews", "reporting") and not ran:
            made = any((project.folder / d).is_dir() and any((project.folder / d).iterdir()) for d in (("decision",) if m["key"] == "reviews" else ("reports", "permitting")))
            state, text = ("done", "Written before" if m["key"] == "reviews" else "Reports in the project") if made else ("ready" if project.result("data") else "none", "Can be written" if project.result("data") else "Not used yet")
        # one line for the module: what it holds, and whether that is still so
        line = text if not says else f"Out of date: {says}" if text == "Out of date" else f"{says} · {text}" if state == "stale" else says
        out[m["key"]] = {"state": state, "text": text, "fact": says, "line": line, "ran": ran}
    return out


def main(argv, say=print) -> int:
    """bohemian-wind modules [FOLDER]: the twelve modules and what is in each, or where a project stands in them."""
    from . import APP_NOTICE  # noqa: PLC0415
    as_json = "--json" in argv
    folder = next((a for a in argv if not a.startswith("-")), None)
    rows = listing()
    st = {}
    if folder:
        from .project import Project, ProjectError  # noqa: PLC0415
        try:
            st = states(Project.open(folder))
        except ProjectError as e:
            say(str(e))
            return 2
    if as_json:
        say(json.dumps({"modules": [{**r, **({"project": st[r["key"]]} if st else {})} for r in rows], "notice": APP_NOTICE}, indent=1, ensure_ascii=False))
        return 0
    ws = None
    for r in rows:
        if r["workspace"] != ws:
            ws = r["workspace"]
            say(("" if ws == "Explore" else "\n") + ws)
        say(f"  {r['title']}" + (f"  [{st[r['key']]['text']}" + (f": {st[r['key']]['fact']}" if st[r['key']]['fact'] else "") + "]" if st else "") + f"\n      {r['question']}")
        say("      " + " · ".join(i["title"] for i in r["items"]))
    say("\nEach module opens on its own; none has to come before another.\n" + APP_NOTICE)
    return 0
