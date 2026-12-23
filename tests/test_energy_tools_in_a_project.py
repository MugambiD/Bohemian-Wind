"""The energy tools opened from a project: they take the layout's own figures, and give back what it says.
Run: python -m pytest tests/test_energy_tools_in_a_project.py -q"""
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("py_wake")

from bohemian_wind import demo, jsonout, toolbox, workflows  # noqa: E402
from bohemian_wind.energy import budget  # noqa: E402

quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("p") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=quiet)
    return p


def go(project, key, tmp_path, **more):
    vals = {**workflows.prefill(project, key), **more}
    assert vals.get("project") or key == "energy_methods"
    return toolbox.run(key, vals, out=tmp_path / key, log=quiet)["result"]


def test_the_losses_are_the_layouts_own(project, tmp_path):
    lay = project.result("layout")
    d = go(project, "loss_budget", tmp_path)["data"]
    assert d["table_pct"] == pytest.approx(lay["other_loss_pct"], rel=1e-12) and d["total_pct"] == pytest.approx(lay["other_loss_pct"], abs=1e-9)
    assert d["energy_after_gwh"] == pytest.approx(lay["p50_gwh"] * 8760 / 8766, rel=2e-3)                    # the year of the hours
    w = go(project, "loss_budget", tmp_path / "w", restart_ms=21)["data"]["steps"]
    assert "on the mast's 10-minute records" in next(x for x in w if x["category"] == "hysteresis")["source"]
    g = toolbox.run("loss_budget", {"project": str(project.folder), "starts_from": "gross"}, out=tmp_path / "g", log=quiet)["result"]["data"]
    assert g["energy_after_gwh"] == pytest.approx(lay["p50_gwh"], rel=1e-9) and g["energy_before_gwh"] == pytest.approx(lay["gross_gwh"])


def test_the_levels_are_the_layouts_own(project, tmp_path):
    lay = project.result("layout")
    assert not lay["uncertainty"].get("withheld")                                                           # the demonstration stands on gentle ground
    d = go(project, "uncertainty_budget", tmp_path, draws=20000)["data"]
    for k, old in (("1", "1_year"), ("10", "10_year"), ("long_term", "long_term")):
        for p in ("75", "90"):
            assert d["analytical"]["levels"][k][p] == pytest.approx(lay["uncertainty"][f"p{p}_{old}"], rel=5e-4)   # the terms are kept to two decimals
    assert d["slope_of_the_hours"] == pytest.approx(lay["energy_per_speed"], rel=0.1)                       # the hours and the wake model agree on the slope


def test_a_project_on_steep_ground_gives_no_level(project, tmp_path):
    f = project.folder / "project.json"
    was = f.read_text(encoding="utf-8")
    try:
        import json
        p = json.loads(was)
        p["results"]["layout"]["positions"][0]["complex_terrain"] = True
        f.write_text(jsonout.dumps(p), encoding="utf-8")
        with pytest.raises(toolbox.ToolError, match="needs an independent flow study"):
            toolbox.run("uncertainty_budget", {"project": str(project.folder)}, out=tmp_path / "x", log=quiet)
    finally:
        f.write_text(was, encoding="utf-8")


def test_every_turbine_by_direction_adds_to_the_layout(project, tmp_path):
    lay = project.result("layout")
    r = go(project, "production_tables", tmp_path)
    d = r["data"]
    assert d["turbines_off_pct"] < 0.01 and set(d["turbines_by_direction_mwh"]) == {q["id"] for q in lay["positions"]}
    for q in lay["positions"]:
        assert sum(d["turbines_by_direction_mwh"][q["id"]]) == pytest.approx(q["p50_mwh"], rel=1e-4), q["id"]
    farm = [sum(v[i] for v in d["turbines_by_direction_mwh"].values()) / 1000 for i in range(12)]
    assert max(range(12), key=farm.__getitem__) == max(range(12), key=d["by_direction_gwh"].__getitem__)    # the fit and the hours name the same wind
    assert d["ranges"] and max(d["off_gwh"].values()) < 0.01 and not [c for c in r["cautions"] if "changed since" in c]


def test_the_mast_of_the_project_goes_straight_into_the_comparison(project, tmp_path):
    r = go(project, "energy_methods", tmp_path)
    assert abs(r["data"]["pct"]["histogram"]) < 0.5 and r["data"]["wind"]["records"] > 40000
    assert budget.loss_factor() < 1                                                                        # untouched
