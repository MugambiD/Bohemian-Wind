"""The two site-check tools give no megawatts for homes without a place, nor on a list or a map answer of another region, and a hole in a
boundary stays a hole. Found by an independent review on 31 December 2026: each of these cases gave 80 MW, or land that is not the site's."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import evidence as ev  # noqa: E402
from bohemian_wind import sitecheck, toolbox  # noqa: E402
from bohemian_wind.toolbox import sitecheck as tool  # noqa: E402

LAT, LON, D = -5.0, 35.0, 1 / 111.0                                  # D: about a kilometre
quiet = lambda *a, **k: None  # noqa: E731


def box(lat: float, lon: float, half_km: float) -> list:
    a = half_km * D
    return [[lon - a, lat - a], [lon + a, lat - a], [lon + a, lat + a], [lon - a, lat + a], [lon - a, lat - a]]


def outline(path: Path, *sites) -> str:
    """A boundary file: each site is (name, rings)."""
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": n}, "geometry": {"type": "Polygon", "coordinates": rings}}
                                                                         for n, rings in sites]}), encoding="utf-8")
    return str(path)


def points(path: Path, pts) -> str:
    path.write_text("name,latitude,longitude\n" + "".join(f"H{i + 1},{la:.6f},{lo:.6f}\n" for i, (la, lo) in enumerate(pts)), encoding="utf-8")
    return str(path)


def one(tmp_path, name="run", **more) -> dict:
    given = {"boundary": outline(tmp_path / "site.geojson", ("Site", [box(LAT, LON, 2)])), "map": "none", "terrain": "flat", "draw": False}
    return toolbox.run("site_check", {**given, **more}, out=tmp_path / name, log=quiet)["result"]


def nothing_promised(r: dict) -> None:
    assert r["data"]["capacity"]["mw"] is None and "No capacity is given yet" in r["headline"] and "MW" not in r["headline"]
    assert next(t for t in r["tiles"] if t["k"] == "Room for about")["v"] == "not given yet"


def test_homes_that_are_known_and_have_no_place_give_no_megawatts(tmp_path):
    seen = {"confirmed": "homes: present", "confirmed_by": "A. Person", "confirmed_date": "2026-12-01"}
    r = one(tmp_path, **seen)
    nothing_promised(r)
    assert "none of them has a place yet" in r["cautions"][0] and "coordinates" in r["cautions"][0]
    assert next(t for t in r["tiles"] if t["k"] == "Room for about")["s"] == "homes are here, and none has a place yet"
    # with their places the distances are kept and the figure stands on something
    r = one(tmp_path, "placed", **seen, buildings_file=points(tmp_path / "homes.csv", [(LAT, LON), (LAT + D, LON)]))
    assert 0 < r["data"]["capacity"]["mw"] < 80 and r["data"]["homes_inside"] == 2


@pytest.mark.parametrize("place, says", [((LAT + 5, LON), "549 km"), ((LAT, LON + 8 * D), "4.0 km")])
def test_a_list_of_buildings_for_another_place_is_no_second_source(tmp_path, place, says):
    f = points(tmp_path / "elsewhere.csv", [(place[0] + 0.01 * i, place[1]) for i in range(5)])
    r = one(tmp_path, buildings_file=f)
    nothing_promised(r)
    assert "elsewhere.csv holds 5 buildings and none of them in this area" in r["cautions"][0] and says in r["cautions"][0]
    homes = next(x for x in r["data"]["evidence"] if x["key"] == "homes")
    assert homes["state"] == ev.UNKNOWN and "elsewhere.csv" not in homes["source"]          # it is not counted as a source that shows none
    # the tool for several sites says it for the site that the list does not cover, and gives the other one its figure
    two = outline(tmp_path / "two.geojson", ("Near", [box(*place, 2)]), ("Far", [box(LAT, LON - 1, 2)]))
    r = toolbox.run("compare_sites", {"boundaries": two, "map": "none", "terrain": "flat", "buildings_file": f}, out=tmp_path / "two", log=quiet)["result"]
    near, far = r["data"]["sites"]
    assert near["capacity_mw"] and far["capacity_mw"] is None and r["cautions"][0].startswith("No capacity is given yet for Far:") and "says nothing about this place" in r["cautions"][0]


def test_a_list_that_stands_all_round_and_shows_none_here_is_an_answer(tmp_path):
    away = 6.0 * D                                                    # two kilometres beyond the area looked at, which is the boundary and 2 km round it
    f = points(tmp_path / "round.csv", [(LAT - away, LON - away), (LAT + away, LON - away), (LAT + away, LON + away), (LAT - away, LON + away)])
    r = one(tmp_path, buildings_file=f)
    assert r["data"]["capacity"]["mw"] == pytest.approx(80, abs=1) and r["data"]["homes_inside"] == 0


def test_a_saved_map_answer_for_another_place_counts_as_not_asked(tmp_path):
    f, near = tmp_path / "map_answer.json", points(tmp_path / "near.csv", [(LAT + 1.5 * D, LON)])
    f.write_text(json.dumps(tool.example_answer(LAT + 3, LON)), encoding="utf-8")
    r = one(tmp_path, map="file", map_file=str(f), buildings_file=near)
    assert not r["data"]["asked"] and all(x["state"] == ev.UNKNOWN for x in r["data"]["evidence"] if x["key"] in ("roads", "power_lines", "protected"))
    assert any("map_answer.json holds nothing in this area" in c and "another place" in c for c in r["cautions"])
    # an answer that this program saved says for which place it was asked, also when the map shows nothing there
    f.write_text(json.dumps({"elements": [], "_area": [10.0, 30.0, 10.1, 30.1]}), encoding="utf-8")
    assert not one(tmp_path, "empty", map="file", map_file=str(f), buildings_file=near)["data"]["asked"]
    f.write_text(json.dumps({"elements": [], "_area": [LAT - 0.1, LON - 0.1, LAT + 0.1, LON + 0.1]}), encoding="utf-8")
    assert one(tmp_path, "here", map="file", map_file=str(f), buildings_file=near)["data"]["asked"]


def test_a_downloaded_answer_says_for_which_place_it_was_asked(tmp_path, monkeypatch):
    monkeypatch.setattr(sitecheck, "fetch", lambda *a, **k: {"elements": []})
    one(tmp_path, map="download", buildings="one")
    s, w, n, e = json.loads((tmp_path / "run" / "map_answer.json").read_text(encoding="utf-8"))["_area"]
    assert s < LAT - 2 * D < LAT + 2 * D < n and w < LON - 2 * D < LON + 2 * D < e


def test_a_hole_in_a_boundary_is_land_that_is_not_the_sites(tmp_path):
    rings, near = [box(LAT, LON, 2), box(LAT, LON, 1.5)], points(tmp_path / "near.csv", [(LAT + 2.5 * D, LON)])
    f = outline(tmp_path / "ring.geojson", ("Ring", rings), ("Whole", [box(LAT + 0.1, LON, 2)]))
    alone = outline(tmp_path / "alone.geojson", ("Ring", rings))
    r = one(tmp_path, boundary=alone, buildings_file=near, home_setback_m=0)
    assert r["data"]["site_km2"] == pytest.approx(7.0, abs=0.25) and r["data"]["left_km2"] == r["data"]["site_km2"]          # 16 km² without the 9 inside
    kept = json.loads((tmp_path / "run" / "boundary.geojson").read_text(encoding="utf-8"))["features"][0]["geometry"]["coordinates"]
    assert len(kept) == 2                                             # a project's layout takes this file as its boundary
    several = toolbox.run("compare_sites", {"boundaries": f, "map": "none", "terrain": "flat"}, out=tmp_path / "several", log=quiet)["result"]
    assert [s["site_km2"] for s in several["data"]["sites"]] == [pytest.approx(7.0, abs=0.25), pytest.approx(16.0, abs=0.25)]
    assert sitecheck.area_km2([[[(b, a) for a, b in ring] for ring in rings]]) == pytest.approx(7.0, abs=0.1)
