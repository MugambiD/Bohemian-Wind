"""One way to read a table that a person made: from Excel in any language, a database or another program.

A French, German, Spanish, Portuguese or South African Excel writes `12,5;0,8` where a British or Kenyan one writes
`12.5,0.8`; "Unicode text" comes in UTF-16 with tabs; old files are in Windows-1252. All of them hold the same numbers.
Every reader of the program passes its file through here first, so that a file read by one tool is read by all.

What is done, and only this:

- the letters: UTF-8 with or without its mark, UTF-16, else Windows-1252;
- the separator: comma, semicolon or tab, the one that cuts the header into the most columns;
- the decimal comma: only where the separator is no comma, and only when no number in the file has a point before its
  decimals. `1.234,5` is read as 1234.5. Dates, times and words stay as they are, and so do columns that hold lists
  (months, hours, directions, years), where `6,7` is June and July;
- rows without anything in them are left out;
- an Excel workbook (.xlsx) gives its first sheet that holds something: values as they stand, not formulas or colours.

A table that already is plain comma-separated UTF-8 passes through unchanged, letter for letter.
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

SEPARATORS = (",", ";", "\t")
WORKBOOKS = (".xlsx", ".xlsm")
LISTS = {"month", "months", "hour", "hours", "day", "days", "year", "years", "direction", "directions", "sector", "sectors", "covers"}      # columns where 6,7 is two things
_COMMA_NUMBER = re.compile(r"^\s*[-+]?(\d{1,3}(\.\d{3})+|\d+)?,\d+([eE][-+]?\d+)?\s*%?\s*$")
_POINT_NUMBER = re.compile(r"^\s*[-+]?\d*\.\d+([eE][-+]?\d+)?\s*%?\s*$")
_WHOLE = re.compile(r"^\s*[-+]?\d+\s*$")
_THREE = re.compile(r"^\s*[-+]?[1-9]\d{0,2}(,\d{3})+\s*$")
_THOUSANDS = re.compile(r"^\s*[-+]?[1-9]\d{0,2}(\.\d{3})+\s*$")


class TableError(ValueError):
    """The file cannot be read as a table; the message is for the user."""


def decode(raw: bytes, name: str = "The file") -> str:
    """The letters of a text file, whatever wrote it."""
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    if b"\x00" in raw[:4000]:
        if raw[1:2] == b"\x00" and raw[3:4] == b"\x00":
            return raw.decode("utf-16-le", errors="replace")
        raise TableError(f"{name} is not a text table. Save it as CSV first.")
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")
    odd = sum(1 for c in text[:4000] if ord(c) < 32 and c not in "\r\n\t" or c == "\ufffd")
    if odd > 0.02 * max(1, len(text[:4000])):
        raise TableError(f"{name} is not a text table. Save it as CSV first.")
    return text


def separator(text: str) -> str:
    """The separator of a table: the one that cuts its first line with anything in it into the most cells.

    A table of one column has none. There 12,5 is one number and not two, and the semicolon is named so that it is read
    as one. Where that cannot be told, the file is refused: half a number is worse than no number."""
    lines = (ln.strip() for ln in text.splitlines() if ln.strip(" ,;\t") and not ln.lstrip().startswith("#"))
    head = next(lines, "")
    if not any(s in head for s in SEPARATORS) or _COMMA_NUMBER.match(head):
        body = [ln.strip('"') for _, ln in zip(range(2000), lines)]
        numbers = [ln for ln in body if _COMMA_NUMBER.match(ln)]
        if numbers and all(_COMMA_NUMBER.match(ln) or _WHOLE.match(ln) for ln in body):
            if _COMMA_NUMBER.match(head):
                raise TableError(f"It cannot be told whether {head} is one number or two. Write a heading over the numbers.")
            if all(_THREE.match(ln) for ln in numbers):
                raise TableError(f"It cannot be told whether {numbers[0]} means {numbers[0].replace(',', '.')} or {numbers[0].replace(',', '')}. Write the decimals with a point.")
            return ";"
    counts = {}
    for s in SEPARATORS:
        try:
            counts[s] = len(next(csv.reader([head], delimiter=s)))
        except (csv.Error, StopIteration):
            counts[s] = 0
    return max(SEPARATORS, key=lambda s: (counts[s], -SEPARATORS.index(s)))


def _point(cell: str) -> str:
    c = cell.strip()
    if _COMMA_NUMBER.match(c):
        return c.replace(".", "").replace(",", ".")
    return cell


def cells(text: str, sep: str | None = None) -> list:
    """The rows of a table as lists of texts: numbers with a point, rows without anything left out."""
    sep = sep or separator(text)
    try:
        rows = [r for r in csv.reader(io.StringIO(text, newline=""), delimiter=sep) if any(c.strip() for c in r)]
    except csv.Error as e:
        raise TableError(f"The table cannot be read: {e}.") from e
    if sep == "," or not rows:
        return rows
    lists = {i for i, h in enumerate(rows[0]) if h.strip().lower() in LISTS}
    given = [c for r in rows for i, c in enumerate(r) if i not in lists]
    if any(_COMMA_NUMBER.match(c) for c in given) and not any(_POINT_NUMBER.match(c) and not _THOUSANDS.match(c) for c in given):
        rows = [[c if i in lists else _point(c) for i, c in enumerate(r)] for r in rows]
    return rows


def said(cell) -> str:
    """A workbook's cell in words. Excel keeps a time as a share of a day, and 14:10 can come out a hair before itself:
    times are rounded to the second."""
    from datetime import date, datetime, timedelta  # noqa: PLC0415
    if cell is None:
        return ""
    if isinstance(cell, datetime):
        t = (cell + timedelta(milliseconds=500)).replace(microsecond=0)
        return t.isoformat(" ")
    if isinstance(cell, date):
        return cell.isoformat()
    if isinstance(cell, float):
        return repr(int(cell)) if cell.is_integer() and abs(cell) < 1e15 else repr(cell)
    return str(cell).replace("\t", " ").replace("\r", " ").replace("\n", " ")


def sheets(path, most: int | None = None):
    """Every sheet of a workbook, as rows of texts."""
    import openpyxl  # noqa: PLC0415
    try:
        book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001  (damaged, locked with a password, or an old .xls under a new name)
        raise TableError(f"{Path(path).name} could not be opened as an Excel workbook. Save it again as .xlsx or CSV.") from e
    try:
        for sheet in book.worksheets:
            yield [[said(c) for c in r] for r in sheet.iter_rows(max_row=most, values_only=True)]
    finally:
        book.close()


def _workbook(path) -> str:
    rows = next((r for s in sheets(path) if (r := [row for row in s if any(c.strip() for c in row)])), [])
    wide = max((i + 1 for r in rows for i, c in enumerate(r) if c.strip()), default=0)
    out = io.StringIO()
    csv.writer(out, lineterminator="\n").writerows([r[:wide] for r in rows])
    return out.getvalue()


def text_of(path) -> str:
    """The table as plain comma-separated text with decimal points."""
    if Path(path).suffix.lower() in WORKBOOKS:
        return _workbook(path)
    return plain(Path(path).read_bytes(), Path(path).name)


def plain(raw: bytes, name: str = "The file") -> str:
    """The same from the bytes of a file. Lines that start with # pass as they are."""
    text = decode(raw, name)
    sep = separator(text)
    if sep == ",":
        return text
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    for r in cells(text, sep):
        out.write(sep.join(r) + "\n") if r[0].lstrip().startswith("#") else w.writerow(r)
    return out.getvalue()


def source(path):
    """What pandas' read_csv should be given: the file itself when it is plain already, else its text made plain."""
    p = Path(path)
    if p.suffix.lower() in WORKBOOKS:
        return io.StringIO(_workbook(p))
    with p.open("rb") as f:
        start = f.read(65536)
    try:
        plain = b"\x00" not in start and start[:2] not in (b"\xff\xfe", b"\xfe\xff") and separator(_whole(start)) == ","
    except UnicodeDecodeError:
        plain = False
    if plain:
        try:
            if p.stat().st_size > len(start):
                with p.open("rb") as f:                    # one odd letter far down would stop pandas
                    for block in iter(lambda: f.read(1 << 22), b""):
                        if not block.isascii():
                            p.read_bytes().decode("utf-8")
                            break
            return p
        except UnicodeDecodeError:
            pass
    return io.StringIO(text_of(p))


def _whole(start: bytes) -> str:
    """The first part of a file as text, a letter cut in two at its end left out."""
    for cut in range(4):
        try:
            return start[:len(start) - cut].decode("utf-8-sig")
        except UnicodeDecodeError as e:
            if e.start < len(start) - 4:
                raise
    raise UnicodeDecodeError("utf-8", start[-4:], 0, 1, "cut")


def rows(path, lower: bool = True) -> list:
    """The rows of a table with a header, as dictionaries of texts without spaces around them. Column names in small
    letters unless told otherwise; a column without a name is left out."""
    return rows_of(text_of(path), lower)


def rows_of(text: str, lower: bool = True) -> list:
    table = cells(text)
    if not table:
        return []
    head = [(h.strip().lower() if lower else h.strip()) for h in table[0]]
    return [{h: (r[i].strip() if i < len(r) else "") for i, h in enumerate(head) if h} for r in table[1:]]


# ---------- dates ----------

_DAY_MONTH = re.compile(r"^\s*(\d{1,2})([./-])(\d{1,2})\2(\d{4}|\d{2})\b")
MAX_UNREAD = 0.01


def times(col, name: str = "The file", utc: bool = False, most_unread: float = MAX_UNREAD):
    """A column of dates and times. Dates that begin with the year are read as they stand. For 13/01/2024 or 01/13/2024
    the whole column says whether the day or the month comes first; where every date could be read both ways, the order
    that gives an even series is taken, and where both do, the file is refused. So is a column with more than a few
    entries that are no dates: rows are not dropped without a word.

    utc: times with an offset are turned to UTC. Without it, the clock on the wall is kept."""
    import warnings  # noqa: PLC0415

    import pandas as pd  # noqa: PLC0415
    s = pd.Series(col).reset_index(drop=True)
    if pd.api.types.is_datetime64_any_dtype(s):
        return s.dt.tz_convert("UTC").dt.tz_localize(None) if utc and s.dt.tz is not None else s.dt.tz_localize(None)
    if pd.api.types.is_numeric_dtype(s) and s.notna().any():
        raise TableError(f"{name}: its time column holds plain numbers such as {s.dropna().iloc[0]:g}, no dates and times.")
    text = s.astype("string").str.strip()
    given = text[text.notna() & (text != "")]
    first = {}
    if len(given) and given.iloc[:50].str.match(_DAY_MONTH.pattern).mean() > 0.5:
        parts = given.str.extract(_DAY_MONTH)
        a, b = pd.to_numeric(parts[0]), pd.to_numeric(parts[2])
        first = {"dayfirst": _day_first(given, a, b, parts[1].dropna().iloc[0], name)}
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)                     # pandas says so when it has to guess the format
        when = pd.to_datetime(text, errors="coerce", utc=utc, **first)
        if not pd.api.types.is_datetime64_any_dtype(when):               # offsets that change in the file: the wall clock would jump
            when = pd.to_datetime(text, errors="coerce", utc=True, **first)
    when = when.dt.tz_localize(None)
    bad = int(when[given.index].isna().sum())
    if bad and bad > most_unread * len(given):
        raise TableError(f"{name}: {bad:,} of its {len(given):,} times could not be read as dates and times. Check the time column")
    return when


def _day_first(given, a, b, mark: str, name: str) -> bool:
    import pandas as pd  # noqa: PLC0415
    day, month = bool((a > 12).any()), bool((b > 12).any())
    if day and month:
        raise TableError(f"{name}: some of its dates have the day first and some the month. Write them as 2024-01-31.")
    if day or month:
        return day
    even = {}
    for order in (True, False):
        step = pd.to_datetime(given.iloc[:5000], errors="coerce", dayfirst=order).diff().dropna()
        even[order] = float((step == step.mode().iloc[0]).mean()) if len(step) and step.mode().iloc[0] > pd.Timedelta(0) else 0.0
    if len(given) > 2 and abs(even[True] - even[False]) > 1e-9:
        return even[True] > even[False]
    if mark == ".":
        return True                                                      # 01.02.2024 is written with the day first everywhere
    raise TableError(f"{name}: dates such as {given.iloc[0]} can be read in two ways. Write them as 2024-01-31.")
