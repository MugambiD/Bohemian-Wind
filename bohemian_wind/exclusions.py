"""Exclusions and corrections an engineer decides: the third layer on a mast's records.

The records pass through three layers, each apart from the others:
  1. the automatic checks (qc.py), which flag what no wind can have done;
  2. the campaign's own remarks, shown beside the checks (loggers/esmap.py);
  3. this file: what a named person decided, line by line, with the reason.

The file is a CSV anyone can read. One line is one decision:

    from,to,sensor,action,factor,offset,direction_from,direction_to,reason,who,date
    2025-03-10 14:40,2025-04-02 09:10,V1 WS 80 m,leave out,,,,,Cup iced: 60 m cup reads normal wind,A. Engineer,2025-05-01
    2025-06-01,2025-08-14,V2,scale,1.012,0,,,Wrong slope in the logger: certificate gives 0.0462 not 0.0457,A. Engineer,2025-08-20
    2025-01-01,2025-02-11,D1,vane offset,,-28,,,Vane north mark 28 deg off: site visit photo,A. Engineer,2025-02-12

  from, to     the logger's own clock, both ends included. A date alone means the whole day.
  sensor       the name the program prints, its first word (V1, D2, Ch3), a height (80 m: every cup there), "all cups",
               "all vanes" or "all".
  action       leave out       the records are not used
               use other cup   the records are not used, and the other cup at that height stands in
               scale           factor x reading + offset (m/s for a cup)
               vane offset     degrees added to the direction
  direction_from, direction_to   optional: only while the wind blows from this sector, clockwise (a mast's shadow)
  reason, who  needed: a line without them stops the run. date: when it was decided.

Rules
- The logger files are never changed. A corrected sensor gets new columns beside its own, which stay as logged.
- The layer comes after the automatic checks. What they left out stays out: a correction never brings a record back.
- A record of a sensor is corrected once: two corrections of the same records stop the run.
- Corrections first, whatever the order of the lines, then exclusions: a sector is read on the corrected vane.
- A line that starts with # is not applied. Delete a line, or put # in front, and its effect is gone.
- With no file, nothing here runs and every result is what it was.

[COMPLIANCE] What the engineer decides is recorded, not judged. Results are screening estimates prepared by the user,
not an accredited or bankable assessment, and not for financing decisions.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

import numpy as np
import pandas as pd

from . import tables
from .analysis import direction_series, height_series, momm
from .points import DIRECTION_STATS, LEVEL_STATS

COLUMNS = ("from", "to", "sensor", "action", "factor", "offset", "direction_from", "direction_to", "reason", "who", "date")
NEEDED = ("from", "to", "sensor", "action", "reason", "who")
ACTIONS = ("leave out", "use other cup", "scale", "vane offset")
FLAG = "engineer"                    # the name of this layer among a sensor's flags
FACTOR_LIMITS = (0.05, 20.0)         # wide enough for a decimal point in the wrong place, narrow enough for a typing slip
OFFSET_LIMIT = 5.0                   # m/s, or the sensor's own unit
SAME_HEIGHT_M = 1.0                  # a height given within this of a cup is that cup's (as heights.pick)
UNSIGNED = {"", "?", "-", "tbd", "tbc", "n/a", "na", "none", "unsigned", "name", "who", "sign here"}
ISO_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
ISO_TIME = re.compile(r"^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2})?$")


class ExclusionError(ValueError):
    """The file cannot be applied; the message says which line and why."""


@dataclass
class Line:
    """One decision of the file."""
    number: int                      # the line in the file, as a text editor counts
    start: pd.Timestamp
    end: pd.Timestamp
    sensor: str
    action: str
    reason: str
    who: str
    date: str = ""
    factor: float = 1.0
    offset: float = 0.0
    dir_from: float | None = None
    dir_to: float | None = None

    def says(self) -> str:
        sect = "" if self.dir_from is None else f", wind from {self.dir_from:g} to {self.dir_to:g} deg"
        what = {"leave out": "left out", "use other cup": "set aside for the other cup",
                "scale": f"corrected (x {self.factor:g}{f' {self.offset:+g}' if self.offset else ''})",
                "vane offset": f"turned by {self.offset:+g} deg"}[self.action]
        return f"{self.sensor} {what}, {self.start:%d %b %Y %H:%M} to {self.end:%d %b %Y %H:%M}{sect}"


@dataclass
class Layer:
    """What the file did. ds, qc, sensors and all_sensors take the place of the ones given."""
    ds: object
    qc: dict
    sensors: list
    all_sensors: list
    lines: list
    table: pd.DataFrame              # one row a line: what it asked for and how many records it touched
    effect: pd.DataFrame             # one row a height: the mean wind with and without the layer
    notes: list = field(default_factory=list)
    cautions: list = field(default_factory=list)
    file: str = ""
    sha256: str = ""

    def record(self) -> dict:
        """For a run's folder: everything needed to say what was decided, by whom, and what it changed."""
        t = self.table.copy()
        for c in ("from", "to"):
            t[c] = t[c].astype(str)
        return {"file": self.file, "sha256": self.sha256, "lines": t.to_dict("records"), "effect": self.effect.to_dict("records"),
                "notes": self.notes, "cautions": self.cautions}


# ---------- reading ----------

def _text(path) -> str:
    try:
        return tables.text_of(path) if Path(path).suffix.lower() in tables.WORKBOOKS else tables.decode(Path(path).read_bytes(), Path(path).name)
    except tables.TableError as e:
        raise ExclusionError(str(e)) from e


def _when(text: str, last: bool):
    """A time of the file, or None when it is not written the one way that cannot be misread."""
    t = text.strip()
    if ISO_DAY.match(t):
        d = pd.to_datetime(t, format="%Y-%m-%d", errors="coerce")
        return None if pd.isna(d) else d + pd.Timedelta(days=1) - pd.Timedelta(seconds=1) if last else d
    if ISO_TIME.match(t):
        d = pd.to_datetime(t.replace("T", " "), errors="coerce")
        return None if pd.isna(d) else d
    return None


def read(path) -> list:
    """The lines of the file, checked. Everything that is wrong is said at once, so the file is mended in one go."""
    p = Path(path)
    if not p.is_file():
        raise ExclusionError(f"The exclusions file was not found: {p}")
    rows = _text(p).splitlines()
    kept = [(i, r) for i, r in enumerate(rows, 1) if r.strip() and not r.lstrip().startswith("#") and r.strip(" ,;\t")]
    if not kept:
        return []
    head_no, head = kept[0]
    sep = max(",;\t", key=head.count)
    names = [h.strip().lower().replace(" ", "_") for h in next(csv.reader([head], delimiter=sep))]
    names = names[:len(names) - next((i for i, n in enumerate(reversed(names)) if n), len(names))]      # empty columns a spreadsheet adds
    wrong = [n for n in names if n not in COLUMNS]
    gone = [n for n in NEEDED if n not in names]
    if gone or wrong or len(set(names)) != len(names):
        raise ExclusionError(f"{p.name}, line {head_no}: the first line must name the columns: {', '.join(COLUMNS)}."
                             + (f" Not known: {', '.join(repr(w) for w in wrong)}." if wrong else "") + (f" Missing: {', '.join(gone)}." if gone else ""))
    out, bad = [], []
    for no, raw in kept[1:]:
        cells = [c.strip() for c in next(csv.reader([raw], delimiter=sep))]
        if len(cells) > len(names) and any(cells[len(names):]):
            bad.append(f"line {no}: more cells than columns. A reason that holds a '{sep}' must stand in double quotes")
            continue
        r = dict(zip(names, cells + [""] * len(names)))
        line, why = _line(no, r, sep)
        bad += [f"line {no}: {w}" for w in why]
        if line is not None:
            out.append(line)
    if bad:
        raise ExclusionError(f"{p.name} was not applied. " + "; ".join(bad[:12]) + (f"; and {len(bad) - 12} more" if len(bad) > 12 else "") + ".")
    return out


def _line(no: int, r: dict, sep: str) -> tuple:
    bad = []

    def number(key, low, high, what):
        t = r.get(key, "")
        if t == "":
            return None
        try:
            v = float(t.replace(",", ".") if sep != "," else t)
        except ValueError:
            bad.append(f"{what} must be a number, not {t!r}")
            return None
        if not np.isfinite(v) or not low <= v <= high:
            bad.append(f"{what} must lie between {low:g} and {high:g}, not {t}")
            return None
        return v

    a, b = _when(r["from"], False), _when(r["to"], True)
    for v, k in ((a, "from"), (b, "to")):
        if v is None:
            bad.append(f"{k!r} is empty: every line needs both times" if not r[k] else
                       f"{k!r} must be written 2025-03-31 or 2025-03-31 14:40, not {r[k]!r} (a spreadsheet may have rewritten it: format the column as text)")
    if a is not None and b is not None and a > b:
        bad.append(f"it ends ({r['to']}) before it starts ({r['from']})")
    action = re.sub(r"[\s_]+", " ", r["action"].strip().lower())
    if action not in ACTIONS:
        bad.append(f"the action must be one of: {', '.join(ACTIONS)}; not {r['action']!r}")
    if not r["sensor"]:
        bad.append("no sensor is named (a sensor, a height such as 80 m, all cups, all vanes or all)")
    if not r["reason"]:
        bad.append("no reason is given: say why, so that someone else can check it")
    if r["who"].lower() in UNSIGNED:
        bad.append("nobody has signed it: put your name under 'who', or delete the line")
    if r.get("date") and _when(r["date"], False) is None:
        bad.append(f"the date must be written 2025-03-31, not {r['date']!r}")
    factor = number("factor", *FACTOR_LIMITS, "the factor")
    turn = action == "vane offset"
    offset = number("offset", *((-360.0, 360.0) if turn else (-OFFSET_LIMIT, OFFSET_LIMIT)), "the offset")
    lo, hi = number("direction_from", 0.0, 360.0, "direction_from"), number("direction_to", 0.0, 360.0, "direction_to")
    if bool(r.get("direction_from")) != bool(r.get("direction_to")):
        bad.append("give both direction_from and direction_to, or neither")
    if turn and (r.get("direction_from") or r.get("direction_to")):
        bad.append("a vane offset cannot depend on the direction")
    if action in ("leave out", "use other cup") and (factor is not None or offset is not None):
        bad.append(f"a factor or an offset does nothing with '{action}': did you mean 'scale'?")
    if turn and factor is not None:
        bad.append("a vane offset takes degrees under 'offset' and no factor")
    if turn and not bad and not offset:
        bad.append("the vane offset is empty or 0: it changes nothing")
    if action == "scale" and not bad and (factor in (None, 1.0)) and not offset:
        bad.append("the factor is 1 and the offset 0: it changes nothing")
    if bad:
        return None, bad
    return Line(no, a, b, r["sensor"], action, r["reason"], r["who"], r.get("date", ""), 1.0 if factor is None else factor, offset or 0.0, lo, hi), []


# ---------- which sensors a line means ----------

def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", str(s).replace("–", "-").replace("—", "-")).strip().casefold()


def _match(line: Line, sensors: list) -> list:
    """The sensors a line names. ExclusionError when there is none, or when the name fits several different ones."""
    want = _norm(line.sensor)
    cups = [s for s in sensors if s.kind == "wind_speed"]
    vanes = [s for s in sensors if s.kind == "wind_direction"]
    if want in ("all", "all sensors"):
        found = list(sensors)
    elif want in ("all cups", "all anemometers"):
        found = cups
    elif want == "all vanes":
        found = vanes
    elif m := re.fullmatch(r"(\d+(?:\.\d+)?) ?m?", want):
        h = float(m.group(1))
        near = min((s.height for s in cups if s.height), key=lambda x: abs(x - h), default=None)
        found = [s for s in cups if s.height == near] if near is not None and abs(near - h) <= SAME_HEIGHT_M else []
    else:
        found = [s for s in sensors if _norm(s.label) == want]
        if not found:                                             # V1, D2 (its first word) or Ch3 (its channel)
            found = [s for s in sensors if _norm(s.label).split(" ")[0] == want or f"(ch{s.channel})" in _norm(s.label) and want == f"ch{s.channel}"]
        if not found:
            some = [s for s in sensors if _norm(s.label).startswith(want + " ")]
            if len(some) == 1:
                found = some
            elif some:
                raise ExclusionError(f"line {line.number}: {line.sensor!r} fits {' and '.join(s.label for s in some)}. Write one of them in full.")
    if not found:
        raise ExclusionError(f"line {line.number}: no sensor here is called {line.sensor!r}. The sensors are: " + ", ".join(s.label for s in sensors) + ".")
    if line.action == "vane offset":
        found = [s for s in found if s.kind == "wind_direction"]
        if not found:
            raise ExclusionError(f"line {line.number}: a vane offset needs a vane, and {line.sensor!r} is none.")
    if line.action == "use other cup" or line.dir_from is not None:
        found = [s for s in found if s.kind == "wind_speed"]
        if not found:
            raise ExclusionError(f"line {line.number}: " + (f"'use other cup' needs a cup, and {line.sensor!r} is none." if line.action == "use other cup"
                                                            else "a direction range applies to cups only."))
    if line.action == "scale" and any(s.kind == "wind_direction" for s in found):
        raise ExclusionError(f"line {line.number}: a direction is not scaled. Use 'vane offset' for a vane.")
    if line.action == "scale" and len({s.kind for s in found}) > 1:
        raise ExclusionError(f"line {line.number}: one factor cannot be right for {line.sensor!r}, sensors of different kinds. Name one.")
    return found


def in_sector(deg, lo: float, hi: float) -> np.ndarray:
    """True where the direction lies in the sector from lo clockwise to hi (350 to 20 goes through north)."""
    d = np.asarray(deg, dtype=float)
    span = (hi - lo) % 360.0 or 360.0
    with np.errstate(invalid="ignore"):
        return np.isfinite(d) & (((d - lo) % 360.0) <= span)


# ---------- applying ----------

def _correct(data: pd.DataFrame, s, m: np.ndarray, line: Line) -> dict:
    """{new column: values} of a sensor over the records m: the logged columns stay as they are."""
    out = {}
    for stat, col in s.cols.items():
        x = data[col].astype(float)
        if s.kind == "wind_direction":
            y = (x + line.offset) % 360.0 if stat in DIRECTION_STATS else x
        elif stat == "SD":
            y = x * line.factor
        elif stat in LEVEL_STATS:
            y = x * line.factor + line.offset
            if s.kind == "wind_speed":
                y = y.clip(lower=0.0)
        else:
            y = x
        out[stat] = x.where(~m, y)
    return out


def _means(ds, qc: dict, sensors: list) -> dict:
    hs, _ = height_series(ds, qc, sensors)
    step = qc["time"].get("interval_s") or 600.0
    return {h: (float(d["ws"].mean()), int(d["ws"].notna().sum()), momm(d["ws"], step)[0]) for h, d in hs.items()}


def apply(path, ds, qc: dict, sensors: list, all_sensors: list | None = None) -> Layer:
    """The layer of one file on a mast whose automatic checks have run (qc: qc.run_qc and what follows it).
    sensors: those the statistics use; all_sensors: every one the checks looked at (none given: the same list).
    What is given is not changed: the Layer holds new objects."""
    p = Path(path)
    lines = read(p)
    everyone = list(all_sensors) if all_sensors is not None else list(sensors)
    everyone = [s for s in everyone if s.avg_col and s.label in qc["valid"]]
    bad, asked = [], []
    for ln in lines:
        try:
            asked.append((ln, _match(ln, everyone)))
        except ExclusionError as e:
            bad.append(str(e))
    if bad:
        raise ExclusionError(f"{p.name} was not applied. " + " ".join(bad))
    idx = ds.data.index
    span = {ln.number: np.asarray((idx >= ln.start) & (idx <= ln.end)) for ln, _ in asked}
    new_cols: dict = {}                                                       # label -> {stat: series}
    done: dict = {}                                                           # label -> {record position: line}
    touched = {ln.number: {} for ln, _ in asked}
    frame, now = ds.data, {}

    def sensor_now(s):
        return now.get(s.label, s)

    def direction(s, data):
        vanes = [sensor_now(v) for v in (sensors if any(v.kind == "wind_direction" for v in sensors) else everyone) if v.kind == "wind_direction"
                 and v.label in qc["valid"]]
        return direction_series(data, qc["valid"], s.height, vanes)

    def mask_of(ln, s, data):
        m = span[ln.number]
        if ln.dir_from is not None:
            d = direction(s, data)
            if d is None:
                raise ExclusionError(f"{p.name} was not applied. line {ln.number}: a direction range needs a vane, and none has usable data.")
            m = m & in_sector(d.to_numpy(), ln.dir_from, ln.dir_to)
        return m

    # corrections: vanes first, so that a sector is read on the corrected direction
    for ln, who in sorted((x for x in asked if x[0].action in ("vane offset", "scale")), key=lambda x: x[0].action != "vane offset"):
        for s in who:
            m = mask_of(ln, s, frame)
            before = done.setdefault(s.label, np.zeros(len(idx), int))
            again = m & (before > 0)
            if again.any():
                raise ExclusionError(f"{p.name} was not applied. Lines {before[again][0]} and {ln.number} both correct {s.label} on "
                                     f"{idx[again][0]:%Y-%m-%d %H:%M}: a record is corrected once. Join them, or part their times.")
            before[m] = ln.number
            touched[ln.number][s.label] = m
            cur = sensor_now(s)
            fixed = _correct(frame, cur, m, ln)
            new_cols.setdefault(s.label, {}).update({cur.cols[k] if cur.cols[k].endswith(" (corrected)") else f"{cur.cols[k]} (corrected)": v for k, v in fixed.items()})
            now[s.label] = replace(s, cols={k: c if c.endswith(" (corrected)") else f"{c} (corrected)" for k, c in cur.cols.items()})
            frame = pd.concat([ds.data, pd.DataFrame({c: v for d in new_cols.values() for c, v in d.items()}, index=idx)], axis=1)
    # exclusions
    out_of = {}
    for ln, who in (x for x in asked if x[0].action in ("leave out", "use other cup")):
        for s in who:
            m = mask_of(ln, s, frame)
            touched[ln.number][s.label] = m
            out_of[s.label] = out_of.get(s.label, np.zeros(len(idx), bool)) | m
    flags = {k: dict(v) for k, v in qc["flags"].items()}
    valid = dict(qc["valid"])
    for lab, m in out_of.items():
        logged = ds.data[next(s for s in everyone if s.label == lab).avg_col].notna().to_numpy()
        flags[lab][FLAG] = pd.Series(m & logged, index=idx)
        valid[lab] = valid[lab] & ~flags[lab][FLAG]
    qc2 = {**qc, "flags": flags, "valid": valid}
    ds2 = replace(ds, data=frame) if new_cols else ds
    swap = lambda ss: [now.get(s.label, s) for s in ss]                       # noqa: E731
    used, every = swap(sensors), swap(all_sensors if all_sensors is not None else sensors)
    # other cups that stand in must be there
    by_label = {s.label: s for s in everyone}
    rows, cautions = [], []
    for ln, who in asked:
        n = {"records_logged": 0, "in_use_before": 0, "given_by_other_cup": None}
        for s in who:
            m = touched[ln.number][s.label]
            logged, was = ds.data[s.avg_col].notna().to_numpy(), qc["valid"][s.label].to_numpy(dtype=bool)
            n["records_logged"] += int((m & logged).sum())
            n["in_use_before"] += int((m & was).sum())
            if ln.action == "use other cup":
                mates = [c for c in by_label.values() if c.kind == "wind_speed" and c.label != s.label and c.height is not None and s.height is not None
                         and abs(c.height - s.height) < 0.05]
                if not mates:
                    raise ExclusionError(f"{p.name} was not applied. line {ln.number}: {s.label} has no other cup at its height. Use 'leave out'.")
                other = np.any([valid[c.label].to_numpy(dtype=bool) for c in mates], axis=0)
                n["given_by_other_cup"] = (n["given_by_other_cup"] or 0) + int((m & was & other).sum())
        if ln.action == "use other cup" and n["given_by_other_cup"] < n["in_use_before"]:
            cautions.append(f"Line {ln.number}: the other cup has no usable reading in {n['in_use_before'] - n['given_by_other_cup']:,} of the "
                            f"{n['in_use_before']:,} records; those are left empty.")
        if n["records_logged"] == 0:
            cautions.append(f"Line {ln.number} ({ln.says()}) touched no record: check its times and its sensor.")
        elif n["in_use_before"] == 0:
            cautions.append(f"Line {ln.number} ({ln.says()}) changed nothing: the automatic checks had left out all of its {n['records_logged']:,} records already.")
        if ln.action == "scale" and not 0.8 <= ln.factor <= 1.25:
            cautions.append(f"Line {ln.number}: a factor of {ln.factor:g} is a large correction. Look at the certificate and the logger's slope again.")
        rows.append({"line": ln.number, "from": ln.start, "to": ln.end, "sensor": ln.sensor, "applies_to": "; ".join(s.label for s in who), "action": ln.action,
                     "factor": ln.factor if ln.action == "scale" else None, "offset": ln.offset if ln.action in ("scale", "vane offset") else None,
                     "direction_from": ln.dir_from, "direction_to": ln.dir_to, "reason": ln.reason, "who": ln.who, "date": ln.date, **n})
    table = pd.DataFrame(rows, columns=["line", "from", "to", "sensor", "applies_to", "action", "factor", "offset", "direction_from", "direction_to",
                                        "reason", "who", "date", "records_logged", "in_use_before", "given_by_other_cup"])
    without, with_ = _means(ds, qc, sensors), _means(ds2, qc2, used)
    effect = pd.DataFrame([{"height_m": float(h), "mean_without": without[h][0], "mean_with": with_[h][0],
                            "change_pct": 100.0 * (with_[h][0] / without[h][0] - 1.0) if without[h][0] else np.nan,
                            "records_without": without[h][1], "records_with": with_[h][1],
                            "momm_without": without[h][2], "momm_with": with_[h][2]} for h in sorted(without, reverse=True)],
                          columns=["height_m", "mean_without", "mean_with", "change_pct", "records_without", "records_with", "momm_without", "momm_with"])
    sha = hashlib.sha256(p.read_bytes()).hexdigest()
    notes = []
    if lines:
        notes.append(f"Exclusions and corrections decided by an engineer: {len(lines)} line{'s' if len(lines) != 1 else ''} of {p.name} applied after the "
                     f"automatic checks (SHA-256 {sha[:16]}). The logger files are unchanged; without the file the figures are the ones given as 'without'.")
        for r, ln in zip(rows, lines):
            notes.append(f"Line {ln.number}: {ln.says()}. {r['records_logged']:,} records, {r['in_use_before']:,} of them in use before. Reason: {ln.reason.rstrip('.')}. "
                         f"Decided by {ln.who}{f', {ln.date}' if ln.date else ', no date given'}.")
        for e in effect.to_dict("records"):
            same = e["records_with"] == e["records_without"] and e["mean_with"] == e["mean_without"]
            notes.append(f"{e['height_m']:g} m: the layer changes nothing." if same else
                         f"{e['height_m']:g} m: no valid record is left with the layer ({e['records_without']:,} without)." if not e["records_with"] else
                         f"{e['height_m']:g} m: mean of all valid records {e['mean_with']:.3f} m/s with the layer, {e['mean_without']:.3f} m/s without "
                         f"({e['change_pct']:+.2f} %); {e['records_with']:,} valid records with, {e['records_without']:,} without.")
    return Layer(ds2, qc2, used, every, lines, table, effect, notes, cautions, p.name, sha)


def write(layer: Layer, run_dir) -> None:
    """exclusions.json (everything, for programs) and exclusions_applied.csv (the lines with their counts) in a run folder."""
    from . import jsonout  # noqa: PLC0415
    run_dir = Path(run_dir)
    (run_dir / "exclusions.json").write_text(jsonout.dumps(layer.record(), indent=1, default=str), encoding="utf-8")
    (run_dir / "exclusions_applied.csv").write_bytes(layer.table.to_csv(index=False, lineterminator="\n").encode("utf-8"))


def draft(rows: list) -> str:
    """The text of a file for an engineer to sign. rows: dicts with any of COLUMNS; 'who' is left empty on purpose, so the
    file is refused until a person has put a name to each line. A row with "instead": True is another way to treat the one
    above it: it is written with a # in front, so that the two are never applied together by oversight."""
    buf = io.StringIO()
    buf.write("# A draft. Nothing here is applied until you put your name under 'who' on the lines you agree with. Delete the others.\n")
    w = csv.DictWriter(buf, COLUMNS, extrasaction="ignore", lineterminator="\n", restval="")
    w.writeheader()
    for r in rows:
        if r.get("instead"):
            buf.write("# Or, in place of the line above (then put a # in front of that one, and take it away here):\n#")
        w.writerow({**{k: ("" if v is None else v) for k, v in r.items()}, "who": "", "date": ""})
    return buf.getvalue()
