"""Lengths, generation against demand, and mast positions: each against a case worked by hand.
Run: python -m pytest tests/test_tools_design.py -q"""
import csv
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain, toolbox  # noqa: E402
from bohemian_wind.energy import budget  # noqa: E402
from bohemian_wind.toolbox import campaign, demand, infrastructure  # noqa: E402


def test_lengths_square_by_hand_and_a_route_round_a_wall(tmp_path):
    rec = toolbox.run("lengths", {}, out=tmp_path / "flat", example=True)
    d = rec["result"]["data"]
    assert d["between_straight_m"] == pytest.approx(3000.0, abs=3) and d["between_routed_m"] == pytest.approx(d["between_straight_m"])
    assert d["export_straight_m"] == pytest.approx(np.hypot(2000, 500), abs=3) and len(d["edges"]) == 3
    assert any("straight" in c for c in rec["result"]["cautions"])           # flat: said, not passed off as routed
    # a wall 300 m high running north-south with one gap at y = +1500 m: the way from west to east goes through the gap
    def ground(x, y):
        wall = 300.0 * np.exp(-(x / 120.0) ** 2)
        return np.where(np.abs(y - 1500.0) < 200.0, 0.0, wall)
    g = terrain.from_function(ground, -5.0, 35.0, half_km=3.0, res=50.0, source="invented")
    r = infrastructure.Router(g, max_slope_pct=20.0)
    length, path = r.path((-1000.0, -1000.0), (1000.0, -1000.0))
    by_hand = 2 * np.hypot(1000.0, 2500.0)                                   # to the gap and back down
    assert length == pytest.approx(by_hand, rel=0.08) and length > 2.5 * 2000.0
    assert max(p[1] for p in path) > 1250.0                                  # it did go up to the gap
    flat = terrain.from_function(lambda x, y: np.zeros_like(x, dtype=float), -5.0, 35.0, half_km=3.0, res=50.0, source="flat")
    straight, _ = infrastructure.Router(flat, 20.0).path((-1000.0, -700.0), (1300.0, 900.0))
    assert straight == pytest.approx(np.hypot(2300.0, 1600.0), rel=0.002)    # open ground: the taut string, not a staircase
    closed = terrain.from_function(lambda x, y: 300.0 * np.exp(-(x / 120.0) ** 2), -5.0, 35.0, half_km=3.0, res=50.0, source="invented")
    assert infrastructure.Router(closed, 20.0).path((-1000.0, 0.0), (1000.0, 0.0))[0] is None
    assert len(infrastructure.tree_edges([0, 10, 10, 0], [0, 0, 10, 10], root=0)) == 3


def test_a_central_substation_links_every_turbine_by_hand(tmp_path):
    # four turbines on the corners of a 1 km square, flat ground: the easiest spot is the middle, 707 m from each corner
    a = infrastructure._example(tmp_path / "in")
    rec = toolbox.run("lengths", {**a, "substation": "central", "cell_m": 50}, out=tmp_path / "run")
    d = rec["result"]["data"]
    assert d["between_straight_m"] == pytest.approx(4 * np.hypot(500, 500), rel=0.02)
    assert sorted(e[1] for e in d["edges"]) == ["T01", "T02", "T03", "T04"] and {e[0] for e in d["edges"]} == {"Substation"}
    assert d["substation"]["lat"] == pytest.approx(-5.0, abs=0.0006) and d["substation"]["lon"] == pytest.approx(35.0, abs=0.0006)
    assert d["export_straight_m"] == pytest.approx(2500.0, rel=0.03)                 # the line to the grid starts at the substation
    kinds = [f["geometry"]["type"] for f in json.loads((tmp_path / "run" / "routes.geojson").read_text(encoding="utf-8"))["features"]]
    assert kinds.count("Point") == 1 and kinds.count("LineString") == 5
    plain = toolbox.run("lengths", a, out=tmp_path / "plain")["result"]["data"]      # without it, nothing has changed
    assert plain["substation"] is None and plain["between_straight_m"] == pytest.approx(3000.0, abs=3)
    # a point no way leads to is linked straight to the root, and the others by the least effort
    inf = float("inf")
    assert infrastructure.tree_over([[0, 1, 5, inf], [1, 0, 1, inf], [5, 1, 0, inf], [inf, inf, inf, 0]]) == [(0, 1), (1, 2), (0, 3)]


def test_roads_and_the_substation_keep_out_of_what_the_studies_found(tmp_path):
    from bohemian_wind import gis
    from bohemian_wind.environment import baseline as bl
    lat0, lon0 = -5.0, 35.0
    mlon, mlat = terrain.metres_per_degree(lat0)
    ll = lambda pts: [(lat0 + y / mlat, lon0 + x / mlon) for x, y in pts]            # noqa: E731
    area = ll([(-2000, -2000), (2000, -2000), (2000, 2000), (-2000, 2000), (-2000, -2000)])
    rec = lambda cat, i: dict(Category=cat, ID=i, Source="Field visit", Buffer_m=None, NoBuild="", Receptor="", Status="", Photo="", Notes="")  # noqa: E731
    f = tmp_path / "20261222_TEST_Baseline2_Rev00.zip"
    work = tmp_path / "w"
    with zipfile.ZipFile(f, "w") as z:
        for name, kind, feats, fields in (("ProjectArea", "polygon", [gis.GFeature("polygon", [area], dict(ID="PA", Source="Other", Notes=""))], bl.AREA_FIELDS),
                                          ("Point", "point", [gis.GFeature("point", ll([(0, 0)]), rec("Sensitive habitat, nest or roost", "B01"))], bl.TEMPLATE_FIELDS)):
            for q in gis.write_shapefile(work / name, kind, feats, fields, gis.crs_for(lat0, lon0)):
                z.write(q, q.name)
    base = bl.read(f)
    assert base.ok, base.issues
    grid = terrain.from_function(lambda x, y: np.zeros_like(x, dtype=float), lat0, lon0, half_km=3.0, res=50.0, source="flat")
    road, anything, inside, named = infrastructure.constraint_masks(base, grid, 170.0, 140.0)
    assert named and "500 m" in named[0] and road[60, 60] and not road[60, 72] and inside[60, 60] and not inside[60, 110]
    # straight through is 1,600 m; round a circle of 500 m it is two tangents and the arc between them
    free, _ = infrastructure.Router(grid, 20.0, cell_m=50).path((-800.0, 0.0), (800.0, 0.0))
    round_it, path = infrastructure.Router(grid, 20.0, road, 50).path((-800.0, 0.0), (800.0, 0.0))
    by_hand = 2 * np.sqrt(800.0 ** 2 - 500.0 ** 2) + 500.0 * (np.pi - 2 * np.arccos(500.0 / 800.0))
    assert free == pytest.approx(1600.0, rel=0.01) and round_it == pytest.approx(by_hand, rel=0.06)
    assert min(np.hypot(*p) for p in path) >= 480.0
    # and the substation, which would stand in the middle, stands outside the buffer
    t = tmp_path / "t.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{la:.7f},{lo:.7f}\n" for i, (la, lo) in enumerate(ll([(-900, -900), (900, -900), (900, 900), (-900, 900)]))), encoding="utf-8")
    d = toolbox.run("lengths", {"turbines": str(t), "terrain": "flat", "substation": "central", "baseline": str(f), "cell_m": 50}, out=tmp_path / "run")["result"]["data"]
    s = d["substation"]
    assert np.hypot((s["lon"] - lon0) * mlon, (s["lat"] - lat0) * mlat) >= 480.0 and d["kept_out_of"] == named and not d["blocked"]


def test_generation_against_demand_balances_every_hour_and_aligns_the_clocks(tmp_path):
    gen = np.zeros(8760)
    gen[12::24] = 30.0                                                       # 30 MW for one hour at noon, every day
    g = tmp_path / "g.csv"
    g.write_text("hour_of_year,net_mw\n" + "".join(f"{i + 1},{v}\n" for i, v in enumerate(gen)), encoding="utf-8")
    day = [0.0] * 24
    day[12] = 10.0                                                           # the works draws 10 MW in the same hour
    d = tmp_path / "d.csv"
    d.write_text("demand_mw\n" + "".join(f"{v}\n" for v in day), encoding="utf-8")
    r = toolbox.run("generation_vs_demand", {"generation": str(g), "demand": str(d), "export_limit_mw": 15}, out=tmp_path / "a")["result"]["data"]
    # by hand, a day: 30 generated = 10 used + 15 exported + 5 curtailed; nothing imported
    assert r["used_gwh"] == pytest.approx(3.65) and r["exported_gwh"] == pytest.approx(5.475) and r["curtailed_gwh"] == pytest.approx(1.825)
    assert r["imported_gwh"] == 0 and r["demand_met_pct"] == pytest.approx(100.0)
    assert r["reconcile_generation_gwh"] < 1e-9 and r["reconcile_demand_gwh"] < 1e-9
    rows = list(csv.DictReader((tmp_path / "a" / "hourly_balance.csv").open()))
    assert len(rows) == 8760 and all(abs(float(x["generation_mw"]) - float(x["used_on_site_mw"]) - float(x["exported_mw"]) - float(x["curtailed_mw"])) < 1e-6 for x in rows[:200])
    # the same demand written on a clock three hours behind the generation's: unaligned it misses the wind altogether
    day2 = [0.0] * 24
    day2[9] = 10.0
    d.write_text("demand_mw\n" + "".join(f"{v}\n" for v in day2), encoding="utf-8")
    off = toolbox.run("generation_vs_demand", {"generation": str(g), "demand": str(d), "export_limit_mw": 15}, out=tmp_path / "b")["result"]["data"]
    assert off["used_gwh"] == 0 and off["imported_gwh"] == pytest.approx(3.65)
    on = toolbox.run("generation_vs_demand", {"generation": str(g), "demand": str(d), "export_limit_mw": 15, "generation_utc_offset_h": 3,
                                              "demand_utc_offset_h": 0}, out=tmp_path / "c")["result"]["data"]
    assert on["shift_h"] == 3 and on["used_gwh"] == pytest.approx(3.65)
    none = toolbox.run("generation_vs_demand", {"generation": str(g), "constant_demand_mw": 0, "export_limit_mw": 0}, out=tmp_path / "e")["result"]["data"]
    assert none["curtailed_gwh"] == pytest.approx(10.95) and none["exported_gwh"] == 0
    assert demand.year_of(np.arange(288.0), "x", "demand").size == 8760
    with pytest.raises(toolbox.ToolError, match="8,760"):
        demand.year_of(np.zeros(100), "x.csv", "demand")
    with pytest.raises(toolbox.ToolError, match="demand file, or a constant"):
        toolbox.run("generation_vs_demand", {"generation": str(g)}, out=tmp_path / "f")


def test_two_mast_candidates_compared_by_the_energy_steps_own_rule(tmp_path):
    rec = toolbox.run("mast_position", {}, out=tmp_path / "m", example=True)
    rows = rec["result"]["data"]["candidates"]
    assert [r["name"] for r in rows] == ["On the ridge", "By the road"] and rows[0]["within_2km"] == 6 and rows[1]["within_2km"] == 0
    assert all(r["vertical_pct"] == budget.vertical_pct(120, 100, True) == 2.0 for r in rows)
    # one turbine 3 km east of a candidate and 100 m above it, by hand: sqrt(2^2 + 3^2 + 2^2) = 4.12 %
    g = terrain.from_function(lambda x, y: np.where(x > 1500, 100.0, 0.0) + 0 * y, -5.0, 35.0, half_km=8.0, res=100.0, source="invented")
    one = campaign.score([{"name": "A", "lat": 0, "lon": 0, "x": 0.0, "y": 0.0}], [{"name": "T", "x": 3000.0, "y": 0.0}], g, 100.0, 100.0, False)[0]
    assert one["horizontal_pct"] == pytest.approx(np.sqrt(4 + 9 + 4), abs=0.01) and one["below_turbines_m"] == 100.0
    assert one["vertical_pct"] == budget.V_BASE_PCT and one["combined_pct"] == pytest.approx(np.hypot(np.sqrt(17), 1.0), abs=0.01)
    assert (tmp_path / "m" / "field_checklist.txt").read_text(encoding="utf-8").count("[ ]") == len(campaign.CHECKLIST)


def test_baseline_two_against_one_each_change_with_its_land_by_hand():
    from bohemian_wind.environment import baseline as bl
    from bohemian_wind.toolbox import baseline_compare as bc
    lat0, lon0 = -5.0, 35.0
    m_lon, m_lat = terrain.metres_per_degree(lat0)

    def ll(x, y):
        return (lat0 + y / m_lat, lon0 + x / m_lon)

    def square(half):
        return [[[ll(-half, -half), ll(half, -half), ll(half, half), ll(-half, half), ll(-half, -half)]]]

    def item(fid, x, y, buf, cat="house"):
        return bl.Item("point", "Point", "point", [ll(x, y)], cat, fid, buffer_file=buf)
    assert "house" in bl.BY_KEY
    one = bl.Baseline(Path("20260101_XX_Baseline1_Rev00.zip"), project_area=square(2000), origin=(lat0, lon0),
                      items=[item("A", -1000, 0, 300), item("B", 1000, 0, 300), item("C", 0, 1000, 200)])
    two = bl.Baseline(Path("20260601_XX_Baseline2_Rev00.zip"), project_area=square(2000), origin=(lat0, lon0),
                      items=[item("A", -1000, 0, 300), item("B", 1000, 0, 500), item("D", 0, -1000, 400)])
    r = bc.compare(one, two, density_mw_km2=5.0, res=10.0)
    by = {x["id"]: x for x in r["rows"]}
    assert set(by) == {"B", "C", "D"} and r["unchanged"] == 1                       # A is as it was and is not listed
    circle = lambda rad: np.pi * rad ** 2 / 1e6                                     # noqa: E731
    assert by["D"]["change"] == "added" and by["D"]["land_effect_km2"] == pytest.approx(-circle(400), rel=0.02)
    assert by["C"]["change"] == "removed" and by["C"]["land_effect_km2"] == pytest.approx(circle(200), rel=0.03)
    assert "buffer 300 m to 500 m" in by["B"]["change"] and by["B"]["land_effect_km2"] == pytest.approx(circle(300) - circle(500), rel=0.02)
    by_hand = circle(200) - circle(400) + circle(300) - circle(500)
    assert r["change_km2"] == pytest.approx(by_hand, rel=0.02) and r["capacity_change_mw"] == pytest.approx(5 * by_hand, rel=0.02)
    assert r["left_1_km2"] == pytest.approx(r["area_1_km2"] - 2 * circle(300) - circle(200), rel=0.002) and not r["area_changed"]
    assert r["area_1_km2"] == pytest.approx(16.0, rel=0.01)
    assert bc.compare(one, one, res=20.0)["rows"] == []                              # a baseline against itself: nothing changed
    smaller = bl.Baseline(Path("x.zip"), project_area=square(1500), origin=(lat0, lon0), items=list(one.items))
    assert bc.compare(one, smaller, res=20.0)["area_changed"]


def test_the_baseline_history_reads_date_and_revision_from_a_well_named_file(tmp_path):
    from datetime import date

    from bohemian_wind import demo, toolbox
    z = demo.baseline_example(tmp_path, date(2026, 6, 10))
    rec = toolbox.run("baseline_compare", {"first": str(z), "second": str(z)}, out=tmp_path / "cmp", log=lambda m: None)
    history = rec["result"]["tables"][0]["rows"]
    assert history[0][:3] == [z.name, "20260610", "Baseline studies, desk, Rev 0"] and "not in the standard form" not in str(history)


def test_land_rights_by_hand_and_the_scenario_table_matches_the_kept_layouts(tmp_path):
    pytest.importorskip("py_wake")
    from bohemian_wind import layouts
    from bohemian_wind.toolbox import scenarios as sc
    assert [sc.rights_state(t) for t in ("Lease signed 2026", "option agreed", "negotiating", "", "none", "not agreed", "owner refused", "??")] == \
        ["secured", "secured", "in talks", "no rights recorded", "no rights recorded", "no rights recorded", "no rights recorded", "no rights recorded"]
    box = lambda s, w, n, e: [(s, w), (s, e), (n, e), (n, w)]                    # noqa: E731
    parcels = [{"name": "P1", "ring": box(0, 0, 1, 1), "holes": [box(0.4, 0.4, 0.6, 0.6)], "rights": "secured"},
               {"name": "P2", "ring": box(0, 1, 1, 2), "holes": [], "rights": "in talks"},
               {"name": "P3", "ring": box(1, 0, 2, 2), "holes": [], "rights": "no rights recorded"}]
    pos = [{"id": "T1", "lat": 0.2, "lon": 0.2}, {"id": "T2", "lat": 0.5, "lon": 0.5}, {"id": "T3", "lat": 0.5, "lon": 1.5},
           {"id": "T4", "lat": 1.5, "lon": 0.5}, {"id": "T5", "lat": 1.5, "lon": 1.5}, {"id": "T6", "lat": 3.0, "lon": 3.0}]
    got = sc.land(pos, parcels)
    # by hand: T1 on P1; T2 in P1's hole, so on no parcel; T3 on P2; T4 and T5 on P3; T6 outside
    assert (got["secured"], got["in talks"], got["no rights recorded"], got["outside"], got["parcels_used"]) == (1, 1, 2, 2, 3)
    assert [t["parcel"] for t in got["turbines"]] == ["P1", None, "P2", "P3", "P3", None]
    rec = toolbox.run("scenarios", {}, out=tmp_path / "s", example=True)
    d = rec["result"]["data"]["scenarios"]
    p = __import__("bohemian_wind.project", fromlist=["Project"]).Project.open(rec["inputs"]["project"])
    assert len(d) == 2 and {x["name"] for x in d} == {x["name"] for x in layouts.listing(p)}
    for x in d:
        k = layouts.kept(p, x["name"])
        assert x["net_gwh"] == k["figures"]["p50_gwh"] and x["wake_loss_pct"] == k["figures"]["wake_loss_pct"]
        assert x["land"]["secured"] + x["land"]["in talks"] + x["land"]["no rights recorded"] + x["land"]["outside"] == x["turbines"]
        assert x["land"]["secured"] > 0 and x["land"]["in talks"] > 0 and x["noise_homes_over"] == k["screening"]["noise_homes_over"]
    assert (tmp_path / "s" / "scenarios.csv").read_text(encoding="utf-8").count("\n") >= 12
