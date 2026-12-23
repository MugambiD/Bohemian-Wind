"""Wind profiles and climate descriptors (bohemian_wind/profiles.py) against exact profiles, closed forms, an independent
calculation or a planted truth, with the cases in which there is no answer."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import integrate

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import profiles as pf  # noqa: E402
from bohemian_wind.analysis import shear, ti_bins  # noqa: E402
from bohemian_wind.climate import extrapolation_shear  # noqa: E402

HS = (20.0, 40.0, 60.0)


def field(alpha, days=400, seed=2, noise=0.0):
    """Records at 20, 40 and 60 m of a wind whose exponent is a number or a function (index, direction, speed), and the truth at 80 and 120 m."""
    rng = np.random.default_rng(seed)
    i = pd.date_range("2024-01-01", periods=days * 144, freq="10min")
    u = np.clip(rng.weibull(2.2, len(i)) * 8.5, 0.2, None)
    wd = pd.Series(rng.uniform(0, 360, len(i)), index=i)
    a = alpha(i, wd.to_numpy(), u) if callable(alpha) else np.full(len(i), alpha)
    f = pd.DataFrame({h: u * (h / 60.0) ** a * (1 + rng.normal(0, noise, len(i))) for h in HS}, index=i)
    return f, wd, {z: pd.Series(u * (z / 60.0) ** a, index=i) for z in (80.0, 120.0)}, a


def test_exact_profiles_give_back_their_own_numbers():
    u = lambda z, z0: np.log(z / z0)  # noqa: E731
    for z0 in (0.0002, 0.03, 0.4, 1.5):
        assert pf.roughness(u(40, z0), u(80, z0), 40, 80) == pytest.approx(z0, rel=1e-9)
        assert pf.log_factor(u(80, z0) / u(40, z0), 40, 80, 120) == pytest.approx(u(120, z0) / u(80, z0), rel=1e-12)
    assert pf.roughness(5, 5, 40, 80) is None and pf.roughness(5, 4.9, 40, 80) is None and pf.roughness(np.nan, 5, 40, 80) is None
    assert float(pf.exponent(5, 5 * 2 ** 0.2, 40, 80)) == pytest.approx(0.2)
    got = pf.fit({h: 3 * h ** 0.17 for h in HS})
    assert got["alpha"] == pytest.approx(0.17) and max(abs(v) for v in got["off_pct"].values()) < 1e-9
    # a textbook pair: over grass of 0.03 m the log law between 50 and 100 m gives the exponent 1 / ln(z / z0) at the middle height
    assert float(pf.exponent(u(50, 0.03), u(100, 0.03), 50, 100)) == pytest.approx(1 / np.log(np.sqrt(50 * 100) / 0.03), rel=0.002)


def test_the_exponent_of_each_record_is_the_least_squares_line():
    rng = np.random.default_rng(0)
    f = pd.DataFrame(rng.uniform(3, 12, (50, 3)), columns=HS, index=pd.date_range("2025", periods=50, freq="10min"))
    f.iloc[3, 1] = 2.9
    f.iloc[4, 2] = np.nan
    a = pf.record_exponents(f)
    assert np.isnan(a.iloc[3]) and np.isnan(a.iloc[4])
    for k in (0, 10, 49):
        assert a.iloc[k] == pytest.approx(np.polyfit(np.log(HS), np.log(f.iloc[k]), 1)[0], abs=1e-12)


def test_classes_find_the_shear_that_was_planted_in_them():
    f, wd, _, _ = field(lambda i, d, u: 0.12 + 0.10 * ((d >= 90) & (d < 180)) + 0.06 * np.isin(i.month, (6, 7, 8)))
    t = pf.by_class(f, pf.class_of("sector", f, wd))
    assert t.loc[4, "alpha"] - t.loc[8, "alpha"] == pytest.approx(0.10, abs=0.01) and len(t) == 12              # sector 4 is centred on 120, sector 8 on 240
    m = pf.by_class(f, pf.class_of("month", f, wd))
    assert m.loc[7, "alpha"] - m.loc[1, "alpha"] == pytest.approx(0.06, abs=0.01)
    assert set(pf.class_of("month-hour", f, wd).unique()) == {mm * 100 + h for mm in range(1, 13) for h in range(24)}
    thin = pf.by_class(f.iloc[:80], pf.class_of("hour", f.iloc[:80], wd))
    assert thin["alpha"].isna().all() and all(z is None for z in thin["z0"])                                    # under a hundred records: no figure


def test_the_present_way_is_the_programs_own_and_each_way_is_exact_on_its_own_wind():
    f, wd, truth, _ = field(0.19, noise=0.02)
    a, _ = extrapolation_shear(shear({h: {"ws": f[h]} for h in HS}))
    np.testing.assert_allclose(pf.carry(f, 80.0), f[60.0] * (80 / 60) ** a)
    f, wd, truth, _ = field(0.19)
    for m in pf.METHODS:
        if m in ("fixed", "log", "log sector"):
            continue
        assert float(pf.carry(f, 80.0, m, wd).mean() / truth[80.0].mean() - 1) == pytest.approx(0, abs=2e-3), m      # one exponent everywhere: all agree
    # a wind that changes with the hour: the way that follows the hour is right in every hour, one exponent only on the whole
    f, wd, truth, _ = field(lambda i, d, u: 0.15 + 0.12 * np.cos(2 * np.pi * (i.hour.to_numpy() - 3) / 24))
    strong = (f >= 3).all(axis=1)                                    # lighter records take the one exponent, on purpose
    err = lambda m: (pf.carry(f, 80.0, m, wd) / truth[80.0] - 1)[strong].abs().mean()  # noqa: E731
    assert err("hour") < 0.002 < 0.01 < err("present") and err("record") < 1e-3 and err("record fit") < 1e-3
    # a log profile
    z0, i = 0.05, f.index
    g = pd.DataFrame({h: f[60.0] * np.log(h / z0) / np.log(60 / z0) for h in HS}, index=i)
    want = f[60.0] * np.log(80 / z0) / np.log(60 / z0)
    np.testing.assert_allclose(pf.carry(g, 80.0, "log"), want, rtol=1e-9)
    np.testing.assert_allclose(pf.carry(g, 80.0, "log sector", wd), want, rtol=1e-9)
    # an exponent that rises evenly with ln(z): the trend carries it on
    a_of = lambda z: 0.10 + 0.05 * np.log(z / 20.0)  # noqa: E731
    lay = {20.0: 0.0}
    for p, q in ((20.0, 40.0), (40.0, 60.0), (60.0, 80.0)):
        lay[q] = lay[p] + a_of(np.sqrt(p * q)) * np.log(q / p)
    g = pd.DataFrame({h: f[60.0] * np.exp(lay[h] - lay[60.0]) for h in HS}, index=i)
    np.testing.assert_allclose(pf.carry(g, 80.0, "trend"), f[60.0] * np.exp(lay[80.0] - lay[60.0]), rtol=1e-9)
    with pytest.raises(ValueError, match="direction is needed"):
        pf.carry(f, 80.0, "sector", None)
    with pytest.raises(ValueError, match="needs three heights"):
        pf.carry(f[[40.0, 60.0]], 80.0, "trend")
    with pytest.raises(ValueError, match="unknown method"):
        pf.carry(f, 80.0, "guess")


def test_the_rotor_equivalent_speed_against_closed_forms_and_an_integral():
    assert pf.rotor_factor(0.0, 100, 120)[0] == pytest.approx(1.0, abs=1e-12)
    g = 0.3                                                          # a straight profile, g over the radius: the cube root of 1 + 3/4 g^2
    assert pf.rotor_equivalent(lambda z: 8 * (1 + g * (z - 100) / 60), 100, 120) == pytest.approx(8 * (1 + 0.75 * g * g) ** (1 / 3), rel=1e-5)
    a = 0.25
    disc, _ = integrate.quad(lambda y: 2 * np.sqrt(1 - y * y) / np.pi * (1 + 0.6 * y) ** (3 * a), -1, 1)
    assert pf.rotor_factor(a, 100, 120)[0] == pytest.approx(np.cbrt(disc), rel=1e-5)
    assert pf.rotor_factor(0.2, 100, 120, veer_deg_per_m=0.2)[0] < pf.rotor_factor(0.2, 100, 120)[0]          # a wind that turns carries less through the rotor
    assert pf.above_share(100, 120, 100) == pytest.approx(0.5) and pf.above_share(100, 120, 160) == 0.0 and pf.above_share(100, 120, 20) == 1.0
    part, _ = integrate.quad(lambda y: 2 * np.sqrt(1 - y * y) / np.pi, -20 / 60, 1)
    assert pf.above_share(100, 120, 80) == pytest.approx(part, rel=1e-6)
    with pytest.raises(ValueError, match="reaches the ground"):
        pf.rotor_factor(0.2, 50, 120)


def test_veer_by_night_and_the_offset_of_a_vane():
    f, wd, _, _ = field(0.15, days=200)
    ws = f[60.0]
    day = pf.sun_up(f.index, 0.0, 0.0, 0.0)
    turn = np.where(day, 0.0, 4.0) + 7.0                                                                      # 4 degrees by night over 40 m, and a vane mounted 7 off
    v = pf.veer(wd, (wd + turn) % 360, 20.0, 60.0, ws, day)
    assert v["mounting_offset_deg"] == pytest.approx(7.0) and v["night_less_day_per_100m"] == pytest.approx(10.0)
    assert v["by_hour"][0] == pytest.approx(10.0) and v["by_hour"][12] == pytest.approx(0.0)
    assert pf.veer(wd.iloc[:500], wd.iloc[:500], 20, 60, ws.iloc[:500], day[:500]) == {}


def test_day_length_against_the_almanac():
    i = pd.date_range("2025-06-21", periods=1440, freq="min")
    assert pf.sun_up(i, 0.0, 0.0, 0.0).sum() / 60 == pytest.approx(12.0, abs=0.05)
    assert pf.sun_up(i, 51.48, 0.0, 0.0).sum() / 60 == pytest.approx(16.45, abs=0.1)                          # Greenwich at midsummer: 16 h 38 min with refraction and the sun's disc, 16 h 27 without
    noon = i[pf.sun_up(i, 51.48, 45.0, 3.0)]
    assert (noon[0] + (noon[-1] - noon[0]) / 2).hour == 12


def test_turbulence_by_speed_agrees_with_the_programs_table_and_by_sector_with_the_truth():
    f, wd, _, _ = field(0.15, days=120)
    rng = np.random.default_rng(3)
    ws = f[60.0]
    true = np.where((wd >= 75) & (wd < 105), 0.18, 0.10)
    sd = ws * true * (1 + 0.1 * rng.standard_normal(len(ws)))
    t = pf.turbulence(ws, sd, wd)
    old = ti_bins(ws, sd)
    j = t["by_speed"].reindex(old.index)
    np.testing.assert_allclose(j["mean"], old["mean_TI"])
    np.testing.assert_allclose(j["p90"], old["p90_TI"])
    np.testing.assert_allclose(j["representative"], old["rep_TI"])
    s = t["by_sector"]
    assert s.loc[3, "mean"] == pytest.approx(0.18, abs=0.002) and s.loc[6, "mean"] == pytest.approx(0.10, abs=0.001)
    assert s.loc[3, "representative"] == pytest.approx(s.loc[3, "p90"], abs=0.002)                            # a normal spread: the two agree


def test_what_part_of_a_year_was_seen_and_what_it_does_to_the_mean():
    i = pd.date_range("2024-01-01", "2025-06-30 23:50", freq="10min")                                         # eighteen months: January to June twice
    v = pd.Series(np.where(i.month <= 6, 9.0, 6.0) + np.where(i.hour < 12, 0.5, -0.5), index=i)
    wd = pd.Series(np.where(i.hour < 12, 90.0, 270.0), index=i)
    c = pf.coverage(v, wd, 600.0)
    plain = float(v.mean())
    assert c["mean"] == pytest.approx(plain) and c["momm"] == pytest.approx(7.5) and c["momm_change_pct"] == pytest.approx(100 * (7.5 / plain - 1)) and c["even"] == pytest.approx(7.5)
    assert c["months"]["valid_pct"].min() > 99.9 and c["months"].loc[1, "share_pct"] > 1.9 * c["months"].loc[12, "share_pct"]
    assert c["sectors"].loc[3, "share_pct"] == pytest.approx(50, abs=0.1) and c["years"] == pytest.approx(1.496, abs=0.01)
    half = pf.coverage(v[:"2024-05-31 23:50"], None, 600.0)
    assert half["momm"] is None and half["even"] is None and half["calendar_months"] == 5
    v[(i.hour >= 12) & (i.month == 3)] = np.nan                                                               # the afternoons of March lost
    c = pf.coverage(v, wd, 600.0)
    assert c["months"].loc[3, "valid_pct"] == pytest.approx(50, abs=0.1) and c["cells"] == 276 and c["even"] is None and c["momm"] is None


@pytest.fixture(scope="module")
def rec(tmp_path_factory):
    from bohemian_wind import toolbox
    out = tmp_path_factory.mktemp("profiles")
    return toolbox.run("wind_profiles", {}, out=out, log=lambda *_: None, example=True), out


def test_the_tool_describes_its_invented_mast_as_it_was_invented(rec):
    r, out = rec[0]["result"], rec[1]
    d = r["data"]
    assert d["shear"]["alpha"] == pytest.approx(0.15, abs=0.02)                                               # the invented mast has 0.15 +- 0.06, highest at 3 h
    by = {x["class"]: x["alpha"] for x in d["shear"]["hour"]}
    assert by[3.0] - by[15.0] == pytest.approx(0.12, abs=0.03)
    dn = {x["class"]: x["alpha"] for x in d["shear"]["day and night"]}
    assert dn[0.0] > dn[1.0] + 0.03 and set(d["at_hub"]) == set(pf.METHODS)
    assert d["rotor"]["share_above_top"] == pytest.approx(0.80, abs=0.02) and 0.98 < d["rotor"]["factor"] < 1.0
    assert abs(d["veer"]["night_less_day_per_100m"]) < 2 and d["coverage"]["momm"] == pytest.approx(7.5, abs=0.1)
    assert any("above 80 m" in c for c in r["cautions"]) and all((out / f["file"]).is_file() for f in r["files"] + r["images"])
    text = " ".join([r["headline"]] + r["cautions"] + r["notes"]).lower()
    assert "bankable" not in text and "change nothing" in text and rec[0]["label"] == "Calculation-verified"


def test_the_tool_says_what_it_cannot(rec, tmp_path):
    from bohemian_wind import toolbox
    data = rec[0]["inputs"]["data"]
    with pytest.raises(toolbox.ToolError, match="or neither"):
        toolbox.run("wind_profiles", {"data": data, "hub_m": 100}, out=tmp_path / "a", log=lambda *_: None)
    with pytest.raises(toolbox.ToolError, match="reaches the ground"):
        toolbox.run("wind_profiles", {"data": data, "hub_m": 70, "rotor_m": 150}, out=tmp_path / "b", log=lambda *_: None)
    r = toolbox.run("wind_profiles", {"data": data}, out=tmp_path / "c", log=lambda *_: None)["result"]
    assert "rotor" not in r["data"] and any("Day and night are not told apart" in n for n in r["notes"])
    r = toolbox.run("wind_profiles", {"data": data, "lat": -1, "lon": 36, "utc_offset_h": -5}, out=tmp_path / "d", log=lambda *_: None)["result"]
    assert any("does not fit UTC-5" in c for c in r["cautions"])
