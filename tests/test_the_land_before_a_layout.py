"""The land left and the homes, as soon as they are known: before any turbine is placed, and before there is a map of the terrain."""
import csv
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import demo, landnow, mapdata
from bohemian_wind.project import Project

quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def ridge(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("ridge") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm"):
        p.run(s, log=quiet)
    return p


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    (tmp_path / "home").mkdir()


def fetched(p, n: int = 30) -> None:
    """Buildings as "Get buildings" leaves them in a project, two kilometres east of the mast."""
    site = p.site()
    f = p.path("constraints", "buildings.csv")
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "latitude", "longitude", "source", "area_m2"])
        for i in range(n):
            w.writerow([f"MS {i + 1:06d}", f"{site['lat'] + 0.001 * (i % 6):.7f}", f"{site['lon'] + 0.018 + 0.001 * (i // 6):.7f}", "microsoft", 40])
    p.s["layout"]["buildings_file"] = "constraints/buildings.csv"
    p.s["results"]["buildings"] = {"at": "2026-11-18T10:00:00", "n": n, "half_km": 12.0, "file": "constraints/buildings.csv", "fetched": "2026-11-18", "n_osm": 0, "n_microsoft": n,
                                   "n_added_from_microsoft": n, "n_osm_only": 0, "compared": {}, "warnings": [], "attribution": [],
                                   "sources": {"osm": {"ok": True, "n": 0}, "microsoft": {"ok": True, "n": n, "release": "2026-11-12", "tiles": 1, "megabytes": 1.0}}}
    p.save()


def copy(p, folder: Path) -> Project:
    shutil.copytree(p.folder, folder)
    return Project.open(folder)


def layers(p) -> dict:
    return {x["key"]: x for x in mapdata.project_map(p)["layers"]}


def test_fetched_buildings_and_the_land_left_show_before_there_is_a_terrain(ridge, tmp_path):
    p = copy(ridge, tmp_path / "Demo Ridge")
    shutil.rmtree(p.folder / "terrain", ignore_errors=True)
    before = layers(p)
    own = before["homes"]["n"]
    fetched(p)
    now = layers(p)
    assert now["homes"]["n"] == own + 30 and "mapped buildings" in now["homes"]["name"]
    a, b = (landnow.words(landnow.now(p)), landnow.now(p)["report"])
    assert a == "by the rules as they stand now, before slope" and a in now["land_left"]["name"] and not any("Slope" in s["rule"] for s in b["steps"])
    n = lambda x: float(x["land_left"]["name"].split("(")[1].split(" km²")[0])      # noqa: E731
    assert n(now) < n(before)                                                     # the buildings took their distance at once
    assert (mapdata.scratch_home() / now["land_left"]["file"]).is_file() and now["land_left"]["note"] == "No turbine is placed on it yet."


def test_the_land_before_the_layout_is_the_land_the_layout_then_uses(ridge, tmp_path):
    p = copy(ridge, tmp_path / "Demo Ridge")
    fetched(p)
    p.run("map", log=quiet)
    d = landnow.now(p)
    assert d["before"] == "" and landnow.words(d) == "by the rules as they stand now"
    said = json.loads((p.folder / "project.json").read_text(encoding="utf-8"))
    p.run("layout", log=quiet)
    lay = p.result("layout")["constraints"]
    assert d["report"]["buildable_km2"] == lay["buildable_km2"] and [s["left_km2"] for s in d["report"]["steps"]] == [s["left_km2"] for s in lay["steps"]]
    assert "layout" not in said["results"]
    # up to date: the layout's own land is shown. A rule changed after it: the land that the next run will use
    assert "after slope and wind" in layers(p)["land_left"]["name"]
    p.update("layout", {"rules": {"receptor_setback_m": 900}})
    stale = layers(p)["land_left"]
    assert "as they stand now" in stale["name"] and "out of date" in stale["note"] and landnow.now(p)["report"]["buildable_km2"] < lay["buildable_km2"]


def test_it_is_worked_out_once_for_each_state_of_the_rules(ridge, tmp_path, monkeypatch):
    p, runs = copy(ridge, tmp_path / "Demo Ridge"), []
    was = Project.land_rules
    monkeypatch.setattr(Project, "land_rules", lambda self, *a, **k: runs.append(1) or was(self, *a, **k))
    landnow.now(p), landnow.now(p), layers(p)
    assert len(runs) == 1
    p.update("layout", {"n_turbines": 7})                                          # the number of turbines rules out no land
    landnow.now(p)
    assert len(runs) == 1
    p.update("layout", {"rules": {"slope_max_pct": 9, "receptor_setback_m": 700}})
    landnow.now(p)
    fetched(p)
    landnow.now(p)
    assert len(runs) == 3


def test_a_project_without_a_position_says_what_is_missing(ridge, tmp_path):
    got = landnow.told(copy(ridge, tmp_path / "Demo Ridge"))["land"]
    assert got["constraints"]["buildable_km2"] > 0 and got["receptor_origin"]["yours"] > 0 and got["receptors_in_area"] > 0
    empty = landnow.told(Project.create(tmp_path / "Empty", "Empty"))
    assert empty["land"] is None and "position of the site" in empty["why"]


@pytest.mark.screen
def test_where_nothing_is_known_no_land_is_called_free(tmp_path):
    p = Project.create(tmp_path / "p", "Hill", 1.0, 36.0, 1000)
    got = landnow.told(p)
    assert got["land"] is None and "Nothing is loaded yet that takes land" in got["why"] and "land_left" not in layers(p)
    fetched(p)                                             # the first thing that takes land, and it is told
    got = landnow.told(p)
    assert got["land"] and 0 < got["land"]["constraints"]["buildable_km2"] < got["land"]["constraints"]["steps"][0]["left_km2"] and "land_left" in layers(p)


def test_the_page_of_the_land_shows_it_without_a_run(ridge, tmp_path):
    import on_screen
    p = copy(ridge, tmp_path / "Demo Ridge")
    fetched(p)
    with on_screen.Program(tmp_path / "user", p.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        on_screen.go(page, "mod:land")
        page.wait_for_function("() => /Land left for turbines/.test((document.querySelector('#main .tiles') || {}).textContent || '')", timeout=60_000)
        said = page.inner_text("#main .tiles")
        assert "by the rules as they stand now" in said and "Kept from homes" in said and "No homes loaded" not in said
        assert "What each rule takes" in page.inner_text("#main") and not page.faults
        assert not next(s for s in run.ask("state")["project"]["steps"] if s["key"] == "layout")["result"]      # no layout was run for it
