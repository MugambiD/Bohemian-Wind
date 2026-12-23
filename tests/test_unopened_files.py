"""A logger file that cannot be opened is the first finding and an open point, never only a gap in the measurements;
and a file deeper than Windows opens by itself is read like any other."""
import builtins
import io
import json
import os
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_height_every_format as mast  # noqa: E402

from bohemian_wind import intake, mastdata, paths, reporting, review, unopened  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

quiet = lambda *_: None  # noqa: E731
LATE = "Mast_DailyFiles_20210611-20210630_new_settings"


def daily(folder, late=LATE):
    """The invented Campbell mast as the logger's daily files; the last 20 days in a folder of their own."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "whole").mkdir()
    mast.write_toa5(folder / "whole")
    lines = (folder / "whole" / "DATA_10MIN.dat").read_text(encoding="utf-8").splitlines()
    (folder / "whole" / "DATA_10MIN.dat").unlink()
    (folder / "whole").rmdir()
    days = {}
    for ln in lines[4:]:
        days.setdefault(ln[1:11], []).append(ln)
    shut = []
    for i, (day, rows) in enumerate(days.items()):
        where = folder / (late if day >= "2021-06-11" else "Mast_DailyFiles")
        os.makedirs(paths.extended(where) if os.name == "nt" else where, exist_ok=True)
        f = where / f"MAST_X_DATA_10MIN_{i}.dat"
        with open(paths.extended(f) if os.name == "nt" else f, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines[:4] + rows) + "\n")
        if day >= "2021-06-11":
            shut.append(f.name)
    return shut


@pytest.fixture
def locked(monkeypatch):
    """Makes files of these names refuse to open, as a file without rights or behind a path too long does."""
    names, real = set(), builtins.open

    def refuse(file, *a, **k):
        if isinstance(file, (str, os.PathLike)) and Path(file).name in names:
            raise PermissionError(13, "Permission denied", str(file))
        return real(file, *a, **k)
    monkeypatch.setattr(builtins, "open", refuse)
    monkeypatch.setattr(io, "open", refuse)                          # what pathlib opens with
    return names


def test_files_that_cannot_be_opened_are_the_first_finding_and_an_open_point(tmp_path, locked):
    shut = daily(tmp_path / "data")
    p = Project.create(tmp_path / "p", "Mast", 1.0, 36.0, 500)
    p.update("data", {"folder": str(tmp_path / "data")})
    locked.update(shut)
    said = []
    p.run("data", log=said.append)
    r = p.result("data")
    first = r["findings"][0]
    assert first.startswith(f"{len(shut)} files of the data folder could not be opened") and LATE in first and "Permission denied" in first
    assert "11 Jun 2021 to 30 Jun 2021 by the name of the folder" in first and "This is no gap in the measurements" in first
    assert r["warnings"] == [first] and any(first in x for x in said) and any(f"{len(shut)} unreadable" in x for x in said)
    points = [t for _, t in reporting.open_points(p, ("measure",))]
    assert points[0] == first and next(s for s in review.stages(p) if s["key"] == "measure")["open"][0] == first
    # the reports: the finding and the open point
    from docx import Document
    f = next(p.folder / x for x in reporting.create(p, "wind_resource", log=quiet)["files"] if x.endswith(".docx"))
    d = Document(f)
    text = "\n".join([q.text for q in d.paragraphs] + [c.text for t in d.tables for r_ in t.rows for c in r_.cells])
    assert text.count("could not be opened") >= 2
    assert first in (p.folder / r["run_dir"] / "findings.txt").read_text(encoding="utf-8").splitlines()[0]
    assert "not opened" in (p.folder / r["run_dir"] / "inputs.csv").read_text(encoding="utf-8")


def test_a_gap_beside_files_that_cannot_be_opened_names_them(tmp_path, locked):
    shut = daily(tmp_path / "data")
    keep = shut[-1]                                                   # the last day opens, so that the days before it are a gap
    locked.update(x for x in shut if x != keep)
    out = intake.run_checks(tmp_path / "data", tmp_path / "out", log=quiet)
    gaps = [f for f in out["findings"] if f.startswith("No data from")]
    assert gaps and "19 files that cover these days could not be opened: the mast may have measured then." in gaps[0]


def test_with_every_file_open_nothing_is_said(tmp_path):
    daily(tmp_path / "data")
    out = intake.run_checks(tmp_path / "data", tmp_path / "out", log=quiet)
    assert "warnings" not in out and not any("could not be opened" in f for f in out["findings"]) and out["findings"][0].startswith("Data:")
    assert not list((tmp_path / "out").rglob(unopened.FILE))


def test_an_nrg_export_that_cannot_be_opened_is_said_first_too(tmp_path, locked):
    (tmp_path / "data").mkdir()
    mast.write_sympro(tmp_path / "data")
    last = sorted(f.name for f in (tmp_path / "data").iterdir())[-1]
    locked.add(last)
    out = intake.run_checks(tmp_path / "data", tmp_path / "out", log=quiet)
    assert out["findings"][0].startswith("1 file of the data folder could not be opened") and out["warnings"] == out["findings"][:1]
    assert "Permission denied" in out["findings"][0]
    m = mastdata.open_mast(tmp_path / "data", tmp_path / "tool", log=quiet)
    assert "could not be opened" in m.notes[0]


def test_a_damaged_file_and_a_lock_file_of_excel(tmp_path):
    daily(tmp_path / "data")
    (tmp_path / "data" / "Mast_DailyFiles" / "bad_20210105.dat").write_bytes(b'"TOA5","MAST_X"\n\x00\x01')
    (tmp_path / "data" / "~$notes.xlsx").write_bytes(b"x")
    out = intake.run_checks(tmp_path / "data", tmp_path / "out", log=quiet)
    assert out["findings"][0].startswith("1 file of the data folder") and "05 Jan 2021 by the names of the files" in out["findings"][0]


def test_dates_are_read_from_names_only_where_they_are_dates():
    d = unopened.days_in
    assert [str(x) for x in d("X_DailyDataFiles_20260211-20260228_New")] == ["2026-02-11", "2026-02-28"]
    assert [str(x) for x in d("m_2021-03-05_10.00")] == ["2021-03-05"] and d("logger_120260211") == [] and d("20211305") == [] and d("SN20210231") == []
    rows = unopened.rows([(f"/d/a/{i}.dat", "x") for i in range(3)] + [("/d/a/1.dat", "again")])
    assert len(rows) == 3 and "their dates are not in the names" in unopened.finding(rows)
    assert "may hold these days" in unopened.beside(rows, __import__("datetime").date(2021, 1, 1), __import__("datetime").date(2021, 1, 9))


def test_the_long_form_of_a_path_and_back():
    assert paths.shown("\\\\?\\C:\\a\\b") == "C:\\a\\b" and paths.shown("\\\\?\\UNC\\server\\x") == "\\\\server\\x" and paths.shown("/a") == "/a"
    if os.name == "nt":
        assert paths.extended("C:\\a\\..\\b") == "\\\\?\\C:\\b" and paths.extended("\\\\server\\x") == "\\\\?\\UNC\\server\\x"
        assert paths.reach("C:\\a") == Path("C:\\a") and str(paths.reach("C:\\" + "a" * 300)).startswith("\\\\?\\C:\\")
    else:
        assert paths.reach("/" + "a" * 300) == Path("/" + "a" * 300)


@pytest.mark.skipif(os.name != "nt", reason="only Windows limits the length of a path")
@pytest.mark.parametrize("deep_root", [False, True])
def test_on_windows_a_file_deeper_than_it_opens_by_itself_is_read(tmp_path, deep_root):
    """Found on a real PC: 18 daily files in a folder with a long name were counted as a gap of 18 days."""
    root = tmp_path / "data" / (("deep_" + "x" * 120 + "\\" + "y" * 120) if deep_root else "short")
    os.makedirs(paths.extended(root))
    late = LATE if deep_root else LATE + "_" + "z" * 200
    names = daily_into(root, late)
    f = root / late / names[-1]
    assert len(str(f)) > 259
    import winreg
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as k:
        on = winreg.QueryValueEx(k, "LongPathsEnabled")[0]
    if not on:                                                        # as on a new PC: by itself Windows does not open it
        with pytest.raises(OSError):
            open(f, "rb").close()
    p = Project.create(tmp_path / "p", "Mast", 1.0, 36.0, 500)
    p.update("data", {"folder": str(root)})
    p.run("data", log=quiet)
    r = p.result("data")
    assert "warnings" not in r and r["period"][1].startswith("2021-06-30") and r["findings"][0].startswith("Data:")
    assert not any(re.match("No data from", x) for x in r["findings"])
    inputs = (p.folder / r["run_dir"] / "inputs.csv").read_text(encoding="utf-8")
    assert f"{late}/{names[-1]}" in inputs and "not opened" not in inputs and "\\\\?" not in json.dumps(p.s)
    before = intake.folder_signature(root)
    with open(paths.extended(f), "a", encoding="utf-8") as fh:
        fh.write("\n")
    assert intake.folder_signature(root) != before


def daily_into(root, late):
    """daily(), but into a folder that may itself be too deep for Windows to open."""
    import shutil
    import tempfile
    with tempfile.TemporaryDirectory(prefix="bw") as side:
        names = daily(Path(side) / "d", "late")
        for sub, to in (("Mast_DailyFiles", "Mast_DailyFiles"), ("late", late)):
            shutil.copytree(Path(side) / "d" / sub, paths.extended(root / to))
    return names
