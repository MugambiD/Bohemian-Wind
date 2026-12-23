"""From a layout to its cost in one go: each stage is its own tool's run and gives what that tool gives alone, no
figure is typed twice, and a stage that cannot run says why while the others go on."""
import csv
import json

import pytest

from bohemian_wind import toolbox
from bohemian_wind.toolbox import design_chain

quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def chain(tmp_path_factory):
    out = tmp_path_factory.mktemp("chain")
    rec = toolbox.run("design_chain", out=out / "run", log=quiet, example=True)
    return out, rec


def stage(out, i):
    return json.loads(next((out / "run").glob(f"{i} */run.json")).read_text(encoding="utf-8"))


def test_every_stage_runs_and_keeps_its_own_record(chain):
    out, rec = chain
    assert rec["result"]["data"]["not_run"] == {}
    assert all(rec["result"]["data"]["stages"].values())
    for i, (_key, _title, tool) in enumerate(design_chain.STAGES):
        assert stage(out, i + 1)["tool"] == tool


def test_a_stage_gives_what_its_tool_gives_alone(chain, tmp_path):
    out, _ = chain
    for i in (1, 5, 6, 8):
        r = stage(out, i)
        again = toolbox.run(r["tool"], {k: v for k, v in r["inputs"].items() if v is not None}, out=tmp_path / str(i), log=quiet)
        assert again["result"]["data"] == r["result"]["data"], r["tool"]


def test_the_lengths_the_costs_are_worked_on_are_those_of_the_design(chain):
    out, rec = chain
    d, q = rec["result"]["data"], stage(out, 7)["result"]["data"]["quantities"]
    rows = {r["item"]: float(r["quantity"]) for r in csv.DictReader(open(out / "run" / "quantities.csv", encoding="utf-8"))}
    assert rows["road"] == pytest.approx(stage(out, 1)["result"]["data"]["total_m"] / 1000, abs=6e-4) == pytest.approx(q["road"]["value"], abs=6e-4)
    assert rows["cable"] == pytest.approx(stage(out, 5)["result"]["data"]["layouts"]["strings"]["cable_m"] / 1000, abs=6e-4)
    assert rows["line"] == pytest.approx(d["line_km"], abs=6e-4)
    assert q["concrete"]["value"] == pytest.approx(d["concrete_m3"], rel=1e-3)
    assert d["cost_of_energy"] == stage(out, 8)["result"]["data"]["cost_of_energy"]


def test_the_assumed_electrical_loss_stands_beside_the_worked_out_one(chain):
    _, rec = chain
    row = rec["result"]["tables"][1]["rows"][0]
    d = rec["result"]["data"]
    assert float(row[1]) == d["electrical_assumed_pct"]
    assert float(row[2]) == pytest.approx(d["cable_loss_pct"] + d["line_loss_pct"], abs=0.006)


def test_without_an_entrance_a_connection_or_costs_the_rest_still_runs_and_says_why(chain, tmp_path):
    _, rec = chain
    r = toolbox.run("design_chain", {"project": rec["inputs"]["project"]}, out=tmp_path / "bare", log=quiet)["result"]
    assert set(r["data"]["not_run"]) == {"roads", "grid", "costs", "cash"}
    assert "entrance" in r["data"]["not_run"]["roads"] and "holds no prices" in r["data"]["not_run"]["costs"]
    assert r["data"]["cable_km"] > 0 and r["data"]["cost_of_energy"] is None
    assert "no cost of energy" in r["headline"]


def test_a_turbine_without_a_road_stops_the_cost(chain, tmp_path, monkeypatch):
    out, rec = chain
    a = {k: v for k, v in rec["inputs"].items() if v is not None}
    real = toolbox.run

    def no_road_to_one(key, values=None, **kw):
        r = real(key, values, **kw)
        if key == "access_roads":
            r["result"]["data"]["unreached"] = ["T03"]
        return r
    monkeypatch.setattr(toolbox, "run", no_road_to_one)
    r = real("design_chain", a, out=tmp_path / "x", log=quiet)["result"]
    assert "none to 1 of the turbines" in r["headline"] and r["data"]["cost_of_energy"] is None
    assert "T03" in r["data"]["not_run"]["costs"] and "too low" in r["data"]["not_run"]["costs"]


def test_costs_without_roads_say_that_straight_lines_were_priced(chain, tmp_path):
    _, rec = chain
    a = {k: v for k, v in rec["inputs"].items() if v is not None and not k.startswith("entrance")}
    r = toolbox.run("design_chain", a, out=tmp_path / "y", log=quiet)["result"]
    assert "roads as straight lines" in r["headline"] and "real roads are longer" in r["data"]["not_run"]["roads"]


def test_a_project_without_a_layout_is_refused(tmp_path):
    from datetime import date  # noqa: PLC0415

    from bohemian_wind import demo  # noqa: PLC0415
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    with pytest.raises(toolbox.ToolError, match="no layout"):
        toolbox.run("design_chain", {"project": str(p.folder)}, out=tmp_path / "o", log=quiet)
