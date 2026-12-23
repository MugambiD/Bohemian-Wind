"""Stops for wildlife: the sun, the night over midnight, the conditions and what they take.
Run: python -m pytest tests/test_wildlife_stops.py -q"""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.environment import wildlife as wl  # noqa: E402

quiet = lambda m: None  # noqa: E731
# sunrise and sunset in UTC from the NREL Solar Position Algorithm, worked out once with pvlib
SPA = [(0, 36.8, "2027-03-20T03:37:05", "2027-03-20T15:43:36"), (-15, 30, "2027-06-21T04:24:35", "2027-06-21T15:38:54"), (52, 5, "2027-12-21T07:45:36", "2027-12-21T15:30:13"),
       (52, 5, "2027-06-21T03:19:43", "2027-06-21T20:03:48"), (-34, 18.5, "2027-01-05T03:41:12", "2027-01-05T18:01:05"), (65, 25, "2027-05-15T00:56:38", "2027-05-15T19:38:49")]


def test_sunrise_and_sunset_against_the_nrel_algorithm():
    for lat, lon, up, down in SPA:
        a, b = wl.sun_times(np.array([up[:10]], dtype="datetime64[D]"), lat, lon, round(lon / 15.0))
        assert abs((a[0] - np.datetime64(up)).astype(int)) <= 45 and abs((b[0] - np.datetime64(down)).astype(int)) <= 45, (lat, a, b)
    a, b = wl.sun_times(np.array(["2027-06-21"], dtype="datetime64[D]"), 75.0, 20.0, 1.0)
    assert np.isnat(a[0]) and np.isnat(b[0])                             # the sun does not set


def hours_of(day0, n, offset=3.0):
    return np.datetime64(day0, "s") - np.timedelta64(int(offset * 3600), "s") + np.arange(n) * np.timedelta64(3600, "s")


def test_a_night_by_the_clock_and_by_the_sun():
    t = hours_of("2027-04-29", 24 * 4)
    s, _ = wl.share(wl.rule("n", "4", "18:30", "05:15"), t, 1.0, 0.0, 36.8, 3.0)
    day = s.reshape(4, 24)
    # April nights only: the night of 28 April reaches into the 29th, that of 30 April into 1 May, and no night begins in May
    assert np.allclose(day[0, :6], [1, 1, 1, 1, 1, 0.25]) and day[0, 18] == 0.5 and day[0, 6:18].sum() == 0 and day[2, :6].sum() == 5.25 and day[2, 6:].sum() == 0 and day[3].sum() == 0
    s, _ = wl.share(wl.rule("n", "", "sunset-0.5", "sunrise+1"), t, 1.0, 0.0, 36.8, 3.0)
    rise, sets = wl.sun_times(np.array(["2027-04-29", "2027-04-30"], dtype="datetime64[D]"), 0.0, 36.8, 3.0)
    want = (rise[1] - sets[0]).astype(float) / 3600 + 1.5
    noon = s[12:36]                                                      # one whole night, noon to noon
    assert noon.sum() == pytest.approx(want, abs=0.09) and 13.2 < want < 13.5
    fine, _ = wl.share(wl.rule("n", "", "sunset-0.5", "sunrise+1"), t[0] + np.arange(24 * 24) * np.timedelta64(600, "s"), 1 / 6, 0.0, 36.8, 3.0)
    assert fine.sum() / 6 == pytest.approx(s.sum(), abs=0.1)             # ten-minute records say the same


def test_the_conditions_and_what_is_not_known():
    t = hours_of("2027-01-10", 6)
    ws, temp, rain = np.array([4.0, 6.0, 5.0, np.nan, 3.0, 3.0]), np.array([15.0, 15, 15, 15, 9.0, np.nan]), np.array([0, 0, 0, 0, 0, 2.0])
    r = wl.rule("r", "", "", "", 5.0, 10.0, 0.5, 50)
    s, blind = wl.share(r, t, 1.0, 0.0, 36.8, 3.0, ws, temp, rain)
    assert s.tolist() == [0.5, 0, 0, 0.5, 0, 0] and blind.tolist() == [False, False, False, True, False, False]     # 5.0 is not below 5; an unknown wind counts as low; it rains in the last hour
    assert wl.share(r, t, 1.0, 0.0, 36.8, 3.0, ws, temp, None)[0][5] == 0.5        # no rain in the file: the turbine stands
    with pytest.raises(wl.RuleError, match="needs the wind speed"):
        wl.share(r, t, 1.0, 0.0, 36.8, 3.0, None, temp, rain)
    assert wl.together([np.array([0.4, 0.0, 1.0]), np.array([1.0, 0.0, 0.4])]).tolist() == [1.0, 0.0, 1.0]


def test_rules_that_make_no_sense_are_refused(tmp_path):
    for kw, says in (({}, "no condition at all"), ({"start": "sunset"}, "without an end"), ({"start": "dusk", "end": "sunrise"}, "not understood"), ({"months_": "0-3"}, "not understood"), ({"wind_below": "low"}, "not a number"),
                     ({"start": "sunset-9", "end": "sunrise"}, "more than six hours"), ({"start": "24:30", "end": "6"}, "not understood")):
        with pytest.raises(wl.RuleError, match=says):
            wl.rule("x", **kw)
    assert wl.months("11-2") == (1, 2, 11, 12) and wl.months("3;5") == (3, 5) and wl.moment("sunrise + 1 h") == ("sunrise", 1.0) and wl.moment("6") == ("clock", 6.0)
    f = tmp_path / "r.csv"
    f.write_text("name,months,species\nx,4,bats\n", encoding="utf-8")
    with pytest.raises(wl.RuleError, match="does not know"):
        wl.read_rules(f)


def test_the_orders_by_clock_hour_hold_every_minute_of_the_rule():
    r = wl.rule("n", "3-5", "sunset-0.5", "sunrise", 6.0)
    orders = wl.clock_orders(r, -5.0, 35.0, 3.0, 2027)
    assert [o["months"] for o in orders] == ["3", "4", "5"] and orders[0]["ws_to"] == "6" and orders[0]["kind"] == "wildlife" and orders[0]["hours"] == "18-7"
    t = hours_of("2027-04-02", 24 * 25)
    on, _ = wl.share(r, t, 1.0, -5.0, 35.0, 3.0, ws=np.full(24 * 25, 3.0))
    a, b = map(int, orders[1]["hours"].split("-"))
    hour = np.arange(24 * 25) % 24
    assert ((hour >= a) | (hour < b))[on > 0].all()


def test_the_tool_by_hand_and_its_example(tmp_path):
    f = tmp_path / "g.csv"
    f.write_text("time,net_mw,wind_speed\n" + "".join(f"2027-01-{1 + i // 24:02d} {i % 24:02d}:00,10,{4 if i % 2 else 8}\n" for i in range(240)), encoding="utf-8")
    base = {"generation": str(f), "latitude": 0.0, "longitude": 36.8, "utc_offset_h": 3.0}
    d = toolbox.run("wildlife_stops", {**base, "start": "20:00", "end": "04:00", "wind_below": 5}, out=tmp_path / "o", log=quiet)["result"]
    # ten nights of eight hours, every second hour with low wind: 40 of 240 hours
    assert d["data"]["lost_pct"] == pytest.approx(100 * 40 / 240) and d["data"]["rules"][0]["lost_mwh"] == pytest.approx(400) and "not a year" in " ".join(d["cautions"])
    rows = list(csv.DictReader(open(tmp_path / "o" / "stops_by_record.csv", encoding="utf-8")))
    assert len(rows) == 240 and sum(float(x["lost_mw"]) for x in rows) == pytest.approx(400) and all(float(x["output_left_mw"]) + float(x["lost_mw"]) == pytest.approx(10) for x in rows)
    r = toolbox.run("wildlife_stops", {}, out=tmp_path / "e", example=True, log=quiet)["result"]
    alone = [x["lost_mwh"] for x in r["data"]["rules"]]
    total = r["data"]["lost_mwh_a_year"] * 8760 / 8766
    assert max(alone) <= total + 1e-6 <= sum(alone) + 1e-6 and 0 < r["data"]["lost_pct"] < 5
    assert "for an ecologist" in " ".join(r["notes"]) and all((tmp_path / "e" / x["file"]).is_file() for x in r["files"])
    with pytest.raises(toolbox.ToolError, match="no column named"):
        f.write_text("time,wind\n2027-01-01,3\n", encoding="utf-8")
        toolbox.run("wildlife_stops", base, out=tmp_path / "x", log=quiet)
