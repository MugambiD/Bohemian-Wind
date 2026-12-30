"""The tools of the thin modules, each against a case worked out by hand: a battery beside the wind farm, the tariff
at which a project breaks even, and the same site check on several boundaries.
Run: python -m pytest tests/test_storage_price_and_sites.py -q"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.toolbox import economics, sites, storage  # noqa: E402

quiet = lambda m: None  # noqa: E731
BAT = {"limit_mw": 3.0, "power_mw": 10.0, "energy_mwh": 8.0, "round_trip": 0.64}        # 0.8 each way


# ---------- battery ----------

def test_a_battery_hour_by_hour_against_the_hand_calculation():
    """Hour 1: 10 made, 2 used, 8 to spare, 3 exported, 5 would be lost: 5 go in and 4 are stored. Hour 2: 5 missing:
    3.2 come out of the 4 stored, 1.8 are imported. Hour 3: made and used match."""
    r = storage.dispatch([10, 0, 6], [2, 5, 6], **BAT)
    assert list(r["used"]) == [2, 0, 6] and list(r["exported"]) == [3, 0, 0] and list(r["charged"]) == [5, 0, 0]
    assert list(r["curtailed"]) == [0, 0, 0]
    assert r["level"] == pytest.approx([4.0, 0.0, 0.0]) and r["to_load"] == pytest.approx([0, 3.2, 0]) and r["imported"] == pytest.approx([0, 1.8, 0])
    s = storage.summary(r, 8.0)
    assert s["given_back"] == pytest.approx(3.2) and s["lost"] == pytest.approx(1.8) and s["cycles"] == pytest.approx(0.4)


def test_a_battery_that_takes_every_surplus_and_one_that_gives_back_to_the_grid():
    r = storage.dispatch([10, 0], [2, 5], every_surplus=True, **BAT)              # the 3 that could be exported go in too
    assert list(r["exported"]) == [0, 0] and list(r["charged"]) == [8, 0]
    assert r["level"] == pytest.approx([6.4, 0.15]) and r["to_load"] == pytest.approx([0, 5]) and r["imported"] == pytest.approx([0, 0])
    r = storage.dispatch([10, 0], [0, 0], to_export=True, **BAT)                  # nobody to serve: back to the grid, inside the limit
    assert r["to_grid"] == pytest.approx([0, 3]) and r["level"] == pytest.approx([5.6, 5.6 - 3 / 0.8])


def test_a_battery_never_goes_past_its_power_its_energy_or_the_export_limit():
    r = storage.dispatch([50, 50, 0, 0], [0, 0, 30, 30], limit_mw=5.0, power_mw=10.0, energy_mwh=12.0, round_trip=0.81)
    assert max(r["charged"]) <= 10 and max(r["level"]) <= 12 + 1e-9 and max(r["to_load"]) <= 10 and max(r["exported"]) <= 5
    total = r["used"] + r["exported"] + r["curtailed"] + r["charged"]
    assert total == pytest.approx([50, 50, 0, 0])
    assert r["used"] + r["to_load"] + r["imported"] == pytest.approx([0, 0, 30, 30])


def test_the_battery_tool_balances_a_year_and_says_what_it_leaves_out(tmp_path):
    rec = toolbox.run("storage", example=True, out=tmp_path / "run", log=quiet)
    d = rec["result"]["data"]
    assert d["reconcile_generation_mwh"] < 1e-6 and d["reconcile_demand_mwh"] < 1e-6
    assert d["with"]["imported"] < d["without"]["imported"] and d["with"]["curtailed"] < d["without"]["curtailed"]
    assert len((tmp_path / "run" / "battery_hourly.csv").read_text("utf-8").splitlines()) == 8761
    assert "No forecast, price, ageing or grid service" in " ".join(rec["result"]["notes"]) and rec["label"] == "Experimental"
    with pytest.raises(toolbox.ToolError, match="something to do"):
        toolbox.run("storage", {**storage._example(tmp_path / "x"), "demand": None, "export_limit_mw": None, "constant_demand_mw": 0}, out=tmp_path / "r2", log=quiet)


# ---------- cost of energy ----------

def test_the_break_even_tariff_against_the_annuity_formula():
    """60 MW at 1.4 million a MW and 6 million more is 90 million. Over 25 years at 8 % the yearly share is 0.0936788:
    8.4311 million, and 2.4 million to run it: 10.8311 million for 200 GWh, or 54.16 a MWh."""
    assert economics.recovery(8.0, 25) == pytest.approx(0.0936788, abs=1e-7)
    assert economics.recovery(10.0, 10) == pytest.approx(0.1627454, abs=1e-7) and economics.recovery(0.0, 25) == pytest.approx(0.04)
    m = economics.price(60, 200, 1_400_000, 6_000_000, 40_000, 0, 25, 8)
    assert m["capital"] == 90_000_000 and m["running"] == 2_400_000 and m["cost_per_mwh"] == pytest.approx(54.155, abs=0.001)
    assert economics.price(60, 200, 1_400_000, 6_000_000, 40_000, 0, 25, 0)["cost_per_mwh"] == pytest.approx(30.0)      # no return: 3.6 + 2.4 million


def test_the_return_is_the_one_that_gives_the_tariff_back():
    assert economics.return_of(1000, 162.7454, 10) == pytest.approx(10.0, abs=1e-3)
    assert economics.return_of(1000, 100.0, 10) == pytest.approx(0.0, abs=1e-6)
    assert economics.return_of(1000, 99.0, 10) is None and economics.return_of(1000, -5, 10) is None
    m = economics.price(60, 200, 1_400_000, 6_000_000, 40_000, 2, 25, 8)
    assert economics.return_of(m["capital"], 1000 * 200 * m["cost_per_mwh"] - m["running"], 25) == pytest.approx(8.0, abs=1e-6)


def test_the_price_tool_uses_only_the_users_costs_and_is_no_financial_model(tmp_path):
    rec = toolbox.run("project_economics", example=True, out=tmp_path / "run", log=quiet)
    r = rec["result"]
    assert "54.2 USD per MWh" in r["headline"] and rec["label"] == "Experimental"
    text = json.dumps(r).lower()
    assert "tax" in text and "debt" in text
    for word in ("bankable", "feasib", "investment"):
        assert word not in text, word
    with pytest.raises(toolbox.ToolError):                       # no cost of its own to fall back on
        toolbox.run("project_economics", {"capacity_mw": 10, "energy_gwh": 30}, out=tmp_path / "r2", log=quiet)


def test_a_second_turbine_changes_only_the_turbines_price(tmp_path):
    a = {"capacity_mw": 100, "energy_gwh": 300, "capex_per_mw": 1_500_000, "turbine_per_mw": 1_000_000, "second_per_mw": 500_000, "opex_per_mw_year": 45_000,
         "return_pct": 8, "years": 25, "turbine_name": "Make A", "second_name": "Make B"}
    r = toolbox.run("project_economics", a, out=tmp_path / "run", log=quiet)["result"]
    # by hand: factor 0.0936788; A: 150 M x factor + 4.5 M = 18.5518 M over 300 GWh; B: 100 M x factor + 4.5 M = 13.8679 M
    assert r["data"]["cost_per_mwh"] == pytest.approx(61.8394, abs=1e-3)
    assert r["data"]["second"]["cost_per_mwh"] == pytest.approx(46.2263, abs=1e-3) and r["data"]["second"]["capital"] == pytest.approx(100e6)
    assert "Make B" in r["headline"] and any("same energy" in c for c in r["cautions"]) and any("same running cost" in c for c in r["cautions"])
    alone = toolbox.run("project_economics", {k: v for k, v in a.items() if k not in ("turbine_per_mw", "second_per_mw")}, out=tmp_path / "alone", log=quiet)["result"]
    assert alone["data"]["second"] is None and alone["data"]["cost_per_mwh"] == r["data"]["cost_per_mwh"]      # the first turbine's figures do not move
    for bad, word in (({"turbine_per_mw": None}, "first turbine's own price"), ({"turbine_per_mw": 2_000_000}, "more than the capital cost")):
        with pytest.raises(toolbox.ToolError, match=word):
            toolbox.run("project_economics", {**a, **bad}, out=tmp_path / "bad", log=quiet)


# ---------- several sites ----------

def test_several_sites_get_exactly_the_single_site_check_and_no_rank(tmp_path):
    a = sites._example(tmp_path / "in")
    rec = toolbox.run("compare_sites", a, out=tmp_path / "run", log=quiet)
    got = rec["result"]["data"]["sites"]
    assert [g["name"] for g in got] == ["Village side (invented)", "Open side (invented)", "Small block (invented)"]        # the order of the file
    for i, g in enumerate(got):
        folder = next((tmp_path / "run").glob(f"{i + 1:02d}_*"))
        one = toolbox.run("site_check", {"boundary": str(folder / "boundary_given.geojson"), "map": "file", "map_file": a["map_file"], "buildings_file": a["buildings_file"], "terrain": "flat"},
                          out=tmp_path / f"one{i}", log=quiet)["result"]["data"]
        assert g["left_km2"] == pytest.approx(one["left_km2"]) and g["capacity_mw"] == pytest.approx(one["capacity"]["mw"]) and g["homes_inside"] == one["homes_inside"]
        assert (folder / "decision_record.html").is_file()
    text = json.dumps(rec["result"]).lower()
    assert "nothing is scored or ranked" in text and "best site" not in text and "score:" not in text


def test_several_sites_says_what_is_wrong_with_a_file(tmp_path):
    ring = [[35, -5], [35.02, -5], [35.02, -4.98], [35, -5]]
    poly = {"type": "Feature", "properties": {"name": "A"}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
    f = tmp_path / "s.geojson"
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [poly]}))
    with pytest.raises(toolbox.ToolError, match="two or more boundaries"):
        sites.outlines(f)
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [poly, poly]}))
    assert [s["name"] for s in sites.outlines(f)] == ["A (1)", "A (2)"]          # the same name twice is told apart
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [{**poly, "properties": {"name": f"S{i}"}} for i in range(13)]}))
    with pytest.raises(toolbox.ToolError, match="at most 12"):                    # a free public server is not asked without end
        toolbox.run("compare_sites", {"boundaries": str(f), "map": "download"}, out=tmp_path / "r", log=quiet)
