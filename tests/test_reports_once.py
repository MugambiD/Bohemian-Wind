"""Several steps in one go write the reports once, after the last; a step alone writes them as before; and a run that fails or
is cancelled still leaves the reports of the steps that finished."""
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import demo
from bohemian_wind.project import RunCancelled
from bohemian_wind.reports import build

quiet = lambda m: None  # noqa: E731


@pytest.fixture()
def counted(tmp_path, monkeypatch):
    p, calls, real = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18)), [], build.write_all

    def count(project, log=print, date=None):
        calls.append([s for s in ("data", "longterm", "map", "layout") if project.result(s)])
        return real(project, log=log, date=date)
    monkeypatch.setattr(build, "write_all", count)
    return p, calls


def test_three_steps_write_the_reports_once_and_each_step_names_them(counted):
    p, calls = counted
    with p.reports_at_end(quiet):
        for s in ("data", "longterm", "map"):
            p.run(s, log=quiet)
            assert not (p.result(s) or {}).get("reports")
    assert calls == [["data", "longterm", "map"]]
    files = [x["file"] for x in p.result("data")["reports"]]
    assert files and files == [x["file"] for x in p.result("map")["reports"]] and all((p.folder / f).is_file() for f in files)
    p.run("map", log=quiet)
    assert len(calls) == 2                                                    # a step alone writes them at once, as before


def test_a_run_that_stops_half_way_leaves_the_reports_of_what_finished(counted):
    p, calls = counted
    with pytest.raises(ValueError), p.reports_at_end(quiet):
        p.run("data", log=quiet)
        raise ValueError("the next step failed")
    assert calls == [["data"]] and any(Path(x["file"]).suffix == ".docx" for x in p.result("data")["reports"])
    p.halt = lambda: True                                                     # cancelled: the finished step still gets its reports
    with pytest.raises(RunCancelled), p.reports_at_end(quiet):
        p._reports("data", quiet)
        p.check_cancelled()
    assert len(calls) == 2 and p.halt() is True


def test_nothing_that_ran_writes_nothing(counted):
    p, calls = counted
    with p.reports_at_end(quiet):
        pass
    assert calls == []
