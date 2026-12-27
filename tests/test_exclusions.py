"""Exclusions and corrections an engineer decides (bohemian_wind/exclusions.py): the layer after the automatic checks.

Checked against hand counts on an invented mast whose faults are known: what each line touches, the mean with and without
the layer, that the logger files and the logged columns stay as they are, that a run without a file is what it was, and
that a file with a mistake, or without a name, is refused with the line and the reason."""
import inspect
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_height_every_format as formats  # noqa: E402

from bohemian_wind import exclusions as ex  # noqa: E402
from bohemian_wind import intake, pipeline, qc, toolbox  # noqa: E402
from bohemian_wind.analysis import height_series  # noqa: E402
from bohemian_wind.points import Sensor  # noqa: E402
from bohemian_wind.sympro import Dataset  # noqa: E402

quiet = lambda *_: None  # noqa: E731
HEAD = ",".join(ex.COLUMNS)


def mast(days=60):
    """Two cups at 80 m (A in the north, B in the south), one at 60 m, a vane. 6 records an hour, no noise but a slow wave."""
    idx = pd.date_range("2025-01-01", periods=144 * days, freq="10min")
    n = np.arange(len(idx))
    u = 8.0 + 2.0 * np.sin(n / 70.0) + 0.3 * np.sin(n / 3.0)
    wd = (n * 0.9) % 360.0
    data, sensors = {}, []
    for ch, name, h, f in ((1, "V1", 80.0, 1.0), (2, "V2", 80.0, 1.0), (3, "V3", 60.0, 0.95)):
        data[f"{name}_Avg"], data[f"{name}_Std"], data[f"{name}_Max"] = u * f, 0.1 * u * f, 1.3 * u * f
        sensors.append(Sensor(channel=ch, kind="wind_speed", ch_type="Anem", height=h, bearing="", units="m/s",
                              cols={"Avg": f"{name}_Avg", "SD": f"{name}_Std", "Max": f"{name}_Max"}, name=f"{name} WS {h:g} m"))
    data["D1_Avg"] = wd
    sensors.append(Sensor(channel=4, kind="wind_direction", ch_type="Vane", height=78.0, bearing="", units="deg", cols={"Avg": "D1_Avg"}, name="D1 WD 78 m"))
    ds = Dataset(files=[], data=pd.DataFrame(data, index=idx), columns={}, site={}, loggers=[], ipacks=[], channel_history=pd.DataFrame())
    return ds, qc.run_qc(ds, sensors), sensors


def put(folder, *lines, head=HEAD, name="exclusions.csv"):
    f = Path(folder) / name
    f.write_text("\n".join((head,) + lines) + "\n", encoding="utf-8")
    return f


def test_each_line_touches_the_records_it_names_and_no_others(tmp_path):
    ds, q, sensors = mast()
    before = ds.data.copy()
    f = put(tmp_path,
            "2025-01-05 00:00,2025-01-05 23:50,V3 WS 60 m,leave out,,,,,Iced,A. Engineer,2025-06-01",        # 144 records
            "# 2025-01-20,2025-01-22,V3,leave out,,,,,Not decided yet,A. Engineer,",                         # commented out: no effect
            "2025-01-10,2025-01-11,V1,use other cup,,,,,\"Bird nest, seen on a photo\",A. Engineer,",         # two whole days: 288
            "2025-02-01,2025-02-02,80 m,scale,1.02,0.1,,,Slope of the wrong certificate,B. Engineer,2025-06-01")   # both cups: 2 x 288
    lay = ex.apply(f, ds, q, sensors)
    t = lay.table.set_index("line")
    assert list(t.index) == [2, 4, 5] and list(t["records_logged"]) == [144, 288, 576]
    assert t.loc[4, "given_by_other_cup"] == t.loc[4, "in_use_before"] and t.loc[5, "applies_to"] == "V1 WS 80 m; V2 WS 80 m"
    # the original is untouched, in the file and in memory; the corrected sensor has columns of its own
    pd.testing.assert_frame_equal(ds.data, before)
    pd.testing.assert_frame_equal(lay.ds.data[before.columns], before)
    v1 = next(s for s in lay.sensors if s.label == "V1 WS 80 m")
    m = (before.index >= "2025-02-01") & (before.index < "2025-02-03")
    assert v1.avg_col == "V1_Avg (corrected)" and next(s for s in sensors if s.label == "V1 WS 80 m").avg_col == "V1_Avg"
    np.testing.assert_allclose(lay.ds.data[v1.avg_col][m], 1.02 * before["V1_Avg"][m] + 0.1)
    np.testing.assert_allclose(lay.ds.data[v1.cols["SD"]][m], 1.02 * before["V1_Std"][m])       # an offset does not touch the spread
    np.testing.assert_allclose(lay.ds.data[v1.cols["Max"]][m], 1.02 * before["V1_Max"][m] + 0.1)
    np.testing.assert_allclose(lay.ds.data[v1.avg_col][~m], before["V1_Avg"][~m])
    # the figure without the layer stands beside the figure with it, and is the plain analysis
    hs, _ = height_series(ds, q, sensors)
    e = lay.effect.set_index("height_m")
    assert e.loc[80.0, "mean_without"] == pytest.approx(float(hs[80.0]["ws"].mean()), abs=1e-12)
    truth = hs[80.0]["ws"].copy()
    truth[m] = 1.02 * truth[m] + 0.1
    assert e.loc[80.0, "mean_with"] == pytest.approx(float(truth.mean()), abs=1e-9)              # V2 gives what V1 may not
    assert e.loc[60.0, "records_without"] - e.loc[60.0, "records_with"] == t.loc[2, "in_use_before"]
    said = " ".join(lay.notes)
    assert "without" in said and "A. Engineer" in said and "Bird nest, seen on a photo" in said and "no date given" in said
    # the flags of the layer stand apart from the checks' own
    assert int(lay.qc["flags"]["V3 WS 60 m"][ex.FLAG].sum()) == 144 and ex.FLAG not in q["flags"]["V3 WS 60 m"]
    assert ex.FLAG in qc.flag_summary(lay.qc).columns and ex.FLAG not in qc.flag_summary(q).columns
    assert "engineer" in set(qc.flag_periods(lay.qc)["flag"])


def test_a_vane_offset_turns_the_wind_before_a_sector_is_read_whatever_the_order_of_the_lines(tmp_path):
    ds, q, sensors = mast()
    a = "2025-01-01,2025-03-01,V1,leave out,,,90,110,In the mast's shadow,A. Engineer,"
    b = "2025-01-01,2025-03-01,D1,vane offset,,-28,,,North mark 28 deg off,A. Engineer,"
    one, two = (ex.apply(put(tmp_path, *ls), ds, q, sensors) for ls in ((a, b), (b, a)))
    wd = (ds.data["D1_Avg"] - 28.0) % 360.0
    n = int(((wd >= 90) & (wd <= 110)).sum())
    for lay in (one, two):
        assert int(lay.qc["flags"]["V1 WS 80 m"][ex.FLAG].sum()) == n
        hs, _ = height_series(lay.ds, lay.qc, lay.sensors)
        np.testing.assert_allclose(hs[80.0]["wd"].dropna(), wd[hs[80.0]["wd"].notna()])
    assert list(ex.in_sector([349, 350, 0, 20, 21, np.nan], 350, 20)) == [False, True, True, True, False, False]


def test_what_the_checks_left_out_stays_out_and_an_empty_line_is_said(tmp_path):
    ds, q, sensors = mast()
    q["valid"]["V1 WS 80 m"] = q["valid"]["V1 WS 80 m"] & (ds.data.index < "2025-02-01")
    f = put(tmp_path, "2025-02-01,2025-02-10,V1,scale,1.05,,,,Slope,A. Engineer,", "2024-02-01,2024-02-10,V2,leave out,,,,,Ice,A. Engineer,")
    lay = ex.apply(f, ds, q, sensors)
    assert not lay.qc["valid"]["V1 WS 80 m"][ds.data.index >= "2025-02-01"].any()
    assert any("changed nothing" in c for c in lay.cautions) and any("touched no record" in c for c in lay.cautions)


@pytest.mark.parametrize("line, why", [
    ("2025-01-05,2025-01-06,V1,leave out,,,,,Iced,,", "line 2: nobody has signed it"),
    ("2025-01-05,2025-01-06,V1,leave out,,,,,Iced,?,", "nobody has signed it"),
    ("2025-01-05,2025-01-06,V1,leave out,,,,,,A. Engineer,", "no reason is given"),
    ("05/01/2025,2025-01-06,V1,leave out,,,,,Iced,A. Engineer,", "must be written 2025-03-31"),
    (",2025-01-06,V1,leave out,,,,,Iced,A. Engineer,", "every line needs both times"),
    ("2025-01-07,2025-01-06,V1,leave out,,,,,Iced,A. Engineer,", "before it starts"),
    ("2025-01-05,2025-01-06,V1,delete,,,,,Iced,A. Engineer,", "the action must be one of"),
    ("2025-01-05,2025-01-06,V1,leave out,1.02,,,,Iced,A. Engineer,", "did you mean 'scale'"),
    ("2025-01-05,2025-01-06,V1,scale,,,,,Slope,A. Engineer,", "it changes nothing"),
    ("2025-01-05,2025-01-06,V1,scale,one,,,,Slope,A. Engineer,", "must be a number"),
    ("2025-01-05,2025-01-06,V1,scale,100,,,,Slope,A. Engineer,", "between 0.05 and 20"),
    ("2025-01-05,2025-01-06,V9,leave out,,,,,Iced,A. Engineer,", "The sensors are: V1 WS 80 m, V2 WS 80 m"),
    ("2025-01-05,2025-01-06,100 m,leave out,,,,,Iced,A. Engineer,", "no sensor here is called '100 m'"),
    ("2025-01-05,2025-01-06,V1,vane offset,,5,,,North,A. Engineer,", "needs a vane"),
    ("2025-01-05,2025-01-06,D1,scale,1.1,,,,North,A. Engineer,", "Use 'vane offset'"),
    ("2025-01-05,2025-01-06,V3,use other cup,,,,,Iced,A. Engineer,", "no other cup at its height"),
    ("2025-01-05,2025-01-06,V1,leave out,,,90,,Shadow,A. Engineer,", "or neither"),
    ("2025-01-05,2025-01-06,all,scale,1.1,,,,Slope,A. Engineer,", "is not scaled"),
])
def test_a_line_that_cannot_stand_is_refused_with_the_reason(tmp_path, line, why):
    ds, q, sensors = mast(days=10)
    with pytest.raises(ex.ExclusionError) as e:
        ex.apply(put(tmp_path, line), ds, q, sensors)
    assert why in str(e.value) and "was not applied" in str(e.value)


def test_every_mistake_is_said_at_once_and_a_record_is_corrected_once(tmp_path):
    ds, q, sensors = mast(days=20)
    with pytest.raises(ex.ExclusionError) as e:
        ex.read(put(tmp_path, "x,2025-01-06,V1,leave out,,,,,Iced,,", "2025-01-05,2025-01-06,V1,gone,,,,,Iced,A,"))
    assert "line 2" in str(e.value) and "line 3" in str(e.value) and "signed" in str(e.value)
    with pytest.raises(ex.ExclusionError, match="Lines 2 and 3 both correct V1 WS 80 m on 2025-01-06 00:00"):
        ex.apply(put(tmp_path, "2025-01-05,2025-01-06,V1,scale,1.02,,,,a,A,", "2025-01-06,2025-01-08,V1,scale,1.03,,,,b,A,"), ds, q, sensors)
    with pytest.raises(ex.ExclusionError, match="Not known: 'sensr'.*Missing: sensor"):
        ex.read(put(tmp_path, head=HEAD.replace("sensor", "sensr")))
    with pytest.raises(ex.ExclusionError, match="not found"):
        ex.read(tmp_path / "none.csv")


def test_a_file_saved_by_a_spreadsheet_with_semicolons_and_decimal_commas_is_read(tmp_path):
    f = tmp_path / "e.csv"
    f.write_bytes((HEAD.replace(",", ";") + ";;\r\n2025-01-05 00:00;2025-01-05 06:00;V1;scale;1,02;0,1;;;Pente corrigée, certificat;A. Engineer;;;\r\n;;;;;;;;;;;;\r\n").encode("cp1252"))
    (ln,) = ex.read(f)
    assert ln.factor == 1.02 and ln.offset == 0.1 and ln.reason == "Pente corrigée, certificat" and ln.number == 2


def test_a_draft_cannot_be_applied_until_a_person_signs_it(tmp_path):
    f = tmp_path / "draft.csv"
    f.write_text(ex.draft([{"from": "2025-01-05", "to": "2025-01-06", "sensor": "V1", "action": "leave out", "reason": "Reads 4 % low, by the third cup",
                            "who": "the program"}]), encoding="utf-8")
    ds, q, sensors = mast(days=10)
    with pytest.raises(ex.ExclusionError, match="nobody has signed it"):
        ex.apply(f, ds, q, sensors)
    f.write_text(f.read_text(encoding="utf-8").replace("third cup,,", "third cup,A. Engineer,").replace('third cup",,', 'third cup",A. Engineer,'), encoding="utf-8")
    assert ex.apply(f, ds, q, sensors).table.loc[0, "records_logged"] == 288


OUTPUTS = ("climate.json", "flags.json", "timeseries_by_height.csv", "timeseries_with_flags.csv", "inputs.csv")


@pytest.mark.parametrize("write", [formats.write_toa5, formats.write_sympro])
def test_with_no_file_a_run_never_enters_the_layer_and_with_one_the_inputs_name_it(tmp_path, write, monkeypatch):
    """The same data three times: no file; a file with no line in it; a file with one. The first two agree byte for byte
    (but for the input list, which names the file), and the first never touches the layer's code."""
    data = tmp_path / "logger"
    data.mkdir()
    write(data)
    marks = {p.name: p.read_bytes() for p in data.iterdir()}
    with monkeypatch.context() as m:
        m.setattr(ex, "apply", lambda *a, **k: pytest.fail("the layer ran without a file"))
        plain = Path(intake.run_checks(data, tmp_path / "a", site_name="m", log=quiet)["run_dir"])
    assert not list(plain.glob("exclusions*"))
    empty = put(tmp_path, "# nothing decided yet")
    none = Path(intake.run_checks(data, tmp_path / "b", site_name="m", log=quiet, exclusions=empty)["run_dir"])
    names = [n for n in OUTPUTS[:-1] if (plain / n).is_file()]
    assert len(names) >= 3
    for n in names:
        assert (plain / n).read_bytes() == (none / n).read_bytes(), n
    assert "exclusions" not in (plain / "inputs.csv").read_text() and "exclusions decided by an engineer,exclusions.csv" in (none / "inputs.csv").read_text()
    label = next(x for x in json.loads((plain / "flags.json").read_text(encoding="utf-8")) if "WS 60 m" in x["sensor"])["sensor"]
    f = put(tmp_path, f"2021-04-01,2021-04-30,{label},leave out,,,,,Planted for the test,A. Engineer,2021-07-01", name="one.csv")
    r = intake.run_checks(data, tmp_path / "c", site_name="m", log=quiet, exclusions=f)
    run = Path(r["run_dir"])
    x = json.loads((run / "exclusions.json").read_text(encoding="utf-8"))
    assert x["lines"][0]["records_logged"] == 30 * 144 and r["exclusions"]["sha256"] == x["sha256"] and (run / "exclusions_applied.csv").is_file()
    assert any("Planted for the test" in t for t in r["findings"]) and any("without" in t for t in r["findings"])
    assert {p.name: p.read_bytes() for p in data.iterdir()} == marks                     # the logger files are what they were
    import openpyxl
    assert "Exclusions by an engineer" in openpyxl.load_workbook(run / "summary.xlsx", read_only=True).sheetnames
    with pytest.raises(intake.IntakeError, match="nobody has signed it"):
        intake.run_checks(data, tmp_path / "d", site_name="m", log=quiet, exclusions=put(tmp_path, "2021-04-01,2021-04-30,V1,leave out,,,,,x,,", name="two.csv"))


def test_the_mast_tool_shows_the_figure_with_and_without(tmp_path):
    data = tmp_path / "logger"
    data.mkdir()
    formats.write_toa5(data)
    f = put(tmp_path, "2021-05-01,2021-05-31,60 m,scale,1.03,,,,Slope of the wrong certificate,A. Engineer,2021-07-01")
    rec = toolbox.run("mast", {"data": str(data), "exclusions": str(f), "work_height_m": 60}, out=tmp_path / "o", log=quiet)
    r = rec["result"]
    e = {x["height_m"]: x for x in r["data"]["exclusions"]["effect"]}
    assert r["data"]["mean_ws"] == pytest.approx(e[60.0]["mean_with"], abs=1e-6) and e[60.0]["mean_with"] > e[60.0]["mean_without"]
    assert len(rec["input_files"]["exclusions"]["sha256"]) == 64 and any(t["title"].startswith("With and without") for t in r["tables"])
    assert "exclusions_applied.csv" in " ".join(x["file"] for x in r["files"])
    assert inspect.signature(pipeline.run).parameters["exclusions"].default is None       # off unless asked for
