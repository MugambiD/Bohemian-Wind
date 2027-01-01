"""
Earlier results: a calculation that is run again does not destroy the result it had.

Before the long-term correction, the wind map, the layout or the noise and shadow flicker screening runs again, its
completed result and its files are copied to

    earlier/STEP/YYYYMMDD-HHMMSS/        named by when that result was made
        about.json       the step, when it ran, what it said in one line, the settings it ran with and the versions used
        result.json      the whole result
        files/           the files of the step as they were

If the new run says exactly what the earlier one said, with the same settings, the copy is taken away again: nothing
was lost. A run that stops or fails leaves the earlier result in place, and the copy goes unless its files were
written over. The mast analysis needs none of this, because every run of it has a folder of its own in runs/, and
the CFD run keeps its earlier fields in cfd/earlier/.

Nothing in the program reads these folders to calculate: they are for people. Any of them can be deleted by hand.

    bohemian-wind earlier FOLDER [--json]
"""
from __future__ import annotations

import contextlib
import copy
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from . import jsonout, paths

FOLDER = "earlier"
WRITES = {"longterm": "longterm", "map": "maps", "layout": "layout", "environment": "environment"}      # the folder each step writes
SAME = ("at", "made_with", "based_on", "settings_used", "reports", "reports_skipped", "seconds")          # may differ between two runs that say the same (a changed setting shows in "inputs")


def line(step: str, r: dict) -> str:
    """What a result said, in one line."""
    if step == "longterm":
        return f"Long-term mean {r['long_term']:.2f} m/s at {r['height_m']:.0f} m, factor {r['factor']:.3f}" if r.get("long_term") else ""
    if step == "map":
        return f"{r['min_ws']:.1f} to {r['max_ws']:.1f} m/s at {r['height_m']:.0f} m"
    if step == "layout":
        return f"{r['n_placed']} turbines, {r['capacity_mw']:.1f} MW, P50 {r['p50_gwh']:.0f} GWh a year" if r.get("measured", True) is not False \
            else f"{r['n_placed']} turbines, {r['capacity_mw']:.1f} MW, about {r['p50_gwh']:.0f} GWh a year (no wind measured)"
    if step == "environment":
        return f"Homes over a limit: {r['noise']['over_limit']:,} noise, {r['flicker']['over_limit']:,} flicker, of {r['noise']['n_receptors']:,}"
    return ""


def _says(r: dict) -> str:
    return json.dumps({k: v for k, v in r.items() if k not in SAME}, sort_keys=True, default=str)


def _marks(folder: Path) -> dict:
    return {str(f.relative_to(folder)): (f.stat().st_size, f.stat().st_mtime_ns) for f in folder.rglob("*") if f.is_file()} if folder.is_dir() else {}


def _set_aside(project, step: str) -> Path | None:
    r = project.result(step)
    if step not in WRITES or not r or not r.get("at"):
        return None
    place = project.folder / FOLDER / step / re.sub(r"[^0-9]", "", str(r["at"]))[:14]
    place = place.with_name(f"{place.name[:8]}-{place.name[8:]}")
    if place.exists():
        return None                                     # already kept: it is never written over
    from . import __version__  # noqa: PLC0415
    from .project import FEEDS  # noqa: PLC0415
    tmp = place.with_name(place.name + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    here = project.folder / WRITES[step]
    if here.is_dir():
        shutil.copytree(here, tmp / "files")
    try:
        said = line(step, r)
    except (KeyError, TypeError, ValueError):           # a result of an earlier version may lack a field
        said = ""
    used = r.get("settings_used") or (FEEDS[step](project.s) if r.get("inputs") == project.inputs(step) else None)
    about = {"step": step, "ran_at": r["at"], "said": said, "kept_at": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "kept_by_version": __version__,
             "settings": used if used is not None else "not known: the result is from a version that did not keep them, and they have changed since",
             "inputs_mark": r.get("inputs"), "based_on": r.get("based_on"),
             "note": "An earlier result, kept because the calculation was run again. No calculation reads it."}
    (tmp / "result.json").write_text(jsonout.dumps(r, indent=1, default=str), encoding="utf-8")
    (tmp / "about.json").write_text(jsonout.dumps(about, indent=1, default=str), encoding="utf-8")
    paths.last_name(tmp, place)
    return place


def _drop(place: Path) -> None:
    shutil.rmtree(place, ignore_errors=True)
    for up in (place.parent, place.parent.parent):      # no empty folders left behind
        with contextlib.suppress(OSError):
            up.rmdir()


@contextlib.contextmanager
def keeping(project, step: str, log=print):
    """Around a run of a step: its completed result is set aside first and kept if the run replaced it. Gives the folder of
    that copy, or None when this run made none."""
    try:
        place = _set_aside(project, step)
    except OSError as e:                                # a full disk: the user hears it before anything is replaced
        from .project import ProjectError  # noqa: PLC0415
        raise ProjectError(f"The result this calculation has could not be set aside, so it was not run again: {e}. "
                           "Free some space or close the program that has the file open, then run it again.") from e
    if place is None:
        yield None
        return
    was, before = copy.deepcopy(project.result(step)), _marks(project.folder / WRITES[step])
    try:
        yield place
    except BaseException:
        if _marks(project.folder / WRITES[step]) == before:
            _drop(place)
        raise
    now = project.result(step)
    if now is None or now.get("at") == was.get("at") or (_says(now) == _says(was)):
        _drop(place)
    else:
        log(f"The earlier result ({was['at']}) is kept in {project.rel(place)}.")


def listing(project) -> list:
    """The earlier results of a project, the newest first, from their about.json only."""
    out = []
    for f in (project.folder / FOLDER).glob("*/*/about.json"):
        try:
            a = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if f.parent.name.endswith(".part") or a.get("step") not in WRITES:
            continue
        files = f.parent / "files"
        pic = next((files / n for n in ("wind_map_print.png", "layout_map_print.png", "noise_map_print.png") if (files / n).is_file()), None)
        out.append({"step": a["step"], "ran_at": a.get("ran_at"), "said": a.get("said") or "", "folder": project.rel(f.parent),
                    "picture": project.rel(pic) if pic else None})
    return sorted(out, key=lambda x: str(x["ran_at"]), reverse=True)


def main(argv, say=print) -> int:
    from . import APP_NOTICE  # noqa: PLC0415
    from .project import STEP_NAMES, Project, ProjectError  # noqa: PLC0415
    folder = next((a for a in argv if not a.startswith("-")), None)
    if not folder:
        say("Usage: bohemian-wind earlier FOLDER [--json]")
        return 2
    try:
        rows = listing(Project.open(folder))
    except ProjectError as e:
        say(str(e))
        return 2
    if "--json" in argv:
        say(json.dumps({"earlier": rows, "notice": APP_NOTICE}, indent=1, ensure_ascii=False))
        return 0
    if not rows:
        say("No earlier results: no calculation has been run again with a different outcome.")
    for r in rows:
        say(f"  {r['ran_at']}  {STEP_NAMES[r['step']]}: {r['said']}\n      {r['folder']}")
    say("\n" + APP_NOTICE)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
