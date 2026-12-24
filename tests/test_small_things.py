"""Small things a laptop test of 0.6.0-dev found: words a user reads that said the wrong thing."""
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import __version__, demo, earlier, review
from bohemian_wind.loggers import esmap
from bohemian_wind.project import Project

STATIC = Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static"
JS = (STATIC / "app.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("small") / "Demo Ridge", today=date(2026, 7, 26))
    p.reports_with_runs = False
    for step in ("data", "longterm", "map"):
        p.run(step, log=lambda m: None)
    return p


def test_a_header_without_a_time_zone_says_so():
    assert "gives no time zone" in esmap._zone_note(None, "header") and "None" not in esmap._zone_note("None", "header sheet")
    assert esmap._zone_note("(GMT+05:00)", "header") == "ESMAP file: time stamps in (GMT+05:00), as the header gives them."


def test_what_is_out_of_date_is_named_as_on_the_screen(project):
    was = project.s["longterm"].copy()
    try:
        project.s["longterm"]["min_r2"] = 0.75
        said = [x["what"] for x in [review.overview(project)["next"], *review.overview(project)["also"]] if x]
        assert any(x.startswith("Run what is out of date again: Long-term correction") for x in said) and not any("longterm" in x for x in said)
    finally:
        project.s["longterm"] = was


def test_a_result_says_which_version_made_it_and_an_old_one_stays_as_it_was(project, tmp_path):
    assert project.result("map")["made_with"] == __version__ and "made_with" in earlier.SAME
    import shutil
    shutil.copytree(project.folder, tmp_path / "old")
    old = Project.open(tmp_path / "old")
    del old.s["results"]["map"]["made_with"]
    old.save()
    assert Project.open(tmp_path / "old").stale_reason("map") is None and "with version 0.6.0 or earlier" in JS


def test_the_words_on_the_screens():
    assert "Map background: terrain only" in JS and "'Offline'" not in JS
    assert "/^np-/.test(e.target.id)" in JS                                                     # Enter creates the project
    assert JS.index('data-act="close">Switch project') < JS.index("ex-foot")                    # beside the project's name, not under the long list
    assert "first start takes" in (STATIC / "index.html").read_text(encoding="utf-8")
