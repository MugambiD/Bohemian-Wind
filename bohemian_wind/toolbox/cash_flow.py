"""The yearly cash flow of a project from its cost table: cost of energy, present value, return and payback.

The method is in economics/cashflow.py. Before tax and debt; an illustration of their effect only when it is asked for.

[COMPLIANCE] A developer's comparison of options from the user's own figures. Not a financial model for a lender, and not
for financing decisions.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..economics import cashflow as cf
from ..economics import costs
from . import Param, Tool, ToolError, common, econkit, register

ILLUSTRATIONS = ("no", "tax", "tax and a loan")


def _picture(path: Path, f: cf.Flow, cur: str) -> None:
    fig, ax = econkit.axes()
    up, down = f.revenue / 1e6, -(f.cost + f.shared) / 1e6
    if up.any():
        ax.bar(f.year, up, color=econkit.BLUE, width=0.7, label="income")
    ax.bar(f.year, down, color=econkit.ORANGE, width=0.7, label="costs")
    if up.any():
        ax.plot(f.year, np.cumsum(f.net) / 1e6, color="#333333", lw=1.8, marker="o", ms=2.5, label="sum so far")
    ax.axhline(0, color="#333333", lw=0.8)
    ax.set_xlabel("Year (0 is the last year of construction)")
    ax.set_ylabel(f"Million {cur}")
    ax.set_title("What comes in and what goes out, year by year", fontsize=10, loc="left")
    ax.legend(frameon=False, fontsize=8, ncols=3)
    econkit.save(fig, path, [ax])


def _example(folder: Path) -> dict:
    return {**econkit.example(folder), "tariff_per_mwh": 60.0, "ageing_pct": 0.5, "build_pct": "30, 70", "first_years_pct": "90, 97"}


def years_words(v) -> str:
    return "not reached" if v is None else f"{v:.1f} years"


@econkit.guarded
def run(a: dict, out: Path, log) -> dict:
    r = econkit.inputs(a)
    cur = r.table.currency
    c = econkit.case(a, r)
    f = cf.flows(costs.price(r.table, r.quantities), c)
    m = cf.measures(f, c)
    unit, notes = econkit.case_words(c, cur)
    coe, level, npv, even = float(m["cost_of_energy"]), float(m["cost_of_energy_level"]), None if m["npv"] is None else float(m["npv"]), m["break_even_tariff"]
    per = lambda v: f"{v:,.1f} {cur}"      # noqa: E731
    asked = f"{c.rate_pct:g} % a year {econkit.TERMS[c.terms]}"
    head = f"Over {c.life} years each MWh has to earn {per(coe)} for a return of {asked}."
    tiles = [{"k": "Cost of energy", "v": f"{per(coe)} per MWh", "s": f"at a return of {asked}"}, {"k": "Capital cost", "v": econkit.money(costs.price(r.table, r.quantities).capital, cur), "s": "of the items given"}]
    back, soon, ret, mod = None, None, None, None
    rows = []
    if c.paid:
        ret = cf.irr(f.net)
        back, soon = cf.payback(f.year, f.net), cf.payback(f.year, f.net, f.discount)
        says = f"{ret['irr_pct']:.1f} % a year" if ret["irr_pct"] is not None else "no single return"
        head += (f" At your {'tariff' if c.tariff is None else 'tariff of ' + per(float(c.tariff))} the present value is {econkit.money(npv, cur)}, and " +
                 (f"the return is {ret['irr_pct']:.1f} % a year." if ret["irr_pct"] is not None else "there is no single return."))
        tiles += [{"k": "Present value", "v": econkit.money(npv, cur), "s": f"at a return of {asked}"}, {"k": "Return", "v": says, "s": f"{econkit.TERMS[c.terms]}, before tax and debt"},
                  {"k": "Payback", "v": years_words(back["years"]), "s": f"of operation; {years_words(soon['years'])} at the return asked for"}]
        rows += [["Present value", econkit.money(npv, cur), f"at {asked}"], ["Return (IRR)", says, ret["why"] or f"{econkit.TERMS[c.terms]}, before tax and debt"]]
        if a.get("reinvest_pct") is not None:
            mod = cf.mirr(f.net, float(a["finance_pct"]) if a.get("finance_pct") is not None else c.rate_pct, float(a["reinvest_pct"]))
            rows.append(["Modified return (MIRR)", "none" if mod is None else f"{mod:.1f} % a year", f"income put back to work at {float(a['reinvest_pct']):g} %, spending financed at {float(a['finance_pct']) if a.get('finance_pct') is not None else c.rate_pct:g} %"])
        rows += [["Payback, simple", years_words(back["years"]), "from the start of operation; no return on the money counted"], ["Payback, with the return asked for", years_words(soon["years"]), "from the start of operation"]]
        if even is not None:
            rows.append(["Tariff that breaks even", f"{per(float(even))} per MWh", ("paid for the whole life, " if c.contract == c.life else f"paid for {c.contract} of the {c.life} years, ") + ("with inflation" if c.tariff_rise_pct is None else f"rising {c.tariff_rise_pct:g} % a year") + ("" if c.contract == c.life else f"; {float(c.after):g} {cur} after it")])
        else:
            rows.append(["Table of tariffs that breaks even", f"{float(m['schedule_times']):.3f} times yours", "every tariff of the table multiplied by the same figure"])
    rows.insert(0, ["Cost of energy", f"{per(coe)} per MWh", "one price for the whole life, rising with inflation, that just earns the return"])
    if c.inflation_pct:
        rows.insert(1, ["The same, as a price that never rises", f"{per(level)} per MWh", "in money of the day"])
    parts = [[n, f"{v:,.2f}", f"{100 * v / coe:.1f} %"] for n, v in cf.split(f)]
    parts.append(["Cost of energy", f"{coe:,.2f}", "100 %"])
    cum = np.cumsum(f.net)
    cal = lambda y: f"{y} ({c.start_year - 1 + y})" if c.start_year else str(y)      # noqa: E731
    k = lambda v: f"{v / 1000:,.0f}"      # noqa: E731
    yearly = [[cal(int(y)), f"{f.energy[j] / 1000:,.1f}", k(f.revenue[j]), k(f.fixed[j] + f.variable[j] + f.shared[j]), k(f.capital[j]), k(f.replacement[j] + f.end[j] - f.residual[j]), k(f.net[j]), k(f.net[j] * f.discount[j]), k(cum[j])]
              for j, y in enumerate(f.year)]
    tables = [{"title": "The results", "head": ["Figure", "Value", "What it means"], "rows": rows}, {"title": f"What the cost of energy is made of, {cur} per MWh", "head": ["Part", "Per MWh", "Share"], "rows": parts},
              {"title": f"Year by year, thousand {unit}", "head": ["Year", "Energy, GWh", "Income", "Yearly costs", "Capital", "Replacements and end", "Net", "Net, worth in year 0", "Sum of the net"], "rows": yearly}]
    cautions = econkit.case_cautions(c, r)
    if back and back["below_again"]:
        cautions.append("After the payback the sum falls below zero again, when parts are replaced or the wind farm is taken down.")
    if ret and ret["why"] and ret["irr_pct"] is None:
        cautions.append(f"Return: {ret['why']}.")
    if c.after is not None and c.contract == c.life:
        cautions.append("The price after the tariff is not used: the tariff is paid for the whole life. Give the years it is paid.")
    ill = None
    if a["illustrate"] != "no":
        if not c.paid:
            raise ToolError("The effect of tax and a loan needs a tariff.")
        loan = a["illustrate"] == "tax and a loan"
        need = [n for k_, n in (("tax_pct", "the tax rate"),) + ((("loan_share_pct", "the loan's share of the capital"), ("loan_rate_pct", "the loan's interest"), ("loan_years", "the years of the loan")) if loan else ()) if a.get(k_) is None]
        if need:
            raise ToolError(f"For the illustration, give {', '.join(need)}. The program assumes none.")
        x = cf.Finance(float(a["tax_pct"]), a["writing_off"], int(a["writing_off_years"]), float(a["loan_share_pct"]) if loan else 0.0, float(a["loan_rate_pct"]) if loan else 0.0, int(a["loan_years"]) if loan else 1)
        ill = cf.illustrate(f, c, x)
        show = lambda q: f"{q['irr_pct']:.1f} %" if q["irr_pct"] is not None else "no single return"      # noqa: E731
        t = [["Present value", econkit.money(npv, cur), econkit.money(ill["after_tax_npv"], cur)], ["Return, a year", show(ret), show(ill["after_tax_irr"])]]
        t += [["Return on the owner's own money, a year", "", show(ill["own_money_irr"])], ["Cash after tax over the loan's yearly payment, lowest year", "", f"{ill['least_cover']:.2f}"], ["The same, mean", "", f"{ill['mean_cover']:.2f}"]] if loan else []
        tables.insert(1, {"title": "Illustration: the effect of tax" + (" and a loan" if loan else ""), "head": ["Figure", "Before tax and debt", "After"], "rows": t,
                          "note": cf.ILLUSTRATION + f" One tax of {x.tax_pct:g} %, the whole capital written off over {x.writing_off_years} years ({x.writing_off}), losses carried forward without limit."
                                  + (f" One loan of {x.loan_share_pct:g} % of the capital at {x.loan_rate_pct:g} % over {x.loan_years} years, paid back in equal yearly sums, with the interest of the construction years added to it." if loan else "")
                                  + " No tax holiday, reserve, fee, value-added or withholding tax."})
        cautions.insert(1, cf.ILLUSTRATION + " A lender or a tax adviser would set it up in another way.")
        short = int((ill["cover"] < 1).sum())
        if short:
            cautions.append(f"In {short} of the loan's {x.loan_years} years the cash after tax is less than the yearly payment.")
        if c.inflation_pct is None:
            cautions.append("No inflation was typed, so the loan's interest counts as one above inflation, and what is written off keeps its value. With inflation both would differ.")
    head_csv = ["year", "calendar_year", "energy_mwh", "income", "fixed_costs", "costs_per_mwh", "costs_by_revenue", "capital", "replacements", "end", "residual", "net", "discount_factor", "net_present", "sum_of_net"]
    body = [[int(y), c.start_year - 1 + int(y) if c.start_year else ""] + [round(float(v[j]), 6 if v is f.discount else 2) for v in (f.energy, f.revenue, f.fixed, f.variable, f.shared, f.capital, f.replacement, f.end, f.residual, f.net, f.discount, f.net * f.discount, cum)]
            for j, y in enumerate(f.year)]
    if ill:
        head_csv += ["illustration_after_tax", "illustration_own_money"]
        body = [row + [round(float(ill["after_tax"][j]), 2), round(float(ill["own_money"][j]), 2)] for j, row in enumerate(body)]
    common.write_csv(out / "cash_flow.csv", head_csv, body)
    _picture(out / "cash_flow.png", f, cur)
    tables.append(econkit.open_items(r.table))
    return {"headline": head, "tiles": tiles, "tables": tables, "cautions": cautions,
            "notes": notes + r.notes + [f"The energy is {r.energy_gwh:,.1f} GWh in a normal year ({r.energy_from}).",
                                        "Before tax and debt. Not in it: working capital, reserves, value-added tax and duties unless they are in your costs, and any item listed as not considered."],
            "images": [{"file": "cash_flow.png", "alt": "Income and costs of each year, with the running sum"}], "files": [{"file": "cash_flow.csv", "what": "Every year, every column, unrounded"}],
            "data": {"cost_of_energy": coe, "cost_of_energy_level": level if c.inflation_pct else None, "npv": npv, "irr_pct": ret["irr_pct"] if ret else None, "rates_pct": ret["rates"] if ret else None, "mirr_pct": mod,
                     "payback_years": back["years"] if back else None, "discounted_payback_years": soon["years"] if soon else None, "break_even_tariff": None if even is None else float(even), "terms": c.terms, "currency": cur,
                     "capital": float(f.capital.sum()), "energy_gwh": r.energy_gwh, "net": f.net.tolist(), "years": f.year.tolist(),
                     "illustration": None if ill is None else {"words": ill["words"], "after_tax_npv": ill["after_tax_npv"], "after_tax_irr_pct": ill["after_tax_irr"]["irr_pct"], "own_money_irr_pct": ill["own_money_irr"]["irr_pct"], "least_cover": ill["least_cover"], "mean_cover": ill["mean_cover"]},
                     "missing": [n for n, _ in costs.missing(r.table)]}, "models_used": ["economics:cash_flow"]}


register(Tool(
    "cash_flow", "Yearly cash flow", "Decide",
    "From your cost table and a tariff: every year of the project, the cost of energy, the present value, the return and the payback, in real or nominal terms.",
    [econkit.COSTS] + econkit.SIZE + econkit.money_params() + econkit.FILES
    + [Param("reinvest_pct", "Rate at which income is put back to work", "number", unit="%", low=0, high=40, advanced=True, help="Optional: gives the modified return (MIRR)."),
       Param("finance_pct", "Rate at which spending is financed, for the modified return", "number", unit="%", low=0, high=40, advanced=True, help="Leave empty to use the return you want."),
       Param("illustrate", "Show the effect of tax and a loan", "choice", default="no", choices=ILLUSTRATIONS, advanced=True, help="An illustration of the effect, not a financing model. Needs a tariff and your own rates."),
       Param("tax_pct", "Tax rate", "number", unit="%", low=0, high=90, advanced=True), Param("writing_off", "How the capital is written off", "choice", default=cf.STRAIGHT, choices=(cf.STRAIGHT, cf.DECLINING), advanced=True),
       Param("writing_off_years", "Years over which it is written off", "integer", default=20, unit="years", low=1, high=60, advanced=True, help="A working value: the tax law of the country sets it."),
       Param("loan_share_pct", "Loan, share of the capital", "number", unit="%", low=0, high=95, advanced=True), Param("loan_rate_pct", "Loan, interest a year", "number", unit="%", low=0, high=40, advanced=True),
       Param("loan_years", "Loan, years to pay it back", "integer", unit="years", low=1, high=60, advanced=True)],
    run, gives="The cost of energy and what it is made of, the present value, every rate of return found, two paybacks, and the table of the years.", label="Calculation-verified", example=_example))
