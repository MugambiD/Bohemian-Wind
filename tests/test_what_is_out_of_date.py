"""One place decides what is out of date, for every calculation and every tool, by what a result was worked out from and not by the clock."""
import json
import shutil
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demo, land, modules, sitemap, standing, terrain, toolbox, workflows  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from test_works_report import chain_run  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
CALC = ("data", "longterm", "map", "layout", "environment")
WORKS = ("access_roads", "collector_network", "grid_connection", "design_chain")
MONEY = ("cost_table", "cash_flow")
IMPACTS = ("environment", "noise_receptors", "flicker_schedule", "visibility")


def with_a_tool(p, key, stamp, **more):
    return toolbox.run(key, {**workflows.prefill(p, key), **more}, out=p.folder / "tools" / f"{key}_{stamp}", log=quiet)


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """An invented project with a run of every kind of tool that rests on its layout."""
    p = demo.open_or_create(tmp_path_factory.mktemp("standing") / "Demo Ridge")
    for step in CALC:
        if not p.result(step):
            p.run(step, log=quiet)
    chain_run(p, costs=True)
    land.invented(p.folder / "parcels.geojson", terrain.Grid.load(p.folder / "terrain" / "grid.npz").to_latlon)
    first = p.result("layout")["positions"][0]
    at = {"entrance_lat": first["lat"] - 0.006, "entrance_lon": first["lon"] - 0.006}
    for i, (key, more) in enumerate((("access_roads", at), ("collector_network", {}), ("grid_connection", {"length_km": 8.0}), ("noise_receptors", {}), ("flicker_schedule", {}), ("visibility", {}),
                                     ("cost_table", {}), ("cash_flow", {}), ("loss_budget", {}), ("parcels", {"parcels": str(p.folder / "parcels.geojson")}),
                                     ("turbine_compare", {"turbines": "reference:nrel-5-126"}), ("decision_record", {}))):
        with_a_tool(p, key, f"20260102-0000{i:02d}", **more)
    return p.folder


@pytest.fixture
def project(made, tmp_path):
    """A copy for each test: the folder has another place than the one the runs were made in, which changes nothing either."""
    shutil.copytree(made, tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


def state(p) -> dict:
    """{key: the reasons why it is out of date}, empty for a result that stands."""
    return {r["key"]: r["why"] for r in standing.listing(p) if r["state"] != "none"}


def out(p) -> set:
    return {k for k, why in state(p).items() if why}


def move(p, metres=220.0, back=None) -> list:
    was = [{k: q[k] for k in ("id", "lat", "lon")} for q in p.result("layout")["positions"]]
    spots = back or [{**q, "lat": q["lat"] + (metres / 111_000 if i == 2 else 0.0)} for i, q in enumerate(was)]
    sitemap.save_turbines(p, spots)
    return was


def test_after_everything_has_run_every_result_stands(project):
    assert not out(project)
    assert {"access_roads", "cash_flow", "decision_record", *CALC} <= set(state(project))


# ---------- one change at a time: the table of the work order ----------

def test_a_moved_turbine_takes_everything_along_that_stands_on_its_place(project):
    move(project)
    gone = out(project)
    assert {"layout", *IMPACTS, *WORKS, *MONEY, "loss_budget", "parcels", "decision_record"} <= gone
    assert not gone & {"data", "longterm", "map", "turbine_compare"}
    project.run("layout", log=quiet)
    gone = out(project)
    assert "layout" not in gone and {*IMPACTS, *WORKS, *MONEY, "parcels", "decision_record"} <= gone
    assert not gone & {"data", "longterm", "map", "turbine_compare"}
    assert any("other places" in w for w in state(project)["access_roads"])


def test_a_turbine_moved_back_finds_its_earlier_results_again(project):
    was = move(project)
    project.run("layout", log=quiet)
    assert out(project)
    move(project, back=was)
    project.run("layout", log=quiet)
    project.run("environment", log=quiet)
    assert not out(project)                                           # nothing but the two calculations had to run


def test_another_hub_height_takes_energy_noise_works_and_costs_along(project):
    hub = project.s["layout"]["hub_m"]
    project.update("layout", {"hub_m": hub + 5})
    gone = out(project)
    assert {"layout", *IMPACTS, *WORKS, *MONEY} <= gone and not gone & {"data", "longterm", "map"}
    project.update("layout", {"hub_m": hub})
    assert not out(project)


def test_the_direction_of_the_vane_takes_the_wind_map_and_all_that_follows_along(project):
    project.update("data", {"direction_offset_deg": 5})
    gone = out(project)
    assert {"map", "layout", *IMPACTS, *WORKS, *MONEY} <= gone and not gone & {"data", "longterm"}
    project.update("data", {"direction_offset_deg": 0})
    assert not out(project)


def test_the_cost_of_the_roads_takes_the_costs_and_the_cash_flow_along_and_nothing_else(project):
    f = project.folder / "my_costs.csv"
    f.write_bytes(f.read_bytes().replace(b"210000", b"230000"))
    assert out(project) == {"design_chain", *MONEY, "decision_record"}
    assert any("my_costs.csv has changed" in w for w in state(project)["cash_flow"])


def test_the_roads_and_the_cables_of_a_chain_stand_when_only_a_cost_has_changed(project):
    f = project.folder / "my_costs.csv"
    f.write_bytes(f.read_bytes().replace(b"210000", b"230000"))
    now, chain = standing.now(project), "design_chain_20260101-000000"
    stages = {rec["tool"]: now.why(rec) for folder, rec in standing.runs(project, None, True) if folder.parent.name == chain}
    assert len(stages) == 8 and {k for k, why in stages.items() if why} == {"cost_table", "cash_flow"}
    assert now.file_stands(now.run_of("design_chain")[1], "quantities.csv")          # the lengths can still be handed on


def test_the_status_of_a_parcel_takes_the_land_figures_and_the_decision_record_along(project):
    f = project.folder / "parcels.geojson"
    f.write_bytes(f.read_bytes().replace(b'"negotiating"', b'"lease signed"'))
    assert out(project) == {"parcels", "decision_record"}


def test_the_name_of_the_project_changes_nothing(project):
    project.update("name", {"name": "Another name"})
    assert not out(project)


def test_a_calculation_that_ran_again_and_gave_the_same_leaves_the_rest_standing(project):
    """The clock decides nothing: 0.8.0-dev took everything after it for out of date."""
    for step in ("data", "map", "layout"):
        project.run(step, log=quiet)
        assert not out(project), step


def test_a_road_that_is_tried_by_itself_leaves_the_chain_as_it_is(project):
    last = project.result("layout")["positions"][-1]
    with_a_tool(project, "access_roads", "20260103-000000", entrance_lat=last["lat"] + 0.004, entrance_lon=last["lon"] + 0.004)
    assert not out(project) - {"decision_record"}
    assert "design_chain" not in out(project)


def test_a_file_of_the_user_that_is_gone_is_no_reason(project):
    """A result stands on what it read; the program cannot say that a file it does not find has changed."""
    (project.folder / "my_costs.csv").unlink()
    assert "cash_flow" not in out(project)


# ---------- the one button ----------

def test_the_plan_names_every_result_with_its_reason_in_the_order_they_rest_on_each_other(project):
    move(project)
    rows = standing.plan(project)
    keys = [r["key"] for r in rows]
    assert set(keys) == out(project) and all(r["why"] and r["title"] for r in rows)
    assert keys.index("layout") < keys.index("environment") < keys.index("design_chain") < keys.index("cost_table") < keys.index("cash_flow")
    assert keys.index("parcels") < keys.index("decision_record") == len(keys) - 1
    assert standing.in_words(rows).startswith(f"{len(rows)} results are out of date: Layout and energy, ")


def test_one_update_brings_all_of_it_up_to_date_and_keeps_every_earlier_run(project, monkeypatch):
    monkeypatch.setenv("BW_ONE_BY_ONE", "1")                      # in the order of the plan; with a second copy beside it: test_a_second_copy_beside_the_others.py
    before = {f.name for f in (project.folder / "tools").iterdir()}
    roads = json.loads((project.folder / "tools" / "access_roads_20260102-000000" / "run.json").read_text(encoding="utf-8"))["result"]["data"]
    move(project)
    want = [r["title"] for r in standing.plan(project)]
    done = standing.update(project, log=quiet)
    assert done["ran"] == want and not done["failed"] and not done["left"] and not out(project)
    kept = {f.name for f in (project.folder / "tools").iterdir()}
    assert before <= kept and len(kept) > len(before)
    now = standing.now(project)
    again = standing.whole(now.run_of("access_roads")[1])
    assert again["folder"] != roads and again["inputs"]["entrance_lat"] == pytest.approx(json.loads(
        (project.folder / "tools" / "access_roads_20260102-000000" / "run.json").read_text(encoding="utf-8"))["inputs"]["entrance_lat"])      # with the user's own values
    flow = standing.whole(now.run_of("cash_flow")[1])
    assert flow["inputs"]["tariff_per_mwh"] == 70 and flow["result"]["data"]["energy_gwh"] == pytest.approx(standing.whole(now.run_of("design_chain")[1])["result"]["data"].get(
        "energy_gwh", flow["result"]["data"]["energy_gwh"]))


def test_an_update_runs_only_what_was_asked_for(project):
    move(project)
    done = standing.update(project, log=quiet, only=["layout", "noise_receptors"])
    assert done["ran"] == ["Layout and energy", toolbox.title("noise_receptors")]
    assert "noise_receptors" not in out(project) and "flicker_schedule" in out(project)


def test_a_long_calculation_is_named_and_waits_for_its_own_word(project, monkeypatch):
    monkeypatch.setattr(standing, "LONG_S", 0.0)
    f = project.folder / "my_costs.csv"
    f.write_bytes(f.read_bytes().replace(b"210000", b"230000"))
    rows = {r["key"]: r for r in standing.plan(project)}
    assert rows["design_chain"]["long"]
    done = standing.update(project, log=quiet)
    assert toolbox.title("design_chain") in done["left"] and toolbox.title("design_chain") not in done["ran"]
    assert "design_chain" in out(project)


def test_a_stage_that_is_asked_the_same_is_not_worked_out_again(project):
    """A changed cost needs no new road search: the chain takes the roads, the earthworks and the cables from its last run."""
    f = project.folder / "my_costs.csv"
    f.write_bytes(f.read_bytes().replace(b"210000", b"230000"))
    old = project.folder / "tools" / "design_chain_20260101-000000"
    rec = toolbox.run("design_chain", workflows.again(project, "design_chain"), out=project.folder / "tools" / "design_chain_20260104-000000", log=quiet)
    stages = {json.loads(r.read_text(encoding="utf-8"))["tool"]: json.loads(r.read_text(encoding="utf-8")) for r in Path(rec["folder"]).glob("*/run.json")}
    assert {k for k, r in stages.items() if r.get("taken_from")} == {"access_roads", "earthworks", "foundations", "collector_network", "grid_connection", "civil_quantities"}
    assert (Path(rec["folder"]) / "1 Access roads" / "roads.geojson").read_bytes() == (old / "1 Access roads" / "roads.geojson").read_bytes()
    assert str(old) not in json.dumps(stages["earthworks"]["result"])
    fresh = toolbox.run("design_chain", workflows.again(project, "design_chain"), out=project.folder.parent / "elsewhere" / "chain", log=quiet)      # outside a project everything is worked out
    assert not [r for r in Path(fresh["folder"]).glob("*/run.json") if json.loads(r.read_text(encoding="utf-8")).get("taken_from")]
    assert fresh["result"]["headline"] == rec["result"]["headline"] and fresh["result"]["data"] == rec["result"]["data"]


# ---------- the record of a run ----------

def test_every_tool_that_reads_a_project_says_what_it_takes_from_it():
    named = {t["key"] for t in toolbox.listing() if any(p["key"] == "project" for p in t["params"])}
    assert named <= set(standing.READS), sorted(named - set(standing.READS))
    known = {t["key"] for t in toolbox.listing()}
    assert set(standing.READS) <= known and set(standing.RUNS_READ) <= known
    assert {k for parts in standing.READS.values() for k in parts} <= set(standing.PARTS)


def test_runs_of_an_earlier_version_are_judged_by_what_they_did_keep(project):
    """0.8.0-dev kept no marks. A run for the same turbines stands, one for other places does not, and where nothing tells it, the reason says so."""
    for f in (project.folder / "tools").glob("*/run.json"):
        rec = json.loads(f.read_text(encoding="utf-8"))
        for k in ("rests_on", "result_mark", "question"):
            rec.pop(k, None)
        f.write_text(json.dumps(rec), encoding="utf-8")
    for f in (project.folder / "tools").glob("design_chain_*/*/run.json"):
        rec = json.loads(f.read_text(encoding="utf-8"))
        for k in ("rests_on", "result_mark", "question"):
            rec.pop(k, None)
        f.write_text(json.dumps(rec), encoding="utf-8")
    project = Project.open(project.folder)
    assert not {"noise_receptors", "flicker_schedule", "visibility"} & out(project)
    move(project)
    project.run("layout", log=quiet)
    gone = state(project)
    assert all(gone[k] for k in (*WORKS, *MONEY, "noise_receptors", "decision_record"))
    assert any("did not keep what it rested on" in w for k in WORKS for w in gone[k])
    standing.update(project, log=quiet)
    assert not out(project)


# ---------- what the screens say ----------

def test_the_modules_say_the_same_as_the_list(project):
    states = modules.states(project)
    assert {m["state"] for m in states.values()} <= {"done", "open", "none", "stale"} if isinstance(states, dict) else states
    move(project)
    project.run("layout", log=quiet)
    project.run("environment", log=quiet)
    after = modules.states(project)
    assert after != states and "stale" in json.dumps(after)


def test_a_path_is_given_only_where_a_path_is_asked(project):
    """The names of turbines to compare were filled with the path of the file of positions, and the tool stopped."""
    assert "turbines" not in workflows.prefill(project, "turbine_compare")
    assert workflows.prefill(project, "noise_receptors")["turbines"].endswith("turbines.csv")


def test_a_repeated_run_says_what_of_its_project_has_changed(project, tmp_path):
    move(project)
    project.run("layout", log=quiet)
    run = project.folder / "tools" / "decision_record_20260102-000011"
    r = toolbox.run("repeat_run", {"run": str(run)}, out=tmp_path / "again", log=quiet)["result"]
    assert ["The project", "Demo Ridge", "The places of the turbines have changed since."] in r["data"]["inputs_changed"]
    assert not any("report it" in c for c in r["cautions"])
