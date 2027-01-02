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


def _speed():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("speed_of_a_project", Path(__file__).resolve().parents[1] / "tools" / "speed.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_a_measurement_with_a_run_missing_says_so_everywhere(tmp_path, monkeypatch, capsys):
    """Found on 2 January 2027: one of three runs failed, one counted, and the script ended as if all was well. Here the second run of the chain fails, and its
    process ends before the third."""
    import subprocess
    import types
    speed, folder = _speed(), tmp_path / "A project"
    folder.mkdir()
    (folder / "project.json").write_text("{}")
    line = lambda **d: "@" + json.dumps(d) + "\n"      # noqa: E731
    said = {"open": "".join(line(what="Opening a project (its file)", s=0.1 * i) + line(run=i, failed="") for i in (1, 2, 3)),
            "chain": line(what="From the layout to its cost", s=8.0) + line(run=1, failed="") + line(run=2, failed="ToolError: no road reaches T03")}
    monkeypatch.setattr(subprocess, "run", lambda a, **k: types.SimpleNamespace(returncode=0 if "open" in a else 1, stdout=said[a[a.index("--inside") + 1]], stderr="") if "--inside" in a else None)
    monkeypatch.setattr(sys, "argv", ["speed.py", str(folder), "--runs", "3", "--only", "open,chain", "--out", str(tmp_path / "s.json")])
    assert speed.main() == 1
    out = capsys.readouterr().out
    assert "open: 3 runs expected, 3 completed, 0 failed" in out and "chain: 3 runs expected, 1 completed, 2 failed" in out and "run 2: ToolError: no road reaches T03" in out
    assert "INCOMPLETE: 1 of 3 runs" in next(x for x in out.splitlines() if x.startswith("From the layout")) and "INCOMPLETE" not in next(x for x in out.splitlines() if x.startswith("Opening"))
    kept = json.loads((tmp_path / "s.json").read_text(encoding="utf-8"))
    assert kept["complete"] is False and [(p["part"], p["expected"], p["completed"], p["failed"]) for p in kept["parts"]] == [("open", 3, 3, 0), ("chain", 3, 1, 2)]
    assert [("incomplete" in r) for r in kept["rows"]] == [False, False, False, True]


def test_a_run_that_fails_lets_the_next_one_begin_and_is_counted(capsys):
    speed = _speed()
    for i in range(3):
        with speed.one_run(i):
            if i == 1:
                raise ValueError("no result")
    assert [json.loads(x[1:]) for x in capsys.readouterr().out.splitlines()] == [{"run": 1, "failed": ""}, {"run": 2, "failed": "ValueError: no result"}, {"run": 3, "failed": ""}]


def test_a_project_that_cannot_be_measured_ends_with_an_error(tmp_path):
    import subprocess
    from pathlib import Path
    (tmp_path / "empty").mkdir()
    script = Path(__file__).resolve().parents[1] / "tools" / "speed.py"
    r = subprocess.run([sys.executable, str(script), str(tmp_path / "empty"), "--runs", "2", "--only", "open", "--out", str(tmp_path / "s.json")], capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 1 and "2 runs expected, 0 completed, 2 failed" in r.stdout
