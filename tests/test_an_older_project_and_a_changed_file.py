"""A project with runs of 0.8.0-dev or before, which kept no marks of what they rested on, and a file that is changed afterwards.

Found on 1 January 2027 in an independent test. In the project of December every price went up by 30 %, and the button that brings everything up to date was
pressed once: the design gave 78.6 a MWh, *Yearly cash flow* and *What moves the cost of energy* went on with 58.4 and a green dot, and the report on the works
held both. The SHA-256 of the cost table stood in those runs all the time, and nobody looked at it. Everything here is invented."""
import csv
import json
import os
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("docx")
from bohemian_wind import demo, land, layouts, methods, reporting, sitecheck, standing, terrain, toolbox, workflows  # noqa: E402
from bohemian_wind.economics import record  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.reports import works  # noqa: E402
from bohemian_wind.toolbox.sitecheck import example_answer  # noqa: E402
from test_works_report import chain_run, words  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
COSTS = ("design_chain", "cash_flow", "economics_study")
CHANGED = {"site_check": ("buildings", "buildings_file"), "scenarios": ("terms", "status_words"), "compare_projects": ("line_km",), "collector_network": ("project",), "grid_connection": ("project",)}


def boundary(p, east=1.0) -> Path:
    """A rectangle round the turbines. east: how much of its eastern half it has."""
    q = p.result("layout")["positions"]
    s, n, w, e = min(x["lat"] for x in q) - 0.01, max(x["lat"] for x in q) + 0.01, min(x["lon"] for x in q) - 0.01, max(x["lon"] for x in q) + 0.01
    e = (w + e) / 2 + east * (e - w) / 2
    f = p.folder / "constraints" / "boundary.geojson"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "Site"}, "geometry": {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}}]}), encoding="utf-8")
    return f


def prices(p, by: float) -> None:
    f = p.folder / "my_costs.csv"
    with open(f, encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    for r in rows:
        r.update({k: f"{float(r[k]) * by:.12g}" for k in ("amount", "low", "high") if r.get(k)})
    with open(f, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def as_0_8_0_left_it(folder) -> None:
    """The records and the project file as that version wrote them: no marks, no number of a method, no terms of the project, and none of the inputs that came later."""
    for f in [*(folder / "tools").glob("*/run.json"), *(folder / "tools").glob("design_chain_*/*/run.json")]:
        r = json.loads(f.read_text(encoding="utf-8"))
        for k in ("method", "rests_on", "result_mark", "question"):
            r.pop(k, None)
        for k in CHANGED.get(r["tool"], ()):
            r["inputs"].pop(k, None)
        r["versions"]["bohemian_wind"] = "0.8.0-dev"
        f.write_text(json.dumps(r), encoding="utf-8")
    s = json.loads((folder / "project.json").read_text(encoding="utf-8"))
    s.pop("economics", None)
    (folder / "project.json").write_text(json.dumps({**s, "version": "0.8.0-dev"}), encoding="utf-8")


@pytest.fixture(scope="module")
def today(tmp_path_factory) -> Path:
    """The project with a run of every kind of tool that the changes touch, as this version leaves it."""
    p = demo.open_or_create(tmp_path_factory.mktemp("older") / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        if not p.result(step):
            p.run(step, log=quiet)
    p.update("layout", {"boundary_file": p.rel(boundary(p))})
    for step in ("layout", "environment"):
        p.run(step, log=quiet)
    chain_run(p, costs=True)
    p.update("economics", {"costs": str(p.folder / "my_costs.csv"), "tariff_per_mwh": 70})
    layouts.save(p, "As it is")
    layouts.save(p, "The same again")
    answer = p.folder / "map_answer_kept.json"
    answer.write_text(json.dumps(example_answer(p.s["site"]["lat"], p.s["site"]["lon"])), encoding="utf-8")
    parcels = land.invented(p.folder / "parcels.geojson", terrain.Grid.load(p.folder / "terrain" / "grid.npz").to_latlon)
    for i, (key, more) in enumerate((("cost_table", {}), ("cash_flow", {}), ("economics_study", {}), ("site_check", {"map": "file", "map_file": str(answer), "terrain": "flat", "draw": False}), ("parcels", {"parcels": str(parcels)}),
                                     ("scenarios", {"parcels": str(parcels)}), ("compare_projects", {}), ("decision_record", {}))):
        toolbox.run(key, {**workflows.prefill(p, key), **more}, out=p.folder / "tools" / f"{key}_20260102-0000{i:02d}", log=quiet)
    return p.folder


@pytest.fixture
def older(today, tmp_path):
    """A copy for each test, with its runs as 0.8.0-dev would have left them."""
    shutil.copytree(today, tmp_path / "Demo Ridge")
    as_0_8_0_left_it(tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


def why(p) -> dict:
    return {r["key"]: r["why"] for r in standing.listing(p) if r["state"] != "none"}


def cost_in(p, tool) -> float:
    got = standing.now(p).run_of(tool)
    return round(standing.whole(got[1])["result"]["data"]["cost_of_energy"], 6)


# ---------- a file that was changed ----------

def test_dearer_prices_take_every_cost_of_an_older_project_along_and_one_press_gives_one_cost(older):
    before = {q.name: (q / "run.json").read_bytes() for q in (older.folder / "tools").iterdir()}
    was = cost_in(older, "cash_flow")
    prices(older, 1.3)
    gone = why(older)
    for tool in ("design_chain", "cost_table", "cash_flow", "economics_study", "compare_projects"):
        assert "Your cost table: my_costs.csv has changed since." in gone[tool], (tool, gone[tool])
    done = standing.update(older, log=quiet)
    assert not done["failed"] and not {k: v for k, v in why(older).items() if v}
    one = {cost_in(older, t) for t in COSTS} | {round(record.of(older)["cost_of_energy"], 6)}
    assert len(one) == 1 and one.pop() > 1.2 * was
    assert all((older.folder / "tools" / n / "run.json").read_bytes() == b for n, b in before.items())               # each earlier run is there as it was
    text = words(works.works_costs(older, older.folder / "w.docx"))
    assert f"{was:,.1f}" not in text and f"{cost_in(older, 'cash_flow'):,.1f}" in text


def test_a_boundary_that_was_cut_in_half_takes_the_site_check_along(older):
    was = standing.whole(standing.now(older).run_of("site_check")[1])["result"]["data"]["site_km2"]
    boundary(older, east=0.0)
    gone = why(older)
    assert "Site boundary: boundary.geojson has changed since." in gone["site_check"] and gone["layout"]
    standing.bring(older, "site_check", log=quiet)
    got = standing.now(older).run_of("site_check")
    assert not got[2] and standing.whole(got[1])["result"]["data"]["site_km2"] == pytest.approx(was / 2, rel=0.03)


def test_a_file_that_is_as_it_was_and_one_that_is_gone_are_no_reason(older):
    assert not any("has changed since" in w for ws in why(older).values() for w in ws)
    (older.folder / "map_answer_kept.json").unlink()
    assert not any("has changed since" in w for ws in why(older).values() for w in ws)


def test_another_file_of_the_project_in_the_same_place_is_told(older):
    new = older.folder / "constraints" / "another.geojson"
    new.write_text((older.folder / "constraints" / "boundary.geojson").read_text(encoding="utf-8").replace('"Site"', '"Site two"'), encoding="utf-8")
    older.update("layout", {"boundary_file": older.rel(new)})
    assert "Site boundary: the project has another file for it now, or none." in why(older)["site_check"]


def test_homes_that_were_added_take_an_older_search_for_a_layout_along(older):
    """It kept the folder of the project and no word on the homes in it: the layout takes the same, and is out of date for them."""
    f = older.folder / "tools" / "cost_table_20260102-000000" / "run.json"
    d = older.folder / "tools" / "layout_search_20260102-000000"
    d.mkdir()
    (d / "run.json").write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "tool": "layout_search", "at": older.result("environment")["at"], "folder": str(d), "inputs": {"project": str(older.folder)}, "input_files": {}}), encoding="utf-8")
    assert not why(older)["layout_search"]
    homes = older.folder / "homes.csv"
    q = older.result("layout")["positions"][0]
    homes.write_text(f"name,latitude,longitude\nA,{q['lat'] + 0.004},{q['lon']}\n", encoding="utf-8")
    older.update("layout", {"receptors_file": str(homes)})
    assert why(older)["layout_search"] == ["It rests on “Layout and energy”, which is out of date."] or "“Layout and energy”" in " ".join(why(older)["layout_search"])


# ---------- a run without marks and a later one with them ----------

def test_a_run_without_marks_never_comes_before_a_later_one_with_marks(older):
    table, out = older.folder / "my_costs.csv", older.folder / "tools" / "cash_flow_20270102-000000"
    as_it_was = table.read_bytes()
    prices(older, 1.3)
    toolbox.run("cash_flow", workflows.again(older, "cash_flow"), out=out, log=quiet)
    table.write_bytes(as_it_was)                                             # the older run rests on these very prices again, and says nothing of the rest
    got = standing.now(older).run_of("cash_flow")
    assert Path(got[0]) == out and got[2]
    standing.update(older, log=quiet)
    assert not standing.now(older).run_of("cash_flow")[2] and cost_in(older, "cash_flow") == cost_in(older, "design_chain")


# ---------- the lengths a cost stands on ----------

def test_a_cost_on_rough_lengths_follows_the_design_that_lays_out_the_roads(today, tmp_path):
    """A cost tool that ran before the first design stood on rough lengths, and stayed there with a green dot after it."""
    shutil.copytree(today, tmp_path / "Demo Ridge")
    p = Project.open(tmp_path / "Demo Ridge")
    chain = next((p.folder / "tools").glob("design_chain_*"))
    aside = tmp_path / chain.name
    shutil.move(chain, aside)
    with open(p.folder / "my_costs.csv", encoding="utf-8-sig", newline="") as fh:
        rows = [{**r, "per": r["per"] if r["per"] in ("MW", "turbine", "km of road", "km of cable") else "in all"} for r in csv.DictReader(fh) if r["group"] == "capital"]
    with open(p.folder / "my_costs.csv", "w", encoding="utf-8", newline="") as fh:         # nobody knows the line and the foundations yet
        w = csv.DictWriter(fh, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for f in (p.folder / "tools").glob("cash_flow_*"):
        shutil.rmtree(f)
    toolbox.run("cash_flow", workflows.prefill(p, "cash_flow"), out=p.folder / "tools" / "cash_flow_20270102-000000", log=quiet)
    assert not why(p)["cash_flow"] and cost_in(p, "cash_flow") == round(record.of(p)["cost_of_energy"], 6) and record.of(p)["lengths"] == "rough lengths"
    shutil.move(aside, chain)
    standing.update(p, log=quiet)
    assert record.of(p)["lengths"] == "routed lengths" and {cost_in(p, t) for t in COSTS} == {round(record.of(p)["cost_of_energy"], 6)}
    assert not [ws for ws in why(p).values() if ws]


def test_a_design_with_a_turbine_that_has_no_road_gives_no_older_cost_its_lengths(older, monkeypatch):
    """Those lengths are too short. An older cost that took them is out of date, and made anew it stands on rough lengths like the figure at the top of Costs."""
    for f in (older.folder / "tools").glob("design_chain_*/run.json"):
        r = json.loads(f.read_text(encoding="utf-8"))
        r["result"]["data"]["unreached"] = ["T03"]
        f.write_text(json.dumps(r), encoding="utf-8")
    assert any("priced the roads too low" in w for w in why(older)["cash_flow"])
    assert workflows.again(older, "design_chain") and "quantities" not in workflows.again(older, "cash_flow") and "civil_bill" not in workflows.again(older, "cash_flow")


# ---------- results that come out in another way today ----------

def test_each_changed_method_is_named_and_its_runs_are_not_used(older, today):
    gone = why(older)
    said = {"site_check": "one source alone", "scenarios": "another way", "compare_projects": "straight tree", "decision_record": "before it said what is known", "design_chain": "general wind"}
    for tool, text in said.items():
        assert any(w.startswith("An earlier version of the program ") and text in w for w in gone[tool]), (tool, gone[tool])
    assert methods.number("compare_sites") == methods.number("site_check") == 2
    now = Project.open(today)
    assert not [w for ws in why(now).values() for w in ws if "earlier version" in w]                                  # none of it is said of a run of today
    assert not standing.update(older, log=quiet)["failed"] and not [ws for ws in why(older).values() if ws]


def test_no_report_is_written_from_a_site_check_of_an_earlier_version(older):
    st = reporting.status(older, "site_check")
    assert not st["can_create"] and "one source alone" in st["why_not"] and st["again"]["tools"] == [{"key": "site_check", "title": toolbox.title("site_check")}]
    standing.bring(older, "site_check", log=quiet)
    assert reporting.status(older, "site_check")["can_create"] and not reporting.status(older, "site_check")["again"]


def test_a_report_of_an_earlier_version_says_that_the_prices_have_changed_since(older):
    standing.update(older, log=quiet)
    made = reporting.create(older, "works_costs", log=quiet)
    older.s["reports_made"].pop("works_costs")                                # an earlier version noted nothing of what it was written from
    assert not reporting.status(older, "works_costs")["older"]
    prices(older, 1.3)
    assert reporting.status(older, "works_costs")["older"]
    standing.update(older, log=quiet)
    when = older.folder / made["files"][0]
    os.utime(when, (when.stat().st_mtime - 60, when.stat().st_mtime - 60))
    assert reporting.status(older, "works_costs")["older"]


# ---------- what an update gives to a run that it makes anew ----------

def test_an_update_leaves_the_parcels_of_the_project_as_somebody_gave_them_last(older):
    """A tool that is brought up to date is the newest run there is, and nobody gave it anything: the agreements of the parcels do not change by that."""
    signed = older.folder / "agreements.csv"
    signed.write_text("parcel_id,status\nP01,refused\n", encoding="utf-8")
    toolbox.run("parcels", {"project": str(older.folder), "parcels": str(older.folder / "parcels.geojson"), "terms": str(signed)}, out=older.folder / "tools" / "parcels_20270102-000000", log=quiet)
    assert str(land.given(older)[0]["terms"]) == str(signed)
    standing.update(older, log=quiet)
    assert str(land.given(older)[0]["terms"]) == str(signed) and not [ws for ws in why(older).values() if ws]
    assert standing.now(older).run_of("scenarios")[1]["given_at"] < standing.now(older).run_of("scenarios")[1]["at"]


def test_homes_and_closed_ground_that_the_project_gets_later_are_handed_on(today, tmp_path):
    """A run from before the project had its homes, its baseline or its register was made anew without them, and then stood as up to date."""
    shutil.copytree(today, tmp_path / "Demo Ridge")
    p = Project.open(tmp_path / "Demo Ridge")
    homes, out = p.folder / "homes.csv", p.folder / "tools" / "flicker_schedule_20270102-000000"
    q = p.result("layout")["positions"][0]
    homes.write_text(f"name,latitude,longitude\nA,{q['lat'] + 0.004},{q['lon']}\n", encoding="utf-8")
    p.update("layout", {"receptors_file": "", "buildings_file": ""})
    p.run("layout", log=quiet)
    assert "homes" not in workflows.prefill(p, "flicker_schedule")
    marks = standing.Now(p).stamp("flicker_schedule", {"project": str(p.folder), "turbines": str(p.folder / "layout" / "turbines.csv")})
    assert marks["given"]["homes"] is None
    out.mkdir()
    (out / "run.json").write_text(json.dumps({"tool": "flicker_schedule", "at": "2027-01-02 00:00:00", "folder": str(out), "inputs": {"project": str(p.folder), "turbines": str(p.folder / "layout" / "turbines.csv")}, "rests_on": marks, "result": {}}), encoding="utf-8")
    assert not any("has a file for it now" in w for w in why(p)["flicker_schedule"]) and "homes" not in workflows.again(p, "flicker_schedule")
    p.update("layout", {"receptors_file": str(homes)})
    p.run("layout", log=quiet)
    assert any("the project has a file for it now, homes.csv." in w for w in why(p)["flicker_schedule"]), why(p)["flicker_schedule"]
    assert workflows.again(p, "flicker_schedule")["homes"] == str(homes)


def test_ageing_takes_a_search_that_priced_its_layouts_along(today, tmp_path):
    """The search counts the ageing and the years of construction of the project, and has no field for them: its marks did not say so."""
    shutil.copytree(today, tmp_path / "Demo Ridge")
    p = Project.open(tmp_path / "Demo Ridge")
    a = {"project": str(p.folder), "capex_per_mw": 1_200_000.0}
    now = standing.Now(p)
    marks = {t: now.stamp("layout_search", i)["parts"] for t, i in (("priced", a), ("bare", {"project": a["project"]}))}
    p.update("economics", {"ageing_pct": 1.1})
    later = standing.Now(p)
    assert marks["priced"]["amounts"] != later.part("amounts") and "amounts" not in marks["bare"]


def test_a_check_without_the_internet_keeps_what_the_map_said_before(tmp_path, older, monkeypatch):
    """An update asks the public map again. On a day without it, what an earlier check of the same boundary was told is not lost."""
    said = example_answer(older.s["site"]["lat"], older.s["site"]["lon"])
    monkeypatch.setattr(sitecheck, "fetch", lambda *a, **k: json.loads(json.dumps(said)))
    v = {"boundary": str(older.folder / "constraints" / "boundary.geojson"), "map": "download", "buildings": "one", "terrain": "flat", "draw": False}
    first = toolbox.run("site_check", v, out=older.folder / "tools" / "site_check_20270102-000000", log=quiet)["result"]

    def gone(*a, **k):
        raise sitecheck.SiteCheckError("OpenStreetMap could not be reached (no network).")
    monkeypatch.setattr(sitecheck, "fetch", gone)
    again = toolbox.run("site_check", v, out=older.folder / "tools" / "site_check_20270102-000001", log=quiet)["result"]
    assert again["data"]["counts"] == first["data"]["counts"] and any("stands in, kept with an earlier check" in c for c in again["cautions"])
    boundary(older, east=0.5)
    other = toolbox.run("site_check", v, out=older.folder / "tools" / "site_check_20270102-000002", log=quiet)["result"]
    assert not any("stands in" in c for c in other["cautions"]) and any("The map was not asked" in c for c in other["cautions"])
