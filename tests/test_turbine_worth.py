"""What each turbine brings: the parts on cases whose answer is known beforehand, and the tool against the tools it rests on."""
import json

import numpy as np
import pytest

pytest.importorskip("py_wake")

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.energy import EnergyError, worth  # noqa: E402
from bohemian_wind.energy.turbine import Turbine, generic_model  # noqa: E402

D = 130.0
quiet = lambda *a, **k: None  # noqa: E731


def farm(x, y, model="niayifar") -> worth.Farm:
    c = np.arange(12) * 30.0
    f = np.full(12, 0.02)
    f[9] = 0.78                                                                    # most of the wind from the west
    return worth.Farm(x, y, np.ones((len(x), 12)), c, f, np.full(12, 9.0), np.full(12, 2.2), 0.1, generic_model(Turbine("t", 3450, D, 100), 1.1, 0.1), model)


def test_a_turbine_by_itself_adds_what_it_makes_and_one_in_front_adds_less():
    r = farm([0.0, 1e5], [0.0, 1e5]).without({0})
    assert r["adds"] == pytest.approx(r["own"], rel=1e-4)                                          # 140 km apart a trace of the wake is left
    row = farm([0.0, 5 * D, 10 * D], [0.0, 0.0, 0.0])
    first, last = row.without({0}), row.without({2})
    assert first["own"] > last["own"] and first["own"] - first["adds"] > 0.02 * first["own"]
    assert last["own"] - last["adds"] < 0.2 * (first["own"] - first["adds"])                    # the last one stands in front of hardly any wind
    both = row.without({0, 1})
    assert both["adds"] == pytest.approx(row.net.sum() - farm([0.0], [0.0]).net.sum(), rel=1e-9)
    with pytest.raises(EnergyError):
        row.without({0, 1, 2})


def test_a_road_is_needed_as_far_as_the_last_one_that_leaves_it():
    r = worth.Roads({"A": ("the entrance", [[0, 0], [1000, 0]]), "B": ("A", [[600, 0], [600, 400]]), "C": ("B", [[600, 300], [900, 300]]), "D": ("A", [[1000, 0], [1000, 200]])})
    assert r.saved({"A"}) == 0                                                      # D goes on from its end
    assert r.saved({"D"}) == 200 and r.saved({"C"}) == 300 and r.saved({"B"}) == 100
    assert r.saved({"B", "C"}) == 700 and r.saved({"A", "D"}) == 600 and r.saved({"A", "B", "C", "D"}) == 1900
    assert r.beyond("B") == {"B", "C"} and r.beyond("A") == {"A", "B", "C", "D"}
    with pytest.raises(EnergyError):
        worth.Roads({"A": ("B", [[0, 0], [1, 0]]), "B": ("A", [[1, 0], [0, 0]])})


def test_a_cable_runs_on_past_the_turbine_that_is_gone():
    points = {"S": (0, 0), "A": (100, 0), "B": (200, 0), "C": (200, 100)}
    c = worth.Cables({"A": ("S", 105.0), "B": ("A", 105.0), "C": ("B", 105.0)}, points)
    assert c.saved({"C"}) == pytest.approx(105) and c.saved({"A"}) == pytest.approx(0) and c.saved(set()) == 0
    assert c.saved({"B"}) == pytest.approx(210 - 1.05 * np.hypot(100, 100))                      # straight from C to A
    assert c.saved({"B", "C"}) == pytest.approx(210) and c.saved({"A", "B", "C"}) == pytest.approx(315)


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    out = tmp_path_factory.mktemp("worth")
    return out, toolbox.run("turbine_worth", out=out / "run", log=quiet, example=True)


def test_the_table_agrees_with_the_layout_and_with_the_cash_flow_tool(made, tmp_path):
    from bohemian_wind.project import Project
    _, rec = made
    d, a = rec["result"]["data"], rec["inputs"]
    lay = Project.open(a["project"]).result("layout")
    n = len(lay["positions"])
    assert len(d["alone"]) == n and sum(r["own_gwh"] for r in d["alone"]) == pytest.approx(lay["p50_gwh"], rel=1e-6)
    assert all(-1e-6 <= r["takes_gwh"] < 0.1 * r["own_gwh"] for r in d["alone"])
    from pathlib import Path
    cash = json.loads(next(Path(a["design"]).glob("8 */run.json")).read_text(encoding="utf-8"))
    assert d["cost_of_energy"] == pytest.approx(cash["result"]["data"]["cost_of_energy"], rel=1e-9)
    # one turbine less, typed into the cash flow tool by hand: the files the tool wrote, the energy it says
    r = d["together"][-1]
    v = {k: q for k, q in cash["inputs"].items() if q is not None}
    v.update(turbines=n - r["turbines"], capacity_mw=lay["capacity_mw"] * (n - r["turbines"]) / n, energy_gwh=lay["p50_gwh"] - r["adds_gwh"])
    import csv
    for key, f in (("quantities", "q.csv"), ("civil_bill", "b.csv")):
        rows = list(csv.DictReader(open(v[key], encoding="utf-8")))
        for q in rows:
            if q.get("item") in ("road", "cable"):
                q["quantity"] = float(q["quantity"]) - r["road_m" if q["item"] == "road" else "cable_m"] / 1000
            if q.get("part") in ("Foundations", "Crane pads"):
                q["quantity"] = float(q["quantity"]) * (n - r["turbines"]) / n
        with open(tmp_path / f, "w", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, list(rows[0]))
            w.writeheader()
            w.writerows(rows)
        v[key] = str(tmp_path / f)
    hand = toolbox.run("cash_flow", v, out=tmp_path / "cash", log=quiet)["result"]["data"]
    assert r["coe_without"] == pytest.approx(hand["cost_of_energy"], rel=1e-9) and r["npv"] == pytest.approx(cash["result"]["data"]["npv"] - hand["npv"], rel=1e-9)
    # the whole is the rest and what was taken out
    e, less = lay["p50_gwh"], r["adds_gwh"]
    assert d["cost_of_energy"] * e == pytest.approx(r["coe_without"] * (e - less) + r["cost_per_mwh"] * less, rel=1e-9)


def test_it_does_without_a_design_and_refuses_one_of_another_layout(made, tmp_path):
    _, rec = made
    a = rec["inputs"]
    plain = toolbox.run("turbine_worth", {"project": a["project"]}, out=tmp_path / "plain", log=quiet)["result"]
    assert plain["data"]["cost_of_energy"] is None and any("energy only" in c for c in plain["cautions"]) and not plain["images"]
    assert {r["name"]: r["adds_gwh"] for r in plain["data"]["alone"]} == pytest.approx({r["name"]: r["adds_gwh"] for r in rec["result"]["data"]["alone"]})
    import shutil
    from pathlib import Path
    other = tmp_path / "other"
    shutil.copytree(a["design"], other)
    f = Path(other) / "turbines.csv"
    f.write_text(f.read_text(encoding="utf-8").replace("T01", "T99"), encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="another layout"):
        toolbox.run("turbine_worth", {"project": a["project"], "design": str(other)}, out=tmp_path / "x", log=quiet)
    with pytest.raises(toolbox.ToolError, match="not a run"):
        toolbox.run("turbine_worth", {"project": a["project"], "design": str(tmp_path)}, out=tmp_path / "y", log=quiet)
    json.dumps(plain["data"])


def test_a_plain_question_leads_to_it():
    from bohemian_wind.ai import find_tool
    for q in ("which turbine should I drop?", "what is the worst turbine of the layout?", "is the road to T05 worth it"):
        assert "turbine_worth" in [t["key"] for t in find_tool.rank(q)], q
    assert "turbine_worth" not in [t["key"] for t in find_tool.rank("remove faulty records from the mast")]
