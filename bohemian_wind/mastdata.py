"""One mast's records, read and checked, for the tools that look at single sensors (sensor health, sensor uncertainty,
wind profiles). It writes no report and no wind climate: that is the mast analysis itself.

The reading and the checks are the program's own, in the same order as a mast run (pipeline.py, loggers/toa5_mast.py):
nothing is judged here that is not judged there.

[COMPLIANCE] Screening data only: not an accredited or bankable assessment, and not for financing decisions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from . import odd_cup
from . import unopened as _unopened
from .qc import build_sensors, run_qc
from .sympro import Dataset

COMPASS = {"N": 0.0, "NE": 45.0, "E": 90.0, "SE": 135.0, "S": 180.0, "SW": 225.0, "W": 270.0, "NW": 315.0}


class MastError(RuntimeError):
    """The records cannot be read; the message says how to put it right."""


@dataclass
class Mast:
    ds: Dataset
    qc: dict
    sensors: list                                 # those a mast run would use
    format: str
    name: str = ""
    lat: float | None = None
    lon: float | None = None
    elevation_m: float | None = None
    utc_offset_h: float | None = None             # of the logger's clock, when the files say
    booms: dict = field(default_factory=dict)     # {sensor label: bearing of its boom, degrees}
    duplicates: int = 0
    notes: list = field(default_factory=list)
    layer: object = None                          # exclusions.Layer, when a file was given
    lidar: bool = False
    unread: list = field(default_factory=list)    # raw files without a text: [(file, why)]

    def cups(self) -> list:
        return [s for s in self.sensors if s.kind == "wind_speed" and s.height and s.label in self.qc["valid"]]

    def vanes(self) -> list:
        return [s for s in self.sensors if s.kind == "wind_direction" and s.label in self.qc["valid"]]

    def series(self, s, stat: str = "Avg") -> pd.Series:
        """A sensor's records that passed the checks (and the engineer's layer)."""
        c = s.cols.get(stat)
        if c is None or c not in self.ds.data:
            return pd.Series(float("nan"), index=self.ds.data.index)
        return self.ds.data[c].where(self.qc["valid"][s.label])

    def of_kind(self, kind: str) -> list:
        return [s for s in self.sensors if s.kind == kind and s.label in self.qc["valid"]]


def parse_booms(text: str | None) -> dict:
    """"V1=0, V2=180" or "V1=N; V2=S" into {name: degrees}. ValueError names what is wrong."""
    out = {}
    for part in re.split(r"[;,\n]", text or ""):
        if not part.strip():
            continue
        name, eq, deg = part.partition("=")
        deg = deg.strip().rstrip("°").strip()
        v = COMPASS.get(deg.upper())
        if v is None:
            try:
                v = float(deg) % 360.0
            except ValueError:
                v = None
        if not eq or v is None or not name.strip():
            raise ValueError(f"Boom directions are written V1=0, V2=180 (degrees from north, where the boom points); {part.strip()!r} is not.")
        out[name.strip()] = v
    return out


def _utc(text) -> float | None:
    m = re.search(r"(?:GMT|UTC)\s*([+-]\s*\d{1,2})?(?::(\d{2}))?", str(text or ""), re.I)
    if not m:
        return None
    h = float((m.group(1) or "0").replace(" ", ""))
    return h + (1 if h >= 0 else -1) * int(m.group(2) or 0) / 60.0


def _num(v):
    try:
        x = float(str(v).strip())
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def open_mast(path, work_dir, log=print, exclusions=None, booms: dict | None = None, other_heights: bool = True) -> Mast:
    """Read and check a mast's logger files (a folder, one file or an archive). work_dir: where archives are unpacked."""
    from . import intake, paths  # noqa: PLC0415
    from .intake import summary, unpack  # noqa: PLC0415
    path = paths.tidy(path)
    if not path.exists():
        raise MastError(f"Not found: {path}{paths.too_long(path)}")
    if summary.find(path):
        raise MastError("Monthly summary tables hold no records of the single sensors. This needs the logger files.")
    opened = None
    archives = unpack.find(path) if path.is_dir() else [path] if unpack.kind(path) else []
    if archives:
        dest = Path(work_dir) / "unpacked"
        opened = unpack.unpack(archives, path if path.is_dir() else path.parent, dest, log=log, keep=intake._logger_text)      # noqa: SLF001
        if path.is_file() and dest.is_dir():
            path = dest
    try:
        det = intake.detect(path, also=opened["dest"] if opened and opened["dest"] != path else None)
    except intake.IntakeError as e:
        raise MastError(str(e)) from e
    if det["format"] is None:
        raise MastError(f"No logger files were recognised here. This needs one mast's files: {intake.ACCEPTED}. Found: {det['found']}.")
    if det["mixed"]:
        raise MastError(f"This folder holds files of more than one kind ({det['found']}). Choose the files of one mast in one format.")
    folders = [path] + ([opened["dest"]] if opened and opened["dest"] != path and Path(opened["dest"]).is_dir() else [])
    log(f"Logger format: {det['label']} ({det['found']}).")
    m = _sympro(folders, log, path, work_dir) if det["format"] == "sympro" else _others(det["read_files"] if det["format"] in intake.FILE_LISTED else folders, log)
    m.format = det["label"]
    m.notes += odd_cup.told(odd_cup.flag(m.ds.data, m.sensors, m.qc, on=other_heights))
    shut = _unopened.finding(_unopened.rows([*det["unopened"], *m.unread, *m.ds.unread]))
    if shut:
        m.notes.insert(0, shut)
    if booms:
        low = {k.casefold(): v for k, v in booms.items()}
        named = {s.label: next((low[k] for k in (s.label.casefold(), s.label.split(" ")[0].casefold(), f"ch{s.channel}") if k in low), None) for s in m.cups()}
        if not any(v is not None for v in named.values()):
            raise MastError("None of the boom directions names a cup of this mast. The cups are: " + ", ".join(s.label for s in m.cups()) + ".")
        m.booms.update({k: v for k, v in named.items() if v is not None})
    if exclusions:
        from . import exclusions as ex  # noqa: PLC0415
        try:
            m.layer = ex.apply(exclusions, m.ds, m.qc, m.sensors)
        except ex.ExclusionError as e:
            raise MastError(str(e)) from e
        m.ds, m.qc, m.sensors = m.layer.ds, m.layer.qc, m.layer.sensors
        m.notes += m.layer.notes + m.layer.cautions
    if not m.cups():
        raise MastError("No anemometer in these files has data that can be used.")
    return m


def _converted(path: Path, work_dir) -> Path | None:
    """The folder of what the mast data check made of this very folder, in the project this tool runs in (work_dir lies in its tools folder)."""
    from . import convert  # noqa: PLC0415
    from .pipeline import safe_name  # noqa: PLC0415
    work = Path(work_dir).resolve()
    return next((d for root in [work, *work.parents][:4] if (d := convert.home(root, path, safe_name(path.name), make=False))), None) if path.is_dir() else None


def _sympro(folders: list, log, path: Path, work_dir) -> Mast:
    from . import convert  # noqa: PLC0415
    from .loggers.toa5_mast import still_spells  # noqa: PLC0415
    from .sympro import find_exports, read_dataset  # noqa: PLC0415
    files = [p for f in folders for p in ([Path(f)] if Path(f).is_file() else find_exports(f))]
    converted, there = _converted(path, work_dir), {p.name.lower() for p in files}
    raw = [f for group in convert.find_rld_folders(path).values() for f in group] if path.is_dir() else []
    if converted is not None:                                     # as the mast data check reads them: the exports given, and what was made of these raw files and is not among them
        more = [p for p in convert.texts(converted, path, raw) if p.name.lower() not in there]
        if more:
            log(f"{len(more)} text files that the mast data check made of the .rld files are read from {converted}.")
            files += more
    if not files:
        raise MastError("These are raw .RLD files. Run Mast data on them in a project first: it converts them to text with NRG's free SymPRO Desktop, and this tool then "
                        "finds them in the project. Without a project, choose the 'converted' folder of a mast analysis.")
    try:
        ds = read_dataset(files, log=log)
    except ValueError as e:
        raise MastError(str(e)) from e
    days = set(ds.data.index.strftime("%Y-%m-%d"))                # a day that another export covers is not missing
    unread = [(f, why) for f, why in (convert.not_converted(converted, raw, "it has not been converted yet: run Mast data on this folder in the project") if raw else [])
              if f"{f.stem.lower()}_meas.txt" not in there and not any(f"{d:%Y-%m-%d}" in days for d in _unopened.days_in(f.name)[:1])]
    sensors = build_sensors(ds)
    q = run_qc(ds, sensors)
    still_spells(ds.data, sensors, q)
    zones = [z for z, _ in ds.site_checks.get("time_zones", [])]
    return Mast(ds, q, sensors, "", ds.site.get("Site Description") or ds.site.get("Site Number") or "", _num(ds.site.get("Latitude")), _num(ds.site.get("Longitude")),
                _num(ds.site.get("Elevation")), _utc(zones[0]) if len(zones) == 1 else None,
                {s.label: s.boom_deg for s in sensors if s.boom_deg is not None and s.kind == "wind_speed"}, ds.duplicates_removed, unread=unread)


def _others(files: list, log) -> Mast:
    from .loggers import toa5_mast as tm  # noqa: PLC0415
    try:
        L = tm.load([str(f) for f in files], log=log)
    except SystemExit as e:
        raise MastError(str(e)) from e
    data, infos = L["data"], L["infos"]
    pts, _ = tm.build_points(data, infos)
    every = [s for s, _ in pts]
    windows, _ = tm.site_visits(data, L["prog"], L["programs"])
    pos, hdr = tm.gps_position(data), tm.header_site(infos)
    lat, lon = (pos["lat"], pos["lon"]) if pos else (hdr.get("lat"), hdr.get("lon"))
    ds = Dataset(files=L["paths"], data=data, columns={}, site={"Elevation": hdr.get("elevation_m", "")}, loggers=[], ipacks=[], channel_history=pd.DataFrame(),
                 duplicates_removed=L["removed"], read_errors=L["errors"], unread=L["unread"], source_format=L["format"], source=L["source"],
                 conflict_times=L["conflict_times"], conflict_rows=L["conflict_rows"], conflicts=L["conflicts"], settings={})
    ds.points = {"visits": windows, "excluded": [s.label for s, temp in pts if temp]}
    q = run_qc(ds, every)
    dropped = tm.unreliable(data, every, q, tm.still_spells(data, every, q))
    gone = set(dropped["sensor"]) if len(dropped) else set()
    moved = tm.relabel_verdicts(tm.relocation_check(data, pts, q, skip=gone))
    if len(moved):
        gone |= set(moved.loc[(moved["verdict"] == "label only") & ~moved["short_spell"], "old_point"])
    sensors = [s for s, temp in pts if not temp and s.label not in gone]
    booms = {}
    for i in infos:
        for c in i.get("column_map") or []:
            base, name = c.get("read_as"), str(c.get("esmap_column") or "")
            deg = c.get("boom_deg")
            letters = re.match(r"^(N|NE|E|SE|S|SW|W|NW)\d", name)
            if deg is None and letters:
                deg = COMPASS[letters.group(1)]
            for s in sensors:
                if deg is not None and base and s.kind == "wind_speed" and s.avg_col == f"{base}_Avg":
                    booms[s.label] = float(deg)
    zone = _utc(hdr.get("time_zone"))
    if zone is None:                                              # a header sheet that says "UTC" and no more
        from .loggers.esmap import read_header  # noqa: PLC0415
        zones = {_utc(read_header(c).get("time_zone")) for i in infos for c in i.get("companions") or [] if str(c).lower().endswith(".xlsx")} - {None}
        zone = zones.pop() if len(zones) == 1 else None
    notes = [f"{lab} is left out: dead or fixed for most of its record, or its height label is in doubt." for lab in sorted(gone)]
    return Mast(ds, q, sensors, "", str(infos[0].get("station") or ""), lat, lon, hdr.get("elevation_m"), zone, booms, L["removed"], notes,
                lidar=any(i.get("layout") == "lidar" for i in infos))
