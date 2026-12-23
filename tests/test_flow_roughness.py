"""The roughness-change model, the land cover behind it, and the flow models set against masts.
Run: python -m pytest tests/test_flow_roughness.py -q"""
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain, toolbox  # noqa: E402
from bohemian_wind.flow import crosscheck as cc  # noqa: E402
from bohemian_wind.flow import fields  # noqa: E402
from bohemian_wind.flow import roughness as R  # noqa: E402

quiet = lambda m: None  # noqa: E731
N = R.RINGS.size - 1


def rings(near, far, k):
    """The first k rings with one roughness, the rest with another."""
    return np.log(np.array([near] * k + [far] * (N - k)))


# ---------- the boundary layer ----------

def test_the_layer_height_solves_its_own_equation_and_grows_with_fetch():
    for x, z in ((100.0, 0.03), (2000.0, 0.1), (20000.0, 1.0)):
        h = float(R.layer_height(x, z))
        assert (h / z) * (math.log(h / z) - 1) == pytest.approx(0.9 * x / z, rel=1e-9)
    h = R.layer_height(np.array([100.0, 1000.0, 10000.0]), 0.1)
    assert h[0] < h[1] < h[2] and 90 < h[1] < 200                # the usual tenth of the fetch, a little more


def test_uniform_ground_is_a_plain_log_profile_and_changes_nothing():
    u = R.speeds(rings(0.05, 0.05, 3), [20, 80, 150])
    assert u == pytest.approx(0.05 ** R.DRAG_POWER / 0.4 * np.log(np.array([20, 80, 150]) / 0.05), rel=2e-3)
    m = R.uniform(0.05)
    assert R.ratios(m, [0, 3000, -8000], [0, 100, 9000], (0, 0), [0, 90, 200], 80) == pytest.approx(1.0, abs=1e-12)


def test_one_change_against_the_hand_calculation():
    """Smooth to rough, 3,000 m upwind, at 20 m: below 0.09 h, so the wind is the new log profile with the matched
    friction velocity. h = 374 m for the rougher 0.1 m; near ratio ln(374/0.01)/ln(374/0.1) = 1.280, far 0.1^-.. = 1.175."""
    k = int(np.flatnonzero(R.RINGS == 3000.0)[0])
    h = float(R.layer_height(3000.0, 0.1))
    near, far = math.log(h / 0.01) / math.log(h / 0.1), (0.1 / 0.01) ** 0.07
    w = math.exp(-0.3)
    us = 0.01 ** 0.07 * near ** w * far ** (1 - w)
    assert 20 < 0.09 * h
    assert float(R.speeds(rings(0.1, 0.01, k), [20])[0]) == pytest.approx(us / 0.4 * math.log(20 / 0.1), rel=1e-9)
    assert h == pytest.approx(373.7, abs=0.5) and near == pytest.approx(1.280, abs=0.001)


def test_the_wind_above_the_layer_has_not_heard_of_the_change():
    k = int(np.flatnonzero(R.RINGS == 550.0)[0])
    a, b = R.speeds(rings(0.5, 0.03, k), [120]), R.speeds(rings(0.03, 0.03, k), [120])
    assert float(R.layer_height(550.0, 0.5)) * R.TOP < 120 and a == pytest.approx(b, rel=1e-9)


def test_rougher_ground_slows_the_wind_the_more_the_longer_the_fetch():
    u = [float(R.speeds(rings(0.5, 0.01, k), [80])[0]) for k in range(N)]
    assert all(b <= a + 1e-9 for a, b in zip(u, u[1:])) and u[-1] < 0.9 * u[0]
    up = [float(R.speeds(rings(0.01, 0.5, k), [80])[0]) for k in range(N)]
    assert all(b >= a - 1e-9 for a, b in zip(up, up[1:]))


def test_far_downwind_the_drag_law_rules():
    assert float(R.stress_ratio(1e6, 0.01, 0.1)) == pytest.approx(10 ** 0.07, rel=1e-6)
    assert float(R.stress_ratio(100.0, 0.01, 0.1)) > 10 ** 0.07


def test_only_the_side_the_wind_comes_from_counts():
    x = np.arange(-25000, 25001, 250.0)
    X, _ = np.meshgrid(x, x)
    m = R.RoughnessMap(x, x, np.where(X > 0, np.log(1.0), np.log(0.01)))
    r = R.ratios(m, [-3000.0], [0.0], (3000.0, 0.0), [90.0, 270.0], 80)[:, 0]     # west point over the east point
    assert r[1] > 1.1                      # west wind: the west point has bare soil upwind, the east one 3 km of forest
    assert r[0] > 1.1                      # east wind: the west point has 3 km of bare soil after the forest, the east one forest only
    mirrored = R.RoughnessMap(x, x, m.ln_z0[:, ::-1])
    assert R.ratios(mirrored, [3000.0], [0.0], (-3000.0, 0.0), [270.0, 90.0], 80)[:, 0] == pytest.approx(r, rel=0.02)


# ---------- land cover ----------

@pytest.fixture(scope="module")
def cover(tmp_path_factory):
    pytest.importorskip("rasterio")
    from bohemian_wind.toolbox import landcover
    return landcover._example(tmp_path_factory.mktemp("cover"))


def test_the_land_cover_map_holds_the_classes_where_they_are(cover):
    m = R.from_rasters([cover["file"]], cover["lat"], cover["lon"], 28.0)
    assert m.missing_share < 0.01 and math.exp(m.at(-10000, 0)) == pytest.approx(0.01) and math.exp(m.at(15000, 0)) == pytest.approx(1.0)
    assert sum(m.shares.values()) == pytest.approx(1.0) and next(iter(m.shares)) == "bare or sparse vegetation"
    low, high = (R.from_rasters([cover["file"]], cover["lat"], cover["lon"], 28.0, bound=b).ln_z0.mean() for b in ("low", "high"))
    assert low < m.ln_z0.mean() < high


def test_a_users_table_is_read_and_a_bad_one_refused(cover, tmp_path):
    t = tmp_path / "t.csv"
    t.write_text("class,z0_m\n60,0.02\n10,0.8\n80,0.0002\n", encoding="utf-8")
    m = R.from_rasters([cover["file"]], cover["lat"], cover["lon"], 28.0, table=R.read_table(t))
    assert math.exp(m.at(-10000, 0)) == pytest.approx(0.02)
    t.write_text("class,roughness\n60,0.02\n", encoding="utf-8")
    with pytest.raises(R.RoughnessError, match="class and z0_m"):
        R.read_table(t)
    t.write_text("class,z0_m\n60,20\n", encoding="utf-8")
    with pytest.raises(R.RoughnessError, match="outside"):
        R.read_table(t)


def test_a_place_the_file_does_not_cover_is_refused(cover):
    with pytest.raises(R.RoughnessError, match="nothing for this place"):
        R.from_rasters([cover["file"]], 40.0, 10.0, 25.0)


def test_worldcover_tile_names():
    assert R.tiles_for(28.8, 83.7, 40) == ["N27E081", "N27E084"] and R.tiles_for(-11.9, 31.4, 5) == ["S12E030"]
    assert R.tiles_for(0.0, 0.0, 5) == ["S03W003", "S03E000", "N00W003", "N00E000"]


def test_the_engine_multiplies_terrain_and_roughness_and_is_one_at_the_mast(cover):
    g = terrain.from_function(lambda x, y: np.zeros_like(x), cover["lat"], cover["lon"], half_km=6.0, res=200.0)
    c = fields.FlowContext(grid=g, centres=np.arange(12) * 30.0, height_m=80.0, keep_half_m=4000.0, settings={"landcover_file": cover["file"]})
    r = fields._flow_roughness(c)
    assert r.grid.x[-1] == pytest.approx(4000.0) and r.keep_half_m is None
    i = r.grid.index(0.0, 0.0)
    assert r.ratio[:, i[0], i[1]] == pytest.approx(1.0, abs=1e-6) and np.ptp(r.ratio) > 0.05
    assert "roughness" in fields.engines() and fields._models.get("flow", "roughness").label == "Experimental" and fields._models.default("flow") == "linear"
    with pytest.raises(fields.FlowError, match="Land cover and roughness"):
        fields._flow_roughness(fields.FlowContext(grid=g, centres=[0.0], height_m=80.0))


# ---------- the models against masts ----------

def masts(n=6000, seed=1):
    rng = np.random.default_rng(seed)
    t = pd.date_range("2024-01-01", periods=n, freq="10min")
    ua, da = 8 * rng.weibull(2, n), rng.uniform(0, 360, n)
    true = np.where((da >= 345) | (da < 165), 1.2, 0.8)          # sectors 0 to 150 against 180 to 330
    s = lambda v: pd.Series(v, index=t)  # noqa: E731
    return cc.Mast("A", 0, 0, 80, s(ua), s(da)), cc.Mast("B", 0, 0.02, 80, s(ua * true), s(da)), true


def test_the_right_ratios_leave_no_error_and_a_lucky_mean_is_found_out():
    a, b, true = masts()
    centres = np.arange(12) * 30.0
    right = np.array([1.2] * 6 + [0.8] * 6)
    p = cc.pair(a, b, {"right": right, "swapped": right[::-1]}, centres)
    r, w, u = (p["models"][k] for k in ("right", "swapped", "unchanged"))
    assert r["mean_pct"] == pytest.approx(0, abs=1e-9) and r["cube_pct"] == pytest.approx(0, abs=1e-9) and r["sector_rms_pct"] == pytest.approx(0, abs=1e-9)
    assert abs(w["mean_pct"]) < 3 and w["sector_rms_pct"] > 35                      # right on average, wrong in every direction
    assert u["cube_pct"] == pytest.approx(100 * ((a.ws ** 3).mean() / (b.ws ** 3).mean() - 1), abs=1e-9)
    assert sum(r["energy_share"]) == pytest.approx(1.0)


def test_only_shared_records_count():
    a, b, _ = masts()
    b.ws = b.ws.copy()
    b.ws.iloc[:2500] = np.nan
    p = cc.pair(a, b, {}, np.arange(12) * 30.0)
    assert p["records"] == 3500 and p["mean_from"] == pytest.approx(float(a.ws.iloc[2500:].mean()))
    b.ws.iloc[:5500] = np.nan
    with pytest.raises(cc.CrossCheckError, match="share 500 records"):
        cc.pair(a, b, {}, np.arange(12) * 30.0)


def test_the_tool_runs_offline_and_says_when_the_model_adds_nothing(tmp_path):
    rec = toolbox.run("mast_cross_check", example=True, out=tmp_path / "a", log=quiet)
    s = rec["result"]["data"]["summary"]
    assert s["linear"]["mean_mae_pct"] < s["unchanged"]["mean_mae_pct"] and s["linear"]["better_cube"] == 2 and rec["label"] == "Experimental"
    v = {**rec["inputs"], "terrain": "flat"} if "inputs" in rec else None
    from bohemian_wind.toolbox import crosscheck
    v = {**crosscheck._example(tmp_path / "x"), "terrain": "flat"}
    flat = toolbox.run("mast_cross_check", v, out=tmp_path / "b", log=quiet)["result"]
    assert "adds nothing these masts can see" in " ".join(flat["cautions"])          # flat ground: the linear model is the guess itself
    with pytest.raises(toolbox.ToolError, match="no wind speed within"):
        toolbox.run("mast_cross_check", {**v, "height_m": 120}, out=tmp_path / "c", log=quiet)


def test_the_land_cover_tool_runs_offline(tmp_path):
    pytest.importorskip("rasterio")
    r = toolbox.run("land_cover", example=True, out=tmp_path / "a", log=quiet)["result"]
    assert r["data"]["largest_effect_pct"] > 5 and (tmp_path / "a" / "roughness_map.png").is_file()
    east, west = r["data"]["by_direction"][3], r["data"]["by_direction"][9]
    assert east["effect_pct"] < 0 < west["effect_pct"] and east["far"] > 0.3 > west["far"]


# ---------- the terrain far around the map ----------

def country(x, y):
    """Broad ridges tens of kilometres long under hills of a kilometre."""
    return 300 * np.sin(x / 9000.0) * np.cos(y / 14000.0) + 60 * np.exp(-((x - 1500) ** 2 + (y + 800) ** 2) / 500.0 ** 2)


def test_two_grids_give_the_answer_of_one_large_fine_grid_and_the_cut_off_map_does_not():
    from bohemian_wind.flow import linear
    fine, wide, whole = (terrain.from_function(country, 1.0, 36.0, half_km=h, res=r) for h, r in ((8.0, 100.0), (32.0, 200.0), (32.0, 100.0)))
    core = fine.crop(6000.0)
    X, Y = core.mesh()
    c = fine.crop_slices(6000.0)
    true = whole.sample(X, Y, linear.speedup(whole.elev, 100.0, 250.0, 80.0, 0.05).speedup)
    both = linear.Nested(fine, wide).speedup(250.0, 80.0, 0.05).speedup[c]
    cut = linear.speedup(fine.elev, 100.0, 250.0, 80.0, 0.05).speedup[c]
    assert np.sqrt(((both - true) ** 2).mean()) < 0.002 and np.sqrt(((cut - true) ** 2).mean()) > 0.02
    with pytest.raises(ValueError, match="must hold the map"):
        linear.Nested(whole, fine)


def test_a_lone_hill_is_the_same_on_one_grid_and_on_two():
    from bohemian_wind.flow import linear
    f = lambda x, y: 100 * np.exp(-(x ** 2 + y ** 2) / 700.0 ** 2)  # noqa: E731
    fine, wide = terrain.from_function(f, 1.0, 36.0, half_km=8.0, res=50.0), terrain.from_function(f, 1.0, 36.0, half_km=20.0, res=100.0)
    a, b = linear.speedup(fine.elev, 50.0, 30.0, 80.0, 0.05), linear.Nested(fine, wide).speedup(30.0, 80.0, 0.05)
    i = fine.crop_slices(4000.0)
    assert b.speedup[i] == pytest.approx(a.speedup[i], abs=0.004) and b.turning_deg[i] == pytest.approx(a.turning_deg[i], abs=0.3)


def test_the_engine_with_wide_terrain_asks_for_it_and_never_changes_the_default():
    g = terrain.from_function(country, 1.0, 36.0, half_km=8.0, res=100.0)
    c = fields.FlowContext(grid=g, centres=[0.0, 180.0], height_m=80.0, keep_half_m=6000.0)
    with pytest.raises(fields.FlowError, match="terrain far around"):
        fields._flow_linear_wide(c)
    c.settings = {"wide_grid": terrain.from_function(country, 1.0, 36.0, half_km=32.0, res=200.0)}
    r = fields._flow_linear_wide(c)
    i = r.grid.index(0.0, 0.0)
    assert r.ratio[:, i[0], i[1]] == pytest.approx(1.0) and fields._models.default("flow") == "linear"
    assert np.allclose(fields._flow_linear(c).ratio, fields.linear_ratios(g, c.centres, 80.0, 0.05))


def test_points_east_and_west_of_the_centre_are_held_by_the_grid_far_from_the_equator():
    """The half-width of the ground a tool takes round its points: a degree of longitude is shorter than one of latitude."""
    from bohemian_wind.toolbox import common
    a = [{"lat": 60.0, "lon": 10.0}, {"lat": 60.09, "lon": 10.0}]
    assert common.span_km(a, a, 60.045, 10.0) == pytest.approx(0.045 * 111.41, rel=0.002)
    b = [{"lat": 60.0, "lon": 10.0}, {"lat": 60.0, "lon": 10.18}]
    assert common.span_km(b, b, 60.0, 10.09) == pytest.approx(0.09 * 55.80, rel=0.002)
