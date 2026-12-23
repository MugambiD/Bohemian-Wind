"""Testing long-term methods on time they have not seen: nothing leaks, the figures are right by hand, and the choice is the one the
planted truth asks for. Run: python -m pytest tests/test_out_of_time.py -q"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bohemian_wind.longterm import mcp, reference_check as rc, testing as ot  # noqa: E402
from test_measure_correlate_predict import long_record, table  # noqa: E402

SIMPLE = [("none", ("R",)), ("monthly_index", ("R",)), ("variance_ratio", ("R",)), ("linear", ("R",)), ("quantile_map", ("R",)), ("matrix", ("R",))]


def test_whole_weeks_and_months_are_left_out_with_a_day_on_both_sides():
    t = pd.date_range("2023-04-05 06:00", periods=24 * 400, freq="h")
    for design, n in (("weeks", 10), ("seasons", 7)):
        parts = ot.folds(t, design)
        assert len(parts) == n
        assert np.sum([test for _, test, _ in parts], axis=0).tolist() == [1] * len(t)              # every hour is tested once
        for _, test, learn in parts:
            assert not (test & learn).any()
            a, b = t[test], t[learn]
            gap = pd.Series(1, index=b.normalize().unique()).index
            for d in a.normalize().unique():
                assert not {d - pd.Timedelta(days=1), d, d + pd.Timedelta(days=1)} & set(gap)         # not even the day beside it
            assert (np.diff(np.flatnonzero(test)) > 1).sum() <= (len(t) // (24 * 70) + 1 if design == "weeks" else 0)     # in whole blocks
    _, test, learn = ot.folds(t, "weeks")[0]
    assert set(t[learn].month) == set(range(1, 13)) and len(set(t[test].month)) >= 5                 # the seasons stay in
    two = pd.date_range("2022-01-01", "2023-12-31 23:00", freq="h")
    years = ot.folds(two, "years")
    assert [len(set(two[learn].year)) for _, _, learn in years] == [1, 1] and ot.folds(t, "years") == []
    with pytest.raises(ValueError):
        ot.folds(t, "hours")


@pytest.mark.parametrize("correct_lag", [False, True])
def test_nothing_of_the_part_left_out_reaches_the_method(correct_lag, monkeypatch):
    """The mast's wind of one part is replaced by nonsense: what the methods say about that part must not move by a hair."""
    monkeypatch.setattr(ot, "DRAWS", 2)
    ref, mast = long_record()
    mast = mast.loc["2024"]
    keep = []
    real = mcp.Fitted.predict
    monkeypatch.setattr(mcp.Fitted, "predict", lambda self, target, draws=1, seed=0: keep.append(real(self, target, draws, seed)) or keep[-1])
    ot.out_of_time(mast, {"R": ref}, "seasons", SIMPLE, correct_lag=correct_lag)
    first, keep[:] = [p[0].copy() for p in keep[:len(SIMPLE)]], []
    c = mcp.concurrent(mast, {"R": ref})
    _, test, _ = ot.folds(c.t, "seasons")[0]
    spoiled = mast.copy()
    spoiled.loc[c.t[test], "ws"] = 25.0 * np.random.default_rng(0).random(int(test.sum()))
    got = ot.out_of_time(spoiled, {"R": ref}, "seasons", SIMPLE, correct_lag=correct_lag)
    for (key, _), a, b in zip(SIMPLE, first, keep[:len(SIMPLE)]):
        assert np.array_equal(a, b[0]), key
    assert abs(got["rows"][3]["parts"][0]["mean_pct"]) > 10                                          # and the error does see the nonsense


def test_the_errors_by_hand():
    from scipy.stats import ks_2samp
    t = pd.date_range("2023-01-01", periods=24 * 59, freq="h")
    y, p = np.full(len(t), 5.0), np.full((2, len(t)), 6.0)
    s = ot.scores(t, y, p)
    assert s["mean_pct"] == pytest.approx(20) and s["cube_pct"] == pytest.approx(100 * (216 / 125 - 1))
    q = ot.shape(t, y, p, 1.0)
    assert q["ks"] == 1.0 and q["emd_ms"] == pytest.approx(1.0) and q["month_rmse_pct"] == pytest.approx(20)
    jan = np.where(t.month == 1, 6.0, 5.0)[None]                                                      # January 1 m/s too high, February right
    assert ot.scores(t, y, jan, by_month=True)["mean_pct"] == pytest.approx(10)                       # each month weighs the same
    assert ot.scores(t, y, jan)["mean_pct"] == pytest.approx(20 * 31 / 59)
    assert ot.shape(t, y, jan, 1.0)["month_rmse_pct"] == pytest.approx(20 / math.sqrt(2))
    rng = np.random.default_rng(1)
    a, b = rng.gamma(4, 2, len(t)), rng.gamma(4, 2.2, len(t))
    assert ot.shape(t, a, b[None], 1.0)["ks"] == pytest.approx(ks_2samp(a, b).statistic, abs=1e-12)


def _row(method, ref, mean, cube=None):
    parts = [{"part": str(i), "mean_pct": m, "cube_pct": c} for i, (m, c) in enumerate(zip(mean, cube or [3 * m for m in mean]))]
    e = lambda k: float(np.mean([abs(p[k]) for p in parts]))  # noqa: E731
    return {"method": method, "reference": ref, "references": [ref], "refused": None, "parts": parts, "mean_error_pct": e("mean_pct"), "cube_error_pct": e("cube_pct")}


def test_the_simplest_way_that_cannot_be_told_from_the_best_is_recommended():
    none, line = _row("none", "none", [6, -8, 7, -6, 8, -7]), _row("linear", "R", [2.0, -2.2, 1.9, -2.1, 2.0, -2.0])
    trees = _row("learned", "R", [1.8, -2.1, 2.0, -1.9, 1.9, -1.8])
    test = {"design": "weeks", "parts": list("abcdef"), "rows": [none, line, trees]}
    r = ot.recommend(test)
    assert (r["method"], r["reference"]) == ("linear", "R") and ("learned", "R") in r["as_good"]     # better by 0.1: not told apart
    test["rows"][2] = _row("learned", "R", [0.2, -0.1, 0.2, -0.3, 0.1, -0.2])
    assert ot.recommend(test)["method"] == "learned"                                                 # clearly better: it wins, whatever its order
    # over years: a reference with 3 % of doubt does not pay where the measured year is off by 2 %, and pays where it is off by 5 %
    b = lambda none_, corr: {("none", "none"): {"total": none_, "reference": 0.0}, ("learned", "R"): {"total": corr, "reference": 3.0}}  # noqa: E731
    r = ot.recommend(test, budgets=b(2.0, 3.2))
    assert r["method"] == "none" and r["changed_by_years"] and any("does not pay" in w and "second reference" in w for w in r["why"])
    assert ot.recommend(test, budgets=b(5.0, 3.2))["method"] == "learned"
    # a rejected reference is never recommended, however well it did; the test still shows it
    r = ot.recommend(test, rejected=("R",))
    assert r["method"] == "none" and "R (rejected" in " ".join(r["why"])
    # a way that is good for the mean and bad for the cube does not pass
    test["rows"] = [none, _row("variance_ratio", "R", [1, -1, 1, -1, 1, -1], [12, -12, 11, -13, 12, -12]), _row("matrix", "R", [1, -1, 1, -1, 1, -1], [3, -3, 3, -3, 3, -3])]
    assert ot.recommend(test)["method"] == "matrix"


def test_a_reference_of_noise_leaves_no_correction_and_a_good_one_a_simple_method():
    ref, mast = long_record()
    year = mast.loc["2024"]
    noise = ref.copy()
    noise["ws"] = 0.03 * ref["ws"] + 0.97 * np.random.default_rng(8).permutation(ref["ws"].to_numpy())
    combos = [k for k in SIMPLE if k[0] not in ("matrix",)]
    r = ot.out_of_time(year, {"R": noise}, "weeks", combos)
    assert ot.recommend(r)["method"] == "none"                                                       # nothing to be learned: the measured year stands
    assert ot.unexplained(r, r["rows"][3]) > 0.6
    r = ot.out_of_time(year, {"R": ref}, "weeks", combos)
    pick = ot.recommend(r)
    assert pick["method"] in ("variance_ratio", "linear") and ot.unexplained(r, r["rows"][3]) < 0.1
    assert r["rows"][3]["mean_error_pct"] < 0.4 * r["rows"][0]["mean_error_pct"]


def test_a_relation_that_hangs_on_direction_is_worth_the_method_that_sees_it():
    rng = np.random.default_rng(6)
    t = pd.date_range("2023-01-01", periods=24 * 365, freq="h")
    week = np.repeat(rng.random(53) < 0.5, 24 * 7)[:len(t)]                                           # the wind turns from week to week
    x = np.clip(7 + 2 * np.repeat(rng.standard_normal(365), 24) * 0.6 + rng.normal(0, 1, len(t)), 0.5, 20)
    d = np.where(week, 60.0, 240.0) + rng.normal(0, 8, len(t))
    y = np.where(week, 1.3, 0.8) * x + rng.normal(0, 0.5, len(t))
    r = ot.out_of_time(table(t, np.maximum(y, 0), d), {"R": table(t, x, d)}, "weeks",
                       [("none", ("R",)), ("monthly_index", ("R",)), ("variance_ratio", ("R",)), ("linear", ("R",)), ("sector_linear", ("R",)), ("matrix", ("R",))])
    assert ot.recommend(r)["method"] == "sector_linear"


def test_a_rejected_reference_is_tried_alone_and_kept_out_of_the_regression_on_several():
    got = ot.combinations(("A", "B", "C"), learned=False, rejected=("B",))
    assert ("linear", ("B",)) in got and ("several", ("A", "C")) in got and sum(k == "none" for k, _ in got) == 1
    assert not any(k == "several" for k, _ in ot.combinations(("A", "B"), rejected=("B",))) and ("several", ("A", "B")) in ot.combinations(("A", "B"))


def test_refusals_are_kept_in_the_table():
    ref, mast = long_record()
    r = ot.out_of_time(mast.loc["2024"], {"R": ref[["ws"]]}, "weeks", [("none", ("R",)), ("linear", ("R",)), ("matrix", ("R",))])
    assert "wind direction" in r["rows"][2]["refused"] and r["rows"][1]["refused"] is None and "mean_error_pct" not in r["rows"][2]
    assert ot.recommend(r)["method"] in ("none", "linear")


def test_the_bootstrap_gives_the_spread_of_independent_weeks():
    """Weeks with means that differ by chance alone (standard deviation 1 m/s round 8): the mean of 52 of them is off by 1/sqrt(52)."""
    rng = np.random.default_rng(12)
    t = pd.date_range("2023-01-02", periods=24 * 7 * 52, freq="h")
    got = []
    for _ in range(3):
        y = 8 + np.repeat(rng.standard_normal(52), 24 * 7) + rng.normal(0, 0.1, len(t))
        c = mcp.concurrent(table(t, y), {"R": table(t, y)})
        long = mcp.hours_of({"R": table(t, y)})
        got.append(ot.learning_spread(c, "none", long, n=60))
    assert np.mean(got) == pytest.approx(100 / 8 / math.sqrt(52), rel=0.25)


def test_the_uncertainty_adds_up_and_says_what_it_rests_on():
    idx = pd.period_range("1990-01", "2024-12", freq="M")
    season = 6 + 2 * np.sin(2 * np.pi * idx.month.to_numpy() / 12)
    ref = pd.Series(season * (1 + 0.12 * np.random.default_rng(3).standard_normal(len(idx))), index=idx)
    luck = rc.window_spread(ref, 12)
    u = ot.uncertainty("linear", 1.2, 0.25, ref, 12, range(1, 13))
    assert u["years"] == pytest.approx(luck * 0.5, abs=0.006) and u["reference"] == 3.0 and u["seasons"] == 0
    assert u["total"] == pytest.approx(math.sqrt(1.2 ** 2 + (luck / 2) ** 2 + 9), abs=0.01)
    assert ot.uncertainty("linear", 1.2, 0.25, ref, 12, range(1, 13), difference_pct=5.0)["reference"] == 2.5
    assert ot.uncertainty("linear", 1.2, 0.25, ref, 12, range(1, 13), difference_pct=0.1)["reference"] == 1.0                # agreeing is not proof
    n = ot.uncertainty("none", 1.0, None, ref, 12, range(1, 13))
    assert n["total"] == pytest.approx(luck, abs=0.01) and n["reference"] == 0
    part = ot.uncertainty("none", 1.0, None, ref, 4, [1, 2, 3, 4])
    assert part["seasons"] == pytest.approx(abs(rc.season_gap(ref, [1, 2, 3, 4])), abs=0.01) and part["total"] > 10


def test_the_uncertainty_is_honest_on_invented_worlds():
    """Six invented worlds of twenty years, one year measured in each. The error of the long-term mean over the standard
    deviation given (without the fixed 3 % for the reference, which these worlds do not have) must be near one, not near three."""
    ratio = []
    for seed in range(20, 26):
        ref, mast = long_record(seed=seed)
        c, target = mcp.concurrent(mast.loc["2015"], {"R": ref}), mcp.hours_of({"R": ref})
        w = ot.out_of_time(mast.loc["2015"], {"R": ref}, "weeks", [("none", ("R",)), ("linear", ("R",))])
        thin = target.take(np.arange(0, len(target), 7))
        off = 100 * (ot.long_mean(thin.t, mcp.fit("linear", c).predict(thin)[0][0]) / mast["ws"].mean() - 1)
        u = ot.uncertainty("linear", ot.learning_spread(c, "linear", target, n=15), ot.unexplained(w, w["rows"][1]), rc.monthly_means(ref["ws"], 1.0), 12, range(1, 13))
        ratio.append(off / math.hypot(u["learning"], u["years"]))
    assert 0.4 < math.sqrt(np.mean(np.square(ratio))) < 1.7, ratio
