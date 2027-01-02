"""After a turbine was moved, what did not change is not worked out again: and the figures are the same, to the last digit, as when all of it is."""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import standing, terrain  # noqa: E402
from bohemian_wind.environment import visibility as vs  # noqa: E402
from bohemian_wind.flow import linear  # noqa: E402


@pytest.fixture(scope="module")
def grid():
    return terrain.from_function(lambda x, y: 1500.0 + 180.0 * np.exp(-((x - 800) ** 2 + (y + 400) ** 2) / 9e5) + 60.0 * np.sin(x / 700.0) * np.cos(y / 900.0), -5.0, 35.0, 6.0, 100.0)


FARM = [{"x": -1500.0 + 620.0 * i, "y": 300.0 * (i % 2) - 200.0, "hub_m": 115.0, "rotor_m": 170.0} for i in range(6)]


def same(a: dict, b: dict) -> bool:
    return a.keys() == b.keys() and all(np.array_equal(a[k], b[k]) for k in a)


def test_every_direction_of_the_wind_gives_what_it_gave_alone(grid):
    alone = []
    for d in range(0, 360, 30):
        linear._LAST.clear()
        alone.append(linear.speedup(grid.elev, grid.res, d, 110.0, 0.03))
    linear._LAST.clear()
    for d, was in zip(range(0, 360, 30), alone):
        now = linear.speedup(grid.elev, grid.res, d, 110.0, 0.03)
        assert np.array_equal(now.speedup, was.speedup) and np.array_equal(now.turning_deg, was.turning_deg)


def test_another_height_roughness_or_grid_is_worked_out_anew(grid):
    first = linear.speedup(grid.elev, grid.res, 90.0, 110.0, 0.03).speedup
    for height, z0, res, elev in ((80.0, 0.03, grid.res, grid.elev), (110.0, 0.3, grid.res, grid.elev), (110.0, 0.03, 50.0, grid.elev), (110.0, 0.03, grid.res, grid.elev[:90])):
        now = linear.speedup(elev, res, 90.0, height, z0).speedup
        linear._LAST.clear()
        assert np.array_equal(now, linear.speedup(elev, res, 90.0, height, z0).speedup)
    assert np.array_equal(first, linear.speedup(grid.elev, grid.res, 90.0, 110.0, 0.03).speedup)


def test_the_view_of_a_farm_after_one_turbine_moved_is_that_of_the_whole_farm_anew(grid, monkeypatch):
    vs._KEPT.clear()
    vs.zone(grid, FARM, 3000.0)
    moved = [dict(q) for q in FARM]
    moved[2]["y"] += 90.0
    asked, real = [], vs.seen_from_cells
    monkeypatch.setattr(vs, "seen_from_cells", lambda *a, **k: asked.append(a[1:3]) or real(*a, **k))
    now = vs.zone(grid, moved, 3000.0)
    assert asked == [(moved[2]["x"], moved[2]["y"])]                            # the one that moved, and no other
    vs._KEPT.clear()
    assert same(now, vs.zone(grid, moved, 3000.0))


def test_other_ground_trees_or_eyes_are_looked_at_anew(grid):
    import copy
    vs._KEPT.clear()
    vs.zone(grid, FARM, 3000.0)
    trees, lower = np.where(grid.mesh()[0] > 0, 12.0, 0.0), copy.deepcopy(grid)
    lower.elev = grid.elev * 0.99
    for g, more in ((grid, {"cover": trees}), (lower, {}), (grid, {"eye_m": 5.0}), (grid, {"k": 0.0})):
        now = vs.zone(g, FARM, 3000.0, **more)
        vs._KEPT.clear()
        assert same(now, vs.zone(g, FARM, 3000.0, **more))


def test_no_more_is_kept_than_was_said(grid, monkeypatch):
    vs._KEPT.clear()
    monkeypatch.setattr(vs, "KEPT_MB", 0.02)
    got = vs.zone(grid, FARM, 3000.0)
    assert len(vs._KEPT) < len(FARM) and (len(vs._KEPT) == 1 or sum(v[2].nbytes for v in vs._KEPT.values()) <= 0.02 * 2 ** 20)
    vs._KEPT.clear()
    monkeypatch.undo()
    assert same(got, vs.zone(grid, FARM, 3000.0))


def test_the_view_of_every_model_comes_after_the_results_somebody_waits_for(monkeypatch):
    """The costs wait for the design, and the view of every model waits for nobody: it came before them."""
    import types
    keys = ("decision_record", "model_lineup", "cash_flow", "visibility", "design_chain")
    rows = [{"key": k, "title": k, "kind": "tool", "state": "stale", "why": ["moved"], "at": "", "seconds": 1.0, "folder": ""} for k in keys]
    monkeypatch.setattr(standing, "listing", lambda p, now=None: rows)
    now = types.SimpleNamespace(run_of=lambda k, stages=False: ("", {"tool": k, "inputs": {}}, ["moved"]), after=lambda rec: {"design_chain"} if rec["tool"] == "cash_flow" else set())
    order = [r["key"] for r in standing.plan(types.SimpleNamespace(s={"map": {}}), now)]
    assert order == ["design_chain", "visibility", "cash_flow", "model_lineup", "decision_record"]
