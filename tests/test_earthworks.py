"""Cut and fill against shapes whose volume is known: sections by hand, a wedge, a valley, a plane, a cone; the balance of
cut and fill; and the random error put on the terrain.
Run: python -m pytest tests/test_earthworks.py -q"""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain, toolbox  # noqa: E402
from bohemian_wind.civil import earthworks as ew  # noqa: E402
from bohemian_wind.civil import profile  # noqa: E402
from bohemian_wind.toolbox import civilkit  # noqa: E402

quiet = lambda m: None  # noqa: E731
BARE = ew.Soil(swell=0.25, shrink=0.0, topsoil_m=0.0, side_cut=1.0, side_fill=1.5)


def by_strips(depth, cross, width, n, m):
    """The same section added up in strips of 1 mm."""
    u = np.arange(-60.0, 60.0, 0.001) + 0.0005
    out = np.maximum(np.abs(u) - width / 2, 0.0)
    e = depth + cross * u
    side = np.sign(u)
    edge = depth + cross * side * width / 2
    dig = np.where(out > 0, np.where(edge > 0, e - out / n, 0.0), e)
    put = np.where(out > 0, np.where(edge < 0, -e - out / m, 0.0), -e)
    return np.maximum(dig, 0).sum() * 0.001, np.maximum(put, 0).sum() * 0.001


def test_sections_by_hand_and_in_strips():
    # flat ground 2 m above a road 5 m wide, cut slopes 1 to 1: 5 x 2 + 2 x 2 x 2 / 2 = 14 m2, 9 m across the top
    s = ew.section(2.0, 0.0, 5.0, 1.0, 1.5)
    assert float(s["cut"]) == pytest.approx(14.0) and float(s["fill"]) == 0 and float(s["span"]) == pytest.approx(9.0)
    # on fill, 1.5 to 1: 5 x 2 + 2 x 2 x 3 / 2 = 16 m2
    s = ew.section(-2.0, 0.0, 5.0, 1.0, 1.5)
    assert float(s["fill"]) == pytest.approx(16.0) and float(s["span"]) == pytest.approx(11.0)
    # a hillside of 20 % with the road at the ground's height: B2 t / (8 (1 - n t)) = 25 x 0.2 / (8 x 0.8) = 0.78125 m2 of cut
    s = ew.section(0.0, 0.2, 5.0, 1.0, 1.5)
    assert float(s["cut"]) == pytest.approx(0.78125) and float(s["fill"]) == pytest.approx(25 * 0.2 / (8 * (1 - 1.5 * 0.2)))
    for d, t in ((0.4, 0.3), (-0.7, 0.25), (1.6, -0.35), (-2.2, -0.1), (0.05, 0.02)):
        s = ew.section(d, t, 6.0, 1.0, 1.5)
        c, f = by_strips(d, t, 6.0, 1.0, 1.5)
        assert float(s["cut"]) == pytest.approx(c, abs=0.01) and float(s["fill"]) == pytest.approx(f, abs=0.01), (d, t)
    assert bool(ew.section(-1.0, 0.8, 5.0, 1.0, 1.5)["open"]) and not bool(ew.section(-1.0, 0.3, 5.0, 1.0, 1.5)["open"])     # a fill that never finds the ground


def test_the_prismoidal_rule_is_exact_where_the_mean_of_the_ends_is_not():
    # a pyramid: area falls with the square of the distance; a third of base x height
    s = np.array([0.0, 30.0])
    base = 12.0
    mid = base * 0.25
    assert float(ew.between(base, 0.0, 30.0, mid)) == pytest.approx(base * 30.0 / 3) and float(ew.between(base, 0.0, 30.0)) == pytest.approx(180.0) and s[1] == 30.0
    # a level road on a valley 6 m deep with sides of 10 %, 5 m wide, fill 1.5 to 1: 2 x (5 x 6 / 2 x 60 + 1.5 x 36 x 60 / 3) = 3,960 m3
    x = np.arange(-60.0, 60.1, 10.0)
    v = ew.along(x + 60, 0.1 * np.abs(x), np.full(len(x), 6.0), np.zeros(len(x)), 5.0, BARE)
    assert v["fill"].sum() == pytest.approx(3960.0, rel=1e-9) and v["cut"].sum() == 0 and v["end_area_fill"] > 3960.0
    # with 20 cm of topsoil off, the fill is 20 cm deeper and the topsoil is the opened width x 20 cm
    w = ew.along(x + 60, 0.1 * np.abs(x), np.full(len(x), 6.0), np.zeros(len(x)), 5.0, ew.Soil(topsoil_m=0.2, shrink=0.0))
    assert w["fill"].sum() > v["fill"].sum() and w["strip"].sum() == pytest.approx(0.2 * w["area_m2"])


def test_cut_and_fill_balance_within_the_gradient():
    s = np.arange(0.0, 1200.1, 10.0)
    z = 100 + 8 * np.sin(s / 90.0) + 0.03 * s
    soil = ew.Soil()
    h, w = ew.balanced_line(s, z, np.zeros(len(s)), 0.06, 6.0, soil)
    v = ew.along(s, z, h, np.zeros(len(s)), 6.0, soil)
    got = ew.haul(v["cut"].sum(), v["fill"].sum(), soil)
    assert abs(got["spare"]) < 0.05 * got["cut"] and np.abs(profile.gradients(s, h)).max() <= 6.0 + 1e-6 and 0 < w < 1
    # by hand: 1,000 m3 dug and 720 m3 of finished fill at 10 % shrinkage: 800 needed, 200 left, 250 on trucks
    q = ew.haul(1000.0, 720.0, soil)
    assert q["needed_for_fill"] == pytest.approx(800.0) and q["spare"] == pytest.approx(200.0) and q["loose_spare"] == pytest.approx(250.0)


def test_a_pad_on_a_plane_and_the_best_direction():
    steep = ew.Soil(shrink=0.0, topsoil_m=0.0, side_cut=1e-6, side_fill=1e-6)                 # upright sides: the wedge alone
    pad = ew.Pad(60.0, 24.0, platform_m=0.0)
    t = 0.10
    along_, across = (ew.pad_works(lambda x, y: t * x, pad, steep, turns=[a], cell=0.5) for a in (0.0, np.pi / 2))
    # a wedge on each half: slope x length2 x width / 8 = 0.1 x 3600 x 24 / 8 = 1,080 m3, against 0.1 x 576 x 60 / 8 = 432
    assert along_["cut"] == pytest.approx(1080.0, rel=0.01) == pytest.approx(along_["fill"], rel=0.02)
    assert across["cut"] == pytest.approx(432.0, rel=0.01)
    best = ew.pad_works(lambda x, y: t * x, pad, steep, cell=1.0)
    assert abs(np.cos(best["turn"])) < 1e-6 and best["worst"] > 2.3 * (best["cut"] + best["fill"])       # along the contour
    # with side slopes: a circle on the same plane, against the integral over angle and radius
    round_ = ew.Pad(0.0, 0.0, platform_m=40.0)
    soil = ew.Soil(shrink=0.0, topsoil_m=0.0)
    got = ew.pad_works(lambda x, y: t * x, round_, soil, turns=[0.0], cell=0.5, level=0.0)
    r, a = np.meshgrid(np.arange(0.05, 60, 0.1), np.radians(np.arange(0.5, 360, 1.0)))
    z = t * r * np.cos(a)
    out = np.maximum(r - 20.0, 0.0)
    da = r * 0.1 * np.radians(1.0)
    assert got["cut"] == pytest.approx((np.maximum(z - out / 1.0, 0) * da).sum(), rel=0.005)
    assert got["fill"] == pytest.approx((np.maximum(-z - out / 1.5, 0) * da).sum(), rel=0.005) and got["fill"] > got["cut"]


def test_a_pad_on_a_cone_and_across_a_valley():
    k, R = 0.2, 25.0
    upright = ew.Soil(shrink=0.0, topsoil_m=0.0, side_cut=1e-6, side_fill=1e-6)
    pad = ew.Pad(0.0, 0.0, platform_m=2 * R)
    cone = ew.pad_works(lambda x, y: -k * np.hypot(x, y), pad, upright, turns=[0.0], cell=0.25)
    # balanced: the level is the mean height of the disc, -2 k R / 3; the cut is a cone of that height: pi (2 R / 3)^2 (2 k R / 3) / 3
    top = 2 * k * R / 3
    assert cone["level"] == pytest.approx(-top, abs=0.02) and cone["cut"] == pytest.approx(np.pi * (2 * R / 3) ** 2 * top / 3, rel=0.01)
    # a valley 40 m wide under a square 40 m pad held at the height of its rims: a triangle 2 m deep x 40 m x 40 m / 2
    square = ew.Pad(40.0, 40.0, platform_m=0.0)
    v = ew.pad_works(lambda x, y: 0.1 * np.abs(x - 20.0), square, upright, turns=[0.0], cell=0.5, level=2.0)
    assert v["fill"] == pytest.approx(1600.0, rel=0.005) and v["cut"] == pytest.approx(0.0, abs=1.0)
    # a pad on ground steeper than its fill slope runs off the window, and says so
    assert ew.pad_works(lambda x, y: 0.8 * x, square, ew.Soil(topsoil_m=0.0), turns=[0.0], cell=2.0)["cut_off"]


def test_the_random_error_has_the_published_size_and_length():
    e = ew.random_error((600, 600), 15.0, np.random.default_rng(4))
    assert e.std() == pytest.approx(3.0) and np.quantile(np.abs(e), 0.9) == pytest.approx(5.0, abs=0.2)      # 5 m at 90 %
    k = 4                                                                                                     # 60 m
    assert np.corrcoef(e[:, :-k].ravel(), e[:, k:].ravel())[0, 1] == pytest.approx(np.exp(-1), abs=0.06)


def test_the_tool_adds_up_and_says_what_the_terrain_cannot(tmp_path):
    rec = toolbox.run("earthworks", {"redraws": 4}, out=tmp_path / "e", example=True, log=quiet)
    r, d = rec["result"], rec["result"]["data"]
    assert d["cut_m3"] == pytest.approx(d["road"]["cut"] + d["pads"]["cut"]) and len(d["each_pad"]) == 5
    rows = list(csv.DictReader(open(tmp_path / "e" / "road_volumes.csv", encoding="utf-8")))
    assert sum(float(q["cut_m3"]) for q in rows) == pytest.approx(d["road"]["cut"], abs=5) and sum(float(q["fill_m3"]) for q in rows) == pytest.approx(d["road"]["fill"], abs=5)
    b = d["bands"]["Cut in all"]
    assert b["n"] == 4 and b["p10"] <= b["p50"] <= b["p90"] and any("cannot give the volume of one pad" in c for c in r["cautions"])
    assert d["spare_m3"] == pytest.approx(d["cut_m3"] - d["fill_m3"] / 0.9) and rec["label"] == "Experimental"
    # the pad's level ties the road that ends on it
    for t, p in d["each_pad"].items():
        last = [q for q in rows if q["road"] == f"Road to {t}"][-1]
        assert abs(float(last["road_m"]) - p["level"]) < 0.02 or t == "none"


def test_the_range_of_the_volumes_is_told_first(tmp_path):
    """Found on 30 December 2026: a design told 6,275 m³ of cut, and the tool's own redraws of the heights gave 25,297 to 36,345 m³."""
    r = toolbox.run("earthworks", {"redraws": 6}, out=tmp_path / "e", example=True, log=quiet)["result"]
    b, d = r["data"]["bands"], r["data"]
    low, high = (civilkit.three(b["Cut in all"][k]) for k in ("p10", "p90"))
    assert r["headline"].startswith(f"{low} to {high} m³ of cut and ") and f"{d['cut_m3']:,.0f}" in r["headline"] and "a lower figure" in r["headline"]
    assert r["tiles"][0]["v"] == f"{low} to {high} m³" and r["tiles"][0]["s"].startswith(f"{d['cut_m3']:,.0f} ")
    assert r["tables"][0]["title"].startswith("What the error of the heights does") and {"Fill in all", "Topsoil", "Left over, a minus is to bring in"} <= set(b)
    assert b["Cut in all"]["given"] == pytest.approx(d["cut_m3"]) and b["Topsoil"]["given"] == pytest.approx(d["topsoil_m3"]) and b["Left over, a minus is to bring in"]["given"] == pytest.approx(d["spare_m3"])
    one = toolbox.run("earthworks", {"redraws": 0}, out=tmp_path / "o", example=True, log=quiet)["result"]
    assert one["headline"].startswith(f"{d['cut_m3']:,.0f} m³ of cut") and one["data"]["bands"] == {}
    assert [civilkit.three(v) for v in (25297, 36345, 0, 999.6, 5.222, 0.0412, -326.4)] == ["25,300", "36,300", "0", "1,000", "5.22", "0.04", "-326"]
    assert civilkit.span(6251.0, 6254.0, "m³") == "6,250 m³"


def test_flat_ground_needs_only_its_topsoil_and_a_road_of_another_site_is_refused(tmp_path):
    t = tmp_path / "t.csv"
    t.write_text("name,latitude,longitude\nT1,-5.0,35.0\nT2,-5.005,35.0\n", encoding="utf-8")
    r = toolbox.run("earthworks", {"turbines": str(t), "terrain": "flat"}, out=tmp_path / "f", log=quiet)["result"]
    assert r["data"]["cut_m3"] < 1 and r["data"]["topsoil_m3"] > 0 and any("No terrain heights" in c for c in r["cautions"])
    far = tmp_path / "far.geojson"
    far.write_text('{"type":"FeatureCollection","features":[{"type":"Feature","properties":{},"geometry":{"type":"LineString","coordinates":[[36,-5],[36.01,-5]]}}]}', encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="leaves the terrain"):
        toolbox.run("earthworks", {"turbines": str(t), "terrain": "flat", "roads": str(far)}, out=tmp_path / "g", log=quiet)
    g = terrain.from_function(lambda x, y: 0.1 * x, -5.0, 35.0, half_km=1.0, res=30.0)
    # the road runs north: the ground rises to its right, so the slope across, read to its left, is -10 %
    assert ew.cross_slope(g, [0, 0, 0], [0, 10, 20])[1] == pytest.approx(-0.1)


def test_the_terrain_holds_every_point_far_from_the_equator(tmp_path):
    from bohemian_wind.toolbox import civilkit
    t = tmp_path / "north.csv"
    t.write_text("name,latitude,longitude\nT1,60.0,10.0\nT2,60.18,10.0\n", encoding="utf-8")         # 20 km apart, north to south
    pts, _, grid = civilkit.site({"turbines": str(t), "terrain": "flat"}, res=200.0)
    assert all(bool(grid.inside(p["x"], p["y"])) for p in pts) and pts[1]["y"] - pts[0]["y"] == pytest.approx(20_054, abs=5)
