"""Two heights that disagree, and a third that says which cup is wrong; a cup that gives no records; and the records that teach nothing.
Every mast here is invented."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, odd_cup, toolbox  # noqa: E402
from bohemian_wind.ai import comparison as cmp  # noqa: E402
from bohemian_wind.ai import diagnostics as dg  # noqa: E402

quiet = lambda s: None  # noqa: E731
H = {"20 m": 20.0, "40 m": 40.0, "60 m": 60.0, "80 m": 80.0}


def mast(n=6000, seed=3) -> pd.DataFrame:
    """Four single cups on one profile, with a little scatter and calms."""
    rng = np.random.default_rng(seed)
    v = np.clip(8 + 5 * np.sin(np.arange(n) / 90.0) + rng.normal(0, 1, n), 0.3, None)
    return pd.DataFrame({c: np.round(v * (h / 80.0) ** 0.14 * (1 + rng.normal(0, 0.02, n)), 2) for c, h in H.items()}, index=pd.date_range("2030-01-01", periods=n, freq="10min"))


def day(df, heights=H):
    return odd_cup.on_the_day(df, heights, lambda a, b: dg.physical(df[[a, b]], heights, cmp.SHEAR[cmp.JUDGED])[a].to_numpy())


def test_a_healthy_mast_names_nobody():
    named, either, well = odd_cup.judge(mast(), H)
    assert not named.to_numpy().any() and not either.to_numpy().any() and well.to_numpy().mean() > 0.8
    assert not odd_cup.doubtful(mast(), H).to_numpy().any() and not any(x.to_numpy().any() for x in day(mast()))


@pytest.mark.parametrize("cup", list(H))
@pytest.mark.parametrize("share", [0.0, 1 / 30, 6.0])
def test_the_third_height_names_the_wrong_cup_and_leaves_the_healthy_ones_alone(cup, share):
    df = mast()
    df.loc[df.index[2000:2600], cup] = np.round(df[cup].iloc[2000:2600] * share, 2)
    named, either = day(df)
    assert named[cup].iloc[2000:2600].mean() > 0.6 and not named.drop(columns=cup).to_numpy().any() and either.to_numpy().sum() <= 12
    today = dg.physical(df, H, cmp.SHEAR[cmp.JUDGED])
    assert today.drop(columns=cup).to_numpy().any()                                       # the check on two heights alone names healthy cups with it


def test_nothing_later_than_a_record_is_used_for_it():
    df = mast()
    df.loc[df.index[2000:2600], "60 m"] = 0.0
    whole = day(df)
    for end in (2003, 2100, 2590, 3000):
        cut = day(df.iloc[:end])
        for a, b in zip(whole, cut):                                                      # a run becomes known with its sixth record: the last five may still change
            assert a.iloc[:end - 6].equals(b.iloc[:end - 6]), end


def test_with_two_cups_both_are_named_and_the_lower_one_teaches_nothing():
    two = {k: H[k] for k in ("40 m", "60 m")}
    df = mast()[list(two)]
    df.loc[df.index[2000:2600], "40 m"] = np.round(df["40 m"].iloc[2000:2600] / 30, 2)
    named, either = day(df, two)
    assert not named.to_numpy().any() and either["40 m"].any() and either["40 m"].equals(either["60 m"])
    doubt = odd_cup.doubtful(df, two)
    assert doubt["40 m"].iloc[2000:2600].all() and doubt["40 m"].sum() <= 640 and not doubt["60 m"].any()


def test_a_spell_is_taken_whole_with_its_light_winds_and_a_single_record_is_let_pass():
    df = mast()
    df.loc[df.index[2000:2600], "40 m"] = np.round(df["40 m"].iloc[2000:2600] / 30, 2)
    df.loc[df.index[3000:3003], "40 m"] = 0.1
    assert (df.drop(columns="40 m").iloc[2000:2600].max(axis=1) < odd_cup.WIND).sum() > 20      # calm in between, where nothing can be told
    doubt = odd_cup.doubtful(df, H)["40 m"]
    assert doubt.iloc[2000:2600].all() and not doubt.iloc[3000:3003].any()
    s = odd_cup.spells(doubt)
    assert len(s) == 1 and s[0][0] <= df.index[2000] and s[0][1] >= df.index[2599] and s[0][2] == doubt.sum()


def test_a_cup_far_too_high_does_not_drag_the_others_down():
    df = mast()
    df.loc[df.index[1000:3000], "80 m"] = 99.0
    doubt = odd_cup.doubtful(df, H)
    assert doubt["80 m"].iloc[1000:3000].mean() > 0.9 and not doubt.drop(columns="80 m").to_numpy().any()


def test_a_night_with_more_wind_at_forty_metres_than_at_eighty_is_weather():
    """Seen on public masts in plains: for some hours the two cups at 80 m read half of the cup at 40 m, and both say the same."""
    df = mast()
    df["80 m, other side"] = np.round(df["80 m"] * 1.01, 2)
    h = {**H, "80 m, other side": 80.0}
    k = df.index[2000:2060]
    df.loc[k, ["20 m", "40 m", "60 m", "80 m", "80 m, other side"]] = [4.2, 4.4, 2.8, 1.5, 1.5]
    assert not odd_cup.doubtful(df, h).to_numpy().any()
    df.loc[k, "80 m, other side"] = 4.6                                                    # and with the twin against it, it is a cup in doubt
    doubt = odd_cup.doubtful(df, h)
    assert doubt["80 m"].loc[k].all() and not doubt.drop(columns="80 m").to_numpy().any()


def test_a_cup_that_reads_a_storm_in_a_calm_is_the_wrong_one():
    df = mast()
    k = df.index[2000:2300]
    df.loc[k, ["20 m", "40 m", "60 m", "80 m"]] = [1.4, 1.3, 1.3, 9.0]                       # at 9 m/s it even agrees with the lowest cup
    doubt = odd_cup.doubtful(df, H)
    assert doubt["80 m"].loc[k].all() and not doubt.drop(columns="80 m").to_numpy().any()
    named, either = day(df)
    assert named["80 m"].loc[k].mean() > 0.9 and not named.drop(columns="80 m").to_numpy().any()


def test_a_cup_without_records_raises_an_alert_after_a_day_and_a_silent_mast_none():
    df = mast()
    df["80 m"] = np.nan                                                                    # blank from the first day to the last
    df.loc[df.index[3000:3100], "60 m"] = np.nan                                           # less than a day
    df.iloc[4000:4400] = np.nan                                                            # the logger was off
    s = odd_cup.silences(df)
    assert [x["sensor"] for x in s] == ["80 m"]
    assert s[0]["from"] == df.index[0] and s[0]["raised"] == df.index[143] and s[0]["to"] == df.index[-1] and s[0]["records"] == len(df) - 400


def test_two_dead_cups_do_not_outvote_two_that_turn():
    """And in a calm hour, when nothing turns fast enough to tell, the day before still does."""
    df = mast()
    k = df.index[1000:4000]
    df.loc[k, ["40 m", "80 m"]] = 0.2
    named, either = day(df)
    assert named[["40 m", "80 m"]].loc[k].to_numpy().mean() > 0.6
    assert not named[["20 m", "60 m"]].to_numpy().any() and either[["20 m", "60 m"]].to_numpy().sum() <= 12


@pytest.fixture(scope="module")
def watched(tmp_path_factory):
    """Invented logger files: one 80 m cup blank from the first day, the 60 m cup at a thirtieth of the wind for four days."""
    end = pd.Timestamp(2026, 11, 1)
    df, n = demo.mast_frame(end - pd.DateOffset(months=3), end), 0
    a = len(df) // 2
    for c in df.columns:
        if c.startswith("V1_80m"):
            df[c] = np.nan
            n += 1
        elif "60m" in c and c.startswith("V"):
            x = df[c].to_numpy(float).copy()
            x[a:a + 576] = np.round(x[a:a + 576] / 30, 3)
            df[c] = x
            n += 1
    assert n >= 8
    out = tmp_path_factory.mktemp("watch")
    demo.write_toa5(df, out / "mast")
    return toolbox.run("instrument_watch", {"data": str(out / "mast")}, out=out / "run", log=quiet)["result"], out / "run"


def test_the_tool_names_the_silent_cup_from_the_first_day_and_only_the_wrong_one_after(watched):
    r, out = watched
    alerts = pd.read_csv(out / "alerts.csv")
    silent = alerts[alerts["check"] == "silent"]
    assert set(silent["sensor"].str.contains("80")) == {True} and (pd.to_datetime(silent["raised"]) - pd.to_datetime(silent["from"])).max() <= pd.Timedelta("1D")
    assert r["data"]["by_check"]["silent"] == len(silent) >= 1
    rows = r["tables"][0]["rows"]
    assert rows and all("80" in x[1] or "60" in x[1] for x in rows) and any("gave no record while others did" in x[2] for x in rows)
    low = [x for x in rows if "60" in x[1]]
    assert low and any("does not fit the other heights" in x[2] for x in low)
    said = {x[0].split(":")[0]: x[3] for x in r["tables"][1]["rows"]}
    assert said["Silence"] == said["Third height"] == "yes"
    on = pd.Series([x[1] for x in rows]).value_counts()                                    # "most of them" only where it is so
    assert ("most of them on" in r["headline"]) == (len(on) > 1 and 2 * on.iloc[0] > len(rows)), r["headline"]
