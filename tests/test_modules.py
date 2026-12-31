"""The twelve modules are the frame of the program: one list, read by the screens, the command line and the assistant.
Run: python -m pytest tests/test_modules.py -q"""
import json
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import __main__ as cli  # noqa: E402
from bohemian_wind import demo, mcp, modules, toolbox  # noqa: E402
from bohemian_wind.app import server  # noqa: E402
from bohemian_wind.project import STEPS, Project  # noqa: E402
from bohemian_wind.reporting import REPORTS  # noqa: E402

JS = (Path(server.STATIC) / "app.js").read_text("utf-8")
TASKS_JS = (Path(server.STATIC) / "tasks.js").read_text("utf-8")
CSS = (Path(server.STATIC) / "app.css").read_text("utf-8")
quiet = lambda m: None  # noqa: E731

PLAN = {"Explore": ["Wind site prospecting", "Land and constraints"],
        "Measure": ["Measurement campaign design", "Measurement analysis and monitoring"],
        "Design": ["Wind flow modelling", "Micrositing and energy", "Environmental and social screening", "Preliminary civil and electrical works"],
        "Decide": ["Grid, storage and offtake", "Project economics", "Development stage reviews", "Reporting and handover"]}


def test_the_twelve_modules_stand_in_their_four_workspaces():
    got = {w: [m["title"] for m in modules.MODULES if m["workspace"] == w] for w in modules.WORKSPACES}
    assert got == PLAN and len(modules.KEYS) == len(set(modules.KEYS)) == 12
    for m in modules.listing():
        assert m["question"].endswith("?") and m["outside"].endswith(".") and m["items"], m["key"]      # none is an empty name


def test_every_calculation_screen_tool_and_report_is_in_exactly_one_module():
    n = Counter(i for m in modules.MODULES for i in m["items"])
    expected = set(modules.CALCS) | set(modules.SCREENS) | {f"tool:{t.key}" for t in toolbox.tools()}
    assert set(n) == expected and set(n.values()) == {1}
    r = Counter(x for m in modules.MODULES for x in m["reports"])
    assert set(r) == {x[0] for x in REPORTS} and set(r.values()) == {1}
    assert set(modules.CALCS) == set(STEPS) - {"pack"}
    # a tool says the same workspace in the toolbox and in its module
    for t in toolbox.tools():
        assert modules.get(modules.of(f"tool:{t.key}"))["workspace"] == t.workspace, t.key
    assert modules.of("nothing") is None
    with pytest.raises(modules.ModuleError, match="prospecting"):
        modules.get("nothing")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    return demo.create(tmp_path_factory.mktemp("demo") / "Demo Ridge", today=date(2026, 11, 18))


def test_where_a_project_stands_counts_the_work_and_scores_nothing(project):
    st = modules.states(project)
    assert set(st) == set(modules.KEYS) and st["measurement"]["state"] == "ready" and st["turbines"]["state"] == "none"
    assert all(not v["fact"] for v in st.values())                       # nothing has run, so no module shows a figure
    for s in ("data", "longterm", "map", "layout"):
        project.run(s, log=quiet)
    st = modules.states(project)
    assert st["measurement"]["state"] == st["flow"]["state"] == st["turbines"]["state"] == st["land"]["state"] == "done"
    assert "m/s at" in st["measurement"]["fact"] and "km² left" in st["land"]["fact"] and "MW" in st["turbines"]["fact"]
    assert not st["economics"]["fact"]                                    # no costs given: no price made up
    project.update("layout", {"costs": {"capex_per_mw": 1_400_000}})
    st = modules.states(project)
    assert "per MWh, rough lengths" in st["economics"]["fact"] and st["turbines"]["state"] == st["land"]["state"] == "done"          # a cost moves no turbine
    project.update("layout", {"rules": {"slope_max_pct": 12}})
    st = modules.states(project)
    assert st["turbines"]["state"] == st["land"]["state"] == "stale" and st["flow"]["state"] == "done"
    text = json.dumps(st).lower()
    for word in ("score", "ready to build", "approved", "bankable", "compliant"):
        assert word not in text


def test_the_command_line_and_the_assistant_read_the_same_list(project, capsys):
    assert cli.main(["modules"]) == 0
    out = capsys.readouterr().out
    assert all(t in out for v in PLAN.values() for t in v) and "none has to come before another" in out
    assert cli.main(["modules", str(project.folder), "--json"]) == 0
    d = json.loads(capsys.readouterr().out)
    assert [m["key"] for m in d["modules"]] == list(modules.KEYS) and d["modules"][3]["project"]["fact"]
    assert "list_modules" in {t["name"] for t in mcp.TOOLS}


def test_the_screens_are_built_from_the_list_and_keep_no_second_one(project):
    app = server.App()
    s = app.state()
    assert [m["key"] for m in s["app"]["modules"]] == list(modules.KEYS)
    for k in modules.KEYS:
        assert f"mod:{k}" in server.App.VIEWS
    for f in ("renderRail", "modCard", "modSets", "viewModule", "viewWorkspace"):
        assert f"function {f}(" in JS, f
    # the titles and the questions come from the program, never typed again in the interface
    for m in modules.MODULES:
        assert m["question"] not in JS, m["key"]
    assert "WS_OF" not in JS and "EXPLORER" not in JS                      # the old lists are gone
    assert "Project economics" in [m["title"] for m in s["app"]["modules"]]


def test_the_left_panel_names_the_tasks_and_not_the_old_six_steps():
    rail = JS[JS.index("function renderRail("):]
    rail = rail[:rail.index("\n  function ", 10)]
    assert "WAY.rail()" in rail and "kit.WSS.map(" in TASKS_JS[TASKS_JS.index("const rail = "):TASKS_JS.index("const board = ")]
    from bohemian_wind import tasks
    for t in tasks.TASKS:                                                # their titles and their reasons come from the program
        assert t["title"] not in JS + TASKS_JS and t["why"] not in JS + TASKS_JS, t["key"]
    for old in ("Measurements", "Wind resource", "Homes and impacts"):
        assert old not in rail, old
    assert "Expert toolbox" in TASKS_JS and "All tools" not in re.sub(r"/\*.*?\*/", "", JS, flags=re.S)


def test_land_and_costs_have_their_own_module_and_are_asked_once():
    """The land rules and the costs are set in their modules; the layout's settings link to them."""
    lay = JS[JS.index("    layout() {"):JS.index("    layout_parts() {")]
    assert "mod:land" in lay and "q.land" not in lay and "q.costs" not in lay
    assert "layoutParts().land" in JS and "layoutParts().costs" in JS


def test_the_drawn_maps_are_folded_under_the_live_one():
    for alt in ("Map of mean wind speed around the mast", "Map of the turbine layout over the wind map"):
        i = JS.index(alt)
        assert "drawn(" in JS[i - 260:i], alt
    assert ".modboard" in CSS and ".modgrid" in CSS


def test_every_screen_says_where_it_belongs_and_the_right_panel_does_not_repeat_it():
    bar = TASKS_JS[TASKS_JS.index("const where = t ?"):TASKS_JS.index("const back = ")]
    assert "t.workspace" in bar and "t.short" in bar and "tk-tabs" in bar                      # the bar over every page: the workspace, the task and its pages
    assert "Toolbox</a>" not in JS                                       # the toolbox is the twelve modules now
    side = JS[JS.index("function renderInspector()"):JS.index("// ---------- Ask Bohemian")]
    assert "This screen" not in side and "Where it stands" in side


def test_a_header_that_says_none_names_no_time_zone():
    from bohemian_wind.loggers import esmap
    src = Path(esmap.__file__).read_text("utf-8")
    assert '"none", "nan"' in src


def test_a_run_on_invented_data_is_never_taken_for_the_projects_own(project, tmp_path):
    """"Try it with invented data" inside a project: no module, workflow or report may read it as this site."""
    from bohemian_wind import reporting, workflows
    for key in ("site_check", "storage"):
        rec = toolbox.run(key, example=True, out=project.folder / "tools" / f"{key}_20261222-120000", log=quiet)
        assert rec["example"] is True and toolbox.is_example(rec)
    assert workflows.latest_tool_run(project, "site_check") is None and reporting._site_check(project) is None
    st = modules.states(project)
    assert st["prospecting"]["state"] == "none" and st["grid"]["state"] == "none" and not st["grid"]["ran"]
    old = json.loads((project.folder / "tools" / "storage_20261222-120000" / "run.json").read_text("utf-8"))
    del old["example"]                                                   # a record from before it was written down
    assert toolbox.is_example(old) and not toolbox.is_example({"inputs": {"generation": "/home/someone/hourly.csv", "power_mw": 10}})
    # the program itself keeps such a run out of the project folder
    src = (Path(server.__file__)).read_text("utf-8")
    assert "if self.project and not example:" in src and "Invented data" in JS


def test_a_tools_result_comes_before_its_inputs_once_it_has_run():
    tool = JS[JS.index("function viewTool("):JS.index("function readToolForm(")]
    assert "Ran with" in tool and "settingsOpen[fold] ? ' open' : ''" in tool
