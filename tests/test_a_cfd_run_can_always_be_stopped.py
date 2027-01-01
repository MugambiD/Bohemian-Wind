"""A CFD run can always be stopped, with the real solver and the program itself: on the page, from outside while the
program cannot answer, by closing its window, and by its own end, whatever ended it. Nothing of a stopped run is left,
the last completed result is kept, and no other program is touched."""
import functools
import hashlib
import json
import shutil
import threading
import time
from types import SimpleNamespace

import pytest

import on_screen
from bohemian_wind import demos
from bohemian_wind.app import ask, desktop
from bohemian_wind.flow import cfd, procs

pytestmark = pytest.mark.screen
ON_THE_PAGE_S, FROM_OUTSIDE_S, WITH_THE_PROGRAM_S = 10, 20, 5


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """A project on public data whose wind map was made by CFD: coarse and short here, so that it is there in a moment."""
    if cfd.find_openfoam() is None:
        on_screen.missing("openfoam", "OpenFOAM is not on this computer")
    folder = tmp_path_factory.mktemp("site") / "sujawal"
    with pytest.MonkeyPatch.context() as m:
        m.setitem(cfd.RESOLUTIONS, "quick", 700.0)
        m.setattr(cfd, "Settings", functools.partial(cfd.Settings, iterations=120, layers=10, buffer_m=2100.0))
        p = demos.create("pakistan-sujawal", folder)
        for step in ("data", "longterm"):
            p.run(step, log=lambda _: None)
        p.update("map", {"engine": "cfd", "half_km": 5.0})
        p.run("map", log=lambda _: None)
    assert (folder / "cfd" / "cfd.npz").is_file()
    return folder


@pytest.fixture(scope="module")
def somebody_else(tmp_path_factory):
    p = on_screen.bystander(tmp_path_factory.mktemp("else"))
    yield p
    assert p.poll() is None, "a program that is not the program's solver was ended"
    p.kill()
    p.wait(30)


@pytest.fixture
def user(tmp_path, site, somebody_else):
    """Somebody's computer: their copy of the project, and three solvers at a time as they chose."""
    home = tmp_path / "user"
    (home / ".bohemian-wind").mkdir(parents=True)
    (home / ".bohemian-wind" / cfd.CHOSEN).write_text(json.dumps({"solvers": 3, "at": "2026-12-24 03:00"}), encoding="utf-8")
    project = home / "projects" / "sujawal"
    shutil.copytree(site, project)
    return SimpleNamespace(home=home, project=project, was=kept(project))


def kept(project) -> dict:
    """The last completed result: the stored CFD run and what the project says of its wind map."""
    s = json.loads((project / "project.json").read_text(encoding="utf-8"))
    return {"map": s["results"]["map"] if "results" in s else s["map"],
            **{n: hashlib.sha256((project / "cfd" / n).read_bytes()).hexdigest() for n in ("cfd.npz", "cfd.json", "cfd_key.json")}}


def nothing_left(app, folder, project, was) -> None:
    on_screen.until(lambda: not folder.exists(), 30, "the case folder was left behind")
    on_screen.until(lambda: app.record() is None, 10, "the record of the run was left behind")
    on_screen.until(lambda: app.p.poll() is not None or app.ask("state")["job"] is None, 10, "the run did not come to its end")
    assert not list(app.temp.glob("bw-cfd-*"))
    assert kept(project) == was, "the last completed result is not as it was"
    assert not (project / "cfd" / "run-in-progress.json").exists()


def test_stop_on_the_page_ends_every_solver_and_keeps_the_last_result(user):
    with on_screen.browser() as b, on_screen.Program(user.home, user.project) as app:
        page = on_screen.page_of(b, app.url)
        shown = lambda: page.inner_text("#main") + page.inner_text("#foot")                      # noqa: E731

        def run_the_map():
            on_screen.go(page, "map")
            page.click('#main [data-run="map"]')
            return app.solvers(3)

        solvers, folder = run_the_map()                                                            # on the page of the wind map
        page.wait_for_selector(".workcard .stop")
        assert "Working: wind map" in shown() and "tool:" not in shown() and "wind directions" in page.inner_text("#w-log")
        page.click(".workcard .stop")
        assert on_screen.all_gone(solvers, ON_THE_PAGE_S) < ON_THE_PAGE_S
        page.wait_for_function("document.querySelector('#main').innerText.includes('You stopped this run.')")
        nothing_left(app, folder, user.project, user.was)
        assert "Working" not in page.inner_text("#foot")

        solvers, folder = run_the_map()                                                            # in the foot line, from another page
        on_screen.go(page, "reports")
        page.click("#foot .stop")
        assert on_screen.all_gone(solvers, ON_THE_PAGE_S) < ON_THE_PAGE_S
        nothing_left(app, folder, user.project, user.was)

        on_screen.go(page, "tool:cfd_cell_check")                                                  # a tool that starts solvers
        page.wait_for_selector('[data-act="tool-run"]')
        page.click('[data-act="tool-run"]')
        try:
            solvers, folder = app.solvers(1)
        except AssertionError as e:
            raise AssertionError(f"{e}\n--- the page:\n{page.inner_text('#main')[:1500]}") from e
        page.wait_for_selector(".workcard .stop")
        assert "Working: " in shown() and "tool:" not in shown() and "cfd_cell_check" not in shown()
        page.click(".workcard .stop")
        assert on_screen.all_gone(solvers, ON_THE_PAGE_S) < ON_THE_PAGE_S
        page.wait_for_function("document.querySelector('#main').innerText.includes('You stopped this run.')")
        nothing_left(app, folder, user.project, user.was)
        assert not list((user.project / "toolbox").glob("cfd_cell_check_*")), "a stopped tool left its folder"
        assert not page.faults


def test_a_stop_from_outside_while_the_program_cannot_answer(user):
    with on_screen.browser() as b, on_screen.Program(user.home, user.project) as app:
        page = on_screen.page_of(b, app.url)
        on_screen.go(page, "map")
        page.click('#main [data-run="map"]')
        solvers, folder = app.solvers(3)
        assert page.is_hidden("#quiet")
        me = app.record()["pid"]
        on_screen.hold(me)
        try:
            t0 = time.time()
            page.wait_for_selector("#quiet:not([hidden])", timeout=20_000)                         # the page says how to stop it without the page
            assert 8 < time.time() - t0 < 16
            assert "has not answered for ten seconds" in page.inner_text("#quiet") and "stop" in page.inner_text("#quiet").lower()
            assert page.is_hidden("#ended")                                                        # held, not ended
            t0 = time.time()
            r = app.command("cfd", "stop")
            on_screen.all_gone(solvers, max(0.1, FROM_OUTSIDE_S - (time.time() - t0)))
            assert r.returncode == 0 and "did not answer within 10 seconds" in r.stdout, r.stdout + r.stderr
        finally:
            on_screen.hold(me, False)
        page.wait_for_selector("#quiet", state="hidden", timeout=30_000)
        page.wait_for_function("document.querySelector('#main').innerText.includes('You stopped this run.')")
        nothing_left(app, folder, user.project, user.was)


def test_the_solvers_end_with_the_program_whatever_ended_it(user):
    for guarded in (True, False):                                                                  # and when its guard was ended with it
        app = on_screen.Program(user.home, user.project)
        try:
            app.ask("run", {"steps": ["map"]})
            solvers, folder = app.solvers(3)
            d = app.record()
            if not guarded:
                guard = [pid for pid, name in on_screen.children(d["pid"]) if name.lower().startswith(("python", "pythonw"))]
                assert len(guard) == 1
                assert procs.end(guard[0], procs.born(guard[0]))
            assert procs.end(d["pid"], d["born"])                                                  # as Task Manager does it
            on_screen.all_gone(solvers, WITH_THE_PROGRAM_S)
            if guarded:
                on_screen.until(lambda: not folder.exists(), 30, "the case folder was left behind")
        finally:
            app.close()
        with on_screen.browser() as b, on_screen.Program(user.home, user.project) as again:        # the next start puts the rest in order and says so
            assert not folder.exists() and not list(again.temp.glob("bw-cfd-*")) and again.record() is None
            page = on_screen.page_of(b, again.url)
            said = page.inner_text(".said")
            assert "Bohemian Wind ended in the middle of a CFD run" in said and "case folder was taken away" in said and "last completed result is as it was" in said
            assert kept(user.project) == user.was
            page.click('[data-act="left-seen"]')
            page.wait_for_selector(".said", state="detached")
            assert again.ask("state")["left"] == []


def test_closing_the_window_asks_and_stop_ends_the_run_and_the_program(user):
    with on_screen.browser() as b, on_screen.Program(user.home, user.project, command="desktop", BOHEMIAN_WIND_AT_CLOSING="stop", BOHEMIAN_WIND_CLOSE_AFTER_S="4") as app:
        page = on_screen.page_of(b, app.url)
        on_screen.go(page, "map")
        page.click('#main [data-run="map"]')
        solvers, folder = app.solvers(3)
        page.wait_for_selector(".workcard")
        assert "asks whether to stop the run or to keep it running" in page.inner_text(".workcard")
        page.goto("about:blank")                                                                   # the window is gone
        on_screen.all_gone(solvers, 20)
        assert app.p.wait(60) == 0, app.said()
        assert "the answer was: stop it" in app.said() and "its last window was closed" in app.said()
        nothing_left(app, folder, user.project, user.was)


# ---------- the question itself ----------

class Pretend:
    """An application with a run that goes on, and a window that has been closed for some time."""

    def __init__(self, long=True):
        self.stop, self.had_page, self.halted, self.closed_app = threading.Event(), True, 0, 0
        self.since, self.job = time.time() - 10, SimpleNamespace(id="a", started=time.time() - 60, may_take_long=lambda: long, title=lambda: "Wind map")

    def running(self):
        return self.job

    def closed_for(self):
        return None if self.since is None else time.time() - self.since

    def halt(self):
        self.halted += 1
        self.job = None

    def close(self):
        self.closed_app += 1


class Asked:
    all = []

    def __init__(self, what, minutes):
        self.what, self.said, self.gone = what, None, False
        Asked.all.append(self)

    def answer(self):
        return self.said

    def close(self):
        self.gone = True


@pytest.fixture
def watched(monkeypatch):
    Asked.all = []
    monkeypatch.setattr(ask, "Question", Asked)
    monkeypatch.setattr(desktop, "CLOSE_AFTER_S", 1.0)
    server = SimpleNamespace(ended=threading.Event())
    server.shutdown = server.ended.set

    def start(app):
        threading.Thread(target=desktop.watch, args=(server, app, time.time()), daemon=True).start()
        return server
    return start


def test_keep_lets_the_run_go_on_without_a_window_and_the_program_ends_after_it(watched):
    app = Pretend()
    server = watched(app)
    q = on_screen.until(lambda: Asked.all and Asked.all[0], 5, "nobody asked")
    assert q.what == "Wind map"
    q.said = ask.KEEP
    assert not server.ended.wait(1.5) and app.halted == 0 and len(Asked.all) == 1                   # asked once
    app.since = None                                                                               # a window is opened again, and closed again: asked again
    time.sleep(0.6)
    app.since = time.time() - 10
    q = on_screen.until(lambda: len(Asked.all) == 2 and Asked.all[1], 5, "nobody asked the second time")
    app.job = None                                                                                 # the run ends while the question stands: it goes
    assert server.ended.wait(5) and q.gone and app.halted == 0 and app.closed_app == 1


def test_a_window_that_comes_back_takes_the_question_away(watched):
    app = Pretend()
    server = watched(app)
    q = on_screen.until(lambda: Asked.all and Asked.all[0], 5, "nobody asked")
    app.since = None
    on_screen.until(lambda: q.gone, 5, "the question stayed on the screen")
    assert app.halted == 0 and not server.ended.is_set()
    app.stop.set()
    assert server.ended.wait(5)


def test_stop_ends_the_run_and_then_the_program(watched):
    app = Pretend()
    server = watched(app)
    on_screen.until(lambda: Asked.all and Asked.all[0], 5, "nobody asked").said = ask.STOP
    assert server.ended.wait(5) and app.halted == 1


def test_a_calculation_that_ends_in_moments_is_not_asked_about(watched):
    app = Pretend(long=False)
    server = watched(app)
    time.sleep(1.2)
    assert Asked.all == [] and not server.ended.is_set()
    app.job = None
    assert server.ended.wait(5)


def test_the_question_is_a_window_with_two_answers_and_silence_keeps_the_run(monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("no screen on this computer")
    for word, press in ((ask.STOP, lambda w: w.asked[ask.STOP].invoke()), (ask.KEEP, lambda w: w.asked[ask.KEEP].invoke()), (ask.KEEP, lambda w: w.event_generate("<Escape>"))):
        said = []
        w = ask.window(ask.words("Wind map", 14), said.append)
        texts = [c.cget("text") for f in w.winfo_children() for c in f.winfo_children() if isinstance(c, tk.Label)]
        assert texts[0] == "A run is still going on" and "It began 14 minutes ago." in texts[1]
        assert [w.asked[k].cget("text") for k in (ask.STOP, ask.KEEP)] == ["Stop the run and close", "Keep it running"]
        w.update()
        press(w)
        assert said == [word] or word == ask.KEEP and w.update() is None and said == [word]
    monkeypatch.setenv("BOHEMIAN_WIND_AT_CLOSING", "stop")
    assert ask.Question("Wind map", 1).answer() == ask.STOP
    monkeypatch.delenv("BOHEMIAN_WIND_AT_CLOSING")
    monkeypatch.setattr(ask.sys, "executable", "no-such-program")
    assert ask.Question("Wind map", 1).answer() == ask.KEEP
