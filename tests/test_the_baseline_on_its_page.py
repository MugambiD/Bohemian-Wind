"""The baseline assessment as a person uses it, in the browser and with the network cut: a desk baseline from an invented map,
a stated distance, a constraint taken out, features added and seen, at every width, light and dark."""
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
    """Waits until the page shows the figures of the state the project is in now."""
    page.wait_for_function("t => { const b = document.querySelector('.basepage'); return !!b && !b.classList.contains('late') && !!b.querySelector('.basetab') && b.querySelector('.basestate').textContent.includes(t); }", arg=what, timeout=60_000)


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
        page.wait_for_function("() => /turbines: .* with it, .* without/.test((document.querySelector('.basewithout') || {}).innerText || '')", timeout=120_000)
        text = page.inner_text(".basewithout")
        assert "GWh a year" in text and "a rule of thumb" in text and "Nothing in the project has changed" in text
        assert (app.project / "project.json").read_bytes() == was
        page.click('[data-base="out-close"]')
        assert page.locator(".basewithout").count() == 0 and not page.faults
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
        assert re.search(r"Land left, desk to field\s+[\d.]+ → [\d.]+", text) and re.search(r"Homes, desk to field\s+0 → 1", text)
        assert (app.project / "constraints" / "photos" / "n201.jpg").is_file()
        page.click('[data-base="record"]')
        page.wait_for_function("() => /docx/.test((document.querySelector('.basefiles') || {}).innerText || '')", timeout=120_000)
        page.click('[data-base="write"]')
        page.wait_for_function("() => /assessment\\.csv/.test((document.querySelector('.basefiles') || {}).innerText || '')", timeout=60_000)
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
