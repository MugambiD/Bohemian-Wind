"""What people using the program found on 23 Dec 2026: the height a report names, wind maps that part, the CFD time.

Written from the report of a run on a real site; the tests use invented records only."""
import json

import pytest

from bohemian_wind import reporting, review
from bohemian_wind.flow import cfd
from bohemian_wind.project import Project
from bohemian_wind.reports import build


def _project(tmp_path, runs, map_at="2026-12-23 03:00:00"):
    """A project with a wind map, and runs of an earlier version: their records say when they ran and not what they rest on."""
    p = Project.create(tmp_path / "P", "P")
    p.s["results"]["map"] = {"at": map_at, "inputs": p.inputs("map")}
    p.save()
    for key, at, data in runs:
        d = p.folder / "tools" / f"{key}_{at.replace('-', '').replace(':', '').replace(' ', '-')}"
        d.mkdir(parents=True)
        (d / "run.json").write_text(json.dumps({"tool": key, "title": key, "at": at, "inputs": {"project": str(p.folder)}, "result": {"data": data}}))
    assert not p.stale_reason("map")
    return p


def test_the_top_anemometer_and_the_one_worked_from_are_told_apart():
    c = {"height_m": 120.0, "heights": [{"height_m": 124.0}, {"height_m": 120.0}, {"height_m": 80.0}]}
    assert "top anemometer stands at 124 m" in build._heights_text(c) and "at 120 m, the height chosen" in build._heights_text(c)
    assert build._heights_text({"height_m": 80.0, "heights": [{"height_m": 80.0}]}) == "The mast's top anemometer stands at 80 m."
    assert build._heights_text({"height_m": 80.0}) == "The mast's top anemometer stands at 80 m."          # known from summary tables


def test_two_wind_maps_that_part_leave_an_open_point(tmp_path):
    p = _project(tmp_path, [("flow_compare", "2026-12-23 04:00:00", {"look_share_pct": 76.0, "name_a": "Linear", "name_b": "Atlas"})])
    pts = review.flow_points(p)
    assert len(pts) == 1 and "76 %" in pts[0] and "Linear against Atlas" in pts[0]


def test_maps_that_agree_or_a_comparison_older_than_the_map_leave_none(tmp_path):
    assert review.flow_points(_project(tmp_path / "a", [("flow_compare", "2026-12-23 04:00:00", {"look_share_pct": 3.0})])) == []
    assert review.flow_points(_project(tmp_path / "b", [("flow_compare", "2026-12-23 02:00:00", {"look_share_pct": 76.0})])) == []
    assert review.flow_points(_project(tmp_path / "c", [])) == []


def test_methods_far_apart_at_the_turbines_leave_an_open_point(tmp_path):
    flow = [{"key": "linear", "mean_ms": 7.0, "mean_at_turbines_ms": 7.0}, {"key": "atlas", "mean_ms": 7.1, "mean_at_turbines_ms": 7.7}]
    p = _project(tmp_path, [("model_lineup", "2026-12-23 04:00:00", {"flow": flow})])
    pts = review.flow_points(p)
    assert len(pts) == 1 and "7.00 to 7.70 m/s at the turbines" in pts[0] and "10 %" in pts[0]


def test_a_report_on_the_wind_alone_names_them_too(tmp_path):
    p = _project(tmp_path, [("flow_compare", "2026-12-23 04:00:00", {"look_share_pct": 76.0, "name_a": "Linear", "name_b": "Atlas"})])
    stg = [{"key": "measure", "title": "Measure", "open": []}, {"key": "design", "title": "Design", "open": review.flow_points(p)}]
    assert [t for t, _ in reporting.open_points(p, ("measure",), stg)] == ["Design"]
    assert len(reporting.open_points(p, ("measure", "design"), stg)) == 1                                    # and not twice where Design is covered


def test_the_cfd_time_no_longer_punishes_a_small_computer(tmp_path, monkeypatch):
    monkeypatch.setattr(cfd, "home", lambda: tmp_path / "nothing shown yet")       # a computer that was not measured and has made no CFD run
    monkeypatch.setattr(cfd, "power_state", lambda *a, **k: {"battery": False, "saver": False})
    s = lambda w: cfd.Settings(cell_m=200.0, workers=w)  # noqa: E731
    one, two, many = (cfd.estimate(8000.0, s(w), 12) for w in (1, 2, 15))
    assert one["cells_per_sector"] == 288120                                    # the size of both measured runs
    assert many["hours_at_most"] == pytest.approx(3.5, abs=0.2)                   # 3.5 hours measured on a 16-thread laptop, all iterations
    assert one["hours_at_most"] < 7 and two["hours_at_most"] < one["hours_at_most"]          # 17 hours were foretold here, 0.8 taken


def test_other_programs_can_read_the_list_of_tools(capsys):
    from bohemian_wind import toolbox
    assert toolbox.main(["list", "--json"]) == 0
    every = json.loads(capsys.readouterr().out)["tools"]
    assert {t["key"] for t in every} == {t.key for t in toolbox.tools()}
    assert toolbox.main(["describe", "noise", "--json"]) == 0
    one = json.loads(capsys.readouterr().out)
    assert one["key"] == "noise" and one["params"]
    assert toolbox.main(["describe", "noise"]) == 0 and "Inputs" in capsys.readouterr().out


def test_roofs_from_open_data_are_called_mapped_buildings_not_homes():
    from bohemian_wind import maps
    from bohemian_wind.environment import constraints
    roof, home = {"source": "microsoft"}, {"source": "yours"}
    assert constraints.what_receptors_are([home]) == "homes and other receptors" == constraints.what_receptors_are([{}])
    assert constraints.what_receptors_are([roof, roof]) == "mapped buildings, each taken as a home"
    assert constraints.what_receptors_are([roof, home]) == "mapped buildings, homes and other receptors"
    assert maps.receptor_word([roof, roof, home]) == "Mapped building" and maps.receptor_word([roof, home]) == "Home" == maps.receptor_word([])
