"""A layout made without any homes says so first, on the page and in the reports, and never claims a distance kept from them."""
import shutil
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import assumptions, demo, reporting, review
from bohemian_wind.environment import constraints
from bohemian_wind.project import NoHomes, Project

JS = (Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static" / "app.js").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("homes") / "Demo Ridge", today=date(2026, 7, 26))
    for step in ("data", "map", "layout"):
        p.run(step, log=lambda m: None)
    return p


@pytest.fixture(scope="module")
def bare(project, tmp_path_factory):
    """The worked example with its homes taken out and its turbines placed again."""
    folder = tmp_path_factory.mktemp("bare") / "p"
    shutil.copytree(project.folder, folder)
    p = Project.open(folder)
    p.update("layout", {"receptors_file": "", "buildings_file": "", "baseline_file": ""})
    said = []
    p.run("layout", log=said.append)
    return p, said


def test_the_layout_says_first_that_no_homes_were_loaded(bare):
    p, said = bare
    lay = p.result("layout")
    assert lay["warnings"][0] == constraints.NO_HOMES and "no distance was kept from any" in lay["warnings"][0]
    assert constraints.NO_HOMES in said and constraints.homes_loaded(lay) == 0
    assert review.warnings_of(p, ["layout", "map"])[0] == constraints.NO_HOMES
    assert "homes" not in (review.energy_caution(p) or "").lower()                       # it says nothing of the energy


def test_it_is_the_first_open_point_of_the_micrositing_report(bare):
    p, _ = bare
    row = next(r for r in reporting.status(p) if r["key"] == "layout_energy")
    points = [t for _, t in reporting.open_points(p, ("design",))]
    assert points[0] == constraints.NO_HOMES and row["open_points"]
    from docx import Document
    made = reporting.create(p, "layout_energy", log=lambda m: None)
    f = next(p.folder / x for x in made["files"] if x.endswith(".docx"))
    d = Document(f)
    text = "\n".join([q.text for q in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])
    assert "No homes are loaded" in text and "no homes loaded: kept from none" in text
    setback = f"{p.s['layout']['rules']['receptor_setback_m']:g} m"
    near = [t.rows[i].cells for t in d.tables for i in range(len(t.rows)) if "Distance kept from homes" in t.rows[i].cells[0].text]
    assert near and all(setback not in c[1].text for c in near)


def test_with_homes_nothing_of_it_is_said(project):
    lay = project.result("layout")
    assert constraints.homes_loaded(lay) > 0 and constraints.NO_HOMES not in lay["warnings"]
    row = next(r for r in assumptions.project_rows(project, ["layout"]) if r.get("path") == "layout.rules.receptor_setback_m")
    assert row["shown"].endswith(" m")


def test_a_layout_of_an_earlier_version_says_it_when_it_is_opened(bare, tmp_path):
    import json
    p, _ = bare
    shutil.copytree(p.folder, tmp_path / "old")
    f = tmp_path / "old" / "project.json"
    s = json.loads(f.read_text(encoding="utf-8"))
    s["results"]["layout"]["warnings"] = [w for w in s["results"]["layout"]["warnings"] if w != constraints.NO_HOMES]
    f.write_text(json.dumps(s), encoding="utf-8")
    before = f.read_bytes()
    old = Project.open(tmp_path / "old")
    assert old.result("layout")["warnings"][0] == constraints.NO_HOMES and f.read_bytes() == before
    assert old.stale_reason("layout") == p.stale_reason("layout")


def test_noise_without_homes_offers_the_buildings_and_not_the_same_run_again(bare):
    from bohemian_wind.app.server import error_kind
    p, _ = bare
    with pytest.raises(NoHomes) as e:
        p.run("environment", log=lambda m: None)
    assert "Land and constraints" in str(e.value) and "Layout and energy" not in str(e.value) and error_kind(e.value) == "no_homes"
    part = JS[JS.index("    no_homes: () =>"):]
    part = part[:part.index("}),")]
    assert "Get buildings" in part and "again: false" in part and "homes-then-all" in part


def test_the_screens_never_claim_a_distance_when_there_are_no_homes():
    assert "homesLine()" in JS and JS.count("m from homes`") == 1                       # one place writes it, and only with homes
    assert "no homes loaded: no distance kept from any" in JS and "Get buildings, then run" in JS
    page = JS[JS.index("  function stepStage(key, st)"):]
    page = page[:page.index("\n  }\n")]
    assert page.index("alertsFor(") < page.index("homesNote()") < page.index("runBar(") and "${homesNote()}" in JS          # first on the page


def test_the_workflow_fetches_the_buildings_first_when_the_user_says_so(bare, monkeypatch, tmp_path):
    from bohemian_wind.app import server as srv
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    app = srv.App()
    app.set_project(bare[0])
    got = []
    monkeypatch.setattr(app, "start", lambda steps: got.append(steps) or {})
    app.run_workflow({"workflow": "farm", "again": True, "buildings": True})
    app.run_workflow({"workflow": "farm", "again": True})
    assert got[0][0] == "buildings" and got[0][1:] == got[1] and "layout" in got[1]


def test_homes_of_another_region_are_no_homes_of_this_one(project, tmp_path):
    """A list of buildings five degrees away silenced the warning: 0 homes on the map read as a site where nobody lives."""
    import json
    shutil.copytree(project.folder, tmp_path / "p")
    p = Project.open(tmp_path / "p")
    homes = [{"type": "Feature", "properties": {"name": f"H{i}"}, "geometry": {"type": "Point", "coordinates": [p.s["site"]["lon"] + 0.01 * i, p.s["site"]["lat"] + 5.0]}} for i in range(12)]
    (tmp_path / "homes.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": homes}), encoding="utf-8")
    p.update("layout", {"receptors_file": str(tmp_path / "homes.geojson"), "buildings_file": "", "baseline_file": ""})
    said = []
    p.run("layout", log=said.append)
    lay = p.result("layout")
    first = lay["warnings"][0]
    assert first.startswith("The homes of this project are of another place: the nearest of 12 lies 55") and first in said and constraints.homes_loaded(lay) == 0
    assert not constraints.homes_loaded({"receptor_origin": lay["receptor_origin"]}) and constraints.homes_loaded({"receptor_origin": {"inside": 0, "outside": 12}}) == 12      # near homes beyond the edge are homes
