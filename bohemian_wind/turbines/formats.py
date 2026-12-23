"""Turbine files in and out.

Read: the program's own JSON; CSV and Excel tables (one row a wind speed, with the columns named; several densities as a
density column or as one column each; several modes as a mode column or as sheets); WAsP .wtg (XML, several tables by
density); the public "turbine-models" repository of NREL (a CSV and the YAML sheet beside it); windIO turbine files (the
IEA Wind reference turbines); and the turbine dictionary of FLORIS (wind_speed, power, thrust_coefficient), which is also
how this program hands its generic curve to a second wake engine.
Written: JSON (everything), CSV and .wtg (what those formats can hold; what they cannot is said).

Nothing is guessed in silence: a unit, a density or a rating that the file does not give is either typed by the user or
named in the notes that stay with the turbine. The text exports other wind programs write in a layout of their own have
no public description, so they are not read: ask for a .wtg or a CSV.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import date
from pathlib import Path
from xml.etree import ElementTree as ET

import numpy as np

from . import TurbineError
from .definition import RHO0, Mode, Provenance, Table, Temperature, Turbine, from_dict, split_class

SUFFIXES = (".json", ".csv", ".txt", ".tsv", ".xlsx", ".xlsm", ".wtg", ".yaml", ".yml")
MAX_BYTES = 20_000_000
GIVEN = ("name", "maker", "rated_kw", "rotor_m", "hub_heights_m", "air_density", "power_unit", "design_class", "regulation", "cut_in", "cut_out", "recut_in",
         "kind", "document", "document_date", "entered_by", "may_share", "licence", "credit")
TO_KW = {"kw": 1.0, "mw": 1000.0, "w": 0.001}
_META = {"name": "name", "turbine": "name", "turbinename": "name", "type": "name", "model": "name", "maker": "maker", "manufacturer": "maker", "ratedpower": "rated_kw",
         "nominalpower": "rated_kw", "rating": "rated_kw", "ratedpowerkw": "rated_kw", "ratedpowermw": "rated_mw", "rotordiameter": "rotor_m", "rotor": "rotor_m", "diameter": "rotor_m",
         "rotordiameterm": "rotor_m", "hubheight": "hub_heights_m", "hubheights": "hub_heights_m", "hubheightm": "hub_heights_m", "hubheightsm": "hub_heights_m",
         "airdensity": "air_density", "airdensitykgm3": "air_density", "density": "air_density", "designclass": "design_class", "iecclass": "design_class", "class": "design_class",
         "regulation": "regulation", "powerregulation": "regulation", "cutin": "cut_in", "cutinms": "cut_in", "cutinwindspeed": "cut_in", "cutout": "cut_out", "cutoutms": "cut_out",
         "cutoutwindspeed": "cut_out", "recutin": "recut_in", "recutinms": "recut_in", "document": "document", "documentdate": "document_date", "mode": "mode_line",
         "source": "kind", "licence": "licence", "credit": "credit", "mayshare": "may_share"}


def _float(v, what: str):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return float(v)
    s = str(v).strip().replace("\u00a0", "")
    if re.fullmatch(r"[-+]?\d+,\d+", s):                     # a decimal comma
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        raise TurbineError(f"{what} must be a number, not {v!r}.") from None


def _heights(v) -> list:
    if v in (None, ""):
        return []
    if isinstance(v, (int, float)):
        return [float(v)]
    # "110; 130", "110, 130" and "110,130" are two heights; "110,5" is one with a decimal comma
    parts = v if isinstance(v, (list, tuple)) else [x for x in re.split(r"[;/\s]+|,(?!\d)|,(?=\d{2,3}(?!\d))", re.sub(r"(?i)\s*m\b", " ", str(v))) if x]
    return [_float(x, "Hub height") for x in parts]


def _yes(v):
    if v is None or isinstance(v, bool):
        return v
    s = str(v).strip().lower()
    return True if s in ("yes", "true", "1", "y") else False if s in ("no", "false", "0", "n") else None


def _kw(values: list, unit: str, notes: list) -> list:
    unit = (unit or "").strip().lower()
    if not unit:
        notes.append("The file does not name the unit of the power: kW was taken.")
        unit = "kw"
    if unit not in TO_KW:
        raise TurbineError(f"The power unit {unit!r} is not known: kW, MW or W.")
    return [round(v * TO_KW[unit], 6) for v in values]


# ---------- tables in CSV and Excel ----------

def _column(text) -> dict | None:
    """What a column holds: {"what", "unit", "density"} from its heading, or None when the heading says nothing known."""
    raw = str("" if text is None else text).strip()
    low = raw.lower()
    if not low:
        return None
    unit = (re.search(r"[\[(]\s*([^\])]*)\s*[\])]", low) or [None, ""])[1].strip()
    bare = re.sub(r"[\[(][^\])]*[\])]", " ", low)
    d = re.search(r"(?<![\d.])((?:0[.,][7-9]\d*)|(?:1[.,][0-3]\d*))(?![\d.])", bare)
    dens = float(d.group(1).replace(",", ".")) if d else None
    key = re.sub(r"[^a-z]+", " ", bare).strip()
    unit = unit or ("mw" if re.search(r"\bmw\b", key) else "kw" if re.search(r"\bkw\b", key) else "w" if re.search(r"\bw\b", key) else "kn" if re.search(r"\bkn\b", key) else "")
    if re.search(r"\b(ct|c t|thrust coefficient|thrustcoefficient|thrust coeff)\b", key) or key.startswith("ct "):
        return {"what": "ct", "unit": "", "density": dens}
    if re.search(r"\b(cp|c p|power coefficient)\b", key):
        return {"what": "cp", "unit": "", "density": dens}
    if re.search(r"\bthrust\b", key):
        return {"what": "thrust", "unit": unit or "kn", "density": dens}
    if re.search(r"\b(lwa|sound power|sound|noise)\b", key):
        return {"what": "lwa", "unit": "dba", "density": None}
    if re.search(r"\b(air density|density|rho)\b", key) and not re.search(r"\bpower\b", key):
        return {"what": "density", "unit": "", "density": None}
    if re.search(r"\b(wind ?speed|windspeed|ws|v|u|speed)\b", key):
        return {"what": "ws", "unit": unit.replace(" ", "") or "m/s", "density": None}
    if re.search(r"\b(power|p|output|electrical power)\b", key):
        return {"what": "power", "unit": unit, "density": dens}
    if re.fullmatch(r"mode|operating mode|noise mode", key):
        return {"what": "mode", "unit": "", "density": None}
    if dens is not None and not key:                          # a bare density as a heading: power at that density
        return {"what": "power", "unit": unit, "density": dens}
    return None


def _split(rows: list) -> tuple:
    """(meta {key: value}, mode lines, index of the heading row or None) of a sheet."""
    meta, modes = {}, []
    for i, row in enumerate(rows):
        cells = [c for c in row if c not in (None, "")]
        cols = [_column(c) for c in row]
        kinds = [c["what"] for c in cols if c]
        if "ws" in kinds and ("power" in kinds or "ct" in kinds or "lwa" in kinds):
            return meta, modes, i
        if not cells:
            continue
        first = str(cells[0]).strip().lstrip("#").strip()
        if len(cells) == 1 and ":" in first:
            k, v = first.split(":", 1)
        elif str(cells[0]).strip().startswith("#") and ":" in first:         # the value held a delimiter
            k, v = first.split(":", 1)
            v = ",".join([v] + [str(c) for c in cells[1:]])
        elif len(cells) >= 2:
            k, v = first.rstrip(":"), cells[1]
        else:
            continue
        unit = (re.search(r"[\[(]\s*([a-zA-Z]+)\s*[\])]", str(k)) or [None, ""])[1].lower()
        key = _META.get(re.sub(r"[^a-z0-9]", "", re.sub(r"[\[(][^\])]*[\])]", "", str(k)).lower()))
        if key == "mode_line":
            modes.append(str(v).strip())
        elif key:
            v = v.strip() if isinstance(v, str) else v
            if key == "rated_mw" or key == "rated_kw":
                m = re.fullmatch(r"\s*([\d.,]+)\s*(kW|MW|W)?\s*", str(v), flags=re.I)
                if not m:
                    raise TurbineError(f"Rated power must be a number, not {v!r}.")
                f = TO_KW[(m.group(2) or unit or ("mw" if key == "rated_mw" else "kw")).lower()]
                key, v = "rated_kw", _float(m.group(1), "Rated power") * f
            elif key in ("rotor_m", "air_density", "cut_in", "cut_out", "recut_in") and v not in (None, ""):
                v = _float(re.sub(r"(?i)\s*(m/s|kg/m3|kg/m³|m)\s*$", "", str(v)), str(k))
            meta[key] = v
    return meta, modes, None


def _read_rows(rows: list, head: int, sheet: str, unit: str, notes: list) -> list:
    """[(mode name, density or None, ws, power kW or None, ct or None, cp or None, thrust N or None, lwa or None)] of a sheet."""
    cols = {i: c for i, c in enumerate(_column(x) for x in rows[head]) if c}
    find = lambda what, dens=None: next((i for i, c in cols.items() if c["what"] == what and (dens is None or c["density"] in (dens, None))), None)  # noqa: E731
    iw = find("ws")
    if cols[iw]["unit"] not in ("m/s", "ms", "ms-1", "m s-1"):
        raise TurbineError(f"The wind speeds are in {cols[iw]['unit']}: give them in m/s.")
    im, idn = find("mode"), find("density")
    dens = sorted({c["density"] for c in cols.values() if c["density"] is not None})
    named = lambda what: [c for c in cols.values() if c["what"] == what]  # noqa: E731
    if len(named("power")) > 1 and any(c["density"] is None for c in named("power")):
        raise TurbineError("There is more than one power column, and they do not say which air density each is for: name them for example 'Power 1.225 [kW]'.")
    out, data = {}, []
    for r, row in enumerate(rows[head + 1:], head + 2):
        if len(row) <= iw or row[iw] in (None, "") or str(row[iw]).strip().startswith("#"):
            continue
        try:
            data.append((r, row, _float(row[iw], "Wind speed")))
        except TurbineError:
            if data:                                              # text under the table ends it
                break
    cell = lambda row, i, what, r: None if i is None or i >= len(row) or row[i] in (None, "") else _float(row[i], f"{what}, row {r}")  # noqa: E731
    for r, row, v in data:
        mode = str(row[im]).strip() if im is not None and im < len(row) and row[im] not in (None, "") else sheet
        for d in dens or [None]:
            rho = d if d is not None else cell(row, idn, "Air density", r)
            ip = find("power", d)
            if d is not None and ip is None and find("ct", d) is None:
                continue
            g = out.setdefault((mode, rho), {"ws": [], "power": [], "ct": [], "cp": [], "thrust": [], "lwa": []})
            g["ws"].append(v)
            for what in ("power", "ct", "cp", "thrust", "lwa"):
                g[what].append(cell(row, find(what, d), what, r))
    power_units = {c["unit"] for c in named("power")}
    u = unit or next(iter(power_units), "")
    res = []
    for (mode, rho), g in out.items():
        full = {}
        for what in ("power", "ct", "cp", "thrust", "lwa"):
            col = g[what]
            if all(x is None for x in col):
                full[what] = None
            elif any(x is None for x in col):
                i = next(i for i, x in enumerate(col) if x is None)
                raise TurbineError(f"The {what} is empty at {g['ws'][i]:g} m/s: every row needs a value, or none.")
            else:
                full[what] = col
        if full["power"] is not None:
            full["power"] = _kw(full["power"], u, notes)
        if full["thrust"] is not None:
            tu = next(c["unit"] for c in named("thrust"))
            full["thrust"] = [x * {"kn": 1e3, "mn": 1e6, "n": 1.0}.get(tu, 1e3) for x in full["thrust"]]
        res.append((mode, rho, g["ws"], full["power"], full["ct"], full["cp"], full["thrust"], full["lwa"]))
    return res


def _from_sheets(sheets: dict, given: dict, notes: list) -> Turbine:
    from .definition import Sound  # noqa: PLC0415
    meta, lines, found = {}, [], []
    tabled = {}
    for name, rows in sheets.items():
        m, ml, head = _split(rows)
        meta = {**m, **meta}
        lines += ml
        if head is not None:
            tabled[name] = (rows, head)
    if not tabled:
        raise TurbineError("No power curve was found: the table needs a heading row with a wind speed (m/s) and a power (kW) column.")
    g = {**meta, **{k: v for k, v in given.items() if v not in (None, "", [])}}
    for name, (rows, head) in tabled.items():
        found += _read_rows(rows, head, name if len(tabled) > 1 else "Normal", g.get("power_unit") or "", notes)
    rotor = g.get("rotor_m")
    rotor = None if rotor in (None, "") else _float(rotor, "Rotor diameter")
    modes: dict = {}
    for mode, rho, ws, p, ct, cp, thrust, lwa in found:
        area = None if rotor is None else np.pi * rotor ** 2 / 4.0
        wind = None if area is None else 0.5 * area * np.asarray(ws, float) ** 3
        if rho is None and g.get("air_density") not in (None, ""):
            rho = _float(g["air_density"], "Air density")
        if rho is None and cp is not None and p is not None and wind is not None:        # the file's own two columns say it
            ok = (np.asarray(cp) > 0.05) & (np.asarray(ws) > 3)
            if ok.sum() >= 5:
                each = np.asarray(p)[ok] * 1000.0 / (np.asarray(cp)[ok] * wind[ok])
                mid = float(np.median(each))
                if abs(mid / RHO0 - 1) < 0.01:
                    rho = RHO0
                    notes.append(f"The file does not state the air density: {rho:g} kg/m³ was taken, which its own power and power coefficient columns agree with.")
                else:                                         # another density, or a coefficient before the generator's losses: not to be told apart
                    notes.append(f"The file does not state the air density, and its power is {100 * (mid / RHO0 - 1):+.1f} % from what its power coefficient gives at "
                                 f"{RHO0:g} kg/m³: another density, or a coefficient before the generator's losses. Take the density from the document.")
        if p is None and cp is not None and wind is not None:
            use = rho or RHO0
            p = [round(float(x), 3) for x in np.asarray(cp) * use * wind / 1000.0]
            notes.append(f"The power was worked out from the power coefficient at {use:g} kg/m³.")
            rho = use
        if ct is None and thrust is not None and area is not None and rho is not None:
            ct = [round(float(t / (0.5 * rho * area * v * v)), 5) if v > 0 else 0.0 for t, v in zip(thrust, ws)]
            notes.append("The thrust coefficient was worked out from the thrust force.")
        m = modes.setdefault(mode, Mode(mode, _kind_of(mode)))
        if lwa is not None and m.sound is None:
            m.sound = Sound(list(ws), list(lwa))
            notes.append(f"The wind speeds of the sound levels of {mode} were taken as hub height ones: check that in the document.")
        if p is not None:
            m.tables.append(Table(rho, list(ws), p, ct))
    for line in lines:                                          # "# mode: name | kind | cut-in | rated | cut-out | re-cut-in"
        parts = [x.strip() for x in line.split("|")]
        m = modes.get(parts[0])
        if m and len(parts) >= 6:
            m.kind = parts[1] or m.kind
            m.cut_in, m.rated_ws, m.cut_out, m.recut_in = ((None if x == "" else _float(x, "Mode line")) for x in parts[2:6])
    return _build(g, [m for m in modes.values() if m.tables], notes, bool(lines), given.get("_typed", given))


def _kind_of(name: str) -> str:
    low = name.lower()
    if re.search(r"storm|high.?wind", low):
        return "high-wind"
    if re.search(r"quiet|noise.?reduc|low.?noise|\bnr", low) or (re.search(r"noise mode|mode", low) and re.search(r"[1-9]", low) and not re.search(r"\b0\b", low)):
        return "noise-reduced"
    return "normal"


def _build(g: dict, modes: list, notes: list, marked: bool = False, typed: dict | None = None) -> Turbine:
    """The turbine from what the file and the user gave (g holds both; typed: what the user typed)."""
    if not modes:
        raise TurbineError("No power curve was found in the file.")
    if g.get("rotor_m") in (None, ""):
        raise TurbineError("The rotor diameter is not in the file: give it (rotor_m).")
    rated = g.get("rated_kw")
    if rated in (None, ""):
        first = next((m for m in modes if m.kind == "normal"), modes[0])
        rated = round(max(max(t.power_kw) for t in first.tables), 3)
        notes.append(f"The file does not state the rated power: {rated:,.0f} kW, the highest value of the curve, was taken.")
    for m in modes:
        if marked:
            continue
        for k in ("cut_in", "rated_ws", "cut_out", "recut_in"):
            if g.get(k) not in (None, "") and getattr(m, k) is None:
                setattr(m, k, _float(g[k], k))
        if m.cut_in is None and any(p > 0 for p in m.tables[0].power_kw):
            t = m.tables[0]
            m.cut_in = next(v for v, p in zip(t.ws, t.power_kw) if p > 0)
        if m.cut_out is None:
            t = m.tables[0]
            m.cut_out = max((v for v, p in zip(t.ws, t.power_kw) if p > 0), default=None)
            if m.cut_out is not None:
                notes.append(f"The cut-out of {m.name} is not in the file: {m.cut_out:g} m/s, the last wind speed with power, was taken.")
    if not any(m.kind == "normal" for m in modes):
        modes[0].kind = "normal"
    try:
        wc, tc = split_class(g.get("design_class"))
    except TurbineError:
        if typed and typed.get("design_class"):
            raise
        wc, tc = "", ""
        notes.append(f"The file's design class, {g['design_class']!r}, is not one of I, II, III or S with A+, A, B or C: it was left out.")
    try:
        hubs = _heights(g.get("hub_heights_m"))
    except TurbineError:
        if typed and typed.get("hub_heights_m"):
            raise
        hubs = []
        notes.append(f"The file's hub height, {g['hub_heights_m']!r}, is not a number: it was left out.")
    may = _yes(g.get("may_share"))
    kind = str(g.get("kind") or "user-defined")
    pv = Provenance(kind, str(g.get("document") or ""), str(g.get("document_date") or ""), str(g.get("entered_by") or ""), date.today().isoformat(), may,
                    str(g.get("licence") or ""), str(g.get("credit") or ""), notes=notes)
    return Turbine(str(g.get("name") or "").strip(), _float(rated, "Rated power"), _float(g["rotor_m"], "Rotor diameter"), hubs,
                   str(g.get("maker") or ""), str(g.get("regulation") or "pitch").lower(), wc, tc, {}, modes, Temperature(), "", pv)


# ---------- WAsP .wtg ----------

def _wtg(data: bytes, given: dict, notes: list) -> Turbine:
    if b"<!DOCTYPE" in data[:4000].upper() or b"<!ENTITY" in data.upper():
        raise TurbineError("The .wtg file declares entities of its own: it is not opened, for safety.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise TurbineError(f"The .wtg file is not whole: {e}.") from None
    if root.tag != "WindTurbineGenerator":
        raise TurbineError("This XML file is not a WAsP turbine (it should start with WindTurbineGenerator).")
    num = lambda el, k: None if el is None or el.get(k) in (None, "") else _float(el.get(k), k)  # noqa: E731
    modes: dict = {}
    for i, pt in enumerate(root.findall("PerformanceTable"), 1):
        rows = pt.findall("./DataTable/DataPoint")
        ws, p = [num(r, "WindSpeed") for r in rows], [num(r, "PowerOutput") for r in rows]
        ct = [num(r, "ThrustCoEfficient") for r in rows]
        if None in ws or None in p:
            raise TurbineError(f"Table {i} of the .wtg file has a row without a wind speed or a power.")
        rho, comment = num(pt, "AirDensity"), (pt.findtext("Comments") or "").strip().splitlines()
        name = base = comment[0].strip()[:60] if comment and comment[0].strip() else "Normal"
        n = 2
        while name in modes and any(t.air_density == rho for t in modes[name].tables):        # the same density again: another mode
            name, n = f"{base} ({n})", n + 1
        ss = pt.find("StartStopStrategy")
        m = modes.setdefault(name, Mode(name, _kind_of(name), [], num(ss, "LowSpeedCutIn"), None, num(ss, "HighSpeedCutOut"), num(ss, "HighSpeedCutIn")))
        m.tables.append(Table(rho, ws, _kw(p, "w", notes), None if None in ct else ct))
        if num(pt, "MaximumNoiseLevel"):
            text = f"The file gives {num(pt, 'MaximumNoiseLevel'):g} dB(A) as the highest sound power of {name}, without the wind speed."
            if text not in notes:
                notes.append(text)
    modes = {("Normal" if k == "" else k): v for k, v in modes.items()}
    if modes and not any(m.kind == "normal" for m in modes.values()):
        next(iter(modes.values())).kind = "normal"
    g = {"name": root.get("Description"), "maker": root.get("ManufacturerName"), "rotor_m": num(root, "RotorDiameter"),
         "hub_heights_m": [_float(h.text, "Hub height") for h in root.findall("./SuggestedHeights/Height") if h.text]}
    return _build({**g, **{k: v for k, v in given.items() if v not in (None, "", [])}}, list(modes.values()), notes, True, given)


def to_wtg(t: Turbine, path) -> list:
    """Write a WAsP .wtg file. Returns what the format could not hold."""
    f = lambda v: repr(float(v))  # noqa: E731
    root = ET.Element("WindTurbineGenerator", FormatVersion="1.01", Description=t.name, ManufacturerName=t.maker, ReferenceURI="", RotorDiameter=f(t.rotor_m))
    says = [f"Source: {t.provenance.kind}" + (f", {t.provenance.document}" if t.provenance.document else "")]
    says += ["NOT TO BE PASSED ON: the figures are private."] if t.private else []
    ET.SubElement(root, "Comments").text = "|".join(says)
    hs = ET.SubElement(root, "SuggestedHeights")
    for h in t.hub_heights_m:
        ET.SubElement(hs, "Height").text = f(h)
    normal = t.mode()
    for m in [normal] + [m for m in t.modes if m is not normal]:
        for tab in sorted(m.tables, key=lambda x: abs((x.air_density or RHO0) - RHO0)):             # the first table is what other programs open with
            last = "0.0" if tab.ct is None else f(tab.ct[-1])
            pt = ET.SubElement(root, "PerformanceTable", AirDensity=f(tab.air_density or RHO0), MaximumNoiseLevel=f(max(m.sound.lwa)) if m.sound else "0.0", BladePitchAngle="999.0",
                               DataStatus="Unknown", DataSource=t.provenance.document, ReferenceURI="", StationaryThrustCoEfficient=last)
            lo, hi = (m.cut_in if m.cut_in is not None else tab.ws[0]), (m.cut_out if m.cut_out is not None else tab.ws[-1])
            ET.SubElement(pt, "StartStopStrategy", LowSpeedCutOut=f(lo), LowSpeedCutIn=f(lo), HighSpeedCutIn=f(m.recut_in if m.recut_in is not None else hi), HighSpeedCutOut=f(hi))
            ET.SubElement(pt, "Comments").text = m.name
            dt = ET.SubElement(pt, "DataTable")
            for i, (v, p) in enumerate(zip(tab.ws, tab.power_kw)):
                at = {"WindSpeed": f(v), "PowerOutput": f(round(p * 1000.0, 3))}
                if tab.ct is not None:
                    at["ThrustCoEfficient"] = f(tab.ct[i])
                ET.SubElement(dt, "DataPoint", at)
    Path(path).write_bytes(b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8"))
    lost = ["rated power", "design class", "provenance beyond the document's name"]
    lost += ["sound by wind speed and octave band (only the highest level is kept)"] if any(m.sound for m in t.modes) else []
    lost += ["temperature limits"] if t.temperature != Temperature() else []
    return lost


# ---------- YAML: NREL turbine-models, windIO, FLORIS ----------

def _curve_dict(d: dict) -> dict | None:
    """The {"wind_speed", "power", "thrust_coefficient"} table of FLORIS and of this program, wherever it stands."""
    t = d.get("power_thrust_table") if isinstance(d.get("power_thrust_table"), dict) else d
    return t if isinstance(t.get("wind_speed"), list) and isinstance(t.get("power"), list) else None


def _from_mapping(d: dict, path: Path, given: dict, notes: list) -> Turbine:
    if d.get("format") or "rated_power_kw" in d:
        return from_dict(d)
    own = {k: v for k, v in given.items() if v not in (None, "", [])}
    c = _curve_dict(d)
    if c is not None:                                            # FLORIS, and this program's hand-over of its generic curve
        if "power_thrust_data_file" in c or "power_thrust_data_file" in d:
            raise TurbineError("This FLORIS turbine keeps its curves for several conditions in another file: choose one curve and give it as CSV.")
        g = {"name": d.get("turbine_type"), "rotor_m": d.get("rotor_diameter"), "hub_heights_m": d.get("hub_height"), "air_density": c.get("ref_air_density"), **own}
        n = {len(c[k]) for k in ("wind_speed", "power", "thrust_coefficient") if isinstance(c.get(k), list)}
        if len(n) != 1:
            raise TurbineError("The lists of wind speed, power and thrust coefficient are not the same length.")
        rows = [(float(v), float(p), None if not c.get("thrust_coefficient") else float(q)) for v, p, q in
                zip(c["wind_speed"], c["power"], c.get("thrust_coefficient") or [0.0] * len(c["power"]))]
        last = max((i for i, r in enumerate(rows) if r[1] > 0), default=len(rows) - 1)
        rows = rows[:last + 1]                                   # the zeros after the cut-out are not part of the curve
        rho = g.get("air_density")
        tab = Table(None if rho in (None, "") else _float(rho, "Air density"), [r[0] for r in rows], _kw([r[1] for r in rows], g.get("power_unit") or "kw", notes),
                    None if not c.get("thrust_coefficient") else [r[2] for r in rows])
        return _build(g, [Mode("Normal", "normal", [tab])], notes, typed=own)
    if isinstance(d.get("performance"), dict):                   # windIO
        pf = d["performance"]
        g = {"name": d.get("name"), "rotor_m": d.get("rotor_diameter"), "hub_heights_m": d.get("hub_height"), "cut_in": pf.get("cutin_wind_speed"), "rated_ws": pf.get("rated_wind_speed"),
             "cut_out": pf.get("cutout_wind_speed"), "rated_kw": None if pf.get("rated_power") is None else float(pf["rated_power"]) / 1000.0, **own}
        pc, cp, ct = pf.get("power_curve"), pf.get("Cp_curve"), pf.get("Ct_curve") or {}
        if pc:
            ws, p, rho = [float(v) for v in pc["power_wind_speeds"]], _kw([float(v) for v in pc["power_values"]], own.get("power_unit") or "w", notes), g.get("air_density")
        elif cp:
            ws = [float(v) for v in cp["Cp_wind_speeds"]]
            rho = _float(g.get("air_density") or RHO0, "Air density")
            wind = 0.5 * rho * np.pi * _float(g["rotor_m"], "Rotor diameter") ** 2 / 4.0 * np.asarray(ws) ** 3 / 1000.0
            p = np.asarray([float(v) for v in cp["Cp_values"]]) * wind
            if g.get("rated_kw"):
                p = np.minimum(p, float(g["rated_kw"]))
            p = [round(float(v), 3) for v in p]
            notes.append(f"The file gives a power coefficient, not a power: the power was worked out at {rho:g} kg/m³. If the coefficient is the rotor's, before the "
                         "generator's losses, the power is some per cent too high.")
        else:
            raise TurbineError("This windIO file has a thrust curve and a rating but no power curve: there is no energy to work out from it.")
        cts = None
        if ct:
            cts = [round(float(v), 5) for v in np.interp(ws, ct["Ct_wind_speeds"], ct["Ct_values"])]
        return _build(g, [Mode("Normal", "normal", [Table(None if rho in (None, "") else _float(rho, "Air density"), ws, p, cts)])], notes, typed=own)
    if d.get("power_curve_file"):                                # the sheet of NREL's turbine-models
        rel = Path(str(d["power_curve_file"]))
        for cand in (path.parents[2] / "data" / rel if len(path.parents) > 2 else path, path.with_name(rel.name), path.parent / rel):
            if cand.is_file() and cand.suffix.lower() == ".csv":
                return _csv(cand.read_bytes(), {**_nrel(d), **own, "_typed": own}, notes)
        raise TurbineError(f"The sheet names its curve file, {rel.name}, which is not beside it: put both in one folder.")
    raise TurbineError("The file is not a turbine in a layout the program knows (its own JSON, windIO, FLORIS, or a turbine-models sheet).")


def _nrel(d: dict) -> dict:
    g = {"name": d.get("name"), "rated_kw": d.get("rated_power"), "rotor_m": d.get("rotor_diameter"), "hub_heights_m": d.get("hub_height"), "cut_in": d.get("cut_in_wind_speed"),
         "rated_ws": d.get("rated_wind_speed"), "cut_out": d.get("cut_out_wind_speed"), "design_class": d.get("iec_class"), "maker": d.get("manufacturer") or "",
         "regulation": "stall" if "stall" in str(d.get("control") or "").lower() else "pitch"}
    return {k: v for k, v in g.items() if v not in (None, "")}


# ---------- the door ----------

def _text(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    raise TurbineError("The file is not text the program can read: save it as CSV (UTF-8).")


def _csv(data: bytes, given: dict, notes: list) -> Turbine:
    """The delimiter is the one under which a heading row with a wind speed and a power is found."""
    text = _text(data).replace("\r\n", "\n").replace("\r", "\n")
    tried = [list(csv.reader(io.StringIO(text), delimiter=d)) for d in (";", "\t", ",")]
    return _from_sheets({"Normal": next((rows for rows in tried if _split(rows)[2] is not None), tried[-1])}, given, notes)


def _yaml(text: str) -> dict:
    try:
        import yaml  # noqa: PLC0415  (comes with PyWake)
    except ImportError as e:  # pragma: no cover
        raise TurbineError("Reading a YAML file needs the PyYAML package (pip install pyyaml).") from e
    try:
        d = yaml.safe_load(text)
    except yaml.YAMLError as e:
        raise TurbineError(f"The YAML file could not be read: {str(e).splitlines()[0]}.") from None
    if not isinstance(d, dict):
        raise TurbineError("The YAML file holds no turbine.")
    return d


def read(path, **given) -> Turbine:
    """A turbine from a file. given: what the file does not say, or what the user corrects (see GIVEN); hub_heights_m is a list
    or a text such as "110, 130". The checks are not run here (definition.check)."""
    path = Path(path)
    unknown = sorted(set(given) - set(GIVEN))
    if unknown:
        raise TurbineError(f"{unknown[0]!r} is not something that can be given: {', '.join(GIVEN)}.")
    given = {k: v for k, v in given.items() if v not in (None, "", [])}
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES:
        raise TurbineError(f"{path.name}: this kind of file is not read. Send the turbine as {', '.join(SUFFIXES[:2])}, .xlsx, .wtg or .yaml.")
    if not path.is_file():
        raise TurbineError(f"The file was not found: {path}.")
    if path.stat().st_size > MAX_BYTES:
        raise TurbineError(f"{path.name} is larger than {MAX_BYTES // 1_000_000} MB: that is not a turbine file.")
    data, notes = path.read_bytes(), []
    if suffix == ".wtg":
        t = _wtg(data, given, notes)
    elif suffix in (".xlsx", ".xlsm"):
        import openpyxl  # noqa: PLC0415
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception as e:  # noqa: BLE001  (openpyxl raises many kinds)
            raise TurbineError(f"{path.name} could not be opened as an Excel file: {e}.") from None
        t = _from_sheets({ws.title: [list(r) for r in ws.iter_rows(values_only=True)] for ws in wb.worksheets}, given, notes)
        wb.close()
    elif suffix in (".json", ".yaml", ".yml"):
        text = _text(data)
        try:
            d = json.loads(text) if suffix == ".json" else _yaml(text)
        except json.JSONDecodeError as e:
            raise TurbineError(f"{path.name} is not a whole JSON file: {e}.") from None
        if not isinstance(d, dict):
            raise TurbineError(f"{path.name} holds no turbine.")
        t = _from_mapping(d, path, given, notes)
        if d.get("format"):                                     # its own file carries its own provenance: what the user gives goes on top
            _correct(t, given)
            return t
    else:
        sheet = path.parents[2] / "specs" / path.parent.name / f"{path.stem}.yaml" if len(path.parents) > 2 else None
        if sheet is not None and sheet.is_file():               # a curve of NREL's turbine-models, in its own folders
            given = {**_nrel(_yaml(_text(sheet.read_bytes()))), **given, "_typed": given}
        elif (m := re.fullmatch(r"(.+)_([\d.]+)(MW|kW)_([\d.]+)", path.stem)) and "rotor_m" not in given:
            given = {"name": path.stem, "rated_kw": float(m[2]) * TO_KW[m[3].lower()], "rotor_m": float(m[4]), **given}
            notes.append("The rating and the rotor diameter were read from the file's name.")
        t = _csv(data, given, notes)
    if not t.name:
        t.name = path.stem
        t.provenance.notes.append("The turbine is named after its file.")
    t.provenance.file_name, t.provenance.file_sha256 = path.name, hashlib.sha256(data).hexdigest()
    return t


def _correct(t: Turbine, given: dict) -> None:
    for k, v in given.items():
        if k == "design_class":
            t.wind_class, t.turbulence_class = split_class(v)
        elif k == "hub_heights_m":
            t.hub_heights_m = _heights(v)
        elif k in ("rated_kw", "rotor_m"):
            setattr(t, k, _float(v, k))
        elif k in ("name", "maker", "regulation"):
            setattr(t, k, str(v))
        elif k == "may_share":
            t.provenance.may_share = _yes(v)
        elif k in Provenance.__dataclass_fields__:
            setattr(t.provenance, k, str(v))
        elif k in ("cut_in", "cut_out", "recut_in"):
            setattr(t.mode(), k, _float(v, k))


def to_json(t: Turbine, path) -> list:
    Path(path).write_text(json.dumps(t.to_dict(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return []


def to_csv(t: Turbine, path) -> list:
    """One row a wind speed, with the mode and the air density as columns, and what the turbine is above the table."""
    b = lambda v: "" if v is None else f"{v:g}"  # noqa: E731
    p = t.provenance
    says = [("name", t.name), ("maker", t.maker), ("rated power (kW)", repr(t.rated_kw)), ("rotor diameter (m)", repr(t.rotor_m)),
            ("hub heights (m)", "; ".join(b(h) for h in t.hub_heights_m)), ("design class", t.iec_class), ("regulation", t.regulation), ("source", p.kind),
            ("document", p.document), ("document date", p.document_date), ("may share", "no" if t.private else "yes" if p.may_share else ""), ("licence", p.licence), ("credit", p.credit)]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        fh.write("".join(f"# {k}: {' '.join(str(v).split())}\n" for k, v in says if v))
        fh.write("".join(f"# mode: {m.name} | {m.kind} | {b(m.cut_in)} | {b(m.rated_ws)} | {b(m.cut_out)} | {b(m.recut_in)}\n" for m in t.modes))
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["mode", "air_density_kg_m3", "wind_speed_ms", "power_kw", "thrust_coefficient"])
        for m in t.modes:
            for tab in m.tables:
                for i, (v, q) in enumerate(zip(tab.ws, tab.power_kw)):
                    w.writerow([m.name, "" if tab.air_density is None else repr(tab.air_density), repr(v), repr(q), "" if tab.ct is None else repr(tab.ct[i])])
    lost = ["the limits of class S"] if t.class_limits else []
    lost += ["sound"] if any(m.sound for m in t.modes) else []
    lost += ["temperature limits"] if t.temperature != Temperature() else []
    return lost + (["restrictions"] if t.restrictions or any(m.restrictions for m in t.modes) else [])


WRITERS = {"json": to_json, "csv": to_csv, "wtg": to_wtg}


def write(t: Turbine, path) -> list:
    """Write a turbine as .json, .csv or .wtg by the path's ending. Returns what that format could not hold."""
    kind = Path(path).suffix.lower().lstrip(".")
    if kind not in WRITERS:
        raise TurbineError("A turbine is written as .json (everything), .csv or .wtg.")
    return WRITERS[kind](t, path)
