"""CNOSSOS-EU between a source and a receiver: the published test cases, and what must hold over hills.
Run: python -m pytest tests/test_cnossos.py -q"""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain as tr, toolbox  # noqa: E402
from bohemian_wind.environment import cnossos as cn, noise_bands as nb  # noqa: E402

# ISO/TR 17534-4:2020, TC01 to TC07: a source of 93 dB in every band, 1 m high at (10, 10), a receiver at (200, 50), 10 °C and 70 %,
# half of the time each kind of air. dB(A) by band and in all: the middle of the limits a public declaration of conformity prints.
CASES = {"TC01": [13.75, 23.79, 31.17, 36.40, 39.26, 39.29, 34.61, 16.17, 44.12], "TC02": [11.87, 21.91, 29.29, 33.59, 34.29, 37.41, 32.73, 14.29, 41.27],
         "TC03": [10.01, 20.06, 26.71, 26.51, 33.70, 35.56, 30.87, 12.44, 39.14], "TC04": [11.71, 21.75, 29.13, 33.17, 34.23, 37.26, 32.57, 14.14, 41.09],
         "TC05": [11.06, 21.11, 28.48, 33.71, 36.57, 36.61, 31.91, 13.44, 41.43], "TC06": [11.33, 21.37, 28.73, 31.79, 36.60, 36.87, 32.18, 13.72, 41.31],
         "TC07": [6.50, 15.48, 21.39, 24.69, 24.36, 22.66, 15.18, -6.15, 29.83]}
DP = math.hypot(190.0, 40.0)
EVEN = (np.arange(2000) + 0.5) / 2000
CREST = np.sort(np.r_[EVEN, 175 / 190])                                    # with the edge of the slope at x = 185 among the points
u = np.linalg.solve(np.array([[190.0, -165.0], [40.0, 420.0]]), np.array([90.0, 230.0]))[0]
WALL = np.sort(np.r_[EVEN, u])                                             # with the wall among them


def soils(t, a, b, c):
    x = 10 + 190 * t
    return np.where(x < 50, a, np.where(x < 150, b, c))


def slope(t):
    return np.interp(10 + 190 * t, [10, 120, 185, 205], [0, 0, 10, 10])


@pytest.mark.parametrize("name, t, heights, g, g_source, z_receiver", [
    ("TC01", EVEN, 0 * EVEN, 0 * EVEN, 0.0, 4.0), ("TC02", EVEN, 0 * EVEN, 0 * EVEN + 0.5, 0.5, 4.0), ("TC03", EVEN, 0 * EVEN, 0 * EVEN + 1, 1.0, 4.0),
    ("TC04", EVEN, 0 * EVEN, soils(EVEN, 0.2, 0.5, 0.9), 0.2, 4.0), ("TC05", EVEN, slope(EVEN), soils(EVEN, 0.9, 0.5, 0.2), 0.9, 14.0),
    ("TC06", CREST, slope(CREST), soils(CREST, 0.9, 0.5, 0.2), 0.9, 11.5), ("TC07", WALL, np.where(WALL == u, 6.0, 0.0), soils(WALL, 0.9, 0.5, 0.2), 0.9, 4.0)])
def test_the_published_cases(name, t, heights, g, g_source, z_receiver):
    d = math.hypot(DP, z_receiver - 1.0)
    base = 93.0 - 20 * math.log10(d) - 11.0 - nb.air_absorption(10, 70) * d / 1000 + nb.A_WEIGHT
    both = [base - cn.attenuation(t, heights[None], DP, 1.0, z_receiver, g[None], g_source, fav)[0] for fav in (False, True)]
    lv = nb.add(np.stack(both), axis=0) - 10 * math.log10(2)
    assert np.allclose(np.r_[lv, nb.add(lv)], CASES[name], atol=0.02), np.round(np.r_[lv, nb.add(lv)] - CASES[name], 3)


ONE = [{"id": "T1", "x": 0.0, "y": 0.0}]
M = nb.METHODS["cnossos_2015"]


def level(grid, homes, g=0.5, **kw):
    p = nb.paths(grid, ONE, homes, 120.0, 160.0, 4.0, cnossos_g=nb.own_ground(M, g))
    return nb.levels(nb.transfer(p, M, g=g, **kw), nb.generic(105.0))["total"]


def test_hard_ground_under_a_turbine_by_hand():
    g = tr.from_function(lambda x, y: 1000 + 0 * x, 0.0, 36.0, half_km=4, res=50)
    got = level(g, [{"name": "h", "x": 800.0, "y": 0.0}], 0.0)[0]
    d = math.hypot(800, 116)
    want = float(nb.add(nb.generic(105.0) - 20 * math.log10(d) - 11 + 3 - nb.air_absorption(10, 70) * d / 1000))       # 3 dB louder within 30 (hs + hr)
    assert got == pytest.approx(want, abs=1e-6)
    p = nb.paths(g, ONE, [{"name": "h", "x": 800.0, "y": 0.0}], 120.0, 160.0, 4.0, cnossos_g=0.0)
    a, b, mix = (nb.levels(nb.transfer(p, M, favourable=f), nb.generic(105.0))["total"][0] for f in (0.0, 1.0, 0.25))
    assert mix == pytest.approx(10 * math.log10(0.75 * 10 ** (a / 10) + 0.25 * 10 ** (b / 10)))


def test_hills_between_a_turbine_and_a_home():
    homes = [{"name": "h", "x": 1500.0, "y": 0.0}]
    flat, ridge, higher = (tr.from_function(lambda x, y, h=h: 1000.0 + h * np.exp(-((x - 750.0) / 120.0) ** 2), 0.0, 36.0, half_km=3, res=20) for h in (0.0, 150.0, 300.0))
    a, b, c = (float(level(q, homes)[0]) for q in (flat, ridge, higher))
    assert a > b > c and 5 < a - b < 25 and a - c < 32
    still = float(level(ridge, homes, favourable=0.0)[0])
    assert still < b                                                       # sound that goes straight is hidden more than sound that is bent down
    # the same way walked in many pieces or few, and many homes at once or one at a time
    rng = np.random.default_rng(3)
    hills = tr.from_function(lambda x, y: 900 + 80 * np.sin(x / 700.0) * np.cos(y / 500.0), 0.0, 36.0, half_km=3, res=25)
    many = [{"name": str(i), "x": float(x), "y": float(y)} for i, (x, y) in enumerate(rng.uniform(-2500, 2500, (40, 2)))]
    whole = level(hills, many)
    assert np.allclose(whole, [level(hills, [q])[0] for q in many]) and np.isfinite(whole).all()


def test_the_tools_take_it(tmp_path):
    from bohemian_wind.toolbox.noise_bands import _example
    ex = _example(tmp_path)
    r = toolbox.run("noise_bands", {**ex, "method": "cnossos_2015", "map": False}, out=tmp_path / "o", log=lambda m: None)["result"]
    d = r["data"]
    assert d["highest_dba"] == pytest.approx(d["by_method_at_the_loudest"]["cnossos_2015"]) and "No document that asks for it" in " ".join(r["notes"])
    with pytest.raises(toolbox.ToolError, match="own way"):
        toolbox.run("noise_bands", {**ex, "method": "cnossos_2015", "hills": "thin edges", "map": False}, out=tmp_path / "e", log=lambda m: None)
    q = toolbox.run("noise_receptors", {"turbines": ex["turbines"], "homes": ex["homes"], "terrain": "flat", "map": False, "method": "cnossos_2015", "find_modes": False}, out=tmp_path / "q", log=lambda m: None)["result"]["data"]
    assert q["method"] == "cnossos_2015" and q["homes"][0]["level_dba"] > 40
