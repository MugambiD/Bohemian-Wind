"""A fault in one page must not take the window with it. On 1 January 2027 the overview of a demonstration stopped with an error as soon as a setting had been
changed: its task had a comparison on its list that had not run, and the page looked for that among the calculations. The window opened on the overview the next
time, so it never came further than "Starting Bohemian Wind"."""
import json
from datetime import date

import pytest

import on_screen
from bohemian_wind import demo, workflows
from bohemian_wind.project import Project

pytestmark = pytest.mark.screen


@pytest.fixture(scope="module")
def running(tmp_path_factory):
    home = tmp_path_factory.mktemp("user")
    p = demo.create(home / "projects" / "Demo Ridge", today=date(2026, 11, 18))
    p.reports_with_runs = False
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=lambda *a: None)
    with on_screen.browser() as b, on_screen.Program(home, p.folder) as app:
        yield b, app, p.folder


def test_the_overview_opens_for_every_task_with_something_out_of_date(running):
    b, app, folder = running
    page = on_screen.page_of(b, app.url, 1366, 768)
    lists = {}
    for height in (None, 121.0):                                                     # all up to date, then a hub height that nothing was worked out for
        if height:
            app.ask("settings", {"section": "layout", "values": {"hub_m": height}})
        for key in [w["key"] for w in workflows.listing()]:
            app.ask("workflow", {"workflow": key})
            page.reload()
            page.wait_for_selector("#main .ov-head")
            page.wait_for_function("() => !/Starting Bohemian Wind/.test(document.querySelector('#main').innerText)")
            lists[key, height] = workflows.guide(Project.open(folder))["todo"]
            assert not page.faults, (key, height, lists[key, height], page.faults)
    assert any(k not in ("data", "longterm", "map", "layout", "environment") for (_, h), todo in lists.items() if h for k in todo), "no list held anything but calculations"
    assert page.locator("#foot [data-behind]").count()                                # and something was out of date


def test_a_page_that_cannot_be_drawn_says_so_and_the_others_open(running, tmp_path):
    b, app, folder = running
    page = on_screen.page_of(b, app.url, 1366, 768)
    page.wait_for_selector("#main .ov-head")

    def broken(route):
        said = json.loads(route.fetch().body())
        said["project"]["steps"] = [dict(s, status=None) if s["key"] != "map" else None for s in said["project"]["steps"]]
        route.fulfill(json=said)
    page.route("**/api/state", broken)
    page.reload()
    page.wait_for_function("() => document.querySelector('#main').innerText.includes('This page could not be drawn')")
    for _ in range(50):
        page.wait_for_timeout(100)                                                    # the browser's own words come in while the page is waited for, and only then
        if page.faults:
            break
    assert page.faults
    assert page.locator("#topbar").inner_text().strip()               # it is told, and the way out is there
    page.unroute("**/api/state")
    page.click('[data-act="load-again"]')
    page.wait_for_selector("#main .ov-head")


def test_a_map_that_goes_in_the_middle_of_a_zoom_goes_quietly(running):
    """The overview has a small map of its own. Its library came back to it after a zoom had ended, and the map was gone by then."""
    from test_one_map_on_every_page import HOOK
    b, app, folder = running
    page = on_screen.page_of(b, app.url, 1366, 768)
    page.evaluate(HOOK)
    on_screen.go(page, "reports")
    on_screen.go(page, "home")
    page.wait_for_function("() => window.__map && window.__map.map.getZoom()", timeout=30_000)
    page.wait_for_timeout(600)
    begun = page.evaluate("""async () => { const m = window.__map.map; m.setZoom(m.getZoom() - 1, { animate: true });
        for (let i = 0; i < 40 && !m._animatingZoom; i++) await new Promise(requestAnimationFrame);
        const on = m._animatingZoom, a = document.createElement('a'); a.href = '#'; a.dataset.go = 'reports'; document.body.append(a); a.click(); a.remove(); return on; }""")
    page.wait_for_timeout(700)
    assert begun and not page.faults, page.faults
