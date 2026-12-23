"""The layout search against cases whose best answer is known: every combination tried, a line by hand, the most that fit; the same
seed gives the same layout; no planted rule is ever broken. Everything is invented. Run: python -m pytest tests/test_layout_search.py -q"""
import itertools
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("py_wake")

from bohemian_wind import terrain  # noqa: E402
from bohemian_wind.energy import cost  # noqa: E402
from bohemian_wind.energy.turbine import PRESETS  # noqa: E402
from bohemian_wind.environment import flicker, noise  # noqa: E402
from bohemian_wind.optimise import OptimiseError, limits, search, several  # noqa: E402
from bohemian_wind.optimise.site import Site, money  # noqa: E402

T = PRESETS["4.5 MW, 163 m rotor"]
D = T.rotor_m
ROSE = np.array([5, 9, 22, 28, 12, 4, 3, 3, 5, 4, 3, 2.0]) / 100.0


def site(f=ROSE, hill=0.0, wake="jensen075", homes=(), **kw) -> Site:
    """Ground of 8 km x 8 km on 100 m cells, windier towards the north-east by `hill` across the map; wind mostly from the east."""
    g = terrain.from_function(lambda x, y: np.zeros_like(x), -5.0, 35.0, half_km=4.0, res=100.0)
    X, Y = g.mesh()
    ratio = np.repeat((1.0 + hill * (X + 0.6 * Y) / 8000.0 + 0.3 * hill * np.sin(X / 700.0) * np.cos(Y / 900.0))[None], 12, axis=0)
    h = [{"name": f"H{i + 1}", "x": float(a), "y": float(b)} for i, (a, b) in enumerate(homes)]
    return Site(g, ratio, np.arange(0.0, 360.0, 30.0), np.asarray(f, dtype=float), np.full(12, 8.6), np.full(12, 2.2), T, 1.10, 0.10, wake, 0.9, np.ones(g.shape, bool),
                homes=h, noise={"lw": 106.0, "limit": 45.0, "terrain": False}, flicker={"hours": 30.0, "minutes": 30.0, "year": 2027, "terrain": False}, ground=g, **kw)


def lattice(nx, ny, dx, dy):
    X, Y = np.meshgrid((np.arange(nx) - (nx - 1) / 2) * dx, (np.arange(ny) - (ny - 1) / 2) * dy)
    return X.ravel(), Y.ravel()


def every_combination(p: search.Problem, n: int) -> tuple:
    """The true best by the fast model: (score, places)."""
    best = (-np.inf, None)
    for c in itertools.combinations(range(len(p.x)), n):
        c = np.array(c)
        if p.broken(c):
            continue
        v = p.score(c, float(p.farm.energy(c).sum()), float(p.points.free[c].sum()))
        if v > best[0]:
            best = (v, tuple(c))
    return best


@pytest.mark.parametrize("wake", ["niayifar", "jensen075", "turbopark"])
def test_the_fast_model_ranks_and_nearly_matches_the_full_one(wake):
    s = site(hill=0.10, wake=wake)
    rng = np.random.default_rng(3)
    fast, full, free = [], [], []
    for _ in range(5):
        x, y = lattice(4, 3, 900.0, 800.0)
        x, y = x + rng.integers(-3, 4, 12) * 100.0, y + rng.integers(-2, 3, 12) * 100.0
        P = s.points(x, y)
        z = s.full(x, y)
        fast.append(float(s.farm(P).energy(np.arange(12)).sum()))
        full.append(float(z["wake"].sum()))
        free.append(float(P.free.sum() / z["gross"].sum()))
    fast, full = np.array(fast), np.array(full)
    assert np.abs(fast / full - 1).max() < 0.006 and np.abs(np.array(free) - 1).max() < 0.003
    assert np.abs((fast / full) / (fast / full).mean() - 1).max() < 0.003              # what ranking needs: the same error for every layout


def test_adding_one_by_the_short_way_agrees_with_working_the_whole_set_out():
    s = site(hill=0.1, wake="turbopark")                                               # no second round in this model: the two must be equal
    x, y = lattice(5, 4, 700.0, 600.0)
    F = s.farm(s.points(x, y))
    idx, more = np.array([0, 3, 7, 12]), np.array([5, 9, 18])
    got = F.with_one_more(idx, F.pairs(idx, idx), more)
    assert got == pytest.approx([F.energy(np.append(idx, i)).sum() for i in more], rel=1e-5)


def test_it_finds_the_best_of_every_combination():
    x, y = lattice(4, 4, 600.0, 900.0)                                                  # 16 places, 4 turbines: 1,820 combinations before the rules
    for seed, link in ((1, None), (2, 1100.0)):
        p = search.Problem(site(hill=0.12), x, y, search.Rules(4, link_m=link))
        best, places = every_combination(p, 4)
        r = search.run(p, starts=2, moves=600, seed=seed)
        assert tuple(sorted(r["idx"].tolist())) == places and max(q["fast_score"] for q in r["starts"]) == pytest.approx(best, rel=1e-9)


def test_with_the_full_wake_model_too_the_best_of_every_combination_is_found():
    s = site(hill=0.05)
    x, y = lattice(9, 1, 500.0, 1.0)
    p = search.Problem(s, x, y, search.Rules(3, link_m=None))
    true = {c: s.full(x[list(c)], y[list(c)])["net_gwh"] for c in itertools.combinations(range(9), 3) if not p.broken(c)}
    r = search.run(p, starts=2, moves=300, seed=1)
    assert len(true) > 5 and tuple(sorted(r["idx"].tolist())) == max(true, key=true.get)


def test_on_a_line_along_the_wind_two_turbines_go_to_its_ends():
    one = np.zeros(12)
    one[3] = 1.0                                                                       # all wind from the east (90 degrees), the same everywhere
    x = np.arange(-3000.0, 3001.0, 300.0)
    p = search.Problem(site(f=one), x, np.zeros(len(x)), search.Rules(2, link_m=None))
    r = search.run(p, starts=2, moves=400, seed=5)
    assert sorted(r["x"].tolist()) == [-3000.0, 3000.0]


def test_the_same_seed_gives_the_same_layout_and_the_time_limit_is_said():
    s = site(hill=0.08)
    g = s.grid
    r_, c_ = np.nonzero(np.hypot(*g.mesh()) < 2500)
    a, b = (search.run(search.Problem(s, g.x[c_], g.y[r_], search.Rules(8)), starts=2, moves=400, seed=11) for _ in range(2))
    assert a["idx"].tolist() == b["idx"].tolist() and a["full"]["net_gwh"] == b["full"]["net_gwh"] and not a["stopped"]
    assert [t[-1][1] for t in a["trace"]] == [t[-1][1] for t in b["trace"]] and all(v[1] <= w[1] for t in a["trace"] for v, w in zip(t, t[1:]))      # the best only rises
    assert search.run(search.Problem(s, g.x[c_], g.y[r_], search.Rules(8)), starts=2, moves=100_000, seed=11, seconds=2.0)["stopped"]


def test_the_most_turbines_on_a_line_and_on_a_square():
    x = np.arange(0.0, 3001.0, 100.0)                                                  # north to south, across an east wind: 3 rotors apart
    p = search.Problem(site(f=np.eye(12)[3]), np.zeros(len(x)), x, search.Rules(30, n_min=1, link_m=None), goal="capacity")
    r = search.run(p, starts=2, moves=400, seed=1)
    gap = int(np.ceil(3 * D / 100.0)) * 100                                             # 489 m on 100 m cells: 500 m
    assert len(r["idx"]) == 3000 // gap + 1 == 7 and not p.broken(r["idx"])
    x, y = lattice(3, 3, 1200.0, 520.0)                                                # 7.4 rotors along, 3.2 across: all nine fit
    q = search.Problem(site(f=np.eye(12)[3]), x, y, search.Rules(30, n_min=1, link_m=None), goal="capacity")
    assert len(search.run(q, starts=1, moves=100, seed=1)["idx"]) == 9


def test_the_users_costs_give_the_programs_cost_of_energy_and_the_search_finds_its_best():
    c = cost.Costs(1.4e6, 40_000.0, 350.0, 25.0, 8.0, "XYZ", (0.0, -2500.0))
    s = site(hill=0.10, costs=c)
    x, y = lattice(5, 3, 700.0, 900.0)
    idx = np.array([0, 4, 7])
    old = cost.of_layout(c, 13.5, x[idx], y[idx], 40_000.0)
    m = money(c, 13.5, 40_000.0, cost.tree_length(x[idx], y[idx], c.connection_xy))
    assert m["cost_per_mwh"] == pytest.approx(old["cost_of_energy_per_mwh"], rel=1e-12)
    by_hand = (50.0 * 40_000 - 40_000 * 13.5 - 9000.0) / c.recovery - (1.4e6 * 13.5 + 350 * 1000.0 + 2e6)     # rent 9,000 a year, 1 km of road, a line of 2 million
    assert money(c, 13.5, 40_000.0, 1000.0, 9000.0, 2e6, 50.0)["value"] == pytest.approx(by_hand, rel=1e-12)
    for goal in ("cost", "value", "length"):
        p = search.Problem(s, x, y, search.Rules(4, link_m=None), goal=goal, tariff=70.0)
        best, places = every_combination(p, 4)
        r = search.run(p, starts=2, moves=500, seed=1)
        assert max(q["fast_score"] for q in r["starts"]) == pytest.approx(best, rel=1e-6), goal
    with pytest.raises(OptimiseError, match="no price list"):
        search.Problem(site(), x, y, search.Rules(3), goal="cost")
    with pytest.raises(OptimiseError, match="tariff"):
        search.Problem(s, x, y, search.Rules(3), goal="value")


def test_the_number_of_turbines_is_free_when_the_value_decides():
    c = cost.Costs(1.4e6, 40_000.0, 350.0, 25.0, 8.0)
    x, y = lattice(4, 3, 1300.0, 700.0)
    s = site(hill=0.5, costs=c)                                                        # half the places are too calm to pay
    p = search.Problem(s, x, y, search.Rules(12, n_min=1, link_m=None), goal="value", tariff=52.0)
    best = max(every_combination(p, n)[0] for n in range(1, 13))
    r = search.run(p, starts=2, moves=1500, seed=2)
    assert max(q["fast_score"] for q in r["starts"]) == pytest.approx(best, rel=1e-6) and 1 < len(r["idx"]) < 12


def test_planted_rules_are_never_broken():
    s = site(hill=0.15)
    g = s.grid
    r_, c_ = np.nonzero(np.abs(g.mesh()[0]) + np.abs(g.mesh()[1]) < 3000)
    x, y = g.x[c_], g.y[r_]
    east = (x > 0).astype(int)                                                         # two parcels, the windy one in the east
    free = search.Problem(s, x, y, search.Rules(8, link_m=2500.0), parcel=east, owner=east)
    r = search.run(free, starts=1, moves=500, seed=1)
    assert np.bincount(east[r["idx"]])[1] > 3                                          # left alone, it goes where the wind is
    for rules in (search.Rules(8, per_parcel=3), search.Rules(8, per_owner=3)):
        capped = search.Problem(s, x, y, rules, parcel=east, owner=east)
        q = search.run(capped, starts=2, moves=500, seed=1)
        assert np.bincount(east[q["idx"]]).max() <= 3 and len(q["idx"]) == 6            # 3 on each: two of the eight cannot be placed
    keep = [int(np.argmin(np.hypot(x + 1500, y + 200))), int(np.argmin(np.hypot(x + 1500, y - 800)))]
    p = search.Problem(s, x, y, search.Rules(6), keep=keep)
    q = search.run(p, starts=2, moves=500, seed=1)
    assert set(keep) <= set(q["idx"].tolist()) and len(q["idx"]) == 6 and not p.broken(q["idx"])
    xs, ys = q["x"], q["y"]
    for i, j in itertools.combinations(range(6), 2):                                   # the spacing ellipse, by hand
        t = np.radians(s.theta)
        dx, dy = xs[i] - xs[j], ys[i] - ys[j]
        al, cr = dx * np.sin(t) + dy * np.cos(t), -dx * np.cos(t) + dy * np.sin(t)
        assert (al / (7 * D)) ** 2 + (cr / (3 * D)) ** 2 >= 1.0
    assert p.broken(keep + [keep[0] + 1]) == ["spacing"] and p.broken([0, 5, 9])        # the check itself finds a planted fault
    assert "more turbines than allowed" in free.broken(np.arange(9)) and "not in one piece" in search.Problem(s, x, y, search.Rules(2, link_m=500.0)).broken([0, len(x) - 1])


def test_several_groups_of_at_least_so_many():
    s = site(hill=0.05)
    x, y = lattice(4, 2, 1300.0, 700.0)
    x, y = np.r_[x - 2000.0, x[:4] + 3500.0], np.r_[y, y[:4]]                           # eight places in the west, four far to the east
    p = search.Problem(s, x, y, search.Rules(6, link_m=1500.0, min_cluster=3), goal="gross")
    r = search.run(p, starts=3, moves=600, seed=1)
    sizes = sorted(len(q) for q in search.pieces(r["x"], r["y"], 1500.0))
    assert len(r["idx"]) == 6 and sizes[0] >= 3 and not p.broken(r["idx"])
    assert p.broken([0, 1, 2, 3, 4, 8]) == ["not in one piece"]                         # one alone in the east


def test_noise_at_a_home_holds_the_turbines_off_and_agrees_with_the_programs_own_method():
    home = [(900.0, 300.0)]
    s = site(hill=0.25, homes=home)
    g = s.grid
    r_, c_ = np.nonzero(np.hypot(g.mesh()[0] - 900, g.mesh()[1] - 300) < 2400)
    x, y = g.x[c_], g.y[r_]
    loud = search.run(search.Problem(s, x, y, search.Rules(6)), starts=1, moves=400, seed=1)
    ts = lambda q: [{"id": str(i), "x": float(a), "y": float(b)} for i, (a, b) in enumerate(zip(q["x"], q["y"]))]      # noqa: E731
    assert noise.at_receptors(g, ts(loud), s.homes, T.hub_m, 106.0, limit=45.0)["over_limit"] == 1
    N = limits.Noise(s, x, y)
    p = search.Problem(s, x, y, search.Rules(6), limits=[N], noise=N)
    quiet = search.run(p, starts=2, moves=600, seed=1)
    own = noise.at_receptors(g, ts(quiet), s.homes, T.hub_m, 106.0, limit=45.0)
    assert own["over_limit"] == 0 and len(quiet["idx"]) == 6 and quiet["full"]["net_gwh"] < loud["full"]["net_gwh"]
    assert 10 * np.log10(p.totals(quiet["idx"])[0][0]) == pytest.approx(own["receptors"][0]["level_dba_precise"], abs=0.006)
    assert limits.in_full(s, quiet["x"], quiet["y"], with_flicker=False)["noise_over"] == 0
    near = int(np.argmin(np.hypot(x - 900, y - 500)))                                  # a turbine that must stay already has the home over the limit
    held = search.Problem(s, x, y, search.Rules(4), limits=[N], noise=N, keep=[near])
    q = search.run(held, starts=1, moves=400, seed=1)
    assert near in q["idx"] and N.excess(held.totals(q["idx"])[0]) <= N.excess(N.col(near)) + 1e-6


def test_the_quick_flicker_table_against_the_programs_own_method():
    rng = np.random.default_rng(8)
    homes = [(0.0, 0.0), (700.0, 150.0), (-900.0, -100.0), (300.0, 1200.0)] + [(float(a), float(b)) for a, b in rng.uniform(-1600, 1600, (120, 2))]
    s = site(homes=homes)
    x, y = np.array([500.0, -500.0, 0.0]), np.array([100.0, 0.0, 700.0])
    rows = {h["name"]: h for h in flicker.at_receptors(s.grid, [{"x": a, "y": b} for a, b in zip(x, y)], s.homes, T.hub_m, D, 2027, step_min=2)["receptors"]}
    F = limits.Flicker(s, x, y)                                                          # careful: for staying within a limit
    n, total = len(F.homes), F.col(0) + F.col(1) + F.col(2)
    missed = [h["name"] for i, h in enumerate(F.homes) if rows[h["name"]]["over_limit"] and not (total[i] > 30.0 or total[n + i] > 30.0)]
    assert missed == []                                                                  # what the careful reading passes, the full method passes
    assert F.excess(total) > 0 and F.excess(np.zeros_like(total)) == 0 and F.over(np.zeros_like(total)) == 0
    C = limits.Flicker(s, x, y, careful=False)                                           # to compare two layouts: near the true number of homes
    own = sum(h["over_limit"] for h in rows.values())
    got = C.over(C.col(0) + C.col(1) + C.col(2))
    assert own > 20 and abs(got - own) <= 0.12 * own and F.over(total) >= got


def test_between_two_goals_no_layout_given_is_beaten_by_another_and_the_ends_are_the_true_ones():
    c = cost.Costs(1.4e6, 0.0, 350.0)
    x, y = lattice(5, 3, 1200.0, 900.0)
    s = site(costs=c)
    X, Y = s.grid.mesh()                                                                 # two windy corners far apart: energy pulls one way, short roads the other
    s.ratio = s.ratio + 0.2 * (np.exp(-((X - 2400) ** 2 + (Y - 900) ** 2) / 1500.0 ** 2) + np.exp(-((X + 2400) ** 2 + (Y + 900) ** 2) / 1500.0 ** 2))[None]
    p = search.Problem(s, x, y, search.Rules(4, link_m=None))
    F = several.front(p, ["net", "length"], points=3, moves=300, starts=2)
    net, km = np.array([f["net"] for f in F]), np.array([f["length"] for f in F])
    assert len(F) >= 3 and (np.diff(net) < 0).all() and (np.diff(km) < 0).all()          # along the front one falls as the other gets better
    fast = np.array([f["fast"]["net"] for f in F])
    assert all(np.isfinite(fast)) and len({tuple(f["idx"]) for f in F}) == len(F)
    level = net[0] - 0.4 * (net[0] - net[-1])                                            # a floor asked for by hand is kept
    q = search.Problem(s, x, y, p.rules, goal="length", floor={"net": level})
    r = search.run(q, starts=2, moves=500, seed=1)
    assert p.farm.energy(r["idx"]).sum() * s.other >= level and -every_combination(q, 4)[0] == pytest.approx(q.length(r["idx"]), rel=0.001)
    assert km[-1] == pytest.approx(-every_combination(search.Problem(p.site, x, y, p.rules, goal="length"), 4)[0], rel=0.001)
    rows = [{"net": 1.0, "length": 5.0}, {"net": 2.0, "length": 5.0}, {"net": 3.0, "length": 9.0}, {"net": 2.0, "length": 5.0}]
    assert several.undominated(rows, ["net", "length"]) == [rows[1], rows[2]]
    assert len(several.mixes(3)) == 10 and all(sum(m) == 3 for m in several.mixes(3))
    with pytest.raises(OptimiseError, match="two to four"):
        several.front(p, ["net"])


def test_three_goals_give_layouts_none_of_which_is_beaten():
    x, y = lattice(5, 3, 1200.0, 900.0)
    p = search.Problem(site(hill=0.2, costs=cost.Costs(1.4e6)), x, y, search.Rules(4, link_m=None))
    goals = ["net", "length", "wake"]
    F = several.front(p, goals, moves=150, starts=2)
    v = np.array([[f["net"], -f["length"], -f["wake"]] for f in F])
    assert len(F) >= 3 and not any((v[j] >= v[i]).all() and (v[j] > v[i]).any() for i in range(len(F)) for j in range(len(F)))
    assert max(f["net"] for f in F) >= max(p.measures(np.array(c), float(p.farm.energy(c).sum()), 1.0, ["net"])["net"] for c in itertools.combinations(range(0, 15, 3), 4) if not p.broken(c)) * 0.995


def test_no_room_is_said_and_not_hidden():
    with pytest.raises(OptimiseError, match="no place left"):
        search.Problem(site(), [], [], search.Rules(3))
    x, y = lattice(3, 1, 100.0, 1.0)
    r = search.run(search.Problem(site(), x, y, search.Rules(3)), starts=1, moves=50, seed=1)
    assert len(r["idx"]) == 1                                                            # three places 100 m apart hold one turbine


@pytest.mark.parametrize("second, words", [("Farthest from the places to keep clear of", "needs a file of those places"), ("Least cost of energy", "enter your costs first")])
def test_a_second_goal_without_what_it_needs_says_so(tmp_path, second, words):
    from bohemian_wind import toolbox
    ex = toolbox.get("layout_search").example(tmp_path)
    with pytest.raises(toolbox.ToolError, match=words):
        toolbox.run("layout_search", {**ex, "second_goal": second}, out=tmp_path / "o", log=lambda m: None)
