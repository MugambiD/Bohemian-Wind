"""A window that outlived its copy of the program says so within seconds and shows nothing as going on; it loads itself anew when a
new copy answers; and a program that is only held is not taken for one that ended."""
import time

import pytest

import on_screen
from bohemian_wind.project import Project
from test_a_cfd_run_can_always_be_stopped import site, somebody_else, user  # noqa: F401  (fixtures: a project made with the real solver)

pytestmark = pytest.mark.screen
SAYS_S, COMES_BACK_S = 10, 12


def says(page) -> str:
    return page.inner_text("#ended") if page.is_visible("#ended") else ""


def test_a_window_whose_program_was_ended_says_so_and_comes_back_with_the_next_copy(user):  # noqa: F811
    with on_screen.browser() as b:
        app = on_screen.Program(user.home, user.project)
        try:
            page = on_screen.page_of(b, app.url)
            on_screen.go(page, "map")
            page.click('#main [data-run="map"]')
            app.solvers(3)
            page.wait_for_selector(".workcard .stop")
            assert "Working: wind map" in page.inner_text("#foot") and not says(page)
        finally:
            app.close()                                                                            # as Task Manager ends it
        t0 = time.time()
        on_screen.until(lambda: "has ended" in says(page), SAYS_S, "the window does not say that the program has ended")
        took = time.time() - t0
        assert "Wind map ended with it, unfinished" in says(page) and "last completed result stays as it is" in says(page) and "Start it again" in says(page)
        for word in ("Working", "Saved locally"):
            assert word not in page.inner_text("#foot"), word
        assert not page.query_selector(".workcard") and not [e for e in page.query_selector_all(".stop") if e.is_visible()] and page.is_hidden("#quiet")
        page.evaluate("() => { window.__old = true; }")
        with on_screen.Program(user.home, user.project, port=app.port) as again:                   # the user starts it again
            assert again.token != app.token
            t0 = time.time()

            def anew() -> bool:
                try:
                    return page.evaluate("() => !window.__old && document.querySelector('#main .page, #main .home') !== null")
                except Exception:  # noqa: BLE001  (in the middle of loading)
                    return False
            on_screen.until(anew, COMES_BACK_S, "the window did not load itself anew")
            assert page.is_hidden("#ended") and page.evaluate("() => document.querySelector('meta[name=\"bw-token\"]').content") == again.token
            page.wait_for_function("document.querySelector('#toast').innerText.includes('was started again')")
            assert "ended in the middle of a CFD run" in page.inner_text(".said")                  # and what the new copy has to say is there
            on_screen.go(page, "map")                                                              # it works again
            page.wait_for_selector('#main [data-run="map"]')
            time.sleep(5)
            assert page.is_hidden("#ended") and page.evaluate("() => performance.getEntriesByType('navigation')[0].type") == "reload"      # once, not again and again
        print(f"said after {took:.1f} s, back {time.time() - t0:.1f} s after the new copy answered")


def test_a_window_with_nothing_going_on_says_it_too_and_goes_on_when_the_same_copy_answers_again(tmp_path):
    p = Project.create(tmp_path / "p", "Quiet", 1.0, 36.0, 1500)
    with on_screen.browser() as b, on_screen.Program(tmp_path / "user", p.folder) as app:
        page = on_screen.page_of(b, app.url)
        page.wait_for_timeout(4000)
        assert not says(page)
        page.route("**/*", lambda r: r.abort("connectionrefused"))                                 # nobody listens there
        on_screen.until(lambda: "has ended" in says(page), SAYS_S, "the window does not say that the program has ended")
        assert "What was saved stays as it is" in says(page) and "Not running" in page.inner_text("#foot")
        page.unroute("**/*")
        on_screen.until(lambda: page.is_hidden("#ended"), SAYS_S, "the window does not go on")
        assert "Saved locally" in page.inner_text("#foot") and page.evaluate("() => performance.getEntriesByType('navigation')[0].type") == "navigate"
        page.route("**/ping", lambda r: None)                                                      # held: the question is taken and not answered
        page.wait_for_timeout(12_000)
        assert not says(page)
        page.unroute("**/ping")


def test_a_program_that_is_starting_is_waited_for(tmp_path):
    p = Project.create(tmp_path / "p", "Quiet", 1.0, 36.0, 1500)
    with on_screen.browser() as b, on_screen.Program(tmp_path / "user", p.folder) as app:
        page = on_screen.page_of(b, app.url)
        page.route("**/ping", lambda r: r.fulfill(json={"app": "bohemian-wind", "version": "x", "starting": True}))
        on_screen.until(lambda: "is starting again" in says(page), SAYS_S, "the window does not say that the program is starting")
        page.unroute("**/ping")
        on_screen.until(lambda: page.is_hidden("#ended"), SAYS_S, "the window does not go on")


def test_a_held_program_leaves_room_for_the_questions_of_its_windows():
    from bohemian_wind.app import early
    assert early.Server.request_queue_size >= 100                      # Windows refuses what finds no room, and "refused" reads as "ended"
