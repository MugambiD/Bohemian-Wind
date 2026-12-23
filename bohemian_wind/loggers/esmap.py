"""ESMAP wind measurement CSV reader (World Bank / ENERGYDATA.info).

The World Bank's Energy Sector Management Assistance Program (ESMAP) published the masts of its renewable energy
resource mapping campaigns on ENERGYDATA.info: for each mast a quality-checked ten-minute CSV ("..._WB-ESMAP_QC"),
a header sheet ("..._WB-ESMAP_Header", .xlsx) and the raw logger files. This reader takes the CSV as it comes, so
the public data of a campaign run through the same checks and statistics as a logger's own files.

What the file looks like, and what this reader does about it
- An optional first line of notes ("*** NOTE - DATA CONTAINS UNCHECKED PERIODS! ***"): kept as a note.
- A header line that starts with "DateTime", then four columns per sensor: "<name> Mean", "StdDev", "Max", "Min".
  Cups are named by boom direction and height (S80, N80, SW60, NE41 ...), vanes WD<height>, thermometers
  T<height>, barometers P<height>, hygrometers RH<height>, and the logger supply "V".
- Time stamps "DD/MM/YYYY HH:MM" in the campaign's local time (the header sheet names the zone).
- A missing value is 9999 (the header sheet's "noValue"): those cells become blanks.
- Heights: the column name rounds them (S41 for a cup at 40.5 m). When the header sheet sits beside the CSV
  (same name with "_header.xlsx" in place of "_qc.csv"), the heights it gives are used, and its notes (the date up
  to which the data were checked, sensors cleaned out) are carried into the findings. Sensor settings in the
  project still win: "channels": {"S80": {"height_m": 80}}.
- Position, elevation and time zone come from the header sheet when it is there, as file headers do for other
  formats; a position entered for the project takes their place. The file carries no logger events: site visits
  cannot be detected from it.

Two later layouts of the same campaigns are read as well (the Ethiopia campaign publishes both)
- Masts with named columns: a header line "time,a80T0deg_wind_speed_mean,..." with ISO time stamps. A cup is
  a<height>, with T<degrees>deg for its boom when two share a height; d<height> is a vane, t a thermometer, p a
  barometer and h a hygrometer. A missing value is "nan". The gust and turbulence columns are worked out from the
  others by the publisher and are left out; the "Comments" column (why the campaign took a value out) is kept
  in the notes. The header is a text file beside the CSV ("..._header.csv").
- LiDAR profiles: "Timestamp (end of interval),...,80m Wind Speed (m/s),80m Wind Direction ...": one speed and one
  direction per height, with the standard deviation, lowest and highest value. Time stamps mark the END of each
  ten minutes and are kept as published; the carrier-to-noise and vertical wind columns are left out. Each height's data availability (the share of the
  ten minutes the instrument returned a valid line of sight) is carried beside its speed and direction, so the checks
  can leave out records the instrument itself rated poor.

Data: World Bank via ENERGYDATA.info, under a project funded by ESMAP. Usually CC BY 4.0; check each dataset.
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import numpy as np
import pandas as pd

READER = "esmap.py 0.2.1-dev"
FORMAT = "ESMAP wind measurement CSV (ENERGYDATA.info)"
SENSOR = re.compile(r"^(?P<kind>SW|SE|NW|NE|S|N|E|W|WD|T|P|RH)(?P<h>\d+(?:\.\d+)?)$")
KIND = {"WD": "D", "T": "TA", "P": "PA", "RH": "RH"}       # everything else is a cup (boom direction + height)
STAT = {"Mean": "Avg", "StdDev": "Std", "Max": "Max", "Min": "Min"}
UNITS = {"V": "m/s", "D": "Deg", "TA": "degC", "PA": "hPa", "RH": "%rH"}
MISSING = (9999.0, -9999.0)


def _lines(path, n: int = 3) -> list:
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096).decode("utf-8-sig", errors="replace")
    except OSError:
        return []
    return head.splitlines()[:n]


REMARK = re.compile(r"([^;()]+?)\s*\(([^()]*)\)")       # "column (reason)" in a Comments cell


def _header_index(lines: list) -> int | None:
    for i, line in enumerate(lines[:2]):
        if line.strip().lower().startswith("datetime,"):
            return i
    return None


NAMED = re.compile(r"^(?P<kind>[a-z])(?P<h>\d+(?:\.\d+)?)(?P<tag>[A-Za-z][A-Za-z0-9.]*)?$")     # a80, a80T0deg, a80T, d58.5
NAMED_BOOM = re.compile(r"^T(?P<deg>\d+(?:\.\d+)?)deg$")
NAMED_WHAT = {("a", "wind_speed"): "V", ("d", "wind_direction"): "D", ("t", "temperature"): "TA", ("p", "air_pressure"): "PA",
              ("h", "relative_humidity"): "RH", ("h", "humidity"): "RH"}
NAMED_STAT = {"mean": "Avg", "stddev": "Std", "max": "Max", "min": "Min"}
LIDAR = re.compile(r"^(?P<h>\d+(?:\.\d+)?)m(?P<what>WindSpeedDispersion|WindSpeedmin|WindSpeedmax|WindSpeed|WindDirection)$")
LIDAR_AVAIL = re.compile(r"^(?P<h>\d+(?:\.\d+)?)mDataAvailability$")
LIDAR_COL = {"WindSpeed": ("V", "Avg"), "WindSpeedDispersion": ("V", "Std"), "WindSpeedmin": ("V", "Min"),
             "WindSpeedmax": ("V", "Max"), "WindDirection": ("D", "Avg")}
TIME_FORMATS = ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y %H:%M:%S")


def _lidar_key(col: str) -> str:
    """"80m Wind Speed min (m/s)" and "80mWindSpeedmin" both become "80mWindSpeedmin"."""
    return re.sub(r"\s+", "", re.sub(r"\(.*?\)", "", col))


def _layout(lines: list) -> str | None:
    """Which of the three published layouts a file has: "classic", "named" (masts) or "lidar"."""
    if _header_index(lines) is not None:
        return "classic"
    first = lines[0].strip() if lines else ""
    low = first.lower()
    if low.startswith("time,") and "_wind_speed_mean" in low:
        return "named"
    if low.startswith("timestamp") and re.search(r"(?:^|,)\d+m ?wind ?speed(?: \(m/s\))?(?:,|$)", low):
        return "lidar"
    return None


def looks_like_esmap(path) -> bool:
    """A CSV in one of the layouts ENERGYDATA.info publishes: DateTime with <direction><height> Mean cups, "time" with
    a<height>_wind_speed_mean cups, or a LiDAR profile with "<height>m Wind Speed (m/s)" columns."""
    if Path(path).suffix.lower() != ".csv":
        return False
    lines = _lines(path)
    if _layout(lines) in ("named", "lidar"):
        return True
    i = _header_index(lines)
    if i is None:
        return False
    names = [c.strip() for c in next(csv.reader([lines[i]]))]
    return any(c.endswith(" Mean") and SENSOR.match(c[:-5].strip()) and SENSOR.match(c[:-5].strip()).group("kind")
               not in KIND for c in names)


def header_sheet(path) -> Path | None:
    """The header sheet published beside the CSV, when it is there."""
    p = Path(path)
    stem = re.sub(r"_qc$", "", p.stem, flags=re.I)
    for cand in (p.with_name(stem + "_header.xlsx"), p.with_name(stem + "_Header.xlsx"),
                 p.with_name(stem + "_header.csv"), p.with_name(stem + "_Header.csv")):
        if cand.is_file() and cand != p:
            return cand
    found = sorted(p.parent.glob(stem + "*header*.xlsx"))
    return found[0] if found else None


def _read_header_text(path) -> dict:
    """The header published as a text file: "Key : value" lines (masts) or "Key,value" lines (LiDAR)."""
    try:
        raw = Path(path).read_bytes()
    except OSError:
        return {}
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    out = {"heights": {}, "notes": [], "sensors": []}
    block, profile_heights = "", False
    for line in text.splitlines():
        line = line.strip().strip(",").strip()
        if not line:
            continue
        if line.isupper() and len(line) < 40:
            block = line
            continue
        if block == "SENSOR SUMMARY":
            parts = [c.strip() for c in line.split(";" if ";" in line else ",")]
            if parts[0].lower().startswith("sensor manufacturer"):
                profile_heights = len(parts) > 1 and "measurement" in parts[1].lower()
                continue
            if len(parts) >= 4 and parts[3].lower() == "lidar" and not profile_heights:
                continue                                  # "Height" of a LiDAR is where the device stands, not where it measures
            if len(parts) >= 4 and re.match(r"^[\d.]+\s*m?$", parts[1]):
                out["sensors"].append({"height_m": float(parts[1].rstrip("m ")), "kind": parts[3], "boom": parts[2],
                                       "from": parts[5] if len(parts) > 5 else ""})
            elif len(parts) == 1 and re.match(r"^[\d.]+$", parts[0]):            # LiDAR: one further height per line
                out["sensors"].append({"height_m": float(parts[0]), "kind": "LiDAR", "boom": "", "from": ""})
            continue
        if block == "FIELDS" and line.lower().startswith("timestamp") and "end of interval" in line.lower():
            out["stamps_mark_end"] = True
        if block not in ("LOCATION", "TIME"):
            continue
        row = next(csv.reader([line]))
        key, val = (row[0], row[1]) if len(row) > 1 and " : " not in line else (line.partition(":")[0], line.partition(":")[2])
        low, val = key.strip().lower(), val.strip()
        if low.startswith("site name"):
            out["site"] = val
        elif low.startswith("latitude"):
            out["lat"] = _deg(val)
        elif low.startswith("longitude"):
            out["lon"] = _deg(val)
        elif low.startswith("elevation"):
            out["elevation_m"] = _deg(val)
        elif low.startswith("time zone"):
            out["time_zone"] = val
        elif low.startswith("equipment"):
            out["equipment"] = val
    changed = {}
    for x in out["sensors"]:
        key = (x["kind"], x["height_m"], x["boom"])
        changed[key] = changed.get(key, 0) + 1
    again = sum(1 for n in changed.values() if n > 1)
    if again:
        out["notes"].append(f"{again} sensor{'s' if again != 1 else ''} listed with more than one calibration period "
                            "(the campaign applied them before publishing)")
    return out


def read_header(xlsx) -> dict:
    """Heights by sensor name, position, time zone, missing-value code and the notes of an ESMAP header sheet."""
    if Path(xlsx).suffix.lower() == ".csv":
        return _read_header_text(xlsx)
    try:
        import openpyxl  # noqa: PLC0415
    except ImportError:
        return {}
    try:
        ws = openpyxl.load_workbook(xlsx, read_only=True, data_only=True).worksheets[0]
        rows = [[c for c in r if c is not None] for r in ws.iter_rows(values_only=True)]
    except Exception:  # noqa: BLE001
        return {}
    out = {"heights": {}, "notes": []}
    comments = False
    for r in (r for r in rows if r):
        key = str(r[0]).strip()
        val = r[1] if len(r) > 1 else None
        low = key.lower()
        if low.startswith("site name"):
            out["site"] = str(val).strip()
        elif low.startswith("latitude"):
            out["lat"] = _deg(val)
        elif low.startswith("longitude"):
            out["lon"] = _deg(val)
        elif low.startswith("elevation"):
            out["elevation_m"] = _deg(val)
        elif low.startswith("time zone"):
            out["time_zone"] = str(val).strip()
        elif low == "novalue":
            out["missing"] = _deg(val)
        elif key.endswith(" Mean") and val is not None:
            m = re.search(r"at ([\d.]+) m above ground", str(val))
            if m:
                out["heights"][key[:-5].strip()] = float(m.group(1))
        elif low.startswith("comments"):
            comments = True
        elif low.startswith("note"):
            out["notes"].append(key)
        elif comments and len(r) >= 3 and hasattr(r[1], "strftime") and hasattr(r[2], "strftime"):
            out.setdefault("cleaned", []).append((key, r[1], r[2]))
    if out.get("cleaned"):
        by = {}
        for key, a, b in out["cleaned"]:
            n, days, first, last = by.get(key, (0, 0.0, a, b))
            by[key] = (n + 1, days + (b - a).total_seconds() / 86400.0, min(first, a), max(last, b))
        out["notes"].insert(0, "periods cleaned out of the published data by the campaign: " + "; ".join(
            f"{key.lower() if key.isupper() and ' ' in key else key} {n} period{'s' if n != 1 else ''}, {days:.1f} days "
            f"between {first:%d %b %Y} and {last:%d %b %Y}" for key, (n, days, first, last) in by.items()))
    if out.get("time_zone"):
        out["time_zone"] = out["time_zone"].strip("() ")
        if out["time_zone"].lower() in ("none", "nan", "n/a", "-", ""):      # the word stands in some published files
            del out["time_zone"]
    return out


def _deg(v):
    try:
        return float(str(v).replace("°", "").strip())
    except (TypeError, ValueError):
        return None


def read_esmap(path, channels: dict | None = None):
    """(info, frame) in the shape loggers/toa5_mast.py works with: columns V1_80m_Avg, D1_77m_Avg, TA1_77m_Avg ..."""
    channels = channels or {}
    layout = _layout(_lines(path))
    if layout in ("named", "lidar"):
        return _read_later(path, channels, layout)
    raw = Path(path).read_bytes().decode("utf-8-sig", errors="replace")
    lines = raw.splitlines()
    hi = _header_index(lines)
    if hi is None:
        raise ValueError("not an ESMAP wind measurement CSV (no DateTime header)")
    notes = []
    if hi == 1 and lines[0].strip(" *"):
        notes.append("ESMAP file: " + lines[0].strip(" *").strip().rstrip("!") + ".")
    df = pd.read_csv(io.StringIO("\n".join(lines[hi:])), low_memory=False)
    df.columns = [c.strip() for c in df.columns]
    t = df.pop(df.columns[0]).astype(str).str.strip()
    ts = pd.to_datetime(t, format="%d/%m/%Y %H:%M", errors="coerce")
    if ts.isna().mean() > 0.5:
        ts = pd.to_datetime(t, dayfirst=True, errors="coerce")
    bad = int(ts.isna().sum())
    df = df.apply(pd.to_numeric, errors="coerce")
    df.index = pd.DatetimeIndex(ts, name="Timestamp")
    df = df[df.index.notna()]
    sheet = header_sheet(path)
    head = read_header(sheet) if sheet else {}
    missing = set(MISSING) | ({float(head["missing"])} if head.get("missing") is not None else set())
    n_missing = int(df.isin(list(missing)).sum().sum())
    df = df.mask(df.isin(list(missing)))
    sensors, seen = [], set()
    for c in df.columns:
        name, _, stat = c.rpartition(" ")
        if stat in STAT and name not in seen:
            seen.add(name)
            sensors.append(name)
    data, units, column_map, unread, count = {}, {}, [], [], {}
    for s in sensors:
        m = SENSOR.match(s)
        if not m:
            if s == "V":
                data["U_Batt"] = df["V Mean"]
                units["U_Batt"] = "V"
            else:
                unread.append(s)
            continue
        kind = KIND.get(m.group("kind"), "V")
        count[kind] = count.get(kind, 0) + 1
        h = float((channels.get(s) or {}).get("height_m") or head.get("heights", {}).get(s) or float(m.group("h")))
        base = f"{kind}{count[kind]}_{h:g}m"
        for stat, tag in STAT.items():
            col = f"{s} {stat}"
            if col in df.columns:
                v = df[col]
                if kind == "D" and stat == "Mean":
                    off = (channels.get(s) or {}).get("direction_offset_deg")
                    if off:
                        v = (v + float(off)) % 360.0
                        notes.append(f"ESMAP file: vane {s} north offset from the sensor settings added: {float(off):+g} deg.")
                data[f"{base}_{tag}"] = v
                units[f"{base}_{tag}"] = UNITS[kind]
        column_map.append({"esmap_column": s, "read_as": base})
    if not any(k.startswith("V") and k.endswith("_Avg") for k in data):
        raise ValueError("no anemometer columns (S80 Mean, NE60 Mean ...) in this ESMAP file")
    if unread:
        notes.append("ESMAP file: columns not understood and left out: " + ", ".join(unread[:8]) + ".")
    if sheet:
        notes.append(f"ESMAP file: sensor heights from the header sheet {sheet.name}.")
        if head.get("time_zone"):
            notes.append(_zone_note(head["time_zone"], "header sheet"))
        notes += [f"ESMAP header sheet: {x.rstrip('.')}." for x in head.get("notes", [])]
    else:
        notes.append("ESMAP file: no header sheet beside it, so heights are taken from the column names (S41 for a cup "
                     "at 40.5 m reads as 41 m). Put the published _header.xlsx beside the CSV, or give the heights in "
                     "the sensor settings.")
    out = pd.DataFrame(data, index=df.index).sort_index()
    out = out[~out.index.duplicated(keep="first")]
    step = out.index.to_series().diff().dropna()
    minutes = step.mode().iloc[0].total_seconds() / 60.0 if len(step) else 10.0
    station = head.get("site") or re.sub(r"(?i)^wind-measurements_|_wb-esmap_qc$", "", Path(path).stem)
    info = {"station": station, "model": "ESMAP wind measurement CSV", "serial": "", "os": "", "program": "ESMAP QC CSV",
            "signature": "", "table": f"{minutes:g} min", "names": ["TIMESTAMP"] + list(out.columns), "units": units,
            "bad_lines": bad, "format": FORMAT, "reader": READER, "notes": notes, "column_map": column_map,
            "missing_values": n_missing, "companions": [sheet] if sheet else []}
    if head.get("lat") is not None or head.get("elevation_m") is not None:   # read as file headers are (toa5_mast.header_site)
        info["site"] = {"lat": head.get("lat"), "lon": head.get("lon"), "elevation_m": head.get("elevation_m"),
                        "elevation_in_m": True}
        m = re.search(r"(?:GMT|UTC)\s*([+-]\d{1,2})(?::(\d{2}))?", head.get("time_zone") or "")
        if m:
            info["site"]["utc_offset_h"] = int(m.group(1)) + (1 if int(m.group(1)) >= 0 else -1) * int(m.group(2) or 0) / 60.0
    return info, out


def _zone_note(zone, where: str) -> str:
    if str(zone).strip().lower() in ("none", "nan", "-", "n/a", "not given"):
        return f"ESMAP file: the {where} gives no time zone, so the time stamps are kept as published."
    return f"ESMAP file: time stamps in {zone}, as the {where} gives them."


def _remarks(said: pd.Series | None, times: pd.Series, column_map: list) -> list:
    """The campaign's own remarks, one entry a column and reason: {"column", "reason", "sensor" (as read here, or None),
    "times"}. A remark names the column and gives the reason in brackets, several in one cell set apart by semicolons:
    "a80_wind_speed (erroneous - all zeros); t5_temperature (flat line);"."""
    if said is None or not len(said):
        return []
    names = {m["esmap_column"]: m["read_as"] for m in column_map}
    found: dict = {}
    for text, where in said.groupby(said).groups.items():
        at = times.loc[where].dropna()
        for m in REMARK.finditer(str(text)) if REMARK.search(str(text)) else []:
            found.setdefault((m.group(1).strip(), m.group(2).strip()), []).append(at)
        if not REMARK.search(str(text)):
            found.setdefault(("", str(text)[:200]), []).append(at)
    out = []
    for (col, reason), at in sorted(found.items()):
        first = col.partition("_")[0]
        like = [v for k, v in names.items() if k == first] or [v for k, v in names.items() if first and k.startswith(first)]
        out.append({"column": col, "reason": reason, "sensor": like[0] if len(like) == 1 else None,
                    "times": pd.DatetimeIndex(sorted(set(pd.concat(at))))})
    return out


def _read_later(path, channels: dict, layout: str):
    """The named-column mast layout and the LiDAR layout, into the same shape as read_esmap gives."""
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    df = pd.read_csv(io.StringIO(text), low_memory=False)
    df.columns = [str(c).strip() for c in df.columns]
    time_name = df.columns[0]
    t = df.pop(time_name).astype(str).str.strip()
    ts, bad = None, len(t) + 1
    for fmt in TIME_FORMATS:                         # one format for the whole file: never a guess record by record
        cand = pd.to_datetime(t, format=fmt, errors="coerce")
        n = int(cand.isna().sum())
        if n < bad:
            ts, bad = cand, n
        if n == 0:
            break
    notes = []
    if bad:
        notes.append(f"ESMAP file: {bad:,} of {len(t):,} time stamps could not be read and their records are left out.")
    comments = df.pop("Comments") if "Comments" in df.columns else None
    said = None
    if comments is not None:
        said = comments.dropna().astype(str).str.strip()
        said = said[said.ne("") & said.str.lower().ne("nan")]
        if len(said):
            notes.append(f"ESMAP file: the campaign's own remark on {len(said):,} of {len(df):,} records (why a value "
                         "was taken out or doubted) is kept as published (campaign_remarks.csv) and set against the checks, "
                         "sensor by sensor. It changes no result by itself.")
    df = df.apply(pd.to_numeric, errors="coerce")
    df = df.mask(df.isin(list(MISSING)))             # some campaigns write 9999 where others write nan
    df.index = pd.DatetimeIndex(ts, name="Timestamp")
    df = df[df.index.notna()]
    n_missing = int(df.isna().sum().sum())
    sheet = header_sheet(path)
    head = read_header(sheet) if sheet else {}
    data, units, column_map, left, count = {}, {}, [], [], {}
    base_of, avail = {}, {}
    for c in df.columns:
        extra = {}
        if layout == "named":
            sensor, _, rest = c.partition("_")
            what, _, stat = rest.rpartition("_")
            m = NAMED.match(sensor)
            kind = NAMED_WHAT.get((m.group("kind"), what)) if m else None
            if kind is None or stat not in NAMED_STAT:
                left.append(rest if m else c)
                continue
            tag, h = NAMED_STAT[stat], float(m.group("h"))
            if m.group("tag"):
                boom = NAMED_BOOM.match(m.group("tag"))
                extra = {"boom_deg": float(boom.group("deg"))} if boom else {"mark": m.group("tag")}
        else:
            av = LIDAR_AVAIL.match(_lidar_key(c))
            if av:
                avail[float(av.group("h"))] = c
                continue
            m = LIDAR.match(_lidar_key(c))
            if not m:
                left.append(re.sub(r"^\d+(?:\.\d+)?m ?", "", c))
                continue
            kind, tag = LIDAR_COL[m.group("what")]
            h = float(m.group("h"))
            sensor = f"{m.group('h')}m {'speed' if kind == 'V' else 'direction'}"
        if sensor not in base_of:
            count[kind] = count.get(kind, 0) + 1
            hh = float((channels.get(sensor) or {}).get("height_m") or h)
            base_of[sensor] = f"{kind}{count[kind]}_{hh:g}m"
            column_map.append({"esmap_column": sensor, "read_as": base_of[sensor], **extra})
        v = df[c]
        if kind == "D" and tag == "Avg":
            off = (channels.get(sensor) or {}).get("direction_offset_deg")
            if off:
                v = (v + float(off)) % 360.0
                notes.append(f"ESMAP file: vane {sensor} north offset from the sensor settings added: {float(off):+g} deg.")
        data[f"{base_of[sensor]}_{tag}"] = v
        units[f"{base_of[sensor]}_{tag}"] = UNITS[kind]
    if not any(k.startswith("V") and k.endswith("_Avg") for k in data):
        raise ValueError("no wind speed columns in this ESMAP file")
    if avail:
        carried = []
        for base in base_of.values():
            kind, h = base.split("_")[0].rstrip("0123456789"), float(base.split("_")[1].rstrip("m"))
            if kind in ("V", "D") and h in avail:
                data[f"{base}_Avail"] = df[avail[h]]
                units[f"{base}_Avail"] = "%"
                carried.append(h)
        if carried:
            notes.append("ESMAP LiDAR file: the data availability of each height is carried beside its speed and direction "
                         f"({', '.join(f'{h:g}' for h in sorted(set(carried)))} m), for the checks.")
    kinds_left = sorted(set(left))
    if kinds_left:
        notes.append("ESMAP file: columns not read (gusts, turbulence, vertical wind, instrument health and signal "
                     "figures, and weather readings that carry no height): " + ", ".join(kinds_left[:14])
                     + (f" and {len(kinds_left) - 14} more" if len(kinds_left) > 14 else "") + ".")
    if layout == "lidar":
        notes.append("ESMAP LiDAR file: each time stamp marks the END of its ten minutes, as published; it is not moved. "
                     "Shift it before comparing record by record with a mast whose stamps mark the start."
                     if "end of interval" in time_name.lower() or head.get("stamps_mark_end") else
                     "ESMAP LiDAR file: the file does not say whether a time stamp marks the start or the end of its ten "
                     "minutes; it is kept as published.")
    if sheet:
        notes.append(f"ESMAP file: site details from the header file {sheet.name}.")
        if head.get("time_zone"):
            notes.append(_zone_note(head["time_zone"], "header"))
        want = sorted({x["height_m"] for x in head.get("sensors", []) if x["kind"].lower() in ("anemometer", "lidar")})
        got = sorted({float(b.split("_")[1].rstrip("m")) for b in base_of.values() if b.startswith("V")})
        if want and want != got:
            notes.append("ESMAP file: the header lists wind speed at " + ", ".join(f"{h:g}" for h in want) + " m; the "
                         "data columns give " + ", ".join(f"{h:g}" for h in got) + " m. The data columns are used.")
        notes += [f"ESMAP header: {x.rstrip('.')}." for x in head.get("notes", [])]
    else:
        notes.append("ESMAP file: no header file beside it, so the position and time zone are not known from the file. "
                     "Put the published _header.csv beside the CSV, or enter them for the project.")
    out = pd.DataFrame(data, index=df.index).sort_index()
    out = out[~out.index.duplicated(keep="first")]
    step = out.index.to_series().diff().dropna()
    minutes = step.mode().iloc[0].total_seconds() / 60.0 if len(step) else 10.0
    station = head.get("site") or re.sub(r"(?i)^wind-measurements_|_wb-esmap_qc$", "", Path(path).stem)
    remarks = _remarks(said, ts, column_map)
    info = {"station": station, "model": "ESMAP LiDAR profile CSV" if layout == "lidar" else "ESMAP wind measurement CSV",
            "serial": "", "os": "", "program": "ESMAP QC CSV", "signature": "", "table": f"{minutes:g} min",
            "names": ["TIMESTAMP"] + list(out.columns), "units": units, "bad_lines": bad, "format": FORMAT,
            "reader": READER, "notes": notes, "column_map": column_map, "missing_values": n_missing, "layout": layout,
            "companions": [sheet] if sheet else [], "remarks": remarks}
    if head.get("lat") is not None or head.get("elevation_m") is not None:
        info["site"] = {"lat": head.get("lat"), "lon": head.get("lon"), "elevation_m": head.get("elevation_m"),
                        "elevation_in_m": True}
        m = re.search(r"(?:GMT|UTC)\s*([+-]\d{1,2})(?::(\d{2}))?", head.get("time_zone") or "")
        if m:
            info["site"]["utc_offset_h"] = int(m.group(1)) + (1 if int(m.group(1)) >= 0 else -1) * int(m.group(2) or 0) / 60.0
    return info, out
