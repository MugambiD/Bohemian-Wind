"""A project: one folder that holds a site's settings and the results of every step.

    <project>/project.json      settings and the latest result of each step
    <project>/runs/             step 1: one folder per data check (report, tables, wind climate)
    <project>/longterm/         step 2: reference data and the long-term factor
    <project>/terrain/          step 3: terrain tiles and the terrain grid
    <project>/maps/             step 3: wind field and wind map
    <project>/constraints/      step 4: exclusion zones, homes and boundary files
    <project>/layout/           step 4: turbine positions and the energy estimate
    <project>/environment/      step 5: noise and shadow flicker at homes
    <project>/permitting/       step 6: the pack for authorities and consultants

Steps run in order; each uses the latest result of the steps before it. A result is out of date when a setting or
a file it was made from has changed since, when an earlier step was run again since, or when it rests on a result
that is itself out of date. Nothing new is built on an out-of-date result.

[COMPLIANCE] Results are developer estimates. Nothing here is an accredited or bankable assessment.
"""
from __future__ import annotations

import csv
import hashlib
import json
import contextlib
import copy
import os
import shutil
import time
import zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from . import APP_NOTICE, DISCLAIMER, __version__
from . import climate as _climate
from . import jsonout, notices, paths, places, stopping
from .notices import ESTIMATE_NOTE

FILE = "project.json"
WAITING = FILE + ".new"                 # the project file as it should stand, while another program keeps the old one closed to us
HELD_WAIT_S = 6.0                       # how long a save asks again for a project file that another program has open
CFD_ASIDE = "run-in-progress.json"      # in the cfd folder: a CFD run is being made in place of the one that is stored
SET_ASIDE = ".set-aside"                # in the project folder while a calculation works: what it may replace, as it was before
RUN_NOTE = "calculation.json"           # in it: which calculation, begun when, by which copy of the program, and what was there before
RUN_DONE = "finished"                    # beside that note once the calculation has left its whole result, or nothing: the note then asks for nothing any more
SIGN_EVERY_S = 2.0                      # how often a calculation at work leaves a sign of life on that note
STRANGER_AFTER_S = 60.0                 # what appears in its folders later than this after its last sign of life is not the calculation's
STEPS = ("data", "longterm", "map", "layout", "environment", "pack")
ENGINE_NAMES = {"linear": "Own linear flow model (terrain speed-up)",
                "linear_wide": "Own linear flow model, with the terrain far around the map",
                "roughness": "Own linear flow model with a land-cover roughness map",
                "several": "Own linear flow model, tied to several masts",
                "atlas": "Global Wind Atlas pattern, scaled to the mast",
                "cfd": "CFD with OpenFOAM (steady RANS; hours of computing)"}
STEP_NAMES = {"data": "Mast data", "longterm": "Long-term correction", "map": "Wind map", "layout": "Layout and energy",
              "environment": "Noise and shadow flicker", "pack": "Environmental and permitting evidence"}
NEEDS = {"data": (), "longterm": ("data",), "map": ("data",), "layout": ("map",), "environment": ("layout",),
         "pack": ("layout",)}
DEFAULT_ALPHA = 0.14
MAX_CELLS = 1.6e6        # terrain cells in one wind map (25 km each way in 50 m cells): beyond it the flow model's memory runs to gigabytes
LISTED_HOMES = 500       # homes kept in the project file per list (noise, flicker), the most affected first; with more
#                          homes than this the full lists live in the CSV files only, or the project file runs to tens of MB


# every earlier step a step rests on, in order: the ones that are out of date are run again before it
RESTS_ON = {"data": (), "longterm": ("data",), "map": ("data", "longterm"), "layout": ("data", "longterm", "map"),
            "environment": ("data", "longterm", "map", "layout"),
            "pack": ("data", "longterm", "map", "layout", "environment")}


def _without_unset(section: dict, unset: dict) -> dict:
    """The section without the later-added settings that are still as they come: a project made before they
    existed is then not out of date for their sake."""
    return {k: v for k, v in section.items() if not (k in unset and any(v == u for u in unset[k]))}


def _feed_longterm(s: dict) -> dict:
    cfg = s["longterm"]
    by_file = cfg.get("source") == "file"          # the files count only when the reference is read from them
    return {"source": "file" if by_file else "download", "monthly_file": cfg.get("monthly_file") if by_file else None,
            "daily_file": cfg.get("daily_file") if by_file else None, "second_file": cfg.get("second_file") or None,
            # the reanalysis directions of the measured days, for the vane check: named only when given
            **({"measured_file": cfg["measured_file"]} if by_file and cfg.get("measured_file") else {}),
            **({"second_name": cfg["second_name"]} if cfg.get("second_name") else {}),
            # named only when they change anything: which reference is carried matters only with a second one
            **({"carry": cfg["carry"]} if cfg.get("carry") in ("second", "best") and cfg.get("second_file") else {}),
            **({"min_r2": cfg["min_r2"]} if cfg.get("min_r2") not in (None, "", 0.8, "0.8") else {})}


def _feed_map(s: dict) -> dict:
    m = dict(s["map"])
    if m.get("engine") != "atlas":                 # the atlas folder counts only for the atlas engine
        m.pop("gwa_dir", None)
    if m.get("engine") != "cfd":                   # and the CFD cell size only for CFD
        m.pop("cfd_resolution", None)
    if m.get("engine") != "roughness":             # and the land cover only for the model that reads it
        for k in ("landcover_file", "landcover_kind", "roughness_table", "trees_file"):
            m.pop(k, None)
    if m.get("engine") != "several":
        for k in ("masts_file", "masts_height_m"):
            m.pop(k, None)
    return {**m, "direction_offset_deg": s["data"].get("direction_offset_deg") or 0.0,
            "shear_alpha": s["data"].get("shear_alpha")}


# What stands among the layout's settings and changes no turbine and no yearly energy: the hours are written again by themselves (fill_hours), and
# so is the first cost of energy (_price_layout)
NOT_THE_LAYOUT = ("fill_months", "costs")


def _costs_that_place(s: dict) -> dict:
    """The costs and the economic terms count for a layout when its fine-tuning aims at the cost of energy, and only then."""
    if (s["layout"].get("objective") or "energy") != "cost":
        return {}
    from .economics import terms  # noqa: PLC0415
    e = {**terms.START, **{k: v for k, v in (s.get(terms.SECTION) or {}).items() if k in terms.START and v not in (None, "")}}
    return {"costs": {**(s["layout"].get("costs") or {}), "years": e["years"], "discount_pct": e["return_pct"],
                      **{k: e[k] for k in ("ageing_pct", "build_pct") if str(e[k]) != str(terms.START[k])}}}

# The settings each step works from. When one of them, or a file it names, changes after the step ran, the result no
# longer belongs to the settings on the screen and the step is out of date. Settings that reach a step only through
# an earlier one are left to that one: the position of the mast is in step 1, and everything rests on step 1.
FEEDS = {
    "data": lambda s: {"site": s["site"], "folder": s["data"].get("folder"), "channels": s["data"].get("channels") or {},
                       "clock": s["data"].get("clock_corrections") or [],
                       **({"work_height_m": s["data"]["work_height_m"]} if s["data"].get("work_height_m") not in (None, "") else {}),
                       **({"exclusions_file": s["data"]["exclusions_file"]} if s["data"].get("exclusions_file") else {}),
                       **({"other_heights": "off"} if s["data"].get("other_heights") is False else {}),
                       **({"source": {k: s["data"].get(k) for k in ("source", "atlas_dir", "atlas_height_m", "rose",
                                                                     "rose_file", "table_file")}}
                          if (s["data"].get("source") or "mast") != "mast" else {})},
    "longterm": _feed_longterm,
    "map": _feed_map,
    "layout": lambda s: {**_without_unset({k: v for k, v in s["layout"].items() if k not in NOT_THE_LAYOUT}, {"objective": ("energy", None, ""), "electrical": ("assumed", None, "")}), **_costs_that_place(s),
                         # the distances stated for a named place are rules of the layout as soon as there is one
                         **({"stated": [{k: x.get(k) for k in ("id", "kind", "coords", "distance_m", "feature")} for x in s["study"]["stated"]]} if (s.get("study") or {}).get("stated") else {}),
                         # and so are the other restrictions of the register that keep land clear
                         **({"restrictions": s["study"]["register"]["others"]} if ((s.get("study") or {}).get("register") or {}).get("others") else {})},
    "environment": lambda s: _without_unset(s["environment"], {"sunshine_share": (None, "", []), "flicker_budget_hours": (None, ""),
                                                               "noise_modes": ([], None),
                                                               # off, the terrain settings leave earlier projects as they were
                                                               "terrain_corrections": (False, None), "terrain_flicker": (False, None)}),
    "pack": lambda s: {"name": s["name"]},
}
MODEL_OF = {"map": ("flow", "engine"), "layout": ("wake", "wake")}           # the setting of a step that names a model of the catalogue
_FILE_MARKS: dict = {}


def _canon(v):
    """Settings in one form, so that 3, 3.0 and "3", an empty text and nothing, or the order of keys do not read as
    a change. A setting that is empty or switched off counts the same as one that is not there: a later version
    that brings a new setting, off by default, does not put the results of this one out of date."""
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, dict):
        items = ((str(k), _canon(x)) for k, x in sorted(v.items(), key=lambda kv: str(kv[0])))
        return {k: c for k, c in items if c is not None and c is not False and c != {} and c != []}
    if isinstance(v, (list, tuple)):
        return [_canon(x) for x in v]
    if isinstance(v, str) and not v.strip():
        return None
    try:
        f = float(v)
        return repr(round(f, 9)) if np.isfinite(f) else str(v)
    except (TypeError, ValueError, OverflowError):
        return str(v)


def _one_per_place(points: list, within_m: float = 2.0) -> tuple:
    """Turbine positions with each place once: a point that stands where an earlier one stands (within a couple of
    metres) is the same turbine written twice. A named point keeps its name over an unnamed one. Returns (points,
    how many were dropped)."""
    kept: list = []
    for g in points:
        same = next((k for k in kept if abs(k["x"] - g["x"]) <= within_m and abs(k["y"] - g["y"]) <= within_m), None)
        if same is None:
            kept.append(dict(g))
        elif same.get("unnamed") and not g.get("unnamed"):
            same.update(name=g["name"], unnamed=False)
    return kept, len(points) - len(kept)


def _file_mark(path) -> str:
    """A short mark of a file's content (empty when there is no file). The content is read once per version of the
    file, told apart by size and time of writing; a file written within the last few seconds is read again each
    time, because a clock that ticks coarsely can give two versions the same time."""
    try:
        st = Path(path).stat()
    except (OSError, TypeError):
        return ""
    key = (str(path), st.st_size, st.st_mtime_ns)
    just_written = abs(time.time_ns() - st.st_mtime_ns) < 3_000_000_000
    if just_written or key not in _FILE_MARKS:
        h = hashlib.sha1()  # noqa: S324 (a change mark, not a secret)
        try:
            with open(path, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    h.update(block)
        except OSError:
            return ""
        if len(_FILE_MARKS) > 500:              # versions of files long gone
            _FILE_MARKS.clear()
        _FILE_MARKS[key] = f"{st.st_size}:{h.hexdigest()[:16]}"
    return _FILE_MARKS[key]


def _homes(n: int, one: str = "", many: str = "") -> str:
    """'1 home' or '2,345 homes', with the verb that goes with it when one is given."""
    return f"{n:,} {'home' if n == 1 else 'homes'}" + (f" {one if n == 1 else many}" if one else "")


class ProjectError(RuntimeError):
    """A problem the user can fix; the message says how."""


class NoHomes(ProjectError):
    """Noise and shadow flicker asked for in a project that holds no homes."""


CANCELLED = "The run was stopped. The last completed result and its files are as they were."
# What a run writes in the project. It is set aside while the run works, so that "Stop" in the middle leaves everything as it was. "x/*": a folder
# in which a run only adds things of its own, such as the folder of a mast analysis: what it added is taken away. What came from the internet for
# the run (terrain tiles, the parts of the map of buildings) stays: it is no result, and the next run then asks only for the rest. "reports": the
# Word reports, which a run from the command line writes from its result; a run in the window writes none, and then the folder is left alone.
RUN_WRITES = {"data": ("runs/*", "runs/site_settings.json", "runs/reader_settings.json", "converted/*", "maps/mast.kmz", "reports", "provenance.json"),
              "longterm": ("longterm", "maps/mast.kmz", "reports", "provenance.json"),
              "map": ("maps", "terrain/grid.npz", "reports", "provenance.json"),
              "layout": ("layout", "reports", "provenance.json"),
              "environment": ("environment", "layouts/*", "reports", "provenance.json"),
              "pack": ("permitting/*", "reports", "provenance.json"),
              "buildings": ("constraints/buildings.csv", "constraints/buildings_map.png"),
              "desk": ("constraints/*", "constraints/open data", "constraints/baseline_check.md", "constraints/baseline_check.csv")}


class RunCancelled(ProjectError):
    """The user stopped the run: the last completed result and its files stand as they were."""


_AT_WORK: set = set()                   # the project folders a calculation of this very copy of the program is at work on


def _host() -> str:
    import platform  # noqa: PLC0415
    return platform.node()


def _at_work(note: dict) -> bool:
    """Whether the copy of the program that wrote this note is still at work, on this computer."""
    from .flow import procs  # noqa: PLC0415
    return note.get("host") == _host() and procs.same(note.get("pid"), note.get("born"))


def _calculation(note: dict) -> str:
    return {**STEP_NAMES, "buildings": "Buildings round the site", "desk": "Desk baseline"}.get(str(note.get("step")), "a calculation")


def _newest(f: Path) -> float:
    st = f.stat()
    return max(st.st_mtime, getattr(st, "st_birthtime", st.st_ctime))


def _take_away(path: Path, within) -> list:
    """A file or a folder the run made is taken away. within: (from, until) in seconds, or None. With it, only what was written in
    that time goes, and the names of what stays are returned: somebody else put it there."""
    strangers = []
    if path.is_dir() and not path.is_symlink():
        for q in sorted(path.iterdir()):
            strangers += _take_away(q, within)
        with contextlib.suppress(OSError):
            path.rmdir()
    elif path.exists() or path.is_symlink():
        if within is not None and not within[0] <= _newest(path) <= within[1]:
            return [path]
        path.unlink()
    return strangers


def _put_back(folder: Path, note: dict, within=None) -> tuple:
    """The files of a calculation that did not finish, back as its note says they were. Returns (what could not be put back,
    what was left because somebody else put it there). Only the names in RUN_WRITES are ever touched."""
    side, failed, strangers = folder / SET_ASIDE, [], []
    was = note.get("was") if isinstance(note.get("was"), dict) else {}
    for name in RUN_WRITES.get(str(note.get("step")), ()):
        if name not in was:
            continue
        kind, here, there = was[name], folder / name, side / name
        try:
            if isinstance(kind, list):                             # "x/*": what the run added to the folder goes
                for q in [q for q in sorted(here.parent.iterdir()) if q.name not in kind] if here.parent.is_dir() else []:
                    strangers += _take_away(q, within)
            elif kind is None:                                     # the run made it
                strangers += _take_away(here, within)
            elif kind == "file":
                if there.is_file() and (not here.is_file() or (here.stat().st_size, here.stat().st_mtime_ns) != (there.stat().st_size, there.stat().st_mtime_ns)):
                    shutil.copy2(there, here)
            elif kind == "folder" and there.is_dir():
                old = {f.relative_to(there) for f in there.rglob("*") if f.is_file()}
                for f in [f for f in here.rglob("*") if f.is_file() and f.relative_to(here) not in old] if here.is_dir() else []:
                    strangers += _take_away(f, within)
                for rel in sorted(old):
                    a, b = there / rel, here / rel
                    if not b.is_file() or (b.stat().st_size, b.stat().st_mtime_ns) != (a.stat().st_size, a.stat().st_mtime_ns):
                        b.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(a, b)
        except OSError as e:                                       # a report open in Word, for one
            failed.append(f"{name} ({getattr(e, 'filename', None) or e})")
    had = set(note.get("had") or [])
    made = [d for d, _, _ in os.walk(folder) if Path(d).relative_to(folder).as_posix() not in had and not Path(d).is_relative_to(side)]
    for d in sorted(made, key=len, reverse=True):                  # folders the run made: gone again when nothing is left in them
        with contextlib.suppress(OSError):
            os.rmdir(d)
    return failed, strangers


def _read_file(folder: Path) -> tuple:
    """(what the project file holds, its time, whether a newer state still waits beside it, what there is to tell) as the project is opened.
    A state that could not take the place of project.json, because another program had that file open, is put in now. So is the whole copy
    written beside it when project.json itself was cut off in the middle of being written."""
    f, said = folder / FILE, None

    def read(p: Path):
        for i in range(20):                                        # another copy of the program may be putting it in this very moment
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except PermissionError:
                if i == 19:
                    raise ProjectError(f"Another program keeps {p} closed, so the project cannot be read. Close that program and open the project again.") from None
                time.sleep(0.05)

    def whole(name: str):
        try:
            d = read(folder / name)
            return d if isinstance(d, dict) and "results" in d else None
        except (OSError, ValueError, ProjectError):
            return None
    waits, raw, trouble, seen = whole(WAITING), None, None, f.stat().st_mtime_ns      # the time before it is read: a change made while it is read is then seen as one
    try:
        raw = read(f)
    except json.JSONDecodeError as e:
        trouble = e
    if waits is not None and (trouble or (folder / WAITING).stat().st_mtime_ns >= f.stat().st_mtime_ns):
        raw, place = waits, WAITING
        said = "The last state of this project could not be written into its file at the time, because another program had it open. It is in the project file now."
    elif trouble and (raw := whole(FILE + ".tmp")) is not None:
        place = FILE + ".tmp"
        said = "The project file was cut off in the middle of being written. The whole copy written beside it was taken in its place."
    else:
        place = None
        if waits is not None and not trouble:                      # somebody changed the project file after that state was made: both are kept, and it is said
            aside = folder / f"project from {datetime.fromtimestamp((folder / WAITING).stat().st_mtime):%Y-%m-%d %H%M%S}.json"
            with contextlib.suppress(OSError):
                (folder / WAITING).replace(aside)
                said = (f"A state of this project could not be written into its file at the time, because another program had it open, and the file was changed since. "
                        f"The project is as the file says; the other state is kept as {aside.name}.")
    if raw is None:
        raise ProjectError(f"{f} cannot be read ({trouble.msg}, line {trouble.lineno}).") from None
    if place:
        try:
            paths.put_in_place(folder / place, f, 1.0)
            (folder / WAITING).unlink(missing_ok=True)
        except OSError:                                            # still closed to us: the project opens as it should stand, and the file follows
            return raw, f.stat().st_mtime_ns, place == WAITING, None
        seen = f.stat().st_mtime_ns
    return raw, seen, False, said


def _over(side: Path, note: dict) -> bool:
    """Whether the calculation of this note had come to its end, and only the note could not be taken away, because another program was
    looking at it in that moment. It says so beside the note; a version before 0.9.0-dev did not, and there a copy that is gone says it: the
    copies go only when a calculation has finished, or has been put back."""
    was = note.get("was") if isinstance(note.get("was"), dict) else {}
    there = {"folder": Path.is_dir, "file": Path.is_file}
    return (side / RUN_DONE).exists() or not (side / FILE).is_file() or any(not there[k](side / n) for n, k in was.items() if isinstance(k, str) and k in there)


def _clear(side: Path, wait_s: float = 1.0) -> bool:
    """What was set aside goes: the copies first and the note last, and beside it stands that the calculation is over. So a note that another
    program holds open is never taken for a calculation that was broken off. Whether all of it is gone."""
    with contextlib.suppress(OSError):
        (side / RUN_DONE).touch()
    for q in side.iterdir() if side.is_dir() else ():
        if q.name not in (RUN_NOTE, RUN_DONE):
            shutil.rmtree(q, ignore_errors=True) if q.is_dir() else _gone(q)
    until = time.monotonic() + wait_s
    while not _gone(side / RUN_NOTE):
        if time.monotonic() > until:
            return False
        time.sleep(0.05)
    shutil.rmtree(side, ignore_errors=True)
    return not side.exists()


def _gone(f: Path) -> bool:
    try:
        f.unlink(missing_ok=True)
    except OSError:
        return False
    return True


def after_a_sudden_end(folder, mine: bool = False) -> str | None:
    """The program ended in the middle of a calculation (ended from outside, a crash, the power gone), and its note is still in
    the project: the files it had written are taken away, those it replaced are put back with their times, and project.json is
    the one from before, so that the last completed result and its files are as they were. Returns what there is to tell the
    user, or None when nothing was done: no note, or the copy that makes the calculation is still at work (mine: also a note
    of this very copy, after files that could not be put back at the time).

    What stands in the calculation's folders but was written before it began, or more than a minute after its last sign of
    life, is not its own: somebody put it there, and it stays."""
    from .flow import procs  # noqa: PLC0415
    folder = Path(folder)
    side = folder / SET_ASIDE
    note = procs.read(side / RUN_NOTE)
    if note is not None and note.get("step") in RUN_WRITES and not (_at_work(note) and str(folder.resolve()) in _AT_WORK) and _over(side, note):
        _clear(side)                                               # it had finished: its result is the present one
        return None
    if note is None or note.get("step") not in RUN_WRITES or (_at_work(note) and not (mine and int(note.get("pid") or 0) == os.getpid())):
        return None
    try:
        within = (float(note["began_s"]) - 5.0, (side / RUN_NOTE).stat().st_mtime + STRANGER_AFTER_S)
    except (KeyError, TypeError, ValueError, OSError):
        return None
    failed, strangers = _put_back(folder, note, within)
    before, now = side / FILE, folder / FILE
    try:
        if before.is_file() and (not now.is_file() or (now.stat().st_size, now.stat().st_mtime_ns) != (before.stat().st_size, before.stat().st_mtime_ns)):
            part = folder / (FILE + ".tmp")
            shutil.copy2(before, part)
            paths.put_in_place(part, now, HELD_WAIT_S)
        for left in (FILE + ".tmp", WAITING):                      # a state that the calculation wrote and that never took its place
            (folder / left).unlink(missing_ok=True)
    except OSError as e:
        failed.append(f"{FILE} ({e})")
    kept = note.get("earlier")
    if kept and not failed:                                        # the copy of the result before the run: that result is the present one again
        place, root = (folder / str(kept)).resolve(), (folder / "earlier").resolve()
        if place.is_relative_to(root) and place != root:
            shutil.rmtree(place, ignore_errors=True)
            for up in (place.parent, place.parent.parent):         # no empty folders left behind
                with contextlib.suppress(OSError):
                    up.rmdir()
    said = (f"Bohemian Wind ended in the middle of a calculation ({_calculation(note)}) that began at {str(note.get('began'))[:16]}. ")
    if failed:
        return (said + "Not all of its files could be put back as they were, most likely because another program has them open: " + "; ".join(failed)
                + ". Close them and open the project again.")
    _clear(side)
    said += "What it had written was taken away, and the last completed result and its files are as they were."
    if strangers:
        names = ", ".join(Path(q).relative_to(folder).as_posix() for q in strangers[:3])
        one = len(strangers) == 1
        said += (f" {len(strangers)} file{'' if one else 's'} in its folders {'was' if one else 'were'} written at another time, so {'it' if one else 'they'} may not be "
                 f"the calculation's own and {'was' if one else 'were'} left in place: {names}{' and more' if len(strangers) > 3 else ''}.")
    return said


def defaults() -> dict:
    from .definitions import IN_A_PROJECT, start  # noqa: PLC0415
    from .economics import terms  # noqa: PLC0415
    from .energy import budget  # noqa: PLC0415
    return {
        "name": "", "created": f"{datetime.now():%Y-%m-%d %H:%M}", "demo": False, "version": __version__,
        "site": {"lat": None, "lon": None, "elevation_m": None},
        "data": {"folder": "", "watch": False, "watch_minutes": 60, "stale_hours": 36,
                 # a vane mounted off north: degrees added to every direction from the wind map onwards
                 "direction_offset_deg": 0.0,
                 # shear exponent to use instead of the measured one (empty = measured)
                 "shear_alpha": None,
                 # the measurement height every later step works from (empty = the highest; heights.py says what the record favours)
                 "work_height_m": None,
                 # leave out the records in which a cup does not fit the other heights (odd_cup.py); off, they are used, and named
                 "other_heights": True,
                 # what an engineer decided to leave out or correct, line by line and signed (exclusions.py; empty = nothing)
                 "exclusions_file": "",
                 # for loggers whose files carry no sensor heights (Nomad2): {"A4": {"height_m": 78, "direction_offset_deg": -28}}
                 "channels": {},
                 # periods a logger's clock was wrong, as written: [{"from": "2025-03-10 14:40", "to": "2025-04-02 09:10",
                 # "minutes": 60, "program": "<logger program, optional>", "note": "why"}]
                 "clock_corrections": []},
        # carry: the reference carried forward when there are two: "first", "second", or "best" (the one whose monthly
        # means follow the mast more closely). min_r2: below this monthly r squared a reference's factor is not applied
        "longterm": {"source": "power", "monthly_file": "", "daily_file": "", "second_file": "", "carry": "best", "min_r2": start("least_r2")},
        # 50 m cells: on a real ridge the crests were narrower than 100 m cells, and a layout lost several per cent of its energy
        "map": {"engine": "linear", "height_m": start("hub_height"), "half_km": 8.0, "res_m": 50.0, "z0_m": start("roughness_length"), "gwa_dir": "",
                # CFD cell size over the map: quick 200 m, standard 100 m, fine 50 m (bohemian_wind.flow.cfd)
                "cfd_resolution": "quick",
                # the roughness model: a land-cover or roughness GeoTIFF (empty: the one the tool "Land cover and roughness"
                # put in this project), what it holds, the user's own table of roughness lengths, and a GeoTIFF of tree
                # heights (empty: the one the tool put in this project, if it was asked to; "none": without)
                "landcover_file": "", "landcover_kind": "land cover", "roughness_table": "", "trees_file": "",
                # the map tied to several masts: their list (name, lat, lon, file) and the height all of them measured
                # (empty: the height this project works from)
                "masts_file": "", "masts_height_m": None},
        "layout": {"turbine": "4.5 MW, 163 m rotor", "rated_kw": IN_A_PROJECT["layout.rated_kw"][0], "rotor_m": IN_A_PROJECT["layout.rotor_m"][0], "hub_m": start("hub_height"),
                   "n_turbines": 10, "cross_d": start("least_spacing_across"), "along_d": start("least_spacing_along"), "link_m": 2500.0, "wake": "niayifar", "refine": True,
                   # what the fine-tuning aims at: "energy", or "cost" (cost of energy; needs the costs below)
                   "objective": "energy",
                   # for a first cost of energy: {"capex_per_mw": 1400000, "opex_per_mw_year": 40000, "link_per_m": 350, "currency": "USD",
                   # "connection": {"lat": .., "lon": ..}} (bohemian_wind.energy.cost), on the terms of "economics" below
                   "costs": {},
                   "exclusions_file": "", "receptors_file": "", "boundary_file": "",
                   # a site baseline in one file (environment.baseline): it takes the place of the three files above, and
                   # its buffers can be changed for each category here, {category key: metres}
                   "baseline_file": "", "baseline_buffers": {},
                   # buildings fetched from open data (environment.buildings): the homes file above goes on top of them
                   "buildings_file": "",
                   # turbine positions of the user's own (one point per turbine): the layout is taken as given
                   "positions_file": "",
                   "rules": {"radius_km": 8.0, "slope_max_pct": start("steepest_ground_for_a_turbine"), "exclusion_buffer_m": start("distance_excluded_areas"), "line_buffer_m": start("distance_lines_and_roads"),
                             "receptor_setback_m": start("distance_homes"), "min_mean_ws": None, "elevation_max_m": None},
                   "losses": budget.losses_table(),
                   # the electrical loss that the energy holds: "assumed" (the row of the table above) or "calculated" (what this project's own
                   # cables, transformers and line give, energy/record.py)
                   "electrical": "assumed"},
        "environment": {"sound_power_dba": start("sound_power"), "noise_limit_dba": start("noise_limit"), "flicker_hours_limit": start("flicker_hours"),
                        # the IOA Good Practice Guide's terrain corrections for noise: +3 dB across valleys, -2 dB where
                        # the ground hides the blade tips (environment.noise)
                        "terrain_corrections": False,
                        # shadow flicker: a minute counts only if the terrain leaves the sun in view from the window
                        # (environment.flicker.sun_hidden)
                        "terrain_flicker": False,
                        "flicker_minutes_limit": start("flicker_minutes"), "year": date.today().year + 1,
                        # expected flicker: the share of daylight with direct sun, one value or twelve (January first), 0 to 1;
                        # empty = the sun is taken to shine all day
                        "sunshine_share": None,
                        # expected hours a year a home may have; over it, the turbines are stopped as far as needed
                        "flicker_budget_hours": None,
                        # quiet modes of the turbine, from its manufacturer: [{"name": "Mode 1", "sound_power_dba": 103,
                        # "energy_pct": 97}, ...]; with them, the modes that bring every home within the noise limit are found
                        "noise_modes": []},
        # the return, the life, the ageing, the years of construction, the tariff and the cost table: every tool that works out a cost reads them here
        "economics": terms.fresh(),
        "results": {},
    }


WERE_COSTS = {"years": "years", "discount_pct": "return_pct"}       # beside the costs of the layout until 0.8.0-dev: terms of the project now (economics/terms.py)


def _terms_of_their_own(layout: dict) -> dict:
    """The settings of a layout without the life and the return that stood among its costs."""
    if any(k in (layout.get("costs") or {}) for k in WERE_COSTS):
        layout["costs"] = {k: v for k, v in layout["costs"].items() if k not in WERE_COSTS}
    return layout


def _merge(base: dict, extra: dict) -> dict:
    out = dict(base)
    for k, v in (extra or {}).items():
        out[k] = _merge(base[k], v) if isinstance(v, dict) and isinstance(base.get(k), dict) and k != "results" else v
    return out


def _num(v, name: str, lo: float | None = None, hi: float | None = None, allow_none: bool = False):
    if v in (None, ""):
        if allow_none:
            return None
        raise ProjectError(f"{name} is missing.")
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise ProjectError(f"{name} must be a number.") from None
    if not np.isfinite(f) or (lo is not None and f < lo) or (hi is not None and f > hi):
        raise ProjectError(f"{name} must be between {lo:g} and {hi:g}." if lo is not None and hi is not None
                           else f"{name} is out of range.")
    return f


def _channels(raw) -> dict:
    """Sensor settings by logger port, as the Nomad2 reader takes them."""
    if not isinstance(raw, dict):
        raise ProjectError("Sensor settings must be given by port, for example A4.")
    out = {}
    for port, v in raw.items():
        port = str(port).strip().upper()
        if not port or not isinstance(v, dict):
            continue
        row = {}
        h = _num(v.get("height_m"), f"Height of {port}", 0, 300, True)
        off = _num(v.get("direction_offset_deg"), f"Vane offset of {port}", -360, 360, True)
        if h is not None:
            row["height_m"] = h
        if off:
            row["direction_offset_deg"] = off
        if row:
            out[port] = row
    return out


def _clock(raw) -> list:
    """Logger clock corrections as the reader takes them, checked: times as the logger wrote them, whole minutes."""
    if raw in (None, ""):
        return []
    if not isinstance(raw, list):
        raise ProjectError("Clock corrections must be a list of periods.")
    out = []
    for i, r in enumerate(raw, 1):
        if not isinstance(r, dict) or not any(str(r.get(k) or "").strip() for k in ("from", "to", "minutes")):
            continue
        times = []
        for k in ("from", "to"):
            v = str(r.get(k) or "").strip().replace("T", " ")
            try:
                times.append(datetime.strptime(v[:16], "%Y-%m-%d %H:%M"))
            except ValueError:
                raise ProjectError(f"Clock correction {i}: write the '{k}' time as 2025-03-10 14:40.") from None
        if times[1] < times[0]:
            raise ProjectError(f"Clock correction {i}: the 'to' time comes before the 'from' time.")
        minutes = _num(r.get("minutes"), f"Clock correction {i}: minutes to add", -1440, 1440)
        if round(minutes) != minutes or not minutes:
            raise ProjectError(f"Clock correction {i}: give the minutes to add as a whole number, not 0 (60 for a clock an hour behind).")
        row = {"from": f"{times[0]:%Y-%m-%d %H:%M}", "to": f"{times[1]:%Y-%m-%d %H:%M}", "minutes": int(minutes)}
        prog = str(r.get("program") or "").strip()[:120]
        note = str(r.get("note") or "").strip()[:300]
        if prog:
            row["program"] = prog
        if note:
            row["note"] = note
        out.append(row)
    return out


class Project:
    def __init__(self, folder, settings: dict):
        self.folder = Path(folder)
        self.s = settings
        if isinstance(settings.get("results"), dict) and settings["results"].get("layout"):
            from .energy import exceedance  # noqa: PLC0415
            exceedance.hold_back(settings["results"]["layout"])     # no P75 or P90 over complex terrain, old results too
            settings["results"]["layout"]["estimate_note"] = notices.estimate_note(settings["results"]["layout"])     # today's notice, not the one of the day it ran
            if (settings["results"]["layout"].get("hourly") or {}).get("notes") and not settings["results"]["layout"]["hourly"].get("missing_months"):
                from .energy import hourly  # noqa: PLC0415
                hourly.said_today(settings["results"]["layout"])
            if (settings["results"]["layout"].get("turbine") or {}).get("library"):
                from .turbines import library  # noqa: PLC0415
                library.said_today(settings["results"]["layout"])
        self._reports_wait = None    # the steps whose reports are written at the end (reports_at_end); None: after each step
        self.reports_with_runs = True    # the command line leaves the Word reports beside the results; the application writes one when it is asked for
        self.halt = None             # a callable the application sets while a run may be stopped (CFD checks it)
        self.left_by = ""            # the version that left a project without the settings of today: its file is kept before this one is written over it
        self.mended = None           # what opening the project put in order after a calculation that the program's end cut off (after_a_sudden_end)
        self._sign = None            # the note of the calculation at work, and when it last got a sign of life
        self.seen = None             # project.json's time as this copy last read or wrote it (changed_on_disk)
        self.held = False            # another program keeps project.json closed to us: what it should hold waits beside it (WAITING)
        self.moved_to: dict = {}     # files outside the project that were found again at another place: the path as it was -> as it is (places)
        self.moved = ""              # and what there is to tell about it
        self._gone = None            # those that nobody finds, with the paths they were looked for by and when

    # ---------- open, create, save ----------

    @classmethod
    def create(cls, folder, name: str, lat=None, lon=None, elevation_m=None) -> "Project":
        folder = Path(folder)
        if (folder / FILE).is_file():
            raise ProjectError(f"There is already a project in {folder}. Open it instead.")
        folder.mkdir(parents=True, exist_ok=True)
        s = defaults()
        s["name"] = (name or folder.name).strip()
        s["site"] = {"lat": _num(lat, "Latitude", -90, 90, True), "lon": _num(lon, "Longitude", -180, 180, True),
                     "elevation_m": _num(elevation_m, "Elevation", -500, 6000, True)}
        p = cls(folder, s)
        p.save()
        return p

    @classmethod
    def open(cls, folder) -> "Project":
        from .economics import terms  # noqa: PLC0415
        folder = Path(folder)
        f = folder / FILE
        if not f.is_file():
            raise ProjectError(f"No project found in {folder} (there is no {FILE} there). Choose the project's folder, "
                               "or create a new project.")
        mended = after_a_sudden_end(folder) if (folder / SET_ASIDE / RUN_NOTE).is_file() else None
        raw, seen, held, said = _read_file(folder)
        p = cls(folder, _merge(defaults(), raw))
        if terms.SECTION not in raw:                   # from before the economic terms were settings of the project
            p.s[terms.SECTION], p.left_by = terms.taken_over(p), str(raw.get("version") or "an earlier version")
        _terms_of_their_own(p.s["layout"])
        p.seen, p.held = seen, held
        p.mended = " ".join(x for x in (mended, said) if x) or None
        if str(p.s["layout"].get("turbine") or "").endswith("]"):
            from .turbines import library  # noqa: PLC0415
            library.carried_by(folder)
        lay = (p.s.get("results") or {}).get("layout")
        if isinstance(lay, dict) and lay.get("positions"):
            from .environment import constraints  # noqa: PLC0415
            constraints.say_no_homes(lay)          # 0.6.0 and before did not say that a layout knew of no homes
        if (folder / "cfd" / CFD_ASIDE).is_file():
            p.mend_cfd()
        p.moved = places.words(places.follow(p))       # moved together with the files it reads: they are found again
        return p

    def save(self) -> None:
        """The project as it now stands, into project.json. While another program has that file open, Windows does not let it be replaced:
        it is asked again for some seconds, and then the new state waits beside it (WAITING) until the file is free (settle). A finished
        calculation is never lost to a program that only looked at the file in the wrong moment."""
        places.note(self)
        self._keep_the_old_file()
        tmp = self.folder / (FILE + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(jsonout.dumps(self.s, indent=1, default=str))
            f.flush()
            with contextlib.suppress(OSError):
                os.fsync(f.fileno())        # on the disk before it takes the old file's place: a power cut leaves the old file or the new one, never an empty one
        try:
            paths.put_in_place(tmp, self.folder / FILE, 0.2 if self.held else HELD_WAIT_S)
        except PermissionError:
            paths.put_in_place(tmp, self.folder / WAITING)
            self.held = True
            return
        self._saved()

    def _keep_the_old_file(self) -> None:
        """Before the first writing of a project that an earlier version made: its file as that version left it stays beside the new one."""
        if self.left_by and (self.folder / FILE).is_file():
            kept = self.folder / f"project as {self.left_by} left it.json"
            if not kept.exists():
                shutil.copy2(self.folder / FILE, kept)
        self.left_by = ""

    def _saved(self) -> None:
        self.held = False
        with contextlib.suppress(OSError):
            (self.folder / WAITING).unlink(missing_ok=True)
        try:
            self.seen = (self.folder / FILE).stat().st_mtime_ns
        except OSError:
            self.seen = None

    def settle(self) -> bool:
        """Whether project.json holds what this project is. While another program keeps it closed, this asks for it once more."""
        if self.held:
            try:
                paths.put_in_place(self.folder / WAITING, self.folder / FILE, 0.0)
            except FileNotFoundError:            # another copy of the program has put it in meanwhile
                self.held = False
            except OSError:
                return False
            else:
                self._saved()
        return not self.held

    def held_words(self) -> str:
        """What there is to tell while project.json is closed to us; empty when it is not."""
        return "" if not self.held else (
            f"Another program has the project file open ({self.folder / FILE}), so Windows does not let it be brought up to date. Nothing is lost: what was finished is "
            f"kept, and the new project file waits beside it ({WAITING}). It is put in as soon as the file is free. Close the program that has it open: an editor, a backup, a script.")

    def changed_on_disk(self) -> bool:
        """Has another program (a run from QGIS or the command line, another window) written project.json since this
        copy last read or wrote it? Then this copy is out of date, and saving it whole would undo that program's work."""
        try:
            return self.seen is not None and (self.folder / FILE).stat().st_mtime_ns != self.seen
        except OSError:
            return False

    def reload(self) -> None:
        """Take project.json as it now is on disk, in place, so that everything holding this project sees it."""
        fresh = Project.open(self.folder)
        self.s.clear()
        self.s.update(fresh.s)
        self.seen, self.held = fresh.seen, fresh.held
        self.mended = fresh.mended or self.mended

    def path(self, *parts) -> Path:
        p = self.folder.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def rel(self, p) -> str:
        return Path(p).resolve().relative_to(self.folder.resolve()).as_posix()

    def resolve(self, path) -> Path | None:
        """A path from the settings: as it is when absolute, otherwise from the project folder."""
        if not path:
            return None
        p = Path(str(self.moved_to.get(str(path)) or path))
        return paths.tidy(p if p.is_absolute() or places.full(path) else self.folder / p)

    def missing(self) -> list:
        """The files outside the project that nobody finds (places.missing). A drive that does not answer can take long to say so: what was
        there stays there until the settings name something else, and what was gone is looked for again after half a minute."""
        names = tuple(r[4] for r in places.named(self))
        if self._gone is None or self._gone[0] != names or (self._gone[1] and time.time() - self._gone[2] > 30):
            self._gone = (names, places.missing(self), time.time())
        return self._gone[1]

    # ---------- settings ----------

    def _price_layout(self) -> None:
        """The first cost of energy beside the layout, on the costs and the terms as they are now. No turbine moves and no energy changes for it."""
        lay = self.result("layout")
        if not lay or not lay.get("positions"):
            return
        got = self.first_cost(lay)
        if got is None:
            lay.pop("cost", None)
        else:
            lay["cost"] = got

    def first_cost(self, lay: dict) -> dict | None:
        """The first figure for the cost of a layout, on the amounts per MW and per metre and the terms as they are now; None without them."""
        from .energy import cost  # noqa: PLC0415
        try:
            c = self._costs()
        except cost.CostError as e:
            raise ProjectError(str(e)) from e
        return None if c is None else cost.of_layout(c, float(lay["capacity_mw"]), [q["x"] for q in lay["positions"]], [q["y"] for q in lay["positions"]], float(lay["p50_gwh"]) * 1000.0)

    def _costs(self, grid=None):
        """The user's costs on the project's terms, with the place where cables and road leave the site; None without a capital cost."""
        from .energy import cost  # noqa: PLC0415
        costs, place = cost.of_project(self), (self.s["layout"].get("costs") or {}).get("connection")
        if costs is not None and isinstance(place, dict):
            grid = grid if grid is not None else self.grid()
            costs.connection_xy = tuple(float(v) for v in grid.to_xy(_num(place.get("lat"), "Connection point latitude", -90, 90), _num(place.get("lon"), "Connection point longitude", -180, 180)))
        return costs

    def update(self, section: str, values: dict) -> None:
        from .economics import terms  # noqa: PLC0415
        if section == "name":
            self.s["name"] = str(values.get("name") or self.s["name"]).strip()
        elif section == "evidence":                # what a person has checked: {topic: {"state", "by", "date", "note"}} (decide.py)
            from . import decide  # noqa: PLC0415
            kept = dict(self.s.get("evidence") or {})
            for k, v in (values or {}).items():
                if k not in decide.TOPIC_KEYS:
                    raise ProjectError(f"There is no evidence topic {k!r}; the topics are: {', '.join(decide.TOPIC_KEYS)}.")
                if not v or not (v.get("state") if isinstance(v, dict) else v):
                    kept.pop(k, None)              # an empty entry takes the confirmation back
                    continue
                v = {"state": v} if isinstance(v, str) else dict(v)
                if str(v.get("state")).lower() not in ("absent", "present"):
                    raise ProjectError(f"A confirmation says 'absent' or 'present', not {v.get('state')!r}.")
                kept[k] = {"state": str(v["state"]).lower(), "by": str(v.get("by") or ""), "date": str(v.get("date") or ""),
                           "note": str(v.get("note") or "")}
            self.s["evidence"] = kept
        elif section in ("site", "data", "longterm", "map", "layout", "environment"):
            values = dict(values)
            if section == "layout" and "losses" in values:         # checked when entered, not when the layout runs
                from .energy import EnergyError, budget  # noqa: PLC0415
                try:
                    values["losses"] = budget.losses_table(values["losses"])    # nothing given: the table of defaults
                except EnergyError as e:
                    raise ProjectError(str(e)) from e
            if section == "layout" and values.get("turbine") not in (None, "", self.s["layout"].get("turbine")):
                values = {**self._turbine_chosen(str(values["turbine"])), **{k: v for k, v in values.items() if k != "turbine"}}
            channels = values.pop("channels", None) if section == "data" else None
            clock = _clock(values.pop("clock_corrections")) if section == "data" and "clock_corrections" in values else None
            costs = values.get("costs") if section == "layout" and isinstance(values.get("costs"), dict) else None
            if costs:                                          # as the settings were written before: the life and the return stood beside the costs
                values["costs"] = {k: v for k, v in costs.items() if k not in WERE_COSTS}
                old = {new: costs[k] for k, new in WERE_COSTS.items() if k in costs}
                self.s[terms.SECTION] = terms.put(self, old) if old else self.s[terms.SECTION]
            self.s[section] = _merge(self.s[section], values)
            if costs is not None:
                self._price_layout()
            if section == "layout" and "buildings_file" in values and not values["buildings_file"]:
                self.s["results"].pop("buildings", None)       # the fetched buildings were removed: so is their summary
            if section == "layout" and "baseline_file" in values and not values["baseline_file"]:
                self.s["results"].pop("baseline", None)        # the baseline was taken off: so is its check
            if channels is not None:            # replaced as a whole, so a sensor can be taken out again
                self.s["data"]["channels"] = _channels(channels)
            if clock is not None:               # replaced as a whole too
                self.s["data"]["clock_corrections"] = clock
        elif section == terms.SECTION:
            self.s[section] = terms.put(self, dict(values or {}))
            self._price_layout()
        else:
            raise ProjectError(f"Unknown settings section '{section}'.")
        self.save()

    def attach(self, kind: str, source) -> str:
        """Copy a constraints file (exclusions, receptors or boundary), a file of turbine positions or a site baseline
        into the project. A shapefile given as its .shp is stored zipped with its other parts. Returns the stored path."""
        if kind not in ("exclusions", "receptors", "boundary", "positions", "baseline"):
            raise ProjectError(f"Unknown file kind '{kind}'.")
        src = Path(source)
        if not src.is_file():
            raise ProjectError(f"File not found: {src}")
        if kind == "baseline":
            return self._attach_baseline(src)
        from .environment import constraints  # noqa: PLC0415
        try:
            feats = constraints.read_features(src)
        except constraints.ConstraintError as e:
            raise ProjectError(str(e)) from e
        if kind == "receptors":
            from .environment.buildings import NOT_A_HOME  # noqa: PLC0415
            if not any(f.kind == "point" or NOT_A_HOME.match(f.name or "") for f in feats):
                raise ProjectError("The homes file holds no points. Give a GeoJSON, KML or CSV file with one point per "
                                   "home, or outlines named 'not a home' to take fetched buildings out.")
        if kind == "positions" and not any(f.kind == "point" for f in feats):
            raise ProjectError("The turbine positions file holds no points. Give a GeoJSON, KML or CSV file with one "
                               "point per turbine.")
        if kind == "boundary" and not any(f.kind == "polygon" for f in feats):
            raise ProjectError("The boundary file holds no polygon.")
        if src.suffix.lower() == ".shp":            # the parts beside it go with it, in one zip
            from . import gis  # noqa: PLC0415
            dest = self.path("constraints", f"{kind}.zip")
            with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
                for part in gis.SHP_PARTS:
                    q = src.with_suffix(part)
                    if not q.is_file():
                        q = src.with_suffix(part.upper())
                    if q.is_file():
                        z.write(q, src.stem + part)
        else:
            dest = self.path("constraints", f"{kind}{src.suffix.lower()}")
            if src.resolve() != dest.resolve():
                shutil.copyfile(src, dest)
        for old in self.path("constraints").glob(f"{kind}.*"):      # the file it replaces, of another type
            if old.resolve() != dest.resolve() and old.suffix.lower() in (".zip", ".geojson", ".json", ".kml", ".kmz", ".csv", ".tsv", ".xlsx", ".xlsm", ".gpkg"):
                old.unlink(missing_ok=True)
        self.s["layout"][f"{kind}_file"] = self.rel(dest)
        self.save()
        return self.rel(dest)

    def _attach_baseline(self, src: Path) -> str:
        """Check a site baseline against the rules (environment.baseline) and, when it has no errors, keep it under its
        own name in constraints/. The check list is written to constraints/baseline_check.md either way."""
        from .environment import baseline  # noqa: PLC0415
        b = baseline.read(src)
        tip, rotor = self._tip_rotor()
        if b.ok:
            self.keep_start(b.format)
        overrides = self.distances()
        baseline.write_checklist(b, self.path("constraints"), overrides, tip, rotor)
        if not b.ok:
            self.s["results"]["baseline_refused"] = {"file": src.name, "errors": len(b.errors), "warnings": len(b.warnings),
                                                     "check": "constraints/baseline_check.md",
                                                     "first": [{k: e[k] for k in ("code", "layer", "id", "text")} for e in b.errors[:8]]}
            self.save()
            raise ProjectError(f"The baseline {src.name} has {len(b.errors)} error{'s' if len(b.errors) != 1 else ''} and was not "
                               f"taken: {baseline.first_errors(b, 3)} The whole check list is in constraints/baseline_check.md.")
        dest = self.path("constraints", src.name)                  # the one in use before stays beside it, as every earlier revision does
        if src.resolve() != dest.resolve():
            if dest.is_file() and _file_mark(dest) != _file_mark(src):                  # another content under the same name: what was there is kept too
                shutil.copy2(dest, self.path("constraints", "earlier", f"{dest.stem}, until {datetime.now():%Y-%m-%d %H%M%S}{dest.suffix}"))
            shutil.copyfile(src, dest)
        self.s["layout"]["baseline_file"] = self.rel(dest)
        self.s["results"]["baseline"] = baseline.summary(b, overrides, tip, rotor)
        self.s["results"].pop("baseline_refused", None)
        self.save()
        return self.rel(dest)

    def _tip_rotor(self) -> tuple:
        """(tip height, rotor diameter) in metres of the turbine in the settings, for the buffers set from them."""
        try:
            t = self.turbine()
            return float(t.hub_m + t.rotor_m / 2.0), float(t.rotor_m)
        except ProjectError:
            return 200.0, 160.0

    def flow_model(self, step: str = "map") -> str:
        """The wind map method the step's result was made with; before there is one, the method chosen. A method chosen
        after the run is not what the map on the screen shows."""
        r = self.result(step) or {}
        return r.get("engine") or (r.get("settings_used") or {}).get("engine") or self.s["map"].get("engine") or "linear"

    def homes_given(self) -> bool:
        """Does the project hold homes from anywhere: open data, a file, or a site baseline?"""
        L, found = self.s["layout"], self.result("buildings")
        return bool((L.get("buildings_file") and (not found or found.get("n"))) or L.get("receptors_file") or L.get("baseline_file"))

    def baseline(self):
        """The site baseline of the project (environment.baseline.Baseline), or None when there is none."""
        rel = self.s["layout"].get("baseline_file")
        if not rel:
            return None
        f = self.folder / rel
        if not f.is_file():
            raise ProjectError(f"The site baseline is missing from the project: {rel}. Choose it again.")
        from .environment import baseline  # noqa: PLC0415
        b = baseline.read_again(f, _file_mark(f))
        if not b.ok:
            raise ProjectError(f"The site baseline {f.name} no longer passes its check: {baseline.first_errors(b, 3)}")
        return b

    def baseline_template(self, example: bool = False) -> str:
        """An empty site baseline (or, with example, the invented one of the demo site) in constraints/templates/, in
        the UTM zone of the site when its position is known. Returns its path in the project."""
        import re  # noqa: PLC0415

        from . import gis  # noqa: PLC0415
        from .environment import baseline  # noqa: PLC0415
        folder = self.path("constraints", "templates", "x").parent
        if example:
            from .demo import baseline_example  # noqa: PLC0415
            return self.rel(baseline_example(folder))
        try:
            site = self.site()
            crs = gis.crs_for(site["lat"], site["lon"])
        except ProjectError:
            crs = gis.GEOGRAPHIC
        code = re.sub(r"[^A-Za-z0-9]", "", str(self.s.get("name") or ""))[:10].upper() or "PROJECT"
        return self.rel(baseline.template(folder, code, 1, crs))

    def distances(self, new_format: int = 0):
        """The project's own distances by category, with what it keeps of the starting distances of a baseline of format 1. new_format 2: as
        they will stand once a baseline of that format is in use."""
        from .environment import baseline  # noqa: PLC0415
        L = self.s["layout"]
        return baseline.Distances(L.get("baseline_buffers"), L.get("baseline_start") or self._start_of_format_1(new_format), L.get("baseline_open"))

    def _start_of_format_1(self, new_format: int) -> dict | None:
        from .environment import baseline  # noqa: PLC0415
        rel = self.s["layout"].get("baseline_file")
        nm = baseline.parse_name(Path(rel).name) if rel else None
        if new_format < 2 or not rel or (nm or {}).get("format") == 2 or (nm is None and self.baseline().format == 2):
            return None
        return {k: baseline.buffer_rule_m(baseline.BY_KEY[k].buffer, 0.0, 0.0) for k in baseline.ASK_FIRST if k not in (self.s["layout"].get("baseline_open") or [])}

    def keep_start(self, new_format: int) -> None:
        """Before a baseline of format 2 takes the place of one of format 1: the starting distances the project had for the nine categories
        that have none any more stay, as its own working values. No land comes free by the change of format."""
        start = None if self.s["layout"].get("baseline_start") else self._start_of_format_1(new_format)
        if start:
            self.s["layout"]["baseline_start"] = start

    def set_baseline_buffer(self, key: str, value) -> None:
        """The buffer of one category of the site baseline, in metres, for this project; empty: the file's or the
        category's own."""
        from .environment import baseline  # noqa: PLC0415
        if key not in baseline.BY_KEY:
            raise ProjectError(f"Unknown baseline category '{key}'.")
        d = dict(self.s["layout"].get("baseline_buffers") or {})
        if value in (None, ""):
            d.pop(key, None)
        else:
            d[key] = _num(value, f"Buffer of {baseline.BY_KEY[key].label.lower()}", 0, 20000)
        self.s["layout"]["baseline_buffers"] = d
        try:
            self.baseline_check()
        except ProjectError:
            pass
        self.save()

    def baseline_check(self) -> dict | None:
        """The check of the site baseline as it stands, with the buffers of the settings (for the screen)."""
        b = self.baseline()
        if b is None:
            return None
        from .environment import baseline  # noqa: PLC0415
        tip, rotor = self._tip_rotor()
        overrides = self.distances()
        out = baseline.summary(b, overrides, tip, rotor)
        self.s["results"]["baseline"] = out
        return out

    # ---------- results and state ----------

    def check_cancelled(self) -> None:
        """Stop here if the user asked. Every line a run writes to its log looks here, and the layout all the way through; what
        the run had written by then is put back by whole_or_nothing, so that the last completed result and its files stay as they were."""
        self.sign_of_life()
        if self.halt and self.halt():
            raise RunCancelled(CANCELLED)

    @contextlib.contextmanager
    def whole_or_nothing(self, step: str, kept_earlier=None):
        """While a calculation runs: the folders and files it writes (RUN_WRITES) are set aside first, with a note of the run.
        When it finishes, the copies go. When it does not (stopped, failed, broken off with Ctrl+C), they are put back exactly
        (their contents and their times), what the run added is taken away, and the settings and results in memory go back to
        what they were. When the program itself ends in the middle (ended from outside, a crash, the power gone), the note is
        still there, and the next opening of the project does the same (after_a_sudden_end). So a calculation leaves its whole
        result or nothing. "x/*" in RUN_WRITES: only what the run adds to the folder x is taken away again.
        kept_earlier: the copy of the result before this run, when this run made one (the folder of earlier results)."""
        from .flow import procs  # noqa: PLC0415
        names = [n for n in RUN_WRITES[step] if n != "reports" or self.reports_with_runs or step == "pack"]
        side = self.folder / SET_ASIDE
        shutil.rmtree(side, ignore_errors=True)
        kept = copy.deepcopy(self.s)
        was = {}
        had = sorted(Path(d).relative_to(self.folder).as_posix() for d, _, _ in os.walk(self.folder))
        began = time.time()
        try:
            for name in names:
                src = self.folder / name
                if name.endswith("/*"):
                    was[name] = sorted(q.name for q in src.parent.iterdir()) if src.parent.is_dir() else []
                elif src.is_dir():
                    shutil.copytree(src, side / name)
                    was[name] = "folder"
                elif src.is_file():
                    (side / name).parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(src, side / name)
                    was[name] = "file"
                else:
                    was[name] = None
            side.mkdir(parents=True, exist_ok=True)
            stands = self.folder / (FILE if self.settle() else WAITING)      # as the project stands: while another program holds the file, that waits beside it
            if stands.is_file():
                shutil.copy2(stands, side / FILE)
            me = os.getpid()
            note = {"step": step, "began": f"{datetime.fromtimestamp(began):%Y-%m-%d %H:%M:%S}", "began_s": began, "pid": me, "born": procs.born(me), "host": _host(),
                    "was": was, "had": had, "earlier": self.rel(kept_earlier) if kept_earlier else None, "made_with": __version__}
            procs.write(side / RUN_NOTE, note)
        except OSError as e:                                       # a full disk: the user hears it before anything is replaced
            shutil.rmtree(side, ignore_errors=True)
            raise ProjectError(f"What this calculation may replace could not be set aside, so it was not run: {e}. "
                               "Free some space or close the program that has the file open, then run it again.") from e
        self._sign = [side / RUN_NOTE, time.monotonic()]
        mark = str(self.folder.resolve())
        _AT_WORK.add(mark)
        try:
            yield
        except BaseException as e:                                 # stopped, failed or broken off: nothing of it stays
            _AT_WORK.discard(mark)
            self._sign = None
            failed, _ = _put_back(self.folder, note)
            if self.s != kept:
                self.s.clear()
                self.s.update(kept)
                self.save()
            if failed:
                trouble = ("some files could not be put back as they were, most likely because another program has them open: " + "; ".join(failed)
                           + f". The copies set aside are kept in {side}. Close the files and run it again.")
                if isinstance(e, RunCancelled):
                    raise RunCancelled("The run was stopped, but " + trouble) from None
                if isinstance(e, Exception):
                    raise ProjectError(f"{e} Also, {trouble}") from e
                raise
            _clear(side)
            raise
        else:
            _AT_WORK.discard(mark)
            self._sign = None
            _clear(side)

    def settle_before_a_run(self, log=print) -> None:
        """Before a calculation sets anything aside: no other copy of the program may be at work on this project, and a calculation
        that the program's end cut off is put back first (a project that was open all the while has not seen it yet)."""
        from .flow import procs  # noqa: PLC0415
        side = self.folder / SET_ASIDE
        there = procs.read(side / RUN_NOTE)
        if there is None:
            return
        if _at_work(there) and (int(there.get("pid") or 0) != os.getpid() or str(self.folder.resolve()) in _AT_WORK):
            raise ProjectError(f"Another copy of Bohemian Wind is at work on this project: {_calculation(there)}, since {str(there.get('began'))[:16]}. "
                               "Wait until it has finished, or stop it there." if int(there.get("pid") or 0) != os.getpid() else
                               f"A calculation is still at work on this project: {_calculation(there)}, since {str(there.get('began'))[:16]}. Wait until it has finished.")
        said = after_a_sudden_end(self.folder, mine=True)
        if (side / RUN_NOTE).is_file() and (side / RUN_DONE).exists() and not _clear(side, HELD_WAIT_S):
            raise ProjectError(f"Another program has a file of this project open that the next calculation needs: {side / RUN_NOTE}. Close it there and run this again. "
                               "The last completed result and its files are whole.")
        if (side / RUN_NOTE).is_file():
            raise ProjectError(said or "An earlier calculation could not be put back as it was. Close the files of this project that are open in other programs and run it again.")
        if said:
            log(said)
        if self.changed_on_disk():
            self.reload()
            self.mended = None                               # said in the log just now

    def sign_of_life(self) -> None:
        """The calculation at work says that it still is, now and then: after a sudden end, what appeared in its folders long after
        the last sign is known not to be its own (after_a_sudden_end)."""
        sign = self._sign
        if sign is not None and time.monotonic() - sign[1] >= SIGN_EVERY_S:
            sign[1] = time.monotonic()
            with contextlib.suppress(OSError):
                os.utime(sign[0])

    def result(self, step: str) -> dict | None:
        r = self.s["results"].get(step)
        if step == "layout" and r is not None:      # held back when read too: a result from before the rule shows no P90
            from .energy import exceedance  # noqa: PLC0415
            exceedance.hold_back(r)
        return r

    def _store(self, step: str, summary: dict) -> dict:
        summary = dict(summary)
        summary["at"] = self._stamp(step)
        summary["made_with"] = __version__
        summary["based_on"] = {n: (self.result(n) or {}).get("at") for n in NEEDS[step]}
        if step in ("map", "layout"):   # both rest on the long-term mean: a new long-term run marks them out of date
            summary["based_on"]["longterm"] = (self.result("longterm") or {}).get("at")
        if step == "layout":            # and the layout on the buildings: fetching or removing them marks it out of date
            summary["based_on"]["buildings"] = (self.result("buildings") or {}).get("at")
        if step == "pack":              # the screening is in the pack only when it was up to date
            summary["based_on"]["environment"] = (self.result("environment") or {}).get("at") if self.status("environment") == "done" else None
        from . import standing  # noqa: PLC0415
        if step in standing.STEP_READS:
            now = standing.Now(self)
            summary[standing.KEPT_AS] = {k: now.part(k) for k in standing.STEP_READS[step]}
        if step in FEEDS:
            summary["inputs"] = self.inputs(step)
            summary["settings_used"] = copy.deepcopy(FEEDS[step](self.s))       # kept with the result: the settings may change after it
        self.s["results"][step] = summary
        self.save()
        if step in STEPS:
            from . import provenance  # noqa: PLC0415
            provenance.write(self)
        return summary

    def _stamp(self, step: str) -> str:
        """The time of a run, to the second. The steps tell each other's runs apart by it, so a second run of a step
        within the same second waits for the next one."""
        before = (self.result(step) or {}).get("at")
        while True:
            at = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
            if at != before:
                return at
            time.sleep(0.05)

    def inputs(self, step: str) -> str:
        """A mark of the settings a step works from and of the files they name (see FEEDS)."""
        return self._mark_of(step, FEEDS[step](self.s))

    def _but_for_the_costs(self, step: str, r: dict) -> bool:
        """For a layout from before its mark left the costs out: whether nothing but the costs has changed, and they do not place its turbines
        or say the same as they did."""
        used = (r.get("settings_used") or {}).get("costs") if step == "layout" else None
        if not used:
            return False
        from .energy import cost  # noqa: PLC0415
        feed = FEEDS[step](self.s)
        now = feed.get("costs")
        try:
            if now is not None and (cost.read(used) != cost.read(now) or _canon(used.get("connection")) != _canon(now.get("connection"))):
                return False
        except (cost.CostError, ValueError):
            return False
        return r.get("inputs") == self._mark_of(step, {**feed, "costs": used})

    def _mark_of(self, step: str, feed: dict) -> str:
        files = {k: _file_mark(self.resolve(v)) for k, v in feed.items() if k.endswith("_file") and v}
        if step == "map" and feed.get("engine") == "roughness":     # with no file named, the maps a tool put in this project are what it reads
            files.update({k: _file_mark(v) for k, v in self.roughness_settings().items() if k.endswith("_file") and v})
        if step == "map" and feed.get("engine") == "several":       # the list of masts, and every series it names
            files["masts"] = self._mast_marks()
        if step in MODEL_OF:                                        # a model that was added in a file of its own (models.py) stands for what that file holds
            from . import models  # noqa: PLC0415
            family, setting = MODEL_OF[step]
            if came := models.mark_of(family, feed.get(setting)):
                files["model"] = came
        text = json.dumps([_canon(feed), files], sort_keys=True)
        return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]  # noqa: S324 (a change mark, not a secret)

    def stale_reason(self, step: str, memo: dict | None = None) -> str | None:
        """Why a result is out of date, in a sentence; None when it is up to date or there is none. memo: answers
        already worked out in the same pass (the state of all six steps asks about each step many times over)."""
        if memo is not None and step in memo:
            return memo[step]
        why = self._stale_reason(step, memo)
        if memo is not None:
            memo[step] = why
        return why

    def _stale_reason(self, step: str, memo: dict | None) -> str | None:
        r = self.result(step)
        if not r:
            return None
        if step in FEEDS and r.get("inputs") not in (None, self.inputs(step)) and not self._but_for_the_costs(step, r):      # results from before this mark was kept carry none
            return "A setting or a file it works from was changed after it ran."
        based = dict(r.get("based_on") or {})
        if step == "layout":
            based.setdefault("buildings", None)     # a layout from before any buildings were fetched
        if step == "pack" and "environment" in based:
            now = (self.result("environment") or {}).get("at") if self.status("environment", memo) == "done" else None
            if based.pop("environment") != now:
                return "The noise and shadow flicker screening changed after the pack was built."
        for n, at in based.items():
            if (self.result(n) or {}).get("at") != at:
                if n in STEPS and self.stale_reason(n, memo):
                    return f"It rests on '{STEP_NAMES[n]}', which is out of date."
                changed = self._changed_for(step, r)
                if changed == []:                              # it ran again, and what this step takes from it is what it was
                    continue
                if changed:
                    return changed[0]
                return ("The buildings from open data were fetched or removed after it ran." if n == "buildings"
                        else f"'{STEP_NAMES[n]}' was run again after it.")
            if n in STEPS and self.stale_reason(n, memo):
                return f"It rests on '{STEP_NAMES[n]}', which is out of date."
        if step == "layout":
            from .energy import record  # noqa: PLC0415
            return record.behind(self, r) or None
        return None

    def _changed_for(self, step: str, r: dict) -> list | None:
        """What a step takes from the calculations before it and is not what it was when the step ran, each in a sentence (standing.py). None
        for a result from before the marks were kept."""
        from . import standing  # noqa: PLC0415
        marks = r.get(standing.KEPT_AS)
        if not marks or step not in standing.STEP_READS:
            return None
        now = standing.Now(self)
        changed = [standing.has_changed(k) for k, v in marks.items() if now.part(k) != v]
        return changed if changed or all(v is not None for v in marks.values()) else None      # a part that could not be read then says nothing

    def status(self, step: str, memo: dict | None = None) -> str:
        """'done', 'stale' (out of date: see stale_reason), 'ready' or 'blocked'."""
        if self.result(step):
            return "stale" if self.stale_reason(step, memo) else "done"
        return "ready" if all(self.result(n) for n in NEEDS.get(step, ())) else "blocked"

    def redo(self, step: str, memo: dict | None = None) -> list:
        """The earlier steps that are out of date, in order: they are run again before this one."""
        return [n for n in RESTS_ON.get(step, ()) if self.result(n) and self.status(n, memo) == "stale"
                and not (n == "longterm" and self.source() != "mast")]      # no mast: nothing to correct, the step is passed over

    def _guard(self, step: str) -> None:
        """Nothing new is built on an out-of-date result."""
        for n in NEEDS.get(step, ()):
            why = self.stale_reason(n)
            if why:
                raise ProjectError(f"'{STEP_NAMES[n]}' is out of date. {why} Run it again, then this one.")

    def _energy(self) -> dict | None:
        """The record of the layout's energy, and what the project's own cables and line would take (energy/record.py)."""
        from .energy import record  # noqa: PLC0415
        try:
            lay = self.result("layout")
            design = record.design_of(self)
            return {**record.of(lay), "words": record.in_words(lay), "design": {k: design[k] for k in ("pct", "cables_pct", "grid_pct", "line")} if design else None}
        except (KeyError, TypeError, ValueError, OSError):          # a layout of a very early version, without what the record needs
            return None

    def _of_the_layout(self) -> dict:
        """The three records that stand beside the layout, worked out as the project stands: its energy, its cost, and the ground under it."""
        from . import landstates  # noqa: PLC0415
        from .economics import record  # noqa: PLC0415
        try:
            cost = record.figure(self)
        except (ProjectError, KeyError, TypeError, ValueError, OSError):
            cost = None
        return {"energy": self._energy(), "cost": cost, "under": landstates.of(self)}

    def state(self) -> dict:
        out = {k: v for k, v in self.s.items() if k != "results"}
        out["folder"] = str(self.folder)
        memo: dict = {}
        out["steps"] = [{"key": k, "name": STEP_NAMES[k], "status": self.status(k, memo), "result": self.result(k), **(self._of_the_layout() if k == "layout" and self.result(k) else {}),
                         "needs": [STEP_NAMES[n] for n in NEEDS[k] if not self.result(n)],
                         "why": self.stale_reason(k, memo), "redo": self.redo(k, memo)} for k in STEPS]
        from .economics import terms  # noqa: PLC0415
        out["terms"] = terms.of(self)
        out["buildings"] = self.result("buildings")
        out["baseline"] = self.result("baseline") if self.s["layout"].get("baseline_file") else None
        out["baseline_refused"] = self.result("baseline_refused")
        out["missing"] = self.missing()
        if str(self.s["layout"].get("turbine") or "").endswith("]"):
            from .turbines import library  # noqa: PLC0415
            out["turbine_where"] = library.where(self.folder, self.s["layout"]["turbine"])
            ref = self._reference_turbine()
            if ref is not None:
                out["turbine_where"]["reference"] = ref.turbine.name
        try:
            out["buildings_half_km"] = self.buildings_half_km()       # how far out "Get buildings" would fetch now
        except ProjectError:
            out["buildings_half_km"] = None
        return out

    # ---------- shared pieces ----------

    def climate(self) -> dict:
        r = self.result("data")
        if not r or not r.get("climate") or not self.path(r["climate"]).is_file():
            raise ProjectError("Check the mast data first: the later steps work from its wind climate.")
        return _climate.load(self.path(r["climate"]))

    def source(self) -> str:
        """Where step 1's wind comes from: "mast" (logger files), "atlas" or "table" (a site without a mast)."""
        return str(self.s["data"].get("source") or "mast")

    def measured(self, clim: dict | None = None) -> bool:
        from . import resource  # noqa: PLC0415
        return resource.measured(clim or self.climate())

    def site(self, need_position: bool = True) -> dict:
        c = self.climate()["site"] if self.result("data") else {}
        s = self.s["site"]
        lat = s.get("lat") if s.get("lat") is not None else c.get("lat")
        lon = s.get("lon") if s.get("lon") is not None else c.get("lon")
        elev = s.get("elevation_m") if s.get("elevation_m") is not None else c.get("elevation_m")
        if need_position and (lat is None or lon is None):
            raise ProjectError("The mast position is not known: the logger files give none. Enter the latitude and "
                               "longitude under 'Mast data', check the data again, then run this again.")
        return {"lat": lat, "lon": lon, "elevation_m": elev}

    def speed_scale(self, clim: dict | None = None) -> dict:
        """What the wind climate's speeds are multiplied by, and why (see climate.speed_scale). A long-term
        correction that is out of date is not used: its mean belongs to other data or to another reference."""
        clim = clim or self.climate()
        if not self.measured(clim):                # an atlas or a table is a long-term mean already
            what = f"{clim['source']['name']}: {clim['mean_ws']:.2f} m/s at {clim['height_m']:g} m, not measured"
            return {"scale": 1.0, "mean_ws": float(clim["mean_ws"]), "records_mean_ws": float(clim["mean_ws"]),
                    "basis": what + "; a long-term mean already, so no long-term correction", "short": what, "lean": ""}
        r = self.result("longterm")
        why = self.stale_reason("longterm")
        if why:
            raise ProjectError(f"The long-term correction is out of date. {why} Run Long-term correction "
                               "again, then this step, so both rest on the same data.")
        return _climate.speed_scale(clim, r)

    def vane_offset(self) -> tuple:
        off = _num(self.s["data"].get("direction_offset_deg"), "Vane correction", -360, 360, True) or 0.0
        return off, (f"wind directions turned by {off:+g} degrees (vane correction entered in the project)" if off else "")

    def alpha(self, clim: dict) -> tuple:
        own = _num(self.s["data"].get("shear_alpha"), "Shear exponent", -0.2, 0.8, True)
        if own is not None:
            return own, f"shear exponent {own:g} entered in the project carries the wind to hub height"
        a = (clim.get("shear") or {}).get("alpha")
        if a is None:
            return DEFAULT_ALPHA, (f"no shear measured (one height): an assumed power-law exponent of {DEFAULT_ALPHA:g} "
                                   "carries the wind to hub height")
        return float(a), (f"{'measured shear' if self.measured(clim) else 'shear'} exponent {a:.3f} ({clim['shear']['basis']}) "
                          "carries the wind to hub height")

    def warnings(self, clim: dict) -> list:
        """What a reader must know before trusting anything carried away from the mast."""
        out = []
        if not self.measured(clim):
            src = clim["source"]
            out.append(f"No wind was measured at this site. The wind comes from {src['name'].split(',')[0].lower() if src['kind'] == 'table' else 'the Global Wind Atlas'}"
                       f" and may stand {src['speed_uncertainty_pct']:g} % or more from what a mast would measure: an "
                       "indication for choosing where to measure, not an estimate to plan on.")
            out += list(src.get("cautions") or [])
        w = (clim.get("height_choice") or {}).get("warning")
        if w:
            out.append(w)
        w = (clim.get("shear") or {}).get("warning")
        if w and self.s["data"].get("shear_alpha") in (None, ""):
            out.append(w)
        if clim.get("no_direction"):
            out.append("No wind direction was measured: every direction is given the same wind, so the wind map and the "
                       "wake losses are rough.")
        if clim.get("summary"):                    # step 1 read monthly summary tables (intake/summary.py)
            out.append("The wind climate rests on monthly summary tables, not on checked ten-minute records"
                       + ("" if clim.get("no_direction") else ", and its wind directions are a reanalysis's, not the mast's")
                       + ": a first view, to be redone from the records.")
        lt = self.result("longterm") or {}
        cautions = list(lt.get("cautions") or [])            # a part-year, a thin month or a doubtful vane reaches the energy too
        v = lt.get("vane_check")
        if v and float(v.get("offset_applied_deg") or 0.0) != self.vane_offset()[0]:
            cautions = [c for c in cautions if c != v.get("caution")]
            cautions.append("The vane correction was changed after the vane north check of the long-term correction: "
                            "run Long-term correction again to check the wind direction with the new correction.")
        return out + cautions

    def site_checks(self, grid, clim: dict) -> tuple:
        """Two checks of where the mast stands, from the terrain: its barometer against the reanalysis air at the
        ground of the coordinates entered, and how steep the ground round it is. ({...}, warnings)."""
        from .energy import budget  # noqa: PLC0415
        from .energy.turbine import position_check  # noqa: PLC0415
        d = clim.get("density") or {}
        ground = float(grid.sample(0.0, 0.0))
        pos = position_check(d.get("pressure_hpa"), d.get("pressure_valid_pct"), d.get("pressure_sensor_height_m"), ground,
                             (self.result("longterm") or {}).get("reference_air"))
        steep = float(grid.steep_share_round(0.0, 0.0, budget.STEEP_RADIUS_M, budget.STEEP_LIMIT_PCT)[0])
        info = {"position_check": pos, "steep_share_mast_pct": round(steep, 1), "complex_terrain": budget.is_complex(steep)}
        if pos is None and d.get("pressure_hpa") is None and d.get("mean") is not None and "pressure_valid_pct" not in d:
            info["position_check_note"] = "Check the mast data again to check the mast's position against its barometer."
        out = [pos["caution"]] if pos and pos["caution"] else []
        return info, out

    def complex_warning(self, steep_pct: float, engine: str = "linear") -> str:
        from .energy import budget  # noqa: PLC0415
        from .energy.assess import _complex_model_text  # noqa: PLC0415
        return (f"Complex terrain round the mast: {steep_pct:.0f} % of the ground within {budget.STEEP_RADIUS_M / 1000:g} km is steeper "
                f"than {budget.STEEP_LIMIT_PCT:g} % (17 degrees). " + _complex_model_text(engine).replace(" there;", " here;") +
                " The energy step multiplies the horizontal uncertainty of turbines here by "
                f"{budget.H_COMPLEX_FACTOR:g}. Before relying on the wind away from the mast, have an independent flow study "
                "(for example CFD) made by an independent assessor.")

    def long_term_uncertainty(self, clim: dict) -> dict:
        """The long-term term for this campaign (budget.long_term_pct): corrected or not, and how many calendar
        months it covers."""
        from .energy import budget  # noqa: PLC0415
        if not self.measured(clim):                # no campaign: the energy is given as a range, not from these terms
            return {"pct": 0.0, "corrected": True, "basis": f"{clim['source']['name']}: a long-term mean already"}
        lt = self.result("longterm") or {}
        corrected = bool(lt.get("long_term")) and lt.get("applied") is not False     # a loose reference corrects nothing
        if corrected:
            cal, months = lt.get("calendar_months"), lt.get("months")
        else:
            series = _climate.monthly_series(clim)
            cal, months = len(set(series.index.month)), len(series)
        pct, why = budget.long_term_pct(cal, corrected, months)
        out = {"pct": pct, "corrected": corrected, "basis": why}
        second = lt.get("second") if corrected else None
        if second:
            out["reference_pct"] = budget.reference_pct(second["difference_pct"])
            out["basis"] += (f"; a second reference puts the long-term mean {second['difference_pct']:+.1f} % from the first, "
                             f"so the choice of reference counts {out['reference_pct']:.1f} %")
        return out

    def _turbine_chosen(self, name: str) -> dict:
        """The settings a chosen turbine brings: its key, its rated power and its rotor. A name that is no turbine here is refused: the sizes of
        the turbine before it would have stayed under the new name."""
        from .energy.turbine import PRESETS  # noqa: PLC0415
        from .turbines import TurbineError, library  # noqa: PLC0415
        name = name.strip()
        if name == "custom":                                       # another size: rated power and rotor are typed
            return {"turbine": name}
        key = next((k for k, t in PRESETS.items() if name.lower() in (k.lower(), t.name.lower())), None)
        if key:
            return {"turbine": key, "rated_kw": PRESETS[key].rated_kw, "rotor_m": PRESETS[key].rotor_m}
        try:
            key = library.named(name)
            t = library.get(key).turbine
        except TurbineError as e:
            if "There is no turbine" not in str(e):
                raise ProjectError(str(e)) from e
            near = library.nearest(name, PRESETS)
            raise ProjectError(f"There is no turbine called {name!r}, so the turbine was not changed." + (f" The nearest: {'; '.join(near)}." if near else "")
                               + " The turbines are those of Layout and energy and of the turbine library on this computer. For another size choose 'custom' and give the rated power and the rotor.") from e
        library.keep_in(self.folder, key)
        return {"turbine": key, "rated_kw": t.rated_kw, "rotor_m": t.rotor_m}

    def adopt_turbine(self) -> str:
        """The turbine that came with this project, put into the library on this computer as well. Where none came with it, the reference
        turbine that it was copied from."""
        from .turbines import TurbineError, library  # noqa: PLC0415
        key = self.s["layout"].get("turbine")
        try:
            ref = self._reference_turbine()
            if ref is None:
                return library.adopt(self.folder, key).ref
            e, _ = library.add(ref.turbine, note="a copy of the reference turbine")
            library.keep_in(self.folder, key)
            return e.ref
        except TurbineError as e:
            raise ProjectError(str(e)) from e

    def _reference_turbine(self):
        """The reference turbine that stands for the layout's turbine when neither this project nor the library here holds that one; or None."""
        from .turbines import library  # noqa: PLC0415
        key = self.s["layout"].get("turbine")
        w = library.where(self.folder, key)
        return None if not w or w["in_library"] or w["in_project"] else library.reference_like(key, (self.result("layout") or {}).get("turbine"))

    def turbine(self):
        from .energy.turbine import PRESETS, Turbine  # noqa: PLC0415
        L = self.s["layout"]
        hub = _num(L.get("hub_m"), "Hub height", 40, 250)
        if L.get("turbine") in PRESETS:
            p = PRESETS[L["turbine"]]
            return Turbine(p.name, p.rated_kw, p.rotor_m, hub)
        from .turbines import TurbineError, library  # noqa: PLC0415
        if library.in_project(L.get("turbine")):               # a turbine of the user's own library, with its version
            library.carried_by(self.folder)
            try:
                return library.for_layout(L["turbine"], hub)
            except TurbineError as e:
                if "There is no turbine" not in str(e) and "has no version" not in str(e):
                    raise ProjectError(str(e)) from e
                how = ("The program brings a reference turbine of the same name and size: take it under Layout and energy, Settings. " if self._reference_turbine() else
                       "Ask for the turbine's file where the project comes from and import it here (Turbine library), or choose another turbine in Layout and energy. ")
                raise ProjectError(f"This project's turbine, {library.where(self.folder, L['turbine'])['name']}, is not in the turbine library on this computer, and the project carries no copy of it. "
                                   f"{how}({e})") from e
        rated, rotor = _num(L.get("rated_kw"), "Rated power", 500, 20000), _num(L.get("rotor_m"), "Rotor diameter", 40, 300)
        if hub < rotor / 2 + 15:
            raise ProjectError("The hub height leaves less than 15 m between the blade tip and the ground.")
        return Turbine(f"Generic {rated / 1000:g} MW / {rotor:g} m", rated, rotor, hub)

    def grid(self):
        """The project's terrain. It is prepared by the wind map, and by whichever step first needs it when no wind
        map has been drawn (noise and shadow flicker need heights, not a wind map)."""
        from .terrain import Grid  # noqa: PLC0415
        f = self.folder / "terrain" / "grid.npz"
        if not f.is_file():
            return self.terrain_grid(lambda m: None)
        return Grid.load(f)

    def terrain_grid(self, log=print):
        """The terrain grid for the map area of the settings, a quarter wider than the map: the stored one when it
        fits, else downloaded (SRTM) and stored."""
        from . import terrain  # noqa: PLC0415
        m = self.s["map"]
        half = _num(m.get("half_km"), "Area half-width", 2, 30)
        res_m = _num(m.get("res_m"), "Grid cell size", 30, 500)
        site = self.site()
        gfile = self.folder / "terrain" / "grid.npz"
        need_half = half * 1.25
        grid = None
        if gfile.is_file():
            g = terrain.Grid.load(gfile)
            same_place = abs(g.lat0 - site["lat"]) < 1e-6 and abs(g.lon0 - site["lon"]) < 1e-6
            wide = min(-g.x[0], g.x[-1], -g.y[0], g.y[-1]) >= need_half * 1000 - g.res
            if same_place and wide and (abs(g.res - res_m) < 1e-6 or self.s.get("demo")):
                grid = g
                log(f"Terrain: using the stored grid ({g.source or 'no source recorded'}).")
        if grid is None:
            tiles = terrain.needed_tiles(site["lat"], site["lon"], need_half)
            tdir = self.path("terrain", "tiles", "x").parent
            missing = [t for t in tiles if not (tdir / f"{t}.hgt").is_file()]
            if missing:
                log(f"Downloading terrain tiles: {', '.join(missing)} ...")
            try:
                terrain.fetch_tiles(tiles, tdir, log=log)
                grid = terrain.from_srtm(tdir, site["lat"], site["lon"], half_km=need_half, res=res_m)
            except terrain.TerrainError as e:
                raise ProjectError(str(e)) from e
            grid.save(gfile)
            log(f"Terrain grid: {grid.shape[1]} x {grid.shape[0]} cells of {grid.res:g} m, "
                f"{float(np.nanmin(grid.elev)):.0f} to {float(np.nanmax(grid.elev)):.0f} m.")
        return grid

    def features(self, kind: str) -> list:
        from .environment import constraints  # noqa: PLC0415
        rel = self.s["layout"].get(f"{kind}_file")
        if not rel:
            return []
        f = self.folder / rel
        if not f.is_file():
            raise ProjectError(f"The {kind} file is missing from the project: {rel}. Choose it again.")
        try:
            return constraints.read_features(f)
        except constraints.ConstraintError as e:
            raise ProjectError(str(e)) from e

    def receptors(self, grid, outside: list | None = None, turbines: list | None = None) -> tuple:
        """The homes the siting rules, the noise and the flicker work with: the buildings fetched from open data, if
        any, with the user's own file on top (environment.buildings.combine). Returns (rows inside the grid given,
        counts by origin). Homes beyond the grid are counted, and added to outside when a list is given: step 4
        gives the grid of the wind map, step 5 the wider terrain round it.

        With a site baseline, its receptors take the place of the homes file, one row a receptor at its point nearest
        the turbines given (lat, lon); inside the baseline's study area only the baseline counts, and fetched
        buildings are kept beyond it. A baseline begun in the program has taken in the homes of the user's file that lie
        in its study area; those beyond it are kept too."""
        from .environment import buildings  # noqa: PLC0415
        bl = self.baseline()
        own = self.features("receptors") if bl is None or "joined" in (bl.about or {}) else []
        if bl is not None and own:
            own = [f for f in own if buildings.NOT_A_HOME.match(f.name or "")
                   or (f.kind == "point" and not bool(bl.in_study_area(np.array([f.coords[0][0]]), np.array([f.coords[0][1]]))[0]))]
        rel = self.s["layout"].get("buildings_file")
        fetched = []
        if rel:
            f = self.folder / rel
            if not f.is_file():
                raise ProjectError(f"The buildings file is missing from the project: {rel}. Get the buildings again, or "
                                   "remove them under 'Land and constraints'.")
            try:
                fetched = buildings.load(f)
            except buildings.BuildingsError as e:
                raise ProjectError(str(e)) from e
        within = 0
        if bl is not None and fetched:
            keep = ~bl.in_study_area(np.array([r["lat"] for r in fetched]), np.array([r["lon"] for r in fetched]))
            within = int((~keep).sum())
            fetched = [r for r, k in zip(fetched, keep.tolist()) if k]
        rows, counts = buildings.combine(fetched, own, grid.to_xy)
        if bl is not None:
            from .environment import baseline  # noqa: PLC0415
            txy = None
            if turbines:
                tx, ty = grid.to_xy(np.array([float(q["lat"]) for q in turbines]), np.array([float(q["lon"]) for q in turbines]))
                txy = np.column_stack([np.atleast_1d(tx), np.atleast_1d(ty)])
            mine = baseline.receptor_rows(bl, grid.to_xy, txy)
            from . import confidential  # noqa: PLC0415
            confidential.receptors(self, mine)
            rows = mine + rows
            counts["baseline"], counts["in_baseline"] = len(mine), within
        inside = [r for r in rows if grid.inside(r["x"], r["y"])]
        counts["inside"], counts["outside"] = len(inside), len(rows) - len(inside)
        if rows and not inside:                       # a list of another region is no knowledge of this one: three times as far out as the map reaches
            near = float(min(np.hypot(float(r["x"]), float(r["y"])) for r in rows))
            if near > 3.0 * float(max(abs(grid.x).max(), abs(grid.y).max())):
                counts["elsewhere_km"] = round(near / 1000.0, 1)
        if outside is not None and len(inside) < len(rows):
            keep = {id(r) for r in inside}
            outside.extend(r for r in rows if id(r) not in keep)
        return inside, counts

    @staticmethod
    def reach_m(lw: float, limit: float, n_turbines: int, rotor_m: float) -> float:
        """How far from its nearest turbine a home can be and still be over the noise level used (allowance
        included) or see shadow flicker, by the methods of step 5. Beyond it neither can happen."""
        from .environment import flicker, noise  # noqa: PLC0415
        return max(noise.reach_m(lw, limit - noise.UNCERTAINTY_DB, n_turbines), flicker.MAX_DISTANCE_ROTORS * rotor_m)

    def flicker_expected(self, turbines: list, t: dict) -> dict | None:
        """The figures for the expected case of shadow flicker: the wind rose at the hub, the share of the time each
        turbine runs in each sector (wind between cut-in and cut-out, the sector's Weibull scaled to the turbine's
        own mean wind), and the sunshine share as entered. None when the climate cannot give them."""
        from . import climate as _climate  # noqa: PLC0415
        try:
            clim = self.climate()
            centres, f, A, k = _climate.at_height(clim, float(t["hub_m"]), alpha=self.alpha(clim)[0], factor=self.speed_scale(clim)["scale"])
        except Exception:  # noqa: BLE001  (an older project without what this needs: the worst case still stands)
            return None
        f, A, k = (np.asarray(v, dtype=float) for v in (f, A, k))
        lay = self.result("layout") or {}
        mast = float(lay.get("mast_mean_ws") or 0.0)
        cut_in, cut_out = float(t.get("cut_in", 3.0)), float(t.get("cut_out", 25.0))
        run = np.zeros((len(turbines), len(f)))
        for j, q in enumerate(turbines):
            a = A * (float(q["free_ws"]) / mast if mast > 0 and q.get("free_ws") else 1.0)
            run[j] = np.exp(-(cut_in / a) ** k) - np.exp(-(cut_out / a) ** k)
        sun = self.s["environment"].get("sunshine_share")
        if sun not in (None, "", []):
            vals = [_num(v, "Sunshine share", 0, 1) for v in (sun if isinstance(sun, (list, tuple)) else [sun])]
            if len(vals) not in (1, 12):
                raise ProjectError("The sunshine share is one value for the whole year, or twelve, January first.")
            sun = vals if len(vals) == 12 else vals[0]
        else:
            sun = None
        return {"centres": [float(c) for c in centres], "freq": f, "run": run, "sunshine": sun}

    def buildings_half_km(self) -> float:
        """How far from the mast the buildings are fetched (half the side of the square): the search radius of step 4,
        or the farthest turbine of a layout that was given, plus a margin wide enough for the setback rule and for
        the homes the noise or the flicker of step 5 can reach, by the settings as they are."""
        from .environment import buildings  # noqa: PLC0415
        L, E = self.s["layout"], self.s["environment"]
        R = L.get("rules") or {}
        radius = _num(R.get("radius_km"), "Search radius", 1, 30)
        mapped = _num(self.s["map"].get("half_km"), "Area half-width", 2, 30, True)
        if mapped:                              # as in step 4: turbines are sought no farther out than the wind map
            radius = min(radius, mapped)
        margin, far = buildings.MARGIN_KM, 0.0
        try:
            given = [f.coords[0] for f in self.features("positions") if f.kind == "point"]
            if given:                           # turbine positions of the user's own: those step 4 takes, within the radius
                site = self.site()
                m_lon, m_lat = self._metres(site["lat"])
                xy = [((lon - site["lon"]) * m_lon, (lat - site["lat"]) * m_lat) for lat, lon in given]
                xy = [q for q in xy if np.hypot(*q) <= radius * 1000.0 + 1.0]
                far = max((max(abs(a), abs(b)) for a, b in xy), default=0.0) / 1000.0
            n = len(given) or int(_num(L.get("n_turbines"), "Number of turbines", 1, 150))
            from .environment import noise  # noqa: PLC0415
            reach = self.reach_m(_num(E.get("sound_power_dba"), "Sound power level", 85, 120)
                                 + (noise.CONCAVE_DB if E.get("terrain_corrections") else 0.0),     # a valley adds 3 dB
                                 _num(E.get("noise_limit_dba"), "Noise limit", 20, 80), n, self.turbine().rotor_m)
            setback = _num(R.get("receptor_setback_m"), "Setback from homes", 0, 5000)
            margin = max(margin, float(np.ceil(max(reach, setback) / 100.0)) / 10.0 + 0.2)
        except ProjectError:
            pass                                # settings still to be filled in: the usual margin
        return float(min(max(radius, far) + margin, buildings.MAX_HALF_KM))

    def buildings_edge_m(self, grid, x, y) -> float | None:
        """The shortest distance from the points x, y (local metres) to the edge of the square the buildings were
        fetched for; negative when a point lies outside it. None when the project uses no fetched buildings."""
        bld = self.result("buildings")
        if not bld or not self.s["layout"].get("buildings_file"):
            return None
        c = bld.get("centre")
        cx, cy = grid.to_xy(c["lat"], c["lon"]) if c else (0.0, 0.0)
        h = float(bld["half_km"]) * 1000.0
        x, y = np.atleast_1d(np.asarray(x, dtype=float)), np.atleast_1d(np.asarray(y, dtype=float))
        return float(np.min(h - np.maximum(np.abs(x - cx), np.abs(y - cy))))

    def _field_key(self, height_m: float) -> tuple:
        """(what a stored wind field has to agree with, the climate, the factor to the long term, the shear, the turn of the vane)."""
        from .flow import fields  # noqa: PLC0415
        m = self.s["map"]
        clim = self.climate()
        factor = self.speed_scale(clim)["scale"]
        alpha, _ = self.alpha(clim)
        offset, _ = self.vane_offset()
        key = {"height_m": float(height_m), "engine": m["engine"], "z0_m": float(m["z0_m"]), "factor": round(factor, 5),
               "alpha": round(alpha, 5), "climate": (self.result("data") or {}).get("at"), "half_km": float(m["half_km"]),
               "rotate_deg": offset, "gwa_dir": str(m.get("gwa_dir") or "") if m["engine"] == "atlas" else "",
               "field_version": fields.VERSION}
        from . import models  # noqa: PLC0415
        if came := models.mark_of("flow", m["engine"]):
            key["model"] = came
        if m["engine"] == "cfd":
            key["cfd"] = self.cfd_key(clim, offset)
        if m["engine"] == "several":
            key["several"] = {"masts": self._mast_marks(), "height": self.masts_height(clim)}
        if m["engine"] == "roughness":
            rough = self.roughness_settings()
            key["roughness"] = {**{k: v for k, v in rough.items() if not k.endswith(("_file", "_table"))},
                                **{k: _file_mark(v) if v else None for k, v in rough.items() if k.endswith(("_file", "_table"))}}
        return key, clim, factor, alpha, offset

    def _field_kept(self, height_m: float, key: dict):
        """The file of the wind field at this height when it was made for this key; None otherwise."""
        store, meta = self.folder / "maps" / f"windfield_{height_m:g}m.npz", self.folder / "maps" / f"windfield_{height_m:g}m.json"
        stored = self._stored_key(meta) if store.is_file() else {}
        same = stored and (stored == key or ({**stored, "cfd": None} == {**key, "cfd": None} and "cfd" in key and self._same_cfd(stored.get("cfd"), key["cfd"])))
        return store if same else None

    def stored_wind(self, height_m: float) -> tuple:
        """(the wind field at this height, its file) when one that still fits is stored; (None, None) otherwise. Nothing is computed."""
        from .flow import fields  # noqa: PLC0415
        try:
            store = self._field_kept(height_m, self._field_key(height_m)[0]) if self.result("map") else None
        except ProjectError:
            store = None
        return (fields.WindField.load(store), store) if store else (None, None)

    def wind_field(self, height_m: float, log=lambda m: None):
        """Wind field at height_m: the stored one if it matches, else computed from the stored terrain."""
        from . import models  # noqa: PLC0415
        from .flow import fields  # noqa: PLC0415
        m = self.s["map"]
        key, clim, factor, alpha, offset = self._field_key(height_m)
        store, meta = self.folder / "maps" / f"windfield_{height_m:g}m.npz", self.folder / "maps" / f"windfield_{height_m:g}m.json"
        if self._field_kept(height_m, key):
            return fields.WindField.load(store)
        grid = self.grid()
        if m["engine"] == "cfd":
            self.ensure_cfd(grid, clim, offset, log)
        log(f"Computing the wind field at {height_m:g} m ({models.called('flow', m['engine'], ENGINE_NAMES).lower()}) ...")
        gwa = self.resolve(m.get("gwa_dir")) if m["engine"] == "atlas" else None
        if m["engine"] == "atlas" and not gwa:
            raise ProjectError("The atlas engine needs the folder with the Global Wind Atlas GeoTIFF files for this area "
                               "(download them from globalwindatlas.info), or choose the own flow model.")
        try:
            wf = fields.wind_field(grid, clim, height_m, m["engine"], z0_m=float(m["z0_m"]), lt_factor=factor, alpha=alpha,
                                   gwa_dir=gwa, keep_half_m=float(m["half_km"]) * 1000.0, rotate_deg=offset,
                                   cfd_dir=self.folder / "cfd", settings=self.flow_settings(log))
        except fields.FlowError as e:
            raise ProjectError(str(e)) from e
        self.path("maps", "x")
        wf.save(store)
        meta.write_text(json.dumps(key), encoding="utf-8")
        return wf

    def flow_settings(self, log=None, engine: str | None = None, fetch: bool = True) -> dict | None:
        """What the flow models that need more than the map's own terrain are given. fetch: terrain tiles that are
        missing may be downloaded (the user chose this model for the wind map)."""
        engine = engine or self.s["map"]["engine"]
        if engine == "several":
            f = self.resolve(self.s["map"].get("masts_file"))
            return {"masts_file": str(f) if f else "", "masts_height_m": self.masts_height(self.climate()), "vane_offset_deg": self.vane_offset()[0]}
        if engine not in ("linear_wide", "roughness"):
            return None
        out = self.roughness_settings() if engine == "roughness" else {}
        demo = bool(self.s.get("demo"))
        tiles = self.path("terrain", "tiles", "x").parent
        if engine == "linear_wide" or not demo or any(tiles.glob("*.hgt")):
            out.update(tiles_dir=str(tiles), fetch_tiles=fetch, log=log)
        return out

    def masts_height(self, clim: dict) -> float:
        given = self.s["map"].get("masts_height_m")
        return float(given) if given not in (None, "") else float(clim["height_m"])

    def _mast_marks(self) -> list:
        from .flow import masts  # noqa: PLC0415
        f = self.resolve(self.s["map"].get("masts_file"))
        return [_file_mark(x) for x in masts.files(f)] if f else []

    def roughness_settings(self) -> dict:
        """What the roughness model reads: the file of the settings, or the land cover fetched into this project."""
        m, own = self.s["map"], self.folder / "terrain" / "landcover.tif"
        given, table = self.resolve(m.get("landcover_file")), self.resolve(m.get("roughness_table"))
        grown, asked = self.folder / "terrain" / "trees.tif", str(m.get("trees_file") or "").strip()
        trees = None if asked.lower() == "none" else self.resolve(asked) if asked else grown if grown.is_file() else None
        return {**({"trees_file": str(trees)} if trees else {}),
                "landcover_file": str(given) if given else str(own) if own.is_file() else "",
                "landcover_kind": str(m.get("landcover_kind") or "land cover"), "roughness_table": str(table) if table else ""}

    def cfd_key(self, clim: dict, offset: float) -> dict:
        """What a stored CFD run must match to be used: the terrain, the area, the roughness, the cell size and the
        wind directions (sectors turned by the vane correction). The terrain is named by its content, so a project that
        is copied, restored from a backup or kept in a synced folder keeps its run."""
        from .flow import cfd  # noqa: PLC0415
        m = self.s["map"]
        res = str(m.get("cfd_resolution") or "quick")
        if res not in cfd.RESOLUTIONS:
            raise ProjectError(f"Unknown CFD cell size '{res}'. Choose quick, standard or fine.")
        centres = (_climate.sector_arrays(clim)[0] + offset) % 360.0
        return {"version": cfd.VERSION, "resolution": res, "cell_m": cfd.RESOLUTIONS[res], "z0_m": float(m["z0_m"]),
                "half_km": float(m["half_km"]), "centres": [round(float(c), 2) for c in centres],
                "terrain": _file_mark(self.folder / "terrain" / "grid.npz")}

    def _same_cfd(self, stored, key: dict) -> bool:
        """Is this the stored run's key? Up to 0.3.10-dev it named the terrain by the time its file was written: such a
        run is taken when that time is the file's, give or take the two seconds that some file systems keep times to."""
        if stored == key:
            return True
        was = stored.get("terrain") if isinstance(stored, dict) else None
        gfile = self.folder / "terrain" / "grid.npz"
        return (isinstance(was, int) and was > 0 and {**stored, "terrain": ""} == {**key, "terrain": ""} and gfile.is_file()
                and abs(gfile.stat().st_mtime_ns - was) <= 2_000_000_000)

    @staticmethod
    def _stored_key(path) -> dict:
        try:
            got = json.loads(Path(path).read_text(encoding="utf-8"))
            return got if isinstance(got, dict) else {}
        except (OSError, ValueError):
            return {}

    def ensure_cfd(self, grid, clim: dict, offset: float, log=print) -> dict:
        """The stored CFD run when it matches the map's settings, else a new one (hours: see cfd.estimate)."""
        from .flow import cfd  # noqa: PLC0415
        log = getattr(log, "plain", log)         # a line of its log ends no CFD run: it looks for a stop itself, and ends its solvers first
        key = self.cfd_key(clim, offset)
        out = self.folder / "cfd"
        kfile = out / "cfd_key.json"
        stored = self._stored_key(kfile)
        if (out / "cfd.npz").is_file() and stored and self._same_cfd(stored, key):
            if stored != key:                    # a key of an earlier version: named by content from now on
                kfile.write_text(json.dumps(key), encoding="utf-8")
            log("CFD: using the stored run.")
            return key
        if cfd.find_openfoam() is None:
            raise ProjectError("The CFD method needs OpenFOAM. The Windows setup program installs it with Bohemian Wind; "
                               "on Linux install the openfoam package. Or choose the own flow model.")
        s = cfd.Settings(cell_m=key["cell_m"], z0_m=key["z0_m"])
        parts = [out / n for n in ("cfd.npz", "cfd.json", "cfd_key.json")]
        aside = None
        if parts[0].is_file() and stored:        # a run that took hours is kept beside the new one, never written over
            aside = out / "earlier" / f"{datetime.fromtimestamp(parts[0].stat().st_mtime):%Y%m%d-%H%M%S}"
            aside.mkdir(parents=True, exist_ok=True)
            for f in parts:
                if f.is_file():
                    paths.last_name(f, aside / f.name)
            log(f"CFD: the settings or the terrain have changed, so the run is made again. The earlier one is kept in {self.rel(aside)}.")
            self._cfd_aside_note(aside)
        kfile.unlink(missing_ok=True)
        try:
            cfd.run(grid, key["centres"], out, key["half_km"] * 1000.0, s, log=log, stop=getattr(self, "halt", None))
        except cfd.CfdError as e:
            if aside is not None:                # stopped or failed: the earlier run stands as it was
                self._cfd_back(aside)
            if str(e) == "stopped":
                raise RunCancelled("The CFD run was stopped. Nothing of it was kept, and your last completed result is as it was. "
                                   "Run the wind map again to start it afresh.") from e
            raise ProjectError(f"The CFD run did not finish: {e}") from e
        kfile.write_text(json.dumps(key), encoding="utf-8")
        (out / CFD_ASIDE).unlink(missing_ok=True)
        return key

    def _cfd_aside_note(self, aside) -> None:
        """Written while a CFD run is made in place of a stored one: which run was set aside, and by which copy of the program."""
        from .flow import procs  # noqa: PLC0415
        me = os.getpid()
        procs.write(self.folder / "cfd" / CFD_ASIDE, {"aside": self.rel(aside), "pid": me, "born": procs.born(me)})

    def _cfd_back(self, aside) -> None:
        """The stored CFD run back in its place, as it was before a run that did not finish."""
        for name in ("cfd.npz", "cfd.json", "cfd_key.json"):
            if (aside / name).is_file():
                paths.last_name(aside / name, self.folder / "cfd" / name)
        shutil.rmtree(aside, ignore_errors=True)
        (self.folder / "cfd" / CFD_ASIDE).unlink(missing_ok=True)

    def mend_cfd(self) -> bool:
        """The program ended in the middle of a CFD run that was to replace a stored one: the stored run is put back.
        True when it was. Nothing is done while the copy that makes the run is still at work."""
        from .flow import procs  # noqa: PLC0415
        note = procs.read(self.folder / "cfd" / CFD_ASIDE)
        if note is None or procs.same(note.get("pid"), note.get("born")):
            return False
        aside = (self.folder / str(note.get("aside") or "")).resolve()
        if (self.folder / "cfd" / "cfd_key.json").is_file() or not aside.is_relative_to((self.folder / "cfd" / "earlier").resolve()) or not (aside / "cfd.npz").is_file():
            (self.folder / "cfd" / CFD_ASIDE).unlink(missing_ok=True)      # that run did finish, or there is nothing to put back
            return False
        self._cfd_back(aside)
        return True

    # ---------- outputs every run leaves: the Google Earth map and the Word reports ----------

    def _kmz(self, fname: str, wf, height: float, turbines: list | None = None, log=print) -> str | None:
        """The wind field as a Google Earth file in the project folder; never stops a step."""
        try:
            from . import kmz, terrain  # noqa: PLC0415
            clim, site = self.climate(), self.site()
            scale = self.speed_scale(clim)["scale"]
            facts, lines = kmz.mast_facts(self.s["name"], site, clim, self.result("longterm") if not self.stale_reason("longterm") else None,
                                          height, wf.engine, wf.grid.res, wf.grid.source or "")
            credits = [terrain.TERRAIN_CREDIT] if "SRTM" in (wf.grid.source or "") else []      # the file travels alone: it names its sources
            if wf.engine == "atlas":
                from .flow import fields  # noqa: PLC0415
                credits.append(fields.GWA_CREDIT)
            if wf.engine == "cfd":
                from .flow import cfd  # noqa: PLC0415
                credits.append(cfd.CREDIT)
            if credits:
                facts.append(("Data sources", " ".join(credits)))
            rho = (clim.get("density") or {}).get("mean") or 1.225
            note = ""
            if turbines:
                lay_t = self.s["layout"]
                kind = "generic turbine of" if not self.turbine().library else "library turbine of"
                note = (f"Indicative layout, {kind} {(float(lay_t.get('rated_kw') or 0) if not self.turbine().library else self.turbine().rated_kw) / 1000:g} MW. "
                        "Screening estimate: positions and figures may change.")
            p = kmz.write(self.path(*fname.split("/")), wf.grid, wf.mean_ws, name=f"{self.s['name']}: wind map at {height:g} m",
                          height_m=height, mast={"lat": site["lat"], "lon": site["lon"],
                                                 "label": "Met mast" if self.measured(clim) else "Reference point (no mast)"},
                          sectors=None if clim.get("no_direction") else clim["sectors"], rose_lines=lines, rho=float(rho),
                          scale=scale, facts=facts, turbines=turbines, turbine_note=note)
            log(f"Google Earth file: {self.rel(p)}.")
            return self.rel(p)
        except Exception as e:  # noqa: BLE001  (the step's own results are complete without it)
            log(f"Google Earth file not written: {e}")
            return None

    def _mast_kmz(self, step: str, log=print) -> str | None:
        """Before there is a wind map: the mast, its wind and its energy rose as a Google Earth file, so that every
        step leaves one. Left alone once an up-to-date wind map has written its own; never stops a step."""
        try:
            from . import kmz  # noqa: PLC0415
            clim, site = self.climate(), self.site()
            if not self.measured(clim):
                return None                        # no mast to show; the wind map writes the site's file
            if site.get("lat") is None or site.get("lon") is None:
                log("Google Earth file not written: the mast's position is not known. Enter it under Site.")
                return None
            lt = self.result("longterm") if self.result("longterm") and not self.stale_reason("longterm") else None
            facts, lines = kmz.mast_facts(self.s["name"], site, clim, lt, 0.0, None, 0.0)
            p = kmz.write_mast(self.path("maps", "mast.kmz"), name=f"{self.s['name']}: met mast", facts=facts, rose_lines=lines,
                               mast={"lat": site["lat"], "lon": site["lon"], "label": "Met mast"},
                               sectors=None if clim.get("no_direction") else clim["sectors"],
                               rho=float((clim.get("density") or {}).get("mean") or 1.225),
                               scale=self.speed_scale(clim)["scale"] if lt else 1.0)
            log(f"Google Earth file (mast only, no wind map yet): {self.rel(p)}.")
            rel = self.rel(p)
        except Exception as e:  # noqa: BLE001
            log(f"Google Earth file not written: {e}")
            return None
        r = self.result(step)
        if r is not None:
            r["kmz"] = rel
            self.save()
        return rel

    @contextlib.contextmanager
    def reports_at_end(self, log=print):
        """While several steps run one after the other: the Word reports and their PDF copies are written once, after the
        last of them, and not again after each. They are written too when a step fails or the run is cancelled, for the
        steps that finished."""
        if self._reports_wait is not None:                 # already inside one
            yield
            return
        self._reports_wait = []
        try:
            yield
        finally:
            steps, self._reports_wait = self._reports_wait, None
            if steps:
                halt, self.halt = self.halt, None          # a cancelled run still leaves the reports of what it finished
                try:
                    self._reports(steps[-1], log, steps)
                finally:
                    self.halt = halt

    def _reports(self, step: str, log=print, steps: list | None = None) -> None:
        """Write the Word reports the results allow, and note them on the step's result (on each of steps, when several
        ran); never stops a step."""
        if self._reports_wait is not None:
            self._reports_wait.append(step)
            return
        if not self.reports_with_runs:             # "Create a report" writes them; those of an earlier run are no part of this one
            for r in self.s["results"].values():
                if isinstance(r, dict):
                    r.pop("reports", None)
                    r.pop("reports_skipped", None)
            self.save()
            return
        try:
            if self.result("data") and not self.measured():
                log("Word reports are not written for a site without a mast: they describe a measurement campaign. The "
                    "results are on the screen and in the step's files.")
                return
            from .reports import build  # noqa: PLC0415
            out = build.write_all(self, log=log)
        except RunCancelled:
            raise
        except Exception as e:  # noqa: BLE001
            log(f"Reports not written: {e}")
            return
        for s in dict.fromkeys(steps or [step]):
            r = self.result(s)
            if r is not None:
                r["reports"], r["reports_skipped"] = list(out["files"]), list(out["skipped"])
        self.save()

    # ---------- step 1: mast data ----------

    def run_data(self, log=print) -> dict:
        from . import intake  # noqa: PLC0415
        self._guard("data")
        if self.source() != "mast":
            return self._run_resource(log)
        folder = self.s["data"].get("folder")
        if not folder:
            raise ProjectError("Choose the folder that holds the mast's logger files.")
        src = self.resolve(folder)
        if not paths.reach(src).exists():
            raise ProjectError(f"The data folder was not found: {src}{paths.too_long(src)}")
        settings_path = None
        s = self.s["site"]
        vals = {}                       # only what replaces the logger's own values; the name travels separately
        if s.get("elevation_m") is not None:
            vals["elevation_m"] = float(s["elevation_m"])
        if s.get("lat") is not None and s.get("lon") is not None:
            vals.update(latitude=float(s["lat"]), longitude=float(s["lon"]))
        if vals:
            vals["source"] = "entered in the Bohemian Wind project"
            settings_path = self.path("runs", "site_settings.json")
            settings_path.write_text(json.dumps(vals, indent=1), encoding="utf-8")
        try:
            out = intake.run_checks(src, self.folder, site_name=self.s["name"] or None, settings_path=settings_path, log=log,
                                    channels=self.s["data"].get("channels") or None,
                                    clock=self.s["data"].get("clock_corrections") or None,
                                    work_height=_num(self.s["data"].get("work_height_m"), "Height to work from", 1, 300, True),
                                    exclusions=self.resolve(self.s["data"]["exclusions_file"]) if self.s["data"].get("exclusions_file") else None,
                                    other_heights=self.s["data"].get("other_heights") is not False)
        except intake.IntakeError as e:
            raise ProjectError(str(e)) from e
        if not out.get("climate"):
            raise ProjectError("The checks ran, but there were too few valid wind records to describe the wind. "
                               "Open the report in the run folder for the reasons.")
        for k in ("run_dir", "report", "excel", "climate"):
            if out.get(k):
                out[k] = self.rel(out[k])
        out["figures"] = [self.rel(f) for f in out.get("figures", [])]
        clim = self.climate_from(out["climate"])
        out["rose"] = [{"centre": x["centre"], "freq": x["freq"], "mean": x["mean"]} for x in clim["sectors"]]
        out["monthly"] = [{"month": k, "mean": v["mean"], "share": v["share"]} for k, v in sorted(clim["monthly"].items())]
        out["signature"] = intake.folder_signature(src)
        out["data_folder"] = str(src)
        out = self._store("data", out)
        self._mast_kmz("data", log)
        self._reports("data", log)
        return out

    def _run_resource(self, log=print) -> dict:
        """Step 1 for a site without a mast: the wind climate from the atlas or from a table (resource.py)."""
        from . import resource  # noqa: PLC0415
        d, s = self.s["data"], self.s["site"]
        kind = self.source()
        if kind not in ("atlas", "table"):
            raise ProjectError(f"The wind source must be 'mast', 'atlas' or 'table', not {kind!r}.")
        if s.get("lat") is None or s.get("lon") is None:
            raise ProjectError("A site without a mast needs a reference point: enter its latitude and longitude under Site.")
        lat, lon = _num(s["lat"], "Latitude", -90, 90), _num(s["lon"], "Longitude", -180, 180)
        site = {"name": self.s["name"], "lat": lat, "lon": lon, "elevation_m": s.get("elevation_m")}
        run_dir = self.path("runs", f"{datetime.now():%Y%m%d_%H%M%S}_{kind}", "x").parent
        try:
            if kind == "atlas":
                height = _num(d.get("atlas_height_m") if d.get("atlas_height_m") not in (None, "") else 100.0,
                              "Height of the atlas wind", 10, 300)
                rose, rose_file = str(d.get("rose") or "power"), None
                if rose not in ("power", "file", "none"):
                    raise ProjectError(f"The wind rose must be 'power', 'file' or 'none', not {rose!r}.")
                if rose == "file":
                    rose_file = self.resolve(d.get("rose_file"))
                    if rose_file is None or not rose_file.is_file():
                        raise ProjectError("Choose the NASA POWER daily file with wind speed and direction at 50 m, or "
                                           "switch the wind rose to 'Download' or 'None'.")
                elif rose == "power":
                    log(f"Downloading wind directions from NASA POWER for {lat:.4f}, {lon:.4f} ...")
                    rose_file = resource.fetch_rose(lat, lon, run_dir)
                clim = resource.atlas_climate(self.resolve(d.get("atlas_dir")), lat, lon, height, site, rose_file)
            else:
                clim = resource.table_climate(self.resolve(d.get("table_file")) or Path("."), site)
        except resource.ResourceError as e:
            raise ProjectError(str(e)) from e
        _climate.save(run_dir / "climate.json", clim)
        self.s["results"].pop("longterm", None)    # a correction made for a mast does not belong to this wind
        src = clim["source"]
        log(f"Wind climate from {src['name']}: {clim['mean_ws']:.2f} m/s at {clim['height_m']:g} m. Not measured: the later "
            "steps give the energy as a range.")
        for c in src.get("cautions") or []:
            log("  " + c)
        out = {"run_dir": self.rel(run_dir), "climate": self.rel(run_dir / "climate.json"), "figures": [], "findings": [],
               "source": src, "measured": False, "mean_ws": clim["mean_ws"], "height_m": clim["height_m"],
               "weibull_k": clim["weibull_k"], "shear": clim["shear"],
               "rose": [{"centre": x["centre"], "freq": x["freq"], "mean": x["mean"]} for x in clim["sectors"]],
               "monthly": [], "signature": None, "data_folder": ""}
        return self._store("data", out)

    def climate_from(self, rel: str) -> dict:
        return _climate.load(self.folder / rel)

    # ---------- step 2: long-term ----------

    def run_longterm(self, log=print) -> dict:
        from . import longterm  # noqa: PLC0415
        self._guard("longterm")
        clim = self.climate()
        if not self.measured(clim):
            raise ProjectError("There is nothing to correct: the wind of this project comes from "
                               f"{clim['source']['name'].split(',')[0]}, which is a long-term mean already. Go on to the wind "
                               "map.")
        cfg = self.s["longterm"]
        if cfg.get("source") == "file":
            monthly, daily = self.resolve(cfg.get("monthly_file")), self.resolve(cfg.get("daily_file"))
            if monthly is None or not monthly.is_file():
                raise ProjectError("Choose the NASA POWER monthly file (JSON, wind speed at 50 m), or switch to 'Download'.")
            files = {"monthly": str(monthly), "daily": str(daily) if daily else None}
            measured = self.resolve(cfg.get("measured_file")) if cfg.get("measured_file") else None
            if measured is not None and measured.is_file():     # NASA POWER's directions on the measured days
                files["measured"] = str(measured)
            log(f"Reference data from {monthly.name}.")
        else:
            site = self.site()
            log(f"Downloading the reference from NASA POWER for {site['lat']:.4f}, {site['lon']:.4f} ...")
            dd = clim.get("direction_days")      # the days measured: their reanalysis directions check the vane
            period = None
            if dd and dd.get("deg"):
                first = date.fromisoformat(dd["first"])
                period = (dd["first"], (first + timedelta(days=len(dd["deg"]) - 1)).isoformat())
            try:
                files = longterm.fetch_power(site["lat"], site["lon"], self.path("longterm", "x").parent, period=period)
            except longterm.ReferenceError_ as e:
                raise ProjectError(str(e)) from e
        carry = str(cfg.get("carry") or "first")
        if carry not in longterm.CARRY:
            raise ProjectError(f"Which reference is carried forward must be 'first', 'second' or 'best', not {carry!r}.")
        if carry == "second" and not cfg.get("second_file"):
            raise ProjectError("To carry the second reference forward, give its file; or set the first to be carried.")
        min_r2 = _num(cfg.get("min_r2") if cfg.get("min_r2") not in (None, "") else longterm.MIN_R2,
                      "Least monthly r squared for a reference to correct the mast", 0, 1)
        try:
            ref = longterm.read_power(files["monthly"], files.get("daily"))
            res = longterm.correct(clim, ref)
        except (ValueError, KeyError) as e:
            raise ProjectError(f"The long-term correction could not be made: {e}") from e
        res["reference_first"], res["reference_last"] = str(ref.index[0]), str(ref.index[-1])
        if cfg.get("second_file"):                 # a second view of the long term, set beside the first
            try:
                ref2, what = longterm.read_reference_file(self.resolve(cfg["second_file"]))
                if str(cfg.get("second_name") or "").strip():      # what the file is, in the reader's words: named first
                    what = f"{str(cfg['second_name']).strip().rstrip('.:')}: {what}"
                use, why = carry, ""
                if carry == "best":                # the reference that follows the mast more closely is carried
                    use, why = longterm.pick(res, longterm.correct(clim, ref2))
                if use == "second":                # the file's reference is the one carried; the download stands beside it
                    res = longterm.correct(clim, ref2)
                    res["credit"] = "Long-term index: " + what.split(": ")[0] + "."
                    res["reference_file"] = what
                    res["reference_first"], res["reference_last"] = str(ref2.index[0]), str(ref2.index[-1])
                    res["second"] = longterm.second_reference(clim, ref, res, longterm.POWER_CREDIT.split(": ", 1)[-1].rstrip(".")
                                                              + f", monthly values, {ref.index[0]} to {ref.index[-1]}")
                    res["carried"] = "second"
                else:
                    res["second"] = longterm.second_reference(clim, ref2, res, what)
                if why:
                    res["carried"], res["carried_why"] = use, why
            except (ValueError, KeyError) as e:
                raise ProjectError(f"The second long-term reference could not be used: {e}. Take the file out of the "
                                   "settings to run without it.") from e
        res = longterm.weak_reference(res, min_r2)   # after the second reference: the two are set side by side as they came
        res["measured_height_m"] = clim["height_m"]
        res["vane_check"] = longterm.vane_check(clim, files.get("measured"), self.vane_offset()[0])
        res["reference_air"] = longterm.reference_air(files["monthly"], *(res.get("lt_years") or (None, None)))
        if res["vane_check"] and res["vane_check"]["caution"]:
            res["cautions"].append(res["vane_check"]["caution"])
        # what the reference showed, kept whole whether it was applied or not (longterm/evidence.py)
        there, mast_m = self.path("longterm", "x").parent, self.site(need_position=False).get("elevation_m")
        own = (files.get("measured"), (res["reference_air"] or {}).get("elevation_m"))       # known for the NASA POWER cell only
        file_leads = res.get("carried") == "second"
        res["evidence"] = longterm.evidence.gather(res, clim, ref2 if file_leads else ref, *((None, None) if file_leads else own), mast_m)
        res["evidence_file"] = "longterm/" + longterm.evidence.write(there, res["evidence"])
        (there / longterm.evidence.FILE_OTHER).unlink(missing_ok=True)
        if res.get("second"):
            other = ref if file_leads else ref2
            res["evidence_other"] = longterm.evidence.gather(longterm.weak_reference(longterm.correct(clim, other), min_r2), clim, other,
                                                             *(own if file_leads else (None, None)), mast_m, beside=True)
            res["evidence_other_file"] = "longterm/" + longterm.evidence.write(there, res["evidence_other"], longterm.evidence.FILE_OTHER)
        self.path("longterm", "longterm.json").write_text(jsonout.dumps(res, indent=1), encoding="utf-8")
        if res.get("carried_why"):
            log(f"Carried forward: the {res['carried']} reference; {res['carried_why']}.")
        if res["applied"]:
            log(f"Long-term factor {res['factor']:.3f}: {res['measured']:.2f} m/s measured becomes {res['long_term']:.2f} m/s "
                f"at {clim['height_m']:g} m (monthly correlation r = {res['r']:.2f}, {res['months']} months).")
        else:
            log(f"Long-term factor {res['reference_factor']:.3f} not applied: the reference "
                + (f"does not follow the mast (monthly r {res['r']:.2f})" if res["against"] else
                   f"follows the mast too loosely (monthly r squared {res['r2']:.2f}, below {res['min_r2']:.2f})") + f"; {res['measured']:.2f} m/s at "
                f"{clim['height_m']:g} m stands for the long term.")
        if res.get("second"):
            s2 = res["second"]
            res["cautions"] += s2["cautions"]
            log(f"Second reference: factor {s2['factor']:.3f}, long-term mean {s2['long_term']:.2f} m/s "
                f"({s2['difference_pct']:+.1f} % from the first; monthly correlation r = {s2['r']:.2f}).")
        if res["vane_check"]:
            v = res["vane_check"]
            log(f"Vane north check: the direction at {v['height_m']:g} m runs {v['median_deg']:+.0f} degrees from the "
                f"reanalysis on {v['days']} days with {v['min_ws']:g} m/s or more.")
        for c in res["cautions"]:
            log("  " + c)
        for t in res["evidence"]["guidance"]:
            log("  To look at: " + t)
        res = self._store("longterm", res)
        if self.status("map") != "done":           # an up-to-date wind map has its own, fuller file
            self._mast_kmz("longterm", log)
        self._reports("longterm", log)
        return res

    # ---------- step 3: terrain and wind map ----------

    def area_sizes(self) -> tuple:
        """(half the width of the area in km, cell in m), when they and the roughness length are figures that a wind field can be made with;
        a ProjectError says which is not. Whatever makes a wind field from these settings asks here first."""
        m = self.s["map"]
        half, res_m = _num(m.get("half_km"), "Area half-width", 2, 30), _num(m.get("res_m"), "Grid cell size", 30, 500)
        _num(m.get("z0_m"), "Roughness length", 0.0002, 2.0)
        return half, res_m

    def run_map(self, log=print) -> dict:
        from . import maps, terrain  # noqa: PLC0415
        from .flow import fields  # noqa: PLC0415
        self._guard("map")
        m = self.s["map"]
        height = _num(m.get("height_m"), "Map height", 10, 300)
        half, res_m = self.area_sizes()
        cells = (2 * half * 1.25 * 1000.0 / res_m) ** 2
        if cells > MAX_CELLS:
            fit = int(np.ceil(2 * half * 1.25 * 1000.0 / np.sqrt(MAX_CELLS) / 10.0) * 10)
            raise ProjectError(f"{half:g} km each way in {res_m:g} m cells is {cells / 1e6:.1f} million cells, more than this "
                               f"computer should be asked to hold. Use cells of {fit} m or more, or map a smaller area.")
        clim = self.climate()
        grid = self.terrain_grid(log)
        wf = self.wind_field(height, log)
        scale = self.speed_scale(clim)
        f_note = scale["basis"]
        _, a_note = self.alpha(clim)
        short = {"linear": "own linear flow model", "linear_wide": "own linear flow model, wide terrain", "roughness": "own linear flow model with a roughness map", "several": "own linear flow model, several masts", "atlas": "Global Wind Atlas pattern scaled to the mast",
                 "cfd": "CFD (OpenFOAM, steady RANS)"}.get(wf.engine, wf.engine)
        sub = f"{self.s['name']}: {short}; {scale['short']}"
        dark = maps.wind_map(wf.grid, wf.mean_ws, self.path("maps", "wind_map.png"), height_m=height, theme="dark",
                             title=f"Mean wind speed at {height:g} m", subtitle=sub)
        light = maps.wind_map(wf.grid, wf.mean_ws, self.path("maps", "wind_map_print.png"), height_m=height, theme="light",
                              title=f"Mean wind speed at {height:g} m", subtitle=sub)
        credits = [terrain.TERRAIN_CREDIT] if "SRTM" in (wf.grid.source or "") else [f"Terrain: {wf.grid.source}."] if wf.grid.source else []
        if wf.engine == "atlas":
            credits.append(fields.GWA_CREDIT)
        if wf.engine == "roughness" and not m.get("landcover_file"):
            from .flow import roughness  # noqa: PLC0415
            credits.append(roughness.CREDIT)
        if wf.engine == "roughness" and not str(m.get("trees_file") or "").strip() and (self.folder / "terrain" / "trees.tif").is_file():
            from .flow import roughness  # noqa: PLC0415
            credits.append(roughness.TREES_CREDIT)
        if wf.engine == "cfd":
            from .flow import cfd  # noqa: PLC0415
            credits.append(cfd.CREDIT)
        out = {"height_m": height, "engine": wf.engine, "map": self.rel(dark), "map_print": self.rel(light),
               "mast_mean_ws": wf.mast_mean_ws, "min_ws": float(np.nanmin(wf.mean_ws)), "max_ws": float(np.nanmax(wf.mean_ws)),
               "p95_ws": float(np.nanpercentile(wf.mean_ws, 95)), "steep_share_pct": 100.0 * wf.steep_share,
               "area_km2": float(wf.grid.shape[0] * wf.grid.shape[1] * wf.grid.res ** 2 / 1e6), "cell_m": wf.grid.res,
               "elev_min": float(np.nanmin(wf.grid.elev)), "elev_max": float(np.nanmax(wf.grid.elev)),
               "mast_elev": float(wf.grid.sample(0.0, 0.0)),
               "notes": wf.notes + [n[0].upper() + n[1:] + "." for n in (f_note, a_note, self.vane_offset()[1]) if n]
               + ([scale["lean"]] if scale["lean"] else []),
               "credits": credits, "lt_factor": float((self.result("longterm") or {}).get("factor") or 1.0),
               "annual_mean_ws": scale["mean_ws"], "annual_mean_height_m": clim["height_m"],
               "climate_scale": scale["scale"], "warnings": self.warnings(clim) + list(wf.cautions)}
        checks, more = self.site_checks(wf.grid, clim)
        out.update(checks)
        out["warnings"] += more + ([self.complex_warning(checks["steep_share_mast_pct"], wf.engine)] if checks["complex_terrain"] else [])
        pc = checks["position_check"]
        if pc and not pc["caution"]:
            out["notes"].append(f"Mast position checked against its barometer: {pc['measured_hpa']:.0f} hPa measured, "
                                f"{pc['expected_hpa']:.0f} hPa from the reanalysis air at the ground of the coordinates entered "
                                f"(difference {pc['difference_hpa']:+.1f} hPa, within {pc['tolerance_hpa']:g}).")
        elif checks.get("position_check_note"):
            out["notes"].append(checks["position_check_note"])
        log(f"Wind map at {height:g} m: {out['min_ws']:.1f} to {out['max_ws']:.1f} m/s; {wf.mast_mean_ws:.2f} m/s at "
            f"{'the mast' if self.measured(clim) else 'the reference point (not measured)'}.")
        out["kmz"] = self._kmz("maps/wind_map.kmz", wf, height, log=log)
        try:                                       # the same map as a GIS raster, for QGIS (bohemian_wind.gridfile)
            from . import gridfile  # noqa: PLC0415
            out["raster"] = self.rel(gridfile.write(self.path("maps", f"wind_map_{height:g}m"), wf.grid, wf.mean_ws))
        except Exception as e:  # noqa: BLE001  (the picture and the KMZ stand without it)
            log(f"The wind map's GIS raster was not written: {e}")
        out = self._store("map", out)
        self._reports("map", log)                  # the project summary, and a report from summary tables, carry the map
        return out

    # ---------- step 4: constraints, layout, energy ----------

    def land_rules(self, wf, turbine, log=print, without: str | None = None, only: str | None = None) -> dict:
        """Where turbines may stand by the settings of this project, on the cells of the wind map: the search radius, the project area
        or the boundary, slope, height and wind, the site baseline or the zones, the restrictions of the register, and the homes.
        without: the same with one constraint taken out (a category, "feature:<id>", "restriction:<id>" or "domain:<number>"), to see
        what it costs. only: with no other constraint of the baseline and the register than this one, "" for none at all. Nothing is
        written to the project then."""
        from .environment import restrictions as restr  # noqa: PLC0415
        from .environment import constraints  # noqa: PLC0415
        L, grid = self.s["layout"], wf.grid
        R = L["rules"]
        rules = constraints.Rules(
            radius_km=min(_num(R.get("radius_km"), "Search radius", 1, 30), float(self.s["map"]["half_km"])),
            slope_max_pct=_num(R.get("slope_max_pct"), "Maximum slope", 1, 60),
            elevation_max_m=_num(R.get("elevation_max_m"), "Maximum elevation", 0, 6000, True),
            min_mean_ws=_num(R.get("min_mean_ws"), "Minimum wind speed", 0, 20, True),
            exclusion_buffer_m=_num(R.get("exclusion_buffer_m"), "Buffer round exclusion zones", 0, 5000),
            line_buffer_m=_num(R.get("line_buffer_m"), "Buffer along roads and lines", 0, 5000),
            receptor_setback_m=_num(R.get("receptor_setback_m"), "Setback from homes", 0, 5000))
        bl, layers = self.baseline(), None
        kind, _, name = str(without or only or "").partition(":")
        tried = without is not None or only is not None

        def named(i=None, r=None) -> bool:
            """Whether the constraint in question is this feature, or this entry of the register."""
            if r is not None:
                return r["id"] == name if kind in ("stated", "restriction") else kind == "domain" and r["domain"] == name
            return i.id == name if kind == "feature" else restr.DOMAIN_OF.get(i.category) == name if kind == "domain" else i.category == (without or only) if kind not in ("stated", "restriction") else False
        if bl is not None and tried:
            bl.items = [i for i in bl.items if named(i) == (without is None)]
        from . import confidential  # noqa: PLC0415
        book = self.restrictions(bl)
        veil = confidential.veil(self, bl, book) if not tried and confidential.is_veiled(self) else None
        dark: set = set() if veil is None else set(veil.of_record)
        if bl is not None:                      # the baseline takes the place of the zones, homes and boundary files
            from .environment import baseline  # noqa: PLC0415
            tip, rotor = turbine.hub_m + turbine.rotor_m / 2.0, turbine.rotor_m
            overrides = self.distances()
            exclusions = []
            boundary = [constraints.Feature("polygon", p, "project area") for p in bl.project_area]
            rules.boundary_label, rules.boundary_setback_m = "the project area", rotor / 2.0
            layers = baseline.siting_layers(bl if veil is None else veil.b, grid, tip, rotor, overrides)
            if not tried:
                self.s["results"]["baseline"] = baseline.summary(bl, overrides, tip, rotor)
            log(f"Site baseline {Path(L['baseline_file']).name}: {len(bl.items)} features in "
                f"{len(layers)} categories with a buffer or no-build area; the rotor kept {rotor / 2.0:g} m inside the project area.")
        else:
            exclusions, boundary = self.features("exclusions"), self.features("boundary")
        # what the register holds: every active restriction with a place that keeps turbines away, on top of every other rule
        held = [r for r in book if restr.kept_by_layout(r) and (not tried or named(r=r) == (without is None))]
        if held:
            size, (z, ground) = restr.Turbine(turbine.hub_m + turbine.rotor_m / 2.0, turbine.rotor_m, self.foundation_m()), restr.heights_of(grid)
            told = [r for r in held if r["id"] not in dark]
            layers = (layers or []) + restr.layers(told, grid, size, z, ground)
            said = [f"{r['value']:g} m from {r['name']}" if restr.is_plain(r) else f"{r['name']} ({restr.rule_text(r)})" for r in told[:5]]
            more, quiet = len(told) - len(said), len(held) - len(told)            # quiet: confidential, so the log does not name them
            log(f"{len(held)} restriction{'s' if len(held) != 1 else ''} of the register kept" + (": " if said else "") + "; ".join(said) + (f"; and {more} more" if more else "")
                + ((f"; {quiet} confidential, not named here" if said else ", not named here") if quiet else "") + ".")
        if veil is not None and veil.entries:   # kept like the others, under a name that gives no reason: this list goes into reports
            layers = (layers or []) + [veil.layer(grid, restr.Turbine(turbine.hub_m + turbine.rotor_m / 2.0, turbine.rotor_m, self.foundation_m()), self.distances())]
        outside: list = []
        receptors, origin = self.receptors(grid, outside)
        left = "" if bl is not None else constraints.no_homes(self.features("receptors"))
        if origin["fetched"] or origin["taken_out"] or origin["replaced"]:
            did = ([f"its points stand for {origin['replaced']:,} fetched buildings"] if origin["replaced"] else []) + (
                [f"it took {origin['taken_out']:,} buildings out"] if origin["taken_out"] else [])
            from .environment.buildings import counted  # noqa: PLC0415
            n = origin["inside"] + origin["outside"]
            log(f"Homes: {n:,}" + (f": {counted(origin)}" if counted(origin) else " from the open data" if origin["fetched"] == n else "") + ("; " + " and ".join(did) if did else "") + ".")
        if not constraints.homes_loaded({"receptor_origin": origin}):
            log(constraints.no_homes_words(origin))
        elif outside:
            log(f"{_homes(len(receptors), 'is', 'are')} on the wind map and {len(outside):,} beyond its edge.")
        sb = rules.receptor_setback_m           # a home just beyond the wind map still keeps turbines away from its edge
        at_edge = [r for r in outside if grid.x[0] - sb <= r["x"] <= grid.x[-1] + sb and grid.y[0] - sb <= r["y"] <= grid.y[-1] + sb]
        # a baseline's receptors are kept away by their own buffers; the setback rule is for the other homes
        setback_rows = [r for r in receptors + at_edge if r.get("source") != "baseline"]
        mask, rep = constraints.buildable(grid, rules, exclusions=exclusions, receptors=setback_rows,
                                          boundary=boundary, mean_ws=wf.mean_ws, layers=layers)
        seen = mask
        if veil is not None and veil.entries:   # what a picture shows: the areas and cells in place of the entries themselves
            seen, _ = constraints.buildable(grid, rules, exclusions=exclusions, receptors=[r for r in setback_rows if not confidential.is_dark(r)], boundary=boundary, mean_ws=wf.mean_ws, layers=layers[:-1])
            seen = seen & ~veil.shown(grid, veil.places(restr.Turbine(turbine.hub_m + turbine.rotor_m / 2.0, turbine.rotor_m, self.foundation_m()), self.distances(), (grid.lat0, grid.lon0), grid))
            rep["withheld"] = veil.said
        if bl is not None or book:
            from .environment import baseline_study  # noqa: PLC0415
            unknown = baseline_study.distances_not_known(bl, self.distances(), turbine.hub_m + turbine.rotor_m / 2.0, turbine.rotor_m, book)
            if unknown:                          # they stand beside the land left wherever it is shown
                rep["not_known"], rep["not_known_text"] = len(unknown), baseline_study.not_known_text(len(unknown))
        log(f"Buildable area: {rep['buildable_km2']:.1f} km2 after {len(rep['steps']) - 1} rules." + (f" {rep['not_known_text']}." if rep.get("not_known") else ""))
        return {"rules": rules, "baseline": bl, "left": left, "receptors": receptors, "origin": origin, "outside": outside, "setback_m": sb, "mask": mask, "report": rep,
                "exclusions": exclusions, "boundary": boundary, "restrictions": held, "seen": seen, "veil": veil}

    def restrictions(self, bl=None) -> list:
        """The entries of the restrictions register, each with the outline its features have in the baseline as it stands (register.py)."""
        from . import register  # noqa: PLC0415
        return register.records(self, bl)

    def stated_distances(self, bl=None) -> list:
        """The entries that are one plain distance for turbines from a named place, in the form of the first versions of the baseline page."""
        from .environment import restrictions as restr  # noqa: PLC0415
        return [restr.to_stated(r) for r in self.restrictions(bl) if restr.is_plain(r)]

    def foundation_m(self) -> float | None:
        """Half the width of a foundation, where the user has given it; None otherwise."""
        v = (self.s.get("study") or {}).get("foundation_m")
        return float(v) if v not in (None, "") else None

    def run_layout(self, log=print) -> dict:
        from . import confidential, maps  # noqa: PLC0415
        from .energy import EnergyError, assess, cost  # noqa: PLC0415
        from .energy.turbine import air_density  # noqa: PLC0415
        from .environment import constraints  # noqa: PLC0415
        self._guard("layout")
        L = self.s["layout"]
        turbine = self.turbine()
        n = int(_num(L.get("n_turbines"), "Number of turbines", 1, 150))
        clim = self.climate()
        site = self.site()
        wf = self.wind_field(turbine.hub_m, log)
        grid = wf.grid
        land = self.land_rules(wf, turbine, log)
        rules, bl, left, receptors, sb, mask, rep = (land[k] for k in ("rules", "baseline", "left", "receptors", "setback_m", "mask", "report"))
        exclusions, boundary, origin, held = (land[k] for k in ("exclusions", "boundary", "origin", "restrictions"))
        elev = site.get("elevation_m") if site.get("elevation_m") is not None else float(grid.sample(0.0, 0.0))
        d = clim.get("density") or {}
        rho, rho_src = air_density(elev, turbine.hub_m, d.get("mean"), d.get("sensor_height_m"),
                                   reference=(self.result("longterm") or {}).get("reference_air"))
        scale = self.speed_scale(clim)
        f_note = scale["basis"]
        alpha, a_note = self.alpha(clim)
        given = constraints.points_of(self.features("positions"), grid, prefix="T")
        fixed, beyond, twice, n_file = None, [], 0, len(given)
        if given:
            given, twice = _one_per_place(given)
            if twice:
                log(f"The positions file holds {n_file} points for {len(given)} turbines: {twice} {'stands' if twice == 1 else 'stand'} "
                    "there twice (WindPRO, for one, writes every turbine as a turbine and as its symbol). Each is counted once.")
            # The mast's data stand for the wind near it: positions beyond the search radius are not given its wind.
            reach = rules.radius_km * 1000.0
            for g in given:
                g["dist_km"] = float(np.hypot(g["x"], g["y"])) / 1000.0
            beyond = [g for g in given if g["dist_km"] * 1000.0 > reach + 1.0]
            within = [g for g in given if g["dist_km"] * 1000.0 <= reach + 1.0]
            if not within:
                raise ProjectError((f"None of the {len(given)} turbine positions given lies" if len(given) > 1 else "The turbine position given does not lie")
                                   + f" within {rules.radius_km:g} km of the mast (the nearest is "
                                   f"{min(g['dist_km'] for g in given):.1f} km away). The mast's data stand for the wind near it: set a larger "
                                   "search radius under the siting rules of this step and a wider wind map, or check the positions file.")
            out = [g["name"] for g in within if not grid.inside(g["x"], g["y"])]
            if out:
                raise ProjectError(f"{len(out)} of the {len(within)} turbine positions within {rules.radius_km:g} km of the mast "
                                   f"{'lies' if len(out) == 1 else 'lie'} outside the mapped area ({', '.join(out[:5])}"
                                   f"{' and others' if len(out) > 5 else ''}). Widen the wind map or correct the positions file.")
            given = within
            fixed = (np.array([g["x"] for g in given]), np.array([g["y"] for g in given]))
            n = len(given)
            log(f"Using the {n} turbine positions given in {self.s['layout']['positions_file']} that lie within {rules.radius_km:g} km of "
                "the mast: the layout is taken as it is."
                + (f" {len(beyond)} more {'lies' if len(beyond) == 1 else 'lie'} farther out ({max(g['dist_km'] for g in beyond):.1f} km "
                   f"at most) and {'is' if len(beyond) == 1 else 'are'} left out." if beyond else ""))
        def cancellable(m):                      # the energy calculation says where it is: each time, look for a stop
            self.check_cancelled()
            log(m)
        self.check_cancelled()
        from .energy import budget, record  # noqa: PLC0415
        design = record.design_of(self, any_layout=True) if L.get("electrical") == record.CALCULATED else None
        losses, electrical = record.counted(budget.losses_table(L.get("losses")), design)
        if L.get("electrical") == record.CALCULATED:
            log(f"Electrical loss: {electrical['pct']:.2f} %, worked out for this project's own cables ({electrical['cables_pct']:.2f} %) and its transformers and line ({electrical['grid_pct']:.2f} %)." if design else
                "Electrical loss: as the table assumes it. This project has no cables and line worked out yet: run From the layout to its cost, then this once more.")
        try:
            costs = self._costs(grid)
        except cost.CostError as e:
            raise ProjectError(str(e)) from e
        try:
            res = assess.design(wf, clim, mask, turbine, n, lt_factor=scale["scale"], alpha=alpha, rho_hub=rho, fixed_xy=fixed,
                                cross_d=_num(L.get("cross_d"), "Spacing across the wind", 1.5, 15),
                                along_d=_num(L.get("along_d"), "Spacing along the wind", 1.5, 20),
                                link_m=_num(L.get("link_m"), "Link distance", 0, 20000, True) or None,
                                wake=L.get("wake") or "niayifar", refine=bool(L.get("refine")), refine_seconds=45.0,
                                losses=losses, top_m=clim.get("height_m"),
                                profile_clean=not (clim.get("shear") or {}).get("warning"),
                                long_term=self.long_term_uncertainty(clim), costs=costs,
                                objective=str(L.get("objective") or "energy"), power_table=True, log=cancellable)
        except EnergyError as e:
            raise ProjectError(str(e)) from e
        self.check_cancelled()
        table, other_factor = res.pop("_power_table", None), res.pop("_other_loss_factor", None)
        res["electrical"] = electrical
        if not self.measured(clim):                # nobody measured this wind: a range, and no exceedance level
            from . import resource  # noqa: PLC0415
            u0 = res["uncertainty"]
            res["range"] = resource.energy_range(res["p50_gwh"], u0["energy_per_speed"], clim["source"]["speed_uncertainty_pct"])
            res["uncertainty"] = None
            res["measured"], res["wind_source"] = False, clim["source"]["name"]
            res["notes"] = [n for n in res.get("notes") or [] if not n.startswith("Long-term uncertainty")]
            for q in res["positions"]:
                q.pop("horizontal_unc_pct", None)
                q.pop("sigma_energy_pct", None)
        from .energy import exceedance  # noqa: PLC0415
        exceedance.hold_back(res)                  # complex terrain: no P75, no P90, no energy uncertainty in any file
        if res.get("cost"):
            c = res["cost"]
            log(f"Cost of energy {c['cost_of_energy_per_mwh']:.1f} {c['currency']} per MWh ({c['link_m'] / 1000:.1f} km of cables "
                "and roads): a first figure for comparing layouts, not a financial model.")
        res["notes"] = res["notes"] + [n[0].upper() + n[1:] + "." for n in (f_note, a_note, self.vane_offset()[1]) if n] + (
            [scale["lean"]] if scale["lean"] else []) + [f"Air density at hub height {rho:.3f} kg/m3 ({rho_src})."]
        res["annual_mean_ws"], res["annual_mean_height_m"], res["climate_scale"] = scale["mean_ws"], clim["height_m"], scale["scale"]
        checks, more = self.site_checks(grid, clim)
        res["position_check"] = checks["position_check"]
        res["warnings"] = self.warnings(clim) + list(wf.cautions) + more + list(res.pop("cautions", []))
        need = rules.radius_km + sb / 1000.0    # the setback rule looks this far from the mast
        edge = self.buildings_edge_m(grid, [-need * 1000.0, need * 1000.0], [-need * 1000.0, need * 1000.0])
        if edge is not None and edge < -1.0:
            res["warnings"].append(
                f"The buildings from open data were fetched for {float(self.result('buildings')['half_km']):g} km round the mast, "
                f"and the siting rules now reach {need:.1f} km: homes beyond the fetched area are missing from the setback "
                "rule. Get the buildings again, then place the turbines again.")
        res["given_layout"] = bool(given)
        res["beyond_radius"] = [{"name": g["name"], "lat": g["lat"], "lon": g["lon"], "dist_mast_km": round(g["dist_km"], 2)} for g in beyond]
        if beyond:
            with open(self.path("layout", "beyond_radius.csv"), "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["id", "latitude", "longitude", "distance_from_mast_km", "why_left_out"])
                for g in sorted(beyond, key=lambda g: g["dist_km"]):
                    w.writerow([g["name"], f"{g['lat']:.6f}", f"{g['lon']:.6f}", f"{g['dist_km']:.2f}",
                                f"more than {rules.radius_km:g} km from the mast"])
            far = sorted(beyond, key=lambda g: g["dist_km"])
            res["warnings"].append(
                f"{len(beyond)} of the {len(beyond) + len(given)} turbine positions given {'lies' if len(beyond) == 1 else 'lie'} more than "
                f"{rules.radius_km:g} km from the mast ("
                + (f"{far[0]['dist_km']:.1f} km" if len(far) == 1 else f"{far[0]['dist_km']:.1f} to {far[-1]['dist_km']:.1f} km")
                + f") and {'is' if len(beyond) == 1 else 'are'} left out of this estimate: "
                f"{', '.join(g['name'] for g in far[:12])}{' and others' if len(far) > 12 else ''}. The mast's data do not stand for "
                "the wind there; a mast nearer to them would. They are listed in layout/beyond_radius.csv.")
        else:
            (self.folder / "layout" / "beyond_radius.csv").unlink(missing_ok=True)
        if twice:
            res["notes"].append(f"The positions file holds {n_file} points for {len(given) + len(beyond)} turbines; the {twice} that "
                                "stood twice in it were counted once.")
        if given:
            names = [g["name"] for g in given]
            if len(set(names)) == len(names):
                for q, name in zip(res["positions"], names):
                    q["id"] = name
            r_, c_ = grid.index(fixed[0], fixed[1])
            off = [q["id"] for q, ok in zip(res["positions"], mask[r_, c_]) if not ok]
            res["notes"].insert(0, f"The {len(given)} turbine positions were given, not designed: number of turbines, "
                                   "spacing rules and fine-tuning were not applied."
                                   + (f" Only those within {rules.radius_km:g} km of the mast were taken." if beyond else ""))
            if off:
                res["warnings"].append(f"{len(off)} of the {len(given)} given positions {'is' if len(off) == 1 else 'are'} outside the buildable area "
                                       f"of your constraints: {', '.join(off[:12])}{' and others' if len(off) > 12 else ''}.")
            res["outside_buildable"] = off
        res["constraints"] = rep
        res["rules"] = {k: getattr(rules, k) for k in ("radius_km", "slope_max_pct", "elevation_max_m", "min_mean_ws",
                                                       "exclusion_buffer_m", "line_buffer_m", "receptor_setback_m")}
        res["receptors_in_area"] = len(receptors)
        if left:
            res["warnings"].append(left)
        if held:                                   # a given layout is taken as it is: said first where it does not keep a restriction
            from .environment import baseline_study  # noqa: PLC0415
            from .environment import restrictions as restr  # noqa: PLC0415
            told = held if land["veil"] is None else [r for r in held if r["id"] not in land["veil"].of_record]
            plain, more = [restr.to_stated(r) for r in told if restr.is_plain(r)], [r for r in told if not restr.is_plain(r)]
            if plain:
                res["stated"] = baseline_study.check_stated(plain, res["positions"], grid.to_xy)
            if more:
                size = restr.Turbine(turbine.hub_m + turbine.rotor_m / 2.0, turbine.rotor_m, self.foundation_m())
                res["restrictions"] = restr.check(more, res["positions"], grid, size)
                res["warnings"][:0] = [restr.not_kept_text(r, q, "this layout") for r, q in zip(more, res["restrictions"]) if q["state"] == "not kept"]
            if plain:
                res["warnings"][:0] = baseline_study.not_kept(plain, res["stated"])
            if len(told) < len(held):
                size = restr.Turbine(turbine.hub_m + turbine.rotor_m / 2.0, turbine.rotor_m, self.foundation_m())
                quiet = [r for r in held if r["id"] in land["veil"].of_record]
                res["warnings"][:0] = land["veil"].not_kept(restr.check(quiet, res["positions"], grid, size))
        res["receptor_origin"] = origin
        constraints.say_no_homes(res)
        if bl is not None:
            bs = self.s["results"]["baseline"]
            if land["veil"] is not None and land["veil"].entries:
                from .environment import baseline  # noqa: PLC0415
                bs = baseline.summary(land["veil"].b, self.distances(), turbine.hub_m + turbine.rotor_m / 2.0, turbine.rotor_m)
            res["baseline"] = {"file": L["baseline_file"], "features": bs["features"], "receptors": bs["receptors"],
                               "categories": bs["categories"], "boundary_setback_m": rules.boundary_setback_m,
                               "warnings": bs["warnings"]}
        res["estimate_note"] = notices.estimate_note(res)
        from .terrain import utm  # noqa: PLC0415
        for p in res["positions"]:
            u = utm(p["lat"], p["lon"])
            p.update(utm_zone=f"{u['zone']}{u['hemisphere']}", easting=round(u["easting"], 1), northing=round(u["northing"], 1),
                     tip_height_m=turbine.tip_height, tip_amsl_m=round(p["ground_elev_m"] + turbine.tip_height, 1))
        with open(self.path("layout", "turbines.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["id", "latitude", "longitude", "utm_zone", "easting_m", "northing_m", "ground_elevation_m",
                        "hub_height_m", "tip_height_m", "tip_elevation_amsl_m", "free_wind_speed_ms", "gross_mwh",
                        "wake_loss_pct", "net_p50_mwh", "capacity_factor", "distance_from_mast_km",
                        "height_above_mast_ground_m", "horizontal_uncertainty_pct_of_wind", "uncertainty_pct_of_energy",
                        "steep_ground_within_3_5km_pct", "complex_terrain"])
            for p in res["positions"]:
                w.writerow([p["id"], f"{p['lat']:.6f}", f"{p['lon']:.6f}", p["utm_zone"], p["easting"], p["northing"],
                            f"{p['ground_elev_m']:.1f}", turbine.hub_m, p["tip_height_m"], p["tip_amsl_m"],
                            f"{p['free_ws']:.2f}", f"{p['gross_mwh']:.0f}", f"{p['wake_loss_pct']:.2f}",
                            f"{p['p50_mwh']:.0f}", f"{p['capacity_factor']:.3f}", f"{p['dist_mast_km']:.2f}", f"{p['dz_m']:.0f}",
                            p.get("horizontal_unc_pct", ""), p.get("sigma_energy_pct", ""),
                            "" if p.get("steep_share_pct") is None else p["steep_share_pct"], "yes" if p.get("complex_terrain") else "no"])
        np.savez_compressed(self.path("layout", "buildable.npz"), mask=mask, **({} if land["seen"] is mask else {"seen": land["seen"]}))
        title = f"Layout: {res['n_placed']} x {turbine.name.replace('Generic ', '')}"
        sub = (f"{self.s['name']}: {res['capacity_mw']:.1f} MW, P50 {res['p50_gwh']:.0f} GWh a year "
               f"(screening estimate); bright area is buildable" + (f". {rep['withheld'].split('. ')[0]}" if rep.get("withheld") else ""))
        kw = dict(height_m=turbine.hub_m, title=title, subtitle=sub, turbines=res["positions"], receptors=[r for r in receptors if not confidential.is_dark(r)],
                  mask=land["seen"], exclusions=exclusions, boundary=boundary)
        res["confidential"] = confidential.mark(self)
        res["map"] = self.rel(maps.wind_map(grid, wf.mean_ws, self.path("layout", "layout_map.png"), theme="dark", **kw))
        res["map_print"] = self.rel(maps.wind_map(grid, wf.mean_ws, self.path("layout", "layout_map_print.png"), theme="light", **kw))
        res["csv"] = "layout/turbines.csv"
        res["hourly"] = self._hourly(table, other_factor, res, clim, turbine, alpha, scale["scale"], log)
        res["kmz"] = self._kmz("layout/layout.kmz", wf, turbine.hub_m, turbines=res["positions"], log=log)
        self.path("layout", "layout.json").write_text(jsonout.dumps(res, indent=1), encoding="utf-8")
        u = res["uncertainty"]
        head = (f"{res['n_placed']} turbines, {res['capacity_mw']:.1f} MW: gross {res['gross_gwh']:.0f} GWh, wake loss "
                f"{res['wake_loss_pct']:.1f} %, other losses {res['other_loss_pct']:.1f} %, ")
        if u is None:
            g = res["range"]
            log(head + f"about {res['p50_gwh']:.0f} GWh a year (range {g['low_gwh']:.0f} to {g['high_gwh']:.0f} GWh; no wind "
                       "was measured, so no exceedance levels are given).")
        elif u.get("withheld"):
            log(head + f"P50 {res['p50_gwh']:.0f} GWh a year (capacity factor {100 * res['capacity_factor']:.1f} %); no P75 and "
                       f"no P90: {u['instead']}.")
        else:
            log(head + f"P50 {res['p50_gwh']:.0f} GWh a year (capacity factor {100 * res['capacity_factor']:.1f} %), "
                       f"P90 over 10 years {u['p90_10_year']:.0f} GWh.")
        res = self._store("layout", res)
        self._reports("layout", log)
        return res

    def _hourly(self, table, other, res: dict, clim: dict, turbine, alpha: float, scale: float, log=print) -> dict:
        """The farm's output hour by hour (energy.hourly), written beside the turbine table; never stops the step."""
        from .energy import EnergyError, hourly  # noqa: PLC0415
        for old in (*hourly.FILES, hourly.TABLE):  # a file from an earlier layout must not stand beside this one
            (self.folder / "layout" / old).unlink(missing_ok=True)
        if table is None:
            return {"error": "No output table was made for this layout."}
        if not self.measured(clim):
            return {"error": "The hour-by-hour output is built from measured records: it is not written for a site without a mast."}
        data = self.result("data") or {}
        try:
            if not data.get("run_dir"):
                raise EnergyError("Mast data left no run folder: check the mast data again.")
            how = {"climate_height_m": float(clim["height_m"]), "hub_m": float(turbine.hub_m), "alpha": float(alpha), "scale": float(scale), "vane_offset_deg": float(self.vane_offset()[0]),
                   "other": float(other), "capacity_mw": float(res["capacity_mw"]), "p50_gwh": float(res["p50_gwh"]), "library": turbine.library}
            np.savez_compressed(self.path("layout", hourly.TABLE), **table, how=json.dumps({**how, "run_dir": data["run_dir"]}))
            out = self._write_hours(table, data["run_dir"], how, log)
        except EnergyError as e:
            log(f"Hourly output not written: {e}")
            return {"error": str(e)}
        except Exception as e:  # noqa: BLE001  (the annual energy stands without it)
            log(f"Hourly output not written: {e}")
            return {"error": f"The hourly output could not be made: {e}"}
        for c in out["cautions"]:
            res["warnings"].append("Hourly output: " + c)
        return out

    def _write_hours(self, table: dict, run_dir: str, how: dict, log=print) -> dict:
        from .energy import hourly  # noqa: PLC0415
        fill = self._made_months if self.s["layout"].get("fill_months") else None
        out = hourly.write(self.path("layout", "x").parent, self.folder / run_dir, table, **how, site_name=self.s.get("name") or "", log=log, fill=fill)
        for k in ("typical_csv", "measured_csv", "readme"):
            if out.get(k):
                out[k] = f"layout/{out[k]}"
        return out

    def _made_months(self, h, gone: list) -> tuple:
        """The calendar months that were not measured, from the long-term reference this project already has: hour by hour where its file
        has the hours, else from its monthly means (energy.months). Nothing is downloaded."""
        from . import longterm  # noqa: PLC0415
        from .energy import months  # noqa: PLC0415
        from .longterm import references  # noqa: PLC0415
        cfg, why = self.s["longterm"], ""
        second = self.resolve(cfg.get("second_file"))
        if second is not None and second.is_file():
            try:
                site = self.site()
                r = references.read(second, near=(site["lat"], site["lon"]))
                if r.step_h <= 1.0:
                    made, said, facts = months.from_hours(h, r.table, gone)
                    return made, {m: f"{r.name}, {t}" for m, t in said.items()}, {**facts, "reference": r.name}
                why = f"{r.name} has no hours"
            except (ValueError, ProjectError) as e:              # months.CannotFill is one of them
                why = str(e).rstrip(".")
        own = [self.resolve(cfg.get("monthly_file")) if cfg.get("source") == "file" else None, self.folder / "longterm" / "power_monthly.json"]
        f = next((x for x in own if x is not None and x.is_file()), None)
        ref = longterm.read_power(f) if f is not None else longterm.read_reference_file(second)[0] if second is not None and second.is_file() else None
        if ref is None:
            raise months.CannotFill("this project has no long-term reference yet. Run Long-term reference first.")
        made, said, facts = months.from_months(h, ref, gone)
        name = longterm.POWER_CREDIT.split(": ", 1)[-1].rstrip(".") if f is not None else second.name
        return made, {m: f"{t} (ratio of the reference's monthly means)" for m, t in said.items()}, {**facts, "reference": name, **({"why_no_hours": why} if why else {})}

    def fill_hours(self, on: bool, log=print) -> dict:
        """Have the calendar months that the mast did not measure filled from the long-term reference, or take the filled hours out again.
        The turbines, the wakes and the yearly energy stay as they are; only the hourly files are written again."""
        from .energy import EnergyError, hourly  # noqa: PLC0415
        lay = self.result("layout")
        if not lay:
            raise ProjectError("There is no layout yet: run Layout and energy first.")
        if self.stale_reason("layout"):
            raise ProjectError(f"The layout is out of date ({self.stale_reason('layout')}). Run Layout and energy first.")
        f = self.folder / "layout" / hourly.TABLE
        if not f.is_file():
            raise ProjectError("This layout was made by an earlier version, which did not keep what the hours are made from. Run Layout and energy once more, then fill the month.")
        L = self.s["layout"]
        was = L.get("fill_months")
        try:
            with np.load(f) as z:
                table, how = {k: z[k] for k in z.files if k != "how"}, json.loads(str(z["how"]))
            run_dir = how.pop("run_dir")
            L["fill_months"] = "reference" if on else ""
            out = self._write_hours(table, run_dir, how, log)
            refused = out.get("cannot_fill") if on else None
            if refused:                                # as it was, and the reason in words
                L["fill_months"] = was
                self._write_hours(table, run_dir, how, log)
                raise ProjectError(f"The hours could not be filled: {refused}")
        except (EnergyError, OSError, ValueError, KeyError) as e:
            L["fill_months"] = was
            raise ProjectError(f"The hourly files could not be written again: {e}") from e
        lay["hourly"] = out
        lay["warnings"] = [w for w in lay.get("warnings") or [] if not str(w).startswith("Hourly output: ")] + ["Hourly output: " + c for c in out["cautions"]]
        place = self.folder / "layout" / "layout.json"
        if place.is_file():                        # the same record beside the files
            place.write_text(jsonout.dumps({**json.loads(place.read_text(encoding="utf-8")), "hourly": out, "warnings": lay["warnings"]}, indent=1), encoding="utf-8")
        self.save()
        return out

    # ---------- step 5: noise and shadow flicker ----------

    def run_environment(self, log=print) -> dict:
        from . import confidential, maps  # noqa: PLC0415
        from .environment import flicker, noise  # noqa: PLC0415
        self._guard("environment")
        lay = self.result("layout")
        if not lay:
            raise ProjectError("Place the turbines first.")
        E = self.s["environment"]
        lw = _num(E.get("sound_power_dba"), "Sound power level", 85, 120)
        limit = _num(E.get("noise_limit_dba"), "Noise limit", 20, 80)
        h_lim = _num(E.get("flicker_hours_limit"), "Flicker limit, hours a year", 0, 500)
        m_lim = _num(E.get("flicker_minutes_limit"), "Flicker limit, minutes a day", 0, 600)
        year = int(_num(E.get("year"), "Year", 1950, 2099))
        t = lay["turbine"]
        hub, rotor = float(t["hub_m"]), float(t["rotor_m"])
        grid = self.grid()                      # the whole terrain: it reaches a quarter farther out than the wind map,
        outside: list = []                      # and noise and flicker need its heights only, so homes out there count too
        turbines = lay["positions"]
        receptors, origin = self.receptors(grid, outside, turbines)
        if not receptors and outside:
            raise ProjectError(f"{'The only home lies' if len(outside) == 1 else f'All {len(outside):,} homes lie'} outside "
                               "the terrain of the wind map, so there is nothing to assess. Draw the wind map over a wider "
                               "area and place the turbines again, or check the positions in the homes file.")
        if not receptors:
            raise NoHomes("There are no homes in the project yet, so there is nothing to screen. Get the buildings from open data, or under "
                          "'Land and constraints' choose a file with one point per home (GeoJSON, KML, CSV or a shapefile) or a site baseline "
                          "with its receptors. Then place the turbines again: a layout made without homes kept no distance from them.")
        log(f"Noise at {len(receptors)} homes from {len(turbines)} turbines ...")
        gpg = bool(E.get("terrain_corrections"))
        nz = noise.at_receptors(grid, turbines, receptors, hub, lw, limit=limit, terrain_corrections_on=gpg, rotor_m=rotor)
        if gpg:
            nz["terrain"] = {"homes_concave": sum(1 for q in nz["receptors"] if q.get("concave_paths")),
                             "homes_tip_hidden": sum(1 for q in nz["receptors"] if q.get("hidden_tips")),
                             "homes_raised": sum(1 for q in nz["receptors"] if q.get("terrain_correction_db", 0) > 0),
                             "homes_lowered": sum(1 for q in nz["receptors"] if q.get("terrain_correction_db", 0) < 0)}
            log(f"  Terrain corrections of the IOA Good Practice Guide: {nz['terrain']['homes_concave']} homes "
                f"with a path across concave ground, {nz['terrain']['homes_tip_hidden']} with a blade tip hidden by the ground.")
        log(f"  Highest level {nz['highest_dba']:.1f} dB(A); {nz['over_limit']} homes over {limit:g} dB(A); the nearest "
            f"home is {nz['nearest_home_m']:.0f} m from a turbine.")
        log(f"Shadow flicker for {year}, every minute of daylight ...")
        expected, budget_h = self.flicker_expected(turbines, t), _num(E.get("flicker_budget_hours"), "Flicker budget, hours a year", 0, 500, True)
        tf = bool(E.get("terrain_flicker"))
        fl = flicker.at_receptors(grid, turbines, receptors, hub, rotor, year, step_min=1, limit_hours_year=h_lim,
                                  limit_min_day=m_lim, expected=expected, budget_hours=budget_h, terrain_hides=tf)
        log(f"  {fl['with_any_flicker']} homes with any flicker; {fl['over_limit']} over a limit "
            f"(worst case: {fl['highest_hours']:.0f} hours a year).")
        if tf:
            ft = fl["terrain"]
            log(f"  Terrain: the hills hide the sun for some of the minutes at {ft['homes_with_minutes_hidden']} homes; "
                f"{fl['over_limit']} homes over a limit against {ft['over_limit_without_terrain']} without terrain.")
        if fl.get("expected"):
            log(f"  Expected case: {fl['expected']['highest_hours']:.0f} hours a year at the most affected home"
                + ("" if fl["expected"]["sunshine_entered"] else " (no sunshine share entered: the sun is taken to shine all day)") + ".")
        if fl.get("budget"):
            b = fl["budget"]
            log(f"  Budget of {b['hours']:g} expected hours a year: {b['homes_over']} homes over it; stopping the turbines as far "
                f"as needed costs {b['shutdown_loss_pct']:.2f} % of the energy.")
        told = {r["name"]: {"called": r["called"], "what": r["category"], "where": r["where"]} for r in receptors if r.get("where")}
        for q in (*nz["receptors"], *fl["receptors"]):      # a home of a baseline is told by what it is and where: its ID says neither
            q.update(told.get(q["name"], {}))
        dark = {r["name"] for r in receptors if confidential.is_dark(r)}
        words = lambda q: [q.get("called") or q.get("what", ""), q.get("where", "")] if told else []      # noqa: E731
        if E.get("noise_modes"):
            from .environment import modes  # noqa: PLC0415
            try:
                table = modes.read_modes(E["noise_modes"], lw)
            except modes.ModesError as e:
                raise ProjectError(str(e)) from e
            nz["quiet_modes"] = modes.strategy(noise.propagation(grid, turbines, receptors, hub, terrain_corrections_on=gpg,
                                                                 rotor_m=rotor), limit, table,
                                               energy=[q.get("p50_mwh", 1.0) for q in turbines])
            nz["quiet_modes"]["by_turbine"] = {q.get("id", str(i + 1)): m for i, (q, m) in enumerate(zip(turbines, nz["quiet_modes"]["modes"]))
                                               if m != "full"}
            qm = nz["quiet_modes"]
            log(f"  Quiet modes: {qm['turbines_in_quiet_mode']} turbines run quieter, costing {qm['energy_loss_pct']:.2f} % of the "
                f"energy; " + ("every home is then within the limit." if qm["within_limit"]
                               else f"{qm['homes_over_after']} homes stay over the limit even so."))
        if dark:                                # confidential places: worked out like every other, and kept out of the tables, maps and reports
            for d in (nz, fl):
                d["withheld"] = [q for q in d["receptors"] if q["name"] in dark]
                d["receptors"] = [q for q in d["receptors"] if q["name"] not in dark]
            nz["withheld_text"] = f"{len(dark)} confidential place{'s are' if len(dark) != 1 else ' is'} counted in every figure and not shown in the tables and maps."
            outside = [r for r in outside if not confidential.is_dark(r)]
        levels = noise.on_grid(grid, turbines, hub, lw, terrain_corrections_on=gpg, rotor_m=rotor)
        sub_n = (f"{self.s['name']}: sound power {lw:g} dB(A) per turbine; screening after ISO 9613-2"
                 + ("; IOA terrain corrections" if gpg else ""))
        sub_f = (f"{self.s['name']}: astronomical worst case for {year}" + (", hills taken into account" if tf else "")
                 + f"; limits {h_lim:g} h a year, {m_lim:g} min a day")
        out = {"noise": nz, "flicker": fl, "hub_m": hub, "rotor_m": rotor, "confidential": confidential.mark(self), "receptor_origin": origin}
        for theme, tag in (("dark", ""), ("light", "_print")):
            out[f"noise_map{tag}"] = self.rel(maps.noise_map(grid, levels, turbines, nz["receptors"], self.path("environment", f"noise_map{tag}.png"),
                                                             limit=limit, theme=theme, subtitle=sub_n, word=maps.receptor_word(receptors)))
            out[f"flicker_map{tag}"] = self.rel(maps.flicker_map(grid, turbines, fl["receptors"], self.path("environment", f"flicker_map{tag}.png"),
                                                                 rotor_m=rotor, theme=theme, subtitle=sub_f, word=maps.receptor_word(receptors)))
        with open(self.path("environment", "noise_at_homes.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["home", "latitude", "longitude", "level_dba", "level_plus_uncertainty_dba", "limit_dba", "over_limit",
                        "nearest_turbine", "distance_m", "level_dba_2_decimals", "borderline"]
                       + (["terrain_correction_db", "paths_across_concave_ground", "blade_tips_hidden"] if gpg else []) + (["what_it_is", "where"] if told else []))
            for r in nz["receptors"]:
                w.writerow([r["name"], r["lat"], r["lon"], r["level_dba"], r["level_plus_uncertainty_dba"], limit,
                            "yes" if r["over_limit"] else "no", r["nearest_turbine"], r["distance_m"],
                            r.get("level_dba_precise", ""), "yes" if r.get("borderline") else "no"]
                           + ([r["terrain_correction_db"], r["concave_paths"], r["hidden_tips"]] if gpg else []) + words(r))
        with open(self.path("environment", "flicker_at_homes.csv"), "w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(["home", "latitude", "longitude", "hours_per_year_worst_case", "max_minutes_per_day", "days_with_flicker",
                        "over_limit", "turbines", "nearest_turbine_m", "hours_per_year_expected", "over_budget"]
                       + (["hours_per_year_without_terrain", "over_limit_without_terrain"] if tf else []) + (["what_it_is", "where"] if told else []))
            for r in fl["receptors"]:
                w.writerow([r["name"], r["lat"], r["lon"], r["hours_per_year"], r["max_minutes_per_day"], r["days_with_flicker"],
                            "yes" if r["over_limit"] else "no", " ".join(r["turbines"]), r["nearest_turbine_m"],
                            r.get("expected_hours_per_year", ""), {True: "yes", False: "no"}.get(r.get("over_budget"), "")]
                           + ([r["hours_per_year_without_terrain"], "yes" if r["over_limit_without_terrain"] else "no"] if tf else []) + words(r))
        out["noise_csv"], out["flicker_csv"] = "environment/noise_at_homes.csv", "environment/flicker_at_homes.csv"
        tx, ty = np.array([q["x"] for q in turbines], dtype=float), np.array([q["y"] for q in turbines], dtype=float)
        reach = self.reach_m(lw + (noise.CONCAVE_DB if gpg else 0.0), limit, len(turbines), rotor)
        out["reach_m"] = round(reach, 0)
        cautions = []
        if outside:                             # supplied, but beyond the terrain: said, listed and weighed
            for r in outside:
                r["nearest_turbine_m"] = float(np.hypot(tx - r["x"], ty - r["y"]).min())
            outside.sort(key=lambda r: r["nearest_turbine_m"])
            with open(self.path("environment", "homes_not_assessed.csv"), "w", newline="", encoding="utf-8") as fh:
                w = csv.writer(fh)
                w.writerow(["home", "latitude", "longitude", "nearest_turbine_m", "within_reach_of_noise_or_flicker", "why_not_assessed"])
                for r in outside:
                    w.writerow([r["name"], r["lat"], r["lon"], f"{r['nearest_turbine_m']:.0f}",
                                "yes" if r["nearest_turbine_m"] <= reach else "no", "outside the terrain of the wind map"])
            near, nearest = sum(r["nearest_turbine_m"] <= reach for r in outside), outside[0]["nearest_turbine_m"]
            out["not_assessed"] = {"n": len(outside), "of": len(outside) + len(receptors), "nearest_turbine_m": round(nearest, 0),
                                   "within_reach": near, "csv": "environment/homes_not_assessed.csv"}
            log(f"  {len(outside):,} of the {len(outside) + len(receptors):,} homes lie outside the terrain of the wind map and "
                f"were not assessed; the nearest is {nearest / 1000:.1f} km from a turbine.")
            if near:
                cautions.append(
                    f"{_homes(near, 'was', 'were')} not assessed, though within {reach / 1000:.1f} km of a turbine and so near "
                    "enough for noise over the level used or for shadow flicker: the terrain of the wind map ends before "
                    f"{'it' if near == 1 else 'them'}. Draw the wind map over a wider area, then run Layout and energy, then Noise and shadow flicker, again.")
        else:                                   # the list of an earlier run no longer holds
            (self.folder / "environment" / "homes_not_assessed.csv").unlink(missing_ok=True)
        from .environment.constraints import no_homes  # noqa: PLC0415
        left = "" if self.baseline() is not None else no_homes(self.features("receptors"))
        if left:
            cautions.append(left)
        edge = self.buildings_edge_m(grid, tx, ty)
        if edge is not None and edge < reach:   # the fetched buildings stop short of where the turbines can be heard or seen
            cautions.append(
                f"The buildings from open data were fetched for {float(self.result('buildings')['half_km']):g} km round the mast. "
                + (f"A turbine stands {edge / 1000:.1f} km from the edge of that area" if edge >= 0 else "A turbine stands outside that area")
                + f", and noise over the level used or shadow flicker can reach {reach / 1000:.1f} km from a turbine: homes "
                "beyond the edge are not in the data. Get the buildings again (the area follows the settings as they are "
                "now), then run Layout and energy, then Noise and shadow flicker, again.")
        out["cautions"] = cautions
        for c in cautions:
            log(f"  Caution: {c}")
        if len(receptors) > LISTED_HOMES:       # a survey of thousands of buildings: the project keeps the most affected
            nz["receptors"], fl["receptors"] = nz["receptors"][:LISTED_HOMES], fl["receptors"][:LISTED_HOMES]
            nz["receptors_listed"] = fl["receptors_listed"] = LISTED_HOMES
            log(f"  The project keeps the {LISTED_HOMES} most affected of the {len(receptors):,} homes; every home is in "
                "noise_at_homes.csv and flicker_at_homes.csv.")
        file = out if not dark else {**out, "noise": {k: v for k, v in nz.items() if k != "withheld"}, "flicker": {k: v for k, v in fl.items() if k != "withheld"}}
        self.path("environment", "environment.json").write_text(jsonout.dumps(file, indent=1), encoding="utf-8")
        out = self._store("environment", out)
        self._reports("environment", log)
        if self.s.get("demo") or self.s.get("demo_site"):
            from . import layouts  # noqa: PLC0415
            try:
                if layouts.demo_alternatives(self):
                    log(f"  Demo: the layout is kept as '{layouts.DEMO_BASE}', with a copy '{layouts.DEMO_TRY}' in which three turbines "
                        "are moved. Under 'Alternative layouts' in Layout and energy, use its positions, run Layout and energy, then Noise and shadow flicker, keep it and compare.")
            except Exception:  # noqa: BLE001  (a convenience of the demo: it never stops the step)
                pass
        return out

    # ---------- step 6: permitting pack ----------

    def run_pack(self, log=print) -> dict:
        from .permitting import pack  # noqa: PLC0415
        self._guard("pack")
        if not self.result("layout"):
            raise ProjectError("Place the turbines first: the pack is built round the layout.")
        if not self.measured():
            raise ProjectError("The permitting evidence is built on a measured wind. This project has no mast: measure first, or "
                               "use the screens and files of the wind map, the layout and the screening as an indication.")
        out = pack.build(self, log=log)
        return self._store("pack", out)

    def run_buildings(self, log=print) -> dict:
        """Fetches the buildings round the site from open data, for the siting rules of step 4 and the screening of
        step 5 (environment.buildings). Not one of the six steps: the layout is run again afterwards."""
        from . import maps  # noqa: PLC0415
        from .environment import buildings  # noqa: PLC0415
        site = self.site()
        m_lon, m_lat = self._metres(site["lat"])
        half = self.buildings_half_km()
        try:
            out = buildings.fetch(site["lat"], site["lon"], half, self.path("constraints", buildings.FILE).parent, log=log)
            rows = buildings.load(self.path("constraints", buildings.FILE))
        except buildings.BuildingsError as e:
            raise ProjectError(str(e)) from e
        out["file"] = f"constraints/{buildings.FILE}"
        out["centre"] = {"lat": site["lat"], "lon": site["lon"]}
        for r in rows:
            r["x"], r["y"] = (r["lon"] - site["lon"]) * m_lon, (r["lat"] - site["lat"]) * m_lat
        sub = (f"{self.s['name']}: {out['n_osm']:,} in OpenStreetMap, {out['n_added_from_microsoft']:,} more in Microsoft's "
               f"footprints, within {out['half_km']:g} km")
        out["map"] = self.rel(maps.buildings_map(rows, self.path("constraints", "buildings_map.png"), half_km=out["half_km"],
                                                 subtitle=sub))
        self.s["layout"]["buildings_file"] = out["file"]
        out["at"] = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
        self.s["results"]["buildings"] = out
        self.save()
        return out

    def run_desk(self, log=print) -> dict:
        """The desk baseline from open data (baselines.start_desk): what OpenStreetMap holds round the project area, asked for now.
        Not one of the six steps: the layout is run again afterwards."""
        from . import baselines  # noqa: PLC0415
        from . import demo  # noqa: PLC0415
        out = baselines.start_desk(self, demo.map_answer() if self.s.get("demo") else None, log=log)      # an invented site has an invented map
        out["at"] = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
        self.s["results"]["desk"] = out
        self.save()
        return out

    def _stoppable(self, step: str, log) -> dict:
        """A run that the application may stop (halt is set) can end at every line of its log and inside its long loops (stopping.check).
        What it had written is put back then, and the last completed result stands."""
        def say(m):
            self.check_cancelled()
            log(m)

        def plain(m):                                       # a part that looks for a stop by itself (the CFD run): its lines are signs of life too
            self.sign_of_life()
            log(m)
        say.plain = plain

        def look() -> bool:                                 # every place that looks for a stop also says that the run is still at work
            self.sign_of_life()
            return bool(self.halt())
        with stopping.heed(look):
            try:
                out = getattr(self, self.RUNNERS[step])(log=say)
                self.check_cancelled()                      # asked for in the very end, or lost on the way: a stop is a stop
                return out
            except RunCancelled:
                raise
            except Exception as e:                          # stopped somewhere in the middle, whatever that part made of it
                if self.halt():
                    raise RunCancelled(CANCELLED) from e
                raise

    @staticmethod
    def _metres(lat: float) -> tuple:
        from .terrain import metres_per_degree  # noqa: PLC0415
        return metres_per_degree(lat)

    RUNNERS = {"data": "run_data", "longterm": "run_longterm", "map": "run_map", "layout": "run_layout",
               "environment": "run_environment", "pack": "run_pack", "buildings": "run_buildings", "desk": "run_desk"}

    def run(self, step: str, log=print) -> dict:
        if step not in self.RUNNERS:
            raise ProjectError(f"Unknown step '{step}'.")
        from . import earlier  # noqa: PLC0415
        def alive(m):                                       # a run nobody can stop: each line of its log is its sign of life
            self.sign_of_life()
            log(m)
        try:
            self.settle_before_a_run(log)
            if step == "layout" and str(self.s["layout"].get("turbine") or "").endswith("]"):
                from .turbines import library  # noqa: PLC0415
                library.keep_in(self.folder, self.s["layout"]["turbine"])      # the project carries its turbine: it runs on another computer too
            with earlier.keeping(self, step, log) as kept, self.whole_or_nothing(step, kept):     # the completed result it has is not destroyed, and the run leaves its whole result or nothing
                out = self._stoppable(step, log) if self.halt else getattr(self, self.RUNNERS[step])(log=alive)
            if not self.settle():
                log(self.held_words())
            return out
        except OSError as e:
            # Windows reports a file whose path is too long as missing: say what the trouble really is
            name = getattr(e, "filename", None)
            if name and paths.too_long(name):
                raise ProjectError(f"Windows could not reach {name}{paths.too_long(name)}.") from e
            if isinstance(e, PermissionError) and name:
                raise ProjectError(f"{paths.shown(name)} could not be written: another program has it open, Excel or Word for one. Close it there and run this again. "
                                   "The last completed result and its files are as they were.") from e
            raise


def describe() -> dict:
    """Fixed texts and choices the interface shows."""
    from .energy import wakes  # noqa: PLC0415
    from .energy.turbine import PRESETS  # noqa: PLC0415
    from . import models, trial  # noqa: PLC0415
    from .economics import terms  # noqa: PLC0415
    from .turbines import library  # noqa: PLC0415
    return {"version": __version__, "trial": trial.commit(), "disclaimer": DISCLAIMER, "notice": APP_NOTICE, "estimate_note": ESTIMATE_NOTE,
            "steps": [{"key": k, "name": STEP_NAMES[k]} for k in STEPS],
            "turbines": [{"key": k, **v.as_dict()} for k, v in PRESETS.items()] + library.choices(), "reference_turbines": library.references(),
            "wake_models": [{"key": k, "name": v} for k, v in wakes.names().items()],
            "engines": [{"key": k, "name": v} for k, v in {**ENGINE_NAMES, **models.words("flow")}.items()],
            "terms": terms.describe(),
            "cfd": {"available": cfd_available(), "resolutions": [{"key": k, "cell_m": v} for k, v in _cfd_resolutions().items()]}}


def cfd_available() -> bool:
    from .flow import cfd  # noqa: PLC0415
    return cfd.available()


def _cfd_resolutions() -> dict:
    from .flow import cfd  # noqa: PLC0415
    return dict(cfd.RESOLUTIONS)
