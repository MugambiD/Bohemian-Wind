"""Every calculation can be stopped in the middle, the last one of a run too, and leaves the project as it was.

What was fixed before the first run of these tests:
  1. wherever the stop falls, in a first run and in a second one, every file of the project is as it was before, to the byte
     and to the time it was written, no folder is left over, and the results and settings are what they were;
  2. a stop does not wait for a server that does not answer, nor for another maker's program, and what a server sends after
     the stop is written nowhere;
  3. the page shows "Stop" while the last calculation of a run is at work, and it works;
  4. closing the program in the middle of a calculation is a stop too.
Until 541eb86 only the CFD run and the layout could be stopped; any other calculation showed no "Stop" when it was the last.

BW_TEST_EVERY_LOOK=1 stops each calculation at every single place where it looks, not at four of them (some minutes).
Run: python -m pytest tests/test_stop_in_any_calculation.py -q"""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import convert, demo, modules, stopping, workflows  # noqa: E402
from bohemian_wind.app import server as srv  # noqa: E402
from bohemian_wind.project import Project, RunCancelled  # noqa: E402

quiet = lambda m: None  # noqa: E731
STEPS = ("data", "longterm", "map", "desk", "layout", "environment", "pack", "compare")


def picture(folder: Path) -> dict:
    """Every file and folder of a project: what is in it and when it was written. project.json by its words (a stop writes it again)."""
    out = {}
    for f in sorted(folder.rglob("*")):
        name = f.relative_to(folder).as_posix()
        if f.is_dir():
            out[name + "/"] = ""
        elif name == "project.json":
            out[name] = json.loads(f.read_text(encoding="utf-8"))
        else:
            out[name] = (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns)
    return out


def do(project, step: str, look, log=quiet) -> None:
    """One calculation as the application runs it, with look() where it looks for a stop."""
    project.halt = look
    try:
        with stopping.heed(look):
            workflows.run_one(project, step, log=log) if step == "compare" else project.run(step, log=log)
    finally:
        project.halt = None


class From:
    """Says "stop" from the n-th look on."""

    def __init__(self, n: int):
        self.n, self.looks = n, 0

    def __call__(self) -> bool:
        self.looks += 1
        return self.looks > self.n


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("stop") / "Stop here", today=date(2026, 11, 18))
    p.reports_with_runs = False                              # as in the application: a run calculates
    return p


def stopped_at(project, step: str, n: int) -> bool:
    """Stops the calculation at its look n + 1 and compares the project with what it was. False when it was finished before that."""
    before, memory = picture(project.folder), json.dumps(project.s, sort_keys=True, default=str)
    stop = From(n)
    try:
        do(project, step, stop)
    except RunCancelled:
        now = picture(project.folder)
        changed = sorted(k for k in {*before, *now} if before.get(k) != now.get(k))
        assert not changed, f"{step}, stopped at look {n + 1}: {changed[:8]}"
        assert json.dumps(project.s, sort_keys=True, default=str) == memory
        return True
    assert stop.looks <= n, f"{step} went on after a stop at look {n + 1}"
    return False


@pytest.mark.parametrize("step", STEPS)
def test_a_stop_anywhere_in_a_calculation_leaves_the_project_as_it_was(project, step):
    """In the order of a project: each calculation is stopped in its first run, and with a result there in a later one."""
    if step in ("layout", "environment", "compare"):
        pytest.importorskip("py_wake")
    assert stopped_at(project, step, 0)
    if stopped_at(project, step, 3) and stopped_at(project, step, 9):
        do(project, step, From(10 ** 9))
    count = From(10 ** 9)                                    # what it had stored may shorten the next run: that one is counted
    do(project, step, count)
    looks = count.looks
    assert looks >= 3, f"{step} looks for a stop only {looks} times"
    for n in range(looks) if os.environ.get("BW_TEST_EVERY_LOOK") else sorted({0, looks // 3, 2 * looks // 3, looks - 1}):
        assert stopped_at(project, step, n), f"{step}: {looks} looks were counted, and it was finished at look {n + 1}"


# ---------- waiting for somebody else ----------

class Slow:
    """A server that answers after some time, with what an address is given for."""

    def __init__(self, seconds: float, body: bytes):
        self.seconds, self.body, self.asked, self.sent, self.first = seconds, body, 0, 0, None

    def __call__(self, req, timeout=None, **_):
        self.first = self.first or time.time()
        self.asked += 1
        time.sleep(self.seconds)
        self.sent += 1
        return Answer(self.body)


class Answer(io.BytesIO):
    status, headers = 200, {}


@pytest.mark.parametrize("step", ("longterm", "map", "buildings"))
def test_a_stop_does_not_wait_for_a_server_and_a_late_answer_is_written_nowhere(tmp_path, monkeypatch, step):
    """The reference from NASA POWER, a tile of the terrain, the buildings round the site: each from a server that takes two seconds."""
    p = demo.create(tmp_path / "p", today=date(2026, 11, 18))
    p.reports_with_runs = False
    p.run("data", log=quiet)
    p.s["demo"] = False
    p.s["longterm"].update(source="download")
    p.save()
    shutil.rmtree(p.folder / "terrain", ignore_errors=True)                          # none yet: the wind map has to fetch it
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    years = {f"{y}{m:02d}": 6.0 for y in range(2001, 2027) for m in range(1, 14)}
    days = {f"2026{m:02d}{d:02d}": 6.0 for m in range(1, 12) for d in range(1, 29)}
    late = Slow(2.0, json.dumps({"properties": {"parameter": {"WS50M": {**years, **days}}}}).encode())
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", late)
    before = picture(p.folder)
    with pytest.raises(RunCancelled):
        do(p, step, lambda: late.asked > 0 and time.time() - late.first > 0.3)          # the user presses Stop while the server is thinking
    assert late.asked == 1 and late.sent == 0, "the run waited for the server"
    assert picture(p.folder) == before
    t0 = time.time()
    while late.sent == 0 and time.time() - t0 < 10:
        time.sleep(0.05)
    time.sleep(0.5)                                          # the answer has come by now: it goes nowhere, and nothing more is asked
    assert late.sent == 1 and late.asked == 1 and picture(p.folder) == before


def test_a_stop_ends_another_makers_program_and_takes_the_half_written_file_away(tmp_path, monkeypatch):
    """The converter of the logger's maker writes a file at a time: the one it was writing would be taken for a whole one the next time."""
    raw, out = tmp_path / "raw", tmp_path / "out"
    raw.mkdir(), out.mkdir()
    for n in ("a", "b"):
        (raw / f"{n}.rld").write_bytes(b"raw")
    (out / "earlier.txt").write_text("from an earlier run")
    code = "import sys, time, pathlib\no = pathlib.Path(sys.argv[1])\n(o / 'a_meas.txt').write_text('whole')\n(o / 'b_meas.txt').write_text('ha')\nprint('at work', flush=True)\ntime.sleep(60)\n"
    monkeypatch.setattr(convert, "build_command", lambda exe, folder, out_dir, *_: [sys.executable, "-c", code, str(out_dir)])
    seen = lambda: (out / "b_meas.txt").exists()  # noqa: E731
    t0 = time.time()
    with stopping.heed(seen), pytest.raises(stopping.Stopped):
        convert.convert_tree(raw, out, "converter", log=quiet)
    assert time.time() - t0 < 20 and sorted(f.name for f in out.iterdir() if f.name != convert.RECORD) == ["earlier.txt"]
    # nobody stops it: it is run to its end, and what it says is read as before
    monkeypatch.setattr(convert, "build_command", lambda exe, folder, out_dir, *_: [sys.executable, "-c", "print('Decryption failed')"])
    assert "decryption failed" in convert.convert_tree(raw, out, "converter", log=quiet)["errors"][0]
    monkeypatch.setattr(convert, "build_command", lambda exe, folder, out_dir, *_: [sys.executable, "-c", "import time; time.sleep(60)"])
    t0 = time.time()
    assert "timed out" in convert.convert_tree(raw, out, "converter", log=quiet, timeout_s=1)["errors"][0] and time.time() - t0 < 20


def test_waiting_patiently_hands_on_results_and_errors():
    assert stopping.patiently(lambda: 7) == 7                                          # nobody can stop it: no thread of its own
    with stopping.heed(lambda: False):
        assert stopping.patiently(lambda: (threading.current_thread() is threading.main_thread(), stopping.asked())) == (False, False)
        with pytest.raises(KeyError):
            stopping.patiently(lambda: {}["x"])
        r = stopping.run([sys.executable, "-c", "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"], timeout=60)
        assert (r.returncode, r.stdout.strip(), r.stderr.strip()) == (3, b"out", b"err")
        with pytest.raises(subprocess.TimeoutExpired):
            stopping.run([sys.executable, "-c", "import time; time.sleep(60)"], timeout=0.5)
    with stopping.heed(lambda: True), pytest.raises(stopping.Stopped):
        stopping.patiently(lambda: time.sleep(60))


# ---------- in the application ----------

def screening(self, log=print):
    """Noise and shadow flicker as a project with thousands of homes has it: half a minute of work, a table at a time."""
    log("Noise and shadow flicker at every home ...")
    for i in range(300):
        self.path("environment", f"home_{i}.csv").write_text("half a table")
        log(f"  home {i + 1} of 300")
        time.sleep(0.1)
    return self._store("environment", {})


@pytest.fixture
def slow(tmp_path, monkeypatch):
    """The application, as its own server runs it, with a project whose screening takes half a minute."""
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "user" / "config.json")
    p = demo.create(tmp_path / "p", today=date(2026, 11, 18))
    p.run("data", log=quiet)
    monkeypatch.setattr(Project, "run_environment", screening)
    server, app, url = srv.serve(0, open_browser=False, project=p.folder, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    app.url = url
    yield app
    app.close()
    server.shutdown()
    server.server_close()


def until(what, seconds: float, why: str):
    t0 = time.time()
    while time.time() - t0 < seconds:
        if got := what():
            return got
        time.sleep(0.05)
    raise AssertionError(why)


def test_the_last_calculation_of_a_run_is_stopped_and_what_was_finished_before_it_is_kept(slow):
    p = slow.project
    job = slow.start(["longterm", "environment"])
    run = slow.jobs[job["id"]]
    until(lambda: (p.folder / "environment").is_dir(), 60, "the second calculation did not begin")
    assert run.current == "environment" and run.done == ["longterm"]
    after_first = {k: v for k, v in picture(p.folder).items() if not k.startswith(("environment/", ".set-aside", "project.json"))}
    t0 = time.time()
    assert slow.halt()["stopping"]
    until(lambda: run.status != "running", 10, "it went on after the stop")
    assert time.time() - t0 < 5
    j = run.view()
    assert (j["status"], j["kind"], j["done"]) == ("error", "cancelled", ["longterm"])
    assert j["error"] == f"Stopped before it was finished, so it left no new result. What this run had finished before it is kept: {modules.title('longterm')}."
    assert {k: v for k, v in picture(p.folder).items() if k != "project.json"} == after_first
    assert p.status("longterm") == "done" and p.result("environment") is None


def test_closing_the_program_in_the_middle_of_a_calculation_is_a_stop(slow):
    before = picture(slow.project.folder)
    slow.start(["environment"])
    until(lambda: (slow.project.folder / "environment").is_dir(), 60, "the calculation did not begin")
    slow.close()
    assert not slow.busy() and picture(slow.project.folder) == before


@pytest.mark.screen
def test_the_page_shows_stop_while_the_last_calculation_is_at_work(slow):
    import on_screen  # noqa: PLC0415
    p = slow.project
    before = picture(p.folder)
    with on_screen.browser() as b:
        page = on_screen.page_of(b, slow.url)
        slow.start(["longterm", "environment"])                                             # as the button of a workflow starts its calculations
        until(lambda: (p.folder / "environment").is_dir(), 60, "the last calculation did not begin")
        page.reload()                                                                       # a window that is opened in the middle of it
        page.wait_for_function("document.querySelector('#main .page') !== null", timeout=60_000)
        for view in ("home", "environment", "reports"):
            on_screen.go(page, view)
            page.wait_for_function("document.querySelector('#foot').innerText.includes('Working')", timeout=10_000)
            stops = page.evaluate("""() => [...document.querySelectorAll('.stop[data-act="halt"]')].filter(e => e.checkVisibility()).map(e => e.innerText.trim())""")      # all in one look: the page may draw itself again at any moment
            assert stops and set(stops) == {"Stop"}, f"{view}: {stops}"
        page.click("#foot .stop")
        page.wait_for_function("document.querySelector('#toast').innerText.includes('Stopped')", timeout=10_000)
        until(lambda: not slow.busy(), 5, "it went on after the stop")
        assert "Working" not in page.inner_text("#foot") and not page.faults
        on_screen.go(page, "environment")
        page.wait_for_function("document.querySelector('#main').innerText.includes('You stopped this run.')", timeout=10_000)
    now = picture(p.folder)
    assert {k: v for k, v in now.items() if not k.startswith(("longterm", "project.json", "provenance.json", "maps"))} \
        == {k: v for k, v in before.items() if not k.startswith(("longterm", "project.json", "provenance.json", "maps"))}
