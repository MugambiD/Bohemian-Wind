"""A value is typed, and the next thing pressed is a button. The press ends the typing, the value is saved, and the answer drew the page again while the mouse button was
still down: the button that was pressed was gone, and nothing happened. Found on 1 January 2027, after one such click was lost in a test on a busy computer. A finger
holds a button for a tenth of a second and longer; a test that clicks without holding does not see it.

Run: python -m pytest tests/test_a_press_after_typing_counts.py -m screen -q"""
import json
import shutil
from datetime import date

import pytest

import on_screen
from bohemian_wind import demo

pytestmark = pytest.mark.screen
HELD_MS = (90, 700)          # a quick finger and a slow one


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("press") / "Demo Ridge", today=date(2026, 11, 18))
    p.reports_with_runs = False
    p.update("layout", {"refine": False, "n_turbines": 6})
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=lambda *a: None)
    return p.folder


@pytest.fixture()
def shown(made, tmp_path):
    shutil.copytree(made, tmp_path / "Demo Ridge")
    with on_screen.Program(tmp_path / "user", tmp_path / "Demo Ridge") as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1536, 864)
        yield page, tmp_path / "Demo Ridge", run
        assert not page.faults


def press(page, button, ms: int) -> None:
    button.evaluate("e => e.scrollIntoView({ block: 'nearest' })")
    page.wait_for_timeout(200)
    r = button.evaluate("e => { const b = e.getBoundingClientRect(); return [b.x + b.width / 2, b.y + b.height / 2]; }")
    page.mouse.move(*r)
    page.mouse.down()
    page.wait_for_timeout(ms)
    page.mouse.up()


def turbines(page, n: str):
    on_screen.go(page, "layout")
    page.wait_for_selector("#runbar button")
    page.wait_for_load_state("networkidle")                  # the last answer draws the page anew, and nothing moves after that
    page.wait_for_timeout(300)
    page.evaluate("() => document.querySelectorAll('main details').forEach(d => { d.open = true; })")
    page.locator("main [data-k='n_turbines']").first.fill(n)
    return page.locator("#runbar button[data-run='layout']").first


def layout(folder) -> dict:
    return json.loads((folder / "project.json").read_text(encoding="utf-8"))["results"]["layout"]


@pytest.mark.parametrize("ms", HELD_MS)
def test_run_pressed_after_a_number_was_typed_runs_with_that_number(shown, ms):
    page, folder, app = shown
    was = layout(folder)["at"]
    button = turbines(page, "4")
    page.evaluate("() => { window.__pressed = []; ['pointerdown', 'click'].forEach(t => document.addEventListener(t, e => window.__pressed.push(t + ' on ' + e.target.outerHTML.slice(0, 120)), true)); }")
    press(page, button, ms)
    try:
        on_screen.appears(page, app, "() => document.querySelector('.workcard')", 10)
    except AssertionError as e:
        raise AssertionError(f"{e}\n--- pressed: {page.evaluate('() => window.__pressed')}") from e
    on_screen.until(lambda: layout(folder)["at"] != was or page.wait_for_timeout(200), 120, "the layout was not calculated")
    assert layout(folder)["capacity_mw"] / json.loads((folder / "project.json").read_text(encoding="utf-8"))["layout"]["rated_kw"] * 1000 == pytest.approx(4)


def test_a_number_that_is_refused_starts_no_run(shown):
    page, folder, _ = shown
    was = layout(folder)["at"]
    button = turbines(page, "4")
    box = page.locator("main [data-loss]").first
    kept = box.input_value()
    box.fill("250")
    press(page, button, 90)
    page.wait_for_function("() => document.querySelector('#toast').innerText.length > 5", timeout=10_000)
    page.wait_for_timeout(1500)
    assert page.locator(".workcard").count() == 0 and layout(folder)["at"] == was
    assert page.locator("main [data-loss]").first.input_value() == kept and "Working" not in page.inner_text("#foot")


@pytest.mark.parametrize("ms", HELD_MS)
def test_another_page_opened_after_a_cost_was_typed(shown, ms):
    page, *_ = shown
    on_screen.go(page, "mod:economics")
    page.wait_for_selector("main [data-fold='costs']")
    if not page.locator("main [data-fold='costs']").evaluate("e => e.open"):
        page.click("main [data-fold='costs'] > summary")
    assert not page.locator("main .tiles").count(), "no cost was typed, and there is one"
    page.locator("main [data-k='costs.capex_per_mw']").first.fill("1500000")
    button = page.locator("#taskbar [data-go='tool:cost_table']").first
    press(page, button, ms)
    page.wait_for_selector("main [data-fold='costs']", state="detached", timeout=10_000)
    page.wait_for_selector("#taskbar [data-go='tool:cost_table'][aria-current]", timeout=10_000)
    on_screen.go(page, "mod:economics")
    page.wait_for_function("() => /Cost of energy/.test((document.querySelector('main .tiles') || {}).innerText || '')", timeout=30_000)


def test_undo_gives_a_loss_back_to_its_field(shown):
    page, *_ = shown
    turbines(page, "6")
    box = page.locator("main [data-loss]").first
    kept = box.input_value()
    box.fill("7.5")
    press(page, page.locator("#taskbar [data-item='layout']").first, 90)
    page.wait_for_function("() => !document.querySelector('[data-top=undo]').disabled", timeout=10_000)
    page.click("[data-top='undo']")
    page.wait_for_function("v => (document.querySelector('main [data-loss]') || {}).value === v", arg=kept, timeout=10_000)
