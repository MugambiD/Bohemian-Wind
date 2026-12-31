"""What moves the result: the one-at-a-time table by hand, the draws against exact distributions, the break-even values put
back, and the P90 that is refused where the program refuses it.
Run: python -m pytest tests/test_economics_study.py -q"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.economics import cashflow as cf  # noqa: E402
from bohemian_wind.economics import costs  # noqa: E402
from bohemian_wind.economics import study as st  # noqa: E402
from bohemian_wind.economics.costs import Item, Quantity, Table  # noqa: E402
from bohemian_wind.energy import exceedance  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.toolbox import econkit  # noqa: E402

quiet = lambda m: None  # noqa: E731
FACTOR = 0.08 * 1.08 ** 25 / (1.08 ** 25 - 1)                    # 0.0936788, the capital recovery factor


def two_costs(shape="triangular", low=900.0, high=1200.0) -> Table:
    return Table([Item("turbines", "capital", 1000.0, "in all", low=low, high=high, shape=shape), Item("om_fixed", "yearly", 20.0, "in all", low=15.0, high=25.0, shape=shape)])


# ---------- one at a time, break-even ----------

def test_one_at_a_time_against_sums_by_hand():
    c = cf.Case(2.0, tariff=70.0)
    knobs = st.cost_knobs(two_costs(), {}) + st.read_ranges("energy_gwh -10% to +5%; return_pct 6 to 8.5", cf.Case(2000.0, tariff=70.0))
    assert [k.ref for k in knobs] == [("cost", 0), ("cost", 1), ("input", "energy_gwh"), ("input", "return_pct")] and [k.drawn for k in knobs] == [True, True, True, False]
    rows = {r["knob"].ref: r for r in st.tornado(two_costs(), {}, c, knobs[:2])}
    assert rows[("cost", 0)]["cost"] == pytest.approx([(900 * FACTOR + 20) / 2, (1200 * FACTOR + 20) / 2]) and rows[("cost", 1)]["cost"] == pytest.approx([(1000 * FACTOR + 15) / 2, (1000 * FACTOR + 25) / 2])
    assert rows[("cost", 0)]["npv"] == pytest.approx([(140 - 20) / FACTOR - 900, (140 - 20) / FACTOR - 1200])
    assert (knobs[2].low, knobs[2].high) == (pytest.approx(1.8), pytest.approx(2.1))
    first = st.tornado(two_costs(), {}, c, knobs[:2])[0]["knob"].ref
    assert first == ("cost", 0)                                                     # 300 of capital move more than 10 a year (107)


def test_every_break_even_value_brings_the_present_value_to_zero():
    t, q = econkit.example_table(), {**costs.basics(45, 10, 163), **{n: Quantity(n, v, u) for n, v, u in (("road", 8.4, "km"), ("cable", 9.6, "km"), ("line", 14.0, "km"), ("concrete", 5600.0, "m3"))}}
    c = cf.Case(158_000.0, tariff=60.0, tariff_years=15, after=45.0, ageing_pct=0.5, build=(0.3, 0.7))
    got = {b["label"]: b for b in st.break_even(t, q, c)}
    e, tariff, after = got["Energy, GWh a year"], got["Tariff per MWh"], got["Price after the tariff, per MWh"]
    for v in ({("input", "energy_gwh"): e["value"]}, {("input", "tariff_per_mwh"): tariff["value"]}, {("input", "after_per_mwh"): after["value"]},
              {("cost", 0): got["Turbine supply, USD per MW"]["value"]}, {("cost", 11): got["Contingency, % of capital"]["value"]}):
        assert abs(float(st.work_out(t, q, c, v)[1]["npv"])) < 1.0, v                # of some 65 million
    assert tariff["value"] == pytest.approx(float(st.work_out(t, q, c)[1]["break_even_tariff"]))
    simple = {b["label"]: b for b in st.break_even(two_costs(), {}, cf.Case(2.0, tariff=70.0))}
    assert simple["Capital cost, in all"]["value"] == pytest.approx(120 / FACTOR) and simple["Operation and maintenance, fixed, USD in all"]["value"] == pytest.approx(140 - 1000 * FACTOR)
    poor = {b["label"]: b for b in st.break_even(two_costs(), {}, cf.Case(2.0, tariff=12.0))}
    assert poor["Operation and maintenance, fixed, USD in all"]["value"] is None          # even free operation does not repay it


def test_two_inputs_together():
    two = st.two_way(two_costs(), {}, cf.Case(2.0, tariff=70.0))
    assert two["cost"][2][2] == pytest.approx((1000 * FACTOR + 20) / 2) and two["cost"][4][0] == pytest.approx((1200 * FACTOR + 20) / 1.6)
    assert two["npv"][0][4] == pytest.approx((2.4 * 56 - 20) / FACTOR - 1000)


# ---------- the draws ----------

def test_the_shapes_against_their_exact_quantiles():
    from scipy.stats import triang, uniform
    p = np.array([0.01, 0.1, 0.35, 0.5, 0.9, 0.99])
    from scipy.special import ndtri
    z = ndtri(p)
    assert st.shaped(z, 2, 3, 7, "triangular") == pytest.approx(triang.ppf(p, 0.2, 2, 5)) and st.shaped(z, 2, 3, 7, "uniform") == pytest.approx(uniform.ppf(p, 2, 5))
    got = st.shaped(z, 2, 3, 7, "normal")                                            # one in ten below 2, the middle 3, one in ten above 7
    assert got[1] == pytest.approx(2) and got[3] == pytest.approx(3) and got[4] == pytest.approx(7) and st.shaped(-9, 0.5, 1, 1.5, "normal") == 0
    assert st.shaped(z, 3, 3, 7, "triangular") == pytest.approx(triang.ppf(p, 0, 3, 4)) and st.shaped(z, 2, 7, 7, "triangular") == pytest.approx(triang.ppf(p, 1, 2, 5))


@pytest.mark.parametrize("link", [0.0, 0.5, 1.0])
def test_the_spread_against_the_exact_normal_answer(link):
    """Two normal costs: the cost of energy is normal too, with the variance of a linked sum."""
    t, c = two_costs("normal", 850.0, 1150.0), cf.Case(2.0, tariff=70.0)
    m = st.monte_carlo(t, {}, c, st.cost_knobs(t, {}), seed=3, link=link)
    a, b = 150 / st.Z10 * FACTOR / 2, 5 / st.Z10 / 2
    s, mid = np.sqrt(a * a + b * b + 2 * link * a * b), (1000 * FACTOR + 20) / 2
    assert m["settled"] and m["cost"][0.5][0] == pytest.approx(mid, rel=0.005)
    for p, k in ((0.1, -1), (0.9, 1)):
        assert m["cost"][p][0] == pytest.approx(mid + k * st.Z10 * s, abs=4 * max(m["cost"][p][1], 0.002 * mid))
    assert m["cost_sample"].std() == pytest.approx(s, rel=0.03)
    assert m["npv_mean"] == pytest.approx(120 / FACTOR - 1000, abs=5)


def test_the_draws_settle_repeat_and_belong_to_their_input():
    t, c = two_costs(), cf.Case(2.0, tariff=70.0)
    k = st.cost_knobs(t, {})
    a, b, other = (st.monte_carlo(t, {}, c, k, seed=s) for s in (7, 7, 8))
    assert np.array_equal(a["cost_sample"], b["cost_sample"]) and not np.array_equal(a["cost_sample"], other["cost_sample"])
    assert a["cost"][0.9][0] == pytest.approx(other["cost"][0.9][0], rel=0.01)
    more = k + [st.Knob(("input", "energy_gwh"), "Energy", 0.002, 0.0017, 0.0023, "normal", True, "energy_gwh")]
    assert np.array_equal(st.draws(k, 500, 7)[("cost", 0)], st.draws(more, 500, 7)[("cost", 0)])      # another range does not change these
    assert np.array_equal(st.draws(k, 500, 7)[("cost", 0)], st.draws(k, 9000, 7)[("cost", 0)][:500])
    steps = [n for n, _, _ in st.monte_carlo(t, {}, c, more, seed=1)["steps"]]
    assert steps[0] == st.FIRST_DRAWS and all(y == 2 * x for x, y in zip(steps, steps[1:]))
    rough = st.monte_carlo(t, {}, c, more, seed=1, most=st.FIRST_DRAWS)
    assert rough["draws"] == st.FIRST_DRAWS and rough["settled"] == (rough["error_pct"] <= st.SETTLED_PCT)
    with pytest.raises(st.StudyError, match="Nothing has a range"):
        st.monte_carlo(t, {}, c, [])


def test_the_sampling_error_is_the_one_seen_over_many_runs():
    got = np.array([[st.quantile(np.random.default_rng(s).standard_normal(4000), p) for p in (0.1, 0.5, 0.9)] for s in range(200)])
    assert got[:, :, 1].mean(axis=0) == pytest.approx(got[:, :, 0].std(axis=0), rel=0.2)


def test_ranges_are_read_and_refused():
    c = cf.Case(150_000.0, tariff=60.0, ageing_pct=0.5)
    k = st.read_ranges("energy 140 to 160 uniform; tariff_per_mwh = -5%..+5%", c)
    assert k[0].shape == "uniform" and (k[1].low, k[1].high) == (pytest.approx(57), pytest.approx(63))
    for bad, words in (("windiness 1 to 2", "not understood"), ("energy 160 to 170", "must lie inside"), ("after_per_mwh 1 to 2", "no value of its own"), ("energy 140 to 160; energy_gwh 1 to 200", "two ranges")):
        with pytest.raises(st.StudyError, match=words):
            st.read_ranges(bad, c)


def test_a_quantity_with_a_range_moves_the_cost():
    t = Table([Item("foundations", "capital", 500, "m3 of concrete"), Item("om_fixed", "yearly", 1)])
    q = {"concrete": Quantity("concrete", 100.0, "m3", "", 80.0, 150.0), "steel": Quantity("steel", 5.0, "t", "", 4.0, 6.0)}
    k = st.cost_knobs(t, q)
    assert [x.ref for x in k] == [("quantity", "concrete")]                          # the steel is priced nowhere
    assert st.tornado(t, q, cf.Case(10.0), k)[0]["cost"] == pytest.approx([(40_000 * FACTOR + 1) / 10, (75_000 * FACTOR + 1) / 10])


# ---------- the P90 ----------

def layout(complex_terrain=False, measured=True) -> dict:
    u = {"p90_long_term": 80.0, "p90_10_year": 79.0, "p50": 100.0}
    return {"p50_gwh": 100.0, "capacity_mw": 40.0, "n_placed": 2, "turbine": {"rotor_m": 150.0}, "uncertainty": u if measured else None, "energy_per_speed": 1.5,
            "positions": [{"id": f"T{i}", "x": 800.0 * i, "y": 0.0, "complex_terrain": complex_terrain and i == 1, "sigma_energy_pct": 12} for i in range(2)]}


class Told(Project):
    """A project of its own with no wind in it, which says what the test wants about its layout and its mast."""

    @classmethod
    def at(cls, folder, lay: dict, measured: bool):
        p = cls.create(folder, "Told")
        p.lay, p.is_measured = lay, measured
        return p

    def result(self, step):
        return self.lay if step == "layout" else None

    def status(self, step, memo=None):
        return "done"

    def measured(self, clim=None):
        return self.is_measured


@pytest.fixture()
def table(tmp_path):
    f = tmp_path / "c.csv"
    f.write_text("item,amount,per,low,high,currency\nturbines,1000000,MW,900000,1200000,USD\nroads,100000,km of road,,,USD\nom_fixed,40000,MW,,,USD\n", encoding="utf-8")
    return str(f)


def of(monkeypatch, tmp_path, table, lay, measured=True, **more) -> dict:
    project = Told.at(tmp_path / "told", {**lay, "positions": [{**q, "lat": 0.0, "lon": 0.0} for q in lay["positions"]]}, measured)
    monkeypatch.setattr(econkit, "open_project", lambda folder: project)
    return toolbox.run("economics_study", {"costs": table, "project": str(tmp_path), "tariff_per_mwh": 60, **more}, out=tmp_path / "r", log=quiet)["result"]


def test_a_project_that_may_have_a_p90_gets_the_case_and_its_energy_is_drawn(monkeypatch, tmp_path, table):
    r = of(monkeypatch, tmp_path, table, layout())
    assert r["data"]["p90"]["gwh"] == pytest.approx(80.0) and r["data"]["energy_drawn"]
    cases = next(t for t in r["tables"] if t["title"] == "The energy as cases")
    assert [row[0] for row in cases["rows"]] == ["P50", "P90"] and cases["rows"][1][1] == "80.0"


@pytest.mark.parametrize("lay, measured, words", [(layout(complex_terrain=True), True, "needs an independent flow study"), (layout(measured=False), False, "wind not measured")])
def test_no_p90_over_complex_terrain_or_without_a_mast(monkeypatch, tmp_path, table, lay, measured, words):
    r = of(monkeypatch, tmp_path, table, lay, measured, p90_gwh=75, ranges="energy_gwh 70 to 120")       # typing one does not get round it
    assert r["data"]["p90"]["gwh"] is None and words in r["data"]["p90"]["words"] and not r["data"]["energy_drawn"]
    cases = next(t for t in r["tables"] if t["title"] == "The energy as cases")
    assert words in cases["rows"][1][1] and len(cases["rows"]) == 2 and any("not drawn" in c for c in r["cautions"])
    assert "75" not in json.dumps(cases) and "80.0" not in json.dumps(cases)
    if words.startswith("needs"):
        assert exceedance.INSTEAD == words


def test_without_a_project_the_two_answers_decide(tmp_path, table):
    a = {"costs": table, "capacity_mw": 40, "quantities": str(tmp_path / "q.csv"), "energy_gwh": 100, "p90_gwh": 85}
    (tmp_path / "q.csv").write_text("item,quantity,unit\nroad,2,km\n", encoding="utf-8")
    go = lambda **m: toolbox.run("economics_study", {**a, **m}, out=tmp_path / "r", log=quiet)["result"]["data"]      # noqa: E731
    assert go()["p90"]["gwh"] is None and not go()["energy_drawn"]
    assert go(wind_measured="yes", complex_terrain="yes")["p90"]["gwh"] is None and go(wind_measured="no", complex_terrain="no")["p90"]["gwh"] is None
    yes = go(wind_measured="yes", complex_terrain="no")
    assert yes["p90"]["gwh"] == 85 and yes["energy_drawn"] and yes["npv"] is None                # no tariff: no present value
    with pytest.raises(toolbox.ToolError, match="must be below"):
        go(wind_measured="yes", complex_terrain="no", p90_gwh=120)


# ---------- the tool ----------

def test_the_tool_says_what_it_shows_and_gives_no_verdict(tmp_path):
    rec = toolbox.run("economics_study", example=True, out=tmp_path / "r", log=quiet)
    r, d = rec["result"], rec["result"]["data"]
    s = d["spread"]
    assert s["settled"] and s["cost_of_energy"]["10"] < s["cost_of_energy"]["50"] < s["cost_of_energy"]["90"] and s["link"] == 0.5
    flow = toolbox.run("cash_flow", {k: v for k, v in rec["inputs"].items() if k in {p.key for p in toolbox.get("cash_flow").params}}, out=tmp_path / "f", log=quiet)["result"]["data"]
    assert flow["cost_of_energy"] == pytest.approx(d["cost_of_energy"]) and flow["npv"] == pytest.approx(d["npv"])                  # the two tools agree
    assert all((tmp_path / "r" / f["file"]).is_file() for f in r["files"] + r["images"]) and rec["label"] == "Experimental"
    assert any("Taken as exact" in c and "Land rent" in c for c in r["cautions"]) and any("not the chance that a project succeeds" in t.get("s", "") for t in r["tiles"])
    text = json.dumps(r).lower()
    for w in ("bankable", "feasib", "investment", "recommended", "profitable", "the best", "score"):
        assert w not in text, w


def test_a_table_without_any_range_is_told_so(tmp_path):
    f = tmp_path / "c.csv"
    f.write_text("item,amount,per\nturbines,1000,in all\n", encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="Nothing has a range"):
        toolbox.run("economics_study", {"costs": str(f), "energy_gwh": 1}, out=tmp_path / "r", log=quiet)
