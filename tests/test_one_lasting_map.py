"""One map of the project goes from page to page: where it looks, what is chosen on it and what is switched on stay, and it takes most of the window.

Until 0.8.0-dev every page drew a map of its own at its own place, beside or under the text, on about a third of the window. Turbines were moved on a page that
could not work out their energy. Run: python -m pytest tests/test_one_lasting_map.py -q"""
import shutil

import pytest

import on_screen
from test_one_map_on_every_page import CUT, HOOK, SEEN, chrome, drawn, finished  # noqa: F401

pytestmark = pytest.mark.screen
SHARE = """() => { const r = document.querySelector('#sitemap').getBoundingClientRect(), w = Math.min(r.right, innerWidth) - Math.max(r.left, 0), h = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0);
  return w * h / (innerWidth * innerHeight); }"""
PLACE = "() => { const m = window.__map.map, c = m.getCenter(); return [c.lat, c.lng, m.getZoom()]; }"
SAME = "() => window.__map && window.__map.__mine === 1"


def at_work(finished, chrome, tmp_path, w=1536, h=864):  # noqa: F811
    app = on_screen.Program(tmp_path, shutil.copytree(finished["demo-ridge"], tmp_path / "projects" / "ridge"), **CUT)
    page = on_screen.page_of(chrome, app.url, w, h)
    page.evaluate(HOOK)
    return app, page


def test_the_map_takes_most_of_the_window(finished, chrome, tmp_path):  # noqa: F811
    app, page = at_work(finished, chrome, tmp_path)
    with app:
        seen = {}
        for view in ("sitemap", "map", "layout", "environment", "baseline", "mod:land", "mod:campaign", "mod:flow", "mod:turbines", "mod:infrastructure", "mod:grid", "tool:visibility", "tool:layout_search"):
            drawn(page, view)
            seen[view] = round(page.evaluate(SHARE), 3)
        assert all(0.60 <= v <= 0.75 for v in seen.values()), seen
        # and the whole window beside the bars when the column is folded away
        drawn(page, "layout")
        page.click("[data-act='fold-work']")
        page.wait_for_timeout(400)
        assert page.evaluate(SHARE) > 0.84
        assert not page.faults
        page.context.close()


def test_the_place_the_chosen_turbine_and_the_layers_stay_when_the_page_changes(finished, chrome, tmp_path):  # noqa: F811
    app, page = at_work(finished, chrome, tmp_path)
    with app:
        drawn(page, "layout")
        page.evaluate("() => { window.__map.__mine = 1; }")
        box = page.locator("#sitemap").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.mouse.move(x, y)
        page.mouse.wheel(0, -240)                                            # closer, and a little aside, as with the hand
        page.wait_for_timeout(700)
        page.mouse.move(x + 150, y + 170)
        page.mouse.down()
        page.mouse.move(x + 90, y + 130, steps=6)
        page.mouse.up()
        page.wait_for_timeout(500)
        inside = page.evaluate("""() => { const m = document.querySelector('#sitemap').getBoundingClientRect(); return [...document.querySelectorAll('.sm-turbine')].map(t => { const r = t.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; })
            .filter(([a, b]) => a > m.left + 60 && a < m.right - 330 && b > m.top + 60 && b < m.bottom - 60); }""")
        page.mouse.click(*inside[0])
        page.wait_for_selector("#chosen:not([hidden]) h2, #chosen:not([hidden]) h3")
        page.click('[data-bm="layers"]:visible')
        page.click('.bm-row input[data-layer="contours"]')
        page.click('[data-bm="layers"]:visible')
        who, where, contours = page.inner_text("#chosen h3") if page.locator("#chosen h3").count() else page.inner_text("#chosen h2"), page.evaluate(PLACE), "contours" in page.evaluate(SEEN)["on"]
        for view in ("map", "environment", "mod:land", "tool:visibility", "sitemap", "mod:flow", "baseline", "layout"):
            seen = drawn(page, view)
            assert page.evaluate(SAME), f"{view}: another map"
            assert page.evaluate(PLACE) == pytest.approx(where, abs=1e-6), f"{view}: the map looks at another place"
            assert page.is_visible("#chosen") and who in page.inner_text("#chosen"), f"{view}: nothing is chosen"
            assert ("contours" in seen["on"]) == contours, f"{view}: the contour lines"
        assert not page.faults
        page.context.close()


def test_turbines_are_moved_on_the_map_of_the_layout_and_only_there(finished, chrome, tmp_path):  # noqa: F811
    app, page = at_work(finished, chrome, tmp_path)

    def pull(dx, dy):
        q = page.locator(".sm-turbine").nth(4).bounding_box()
        a, b = q["x"] + q["width"] / 2, q["y"] + q["height"] / 2
        page.mouse.move(a, b)
        page.mouse.down()
        page.mouse.move(a + dx, b + dy, steps=8)
        page.mouse.up()
        page.wait_for_timeout(300)
    with app:
        drawn(page, "sitemap")
        pull(40, 20)
        assert page.locator(".sm-turbine.moved").count() == 0 and page.locator("#sm-draft").count() == 0      # the site map shows, and only shows
        drawn(page, "layout")
        assert page.is_hidden("#sm-draft")
        pull(40, 20)
        page.wait_for_function("() => /GWh a year/.test(document.querySelector('#sm-line').innerText)", timeout=60_000)
        assert page.is_visible("#sm-draft") and page.locator(".sm-turbine.moved").count() == 1
        page.wait_for_function("() => /Preliminary/.test(document.querySelector('#chosen').innerText)", timeout=30_000)      # the moved turbine is the chosen one, and its panel says what the move does
        assert "Moved" in page.inner_text("#chosen")
        before = [s for s in app.ask("state")["project"]["steps"] if s["key"] == "layout"][0]["result"]["p50_gwh"]
        page.click("[data-sm='undo']")
        page.wait_for_selector("#sm-draft", state="hidden")
        assert page.locator(".sm-turbine.moved").count() == 0
        pull(40, 20)
        page.wait_for_selector("[data-sm='save']:not([disabled])")
        page.click("[data-sm='save']")
        on_screen.until(lambda: [s for s in app.ask("state")["project"]["steps"] if s["key"] == "layout"][0]["result"]["p50_gwh"] != before and (app.ask("state").get("job") or {}).get("status") != "running", 240, "the updated layout did not run")
        assert not page.faults
        page.context.close()


def test_a_turbine_that_was_pulled_stands_where_it_was_put_while_the_new_layout_is_worked_out(finished, chrome, tmp_path):  # noqa: F811
    """Once the move is saved the page asks for the map of now, and shows the one of a moment ago until it has come. On a laptop that is at full work that takes most of
    the run, and the turbine stood at its old place again as if the move had been lost."""
    app, page = at_work(finished, chrome, tmp_path)
    with app:
        drawn(page, "layout")
        q = page.locator(".sm-turbine").nth(4).bounding_box()
        a, b = q["x"] + q["width"] / 2, q["y"] + q["height"] / 2
        page.mouse.move(a, b)
        page.mouse.down()
        page.mouse.move(a + 40, b + 20, steps=8)
        page.mouse.up()
        page.wait_for_selector("[data-sm='save']:not([disabled])")
        put = page.evaluate("() => { const m = window.__map.turbines[4].marker.getLatLng(); return [m.lat, m.lng]; }")
        page.evaluate("""() => { const real = window.fetch; window.__late = []; window.fetch = (u, o) => String(u).endsWith('/api/sitemap') && !(o && o.method === 'POST')
            ? new Promise(ok => window.__late.push(() => ok(real(u, o)))) : real(u, o); }""")                 # the map of now lets the page wait
        page.click("[data-sm='save']")
        page.wait_for_function("() => window.__late.length > 0", timeout=60_000)
        page.wait_for_selector("#sitemap .map-wait")
        now = page.evaluate("() => { const t = window.__map.turbines[4]; return [t.marker.getLatLng().lat, t.marker.getLatLng().lng, t.marker.getElement().classList.contains('moved')]; }")
        assert now[:2] == put and now[2], (now, put)
        page.evaluate("() => { window.__late.forEach(f => f()); window.__late = { push: f => f() }; }")
        page.wait_for_selector("#sm-draft", state="hidden", timeout=240_000)
        last = page.evaluate("() => { const t = window.__map.turbines[4]; return [t.lat, t.lon]; }")
        assert all(abs(x - y) < 1e-5 for x, y in zip(last, put)), (last, put)
        assert not page.faults
        page.context.close()


def test_a_tool_with_places_of_its_own_leaves_the_map_of_the_project_whole(finished, chrome, tmp_path):  # noqa: F811
    """Found on 31 December 2026 on a new project: after a tool on files of its own the map of the layout stayed empty."""
    app, page = at_work(finished, chrome, tmp_path)
    with app:
        n = drawn(page, "layout")["turbines"]
        for tool in ("compare_sites", "site_check"):
            on_screen.go(page, f"tool:{tool}")
            page.wait_for_selector("[data-act='tool-example']")
            page.locator("[data-act='tool-example']").first.click()
            page.wait_for_function("() => document.querySelector('.headline')", timeout=90_000)
            page.wait_for_function("() => document.querySelector('#sitemap .leaflet-map-pane')", timeout=30_000)
            for view in ("layout", "mod:land"):
                seen = drawn(page, view)
                assert "boundary" in seen["on"] or "relief" in seen["on"], (tool, view)
            assert drawn(page, "layout")["turbines"] == n > 5, tool
        assert not page.faults
        page.context.close()
