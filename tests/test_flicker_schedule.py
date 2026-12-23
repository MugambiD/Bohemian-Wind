"""Shadow flicker from several farms, windows that face one way, and the calendar of stops.
Run: python -m pytest tests/test_flicker_schedule.py -q"""
import csv
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain as tr, toolbox  # noqa: E402
from bohemian_wind.environment import flicker, flicker_plan as fp  # noqa: E402

quiet = lambda m: None  # noqa: E731
HUB, ROTOR = 120.0, 160.0
G = tr.from_function(lambda x, y: 1500.0 + 0 * x, 0.0, 36.6, half_km=3, res=50)
T = [{"id": f"T{i}", "x": 0.0, "y": 500.0 * i, "hub_m": HUB, "rotor_m": ROTOR} for i in range(3)]
HOMES = [{"name": "a", "x": -600.0, "y": 200.0}, {"name": "b", "x": 700.0, "y": 600.0}, {"name": "c", "x": -1200.0, "y": 900.0}, {"name": "far", "x": 0.0, "y": 2900.0}]


@pytest.fixture(scope="module")
def year():
    return fp.shadows(G, T, HOMES, 2027)


def test_one_farm_gives_the_minutes_of_the_present_calculation(year):
    ref = {r["name"]: r for r in flicker.at_receptors(G, T, HOMES, HUB, ROTOR, 2027)["receptors"]}
    for i, h in enumerate(HOMES):
        on = year.minutes(i)
        assert round(on.sum() / 60.0, 1) == ref[h["name"]]["hours_per_year"] and year.per_day(on).max(initial=0) == ref[h["name"]]["max_minutes_per_day"]
    ridge = tr.from_function(lambda x, y: 1500.0 + 90.0 * np.exp(-((x + 300.0) / 60.0) ** 2), 0.0, 36.6, half_km=3, res=20)
    ex = {"centres": np.arange(0, 360, 30.0), "freq": np.arange(1.0, 13.0), "run": 0.8, "sunshine": 0.6}
    days = range(20, 120)
    s = fp.shadows(ridge, T, HOMES[:2], 2027, hills=True, expected={**ex, "run": np.full((3, 12), 0.8)}, days=days)
    ref = {r["name"]: r for r in flicker.at_receptors(ridge, T, HOMES[:2], HUB, ROTOR, 2027, terrain_hides=True, expected=ex, days=days)["receptors"]}
    for i, n in enumerate("ab"):
        assert round(s.minutes(i).sum() / 60.0, 1) == ref[n]["hours_per_year"] and round(s.expected[i], 1) == ref[n]["expected_hours_per_year"]


def test_a_window_sees_only_what_is_in_front_of_it():
    days = range(60, 110)
    home = {"name": "w", "x": -600.0, "y": 0.0}                          # due west of the first turbine: the sun comes from the east
    hours = {f: fp.shadows(G, T[:1], [{**home, "facing": f}], 2027, days=days).minutes(0).sum() for f in (None, 90.0, 270.0, 0.0)}
    assert hours[None] == hours[90.0] > 0 and hours[270.0] == 0
    s = fp.shadows(G, T[:1], [{**home, "facing": 0.0}], 2027, days=days)       # a window to the north: only while the sun stands north of east
    sun_north = np.array([(np.datetime64("2027-03-20") <= d) for d in s.days])
    assert 0 < hours[0.0] < hours[None] and set(np.flatnonzero(s.per_day(s.minutes(0)) > 5)) <= set(np.flatnonzero(sun_north))
    high = fp.shadows(G, T[:1], [{**home, "eye_m": 8.0}], 2027, days=days).minutes(0).sum()
    assert high != hours[None]                                           # the height of the window counts


def test_how_far_a_blade_covers_a_fifth_of_the_sun():
    w = fp.STRIP_FOR_A_FIFTH
    assert 2 / math.pi * (w * math.sqrt(1 - w * w) + math.asin(w)) == pytest.approx(0.2, abs=1e-4)      # the area of a strip through a disc
    assert fp.blade_reach_m(2.0) == pytest.approx(2.0 / (w * math.radians(0.533))) and 1300 < fp.blade_reach_m(2.0) < 1400
    home = [{"name": "x", "x": -1000.0, "y": 0.0}]
    near, far = (fp.shadows(G, T[:1], home, 2027, days=range(70, 90), blade_width_m=b).minutes(0).sum() for b in (1.0, 2.0))
    assert near == 0 and far > 0                                         # 682 m and 1,363 m


def test_the_stops_bring_every_home_within_both_limits_and_waste_little(year):
    own = np.ones(3, bool)
    r = fp.stops(year, own, 30, 30)
    assert r["over_before"] == [True, True, True, False] and all(r["kept"])
    for i in range(4):
        left = year.minutes(i, r["stopped"])
        assert left.sum() <= 30 * 60 and year.per_day(left).max(initial=0) <= 30
    shaded = np.zeros_like(r["stopped"])
    for hits in year.hits:
        for j, idx in hits.items():
            shaded[j, idx] = True
    assert not (r["stopped"] & ~shaded).any()                            # no stop without a shadow on a home
    # nothing can be put back: every stop taken out alone would bring a home over a limit
    for j, b in [(j, b) for j in range(3) for b in fp._blocks(np.flatnonzero(r["stopped"][j]), year.day, year.t, 1)][::12]:
        less = r["stopped"].copy()
        less[j, b] = False
        assert any(year.minutes(i, less).sum() > 1800 or year.per_day(year.minutes(i, less)).max(initial=0) > 30 for i in range(4))
    # one home and one turbine: the stops are exactly what is over, day by day
    one = fp.shadows(G, T[:1], HOMES[:1], 2027)
    on = one.minutes(0)
    d = fp.stops(one, own[:1], 8760, 30)["stopped"][0]
    assert d.sum() == np.maximum(one.per_day(on) - 30, 0).sum()
    assert not fp.stops(year, own, 8760, 1440)["stopped"].any()


def test_a_neighbour_counts_and_cannot_be_stopped():
    farms = [T[0], {"id": "N", "x": 400.0, "y": 0.0, "hub_m": 90.0, "rotor_m": 100.0}]
    home = [{"name": "between", "x": -500.0, "y": 0.0}]
    s = fp.shadows(G, farms, home, 2027)
    own = np.array([True, False])
    both, theirs = s.minutes(0).sum(), s.minutes(0, None, only=~own).sum()
    assert 0 < theirs < both
    r = fp.stops(s, own, 0, 0)
    assert not r["kept"][0] and not r["stopped"][1].any() and s.minutes(0, r["stopped"]).sum() == theirs
    assert fp.stops(s, np.ones(2, bool), 0, 0)["kept"][0]


def test_the_calendar_and_its_clock(year):
    r = fp.stops(year, np.ones(3, bool), 30, 30)
    bare, wide = fp.calendar(year, r["stopped"]), fp.calendar(year, r["stopped"], guard_min=3)
    assert sum(q["minutes"] for q in bare) == r["stopped"].sum() and sum(q["minutes"] for q in wide) == r["stopped"].sum() + 6 * len(wide) - 0 * len(bare)
    q = bare[0]
    assert q["start"] - q["start_utc"] == np.timedelta64(2, "h")          # nobody gave the clock: the zone of 36.6 degrees east
    kenya = fp.shadows(G, T[:1], HOMES[:1], 2027, offset_h=3.0, days=range(0, 40))
    first = fp.calendar(kenya, fp.stops(kenya, np.ones(1, bool), 0, 0)["stopped"])[0]
    assert first["start"] - first["start_utc"] == np.timedelta64(3, "h")
    text = fp.ics(bare[:2], ["T,1", "T2", "T3"])
    lines = text.split("\r\n")
    assert lines[0] == "BEGIN:VCALENDAR" and text.count("BEGIN:VEVENT") == 2 and all(len(x.encode()) <= 75 for x in lines) and "SUMMARY:T\\,1: stop" in text
    assert f"DTSTART:{str(q['start_utc']).replace('-', '').replace(':', '')}Z" in lines


def test_summer_time_and_an_unknown_zone():
    import zoneinfo
    try:
        zoneinfo.ZoneInfo("Europe/Berlin")
    except zoneinfo.ZoneInfoNotFoundError:
        pytest.skip("no time zone data on this computer")
    t = np.array(["2027-01-15T12:00", "2027-07-15T12:00"], dtype="datetime64[s]")
    assert [str(x)[11:16] for x in fp.local_clock(t, 0, "Europe/Berlin")] == ["13:00", "14:00"]


def test_a_zone_that_does_not_exist_is_refused():
    with pytest.raises(ValueError, match="not known"):
        fp.local_clock(np.array(["2027-01-15T12:00"], dtype="datetime64[s]"), 0, "Nowhere/Atall")


def test_the_tool(tmp_path):
    r = toolbox.run("flicker_schedule", {}, out=tmp_path / "o", example=True, log=quiet)
    d, res = r["result"]["data"], r["result"]
    by = {h["name"]: h for h in d["homes"]}
    assert d["over_limit"] == 3 and d["over_with_the_stops"] == 1 and not by["Home A"]["kept"] and by["Home A"]["after_hours"] == pytest.approx(by["Home A"]["neighbours_hours"])
    assert by["Home B"]["after_hours"] <= 30 and by["Home B"]["after_max_minutes"] <= 30 and by["Home D"]["turbines"] == ["N01"]       # its window looks west
    assert all(0 < h["expected_hours"] < h["hours_per_year"] for h in d["homes"])
    rows = list(csv.DictReader(open(tmp_path / "o" / "stop_calendar.csv", encoding="utf-8")))
    assert len(rows) == d["stops"] and sum(int(x["minutes"]) for x in rows) / 60 == pytest.approx(d["stop_hours"]) and {x["turbine"] for x in rows} <= {"T01", "T02", "T03"}
    assert d["energy_mwh"] == pytest.approx(d["stop_hours"] * 1.5) and d["stop_hours_with_a_light_sensor"] == pytest.approx(0.65 * d["stop_hours"])
    assert all((tmp_path / "o" / f["file"]).is_file() for f in res["files"]) and len(res["files"]) == 5
    assert "zone of the site's longitude" not in " ".join(res["cautions"])
    base = {k: v for k, v in r["inputs"].items() if k in ("turbines", "homes")}
    r2 = toolbox.run("flicker_schedule", {**base, "terrain": "flat", "map": False, "year": 2027}, out=tmp_path / "o2", log=quiet)["result"]
    assert "may not be the clock of the country" in " ".join(r2["cautions"]) and r2["data"]["over_with_the_stops"] == 0
    with pytest.raises(toolbox.ToolError, match="0 to 1"):
        toolbox.run("flicker_schedule", {**base, "terrain": "flat", "sunshine": "65"}, out=tmp_path / "o3", log=quiet)
