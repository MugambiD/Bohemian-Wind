"""The bill of quantities: a bill worked by hand, items without a rate kept out of the sum and named, the soil balance, and the
total carried into the cost of energy.
Run: python -m pytest tests/test_civil_quantities.py -q"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.civil import CivilError, bill  # noqa: E402
from bohemian_wind.toolbox import civilkit  # noqa: E402

quiet = lambda m: None  # noqa: E731


def test_a_bill_by_hand():
    lines = bill.quantities(roads={"cut": 100.0, "fill": 45.0, "strip": 20.0}, pads=None, foundations={"concrete_m3": 400.0, "steel_t": 44.0, "pit_m3": 1000.0, "backfill_m3": 540.0}, turbines=3, crossings=2, road_m=1000.0, width_m=5.0,
                            road_stone_m=0.3, pad_m2=0.0, pad_stone_m=0.5, spare_m3=50.0)
    rate = {"rate_road_m": 10.0, "rate_stone_m3": 20.0, "rate_cut_m3": 2.0, "rate_fill_m3": 3.0, "rate_concrete_m3": 100.0, "rate_steel_t": 1000.0, "rate_crossing": 500.0, "rate_away_m3": 1.0}
    for x in lines:
        x.rate = rate.get(x.rate_key)
    s = bill.add_up(lines, 10.0)
    # roads 10,000 + 1,500 m3 x 20 + 200 + 135 = 40,335; soil 50; foundations 6,000 + 120,000 + 132,000 + 4,860 = 262,860; crossings 1,000
    assert s["parts"] == pytest.approx({"Roads": 40335.0, "Soil": 50.0, "Foundations": 262860.0, "Crossings": 1000.0})
    assert s["works"] == pytest.approx(304245.0) and s["contingency"] == pytest.approx(30424.5) and s["total"] == pytest.approx(334669.5)
    assert s["without_rate"] == ["roads: topsoil stripped and kept"]
    lines[0].rate = -1.0
    with pytest.raises(CivilError):
        bill.add_up(lines, 10.0)


def flat_site(tmp_path):
    m = 1 / 110_574.0
    t = tmp_path / "t.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i},{-5 + y * m:.7f},35.0\n" for i, y in enumerate((0, 600))), encoding="utf-8")
    road = {"type": "Feature", "properties": {"part": "Road"}, "geometry": {"type": "LineString", "coordinates": [[35.01, -5.0 + 300 * m], [35.001, -5.0 + 300 * m]]}}
    points = [{"type": "Feature", "properties": {"part": p}, "geometry": {"type": "Point", "coordinates": [35.005, -5.0 + 300 * m]}} for p in ("Crossing", "Crossing", "Point")]
    f = tmp_path / "roads.geojson"
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [road, *points]}), encoding="utf-8")
    return {"turbines": str(t), "roads": str(f), "terrain": "flat"}


def test_the_tool_on_flat_ground_against_hand_figures(tmp_path):
    a = flat_site(tmp_path)
    r = toolbox.run("civil_quantities", {**a, "concrete_m3": 500, "steel_t": 50, "rate_road_m": 100, "rate_stone_m3": 30, "rate_concrete_m3": 200, "rate_steel_t": 1500, "rate_crossing": 9000, "contingency_pct": 15}, out=tmp_path / "o", log=quiet)["result"]
    d = r["data"]
    metres = 0.009 * 110_898.7                                                # the road is 0.009 degrees of longitude at 5 S
    assert d["road_m"] == pytest.approx(metres, rel=0.001) and d["crossings"] == 2
    pad = 68 * 25 + np.pi * 15 ** 2                                           # rectangle and circle, which overlap by a part
    assert 0.75 * pad < d["pad_m2"] < pad
    amounts = {(x["part"], x["what"]): x["amount"] for x in d["lines"]}
    assert amounts[("Roads", "Road stone, placed")] == pytest.approx(metres * 5 * 0.3 * 30, rel=0.001) and amounts[("Foundations", "Concrete, placed")] == pytest.approx(2 * 500 * 200)
    by_hand = metres * 100 + metres * 1.5 * 30 + 2 * d["pad_m2"] * 0.5 * 30 + 2 * 500 * 200 + 2 * 50 * 1500 + 2 * 9000
    assert d["works"] == pytest.approx(by_hand, rel=0.001) and d["total"] == pytest.approx(1.15 * by_hand, rel=0.001)
    assert any("for want of a rate" in c and "topsoil" in c for c in r["cautions"])
    rows = list(csv.DictReader(open(tmp_path / "o" / "bill_of_quantities.csv", encoding="utf-8")))
    assert float(rows[-1]["amount"]) == pytest.approx(d["total"], abs=0.01) and rows[-1]["currency"] == "USD"


def test_without_rates_it_gives_quantities_and_no_price(tmp_path):
    a = flat_site(tmp_path)
    r = toolbox.run("civil_quantities", {k: a[k] for k in ("turbines", "terrain")}, out=tmp_path / "o", log=quiet)["result"]
    assert r["data"]["total"] == 0 and any("holds no price list" in c for c in r["cautions"]) and any("No roads were given" in c for c in r["cautions"]) and any("No foundations are in the bill" in c for c in r["cautions"])
    assert "no rates typed" in str(r["tiles"])
    for p in toolbox.get("civil_quantities").params:                          # the program ships no price
        assert not p.key.startswith("rate_") or p.default is None
    with pytest.raises(toolbox.ToolError, match="both the concrete and the steel"):
        toolbox.run("civil_quantities", {**a, "concrete_m3": 100}, out=tmp_path / "e", log=quiet)
    with pytest.raises(toolbox.ToolError, match="with a total"):
        toolbox.run("project_economics", {"capacity_mw": 10, "energy_gwh": 30, "capex_per_mw": 1e6, "civil_bill": str(tmp_path / "o" / "bill_of_quantities.csv")}, out=tmp_path / "f", log=quiet)


def test_the_example_balances_its_soil_and_its_total_reaches_the_cost_of_energy(tmp_path):
    rec = toolbox.run("civil_quantities", {}, out=tmp_path / "q", example=True, log=quiet)
    d = rec["result"]["data"]
    q = {(x["part"], x["what"]): x["quantity"] for x in d["lines"]}
    dug = sum(q.get((p, w), 0) for p, w in (("Roads", "Cut"), ("Crane pads", "Cut"), ("Foundations", "Pit")))
    used = sum(q.get((p, w), 0) for p, w in (("Roads", "Fill, compacted"), ("Crane pads", "Fill, compacted"), ("Foundations", "Backfill"))) / 0.9
    assert q.get(("Soil", "Taken away"), 0) - q.get(("Soil", "Brought in"), 0) == pytest.approx(dug - used, abs=0.01)
    assert not d["without_rate"] and d["band"][0] <= d["band"][1] and d["total"] == pytest.approx(1.2 * d["works"])
    # the range that the heights give is told first, and the figure on the heights as given beside it
    said, bill = rec["result"]["headline"], rec["result"]["tables"][0]
    low, high = (civilkit.three(v) for v in d["band"])
    assert f"{low} to {high} USD" in said and f"{d['total']:,.0f} USD" in said and rec["result"]["tiles"][-1]["v"] == f"{low} to {high} USD"
    at = bill["head"].index("With the error of the heights")
    assert all((" to " in row[at]) == (row[1] in ("Cut", "Fill, compacted", "Taken away", "Brought in")) for row in bill["rows"]) and all(len(row) == len(bill["head"]) for row in bill["rows"])
    base = {"capacity_mw": 30.0, "energy_gwh": 100.0, "capex_per_mw": 1_000_000.0, "opex_per_mw_year": 40_000.0}
    e = lambda k, **x: toolbox.run("project_economics", {**base, **x}, out=tmp_path / k, log=quiet)["result"]      # noqa: E731
    plain, typed, linked = e("a"), e("b", other_capex=d["total"]), e("c", civil_bill=str(tmp_path / "q" / "bill_of_quantities.csv"))
    assert linked["data"]["cost_per_mwh"] == pytest.approx(typed["data"]["cost_per_mwh"], rel=1e-8) and linked["data"]["cost_per_mwh"] > plain["data"]["cost_per_mwh"]
    assert linked["data"]["capital"] == pytest.approx(30e6 + d["total"], abs=0.01) and any("counted twice" in c for c in linked["cautions"]) and not any("counted twice" in c for c in plain["cautions"])
    with pytest.raises(toolbox.ToolError, match="same currency"):
        e("d", civil_bill=str(tmp_path / "q" / "bill_of_quantities.csv"), currency="KES")


def test_clay_that_cannot_drain_holds_by_its_strength_and_soil_without_any_is_refused(tmp_path):
    a = {"moment_mnm": 200.0, "horizontal_kn": 2000.0, "vertical_kn": 12000.0, "terrain": "flat"}
    r = toolbox.run("foundations", {**a, "friction_deg": 0, "cohesion_kpa": 100}, out=tmp_path / "clay", log=quiet)["result"]["data"]
    c = r["checks"]
    assert c["sliding"] == pytest.approx(c["area_m2"] * 100.0 / 2000.0, rel=1e-6)
    with pytest.raises(toolbox.ToolError, match="needs piles"):
        toolbox.run("foundations", {**a, "friction_deg": 0}, out=tmp_path / "none", log=quiet)


def test_a_road_with_vertical_cuts_is_found_too(tmp_path):
    r = toolbox.run("access_roads", {"side_cut": 0}, out=tmp_path, log=quiet, example=True)["result"]["data"]
    assert r["total_m"] > 1000 and not r["unreached"]
