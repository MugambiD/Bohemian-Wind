"""A run calculates: it writes no Word report, it shows its work at the top of the page, and "Create" writes the report."""
import os
import time
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import demo, reporting
from bohemian_wind.app import server as srv

JS = (Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static" / "app.js").read_text(encoding="utf-8")


def ran(app, steps):
    app.start(steps)
    t0 = time.time()
    while app.busy() and time.time() - t0 < 300:
        time.sleep(0.1)
    job = next(iter(app.jobs.values()))
    assert job.status == "done", job.error
    return job


@pytest.fixture(scope="module")
def app(tmp_path_factory):
    folder = tmp_path_factory.mktemp("run")
    was, srv.CONFIG = srv.CONFIG, folder / "config.json"
    a = srv.App()
    a.set_project(demo.create(folder / "Demo Ridge", today=date(2026, 7, 26)))
    yield a
    srv.CONFIG = was


def test_a_run_in_the_program_writes_no_report_and_create_writes_it(app):
    p = app.project
    job = ran(app, ["data", "map"])
    assert not list(p.folder.glob("reports/*.docx")) and not any("report" in x.lower() and "written" in x.lower() for x in job.log)
    assert "reports" not in p.result("data") and p.result("data")["report"]                # the data report of the checks themselves is there
    assert not reporting.status(p, "measurements")["older"]                                  # the run's own report is of that run
    row = reporting.status(p, "wind_resource")
    assert row["can_create"] and row["files"] == [] and not row["older"]
    out = app.create_report({"key": "wind_resource"})
    f = [x for x in out["made"]["files"] if x.endswith(".docx")]
    assert f and (p.folder / f[0]).is_file() and not reporting.status(p, "wind_resource")["older"]


def test_a_report_of_other_results_than_todays_says_so_and_its_age_alone_says_nothing(app):
    p = app.project
    if not reporting.status(p, "wind_resource")["files"]:
        app.create_report({"key": "wind_resource"})
    for x in reporting.status(p, "wind_resource")["files"]:
        os.utime(p.folder / x, (time.time() - 3600,) * 2)
    ran(app, ["map"])
    assert not reporting.status(p, "wind_resource")["older"]                                 # the same wind map, worked out once more
    p.update("map", {"half_km": float(p.s["map"]["half_km"]) + 1.0})
    ran(app, ["map"])
    assert reporting.status(p, "wind_resource")["older"]
    p.s.pop("reports_made")                                                                  # a report from before its results were noted: only the times are known
    assert reporting.status(p, "wind_resource")["older"]
    assert "It does not hold today's results" in JS


def test_from_the_command_line_the_reports_stand_beside_the_results(tmp_path):
    p = demo.create(tmp_path / "p", today=date(2026, 7, 26))
    p.run("data", log=lambda m: None)
    assert list(p.folder.glob("reports/*.docx")) and p.result("data")["reports"]


def test_the_work_is_shown_at_the_top_of_the_page():
    tool = JS[JS.index("  function viewTool(key)"):JS.index("  function readToolForm(key)")]
    assert "${err}${work}${form}" in tool
    assert "adv.some(p => changed(p, vals[p.key]))" in tool                                  # a filled-in starting value opens nothing
    step = JS[JS.index("  function viewStep(key)"):]
    assert step.index("alertsFor(key, st)") < step.index("runBar(key, st)") < step.index("settingsFold(key, st)")
    alerts = JS[JS.index("  function alertsFor(key, st)"):JS.index("  function resultsFor(key, st)")]
    assert "return workingPanel();" in alerts
