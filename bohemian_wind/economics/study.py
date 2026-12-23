"""What moves the result, and by how much: one input at a time, two together, all at once, and the value of each at which
the project just breaks even.

  one at a time   every input with a low and a high is put at each, with the rest as given
  all at once     Monte Carlo: every input with a range is drawn from it, thousands of times, and the project is worked
                  out for each draw. Shapes: triangular (low, amount and high are its corners), uniform (anything between
                  low and high alike), normal (below the low one time in ten, above the high one time in ten; each side has
                  its own width, so the amount stays the middle)
  the link        cost items can go together: a rise in one comes with a rise in the others. One figure from 0 (each on its
                  own) to 1 (all in step), through a Gaussian copula. Energy, prices and quantities are drawn on their own
  how many draws  they are doubled until the figures one in ten, middle and nine in ten stand still: their own sampling
                  error, from the order of the draws, is below 0.2 %
  break-even      the present value is a straight line in each cost, in the energy and in the price, so the value at which
                  it is zero follows from two points; it is then put back and checked

An input without a range is taken as exact: the spread is that of the ranges the user gave and of nothing else.

[COMPLIANCE] The spread of the user's own ranges. Not a probability that a project succeeds, not a financial model for a
lender, and not for financing decisions.
"""
from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, replace

import numpy as np

from . import cashflow as cf
from . import costs
from .costs import Table

SETTLED_PCT = 0.2
FIRST_DRAWS, MOST_DRAWS, CHUNK = 8192, 131072, 8192
Z10 = 1.2815515655446004                   # a normal draw falls below -Z10 one time in ten
# inputs beside the costs that can have a range: name -> (field of the case, what one unit is there, words, may be drawn)
INPUTS = {"energy_gwh": ("energy_mwh", 1000.0, "Energy, GWh a year", True), "tariff_per_mwh": ("tariff", 1.0, "Tariff per MWh", True), "after_per_mwh": ("after", 1.0, "Price after the tariff, per MWh", True),
          "ageing_pct": ("ageing_pct", 1.0, "Ageing, % a year", True), "curtailment_pct": ("curtailment_pct", 1.0, "Curtailment, %", True), "inflation_pct": ("inflation_pct", 1.0, "Inflation, % a year", False),
          "years": ("life", 1.0, "Life, years", False), "return_pct": ("rate_pct", 1.0, "Return asked for, % a year", False)}
_ALIAS = {"energy": "energy_gwh", "tariff": "tariff_per_mwh", "price": "tariff_per_mwh", "after": "after_per_mwh", "ageing": "ageing_pct", "aging": "ageing_pct", "degradation_pct": "ageing_pct",
          "curtailment": "curtailment_pct", "inflation": "inflation_pct", "life": "years", "return": "return_pct"}


class StudyError(ValueError):
    pass


@dataclass(frozen=True)
class Knob:
    """An input with a range. ref: ("cost", row), ("quantity", name) or ("input", name of INPUTS)."""
    ref: tuple
    label: str
    value: float
    low: float
    high: float
    shape: str = "triangular"
    drawn: bool = True
    stream: str = ""                       # what names its draws: the same name gives the same draws
    parts: tuple = ()                      # draws it shares with others: ((their name, the share of its variance they are), ...)

    @property
    def is_cost(self) -> bool:
        return self.ref[0] == "cost"


def read_ranges(text, case: cf.Case) -> list:
    """The knobs of a line such as: energy_gwh 140 to 170; tariff_per_mwh -5% to +5%."""
    out = []
    for part in re.split(r"[;\n]", str(text or "")):
        if not part.strip():
            continue
        m = re.fullmatch(r"\s*([a-z_]+)\s*[:=]?\s*([+-]?[\d.]+%?)\s*(?:to|\.\.)\s*([+-]?[\d.]+%?)\s*(triangular|uniform|normal)?\s*", part, re.I)
        name = _ALIAS.get(m[1].lower(), m[1].lower()) if m else None
        if name not in INPUTS:
            raise StudyError(f"The range {part.strip()!r} was not understood. Write for example: energy_gwh 140 to 170; tariff_per_mwh -5% to +5%. The names are: {', '.join(INPUTS)}.")
        if any(k.ref[1] == name for k in out):
            raise StudyError(f"The input {name} has two ranges.")
        attr, per, label, drawn = INPUTS[name]
        now = getattr(case, attr)
        if now is None:
            raise StudyError(f"There is a range for {name}, and no value of its own: give that first.")
        now = float(now) / per
        ends = [now * (1 + float(x[:-1]) / 100) if x.endswith("%") else float(x) for x in (m[2], m[3])]
        if not ends[0] <= now <= ends[1] or ends[0] == ends[1]:
            raise StudyError(f"The range of {name} goes from {ends[0]:g} to {ends[1]:g}, and its value is {now:g}. The value must lie inside.")
        out.append(Knob(("input", name), label, now, *ends, (m[4] or "triangular").lower(), drawn, name))
    return out


def cost_name(table: Table, n: int) -> str:
    i = table.items[n]
    same = sum(1 for x in table.items if x.key == i.key)
    return i.name if same > 1 or i.key not in costs.STANDARD else i.label


def cost_knobs(table: Table, quantities: dict) -> list:
    """The cost items with a range, and the quantities with one that something is priced on."""
    out, used = [], costs.names_used(table)
    for n, i in enumerate(table.items):
        if i.ranged:
            kind = costs.counted_by(i.per)[0]
            out.append(Knob(("cost", n), f"{cost_name(table, n)}, {'in all' if kind == 'all' else i.per if kind in ('percent', 'revenue') else 'times the bill' if kind == 'bill' else 'per ' + i.per}", i.amount, i.low, i.high, i.shape, True, f"cost {n}"))
    for name, q in quantities.items():
        if name in used and q.low is not None and q.high > q.low:
            out.append(Knob(("quantity", name), f"Quantity: {name}, {q.unit or 'number'}", float(q.value), q.low, q.high, "triangular", True, f"quantity {name}"))
    return out


def work_out(table: Table, quantities: dict, case: cf.Case, values: dict | None = None) -> tuple:
    """(flow, measures, case) with some inputs changed: {ref: value or an array of draws}."""
    amounts, q, more = {}, dict(quantities), {}
    for (kind, name), v in (values or {}).items():
        if kind == "cost":
            amounts[name] = v
        elif kind == "quantity":
            q[name] = replace(q[name], value=v)
        else:
            attr, per, _, _ = INPUTS[name]
            more[attr] = int(round(v)) if attr == "life" else v * per
    c = replace(case, **more) if more else case
    bill = costs.price(table, q, amounts)
    if "life" in more:                                                      # a shorter life needs no part replaced after it
        bill.replacements = {y: v for y, v in bill.replacements.items() if y <= c.life}
        c = replace(c, first_years=c.first_years[:c.life])
    f = cf.flows(bill, c)
    return f, cf.measures(f, c), c


def tornado(table: Table, quantities: dict, case: cf.Case, knobs: list) -> list:
    """Each knob at its low and at its high, the rest as given; the widest first."""
    _, base, _ = work_out(table, quantities, case)
    out = []
    for k in knobs:
        a, b = (work_out(table, quantities, case, {k.ref: v})[1] for v in (k.low, k.high))
        row = {"knob": k, "cost": (float(a["cost_of_energy"]), float(b["cost_of_energy"])), "npv": (float(a["npv"]), float(b["npv"])) if base["npv"] is not None else None}
        row["swing"] = abs(row["cost"][1] - row["cost"][0]) / float(base["cost_of_energy"])
        row["npv_swing"] = abs(row["npv"][1] - row["npv"][0]) if row["npv"] else 0.0
        out.append(row)
    return sorted(out, key=lambda r: (-r["npv_swing"], -r["swing"]) if base["npv"] is not None else -r["swing"])


# ---------- drawing ----------

def shaped(z, low, middle, high, shape: str) -> np.ndarray:
    """Draws of a range from standard normal ones: the order is kept, so the links between them are too."""
    z = np.asarray(z, dtype=float)
    if shape == "normal":
        return np.maximum(middle + z * np.where(z < 0, middle - low, high - middle) / Z10, 0.0)
    from scipy.special import ndtr  # noqa: PLC0415
    u = ndtr(z)
    if shape == "uniform":
        return low + u * (high - low)
    turn = (middle - low) / (high - low)
    return np.where(u < turn, low + np.sqrt(u * (high - low) * (middle - low)), high - np.sqrt((1 - u) * (high - low) * (high - middle)))


def normals(stream: str, seed: int, n: int) -> np.ndarray:
    """Standard normal draws that belong to a name: another input more or less does not change them."""
    return np.random.default_rng([int(seed), zlib.crc32(stream.encode("utf-8"))]).standard_normal(n)


def draws(knobs: list, n: int, seed: int, link: float = 0.0) -> dict:
    """{ref: n values} for the knobs that are drawn. link: how far the cost items go together."""
    if not 0 <= link <= 1:
        raise StudyError("The link between the cost items goes from 0 to 1.")
    together = normals("all costs", seed, n) if link > 0 else 0.0
    out = {}
    for k in knobs:
        if k.drawn:
            z = normals(k.stream or str(k.ref), seed, n) if link < 1 or not k.is_cost else 0.0
            if k.is_cost:
                z = np.sqrt(link) * together + np.sqrt(1.0 - link) * z
            elif k.parts:
                z = sum(np.sqrt(w) * normals(name, seed, n) for name, w in k.parts) + np.sqrt(max(0.0, 1.0 - sum(w for _, w in k.parts))) * z
            out[k.ref] = shaped(z, k.low, k.value, k.high, k.shape)
    return out


def quantile(sample, p: float) -> tuple:
    """(the value a share p of the draws lies below, its sampling error of one deviation), from the order of the draws."""
    s = np.sort(np.asarray(sample, dtype=float))
    n, half = s.size, np.sqrt(s.size * p * (1.0 - p))
    at = lambda r: s[int(np.clip(round(r), 0, n - 1))]      # noqa: E731
    return float(np.quantile(s, p)), float(at(p * n + half) - at(p * n - half)) / 2.0


def in_parts(fn, values: dict, n: int) -> list:
    """fn over the draws, a part at a time, so that memory stays small. fn returns a tuple of arrays."""
    parts = [fn({k: v[i:i + CHUNK] for k, v in values.items()}) for i in range(0, n, CHUNK)]
    return [np.concatenate([np.broadcast_to(np.asarray(p[j], dtype=float), (min(CHUNK, n - CHUNK * i),)) for i, p in enumerate(parts)]) for j in range(len(parts[0]))]


def monte_carlo(table: Table, quantities: dict, case: cf.Case, knobs: list, seed: int = 1, link: float = 0.0, most: int = MOST_DRAWS) -> dict:
    """The spread of the cost of energy and of the present value over the ranges."""
    if not any(k.drawn for k in knobs):
        raise StudyError("Nothing has a range to draw from. Give a low and a high to the items you are unsure of.")

    def one(v):
        m = work_out(table, quantities, case, v)[1]
        return (m["cost_of_energy"],) + ((m["npv"],) if m["npv"] is not None else ())
    capital = float(work_out(table, quantities, case)[0].capital.sum())
    n, steps = FIRST_DRAWS, []
    while True:
        got = in_parts(one, draws(knobs, n, seed, link), n)
        levels = [{p: quantile(x, p) for p in (0.1, 0.5, 0.9)} for x in got]
        off = max(100 * e / abs(levels[0][0.5][0]) for _, e in levels[0].values())
        if len(got) > 1:
            off = max(off, max(100 * e / capital for _, e in levels[1].values()))
        steps.append((n, [levels[0][p][0] for p in (0.1, 0.5, 0.9)], off))
        if off <= SETTLED_PCT or n * 2 > most:
            break
        n *= 2
    out = {"draws": n, "settled": off <= SETTLED_PCT, "error_pct": off, "steps": steps, "seed": seed, "link": link, "cost": levels[0], "cost_mean": float(got[0].mean()), "cost_sample": got[0]}
    if len(got) > 1:
        out.update(npv=levels[1], npv_mean=float(got[1].mean()), npv_sample=got[1], below_zero=float((got[1] < 0).mean()))
    return out


# ---------- break-even values and tables ----------

def break_even(table: Table, quantities: dict, case: cf.Case) -> list:
    """For every input: the value at which the present value is zero with the rest as given.
    [{"label", "now", "value" (None when no value does it), "change_pct", "unit"}]"""
    _, base, _ = work_out(table, quantities, case)
    if base["npv"] is None:
        raise StudyError("A break-even value needs a tariff.")
    zero, money = float(base["npv"]), lambda v: float(work_out(table, quantities, case, v)[1]["npv"])
    out = []

    def line(label, now, change, unit=""):
        """change(x): the present value with the input at x times what it is; a straight line in x."""
        slope = (change(1.1) - zero) / 0.1
        x = 1.0 - zero / slope if abs(slope) > 1e-12 * (abs(zero) + 1.0) else None
        x = x if x is not None and x >= 0 else None
        if x is not None and abs(change(x)) > 1e-6 * (abs(zero) + abs(slope)):
            raise StudyError(f"The break-even value of '{label}' does not bring the present value to zero.")
        out.append({"label": label, "now": now, "value": None if x is None else now * x, "change_pct": None if x is None else 100 * (x - 1), "unit": unit})
    whole = [n for n, i in enumerate(table.items) if i.counted and i.group == "capital" and costs.counted_by(i.per)[0] != "percent"]
    line("Capital cost, in all", float(costs.price(table, quantities).capital),
         lambda x: money({("cost", n): x * table.items[n].amount for n in whole}), table.currency)
    line("Energy, GWh a year", float(case.energy_mwh) / 1000.0, lambda x: money({("input", "energy_gwh"): x * float(case.energy_mwh) / 1000.0}), "GWh")
    if case.tariff:
        line("Tariff per MWh", float(case.tariff), lambda x: money({("input", "tariff_per_mwh"): x * float(case.tariff)}), table.currency)
    if case.after and case.contract < case.life:
        line("Price after the tariff, per MWh", float(case.after), lambda x: money({("input", "after_per_mwh"): x * float(case.after)}), table.currency)
    for n, i in enumerate(table.items):
        if i.counted and i.amount > 0:
            kind = costs.counted_by(i.per)[0]
            unit = f"{table.currency} in all" if kind == "all" else i.per if kind in ("percent", "revenue") else "times the bill" if kind == "bill" else f"{table.currency} per {i.per}"
            line(f"{cost_name(table, n)}, {unit}", i.amount, lambda x, n=n, i=i: money({("cost", n): x * i.amount}))
    return out


STEPS = (-20, -10, 0, 10, 20)


def two_way(table: Table, quantities: dict, case: cf.Case) -> dict:
    """The cost of energy by energy and capital, and the present value by tariff and energy, at -20 to +20 %."""
    whole = [n for n, i in enumerate(table.items) if i.counted and i.group == "capital" and costs.counted_by(i.per)[0] != "percent"]
    e = float(case.energy_mwh) / 1000.0
    at = lambda s, key, more: work_out(table, quantities, case, {("input", "energy_gwh"): e * (1 + s / 100), **more})[1][key]      # noqa: E731
    out = {"cost": [[float(at(s, "cost_of_energy", {("cost", n): table.items[n].amount * (1 + k / 100) for n in whole})) for s in STEPS] for k in STEPS]}
    if case.tariff:
        out["npv"] = [[float(at(s, "npv", {("input", "tariff_per_mwh"): float(case.tariff) * (1 + k / 100)})) for s in STEPS] for k in STEPS]
    return out


