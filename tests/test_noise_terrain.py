"""The IOA Good Practice Guide's terrain corrections for noise. Run: python -m pytest tests/test_noise_terrain.py -q"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain as tr  # noqa: E402
from bohemian_wind.environment import noise  # noqa: E402

T = [{"id": "T1", "x": 0.0, "y": 0.0}]
R = [{"name": "H1", "x": 1500.0, "y": 0.0}]
HUB, ROTOR, LW = 120.0, 160.0, 105.0


def run(ground):
    g = tr.from_function(ground, -1.9, 36.6, half_km=3, res=20, source="invented")
    plain = noise.at_receptors(g, T, R, HUB, LW)["receptors"][0]
    gpg = noise.at_receptors(g, T, R, HUB, LW, terrain_corrections_on=True, rotor_m=ROTOR)["receptors"][0]
    return plain, gpg


def test_flat_ground_changes_nothing():
    plain, gpg = run(lambda x, y: 1500.0 + 0 * x)
    assert gpg["level_dba_precise"] == plain["level_dba_precise"]
    assert (gpg["terrain_correction_db"], gpg["concave_paths"], gpg["hidden_tips"]) == (0.0, 0, 0)


def test_a_valley_adds_three_decibels():
    # turbine and home on the rims of a valley 150 m deep: the path runs far above the ground
    plain, gpg = run(lambda x, y: 1500.0 - 150.0 * np.exp(-((x - 750.0) / 400.0) ** 2) + 0 * y)
    assert gpg["concave_paths"] == 1 and gpg["hidden_tips"] == 0
    assert gpg["level_dba_precise"] - plain["level_dba_precise"] == pytest.approx(3.0, abs=0.01)


def test_a_ridge_that_hides_the_tip_takes_two_off():
    # a ridge 250 m high between them, above the line from the blade tip (200 m) to the home
    plain, gpg = run(lambda x, y: 1500.0 + 250.0 * np.exp(-((x - 750.0) / 120.0) ** 2) + 0 * y)
    assert gpg["hidden_tips"] == 1 and gpg["concave_paths"] == 0
    assert gpg["level_dba_precise"] - plain["level_dba_precise"] == pytest.approx(-2.0, abs=0.01)


def test_propagation_carries_the_same_corrections():
    g = tr.from_function(lambda x, y: 1500.0 - 150.0 * np.exp(-((x - 750.0) / 400.0) ** 2) + 0 * y, -1.9, 36.6, half_km=3, res=20)
    p = noise.propagation(g, T, R, HUB, terrain_corrections_on=True, rotor_m=ROTOR)
    lvl = noise.at_receptors(g, T, R, HUB, LW, terrain_corrections_on=True, rotor_m=ROTOR)["receptors"][0]["level_dba_precise"]
    assert LW + p[0, 0] == pytest.approx(lvl, abs=0.01)
    with pytest.raises(ValueError):
        noise.propagation(g, T, R, HUB, terrain_corrections_on=True)


def test_project_setting(tmp_path):
    pytest.importorskip("py_wake")
    from datetime import date

    from bohemian_wind import demo
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=lambda m: None)
    before = p.result("environment")
    p.update("environment", {"terrain_corrections": True})
    assert p.status("environment") == "stale"
    p.run("environment", log=lambda m: None)
    after = p.result("environment")
    assert "IOA Good Practice Guide" in after["noise"]["method"] and after["noise"]["terrain_corrections"] is True
    head = (p.folder / "environment" / "noise_at_homes.csv").read_text(encoding="utf-8").splitlines()[0]
    assert head.endswith("terrain_correction_db,paths_across_concave_ground,blade_tips_hidden")
    assert before["noise"]["n_receptors"] == after["noise"]["n_receptors"]
