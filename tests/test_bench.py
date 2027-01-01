"""The performance numbers anyone can repeat (S09): measured on this computer, kept with its description."""
from __future__ import annotations

import json
import sys

from bohemian_wind import bench


def test_the_quick_bench_times_start_up_and_the_measurement_step_and_says_what_it_ran_on(tmp_path):
    rec = bench.run(quick=True, keep=tmp_path / "work", log=lambda m: None)
    s = rec["seconds"]
    assert 0 < s["start_to_first_page"] <= s["start_to_first_state"] < 60
    assert s["make_demo_project"] > 0 and s["step_data"] > 0 and "step_map" not in s
    assert rec["records_per_second"] > 0 and rec["computer"]["cores"] >= 1 and rec["computer"]["python"]
    assert (rec["peak_memory_mb"] or 0) > 10 or sys.platform not in ("win32", "linux", "darwin"), "the system knows it, and the program did not ask it rightly (on Windows until 1 January 2027)"
    assert any("Quick" in n for n in rec["notes"]) and "bankable" in rec["notice"]
    out = bench.text(rec)
    assert "start to first page" in out and "mast records per second" in out
    json.dumps(rec)                                                        # what is written to the file
    assert (tmp_path / "work" / "Bench demonstration" / "project.json").exists()


def test_the_speed_of_a_project_is_measured_on_a_copy_of_it(tmp_path):
    """tools/speed.py: the project it is given stays as it was, and every figure keeps its runs."""
    import subprocess
    import sys
    from pathlib import Path

    from bohemian_wind.toolbox import common
    p = common.example_project(tmp_path)
    was = {f.relative_to(p.folder): f.read_bytes() for f in p.folder.rglob("*") if f.is_file()}
    script = Path(__file__).resolve().parents[1] / "tools" / "speed.py"
    r = subprocess.run([sys.executable, str(script), str(p.folder), "--runs", "3", "--only", "open", "--out", str(tmp_path / "speed.json")], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0 and "Opening a project (its file)" in r.stdout and "3 runs" in r.stdout, r.stderr
    rows = json.loads((tmp_path / "speed.json").read_text(encoding="utf-8"))["rows"]
    assert [x["what"] for x in rows].count("Saving a project") == 3 and all(x["s"] > 0 for x in rows)
    assert was == {f.relative_to(p.folder): f.read_bytes() for f in p.folder.rglob("*") if f.is_file()}
