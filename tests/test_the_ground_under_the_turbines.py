"""The ground under each turbine in six states: signed, in negotiation, unknown, refused, restricted and "needs a check". One record, so that every page, tool and report counts the same.

Until 0.8.0-dev refused land and land that nobody knew anything of were one group, and a turbine inside a restriction counted by its parcel alone. Everything here is invented."""
import json
import re
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import decide, demo, land, landstates, layouts, mapdata, register, standing, toolbox, workflows  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731


def box(q, half=0.0009):
    """A square of about 200 m round a turbine."""
    return [[q["lon"] - half, q["lat"] - half], [q["lon"] + half, q["lat"] - half], [q["lon"] + half, q["lat"] + half], [q["lon"] - half, q["lat"] + half], [q["lon"] - half, q["lat"] - half]]


def parcels(path, rows):
    """rows: [(parcel, owner, what the file says, the turbine it lies round)]."""
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"parcel_id": i, "owner": o, "status": s}, "geometry": {"type": "Polygon", "coordinates": [box(q)]}}
                                                                          for i, o, s, q in rows]}), encoding="utf-8")
    return path


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.open_or_create(tmp_path_factory.mktemp("ground") / "Demo Ridge")
    p.reports_with_runs = False
    for step in ("data", "longterm", "map", "layout"):
        if not p.result(step):
            p.run(step, log=quiet)
    layouts.save(p, "As it is")
    return p.folder


@pytest.fixture
def project(made, tmp_path):
    shutil.copytree(made, tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


SAID = (("P0", "Ann", "lease signed"), ("P1", "Ben", "negotiating"), ("P2", "Cat", ""), ("P3", "Dan", "refused"), ("P4", "Eve", "lease expired"), ("P5", "Fay", "imetiwa saini"), ("P6", "Gus", "signed"), ("P7", "Hal", "signed"))


def land_of(p, at="20260301-000000", rows=None, **more) -> Path:
    pos = p.result("layout")["positions"]
    f = parcels(p.folder / "parcels.geojson", rows or [(i, o, s, pos[k]) for k, (i, o, s) in enumerate(SAID)])
    toolbox.run("parcels", {"project": str(p.folder), "parcels": str(f), **more}, out=p.folder / "tools" / f"parcels_{at}", log=quiet)
    return f


def counts(rec) -> dict:
    return {s: v["turbines"] for s, v in rec["states"].items() if v["turbines"]}


def test_each_turbine_stands_in_one_of_six_states_and_they_add_up(project):
    lay = project.result("layout")
    n, each = len(lay["positions"]), lay["capacity_mw"] / len(lay["positions"])
    assert n > 9
    land_of(project)
    # one signed parcel lies inside a restriction, and so does the one whose owner has refused; another signed one is on hold until somebody has looked
    q3, q6, q7 = (lay["positions"][k] for k in (3, 6, 7))
    for q in (q3, q6):
        register.put(project, {"name": "Old shaft (invented)", "lat": q["lat"], "lon": q["lon"], "limit": "no_turbine", "form": "distance", "value": 120, "set_by": "authority", "office": "Mining office (invented)"})
    register.put(project, {"name": "Reported cave (invented)", "lat": q7["lat"], "lon": q7["lon"], "limit": "hold", "form": "distance", "value": 60, "set_by": "specialist", "office": "A bat expert (invented)"})
    rec = landstates.of(project)
    by = {r["id"]: r for r in rec["turbines"]}
    states = [by[str(q["id"])]["state"] for q in lay["positions"]]
    assert states[:8] == ["signed", "in negotiation", "unknown", "restricted", "needs a check", "needs a check", "restricted", "needs a check"] and set(states[8:]) == {"needs a check"}      # the last ones stand on no parcel
    assert sum(v["turbines"] for v in rec["states"].values()) == n == rec["n"] and sum(v["mw"] for v in rec["states"].values()) == pytest.approx(lay["capacity_mw"], abs=1e-6)
    assert rec["states"]["restricted"] == {"turbines": 2, "mw": pytest.approx(2 * each, abs=1e-3)} and tuple(rec["states"]) == landstates.STATES
    why = [by[str(q["id"])]["why"] for q in lay["positions"]]
    assert "lease expired" in why[4] and "imetiwa saini" in why[5] and "Old shaft" in why[3] and "Reported cave" in why[7] and "no parcel" in why[8]
    assert by[str(q3["id"])]["agreement"] == "refused" and by[str(q6["id"])]["parcel"] == "P6"                       # the agreement is still told
    assert landstates.words(rec["states"]).startswith(f"1 turbine ({each:,.1f} MW) signed, 1 ({each:,.1f} MW) in negotiation")


def test_two_owners_of_one_ground_and_a_refusal(project):
    pos = project.result("layout")["positions"]
    rows = [("A1", "Ann", "signed", pos[0]), ("B1", "Ben", "signed", pos[0]), ("A2", "Ann", "signed", pos[1]), ("A3", "ann", "signed", pos[1]), ("A4", "Ann", "signed", pos[2]), ("B2", "Ben", "refused", pos[2])]
    land_of(project, rows=rows)
    got = {r["id"]: (r["state"], r["parcel"]) for r in landstates.of(project)["turbines"]}
    assert got[str(pos[0]["id"])] == ("needs a check", "A1 and B1") and got[str(pos[1]["id"])] == ("signed", "A2 and A3") and got[str(pos[2]["id"])] == ("refused", "A4 and B2")


def test_every_tool_page_and_report_counts_the_same(project):
    land_of(project)
    want = counts(landstates.of(project))
    assert want["refused"] == 1 and want["unknown"] == 1
    beside = toolbox.run("scenarios", {"project": str(project.folder)}, out=project.folder / "tools" / "scenarios_20260301-000001", log=quiet)["result"]                 # the parcels come from the project
    owners = json.loads((project.folder / "tools" / "parcels_20260301-000000" / "run.json").read_text(encoding="utf-8"))["result"]
    page = next(x for x in project.state()["steps"] if x["key"] == "layout")["under"]
    table = layouts.table(project)["scenarios"][0]["land"]
    fact = next(v for k, v, _ in decide.facts(project)[0] if k == "Ground under the turbines")
    for rec in (beside["data"]["scenarios"][0]["land"], owners["data"], page, table):
        assert counts(rec) == want
    assert fact == landstates.words(landstates.of(project)["states"]) == table["said"]
    rows = {r[0]: r[1] for r in beside["tables"][0]["rows"]}
    assert rows["Turbines on refused land (MW)"].startswith("1 (") and rows["Turbines on land with no agreement on record (MW)"].startswith("1 (")
    assert "of its" in beside["headline"] and f"{want['signed']} stand on signed land" in beside["headline"] and f"{want['signed']} stand on signed land" in owners["headline"]
    beside_itself = layouts.compare(project, "As it is", "As it is")["rows"]
    assert beside_itself["Turbines on refused land"]["a"] == 1 and beside_itself["MW on refused land"]["change"] == 0


def test_a_parcel_that_is_signed_counts_at_once_and_puts_out_of_date_what_rests_on_it(project):
    f = land_of(project)
    toolbox.run("scenarios", {"project": str(project.folder)}, out=project.folder / "tools" / "scenarios_20260301-000001", log=quiet)
    toolbox.run("decision_record", {"project": str(project.folder)}, out=project.folder / "tools" / "decision_record_20260301-000002", log=quiet)
    toolbox.run("wake_compare", {"project": str(project.folder)}, out=project.folder / "tools" / "wake_compare_20260301-000003", log=quiet)
    assert not standing.plan(project)
    was = counts(landstates.of(project))
    d = json.loads(f.read_text(encoding="utf-8"))
    next(q for q in d["features"] if q["properties"]["parcel_id"] == "P3")["properties"]["status"] = "signed after all"
    f.write_text(json.dumps(d), encoding="utf-8")
    now = counts(landstates.of(project))
    assert now["signed"] == was["signed"] + 1 and "refused" not in now and counts(layouts.table(project)["scenarios"][0]["land"]) == now
    old = {r["key"]: r["why"] for r in standing.plan(project)}
    assert set(old) == {"parcels", "scenarios", "decision_record"} and any("The land parcels and their agreements have changed since." in w for w in old["scenarios"])      # and no energy, no wakes
    standing.update(project, log=quiet)
    assert not standing.plan(project)


def test_without_parcels_nobody_is_said_to_have_agreed(project):
    rec = landstates.of(project)
    assert counts(rec) == {"unknown": rec["n"]} and rec["notes"] == [landstates.NO_PARCELS] and rec["source"] == "" and land.held(project) == ([], None)


def test_the_table_of_agreements_speaks_after_a_run_that_had_no_field_for_it(project, tmp_path):
    """The tool that sets layouts beside each other did not ask for the table in 0.8.0-dev: its run must not make signed land unknown."""
    pos = project.result("layout")["positions"]
    terms = tmp_path / "agreements.csv"
    terms.write_text("parcel_id,status\nP0,signed\n", encoding="utf-8")
    f = land_of(project, rows=[("P0", "Ann", "", pos[0])], terms=str(terms))
    folder = project.folder / "tools" / "scenarios_20260301-000009"
    folder.mkdir(parents=True)
    (folder / "run.json").write_text(json.dumps({"tool": "scenarios", "title": "Layouts and land side by side", "at": "2026-12-30 10:00:00", "folder": str(folder), "inputs": {"project": str(project.folder), "parcels": str(f)},
                                                 "result": {"headline": "", "data": {}}}), encoding="utf-8")
    assert counts(landstates.of(project))["signed"] == 1
    terms.unlink()                                                     # the table is gone: the copy that the run left in the project speaks for it
    assert counts(landstates.of(project))["signed"] == 1 and land.given(project)[0]["lost"] == ""
    f.unlink()
    got, name = land.in_project(project)
    assert [q.status for q in got] == ["signed"] and name == "parcels.geojson"


@pytest.mark.parametrize("way, named", [("area", True), ("generalised", False), ("left_out", False)])
def test_a_confidential_place_is_counted_and_not_given_away(project, way, named):
    land_of(project)
    q = project.result("layout")["positions"][0]
    register.put(project, {"name": "Vobbleth shrine", "lat": q["lat"], "lon": q["lon"], "limit": "no_works", "form": "distance", "value": 150, "set_by": "authority", "office": "Heritage office (invented)", "confidential": way})
    rec = landstates.of(project)
    assert rec["states"]["restricted"]["turbines"] == 1 and "Vobbleth" not in json.dumps(rec)
    out = landstates.outward(rec)
    assert bool(out["turbines"]) is named and (named or "1 turbine stands on ground that is not shown here" in " ".join(out["notes"]))
    told = json.dumps(toolbox.run("scenarios", {"project": str(project.folder)}, out=project.folder / "tools" / "scenarios_20260301-000001", log=quiet)["result"])
    assert "Vobbleth" not in told and '"1 (' in told


def test_zones_homes_and_the_boundary_of_a_project_without_a_baseline(project):
    pos = project.result("layout")["positions"]
    land_of(project, rows=[(f"P{k}", f"Owner {k}", "signed", q) for k, q in enumerate(pos)])
    assert counts(landstates.of(project)) == {"signed": len(pos)}
    f = project.folder / "constraints" / "zones.geojson"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "Sacred grove (invented)"}, "geometry": {"type": "Polygon", "coordinates": [box(pos[0], 0.0003)]}}]}), encoding="utf-8")
    g = project.folder / "constraints" / "one_home.csv"
    g.write_text(f"name,latitude,longitude\nHome (invented),{pos[1]['lat'] + 0.001},{pos[1]['lon']}\n", encoding="utf-8")
    h = project.folder / "constraints" / "site.geojson"
    lats, lons = sorted(q["lat"] for q in pos), [q["lon"] for q in pos]
    top = (lats[-1] + lats[-2]) / 2.0                                # the northernmost turbine stands outside
    ring = [[min(lons) - 0.05, lats[0] - 0.05], [max(lons) + 0.05, lats[0] - 0.05], [max(lons) + 0.05, top], [min(lons) - 0.05, top], [min(lons) - 0.05, lats[0] - 0.05]]
    h.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "Polygon", "coordinates": [ring]}}]}), encoding="utf-8")
    north = max(pos, key=lambda q: q["lat"])
    project.s["layout"].update(exclusions_file=project.rel(f), receptors_file=project.rel(g), boundary_file=project.rel(h))
    by = {r["id"]: r for r in landstates.of(project)["turbines"]}
    assert by[str(pos[0]["id"])]["state"] == "restricted" and "inside Sacred grove" in by[str(pos[0]["id"])]["why"]
    assert by[str(pos[1]["id"])]["state"] == "restricted" and "from the nearest home" in by[str(pos[1]["id"])]["why"]
    if str(north["id"]) not in (str(pos[0]["id"]), str(pos[1]["id"])):
        assert by[str(north["id"])]["state"] == "needs a check" and "outside the site boundary" in by[str(north["id"])]["why"]


def test_a_file_that_cannot_be_read_gives_a_reason_and_no_figure(project):
    project.s["layout"]["exclusions_file"] = "constraints/gone.geojson"
    rec = landstates.of(project)
    assert set(rec) == {"why"} and "missing" in rec["why"] and landstates.cell(rec, "signed") == "not looked at"
    assert layouts.table(project)["scenarios"][0]["land"] == rec                 # and the window still opens


def test_the_map_has_a_colour_for_every_state_of_an_agreement():
    js = (Path(mapdata.__file__).parent / "app" / "static" / "map.js").read_text(encoding="utf-8")
    named = re.search(r"const AGREED = \{([^}]*)\}", js).group(1)
    assert all(f"'{s}':" in named for s in land.STATUSES)                       # parcels in negotiation were drawn as unknown


def test_the_form_takes_the_parcels_and_their_table_from_the_run_before(project, tmp_path):
    terms = tmp_path / "agreements.csv"
    terms.write_text("parcel_id,status\nP0,signed\n", encoding="utf-8")
    f = land_of(project, terms=str(terms))
    v = workflows.prefill(project, "scenarios")
    assert (v["parcels"], v["terms"]) == (str(f), str(terms))
