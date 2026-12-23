"""The line limit that follows the weather, and wind, sun and a battery behind one connection: hours worked by hand, balances that
close, and files that are refused.
Run: python -m pytest tests/test_line_rating_and_hybrid.py -q"""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.electrical import evacuation as ev  # noqa: E402
from bohemian_wind.electrical import export as ex  # noqa: E402
from bohemian_wind.electrical import rating  # noqa: E402

quiet = lambda m: None  # noqa: E731
H = 8760


def column(path, **cols):
    names = list(cols)
    path.write_text(",".join(names) + "\n" + "".join(",".join(f"{v:.4f}" for v in row) + "\n" for row in zip(*cols.values())), encoding="utf-8")
    return str(path)


def test_the_limit_hour_by_hour():
    o = ev.out([10.0, 50.0, 80.0, 0.0], [40.0, 40.0, 60.0, 5.0])
    assert o["sent"].tolist() == [10.0, 40.0, 60.0, 0.0] and o["held_mwh"] == 30.0 and o["hours"] == 2 and o["sent_mwh"] == 110.0
    assert ev.at_line(10.0, 100.0, 10.0, 0.2) == pytest.approx(10 * 0.1 ** 0.2)
    c = ex.acsr(240)
    # sqrt(3) x kV x A x circuits, with the current of the heat balance
    amps = float(rating.ampacity(75.0, 30.0, 2.0, c.diameter_mm, c.r20 * (1 + 0.00403 * 55)))
    assert float(ev.mva(c, 132.0, 2, 30.0, 2.0)) == pytest.approx(np.sqrt(3) * 132 * amps * 2 / 1000)
    # the fixed rating of the weather tool is that of the connection tool
    assert float(ev.mva(c, 132.0, 1, 40.0, 0.6)) == pytest.approx(ex.limits(ex.overhead(c, 5.3), 10.0, 132.0)["thermal_mva"])


def test_the_weather_tool_on_two_kinds_of_hour(tmp_path):
    # odd hours windy and cool, even hours still and hot: the farm runs in the windy ones and a little in the still ones
    windy = np.arange(H) % 2 == 1
    g = column(tmp_path / "g.csv", net_mw=np.where(windy, 90.0, 50.0))
    w = column(tmp_path / "w.csv", air_c=np.where(windy, 20.0, 45.0), wind_ms=np.where(windy, 6.0, 0.0))
    r = toolbox.run("line_rating", {"generation": g, "weather": w, "voltage_kv": 66, "aluminium_mm2": 240, "power_factor": 1.0}, out=tmp_path / "o", log=quiet)["result"]
    d, c = r["data"], ex.acsr(240)
    fixed, good, bad = float(ev.mva(c, 66.0, 1, 40.0, 0.6)), float(ev.mva(c, 66.0, 1, 20.0, 6.0, angle_deg=20.0)), float(ev.mva(c, 66.0, 1, 45.0, 0.0))
    assert bad < 50 < fixed < 90 < good and d["fixed_mw"] == pytest.approx(fixed)
    assert d["cases"]["Fixed rating"]["held_mwh"] == pytest.approx(4380 * (90 - fixed)) and d["cases"]["Fixed rating"]["hours"] == 4380
    assert d["cases"]["Rating that follows the weather"]["held_mwh"] == pytest.approx(4380 * (50 - bad))      # the weather takes as well as gives
    assert d["hours_below_fixed"] == 4380 and any("works both ways" in q for q in r["cautions"]) and any("1,000 W/m² in every hour" in q for q in r["notes"])
    # a ceiling from the equipment holds in both
    e = toolbox.run("line_rating", {"generation": g, "weather": w, "voltage_kv": 66, "power_factor": 1.0, "equipment_mw": 45}, out=tmp_path / "e", log=quiet)["result"]["data"]["cases"]
    assert e["Fixed rating"]["held_mwh"] == pytest.approx(4380 * (45 + 5)) and e["Rating that follows the weather"]["held_mwh"] >= e["Fixed rating"]["held_mwh"]
    rows = list(csv.DictReader(open(tmp_path / "o" / "hourly_limits.csv", encoding="utf-8")))
    assert len(rows) == H and float(rows[1]["weather_limit_mw"]) == pytest.approx(good, abs=0.01)


def test_weather_files_that_are_refused(tmp_path):
    g = column(tmp_path / "g.csv", net_mw=np.full(H, 10.0))
    for name, cols, say in (("short", {"air_c": np.ones(100), "wind_ms": np.ones(100)}, "100 hours"), ("noair", {"wind_ms": np.ones(H)}, "air_c"), ("nowind", {"air_c": np.ones(H)}, "wind_ms"),
                            ("hot", {"air_c": np.full(H, 300.0), "wind_ms": np.ones(H)}, "cannot be right")):
        with pytest.raises(toolbox.ToolError, match=say):
            toolbox.run("line_rating", {"generation": g, "weather": column(tmp_path / f"{name}.csv", **cols), "voltage_kv": 66}, out=tmp_path / "x", log=quiet)
    cold = column(tmp_path / "cold.csv", air_c=np.full(H, -10.0), wind_ms=np.ones(H))                          # frost is no fault
    assert toolbox.run("line_rating", {"generation": g, "weather": cold, "voltage_kv": 66}, out=tmp_path / "c", log=quiet)["result"]["data"]["hours_below_fixed"] == 0
    with pytest.raises(toolbox.ToolError, match="both the resistance and the diameter"):
        toolbox.run("line_rating", {"generation": g, "weather": cold, "voltage_kv": 66, "diameter_mm": 20}, out=tmp_path / "x", log=quiet)


def test_a_day_of_wind_and_sun_by_hand(tmp_path):
    # wind 40 MW all day, sun 30 MW from 10 to 14 h, connection 50 MW: 4 x 20 = 80 MWh a day held back, 3 parts in 7 of it sun
    day = np.arange(H) % 24
    w = column(tmp_path / "w.csv", net_mw=np.full(H, 40.0))
    s = column(tmp_path / "s.csv", net_mw=np.where((day >= 10) & (day < 14), 30.0, 0.0))
    r = toolbox.run("hybrid_connection", {"wind": w, "solar": s, "connection_mw": 50, "power_mw": 20, "energy_mwh": 100, "round_trip_pct": 81}, out=tmp_path / "o", log=quiet)["result"]
    c = r["data"]["cases"]
    assert c["Both"]["held_back_mwh"] == pytest.approx(365 * 80) and c["Wind alone"]["held_back_mwh"] == 0 and c["Both"]["sent_mwh"] == pytest.approx(365 * (20 * 40 + 4 * 50))
    assert r["data"]["held_back_sun_mwh"] == pytest.approx(365 * 80 * 30 / 70)
    # the battery takes all 80 MWh, holds 72 and gives back 64.8 at 10 MW in the hours after
    b = c["Both with the battery"]
    assert b["held_back_mwh"] == pytest.approx(0.0) and b["from_battery_mwh"] == pytest.approx(365 * 64.8, rel=1e-6) and b["battery_loss_mwh"] == pytest.approx(365 * 15.2, rel=1e-6)
    assert r["data"]["off_mwh"] < 1e-6 and r["data"]["correlation"] is None
    # the sun's file on another clock: moved, and said when it then shines at midnight
    m = toolbox.run("hybrid_connection", {"wind": w, "solar": s, "connection_mw": 50, "wind_utc_offset_h": 13}, out=tmp_path / "m", log=quiet)["result"]
    assert any("midnight" in q for q in m["cautions"]) and "Both with the battery" not in m["data"]["cases"]
    with pytest.raises(toolbox.ToolError, match="both the power and the energy"):
        toolbox.run("hybrid_connection", {"wind": w, "solar": s, "connection_mw": 50, "power_mw": 5}, out=tmp_path / "x", log=quiet)


def test_the_examples_balance_and_run_offline(tmp_path):
    h = toolbox.run("hybrid_connection", {}, out=tmp_path / "h", example=True, log=quiet)["result"]
    c = h["data"]["cases"]
    for k in c.values():
        assert k["made_mwh"] == pytest.approx(k["sent_mwh"] + k["held_back_mwh"] + k["battery_loss_mwh"] + k["left_in_battery_mwh"], abs=1e-5)
    assert c["Both"]["held_back_mwh"] > c["Both with the battery"]["held_back_mwh"] and c["Both"]["connection_used_pct"] > c["Wind alone"]["connection_used_pct"]
    rows = list(csv.DictReader(open(tmp_path / "h" / "hybrid_hourly.csv", encoding="utf-8")))
    assert max(float(q["sent_directly_mw"]) + float(q["out_of_battery_mw"]) for q in rows) <= 60.002
    r = toolbox.run("line_rating", {}, out=tmp_path / "r", example=True, log=quiet)["result"]["data"]
    for k in r["cases"].values():
        assert k["sent_mwh"] + k["held_mwh"] == pytest.approx(r["generation_mwh"])
