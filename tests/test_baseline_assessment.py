"""The baseline assessment: what is there, and what it rules out. An invented site, and an invented answer of the map that is
stored beside this file: nothing here asks the internet, and nothing in it is real."""
import csv
import json
import math
import re
import shutil
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import assumptions as assume  # noqa: E402
from bohemian_wind import baselines, decide, demo, layouts, sitecheck, toolbox  # noqa: E402
from bohemian_wind import evidence as ev  # noqa: E402
from bohemian_wind.environment import baseline as bl  # noqa: E402
from bohemian_wind.environment import baseline_study as bs  # noqa: E402
from bohemian_wind.environment import constraints  # noqa: E402
from bohemian_wind.environment import desk_baseline as dk  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

ANSWER = Path(__file__).with_name("invented_map_answer.json")
TODAY = date(2026, 12, 24)
TIP, ROTOR = 200.0, 160.0
M_LAT = 110574.0
M_LON = 111320.0 * math.cos(math.radians(demo.LAT))
quiet = lambda m: None  # noqa: E731
ASK = sitecheck.ask


def at(x, y):
    """A place x m east and y m north of the invented mast."""
    return round(demo.LAT + y / M_LAT, 7), round(demo.LON + x / M_LON, 7)


@pytest.fixture(autouse=True)
def nothing_is_asked(tmp_path, monkeypatch):
    """No test of this file may reach the internet, and none touches the tester's own folders."""
    def no(*a, **k):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(sitecheck, "ask", no)
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    (tmp_path / "home").mkdir(exist_ok=True)


@pytest.fixture(scope="module")
def answer() -> dict:
    return dk.read_answer(ANSWER)


@pytest.fixture(scope="module")
def area() -> bl.Baseline:
    ring = [at(-2900, -7800), at(3400, -7600), at(3500, 7700), at(-2900, 7900)]
    return dk.from_boundary([[ring + ring[:1]]], source="drawn")


@pytest.fixture(scope="module")
def desk(area, answer) -> bl.Baseline:
    return dk.make(area, answer, 2.0, None, TIP, ROTOR, "RIDGE", TODAY)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A finished invented project, before it has a desk baseline."""
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p.folder


@pytest.fixture
def project(built, tmp_path) -> Project:
    shutil.copytree(built, tmp_path / "ridge")
    return Project.open(tmp_path / "ridge")


@pytest.fixture
def based(project, answer) -> Project:
    baselines.start_desk(project, answer, log=quiet)
    return project


def cat(a: dict, key: str) -> dict:
    return next(r for r in [*a["categories"], *a["empty"]] if r["key"] == key)


# ---------- the desk baseline ----------

def test_the_stored_answer_is_the_one_the_demonstration_uses(answer):
    own = demo.map_answer()
    assert own["_invented"] and answer["elements"] == json.loads(json.dumps(own["elements"])) and len(answer["elements"]) == 73


def test_a_desk_baseline_made_twice_gives_the_same_areas_to_the_last_digit(area, answer, tmp_path):
    made, files = [], []
    for k in range(2):
        b = dk.make(area, json.loads(ANSWER.read_text(encoding="utf-8")), 2.0, None, TIP, ROTOR, "RIDGE", TODAY)
        f = dk.write(b, tmp_path / str(k))
        files.append(f.read_bytes())
        a, land = bs.assess(b, TIP, ROTOR, today=TODAY)
        r, land_r = bs.assess(bl.read(f), TIP, ROTOR, today=TODAY)
        assert (land.no_turbine == land_r.no_turbine).all() and a["left_km2"] == r["left_km2"]            # through the file, the same land
        made.append((a, land))
    (a1, l1), (a2, l2) = made
    assert files[0] == files[1]
    assert json.dumps(a1, sort_keys=True, default=str) == json.dumps(a2, sort_keys=True, default=str)
    assert (l1.no_turbine == l2.no_turbine).all() and (l1.no_build == l2.no_build).all()
    assert a1["left_km2"] > 10 and a1["no_turbine_km2"] > 10 and a1["no_build_km2"] > 1
    assert a1["area_km2"] == pytest.approx(a1["left_km2"] + a1["no_turbine_km2"] + a1["edge_alone_km2"], abs=2e-3)


def test_every_feature_keeps_its_kind_its_source_and_its_date(desk):
    by = {i.id: i for i in desk.items}
    kinds = {"n54": "settlement", "w311": "school", "n314": "health", "w313": "worship", "n315": "lodge", "w301": "building", "w302": "ruin", "w401": "minor_road", "w402": "track",
             "w403": "highway", "w421": "transmission_line", "w422": "distribution_line", "w431": "substation", "n441": "tower", "w451": "water_pipeline", "w501": "stream",
             "w502": "drainage", "r511": "water_body", "w521": "wetland", "r601": "protected_area", "n621": "heritage", "w611": "cemetery", "w701": "airfield", "w801": "quarry"}
    assert {k: by[k].category for k in kinds if k in by} == {k: v for k, v in kinds.items() if k in by}
    assert not [k for k in kinds if k not in by] and "w411" not in by                  # the railway runs just beyond the study area
    assert all(i.given == "OpenStreetMap" and i.date and i.status == "Not visited" for i in desk.items)
    assert by["w313"].name == "Chapel (invented)" and by["n54"].date == "2012-01-20"
    # (a secondary road of gravel is an unpaved public road) a building on a map is not a home until somebody says so
    assert not [i for i in desk.items if i.category == "house"] and by["w101"].category == "building_unknown"
    # one receptor each: the building inside the school's grounds and the villages whose buildings are mapped are not counted twice
    assert not by["w312"].receptor and by["w311"].receptor and not any(by[k].receptor for k in ("n51", "n52", "n53")) and by["n54"].receptor


EARLIER = bl.Distances({}, {k: float(bl.BY_KEY[k].buffer) for k in bl.ASK_FIRST})       # what a project made before format 2 keeps


def test_a_feature_beyond_the_study_area_is_kept_when_its_distance_reaches_in(area, answer):
    """In a project that keeps the starting distances of format 1: the figures of 0.7.0-dev."""
    desk = dk.make(area, answer, 2.0, EARLIER, TIP, ROTOR, "RIDGE", TODAY)
    out = desk.about
    assert [r["name"] for r in out["beyond"]] == ["Airstrip (invented)"] and 2.0 < out["beyond"][0]["km"] < 3.0
    a, _ = bs.assess(desk, TIP, ROTOR, EARLIER, today=TODAY)
    said = next(f for f in a["findings"] if f["key"] == "beyond")["text"]
    assert "Airstrip (invented)" in said and "3.0 km kept" in said
    assert any("Far airstrip" in o["text"] and "30 km" in o["text"] for o in a["open"])


def test_without_a_starting_distance_what_is_near_enough_is_kept_to_be_asked_about(desk):
    """The same map in format 2: no distance reaches in, and airfields to 30 km and protected areas to 20 km stay, and take no land."""
    out = desk.about
    assert out["beyond"] == [] and out["far_km"] == {"airfields": 30.0, "protected areas": 20.0}
    assert sorted(r["name"] for r in out["to_ask"]) == ["Airstrip (invented)", "Far airstrip (invented)", "Far reserve (invented)"]
    a, land = bs.assess(desk, TIP, ROTOR, today=TODAY)
    far = {i.category for i in desk.items if i.id in {r["id"] for r in out["to_ask"]}}
    assert far == {"airfield", "protected_area"} and not (land.cats.get("airfield", np.zeros(1, bool)) & land.inside).any() and not any(f["key"] == "beyond" for f in a["findings"])
    words = {o["key"]: o["text"] for o in a["open"]}
    assert "Far airstrip" in words["reach:airfield"] and "Far reserve" in words["reach:protected_area"] and "no distance to keep" in words["reach:airfield"]
    line = next(r for r in a["categories"] if r["key"] == "airfield")
    assert line["state"] == ev.NONE_MAPPED and "2 farther out" in line["note"]                      # none in the study area is not said to be there


def test_the_question_names_the_kinds_of_the_program_and_nothing_of_the_project(area, monkeypatch):
    q = dk.question(area, 2.0, None, TIP, ROTOR)
    for word in ('"building"', '"highway"', '"power"', '"railway"', '"waterway"', '"aeroway"', '"historic"', '"military"', '"boundary"', '"place"'):
        assert word in q, word
    assert "RIDGE" not in q and "Demo" not in q
    asked = []

    def stand_in(query, timeout=0, log=None, check=None, again=()):
        asked.append(query)
        return json.loads(ANSWER.read_text(encoding="utf-8"))
    monkeypatch.setattr(sitecheck, "ask", stand_in)
    got = dk.fetch(area, 2.0, None, TIP, ROTOR, quiet)
    assert 1 <= len(asked) <= 2 and len(got["elements"]) >= 73


def test_busy_servers_are_asked_again_with_longer_pauses(area, monkeypatch):
    """The public servers answer "no room now" at busy hours. The program waits and asks again, three times at most; a computer with
    no connection is told so at once."""
    import io
    import urllib.error
    from bohemian_wind.environment import buildings
    monkeypatch.setattr(sitecheck, "ask", ASK)
    answer, slept, tried, said = ANSWER.read_bytes(), [], [], []
    monkeypatch.setattr(sitecheck.time, "sleep", slept.append)
    n = len(buildings.OVERPASS_URLS)

    def servers(full_rounds: int, code=504):
        def one(url, data=None, headers=None, timeout=0):
            tried.append(url)
            if len(tried) <= full_rounds * n:
                raise urllib.error.HTTPError(url, code, "Gateway Time-out", {}, None) if code else urllib.error.URLError("no connection")
            return io.BytesIO(answer)
        return one
    monkeypatch.setattr(buildings, "_open", servers(2))
    got = dk.fetch(area, 2.0, None, TIP, ROTOR, said.append)
    assert len(got["elements"]) >= 73 and slept == [10.0, 30.0] and tried[:2 * n] == list(buildings.OVERPASS_URLS) * 2
    assert sum("the map servers are busy" in x for x in said) == 2
    slept.clear(); tried.clear()
    monkeypatch.setattr(buildings, "_open", servers(99))                     # busy all the time: it ends, and says what to do
    with pytest.raises(dk.DeskError, match="busy at times: ask again in a few minutes. Nothing in the project has changed"):
        dk.fetch(area, 2.0, None, TIP, ROTOR, quiet)
    assert slept == [10.0, 30.0, 60.0] and len(tried) == 4 * n
    slept.clear(); tried.clear()
    monkeypatch.setattr(buildings, "_open", servers(99, code=None))          # no connection: nothing to wait for
    with pytest.raises(dk.DeskError, match="this computer's connection to the internet, and ask again. Nothing in the project has changed"):
        dk.fetch(area, 2.0, None, TIP, ROTOR, quiet)
    assert slept == [] and len(tried) == n
    tried.clear()

    def silent(url, data=None, headers=None, timeout=0):
        tried.append(url)
        raise TimeoutError("timed out")
    monkeypatch.setattr(buildings, "_open", silent)                          # they take the question and stay silent: no fault of this computer
    with pytest.raises(dk.DeskError, match="busy at times"):
        dk.fetch(area, 2.0, None, TIP, ROTOR, quiet)
    assert slept == [] and len(tried) == n


def test_a_question_that_gets_no_answer_can_be_stopped(project, monkeypatch):
    """A server that takes the question and stays silent: Stop ends the run at once, and nothing in the project has changed."""
    import socket
    import time
    from bohemian_wind.environment import buildings
    from bohemian_wind.project import RunCancelled
    monkeypatch.setattr(sitecheck, "ask", ASK)                               # the real way of asking, at a server of the test's own
    with socket.create_server(("127.0.0.1", 0)) as quiet_server:
        monkeypatch.setattr(buildings, "OVERPASS_URLS", (f"http://127.0.0.1:{quiet_server.getsockname()[1]}/api/interpreter",))
        t0 = time.time()
        project.halt = lambda: time.time() - t0 > 0.5
        with pytest.raises(RunCancelled):
            project.s["demo"] = False
            project.run("desk", log=quiet)
        assert time.time() - t0 < 5
    assert not project.s["layout"].get("baseline_file") and "desk" not in project.s["results"]


# ---------- what the project knew before ----------

def ruled_out(p: Project) -> tuple:
    """(cells where no turbine may stand by the layout's rules, the homes the noise and flicker screening gets, the grid)."""
    t = p.turbine()
    wf = p.wind_field(t.hub_m, quiet)
    got = p.land_rules(wf, t, quiet)
    return ~got["mask"], [*got["receptors"], *got["outside"]], wf.grid


@pytest.mark.parametrize("begun", ["from the map", "by hand"])
def test_a_baseline_begun_here_frees_no_land_and_loses_no_home(project, answer, begun):
    """The baseline takes the place of the zones, homes and boundary files. One begun in the program has to hold what they held."""
    p = project
    p.s["layout"]["rules"].update(receptor_setback_m=900.0, exclusion_buffer_m=350.0, line_buffer_m=400.0)
    rows = [("OSM w900001", *at(1500, 2600), "osm", ""), ("MS 1", *at(-1700, 3100), "microsoft", "44.0"), ("MS 2", *at(-1500, -4100), "microsoft", "61.5"), ("MS 3", *at(9500, 9500), "microsoft", "30.0")]
    f = p.path("constraints", "buildings.csv")
    f.write_text("name,latitude,longitude,source,area_m2\n" + "".join(",".join(str(v) for v in r) + "\n" for r in rows), encoding="utf-8")
    p.s["layout"]["buildings_file"] = p.rel(f)
    p.save()
    before, homes, grid = ruled_out(p)
    assert before.any() and not before.all() and len(homes) >= 40
    if begun == "from the map":
        baselines.start_desk(p, json.loads(json.dumps(answer)), log=quiet)
    else:
        baselines.add_feature(p, {"kind": "point", "coords": [at(2200, 1200)], "category": "viewpoint", "name": "Look-out (invented)", "source": "Field visit"})
    after, now, _ = ruled_out(p)
    assert not (before & ~after).any(), f"{int((before & ~after).sum())} cells came free"
    b = p.baseline()
    given = [i.given for i in b.items]
    assert given.count(dk.ZONES_NAME) == 5 and given.count(dk.MS_NAME) == 2 and given.count(dk.OWN_NAME) >= 30 and "w900001" in {i.id for i in b.items}
    P, Q = (np.array([[r["x"], r["y"]] for r in rs]) for rs in (homes, now))
    gap = np.sqrt(((P[:, None, :] - Q[None, :, :]) ** 2).sum(axis=2)).min(axis=1)
    assert gap.max() <= 30.0, "a home the project knew is screened no longer"                       # the same building to 30 m, or itself
    a = baselines.assessment(p)[0]
    assert cat(a, "house")["distances_m"] == [900.0] and cat(a, "house")["distance_from"] == "yours" and "setback from homes" in json.dumps(cat(a, "house"))
    assert cat(a, "own_zone")["n"] == 5 and "of your own file" in a["joined"] and "2 buildings from Microsoft's footprints" in a["joined"]
    assert "Community Data License Agreement" in dk.sources_text(b) and "Microsoft" in dk.credit_line(b) and ("OpenStreetMap" in dk.credit_line(b)) is dk.from_osm(b)
    # asked (again), nothing doubles
    baselines.start_desk(p, json.loads(json.dumps(answer)), log=quiet)
    again = [i.given for i in p.baseline().items]
    assert [again.count(k) for k in (dk.ZONES_NAME, dk.MS_NAME, dk.OWN_NAME)] == [given.count(k) for k in (dk.ZONES_NAME, dk.MS_NAME, dk.OWN_NAME)]
    assert not (before & ~ruled_out(p)[0]).any() and len({i.id for i in p.baseline().items}) == len(p.baseline().items)


def test_a_baseline_file_brought_by_the_user_stands_alone_as_before(project, tmp_path):
    """What somebody surveyed is not mixed with what the project had fetched: only a baseline begun here takes that in."""
    bl.write(dk.make(baselines._area(project), json.loads(ANSWER.read_text(encoding="utf-8")), 2.0, None, TIP, ROTOR, "OWN", TODAY), tmp_path / "20261224_OWN_Baseline1_Rev01.zip")      # noqa: SLF001
    project.attach("baseline", tmp_path / "20261224_OWN_Baseline1_Rev01.zip")
    assert "joined" not in (project.baseline().about or {}) and dk.OWN_NAME not in [i.given for i in project.baseline().items]
    assert not project.s["layout"].get("baseline_buffers")


def test_choosing_another_baseline_file_takes_no_earlier_revision_away(project, tmp_path):
    """Found on 31 December 2026: the revision in use was deleted from the project when another file was chosen. A restriction drawn on the
    map was gone with it, and a kept scenario that rested on it could not be restored."""
    made = dk.make(baselines._area(project), json.loads(ANSWER.read_text(encoding="utf-8")), 2.0, None, TIP, ROTOR, "OWN", TODAY)      # noqa: SLF001
    baselines.add_feature(project, {"kind": "point", "coords": [at(2200, 1200)], "category": "viewpoint", "name": "Look-out (invented)", "source": "Field visit"})
    drawn = project.s["layout"]["baseline_file"]
    kept = (project.folder / drawn).read_bytes()
    theirs = tmp_path / "20261224_OWN_Baseline1_Rev09.zip"
    bl.write(made, theirs)
    project.attach("baseline", theirs)
    assert project.s["layout"]["baseline_file"] == f"constraints/{theirs.name}" and (project.folder / drawn).read_bytes() == kept
    assert {drawn, f"constraints/{theirs.name}"} <= {h["file"] for h in baselines.history(project)} and [h["now"] for h in baselines.history(project)].count(True) == 1
    # the same name with another content: the copy that the project had is kept as well
    first = theirs.read_bytes()
    made.items = made.items[:-1]
    bl.write(made, theirs)
    project.attach("baseline", theirs)
    aside = list((project.folder / "constraints" / "earlier").iterdir())
    assert len(aside) == 1 and aside[0].name.startswith("20261224_OWN_Baseline1_Rev09, until ") and aside[0].read_bytes() == first != theirs.read_bytes()
    project.attach("baseline", theirs)                                               # the same content again: nothing more to keep
    assert len(list((project.folder / "constraints" / "earlier").iterdir())) == 1


# ---------- distances ----------

def test_a_smaller_category_value_names_every_feature_whose_own_larger_distance_it_replaces(based):
    camp = baselines.add_feature(based, {"kind": "point", "coords": [at(-600, 2500)], "category": "heritage", "name": "Old kiln (invented)", "distance_m": 3000, "source": "Heritage office", "date": "2026-10-01"})
    baselines.add_feature(based, {"kind": "point", "coords": [at(-700, 2600)], "category": "heritage", "name": "Small mound (invented)", "distance_m": 60, "source": "Field visit"})
    a0, _, b = baselines.assessment(based)
    assert cat(a0, "heritage")["distances_m"][-1] == 3000 and not a0["replaced"]
    baselines.set_distance(based, "heritage", 100)
    a, _, b = baselines.assessment(based)
    it = next(i for i in b.items if i.id == camp["id"])
    assert bl.buffer_of(it, {"heritage": 100}, TIP, ROTOR)[0] == 100.0            # which value wins is as it was: an old project gives the same land
    f = next(x for x in a["findings"] if x["key"] == "replaced")["text"]
    assert "Old kiln (invented)" in f and ("3,000" in f or "3.0 km" in f) and "100 m" in f and "Small mound" not in f
    assert a["left_km2"] > a0["left_km2"]


def test_a_distance_carries_its_source_and_its_kind(based):
    with pytest.raises(ProjectError, match="where it is written"):
        baselines.set_distance(based, "stream", 60, assume.REGULATORY)
    baselines.set_distance(based, "stream", 60, assume.REGULATORY, "Water rules, clause 4 (invented)")
    r = cat(baselines.assessment(based)[0], "stream")
    assert r["distance_from"] == "yours" and r["distance_kind"] == assume.REGULATORY and "clause 4" in r["distance_source"]
    other = cat(baselines.assessment(based)[0], "track")
    assert other["distance_from"] == "default" and other["distance_kind"] == assume.ENGINEERING and other["distance_provisional"]
    # kept as a profile, and used in another project
    assert baselines.keep_profile(based, "Invented county")["values"] == 1
    baselines.set_distance(based, "stream", "")
    baselines.use_profile(based, "invented-county")
    r = cat(baselines.assessment(based)[0], "stream")
    assert r["distances_m"] == [60.0] and "clause 4" in r["distance_source"]


# ---------- stated distances ----------

def test_a_stated_distance_that_is_not_kept_is_the_first_finding_with_the_turbines_named(desk):
    b = desk
    lodge = next(i for i in b.items if i.id == "n315")
    x0, y0 = (float(v) for v in b.xy(*lodge.coords[0]))

    def turbine(name, d, bearing):
        g = bs.study_grid(b)
        x, y = x0 + d * math.sin(math.radians(bearing)), y0 + d * math.cos(math.radians(bearing))
        lat, lon = g.to_latlon(x, y)
        return {"id": name, "lat": float(lat), "lon": float(lon)}
    layout = [turbine("T01", 3800.0, 120.0), turbine("T02", 4999.0, 130.0), turbine("T03", 5001.0, 130.0), turbine("T04", 7000.0, 140.0)]
    stated = [{**bs.read_stated({"feature": "n315", "distance_m": 5000, "who": "Tourism board (invented)", "role": "authority", "date": "2026-10-05", "document": "Letter 12"}, b), "id": "S1"}]
    a, _ = bs.assess(b, TIP, ROTOR, {"lodge": 100}, stated=stated, layouts=[{"name": "now", "now": True, "turbines": layout}, {"name": "Second try", "now": False, "turbines": layout[2:]}], today=TODAY)
    first = a["findings"][0]
    assert first["level"] == "act" and first["key"] == "stated:S1"
    assert "5.0 km from Ridge View Camp (invented)" in first["text"] and "Tourism board (invented)" in first["text"] and "Letter 12" in first["text"]
    assert "the nearest turbine is T01, at 3.8 km" in first["text"] and "To move or drop: T01" in first["text"] and "T02" in first["text"] and "T03" not in first["text"]
    row, other = a["stated"][0]["layouts"]
    assert row["kept"] is False and [t["id"] for t in row["too_near"]] == ["T01", "T02"] and row["nearest_m"] == 3800 and row["too_near"][0]["short_m"] == 1200
    assert other["kept"] is True and other["nearest"] == "T03"
    # and it takes the land, whatever a category's own value says
    assert a["stated"][0]["takes_km2"] > 1.0


def test_a_stated_distance_holds_in_the_layout_and_in_every_scenario(project, answer):
    based = project
    layouts.save(based, "First")
    baselines.start_desk(based, answer, log=quiet)
    based.run("layout", log=quiet)
    a = baselines.assessment(based)[0]
    assert not [f for f in a["findings"] if f["key"].startswith("stated")]
    before = based.inputs("layout")
    baselines.add_stated(based, {"feature": "n315", "distance_m": 5200, "who": "A neighbour", "role": "neighbour", "date": "2026-10-05", "document": "Minutes"})
    assert based.inputs("layout") != before and based.stale_reason("layout")            # it is a rule of the layout from now on
    a = baselines.assessment(based)[0]
    first = a["findings"][0]["text"]
    assert a["findings"][0]["key"] == "stated:S1" and "In the present layout the nearest turbine is" in first and "“First”" in first
    row = next(r for r in layouts.table(based)["scenarios"] if r["name"] == "First")
    assert row["stated"][0]["too_near"] and row["stated"][0]["place"].startswith("Ridge View Camp")
    based.run("layout", log=quiet)
    a = baselines.assessment(based)[0]
    now = next(x for x in a["stated"][0]["layouts"] if x["now"])
    assert now["kept"] is True and now["nearest_m"] >= 5200 - 1 and not now["too_near"]
    assert [x["kept"] for x in a["stated"][0]["layouts"] if not x["now"]] == [False]         # the scenario kept before still does not keep it
    assert not a["findings"][0].get("now")
    baselines.drop_stated(based, "S1")
    assert "stated" not in next(r for r in layouts.table(based)["scenarios"])


def test_a_layout_that_does_not_keep_a_stated_distance_says_so_first(based):
    lay = based.result("layout")
    gj = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": p["id"]}, "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]}} for p in lay["positions"]]}
    (based.folder / "constraints" / "mine.geojson").write_text(json.dumps(gj), encoding="utf-8")
    based.update("layout", {"positions_file": "constraints/mine.geojson"})
    baselines.add_stated(based, {"feature": "n315", "distance_m": 5200, "who": "Tourism board (invented)", "role": "authority"})
    based.run("layout", log=quiet)
    assert based.result("layout")["warnings"][0].startswith("A stated distance is not kept: 5.2 km from Ridge View Camp (invented)")


def test_a_place_without_a_feature_and_a_wrong_entry(based):
    s = baselines.add_stated(based, {"kind": "point", "coords": [at(0, 7000)], "place": "Spring (invented)", "distance_m": 400, "who": "Said in public", "role": "developer", "date": "2026"})
    assert s["id"] == "S1" and s["place"] == "Spring (invented)"
    for wrong, why in (({"feature": "n315", "distance_m": 0}, "distance"), ({"distance_m": 500, "place": "X"}, "place"), ({"feature": "no such", "distance_m": 500}, "no such")):
        with pytest.raises(ProjectError, match="(?i)" + why):
            baselines.add_stated(based, {"role": "authority", "who": "x", **wrong})


# ---------- what is known, and what is not ----------

def test_nothing_in_a_category_says_none_mapped_or_unknown_and_never_a_bare_nought(based):
    a = baselines.assessment(based)[0]
    states = {r["key"]: r["state"] for r in a["empty"]}
    assert states["military"] == states["railway" if "railway" in states else "canal"] == ev.NONE_MAPPED and states["biodiversity"] == ev.UNKNOWN and states["radar"] == ev.UNKNOWN
    asked = set(based.baseline().about["asked"])
    for r in a["empty"]:
        assert r["state"] in (ev.NONE_MAPPED, ev.UNKNOWN) and (r["state"] == ev.NONE_MAPPED) == (r["key"] in asked), r["key"]
        assert "n" not in r and "takes_km2" not in r
    assert "not evidence that none is there" in cat(a, "military")["note"]
    made = baselines.write(based)
    rows = list(csv.reader((based.folder / made["folder"] / "assessment.csv").read_text(encoding="utf-8").splitlines()))
    line = next(r for r in rows if r[0].startswith("Military"))
    assert line[2] == "none mapped" and line[3] == "none mapped" and "0" not in line
    assert next(r for r in rows if r[0].startswith("Sensitive habitat"))[2:4] == ["", "unknown"]


def test_a_word_of_a_person_and_a_survey_of_birds(based):
    with pytest.raises(ProjectError, match="who looked"):
        baselines.say(based, "military", "absent")
    baselines.say(based, "military", "absent", "District office (invented)", "2026-12-01", "asked by letter")
    assert cat(baselines.assessment(based)[0], "military")["state"] == ev.ABSENT
    with pytest.raises(ProjectError, match="expert"):
        baselines.say(based, "biodiversity", "absent", "A walker", "")
    assert cat(baselines.assessment(based)[0], "biodiversity")["state"] == ev.UNKNOWN
    assert any("not the same as none" in o["text"] and "Birds" in o["text"] for o in baselines.assessment(based)[0]["open"])
    baselines.say(based, "biodiversity", "absent", "Dr A. Birder (invented)", "2026-11-20", "two seasons")
    assert cat(baselines.assessment(based)[0], "biodiversity")["state"] == ev.ABSENT
    baselines.say(based, "quarry", "absent", "A. Surveyor", "2026-12-01")                      # the map shows one: the two are set against each other
    assert cat(baselines.assessment(based)[0], "quarry")["state"] == ev.CONFLICTING
    baselines.say(based, "quarry", "")
    assert cat(baselines.assessment(based)[0], "quarry")["state"] == ev.PRESENT


def test_a_persons_word_says_what_is_missing_from_it(based):
    baselines.say(based, "military", "absent", "The ministry (invented)", "", "asked by letter")
    r = cat(baselines.assessment(based)[0], "military")
    assert r["state"] == ev.ABSENT and r["note"].endswith("When is not recorded.") and "Who checked" not in r["note"] and "The ministry (invented): asked by letter" in r["from"]
    item = ev.mapped("Military areas", 0, "a map", True, "military")
    assert "Who checked, and when, is not recorded." in ev.with_person(item, {"state": "absent"})["note"]
    assert ev.with_person(item, {"state": "absent", "by": "A. Surveyor", "date": "2026-12-20"})["note"] == "A person checked and found none."


def test_the_decision_page_reads_the_baseline(project, answer):
    project.s["layout"]["baseline_start"] = dict(EARLIER.start)                               # as a project made before format 2 keeps them
    baselines.start_desk(project, answer, log=quiet)
    based = project
    L = {x["key"]: x for x in decide.lines(based)}
    assert L["protected"]["state"] == ev.PRESENT and L["protected"]["count"] == 1 and "Not all of it has been checked on the ground" in L["protected"]["note"]
    assert L["telecom"]["state"] == ev.PRESENT and L["homes"]["confidence"] != ev.HIGH and "building, use not known" in L["homes"]["note"].lower()
    based.s["evidence"] = {"aviation": {"state": "absent", "by": "A", "date": "2026-01-01"}}
    assert {x["key"]: x for x in decide.lines(based)}["aviation"]["state"] == ev.CONFLICTING      # the map shows an airstrip whose distance reaches in


def test_an_airstrip_beyond_the_study_area_does_not_contradict_a_person_who_found_none_in_it(based):
    based.s["evidence"] = {"aviation": {"state": "absent", "by": "A", "date": "2026-01-01"}}
    assert {x["key"]: x for x in decide.lines(based)}["aviation"]["state"] == ev.ABSENT
    assert any("Far airstrip" in o["text"] for o in baselines.assessment(based)[0]["open"])                  # and it stays among the open points


# ---------- the land ----------

def test_a_layout_placed_after_the_assessment_has_no_turbine_in_the_no_turbine_area(based):
    t = based.result("layout")["positions"][3]
    baselines.add_feature(based, {"kind": "point", "coords": [[t["lat"] + 0.001, t["lon"]]], "category": "lodge", "name": "New lodge (invented)", "source": "Field visit"})
    a, land, b = baselines.assessment(based)
    assert t["id"] in {r["turbine"] for r in a["turbines_out"]} and a["layout"]["stale"]            # the layout from before it stands in it: the page says so
    assert t["id"] in next(f for f in a["findings"] if f["key"] == "turbines_out")["text"]
    based.run("layout", log=quiet)
    a, land, b = baselines.assessment(based)
    pos = based.result("layout")["positions"]
    assert len(pos) >= 5 and a["turbines_out"] == [] and not any(f["key"] == "turbines_out" for f in a["findings"])
    tip, rotor = based._tip_rotor()
    x, y = land.grid.to_xy(np.array([p["lat"] for p in pos]), np.array([p["lon"] for p in pos]))
    for k, p in enumerate(pos):                                  # by the exact distance to every single feature
        for it in b.items:
            keep = bl.buffer_of(it, {}, tip, rotor)[0]
            m = float(bs.point_gaps(it, np.array([x[k]]), np.array([y[k]]), land.grid.to_xy)[0])
            assert m >= keep - 1.0, (p["id"], it.id, m, keep)
        i, j = int(round((y[k] - land.grid.y[0]) / land.grid.res)), int(round((x[k] - land.grid.x[0]) / land.grid.res))
        assert not land.no_turbine[i, j] and land.inside[i, j]


def test_one_constraint_taken_out_shows_the_land_and_the_energy_it_frees(based):
    based.run("layout", log=quiet)
    a = baselines.assessment(based)[0]
    key = a["costs_most"]["key"]
    top = cat(a, key)
    assert top["alone_km2"] == max(r["alone_km2"] for r in a["categories"])
    out = baselines.take_out(based, key, shape=True)
    assert out["freed_km2"] == top["alone_km2"] > 0.5 and out["left_without_km2"] == pytest.approx(a["left_km2"] + out["freed_km2"], abs=2e-4)
    # the land shown on the map is the land that is counted
    b = dk.from_boundary(out["shape"])
    assert sum(r["km2"] for r in bs.area_rows(b, {})) == pytest.approx(out["freed_km2"], rel=0.02)
    # the same thing without that category altogether
    bare = based.baseline()
    bare.items = [i for i in bare.items if i.category != key]
    a2, _ = bs.assess(bare, *based._tip_rotor(), origin=(based.site()["lat"], based.site()["lon"]))
    assert a2["left_km2"] == pytest.approx(out["left_without_km2"], abs=2e-3)
    was = json.dumps(based.s, sort_keys=True, default=str)
    e = baselines.energy_without(based, key, quiet)["energy"]
    assert e["with"]["turbines"] >= 5 and e["without"]["gwh"] >= e["with"]["gwh"] - 0.5 and e["gwh"] == pytest.approx(e["without"]["gwh"] - e["with"]["gwh"], abs=0.011)
    assert e["left_without_km2"] > e["left_km2"] and e["freed_gwh"] > 0
    assert json.dumps(based.s, sort_keys=True, default=str) == was                            # looking changes nothing
    one = baselines.take_out(based, f"feature:{a['features_alone'][0]['id']}")
    assert one["freed_km2"] == pytest.approx(a["features_alone"][0]["alone_km2"], abs=1e-3)
    with pytest.raises(ProjectError):
        baselines.take_out(based, "no such thing")


def test_the_files_written_hold_every_feature_with_its_category(based):
    baselines.add_stated(based, {"feature": "n315", "distance_m": 5000, "who": "Tourism board (invented)", "role": "authority"})
    mine = based.path("constraints", "assessment", "my notes.txt")
    mine.write_text("mine", encoding="utf-8")
    made = baselines.write(based)
    folder = based.folder / made["folder"]
    names = {f["file"] for f in made["files"]}
    assert mine.read_text(encoding="utf-8") == "mine" and {"assessment.csv", "assessment.json", "SOURCES.txt", "stated_distances.zip"} <= names
    z = next(folder / n for n in names if n.endswith("_assessment.zip"))
    with zipfile.ZipFile(z) as q:
        parts = q.namelist()
        assert all(any(n.endswith(e) for n in parts) for e in (".shp", ".shx", ".dbf", ".prj", ".cpg"))
        assert all("WGS" in q.read(n).decode("ascii") for n in parts if n.endswith(".prj"))
        q.extractall(folder / "open")
    b = based.baseline()
    seen = {}
    for f in sorted((folder / "open").rglob("*.shp")):
        for ft in constraints.read_features(f):
            if ft.props.get("Category"):
                seen[str(ft.props.get("ID"))] = ft.props["Category"]
    for i in b.items:
        assert seen.get(i.id) == bl.BY_KEY[i.category].label, i.id
    assert "OpenStreetMap contributors" in (folder / "SOURCES.txt").read_text(encoding="utf-8") and "Open Database Licence" in (folder / "SOURCES.txt").read_text(encoding="utf-8")
    again = baselines.write(based)
    assert {f["file"] for f in again["files"]} == names and mine.is_file()


# ---------- added on the map, and the visit ----------

def test_an_addition_is_the_next_revision_and_the_file_that_came_in_is_never_written_to(based, tmp_path):
    first = based.folder / based.s["layout"]["baseline_file"]
    kept = first.read_bytes()
    got = baselines.add_feature(based, {"kind": "polygon", "coords": [at(-300, 5000), at(200, 5000), at(200, 5400), at(-300, 5400)], "category": "outer_zone", "name": "Buffer zone (invented)", "source": "Heritage office", "date": "2026-10-01",
                                        "distance_m": 0})
    assert first.read_bytes() == kept and got["file"].endswith("_Rev02.zip") and got["id"] == "A01"
    assert [h["rev"] for h in baselines.history(based)][-2:] == [1, 2] and baselines.history(based)[-1]["now"]
    a = baselines.assessment(based)[0]
    assert cat(a, "outer_zone")["n"] == 1 and not any(o["key"] == "outer_zone" for o in a["open"])       # its outline came from the authority
    for wrong, why in (({"category": "outer_zone", "kind": "line"}, "area"), ({"category": "lodge", "source": ""}, "known from"), ({"category": "other"}, "own distance"), ({"category": "nonsense"}, "categories"),
                       ({"category": "lodge", "date": "yesterday"}, "date"), ({"category": "lodge", "distance_m": "far"}, "metres")):
        with pytest.raises(ProjectError, match=why):
            baselines.add_feature(based, {"kind": "point", "coords": [at(0, 100), at(0, 200)], "source": "Survey", **wrong})
    assert based.s["layout"]["baseline_file"].endswith("_Rev02.zip")                                      # nothing was kept of them


def test_a_nest_takes_its_distance_from_a_named_expert(based):
    a = baselines.assessment(based)[0]
    assert cat(a, "biodiversity")["state"] == ev.UNKNOWN
    baselines.add_feature(based, {"kind": "point", "coords": [at(-900, -4300)], "category": "biodiversity", "name": "Nest (invented)", "species": "an eagle", "expert": "Dr A. Birder (invented)", "distance_m": 1500, "source": "Survey", "date": "2026-11-20"})
    s = baselines.settings(based)["stated"]
    assert len(s) == 1 and s[0]["role"] == "expert" and s[0]["species"] == "an eagle" and s[0]["distance_m"] == 1500
    baselines.set_distance(based, "biodiversity", 100)               # a smaller value of the category does not take its place
    a, land, b = baselines.assessment(based)
    x, y = (float(v) for v in land.grid.to_xy(*at(-900, -4300)))
    i, j = int(round((y - land.grid.y[0]) / land.grid.res)), int(round((x + 1400 - land.grid.x[0]) / land.grid.res))
    assert land.no_turbine[i, j]


def test_desk_then_field_shows_what_the_visit_changed(based, tmp_path):
    from PIL import Image
    pic = tmp_path / "house.jpg"
    exif = Image.Exif()
    exif[0x010F] = "A camera"
    exif[0x8825] = {1: "S", 2: (5.0, 3.0, 0.0), 3: "E", 4: (35.0, 1.0, 0.0)}
    Image.new("RGB", (900, 600), "#88aacc").save(pic, exif=exif)
    a = baselines.assessment(based)[0]
    own = [i.given for i in based.baseline().items].count(dk.OWN_NAME)                                    # the homes of the project's own file: somebody said that they are
    assert a["stage"] == "desk" and a["receptors"]["homes"] == own >= 30 and a["receptors"]["possible_homes"] > 30 and a["visit"] is None
    desk_file = based.s["layout"]["baseline_file"]
    shed = next(i.id for i in based.baseline().items if i.category == "building_unknown" and i.id not in ("w101", "w102"))
    got = baselines.mark(based, [{"id": "w101", "is": "home", "photo": str(pic), "note": "a family"}, {"id": "w102", "is": "gone", "note": "a ruin fell"}, {"id": shed, "is": "not a home"},
                                 {"id": "n315", "is": "confirmed"}, {"id": "w402", "is": "changed", "name": "Track, now graded"}], "A. Surveyor", "2026-12-20")
    assert "_Baseline1B_Rev01" in got["file"] and (based.folder / desk_file).is_file()
    a, _, b = baselines.assessment(based)
    v = a["visit"]
    assert a["stage"] == "field" and a["receptors"]["homes"] == own + 1 and (v["confirmed"], v["changed"], v["gone"], v["new"]) == (3, 1, 1, 0)
    assert v["receptors_field"]["homes"] == own + 1 and v["receptors_desk"]["homes"] == own and v["left_field_km2"] > v["left_desk_km2"] and v["left_field_km2"] == a["left_km2"]
    assert all("_" not in r["change"] for r in v["rows"]) and "building, use not known to home, lived in" in json.dumps(v["rows"])
    assert not any(i.id == "w102" for i in b.items) and b.about["gone"][0]["id"] == "w102"                  # it takes no land, and stays in the record
    it = next(i for i in b.items if i.id == "w101")
    assert it.photo == "w101.jpg" and it.date == "2026-12-20" and (based.folder / "constraints" / "photos" / "w101.jpg").is_file()
    from docx import Document
    from bohemian_wind.reports import baseline_record
    out = baseline_record.site_baseline(based, tmp_path / "record.docx")
    doc = Document(str(out))
    text = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
    for word in ("It is not an environmental and social impact assessment", "w101", "Track, now graded", "OpenStreetMap contributors", "a ruin fell", "A. Surveyor"):
        assert word in text, word
    with zipfile.ZipFile(out) as z:                                                                     # the photo is there, without the place and the camera it carried
        pics = [z.read(n) for n in z.namelist() if n.startswith("word/media/")]
    assert len(pics) >= 2 and not any(b"A camera" in q for q in pics)


def test_figures_are_never_kept_for_a_state_they_do_not_belong_to(based, monkeypatch):
    """What a visit saw is saved while another request still reads the baseline for the map. The page then went on showing the
    desk baseline as up to date, and so did the Word record."""
    baselines.add_stated(based, {"feature": "n315", "distance_m": 5200, "who": "Tourism board (invented)", "role": "authority"})
    read = baselines._need
    for look in (baselines.assessment, baselines.stated_by_layout):
        baselines._CACHE.clear(); baselines._STATED.clear()
        rev, changed = baselines.assessment(based)[0]["name"]["rev"], []
        baselines._CACHE.clear()

        def meanwhile(p):
            b = read(p)
            if not changed:                              # the other request comes in just after this one has read the file
                changed.append(baselines.add_feature(p, {"kind": "point", "coords": [at(150, 900)], "category": "house", "name": "New home (invented)", "source": "Field visit"}))
            return b
        monkeypatch.setattr(baselines, "_need", meanwhile)
        first = look(based)
        monkeypatch.setattr(baselines, "_need", read)
        again = look(based)
        now = baselines.assessment(based)[0]
        assert changed and now["name"]["rev"] == rev + 1 and any(i.name == "New home (invented)" for i in baselines.assessment(based)[2].items)
        if look is baselines.assessment:
            assert first[0]["name"]["rev"] == again[0]["name"]["rev"] == rev + 1      # not even the answer that was under way is an old one
        else:
            assert first == again
        assert baselines._CACHE[str(based.folder)][0] == baselines._mark(based)


def test_asking_the_map_again_keeps_what_was_added_and_what_was_seen(based, answer):
    baselines.add_feature(based, {"kind": "point", "coords": [at(100, 100)], "category": "water_point", "name": "Borehole (invented)", "source": "Field visit"})
    baselines.mark(based, [{"id": "w101", "is": "home"}, {"id": "w102", "is": "gone"}])
    other = next(i.id for i in based.baseline().items if i.category == "building_unknown" and i.id not in ("w104", "w102"))
    newer = json.loads(json.dumps(answer))
    newer["elements"] = [e for e in newer["elements"] if e["id"] != 104]
    baselines.start_desk(based, newer, log=quiet)
    b = based.baseline()
    ids = {i.id: i for i in b.items}
    assert "A01" in ids and ids["w101"].category == "house" and "w102" not in ids and "w104" not in ids and other in ids and bl.parse_name(b.path.name)["n"] == 2


# ---------- what our own projects taught us ----------

def test_the_lessons_are_built_in(based, answer):
    a = baselines.assessment(based)[0]
    words = {o["key"]: o["text"] for o in a["open"]}
    assert "ask the operator" in words["tower"] and "never worked out from the core" in words["outer_zone"] and "civil aviation" in words["not_known:airfield"]
    assert "more than 3 years old" in words["dates"] and "2012" in words["dates"] and "private, customary, state or trust" in words["tenure"]
    assert not bl.BY_KEY["outer_zone"].buffer                                 # no distance is made up for an outer zone
    baselines.tenure(based, a["areas"][0]["id"], "customary", "The council (invented)", "asked")
    baselines.ask(based, "airfield", "agreed in writing", "Civil aviation authority (invented)")
    a = baselines.assessment(based)[0]
    assert a["areas"][0]["tenure"] == "customary" and not any(o["key"] == "tenure" for o in a["open"]) and cat(a, "airfield")["asked"] == "agreed in writing"
    v = {r["name"]: r for r in a["views"]}["Ridge View Camp (invented)"]
    assert 0 <= v["seen"] <= v["of"] == len(based.result("layout")["positions"]) and v["nearest_km"] > 1
    n = a["receptors"]["n"]                                                                              # two sources that differ in their count
    for other, said in ((n + 2, False), (2 * n, True)):
        a, _ = bs.assess(based.baseline(), TIP, ROTOR, other_counts=[{"what": "another map", "n": other}], today=TODAY)
        assert any(f["key"] == "counts" and "Two sources differ" in f["text"] for f in a["findings"]) is said


def test_an_old_project_opens_unchanged_and_gives_the_same_land(project):
    raw = (project.folder / "project.json").read_bytes()
    was = project.inputs("layout")
    p = Project.open(project.folder)
    assert "study" not in p.s and p.inputs("layout") == was and (project.folder / "project.json").read_bytes() == raw
    kept = p.result("layout")["constraints"]["buildable_km2"]
    p.run("layout", log=quiet)
    assert p.result("layout")["constraints"]["buildable_km2"] == kept and "study" not in json.loads((project.folder / "project.json").read_text(encoding="utf-8"))


def test_nothing_says_that_the_law_has_been_met(based, tmp_path):
    from bohemian_wind.reports import baseline_record
    from docx import Document
    a = baselines.assessment(based)[0]
    doc = Document(str(baseline_record.site_baseline(based, tmp_path / "r.docx")))
    page = (Path(baselines.__file__).parent / "app" / "static" / "baseline.js").read_text(encoding="utf-8")
    words = " ".join([json.dumps(a, default=str), page, *(p.text for p in doc.paragraphs), *(c.text for t in doc.tables for r in t.rows for c in r.cells)]).lower()
    for bad in ("complies with", "in compliance with", "meets the requirement", "approved by the program", "certified", "no impact"):
        assert bad not in words, bad
    assert "not an environmental impact assessment" in words and "provisional" in words


# ---------- what a feature is, and where ----------

def test_where_a_feature_is_is_told_from_the_middle_of_the_site(area):
    c = bl.middle(area)
    lat, lon = area.latlon(*c)

    def off(x, y):
        a, o = area.latlon(c[0] + x, c[1] + y)
        return float(a), float(o)

    def item(kind, coords, key):
        return bl.Item(kind, "", kind, coords, key, "x")
    ring = lambda *pts: [[*map(lambda q: off(*q), pts), off(*pts[0])]]  # noqa: E731
    for it, words in ((item("point", [off(900, 900)], "house"), "1.3 km north-east of the middle of the site"), (item("point", [off(0, -340)], "house"), "340 m south of the middle of the site"),
                      (item("point", [off(3, 4)], "house"), "in the middle of the site"), (item("line", [off(-4000, 300), off(4000, 300)], "track"), "passing 300 m north of the middle of the site"),
                      (item("line", [off(-4000, 10), off(4000, 10)], "track"), "passing through the middle of the site"),
                      (item("polygon", ring((1500, -900), (3500, -900), (3500, 900), (1500, 900)), "protected_area"), "its near edge 1.5 km east of the middle of the site"),
                      (item("polygon", ring((-500, -500), (500, -500), (500, 500), (-500, 500)), "wetland"), "covering the middle of the site"),
                      (item("polygon", ring((-2006, -4), (-1994, -4), (-1994, 4), (-2006, 4)), "building_unknown"), "2.0 km west of the middle of the site")):       # a house is where it is, not where its wall is
        assert bl.whereabouts(area, it) == words
    assert abs(lat - np.mean([q[0] for q in area.project_area[0][0][:-1]])) < 0.01 and abs(lon - demo.LON) < 0.02
    assert bl.whereabouts(bl.Baseline(path=Path("x")), item("point", [(0.0, 0.0)], "house")) == ""             # without a project area nothing is told
    assert bl.said("", "Building, use not known", "340 m south of the middle of the site") == "a building, use not known, 340 m south of the middle of the site"
    assert bl.said("Old kiln", "Archaeological or heritage site") == "Old kiln (archaeological or heritage site)" and bl.said("", "Airport or airstrip").startswith("an airport")


def test_no_feature_is_named_by_its_id_alone(based, tmp_path):
    """What costs the most, what a turbine stands too near, a nest, a stated distance, what a visit saw: none of them has a name on
    the map, so each is told by what it is and where. Its ID is a detail in a column of its own."""
    from docx import Document
    from bohemian_wind.app import server as srv
    from bohemian_wind.reports import baseline_record
    t = based.result("layout")["positions"][3]
    for name, d in (("lodge", {"category": "lodge", "coords": [[t["lat"] + 0.001, t["lon"]]]}), ("nest", {"category": "biodiversity", "coords": [at(-900, -4300)]}),
                    ("expert's", {"category": "biodiversity", "coords": [at(-1200, 4300)], "expert": "Dr A. Birder (invented)", "distance_m": 700})):
        got = baselines.add_feature(based, {"kind": "point", "source": "Field visit", **d})
        assert got["id"].startswith("A0"), name
    baselines.add_feature(based, {"kind": "point", "category": "heritage", "coords": [at(-700, 2600)], "distance_m": 900, "source": "Heritage office"})
    baselines.set_distance(based, "heritage", 100)
    shed = next(i.id for i in based.baseline().items if i.category == "building_unknown" and not i.name)
    baselines.mark(based, [{"id": shed, "is": "gone", "note": "it fell"}, {"id": "w101", "is": "home"}], "A. Surveyor", "2026-12-20")
    a, land, b = baselines.assessment(based)
    ids = {i.id for i in b.items} | {shed}
    alone = lambda text: sorted(i for i in ids if re.search(rf"(?<![\w-]){re.escape(i)}(?![\w-])", text))  # noqa: E731
    # sentences: no ID at all
    said = [f["text"] for f in a["findings"]] + [o["text"] for o in a["open"]] + [s["place"] for s in a["stated"]] + [bs.take_out(a, land, b, f"feature:{r['id']}")["label"] for r in a["features_alone"]]
    assert len(said) > 12 and [alone(x) for x in said] == [[] for _ in said]
    words = {f["key"]: f["text"] for f in a["findings"]}
    assert "a lodge, hotel or camp, " in words["turbines_out"] and "of the middle of the site" in words["turbines_out"] and "An archaeological or heritage site, " in words["replaced"]
    assert "a sensitive habitat, nest or roost, " in next(o["text"] for o in a["open"] if o["key"] == "species") and a["stated"][0]["place"].startswith("a sensitive habitat, nest or roost, 4.5 km north of the middle")
    # rows: what it is and where stand beside the ID
    for r in [*a["features_alone"], *a["turbines_out"], *a["visit"]["rows"], *a["views"], *srv_places(srv, based), *baselines.features_of(b)["rows"]]:
        assert r["label"] and r["where"].endswith("of the site"), r
        assert not alone(r["name"]), r
    # and so in the Word record
    doc = Document(str(baseline_record.site_baseline(based, tmp_path / "record.docx")))
    assert not [p.text for p in doc.paragraphs if alone(p.text)]
    seen = set()
    for table in doc.tables:
        head = [c.text for c in table.rows[0].cells]
        for row in table.rows[1:]:
            for k, c in enumerate(row.cells):
                if alone(c.text):
                    assert head[k] in ("ID", "IDs"), (head[k], c.text)
                    seen.add(c.text)
    assert {shed, "w101"} <= seen


def srv_places(srv, project) -> list:
    app = srv.App()
    app.project = project
    return app.study()["places"]


def test_the_noise_and_flicker_tables_call_a_home_as_the_baseline_does(based):
    """A home of the user's own file has an ID of the baseline since the baseline was begun. The tables used to show that ID alone."""
    from bohemian_wind import assistant, everyday
    based.run("layout", log=quiet)
    based.run("environment", log=quiet)
    env = based.result("environment")
    homes = {i.id: i for i in based.baseline().items}
    mine = [r for r in (*env["noise"]["receptors"], *env["flicker"]["receptors"]) if r["name"] in homes]
    assert len(mine) > 100 and all("where" not in r and re.fullmatch(r"H\d\d", r["name"]) for r in env["noise"]["receptors"] if r["name"] not in homes)      # beyond the study area: by the user's own name
    for r in mine:
        it = homes[r["name"]]
        assert r["called"] == it.name and r["what"] == bl.BY_KEY[it.category].label and r["where"].endswith("of the site"), r
    own = next(r for r in mine if homes[r["name"]].given == dk.OWN_NAME)
    assert re.fullmatch(r"H\d\d", own["called"]) and own["called"] != own["name"]
    assert bl.home_told(own) == f"{own['called']} (home, lived in, {own['where']}) ({own['name']})" and bl.home_told({"name": "H07"}) == "H07"
    for name in ("noise_csv", "flicker_csv"):
        rows = list(csv.DictReader((based.folder / env[name]).read_text(encoding="utf-8").splitlines()))
        assert list(rows[0])[-2:] == ["what_it_is", "where"] and all(r["what_it_is"] and r["where"] for r in rows if r["home"] in homes)
    based.update("environment", {"noise_limit_dba": 35, "flicker_hours_limit": 1})
    based.run("environment", log=quiet)
    for answer_ in (assistant.noise(based, "noise"), everyday.flicker(based, "flicker")):
        said = [f["text"] for f in answer_["figures"]][1:]
        assert said and all("of the site" in x for x in said), said


# ---------- one figure for the project area ----------

def test_the_project_area_has_one_figure_and_the_parts_add_up_to_it():
    """The page once gave three figures for one area. The baseline took a degree of latitude to be as long as at the equator, and the
    map did not: far from the equator the two went apart. Here in the open sea at 40 degrees north, against the ellipsoid itself."""
    south, north, west, east = 40.0, 40.05, -30.0, -29.92
    ring = [(south, west), (south, east), (north, east), (north, west)]
    b = dk.make(dk.from_boundary([[ring + ring[:1]]], source="drawn"), {"elements": []}, 2.0, None, TIP, ROTOR, "SEA", TODAY)
    a, land = bs.assess(b, TIP, ROTOR, today=TODAY)
    e2 = 0.00669437999014
    cap = lambda d: (1 - e2) * (math.sin(math.radians(d)) / (1 - e2 * math.sin(math.radians(d)) ** 2) + math.atanh(math.sqrt(e2) * math.sin(math.radians(d))) / math.sqrt(e2))  # noqa: E731
    exact = 6378.137 ** 2 / 2 * (cap(north) - cap(south)) * math.radians(east - west)
    assert 37 < exact < 39 and a["area_km2"] == pytest.approx(exact, rel=2e-4)
    assert a["area_km2"] == a["areas"][0]["km2"] == bl.summary(b)["project_area_km2"]
    assert f"({bl.km2_text(a['area_km2'])} km²)" in next(o["text"] for o in a["open"] if o["key"] == "tenure")
    assert a["left_km2"] + a["no_turbine_km2"] + a["edge_alone_km2"] == pytest.approx(a["area_km2"], abs=3e-4)
    assert bl.km2_text(36.0149) == "36.0" and bl.km2_text(2.049) == "2.05" and bl.km2_text(1234.5) == "1,234.5" and bl.km2_text(9.996) == "10.0"
    # two outlines: each its own size, and land that both hold counted once
    one, two = [at(0, 0), at(2000, 0), at(2000, 1000), at(0, 1000)], [at(1000, 0), at(3000, 0), at(3000, 1000), at(1000, 1000)]
    for second, whole in ((two, 3.0), ([at(2000, 0), at(4000, 0), at(4000, 1000), at(2000, 1000)], 4.0)):
        c = dk.from_boundary([[one + one[:1]], [second + second[:1]]])
        assert [r["km2"] for r in bs.area_rows(c, {})] == [pytest.approx(2.0, rel=2e-3)] * 2 and bl.project_area_km2(c) == pytest.approx(whole, rel=1e-2)
        assert bs.assess(c, TIP, ROTOR, today=TODAY)[0]["area_km2"] == round(bl.project_area_km2(c), 4)
    hole = [at(500, 300), at(1500, 300), at(1500, 700), at(500, 700)]
    assert bl.project_area_km2(dk.from_boundary([[one + one[:1], hole + hole[:1]]])) == pytest.approx(1.6, rel=2e-3)


# ---------- the present layout against the baseline ----------

def test_a_turbine_outside_the_project_area_or_too_near_its_edge_is_named(desk):
    T = lambda name, x, y: {"id": name, "lat": at(x, y)[0], "lon": at(x, y)[1]}  # noqa: E731
    clear = [T("T02", 300, -3000), T("T03", 300, -3500)]
    layouts_ = lambda turbines: [{"name": "now", "now": True, "turbines": turbines}]  # noqa: E731
    a, _ = bs.assess(desk, TIP, ROTOR, layouts=layouts_(clear), today=TODAY)
    assert a["findings"][-1] == {"level": "fine", "key": "turbines_fine", "text": "All 2 turbines of the present layout stand inside the project area and outside the no-turbine area."} and a["turbines_stand"] == []
    # one stands 240 m west of the area, one 30 m inside its edge: half a rotor of 160 m is kept
    a, _ = bs.assess(desk, TIP, ROTOR, layouts=layouts_([T("T01", -3140, -3000), *clear, T("T04", -2870, -2750)]), today=TODAY)
    f = {x["key"]: x for x in a["findings"]}
    assert f["turbines_outside"]["level"] == "act" and a["findings"][0]["key"] == "turbines_outside" and "turbines_fine" not in f
    assert f["turbines_outside"]["text"].startswith("1 turbine of the present layout stands outside the project area: T01, 240 m from its edge.")
    assert f["turbines_edge"]["level"] == "look" and "T04 (30 m from it)" in f["turbines_edge"]["text"] and "80 m" in f["turbines_edge"]["text"] and "T02" not in f["turbines_edge"]["text"]
    rows = {r["turbine"]: r["text"] for r in a["turbines_stand"]}
    assert rows["T01"].startswith("outside the project area, 240 m from its edge") and rows["T04"].startswith("30 m from the edge of the project area, inside it: the rotor reaches 80 m") and set(rows) == {"T01", "T04"}
    # two outside, and one beside a home
    lat, lon = next(p for i in desk.items if i.category in ("house", "building_unknown") for p in [i.coords[0] if i.kind == "point" else i.coords[0][0]] if -2000 < (p[1] - demo.LON) * M_LON < 2500 and abs(p[0] - demo.LAT) * M_LAT < 6000)
    a, _ = bs.assess(desk, TIP, ROTOR, layouts=layouts_([T("T01", -3140, -3000), T("T05", -3020, -2000), {"id": "T06", "lat": lat + 120 / M_LAT, "lon": lon}, *clear]), today=TODAY)
    text = next(x["text"] for x in a["findings"] if x["key"] == "turbines_outside")
    assert "2 turbines of the present layout stand outside the project area: T01 (240 m), T05 (120 m)" in text
    assert "T06" in next(x["text"] for x in a["findings"] if x["key"] == "turbines_out") and "T06" in {r["turbine"] for r in a["turbines_stand"]}
    # a border between two outlines of the area is no edge
    west, east = [at(-3000, -3000), at(0, -3000), at(0, 3000), at(-3000, 3000)], [at(0, -3000), at(3000, -3000), at(3000, 3000), at(0, 3000)]
    both = dk.from_boundary([[west + west[:1]], [east + east[:1]]])
    a, _ = bs.assess(both, TIP, ROTOR, layouts=layouts_([T("T01", 20, 0), T("T02", 20, 2960), T("T03", 20, 3100)]), today=TODAY)
    assert [(r["turbine"], r["outside"]) for r in a["turbines_edge"]] == [("T03", True), ("T02", False)] and a["turbines_edge"][0]["m"] == 100 and a["turbines_edge"][1]["m"] == pytest.approx(40, abs=3)


def test_the_tool_and_the_record_name_the_turbines_too(based, tmp_path):
    from docx import Document
    from bohemian_wind.reports import baseline_record
    pos = based.result("layout")["positions"]
    gj = {"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": p["id"]}, "geometry": {"type": "Point", "coordinates": [p["lon"], p["lat"]]}} for p in pos]}
    gj["features"][0]["geometry"]["coordinates"] = list(reversed(at(-3640, 0)))
    (based.folder / "constraints" / "mine.geojson").write_text(json.dumps(gj), encoding="utf-8")
    based.update("layout", {"positions_file": "constraints/mine.geojson"})
    based.run("layout", log=quiet)
    a = baselines.assessment(based)[0]
    assert pos[0]["id"] in next(f["text"] for f in a["findings"] if f["key"] == "turbines_outside")
    doc = Document(str(baseline_record.site_baseline(based, tmp_path / "record.docx")))
    text = "\n".join([p.text for p in doc.paragraphs] + [c.text for t in doc.tables for r in t.rows for c in r.cells])
    assert "outside the project area" in text and "Turbines of the present layout that stand where the baseline does not want them" in text


# ---------- on a boundary file, without a project ----------

def test_the_tool_works_alone_on_a_boundary_file(tmp_path):
    rec = toolbox.run("baseline_assessment", {"record": True}, tmp_path / "out", log=quiet, example=True)
    text = toolbox.text(rec)
    assert "not kept" in text and "none mapped" in text.lower() and "nobody has checked it on the ground" in text
    files = {f.name for f in (tmp_path / "out").iterdir()}
    assert "baseline_map.png" in files and any(f.endswith("_assessment.zip") for f in files) and any(f.endswith(".docx") for f in files)


# ---------- the page's side of the program ----------

def test_the_program_answers_the_page_in_words(based, answer):
    from bohemian_wind.app import server as srv
    app = srv.App()
    app.project = based
    d = app.study()
    json.dumps(d, default=str)
    assert d["has"] and d["assessment"]["left_km2"] > 0 and {c["key"] for c in d["categories"]} == set(bl.BY_KEY) and any(p["id"] == "n315" for p in d["places"])
    raw = (based.folder / "project.json").read_bytes()
    free = app.study_look({"what": "take-out", "key": d["assessment"]["costs_most"]["key"]})
    assert free["freed_km2"] > 0 and free["shape"] and len(free["shape"][0][0][0]) == 2
    rows = app.study_look({"what": "features", "text": "camp", "most": 5})
    assert rows["n"] == 1 and rows["rows"][0]["id"] == "n315"
    assert (based.folder / "project.json").read_bytes() == raw                       # looking changes nothing
    got = app.study_action({"action": "ask", "values": {"key": "airfield", "state": "asked", "who": "Civil aviation authority (invented)"}})
    assert got["state"]["project"]["folder"] == str(based.folder) and cat(app.study()["assessment"], "airfield")["asked"] == "asked"
    for body in ({"action": "nonsense"}, {"action": "add", "values": {}}, {"action": "stated", "values": {"distance_m": "x"}}, {"action": "say", "values": {"key": "military", "state": "absent"}},
                 {"action": "distance", "values": {"key": "stream", "value": "-5"}}, {"action": "study-km", "values": {"km": 90}}, {"action": "mark", "values": {"marks": [{"id": "none", "is": "gone"}]}},
                 {"action": "tenure", "values": {"id": "nowhere"}}, {"action": "area", "values": {"ring": [[1, 1]]}}, {"action": "profile", "values": {"key": "no such"}}):
        with pytest.raises(ProjectError) as e:
            app.study_action(body)
        assert len(str(e.value)) > 15 and "Traceback" not in str(e.value) and "KeyError" not in str(e.value), body


def test_a_large_baseline_is_answered_quickly(area):
    """Five thousand buildings on a map: the assessment and one constraint out stay a matter of seconds."""
    import time
    rng = np.random.default_rng(3)
    els = [{"type": "node", "id": 10_000 + k, "timestamp": "2025-01-01T00:00:00Z", "tags": {"building": "yes"}, "lat": round(demo.LAT + float(y) / M_LAT, 7), "lon": round(demo.LON + float(x) / M_LON, 7)}
           for k, (x, y) in enumerate(zip(rng.uniform(-4500, 5000, 5000), rng.uniform(-9500, 9500, 5000)))]
    t = time.time()
    b = dk.make(area, {"elements": els}, 2.0, None, TIP, ROTOR, "MANY", TODAY)
    a, land = bs.assess(b, TIP, ROTOR, today=TODAY)
    bs.take_out(a, land, b, "building_unknown", 5.0, shape=True)
    took = time.time() - t
    assert len(b.items) > 4900 and a["receptors"]["possible_homes"] == len(b.items) and a["left_km2"] < a["area_km2"] / 2 and took < 60, took
    print(f"5,000 buildings: {took:.1f} s")


def test_a_line_across_half_a_country_costs_little_and_leaves_the_site_sharp(area, answer):
    """OpenStreetMap gives a road or a power line whole, with all its corners: the areas are traced round the site all the same."""
    import time
    rng = np.random.default_rng(5)
    far = json.loads(json.dumps(answer))
    for k, (kind, value) in enumerate((("power", "line"), ("highway", "trunk"), ("railway", "rail"))):
        x = np.linspace(-150_000, 160_000, 700)
        y = 2000.0 * k - 1500.0 + np.cumsum(rng.normal(0, 60.0, 700))
        y -= y[np.argmin(np.abs(x))] - (2000.0 * k - 1500.0)                    # each passes through the site
        far["elements"].append({"type": "way", "id": 9_000 + k, "timestamp": "2025-01-01T00:00:00Z", "tags": {kind: value, "surface": "asphalt"}, "geometry": [dict(zip(("lat", "lon"), at(float(a), float(c)))) for a, c in zip(x, y)]})
    b = dk.make(area, far, 2.0, None, TIP, ROTOR, "FAR", TODAY)
    assert {"w9000", "w9001", "w9002"} <= {i.id for i in b.items}
    a, land = bs.assess(b, TIP, ROTOR, today=TODAY)
    t = time.time()
    shapes = bl.area_polygons(b, None, TIP, ROTOR, res=10.0)
    took = time.time() - t
    k = rng.choice(np.flatnonzero(land.inside.ravel()), 3000, replace=False)     # places drawn at random in the project area
    i, j = np.unravel_index(k, land.grid.shape)
    lat, lon = land.grid.to_latlon(land.grid.x[j], land.grid.y[i])
    x, y = b.xy(np.asarray(lat), np.asarray(lon))
    drawn = np.zeros(len(k), bool)
    for rings in shapes:
        drawn |= bl._in_poly(x, y, [np.column_stack(b.xy(*np.array(r).T)) for r in rings])
    assert (drawn == land.no_turbine.ravel()[k]).mean() > 0.99
    assert took < 30, took
    print(f"areas round 300 km of lines: {took:.1f} s")


# ---------- a project kept deep in its folders ----------

def test_the_tool_runs_in_a_folder_as_deep_as_people_keep_them(tmp_path):
    """Found on 31 December 2026: in a project folder of 119 characters the tool ended in a raw FileNotFoundError. It wrote the parts of its
    zip, whose names repeat the name of the baseline, inside the run folder, and Windows opens no path of 260 characters."""
    import deep_folder  # noqa: PLC0415
    seen = []
    home = deep_folder.folder(tmp_path)
    with deep_folder.windows_limit(seen):
        r = toolbox.run("baseline_assessment", {}, out=home / "tools" / "baseline_assessment_20261231-120000", log=quiet, example=True)["result"]
    made = [home / "tools" / "baseline_assessment_20261231-120000" / f["file"] for f in r["files"]]
    assert all(f.is_file() for f in made)
    parts = zipfile.ZipFile(next(f for f in made if f.name.endswith("_assessment.zip"))).namelist()
    assert {"ProjectArea.shp", "Receptor.dbf", "Exclusion.prj"} <= {n.rpartition("_")[2] for n in parts} and "categories.csv" in parts
    longest = max(len(p) for p in seen if p.startswith(str(home)))
    assert longest <= deep_folder.LIMIT - 40, "little room is left for a folder that is deeper still"


def test_a_path_that_windows_cannot_reach_is_said_in_words(tmp_path, monkeypatch):
    from bohemian_wind import paths  # noqa: PLC0415
    monkeypatch.setattr(paths, "WINDOWS", True)
    far = str(tmp_path / ("x" * 250) / "file.csv")

    def fails(a, out, log):
        raise FileNotFoundError(2, "No such file or directory", far)
    monkeypatch.setattr(toolbox.get("baseline_assessment"), "fn", fails)
    with pytest.raises(toolbox.ToolError, match="Windows allows 259: move the folder nearer to the top of the drive"):
        toolbox.run("baseline_assessment", {"boundary": str(__file__)}, out=tmp_path / "o", log=quiet)
    monkeypatch.setattr(paths, "WINDOWS", False)
    with pytest.raises(FileNotFoundError):                                       # a file that is only not there stays what it is
        toolbox.run("baseline_assessment", {"boundary": str(__file__)}, out=tmp_path / "o", log=quiet)
