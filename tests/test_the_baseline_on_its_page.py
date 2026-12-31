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
import ridge_register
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
        page.wait_for_function("t => { const b = document.querySelector('.basepage'); return !!b && !b.classList.contains('late') && !!b.querySelector('.bparts') && b.querySelector('.basestate').textContent.includes(t); }", arg=what, timeout=60_000)
    except Exception as e:
        shown = page.evaluate("""() => { const b = document.querySelector('.basepage'), t = q => ((document.querySelector(q) || {}).innerText || '').slice(0, 500);
            return { page: b ? b.className : 'not there', state: t('.basestate'), work: t('.workcard'), wrong: t('[role=alert]'), button: t('[data-base="mark"]'), said: window.__said || [] }; }""")
        raise AssertionError(f"no new figures ({what!r}) after 60 s: {shown}; faults: {page.faults}") from e


def part(page, key: str) -> None:
    """One of the seven parts of the page. The page remembers the last one."""
    page.click(f'.bparts [data-key="{key}"]')
    page.wait_for_selector(f".basepage.part-{key}")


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
        assert text.index("nobody has checked it on the ground") < text.index("First to look at") < text.index("What costs the most")
        seen = drawn(page, "baseline")
        assert seen["ink"] > 100 and seen["turbines"] == 10 and "study_left" in seen["on"]
        on_screen.show(page, "table")                                          # the lists stand on the canvas, in place of the map
        assert "What takes the land" in page.inner_text(".canvas")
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
        part(page, "rules")
        if not page.locator("#bt-m").is_visible():
            page.click('details[data-fold="base-stated"] > summary')
        page.fill("#bt-feature", "A01")
        page.fill("#bt-m", "5000")
        page.fill("#bt-who", "Tourism board (invented)")
        page.fill("#bt-doc", "Letter 12")
        page.click('[data-base="stated"]')
        page.wait_for_selector("tr[data-stated]", timeout=60_000)
        new_figures(page)
        part(page, "there")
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
        part(page, "rules")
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
        part(page, "rules")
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


def test_a_place_can_be_chosen_while_the_map_is_brought_up_to_date(ridge, chrome, tmp_path):
    """Found on 31 December 2026 on a slow computer: the map of a moment ago stays there until the new one is ready, and a click on it for a
    place was lost without a word. The place counts now, and an outline that was begun goes on when the new map comes."""
    slow = """() => { const f = window.fetch; window.__hold = []; window.fetch = async (u, o) => { if (/\\/api\\/sitemap/.test(String(u))) await new Promise(d => window.__hold.push(d)); return f(u, o); }; }"""
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url, width=1366, height=900)
        page.evaluate(HOOK)
        drawn(page, "baseline")
        page.evaluate(slow)
        page.click('[data-base="desk"]')
        new_figures(page, "revision 1")
        page.wait_for_selector("#sitemap .map-wait")
        press = lambda fx, fy: (lambda box: page.mouse.click(box["x"] + box["width"] * fx, box["y"] + box["height"] * fy))(page.query_selector("#sitemap").bounding_box())      # noqa: E731
        if not page.locator('.baseways [data-base="draw"]').first.is_visible():
            page.click('details[data-fold="base-add"] > summary')
        page.click('.baseways [data-base="draw"][data-kind="polygon"]')
        page.wait_for_function("() => document.querySelector('#sitemap .leaflet-container, #sitemap.leaflet-container').classList.contains('drawing')")
        page.query_selector("#sitemap").scroll_into_view_if_needed()
        press(0.40, 0.40)
        press(0.60, 0.40)
        assert page.evaluate("() => !!document.querySelector('#sitemap .map-wait')")                 # both on the map of a moment ago
        page.wait_for_function("() => { window.__hold.splice(0).forEach(d => d()); return !document.querySelector('.map-wait'); }", timeout=30_000)
        press(0.55, 0.62)
        page.click('[data-base="draw-finish"]')
        page.wait_for_selector("#ba-coords")
        assert len(re.findall(r"-?\d+\.\d+\s*,\s*-?\d+\.\d+", page.input_value("#ba-coords"))) == 3 and not page.faults
        page.context.close()


def test_the_map_comes_into_view_when_a_point_is_asked_for_and_the_form_comes_back(ridge, chrome, tmp_path):
    """The restrictions are a list, and it stands where the map would. "Choose a point on the map" brings the map, and the form comes back
    with the point in it, with no other form opened."""
    inside = """q => { const m = document.querySelector('#main').getBoundingClientRect(), x = document.querySelector(q), r = x && x.getBoundingClientRect(); return !!r && r.height > 0 && r.top >= m.top - 1 && r.bottom <= m.bottom + 1; }"""
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url, width=1366, height=768)
        page.evaluate(HOOK)
        begin(page)
        drawn(page, "baseline")
        part(page, "rules")
        page.click('details[data-fold="base-stated"] > summary')
        assert page.locator(".canvas-body.in-table").count() == 1 and not page.evaluate(inside, "#sitemap")
        page.evaluate("() => document.querySelector('details[data-fold=\"base-stated\"] [data-base=\"draw\"]').click()")
        on_screen.until(lambda: page.evaluate(inside, "#sitemap"), 10, "the map in view")
        assert page.locator('details[data-fold="base-add"]').count() == 0       # no other form opened above
        box = page.query_selector("#sitemap").bounding_box()
        page.mouse.click(box["x"] + box["width"] * 0.5, box["y"] + box["height"] * 0.45)
        page.wait_for_selector("#bt-at")
        on_screen.until(lambda: page.evaluate(inside, "#bt-place") and page.evaluate(inside, "#bt-at"), 10, "the form in view again")
        assert page.evaluate("document.activeElement.id") == "bt-place" and re.fullmatch(r"-?\d+\.\d+, -?\d+\.\d+", page.input_value("#bt-at"))
        page.keyboard.type("Look-out (invented)")                           # its name is typed at once
        page.fill("#bt-m", "5000")
        page.fill("#bt-who", "Tourism board (invented)")
        page.click('[data-base="stated"]')
        on_screen.appears(page, app, "() => !!document.querySelector('tr[data-stated]')", 60, ".basepage")
        new_figures(page)
        part(page, "there")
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


def test_the_page_says_what_a_feature_is_and_where_and_which_turbine_stands_outside(ridge, chrome, tmp_path):
    """A map on which nothing has a name, and a layout whose first turbine stands outside the project area."""
    from bohemian_wind import baselines
    from bohemian_wind.project import Project
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    p = Project.open(folder)
    pos = p.result("layout")["positions"]
    west = min(q[1] for q in baselines._area(p).project_area[0][0]) - 0.003                      # noqa: SLF001
    places = [[west if k == 0 else q["lon"], q["lat"]] for k, q in enumerate(pos)]
    (folder / "constraints" / "mine.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": q["id"]}, "geometry": {"type": "Point", "coordinates": at}} for q, at in zip(pos, places)]}), encoding="utf-8")
    p.update("layout", {"positions_file": "constraints/mine.geojson"})
    p.run("layout", log=lambda m: None)
    bare = json.loads(json.dumps(demo.map_answer()))
    for e in bare["elements"]:
        for k in ("name", "name:en", "ref"):
            (e.get("tags") or {}).pop(k, None)
    baselines.start_desk(p, bare, log=lambda m: None)
    ids = {i.id for i in p.baseline().items}
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        on_screen.go(page, "baseline")
        new_figures(page, "revision 1")
        on_screen.show(page, "table")
        page.wait_for_selector("tr[data-feature]", timeout=30_000)
        # the turbine outside is the first thing said, and the list says how far
        first = page.locator(".basefind li").first
        assert first.get_attribute("data-finding") == "turbines_outside" and pos[0]["id"] in first.inner_text() and "outside the project area" in first.inner_text()
        page.click('details[data-fold="base-turbines"] > summary')
        row = page.locator('details[data-fold="base-turbines"] tbody tr').first.inner_text()
        assert row.startswith(pos[0]["id"]) and "outside the project area, " in row and "from its edge" in row
        # one figure for the project area: the tile, the open point, the table of owners
        text = page.inner_text(".basepage")
        size = re.search(r"Project area\s+([\d.,]+)\s*km²", text).group(1)
        assert page.inner_text('[data-open="tenure"]').count(f"({size} km²)") == 1 and size in page.inner_text(".basetab.land tbody tr").split()
        # the feature that costs the most, and the button beside it
        costly = page.locator("[data-costly]")
        assert re.search(r"of the middle of the site", costly.inner_text()) and costly.get_attribute("data-costly") in ids
        button = page.locator('[data-base="out"][data-key^="feature:"]').first
        assert not any(i in button.inner_text() for i in ids) and "of the middle of the site" in button.get_attribute("aria-label")
        button.click()
        page.wait_for_selector(".basewithout")
        assert "of the middle of the site" in page.inner_text(".basewithout h2")
        # nowhere on the page does an ID stand as a name: in bold, in a heading, on a button, in a choice
        shown = page.evaluate("() => [...document.querySelectorAll('.basepage b, .basepage h2, .basepage h3, .basepage button, .basepage summary, .basepage option')].map(x => x.textContent.trim())")
        assert len(shown) > 80 and not [x for x in shown if x in ids or re.fullmatch(r"(Only|Without:?) (\S+)", x) and x.split()[-1] in ids]
        for row in page.locator("tr[data-feature]").all():
            words = row.locator("td").first.inner_text()
            assert row.get_attribute("data-feature") in words and "of the middle of the site" in words
        # and on the map: what it is, with the ID under it
        on_screen.show(page, "map")
        on_screen.appears(page, app, "() => !!window.__map && window.__map.el.isConnected && window.__map.data.layers.some(x => x.key === 'baseline:building_unknown')", 60, ".basepage")      # it comes after the list
        told = page.evaluate("""() => { const x = window.__map.data.layers.find(q => q.key === 'baseline:building_unknown'); return x.features.map(f => [f.properties.name, f.properties.category, f.properties.id]); }""")
        assert told and all(n == "" and c == "Building, use not known" and i in ids for n, c, i in told)
        assert not page.faults
        page.context.close()


def test_the_screening_calls_a_home_as_the_baseline_does_and_the_map_finds_it(ridge, chrome, tmp_path):
    from bohemian_wind import baselines
    from bohemian_wind.project import Project
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    p = Project.open(folder)
    baselines.start_desk(p, demo.map_answer(), log=lambda m: None)
    p.update("environment", {"noise_limit_dba": 40})                              # some homes over the level, some near it
    for s in ("layout", "environment"):
        p.run(s, log=lambda m: None)
    homes = p.result("environment")["noise"]["receptors"]
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        drawn(page, "environment")
        page.click('.canvas [data-canvas="table"]')
        for want in (next(h for h in homes if h["over_limit"]), next(h for h in homes if not h["over_limit"] and h["called"])):
            row = page.locator(f'.canvas tr[data-sel="home:{want["name"]}"]')
            words = row.locator("td").first.inner_text()
            assert words.startswith(want["called"] or want["what"]) and want["where"] in words and want["name"] in words
            row.click()
            assert page.locator("#inspector h3").first.inner_text() == (want["called"] or want["what"]) and want["where"] in page.inner_text("#inspector")
            page.click('.canvas [data-canvas="map"]')
            page.wait_for_function("""id => { const m = window.__map, at = []; if (!m || !m.el.isConnected) return false;
                m.map.eachLayer(l => { if (l._pts && l._sel >= 0) at.push(l._pts[l._sel]); }); return at.some(p => p[2] === id && typeof p[3] === 'number'); }""", arg=want["name"], timeout=20_000)
            page.click('.canvas [data-canvas="table"]')
        assert not page.faults
        page.context.close()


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
        on_screen.show(page, "table")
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
        on_screen.show(page, "table")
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


PARTS = ("there", "ask", "studies", "rules", "layout", "stops", "standards")


def test_the_page_uses_its_space_at_every_width(ridge, chrome, tmp_path):
    """The seven parts at every width, light and dark, with a register of nine entries and every fold open: nothing cut, no sideways
    scroll, no internal name."""
    from bohemian_wind import baselines, confidential
    from bohemian_wind.project import Project
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    p = Project.open(folder)
    baselines.start_desk(p, demo.map_answer(), log=lambda m: None)
    baselines.add_stated(p, {"feature": "n315", "distance_m": 5000, "who": "Heritage office (invented)", "role": "authority", "date": "2026-10-05", "document": "Letter 12"})
    ridge_register.fill(p)
    confidential.set_feature(p, "n315", "area")
    wrong = []
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        for width in WIDTHS:
            for theme in ("light", "dark"):
                page = on_screen.page_of(chrome, app.url, width, HEIGHT[width], theme)
                on_screen.go(page, "baseline")
                new_figures(page)
                for key in PARTS:
                    part(page, key)
                    at = f"{key}, {width} px, {theme}"
                    if page.evaluate(FILLED) < 0.5:
                        wrong.append(f"{at}: the page is more than half empty")
                    if key in ("there", "layout"):                      # these two open with the map, and their lists stand behind it
                        page.wait_for_selector("#sitemap .leaflet-container, #sitemap.leaflet-container", timeout=30_000)
                        wrong += [f"{at}, map: {f}" for f in page.evaluate(FAULTS, keys())]
                        on_screen.show(page, "table")
                    if key == "there":
                        page.wait_for_selector("tr[data-feature]", timeout=30_000)
                    if key == "there":
                        page.click('tr[data-cat="stream"] [data-base="edit"]')
                        page.evaluate("() => document.querySelector('details[data-fold=\"base-absent\"] > summary').click()")
                        page.click('tr[data-empty="military"] [data-base="say"]')
                        page.locator('[data-base="out"]').first.click()
                        page.wait_for_selector(".basewithout")
                    if key == "rules":
                        page.click('[data-base="rule-new"]')
                        page.select_option("#rr-limit", "operating")
                        page.wait_for_selector("#rr-months")
                        page.locator('[data-base="settle"]').first.click()
                    page.evaluate("() => document.querySelectorAll('.basepage details:not([open]) > summary').forEach(s => s.click())")
                    page.wait_for_timeout(200)
                    wrong += [f"{at}: {f}" for f in page.evaluate(FAULTS, keys())] + [f"{at}: {f}" for f in page.faults]
                page.context.close()
    assert not wrong, f"{len(wrong)} faults:\n" + "\n".join(wrong[:60])
