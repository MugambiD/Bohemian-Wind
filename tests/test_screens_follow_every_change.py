"""After a change, every screen says what it says when it is loaded anew. The page keeps answers of the program (the table of the layouts, the list of reports, the
overview, the map) and asks for them again when the project's stamp changes: what the stamp does not know stays on the screen as it was.
On 1 January 2027 a layout that was marked as chosen was not shown as chosen until the next calculation, and a test that waited for the word "chosen" had been content
with the button "Mark as chosen"."""
import difflib
import re
import shutil
from datetime import date

import pytest

import on_screen
from bohemian_wind import demo, layouts

pytestmark = pytest.mark.screen
A, B = "A, homes only", "B, further off"
VIEWS = ("home", "layout", "environment", "scenarios", "reports", "mod:economics", "mod:reviews", "ws:Decide")
WAITS = r"Putting the layouts|Reading where|Looking up the place|Loading|Opening"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("follow") / "Demo Ridge", today=date(2026, 11, 18))
    p.reports_with_runs = False
    p.update("layout", {"refine": False, "n_turbines": 6})
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=lambda *a: None)
    layouts.save(p, A)
    p.update("layout", {"n_turbines": 5})
    for s in ("layout", "environment"):
        p.run(s, log=lambda *a: None)
    layouts.save(p, B)
    return p.folder


def words(page) -> list:
    """What the page says, line by line, without the numbers on the map, which come and go with its zoom."""
    for _ in range(60):
        page.wait_for_timeout(250)
        if not re.search(WAITS, page.inner_text("#main")):
            break
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(250)
    said = page.evaluate("""() => { const m = document.querySelector('#main').cloneNode(true); m.querySelectorAll('.leaflet-container, .sitemap, script, style').forEach(e => e.remove());
        const at = document.createElement('div'); at.style.cssText = 'position:absolute;left:-9999px;width:1200px'; at.append(m); document.body.append(at);
        const t = m.innerText + '\\n' + document.querySelector('#foot').innerText; at.remove(); return t; }""")
    return [x.strip() for x in said.split("\n") if x.strip()]


def tour(page) -> dict:
    out = {}
    for v in VIEWS:
        on_screen.go(page, v)
        out[v] = words(page)
    return out


def mark(page):
    on_screen.go(page, "scenarios")
    page.locator(f'[data-scn="choose"][data-name="{A}"]').click()
    page.wait_for_function("() => document.querySelector('#toast').innerText.includes('chosen by you')")


def name(page):
    on_screen.go(page, "scenarios")
    page.locator(f'[data-scn="rename-open"][data-name="{A}"]').click()
    page.fill("#scn-rename", "A, renamed")
    page.locator('[data-scn="rename"]').click()
    page.wait_for_function("() => !document.querySelector('#scn-rename')")


def setting(page):
    on_screen.go(page, "environment")
    fold = page.locator("main details:has([data-k='noise_limit_dba']) > summary").first
    fold.click()
    box = page.locator("main [data-k='noise_limit_dba']").first
    box.fill("38")
    box.press("Tab")
    page.wait_for_function("() => document.querySelector('#foot [data-behind]')")
    fold.click()                                                                     # closed again: what is open is the user's own, and is not kept


@pytest.mark.parametrize("change", [mark, name, setting])
def test_every_screen_says_the_same_as_when_it_is_loaded_anew(made, tmp_path, change):
    shutil.copytree(made, tmp_path / "Demo Ridge")
    with on_screen.Program(tmp_path / "user", tmp_path / "Demo Ridge") as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1536, 864)
        before = tour(page)                                                          # now the page keeps an answer for each
        change(page)
        after = tour(page)
        page.reload()
        anew = tour(page)
        wrong = {v: [x for x in difflib.ndiff(after[v], anew[v]) if x[0] in "+-"] for v in VIEWS}
        assert after != before and not {v: x for v, x in wrong.items() if x}, wrong
        assert not page.faults


def test_the_page_on_which_a_cost_is_typed_shows_what_it_gives(made, tmp_path):
    """The test above leaves the page and comes back to it. On the laptop, on 1 January 2027, the tariff was typed under Costs, and the return above it stayed the old one
    until another page was opened."""
    shutil.copytree(made, tmp_path / "Demo Ridge")
    with on_screen.Program(tmp_path / "user", tmp_path / "Demo Ridge") as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1536, 864)
        on_screen.go(page, "mod:economics")
        page.wait_for_selector("main [data-fold='costs']")
        if not page.locator("main [data-fold='costs']").evaluate("e => e.open"):
            page.click("main [data-fold='costs'] > summary")
        said = []
        for cost in ("1000000", "1500000"):
            box = page.locator("main [data-k='costs.capex_per_mw']").first
            box.fill(cost)
            box.press("Tab")
            on_screen.appears(page, run, "w => { const t = document.querySelector('main .tiles'); return t && /Cost of energy/.test(t.innerText) && t.innerText !== w; }", 30, arg=said[-1] if said else "")
            said.append(page.inner_text("main .tiles"))
        assert said[0] != said[1]
        assert page.evaluate("() => document.activeElement.matches('main input')"), "the next field has lost the cursor"
        assert not page.faults
