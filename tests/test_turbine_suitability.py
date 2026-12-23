"""The site beside the limits of a design class: the formulas against scipy, PyWake and hand figures, the refusals, and no verdict.
Run: python -m pytest tests/test_turbine_suitability.py -q"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain as tr  # noqa: E402
from bohemian_wind.turbines import TurbineError, invented, library  # noqa: E402
from bohemian_wind.turbines import suitability as su  # noqa: E402

N_YEAR = 52560


def series(values, start="2023-01-01", freq="10min"):
    return pd.Series(np.asarray(values, float), index=pd.date_range(start, periods=len(values), freq=freq))


def test_the_class_limits_and_the_turbulence_curve():
    a = su.limits(wind_class="II", turbulence_class="B")
    assert (a["vref_ms"], a["vave_ms"], a["iref"], a["ve50_ms"]) == (42.5, 8.5, 0.14, pytest.approx(59.5)) and a["density_max_kg_m3"] == 1.225
    assert su.class_sigma(15.0, 0.16) == pytest.approx(2.696) and su.class_sigma(10.0, 0.12) == pytest.approx(1.572)    # 0.16 x 16.85; 0.12 x 13.1
    s = su.limits(wind_class="S", typed={"vref_ms": 40, "iref": 0.15})
    assert s["vave_ms"] is None and s["shear_max"] is None and s["vref_ms"] == 40.0            # what the user has not typed is not known
    with pytest.raises(TurbineError, match="type at least the 50-year wind"):
        su.limits(wind_class="S")
    with pytest.raises(TurbineError, match="has no design class"):
        su.limits(library.get("reference:nrel-5-126").turbine)
    with pytest.raises(TurbineError, match="not known"):
        su.limits(wind_class="I", typed={"vmax": 3})
    assert su.limits(invented.turbine(), typed={"vref_ms": 44})["vref_ms"] == 44.0


def test_the_gumbel_fit_and_its_error_against_scipy():
    from scipy import stats
    rng = np.random.default_rng(11)
    x = stats.gumbel_r.rvs(24.0, 2.5, size=4000, random_state=rng)
    loc, scale = su.gumbel_fit(x)
    l2, s2 = stats.gumbel_r.fit(x)
    assert loc == pytest.approx(l2, abs=0.05) and scale == pytest.approx(s2, abs=0.05)
    for years in (10.0, 50.0):
        assert su.gumbel_value(24.0, 2.5, years) == pytest.approx(stats.gumbel_r.ppf(1 - 1 / years, 24.0, 2.5), rel=1e-12)
        assert su.gumbel_value(24.0, 2.5, years, 12.0) == pytest.approx(stats.gumbel_r.ppf((1 - 1 / years) ** (1 / 12), 24.0, 2.5), rel=1e-12)
    got = [su.gumbel_value(*su.gumbel_fit(stats.gumbel_r.rvs(24.0, 2.5, size=30, random_state=rng)), 50.0) for _ in range(1500)]
    assert np.mean(got) == pytest.approx(su.gumbel_value(24.0, 2.5, 50.0), rel=0.01) and np.std(got) == pytest.approx(su.gumbel_error(2.5, 30, 50.0), rel=0.12)
    with pytest.raises(TurbineError, match="three maxima"):
        su.gumbel_fit([1.0, 2.0])


def test_the_50_year_wind_from_storms_against_an_exact_answer():
    """Independent values with a Weibull shape of 2: the yearly highest is known in closed form, V50² = A² ln(n / -ln 0.98)."""
    rng = np.random.default_rng(5)
    A, years = 8.0, 2
    exact = A * math.sqrt(math.log(8766 * 6 / -math.log(0.98)))
    got, said = [], []
    for _ in range(60):
        r = su.v50_storms(series(rng.weibull(2.0, years * N_YEAR) * A))
        got.append(r["v50"])
        said.append(r["se"])
    assert r["n"] == 40 and exact == pytest.approx(30.75, abs=0.01)
    assert np.mean(got) == pytest.approx(exact, rel=0.015)
    assert np.std(got) == pytest.approx(np.mean(said), rel=0.25)                               # the stated error is the one that happens
    assert np.mean(np.abs((np.array(got) - exact) / np.array(said)) < 1.645) > 0.80
    # the storm method by hand on six known peaks and a floor
    w = series(np.full(N_YEAR, 5.0))
    for i, v in enumerate([20, 19, 18, 17, 16, 15, 14, 13, 12, 11, 10]):
        w.iloc[3000 + 4000 * i] = v
    r = su.v50_storms(w, per_year=10)
    from scipy.special import digamma
    q = np.array([20, 19, 18, 17, 16, 15, 14, 13, 12, 11]) ** 2 - 100.0
    by_hand = 100 + q.mean() * (digamma(11) - math.log(N_YEAR / 6 / 8766) - math.log(-math.log(0.98)))
    assert r["n"] == 10 and r["threshold"] == 10.0 and r["v50"] == pytest.approx(math.sqrt(by_hand))


def test_storms_stand_apart_and_one_storm_counts_once():
    w = series(np.full(N_YEAR, 5.0))
    w.iloc[1000:1100] = np.linspace(20, 25, 100)                                                # one storm of seventeen hours
    w.iloc[1000 + 6 * 40] = 24.0                                                                # 40 hours later: still the same storm
    w.iloc[1000 + 6 * 80] = 23.0                                                                # three days later: another
    p = su.storms(w, 5)
    assert p.iloc[0] == 25.0 and p.iloc[1] == 23.0 and p.iloc[2] == 5.0
    gaps = np.diff(np.sort(p.index.values)).astype("timedelta64[h]").astype(int)
    assert gaps.min() >= 47


def test_the_simple_rules_stand_beside_it():
    v = su.v50_weibull(7.0, 2.0)
    A = 7.0 / math.gamma(1.5)
    assert (1 - math.exp(-(v / A) ** 2)) ** su.INDEPENDENT_A_YEAR == pytest.approx(0.98, rel=1e-9)
    assert su.v50_weibull(1.0, 1.77) == pytest.approx(5.0, abs=0.03)                            # EWTS II: five times the mean near k = 1.77
    rng = np.random.default_rng(2)
    r = su.extreme(series(rng.weibull(2.0, 2 * N_YEAR) * 8.0), 7.09, 2.0)
    ways = {x["method"]: x for x in r["ways"]}
    assert ways["five times the mean wind"]["v50"] == pytest.approx(35.45) and set(ways) == {"independent storms", "monthly maxima, Gumbel", "five times the mean wind", "from the Weibull shape"}
    assert any("very little" in c for c in r["cautions"]) and r["storms"]["method"] == "independent storms"
    rest = [x for x in r["ways"] if x["se"] is not None]                                         # the highest of those that rest on maxima, and the range of them all
    assert r["best"]["v50"] == max(x["v50"] for x in rest) and r["range"][1] == pytest.approx(max(x["v50"] + 1.645 * x["se"] for x in rest))
    six = su.extreme(series(rng.weibull(2.0, 6 * N_YEAR) * 8.0), 7.09, 2.0)
    assert "yearly maxima, Gumbel" in {x["method"] for x in six["ways"]} and any("fewer than seven" in c for c in six["cautions"])
    eight = su.extreme(series(rng.weibull(2.0, 8 * N_YEAR + 9000) * 8.0), 7.09, 2.0)
    assert not eight["cautions"]


def test_no_50_year_wind_below_a_year_and_hourly_means_are_called_out():
    rng = np.random.default_rng(2)
    r = su.extreme(series(rng.weibull(2.0, N_YEAR // 2) * 8.0), 7.0, 2.0)
    assert r["best"] is None and "No 50-year wind is given" in r["refused"] and r["ways"] == []
    items = su.extreme_items(su.limits(wind_class="I", turbulence_class="A"), r, 1.05, 1.1)
    assert [i["state"] for i in items] == ["not known", "not known"] and items[0]["site"] == "not given"
    full = series(rng.weibull(2.0, N_YEAR) * 8.0)
    holes = full.copy()
    holes[rng.random(N_YEAR) < 0.4] = np.nan
    assert su.refusal(su.coverage(holes)) and not su.refusal(su.coverage(full))
    hourly = su.extreme(series(rng.weibull(2.0, 2 * 8760) * 8.0, freq="h"), 7.0, 2.0)
    assert any("comes out too low" in c for c in hourly["cautions"])


def test_the_gust_factor_is_measured_when_gusts_are_there():
    rng = np.random.default_rng(4)
    w = series(rng.weibull(2.0, 2 * N_YEAR) * 8.0)
    r = su.extreme(w, 7.0, 2.0, gust=w * 1.55)
    items = su.extreme_items(su.limits(wind_class="III", turbulence_class="C"), r, 1.0, 1.0)
    assert r["gust_factor"] == pytest.approx(1.55) and "1.55 x the 50-year wind" in items[1]["basis"]
    assert items[1]["site"] == f"{r['best']['v50'] * 1.55:.1f} m/s"
    calm = su.extreme(w, 7.0, 2.0, gust=w * 1.2)                                                  # a low measured factor does not take the place of 1.4
    assert "1.40 x" in su.extreme_items(su.limits(wind_class="III", turbulence_class="C"), calm, 1.0, 1.0)[1]["basis"]


def test_representative_turbulence_in_bins():
    rng = np.random.default_rng(8)
    v = np.repeat(np.arange(4.0, 21.0), 3000)
    s = rng.normal(0.1 * v + 0.3, 0.2)
    b = su.turbulence_bins(pd.Series(v), pd.Series(s))
    assert b.loc[10, "sigma_rep"] == pytest.approx(1.3 + 1.28 * 0.2, abs=0.02) and b.loc[10, "ti_mean"] == pytest.approx(0.13, abs=0.002) and int(b.loc[10, "records"]) == 3000
    hub = su.turbulence_bins(pd.Series(v), pd.Series(s), to_hub=1.1)
    assert hub.loc[11, "sigma_mean"] == pytest.approx(1.3, abs=0.02)                             # the same deviation at a higher wind
    it, rows = su.turbulence_item("T", b, b["sigma_rep"], su.limits(wind_class="I", turbulence_class="B"), (10.0, 20.0), "ambient")
    # 0.1 V + 0.3 + 0.256 against 0.14 (0.75 V + 5.6): at 10 m/s 1.556 against 1.834, at 20 m/s 2.556 against 2.884
    assert it["state"] == "within" and [r["over"] for r in rows if r["judged"]] == [False] * 11
    assert su.turbulence_item("T", b, b["sigma_rep"], su.limits(wind_class="I", turbulence_class="C"), (10.0, 20.0), "ambient")[0]["state"] == "outside"
    few = b.copy()
    few["records"] = 5
    assert su.turbulence_item("T", few, few["sigma_rep"], su.limits(wind_class="I", turbulence_class="C"), (10.0, 20.0), "")[0]["state"] == "not known"
    assert su.turbulence_item("T", None, None, su.limits(wind_class="I", turbulence_class="C"), (10.0, 20.0), "")[0]["state"] == "not known"


def test_the_turbulence_in_a_wake_by_hand_and_against_pywake():
    # by hand: 5 diameters, Ct 0.8: added 1 / (1.5 + 4 / 0.89443) = 0.16744; with 10 % ambient sqrt(0.16744² + 0.1²) = 0.19503
    assert su.wake_sigma(1.0, 5.0, 0.8, 0.1) == pytest.approx(0.19503, abs=1e-5)
    pytest.importorskip("py_wake")
    from py_wake.deficit_models.noj import NOJDeficit
    from py_wake.site import UniformSite
    from py_wake.turbulence_models.stf import STF2017TurbulenceModel
    from py_wake.wind_farm_models import PropagateDownwind

    from bohemian_wind.turbines.density import at_density
    from bohemian_wind.turbines.energy import pywake_turbine
    t = library.get("reference:iea-3.4-130").turbine
    site = UniformSite([1.0], 0.12)
    wfm = PropagateDownwind(site, pywake_turbine(t, 110.0, 1.225), NOJDeficit(), turbulenceModel=STF2017TurbulenceModel())
    c = at_density(t, 1.225)
    for d in (3.0, 5.0, 8.0):
        for v in (8.0, 14.0):
            sim = wfm([0.0, 0.0], [0.0, -d * 130.0], wd=[0.0], ws=[v])                                # the second stands downwind (north wind)
            assert float(sim.TI_eff.values[1, 0, 0]) * v == pytest.approx(float(su.wake_sigma(v, d, c.thrust(v), 0.12 * v)), rel=1e-6), (d, v)


def test_effective_turbulence_against_the_closed_sum():
    v, sig, ct, m = np.array([8.0, 12.0, 16.0]), np.array([1.1, 1.5, 1.9]), np.array([0.8, 0.6, 0.3]), 10.0
    near = [(4.0, 90.0), (6.0, 200.0)]
    by_hand = ((1 - 2 * 0.06) * sig ** m + 0.06 * sum(su.wake_sigma(v, d, ct, sig) ** m for d, _ in near)) ** (1 / m)
    assert su.effective_sigma(v, sig, ct, near, m) == pytest.approx(by_hand, rel=1e-9)
    assert su.effective_sigma(v, sig, ct, [], m) == pytest.approx(sig) and su.effective_sigma(v, sig, ct, [(10.0, 90.0)], m) == pytest.approx(sig)
    assert (su.effective_sigma(v, sig, ct, near, 4.0) < by_hand).all()                              # a lower exponent weighs the wakes less
    east = np.zeros(360)
    east[90] = 1.0
    assert su.effective_sigma(v, sig, ct, near, m, east) == pytest.approx(su.wake_sigma(v, 4.0, ct, sig))   # wind only from the neighbour's side
    assert su.effective_sigma(v, sig, ct, near, m, np.roll(east, 60)) == pytest.approx(sig)
    twin = su.effective_sigma(v, sig, ct, [(4.0, 90.0), (8.0, 90.0)], m)                            # one behind the other: the nearer counts
    assert twin == pytest.approx(su.effective_sigma(v, sig, ct, [(4.0, 90.0)], m))
    assert su.neighbours_of(0, [0, 650, 0, 5000], [0, 0, -1300, 0], 130.0) == [(5.0, 90.0), (10.0, 180.0)][:1]
    rose = su.rose_by_speed([6.0, 12.0], [0, 90, 180, 270], [0.25] * 4, [8, 8, 8, 12], [2] * 4)
    assert np.allclose(rose.sum(axis=1), 1)
    # by hand at 12 m/s: (2/12 x 1 x e^-1) / (2/8 x 1.5 x e^-2.25) = 1.551: the windy sector holds more of the strong wind
    assert rose[1, 270] / rose[1, 90] == pytest.approx(math.exp(-1) / 6 / (0.375 * math.exp(-2.25)), rel=1e-9) and rose[0, 270] < rose[0, 90]


def test_shear_by_direction_and_hour():
    n = 144 * 60
    rng = np.random.default_rng(1)
    idx = pd.date_range("2025-01-01", periods=n, freq="10min")
    a = pd.Series(rng.uniform(5, 15, n), index=idx)
    night = (idx.hour < 6) | (idx.hour >= 18)
    alpha = np.where(night, 0.3, 0.1)
    b = a * (40.0 / 80.0) ** alpha
    r = su.shear_range({80.0: a, 40.0: b, 78.0: a}, pd.Series(np.where(night, 90.0, 270.0), index=idx))
    assert (r["top"], r["low"]) == (80.0, 40.0) and r["hours"][2] == pytest.approx(0.3) and r["hours"][12] == pytest.approx(0.1)
    assert r["sectors"][90] == pytest.approx(0.3) and 0.18 < r["all"] < 0.22
    assert su.shear_range({80.0: a}) is None and su.shear_range({80.0: a, 78.0: b}) is None
    assert su.shear_item(su.limits(wind_class="I"), {**r, "all": 0.25})["state"] == "outside" and su.shear_item(su.limits(wind_class="I"), None)["state"] == "not known"


def test_the_inflow_angle_of_a_plane_and_of_flat_ground():
    slope = math.tan(math.radians(6.0))
    g = tr.from_function(lambda x, y: 100.0 + slope * x, -1.0, 36.0, half_km=3, res=50)
    r = su.inflow(g, 200.0, -300.0, 110.0)
    assert r["steepest_deg"] == pytest.approx(6.0, abs=0.01) and r["worst_from_deg"] == 270.0 and r["roughest_m"] < 0.01         # rising to the east: a west wind blows uphill
    flat = su.inflow(tr.from_function(lambda x, y: 0 * x, -1.0, 36.0, half_km=3, res=50), 0.0, 0.0, 110.0)
    assert flat["steepest_deg"] == pytest.approx(0.0, abs=1e-9)
    assert su.inflow_item(su.limits(wind_class="I"), r)["state"] == "within" and su.inflow_item(su.limits(wind_class="I", typed={"inflow_max_deg": 5}), r)["state"] == "outside"
    assert su.inflow(g, 2990.0, 0.0, 110.0)["known"] is False and su.inflow_item(su.limits(wind_class="I"), None)["state"] == "not known"


def test_the_mean_wind_the_air_and_the_temperature():
    lim = su.limits(wind_class="III", turbulence_class="B")
    mean, strong = su.wind_items(lim, 7.4, 2.0)
    assert mean["state"] == "within" and strong["state"] == "within"                                   # a Rayleigh wind just under the class's own
    # by hand above 15 m/s with a shape of 1.6: exp(-(15 / 8.254)^1.6) / exp(-pi) = 1.72 times the class's time
    assert "172 % of the class's, above 15 m/s" in su.wind_items(lim, 7.4, 1.6)[1]["site"]
    assert su.wind_items(lim, 7.6, 2.0)[0]["state"] == "outside" and su.wind_items(lim, 7.4, 1.6)[1]["state"] == "outside"   # a flat shape has more storms
    assert su.wind_items(lim, None, None)[0]["state"] == "not known"
    rho, temp = su.air_items(lim, 1.05, pd.Series([5.0, 20.0, 41.0, 30.0]), invented.turbine())
    assert rho["state"] == "within" and temp["state"] == "outside" and "2192 hours a year" in temp["basis"] and "stops above 45" in temp["basis"]
    assert [i["state"] for i in su.air_items(lim, None, None)] == ["not known", "not known"]
    lone = pd.Series(np.r_[np.random.default_rng(0).normal(22, 4, 50000), -30.7])                       # one reading no thermometer in the tropics gives
    it = su.air_items(lim, 1.0, lone)[1]
    assert it["state"] == "within" and "check the thermometer" in it["basis"]


def test_a_limit_inside_the_uncertainty_is_said():
    ex = {"best": {"v50": 41.0, "se": 2.0, "n": 40, "method": "independent storms"}, "range": (37.7, 44.3), "refused": "", "coverage": {"valid_years": 2.0}}
    state = lambda wc: su.extreme_items(su.limits(wind_class=wc, turbulence_class="B"), ex, 1.0, 1.0)  # noqa: E731
    a = state("II")[0]
    assert a["state"] == "not known" and "this record cannot settle it" in a["basis"] and "37.0 m/s" in a["basis"]           # 41 x sqrt(1.0 / 1.225)
    assert state("I")[0]["state"] == "within" and state("III")[0]["state"] == "outside" and state("II")[1]["state"] == "not known"


def test_a_record_that_passes_its_own_50_year_wind_is_called_out():
    """Seen on a public mast: steady ordinary winds and one thunderstorm above everything the storm fit gives."""
    rng = np.random.default_rng(6)
    w = series(5.0 + rng.random(2 * N_YEAR))
    w.iloc[50000] = 21.0
    r = su.extreme(w, 5.5, 8.0)
    assert r["storms"]["v50"] < 21.0 and any("the storm method is too low" in c for c in r["cautions"]) and r["best"]["v50"] >= r["storms"]["v50"]


def test_the_published_figures_of_the_public_masts_are_those_of_the_page():
    import csv
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root / "tools" / "public_mast_tests"))
    import extreme_wind
    rows = list(csv.DictReader(open(root / "tools" / "public_mast_tests" / "extreme_wind.csv", encoding="utf-8")))
    said = extreme_wind.summary(rows)
    assert said[0].startswith("47 masts, 18 with less than a year") and said[0].endswith("19 cut in two")
    assert "agree at 14 of 19" in said[1] and "highest at 15" in said[1] and "agree at 17 of 19" in said[2] and "highest at 19" in said[2]
    page = (root / "docs" / "methods" / "turbine-suitability.md").read_text("utf-8")
    assert all(x in page for x in ("14 of 19 (74 %): **missed**", "15 of 19 (79 %): **missed**", "17 of 19 (89 %)", "19 of 19", "3 of 29"))
    has = [r for r in rows if r["storms_v50"]]
    assert len(has) == 29 and sum(float(r["highest_ms"]) > float(r["storms_v50"]) for r in has) == 3
    ratio = [5 * float(r["mean_ms"]) / float(r["storms_v50"]) for r in has]
    assert min(ratio) == pytest.approx(0.46, abs=0.005) and max(ratio) == pytest.approx(1.77, abs=0.005)


def test_a_typed_class_limit_that_cannot_be_is_refused(tmp_path):
    from bohemian_wind import toolbox
    t = toolbox.get("turbine_suitability")
    ex = t.example(tmp_path)
    for key, slip in (("vref_ms", -60), ("vave_ms", 0.000001), ("iref", 16), ("density_max_kg_m3", 12.25)):
        with pytest.raises(toolbox.ToolError, match="between"):
            toolbox.run("turbine_suitability", {**ex, key: slip}, out=tmp_path / key, log=lambda *a: None)
    assert {p.key for p in t.params} >= set(su.LIMIT_KEYS)
