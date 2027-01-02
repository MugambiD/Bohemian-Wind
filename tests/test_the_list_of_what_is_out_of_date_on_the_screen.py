"""One list says on every screen what is out of date and why, and one button brings all of it up to date."""
import json
from datetime import date

import pytest

import on_screen
from bohemian_wind import demo, sitemap, standing, toolbox, workflows
from bohemian_wind.project import Project
from test_screens_use_their_space import FAULTS, HEIGHT, WIDTHS, keys

pytestmark = pytest.mark.screen
quiet = lambda *a, **k: None  # noqa: E731


@pytest.fixture(scope="module")
def running(tmp_path_factory):
    home = tmp_path_factory.mktemp("user")
    p = demo.create(home / "projects" / "Demo Ridge", today=date(2026, 11, 18))
    p.reports_with_runs = False
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=quiet)
    for i, key in enumerate(("noise_receptors", "loss_budget", "decision_record")):
        toolbox.run(key, workflows.prefill(p, key), out=p.folder / "tools" / f"{key}_20260102-00000{i}", log=quiet)
    with on_screen.browser() as b, on_screen.Program(home, p.folder) as app:
        yield b, app, p.folder


def moved(folder, metres: float) -> None:
    p = Project.open(folder)
    spots = [{k: q[k] for k in ("id", "lat", "lon")} for q in p.result("layout")["positions"]]
    spots[2]["lat"] += metres / 111_000
    sitemap.save_turbines(p, spots)


def test_the_list_names_each_with_its_reason_and_one_button_runs_them_in_order(running):
    b, app, folder = running
    page = on_screen.page_of(b, app.url, 1366, 768)
    assert not page.locator("#foot [data-behind]").count() and not page.locator(".behind-card").count()
    moved(folder, 200.0)
    page.reload()
    page.wait_for_selector(".behind-card")
    want = [r["title"] for r in standing.plan(Project.open(folder))]
    assert f"{len(want)} out of date" in page.inner_text("#foot") and page.inner_text(".behind-card h2") == f"{len(want)} results are out of date"
    for view in ("map", "reports", "tool:noise_receptors", "sitemap"):                     # on every screen, and the list opens there
        on_screen.go(page, view)
        page.click("#foot [data-behind]")
        assert page.locator("#behind .bh li").count() == len(want)
        page.keyboard.press("Escape")
        assert page.locator("#behind").is_hidden()
    page.click("#foot [data-behind]")
    rows = [x.split("\n", 1) for x in page.locator("#behind .bh li").all_inner_texts()]
    assert [r[0] for r in rows] == want and all(r[1].strip() for r in rows)
    page.click('#behind [data-act="update-all"]')
    page.wait_for_selector(".foot-stop")
    page.wait_for_function("!document.querySelector('.foot-stop')", timeout=180_000)
    assert "brought up to date" in page.inner_text("#toast")
    assert not page.locator("#foot [data-behind]").count() and not standing.plan(Project.open(folder))
    assert len(list((folder / "tools").glob("noise_receptors_*"))) == 2 and not page.faults       # the run before it is kept


def test_a_run_on_the_screen_says_when_it_no_longer_stands(running):
    b, app, folder = running
    page = on_screen.page_of(b, app.url, 1366, 768)
    kept = sorted((folder / "tools").glob("loss_budget_*"))[-1]
    page.evaluate("f => { const x = document.createElement('a'); x.href = '#'; x.dataset.toolrun = f; x.dataset.tool = 'loss_budget'; document.body.appendChild(x); x.click(); x.remove(); }", str(kept))
    page.wait_for_selector("#results .tiles")
    assert not page.locator(".old-run").count()
    moved(folder, 150.0)
    page.reload()
    page.evaluate("f => { const x = document.createElement('a'); x.href = '#'; x.dataset.toolrun = f; x.dataset.tool = 'loss_budget'; document.body.appendChild(x); x.click(); x.remove(); }", str(kept))
    page.wait_for_selector(".old-run")
    assert "rests on “Layout and energy”" in page.inner_text(".old-run") and not page.faults


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("width", WIDTHS)
def test_the_list_fits_every_window(running, width, theme):
    b, app, folder = running
    if not standing.plan(Project.open(folder)):
        moved(folder, 100.0)
    page = on_screen.page_of(b, app.url, width, HEIGHT[width], theme)
    page.wait_for_selector(".behind-card")
    wrong = page.evaluate(FAULTS, keys())
    page.click("#foot [data-behind]")
    page.wait_for_selector("#behind .bh")
    wrong += page.evaluate(FAULTS, keys())
    top, foot = page.evaluate("""() => [document.querySelector('#behind').getBoundingClientRect().top, document.querySelector('#behind [data-act="update-all"]').getBoundingClientRect().bottom]""")
    assert not wrong and top >= 0 and foot <= HEIGHT[width], json.dumps(wrong, indent=1)


def test_an_open_list_stays_as_it_is_while_the_page_is_drawn_anew(running):
    """The tools of the page come in a moment after it, and then it is drawn once more: a click that has begun must not lose its button."""
    b, app, folder = running
    if not standing.plan(Project.open(folder)):
        moved(folder, 100.0)
    page = on_screen.page_of(b, app.url, 1366, 768)
    page.wait_for_selector(".behind-card")
    page.click("#foot [data-behind]")
    page.evaluate("() => { document.querySelector('#behind [data-act=\"update-all\"]').mine = true; document.querySelector('.behind-card').mine = true; }")
    page.emulate_media(color_scheme="dark")                                                          # the theme follows the computer: the whole page is drawn anew
    page.wait_for_function("() => !document.querySelector('.behind-card').mine", timeout=20_000)
    assert page.evaluate("() => document.activeElement.mine === true && document.activeElement.dataset.act === 'update-all'") and not page.faults


# what lies over a box that is open: nothing of the map, and no card of a turbine
COVERED = r"""id => { const box = document.getElementById(id), b = box.getBoundingClientRect(), by = new Set();
  for (let x = b.left + 8; x < b.right - 4; x += 12) for (let y = b.top + 8; y < b.bottom - 4; y += 12) {
    const e = document.elementFromPoint(x, y); if (e && !box.contains(e)) by.add(e.closest('[id]').id + ' .' + e.className); }
  return [...by]; }"""


@pytest.mark.parametrize("width", WIDTHS)
def test_the_card_of_a_turbine_does_not_lie_over_the_list(running, width):
    b, app, folder = running
    if not standing.plan(Project.open(folder)):
        moved(folder, 100.0)
    page = on_screen.page_of(b, app.url, width, HEIGHT[width])
    on_screen.go(page, "layout")
    page.locator(".sm-turbine").first.click()
    page.wait_for_selector("#chosen:not([hidden]) h3")
    page.click("#foot [data-behind]")
    page.wait_for_selector("#behind .bh")
    page.wait_for_function("""() => { const [card, box] = ['chosen', 'behind'].map(i => document.getElementById(i).getBoundingClientRect());
      return card.right > box.left && card.bottom > box.top; }""", timeout=20_000)                     # they do share ground once the card is filled in: else the test sees nothing
    assert page.evaluate(COVERED, "behind") == [] and not page.faults


def test_a_tool_on_the_screen_shows_the_run_that_the_update_has_made(running):
    b, app, folder = running
    moved(folder, 120.0)
    page = on_screen.page_of(b, app.url, 1366, 768)
    on_screen.go(page, "tool:loss_budget")
    page.wait_for_selector(".old-run")                                                               # the run of before, and it says so
    had = len(list((folder / "tools").glob("loss_budget_*")))
    page.click("#foot [data-behind]")
    page.click('#behind [data-act="update-all"]')
    page.wait_for_selector(".foot-stop")
    page.wait_for_function("!document.querySelector('.foot-stop')", timeout=180_000)
    page.wait_for_selector("#results .tiles")
    assert len(list((folder / "tools").glob("loss_budget_*"))) == had + 1
    said = page.inner_text("#main")
    assert not page.locator(".old-run").count() and "An earlier run" not in said and not page.faults, said[:900]
