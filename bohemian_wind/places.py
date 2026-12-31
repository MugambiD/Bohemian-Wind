"""Where the files of a project are that lie outside it: the logger files, a second reference, an atlas, a land-cover map.

The settings keep the full path as it was chosen. Beside it the project keeps, in "places", the way to the file seen from the
project folder and a short mark of what is in it. A project that is moved together with its files (another drive, another computer,
a parent folder with a new name) finds them again by that way, and the mark says that they are the same: the settings then take the
new path, and no result goes out of date. What is found neither way is asked for once, and what lay beside it is then found by the
same move.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

# every setting that can name a file or a folder outside the project: section, key, what it is, what kind
SETTINGS = (("data", "folder", "the wind data", "folder"), ("data", "atlas_dir", "the Global Wind Atlas files of the wind climate", "folder"), ("data", "table_file", "the table of the wind climate", "file"),
            ("data", "rose_file", "the wind rose", "file"), ("data", "exclusions_file", "the list of periods left out", "file"), ("longterm", "monthly_file", "the monthly reference", "file"),
            ("longterm", "daily_file", "the daily reference", "file"), ("longterm", "measured_file", "the measured months", "file"), ("longterm", "second_file", "the second reference", "file"),
            ("map", "gwa_dir", "the Global Wind Atlas files", "folder"), ("map", "masts_file", "the list of masts", "file"), ("map", "landcover_file", "the land-cover map", "file"),
            ("map", "roughness_table", "the table of roughness lengths", "file"), ("map", "trees_file", "the map of tree heights", "file"),
            ("economics", "costs", "your cost table", "file"), ("economics", "tariff_table", "the table of tariffs", "file"))
ENDS = 1 << 18                   # of a file, so much from its beginning and its end goes into its mark
MOST = 20_000                    # files of a folder that are looked at
SAME = "The files are the same, so nothing has to run again."
MAYBE = "A step whose files have changed since it ran is marked as out of date."      # a project of an earlier version kept no mark of its files
FULL = re.compile(r"^(?:[A-Za-z]:[\\/]|[\\/])")


def full(path) -> bool:
    """A path from the root of a drive, of this system or of another."""
    return bool(FULL.match(str(path or "")))


def parts(path) -> list:
    return [q for q in re.split(r"[\\/]+", str(path)) if q]


def mark(path) -> str:
    """What tells this file, or the content of this folder, from another one: size, beginning and end of a file; the names and sizes of a
    folder. Not a proof, and quick also for a year of records."""
    p, h = Path(path), hashlib.sha1()  # noqa: S324 (a change mark, not a secret)
    try:
        if p.is_dir():
            got = []
            for at, dirs, files in os.walk(p):
                dirs.sort()
                got += [(os.path.relpath(os.path.join(at, f), p).replace("\\", "/").lower(), os.stat(os.path.join(at, f)).st_size) for f in sorted(files)]
                if len(got) > MOST:
                    break
            h.update(json.dumps(sorted(got[:MOST])).encode())
            return f"d{h.hexdigest()[:16]}"
        n = p.stat().st_size
        with open(p, "rb") as f:
            h.update(f.read(ENDS))
            if n > ENDS:
                f.seek(max(ENDS, n - ENDS))
                h.update(f.read(ENDS))
        return f"f{n}-{h.hexdigest()[:16]}"
    except OSError:
        return ""


def _seen(p: Path) -> list:
    try:
        st = p.stat()
        return [st.st_mtime_ns, st.st_size]
    except OSError:
        return [0, 0]


def named(project) -> list:
    """The settings of this project that name something outside it: [(section, key, what, kind, path)]."""
    out = []
    for sec, key, what, kind in SETTINGS:
        v = (project.s.get(sec) or {}).get(key)
        if v and isinstance(v, str) and full(v):
            out.append((sec, key, what, kind, v))
    return out


def _beside(project, p: Path) -> str:
    """The way from the project folder to p; empty where there is none (another drive)."""
    try:
        return os.path.relpath(p, project.folder.resolve()).replace("\\", "/")
    except ValueError:
        return ""


def note(project) -> None:
    """Before the project is saved: the way to each of these files, and its mark. Looked at again only when the file has changed."""
    kept, new = project.s.get("places") or {}, {}
    for _, _, _, _, v in named(project):
        p = Path(v)
        was = kept.get(v)
        if not p.exists():
            if was:
                new[v] = was
            continue
        beside, seen = _beside(project, p), _seen(p)
        new[v] = was if was and was.get("beside") == beside and was.get("seen") == seen else {"beside": beside, "seen": seen, "mark": mark(p)}
    if new or "places" in project.s:
        project.s["places"] = new


def _same(p: Path, was: dict | None) -> bool:
    return p.exists() and (not was or not was.get("mark") or mark(p) == was["mark"])


def _known(project, old: str) -> bool:
    """Whether the project kept a mark of this file. One of an earlier version kept none: the file is then taken for its name and place alone."""
    return bool(((project.s.get("places") or {}).get(old) or {}).get("mark"))


def _moved_with(old: str, new) -> tuple:
    """(what the path began with, what it begins with now), without the end that the two have in common."""
    a, b = str(old), str(new)
    pa, pb = parts(a), parts(b)
    k = 0
    while k < min(len(pa), len(pb)) and pa[-1 - k].lower() == pb[-1 - k].lower():
        k += 1
    return pa[:len(pa) - k], Path(new).parents[k - 1] if k else Path(new)


def _by_move(old: str, move: tuple) -> Path | None:
    begins, now = move
    pa = parts(old)
    return Path(now).joinpath(*pa[len(begins):]) if [q.lower() for q in pa[:len(begins)]] == [q.lower() for q in begins] and len(pa) > len(begins) else None


def look(project, old: str, moves=()) -> Path | None:
    """Where the file of this old path is now, or None: the way from the project, a move somebody has shown, and for a project of an
    earlier version, which kept no way, the same folders beside the project."""
    was = (project.s.get("places") or {}).get(old)
    if was and was.get("beside"):
        p = Path(os.path.normpath(project.folder.resolve() / was["beside"]))
        if _same(p, was):
            return p
    for m in moves:
        p = _by_move(old, m)
        if p is not None and _same(p, was):
            return p
    if was is None:
        pa = parts(old)
        for up in list(project.folder.resolve().parents)[:4]:
            for k in range(len(pa) - 1, 0, -1):
                p = up.joinpath(*pa[-k:])
                if (k >= 2 or up.name.lower() == pa[-k - 1].lower()) and up.name and p.exists():
                    return p
    return None


def _take(project, found: dict) -> None:
    """The settings take the new paths. A result that was up to date stays it: the files are the same, only their place is another."""
    from .project import FEEDS  # noqa: PLC0415
    steps = [k for k in FEEDS if (project.result(k) or {}).get("inputs") not in (None, "")]
    fresh = {}
    for old, new in found.items():                               # the marks of the files are the same by either path, so the old mark is taken with the new file
        project.moved_to[old] = new
    for k in steps:
        fresh[k] = project.result(k)["inputs"] == project.inputs(k)
    for sec, key, _, _, v in named(project):
        if v in found:
            project.s[sec][key] = str(found[v])
    kept = project.s.get("places") or {}
    for old, new in found.items():
        was = kept.pop(old, None)
        kept[str(new)] = {"beside": _beside(project, Path(new)), "seen": _seen(Path(new)), "mark": (was or {}).get("mark") or mark(new)}
    project.s["places"] = kept
    for k in steps:
        if fresh[k]:
            project.s["results"][k]["inputs"] = project.inputs(k)
    for f in (project.folder / "maps").glob("windfield_*.json") if (project.folder / "maps").is_dir() else ():      # and so does the wind field that was worked out from the atlas
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            if d.get("gwa_dir") in found:
                d["gwa_dir"] = str(found[d["gwa_dir"]])
                f.write_text(json.dumps(d), encoding="utf-8")
        except (OSError, ValueError, AttributeError):
            continue


def follow(project, moves=()) -> list:
    """After a project is opened: the files that are not where the settings say, found again where they can be. Returns what was found:
    [{"what", "was", "now", "same"}], same: the content is known to be the one of before. The project is not saved for it."""
    found, told = {}, []
    for _, _, what, _, v in named(project):
        if v in found or Path(v).exists():
            continue
        p = look(project, v, moves)
        if p is not None:
            found[v] = p
            told.append({"what": what, "was": v, "now": str(p), "same": _known(project, v)})
    if found:
        _take(project, found)
    return told


def at_home(rec: dict, folder) -> dict:
    """The record of a tool run as it reads where its folder stands now. A project that is moved or copied takes its runs along, and each
    names its own folder and the files of the project by the full paths of that day: they are told by their new place, where they are there."""
    was, now = parts(rec.get("folder") or ""), parts(folder)
    k = 0
    while k < min(len(was), len(now)) and was[-1 - k].lower() == now[-1 - k].lower():
        k += 1
    end = [q.lower() for q in was[len(was) - k:]]
    if not was or k == len(was) == len(now) or "tools" not in end:                     # where it always was, or no run of a project
        return rec
    n = k - 1 - end[::-1].index("tools")                                               # of the common end, so much stands above "tools"
    home = (was[:len(was) - k + n], Path(folder).parents[k - n - 1])                   # the project's folder then, and now
    around = (was[:len(was) - k], Path(folder).parents[k - 1])                         # what has another name since
    new = {}
    for key, v in (rec.get("inputs") or {}).items():
        new[key] = v
        if isinstance(v, str) and full(v):
            own = home[1] if [q.lower() for q in parts(v)] == [q.lower() for q in home[0]] else _by_move(v, home)
            p = own if own is not None else None if Path(v).exists() else _by_move(v, around)
            if p is not None and p.exists():
                new[key] = str(p)
    return {**rec, "folder": str(folder), "inputs": new}


def words(told: list) -> str:
    """What follow() did, in one sentence for the page."""
    if not told:
        return ""
    names = list(dict.fromkeys(t["what"] for t in told))
    text = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return f"The project was moved together with its files. {text[0].upper() + text[1:]} {'is' if len(names) == 1 else 'are'} read from the new place now. {SAME if all(t.get('same') for t in told) else MAYBE}"


def missing(project) -> list:
    """What the settings name and nobody finds: [{"what", "path", "kind"}]. The results stand without it; the next run of its step does not."""
    out: dict = {}
    for _, _, what, kind, v in named(project):
        if v not in out and not Path(v).exists():
            out[v] = {"what": what, "path": v, "kind": kind}
    return list(out.values())


def show(project, old: str, new: str, anyway: bool = False) -> dict:
    """Somebody has shown where the file of an old path is now. The same content: it is taken, and everything else that went the same way
    with it. Another content is taken only when he says so (anyway), as a new choice: its results are then out of date.
    Returns {"different": True} or {"found": [...]}."""
    from .project import ProjectError  # noqa: PLC0415
    row = next((r for r in named(project) if r[4] == old), None)
    p = Path(str(new or ""))
    if row is None:
        raise ProjectError("The project does not ask for that file.")
    if not p.exists():
        raise ProjectError(f"{new} was not found.")
    if row[3] == "folder" and p.is_file() and not (old and Path(old).suffix):
        p = p.parent
    was, same = (project.s.get("places") or {}).get(old), _known(project, old)
    if not (_same(p, was) if was and was.get("mark") else parts(old)[-1].lower() == p.name.lower()):
        if not anyway:
            return {"different": True, "what": row[2], "now": str(p)}
        for sec, key, _, _, v in named(project):
            if v == old:
                project.s[sec][key] = str(p)
        project.save()
        return {"found": [{"what": row[2], "was": old, "now": str(p)}], "new_choice": True}
    _take(project, {old: p})
    told = [{"what": row[2], "was": old, "now": str(p), "same": same}, *follow(project, [_moved_with(old, p)])]
    project.save()
    return {"found": told, "say": SAME if all(t["same"] for t in told) else MAYBE}
