"""Ways of working out a year's energy (energy/methods.py), and the output by month, hour and direction (energy/production.py).

Reference cases: winds whose energy follows from a formula or by hand; the program's own sums; a wind with two faces, where
the fit must fail and be caught; and tables whose parts must add to the whole.
Run: python -m pytest tests/test_energy_methods.py -q"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import climate, toolbox  # noqa: E402
from bohemian_wind.energy import EnergyError, assess, methods, production, series  # noqa: E402
from bohemian_wind.energy.methods import Curve  # noqa: E402

quiet = lambda m: None  # noqa: E731
V = np.arange(0.0, 25.01, 0.05)
CUBE = Curve(V, V ** 3 / 10.0, 25.0)                                                     # a turbine that never reaches rated power
REAL = Curve(V, 4200 * np.where(V < 3, 0, np.minimum((V / 12.0) ** 3, 1.0)))


def year(ws, wd=None, start="2023-01-01", freq="10min"):
    t = pd.date_range(start, periods=len(ws), freq=freq)
    return pd.Series(np.asarray(ws, dtype=float), t), None if wd is None else pd.Series(np.asarray(wd, dtype=float), t)


# ---------- the sums ----------

def test_the_fitted_energy_is_the_programs_own_sum_and_the_fit_is_its_own_fit():
    pytest.importorskip("py_wake")
    from bohemian_wind.energy.turbine import Turbine, generic_model
    rng = np.random.default_rng(4)
    n = 366 * 144
    sec = rng.choice(12, n, p=np.r_[np.full(6, 0.03), np.full(5, 0.16), 0.02])
    ws, wd = year((6 + 0.4 * sec) * rng.weibull(2.2, n), sec * 30.0 + rng.uniform(-14, 14, n), start="2024-01-01")
    wd.iloc[::50] = np.nan
    wd[(wd > 15) & (wd < 45) & (rng.uniform(size=n) > 0.05)] = np.nan                       # one sector left with few records: it borrows the shape
    c, f, A, k = methods.fits(ws, wd)
    clim = climate.from_analysis({"heights": {80.0: {"ws": ws, "sd": 0.1 * ws, "wd": wd}}}, {"interval_s": 600, "expected": n, "start": ws.index[0], "end": ws.index[-1]})
    c2, f2, A2, k2 = climate.sector_arrays(clim)
    assert (c == c2).all() and f == pytest.approx(f2, rel=1e-12) and A == pytest.approx(A2, rel=1e-12) and k == pytest.approx(k2, rel=1e-12)
    assert min(s["records"] for s in clim["sectors"]) < climate.MIN_SECTOR_RECORDS          # the case was there
    curve = methods.generic_curve(4200, 150, 120, 1.1, 0.1)
    table = assess.sector_energy_tables(generic_model(Turbine("g", 4200, 150, 120), 1.1, 0.1), f, A, k)[:, np.argmin(np.abs(assess.S_GRID - 1.0))]
    assert methods.weibull_energy(curve, f, A, k) == pytest.approx(table, rel=2e-4)
    r = methods.compare(ws, wd, curve)
    scale = climate.speed_scale(clim)["scale"]
    assert r["mwh"]["sectors"] == pytest.approx(methods.weibull_energy(curve, f, A * scale, k).sum(), rel=1e-12)


def test_a_wind_that_is_a_weibull_gives_the_same_energy_every_way():
    rng = np.random.default_rng(1)
    ws, wd = year(8.5 * rng.weibull(2.1, 365 * 144), rng.uniform(0, 360, 365 * 144))
    r = methods.compare(ws, wd, REAL)
    for k in ("sectors", "sectors_as_fitted", "one", "kept", "histogram", "plain"):
        assert abs(r["pct"][k]) < 0.6, k
    exact = methods.weibull_energy(REAL, [1.0], [8.5], [2.1]).sum()                          # what the draw was made from
    assert r["mwh"]["records"] == pytest.approx(exact, rel=0.006)
    assert not r["wind"]["two_peaks"] and r["wind"]["k"] == pytest.approx(2.1, abs=0.03) and "density" not in r["pct"]


def test_a_wind_with_two_faces_is_what_one_weibull_cannot_follow():
    """The planted fault: half the records near 4 m/s and half near 12, from one direction and from two."""
    rng = np.random.default_rng(2)
    n = 365 * 144
    strong = rng.uniform(size=n) < 0.5
    ws, wd = year(np.where(strong, rng.normal(12, 1, n), rng.normal(4, 0.8, n)).clip(0), np.where(strong, 240.0, 60.0))
    r = methods.compare(ws, wd, REAL)
    assert r["wind"]["two_peaks"] and r["wind"]["largest_misfit_pct"] > 10 and abs(r["pct"]["one"]) > 3 * abs(r["pct"]["sectors"])        # told apart by direction, each half has one peak
    mixed = methods.compare(ws, pd.Series(90.0, ws.index), REAL)
    assert mixed["pct"]["sectors"] == pytest.approx(mixed["pct"]["one"], abs=1e-6) and abs(mixed["pct"]["sectors"]) > 3
    assert mixed["parts"]["fit"] + mixed["parts"]["seasons"] == pytest.approx(mixed["pct"]["sectors"], abs=1e-9)                         # the reasons add to the difference
    assert not methods.two_peaks(8 * rng.weibull(2, 50000))


def test_the_hourly_mean_loses_the_swings_within_the_hour():
    ws, _ = year(np.tile([4.0, 8.0], 365 * 72))                                             # 64 and 512: 288 on average; 6 m/s gives 216
    r = methods.compare(ws, None, CUBE)
    assert r["pct"]["hourly"] == pytest.approx(-25.0) and r["mwh"]["records"] == pytest.approx(0.0288 * 8766, rel=1e-6)


def test_each_records_density_against_the_mean_density():
    """8 m/s comes in air of 1.0 and 6 m/s in air of 1.2: (512 x 1.0 + 216 x 1.2) / (728 x 1.1) = 0.9630 of the energy."""
    ws, _ = year(np.tile([8.0, 6.0], 365 * 72))
    rho = pd.Series(np.tile([1.0, 1.2], 365 * 72), ws.index)
    r = methods.compare(ws, None, CUBE, rho)
    assert r["pct"]["density"] == pytest.approx(100 * ((512 + 216 * 1.2) / (728 * 1.1) - 1), abs=0.02) and r["wind"]["density_wind_r"] == pytest.approx(-1.0)


def test_a_month_measured_twice_does_not_lean_on_the_year():
    """January at 10 m/s, the other months at 5, and January measured twice: 31 of 365.25 days are at 10, not 62 of 396."""
    t = pd.date_range("2023-01-01", "2024-01-31 23:50", freq="10min")
    ws = pd.Series(np.where(t.month == 1, 10.0, 5.0), t)
    ws[(t.month == 6) & (t.day > 3)] = np.nan                                               # and June nearly lost: it still weighs its 30 days
    r = methods.compare(ws, None, CUBE)
    assert r["mwh"]["records"] == pytest.approx((31 * 1000 + 334.25 * 125) / 365.25 / 10 / 1000 * 8766, rel=1e-9) and r["pct"]["plain"] > 5
    w, missing = methods.month_weights(np.array([1, 1, 3]), np.array([True, True, True]))
    assert w == pytest.approx([0.25, 0.25, 0.5]) and missing == [2, 4, 5, 6, 7, 8, 9, 10, 11, 12]


def test_the_fit_that_keeps_the_energy_keeps_it():
    rng = np.random.default_rng(3)
    A, k = methods.fit_energy_kept(9.0 * rng.weibull(2.3, 300_000))
    assert (A, k) == (pytest.approx(9.0, rel=0.01), pytest.approx(2.3, rel=0.01))
    x = np.concatenate([rng.normal(4, 1, 50_000), rng.normal(10, 1, 50_000)]).clip(0)
    A, k = methods.fit_energy_kept(x)
    import math
    assert A ** 3 * math.gamma(1 + 3 / k) == pytest.approx((x ** 3).mean(), rel=1e-9)        # the mean cube
    assert math.exp(-(x.mean() / A) ** k) == pytest.approx((x > x.mean()).mean(), abs=1e-9)   # and the share above the mean


def test_curves_and_records_that_cannot_be_used_are_refused(tmp_path):
    for v, p in (([1, 2], [0, 1]), ([1, 1, 2], [0, 1, 2]), ([1, 2, 3], [0, -1, 2]), ([1, 2, 3], [0, 0, 0])):
        with pytest.raises(EnergyError, match="power curve needs"):
            Curve(v, p)
    assert list(REAL([2.9, 12, 25, 25.1])) == [0.0, 4200.0, 4200.0, 0.0]
    (tmp_path / "c.csv").write_text("speed,power\n1,2\n", encoding="utf-8")
    with pytest.raises(EnergyError, match="wind_speed_ms and power_kw"):
        methods.read_curve(tmp_path / "c.csv")
    with pytest.raises(EnergyError, match="too few"):
        methods.compare(*year(np.full(100, 7.0)), REAL)
    with pytest.raises(EnergyError, match="never reaches"):
        methods.compare(*year(np.random.default_rng(1).uniform(0.5, 2, 9000)), REAL)


def test_the_methods_tool_names_the_reason_and_repeats_itself(tmp_path):
    rec = toolbox.run("energy_methods", example=True, out=tmp_path / "a", log=quiet)
    r = rec["result"]
    assert rec["label"] == "Experimental" and abs(r["data"]["pct"]["one"]) > abs(r["data"]["pct"]["sectors"]) > 2
    assert any("The seasons are the reason, not the shape" in c for c in r["cautions"]) and "does not change" in " ".join(r["notes"])
    toolbox.run("energy_methods", rec["inputs"], out=tmp_path / "b", log=quiet)
    for f in ("ways.csv", "sectors.csv"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes()
    own = tmp_path / "curve.csv"
    own.write_text("wind_speed_ms,power_kw\n0,0\n3,0\n12,3000\n25,3000\n", encoding="utf-8")
    o = toolbox.run("energy_methods", {**rec["inputs"], "power_curve": str(own), "hub_m": 80}, out=tmp_path / "c", log=quiet)["result"]
    assert "Turbine: curve" in o["notes"][1] and "carried to 80 m." in o["notes"][0]
    df = pd.read_csv(rec["inputs"]["timeseries"], index_col=0, parse_dates=True)
    df[(df.index.month == 6) & (df.index.day > 9)] = np.nan                                 # June keeps nine days
    df.to_csv(tmp_path / "thin.csv")
    t = toolbox.run("energy_methods", {"timeseries": str(tmp_path / "thin.csv")}, out=tmp_path / "t", log=quiet)["result"]
    assert t["data"]["calendar_months"] == 11 and any("1 calendar month holds less than 70 %" in c for c in t["cautions"]) and any("only 11 calendar months" in c for c in t["cautions"])
    with pytest.raises(toolbox.ToolError, match="no wind speed at 40 m"):
        toolbox.run("energy_methods", {**rec["inputs"], "height_m": 40}, out=tmp_path / "d", log=quiet)


def test_the_page_on_the_public_masts_says_what_its_table_holds():
    import csv
    import importlib.util
    repo = Path(__file__).resolve().parents[1]
    f = repo / "tools" / "public_mast_tests" / "energy_methods.py"
    spec = importlib.util.spec_from_file_location("energy_methods_run", f)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    rows = list(csv.DictReader(open(f.with_suffix(".csv"), encoding="utf-8")))
    page = (repo / "docs" / "validation" / "energy-methods.md").read_text(encoding="utf-8")
    got = {(s["way"], s["wind"]): s for s in m.summary(rows)}
    assert len(rows) == 47 and got[("sectors", "mean 7.5 m/s")]["masts"] == 28
    names = {"sectors": "**Weibull in each sector, scaled (the program's way)**", "sectors_as_fitted": "Weibull in each sector, as fitted", "one": "One Weibull for all directions, scaled",
             "kept": "Weibull in each sector that keeps the mean cube, scaled", "histogram": "Histogram in steps of 0.5 m/s", "hourly": "Hourly means, one by one",
             "density": "Each record with its own air density", "plain": "Every record the same weight, whatever the month"}
    for k, name in names.items():
        a, b = got[(k, "as measured")], got[(k, "mean 7.5 m/s")]
        cells = f"| {name} | {a['mean_abs']:.2f} | {a['largest']:+.1f} | {b['mean_abs']:.2f} | {b['largest']:+.1f} |"
        assert cells in page.replace(f"**{a['mean_abs']:.2f}**", f"{a['mean_abs']:.2f}").replace(f"**{b['mean_abs']:.2f}**", f"{b['mean_abs']:.2f}"), cells


# ---------- when and from where ----------

def _farm(tmp_path):
    from bohemian_wind.toolbox.losses import invented_year
    return series.read(invented_year(tmp_path), "net_mw")


def test_every_table_of_the_output_adds_to_the_energy(tmp_path):
    s = _farm(tmp_path)
    total = s.mwh()
    assert s.is_year and total == pytest.approx(float(np.nansum(s.mw)))
    g = production.month_by_hour(s)
    assert g["mwh"].sum() == pytest.approx(total, rel=1e-12) and g["records"].sum() == 8760 and (g["records"][1] == 28).all()
    assert (g["mw"] * g["records"]).sum() == pytest.approx(total, rel=1e-12)
    assert sum(m["gwh"] for m in production.monthly(s, 42.0)) * 1000 == pytest.approx(total, rel=1e-12)
    for n in (12, 16, 36):
        d = production.by_direction(s, n)
        assert d["mwh"].sum() + d["no_direction_mwh"] == pytest.approx(total, rel=1e-12) and d["hours"].sum() + d["no_direction_hours"] == 8760


def test_months_hours_and_directions_by_hand():
    s = series.Series(mw=np.array([1.0, 3.0, 5.0, np.nan, 2.0]), step_h=0.5, month=np.array([1, 1, 2, 2, 12]), hour=np.array([0, 0, 7, 8, 23]), wd=np.array([350.0, 14.9, 15.0, 90.0, np.nan]))
    g = production.month_by_hour(s)
    assert g["mw"][0, 0] == 2.0 and g["mw"][1, 7] == 5.0 and np.isnan(g["mw"][1, 8]) and g["mwh"].sum() == 5.5
    d = production.by_direction(s, 12)
    assert list(d["mwh"][:3]) == [2.0, 2.5, 0.0] and d["no_direction_mwh"] == 1.0 and d["no_direction_hours"] == 0.5          # 15 degrees opens the next sector


def test_the_same_month_in_different_years():
    t = pd.date_range("2022-01-01", "2024-01-20 23:00", freq="h")
    mw = np.where(t.month == 1, np.where(t.year == 2022, 2.0, 6.0), 4.0)
    s = series.Series(mw=mw, step_h=1.0, month=t.month.to_numpy(), hour=t.hour.to_numpy(), year=t.year.to_numpy())
    r = production.month_ranges(s, 10.0)
    assert r[0]["years"] == {2022: 0.2, 2023: 0.6} and (r[0]["low"], r[0]["high"]) == (0.2, 0.6)      # 20 days of January 2024 are too few
    assert r[5]["low"] == r[5]["high"] == 0.4


def test_the_output_tool_closes_and_repeats_itself(tmp_path):
    rec = toolbox.run("production_tables", example=True, out=tmp_path / "a", log=quiet)
    d = rec["result"]["data"]
    assert max(d["off_gwh"].values()) < 1e-9 and set(d["off_gwh"]) == {"month by hour", "months", "directions"}
    m = pd.read_csv(tmp_path / "a" / "monthly.csv")
    assert m["gwh"].sum() == pytest.approx(d["energy_gwh"], abs=1e-5) and pd.read_csv(tmp_path / "a" / "farm_by_direction.csv")["gwh"].sum() == pytest.approx(d["energy_gwh"], abs=1e-5)
    toolbox.run("production_tables", rec["inputs"], out=tmp_path / "b", log=quiet)
    for f in ("month_by_hour_mw.csv", "monthly.csv", "farm_by_direction.csv"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes()
    with pytest.raises(toolbox.ToolError, match="above the capacity"):
        toolbox.run("production_tables", {**rec["inputs"], "capacity_mw": 20}, out=tmp_path / "c", log=quiet)


def test_a_file_without_an_output_or_a_calendar_is_refused(tmp_path):
    f = tmp_path / "x.csv"
    f.write_text("hour,power\n1,2\n", encoding="utf-8")
    with pytest.raises(EnergyError, match="has no column named"):
        series.read(f)
    f.write_text("net_mw\n1\n2\n", encoding="utf-8")
    with pytest.raises(EnergyError, match="cannot be put on a calendar"):
        production.month_by_hour(series.read(f))
    f.write_text("net_mw\n1\n-2\n", encoding="utf-8")
    with pytest.raises(EnergyError, match="negative output"):
        series.read(f)
    f.write_text("time_logger,net_mw\n2024-01-01 00:00,1\n2024-01-01 00:10,\n2024-01-01 00:20,3\n", encoding="utf-8")
    s = series.read(f)
    assert s.step_h == pytest.approx(1 / 6) and s.mwh() == pytest.approx(4 / 6) and not s.is_year
