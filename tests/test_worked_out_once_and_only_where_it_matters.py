"""Faster, with the same figures: what was worked out a moment ago is not worked out again, and what cannot change a result is not looked at.
Each short way is held against the long one it replaces: every road searched through the whole window, every cell round a pad, every minute of
the sun, and scipy's own way to its solver.
Run: python -m pytest tests/test_worked_out_once_and_only_where_it_matters.py -q"""
import numpy as np
import pytest

from bohemian_wind import models, terrain, toolbox
from bohemian_wind.civil import earthworks as ew
from bohemian_wind.civil import profile, roads
from bohemian_wind.environment import flicker, solar
from bohemian_wind.toolbox import earthworks as works

quiet = lambda *m: None  # noqa: E731


def hills(x, y):
    return 900.0 + 70.0 * np.sin(x / 610.0) * np.cos(y / 540.0) + 25.0 * np.sin(x / 190.0 + y / 260.0) + 0.02 * x


@pytest.fixture(autouse=True)
def nothing_kept():
    works._LAST.clear()                                                      # noqa: SLF001
    yield
    works._LAST.clear()                                                      # noqa: SLF001


# ---------- once ----------

@pytest.fixture
def counted(monkeypatch):
    """How often the pads and the level lines are worked out."""
    n, pads, line = {"pads": 0, "lines": 0}, ew.pad_works, profile.grade_line
    monkeypatch.setattr(ew, "pad_works", lambda *a, **k: (n.__setitem__("pads", n["pads"] + 1), pads(*a, **k))[1])
    monkeypatch.setattr(profile, "grade_line", lambda *a, **k: (n.__setitem__("lines", n["lines"] + 1), line(*a, **k))[1])
    return n


def test_the_bill_after_the_earthworks_works_out_no_volume_again(tmp_path, counted):
    site = works._example(tmp_path / "site")                                 # noqa: SLF001
    asked = {**site, "redraws": 6}
    first = toolbox.run("earthworks", asked, out=tmp_path / "1", log=quiet)["result"]["data"]
    done = dict(counted)
    assert done["pads"] == 5 * 7 and done["lines"] > 0                       # five pads on the heights as given, and on each of the six redraws
    said = []
    bill = toolbox.run("civil_quantities", {**asked, "redraws": 4, "rate_cut_m3": 3.0}, out=tmp_path / "2", log=said.append)["result"]["data"]
    assert counted == done and any("taken from there" in s for s in said)
    works._LAST.clear()                                                      # noqa: SLF001
    alone = toolbox.run("civil_quantities", {**asked, "redraws": 4, "rate_cut_m3": 3.0}, out=tmp_path / "3", log=quiet)["result"]["data"]
    assert counted["pads"] == done["pads"] + 5 * 5 and alone == bill         # worked out by itself it gives the very same, the range of the redraws with it
    assert sum(x["quantity"] for x in bill["lines"] if x["what"] == "Cut") == pytest.approx(first["cut_m3"], rel=1e-9)


@pytest.mark.parametrize("change", [{"max_gradient_pct": 9.0}, {"pad_length_m": 60.0}, {"topsoil_m": 0.3}, {"pad_direction_deg": 90.0}, {"height_error_m": 1.0}])
def test_any_other_input_is_worked_out_anew(tmp_path, counted, change):
    site = {**works._example(tmp_path / "site"), "redraws": 2}               # noqa: SLF001
    a = toolbox.run("earthworks", site, out=tmp_path / "1", log=quiet)["result"]["data"]
    before = counted["pads"]
    b = toolbox.run("earthworks", {**site, **change}, out=tmp_path / "2", log=quiet)["result"]["data"]
    assert counted["pads"] == 2 * before and a != b


def test_every_input_of_the_earthworks_is_one_the_volumes_rest_on_or_named_here():
    """An input that is forgotten would bring back the volumes of another question."""
    apart = {"roads", "project", "redraws"}                                  # the content of the roads and of the ground is read; redraws only adds to what is there
    assert {p.key for p in works.WORK_PARAMS} == set(works.RESTS_ON) | apart


def test_more_redraws_go_on_from_those_that_are_there(tmp_path):
    site = works._example(tmp_path / "site")                                 # noqa: SLF001
    a = toolbox.coerce(toolbox.get("earthworks"), {**site, "redraws": 3})
    turbines, _, grid = works.civilkit.site(a, log=quiet)
    few = works.compute(a, turbines, grid, quiet)["draws"]
    more = works.compute({**a, "redraws": 5}, turbines, grid, quiet)["draws"]
    works._LAST.clear()                                                      # noqa: SLF001
    assert len(few) == 3 and np.array_equal(more[:3], few) and np.array_equal(more, works.compute({**a, "redraws": 5}, turbines, grid, quiet)["draws"])


def test_a_run_describes_only_the_models_it_used(tmp_path, monkeypatch):
    """To describe the CFD solvers means to look for their programs: no work of a run on roads."""
    asked = []
    monkeypatch.setattr(models.Model, "describe", (lambda real: lambda self: (asked.append(f"{self.family}:{self.key}"), real(self))[1])(models.Model.describe))
    rec = toolbox.run("earthworks", {**works._example(tmp_path / "site"), "redraws": 0}, out=tmp_path / "1", log=quiet)      # noqa: SLF001
    assert asked == ["civil:earthworks"] and rec["models"] == {"civil:earthworks": models.versions()["civil:earthworks"]}


# ---------- only where it matters ----------

class Whole(roads.Network):
    """The search as it was: from every road placed, through the whole window, each time."""

    def __init__(self, g):
        super().__init__(g)
        self.every = []

    def states(self, cells, along=None):
        self.every.append(super().states(cells, along))
        return self.every[-1]

    def spread(self, states, limit=np.inf):
        super().spread(np.concatenate(self.every))


@pytest.mark.parametrize("seed", [8, 9, 11])
@pytest.mark.parametrize("way_in", ["entrance", "roads", "both", "neither"])
def test_roads_are_the_same_whether_the_whole_window_is_searched_or_not(way_in, seed):
    grid = terrain.from_function(hills, -5.0, 35.0, half_km=3.0, res=30.0, source="invented")
    rng = np.random.default_rng(seed)
    spots = [tuple(p) for p in np.column_stack([np.linspace(-1500, 1500, 9), 420.0 * np.sin(np.arange(9))]) + rng.uniform(-300, 300, (9, 2))]
    names = [f"T{i + 1:02d}" for i in range(9)]
    X, Y = grid.mesh()
    kw = {"cell_m": 80.0, "closed": np.hypot(X - 300.0, Y + 200.0) < 260.0, "stream_km2": 0.6}
    if way_in in ("roads", "both"):
        kw["roads"] = np.array([[-2600.0, -900.0, -900.0, -1100.0], [-900.0, -1100.0, 2500.0, -700.0]])
    start = (-2300.0, 400.0) if way_in in ("entrance", "both") else None
    g = roads.Ground(grid, spots + ([start] if start else []), roads.Limits(), **kw)
    short, _ = roads.routes(g, spots, names, start=start)
    long, _ = roads.routes(g, spots, names, start=start, net=Whole(g))
    assert sum(r.line is not None for r in long) >= 5
    for a, b in zip(short, long):
        assert (a.name, a.joins, a.effort, a.turn_deg) == (b.name, b.joins, b.effort, b.turn_deg) or (np.isnan(a.effort) and np.isnan(b.effort) and a.joins == b.joins)
        assert (a.line is None) == (b.line is None)
        if a.line is not None:
            assert np.array_equal(a.line.x, b.line.x) and np.array_equal(a.line.y, b.line.y)


def test_a_turbine_no_road_can_reach_is_still_found_out():
    """A target behind closed ground: the search has to go through the whole window before it may say so."""
    grid = terrain.from_function(lambda x, y: 0.0 * x + 100.0, -5.0, 35.0, half_km=2.4, res=30.0, source="invented")
    X, Y = grid.mesh()
    r = np.hypot(X - 900.0, Y)
    g = roads.Ground(grid, [(-900.0, 0.0), (900.0, 0.0), (-300.0, 600.0)], roads.Limits(), closed=(r > 200.0) & (r < 420.0), cell_m=60.0)
    done, _ = roads.routes(g, [(900.0, 0.0), (-300.0, 600.0)], ["shut in", "free"], start=(-900.0, 0.0))
    assert done[0].line is None and done[0].why == "no route" and done[1].line is not None


@pytest.mark.parametrize("ground", [lambda x, y: 0.12 * x + 0.05 * y, lambda x, y: 0.004 * x * np.abs(y) / 10.0, lambda x, y: 0.02 * x + 30.0 * (np.hypot(x - 50.0, y - 22.0) < 3.5),
                                    lambda x, y: 0.45 * x])
@pytest.mark.parametrize("cell", [1.0, 4.0])
def test_a_pad_is_the_same_on_the_cells_beside_it_and_on_all_of_them(monkeypatch, ground, cell):
    """The third ground has a rock 30 m high six metres from the pad: it stands above the cut slope and is not joined to it, so it stays. On the
    last one a slope never meets the ground, and only the whole window tells."""
    pad, soil = ew.Pad(68.0, 25.0, 30.0), ew.Soil()
    ew._shape.cache_clear()                                                  # noqa: SLF001
    near = ew.pad_works(ground, pad, soil, cell=cell)
    monkeypatch.setattr(ew, "NEAR_M", 1e9)
    monkeypatch.setattr(ew, "_joined", _joined_by_counting)
    ew._shape.cache_clear()                                                  # noqa: SLF001
    whole = ew.pad_works(ground, pad, soil, cell=cell)
    ew._shape.cache_clear()                                                  # noqa: SLF001
    for a, b in zip(near["all"], whole["all"]):
        assert a["level"] == b["level"] and a["cut_off"] == b["cut_off"]
        assert [a[k] for k in ("cut", "fill", "area_m2")] == pytest.approx([b[k] for k in ("cut", "fill", "area_m2")], rel=1e-9)
    assert near["turn"] == whole["turn"]


def _joined_by_counting(m, part):
    from scipy.ndimage import label
    lab, n = label(m | part["inside"])
    return m & (lab == lab[part["inside"]][0]) if n > 1 else m


def test_the_solver_asked_directly_gives_the_level_line_that_scipy_gives(monkeypatch):
    rng, asked = np.random.default_rng(5), []
    direct = profile._least                                                  # noqa: SLF001
    monkeypatch.setattr(profile, "_least", lambda *a: (asked.append(a), direct(*a))[1])
    for n in (3, 25, 80):
        s = np.arange(n) * 10.0
        z = 6.0 * np.sin(s / 90.0) + rng.normal(0.0, 0.8, n)
        profile.grade_line(s, z, 0.08, cut_weight=0.4, start=float(z[0]) + 0.5)
    for a in asked:
        assert np.array_equal(direct(*a), direct(*a, direct=False))
    c, A, low, high, lo, hi = asked[1]
    assert direct(c, A, low + 5.0 * (high > low), high, lo, hi) is None is direct(c, A, low + 5.0 * (high > low), high, lo, hi, direct=False)      # no line can rise that fast everywhere


@pytest.mark.parametrize("step", [1, 5])
def test_only_minutes_with_the_sun_near_the_rotor_are_looked_at_and_none_is_missed(step):
    t = flicker.year_times(2025, step)
    up, az = solar.position(t, 9.6, 42.7)
    sun = solar.unit_vector(up[up >= 3.0], az[up >= 3.0])
    blocks, rng, hits, seen = flicker._Steps(sun), np.random.default_rng(2), 0, 0      # noqa: SLF001
    for _ in range(60):
        v = np.array([*rng.uniform(-1600, 1600, 2), rng.uniform(20, 160)])
        d = float(np.linalg.norm(v))
        if d <= 90.0:
            continue
        got = blocks.behind(v / d, 81.5 / d)
        assert np.array_equal(got, np.flatnonzero(sun @ (v / d) >= np.sqrt(1.0 - (81.5 / d) ** 2)))
        hits, seen = hits + len(got), seen + 1
    assert seen > 50 and hits > 100
