"""The uncertainty framework (energy/uncertainty.py) and its tool.

Reference cases: with independent, normal errors on a straight line both ways give the program's own rule
(budget.uncertainty); links, shapes, years and a curved sensitivity against closed formulas; the published example of the
nearest correlation matrix; and no level at all over complex terrain or without measurements.
Run: python -m pytest tests/test_uncertainty.py -q"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.energy import EnergyError, budget, exceedance, series  # noqa: E402
from bohemian_wind.energy import uncertainty as u  # noqa: E402

quiet = lambda m: None  # noqa: E731
C = u.component
KEY = {"long_term": "long_term", 1: "1_year", 10: "10_year"}


# ---------- the program's own rule ----------

@pytest.mark.parametrize("terms", [(None, None, 6.0, 1.8), ({"speed": 3.0}, {"curve": 8.0}, 5.0, 2.0)])
def test_both_ways_give_todays_rule_when_errors_are_independent_normal_and_straight(terms):
    speed, energy, iav, s = terms
    today = budget.uncertainty(100.0, s, speed, energy, iav)
    comps = u.from_budget(speed, energy, iav)
    an, mc = u.analytical(comps, 100.0, s), u.monte_carlo(comps, 100.0, s)
    for k, old in KEY.items():
        for p in (75, 90):
            assert an["levels"][k][p] == pytest.approx(today[f"p{p}_{old}"], rel=1e-12)                    # the same figure
            assert abs(mc["levels"][k][p] - today[f"p{p}_{old}"]) < 4 * mc["sampling_error"][k][p]         # inside the draw's own error
        assert mc["sigma_pct"][k] == pytest.approx(an["sigma_pct"][k], rel=0.01) and round(an["sigma_pct"][k], 2) == today["sigma_pct"][old]
        assert mc["levels"][k][50] == pytest.approx(100.0, abs=4 * mc["sampling_error"][k][50])


def test_the_draw_is_repeatable_and_settles():
    comps = u.from_budget()
    a, b, c = (u.monte_carlo(comps, 100.0, 1.8, n=20_000, seed=s) for s in (5, 5, 6))
    assert a["levels"] == b["levels"] and a["convergence"] == b["convergence"] and a["levels"] != c["levels"]
    steps = u.monte_carlo(comps, 100.0, 1.8, n=64_000)["convergence"]
    assert steps[0]["p90_error"] / steps[-1]["p90_error"] == pytest.approx(4.0, rel=0.35)                  # sixteen times the draws, a quarter of the error
    # the sampling error against the textbook one of a normal level: sqrt(p (1 - p) / n) / density
    s = np.sort(np.random.default_rng(1).standard_normal(200_000))
    assert u._sampling_error(s, 0.1) == pytest.approx(math.sqrt(0.09 / 200_000) / (math.exp(-1.2816 ** 2 / 2) / math.sqrt(2 * math.pi)), rel=0.1)


# ---------- links ----------

def test_linked_errors_against_the_hand_calculation():
    comps = [C("vertical", None, 3.0), C("horizontal", None, 4.0)]                       # 3 and 4 with a slope of 1
    for rho, sigma in ((0.0, 5.0), (0.5, math.sqrt(9 + 16 + 12)), (1.0, 7.0), (-1.0, 1.0)):
        r = u.correlation(["a", "b"], {("a", "b"): rho})
        assert u.analytical(comps, 100.0, 1.0, r)["sigma_pct"]["long_term"] == pytest.approx(sigma)
        assert u.monte_carlo(comps, 100.0, 1.0, r, n=50_000)["sigma_pct"]["long_term"] == pytest.approx(sigma, rel=0.02)
    rows = u.shares(comps, 1.0, u.correlation(["a", "b"], {("a", "b"): 0.5}))
    assert [x["share_pct"] for x in rows] == pytest.approx([100 * (16 + 6) / 37, 100 * (9 + 6) / 37]) and rows[0]["sigma_without_pct"] == pytest.approx(3.0)
    rows = u.shares(comps + [C("interannual", None, 6.0)], 1.0, years=4)
    assert sum(x["share_pct"] for x in rows) == pytest.approx(100.0)
    assert {x["group"]: round(x["variance"], 6) for x in rows} == {"horizontal": 16.0, "vertical": 9.0, "interannual": 9.0}           # 36 / 4 years


def test_links_that_cannot_all_be_true_are_refused_and_mended_only_when_asked():
    """The example of Higham (2002): 1-2 and 2-3 fully linked, 1-3 not at all. The nearest matrix has 0.7607 and 0.1573."""
    bad = np.array([[1.0, 1, 0], [1, 1, 1], [0, 1, 1]])
    with pytest.raises(EnergyError, match="cannot all be true at once"):
        u.checked(bad, 3)
    good, said = u.checked(bad, 3, repair=True)
    assert good == pytest.approx(np.array([[1, 0.7607, 0.1573], [0.7607, 1, 0.7607], [0.1573, 0.7607, 1]]), abs=1e-4) and "by up to 0.24" in said
    assert u.lowest(good) > -1e-9 and u.checked(np.eye(3), 3) == (pytest.approx(np.eye(3)), "")
    one = np.eye(2) + 0.0
    for m, words in ((np.eye(3), "3 by 3 and there are 2"), (np.array([[1, 0.2], [0.3, 1]]), "not symmetric"), (np.array([[1, 1.2], [1.2, 1]]), "from -1 to 1"), (0.5 * one, "diagonal")):
        with pytest.raises(EnergyError, match=words):
            u.checked(m, 2)


def test_the_tables_go_out_and_come_back_the_same(tmp_path):
    comps = u.from_budget() + [C("climate", "Future, scenarios", 1.5, "energy", "triangular", source="a \"range\" read"), C("model", None, None, basis="not considered")]
    u.write_components(comps, tmp_path / "c.csv")
    assert u.read_components(tmp_path / "c.csv") == comps
    last = u.lasting(comps)
    (tmp_path / "p.csv").write_text("a,b,rho\nvertical,horizontal,0.4\nlong_term,reference,0.25\n", encoding="utf-8")
    r = u.read_correlation(tmp_path / "p.csv", last)
    g = [c.group for c in last]
    assert r[g.index("vertical"), g.index("horizontal")] == 0.4 and r[g.index("reference"), g.index("long_term")] == 0.25 and np.count_nonzero(r) == len(last) + 4
    u.write_correlation(r, last, tmp_path / "m.csv")
    assert np.array_equal(u.read_correlation(tmp_path / "m.csv", last), r)
    (tmp_path / "p.csv").write_text("a,b,rho\nvertical,luck,0.4\n", encoding="utf-8")
    with pytest.raises(EnergyError, match="no component 'luck'"):
        u.read_correlation(tmp_path / "p.csv", last)


# ---------- years ----------

def test_the_mean_of_linked_years_against_the_whole_covariance_matrix():
    assert u.years_share(10) == pytest.approx(0.1) and u.years_share(1, 0.4) == 1.0
    for n, rho in ((5, 0.3), (20, 0.2), (10, -0.3)):
        cov = rho ** np.abs(np.subtract.outer(np.arange(n), np.arange(n)))
        assert u.years_share(n, rho) == pytest.approx(cov.sum() / n ** 2, rel=1e-12)
    comps = [C("interannual", None, 6.0)]
    mc = u.monte_carlo(comps, 100.0, 2.0, autocorrelation=0.3, n=60_000)
    an = u.analytical(comps, 100.0, 2.0, autocorrelation=0.3)
    assert an["sigma_pct"]["long_term"] == 0.0 and an["sigma_pct"][1] == pytest.approx(12.0)
    for n in (1, 5, 20):
        assert mc["sigma_pct"][n] == pytest.approx(an["sigma_pct"][n], rel=0.02)


def test_the_long_term_mean_does_not_get_surer_with_the_years():
    an = u.analytical(u.from_budget(), 100.0, 1.8)
    s = an["sigma_pct"]
    assert s[1] > s[5] > s[10] > s[20] > s["long_term"]
    assert s[20] ** 2 - s["long_term"] ** 2 == pytest.approx((6.0 * 1.8) ** 2 / 20)


# ---------- shapes and curves ----------

@pytest.mark.parametrize("dist, p99", [("normal", 2.3263), ("uniform", math.sqrt(3) * 0.98), ("triangular", math.sqrt(6) * (1 - math.sqrt(0.02)))])
def test_every_shape_has_mean_nought_and_the_sigma_asked_for(dist, p99):
    v = u.drawn(np.random.default_rng(3).standard_normal(400_000), 0.1, dist)
    assert v.mean() == pytest.approx(0.0, abs=6e-4) and v.std() == pytest.approx(0.1, rel=0.01)
    assert np.quantile(v, 0.01) == pytest.approx(-0.1 * p99, rel=0.02)                      # the closed form of each


def test_the_lognormal_is_a_factor_that_never_reaches_nought():
    v = u.drawn(np.random.default_rng(3).standard_normal(400_000), 0.3, "lognormal")
    assert v.mean() == pytest.approx(0.0, abs=2e-3) and v.std() == pytest.approx(0.3, rel=0.01) and v.min() > -1
    t = math.sqrt(math.log(1.09))
    assert np.quantile(v, 0.1) == pytest.approx(math.exp(-1.2816 * t - t * t / 2) - 1, abs=2e-3)


def test_a_curved_sensitivity_gives_the_level_of_the_curve():
    """Only the wind is in doubt (10 %) and the energy goes with its cube: the P90 is the cube of the wind's P90."""
    f = np.arange(0.3, 1.7001, 0.001)
    mc = u.monte_carlo([C("measurement", None, 10.0)], 100.0, 3.0, power=(f, f ** 3), n=200_000)
    assert mc["levels"]["long_term"][90] == pytest.approx(100 * (1 - 0.12816) ** 3, abs=4 * mc["sampling_error"]["long_term"][90])
    assert mc["levels"]["long_term"][50] == pytest.approx(100.0, abs=0.4) and mc["mean"]["long_term"] == pytest.approx(103.0, abs=0.4)   # 1 + 3 sigma^2
    assert u.analytical([C("measurement", None, 10.0)], 100.0, 3.0)["levels"]["long_term"][90] == pytest.approx(100 * (1 - 0.38448))      # the straight line goes lower
    assert mc["outside_share"] < 1e-4 and u.monte_carlo([C("measurement", None, 30.0)], 100.0, 1.0, power=(f, f), n=20_000)["outside_share"] > 0.01


def test_the_farms_own_energy_at_other_wind_speeds():
    rng = np.random.default_rng(2)
    ws = 9 * rng.weibull(2.0, 60_000)
    mw = np.where(ws > 25, 0, np.minimum((ws / 12.0) ** 3, 1.0))
    exact = lambda f: np.where(ws * f > 25, 0, np.minimum((ws * f / 12.0) ** 3, 1.0)).sum() / mw.sum()  # noqa: E731
    got = series.energy_against_speed(ws, mw, [0.8, 0.95, 1.0, 1.05, 1.2])
    assert got == pytest.approx([exact(f) for f in (0.8, 0.95, 1.0, 1.05, 1.2)], rel=0.006) and got[2] == pytest.approx(1.0)


# ---------- where nothing may be given ----------

def _layout(flags):
    return {"p50_gwh": 100.0, "positions": [{"id": "T01", "complex_terrain": f} for f in flags], "uncertainty": budget.uncertainty(100.0, 1.5), "energy_per_speed": 1.5}


def test_no_level_over_complex_terrain_or_without_measurements(tmp_path):
    u.allowed(layout=_layout([False, False]))
    u.allowed(complex_terrain=False, measured=True)
    with pytest.raises(EnergyError, match=exceedance.INSTEAD) as e:
        u.allowed(layout=_layout([False, True]))
    assert "1 of the 2 turbines" in str(e.value)
    with pytest.raises(EnergyError, match="wind not measured"):
        u.allowed(layout={"p50_gwh": 1.0, "positions": [], "uncertainty": None})
    with pytest.raises(EnergyError, match=exceedance.INSTEAD_OLD):
        u.allowed(layout={**_layout([]), "positions": [{"id": "T01"}]})
    base = {"p50_gwh": 100, "energy_per_speed": 1.5}
    for more, words in (({}, "Say whether"), ({"wind_measured": "no", "complex_terrain": "no"}, "wind not measured"), ({"wind_measured": "yes", "complex_terrain": "yes"}, exceedance.INSTEAD),
                        ({"wind_measured": "yes"}, "Say whether")):
        with pytest.raises(toolbox.ToolError, match=words):
            toolbox.run("uncertainty_budget", {**base, **more}, out=tmp_path / "x", log=quiet)
        assert not (tmp_path / "x" / "run.json").exists()


# ---------- figures and the tool ----------

def test_figures_carry_no_more_digits_than_they_bear():
    assert [u.honest(212.37, s) for s in (20.2, 2.02, 0.2, 150.0)] == ["212", "212.4", "212.37", "210"]
    assert u.honest(1234.5, 0.0) == "1,234"


def test_rows_that_cannot_stand_and_rows_that_say_a_thing_twice():
    for kw, words in (({"group": "luck", "sigma_pct": 1}, "not a kind"), ({"group": "wake", "sigma_pct": -1}, "from 0 to 60"), ({"group": "wake", "sigma_pct": 1, "dist": "flat"}, "distribution"),
                      ({"group": "wake"}, "has no figure"), ({"group": "wake", "sigma_pct": 1, "basis": "calculated"}, "say in 'source'")):
        with pytest.raises(EnergyError, match=words):
            C(**kw)
    assert u.twice(u.from_budget()) == []
    said = u.twice(u.from_budget() + [C("data_recovery", None, 1.0)])                     # the program's measurement row names data recovery
    assert len(said) == 1 and "take it out of one of them" in said[0]
    with pytest.raises(EnergyError, match="twice"):
        u.twice([C("wake", "Wakes", 1.0), C("wake", "wakes", 2.0)])
    with pytest.raises(EnergyError, match="more than one row"):
        u.yearly([C("interannual", "a", 5), C("interannual", "b", 6)])


def test_the_tool_says_what_its_assumptions_do_and_repeats_itself(tmp_path):
    base = {"p50_gwh": 100, "energy_per_speed": 1.8, "wind_measured": "yes", "complex_terrain": "no", "draws": 20000}
    r = toolbox.run("uncertainty_budget", base, out=tmp_path / "a", log=quiet)["result"]
    today = budget.uncertainty(100.0, 1.8)
    assert r["data"]["analytical"]["levels"]["10"]["90"] == pytest.approx(today["p90_10_year"]) and r["cautions"] == []
    assert r["headline"].startswith("P50 100 GWh a year. P90: 72 for one year, 75 for the mean of 10 years")
    rows = {t["title"]: t["rows"] for t in r["tables"]}
    first = [float(x[1]) for x in rows["What independence does: the P90"]]
    assert first[0] > first[1] > first[2] and "Future climate: not considered" in " ".join(r["notes"])
    again = toolbox.run("uncertainty_budget", {**base, "components": str(tmp_path / "a" / "components.csv"), "correlations": str(tmp_path / "a" / "correlation.csv")}, out=tmp_path / "b", log=quiet)
    assert again["result"]["data"]["analytical"] == r["data"]["analytical"] and again["result"]["data"]["monte_carlo"]["levels"] == r["data"]["monte_carlo"]["levels"]
    for f in ("components.csv", "correlation.csv", "levels.csv", "one_year_distribution.csv"):
        assert (tmp_path / "a" / f).read_bytes() == (tmp_path / "b" / f).read_bytes(), f
    own = toolbox.run("uncertainty_budget", {**base, "measurement_pct": 1.0, "iav_pct": 4.0}, out=tmp_path / "c", log=quiet)["result"]["data"]
    by = {c["group"]: c["sigma_pct"] for c in own["components"]}
    assert by["measurement"] == 1.0 and by["interannual"] == 4.0 and own["analytical"]["levels"]["1"]["90"] > r["data"]["analytical"]["levels"]["1"]["90"]


def test_the_tools_example_runs_on_the_hours_of_a_farm(tmp_path):
    rec = toolbox.run("uncertainty_budget", example=True, out=tmp_path / "e", log=quiet)
    d = rec["result"]["data"]
    assert rec["label"] == "Experimental" and d["energy_per_speed"] == d["slope_of_the_hours"] and 0.5 < d["energy_per_speed"] < 3
    assert (tmp_path / "e" / "uncertainty.png").stat().st_size > 5000 and any("part on the one-year P90" in c for c in rec["result"]["cautions"])
