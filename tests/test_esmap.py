"""The ESMAP wind measurement CSV (World Bank / ENERGYDATA.info) and its header sheet. Invented data only: the
layout follows the published files, the numbers are made up."""
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import intake  # noqa: E402
from bohemian_wind.loggers import esmap, toa5_mast  # noqa: E402

openpyxl = pytest.importorskip("openpyxl")
SENSORS = ("SW80", "NE80", "SW60", "NE60", "SW41", "NE41", "WD77", "T77", "P4", "RH4")


def _mast(start="2017-03-01", days=60, seed=4):
    rng = np.random.default_rng(seed)
    t = pd.date_range(start, periods=144 * days, freq="10min")
    u = 6.0 + 1.5 * np.sin(np.arange(len(t)) * 2 * np.pi / 144) + rng.normal(0, 0.6, len(t)).cumsum() * 0.02
    u = np.clip(u, 0.5, None)
    v = {"SW80": u, "NE80": u * 1.01, "SW60": u * (60 / 80) ** 0.15, "NE60": u * (60 / 80) ** 0.15 * 1.01,
         "SW41": u * (40.5 / 80) ** 0.15, "NE41": u * (40.5 / 80) ** 0.15 * 1.01,
         "WD77": (90 + 40 * np.sin(np.arange(len(t)) / 500)) % 360, "T77": 20 + 5 * np.sin(np.arange(len(t)) * 2 * np.pi / 144),
         "P4": np.full(len(t), 870.0), "RH4": np.full(len(t), 55.0)}
    return t, v


def write_csv(path, t, v, missing=(), note=True):
    cols = ["DateTime"] + [f"{s} {k}" for s in SENSORS + ("V",) for k in ("Mean", "StdDev", "Max", "Min")]
    rows = []
    for i, ts in enumerate(t):
        cells = [ts.strftime("%d/%m/%Y %H:%M")]
        for s in SENSORS:
            m = v[s][i]
            cells += [f"{m:.3f}", f"{0.1 * m:.3f}", f"{1.3 * m:.3f}", f"{0.7 * m:.3f}"]
        cells += ["12.6", "0.0", "12.7", "12.5"]
        if i in missing:
            cells[1:5] = ["9999"] * 4
        rows.append(",".join(cells))
    path.write_text(("*** NOTE - DATA CONTAINS UNCHECKED PERIODS! ***\n" if note else "") + ",".join(cols) + "\n"
                    + "\n".join(rows) + "\n")


def write_header(path):
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in (["The wind measurement campaign ... (invented for a test)"], [], ["LOCATION"],
                ["Site Name ", "ZZ_Wind_Testhill"], ["Elevation (m)", "1250"],
                ["Latitude (positive North, decimal degrees)", "-15.500000°"],
                ["Longitude (positive East, decimal degrees)", " 28.250000°"], [], ["TIME"], ["Time Zone", "(GMT+02:00)"],
                [], ["FIELDS"], ["DateTime", "Date and time (DD/MM/YYYY HH:MM)"],
                *[[f"{s} Mean", f"Anemometer mean wind speed (m/s) at {h} m above ground"] for s, h in
                  (("SW80", 80), ("NE80", 80), ("SW60", 60), ("NE60", 60), ("SW41", 40.5), ("NE41", 40.5))],
                ["WD77 Mean", "Wind Direction Mean at 77 m above ground (degrees from north)"],
                ["noValue", "9999"], [], ["Comments"], ["Sensor", "Start", "End"],
                ["NE80", datetime(2017, 3, 10, 4, 0), datetime(2017, 3, 10, 9, 0)],
                ["NE80", datetime(2017, 4, 2, 0, 0), datetime(2017, 4, 3, 0, 0)],
                ["ALL SENSORS", datetime(2017, 3, 20, 0, 0), datetime(2017, 3, 20, 12, 0)],
                ["Note: Data Quality Control up to 30 April 2017 only."]):
        ws.append(row)
    wb.save(path)


def test_the_published_layout_is_read_with_the_heights_of_the_header_sheet(tmp_path):
    t, v = _mast()
    f = tmp_path / "wind-measurements_testland_testhill_wb-esmap_qc.csv"
    write_csv(f, t, v, missing=range(100, 130))
    write_header(tmp_path / "wind-measurements_testland_testhill_wb-esmap_header.xlsx")
    assert esmap.looks_like_esmap(f) and toa5_mast.text_reader(f) is esmap.read_esmap
    info, df = esmap.read_esmap(f)
    avg = [c for c in df.columns if c.endswith("_Avg")]
    assert avg == ["V1_80m_Avg", "V2_80m_Avg", "V3_60m_Avg", "V4_60m_Avg", "V5_40.5m_Avg", "V6_40.5m_Avg", "D1_77m_Avg",
                   "TA1_77m_Avg", "PA1_4m_Avg", "RH1_4m_Avg"] and "U_Batt" in df.columns   # 40.5 m from the sheet, not 41
    assert df["V1_80m_Avg"].isna().sum() == 30 and df["V1_80m_Avg"].mean() == pytest.approx(np.delete(v["SW80"], range(100, 130)).mean(), rel=1e-4)
    assert info["station"] == "ZZ_Wind_Testhill" and info["missing_values"] == 120 and len(df) == len(t)
    assert info["site"]["lat"] == -15.5 and info["site"]["elevation_m"] == 1250 and info["site"]["utc_offset_h"] == 2.0
    notes = " | ".join(info["notes"])
    assert "UNCHECKED PERIODS" in notes and "time stamps in GMT+02:00" in notes
    assert "NE80 2 periods, 1.2 days" in notes and "all sensors 1 period, 0.5 days" in notes
    assert "Data Quality Control up to 30 April 2017 only" in notes


def test_without_the_header_sheet_the_names_give_the_heights_and_the_run_says_so(tmp_path):
    t, v = _mast(days=10)
    f = tmp_path / "mast_qc.csv"
    write_csv(f, t, v, note=False)
    info, df = esmap.read_esmap(f, channels={"SW41": {"height_m": 40.5}})
    assert "V5_40.5m_Avg" in df.columns and "V6_41m_Avg" in df.columns            # a sensor setting wins over the name
    assert "site" not in info and any("no header sheet beside it" in n for n in info["notes"])
    other = tmp_path / "other.csv"
    other.write_text("DateTime,Power Mean\n01/01/2017 00:00,5\n")
    assert not esmap.looks_like_esmap(other) and not esmap.looks_like_esmap(tmp_path / "nothing.csv")


def test_a_folder_of_esmap_files_runs_through_the_checks(tmp_path):
    data = tmp_path / "mast"
    data.mkdir()
    t, v = _mast(days=45)
    write_csv(data / "wind-measurements_testland_testhill_wb-esmap_qc.csv", t, v, missing=range(2000, 2300))
    write_header(data / "wind-measurements_testland_testhill_wb-esmap_header.xlsx")
    det = intake.detect(data)
    assert det["format"] == "esmap" and det["counts"]["esmap"] == 1 and det["label"].startswith("ESMAP")
    res = intake.run_checks(data, tmp_path / "out", site_name="Testhill", log=lambda m: None)
    assert res["format"].startswith("ESMAP") and res["top_height_m"] == 80.0
    assert res["lat"] == pytest.approx(-15.5) and res["lon"] == pytest.approx(28.25)
    assert res["shear_alpha"] == pytest.approx(0.15, abs=0.01)
    found = " | ".join(res["findings"])
    assert "taken as metres" not in found
