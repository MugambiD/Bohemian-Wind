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
from bohemian_wind.flow import cfd, procs, solvers
from bohemian_wind.project import Project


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
    mains = {"battery": False, "saver": False}                                       # a clock below the rated one counts beside the two
    assert cfd.held_back({**mains, "clock_pct": 82.4}) == "its processors work at 82 % of their rated clock, although it is on mains power"
    assert cfd.held_back({**mains, "clock_pct": 100.0}) == cfd.held_back({**mains, "clock_pct": 131.0}) == cfd.held_back({**mains, "clock_pct": None}) == ""
    assert cfd.held_back({"battery": None, "saver": None, "clock_pct": 60.0}) == "its processors work at 60 % of their rated clock"      # the system does not name its power
    assert cfd.held_back({"battery": True, "saver": False, "clock_pct": 60.0}) == "it runs on its battery"      # which explains the clock
    check = cfd.what_to_check({**mains, "clock_pct": 82.4})
    assert "power mode" in check and "maker" in check and "heat" in check and ("Settings, System, Power & battery" in check) == (os.name == "nt")
    assert cfd.what_to_check({"battery": True, "saver": False, "clock_pct": 60.0}) == cfd.what_to_check({**mains, "clock_pct": 100.0}) == ""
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
    assert "From here on 2 wind directions run at a time instead of 4" in slow[0] and '"Stop" ends it' in slow[0]
    assert "weak charger" in slow[0]                                                 # the system itself reports nothing here
    assert slow_solvers["most"] == 4 and slow_solvers["most_after"] <= 2
    assert (tmp_path / "out" / "cfd.npz").is_file() and not cfd.running_file().exists()
    assert not [m for m in said if " hours" in m and "0." in m.split(" hours")[0][-4:]]         # "6 minutes", never "0.1 hours"


@pytest.fixture
def clock(monkeypatch):
    """The computer's own answers taken by the test's: the clock of the processors at work, and mains power."""
    from bohemian_wind.flow import computer
    now = {"at_work": 100.0, "power": {"battery": False, "saver": False}}

    class Computer:
        def read(self):
            return {"disk_mb_min": 1.0, "paging_mb_min": 0.0, "clock_pct": 71.0, "clock_at_work_pct": now["at_work"]}      # those with nothing to do are slow in any case

        def close(self):
            pass
    monkeypatch.setattr(computer, "system", Computer)
    monkeypatch.setattr(computer, "EVERY_S", 0.05)
    monkeypatch.setattr(cfd, "power_state", lambda *a, **k: dict(now["power"]))
    return now


def a_run(slow_solvers, tmp_path, pace: float, estimate: float, log=lambda m: None, n: int = 12) -> list:
    """The log of a run whose solvers go at pace seconds an iteration where the estimate says so many microseconds a cell."""
    said = []
    g = tr.from_function(lambda x, y: 1000.0 + 0 * x, 0.0, 30.0, **GROUND)
    slow_solvers["pace"] = pace
    cfd.MACHINE_US_16 = cfd.ONE_SECTOR_US = estimate
    cfd.run(g, [30.0 * i for i in range(n)], tmp_path / "out", 1500.0, cfd.Settings(cell_m=300.0, buffer_m=1500.0, layers=12), log=lambda m: (said.append(m), log(m)))
    return said


def test_processors_below_their_rated_clock_are_named_with_what_the_user_can_check(slow_solvers, clock, tmp_path):
    """On mains, at 82 % of the clock and just under twice as slow as estimated: the notice of a run that is held back never came."""
    clock["at_work"] = 82.0
    said = a_run(slow_solvers, tmp_path, 0.05, 100.0)
    assert not [m for m in said if "times slower than estimated" in m] and [m for m in said if "at this computer's own pace" in m]
    held = [m for m in said if "held back" in m]
    assert len(held) == 1, held                                                      # once, not at every look
    assert "its processors work at 82 % of their rated clock, although it is on mains power" in held[0]
    assert "What you can check: " in held[0] and "power mode" in held[0] and "maker" in held[0] and "heat" in held[0]
    assert slow_solvers["most"] == 4                                                 # the count stays: fewer would only make the run longer
    assert "82 %" in json.loads((tmp_path / "out" / "cfd.json").read_text(encoding="utf-8"))["held_back"]
    rows = (tmp_path / "out" / "computer.csv").read_text(encoding="utf-8").splitlines()
    assert rows[0].endswith(",power,clock_of_those_at_work_pct") and rows[-1].endswith(",mains,82") and ",71," in rows[-1]


def test_a_clock_that_falls_late_is_said_when_it_falls(slow_solvers, clock, tmp_path):
    def heat(m):
        if "at this computer's own pace" in m:                                       # all is well for the first two minutes
            clock["at_work"] = 64.0
    said = a_run(slow_solvers, tmp_path, 0.05, 100.0, heat)
    held = [i for i, m in enumerate(said) if "held back" in m]
    assert len(held) == 1 and held[0] > next(i for i, m in enumerate(said) if "at this computer's own pace" in m)
    assert "rated clock" in said[held[0]] and "heat" in said[held[0]]


def test_a_clock_as_rated_or_a_battery_says_nothing_of_the_clock(slow_solvers, clock, tmp_path):
    assert not [m for m in a_run(slow_solvers, tmp_path, 0.05, 100.0) if "held back" in m]
    clock["at_work"], clock["power"] = 55.0, {"battery": True, "saver": False}
    said = a_run(slow_solvers, tmp_path, 0.05, 100.0)
    assert "This computer is held back: it runs on its battery." in said[0] and not [m for m in said[1:] if "held back" in m or "What you can check" in m]


def test_a_run_more_than_twice_too_slow_names_the_clock_as_the_reason(slow_solvers, clock, tmp_path):
    clock["at_work"] = 45.0
    slow = [m for m in a_run(slow_solvers, tmp_path, 0.05, 0.01) if "held back" in m]
    assert len(slow) == 1 and "times slower than estimated" in slow[0] and "45 % of their rated clock" in slow[0] and "What you can check: " in slow[0]
    assert "From here on 2 wind directions run at a time instead of 4" in slow[0] and "weak charger" not in slow[0]


def test_only_the_processors_at_work_are_judged():
    from bohemian_wind.flow import computer
    was = [(0, 0)] * 4
    assert computer.of_those_at_work([100, 100, 40, 40], was, [(1, 10), (2, 10), (10, 10), (9, 10)]) == 100      # two at work, two resting at a slow clock
    assert computer.of_those_at_work([80, 90, 40, 40], was, [(1, 10), (2, 10), (10, 10), (9, 10)]) == 85
    assert computer.of_those_at_work([80, 90], was[:2], [(10, 10), (10, 10)]) is None                              # nobody at work: nothing to say
    assert computer.of_those_at_work(None, was, was) is None and computer.of_those_at_work([80, 90], None, was) is None and computer.of_those_at_work([80], was, was) is None


def test_this_computer_says_which_of_its_processors_are_at_work():
    from bohemian_wind.flow import computer
    s = computer.system()
    busy = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(os.cpu_count())]        # one for each: a single one may be moved from one to another
    try:
        time.sleep(1.0)
        a = s._time_spent()
        time.sleep(0.5)
        b = s._time_spent()
    finally:
        for p in busy:
            p.kill()
        for p in busy:
            p.wait()
    assert len(a) == len(b) == os.cpu_count()
    shares = [1 - (j[0] - i[0]) / (j[1] - i[1]) for i, j in zip(a, b) if j[1] > i[1]]
    assert max(shares) > 0.7 and all(-0.05 <= x <= 1.0001 for x in shares), shares
    clocks = s._clocks()
    assert clocks is None or len(clocks) == os.cpu_count() and all(1 < c < 1000 for c in clocks), clocks


def test_work_that_moves_between_processors_is_found_in_the_next_moment(monkeypatch):
    """What GitHub's Windows machine did with one busy program: 42 % of a moment on one processor and 50 % on another. A moment in which
    nobody was kept busy says nothing, so the next one is watched; and a computer at rest is not watched for ever."""
    from bohemian_wind.flow import computer
    monkeypatch.setattr(computer, "LOOK_S", 0.001)

    class Moves(computer._Linux):
        def __init__(self, shares):
            self.shares, self.t, self.spent, self.looks = list(shares), [(0.0, 0.0)] * 4, None, 0

        def _clocks(self):
            return [80.0, 80.0, 40.0, 40.0]

        def _time_spent(self):
            self.looks += 1
            if self.looks % 2 == 0:                                                                             # the end of a moment
                one = self.shares.pop(0) if self.shares else [0.0] * 4
                self.t = [(i + 1.0 - x, a + 1.0) for (i, a), x in zip(self.t, one)]
            return self.t
    assert Moves([[0.42, 0.45, 0.0, 0.1], [0.45, 0.49, 0.0, 0.0], [0.1, 0.9, 0.0, 0.0]]).find_at_work() == 80.0
    still = Moves([])
    assert still.find_at_work() is None and still.looks == 2 * computer.LOOKS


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


def test_only_the_solvers_that_were_written_down_are_ended_when_the_program_does_not_answer(own_folder):
    """A number alone names nobody for long: the process must also have started at the moment that was written down."""
    sleeper = [sys.executable, "-c", "import time; time.sleep(120)"]
    mine, other = subprocess.Popen(sleeper), subprocess.Popen(sleeper)
    try:
        time.sleep(0.3)
        cfd.running_file().write_text(json.dumps({"pid": os.getpid(), "born": procs.born(os.getpid()), "started": "now", "solvers": [
            {"pid": mine.pid, "born": procs.born(mine.pid), "program": "simpleFoam"},
            {"pid": other.pid, "born": "12345", "program": "simpleFoam"}]}))         # that number is another process's by now
        said = []
        assert solvers.stop_from_outside(0.6, said.append) == 0                      # nobody answers the request: this test is not a run
        mine.wait(10)
        assert mine.poll() is not None and other.poll() is None
        assert "did not answer within 1 seconds, so its 1 solver was ended directly" in said[0]
    finally:
        for p in (mine, other):
            if p.poll() is None:
                p.kill()
            p.wait()
        cfd.running_file().unlink(missing_ok=True)
        cfd.stop_file().unlink(missing_ok=True)


def test_what_a_copy_that_crashed_left_is_ended_taken_away_and_said(own_folder, tmp_path, monkeypatch):
    monkeypatch.setattr(cfd, "case_places", lambda: [str(tmp_path)])
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    left, other = (subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"]) for _ in range(2))
    case, stranger = tmp_path / "bw-cfd-left", tmp_path / "bw-cfd-of-another-program"
    for d in (case, stranger):
        d.mkdir()
        (d / "file").write_text("x")
    try:
        time.sleep(0.3)
        cfd.running_file(gone.pid).write_text(json.dumps({"pid": gone.pid, "born": "1", "started": "2026-12-24 03:10:00", "work": str(case), "what": "run", "solvers": [
            {"pid": left.pid, "born": procs.born(left.pid), "program": "simpleFoam"}, {"pid": other.pid, "born": "1", "program": "simpleFoam"}]}))
        assert solvers.going() is None                                               # that copy is gone: no run is going on
        said = solvers.tidy()
        left.wait(10)
        assert other.poll() is None and not case.exists() and stranger.exists()       # only what was written down, or signed
        assert len(said) == 1 and "ended in the middle of a CFD run that began at 2026-12-24 03:10" in said[0]
        assert "1 solver was still at work and has been ended" in said[0] and "case folder was taken away" in said[0] and "last completed result is as it was" in said[0]
        assert solvers.tidy() == [] and not list(own_folder.glob("cfd-*"))              # said once
        (stranger / cfd.OWNER).write_text(json.dumps({"pid": gone.pid, "born": "1"}))   # signed by a copy that is gone: ours to take away
        assert "1 case folder that earlier CFD runs had left" in solvers.tidy()[0] and not stranger.exists()
    finally:
        for p in (left, other):
            if p.poll() is None:
                p.kill()
            p.wait()


def test_a_stored_run_is_put_back_when_the_program_ended_while_it_was_being_replaced(tmp_path):
    p = Project.create(tmp_path / "p", "Hill", 0.0, 30.0, 1000)
    aside = p.folder / "cfd" / "earlier" / "20261224-031000"
    aside.mkdir(parents=True)
    for n in ("cfd.npz", "cfd.json", "cfd_key.json"):
        (aside / n).write_text("the stored run")
    note = p.folder / "cfd" / "run-in-progress.json"
    note.write_text(json.dumps({"aside": "cfd/earlier/20261224-031000", "pid": os.getpid(), "born": procs.born(os.getpid())}))
    Project.open(p.folder)
    assert aside.is_dir() and not (p.folder / "cfd" / "cfd.npz").exists()               # the copy that makes the new run is at work
    note.write_text(json.dumps({"aside": "cfd/earlier/20261224-031000", "pid": os.getpid(), "born": "1"}))
    Project.open(p.folder)
    assert (p.folder / "cfd" / "cfd.npz").read_text() == "the stored run" and (p.folder / "cfd" / "cfd_key.json").is_file()
    assert not aside.exists() and not note.exists()


def test_times_and_counts_are_said_as_one_says_them():
    assert [cfd.hours_words(h) for h in (0.1, 0.004, 0.017, 1.0, 1.4, 2.04, 7.26, 11.6)] == ["6 minutes", "1 minute", "1 minute", "60 minutes", "84 minutes", "2 hours", "7.3 hours", "12 hours"]
    e = cfd.estimate(4000.0, cfd.Settings(cell_m=200.0), 1)
    assert cfd.start_line(e, 1).startswith("CFD: 1 wind direction, ") and "1 wind directions" not in cfd.start_line(e, 1)


def test_the_computer_is_read_in_a_moment_and_never_holds_the_run_up(tmp_path):
    """The table beside a run says what the computer was short of. Reading it must cost the run nothing."""
    from bohemian_wind.flow import computer
    t = time.time()
    m = computer.Meter(tmp_path, lambda: 2)
    assert time.time() - t < 0.5                                                     # the run goes on at once
    s = computer._Windows() if os.name == "nt" else computer._Linux()
    time.sleep(0.3)
    got = s.read()
    assert time.time() - t < 5 and set(got) == {"disk_mb_min", "paging_mb_min", "clock_pct", "clock_at_work_pct"}
    assert all(v is None or 0 <= v < 1e7 for v in got.values())
    if os.name == "nt":
        assert got["paging_mb_min"] is not None and all(got[k] is None or 0 < got[k] <= 400 for k in ("clock_pct", "clock_at_work_pct"))
        buf, n = (ctypes.c_ulong * 256)(), ctypes.c_ulong()
        assert s.nt.NtQuerySystemInformation(2, buf, ctypes.sizeof(buf), ctypes.byref(n)) == 0
        assert abs(buf[11] * 4096 / 1e9 - cfd.memory_gb(free=True)) < 1.0            # the free memory stands where the table of the system has it
        assert "PdhOpenQuery" not in open(computer.__file__, encoding="utf-8").read()
    m.look()
    assert "GB of memory free" in m.words() and len((tmp_path / "computer.csv").read_text().splitlines()) == 2
    t = time.time()
    m.close()
    assert time.time() - t < 2.5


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
