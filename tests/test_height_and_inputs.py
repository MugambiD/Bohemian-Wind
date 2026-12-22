"""The height every later step works from, the inputs a result is traced to, the campaign's own remarks, and JSON that
strict readers accept. The mast is invented: its top cup dies for the calm half of the year."""
import json

import numpy as np
import pandas as pd
import pytest

from bohemian_wind import climate, heights, intake, jsonout
from bohemian_wind.project import Project

CSV = "wind-measurements_testland_invented_qc.csv"
HEADER = "wind-measurements_testland_invented_header.csv"


def strict(path):
    def refuse(x):
        raise AssertionError(f"{path}: {x} is not JSON")
    return json.loads(path.read_text("utf-8"), parse_constant=refuse)


def make(folder, elevation=1200, dead=True, remarks=True):
    """A year of 10-minute records at 80, 60 and 40 m. The seasons differ: windy to June, calm from July. The 80 m cup
    reads nothing from July on, and the campaign says so."""
    folder.mkdir(parents=True, exist_ok=True)
    t = pd.date_range("2021-01-01", "2021-12-31 23:50", freq="10min")
    rng = np.random.default_rng(5)
    x = np.convolve(rng.normal(size=len(t) + 200), np.ones(60) / 60, "same")[100:100 + len(t)] * 12
    base = np.where(t.month <= 6, 8.5, 5.5) + x
    ws = {h: np.clip(base * (h / 60.0) ** 0.15 + rng.normal(0, 0.15, len(t)), 0.6, None) for h in (80, 60, 40)}
    out = {"time": t.strftime("%Y-%m-%d %H:%M:%S")}
    late = np.asarray(t.month > 6) & dead
    for h, v in ws.items():
        v = np.where(late, 0.0, v) if h == 80 else v
        out[f"a{h}_wind_speed_mean"] = np.round(v, 3)
        out[f"a{h}_wind_speed_stddev"] = np.round(np.where(v > 0, 0.1 * v + rng.normal(0, 0.02, len(t)), 0.0), 3)
        out[f"a{h}_wind_speed_max"] = np.round(np.where(v > 0, v * 1.3 + 0.2, 0.0), 3)
    d = (200 + 40 * np.sin(np.arange(len(t)) / 300.0) + rng.normal(0, 4, len(t))) % 360
    out["d78_wind_direction_mean"], out["d78_wind_direction_stddev"] = np.round(d, 1), np.round(6 + rng.random(len(t)), 2)
    say = np.full(len(t), "", dtype=object)
    if remarks:
        say[late] = "a80_wind_speed (erroneous - all zeros);"
        say[1000:1012] = "a40_wind_speed (icing); a60_wind_speed (icing);"
    out["Comments"] = say
    pd.DataFrame(out).to_csv(folder / CSV, index=False)
    (folder / HEADER).write_text(f"LOCATION\nSite name : Invented\nLatitude : 1.5\nLongitude : 36.5\nElevation : {elevation}\n", encoding="utf-8")
    return folder / CSV


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("h")
    a = make(root / "a")
    top = intake.run_checks(a, root / "out", site_name="Top", log=lambda *_: None)
    low = intake.run_checks(a, root / "out", site_name="Low", log=lambda *_: None, work_height=60)
    make(root / "b", elevation=1201)
    b = intake.run_checks(root / "b" / CSV, root / "out", site_name="Other header", log=lambda *_: None)
    return root, top, low, b


def test_the_advice_names_the_complete_height_and_what_the_top_one_misses(runs):
    _, top, _, _ = runs
    c = top["height_choice"]
    assert top["top_height_m"] == 80 and c["chosen_by"] == "the highest measured"          # nothing is switched unasked
    assert c["recommended_m"] == 60 and not c["agrees"]
    by = {r["height_m"]: r for r in c["heights"]}
    assert by[80]["missing_calendar_months"] == [7, 8, 9, 10, 11, 12] and by[60]["calendar_months"] == 12
    assert by[80]["longest_gap_days"] == pytest.approx(184, abs=1)
    # the top cup kept the windy half: 8.5 against (8.5 + 5.5) / 2 over the year, about a fifth too windy
    assert c["season_effect_pct"] == pytest.approx(100 * (8.5 / 7.0 - 1), abs=3)
    assert "July, August, September, October, November and December are not covered" in c["warning"] and "windier" in c["warning"]
    assert any("valid measurements" in f for f in top["findings"])


def test_the_later_steps_start_from_the_height_chosen(runs):
    _, top, low, _ = runs
    c = climate.load(low["climate"])
    assert c["height_m"] == 60 and c["height_choice"]["chosen_by"] == "you" and c["height_choice"]["warning"] == ""
    assert c["calendar_months"] == 12 and c["momm_ws"] == pytest.approx(7.0, abs=0.35)
    assert low["mean_ws"] < top["mean_ws"] - 1.0
    # the shear above the mast still rests on the top pair, over the records both cups have
    assert c["shear"]["alpha"] == pytest.approx(climate.load(top["climate"])["shear"]["alpha"], abs=1e-9)


def test_a_height_no_cup_stands_at_is_refused_with_the_heights_there_are(runs, tmp_path):
    root = runs[0]
    with pytest.raises(intake.IntakeError, match="at 70 m. Choose one of 80, 60, 40 m"):
        intake.run_checks(root / "a" / CSV, tmp_path, log=lambda *_: None, work_height=70)


def test_a_complete_top_height_gives_no_warning(tmp_path):
    r = intake.run_checks(make(tmp_path / "ok", dead=False, remarks=False), tmp_path / "out", log=lambda *_: None)
    assert r["height_choice"]["agrees"] and r["height_warning"] == "" and "complete record" in r["height_choice"]["reason"]
    assert not (tmp_path / "out" / "runs" / r["run_id"] / "campaign_remarks.csv").is_file()


def test_the_header_sheet_and_the_settings_are_part_of_the_fingerprint(runs):
    from pathlib import Path
    _, top, low, b = runs
    marks = {}
    for k, r in (("top", top), ("low", low), ("b", b)):
        d = Path(r["run_dir"])
        inv = pd.read_csv(d / "inputs.csv")
        assert HEADER in set(inv["file"]) and set(inv.loc[inv["file"] == HEADER, "role"]) == {"header file"}
        marks[k] = strict(d / "run.json")["inputs"]["inventory_sha256"]
    assert top["elevation_m"] == 1200 and b["elevation_m"] == 1201
    assert len(set(marks.values())) == 3                                 # another header, another height: another set of inputs
    low_inputs = pd.read_csv(Path(low["run_dir"]) / "inputs.csv")
    assert "settings" in set(low_inputs["role"])


def test_the_folder_mark_changes_with_the_header(tmp_path):
    f = make(tmp_path / "m")
    a, whole = intake.folder_signature(f), intake.folder_signature(f.parent)
    (f.parent / HEADER).write_text("LOCATION\nSite name : Invented\nLatitude : 1.5\nLongitude : 36.5\nElevation : 99\n", encoding="utf-8")
    assert intake.folder_signature(f) != a and intake.folder_signature(f.parent) != whole


def test_the_campaigns_remarks_stand_beside_the_checks_and_change_nothing(runs):
    from pathlib import Path
    d = Path(runs[1]["run_dir"])
    said = pd.read_csv(d / "campaign_remarks.csv")
    dead = said[said["campaign_reason"] == "erroneous - all zeros"]
    assert len(dead) == 1 and dead["records"].iloc[0] == 184 * 144 and str(dead["from"].iloc[0]).startswith("2021-07-01")
    t = pd.read_csv(d / "campaign_and_checks.csv").set_index("sensor")
    top = t[t.index.str.contains("80 m")].iloc[0]
    assert top["campaign_only"] == 0 and top["both"] == 184 * 144         # both layers take the dead cup out
    ice = t[t.index.str.contains("60 m")].iloc[0]
    assert ice["marked_by_campaign"] == 12 and ice["campaign_only"] == 12 and ice["campaign_reasons"] == "icing"
    assert any("campaign marked 12 records (icing)" in f for f in runs[1]["findings"])
    c = climate.load(runs[2]["climate"])
    assert c["recovery_pct"] > 99.9                                       # what the campaign doubted is still used


def test_every_json_file_of_a_run_is_strict_and_says_why_a_mean_is_withheld(runs):
    from pathlib import Path
    d = Path(runs[1]["run_dir"])
    files = sorted(d.rglob("*.json"))
    assert {"stats.json", "climate.json", "run.json"} <= {f.name for f in files}
    for f in files:
        strict(f)
    s = strict(d / "stats.json")
    assert s["momm"]["80"] is None and s["momm"]["60"] > 0
    assert s["momm_withheld"] == {"80": {"reason": "Too few calendar months with at least 70 % of their records valid",
                                         "calendar_months_available": 6, "calendar_months_required": 12}}


def test_json_writes_null_for_what_is_not_a_number():
    v = {"a": float("nan"), "b": [1.0, np.float64("inf")], "c": (2, "NaN")}
    assert json.loads(jsonout.dumps(v)) == {"a": None, "b": [1.0, None], "c": [2, "NaN"]}
    assert jsonout.dumps({"x": 1.5, "y": "é"}, indent=1) == json.dumps({"x": 1.5, "y": "é"}, indent=1)


def test_the_height_is_a_project_setting_that_marks_the_step_out_of_date(runs, tmp_path):
    p = Project.create(tmp_path / "p", "Invented")
    p.update("data", {"folder": str(runs[0] / "a" / CSV)})
    p.run_data(log=lambda *_: None)
    was = p.s["results"]["data"]["inputs"]
    assert any("80 m record holds" in w for w in p.warnings(p.climate()))
    p.update("data", {"work_height_m": None})
    assert p.inputs("data") == was and p.status("data") == "done"         # an empty field is no change
    p.update("data", {"work_height_m": 60})
    assert p.status("data") == "stale"
    p.run_data(log=lambda *_: None)
    assert p.climate()["height_m"] == 60 and not any("record holds" in w for w in p.warnings(p.climate()))


def test_the_rule_by_hand():
    t = pd.date_range("2021-01-01", "2021-12-31 23:50", freq="10min")
    full = pd.Series(7.0 + np.sin(np.arange(len(t)) / 50.0), index=t)
    part = full.where((t.month != 2) & (t.month != 3))
    qc = {"interval_s": 600.0, "expected": len(t), "start": t[0], "end": t[-1]}
    a = heights.assess({100.0: {"ws": part * 1.05}, 60.0: {"ws": full}}, qc, 100.0)
    assert a["recommended_m"] == 60.0 and [r["calendar_months"] for r in a["heights"]] == [10, 12]
    assert a["heights"][0]["longest_gap_days"] == pytest.approx(59, abs=0.1)
    b = heights.assess({100.0: {"ws": full * 1.05}, 60.0: {"ws": full}}, qc, 60.0)
    assert b["recommended_m"] == 100.0 and "above it" in b["warning"]
    assert heights.pick([80.0, 60.0], 59.6) == 60.0 and heights.pick([80.0, 60.0], 70) is None


def test_the_findings_of_a_symphoniepro_run_say_it_too():
    from test_qc_profile import _mast

    from bohemian_wind import qc, report
    from bohemian_wind.analysis import analyse
    ds, sensors, _, idx = _mast()
    ds.data.loc[idx >= pd.Timestamp("2025-03-01"), ["WS1_Avg", "WS2_Avg"]] = np.nan          # both top cups lost after two months
    r = qc.run_qc(ds, sensors)
    an = analyse(ds, r, sensors)
    advice = heights.assess(an["heights"], r["time"], 80.0)
    assert advice["recommended_m"] == 60.0
    ctx = {"ds": ds, "qc": r, "an": an, "flag_summary": qc.flag_summary(r), "height_advice": advice}
    assert any("Height to work from" in x and "March and April are not covered" in x for x in report.findings(ctx))
