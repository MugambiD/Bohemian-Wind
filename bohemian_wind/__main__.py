"""Bohemian Wind from the command line.

    python -m bohemian_wind                      open the application in the browser
    python -m bohemian_wind app --port 8765      the same, with options (--no-browser, --project FOLDER)
    python -m bohemian_wind desktop              as an installed program: no console, one copy, its own window (--quit stops it)
    python -m bohemian_wind demo FOLDER          a demonstration on public data in FOLDER, every step run (--site, --invented)
    python -m bohemian_wind run FOLDER [STEP..]  run steps of a project (default: all six)
    python -m bohemian_wind update FOLDER        what is out of date and why, and all of it brought up to date in order (--list, --only KEY)
    python -m bohemian_wind workflows [FOLDER]   the workflows by goal, or where a project's workflow stands (run --workflow NAME)
    python -m bohemian_wind tasks [FOLDER]       the sixteen tasks and the tools of each by level, or where a project stands in them
    python -m bohemian_wind modules [FOLDER]     the twelve modules and what is in each, or where a project stands in them
    python -m bohemian_wind earlier FOLDER       the results a calculation had before it was run again
    python -m bohemian_wind reports FOLDER       the reports and where each stands; --create KEY writes one
    python -m bohemian_wind results FOLDER       what the project holds, as JSON: status and main figures of every step
    python -m bohemian_wind layout ...           scenarios: keep, make from another, restore, rename, compare (see: layout --help)
    python -m bohemian_wind overview FOLDER      where the project stands and the next investigation, with its reason
    python -m bohemian_wind ask FOLDER "..."     Ask Bohemian: a question answered from the project's completed runs
    python -m bohemian_wind assumptions FOLDER   every assumption behind the steps, said for what it is (--mark to say one is a rule)
    python -m bohemian_wind mcp                  serve the project tools to an AI assistant on this computer (see mcp.py)
    python -m bohemian_wind validate             run the validation cases with known answers and print the table
    python -m bohemian_wind bench                how long start-up, the demonstration's steps and the preview take here
    python -m bohemian_wind baseline ...         check a site baseline file, or make an empty one (see: baseline --help)
    python -m bohemian_wind restrictions ...     list, check or write out a project's restrictions register (see: restrictions --help)
    python -m bohemian_wind check FOLDER         daily intake, once: re-run step 1 if new logger files arrived
    python -m bohemian_wind watch FOLDER         daily intake, continuously (every --minutes, default 60)
    python -m bohemian_wind qc DATA_FOLDER ...   the data checks alone, on a folder of logger files (see: qc --help)
    python -m bohemian_wind DATA_FOLDER ...      the same: a folder given without a command is taken as "qc"
"""
from __future__ import annotations

import argparse
import os
import sys

from . import APP_NOTICE, __version__

COMMANDS = ("app", "desktop", "demo", "run", "results", "layout", "mcp", "validate", "baseline", "check", "watch", "qc", "models",
            "tool", "tools", "ask", "overview", "assumptions", "bench", "workflows", "tasks", "modules", "earlier", "reports", "cfd", "restrictions", "update")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    from . import pace
    pace.full()
    if not argv:
        argv = ["app"]
    if argv[0] not in COMMANDS and not argv[0].startswith("-") and os.path.exists(argv[0]):
        argv = ["qc", *argv]                 # how the data checks were started before the application existed
    if argv[0] == "qc":
        from .cli import main as qc_main
        return qc_main(argv[1:])
    if argv[0] == "desktop":
        from .app.desktop import main as desktop_main
        return desktop_main(argv[1:])
    if argv[0] == "layout":
        from .layouts import main as layout_main
        return layout_main(argv[1:])
    if argv[0] == "ask":
        from .assistant import main as ask_main
        return ask_main(argv[1:])
    if argv[0] == "overview":
        from .review import overview_main
        return overview_main(argv[1:])
    if argv[0] == "assumptions":
        from .assumptions import main as assumptions_main
        return assumptions_main(argv[1:])
    if argv[0] == "bench":
        from .bench import main as bench_main
        return bench_main(argv[1:])
    if argv[0] == "update":
        from .standing import main as update_main
        return update_main(argv[1:])
    if argv[0] == "workflows":
        from .workflows import main as workflows_main
        return workflows_main(argv[1:])
    if argv[0] == "tasks":
        from .tasks import main as tasks_main
        return tasks_main(argv[1:])
    if argv[0] == "modules":
        from .modules import main as modules_main
        return modules_main(argv[1:])
    if argv[0] == "restrictions":
        from .register import main as register_main
        return register_main(argv[1:])
    if argv[0] == "earlier":
        from .earlier import main as earlier_main
        return earlier_main(argv[1:])
    if argv[0] == "reports":
        from .reporting import main as reports_main
        return reports_main(argv[1:])
    if argv[0] == "cfd":
        from .flow.solvers import main as cfd_main
        return cfd_main(argv[1:])
    if argv[0] == "mcp":
        from .mcp import main as mcp_main
        return mcp_main()
    if argv[0] == "validate":
        from .validation import main as validation_main
        return validation_main(argv[1:])
    if argv[0] == "models":
        from .models import main as models_main
        return models_main(argv[1:])
    if argv[0] in ("tool", "tools"):
        from .toolbox import main as tool_main
        return tool_main(argv[1:])
    if argv[0] == "pilot":
        from .pilot import main as pilot_main
        return pilot_main(argv[1:])
    if argv[0] == "baseline":
        from .environment.baseline import main as baseline_main
        return baseline_main(argv[1:])
    ap = argparse.ArgumentParser(prog="bohemian-wind", description=f"Bohemian Wind v{__version__}. {APP_NOTICE}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("app", help="open the application")
    a.add_argument("--port", type=int, default=8765)
    a.add_argument("--no-browser", action="store_true")
    a.add_argument("--project", help="project folder to open")
    d = sub.add_parser("demo", help="create a demonstration on public data and run every step")
    d.add_argument("folder")
    d.add_argument("--site", default="pakistan-sujawal",
                   help="which demonstration: pakistan-sujawal, zambia-mpika, ethiopia-adigala, nepal-kagbeni or png-launakalana")
    d.add_argument("--invented", action="store_true", help="the invented site of earlier versions (Demo Ridge) instead")
    r = sub.add_parser("run", help="run steps of a project")
    r.add_argument("folder")
    r.add_argument("steps", nargs="*")
    r.add_argument("--workflow", default=None, help="run only the calculations this workflow needs that are missing or out of date "
                   "(explore, measure, flow, farm, impact, compare, own); see: bohemian-wind workflows")
    o = sub.add_parser("results", help="status and main figures of every step, as JSON")
    o.add_argument("folder")
    c = sub.add_parser("check", help="daily intake, once")
    c.add_argument("folder")
    c.add_argument("--force", action="store_true", help="run the checks even if no file changed")
    w = sub.add_parser("watch", help="daily intake, continuously")
    w.add_argument("folder")
    w.add_argument("--minutes", type=float, default=60.0)
    args = ap.parse_args(argv)

    from .project import STEPS, Project, ProjectError
    say = lambda m: print(m, flush=True)  # noqa: E731
    try:
        if args.cmd == "app":
            from .app.server import serve
            server, running, _ = serve(args.port, open_browser=not args.no_browser, project=args.project)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                print("Stopped.")
            finally:
                running.close()                  # a run that is going on is stopped first: no solver outlives the program
            return 0
        if args.cmd == "demo":
            from . import demo, demos
            project = demo.open_or_create(args.folder, log=say) if args.invented else demos.open_or_create(args.site, args.folder, log=say)
            with project.reports_at_end(say):
                for step in STEPS:
                    say(f"--- {step} ---")
                    project.run(step, log=say)
            say(f"Demo project ready in {project.folder}")
            return 0
        project = Project.open(args.folder)
        if project.mended:                       # a calculation that the program's end had cut off was put back: say it first
            say(project.mended)
        if args.cmd == "run" and args.workflow:
            from . import workflows
            ran = workflows.run(project, args.workflow, log=say)
            say("Ran: " + (", ".join(ran) or "nothing, every calculation of this workflow is up to date") + ".")
            return 0
        if args.cmd == "run":
            with project.reports_at_end(say):
                for step in (args.steps or STEPS):
                    say(f"--- {step} ---")
                    project.run(step, log=say)
            return 0
        if args.cmd == "results":
            import json
            from . import provenance
            print(json.dumps(provenance.record(project), indent=1, default=str))
            return 0
        from .intake import watch
        if args.cmd == "check":
            st = watch.check_once(project, log=say, force=args.force)
            say(f"{st['state']}: {st['message']}")
            return 0 if st["state"] == "ok" else 1
        watch.watch(project, minutes=args.minutes, log=say)
        return 0
    except ProjectError as e:
        print(f"ERROR: {e}", file=sys.stderr, flush=True)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
