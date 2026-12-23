"""Two to six alternatives side by side, each with its own costs, quantities and energy, and whether their differences are
larger than what the inputs leave open.

Alternatives share most of what is uncertain: the same wind, the same roads contractor, the same price of steel. Drawn
apart, those common errors would drown the difference between them. So the draws are paired: in each draw a row of the
cost table that belongs to every alternative has one and the same value in all of them, and what is looked at is the
difference to the first alternative in that draw. What is common cancels, and what is their own stays.

  cost rows        a row that belongs to several alternatives has one draw for all of them; a row of one has its own
  energy           its error is in three parts: the wind, the same for all; the power curve, the same for alternatives with
                   the same turbine; and the alternative's own (its wakes and losses). The two last are set by the user, and
                   the wind is the rest. They are judged, not measured, so the answer is also worked out with all of the
                   error in common and with none of it, and the words say when it changes
  the words        a difference is outside the spread when nine draws in ten (from 5 % to 95 %) keep one side of zero

Nothing is ranked: the alternatives stay in the order they were given.

[COMPLIANCE] A comparison of options on the user's own figures and ranges. Not a financial model for a lender, and not for
financing decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from . import cashflow as cf
from . import costs
from . import study as st

MOST = 6
AS_SET, COMMON, OWN = "as set", "all in common", "none in common"
OUTSIDE, INSIDE, SAME = "outside the spread", "inside the spread", "the same"


class CompareError(ValueError):
    pass


@dataclass
class Alternative:
    name: str
    table: costs.Table
    rows: list                             # the row of the whole table each item comes from
    quantities: dict
    case: cf.Case
    shared: set = field(default_factory=set)       # quantities that are the same for all
    energy: st.Knob | None = None          # the range of its energy (normal, from the P90 up), when it has one that may be drawn
    turbine: object = None                 # what tells its turbine from another; None: not known, and taken as the same
    curve_pct: float = 0.0                 # one deviation of the power curve's error, in per cent of the energy
    own_pct: float = 0.0                   # the same for what is its own: wakes and losses

    def energy_parts(self) -> tuple:
        """The shares of the energy's variance: (wind, power curve, its own). When the two set by the user are more than the
        whole, they are brought down to it together."""
        s = 100.0 * (self.energy.value - self.energy.low) / st.Z10 / self.energy.value
        curve, own = (self.curve_pct / s) ** 2, (self.own_pct / s) ** 2
        over = max(1.0, curve + own)
        return max(0.0, 1.0 - (curve + own) / over), curve / over, own / over

    def knobs(self, energy: str = AS_SET) -> list:
        out = []
        for k in st.cost_knobs(self.table, self.quantities):
            kind, ref = k.ref
            out.append(replace(k, stream=f"cost {self.rows[ref]}" if kind == "cost" else f"quantity {ref}" + ("" if ref in self.shared else f" of {self.name}")))
        if self.energy is not None:
            wind, curve, _ = {AS_SET: self.energy_parts(), COMMON: (1.0, 0.0, 0.0), OWN: (0.0, 0.0, 1.0)}[energy]
            out.append(replace(self.energy, stream=f"energy of {self.name}", parts=(("the wind of all", wind), (f"power curve of {self.turbine}", curve))))
        return out


def make(name: str, table: costs.Table, quantities: dict, case: cf.Case, shared=(), energy: st.Knob | None = None, **more) -> Alternative:
    rows = [n for n, i in enumerate(table.items) if i.belongs(name)]
    return Alternative(name, replace(table, items=[table.items[n] for n in rows]), rows, quantities, case, set(shared), energy, **more)


def side_by_side(alts: list) -> list:
    """The figures of each alternative with its own amounts."""
    if not 2 <= len(alts) <= MOST:
        raise CompareError(f"Two to {MOST} alternatives can be compared at a time, not {len(alts)}.")
    if len({a.name for a in alts}) != len(alts):
        raise CompareError("Two alternatives have the same name.")
    out = []
    for a in alts:
        bill = costs.price(a.table, a.quantities)
        f = cf.flows(bill, a.case)
        m = cf.measures(f, a.case)
        fixed, var, share = (float(v) for v in bill.in_year(1))
        at = int(np.nonzero(f.year == 1)[0][0])
        q = a.quantities
        items: dict = {}
        for ln in bill.lines:
            if ln.item.group == "capital":
                items[ln.item.label] = items.get(ln.item.label, 0.0) + float(ln.value)
        out.append({"name": a.name, "turbines": q["turbine"].value if "turbine" in q else None, "capacity_mw": q["MW"].value if "MW" in q else None, "energy_gwh": float(a.case.energy_mwh) / 1000.0,
                    "capital": float(bill.capital), "yearly_first": float(f.fixed[at] + f.variable[at] + f.shared[at]), "cost_of_energy": float(m["cost_of_energy"]),
                    "npv": None if m["npv"] is None else float(m["npv"]), "irr": cf.irr(f.net) if m["npv"] is not None else None,
                    "payback": cf.payback(f.year, f.net)["years"] if m["npv"] is not None else None, "missing": [n for n, _ in costs.missing(a.table)], "items": items, "fixed": fixed, "per_mwh": var, "share": share})
    return out


def footing(rows: list) -> list:
    """Items that are priced for one alternative and not considered for another: their difference is not one of the projects."""
    names = {n for r in rows for n in r["missing"]}
    out = []
    for n in sorted(names):
        without = [r["name"] for r in rows if n in r["missing"]]
        if len(without) < len(rows):
            out.append(f"{n} is not considered for {' and '.join(without)}, and has an amount for {' and '.join(r['name'] for r in rows if n not in r['missing'])}. They do not stand on the same footing.")
    return out


def paired(alts: list, seed: int = 1, link: float = 0.0, energy: str = AS_SET, most: int = 65536, apart: bool = False) -> dict:
    """Every alternative on the same draws. {"draws", "settled", "error_pct", "cost": array (alternatives, draws), "npv"}.
    apart: draw each alternative by itself instead, to see what the pairing takes away."""
    knobs = [a.knobs(energy) for a in alts]
    if not any(knobs):
        return {"draws": 0, "settled": True, "error_pct": 0.0, "cost": None, "npv": None}
    paid = alts[0].case.paid

    def one(a):
        def inner(v):
            m = st.work_out(a.table, a.quantities, a.case, v)[1]
            return (m["cost_of_energy"], m["npv"]) if paid else (m["cost_of_energy"],)
        return inner
    n = st.FIRST_DRAWS
    while True:
        got = [st.in_parts(one(a), st.draws(k, n, seed + (1000 * (j + 1) if apart else 0), link), n) if k else [np.full(n, float(x)) for x in one(a)({})] for j, (a, k) in enumerate(zip(alts, knobs))]
        cost = np.array([g[0] for g in got])
        off = max(100 * st.quantile(cost[j] - cost[0], p)[1] / float(np.median(cost[0])) for j in range(1, len(alts)) for p in (0.05, 0.5, 0.95))
        if off <= st.SETTLED_PCT or 2 * n > most:
            break
        n *= 2
    return {"draws": n, "settled": off <= st.SETTLED_PCT, "error_pct": off, "cost": cost, "npv": np.array([g[1] for g in got]) if paid else None}


def judged(difference, scale: float) -> dict:
    """What the draws say of one difference: its band, the share of draws below zero, and the words."""
    d = np.asarray(difference, dtype=float)
    if np.abs(d).max() <= 1e-9 * abs(scale):
        return {"low": 0.0, "high": 0.0, "middle": 0.0, "below": None, "words": SAME}
    low, mid, high = (float(x) for x in np.quantile(d, (0.05, 0.5, 0.95)))
    return {"low": low, "high": high, "middle": mid, "below": float((d < 0).mean()), "words": OUTSIDE if low > 0 or high < 0 else INSIDE}


def differences(alts: list, seed: int = 1, link: float = 0.0) -> dict:
    """The difference of every alternative to the first, on paired draws, with the words and how they hold when all of the
    energy's error is common to the alternatives, or none of it."""
    base = side_by_side(alts)
    drawn = any(a.energy is not None for a in alts)
    runs = {x: paired(alts, seed, link, x) for x in ((AS_SET, COMMON, OWN) if drawn else (AS_SET,))}
    main = runs[AS_SET]
    out = []
    for j in range(1, len(alts)):
        row = {"name": alts[j].name, "cost_of_energy": base[j]["cost_of_energy"] - base[0]["cost_of_energy"], "npv": None if base[0]["npv"] is None else base[j]["npv"] - base[0]["npv"]}
        for key, scale in (("cost", base[0]["cost_of_energy"]), ("npv", base[0]["capital"])):
            if main[key] is None:
                continue
            row[f"{key}_band"] = judged(main[key][j] - main[key][0], scale)
            row[f"{key}_at"] = {x: judged(r[key][j] - r[key][0], scale)["words"] for x, r in runs.items()}
        out.append(row)
    return {"base": base, "against": out, "draws": main["draws"], "settled": main["settled"], "error_pct": main["error_pct"], "energy_drawn": drawn, "runs": runs}


def in_words(v: dict, lower: str, higher: str) -> str:
    """One difference in a sentence, for example with lower = "costs less" and higher = "costs more"."""
    if v["words"] == SAME:
        return "No difference: the two have the same figures."
    down = v["below"] >= 0.5
    share = v["below"] if down else 1.0 - v["below"]
    shown = "every draw" if share >= 0.9995 else f"{100 * share:.0f} draws in 100" if share < 0.995 else "more than 99 draws in 100"
    side = lower if down else higher
    return f"{side[0].upper() + side[1:]} in {shown}: {'outside' if v['words'] == OUTSIDE else 'inside'} the spread of your inputs." + ("" if v["words"] == OUTSIDE else " Your figures cannot tell the two apart.")
