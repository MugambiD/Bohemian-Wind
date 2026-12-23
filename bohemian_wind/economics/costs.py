"""What a project costs: a table of the developer's own items, and what each one comes to for a project of a given size.

An item is an amount with what it is counted by: in all, per turbine, per MW, per square metre of rotor, per kilometre
of road, per cubic metre of anything in a bill of quantities, a per cent of the capital or of another item, a per cent
of the revenue, per MWh. The amount times the quantity is the cost. Each item says what it rests on (a quote, an
estimate, an assumption), its source and date, and the low and high the developer believes in.

  groups         capital (before operation starts), yearly (while it runs), replacement (in the years given), end
                 (taking the wind farm down, and what is left to sell)
  % of capital   for a capital item (a contingency): of the capital items that are amounts themselves, so that no
                 percentage is taken of another. For every other item: of the whole capital
  not considered an item without an amount is listed as not considered. It is never taken as zero in silence

The program holds no price list: the file it writes for a new table has every item and no amount.

[COMPLIANCE] The costs are the user's, and unchecked. A developer's comparison of options from the user's own figures:
not a financial model for a lender, and not for financing decisions.
"""
from __future__ import annotations

import csv
import io
import json
import math
import re
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from .. import tables

GROUPS = ("capital", "yearly", "replacement", "end")
GROUP_NAMES = {"capital": "Capital cost", "yearly": "Yearly cost", "replacement": "Replacements", "end": "At the end"}
QUOTE, ESTIMATE, ASSUMED, INSIDE, NOT = "quote", "estimate", "assumed", "in another item", "not considered"
BASES = (QUOTE, ESTIMATE, ASSUMED, INSIDE, NOT)
SHAPES = ("triangular", "uniform", "normal")
FORMAT = "bohemian-wind costs 1"
COLUMNS = ("item", "group", "description", "amount", "per", "years", "basis", "source", "date", "low", "high", "shape", "alternative", "currency", "price_year")

# key: (group, name on the screen, the unit written in an empty table)
STANDARD = {
    "turbines": ("capital", "Turbine supply", "MW"), "transport": ("capital", "Transport and erection", "turbine"),
    "foundations": ("capital", "Foundations", "turbine"), "roads": ("capital", "Roads", "km of road"), "pads": ("capital", "Crane pads", "turbine"),
    "collector": ("capital", "Collector network", "km of cable"), "substation": ("capital", "Substation", "in all"),
    "export_line": ("capital", "Export line", "km of line"), "grid_connection": ("capital", "Grid connection", "in all"),
    "land_purchase": ("capital", "Land purchase", "in all"), "development": ("capital", "Development before construction", "in all"),
    "owners_costs": ("capital", "Owner's costs", "% of capital"), "contingency": ("capital", "Contingency", "% of capital"),
    "om_fixed": ("yearly", "Operation and maintenance, fixed", "MW"), "om_variable": ("yearly", "Operation and maintenance, per MWh", "MWh"),
    "land_rent": ("yearly", "Land rent", "turbine"), "insurance": ("yearly", "Insurance", "% of capital"),
    "grid_charges": ("yearly", "Grid charges", "in all"), "community": ("yearly", "Community payments", "% of revenue"),
    "replacements": ("replacement", "Replacements", "turbine"),
    "decommissioning": ("end", "Decommissioning", "turbine"), "residual": ("end", "Residual value", "in all"),
}
RESIDUAL = "residual"                      # the one row that is money coming in
_ALIAS = {"turbine supply": "turbines", "turbine": "turbines", "transport and erection": "transport", "erection": "transport", "foundation": "foundations",
          "road": "roads", "access roads": "roads", "crane pads": "pads", "pad": "pads", "collector network": "collector", "cables": "collector",
          "export line": "export_line", "grid line": "export_line", "grid connection": "grid_connection", "land purchase": "land_purchase",
          "development before construction": "development", "owner's costs": "owners_costs", "owners costs": "owners_costs",
          "operation and maintenance, fixed": "om_fixed", "operation and maintenance, per mwh": "om_variable", "land rent": "land_rent", "grid charges": "grid_charges",
          "community payments": "community", "replacement": "replacements", "residual value": "residual"}

# quantities: the name a price can be counted by, and the other names a bill may use for it
QUANTITY_ALIAS = {"turbines": "turbine", "wtg": "turbine", "capacity": "MW", "capacity_mw": "MW", "mw": "MW", "roads": "road", "access road": "road", "access roads": "road",
                  "cables": "cable", "collector": "cable", "collector cable": "cable", "collector cables": "cable", "export line": "line", "grid line": "line",
                  "overhead line": "line", "land area": "land", "rotor": "rotor", "rotor area": "rotor"}
BILL_PARTS = {"roads": "roads", "pads": "crane pads", "foundations": "foundations"}      # the part of a priced bill behind an item
COUNTS = ("no", "no.", "nr", "pcs", "piece", "pieces", "each", "ea", "units", "unit", "count", "-")
_SCALE = {"m": ("length", 1.0), "km": ("length", 1000.0), "m2": ("area", 1.0), "ha": ("area", 1e4), "km2": ("area", 1e6), "m3": ("volume", 1.0),
          "kg": ("mass", 1.0), "t": ("mass", 1000.0), "mw": ("power", 1.0), "kw": ("power", 1e-3), "gwh": ("energy", 1000.0), "mwh": ("energy", 1.0)}


class CostTableError(ValueError):
    """A problem in the table that the user can put right; the message says how."""


@dataclass(frozen=True)
class Item:
    key: str                               # one of STANDARD, or the user's own name
    group: str
    amount: float | None = None
    per: str = "in all"
    basis: str = ASSUMED
    description: str = ""
    years: str = ""
    source: str = ""
    date: str = ""
    low: float | None = None
    high: float | None = None
    shape: str = "triangular"
    alternative: str = ""                  # the alternatives this row belongs to, with semicolons; empty: all of them

    @property
    def label(self) -> str:
        return STANDARD[self.key][1] if self.key in STANDARD else self.key

    @property
    def name(self) -> str:
        return self.label + (f" ({self.description})" if self.description else "")

    @property
    def alternatives(self) -> list:
        return [x.strip() for x in self.alternative.split(";") if x.strip()]

    def belongs(self, name: str) -> bool:
        return not self.alternatives or name in self.alternatives

    @property
    def counted(self) -> bool:
        return self.amount is not None

    @property
    def ranged(self) -> bool:
        return self.counted and self.low is not None and self.high is not None and self.high > self.low


@dataclass(frozen=True)
class Quantity:
    name: str
    value: float                           # or an array: one value a draw
    unit: str = ""
    source: str = ""
    low: float | None = None               # the range of a quantity that is itself uncertain (earthworks, a route)
    high: float | None = None


@dataclass
class Table:
    items: list
    currency: str = "USD"
    price_year: int | None = None
    notes: list = field(default_factory=list)


# ---------- reading ----------

def number(v, where: str, comma_decimal: bool = False) -> float | None:
    """A typed amount. 1,400,000 and 1 400 000 are read; a comma or a point that could be either is refused, never guessed."""
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        if not math.isfinite(v):
            raise CostTableError(f"{where}: {v!r} is not a number.")
        return float(v)
    s = re.sub(r"[\s\u00a0\u202f'’_]", "", str(v))
    if not s:
        return None
    bad = CostTableError(f"{where}: {str(v).strip()!r} is not a number. Write it with digits only, for example 1400000 or 0.5.")
    if re.fullmatch(r"[+-]?\d*\.?\d+(e[+-]?\d+)?|[+-]?\d+\.", s, re.I):
        if comma_decimal and re.fullmatch(r"[+-]?[1-9]\d{0,2}\.\d{3}", s):
            raise CostTableError(f"{where}: {s!r} can be read in two ways. Write {s.replace('.', '')}, or {s}0 when it is a decimal.")
        return float(s)
    if "," in s and "." in s:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        s2 = s.replace("." if dec == "," else ",", "").replace(",", ".")
        groups = re.split(r"[.,]", s.lstrip("+-"))[1:-1]
        if s.count(dec) != 1 or any(len(g) != 3 for g in groups) or not re.fullmatch(r"[+-]?\d+\.\d*", s2):
            raise bad
        return float(s2)
    if re.fullmatch(r"[+-]?[1-9]\d{0,2}(,\d{3})+", s):
        if s.count(",") == 1 and comma_decimal:
            raise CostTableError(f"{where}: {s!r} can be read in two ways. Write {s.replace(',', '')}, or {s}0 when it is a decimal.")
        return float(s.replace(",", ""))
    if re.fullmatch(r"[+-]?[1-9]\d{0,2}(\.\d{3}){2,}", s):
        return float(s.replace(".", ""))
    if re.fullmatch(r"[+-]?\d*,\d+", s):
        return float(s.replace(",", "."))
    raise bad


def _bound(v, amount, where: str, comma: bool):
    """A low or a high: an amount in the item's own unit, or a change such as -10% or +20%."""
    s = str(v if v is not None else "").strip()
    if s.endswith("%"):
        if amount is None:
            raise CostTableError(f"{where}: a change in per cent needs an amount.")
        return amount * (1.0 + number(s[:-1], where, comma) / 100.0)
    return number(v, where, comma)


def years_of(text: str, group: str, where: str = "") -> list | tuple | None:
    """capital: [0] or [-2, -1, 0] (0 is the last year of construction). replacement: the years of operation it falls
    in. yearly: (first, last) with None for no end. Nothing written: None."""
    s = str(text or "").strip().lower().replace("–", "-").replace("years", "").replace("year", "").strip()
    if not s:
        return None
    hint = " Write one year, several with a semicolon (12; 20)" + (", or a span in words (1 to 5; 6 on)." if group == "yearly" else ".")
    if group == "yearly":
        m = re.fullmatch(r"(\d+)\s*(?:to|-)\s*(\d+)", s) or re.fullmatch(r"(\d+)\s*(?:on|onwards|to|-|\+)", s) or re.fullmatch(r"(\d+)", s)
        if not m:
            raise CostTableError(f"{where}: the years {text!r} were not understood (a spreadsheet may have turned a span into a date).{hint}")
        first = int(m[1])
        last = int(m[2]) if m.re.groups > 1 else (first if m.re.pattern == r"(\d+)" else None)
        if first < 1 or (last is not None and last < first):
            raise CostTableError(f"{where}: the years {text!r} of a yearly cost start at 1 and go forward.")
        return first, last
    try:
        got = [int(x) for x in re.split(r"[;,\s]+", s) if x]
    except ValueError:
        raise CostTableError(f"{where}: the years {text!r} were not understood.{hint}") from None
    if group == "capital" and any(y > 0 for y in got):
        raise CostTableError(f"{where}: a capital item is spent in year 0 (the last year of construction) or before it (-1, -2), not in year {max(got)}. Money spent later is a replacement.")
    if group == "replacement" and any(y < 1 for y in got):
        raise CostTableError(f"{where}: a replacement falls in a year of operation, 1 or later.")
    if len(set(got)) != len(got):
        raise CostTableError(f"{where}: the same year is written twice in {text!r}.")
    return got


def counted_by(per: str, where: str = "") -> tuple:
    """What an amount is counted by: ("all",), ("mwh",), ("revenue",), ("percent", item or ""), ("bill", part or "") or
    ("quantity", name, unit)."""
    s = re.sub(r"\s+", " ", str(per or "").strip()).replace("²", "2").replace("³", "3")
    s = re.sub(r"^(per|a|an|/)\s+", "", s, flags=re.I)
    s = re.sub(r"\s*(,|and|per|a|/)\s*(year|yr|annum)$", "", s, flags=re.I)
    low = s.lower()
    if low in ("", "in all", "all", "total", "lump sum", "sum", "year", "yr", "project"):
        return ("all",)
    if low == "mwh":
        return ("mwh",)
    m = re.fullmatch(r"(?:times )?(?:the )?bill(?: of)?(?: (.+))?", low)
    if m and m[1] != "quantities":
        return ("bill", m[1] or "")
    m = re.fullmatch(r"(?:%|per cent|percent)(?: of)?(?: the)?(?: (.+))?", low)
    if m:
        of = m[1] or "capital"
        if of in ("revenue", "income", "sales"):
            return ("revenue",)
        return ("percent", "" if of in ("capital", "capital cost", "capex") else item_key(of))
    if low in ("turbine", "wtg"):
        return ("quantity", "turbine", "")
    if low == "mw":
        return ("quantity", "MW", "MW")
    if low in ("m2 rotor", "m2 of rotor", "rotor m2", "square metre of rotor"):
        return ("quantity", "rotor", "m2")
    m = re.fullmatch(r"(\S+)(?: of)? (.+)", low)
    if m and m[1] in _SCALE:
        return ("quantity", quantity_name(m[2]), m[1])
    if re.fullmatch(r"[^\d%]+", low) and low not in _SCALE:
        return ("quantity", quantity_name(low), "")
    raise CostTableError(f"{where}: 'per {per}' was not understood. Write: in all, turbine, MW, m2 rotor, km of road, m3 of concrete (a quantity by its unit and name), "
                         "MWh, bill (times your priced bill of quantities), % of capital, % of turbines (another item), % of revenue.")


def item_key(name: str) -> str:
    s = re.sub(r"\s+", " ", str(name or "").strip())
    low = s.lower()
    return low if low in STANDARD else _ALIAS.get(low) or (low.replace(" ", "_") if low.replace(" ", "_") in STANDARD else s)


def quantity_name(name: str) -> str:
    low = re.sub(r"[\s_]+", " ", str(name or "").strip().lower())
    return QUANTITY_ALIAS.get(low) or QUANTITY_ALIAS.get(low.replace(" ", "_")) or low


def make(raw: dict, where: str = "", comma: bool = False) -> Item:
    """One row of the table, checked."""
    said = str(raw.get("item") or raw.get("key") or "").strip()
    where = where or f"'{said}'"
    if not said:
        raise CostTableError(f"{where}: the item has no name.")
    key, group = item_key(said), str(raw.get("group") or "").strip().lower()
    if key in STANDARD:
        own = STANDARD[key][0]
        if group and group != own:
            raise CostTableError(f"{where}: '{STANDARD[key][1]}' belongs to the group '{own}', not '{group}'. Give a cost of another group a name of its own.")
        group = own
    if group not in GROUPS:
        raise CostTableError(f"{where}: '{said}' is not one of the program's items, so say its group: {', '.join(GROUPS)}." if not group
                             else f"{where}: the group {group!r} is not one of {', '.join(GROUPS)}.")
    amount = number(raw.get("amount"), f"{where}, amount", comma)
    basis = str(raw.get("basis") or "").strip().lower()
    basis = {"quoted": QUOTE, "offer": QUOTE, "assumption": ASSUMED, "estimated": ESTIMATE, "inside another item": INSIDE, "included": INSIDE,
             "included in another item": INSIDE, "none": NOT, "missing": NOT}.get(basis, basis)
    if basis and basis not in BASES:
        raise CostTableError(f"{where}: the basis {basis!r} is not one of: {', '.join(BASES)}.")
    description = str(raw.get("description") or "").strip()
    if amount is None:
        basis = basis if basis == INSIDE else NOT
        if basis == INSIDE and not (description or str(raw.get("source") or "").strip()):
            raise CostTableError(f"{where}: it is inside another item: say which one in the description.")
    elif basis in (NOT, INSIDE):
        raise CostTableError(f"{where}: it has an amount, and its basis says '{basis}'. Take one of the two out.")
    if amount is not None and amount < 0:
        raise CostTableError(f"{where}: a cost cannot be below zero. What the wind farm can be sold for at the end is the item 'residual'.")
    per = str(raw.get("per") or "").strip() or (STANDARD[key][2] if key in STANDARD and amount is None else "in all")
    kind = counted_by(per, where)
    if kind[0] in ("mwh", "revenue") and group != "yearly":
        raise CostTableError(f"{where}: only a yearly cost can be counted per MWh or by the revenue.")
    if kind[0] == "percent" and kind[1].lower() == key.lower():
        raise CostTableError(f"{where}: an item cannot be a per cent of itself.")
    low, high = _bound(raw.get("low"), amount, f"{where}, low", comma), _bound(raw.get("high"), amount, f"{where}, high", comma)
    if (low is None) != (high is None):
        raise CostTableError(f"{where}: give both the low and the high, or neither.")
    if low is not None and amount is None:
        raise CostTableError(f"{where}: it has a low and a high and no amount.")
    if low is not None and not (0 <= low <= amount <= high):
        raise CostTableError(f"{where}: the amount ({amount:g}) must lie between the low ({low:g}) and the high ({high:g}), and none can be below zero.")
    shape = str(raw.get("shape") or "").strip().lower() or "triangular"
    if shape not in SHAPES:
        raise CostTableError(f"{where}: the shape {shape!r} is not one of: {', '.join(SHAPES)}.")
    years = str(raw.get("years") or "").strip()
    when = years_of(years, group, where)
    if group == "replacement" and amount is not None and not when:
        raise CostTableError(f"{where}: say in which years of operation it is replaced, for example 12 or 10; 20.")
    if group == "end" and years:
        raise CostTableError(f"{where}: what comes at the end falls in the last year of operation. Leave its years empty.")
    return Item(key, group, amount, per, basis or ASSUMED, description, years, str(raw.get("source") or "").strip(), str(raw.get("date") or "").strip(), low, high, shape,
                str(raw.get("alternative") or "").strip())


def text_of(path) -> str:
    """A text file as a spreadsheet writes it: UTF-8 with or without its mark, or the old Windows code page."""
    if Path(path).suffix.lower() in tables.WORKBOOKS:
        return tables.text_of(path)
    b = Path(path).read_bytes()
    if b[:2] == b"PK":
        raise CostTableError(f"{Path(path).name} is a spreadsheet file. Save it as CSV and give that.")
    if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return b.decode("utf-16", errors="replace")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    raise CostTableError(f"{Path(path).name} is not a text file. Save the table as CSV (UTF-8).")


def rows_of(text: str, name: str) -> tuple:
    """(rows as dicts with lower-case names, whether the file writes a comma for the decimal point)."""
    kept = [(n, ln) for n, ln in enumerate(text.splitlines(), 1) if ln.strip() and not ln.lstrip().startswith("#")]
    if not kept:
        raise CostTableError(f"{name} is empty.")
    lines = [ln for _, ln in kept]
    sep = max(";\t,", key=lines[0].count)
    if not lines[0].count(sep):
        raise CostTableError(f"{name} has one column only: is it a CSV file with a line of headings?")
    reader = csv.reader(io.StringIO("\n".join(lines)), delimiter=sep)
    keys = [re.sub(r"[\s_]+", "_", h.strip().lower()) for h in next(reader)]
    out = []
    for r in reader:
        n = kept[min(reader.line_num, len(kept)) - 1][0]                     # the line in the file as the user sees it
        if len(r) > len(keys) and any(c.strip() for c in r[len(keys):]):
            raise CostTableError(f"{name}, line {n}: it has more cells than there are headings. A comma inside a text or a number needs quotes round the cell.")
        d = {k: (r[i].strip() if i < len(r) else "") for i, k in enumerate(keys)}
        if any(d.values()):
            out.append({**d, "_line": n})
    return out, sep != ","


def read(path) -> Table:
    """A cost table from CSV or JSON."""
    path = Path(path)
    text = text_of(path)
    if path.suffix.lower() == ".json" or text.lstrip().startswith("{"):
        try:
            d = json.loads(text)
            raws, comma = [{**r, "currency": d.get("currency"), "price_year": d.get("price_year"), "_line": f"item {i}"} for i, r in enumerate(d["items"], 1)], False
        except (ValueError, KeyError, TypeError) as e:
            raise CostTableError(f"{path.name} is not a cost table in JSON: {e}.") from None
    else:
        raws, comma = rows_of(text, path.name)
        if raws and "item" not in raws[0]:
            raise CostTableError(f"{path.name} has no column 'item'. A cost table has the columns {', '.join(COLUMNS[:12])}.")
    if not raws:
        raise CostTableError(f"{path.name} holds no items.")
    unknown = [k for k in raws[0] if k and k not in COLUMNS and k not in ("_line", "note", "notes", "key", "")]
    items, currencies, price_years = [], [], []
    for r in raws:
        where = f"{path.name}, {r['_line'] if isinstance(r['_line'], str) else 'line %d' % r['_line']}"
        items.append(make(r, f"{where} ({r.get('item') or 'no name'})", comma))
        if items[-1].counted or str(r.get("currency") or "").strip():
            cur = str(r.get("currency") or "").strip().upper()
            if cur and cur not in currencies:
                currencies.append(cur)
        y = number(r.get("price_year"), f"{where}, price year")
        if y is not None and items[-1].counted and y not in price_years:
            price_years.append(y)
    if len(currencies) > 1:
        raise CostTableError(f"{path.name} mixes {' and '.join(currencies)}. The program converts no currencies: bring every amount to one, at a rate you choose, and say so in the source.")
    if len(price_years) > 1:
        raise CostTableError(f"{path.name} mixes prices of {' and '.join('%d' % y for y in sorted(price_years))}. Bring them to one year first, and say so in the source.")
    if price_years and not 1950 <= price_years[0] <= 2200:
        raise CostTableError(f"{path.name}: the price year {price_years[0]:g} is not a year.")
    notes = [f"Columns that were not used: {', '.join(unknown)}."] if unknown else []
    seen, twice = set(), []
    for r in raws:
        same = tuple(sorted((k, str(v)) for k, v in r.items() if k != "_line"))
        if same in seen and str(r.get("amount") or "").strip():
            twice.append(str(r.get("item")))
        seen.add(same)
    if twice:
        notes.append(f"{len(twice)} row{'s stand' if len(twice) > 1 else ' stands'} in the table twice, letter for letter ({', '.join(dict.fromkeys(twice))}), and {'are' if len(twice) > 1 else 'is'} counted twice. Take one out if that was not meant.")
    return Table(items, currencies[0] if currencies else "USD", int(price_years[0]) if price_years else None,
                 notes + ([] if currencies else ["The table names no currency: USD is written beside the amounts."]))


def write_csv(table: Table, path) -> str:
    path = Path(path)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(COLUMNS)
        num = lambda v: "" if v is None else repr(v) if v != int(v) else str(int(v))      # noqa: E731
        for i in table.items:
            w.writerow([i.key, i.group, i.description, num(i.amount), i.per, i.years, i.basis, i.source, i.date, num(i.low), num(i.high), i.shape if i.ranged else "",
                        i.alternative, table.currency, table.price_year or ""])
    return path.name


def write_json(table: Table, path) -> str:
    path = Path(path)
    items = [{("item" if k == "key" else k): v for k, v in asdict(i).items() if v not in (None, "")} for i in table.items]
    path.write_text(json.dumps({"format": FORMAT, "currency": table.currency, "price_year": table.price_year, "items": items}, indent=1, ensure_ascii=False), encoding="utf-8")
    return path.name


def empty(currency: str = "", price_year: int | None = None) -> Table:
    """Every item the program knows, with a unit to start from and no amount."""
    return Table([Item(k, g, None, per, NOT) for k, (g, _, per) in STANDARD.items()], currency, price_year)


# ---------- quantities ----------

def quantity_map(rows: list) -> dict:
    """{name: Quantity}. Rows of one file with the same name and unit are added up."""
    out: dict = {}
    for q in rows:
        name = quantity_name(q.name)
        unit = re.sub(r"²", "2", re.sub(r"³", "3", q.unit.strip()))
        unit = "" if name == "turbine" or unit.lower() in COUNTS else unit
        had = out.get(name)
        if had is None:
            out[name] = Quantity(name, float(q.value), unit, q.source, q.low, q.high)
            continue
        f = _factor(unit, had.unit, name)
        ends = [None, None]
        if any(v is not None for v in (had.low, q.low)):       # the ranges of two rows of one name move together
            ends = [(had.value if a is None else a) + f * (q.value if b is None else b) for a, b in ((had.low, q.low), (had.high, q.high))]
        out[name] = replace(had, value=had.value + f * q.value, low=ends[0], high=ends[1])
    return out


def _factor(have: str, want: str, name: str) -> float:
    """What turns a quantity in one unit into another of the same kind."""
    a, b = have.lower(), want.lower()
    if a == b:
        return 1.0
    if a in _SCALE and b in _SCALE and _SCALE[a][0] == _SCALE[b][0]:
        return _SCALE[a][1] / _SCALE[b][1]
    raise CostTableError(f"The quantity '{name}' is in {have or 'no unit'}, and it is priced in {want or 'no unit'}. Give both in the same kind of unit.")


def read_quantities(path, _inside: bool = False) -> tuple:
    """Quantities from a CSV with item, quantity and unit: ({alternative: {name: Quantity}}, notes). Rows without an
    alternative stand under "". Read as well: the lengths.csv of Road, cable and grid line lengths; a bill of quantities
    with rates (part, item, unit, quantity, rate, amount, currency), whose amounts are summed by part; and a row with the
    name of another such file under "file", for an alternative that has files of its own."""
    path = Path(path)
    rows, comma = rows_of(text_of(path), path.name)
    if not rows:
        raise CostTableError(f"{path.name} holds no quantities.")
    has = set(rows[0])
    by: dict = {}
    notes = []
    if {"part", "routed_m"} <= has:
        tot = {"road": 0.0, "cable": 0.0, "line": 0.0}
        for r in rows:
            v = number(r["routed_m"], f"{path.name}, line {r['_line']}") or 0.0
            for n in (("line",) if "connection" in r["part"].lower() else ("road", "cable")):
                tot[n] += v
        notes.append(f"{path.name}: the routed lengths are used, with roads and cables along one route.")
        return {"": {n: Quantity(n, v / 1000.0, "km", path.name) for n, v in tot.items() if v > 0}}, notes
    if not {"item", "quantity"} <= has:
        raise CostTableError(f"{path.name} needs the columns item, quantity and unit (it has: {', '.join(k for k in rows[0] if k != '_line')}).")
    is_bill, money, no_rate, own = {"part", "amount"} <= has, {}, [], []
    for r in rows:
        where = f"{path.name}, line {r['_line']} ({r['item'] or r.get('file') or 'no name'})"
        alt = r.get("alternative", "")
        if r.get("file"):
            if _inside:
                raise CostTableError(f"{where}: a file named inside another cannot name a third.")
            f = Path(r["file"]).expanduser()
            f = f if f.is_absolute() else path.parent / f
            if not f.is_file():
                raise CostTableError(f"{where}: the file was not found ({f}).")
            got, said = read_quantities(f, True)
            if set(got) - {""}:
                raise CostTableError(f"{where}: {f.name} holds alternatives of its own.")
            own += [(alt, q) for q in got.get("", {}).values()]
            notes += said
            continue
        if is_bill and not r["part"]:                     # the sums under a bill
            continue
        v = number(r["quantity"], where, comma)
        if v is None:
            notes.append(f"{where}: no quantity is written, so the row was left out.")
            continue
        if v < 0:
            raise CostTableError(f"{where}: a quantity cannot be below zero.")
        if not r["item"]:
            raise CostTableError(f"{where}: the quantity has no name.")
        low, high = (_bound(r.get(k), v, f"{where}, {k}", comma) for k in ("low", "high"))
        if (low is None) != (high is None) or (low is not None and not 0 <= low <= v <= high):
            raise CostTableError(f"{where}: give both a low and a high, with the quantity between them, or neither.")
        name = r["item"].split(",")[0] if is_bill else r["item"]                      # "Concrete, placed" is concrete
        by.setdefault(alt, []).append(Quantity(name, v, r.get("unit", "").replace(" in the ground", ""), path.name, low, high))
        if is_bill:
            amount, key = number(r["amount"], f"{where}, amount", comma), (alt, f"bill {r['part'].lower()}")
            if amount is None:
                no_rate.append(f"{r['part'].lower()}: {r['item'].lower()}")
            else:
                money[key] = Quantity(key[1], (money[key].value if key in money else 0.0) + amount, r.get("currency", ""), path.name)
    if money:
        notes.append(f"{path.name}: the amounts of its parts are used where an item is counted by the bill. Its own contingency is not: the cost table has one.")
        if no_rate:
            notes.append(f"{path.name}: without a rate, and in no amount: {'; '.join(no_rate)}.")
    out = {k: quantity_map(v) for k, v in by.items()}
    for (alt, name), q in money.items():
        out.setdefault(alt, {})[name] = q
    for alt, q in own:
        if q.name in out.setdefault(alt, {}):
            raise CostTableError(f"The quantity '{q.name}' of {alt or 'all'} is in {q.source} and in {out[alt][q.name].source}. Keep it in one of the two.")
        out[alt][q.name] = q
    return out, notes


def basics(capacity_mw=None, turbines=None, rotor_m=None, source: str = "as given") -> dict:
    """The quantities that follow from the capacity, the number of turbines and the rotor."""
    q = {}
    if capacity_mw is not None:
        q["MW"] = Quantity("MW", float(capacity_mw), "MW", source)
    if turbines is not None:
        q["turbine"] = Quantity("turbine", float(turbines), "", source)
        if rotor_m is not None:
            q["rotor"] = Quantity("rotor", float(turbines) * math.pi * float(rotor_m) ** 2 / 4.0, "m2", source)
    return q


# ---------- pricing ----------

@dataclass
class Line:
    item: Item
    quantity: float | None
    unit: str
    value: object                          # money: once for capital, replacement and end; a year for yearly; per MWh; or a share of revenue
    source: str = ""                       # where the quantity comes from


@dataclass
class Bill:
    """What a table comes to for one set of quantities. Amounts may be arrays (one value a draw)."""
    lines: list
    capital: object
    spent: dict                            # {year (0, -1, ...): money} for the items with years of their own
    phased: object                         # the capital without years of its own
    yearly: list                           # [(first year, last year or None, money a year)]
    per_mwh: list                          # [(first, last, money per MWh)]
    share: list                            # [(first, last, share of the revenue, 0 to 1)]
    replacements: dict                     # {year of operation: money}
    end: object
    residual: object
    currency: str = "USD"
    price_year: int | None = None

    @staticmethod
    def _in(rows: list, year: int):
        return sum((v for first, last, v in rows if first <= year and (last is None or year <= last)), 0.0)

    def in_year(self, year: int) -> tuple:
        """(fixed cost, cost per MWh, share of the revenue) of a year of operation, before any rise."""
        return self._in(self.yearly, year), self._in(self.per_mwh, year), self._in(self.share, year)


def missing(table: Table) -> list:
    """[(name, why)] for every item of the program's list that has no amount and is not inside another."""
    out = []
    for key, (_, label, _) in STANDARD.items():
        rows = [i for i in table.items if i.key == key]
        if any(i.counted or i.basis == INSIDE for i in rows):
            continue
        said = next((" ".join(x for x in (i.description, i.source) if x) for i in rows if i.description or i.source), "")
        out.append((label, said or ("listed without an amount" if rows else "not in the table")))
    out += [(i.name, i.source or "listed without an amount") for i in table.items if i.key not in STANDARD and not i.counted and i.basis != INSIDE]
    return out


def names_used(table: Table) -> set:
    """The quantities, and the parts of a bill, that some item is counted by."""
    out = set()
    for i in table.items:
        kind = counted_by(i.per) if i.counted else ("",)
        if kind[0] == "quantity":
            out.add(kind[1])
        elif kind[0] == "bill":
            out.add("bill " + (kind[1] or BILL_PARTS.get(i.key, i.key.lower())))
    return out


def price(table: Table, quantities: dict, amounts: dict | None = None) -> Bill:
    """The bill of a table for a set of quantities. amounts: {row number: another amount (or an array of them)}."""
    amounts = amounts or {}
    lines, lacking = [None] * len(table.items), []
    of = lambda n, i: amounts.get(n, i.amount)      # noqa: E731
    for n, i in enumerate(table.items):
        if not i.counted:
            continue
        kind = counted_by(i.per, f"'{i.name}'")
        if kind[0] == "all":
            lines[n] = Line(i, 1.0, "", of(n, i))
        elif kind[0] in ("mwh", "revenue"):
            lines[n] = Line(i, None, "MWh" if kind[0] == "mwh" else "% of revenue", of(n, i) / (1.0 if kind[0] == "mwh" else 100.0))
        elif kind[0] == "bill":
            part = kind[1] or BILL_PARTS.get(i.key, i.key.lower())
            q = quantities.get(f"bill {part}")
            if q is None:
                lacking.append(f"'{i.name}' is taken from the bill of quantities, and no bill with rates for '{part}' was given")
                continue
            if q.unit.upper() != table.currency.upper():
                raise CostTableError(f"The bill of quantities is in {q.unit or 'no currency'} and the cost table in {table.currency}. The program converts no currencies.")
            lines[n] = Line(i, None, "", of(n, i) * q.value, f"{q.value:,.0f} in the bill, {part}")
        elif kind[0] == "quantity":
            q = quantities.get(kind[1])
            if q is None:
                lacking.append(f"'{i.name}' is priced per {i.per}, and the {'number of turbines' if kind[1] == 'turbine' else 'capacity' if kind[1] == 'MW' else 'rotor diameter' if kind[1] == 'rotor' else 'quantity ' + repr(kind[1])} is not known")
                continue
            v = q.value * _factor(q.unit, kind[2], kind[1])
            lines[n] = Line(i, v, kind[2] or kind[1], of(n, i) * v, q.source)
    if lacking:
        raise CostTableError("; ".join(lacking) + ". Give it, price the item in another way, or mark it as not considered.")
    plain = {}
    for ln in lines:
        if ln is not None and ln.item.group == "capital":
            plain.setdefault(ln.item.key.lower(), []).append(ln.value)
    base = capital = sum((v for vs in plain.values() for v in vs), 0.0)
    for groups in (("capital",), ("yearly", "replacement", "end")):
        for n, i in enumerate(table.items):
            if not i.counted or i.group not in groups:
                continue
            kind = counted_by(i.per)
            if kind[0] != "percent":
                continue
            if kind[1] and kind[1].lower() not in plain:
                raise CostTableError(f"'{i.name}' is a per cent of '{kind[1]}', and the table has no capital item of that name with an amount.")
            on = sum(plain[kind[1].lower()]) if kind[1] else base if i.group == "capital" else capital
            lines[n] = Line(i, None, i.per, of(n, i) / 100.0 * on, "of " + (STANDARD[kind[1]][1].lower() if kind[1] in STANDARD else kind[1] or "the capital"))
        capital = sum((ln.value for ln in lines if ln is not None and ln.item.group == "capital"), 0.0)
    bill = Bill([ln for ln in lines if ln is not None], capital, {}, 0.0, [], [], [], {}, 0.0, 0.0, table.currency, table.price_year)
    for ln in bill.lines:
        i, when = ln.item, years_of(ln.item.years, ln.item.group)
        if i.group == "capital":
            if when is None:
                bill.phased = bill.phased + ln.value
            for y in when or ():
                bill.spent[y] = bill.spent.get(y, 0.0) + ln.value / len(when)
        elif i.group == "yearly":
            into = {"mwh": bill.per_mwh, "revenue": bill.share}.get(counted_by(i.per)[0], bill.yearly)
            into.append((*(when or (1, None)), ln.value))
        elif i.group == "replacement":
            for y in when:                 # the whole amount in each of the years: 10; 20 is two replacements
                bill.replacements[y] = bill.replacements.get(y, 0.0) + ln.value
        elif i.key == RESIDUAL:
            bill.residual = bill.residual + ln.value
        else:
            bill.end = bill.end + ln.value
    return bill


def from_settings(c, link_m: float = 0.0) -> Table:
    """The project's own cost settings (energy.cost.Costs) as a table, for the same answer by the longer way."""
    whole = "in the capital cost per MW"
    items = [Item("Everything built", "capital", c.capex_per_mw, "MW", ASSUMED, source="the project's cost settings"),
             Item("om_fixed", "yearly", c.opex_per_mw_year, "MW", ASSUMED, source="the project's cost settings")]
    if c.link_per_m:
        items.append(Item("Cables and roads", "capital", c.link_per_m * link_m, "in all", ASSUMED, source="the project's cost settings, along the shortest tree"))
    items += [Item(k, g, None, per, INSIDE, whole) for k, (g, _, per) in STANDARD.items() if g == "capital"]
    return Table(items, c.currency)
