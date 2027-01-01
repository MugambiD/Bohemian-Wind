"""A finished calculation is not lost because another program has the project file open.

Found on 30 December 2026 on Windows: a program looked at project.json in the moment a layout was saved, Windows answered "Access is
denied" (WinError 5), and the finished layout was taken away again. What was fixed before the first run of these tests:
  1. the save asks again for some seconds, so a short look costs nothing;
  2. a file that can be read by others but not replaced is written into;
  3. a file that stays closed: the calculation keeps its result and its files, the new project file waits beside the old one, and
     the log and the page say so in plain words;
  4. it is put in as soon as the file is free, by this copy of the program or by the next one that opens the project;
  5. a project file that was cut off in the middle of being written opens from the whole copy beside it;
  6. a calculation cut off by the end of the program still leaves the project as it was, also when the file was held before it.

Run: python -m pytest tests/test_a_project_file_held_by_another_program.py -q"""
import builtins
import contextlib
import json
import os
import shutil
import sys
import threading
import time
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, paths  # noqa: E402
from bohemian_wind import project as prj  # noqa: E402
from bohemian_wind.app import server as srv  # noqa: E402
from bohemian_wind.project import FILE, WAITING, Project, ProjectError  # noqa: E402

WINDOWS = os.name == "nt"
quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def ready(tmp_path_factory) -> Path:
    """A small project with its mast data read."""
    p = demo.create(tmp_path_factory.mktemp("held") / "site", today=date(2026, 11, 18))
    p.run("data", log=quiet)
    return p.folder


@pytest.fixture()
def site(ready, tmp_path) -> Path:
    return Path(shutil.copytree(ready, tmp_path / "site"))


@pytest.fixture(autouse=True)
def soon(monkeypatch):
    monkeypatch.setattr(prj, "HELD_WAIT_S", 0.4)


@contextlib.contextmanager
def held(folder: Path, read_only: bool = False):
    """Another program has project.json open. read_only: one that lets others write into it, as most readers do."""
    f = str(Path(folder) / FILE)
    if WINDOWS:
        import ctypes  # noqa: PLC0415
        from ctypes import wintypes  # noqa: PLC0415
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype, k.CreateFileW.argtypes = wintypes.HANDLE, [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        h = k.CreateFileW(f, 0x80000000, 1 | (2 if read_only else 0), None, 3, 0x80, None)      # read; others may read (and write), never replace
        assert h not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
        try:
            yield
        finally:
            k.CloseHandle(h)
        return
    real, real_open, mine = os.replace, builtins.open, threading.Event()
    same = lambda p: os.path.abspath(str(p)) == os.path.abspath(f)  # noqa: E731

    def replace(a, b, **kw):
        if same(b) and not mine.is_set():
            raise PermissionError(13, "Access is denied", str(b))
        return real(a, b, **kw)

    def opened(p, mode="r", *a, **kw):
        if not read_only and not mine.is_set() and same(p) and set(mode) & set("wa+"):
            raise PermissionError(13, "Permission denied", str(p))
        return real_open(p, mode, *a, **kw)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(os, "replace", replace)
        m.setattr(paths, "open", opened, raising=False)
        yield
        mine.set()


def on_disk(folder) -> dict:
    return json.loads((Path(folder) / FILE).read_text(encoding="utf-8"))


def test_a_short_look_costs_nothing(site, monkeypatch):
    monkeypatch.setattr(prj, "HELD_WAIT_S", 10.0)
    p = Project.open(site)
    go = threading.Event()

    def look():
        with held(site):
            go.set()
            time.sleep(0.7)
    t = threading.Thread(target=look)
    t.start()
    go.wait(5)
    t0 = time.time()
    p.update("name", {"name": "Saved after the look"})
    t.join()
    assert time.time() - t0 > 0.4 and not p.held and on_disk(site)["name"] == "Saved after the look"
    assert not (site / WAITING).exists() and not (site / (FILE + ".tmp")).exists()


def test_a_reader_that_lets_others_write_does_not_stop_a_save(site):
    p = Project.open(site)
    with held(site, read_only=True):
        p.update("name", {"name": "Written into the old file"})
        assert not p.held and on_disk(site)["name"] == "Written into the old file"
        p.s["name"] = "S"                                             # a shorter one leaves nothing of the longer one behind
        p.save()
    assert on_disk(site)["name"] == "S" and not (site / (FILE + ".tmp")).exists() and not (site / WAITING).exists()
    assert not p.changed_on_disk()


def test_a_finished_calculation_keeps_its_result_and_says_why_it_waits(site):
    p = Project.open(site)
    before, log = p.result("data")["at"], []
    with held(site):
        got = p.run("data", log=log.append)
        assert p.held and p.result("data")["at"] == got["at"] != before
        assert on_disk(site)["results"]["data"]["at"] == before                               # the file itself is still the old one
        assert json.loads((site / WAITING).read_text(encoding="utf-8"))["results"]["data"]["at"] == got["at"]
        assert (site / got["folder"]).is_dir() if got.get("folder") else True
        said = log[-1]
        assert "Another program has the project file open" in said and "Nothing is lost" in said and WAITING in said and "Error" not in said
        assert not p.settle() and p.status("data") == "done"
    assert p.settle() and not p.held and p.held_words() == ""
    assert on_disk(site)["results"]["data"]["at"] == got["at"] and not (site / WAITING).exists()


def test_the_next_opening_puts_it_in(site):
    p = Project.open(site)
    with held(site):
        got = p.run("data", log=quiet)
        again = Project.open(site)                                    # another copy, while the file is still held: it knows the result
        assert again.held and again.result("data")["at"] == got["at"]
    fresh = Project.open(site)
    assert fresh.result("data")["at"] == got["at"] and not fresh.held and "It is in the project file now" in fresh.mended
    assert on_disk(site)["results"]["data"]["at"] == got["at"] and not (site / WAITING).exists()
    assert Project.open(site).mended is None                          # said once


def test_a_project_changed_since_by_somebody_else_keeps_both_states(site):
    p = Project.open(site)
    with held(site):
        p.update("name", {"name": "The one that waited"})
    d = on_disk(site)
    d["name"] = "Changed by hand"
    time.sleep(0.02)
    (site / FILE).write_text(json.dumps(d), encoding="utf-8")
    os.utime(site / FILE, ns=(time.time_ns() + 10**9, time.time_ns() + 10**9))
    fresh = Project.open(site)
    kept = [f for f in site.glob("project from *.json")]
    assert fresh.s["name"] == "Changed by hand" and len(kept) == 1 and kept[0].name in fresh.mended
    assert json.loads(kept[0].read_text(encoding="utf-8"))["name"] == "The one that waited" and not (site / WAITING).exists()


def test_a_file_cut_off_in_the_middle_opens_from_the_whole_copy_beside_it(site):
    whole = (site / FILE).read_text(encoding="utf-8")
    (site / FILE).write_text(whole[:len(whole) // 2], encoding="utf-8")
    with pytest.raises(ProjectError, match="cannot be read"):
        Project.open(site)
    (site / (FILE + ".tmp")).write_text(whole, encoding="utf-8")
    p = Project.open(site)
    assert "cut off in the middle" in p.mended and on_disk(site) == json.loads(whole) and not (site / (FILE + ".tmp")).exists()


def test_a_calculation_cut_off_while_the_file_is_held_leaves_the_project_as_it_stood(site, monkeypatch):
    """The state before the calculation is the one that waited, not the older one in the file."""
    p = Project.open(site)
    with held(site):
        p.update("name", {"name": "Before the calculation"})
        note = {}

        def cut(self, log):
            self.s["name"] = "Half done"
            self.save()
            side = self.folder / prj.SET_ASIDE
            note.update(json.loads((side / prj.RUN_NOTE).read_text(encoding="utf-8")), pid=2 ** 22 + 5, born=0)
            shutil.copytree(side, self.folder.parent / "aside")       # as it stands when the program ends here
            raise KeyboardInterrupt
        monkeypatch.setattr(Project, "run_data", cut)
        with pytest.raises(KeyboardInterrupt):
            p.run("data", log=quiet)
        assert p.s["name"] == "Before the calculation" and json.loads((site / WAITING).read_text(encoding="utf-8"))["name"] == "Before the calculation"
        (site / WAITING).write_text((site / WAITING).read_text(encoding="utf-8").replace("Before the calculation", "Half done"), encoding="utf-8")
        shutil.copytree(site.parent / "aside", site / prj.SET_ASIDE)
        (site / prj.SET_ASIDE / prj.RUN_NOTE).write_text(json.dumps(note), encoding="utf-8")
    fresh = Project.open(site)
    assert fresh.s["name"] == "Before the calculation" and "ended in the middle of a calculation" in fresh.mended
    assert not (site / WAITING).exists() and not (site / prj.SET_ASIDE).exists()


def test_a_result_file_open_in_another_program_is_named(site, monkeypatch):
    p = Project.open(site)
    before = p.result("data")["at"]

    def no(self, log):
        raise PermissionError(13, "Permission denied", str(self.folder / "layout" / "turbines.csv"))
    monkeypatch.setattr(Project, "run_data", no)
    with pytest.raises(ProjectError, match=r"turbines\.csv could not be written: another program has it open"):
        p.run("data", log=quiet)
    assert p.result("data")["at"] == before


def test_the_page_is_told_and_told_when_it_is_over(site, tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "user_dir", lambda: tmp_path / "user", raising=False)
    app = srv.App()
    app.tidied.set()
    app.set_project(Project.open(site))
    assert app.state()["project"]["held"] == ""
    with held(site):
        app.project.update("name", {"name": "Told"})
        assert "Another program has the project file open" in app.state()["project"]["held"]
    st = app.state()                                                  # the page asks again: the file is free, and it is put in
    assert st["project"]["held"] == "" and st["project"]["name"] == "Told" and on_disk(site)["name"] == "Told"


# ---------- a folder that was just written, and another program looks into it (1 January 2027) ----------
# The result a calculation has is copied aside first, under a name for the time being, and then gets its last name. A virus scan or the search index had a file of that
# copy open, Windows answered "Access is denied", and the calculation did not run at all.

@contextlib.contextmanager
def looked_into(monkeypatch, which):
    """Another program reads a file in the folder that is to get its last name. which: a function of its path."""
    hands, free = [], threading.Event()

    def watched(real):
        def call(a, b, **kw):
            if which(Path(a)) and not free.is_set():
                if not WINDOWS:
                    raise PermissionError(13, "Access is denied", str(a))
                if not hands:                                       # as Python opens a file, others may read it, and not rename it or its folder
                    hands.append(open(next(q for q in sorted(Path(a).rglob("*")) if q.is_file()) if Path(a).is_dir() else a, "rb"))
            return real(a, b, **kw)
        return call

    def let_go():
        free.set()
        for h in hands:
            h.close()
    for name in ("replace", "rename"):
        monkeypatch.setattr(os, name, watched(getattr(os, name)))
    yield let_go
    let_go()


def _folder(tmp_path) -> Path:
    part = tmp_path / "20270101-215520.part"
    (part / "files").mkdir(parents=True)
    (part / "files" / "a.csv").write_text("1,2", encoding="utf-8")
    (part / "about.json").write_text("{}", encoding="utf-8")
    return part


def test_a_short_look_into_a_folder_only_costs_a_moment(tmp_path, monkeypatch):
    part, place = _folder(tmp_path), tmp_path / "20270101-215520"
    with looked_into(monkeypatch, lambda q: q == part) as free:
        t = threading.Timer(0.4, free)
        t.start()
        t0 = time.monotonic()
        paths.last_name(part, place, 5.0)
        assert 0.2 < time.monotonic() - t0 < 4.0
        t.join()
    assert (place / "files" / "a.csv").read_text(encoding="utf-8") == "1,2" and (place / "about.json").is_file() and not part.exists()


@pytest.mark.parametrize("kind", ["folder", "file"])
def test_a_long_look_is_got_round_with_a_copy(tmp_path, monkeypatch, kind):
    part, place = _folder(tmp_path), tmp_path / "20270101-215520"
    if kind == "file":
        part, place = part / "files" / "a.csv", tmp_path / "a.csv"
    with looked_into(monkeypatch, lambda q: q == part):
        paths.last_name(part, place, 0.3)
        assert (place / "files" / "a.csv" if kind == "folder" else place).read_text(encoding="utf-8") == "1,2"


def test_a_file_in_place_is_replaced_and_a_folder_never(tmp_path):
    (tmp_path / "new").write_text("new", encoding="utf-8")
    (tmp_path / "old").write_text("old", encoding="utf-8")
    paths.last_name(tmp_path / "new", tmp_path / "old")
    assert (tmp_path / "old").read_text(encoding="utf-8") == "new" and not (tmp_path / "new").exists()
    part, place = _folder(tmp_path), tmp_path / "20270101-215520"
    (place / "kept").mkdir(parents=True)
    with pytest.raises(OSError):
        paths.last_name(part, place, 0.1)
    assert (place / "kept").is_dir() and not (place / "files").exists() and (part / "about.json").is_file()


def test_a_calculation_runs_while_another_program_looks_at_the_result_it_replaces(site, monkeypatch):
    p = Project.open(site)
    was = p.run("longterm", log=quiet)["at"]
    p.update("longterm", {"min_r2": 0.1})
    monkeypatch.setattr(paths, "LOOKED_AT_S", 0.3)
    with looked_into(monkeypatch, lambda q: q.name.endswith(".part") and q.parent.name == "longterm"):
        now = p.run("longterm", log=quiet)
    assert now["settings_used"]["min_r2"] == 0.1 and p.result("longterm")["at"] == now["at"]
    kept = [f for f in (site / "earlier" / "longterm").glob("*/about.json") if not f.parent.name.endswith(".part")]
    assert len(kept) == 1 and json.loads(kept[0].read_text(encoding="utf-8"))["ran_at"] == was
