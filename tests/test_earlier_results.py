"""A calculation that is run again does not destroy the result it had (constitution, article 8): the earlier result
stays in the project with its date, its files and its settings, it can be opened, and no calculation reads it.
Run: python -m pytest tests/test_earlier_results.py -q"""
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import __main__ as cli  # noqa: E402
from bohemian_wind import demo, earlier  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("demo") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=quiet)
    return p


@pytest.fixture
def project(finished, tmp_path):
    shutil.copytree(finished.folder, tmp_path / "copy")
    return Project.open(tmp_path / "copy")


def _files(folder: Path) -> dict:
    return {str(f.relative_to(folder)): f.read_bytes() for f in folder.rglob("*") if f.is_file()}


def test_a_rerun_with_another_setting_keeps_the_earlier_result_with_its_files_and_settings(project):
    was, files = project.result("environment"), _files(project.folder / "environment")
    limit = was["settings_used"]["noise_limit_dba"]
    project.update("environment", {"noise_limit_dba": 40})
    said = []
    project.run("environment", log=said.append)
    rows = earlier.listing(project)
    assert len(rows) == 1 and rows[0]["ran_at"] == was["at"] and rows[0]["step"] == "environment" and "Homes over a limit" in rows[0]["said"]
    place = project.folder / rows[0]["folder"]
    assert _files(place / "files") == files                                       # every file as it was, byte for byte
    assert json.loads((place / "result.json").read_text("utf-8"))["noise"]["limit_dba"] == limit
    assert json.loads((place / "about.json").read_text("utf-8"))["settings"]["noise_limit_dba"] == limit       # the settings it ran with, not today's
    assert project.result("environment")["noise"]["limit_dba"] == 40 and any("is kept in earlier/environment/" in m for m in said)
    assert (project.folder / rows[0]["picture"]).is_file()


def test_the_long_term_correction_the_wind_map_and_the_layout_are_kept_too(project):
    ats = {s: project.result(s)["at"] for s in ("longterm", "map", "layout")}
    project.update("longterm", {"min_r2": 0.1})
    project.update("map", {"height_m": 100})
    project.update("layout", {"n_turbines": 4})
    for s in ("longterm", "map", "layout"):
        project.run(s, log=quiet)
    kept = {r["step"]: r["ran_at"] for r in earlier.listing(project)}
    assert kept["map"] == ats["map"] and kept["layout"] == ats["layout"]
    assert kept.get("longterm") == ats["longterm"]
    assert not (project.folder / ".set-aside").exists()


def test_the_same_run_again_leaves_no_copy_and_a_failed_run_loses_nothing(project, monkeypatch):
    project.run("environment", log=quiet)
    assert earlier.listing(project) == [] and not (project.folder / earlier.FOLDER).exists()       # it says the same: nothing was lost
    was, files = project.result("environment")["at"], _files(project.folder / "environment")

    def broken(log=print):
        raise ProjectError("no")
    monkeypatch.setattr(project, "run_environment", broken)
    with pytest.raises(ProjectError):
        project.run("environment", log=quiet)
    assert project.result("environment")["at"] == was and _files(project.folder / "environment") == files and earlier.listing(project) == []

    def halfway(log=print):
        (project.folder / "environment" / "noise_at_homes.csv").write_text("half", encoding="utf-8")
        raise ProjectError("no")
    monkeypatch.setattr(project, "run_environment", halfway)
    with pytest.raises(ProjectError):
        project.run("environment", log=quiet)
    # written over by a run that failed: the file is put back as it was, so no copy is needed (until 61b5c27 the file stayed half new, beside a copy)
    assert _files(project.folder / "environment") == files and earlier.listing(project) == [] and not (project.folder / ".set-aside").exists()


def test_a_full_disk_stops_the_run_before_anything_is_replaced(project, monkeypatch):
    was = _files(project.folder / "environment")
    monkeypatch.setattr(earlier.shutil, "copytree", lambda *a, **k: (_ for _ in ()).throw(OSError("No space left on device")))
    with pytest.raises(ProjectError, match="was not run again"):
        project.run("environment", log=quiet)
    assert _files(project.folder / "environment") == was


def test_no_calculation_reads_an_earlier_result():
    """Only the module that keeps them, the runner that calls it, the command line and the screens name it."""
    allowed = {"earlier.py", "__main__.py", "project.py", "app/server.py"}
    for f in (ROOT / "bohemian_wind").rglob("*.py"):
        rel = f.relative_to(ROOT / "bohemian_wind").as_posix()
        if rel not in allowed:
            t = f.read_text("utf-8")
            assert "import earlier" not in t and "earlier.listing" not in t, rel
    t = (ROOT / "bohemian_wind" / "project.py").read_text("utf-8")
    assert re.findall(r"\bearlier\.\w+", t) == ["earlier.keeping"]


def test_the_command_line_and_the_screens_open_them(project, capsys):
    project.update("environment", {"noise_limit_dba": 41})
    project.run("environment", log=quiet)
    assert cli.main(["earlier", str(project.folder)]) == 0
    out = capsys.readouterr().out
    assert "Noise and shadow flicker" in out and "earlier/environment/" in out and "not for financing" in out.lower().replace("must not be used for financing", "not for financing")
    js = (ROOT / "bohemian_wind" / "app" / "static" / "app.js").read_text("utf-8")
    assert "earlierCard(key)" in js and "no calculation reads them" in js
