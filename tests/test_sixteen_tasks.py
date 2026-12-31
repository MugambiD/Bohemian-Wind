"""The sixteen tasks: one list of what a developer comes to do, on top of the twelve modules. Every calculation, screen and tool is reached from
exactly one of them, at one of three levels, and none was lost on the way.
Run: python -m pytest tests/test_sixteen_tasks.py -q"""
import json
import subprocess
import sys
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import demo, mcp, modules, tasks, toolbox

REPO = Path(__file__).resolve().parents[1]
quiet = lambda *a: None  # noqa: E731


def test_every_tool_and_calculation_stands_in_one_task_and_none_is_lost():
    every = [i for t in tasks.TASKS for i, _ in tasks.items(t)]
    assert len(tasks.TASKS) == 16 and len(every) == len(set(every))
    assert {i for i in every if i.startswith("tool:")} == {f"tool:{t.key}" for t in toolbox.tools()}
    assert set(every) | set(tasks.EVERYWHERE) == {i for m in modules.MODULES for i in m["items"]}               # the modules stay underneath, whole
    n = {lv: sum(i.startswith("tool:") for t in tasks.TASKS for i in t[lv]) for lv in tasks.LEVELS}
    assert n == {"guided": 29, "advanced": 37, "expert": 8} and sum(n.values()) == 74
    assert [sum(t["workspace"] == w for t in tasks.TASKS) for w in modules.WORKSPACES] == [3, 4, 5, 4]


def test_a_task_opens_with_a_starting_method_that_runs_on_a_fresh_setup_and_says_why():
    listed = {t["key"]: t for t in toolbox.listing()}
    for t in tasks.TASKS:
        assert t["first"] in t["guided"] and len(t["why"]) > 40, t["key"]
        alone = t.get("alone", t["first"])
        assert alone.startswith("tool:") and alone in [i for i, _ in tasks.items(t)], t["key"]                  # without a project a tool on its own files
        assert listed[alone[5:]]["has_example"], alone                                                          # that can be tried at once
        assert not any(w in t["title"] + t["why"] for w in ("bankable", "certified", "accredited", "Step "))
    assert {j["task"] for j in tasks.jobs()} <= set(tasks.KEYS) and len(tasks.jobs()) == 4
    assert tasks.of("tool:noise") == "impacts" and tasks.level_of("tool:cfd_solvers") == "expert" and tasks.of("nothing") is None
    with pytest.raises(tasks.TaskError, match="The tasks are: site, land"):
        tasks.get("nothing")


def test_where_a_project_stands_in_each_task(tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    assert tasks.states(p)["mast"]["text"] == "Ready to run" and tasks.states(p)["layout"]["state"] == "none"
    p.run("data", log=quiet)
    s = tasks.states(p)
    assert s["mast"]["state"] == "done" and s["mast"]["line"].endswith("m/s at 80 m") and s["longterm"]["state"] == "ready"
    toolbox.run("sensor_health", {}, out=p.folder / "tools" / "sensor_health_20260101-000000", log=quiet, example=True)
    assert tasks.states(p)["quality"]["state"] == "none"                                                        # an example says nothing of the project
    m = modules.states(p)
    assert s["mast"]["state"] == m["measurement"]["state"] or m["measurement"]["state"] == "part"               # one way to say where something stands
    out = []
    assert tasks.main([str(p.folder)], say=out.append) == 0
    assert "   5. Import and analyse measurement data  [Up to date]" in "\n".join(out) and out[-1].startswith("\nEach task opens on its own, in any order. Every tool is free, at every level.")


def test_the_command_line_and_the_assistant_have_the_same_list():
    r = subprocess.run([sys.executable, "-m", "bohemian_wind", "tasks", "--json"], cwd=REPO, capture_output=True, text=True, encoding="utf-8", timeout=120)
    got = json.loads(r.stdout)
    assert [t["key"] for t in got["tasks"]] == list(tasks.KEYS) and set(got["levels"]) == set(tasks.LEVELS) and "bankable" in got["notice"]
    said = json.loads(mcp.call("list_tasks", {}))
    assert [(t["number"], t["title"]) for t in said["tasks"]] == [(t["number"], t["title"]) for t in got["tasks"]]
    assert [i["key"] for t in said["tasks"] for i in t["items"]] == [i["key"] for t in got["tasks"] for i in t["items"]]


def test_the_page_of_the_tasks_says_what_the_program_does():
    sys.path.insert(0, str(REPO / "tools"))
    import task_list
    assert task_list.PAGE.read_text(encoding="utf-8") == task_list.page(), "run python tools/task_list.py"


@pytest.mark.screen
def test_every_page_of_the_level_is_one_click_away_and_no_level_hides_a_tool(tmp_path):
    """In the menus each task has its pages under it, at Advanced also those of the second level; the expert toolbox holds all 74 tools."""
    import on_screen
    p = demo.create(tmp_path / "projects" / "Demo Ridge", today=date(2026, 11, 18))
    to = lambda i: {"land": "mod:land", "costs": "mod:economics", "still_open": "home"}.get(i["key"], i["key"])      # noqa: E731
    with on_screen.Program(tmp_path / "user", p.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1366, 768)
        rows = run.ask("state")["app"]["tasks"]
        assert page.get_attribute('[data-level="guided"]', "aria-pressed") == "true"                             # where everybody starts
        for n, level in enumerate(("guided", "advanced"), 1):
            page.click(f'[data-level="{level}"]')
            for w in modules.WORKSPACES:
                page.click(f'[data-top="ws:{w}"]')
                page.wait_for_selector(".menu .mtask")
                seen = {e.get_attribute("data-go") for e in page.locator(".menu [data-go]").all()}
                for t in (t for t in rows if t["workspace"] == w):
                    want = {to(i) for i in t["items"] if tasks.LEVELS.index(i["level"]) < n and not i.get("alone")}
                    assert want <= seen, (level, t["key"], want - seen)
                page.keyboard.press("Escape")
        page.click('[data-level="expert"]')
        page.wait_for_selector(".toolbox-page")
        assert {e.get_attribute("data-go") for e in page.locator('.toolbox-page [data-go^="tool:"]').all()} == {f"tool:{t.key}" for t in toolbox.tools()}
        page.fill("#tool-q", "Jensen")                                                                            # a model is found by its name, with the same box
        page.wait_for_function("() => /Jensen/.test(document.querySelector('.toolbox-page').innerText.replace(document.querySelector('.toolsearch').innerText, ''))")
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_the_path_of_a_file_can_be_typed(tmp_path):
    """It was lost unless Enter was pressed: now it is taken in when the field is left."""
    import on_screen
    p = demo.create(tmp_path / "projects" / "Demo Ridge", today=date(2026, 11, 18))
    outline = p.resolve(p.s["layout"]["boundary_file"])
    p.s["layout"]["boundary_file"] = ""
    p.save()
    with on_screen.Program(tmp_path / "user", p.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        on_screen.go(page, "mod:land")
        page.evaluate("() => document.querySelectorAll('#work details').forEach(d => { d.open = true; })")
        page.fill("#at-boundary", str(outline))
        page.press("#at-boundary", "Tab")
        on_screen.until(lambda: run.ask("state")["project"]["layout"]["boundary_file"], 20, "the boundary was not taken in")
        assert not page.faults
        page.context.close()
