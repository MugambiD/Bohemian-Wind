"""The yearly cash flow: against closed forms, the formula of energy/cost.py, the worked examples NREL printed in 1995,
the table of its 2024 cost review, its finance model SAM, and the package numpy-financial.
Run: python -m pytest tests/test_cash_flow.py -q"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.economics import cashflow as cf  # noqa: E402
from bohemian_wind.economics import costs  # noqa: E402
from bohemian_wind.economics.cashflow import Case, CashflowError, Finance  # noqa: E402
from bohemian_wind.economics.costs import Item, Table  # noqa: E402
from bohemian_wind.energy import cost  # noqa: E402

quiet = lambda m: None  # noqa: E731


def plain(capital=1000.0, yearly=0.0, *more) -> costs.Bill:
    return costs.price(Table([Item("turbines", "capital", capital), Item("om_fixed", "yearly", yearly), *more]), {})


def go(bill, case) -> tuple:
    f = cf.flows(bill, case)
    return f, cf.measures(f, case)


# ---------- closed forms ----------

def test_level_flows_against_the_annuity_formula():
    """1,000 repaid by 162.7454 a year for ten years earns 10 %."""
    f, m = go(plain(1000, 20), Case(10.0, life=10, rate_pct=10, tariff=(162.7454 + 20) / 10))
    assert m["npv"] == pytest.approx(0, abs=1e-3) and cf.irr(f.net)["irr_pct"] == pytest.approx(10.0, abs=1e-5)
    assert m["cost_of_energy"] == pytest.approx(18.27454, abs=1e-5) and m["break_even_tariff"] == pytest.approx(m["cost_of_energy"])
    assert cf.payback(f.year, f.net)["years"] == pytest.approx(1000 / 162.7454) and cf.payback(f.year, f.net, f.discount)["years"] == pytest.approx(10.0, abs=1e-3)


def test_ageing_against_the_sum_of_a_growing_annuity():
    """Energy falling by d a year: the present energy is E (1 - q^n) / (1 + r - (1 - d)), q = (1 - d) / (1 + r)."""
    r, d, n = 0.08, 0.016, 25
    q = (1 - d) / (1 + r)
    _, m = go(plain(1000, 0), Case(10.0, life=n, rate_pct=8, ageing_pct=1.6))
    assert m["cost_of_energy"] == pytest.approx(1000 / (10.0 * (1 - q ** n) / (r + d)), rel=1e-12)


def test_the_same_answer_as_cost_py_when_only_its_inputs_are_given():
    x, y = [0.0, 700.0, 1500.0, 2100.0], [0.0, 300.0, -200.0, 900.0]
    for years, rate in ((25, 8.0), (20, 11.5), (30, 0.0)):
        c = cost.Costs(1_400_000, 40_000, 350, years, rate)
        old = cost.of_layout(c, 18.0, x, y, 60_000.0)
        t = costs.from_settings(c, cost.tree_length(x, y))
        _, m = go(costs.price(t, costs.basics(18.0, 4, 150)), Case(60_000.0, life=years, rate_pct=rate))
        assert m["cost_of_energy"] == pytest.approx(old["cost_of_energy_per_mwh"], rel=1e-12)
        assert m["pv_capital"] == pytest.approx(old["capex"], rel=1e-12)


def test_every_kind_of_money_by_hand():
    """Three years at 10 %, by hand. Capital 100 (30 and 70), 10 before construction, energy 10, 9, 8.1 and 80 % in the first."""
    b = plain(100, 5, Item("development", "capital", 10, years="-2"), Item("om_variable", "yearly", 1, "MWh"), Item("community", "yearly", 10, "% of revenue"),
              Item("replacements", "replacement", 20, years="2"), Item("decommissioning", "end", 8), Item("residual", "end", 3))
    f, m = go(b, Case(10, life=3, rate_pct=10, tariff=12, tariff_years=2, after=6, ageing_pct=10, first_years=(0.8,), curtailment_pct=50, build=(0.3, 0.7)))
    assert f.year.tolist() == [-2, -1, 0, 1, 2, 3] and f.energy.tolist() == pytest.approx([0, 0, 0, 4.0, 4.5, 4.05])
    assert f.capital.tolist() == pytest.approx([10, 30, 70, 0, 0, 0]) and f.revenue.tolist() == pytest.approx([0, 0, 0, 48, 54, 24.3])
    net = [-10, -30, -70, 48 * 0.9 - 5 - 4, 54 * 0.9 - 5 - 4.5 - 20, 24.3 * 0.9 - 5 - 4.05 - 8 + 3]
    assert f.net.tolist() == pytest.approx(net)
    assert m["npv"] == pytest.approx(sum(v * 1.1 ** -t for t, v in zip(f.year, net)))
    out = 10 * 1.21 + 30 * 1.1 + 70 + 9 / 1.1 + 29.5 / 1.21 + 14.05 / 1.331
    assert m["cost_of_energy"] == pytest.approx(out / (0.9 * (4 / 1.1 + 4.5 / 1.21 + 4.05 / 1.331)))
    assert m["break_even_tariff"] == pytest.approx((out - 0.9 * 24.3 / 1.331) / (0.9 * (4 / 1.1 + 4.5 / 1.21)))
    assert sum(v for _, v in cf.split(f)) == pytest.approx(m["cost_of_energy"], rel=1e-12)
    # the tariff that breaks even does break even
    _, again = go(b, Case(10, life=3, rate_pct=10, tariff=m["break_even_tariff"], tariff_years=2, after=6, ageing_pct=10, first_years=(0.8,), curtailment_pct=50, build=(0.3, 0.7)))
    assert again["npv"] == pytest.approx(0, abs=1e-9)


# ---------- real and nominal ----------

RICH = dict(life=20, ageing_pct=0.6, first_years=(0.8, 0.95), build=(0.4, 0.6), price_year=2026, start_year=2030, tariff=9.0, tariff_years=12, after=5.0)


def rich_bill():
    return plain(500, 12, Item("om_variable", "yearly", 0.4, "MWh"), Item("community", "yearly", 2, "% of revenue"), Item("replacements", "replacement", 40, years="8; 15"), Item("decommissioning", "end", 25), Item("residual", "end", 9))


def test_real_and_nominal_terms_give_the_same_project():
    real, inflation = 7.0, 4.0
    nominal = 100 * (1.07 * 1.04 - 1)
    for rise in (None, 0.0, 1.5):                                            # the tariff with inflation, fixed, and rising by itself
        fr, r = go(rich_bill(), Case(12.0, rate_pct=real, inflation_pct=inflation, tariff_rise_pct=rise, **RICH))
        fn, n = go(rich_bill(), Case(12.0, rate_pct=nominal, inflation_pct=inflation, terms="nominal", tariff_rise_pct=rise, **RICH))
        to_year_0 = 1.04 ** (2029 - 2026)                                     # nominal values stand in money of year 0
        assert n["npv"] == pytest.approx(r["npv"] * to_year_0, rel=1e-10) and n["cost_of_energy"] == pytest.approx(r["cost_of_energy"], rel=1e-12)
        assert n["cost_of_energy_level"] == pytest.approx(r["cost_of_energy_level"], rel=1e-12) and n["break_even_tariff"] == pytest.approx(r["break_even_tariff"], rel=1e-12)
        assert 1 + cf.irr(fn.net)["irr_pct"] / 100 == pytest.approx((1 + cf.irr(fr.net)["irr_pct"] / 100) * 1.04, rel=1e-9)
    same, fixed = (go(rich_bill(), Case(12.0, rate_pct=real, inflation_pct=inflation, tariff_rise_pct=x, **RICH))[1]["npv"] for x in (None, 0.0))
    assert fixed < same                                                      # a fixed tariff loses its value
    _, none = go(rich_bill(), Case(12.0, rate_pct=real, **RICH))
    assert none["npv"] == pytest.approx(same, rel=1e-12)                     # in real terms inflation alone changes nothing


# ---------- published examples ----------

NREL = dict(life=5, tariff=10, inflation_pct=3, first_years=(1, .95, .925, .9, .9))      # NREL/TP-462-5173, section 4


def test_the_worked_example_of_nrels_manual():
    """10,000 at the start, 1,300 a year of running cost and a price of 10, both rising 3 % a year, 1,000 units falling to
    900, 34 % tax, five years of declining write-off, 12 % with inflation. Printed: flows 7,274 6,558 6,223 6,087 6,259,
    present value 13,572 in both terms, return 61.2 %, modified return 32.9 %, life-cycle cost 15,091 before tax."""
    case = Case(1000, rate_pct=12, terms="nominal", **NREL)
    f, m = go(plain(10_000, 1300), case)
    assert m["pv_cost"] == pytest.approx(15_091, abs=0.5)
    x = cf.illustrate(f, case, Finance(34, cf.DECLINING, 5))
    assert x["after_tax"][1:] == pytest.approx([7274, 6558, 6223, 6087, 6259], abs=0.6)
    assert x["after_tax_npv"] == pytest.approx(13_572, abs=0.5) and x["after_tax_irr"]["irr_pct"] == pytest.approx(61.2, abs=0.05)
    assert cf.mirr(x["after_tax"], 12, 12) == pytest.approx(32.9, abs=0.1)
    real = Case(1000, rate_pct=100 * (1.12 / 1.03 - 1), **NREL)
    fr, _ = go(plain(10_000, 1300), real)
    assert real.rate_pct == pytest.approx(8.74, abs=0.005) and cf.illustrate(fr, real, Finance(34, cf.DECLINING, 5))["after_tax_npv"] == pytest.approx(13_572, abs=0.5)


def test_the_returns_and_paybacks_nrels_manual_prints():
    assert cf.irr([-10_000, 3000, 5000, 10_000])["irr_pct"] == pytest.approx(28.9, abs=0.05) and cf.irr([-10_000, 9000, 4000, 2000])["irr_pct"] == pytest.approx(31.8, abs=0.05)
    y = np.arange(26)
    saved = np.r_[-18_000, np.full(25, 3000.0)]
    assert cf.payback(y, saved)["years"] == 6.0 and cf.payback(y, saved, 1.0688 ** -y)["years"] == pytest.approx(8, abs=0.01)


@pytest.mark.parametrize("kind, capex, fcr, opex, mwh, printed", [
    ("land-based", 1968, 6.50, 43, 4104, 42), ("offshore, fixed", 5411, 6.76, 135, 4295, 117), ("offshore, floating", 7349, 6.76, 108, 3346, 181),
    ("residential", 8665, 6.68, 41, 2580, 240), ("commercial", 6800, 6.68, 41, 2846, 174), ("large distributed", 3362, 6.68, 41, 3326, 80)])
def test_the_table_of_nrels_cost_of_wind_energy_review(kind, capex, fcr, opex, mwh, printed):
    """The six projects of the 2024 edition (NREL publication 91775): capital per kW, fixed charge rate, running cost, energy
    per MW, and the cost of energy it prints to the dollar. The rate that gives the charge over 25 years is found first."""
    from scipy.optimize import brentq
    rate = brentq(lambda r: cost.Costs(1.0, years=25, discount_pct=r).recovery - fcr / 100, 0.01, 30)
    _, m = go(plain(capex * 1000, opex * 1000), Case(mwh, life=25, rate_pct=rate))
    assert m["cost_of_energy"] == pytest.approx((capex * fcr / 100 + opex) / mwh * 1000, rel=1e-9) and round(float(m["cost_of_energy"])) == printed


# ---------- independent programs ----------

SAM = {  # NREL-PySAM 8.0.0 (SAM's single-owner model), run on 23 December 2026 on the invented case below (tools/economics_check/against_sam.py); a loan of 60 % at 6 % over 14 years
    "before": {"npv": 53693781.79, "irr": 19.280180, "lcoe_cents": 5.9146116355, "lcoe_real_cents": 4.7494348766, "years": {1: 12554000.0, 2: 12584358.5, 15: 12914033.9967, 25: 13060531.3926}},
    "taxed": {"npv": 26573885.0, "irr": 14.6444, "years": {1: 9762800.0, 2: 9784050.95, 15: 10014823.7977, 25: 9142371.9748}},
    "with a loan": {"npv": 37800216.0, "irr": 24.3531, "payment": 4195811.451237718, "least_cover_before_tax": 2.9920314928, "years": {0: -26e6, 1: 6268988.5488, 2: 6256834.8926, 15: 10014823.7977, 25: 9142371.9748}}}


def sam_case():
    """45 MW, 158 GWh falling 0.5 % a year, 65 million; 30,000 a MW and 2 a MWh rising with 2.5 % inflation; 90 a MWh rising 1 %.
    SAM takes year-1 costs in money of year 1 and the capital in money of year 0."""
    bill = costs.price(Table([Item("turbines", "capital", 65e6 * 1.025), Item("om_fixed", "yearly", 30_000, "MW"), Item("om_variable", "yearly", 2, "MWh")]), costs.basics(45))
    c = Case(158_000, life=25, rate_pct=100 * (1.07 * 1.025 - 1), terms="nominal", inflation_pct=2.5, tariff=90, tariff_rise_pct=1, ageing_pct=0.5, price_year=2030, start_year=2030)
    return cf.flows(bill, c), c


def test_against_nrels_finance_model_year_by_year():
    f, c = sam_case()
    m, s = cf.measures(f, c), SAM["before"]
    assert m["npv"] == pytest.approx(s["npv"], abs=1)
    assert cf.irr(f.net)["irr_pct"] == pytest.approx(s["irr"], abs=1e-4)                    # SAM ends its own search near the sixth figure
    assert m["cost_of_energy_level"] / 10 == pytest.approx(s["lcoe_cents"], rel=1e-9) and m["cost_of_energy"] / 1.025 / 10 == pytest.approx(s["lcoe_real_cents"], rel=1e-9)
    taxed, loan = cf.illustrate(f, c, Finance(30, cf.STRAIGHT, 20)), cf.illustrate(f, c, Finance(30, cf.STRAIGHT, 20, 60, 6, 14))
    for got, key in ((f.net, "before"), (taxed["after_tax"], "taxed"), (loan["own_money"], "with a loan")):
        for y, v in SAM[key]["years"].items():
            assert got[y] == pytest.approx(v, abs=0.01), (key, y)
    assert taxed["after_tax_npv"] == pytest.approx(SAM["taxed"]["npv"], abs=1) and taxed["after_tax_irr"]["irr_pct"] == pytest.approx(SAM["taxed"]["irr"], abs=1e-4)
    assert loan["own_money_irr"]["irr_pct"] == pytest.approx(SAM["with a loan"]["irr"], abs=1e-4) and float(np.sum(loan["own_money"] * f.discount)) == pytest.approx(SAM["with a loan"]["npv"], abs=1)
    assert loan["service"][0] == pytest.approx(SAM["with a loan"]["payment"], abs=0.01) and loan["least_cover_before_tax"] == pytest.approx(SAM["with a loan"]["least_cover_before_tax"], abs=1e-6)


def test_against_numpy_financial_on_many_random_projects():
    npf = pytest.importorskip("numpy_financial")
    rng = np.random.default_rng(5)
    for _ in range(40):
        bill = plain(rng.uniform(500, 2000), rng.uniform(5, 40), Item("replacements", "replacement", rng.uniform(0, 100), years="9"), Item("decommissioning", "end", rng.uniform(0, 60)))
        c = Case(10.0, life=int(rng.integers(12, 35)), rate_pct=rng.uniform(1, 14), tariff=rng.uniform(15, 40), ageing_pct=rng.uniform(0, 1.6))
        f, m = go(bill, c)
        assert m["npv"] == pytest.approx(npf.npv(c.rate_pct / 100, f.net), rel=1e-9)
        got = cf.irr(f.net)["irr_pct"]
        if got is not None and got > 0:
            assert npf.npv(got / 100, f.net) == pytest.approx(0, abs=1e-6) and got == pytest.approx(100 * npf.irr(f.net), abs=1e-6)
        assert cf.mirr(f.net, 7, 5) == pytest.approx(100 * npf.mirr(f.net, 0.07, 0.05), rel=1e-9)
        x = cf.illustrate(f, c, Finance(25, cf.STRAIGHT, 10, 50, 6, 10))
        assert x["service"][:10] == pytest.approx(-npf.pmt(0.06, 10, x["loan"])) and x["interest"][:10] == pytest.approx(-npf.ipmt(0.06, np.arange(1, 11), 10, x["loan"]))


# ---------- returns that are none, or several ----------

def test_no_return_several_returns_and_one_that_means_nothing():
    assert cf.rates([-100, 230, -132]) == pytest.approx([10.0, 20.0])                 # (1.1 and 1.2 solve 100 x² - 230 x + 132 = 0)
    assert cf.rates([-100, 220.05, -121.055]) == pytest.approx([10.0, 10.05], abs=1e-6)   # closer together than the grid
    two = cf.irr([-100, 230, -132])
    assert two["irr_pct"] is None and "no single return" in two["why"]
    assert cf.irr([-100, 5, 5])["irr_pct"] < 0 and "less than it costs" in cf.irr([-100, 5, 5])["why"]
    for cash in ([-100, -5, -5], [100, 5, 5], [0, 0, 0], [-100, 150, -60]):               # the last has no rate at all: 100 x² - 150 x + 60 > 0
        assert cf.irr(cash)["irr_pct"] is None and not cf.irr(cash)["rates"], cash
    dear_end = cf.irr([-100] + [15] * 25 + [-60])                                         # taking it down costs money: a second rate below zero
    assert dear_end["irr_pct"] == pytest.approx(14.0, abs=1) and len(dear_end["rates"]) == 2 and dear_end["rates"][0] < 0 and "second rate" in dear_end["why"]


def test_a_payback_that_is_undone_or_never_comes():
    y = np.arange(5)
    p = cf.payback(y, [-10, 6, 6, -5, 6])
    assert p["years"] == pytest.approx(1 + 4 / 6) and p["below_again"]
    assert cf.payback(y, [-10, 1, 1, 1, 1]) == {"years": None, "below_again": False}


# ---------- tax and a loan ----------

def test_losses_are_carried_forward_and_the_loan_is_paid_off():
    c = Case(10.0, life=6, rate_pct=5, tariff=30)
    f, _ = go(plain(600, 100), c)                                                         # 200 a year after costs; 300 a year written off in years 1 and 2
    x = cf.illustrate(f, c, Finance(50, cf.STRAIGHT, 2))
    assert x["tax"].tolist() == pytest.approx([0, 0, 0, 100, 100, 100])                   # lost 100 + 100, used in year 3
    assert x["written_off"].tolist() == [300, 300, 0, 0, 0, 0]
    for method in (cf.STRAIGHT, cf.DECLINING):
        assert cf.written_off(1000, 7, method, 25).sum() == pytest.approx(1000) and cf.written_off(1000, 30, method, 20).sum() == pytest.approx(1000)
    build = Case(10.0, life=6, rate_pct=5, tariff=30, build=(0.5, 0.5))
    f, _ = go(plain(600, 100), build)
    x = cf.illustrate(f, build, Finance(0, loan_share_pct=50, loan_rate_pct=10, loan_years=5))
    assert x["loan"] == pytest.approx(150 * 1.1 + 150) and x["loan_left"] == pytest.approx(0, abs=1e-9)      # a year of interest is added
    assert x["service"].sum() - x["interest"].sum() == pytest.approx(x["loan"])


# ---------- refusals ----------

@pytest.mark.parametrize("bad, words", [
    ({"terms": "nominal"}, "need a yearly inflation"), ({"life": 12.5}, "whole number"), ({"build": (0.5, 0.4)}, "add up to 100"), ({"tariff": 5, "tariff_years": 10}, "after 10 of 25 years"),
    ({"tariff": 5, "schedule": {1: 5}}, "not both"), ({"schedule": {1: 5, 3: 6}, "after": 1}, "no price for year 2"), ({"start_year": 2030, "inflation_pct": 3}, "price year")])
def test_what_does_not_fit_is_refused(bad, words):
    with pytest.raises(CashflowError, match=words):
        Case(10.0, **bad).check()


def test_a_replacement_after_the_life_and_a_share_of_all_the_revenue_are_refused():
    with pytest.raises(CashflowError, match="after the 25 years"):
        go(plain(10, 1, Item("replacements", "replacement", 1, years="26")), Case(10.0))
    with pytest.raises(CashflowError, match="the whole of it"):
        go(plain(10, 1, Item("community", "yearly", 100, "% of revenue")), Case(10.0))


# ---------- the tool ----------

def test_the_tool_shows_every_year_and_keeps_tax_out_until_asked(tmp_path):
    rec = toolbox.run("cash_flow", example=True, out=tmp_path / "r", log=quiet)
    r, d = rec["result"], rec["result"]["data"]
    assert d["illustration"] is None and not any("Illustration" in t["title"] for t in r["tables"]) and d["terms"] == "real" and rec["inputs"]["illustrate"] == "no"
    rows = (tmp_path / "r" / "cash_flow.csv").read_text("utf-8").splitlines()
    assert len(rows) == 1 + 28 and sum(float(x.split(",")[11]) for x in rows[1:]) == pytest.approx(sum(d["net"]), abs=1)
    assert sum(v * 1.08 ** -y for v, y in zip(d["net"], d["years"])) == pytest.approx(d["npv"], rel=1e-9)
    assert "Grid connection" in " ".join(r["cautions"]) and "not be used for financing decisions" in " ".join(r["cautions"])
    asked = toolbox.run("cash_flow", {**rec["inputs"], "illustrate": "tax and a loan", "tax_pct": 30, "loan_share_pct": 60, "loan_rate_pct": 7, "loan_years": 14}, out=tmp_path / "r2", log=quiet)["result"]
    assert "not a financing model" in asked["data"]["illustration"]["words"] and asked["data"]["npv"] == d["npv"]
    with pytest.raises(toolbox.ToolError, match="give the loan's share"):
        toolbox.run("cash_flow", {**rec["inputs"], "illustrate": "tax and a loan", "tax_pct": 30}, out=tmp_path / "r3", log=quiet)
    text = json.dumps([r, asked]).lower()
    for w in ("bankable", "feasib", "investment", "score", "profitable", "worthwhile"):
        assert w not in text, w


def test_the_tool_agrees_with_the_older_one(tmp_path):
    """The break-even tariff of Cost of energy and break-even tariff, from a table with the same two costs."""
    f = tmp_path / "c.csv"
    f.write_text("item,amount,per,currency\nturbines,1400000,MW,USD\nsubstation,6000000,in all,USD\nom_fixed,40000,MW,USD\n", encoding="utf-8")
    new = toolbox.run("cash_flow", {"costs": str(f), "capacity_mw": 60, "energy_gwh": 200, "tariff_per_mwh": 80}, out=tmp_path / "a", log=quiet)["result"]["data"]
    old = toolbox.run("project_economics", example=True, out=tmp_path / "b", log=quiet)["result"]["data"]
    assert new["cost_of_energy"] == pytest.approx(old["cost_per_mwh"], rel=1e-12) and new["irr_pct"] == pytest.approx(old["return_at_tariff_pct"], abs=1e-6)


def test_a_table_of_tariffs_with_calendar_years(tmp_path):
    c = tmp_path / "c.csv"
    c.write_text("item,amount,per,currency,price_year\nturbines,1000,in all,USD,2026\n", encoding="utf-8")
    t = tmp_path / "t.csv"
    t.write_text("year,tariff\n2030,100\n2031,90\n2032,80\n", encoding="utf-8")
    a = {"costs": str(c), "energy_gwh": 0.01, "years": 4, "return_pct": 0, "tariff_table": str(t), "start_year": 2030, "after_per_mwh": 50}
    d = toolbox.run("cash_flow", a, out=tmp_path / "r", log=quiet)["result"]["data"]
    assert d["net"] == pytest.approx([-1000, 1000, 900, 800, 500])
    with pytest.raises(toolbox.ToolError, match="first year of operation"):
        toolbox.run("cash_flow", {**a, "start_year": None}, out=tmp_path / "r2", log=quiet)
