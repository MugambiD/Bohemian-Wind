"""Bohemian Wind as a tool for an AI assistant: a small server for the Model Context Protocol (MCP).

    bohemian-wind mcp

The assistant starts this program on your own computer and talks to it through its standard input and output,
one JSON-RPC message a line. Nothing listens on the network and nothing is sent anywhere by this server; a step
that downloads public data (reanalysis, terrain) does so exactly as it does from the application.

The assistant gets 21 tools: see the sixteen tasks a developer comes to do and what each opens, see what state a project
is in and where it stands in each task and module, run steps, read the results of a step, read the provenance record and
the assumptions, ask a question about the project, keep, list, restore and compare alternative layouts, write reports,
make the demo project, list and run the engineering tools of the toolbox (each runs on its own, without a project), and
read the model catalogue. Every figure comes from the same engine as in the application. The assistant can ask for a run
and read what came out; it cannot put a number into a result.

To connect it, name the command in the assistant's list of MCP servers, for example:

    {"mcpServers": {"bohemian-wind": {"command": "bohemian-wind", "args": ["mcp"]}}}
"""
from __future__ import annotations

import json
import sys

from . import APP_NOTICE, __version__, jsonout

PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_TEXT = 60_000          # characters of a result handed to the assistant at once

_FOLDER = {"type": "string", "description": "The project folder (the one that holds project.json)."}
TOOLS = [
    {"name": "project_status",
     "description": "The state of a Bohemian Wind project: its name, each of its calculations with its status (done, out of "
                    "date, ready, waiting), when it ran and why it is out of date, and the same for every tool that has run in it. Start here.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER}, "required": ["folder"]}},
    {"name": "run_steps",
     "description": "Run steps of a project, in order: data, longterm, map, layout, environment, pack (default: all six). "
                    "Returns the log of the run. A wind map with CFD can take hours.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "steps": {"type": "array", "items": {"type": "string"}}},
                     "required": ["folder"]}},
    {"name": "get_results",
     "description": "The stored result of one step as JSON (long lists are cut short): data, longterm, map, layout, "
                    "environment or pack.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "step": {"type": "string"}}, "required": ["folder", "step"]}},
    {"name": "get_provenance",
     "description": "The provenance record of a project: program version, settings, marks of the input files, methods and "
                    "main figures of every step.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER}, "required": ["folder"]}},
    {"name": "list_layouts", "description": "The alternative layouts kept in a project, with turbines and net P50.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER}, "required": ["folder"]}},
    {"name": "save_layout", "description": "Keep the project's present layout (and its screening, when up to date) under a name.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "name": {"type": "string"}}, "required": ["folder", "name"]}},
    {"name": "compare_layouts",
     "description": "Set two kept layouts against each other: energy, wake loss, cost of energy, homes affected, turbines moved, "
                    "turbine by turbine, with warnings when the two did not rest on the same inputs.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "a": {"type": "string"}, "b": {"type": "string"}},
                     "required": ["folder", "a", "b"]}},
    {"name": "scenarios",
     "description": "Every kept scenario (layout) of a project side by side: parent, changes, turbines, MW, net P50, homes over the "
                    "noise level, which one is in use, and the drafts not yet run.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER}, "required": ["folder"]}},
    {"name": "new_scenario",
     "description": "A new scenario from a kept one, with turbines removed (remove: [\"T07\"]) or moved (moves: [{id, east, north}] in "
                    "metres). The base stays as it was; Layout and energy then takes the new positions as given and must be run.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "base": {"type": "string"}, "new": {"type": "string"},
                                                      "remove": {"type": "array", "items": {"type": "string"}},
                                                      "moves": {"type": "array", "items": {"type": "object"}}},
                     "required": ["folder", "base", "new"]}},
    {"name": "restore_scenario",
     "description": "Make a kept scenario's completed run the project's result again, without running anything; the layout held "
                    "before is kept first if it was not.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "name": {"type": "string"}}, "required": ["folder", "name"]}},
    {"name": "project_overview",
     "description": "Where a project stands: layout and energy with their run and evidence label, the measurement campaign, land, "
                    "homes, data gaps, recent changes and the next investigation with its reason (fixed rules).",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER}, "required": ["folder"]}},
    {"name": "project_assumptions",
     "description": "Every assumption behind a project's steps, each said for what it is: the program's provisional starting value, "
                    "a value set in the project, a regulatory requirement or a measurement-validated value, with where it came from. "
                    "With mark and kind, says what one value is (a regulatory requirement or measurement-validated needs its source); "
                    "no value and no result changes.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "mark": {"type": "string", "description": "e.g. environment.noise_limit_dba"},
                                                      "kind": {"type": "string", "enum": ["engineering assumption", "regulatory requirement",
                                                                                         "user-defined", "measurement-validated"]},
                                                      "source": {"type": "string"}}, "required": ["folder"]}},
    {"name": "ask_bohemian",
     "description": "A question about a project answered from its completed runs, every figure with the run it comes from. It may "
                    "propose a scenario; it never runs one or changes a number. When a question fits two kinds it answers neither and returns "
                    "both under choices: ask again with the kind that was meant. It gives no verdict on compliance, approval or financing.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "question": {"type": "string"},
                                                      "kind": {"type": "string", "description": "One of the two kinds returned under choices, when the question was not clear."}},
                     "required": ["folder", "question"]}},
    {"name": "list_tasks",
     "description": "The sixteen tasks of the program, by workspace: what a developer comes to do, and the calculations, screens and tools of each at "
                    "three levels (guided, advanced, expert toolbox). With a project folder: where the project stands in each. A task is a door and "
                    "no step: none has to come before another. Start here to find the tool for a job.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER}}},
    {"name": "list_modules",
     "description": "The twelve modules of the program, by workspace (Explore, Measure, Design, Decide): the question each answers, "
                    "its calculations, screens, tools and reports, and what stays outside it. With a project folder: where the "
                    "project stands in each. No module has to come before another, and none gives a site score.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER}}},
    {"name": "list_workflows",
     "description": "The workflows by goal (the six tasks of the home screen, and the user's own choice): the modules each "
                    "touches, what it opens in them, and the report it ends with. With a project folder: the project's "
                    "workflow, where each item stands, and what 'Run workflow' would run.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER}}},
    {"name": "reports",
     "description": "The reports a project can have (site check record, wind resource analysis, measurements and data quality, "
                    "wind flow and model comparison, layout and energy estimate, environmental and permitting evidence, "
                    "scenario comparison, decision record, project summary, full project report): what each holds, whether "
                    "the calculations behind it are up to date and how many points are open. With create: write that one. "
                    "A report runs no calculation, and one whose calculations are out of date is held back. With details: who the "
                    "reports are from (the user's own name, never invented), kept in the project and on this computer.",
     "inputSchema": {"type": "object", "properties": {"folder": _FOLDER, "create": {"type": "string"},
                     "details": {"type": "object", "properties": {
                         "name": {"type": "string"}, "organisation": {"type": "string"}, "logo": {"type": "string", "description": "path of a PNG or JPEG"},
                         "prefix": {"type": "string"}, "footer": {"type": "string"}}}}, "required": ["folder"]}},
    {"name": "list_tools",
     "description": "The engineering tools that run on their own, without a project: mast analysis, noise, shadow flicker, "
                    "site check and more. Each with its inputs. A long list leaves out the help of the inputs seldom needed: name one tool "
                    "to see all of its inputs in full. Use run_tool to run one.",
     "inputSchema": {"type": "object", "properties": {"tool": {"type": "string", "description": "Key of one tool, to see it in full (optional)."}}}},
    {"name": "run_tool",
     "description": "Run one engineering tool (see list_tools) with named inputs; file inputs are paths on this computer. "
                    "Returns the result with the folder that holds its files and its record (inputs, file marks, versions). "
                    "Set example to true to run the tool on its built-in invented data.",
     "inputSchema": {"type": "object", "properties": {"tool": {"type": "string"}, "inputs": {"type": "object"},
                                                      "out": {"type": "string", "description": "Folder for the results (optional)."},
                                                      "example": {"type": "boolean"}}, "required": ["tool"]}},
    {"name": "list_models",
     "description": "The model catalogue: every flow, wake, noise, flicker and long-term model the program can run, with its "
                    "method, assumptions, licence, version, evidence label (Experimental, Calculation-verified, Measurement-validated, Recommended for a defined application) and "
                    "whether it is available on this computer.",
     "inputSchema": {"type": "object", "properties": {"family": {"type": "string"}}}},
    {"name": "create_demo",
     "description": "Create the demo project (invented data) in a new folder and run every step.",
     "inputSchema": {"type": "object", "properties": {"folder": {"type": "string", "description": "Folder to create it in."}},
                     "required": ["folder"]}},
]


def _short(obj, depth=0):
    """A result small enough to read: long lists keep their first items and say how many there were."""
    if isinstance(obj, dict):
        return {k: _short(v, depth + 1) for k, v in obj.items()}
    if isinstance(obj, list):
        keep = 40 if depth <= 1 else 12
        cut = [_short(v, depth + 1) for v in obj[:keep]]
        return cut + [f"... {len(obj) - keep} more"] if len(obj) > keep else cut
    return round(obj, 4) if isinstance(obj, float) else obj


def _tool_list(tools: list) -> str:
    """The tools as one whole answer. When they do not fit, the inputs seldom needed lose their help, then everything but their
    names, and last every input but its name: never cut off in the middle, and the answer says what was left out."""
    def text(rows, left_out=""):
        return jsonout.dumps({"tools": rows, **({"shortened": left_out + " Name one tool (tool) to see all of its inputs in full."} if left_out else {}), "notice": APP_NOTICE}, separators=(",", ":"), default=str)
    seldom = lambda f: [{**t, "params": [f(q) if q.get("advanced") else q for q in t["params"]]} for t in tools]      # noqa: E731
    for make in (lambda: text(tools), lambda: text(seldom(lambda q: {k: v for k, v in q.items() if k != "help"}), "The help of the inputs seldom needed is left out."),
                 lambda: text(seldom(lambda q: {"key": q["key"], "advanced": True}), "The inputs seldom needed are given by name alone."),
                 lambda: text([{**t, "params": [{"key": q["key"], **({"required": True} if q.get("required") else {})} for q in t["params"]]} for t in tools], "Inputs are given by name alone."),
                 lambda: text([{**{k: v for k, v in t.items() if k not in ("needs", "gives", "places", "file", "has_example")}, "params": [{"key": q["key"], **({"required": True} if q.get("required") else {})} for q in t["params"]]} for t in tools],
                              "Inputs are given by name alone, and what a tool needs and gives is left out.")):
        out = make()
        if len(out) <= MAX_TEXT:
            break
    return out


def _model_list(rows: list, one_family: bool) -> str:
    """The models as one whole answer: when they do not fit, what repeats from model to model is left out, then the long texts,
    and the answer says so. Never cut off in the middle."""
    repeats, long = ("label_meaning", "independent_review", "review", "conditions", "not_available_because", "family_name", "bundled"), ("inputs", "computing", "source", "licence", "assumptions")
    out = ""
    for drop, said in (((), ""), (repeats, ""), (repeats + long, "Inputs, assumptions, computing, licence and source are left out.")):
        kept = [{k: v for k, v in r.items() if k not in drop and not (drop and v in (None, "", False))} for r in rows]
        more = {"shortened": said + ("" if one_family else " Name one family (family) to see its models in full.")} if said else {}
        out = jsonout.dumps({"models": kept, **more, "notice": APP_NOTICE}, separators=(",", ":"), default=str)
        if len(out) <= MAX_TEXT:
            break
    return out


def call(name: str, args: dict) -> str:
    from . import provenance  # noqa: PLC0415
    from .project import STEP_NAMES, STEPS, Project  # noqa: PLC0415
    if name == "list_tools":
        from . import toolbox  # noqa: PLC0415
        # what a setting does not have is left out: the whole list then fits in one answer, whole
        tools = [{**t, "params": [{k: v for k, v in q.items() if v not in (None, "", [], (), False)} for q in t["params"]]} for t in ([t for t in toolbox.listing() if t["key"] == toolbox.get(str(args["tool"])).key] if args.get("tool") else toolbox.listing())]
        return _tool_list(tools)
    if name == "run_tool":
        from . import toolbox  # noqa: PLC0415
        lines: list = []
        rec = toolbox.run(str(args.get("tool") or ""), args.get("inputs") or {}, out=args.get("out") or None,
                          log=lines.append, example=bool(args.get("example")))
        return jsonout.dumps(_short(rec), indent=1, default=str)[:MAX_TEXT]
    if name == "list_tasks":
        from . import tasks  # noqa: PLC0415
        st = tasks.states(Project.open(str(args["folder"]))) if args.get("folder") else {}
        rows = [{**{k: r[k] for k in ("key", "number", "title", "workspace", "first", "why")}, "items": [{k: i[k] for k in ("key", "title", "text", "level")} for i in r["items"]],
                 **({"project": {k: st[r["key"]][k] for k in ("state", "text", "fact")}} if st else {})} for r in tasks.listing()]
        return jsonout.dumps({"tasks": rows, "levels": tasks.LEVEL_WORDS, "notice": APP_NOTICE}, separators=(",", ":"), default=str)[:MAX_TEXT]
    if name == "list_modules":
        from . import modules  # noqa: PLC0415
        st = modules.states(Project.open(str(args["folder"]))) if args.get("folder") else {}
        return jsonout.dumps({"modules": [{**r, **({"project": st[r["key"]]} if st else {})} for r in modules.listing()], "notice": APP_NOTICE}, indent=1, default=str)[:MAX_TEXT]
    if name == "list_workflows":
        from . import workflows  # noqa: PLC0415
        if args.get("folder"):
            return jsonout.dumps(_short(workflows.guide(Project.open(str(args["folder"])))), indent=1, default=str)[:MAX_TEXT]
        return jsonout.dumps({"workflows": workflows.listing(), "notice": APP_NOTICE}, indent=1, default=str)[:MAX_TEXT]
    if name == "list_models":
        from . import models  # noqa: PLC0415
        return _model_list(models.catalogue(args.get("family") or None), bool(args.get("family")))
    folder = str(args.get("folder") or "").strip()
    if not folder:
        raise ValueError("Give the project folder.")
    if name == "create_demo":
        from . import demo  # noqa: PLC0415
        lines: list = []
        project = demo.open_or_create(folder, log=lines.append)
        with project.reports_at_end(lines.append):
            for step in STEPS:
                lines.append(f"--- {step} ---")
                project.run(step, log=lines.append)
        return "\n".join(lines[-80:]) + f"\nDemo project ready in {project.folder}\n{APP_NOTICE}"
    project = Project.open(folder)
    if name == "project_status":
        memo: dict = {}
        steps = [{"step": s, "status": project.status(s, memo), "ran_at": (project.result(s) or {}).get("at"),
                  "out_of_date_because": project.stale_reason(s, memo)} for s in STEPS]
        from . import standing  # noqa: PLC0415
        tools = [{"tool": r["key"], "title": r["title"], "status": r["state"], "ran_at": r["at"], "out_of_date_because": " ".join(r["why"]) or None} for r in standing.listing(project) if r["kind"] == "tool"]
        return jsonout.dumps({"name": project.s.get("name"), "folder": str(project.folder), "program_version": __version__,
                           "steps": steps, "tools": tools, "notice": APP_NOTICE}, indent=1, default=str)
    if name == "run_steps":
        steps = [str(s) for s in (args.get("steps") or STEPS)]
        unknown = [s for s in steps if s not in STEPS]
        if unknown:
            raise ValueError(f"Unknown step {unknown[0]!r}. The steps are: {', '.join(STEPS)}.")
        lines = []
        with project.reports_at_end(lines.append):
            for step in steps:
                lines.append(f"--- {step} ---")
                project.run(step, log=lines.append)
        return "\n".join(lines)[-MAX_TEXT:] + f"\n{APP_NOTICE}"
    if name == "get_results":
        step = str(args.get("step") or "")
        if step not in STEPS:
            raise ValueError(f"Unknown step {step!r}. The steps are: {', '.join(STEPS)}.")
        res = project.result(step)
        if not res:
            return f"{STEP_NAMES[step]} has not been run in this project."
        memo = {}
        return jsonout.dumps({"step": step, "status": project.status(step, memo), "result": _short(res), "notice": APP_NOTICE},
                          indent=1, default=str)[:MAX_TEXT]
    if name in ("list_layouts", "save_layout", "compare_layouts"):
        from . import layouts  # noqa: PLC0415
        if name == "list_layouts":
            got = layouts.listing(project)
        elif name == "save_layout":
            got = {k: v for k, v in layouts.save(project, str(args.get("name") or "")).items() if k != "positions"}
        else:
            got = layouts.compare(project, str(args.get("a") or ""), str(args.get("b") or ""))
        return jsonout.dumps(_short(got), indent=1, default=str)[:MAX_TEXT]
    if name in ("scenarios", "new_scenario", "restore_scenario"):
        from . import layouts  # noqa: PLC0415
        if name == "scenarios":
            got = layouts.table(project)
        elif name == "new_scenario":
            got = layouts.new_scenario(project, str(args.get("base") or ""), str(args.get("new") or ""),
                                       [str(t) for t in args.get("remove") or []],
                                       [(str(m["id"]), float(m["east"]), float(m["north"])) for m in args.get("moves") or []])
        else:
            got = layouts.restore(project, str(args.get("name") or ""))
        return jsonout.dumps(_short(got), indent=1, default=str)[:MAX_TEXT]
    if name == "project_overview":
        from . import review  # noqa: PLC0415
        return jsonout.dumps(_short(review.overview(project)), indent=1, default=str)[:MAX_TEXT]
    if name == "project_assumptions":
        from . import assumptions  # noqa: PLC0415
        if args.get("mark"):
            return jsonout.dumps(assumptions.mark(project, str(args["mark"]), str(args.get("kind") or ""), str(args.get("source") or "")),
                              indent=1, default=str)[:MAX_TEXT]
        rows = assumptions.project_rows(project)
        return jsonout.dumps({"summary": assumptions.count_text(len(rows), sum(r["provisional"] for r in rows)), "rows": rows},
                          indent=1, default=str)[:MAX_TEXT]
    if name == "ask_bohemian":
        from . import assistant  # noqa: PLC0415
        return jsonout.dumps(assistant.ask(project, str(args.get("question") or ""), kind=str(args.get("kind") or "") or None), indent=1, default=str)[:MAX_TEXT]
    if name == "reports":
        from . import issuer, reporting  # noqa: PLC0415
        if isinstance(args.get("details"), dict):
            issuer.save(project, {k: v for k, v in args["details"].items() if k in (*issuer.FIELDS, "logo")})
        if args.get("create"):
            lines = []
            got = reporting.create(project, str(args["create"]), log=lines.append)
        else:
            got = reporting.status(project)
        return jsonout.dumps({"reports": _short(got), "prepared_by": issuer.who(issuer.details(project)), "notice": APP_NOTICE}, indent=1, default=str)[:MAX_TEXT]
    if name == "get_provenance":
        return jsonout.dumps(provenance.record(project), indent=1, default=str)[:MAX_TEXT]
    raise ValueError(f"Unknown tool {name!r}.")


def handle(msg: dict) -> dict | None:
    """The answer to one JSON-RPC message (None for a notification)."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:                                      # a notification: nothing to answer
        return None

    def ok(result):
        return {"jsonrpc": "2.0", "id": mid, "result": result}

    if method == "initialize":
        asked = params.get("protocolVersion")
        return ok({"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0], "capabilities": {"tools": {}},
                   "serverInfo": {"name": "bohemian-wind", "version": __version__},
                   "instructions": "Bohemian Wind runs on the user's own computer. Results are screening estimates: repeat "
                                   "the notice that comes with them, and never present them as bankable or accredited. Take "
                                   "every figure from the tools; do not work one out yourself."})
    if method == "ping":
        return ok({})
    if method == "tools/list":
        return ok({"tools": TOOLS})
    if method == "tools/call":
        try:
            text, bad = call(str(params.get("name")), params.get("arguments") or {}), False
        except Exception as e:  # noqa: BLE001  (the assistant is told what went wrong, in the tool's answer)
            text, bad = f"{type(e).__name__}: {e}", True
        return ok({"content": [{"type": "text", "text": text}], "isError": bad})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def main(stdin=None, stdout=None) -> int:
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    sys.stdout = sys.stderr                              # anything a step prints must not land among the messages
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            answer = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            answer = handle(msg) if isinstance(msg, dict) else {"jsonrpc": "2.0", "id": None,
                                                                "error": {"code": -32600, "message": "Invalid request"}}
        if answer is not None:
            stdout.write(jsonout.dumps(answer, default=str) + "\n")
            stdout.flush()
    return 0
