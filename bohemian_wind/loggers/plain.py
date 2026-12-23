"""Plain tables of a mast: one row a record, one column a figure, names a person can read.

Most masts do not reach a developer as logger files but as a table: from Windographer, a Kintech or Ammonit program, a
database, or a colleague's Excel. This reader takes such a table, says how it understood every column, and gives it the
shape loggers/toa5_mast.py works with, so that the same checks, statistics and reports run on it.

What it needs
- A line of column names, with or without lines above it, and one line under it with units if there is one.
- A time: one column (Timestamp, Date/Time, time ...) or a date and a time beside each other.
- A mean wind speed whose name holds its height: "ws_80m", "Speed 80 m [m/s]", "Wind speed 80m A Avg", "WS80", "Anemo 60.5m NW".

What it understands
- Quantities: wind speed, wind direction, turbulence intensity, temperature, pressure, humidity, battery voltage.
- Statistics: mean (or no word), standard deviation, maximum (gust), minimum.
- Two cups at one height, told apart by what is left of their names: a letter, a number, a compass point, "0deg".
- Units in brackets or in the line below: m/s, km/h, knots, mph; °C, K, °F; hPa, mbar, kPa, Pa, mmHg. All are turned into
  m/s, °C and hPa, and the run says so. Without a unit, wind is taken as m/s, and the run says that too.
- Separators, decimal commas, letters and dates as every table of the program (bohemian_wind/tables.py).
- 999, 9999 and their like as missing.

What it does not guess
- A column it does not understand is left out and named.
- A height that a name does not give. A file columns.csv beside the table settles it, one line a column:
      column,kind,height_m,statistic,boom_deg
      Ch1,wind speed,80,mean,315
      Ch7,wind direction,78,mean,
  kind may be "leave out".
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import numpy as np
import pandas as pd

from .. import tables

READER = "plain.py 0.1.0-dev"
FORMAT = "Plain table (CSV)"
MAP_FILE = "columns.csv"
SUFFIXES = (".csv", ".txt", ".tsv")
WORKBOOKS = (".xlsx", ".xlsm")         # an Excel workbook: the first sheet that holds such a table
UNITS = {"V": "m/s", "D": "Deg", "TA": "degC", "PA": "hPa", "RH": "%rH"}
MISSING = tuple(s * v for s in (1.0, -1.0) for v in (999.0, 9999.0, 99999.0, 999.9, 9999.9, 999.99, 9999.99)) + (-99.0, -99.9, -99.99)
MOST_MEDIAN = 18.0                     # m/s: no mast in the world has half its records above this
HEAD_LINES = 200                       # how far down the line of names may stand
TIME = {"time", "timestamp", "datetime", "date time", "date and time", "date time stamp", "time stamp", "date timestamp", "timestamps", "time utc", "zeit", "zeitstempel", "datum zeit", "datum uhrzeit",
        "fecha hora", "fecha y hora", "data hora", "horodatage", "date heure", "record time", "local time", "tmstamp"}
DATE = {"date", "datum", "fecha", "data", "day"}
CLOCK = {"time", "zeit", "uhrzeit", "hora", "heure", "hour", "clock"}
KINDS = (("TI", re.compile(r"turb|(?<![a-z])ti(?![a-z])")),
         ("", re.compile(r"densit|power|vertical|(?<![a-z])w[ _]?spe|inflow|counter|valid|flag|quality|count|shear|energy|rain|radiat|irradi|solar|precip|cloud|cnr|availab")),
         ("D", re.compile(r"dir|richt|vane|(?<![a-z])wd|veleta|girou|(?<![a-z])d(?=[ _]?\d)")),
         ("TA", re.compile(r"temp|(?<![a-z])ta?(?=[ _]?\d)")),
         ("PA", re.compile(r"press|druck|baro|presi|(?<![a-z])pa?(?=[ _]?\d)")),
         ("RH", re.compile(r"humid|feucht|humed|(?<![a-z])rh|(?<![a-z])hr(?=[ _]?\d)")),
         ("U", re.compile(r"batt|volt")),
         ("V", re.compile(r"speed|spd|veloc|geschw|vitesse|anem|(?<![a-z])ws|gust|(?<![a-z])cup|(?<![a-z])[vu](?=[ _]?\d)|(?<![a-z])a(?=\d{2,3}(?!\d))|(?<![a-z])sd(?=[ _]?\d)")))
STATS = (("Std", re.compile(r"(?<![a-z])(sd|std\w*|st\.? ?dev\w*|stdev\w*|sigma|stabw|standard ?dev\w*|desv\w*)(?![a-z])")),
         ("Max", re.compile(r"(?<![a-z])(max\w*|gusts?)(?![a-z])")), ("Min", re.compile(r"(?<![a-z])min(imum)?(?![a-z])")),
         ("Avg", re.compile(r"(?<![a-z])(avg|average|mean|mittel\w*|media|moyenne?|mw)(?![a-z])")))
UNIT = re.compile(r"[\[({]\s*([^\])}]*?)\s*[\])}]")
HEIGHT = (re.compile(r"(?<![\d.,])(\d{1,3}(?:[.,]\d+)?)[ _]?(?:m|mts?|metres?|meters?|magl|m agl)(?![a-z/])"), re.compile(r"(?<![\d.,])(\d{2,3}(?:\.\d+)?)(?![\d.])"))
COMPASS = {k: i * 22.5 for i, k in enumerate(("n", "nne", "ne", "ene", "e", "ese", "se", "sse", "s", "ssw", "sw", "wsw", "w", "wnw", "nw", "nnw"))}
BOOM = re.compile(r"(?<!\d)(\d{1,3})[ _]?(?:deg|°)")
SPEED = {"m/s": 1.0, "ms": 1.0, "ms-1": 1.0, "m s-1": 1.0, "mps": 1.0, "m/sec": 1.0, "km/h": 1 / 3.6, "kmh": 1 / 3.6, "kph": 1 / 3.6, "kn": 0.514444, "kt": 0.514444, "kts": 0.514444, "knots": 0.514444, "mph": 0.44704, "ft/s": 0.3048}
PRESSURE = {"hpa": 1.0, "mbar": 1.0, "mb": 1.0, "kpa": 10.0, "pa": 0.01, "mmhg": 1.33322, "inhg": 33.8639, "bar": 1000.0}
WORDS = {"wind speed": "V", "speed": "V", "wind direction": "D", "direction": "D", "temperature": "TA", "pressure": "PA", "humidity": "RH", "turbulence intensity": "TI", "battery": "U", "leave out": ""}
SAID = {"V": "wind speed", "D": "wind direction", "TI": "turbulence intensity", "TA": "temperature", "PA": "pressure", "RH": "humidity", "U": "battery"}


def _words(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w°.,/%-]+|_", " ", UNIT.sub(" ", str(name)).lower())).strip()


def _plain(name: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z]+", " ", UNIT.sub(" ", str(name)).lower())).strip()


def parse(name: str) -> dict | None:
    """What a column's name says: {"kind", "height" (or None), "stat", "unit", "tag", "boom"}; None when it says nothing.
    kind "" is a quantity that is known and not used."""
    text, unit = _words(name), next(iter(UNIT.findall(str(name))), "").strip().lower()
    kind = next((k for k, pat in KINDS if pat.search(text)), None)
    if kind is None:
        return None
    stat = next((s for s, pat in STATS if pat.search(text)), "Avg")
    rest = text
    for _, pat in STATS:
        rest = pat.sub(" ", rest)
    boom = BOOM.search(rest)
    m = HEIGHT[0].search(rest) or HEIGHT[1].search(BOOM.sub(" ", rest))
    height = float(m.group(1).replace(",", ".")) if m else None
    if height is not None and not 0.5 <= height <= 400:
        height = None
    rest = BOOM.sub(" ", rest.replace(m.group(0), " ", 1) if m else rest)
    tag = " ".join(w for w in re.sub(r"[^a-z0-9]+", " ", rest).split()
                   if w not in ("wind", "speed", "spd", "ws", "wd", "dir", "direction", "temp", "temperature", "t", "ta", "p", "pa", "rh", "press", "pressure", "baro", "barometric", "air", "horizontal", "hor", "h", "at", "m",
                                "relative", "humidity", "anemometer", "anemo", "vane", "windspeed", "winddirection", "sensor", "v", "u", "d", "velocity", "scalar", "vector", "turbulence", "intensity", "ti", "deg", "s"))
    if boom:
        degrees = float(boom.group(1)) % 360.0
        tag = f"{tag} {degrees:g}deg".strip()
    else:
        degrees = next((COMPASS[w] for w in tag.split() if w in COMPASS), None)
    return {"kind": kind, "height": height, "stat": stat, "unit": unit, "tag": tag, "boom": degrees}


def _time_columns(names: list) -> tuple | None:
    """(column,) that holds date and time, or (date, clock)."""
    p = [_plain(n) for n in names]
    day = next((i for i, n in enumerate(p) if n in DATE), None)
    clock = next((i for i, n in enumerate(p) if n in CLOCK and i != day), None)
    if day is not None and clock is not None and abs(clock - day) == 1:
        return day, clock
    one = next((i for i, n in enumerate(p) if n in TIME), None)
    if one is None:
        one = next((i for i, n in enumerate(p) if re.fullmatch(r"(date|time|timestamp|datetime)( \w+){0,3}", n) and not any(pat.search(n) for k, pat in KINDS if k)), None)
    if one is not None:
        return (one,)
    return (day,) if day is not None else None


def _map(path) -> dict:
    """{column name in small letters: {"kind", "height", "stat", "boom"}} from columns.csv beside the table."""
    f = Path(path).parent / MAP_FILE
    if not f.is_file():
        return {}
    out = {}
    for i, r in enumerate(tables.rows(f), 2):
        kind = WORDS.get((r.get("kind") or "").lower())
        if not r.get("column") or kind is None:
            raise ValueError(f"{MAP_FILE}, line {i}: it needs a column and a kind, which is one of: {', '.join(WORDS)}")
        stat = {"": "Avg", "mean": "Avg", "average": "Avg", "standard deviation": "Std", "sd": "Std", "maximum": "Max", "max": "Max", "gust": "Max", "minimum": "Min", "min": "Min"}.get((r.get("statistic") or "").lower())
        if stat is None:
            raise ValueError(f"{MAP_FILE}, line {i}: the statistic is mean, standard deviation, maximum or minimum")
        try:
            height, boom = (float(r[k]) if r.get(k) else None for k in ("height_m", "boom_deg"))
        except ValueError:
            raise ValueError(f"{MAP_FILE}, line {i}: height_m and boom_deg are numbers") from None
        out[r["column"].strip().lower()] = {"kind": kind, "height": height, "stat": stat, "unit": "", "tag": "", "boom": boom}
    return out


def _find_head(rows: list, given: dict) -> tuple | None:
    """(row of the names, the time columns): the first row that names a time and a mean wind speed with its height."""
    for i, r in enumerate(rows[:HEAD_LINES]):
        if len(r) < 2:
            continue
        t = _time_columns(r)
        if t is None:
            continue
        for j, n in enumerate(r):
            q = given.get(n.strip().lower()) or (parse(n) if j not in t else None)
            if q and q["kind"] == "V" and q["stat"] == "Avg" and q["height"]:
                return i, t
    return None


def _sheets(path, most: int | None = None):
    """The sheets of a workbook as tab-separated text, times written as 2024-01-31 14:10:00, to the second: Excel keeps a
    time as a share of a day, and 14:10 can come out a hair before itself."""
    from datetime import datetime, time, timedelta  # noqa: PLC0415

    import openpyxl  # noqa: PLC0415
    say = lambda c: "" if c is None else (c + timedelta(milliseconds=500)).replace(microsecond=0).isoformat(" ") if isinstance(c, datetime) else str(c) if isinstance(c, (time, timedelta)) else repr(c) if isinstance(c, float) else str(c).replace("\t", " ").replace("\n", " ")      # noqa: E731
    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        for sheet in book.worksheets:
            yield "\n".join("\t".join(say(c) for c in r) for r in sheet.iter_rows(max_row=most, values_only=True))
    finally:
        book.close()


def _text(path: Path, given: dict) -> str:
    if path.suffix.lower() in WORKBOOKS:
        return next((t for t in _sheets(path) if _best("\n".join(t.split("\n", HEAD_LINES + 1)[:HEAD_LINES + 1]), given)), "")
    return tables.decode(path.read_bytes(), path.name)


def _start(path, size: int = 60000) -> str:
    with open(path, "rb") as fh:
        raw = fh.read(size)
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff") and len(raw) % 2:
        raw = raw[:-1]
    for cut in range(4):
        try:
            return tables.decode(raw[:len(raw) - cut])
        except tables.TableError:
            break
    return ""


def _split(text: str) -> tuple:
    """(separator, rows) by the separator under which a line of names is found."""
    for sep in ("\t", ";", ","):
        yield sep, [_cells(ln, sep) for ln in text.splitlines()[:HEAD_LINES]]


def _cells(line: str, sep: str) -> list:
    try:
        return [c.strip() for c in next(csv.reader([line], delimiter=sep), [])]
    except csv.Error:
        return [c.strip() for c in line.split(sep)]


def _records(lines: list, sep: str, width: int) -> tuple:
    """(frame of the records, lines that hold more cells than there are names). Numbers with a decimal comma are read
    where the separator is no comma and no number in the first records has a point."""
    sample = [c for ln in lines[:400] for c in _cells(ln, sep)]
    comma = sep != "," and any(tables._COMMA_NUMBER.match(c) for c in sample) and not any(tables._POINT_NUMBER.match(c) for c in sample)      # noqa: SLF001
    kept = [ln for ln in lines if ln.strip(" ,;\t\"")]
    d = pd.read_csv(io.StringIO("\n".join(kept)), sep=sep, header=None, names=list(range(width)), index_col=False, decimal="," if comma else ".", low_memory=False, on_bad_lines="skip", skipinitialspace=True)
    for i in d.columns:
        if not pd.api.types.is_numeric_dtype(d[i]):
            d[i] = d[i].astype("string").str.strip()
            if comma:
                d[i] = d[i].mask(d[i].str.match(tables._COMMA_NUMBER.pattern).fillna(False), d[i].str.replace(",", ".", regex=False))            # noqa: SLF001
    return d, len(kept) - len(d)


def _best(text: str, given: dict) -> tuple | None:
    """(separator, rows, (line of names, time columns)) under the separator that gives the most columns there."""
    hits = [(sep, rows, h) for sep, rows in _split(text) if (h := _find_head(rows, given))]
    return max(hits, key=lambda q: len(q[1][q[2][0]])) if hits else None


def looks_like_plain(path) -> bool:
    p = Path(path)
    if p.suffix.lower() not in SUFFIXES + WORKBOOKS or p.name.lower() == MAP_FILE or p.name.startswith("~$"):
        return False
    try:
        given = _map(p)
        return any(_best(t, given) for t in (_sheets(p, HEAD_LINES) if p.suffix.lower() in WORKBOOKS else [_start(p)]))
    except Exception:  # noqa: BLE001  (a workbook that is damaged or locked with a password)
        return False


def hint(path) -> str:
    """Why a table that has a time is not read as a mast's, in one sentence; empty when it is no such table."""
    p = Path(path)
    if p.suffix.lower() not in SUFFIXES or p.name.lower() == MAP_FILE:
        return ""
    try:
        _map(p)
    except ValueError as e:
        return str(e) + "."
    try:
        for _, rows in _split(_start(p)):
            for i, r in enumerate(rows[:HEAD_LINES]):
                t = _time_columns(r) if len(r) > 2 else None
                if t and i + 1 < len(rows) and len(rows[i + 1]) == len(r):
                    others = [n for j, n in enumerate(r) if j not in t and n]
                    return (f"{p.name} has a time and the columns {', '.join(others[:5])}{' and more' if len(others) > 5 else ''}, and none of them names a mean wind speed with its height. "
                            f"Name it like ws_80m or 'Speed 80 m [m/s]', or say what each column is in a file {MAP_FILE} beside it (columns: column, kind, height_m, statistic).")
    except (OSError, ValueError):
        pass
    return ""


def _station(path: Path) -> str:
    """The mast's name: the file's name without the dates and counters that monthly files carry; else the folder's."""
    s = re.sub(r"(?i)[\s_.-]*(\d{8}|\d{4}[-_.]?\d{2}([-_.]?\d{2})?|\d{2}[-_.]\d{4}|(19|20)\d{2}|part ?\d+|\(\d+\)|q[1-4]|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)+[\s_.-]*$", "", path.stem).strip(" _.-")
    return s or path.parent.name


def _position(rows: list) -> dict:
    """Latitude, longitude, elevation and time zone from the lines above the names, where they stand as plain numbers."""
    out = {}
    for r in rows:
        ln = " ".join(r)
        for key, pat, lim in (("lat", r"\blat(?:itude)?\b\D{0,12}?(-?\d{1,2}\.\d+)", 90), ("lon", r"\blon(?:g|gitude)?\b\D{0,12}?(-?\d{1,3}\.\d+)", 180), ("elevation_m", r"\belev(?:ation)?\b\D{0,12}?(-?\d{1,4}(?:\.\d+)?)", 9000)):
            m = re.search(pat, ln, re.I)
            if m and key not in out and abs(float(m.group(1))) <= lim:
                out[key] = float(m.group(1))
        m = re.search(r"\b(?:UTC|GMT)\s*([+-]\s*\d{1,2})(?::?(\d{2}))?", ln, re.I)
        if m and "utc_offset_h" not in out:
            h = float(m.group(1).replace(" ", ""))
            out["utc_offset_h"] = h + (1 if h >= 0 else -1) * int(m.group(2) or 0) / 60.0
    if "lat" not in out or "lon" not in out:
        out.pop("lat", None), out.pop("lon", None)
    return out


def _in_our_units(v: pd.Series, kind: str, stat: str, unit: str, name: str, said: set) -> pd.Series:
    u = unit.lower().replace(" ", "").replace("ms-1", "m/s")
    if kind == "V":
        if u in SPEED or unit.lower() in SPEED:
            f = SPEED.get(u, SPEED.get(unit.lower()))
            if f != 1.0:
                said.add(f"wind speeds in {unit} were turned into m/s")
            return v * f
        if stat == "Avg" and v.notna().any() and float(v.median()) > MOST_MEDIAN:
            raise ValueError(f"the wind speeds in {name} have a middle value of {float(v.median()):.0f}: those are no m/s. Write the unit into the name, such as {name} [km/h]")
        said.add("wind speeds without a unit were taken as m/s" if not unit else f"the unit '{unit}' of {name} is not known: it was taken as m/s")
        return v
    if kind == "TA":
        mid = float(v.median()) if v.notna().any() else 0.0
        if "f" in u.replace("°", "").replace("deg", "") and u:
            said.add("temperatures in °F were turned into °C")
            return v / 1.8 if stat == "Std" else (v - 32.0) / 1.8
        if u in ("k", "°k", "kelvin") or not u and stat != "Std" and mid > 150:
            said.add("temperatures in kelvin were turned into °C")
            return v if stat == "Std" else v - 273.15
        return v
    if kind == "PA":
        f = PRESSURE.get(u)
        if f is None:
            mid = float(v.median()) if v.notna().any() else 1000.0
            f = 1.0 if stat != "Avg" or 300 <= mid <= 1100 else 10.0 if 30 <= mid <= 110 else 0.01 if 3e4 <= mid <= 1.1e5 else 1.0
        if f != 1.0:
            said.add(f"air pressures{f' in {unit}' if unit else ''} were turned into hPa")
        return v * f
    return v


def read_plain(path, channels: dict | None = None):
    """(info, frame) in the shape loggers/toa5_mast.py works with: columns V1_80m_Avg, V1_80m_Std, D1_78m_Avg ..."""
    path = Path(path)
    channels = {str(k).strip().lower(): v for k, v in (channels or {}).items()}
    given = _map(path)
    text = _text(path, given)
    hit = _best(text, given)
    if hit is None:
        raise ValueError("no line of column names with a time and a mean wind speed that names its height, such as ws_80m")
    sep, first, (at, when) = hit
    lines = text.splitlines()
    del text
    names, below = _cells(lines[at], sep), at + 1
    width, units_below = len(names), {}
    while below < len(lines) and not lines[below].strip(" ,;\t"):
        below += 1
    under = _cells(lines[below], sep) if below < len(lines) else []
    if under and not re.search(r"\d", under[when[0]] if when[0] < len(under) else ""):                     # a line of units under the names
        units_below = {i: c.strip("[]() ").lower() for i, c in enumerate(under[:width])}
        below += 1
    if below >= len(lines) or not any(ln.strip() for ln in lines[below:]):
        raise ValueError("no records under the line of names")
    frame, short = _records(lines[below:], sep, width)
    stamp = frame[when[0]] if len(when) == 1 else frame[when[0]].astype("string") + " " + frame[when[1]].astype("string")
    try:
        t = tables.times(stamp, path.name)
    except tables.TableError as e:
        raise ValueError(str(e).split(": ", 1)[-1]) from e
    ok = t.notna().to_numpy()

    notes, said, unread, unused, column_map, data, units, sensors, no_height = [], set(), [], [], [], {}, {}, {}, []
    n_missing = 0
    for i, name in enumerate(names):
        if i in when or not name:
            continue
        q = given.get(name.lower()) or parse(name)
        own = channels.get(name.lower()) or {}
        if q is None:
            unread.append(name)
            continue
        q = {**q, "height": float(own["height_m"]) if own.get("height_m") else q["height"], "unit": q["unit"] or units_below.get(i, "")}
        if q["kind"] in ("", "U"):
            unused.append(name)
            continue
        if q["height"] is None and q["kind"] in ("V", "D", "TI"):
            no_height.append(name)
            continue
        v = frame[i].astype(float) if pd.api.types.is_numeric_dtype(frame[i]) else pd.to_numeric(frame[i].str.rstrip("% "), errors="coerce").astype(float)
        gone = v.isin(MISSING)
        n_missing += int(gone.sum())
        v = v.mask(gone)
        if not v.notna().any():
            unused.append(f"{name} (empty)")
            continue
        sensors.setdefault((q["kind"], q["height"], q["tag"]), []).append((q, name, v, own))
    count, ti = {}, []
    for (kind, height, tag), parts in sorted(sensors.items(), key=lambda kv: (kv[0][0], -(kv[0][1] or 0), kv[0][2])):
        if kind == "TI":
            ti += [(height, tag, q, name, v) for q, name, v, _ in parts]
            continue
        means = [p for p in parts if p[0]["stat"] == "Avg"]
        if not means:                                                     # a gust or a spread whose mean carries no tag of its own
            alone = [k for k in sensors if k[0] == kind and k[1] == height and k[2] != tag and any(p[0]["stat"] == "Avg" for p in sensors[k])]
            if len(alone) == 1:
                sensors[alone[0]] += parts
            else:
                unread += [p[1] for p in parts]
            continue
    for (kind, height, tag), parts in sorted(sensors.items(), key=lambda kv: (kv[0][0], -(kv[0][1] or 0), kv[0][2])):
        means = [p for p in parts if p[0]["stat"] == "Avg"] if kind != "TI" else []
        for mean in means:
            count[kind] = count.get(kind, 0) + 1
            h = height if height is not None else 2.0 if kind in ("TA", "RH", "PA") else 0.0
            base = f"{kind}{count[kind]}_{h:g}m"
            others = {p[0]["stat"]: p for p in parts if p[0]["stat"] != "Avg"} if mean is means[0] else {}
            for q, name, v, own in [mean, *others.values()]:
                x = _in_our_units(v, kind, q["stat"], q["unit"], name, said)
                off = own.get("direction_offset_deg")
                if kind == "D" and q["stat"] == "Avg":
                    x = x.where((x >= 0) & (x <= 360))
                    if off:
                        x = (x + float(off)) % 360.0
                        notes.append(f"Plain table: north offset of {name} from the sensor settings added: {float(off):+g} deg.")
                data[f"{base}_{q['stat']}"], units[f"{base}_{q['stat']}"] = x, UNITS[kind]
                column_map.append({"column": name, "read_as": f"{base}_{q['stat']}"[:-4] if q["stat"] == "Avg" else f"{base}_{q['stat']}", "boom_deg": q["boom"] if q["stat"] == "Avg" else None})
            if height is None and kind in ("TA", "RH", "PA"):
                said.add(f"{mean[1]} names no height: 2 m was written")
            mean[0]["base"] = base
            for hh, tt, q, name, v in ti:                                  # turbulence intensity, where no spread was given
                if kind == "V" and hh == height and f"{base}_Std" not in data and (tt == tag or sum(1 for k in sensors if k[0] == "V" and k[1] == height) == 1):
                    share = v / 100.0 if float(v.quantile(0.9)) > 1.5 or "%" in q["unit"] else v
                    data[f"{base}_Std"], units[f"{base}_Std"] = share * data[f"{base}_Avg"], "m/s"
                    column_map.append({"column": name, "read_as": f"{base}_Std", "boom_deg": None})
                    said.add("the standard deviation of the wind was rebuilt as turbulence intensity x mean")
    if not any(k.startswith("V") for k in data):
        raise ValueError(f"no mean wind speed with a height was found. Columns without a height: {', '.join(no_height[:6]) or 'none'}. Say what each is in a file {MAP_FILE} beside the table")
    out = pd.DataFrame({k: v.to_numpy() for k, v in data.items()})[ok]
    out.index = pd.DatetimeIndex(t[ok], name="Timestamp")
    out = out.sort_index(kind="stable")
    step = out.index.to_series().diff()
    step = step[step > pd.Timedelta(0)]
    minutes = step.mode().iloc[0].total_seconds() / 60.0 if len(step) else 10.0
    if minutes > 60:
        raise ValueError(f"its records are {minutes / 60:g} hours apart. The checks need ten-minute or hourly records")
    seen = "; ".join(f"{c['column']} as {c['read_as'].replace('_', ' ')}" for c in column_map[:14]) + (" and more" if len(column_map) > 14 else "")
    notes.insert(0, f"Plain table: read as follows, please check: {seen}.")
    if said:
        notes.append("Plain table: " + "; ".join(sorted(said)) + ".")
    if no_height:
        notes.append(f"Plain table: left out, because the name gives no height: {', '.join(no_height[:8])}. A file {MAP_FILE} beside the table can say it.")
    if unread:
        notes.append(f"Plain table: columns not understood and left out: {', '.join(unread[:8])}{' and more' if len(unread) > 8 else ''}.")
    if unused:
        notes.append(f"Plain table: known and not used: {', '.join(unused[:8])}{' and more' if len(unused) > 8 else ''}.")
    if n_missing:
        notes.append(f"Plain table: {n_missing:,} values such as 999 or 9999 were read as missing.")
    if (~ok).sum():
        notes.append(f"Plain table: {int((~ok).sum()):,} rows without a time that can be read were left out.")
    notes.append("Plain table: it does not say whether a time marks the start or the end of its record, nor who changed the data before.")
    site = _position(first[:at])
    info = {"station": _station(path), "model": "plain table", "serial": "", "os": "", "program": "plain table", "signature": "", "table": f"{minutes:g} min", "names": ["TIMESTAMP"] + list(out.columns), "units": units,
            "bad_lines": short + int((~ok).sum()), "format": FORMAT, "reader": READER, "notes": notes, "column_map": column_map, "missing_values": n_missing,
            "companions": [path.parent / MAP_FILE] if given else []}
    zone = re.search(r"\b(?:UTC|GMT)\s*([+-]\s*\d{1,2})(?::?(\d{2}))?", names[when[0]], re.I)
    if zone and "utc_offset_h" not in site:
        h = float(zone.group(1).replace(" ", ""))
        site["utc_offset_h"] = h + (1 if h >= 0 else -1) * int(zone.group(2) or 0) / 60.0
    if site:
        info["site"] = {"lat": site.get("lat"), "lon": site.get("lon"), "elevation_m": site.get("elevation_m"), "elevation_in_m": True, **({"utc_offset_h": site["utc_offset_h"]} if "utc_offset_h" in site else {})}
    return info, out

