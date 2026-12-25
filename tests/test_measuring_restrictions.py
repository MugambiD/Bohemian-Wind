"""From where to where a restriction counts, what it applies to, and what is only recorded. Marks worked out by hand; invented sites."""
import json
import math
import shutil
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import baselines, demo, register, sitecheck, terrain, toolbox, works_held  # noqa: E402
from bohemian_wind.environment import baseline_study as bs  # noqa: E402
from bohemian_wind.environment import desk_baseline as dk  # noqa: E402
from bohemian_wind.environment import invented_site as site  # noqa: E402
from bohemian_wind.environment import restrictions as R  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

quiet = lambda m: None  # noqa: E731
T = R.Turbine(195.0, 150.0)                                       # a rotor of 150 m on a hub of 120 m
FLAT = terrain.from_function(lambda x, y: 0.0 * x, site.LAT, site.LON, 3, 50, source="flat")


@pytest.fixture(autouse=True)
def nothing_is_asked(tmp_path, monkeypatch):
    def no(*a, **k):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(sitecheck, "ask", no)


def rule(**d) -> dict:
    return R.read({"name": "A place", "limit": "no_turbine", "form": "distance", "set_by": "developer", **({"lat": site.LAT, "lon": site.LON} if not d.get("shapes") else {}), **d})


def bad(r, x, y=0.0, z=None, ground=None, works="turbines"):
    got = R.spots(r, np.array([float(x)]), np.array([float(y)]), FLAT.to_xy, T, None if z is None else np.array([float(z)]), ground, works)
    return "not known" if got["unknown"][0] else bool(got["bad"][0])


# ---------- the marks ----------

@pytest.mark.parametrize("r, away", [
    (dict(value=200, **{"from": "tower"}), 200.0),
    (dict(value=200, **{"from": "tip_plan"}), 275.0),                                     # half the rotor is added
    (dict(value=50, feature_height_m=15, **{"from": "tip_3d"}), 67.82),                  # sqrt((50 + 75)^2 - (120 - 15)^2)
    (dict(value=50, **{"from": "tip_3d"}), 35.0),                                         # sqrt((50 + 75)^2 - 120^2)
    (dict(value=200, **{"from": "foundation"}), 275.0),                                   # its size was not given: counted to the blade tip, which asks for more
    (dict(formula="tip*1.5"), 292.5),
])
def test_how_far_the_tower_stands_away(r, away):
    r = rule(**r)
    assert R.reach_m(r, T) == pytest.approx(away, abs=0.05)
    assert bad(r, away - 0.2) is True and bad(r, away + 0.2) is False


def test_plan_and_three_dimensions_are_never_swapped():
    plan, three = rule(value=50, **{"from": "tip_plan"}), rule(value=50, **{"from": "tip_3d"})
    assert R.reach_m(plan, T) == 125.0 and R.reach_m(three, T) == 35.0
    assert "in plan" in R.rule_text(plan) and "three dimensions" in R.rule_text(three)


def test_a_foundation_of_a_size_that_is_given():
    assert R.reach_m(rule(value=200, **{"from": "foundation"}), R.Turbine(195, 150, 11.0)) == 211.0


def test_a_height_limit_above_sea_level():
    ring = site.ring(-500, -500, 500, 500)
    r = rule(form="surface", limit="height", height_m=1450, datum="sea", shapes=[{"kind": "polygon", "coords": [ring]}])
    on = lambda tip, z: R.spots(r, np.array([0.0]), np.array([0.0]), FLAT.to_xy, R.Turbine(tip, 100.0), None if z is None else np.array([z]))  # noqa: E731
    assert not on(149.0, 1300.0)["bad"][0] and on(151.0, 1300.0)["bad"][0] and not on(150.0, 1300.0)["bad"][0]
    for z in (None, math.nan):
        assert on(151.0, z)["unknown"][0] and not on(151.0, z)["bad"][0]                  # never "kept"
    assert "1,450 m above sea level" in R.rule_text(r)
    row = R.against([r], [{"id": "T1", "lat": site.LAT, "lon": site.LON}], FLAT.to_xy, R.Turbine(151.0, 100.0))[0]
    assert row["state"] == "not known" and "ground height" in row["why"]


def test_a_volume_and_a_link_between_two_points():
    box = rule(form="volume", limit="no_turbine", height_low_m=250, height_m=400, datum="ground", shapes=[{"kind": "polygon", "coords": [site.ring(-300, -300, 300, 300)]}])
    assert bad(box, 0) is False                                                           # the tip reaches 195 m: the volume begins at 250 m
    assert bad({**box, "height_low_m": 150.0}, 0) is True
    link = rule(form="volume", limit="no_turbine", height_a_m=120, height_b_m=120, value=25, datum="ground", shapes=[{"kind": "line", "coords": [site.at(-2000, 0), site.at(2000, 0)]}])
    assert bad(link, 0, 99.0) is True and bad(link, 0, 101.0) is False                    # 75 m of rotor and 25 m of room
    high = {**link, "height_a_m": 260.0, "height_b_m": 260.0}
    assert bad(high, 0, 0.0) is False                                                     # 140 m above the hub: 65 m above the blade tip
    assert bad({**link, "height_a_m": 200.0, "height_b_m": 200.0}, 0, 0.0) is True        # through the rotor


def test_on_one_side_only_and_from_the_centre():
    r = rule(value=1000, bearing_from=60, bearing_to=120)
    assert bad(r, 900, 0) is True and bad(r, -900, 0) is False and bad(r, 0, 900) is False
    r = rule(value=300, to="centre", shapes=[{"kind": "polygon", "coords": [site.ring(-200, -200, 200, 200)]}])
    assert bad(r, 299) is True and bad(r, 301) is False                                   # from the middle, not from the outline 200 m away


def test_a_change_of_rotor_or_hub_works_every_tip_distance_and_height_limit_out_again():
    b, rows = site.baseline(), site.records()
    tip = {}
    for name, (t, d) in {"small": (150.0, 100.0), "large": (240.0, 180.0)}.items():
        a, land = bs.assess(b, t, d, held=rows, terrain=site.grid(), today=site.DAY)
        tip[name] = {r["id"]: r["takes_km2"] for r in a["restrictions"]}
    for k in ("R1", "R2", "R7", "R8"):                                                    # to the blade tip in plan, a height, a link
        assert tip["small"][k] < tip["large"][k], k
    assert tip["small"]["R3"] > tip["large"]["R3"]                                        # in three dimensions: the larger rotor turns on a hub 50 m higher
    for k in ("R4", "R5", "R6", "R10"):                                                   # from the tower, or an outline
        assert tip["small"][k] == tip["large"][k], k


def test_the_layout_and_the_page_count_by_the_same_rules(tmp_path):
    """No cell the layout leaves free is one where a tower would break a restriction, and the other way round."""
    g, rows = site.grid(4.0, 50.0), [r for r in site.records() if R.kept_by_layout(r)]
    z, ground = R.heights_of(g)
    X, Y = np.meshgrid(g.x, g.y)
    for r in rows:
        cells = R.cells(r, g, T, z, ground)[0]
        exact = R.spots(r, X.ravel(), Y.ravel(), g.to_xy, T, z.ravel(), ground)["bad"].reshape(X.shape)
        assert (cells == exact).all(), r["id"]


# ---------- what it applies to ----------

def works(kind, pts):
    out = {k: {"held": False, "shapes": [], "from": "", "at": "", "what": works_held.GROUND[k]} for k in R.WORKS if k != "turbines"}
    out[kind].update(held=True, shapes=[{"name": "Road to T1", "kind": "line", "coords": [site.at(*p) for p in pts]}])
    return out


def test_a_road_through_a_no_turbine_area_is_not_named_and_through_a_no_works_area_it_is():
    ring = [{"kind": "polygon", "coords": [site.ring(-500, -500, 500, 500)]}]
    no_t, no_w = rule(form="outline", shapes=ring), rule(form="outline", limit="no_works", shapes=ring)
    no_t["id"], no_w["id"] = "R1", "R2"
    got = works_held.check([no_t, no_w], works("roads", [(-1500, 0), (1500, 0)]), FLAT.to_xy, T)
    assert "R1" not in got                                                                # it does not hold for a road
    by = {q["works"]: q for q in got["R2"]}
    assert by["roads"]["state"] == "not kept" and by["roads"]["named"] == [{"name": "Road to T1", "m": 1000}]
    assert {k: q["state"] for k, q in by.items() if k != "roads"} == {k: "not checked" for k in ("cables", "line", "substation", "storage", "temporary")}
    assert "Road to T1 (1,000 m of it)" in works_held.not_kept_text(no_w, by["roads"])
    # a no-works area stops a turbine too
    assert bad(no_w, 0) is True and bad(no_t, 0) is True


@pytest.mark.parametrize("more", [{"form": "outline"}, {"form": "outline", "limit": "no_works"}, {"form": "outline", "limit": "hold"}, {"form": "distance", "value": 0}, {"form": "outline", "from": "tip_plan"}])
def test_a_turbine_that_stands_on_the_ground_itself_is_never_kept(more):
    """Found by drawing an area over a turbine on the page: with no distance to keep, the half metre that is let pass hid it."""
    r = rule(shapes=[{"kind": "polygon", "coords": [site.ring(-300, -300, 300, 300)]}], **more)
    r["id"] = "R1"
    edge = 300.0 + (T.radius if more.get("from") == "tip_plan" else 0.0)
    state = lambda x: R.against([r], [dict(zip(("lat", "lon"), FLAT.to_latlon(float(x), 0.0)), id="T1")], FLAT.to_xy, T)[0]["state"]  # noqa: E731
    assert [state(x) for x in (0, 299, edge - 1, edge + 1, 2000)] == ["not kept", "not kept", "not kept", "kept", "kept"]


def test_a_layout_is_judged_as_each_position_is():
    """Every kind of rule of the invented site that has a place, against positions all over it: the state of a layout, turbine by turbine,
    is what the rule says of each position. Only the half metre at the edge of a distance may differ."""
    rng = np.random.default_rng(86)
    x, y = rng.uniform(-3500, 3500, 3000), rng.uniform(-3500, 3500, 3000)
    lat, lon = FLAT.to_latlon(x, y)
    turbines = [{"id": str(k), "lat": float(a), "lon": float(b)} for k, (a, b) in enumerate(zip(lat, lon))]
    seen = 0
    for r in site.records():
        if r["form"] not in R.PLACED or not R.kept_by_layout(r):
            continue
        got, row = R.spots(r, x, y, FLAT.to_xy, T), R.against([r], turbines, FLAT.to_xy, T)[0]
        named = {q["id"] for q in row["too_near"]}
        want = {str(k) for k in np.flatnonzero(got["bad"])}
        apart = [k for k in named ^ want if got["need"] is None or got["m"][int(k)] <= 0 or abs(got["m"][int(k)] - got["need"]) > R.ROUND_M]
        assert not apart and (row["state"] == "not kept") == bool(named), (r["id"], r["name"], len(apart))
        seen += bool(want)
    assert seen >= 6


def test_a_distance_round_a_place_holds_for_a_road_by_the_roads_own_edge():
    r = rule(limit="no_works", value=100, **{"from": "works"})
    r["id"] = "R1"
    near, far = (works_held.check([r], works("roads", [(-1500, y), (1500, y)]), FLAT.to_xy, T)["R1"][0]["state"] for y in (99, 101))
    assert (near, far) == ("not kept", "kept") and R.reach_m(r, T) == 175.0               # for a turbine half the rotor is added


# ---------- what is only recorded ----------

def test_what_is_only_recorded_says_so_and_is_never_kept():
    a, _ = bs.assess(site.baseline(), site.TIP, site.ROTOR, held=site.records(), terrain=site.grid(), today=site.DAY, layouts=[{"name": "now", "now": True, "turbines": site.turbines()}])
    rows = {r["id"]: r for r in a["restrictions"]}
    recorded = {k for k, r in rows.items() if r["said"]}
    assert recorded == {"R9", "R15", "R16", "R18", "R19", "R20", "R21"}
    for k in recorded:
        assert rows[k]["said"] == "recorded, not checked by the program" and all(q["state"] != "kept" for q in rows[k]["layouts"]) and rows[k]["takes_km2"] is None
    assert "ask the authority" in rows["R9"]["rule"]
    assert rows["R12"]["layouts"][0]["state"] == "not known"
    assert a["register"]["recorded"] == 7


# ---------- in a project ----------

@pytest.fixture(scope="module")
def built(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=quiet)
    baselines.start_desk(p, answer=dk.read_answer(Path(__file__).with_name("invented_map_answer.json")), log=quiet)
    return p.folder


@pytest.fixture
def project(built, tmp_path) -> Project:
    shutil.copytree(built, tmp_path / "ridge")
    return Project.open(tmp_path / "ridge")


def test_the_layout_keeps_every_kind_of_rule_it_can_work_out(project):
    lat, lon = demo.LAT, demo.LON
    t = project.result("layout")["positions"][0]
    ids = [register.put(project, d)["id"] for d in (
        {"name": "Tree line", "lat": t["lat"], "lon": t["lon"], "limit": "no_turbine", "form": "distance", "value": 50, "feature_height_m": 15, "from": "tip_3d", "set_by": "specialist", "office": "Bat office (invented)"},
        {"name": "Whole site", "limit": "conditional", "form": "project", "set_by": "authority", "office": "Nature office (invented)"},
        {"name": "Ceiling", "limit": "height", "form": "surface", "height_m": 5000, "datum": "sea", "set_by": "authority", "office": "Air office (invented)",
         "shapes": [{"kind": "polygon", "coords": [[(lat - .1, lon - .1), (lat + .1, lon - .1), (lat + .1, lon + .1), (lat - .1, lon + .1)]]}]})]
    assert "restrictions" in str(project.stale_reason("layout")) or project.status("layout") == "stale"
    project.run("layout", log=quiet)
    lay = project.result("layout")
    q = {r["id"]: r for r in lay["restrictions"]}
    assert ids[1] not in q and q[ids[0]]["state"] == "kept" and q[ids[0]]["nearest_m"] >= 50 and q[ids[2]]["state"] == "kept"
    assert any("Tree line" in s["rule"] for s in lay["constraints"]["steps"])
    row = {r["id"]: r for r in baselines.assessment(project)[0]["restrictions"]}[ids[0]]
    assert row["layouts"][0]["state"] == "kept" and row["layouts"][0]["now"]


def test_roads_drawn_in_the_project_are_checked_and_new_ones_keep_out(project, tmp_path):
    from bohemian_wind import workflows
    lay = project.result("layout")["positions"]
    south = min(p["lat"] for p in lay) - 0.012
    given = {k: v for k, v in workflows.from_project(project).items() if k in ("project", "turbines", "baseline")}
    inputs = {**given, "terrain": "project", "entrance_lat": south, "entrance_lon": lay[0]["lon"]}
    out = lambda n: project.folder / "tools" / f"access_roads_2026122{n}_120000"  # noqa: E731
    toolbox.run("access_roads", inputs, out=out(1), log=quiet)
    a = baselines.assessment(project)[0]
    assert a["works"]["roads"]["held"] and not a["works"]["storage"]["held"]
    road = works_held.held(project)["roads"]["shapes"][0]["coords"]
    mid = road[len(road) // 2]
    r = register.put(project, {"name": "Old wall", "lat": mid[0], "lon": mid[1], "limit": "no_works", "form": "distance", "value": 60, "from": "works", "set_by": "authority", "office": "Heritage office (invented)"})
    a = baselines.assessment(project)[0]
    row = next(x for x in a["restrictions"] if x["id"] == r["id"])
    got = {w["works"]: w["state"] for w in row["works"]}
    assert got["roads"] == "not kept" and got["storage"] == "not checked" and any(f["key"] == f"works:{r['id']}:roads" and f["level"] == "act" for f in a["findings"])
    # drawn again with the register, the roads keep out of it
    toolbox.run("access_roads", {**inputs, "restrictions": str(register.files(project)[0][1])}, out=out(2), log=quiet)
    row = next(x for x in baselines.assessment(project)[0]["restrictions"] if x["id"] == r["id"])
    assert {w["works"]: w["state"] for w in row["works"]}["roads"] == "kept"


def test_thresholds_and_allowances_against_what_the_project_holds(project):
    e = project.result("environment")
    top = e["noise"]["receptors"][0]
    entry = lambda v, u, **k: register.put(project, {"name": f"Limit {v}", "limit": "receptor", "form": "threshold", "value": v, "unit": u, "domain": "13", "set_by": "authority", "office": "Nature office (invented)", **k})["id"]  # noqa: E731
    low, high, hours = entry(10, "dB(A)"), entry(90, "dB(A)"), entry(8759, "hours a year")
    ground = register.put(project, {"name": "Ground", "limit": "construction", "form": "allowance", "value": 25, "set_by": "authority", "office": "Nature office (invented)", "domain": "03"})["id"]
    rows = {r["id"]: r["value_check"] for r in baselines.assessment(project)[0]["restrictions"]}
    if project.stale_reason("environment"):
        assert rows[low]["state"] == rows[high]["state"] == "not known" and "older than the layout" in rows[low]["why"]
        project.run("layout", log=quiet)
        project.run("environment", log=quiet)
        top = project.result("environment")["noise"]["receptors"][0]
        rows = {r["id"]: r["value_check"] for r in baselines.assessment(project)[0]["restrictions"]}
    assert rows[low]["state"] == "not kept" and rows[low]["named"][0]["name"].endswith(f"({top['name']})") and rows[low]["named"][0]["turbines"]
    assert rows[high]["state"] == "kept" and rows[hours]["state"] == "kept"
    assert rows[ground]["state"] == "not known" and "no footprint" in rows[ground]["why"]
    r = next(r for r in register.records(project) if r["id"] == ground)
    assert works_held.allowance(r, {"ha": 25.1, "of": "roads and crane pads"})["state"] == "not kept" and works_held.allowance(r, {"ha": 12.0, "of": "roads and crane pads"})["state"] == "kept"
    assert "not in it" in works_held.allowance(r, {"ha": 12.0, "of": "roads and crane pads"})["why"]


def test_a_project_without_a_screening_never_says_kept(project):
    e = project.s["results"].pop("environment")
    r = register.put(project, {"name": "Noise", "limit": "receptor", "form": "threshold", "value": 45, "unit": "dB(A)", "domain": "13", "set_by": "authority", "office": "Nature office (invented)"})
    got = next(x for x in baselines.assessment(project)[0]["restrictions"] if x["id"] == r["id"])
    assert got["value_check"]["state"] == "not known" and e and json.dumps(got).count('"kept"') == 0


# ---------- the tools that draw roads and cables keep out ----------

@pytest.fixture
def six(tmp_path) -> dict:
    """Six invented turbines in two rows, and a register with an area without any works between two of them."""
    from bohemian_wind.environment import baseline as bl
    pts = [("T1", -1500, 500), ("T2", -500, 500), ("T3", 500, 500), ("T4", 1500, 500), ("T5", -500, -500), ("T6", 500, -500)]
    t = tmp_path / "turbines.csv"
    t.write_text("name,latitude,longitude\n" + "".join("{},{:.7f},{:.7f}\n".format(n, *site.at(x, y)) for n, x, y in pts), encoding="utf-8")

    def book(limit: str) -> str:
        r = rule(form="outline", limit=limit, shapes=[{"kind": "polygon", "coords": [site.ring(-150, 300, 150, 700)]}], name="Shrine", set_by="authority", office="Heritage office (invented)")
        r["id"] = "R1"
        p = tmp_path / f"{limit}.geojson"
        p.write_text(json.dumps({"type": "FeatureCollection", "ids": ["R1"], "features": [register.feature_of(r)]}), encoding="utf-8")
        assert register.load_file(p)["records"][0]["limit"] == limit and bl is not None
        return str(p)
    lat, lon = site.at(0, -900)
    return {"book": book, "cables": {"turbines": str(t), "rated_mw": 5.0, "substation_lat": lat, "substation_lon": lon}, "roads": {"turbines": str(t), "terrain": "flat", "entrance_lat": lat, "entrance_lon": lon}}


def test_cables_go_round_an_area_without_any_works(six, tmp_path):
    go = lambda n, **k: toolbox.run("collector_network", {**six["cables"], **k}, out=tmp_path / n, log=quiet)["result"]  # noqa: E731
    plain, no_t, no_w = go("a"), go("b", restrictions=six["book"]("no_turbine")), go("c", restrictions=six["book"]("no_works"))
    assert json.dumps(plain["data"]) == json.dumps(no_t["data"])                           # it does not hold for a cable
    s = register.load_file(six["book"]("no_works"))["records"][0]

    def through(n):
        fs = json.loads((tmp_path / n / "collector.geojson").read_text())["features"]
        out = {}
        for f in fs:
            if f["properties"]["part"] == "Cable":
                p = np.column_stack(FLAT.to_xy(np.array([c[1] for c in f["geometry"]["coordinates"]]), np.array([c[0] for c in f["geometry"]["coordinates"]])))
                out[f["properties"]["layout"], f["properties"]["name"]] = works_held.inside_m(s, works_held.along(p), "cables", FLAT.to_xy, T)
        return {k: v for k, v in out.items() if v is not None}
    assert through("a") and not through("c") and not any("not kept" in c for c in no_w["cautions"])
    assert no_w["data"]["layouts"]["strings"]["cable_m"] >= plain["data"]["layouts"]["strings"]["cable_m"]
    assert any("go round it" in t.get("note", "") for t in no_w["tables"])


def test_a_road_goes_round_and_says_so_where_it_cannot(six, tmp_path):
    go = lambda n, **k: toolbox.run("access_roads", {**six["roads"], **k}, out=tmp_path / n, log=quiet)["result"]  # noqa: E731
    plain, no_t, no_w = go("a"), go("b", restrictions=six["book"]("no_turbine")), go("c", restrictions=six["book"]("no_works"))
    assert plain["data"]["total_m"] == no_t["data"]["total_m"] and not no_w["data"]["unreached"]
    assert not any("not kept" in c for c in no_w["cautions"]) and any("Shrine" in n for n in no_w["notes"])


def test_the_distance_counts_from_the_edge_of_the_road():
    r = rule(limit="no_works", value=100, **{"from": "works"})
    r["id"] = "R1"
    w = works("roads", [(-1500, 102), (1500, 102)])
    assert works_held.check([r], w, FLAT.to_xy, T)["R1"][0]["state"] == "kept"
    w["roads"]["half_m"] = 2.5
    assert works_held.check([r], w, FLAT.to_xy, T)["R1"][0]["state"] == "not kept"
    T.half = {}


def test_a_shared_route_and_a_central_substation_keep_out_too(six, tmp_path):
    shrine = six["book"]("no_works")
    res = toolbox.run("lengths", {"turbines": six["roads"]["turbines"], "terrain": "flat", "substation": "central", "restrictions": shrine}, out=tmp_path / "i", log=quiet)["result"]
    r = register.load_file(shrine)["records"][0]
    for f in json.loads((tmp_path / "i" / "routes.geojson").read_text())["features"]:
        c = np.atleast_2d(np.array(f["geometry"]["coordinates"], dtype=float))
        assert works_held.inside_m(r, works_held.along(np.column_stack(FLAT.to_xy(c[:, 1], c[:, 0]))), "roads", FLAT.to_xy, T) is None
    assert not any("not kept" in c for c in res["cautions"])
