"""A run shows at the click, and the map on a page never holds one back.

Found on 30 December 2026 with a full site baseline: after "Run" on the cost chain the page stood still for 27 seconds, and the map
took 12 seconds to come. The causes: the page drew nothing before the program had answered, and reading in a tool's modules beside a
map being worked out took ten seconds, for what takes a tenth of a second alone."""
import sys
import threading
import time

import numpy as np
import pytest

import on_screen
from bohemian_wind import demo
from bohemian_wind.environment import baseline
from bohemian_wind.project import Project

# what the page asks is kept, with the moment, and the answer to a run can be made to come late
WATCH = """() => { window.__asked = []; window.__slow = 0; const real = window.fetch;
  window.fetch = async (u, o) => { const p = String(u).replace(/^https?:..[^/]*/, ''); if (o && o.method === 'POST') window.__asked.push(p);
    const r = await real(u, o); if (window.__slow && (p === '/api/tool' || p === '/api/run' || p === '/api/sitemap')) await new Promise(f => setTimeout(f, window.__slow)); return r; }; }"""


@pytest.fixture(scope="module")
def program(tmp_path_factory):
    home = tmp_path_factory.mktemp("click")
    p = demo.create(home / "Demo Ridge")
    p.run("data", log=lambda m: None)
    with on_screen.Program(home / "user", p.folder) as run:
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


def idle(page) -> None:
    page.wait_for_function("() => !document.querySelector('.workcard') && !document.querySelector('#foot .stop')", timeout=90_000)


@pytest.mark.screen
def test_a_tool_shows_that_it_works_before_the_program_answers(window, program):
    page = opened(window, program, "tool:grid_connection")
    page.wait_for_selector("[data-act='tool-example']")
    page.evaluate("() => { window.__slow = 4000; }")
    t = time.time()
    page.click("[data-act='tool-example']")
    page.wait_for_selector(".workcard h2", timeout=3000)
    assert time.time() - t < 2.5 and "Working" in page.inner_text(".workcard h2") and page.is_disabled("[data-act='tool-run']")
    page.wait_for_selector("#results .headline", timeout=90_000)
    assert not page.faults
    page.context.close()


@pytest.mark.screen
def test_stop_pressed_before_the_answer_is_passed_on(window, program):
    page = opened(window, program, "map")
    page.evaluate("() => { window.__slow = 2500; }")
    page.click("[data-run='longterm'], [data-run='map']")
    page.wait_for_selector(".workcard .stop", timeout=3000)
    page.click(".workcard .stop")
    assert "Stopping" in page.inner_text(".workcard .stop") and "/api/stop" not in page.evaluate("() => window.__asked")
    page.wait_for_function("() => window.__asked.includes('/api/stop')", timeout=20_000)
    idle(page)
    assert not page.faults
    page.context.close()


@pytest.mark.screen
def test_a_run_that_cannot_begin_says_why_and_leaves_the_page_as_it_was(window, program):
    page = opened(window, program, "tool:grid_connection")
    page.wait_for_selector("[data-act='tool-run']")
    page.evaluate("() => { document.querySelectorAll('[data-toolform] input').forEach(e => { if (e.type !== 'checkbox') { e.value = ''; e.dispatchEvent(new Event('change', { bubbles: true })); } }); }")
    page.click("[data-act='tool-run']")
    page.wait_for_selector(".alert.recover", timeout=20_000)
    assert not page.query_selector(".workcard") and not page.is_disabled("[data-act='tool-run']") and not page.faults
    page.context.close()


@pytest.mark.screen
def test_the_last_map_stays_until_the_new_one_is_ready(window, program):
    page = opened(window, program, "mod:land")
    page.wait_for_selector("#sitemap .leaflet-pane canvas, #sitemap .bm-pic", timeout=60_000)
    page.evaluate("() => { window.__slow = 3000; }")
    page.evaluate("() => document.querySelectorAll('#main details').forEach(d => { d.open = true; })")
    page.fill("[data-k='rules.slope_max_pct']", "11")
    page.press("[data-k='rules.slope_max_pct']", "Tab")
    page.wait_for_selector("#sitemap .map-wait", timeout=8000)
    assert page.query_selector("#sitemap .leaflet-pane canvas") and "up to date" in page.inner_text("#sitemap .map-wait")      # the earlier one is there to look at
    page.wait_for_function("() => !document.querySelector('#sitemap .map-wait') && document.querySelector('#sitemap .leaflet-pane canvas')", timeout=30_000)
    # on the map of the layout nothing starts from the earlier one: its buttons wait for the map of now
    page.fill("[data-k='rules.slope_max_pct']", "12")
    page.press("[data-k='rules.slope_max_pct']", "Tab")
    page.wait_for_selector("#sitemap .map-wait", timeout=8000)
    on_screen.go(page, "layout")
    page.wait_for_selector(".page.stage #sitemap .map-wait", timeout=8000)
    assert page.is_disabled("[data-sm='add']") and page.is_disabled("[data-sm='save']")
    on_screen.go(page, "mod:land")                                       # nor a boundary, which is drawn where the land is
    assert page.is_disabled("[data-sm='draw']")
    page.wait_for_function("() => { const b = document.querySelector(\"[data-sm='draw']\"); return b && !b.disabled; }", timeout=30_000)
    page.click("[data-sm='draw']")
    assert page.is_visible("[data-sm='finish']") and not page.faults
    page.context.close()


def test_a_thread_that_waits_gets_its_turn_soon():
    """What the modules of a tool need while something else is worked out: many short waits, each of which gives the turn away."""
    from bohemian_wind.app import server as srv
    server, _, _ = srv.serve(on_screen.free_port(), open_browser=False, quiet=True)
    try:
        assert sys.getswitchinterval() <= 0.001
        stop = threading.Event()

        def busy():
            while not stop.is_set():
                sum(i * i for i in range(2000))
        threading.Thread(target=busy, daemon=True).start()
        t = time.time()
        for _ in range(400):
            with open(__file__, "rb") as f:
                f.read(10)
        took = time.time() - t
        stop.set()
        assert took < 2.0                                                              # 5 ms a turn made it four seconds and more
    finally:
        server.server_close()


def _old_distance(x, y, xy):
    d = np.full(np.shape(x), np.inf)
    for a, b in zip(xy[:-1], xy[1:]):
        d = np.minimum(d, baseline._seg_dist(x, y, a, b))                                 # noqa: SLF001
    return d


def test_the_quicker_distance_gives_the_same_figures():
    rng = np.random.default_rng(3)
    for corners in (2, 3, 60, 900):
        xy = np.cumsum(rng.normal(0, 60, (corners, 2)), axis=0)
        xy[corners // 2] = xy[corners // 2 - 1]                                           # a stretch of no length
        for n in (1, 5, 700, 25_000):
            x, y = rng.uniform(-3000, 3000, n), rng.uniform(-3000, 3000, n)
            assert np.array_equal(baseline._dist_to_line(x, y, xy), _old_distance(x, y, xy))      # noqa: SLF001
    one = np.array([[3.0, 4.0]])
    assert baseline._dist_to_line(np.zeros(1), np.zeros(1), one)[0] == 5.0                # noqa: SLF001


def test_a_baseline_read_again_is_a_copy_of_its_own(tmp_path):
    f = demo.baseline_example(tmp_path)
    first, again = baseline.read_again(f, "mark"), baseline.read_again(f, "mark")
    assert [i.id for i in first.items] == [i.id for i in again.items] and first is not again
    first.items.clear()                                                                   # what one reader does to his copy is his own affair
    assert len(baseline.read_again(f, "mark").items) == len(again.items) and Project
