"""Which height to work from, for every kind of data this program reads.

One invented mast, 80, 60 and 40 m, March to June. Its 80 m cup gives nothing usable from May on. Written in each format's
own layout and read by that format's own reader, the program must say the same thing: work from 60 m, because it covers all
four calendar months and 80 m covers two. It must not switch by itself, and it must do as told when 60 m is chosen.

Then the rule itself, one condition at a time: season, completeness, quality, height."""
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import make_synthetic  # noqa: E402
import test_clock  # noqa: E402
import test_esmap  # noqa: E402
import test_height_and_inputs as named  # noqa: E402
import test_nrg_sdr as sdr  # noqa: E402
import test_unpack  # noqa: E402
import test_windpro  # noqa: E402

from bohemian_wind import climate, heights, intake, qc  # noqa: E402
from bohemian_wind.intake import summary  # noqa: E402

quiet = lambda *_: None  # noqa: E731
HS = (80, 60, 40)


def mast(year=2021):
    """(times, {height: speed}, direction, mask of the records in which the 80 m cup is dead). March and April are windy."""
    t = pd.date_range(f"{year}-03-01", f"{year}-06-30 23:50", freq="10min")
    rng = np.random.default_rng(3)
    slow = np.convolve(rng.normal(size=len(t) + 200), np.ones(60) / 60, "same")[100:100 + len(t)] * 12
    base = np.where(t.month <= 4, 9.0, 6.0) + slow
    ws = {h: np.clip(base * (h / 60.0) ** 0.15 + rng.normal(0, 0.12, len(t)), 0.8, None) for h in HS}
    wd = (200 + 40 * np.sin(np.arange(len(t)) / 300.0) + rng.normal(0, 4, len(t))) % 360
    return t, ws, wd, np.asarray(t.month > 4)


def write_toa5(folder):
    t, ws, wd, dead = mast()
    names = [f"V{i}_{h}m_{s}" for i, h in enumerate(HS, 1) for s in ("Avg", "Std", "Min", "Max")] + ["D1_78m_Avg", "D1_78m_Std"]
    head = ['"TOA5","MAST_X","CR1000X","1234","CR1000X.Std.07.02","CPU:p.CR1X","1111","DATA_10MIN"',
            '"TIMESTAMP","RECORD",' + ",".join(f'"{n}"' for n in names),
            '"TS","RN",' + ",".join(['"m/s"'] * 12 + ['"deg"'] * 2), '"","",' + ",".join(f'"{n.split("_")[-1]}"' for n in names)]
    rows = []
    for i, ts in enumerate(t):
        cells = []
        for h in HS:
            v = 0.0 if h == 80 and dead[i] else ws[h][i]
            cells += [f"{v:.3f}", f"{0.1 * v:.3f}", f"{0.7 * v:.3f}", f"{1.3 * v:.3f}"]
        rows.append(f'"{ts:%Y-%m-%d %H:%M:%S}",{i},' + ",".join(cells) + f",{wd[i]:.1f},5.0")
    (folder / "DATA_10MIN.dat").write_text("\n".join(head + rows) + "\n", encoding="utf-8")


def write_sympro(folder):
    t, ws, wd, dead = mast()
    d = pd.DataFrame(index=t)
    rng = np.random.default_rng(8)
    for h in HS:
        for b in "NS":
            v = np.clip(ws[h] + rng.normal(0, 0.03, len(t)), 0.5, None)
            stem = f"Spd{h}m{b}"
            d[stem], d[f"{stem}Std"], d[f"{stem}Max"] = v, 0.1 * v, 1.3 * v
    for z in (78, 58):
        d[f"Dir{z}mS"], d[f"Dir{z}mSStd"] = wd, 5.0
    d["T2m"], d["RH2m"], d["P2m"] = 20 + 5 * np.sin(np.arange(len(t)) * 2 * np.pi / 144), 55 + np.arange(len(t)) % 7, 930 + np.sin(np.arange(len(t)) / 400)
    out = make_synthetic.build_frame(d)
    for c in out.columns:
        if "_80.00m_" in c:                                                              # both cups at the top: the offset, nothing turning
            out.loc[dead, c] = 0.0 if "_SD_" in c else 0.243
    head = make_synthetic.header(pd.Timestamp("2021-03-01"), pd.Timestamp("2099-01-01"))
    for n, (_, part) in enumerate(out.groupby(out.index.to_period("M")), 1):
        body = part.copy()
        body.insert(0, "Timestamp", body.index.strftime("%Y-%m-%d %H:%M:%S"))
        (folder / f"000001_{part.index[0]:%Y-%m-%d_%H.%M}_{n:06d}_meas.txt").write_text(
            head + "\n" + body.to_csv(sep="\t", index=False, float_format="%.6f", lineterminator="\n"), encoding="utf-8")


def write_sdr(folder):
    t, ws, wd, dead = mast()
    d = sdr.truth("2021-03-01", n=len(t))
    d["wd"] = wd
    for name, h in (("v80", 80), ("v60", 60), ("v40", 40)):
        v = np.where(dead, 0.35, ws[h]) if h == 80 else ws[h]                            # a dead cup reads its offset
        still = dead & (h == 80)
        d[name], d[name + "sd"], d[name + "max"], d[name + "min"] = v, np.where(still, 0, 0.11 * v), np.where(still, v, 1.3 * v), np.where(still, v, 0.7 * v)
    cup = lambda sn, h: ("1", "NRG #40 Anem. m/s", f"SN:{sn}", f"{h} m", "0.765", "0.35", "m/s")  # noqa: E731
    sdr.write_sdr(folder / "T1.txt", d.round(1), channels={1: cup(1, 80), 2: cup(2, 60), 13: cup(3, 40)}, cups={1: "v80", 2: "v60", 13: "v40"})


def write_nomad2(folder):
    t, ws, wd, dead = mast()
    s = "(m/s)-10 min  "
    head = "TimeStamp," + ",".join(f"C{i}-m_anemo_{h}m{s}{x}" for i, h in enumerate(HS, 1) for x in ("Average", "Max Value", "Std Dev")) \
        + ",A4-Vane_78m(°)-10 min  Vec Average,A4-Vane_78m(°)-10 min  Vec Std Dev"
    lines = ['"Multi-Track Export - 12345 Test_1"', "", '"Site Name: Test_1"', "Nomad2 Name:12345", "", "Notes: ", "", head]
    for i, ts in enumerate(t):
        stamp = f"{ts:%d.%m.%Y}" if (ts.hour, ts.minute) == (0, 0) else f"{ts:%d.%m.%Y %H:%M:%S}"
        cells = []
        for h in HS:
            v = 0.0 if h == 80 and dead[i] else ws[h][i]
            cells += [v, 1.3 * v, 0.1 * v]
        lines.append(f'"{stamp}",' + ", ".join(f"{v:.6g}" for v in cells + [wd[i], 5.0]) + ", ")
    (folder / "export.csv").write_bytes(("\r\n".join(lines) + "\r\n").encode("latin-1"))


def write_esmap_coded(folder):
    """The first ESMAP layout: SW80, NE80 ... with the missing-value code 9999. Two cups at the top, both dead."""
    t, ws, wd, dead = mast()
    v = {k: ws[h] * f for k, h, f in (("SW80", 80, 1.0), ("NE80", 80, 1.01), ("SW60", 60, 1.0), ("NE60", 60, 1.01), ("SW41", 40, 1.0), ("NE41", 40, 1.01))}
    v.update({"WD77": wd, "T77": np.full(len(t), 20.0) + np.arange(len(t)) % 5, "P4": np.full(len(t), 870.0), "RH4": np.full(len(t), 55.0)})
    f = folder / "wind-measurements_testland_testhill_wb-esmap_qc.csv"
    test_esmap.write_csv(f, t, v)
    lines = f.read_text().splitlines()
    first = next(i for i, x in enumerate(lines) if x.startswith("DateTime")) + 1
    for i in np.flatnonzero(dead):
        c = lines[first + i].split(",")
        c[1:9] = ["9999"] * 8
        lines[first + i] = ",".join(c)
    f.write_text("\n".join(lines) + "\n")
    test_esmap.write_header(folder / "wind-measurements_testland_testhill_wb-esmap_header.xlsx")


def write_esmap_named(folder):
    """The second ESMAP layout: a80_wind_speed_mean ... with the campaign's remarks."""
    t, ws, wd, dead = mast()
    out = {"time": t.strftime("%Y-%m-%d %H:%M:%S")}
    for h in HS:
        v = np.where(dead, np.nan, ws[h]) if h == 80 else ws[h]
        for k, x in (("mean", v), ("stddev", 0.1 * v), ("max", 1.3 * v), ("min", 0.7 * v)):
            out[f"a{h}_wind_speed_{k}"] = np.round(x, 3)
    out["d78_wind_direction_mean"], out["d78_wind_direction_stddev"] = np.round(wd, 1), 5.0
    out["Comments"] = np.where(dead, "a80_wind_speed (cup lost);", "")
    pd.DataFrame(out).to_csv(folder / named.CSV, index=False, na_rep="nan")
    (folder / named.HEADER).write_text("LOCATION\nSite name : Invented\nLatitude : 1.5\nLongitude : 36.5\nElevation : 1200\n", encoding="utf-8")


def write_lidar(folder):
    """The ESMAP LiDAR layout: from May the top height returns too little signal."""
    t, ws, wd, dead = mast()
    cols = ["Timestamp (end of interval)", "Vbatt (V)"]
    for h in HS:
        cols += [f"{h}m Wind Speed (m/s)", f"{h}m Wind Speed Dispersion (m/s)", f"{h}m Wind Speed min (m/s)", f"{h}m Wind Speed max (m/s)",
                 f"{h}m Wind Direction (\xb0)", f"{h}m Data Availability (%)"]
    rows = []
    for i, ts in enumerate(t):
        cells = [f"{ts + pd.Timedelta(minutes=10):%Y-%m-%d %H:%M:%S}", "12.4"]
        for h in HS:
            m = ws[h][i]
            cells += [f"{m:.2f}", f"{0.1 * m:.2f}", f"{0.7 * m:.2f}", f"{1.3 * m:.2f}", f"{wd[i]:.1f}", "11" if h == 80 and dead[i] else "97"]
        rows.append(",".join(cells))
    (folder / "wind-measurements_testland_testlidar_wb-esmap_qc.csv").write_bytes((",".join(cols) + "\n" + "\n".join(rows) + "\n").encode("latin-1"))
    (folder / "wind-measurements_testland_testlidar_wb-esmap_header.csv").write_text(
        "LOCATION,\nSite Name,Testlidar\nEquipment,LiDAR\nElevation (m),1500\n\"Latitude (positive North, decimal degrees)\",9.75\n"
        "\"Longitude (positive East, decimal degrees)\",39.5\n", encoding="utf-8")


def write_plain(folder):
    """A colleague's table: German separators and dates, a missing-value code, the position above the names."""
    t, ws, wd, dead = mast()
    out = {"Datum/Uhrzeit": t.strftime("%d.%m.%Y %H:%M")}
    for h in HS:
        v = np.where(dead, 9999.0, ws[h]) if h == 80 else ws[h]
        out[f"Speed {h} m [m/s]"], out[f"Speed {h} m SD [m/s]"], out[f"Speed {h} m Max [m/s]"] = np.round(v, 3), np.round(0.1 * ws[h], 3), np.round(1.3 * ws[h], 3)
    out["Direction 78 m [°]"], out["Temperature 5 m [°C]"] = np.round(wd, 1), 20.0 + np.arange(len(t)) % 5
    (folder / "Testhill.csv").write_text("Latitude = 1.5\nLongitude = 36.5\nElevation = 1200 m\n\n" + pd.DataFrame(out).to_csv(sep=";", decimal=",", index=False, lineterminator="\n"), encoding="utf-8")


def write_zip_of_toa5(folder):
    raw = folder.parent / "raw"
    raw.mkdir()
    write_toa5(raw)
    test_unpack.write_zip(folder / "mast.zip", {"DATA_10MIN.dat": (raw / "DATA_10MIN.dat").read_bytes()})


def write_summary(folder):
    t, ws, _, dead = mast()
    rows = []
    for p in pd.period_range("2021-03", "2021-06", freq="M"):
        m = np.asarray(t.to_period("M") == p)
        rows.append({"month": str(p), "share": 0.99, "mean_ws": {str(h): round(float(ws[h][m].mean()), 3) for h in HS if not (h == 80 and dead[m].any())}})
    (folder / summary.NAME).write_text(json.dumps({"format": summary.FORMAT, "version": 1, "source": "invented monthly reports",
                                                   "site": {"name": "Invented", "lat": 1.5, "lon": 36.5, "elevation_m": 1200}, "months": rows}), encoding="utf-8")


FORMATS = {"Campbell TOA5": write_toa5, "NRG SymphoniePRO": write_sympro, "NRG Symphonie text": write_sdr, "Second Wind Nomad2": write_nomad2,
           "ESMAP mast, coded columns": write_esmap_coded, "ESMAP mast, named columns": write_esmap_named, "ESMAP LiDAR": write_lidar,
           "plain table": write_plain, "archive (zip)": write_zip_of_toa5, "monthly summary tables": write_summary}


@pytest.mark.parametrize("name", list(FORMATS))
def test_every_format_gets_the_same_advice_and_obeys_the_same_choice(tmp_path, name):
    if name.endswith("coded columns"):
        pytest.importorskip("openpyxl")
    data = tmp_path / "mast"
    data.mkdir()
    FORMATS[name](data)
    top = intake.run_checks(data, tmp_path / "out", site_name="Top", log=quiet)
    c = top["height_choice"]
    by = {round(r["height_m"]): r for r in c["heights"]}
    assert set(by) == {80, 60, 40} or set(by) == {80, 60, 41}, by.keys()
    assert top["top_height_m"] == 80 and c["chosen_by"] == "the highest measured"                    # the program does not switch by itself
    assert c["recommended_m"] == 60 and not c["agrees"]                                              # not 40: of the heights that pass, the highest
    assert by[80]["calendar_months"] == 2 and by[60]["calendar_months"] == 4
    assert 49 < by[80]["recovery_pct"] < 51 and by[60]["recovery_pct"] > 95
    # March and April blow at 9 m/s, the four months at 7.5: what the 80 m cup kept is far too windy, and the size is given
    assert c["season_effect_pct"] == pytest.approx(100 * (9 / 7.5 - 1), abs=3) and "May and June are not covered" in c["warning"]
    assert c["extra_uncertainty_pct"] == 1.0                                                         # 20 m lower, 0.5 % for every 10 m
    assert c["warning"] in " ".join(top["findings"]) or "80 m record holds" in " ".join(top["findings"])
    if name == "monthly summary tables":
        assert by[60]["daily_r"] is None and "data quality could not be weighed" in c["reason"]
    else:
        assert by[60]["daily_r"] > 0.95 and by[80]["daily_r"] > 0.95 and by[60]["lost_to_faults_pct"] is not None
    if name in ("Campbell TOA5", "NRG SymphoniePRO", "ESMAP LiDAR"):                                 # logged, and taken out by the checks
        assert by[80]["lost_to_faults_pct"] == pytest.approx(50, abs=1) and by[60]["lost_to_faults_pct"] < 1
    low = intake.run_checks(data, tmp_path / "out", site_name="Low", log=quiet, work_height=60)
    clim = climate.load(low["climate"])
    assert clim["height_m"] == 60 and clim["calendar_months"] == 4 and clim["height_choice"]["chosen_by"] == "you" and clim["height_choice"]["warning"] == ""
    assert low["mean_ws"] == pytest.approx(top["mean_ws"] / (80 / 60) ** 0.15 * 7.5 / 9, rel=0.03)
    a, b = (pd.read_csv(Path(r["run_dir"]) / "inputs.csv") for r in (top, low))
    assert list(a.columns)[:2] == ["role", "file"] and "settings" in set(b["role"]) | set(x for x in b["role"] if "settings" in x) or name == "NRG SymphoniePRO"
    with pytest.raises(intake.IntakeError, match="at 70 m. Choose one of 80, 60, 4"):
        intake.run_checks(data, tmp_path / "out", site_name="No", log=quiet, work_height=70)


def test_a_file_with_one_height_says_there_is_nothing_to_choose(tmp_path):
    data = tmp_path / "mast"
    data.mkdir()
    test_windpro.write_export(data / "series 45m.txt", test_windpro.truth("2017-05-01", n=144 * 75))
    c = intake.run_checks(data, tmp_path / "out", site_name="One", log=quiet)["height_choice"]
    assert c["agrees"] and c["warning"] == "" and c["recommended_m"] == 45 and c["reason"].endswith("the only height measured.")


def test_every_reader_the_program_has_is_in_this_file():
    """A new logger format cannot be added without a line here."""
    assert set(intake.FORMATS) == {"sympro", "toa5", "nomad2", "sdr", "windpro", "esmap", "plain"}


# --- the rule, one condition at a time -------------------------------------------------------------------------------

def series(share=None, month=lambda m: 7.0, noise=None, seed=1):
    """A year of 10-minute speeds; share: {calendar month: valid share}; noise: an unrelated wind in place of the real one."""
    t = pd.date_range("2022-01-01", "2022-12-31 23:50", freq="10min")
    rng = np.random.default_rng(1)
    day = np.repeat(rng.normal(0, 1.5, len(t) // 144), 144)
    v = np.array([month(m) for m in range(1, 13)])[t.month - 1] + day
    if noise is not None:
        v = v * (1 - noise) + (7 + np.repeat(np.random.default_rng(99).normal(0, 1.5, len(t) // 144), 144)) * noise
    s = pd.Series(np.clip(v, 0.5, None), index=t)
    keep = np.random.default_rng(seed).random(len(t)) < np.array([(share or {}).get(m, 1.0) for m in range(1, 13)])[t.month - 1]
    return {"ws": s.where(keep)}


TIME = {"interval_s": 600.0, "expected": 365 * 144, "start": "2022-01-01", "end": "2022-12-31 23:50"}


def ask(hs, use=None):
    return heights.assess(hs, TIME, float(use or max(hs)))


def test_height_a_complete_mast_is_worked_from_its_top():
    c = ask({100.0: series(), 80.0: series(), 60.0: series()})
    assert c["recommended_m"] == 100 and c["agrees"] and c["warning"] == "" and all(r["passes"] for r in c["heights"])


def test_season_one_lost_month_is_enough_even_with_a_good_recovery():
    windy = lambda m: 11.0 if m == 7 else 7.0  # noqa: E731
    c = ask({100.0: series({7: 0.1}, windy), 80.0: series(month=windy)})
    by = {r["height_m"]: r for r in c["heights"]}
    assert by[100.0]["recovery_pct"] > 90 and by[100.0]["missing_calendar_months"] == [7]
    assert c["recommended_m"] == 80 and by[100.0]["season_effect_pct"] == pytest.approx(-3.8, abs=0.6) and "July is not covered" in c["warning"]


def test_completeness_a_thin_record_is_not_chosen_though_every_month_counts():
    two = {m: 0.73 for m in range(1, 13)}
    ok = ask({100.0: series(two), 80.0: series()})
    assert ok["recommended_m"] == 100                                                              # 73 % passes
    c = heights.assess({100.0: series(two), 80.0: series()}, {**TIME, "expected": 400 * 144}, 100.0)   # the same records over a longer campaign
    assert next(r for r in c["heights"] if r["height_m"] == 100)["recovery_pct"] < 70 and c["recommended_m"] == 80


def test_quality_a_complete_cup_that_follows_nothing_is_not_chosen():
    c = ask({100.0: series(noise=0.8), 80.0: series(), 60.0: series()})
    by = {r["height_m"]: r for r in c["heights"]}
    assert by[100.0]["complete"] and by[100.0]["follows"] is False and by[80.0]["follows"]
    assert c["recommended_m"] == 80 and "does not follow the other heights from day to day" in c["warning"] and "record holds" not in c["warning"]


def test_quality_two_cups_that_disagree_are_both_doubted_and_the_program_does_not_pick_a_culprit():
    c = ask({100.0: series(noise=0.8), 80.0: series()})
    assert c["agrees"] and c["recommended_m"] == 100 and "the records cannot say which" in c["warning"]


def test_no_height_passes_the_most_months_win_then_the_better_record():
    half = {m: 0.0 for m in range(7, 13)}
    c = ask({100.0: series({**half, 6: 0.0}), 80.0: series({**half, 1: 0.8}), 60.0: series(half)})
    assert c["recommended_m"] == 60 and not any(r["passes"] for r in c["heights"])


def test_a_lower_height_chosen_without_need_is_said_with_what_it_leaves():
    c = ask({100.0: series(), 80.0: series()}, use=80)
    assert c["recommended_m"] == 100 and "m record above it is as complete, and leaves less to extrapolate" in c["warning"]


def test_the_first_days_of_a_faulty_cup_go_with_the_days_after_them():
    """The checks before this one take out most records of the first days, so too few are left to judge them by: they
    must not pass for that reason (it happened on a public mast: 273 records of a cup reading ten times too much)."""
    from test_qc_profile import _mast
    ds, sensors, _, idx = _mast("2025-01-01", "2025-03-10 23:50")
    first = idx < pd.Timestamp("2025-01-04")
    for c in ("WS3_Avg", "WS4_Avg", "WS5_Avg"):
        ds.data.loc[first & (np.arange(len(idx)) % 144 > 8), c] = 1.0                              # too light to compare on, all but nine records
    r = qc.run_qc(ds, sensors)
    fl = {s.channel: r["flags"][s.label]["profile"] for s in sensors if s.kind == "wind_speed"}
    assert fl[2][first].all() and not fl[1].any() and not fl[2][idx >= pd.Timestamp("2025-03-16")].any()
