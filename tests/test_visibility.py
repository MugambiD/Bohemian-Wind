"""Where turbines can be seen: the horizon, a ridge, both ways along a line, and the sweep against lines walked one by one.
Run: python -m pytest tests/test_visibility.py -q"""
import csv
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import gridfile, terrain as tr, toolbox  # noqa: E402
from bohemian_wind.environment import visibility as vs  # noqa: E402
from bohemian_wind.toolbox import visibility as tool  # noqa: E402

quiet = lambda m: None  # noqa: E731
ONE = {"id": "T1", "x": 0.0, "y": 0.0, "hub_m": 100.0, "rotor_m": 120.0, "own": True}


def ground(fn, half_km=10, res=100):
    return tr.from_function(fn, 0.0, 36.0, half_km=half_km, res=res)


def test_the_curve_of_the_earth_as_the_scottish_guidance_prints_it():
    for km, m in ((5, 1.7), (10, 6.7), (15, 15.0), (20, 26.7), (25, 41.7), (30, 60.1)):
        assert float(vs.drop(km * 1000.0)) == pytest.approx(m, abs=0.05)
    assert vs.drop(vs.horizon_m(30.0)) == pytest.approx(30.0)


def test_a_level_plain_hides_a_turbine_beyond_its_horizon():
    """A point 10 m up and an eye 2 m up see each other as far as the two horizons reach together, whatever the direction."""
    g = ground(lambda x, y: 0 * x, half_km=20, res=100)
    _, _, seen, s = vs.seen_from_cells(g, 0.0, 0.0, [0.0, 10.0], 20_000.0)
    far = vs.horizon_m(10.0) + vs.horizon_m(2.0)
    assert 17_000 < far < 19_500
    low = vs.horizon_m(2.0)
    for h, reach in ((1, far), (0, low)):
        inside, outside = seen[h] & (s <= 20_000), ~seen[h] & (s <= 20_000)
        assert s[outside].min() > reach - 150 and s[inside].max() < reach + 150
    assert not vs.line_clear(g, 0, 0, 10.0, far + 200.0, 0, 2.0)[0] and vs.line_clear(g, 0, 0, 10.0, far - 200.0, 0, 2.0)[0]


def test_a_ridge_hides_what_the_geometry_says():
    # a wall-like ridge 160 m high, 2,000 m east of a turbine with its tip at 160 m, hub at 100 m: behind it the hub is gone at once,
    # the tip shows again nowhere (level line), and from the ridge itself everything is in view
    g = ground(lambda x, y: np.where(np.abs(x - 2000.0) < 60, 160.0, 0.0), half_km=6, res=50)
    z = vs.zone(g, [ONE], 5000.0)
    r0 = g.index(0.0, 0.0)[0]
    at = lambda x, m: int(m[r0, g.index(x, 0.0)[1]])      # noqa: E731
    assert at(1500, z["tips"]) == at(1500, z["hubs"]) == 1 and at(2000, z["tips"]) == at(2000, z["hubs"]) == 1
    assert at(2200, z["tips"]) == at(4500, z["tips"]) == 0 and at(-4500, z["tips"]) == 1
    # a ridge of 80 m: the tip comes back where the line over the top reaches the eye, (160 - 80) / 2000 = 4 cm a metre: 80 - 2 = 78 m lower after 1,950 m
    low = ground(lambda x, y: np.where(np.abs(x - 2000.0) < 30, 80.0, 0.0), half_km=6, res=50)
    row = vs.zone(low, [ONE], 5500.0)["tips"][r0]
    x = low.x
    hidden = x[(x > 2050) & (x < 5400) & (row == 0)]
    assert hidden.min() < 2200 and hidden.max() == pytest.approx(2000 + 78 / 0.04, abs=130)
    assert row[(x > 4200) & (x < 5400)].all() and vs.zone(low, [ONE], 5500.0)["hubs"][r0][(x > 2200) & (x < 5400)].sum() == 0


def test_seeing_works_both_ways():
    rng = np.random.default_rng(4)
    g = ground(lambda x, y: 100 * np.sin(x / 900.0) * np.cos(y / 700.0) + 40 * np.sin((x + 2 * y) / 400.0), half_km=8, res=80)
    p, q = rng.uniform(-7000, 7000, (2, 300, 2))
    za, zb = g.sample(p[:, 0], p[:, 1]) + 2.0, g.sample(q[:, 0], q[:, 1]) + rng.uniform(2, 160, 300)
    there, back = vs.line_clear(g, p[:, 0], p[:, 1], za, q[:, 0], q[:, 1], zb), vs.line_clear(g, q[:, 0], q[:, 1], zb, p[:, 0], p[:, 1], za)
    assert (there == back).all() and 30 < there.sum() < 270


def test_the_sweep_against_lines_walked_one_by_one():
    rng = np.random.default_rng(11)
    g = ground(lambda x, y: 900 + 120 * np.sin(x / 2100) * np.cos(y / 1700) + 60 * np.sin((x + y) / 900) + 25 * np.sin(x / 310) * np.sin(y / 270), half_km=13, res=90)
    T = [{"id": str(i), "x": float(a), "y": float(b), "hub_m": 110.0, "rotor_m": 150.0} for i, (a, b) in enumerate(rng.uniform(-1500, 1500, (3, 2)))]
    z = vs.zone(g, T, 10_000.0)
    rows, cols = np.nonzero(z["reach"])
    k = rng.integers(0, len(rows), 600)
    r, c = rows[k], cols[k]
    n = np.zeros((2, 600), int)
    for q in T:
        base = float(g.sample(q["x"], q["y"]))
        for i, h in enumerate((185.0, 110.0)):
            n[i] += vs.line_clear(g, g.x[c], g.y[r], g.elev[r, c] + 2.0, q["x"], q["y"], base + h)
    for i, m in enumerate(("tips", "hubs")):
        got = z[m][r, c]
        assert (got == n[i]).mean() > 0.98 and abs(got.sum() - n[i].sum()) <= 0.01 * n[i].sum(), m
    assert (z["hubs"] <= z["tips"]).all() and 0.05 < (z["tips"] > 0)[z["reach"]].mean() < 0.95


def test_how_large_a_turbine_looks():
    g = ground(lambda x, y: 0 * x, half_km=4, res=50)
    z = vs.zone(g, [ONE], 3000.0)
    r, c = g.index(1000.0, 0.0)
    want = math.degrees(math.atan((160 - 2) / 1000) + math.atan(2 / 1000))               # from the foot to the tip
    assert z["angle"][r, c] == pytest.approx(want, abs=0.02)
    p = vs.from_points(g, [{"name": "p", "x": 1000.0, "y": 0.0}], [ONE, {**ONE, "id": "T2", "x": 0.0, "y": 1000.0}])[0]
    assert p["angle"] == pytest.approx(want, abs=0.02) and p["tips"] == p["hubs"] == 2 and p["nearest_m"] == 1000.0
    assert p["turbines"][0]["bearing"] == pytest.approx(270.0) and p["width_deg"] == pytest.approx(45.0)
    # behind a ridge of 78 m whose near edge is about 492 m away: the line over it meets the turbine at 2 + 76 / 0.492 = 156 m, so 4 m of blade show
    ridge = ground(lambda x, y: np.where(np.abs(x - 500.0) < 15, 78.0, 0.0), half_km=2, res=10)
    q = vs.from_points(ridge, [{"name": "p", "x": 1000.0, "y": 0.0}], [ONE])[0]["turbines"][0]
    assert q["tip"] and not q["hub"] and q["shows_from_m"] == pytest.approx(2 + 76 / 0.492, abs=1.6) and 0 < q["angle"] < 0.3
    assert vs.spread([350.0, 10.0]) == pytest.approx(20.0) and vs.spread([90.0]) == 0.0


def test_neighbours_and_trees():
    g = ground(lambda x, y: 0 * x, half_km=8, res=50)
    far = {**ONE, "id": "N", "x": 4000.0, "own": False}
    z = vs.zone(g, [ONE, far], 3000.0)
    assert z["reach"].sum() == pytest.approx(math.pi * 3000 ** 2 / 2500, rel=0.01)       # only the land round the user's farm is judged ...
    assert (z["tips"][z["reach"]] == 2).all() and (z["own_tips"][z["reach"]] == 1).all() and not z["tips"][~z["reach"]].any()     # ... and the neighbour is seen from all of it
    X, _ = g.mesh()
    wood = np.where((X > 1000) & (X < 1500), 20.0, 0.0)                                   # a wood 20 m high, half a kilometre wide
    w = vs.zone(g, [ONE], 3000.0, cover=wood)
    r = g.index(0.0, 0.0)[0]
    row = w["tips"][r]
    assert row[g.index(500.0, 0.0)[1]] == 1 and row[g.index(1550.0, 0.0)[1]] == 0          # hidden right behind the trees ...
    clear = 1500 + 18 / ((160 - 20) / 1500)                                               # ... until the line over them comes down to the eye
    assert row[g.index(clear + 150, 0.0)[1]] == 1 and row[g.index(clear - 100, 0.0)[1]] == 0
    assert row[g.index(1450.0, 0.0)[1]] == 0                                              # a person in the wood stands on the ground under it


def test_bands_for_the_map():
    assert tool.bands_of(3) == [(1, 1), (2, 2), (3, 3)] and tool.bands_of(20) == [(1, 4), (5, 8), (9, 11), (12, 14), (15, 17), (18, 20)] and tool.bands_of(1) == [(1, 1)]


def test_the_tool(tmp_path):
    r = toolbox.run("visibility", {}, out=tmp_path / "o", example=True, log=quiet)
    d, res = r["result"]["data"], r["result"]
    assert d["share_in_view_pct"] == 100.0 and d["share_every_tip_pct"] == 100.0 and d["share_newly_in_view_pct"] == 0.0       # a level plain hides nothing at 10 km
    assert [p["tips"] for p in d["viewpoints"]] == [9] * 4 and "Flat ground was assumed" in " ".join(res["cautions"])
    assert all((tmp_path / "o" / f["file"]).is_file() for f in res["files"]) and len(res["files"]) == 7
    raster = next(f["file"] for f in res["files"] if f["file"].startswith("tips_in_view.") and not f["file"].endswith("png"))
    geo, v = gridfile.read(tmp_path / "o" / raster)
    assert np.nanmax(v) == 9 and np.isnan(v).any() and geo["south"] < -5 < geo["north"]
    rows = list(csv.DictReader(open(tmp_path / "o" / "viewpoints.csv", encoding="utf-8")))
    assert len(rows) == 36 and all(x["tip_in_view"] == "yes" for x in rows)
    assert "impact" not in json.dumps(res).lower()
    base = {"turbines": r["inputs"]["turbines"], "terrain": "flat"}
    with pytest.raises(toolbox.ToolError, match="cells of 50 m or more"):
        toolbox.run("visibility", {**base, "radius_km": 20, "cell_m": 30}, out=tmp_path / "e", log=quiet)
    # heights above the sea given as heights of trees: refused
    g = tr.from_function(lambda x, y: 1500 + 0 * x, -5.0, 35.0, half_km=4, res=100)
    dsm = gridfile.write(tmp_path / "dsm", g, g.elev, use_rasterio=False)
    with pytest.raises(toolbox.ToolError, match="not heights above the sea"):
        toolbox.run("visibility", {**base, "radius_km": 2, "cover": str(dsm), "map": False}, out=tmp_path / "e2", log=quiet)
