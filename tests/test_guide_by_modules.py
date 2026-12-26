"""The guided workflow follows the twelve modules, not a chain of numbered steps.

Reference cases: every line of every workflow stands under the module it belongs to, in the order of the modules;
"Design a wind farm" covers all twelve; what "Run workflow" runs is what it ran before; a calculation that cannot run
yet names the one it waits for; the panel holds no number, no "step" and no "Next step"; in a browser, each module
says the same as in the left panel, opens where something is missing, and stays as the user left it.
Run: python -m pytest tests/test_guide_by_modules.py -q"""
import re
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demos, modules, workflows  # noqa: E402

JS = (Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static" / "app.js").read_text(encoding="utf-8")
PANEL = JS[JS.index("function guidePanel"):JS.index("function placePanel")]
quiet = lambda m: None  # noqa: E731
RUNS = {"explore": [], "measure": ["data", "longterm"], "flow": ["data", "longterm", "map", "compare"], "farm": list(workflows.CALCS),
        "impact": ["data", "map", "layout", "environment"], "compare": ["data", "map", "layout"]}


@pytest.fixture()
def offline(monkeypatch):
    real = socket.socket.connect
    monkeypatch.setattr(socket.socket, "connect", lambda self, addr: (_ for _ in ()).throw(OSError("offline"))
                        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1") else real(self, addr))


def test_every_line_stands_under_its_module_in_the_order_of_the_modules():
    for w in workflows.listing():
        for it in w["items"]:
            assert it["module"] == modules.of(it["key"]) is not None, it
        order = [modules.KEYS.index(it["module"]) for it in w["items"]]
        assert order == sorted(order), w["key"]
    assert all(modules.of(k) for k in workflows.ITEMS)
    order = [modules.KEYS.index(modules.of(k)) for k in workflows.ITEMS]
    assert order == sorted(order)                                                # "My own choice" lists them the same way


def test_designing_a_wind_farm_covers_all_twelve_modules(tmp_path, offline):
    p = demos.create("zambia-mpika", tmp_path / "Mpika", log=quiet)
    g = workflows.guide(p, "farm")
    assert [m["key"] for m in g["modules"]] == list(modules.KEYS)
    assert all(m["question"].endswith("?") and m["items"] for m in g["modules"])
    keys = [i["key"] for i in g["items"]]
    assert sorted(k for m in g["modules"] for k in m["items"]) == sorted(keys)      # every line in exactly one module
    assert {"baseline", "land", "tool:mast_position", "tool:design_chain", "tool:grid_connection", "costs", "still_open", "reports"} <= set(keys)
    for key in ("explore", "measure", "flow", "impact", "compare"):                # a narrower goal shows its own modules only
        assert 0 < len(workflows.guide(p, key)["modules"]) < 12


def test_run_workflow_runs_what_it_ran_before(tmp_path, offline):
    p = demos.create("zambia-mpika", tmp_path / "Mpika", log=quiet)
    for key, runs in RUNS.items():
        assert workflows.calculations(p, key) == runs, key


def test_a_calculation_that_waits_names_the_one_it_waits_for(tmp_path, offline):
    p = demos.create("zambia-mpika", tmp_path / "Mpika", log=quiet)
    rows = {i["key"]: i for i in workflows.guide(p, "farm")["items"]}
    assert rows["data"]["waits_for"] is None and rows["layout"]["waits_for"] == rows["environment"]["waits_for"] == "Mast data"
    p.run("data", log=quiet)
    rows = {i["key"]: i for i in workflows.guide(p, "farm")["items"]}
    assert rows["map"]["waits_for"] is None and rows["layout"]["waits_for"] == rows["compare"]["waits_for"] == "Wind map"
    assert rows["land"]["says"] and rows["baseline"]["says"] == "Not started" and rows["costs"]["says"]
    assert "earlier calculation" not in PANEL and "earlier calculation" not in str(workflows.guide(p, "farm"))


def test_the_panel_has_no_numbers_and_no_steps():
    said = re.sub(r"data-[a-z-]+=\"[^\"]*\"|class=\"[^\"]*\"|aria-current=\"step\"", "", PANEL)
    assert "i + 1" not in PANEL and "<ol" not in PANEL
    assert not re.search(r"\b[Ss]teps?\b", re.sub(r"\b(own_steps|job\.steps|stepOf|stepTitle|STEP)\b", "", said))
    for w in workflows.WORKFLOWS:
        assert not re.search(r"\bsteps?\b", w["title"] + w["text"], re.I)


def test_the_command_line_groups_a_workflow_by_module(tmp_path, offline, capsys):
    from bohemian_wind.__main__ import main
    p = demos.create("zambia-mpika", tmp_path / "Mpika", log=quiet)
    workflows.choose(p, "farm")
    assert main(["workflows", str(p.folder)]) == 0
    out = capsys.readouterr().out
    at = [out.index(m["title"]) for m in modules.MODULES]
    assert at == sorted(at) and "Needs: Mast data" in out


@pytest.mark.screen
def test_the_guide_on_its_page(tmp_path, offline):
    """The user's own path: a wind map and no layout yet. Four workspaces and twelve modules; the one with something missing is open;
    what a user folds stays folded; a line opens its page; an untouched module asks its question; no number anywhere."""
    import on_screen
    p = demos.create("zambia-mpika", tmp_path / "Mpika", log=quiet)
    workflows.choose(p, "farm")
    for calc in ("data", "longterm", "map"):
        p.run(calc, log=quiet)
    with on_screen.browser() as b, on_screen.Program(tmp_path / "user", p.folder) as app:
        page = on_screen.page_of(b, app.url)
        page.click('[data-top="guide"]')
        page.click(".gw-list > summary")                                              # on the overview the modules are one line until the user opens it
        page.wait_for_selector(".gw .gm")
        assert page.eval_on_selector_all(".gw-ws", "e => e.map(x => x.textContent)") == list(modules.WORKSPACES)
        assert page.eval_on_selector_all(".gm > summary b", "e => e.map(x => x.textContent)") == [m["title"] for m in modules.MODULES]
        is_open = lambda k: page.evaluate("k => document.querySelector(`.gm[data-gm=\"${k}\"]`).open", k)  # noqa: E731
        says = lambda k: page.inner_text(f'.gm[data-gm="{k}"] > summary small')  # noqa: E731
        assert is_open("turbines") and not is_open("grid") and not is_open("measurement")
        assert says("grid") == modules.get("grid")["question"] and "m/s" in says("measurement") and "m/s" in says("flow")
        assert "Not run" in page.inner_text('.gm[data-gm="turbines"] [data-go="layout"]')
        assert "Needs: Layout and energy" in page.inner_text('.gm[data-gm="turbines"] [data-go="scenarios"]')
        for key in ("turbines", "infrastructure"):                                    # fold one, open one: they stay so when the page is drawn again
            page.click(f'.gm[data-gm="{key}"] > summary')
        page.wait_for_selector('.gm[data-gm="infrastructure"] [data-go="tool:design_chain"]')
        page.click('.gm[data-gm="infrastructure"] [data-go="tool:design_chain"]')
        page.wait_for_function("document.querySelector('#main h1').textContent.includes('From the layout to its cost')")
        assert is_open("infrastructure") and not is_open("turbines")
        page.wait_for_function("document.querySelector('.gm[data-gm=\"reviews\"] > summary small').textContent.includes('still open')")
        text = re.sub(r"\([0-9]+\)|[0-9][0-9.,]* (?:m/s|m|km²|MW|turbines|points?)", "", page.inner_text(".gw"))
        assert not re.search(r"(?m)^\s*\d+\s*$", text) and not re.search(r"\b[Ss]teps?\b", text)
        side = page.evaluate("() => { const e = document.querySelector('.gw').parentElement; return [e.scrollWidth, e.clientWidth]; }")
        assert side[0] <= side[1]                                                     # nothing runs out of the panel
        page.select_option("#gw-pick", "flow")
        page.wait_for_function("document.querySelectorAll('.gm').length === 2")
        page.select_option("#gw-pick", "own")
        page.wait_for_selector(".gw-own legend", state="attached")
        assert not page.faults, page.faults


@pytest.mark.screen
def test_with_nothing_missing_the_guide_points_to_the_first_open_question(tmp_path, offline):
    import on_screen
    from bohemian_wind import review
    p = demos.create("zambia-mpika", tmp_path / "Mpika", log=quiet)
    workflows.choose(p, "farm")
    for calc in workflows.CALCS:
        p.run(calc, log=quiet)
    first = review.overview(p)["next"]
    with on_screen.browser() as b, on_screen.Program(tmp_path / "user", p.folder) as app:
        page = on_screen.page_of(b, app.url)
        page.click('[data-top="guide"]')
        page.wait_for_selector(".gw-next")
        card = page.inner_text(".gw-next")
        assert first["what"] in card and first["why"] in card and not page.query_selector('#inspector [data-act="run-workflow"]')
        page.click(".gw-next [data-go]")
        page.wait_for_selector("#still-open")
