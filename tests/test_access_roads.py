"""Access roads: the gradient along the road, curves for long loads, streams, and the reasons when no road fits.

Reference cases: a plane slope, where a climb of H at a gradient g needs H / g metres; a hillside followed on the level; a
corridor of known gradient; the trailer's path integrated in small steps; a valley whose stream drains a known area; a
step in the ground whose best ramp is known.
Run: python -m pytest tests/test_access_roads.py -q"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain, toolbox  # noqa: E402
from bohemian_wind.civil import CivilError, profile, roads  # noqa: E402

quiet = lambda m: None  # noqa: E731


def ground(fn, half_km=2.4, res=30.0):
    return terrain.from_function(fn, -5.0, 35.0, half_km=half_km, res=res, source="invented")


def one(g, a, b, lim, **kw):
    G = roads.Ground(g, [a, b], lim, **kw)
    done, net = roads.routes(G, [b], ["T01"], start=a)
    roads.give_levels(G, done)
    return done[0], G, net


@pytest.mark.parametrize("grade", [12.0, 10.0, 8.0])
def test_a_climb_on_a_plane_needs_its_height_over_the_gradient(grade):
    lim = roads.Limits(grade_pct=grade, radius_m=40.0, smooth_m=0.0)
    r, g, _ = one(ground(lambda x, y: 0.15 * y), (0.0, -600.0), (0.0, 600.0), lim)
    least = 180.0 / (grade / 100.0)                                         # 180 m to climb: no road can be shorter
    assert least * 0.999 <= r.line.length <= 1.3 * least                     # 32 headings and the hairpins cost the rest
    assert np.abs(profile.gradients(r.line.s, r.line.level)).max() <= grade + 1e-6
    assert sum(c["hairpin"] for c in r.line.curves) >= 1 and all(c["radius_m"] >= 39.9 for c in r.line.curves)
    assert abs(r.line.level[0] - r.line.ground[0]) < 1.0 and abs(r.line.level[-1] - r.line.ground[-1]) < 1.0
    # the straight way up is 15 % all along: above every limit tried here
    assert np.hypot(np.diff(r.line.x), np.diff(r.line.y)).sum() == pytest.approx(r.line.length, rel=0.002)


def test_a_road_follows_a_steep_hillside_on_the_level_and_the_side_limit_closes_it():
    g = ground(lambda x, y: 0.40 * y)                                        # 40 % ground: closed to a rule on ground slope
    r, _, _ = one(g, (-900.0, 0.0), (900.0, 0.0), roads.Limits())
    assert r.line.length == pytest.approx(1800.0, rel=0.005) and np.abs(profile.gradients(r.line.s, r.line.level)).max() < 0.5
    from bohemian_wind.toolbox.infrastructure import Router
    assert Router(g, 20.0).path((-900.0, 0.0), (900.0, 0.0))[0] is None
    r, _, _ = one(g, (-900.0, 0.0), (900.0, 0.0), roads.Limits(cross_pct=35.0))
    assert r.line is None


def test_hairpins_can_be_left_out_and_then_no_way_climbs_a_hemmed_in_slope():
    g = ground(lambda x, y: 0.15 * y)
    shut = np.abs(g.mesh()[0]) > 330.0                                       # a strip 660 m wide: the climb must turn back on itself
    ok, _, _ = one(g, (0.0, -600.0), (0.0, 600.0), roads.Limits(radius_m=30.0, smooth_m=0.0), closed=shut)
    assert ok.line is not None and sum(c["hairpin"] for c in ok.line.curves) >= 2 and np.abs(ok.line.x).max() < 345.0
    no, _, _ = one(g, (0.0, -600.0), (0.0, 600.0), roads.Limits(radius_m=30.0, smooth_m=0.0, hairpins=False), closed=shut)
    assert no.line is None


def test_the_reason_names_the_limit_that_closes_the_way():
    a, b = (0.0, -600.0), (0.0, 600.0)
    g = ground(lambda x, y: 0.15 * y)
    lane = np.abs(g.mesh()[0]) > 15.0                                        # a lane straight up: only the gradient can give way
    lim = roads.Limits(radius_m=30.0, smooth_m=0.0)
    why = roads.why_not(g, [a, b], lim, a, [b], closed=lane)[0]
    assert why.startswith("the ground is too steep for 12 %") and 14.9 <= float(why.split("about ")[1].split(" %")[0]) <= 16.0
    flat = ground(lambda x, y: 0.0 * x)
    wall = np.abs(flat.mesh()[1]) < 100.0
    assert roads.why_not(flat, [a, b], lim, a, [b], closed=wall)[0] == "the areas kept clear close every way"
    side = ground(lambda x, y: 0.6 * y)
    assert "hillside steeper than 50 %" in roads.why_not(side, [(-900.0, 0.0), (900.0, 0.0)], lim, (-900.0, 0.0), [(900.0, 0.0)])[0]


def test_the_sweep_of_a_long_load_is_that_of_a_trailer_followed_step_by_step():
    R, L, over = 60.0, 36.0, 24.0
    # the kingpin runs round a circle; a fixed bogie can only roll along the trailer: followed in steps of 2 cm for three turns
    t = 0.0
    bogie = np.array([R, -L])
    for _ in range(int(3 * 2 * np.pi * R / 0.02)):
        t += 0.02 / R
        pin = R * np.array([np.cos(t), np.sin(t)])
        d = pin - bogie
        bogie = pin - d * L / np.hypot(*d)
    along = (pin - bogie) / L
    tip = bogie - over * along
    s = roads.sweep(R, L, over, vehicle_m=0.0, steer=0.0)
    assert R - s["inside"] == pytest.approx(np.hypot(*bogie), abs=0.05) == pytest.approx(np.sqrt(R * R - L * L), abs=0.05)
    assert max(R, np.hypot(*tip)) - R == pytest.approx(s["outside"], abs=0.05)
    # a rear bogie that follows the circle: the load is a chord, its innermost point at the middle of it
    s = roads.sweep(R, L, over, vehicle_m=0.0, steer=1.0)
    assert R - s["inside"] == pytest.approx(np.sqrt(R * R - (L / 2) ** 2)) and R + s["outside"] == pytest.approx(np.sqrt(R * R - 18.0 ** 2 + 42.0 ** 2))
    need = roads.radius_for(15.0, L, over)
    assert roads.sweep(need, L, over)["width"] == pytest.approx(15.0, abs=1e-6) and roads.sweep(0.95 * need, L, over)["width"] > 15.0
    assert roads.sweep(17.0, L, over) is None                               # shorter than the arm: it cannot follow
    with pytest.raises(CivilError):
        roads.radius_for(2.0, L, over)


def test_widening_against_the_published_rules():
    # by hand: 50 - sqrt(50^2 - 15^2) = 2.303 m on a full circle
    assert roads.widening(50.0, 15.0) == pytest.approx(2.303, abs=0.001)
    # FAO Conservation Guide 13/5: 37 / R for a low-boy. Its combined wheelbase would be sqrt(2 x 37) = 8.6 m
    for R in (30.0, 50.0, 80.0):
        assert roads.widening(R, np.sqrt(74.0)) == pytest.approx(37.0 / R, rel=0.03)
    # Cain and Langdon's factor by hand: R 22, L 9, 60 degrees: 1.926 x (1 - exp(0.216 - 2.2)) = 1.661
    assert roads.widening(22.0, 9.0, 60.0) == pytest.approx(1.661, abs=0.002)
    assert roads.widening(22.0, 9.0, 5.0) < 0.2 and roads.widening(22.0, 9.0, 180.0) == pytest.approx(roads.widening(22.0, 9.0), rel=0.01)
    with pytest.raises(CivilError):
        roads.widening(10.0, 12.0)


def test_streams_from_the_terrain_and_from_a_file_are_counted_once():
    g = ground(lambda x, y: 0.05 * np.abs(x) - 0.01 * y)                     # a valley along x = 0 that falls to the north
    lim = roads.Limits()
    r, G, _ = one(g, (-800.0, 0.0), (800.0, 0.0), lim, stream_km2=0.5)
    hits = roads.crossings(r.line.x, r.line.y, r.line.s, G.segs, info=G.seg_info)
    assert len(hits) == 1 and abs(hits[0]["x"]) < 35.0
    # D8 sends every cell straight down its side, so the land above the crossing is the window's width times its length south of it
    up = (0.0 - G.y[0]) * (G.x[-1] - G.x[0]) / 1e6
    assert G.seg_info[hits[0]["i"]] == pytest.approx(up, rel=0.08)
    flat = ground(lambda x, y: 0.0 * x)
    river = np.array([[100.0, -2000.0, 130.0, 500.0], [130.0, 500.0, 100.0, 2000.0]])
    r, G, _ = one(flat, (-800.0, 0.0), (800.0, 0.0), lim, streams=river)
    assert G.stream_from == "file" and len(roads.crossings(r.line.x, r.line.y, r.line.s, G.segs)) == 1
    assert roads.crossings([0, 1], [0, 0], [0, 1], np.zeros((0, 4))) == []


def test_a_hollow_drains_out_over_its_lowest_rim():
    z = np.full((9, 9), 10.0)
    z[2:7, 2:7] = 5.0                                                         # a closed basin of 25 cells
    z[4, 7], z[4, 8] = 7.0, 6.0                                               # its rim is lowest to the east
    area, to = roads.drainage(z, 1000.0)
    assert area[4, 7] >= 25.0 and area[:, -1].max() == area.max() and to[4, 7] % 9 == 8


def test_an_existing_road_is_used_again_when_that_is_less_work():
    flat = ground(lambda x, y: 0.0 * x)
    old = np.array([[-1200.0, 300.0, 1200.0, 300.0]])
    r, G, _ = one(flat, (-1000.0, 0.0), (1000.0, 0.0), roads.Limits(reuse=0.3), roads=old)
    on = G.road.ravel()[G.cell_of(r.line.x, r.line.y)]
    assert r.joins == "the existing road" and r.line.length == pytest.approx(300.0, rel=0.1)       # the turbine is joined to the nearest road
    both = roads.Ground(flat, [(-1000.0, 0.0), (1000.0, 0.0)], roads.Limits(reuse=0.3), roads=old)
    net = roads.Network(both)
    net.grow([int(both.cell_of(-1000.0, 0.0))])
    e, _ = net.reach(int(both.cell_of(1000.0, 0.0)))
    assert e < 0.75 * 2000.0 and on.any()                                   # and running along it costs less than a new road


def test_the_level_line_of_a_step_is_the_ramp_worked_by_hand():
    s = np.arange(0.0, 601.0, 10.0)
    z = np.where(s < 300.0, 0.0, 10.0)
    h = profile.grade_line(s, z, 0.10, side_cut=1.0, side_fill=1.0, vertical_radius_m=0.0)
    ramp = np.clip((s - 245.0) / 100.0, 0, 1) * 10.0                         # 100 m long at 10 %, half in cut and half on fill
    assert np.abs(h - ramp).max() <= 0.51 and np.abs(np.diff(h)).max() <= 1.0 + 1e-9
    r = profile.grade_line(s, z, 0.10, vertical_radius_m=500.0)
    assert np.abs(np.diff(np.diff(r) / 10.0)).max() <= 10.0 / 500.0 + 1e-9    # the gradient changes no faster than the curve allows
    fixed = profile.grade_line(s, z, 0.10, vertical_radius_m=0.0, start=2.0)
    assert fixed[0] == pytest.approx(2.0)
    # dearer cut lifts the line, dearer fill lowers it
    hill = 5.0 * np.sin(s / 40.0)
    up, down = (profile.grade_line(s, hill, 0.05, vertical_radius_m=0.0, cut_weight=w).mean() for w in (0.8, 0.2))
    assert up > down + 0.5


def test_the_tool_reaches_every_turbine_of_its_example_and_its_figures_add_up(tmp_path):
    rec = toolbox.run("access_roads", {}, out=tmp_path / "r", example=True, log=quiet)
    r, d = rec["result"], rec["result"]["data"]
    assert not d["unreached"] and d["steepest_pct"] <= 12.0 + 1e-6 and len(d["roads"]) == 5 and d["tight_curves"] == 0
    assert sum(m for *_, m in d["classes"]) == pytest.approx(d["total_m"], rel=1e-6) == pytest.approx(sum(x["length_m"] for x in d["roads"]), rel=1e-6)
    assert rec["label"] == "Experimental" and "civil:access_roads" in rec["models"] and len(d["crossings"]) == 2
    feats = json.loads((tmp_path / "r" / "roads.geojson").read_text(encoding="utf-8"))["features"]
    assert sum(f["geometry"]["type"] == "LineString" for f in feats) == 5 and "<LineString>" in (tmp_path / "r" / "roads.kml").read_text(encoding="utf-8")
    rows = list(csv.DictReader(open(tmp_path / "r" / "profile.csv", encoding="utf-8")))
    assert max(abs(float(q["gradient_pct"])) for q in rows) <= 12.01 and {q["road_to"] for q in rows} == {f"T{i:02d}" for i in range(1, 6)}
    for f in r["files"] + r["images"]:
        assert (tmp_path / "r" / f["file"]).is_file()
    # a longer blade asks for wider curves, and the tool says so
    ex = rec["inputs"]
    long = toolbox.run("access_roads", {k: ex[k] for k in ("turbines", "terrain", "project", "entrance_lat", "entrance_lon")} | {"blade_m": 80.0, "cell_m": 60}, out=tmp_path / "b", log=quiet)
    assert long["result"]["data"]["radius_m"] > 100 and any("80 m" in n for n in long["result"]["notes"])


def test_the_tool_says_which_turbine_has_no_road_and_why(tmp_path):
    ex = toolbox.get("access_roads").example(tmp_path / "in")
    r = toolbox.run("access_roads", {**ex, "max_gradient_pct": 3.0, "hairpins": False, "cell_m": 60}, out=tmp_path / "r", log=quiet)["result"]
    assert r["data"]["unreached"] and any(c.startswith("No road was found to T") and "opens at about" in c for c in r["cautions"])
    alone = tmp_path / "one.csv"
    alone.write_text("name,latitude,longitude\nT01,-5.0,35.0\n", encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="entrance"):
        toolbox.run("access_roads", {"turbines": str(alone), "terrain": "flat"}, out=tmp_path / "e", log=quiet)


def test_the_tool_goes_round_a_nest_uses_a_road_that_exists_and_counts_a_mapped_stream(tmp_path):
    import zipfile
    from bohemian_wind import gis
    from bohemian_wind.environment import baseline as bl
    lat0, lon0 = -5.0, 35.0
    mx, my = terrain.metres_per_degree(lat0)
    ll = lambda pts: [(lat0 + y / my, lon0 + x / mx) for x, y in pts]  # noqa: E731
    rec = dict(Category="Sensitive habitat, nest or roost", ID="B01", Source="Field visit", Buffer_m=None, NoBuild="", Receptor="", Status="", Photo="", Notes="")
    area = ll([(-2500, -2500), (2500, -2500), (2500, 2500), (-2500, 2500), (-2500, -2500)])
    nest = tmp_path / "20261222_TEST_Baseline2_Rev00.zip"
    with zipfile.ZipFile(nest, "w") as z:
        for name, kind, feats, fields in (("ProjectArea", "polygon", [gis.GFeature("polygon", [area], dict(ID="PA", Source="Other", Notes=""))], bl.AREA_FIELDS), ("Point", "point", [gis.GFeature("point", ll([(0, 0)]), rec)], bl.TEMPLATE_FIELDS)):
            for q in gis.write_shapefile(tmp_path / "w" / name, kind, feats, fields, gis.crs_for(lat0, lon0)):
                z.write(q, q.name)

    def line(name, pts):
        f = tmp_path / name
        f.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": name.split(".")[0]}, "geometry": {"type": "LineString", "coordinates": [[lo, la] for la, lo in ll(pts)]}}]}), encoding="utf-8")
        return str(f)
    t = tmp_path / "t.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i + 1},{la:.7f},{lo:.7f}\n" for i, (la, lo) in enumerate(ll([(1000, 0), (1000, 600)]))), encoding="utf-8")
    gate = dict(zip(("entrance_lat", "entrance_lon"), ll([(-1000, 0)])[0]))
    a = {"turbines": str(t), "terrain": "flat", **gate, "streams": line("Dry river.geojson", [(-700, -2000), (-700, 2000)])}
    free = toolbox.run("access_roads", a, out=tmp_path / "a", log=quiet)["result"]["data"]
    r = toolbox.run("access_roads", {**a, "baseline": str(nest)}, out=tmp_path / "b", log=quiet)["result"]
    assert free["roads"][0]["length_m"] == pytest.approx(2000, rel=0.01) and [c["stream"] for c in free["crossings"]] == ["Dry river"]
    # T2 is joined first: two tangents to the circle of 500 m and the arc between them; then T1, 600 m further
    far = np.hypot(1000.0, 600.0)
    arc = np.pi - np.arctan2(600.0, 1000.0) - np.arccos(500.0 / 1000.0) - np.arccos(500.0 / far)
    by_hand = np.sqrt(1000.0 ** 2 - 500.0 ** 2) + np.sqrt(far ** 2 - 500.0 ** 2) + 500.0 * arc
    length = {q["to"]: q["length_m"] for q in r["data"]["roads"]}
    assert length["T2"] == pytest.approx(by_hand, rel=0.02) and length["T1"] == pytest.approx(600.0, rel=0.02) and any("Kept out of" in n for n in r["notes"])
    pts = np.array([c for f in json.loads((tmp_path / "b" / "roads.geojson").read_text(encoding="utf-8"))["features"] if f["geometry"]["type"] == "LineString" for c in f["geometry"]["coordinates"]])
    assert np.hypot((pts[:, 0] - lon0) * mx, (pts[:, 1] - lat0) * my).min() > 470.0
    # with no entrance the roads leave from the one that exists, at its nearest point
    old = toolbox.run("access_roads", {k: a[k] for k in ("turbines", "terrain")} | {"existing_roads": line("track.geojson", [(-2000, -400), (2000, -400)])}, out=tmp_path / "c", log=quiet)["result"]["data"]
    assert old["roads"][0]["from"] == "the existing road" and old["roads"][0]["length_m"] == pytest.approx(400, abs=35)


def test_the_roads_file_feeds_the_other_tools(tmp_path):
    ex = toolbox.get("access_roads").example(tmp_path / "in")
    toolbox.run("access_roads", {**ex, "cell_m": 60, "smooth_m": 60}, out=tmp_path / "r", log=quiet)
    a = {"turbines": ex["turbines"], "roads": str(tmp_path / "r" / "roads.geojson")}
    ground_ = {"terrain": "project", "project": ex["project"]}
    e = toolbox.run("earthworks", {**a, **ground_, "redraws": 0}, out=tmp_path / "e", log=quiet)["result"]["data"]
    b = toolbox.run("civil_quantities", {**a, **ground_, "redraws": 0, "rate_cut_m3": 1}, out=tmp_path / "b", log=quiet)["result"]["data"]
    assert e["road_m"] == pytest.approx(b["road_m"]) and b["crossings"] == 2 and sum(q["amount"] for q in b["lines"] if q["what"] == "Cut") == pytest.approx(e["cut_m3"])
    p = toolbox.run("foundations", {**a, **ground_, "rated_mw": 5, "rotor_m": 126, "hub_m": 90}, out=tmp_path / "p", log=quiet)["result"]["data"]["positions"]
    assert all(q["road_m"] < 5 for q in p)
    c = toolbox.run("collector_network", {**a, "rated_mw": 5, "substation_lat": ex["entrance_lat"], "substation_lon": ex["entrance_lon"]}, out=tmp_path / "c", log=quiet)["result"]["data"]["layouts"]
    assert c["tree"]["trench_m"] == pytest.approx(e["road_m"], rel=0.12)                 # one trench along the roads; the pads take a little of them
