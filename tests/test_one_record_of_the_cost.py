"""One record of the cost of a layout: the terms are settings of the project, the lengths those of its design, and every tool gives one cost of energy for the same settings.

At Tulu Guled one layout showed three: 55.3 from the chain, which had no field for ageing or the years of construction, 58.4 from the yearly cash flow, and 58.7 side by side, on rough lengths."""
import json
import shutil
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demo, layouts, standing, toolbox, workflows  # noqa: E402
from bohemian_wind.economics import record, terms  # noqa: E402
from bohemian_wind.energy import cost  # noqa: E402
from bohemian_wind.energy.cost import ROUGH  # noqa: E402
from bohemian_wind.project import FILE, Project, ProjectError  # noqa: E402
from bohemian_wind.toolbox import econkit  # noqa: E402
from test_works_report import chain_run  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
CHAIN = "design_chain_20260101-000000"


def data(rec) -> dict:
    return rec["result"]["data"]


def run(p, tool, at, **more) -> dict:
    return toolbox.run(tool, {**workflows.prefill(p, tool), **more}, out=p.folder / "tools" / f"{tool}_{at}", log=quiet, fill=False)


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.open_or_create(tmp_path_factory.mktemp("cost") / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        if not p.result(step):
            p.run(step, log=quiet)
    chain_run(p, costs=True)
    return p.folder


@pytest.fixture
def project(made, tmp_path):
    shutil.copytree(made, tmp_path / "Demo Ridge")
    p = Project.open(tmp_path / "Demo Ridge")
    f = p.folder / "tools" / CHAIN / "run.json"
    f.write_text(f.read_text(encoding="utf-8").replace(json.dumps(str(made))[1:-1], json.dumps(str(p.folder))[1:-1]), encoding="utf-8")
    p.update("economics", {"costs": str(p.folder / "my_costs.csv")})
    return p


def figures(p) -> dict:
    """The cost of energy of the project's layout, from every tool that works one out."""
    chain = run(p, "design_chain", "20260301-000000")
    cash, study = run(p, "cash_flow", "20260301-000001"), run(p, "economics_study", "20260301-000002")
    layouts.save(p, "As it is")
    pos = [{k: q[k] for k in ("id", "lat", "lon")} for q in p.result("layout")["positions"]]
    layouts.duplicate(p, "As it is", "Another")
    layouts.save(p, "The same again")
    beside = run(p, "compare_projects", "20260301-000003")
    assert len(pos) and beside["result"]["data"]["lengths"] == {"As it is": "routed lengths", "The same again": "routed lengths"}
    return {"chain": data(chain)["cost_of_energy"], "cash flow": data(cash)["cost_of_energy"], "study": data(study)["cost_of_energy"],
            "side by side": data(beside)["alternatives"][0]["cost_of_energy"], "record": record.of(p)["cost_of_energy"]}


@pytest.mark.parametrize("given", [{}, {"ageing_pct": 0.4, "build_pct": "40, 60"}, {"ageing_pct": 0.4, "build_pct": "40, 60", "years": 30, "return_pct": 9.5, "tariff_per_mwh": 80, "first_years_pct": "90, 95"}])
def test_every_tool_gives_one_cost_of_energy_for_the_same_settings(project, given):
    if given:
        project.update("economics", given)
    got = figures(project)
    assert max(got.values()) == pytest.approx(min(got.values()), rel=1e-9), got
    r = record.of(project)
    assert r["lengths"] == "routed lengths" and set(r["km"]) == {"road", "cable", "line"} and r["energy_gwh"] == project.result("layout")["p50_gwh"]


def test_with_the_starting_values_the_chain_costs_what_it_did(project):
    was = data(json.loads((project.folder / "tools" / CHAIN / "run.json").read_text(encoding="utf-8")))["cost_of_energy"]
    cash = json.loads(next((project.folder / "tools" / CHAIN).glob("8 */run.json")).read_text(encoding="utf-8"))["inputs"]
    assert terms.of(project) == {"return_pct": 8.0, "years": 25, "ageing_pct": 0.0, "build_pct": "100", "costs": str((project.folder / "my_costs.csv").resolve())}
    assert (cash["years"], cash["ageing_pct"], cash["build_pct"], cash["return_pct"]) == (25, 0.0, "100", 8.0) and record.of(project)["cost_of_energy"] == pytest.approx(was, rel=1e-12)


def test_the_terms_of_the_project_reach_every_form_and_a_tool_that_is_told_nothing(project):
    project.update("economics", {"years": 30, "ageing_pct": 0.4, "tariff_per_mwh": 72})
    for tool in ("design_chain", "cash_flow", "economics_study", "compare_projects", "project_economics"):
        v = workflows.prefill(project, tool)
        assert (v["years"], v["ageing_pct"], v["tariff_per_mwh"]) == (30, 0.4, 72.0), tool
        assert workflows.whence(project, tool)["years"] == "As set in Project economics"
    told = data(run(project, "cash_flow", "20260301-000000"))
    alone = toolbox.run("cash_flow", {"project": str(project.folder)}, out=project.folder / "tools" / "cash_flow_20260301-000001", log=quiet)       # as on the command line
    assert alone["inputs"]["years"] == 30 and alone["inputs"]["quantities"] and data(alone)["cost_of_energy"] == told["cost_of_energy"] and data(alone)["npv"] == told["npv"]
    assert "years" not in workflows.prefill(project, "mcp_compare")                               # the years of a long-term reference are no life of a project


def test_a_new_tariff_takes_the_cash_flow_along_and_no_road(project):
    project.update("economics", {"tariff_per_mwh": 70})
    run(project, "design_chain", "20260301-000000"), run(project, "cash_flow", "20260301-000001")
    project.update("economics", {"tariff_per_mwh": 95})
    why = {r["key"]: " ".join(r["why"]) for r in standing.plan(project)}
    assert set(why) == {"design_chain", "cash_flow"} and "Tariff per MWh: 70 then, 95 in the project now." in why["cash_flow"]
    standing.update(project, log=quiet)
    folder, rec, _ = standing.now(project).run_of("design_chain")
    taken = {f.parent.name[2:]: json.loads(f.read_text(encoding="utf-8")).get("taken_from") for f in folder.glob("*/run.json")}
    assert not standing.plan(project) and rec["inputs"]["tariff_per_mwh"] == 95 and taken["Access roads"] and taken["Cables between the turbines"] and not taken["Cost of energy"]
    project.update("economics", {"tariff_per_mwh": None})
    assert "95 then, nothing in the project now" in {r["key"]: " ".join(r["why"]) for r in standing.plan(project)}["cash_flow"]


def test_a_cost_of_the_first_figure_moves_no_turbine_and_puts_no_energy_out_of_date(project):
    lay = project.result("layout")
    assert not lay.get("cost")
    project.update("layout", {"costs": {"capex_per_mw": 1_400_000, "opex_per_mw_year": 40_000, "link_per_m": 350}})
    first = project.result("layout")["cost"]
    assert project.status("layout") == "done" and first["lengths"] == ROUGH and first["cost_of_energy_per_mwh"] > 0
    project.update("economics", {"return_pct": 10, "ageing_pct": 0.5, "build_pct": "30, 70"})
    now = project.result("layout")["cost"]
    assert project.status("layout") == "done" and now["cost_of_energy_per_mwh"] > first["cost_of_energy_per_mwh"] and now["inputs"]["discount_pct"] == 10
    tool = run(project, "project_economics", "20260301-000000")
    assert data(tool)["cost_per_mwh"] == pytest.approx(now["cost_of_energy_per_mwh"], rel=1e-12)
    project.run("layout", log=quiet)
    assert project.result("layout")["cost"] == now                                                 # a run gives the same as the settings did at once
    project.update("layout", {"objective": "cost"})
    project.run("layout", log=quiet)
    project.update("economics", {"return_pct": 11})
    assert project.status("layout") == "stale"                                                     # there the costs place the turbines


def test_the_first_figure_is_that_of_the_yearly_cash_flow():
    from bohemian_wind.economics import cashflow, costs  # noqa: PLC0415
    c = cost.Costs(1_400_000, 40_000, years=27, discount_pct=9, ageing_pct=0.6, build=(0.2, 0.3, 0.5))
    bill = costs.price(costs.Table([costs.Item("turbines", "capital", 6.3e7, "in all", costs.ASSUMED), costs.Item("om_fixed", "yearly", 1.8e6, "in all", costs.ASSUMED)], "USD", 2026), {})
    case = cashflow.Case(160_000, 27, 9.0, ageing_pct=0.6, build=(0.2, 0.3, 0.5), tariff=70)
    m = cashflow.measures(cashflow.flows(bill, case), case)
    assert c.per_mwh(6.3e7, 1.8e6, 160_000) == pytest.approx(m["cost_of_energy"], rel=1e-12) and c.worth(70, 6.3e7, 1.8e6, 160_000) == pytest.approx(m["npv"], rel=1e-9)


def test_a_project_of_an_earlier_version_brings_its_terms_along_and_keeps_its_file(project):
    project.update("layout", {"costs": {"capex_per_mw": 1_400_000}})
    s = json.loads((project.folder / FILE).read_text(encoding="utf-8"))
    s.pop("economics")
    s["version"] = "0.8.0-dev"
    s["layout"]["costs"] = {"capex_per_mw": 1_400_000, "years": 20, "discount_pct": 10}
    lay = s["results"]["layout"]
    lay["settings_used"]["costs"] = dict(s["layout"]["costs"])
    p = Project(project.folder, s)
    from bohemian_wind.project import FEEDS  # noqa: PLC0415
    lay["inputs"] = p._mark_of("layout", {**FEEDS["layout"](s), "costs": s["layout"]["costs"]})     # the mark of that version held the costs
    (project.folder / FILE).write_text(json.dumps(s), encoding="utf-8")
    run(project, "cash_flow", "20260301-000000", ageing_pct=0.4, build_pct="40, 60", costs=str(project.folder / "my_costs.csv"))
    was = (project.folder / FILE).read_bytes()
    p = Project.open(project.folder)
    t = terms.of(p)
    assert (t["years"], t["return_pct"], t["ageing_pct"], t["build_pct"]) == (20, 10.0, 0.4, "40, 60") and Path(t["costs"]).name == "my_costs.csv" and p.s["layout"]["costs"] == {"capex_per_mw": 1_400_000}
    assert p.status("layout") == "done" and (project.folder / FILE).read_bytes() == was           # opened, and nothing written
    p.update("name", {"name": "Another name"})
    kept = project.folder / "project as 0.8.0-dev left it.json"
    assert kept.read_bytes() == was and Project.open(project.folder).s["economics"]["years"] == 20 and Project.open(project.folder).status("layout") == "done"
    p.update("name", {"name": "A third name"})
    assert kept.read_bytes() == was


def test_settings_written_as_before_are_understood(project):
    project.update("layout", {"costs": {"capex_per_mw": 1_500_000, "years": 22, "discount_pct": 7}})
    assert project.s["layout"]["costs"] == {"capex_per_mw": 1_500_000} and (terms.of(project)["years"], terms.of(project)["return_pct"]) == (22, 7.0)
    assert project.result("layout")["cost"]["inputs"]["years"] == 22


@pytest.mark.parametrize(("values", "says"), [({"build_pct": "40, 50"}, "add up to 100"), ({"build_pct": "half"}, "was not understood"), ({"years": 0}, "between 1 and 60"), ({"years": 22.5}, "whole number"),
                                              ({"ageing_pct": "much"}, "must be a number"), ({"terms": "both"}, "one of"), ({"profit": 3}, "no economic term")])
def test_a_term_that_cannot_be_is_refused_when_it_is_entered(project, values, says):
    was = json.dumps(project.s["economics"])
    with pytest.raises(ProjectError, match=says):
        project.update("economics", values)
    assert json.dumps(project.s["economics"]) == was


def test_the_first_value_given_in_a_form_counts_for_the_project_and_a_later_one_for_its_run(project):
    from bohemian_wind.app import server  # noqa: PLC0415
    app = server.App()
    app.project = project

    def ran(**more):
        app.tool_run({"key": "cash_flow", "values": {**workflows.prefill(project, "cash_flow"), **more}})
        job = next(iter(app.jobs.values()))
        for _ in range(600):
            if job.finished:
                break
            time.sleep(0.1)
        assert job.status == "done", job.error
        return job
    assert not terms.is_set(project, "ageing_pct")
    job = ran(ageing_pct=0.4)
    assert job.view()["kept"] == "Kept for the whole project, under Project economics. Energy lost to ageing, a year: 0.4 %; Tariff per MWh: 70." and terms.of(project)["ageing_pct"] == 0.4 and workflows.prefill(project, "design_chain")["ageing_pct"] == 0.4
    time.sleep(1.1)                                                                                 # a run's folder is named by the second
    job = ran(ageing_pct=1.0)
    assert not job.view()["kept"] and terms.of(project)["ageing_pct"] == 0.4 and job.result["inputs"]["ageing_pct"] == 1.0


def test_rough_lengths_are_called_rough(project):
    layouts.save(project, "With a design")
    project.update("layout", {"n_turbines": 8})
    project.run("layout", log=quiet)
    layouts.save(project, "Without one")
    with pytest.raises(toolbox.ToolError, match="Without one: .*the quantity 'concrete' is not known.*From the layout to its cost"):
        run(project, "compare_projects", "20260301-000000", line_km=8.0)
    more = project.folder / "more.csv"
    more.write_text("alternative,item,quantity,unit\nWithout one,concrete,4400,m3\nWithout one,steel,500,t\n", encoding="utf-8")
    r = run(project, "compare_projects", "20260301-000001", line_km=8.0, quantities=str(more))
    assert data(r)["lengths"] == {"With a design": "routed lengths", "Without one": ROUGH}
    assert any(ROUGH in t["s"] for t in r["result"]["tiles"] if t["k"] == "Without one") and not any(ROUGH in t["s"] for t in r["result"]["tiles"] if t["k"] == "With a design")
    assert any("Without one rests on rough lengths" in c for c in r["result"]["cautions"])
    now = record.of(project)
    assert "cost_of_energy" not in now and "'concrete' is not known" in now["why"]                  # nobody has laid out this layout: the table asks for more than its lengths
    econkit.costs.write_csv(econkit.costs.Table([i for i in econkit.costs.read(project.folder / "my_costs.csv").items if i.key not in ("foundations", "export_line")], "USD", 2026), project.folder / "my_costs.csv")
    now = record.of(project)
    assert now["lengths"] == ROUGH and now["design"] is None and now["cost_of_energy"] > 0


def test_the_starting_values_have_one_place():
    assert {k: econkit.STARTS[k] for k in terms.START} == terms.START
    for t in toolbox.listing():
        for p in t["params"]:
            if p["key"] in terms.of_tool(t["key"]) and p["key"] in terms.START and p["default"] is not None:
                assert p["default"] == terms.START[p["key"]], (t["key"], p["key"])


def test_costs_change_no_cable_and_no_line(project):
    run(project, "collector_network", "20260301-000000"), run(project, "grid_connection", "20260301-000001", length_km=8.0)
    project.update("economics", {"return_pct": 12, "years": 20})
    assert not {"collector_network", "grid_connection"} & {r["key"] for r in standing.plan(project)}         # without a value for a lost MWh the return sizes no cable


def test_a_run_with_a_value_of_its_own_is_what_somebody_tried_and_not_the_projects_cost(project):
    project.update("economics", {"tariff_per_mwh": 70})
    own = run(project, "cash_flow", "20260301-000000")
    tried = run(project, "cash_flow", "20260301-000001", tariff_per_mwh=90)
    now = standing.now(project)
    assert Path(now.run_of("cash_flow")[0]).name == "cash_flow_20260301-000000" and not now.why(tried) and "cash_flow" not in {r["key"] for r in standing.plan(project)}
    assert now.apart(tried) == ["Tariff per MWh: 90 in this run, 70 in the project."] and not now.apart(own)
    shutil.rmtree(project.folder / "tools" / "cash_flow_20260301-000000")
    why = {r["key"]: r["why"] for r in standing.plan(project)}["cash_flow"]                           # only the trial is left: the project has no cash flow of its own
    assert why == ["Tariff per MWh: 90 in this run, 70 in the project."]
    standing.update(project, log=quiet)
    assert not standing.plan(project) and standing.now(project).run_of("cash_flow")[1]["inputs"]["tariff_per_mwh"] == 70


def beside_the_layout(p) -> dict:
    """The cost of energy wherever the program shows one beside a layout."""
    from bohemian_wind import everyday, modules
    from bohemian_wind.reports import build
    step = next(x for x in p.state()["steps"] if x["key"] == "layout")["cost"]
    said = everyday.cost(p, "What does the energy cost?")["answer"]
    row = next(v for k, v in build._energy_rows(p.result("layout"), p) if k.startswith("Cost of energy"))
    table = run(p, "scenarios", "20260301-000004")["result"]["data"]["scenarios"][0]
    two = layouts.compare(p, "As it is", "As it is")["rows"]
    return {"page": step["cost_of_energy"], "answer": float(said.split("costs ")[1].split()[0]), "report": float(row.split()[0]), "module": float(modules.fact(p, "economics").split()[0]),
            "table": table["cost_per_mwh"], "two": next(v["a"] for k, v in two.items() if k.startswith("Cost of energy"))}


def test_the_cost_beside_a_layout_is_the_same_wherever_it_stands(project):
    layouts.save(project, "As it is")
    want = record.of(project)["cost_of_energy"]
    for given in ({}, {"layout": {"capex_per_mw": 1_250_000, "opex_per_mw_year": 40_000, "link_per_m": 300, "currency": "USD"}}):          # amounts per MW beside a cost table: the table counts
        if given:
            project.update("layout", {"costs": given["layout"]})
        got = beside_the_layout(project)
        assert got["page"] == got["table"] == got["two"] == pytest.approx(want, rel=1e-12) and got["answer"] == round(want, 1) == got["report"] and got["module"] == round(want)
    project.update("economics", {"costs": None})
    first = project.result("layout")["cost"]["cost_of_energy_per_mwh"]
    got = beside_the_layout(project)
    assert abs(first - want) > 0.5 and got["page"] == got["table"] == got["two"] == pytest.approx(first, rel=1e-12) and got["answer"] == round(first, 1) == got["report"]
    project.update("economics", {"ageing_pct": 1.0})                                          # a kept layout is priced on the terms of today, not on those of the day it was kept
    now = beside_the_layout(project)
    assert now["page"] == now["table"] == now["two"] == project.result("layout")["cost"]["cost_of_energy_per_mwh"] > first


def test_a_layout_without_a_design_is_priced_on_rough_lengths_and_the_line_of_the_project(project):
    econkit.costs.write_csv(econkit.costs.Table([i for i in econkit.costs.read(project.folder / "my_costs.csv").items if i.key != "foundations"], "USD", 2026), project.folder / "my_costs.csv")      # no volumes are asked for
    layouts.save(project, "As it is")
    layouts.duplicate(project, "As it is", "Moved")
    t = project.result("layout")["positions"][0]["id"]
    layouts.move(project, "Moved", str(t), 60.0, 40.0)
    layouts.use(project, "Moved")
    project.run("layout", log=quiet)
    layouts.save(project, "Moved, run")
    a, b = (record.figure(project, layouts.layout_of(project, n), n) for n in ("As it is", "Moved, run"))
    assert (a["lengths"], b["lengths"]) == ("routed lengths", ROUGH) and b["km"]["line"] == a["km"]["line"] and b["km"]["road"] != a["km"]["road"]
    two = layouts.compare(project, "As it is", "Moved, run")
    assert any("'Moved, run' stands on rough lengths" in w for w in two["warnings"]) and two["rows"]["Line, km"]["change"] == 0
    beside = run(project, "compare_projects", "20260301-000005", names="As it is; Moved, run")
    assert [x["cost_of_energy"] for x in data(beside)["alternatives"]] == pytest.approx([a["cost_of_energy"], b["cost_of_energy"]], rel=1e-9)
    longer = run(project, "compare_projects", "20260301-000006", names="As it is; Moved, run", line_km=a["km"]["line"] + 10)                 # a line that is typed goes before the one of another layout, and never before a routed one
    x, y = (q["cost_of_energy"] for q in data(longer)["alternatives"])
    assert x == pytest.approx(a["cost_of_energy"], rel=1e-9) and y > b["cost_of_energy"]


def test_a_design_that_left_a_turbine_without_a_road_prices_nothing(project):
    """At a second public mast no road reached one of ten turbines. The design gave no cost of energy, because it would be too low, and Yearly
    cash flow gave one from the lengths of that same design."""
    table = project.folder / "my_costs.csv"
    econkit.costs.write_csv(econkit.costs.Table([i for i in econkit.costs.read(table).items if i.key != "foundations"], "USD", 2026), table)       # nobody has laid out concrete for it
    whole = {t: data(run(project, t, f"2026030{n}-000000"))["cost_of_energy"] for n, t in enumerate(("cash_flow", "economics_study"), 1)}
    f = project.folder / "tools" / CHAIN / "run.json"
    rec = json.loads(f.read_text(encoding="utf-8"))
    rec["result"]["data"].update(unreached=["T03"], cost_of_energy=None)
    f.write_text(json.dumps(rec), encoding="utf-8")
    (project.folder / "tools" / CHAIN).touch()
    p = Project.open(project.folder)
    for tool in ("cash_flow", "economics_study", "cost_table"):
        assert "quantities" not in workflows.prefill(p, tool) and "civil_bill" not in workflows.prefill(p, tool), tool
        assert "found no road to T03" in workflows.not_filled(p, tool)["quantities"]
    now = record.of(p)
    assert now["lengths"] == ROUGH and now["cost_of_energy"] != pytest.approx(whole["cash_flow"], rel=1e-6)
    for n, tool in enumerate(("cash_flow", "economics_study"), 4):
        r = run(p, tool, f"2026030{n}-000000")
        assert data(r)["cost_of_energy"] == pytest.approx(now["cost_of_energy"], rel=1e-12), tool
        assert any("rough lengths" in c for c in r["result"]["cautions"]), tool


def test_a_cost_tool_takes_the_lengths_of_the_design_where_the_form_names_no_file(project):
    """One source for every quantity: the lengths that were laid out for these very turbines, whether the form names their file or not."""
    v = workflows.prefill(project, "cash_flow")
    named = data(run(project, "cash_flow", "20260301-000000"))["cost_of_energy"]
    alone = toolbox.run("cash_flow", {k: x for k, x in v.items() if k not in ("quantities", "civil_bill")}, out=project.folder / "tools" / "cash_flow_20260301-000001", log=quiet, fill=False)
    assert data(alone)["cost_of_energy"] == pytest.approx(named, rel=1e-12) and not any("rough" in c for c in alone["result"]["cautions"])
