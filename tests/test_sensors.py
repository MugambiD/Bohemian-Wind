"""Sensor health (bohemian_wind/sensors.py). Invented masts with a known truth: a shadow of known place, width and depth;
a step, a slide, friction and a turned vane of known date and size. Each must be found, put on the right sensor when a
third one can tell, and on none when it cannot. A mast without faults must raise nothing.
The statistics are checked against hand calculations and an independent implementation (scipy's Theil-Sen slope)."""
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import exclusions, qc  # noqa: E402
from bohemian_wind import sensors as sn  # noqa: E402
from bohemian_wind.mastdata import Mast, parse_booms  # noqa: E402
from bohemian_wind.points import Sensor  # noqa: E402
from bohemian_wind.sympro import Dataset  # noqa: E402

START = pd.Timestamp("2024-01-01")


def wander(rng, n, rho):
    e = rng.normal(size=n) * np.sqrt(1 - rho ** 2)
    from scipy.signal import lfilter
    return lfilter([1.0], [1.0, -rho], e)


def shade(wd, centre, half=30.0, depth=0.2):
    d = np.abs(sn.circ_diff(wd, centre))
    return 1.0 - depth * np.where(d < half, 0.5 * (1 + np.cos(np.pi * d / half)), 0.0)


@lru_cache(maxsize=3)
def _invented(days, seed, utc, lon):
    rng = np.random.default_rng(seed)
    n = days * 144
    idx = pd.date_range(START, periods=n, freq="10min")
    hour, year = idx.hour.to_numpy() + idx.minute.to_numpy() / 60, idx.dayofyear.to_numpy() / 365.25
    u = np.clip(8.0 + 1.0 * np.cos(2 * np.pi * year) + 2.6 * wander(rng, n, 0.985), 0.4, 28)
    wd = (np.cumsum(rng.normal(0, 6.0, n)) + 90) % 360
    alpha = 0.16 + 0.07 * np.cos(2 * np.pi * (hour - 3) / 24) + 0.03 * np.cos(2 * np.pi * year) + 0.02 * wander(rng, n, 0.9)
    f = pd.DataFrame(index=idx)
    noise = lambda s=0.006: 1 + rng.normal(0, s, n)  # noqa: E731
    f["A"], f["B"] = u * shade(wd, 180.0) * noise(), 1.004 * u * shade(wd, 0.0, depth=0.15) * noise()
    f["C"], f["E"] = u * (60 / 80) ** alpha * noise(0.012), u * (40 / 80) ** alpha * noise(0.015)
    f["D1"], f["D2"] = (wd + rng.normal(0, 2, n)) % 360, (wd + 3 + rng.normal(0, 3, n)) % 360
    solar = hour - utc + lon / 15
    f["T"] = 20 + 5 * np.cos(2 * np.pi * (solar - 14.5) / 24) + wander(rng, n, 0.99)
    # 1.1 hPa twice a day, highest near 10 h by the sun, on top of weather of several hPa
    f["P"] = 880 + 1.1 * np.cos(2 * np.pi * (solar - 10) / 12) + 0.6 * np.cos(2 * np.pi * (solar - 5) / 24) + 4 * wander(rng, n, 0.9995)
    return f


def mast(days=420, seed=5, booms=(0.0, 180.0), third=True, change=None, vanes=2, temp=True, lon=36.0, utc=3.0, baro=False):
    """Cups A and B at 80 m (booms north and south, so shadows at 180 and 0 deg), one at 60 m, one at 40 m, two vanes.
    change: a function (frame) that plants a fault."""
    f = _invented(days, seed, utc, lon).copy()
    if change:
        change(f)
    cups = [("A", 80.0), ("B", 80.0)] + ([("C", 60.0), ("E", 40.0)] if third else [])
    s = [Sensor(channel=i + 1, kind="wind_speed", ch_type="Anem", height=h, bearing="", units="m/s", cols={"Avg": k}, name=f"{k} WS {h:g} m") for i, (k, h) in enumerate(cups)]
    s += [Sensor(channel=8 + i, kind="wind_direction", ch_type="Vane", height=h, bearing="", units="deg", cols={"Avg": k}, name=f"{k} WD {h:g} m")
          for i, (k, h) in enumerate((("D1", 78.0), ("D2", 58.0))[:vanes])]
    if temp:
        s.append(Sensor(channel=12, kind="temperature", ch_type="Temp", height=4.0, bearing="", units="C", cols={"Avg": "T"}, name="T 4 m"))
    if baro:
        s.append(Sensor(channel=13, kind="pressure", ch_type="Baro", height=4.0, bearing="", units="hPa", cols={"Avg": "P"}, name="P 4 m"))
    ds = Dataset(files=[], data=f[[x.avg_col for x in s]].copy(), columns={}, site={}, loggers=[], ipacks=[], channel_history=pd.DataFrame())
    named = {"A WS 80 m": booms[0], "B WS 80 m": booms[1]} if booms else {}
    return Mast(ds, qc.run_qc(ds, s), s, "invented", "invented", 0.0, lon, 1000.0, utc, named)


def looks(h):
    return [f for f in h["findings"] if f["level"] == "look"]


def after(day):
    return START + pd.Timedelta(days=day)


def test_a_mast_without_faults_raises_nothing_and_its_shadows_are_measured():
    h = sn.health(mast())
    assert not looks(h), looks(h)
    assert not h["draft"]
    sh = h["pairs"][0]["shadow"]
    a, b = (sh["a"], sh["b"]) if h["pairs"][0]["a"].startswith("A") else (sh["b"], sh["a"])
    assert abs(sn.circ_diff(a["shadow"]["centre_deg"], 180)) < 4 and abs(sn.circ_diff(b["shadow"]["centre_deg"], 0)) < 4
    assert abs(a["shadow"]["depth_pct"] - 20) < 1.5 and abs(b["shadow"]["depth_pct"] - 15) < 1.5
    # the planted dip is wider than 1 % over +-25.5 deg for the deep one; the bins are 5 deg
    assert 40 <= a["shadow"]["width_deg"] <= 60 and a["verdict"] == b["verdict"] == "agrees with the boom"
    use = sh["table"]["use"]
    a_is = "a" if h["pairs"][0]["a"].startswith("A") else "b"
    assert use[180.0] == ("b" if a_is == "a" else "a") and use[0.0] == a_is and use[90.0] == use[270.0] == "either"
    assert abs(h["clock"]["difference_h"]) < 1.0 and "agrees with UTC+3" in h["clock"]["verdict"]


def test_booms_and_vane_north_that_do_not_fit_the_shadow_are_told_apart():
    h = sn.health(mast(booms=(40.0, 220.0)))                          # both booms 40 deg off: one turn shared by both, so the vane's north
    assert any(f["what"] == "Vane north" and "-40" in f["text"] for f in looks(h))
    h = sn.health(mast(booms=(0.0, 100.0)))                           # one boom wrong: no word on the vane's north
    said = looks(h)
    assert any(f["what"].startswith("B WS") and "80 deg away" in f["text"] for f in said) and not any(f["what"] == "Vane north" for f in said)
    one = mast(booms=None)
    p = sn.health(one)["pairs"][0]["shadow"]
    assert {round(p[k]["implied_boom_deg"] / 10) % 36 for k in "ab"} == {0, 18}              # with no booms given, the shadow says where they point


@pytest.mark.parametrize("cup, size", [("A", -0.03), ("B", 0.02)])
def test_a_step_is_dated_sized_and_put_on_the_cup_that_changed(cup, size):
    day = 320
    h = sn.health(mast(change=lambda f: f.__setitem__(cup, f[cup] * np.where(f.index >= after(day), 1 + size, 1.0))))
    p = h["pairs"][0]
    (s,) = p["change"]["steps"]
    sign = 1 if p["a"].startswith(cup) else -1
    assert p["change"]["kind"] == "steps" and abs(s["at"] - after(day)) <= pd.Timedelta(days=2)
    assert s["size"] == pytest.approx(sign * 100 * np.log(1 + size), abs=0.25) and s["chance"] <= sn.CHANCE
    w = p["who"][0]
    assert p[w["who"]].startswith(cup) and w["odds"] >= sn.ODDS
    assert [d["action"] for d in h["draft"]] == ["use other cup", "scale"] and all(d["sensor"].startswith(cup) for d in h["draft"])
    assert float(h["draft"][1]["factor"]) == pytest.approx(1 / (1 + size), abs=0.002) and h["draft"][1]["instead"]
    assert any("not wear" in f["text"] and f["what"].startswith(cup) for f in looks(h))


def test_wear_is_a_slide_and_not_a_step_and_is_put_on_the_worn_cup():
    def wear(f):
        t = (f.index - f.index[0]).total_seconds().to_numpy() / 86400
        f["B"] = f["B"] * (1 - 0.04 * np.clip((t - 300) / 600, 0, None))
    h = sn.health(mast(days=900, change=wear))
    p = h["pairs"][0]
    c = p["change"]
    sign = 1 if p["a"].startswith("A") else -1
    assert c["kind"] == "gradual" and not c["steps"]
    assert c["low"] < sign * 100 * 0.04 * 365.25 / 600 < c["high"] or abs(c["per_year"] - sign * 2.43) < 0.35
    assert abs(c["from"] - after(300)) < pd.Timedelta(days=70) and c["total"] == pytest.approx(sign * 4.0, abs=0.5)
    assert p[p["who"][0]["who"]].startswith("B") and any("worn bearing" in f["text"] for f in looks(h))


def test_with_two_cups_only_the_change_is_found_and_nobody_is_blamed():
    h = sn.health(mast(third=False, change=lambda f: f.__setitem__("A", f["A"] * np.where(f.index >= after(250), 0.97, 1.0))))
    p = h["pairs"][0]
    assert p["change"]["kind"] == "steps" and p["who"][0]["who"] is None and not h["draft"]
    assert any("cannot be told" in f["text"] for f in looks(h))


def test_friction_shows_in_light_wind_and_not_in_the_ratio():
    def stiff(f):                                                     # the bearing takes 0.25 m/s, and the cup starts late
        x = f["B"].to_numpy() - 0.25
        f["B"] = np.where(f["B"] < 1.9, 0.2, np.maximum(x, 0.2))
    h = sn.health(mast(change=stiff))
    lw = h["pairs"][0]["light"]
    d = lw["low_wind_difference_ms"] * (1 if h["pairs"][0]["a"].startswith("A") else -1)
    assert d > 0.15 and max(lw["stands_still_a_pct"], lw["stands_still_b_pct"]) > 5
    assert any(f["what"].startswith("B WS") and "starts late" in f["text"] for f in looks(h))
    assert any(f["what"].startswith("B WS") and "light wind" in f["text"] for f in h["findings"])


@pytest.mark.parametrize("vane, other, turn", [("D1", "D2", 18.0), ("D2", "D1", -12.0)])
def test_a_vane_that_turned_is_named_by_the_shadow_of_the_mast(vane, other, turn):
    h = sn.health(mast(change=lambda f: f.__setitem__(vane, (f[vane] + np.where(f.index >= after(300), turn, 0.0)) % 360)))
    r = next(x for x in h["vanes"] if "change" in x)
    (s,) = r["change"]["steps"]
    assert abs(s["at"] - after(300)) <= pd.Timedelta(days=7) and abs(abs(s["size"]) - abs(turn)) < 1.0
    assert any(f["what"].startswith(vane) and "The mast does not turn" in f["text"] for f in looks(h))
    (d,) = h["draft"]
    assert d["sensor"].startswith(vane) and d["action"] == "vane offset" and abs(float(d["offset"]) + turn) <= 2


def test_one_wild_week_is_named_and_does_not_hide_a_step_and_a_loose_vane_is_seen():
    def faults(f):
        f["A"] = f["A"] * np.where(f.index >= after(300), 0.98, 1.0)
        f["B"] = f["B"] * np.where((f.index >= after(100)) & (f.index < after(107)), 0.93, 1.0)
        f["D2"] = (f["D2"] + 25 * np.sin(2 * np.pi * np.arange(len(f)) / (90 * 144))) % 360      # swings right round every 90 days
    h = sn.health(mast(change=faults))
    c = h["pairs"][0]["change"]
    assert len(c["steps"]) == 1 and abs(c["steps"][0]["at"] - after(300)) <= pd.Timedelta(days=2) and 1 <= len(c["odd"]) <= 2
    said = " | ".join(f["text"] for f in looks(h))
    assert "standing alone" in said and "wander against each other" in said


def test_the_only_vane_that_turned_is_found_by_the_shadow_alone():
    h = sn.health(mast(vanes=1, change=lambda f: f.__setitem__("D1", (f["D1"] + np.where(f.index >= after(250), 30.0, 0.0)) % 360)))
    assert any("the only vane" in f["text"] and "+30 deg" in f["text"] for f in looks(h))


def test_dead_band_dropouts_repeats_copies_and_clock():
    rng = np.random.default_rng(2)

    def faults(f):
        band = (f["D1"] >= 352) & (f["D1"] < 360)
        f.loc[band, "D1"] = np.where(rng.random(int(band.sum())) < 0.5, 350.0, 1.0)
        f.loc[f.index[rng.choice(np.arange(20000, 60000), 150, replace=False)], "C"] = np.nan          # a loose connector
        f.iloc[3000:3012] = f.iloc[2999].to_numpy()                                                   # a logger that wrote one record 13 times
        f.iloc[40000:40200] = f.iloc[10000:10200].to_numpy()                                          # a stretch imported twice
    h = sn.health(mast(change=faults, utc=3.0))
    text = " | ".join(f["what"] + ": " + f["text"] for f in looks(h))
    assert "D1 WD 78 m gives almost no wind from 352 to 0 deg" in text
    assert "C WS 60 m drops out" in text and "12 records repeat" in text and "200 records from" in text and "stand again" in text
    acts = {(d["sensor"], d["action"]) for d in h["draft"]}
    assert acts == {("all", "leave out")}


def shifted(name, day, hours):
    """The clock put forward from a day on: the reading of an hour stands under a later time."""
    return lambda f: f.__setitem__(name, np.where(f.index >= after(day), f[name].shift(int(6 * hours)).bfill().ffill(), f[name]))


def test_the_clock_by_the_pressure_tide_and_by_the_warmest_hour():
    late = mast()
    late.utc_offset_h = -3.0                                          # the files say UTC-3, the sun says UTC+3
    c = sn.health(late)["clock"]
    assert c["by"] == "temperature" and "does not fit UTC-3" in c["verdict"] and abs(c["suggested_utc_offset_h"] - 3.0) < 1.0
    # by temperature a jump of two hours could be a cloudy season, and is not called; one of five hours is
    assert not sn.health(mast(change=shifted("T", 250, 2)))["clock"]["steps"]
    c = sn.health(mast(change=shifted("T", 250, 5)))["clock"]
    assert len(c["steps"]) == 1 and abs(c["steps"][0]["size"] - 5.0) < 0.3 and [round(p["utc_offset_h"]) for p in c["parts"]] == [3, 8]
    # by the pressure tide one hour is seen, as when someone sets a logger to summer time
    good = sn.health(mast(baro=True))["clock"]
    assert good["by"] == "tide" and "agrees with UTC+3" in good["verdict"] and abs(good["difference_h"]) < 0.4 and not good["steps"]
    h = sn.health(mast(baro=True, change=lambda f: [shifted(k, 250, 1)(f) for k in ("T", "P")]))
    c = h["clock"]
    assert len(c["steps"]) == 1 and abs(c["steps"][0]["size"] - 1.0) < 0.3 and abs(c["steps"][0]["at"] - after(250)) < pd.Timedelta(days=15)
    assert any(f["what"] == "Clock" and "by the twice-daily wave of air pressure" in f["text"] for f in looks(h))
    # twelve hours wrong leaves the tide as it is: the warmest hour tells the two apart
    half = mast(baro=True)
    half.utc_offset_h = -9.0
    c = sn.health(half)["clock"]
    assert "does not fit UTC-9" in c["verdict"] and abs(c["suggested_utc_offset_h"] - 3.0) < 0.5


def test_the_statistics_against_hand_figures_and_an_independent_implementation():
    # the step statistic by hand: 0 0 0 0 1 1 1 1 has mean 0.5, sd 0.5345; z = -+0.9354; T = 4 x 0.875 + 4 x 0.875 = 7
    t, k = sn._snht(np.array([0, 0, 0, 0, 1, 1, 1, 1.0]), 2)
    assert t[0] == pytest.approx(7.0) and k[0] == 4
    rng = np.random.default_rng(0)
    x, y = np.arange(80.0), 0.03 * np.arange(80.0) + rng.normal(size=80)
    assert sn.slope(x, y)["slope"] == pytest.approx(stats.theilslopes(y, x)[0], abs=1e-12)
    lo, hi = stats.theilslopes(y, x)[2:]
    assert sn.slope(x, y)["low"] == pytest.approx(lo, abs=0.006) and sn.slope(x, y)["high"] == pytest.approx(hi, abs=0.006)
    # the 5 % and 1 % points of the statistic, published for independent values: Wijngaard, Klein Tank and Konnen (2003), Table III
    for n, five, one in ((50, 8.45, 11.38), (100, 9.15, 12.32)):
        t = sn._snht(rng.normal(size=(20000, n)), 1)[0]
        assert np.quantile(t, 0.95) == pytest.approx(five, abs=0.25) and np.quantile(t, 0.99) == pytest.approx(one, abs=0.45)
    # false alarms of the whole search on series that only wander: about the chance it states
    hits = sum(sn.changes(pd.Series(wander(np.random.default_rng(s), 100, 0.6), pd.date_range("2024", periods=100, freq="7D")), 0.0)["kind"] != "none" for s in range(200))
    assert hits <= 10
    assert sn.circ_median([350, 355, 5, 10, 0]) == pytest.approx(0.0, abs=1e-9) or sn.circ_median([350, 355, 5, 10, 0]) == pytest.approx(360.0)
    assert float(sn.equation_of_time_h(307)) == pytest.approx(16.4 / 60, abs=0.01) and float(sn.equation_of_time_h(42)) == pytest.approx(-14.2 / 60, abs=0.01)


def test_the_draft_is_refused_unsigned_and_mends_the_mean_once_signed(tmp_path):
    m = mast(change=lambda f: f.__setitem__("A", f["A"] * np.where(f.index >= after(200), 1.06, 1.0)))
    clean = mast()
    h = sn.health(m)
    f = tmp_path / "draft.csv"
    f.write_text(exclusions.draft(h["draft"]), encoding="utf-8")
    with pytest.raises(exclusions.ExclusionError, match="nobody has signed it"):
        exclusions.apply(f, m.ds, m.qc, m.sensors)
    truth = exclusions._means(clean.ds, clean.qc, clean.sensors)[80.0][0]
    draft = f.read_text(encoding="utf-8").splitlines()
    sign = lambda ln: ln.rstrip(",") + ",A. Engineer,"  # noqa: E731
    assert [ln[:4] for ln in draft[2:]] == ["2024", "# Or", "#202"]
    # as drafted: B stands in for A, but nothing stands in for B in its own shadow, so the mean ends a little low
    f.write_text("\n".join([draft[1], sign(draft[2]), draft[4]]) + "\n", encoding="utf-8")
    e = exclusions.apply(f, m.ds, m.qc, m.sensors).effect.set_index("height_m").loc[80.0]
    assert e["mean_without"] / truth - 1 > 0.02 and -0.012 < e["mean_with"] / truth - 1 < 0
    # the other way: the ratio before the step restored
    f.write_text("\n".join([draft[1], "#" + draft[2], sign(draft[4][1:])]) + "\n", encoding="utf-8")
    e = exclusions.apply(f, m.ds, m.qc, m.sensors).effect.set_index("height_m").loc[80.0]
    assert abs(e["mean_with"] / truth - 1) < 0.002


def test_boom_directions_are_read_or_refused():
    assert parse_booms("V1=0, V2 = 180°; V3=SW") == {"V1": 0.0, "V2": 180.0, "V3": 225.0} and parse_booms("") == {}
    with pytest.raises(ValueError, match="V1=0, V2=180"):
        parse_booms("V1 0")
