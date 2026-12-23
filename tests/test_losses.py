"""The table of losses (energy/losses.py) and its tool, against hand calculations.

Reference cases: today's table gives today's figure to the last bit; every loss that follows the hours against a few
records worked out by hand; the export limit taken last; what is counted twice is found, and what is not is left alone.
Run: python -m pytest tests/test_losses.py -q"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.energy import EnergyError, budget, losses, series  # noqa: E402

quiet = lambda m: None  # noqa: E731
item = losses.item


def of(mw, **kw):
    return series.Series(mw=np.array(mw, dtype=float), step_h=kw.pop("step_h", 1.0), **{k: np.array(v) for k, v in kw.items()})


# ---------- the table ----------

def test_todays_table_gives_todays_loss_exactly():
    items = losses.from_budget()
    assert len(items) == 7 and losses.factor(items) == budget.loss_factor()                    # equal, not nearly equal
    own = [{"group": "Availability", "item": "Turbine availability", "pct": 4.0, "basis": "contract"}, {"item": "Dust", "pct": 0.7, "basis": ""}]
    assert losses.factor(losses.from_budget(own)) == budget.loss_factor(own) == (1 - 4.0 / 100) * (1 - 0.7 / 100)
    assert [i.category for i in items] == ["turbine_availability", "bop_availability", "grid_availability", "electrical", "power_curve", "degradation", "operational"]
    assert all(i.basis == losses.ASSUMED and i.source for i in items) and losses.check(items) == []
    assert budget.loss_factor(losses.to_budget(items)) == budget.loss_factor()                 # and back into Layout and energy
    assert losses.waterfall(items, 100.0)[-1]["after"] == pytest.approx(100 * budget.loss_factor(), rel=1e-14)    # in another order, the same total


def test_the_table_goes_out_to_a_file_and_comes_back_the_same(tmp_path):
    items = losses.from_budget() + [item("icing", None, None, losses.NOT_CONSIDERED), item("Wakes of neighbouring farms", "North farm, planned", 1.0 / 3.0, losses.CALCULATED, "wake run, with \"24\" turbines", 0.2),
                                    item("degradation", "Leading edge", 1.5, losses.MEASURED, "ünit records", covers="icing;noise")]
    losses.to_csv(items, tmp_path / "a.csv")
    losses.to_json(items, tmp_path / "a.json")
    assert losses.read(tmp_path / "a.csv") == losses.read(tmp_path / "a.json") == items
    losses.to_csv(items, tmp_path / "b.csv")
    assert (tmp_path / "a.csv").read_bytes() == (tmp_path / "b.csv").read_bytes()


@pytest.mark.parametrize("kw, words", [
    ({"category": "luck", "pct": 1}, "not a loss category"), ({"category": "icing", "pct": -1}, "from 0 to less than 100"), ({"category": "icing", "pct": 100}, "from 0 to less than 100"),
    ({"category": "icing", "pct": "much"}, "not a number"), ({"category": "icing"}, "has no figure"), ({"category": "icing", "pct": 1, "basis": "guessed"}, "has the basis"),
    ({"category": "icing", "pct": 1, "basis": losses.MEASURED}, "say in 'source'"), ({"category": "icing", "pct": 1, "basis": losses.NOT_CONSIDERED}, "one or the other"),
    ({"category": "icing", "pct": 1, "covers": "luck"}, "covers 'luck'")])
def test_a_row_that_cannot_stand_is_refused(kw, words):
    with pytest.raises(EnergyError, match=words):
        item(**kw)


def test_what_nobody_looked_at_is_named():
    left = losses.not_considered(losses.from_budget(), dealt_with=("wake_internal",))
    assert left == ["wake_external", "blockage", "hysteresis", "icing", "other", "export_limit"]       # the lumps hold heat, noise, flicker and wildlife
    assert "icing" in losses.not_considered([item("icing", None, None, losses.NOT_CONSIDERED)])


def test_degradation_over_the_life_and_the_uncertainty_of_the_losses():
    assert losses.degradation_mean_pct(1.0, 2) == pytest.approx(0.5)                           # (1 + 0.99) / 2 = 0.995
    assert losses.degradation_mean_pct(10.0, 3) == pytest.approx(100 * (1 - (1 + 0.9 + 0.81) / 3))
    assert losses.degradation_mean_pct(0.0, 25) == 0.0 and losses.degradation_mean_pct(2.0, 1) == pytest.approx(0.0, abs=1e-12)
    s, silent = losses.sigma_pct([item("icing", None, 10, sigma_pct=2.7), item("other", None, 20, sigma_pct=3.2), item("electrical", None, 2)])
    assert s == pytest.approx(5.0) and silent == 1                                             # 2.7 / 0.9 = 3 and 3.2 / 0.8 = 4: 5


# ---------- counted twice ----------

def levels(items, **kw):
    return [f["level"] for f in losses.check(items, **kw)]


def test_a_loss_counted_twice_is_refused_or_questioned():
    wake, noise, grid = item("wake_internal", None, 8, losses.CALCULATED, "wake run"), item("noise", None, 1), item("grid_availability", None, 1)
    assert levels([wake]) == [losses.REFUSED] and levels([wake], starts_from=losses.GROSS) == []
    assert levels([grid], starts_from=losses.NET) == [losses.REFUSED] and levels([], starts_from=losses.NET) == []
    assert levels([noise], noise_mode_curve=True) == [losses.REFUSED] and levels([noise]) == []
    assert levels([], calculated=("noise",), noise_mode_curve=True) == [losses.REFUSED]
    assert levels([grid], export_zeros=True) == [losses.REFUSED] and levels([grid]) == []
    assert levels([item("wake_external", None, 1)], neighbours_in_wakes=True) == [losses.REFUSED]
    assert levels([item("export_limit", None, 2)]) == [losses.LOOK] and levels([item("export_limit", None, 2)], calculated=("export_limit",)) == [losses.REFUSED]
    assert levels([item("electrical", "Cables", 1), item("electrical", "cables ", 1)]) == [losses.REFUSED]
    assert levels([item("electrical", "Cables", 1), item("electrical", "Transformers", 1)]) == [losses.LOOK]
    # hysteresis in the power curve row and on its own
    curve = item("power_curve", "Power curve performance", 2, source="turbulence, shear and high wind hysteresis")
    assert levels([curve], calculated=("hysteresis",)) == [losses.LOOK] and levels([curve, item("hysteresis", None, 0.4)]) == [losses.LOOK]
    assert levels([item("power_curve", None, 2, source="turbulence; hysteresis not included")], calculated=("hysteresis",)) == []
    assert levels([item("hysteresis", None, 0.4)], calculated=("hysteresis",)) == [losses.REFUSED]
    # the program's own lump holds the heat: said, not refused, and a row with no figure counts nothing twice
    assert set(levels(losses.from_budget(), calculated=("high_temperature",))) == {losses.LOOK}
    assert levels([item("noise", None, 0), item("icing", None, None, losses.NOT_CONSIDERED)], noise_mode_curve=True, calculated=("icing",)) == []
    with pytest.raises(EnergyError, match="taken off twice.*after wakes"):
        losses.refuse(losses.check([wake]))


# ---------- the hours ----------

def test_the_losses_that_follow_the_hours_against_the_hand_calculation():
    """10 MW farm, four hours at 10, 8, 4 and 0 MW: 22 MWh. Heat holds the first hour to 9: 21. A tenth is lost in the
    cables: 8.1, 7.2, 3.6, 0 = 18.9. The connection takes 7.5: 7.5, 7.2, 3.6 = 18.3 MWh."""
    s = of([10, 8, 4, 0], temp=[40.0, 20.0, 45.0, 45.0])
    r = losses.sequence(s, [item("electrical", None, 10)], losses.Timed(derating=[(35, 100), (40, 90), (50, 90)], export_limit_mw=7.5), 10.0)
    assert [x["category"] for x in r["rows"]] == ["high_temperature", "electrical", "export_limit"]
    assert [x["loss"] for x in r["rows"]] == pytest.approx([1.0, 2.1, 0.6]) and r["mw"] == pytest.approx([7.5, 7.2, 3.6, 0])
    assert r["total_pct"] == pytest.approx(100 * (1 - 18.3 / 22)) and r["end_mwh"] == pytest.approx(18.3)
    assert r["rows"][2]["alone_pct"] == pytest.approx(100 * 3.0 / 22)                          # alone it would take 2.5 and 0.5
    assert [x["records"] for x in r["rows"]] == [1, 3, 1]
    left = np.prod([1 - x["pct"] / 100 for x in r["rows"]])
    assert left == pytest.approx(1 - r["total_pct"] / 100, rel=1e-12)                          # the rows multiply to the total


def test_fixed_percentages_through_the_hours_are_todays_product():
    s = of(np.random.default_rng(1).uniform(0, 40, 500))
    r = losses.sequence(s, losses.from_budget(), losses.Timed(), 42.0)
    assert r["total_pct"] == pytest.approx(100 * (1 - budget.loss_factor()), rel=1e-12)
    half = losses.sequence(of([5.0, np.nan, 3.0], step_h=0.5), [item("other", None, 50)], losses.Timed(), 5.0)
    assert half["start_mwh"] == pytest.approx(4.0) and half["end_mwh"] == pytest.approx(2.0) and half["records"] == 2      # a gap is no energy and no calm


def test_a_turbine_stopped_by_high_wind_waits_for_the_restart_speed():
    ws = [20, 25, 24, 22, 20.9, 24, np.nan, 26, np.nan, 24]
    assert list(losses.stopped_by_wind(ws, 25, 21)) == [False, True, True, True, False, False, False, True, False, False]
    assert not losses.stopped_by_wind([24.9, 24, 23], 25, 21).any()                            # never reached cut-out
    assert list(losses.stopped_by_wind([26, 24, 26, 24], 25, 25)) == [True, False, True, False]   # no hysteresis: only past cut-out
    r = losses.sequence(of([10, 0, 10, 10, 10], ws=[20, 25, 24, 22, 20.9]), [], losses.Timed(restart=21), 10.0)
    assert r["rows"][0]["loss"] == pytest.approx(20.0) and "lower limit" in r["cautions"][0]
    with pytest.raises(EnergyError, match="restart speed"):
        losses.stopped_by_wind(ws, 25, 26)


def test_short_stops_are_seen_in_the_10_minute_records_and_not_in_the_hours(tmp_path):
    """One hour of 24, 26, 24, 22, 20 and 24 m/s: past cut-out for ten minutes, then standing for two more records. A
    mean of 23.3 m/s shows none of it."""
    hour = [24, 26, 24, 22, 20, 24]
    curve = ([0, 5, 12, 25], [0, 0, 10, 10])
    assert losses.hysteresis_pct(hour, curve, 25, 21) == pytest.approx(100 * 2 / 5)               # five records under cut-out, two of them lost
    assert losses.hysteresis_pct([np.mean(hour)], curve, 25, 21) == 0.0
    s = of([10, 10], ws=[23.3, 12.0])
    r = losses.sequence(s, [], losses.Timed(restart=21, hysteresis=(40.0, "on 10-minute records")), 10.0)
    assert r["rows"][0]["pct"] == pytest.approx(40.0) and r["rows"][0]["source"] == "on 10-minute records" and not r["cautions"]
    import pandas as pd
    t = pd.date_range("2024-01-01", periods=24 * 6 * 40, freq="10min")
    rng = np.random.default_rng(8)
    ws = 11 * rng.weibull(2.0, len(t))
    pd.DataFrame({"ws_80m": ws, "sd_80m": 0.1 * ws}, index=pd.Index(t, name="Timestamp")).to_csv(tmp_path / "mast.csv")
    a = {**toolbox.get("loss_budget").example(tmp_path / "e"), "timeseries": str(tmp_path / "mast.csv")}
    with pytest.raises(toolbox.ToolError, match="need a factor"):
        toolbox.run("loss_budget", a, out=tmp_path / "x", log=quiet)
    row = next(x for x in toolbox.run("loss_budget", {**a, "timeseries_factor": 1.05}, out=tmp_path / "y", log=quiet)["result"]["data"]["steps"] if x["category"] == "hysteresis")
    s = series.read(a["generation"], "after_wake_mw")
    assert "10-minute records" in row["source"] and row["pct"] == pytest.approx(losses.hysteresis_pct(ws * 1.05, series.farm_curve(s.ws, s.mw), 25, 21), rel=1e-6) and row["pct"] > 0


def test_curtailment_orders_hold_only_where_every_condition_is_met(tmp_path):
    f = tmp_path / "orders.csv"
    f.write_text("name,kind,months,hours,ws_from,ws_to,wd_from,wd_to,temp_from,temp_to,max_power_pct,turbines_pct\n"
                 "Bats,wildlife,4-10,18-6,,6,,,10,,0,\nNorth homes,noise,,22-6,,,330,30,,,50,40\n", encoding="utf-8")
    bats, north = losses.read_rules(f)
    assert bats.months == (4, 5, 6, 7, 8, 9, 10) and bats.hours == (0, 1, 2, 3, 4, 5, 18, 19, 20, 21, 22, 23) and bats.max_power_pct == 0 and bats.turbines_pct == 100
    s = of([2, 2, 2, 2, 2, 10, 10, 10], month=[4, 4, 4, 3, 10, 1, 1, 1], hour=[18, 6, 5, 20, 20, 23, 23, 23], ws=[5, 5, 6, 5, 5, 12, 12, 12],
           temp=[12, 12, 12, 12, 9, 5, 5, 5], wd=[90, 90, 90, 90, 90, 350, 30, np.nan])
    on, _ = losses.rule_hours(bats, s)
    assert list(on) == [True] + [False] * 7                                                    # then: the hour, the wind, the month, the cold
    r = losses.sequence(s, [], losses.Timed(rules=[bats, north]), 10.0)
    assert [x["item"] for x in r["rows"]] == ["North homes", "Bats"]                           # noise before wildlife, whatever the file's order
    assert r["rows"][0]["loss"] == pytest.approx(4.0)                                          # two hours, 40 % of the farm from 4 to 2 MW
    assert r["rows"][1]["loss"] == pytest.approx(2.0) and "1 records miss a value" in r["cautions"][0]
    assert losses.span("11-2", 1, 12) == (1, 2, 11, 12) and losses.span("3;5", 1, 12) == (3, 5) and losses.span("", 1, 12) is None
    with pytest.raises(EnergyError, match="outside 1 to 12"):
        losses.span("4-13", 1, 12)
    f.write_text("name,kind\nAll year,noise\n", encoding="utf-8")
    with pytest.raises(EnergyError, match="no condition"):
        losses.read_rules(f)
    with pytest.raises(EnergyError, match="needs the wind speed"):
        losses.sequence(of([1.0, 2.0], month=[4, 4], hour=[20, 20]), [], losses.Timed(rules=[bats]), 10.0)


def test_outages_that_follow_the_wind_cost_more_energy_than_time():
    """5 and 10 m/s give 1 and 8 MW. An outage in proportion to the wind weighs the hours 2/3 and 4/3: a tenth of the
    time takes 0.1 x (1 x 2/3 + 8 x 4/3) / 9 = 12.6 % of the energy."""
    s, down = of([1, 8], ws=[5.0, 10.0]), [item("turbine_availability", None, 10)]
    assert losses.sequence(s, down, losses.Timed(), 8.0)["total_pct"] == pytest.approx(10.0)
    r = losses.sequence(s, down, losses.Timed(outage_wind_link=1.0), 8.0)
    assert r["total_pct"] == pytest.approx(100 * 0.1 * (2 / 3 + 32 / 3) / 9) and "an assumption" in r["rows"][0]["source"]


def test_a_series_that_cannot_be_right_is_refused():
    with pytest.raises(EnergyError, match="above the capacity"):
        losses.sequence(of([5.0, 12.0]), [], losses.Timed(), 10.0)
    with pytest.raises(EnergyError, match="air temperature of every record"):
        losses.sequence(of([5.0]), [], losses.Timed(derating=[(30, 100), (40, 50)]), 10.0)
    with pytest.raises(EnergyError, match="at least two rows"):
        losses.hot_cap([30.0], [(30, 100)])


# ---------- the tool ----------

def test_the_tool_works_out_a_year_and_takes_its_own_table_back(tmp_path):
    rec = toolbox.run("loss_budget", example=True, out=tmp_path / "a", log=quiet)
    d = rec["result"]["data"]
    assert rec["label"] == "Experimental" and d["is_a_year"]
    assert d["energy_after_gwh"] == pytest.approx(d["energy_before_gwh"] * (1 - d["total_pct"] / 100), rel=1e-9)
    assert sum(x["loss"] for x in d["steps"]) / 1000 == pytest.approx(d["energy_before_gwh"] - d["energy_after_gwh"], rel=1e-9)     # the rows close
    limit = d["steps"][-1]
    assert limit["category"] == "export_limit" and limit["pct"] < limit["alone_pct"]           # what is lost before it is not curtailed again
    assert all(x["loss"] > 0 for x in d["steps"]) and "wake_external" in d["not_considered"] and d["double_counting"]
    again = toolbox.run("loss_budget", {**rec["inputs"], "losses": str(tmp_path / "a" / "losses.csv")}, out=tmp_path / "b", log=quiet)
    assert again["result"]["data"]["total_pct"] == pytest.approx(d["total_pct"], rel=1e-12) and "Worked out again" in again["result"]["notes"][0]
    for f in ("losses.csv", "losses.json", "output_after_losses.csv"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes(), f        # the same inputs, the same bytes


def test_the_tool_without_hours_gives_todays_loss_and_refuses_what_it_cannot_do(tmp_path):
    r = toolbox.run("loss_budget", {"energy_gwh": 200}, out=tmp_path / "a", log=quiet)["result"]
    assert r["data"]["total_pct"] == 100 * (1 - budget.loss_factor()) and r["data"]["energy_after_gwh"] == pytest.approx(200 * budget.loss_factor())
    g = toolbox.run("loss_budget", {"energy_gwh": 200, "starts_from": "gross", "wake_loss_pct": 10}, out=tmp_path / "b", log=quiet)["result"]
    assert g["data"]["energy_after_gwh"] == pytest.approx(180 * budget.loss_factor()) and g["data"]["losses"][0]["basis"] == "calculated"
    with pytest.raises(toolbox.ToolError, match="need the hourly output"):
        toolbox.run("loss_budget", {"energy_gwh": 200, "export_limit_mw": 10}, out=tmp_path / "c", log=quiet)
    with pytest.raises(toolbox.ToolError, match="taken off twice"):
        toolbox.run("loss_budget", {"energy_gwh": 200, "starts_from": "net"}, out=tmp_path / "d", log=quiet)
