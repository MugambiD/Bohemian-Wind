"""A calculation leaves its whole result or nothing, also when the program or the computer ends in the middle of it.

What was fixed before the first run of these tests:
  1. the program is ended in the middle of a calculation, as the window runs it and as the command line runs it; the next opening
     of the project puts every file back as it was before that calculation, to the byte and to the time it was written, leaves
     no folder over, and says what it did;
  2. a setting is tried, the program ends in the middle, the old value is set back: "up to date" then stands on the files of
     the result it names (the finding of 24 December 2026, 20:56);
  3. a copy of the program that is still at work on the project is left alone, and a second calculation is refused meanwhile;
  4. a calculation that fails, or is broken off with Ctrl+C, leaves the project as it was too;
  5. what somebody else put into the calculation's folders afterwards is not taken away;
  6. the page says once what was put in order.
Until 61b5c27 a sudden end left the files of the calculation half new: the page could say "up to date" above a turbine table,
maps and an hourly output of another layout, while the right files lay unused in .set-aside.

Run: python -m pytest tests/test_a_sudden_end_leaves_no_half_result.py -q"""
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import demo  # noqa: E402
from bohemian_wind.app import server as srv  # noqa: E402
from bohemian_wind.project import RUN_NOTE, SET_ASIDE, Project, ProjectError  # noqa: E402

quiet = lambda m: None  # noqa: E731
ROOT = Path(__file__).resolve().parents[1]
STEPS = ("data", "longterm", "map", "desk", "layout", "environment", "pack")

# A copy of the program that works on the project and ends at a chosen place, with no word and no tidying up: what a crash,
# "End task" or a power cut does. how: "window" (the run can be stopped, and looks for it) or "line" (the command line).
# at > 0: it ends at that look or line; at < 0: it holds there until the file "go on" appears, then finishes.
CHILD = """
import os, sys, time
sys.path.insert(0, sys.argv[1])
from bohemian_wind.project import Project
folder, step, how, at = sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5])
p = Project.open(folder)
p.reports_with_runs = how == "line"
seen = [0]
def here():
    seen[0] += 1
    if seen[0] == abs(at):
        if at > 0:
            os._exit(3)
        print("holding", flush=True)
        while not os.path.exists(os.path.join(folder, "go on")):
            time.sleep(0.05)
    return False
if how == "window":
    p.halt = here
p.run(step, log=(lambda m: None) if how == "window" else (lambda m: here()))
print("finished", flush=True)
"""


def picture(folder: Path) -> dict:
    """Every file and folder of a project: what is in it and when it was written."""
    out = {}
    for f in sorted(folder.rglob("*")):
        name = f.relative_to(folder).as_posix()
        out[name + ("/" if f.is_dir() else "")] = "" if f.is_dir() else (hashlib.sha256(f.read_bytes()).hexdigest(), f.stat().st_mtime_ns)
    return out


def differs(a: dict, b: dict) -> list:
    return sorted(k for k in {*a, *b} if a.get(k) != b.get(k))


def copy_of_the_program(folder: Path, step: str, how: str, at: int, wait: bool = True):
    p = subprocess.Popen([sys.executable, "-c", CHILD, str(ROOT), str(folder), step, how, str(at)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    if wait:
        out, err = p.communicate(timeout=600)
        return p.returncode, out, err
    return p


class Count:
    def __init__(self):
        self.n = 0

    def __call__(self, *_):
        self.n += 1
        return False


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    """A project with every calculation run, and how often each looks for a stop and writes a line."""
    p = demo.create(tmp_path_factory.mktemp("cut") / "Cut off", today=date(2026, 11, 18))
    p.reports_with_runs = False
    looks, lines = {}, {}
    for step in STEPS:
        p.run(step, log=quiet)
    for step in STEPS:                                       # counted in the whole project, and in a second run: what the first one stored may shorten it
        p.run(step, log=quiet)
        p.halt = c = Count()
        p.run(step, log=quiet)
        p.halt = None
        looks[step] = c.n
        p.run(step, log=(n := Count()))
        lines[step] = n.n
    return p.folder, looks, lines


@pytest.mark.parametrize("step", STEPS)
@pytest.mark.parametrize("how", ("window", "line"))
def test_the_program_ends_in_the_middle_and_the_next_opening_puts_the_project_back(site, step, how):
    folder, looks, lines = site
    n = (looks if how == "window" else lines)[step]
    assert n >= 2
    for at in sorted({max(1, n // 2), n}):                   # in the middle, and at the very last look or line
        before = picture(folder)
        code, out, err = copy_of_the_program(folder, step, how, at)
        assert code == 3 and "finished" not in out, f"{step} did not end at {at} of {n}: {code}\n{err[-600:]}"
        cut = picture(folder)
        assert (folder / SET_ASIDE / RUN_NOTE).is_file() and differs(before, cut), "nothing was at work"
        p = Project.open(folder)
        assert not differs(before, picture(folder)), f"{step}, ended at {at} of {n}: {differs(before, picture(folder))[:8]}"
        assert p.mended and "ended in the middle of a calculation" in p.mended and "as they were" in p.mended
        assert Project.open(folder).mended is None           # said once: there is nothing left to put in order


def test_up_to_date_stands_on_the_files_of_the_result_it_names(site):
    """The finding: another spacing is tried, the program ends in the middle of the layout, and the old spacing is set back."""
    folder, looks, _ = site
    p = Project.open(folder)
    assert p.status("layout") == "done"
    files = picture(folder)
    old = p.s["layout"]["along_d"]
    p.update("layout", {"along_d": old + 2.0})
    code, _, err = copy_of_the_program(folder, "layout", "window", looks["layout"])
    assert code == 3, err[-600:]
    p = Project.open(folder)
    assert p.status("layout") == "stale"
    p.update("layout", {"along_d": old})
    assert p.status("layout") == "done"
    now = picture(folder)
    assert not [k for k in differs(files, now) if k != "project.json"], [k for k in differs(files, now) if k != "project.json"][:8]


def test_a_copy_still_at_work_is_left_alone_and_a_second_calculation_is_refused(site):
    folder, looks, _ = site
    (folder / "go on").unlink(missing_ok=True)
    child = copy_of_the_program(folder, "pack", "window", -max(1, looks["pack"] // 2), wait=False)      # the last calculation: when it finishes, nothing else goes out of date
    try:
        assert child.stdout.readline().strip() == "holding", child.stderr.read()[-600:]
        at_work = picture(folder)
        p = Project.open(folder)
        assert p.mended is None and not differs(at_work, picture(folder))
        with pytest.raises(ProjectError, match="Another copy of Bohemian Wind is at work on this project"):
            p.run("environment", log=quiet)
        assert not differs(at_work, picture(folder))
    finally:
        (folder / "go on").write_text("")
        out, err = child.communicate(timeout=300)
        (folder / "go on").unlink()
    assert "finished" in out, err[-600:]
    assert not (folder / SET_ASIDE).exists()


class Fails:
    """A log that breaks the run at its n-th line."""

    def __init__(self, n: int, error):
        self.n, self.error, self.lines = n, error, 0

    def __call__(self, m):
        self.lines += 1
        if self.lines == self.n:
            raise self.error


@pytest.mark.parametrize("step", ("data", "map", "layout", "environment"))
@pytest.mark.parametrize("error", (RuntimeError("the disk is full"), KeyboardInterrupt()), ids=("fails", "ctrl-c"))
def test_a_calculation_that_fails_or_is_broken_off_leaves_the_project_as_it_was(site, step, error):
    folder, _, lines = site
    p = Project.open(folder)
    before, memory = picture(folder), json.dumps(p.s, sort_keys=True, default=str)
    with pytest.raises(type(error)):
        p.run(step, log=Fails(max(2, lines[step] // 2), error))
    assert not differs(before, picture(folder)), differs(before, picture(folder))[:8]
    assert json.dumps(p.s, sort_keys=True, default=str) == memory
    assert p.status(step) == "done" and Project.open(folder).mended is None


def test_what_somebody_else_put_there_stays_and_is_named(site):
    """Ten minutes after the calculation's last sign of life somebody saves a file of their own into one of its folders."""
    folder, looks, _ = site
    code, _, err = copy_of_the_program(folder, "desk", "window", looks["desk"])
    assert code == 3, err[-600:]
    note = folder / SET_ASIDE / RUN_NOTE
    long_ago = time.time() - 600
    os.utime(note, (long_ago, long_ago))
    mine = folder / "constraints" / "homes I counted.csv"
    mine.write_text("name,lat,lon\n")
    p = Project.open(folder)
    assert mine.is_file() and "homes I counted.csv" in p.mended and "left in place" in p.mended
    mine.unlink()


def test_a_note_this_version_does_not_know_touches_nothing(site):
    folder, _, _ = site
    side = folder / SET_ASIDE
    side.mkdir()
    (side / RUN_NOTE).write_text(json.dumps({"step": "something new", "pid": 1, "born": "never", "host": "elsewhere", "began_s": 0, "was": {"layout": None}, "had": []}))
    before = picture(folder)
    assert Project.open(folder).mended is None and not differs(before, picture(folder))
    (side / RUN_NOTE).unlink()
    side.rmdir()


def test_the_page_says_once_what_was_put_in_order(site, tmp_path, monkeypatch):
    folder, looks, _ = site
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "user" / "config.json")
    code, _, err = copy_of_the_program(folder, "environment", "window", looks["environment"])
    assert code == 3, err[-600:]
    app = srv.App()
    app.project_action({"action": "open", "folder": str(folder)})
    said = app.state()["left"]
    assert len(said) == 1 and "Noise and shadow flicker" in said[0] and "as they were" in said[0]
    app.seen_left()
    app.project_action({"action": "close"})
    app.project_action({"action": "open", "folder": str(folder)})
    assert app.state()["left"] == []


def test_a_full_disk_stops_the_calculation_before_anything_is_replaced(site, monkeypatch):
    folder, _, _ = site
    p = Project.open(folder)
    before = picture(folder)
    import shutil
    monkeypatch.setattr(shutil, "copy2", lambda *a, **k: (_ for _ in ()).throw(OSError(28, "No space left on device")))
    with pytest.raises(ProjectError, match="could not be set aside, so it was not run"):
        p.run("data", log=quiet)
    monkeypatch.undo()
    assert not differs(before, picture(folder))


def test_the_project_file_is_on_the_disk_before_it_takes_the_place_of_the_old_one(tmp_path, monkeypatch):
    """A power cut in the moment of saving leaves the old project file or the new one, not an empty one."""
    p = Project.create(tmp_path / "p", "Saved whole")
    old = (p.folder / "project.json").read_text(encoding="utf-8")
    forced = []
    real = os.fsync

    def fsync(fd):
        forced.append((p.folder / "project.json").read_text(encoding="utf-8") == old and (p.folder / "project.json.tmp").stat().st_size > 0)
        real(fd)
    monkeypatch.setattr(os, "fsync", fsync)
    p.s["name"] = "Saved whole, again"
    p.save()
    assert forced == [True]
    assert json.loads((p.folder / "project.json").read_text(encoding="utf-8"))["name"] == "Saved whole, again" and not (p.folder / "project.json.tmp").exists()


def test_a_calculation_never_starts_inside_another_one_of_the_same_project(site):
    """Were it to, the second would put back what the first is still writing."""
    folder, _, _ = site
    p = Project.open(folder)
    before = picture(folder)
    tried = []

    def inside(m):
        if not tried:
            tried.append(1)
            with pytest.raises(ProjectError, match="A calculation is still at work on this project"):
                Project.open(folder).run("pack", log=quiet)
    p.run("pack", log=inside)
    assert tried and not (folder / SET_ASIDE).exists()
    assert not [k for k in differs(before, picture(folder)) if not k.startswith(("permitting", "reports", "provenance.json", "project.json"))]
