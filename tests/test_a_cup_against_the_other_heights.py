"""The check of the mast data leaves out the weeks in which a cup turns at a small part of the wind that the other heights read: under a mark
of its own, in every kind of file, with the mean said with and without them. It can be switched off, and then every figure is the
one of before. Every mast here is invented."""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_height_every_format as formats  # noqa: E402

from bohemian_wind import demo, intake, mastdata, odd_cup, qc, toolbox, workflows  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

quiet = lambda *_: None  # noqa: E731
SPELL = slice(144 * 20, 144 * 24)                       # four days of the windy months: too short for the check of a week against the profile


class OneOfTwo(dict):
    """The reading of 60 m: the frozen cup for who asks first, the healthy one for its twin."""
    def __init__(self, ws, good):
        super().__init__(ws)
        self.good, self.asked = good, 0

    def __getitem__(self, h):
        if h != 60:
            return super().__getitem__(h)
        self.asked += 1
        return super().__getitem__(h) if self.asked == 1 else self.good


@pytest.fixture
def frozen(monkeypatch):
    """The mast of the height tests with no dead cup, and the 60 m cup at a seventh of the wind for four days. It still turns."""
    whole = formats.mast

    def mast(year=2021):
        t, ws, wd, dead = whole(year)
        good = ws[60].copy()
        ws[60] = good.copy()
        ws[60][SPELL] = np.round(ws[60][SPELL] / 7.0, 3)
        return t, OneOfTwo(ws, good) if mast.twins else ws, wd, np.zeros(len(t), bool)
    mast.twins = False
    monkeypatch.setattr(formats, "mast", mast)
    return mast


@pytest.mark.parametrize("name", [n for n in formats.FORMATS if n not in ("monthly summary tables", "ESMAP LiDAR")])
def test_in_every_kind_of_file_the_weeks_go_and_the_result_says_so(tmp_path, frozen, name):
    if name.endswith("coded columns"):
        pytest.importorskip("openpyxl")
    frozen.twins = name in ("NRG SymphoniePRO", "ESMAP mast, coded columns")
    data = tmp_path / "mast"
    data.mkdir()
    formats.FORMATS[name](data)
    on = intake.run_checks(data, tmp_path / "out", site_name="On", log=quiet)
    off = intake.run_checks(data, tmp_path / "out", site_name="Off", log=quiet, other_heights=False)
    count = lambda r: {f["sensor"]: f["other_heights"] for f in r["flags"] if f["other_heights"]}                   # noqa: E731
    n = SPELL.stop - SPELL.start
    assert len(count(on)) == 1 and all(0.97 * n <= v <= 1.01 * n and "60" in k for k, v in count(on).items()), count(on)
    assert count(off) == {}
    said, kept = ([f for f in r["findings"] if "not fit the other heights" in f] for r in (on, off))
    assert len(said) == len(kept) == 1 and "Left out. The mean of this cup is" in said[0] and "switch off" in said[0] and "They are used" in kept[0]
    mean = lambda r: next(h["mean_ws"] for h in r["heights"] if round(h["height_m"]) == 60)                           # noqa: E731
    assert mean(on) >= mean(off) if frozen.twins else mean(on) > mean(off) + 0.1                                     # with a twin the height keeps its wind
    for h in (80, 40):                                                                                               # the healthy ones keep every record
        a, b = ([x for x in r["heights"] if abs(x["height_m"] - h) <= 1][0] for r in (on, off))
        assert a["mean_ws"] == b["mean_ws"] and a["recovery_pct"] == b["recovery_pct"]


def test_a_lidar_is_left_alone(tmp_path, frozen):
    data = tmp_path / "mast"
    data.mkdir()
    formats.write_lidar(data)
    r = intake.run_checks(data, tmp_path / "out", site_name="L", log=quiet)
    assert not any(f["other_heights"] for f in r["flags"]) and not any("other heights:" in f for f in r["findings"])


def test_a_mast_with_other_faults_loses_nothing_to_this_check(tmp_path):
    end = pd.Timestamp(2026, 11, 1)
    demo.write_toa5(demo.mast_frame(end - pd.DateOffset(months=14), end), tmp_path / "mast")                          # five faults planted: gap, stuck, impossible
    r = intake.run_checks(tmp_path / "mast", tmp_path / "out", site_name="M", log=quiet)
    assert not any(f["other_heights"] for f in r["flags"]) and not any("not fit the other heights" in f for f in r["findings"])


def test_the_mark_comes_after_every_other_check_and_hides_none(tmp_path, frozen):
    data = tmp_path / "mast"
    data.mkdir()
    formats.write_toa5(data)
    m = mastdata.open_mast(data, tmp_path / "w", log=quiet)
    cup = next(s.label for s in m.sensors if s.kind == "wind_speed" and s.height == 60)
    f = m.qc["flags"][cup]
    assert list(f)[-1] == odd_cup.FLAG == qc.FLAG_ORDER[-1] and odd_cup.FLAG in qc.FLAG_TEXT
    others = np.logical_or.reduce([f[k].to_numpy() for k in f if k != odd_cup.FLAG])
    assert f[odd_cup.FLAG].any() and not (f[odd_cup.FLAG].to_numpy() & others).any() and (m.qc["valid"][cup].to_numpy() == ~(others | f[odd_cup.FLAG].to_numpy())).all()
    assert any("Left out" in n for n in m.notes)
    raw = m.ds.data[next(s.avg_col for s in m.sensors if s.label == cup)]
    assert raw.notna().all()                                                                                          # the logger's record is as it was
    kept = mastdata.open_mast(data, tmp_path / "w2", log=quiet, other_heights=False)
    assert not kept.qc["flags"][cup][odd_cup.FLAG].any() and any("They are used" in n for n in kept.notes)


def test_the_switch_of_a_project_puts_the_step_out_of_date_and_reaches_its_tools(tmp_path, frozen):
    data = tmp_path / "logger"
    data.mkdir()
    formats.write_toa5(data)
    p = Project.create(tmp_path / "p", "P")
    p.update("data", {"folder": str(data)})
    p.update("site", {"lat": 1.0, "lon": 36.0, "elevation_m": 1200})
    assert p.s["data"]["other_heights"] is True and "other_heights" not in workflows.prefill(p, "mast")
    p.run("data", log=quiet)
    on = p.result("data")
    assert p.status("data") == "done" and any("Left out" in f for f in on["findings"])
    p.update("data", {"other_heights": False})
    assert p.status("data") == "stale" and workflows.prefill(p, "mast")["other_heights"] is False
    p.run("data", log=quiet)
    off = p.result("data")
    assert any("They are used" in f for f in off["findings"])
    at = lambda r, h: next(x for x in r["heights"] if x["height_m"] == h)                                             # noqa: E731
    assert at(on, 60)["mean_ws"] > at(off, 60)["mean_ws"] + 0.1 and at(on, 80)["mean_ws"] == at(off, 80)["mean_ws"]


def test_a_project_from_before_opens_with_its_figures_and_the_switch_on(tmp_path, frozen):
    data = tmp_path / "logger"
    data.mkdir()
    formats.write_toa5(data)
    p = Project.create(tmp_path / "p", "P")
    p.update("data", {"folder": str(data), "other_heights": False})
    p.update("site", {"lat": 1.0, "lon": 36.0, "elevation_m": 1200})
    p.run("data", log=quiet)
    f = p.folder / "project.json"
    s = json.loads(f.read_text(encoding="utf-8"))
    del s["data"]["other_heights"]                                                                                    # as 0.7.0-dev wrote it
    before = json.dumps(s["results"]["data"]["heights"], sort_keys=True)
    f.write_text(json.dumps(s), encoding="utf-8")
    old = Project.open(p.folder)
    assert old.s["data"]["other_heights"] is True and json.dumps(old.result("data")["heights"], sort_keys=True) == before


def test_the_mast_tool_has_the_switch_too(tmp_path, frozen):
    data = tmp_path / "mast"
    data.mkdir()
    formats.write_toa5(data)
    on, off = (toolbox.run("mast", {"data": str(data), "other_heights": k}, out=tmp_path / str(k), log=quiet)["result"] for k in (True, False))
    row = lambda r: next(x for x in r["tables"][0]["rows"] if str(x[0]).startswith("60"))                             # noqa: E731
    assert float(row(on)[1]) > float(row(off)[1]) + 0.1
