"""The CSV of open-meteo.com as it is downloaded: three lines about the place, then the table with its units (found on 30 December 2026:
the easiest way to get ERA5 was the one file the program did not read)."""
import numpy as np
import pandas as pd
import pytest

from bohemian_wind import longterm
from bohemian_wind.intake import summary
from bohemian_wind.longterm import open_meteo, references

T = pd.date_range("2015-01-01", "2018-12-31 23:00", freq="h")
RNG = np.random.default_rng(5)
WS = np.round(7.0 + 2.0 * np.sin(np.arange(len(T)) * 2 * np.pi / 8766.0) + RNG.normal(0, 1, len(T)).clip(-3, 3), 2)
WD = RNG.integers(0, 360, len(T))


def plain(path, ws=WS, t=T):
    pd.DataFrame({"time": t.strftime("%Y-%m-%d %H:%M"), "wind_speed_100m": ws, "wind_direction_100m": WD[:len(t)]}).to_csv(path, index=False)
    return path


def meteo(path, unit="m/s", factor=1.0, offset_h=0, head="latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation", place="9.75,42.75,1921.0,{s},GMT,GMT", daily=False):
    local = T + pd.Timedelta(hours=offset_h)
    rows = "\n".join(f"{t:%Y-%m-%dT%H:%M},{w * factor:.4f},{d},{20.5},{806.7}" for t, w, d in zip(local, WS, WD))
    path.write_text(f"{head}\n{place.format(s=offset_h * 3600)}\n\ntime,wind_speed_100m ({unit}),wind_direction_100m (°),temperature_2m (°C),surface_pressure (hPa)\n{rows}\n"
                    + ("\ntime,wind_speed_10m_max (m/s)\n2015-01-01,9.9\n" if daily else ""), encoding="utf-8")
    return path


@pytest.mark.parametrize("how", [{}, {"unit": "km/h", "factor": 3.6}, {"unit": "mp/h", "factor": 1 / 0.44704}, {"unit": "kn", "factor": 1 / 0.514444}, {"offset_h": 3}, {"daily": True}], ids=["m/s", "km/h", "mph", "knots", "local time", "with a daily table"])
def test_every_reader_takes_it_as_the_plain_table(tmp_path, how):
    a, b = plain(tmp_path / "plain.csv"), meteo(tmp_path / "from the site.csv", **how)
    (s, _), (s2, what) = longterm.read_reference_file(a), longterm.read_reference_file(b)
    assert list(s.index) == list(s2.index) and np.allclose(s, s2, atol=2e-4) and "open-meteo.com" in what and "9.75, 42.75" in what
    r, r2 = references.read(a), references.read(b)
    assert r.table.index.equals(r2.table.index) and np.allclose(r.table["ws"], r2.table["ws"], atol=2e-4) and np.array_equal(r.table["wd"], r2.table["wd"])
    assert r2.height_m == 100.0 and (r2.lat, r2.lon) == (9.75, 42.75) and r2.table["ps_kpa"].iloc[0] == pytest.approx(80.67) and r2.table["t2m_c"].iloc[0] == pytest.approx(20.5)
    assert r2.licence == "CC BY 4.0" and "Open-Meteo" in r2.credit and any("does not say which model" in n for n in r2.notes)
    d, d2 = summary.read_directions(a), summary.read_directions(b)
    assert np.allclose(d["ws"], d2["ws"], atol=2e-4) and np.array_equal(d["wd"], d2["wd"])


def test_what_the_program_does_not_know_is_refused_in_words(tmp_path):
    with pytest.raises(ValueError, match="furlong"):
        open_meteo.frame(meteo(tmp_path / "a.csv", unit="furlong/h").read_text(encoding="utf-8"), "a.csv")
    f = tmp_path / "head.csv"
    f.write_text("latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation\n9.75,42.75,1921.0,0,GMT,GMT\n", encoding="utf-8")
    with pytest.raises(ValueError, match="no table under it"):
        longterm.read_reference_file(f)
    assert not open_meteo.is_one("time,latitude,longitude,utc_offset_seconds\n") and not open_meteo.is_one("") and not open_meteo.is_one("valid_time,u100,v100,latitude,longitude\n")


def test_of_several_places_the_nearest_is_taken_where_the_mast_is_known(tmp_path):
    n = 24 * 90
    head = "location_id,latitude,longitude,elevation,utc_offset_seconds,timezone,timezone_abbreviation\n0,9.75,42.75,1921.0,0,GMT,GMT\n1,10.5,43.5,1500.0,0,GMT,GMT\n"
    rows = [f"{i},{t:%Y-%m-%dT%H:%M},{w + i:.2f},{d}" for i in (0, 1) for t, w, d in zip(T[:n], WS, WD)]
    f = tmp_path / "two.csv"
    f.write_text(head + "\nlocation_id,time,wind_speed_100m (m/s),wind_direction_100m (°)\n" + "\n".join(rows) + "\n", encoding="utf-8")
    r = references.read(f, near=(10.4, 43.4))
    assert (r.lat, r.lon) == (10.5, 43.5) and np.allclose(r.table["ws"], WS[:n] + 1, atol=1e-6)
    with pytest.raises(ValueError, match="2 locations"):
        references.read(f)
