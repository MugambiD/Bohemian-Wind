"""The long-term methods (measure, correlate, predict) against independent calculations, analytical limits and planted relations.
Run: python -m pytest tests/test_measure_correlate_predict.py -q"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import longterm, models  # noqa: E402
from bohemian_wind.energy import hourly  # noqa: E402
from bohemian_wind.longterm import mcp  # noqa: E402


def table(t, ws, wd=None):
    return pd.DataFrame({"ws": ws, "wd": np.nan if wd is None else wd}, index=t)


def waves():
    """120 days of invented hours that anyone can rebuild: sums of sines, no random numbers."""
    i = np.arange(24 * 120)
    t = pd.date_range("2021-01-01", periods=len(i), freq="h")
    x = 7 + 2.5 * np.sin(0.011 * i) + 1.5 * np.sin(0.27 * i) + 0.8 * np.sin(1.9 * i)
    z = 6 + 2.0 * np.sin(0.011 * i + 0.4) + 1.2 * np.sin(0.27 * i + 0.9) + 0.9 * np.cos(2.3 * i)
    y = 0.9 + 1.12 * x + 0.9 * np.sin(0.61 * i) + 0.7 * np.cos(1.3 * i)
    return t, x, z, y


def long_record(seed=1, years=(2006, 2025), windy=None):
    """Twenty invented years of a reference and the mast's true wind, with season, day, weather and scatter."""
    rng = np.random.default_rng(seed)
    t = pd.date_range(f"{years[0]}-01-01", f"{years[1] + 1}-01-01", freq="h", inclusive="left")
    n, day = len(t), t.dayofyear.to_numpy()

    def memory(phi):
        from scipy.signal import lfilter
        return lfilter([np.sqrt(1 - phi ** 2)], [1, -phi], rng.standard_normal(n))
    g = memory(0.97)
    if windy:
        g = g + np.where(t.year == windy, 0.5, 0.0)
    x = np.maximum(0, 6 + 1.2 * np.sin(2 * np.pi * day / 365) + 2.2 * g + 0.6 * np.sin(2 * np.pi * t.hour.to_numpy() / 24))
    d = (90 + 60 * memory(0.98)) % 360
    y = np.maximum(0, 0.8 + 1.1 * x + memory(0.8))
    yd = (d + 15 + 8 * rng.standard_normal(n)) % 360
    return table(t, x, d), table(t, y, yd)


def pairs(ref, mast, a="2024-01-01", b="2024-12-31 23:00"):
    return mcp.concurrent(mast[a:b], {"R": ref}), mcp.hours_of({"R": ref})


# ---------- against other people's programs ----------

def test_the_lines_are_those_of_statsmodels_scipy_and_brightwind():
    """statsmodels 0.15.0 (OLS), brightwind 2.8.0 (OrdinaryLeastSquares, OrthogonalLeastSquares) and scipy.odr 1.18.1, run on the same
    invented series outside this repository. brightwind and statsmodels are not needed to run this test."""
    t, x, z, y = waves()
    a, b = mcp.ordinary(x, y)
    assert a == pytest.approx(0.9015424452230925, rel=1e-10) and b == pytest.approx(1.1199095377292438, rel=1e-10)      # statsmodels
    assert (a, b) == pytest.approx((0.9015424452230977, 1.119909537729243), rel=1e-10)                                  # brightwind
    a, b = mcp.total(x, y)
    assert (a, b) == pytest.approx((0.3900670810362943, 1.1929274020426581), rel=1e-10)                                 # the main axis of the covariance matrix (numpy.linalg.eigh)
    assert (a, b) == pytest.approx((0.390067056180223, 1.1929274053659142), rel=1e-7)                                   # scipy.odr, tolerance 1e-15
    assert (a, b) == pytest.approx((0.3900776411304803, 1.192925906481864), rel=5e-5)                                   # brightwind, which stops its search earlier
    a, b = mcp.ratio_of_spreads(x, y)
    assert b == pytest.approx(1.18202358310829, rel=1e-10)                                                               # pandas' two deviations
    c = mcp.concurrent(table(t, y), {"X": table(t, x), "Z": table(t, z)})
    f = mcp.fit("several", c)
    assert [f.info["intercept"], *f.info["weights"].values()] == pytest.approx([0.899823958591063, 1.1192454053932526, 0.0010602545565382452], rel=1e-8)
    assert mcp.correlation(x, y) == pytest.approx(0.9474510946594568, rel=1e-10)
    w = mcp.fit("weibull_scale", c.only("X")).info                                                                       # scipy.stats.weibull_min.fit, location 0
    assert (w["k_reference"], w["A_reference"]) == pytest.approx((3.700611270188028, 7.776031356914865), rel=1e-4)
    assert (w["k_mast"], w["A_mast"]) == pytest.approx((3.8924993286384115, 9.673175747951115), rel=1e-4)


def test_the_same_lines_from_statsmodels_when_it_is_here():
    sm = pytest.importorskip("statsmodels.api")
    _, x, _, y = waves()
    assert mcp.ordinary(x, y) == pytest.approx(tuple(sm.OLS(y, sm.add_constant(x)).fit().params), rel=1e-10)


def test_the_monthly_index_gives_the_programs_own_long_term_mean():
    """The same data through today's correction (longterm.monthly_index) and through this module: a whole year, and seven months."""
    ref, mast = long_record()
    mr = ref["ws"].groupby(ref.index.to_period("M")).mean()
    for a, b in (("2024-01-01", "2024-12-31 23:00"), ("2024-02-01", "2024-08-31 23:00")):
        c, target = pairs(ref, mast, a, b)
        own = longterm.monthly_index(mast["ws"][a:b].groupby(mast[a:b].index.to_period("M")).mean(), mr, (2006, 2025))
        ws, _ = mcp.fit("monthly_index", c).predict(target)
        month = target.t.month.to_numpy()
        got = np.mean([mr_ for mr_ in (ws[0][month == m].mean() for m in range(1, 13))])
        assert got == pytest.approx(own["long_term"], rel=2e-3), (a, own["long_term"], got)


# ---------- limits and planted relations ----------

def test_the_variance_ratio_keeps_mean_and_spread_and_the_regression_needs_its_scatter():
    ref, mast = long_record()
    c, _ = pairs(ref, mast)
    here = mcp.hours_of({"R": ref}, "2024-01-01", "2025-01-01")
    vr = mcp.fit("variance_ratio", c).predict(here)[0][0]
    assert vr.mean() == pytest.approx(c.y.mean(), rel=1e-3) and vr.std() == pytest.approx(c.y.std(), rel=5e-3)
    f = mcp.fit("linear", c)
    lin = f.predict(here)[0][0]
    bare = f.info["intercept"] + f.info["slope"] * c.X[:, 0]
    assert lin.mean() == pytest.approx(c.y.mean(), rel=2e-3) and lin.std() == pytest.approx(c.y.std(), rel=0.01)
    assert bare.std() < 0.95 * c.y.std() and np.mean(np.maximum(bare, 0) ** 3) < 0.97 * np.mean(c.y ** 3)             # what is lost without it
    assert np.mean(lin ** 3) == pytest.approx(np.mean(c.y ** 3), rel=0.015)


def test_total_least_squares_runs_away_where_the_two_hardly_follow_each_other():
    """Why it is never the simple choice: its slope goes to infinity as the correlation goes to nothing and the mast varies more than the reference."""
    rng = np.random.default_rng(2)
    x, e = rng.normal(7, 1.5, 9000), rng.normal(0, 2.5, 9000)
    slopes = {}
    for share in (0.9, 0.1, 0.03):
        y = 6 + share * (x - 7) + e
        slopes[share] = mcp.total(x, y)[1]
        a, b, c = np.var(x), np.var(y), np.mean((x - x.mean()) * (y - y.mean()))
        assert slopes[share] == pytest.approx(np.tan(0.5 * np.arctan2(2 * c, a - b)), rel=1e-9)            # the angle of the main axis, the textbook's way
    assert slopes[0.9] < 4 and slopes[0.1] > 15 and abs(mcp.ordinary(x, y)[1]) < 0.1
    assert "runs away" in mcp.METHODS["total_least_sq"].assumes


def test_quantile_mapping_finds_any_rising_curve():
    t, x, _, _ = waves()
    y = 0.5 * x ** 1.3
    c = mcp.concurrent(table(t, y), {"X": table(t, x)})
    far = table(t[:5], np.array([0.5, 4.0, 7.0, 11.0, 15.0]))
    ws = mcp.fit("quantile_map", c).predict(mcp.hours_of({"X": far}))[0][0]
    assert ws[1:4] == pytest.approx(0.5 * np.array([4.0, 7.0, 11.0]) ** 1.3, rel=0.01)
    top = np.quantile(x, 0.99)
    assert ws[4] == pytest.approx(15.0 * (0.5 * top ** 1.3) / top, rel=0.01)                                              # beyond the last percentile: its ratio


def test_the_weibull_scale_carries_scale_and_shape_in_proportion():
    """Both winds exact Weibull distributions; the long-term reference has scale x 1.1 and shape x 0.9: so must the mast."""
    n = 24 * 200
    t = pd.date_range("2020-01-01", periods=n, freq="h")
    u = np.random.default_rng(0).permutation((np.arange(n) + 0.5) / n)
    wb = lambda A, k: A * (-np.log(1 - u)) ** (1 / k)  # noqa: E731
    c = mcp.concurrent(table(t, wb(8.0, 2.4)), {"X": table(t, wb(6.0, 2.0))})
    ws = mcp.fit("weibull_scale", c).predict(mcp.hours_of({"X": table(t, wb(6.6, 1.8))}))[0][0]
    from math import gamma
    A, k = 8.8, 2.16
    assert ws.mean() == pytest.approx(A * gamma(1 + 1 / k), rel=2e-3) and np.mean(ws ** 3) == pytest.approx(A ** 3 * gamma(1 + 3 / k), rel=5e-3)


def test_directions_with_relations_of_their_own_are_found_and_thin_ones_take_the_common_line():
    rng = np.random.default_rng(3)
    n = 24 * 365
    t = pd.date_range("2022-01-01", periods=n, freq="h")
    x = np.clip(rng.normal(7, 2, n), 0.5, 15)
    d = np.where(rng.random(n) < 0.5, 60.0, 240.0) + rng.normal(0, 5, n)
    d[:60] = 150.0                                                                       # sixty hours: too few for a line
    y = np.where(np.abs(d - 60) < 40, 1.4, 0.8) * x
    c = mcp.concurrent(table(t, y, (d + 20) % 360), {"R": table(t, x, d)})
    probe = mcp.hours_of({"R": table(t[:3], np.array([10.0, 10.0, 10.0]), np.array([60.0, 240.0, 150.0]))})
    for key in ("sector_linear", "sector_variance"):
        f = mcp.fit(key, c)
        ws, wd = f.predict(probe)
        assert ws[0][:2] == pytest.approx([14.0, 8.0], abs=0.15), key
        a, b = (mcp.ordinary if key == "sector_linear" else mcp.ratio_of_spreads)(x, y)
        assert 150 in f.info["sectors_on_the_common_line"] and f.info["slopes"][60] == pytest.approx(1.4, abs=0.01)
        assert 8.0 < ws[0][2] < 14.0 and abs(ws[0][2] - (a + 10 * b)) < 4.1
        assert wd[0] == pytest.approx([80.0, 260.0, 170.0], abs=0.5)                     # the turn of 20 degrees comes along
    one = mcp.fit("linear", c).predict(probe, draws=200)[0].mean(axis=0)
    assert abs(one[0] - 14.0) > 2 and abs(one[1] - 8.0) > 2                              # which one line for all cannot
    ws, wd = mcp.fit("matrix", c).predict(probe, draws=200)
    assert ws[:, 0].mean() == pytest.approx(14.0, abs=0.8) and ws[:, 1].mean() == pytest.approx(8.0, abs=0.5)
    assert np.allclose((wd[:, 0] - 80.0 + 180) % 360 - 180, 0, atol=1.0)


def test_the_matrix_keeps_two_winds_apart_where_a_line_gives_their_mean():
    """The same reference wind goes with calm or with strong wind at the mast: the joint distribution keeps both."""
    rng = np.random.default_rng(5)
    n = 24 * 200
    t = pd.date_range("2022-01-01", periods=n, freq="h")
    x = np.clip(rng.normal(7, 1.5, n), 1, 14)
    y = np.where(rng.random(n) < 0.5, 0.5 * x, 1.5 * x)
    c = mcp.concurrent(table(t, y, np.full(n, 100.0)), {"R": table(t, x, np.full(n, 90.0))})
    ws = mcp.fit("matrix", c).predict(mcp.hours_of({"R": table(t, x, np.full(n, 90.0))}))[0][0]
    assert np.mean(ws ** 3) == pytest.approx(np.mean(y ** 3), rel=0.02)
    assert np.quantile(ws, 0.25) == pytest.approx(np.quantile(y, 0.25), rel=0.03) and np.quantile(ws, 0.75) == pytest.approx(np.quantile(y, 0.75), rel=0.03)


def test_a_windy_year_is_put_in_proportion_and_no_correction_leaves_it():
    ref, mast = long_record(seed=4, windy=2024)
    c, target = pairs(ref, mast)
    truth = mast["ws"].mean()
    off = {}
    for m in mcp.ordered(learned=False):
        if m.several:
            continue
        ws, wd = mcp.fit(m.key, c).predict(target)
        assert ws.shape == wd.shape == (1, len(ref)) and np.isfinite(ws).all() and (ws >= 0).all()
        off[m.key] = 100 * (ws.mean() / truth - 1)
        turn = np.nanmean((wd[0] - mast["wd"].to_numpy() + 180) % 360 - 180)
        assert abs(turn) < 3 or m.key in ("none", "monthly_index"), m.key
    assert off["none"] > 8 and all(abs(v) < 2.5 for k, v in off.items() if k != "none"), off


def test_several_references_beat_either_and_say_when_one_adds_nothing():
    ref, mast = long_record()
    noise = np.random.default_rng(9)
    a, b = ref.copy(), ref.copy()
    a["ws"] = np.maximum(0, a["ws"] + noise.normal(0, 2, len(a)))
    b["ws"] = np.maximum(0, b["ws"] + noise.normal(0, 2, len(b)))
    c = mcp.concurrent(mast.loc["2024"], {"A": a, "B": b})
    f = mcp.fit("several", c)
    assert f.info["r"] > max(mcp.correlation(c.y, c.X[:, 0]), mcp.correlation(c.y, c.X[:, 1])) + 0.03
    assert min(f.info["weights"].values()) > 0.3 and not f.info["negative_weight"]
    same = mcp.fit("several", mcp.concurrent(mast.loc["2024"], {"A": a, "A again": a + 1e-6 * noise.normal(size=(len(a), 1))}))
    assert same.info["r_between_references"] > 0.999


# ---------- the pieces ----------

def test_draws_are_even_so_no_luck_enters():
    v = np.sort(np.random.default_rng(0).gamma(2, 3, 50))
    k = mcp.balanced(np.zeros(200, dtype=int), {0: np.arange(50)}, np.random.default_rng(1))
    assert np.bincount(k, minlength=50).tolist() == [4] * 50 and v[k].mean() == pytest.approx(v.mean(), rel=1e-12)


def test_the_mast_is_averaged_to_the_references_step_as_the_program_does_it():
    rng = np.random.default_rng(2)
    t = pd.date_range("2023-03-01", periods=6 * 24 * 30, freq="10min")
    ws, wd = pd.Series(rng.gamma(4, 2, len(t)), t), pd.Series(rng.uniform(0, 360, len(t)), t)
    ws.iloc[rng.random(len(t)) < 0.2] = np.nan
    a, b = mcp.average(ws, wd), hourly.hours(ws, wd)
    pd.testing.assert_frame_equal(a, b, check_freq=False)                                 # the hourly output's own averaging
    # a clock two hours ahead of UTC: 02:00 on the logger is midnight in UTC
    assert mcp.average(ws, wd, utc_offset_h=2.0).index[0] == pd.Timestamp("2023-02-28 22:00")
    three = mcp.average(ws, step_h=3.0)["ws"]
    assert three.index[1] - three.index[0] == pd.Timedelta(hours=3) and three.iloc[0] == pytest.approx(ws.iloc[:18].mean())
    hole = ws.copy()
    hole.iloc[:3] = np.nan                                                                 # three of six records gone: not an hour
    assert np.isnan(mcp.average(hole)["ws"].iloc[0])
    with pytest.raises(ValueError, match="at least as fine"):
        mcp.average(ws.resample("D").mean(), step_h=1.0)


def test_a_clock_that_is_wrong_is_found_and_the_reference_can_be_moved():
    ref, mast = long_record()
    late = mast.loc["2024"].copy()
    late.index = late.index + pd.Timedelta(hours=5)                                        # the logger ran on local time, five hours ahead
    g = mcp.lag(late, ref)
    assert g["lag_h"] == -5.0 and g["r_best"] > g["r_now"] + 0.05                          # the reference comes five hours earlier
    assert mcp.lag(late, mcp.shifted(ref, g["lag_h"]))["lag_h"] == 0.0


def test_a_clock_that_was_changed_on_the_way_is_found_with_its_day_and_a_quiet_one_is_left_alone():
    ref, mast = long_record()
    y = mast.loc["2024", "ws"]
    day = pd.Timestamp("2024-06-10")
    written = y.copy()                                                                      # five hours ahead of UTC until 9 June, on UTC after it
    written.index = [t + pd.Timedelta(hours=5) if t < day else t for t in y.index]
    sun = lambda t: 20 + 6 * np.sin(2 * np.pi * (t.hour.to_numpy() - 8) / 24)  # noqa: E731
    noise = np.random.default_rng(3)
    air = pd.Series(sun(y.index) + noise.normal(0, 1, len(y)), written.index)
    g = mcp.clock(air, pd.Series(sun(ref.index), ref.index))                                # from a thermometer
    assert (g["change"]["before_h"], g["change"]["after_h"]) == (5.0, 0.0) and abs(pd.Timestamp(g["change"]["last_day_before"]) - day) <= pd.Timedelta(days=2)
    w = mcp.clock(written, ref["ws"])                                                       # and from the wind, where it follows closely enough
    assert (w["change"]["before_h"], w["change"]["after_h"]) == (5.0, 0.0) and abs(pd.Timestamp(w["change"]["last_day_before"]) - day) <= pd.Timedelta(days=5)
    # put right: one clock, and the same hours as before the logger spoilt them (a few hours were written twice)
    back = mcp.on_utc(written, 5.0, day + pd.Timedelta(hours=5), 0.0)
    assert mcp.clock(back, ref["ws"])["change"] is None and len(back) > len(y) - 12
    assert (back - y.reindex(back.index)).abs().max() == 0 or (back.reindex(y.index) - y).abs().gt(0).sum() <= 5
    steady = mcp.clock(y, ref["ws"])
    assert steady["ahead_h"] == 0 and steady["change"] is None and mcp.clock(y.iloc[:24 * 30], ref["ws"]) is None
    half = y.copy()
    half.index = half.index + pd.Timedelta(hours=5)
    assert mcp.clock(half, ref["ws"])["ahead_h"] == 5.0


def test_methods_refuse_and_say_why(monkeypatch):
    ref, mast = long_record()
    c, _ = pairs(ref, mast)
    few = c.take(c.t < pd.Timestamp("2024-03-15"))
    with pytest.raises(mcp.Refusal, match="90 days"):
        mcp.fit("linear", few)
    with pytest.raises(mcp.Refusal, match="180 days"):
        mcp.fit("matrix", c.take(c.t < pd.Timestamp("2024-05-15")))
    with pytest.raises(mcp.Refusal, match="wind direction"):
        mcp.fit("sector_linear", mcp.concurrent(mast.loc["2024"], {"R": ref[["ws"]]}))
    with pytest.raises(mcp.Refusal, match="two or more references"):
        mcp.fit("several", c)
    upside_down = ref.copy()
    upside_down["ws"] = 20.0 - ref["ws"]                                                   # the reference is calm when the mast is windy
    bad = mcp.concurrent(mast.loc["2024"], {"R": upside_down})
    for m in mcp.ordered():
        if m.key in ("none", "monthly_index") or m.several:
            continue
        with pytest.raises(mcp.Refusal, match="the mast does not"):
            mcp.fit(m.key, bad)
    monkeypatch.setattr(mcp, "has_learner", lambda: False)
    with pytest.raises(mcp.Refusal, match="scikit-learn"):
        mcp.fit("learned", c)
    with pytest.raises(mcp.Refusal, match="share no time"):
        mcp.concurrent(mast.loc["2024"], {"R": ref.loc["2010":"2012"]})


def test_the_learned_method_knows_no_wind_above_what_it_was_shown():
    pytest.importorskip("sklearn")
    ref, mast = long_record()
    c, _ = pairs(ref, mast)
    f = mcp.fit("learned", c)
    storm = table(pd.date_range("2030-01-01", periods=48, freq="h"), np.full(48, 40.0), np.full(48, 90.0))
    ws = f.predict(mcp.hours_of({"R": storm}))[0][0]
    assert ws.max() <= c.y.max() + 4 and f.info["r_on_hours_not_seen"] < 0.99 and mcp.METHODS["learned"].learned
    assert mcp.fit("linear", c).predict(mcp.hours_of({"R": storm}))[0][0].min() > 40       # a line does, right or wrong


def test_every_method_says_what_it_assumes_and_stands_in_the_catalogue_beside_todays():
    rows = {r["key"]: r for r in models.catalogue("longterm")}
    assert models.default("longterm") == "monthly_index"                                   # nothing has taken its place
    for m in mcp.METHODS.values():
        assert m.what and m.assumes and m.refuses
        if m.key != "none":
            assert m.key in rows and rows[m.key]["label"] in ("Experimental", "Calculation-verified")
    assert [k for k, r in rows.items() if r["label"] == "Calculation-verified"] and rows["matrix"]["label"] == rows["learned"]["label"] == "Experimental"
    assert [m.key for m in mcp.ordered()][:2] == ["none", "monthly_index"] and mcp.ordered()[-1].learned
    json.dumps(rows)
