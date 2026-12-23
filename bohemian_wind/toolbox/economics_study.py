"""What moves the cost of energy and the present value: one input at a time, two together, all at once, and break-even values.

The method is in economics/study.py. Where the terrain is complex or nobody measured the wind there is no P90, and the
energy is not drawn.

[COMPLIANCE] The spread of the user's own ranges. Not the probability that a project succeeds, and not for financing
decisions.
"""
from __future__ import annotations

import textwrap
from pathlib import Path

import numpy as np

from ..economics import cashflow as cf
from ..economics import study as st
from . import Param, Tool, common, econkit, register
from .econkit import num


def _picture(path: Path, rows: list, base: dict, mc: dict | None, cur: str) -> None:
    paid = base["npv"] is not None
    n = min(12, len(rows))
    fig, axs = econkit.axes(2 if mc else 1, (11 if mc else 8, 1.6 + 0.3 * max(n, 7)), squeeze=False, **({"gridspec_kw": {"width_ratios": [1.5, 1]}} if mc else {}))
    a, scale, mid = axs[0][0], 1e6 if paid else 1.0, float(base["npv"] if paid else base["cost_of_energy"])
    for y, r in enumerate(rows[:n][::-1]):
        lo, hi = r["npv"] if paid else r["cost"]
        for v, colour, name in ((lo, "#7fb0cc", "input at its low"), (hi, econkit.ORANGE, "input at its high")):
            a.barh(y, (v - mid) / scale, left=mid / scale, color=colour, height=0.6, label=name if y == 0 else None)
    a.set_yticks(range(n), [textwrap.shorten(r["knob"].label.rsplit(", ", 1)[0], 58, placeholder=" ...") for r in rows[:n][::-1]], fontsize=8)
    a.axvline(mid / scale, color="#333333", lw=1)
    if paid:
        a.axvline(0, color="#333333", lw=1, ls=":")
    a.set_xlabel(f"Present value, million {cur}" if paid else f"Cost of energy, {cur} per MWh")
    a.set_title("One input at a time, over its own range", fontsize=10, loc="left")
    a.legend(frameon=False, fontsize=8, loc="lower right")
    if mc:
        b = axs[0][1]
        lo, hi = np.quantile(mc["cost_sample"], [0.002, 0.998])
        b.hist(mc["cost_sample"], np.linspace(lo, hi, 41), color=econkit.BLUE)
        for p in (0.1, 0.5, 0.9):
            b.axvline(mc["cost"][p][0], color="#333333", lw=1, ls="-" if p == 0.5 else "--")
        b.axvline(float(base["cost_of_energy"]), color=econkit.ORANGE, lw=1.6)
        b.set_yticks([])
        b.set_xlabel(f"Cost of energy, {cur} per MWh")
        b.set_title("All ranges at once (orange: your amounts)", fontsize=10, loc="left")
    econkit.save(fig, path, axs[0])


def _example(folder: Path) -> dict:
    a = econkit.example(folder)
    return {**a, "tariff_per_mwh": 60.0, "ageing_pct": 0.5, "build_pct": "30, 70", "ranges": "tariff_per_mwh -5% to +5%; ageing_pct 0.2 to 1.6; return_pct 7 to 10; years 20 to 30",
            "p90_gwh": 137.0, "wind_measured": "yes", "complex_terrain": "no"}


@econkit.guarded
def run(a: dict, out: Path, log) -> dict:
    r = econkit.inputs(a)
    t, q, cur = r.table, r.quantities, r.table.currency
    c = econkit.case(a, r)
    unit, notes = econkit.case_words(c, cur)
    f, m, _ = st.work_out(t, q, c)
    p90 = econkit.p90_of(a, r)
    typed = st.read_ranges(a.get("ranges"), c)
    own_energy = next((k for k in typed if k.ref[1] == "energy_gwh"), None)
    cautions = econkit.case_cautions(c, r)
    if own_energy and not p90["allowed"]:
        typed[typed.index(own_energy)] = st.replace(own_energy, drawn=False)
    elif not own_energy and p90["p90"]:
        typed.append(st.Knob(("input", "energy_gwh"), "Energy, GWh a year (P90 to P10)", r.energy_gwh, p90["p90"], 2 * r.energy_gwh - p90["p90"], "normal", True, "energy_gwh"))
    knobs = st.cost_knobs(t, q) + typed
    per = lambda v: f"{float(v):,.1f}"      # noqa: E731
    mil = lambda v: f"{float(v) / 1e6:,.2f}"      # noqa: E731
    paid = m["npv"] is not None
    if not knobs:
        raise st.StudyError("Nothing has a range. Give a low and a high to the cost items you are unsure of, or ranges for the other inputs.")
    rows = st.tornado(t, q, c, knobs)
    link = float(a["link_costs"])
    mc, links = None, []
    if any(k.drawn for k in knobs):
        log("Drawing from the ranges ...")
        mc = st.monte_carlo(t, q, c, knobs, int(a["seed"]), link)
        for x in sorted({0.0, link, 1.0}):
            w = mc if x == link else st.monte_carlo(t, q, c, knobs, int(a["seed"]), x)
            links.append([{0.0: "0: each on its own", 1.0: "1: all in step"}.get(x, f"{x:g}: as set here"), per(w["cost"][0.1][0]), per(w["cost"][0.5][0]), per(w["cost"][0.9][0])]
                         + ([mil(w["npv"][0.1][0]), mil(w["npv"][0.9][0]), f"{100 * w['below_zero']:.0f} %"] if paid else []))
    base = float(m["cost_of_energy"])
    head = f"With your own amounts the cost of energy is {per(base)} {cur} per MWh."
    if mc:
        lo, mid, hi = (mc["cost"][p][0] for p in (0.1, 0.5, 0.9))
        head += f" Over the ranges you gave it lies between {per(lo)} and {per(hi)} in eight draws of ten, with {per(mid)} in the middle."
    top = rows[0]["knob"].label.rsplit(", ", 1)[0]
    head += f" The input that moves the {'present value' if paid else 'cost of energy'} most is: {top}."
    tiles = [{"k": "Cost of energy", "v": f"{per(base)} {cur} per MWh", "s": "with your own amounts"}]
    if mc:
        tiles += [{"k": "Eight draws in ten", "v": f"{per(lo)} to {per(hi)}", "s": f"{cur} per MWh, over your ranges"}]
        if paid:
            tiles += [{"k": "Present value", "v": f"{mil(mc['npv'][0.1][0])} to {mil(mc['npv'][0.9][0])} million {cur}", "s": f"eight draws in ten; {mil(m['npv'])} with your own amounts"},
                      {"k": "Present value below zero", "v": f"{100 * mc['below_zero']:.0f} % of the draws", "s": "of your ranges; not the chance that a project succeeds"}]
    tables = [{"title": "One input at a time", "head": ["Input", "Low", "As given", "High", f"Cost of energy at the low, {cur} per MWh", "At the high"] + ([f"Present value at the low, million {cur}", "At the high"] if paid else []),
               "rows": [[x["knob"].label, num(x["knob"].low), num(x["knob"].value), num(x["knob"].high), per(x["cost"][0]), per(x["cost"][1])] + ([mil(x["npv"][0]), mil(x["npv"][1])] if paid else []) for x in rows],
               "note": "Each input goes from its low to its high with the rest as given. The widest comes first."}]
    if mc:
        tables.append({"title": "All ranges at once", "head": ["Figure", "One draw in ten below", "Middle", "One draw in ten above", "Mean", "With your own amounts"],
                       "rows": [[f"Cost of energy, {cur} per MWh", per(lo), per(mid), per(hi), per(mc["cost_mean"]), per(base)]]
                       + ([[f"Present value, million {cur}"] + [mil(mc["npv"][p][0]) for p in (0.1, 0.5, 0.9)] + [mil(mc["npv_mean"]), mil(m["npv"])]] if paid else []),
                       "note": f"{mc['draws']:,} draws (seed {mc['seed']}). They were doubled until the three figures stood still: their sampling error is {mc['error_pct']:.2f} %."})
        tables.append({"title": "How far the cost items go together", "head": ["Link between the cost items", "One in ten below", "Middle", "One in ten above"] + ([f"Present value, one in ten below, million {cur}", "One in ten above", "Below zero"] if paid else []),
                       "rows": links, "note": "Nobody has measured this link. Steel, freight and wages move many items at once, so 0 makes the spread look smaller than it is."})
        if mid > base * 1.005:
            cautions.append(f"The middle of the draws ({per(mid)}) lies above the figure of your own amounts ({per(base)}): your ranges reach further towards higher costs or less energy than the other way.")
        if not mc["settled"]:
            cautions.append(f"The draws have not settled after {mc['draws']:,}: the sampling error is {mc['error_pct']:.2f} %.")
    cases = [("P50", r.energy_gwh)] + ([("P90", p90["p90"])] if p90["p90"] else [])
    crow = []
    for name, e in cases:
        g, w, _ = st.work_out(t, q, c, {("input", "energy_gwh"): e})
        i = cf.irr(g.net) if paid else None
        b = cf.payback(g.year, g.net)["years"] if paid else None
        crow.append([name, per(e), per(w["cost_of_energy"])] + ([mil(w["npv"]), "no single return" if i["irr_pct"] is None else f"{i['irr_pct']:.1f} %", "not reached" if b is None else f"{b:.1f} years"] if paid else []))
    if not p90["p90"]:
        crow.append(["P90", p90["words"]] + [""] * (4 if paid else 1))
        if p90["why"]:
            cautions.append(f"{p90['why']} So there is no P90 case here" + (", and the energy is held at its value while the rest is drawn." if not own_energy else ", and your range of the energy is shown on its own but not drawn."))
    tables.append({"title": "The energy as cases", "head": ["Case", "Energy, GWh a year", f"Cost of energy, {cur} per MWh"] + ([f"Present value, million {cur}", "Return", "Payback"] if paid else []), "rows": crow,
                   "note": "P90 here: the mean energy of the whole life that is passed nine times in ten, on the uncertainty behind it. " + (f"From: {p90['words']}." if p90["p90"] else "")})
    evens = []
    if paid:
        evens = st.break_even(t, q, c)
        i = cf.irr(f.net)["irr_pct"]
        tables.append({"title": "Where the present value is zero, one input at a time", "head": ["Input", "As given", "Value that breaks even", "Change"],
                       "rows": [[b["label"], num(b["now"]), num(b["value"]) if b["value"] is not None else "none: no value does it", f"{b['change_pct']:+,.0f} %" if b["value"] is not None else ""] for b in evens]
                       + [["Return asked for, % a year", f"{c.rate_pct:g}", "no single return" if i is None else f"{i:.1f}", ""]],
                       "note": "Each with everything else as given. For a cost it is the most it may come to; for the energy and the price the least."})
    two = st.two_way(t, q, c)
    heads = [f"{s:+d} %" if s else "as given" for s in st.STEPS]
    tables.append({"title": f"Energy and capital cost together: cost of energy, {cur} per MWh", "head": ["Capital cost \\ Energy"] + heads, "rows": [[heads[j]] + [per(v) for v in row] for j, row in enumerate(two["cost"])]})
    if "npv" in two:
        tables.append({"title": f"Energy and tariff together: present value, million {cur}", "head": ["Tariff \\ Energy"] + heads, "rows": [[heads[j]] + [mil(v) for v in row] for j, row in enumerate(two["npv"])]})
    bare = [st.cost_name(t, n) for n, i in enumerate(t.items) if i.counted and not i.ranged]
    if bare:
        cautions.append(f"Taken as exact, because no range was given: {', '.join(bare[:8])}{' and more' if len(bare) > 8 else ''}. The true spread is wider.")
    if not any(k.ref == ("input", "energy_gwh") for k in knobs):
        cautions.append("The energy has no range here, and it is often what moves the result most.")
    common.write_csv(out / "one_at_a_time.csv", ["input", "low", "as_given", "high", "shape", "drawn", "cost_of_energy_at_low", "cost_of_energy_at_high", "present_value_at_low", "present_value_at_high"],
                     [[x["knob"].label, x["knob"].low, x["knob"].value, x["knob"].high, x["knob"].shape, "yes" if x["knob"].drawn else "no", *x["cost"], *(x["npv"] or ("", ""))] for x in rows])
    files = [{"file": "one_at_a_time.csv", "what": "Every input at its low and its high"}]
    if mc:
        k = [i / 100 for i in range(1, 100)]
        common.write_csv(out / "spread.csv", ["share_of_draws_below", "cost_of_energy"] + (["present_value"] if paid else []),
                         [[p, float(np.quantile(mc["cost_sample"], p))] + ([float(np.quantile(mc["npv_sample"], p))] if paid else []) for p in k])
        files.append({"file": "spread.csv", "what": "The spread, per cent by per cent"})
    _picture(out / "what_moves_it.png", rows, m, mc, cur)
    return {"headline": head, "tiles": tiles, "tables": tables, "cautions": cautions,
            "notes": notes + r.notes + [f"The energy is {r.energy_gwh:,.1f} GWh in a normal year ({r.energy_from}).",
                                        "The life and the return asked for are choices: they are shown one at a time and never drawn.", "Energy, prices and quantities are drawn each on its own; only the cost items are linked."],
            "images": [{"file": "what_moves_it.png", "alt": "The effect of each input over its range, and the spread of the cost of energy"}], "files": files,
            "data": {"cost_of_energy": base, "npv": None if not paid else float(m["npv"]), "currency": cur,
                     "one_at_a_time": [{"input": x["knob"].label, "low": x["knob"].low, "value": x["knob"].value, "high": x["knob"].high, "cost_of_energy": list(x["cost"]), "npv": list(x["npv"]) if x["npv"] else None} for x in rows],
                     "spread": None if mc is None else {"draws": mc["draws"], "seed": mc["seed"], "link": link, "settled": mc["settled"], "error_pct": mc["error_pct"], "cost_of_energy": {f"{int(100 * p)}": v[0] for p, v in mc["cost"].items()},
                                                       "npv": {f"{int(100 * p)}": v[0] for p, v in mc["npv"].items()} if paid else None, "below_zero": mc.get("below_zero")},
                     "break_even": evens, "two_way": two, "p90": {"gwh": p90["p90"], "words": p90["words"]}, "energy_drawn": any(k.drawn and k.ref == ("input", "energy_gwh") for k in knobs)}, "models_used": ["economics:cash_flow"]}


register(Tool(
    "economics_study", "What moves the cost of energy", "Decide",
    "From the lows and highs in your cost table: what each input does by itself, what all of them do together, and the value of each at which the project breaks even.",
    [econkit.COSTS] + econkit.SIZE
    + [Param("ranges", "Ranges of the other inputs", "text", help=f"For example: tariff_per_mwh -5% to +5%; energy_gwh 140 to 170. Names: {', '.join(st.INPUTS)}."),
       Param("link_costs", "How far the cost items go together", "number", default=0.5, low=0, high=1, help="0: each on its own. 1: all in step. A provisional value half way: the result shows both ends beside it.")]
    + econkit.money_params() + econkit.P90_PARAMS + econkit.FILES
    + [Param("seed", "Seed of the draws", "integer", default=1, low=0, high=1000000, advanced=True, help="The same seed gives the same figures.")],
    run, gives="Each input at its low and high, the spread over all ranges, the P50 and (where the project may have one) the P90 case, break-even values, and two tables of two inputs together.",
    label="Experimental", example=_example))
