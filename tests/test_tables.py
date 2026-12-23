"""One reader for every table a person makes: the same numbers from a British, German or Unicode file, dates that say
whether the day or the month comes first, and nothing left out without a word."""
import csv
import io
import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from bohemian_wind import demo, tables, toolbox
from bohemian_wind.environment import buildings, constraints

quiet = lambda m: None  # noqa: E731
ROWS = [["name", "lat", "lon", "hub_m"], ["T01", "-5.0012", "35.25", "120"], ["T02", "-5.5", "35.125", "119.5"], ["Hügel", "-5.25", "35.5", "120"]]


def write(path: Path, rows, sep=",", comma=False, enc="utf-8") -> Path:
    b = io.StringIO()
    csv.writer(b, delimiter=sep, lineterminator="\r\n").writerows([[c.replace(".", ",") if comma and any(x.isdigit() for x in c) and "." in c else c for c in r] for r in rows])
    path.write_bytes(b.getvalue().encode(enc))
    return path


FORMS = [(",", False, "utf-8"), (",", False, "utf-8-sig"), (";", False, "utf-8"), (";", True, "utf-8"), (";", True, "cp1252"), ("\t", False, "utf-16"), ("\t", True, "utf-16")]


@pytest.mark.parametrize("sep, comma, enc", FORMS)
def test_the_same_table_in_every_form_gives_the_same_rows(tmp_path, sep, comma, enc):
    f = write(tmp_path / "t.csv", ROWS, sep, comma, enc)
    assert tables.cells(tables.text_of(f)) == ROWS
    d = pd.read_csv(tables.source(f))
    assert d["lat"].tolist() == [-5.0012, -5.5, -5.25] and d["hub_m"].tolist() == [120, 119.5, 120]
    assert [(p.name, p.coords[0]) for p in constraints.read_features(f)] == [("T01", (-5.0012, 35.25)), ("T02", (-5.5, 35.125)), ("Hügel", (-5.25, 35.5))]


def test_a_plain_file_passes_letter_for_letter(tmp_path):
    text = '# a remark, with a comma\nname,note\nT01,"a; b, c"\n\n'
    (tmp_path / "t.csv").write_text(text, encoding="utf-8", newline="")
    assert tables.text_of(tmp_path / "t.csv") == text
    assert tables.source(tmp_path / "t.csv") == tmp_path / "t.csv"


def test_thousands_dates_words_and_lists_are_not_taken_for_decimals():
    got = tables.cells("name;cost;date;months;text\nA;1.234,5;31.12.2026;6,7;see 1,2 and 3\nB;-0,5;1.1.2027;1,12;12,5 %\n")
    assert got[1] == ["A", "1234.5", "31.12.2026", "6,7", "see 1,2 and 3"]
    assert got[2][:4] == ["B", "-0.5", "1.1.2027", "1,12"]


def test_a_file_with_points_before_its_decimals_keeps_its_commas():
    assert tables.cells("a;b\n1.5;1,234\n")[1] == ["1.5", "1,234"]


@pytest.mark.parametrize("text, want", [("net_mw\n12,5\n0,8\n13\n", [12.5, 0.8, 13.0]), ("net_mw\n12.5\n0.8\n", [12.5, 0.8]), ("mw\n0,125\n1,250\n", [0.125, 1.25]), ("mw\n12\n13\n", [12, 13])])
def test_one_column_is_never_cut_in_two(tmp_path, text, want):
    (tmp_path / "t.csv").write_text(text, encoding="utf-8")
    assert [float(r[0]) for r in tables.cells(tables.text_of(tmp_path / "t.csv"))[1:]] == want
    assert pd.read_csv(tables.source(tmp_path / "t.csv")).iloc[:, 0].tolist() == want


@pytest.mark.parametrize("text", ["12,5\n0,8\n", "mw\n1,250\n2,125\n"])
def test_a_column_that_can_be_read_in_two_ways_is_refused(text):
    with pytest.raises(tables.TableError, match="cannot be told"):
        tables.cells(text)


def test_a_generation_file_of_one_column_gives_the_same_energy_in_german(tmp_path):
    ex = toolbox.get("generation_vs_demand").example(tmp_path)
    d = pd.read_csv(ex["generation"])
    col = next(c for c in d.columns if c.endswith("_mw"))
    d[[col]].round(3).to_csv(tmp_path / "a.csv", index=False)
    d[[col]].round(3).to_csv(tmp_path / "b.csv", index=False, sep=";", decimal=",")
    a, b = (toolbox.run("generation_vs_demand", {**ex, "generation": str(tmp_path / f)}, out=tmp_path / f[0], log=quiet)["result"]["data"] for f in ("a.csv", "b.csv"))
    assert a == b


def test_an_excel_workbook_is_read_by_every_tool_like_a_csv(tmp_path):
    import openpyxl
    book = openpyxl.Workbook()
    book.active.title = "Empty"
    sheet = book.create_sheet("Positions")
    for r in [["name", "lat", "lon", "hub_m", None], ["T01", -5.0012, 35.25, 120, None], [None] * 5, ["T02", -5.5, 35.125, 119.5, None]]:
        sheet.append(r)
    book.save(tmp_path / "t.xlsx")
    assert tables.rows(tmp_path / "t.xlsx") == [{"name": "T01", "lat": "-5.0012", "lon": "35.25", "hub_m": "120"}, {"name": "T02", "lat": "-5.5", "lon": "35.125", "hub_m": "119.5"}]
    assert [p.coords[0] for p in constraints.read_features(tmp_path / "t.xlsx")] == [(-5.0012, 35.25), (-5.5, 35.125)]
    (tmp_path / "bad.xlsx").write_bytes(b"PK no workbook")
    with pytest.raises(tables.TableError, match="could not be opened as an Excel workbook"):
        tables.rows(tmp_path / "bad.xlsx")


def test_a_file_that_is_no_table_is_refused_in_plain_words(tmp_path):
    (tmp_path / "x.csv").write_bytes(bytes(range(256)) * 20)
    with pytest.raises(tables.TableError, match="not a text table"):
        tables.text_of(tmp_path / "x.csv")


# ---------- dates ----------

DAYS = pd.date_range("2024-01-01", periods=60 * 24, freq="h")


@pytest.mark.parametrize("form", ["%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M", "%d.%m.%Y %H:%M", "%d-%m-%Y %H:%M:%S"])
def test_the_column_itself_says_whether_the_day_or_the_month_comes_first(form):
    assert (pd.DatetimeIndex(tables.times(DAYS.strftime(form))) == DAYS).all()


@pytest.mark.parametrize("form", ["%d/%m/%Y %H:%M", "%m/%d/%Y %H:%M"])
def test_ten_days_that_could_be_read_both_ways_follow_the_even_series(form):
    t = DAYS[:240]
    assert (pd.DatetimeIndex(tables.times(t.strftime(form))) == t).all()


def test_dates_that_cannot_be_told_and_dates_that_are_mixed_are_refused():
    with pytest.raises(tables.TableError, match="two ways"):
        tables.times(["01/02/2024", "01/02/2024"])
    with pytest.raises(tables.TableError, match="some the month"):
        tables.times(["13/01/2024", "01/14/2024"])
    with pytest.raises(tables.TableError, match="plain numbers"):
        tables.times([1, 2, 3])
    with pytest.raises(tables.TableError, match="could not be read"):
        tables.times(["2024-01-01"] * 5 + ["soon"])


def test_the_clock_on_the_wall_is_kept_unless_utc_is_asked_for():
    assert tables.times(["2024-01-01 03:00+03:00"] * 2).iloc[0] == pd.Timestamp("2024-01-01 03:00")
    assert tables.times(["2024-01-01 03:00+03:00"] * 2, utc=True).iloc[0] == pd.Timestamp("2024-01-01 00:00")


# ---------- places ----------

def test_a_row_whose_place_cannot_be_read_is_named_and_never_left_out(tmp_path):
    f = tmp_path / "homes.csv"
    f.write_text("name,lat,lon\nNorth,-5.0,35.0\nSchool,-5.01,\nSouth,5 deg,35\n", encoding="utf-8")
    with pytest.raises(constraints.ConstraintError, match=r"School \(-5.01, empty\), South \(5 deg, 35\)"):
        constraints.read_features(f)


def square(lat, lon, half_deg, name):
    ring = [[lon - half_deg, lat - half_deg], [lon + half_deg, lat - half_deg], [lon + half_deg, lat + half_deg], [lon - half_deg, lat + half_deg], [lon - half_deg, lat - half_deg]]
    return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}


def homes(path, *feats) -> Path:
    point = {"type": "Feature", "properties": {"name": "House"}, "geometry": {"type": "Point", "coordinates": [35.0, -5.005]}}
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [point, *feats]}), encoding="utf-8")
    return path


def test_an_outline_in_a_homes_file_does_not_count_and_the_run_says_so(tmp_path):
    f = homes(tmp_path / "homes.geojson", square(-5.004, 35.004, 0.0001, "Barn house"), square(-5.02, 35.0, 0.001, "not a home"))
    (tmp_path / "t.csv").write_text("name,lat,lon\nT01,-5.0,35.0\n", encoding="utf-8")
    r = toolbox.run("noise", {"turbines": str(tmp_path / "t.csv"), "homes": str(f), "terrain": "flat"}, out=tmp_path / "o", log=quiet)["result"]
    assert [h["name"] for h in r["data"]["homes"]] == ["House"]
    assert "Barn house" in r["cautions"][0] and "not a home" not in r["cautions"][0]


def test_a_project_says_which_outlines_of_its_homes_file_do_not_count(tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    p.attach("receptors", homes(tmp_path / "homes.geojson", square(-5.004, 35.004, 0.0001, "Barn house")))
    with p.reports_at_end(quiet):
        for s in ("data", "longterm", "map", "layout", "environment"):
            p.run(s, log=quiet)
    assert any("Barn house" in w for w in p.result("layout")["warnings"])
    assert any("Barn house" in w for w in p.result("environment")["cautions"])


def test_a_turbine_written_twice_counts_once_and_the_run_says_so(tmp_path):
    (tmp_path / "h.csv").write_text("name,lat,lon\nHouse,-5.005,35.0\n", encoding="utf-8")
    (tmp_path / "one.csv").write_text("name,lat,lon\nT01,-5.0,35.0\n", encoding="utf-8")
    (tmp_path / "two.csv").write_text("name,lat,lon\nT01,-5.0,35.0\nT01 symbol,-5.0,35.0\n", encoding="utf-8")
    one, two = (toolbox.run("noise", {"turbines": str(tmp_path / f"{k}.csv"), "homes": str(tmp_path / "h.csv"), "terrain": "flat"}, out=tmp_path / k, log=quiet)["result"] for k in ("one", "two"))
    assert one["data"] == two["data"]
    assert "stands where another stands" in two["cautions"][0] and not any("stands where another" in c for c in one.get("cautions") or [])


# ---------- gaps ----------

def test_an_energy_that_rests_on_part_of_the_rows_says_so(tmp_path):
    ex = toolbox.get("production_tables").example(tmp_path)
    d = pd.read_csv(ex["generation"])
    out = next(c for c in d.columns if c.endswith("_mw"))
    d.loc[d.index % 4 == 0, [c for c in d.columns if c.endswith("_mw")]] = float("nan")
    d.to_csv(tmp_path / "gaps.csv", index=False)
    r = toolbox.run("production_tables", {**ex, "generation": str(tmp_path / "gaps.csv")}, out=tmp_path / "o", log=quiet)["result"]
    assert out and any(f"{(len(d) + 3) // 4:,} of the {len(d):,} rows" in c for c in r["cautions"])


def test_a_check_of_the_cups_with_hardly_any_records_gives_no_all_clear(tmp_path):
    (tmp_path / "t.csv").write_text("time,ws_80m,ws_60m\n2024-01-01 00:00,7,6.5\n", encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="1 records with two wind speeds"):
        toolbox.run("instrument_diagnostics", {"timeseries": str(tmp_path / "t.csv")}, out=tmp_path / "o", log=quiet)


def test_a_cost_that_stands_twice_letter_for_letter_is_told(tmp_path):
    from bohemian_wind.economics import costs
    row = "turbines,capital,,900000,MW,,quote,invented,2026-11,,,,,USD,2026\n"
    (tmp_path / "c.csv").write_text(",".join(costs.COLUMNS) + "\n" + row + row, encoding="utf-8")
    assert any("twice, letter for letter (turbines)" in n for n in costs.read(tmp_path / "c.csv").notes)


def test_a_problem_a_part_of_the_program_puts_in_words_reaches_the_user_as_words(tmp_path):
    ex = toolbox.get("layout_search").example(tmp_path)
    with pytest.raises(toolbox.ToolError, match="must be between 1 and"):
        toolbox.run("layout_search", {**ex, "capex_per_mw": 1e-6}, out=tmp_path / "o", log=quiet)
