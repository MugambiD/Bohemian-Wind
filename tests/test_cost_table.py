"""The cost table: the user's own items, priced on quantities, against sums made by hand, and everything it must refuse.
Run: python -m pytest tests/test_cost_table.py -q"""
import json
import math
import re
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.economics import costs  # noqa: E402
from bohemian_wind.economics.costs import CostTableError, Item, Quantity, Table  # noqa: E402
from bohemian_wind.toolbox import econkit  # noqa: E402

quiet = lambda m: None  # noqa: E731
Q = {**costs.basics(40.0, 10, 100.0), "road": Quantity("road", 5000.0, "m"), "concrete": Quantity("concrete", 4000.0, "m3")}


def test_every_way_of_counting_against_a_sum_by_hand():
    t = Table([Item("turbines", "capital", 1_000_000, "MW"), Item("transport", "capital", 200_000, "turbine"), Item("foundations", "capital", 500, "m3 of concrete"),
               Item("roads", "capital", 300_000, "km of road"), Item("substation", "capital", 3_000_000, "in all"), Item("pads", "capital", 10, "m2 rotor"),
               Item("owners_costs", "capital", 5, "% of turbines"), Item("contingency", "capital", 10, "% of capital"),
               Item("om_fixed", "yearly", 30_000, "MW"), Item("om_variable", "yearly", 3, "MWh"), Item("insurance", "yearly", 0.5, "% of capital"), Item("community", "yearly", 2, "% of revenue"),
               Item("replacements", "replacement", 50_000, "turbine", years="10; 20"), Item("decommissioning", "end", 60_000, "turbine"), Item("residual", "end", 1, "% of capital")])
    b = costs.price(t, Q)
    by = {ln.item.key: ln.value for ln in b.lines}
    # 40 million, 2 million, 2 million (4,000 m3), 1.5 million (5,000 m are 5 km), 3 million, and ten circles of 100 m at 10 each
    rotor = 10 * math.pi * 100 ** 2 / 4 * 10
    plain = 40e6 + 2e6 + 2e6 + 1.5e6 + 3e6 + rotor
    assert by["turbines"] == 40e6 and by["transport"] == 2e6 and by["foundations"] == 2e6 and by["roads"] == pytest.approx(1.5e6) and by["pads"] == pytest.approx(rotor)
    assert by["owners_costs"] == pytest.approx(2e6) and by["contingency"] == pytest.approx(0.1 * plain)        # not of the other percentage
    capital = plain + 2e6 + 0.1 * plain
    assert b.capital == pytest.approx(capital) and b.phased == pytest.approx(capital) and not b.spent
    fixed, var, share = b.in_year(1)
    assert fixed == pytest.approx(30_000 * 40 + 0.005 * capital) and var == 3 and share == pytest.approx(0.02)
    assert b.replacements == {10: 500_000, 20: 500_000} and b.end == 600_000 and b.residual == pytest.approx(0.01 * capital)


def test_a_contract_that_ends_and_money_spent_before_construction():
    t = Table([Item("turbines", "capital", 100, "in all"), Item("development", "capital", 30, "in all", years="-3; -2; -1"),
               Item("om_fixed", "yearly", 10, "in all", years="1 to 5"), Item("om_fixed", "yearly", 14, "in all", years="6 on"), Item("Snow clearing", "yearly", 1, "in all", years="3")])
    b = costs.price(t, {})
    assert b.capital == 130 and b.phased == 100 and b.spent == {-3: 10, -2: 10, -1: 10}
    assert [b.in_year(y)[0] for y in (1, 3, 5, 6, 25)] == [10, 11, 10, 14, 14]


def test_what_is_missing_is_said_and_never_taken_as_zero():
    t = Table([Item("turbines", "capital", 1.0, "MW"), Item("grid_connection", "capital", None, "in all", costs.NOT, source="no answer yet"),
               Item("foundations", "capital", None, "turbine", costs.INSIDE, "in the turbine price"), Item("land_purchase", "capital", 0.0, "in all")])
    gone = dict(costs.missing(t))
    assert gone["Grid connection"] == "no answer yet" and gone["Decommissioning"] == "not in the table"
    assert "Foundations" not in gone and "Turbine supply" not in gone and "Land purchase" not in gone               # inside another; given; given as zero
    assert len(gone) == len(costs.STANDARD) - 3
    assert {n for n, _ in costs.missing(costs.empty())} == {v[1] for v in costs.STANDARD.values()}
    # a price on a quantity nobody gave is refused: not zero, and not left out
    with pytest.raises(CostTableError, match="quantity 'road' is not known"):
        costs.price(Table([Item("roads", "capital", 5, "km of road")]), {})
    with pytest.raises(CostTableError, match="priced in km"):
        costs.price(Table([Item("roads", "capital", 5, "km of road")]), {"road": Quantity("road", 3, "m3")})
    with pytest.raises(CostTableError, match="no capital item of that name"):
        costs.price(Table([Item("contingency", "capital", 5, "% of turbines")]), {})


def test_the_table_goes_out_and_comes_back_the_same(tmp_path):
    t = econkit.example_table()
    for write, name in ((costs.write_csv, "c.csv"), (costs.write_json, "c.json")):
        write(t, tmp_path / name)
        back = costs.read(tmp_path / name)
        assert back.items == t.items and (back.currency, back.price_year) == ("USD", 2026), name
    a, b = costs.price(t, {**Q, **{n: Quantity(n, 1, "km") for n in ("road", "cable", "line")}}), costs.price(costs.read(tmp_path / "c.csv"), {**Q, **{n: Quantity(n, 1, "km") for n in ("road", "cable", "line")}})
    assert a.capital == b.capital


def test_a_file_from_a_spreadsheet_in_another_country(tmp_path):
    f = tmp_path / "kosten.csv"
    f.write_bytes("item;amount;per;low;high;currency;price_year;source\nturbines;1.050.000;MW;-10%;+12,5%;eur;2026;Müller\ninsurance;0,35;% of capital;;;EUR;;\n".encode("cp1252"))
    t = costs.read(f)
    assert t.currency == "EUR" and t.price_year == 2026 and t.items[0].amount == 1_050_000 and t.items[0].source == "Müller"
    assert t.items[0].low == pytest.approx(945_000) and t.items[0].high == pytest.approx(1_181_250) and t.items[1].amount == 0.35


@pytest.mark.parametrize("text, comma, value", [("1400000", False, 1.4e6), ("1,400,000", False, 1.4e6), ("1 400 000", False, 1.4e6), ("1,400", False, 1400), ("0.35", False, 0.35), ("0,35", True, 0.35),
                                                ("0,500", True, 0.5), ("1.234,5", True, 1234.5), ("1,234.5", False, 1234.5), ("1.4000", True, 1.4), ("2e6", False, 2e6), ("", False, None)])
def test_numbers_as_people_write_them(text, comma, value):
    assert costs.number(text, "x", comma) == value


@pytest.mark.parametrize("text, comma", [("1.400", True), ("1,400", True), ("about 5", False), ("1,40,000", False), ("12 k", False), ("1.2.3", False), (float("nan"), False)])
def test_a_number_that_can_be_read_in_two_ways_is_refused(text, comma):
    with pytest.raises(CostTableError):
        costs.number(text, "x", comma)


@pytest.mark.parametrize("row, words", [
    ("turbines,,abc,MW,,,,USD", "not a number"), ("turbines,yearly,5,MW,,,,USD", "belongs to the group 'capital'"), ("Fence,,5,in all,,,,USD", "say its group"),
    ("turbines,,5,MW,6,8,,USD", "between the low"), ("turbines,,5,MW,4,,,USD", "both the low and the high"), ("turbines,,-5,MW,,,,USD", "below zero"),
    ("turbines,,5,per fortnight 3,,,,USD", "not understood"), ("turbines,,5,MWh,,,,USD", "only a yearly cost"), ("replacements,,5,MW,,,,USD", "in which years"),
    ("turbines,,5,MW,,,3,USD", "is a replacement"), ("om_fixed,,5,MW,,,05-Jan,USD", "turned a span into a date"), ("contingency,,5,% of contingency,,,,USD", "of itself"),
    ("decommissioning,,5,MW,,,25,USD", "last year of operation"), (",,5,MW,,,,USD", "no name")])
def test_a_row_that_is_wrong_is_refused_with_its_line(tmp_path, row, words):
    f = tmp_path / "c.csv"
    f.write_text("item,group,amount,per,low,high,years,currency\nland_rent,,1,in all,,,,USD\n" + row + "\n", encoding="utf-8")
    with pytest.raises(CostTableError, match=words) as e:
        costs.read(f)
    assert "line 3" in str(e.value)


def test_a_per_cent_of_an_item_of_the_users_own():
    t = Table([costs.make({"item": "Wind farm price", "group": "capital", "amount": 200}), costs.make({"item": "Import duty", "group": "capital", "amount": 5, "per": "% of Wind Farm Price"})])
    assert costs.price(t, {}).capital == 210
    with pytest.raises(CostTableError, match="of itself"):
        costs.make({"item": "Duty", "group": "capital", "amount": 5, "per": "% of duty"})


def test_the_line_named_is_the_line_in_the_file_and_a_comma_needs_quotes(tmp_path):
    f = tmp_path / "c.csv"
    f.write_text("# my costs\nitem,amount,per\n\nroads,1,in all\n\nturbines,many,MW\n", encoding="utf-8")
    with pytest.raises(CostTableError, match="line 6"):
        costs.read(f)
    f.write_text("item,amount,per\nturbines,1,400,000,MW\n", encoding="utf-8")
    with pytest.raises(CostTableError, match="line 2: it has more cells"):
        costs.read(f)


def test_currencies_and_price_years_are_never_mixed_and_amounts_need_the_right_basis(tmp_path):
    f = tmp_path / "c.csv"
    for body, words in (("turbines,5,,EUR,\nroads,5,,USD,", "converts no currencies"), ("turbines,5,,USD,2020\nroads,5,,USD,2026", "mixes prices of 2020 and 2026"),
                        ("turbines,5,not considered,USD,", "Take one of the two out"), ("turbines,,in another item,USD,", "say which one"), ("turbines,5,gut feeling,USD,", "is not one of")):
        f.write_text("item,amount,basis,currency,price_year\n" + body + "\n", encoding="utf-8")
        with pytest.raises(CostTableError, match=words):
            costs.read(f)
    (tmp_path / "x.csv").write_bytes(b"PK\x03\x04rest")
    with pytest.raises(CostTableError, match="spreadsheet file"):
        costs.read(tmp_path / "x.csv")


def test_quantities_are_added_up_converted_and_ranged(tmp_path):
    f = tmp_path / "bill.csv"
    f.write_text("item,quantity,unit,low,high\nAccess roads,2.5,km,,\nroad,500,m,400,900\nconcrete,300,m³,,\nWTG,12,no.,,\nculvert,,no,,\n", encoding="utf-8")
    by, notes = costs.read_quantities(f)
    q = by[""]
    assert q["road"].value == pytest.approx(3.0) and (q["road"].low, q["road"].high) == (pytest.approx(2.9), pytest.approx(3.4))
    assert q["concrete"].unit == "m3" and q["turbine"].value == 12 and "culvert" not in q and "left out" in notes[0]
    lengths = tmp_path / "lengths.csv"                                       # what the lengths tool writes
    lengths.write_text("part,from,to,straight_m,routed_m,longer_pct\nBetween turbines,T1,T2,1000,1200,20\nBetween turbines,T2,T3,800,900,12.5\nTo the connection point,T1,C,3000,3500,16.7\n", encoding="utf-8")
    q = costs.read_quantities(lengths)[0][""]
    assert q["road"].value == q["cable"].value == pytest.approx(2.1) and q["line"].value == pytest.approx(3.5)


def test_amounts_can_be_drawn_many_at_a_time():
    t = Table([Item("turbines", "capital", 10, "MW"), Item("contingency", "capital", 10, "% of capital")])
    b = costs.price(t, Q, {0: np.array([10.0, 20.0]), 1: np.array([10.0, 0.0])})
    assert b.capital == pytest.approx([440.0, 800.0])


# ---------- the tool ----------

def test_the_tool_prices_the_example_and_says_what_is_open(tmp_path):
    rec = toolbox.run("cost_table", example=True, out=tmp_path / "r", log=quiet)
    r, d = rec["result"], rec["result"]["data"]
    # by hand: 40.5 + 4.2 + 2.128 + 1.764 + 0.6 + 0.912 + 5.2 + 2.52 + 1.5 = 59.324 million, and 3 % and 7 % of it
    assert d["capital"] == pytest.approx(59.324e6 * 1.10) and "65,256,400 USD" in r["headline"] and "1,450,142 per MW" in r["headline"]
    assert d["missing"] == ["Grid connection", "Land purchase", "Grid charges"] and d["quoted_share"] == pytest.approx(40.5 / 65.2564)
    assert any("priced nowhere: steel" in c for c in r["cautions"]) and any("Grid connection" in c for c in r["cautions"])
    assert all((tmp_path / "r" / f["file"]).is_file() for f in r["files"] + r["images"]) and rec["label"] == "Experimental"
    again = toolbox.run("cost_table", {**rec["inputs"], "costs": str(tmp_path / "r" / "costs.csv")}, out=tmp_path / "r2", log=quiet)
    assert again["result"]["data"]["capital"] == d["capital"]
    text = json.dumps(r).lower()
    for w in ("bankable", "feasib", "investment", "score", "recommended"):
        assert w not in text, w


def test_no_table_gives_an_empty_one_and_no_price(tmp_path):
    r = toolbox.run("cost_table", {}, out=tmp_path / "r", log=quiet)["result"]
    t = costs.read(tmp_path / "r" / "costs_to_fill_in.csv")
    assert len(t.items) == len(costs.STANDARD) and not any(i.counted for i in t.items) and "no amounts" in r["headline"]
    with pytest.raises(toolbox.ToolError, match="number of turbines is not known"):
        a = econkit.example(tmp_path / "x")
        toolbox.run("cost_table", {"costs": a["costs"], "capacity_mw": 45}, out=tmp_path / "r3", log=quiet)


def test_a_quantity_in_two_files_is_refused(tmp_path):
    a = econkit.example(tmp_path / "x")
    more = tmp_path / "more.csv"
    more.write_text("item,quantity,unit\nroad,3,km\n", encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="Keep it in one of the two"):
        toolbox.run("cost_table", {**a, "collector": str(more)}, out=tmp_path / "r", log=quiet)


def test_the_program_holds_no_price():
    """No amount stands beside an item in the program: the only ones are in the example, and they say so."""
    assert all(len(v) == 3 and not re.search(r"\d", v[1]) for v in costs.STANDARD.values())
    assert all("invented" in i.source or not i.counted for i in econkit.example_table().items)
