"""Two to six alternatives side by side on your own costs: turbines, suppliers, layouts, or roads and cables.

The method is in economics/compare.py. The alternatives come from a table of yours, or are the layouts kept in a project.

[COMPLIANCE] A comparison of options on the user's own figures and ranges. Nothing is ranked. Not for financing decisions.
"""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from .. import landstates, layouts
from ..economics import compare as cp
from ..economics import costs, record
from ..economics import study as st
from ..energy import exceedance
from ..energy.cost import ROUGH
from . import Param, Tool, ToolError, common, econkit, register

OWN_PCT, CURVE_PCT = 2.2, 6.0              # from energy/budget.py: the root of 1² + 2², and the power curve
FROM_FILE = ("quantities", "civil_bill", "collector", "grid")


def _picture(path: Path, d: dict, cur: str) -> None:
    base, key = d["base"], "npv" if d["base"][0]["npv"] is not None else "cost"
    fig, (a, b) = econkit.axes(2, (11, 1.9 + 0.42 * len(base)))
    names = [x["name"][:32] for x in base][::-1]
    a.barh(names, [x["cost_of_energy"] for x in base][::-1], color=econkit.BLUE, height=0.55)
    a.set_xlabel(f"Cost of energy, {cur} per MWh")
    a.set_title("With your own amounts", fontsize=10, loc="left")
    scale = 1e6 if key == "npv" else 1.0
    for y, r in enumerate(d["against"][::-1]):
        v = r.get(f"{key}_band")
        now = r["npv"] if key == "npv" else r["cost_of_energy"]
        if v:
            b.plot([v["low"] / scale, v["high"] / scale], [y, y], color=econkit.ORANGE if v["words"] == cp.OUTSIDE else econkit.GREY, lw=7, solid_capstyle="butt")
        b.plot(now / scale, y, "o", color="#333333", ms=5)
    b.axvline(0, color="#333333", lw=1)
    b.set_yticks(range(len(d["against"])), [r["name"][:32] for r in d["against"]][::-1])
    b.set_ylim(-0.7, len(d["against"]) - 0.3)
    b.set_xlabel(f"Present value less that of {base[0]['name'][:32]}, million {cur}" if key == "npv" else f"Cost of energy less that of {base[0]['name'][:32]}, {cur} per MWh")
    b.set_title("Difference to the first: nine draws in ten (orange: one side of zero)", fontsize=10, loc="left")
    econkit.save(fig, path, [a, b])


def example_costs() -> costs.Table:
    """The invented table, with the turbine and its running cost given for each turbine."""
    t = econkit.example_table()
    src, own = "invented for the example", []
    for i in t.items:
        if i.key == "turbines":
            own += [replace(i, alternative="Wide spacing; Close spacing", description="turbine X"),
                    replace(i, alternative="Turbine Y", description="turbine Y", amount=760000.0, low=700000.0, high=900000.0, source=src)]
        else:
            own.append(i)
    return replace(t, items=own)


EXAMPLE = {"Wide spacing": (45.0, 163.0, 160.0, 139.0, 11.8, 13.0, 5600.0), "Close spacing": (45.0, 163.0, 154.5, 134.0, 7.1, 7.9, 5600.0), "Turbine Y": (45.0, 155.0, 151.0, 131.0, 11.8, 13.0, 5900.0)}


def _example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    costs.write_csv(example_costs(), folder / "costs_invented.csv")
    rows = [["", "line", 14, "km", "", ""]]
    for name, (mw, rotor, gwh, p90, road, cable, concrete) in EXAMPLE.items():
        rows += [[name, "turbines", 10, "", "", ""], [name, "capacity", mw, "MW", "", ""], [name, "rotor diameter", rotor, "m", "", ""], [name, "energy", gwh, "GWh", "", ""], [name, "energy P90", p90, "GWh", "", ""],
                 [name, "road", road, "km", "", ""], [name, "cable", cable, "km", "", ""], [name, "concrete", concrete, "m3", "-5%", "+15%"]]
    common.write_csv(folder / "alternatives_invented.csv", ["alternative", "item", "quantity", "unit", "low", "high"], rows)
    return {"costs": str(folder / "costs_invented.csv"), "quantities": str(folder / "alternatives_invented.csv"), "tariff_per_mwh": 60.0, "ageing_pct": 0.5, "wind_measured": "yes", "complex_terrain": "no"}


def turbine_of(q: dict):
    """What tells one turbine from another here: its power and its rotor, as far as they are given."""
    n = q["turbine"].value if "turbine" in q else None
    return (None if not n or "MW" not in q else round(q["MW"].value / n, 3), None if not n or "rotor" not in q else round(q["rotor"].value / n)) if n else None


def kept_layouts(project, names: list) -> list:
    """[(name, quantities, energy in GWh, its 10-year P90 or None, the words in its place)] of layouts kept in a project. The quantities are those
    of the design that was made for the layout, or its rough lengths where nobody has made one (economics/record.py)."""
    out = []
    for n in names:
        k, lay = layouts.kept(project, n), layouts.layout_of(project, n)
        p90, words = layouts.p90(project, k)
        out.append((k["name"], record.quantities(project, lay, f"layout '{k['name']}'", own=False)[0], float(lay["p50_gwh"]), p90, words))
    return out


def lengths_of(q: dict, used: set) -> str:
    """What the roads and the cables of one alternative are priced on."""
    asked = [n for n in ("road", "cable") if n in used]
    if not asked:
        return "not priced"
    return ROUGH if any(n not in q or "straight tree" in q[n].source for n in asked) else record.ROUTED


def gather(a: dict, table: costs.Table, notes: list) -> tuple:
    """([(name, quantities, energy, P90 or None)], shared quantities, whether the energy may be drawn, the words when not)."""
    by = econkit.quantities_from({k: a[k] for k in FROM_FILE if a.get(k)}, notes)
    common_q = econkit.rotor_area(by.pop("", {}))
    if "energy" in common_q or "energy p90" in common_q:
        raise ToolError("The energy is given for all the alternatives at once. Give each its own row.")
    if a.get("line_km"):
        if "line" in common_q or any("line" in q for q in by.values()):
            notes.append(f"The length of the line is in the file of the alternatives: that one counts, and not the {float(a['line_km']):g} km of the form.")
        elif not a.get("project"):
            common_q["line"] = costs.Quantity("line", float(a["line_km"]), "km", "the length given in the form, the same for every alternative")
    p, found, words = None, [], ""
    if a.get("project"):
        p = econkit.open_project(a["project"])
        have = [x["name"] for x in layouts.listing(p)]
        names = [n.strip() for n in str(a.get("names") or "").split(";") if n.strip()] or have[:cp.MOST]
        unknown = [n for n in names if n not in have]
        if unknown:
            raise ToolError(f"No layout is kept under the name '{unknown[0]}' (kept: {', '.join(have) or 'none yet'}).")
        if len(have) > len(names) and not a.get("names"):
            notes.append(f"The project keeps {len(have)} layouts; the first {len(names)} are compared. Name the ones you want.")
        found = kept_layouts(p, names)
        if a.get("line_km") and "line" not in common_q:
            given = costs.Quantity("line", float(a["line_km"]), "km", "the length given in the form, the same for every alternative")
            found = [(n, {**q, **({} if "line" in q and q["line"].source != record.BORROWED else {"line": given})}, e, low, w) for n, q, e, low, w in found]
        stray = [n for n in by if n not in [x[0] for x in found]]
        if stray:
            raise ToolError(f"The quantities name '{stray[0]}', which is not one of the layouts compared ({', '.join(x[0] for x in found)}).")
        words = next((x[4] for x in found if x[4]), "")
    else:
        found = [(n, {}, None, None, "") for n in by]
        if a.get("wind_measured") == "no":
            words = econkit.NOT_MEASURED
        elif a.get("complex_terrain") == "yes":
            words = f"no P90: {exceedance.INSTEAD}"
        elif a.get("wind_measured") != "yes" or a.get("complex_terrain") != "no":
            words = "no P90: say whether the wind was measured and whether the terrain is complex"
    if len(found) < 2:
        raise ToolError("Two to six alternatives are needed: rows with a name under 'alternative' in the quantities, or a project with two kept layouts or more.")
    out = []
    for name, q, gwh, p90, _ in found:
        mine = by.get(name, {})
        e, low = mine.pop("energy", None), mine.pop("energy p90", None)
        per_gwh = lambda x: x.value * costs._factor(x.unit or "GWh", "GWh", "energy")      # noqa: E731, SLF001
        if e is not None:
            gwh, p90 = per_gwh(e), None
        if low is not None:
            p90 = per_gwh(low)
        if gwh is None:
            raise ToolError(f"'{name}' has no energy: give a row 'energy' in GWh.")
        if p90 is not None and not words and p90 >= gwh:
            raise ToolError(f"The P90 of '{name}' ({p90:g} GWh) must be below its energy ({gwh:g} GWh).")
        for_all = {k: v for k, v in common_q.items() if k not in q or k not in ("MW", "turbine", "rotor")}           # each layout has a size of its own
        out.append((name, econkit.rotor_area({**q, **for_all, **mine}), gwh, p90))
    return out, set(common_q), p, words


def error_words(alts: list) -> str:
    kinds: dict = {}
    for x in alts:
        kinds.setdefault(x.turbine, []).append(x.name)
    wind = [100 * x.energy_parts()[0] for x in alts]
    return (f"The error of the energies: {alts[0].own_pct:g} % is each one's own (wakes and losses), {alts[0].curve_pct:g} % is the power curve's and shared by alternatives with the same turbine, and the rest is the wind, "
            f"the same for all ({min(wind):.0f} % of the variance" + (f" to {max(wind):.0f} %" if max(wind) - min(wind) >= 1 else "") + "). Taken to have the same turbine, by power and rotor: "
            + "; ".join(" and ".join(v) for v in kinds.values() if len(v) > 1) + "." if any(len(v) > 1 for v in kinds.values()) else
            f"The error of the energies: {alts[0].own_pct:g} % is each one's own (wakes and losses), {alts[0].curve_pct:g} % is its power curve's, and the rest is the wind, the same for all. No two have the same turbine.")


@econkit.guarded
def run(a: dict, out: Path, log) -> dict:
    try:
        return _run(a, out, log)
    except cp.CompareError as e:
        raise ToolError(str(e)) from None


def _run(a: dict, out: Path, log) -> dict:
    table = costs.read(a["costs"])
    cur, notes = table.currency, list(table.notes)
    found, shared, project, words = gather(a, table, notes)
    names = [x[0] for x in found]
    stray = sorted({n for i in table.items for n in i.alternatives} - set(names))
    if stray:
        raise ToolError(f"The cost table names '{stray[0]}', which is not one of the alternatives ({', '.join(names)}).")
    alts = []
    drawn = not words and all(x[3] is not None for x in found)
    for name, q, gwh, p90 in found:
        r = econkit.Inputs(table, q, gwh)
        c = econkit.case(a, r)
        k = st.Knob(("input", "energy_gwh"), "Energy, GWh a year", gwh, p90, 2 * gwh - p90, "normal") if drawn else None
        try:
            alts.append(cp.make(name, table, q, c, {n for n in shared if q.get(n) is not None}, k, turbine=turbine_of(q), curve_pct=float(a["curve_error_pct"]), own_pct=float(a["own_error_pct"])))
            costs.price(alts[-1].table, q)                       # what cannot be priced is said here, with the name of the alternative
        except costs.CostTableError as e:
            raise ToolError(f"{name}: {e}" + (" “From the layout to its cost” works it out for a layout that is in use." if project is not None else "")) from None
    c = alts[0].case
    log("Drawing the alternatives together ...")
    link = float(a["link_costs"])
    d = cp.differences(alts, int(a["seed"]), link)
    base, first = d["base"], names[0]
    paid = base[0]["npv"] is not None
    per = lambda v: f"{v:,.1f}"      # noqa: E731
    mil = lambda v: f"{v / 1e6:,.2f}"      # noqa: E731
    ret = lambda i: "no single return" if i["irr_pct"] is None else f"{i['irr_pct']:.1f}"      # noqa: E731
    asked = f"{c.rate_pct:g} % a year {econkit.TERMS[c.terms]}"
    rows = [["Turbines"] + ["not given" if b["turbines"] is None else f"{b['turbines']:g}" for b in base], ["Capacity, MW"] + ["not given" if b["capacity_mw"] is None else per(b["capacity_mw"]) for b in base],
            ["Energy, GWh a year"] + [per(b["energy_gwh"]) for b in base], [f"Capital cost, million {cur}"] + [mil(b["capital"]) for b in base],
            [f"Yearly costs in year 1, million {cur}"] + [mil(b["yearly_first"]) for b in base], [f"Cost of energy, {cur} per MWh, at {asked}"] + [per(b["cost_of_energy"]) for b in base]]
    if paid:
        rows += [[f"Present value, million {cur}, at {asked}"] + [mil(b["npv"]) for b in base], ["Return, % a year"] + [ret(b["irr"]) for b in base],
                 ["Payback, years of operation"] + ["not reached" if b["payback"] is None else f"{b['payback']:.1f}" for b in base]]
    used = [costs.names_used(x.table) for x in alts]
    how = [lengths_of(x.quantities, u) for x, u in zip(alts, used)]
    if any(h != "not priced" for h in how):
        rows.append(["Roads and cables priced on"] + how)
    rows.append(["Items not considered"] + [str(len(b["missing"])) for b in base])
    under = [landstates.outward(landstates.of(project, layouts.layout_of(project, n)) or {}) for n in names] if project is not None else []          # each layout stands on ground of its own
    rows += landstates.rows(under)
    items = list(dict.fromkeys(n for b in base for n in b["items"]))
    capital = [[n] + ["not considered" if n not in b["items"] else mil(b["items"][n]) for b in base] for n in items]
    differ = [x for x in capital if len(set(x[1:])) > 1]
    diff, answers = [], []
    for j, r in enumerate(d["against"], 1):
        v, w = r.get("cost_band"), r.get("npv_band")
        said = cp.in_words(v, "each MWh costs less", "each MWh costs more") if v else "Nothing has a range, so nothing says how sure the difference is."
        answers.append(f"{r['name']} against {first}: {said}")
        changes = []
        for key in ("cost_at", "npv_at") if v else ():
            if r.get(key) and len(set(r[key].values())) > 1:
                changes.append("cost of energy" if key == "cost_at" else "present value")
        diff.append([r["name"], f"{base[j]['energy_gwh'] - base[0]['energy_gwh']:+,.1f}", f"{(base[j]['capital'] - base[0]['capital']) / 1e6:+,.2f}", f"{r['cost_of_energy']:+,.1f}", f"{v['low']:+,.1f} to {v['high']:+,.1f}" if v else "no ranges", said]
                    + ([f"{r['npv'] / 1e6:+,.2f}", f"{w['low'] / 1e6:+,.2f} to {w['high'] / 1e6:+,.2f}" if w else "no ranges", cp.in_words(w, "it is worth less", "it is worth more") if w else ""] if paid else [])
                    + (["the words on the " + " and the ".join(changes) + " change" if changes else "the words stay"] if d["energy_drawn"] else []))
    tables = [{"title": "The alternatives side by side", "head": ["Figure"] + names, "rows": rows, "note": "In the order you gave. Nothing is ranked." + (f" {landstates.OWN}" if under else "")},
              {"title": f"The difference to {first}", "head": ["Alternative", "Energy, GWh a year", f"Capital, million {cur}", f"Cost of energy, {cur} per MWh", "Nine draws in ten", "In words"]
               + ([f"Present value, million {cur}", "Nine draws in ten", "In words"] if paid else []) + (["If all of the energy's error were common, or none"] if d["energy_drawn"] else []), "rows": diff,
               "note": f"{d['draws']:,} draws (seed {int(a['seed'])}), the same for all: what the alternatives have in common cancels. Outside the spread: nine draws in ten lie on one side of zero." if d["draws"] else "Give lows and highs to see which differences are larger than what your inputs leave open."},
              {"title": f"The capital cost, item by item, million {cur}", "head": ["Item"] + names, "rows": capital, "note": (f"What differs: {', '.join(x[0].lower() for x in differ)}." if differ else "Every item comes to the same.")}]
    gone = sorted({n for b in base for n in b["missing"]})
    tables.append({"title": "Not considered", "head": ["Item"] + names, "rows": [[n] + ["not considered" if n in b["missing"] else "has an amount" for b in base] for n in gone] or [["Nothing: every item of the list has an amount"] + [""] * len(names)],
                   "note": "Not in any figure here. Leaving an item out does not make it free."})
    cautions = [econkit.NOTICE] + cp.footing(base)
    if not drawn:
        cautions.append((f"The energy has {words}. So it is held at its value for every alternative, and the spread holds the costs alone." if words else
                         "Not every alternative has a P90 of its energy, so the energy is held at its value and the spread holds the costs alone."))
    if project is not None and not project.measured():
        cautions.append("Nobody measured the wind here: the energy is an indication, and so is every figure that rests on it.")
    rough = [n for n, h in zip(names, how) if h == ROUGH]
    if rough:
        cautions.append(f"{'All of them rest' if len(rough) == len(names) else ' and '.join(rough) + (' rests' if len(rough) == 1 else ' rest')} on {ROUGH}: the shortest straight tree between the turbines. Real routes are longer, and not by the same share for every layout. "
                        + ("Run “From the layout to its cost” for each of them, and it stands here with the lengths of its roads and cables." if project is not None else "Give each its routed lengths.")
                        + ("" if len(rough) == len(names) else " Part of the difference to the others comes from that."))
    bare = sorted({st.cost_name(x.table, n) for x in alts for n, i in enumerate(x.table.items) if i.counted and not i.ranged})
    if bare and d["draws"]:
        cautions.append(f"Taken as exact, because no range was given: {', '.join(bare[:8])}{' and more' if len(bare) > 8 else ''}. That makes the differences look surer than they are.")
    if not c.ageing_pct:
        cautions.append("No ageing is in it. Turbines of different makers can age differently.")
    if not d["settled"]:
        cautions.append(f"The draws have not settled after {d['draws']:,}: their sampling error is {d['error_pct']:.2f} % of the cost of energy.")
    if project is not None:
        for n in names[1:]:
            cautions += [w for w in layouts.compare(project, first, n)["warnings"] if "screening" not in w and "The cost of energy of '" not in w and w not in cautions]
    common.write_csv(out / "alternatives.csv", ["figure"] + names, [[k] + [b[k2] for b in base] for k, k2 in (("turbines", "turbines"), ("capacity_mw", "capacity_mw"), ("energy_gwh", "energy_gwh"), (f"capital_{cur}", "capital"),
                     (f"yearly_costs_year_1_{cur}", "yearly_first"), (f"cost_of_energy_{cur}_per_mwh", "cost_of_energy"), (f"present_value_{cur}", "npv"))] + ([["return_pct"] + [b["irr"]["irr_pct"] for b in base], ["payback_years"] + [b["payback"] for b in base]] if paid else [])
                     + [[f"capital: {n}"] + [b["items"].get(n, "") for b in base] for n in items])
    _picture(out / "alternatives.png", d, cur)
    unit, more = econkit.case_words(c, cur)
    return {"headline": " ".join(answers), "tiles": [{"k": b["name"], "v": f"{per(b['cost_of_energy'])} {cur} per MWh", "s": f"{per(b['energy_gwh'])} GWh a year, capital {mil(b['capital'])} million {cur}" + (f"; {ROUGH}" if h == ROUGH else "")} for b, h in zip(base, how)],
            "tables": tables, "cautions": cautions,
            "notes": more + notes + [f"In each draw a cost row that several alternatives share has one value in all of them. The cost items go together by {link:g}: yours to set, and nobody has measured it.",
                                     *([error_words(alts)] if drawn else []),
                                     "Turbines differ in more than price and energy: noise, loads, service, warranty, delivery. None of that is here."],
            "images": [{"file": "alternatives.png", "alt": "The cost of energy of each alternative, and its difference to the first with the band of nine draws in ten"}],
            "files": [{"file": "alternatives.csv", "what": "The figures and the capital items, unrounded"}],
            "data": {"lengths": dict(zip(names, how)), "land": {n: u.get("states") for n, u in zip(names, under)} or None, "alternatives": [{**{k: b[k] for k in ("name", "turbines", "capacity_mw", "energy_gwh", "capital", "yearly_first", "cost_of_energy", "npv", "payback", "missing", "items")}, "irr_pct": b["irr"]["irr_pct"] if b["irr"] else None} for b in base],
                     "against_first": [{k: v for k, v in r.items() if k not in ("cost_at", "npv_at")} | {"cost_words_at": {str(x): w for x, w in r.get("cost_at", {}).items()}} for r in d["against"]],
                     "draws": d["draws"], "settled": d["settled"], "energy_drawn": d["energy_drawn"], "currency": cur}, "models_used": ["economics:cash_flow"]}


register(Tool(
    "compare_projects", "Alternatives side by side, with their costs", "Decide",
    "Two to six turbines, suppliers, layouts or road and cable plans in one table, each with its own costs and energy, and which differences are larger than what your inputs leave open.",
    [replace(econkit.COSTS, help="CSV or JSON. Rows with a name under 'alternative' belong to that one; the others to all."),
     Param("quantities", "The alternatives", "file", help="CSV with alternative, item, quantity and unit: energy (GWh), energy P90, capacity, turbines, rotor diameter, road, cable, concrete and so on. Rows without an alternative count for all. "
                                                          "A row can name another file under 'file', such as a layout's own bill of quantities."),
     Param("project", "Project folder", "folder", help="Optional: compares the layouts kept in it. The file above can then add quantities to each."),
     Param("names", "Layouts to compare", "text", help="With a project: their names, with semicolons between them. Leave empty for all, up to six."),
     Param("line_km", "Length of the line to the grid", "number", unit="km", low=0, high=500, help="The same for every alternative. Needed where your cost table has an amount per km of line."),
     Param("own_error_pct", "Error of each energy that is its own", "number", default=OWN_PCT, unit="%", low=0, high=30, help="One deviation, in per cent of the energy: the wakes (1 %) and the losses (2 %) of the program's own uncertainty budget."),
     Param("curve_error_pct", "Error of a turbine's power curve", "number", default=CURVE_PCT, unit="%", low=0, high=30, help="One deviation, from the same budget. Alternatives with the same turbine share it."),
     Param("link_costs", "How far the cost items go together", "number", default=0.5, low=0, high=1, help="0: each on its own. 1: all in step. A provisional value half way.")]
    + econkit.money_params() + [p for p in econkit.P90_PARAMS if p.key != "p90_gwh"] + [p for p in econkit.FILES if p.key != "quantities"]
    + [Param("seed", "Seed of the draws", "integer", default=1, low=0, high=1000000, advanced=True, help="The same seed gives the same figures.")],
    run, gives="One table across the alternatives, the difference of each to the first with its band and in words, and the capital cost item by item.", label="Experimental", example=_example))
