"""Run an earlier tool run again from its own record, and say whether the same figures come out.

Every tool run leaves a record, run.json: the inputs as given, a mark (SHA-256) of every input file, the versions and the
result. This tool reads one, checks that the input files are still the same, runs the tool again into a new folder, and
sets every figure, every text and every file against the first. The first run is never touched.

What belongs to the moment and not to the result is left out: when it ran, how long it took, and its folder.

[COMPLIANCE] The same figures twice say that the calculation can be repeated, not that it is right.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .. import __version__, places
from . import Param, Tool, ToolError, common, file_mark, get, register
from . import run as run_tool

MOMENT = ("seconds", "at", "folder", "elapsed_s", "generated")
STAMP = re.compile(r"\d{8}-\d{6}")             # the time in the name of a run folder
SEALED = (".xlsx", ".docx", ".pdf", ".kmz", ".zip")       # files that hold the time they were made
ROUNDING = 1e-9               # relative: under this two figures differ in rounding only (another processor or library build)


def flat(obj, path: str = "") -> dict:
    """Every single value of a result under its path: {"data.steps[2].loss": 5.1, ...}."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k not in MOMENT:
                out.update(flat(v, f"{path}.{k}" if path else str(k)))
        return out
    if isinstance(obj, list):
        out = {}
        for i, v in enumerate(obj):
            out.update(flat(v, f"{path}[{i}]"))
        return out
    return {path: obj}


def _plain(v, record: dict):
    """A text without the run's own folder and time, which differ in every run. Only times on the day of the run go: the
    dates of the measurements stay."""
    if not isinstance(v, str):
        return v
    if record.get("folder"):
        v = v.replace(str(record["folder"]), "<folder>")
    day = str(record.get("at") or "")[:10]
    if day:
        v = re.sub(re.escape(day) + r"([ T]\d\d:\d\d(:\d\d)?)?", "<time>", v)
    return STAMP.sub("<time>", v)


def differences(first: dict, second: dict) -> dict:
    """Two records of a run set against each other: how many figures and texts were compared, and those that differ, each
    with its place, both values and, for figures, the relative difference."""
    a, b = flat(first.get("result")), flat(second.get("result"))
    figures = texts = 0
    rounding, other = [], []
    number = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    for k in list(a) + [k for k in b if k not in a]:
        if k not in a or k not in b:
            other.append({"where": k, "first": _plain(a.get(k, "not there"), first), "again": _plain(b.get(k, "not there"), second), "relative": None})
            continue
        x, y = _plain(a[k], first), _plain(b[k], second)
        figures, texts = figures + number(x), texts + (not number(x))
        if x == y:
            continue
        rel = abs(x - y) / max(abs(x), abs(y)) if number(x) and number(y) else None
        (rounding if rel is not None and rel <= ROUNDING else other).append({"where": k, "first": x, "again": y, "relative": rel})
    return {"figures": figures, "texts": texts, "rounding": rounding, "different": other}


SAME, STAMPED, CANNOT, DIFFERENT, NOT_MADE, NOT_KEPT = ("the same, byte for byte", "the same but for the time it was made", "cannot tell: it holds the time it was made",
                                                         "different", "not made", "not kept")


def one_file(name: str, src: Path, first: dict, out: Path, second: dict) -> str:
    """A file of the first run against the one of the second. A folder in its name that carries the time of its run is found
    under its new time."""
    p, q = src / name, out / name
    if not p.is_file():
        return NOT_KEPT
    if not q.is_file() and STAMP.search(name):
        q = next((x for x in out.rglob(Path(name).name) if STAMP.sub("", x.relative_to(out).as_posix()) == STAMP.sub("", Path(name).as_posix())), q)
    if not q.is_file():
        return NOT_MADE
    x, y = p.read_bytes(), q.read_bytes()
    if x == y:
        return SAME
    if p.suffix.lower() in SEALED:
        return CANNOT
    try:
        return STAMPED if _plain(x.decode("utf-8"), first) == _plain(y.decode("utf-8"), second) else DIFFERENT
    except UnicodeDecodeError:
        return DIFFERENT


def _example(folder: Path) -> dict:
    rec = run_tool("loss_budget", example=True, out=folder / "first run", log=lambda m: None)
    return {"run": rec["folder"]}


def _of_the_project(first: dict, src: Path) -> list:
    """What the run took from its project and is not what it was: [input, project, what]."""
    from .. import standing  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    folder = (first.get("inputs") or {}).get("project") or standing.home_of(src)
    if not first.get(standing.KEPT_AS) or not folder or not (Path(str(folder)) / "project.json").is_file():
        return []
    try:
        return [["The project", Path(str(folder)).name, w] for w in standing.Now(Project.open(folder)).why(first)]
    except ProjectError:
        return []


def run(a: dict, out: Path, log) -> dict:
    src = Path(a["run"])
    try:
        first = places.at_home(json.loads((src / "run.json").read_text(encoding="utf-8")), src.resolve())
        key, inputs = first["tool"], dict(first["inputs"])
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ToolError(f"{src.name} holds no record of a tool run (run.json): choose the folder a tool wrote.") from e
    if key == "repeat_run":
        raise ToolError("That folder is itself a repeat. Choose the folder of the first run.")
    tool = get(key)
    known = {p.key: p for p in tool.params}
    gone = [k for k in inputs if k not in known]
    changed = []
    for k, was in (first.get("input_files") or {}).items():
        p = Path(str(inputs.get(k) or ""))
        now = file_mark(p) if str(inputs.get(k) or "") else {"missing": True}
        label = known[k].label if k in known else k
        if now.get("missing"):
            raise ToolError(f"{label}: {p} is no longer there. The run cannot be repeated without it.")
        same = now.get("sha256") == was.get("sha256") if "sha256" in was else now.get("fingerprint") == was.get("fingerprint")
        if not same:
            changed.append([label, p.name, "another content" if "sha256" in was else "files changed or saved again since"])
    changed += _of_the_project(first, src)
    log(f"{tool.title}: once more, with the inputs of {first.get('at')} ...")
    second = run_tool(key, {k: v for k, v in inputs.items() if k in known}, out=out / "again", log=log)
    second = json.loads((out / "again" / "run.json").read_text(encoding="utf-8"))
    d = differences(first, second)
    named = dict.fromkeys(f["file"] for f in (first["result"].get("files") or []) + (first["result"].get("images") or []))
    files = [[name, one_file(name, src, first, out / "again", second)] for name in named]
    moved = [[k, was, second["versions"].get(k, "not used")] for k, was in (first.get("versions") or {}).items() if second["versions"].get(k) != was]
    n_files = sum(f[1] in (DIFFERENT, NOT_MADE) for f in files)
    same = not d["different"] and not n_files
    fmt = lambda v: f"{v:.10g}" if isinstance(v, float) else str(v)[:120]  # noqa: E731
    rows = [[x["where"], fmt(x["first"]), fmt(x["again"]), "" if x["relative"] is None else f"{100 * x['relative']:.3g} %"] for x in d["different"]]
    common.write_csv(out / "differences.csv", ["where", "first", "again", "relative_difference"], [[x["where"], x["first"], x["again"], "" if x["relative"] is None else x["relative"]] for x in d["different"] + d["rounding"]])
    tables = ([{"title": "Figures and texts that differ", "head": ["Where in the result", "First", "Again", "Apart by"], "rows": rows[:200]}] if rows else []) + (
        [{"title": "What changed since the first run", "head": ["Input", "File", "What"], "rows": changed}] if changed else []) + (
        [{"title": "Versions", "head": ["Program or package", "First", "Now"], "rows": moved}] if moved else []) + [{"title": "The files it made", "head": ["File", "Against the first run"], "rows": files}]
    why = "what it was worked out from has changed since" if changed else "the program or a package has another version" if moved else ""
    cautions = (["What the run was worked out from has changed since: it is not the same question any more."] if changed else []) + (
        [f"The first run had an input this version does not know, left out here: {', '.join(gone)}."] if gone else [])
    if not same and not why:
        cautions.append("Nothing in the inputs or the versions explains the difference. A calculation that is not repeatable is a fault: please report it.")
    kept = sum(f[1] in (SAME, STAMPED) for f in files)
    head = (f"Same: all {d['figures']:,} figures came out again" + (f", and {kept} of {len(files)} files." if files else ".") if same else
            f"Different: {len(d['different'])} of {d['figures'] + d['texts']:,} values" + (f" and {n_files} of {len(files)} files" if n_files else "") + f" did not come out again{'; ' + why if why else ''}.")
    return {
        "headline": head,
        "tiles": [{"k": "Result", "v": "Same" if same else "Different", "s": f"{tool.title}, first run {first.get('at')}"}, {"k": "Figures compared", "v": f"{d['figures']:,}", "s": f"and {d['texts']:,} texts"},
                  {"k": "Rounding only", "v": str(len(d["rounding"])), "s": "apart by less than a billionth"}, {"k": "Files the same", "v": f"{kept} of {len(files)}", "s": "but for the time they were made"}],
        "tables": tables, "cautions": cautions,
        "notes": ["The first run is not touched. The new one stands in the folder 'again'.", "Left out: when it ran, how long it took and its folder. Workbooks and documents hold the time they were made, so they cannot be set against each other byte for byte.",
                  "Coming out the same says that the calculation can be repeated, not that it is right."],
        "files": [{"file": "differences.csv", "what": "Every value that differs, with rounding"}],
        "data": {"tool": key, "same": same, "figures": d["figures"], "texts": d["texts"], "rounding_only": len(d["rounding"]), "different": d["different"][:500], "files": files,
                 "inputs_changed": changed, "versions_changed": moved, "first_version": (first.get("versions") or {}).get("bohemian_wind"), "version": __version__},
        "models_used": [],
    }


register(Tool(
    "repeat_run", "Repeat a run", "Decide",
    "Runs an earlier tool run again from its own record and says whether the same figures and files come out, or lists every one that does not.",
    [Param("run", "Folder of the run", "folder", required=True, help="The folder a tool wrote, with run.json in it.")],
    run, gives="Same, or a list of what differs: figures, texts, files, inputs and versions.", label="Experimental", example=_example))
