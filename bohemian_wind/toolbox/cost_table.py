"""The cost table of a project: your own items, priced on its quantities, with what is missing.

The method is in economics/costs.py. Without a table, the tool writes an empty one to fill in: the program holds no price list.

[COMPLIANCE] The costs are the user's, and unchecked. Not a financial model for a lender, not for financing decisions.
"""
from __future__ import annotations

from pathlib import Path

from ..economics import costs
from ..definitions import setting
from . import Param, Tool, common, econkit, register
from .econkit import num

WORDS = {costs.QUOTE: "a quote", costs.ESTIMATE: "an estimate", costs.ASSUMED: "an assumption"}


def rows_of(bill: costs.Bill, group: str, energy_gwh=None) -> list:
    out = []
    for ln in bill.lines:
        i = ln.item
        if i.group != group:
            continue
        kind = costs.counted_by(i.per)[0]
        if kind == "revenue":
            value = f"{100 * ln.value:g} % of the revenue"
        elif kind == "mwh":
            value = f"{ln.value * energy_gwh * 1000:,.0f}" if energy_gwh else f"{ln.value:,.2f} per MWh"
        else:
            value = f"{ln.value:,.0f}"
        by = ln.source if kind in ("percent", "bill") else f"{energy_gwh * 1000:,.0f} MWh" if kind == "mwh" and energy_gwh else \
            f"{num(ln.quantity)} {ln.unit}{'s' if ln.unit == 'turbine' and ln.quantity != 1 else ''}" if kind == "quantity" else ""
        out.append([i.name, num(i.amount), "in all" if kind == "all" else i.per if kind in ("percent", "revenue") else "times the bill" if kind == "bill" else "per " + i.per, by, value,
                    f"{num(i.low)} to {num(i.high)}" if i.ranged else "none given", i.basis, i.years or "", " ".join(x for x in (i.source, i.date) if x) or "not said"])
    return out


HEAD = ["Item", "Amount", "Counted by", "Quantity", "Comes to", "Range", "Basis", "Years", "Source"]


def _picture(path: Path, bill: costs.Bill, cur: str) -> None:
    rows: dict = {}
    for ln in bill.lines:
        if ln.item.group == "capital":
            rows.setdefault(ln.item.label, {}).setdefault(ln.item.basis, 0.0)
            rows[ln.item.label][ln.item.basis] += float(ln.value) / 1e6
    names = sorted(rows, key=lambda n: sum(rows[n].values()))
    fig, ax = econkit.axes(size=(9, 1.4 + 0.32 * len(names)))
    for basis, colour in ((costs.QUOTE, econkit.BLUE), (costs.ESTIMATE, "#7fb0cc"), (costs.ASSUMED, econkit.ORANGE)):
        left = [sum(rows[n].get(b, 0.0) for b in (costs.QUOTE, costs.ESTIMATE, costs.ASSUMED)[:(costs.QUOTE, costs.ESTIMATE, costs.ASSUMED).index(basis)]) for n in names]
        ax.barh(names, [rows[n].get(basis, 0.0) for n in names], left=left, color=colour, height=0.62, label=f"rests on {WORDS[basis]}")
    ax.set_xlabel(f"Million {cur}")
    ax.set_title("The capital cost, item by item, and what it rests on", fontsize=10, loc="left")
    ax.legend(frameon=False, fontsize=8, loc="lower right")
    econkit.save(fig, path, [ax])


@econkit.guarded
def run(a: dict, out: Path, log) -> dict:
    if not a.get("costs"):
        costs.write_csv(costs.empty(str(a.get("currency") or "USD")), out / "costs_to_fill_in.csv")
        return {"headline": f"An empty cost table is written: {len(costs.STANDARD)} items, no amounts. Fill it in and give it back here.",
                "tables": [{"title": "The items", "head": ["Item", "Group", "Counted by, to start from"], "rows": [[label, costs.GROUP_NAMES[g], per] for g, label, per in costs.STANDARD.values()]},
                           {"title": "What to write in each column", "head": ["Column", "What it takes"], "rows": [
                               ["amount", "Your cost, digits only. Leave it empty when you do not consider the item"],
                               ["per", "in all; turbine; MW; m2 rotor; km of road; m3 of concrete; MWh; bill (times your priced bill of quantities); % of capital; % of turbines (any other item); % of revenue"],
                               ["years", "capital: 0 is the last year of construction, -1 the one before. replacement: 12; 20. yearly: 1 to 5, or 6 on"],
                               ["basis", ", ".join(costs.BASES)], ["low, high", "The range you believe in: amounts, or changes such as -10% and +25%"],
                               ["shape", "triangular (as when left empty), uniform, or normal (one time in ten below the low, one in ten above the high)"],
                               ["currency, price_year", "The same on every row"]]}],
                "notes": ["Several rows can have the same item: a service contract for years 1 to 10, and another cost for 11 on.",
                          "An item that is inside another (a price that holds the foundations as well) gets no amount, the basis 'in another item', and which one."],
                "files": [{"file": "costs_to_fill_in.csv", "what": "The empty table, for a spreadsheet"}], "data": {"items": list(costs.STANDARD)}, "models_used": []}
    r = econkit.inputs(a)
    t, cur = r.table, r.table.currency
    bill = costs.price(t, r.quantities)
    mw = r.quantities.get("MW")
    gone = costs.missing(t)
    cap = float(bill.capital)
    quoted = sum(float(ln.value) for ln in bill.lines if ln.item.group == "capital" and ln.item.basis == costs.QUOTE)
    ranged = sum(1 for i in t.items if i.ranged)
    counted = sum(1 for i in t.items if i.counted)
    fixed, var, _ = (float(v) for v in bill.in_year(1))
    yearly = fixed + (var * r.energy_gwh * 1000 if r.energy_gwh else 0.0)
    changes = any(f > 1 or last for f, last, _ in bill.yearly + bill.per_mwh + bill.share)
    head = f"The capital items you gave come to {econkit.money(cap, cur)}" + (f", {cap / mw.value:,.0f} per MW" if mw else "") + f". {len(gone)} item{'s are' if len(gone) != 1 else ' is'} not considered."
    tables = [{"title": f"{costs.GROUP_NAMES[g]}, {cur}" + (" a year" if g == "yearly" else ""), "head": HEAD, "rows": rows_of(bill, g, r.energy_gwh)} for g in costs.GROUPS if any(ln.item.group == g for ln in bill.lines)]
    used = costs.names_used(t)
    tables += [econkit.open_items(t),
               {"title": "The quantities", "head": ["Quantity", "Amount", "Unit", "From", "Priced"], "rows": [[q.name, num(q.value), q.unit, q.source, "yes" if n in used else "no price"] for n, q in r.quantities.items()]}]
    cautions = list(r.cautions)
    if gone:
        cautions.append("Not in the total: " + ", ".join(n for n, _ in gone[:8]) + (f" and {len(gone) - 8} more" if len(gone) > 8 else "") + ".")
    billed = {q.source for n, q in r.quantities.items() if n.startswith("bill ")}      # the single lines of a priced bill are inside its parts
    unpriced = [q.name for n, q in r.quantities.items() if n not in used and "layout" not in q.source and q.source != "as given" and (n.startswith("bill ") or q.source not in billed)]
    if unpriced:
        cautions.append(f"In your quantities and priced nowhere: {', '.join(unpriced)}.")
    zero = [i.name for i in t.items if i.amount == 0]
    if zero:
        cautions.append(f"Given as zero, and counted as such: {', '.join(zero)}.")
    if econkit.used_straight_tree(r, bill):
        cautions.append("Roads or cables are priced on the shortest straight tree between the turbines. Real routes are longer: give the routed lengths.")
    if cap > 0 and quoted < 0.5 * cap:
        cautions.append(f"{100 * quoted / cap:.0f} % of the capital rests on quotes. The rest is an estimate or an assumption.")
    common.write_csv(out / "costs_priced.csv", ["item", "group", "amount", "counted_by", "quantity", "comes_to", "range", "basis", "years", "source"],
                     [[x[0], g] + [str(v).replace(",", "") if k in (0, 2, 3) else v for k, v in enumerate(x[1:])] for g in costs.GROUPS for x in rows_of(bill, g, r.energy_gwh)])
    costs.write_csv(t, out / "costs.csv")
    costs.write_json(t, out / "costs.json")
    _picture(out / "capital.png", bill, cur)
    return {"headline": head,
            "tiles": [{"k": "Capital cost", "v": econkit.money(cap, cur), "s": f"{cap / mw.value:,.0f} {cur} per MW" if mw else "of the items given"},
                      {"k": "Yearly cost", "v": econkit.money(yearly, cur), "s": "in the first year: it changes later" if changes else "a year"},
                      {"k": "Rests on quotes", "v": f"{100 * quoted / cap:.0f} %" if cap else "nothing", "s": "of the capital cost"},
                      {"k": "Not considered", "v": str(len(gone)), "s": "items of the list, in no figure"}],
            "tables": tables, "cautions": cautions,
            "notes": r.notes + [f"{econkit.NOTICE} The program holds no price list and checks no price.",
                                f"{ranged} of the {counted} items with an amount have a range." + ("" if ranged == counted else " One without a range is taken as exact wherever a spread is worked out."),
                                "A per cent of the capital: for a capital item, of those given as amounts; for the others, of the whole."]
            + ([f"Prices of {t.price_year}."] if t.price_year else ["The table gives no price year: say in which year's money the amounts are."])
            + (["What is per MWh is in the yearly cost." if r.energy_gwh else "What is per MWh is not in the yearly cost: no energy was given."] if var else [])
            + (["What is a share of the revenue is in the cash flow, not here."] if bill.share else []),
            "images": [{"file": "capital.png", "alt": "The capital cost item by item, coloured by what it rests on"}],
            "files": [{"file": "costs_priced.csv", "what": "Every item with its quantity and what it comes to"}, {"file": "costs.csv", "what": "Your table, tidied: give it to the other economics tools"},
                      {"file": "costs.json", "what": "The same table as JSON"}],
            "data": {"capital": cap, "yearly_first_year": yearly, "yearly_fixed": fixed, "per_mwh": var, "quoted_share": quoted / cap if cap else None, "currency": cur, "price_year": t.price_year,
                     "missing": [n for n, _ in gone], "quantities": {n: {"value": q.value, "unit": q.unit, "source": q.source} for n, q in r.quantities.items()},
                     "lines": [{"item": ln.item.key, "description": ln.item.description, "group": ln.item.group, "value": float(ln.value), "basis": ln.item.basis} for ln in bill.lines]}, "models_used": []}


register(Tool(
    "cost_table", "Cost table", "Decide",
    "Your own costs item by item, priced on the turbines, the capacity, the lengths and the bill of quantities, with what each rests on and what is not considered.",
    [Param("costs", "Your cost table", "file", help="CSV or JSON. Leave it empty to get a table to fill in: every item, no amounts.")] + econkit.SIZE + econkit.FILES
    + [setting("currency", label="Currency of the empty table", advanced=True, help="A filled table carries its own currency.")],
    run, gives="What each item comes to, the capital cost, the yearly cost, what the figures rest on, and every item nobody has priced.", label="Experimental", example=econkit.example))
