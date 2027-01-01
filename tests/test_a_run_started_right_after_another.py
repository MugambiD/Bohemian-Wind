"""One calculation has ended, the page reads the project again, and in that moment the next one is started. The last answer about the first one then took the second one off
the page: no card, no "Stop" and no result, although it was calculated. Found on 1 and 2 January 2027: a test of the CFD tool failed now and then on a busy computer, in two
ways, and each had its own cause. On a laptop the page reads a whole project in about a second, and that is how long the moment is.

Run: python -m pytest tests/test_a_run_started_right_after_another.py -m screen -q"""
import shutil
from datetime import date

import pytest

import on_screen
from bohemian_wind import demo

pytestmark = pytest.mark.screen


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("next") / "Demo Ridge", today=date(2026, 11, 18))
    p.reports_with_runs = False
    p.update("layout", {"refine": False, "n_turbines": 4})
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=lambda *a: None)
    return p.folder


@pytest.mark.parametrize("how", ["finished", "stopped"])
def test_the_page_follows_the_second_run_to_its_end(made, tmp_path, how):
    shutil.copytree(made, tmp_path / "Demo Ridge")
    with on_screen.Program(tmp_path / "user", tmp_path / "Demo Ridge") as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1536, 864)
        on_screen.go(page, "layout")
        page.wait_for_selector("#runbar [data-run='layout']")
        held, over = [], lambda: run.ask("state").get("job") is None
        page.route("**/api/state", lambda r: held.append(r) if not held and over() else r.continue_())
        page.click("#runbar [data-run='layout']")
        page.wait_for_selector(".workcard", timeout=10_000)
        if how == "stopped":
            page.click(".workcard .stop")
        on_screen.until(lambda: held or page.wait_for_timeout(50), 120, "the page did not read the project after the run")
        on_screen.go(page, "environment")
        page.click("#main [data-run='environment']")                                       # the second run, before the page has heard how the first one ended
        page.wait_for_selector(".workcard", timeout=10_000)
        held[0].continue_()
        page.wait_for_timeout(700)
        if not over():
            assert page.locator(".workcard").count() and "Working" in page.inner_text("#foot"), "the page has lost the run that is at work"
        on_screen.until(lambda: over() or page.wait_for_timeout(100), 120, "the second run did not end")
        on_screen.appears(page, run, "() => !document.querySelector('.workcard') && /Noise and shadow flicker finished/.test(document.querySelector('#toast').innerText)", 15)
        assert "Up to date" in page.inner_text("#runbar") and not page.faults


def test_a_tool_that_is_run_before_its_form_is_filled_waits_for_what_the_project_gives(made, tmp_path):
    """The form of a tool is filled in from the project a moment after it opens. Run was pressed in that moment, and the tool answered "Project folder is needed"."""
    shutil.copytree(made, tmp_path / "Demo Ridge")
    with on_screen.Program(tmp_path / "user", tmp_path / "Demo Ridge") as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1536, 864)
        on_screen.go(page, "layout")
        page.wait_for_load_state("networkidle")
        held = []
        page.route("**/api/prefill?*", lambda r: held.append(r) if not held else r.continue_())
        on_screen.go(page, "tool:wake_compare")
        page.click("[data-act='tool-run']")
        page.wait_for_selector(".workcard", timeout=10_000)
        page.wait_for_timeout(500)
        assert held and page.locator(".workcard").count(), page.inner_text("#main")[:600]
        held[0].continue_()
        on_screen.appears(page, run, "() => /finished in/.test(document.querySelector('#toast').innerText) && document.querySelector('#results .tiles, #results table, .stage')", 90)
        assert "is needed" not in page.inner_text("#main") and not page.faults
