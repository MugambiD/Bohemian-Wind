"""The note of a calculation (.set-aside/calculation.json) is held open by another program in the moment in which the calculation ends.

Found on 2 January 2027 in an independent test. A virus scanner or a backup looks at that small file, it cannot be taken away, and it stayed without a word. The
next calculation, or the next opening of the project, took the finished calculation for one that was broken off: the copy of the earlier result was deleted, and
after a first layout all files of the new one, while the project went on to call it up to date. On Windows the file is held here with a handle of that system."""
import contextlib
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demo, earlier  # noqa: E402
from bohemian_wind import project as prj  # noqa: E402
from bohemian_wind.project import RUN_NOTE, SET_ASIDE, Project, ProjectError  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
WINDOWS = os.name == "nt"


@pytest.fixture(scope="module")
def made(tmp_path_factory) -> Path:
    p = demo.open_or_create(tmp_path_factory.mktemp("held") / "Demo Ridge")
    for step in ("data", "longterm", "map"):
        if not p.result(step):
            p.run(step, log=quiet)
    return p.folder


@pytest.fixture
def site(made, tmp_path) -> Path:
    shutil.copytree(made, tmp_path / "Demo Ridge")
    return tmp_path / "Demo Ridge"


class Held:
    """The note, held open from the first line that the calculation writes until .close(): others may read and write it, and nobody may take it away."""

    def __init__(self, folder):
        self.note, self.handle, self.patch = Path(folder) / SET_ASIDE / RUN_NOTE, None, None

    def __call__(self, line=""):
        if self.handle or self.patch or not self.note.is_file():
            return
        if WINDOWS:
            import ctypes  # noqa: PLC0415
            from ctypes import wintypes  # noqa: PLC0415
            self.k = ctypes.WinDLL("kernel32", use_last_error=True)
            self.k.CreateFileW.restype, self.k.CreateFileW.argtypes = wintypes.HANDLE, [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            self.k.CloseHandle.argtypes = [wintypes.HANDLE]
            self.handle = self.k.CreateFileW(str(self.note), 0x80000000, 1 | 2, None, 3, 0x80, None)
            assert self.handle not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
            return
        self.patch, real, rmtree = pytest.MonkeyPatch(), Path.unlink, shutil.rmtree

        def unlink(p, missing_ok=False):
            if Path(p) == self.note and self.note.is_file():
                raise PermissionError(13, "Access is denied", str(p))
            return real(p, missing_ok=missing_ok)

        def away(path, ignore_errors=False, **k):
            if Path(path) != self.note.parent or not self.note.is_file():
                return rmtree(path, ignore_errors=ignore_errors, **k)
            for q in Path(path).iterdir():                       # as Windows does it: everything but the file that is held
                if q != self.note:
                    rmtree(q) if q.is_dir() else real(q)
            if not ignore_errors:
                raise PermissionError(13, "Access is denied", str(self.note))
        self.patch.setattr(Path, "unlink", unlink)
        self.patch.setattr(shutil, "rmtree", away)

    def close(self):
        if self.handle:
            self.k.CloseHandle(self.handle)
        if self.patch:
            self.patch.undo()
        self.handle = self.patch = None


@contextlib.contextmanager
def held(folder):
    h = Held(folder)
    try:
        yield h
    finally:
        h.close()


def files(folder) -> dict:
    return {f.relative_to(folder).as_posix(): f.stat().st_size for f in sorted((folder / "layout").rglob("*")) if f.is_file()}


@pytest.mark.parametrize("then", ("the project is opened", "the next calculation runs"))
def test_the_first_layout_of_a_project_stays(site, then):
    p = Project.open(site)
    assert not p.result("layout")
    with held(site) as scanner:
        p.run("layout", log=scanner)
        assert (site / SET_ASIDE / RUN_NOTE).is_file(), "the note was not held"
    made, at = files(site), p.result("layout")["at"]
    assert "layout/turbines.csv" in made
    if then == "the project is opened":
        p = Project.open(site)
    else:
        p.run("environment", log=quiet)
    assert files(site) == made and p.status("layout") == "done" and p.result("layout")["at"] == at and not p.mended
    assert not (site / SET_ASIDE).exists()


def test_neither_the_new_result_nor_the_earlier_one_is_lost(site):
    p = Project.open(site)
    p.run("layout", log=quiet)
    was = p.result("layout")["p50_gwh"]
    p.update("layout", {"n_turbines": p.result("layout")["n_placed"] - 2})
    with held(site) as scanner:
        p.run("layout", log=scanner)
        assert (site / SET_ASIDE / RUN_NOTE).is_file() and len(earlier.listing(p)) == 1
        again = Project.open(site)                               # while the other program still looks at the note
        assert len(earlier.listing(again)) == 1 and again.result("layout")["p50_gwh"] == p.result("layout")["p50_gwh"] != was
    made = files(site)
    p = Project.open(site)
    assert files(site) == made and len(earlier.listing(p)) == 1 and not p.mended
    p.run("environment", log=quiet)
    assert files(site) == made and len(earlier.listing(p)) == 1 and not (site / SET_ASIDE).exists()


def test_a_note_that_stays_held_is_named_before_the_next_calculation(site, monkeypatch):
    monkeypatch.setattr(prj, "HELD_WAIT_S", 0.3)
    p = Project.open(site)
    with held(site) as scanner:
        p.run("layout", log=scanner)
        made = files(site)
        with pytest.raises(ProjectError, match="Another program has a file of this project open.*calculation.json"):
            p.run("environment", log=quiet)
        assert files(site) == made
    p.run("environment", log=quiet)
    assert files(site) == made and p.status("environment") == "done"


def test_a_note_that_an_earlier_version_left_costs_nothing_either(site):
    """Version 0.8.0-dev said nothing beside the note. The copies were gone, and that says it: they go only when a calculation has finished."""
    p, kept = Project.open(site), {}

    def look(line):
        note = site / SET_ASIDE / RUN_NOTE
        kept.setdefault("note", note.read_text(encoding="utf-8") if note.is_file() else None)
    p.run("layout", log=look)
    made = files(site)
    (site / SET_ASIDE).mkdir()
    (site / SET_ASIDE / RUN_NOTE).write_text(json.dumps({**json.loads(kept["note"]), "pid": 2 ** 22 + 5, "born": 0}), encoding="utf-8")
    p = Project.open(site)
    assert files(site) == made and p.status("layout") == "done" and not p.mended and not (site / SET_ASIDE).exists()
