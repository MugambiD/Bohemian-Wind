"""What a long-term reference is worth: every figure against a hand or independent calculation, and planted faults that must be found.
Run: python -m pytest tests/test_reference_check.py -q"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bohemian_wind.longterm import mcp, reference_check as rc  # noqa: E402
from test_measure_correlate_predict import long_record, table  # noqa: E402

TWENTY = [5.1, 5.3, 5.0, 5.2, 5.4, 5.1, 5.2, 5.0, 5.3, 5.6, 5.8, 5.5, 5.7, 5.9, 5.6, 5.8, 5.7, 5.5, 5.9, 6.0]


def checked(ref, mast, **kw):
    c = mcp.concurrent(mast, {"R": ref})
    return rc.assess(c, "R", rc.monthly_means(ref["ws"], 1.0), mcp.lag(mast, ref), **kw)


def test_the_trend_and_step_statistics_are_those_of_other_programs():
    """pymannkendall 1.4.3 (S = 117, slope 0.04701754) and pyhomogeneity 1.1 (Pettitt U = 99, step after the 9th value), run on
    the same twenty numbers outside this repository."""
    assert rc.kendall(TWENTY) == 117.0 and rc.sen_slope(TWENTY) == pytest.approx(0.04701754385964914, rel=1e-12)
    assert rc.pettitt(TWENTY) == (99.0, 9)
    s = rc.steadiness(pd.Series(TWENTY, index=range(2001, 2021)))
    assert s["step_after"] == 2009 and s["step_pct"] == pytest.approx(100 * (5.7272727 / 5.1777778 - 1), abs=0.01)
    assert s["trend_pct_decade"] == pytest.approx(1000 * 0.04701754 / np.mean(TWENTY), abs=0.01) and max(s["trend_chance"], s["step_chance"]) < 0.005


def test_shuffling_calls_one_quiet_record_in_twenty_a_trend(monkeypatch):
    monkeypatch.setattr(rc, "SHUFFLES", 300)
    rng = np.random.default_rng(11)
    found = [rc.steadiness(pd.Series(6 + 0.2 * rng.standard_normal(20), index=range(2001, 2021))) for _ in range(120)]
    for what in ("trend_chance", "step_chance"):
        share = np.mean([f[what] < 0.05 for f in found])
        assert share < 0.12, (what, share)                                    # 5 % expected; 12 % is above three standard errors
    assert rc.steadiness(pd.Series([6.0] * 7, index=range(7))) is None


def test_the_luck_of_a_campaign_is_the_spread_of_stretches_as_long():
    """Independent months with a spread of 10 % of their usual value: a stretch of n months is off by 10 % over the root of n."""
    idx = pd.period_range("1980-01", "2024-12", freq="M")
    season = 6 + 2 * np.sin(2 * np.pi * idx.month / 12)
    s = pd.Series(season * (1 + 0.10 * np.random.default_rng(3).standard_normal(len(idx))), index=idx)
    for n in (6, 12, 24):
        assert rc.window_spread(s, n) == pytest.approx(10 / np.sqrt(n), rel=0.25), n
    assert rc.window_spread(s["2020":"2023"], 12) is None
    clean = pd.Series(np.asarray(season, dtype=float), index=idx)
    assert rc.window_spread(clean, 7) == pytest.approx(0, abs=1e-6)            # the season alone is no luck
    assert rc.season_gap(clean, [1, 2, 3]) == pytest.approx(100 * (np.mean([6 + 2 * np.sin(np.pi * m / 6) for m in (1, 2, 3)]) / 6 - 1), abs=1e-6)


def test_distance_and_overlap_by_hand():
    assert rc.distance_km(0, 0, 0, 1) == pytest.approx(111.19, abs=0.02) and rc.distance_km(10, 20, 10, 20) == 0
    y = np.array([2.5] * 50 + [6.5] * 50)
    assert rc.overlap(y, 2 * y) == pytest.approx(100)                          # the same shape at twice the speed
    assert rc.overlap(y, np.full(100, 4.5)) == 0.0


def test_a_reference_that_follows_the_mast_is_usable_and_says_why():
    ref, mast = long_record()
    a = checked(ref, mast.loc["2024"], mast_site={"lat": 45.0, "lon": 10.0, "elevation_m": 1000}, ref_site={"lat": 45.1, "lon": 10.0, "elevation_m": 1100})
    assert a["verdict"] == rc.USABLE and "follows the mast day by day" in a["reasons"][0]
    assert a["r_day"] > 0.9 and a["months"] == 12 and len(a["calendar_months"]) == 12 and a["complete_years"] == 20
    assert a["r_step"] == pytest.approx(float(np.corrcoef(mast.loc["2024"]["ws"], ref.loc["2024"]["ws"])[0, 1]), abs=5e-4)
    assert a["distance_km"] == pytest.approx(11.1, abs=0.1) and a["ground_difference_m"] == 100
    assert a["r_day_range"][0] < a["r_day"] < a["r_day_range"][1] + 0.01 and all(q["r_day"] > 0.85 for q in a["by_quarter"].values())


def test_a_reference_that_runs_against_the_mast_is_rejected_and_nothing_of_it_is_lost():
    """Its days follow the mast's inside every month, its seasons run the other way: the owner's rule rejects it."""
    ref, mast = long_record()
    season = 3.0 * np.cos(2 * np.pi * ref.index.dayofyear.to_numpy() / 365)
    against, m = ref.copy(), mast.copy()
    against["ws"] = np.maximum(0.1, ref["ws"] - season)
    m["ws"] = np.maximum(0, mast["ws"] + 1.5 * season)
    a = checked(against, m.loc["2024"])
    assert a["r_month"] < 0 < a["r_day_within_months"] and a["verdict"] == rc.REJECTED
    assert any("runs against the mast" in r for r in a["reasons"])
    assert a["ratio_spread_pct"] > 15 and any("changes with the season" in r for r in a["reasons"]) and a["steadiness"]      # every other figure still there


def test_planted_faults_make_a_reference_uncertain_with_the_right_reason():
    ref, mast = long_record()
    year = mast.loc["2024"]
    step = ref.copy()
    step.loc["2015-01-01":, "ws"] *= 1.12                                      # the reference changed in 2015
    a = checked(step, year)
    assert a["verdict"] == rc.UNCERTAIN and a["steadiness"]["step_after"] in (2013, 2014, 2015) and any("than before" in r for r in a["reasons"])
    late = year.copy()
    late.index = late.index + pd.Timedelta(hours=4)
    assert any("Check the clock" in r for r in checked(ref, late)["reasons"])
    assert any("ground lies 900 m above" in r for r in checked(ref, year, mast_site={"elevation_m": 100}, ref_site={"elevation_m": 1000})["reasons"])
    part = checked(ref, mast.loc["2024-01":"2024-07"])
    assert part["verdict"] == rc.UNCERTAIN and any("7 of the 12 calendar months" in r for r in part["reasons"])
    assert checked(ref, mast.loc["2024-01":"2024-02"])["verdict"] == rc.REJECTED                                              # sixty days
    short = checked(ref.loc["2020":], year)
    assert any("6 complete years" in r for r in short["reasons"])
    noisy = ref.copy()
    noisy["ws"] = np.random.default_rng(0).permutation(ref["ws"].to_numpy())
    assert checked(noisy, year)["verdict"] == rc.REJECTED or any("loosely" in r for r in checked(noisy, year)["reasons"])


def test_two_references_show_a_change_in_one_that_neither_shows_alone():
    ref, _ = long_record(seed=3)                                               # its calm years happen to come after 2012 and hide the step
    other = table(ref.index, np.maximum(0, 0.9 * ref["ws"] + np.random.default_rng(4).normal(0, 1, len(ref))))
    moved = other.copy()
    moved.loc["2013":, "ws"] *= 1.03                                           # 3 %: lost in the year-to-year changes of one series
    a, b, c = (rc.monthly_means(x["ws"], 1.0) for x in (ref, other, moved))
    alone, together, clean = rc.steadiness(rc.yearly_means(c)), rc.between(c, a), rc.between(b, a)
    assert alone["step_chance"] > 0.05 and together["step_chance"] < 0.01 and together["step_after"] == 2012
    assert together["step_pct"] == pytest.approx(3.0, abs=0.4) and clean["step_chance"] > 0.05 and abs(clean["step_pct"]) < 0.5
