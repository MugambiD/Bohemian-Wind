"""Alternative layouts of one project, kept side by side and compared.

    bohemian-wind layout save FOLDER NAME               keep the layout the project holds now under a name
    bohemian-wind layout list FOLDER                    the layouts kept
    bohemian-wind layout duplicate FOLDER NAME NEW      a copy of a kept layout's positions, to change
    bohemian-wind layout move FOLDER NAME T07 --east 300 --north -150     move a turbine of that copy, in metres
    bohemian-wind layout use FOLDER NAME                make those positions the layout step 4 takes as given
    bohemian-wind layout compare FOLDER A B             set two kept layouts against each other

A kept layout is two files in the project's layouts/ folder: NAME.geojson, the turbine positions (one point per
turbine; any GIS program opens and edits it), and NAME.json, what steps 4 and 5 gave for them and what they rested
on. The way to try a change: save the layout as A, duplicate it as B, move turbines of B (here or in a GIS program),
use B, run steps 4 and 5, save as B, compare A and B.

A comparison gives the change in turbines, capacity, gross energy, wake loss, other losses, net energy, cost of
energy and homes affected, as amounts and as percentages; which turbines moved and how far; and what each turbine
yields in the two. It warns when the two layouts did not rest on the same wind, turbine, wake model or losses,
because a difference between them is then not the difference the positions make.

Scenarios (the scenario manager of the Decide workspace). A kept layout is a scenario: it records the scenario it was
made from (its parent) and what was changed (turbines removed or moved). Keeping it also sets aside a copy of the
completed run itself: the step 4 and 5 results, their settings and their files, in layouts/.runs/NAME/. Restoring a
scenario puts that run back as the project's current result, without running anything again, and keeps the layout
that was there first (if it was not kept already). A scenario can be renamed; its files keep their first name.

A scenario carries the files it rests on: homes, zones, boundary, site baseline, and positions of your own. Each content is
kept once, in layouts/.files/. Where such a file was replaced or taken away since, a restore brings it back, and what stood
in its place goes to constraints/earlier/.

    bohemian-wind layout new FOLDER BASE NEW --remove T07 --move T02:300:-150     a new scenario from a kept one
    bohemian-wind layout add FOLDER NAME FILE            positions from a file (GeoJSON, KML, CSV) as a draft to use and run
    bohemian-wind layout restore FOLDER NAME             make a kept scenario the project's current result again
    bohemian-wind layout rename FOLDER NAME NEW
    bohemian-wind layout delete FOLDER NAME --yes        take a kept scenario or a draft out of the project; without --yes it only says what would go
    bohemian-wind layout scenarios FOLDER                every scenario side by side

[COMPLIANCE] Developer estimates. A comparison ranks alternatives; it is not an energy yield assessment.
"""
from __future__ import annotations

import contextlib
import csv
import hashlib
import json
import re
import shutil
from datetime import datetime
from pathlib import Path

import numpy as np

from . import APP_NOTICE, __version__, paths, trial
from .energy import record as energy_record

FOLDER = "layouts"
MOVED_M = 1.0              # a turbine counts as moved beyond this
RUNS = ".runs"             # layouts/.runs/NAME/: the completed run a scenario was kept with, to restore it
REGISTRY = "scenarios.json"
KEPT_FILES = ".files"      # layouts/.files/: the files that the kept scenarios rest on, each content once, named by its SHA-256
SETTING_FILES = ("boundary_file", "exclusions_file", "receptors_file", "buildings_file", "baseline_file", "positions_file")
RUN_PARTS = ("layout", "environment", "reports", "provenance.json")


class LayoutError(ValueError):
    pass


def _slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "-", str(name).strip()).strip("-")
    if not s:
        raise LayoutError("Give the layout a name of letters and digits.")
    return s[:60]


def _registry(project) -> dict:
    f = project.folder / FOLDER / REGISTRY
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else {}
    except ValueError:
        return {}


def _write_registry(project, reg: dict) -> None:
    project.path(FOLDER, REGISTRY).write_text(json.dumps(reg, indent=1), encoding="utf-8")


def _key(project, name: str) -> str:
    """The file name a scenario is kept under. A renamed scenario keeps its first file name."""
    name = str(name).strip()
    for key, r in _registry(project).items():
        if r.get("name") == name:
            return key
    return _slug(name)


def _path(project, name: str, ext: str) -> Path:
    return project.path(FOLDER, f"{_key(project, name)}.{ext}")


def _geojson(positions: list) -> dict:
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "properties": {"name": q["id"]}, "geometry": {"type": "Point", "coordinates": [q["lon"], q["lat"]]}}
        for q in positions]}


def save(project, name: str) -> dict:
    """Keep the project's present layout, with the screening when it belongs to this layout, as a scenario: its
    parent and changes come from the registry (set when it was made from another), and the completed run is set
    aside so that it can be restored."""
    lay = project.result("layout")
    if not lay or project.status("layout") != "done":
        raise LayoutError("There is no up-to-date layout to keep: run Layout and energy first.")
    env = project.result("environment") if project.status("environment") == "done" else None
    key = _key(project, name)
    reg = _registry(project)
    used = str(project.s["layout"].get("positions_file") or "")
    made_from = next((k for k in reg if used == f"{FOLDER}/{k}.geojson"), None)   # the positions it ran on were a scenario's draft
    rec = dict(reg.get(key) or reg.get(made_from) or {})
    kept = {"name": str(name).strip(), "saved": f"{datetime.now():%Y-%m-%d %H:%M:%S}", "program_version": __version__,
            "parent": rec.get("parent"), "changes": rec.get("changes") or [],
            "figures": {k: lay.get(k) for k in ("n_placed", "capacity_mw", "gross_gwh", "wake_loss_pct", "other_loss_pct", "p50_gwh",
                                                 "capacity_factor")},
            "energy": energy_record.of(lay),
            "cost": ({k: lay["cost"][k] for k in ("cost_of_energy_per_mwh", "currency", "link_m")} if lay.get("cost") else None),
            "p90_10_year_gwh": (lay.get("uncertainty") or {}).get("p90_10_year"),    # None where it is held back
            "exceedance_withheld": (lay.get("uncertainty") or {}).get("withheld"),
            "basis": {"layout_ran_at": lay.get("at"), "wind": lay.get("based_on"), "turbine": lay.get("turbine"),
                      "wake_model": lay.get("wake_model"), "losses": lay.get("losses"), "engine": lay.get("engine"),
                      "mast_mean_ws": lay.get("mast_mean_ws"), "given": bool(project.s["layout"].get("positions_file"))},
            "positions": [{k: q.get(k) for k in ("id", "lat", "lon", "x", "y", "free_ws", "gross_mwh", "wake_loss_pct", "p50_mwh")}
                          for q in lay["positions"]],
            "screening": None}
    if env:
        nz, fl = env["noise"], env["flicker"]
        kept["screening"] = {
            "noise_limit_dba": nz.get("limit_dba"), "noise_homes_over": nz.get("over_limit"), "noise_highest_dba": nz.get("highest_dba"),
            "flicker_homes_over": fl.get("over_limit"), "flicker_worst_case_hours": fl.get("highest_hours"),
            "flicker_expected_hours": (fl.get("expected") or {}).get("highest_hours"),
            "flicker_budget_loss_pct": (fl.get("budget") or {}).get("shutdown_loss_pct"),
            "quiet_modes_loss_pct": (nz.get("quiet_modes") or {}).get("energy_loss_pct"),
            "homes_with_any_flicker": fl.get("with_any_flicker"), "homes_assessed": nz.get("n_receptors")}
    kept["restorable"] = _set_aside_run(project, key, env is not None)
    (project.folder / FOLDER).mkdir(parents=True, exist_ok=True)
    project.path(FOLDER, f"{key}.json").write_text(json.dumps(kept, indent=1), encoding="utf-8")
    gj = project.path(FOLDER, f"{key}.geojson")
    if not (used == f"{FOLDER}/{key}.geojson" and gj.is_file()):       # the positions a run used are never rewritten under it
        gj.write_text(json.dumps(_geojson(lay["positions"]), indent=1), encoding="utf-8")
    reg = _registry(project)
    reg[key] = {"name": kept["name"], "parent": kept["parent"], "changes": kept["changes"], "kept": True}
    if made_from and made_from != key and not reg.get(made_from, {}).get("kept"):
        reg[made_from] = dict(reg.get(made_from) or {}, absorbed_into=key)  # the draft became this scenario: no longer a draft
    _write_registry(project, reg)
    _sweep(project)
    return kept


def _set_aside_run(project, key: str, with_screening: bool) -> bool:
    """Copy the completed run of steps 4 (and 5) aside: results, settings and files. Returns whether it worked."""
    dest = project.folder / FOLDER / RUNS / key
    shutil.rmtree(dest, ignore_errors=True)
    try:
        dest.mkdir(parents=True)
        for part in RUN_PARTS:
            src = project.folder / part
            if part == "environment" and not with_screening:
                continue
            if src.is_dir():
                shutil.copytree(src, dest / part)
            elif src.is_file():
                shutil.copy2(src, dest / part)
        state = {"settings": {k: project.s.get(k) for k in ("layout", "environment")},
                 "results": {k: project.result(k) for k in (("layout", "environment") if with_screening else ("layout",))},
                 "upstream": {k: (project.result(k) or {}).get("at") for k in ("data", "longterm", "map", "buildings")},
                 "files": _keep_files(project), "buildings": project.result("buildings")}
        (dest / "run.json").write_text(json.dumps(state, indent=1), encoding="utf-8")
        return True
    except OSError:
        shutil.rmtree(dest, ignore_errors=True)
        return False


def _keep_files(project) -> list:
    """A copy of each file of the project that its layout rests on, whatever becomes of the file later: [{"key" of the setting, "path" in the
    project, "mark" of its content, "copy"}]. A content that is kept already is not kept twice. A file outside the project stays where it is."""
    from .project import _file_mark  # noqa: PLC0415
    out, store = [], project.folder / FOLDER / KEPT_FILES
    for key in SETTING_FILES:
        rel = str(project.s["layout"].get(key) or "")
        f = project.folder / rel
        if not rel or rel.startswith(f"{FOLDER}/") or not f.is_file() or project.folder.resolve() not in f.resolve().parents:      # the positions of a scenario stand beside it
            continue
        name = hashlib.sha256(f.read_bytes()).hexdigest()[:32] + f.suffix.lower()
        if not (store / name).is_file():
            store.mkdir(parents=True, exist_ok=True)
            part = store / f"{name}.part"
            shutil.copyfile(f, part)
            paths.put_in_place(part, store / name)
        out.append({"key": key, "path": project.rel(f), "mark": _file_mark(f), "copy": name})
    return out


def _states(project) -> list:
    """What was set aside with every kept run."""
    out = []
    for f in (project.folder / FOLDER / RUNS).glob("*/run.json"):
        try:
            out.append(json.loads(f.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def _sweep(project) -> None:
    """Copies of files that no kept scenario rests on any more go. Where a run cannot be read, nothing goes: it may need them."""
    store, runs = project.folder / FOLDER / KEPT_FILES, project.folder / FOLDER / RUNS
    if not store.is_dir():
        return
    states = _states(project)
    if len(states) < sum(1 for _ in runs.glob("*/run.json")):
        return
    used = {x.get("copy") for s in states for x in s.get("files") or []}
    for f in store.iterdir():
        if f.name not in used:
            with contextlib.suppress(OSError):                      # held open by another program: it goes with the next one
                f.unlink()


def _files_then(project, state: dict) -> list:
    """The files that a kept run rests on and that are not in the project any more as they were then: each with its copy and what stands there now."""
    from .project import _file_mark  # noqa: PLC0415
    out = []
    for x in state.get("files") or []:
        copy, here = project.folder / FOLDER / KEPT_FILES / Path(str(x["copy"])).name, project.folder / str(x["path"])
        if project.folder.resolve() not in here.resolve().parents:                  # a project of somebody else's writes nowhere but in its folder
            continue
        if copy.is_file() and _file_mark(here) != x["mark"]:
            out.append({"key": x["key"], "path": x["path"], "copy": copy, "here": here, "gone": not here.is_file()})
    return out


def _bring_files(project, state: dict) -> list:
    """Puts the files of a kept run back in their places. What stands there now goes to constraints/earlier first. All of them or none: a
    file that another program holds leaves everything as it was. [{"what", "file", "earlier"}]."""
    done = []
    for x in _files_then(project, state):
        here, earlier = x["here"], None
        try:
            if not x["gone"]:
                earlier = project.path("constraints", "earlier", f"{here.stem}, until {datetime.now():%Y-%m-%d %H%M%S}{here.suffix}")
                shutil.copy2(here, earlier)
            here.parent.mkdir(parents=True, exist_ok=True)
            part = here.with_name(f"{here.name}.part")
            shutil.copyfile(x["copy"], part)
            paths.put_in_place(part, here)
        except OSError as e:
            for here_, earlier_ in done:
                with contextlib.suppress(OSError):
                    shutil.copyfile(earlier_, here_) if earlier_ else here_.unlink()
            raise LayoutError(f"{here.name} is in use by another program ({e.strerror or e}). Nothing was restored. Close it and restore the scenario again.") from e
        done.append((here, earlier))
    return done


def kept(project, name: str) -> dict:
    f = _path(project, name, "json")
    if not f.is_file():
        have = ", ".join(x["name"] for x in listing(project)) or "none yet"
        raise LayoutError(f"No layout is kept under the name '{name}' (kept: {have}).")
    return json.loads(f.read_text(encoding="utf-8"))


def layout_of(project, name: str) -> dict:
    """A kept scenario in the shape of a layout that has run: its places, its size, its energy, its turbine."""
    k = kept(project, name)
    basis = k.get("basis") or {}
    return {**k["figures"], "positions": k["positions"], "turbine": basis["turbine"] if isinstance(basis.get("turbine"), dict) else {}, "losses": basis.get("losses"), "at": basis.get("layout_ran_at")}


def listing(project) -> list:
    out = []
    for f in sorted((project.folder / FOLDER).glob("*.json")) if (project.folder / FOLDER).is_dir() else []:
        try:
            k = json.loads(f.read_text(encoding="utf-8"))
            out.append({"name": k["name"], "saved": k["saved"], "turbines": k["figures"]["n_placed"], "p50_gwh": k["figures"]["p50_gwh"],
                        "screened": k["screening"] is not None, "parent": k.get("parent"), "key": f.stem,
                        "restorable": bool(k.get("restorable")) and (project.folder / FOLDER / RUNS / f.stem / "run.json").is_file()})
        except (ValueError, KeyError):
            continue
    return out


def sets(project) -> list:
    """Every set of positions in layouts/: those kept with results and the copies still being changed."""
    folder = project.folder / FOLDER
    names = {x["key"]: x["name"] for x in listing(project)}
    reg = _registry(project)
    used = str(project.s["layout"].get("positions_file") or "")
    out = []
    for f in sorted(folder.glob("*.geojson")) if folder.is_dir() else []:
        try:
            ids = [str(ft["properties"].get("name")) for ft in json.loads(f.read_text(encoding="utf-8"))["features"]]
        except (ValueError, KeyError, TypeError):
            continue
        out.append({"key": f.stem, "name": names.get(f.stem) or (reg.get(f.stem) or {}).get("name") or f.stem, "kept": f.stem in names,
                    "turbines": ids, "in_use": used == f"{FOLDER}/{f.name}", "parent": (reg.get(f.stem) or {}).get("parent"),
                    "changes": (reg.get(f.stem) or {}).get("changes") or []})
    return out


def _points(project, name: str) -> tuple:
    f = _path(project, name, "geojson")
    if not f.is_file():
        raise LayoutError(f"There are no positions under the name '{name}': save or duplicate a layout first.")
    return f, json.loads(f.read_text(encoding="utf-8"))


def duplicate(project, name: str, new: str) -> str:
    """Copy a layout's positions under a new name, to be changed. Returns the file, relative to the project."""
    _, gj = _points(project, name)
    target = project.path(FOLDER, f"{_slug(new)}.geojson")
    if target.exists() or _key(project, new) != _slug(new):
        raise LayoutError(f"Positions named '{new}' exist already: choose another name.")
    target.write_text(json.dumps(gj, indent=1), encoding="utf-8")
    reg = _registry(project)
    reg[_slug(new)] = {"name": str(new).strip(), "parent": _display(project, name), "changes": [], "kept": False}
    _write_registry(project, reg)
    return project.rel(target)


def add(project, name: str, positions: list, parent: str | None = None, changes=()) -> str:
    """Put a set of positions worked out elsewhere (a layout search, an owner who left) beside the project's layouts, as a draft
    to look at, use and run. positions: [{"id", "lat", "lon"}]. A draft of the same name is replaced; a kept scenario never is.
    Returns the file, relative to the project."""
    if not positions:
        raise LayoutError("A scenario needs at least one turbine.")
    ids = [str(q["id"]) for q in positions]
    if len(set(ids)) != len(ids):
        raise LayoutError("Two turbines have the same name.")
    key = _key(project, name)
    if key in {x["key"] for x in listing(project)}:
        raise LayoutError(f"'{_display(project, name)}' is a kept scenario and stays as it is: choose another name.")
    if str(project.s["layout"].get("positions_file") or "") == f"{FOLDER}/{key}.geojson":
        raise LayoutError(f"The layout stands on the draft '{_display(project, name)}' now: choose another name.")
    target = project.path(FOLDER, f"{key}.geojson")
    target.write_text(json.dumps(_geojson(positions), indent=1), encoding="utf-8")
    reg = _registry(project)
    reg[key] = {"name": str(name).strip(), "parent": parent, "changes": [str(c) for c in changes], "kept": False}
    _write_registry(project, reg)
    return project.rel(target)


def _display(project, name: str) -> str:
    key = _key(project, name)
    f = project.folder / FOLDER / f"{key}.json"
    if f.is_file():
        try:
            return json.loads(f.read_text(encoding="utf-8"))["name"]
        except (ValueError, KeyError):
            pass
    return (_registry(project).get(key) or {}).get("name") or str(name).strip()


def _note_change(project, name: str, text: str) -> None:
    reg = _registry(project)
    key = _key(project, name)
    r = reg.setdefault(key, {"name": _display(project, name), "parent": None, "changes": [], "kept": False})
    r.setdefault("changes", []).append(text)
    _write_registry(project, reg)


def remove(project, name: str, turbine: str) -> dict:
    """Take one turbine out of a set of positions that is still being changed."""
    f, gj = _points(project, name)
    if _key(project, name) in {x["key"] for x in listing(project)}:
        raise LayoutError(f"'{_display(project, name)}' is a kept scenario and stays as it is: make a new scenario from it first.")
    keep = [ft for ft in gj["features"] if str(ft["properties"].get("name")) != str(turbine)]
    if len(keep) == len(gj["features"]):
        raise LayoutError(f"'{_display(project, name)}' has no turbine {turbine}.")
    if not keep:
        raise LayoutError("A scenario needs at least one turbine.")
    gj["features"] = keep
    f.write_text(json.dumps(gj, indent=1), encoding="utf-8")
    _note_change(project, name, f"{turbine} removed")
    return {"turbine": turbine, "left": len(keep)}


def new_scenario(project, base: str, new: str, remove_ids=(), moves=()) -> dict:
    """A new scenario from a kept one: its positions copied, turbines removed or moved, and made the positions
    step 4 takes as given. The base stays as it was. moves: [(turbine, east_m, north_m)]."""
    kept(project, base)                                     # the base must be a kept scenario
    rel = duplicate(project, base, new)
    for t in remove_ids:
        remove(project, new, str(t))
    for t, east, north in moves:
        r = move(project, new, str(t), float(east), float(north))
        _note_change(project, new, f"{t} moved {r['east_m']:+.0f} m east, {r['north_m']:+.0f} m north")
    use(project, new)
    return {"name": str(new).strip(), "parent": _display(project, base), "positions": rel,
            "changes": (_registry(project).get(_slug(new)) or {}).get("changes") or []}


def rename(project, name: str, new: str) -> str:
    """A new name for a scenario or a draft. Its files keep their first name, so no result goes out of date."""
    new = str(new).strip()
    if not new:
        raise LayoutError("Give the scenario a name.")
    key = _key(project, name)
    if not (project.folder / FOLDER / f"{key}.geojson").is_file() and not (project.folder / FOLDER / f"{key}.json").is_file():
        raise LayoutError(f"There is no scenario named '{name}'.")
    if _key(project, new) != _slug(new) or ((project.folder / FOLDER / f"{_slug(new)}.geojson").exists() and _slug(new) != key):
        raise LayoutError(f"A scenario named '{new}' exists already: choose another name.")
    old = _display(project, name)
    reg = _registry(project)
    f = project.folder / FOLDER / f"{key}.json"
    if f.is_file():
        k = json.loads(f.read_text(encoding="utf-8"))
        k["name"] = new
        f.write_text(json.dumps(k, indent=1), encoding="utf-8")
    r = reg.setdefault(key, {"parent": None, "changes": [], "kept": f.is_file()})
    r["name"] = new
    for other in reg.values():                                  # children keep pointing at it
        if other.get("parent") == old:
            other["parent"] = new
    _write_registry(project, reg)
    for g in (project.folder / FOLDER).glob("*.json"):
        if g.name == REGISTRY or g == f:
            continue
        try:
            k = json.loads(g.read_text(encoding="utf-8"))
        except ValueError:
            continue
        if k.get("parent") == old:
            k["parent"] = new
            g.write_text(json.dumps(k, indent=1), encoding="utf-8")
    return new


def current(project) -> str | None:
    """The kept scenario that the project holds now, if any: the one whose completed run this is, or else one with the same turbines in the same
    places and the same energy, because a run that is repeated and gives the same is the same layout."""
    lay = project.result("layout")
    if not lay:
        return None
    same = None
    for x in listing(project):
        k = kept(project, x["name"])
        if (k.get("basis") or {}).get("layout_ran_at") == lay.get("at"):
            return x["name"]
        if same is None and _same_layout(k, lay):
            same = x["name"]
    return same


def _same_layout(k: dict, lay: dict) -> bool:
    a, b, f = k.get("positions") or [], lay.get("positions") or [], k["figures"]
    if len(a) != len(b) or not a or abs(float(f.get("p50_gwh") or 0) - float(lay.get("p50_gwh") or 0)) > 1e-9 * abs(float(lay.get("p50_gwh") or 1)):
        return False
    return all(str(p["id"]) == str(q["id"]) and abs(p["lat"] - q["lat"]) < 1e-7 and abs(p["lon"] - q["lon"]) < 1e-7 for p, q in zip(a, b))


# the settings a kept run brings back with it, in the words of the pages
WORDS = {
    "turbine": "Turbine", "rated_kw": "Rated power, kW", "rotor_m": "Rotor diameter, m", "hub_m": "Hub height, m", "n_turbines": "Number of turbines",
    "cross_d": "Spacing across the wind, rotors", "along_d": "Spacing along the wind, rotors", "link_m": "Every turbine within, m of another", "wake": "Wake model",
    "refine": "Fine-tuning", "objective": "Fine-tuning aims at", "costs": "Your costs", "losses": "Losses", "baseline_file": "Site baseline", "baseline_buffers": "Your own distances by category",
    "baseline_start": "Working distances of the earlier format", "baseline_open": "Categories without a distance", "exclusions_file": "Exclusion zones, roads and lines", "receptors_file": "Homes file",
    "boundary_file": "Site boundary", "buildings_file": "Buildings from open data", "fill_months": "Months filled from the reference",
    "rules.radius_km": "Search radius, km", "rules.slope_max_pct": "Steepest ground, %", "rules.exclusion_buffer_m": "Buffer round zones, m", "rules.line_buffer_m": "Buffer along lines, m",
    "rules.receptor_setback_m": "Setback from homes, m", "rules.min_mean_ws": "Lowest wind speed, m/s", "rules.elevation_max_m": "Highest ground, m",
    "sound_power_dba": "Sound power, dB(A)", "noise_limit_dba": "Noise level used, dB(A)", "flicker_hours_limit": "Shadow flicker, hours a year", "flicker_minutes_limit": "Shadow flicker, minutes a day",
    "terrain_corrections": "Terrain corrections for noise", "terrain_flicker": "Terrain in the shadow flicker", "year": "Year of the shadow flicker", "sunshine_share": "Sunshine share",
    "flicker_budget_hours": "Shadow flicker allowed, hours", "noise_modes": "Quiet modes"}


def _in_words(v) -> str:
    if v in (None, "", {}, []):
        return "none"
    if isinstance(v, bool):
        return "on" if v else "off"
    if isinstance(v, (int, float)):
        return f"{v:g}"
    return Path(v).name if isinstance(v, str) else "values of its own"


def _flat(section: dict) -> dict:
    out = {}
    for k, v in (section or {}).items():
        out.update({f"{k}.{j}": w for j, w in v.items()} if k == "rules" and isinstance(v, dict) else {k: v})
    return out


def _run_of(project, name: str) -> tuple:
    """(the kept record, the folder of its run, what was set aside with it)."""
    k = kept(project, name)
    src = project.folder / FOLDER / RUNS / _key(project, name)
    if not (src / "run.json").is_file():
        raise LayoutError(f"'{k['name']}' was kept without its run (by an earlier version, or the copy failed): use its positions "
                          "and run Layout and energy, then Noise and shadow flicker, again instead.")
    return k, src, json.loads((src / "run.json").read_text(encoding="utf-8"))


def before_restoring(project, name: str) -> dict:
    """What a restore would change besides the positions, for the question that comes before it: the settings it brings back, with their
    values now and then, and whether the layout of now is kept. Nothing is changed here."""
    import copy  # noqa: PLC0415

    from .project import _canon  # noqa: PLC0415
    k, _, state = _run_of(project, name)
    changes, then = [], {sec: v for sec, v in (state.get("settings") or {}).items() if v is not None}
    for sec, values in then.items():
        a, b = _flat(project.s.get(sec)), _flat(values)
        for key in sorted(set(a) | set(b), key=lambda q: (list(WORDS).index(q) if q in WORDS else 99, q)):
            if key == "positions_file" or _canon({key: a.get(key)}) == _canon({key: b.get(key)}):
                continue
            if key in ("rated_kw", "rotor_m") and a.get("turbine") != b.get("turbine"):      # the name of the turbine says it
                continue
            changes.append({"key": f"{sec}.{key}", "what": WORDS.get(key, key.replace("_", " ")), "now": _in_words(a.get(key)), "then": _in_words(b.get(key))})
    back = _files_then(project, state)
    named = {c["key"] for c in changes}
    for x in back:                                                  # the same name with another content, or a file that is gone
        if f"layout.{x['key']}" not in named:
            changes.append({"key": f"layout.{x['key']}", "what": WORDS.get(x["key"], "Your own turbine positions"), "now": "the file is gone" if x["gone"] else f"{x['here'].name}, as it is now", "then": f"{x['here'].name}, as it was then"})
    after = copy.copy(project)                                  # how the layout would stand then: worked out on a copy
    after.moved_to = {**project.moved_to, **{x["path"]: str(x["copy"]) for x in back}}
    after.s = {**project.s, **then, "results": {**project.s["results"], **state["results"], **_buildings_then(state, back)}}
    unkept = bool(project.result("layout")) and project.status("layout") == "done" and current(project) is None
    return {"name": k["name"], "changes": changes, "unkept": unkept, "files": [x["here"].name for x in back], "moved_aside": [x["here"].name for x in back if not x["gone"]], "why_stale": after.stale_reason("layout") or ""}


def delete(project, name: str) -> dict:
    """Take a kept scenario, or a draft, out of the project: its positions, its figures and the copy of its run. The scenarios made from
    it stay. The one in use, and the positions the layout takes now, cannot go."""
    key = _key(project, name)
    files = [project.folder / FOLDER / f"{key}.{ext}" for ext in ("json", "geojson")]
    if not any(f.is_file() for f in files):
        raise LayoutError(f"There is no scenario named '{name}'.")
    shown = _display(project, name)
    if str(project.s["layout"].get("positions_file") or "") == f"{FOLDER}/{key}.geojson" or current(project) == shown:
        raise LayoutError(f"'{shown}' is in use: the layout of the project stands on it now. Restore or use another one first, then delete it.")
    reg = _registry(project)
    gone = {key} | {q for q, r in reg.items() if r.get("absorbed_into") == key}       # with the draft it was made from
    try:
        shutil.rmtree(project.folder / FOLDER / RUNS / key)
    except FileNotFoundError:
        pass
    except OSError as e:
        raise LayoutError(f"The copy of the run of '{shown}' is in use by another program ({e.strerror or e}). Close it and delete the scenario again.") from e
    for q in gone:
        if str(project.s["layout"].get("positions_file") or "") == f"{FOLDER}/{q}.geojson":      # a draft the layout takes now: a draft again
            reg[q].pop("absorbed_into", None)
            continue
        for ext in ("json", "geojson"):
            (project.folder / FOLDER / f"{q}.{ext}").unlink(missing_ok=True)
        reg.pop(q, None)
    _write_registry(project, reg)
    _sweep(project)
    return {"deleted": shown}


def _buildings_then(state: dict, back: list) -> dict:
    """The record of the fetch goes with the buildings it brought."""
    return {"buildings": state["buildings"]} if state.get("buildings") and any(x["key"] == "buildings_file" for x in back) else {}


def restore(project, name: str, keep_first: bool = True) -> dict:
    """Make a kept scenario's completed run the project's current result again, without a rerun, with the settings it was made with
    (before_restoring says which change). The layout the project held first is kept as a scenario of its own if it was up to date and
    not kept already; keep_first=False: somebody has said that it is not wanted."""
    from .project import ProjectError  # noqa: PLC0415
    k, src, state = _run_of(project, name)
    kept_first = None
    if keep_first and project.result("layout") and project.status("layout") == "done" and current(project) is None:
        kept_first = f"Before restoring {k['name']}, {datetime.now():%d %b %H.%M}"
        save(project, kept_first)
    back = _files_then(project, state)
    fetched = _buildings_then(state, back)
    earlier = [e.name for _, e in _bring_files(project, state) if e]
    project.s["results"].update(fetched)
    upstream_same = all((project.result(n) or {}).get("at") == at for n, at in (state.get("upstream") or {}).items())
    parts = [p for p in RUN_PARTS if not (p == "reports" and not upstream_same)]   # reports of other steps are never put back older
    for part in parts:
        here, there = project.folder / part, src / part
        if part == "environment" and "environment" not in state["results"]:
            continue
        if here.is_dir():
            shutil.rmtree(here)
        elif here.is_file():
            here.unlink()
        if there.is_dir():
            shutil.copytree(there, here)
        elif there.is_file():
            shutil.copy2(there, here)
    for sec, values in (state.get("settings") or {}).items():
        if values is not None:
            project.s[sec] = values
    for step, res in state["results"].items():
        project.s["results"][step] = res
    if project.s["layout"].get("baseline_file"):                    # its check belongs to the baseline that is in use now
        with contextlib.suppress(ProjectError):
            project.baseline_check()
    project.save()
    return {"restored": k["name"], "kept_first": kept_first, "reports_put_back": "reports" in parts, "files": [x["here"].name for x in back], "earlier": earlier,
            "layout": project.status("layout"), "environment": project.status("environment"),
            "why": project.stale_reason("layout")}


def table(project) -> dict:
    """Every scenario side by side (the scenario manager): capacity, energy, homes over the noise level and over a
    flicker limit, with the change against the first kept scenario, and which one the project holds now."""
    from . import baselines, landstates  # noqa: PLC0415
    rows = []
    now = current(project)
    stated = baselines.stated_by_layout(project)
    for x in listing(project):
        k = kept(project, x["name"])
        f, sc = k["figures"], k.get("screening") or {}
        rows.append({"name": k["name"], "parent": k.get("parent"), "changes": k.get("changes") or [], "saved": k["saved"],
                     "turbines": f["n_placed"], "capacity_mw": f["capacity_mw"], "p50_gwh": f["p50_gwh"],
                     "wake_loss_pct": f["wake_loss_pct"],
                     "noise_limit_dba": sc.get("noise_limit_dba"), "noise_homes_over": sc.get("noise_homes_over"),
                     "flicker_homes_over": sc.get("flicker_homes_over"), "screened": bool(k.get("screening")),
                     "current": k["name"] == now, "restorable": x["restorable"],
                     "wake_model": (k.get("basis") or {}).get("wake_model"), "ran_at": (k.get("basis") or {}).get("layout_ran_at")})
        under = landstates.of(project, layout_of(project, x["name"])) or {}
        rows[-1]["land"] = {k: under[k] for k in ("states", "said", "why") if k in under}
        if stated:                          # only where somebody has stated a distance: every scenario is checked against all of them
            rows[-1]["stated"] = stated.get(k["name"]) or []
    base = rows[0] if rows else None
    for r in rows:
        for q in ("turbines", "capacity_mw", "p50_gwh", "noise_homes_over", "flicker_homes_over"):
            a, b = (base or {}).get(q), r.get(q)
            r[q + "_change"] = None if a is None or b is None or r is base else round(b - a, 2)
    reg = _registry(project)
    drafts = [x for x in sets(project) if not x["kept"] and not (reg.get(x["key"]) or {}).get("absorbed_into")]
    return {"scenarios": rows, "base": base["name"] if base else None, "current": now, "drafts": drafts,
            "notice": APP_NOTICE, "units": {"capacity_mw": "MW", "p50_gwh": "GWh a year, net P50", "noise": "homes above the noise limit"}}


def move(project, name: str, turbine: str, east_m: float = 0.0, north_m: float = 0.0) -> dict:
    """Move one turbine of a set of positions by metres to the east and to the north."""
    f, gj = _points(project, name)
    for ft in gj["features"]:
        if str(ft["properties"].get("name")) == str(turbine):
            lon, lat = ft["geometry"]["coordinates"][:2]
            lat2 = lat + float(north_m) / 111_320.0
            lon2 = lon + float(east_m) / (111_320.0 * np.cos(np.radians(lat)))
            ft["geometry"]["coordinates"] = [float(lon2), float(lat2)]
            f.write_text(json.dumps(gj, indent=1), encoding="utf-8")
            return {"turbine": turbine, "from": [lat, lon], "to": [float(lat2), float(lon2)], "east_m": float(east_m), "north_m": float(north_m)}
    raise LayoutError(f"'{name}' has no turbine {turbine} (it has: {', '.join(str(ft['properties'].get('name')) for ft in gj['features'])}).")


def use(project, name: str) -> str:
    """Make a set of positions the layout that step 4 takes as given. Run step 4 (and 5) afterwards."""
    f, _ = _points(project, name)
    project.update("layout", {"positions_file": project.rel(f)})
    project.save()
    return project.rel(f)


def design_again(project) -> None:
    """Let step 4 place the turbines itself again."""
    project.update("layout", {"positions_file": ""})
    project.save()


DEMO_BASE, DEMO_TRY = "Baseline", "Try a change"


def demo_alternatives(project) -> bool:
    """In the demo project, once steps 4 and 5 have run: keep the designed layout as "Baseline" and put a copy
    beside it, "Try a change", with three turbines moved, so that a first-time user can run it and compare the two
    without preparing anything. Done once; never in a project of the user's own."""
    if not (project.s.get("demo") or project.s.get("demo_site")) or _path(project, DEMO_BASE, "json").is_file():
        return False
    if project.status("layout") != "done" or project.status("environment") != "done" or project.s["layout"].get("positions_file"):
        return False
    base = save(project, DEMO_BASE)
    ids = [q["id"] for q in base["positions"]]
    if len(ids) >= 7 and not _path(project, DEMO_TRY, "geojson").exists():
        duplicate(project, DEMO_BASE, DEMO_TRY)
        for tid, east, north in ((ids[1], 0.0, 400.0), (ids[4], 300.0, -200.0), (ids[6], -250.0, 0.0)):
            move(project, DEMO_TRY, tid, east, north)
    return True


def _change(a, b) -> dict:
    if a is None or b is None:
        return {"a": a, "b": b, "change": None, "change_pct": None}
    return {"a": a, "b": b, "change": b - a, "change_pct": (100.0 * (b - a) / a) if a else None}


def p90(project, k: dict) -> tuple:
    """A kept layout's 10-year P90, or None and the words in its place (energy.exceedance decides, from the run set
    aside with it when there is one)."""
    from .energy import exceedance  # noqa: PLC0415
    run = None
    f = project.folder / FOLDER / RUNS / _key(project, k["name"]) / "run.json"
    if f.is_file():
        try:
            run = (json.loads(f.read_text(encoding="utf-8")).get("results") or {}).get("layout")
        except (OSError, ValueError):
            run = None
    return exceedance.kept_layout(k, run)


def energy(k: dict) -> dict:
    """The record of a kept layout's energy (energy/record.py), also for one kept before the record was."""
    rows = (k.get("basis") or {}).get("losses")
    return k.get("energy") or energy_record.of({**k["figures"], "losses": rows if isinstance(rows, list) else []})


def _costs_beside(project, A: dict, B: dict) -> tuple:
    """(the rows for the cost of two kept layouts, the warnings): each on the project's costs and terms as they are now, and on the roads and
    cables of its own design (economics/record.py)."""
    from .economics import record  # noqa: PLC0415
    a, b = (record.figure(project, layout_of(project, q["name"]), q["name"]) or {} for q in (A, B))
    said = [f"The cost of energy of '{q['name']}' is not known: {c['why']}" for q, c in ((A, a), (B, b)) if c.get("why")]
    if "cost_of_energy" not in a and "cost_of_energy" not in b:
        return {}, said[:1]
    rows, cur = {}, a.get("currency") or b.get("currency")
    rows[f"Cost of energy, {cur} per MWh"] = _change(a.get("cost_of_energy"), b.get("cost_of_energy"))
    for n in dict.fromkeys([*(a.get("km") or {}), *(b.get("km") or {})]):
        rows[f"{n[0].upper()}{n[1:]}, km"] = _change((a.get("km") or {}).get(n), (b.get("km") or {}).get(n))
    if a.get("on") and b.get("on") and a["on"] != b["on"]:
        said.append(f"The cost of energy of '{A['name']}' stands on {a['on']}, and that of '{B['name']}' on {b['on']}: part of the difference comes from that.")
    elif a.get("on") and b.get("on") and a["lengths"] != b["lengths"]:
        rough = A if a["lengths"] == record.ROUGH else B
        said.append(f"The cost of energy of '{rough['name']}' stands on rough lengths of roads and cables, and the other on those that were laid out: part of the difference comes from that. "
                    "“From the layout to its cost” lays them out for the layout in use; keep it again after that.")
    return rows, said


def _ground_beside(project, A: dict, B: dict) -> dict:
    """The rows for the ground under two kept layouts, turbines and megawatts, for the states that occur."""
    from . import landstates  # noqa: PLC0415
    a, b = ((landstates.of(project, layout_of(project, q["name"])) or {}).get("states") for q in (A, B))
    rows = {}
    for s in landstates.STATES if a and b else ():
        if a[s]["turbines"] or b[s]["turbines"]:
            rows[f"Turbines {landstates.ON[s]}"] = _change(a[s]["turbines"], b[s]["turbines"])
            rows[f"MW {landstates.ON[s]}"] = _change(a[s]["mw"], b[s]["mw"])
    return rows


def compare(project, a: str, b: str) -> dict:
    A, B = kept(project, a), kept(project, b)
    fa, fb = A["figures"], B["figures"]
    ea, eb = energy(A)["electrical"], energy(B)["electrical"]
    (pa, why_a), (pb, why_b) = p90(project, A), p90(project, B)
    rows = {"Turbines": _change(fa["n_placed"], fb["n_placed"]), "Capacity, MW": _change(fa["capacity_mw"], fb["capacity_mw"]),
            "Gross energy, GWh a year": _change(fa["gross_gwh"], fb["gross_gwh"]),
            "Wake loss, %": _change(fa["wake_loss_pct"], fb["wake_loss_pct"]),
            "Other losses, %": _change(fa["other_loss_pct"], fb["other_loss_pct"]),
            "Of them in cables, transformers and line, %": _change(ea["pct"], eb["pct"]),
            "Net energy P50, GWh a year": _change(fa["p50_gwh"], fb["p50_gwh"]),
            "P90 over 10 years, GWh a year": {**_change(pa, pb), **({"instead": [why_a, why_b]} if why_a or why_b else {})}}
    more, warnings = _costs_beside(project, A, B)
    rows.update(more)
    sa, sb = A.get("screening"), B.get("screening")
    if sa and sb:
        for label, key in (("Homes over the noise level", "noise_homes_over"), ("Highest noise level, dB(A)", "noise_highest_dba"),
                           ("Homes over a flicker limit (worst case)", "flicker_homes_over"),
                           ("Most flicker, worst case, hours a year", "flicker_worst_case_hours"),
                           ("Most flicker, expected, hours a year", "flicker_expected_hours")):
            rows[label] = _change(sa.get(key), sb.get(key))
    rows.update(_ground_beside(project, A, B))
    ba, bb = A["basis"], B["basis"]
    if ea["how"] != eb["how"]:
        own, other = (A, B) if ea["how"] == energy_record.CALCULATED else (B, A)
        warnings.append(f"'{own['name']}' holds the electrical loss of its own cables and line, and '{other['name']}' the one that the table assumes: part of the difference between them comes from that. "
                        "Give both the same choice in Layout and energy before you compare them.")
    elif ea["how"] == energy_record.CALCULATED:              # each has cables and a line of its own: that loss belongs to the layout
        ba, bb = ({**q, "losses": [r for r in q.get("losses") or [] if r.get("group") != "Electrical"]} for q in (ba, bb))
    for what, key in (("wind (mast data, long-term correction or wind map)", "wind"), ("turbine", "turbine"), ("wake model", "wake_model"),
                      ("loss assumptions", "losses"), ("wind map method", "engine")):
        if key == "losses" and ea["how"] != eb["how"]:
            continue
        if ba.get(key) != bb.get(key):
            warnings.append(f"The two layouts did not rest on the same {what}: part of the difference between them comes from that, "
                            "not from where the turbines stand.")
    if (sa is None) != (sb is None):
        warnings.append(f"Only '{(A if sa else B)['name']}' was kept with its noise and flicker screening: run Noise and shadow flicker for the other "
                        "before keeping it, to compare the homes affected.")
    elif sa is None:
        warnings.append("Neither layout was kept with its noise and flicker screening, so the homes affected are not compared.")
    pa, pb = {q["id"]: q for q in A["positions"]}, {q["id"]: q for q in B["positions"]}
    turbines = []
    for tid in sorted(set(pa) | set(pb)):
        qa, qb = pa.get(tid), pb.get(tid)
        row = {"id": tid, "in": "both" if qa and qb else ("A only" if qa else "B only")}
        if qa and qb:
            d = float(np.hypot(qb["x"] - qa["x"], qb["y"] - qa["y"]))
            row.update(moved_m=round(d, 0), moved=d > MOVED_M, east_m=round(qb["x"] - qa["x"], 0), north_m=round(qb["y"] - qa["y"], 0))
        for k in ("free_ws", "wake_loss_pct", "p50_mwh"):
            row[k] = _change((qa or {}).get(k), (qb or {}).get(k))
        turbines.append(row)
    moved = [t for t in turbines if t.get("moved")]
    net = rows["Net energy P50, GWh a year"]
    head = (f"'{B['name']}' against '{A['name']}': net energy {net['change']:+.2f} GWh a year ({net['change_pct']:+.2f} %), wake loss "
            f"{fa['wake_loss_pct']:.2f} % to {fb['wake_loss_pct']:.2f} %; {len(moved)} turbine{'s' if len(moved) != 1 else ''} moved"
            + (f" ({', '.join(t['id'] for t in moved[:8])}{' ...' if len(moved) > 8 else ''})" if moved else "") + ".")
    return {"a": A["name"], "b": B["name"], "headline": head, "rows": rows, "turbines": turbines, "warnings": warnings,
            "notice": APP_NOTICE, "program_versions": [A["program_version"], B["program_version"]]}


def _num(v, digits=2) -> str:
    return "–" if v is None else (f"{v:,.0f}" if float(v).is_integer() and digits == 0 else f"{v:,.{digits}f}")


def write_comparison(project, a: str, b: str) -> dict:
    """Write the comparison as a one-page text (Markdown) and a table (CSV) in layouts/. Returns the comparison with
    the two file names."""
    c = compare(project, a, b)
    base = f"compare_{_slug(a)}_vs_{_slug(b)}"
    lines = [f"# Layout comparison: {c['a']} and {c['b']}", "", f"{project.s.get('name') or ''} · {datetime.now():%d %B %Y} · Bohemian Wind "
             f"{trial.version()}", "", f"> **[COMPLIANCE]** {APP_NOTICE}", "", c["headline"], ""]
    lines += [f"> **Caution.** {w}" for w in c["warnings"]] + ([""] if c["warnings"] else [])
    lines += [f"| | {c['a']} | {c['b']} | Change | Change, % |", "|---|---|---|---|---|"]
    for label, r in c["rows"].items():
        whole = label in ("Turbines", "Homes over the noise level", "Homes over a flicker limit (worst case)")
        lines.append(f"| {label} | {_num(r['a'], 0 if whole else 2)} | {_num(r['b'], 0 if whole else 2)} | "
                     f"{'–' if r['change'] is None else format(r['change'], '+,.0f' if whole else '+,.2f')} | "
                     f"{'–' if r['change_pct'] is None else format(r['change_pct'], '+.2f')} |")
    lines += ["", "## Turbine by turbine", "", f"| Turbine | Moved, m (east, north) | Free wind, m/s: {c['a']} → {c['b']} | "
              f"Wake loss, %: {c['a']} → {c['b']} | Net P50, MWh: {c['a']} → {c['b']} | Change, MWh |", "|---|---|---|---|---|---|"]
    for t in c["turbines"]:
        mv = (f"{t['moved_m']:.0f} ({t['east_m']:+.0f}, {t['north_m']:+.0f})" if t.get("moved") else "–") if t["in"] == "both" else t["in"]
        w, p, f = t["wake_loss_pct"], t["p50_mwh"], t["free_ws"]
        lines.append(f"| {t['id']} | {mv} | {_num(f['a'])} → {_num(f['b'])} | {_num(w['a'])} → {_num(w['b'])} | "
                     f"{_num(p['a'], 0)} → {_num(p['b'], 0)} | {'–' if p['change'] is None else format(p['change'], '+,.0f')} |")
    lines += ["", "A turbine that did not move can still change: its neighbours' wakes reach it differently.", ""]
    project.path(FOLDER, base + ".md").write_text("\n".join(lines), encoding="utf-8")
    with open(project.path(FOLDER, base + ".csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["quantity", c["a"], c["b"], "change", "change_pct"])
        for label, r in c["rows"].items():
            w.writerow([label, r["a"], r["b"], r["change"], r["change_pct"]])
        w.writerow([])
        w.writerow(["turbine", "in", "moved_m", "east_m", "north_m", "p50_mwh_a", "p50_mwh_b", "wake_loss_pct_a", "wake_loss_pct_b"])
        for t in c["turbines"]:
            w.writerow([t["id"], t["in"], t.get("moved_m"), t.get("east_m"), t.get("north_m"), t["p50_mwh"]["a"], t["p50_mwh"]["b"],
                        t["wake_loss_pct"]["a"], t["wake_loss_pct"]["b"]])
    c["files"] = [f"{FOLDER}/{base}.md", f"{FOLDER}/{base}.csv"]
    return c


def main(argv, say=print) -> int:
    from .project import Project, ProjectError  # noqa: PLC0415
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser(prog="bohemian-wind layout", description="Keep alternative layouts of a project and compare them.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd, extra in (("save", ["name"]), ("list", []), ("duplicate", ["name", "new"]), ("use", ["name"]), ("compare", ["a", "b"]),
                       ("design", []), ("restore", ["name"]), ("rename", ["name", "new"]), ("delete", ["name"]), ("scenarios", [])):
        p = sub.add_parser(cmd)
        p.add_argument("folder")
        for e in extra:
            p.add_argument(e)
        if cmd == "delete":
            p.add_argument("--yes", action="store_true", help="delete it: this cannot be undone")
    t = sub.add_parser("table", help="every layout in one table: energy, losses, lengths, homes, land, costs, and what changed and why")
    t.add_argument("folder")
    t.add_argument("--base", default="", metavar="NAME", help="the layout that the others are set against")
    c = sub.add_parser("choose", help="mark the layout that you have chosen: the reports name it so")
    for e in ("folder", "name"):
        c.add_argument(e)
    c.add_argument("--off", action="store_true", help="take the mark off again")
    d = sub.add_parser("add")
    for e in ("folder", "name", "file"):
        d.add_argument(e)
    m = sub.add_parser("move")
    for e in ("folder", "name", "turbine"):
        m.add_argument(e)
    m.add_argument("--east", type=float, default=0.0)
    m.add_argument("--north", type=float, default=0.0)
    n = sub.add_parser("new")
    for e in ("folder", "base", "new"):
        n.add_argument(e)
    n.add_argument("--remove", action="append", default=[], metavar="TURBINE")
    n.add_argument("--move", action="append", default=[], metavar="TURBINE:EAST:NORTH")
    args = ap.parse_args(argv)
    try:
        project = Project.open(args.folder)
        if args.cmd == "save":
            k = save(project, args.name)
            say(f"Kept '{k['name']}': {k['figures']['n_placed']} turbines, net P50 {k['figures']['p50_gwh']:.1f} GWh a year"
                + ("" if k["screening"] else "; without the noise and flicker screening (not up to date)") + ".")
        elif args.cmd == "list":
            for x in listing(project):
                say(f"{x['name']}: {x['turbines']} turbines, net P50 {x['p50_gwh']:.1f} GWh a year, kept {x['saved']}"
                    + ("" if x["screened"] else " (no screening)"))
        elif args.cmd == "add":
            from .toolbox import ToolError, common  # noqa: PLC0415
            try:
                pts = common.latlon_points(args.file, "T", "positions")
            except ToolError as e:
                raise LayoutError(str(e)) from e
            add(project, args.name, [{"id": q["name"], "lat": q["lat"], "lon": q["lon"]} for q in pts], changes=[f"positions from {Path(args.file).name}"])
            say(f"'{args.name}' holds {len(pts)} positions as a draft. To run it: layout use, run layout environment, layout save.")
        elif args.cmd == "duplicate":
            say(f"Positions copied to {duplicate(project, args.name, args.new)}. Move turbines, then: layout use, run layout environment, layout save.")
        elif args.cmd == "move":
            r = move(project, args.name, args.turbine, args.east, args.north)
            say(f"{r['turbine']} of '{args.name}' moved {r['east_m']:+.0f} m east, {r['north_m']:+.0f} m north.")
        elif args.cmd == "use":
            say(f"The layout now takes the positions of {use(project, args.name)} as given. Run Layout and energy, then Noise and shadow flicker.")
        elif args.cmd == "new":
            mv = []
            for m_ in args.move:
                t, e_, n_ = m_.split(":")
                mv.append((t, float(e_), float(n_)))
            r = new_scenario(project, args.base, args.new, args.remove, mv)
            say(f"New scenario '{r['name']}' from '{r['parent']}': {'; '.join(r['changes']) or 'no change yet'}. "
                "The layout now takes its positions as given: run Layout and energy, then Noise and shadow flicker, then keep it (layout save).")
        elif args.cmd == "delete" and not args.yes:
            say(f"'{_display(project, args.name)}' would go from the project: its positions, its figures and the copy of its run. Add --yes to delete it: this cannot be undone.")
        elif args.cmd == "delete":
            say(f"'{delete(project, args.name)['deleted']}' is deleted.")
        elif args.cmd == "restore":
            for c in before_restoring(project, args.name)["changes"]:
                say(f"Comes back with it: {c['what']}: {c['now']} now, {c['then']} then.")
            r = restore(project, args.name)
            say(f"'{r['restored']}' is the project's result again (layout {r['layout']}, screening {r['environment']})."
                + (f" The layout held before was kept as '{r['kept_first']}'." if r["kept_first"] else "")
                + ("" if r["reports_put_back"] else " Its reports were not put back: an earlier step has run again since, so "
                   "the step is out of date and its reports are written again when it reruns."))
        elif args.cmd == "rename":
            say(f"Renamed to '{rename(project, args.name, args.new)}'.")
        elif args.cmd == "scenarios":
            t = table(project)
            for r in t["scenarios"]:
                say(f"{'* ' if r['current'] else '  '}{r['name']}{' (from ' + r['parent'] + ')' if r['parent'] else ''}: "
                    f"{r['turbines']} turbines, {r['capacity_mw']:.1f} MW, net P50 {r['p50_gwh']:.1f} GWh a year"
                    + (f", {r['noise_homes_over']} homes over {r['noise_limit_dba']:g} dB(A)" if r["screened"] else ", not screened"))
            for d in t["drafts"]:
                say(f"  draft: {d['name']} ({len(d['turbines'])} turbines) {'; '.join(d['changes'])}")
            say(APP_NOTICE)
        elif args.cmd in ("table", "choose"):
            from . import comparison  # noqa: PLC0415
            for line in comparison.words(comparison.table(project, args.base) if args.cmd == "table" else comparison.choose(project, args.name, not args.off)):
                say(line)
        elif args.cmd == "design":
            design_again(project)
            say("The program places the turbines itself again. Run Layout and energy, then Noise and shadow flicker.")
        else:
            c = write_comparison(project, args.a, args.b)
            say(c["headline"])
            for w in c["warnings"]:
                say(f"Caution: {w}")
            say(f"Written: {', '.join(c['files'])}")
            say(APP_NOTICE)
        return 0
    except (LayoutError, ProjectError) as e:
        say(f"ERROR: {e}")
        return 2
