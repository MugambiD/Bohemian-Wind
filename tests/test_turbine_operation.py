"""Operating modes, storm stops and hot air on a time series, against hand figures and a plain loop.
Run: python -m pytest tests/test_turbine_operation.py -q"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind.energy import budget  # noqa: E402
from bohemian_wind.turbines import TurbineError, invented  # noqa: E402
from bohemian_wind.turbines import operation as op  # noqa: E402

R = 1.225


def frame(ws, start="2025-01-01", freq="10min", **cols):
    return pd.DataFrame({"ws": np.asarray(ws, float), **cols}, index=pd.date_range(start, periods=len(ws), freq=freq))


def quiet_only():
    t = invented.turbine()
    t.temperature.derating, t.temperature.min_c, t.temperature.max_c = [], None, None
    return t


def test_after_a_storm_the_turbine_waits_for_the_re_cut_in():
    """Cut-out 25, re-cut-in 22: stopped at 26, still at 24 and 23, running again from 21.9 on."""
    ws = [20, 26, 24, 23, 21.9, 24, 25, 22]
    assert op.storm_stops(np.array(ws), np.full(len(ws), 1 / 6), 25.0, 22.0).tolist() == [False, True, True, True, False, False, False, False]
    r = op.simulate(quiet_only(), frame(ws), R)
    # every record with power gives 4,000 kW; without waiting 7 of 8 records run, with it 5 of 8
    assert r["losses"][0]["pct"] == pytest.approx(100 * 2 / 7, rel=1e-3) and r["normal_mwh"] == pytest.approx(4.0 * 8766 * 7 / 8, rel=1e-3)
    assert r["losses"][0]["hours"] == pytest.approx(8766 * 2 / 8) and "above the cut-out 1096 hours" in r["losses"][0]["basis"]


def loop(ws, hours, cut_out, back):
    """The same rule as a plain loop, record by record."""
    out, still, since = [], False, 0.0
    first = True
    for v, h in zip(ws, hours):
        since += h
        if not np.isfinite(v):
            out.append(False)
            continue
        if not first and since > op.GAP_H + 1e-9:
            still = False
        first = False
        since = 0.0
        still = True if v > cut_out else False if v <= back else still
        out.append(still)
    return out


def test_the_storm_rule_against_a_plain_loop_with_gaps():
    rng = np.random.default_rng(3)
    for n in range(6):
        ws = np.abs(np.cumsum(rng.normal(0, 1.5, 4000)) % 40 - 5)
        ws[rng.random(4000) < 0.05] = np.nan
        for a in rng.integers(0, 3900, 12):
            ws[a:a + 15] = np.nan                                    # gaps longer than an hour
        h = np.full(4000, 1 / 6)
        assert op.storm_stops(ws, h, 25.0, 21.0).tolist() == loop(ws, h, 25.0, 21.0), n


def test_a_quiet_mode_at_night_by_hand():
    """12 m/s all year. At night (22 to 06, a third of the day) the quiet mode gives 3,000 kW instead of 4,000."""
    t = quiet_only()
    s = frame(np.full(365 * 24, 12.0), freq="h", wd=np.full(365 * 24, 350.0))
    night = op.Rule("nights", "quiet 101", hours=(22.0, 6.0))
    r = op.simulate(t, s, R, [night])
    p0, p1 = (float(np.interp(12.0, m.tables[2].ws, m.tables[2].power_kw)) for m in t.modes[:2])
    assert r["final_mwh"] == pytest.approx(8.766 * (2 * p0 + p1) / 3, rel=1e-6)
    assert r["losses"][1]["pct"] == pytest.approx(100 * (p0 - p1) / p0 / 3, rel=1e-6) and r["losses"][1]["hours"] == pytest.approx(8766 / 3)
    # the same with directions over north, and none when the wind comes from elsewhere
    north = op.Rule("nights, northerly", "Quiet 101", hours=(22.0, 6.0), sector=(330.0, 30.0))
    assert op.simulate(t, s, R, [north])["final_mwh"] == pytest.approx(r["final_mwh"])
    assert op.simulate(t, s.assign(wd=180.0), R, [north])["total_loss_pct"] == pytest.approx(0.0, abs=1e-9)
    # a clock three hours behind local time moves which records are night, not how many
    moved = op.simulate(t, s, R, [night], clock_offset_h=3.0)
    assert moved["losses"][1]["hours"] == pytest.approx(8766 / 3, rel=1e-3)
    assert op.simulate(t, s, R)["by_mode"][1]["against_normal_pct"] == pytest.approx(100 * (p1 / p0 - 1))


def test_stops_for_wildlife_and_the_first_rule_wins():
    t = quiet_only()
    n = 24 * 365
    ws = np.tile([4.0, 5.0, 7.0, 12.0], n // 4)
    s = frame(ws, freq="h", temp=np.full(n, 15.0))
    bats = op.Rule("bats", "stop", hours=(18.0, 6.0), months=(4, 5, 6), ws=(None, 6.0), temp=(10.0, None))
    r = op.simulate(t, s, R, [bats, op.Rule("nights", "Quiet 101", hours=(18.0, 6.0))])
    days = 30 + 31 + 30
    assert r["losses"][1]["hours"] == pytest.approx(days / 365.25 * 8766 / 2 / 2, rel=1e-3)      # half the day, two speeds of four
    assert r["losses"][2]["hours"] == pytest.approx(8766 / 2 - r["losses"][1]["hours"], rel=1e-3)   # what the first rule took is not taken again
    assert "months 4, 5, 6" in r["losses"][1]["basis"] and "below 6 m/s" in r["losses"][1]["basis"]


def test_power_is_held_back_in_hot_air():
    """The invented turbine may give 100 % up to 30, 80 % at 40, 50 % at 45 and nothing above 45 degrees."""
    t = invented.turbine()
    n = 24 * 365
    s = frame(np.full(n, 15.0), freq="h", temp=np.tile([20.0, 35.0, 40.0, 46.0], n // 4))
    r = op.simulate(t, s, R)
    p = float(np.interp(15.0, t.mode().tables[2].ws, t.mode().tables[2].power_kw))
    assert r["final_mwh"] == pytest.approx(8.766 * (p + 3600 + 3200 + 0) / 4, rel=1e-6)          # 90 % half-way between 30 and 40
    assert r["losses"][-1]["item"].startswith("Power held back") and r["losses"][-1]["hours"] == pytest.approx(8766 * 0.75)
    higher = op.simulate(t, s, R, temp_above_sensor_m=100.0)                                      # 0.65 degrees colder at the hub
    assert higher["final_mwh"] > r["final_mwh"]
    blind = op.simulate(t, s.drop(columns="temp"), R)
    assert any("not known, which does not mean it is nil" in x for x in blind["notes"]) and len(blind["losses"]) == 1


def test_the_losses_multiply_to_the_total_and_fit_the_table_of_losses():
    rng = np.random.default_rng(1)
    n = 6 * 24 * 365
    s = frame(rng.weibull(1.9, n) * 11.0, wd=rng.uniform(0, 360, n), temp=rng.normal(28, 8, n))
    r = op.simulate(invented.turbine(), s, 1.05, [op.Rule("nights", "Quiet 101", hours=(22, 6)), op.Rule("south", "stop", sector=(170, 190))])
    kept = np.prod([1 - x["pct"] / 100 for x in r["losses"]])
    assert len(r["losses"]) == 4 and kept * r["normal_mwh"] == pytest.approx(r["final_mwh"], rel=1e-9)
    assert sum(x["mwh"] for x in r["losses"]) == pytest.approx(r["normal_mwh"] - r["final_mwh"])
    assert float(r["power_kw"].mean()) * 8.766 == pytest.approx(r["final_mwh"], rel=5e-3)
    rows = budget.losses_table(r["losses"])                                                          # as the energy step reads its table
    assert budget.loss_factor(rows) == pytest.approx(kept, abs=2e-4)
    # against the Weibull integral of the same wind, with no losses
    from bohemian_wind.turbines import density, energy
    plain = energy.gross_mwh(density.at_density(invented.turbine(), 1.05), 1.0, 11.0, 1.9)
    assert r["normal_mwh"] == pytest.approx(plain, rel=0.01)


def test_every_calendar_month_counts_by_its_length():
    a = frame(np.full(31 * 24, 12.0), "2025-01-01", "h")
    b = frame(np.full(10 * 24, 6.0), "2025-07-01", "h")
    w, months = op.month_weights(a.index.append(b.index), np.ones(41 * 24, bool))
    assert months == 2 and w[:31 * 24].sum() == pytest.approx(w[31 * 24:].sum()) and w.sum() == pytest.approx(8766)
    r = op.simulate(quiet_only(), pd.concat([a, b]), R)
    assert any("2 of the twelve calendar months" in x for x in r["notes"]) and any("longer than ten minutes" in x for x in r["notes"])


def test_a_schedule_comes_from_a_file_and_mistakes_are_named(tmp_path):
    f = tmp_path / "schedule.csv"
    f.write_text("name,mode,from_hour,to_hour,months,from_deg,to_deg,ws_min,ws_max,temp_min,temp_max,reason\n"
                 "nights,Quiet 101,22:00,06:30,,300,30,,,,,homes to the south\nbats,stop,18,6,11-2,,,,6,10,,\n")
    a, b = op.read_schedule(f)
    assert a.hours == (22.0, 6.5) and a.sector == (300.0, 30.0) and a.months == () and a.words() == "22:00 to 06:30; wind from 300 to 30 degrees"
    assert b.months == (1, 2, 11, 12) and b.ws == (None, 6.0) and b.temp == (10.0, None)
    for text, said in (("name,mode,colour\nx,stop,red\n", "not known: 'colour'"), ("name,mode\nx,\n", "names no mode"), ("name,mode,from_hour\nx,stop,25\n", "outside 0 to 24"),
                       ("name,mode,from_deg\nx,stop,20\n", "only one of"), ("name,mode,months\nx,stop,May\n", "not understood"), ("name,mode\n", "holds no rule")):
        f.write_text(text)
        with pytest.raises(TurbineError, match=said):
            op.read_schedule(f)
    s = frame(np.full(100, 10.0))
    with pytest.raises(TurbineError, match="no mode called 'Silent'"):
        op.simulate(quiet_only(), s, R, [op.Rule("x", "Silent")])
    with pytest.raises(TurbineError, match="needs the wind direction"):
        op.simulate(quiet_only(), s, R, [op.Rule("x", "stop", sector=(0, 90))])
    with pytest.raises(TurbineError, match="no valid wind speed"):
        op.simulate(quiet_only(), frame(np.full(10, np.nan)), R)
