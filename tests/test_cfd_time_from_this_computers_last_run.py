"""The time a CFD run foretells comes from what this computer showed in its own last run.

What was fixed before the first run of these tests:
  1. a run writes down the pace it showed, and the next run's first line gives its hours from that pace and says so, with the
     day of that run;
  2. the figure a run is judged against ("held back", fewer at a time) stays what it was: other computers, or the measurement;
  3. a run on its battery says nothing of one on mains power, and a note of another computer is not used;
  4. a whole run counts for more than the short measurement of the same count of solvers, unless the measurement is the later;
  5. a computer that has shown nothing yet is told so, as before.
Until 61b5c27 every run on a computer nobody had measured began with the hours of other computers: on a laptop that works at
6.0 microseconds a cell and iteration the first line said 2.5 hours and the third minute said 8 (the trial of 24 December 2026).

Run: python -m pytest tests/test_cfd_time_from_this_computers_last_run.py -q"""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain as tr  # noqa: E402
from bohemian_wind.flow import cfd  # noqa: E402
from test_cfd_on_a_held_back_computer import GROUND, own_folder, slow_solvers  # noqa: E402, F401  (a computer of its own, and sectors at a pace the test sets)

QUICK = cfd.Settings(cell_m=200.0)


def today() -> str:
    t = time.localtime()
    return f"on {t.tm_mday} {time.strftime('%B %Y', t)}"


def mains(monkeypatch, battery: bool = False):
    monkeypatch.setattr(cfd, "power_state", lambda *a, **k: {"battery": battery, "saver": False})


def test_a_run_writes_its_pace_down_and_the_next_one_starts_from_it(slow_solvers, tmp_path, monkeypatch):  # noqa: F811
    mains(monkeypatch)
    g = tr.from_function(lambda x, y: 1000.0 + 0 * x, 0.0, 30.0, **GROUND)
    s = cfd.Settings(cell_m=300.0, buffer_m=1500.0, layers=12)
    slow_solvers["pace"] = 0.05

    def run(folder) -> list:
        said = []
        cfd.run(g, [30.0 * i for i in range(12)], tmp_path / folder, 1500.0, s, log=said.append)
        return said
    first = run("one")
    assert "going by other computers" in first[0] and cfd.estimate(1500.0, s, 12)["basis"] == "other computers"
    rows = cfd.ran()
    assert rows and all(r["us_machine"] > 0 and r["battery"] is False and r["at"][:10] == time.strftime("%Y-%m-%d") for r in rows)
    e = cfd.estimate(1500.0, s, 12)
    row = min(rows, key=lambda r: abs(r["solvers"] - e["workers"]))
    assert e["time_basis"] == "last run" and e["us_time"] == row["us_machine"]
    assert e["hours_at_most"] == round(e["cells_per_sector"] * 12 * s.iterations * row["us_machine"] * 1e-6 / 3600.0, 1)
    assert e["us"] == 0.01 and e["basis"] == "other computers"                       # what the run is judged against has not moved
    second = run("two")
    assert f"at the pace of this computer's last CFD run ({row['us_machine']:.1f} microseconds a cell and iteration, {today()})" in second[0]
    assert "going by other computers" not in second[0]
    slow = [m for m in second if "times slower than" in m]
    assert len(slow) == 1 and "slower than on other computers of its size" in slow[0] and "From here on 2 wind directions run at a time instead of 4" in slow[0]


def test_a_computer_that_has_shown_nothing_is_told_so(own_folder, monkeypatch):  # noqa: F811
    mains(monkeypatch)
    e = cfd.estimate(8000.0, QUICK, 12)
    assert cfd.ran() == [] and e["time_basis"] == "other computers" and e["us_time"] == e["us"] and e["time_seen"] is None
    assert "going by other computers: this one has not been measured" in cfd.start_line(e, 12)


def test_the_laptop_of_the_trial_is_told_eight_hours_and_not_two_and_a_half(own_folder, monkeypatch):  # noqa: F811
    """24 December 2026: 12 directions of 337,080 cells, 4 at a time. The first line said 2.5 hours, the third minute 8."""
    mains(monkeypatch)
    monkeypatch.setattr(cfd, "side_by_side", lambda *a, **k: 4)
    monkeypatch.setattr(cfd, "axis_nodes", lambda *a, **k: list(range(int(round((337080 / cfd.Settings().layers) ** 0.5)) + 1)))
    s = cfd.Settings(cell_m=100.0)
    before = cfd.estimate(4000.0, s, 12)
    assert before["hours_at_most"] == pytest.approx(4.2, abs=0.15) and before["hours"] == pytest.approx(2.5, abs=0.1)
    cfd.remember_pace(6.0, 4, before["cells_per_sector"], {"battery": False, "saver": False, "clock_pct": 84.0})
    after = cfd.estimate(4000.0, s, 12)
    assert after["hours_at_most"] == pytest.approx(8.1, abs=0.3) and after["us"] == before["us"]
    line = cfd.start_line(after, 12)
    assert "at most 8" in line and "at the pace of this computer's last CFD run (6.0 microseconds a cell and iteration" in line and "4 at a time" in line


def test_battery_and_mains_power_each_keep_their_own_pace(own_folder, monkeypatch):  # noqa: F811
    mains(monkeypatch)
    cfd.remember_pace(4.0, 4, 300000, {"battery": False, "saver": False})
    cfd.remember_pace(11.0, 2, 300000, {"battery": True, "saver": False})
    monkeypatch.setattr(cfd, "side_by_side", lambda *a, **k: 4)
    assert cfd.estimate(8000.0, QUICK, 12)["us_time"] == 4.0
    mains(monkeypatch, battery=True)
    e = cfd.estimate(8000.0, QUICK, 12)
    assert e["us_time"] == 11.0 and e["held_back"] and e["time_basis"] == "last run"
    cfd.remember_pace(9.0, 2, 300000, {"battery": True, "saver": False})             # the last run with that count and power takes the row
    assert [r["us_machine"] for r in cfd.ran()] == [9.0, 4.0] and cfd.estimate(8000.0, QUICK, 12)["us_time"] == 9.0
    (own_folder / cfd.RAN).write_text(json.dumps({"processors": os.cpu_count(), "system": sys.platform, "rows": [{"solvers": 2, "us_machine": 9.0, "at": "2026-12-24 14:11", "battery": True}]}))
    mains(monkeypatch)
    assert cfd.estimate(8000.0, QUICK, 12)["time_basis"] == "other computers"       # only a run on its battery is known: nothing for mains power


def test_the_pace_of_another_computer_is_not_used(own_folder, monkeypatch):  # noqa: F811
    mains(monkeypatch)
    row = {"solvers": 4, "us_machine": 6.0, "at": "2026-12-24 14:11", "battery": False}
    (own_folder / cfd.RAN).write_text(json.dumps({"processors": (os.cpu_count() or 2) + 4, "system": sys.platform, "rows": [row]}))
    assert cfd.ran() == [] and cfd.estimate(8000.0, QUICK, 12)["time_basis"] == "other computers"
    (own_folder / cfd.RAN).write_text("not a record")
    assert cfd.ran() == [] and cfd.estimate(8000.0, QUICK, 12)["time_basis"] == "other computers"


def test_a_whole_run_counts_for_more_than_the_measurement_unless_that_is_the_later(own_folder, monkeypatch):  # noqa: F811
    mains(monkeypatch)
    measured = {"best": 2, "processors": os.cpu_count(), "system": sys.platform, "at": "2026-12-24 01:00", "why": "x",
                "rows": [{"solvers": 2, "us_machine": 2.5, "us_each": 5.0, "slowed": 1.2, "free_gb": 9.0}]}
    (own_folder / cfd.MEASURED).write_text(json.dumps(measured))
    (own_folder / cfd.RAN).write_text(json.dumps({"processors": os.cpu_count(), "system": sys.platform, "rows": [{"solvers": 2, "us_machine": 3.4, "at": "2026-12-24 14:11", "battery": False}]}))
    e = cfd.estimate(4000.0, QUICK, 12)
    assert e["workers"] == min(2, max(1, (os.cpu_count() or 2) - 1))
    if e["workers"] == 2:
        assert e["basis"] == "this computer" and e["us"] == 2.5 and e["time_basis"] == "last run" and e["us_time"] == 3.4
        assert "as measured on this computer" in cfd.start_line(e, 12) and "last CFD run (3.4" in cfd.start_line(e, 12)
        (own_folder / cfd.MEASURED).write_text(json.dumps({**measured, "at": "2026-12-25 09:00"}))      # measured again after that run
        e = cfd.estimate(4000.0, QUICK, 12)
        assert e["time_basis"] == "this computer" and e["us_time"] == 2.5 and "at the pace measured on this computer" in cfd.start_line(e, 12)
