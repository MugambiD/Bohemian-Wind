"""The losses of a wind farm as one table that can be read, changed and checked, and the ones that follow the hours.

A loss is a row: what it is (one of the categories below), how much (per cent of the energy that reaches it), and on what
that figure stands:

    calculated       worked out from this farm's own wind, output or limits, by a method that is named
    measured         taken from records of this farm or this turbine
    assumed          a figure somebody chose; the row says who and why
    not considered   nobody looked: counted as nought, and said so

Losses combine by multiplication, each on what the ones before it leave: 3 % and 2.5 % leave 0.97 x 0.975. They are taken
in one stated order (CATEGORIES): what changes the wind at the turbine, what the turbine makes of it, what it is told to
do, whether it stands, the way to the grid, and last the limit of the grid connection, which only cuts what still arrives.
The total does not depend on the order when every loss is a fixed percentage. It does for losses that follow the hours:
power cut by an export limit cannot be lost a second time to a curtailment. So those are taken one after the other through
every record of the series, each as the energy without it less the energy with it, and the loss it would be alone stands
beside it.

Losses that follow the hours (sequence):
- high-wind hysteresis: a turbine stopped at the cut-out speed starts again only below a lower speed. The records in
  between are lost. An hourly mean hides short stops: from hourly records the figure is a lower limit. Where the mast's
  10-minute records are at hand the share is worked out on those (hysteresis_pct), with the farm's own output curve.
- high temperature: a table of air temperature against the highest power the turbine still gives (share of rated).
- curtailment by a schedule: months, hours, wind speed, direction and temperature, and the power still allowed.
- turbine availability that is worse in strong wind (an option and an assumption): the share of a record lost grows with
  its wind speed, by a link of 0 (no link) to 1 or more (in proportion to the wind speed and beyond).
- export limit: one figure, or one for every record.

Degradation d per cent a year over n years, each year on the year before: the mean loss over the life is
1 - (1 - (1 - d)^n) / (n d), the first year whole.

Counted twice (check): a table can hold the same loss in two rows, or hold one the energy has lost already. What is
certain is refused, what is possible is said.

Sources: loss categories after J. C. Y. Lee and M. J. Fields, An overview of wind-energy-production prediction bias,
losses, and uncertainties, Wind Energy Science 6, 311-365, 2021 (doi 10.5194/wes-6-311-2021), which sets out the frame
of the IEC 61400-15 working group. Degradation seen in fleets: I. Staffell and R. Green, Renewable Energy 66, 775-786,
2014 (1.6 % a year, United Kingdom); S. D. Hamilton and others, Joule, 2020 (0.17 to 0.53 % a year over the first ten
years, United States). None of them is a default here.

[COMPLIANCE] A developer's table of losses, most of them assumed. Not an accredited or bankable assessment, and not for
financing decisions. No manufacturer's derating table or curve is shipped: they are the user's to give.
"""
from __future__ import annotations

import csv
import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from .. import jsonout
from . import EnergyError, budget
from .series import Series
from .. import tables

CALCULATED, MEASURED, ASSUMED, NOT_CONSIDERED = "calculated", "measured", "assumed", "not considered"
BASES = (CALCULATED, MEASURED, ASSUMED, NOT_CONSIDERED)
CONSTANT, HOURLY, YEARLY = "constant", "follows the hours", "grows with the years"
TIMES = (CONSTANT, HOURLY, YEARLY)
FORMAT = "bohemian-wind-losses/1"

# key, name: in the order the losses are taken off
CATEGORIES = (
    ("wake_internal", "Wakes inside the farm"), ("wake_external", "Wakes of neighbouring farms"), ("blockage", "Blockage"),
    ("power_curve", "Power curve performance"), ("hysteresis", "High-wind hysteresis"), ("high_temperature", "High-temperature derating"),
    ("icing", "Icing"), ("degradation", "Degradation"), ("noise", "Noise curtailment"), ("flicker", "Shadow flicker curtailment"),
    ("wildlife", "Wildlife curtailment"), ("operational", "Other curtailment"), ("turbine_availability", "Turbine availability"),
    ("bop_availability", "Balance of plant availability"), ("electrical", "Electrical"), ("grid_availability", "Grid availability"),
    ("other", "Other"), ("export_limit", "Grid export limit"))
NAMES = dict(CATEGORIES)
ORDER = {k: i for i, (k, _) in enumerate(CATEGORIES)}
SCHEDULED = ("noise", "flicker", "wildlife", "operational")

GROSS, AFTER_WAKES, NET = "gross", "after wakes", "net"           # what the energy has lost already when the table begins
STARTS = (AFTER_WAKES, GROSS, NET)

# today's table of defaults (budget.DEFAULT_LOSSES), row by row: its category here and what else the row says it holds
TODAY = {"Turbine availability": ("turbine_availability", ()), "Balance of plant availability": ("bop_availability", ()),
         "Grid availability": ("grid_availability", ()), "Electrical efficiency": ("electrical", ()),
         "Power curve adjustment": ("power_curve", ()),
         "Degradation, soiling, temperature and altitude derating": ("degradation", ("high_temperature",)),
         "Operational curtailment": ("operational", ("noise", "flicker", "wildlife"))}
GROUPS = {"availability": "turbine_availability", "electrical": "electrical", "turbine performance": "power_curve",
          "environmental": "degradation", "curtailment": "operational"}


@dataclass
class Item:
    category: str
    item: str
    pct: float | None                       # per cent of the energy that reaches it; None when not considered
    basis: str = ASSUMED
    source: str = ""                        # where the figure comes from, in words
    sigma_pct: float | None = None          # its uncertainty, 1 sigma, in points of the same per cent; None: not stated
    time: str = CONSTANT
    covers: tuple = ()                      # other categories this row holds as well (a lump)

    def as_row(self) -> dict:
        return {**asdict(self), "covers": list(self.covers)}


def item(category, name=None, pct=None, basis=ASSUMED, source="", sigma_pct=None, time=CONSTANT, covers=()) -> Item:
    """One row, checked. A calculated or measured figure must say how or from what; an assumed one, why."""
    key = str(category or "").strip().lower()
    key = next((k for k, n in CATEGORIES if key in (k, n.lower())), key)
    name = str(name or NAMES.get(key, "")).strip()
    if key not in NAMES:
        raise EnergyError(f"'{category}' is not a loss category. The categories are: {', '.join(NAMES)}.")
    basis = str(basis or ASSUMED).strip().lower()
    if basis not in BASES:
        raise EnergyError(f"The loss '{name}' has the basis '{basis}'. Use one of: {', '.join(BASES)}.")
    time = str(time or CONSTANT).strip().lower()
    if time not in TIMES:
        raise EnergyError(f"The loss '{name}' has the time '{time}'. Use one of: {', '.join(TIMES)}.")

    def number(v, what):
        if v is None or str(v).strip() == "":
            return None
        try:
            v = float(v)
        except (TypeError, ValueError):
            raise EnergyError(f"The {what} of '{name}' is not a number.") from None
        if not (math.isfinite(v) and 0.0 <= v < 100.0):
            raise EnergyError(f"The {what} of '{name}' is {v:g} %. Give a figure from 0 to less than 100.")
        return v
    pct, sigma_pct = number(pct, "loss"), number(sigma_pct, "uncertainty")
    if basis == NOT_CONSIDERED:
        if pct:
            raise EnergyError(f"'{name}' says not considered and gives {pct:g} %: it is one or the other.")
        pct = sigma_pct = None
    elif pct is None:
        raise EnergyError(f"The loss '{name}' has no figure. Give a per cent, or the basis 'not considered'.")
    source = str(source or "").strip()
    if basis in (CALCULATED, MEASURED) and not source:
        raise EnergyError(f"The loss '{name}' is called {basis}: say in 'source' how it was {'worked out' if basis == CALCULATED else 'measured'}.")
    if isinstance(covers, str):
        covers = [c for c in re.split(r"[;,]", covers) if c.strip()]
    low = [str(c).strip().lower() for c in covers or ()]
    keys = tuple(next((k for k, n in CATEGORIES if c in (k, n.lower())), c) for c in low)
    bad = [c for c in keys if c not in NAMES]
    if bad:
        raise EnergyError(f"'{name}' covers '{bad[0]}', which is not a loss category.")
    return Item(key, name, pct, basis, source, sigma_pct, time, tuple(c for c in keys if c != key))


def from_budget(losses=None) -> list:
    """Today's table (budget.losses_from: the program's defaults, or a project's own) as items, in its own order."""
    out = []
    for x in budget.losses_from(losses):
        cat, covers = TODAY.get(x.item, (GROUPS.get(x.group.strip().lower(), "other"), ()))
        out.append(item(cat, x.item, x.pct, ASSUMED, x.basis or "no reason given", covers=covers))
    return out


def to_budget(items: list) -> list:
    """The items as rows of today's table, for Layout and energy: only those with a figure."""
    return [{"group": NAMES[i.category], "item": i.item, "pct": i.pct, "basis": f"{i.basis}: {i.source}" if i.source else i.basis} for i in items if i.pct is not None]


# ---------- files ----------

COLUMNS = ("category", "item", "pct", "basis", "source", "sigma_pct", "time", "covers")


def to_csv(items: list, path) -> str:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(COLUMNS)
        for i in items:
            w.writerow([i.category, i.item, "" if i.pct is None else repr(float(i.pct)), i.basis, i.source,
                        "" if i.sigma_pct is None else repr(float(i.sigma_pct)), i.time, ";".join(i.covers)])
    return Path(path).name


def to_json(items: list, path) -> str:
    Path(path).write_text(jsonout.dumps({"format": FORMAT, "order": [k for k, _ in CATEGORIES], "losses": [i.as_row() for i in items]}, indent=1, ensure_ascii=False),
                          encoding="utf-8")
    return Path(path).name


def rows_to_items(rows: list) -> list:
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise EnergyError("The losses must be a table: one row per loss.")
    if not rows:
        return []
    if not any("category" in r for r in rows):
        return from_budget(rows)                                     # a table as Layout and energy keeps it
    unknown = sorted({k for r in rows for k in r if k and k not in COLUMNS})
    if unknown:
        raise EnergyError(f"The loss table has a column '{unknown[0]}' the program does not know. Its columns are: {', '.join(COLUMNS)}.")
    return [item(r.get("category"), r.get("item"), r.get("pct"), r.get("basis") or ASSUMED, r.get("source"), r.get("sigma_pct"), r.get("time"),
                 r.get("covers") or ()) for r in rows]


def read(path) -> list:
    """The items of a CSV or JSON file, as written by to_csv and to_json (or a table as Layout and energy keeps it)."""
    p = Path(path)
    text = tables.text_of(p) if p.suffix.lower() != ".json" else p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".json" or text.lstrip()[:1] in ("{", "["):
        try:
            obj = json.loads(text)
        except ValueError as e:
            raise EnergyError(f"{p.name} is not a table of losses: {e}") from e
        return rows_to_items(obj.get("losses") if isinstance(obj, dict) else obj)
    rows = [{(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(text.splitlines())]
    if not rows:
        raise EnergyError(f"{p.name} holds no loss.")
    return rows_to_items(rows)


# ---------- arithmetic ----------

def factor(items: list) -> float:
    """What the fixed percentages leave, by the program's own rule (budget.loss_factor), row by row as they stand."""
    return budget.loss_factor([{"item": i.item, "pct": i.pct} for i in items if i.pct is not None])


def total_pct(items: list) -> float:
    return 100.0 * (1.0 - factor(items))


def sigma_pct(items: list) -> tuple:
    """(1 sigma of what the losses leave, in per cent of that energy; how many rows with a figure state none). Each
    row's uncertainty is taken on what it leaves, sigma / (1 - loss), and the rows as independent."""
    var, silent = 0.0, 0
    for i in items:
        if i.pct is None:
            continue
        if i.sigma_pct is None:
            silent += 1
            continue
        var += (i.sigma_pct / (1.0 - i.pct / 100.0)) ** 2
    return math.sqrt(var), silent


def in_order(items: list) -> list:
    return sorted(items, key=lambda i: ORDER[i.category])


def waterfall(items: list, energy: float) -> list:
    """The table in the stated order with what each row takes: [{"category", "item", "before", "loss", "after", "pct"}]."""
    out, e = [], float(energy)
    for i in in_order(items):
        if i.pct is None:
            continue
        lost = e * i.pct / 100.0
        out.append({"category": i.category, "item": i.item, "before": e, "loss": lost, "after": e - lost, "pct": i.pct, "basis": i.basis})
        e -= lost
    return out


def not_considered(items: list, dealt_with=()) -> list:
    """The categories nobody looked at: no row, or a row that says so, and not held by a row that covers it."""
    done = {i.category for i in items if i.pct is not None} | {c for i in items if i.pct is not None for c in i.covers} | set(dealt_with)
    return [k for k, _ in CATEGORIES if k not in done]


def degradation_mean_pct(rate_pct_year: float, years: float) -> float:
    """Mean loss over the life, per cent, for a rate each year on the year before, the first year whole."""
    d, n = float(rate_pct_year) / 100.0, int(round(float(years)))
    if not (0.0 <= d < 1.0 and n >= 1):
        raise EnergyError("Degradation needs a rate from 0 to less than 100 % a year and a life of a year or more.")
    return 0.0 if d == 0 else 100.0 * (1.0 - (1.0 - (1.0 - d) ** n) / (n * d))


# ---------- counted twice ----------

REFUSED, LOOK = "refused", "check"
_WORDS = {"hysteresis": r"hysteres|re-?start after high wind|re-?cut-?in", "high_temperature": r"temperature", "degradation": r"degradation|ageing|aging",
          "icing": r"\bicing\b", "noise": r"\bnoise\b", "blockage": r"\bblockage\b", "grid_availability": r"grid (?:outage|availab)|network outage",
          "export_limit": r"export limit|grid curtailment"}
_NOT = re.compile(r"\b(?:not|no|without|excluding|excluded|except|apart from)\b", re.I)


def _mentions(text: str, category: str) -> bool:
    """Whether a row's words name a category, clause by clause: "no icing assumed" names none."""
    pat = _WORDS.get(category)
    return bool(pat) and any(re.search(pat, c, re.I) and not _NOT.search(c) for c in re.split(r"[;,.()]", text or ""))


def check(items: list, *, starts_from: str = AFTER_WAKES, calculated: tuple = (), noise_mode_curve: bool = False,
          neighbours_in_wakes: bool = False, export_zeros: bool = False) -> list:
    """What the table counts twice: [{"level": "refused" | "check", "what", "why"}].

    starts_from: what the energy has lost already. calculated: categories worked out beside the table (from the hours, or
    from a yearly rate). noise_mode_curve: the energy was made with the turbine's quieter power curve.
    neighbours_in_wakes: the neighbours' turbines stood in the wake calculation. export_zeros: the export limit is nought
    in some records because the grid was out."""
    if starts_from not in STARTS:
        raise EnergyError(f"The energy starts from '{starts_from}'. Use one of: {', '.join(STARTS)}.")
    out = []
    on = [i for i in items if i.pct]
    by = {}
    for i in on:
        by.setdefault(i.category, []).append(i)

    def say(level, what, why):
        out.append({"level": level, "what": what, "why": why})
    if starts_from == NET and (on or calculated):
        say(REFUSED, "Every loss of the table", "The energy given is net: every loss has been taken off it. Start from the energy after wakes, or give an empty table.")
    if starts_from != GROSS:
        for i in by.get("wake_internal", []):
            say(REFUSED, i.item, "The energy given is after wakes: the wakes inside the farm have been taken off it. Take this row out, or start from the gross energy.")
    for k, rows in by.items():
        names = [r.item.strip().lower() for r in rows]
        for n in sorted({n for n in names if names.count(n) > 1}):
            say(REFUSED, next(r.item for r in rows if r.item.strip().lower() == n), f"The same loss stands twice under {NAMES[k]}. Keep one row.")
        if len(set(names)) > 1:
            say(LOOK, NAMES[k], "Several rows stand here (" + "; ".join(r.item for r in rows) + "): make sure none holds what another holds.")
    for k in calculated:
        for i in by.get(k, []):
            if i.covers:
                say(LOOK, i.item, f"{NAMES[k]} is worked out as well, and this row holds part of it: lower the row's figure to what else it covers "
                                  f"({', '.join(NAMES[c].lower() for c in i.covers)}).")
            else:
                say(REFUSED, i.item, f"{NAMES[k]} is worked out as well: the table's {i.pct:g} % would take it off a second time. Take this row out, or leave the calculation out.")
    present = set(by) | set(calculated)
    for i in on:
        for c in i.covers:
            if c in present:
                say(LOOK, i.item, f"This row says it holds {NAMES[c].lower()} too, and {NAMES[c].lower()} is taken off on its own as well: lower this row's figure to what is left.")
        for c in _WORDS:
            if c != i.category and c not in i.covers and c in present and _mentions(f"{i.item}. {i.source}", c):
                say(LOOK, i.item, f"The words of this row name {NAMES[c].lower()}, which is also taken off on its own: check that it is not in both.")
    if noise_mode_curve and "noise" in present:
        say(REFUSED, NAMES["noise"], "The energy was made with the turbine's quieter power curve, which holds the noise loss already. Take the noise curtailment out.")
    if neighbours_in_wakes and by.get("wake_external"):
        say(REFUSED, NAMES["wake_external"], "The neighbours' turbines stood in the wake calculation: their wakes are in the energy already. Take this row out.")
    if export_zeros and by.get("grid_availability"):
        say(REFUSED, NAMES["grid_availability"], "The export limit is nought in some records because the grid was out, and the table takes grid outages off as well. "
                                                 "Take the row out, or say that the noughts are orders and not outages.")
    if by.get("export_limit") and "export_limit" not in calculated:
        say(LOOK, by["export_limit"][0].item, "An export limit cuts only what is left after the other losses, so its share changes whenever one of them does. "
                                              "Give the hourly output and the limit in MW to have it worked out.")
    return out


def refuse(findings: list) -> None:
    """Stops at the first certain double count, in words that say what to do."""
    bad = [f for f in findings if f["level"] == REFUSED]
    if bad:
        raise EnergyError("The same loss would be taken off twice. " + " ".join(f"{f['what']}: {f['why']}" for f in bad))


# ---------- losses that follow the hours ----------

def stopped_by_wind(ws, cut_out: float, restart: float) -> np.ndarray:
    """True where a turbine stands because of high wind: from the record that reaches cut-out to the last one before the
    wind is under the restart speed. A gap in the record starts afresh, running: the loss is then a lower limit."""
    ws = np.asarray(ws, dtype=float)
    if not 0 < restart <= cut_out:
        raise EnergyError(f"The restart speed ({restart:g} m/s) must be above nought and not above the cut-out speed ({cut_out:g} m/s).")
    state = np.where(~np.isfinite(ws), -1, np.where(ws >= cut_out, 1, np.where(ws < restart, -1, 0)))    # 1 stop, -1 run, 0 as before
    last = np.maximum.accumulate(np.where(state != 0, np.arange(len(ws)), -1))
    return (last >= 0) & (state[np.maximum(last, 0)] == 1)


def hysteresis_pct(ws, curve: tuple, cut_out: float, restart: float) -> float:
    """The share of the energy lost to stops after high wind, per cent, from wind speeds at the hub in records of any
    length and the farm's output curve (speeds, MW): what the records under cut-out would have given while the turbines
    stood, over what all records under cut-out give."""
    ws = np.asarray(ws, dtype=float)
    give = np.where(np.isfinite(ws) & (ws < cut_out), np.interp(np.nan_to_num(ws), *curve), 0.0)
    if give.sum() <= 0:
        raise EnergyError("The wind records hold no energy: the loss to stops after high wind cannot be worked out.")
    return float(100.0 * give[stopped_by_wind(ws, cut_out, restart)].sum() / give.sum())


def hot_cap(temp, table: list) -> np.ndarray:
    """The highest share of rated power at each air temperature, from (degrees C, per cent of rated) pairs: between two
    rows on the straight line, outside the table the nearest row. No temperature: no limit."""
    pts = sorted((float(t), float(p)) for t, p in table)
    if len(pts) < 2:
        raise EnergyError("A derating table needs at least two rows: a temperature and the power still given, in per cent of rated.")
    if any(not 0.0 <= p <= 100.0 for _, p in pts) or any(a[0] == b[0] for a, b in zip(pts, pts[1:])):
        raise EnergyError("In the derating table every temperature stands once, with a power from 0 to 100 % of rated.")
    temp = np.asarray(temp, dtype=float)
    share = np.interp(np.nan_to_num(temp), [t for t, _ in pts], [p / 100.0 for _, p in pts])
    return np.where(np.isfinite(temp), share, 1.0)


@dataclass
class Rule:
    """One order to turn down or stop: it holds in the records that meet every condition given."""
    name: str
    kind: str = "operational"                # one of SCHEDULED
    months: tuple | None = None
    hours: tuple | None = None               # hours of the day it holds in, as the series counts them
    ws: tuple = (None, None)                 # from (included) to (not included), m/s
    wd: tuple = (None, None)                 # clockwise from, to
    temp: tuple = (None, None)
    max_power_pct: float = 0.0               # of rated: 0 is a stop
    turbines_pct: float = 100.0              # share of the farm's turbines told

    def needs(self) -> list:
        return ([k for k in ("ws", "wd", "temp") if getattr(self, k) != (None, None)]
                + (["month"] if self.months else []) + (["hour"] if self.hours else []))


def span(text, first: int, last: int, open_end: bool = False) -> tuple | None:
    """"4-10", "11-2" (over the turn of the year) or "3;4;5" as a tuple of whole numbers. open_end: the last of a range
    is not in it ("18-6" is from 18:00 to 06:00: the hours 18 to 5)."""
    t = str(text or "").strip()
    if not t:
        return None
    n, out = last - first + 1, []
    for part in re.split(r"[;\s]+", t):
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise EnergyError(f"'{t}' is not understood. Write a range such as {'18-6' if open_end else '4-10'}, or a list such as 3;4;5.")
        a, b = int(m.group(1)), int(m.group(2) or m.group(1))
        if open_end and m.group(2) and b == last + 1:
            b = first
        if not (first <= a <= last and first <= b <= last):
            raise EnergyError(f"'{t}' goes outside {first} to {last}.")
        if m.group(2) is None:
            out.append(a)
            continue
        steps = (b - a) % n + (0 if open_end else 1)
        out += [first + (a - first + j) % n for j in range(steps or n)]
    return tuple(sorted(set(out)))


RULE_COLUMNS = ("name", "kind", "months", "hours", "ws_from", "ws_to", "wd_from", "wd_to", "temp_from", "temp_to", "max_power_pct", "turbines_pct")


def read_rules(path) -> list:
    """Curtailment orders from a CSV with the columns of RULE_COLUMNS; an empty cell is no condition."""
    p = Path(path)
    rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(tables.text_of(p).splitlines())]
    if not rows:
        raise EnergyError(f"{p.name} holds no curtailment order.")
    unknown = sorted(set(rows[0]) - set(RULE_COLUMNS))
    if unknown:
        raise EnergyError(f"{p.name} has a column '{unknown[0]}' the program does not know. Its columns are: {', '.join(RULE_COLUMNS)}.")
    out = []
    for n, r in enumerate(rows, 1):
        def num(k, lo=-1e9, hi=1e9, default=None):
            if not r.get(k):
                return default
            try:
                v = float(r[k])
            except ValueError:
                raise EnergyError(f"{p.name}, order {n}: {k} is not a number.") from None
            if not lo <= v <= hi:
                raise EnergyError(f"{p.name}, order {n}: {k} must be from {lo:g} to {hi:g}.")
            return v
        kind = (r.get("kind") or "operational").lower()
        if kind not in SCHEDULED:
            raise EnergyError(f"{p.name}, order {n}: the kind '{kind}' is not one of {', '.join(SCHEDULED)}.")
        rule = Rule(r.get("name") or f"Order {n}", kind, span(r.get("months"), 1, 12), span(r.get("hours"), 0, 23, open_end=True),
                    (num("ws_from", 0), num("ws_to", 0)), (num("wd_from", 0, 360), num("wd_to", 0, 360)), (num("temp_from"), num("temp_to")),
                    num("max_power_pct", 0, 100, 0.0), num("turbines_pct", 0, 100, 100.0))
        if (rule.wd[0] is None) != (rule.wd[1] is None):
            raise EnergyError(f"{p.name}, order {n}: a direction needs both wd_from and wd_to.")
        if not rule.needs():
            raise EnergyError(f"{p.name}, order {n}: no condition at all: it would hold every hour of the year.")
        out.append(rule)
    return out


def _within(v, lo, hi):
    return (np.ones(len(v), bool) if lo is None else v >= lo) & (np.ones(len(v), bool) if hi is None else v < hi)


def rule_hours(rule: Rule, s: Series) -> tuple:
    """(records in which the order holds, records that could not be judged because a value is missing)."""
    names = {"ws": "wind speed", "wd": "wind direction", "temp": "air temperature", "month": "month", "hour": "hour of the day"}
    for k in rule.needs():
        if getattr(s, k) is None:
            raise EnergyError(f"The order '{rule.name}' needs the {names[k]} of every record, and the series has none.")
    n = len(s.mw)
    on, blind = np.ones(n, bool), np.zeros(n, bool)
    if rule.months:
        on &= np.isin(s.month, rule.months)
    if rule.hours:
        on &= np.isin(s.hour, rule.hours)
    for k in ("ws", "temp"):
        lo, hi = getattr(rule, k)
        if (lo, hi) != (None, None):
            v = getattr(s, k)
            blind |= ~np.isfinite(v)
            on &= np.isfinite(v) & _within(np.nan_to_num(v), lo, hi)
    if rule.wd != (None, None):
        lo, hi = rule.wd
        blind |= ~np.isfinite(s.wd)
        on &= np.isfinite(s.wd) & (((np.nan_to_num(s.wd) - lo) % 360.0) <= ((hi - lo) % 360.0 if hi - lo != 360 else 360.0))
    return on, blind


def _outage_weight(ws, link: float) -> np.ndarray:
    """How much of the average outage falls in each record: mean 1 over the records, growing with the wind speed."""
    ok = np.isfinite(ws)
    w = np.ones(len(ws))
    w[ok] = np.maximum(0.0, 1.0 + link * (ws[ok] / ws[ok].mean() - 1.0))
    w[ok] /= w[ok].mean()
    return w


@dataclass
class Timed:
    """What to work out from the records, beside the table's fixed percentages."""
    cut_out: float | None = None
    restart: float | None = None
    hysteresis: tuple | None = None              # (per cent, in words) worked out on finer records than the series
    derating: list | None = None
    rules: list = field(default_factory=list)
    outage_wind_link: float = 0.0
    export_limit_mw: object = None               # a figure, or one a record

    def categories(self) -> tuple:
        return tuple(k for k in NAMES if (k == "hysteresis" and (self.restart is not None or self.hysteresis is not None)) or (k == "high_temperature" and self.derating)
                     or (k in SCHEDULED and any(r.kind == k for r in self.rules)) or (k == "export_limit" and self.export_limit_mw is not None))


def sequence(s: Series, items: list, timed: Timed, capacity_mw: float) -> dict:
    """Every loss taken off the series one after the other, in the stated order. Returns the rows with their energy
    before, lost and after (MWh over the records), the loss each would be alone, and the series that is left."""
    mw0 = np.array(s.mw, dtype=float)
    ok = np.isfinite(mw0)
    if capacity_mw <= 0 or np.nanmax(mw0) > capacity_mw * 1.001:
        raise EnergyError(f"The series goes up to {np.nanmax(mw0):.1f} MW, above the capacity given ({capacity_mw:g} MW).")
    start = s.mwh(mw0)
    if start <= 0:
        raise EnergyError("The series holds no energy.")
    mw, rows, cautions = mw0.copy(), [], []

    def take(category, name, fn, basis, source, time=HOURLY):
        """fn(output) -> output with the loss taken off."""
        nonlocal mw
        before, after = s.mwh(mw), fn(mw)
        lost = before - s.mwh(after)
        alone = 100.0 * (1.0 - s.mwh(fn(mw0)) / start)
        rows.append({"category": category, "item": name, "basis": basis, "source": source, "time": time, "before": before, "loss": lost, "after": before - lost,
                     "pct": 100.0 * lost / before if before > 0 else 0.0, "alone_pct": alone,
                     "records": int((ok & (np.nan_to_num(mw) - np.nan_to_num(after) > 1e-9)).sum())})
        mw = after

    def wind(what):
        if s.ws is None:
            raise EnergyError(f"{what} needs the wind speed of every record, and the series has none.")
        return s.ws
    fine = f"{s.step_h * 60:g}-minute" if s.step_h < 1 else "hourly" if abs(s.step_h - 1) < 1e-9 else f"{s.step_h:g}-hour"
    for key, name in CATEGORIES:
        if key == "hysteresis" and timed.hysteresis is not None:
            take(key, name, lambda p, f=timed.hysteresis[0] / 100.0: p * (1.0 - f), CALCULATED, timed.hysteresis[1])
        elif key == "hysteresis" and timed.restart is not None:
            cut = timed.cut_out or 25.0
            down = stopped_by_wind(wind("High-wind hysteresis"), cut, timed.restart)
            take(key, name, lambda p, d=down: np.where(d, np.where(np.isfinite(p), 0.0, p), p), CALCULATED,
                 f"stop at {cut:g} m/s, start again below {timed.restart:g} m/s, on {fine} records")
            if s.step_h >= 1:
                cautions.append("High-wind hysteresis is worked out on hourly means, which hide short gusts past cut-out: the figure is a lower limit.")
        if key == "high_temperature" and timed.derating:
            if s.temp is None:
                raise EnergyError("High-temperature derating needs the air temperature of every record, and the series has none.")
            cap = hot_cap(s.temp, timed.derating) * capacity_mw
            take(key, name, lambda p, c=cap: np.minimum(p, c), CALCULATED, f"{len(timed.derating)}-row table of temperature against highest power, on {fine} records")
            blind = int((ok & ~np.isfinite(s.temp)).sum())
            if blind:
                cautions.append(f"{blind:,} records have no air temperature: no derating was taken off them.")
        for r in [r for r in timed.rules if r.kind == key]:
            on, blind = rule_hours(r, s)
            cap, share = r.max_power_pct / 100.0 * capacity_mw, r.turbines_pct / 100.0
            take(key, r.name, lambda p, o=on, c=cap, f=share: np.where(o, (1 - f) * p + np.minimum(f * p, f * c), p), CALCULATED,
                 f"order held in {int((on & ok).sum()):,} records; {'stopped' if not r.max_power_pct else f'at most {r.max_power_pct:g} % of rated'}"
                 + (f", {r.turbines_pct:g} % of the turbines" if r.turbines_pct < 100 else ""))
            if (blind & ok).any():
                cautions.append(f"'{r.name}': {int((blind & ok).sum()):,} records miss a value the order needs, and were taken as outside it.")
        for i in [i for i in items if i.category == key and i.pct is not None]:
            f = i.pct / 100.0
            if key == "turbine_availability" and timed.outage_wind_link:
                w = _outage_weight(wind("Availability that follows the wind"), timed.outage_wind_link)
                take(key, i.item, lambda p, f=f, w=w: p * (1.0 - np.minimum(f * w, 1.0)), ASSUMED,
                     f"{i.pct:g} % of the time, more of it in strong wind (link {timed.outage_wind_link:g}, an assumption); {i.source}")
            else:
                take(key, i.item, lambda p, f=f: p * (1.0 - f), i.basis, i.source, i.time)
        if key == "export_limit" and timed.export_limit_mw is not None:
            lim = np.broadcast_to(np.asarray(timed.export_limit_mw, dtype=float), mw.shape)
            if not (np.isfinite(lim).all() and (lim >= 0).all()):
                raise EnergyError("The export limit must be a figure of nought or more for every record.")
            take(key, name, lambda p, c=lim: np.minimum(p, c), CALCULATED,
                 f"at most {float(lim[0]):g} MW" if np.ndim(timed.export_limit_mw) == 0 else f"a limit for every record, {lim.min():g} to {lim.max():g} MW")
    end = s.mwh(mw)
    return {"rows": rows, "start_mwh": start, "end_mwh": end, "total_pct": 100.0 * (1.0 - end / start), "mw": mw, "cautions": cautions,
            "records": int(ok.sum()), "step_h": s.step_h}
