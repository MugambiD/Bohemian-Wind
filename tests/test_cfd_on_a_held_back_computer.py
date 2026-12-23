"""CFD on a laptop: few solvers at a time unless the computer was measured or the user chose; a run that says its own
pace and takes fewer when it is held back; and a stop that does not need the page."""
import ctypes
import json
import os
import subprocess
import sys
import threading
import time

import numpy as np
import pytest

from bohemian_wind import issuer
from bohemian_wind import terrain as tr
from bohemian_wind.flow import cfd, solvers


@pytest.fixture
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(issuer, "home", lambda: tmp_path / "home")
    (tmp_path / "home").mkdir()
    return tmp_path / "home"


def test_few_solvers_at_a_time_unless_measured_or_chosen(own_folder):
    n = cfd.side_by_side
    cells = 288120                                                                  # a quick run: 0.37 GB a direction
    assert n(cells, 12, processors=16, total=32, free=20) == 4                       # ten at once froze a 16-thread laptop
    assert n(cells, 12, processors=8, total=32, free=20) == 2 and n(cells, 12, processors=2, total=32, free=20) == 1
    assert n(cells, 12, processors=64, total=256, free=200) == cfd.CAREFUL_MOST      # nobody measured it: never more
    assert n(cells, 12, processors=16, total=32, free=1.0) == 2                      # the memory that is free counts, not the total
    assert n(cells, 12, processors=16, total=32, free=0.1) == 1
    assert n(cells, 12, processors=16, total=32, free=20, best=8) == 8               # measured on this computer
    assert n(cells, 12, processors=8, total=32, free=20, best=8) == 7                # never every processor
    assert n(cells, 12, processors=16, total=32, free=20, slow=True) == 2            # on its battery: half
    assert n(cells, 3, processors=64, total=256, free=200, best=8) == 3              # never more than there are directions
    assert 0 < cfd.memory_gb(free=True) <= cfd.memory_gb()
    assert cfd.estimate(8000.0, cfd.Settings(cell_m=200.0, workers=15), 12)["workers"] == 12
    solvers.use(3)                                                                   # the user's own count for this computer
    e = cfd.estimate(8000.0, cfd.Settings(cell_m=200.0), 12)
    assert e["workers"] == 3 and e["chosen"] and "3 at a time (as you chose)" in cfd.start_line(e, 12)
    solvers.use(None)
    assert not cfd.estimate(8000.0, cfd.Settings(cell_m=200.0), 12)["chosen"]


def test_a_measurement_of_another_computer_is_not_used(own_folder):
    f = own_folder / cfd.MEASURED
    row = {"solvers": 2, "us_machine": 2.5, "us_each": 5.0, "slowed": 1.2, "free_gb": 9.0}
    f.write_text(json.dumps({"best": 2, "processors": os.cpu_count(), "system": sys.platform, "rows": [row], "at": "2026-12-24 01:00", "why": "x"}))
    assert cfd.measured()["best"] == 2
    e = cfd.estimate(4000.0, cfd.Settings(cell_m=200.0), 12)
    assert e["basis"] == "this computer" and e["us"] == 2.5 and "measured on this computer" in cfd.start_line(e, 12)
    f.write_text(json.dumps({"best": 2, "processors": (os.cpu_count() or 2) + 4, "system": sys.platform, "rows": [row]}))
    assert cfd.measured() is None and cfd.estimate(4000.0, cfd.Settings(cell_m=200.0), 12)["basis"] == "other computers"
    assert "this one has not been measured" in cfd.start_line(cfd.estimate(4000.0, cfd.Settings(cell_m=200.0), 12), 12)


class Power:
    """Windows' answer to "what is your power state?", as a program would get it."""
    def __init__(self, line, flag):
        self.line, self.flag = line, flag

    def GetSystemPowerStatus(self, ref):
        st = ctypes.cast(ref, ctypes.POINTER(cfd._PowerStatus)).contents
        st.ACLineStatus, st.SystemStatusFlag = self.line, self.flag
        return 1


def test_a_computer_on_its_battery_is_seen(tmp_path):
    assert cfd.power_state(Power(0, 0)) == {"battery": True, "saver": False}
    assert cfd.power_state(Power(1, 1)) == {"battery": False, "saver": True}
    assert cfd.power_state(Power(255, 0))["battery"] is None                         # Windows does not know
    assert cfd.held_back({"battery": True, "saver": False}) == "it runs on its battery"
    assert cfd.held_back({"battery": False, "saver": True}) == "its battery saver is on"
    assert cfd.held_back({"battery": False, "saver": False}) == "" and cfd.held_back({"battery": None, "saver": None}) == ""
    for name, kind, online in (("AC", "Mains", "0"), ("BAT0", "Battery", None)):     # a Linux laptop, unplugged
        (tmp_path / name).mkdir()
        (tmp_path / name / "type").write_text(kind + "\n")
        if online is not None:
            (tmp_path / name / "online").write_text(online + "\n")
    if os.name != "nt":
        assert cfd.power_state(supplies=tmp_path)["battery"] is True
        (tmp_path / "AC" / "online").write_text("1\n")
        assert cfd.power_state(supplies=tmp_path)["battery"] is False
        assert cfd.power_state(supplies=tmp_path / "none") == {"battery": None, "saver": None}


def test_every_column_is_read_at_once_with_the_same_figures():
    rng = np.random.default_rng(1)
    nk, nj, ni = 30, 21, 19
    hag = np.cumsum(rng.uniform(2, 60, (nk, nj, ni)), 0)
    speed = rng.uniform(1, 12, (nk, nj, ni))
    one_by_one = np.empty((len(cfd.HEIGHTS), nj, ni))
    for j in range(nj):
        for i in range(ni):
            one_by_one[:, j, i] = np.interp(cfd.HEIGHTS, hag[:, j, i], speed[:, j, i])
    assert np.array_equal(cfd.at_heights(speed, hag, cfd.HEIGHTS), one_by_one)        # below the lowest and above the highest cell too
    assert np.array_equal(cfd.at_heights(speed, hag, (0.5, float(hag[5, 3, 3]), 1e6))[:, 3, 3], np.interp((0.5, float(hag[5, 3, 3]), 1e6), hag[:, 3, 3], speed[:, 3, 3]))


@pytest.fixture
def slow_solvers(monkeypatch, own_folder):
    """OpenFOAM's place taken by sectors that count iterations at a pace the test sets, and know how many ran at once."""
    seen = {"now": 0, "most": 0, "most_after": 0, "said": False, "pace": 0.02, "lock": threading.Lock()}

    def sector(case, grid, direction, core_half, s, of, heights=cfd.HEIGHTS, stop=None, on_progress=None):
        with seen["lock"]:
            seen["now"] += 1
            seen["most"] = max(seen["most"], seen["now"])
            if seen["said"]:
                seen["most_after"] = max(seen["most_after"], seen["now"])
        try:
            for n in range(1, 41):
                if stop and stop():
                    raise cfd.CfdError("stopped")
                on_progress(n)
                time.sleep(seen["pace"])
        finally:
            with seen["lock"]:
                seen["now"] -= 1
        return {"speeds": None, "xc": None, "yc": None,
                "info": {"converged": True, "iterations": 40, "moved_pct": 0.0, "moved_over": 0, "stable": True, "seconds": 1.0, "direction_deg": direction, "cells": 1, "shape": [1, 1, 1]}}
    monkeypatch.setattr(cfd, "run_sector", sector)
    monkeypatch.setattr(cfd, "to_grid", lambda res, direction, g: np.zeros((len(cfd.HEIGHTS),) + g.shape))
    monkeypatch.setattr(cfd, "find_openfoam", lambda: {"bin": "", "env": dict(os.environ), "label": "none", "version": "v2606"})
    monkeypatch.setattr(cfd, "keep_awake", lambda on, kernel32=None: False)
    monkeypatch.setattr(cfd, "side_by_side", lambda *a, **k: 4)                      # what a 16-thread laptop gets
    monkeypatch.setattr(cfd, "PACE_AFTER_S", 0.6)
    monkeypatch.setattr(cfd, "PACE_OVER_S", 0.3)
    monkeypatch.setattr(cfd, "PACE_LOOK_S", 0.1)
    monkeypatch.setattr(cfd, "MACHINE_US_16", 0.01)                                  # the estimate of a computer far faster than these "solvers"
    monkeypatch.setattr(cfd, "ONE_SECTOR_US", 0.01)
    return seen


GROUND = dict(half_km=3, res=100)


def test_a_run_that_is_held_back_says_so_and_takes_fewer_at_a_time(slow_solvers, tmp_path):
    said = []

    def log(m):
        said.append(m)
        if "times slower than estimated" in m:
            slow_solvers["said"] = True
    g = tr.from_function(lambda x, y: 1000.0 + 0 * x, 0.0, 30.0, **GROUND)
    slow_solvers["pace"] = 0.05                                                       # far slower than any estimate for these cells
    cfd.run(g, [30.0 * i for i in range(12)], tmp_path / "out", 1500.0, cfd.Settings(cell_m=300.0, buffer_m=1500.0, layers=12), log=log)
    assert "4 at a time (few, so that the computer can still be worked on)" in said[0] and "this one has not been measured" in said[0]
    slow = [m for m in said if "times slower than estimated" in m]
    assert len(slow) == 1                                                            # said once, not every two seconds
    assert "From here on 2 wind directions run at a time instead of 4" in slow[0] and "Stop the CFD run" in slow[0]
    assert "weak charger" in slow[0]                                                 # the system itself reports nothing here
    assert slow_solvers["most"] == 4 and slow_solvers["most_after"] <= 2
    assert (tmp_path / "out" / "cfd.npz").is_file() and not cfd.running_file().exists()


def test_a_count_the_user_chose_is_kept_and_the_run_only_says_that_it_is_slow(slow_solvers, tmp_path):
    said = []
    g = tr.from_function(lambda x, y: 1000.0 + 0 * x, 0.0, 30.0, **GROUND)
    slow_solvers["pace"] = 0.05
    cfd.run(g, [30.0 * i for i in range(9)], tmp_path / "out", 1500.0, cfd.Settings(cell_m=300.0, buffer_m=1500.0, layers=12, workers=3), log=said.append)
    slow = [m for m in said if "times slower than estimated" in m]
    assert "3 at a time (as you chose)" in said[0] and len(slow) == 1 and "From here on" not in slow[0]
    assert slow_solvers["most"] == 3


def test_a_stop_from_outside_the_page_ends_the_run(slow_solvers, tmp_path):
    g = tr.from_function(lambda x, y: 1000.0 + 0 * x, 0.0, 30.0, **GROUND)
    slow_solvers["pace"] = 0.5                                                        # a run that would take a minute
    out = {}

    def go():
        try:
            cfd.run(g, [30.0 * i for i in range(12)], tmp_path / "out", 1500.0, cfd.Settings(cell_m=300.0, buffer_m=1500.0, layers=12), log=lambda m: None)
        except cfd.CfdError as e:
            out["error"] = str(e)
    assert solvers.stop_from_outside(0.2, lambda m: None) == 1                       # nothing is running yet
    t = threading.Thread(target=go)
    t.start()
    t0 = time.time()
    while slow_solvers["now"] < 4 and time.time() - t0 < 20:
        time.sleep(0.05)
    assert solvers.going()["pid"] == os.getpid()
    said = []
    t1 = time.time()
    assert solvers.stop_from_outside(10.0, said.append) == 0
    t.join(15)
    assert not t.is_alive() and out["error"] == "stopped" and time.time() - t1 < 10
    assert "The CFD run was stopped" in said[0]
    assert not cfd.running_file().exists() and not cfd.stop_file().exists() and not (tmp_path / "out" / "cfd.npz").exists()
    assert solvers.going() is None


def test_solvers_are_ended_by_their_own_numbers_when_the_program_does_not_answer(own_folder):
    sleeper = [sys.executable, "-c", "import time; time.sleep(120)"]
    mine, other = subprocess.Popen(sleeper), subprocess.Popen(sleeper)
    name = os.path.splitext(os.path.basename(os.path.realpath(sys.executable)))[0]
    try:
        time.sleep(0.5)
        if os.name != "nt":                            # the name the system itself gives the process ("python", "python3", ...)
            with open(f"/proc/{mine.pid}/comm", encoding="utf-8") as fh:
                name = fh.read().strip()
        cfd.running_file().write_text(json.dumps({"pid": os.getpid(), "started": "now", "solvers": [
            {"pid": mine.pid, "program": name}, {"pid": other.pid, "program": "simpleFoam"}]}))     # that number is another program's now
        said = []
        assert solvers.stop_from_outside(0.6, said.append) == 0                      # nobody answers the request: this test is not a run
        mine.wait(10)
        assert mine.poll() is not None and other.poll() is None
        assert "did not answer within 1 seconds, so its 1 solver was ended directly" in said[0]
    finally:
        for p in (mine, other):
            if p.poll() is None:
                p.kill()
        cfd.running_file().unlink(missing_ok=True)
        cfd.stop_file().unlink(missing_ok=True)


def test_a_record_left_by_a_copy_that_crashed_is_cleared_away(own_folder):
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    cfd.running_file().write_text(json.dumps({"pid": gone.pid, "started": "then", "solvers": []}))
    assert solvers.going() is None and not cfd.running_file().exists()
    assert solvers.stop_from_outside(0.2, lambda m: None) == 1


def test_the_count_is_chosen_from_what_was_measured():
    rows = [{"solvers": 1, "us_machine": 5.0, "slowed": 1.1}, {"solvers": 2, "us_machine": 2.8, "slowed": 1.3},
            {"solvers": 4, "us_machine": 2.6, "slowed": 1.9}, {"solvers": 8, "us_machine": 2.0, "slowed": 4.0}]
    best, why = solvers.choose(rows)
    assert best == 2 and "more than 2 at a time gains less than 10 %" in why and "with 8 at a time the computer could hardly be worked on" in why
    assert solvers.choose(rows[:3] + [{"solvers": 8, "us_machine": 1.2, "slowed": 1.5}])[0] == 8
    assert solvers.choose([{"solvers": 1, "us_machine": 5.0, "slowed": 1.0}, {"solvers": 2, "us_machine": 9.0, "slowed": 2.0}])[0] == 1    # ten solvers did less than one
    assert solvers.choose([{"solvers": 1, "us_machine": 5.0, "slowed": 9.0}])[0] == 1                                                  # nothing usable: the fewest


def test_the_command_line_stops_measures_and_chooses(own_folder, capsys):
    assert solvers.main(["stop"]) == 1 and "No CFD run of Bohemian Wind is going" in capsys.readouterr().out
    assert solvers.main(["use", "2"]) == 0 and cfd.chosen() == 2
    assert "You chose 2 at a time" in capsys.readouterr().out
    assert solvers.main(["use", "auto"]) == 0 and cfd.chosen() is None
    assert solvers.main(["use", "many"]) == 2
    from bohemian_wind.__main__ import main
    assert main(["cfd", "status"]) == 0 and "has not been measured" in capsys.readouterr().out


@pytest.mark.skipif(not cfd.available(), reason="OpenFOAM is not on this computer")
def test_this_computer_is_measured_and_the_run_uses_what_was_found(own_folder, monkeypatch):
    monkeypatch.setattr(solvers, "ITERATIONS", 12)
    said = []
    got = solvers.measure((1, 2), said.append)
    assert [r["solvers"] for r in got["rows"]] in ([1, 2], [1]) and got["best"] in (1, 2) and got["cells"] > 50000
    assert all(0.2 < r["us_machine"] < 500 and r["us_each"] >= r["us_machine"] and r["slowed"] > 0.3 for r in got["rows"])
    assert all(0.01 < r["written_mb_min"] < 2000 and r["free_gb"] > 0 for r in got["rows"])       # memory and disk writing are watched
    assert cfd.measured()["best"] == got["best"] and any("from now on" in m for m in said)
    e = cfd.estimate(4000.0, cfd.Settings(cell_m=200.0), 12)
    assert e["workers"] == min(got["best"], max(1, (os.cpu_count() or 2) - 1)) and e["basis"] == "this computer"
    from bohemian_wind import toolbox
    rec = toolbox.run("cfd_solvers", {"measure": False, "use": "1"}, out=own_folder / "tool", log=lambda m: None)
    assert cfd.chosen() == 1 and "solves 1 wind direction at a time: your own choice" in rec["result"]["headline"]
    rec = toolbox.run("cfd_solvers", {"measure": False}, out=own_folder / "tool2", log=lambda m: None)
    assert cfd.chosen() is None and rec["result"]["data"]["at_a_time"] == e["workers"] and rec["result"]["tables"][0]["rows"]
