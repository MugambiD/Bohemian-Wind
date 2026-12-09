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

Data: World Bank via ENERGYDATA.info, under a project funded by ESMAP. Usually CC BY 4.0; check each dataset.
"""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

import numpy as np
import pandas as pd

READER = "esmap.py 0.1.0-dev"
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


def _header_index(lines: list) -> int | None:
    for i, line in enumerate(lines[:2]):
        if line.strip().lower().startswith("datetime,"):
            return i
    return None


def looks_like_esmap(path) -> bool:
    """A CSV whose header starts with DateTime and names at least one cup as <direction><height> Mean."""
    if Path(path).suffix.lower() != ".csv":
        return False
    lines = _lines(path)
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
    for cand in (p.with_name(stem + "_header.xlsx"), p.with_name(stem + "_Header.xlsx")):
        if cand.is_file():
            return cand
    found = sorted(p.parent.glob(stem + "*header*.xlsx"))
    return found[0] if found else None


def read_header(xlsx) -> dict:
    """Heights by sensor name, position, time zone, missing-value code and the notes of an ESMAP header sheet."""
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
    return out


def _deg(v):
    try:
        return float(str(v).replace("°", "").strip())
    except (TypeError, ValueError):
        return None


def read_esmap(path, channels: dict | None = None):
    """(info, frame) in the shape loggers/toa5_mast.py works with: columns V1_80m_Avg, D1_77m_Avg, TA1_77m_Avg ..."""
    channels = channels or {}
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
            notes.append(f"ESMAP file: time stamps in {head['time_zone']}, as the header sheet gives them.")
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
            "missing_values": n_missing}
    if head.get("lat") is not None or head.get("elevation_m") is not None:   # read as file headers are (toa5_mast.header_site)
        info["site"] = {"lat": head.get("lat"), "lon": head.get("lon"), "elevation_m": head.get("elevation_m"),
                        "elevation_in_m": True}
        m = re.search(r"(?:GMT|UTC)\s*([+-]\d{1,2})(?::(\d{2}))?", head.get("time_zone") or "")
        if m:
            info["site"]["utc_offset_h"] = int(m.group(1)) + (1 if int(m.group(1)) >= 0 else -1) * int(m.group(2) or 0) / 60.0
    return info, out
