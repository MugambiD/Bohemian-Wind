"""What a report says of itself agrees with the screen: its open points, its chapters, and the method its map was made with."""
import re
from datetime import date
from pathlib import Path

import pytest
from docx import Document

from bohemian_wind import assumptions, demo, reporting, review

JS = (Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static" / "app.js").read_text(encoding="utf-8")
WORD = ("wind_resource", "layout_energy", "summary")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("agree") / "Demo Ridge", today=date(2026, 7, 26))
    p.reports_with_runs = False
    for step in ("data", "map", "layout"):
        p.run(step, log=lambda m: None)
    return p


@pytest.mark.parametrize("key", WORD)
def test_a_report_counts_the_open_points_the_reports_page_counts_and_lists_every_chapter(project, key):
    row = reporting.status(project, key)
    made = reporting.create(project, key, log=lambda m: None)
    d = Document(next(project.folder / f for f in made["files"] if f.endswith(".docx")))
    text = [p.text for p in d.paragraphs]
    n = next(int(m.group(1)) for t in text if (m := re.match(r"(\d+) points? open", t)))
    assert n == row["open"] > 0
    chapters = [p.text for p in d.paragraphs if p.style.name == "Heading 1"]
    at = text.index("Contents")
    listed = [m.group(1) for t in text[at + 1:at + 1 + len(chapters)] if (m := re.match(r"\d+\s{4}(.+)", t))]
    assert listed == chapters and chapters[-1] == "Assumptions and evidence"


def test_a_method_chosen_after_the_run_is_not_the_method_of_the_map(project):
    was = project.s["map"]["engine"]
    try:
        project.update("map", {"engine": "cfd"})
        assert project.stale_reason("map") and project.flow_model("map") == "linear" == project.flow_model("layout")
        used = next(m for m in assumptions.models_used(project) if m["family"] == "flow")
        assert used["key"] == "linear"
        assert "OpenFOAM" not in str(review.overview(project).get("models") or review.overview(project))
    finally:
        project.update("map", {"engine": was})
    assert "model('flow', P.map.engine)" not in JS and "lab('flow', P.map.engine)" not in JS and "madeWith(r, 'engine', P.map.engine)" in JS
