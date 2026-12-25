"""Values: what a file of the earlier format keeps, what is not known, and what is offered and never applied. Invented sites only."""
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import assumptions as assume  # noqa: E402
from bohemian_wind import baselines, demo, libraries, mapdata, register, sitecheck, terrain  # noqa: E402
from bohemian_wind.environment import baseline as bl  # noqa: E402
from bohemian_wind.environment import baseline_study as bs  # noqa: E402
from bohemian_wind.environment import desk_baseline as dk  # noqa: E402
from bohemian_wind.environment import invented_site as site  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

ANSWER = Path(__file__).with_name("invented_map_answer.json")
NINE = {"protected_area": 500.0, "biodiversity": 500.0, "cemetery": 100.0, "sacred_site": 200.0, "heritage": 100.0, "airfield": 3000.0, "radar": 5000.0, "military": 500.0, "quarry": 300.0}
quiet = lambda m: None  # noqa: E731


@pytest.fixture(autouse=True)
def nothing_is_asked(tmp_path, monkeypatch):
    def no(*a, **k):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(sitecheck, "ask", no)
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    (tmp_path / "home").mkdir(exist_ok=True)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p.folder


@pytest.fixture
def project(built, tmp_path) -> Project:
    shutil.copytree(built, tmp_path / "ridge")
    return Project.open(tmp_path / "ridge")


def files(tmp_path, tags=("1", "2", "1A", "1B")) -> dict:
    """The invented site as a file under each name; the features are the same."""
    out = {}
    for tag in tags:
        b = site.baseline(tag)
        out[tag] = bl.write(b, tmp_path / b.path.name)
    return out


# ---------- the two formats ----------

def test_the_same_features_as_format_1_and_as_format_2(tmp_path):
    """Format 1: the starting distances of 0.7.0-dev. Format 2: the nine take only their own ground, and are counted as not known."""
    old, new = (bl.read(files(tmp_path)[k]) for k in ("1", "1A"))
    assert (old.format, new.format) == (1, 2) and old.ok and new.ok
    grid = bs.study_grid(old)
    L1, L2 = bs.land(old, grid, site.TIP, site.ROTOR), bs.land(new, grid, site.TIP, site.ROTOR)
    for it in old.items:                                              # cell by cell, as 0.7.0-dev counted it: the category's own rule, from the feature
        c = bl.BY_KEY[it.category]
        if it.category in NINE:
            assert bl.buffer_of(it, None, site.TIP, site.ROTOR) == (NINE[it.category], "default")
        got = bl.window_mask(it, grid, bl.buffer_rule_m(c.buffer, site.TIP, site.ROTOR) or 0.0)
        if got is None:                                               # neither a distance nor ground that is closed
            assert it.category not in L1.cats
        else:
            assert (L1.cats[it.category][got[0], got[1]] == got[2]).all()
    for k in NINE:
        if k not in L1.cats:
            continue
        own = np.zeros(grid.shape, bool)
        for it in [i for i in new.items if i.category == k]:
            assert bl.buffer_of(it, None, site.TIP, site.ROTOR) == (0.0, "not known")
            got = bl.window_mask(it, grid, 0.0)
            if got is not None:
                own[got[0], got[1]] |= got[2]
        assert (L2.cats.get(k, np.zeros(grid.shape, bool)) == own).all() and own.sum() < L1.cats[k].sum()
    assert all((L1.cats[k] == L2.cats[k]).all() for k in L1.cats if k not in NINE)
    a, _ = bs.assess(new, site.TIP, site.ROTOR, today=site.DAY)
    n = sum(1 for i in new.items if i.category in NINE)
    assert a["not_known"]["n"] == n == 7 and a["not_known"]["text"] == "7 distances not known: they take no land in this figure"
    b, _ = bs.assess(old, site.TIP, site.ROTOR, today=site.DAY)
    assert b["not_known"]["n"] == 0 and a["left_km2"] > b["left_km2"]
    said = {r["key"]: r["distance_source"] for r in b["categories"]}
    assert said["airfield"] == "working value of the earlier format: 3000 m" and "starting value" in said["house"]


def test_a_file_named_baseline2_is_a_baseline_checked_in_the_field(tmp_path):
    f = files(tmp_path)["2"]
    before = f.read_bytes()
    b = bl.read(f)
    assert b.name["n"] == 2 and b.format == 1 and b.path.name == f.name and f.read_bytes() == before
    a, _ = bs.assess(b, site.TIP, site.ROTOR, today=site.DAY)
    assert a["stage"] == "field"
    assert b.origin == pytest.approx(bl.read(files(tmp_path)["1B"]).origin)
    assert bl.next_name(b, date(2026, 12, 25)) == "20261225_INVENT_Baseline1B_Rev02.zip"           # what the program writes from now on is format 2


def test_what_the_program_writes_is_format_2(tmp_path, project):
    assert bl.read(files(tmp_path)["1A"]).about["baseline_format"] == 2
    baselines.start_desk(project, dk.read_answer(ANSWER), log=quiet)
    assert "_Baseline1A_Rev01" in project.s["layout"]["baseline_file"] and "baseline_start" not in project.s["layout"]
    baselines.start_field(project)
    assert "_Baseline1B_Rev01" in project.s["layout"]["baseline_file"]
    renamed = tmp_path / "a copy.zip"
    shutil.copyfile(files(tmp_path)["1A"], renamed)
    assert bl.read(renamed, check_name=False).format == 2                                          # the file says it of itself


# ---------- an older project ----------

def old_project(project, tmp_path):
    b = dk.make(baselines._area(project), dk.read_answer(ANSWER), 2.0, bl.Distances({}, NINE), 200.0, 160.0, "OWN", date(2026, 12, 24))
    f = bl.write(b, tmp_path / "20261224_OWN_Baseline1_Rev01.zip")
    project.attach("baseline", f)
    return Project.open(project.folder)


def test_a_project_made_before_keeps_every_distance_and_no_cell_comes_free(project, tmp_path):
    p = old_project(project, tmp_path)
    wf, t = p.wind_field(p.turbine().hub_m, quiet), p.turbine()
    a, before, _ = baselines.assessment(p)
    left, mask = before.left.copy(), p.land_rules(wf, t, quiet)["mask"]
    assert a["not_known"]["n"] == 0 and "baseline_start" not in p.s["layout"]                      # opening it changes nothing
    # the first change in the program writes the next revision, in format 2
    baselines.start_field(p)
    a, land, b = baselines.assessment(Project.open(p.folder))
    assert b.format == 2 and "_Baseline1B_Rev01" in b.path.name and p.s["layout"]["baseline_start"] == NINE
    assert (land.left == left).all() and (p.land_rules(wf, t, quiet)["mask"] == mask).all() and a["not_known"]["n"] == 0
    row = next(r for r in a["categories"] if r["key"] == "heritage")
    assert row["distances_m"] == [100.0] and row["distance_from"] == "kept" and row["distance_kind"] == assume.USER and row["distance_source"].startswith("working value of the earlier format")
    # a new map brought in, in format 2: they stay
    baselines.start_desk(p, dk.read_answer(ANSWER), log=quiet)
    now = baselines.assessment(p)[1]
    for k in set(NINE) & set(before.cats):
        assert not (before.cats[k] & ~now.cats[k]).any(), k
    # only the user ends one
    with pytest.raises(ProjectError, match="Only a category whose distance is asked"):
        baselines.leave_open(p, "house")
    baselines.leave_open(p, "heritage")
    a, _, _ = baselines.assessment(p)
    row = next(r for r in a["categories"] if r["key"] == "heritage")
    assert row["distance_from"] == "not known" and row["not_known"] == row["n"] and bs.distance_text(row) == "Distance not known: ask"


def test_an_older_file_keeps_its_distances_until_somebody_leaves_one_open(project, tmp_path):
    """The three choices hold for a baseline of format 1 too: by the user's own word, one category at a time, and in the next revision."""
    p = old_project(project, tmp_path)
    p.run("layout", log=quiet)
    a, before, _ = baselines.assessment(p)
    left, areas = before.left.copy(), json.dumps(next(x for x in mapdata.project_map(p)["layers"] if x["key"] == "no_turbine"))
    row = next(r for r in a["categories"] if r["key"] == "heritage")
    assert row["distance_from"] == "default" and a["format"] == 1 and row["ask_first"] and row["distance_source"].startswith("working value of the earlier format")
    assert not p.stale_reason("layout")
    baselines.leave_open(p, "heritage")
    p = Project.open(p.folder)
    a, land, b = baselines.assessment(p)
    row = next(r for r in a["categories"] if r["key"] == "heritage")
    assert b.format == 1 and row["distance_from"] == "not known" and a["not_known"]["n"] == row["n"] and p.stale_reason("layout")
    assert not (left & ~land.left).any() and not (land.left & ~left & ~before.cats["heritage"]).any()      # what comes free lay in its ring, and nowhere else
    assert json.dumps(next(x for x in mapdata.project_map(p)["layers"] if x["key"] == "no_turbine")) != areas          # the map is drawn again
    # the next revision, in format 2: it stays open, and the other eight stay as they were
    was = land.left.copy()
    baselines.start_field(p)
    a, land, b = baselines.assessment(Project.open(p.folder))
    assert b.format == 2 and p.s["layout"]["baseline_start"] == {k: v for k, v in NINE.items() if k != "heritage"} and (land.left == was).all()
    assert next(r for r in a["categories"] if r["key"] == "heritage")["distance_from"] == "not known"


# ---------- not known ----------

def test_a_distance_that_is_not_known_is_counted_and_never_clear(project, tmp_path):
    baselines.start_desk(project, dk.read_answer(ANSWER), log=quiet)
    a, land, b = baselines.assessment(project)
    n = a["not_known"]["n"]
    assert n > 0 and all(r["ask"] for r in a["not_known"]["rows"])
    for r in a["categories"]:
        if r["not_known"]:
            assert r["key"] in NINE and r["default"] == "not known: ask" and r["default_m"] is None and "clear" not in json.dumps(r).lower()
    # beside the land left wherever it is shown: the layout's report of its rules, the module, the answers, the files
    project.run("layout", log=quiet)
    rep = project.result("layout")["constraints"]
    assert rep["not_known"] == n and rep["not_known_text"] == a["not_known"]["text"]
    from bohemian_wind import everyday, modules
    assert f"{n} distances not known" in modules.fact(project, "land")
    assert a["not_known"]["text"] in json.dumps(everyday.answer(project, "How much land is left for turbines?"), ensure_ascii=False) if hasattr(everyday, "answer") else True
    out = baselines.write(project)
    folder = project.folder / out["folder"]
    assert a["not_known"]["text"] in (folder / "assessment.csv").read_text(encoding="utf-8") and json.loads((folder / "assessment.json").read_text(encoding="utf-8"))["not_known"]["n"] == n
    # an entry of the register that gives the distance settles it
    r = a["not_known"]["rows"][0]
    register.put(project, {"features": r["id"], "limit": "no_turbine", "form": "distance", "value": 400, "set_by": "authority", "office": "An office (invented)", "paper": "Letter 1"})
    assert baselines.assessment(project)[0]["not_known"]["n"] == n - 1


# ---------- published values ----------

def test_the_library_of_published_values_as_it_ships():
    d = json.loads((Path(bl.__file__).with_name("reference_values.json")).read_text(encoding="utf-8"))
    assert len(d["values"]) >= 30 and len({v["id"] for v in d["values"]}) == len(d["values"])
    for v in d["values"]:
        assert all(v[k] for k in ("source", "by", "edition", "link", "where", "kind", "measured", "read")), v["id"]
        assert v["kind"] in libraries.KINDS and re.fullmatch(r"2026-\d\d-\d\d", v["read_on"]) and v["link"].startswith("https://")
        assert re.search(r"paragraph|page|section|GN\d", v["where"]) and set(v["for"]) <= set(bl.BY_KEY) and v["for"]
        assert "requirement" not in json.dumps(v).lower() and "must" not in v["name"].lower()
    assert set(v["kind"] for v in d["values"]) == set(libraries.KINDS)
    assert all(x["what"] and x["source"] and x["why"] and "value" not in x for x in d["not_opened"])
    # the four numbers of the wind guideline
    four = {v["id"]: (v["value"], v["where"]) for v in d["values"]}
    assert four["wbg_setback"] == (1.5, "paragraph 60, page 17") and four["wbg_flicker_year"] == (30, "paragraph 39, page 12") and four["wbg_flicker_day"][0] == 30 and four["wbg_noise_screen"] == (35, "paragraph 20, page 5")


def test_the_library_of_countries_ships_empty():
    assert json.loads((Path(bl.__file__).with_name("country_rules.json")).read_text(encoding="utf-8"))["rules"] == [] and libraries.rules() == []
    assert "The program ships no regulatory value for any country" in " ".join(assume.__doc__.split())


def test_a_published_value_is_offered_and_never_applied(project):
    baselines.start_desk(project, dk.read_answer(ANSWER), log=quiet)
    before, was = baselines.assessment(project)[1].left.copy(), json.dumps(project.s, default=str)
    for v in libraries.values():
        s = libraries.shown(v)
        assert s["offered"].startswith("A published value, offered") and s["source_text"] and s["measured"] and s["read"] and s["where"] in s["source_text"]
    # tried as a scenario: the project's own land does not change, and the scenario names the value and its source
    got = baselines.try_value(project, "house", "wbg_setback", shape=True)
    assert got["value"]["source_text"].startswith("World Bank Group") and got["project_changed"] is False and got["left_with_km2"] <= got["left_km2"] and "1.5 × tip height" in got["rule"]
    assert json.dumps(project.s, default=str) == was and (baselines.assessment(project)[1].left == before).all()
    # a reach for asking is never drawn as an area without turbines
    for v in libraries.values():
        if v["kind"] in ("consultation or assessment reach", "criterion without a distance", "limit at a receptor", "screening level or reach"):
            assert not libraries.can_be_tried(v)
    with pytest.raises(ProjectError, match="only widens what the page asks about"):
        baselines.try_value(project, "airfield", "uk_aerodrome_30")
    # taken as the user's own working value: only now does it take land
    register.put(project, {"name": "x", "limit": "conditional", "form": "project", "set_by": "developer"})
    got = baselines.take_value(project, "house", "wbg_setback")
    row = next(r for r in baselines.assessment(project)[0]["categories"] if r["key"] == "house")
    assert row["distance_kind"] == assume.USER and "paragraph 60" in row["distance_source"] and row["distances_m"] == [round(got["value_m"], 1)]


def test_a_rule_of_a_country_is_entered_by_the_user_with_where_it_is_written(project):
    d = {"country": "Nowhere", "law": "Water Act (invented)", "section": "section 12", "says": "No building near a stream.", "value": 45, "category": "stream", "measured": "from the bank", "exempt": "nobody found", "checked": "2026-12-20", "how": "an official page"}
    for k, says in (("section", "Section or clause"), ("exempt", "who is exempt"), ("checked", "2026-12-24"), ("how", "How it was read")):
        with pytest.raises(bl.BaselineError, match=says):
            libraries.save_rule({**d, k: ""})
    r = libraries.save_rule(d)
    assert libraries.rules() == [r] and "exempt: nobody found" in libraries.rule_source(r)
    libraries.drop_rule(r["id"])
    assert libraries.rules() == []


# ---------- how far something is asked about ----------

def test_the_reaches_are_starting_values_that_a_profile_can_change(project):
    assert {k: v[1] for k, v in libraries.REACHES.items()} == {"airfield": 30.0, "radar": 15.0, "weather_radar": 45.0, "protected_area": 20.0, "nest": 10.0}
    b = site.baseline()
    near = {r["id"]: r for r in libraries.within(b)}
    assert set(near) == {"P1", "A1", "M1", "N1"} and near["M1"]["reach"] == "weather_radar" and near["A1"]["km"] == 0
    assume.save_profile("Nowhere 2026", {"reach.airfield": 12, "distance.quarry": 250}, "Nowhere", kinds={}, sources={})
    baselines.start_desk(project, dk.read_answer(ANSWER), log=quiet)
    assert any(r["name"].startswith("Far airstrip") for r in baselines.assessment(project)[0]["reach"]) is True
    baselines.set_reach(project, "airfield", 5)
    assert not any(r["name"].startswith("Far airstrip") for r in baselines.assessment(project)[0]["reach"])
    baselines.use_profile(project, "nowhere-2026")
    assert baselines.settings(project)["reach"] == {"airfield": 12.0} and project.s["layout"]["baseline_buffers"]["quarry"] == 250


def test_the_open_map_is_asked_no_further_than_the_two_kinds_may_reach(project):
    q = dk.question(baselines._area(project))
    lat = lambda kind: max(float(m.group(1)) - float(m.group(0).split("(")[-1].split(",")[0]) for m in re.finditer(kind + r"[^;]*?\([-\d.]+,[-\d.]+,([-\d.]+),[-\d.]+\);", q))  # noqa: E731
    one = terrain.metres_per_degree(demo.LAT)[1] / 1000.0
    area = lat("building") * one - 4.0
    assert lat("aeroway") * one - area == pytest.approx(60.0, abs=0.2) and lat("nature_reserve") * one - area == pytest.approx(40.0, abs=0.2) and lat("military") * one - area == pytest.approx(4.0, abs=0.2)
    assert set(dk.FAR_KM) == {"airfields", "protected areas"} and dk.FAR_KM == libraries.MAP_KM
