"""Reading long-term references as users have them. Every file here is invented and written by the test.
Run: python -m pytest tests/test_references.py -q"""
import io
import json
import os
import sys
import urllib.error
import zipfile
from datetime import date, datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind.longterm import references as rf  # noqa: E402

N = 24 * 10
T = pd.date_range("2019-03-01", periods=N, freq="h")
U = 4 + 2 * np.sin(np.arange(N) / 9)
V = -3 + np.cos(np.arange(N) / 7)
SPEED, FROM = np.hypot(U, V), (270 - np.degrees(np.arctan2(V, U))) % 360              # the direction by the textbook's other formula


def era5_csv(path, points=((45.25, 10.75),), names=("u100", "v100"), extra=True):
    """In the shape of Copernicus' point time series: valid_time, the components, temperature, pressure, latitude, longitude."""
    rows = [pd.DataFrame({"valid_time": T, names[0]: U + 0.1 * k, names[1]: V, **({"t2m": 293.15, "sp": 85000.0} if extra else {}), "latitude": la, "longitude": lo})
            for k, (la, lo) in enumerate(points)]
    pd.concat(rows).to_csv(path, index=False)
    return path


def test_era5_from_copernicus_as_csv_and_in_its_zip(tmp_path):
    f = era5_csv(tmp_path / "reanalysis-era5-single-levels-timeseries-sfc.csv")
    r = rf.read(f, near=(45.2, 10.8))
    assert r.name == "ERA5 at 100 m" and r.height_m == 100 and (r.lat, r.lon) == (45.25, 10.75) and r.step_h == 1.0
    assert r.table["ws"].to_numpy() == pytest.approx(SPEED) and r.table["wd"].to_numpy() == pytest.approx(FROM)
    assert r.table["t2m_c"].iloc[0] == pytest.approx(20) and r.table["ps_kpa"].iloc[0] == pytest.approx(85)
    assert r.licence == "CC BY 4.0" and "10.24381/1cf1ad76" in r.credit and not r.notes
    z = tmp_path / "download.zip"
    with zipfile.ZipFile(z, "w") as a:
        a.write(f, f.name)
        a.writestr("waves.csv", "valid_time,swh,latitude,longitude\n" + "\n".join(f"{t},1.0,45.5,10.5" for t in T))        # waves come in a file of their own
    assert rf.read(z).table["ws"].to_numpy() == pytest.approx(SPEED)
    assert any("km from the mast" in n for n in rf.read(f, near=(-12.0, 31.0)).notes)
    both = pd.read_csv(f).assign(u10=U / 2, v10=V / 2)
    both.to_csv(tmp_path / "both.csv", index=False)
    assert rf.read(tmp_path / "both.csv").height_m == 100 and rf.read(tmp_path / "both.csv", height_m=10).table["ws"].to_numpy() == pytest.approx(SPEED / 2)


def test_several_points_need_the_masts_position(tmp_path):
    f = era5_csv(tmp_path / "area.csv", points=((45.25, 10.75), (45.5, 10.75), (45.25, 11.0)))
    with pytest.raises(ValueError, match="3 locations"):
        rf.read(f)
    r = rf.read(f, near=(45.45, 10.7))
    assert (r.lat, r.lon) == (45.5, 10.75) and r.table["ws"].to_numpy() == pytest.approx(np.hypot(U + 0.1, V)) and "nearest the mast" in r.notes[0]


def test_era5_land_is_told_from_era5_where_the_file_allows_it(tmp_path):
    land = rf.read(era5_csv(tmp_path / "a.csv", points=((45.3, 10.7),), names=("u10", "v10")))
    assert land.name == "ERA5-Land at 10 m" and "10.24381/ee82e357" in land.credit and any("10 m only" in n for n in land.notes)
    assert rf.read(era5_csv(tmp_path / "b.csv", points=((45.25, 10.75),), names=("u10", "v10"))).name == "ERA5 at 10 m"
    both = rf.read(era5_csv(tmp_path / "c.csv", points=((45.5, 10.5),), names=("u10", "v10")))
    assert both.name == "ERA5 or ERA5-Land at 10 m" and "does not say" in both.notes[0]


def test_netcdf_new_old_and_packed(tmp_path):
    xr = pytest.importorskip("xarray")
    lat, lon = np.array([45.5, 45.25]), np.array([10.5, 10.75, 11.0])
    grid = lambda a, k: np.broadcast_to(a[:, None, None], (N, 2, 3)) + k * np.arange(6).reshape(2, 3)  # noqa: E731
    new = xr.Dataset({"u100": (("valid_time", "latitude", "longitude"), grid(U, 0.1)), "v100": (("valid_time", "latitude", "longitude"), grid(V, 0.0)),
                      "t2m": (("valid_time", "latitude", "longitude"), grid(np.full(N, 293.15), 0))}, {"valid_time": T, "latitude": lat, "longitude": lon})
    new.to_netcdf(tmp_path / "new.nc", engine="h5netcdf")
    r = rf.read(tmp_path / "new.nc", near=(45.27, 10.77))
    assert (r.lat, r.lon) == (45.25, 10.75) and r.table["ws"].to_numpy() == pytest.approx(np.hypot(U + 0.4, V)) and "6 grid points" in r.notes[0]
    assert r.table["wd"].iloc[0] == pytest.approx((270 - np.degrees(np.arctan2(V[0], U[0] + 0.4))) % 360) and r.table["t2m_c"].iloc[5] == pytest.approx(20)
    with pytest.raises(ValueError, match="6 grid points"):
        rf.read(tmp_path / "new.nc")
    with zipfile.ZipFile(tmp_path / "new.zip", "w") as a:
        a.write(tmp_path / "new.nc", "data_stream-oper_stepType-instant.nc")
    assert len(rf.read(tmp_path / "new.zip", near=(45.27, 10.77)).table) == N
    # the older files: netCDF 3, numbers packed as short integers, longitudes from 0 to 360, final and preliminary data side by side
    exp = np.full((N, 2, 1, 1), np.nan)
    exp[:200, 0, 0, 0], exp[200:, 1, 0, 0] = U[:200], U[200:]
    w = np.full_like(exp, np.nan)
    w[:200, 0, 0, 0], w[200:, 1, 0, 0] = V[:200], V[200:]
    old = xr.Dataset({"u100": (("time", "expver", "latitude", "longitude"), exp), "v100": (("time", "expver", "latitude", "longitude"), w)},
                     {"time": T, "expver": [1, 5], "latitude": [45.25], "longitude": [290.0]})
    pack = {"dtype": "i2", "scale_factor": 0.001, "add_offset": 0.0, "_FillValue": -32767}
    old.to_netcdf(tmp_path / "old.nc", engine="scipy", format="NETCDF3_64BIT", encoding={"u100": pack, "v100": pack})
    r = rf.read(tmp_path / "old.nc")
    assert r.lon == -70.0 and len(r.table) == N and r.table["ws"].to_numpy() == pytest.approx(SPEED, abs=0.002)
    (tmp_path / "x.grib").write_bytes(b"GRIB" + bytes(100))
    with pytest.raises(ValueError, match="GRIB"):
        rf.read(tmp_path / "x.grib")


def power(utc=True, n=N, start="2019-03-01", lon=69.04, daily=False):
    t = pd.date_range(start, periods=n, freq="D" if daily else "h")
    keys = t.strftime("%Y%m%d" if daily else "%Y%m%d%H")
    return {"geometry": {"coordinates": [lon, 25.8, 23.8]}, "header": {"time_standard": "UTC" if utc else "LST"},
            "properties": {"parameter": {"WS50M": {k: 5 + i % 7 for i, k in enumerate(keys)}, "WD50M": {k: float(i % 360) for i, k in enumerate(keys)}, "T2M": {k: 20.0 for k in keys}}}}


def test_nasa_power_hourly_in_utc_and_in_its_solar_time(tmp_path):
    j = power()
    j["properties"]["parameter"]["WS50M"]["2019030103"] = -999.0
    (tmp_path / "a.json").write_text(json.dumps(j))
    r = rf.read(tmp_path / "a.json")
    assert r.table.index[0] == pd.Timestamp("2019-03-01") and len(r.table) == N - 1 and pd.Timestamp("2019-03-01 03:00") not in r.table.index
    assert (r.height_m, r.elevation_m, r.licence) == (50.0, 23.8, "public domain (NASA)")
    (tmp_path / "b.json").write_text(json.dumps(power(utc=False)))
    s = rf.read(tmp_path / "b.json")                                                  # 69.04 E: solar time is five hours ahead
    assert s.table.index[0] == pd.Timestamp("2019-02-28 19:00") and "moved by -5 hours" in s.notes[0]
    head = ("-BEGIN HEADER-\nNASA/POWER Source Native Resolution Hourly Data \nDates (month/day/year): 03/01/2019 through 03/10/2019 in {}\nLocation: Latitude  25.8   Longitude 69.04 \n"
            "Elevation from MERRA-2: Average for 0.5 x 0.625 degree lat/lon region = 23.82 meters\n-END HEADER-\nYEAR,MO,DY,HR,WS50M,WD50M\n")
    body = "".join(f"{t.year},{t.month},{t.day},{t.hour},{5 + i % 7},{i % 360}\n" for i, t in enumerate(T))
    for zone, first in (("UTC", "2019-03-01 00:00"), ("LST", "2019-02-28 19:00")):
        (tmp_path / "c.csv").write_text(head.format(zone) + body)
        c = rf.read(tmp_path / "c.csv")
        assert c.table.index[0] == pd.Timestamp(first) and c.table["ws"].iloc[1] == 6 and (c.lat, c.elevation_m) == (25.8, 23.82)
    (tmp_path / "d.json").write_text(json.dumps(power(utc=False, daily=True)))
    d = rf.read(tmp_path / "d.json")
    assert d.step_h == 24 and d.day_offset_h == 5 and d.table.index[0] == pd.Timestamp("2019-03-01")
    (tmp_path / "m.json").write_text(json.dumps({"geometry": {"coordinates": [1, 1, 1]}, "properties": {"parameter": {"WS50M": {"201901": 5.0}}}}))
    with pytest.raises(ValueError, match="monthly values"):
        rf.read(tmp_path / "m.json")


def test_a_second_mast_and_a_table_of_your_own(tmp_path):
    t = pd.date_range("2019-03-01", periods=N * 6, freq="10min")
    pd.DataFrame({"Timestamp": t, "ws_80m": 8.0, "sd_80m": 1.0, "ws_60m": 7.0, "wd_78m": 90.0, "wd_58m": 80.0}).to_csv(tmp_path / "timeseries_by_height.csv", index=False)
    r = rf.read(tmp_path / "timeseries_by_height.csv", utc_offset_h=3)
    assert r.kind == "second mast" and r.height_m == 80 and r.table["ws"].iloc[0] == 8 and r.table["wd"].iloc[0] == pytest.approx(90) and r.table.index[0] == pd.Timestamp("2019-02-28 21:00")
    assert rf.read(tmp_path / "timeseries_by_height.csv", height_m=60).table["wd"].iloc[0] == pytest.approx(80)
    with pytest.raises(ValueError, match="no wind speed at 100 m. Its heights are: 60, 80"):
        rf.read(tmp_path / "timeseries_by_height.csv", height_m=100)
    own = tmp_path / "station.csv"
    pd.DataFrame({"time": T.tz_localize("Africa/Nairobi").astype(str), "wind_speed": SPEED, "wind_direction": FROM}).to_csv(own, index=False)
    r = rf.read(own, name="Airport")
    assert r.name == "Airport" and r.table.index[0] == pd.Timestamp("2019-02-28 21:00") and r.table["ws"].to_numpy() == pytest.approx(SPEED)      # the zone in the file counts
    assert "yours to check" in r.licence
    pd.DataFrame({"time": T, "vv": SPEED}).to_csv(own, index=False)
    with pytest.raises(ValueError, match="Name the column"):
        rf.read(own)
    assert rf.read(own, column="VV", utc_offset_h=2).table.index[0] == pd.Timestamp("2019-02-28 22:00")


def test_doubtful_files_are_refused(tmp_path):
    f = tmp_path / "x.csv"
    pd.DataFrame({"time": T, "wind_speed": SPEED - 20}).to_csv(f, index=False)
    with pytest.raises(ValueError, match="negative"):
        rf.read(f)
    pd.concat([pd.DataFrame({"time": T, "wind_speed": SPEED}), pd.DataFrame({"time": T, "wind_speed": SPEED + 1})]).to_csv(f, index=False)
    with pytest.raises(ValueError, match="more than once"):
        rf.read(f)
    pd.concat([pd.DataFrame({"time": T, "wind_speed": SPEED})] * 2).to_csv(f, index=False)
    assert len(rf.read(f).table) == N                                                  # the same record twice is one record
    pd.DataFrame({"time": T[:20], "wind_speed": SPEED[:20]}).to_csv(f, index=False)
    with pytest.raises(ValueError, match="too few"):
        rf.read(f)
    with pytest.raises(ValueError, match="not found"):
        rf.read(tmp_path / "nothing.csv")


def test_the_download_keeps_what_it_has_and_goes_on_from_there(tmp_path, monkeypatch):
    asked = []

    def answer(req, timeout=0):
        url = req.full_url
        y = int(url.split("start=")[1][:4])
        asked.append(y)
        assert "time-standard=UTC" in url and "temporal/hourly" in url
        if y == 2020 and asked.count(2020) == 1:
            raise urllib.error.URLError("the line went dead")
        return io.BytesIO(json.dumps(power(start=f"{y}-01-01", n=100)).encode())
    monkeypatch.setattr(rf.urllib.request, "urlopen", answer)
    kw = {"today": date(2022, 5, 1), "log": lambda m: None}
    with pytest.raises(ValueError, match="1 years are kept"):
        rf.fetch_power(25.8, 69.04, 2019, 2022, tmp_path, **kw)
    r = rf.fetch_power(25.8, 69.04, 2019, 2022, tmp_path, **kw)
    assert asked == [2019, 2020, 2020, 2021, 2022] and len(r.table) == 400
    rf.fetch_power(25.8, 69.04, 2019, 2022, tmp_path, **kw)
    assert asked[5:] == [2022]                                                         # only the year that is still running
    with pytest.raises(ValueError, match="starts in 2001"):
        rf.fetch_power(25.8, 69.04, 1990, 1999, tmp_path, **kw)


def test_no_gpl_reader_is_imported():
    text = (Path(rf.__file__)).read_text(encoding="utf-8")
    assert "omfiles" not in text and "Copernicus" in rf.ERA5_HOW and "100m u-component of wind" in rf.ERA5_HOW


def test_the_first_days_of_a_year(tmp_path, monkeypatch):
    """On 1 January 2027 NASA POWER answered with no hour of 2027 and with the last weeks of 2026 empty. The year that had just ended was then kept as
    if it were whole, and the year that had just begun stopped the tool."""
    asked, late = [], [True]

    def answer(req, timeout=0):
        y = int(req.full_url.split("start=")[1][:4])
        asked.append(y)
        t = pd.date_range(f"{y}-01-01", f"{y}-12-31 23:00", freq="h")
        ws = {k: -999.0 if late[0] and y == 2026 and k >= "20261210" else 6.0 for k in t.strftime("%Y%m%d%H")} if y < 2027 else {}
        return io.BytesIO(json.dumps({"geometry": {"coordinates": [42.8, 9.7, 1747.0]}, "header": {"time_standard": "UTC"}, "properties": {"parameter": {"WS50M": ws}}}).encode())
    monkeypatch.setattr(rf.urllib.request, "urlopen", answer)
    said = []
    r = rf.fetch_power(9.7, 42.8, 2025, 2027, tmp_path, today=date(2027, 1, 1), log=said.append)
    assert r.table.index[-1] == pd.Timestamp("2026-12-09 23:00") and any("nothing of 2027 yet" in s for s in said)
    asked.clear()
    late[0] = False
    for f in tmp_path.glob("*.json"):
        os.utime(f, (datetime(2027, 1, 1, 12).timestamp(),) * 2)
    r = rf.fetch_power(9.7, 42.8, 2025, 2026, tmp_path, today=date(2027, 3, 1))
    assert asked == [2026] and r.table.index[-1] == pd.Timestamp("2026-12-31 23:00")            # the whole year is not asked for again, the other one is
    asked.clear()
    rf.fetch_power(9.7, 42.8, 2025, 2026, tmp_path, today=date(2027, 3, 2))
    assert asked == []
