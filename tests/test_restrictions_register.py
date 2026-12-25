"""The restrictions register: one record a restriction, one file, its revisions, and nothing lost of an older project. Everything here
is invented: the site lies in the open ocean, and no office, paper or distance is real."""
import copy
import csv
import io
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import baselines, demo, gis, register, sitecheck  # noqa: E402
from bohemian_wind.environment import baseline as bl  # noqa: E402
from bohemian_wind.environment import baseline_study as bs  # noqa: E402
from bohemian_wind.environment import desk_baseline as dk  # noqa: E402
from bohemian_wind.environment import invented_site as site  # noqa: E402
from bohemian_wind.environment import restrictions as R  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

ANSWER = Path(__file__).with_name("invented_map_answer.json")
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
    """A finished invented project with a desk baseline."""
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map"):
        p.run(s, log=quiet)
    baselines.start_desk(p, answer=dk.read_answer(ANSWER), log=quiet)
    p.run("layout", log=quiet)
    return p.folder


@pytest.fixture
def project(built, tmp_path) -> Project:
    shutil.copytree(built, tmp_path / "ridge")
    return Project.open(tmp_path / "ridge")


def older(project, n=3) -> list:
    """Three stated distances as version 0.7.0-dev kept them with the settings of a project, and no register."""
    its = [i for i in project.baseline().items if i.name][:n]
    rows = [{"id": f"S{k}", "place": i.name, "feature": i.id, "kind": i.kind, "coords": json.loads(json.dumps(i.coords)), "distance_m": m, "who": who, "role": role, "date": "2026-10-05", "document": doc, "species": ""}
            for k, (i, m, who, role, doc) in enumerate(zip(its, (5200.0, 700.0, 450.0), ("Heritage office (invented)", "", "A neighbour (invented)"), ("authority", "developer", "neighbour"), ("Letter 12", "Public notice", "")), 1)]
    project.s["study"] = {"stated": copy.deepcopy(rows)}
    project.save()
    return rows


def cells_of(rows, grid) -> dict:
    """The cells each stated distance rules out, as 0.7.0-dev worked them out."""
    out = {}
    for s in rows:
        m = np.zeros(grid.shape, bool)
        got = bl.window_mask(bl.Item("stated", "", s["kind"], s["coords"], "other", s["id"]), grid, s["distance_m"])
        if got is not None:
            m[got[0], got[1]] = got[2]
        out[s["id"]] = m
    return out


# ---------- the lists ----------

def test_the_fixed_lists_hold_what_the_guide_says():
    assert (len(R.LIMITS), len(R.FORMS), len(R.SET_BY), len(R.MATURITY), len(R.STATUS), len(R.STAGES), len(R.DOMAINS), len(R.FROM), len(R.TO)) == (11, 10, 6, 4, 3, 16, 15, 5, 5)
    assert set(R.DOMAIN_OF) == {c.key for c in bl.CATEGORIES} and set(R.DOMAIN_OF.values()) <= set(R.DOMAINS)
    assert len({k for k, *_ in R.FIELDS}) == len(R.FIELDS) == len({c for _, c, _ in R.FIELDS})
    assert set(R.empty()) - {"shapes"} == set(R.KEYS)
    assert len({c[:10] for _, c, _ in R.FIELDS}) == len(R.FIELDS)                    # a shapefile keeps ten letters of a name


def test_the_invented_site_has_one_entry_for_every_limit_and_every_form():
    rows = site.records()
    assert {r["limit"] for r in rows} == set(R.LIMITS) and {r["form"] for r in rows} == set(R.FORMS)
    assert {r["set_by"] for r in rows} >= {"authority", "specialist", "promise", "financier", "developer"} and {r["status"] for r in rows} == set(R.STATUS)
    assert all(r["domain"] for r in rows)


# ---------- an older project ----------

def test_three_stated_distances_of_an_older_project_become_three_records_and_the_land_is_the_same(project):
    rows = older(project)
    before = (project.folder / "project.json").read_bytes()
    p = Project.open(project.folder)
    a, land, b = baselines.assessment(p)
    recs = register.records(p)
    assert [r["id"] for r in recs] == ["S1", "S2", "S3"]
    assert [(r["limit"], r["form"], r["value"], r["from"], r["to"], r["status"]) for r in recs] == [("no_turbine", "distance", s["distance_m"], "tower", "nearest", "active") for s in rows]
    assert [(r["set_by"], r["maturity"]) for r in recs] == [("authority", "proposal"), ("promise", "agreed"), ("promise", "proposal")]
    assert [(r["paper"], r["date"], r["office"]) for r in recs] == [("Letter 12", "2026-10-05", "Heritage office (invented)"), ("Public notice", "2026-10-05", "the developer, in public"), ("", "2026-10-05", "A neighbour (invented)")]
    # the land, cell by cell, as 0.7.0-dev counted it
    old = cells_of(rows, land.grid)
    for k, m in old.items():
        assert (land.stated[k] == m).all()
    free = land.inside & ~land.edge & (land.n_cats == 0) & ~np.any(list(old.values()), axis=0)
    assert (land.left == free).all() and free.any()
    # the first finding, in the words of 0.7.0-dev
    by = bs.check_stated(rows, next(x for x in baselines.layouts_of(p) if x["now"])["turbines"], land.grid.to_xy)
    assert a["findings"][0]["text"] == bs.not_kept_text(rows[0], by[0], "the present layout") and by[0]["kept"] is False
    # opening it wrote nothing
    assert (p.folder / "project.json").read_bytes() == before and not register.files(p)


def test_the_first_change_writes_the_file_and_an_older_version_still_finds_its_distances(project):
    rows = older(project)
    left = baselines.assessment(project)[1].left.copy()
    wf = project.wind_field(project.turbine().hub_m, quiet)
    mask = project.land_rules(wf, project.turbine(), quiet)["mask"]
    register.put(project, {"name": "Whole project", "limit": "conditional", "form": "project", "set_by": "authority", "office": "Nature office (invented)", "paper": "Permit 1", "maturity": "condition"})
    p = Project.open(project.folder)
    assert len(register.files(p)) == 1 and register.parse_name(register.files(p)[0][1].name)["rev"] == 1
    assert [r["id"] for r in register.records(p)] == ["S1", "S2", "S3", "R1"]
    # an entry about the whole project takes no land, and the plain distances stand where 0.7.0-dev looks for them, unchanged
    assert (baselines.assessment(p)[1].left == left).all()
    assert (p.land_rules(wf, p.turbine(), quiet)["mask"] == mask).all()
    held = p.s["study"]["stated"]
    assert [(s["id"], s["place"], s["feature"], s["kind"], s["distance_m"], s["who"], s["role"], s["date"], s["document"]) for s in held] == \
           [(s["id"], s["place"], s["feature"], s["kind"], s["distance_m"], s["who"], s["role"], s["date"], s["document"]) for s in rows]
    assert json.dumps(held[0]["coords"]) == json.dumps(rows[0]["coords"])


def test_an_older_version_that_forgets_the_file_frees_no_land(project):
    older(project)
    i = next(i for i in project.baseline().items if i.kind == "polygon")
    register.put(project, {"features": i.id, "limit": "no_works", "form": "outline", "set_by": "authority", "office": "Office (invented)"})
    left = baselines.assessment(project)[1].left.copy()
    d = project.s["study"]
    d.pop("register")                                            # 0.7.0-dev keeps only the lines it knows
    d["stated"][1]["distance_m"] = 900.0                         # and its user made one distance larger
    project.save()
    p = Project.open(project.folder)
    assert [r["id"] for r in register.records(p)] == ["S1", "S2", "S3", "R1"] and register.records(p)[1]["value"] == 900.0
    now = baselines.assessment(p)[1].left
    assert not (now & ~left).any()


# ---------- the file ----------

def test_a_record_changed_twice_can_be_read_as_it_was_with_the_dates(project):
    r = register.put(project, {"name": "Old graves", "lat": demo.LAT, "lon": demo.LON, "limit": "no_works", "form": "distance", "value": 100, "set_by": "authority", "office": "Heritage office (invented)", "paper": "Letter 1"})
    register.put(project, {"id": r["id"], "value": 150, "paper": "Letter 2"})
    register.put(project, {"id": r["id"], "value": 200, "paper": "Permit 4", "maturity": "condition"})
    was = register.earlier(project, r["id"])
    assert [w["what"] for w in was] == ["added", "changed", "changed"] and was[0]["was"] is None
    assert [(w["was"]["value"], w["was"]["paper"], w["was"]["maturity"]) for w in was[1:]] == [(100.0, "Letter 1", "proposal"), (150.0, "Letter 2", "proposal")]
    assert all(len(w["at"]) >= 19 and w["at"][:4].isdigit() for w in was)
    assert len(register.files(project)) == 1 and register.records(project)[0]["value"] == 200.0


def test_a_milestone_ends_a_revision_and_it_stays_as_it_is(project):
    r = register.put(project, {"name": "Old graves", "lat": demo.LAT, "lon": demo.LON, "limit": "no_works", "form": "distance", "value": 100, "set_by": "developer"})
    with pytest.raises(ProjectError, match="Name the milestone"):
        register.close_milestone(project, " ")
    got = register.close_milestone(project, "Scoping", 5)
    first = register.files(project)[0][1]
    frozen = first.read_bytes()
    assert got["rev"] == 2 and register.load_file(first)["milestone"]["name"] == "Scoping" and register.load_file(first)["milestone"]["stage"] == 5
    register.put(project, {"id": r["id"], "value": 120})
    register.drop(project, r["id"], "asked for twice")
    assert first.read_bytes() == frozen
    h = register.history(project)
    assert [(x["rev"], x["records"], x["now"]) for x in h] == [(1, 1, False), (2, 0, True)] and h[0]["milestone"]["name"] == "Scoping"
    assert [w["what"] for w in register.earlier(project, r["id"])] == ["added", "changed", "taken out"]
    # an ID is never given twice
    again = register.put(project, {"name": "Another", "lat": demo.LAT, "lon": demo.LON, "limit": "no_works", "form": "distance", "value": 10, "set_by": "developer"})
    assert again["id"] == "R2"
    with pytest.raises(ProjectError, match="not given twice"):
        register.put(project, {"id": "R1", "name": "x", "lat": 0, "lon": 0, "limit": "no_works", "form": "distance", "value": 1, "set_by": "developer"})


def test_a_register_that_cannot_be_read_is_an_error_and_never_an_empty_one(project):
    register.put(project, {"name": "Old graves", "lat": demo.LAT, "lon": demo.LON, "limit": "no_works", "form": "distance", "value": 100, "set_by": "developer"})
    f = register.files(project)[0][1]
    kept = f.read_bytes()
    f.write_text("{", encoding="utf-8")
    with pytest.raises(ProjectError, match="could not be read"):
        baselines.assessment(Project.open(project.folder))
    f.unlink()
    with pytest.raises(ProjectError, match="put the file back"):
        project.restrictions()
    f.write_bytes(kept)
    assert len(project.restrictions()) == 1


def test_a_file_changed_outside_the_program_is_taken_in(project):
    older(project)
    register.put(project, {"id": "S1", "paper": "Letter 13"})
    f = register.files(project)[0][1]
    d = json.loads(f.read_text(encoding="utf-8"))
    d["features"][0]["properties"]["value"] = 5400
    f.write_text(json.dumps(d), encoding="utf-8")
    p = Project.open(project.folder)
    a, land, _ = baselines.assessment(p)
    assert a["restrictions"][0]["value"] == 5400.0 and p.s["study"]["stated"][0]["distance_m"] == 5400.0


def test_the_written_file_opens_in_a_gis_with_every_field(tmp_path, project):
    b = site.baseline()
    for r in site.records(b):
        register.put(project, {**{k: v for k, v in r.items() if k not in ("features",)}, "shapes": [{**s, "feature": ""} for s in r["shapes"]]})
    f = register.files(project)[0][1]
    d = json.loads(f.read_text(encoding="utf-8"))
    cols = [c for _, c, _ in R.FIELDS]
    assert len(d["features"]) == 22 and all(set(cols) <= set(x["properties"]) for x in d["features"])
    assert all(isinstance(v, (str, int, float, type(None))) for x in d["features"] for v in x["properties"].values())
    back = register.load_file(f)["records"]
    assert [r["id"] for r in back] == [f"R{k}" for k in range(1, 23)]
    for a, c in zip(back, site.records(b)):
        assert {k: v for k, v in a.items() if k not in ("features", "shapes")} == {k: v for k, v in c.items() if k not in ("features", "shapes")}
        assert json.dumps([s["coords"] for s in a["shapes"]]) == json.dumps([s["coords"] for s in c["shapes"]])


def test_gdal_the_reader_of_qgis_opens_the_file(tmp_path):
    ogr = pytest.importorskip("pyogrio")                         # only where this computer has it
    f = tmp_path / "20261201_INVENT_Restrictions_Rev01.geojson"
    register.write_file(f, {"begun": "2026-12-01", "milestone": None, "ids": [], "records": site.records(), "changes": []})
    info = ogr.read_info(f)
    assert info["features"] == 22 and {c for _, c, _ in R.FIELDS} <= set(info["fields"]) and "4326" in str(info["crs"])


# ---------- the ways in ----------

def test_a_table_is_taken_whole_or_not_at_all(tmp_path, project):
    fid = next(i for i in project.baseline().items if i.kind == "point").id
    head = "name,feature,limited,form,value,set_by,office,paper,paper_date,measured_from\n"
    good = tmp_path / "good.csv"
    good.write_text(head + f"Shrine,{fid},no turbine,distance,800,an authority,Heritage office (invented),Letter 3,2026-10-05,the blade tip in plan\nGate,,no works at all,distance,20,the developer's working value,,,,\n".replace("Gate,,", "Gate,,"), encoding="utf-8")
    with pytest.raises(ProjectError, match="row 2 .Gate..*has a place"):
        register.bring(project, good)
    assert not register.files(project) and not register.records(project)
    good.write_text(head + f"Shrine,{fid},no turbine,distance,800,an authority,Heritage office (invented),Letter 3,2026-10-05,the blade tip in plan\n", encoding="utf-8")
    assert register.bring(project, good) == {"new": 1, "changed": 0, "records": 1}
    r = register.records(project)[0]
    assert (r["from"], r["features"], r["value"], r["maturity"]) == ("tip_plan", [fid], 800.0, "proposal")
    # what was written out can be brought back: the same IDs are corrected, not added
    out = register.write_out(project, tmp_path / "out")
    back = tmp_path / "out" / "restrictions.geojson"
    d = json.loads(back.read_text(encoding="utf-8"))
    d["features"][0]["properties"]["value"] = 900
    back.write_text(json.dumps(d), encoding="utf-8")
    assert {f["file"] for f in out["files"]} >= {"restrictions.csv", "restrictions.geojson"}
    assert register.bring(project, back) == {"new": 0, "changed": 1, "records": 1}
    assert register.records(project)[0]["value"] == 900.0


def test_shapefiles_and_the_empty_table_can_be_brought(tmp_path, project):
    ring = [(demo.LAT, demo.LON), (demo.LAT + 0.01, demo.LON), (demo.LAT + 0.01, demo.LON + 0.01), (demo.LAT, demo.LON)]
    f = gis.GFeature("polygon", [ring], {"name": "Drawn by the office", "limited": "no works at all", "form": "outline", "set_by": "an authority", "office": "Nature office (invented)"})
    gis.write_shapefile(tmp_path / "zone", "polygon", [f], [(k, "C", 80, 0) for k in f.props], gis.GEOGRAPHIC)
    import zipfile
    with zipfile.ZipFile(tmp_path / "zone.zip", "w") as z:
        for q in tmp_path.glob("zone.*"):
            if q.suffix != ".zip":
                z.write(q, q.name)
    assert register.bring(project, tmp_path / "zone.zip")["new"] == 1
    head = next(csv.reader(io.StringIO(register.template_csv())))
    assert head[:len(R.FIELDS)] == [c for _, c, _ in R.FIELDS]
    ex = tmp_path / "example.csv"
    ex.write_text(register.template_csv(example=True), encoding="utf-8-sig")
    back = register.read_table(ex, site.baseline())
    assert [{**r, "shapes": json.dumps(r["shapes"])} for r in back] == [{**r, "shapes": json.dumps(r["shapes"])} for r in site.records()]


@pytest.mark.parametrize("d, says", [
    ({"form": "distance", "limit": "no_turbine", "set_by": "authority", "office": "x"}, "Give the distance"),
    ({"form": "distance", "limit": "no_turbine", "value": 5, "set_by": "authority"}, "the office of the authority"),
    ({"form": "distance", "limit": "no_turbine", "value": 5, "set_by": "law", "paper": "An act"}, "the section"),
    ({"form": "distance", "limit": "no_turbine", "value": 5, "set_by": "developer", "status": "superseded"}, "Name the paper that replaced it"),
    ({"form": "distance", "limit": "nothing", "value": 5, "set_by": "developer"}, "What is limited"),
    ({"form": "corridor", "limit": "no_turbine", "value": 5, "set_by": "developer"}, "runs along a line"),
    ({"form": "window", "limit": "operating", "set_by": "developer"}, "needs months"),
    ({"form": "distance", "limit": "no_turbine", "value": 5, "set_by": "developer", "until": "soon"}, "2026-12-24"),
])
def test_what_is_missing_is_said_in_words_a_person_can_act_on(d, says):
    with pytest.raises(bl.BaselineError, match=says):
        R.read({"name": "A place", "lat": 1, "lon": 1, **d})


def test_not_known_is_never_a_zero():
    r = R.read({"name": "Beacon", "lat": 1, "lon": 1, "limit": "no_turbine", "form": "distance", "value": 0, "known": "no", "ask": "Air office (invented)", "set_by": "authority", "office": "Air office (invented)"})
    assert r["value"] is None and not r["known"] and R.rule_text(r) == "Distance not known: ask (Air office (invented))" and not R.kept_by_layout(r)
    assert register.words(r)["value"] is None and register.words(r)["value_known"] == "no"


# ---------- tests 2, 6, 14 and 17 of the guide ----------

def test_a_restriction_added_changed_or_removed_leaves_the_baseline_as_it_is(project):
    folder = project.folder / "constraints"
    def marks():
        return {f.name: f.read_bytes() for f in folder.glob("*Baseline*")}
    was, items = marks(), copy.deepcopy(project.baseline().items)
    fid = items[0].id
    r = register.put(project, {"features": fid, "limit": "no_turbine", "form": "distance", "value": 700, "set_by": "authority", "office": "Office (invented)"})
    register.put(project, {"id": r["id"], "value": 800})
    register.close_milestone(project, "Scoping")
    register.drop(project, r["id"])
    assert marks() == was and project.baseline().items == items


def test_two_papers_on_one_feature_stay_and_the_strictest_active_one_governs(project):
    it = next(i for i in project.baseline().items if i.kind == "point" and i.name)
    entry = lambda m, paper, day, **k: register.put(project, {"features": it.id, "limit": "no_turbine", "form": "distance", "value": m, "set_by": "authority", "office": "Heritage office (invented)", "paper": paper, "date": day, **k})  # noqa: E731
    far, near = entry(3000, "Letter 1", "2026-01-10"), entry(1000, "Letter 2", "2026-11-20")
    a, land, _ = baselines.assessment(project)
    assert [r["id"] for r in a["restrictions"]] == [far["id"], near["id"]]
    assert not (land.stated[near["id"]] & ~land.stated[far["id"]]).any()                # the newer date alone changes nothing: both hold
    alone = land.left.copy()
    # settling takes a person and a paper
    with pytest.raises(ProjectError, match="Name the paper"):
        register.settle(project, far["id"], "superseded")
    register.settle(project, far["id"], "superseded", "Letter 2 (invented)")
    a, land, _ = baselines.assessment(project)
    assert [r["status"] for r in a["restrictions"]] == ["superseded", "active"] and far["id"] not in land.stated
    assert (land.left & ~alone).any() and not (alone & ~land.left).any()
    assert register.earlier(project, far["id"])[-1]["what"] == "settled"


def test_a_disputed_one_is_kept_by_the_layout_and_the_land_is_shown_both_ways(project):
    it = next(i for i in project.baseline().items if i.kind == "point" and i.name)
    r = register.put(project, {"features": it.id, "limit": "no_turbine", "form": "distance", "value": 3000, "set_by": "authority", "office": "Heritage office (invented)", "status": "disputed"})
    a, land, _ = baselines.assessment(project)
    assert R.kept_by_layout(register.records(project)[0]) and a["left_without_disputed_km2"] > a["left_km2"]
    assert a["left_without_disputed_km2"] - a["left_km2"] == pytest.approx(land.km2(land.freed_by_stated(r["id"])), abs=2e-4)
    assert any(o["key"] == "restr_disputed" for o in a["open"])


def test_an_approval_past_its_date_is_marked_and_stays():
    b, rows = site.baseline(), site.records()
    a, _ = bs.assess(b, site.TIP, site.ROTOR, held=rows, today=site.DAY)
    by = {r["id"]: r for r in a["restrictions"]}
    assert (by["R21"]["time"], by["R18"]["time"], by["R1"]["time"]) == ("past its date", "ends soon", "in force")
    assert by["R18"]["days"] == 76 and a["register"]["past"] == ["R21"] and a["register"]["soon"] == ["R18"]
    a, _ = bs.assess(b, site.TIP, site.ROTOR, held=rows, today=site.DAY, soon_days=30)
    assert a["register"]["soon"] == [] and a["register"]["past"] == ["R21"]
    assert [o["key"] for o in a["open"] if o["key"].startswith("restr_past")]


def test_a_condition_on_the_whole_project_takes_no_land():
    b, rows = site.baseline(), site.records()
    r = next(r for r in rows if r["id"] == "R21")
    with_, without = (bs.assess(b, site.TIP, site.ROTOR, held=q, today=site.DAY)[1].left for q in (rows, [x for x in rows if x["form"] != "project"]))
    assert (with_ == without).all() and R.place_text(r) == "the whole project" and r["features"] == [] and r["shapes"] == []


def test_a_rerun_keeps_the_earlier_revision_with_its_date(project):
    register.put(project, {"name": "Whole project", "limit": "conditional", "form": "project", "set_by": "developer"})
    register.close_milestone(project, "Draft assessment received")
    baselines.write(project)
    baselines.write(project)
    h = register.history(project)
    assert len(h) == 2 and h[0]["milestone"]["date"] == f"{date.today():%Y-%m-%d}" and all(x["begun"] for x in h)


def test_agreed_in_writing_also_says_agreed():
    r = R.read({"name": "A", "lat": 1, "lon": 1, "limit": "no_turbine", "form": "distance", "value": 5, "set_by": "promise", "asked": "agreed in writing"})
    assert r["maturity"] == "agreed"


# ---------- the command line and the assistant ----------

def test_the_command_line_and_the_tool_read_the_same_register(tmp_path, project):
    from bohemian_wind import __main__ as program
    from bohemian_wind import toolbox
    register.put(project, {"name": "Beacon", "lat": demo.LAT, "lon": demo.LON, "limit": "no_turbine", "form": "distance", "known": "no", "ask": "Air office (invented)", "set_by": "authority", "office": "Air office (invented)", "domain": "08"})
    said = []
    assert register.main(["list", str(project.folder)], said.append) == 0 and any("Beacon" in s for s in said)
    said.clear()
    assert register.main(["check", str(project.folder)], said.append) == 0 and "Distance not known: ask Air office (invented)" in said[0]
    assert program.main(["restrictions", "write", str(project.folder), "--out", str(tmp_path / "w")]) == 0 and (tmp_path / "w" / "restrictions.csv").is_file()
    got = toolbox.run("restrictions_register", {"project": str(project.folder)}, out=tmp_path / "t", log=quiet)["result"]
    assert got["data"]["entries"][0]["name"] == "Beacon" and "1 with a value not known" in got["headline"]
    for word in ("compliant", "approved", "cleared", "passed"):
        assert word not in json.dumps(got).lower()
