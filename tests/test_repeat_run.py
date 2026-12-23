"""A tool run comes out the same when it is run again from its own record; what does not is named.
Run: python -m pytest tests/test_repeat_run.py -q"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.toolbox import repeat  # noqa: E402

quiet = lambda m: None  # noqa: E731


def again(folder, out):
    return toolbox.run("repeat_run", {"run": str(folder)}, out=out, log=quiet)["result"]


@pytest.mark.parametrize("key", ["loss_budget", "uncertainty_budget", "production_tables", "energy_methods", "storage", "project_economics"])
def test_the_same_inputs_give_the_same_figures_and_the_same_files(key, tmp_path):
    if key == "energy_methods":
        pytest.importorskip("py_wake")
    toolbox.run(key, example=True, out=tmp_path / "first", log=quiet)
    marks = {p.name: p.read_bytes() for p in (tmp_path / "first").iterdir() if p.is_file()}
    r = again(tmp_path / "first", tmp_path / "second")
    d = r["data"]
    assert d["same"] and r["headline"].startswith("Same: all") and d["figures"] > 5 and d["rounding_only"] == 0 and not d["different"]
    assert d["files"] and all(f[1] == "the same, byte for byte" for f in d["files"])
    assert marks == {p.name: p.read_bytes() for p in (tmp_path / "first").iterdir() if p.is_file()}          # the first run is not touched


def _first(tmp_path):
    f = tmp_path / "e"
    a = toolbox.get("loss_budget").example(f)
    toolbox.run("loss_budget", a, out=tmp_path / "first", log=quiet)
    return tmp_path / "first" / "run.json", Path(a["derating"])


def test_a_figure_that_was_changed_is_found_and_named(tmp_path):
    rec, _ = _first(tmp_path)
    d = json.loads(rec.read_text(encoding="utf-8"))
    was = d["result"]["data"]["total_pct"]
    d["result"]["data"]["total_pct"] = was * 1.001
    d["result"]["data"]["energy_after_gwh"] *= 1 + 1e-12                                     # rounding, not a difference
    rec.write_text(json.dumps(d), encoding="utf-8")
    r = again(tmp_path / "first", tmp_path / "second")
    assert not r["data"]["same"] and [x["where"] for x in r["data"]["different"]] == ["data.total_pct"] and r["data"]["rounding_only"] == 1
    assert r["data"]["different"][0]["again"] == was and r["data"]["different"][0]["relative"] == pytest.approx(0.001, rel=0.01)
    assert "please report it" in r["cautions"][0]                                            # nothing explains it


def test_a_changed_input_and_a_missing_one_are_said(tmp_path):
    rec, derating = _first(tmp_path)
    derating.write_text("temperature_c,max_power_pct\n30,100\n40,50\n", encoding="utf-8")
    r = again(tmp_path / "first", tmp_path / "second")
    assert not r["data"]["same"] and r["data"]["inputs_changed"][0][0] == "High-temperature derating" and "an input file changed" in r["headline"]
    derating.unlink()
    with pytest.raises(toolbox.ToolError, match="no longer there"):
        again(tmp_path / "first", tmp_path / "third")


def test_another_version_is_named_and_a_folder_without_a_record_is_refused(tmp_path):
    rec, _ = _first(tmp_path)
    d = json.loads(rec.read_text(encoding="utf-8"))
    d["versions"]["bohemian_wind"] = "0.0.1"
    rec.write_text(json.dumps(d), encoding="utf-8")
    r = again(tmp_path / "first", tmp_path / "second")
    assert r["data"]["same"] and r["data"]["versions_changed"][0][:2] == ["bohemian_wind", "0.0.1"]
    (tmp_path / "empty").mkdir()
    with pytest.raises(toolbox.ToolError, match="no record of a tool run"):
        again(tmp_path / "empty", tmp_path / "x")
    with pytest.raises(toolbox.ToolError, match="itself a repeat"):
        again(tmp_path / "second", tmp_path / "y")


def test_values_are_set_against_each_other_one_by_one():
    a = {"folder": "/a", "at": "2026-01-01 10:00:00", "result": {"x": 1.0, "s": ["in /a at 2026-01-01 10:00", True], "seconds": 3, "gone": 1}}
    b = {"folder": "/b", "at": "2026-02-02 11:00:00", "result": {"x": 1.0, "s": ["in /b at 2026-02-02 11:00", False], "seconds": 9, "new": None}}
    d = repeat.differences(a, b)
    assert d["figures"] == 1 and {x["where"] for x in d["different"]} == {"s[1]", "gone", "new"} and not d["rounding"]
