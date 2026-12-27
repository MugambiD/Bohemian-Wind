"""Gaps rebuilt from the other cups: the hidden stretch is never seen, the measured record comes back as it was, every
rebuilt record is marked, and recovery counts measured records only. Every mast here is invented.
Run: python -m pytest tests/test_gap_filling.py -q"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import gaps as gp  # noqa: E402
from bohemian_wind import models, modules, toolbox  # noqa: E402
from bohemian_wind.ai import diagnostics as dg  # noqa: E402

quiet = lambda s: None  # noqa: E731


def mast(days=150, seed=5, sector=0.0):
    """The true wind, with a shaded sector at the top cup when asked for."""
    df = dg.invented_mast(seed, days)[["ws_80m", "ws_60m", "ws_40m"]]
    wd = pd.Series((180 + 170 * np.sin(np.arange(len(df)) / 300.0)) % 360.0, index=df.index)
    if sector:
        df["ws_80m"] = np.round(df["ws_80m"] * np.where((wd > 60) & (wd < 150), 1 - sector, 1.0), 2)
    return gp.Mast(df, {c: float(c[3:-1]) for c in df.columns}, wd)


@pytest.mark.parametrize("method", gp.ORDER)
def test_a_hidden_stretch_is_rebuilt_without_being_seen(method):
    m = mast()
    y = m.speeds["ws_80m"].to_numpy()
    want = np.zeros(len(y), bool)
    want[9000:10440] = True
    est = gp.rebuild(m, "ws_80m", ~want, want, method)
    assert np.isfinite(est[want]).all() and np.isnan(est[~want]).all()
    assert abs(est[want].mean() / y[want].mean() - 1) < 0.02
    other = gp.Mast(m.speeds.copy(), m.heights, m.direction)
    other.speeds.loc[want, "ws_80m"] = 99.0                                  # what is hidden may be anything
    assert np.allclose(gp.rebuild(other, "ws_80m", ~want, want, method)[want], est[want])


def test_blocks_are_full_spread_out_and_a_short_record_gives_none():
    y = np.ones(20000)
    y[5000:9000] = np.nan
    got = gp.blocks(y, 1008, 8)
    assert len(got) == 8 and all(np.isfinite(y[a:a + 1008]).mean() >= 0.9 for a in got) and got[0] < 4000 and got[-1] > 14000
    assert gp.blocks(y[:2000], 1008, 8) == [] and gp.blocks(np.full(20000, np.nan), 1008, 8) == []


def test_the_simplest_way_is_proposed_unless_a_finer_one_is_worth_it():
    plain = gp.judge(gp.try_out(mast(), "ws_80m", {"1 day": 144, "1 week": 1008}, 5))
    e = {k: x["mean_abs_error_pct"] for k, x in plain["methods"].items()}
    assert set(e) == set(gp.ORDER)
    best = plain["propose"]
    assert all(e[k] >= e[best] + gp.WORTH - 1e-9 or gp.ORDER.index(k) > gp.ORDER.index(best) for k in e if k != best)
    shaded = gp.judge(gp.try_out(mast(sector=0.12), "ws_80m", {"1 day": 144, "1 week": 1008}, 5))
    s = {k: x["mean_abs_error_pct"] for k, x in shaded["methods"].items()}
    assert s["sector and hour"] < 0.5 * s["one factor"] and shaded["propose"] not in ("one factor", "straight line")
    assert gp.judge([]) == {"methods": {}, "propose": None}


def test_the_measured_record_is_untouched_every_rebuilt_record_is_marked_and_recovery_is_not_raised():
    m = mast()
    true = m.speeds.copy()
    m.speeds.iloc[8000:9200, 0] = np.nan                                      # the top cup alone
    m.speeds.iloc[15000:15100] = np.nan                                       # the whole mast
    m.speeds.iloc[17000:21500, 0] = np.nan                                    # a month
    before = m.speeds.copy()
    got = gp.fill(m, "ws_80m", "sector and hour", longest=2000)
    assert m.speeds.equals(before) and got["measured"].equals(before["ws_80m"])
    kept = before["ws_80m"].notna().to_numpy()
    assert np.array_equal(got["with_rebuilt"].to_numpy()[kept], before["ws_80m"].to_numpy()[kept]) and not got["rebuilt"].to_numpy()[kept].any()
    r = got["rebuilt"].to_numpy()
    assert r[8000:9200].all() and not r[15000:15100].any() and not r[17000:21500].any() and r.sum() == 1200
    assert got["with_rebuilt"].iloc[15000:15100].isna().all()
    assert abs(got["with_rebuilt"].iloc[8000:9200].mean() / true["ws_80m"].iloc[8000:9200].mean() - 1) < 0.02
    assert gp.recovery(got["measured"]) == gp.recovery(before["ws_80m"]) < 100.0
    with pytest.raises(gp.GapError):
        gp.fill(m, "ws_80m", "magic")


def test_where_the_nearest_cup_is_silent_too_the_next_one_is_used():
    m = mast()
    m.speeds.iloc[8000:8500, 0] = np.nan
    m.speeds.iloc[8200:8500, 1] = np.nan
    got = gp.fill(m, "ws_80m", "one factor")
    assert got["rebuilt"].iloc[8000:8500].all()
    few = gp.Mast(m.speeds.iloc[:1500], m.heights, m.direction)
    assert not gp.fill(few, "ws_80m", "one factor")["rebuilt"].any()          # under two weeks in common: nothing to stand on


def test_the_gaps_are_listed_with_what_the_others_measured():
    m = mast()
    m.speeds.iloc[8000:8500, 0] = np.nan
    m.speeds.iloc[8200:8300] = np.nan
    m.speeds.iloc[:50, 0] = np.nan                                            # before the cup began, and after it ended
    m.speeds.iloc[-20:, 0] = np.nan
    g = gp.gaps(m.speeds["ws_80m"], m.speeds.drop(columns="ws_80m"))
    assert [(q["records"], q["others_turned"], q["edge"]) for q in g] == [(50, 50, "start"), (500, 400, ""), (20, 20, "end")]


# ---------- a cup that began late, a cup that reads next to nothing, and the test that is like the gap ----------

def late_and_low(seed=5):
    """A mast of eight months: the top cup is silent for its first two months, the 60 m cup is silent now and again in them, and reads a
    thirtieth of the wind in between. (the mast as recorded, the true wind, the low records)"""
    m = mast(240, seed)
    m.speeds["ws_20m"], m.heights["ws_20m"] = np.round(m.speeds["ws_40m"] * 0.93, 2), 20.0
    true, n = m.speeds.copy(), 8000
    m.speeds.iloc[:n + 640, 0] = np.nan
    low = np.zeros(len(true), bool)
    for a in range(400, n, 1100):
        low[a:a + 60] = True
    k = m.speeds.columns.get_loc("ws_60m")
    m.speeds.iloc[:n, k] = np.where(low[:n], np.round(true["ws_60m"].iloc[:n] / 30, 2), np.nan)
    return m, true, low


def test_a_gap_at_the_start_is_listed_and_rebuilt_only_when_asked_for():
    m, true, _ = late_and_low()
    n = 8640
    got = gp.fill(m, "ws_80m", "all cups")
    assert not got["rebuilt"].any() and gp.gaps(m.speeds["ws_80m"], m.speeds.drop(columns="ws_80m"))[0]["edge"] == "start"
    got = gp.fill(m, "ws_80m", "all cups", edges=True)
    assert got["rebuilt"].iloc[:n].all() and got["at_edge"].sum() == got["rebuilt"].sum() == n and gp.fill(m, "ws_80m", "all cups", longest=n - 1, edges=True)["rebuilt"].sum() == 0
    assert abs(got["with_rebuilt"].iloc[:n].mean() / true["ws_80m"].iloc[:n].mean() - 1) < 0.02
    inside = gp.fill(m, "ws_60m", "all cups")
    assert inside["rebuilt"].sum() and not inside["at_edge"].any()             # its first good record was a low one: what follows lies inside


@pytest.mark.parametrize("method", gp.ORDER)
def test_records_that_read_next_to_nothing_teach_nothing_and_still_count_as_measured(method):
    m, true, low = late_and_low()
    assert np.array_equal(m.doubt["ws_60m"].to_numpy(), low) and not m.doubt.drop(columns="ws_60m").to_numpy().any()
    got = gp.fill(m, "ws_60m", method, edges=True)
    kept = m.speeds["ws_60m"].notna().to_numpy()
    assert np.array_equal(got["with_rebuilt"].to_numpy()[kept], m.speeds["ws_60m"].to_numpy()[kept]) and gp.recovery(got["measured"]) == 100 * kept.mean()
    r = got["rebuilt"].to_numpy()
    clean = gp.Mast(m.speeds.mask(pd.DataFrame({c: low if c == "ws_60m" else False for c in m.speeds}, index=m.speeds.index)), m.heights, m.direction)
    assert np.allclose(gp.fill(clean, "ws_60m", method, edges=True)["with_rebuilt"].to_numpy()[r], got["with_rebuilt"].to_numpy()[r])      # as if the low records had never been
    assert abs(got["with_rebuilt"].to_numpy()[r].mean() / true["ws_60m"].to_numpy()[r].mean() - 1) < 0.02
    top = gp.fill(m, "ws_80m", method, edges=True)["with_rebuilt"].to_numpy()       # nor is a value rebuilt from one of them
    assert abs(top[low].mean() / true["ws_80m"].to_numpy()[low].mean() - 1) < 0.05


def test_the_error_comes_from_stretches_in_which_the_same_cups_were_silent():
    m, _, _ = late_and_low()
    like = gp.silences(m, "ws_80m", gp.wanted(m, "ws_80m", edges=True))
    assert like[0][0] == ("ws_60m",) and like[0][1] > 0.8 and sum(w for _, w in like) == pytest.approx(1)
    rows = gp.try_out(m, "ws_80m", {"1 day": 144, "1 week": 1008}, 6, ("one factor", "all cups"), like=like)
    assert sum(r["silent"] == ["ws_60m"] for r in rows) >= 0.7 * len(rows)
    whole = gp.judge(gp.try_out(m, "ws_80m", {"1 day": 144, "1 week": 1008}, 6, ("one factor", "all cups")))["methods"]
    same = gp.judge(rows)["methods"]
    assert same["one factor"]["rmse_ms"] > 1.1 * whole["one factor"]["rmse_ms"]         # from 40 m and not from 60 m: a harder thing, and the error says so
    y = m.speeds["ws_80m"].to_numpy()
    want = np.zeros(len(y), bool)
    want[20000:20144] = True
    blind = gp.Mast(m.speeds.copy(), m.heights, m.direction)
    blind.speeds.iloc[20000:20144, m.speeds.columns.get_loc("ws_60m")] = np.nan
    for k in gp.ORDER:                                                          # silent in the test is silent, to the last digit
        assert np.allclose(gp.rebuild(m, "ws_80m", ~want & np.isfinite(y), want, k, silent=("ws_60m",))[want], gp.rebuild(blind, "ws_80m", ~want & np.isfinite(y), want, k)[want]), k
    assert gp.silences(m, "ws_80m", np.zeros(len(y), bool)) == [((), 1.0)]
    assert gp._dealt([(("a",), 0.75), ((), 0.25)], 8).count(("a",)) == 6


def test_the_tool_lists_every_gap_with_its_reason_and_offers_the_one_at_the_edge(tmp_path):
    m, true, low = late_and_low()
    f = tmp_path / "t.csv"
    m.speeds.rename_axis("t").to_csv(f)
    out = toolbox.run("gap_filling", {"timeseries": str(f), "blocks": 2}, out=tmp_path / "a", log=quiet)["result"]
    gaps_ = next(t for t in out["tables"] if t["title"].startswith("The gaps"))["rows"]
    top = next(r for r in gaps_ if r[0] == "80 m")
    assert top[3:5] == ["8,640", "0"] and top[5] == "before the first good record: rebuilt only when asked for; longer than 31 days" and gaps_[0] == top
    assert any("80 m: no good record from the first day of the mast" in c and "(60 days)" in c and "set the longest gap to 60 days or more" in c for c in out["cautions"])
    assert any(f"60 m: {int(low.sum()):,} records do not fit the other cups" in c and "nothing was learned from them" in c for c in out["cautions"])
    assert "lie before a cup began or after it ended" in out["headline"] and "40 m" not in "".join(r[0] for r in gaps_)
    two = toolbox.run("gap_filling", {"timeseries": str(f), "blocks": 2, "edges": True, "longest_days": 61}, out=tmp_path / "b", log=quiet)["result"]
    d = pd.read_csv(tmp_path / "b" / "series_with_rebuilt.csv", index_col=0)
    assert two["data"]["heights"]["ws_80m"]["rebuilt_at_edge"] == 8640 and (d["ws_80m_is_rebuilt"].iloc[:8640] == 2).all() and set(d["ws_60m_is_rebuilt"]) == {0, 1, 2}
    assert not any("no good record from the first day" in c for c in two["cautions"]) and any("carry the mark 2" in n for n in two["notes"])
    assert abs(d["ws_80m_with_rebuilt"].iloc[:8640].mean() / true["ws_80m"].iloc[:8640].mean() - 1) < 0.02
    assert "60 m silent in" in next(t for t in two["tables"] if t["title"].startswith("How each way"))["note"]


@pytest.fixture(scope="module")
def tool(tmp_path_factory):
    out = tmp_path_factory.mktemp("gaps")
    return toolbox.run("gap_filling", {}, out=out, log=quiet, example=True), out


def test_the_tool_writes_measured_and_rebuilt_side_by_side(tool):
    r, out = tool[0]["result"], tool[1]
    d = pd.read_csv(out / "series_with_rebuilt.csv", index_col=0, parse_dates=True)
    top = r["data"]["heights"]["ws_80m"]
    assert d["ws_80m"].isna().sum() == top["missing"] == 1412 and d["ws_80m_is_rebuilt"].sum() == top["rebuilt"] == 1340
    assert d["ws_80m_with_rebuilt"].isna().sum() == 72 and "Recovery counts measured records only" in r["tables"][0]["note"]
    assert abs(top["recovery_pct"] - 100 * d["ws_80m"].notna().mean()) < 1e-6 and "every one" not in r["headline"] and "each one marked" in r["headline"]
    assert models.get("measurement", "gap_filling").label == "Experimental" and modules.of("tool:gap_filling") == "measurement"
    one = toolbox.run("gap_filling", {"timeseries": str(out / "series_with_rebuilt.csv"), "height": 80, "longest_days": 1, "blocks": 2}, out=out / "again", log=quiet)["result"]      # its own file, read again: measured records only
    assert one["data"]["heights"]["ws_80m"]["missing"] == 1412 and list(one["data"]["heights"]) == ["ws_80m"] and one["data"]["heights"]["ws_80m"]["rebuilt"] == 40


def test_a_record_without_gaps_says_so(tmp_path):
    f = tmp_path / "t.csv"
    mast(60).speeds.rename_axis("t").to_csv(f)
    r = toolbox.run("gap_filling", {"timeseries": str(f), "height": 80, "blocks": 2}, out=tmp_path / "a", log=quiet)["result"]
    assert r["headline"].startswith("No record is missing") and r["data"]["heights"]["ws_80m"]["rebuilt"] == 0


def test_what_the_tool_refuses(tmp_path):
    m = mast(30)
    f = tmp_path / "hourly.csv"
    m.speeds.resample("1h").mean().rename_axis("t").to_csv(f)
    with pytest.raises(toolbox.ToolError, match="ten-minute"):
        toolbox.run("gap_filling", {"timeseries": str(f)}, out=tmp_path / "a", log=quiet)
    m.speeds[["ws_80m"]].rename_axis("t").to_csv(f)
    with pytest.raises(toolbox.ToolError, match="two or more heights"):
        toolbox.run("gap_filling", {"timeseries": str(f)}, out=tmp_path / "b", log=quiet)
    m.speeds.rename_axis("t").to_csv(f)
    with pytest.raises(toolbox.ToolError, match="No wind speed at 100 m"):
        toolbox.run("gap_filling", {"timeseries": str(f), "height": 100}, out=tmp_path / "c", log=quiet)


def test_a_cup_that_does_not_agree_with_the_others_is_named_and_nothing_is_rebuilt(tmp_path):
    m = mast(120)
    bad = m.speeds.copy()
    n = len(bad)
    rng = np.random.default_rng(2)
    for a in range(0, n, 1000):                                               # a cup that jumps between too fast and too slow
        bad.iloc[a:a + 1000, 0] = np.round(bad.iloc[a:a + 1000, 0] * rng.choice([0.5, 1.0, 1.8]), 2)
    bad.iloc[8000:8300, 0] = np.nan
    bad.iloc[9000:9200, 1] = np.nan
    f = tmp_path / "t.csv"
    bad.rename_axis("t").to_csv(f)
    r = toolbox.run("gap_filling", {"timeseries": str(f), "blocks": 3}, out=tmp_path / "a", log=quiet)["result"]
    assert "ws_80m" not in r["data"]["heights"] and any("80 m" in c and "look for a fault" in c for c in r["cautions"])
    assert r["data"]["heights"]["ws_60m"]["rebuilt"] == 200                   # the others go on: the way that leans on the bad cup loses the test
    own = toolbox.run("gap_filling", {"timeseries": str(f), "blocks": 3, "height": 80, "method": "one factor"}, out=tmp_path / "b", log=quiet)["result"]
    assert own["data"]["heights"]["ws_80m"]["rebuilt"] == 300
