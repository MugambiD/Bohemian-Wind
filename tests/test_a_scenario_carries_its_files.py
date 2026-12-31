"""A kept scenario carries the files of homes, zones, boundary and positions that it rests on. Until 0.8.0-dev only their names were kept: when such a file was replaced or taken away the scenario
came back out of date, and nothing in the project could make it whole again."""
import json
import shutil
from datetime import date

import pytest

pytest.importorskip("py_wake")

from bohemian_wind import demo, layouts, paths  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731


def box(lat, lon, half_km) -> dict:
    d = half_km / 110.6
    return {"type": "Feature", "properties": {"name": "Area (invented)"}, "geometry": {"type": "Polygon", "coordinates": [[[lon - d, lat - d], [lon + d, lat - d], [lon + d, lat + d], [lon - d, lat + d], [lon - d, lat - d]]]}}


def write(path, *features):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "FeatureCollection", "features": list(features)}), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def ridge(tmp_path_factory):
    """The invented ridge with a boundary, a zone and homes of its own, and the scenario "First" kept on them."""
    at = tmp_path_factory.mktemp("carried")
    p = demo.create(at / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False, "n_turbines": 5})
    for s in ("data", "longterm", "map"):
        p.run(s, log=quiet)
    lat, lon = p.site()["lat"], p.site()["lon"]
    p.attach("boundary", write(at / "in" / "a.geojson", box(lat, lon, 6)))
    p.attach("exclusions", write(at / "in" / "z.geojson", box(lat + 0.02, lon + 0.03, 0.4)))
    p.attach("receptors", write(at / "in" / "h.geojson", {"type": "Feature", "properties": {"name": "H1"}, "geometry": {"type": "Point", "coordinates": [lon + 0.03, lat - 0.02]}}))
    p.run("layout", log=quiet)
    p.run("environment", log=quiet)
    layouts.save(p, "First")
    return p


@pytest.fixture()
def mine(ridge, tmp_path) -> Project:
    shutil.copytree(ridge.folder, tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


def files_of(p) -> dict:
    return {k: (p.folder / p.s["layout"][k]).read_bytes() for k in ("boundary_file", "exclusions_file", "receptors_file")}


def test_a_scenario_comes_back_whole_after_its_files_were_replaced_and_taken_away(mine, tmp_path):
    p, lat, lon = mine, mine.site()["lat"], mine.site()["lon"]
    were, p50 = files_of(p), p.result("layout")["p50_gwh"]
    p.attach("boundary", write(tmp_path / "in" / "b.geojson", box(lat, lon, 2.0)))                                  # the same name in the project, another area
    p.update("layout", {"exclusions_file": ""})
    (p.folder / "constraints" / "exclusions.geojson").unlink()                                                      # gone from the project
    p.run("layout", log=quiet)
    assert files_of_now(p) != were
    q = layouts.before_restoring(p, "First")
    told = {c["what"]: (c["now"], c["then"]) for c in q["changes"]}
    assert told["Site boundary"] == ("boundary.geojson, as it is now", "boundary.geojson, as it was then") and told["Exclusion zones, roads and lines"] == ("none", "exclusions.geojson")
    assert q["why_stale"] == "" and q["moved_aside"] == ["boundary.geojson"] and sorted(q["files"]) == ["boundary.geojson", "exclusions.geojson"]
    second = (p.folder / "constraints" / "boundary.geojson").read_bytes()
    got = layouts.restore(p, "First", keep_first=False)
    p = Project.open(p.folder)
    assert files_of(p) == were and got["layout"] == "done" and p.status("layout") == "done" and p.status("environment") == "done" and p.result("layout")["p50_gwh"] == p50
    earlier = list((p.folder / "constraints" / "earlier").glob("boundary, until *.geojson"))                        # what stood there is not lost
    assert len(earlier) == 1 and earlier[0].read_bytes() == second and got["earlier"] == [earlier[0].name]


def files_of_now(p) -> dict:
    return {k: (p.folder / p.s["layout"][k]).read_bytes() for k in ("boundary_file", "receptors_file")}


def test_nothing_is_asked_or_copied_while_the_files_are_the_same(mine):
    q = layouts.before_restoring(mine, "First")
    assert q["changes"] == [] and q["files"] == [] and not q["why_stale"]
    layouts.restore(mine, "First")
    assert not (mine.folder / "constraints" / "earlier").exists()


def test_each_content_is_kept_once_and_goes_with_the_last_scenario_that_needs_it(mine, tmp_path):
    p, store = mine, mine.folder / "layouts" / ".files"
    n = len(list(store.iterdir()))
    assert n == 3
    layouts.save(p, "Second")
    assert len(list(store.iterdir())) == n                                                                          # the same three files
    p.attach("boundary", write(tmp_path / "in" / "c.geojson", box(p.site()["lat"], p.site()["lon"], 5.0)))
    p.run("layout", log=quiet)
    layouts.save(p, "Third")
    assert len(list(store.iterdir())) == n + 1
    layouts.delete(p, "First")
    assert len(list(store.iterdir())) == n + 1                                                                      # "Second" still rests on them
    for x in layouts.listing(p):                                                                                    # the demonstration keeps one of its own
        if x["name"] != "Third":
            layouts.delete(p, x["name"])
    assert len(list(store.iterdir())) == n and {x["copy"] for x in json.loads((p.folder / "layouts" / ".runs" / "Third" / "run.json").read_text(encoding="utf-8"))["files"]} == {f.name for f in store.iterdir()}


def test_the_buildings_that_were_fetched_come_back_with_the_record_of_their_fetch(mine):
    p = mine
    f = p.folder / "constraints" / "buildings.csv"
    row = "name,latitude,longitude,source\nB1,{:.5f},{:.5f},OpenStreetMap\n"
    f.write_text(row.format(p.site()["lat"] - 0.03, p.site()["lon"] + 0.02), encoding="utf-8")
    p.s["results"]["buildings"] = {"at": "2026-12-30 10:00:00", "n": 1, "file": "constraints/buildings.csv", "half_km": 10.0}
    p.update("layout", {"buildings_file": "constraints/buildings.csv", "receptors_file": ""})
    p.run("layout", log=quiet)
    layouts.save(p, "With buildings")
    f.write_text(row.format(p.site()["lat"] - 0.05, p.site()["lon"] + 0.01), encoding="utf-8")
    p.s["results"]["buildings"] = {"at": "2026-12-31 09:00:00", "n": 1, "file": "constraints/buildings.csv", "half_km": 10.0}
    p.save()
    assert p.status("layout") == "stale" and layouts.before_restoring(p, "With buildings")["why_stale"] == ""
    assert layouts.restore(p, "With buildings", keep_first=False)["layout"] == "done" and p.result("buildings")["at"] == "2026-12-30 10:00:00"


def test_a_file_that_another_program_holds_leaves_everything_as_it_was(mine, tmp_path, monkeypatch):
    p, lat, lon = mine, mine.site()["lat"], mine.site()["lon"]
    p.attach("boundary", write(tmp_path / "in" / "d.geojson", box(lat, lon, 3.0)))
    p.attach("exclusions", write(tmp_path / "in" / "e.geojson", box(lat, lon + 0.05, 0.3)))
    p.run("layout", log=quiet)
    before, real = {**files_of(p), "project": (p.folder / "project.json").read_bytes()}, paths.put_in_place

    def held(part, path, *a, **k):
        if path.name == "exclusions.geojson":
            raise PermissionError(13, "The file is used by another process")
        return real(part, path, *a, **k)
    monkeypatch.setattr(paths, "put_in_place", held)
    with pytest.raises(layouts.LayoutError, match="exclusions.geojson is in use by another program"):
        layouts.restore(p, "First", keep_first=False)
    assert {**files_of(p), "project": (p.folder / "project.json").read_bytes()} == before


def test_a_scenario_of_an_earlier_version_is_restored_as_before(mine, tmp_path):
    p = mine
    f = p.folder / "layouts" / ".runs" / "First" / "run.json"
    state = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({k: v for k, v in state.items() if k not in ("files", "buildings")}), encoding="utf-8")
    p.attach("boundary", write(tmp_path / "in" / "g.geojson", box(p.site()["lat"], p.site()["lon"], 2.5)))
    q = layouts.before_restoring(p, "First")
    assert q["files"] == [] and "changed after it ran" in q["why_stale"]
    assert layouts.restore(p, "First", keep_first=False)["layout"] == "stale"


def test_a_record_that_points_out_of_the_project_writes_nothing_there(mine, tmp_path):
    f = mine.folder / "layouts" / ".runs" / "First" / "run.json"
    state = json.loads(f.read_text(encoding="utf-8"))
    state["files"][0]["path"] = "../outside.geojson"
    f.write_text(json.dumps(state), encoding="utf-8")
    layouts.restore(mine, "First", keep_first=False)
    assert not (mine.folder.parent / "outside.geojson").exists()
