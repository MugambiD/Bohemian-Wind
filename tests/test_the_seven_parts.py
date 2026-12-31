"""The seven parts of Environmental and social screening as a person uses them, in the browser and with the network cut: a restriction
entered, drawn, changed and settled; a distance asked, held and left open; a published value tried; questions with their papers; the
Restrictions record; and the module's page that leads to each part."""
import os
import re
import shutil
from contextlib import contextmanager
from datetime import date
from pathlib import Path

import pytest

import on_screen
import ridge_register
from bohemian_wind import baselines, demo, modules
from bohemian_wind.project import Project
from test_one_map_on_every_page import CUT, HOOK, drawn
from test_the_baseline_on_its_page import new_figures, part

pytestmark = pytest.mark.screen
quiet = lambda m: None      # noqa: E731


@pytest.fixture(scope="module")
def ridge(tmp_path_factory) -> Path:
    """The invented ridge with a desk baseline and a filled register."""
    if os.environ.get("BW_TEST_FINISHED"):
        p = Project.open(shutil.copytree(Path(os.environ["BW_TEST_FINISHED"]) / "demo-ridge", tmp_path_factory.mktemp("ridge") / "demo-ridge"))
    else:
        p = demo.create(tmp_path_factory.mktemp("ridge") / "demo-ridge", today=date(2026, 11, 18))
        for s in ("data", "longterm", "map", "layout", "environment"):
            p.run(s, log=quiet)
    baselines.start_desk(p, demo.map_answer(), log=quiet)
    ridge_register.fill(p)
    return p.folder


@pytest.fixture(scope="module")
def chrome():
    with on_screen.browser() as b:
        yield b


def opened(chrome, app, key: str = "there"):
    page = on_screen.page_of(chrome, app.url)
    page.evaluate(HOOK)
    on_screen.go(page, "baseline")
    new_figures(page)
    part(page, key)
    return page


@contextmanager
def change(page):
    """What is clicked in here changes the project: the page has asked for the new figures, and shows them."""
    with page.expect_response(lambda r: r.url.split("?")[0].endswith("/api/study") and r.request.method == "GET", timeout=60_000):
        yield
    new_figures(page)


def test_the_modules_page_leads_to_each_of_the_seven_parts(ridge, chrome, tmp_path):
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        on_screen.go(page, "mod:environment")
        want = [(k, t) for k, t, _ in modules.ENVIRONMENT_PARTS]
        assert page.locator(".mpart h2").all_inner_texts() == [t for _, t in want]
        for k, t in want:
            on_screen.go(page, "mod:environment")
            page.click(f'.mpart [data-part="{k}"]')
            new_figures(page)
            now = page.locator(".bparts [aria-current]")
            assert now.count() == 1 and now.inner_text() == t and page.locator(f".basepage.part-{k}").count() == 1
            assert page.locator(".bparts button").all_inner_texts() == [x for _, x in want]
            assert "nobody has checked it on the ground" in page.inner_text(".basestate") and "not say that anything the law asks for has been done" in page.inner_text(".outside")
        # every calculation and tool of the module is reached from its part
        for k, _, items in modules.ENVIRONMENT_PARTS:
            if k in ("studies", "stops"):
                part(page, k)
                assert {f"{i}" for i in items} <= {e.get_attribute("data-go") for e in page.locator(".basepage [data-go]").all()}, k
        # the list of tasks at the left opens the page at its first part
        on_screen.rail(page)
        page.click("#rail [data-go='baseline']")
        new_figures(page)
        assert page.locator(".basepage.part-there").count() == 1 and not page.faults
        page.context.close()


def test_no_part_says_a_word_of_a_verdict_and_the_notice_stands_on_each(ridge, chrome, tmp_path):
    from test_standards_and_promises import words_against_us
    with on_screen.Program(tmp_path, shutil.copytree(ridge, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = opened(chrome, app)
        for k, _, _ in modules.ENVIRONMENT_PARTS:
            part(page, k)
            page.evaluate("() => document.querySelectorAll('.basepage details:not([open]) > summary').forEach(s => s.click())")
            page.wait_for_timeout(150)
            text = page.inner_text("body")
            assert not words_against_us(text), (k, words_against_us(text)[:3])
            assert "Not for financing decisions" in text and "It is not an environmental impact assessment" in text, k
            assert not re.search(r"takes alone|energy alone|environmental studies(?!: what they rule out)", text, re.I), k
            if "Land left" in text:                                             # wherever it stands, so does the number of distances not known
                assert "distances not known" in text, k
        page.context.close()


def test_a_restriction_is_entered_drawn_changed_and_settled(ridge, chrome, tmp_path):
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    first = Project.open(folder).result("layout")["positions"][0]
    baseline = (folder / Project.open(folder).s["layout"]["baseline_file"]).read_bytes()
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = opened(chrome, app, "rules")
        n = page.locator("tr[data-rule]").count()
        page.click('[data-base="rule-new"]')
        page.select_option("#rr-limit", "height")
        page.select_option("#rr-form", "surface")
        page.fill("#rr-name", "Approach surface (invented)")
        page.fill("#rr-height_m", "1450")
        page.select_option("#rr-datum", "sea")
        page.click('#rule-form [data-base="draw"][data-kind="polygon"]')                       # the map comes into view; the coordinates are typed
        assert page.locator(".canvas-body.in-map").count() == 1 and page.locator("#rr-name").count() == 0      # the map stands where the list did
        page.click('[data-base="draw-type"]')
        assert page.input_value("#rr-name") == "Approach surface (invented)" and page.input_value("#rr-height_m") == "1450"      # nothing typed is lost
        page.fill("#rr-at", "; ".join(f"{q[0]:.6f}, {q[1]:.6f}" for q in ridge_register.around((first["lat"], first["lon"]), 500, 4)))
        page.click('[data-base="rule-put"]')                                                  # refused: who set it is missing. What was typed stays
        page.wait_for_function("() => /Say who set it/.test((window.__said || []).join(' '))", timeout=10_000)
        assert page.input_value("#rr-at").count(";") == 3
        page.fill("#rr-office", "Aviation office (invented)")
        page.fill("#rr-paper", "Letter 5")
        with change(page):
            page.click('[data-base="rule-put"]')
        row = page.locator("tr[data-rule]", has_text="Approach surface (invented)")
        on_screen.until(lambda: row.evaluate("e => { const m = document.getElementById('main').getBoundingClientRect(), r = e.getBoundingClientRect(); return r.top >= m.top && r.top < m.bottom; }"), 10, "the new entry in view")
        text = row.inner_text()
        assert page.locator("tr[data-rule]").count() == n + 1 and "nothing higher than 1,450 m above sea level" in text and "Letter 5" in text and first["id"] in text and "Not kept" in text
        # on the map it is a layer of its own
        layers = drawn(page, "baseline")["on"]
        assert {"restrictions", "restrictions_not_kept", "restrictions_open"} <= set(layers)
        part(page, "rules")
        row = page.locator("tr[data-rule]", has_text="Approach surface (invented)")
        # changed: what stood there before can be read
        row.locator('[data-base="rule-edit"]').click()
        assert page.input_value("#rr-height_m") == "1450" and page.input_value("#rr-form") == "surface"
        page.fill("#rr-height_m", "1500")
        with change(page):
            page.click('[data-base="rule-put"]')
        assert "1,500 m" in page.locator("tr[data-rule]", has_text="Approach surface (invented)").inner_text()
        page.click('details[data-fold="base-changes"] > summary')
        assert "nothing higher than 1,450 m above sea level" in page.inner_text('details[data-fold="base-changes"]')
        # settled: only with the paper
        row = page.locator("tr[data-rule]", has_text="Approach surface (invented)")
        row.locator('[data-base="settle"]').click()
        page.select_option("#se-status", "superseded")
        page.click('[data-base="settle-save"]')
        page.wait_for_function("() => /Name the paper/.test((window.__said || []).join(' '))", timeout=10_000)
        page.fill("#se-paper", "Letter 6")
        with change(page):
            page.click('[data-base="settle-save"]')
        text = page.locator("tr[data-rule]", has_text="Approach surface (invented)").inner_text()
        assert "Superseded" in text and "takes nothing" in text
        # an empty table to fill in, from the page itself
        page.click('[data-base="rule-table"]:not([data-key])')
        page.wait_for_selector(".baseways .basefiles a")
        got = page.evaluate("u => fetch(u).then(r => r.text())", page.locator(".baseways .basefiles a").get_attribute("href"))
        assert {"name", "limited", "form", "paper"} <= set(got.lstrip("\ufeff").splitlines()[0].split(","))
        assert (folder / Project.open(folder).s["layout"]["baseline_file"]).read_bytes() == baseline      # the baseline is never written to
        assert not [f for f in page.faults if "400" not in f]
        page.context.close()


def test_a_distance_is_asked_held_left_open_or_tried(ridge, chrome, tmp_path):
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    p = Project.open(folder)
    first = p.result("layout")["positions"][0]
    at = ridge_register.off((first["lat"], first["lon"]), 1500, 800)
    baselines.add_feature(p, {"kind": "point", "coords": [at], "category": "biodiversity", "name": "Roost (invented)", "source": "Google Earth", "date": "2026-12-01"})
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = opened(chrome, app, "ask")
        row = lambda k: page.locator(f'tr[data-asked="{k}"]').inner_text()      # noqa: E731
        assert "Not known: ask" in row("cemetery") and "the families and the community" in row("cemetery")
        # hold a working distance of one's own, then leave it open again
        page.click('tr[data-asked="cemetery"] [data-base="edit"]')
        page.fill("#bd-m", "150")
        with change(page):
            page.click('[data-base="distance"]')
        assert "150 m" in row("cemetery") and "Not known" not in row("cemetery")
        with change(page):
            page.click('tr[data-asked="cemetery"] [data-base="leave-open"]')
        assert "Not known: ask" in row("cemetery")
        # a published value is tried: the project does not change, and the value names its source
        was = (folder / "project.json").read_bytes()
        page.click('tr[data-asked="biodiversity"] [data-base="try"]')
        page.wait_for_selector(".basewithout")
        text = page.inner_text(".basewithout")
        assert "It would take" in text and "Nothing in the project has changed" in text and re.search(r"p(age|aragraph)", text) and "Read on" in text
        assert (folder / "project.json").read_bytes() == was
        page.click('[data-base="try-close"]')
        # for a category with a starting distance the published values stand where its distance is changed
        part(page, "there")
        on_screen.show(page, "table")
        page.click('tr[data-cat="house"] [data-base="edit"]')
        assert "Offered, not applied" in page.inner_text(".published") and "1.5 × tip height" in page.inner_text(".published")
        page.click('.published [data-base="try"]')
        page.wait_for_selector(".basewithout")
        assert "World Bank Group" in page.inner_text(".basewithout") and (folder / "project.json").read_bytes() == was
        page.click('[data-base="try-close"]')
        part(page, "ask")
        # the fifteen domains, each with things to look for
        assert page.locator("details[data-domain]").count() == 15
        page.click('details[data-domain="04"] > summary')
        assert "To look for" in page.inner_text('details[data-domain="04"]') and "None of them is a restriction" in page.inner_text(".basepage")
        assert not page.faults
        page.context.close()


def test_stops_and_standards_say_what_is_known_and_give_no_verdict(ridge, chrome, tmp_path):
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = opened(chrome, app, "layout")
        text = page.inner_text(".basepage")
        assert "Turbines that stand where they are not wanted" in text and "Eagle nest on the cliff (invented)" in text
        on_screen.show(page, "table")
        assert "holds no drawing of it: not checked" in page.inner_text('tr[data-works="roads"]')
        part(page, "stops")
        assert "Stops for bats in the warm months (invented)" in page.inner_text("[data-operating]") and "each step of time" in page.inner_text(".basepage")
        part(page, "standards")
        assert page.locator("tr[data-number]").count() == 4 and page.locator("details[data-standard]").count() == 8
        assert "Past its date" in page.inner_text("tr[data-condition]:has-text('Environmental approval')")
        page.click('details[data-standard="1"] > summary')
        q = page.locator('details[data-standard="1"] tr[data-question]').first
        key = q.get_attribute("data-question")
        with change(page):
            q.locator("select").select_option("yes")
        q = page.locator(f'tr[data-question="{key}"]')
        assert "no paper named yet" in q.inner_text() and "0 yes" in page.inner_text('details[data-standard="1"] > summary')      # without a paper it stays not known
        with change(page):
            q.locator("input").fill("Study (invented), p. 4")
            q.locator("input").press("Tab")
        assert "1 yes" in page.inner_text('details[data-standard="1"] > summary')
        # one click writes everything there is to take away, the register with it
        page.click('[data-base="write"]')
        on_screen.appears(page, app, "() => /assessment\\.csv[^]*restrictions\\.geojson[^]*conditions_and_promises\\.csv/.test((document.querySelector('.basefiles') || {}).innerText || '')", 60, ".basefiles")
        # the Restrictions record from the page
        page.click('[data-base="record"][data-key="restrictions_record"]')
        on_screen.appears(page, app, "() => /Restrictions_Record.*docx/.test((document.querySelector('.basefiles') || {}).innerText || '')", 120, ".basefiles")
        assert not page.faults
        page.context.close()


HINTS = """() => { const c = document.createElement('canvas').getContext('2d'), cut = [];
  document.querySelectorAll('.basepage input[placeholder]').forEach(i => { if (!i.offsetWidth) return;
    const s = getComputedStyle(i); c.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
    const wide = c.measureText(i.placeholder).width, room = i.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight);
    if (wide > room + 1) cut.push(`${i.placeholder}: ${Math.round(wide)} px in ${Math.round(room)}`); });
  document.querySelectorAll('.basepage select').forEach(i => { if (!i.offsetWidth || i.closest('.sitemap')) return;
    const s = getComputedStyle(i); c.font = `${s.fontWeight} ${s.fontSize} ${s.fontFamily}`;
    const room = i.clientWidth - parseFloat(s.paddingLeft) - parseFloat(s.paddingRight) - 18;      // 18 px for the arrow
    for (const o of i.options) { const wide = c.measureText(o.text).width; if (wide > room + 1) cut.push(`${i.id || i.dataset.basec}, ${o.text}: ${Math.round(wide)} px in ${Math.round(room)}`); } });
  return cut; }"""


def test_no_hint_and_no_choice_of_a_list_is_cut(ridge, chrome, tmp_path):
    folder = shutil.copytree(ridge, tmp_path / "projects" / "ridge")
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = opened(chrome, app)
        for key, *_ in modules.ENVIRONMENT_PARTS:
            part(page, key)
            if key == "rules":
                page.click('[data-base="rule-new"]')
                page.wait_for_selector("#rr-name")
            page.evaluate("() => document.querySelectorAll('.basepage details').forEach(d => { d.open = true; })")
            for form in (("distance", "window", "threshold", "surface", "volume") if key == "rules" else ("",)):
                if form:
                    page.select_option("#rr-form", form)
                if form == "distance":
                    page.select_option("#rr-from", "tip_3d")                     # only then the feature's own height is asked
                    page.wait_for_selector("#rr-feature_height_m")
                for width in (1024, 1366, 1536, 1920):
                    page.set_viewport_size({"width": width, "height": 900})
                    assert page.evaluate(HINTS) == [], (key, form, width)
        assert not page.faults
        page.context.close()
