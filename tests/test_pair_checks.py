"""The checks on twin cups and on two vanes: each planted fault is found on its own sensor, a healthy mast stays quiet,
nothing later in a record changes an earlier alert, and the tool changes nothing. Every mast here is invented.
Run: python -m pytest tests/test_pair_checks.py -q"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import models, modules, toolbox  # noqa: E402
from bohemian_wind.ai import comparison as cmp  # noqa: E402
from bohemian_wind.ai import masts  # noqa: E402
from bohemian_wind.ai import pair_checks as pc  # noqa: E402


@pytest.fixture(scope="module")
def mast():
    clean, h, dirs = pc.invented_mast(301)
    return clean, h, dirs, *pc.plant(clean, dirs, 301)


def said(frame, a, b):
    return [c for c in frame.columns if frame[c].to_numpy()[a:b].any()]


def test_twins_are_cups_at_one_height():
    assert pc.twins({"a": 80.0, "b": 80.5, "c": 60.0, "d": 40.0}) == [("b", "a")]            # the higher first
    assert pc.twins({"a": 80.0, "b": 78.5}) == []


def test_each_planted_fault_is_found_on_its_own_sensor_and_a_healthy_mast_stays_quiet(mast):
    clean, h, dirs, df, turned, events = mast
    drop, level = pc.drops(df, h), pc.level(df, h, pc.one_direction(turned))
    v = pc.vanes(turned, df.iloc[:, 0])
    kind = {e["kind"].split(":")[0].split(" by ")[0].split(" for ")[0]: e for e in events}
    e = kind["comes and goes"]
    assert said(drop, e["a"], e["b"]) == [e["sensor"]]
    e = kind["dragging"]
    assert said(level, e["a"], e["b"]) == [e["sensor"]] and not said(drop, e["a"], e["b"])
    first = np.flatnonzero(level[e["sensor"]].to_numpy()[e["a"]:e["b"]])[0]
    assert first <= 144                                                       # within a day
    e = kind["dead"]
    assert e["sensor"] in said(drop, e["a"], e["b"])
    e = kind["vane turned"]
    assert said(v["vane turned"], e["a"] + pc.WINDOW, e["b"]) == list(turned.columns)          # which of the two cannot be told
    e = kind["vane stands still"]
    assert said(v["vane still"], e["a"], e["b"]) == [e["sensor"]]
    quiet = [pc.drops(clean, h), pc.level(clean, h, pc.one_direction(dirs)), *pc.vanes(dirs, clean.iloc[:, 0]).values()]
    assert sum(int(q.to_numpy().sum()) for q in quiet) == 0


def test_what_comes_later_changes_no_earlier_alert(mast):
    _, h, _, df, dirs, _ = mast
    cut = 11000
    wd = pc.one_direction(dirs)
    whole = [pc.drops(df, h), pc.level(df, h, wd), pc.vanes(dirs, df.iloc[:, 0])["vane turned"], pc.vanes(dirs, df.iloc[:, 0])["vane still"]]
    d2, r2, w2 = df.copy(), dirs.copy(), wd.copy()
    d2.iloc[cut:], r2.iloc[cut:], w2.iloc[cut:] = 1.0, 10.0, 10.0              # another future
    other = [pc.drops(d2, h), pc.level(d2, h, w2), pc.vanes(r2, d2.iloc[:, 0])["vane turned"], pc.vanes(r2, d2.iloc[:, 0])["vane still"]]
    for a, b in zip(whole, other):
        assert np.array_equal(a.iloc[:cut].to_numpy(), b.iloc[:cut].to_numpy())


def test_the_wake_of_the_mast_is_part_of_what_is_usual():
    clean, h, dirs = pc.invented_mast(302)
    a = [c for c in clean.columns if c.startswith("100")][0]
    wd = dirs["vane high"].to_numpy()
    shade = np.abs((wd - 90.0 + 180) % 360 - 180) < 12
    assert shade.mean() > 0.03
    q = clean.copy()
    q[a] = np.round(np.where(shade, q[a] * 0.85, q[a]), 2)
    with_wd = pc.level(q, h, pc.one_direction(dirs)).to_numpy().sum()
    assert with_wd == 0


def test_one_direction_fills_a_vane_from_the_other_turned_to_fit():
    _, _, dirs = pc.invented_mast(303)
    q = dirs.copy()
    q["vane low"] = (q["vane low"] + 90.0) % 360.0
    q.iloc[2000:2500, 0], q.iloc[6000:8000, 1] = np.nan, np.nan               # the first has more records: the other is turned to it
    got = pc.one_direction(q)
    off = (got.iloc[2000:2500] - dirs["vane high"].iloc[2000:2500] + 180) % 360 - 180
    assert got.notna().all() and abs(off.median()) < 1.0
    assert pc.one_direction(None) is None and pc.one_direction(pd.DataFrame(index=dirs.index)) is None


def test_sensors_that_go_silent_at_once_are_named_together():
    clean, _, _ = pc.invented_mast(304, 30)
    q = clean.copy()
    q.iloc[100:130, [0, 2]] = np.nan
    q.iloc[500:520] = np.nan                                                  # the whole logger: not this
    q.iloc[700:730, 1] = np.nan                                               # one sensor alone: not this
    got = pc.lost_together(q)
    assert len(got) == 1 and got[0]["records"] == 30 and got[0]["sensors"] == [q.columns[0], q.columns[2]]


def test_beside_todays_checks_with_labels_and_a_held_back_mast_stays_shut(tmp_path):
    rows = []
    for i, name in enumerate(("one", "two", "kept")):
        clean, h, dirs = pc.invented_mast(310 + i)
        df, turned, events = pc.plant(clean, dirs, 310 + i)
        masts.write(df, {"heights": h, "from": str(df.index[0]), "to": str(df.index[-1])}, tmp_path / "masts" / name, turned)
        for e in events[:3]:
            rows.append([name, e["sensor"], df.index[e["a"]], df.index[e["b"] - 1], "dragging" if "dragging" in e["kind"] else "dead" if "dead" in e["kind"] else "comes and goes", "candidate", "", "", "planted", ""])
    with open(tmp_path / "labels.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow("mast sensor start end kind status confirmed_by confirmed_on source note".split())
        w.writerows(rows)
    res = pc.run(tmp_path / "masts", tmp_path / "labels.csv", tmp_path / "out", ("confirmed", "candidate"), {"one": "development", "two": "development", "kept": "held back"}, log=lambda s: None)
    assert res["held_back_not_opened"] == ["kept"] and res["summary"]["masts"] == 2 and res["summary"]["events"] == 6
    arms = res["summary"]["arms"]
    assert arms[pc.TODAY]["caught"] == 2 and arms[pc.WITH]["caught"] == 6 and arms["drop"]["caught"] >= 4
    assert res["with_both"]["verdict"] == "not enough evidence" and not res["with_both"]["lost"]                 # no person confirmed a label
    text = (tmp_path / "out" / "pair_checks.md").read_text(encoding="utf-8")
    assert "Never for financing decisions" in text and "is not a healthy one" in text


def test_directions_travel_with_a_prepared_mast_and_a_changed_file_is_refused(tmp_path):
    clean, h, dirs = pc.invented_mast(320, 20)
    a = masts.write(clean, {"heights": h}, tmp_path / "m", dirs)
    b = masts.write(clean, {"heights": h}, tmp_path / "n")
    assert a["records_sha256"] == b["records_sha256"] and masts.read_directions(tmp_path / "n") is None
    assert masts.read_directions(tmp_path / "m").equals(dirs.astype(float)) or np.allclose(masts.read_directions(tmp_path / "m"), dirs, equal_nan=True)
    (tmp_path / "m" / "directions.csv.gz").write_bytes((tmp_path / "n" / "records.csv.gz").read_bytes())
    with pytest.raises(ValueError, match="is not the file"):
        masts.read_directions(tmp_path / "m")


@pytest.fixture(scope="module")
def tool(tmp_path_factory):
    out = tmp_path_factory.mktemp("instrument watch")
    return toolbox.run("instrument_watch", {}, out=out, log=lambda s: None, example=True), out


def test_the_tool_lists_what_a_daily_check_would_have_said(tool):
    r, out = tool[0]["result"], tool[1]
    rows = r["tables"][0]["rows"]
    assert r["data"]["alerts"] == len(rows) == 4 and "Nothing was changed" in r["headline"]
    assert [x[1] for x in rows] == ["V1 WS 80 m", "V2 WS 80 m", "D1 WD 78 m", "D2 WD 58 m"]
    assert "a quarter or less of its twin" in rows[0][2] and "low against its twin" in rows[1][2] and "angle between the two vanes" in rows[2][2]
    with open(out / "alerts.csv", encoding="utf-8-sig", newline="") as fh:
        assert len(list(csv.reader(fh))) == 1 + sum(r["data"]["by_check"].values())
    assert models.get("ai", "pair_checks").label == "Experimental" and modules.of("tool:instrument_watch") == "measurement"
    json.dumps(r["data"], default=str)


def test_a_mast_without_twins_says_that_the_newest_checks_could_not_run(tmp_path):
    from bohemian_wind import demo
    df = demo.mast_frame(pd.Timestamp(2026, 1, 1), pd.Timestamp(2026, 3, 1))
    demo.write_toa5(df.drop(columns=[c for c in df.columns if c.startswith(("V2_", "D2_"))]), tmp_path / "m")
    r = toolbox.run("instrument_watch", {"data": str(tmp_path / "m")}, out=tmp_path / "o", log=lambda s: None)["result"]
    assert r["data"]["twins"] == [] and "No two cups stand at one height" in r["cautions"][0]
    assert [x[3] for x in r["tables"][1]["rows"]] == ["yes", "yes", "yes", "yes", "no: it needs two cups at one height", "no: it needs two cups at one height", "no: it needs two vanes", "no: it needs two vanes"]


def test_the_limits_are_those_of_the_page():
    text = (Path(__file__).resolve().parents[1] / "docs" / "methods" / "instrument-watch.md").read_text(encoding="utf-8")
    assert (pc.DROP, pc.DROP_WIND, pc.LEVEL, pc.SCATTER, pc.WINDOW, pc.TURN) == (0.25, 3.0, 0.06, 10.0, 48, 20.0) and cmp.SHEAR[cmp.JUDGED] == (-1.5, 2.5)
    for part in ("a quarter or less", "3 m/s or more", "6 % or more", "ten times", "eight hours", "20 degrees or more", "-1.5 to 2.5"):
        assert part in text
