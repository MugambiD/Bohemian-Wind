"""The toolbox: every engineering tool as one thing that the screen, the command line and an AI assistant all reach.

A tool is a function with named inputs. It can be run on its own, without a project and without the six steps:

    bohemian-wind tool list
    bohemian-wind tool describe flicker            (add --json to either for another program to read)
    bohemian-wind tool run flicker --turbines turbines.csv --homes homes.csv --hub_m 120 --rotor_m 150

Every run writes a folder with what it made and a record, run.json: the tool, the inputs as given, a mark (SHA-256)
of every input file, the program and model versions, and the result. The same inputs give the same result.

[COMPLIANCE] Every tool gives developer-prepared screening estimates: not an accredited or bankable assessment, and
not for financing decisions. The notice travels with every result.
"""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import platform
import re
import shutil
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable

from .. import APP_NOTICE, __version__, jsonout, methods, paths, stopping

WORKSPACES = ("Explore", "Measure", "Design", "Decide")
KINDS = ("file", "folder", "number", "integer", "text", "choice", "bool")


class ToolError(RuntimeError):
    """A problem the user can fix; the message says how."""


class Stopped(ToolError):
    """The user stopped the run. Nothing of it is kept."""

    def __init__(self):
        super().__init__("The run was stopped. Nothing of it was kept, and earlier runs are as they were.")


@dataclass
class Param:
    key: str
    label: str
    kind: str = "text"
    default: object = None
    required: bool = False
    help: str = ""
    choices: tuple = ()
    words: dict | None = None        # what a choice is called on the screens, where its code alone says too little
    unit: str = ""
    low: float | None = None
    high: float | None = None
    advanced: bool = False           # folded away on the screen
    or_file: bool = False            # a folder that may be given as one of its files
    of: str = ""                     # the quantity it is, by its one definition (definitions.py)
    why: str = ""                    # why it starts at another value here than that quantity does elsewhere
    models: tuple = ()               # families of models: those that were added in a file of their own join its choices (models.py)


@dataclass
class Tool:
    key: str
    title: str
    workspace: str
    summary: str
    params: list
    fn: Callable = field(repr=False, default=None)
    gives: str = ""                  # what comes out, in a line
    label: str = ""                  # an evidence label when the tool rests on one model
    example: object = None           # inputs that run offline, for "Try it": a dict, or a function(folder) -> dict
    file: str = ""                   # the file of this folder that registers it: loaded alone when the tool is run

    def describe(self) -> dict:
        return {"key": self.key, "title": self.title, "workspace": self.workspace, "summary": self.summary,
                "gives": self.gives, "label": self.label, "has_example": bool(self.example),
                "params": [{k: (list(v) if isinstance(v, tuple) else v) for k, v in p.__dict__.items()} | {"words": p.words or {}} | (_joined(p.choices, p.words, p.models) if p.models else {}) for p in self.params]}


_REGISTRY: dict = {}
_MODULES = ("mast", "screening", "sitecheck", "sites", "models_compare", "infrastructure", "design_chain", "demand", "storage", "economics", "campaign",
            "baseline_compare", "baseline_assessment", "scenarios", "review", "resource", "correction", "diagnostics", "rights", "losses", "uncertainty", "production",
            "energy_methods", "repeat", "noise_bands", "noise_receptors", "flicker_schedule", "visibility", "wildlife_stops", "stops_one_clock", "restrictions_register", "turbines", "roads",
            "earthworks", "foundations", "quantities", "collector", "connection", "evacuation", "cost_table", "cash_flow", "economics_study",
            "compare_projects", "sensor_health", "instrument_watch", "gap_filling", "sensor_uncertainty", "wind_profiles", "landcover", "crosscheck", "several_masts", "cfd_check", "confidence",
            "wake_study", "mcp_compare", "parcels", "layout_search", "layout_goals", "turbine_worth")


def register(tool: Tool) -> Tool:
    if tool.workspace not in WORKSPACES:
        raise ValueError(f"Unknown workspace {tool.workspace!r} for the tool {tool.key}.")
    for p in tool.params:
        if p.kind not in KINDS:
            raise ValueError(f"Unknown input kind {p.kind!r} in the tool {tool.key}.")
    tool.file = sys._getframe(1).f_globals.get("__name__", "").rpartition(".")[2]
    _REGISTRY[tool.key] = tool
    return tool


def _load() -> None:
    import importlib  # noqa: PLC0415
    for name in _MODULES:
        try:
            importlib.import_module(f"{__name__}.{name}")
        except ModuleNotFoundError as e:
            if e.name != f"{__name__}.{name}":
                raise


def tools() -> list:
    _load()
    return sorted(_REGISTRY.values(), key=lambda t: (WORKSPACES.index(t.workspace), t.title.lower()))


def get(key: str) -> Tool:
    if key not in _REGISTRY:                       # only the file this tool is in, where the list names it
        import importlib  # noqa: PLC0415
        name = next((t["file"] for t in listing() if t["key"] == key), None)
        if name in _MODULES:
            importlib.import_module(f"{__name__}.{name}")
        else:
            _load()
    if key not in _REGISTRY:
        raise ToolError(f"Unknown tool {key!r}. The tools are: {', '.join(sorted(_REGISTRY))}.")
    return _REGISTRY[key]


def title(key: str) -> str:
    """What a tool is called on the screens."""
    return next((t["title"] for t in listing() if t["key"] == key), "A tool")


def listing() -> list:
    """Every tool as a list or a form shows it, from the list made with the program (listed.py): no tool is loaded. A model that was added in a
    file of its own (models.py) stands among the choices, though that list was made before it."""
    from . import listed  # noqa: PLC0415
    from .. import models  # noqa: PLC0415
    rows = listed.read()
    if not models.added():
        return rows
    return [{**t, "params": [{**p, **_joined(p["choices"], p["words"], p["models"])} if p["models"] else p for p in t["params"]]} for t in rows]


def _joined(choices, words, families) -> dict:
    from .. import models  # noqa: PLC0415
    more = {k: v for k, v in models.words(*families).items() if k not in choices} if families else {}
    return {"choices": [*choices, *more], "words": {**(words or {}), **more}}


# ---------- running ----------

def file_mark(path: Path) -> dict:
    """What identifies an input: for a file its size and SHA-256, for a folder the same of every file in it."""
    path = Path(path)
    if path.is_file():
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(1 << 20), b""):
                h.update(block)
        return {"name": path.name, "bytes": path.stat().st_size, "sha256": h.hexdigest()}
    if path.is_dir():
        rows, total = [], 0
        for f in sorted(p for p in path.rglob("*") if p.is_file())[:5000]:
            st = f.stat()
            total += st.st_size
            rows.append(f"{f.relative_to(path).as_posix()}|{st.st_size}|{int(st.st_mtime)}")
        return {"name": path.name, "files": len(rows), "bytes": total,
                "fingerprint": hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()}
    return {"name": path.name, "missing": True}


def coerce(tool: Tool, values: dict) -> dict:
    """The inputs as the tool takes them: defaults filled in, numbers read, ranges and choices checked."""
    values = dict(values or {})
    unknown = sorted(set(values) - {p.key for p in tool.params})
    if unknown:
        raise ToolError(f"'{tool.key}' has no input called {unknown[0]!r}. Its inputs are: "
                        f"{', '.join(p.key for p in tool.params)}.")
    out = {}
    for p in tool.params:
        v = values.get(p.key)
        if isinstance(v, str):
            v = v.strip()
        if v in (None, ""):
            if p.required:
                raise ToolError(f"{p.label} is needed ({p.key}).")
            out[p.key] = p.default
            continue
        if p.kind in ("number", "integer"):
            try:
                v = float(str(v).replace(",", ".")) if p.kind == "number" else int(float(v))
            except ValueError:
                raise ToolError(f"{p.label} must be a number, not {v!r}.") from None
            if v != v or v in (float("inf"), float("-inf")):
                raise ToolError(f"{p.label} must be a number.")
            if p.low is not None and v < p.low or p.high is not None and v > p.high:
                span = f"between {p.low:g} and {p.high:g}" if p.low is not None and p.high is not None else \
                    f"at least {p.low:g}" if p.low is not None else f"at most {p.high:g}"
                raise ToolError(f"{p.label} must be {span}{' ' + p.unit if p.unit else ''}, not {v:g}.")
        elif p.kind == "bool":
            v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes", "on", "y")
        elif p.kind == "choice":
            can = _joined(p.choices, p.words, p.models) if p.models else {"choices": p.choices, "words": p.words or {}}
            if str(v) not in [str(c) for c in can["choices"]]:                       # given in the words of the screens
                v = next((c for c, w in can["words"].items() if w.lower() == str(v).lower()), v)
            if str(v) not in [str(c) for c in can["choices"]]:
                raise ToolError(f"{p.label} must be one of: {', '.join(str(c) for c in can['choices'])}; not {v!r}.")
            v = str(v)
        elif p.kind in ("file", "folder"):
            path = Path(str(v)).expanduser()
            if p.kind == "file" and not path.is_file():
                raise ToolError(f"{p.label}: the file was not found ({path}).")
            if p.kind == "folder" and not (path.is_dir() or (p.or_file and path.is_file())):
                raise ToolError(f"{p.label}: {'neither a folder nor a file was found there' if p.or_file else 'the folder was not found'} ({path}).")
            v = str(path.resolve())
        else:
            v = str(v)
        out[p.key] = v
    return out


def runs_home() -> Path:
    return Path.home() / "Bohemian Wind projects" / "Toolbox runs"


def _versions() -> dict:
    out = {"bohemian_wind": __version__, "python": platform.python_version()}
    for name in ("numpy", "pandas", "scipy", "py_wake", "floris", "foxes", "sklearn"):
        mod = sys.modules.get(name)
        if mod is not None and getattr(mod, "__version__", None):
            out[name] = str(mod.__version__)
        elif mod is not None:                             # FOXES gives its version only through its package record
            try:
                import importlib.metadata  # noqa: PLC0415
                out[name] = importlib.metadata.version(name)
            except Exception:  # noqa: BLE001
                pass
    return out


def _jsonable(obj):
    import numpy as np  # noqa: PLC0415
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        return None if obj != obj or obj in (float("inf"), float("-inf")) else float(obj)
    if isinstance(obj, np.integer):
        return int(obj)
    if isinstance(obj, np.bool_):
        return bool(obj)
    if isinstance(obj, np.ndarray):
        return _jsonable(obj.tolist())
    if isinstance(obj, Path):
        return str(obj)
    return obj


_REMARKS: contextvars.ContextVar = contextvars.ContextVar("remarks", default=None)


def remark(text: str) -> None:
    """Something the reader of a file has to tell the user: it joins the cautions of the run that is going on."""
    kept = _REMARKS.get()
    if kept is not None and text not in kept:
        kept.append(text)


def _out_of_reach(e: OSError) -> ToolError | None:
    """A file whose path is too long for Windows, said in words: Windows itself says that the file is not there."""
    for name in (getattr(e, "filename2", None), e.filename):
        if isinstance(name, (str, Path)) and paths.too_long(name):
            return ToolError(f"Windows could not reach {paths.shown(name)}{paths.too_long(name)}.")
    return None


def run(key: str, values: dict | None = None, out=None, log=print, example: bool = False, stop=None, reuse: bool = False, fill: bool = True, given: str = "", begins=None) -> dict:
    """Run a tool. Returns the record that is also written to <out>/run.json. stop: a function that says whether the
    user asked for a stop; solver programs then end at once, any other tool at the next line it writes to the log, and
    the folder of the run is taken away. reuse: a run of the project that was asked the very same serves again (standing.py):
    its record then says from which folder it was taken. fill: a cost tool in a project takes the project's own terms for what was not typed
    (economics/terms.py); a form on the screen has shown them already, and what stands empty there is empty. given: when somebody gave these
    inputs, for a run that an update makes anew. begins: called with the folder of the run when its inputs are read and the work itself begins.

    The tool's function gets (inputs, out_folder, log) and returns a dict that may hold: "headline" (one sentence),
    "tiles" [{"k", "v", "s"}], "tables" [{"title", "head", "rows", "note"}], "notes", "cautions", "files"
    [{"file", "what"}] (names inside the out folder), "images" [{"file", "alt"}], and "data" (the figures, for
    programs and assistants)."""
    tool = get(key)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out = Path(out).expanduser() if out else runs_home() / f"{tool.key}_{stamp}"
    mine, first = not out.exists(), not out.parent.exists()
    out.mkdir(parents=True, exist_ok=True)

    def say(m) -> None:
        if stop is not None and stop():
            raise Stopped
        log(m)
    if example:
        if not tool.example:
            raise ToolError(f"'{tool.key}' has no built-in example.")
        try:
            ex = tool.example(out / "example inputs") if callable(tool.example) else tool.example
        except OSError as e:
            words = _out_of_reach(e)
            if words is None:
                raise
            raise words from e
        values = {**ex, **(values or {})}
    elif fill:
        from ..economics import terms  # noqa: PLC0415
        values = terms.filled(tool.key, values or {})
    inputs = coerce(tool, values or {})
    from .. import standing  # noqa: PLC0415
    rests_on = None if example else standing.stamp(tool.key, inputs, out)             # before it starts: what it reads is what stands now
    marks = {p.key: file_mark(inputs[p.key]) for p in tool.params if p.kind in ("file", "folder") and inputs.get(p.key) and not (rests_on and p.key == "project")}
    t0 = time.time()
    asked = standing.question(tool.key, inputs, rests_on, tool.params)
    before = standing.answered(tool.key, asked, out) if reuse else None
    if before is not None:
        log(f"  {tool.title}: worked out before with the very same inputs, taken from there.")
        record = {**{k: v for k, v in before.items() if k != "given_at"}, "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), **({"given_at": given} if given else {}), "seconds": round(time.time() - t0, 2), "folder": str(out.resolve()), "inputs": inputs, "input_files": marks, standing.KEPT_AS: rests_on}
        (out / "run.json").write_text(jsonout.dumps(record, indent=1, default=str), encoding="utf-8")
        return record
    said: list = []
    token = _REMARKS.set(said)
    try:
        if begins is not None:
            begins(out)
        with stopping.heed(stop):
            result = tool.fn(inputs, out, say) or {}
        if stop is not None and stop():                          # a tool that went on without one of its models: stopped all the same
            raise Stopped
    except (RuntimeError, ValueError) as e:                      # a problem one of the program's own parts has put in words
        if stop is not None and stop():
            if mine:
                shutil.rmtree(out, ignore_errors=True)
                if first:                                        # nor is an empty "tools" left behind by the first tool of a project
                    with contextlib.suppress(OSError):
                        out.parent.rmdir()
            raise e if isinstance(e, Stopped) else Stopped from e
        home = type(e).__module__
        if isinstance(e, ToolError) or not home.startswith("bohemian_wind") or home == "bohemian_wind.project":
            raise
        raise ToolError(str(e)) from e
    except OSError as e:
        words = _out_of_reach(e)
        if words is None:
            raise
        raise words from e
    finally:
        _REMARKS.reset(token)
    if said:
        result["cautions"] = [*said, *(result.get("cautions") or [])]
    from .. import models  # noqa: PLC0415
    used = result.pop("models_used", None) or []
    found = models.versions(only=set(used)) if used else {}
    record = {"tool": tool.key, "title": tool.title, "method": methods.number(tool.key), "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"), **({"given_at": given} if given else {}),
              "seconds": round(time.time() - t0, 2), "folder": str(out.resolve()), "example": bool(example), "inputs": inputs, "input_files": marks,
              "versions": _versions(), "models": {m: found.get(m, "") for m in used},
              "label": tool.label, "notice": APP_NOTICE, **({standing.KEPT_AS: rests_on, "question": asked} if rests_on else {}), "result": _jsonable(result)}
    record["result_mark"] = standing.result_mark(record["result"])
    (out / "run.json").write_text(jsonout.dumps(record, indent=1, default=str), encoding="utf-8")
    return record


def is_example(record: dict) -> bool:
    """Whether a run was made on a tool's invented data: it is never taken for a project's own run. A record from
    before this was written down is known by where its inputs stand."""
    return bool(record.get("example")) or any("example inputs" in str(v).replace("\\", "/").split("/") for v in (record.get("inputs") or {}).values())


def text(record: dict) -> str:
    """A run's result for a console or an assistant."""
    r, out = record["result"], [f"{record['title']}  ({record['seconds']:g} s)"]
    if r.get("headline"):
        out.append(r["headline"])
    for t in r.get("tiles") or []:
        out.append(f"  {t['k']}: {t['v']}" + (f"  ({t['s']})" if t.get("s") else ""))
    for tab in r.get("tables") or []:
        out.append("")
        out.append(tab.get("title") or "")
        rows = [[str(c) for c in tab["head"]]] + [["" if c is None else str(c) for c in row] for row in tab["rows"][:60]]
        widths = [max(len(row[i]) for row in rows if i < len(row)) for i in range(len(rows[0]))]
        for row in rows:
            out.append("  " + "  ".join(c.ljust(w) for c, w in zip(row, widths)).rstrip())
        if len(tab["rows"]) > 60:
            out.append(f"  ... {len(tab['rows']) - 60} more rows in the files")
        if tab.get("note"):
            out.append("  " + tab["note"])
    for c in r.get("cautions") or []:
        out.append(f"CHECK: {c}")
    for n in r.get("notes") or []:
        out.append(f"Note: {n}")
    if r.get("files"):
        out.append("")
        out.append(f"Files in {record['folder']}:")
        out += [f"  {f['file']}: {f['what']}" for f in r["files"]]
    out.append("")
    out.append(record["notice"])
    return "\n".join(out)


def main(argv=None) -> int:
    argv = list(argv or [])
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    try:
        if cmd == "list":
            if "--json" in rest:                       # for other programs: every tool with its inputs
                print(jsonout.dumps({"tools": [t.describe() for t in tools()], "notice": APP_NOTICE}, indent=1, default=str))
                return 0
            ws = None
            for t in tools():
                if t.workspace != ws:
                    ws = t.workspace
                    print(f"\n{ws}")
                print(f"  {t.key:<18} {t.title}: {t.summary}")
            print(f"\nbohemian-wind tool describe KEY shows a tool's inputs.\n{APP_NOTICE}")
            return 0
        if cmd == "describe":
            t = get(next((r for r in rest if not r.startswith("--")), ""))
            if "--json" in rest:
                print(jsonout.dumps(t.describe(), indent=1, default=str))
                return 0
            print(f"{t.title} ({t.key}), {t.workspace}\n{t.summary}\nGives: {t.gives}\n\nInputs")
            for p in t.params:
                extra = ", ".join(x for x in ("needed" if p.required else "", f"default {p.default}" if p.default not in (None, "") else "",
                                              p.unit, "one of " + "/".join(str(c) for c in p.choices) if p.choices else "") if x)
                print(f"  --{p.key:<20} {p.label}" + (f" ({extra})" if extra else "") + "".join(f"\n{'':25}{c}: {w}" for c, w in (p.words or {}).items()) + (f"\n{'':25}{p.help}" if p.help else ""))
            if t.example:
                print(f"\nTry it with invented data: bohemian-wind tool run {t.key} --example")
            return 0
        if cmd == "run":
            if not rest:
                raise ToolError("Name the tool: bohemian-wind tool run KEY --input value ...")
            key, vals, out, as_json, example, i = rest[0], {}, None, False, False, 1
            while i < len(rest):
                a = rest[i]
                if a == "--json":
                    as_json = True
                elif a == "--example":
                    example = True
                elif a.startswith("--") and "=" in a:
                    k, v = a[2:].split("=", 1)
                    vals[k.replace("-", "_")] = v
                elif a.startswith("--"):
                    k = a[2:].replace("-", "_")
                    nxt = rest[i + 1] if i + 1 < len(rest) and not re.match(r"^--[A-Za-z]", rest[i + 1]) else None
                    if nxt is None:
                        vals[k] = "true"
                    else:
                        vals[k] = nxt
                        i += 1
                else:
                    raise ToolError(f"Did not understand {a!r}: inputs are given as --name value.")
                i += 1
            out = vals.pop("out", None)
            rec = run(key, vals, out=out, log=(lambda m: print(m, file=sys.stderr, flush=True)) if as_json else
                      (lambda m: print(m, flush=True)), example=example)
            print(jsonout.dumps(rec, indent=1, default=str) if as_json else "\n" + text(rec))
            return 0
        raise ToolError(f"Unknown command {cmd!r}: use list, describe or run.")
    except (ToolError, RuntimeError, ValueError, OSError) as e:
        print(f"ERROR: {e}", file=sys.stderr, flush=True)
        return 2
