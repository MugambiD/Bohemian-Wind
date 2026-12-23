"""An owner leaves or joins: the turbines lost, the energy left, roads, rent and access against hand figures and against the program's own
layout run; what comes back never stands on land that left. Everything is invented. Run: python -m pytest tests/test_owner_change.py -q"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("py_wake")

from bohemian_wind import demo, land, layouts, terrain, toolbox  # noqa: E402
from bohemian_wind.energy import cost  # noqa: E402
from bohemian_wind.energy.turbine import PRESETS  # noqa: E402
from bohemian_wind.optimise import owners, search  # noqa: E402
from bohemian_wind.optimise.site import Site  # noqa: E402

quiet = lambda m: None  # noqa: E731
T = PRESETS["4.5 MW, 163 m rotor"]
G = terrain.from_function(lambda x, y: np.zeros_like(x), -5.0, 35.0, half_km=4.0, res=100.0)


def ring(x0, y0, x1, y1):
    return [tuple(float(v) for v in G.to_latlon(x, y)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]


def parcels():
    """West, middle and east farms side by side, 2 km x 4 km each; the west and a strip in the far north belong to one owner."""
    rent = {"fixed": 1000.0, "per_turbine": 5000.0}
    return [land.Parcel("W", "Ann", "signed", "", [[ring(-3000, -2000, -1000, 2000)]], dict(rent)), land.Parcel("M", "Ben", "signed", "", [[ring(-1000, -2000, 1000, 2000)]], dict(rent)),
            land.Parcel("E", "Cat", "in negotiation", "", [[ring(1000, -2000, 3000, 2000)]], dict(rent)), land.Parcel("N", "Ann", "signed", "", [[ring(-3000, 2000, 3000, 3000)]], dict(rent))]


def study(homes=(), rule="report only", **kw):
    X, Y = G.mesh()
    ratio = np.repeat((1.0 + 0.04 * np.sin(X / 900.0) * np.cos(Y / 700.0))[None], 12, axis=0)
    rose = np.array([5, 9, 22, 28, 12, 4, 3, 3, 5, 4, 3, 2.0]) / 100.0
    at = [("T01", -2000.0, 1000.0), ("T02", -2000.0, 0.0), ("T03", 0.0, 1000.0), ("T04", 0.0, 0.0), ("T05", 950.0, -1000.0), ("T06", 2000.0, 0.0)]
    lat, lon = G.to_latlon(np.array([q[1] for q in at]), np.array([q[2] for q in at]))
    today = [{"id": n, "x": x, "y": y, "lat": float(a), "lon": float(b), "p50_mwh": 1.0} for (n, x, y), a, b in zip(at, lat, lon)]
    s = Site(G, ratio, np.arange(0.0, 360.0, 30.0), rose, np.full(12, 8.6), np.full(12, 2.2), T, 1.1, 0.1, "jensen075", 0.9, (np.abs(X) <= 3000) & (np.abs(Y) <= 2000), today=today,
             costs=cost.Costs(1.4e6, 40_000.0, 300.0), homes=[{"name": n, "x": float(x), "y": float(y)} for n, x, y in homes], noise={"lw": 106.0, "limit": 45.0, "terrain": False},
             flicker={"hours": 30.0, "minutes": 30.0, "year": 2027, "terrain": False}, ground=G)
    return owners.Study(s, parcels(), neighbour_m=80.0, outside_m=0.0, homes=rule, **kw)


ALL, NO_CAT, NO_BEN = [True] * 4, [True, True, False, True], [True, False, True, True]


def test_who_is_lost_by_hand_and_what_is_left_is_worked_out_in_full():
    S = study(tariff=60.0, access_xy=(-3000.0, 0.0))
    z = S.change(ALL, NO_CAT, starts=1, moves=200)
    assert z["gone"] == ["T05", "T06"]                                                  # one on Cat's land, one 50 m from it with 80 m asked
    assert "inside the setback" in z["why"]["T05"] and "does not take part" in z["why"]["T06"]
    left = S.site.full(S.tx[:4], S.ty[:4])
    f = z["lost"]
    assert (f["turbines"], f["capacity_mw"]) == (4, 18.0) and f["net_gwh"] == pytest.approx(left["net_gwh"], rel=1e-12) and [n for n, _ in f["names"]] == ["T01", "T02", "T03", "T04"]
    assert f["straight_km"] == pytest.approx(1.0 + 1.0 + 2.0) and f["rent"] == 3 * 1000 + 4 * 5000             # by hand; Cat's fixed rent is gone too
    by_hand = ((1.4e6 * 18 + 300 * f["road_km"] * 1000) * S.site.costs.recovery + 40_000 * 18 + 23_000) / (f["net_gwh"] * 1000)
    assert f["cost_per_mwh"] == pytest.approx(by_hand, rel=1e-9)
    b = z["again"]
    assert b["turbines"] == 6 and b["breaks"] == [] and z["anew"]["breaks"] == []
    for q in (b, z["anew"]):
        assert set(q["host"].tolist()) <= {0, 1, 3} and (np.asarray(q["x"]) <= 1000 - 80).all()               # nothing on, or within 80 m of, Cat's land
    stay = [d for n, d in b["names"] if n in ("T01", "T02", "T03", "T04")]
    assert stay == [0.0] * 4 and sorted(n for n, _ in b["names"]) == S.ids                                    # the rest stay where they stand
    assert z["anew"]["net_gwh"] >= b["net_gwh"] - 1e-9 > f["net_gwh"]                                          # a new layout begins from that answer


def test_no_turbine_on_the_land_and_nothing_else_changes_when_nobody_stands_there():
    S = study()
    take = np.array([True, True, True, False])                                            # only the strip in the north leaves
    gone, _ = S.lost(ALL, take)
    assert len(gone) == 0 and S.already_wrong(ALL) == {}


def test_an_owner_who_joins_brings_room():
    S = study()
    z = S.change(NO_CAT, ALL, n=8, starts=1, moves=200)
    assert z["gone"] == [] and z["lost"]["turbines"] == 6 and z["again"]["turbines"] == 8 and [d for n, d in z["again"]["names"] if n in S.ids] == [0.0] * 6
    assert {n for n, _ in z["again"]["names"]} - set(S.ids) == {"T07", "T08"}               # the new ones get new names


def test_what_each_owner_is_worth_and_who_holds_the_project_together():
    S = study(access_xy=(-3000.0, 0.0))
    w = {r["owner"]: r for r in S.worth([True, True, True, False])}                         # the strip in the north, the way round, is out
    assert w["Ben"]["turbines_lost"] == ["T03", "T04", "T05"] and w["Cat"]["turbines_lost"] == ["T05", "T06"] and w["Ann"]["parcels"] == ["W", "N"]
    assert w["Ben"]["splits"] and w["Ben"]["cuts_access"] and not w["Cat"]["splits"] and not w["Cat"]["cuts_access"]
    full = S.site.full(S.tx, S.ty)["net_gwh"]
    for name, stay in (("Ben", [0, 1, 5]), ("Cat", [0, 1, 2, 3])):
        true = S.site.full(S.tx[stay], S.ty[stay])["net_gwh"] - full
        assert w[name]["change_gwh"] == pytest.approx(true, abs=0.006 * full)               # the fast model against the full one
        assert w[name]["placed_again"] == len(w[name]["turbines_lost"])
    assert [r["change_gwh"] for r in S.worth(ALL)] == sorted(r["change_gwh"] for r in S.worth(ALL))
    north = {r["owner"]: r for r in S.worth(ALL)}
    assert not north["Ben"]["splits"]                                                       # with the strip, the road goes round over Ann's land


def test_homes_get_no_worse_than_today():
    homes = [("H1", 2000.0, 300.0), ("H2", -300.0, -1500.0)]                                # one that T06 already takes over the limit, one that is quiet
    S = study(homes, "no worse than today")
    before = S.today(ALL)["homes"]
    assert before["noise_homes"] == ["H1"]
    z = S.change(ALL, NO_BEN, starts=2, moves=300)
    for f in (z["again"], z["anew"]):
        assert f["breaks"] == [] and f["homes"]["noise_over"] <= before["noise_over"]
    strict = study(homes, "within the limits").change(ALL, NO_BEN, starts=1, moves=300)["anew"]
    assert strict["homes"]["noise_over"] == 0
    with pytest.raises(owners.OptimiseError):
        study(rule="whatever")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("demo") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=quiet)
    g = terrain.Grid.load(p.folder / "terrain" / "grid.npz")
    q = p.result("layout")["positions"]
    f = land.invented(p.folder / "parcels.geojson", g.to_latlon, -900, 900, min(t["y"] for t in q) - 900, max(t["y"] for t in q) + 900, rows=6)
    return p, f


def test_the_tool_agrees_with_the_programs_own_layout_run(project, tmp_path):
    p, f = project
    kw = {"project": str(p.folder), "parcels": str(f), "out": "Eshe (invented)", "keep_drafts": True, "taking_part": "all"}
    r = toolbox.run("owner_change", kw, out=tmp_path / "a", log=quiet)["result"]
    d, own = r["data"], p.result("layout")
    assert d["today"]["net_gwh"] == pytest.approx(own["p50_gwh"], rel=1e-9) and d["today"]["wake_loss_pct"] == pytest.approx(own["wake_loss_pct"], abs=1e-9)
    assert d["gone"] and d["lost"]["turbines"] == 10 - len(d["gone"]) and d["again"]["turbines"] == 10
    assert len(d["drafts"]) == 3 and {q["name"] for q in layouts.sets(p)} >= set(d["drafts"])
    again = toolbox.run("owner_change", {**kw, "keep_drafts": False}, out=tmp_path / "b", log=quiet)["result"]["data"]
    assert again["positions"] == d["positions"]                                             # the same seed, the same answer
    layouts.save(p, "Original")
    for name, key in ((d["drafts"][0], "lost"), (d["drafts"][1], "again")):                  # the drafts, run by the program in full
        layouts.use(p, name)
        p.run("layout", log=quiet)
        got = p.result("layout")
        assert got["n_placed"] == d[key]["turbines"] and got["p50_gwh"] == pytest.approx(d[key]["net_gwh"], rel=2e-4)       # positions pass through a file, read between cells
    layouts.restore(p, "Original")
    text = json.dumps(r).lower()
    assert "fast model" in text and "not the value of anybody's land" in text and not any(w in text for w in ("feasib", "approved", "compliant", "certified"))
    pts = json.loads((tmp_path / "a" / "placed_again.geojson").read_text(encoding="utf-8"))["features"]
    assert len(pts) == 10 and all(q["properties"]["owner"] != "Eshe (invented)" for q in pts) and (tmp_path / "a" / "placed_again.kml").read_text(encoding="utf-8").count("<Placemark>") == 10


def test_the_tool_refuses_with_a_reason(project, tmp_path):
    p, f = project
    for kw, says in (({}, "Name at least one owner"), ({"out": "Nobody"}, "No owner and no parcel"), ({"out": "Faraja (invented)"}, "Nothing changes")):
        with pytest.raises(toolbox.ToolError, match=says):
            toolbox.run("owner_change", {"project": str(p.folder), "parcels": str(f), **kw}, out=tmp_path / "x", log=quiet)


def test_layouts_on_signed_land_never_shrink_as_more_owners_sign(project, tmp_path):
    p, f = project
    r = toolbox.run("signed_land", {"project": str(p.folder), "parcels": str(f), "seed": 2}, out=tmp_path / "s", log=quiet)["result"]
    G_ = r["data"]["groups"]
    assert [q["name"] for q in G_] == ["Signed only", "Signed and in negotiation", "All but refused", "All parcels"]
    n, net, km2 = ([q[k] for q in G_] for k in ("turbines", "net_gwh", "buildable_km2"))
    assert n == sorted(n) and km2 == sorted(km2) and all(b >= a - 1e-9 for a, b, m, k in zip(net, net[1:], n, n[1:]) if m == k)
    signed = {q["parcel"] for q in r["data"]["positions"]["Signed only"]}
    status = {q.id: q.status for q in land.read(f)}
    assert {status[i] for i in signed} == {"signed"} and r["data"]["next"]


def test_positions_from_a_file_become_a_draft_by_command(project, tmp_path):
    p, _ = project
    f = tmp_path / "mine.csv"
    f.write_text("name,latitude,longitude\nA1,-5.0,35.0\nA2,-5.01,35.0\n", encoding="utf-8")
    said = []
    assert layouts.main(["add", str(p.folder), "Mine", str(f)], say=said.append) == 0 and "2 positions" in said[0]
    assert next(q for q in layouts.sets(p) if q["name"] == "Mine")["turbines"] == ["A1", "A2"]
    layouts.save(p, "Kept one") if not any(q["name"] == "Kept one" for q in layouts.listing(p)) else None
    with pytest.raises(layouts.LayoutError, match="kept scenario"):
        layouts.add(p, "Kept one", [{"id": "A", "lat": -5.0, "lon": 35.0}])
    with pytest.raises(layouts.LayoutError, match="same name"):
        layouts.add(p, "Twice", [{"id": "A", "lat": -5.0, "lon": 35.0}] * 2)
