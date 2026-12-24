"""The parts of the program are loaded by one thread at a time (bohemian_wind/app/loading.py).

A page asks for several things at once. In the first seconds after the start a report, asked for while the list of models
was still being made, ended with "partially initialized module 'matplotlib.pyplot'". Each test here runs a fresh process:
what is being tried is the first loading."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]

HEAD = """
import importlib, json, sys, threading, time, traceback
from bohemian_wind.app import loading
wrong = []
def tried(what, *a):
    try: return what(*a)
    except BaseException as e: wrong.append(f"{type(e).__name__}: {e}")
def together(*works):
    ts = [threading.Thread(target=tried, args=(w,)) for w in works]
    [t.start() for t in ts]; [t.join(120) for t in ts]
    if any(t.is_alive() for t in ts): wrong.append("a thread never came back")
"""


def fresh(code: str, folder: Path) -> dict:
    """What a fresh process prints as its last line."""
    f = folder / "try_it.py"
    # said in the file itself: the Python that comes with the Windows setup reads no PYTHONPATH and does not look beside a script
    where = [str(folder)] + ([] if os.environ.get("BW_TEST_INSTALLED") else [str(REPO)])
    f.write_text(f"import sys\nsys.path[:0] = {where!r}\n" + HEAD + code + "\nprint(json.dumps({'wrong': wrong, **globals().get('out', {})}))\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "MPLBACKEND"}
    r = subprocess.run([sys.executable, str(f)], cwd=folder, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stderr[-2000:]
    return json.loads(r.stdout.strip().splitlines()[-1])


def two_that_need_each_other(folder: Path) -> None:
    """A package that brings in its part, and the part, which brings in its package: as numpy, matplotlib and our own are built."""
    d = folder / "half"
    d.mkdir()
    (d / "__init__.py").write_text("import time\ntime.sleep(0.5)\nfrom . import part\nwhole = True\n", encoding="utf-8")
    (d / "part.py").write_text("import time\ntime.sleep(0.5)\nready = True\n", encoding="utf-8")


def test_two_threads_that_wait_for_each_other_both_get_what_they_need(tmp_path):
    two_that_need_each_other(tmp_path)
    got = fresh("""
loading.take_turns()
def first():
    import half
    assert half.whole and half.part.ready
def second():
    time.sleep(0.15)
    import half.part
    assert half.part.ready and half.whole
def third():
    time.sleep(0.25)
    assert importlib.import_module("half.part").ready
together(first, second, third)
""", tmp_path)
    assert got["wrong"] == []


def test_a_picture_can_be_asked_for_while_the_drawing_library_is_still_loading(tmp_path):
    """matplotlib.use() reaches into pyplot without waiting for it: with the choice made before, it has nothing to do."""
    pytest.importorskip("matplotlib")
    got = fresh("""
loading.take_turns()
done = threading.Event()
def loads():
    try:
        import matplotlib.pyplot
    finally:
        done.set()
def draws():
    n = 0
    while not done.is_set():
        import matplotlib
        matplotlib.use("Agg")
        n += 1
        time.sleep(0.002)
together(loads, draws, draws)
import matplotlib
out = {"backend": matplotlib.get_backend().lower()}
""", tmp_path)
    assert got["wrong"] == [] and got["backend"] == "agg"


def test_what_is_loaded_already_is_never_waited_for(tmp_path):
    """ "Stop" and the state of a run answer while another thread loads a library for seconds."""
    (tmp_path / "slow_one.py").write_text("import time\ntime.sleep(2.0)\n", encoding="utf-8")
    got = fresh("""
import bohemian_wind.paths
loading.take_turns()
took = []
def slow():
    import slow_one
def quick():
    time.sleep(0.3)
    t = time.perf_counter()
    import json, os.path
    from bohemian_wind import paths
    from bohemian_wind.app import loading as again
    importlib.import_module("bohemian_wind.paths")
    took.append(time.perf_counter() - t)
together(slow, quick)
out = {"took": took}
""", tmp_path)
    assert got["wrong"] == [] and got["took"][0] < 0.5, got


def test_a_turn_that_does_not_come_is_not_waited_for_for_ever(tmp_path):
    (tmp_path / "waits.py").write_text("import time\ntime.sleep(3.0)\n", encoding="utf-8")
    (tmp_path / "small.py").write_text("here = True\n", encoding="utf-8")
    got = fresh("""
loading.WAIT_S = 0.4
loading.take_turns()
took = []
def slow():
    import waits
def other():
    time.sleep(0.3)
    t = time.perf_counter()
    import small
    took.append(time.perf_counter() - t)
together(slow, other)
out = {"took": took}
""", tmp_path)
    assert got["wrong"] == [] and 0.2 < got["took"][0] < 2.0, got


def test_many_parts_of_the_program_loaded_at_once(tmp_path):
    """What the pages, the tools and the reports bring in, from six threads at the same moment, in four fresh processes. Without
    turns about one process in four ends with an error on a computer with two processors."""
    for seed in (1, 5, 9, 16):
        got = fresh(f"""
import random
sys.setswitchinterval(1e-5)
loading.take_turns()
parts = ["project", "maps", "kmz", "report", "reporting", "mapdata", "sitecheck", "baselines", "models", "workflows", "reports.build", "reports.works", "reports.figures",
         "reports.baseline_record", "flow.compare", "flow.fields", "flow.cfd", "longterm", "longterm.testing", "longterm.mcp", "longterm.references", "environment.baseline",
         "environment.baseline_picture", "environment.buildings", "environment.constraints", "energy.wakes", "optimise.fast", "toolbox", "toolbox.visibility", "toolbox.models_compare",
         "toolbox.baseline_compare", "toolbox.sitecheck", "toolbox.uncertainty", "toolbox.collector", "toolbox.landcover"]
r = random.Random({seed})
go = threading.Barrier(6)
def some():
    mine = r.sample(parts, 12)
    go.wait()
    for p in mine: tried(importlib.import_module, "bohemian_wind." + p)
together(*[some] * 6)
""", tmp_path)
        assert got["wrong"] == [], (seed, got["wrong"][:3])


def test_the_list_of_models_names_the_wake_library_without_loading_it(tmp_path):
    """Loading it takes seconds: the first map of a project used to wait for it."""
    got = fresh("""
from bohemian_wind import models
rows = models.catalogue()
out = {"loaded": sorted(m for m in ("py_wake", "floris", "foxes", "scipy", "matplotlib") if m in sys.modules),
       "version": next(r["version"] for r in rows if r["key"] == "niayifar")}
import py_wake
out["same"] = out["version"] == str(py_wake.__version__)
""", tmp_path)
    assert got["loaded"] == [] and got["version"] and got["same"], got


def test_the_program_takes_turns_from_its_start_on():
    """Where the server is started, and once only."""
    from bohemian_wind.app import server
    text = Path(server.__file__).read_text(encoding="utf-8")
    body = text[text.index("\ndef serve("):]
    assert body.index("loading.take_turns()") < body.index("App()") < body.index("threading.Thread(")
