"""What the guide, the foot line and the controls on a map say, and when.

Reference cases, on a public demonstration: the foot line names the background of the maps before any map is drawn, and asks
for nothing; the card "Worth looking into" gives a question of the chosen task or does not stand there; "in any order" is said
only where there are three modules or more; a calculation at work is not offered again; the overview does not list the twelve
modules a third time; on a narrow map the list of backgrounds is whole and the place under the pointer stands clear of the
credit line; the setup program's last page names the company as its first one does.
Run: python -m pytest tests/test_the_guide_the_foot_line_and_narrow_maps.py -q"""
import re
import shutil
from pathlib import Path

import pytest

import on_screen
from bohemian_wind import demos, review, workflows
from test_map_background import TileServer
from test_one_map_on_every_page import CUT, drawn

REPO = Path(__file__).resolve().parents[1]
ORDER = "in any order"


@pytest.fixture(scope="module")
def sujawal(tmp_path_factory):
    """The public demonstration with its five calculations: homes over a flicker limit, a whole year, corrected to the long term."""
    p = demos.create("pakistan-sujawal", tmp_path_factory.mktemp("site") / "sujawal", log=lambda m: None)
    for calc in workflows.CALCS:
        p.run(calc, log=lambda m: None)
    return p


@pytest.fixture(scope="module")
def chrome():
    with on_screen.browser() as b:
        yield b


def test_each_task_asks_only_what_is_its_own(sujawal, tmp_path):
    o = review.overview(sujawal)
    by = o["next_by_task"]
    assert o["next"]["rule"] == "flicker_over" and set(by) == set(workflows.KEYS)
    assert by["measure"] is None and by["flow"] is None                                # nothing open about the wind: no card
    assert by["impact"]["rule"] == "flicker_over" and by["farm"] == by["compare"] == o["next"]       # these two hold "What is still open"
    first = by["explore"]
    assert first["rule"] == "unknown" and "Land rights" in first["what"] and "Grid connection" not in first["what"] and "Grid connection" in o["also"][0]["what"]
    early = demos.create("zambia-mpika", tmp_path / "Mpika", log=lambda m: None)
    early.run("data", log=lambda m: None)
    by = review.overview(early)["next_by_task"]
    assert by["measure"]["rule"] == by["flow"]["rule"] == by["farm"]["rule"] == "no_longterm"
    assert by["impact"]["rule"] == "unknown" and not re.search("Land rights|Grid", by["impact"]["what"])


def test_every_rule_and_every_topic_has_its_place():
    from bohemian_wind import decide, modules
    rules = {r[0] for r in review.NEXT_RULES}
    assert rules == set(review.RULE_MODULES) | set(review.RULE_CALC) | set(review.SEVERAL)
    assert set(review.TOPIC_MODULES) == set(decide.TOPIC_KEYS)
    assert {m for v in (*review.RULE_MODULES.values(), *review.TOPIC_MODULES.values()) for m in v} <= set(modules.KEYS)
    assert set(review.RULE_CALC.values()) <= set(workflows.CALCS)


@pytest.mark.screen
@pytest.mark.parametrize("choice, words", [("streets", "Streets from OpenStreetMap, from the internet"), ("own", "My own map source, from the internet"), ("terrain", "Map background: terrain only")])
def test_the_foot_line_is_right_before_any_map_is_drawn(sujawal, chrome, tmp_path, choice, words):
    with TileServer() as tiles, on_screen.Program(tmp_path, shutil.copytree(sujawal.folder, tmp_path / "projects" / "s"), BOHEMIAN_WIND_TILES=tiles.template, **CUT) as app:
        app.ask("background", {"choice": choice, "address": tiles.address + "/{z}/{x}/{y}", "credit": "© A survey office"} if choice == "own" else {"choice": choice})
        page = on_screen.page_of(chrome, app.url, 1920, 1000)
        on_screen.go(page, "reports")
        page.wait_for_selector("#main .reports-page")
        assert not page.query_selector("#sitemap")
        foot = page.inner_text("#foot")
        assert words in foot and ("terrain only" in foot) == (choice == "terrain"), foot
        assert tiles.asked == []                                                       # it is said, and nothing is asked for
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_the_guide_keeps_to_the_chosen_task(sujawal, chrome, tmp_path):
    folder = shutil.copytree(sujawal.folder, tmp_path / "projects" / "s")
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.click('[data-top="guide"]')
        page.wait_for_selector(".gw-next")
        assert "shadow flicker" in page.inner_text(".gw-next") and ORDER in page.inner_text(".gw-intro")
        # the overview shows the modules itself: here they are one line, until the user opens it
        assert page.inner_text(".gw-list > summary") == "The 12 modules of this task" and not page.is_visible(".gm")
        page.click(".gw-list > summary")
        assert page.is_visible(".gm") and page.locator(".gm").count() == 12
        on_screen.go(page, "reports")
        page.wait_for_selector("#main .reports-page")
        assert page.is_visible(".gm") and not page.query_selector(".gw-list")          # on every other page they stand open
        on_screen.go(page, "home")
        page.wait_for_selector(".gw-list")
        assert page.is_visible(".gm")                                                  # and what the user opened stays open
        page.select_option("#gw-pick", "measure")
        page.wait_for_function("document.querySelectorAll('.gm').length === 1")
        page.wait_for_function("document.querySelector('#still-open') !== null")       # the project's questions have been read
        assert not page.query_selector(".gw-next")
        assert page.inner_text(".gw-list > summary") == "The module of this task" and ORDER not in page.inner_text(".gw-intro")
        page.select_option("#gw-pick", "flow")
        page.wait_for_function("document.querySelectorAll('.gm').length === 2")
        card = page.inner_text(".gw-next")                                             # this task has a comparison of its own that nobody has run
        assert ORDER not in page.inner_text(".gw-intro") and "Not there yet" in card and "Model comparison" in card
        page.select_option("#gw-pick", "impact")
        page.wait_for_function("(document.querySelector('.gw-next') || {}).innerText.includes('shadow flicker')")
        assert "Worth looking into" in page.inner_text(".gw-next")
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_a_calculation_at_work_is_not_offered_again(chrome, tmp_path):
    p = demos.create("pakistan-sujawal", tmp_path / "projects" / "s", log=lambda m: None)
    workflows.choose(p, "farm")
    for calc in ("data", "longterm"):
        p.run(calc, log=lambda m: None)
    job = {"id": 1, "steps": ["map", "layout"], "titles": ["Wind map", "Layout and energy"], "stop": "now", "stopping": False, "current": "map", "done": [], "status": "running", "tool": None, "log": [], "seconds": 3.0}
    with on_screen.Program(tmp_path, p.folder, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.click('[data-top="guide"]')
        page.wait_for_selector(".gw-next")
        card = page.inner_text(".gw-next")
        assert "Not there yet" in card and "Wind map" in card and page.locator(".gw-next button").count() == 1

        def at_work(route):
            body = route.fetch().json()
            route.fulfill(status=200, json={**body, "job": job})
        page.route("**/api/state", at_work)
        page.route("**/api/job*", lambda r: r.fulfill(status=200, json={**job, "log": []}))
        page.reload()
        page.wait_for_function("() => /Working: /.test(document.querySelector('#foot').innerText)", timeout=60_000)
        page.wait_for_selector(".gw-next")
        card = page.inner_text(".gw-next")
        assert "Being calculated" in card and "Wind map" in card and "Not there yet" not in card
        assert page.locator(".gw-next button").count() == 0
        assert not page.faults
        page.context.close()


# the list of backgrounds beside the width it needs for its longest entry; the controls in one row; the place under the pointer and the credit line
CONTROLS = """() => { const el = document.querySelector('#sitemap'), s = el.querySelector('.bm-bg select'), c = s.cloneNode(false), box = e => e.getBoundingClientRect();
  c.style.width = c.style.maxWidth = 'none'; c.style.width = 'auto'; c.appendChild(s.selectedOptions[0].cloneNode(true)); s.parentNode.appendChild(c); const needs = c.offsetWidth; c.remove();
  const p = box(el.querySelector('.bm-read')), q = box(el.querySelector('.leaflet-control-attribution')), m = box(el);
  return { map: el.clientWidth, list: s.offsetWidth, needs, rows: el.querySelector('.bm-bar').offsetHeight, place: p.width > 0, inside: p.left >= m.left && p.right <= m.right + 0.5,
    over: !(p.right <= q.left || p.left >= q.right || p.bottom <= q.top || p.top >= q.bottom) }; }"""


@pytest.mark.screen
def test_the_controls_of_a_narrow_map_are_whole(sujawal, chrome, tmp_path):
    with TileServer() as tiles, on_screen.Program(tmp_path, shutil.copytree(sujawal.folder, tmp_path / "projects" / "s"), BOHEMIAN_WIND_TILES=tiles.template, **CUT) as app:
        for choice in ("terrain", "streets", "own"):
            app.ask("background", {"choice": choice, "address": tiles.address + "/{z}/{x}/{y}", "credit": "© A survey office with a long name, licence 12 of 2026"} if choice == "own" else {"choice": choice})
            for width in (800, 1024, 1366):
                page = on_screen.page_of(chrome, app.url, width, 800)
                page.evaluate("() => { const make = window.BWMap.create; window.BWMap.create = (...a) => (window.__map = make(...a)); }")
                for view in ("mod:land", "mod:environment", "sitemap"):
                    drawn(page, view)
                    at = page.locator("#sitemap").bounding_box()
                    page.mouse.move(at["x"] + at["width"] / 2, at["y"] + at["height"] / 2)
                    page.wait_for_function("() => document.querySelector('#sitemap .bm-read').textContent !== ''")
                    seen = page.evaluate(CONTROLS)
                    assert seen["list"] >= seen["needs"] and seen["rows"] <= 32, (choice, width, view, seen)
                    assert seen["place"] and seen["inside"] and not seen["over"], (choice, width, view, seen)
                if width == 1024:                                                      # narrower still: short names, and they come back
                    for w, name in ((340, "Streets"), (420, "Streets"), (500, "Streets" if choice == "own" else "Streets (OpenStreetMap)"), (640, "Streets (OpenStreetMap)")):
                        page.evaluate("w => { document.querySelector('#sitemap').style.width = w + 'px'; }", w)
                        page.wait_for_function("n => [...document.querySelectorAll('.bm-bg option')].some(o => o.textContent === n)", arg=name)
                        seen = page.evaluate(CONTROLS)
                        assert seen["list"] >= seen["needs"] and (seen["rows"] <= 32 or w == 340), (choice, w, seen)
                assert not page.faults
                page.context.close()


def test_the_last_page_of_the_setup_names_the_company_in_full():
    """The name comes from the one place that the setup program takes it from, and the committed picture was drawn with it: its line is
    as wide as that name needs (the shorter name of before took 106 of the 202 pixels)."""
    from PIL import Image, ImageChops
    iss = (REPO / "packaging" / "windows" / "installer.iss").read_text(encoding="utf-8")
    assert re.search(r'^#define AppPublisher "(.+)"', iss, re.M).group(1) == "Bohemian Renewables Kenya"
    assert "Bohemian Renewables" not in (REPO / "packaging" / "windows" / "make_images.py").read_text(encoding="utf-8")
    for pct, scale in ((100, 1), (200, 2)):
        im = Image.open(REPO / "packaging" / "windows" / f"wizard-panel-{pct}.bmp").convert("L").crop((0, 350 * scale, 202 * scale, 368 * scale))
        left, _, right, _ = ImageChops.difference(im, Image.new("L", im.size, im.getpixel((0, 0)))).getbbox()
        assert 125 * scale < right - left < 190 * scale and abs(left + right - 202 * scale) <= 3 * scale, (pct, left, right)
