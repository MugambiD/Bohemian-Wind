"""What is typed stays, and the wheel never turns a figure.

Found on 30 December 2026, while a demonstration was filmed: the mouse wheel, turned over a number field that had the cursor, changed
the elevation of the mast and the hub height, and the page saved both without a word; and what was being typed was gone, with the
cursor, when the page was drawn again under it.

Run: python -m pytest tests/test_typing_and_the_wheel.py -q"""
import pytest

import on_screen
from bohemian_wind.project import Project

pytestmark = pytest.mark.screen
SAVES = "() => (window.__saves || []).length"
# what the page saves is kept, and its answer can be made to come late (__slow, in milliseconds)
WATCH = """() => { window.__saves = []; window.__slow = 0; const real = window.fetch;
  window.fetch = async (u, o) => { if (String(u).endsWith('/api/settings')) window.__saves.push(o.body); const r = await real(u, o); if (String(u).endsWith('/api/settings') && window.__slow) await new Promise(f => setTimeout(f, window.__slow)); return r; }; }"""


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    home = tmp_path_factory.mktemp("typing")
    p = Project.create(home / "project", "Typing", -1.30, 36.80, 1700)
    with on_screen.Program(home, p.folder) as run:
        yield run


@pytest.fixture(scope="module")
def window(program):
    with on_screen.browser() as b:
        yield b


def opened(b, program, view: str):
    page = on_screen.page_of(b, program.url)
    on_screen.go(page, view)
    page.evaluate(WATCH)
    return page


def done(page) -> None:
    page.unroute_all(behavior="ignoreErrors")
    page.context.close()


def settings(page, step: str = "layout") -> None:
    page.wait_for_selector("details[data-fold] > summary")
    if not page.query_selector("details[data-fold][open]"):
        page.click("details[data-fold] > summary")
    page.evaluate("() => document.querySelectorAll('#main details').forEach(d => { d.open = true; })")


def turn(page, field, times: int = 6) -> None:
    box = field.bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    for _ in range(times):
        page.mouse.wheel(0, 120)
        page.wait_for_timeout(60)


MOVES = "(document.querySelector('#work') || document.querySelector('#main'))"          # what scrolls: the column beside a map, or the page


def test_the_wheel_moves_the_page_and_no_figure(window, program):
    """In the settings of a step, in the form of a tool and in the form of a new project."""
    for view, field in (("data", '[data-k="elevation_m"]'), ("layout", '[data-k="hub_m"]'), ("tool:earthworks", 'input[type="number"][data-tp]'), ("tool:cash_flow", 'input[type="number"][data-tp]')):
        page = opened(window, program, view)
        if view.startswith("tool:"):
            page.wait_for_selector("[data-toolform]")
            page.evaluate("() => document.querySelectorAll('#main details').forEach(d => { d.open = true; })")
        else:
            settings(page)
        f = page.locator(f"#main {field}").first
        f.wait_for(state="visible")
        page.wait_for_timeout(700)                                   # the answers that come after the page has opened: some draw it again
        page.evaluate("() => document.querySelectorAll('#main details').forEach(d => { d.open = true; })")
        page.evaluate("() => { " + MOVES + ".scrollTop = 0; }")
        f.scroll_into_view_if_needed()
        f.click()
        was, at = f.input_value(), page.evaluate("() => " + MOVES + ".scrollTop")
        turn(page, f)
        assert f.input_value() == was, f"{view}: the wheel turned {was} into {f.input_value()}"
        assert page.evaluate("() => " + MOVES + ".scrollTop") > at, f"{view}: the page did not scroll"
        f.press("End")
        f.press_sequentially("1")                                    # the field takes what is typed, as before
        assert f.input_value() == was + "1"
        done(page)


def slow(page, ms: int = 900) -> None:
    page.evaluate("ms => { window.__slow = ms; }", ms)


def turbine(page, name: str) -> None:
    """Another turbine: a setting that draws the page again when it is saved."""
    page.select_option('#main [data-k="turbine"]', name)


DRAWN = "k => { const s = document.querySelector('#main [data-k=\"turbine\"]'), o = s && [...s.options].find(x => x.defaultSelected); return !!o && o.value === k; }"


def test_a_page_drawn_again_leaves_the_field_that_is_being_typed(window, program):
    """A setting is saved, and the page is drawn again with the answer while the next field is being typed."""
    page = opened(window, program, "layout")
    settings(page)
    slow(page)
    first, second = [t for t in program.ask("state")["app"]["turbines"] if not t.get("library")][:2]
    for t, half, rest in ((second, "1", "2"), (first, "", "17")):
        turbine(page, t["key"])
        n = page.locator('#main [data-k="n_turbines"]')
        n.click()
        n.press("Control+A")
        page.keyboard.type(half) if half else page.keyboard.press("Delete")
        page.wait_for_function(DRAWN, arg=t["key"])
        assert page.evaluate("() => document.activeElement.dataset.k") == "n_turbines"
        page.keyboard.type(rest)
        assert page.locator('#main [data-k="n_turbines"]').input_value() == half + rest
        page.keyboard.press("Tab")
        on_screen.until(lambda: program.ask("state")["project"]["layout"]["n_turbines"] == int(half + rest), 10, "the number is saved when its field is left")      # noqa: B023
    assert page.evaluate("() => window.__saves.filter(b => b.includes('n_turbines')).map(b => JSON.parse(b).values.n_turbines)") == [12, 17]      # and nothing half typed on the way
    done(page)


def test_what_was_typed_and_not_touched_again_is_saved_when_the_field_is_left(window, program):
    page = opened(window, program, "layout")
    settings(page)
    slow(page)
    t = [x for x in program.ask("state")["app"]["turbines"] if not x.get("library")][2]
    turbine(page, t["key"])
    n = page.locator('#main [data-k="n_turbines"]')
    n.click()
    n.press("Control+A")
    page.keyboard.type("23")
    page.wait_for_function(DRAWN, arg=t["key"])
    page.keyboard.press("Tab")
    on_screen.until(lambda: program.ask("state")["project"]["layout"]["n_turbines"] == 23, 10, "what stood typed over the redraw is saved")
    done(page)


def test_a_value_that_is_refused_goes_back_and_the_field_beside_it_keeps_its_own(window, program):
    page = opened(window, program, "data")
    settings(page)
    was = page.locator('#main [data-k="lat"]').input_value()
    slow(page)
    page.route("**/api/settings", lambda r: r.fulfill(status=400, json={"error": "No such latitude."}) if "95" in (r.request.post_data or "") else r.continue_())
    page.locator('#main [data-k="lat"]').fill("95")
    b = page.locator('#main [data-k="elevation_m"]')
    b.click()
    b.press("Control+A")
    page.keyboard.type("17")
    page.wait_for_function("was => document.querySelector('#main [data-k=\"lat\"]').value === was", arg=was)
    page.keyboard.type("30")
    assert page.locator('#main [data-k="elevation_m"]').input_value() == "1730"
    done(page)


def test_a_number_that_is_selected_stays_selected(window, program):
    """Selected to be typed over, and the page is drawn again in that moment: the next key still takes the place of the whole number."""
    page = opened(window, program, "home")
    held = []
    page.route("**/api/prefill*", lambda r: held.append(r))
    on_screen.go(page, "tool:design_chain")
    page.locator("#tp-line_km").fill("21")
    page.locator("#tp-line_km").press("Control+A")
    on_screen.until(lambda: held, 10, "the question for the project's inputs")
    held.pop().fulfill(json={"values": {"tariff_per_mwh": 61}})
    page.wait_for_function("() => document.querySelector('#tp-tariff_per_mwh').value === '61'")
    page.keyboard.type("35")
    assert page.input_value("#tp-line_km") == "35"
    page.locator("#tp-line_km").press("Control+A")
    page.keyboard.press("Delete")
    assert page.input_value("#tp-line_km") == ""
    done(page)


def test_what_comes_late_from_the_project_never_mixes_with_what_is_typed(window, program):
    """ "Filled in from ..." arrives while a field of the tool is being typed, or has only just got the cursor."""
    page = opened(window, program, "home")
    held = []
    page.route("**/api/prefill*", lambda r: held.append(r))
    on_screen.go(page, "tool:design_chain")
    f = page.locator("#tp-project")
    f.wait_for(state="visible")
    f.click()
    page.keyboard.type("D:/my ")
    on_screen.until(lambda: held, 10, "the question for the project's inputs")
    held.pop().fulfill(json={"values": {"project": "C:/of the project", "line_km": 5}})
    page.wait_for_function("() => document.querySelector('[data-toolform]').innerText.includes('Filled in from')")
    page.keyboard.type("own")
    assert page.input_value("#tp-project") == "D:/my own"
    done(page)

    page = opened(window, program, "home")
    page.route("**/api/prefill*", lambda r: held.append(r))
    on_screen.go(page, "tool:design_chain")
    page.locator("#tp-project").click()
    on_screen.until(lambda: held, 10, "the question for the project's inputs")
    held.pop().fulfill(json={"values": {"project": "C:/of the project"}})
    page.wait_for_function("() => document.querySelector('#tp-project').value === 'C:/of the project'")
    page.keyboard.type("D:/mine")                                    # the first key takes the place of what was filled in
    assert page.input_value("#tp-project") == "D:/mine"
    done(page)
