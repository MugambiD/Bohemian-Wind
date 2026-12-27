"""A vane that has failed is left out for the whole spell, also when single records are missing from it, and a good vane in
a steady wind is not. Seen on a public mast: 26 days at 6 degrees, with three records in ten missing."""
import numpy as np
import pandas as pd

from bohemian_wind.loggers.toa5_mast import still_spells
from bohemian_wind.points import Sensor
from bohemian_wind.qc import FLAG_ORDER

DAYS = 20


def mast(vane, speed=None):
    t = pd.date_range("2019-06-01", periods=len(vane), freq="10min")
    v = np.full(len(t), 6.0) if speed is None else speed
    data = pd.DataFrame({"a": v, "b": v * 1.02, "d": vane}, index=t)
    s = [Sensor(channel=k, kind=kind, ch_type="", height=h, bearing="", units=u, cols={"Avg": c}, name=name)
         for k, (kind, h, u, c, name) in enumerate((("wind_speed", 60.0, "m/s", "a", "V60"), ("wind_speed", 80.0, "m/s", "b", "V80"),
                                                    ("wind_direction", 78.0, "deg", "d", "D78")), 1)]
    q = {"flags": {x.label: {k: pd.Series(False, index=t) for k in FLAG_ORDER} for x in s}, "valid": {}}
    for x in s:
        q["flags"][x.label]["missing"] = data[x.avg_col].isna()
    return data, s, q


def wind_from(rng, n):
    """A direction that wanders as wind does: some degrees from record to record."""
    return (240.0 + np.cumsum(rng.normal(0.0, 4.0, n)) * 0.6) % 360.0


def creeping(missing, seed=1, at=6.0):
    rng = np.random.default_rng(seed)
    d = wind_from(rng, 144 * DAYS)
    a, b = 144 * 5, 144 * 12
    d[a:b] = (at + np.cumsum(rng.normal(0.0, 0.01, b - a)) * 0.2) % 360.0
    d[rng.random(len(d)) < missing] = np.nan
    return d, a, b


def test_the_whole_spell_goes_also_with_one_record_in_four_missing():
    for missing in (0.0, 0.05, 0.25):
        for at in (6.0, 0.0):                         # at north the reading jumps between 0 and 360
            d, a, b = creeping(missing, at=at)
            data, s, q = mast(d)
            still_spells(data, s, q)
            there = data["d"].notna().to_numpy()
            out = ~q["valid"]["D78"].to_numpy()
            assert out[a:b][there[a:b]].mean() >= 0.99, (missing, at)
            good = np.r_[out[:a - 1][there[:a - 1]], out[b + 1:][there[b + 1:]]]
            assert not good.any(), (missing, at)


def test_a_calm_night_and_a_steady_wind_are_no_fault():
    rng = np.random.default_rng(2)
    n = 144 * DAYS
    d = wind_from(rng, n)
    v = np.full(n, 6.0)
    d[1000:1060], v[1000:1060] = 100.0, 0.4           # ten hours of calm: the vane rests
    d[2000:2060] = 95.0 + rng.normal(0.0, 1.2, 60)    # ten hours of a very steady trade wind
    d[rng.random(n) < 0.1] = np.nan
    data, s, q = mast(d, v)
    still_spells(data, s, q)
    assert not q["flags"]["D78"]["stuck"].any()


def test_a_gap_of_weeks_does_not_make_a_good_vane_still():
    rng = np.random.default_rng(3)
    d = wind_from(rng, 144 * DAYS)
    d[500:2000] = np.nan
    data, s, q = mast(d)
    still_spells(data, s, q)
    assert not q["flags"]["D78"]["stuck"].any()
