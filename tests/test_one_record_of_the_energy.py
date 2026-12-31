"""One record of the energy of a layout, from the wind to the grid connection: every tool, cost and report gives the same figure, and the electrical loss is taken once."""
import json
import shutil
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demo, layouts, methods, standing, toolbox, workflows  # noqa: E402
from bohemian_wind.energy import A_YEAR, record, spread  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.toolbox import ToolError  # noqa: E402
from test_works_report import chain_run  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731


def data(rec) -> dict:
    return rec["result"]["data"]


def stage(p, chain, name) -> dict:
    return json.loads(next((Path(chain["folder"])).glob(f"* {name}/run.json")).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.open_or_create(tmp_path_factory.mktemp("energy") / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        if not p.result(step):
            p.run(step, log=quiet)
    chain_run(p, costs=True)
    return p.folder


@pytest.fixture
def project(made, tmp_path):
    shutil.copytree(made, tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


def the_chain(p) -> dict:
    return standing.whole(standing.now(p).run_of("design_chain")[1])


def test_the_record_takes_every_loss_once_and_ends_at_the_p50(project):
    lay = project.result("layout")
    r = record.of(lay)
    assert r["gross_gwh"] - r["wakes_gwh"] - sum(x["gwh"] for x in r["losses"]) == pytest.approx(r["at_grid_gwh"], rel=1e-9) and r["at_grid_gwh"] == lay["p50_gwh"]
    assert r["electrical"] == {"how": "assumed", "pct": pytest.approx(2.5)} and [x["item"] for x in r["losses"] if x["electrical"]] == ["Electrical efficiency"]
    assert r["into_the_cables_gwh"] * 0.975 == pytest.approx(lay["p50_gwh"], rel=1e-9) and r["hours_per_year"] == 8766


def test_the_year_that_enters_the_cables_has_the_layouts_energy_before_its_electrical_loss(project):
    s, lay = spread.of_project(project), project.result("layout")
    assert s.hours.sum() == pytest.approx(8766) and s.share.max() <= 1
    assert (s.share * s.hours).sum() * lay["capacity_mw"] / 1000 == pytest.approx(record.into_the_cables(lay), rel=1e-9)


def test_the_line_the_chain_and_the_record_bring_the_same_energy_to_the_grid(project):
    """Two answers stood 5.7 GWh apart at Tulu Guled: the line took its loss off an energy that had lost it already."""
    chain, lay = the_chain(project), project.result("layout")
    d, line = data(chain), record.best_line(data(stage(project, chain, "Line to the grid"))["connections"])[1]
    at_grid = record.with_design(lay, d["cable_loss_pct"], d["line_loss_pct"])
    assert d["energy_own_losses_gwh"] == pytest.approx(at_grid, rel=1e-9) and line["delivered_mwh"] / 1000 == pytest.approx(at_grid, rel=1e-9)
    assert at_grid > lay["p50_gwh"] * (1 - d["line_loss_pct"] / 100) * 1.01                    # what the line alone would leave of an energy without its electrical loss
    alone = toolbox.run("grid_connection", {**workflows.prefill(project, "grid_connection"), "length_km": 8.0}, out=project.folder / "tools" / "grid_connection_20260201-000000", log=quiet)
    got = record.best_line(data(alone)["connections"])[1]
    assert alone["inputs"]["collector_loss_pct"] == d["cable_loss_pct"] and got["delivered_mwh"] / 1000 == pytest.approx(at_grid, rel=1e-6)
    assert not alone["inputs"].get("generation") and any("Only one of the two losses counts at a time" in n for n in alone["result"]["notes"])


def test_the_costs_rest_on_the_assumed_loss_until_the_user_chooses(project):
    d, lay = data(the_chain(project)), project.result("layout")
    assert d["energy_for_costs_gwh"] == pytest.approx(lay["p50_gwh"], rel=1e-9) and data(stage(project, the_chain(project), "Cost of energy"))["energy_gwh"] == pytest.approx(lay["p50_gwh"], rel=1e-9)


def test_the_calculated_loss_takes_the_place_of_the_assumed_one_everywhere(project):
    before = project.result("layout")
    p50, table = before["p50_gwh"], before["losses"]
    cash = toolbox.run("cash_flow", workflows.prefill(project, "cash_flow"), out=project.folder / "tools" / "cash_flow_20260201-000000", log=quiet)
    assert data(cash)["energy_gwh"] == p50
    project.update("layout", {"electrical": "calculated"})
    assert "layout" in {r["key"] for r in standing.plan(project)} and project.s["layout"]["losses"] == table                       # his table stays as it is
    done = standing.update(project, log=quiet)
    lay, chain = project.result("layout"), the_chain(project)
    assert not done["failed"] and not standing.plan(project) and "From the layout to its cost in one go" in done["stood"]          # the design rests on what enters the cables: it stands
    own = data(chain)["energy_own_losses_gwh"]
    assert lay["p50_gwh"] == pytest.approx(own, rel=1e-9) and lay["electrical"]["how"] == "calculated"
    assert [x["item"] for x in lay["losses"] if x["group"] == "Electrical"] == [record.CABLES, record.GRID] and len(lay["losses"]) == len(table) + 1
    assert data(standing.whole(standing.now(project).run_of("cash_flow")[1]))["energy_gwh"] == lay["p50_gwh"]                      # and so do the costs
    assert record.into_the_cables(lay) == pytest.approx(record.into_the_cables(before), rel=1e-12) and record.with_assumed(lay) == pytest.approx(p50, rel=1e-12)
    assert sum(q["p50_mwh"] for q in lay["positions"]) / 1000 == pytest.approx(lay["p50_gwh"], rel=1e-9) and "of this project's own design" in record.in_words(lay)
    assert workflows.prefill(project, "design_chain")["losses"] == "as this design gives"
    project.update("layout", {"electrical": "assumed"})
    standing.update(project, log=quiet)
    assert project.result("layout")["p50_gwh"] == p50 and not standing.plan(project)


def test_a_scenario_carries_the_record_of_its_energy_and_a_comparison_says_which_loss_each_holds(project):
    layouts.save(project, "Assumed")
    project.update("layout", {"electrical": "calculated"})
    standing.update(project, log=quiet)
    layouts.save(project, "Own cables")
    a, b = layouts.kept(project, "Assumed"), layouts.kept(project, "Own cables")
    assert a["energy"]["at_grid_gwh"] == a["figures"]["p50_gwh"] and b["energy"]["electrical"]["how"] == "calculated"
    c = layouts.compare(project, "Assumed", "Own cables")
    assert c["rows"]["Of them in cables, transformers and line, %"]["a"] == pytest.approx(2.5) and any("holds the electrical loss of its own cables and line" in w for w in c["warnings"])
    assert not any("loss assumptions" in w for w in c["warnings"])                              # said once, in plain words
    f = project.folder / "layouts" / "Assumed.json"
    old = {k: v for k, v in json.loads(f.read_text(encoding="utf-8")).items() if k != "energy"}                # kept by an earlier version
    f.write_text(json.dumps(old), encoding="utf-8")
    assert layouts.energy(layouts.kept(project, "Assumed"))["electrical"] == {"how": "assumed", "pct": pytest.approx(2.5)}


def test_a_new_design_brings_the_layout_along_when_it_counts_the_calculated_loss(project):
    project.update("layout", {"electrical": "calculated"})
    standing.update(project, log=quiet)
    was = project.result("layout")["p50_gwh"]
    toolbox.run("design_chain", {**workflows.again(project, "design_chain"), "line_km": 40.0}, out=project.folder / "tools" / "design_chain_20260301-000000", log=quiet)
    why = {r["key"]: " ".join(r["why"]) for r in standing.plan(project)}
    assert "own cables, transformers and line lose" in why["layout"]
    standing.update(project, log=quiet)
    lay = project.result("layout")
    assert lay["p50_gwh"] < was and lay["p50_gwh"] == pytest.approx(data(the_chain(project))["energy_own_losses_gwh"], rel=1e-9) and not standing.plan(project)


def test_without_a_design_the_table_counts_and_the_log_says_so(project):
    shutil.rmtree(project.folder / "tools")
    project = Project.open(project.folder)
    was, said = project.result("layout")["p50_gwh"], []
    project.update("layout", {"electrical": "calculated"})
    project.run("layout", log=said.append)
    lay = project.result("layout")
    assert lay["p50_gwh"] == was and lay["electrical"]["how"] == "assumed" and any("no cables and line worked out yet" in s for s in said) and project.status("layout") == "done"


def test_a_project_of_before_opens_with_the_assumed_loss_and_nothing_out_of_date(project):
    s = json.loads((project.folder / "project.json").read_text(encoding="utf-8"))
    s["layout"].pop("electrical", None)
    s["results"]["layout"].pop("electrical", None)
    (project.folder / "project.json").write_text(json.dumps(s), encoding="utf-8")
    p = Project.open(project.folder)
    assert p.s["layout"]["electrical"] == "assumed" and p.status("layout") == "done" and record.of(p.result("layout"))["electrical"]["pct"] == pytest.approx(2.5)


def test_a_run_that_took_the_loss_twice_is_named(project):
    chain = project.folder / "tools" / "design_chain_20260101-000000"
    for f in (chain / "5 Cables between the turbines" / "run.json", chain / "6 Line to the grid" / "run.json"):
        rec = json.loads(f.read_text(encoding="utf-8"))
        assert not methods.earlier(rec)
        f.write_text(json.dumps({**rec, "method": 2}), encoding="utf-8")
    why = {r["key"]: " ".join(r["why"]) for r in standing.plan(Project.open(project.folder))}
    assert "started from an energy that had lost the electrical loss of the layout already" in why["design_chain"]
    assert not methods.earlier({"tool": "grid_connection", "method": 2, "inputs": {"farm_mw": 50, "generation": "/a/my own hours.csv"}})         # hours of the user's own: nothing was taken twice


def test_the_output_is_not_brought_to_another_size_without_a_word(project, tmp_path):
    v = {**workflows.prefill(project, "grid_connection"), "length_km": 8.0, "farm_mw": 90.0}
    with pytest.raises(ToolError, match="45 MW and 90 MW are given here"):
        toolbox.run("grid_connection", v, out=tmp_path / "a", log=quiet)
    r = toolbox.run("grid_connection", {**v, "scale_output": True}, out=tmp_path / "b", log=quiet)
    assert any("brought from the layout's 45 MW to 90 MW, as you asked" in n for n in r["result"]["notes"])


def test_the_file_of_hours_of_a_layout_is_known_as_its_own(project, tmp_path):
    """Given by hand, it is after the electrical loss of the layout: that loss is given back before the cables take theirs."""
    f = project.folder / project.result("layout")["hourly"]["typical_csv"]
    v = {"farm_mw": 45.0, "length_km": 8.0, "generation": str(f)}
    own = record.best_line(data(toolbox.run("grid_connection", v, out=tmp_path / "a", log=quiet))["connections"])[1]
    assert own["made_mwh"] / 1000 == pytest.approx(record.into_the_cables(project.result("layout")), rel=1e-9)
    shutil.copy(f, tmp_path / "hours.csv")                                             # a copy elsewhere is a file like any other
    other = record.best_line(data(toolbox.run("grid_connection", {**v, "generation": str(tmp_path / "hours.csv")}, out=tmp_path / "b", log=quiet))["connections"])[1]
    assert other["made_mwh"] / 1000 == pytest.approx(project.result("layout")["p50_gwh"] * 8760 / 8766, rel=1e-3)


def test_a_layout_that_counts_its_own_cables_is_brought_along_by_the_button_of_the_window_too(project):
    from bohemian_wind.app import server  # noqa: PLC0415
    app = server.App()
    app.project = project
    project.update("layout", {"electrical": "calculated"})
    f = project.folder / "tools" / "design_chain_20260101-000000" / "5 Cables between the turbines" / "run.json"
    rec = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({**rec, "method": 2}), encoding="utf-8")                   # the design itself is to run again: what it gives comes after the layout
    app.update({})
    job = next(iter(app.jobs.values()))
    for _ in range(1200):
        if job.finished:
            break
        time.sleep(0.1)
    lay = project.result("layout")
    assert job.status == "done" and job.steps.count("layout") <= 2 and not standing.plan(project), job.error
    assert lay["electrical"]["how"] == "calculated" and lay["p50_gwh"] == pytest.approx(data(the_chain(project))["energy_own_losses_gwh"], rel=1e-9)


@pytest.mark.parametrize("key", ["production_tables", "generation_vs_demand", "storage", "line_rating", "hybrid_connection", "loss_budget"])
def test_a_table_that_adds_up_8760_hours_says_so(key, tmp_path):
    t = toolbox.get(key)
    r = toolbox.run(key, t.example(tmp_path / "example"), out=tmp_path / "out", log=quiet)["result"]
    assert any(A_YEAR in (x.get("note") or "") for x in r["tables"])
