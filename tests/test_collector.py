"""The collector network: load flow against a case solved by hand and against pandapower, layouts against every possible one on
small farms, cable data against a public table, and the choice of a cable by the value of its losses.
Run: python -m pytest tests/test_collector.py -q   (pandapower is optional; its test is skipped without it)"""
import csv
import itertools
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import models, toolbox  # noqa: E402
from bohemian_wind.electrical import ElectricalError, cables, flow  # noqa: E402
from bohemian_wind.electrical import collector as net  # noqa: E402

quiet = lambda m: None  # noqa: E731
YEAR = flow.from_weibull(8.0, 2.0)


def farm(n: int, seed: int, half: float = 3000.0) -> np.ndarray:
    return np.vstack([[0.0, 0.0], np.random.default_rng(seed).uniform(-half, half, (n, 2))])


def test_two_nodes_by_hand():
    # one line of 1 + j0.5 ohm at 33 kV, 10 MW and 3 Mvar fed in at its end. With u = V2^2, the voltage solves
    # (u - (R P + X Q))^2 + (X P - R Q)^2 = V1^2 u
    P, Q, R, X, V1 = 10.0, 3.0, 1.0, 0.5, 33.0
    b, c = -(2 * (R * P + X * Q) + V1 ** 2), (R * P + X * Q) ** 2 + (X * P - R * Q) ** 2
    u = (-b + np.sqrt(b * b - 4 * c)) / 2
    f = flow.solve(flow.Branches(np.array([0]), np.array([R]), np.array([X]), np.array([0.0])), [P], [Q], V1)
    assert f["v_kv"][1, 0] == pytest.approx(np.sqrt(u), rel=1e-9)
    loss = R * (P * P + Q * Q) / u
    assert f["loss_mw"][0, 0] == pytest.approx(loss, rel=1e-9) and f["to_grid"][0].real == pytest.approx(P - loss, rel=1e-9)
    assert f["amps"][0, 0] == pytest.approx(1000 * np.hypot(P, Q) / np.sqrt(3 * u), rel=1e-9)
    # an idle cable of 10 km and 250 nF/km makes w C V^2 = 0.855 Mvar
    b = 2 * np.pi * 50 * 250e-9 * 10
    f = flow.solve(flow.Branches(np.array([0]), np.array([1.0]), np.array([1.0]), np.array([b])), [0.0], [0.0], 33.0)
    assert f["to_grid"][0].imag == pytest.approx(b * 33 ** 2, rel=0.001) == pytest.approx(0.855, rel=0.002)
    with pytest.raises(ElectricalError, match="no steady voltage"):
        flow.solve(flow.Branches(np.array([0]), np.array([5.0]), np.array([20.0]), np.array([0.0])), [-200.0], [0.0], 33.0)
    with pytest.raises(ElectricalError, match="loop"):
        flow.Branches(np.array([2, 1]), np.ones(2), np.ones(2), np.zeros(2)).order()


@pytest.mark.parametrize("seed,load,pf", [(1, 1.0, 1.0), (2, 0.6, 0.95), (3, 0.05, 0.9), (4, 0.0, 1.0)])
def test_against_pandapower(seed, load, pf):
    pp = pytest.importorskip("pandapower")
    xy = farm(18, seed)
    D = net.straight(xy)
    edges = net.branches(D, 5, xy) if seed % 2 else net.shortest_tree(D)
    s = net.sized("x", edges, D, cables.examples(33.0), kv=33.0, turbine_mw=5.0, pf=pf, duration=YEAR)
    n = len(xy) - 1
    p, q = 5.0 * load, 5.0 * load * np.tan(np.arccos(pf))
    g = pp.create_empty_network(f_hz=50)
    bus = [pp.create_bus(g, 33.0) for _ in range(n + 1)]
    pp.create_ext_grid(g, bus[0], 1.0)
    for i in range(1, n + 1):
        pp.create_sgen(g, bus[i], p, q)
    for (a, b), L, c, m in zip(s.edges, s.length, s.cable, s.side):
        pp.create_line_from_parameters(g, bus[a], bus[b], L / 1000, c.r, c.x, c.c, c.amps / 1000, parallel=int(m))
    pp.runpp(g, tolerance_mva=1e-10, numba=False)
    f = flow.solve(s.net(50.0), np.full((n, 1), p), np.full((n, 1), q), 33.0)
    assert np.abs(f["v_kv"][:, 0] / 33.0 - g.res_bus.vm_pu.to_numpy()).max() < 1e-9
    assert f["loss_mw"].sum() == pytest.approx(g.res_line.pl_mw.sum(), abs=1e-7)
    assert -f["to_grid"][0].real == pytest.approx(g.res_ext_grid.p_mw[0], abs=1e-6) and -f["to_grid"][0].imag == pytest.approx(g.res_ext_grid.q_mvar[0], abs=1e-6)
    assert np.abs(g.res_line.i_ka.to_numpy() * 1000 - [f["amps"][a - 1, 0] for a, _ in s.edges]).max() < 1e-4


def best_strings(D, most):
    """The least length of strings, by trying every way to split the turbines and every order."""
    n = len(D) - 1
    one = {}
    for k in range(1, most + 1):
        for g in itertools.combinations(range(1, n + 1), k):
            one[frozenset(g)] = min(net._length(D, p) for p in itertools.permutations(g))
    best = {frozenset(): 0.0}
    for k in range(1, n + 1):
        for g in itertools.combinations(range(1, n + 1), k):
            G = frozenset(g)
            first = min(g)
            best[G] = min(v + best[G - s] for s, v in one.items() if first in s and s <= G)
    return best[frozenset(range(1, n + 1))]


def best_tree(D, most):
    """The least tree with a limit, by trying every parent of every turbine."""
    n = len(D)
    out = np.inf
    for up in itertools.product(range(n), repeat=n - 1):
        length = sum(D[i + 1, p] for i, p in enumerate(up))
        if length >= out or any(p == i + 1 for i, p in enumerate(up)):
            continue
        try:
            if net.turbines_behind(n, [(i + 1, p) for i, p in enumerate(up)]).max() <= most:
                out = length
        except ElectricalError:
            pass
    return out


def test_layouts_against_every_possible_one():
    from scipy.sparse.csgraph import minimum_spanning_tree
    over = []
    for seed in range(8):
        xy = farm(7, 100 + seed)
        D = net.straight(xy)
        r = net.strings(D, 3, xy, avoid=False)
        assert sorted(k for q in r for k in q) == list(range(1, 8)) and max(len(q) for q in r) <= 3
        got, least = sum(net._length(D, q) for q in r), best_strings(D, 3)
        assert got >= least - 1e-6
        over.append(got / least - 1)
    assert max(over) < 0.05 and np.mean(over) < 0.01                       # never shorter than the best, and close to it
    tree = []
    for seed in range(4):
        xy = farm(5, 200 + seed)
        D = net.straight(xy)
        e = net.branches(D, 2, None, [net._edges(net.strings(D, 2, xy, avoid=False))])
        got, least = sum(D[a, b] for a, b in e), best_tree(D, 2)
        assert got >= least - 1e-6 and net.turbines_behind(6, e).max() <= 2
        tree.append(got / least - 1)
    assert max(tree) < 0.03
    for n in (10, 40):
        D = net.straight(farm(n, n))
        assert sum(D[a, b] for a, b in net.shortest_tree(D)) == pytest.approx(minimum_spanning_tree(D).sum())


def test_limits_hold_and_the_layouts_order_as_they_must():
    for seed, n in ((1, 30), (2, 60)):
        xy = farm(n, seed, 5000.0)
        D = net.straight(xy)
        r = net._edges(net.strings(D, 5, xy))
        b, t = net.branches(D, 5, xy, [r]), net.shortest_tree(D)
        L = lambda e: sum(D[i, j] for i, j in e)      # noqa: E731, B023
        assert L(t) <= L(b) + 1e-6 <= L(r) + 1e-5 and L(b) < L(net.esau_williams(D, 5, xy)) + 1e-6
        assert net.turbines_behind(n + 1, b).max() <= 5 and net.turbines_behind(n + 1, r).max() <= 5
        assert net.count_crossings(xy, b) == 0 and net.count_crossings(xy, r) == 0
    sq = np.array([[0, 0], [10, 10], [0, 10], [10, 0]], float)
    assert net.count_crossings(sq, [(0, 1), (2, 3)]) == 1 and net.count_crossings(sq, [(0, 2), (2, 1), (1, 3)]) == 0       # a shared end is no crossing


def test_example_cables_against_a_public_table():
    """The standard cable types of pandapower (BSD licence): single-core aluminium, 12/20 kV; resistance at 20 C, rating in soil of
    20 C and 1 K m/W."""
    public = {95: (0.313, 0.132, 216, 252), 150: (0.206, 0.116, 250, 319), 240: (0.122, 0.112, 304, 421)}
    for mm2, (r, x, c, amps) in public.items():
        k = cables.example(mm2, 20.0, soil_c=20.0, soil_km_w=1.0, depth_m=0.7)
        assert k.r / (1 + 0.00403 * 70) == pytest.approx(r, rel=0.05) and k.x == pytest.approx(x, rel=0.07)
        assert k.c == pytest.approx(c, rel=0.03) and k.amps == pytest.approx(amps, rel=0.08)
    sizes = cables.examples(33.0)
    assert all(a.r > b.r and a.amps < b.amps and a.c < b.c for a, b in zip(sizes, sizes[1:]))
    assert cables.example(240, 33.0, soil_c=40.0).amps == pytest.approx(cables.example(240, 33.0, soil_c=25.0).amps * np.sqrt(50 / 65), rel=1e-9)
    with pytest.raises(ElectricalError, match="36 kV"):
        cables.example(240, 110.0)
    assert net.per_cable(cables.Cable("c", 0.1, 0.1, 200, 350.0), 33.0, 5.0) == 4                    # sqrt(3) x 33 x 0.35 = 20.0 MVA


def test_the_year_keeps_its_energy_and_its_loss_factor():
    mw = np.random.default_rng(1).uniform(0, 50, 8760)
    d = flow.from_hours(mw, 50.0)
    assert d.hours.sum() == pytest.approx(8760) and d.capacity_factor == pytest.approx(mw.mean() / 50, rel=1e-9) and d.loss_factor == pytest.approx((mw ** 2).mean() / 2500, rel=0.001)
    flat = flow.from_hours(np.full(8760, 25.0), 50.0)
    assert flat.capacity_factor == pytest.approx(0.5) and flat.loss_factor == pytest.approx(0.25)
    # at a loss that goes with the square of the load, the yearly loss is the loss at full load x the loss factor x 8,760 h
    xy = np.array([[0.0, 0.0], [1500.0, 0.0]])
    c = [cables.Cable("c", 0.2, 0.1, 0.0, 400.0)]
    s = net.sized("one", [(1, 0)], net.straight(xy), c, kv=33.0, turbine_mw=10.0, pf=1.0, duration=d)
    assert s.year_mwh == pytest.approx(s.full["loss_mw"].sum() * d.loss_factor * 8760, rel=0.005)
    assert s.full["loss_mw"].sum() == pytest.approx(0.3 * (10 / 33) ** 2, rel=0.01)                  # 0.2 ohm/km x 1.5 km x (P / V)^2
    w = flow.from_weibull(8.0, 2.0)
    v = 8.0 * np.random.default_rng(0).weibull(2.0, 400_000)
    p = np.where((v >= 3) & (v < 25), np.minimum((v ** 3 - 27) / (1728 - 27), 1.0), 0.0)
    assert w.capacity_factor == pytest.approx(p.mean(), abs=0.002)


def test_a_dearer_cable_is_taken_when_its_losses_are_worth_more():
    xy = np.array([[0.0, 0.0], [1000.0, 0.0]])
    D = net.straight(xy)
    thin, thick = cables.Cable("thin", 0.4, 0.1, 0.0, 300.0, 20.0), cables.Cable("thick", 0.1, 0.1, 0.0, 600.0, 60.0)
    d = flow.from_hours(np.full(8760, 10.0), 10.0)
    I = 10e3 / (np.sqrt(3) * 33)                                                                     # noqa: E741  175 A, all year
    saved = 3 * I ** 2 * (0.4 - 0.1) * 1e-6 * 8760                                                  # 241 MWh a year on 1 km
    even = 40_000.0 / (saved * net.life(20, 0.0))                                                    # 40 a metre more, over 20 years with no interest
    for value, want in ((0.95 * even, "thin"), (1.05 * even, "thick")):
        s = net.sized("e", [(1, 0)], D, [thin, thick], kv=33.0, turbine_mw=10.0, pf=1.0, duration=d, loss_value=value, life_factor=net.life(20, 0.0))
        assert s.cable[0].name == want
    assert net.price_of(s) == pytest.approx(60_000.0) and net.life(20, 8.0) == pytest.approx(9.818, abs=0.001)
    # more than the largest cable carries: laid side by side
    s = net.sized("p", [(1, 0)], D, [thin], kv=33.0, turbine_mw=40.0, pf=1.0, duration=d)
    assert s.side[0] == 3 and s.full["load"][0] <= 1.0                                               # 700 A over 300 A


def test_lengths_along_roads_and_the_trench_they_share():
    xy = np.array([[0.0, 0.0], [1000.0, 500.0], [1000.0, -500.0]])
    roads = [np.array([[0.0, 0.0], [1000.0, 0.0]]), np.array([[1000.0, 0.0], [1000.0, 500.0]]), np.array([[1000.0, 0.0], [1000.0, -500.0]])]
    way = net.Along(xy, roads)
    assert way.length[0, 1] == pytest.approx(1500.0, abs=0.1) and way.length[1, 2] == pytest.approx(1000.0, abs=0.1)
    assert way.trench([(1, 0), (2, 0)]) == pytest.approx(2000.0, abs=0.1)                            # 3,000 m of cable in 2,000 m of trench
    assert np.allclose(way.path(0, 1)[[0, -1]], xy[[0, 1]])
    with pytest.raises(ElectricalError, match="cut off"):
        net.Along(xy, [roads[0], np.array([[1000.0, 400.0], [1000.0, 500.0]])])


def test_the_users_own_cable_table(tmp_path):
    f = tmp_path / "c.csv"
    f.write_text("name,r_ohm_per_km,x_ohm_per_km,c_nf_per_km,ampacity_a,price_per_m\nbig,0.08,0.1,300,600,50\nsmall,0.3,0.13,180,250,20\n", encoding="utf-8")
    c = cables.read(f)
    assert [k.name for k in c] == ["small", "big"] and c[1].price == 50.0
    for bad, say in (("name,r_ohm_per_km\na,1\n", "missing"), ("name,r_ohm_per_km,x_ohm_per_km,c_nf_per_km,ampacity_a\na,x,1,1,1\n", "not a number"),
                     ("name,r_ohm_per_km,x_ohm_per_km,c_nf_per_km,ampacity_a\na,0,1,1,1\n", "above zero")):
        f.write_text(bad, encoding="utf-8")
        with pytest.raises(ElectricalError, match=say):
            cables.read(f)


def test_the_tool_sizes_three_layouts_and_its_files_agree(tmp_path):
    rec = toolbox.run("collector_network", {}, out=tmp_path / "c", example=True, log=quiet)
    d = rec["result"]["data"]["layouts"]
    assert set(d) == {"tree", "branches", "strings"} and d["tree"]["trench_m"] <= d["branches"]["trench_m"] + 1 <= d["strings"]["trench_m"] + 2
    rows = list(csv.DictReader(open(tmp_path / "c" / "stretches.csv", encoding="utf-8")))
    for key, title in (("tree", "Shortest tree"), ("branches", "Branches"), ("strings", "Strings")):
        mine = [r for r in rows if r["layout"] == title]
        assert len(mine) == 17 and sum(float(r["length_m"]) * int(r["cables_side_by_side"]) for r in mine) == pytest.approx(d[key]["cable_m"], abs=2)
        assert sum(float(r["loss_year_mwh"]) for r in mine) == pytest.approx(d[key]["loss_year_mwh"], abs=0.2) and max(float(r["load_pct"]) for r in mine) <= 100.0
        assert d[key]["q_idle_mvar"] == pytest.approx(d[key]["charging_mvar"], rel=0.02)
    assert set(rec["models"]) == {"electrical:radial_flow", "electrical:collector_layouts"} and any("invented" in c for c in rec["result"]["cautions"])
    assert models.get("electrical", "radial_flow").label == "Calculation-verified" and models.get("electrical", "collector_layouts").label == "Experimental"
    ex = {k: rec["inputs"][k] for k in ("turbines", "rated_mw")}
    # the user's prices and the value of a loss, an hourly file, no substation given, and along a road
    c = tmp_path / "k.csv"
    c.write_text("name,r_ohm_per_km,x_ohm_per_km,c_nf_per_km,ampacity_a,price_per_m\na,0.4,0.14,170,250,20\nb,0.16,0.12,230,400,35\nc,0.08,0.11,300,600,60\n", encoding="utf-8")
    h = tmp_path / "h.csv"
    h.write_text("net_mw\n" + "".join(f"{v:.2f}\n" for v in np.random.default_rng(2).uniform(0, 80, 8760)), encoding="utf-8")
    r = toolbox.run("collector_network", {**ex, "cables": str(c), "generation": str(h), "loss_value": 60}, out=tmp_path / "v", log=quiet)["result"]
    assert r["data"]["layouts"]["strings"]["price"] > 0 and r["data"]["layouts"]["strings"]["lost_value_today"] > 0 and any("No substation was given" in x for x in r["cautions"])
    assert r["data"]["capacity_factor"] == pytest.approx(40 / 85, abs=0.01) and not any("invented examples" in x for x in r["cautions"])
    h.write_text("net_mw\n" + "200\n" * 8760, encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="more than the 85 MW"):
        toolbox.run("collector_network", {**ex, "generation": str(h)}, out=tmp_path / "w", log=quiet)
    with pytest.raises(toolbox.ToolError, match="cannot carry one turbine"):
        toolbox.run("collector_network", {**ex, "voltage_kv": 3.0}, out=tmp_path / "w", log=quiet)


def test_the_tool_follows_the_roads_given(tmp_path):
    m = 1 / 110_574.0
    t = tmp_path / "t.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i},{-5 + y * m:.7f},35.0\n" for i, y in enumerate((500, 1000, 1500))), encoding="utf-8")
    line = [[35.0, -5.0], [35.0, -5 + 1500 * m]]
    f = tmp_path / "r.geojson"
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": line}}]}), encoding="utf-8")
    r = toolbox.run("collector_network", {"turbines": str(t), "rated_mw": 4, "substation_lat": -5.0, "substation_lon": 35.0, "roads": str(f), "slack_pct": 0, "max_per_string": 1}, out=tmp_path / "o", log=quiet)["result"]
    s = r["data"]["layouts"]["strings"]
    assert s["feeders"] == 3 and s["cable_m"] == pytest.approx(3000, abs=3) and s["trench_m"] == pytest.approx(1500, abs=2)      # three cables in one trench
