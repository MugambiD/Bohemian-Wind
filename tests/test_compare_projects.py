"""Alternatives side by side: the table by hand, paired draws against exact answers, bills of quantities that carry a change of
layout into the cost, and what is refused.
Run: python -m pytest tests/test_compare_projects.py -q"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import layouts, toolbox  # noqa: E402
from bohemian_wind.economics import cashflow as cf  # noqa: E402
from bohemian_wind.economics import compare as cp  # noqa: E402
from bohemian_wind.economics import costs  # noqa: E402
from bohemian_wind.economics import study as st  # noqa: E402
from bohemian_wind.economics.costs import CostTableError, Item, Quantity, Table  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.toolbox import compare_projects, econkit  # noqa: E402

quiet = lambda m: None  # noqa: E731
FACTOR = 0.08 * 1.08 ** 25 / (1.08 ** 25 - 1)


def pair(table, energies=(10.0, 10.0), quantities=({}, {}), tariff=20.0, **more) -> list:
    out = []
    for name, e, q in zip(("A", "B"), energies, quantities):
        out.append(cp.make(name, table, q, cf.Case(e, tariff=tariff), (), **{k: v[name] if isinstance(v, dict) else v for k, v in more.items()}))
    return out


def energy(e, p90) -> st.Knob:
    return st.Knob(("input", "energy_gwh"), "Energy", e / 1000, p90 / 1000, (2 * e - p90) / 1000, "normal")


# ---------- side by side ----------

def test_the_table_against_sums_by_hand():
    t = Table([Item("turbines", "capital", 900, "in all", alternative="A"), Item("turbines", "capital", 700, "in all", alternative="B"), Item("roads", "capital", 50, "km of road"), Item("om_fixed", "yearly", 10)])
    alts = pair(t, (10.0, 9.0), ({"road": Quantity("road", 4, "km")}, {"road": Quantity("road", 2, "km")}))
    a, b = cp.side_by_side(alts)
    assert (a["capital"], b["capital"]) == (1100, 800) and a["cost_of_energy"] == pytest.approx((1100 * FACTOR + 10) / 10) and b["cost_of_energy"] == pytest.approx((800 * FACTOR + 10) / 9)
    assert a["npv"] == pytest.approx(190 / FACTOR - 1100) and b["npv"] == pytest.approx(170 / FACTOR - 800) and a["payback"] == pytest.approx(1100 / 190)
    assert a["items"] == {"Turbine supply": 900, "Roads": 200} and b["items"] == {"Turbine supply": 700, "Roads": 100}
    for bad in (alts[:1], alts * 4, [alts[0], alts[0]]):
        with pytest.raises(cp.CompareError):
            cp.side_by_side(bad)


def test_an_item_missing_for_one_is_said():
    t = Table([Item("turbines", "capital", 900), Item("grid_connection", "capital", 50, alternative="A"), Item("grid_connection", "capital", None, basis=costs.NOT, alternative="B")])
    said = cp.footing(cp.side_by_side(pair(t)))
    assert len(said) == 1 and said[0].startswith("Grid connection is not considered for B, and has an amount for A")


# ---------- paired draws ----------

def test_what_is_common_cancels():
    """One uncertain turbine price for both, and 10 more of substation for B: B is dearer in every draw, by the same sum.
    Drawn apart, the same difference drowns."""
    t = Table([Item("turbines", "capital", 1000, low=700, high=1500), Item("substation", "capital", 100, alternative="A"), Item("substation", "capital", 110, alternative="B")])
    d = cp.differences(pair(t), seed=2)
    v = d["against"][0]["npv_band"]
    assert v["low"] == pytest.approx(-10) and v["high"] == pytest.approx(-10) and v["words"] == cp.OUTSIDE and v["below"] == 1.0
    assert "in every draw: outside the spread" in cp.in_words(v, "it is worth less", "it is worth more")
    alone = cp.paired(pair(t), seed=2, apart=True)
    assert cp.judged(alone["npv"][1] - alone["npv"][0], 1000)["words"] == cp.INSIDE


def test_the_band_of_a_difference_against_the_exact_normal_answer():
    """Own turbine prices, normal, 1,000 (one in ten below 900) and 940 (below 880): their difference is normal."""
    t = Table([Item("turbines", "capital", 1000, low=900, high=1100, shape="normal", alternative="A"), Item("turbines", "capital", 940, low=880, high=1000, shape="normal", alternative="B"),
               Item("roads", "capital", 300, low=100, high=900)])
    for link in (0.0, 0.6):
        d = cp.differences(pair(t), seed=5, link=link)
        s = np.sqrt(100 ** 2 + 60 ** 2 - 2 * link * 100 * 60) / st.Z10
        v = d["against"][0]["npv_band"]                                             # 60 more for B, less 1.645 deviations
        assert (v["low"], v["high"]) == (pytest.approx(60 - 1.6449 * s, abs=0.03 * s * 1.6449 + 1), pytest.approx(60 + 1.6449 * s, abs=0.03 * s * 1.6449 + 1))
        from scipy.special import ndtr
        assert v["below"] == pytest.approx(ndtr(-60 / s), abs=0.02) and v["words"] == cp.INSIDE


def test_the_three_parts_of_the_energys_error():
    t = Table([Item("turbines", "capital", 1000)])
    k = {"A": energy(10.0, 8.7184484), "B": energy(9.0, 7.8466036)}                  # one deviation of 10 % each
    same = pair(t, (10.0, 9.0), energy=k, turbine=(4.5, 163), curve_pct=6.0, own_pct=2.0)
    assert same[0].energy_parts() == (pytest.approx(0.60, abs=1e-3), pytest.approx(0.36, abs=1e-3), pytest.approx(0.04, abs=1e-3))
    other = pair(t, (10.0, 9.0), energy=k, turbine={"A": (4.5, 163), "B": (4.5, 155)}, curve_pct=6.0, own_pct=2.0)
    for alts, common in ((same, 0.96), (other, 0.60)):
        m = cp.paired(alts, seed=1)
        spread = 20 / FACTOR * np.sqrt(1.0 + 0.81 - 2 * common * 0.9)                # of the difference of two linked normals, 1.0 and 0.9
        assert np.std(m["npv"][1] - m["npv"][0]) == pytest.approx(spread, rel=0.03)
    big = pair(t, energy=k, turbine=1, curve_pct=9.0, own_pct=9.0)[0].energy_parts()  # more than the whole: brought down together
    assert big == (0.0, pytest.approx(0.5), pytest.approx(0.5))
    d = cp.differences(pair(t, (10.0, 9.0), energy=k, turbine=(4.5, 163), curve_pct=6.0, own_pct=2.0), seed=1)["against"][0]
    assert d["npv_band"]["words"] == cp.OUTSIDE and d["npv_at"] == {cp.AS_SET: cp.OUTSIDE, cp.COMMON: cp.OUTSIDE, cp.OWN: cp.INSIDE}      # the words turn on it, and it is said


def test_the_same_figures_are_the_same_and_no_ranges_say_nothing():
    t = Table([Item("turbines", "capital", 1000, low=900, high=1200)])
    d = cp.differences(pair(t))
    assert d["against"][0]["cost_band"]["words"] == cp.SAME and "same figures" in cp.in_words(d["against"][0]["cost_band"], "a", "b")
    bare = cp.differences(pair(Table([Item("turbines", "capital", 1000)]), (10.0, 9.0)))
    assert bare["draws"] == 0 and "cost_band" not in bare["against"][0]


def test_a_row_can_belong_to_several():
    t = Table([Item("turbines", "capital", 1000, low=900, high=1200, alternative="A; B"), Item("turbines", "capital", 5, alternative="C")])
    alts = pair(t)
    assert [len(x.table.items) for x in alts] == [1, 1] and np.ptp(cp.paired(alts)["cost"][1] - cp.paired(alts)["cost"][0]) == 0


# ---------- a change of layout changes the cost ----------

BILL = """part,item,unit,quantity,rate,amount,currency
Roads,Formation and drainage,m,{road},100,{road_cost},USD
Roads,Topsoil stripped and kept,m³,900,,,USD
Foundations,"Concrete, placed",m³,{concrete},250,{concrete_cost},USD
Crossings,Stream crossing,each,2,20000,40000,USD
,Works,,,,{works},USD
,Contingency,%,20,,1,USD
"""


def bill(folder, name, road, concrete) -> str:
    f = folder / name
    f.write_text(BILL.format(road=road, road_cost=100 * road, concrete=concrete, concrete_cost=250 * concrete, works=0), encoding="utf-8")
    return name


def test_a_priced_bill_feeds_the_table(tmp_path):
    q, notes = costs.read_quantities(tmp_path / bill(tmp_path, "bill.csv", 5000, 4000))
    q = q[""]
    assert q["bill roads"].value == 500_000 and q["bill foundations"].value == 1_000_000 and q["concrete"].value == 4000 and q["concrete"].unit == "m3" and "contingency" not in q
    assert any("contingency is not" in n for n in notes) and any("without a rate" in n and "topsoil" in n for n in notes)
    t = Table([Item("roads", "capital", 1.0, "bill", low=0.8, high=1.5), Item("foundations", "capital", 1.1, "times the bill"), Item("Crossings", "capital", 1.0, "bill")])
    b = costs.price(t, q)
    assert [round(ln.value) for ln in b.lines] == [500_000, 1_100_000, 40_000]
    with pytest.raises(CostTableError, match="no bill with rates for 'crane pads'"):
        costs.price(Table([Item("pads", "capital", 1.0, "bill")]), q)
    with pytest.raises(CostTableError, match="converts no currencies"):
        costs.price(Table([Item("roads", "capital", 1.0, "bill")], "EUR"), q)


def test_two_layouts_with_their_own_files_cost_what_their_quantities_say(tmp_path):
    bill(tmp_path, "bill_a.csv", 9000, 4000)
    bill(tmp_path, "bill_b.csv", 6000, 4000)
    for n, m in (("a", 11000), ("b", 7000)):
        (tmp_path / f"lengths_{n}.csv").write_text(f"part,from,to,straight_m,routed_m,longer_pct\nRoad and cable,S,T1,1,{m},0\n", encoding="utf-8")
    (tmp_path / "alt.csv").write_text("alternative,item,quantity,unit,file\n,line,14,km,\nLayout A,energy,150,GWh,\nLayout A,,,,bill_a.csv\nLayout A,,,,lengths_a.csv\n"
                                      "Layout B,energy,146,GWh,\nLayout B,,,,bill_b.csv\nLayout B,,,,lengths_b.csv\n", encoding="utf-8")
    (tmp_path / "costs.csv").write_text("item,amount,per,low,high,currency\nturbines,40000000,in all,-5%,+10%,USD\nroads,1,bill,0.8,1.5,USD\nfoundations,1,bill,0.9,1.3,USD\ncollector,95000,km of cable,,,USD\n"
                                        "export_line,180000,km of line,,,USD\nom_fixed,1500000,in all,,,USD\n", encoding="utf-8")
    r = toolbox.run("compare_projects", {"costs": str(tmp_path / "costs.csv"), "quantities": str(tmp_path / "alt.csv"), "tariff_per_mwh": 50}, out=tmp_path / "r", log=quiet)["result"]
    a, b = r["data"]["alternatives"]
    # by hand: 40 + 0.9 (or 0.6) of road + 1.0 of concrete + 0.095 x 11 (or 7) of cable + 2.52 of line, in millions
    assert a["capital"] == pytest.approx(40e6 + 0.9e6 + 1.0e6 + 1.045e6 + 2.52e6) and b["capital"] == pytest.approx(40e6 + 0.6e6 + 1.0e6 + 0.665e6 + 2.52e6)
    assert a["cost_of_energy"] == pytest.approx((a["capital"] * FACTOR + 1.5e6) / 150_000)
    assert not r["data"]["energy_drawn"] and any("held at its value" in c for c in r["cautions"])
    with pytest.raises(toolbox.ToolError, match="was not found"):
        (tmp_path / "alt.csv").write_text("alternative,item,quantity,unit,file\nA,,,,none.csv\nB,energy,1,GWh,\n", encoding="utf-8")
        toolbox.run("compare_projects", {"costs": str(tmp_path / "costs.csv"), "quantities": str(tmp_path / "alt.csv")}, out=tmp_path / "r2", log=quiet)


# ---------- the layouts kept in a project ----------

class Told(Project):
    """A project of its own with no wind in it, which says what the test wants about its mast."""

    @classmethod
    def at(cls, folder, measured: bool):
        p = cls.create(folder, "Kept layouts")
        p.is_measured = measured
        return p

    def measured(self, clim=None):
        return self.is_measured


def keep(folder, name, gwh, step, withheld=None, p90=None):
    (folder / "layouts").mkdir(exist_ok=True)
    k = {"name": name, "saved": "2026-12-23", "program_version": "x", "figures": {"n_placed": 3, "capacity_mw": 13.5, "gross_gwh": gwh + 5, "wake_loss_pct": 3.0, "other_loss_pct": 8.0, "p50_gwh": gwh, "capacity_factor": 0.35}, "cost": None,
         "p90_10_year_gwh": p90, "exceedance_withheld": withheld, "screening": None, "basis": {"wind": 1, "turbine": {"name": "Generic", "rotor_m": 150.0}, "wake_model": "w", "losses": 1, "engine": "linear"},
         "positions": [{"id": f"T{i}", "lat": 0.0, "lon": 0.0, "x": step * i, "y": 0.0, "free_ws": 7, "gross_mwh": 1, "wake_loss_pct": 1, "p50_mwh": 1} for i in range(3)]}
    (folder / "layouts" / f"{layouts._slug(name)}.json").write_text(json.dumps(k), encoding="utf-8")        # noqa: SLF001


@pytest.mark.parametrize("withheld, p90s, words", [(None, (38.0, 36.0), None), ("complex", (None, None), "needs an independent flow study"), (None, (None, None), "wind not measured")])
def test_the_layouts_of_a_project_and_the_p90_they_may_not_have(monkeypatch, tmp_path, withheld, p90s, words):
    keep(tmp_path, "First", 45.0, 1000.0, withheld, p90s[0])
    keep(tmp_path, "Second", 43.0, 600.0, withheld, p90s[1])
    project = Told.at(tmp_path, words != "wind not measured")
    monkeypatch.setattr(econkit, "open_project", lambda f: project)
    c = tmp_path / "c.csv"
    c.write_text("item,amount,per,low,high,currency\nturbines,1000000,MW,-5%,+10%,USD\nroads,300000,km of road,,,USD\nom_fixed,40000,MW,,,USD\n", encoding="utf-8")
    r = toolbox.run("compare_projects", {"costs": str(c), "project": str(tmp_path), "tariff_per_mwh": 60}, out=tmp_path / "r", log=quiet)["result"]
    a, b = r["data"]["alternatives"]
    assert (a["name"], b["name"]) == ("First", "Second") and a["capital"] - b["capital"] == pytest.approx(0.8 * 300_000) and a["energy_gwh"] == 45.0      # 2 km of road, or 1.2
    assert r["data"]["energy_drawn"] is (words is None) and any("straight tree" in c_ for c_ in r["cautions"])
    if words:
        assert any(words in c_ for c_ in r["cautions"])
    with pytest.raises(toolbox.ToolError, match="No layout is kept under the name 'Third'"):
        toolbox.run("compare_projects", {"costs": str(c), "project": str(tmp_path), "names": "First; Third"}, out=tmp_path / "r2", log=quiet)


# ---------- the tool ----------

def test_the_tool_keeps_the_order_and_ranks_nothing(tmp_path):
    rec = toolbox.run("compare_projects", example=True, out=tmp_path / "r", log=quiet)
    r, d = rec["result"], rec["result"]["data"]
    assert [x["name"] for x in d["alternatives"]] == list(compare_projects.EXAMPLE) and d["energy_drawn"] and d["settled"] and rec["label"] == "Experimental"
    assert "Nothing is ranked" in r["tables"][0]["note"] and len(d["against_first"]) == 2
    assert all((tmp_path / "r" / f["file"]).is_file() for f in r["files"] + r["images"])
    text = json.dumps(r).lower()
    for w in ("best", "winner", "bankable", "feasib", "investment", "recommended", "score", "profitable", "cheapest"):
        assert w not in text, w
    # an alternative by itself, through the cash flow tool, gives the same figures
    one = tmp_path / "one.csv"
    t = compare_projects.example_costs()
    costs.write_csv(Table([costs.replace(i, alternative="") for i in t.items if i.belongs("Turbine Y")], "USD", 2026), one)
    q = tmp_path / "q.csv"
    q.write_text("item,quantity,unit\nline,14,km\nroad,11.8,km\ncable,13,km\nconcrete,5900,m3\n", encoding="utf-8")
    alone = toolbox.run("cash_flow", {"costs": str(one), "quantities": str(q), "capacity_mw": 45, "turbines": 10, "energy_gwh": 151, "tariff_per_mwh": 60, "ageing_pct": 0.5}, out=tmp_path / "a", log=quiet)["result"]["data"]
    assert alone["cost_of_energy"] == pytest.approx(d["alternatives"][2]["cost_of_energy"], rel=1e-12) and alone["npv"] == pytest.approx(d["alternatives"][2]["npv"], rel=1e-9)


def test_what_does_not_fit_together_is_refused(tmp_path):
    a = compare_projects._example(tmp_path / "x")                                    # noqa: SLF001
    f = Path(a["quantities"])
    whole = f.read_text("utf-8")
    for change, words in ((("Turbine Y,energy,151.0,GWh,,\n", ""), "has no energy"), (("Turbine Y", "Turbine Z"), "names 'Turbine Y', which is not one of")):
        f.write_text(whole.replace(*change), encoding="utf-8")
        with pytest.raises(toolbox.ToolError, match=words):
            toolbox.run("compare_projects", a, out=tmp_path / "r", log=quiet)
    f.write_text("alternative,item,quantity,unit\nOnly one,energy,5,GWh\n", encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="Two to six"):
        toolbox.run("compare_projects", a, out=tmp_path / "r", log=quiet)
    with pytest.raises(toolbox.ToolError, match="takes one project at a time"):
        toolbox.run("cash_flow", {"costs": a["costs"], "energy_gwh": 5}, out=tmp_path / "r", log=quiet)
