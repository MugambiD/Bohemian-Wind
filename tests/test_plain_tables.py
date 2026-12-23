"""A mast that comes as a plain table gives the same results as the same mast read from its own files, whatever program
or language wrote the table; and what the reader is not sure of, it says."""
import io
import lzma

import numpy as np
import pandas as pd
import pytest

from bohemian_wind import demos, intake, mastdata, toolbox
from bohemian_wind.loggers import esmap, plain
from bohemian_wind.loggers import toa5_mast as tm

quiet = lambda m: None  # noqa: E731
SITE = demos.DATA / "zambia-mpika" / "data"
STAT = {"Avg": "", "Std": " SD", "Max": " Max", "Min": " Min"}


@pytest.fixture(scope="module")
def mpika(tmp_path_factory):
    """(folder with the published files, the same records as a frame, its sensors' published names)."""
    d = tmp_path_factory.mktemp("mpika")
    for f in SITE.iterdir():
        (d / f.name.removesuffix(".xz")).write_bytes(lzma.decompress(f.read_bytes()) if f.suffix == ".xz" else f.read_bytes())
    info, frame = esmap.read_esmap(next(d.glob("*.csv")))
    return d, frame, {c["read_as"]: c["esmap_column"] for c in info["column_map"]}


def spoken(frame, names):
    """The columns as Windographer or a colleague would name them."""
    out = {}
    for c in frame.columns:
        base, _, stat = c.rpartition("_")
        if base not in names:
            continue
        kind, h = base.split("_")[0].rstrip("0123456789"), base.split("_")[1][:-1]
        boom = names[base].rstrip("0123456789.") if kind == "V" else ""
        word, unit = {"V": ("Speed", "m/s"), "D": ("Direction", "°"), "TA": ("Temperature", "°C"), "PA": ("Pressure", "mbar"), "RH": ("Relative humidity", "%")}[kind]
        out[f"{word} {h} m{' ' + boom if boom else ''}{STAT[stat]} [{unit}]"] = frame[c]
    return pd.DataFrame(out, index=frame.index)


def analysed(folder, out):
    r = toolbox.run("mast", {"data": str(folder)}, out=out, log=quiet)["result"]["data"]
    return {k: r[k] for k in ("records", "recovery_pct", "top_height_m", "mean_ws", "momm_ws", "shear_alpha", "ti15", "density", "weibull_A", "weibull_k")}


@pytest.fixture(scope="module")
def published(mpika, tmp_path_factory):
    return analysed(mpika[0], tmp_path_factory.mktemp("published"))


@pytest.mark.parametrize("form", ["windographer", "german excel"])
def test_a_whole_analysis_is_the_same_from_a_plain_table(mpika, published, tmp_path, form):
    d = spoken(mpika[1], mpika[2])
    if form == "windographer":
        text = "Latitude = -11.9\nLongitude = 31.4\nTime zone: UTC+2\n\n" + d.rename_axis("Date/Time").to_csv(sep="\t", date_format="%Y-%m-%d %H:%M")
        raw = text.encode("utf-8")
    else:
        raw = d.rename_axis("Datum/Uhrzeit").to_csv(sep=";", decimal=",", date_format="%d.%m.%Y %H:%M").encode("cp1252")
    (tmp_path / "t").mkdir()
    (tmp_path / "t" / "mast.csv").write_bytes(raw)
    got, want = analysed(tmp_path / "t", tmp_path / "out"), dict(published)
    assert got.pop("density") == pytest.approx(want.pop("density"), rel=1e-5)          # the published files carry the site's elevation, the table does not
    assert got == pytest.approx(want, rel=1e-9)


# ---------- names, units, times ----------

N = 3000
T = pd.date_range("2024-01-01", periods=N, freq="10min")
WS = np.round(np.random.default_rng(3).gamma(6.0, 1.2, N), 2)
WD = np.round(np.random.default_rng(4).uniform(0, 359, N), 0)


def table(tmp_path, d: pd.DataFrame, above: str = "", name: str = "mast.csv", **kw):
    f = tmp_path / name
    f.write_text(above + d.to_csv(index=False, **kw), encoding="utf-8")
    return f


@pytest.mark.parametrize("cup, spread, vane", [("ws_80m", "sd_80m", "wd_78m"), ("Speed 80m [m/s]", "Speed 80m SD [m/s]", "Direction 78m [°]"), ("WS80_Avg", "WS80_Std", "WD78_Avg"), ("Wind speed 80 m (m/s)", "Wind speed 80 m StdDev (m/s)", "Wind direction 78 m (deg)"),
                                              ("Anemometer 80.0m;avg [m/s]", "Anemometer 80.0m;std [m/s]", "Wind Vane 78.0m;avg [°]"), ("V80_mean", "V80_stdev", "D78_mean"), ("80 m Wind Speed", "80 m Wind Speed Std Dev", "78 m Wind Direction"), ("Windgeschwindigkeit 80 m Mittelwert", "Windgeschwindigkeit 80 m Stabw", "Windrichtung 78 m Mittelwert")])
def test_the_names_people_use_are_understood(tmp_path, cup, spread, vane):
    f = table(tmp_path, pd.DataFrame({"Timestamp": T, cup: WS, spread: WS * 0.1, vane: WD}))
    assert plain.looks_like_plain(f) and tm.text_reader(f) is plain.read_plain
    info, d = plain.read_plain(f)
    assert d["V1_80m_Avg"].tolist() == WS.tolist() and d["V1_80m_Std"].to_numpy() == pytest.approx(WS * 0.1) and d["D1_78m_Avg"].tolist() == WD.tolist()
    assert info["table"] == "10 min" and cup in info["notes"][0]


@pytest.mark.parametrize("unit, factor", [("km/h", 3.6), ("mph", 1 / 0.44704), ("knots", 1 / 0.514444)])
def test_units_are_turned_and_told(tmp_path, unit, factor):
    in_name = plain.read_plain(table(tmp_path, pd.DataFrame({"time": T, f"ws_80m [{unit}]": WS * factor})))
    assert in_name[1]["V1_80m_Avg"].to_numpy() == pytest.approx(WS) and any(unit in n and "m/s" in n for n in in_name[0]["notes"])
    d = pd.DataFrame({"time": T.strftime("%Y-%m-%d %H:%M"), "ws_80m": WS * factor, "temp_10m": 68.0})
    below = pd.concat([pd.DataFrame([{"time": "", "ws_80m": unit, "temp_10m": "°F"}]), d])
    got = plain.read_plain(table(tmp_path, below, name="below.csv"))[1]
    assert got["V1_80m_Avg"].to_numpy() == pytest.approx(WS) and got["TA1_10m_Avg"].iloc[0] == pytest.approx(20.0)


def test_speeds_that_are_no_metres_a_second_are_refused(tmp_path):
    with pytest.raises(ValueError, match="no m/s"):
        plain.read_plain(table(tmp_path, pd.DataFrame({"time": T, "ws_80m": WS * 3.6})))


def test_two_cups_at_one_height_keep_apart_and_their_booms_are_read(tmp_path):
    info, d = plain.read_plain(table(tmp_path, pd.DataFrame({"time": T, "WS 80m NW": WS, "WS 80m SE": WS * 0.98, "WS 80m NW SD": WS * 0.1, "WS 60m 0deg": WS * 0.9})))
    assert d["V1_80m_Avg"].tolist() == WS.tolist() and "V1_80m_Std" in d and "V2_80m_Std" not in d
    assert {c["read_as"]: c["boom_deg"] for c in info["column_map"] if c["boom_deg"] is not None} == {"V1_80m": 315.0, "V2_80m": 135.0, "V3_60m": 0.0}


def test_date_and_time_in_two_columns_codes_for_missing_and_turbulence_intensity(tmp_path):
    d = pd.DataFrame({"Date": T.strftime("%d/%m/%Y"), "Time": T.strftime("%H:%M"), "ws_80m": np.where(np.arange(N) % 10 == 0, 9999, WS), "TI 80m [%]": 12.0, "Rain": 0.0, "Zzz": 1.0})
    info, got = plain.read_plain(table(tmp_path, d))
    assert (got.index == T).all() and got["V1_80m_Avg"].isna().sum() == N // 10
    assert got["V1_80m_Std"].dropna().to_numpy() == pytest.approx(0.12 * got["V1_80m_Avg"].dropna().to_numpy())
    said = " ".join(info["notes"])
    assert "300 values such as 999" in said and "not understood and left out: Zzz" in said and "known and not used: Rain" in said


def test_a_name_without_a_height_is_settled_by_a_file_beside_the_table(tmp_path):
    f = table(tmp_path, pd.DataFrame({"time": T, "Ch1Avg": WS, "Ch1SD": WS * 0.1, "Ch7Avg": WD}))
    assert not plain.looks_like_plain(f)
    (tmp_path / "columns.csv").write_text("column,kind,height_m,statistic,boom_deg\nCh1Avg,wind speed,80,mean,315\nCh1SD,wind speed,80,standard deviation,\nCh7Avg,wind direction,78,mean,\n", encoding="utf-8")
    assert plain.looks_like_plain(f) and not plain.looks_like_plain(tmp_path / "columns.csv")
    info, d = plain.read_plain(f)
    assert d["V1_80m_Avg"].tolist() == WS.tolist() and "V1_80m_Std" in d and d["D1_78m_Avg"].tolist() == WD.tolist()
    assert intake.detect(tmp_path)["format"] == "plain"


def test_a_height_that_is_missing_is_named_and_never_guessed(tmp_path):
    info, d = plain.read_plain(table(tmp_path, pd.DataFrame({"time": T, "ws_80m": WS, "Wind speed top": WS, "WS1": WS})))
    assert list(d) == ["V1_80m_Avg"] and any("gives no height: Wind speed top, WS1" in n for n in info["notes"])


# ---------- folders ----------

def test_monthly_tables_are_one_mast_and_two_masts_are_refused(tmp_path):
    d = pd.DataFrame({"time": T, "ws_80m": WS, "ws_60m": WS * 0.95, "wd_78m": WD})
    a = tmp_path / "a"
    a.mkdir()
    table(a, d[:1500], name="Ridge_2024-01.csv")
    table(a, d[1400:], name="Ridge_2024-02.csv")
    m = mastdata.open_mast(a, tmp_path / "w", log=quiet)
    assert len(m.ds.data) == N and m.duplicates == 100 and m.format == "Plain table (CSV)"
    table(a, d, name="Valley.csv")
    with pytest.raises(mastdata.MastError, match="more than one station"):
        mastdata.open_mast(a, tmp_path / "w", log=quiet)


def test_a_table_beside_the_loggers_own_files_changes_nothing(mpika, tmp_path):
    import shutil
    d = tmp_path / "both"
    shutil.copytree(mpika[0], d)
    table(d, pd.DataFrame({"time": T, "ws_80m": WS}), name="my own summary.csv")
    det = intake.detect(d)
    assert det["format"] == "esmap" and not det["mixed"]
    m = mastdata.open_mast(d, tmp_path / "w", log=quiet)
    assert len(m.ds.data) == len(mpika[1])


@pytest.mark.parametrize("text", ["name,lat,lon\nT01,-5,35\n", "time,mw\n2024-01-01 00:00,3\n", "item,quantity\nroad,5\n", "", "wind speed 80 m\n5\n"])
def test_other_tables_are_not_taken_for_a_mast(tmp_path, text):
    (tmp_path / "x.csv").write_text(text, encoding="utf-8")
    assert not plain.looks_like_plain(tmp_path / "x.csv")


def test_a_long_table_reads_in_a_few_seconds(tmp_path):
    import time
    n = 157_000
    d = pd.DataFrame({"time": pd.date_range("2021-01-01", periods=n, freq="10min")} | {f"ws_{h}m{k}": np.resize(WS, n) for h in (80, 60, 40, 20) for k in ("", " sd", " max", " min")})
    buf = io.StringIO()
    d.to_csv(buf, index=False, sep=";", decimal=",")
    (tmp_path / "long.csv").write_text(buf.getvalue(), encoding="utf-8")
    t0 = time.time()
    _, got = plain.read_plain(tmp_path / "long.csv")
    assert len(got) == n and time.time() - t0 < 30


# ---------- Excel, and what is said when a table cannot be read ----------

def test_an_excel_workbook_reads_like_its_csv(tmp_path):
    import openpyxl
    d = pd.DataFrame({"Date/Time": T, "Speed 80 m [m/s]": WS, "Speed 80 m SD [m/s]": np.round(WS * 0.1, 3), "Direction 78 m [°]": WD})
    book = openpyxl.Workbook()
    book.active.append(["Notes on the mast"])
    sheet = book.create_sheet("Data")
    sheet.append(["Mast Ridge"])
    sheet.append(list(d.columns))
    for r in d.itertuples(index=False):
        sheet.append([r[0].to_pydatetime(), *r[1:]])
    x = tmp_path / "x"
    x.mkdir()
    book.save(x / "Ridge.xlsx")
    c = plain.read_plain(table(tmp_path, d))[1]
    e = plain.read_plain(x / "Ridge.xlsx")[1]
    pd.testing.assert_frame_equal(c, e, check_freq=False)
    assert intake.detect(x)["format"] == "plain"


def test_a_table_without_heights_is_told_what_is_missing(tmp_path):
    table(tmp_path, pd.DataFrame({"time": T, "Ch1Avg": WS, "Ch1SD": WS * 0.1}))
    with pytest.raises(mastdata.MastError, match=r"columns Ch1Avg, Ch1SD, and none of them names a mean wind speed with its height.*columns\.csv"):
        mastdata.open_mast(tmp_path, tmp_path / "w", log=quiet)
