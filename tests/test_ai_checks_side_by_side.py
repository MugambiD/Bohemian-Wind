"""The comparison of the instrument checks on measured masts: only the past is used, every alert is matched by the rule
that was set before the test, a verdict needs a person's labels and enough of them, and a held-back mast stays shut.
Every mast here is invented. Run: python -m pytest tests/test_ai_checks_side_by_side.py -q"""
import csv
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind.ai import comparison as cmp  # noqa: E402
from bohemian_wind.ai import diagnostics as dg  # noqa: E402
from bohemian_wind.ai import labels, masts  # noqa: E402

SENSORS = {"v80": ("a80T", 80), "v80V": ("a80V", 80), "v60": ("a60", 60), "v40": ("a40", 40)}


def invented(days=60, seed=11):
    base = dg.invented_mast(seed, days)
    out = pd.DataFrame({"a80T": base["ws_80m"], "a80V": (base["ws_80m"] * 0.997).round(2), "a60": base["ws_60m"], "a40": base["ws_40m"]})
    out.index = pd.date_range("2018-01-01", periods=len(out), freq="10min")
    return out


def publish(folder: Path, name: str, raw: pd.DataFrame, checked: pd.DataFrame, remarks=None):
    """The three published files of one mast: daily logger files in an archive, a checked file, a header sheet."""
    folder.mkdir(parents=True, exist_ok=True)
    stem = f"wind-measurements_{name}_wb-esmap"
    back = {v[0]: k for k, v in SENSORS.items()}
    with zipfile.ZipFile(folder / f"{stem}_raw.zip", "w") as z:
        for day, d in raw.groupby(raw.index.date):
            t = pd.DataFrame({"Date/time": d.index.strftime("%Y-%m-%d %H:%M:%S")})
            for c in d.columns:
                t[f"{back[c]};wind_speed;Avg"] = [f"{x:.4f}" if np.isfinite(x) else "" for x in d[c]]
                t[f"{back[c]};wind_speed;StdDev"] = "0.5000"
            z.writestr(f"D1_{day:%Y%m%d}_0000.csv", t.to_csv(index=False))
    q = pd.DataFrame({"time": checked.index.strftime("%Y-%m-%d %H:%M")})
    for c in checked.columns:
        q[f"{c}_wind_speed_mean"] = checked[c].to_numpy()
    q["Comments"] = remarks if remarks is not None else ""
    q.to_csv(folder / f"{stem}_qc.csv", index=False, na_rep="nan")
    lines = ["LOCATION", f"Site Name : {name}", "", "SENSOR SUMMARY", "Sensor manufacturer;Height;Orientation;Sensor Type;Model;Start Date;End Date;Serial Number;Slope;Offset"]
    lines += [f"Maker;{h}m;20°;anemometer;Cup;20180101;-;{i};1;0" for i, (_, h) in enumerate(SENSORS.values())]
    (folder / f"{stem}_header.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_the_learned_check_run_day_by_day_never_looks_ahead_and_finds_what_it_found_with_hindsight():
    clean = dg.invented_mast(21, 120)
    bad, events = dg.plant(clean, 21)
    whole = cmp.learned_from_the_past(bad)
    cut = 11000
    assert np.array_equal(whole.iloc[:cut - 6].to_numpy(), cmp.learned_from_the_past(bad.iloc[:cut]).iloc[:cut - 6].to_numpy())
    other = bad.copy()
    other.iloc[cut:] = 1.0                                          # another future changes nothing in the past
    assert np.array_equal(whole.iloc[:cut - 6].to_numpy(), cmp.learned_from_the_past(other).iloc[:cut - 6].to_numpy())
    plain = [e for e in events if e["a"] > 2 * cmp.REFIT + dg.MIN_RECORDS and e["kind"].startswith(("stuck", "iced"))]
    assert len(plain) == 2 and all(whole[e["sensor"]].to_numpy()[e["a"]:e["b"]].mean() >= 0.5 for e in plain)
    assert not whole.iloc[:dg.MIN_RECORDS].to_numpy().any()          # with too little to learn from it says nothing


def test_an_alert_exists_when_its_hour_is_complete_and_alerts_within_a_day_are_one():
    t = pd.date_range("2020-01-01", periods=1000, freq="10min")
    f = np.zeros(1000, bool)
    f[100:120] = f[200:206] = f[500:540] = True
    f[700] = True                                                   # one reading out of range is known at once
    a = cmp.alerts(pd.Series(f, index=t))
    assert [x["raised"] for x in a] == [[t[105], t[205]], [t[505]], [t[700]]]
    assert [x["records"] for x in a] == [26, 40, 1]


def label(line, sensor, a, b, kind="dead", status="confirmed", mast="m"):
    return {"mast": mast, "sensor": sensor, "start": pd.Timestamp(a), "end": pd.Timestamp(b), "kind": kind, "status": status, "line": line}


def test_matching_is_by_the_rule_a_day_before_the_start_to_the_end_and_a_fortnight_before_for_a_drift():
    T = pd.Timestamp
    al = lambda *days: [{"from": T(d), "to": T(d) + pd.Timedelta("1h"), "raised": [T(d) + pd.Timedelta("50min")], "records": 6} for d in days]  # noqa: E731
    events = [label(2, "a", "2020-03-10", "2020-03-20"), label(3, "a", "2020-05-20", "2020-06-20", "drift")]
    hit, said = cmp.score({"a": al("2020-03-08 12:00", "2020-03-09 12:00", "2020-03-15", "2020-03-20 01:00", "2020-05-07"), "b": al("2020-03-11", "2020-07-01")}, events, [])
    assert hit[2] == pytest.approx(-0.465, abs=0.01) and hit[3] == pytest.approx(-12.965, abs=0.01)
    assert [x["what"] for x in said] == ["no label", "event", "event", "no label", "event", "other sensor of an event", "no label"]
    hit, said = cmp.score({"a": al("2020-03-11"), "b": al("2020-03-11")}, [], [label(4, "a", "2020-03-10", "2020-03-20", status="uncertain")])
    assert hit == {} and [x["what"] for x in said] == ["unsure period", "no label"]      # an unsure period speaks for its own sensor only


def result(mast, months, events, base, arm, base_false=0, arm_false=0):
    mine = [label(i, "a", "2020-03-10", "2020-03-20", k, mast=mast) for i, k in events]
    arms = {}
    for a in cmp.ARMS:
        hits, false = (arm, arm_false) if a in (cmp.WITH, "learned") else (base, base_false)
        arms[a] = {"hit": {i: hits.get(i) for i, _ in events}, "alerts": [{"what": "no label"}] * false, "hours_outside": 0.0, "by_chance": 0.0}
    return {"mast": mast, "mast_months": months, "events": mine, "early": [], "arms": arms}


def many(gain=5, late=0, lost=0, arm_false=0, masts_=8, per=4):
    out, line = [], 1
    for m in range(masts_):
        ev, base, arm = [], {}, {}
        for j in range(per):
            line += 1
            ev.append((line, "dead"))
            new = m * per + j < gain
            base[line] = None if new else 0.1
            arm[line] = (3.0 if m * per + j < late else 0.1) if new else None if masts_ * per - (m * per + j) <= lost else 0.1
        out.append(result(f"m{m}", 14.0, ev, base, arm, 0, arm_false))
    return out


def test_the_verdict_follows_the_marks_and_a_lack_of_evidence_comes_before_any_count():
    v = cmp.verdict(many(), True)
    assert v["verdict"] == "improved" and all(v["marks_kept"].values()) and all(v["evidence"].values())
    assert cmp.verdict(many(), False)["verdict"] == "not enough evidence"                 # nobody confirmed the labels
    assert cmp.verdict(many(masts_=7), True)["verdict"] == "not enough evidence"          # too few masts, events and months
    assert cmp.verdict(many(gain=4), True)["verdict"] == "no change"
    assert cmp.verdict(many(gain=5, late=1), True)["verdict"] == "no change"              # one of the five came too late to count
    assert cmp.verdict(many(gain=6, lost=1), True)["verdict"] == "worse"
    assert cmp.verdict(many(arm_false=3), True)["verdict"] == "improved"                  # 3 in 14 months: within the mark
    assert cmp.verdict(many(arm_false=4), True)["verdict"] == "worse"                     # 4 in 14 months is more than one in four months
    assert cmp.MARKS["more_events"] == 5 and cmp.MARKS["more_false_a_month"] == 0.25 and cmp.MARKS["mast_months"] == 100


def test_labels_are_never_confirmed_without_a_name_and_a_date(tmp_path):
    f = tmp_path / "l.csv"
    head = "mast,sensor,start,end,kind,status,confirmed_by,confirmed_on\n"
    f.write_text(head + "m,a,2020-01-01,2020-01-02,dead,confirmed,,\n")
    with pytest.raises(ValueError, match="needs the name"):
        cmp.read_labels(f)
    for bad, why in (("m,a,2020-01-01,2020-01-02,odd,candidate,,", "kind"), ("m,a,2020-01-03,2020-01-02,dead,candidate,,", "ends before"), ("m,a,2020-01-01,2020-01-02,dead,sure,,", "status")):
        f.write_text(head + bad + "\n")
        with pytest.raises(ValueError, match=why):
            cmp.read_labels(f)
    f.write_text(head + "m,a,2020-01-01,2020-01-02,dead,confirmed,A person,2020-02-01\n")
    assert cmp.read_labels(f)[0]["status"] == "confirmed"


def test_a_campaign_goes_from_its_published_files_to_a_comparison_and_a_held_back_mast_stays_shut(tmp_path, capsys, monkeypatch):
    raw = invented()
    checked = raw.copy()
    remarks = np.array([""] * len(raw), dtype=object)
    a, b = 5000, 5400
    raw.iloc[a:b, 0] = 0.0                                          # one cup dies for two and a half days; the campaign takes it out
    checked.iloc[a:b, 0] = np.nan
    remarks[a:b] = "a80T_wind_speed_mean (erroneous - all zeros)"
    checked.iloc[7000:7060] = np.nan                                 # and ten hours of the whole mast, which is no sensor's fault
    pub = tmp_path / "published"
    publish(pub / "One", "land_one", raw, checked, remarks)
    publish(pub / "Two", "land_two", invented(seed=12), invented(seed=12))
    roles = tmp_path / "roles.csv"
    roles.write_text("mast,role\nland one,development\nland two,held back\n")
    opened = []
    real = masts.read_archive
    monkeypatch.setattr(masts, "read_archive", lambda p: (opened.append(Path(p).name), real(p))[1])
    assert masts.main([str(pub), "--out", str(tmp_path / "prepared"), "--roles", str(roles)]) == 0
    assert opened == ["wind-measurements_land_one_wb-esmap_raw.zip"] and not (tmp_path / "prepared" / "land_two").exists()
    first = (tmp_path / "prepared" / "land_one" / "records.csv.gz").read_bytes()
    facts = json.loads((tmp_path / "prepared" / "land_one" / "mast.json").read_text(encoding="utf-8"))
    assert facts["heights"] == {"a80T": 80.0, "a80V": 80.0, "a60": 60.0, "a40": 40.0} and facts["role"] == "development" and set(facts["sources"]) == {"raw", "checked", "header"}
    masts.main([str(pub), "--out", str(tmp_path / "again"), "--roles", str(roles)])
    assert (tmp_path / "again" / "land_one" / "records.csv.gz").read_bytes() == first                       # the same files give the same bytes
    df, _ = masts.read(tmp_path / "prepared" / "land_one")
    assert np.allclose(df["a60"].to_numpy(), raw["a60"].to_numpy(), atol=0.006) and list(df.columns) == ["a80T", "a80V", "a60", "a40"]

    assert labels.main([str(pub), "--masts", str(tmp_path / "prepared"), "--out", str(tmp_path / "labels"), "--roles", str(roles)]) == 0
    rows = list(csv.DictReader(open(tmp_path / "labels" / "labels.csv", encoding="utf-8")))
    assert [(r["sensor"], r["kind"], r["status"], r["confirmed_by"]) for r in rows] == [("a80T", "dead", "candidate", "")]
    assert "erroneous - all zeros" in rows[0]["note"] and pd.Timestamp(rows[0]["start"]) == raw.index[a]
    out = tmp_path / "comparison"
    assert cmp.main([str(tmp_path / "prepared"), "--labels", str(tmp_path / "labels" / "labels.csv"), "--out", str(out), "--candidates", "--roles", str(roles)]) == 0
    res = json.loads((out / "comparison.json").read_text(encoding="utf-8"))
    assert res["added"]["verdict"] == "not enough evidence" and res["summary"]["arms"]["rules"]["caught"] == 1 and res["summary"]["arms"]["learned"]["in_time"] == 1
    assert res["manifest"][0]["records_sha256"] == facts["records_sha256"] and "not a healthy one" in (out / "comparison.md").read_text(encoding="utf-8")
    assert "land_two: held back, not opened" in capsys.readouterr().out

    (tmp_path / "prepared" / "land_two").mkdir()
    (tmp_path / "prepared" / "land_two" / "mast.json").write_text("not even looked at")
    again = cmp.run(tmp_path / "prepared", tmp_path / "labels" / "labels.csv", out, roles=masts.read_roles(roles))
    assert again["held_back_not_opened"] == ["land_two"] and again["summary"]["events"] == 0              # without --candidates only confirmed labels count
    with pytest.raises(masts.HeldBack):
        masts.check_open("wind-measurements_land_two_wb-esmap_header.csv", masts.read_roles(roles))
    with pytest.raises(masts.HeldBack, match="no role"):                                                   # a name spelt otherwise does not open it
        masts.check_open("wind-measurements_lnd_two_wb-esmap_raw.zip", masts.read_roles(roles))
    masts.check_open("wind-measurements_land_two_wb-esmap_raw.zip", masts.read_roles(roles), open_held_back=True)


def test_a_prepared_mast_that_was_changed_is_refused_and_a_mast_published_twice_is_noticed(tmp_path):
    df = invented(80)
    facts = {"heights": {c: 80.0 for c in df.columns}, "from": str(df.index[0]), "to": str(df.index[-1])}
    for n in ("one", "other name"):
        masts.write(df, facts, tmp_path / n)
    masts.write(invented(80, seed=5), facts, tmp_path / "another")
    assert [x[:2] for x in masts.same_records([tmp_path / n for n in ("one", "other name", "another")])] == [("one", "other name")]
    f = tmp_path / "one" / "records.csv.gz"
    f.write_bytes((tmp_path / "another" / "records.csv.gz").read_bytes())
    with pytest.raises(ValueError, match="is not the file"):
        masts.read(tmp_path / "one")


def test_the_command_says_when_one_mast_was_published_under_two_names(tmp_path, capsys):
    raw = invented()
    pub, out = tmp_path / "published", tmp_path / "prepared"
    for folder, name, seed in (("One", "land_one", 11), ("Two", "land_two", 11), ("Three", "land_three", 12)):
        publish(pub / folder, name, invented(seed=seed), invented(seed=seed))
    (out / "kept_mast").mkdir(parents=True)
    (out / "kept_mast" / "mast.json").write_text("not even looked at")
    assert masts.main([str(pub), "--out", str(out)]) == 0
    said = [x for x in capsys.readouterr().out.splitlines() if "hold the same readings" in x]
    assert len(raw) == 8640 and len(said) == 1 and "land_one and land_two" in said[0]


def test_calm_and_light_wind_are_not_called_a_fault_and_a_new_calibration_is_told_from_other_records():
    df = invented(40)
    df.iloc[1000:1030] = 0.4
    df.iloc[2000:2030] = 1.5
    kept = df.copy()
    raw = df.copy()
    raw.iloc[1000:1030, 0] = raw.iloc[2000:2030, 0] = 0.0
    kept.iloc[1000:1030, 0] = kept.iloc[2000:2030, 0] = np.nan
    kept.iloc[3000:3600, 2] = (kept.iloc[3000:3600, 2] * 1.02).round(3)
    kept.iloc[4000:4100, 3] = kept.iloc[100:200, 3].to_numpy()
    rows, facts = labels.candidates("m", raw, kept, None)
    got = {(r[1], r[4], r[5]) for r in rows}
    assert got == {("a80T", "dead", "uncertain"), ("a60", "wrong scale", "uncertain"), ("a40", "", "uncertain")} and facts["calm_left_out"] == 1
    assert any("light wind" in r[9] for r in rows) and any("1.02" in r[9] for r in rows) and any("different records" in r[9] for r in rows)
