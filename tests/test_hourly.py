"""The wind farm's output hour by hour (energy/hourly.py), for hybrid design tools.
Run: python -m pytest tests/test_hourly.py -q"""
import csv
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind.energy import EnergyError, hourly  # noqa: E402


def _table(ws_rated=12.0, cap=10.0):
    """A made-up farm: output rises with the cube of the speed to rated, wakes take a fifth from the north."""
    ws = np.arange(0.0, hourly.WS_MAX + 1e-9, hourly.WS_STEP)
    wd = np.arange(0.0, 360.0, hourly.WD_STEP)
    p = np.where(ws < 3, 0.0, np.minimum((ws / ws_rated) ** 3, 1.0) * cap)
    p[ws > 25] = 0.0
    gross = np.tile(p, (len(wd), 1))
    net = gross.copy()
    net[np.abs((wd + 180) % 360 - 180) < 30] *= 0.8
    w = np.full(len(wd), 1.0 / len(wd))
    return {"ws": ws, "wd": wd, "gross_mw": gross, "net_mw": net, "weights": w}


def test_records_become_hours_with_two_thirds_needed():
    t = pd.date_range("2025-01-01", periods=18, freq="10min")
    ws = pd.Series(np.r_[np.full(6, 6.0), [8.0, 8.0, 8.0, np.nan, np.nan, np.nan], np.full(6, 10.0)], index=t)
    wd = pd.Series(np.r_[[350, 10, 350, 10, 350, 10], np.full(6, 90.0), np.full(6, 180.0)], index=t)
    h = hourly.hours(ws, wd)
    assert list(h.index) == list(pd.date_range("2025-01-01", periods=3, freq="h"))
    assert h["ws"].iloc[0] == pytest.approx(6.0) and np.isnan(h["ws"].iloc[1]) and h["ws"].iloc[2] == pytest.approx(10.0)
    assert min(h["wd"].iloc[0], 360 - h["wd"].iloc[0]) < 1e-6            # 350 and 10 average to north, not to 180
    assert np.isnan(h["wd"].iloc[1]) and h["wd"].iloc[2] == pytest.approx(180.0)


def test_both_kinds_of_step_1_time_series_are_read(tmp_path):
    t = pd.date_range("2025-01-01", periods=12, freq="10min")
    a = tmp_path / "a"
    a.mkdir()
    pd.DataFrame({"ws_80m": 8.0, "ws_60m": 7.0, "wd_78m": [90.0] * 6 + [np.nan] * 6, "wd_40m": 100.0}, index=t
                 ).rename_axis("Timestamp").to_csv(a / "timeseries_by_height.csv")
    ws, wd, name = hourly._read_series(a, 80.0)
    assert name == "timeseries_by_height.csv" and ws.iloc[0] == 8.0
    assert wd.iloc[0] == 90.0 and wd.iloc[-1] == 100.0              # the nearest vane, its gaps from the next
    b = tmp_path / "b"
    b.mkdir()
    pd.DataFrame({"Ch1 raw": 1.0, "WS_80m_combined": 9.0, "WD_80m_combined": 45.0}, index=t).to_csv(b / "timeseries_with_flags.csv")
    ws, wd, _ = hourly._read_series(b, 80.0)                        # SymphoniePRO route: an unnamed time column
    assert ws.iloc[0] == 9.0 and wd.iloc[0] == 45.0 and ws.index[1] == t[1]
    with pytest.raises(EnergyError, match="no wind speed at 50 m"):
        hourly._read_series(b, 50.0)
    with pytest.raises(EnergyError, match="summary tables"):
        hourly._read_series(tmp_path, 80.0)


def test_the_scatter_comes_with_the_records_where_the_file_has_it(tmp_path):
    from bohemian_wind import report
    t = pd.date_range("2025-01-01", periods=12, freq="10min")
    pd.DataFrame({"ws_80m": 8.0, "sd_80m": 0.9, "wd_78m": 90.0}, index=t).rename_axis("Timestamp").to_csv(tmp_path / "timeseries_by_height.csv")
    assert hourly._read_series(tmp_path, 80.0, scatter=True)[2].iloc[3] == 0.9
    b = tmp_path / "b"
    b.mkdir()
    one = pd.Series(8.0, index=t)

    class Ds:
        data = pd.DataFrame({"Ch1": 8.0}, index=t)
    ctx = {"ds": Ds, "qc": {"valid": {}}, "an": {"heights": {80.0: {"ws": one, "sd": one / 10, "wd": one}, 60.0: {"ws": one, "sd": one * np.nan, "wd": None}}}}
    report.write_timeseries(b / "timeseries_with_flags.csv", ctx)
    assert hourly._read_series(b, 80.0, scatter=True)[2].iloc[0] == pytest.approx(0.8)
    assert hourly._read_series(b, 60.0, scatter=True)[2] is None and len(hourly._read_series(b, 80.0)) == 3
    from bohemian_wind.turbines import series
    assert "sd" in str(series.__dict__.get("_KINDS")) and "SD_80m_combined" in pd.read_csv(b / "timeseries_with_flags.csv").columns


def test_output_reads_the_table_between_speeds_and_without_a_direction():
    tab = _table()
    g, n = hourly.output([6.0, 6.25, 6.0, 30.0], [90.0, 90.0, 0.0, 90.0], tab)
    p6, p65 = (6 / 12) ** 3 * 10, (6.5 / 12) ** 3 * 10
    assert g[0] == pytest.approx(p6) and g[1] == pytest.approx((p6 + p65) / 2)
    assert n[2] == pytest.approx(0.8 * p6) and n[0] == pytest.approx(p6) and g[3] == 0.0
    _, n_none = hourly.output([6.0], [np.nan], tab)                       # no direction: the mean over directions
    share = (np.abs((tab["wd"] + 180) % 360 - 180) < 30).mean()
    assert n_none[0] == pytest.approx(p6 * (1 - 0.2 * share))


def _measured(months=14, start="2025-10-01", gap=None):
    t = pd.date_range(start, periods=24 * 31 * months, freq="h")
    t = t[t < pd.Timestamp(start) + pd.DateOffset(months=months)]
    rng = np.random.default_rng(1)
    h = pd.DataFrame({"ws": 7 + 2 * np.sin(2 * np.pi * t.hour / 24) + rng.normal(0, 1, len(t)),
                      "wd": (90 + rng.normal(0, 40, len(t))) % 360}, index=t)
    if gap is not None:
        h.loc[gap[0]:gap[1], ["ws", "wd"]] = np.nan
    return h


def test_a_typical_year_takes_each_month_from_the_fullest_measured_month():
    h = _measured(gap=("2026-10-05", "2026-10-09 23:00"))             # October measured twice; 2026's has a gap
    ty, used = hourly.typical_year(h)
    assert len(ty) == hourly.HOURS_YEAR and not ty["ws"].isna().any()
    assert used[10] == "2025-10" and used[11] == "2026-11" and used[1] == "2026-01"    # a tie: the later year
    assert (ty["source"] == "measured 2025-10").sum() == 31 * 24
    h2 = _measured(gap=("2025-10-05", "2025-10-09 23:00"))
    ty2, used2 = hourly.typical_year(h2)
    assert used2[10] == "2026-10"
    h3 = _measured(gap=("2025-10-05", "2025-10-09 23:00"))
    h3.loc["2026-10-05":"2026-10-06 23:00", ["ws", "wd"]] = np.nan    # both Octobers miss 5 and 6 October,
    h3.loc["2026-10-15":"2026-10-16 23:00", ["ws", "wd"]] = np.nan    # only 2026's the 15th and 16th
    ty3, used3 = hourly.typical_year(h3)
    octo = ty3[ty3.index.month == 10]
    assert used3[10] == "2026-10"
    assert (octo["source"] == "hour-of-day mean").sum() == 2 * 24
    assert (octo["source"] == "other year 2025-10").sum() == 2 * 24


def test_a_typical_year_needs_every_calendar_month():
    with pytest.raises(EnergyError, match="every calendar"):
        hourly.typical_year(_measured(months=10))


def test_the_calibration_meets_the_target():
    tab = _table()
    h = _measured()
    ty, _ = hourly.typical_year(h)
    target = float(hourly.output(ty["ws"].to_numpy(), ty["wd"].to_numpy(), tab)[1].sum() * 0.9) * 1.04
    s, e = hourly.calibrate(ty["ws"].to_numpy(), ty["wd"].to_numpy(), tab, 0.9, target)
    assert e == pytest.approx(target, rel=1e-4) and 1.0 < s < 1.04


def test_the_table_is_the_layouts_own_pywake_run():
    pytest.importorskip("py_wake")
    from bohemian_wind.energy import wakes
    from bohemian_wind.energy.turbine import Turbine, generic_model
    t = Turbine("Generic 4.2 MW", 4200, 150, 120)
    wt = generic_model(t, 1.15, 0.1)
    centres, f = np.arange(0, 360, 30.0), np.r_[np.full(6, 0.02), np.full(6, 0.98 / 6)]
    A, k = np.full(12, 9.0), np.full(12, 2.0)
    ratio = np.ones((2, 12))
    ratio[1] *= 1.1                                                     # the second turbine stands where it is 10 % windier
    x, y = np.array([0.0, 800.0]), np.array([0.0, 0.0])
    tab = hourly.farm_table(wakes.site_for(ratio, centres, f, A, k, 0.1), wt, x, y, "niayifar", centres, f)
    j9 = int(9.0 / hourly.WS_STEP)
    p = lambda v: float(wt.power(np.array([v]))[0]) / 1e6  # noqa: E731
    assert tab["gross_mw"][45, j9] == pytest.approx(p(9.0) + p(9.9), rel=1e-6)      # no wakes: each turbine in its own wind
    assert tab["net_mw"][135, j9] < tab["gross_mw"][135, j9] * 0.95                # 270 degrees: the first shades the second
    assert tab["net_mw"][0, j9] == pytest.approx(tab["gross_mw"][0, j9], rel=1e-3)   # from the north: side by side
    assert tab["weights"].sum() == pytest.approx(1.0) and tab["weights"][0] < tab["weights"][150]


def test_the_energy_step_writes_the_hourly_files(tmp_path):
    pytest.importorskip("py_wake")
    from bohemian_wind import demo
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    r = p.result("layout")
    h = r["hourly"]
    assert "error" not in h, h
    ty = pd.read_csv(p.folder / h["typical_csv"])
    assert len(ty) == 8760 and list(ty.columns[:4]) == ["hour_of_year", "month", "day", "hour"]
    assert ty["net_mw"].sum() / 1000 == pytest.approx(r["p50_gwh"] * 8760 / 8766, rel=2e-3)   # the P50, over 8,760 hours
    assert ty["net_mw"].max() <= r["capacity_mw"] + 1e-6 and (ty["net_mw"] <= ty["after_wake_mw"] + 1e-9).all()
    assert (ty["after_wake_mw"] <= ty["gross_mw"] + 1e-6).all()
    assert abs(h["factor"] - 1) < hourly.FACTOR_CAUTION and h["filled_pct"] < 5
    me = pd.read_csv(p.folder / h["measured_csv"])
    assert len(me) == h["period_hours"] and me["net_mw"].notna().sum() == h["measured_hours"]
    about = (p.folder / h["readme"]).read_text(encoding="utf-8")
    assert "[COMPLIANCE]" in about and "not an accredited or bankable" in about
    assert len(h["by_month"]) == 12 and len(h["by_hour_mw"]) == 24
    # the report lists the files; a later run of the step writes them afresh
    with open(p.folder / "layout" / "turbines.csv", encoding="utf-8") as fh:
        assert next(csv.reader(fh))[0] == "id"
    (p.folder / "layout" / "hourly_output_measured.csv").write_text("old", encoding="utf-8")
    p.s["layout"]["n_turbines"] = 6
    p.save()
    p.run("layout", log=lambda m: None)
    assert (p.folder / "layout" / "hourly_output_measured.csv").read_text(encoding="utf-8").startswith("time_logger")
    assert p.result("layout")["hourly"]["capacity_mw"] == p.result("layout")["capacity_mw"]
