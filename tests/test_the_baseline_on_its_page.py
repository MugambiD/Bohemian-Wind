"""The baseline assessment as a person uses it, in the browser and with the network cut: a desk baseline from an invented map,
a stated distance, a constraint taken out, features added and seen, at every width, light and dark."""
import json
import os
import re
import shutil
from datetime import date
from pathlib import Path

import pytest

import on_screen
from bohemian_wind import demo
from test_one_map_on_every_page import CUT, HOOK, drawn
from test_screens_use_their_space import FAULTS, FILLED, HEIGHT, WIDTHS, keys

pytestmark = pytest.mark.screen


@pytest.fixture(scope="module")
def ridge(tmp_path_factory) -> Path:
    if os.environ.get("BW_TEST_FINISHED"):
        return Path(os.environ["BW_TEST_FINISHED"]) / "demo-ridge"
    p = demo.create(tmp_path_factory.mktemp("ridge") / "demo-ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=lambda m: None)
    return p.folder


@pytest.fixture(scope="module")
def chrome():
    with on_screen.browser() as b:
        yield b


def new_figures(page, what: str = "") -> None:
    """Waits until the page shows the figures of the state the project is in now. When it does not, the failure tells what the page
    showed instead and every message it gave."""
    try:
        page.wait_for_function("t => { const b = document.querySelector('.basepage'); return !!b && !b.classList.contains('late') && !!b.querySelector('.basetab') && b.querySelector('.basestate').textContent.includes(t); }", arg=what, timeout=60_000)
    except Exception as e:
        shown = page.evaluate("""() => { const b = document.querySelector('.basepage'), t = q => ((document.querySelector(q) || {}).innerText || '').slice(0, 500);
            return { page: b ? b.className : 'not there', state: t('.basestate'), work: t('.workcard'), wrong: t('[role=alert]'), button: t('[data-base="mark"]'), said: window.__said || [] }; }""")
        raise AssertionError(f"no new figures ({what!r}) after 60 s: {shown}; faults: {page.faults}") from e


def begin(page) -> None:
    on_screen.go(page, "baseline")
    page.click('[data-base="desk"]')
    new_figures(page, "revision 1")


def test_from_nothing_to_a_layout_that_keeps_every_distance(ridge, chrome, tmp_path):
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        asked = []
        page.on("request", lambda r: asked.append(r.url))
        page.evaluate(HOOK)
        # it is the first item of the module, and Land and constraints leads to it too
        on_screen.go(page, "mod:environment")
        assert page.locator('#main [data-go="baseline"]').first.is_visible()
        first = page.locator("#main .modset li button, #main .toolrow button, #main [data-go]").all_inner_texts()
        assert "Baseline assessment" in " ".join(first)
        on_screen.go(page, "mod:land")
        assert page.locator('#main [data-go="baseline"]').count() >= 1
        # a desk baseline: the first line says that nobody has checked it, and the map shows it
        begin(page)
        text = page.inner_text(".basepage")
        assert text.index("nobody has checked it on the ground") < text.index("First to look at") < text.index("What takes the land")
        seen = drawn(page, "baseline")
        assert seen["ink"] > 100 and seen["turbines"] == 10 and "study_left" in seen["on"]
        page.click('details[data-fold="base-absent"] > summary')
        rows = page.locator("tr[data-empty]")
        said = {rows.nth(k).get_attribute("data-empty"): rows.nth(k).inner_text() for k in range(rows.count())}
        assert "None mapped" in said["military"] and "Unknown" in said["biodiversity"] and not any(re.search(r"(^|\s)0(\s|$)", t) for t in said.values())
        # a place 3.8 km north of the first turbine, and a distance of 5 km stated for it
        lay = app.ask("state")["project"]["steps"]
        pos = next(s for s in lay if s["key"] == "layout")["result"]["positions"]
        top = max(pos, key=lambda p: p["lat"])
        page.click('details[data-fold="base-add"] > summary')
        page.click('.baseways [data-base="draw"][data-kind="point"]')
        page.click('[data-base="draw-type"]')
        page.fill("#ba-coords", f"{top['lat'] + 3800 / 110574.0:.6f}, {top['lon']:.6f}")
        page.select_option("#ba-cat", "viewpoint")
        page.fill("#ba-name", "Look-out (invented)")
        page.select_option("#ba-source", index=1)
        page.click('[data-base="add"]')
        new_figures(page, "revision 2")
        if not page.locator("#bt-m").is_visible():
            page.click('details[data-fold="base-stated"] > summary')
        page.fill("#bt-feature", "A01")
        page.fill("#bt-m", "5000")
        page.fill("#bt-who", "Tourism board (invented)")
        page.fill("#bt-doc", "Letter 12")
        page.click('[data-base="stated"]')
        page.wait_for_selector("tr[data-stated]", timeout=60_000)
        new_figures(page)
        one = page.locator(".basefind li").first
        assert one.get_attribute("data-finding").startswith("stated:") and "act" in one.get_attribute("class")
        words = one.inner_text()
        assert "5.0 km from Look-out (invented)" in words and "Tourism board (invented)" in words and f"the nearest turbine is {top['id']}, at 3.8 km" in words and f"To move or drop: {top['id']}" in words
        # the layout is placed again: it keeps the distance, and no turbine stands in the no-turbine area
        app.ask("run", {"steps": ["layout"]})
        on_screen.until(lambda: (app.ask("state").get("job") or {}).get("status") != "running", 240, "the layout did not end")
        page.reload()
        page.wait_for_selector("#main .page", timeout=60_000)
        page.evaluate(HOOK)
        on_screen.go(page, "baseline")
        new_figures(page, "revision 2")
        said = page.inner_text(".basepage")
        assert "In the present layout the nearest turbine" not in said and page.locator('.basefind li[data-finding="turbines_out"]').count() == 0
        assert "Not kept in a scenario" in page.inner_text("tr[data-stated]")                 # the two scenarios kept before it still do not
        on_screen.go(page, "scenarios")
        page.wait_for_selector("#main table", timeout=30_000)
        assert "Stated distance not kept: Look-out (invented)" in page.inner_text("#main")
        assert not [u for u in asked if not u.startswith(app.url)]                          # the page asked nobody but the program
        assert not page.faults
        page.context.close()


def test_a_project_without_a_boundary_begins_by_drawing_its_area(ridge, chrome, tmp_path):
    """The very first step with the mouse: corners, Finish; an outline that crosses itself is refused and its corners stay to be
    mended; a double click ends a drawing; and a point can be typed."""
    from bohemian_wind.project import Project
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    p = Project.open(folder)
    p.s["layout"]["boundary_file"] = ""
    p.save()
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        on_screen.go(page, "baseline")
        page.wait_for_selector(".baseways", timeout=60_000)
        assert "First the project area" in page.inner_text(".baseways") and page.locator('[data-base="desk"]').is_disabled()
        page.wait_for_selector(".sitemap .leaflet-container, .sitemap.leaflet-container", timeout=60_000)
        page.wait_for_timeout(800)
        box = page.locator(".sitemap").first.bounding_box()

        def corners(places: list, twice: bool = False) -> None:
            page.click('[data-base="draw"][data-kind="area"]')
            for k, (fx, fy) in enumerate(places):
                x, y = box["x"] + box["width"] * fx, box["y"] + box["height"] * fy
                if twice and k == len(places) - 1:
                    page.mouse.dblclick(x, y)
                else:
                    page.mouse.click(x, y)
                    page.wait_for_timeout(600)                                 # as a person clicks: not a double click
        finish = page.locator('[data-base="draw-finish"]')
        corners([(0.2, 0.3), (0.8, 0.3)])
        zooms = "() => window.__map.map.doubleClickZoom.enabled()"
        assert finish.is_visible() and finish.is_disabled() and "2 points so far" in page.inner_text(".basedraw") and not page.evaluate(zooms)
        page.click('[data-base="draw-cancel"]')
        page.wait_for_function(zooms, timeout=5_000)                           # the map's own double click is back
        corners([(0.2, 0.3), (0.8, 0.75), (0.8, 0.3), (0.2, 0.75)])            # a bow tie
        finish.click()
        page.wait_for_selector("#ba-ring", timeout=30_000)                     # refused, and the four corners are still there
        assert page.input_value("#ba-ring").count(";") == 3 and not Project.open(app.project).s["layout"]["boundary_file"]
        page.click('[data-base="draw-cancel"]')
        corners([(0.2, 0.3), (0.8, 0.3), (0.8, 0.75), (0.2, 0.75)], twice=True)
        page.wait_for_function("() => /Three ways to begin/.test((document.querySelector('.baseways') || {}).innerText || '')", timeout=30_000)
        ring = json.loads((app.project / Project.open(app.project).s["layout"]["boundary_file"]).read_text(encoding="utf-8"))["features"][0]["geometry"]["coordinates"][0]
        assert len(ring) == 5                                                  # four corners, and the first again
        page.click('[data-base="desk"]')
        new_figures(page, "revision 1")
        # a stated distance from a point that is typed
        if not page.locator("#bt-m").is_visible():
            page.click('details[data-fold="base-stated"] > summary')
        page.click('[data-base="draw"][data-for="stated"]')
        page.click('[data-base="draw-type"]')
        lat, lon = ring[0][1], ring[0][0]
        page.fill("#bt-at", f"{lat:.6f}, {lon:.6f}")
        page.fill("#bt-place", "Corner (invented)")
        page.fill("#bt-m", "300")
        page.fill("#bt-who", "A neighbour (invented)")
        page.click('[data-base="stated"]')
        page.wait_for_selector("tr[data-stated]", timeout=60_000)
        assert "Corner (invented)" in page.inner_text("tr[data-stated]")
        assert not [f for f in page.faults if "400" not in f]                  # the refusal above is an answer, not a fault
        page.context.close()


def test_the_map_comes_into_view_when_a_point_is_asked_for_and_the_form_comes_back(ridge, chrome, tmp_path):
    """The form for a stated distance stands far below the map. "Choose a point on the map" used to leave the user between the
    two, with another card opened above."""
    inside = """q => { const m = document.querySelector('#main').getBoundingClientRect(), r = document.querySelector(q).getBoundingClientRect(); return r.top >= m.top - 1 && r.bottom <= m.bottom + 1; }"""
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url, width=1366, height=768)
        page.evaluate(HOOK)
        begin(page)
        drawn(page, "baseline")
        page.click('details[data-fold="base-stated"] > summary')
        page.locator('[data-base="stated"]').scroll_into_view_if_needed()
        assert not page.evaluate(inside, "#sitemap")                        # as far down as this the map is out of sight
        page.click('details[data-fold="base-stated"] [data-base="draw"]')
        on_screen.until(lambda: page.evaluate(inside, "#sitemap"), 10, "the map in view")
        assert not page.evaluate("document.querySelector('details[data-fold=\"base-add\"]').open")
        box = page.query_selector("#sitemap").bounding_box()
        page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.45)
        page.wait_for_selector("#bt-at")
        on_screen.until(lambda: page.evaluate(inside, "#bt-place") and page.evaluate(inside, "#bt-at"), 10, "the form in view again")
        assert page.evaluate("document.activeElement.id") == "bt-place" and re.fullmatch(r"-?\d+\.\d+, -?\d+\.\d+", page.input_value("#bt-at"))
        page.keyboard.type("Look-out (invented)")                           # its name is typed at once
        page.fill("#bt-m", "5000")
        page.fill("#bt-who", "Tourism board (invented)")
        page.click('[data-base="stated"]')
        on_screen.appears(page, app, "() => !!document.querySelector('tr[data-stated]')", 60, ".basefind")
        assert "5.0 km from Look-out (invented)" in page.inner_text(".basefind li") and page.faults == []
        # every scenario is checked against it: one that has another name since then is called by that name
        name = app.ask("state")["project"]["layouts"]["sets"][0]["name"]
        assert f"“{name}”" in page.inner_text(".basefind li")
        on_screen.go(page, "scenarios")
        page.click('[data-scn="rename-open"]')
        page.fill("#scn-rename", "Ridge line (invented)")
        page.click('[data-scn="rename"]')
        page.wait_for_function("() => /Renamed to/.test((window.__said || []).join(' '))")
        on_screen.go(page, "baseline")
        on_screen.appears(page, app, "() => /“Ridge line \\(invented\\)”/.test((document.querySelector('.basefind li') || {}).innerText || '')", 60, ".basefind")


def test_one_constraint_taken_out_shows_its_land_and_its_energy(ridge, chrome, tmp_path):
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        begin(page)
        was = (app.project / "project.json").read_bytes()
        page.locator('[data-base="out"]').first.click()
        page.wait_for_selector(".basewithout")
        text = page.inner_text(".basewithout")
        assert float(re.search(r"Land it frees\s+([\d.]+)", text).group(1)) > 0.5 and "Not worked out yet" in text
        page.click('[data-base="energy"]')
        on_screen.appears(page, app, "() => /turbines: .* with it, .* without/.test((document.querySelector('.basewithout') || {}).innerText || '')", 120, ".basewithout")
        text = page.inner_text(".basewithout")
        assert "GWh a year" in text and "a rule of thumb" in text and "Nothing in the project has changed" in text
        assert (app.project / "project.json").read_bytes() == was
        page.click('[data-base="out-close"]')
        assert page.locator(".basewithout").count() == 0 and not page.faults
        page.context.close()


def test_a_slow_answer_never_leaves_the_map_of_an_earlier_state(ridge, chrome, tmp_path):
    """The map of the project before its baseline arrives after the baseline is there: the page still ends with the map of now."""
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        drawn(page, "baseline")
        old, held, free = app.ask("sitemap"), [], []
        page.route("**/api/sitemap", lambda r: r.continue_() if free else held.append(r))
        page.click('[data-base="desk"]')
        new_figures(page, "revision 1")
        on_screen.until(lambda: len(held) > 1 or page.wait_for_timeout(50), 30, "the page did not ask for its map twice")
        held[0].fulfill(json=old)                                                      # the answer to the first question, late
        page.wait_for_timeout(800)
        free.append(True)
        for r in held[1:]:
            r.continue_()
        on_screen.appears(page, app, "() => !!window.__map && window.__map.el.isConnected && window.__map.data.layers.some(x => x.key === 'study_left')", 20, ".basepage")
        assert not page.faults
        page.context.close()


def test_a_click_is_not_lost_when_the_page_is_drawn_again_under_it(ridge, chrome, tmp_path):
    """The list of features arrives while the mouse button is down on another button: the click still counts."""
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        held = []
        page.route("**/api/study/look", lambda r: held.append(r) if '"features"' in (r.request.post_data or "") else r.continue_())
        on_screen.go(page, "baseline")
        page.click('[data-base="desk"]')
        new_figures(page, "revision 1")
        on_screen.until(lambda: held or page.wait_for_timeout(50), 30, "the page did not ask for its features")
        button = page.locator('[data-base="out"]').first
        button.scroll_into_view_if_needed()
        page.wait_for_timeout(300)
        box = button.bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        for r in held:
            r.continue_()
        page.wait_for_timeout(1000)
        page.mouse.up()
        page.wait_for_selector(".basewithout", timeout=10_000)
        page.wait_for_selector("tr[data-feature]", timeout=10_000)                     # and what had waited for the release is drawn
        assert not page.faults
        page.context.close()


def test_what_somebody_saw_becomes_the_field_baseline_and_its_record(ridge, chrome, tmp_path):
    from PIL import Image
    Image.new("RGB", (640, 480), "#88aacc").save(tmp_path / "home.jpg")
    with on_screen.Program(tmp_path / "u", shutil.copytree(ridge, tmp_path / "u" / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        begin(page)
        page.wait_for_selector('tr[data-feature="n201"]', timeout=30_000)
        page.select_option('tr[data-feature="n201"] [data-basec="is"]', "home")
        page.fill('tr[data-feature="n201"] [data-basec="note"]', "a family")
        page.fill('tr[data-feature="n201"] [data-basec="photo"]', str(tmp_path / "home.jpg"))
        page.select_option('tr[data-feature="n202"] [data-basec="is"]', "gone")
        page.fill("#bm-by", "A. Surveyor (invented)")
        page.fill("#bm-date", "2026-12-20")
        page.click('[data-base="mark"]')
        new_figures(page, "Field baseline")
        assert "1 feature seen on the ground" in page.inner_text(".basestate") and "1 gone" in page.inner_text(".basestate")
        text = page.inner_text(".basepage")
        homes = re.search(r"Homes, desk to field\s+(\d+) → (\d+)", text)
        assert re.search(r"Land left, desk to field\s+[\d.]+ → [\d.]+", text) and homes and int(homes[2]) == int(homes[1]) + 1
        assert (app.project / "constraints" / "photos" / "n201.jpg").is_file()
        page.click('[data-base="record"]')
        on_screen.appears(page, app, "() => /docx/.test((document.querySelector('.basefiles') || {}).innerText || '')", 120, ".basefiles")
        page.click('[data-base="write"]')
        on_screen.appears(page, app, "() => /assessment\\.csv/.test((document.querySelector('.basefiles') || {}).innerText || '')", 60, ".basefiles")
        for a in page.locator(".basefiles a").all():
            assert page.evaluate("u => fetch(u).then(r => r.status)", a.get_attribute("href")) == 200
        assert not page.faults
        page.context.close()


def test_the_page_uses_its_space_at_every_width(ridge, chrome, tmp_path):
    from bohemian_wind import baselines
    from bohemian_wind.project import Project
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    p = Project.open(folder)
    baselines.start_desk(p, demo.map_answer(), log=lambda m: None)
    baselines.add_stated(p, {"feature": "n315", "distance_m": 5000, "who": "Heritage office (invented)", "role": "authority", "date": "2026-10-05", "document": "Letter 12"})
    wrong = []
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        for width in WIDTHS:
            for theme in ("light", "dark"):
                page = on_screen.page_of(chrome, app.url, width, HEIGHT[width], theme)
                on_screen.go(page, "baseline")
                new_figures(page)
                page.wait_for_selector("tr[data-feature]", timeout=30_000)
                at = f"{width} px, {theme}"
                if page.evaluate(FILLED) < 0.5:
                    wrong.append(f"{at}: the page is more than half empty")
                for fold in ("base-add", "base-profile", "base-stated", "base-absent", "base-history"):
                    page.click(f'details[data-fold="{fold}"] > summary')
                page.click('tr[data-cat="stream"] [data-base="edit"]')
                page.click('tr[data-empty="military"] [data-base="say"]')
                page.locator('[data-base="out"]').first.click()
                page.wait_for_selector(".basewithout")
                page.wait_for_timeout(200)
                wrong += [f"{at}: {f}" for f in page.evaluate(FAULTS, keys())] + [f"{at}: {f}" for f in page.faults]
                page.context.close()
    assert not wrong, f"{len(wrong)} faults:\n" + "\n".join(wrong[:60])
