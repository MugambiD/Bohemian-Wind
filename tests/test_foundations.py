"""The gravity foundation against a published worked example, published bearing capacity factors and hand calculations, and
the classes of the positions.
Run: python -m pytest tests/test_foundations.py -q"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import models, terrain, toolbox  # noqa: E402
from bohemian_wind.civil import CivilError  # noqa: E402
from bohemian_wind.civil import foundations as fd  # noqa: E402

quiet = lambda m: None  # noqa: E731


def test_the_published_example_of_a_two_megawatt_turbine():
    """Demirci (2023), circular gravity foundation, 19 m across, 3 m deep, sand of 33 degrees, water at the surface: loads of
    3,510 kN, 797 kN and 63,825 kNm acting 3.6 m above the underside."""
    s = fd.Shape(19.0, 3.0, 6.0, above_m=0.0, edge_m=0.75, centre_m=2.0)
    g = fd.Ground(friction_deg=33.0, weight_kn_m3=18.0, water_at_surface=True)
    c = fd.check(s, fd.Loads(63825.0, 797.0, 3510.0), g, fd.Rules(), arm_m=3.6)
    assert c["moment_knm"] == pytest.approx(66694.2, abs=0.1)                       # published: 66,694.2 kNm
    assert c["eccentricity_m"] == pytest.approx(5.01, rel=0.005) and c["overturning"] == pytest.approx(1.9, abs=0.01)
    assert c["weight_kn"] * 9.5 == pytest.approx(126426.51, rel=0.003)              # published stabilising moment
    assert c["area_m2"] == pytest.approx(102.33, rel=0.005) and c["width_m"] == pytest.approx(7.54, rel=0.005) and c["length_m"] == pytest.approx(13.56, rel=0.005)
    # with the eccentricity the published moments give (66,694.2 x 9.5 / 126,426.51 = 5.0115 m), area and sides are the published ones
    a, b, L = fd.effective(9.5, 66694.2 * 9.5 / 126426.51)
    assert (round(a, 2), round(b, 2), round(L, 2)) == (102.33, 7.54, 13.56)
    # the bearing capacity follows the same form with factors the paper does not all print: 1,512.6 kPa there
    assert c["capacity_kpa"] == pytest.approx(1512.61, rel=0.06)
    # published sliding resistance 5,406.6 kN, at two thirds of the friction angle
    assert c["sliding"] * 797.0 == pytest.approx(5406.55, rel=0.005) and c["governs"].startswith("contact")


def test_meyerhofs_factors_are_the_published_ones():
    for phi, want in ((0, (5.14, 1.0, 0.0)), (20, (14.83, 6.40, 2.87)), (30, (30.14, 18.40, 15.67)), (35, (46.12, 33.30, 37.15)), (40, (75.31, 64.20, 93.69))):
        assert fd.meyerhof_factors(phi) == pytest.approx(want, abs=0.011), phi
    # clay with no friction, a square base 2 m at the surface, by hand: 5.14 x 50 x (1 + 0.2) = 308.4 kPa
    assert fd.bearing_capacity(fd.Ground(friction_deg=0, cohesion_kpa=50), 2.0, 2.0, 0.0, 0.0) == pytest.approx(308.4, abs=0.1)


def test_the_effective_area_at_its_limits():
    assert fd.effective(10.0, 0.0) == pytest.approx((np.pi * 100, np.sqrt(np.pi * 100), np.sqrt(np.pi * 100)))
    assert fd.effective(10.0, 10.0) == (0.0, 0.0, 0.0)
    y, x = np.meshgrid(np.arange(-10, 10, 0.01), np.arange(-10, 10, 0.01))           # the lens of two circles, counted cell by cell
    lens = (np.hypot(x, y) <= 10) & (np.hypot(x - 8.0, y) <= 10)
    assert fd.effective(10.0, 4.0)[0] == pytest.approx(lens.sum() * 1e-4, rel=0.001)


def test_volumes_by_hand():
    s = fd.Shape(20.0, 3.0, 6.0, above_m=0.2, edge_m=0.5, centre_m=2.0)
    # rim disc 157.08 + cone frustum pi x 1.5 / 3 x (100 + 30 + 9) = 218.34 + pedestal pi x 9 x 1.2 = 33.93
    assert s.concrete_m3 == pytest.approx(157.08 + 218.34 + 33.93, abs=0.02)
    assert s.backfill_m3 == pytest.approx(np.pi * 300 - s.concrete_m3 + np.pi * 9 * 0.2)
    assert s.pit_m3(side=0.0, room_m=0.0) == pytest.approx(np.pi * 300) and s.pit_m3() > np.pi * 300


def test_the_size_found_is_the_least_and_moves_the_right_way():
    L, g, r = fd.Loads(150000.0, 1500.0, 9000.0), fd.Ground(friction_deg=30.0), fd.Rules()
    s, c = fd.size(L, g, r)
    assert c["passes"] and not fd.check(fd.shaped(s.diameter_m - 0.1, 3.0, 6.0), L, g, r)["passes"] and max(c["used"].values()) > 0.97
    wet, _ = fd.size(L, fd.Ground(friction_deg=30.0, water_at_surface=True), r)
    soft, k = fd.size(L, fd.Ground(bearing_kpa=120.0), r)
    more, _ = fd.size(fd.Loads(300000.0, 1500.0, 9000.0), g, r)
    assert wet.diameter_m > s.diameter_m + 2 and soft.diameter_m > s.diameter_m and k["governs"] == "pressure" and more.diameter_m > s.diameter_m + 3
    with pytest.raises(CivilError, match="piles"):
        fd.size(fd.Loads(3e6, 1000.0, 5000.0), fd.Ground(bearing_kpa=30.0), r)


def test_the_rough_rule_for_the_loads():
    # by hand for 5 MW and 126 m: 0.5 x 1.225 x 12,469 = 7,637; (5e6 / (7,637 x 0.45))^(1/3) = 11.33 m/s; x 0.8 = 784 kN
    t, v = fd.thrust_kn(5.0, 126.0)
    assert v == pytest.approx(11.33, abs=0.01) and t == pytest.approx(784.0, abs=1.0)
    L = fd.rough_loads(5.0, 126.0, 90.0)
    assert L.moment_knm == pytest.approx(2 * t * 90.0) and L.horizontal_kn == pytest.approx(2 * t) and L.normal == 0.5
    # rotor and nacelle 28 x 12,469 = 349 t, tower 0.3973 x 12,469 x 90 - 1,414 = 444 t
    assert L.vertical_kn == pytest.approx((349.1 + 444.4) * 9.81, rel=0.002) and "rough" in L.source


def test_classes_stand_alone():
    assert [fd.class_of("pad_slope_pct", v) for v in (4, 10, 15, 25)] == ["gentle", "gentle", "moderate", "steep"]
    assert fd.class_of("road_m", 3000) == "far" and fd.class_of("access_gradient_pct", None) == "unknown"


def test_the_tool_with_typed_loads_and_with_positions(tmp_path):
    rec = toolbox.run("foundations", {"moment_mnm": 50, "horizontal_kn": 600, "vertical_kn": 3500, "bearing_kpa": 200}, out=tmp_path / "t", log=quiet)
    d = rec["result"]["data"]
    assert d["checks"]["passes"] and d["loads"]["source"] == "typed" and d["steel_t"] == pytest.approx(0.11 * d["concrete_m3"]) and not d["positions"]
    assert not any("rough rule" in c for c in rec["result"]["cautions"]) and "design" in rec["result"]["cautions"][0]
    small = toolbox.run("foundations", {"moment_mnm": 50, "horizontal_kn": 600, "vertical_kn": 3500, "bearing_kpa": 200, "diameter_m": 9}, out=tmp_path / "s", log=quiet)["result"]
    assert not small["data"]["checks"]["passes"] and any("does not pass" in c for c in small["cautions"])
    with pytest.raises(toolbox.ToolError, match="vertical and the horizontal"):
        toolbox.run("foundations", {"moment_mnm": 50}, out=tmp_path / "e", log=quiet)
    with pytest.raises(toolbox.ToolError, match="rated power"):
        toolbox.run("foundations", {"rated_mw": 3}, out=tmp_path / "e", log=quiet)
    # a site: slope, road and the road's steepest 100 m are three separate classes
    g = terrain.from_function(lambda x, y: 0.12 * x, -5.0, 35.0, half_km=3.0, res=30.0, source="invented")
    (tmp_path / "p" / "terrain").mkdir(parents=True)
    g.save(tmp_path / "p" / "terrain" / "grid.npz")
    ll = lambda x, y: [float(v) for v in g.to_latlon(x, y)]  # noqa: E731
    t = tmp_path / "t.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"{n},{ll(x, y)[0]:.7f},{ll(x, y)[1]:.7f}\n" for n, x, y in (("T1", 0, 0), ("T2", 0, 1500))), encoding="utf-8")
    road = tmp_path / "r.geojson"
    road.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": [ll(-900, 0)[::-1], ll(0, 0)[::-1]]}}]}), encoding="utf-8")
    r = toolbox.run("foundations", {"turbines": str(t), "terrain": "project", "project": str(tmp_path / "p"), "roads": str(road), "rated_mw": 5, "rotor_m": 126, "hub_m": 90}, out=tmp_path / "o", log=quiet)["result"]
    a, b = r["data"]["positions"]
    assert a["pad_slope_pct"] == pytest.approx(12.0, abs=0.1) and a["road_m"] < 1 and a["access_gradient_pct"] == pytest.approx(12.0, abs=0.1)
    assert b["road_m"] == pytest.approx(1500, abs=2) and b["access_gradient_pct"] is None and a["fall_90m"] == pytest.approx(10.8, abs=0.7)
    rows = list(csv.DictReader(open(tmp_path / "o" / "positions.csv", encoding="utf-8")))
    assert [q["road_class"] for q in rows] == ["near", "some way off"] and "score" not in " ".join(rows[0])


def test_the_catalogue_says_what_is_verified_and_what_is_not():
    m = models.get("civil", "gravity_base")
    assert m.label == "Calculation-verified" and "rough rule" in m.evidence and toolbox.get("foundations").label == "Experimental"
