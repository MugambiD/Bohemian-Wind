"""The Bohemian Wind application: a small web server on this computer and the page it serves.

It listens on 127.0.0.1 only. Every request to the programming interface must carry the session token that the
page receives when it loads, and the Host header must be this computer: another website open in the browser can
neither read data from the application nor start a run. Nothing is sent anywhere except the downloads the user asks
for (docs/privacy.md lists them).
"""
from __future__ import annotations

import contextlib
import functools
import hashlib
import json
import mimetypes
import os
import re
import shutil
import secrets
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path

from .. import APP_NOTICE, __version__, aside, background, earlier, jsonout, modules, standing, stopping, tasks
from ..project import CANCELLED, STEPS, Project, ProjectError, RunCancelled, describe
from ..questions import KINDS
from . import loading
from .early import Server, bind

STATIC = Path(__file__).resolve().parent / "static"
CONFIG = Path.home() / ".bohemian-wind" / "config.json"


def load_config() -> dict:
    """The program's own settings on this computer: the recent projects and the optional local model."""
    try:
        got = json.loads(CONFIG.read_text(encoding="utf-8"))
        return got if isinstance(got, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def save_config(**changes) -> None:
    try:
        cfg = load_config()
        cfg.update(changes)
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    except OSError:
        pass
TYPES = {".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "text/javascript; charset=utf-8",
         ".json": "application/json; charset=utf-8", ".geojson": "application/geo+json; charset=utf-8",
         ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml", ".ico": "image/x-icon",
         ".woff2": "font/woff2", ".csv": "text/csv; charset=utf-8", ".txt": "text/plain; charset=utf-8",
         ".log": "text/plain; charset=utf-8", ".kml": "application/vnd.google-earth.kml+xml",
         ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
         ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         ".kmz": "application/vnd.google-earth.kmz", ".pdf": "application/pdf", ".zip": "application/zip",
         ".md": "text/markdown; charset=utf-8"}
# the page asks no other server for anything: the background of a map, when the user switches one on, is fetched by the program (background.py)
CSP = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'"
PICKER = r'''
import sys, tkinter as tk
from tkinter import filedialog
kind, title, start = sys.argv[1], sys.argv[2], sys.argv[3]
root = tk.Tk(); root.withdraw()
try:
    root.attributes("-topmost", True)
except Exception:
    pass
if kind == "folder":
    p = filedialog.askdirectory(title=title, initialdir=start or None, mustexist=True, parent=root)
else:
    p = filedialog.askopenfilename(title=title, initialdir=start or None, parent=root)
sys.stdout.write(p or "")
'''


def projects_home() -> Path:
    """Where new projects and the demo go unless another folder is chosen."""
    docs = Path.home() / "Documents"
    return (docs if docs.is_dir() else Path.home()) / "Bohemian Wind" / "projects"


def error_kind(e: BaseException) -> str:
    """What sort of trouble stopped a run, so that the screen can say what is missing and how to go on:
    "import" (the files could not be read), "terrain" (no terrain for the area), "no_homes" (none in the project), "noise_input" (no sound power),
    or "" for anything else."""
    seen = e
    for _ in range(6):
        if seen is None:
            break
        name = type(seen).__name__
        if name == "IntakeError":
            return "import"
        if name == "NoHomes":
            return "no_homes"
        if name == "TerrainError":
            return "terrain"
        seen = seen.__cause__ or seen.__context__
    return "noise_input" if str(e).startswith("Sound power level") else ""


class Job:
    def __init__(self, steps: list):
        self.id = secrets.token_hex(6)
        self.steps, self.current, self.status = steps, None, "running"
        self.log, self.error, self.done = [], "", []
        self.kind = ""                               # the sort of error, where the screen has a way on for it (error_kind)
        self.started = time.time()
        self.finished = None
        self.halt = threading.Event()                # set by "Stop": the run ends at the next place it looks
        self.tool, self.result = None, None          # a toolbox run: the tool's key and, when done, its record
        self.kept = ""                               # what of a tool's inputs the project keeps from now on, in words
        self.update = False                          # whether it brings up to date what is out of date, one result after the other
        self.long = ("layout", "desk", "buildings", "compare")      # the calculations that can take minutes; the wind map too, by CFD

    def say(self, msg: str) -> None:
        self.log.append(str(msg))

    def titles(self) -> list:
        """What this run works through, in the words of the screens."""
        return [modules.title(s) for s in self.steps]

    def title(self) -> str:
        """What it is at now."""
        return modules.title(self.current or self.steps[0])

    def may_take_long(self) -> bool:
        """Whether it is worth a question when the last window is closed in the middle: a calculation that is the last of its run and
        done in moments is not."""
        return bool(self.tool) or (self.current or self.steps[0]) in self.long or len(self.done) + 1 < len(self.steps)

    def view(self, since: int = 0) -> dict:
        return {"id": self.id, "steps": self.steps, "titles": self.titles(), "stopping": self.halt.is_set() and self.status == "running",
                "current": self.current, "status": self.status, "error": self.error,
                "kind": self.kind,
                "done": self.done, "update": self.update, "kept": self.kept, "log": self.log[since:], "log_total": len(self.log),
                "seconds": round((self.finished or time.time()) - self.started, 1), "tool": self.tool,
                "result": self.result if self.status == "done" else None}


def _step(row: dict) -> str:
    """A row of what is out of date (standing.plan) as a step of a run."""
    return row["key"] if row["kind"] == "calc" else f"tool:{row['key']}"


def project_id(folder) -> str:
    """The short name a window calls its project by: the same folder always gives the same one."""
    return hashlib.sha256(os.path.normcase(str(Path(folder).resolve())).encode("utf-8")).hexdigest()[:12]


class OtherProject(ProjectError):
    """A window asked for something on a project that is not the open one: another window opened or closed one."""


class App:
    def __init__(self):
        self.token = secrets.token_urlsafe(24)
        self.copy = secrets.token_hex(6)             # what tells this copy of the program from another one at the same address (/ping)
        self.project: Project | None = None
        self.gate = threading.RLock()                # held while a request is matched to its project and carried out
        self.folders: dict = {}                      # project id -> folder, of the projects opened since the start
        self.jobs: dict = {}
        self.lock = threading.Lock()                 # one piece of work on the project at a time
        self.watch_stop: threading.Event | None = None
        self.watch_log: list = []
        self.pages: dict = {}                        # the windows that are open: page id -> when last heard from
        self.had_page = False
        self.empty_since: float | None = None        # when the last window was closed
        self.stop = threading.Event()                # set to end the application (the installed start watches it)
        self.left: list = []                         # what was found, and put in order, of an earlier copy that ended in the middle of a CFD run or of a calculation
        self.tidied = threading.Event()
        self.tidied.set()                            # nothing to wait for until tidy() is asked for
        self.asks = False                            # the installed start asks what is to become of a run when its window is closed
        self.background = background.Background(lambda: load_config(), lambda **k: save_config(**k))      # what stands behind the maps on this computer

    # ---------- which project a window means ----------

    def match(self, asked: str | None, changes: bool) -> None:
        """Every window says with each request which project it shows. A request for another project than the open one
        is refused, so that nothing typed in one window reaches the project of another."""
        now = project_id(self.project.folder) if self.project else ""
        if asked is None:
            if changes:
                raise ProjectError("The page is out of date. Reload it.")
            return
        if asked == now or (not asked and not changes):
            return
        if self.project:
            raise OtherProject(f"Another window opened {self.project.s['name']}. Nothing was changed in it from here.")
        raise OtherProject("Another window closed the project. Nothing was changed.")

    @contextlib.contextmanager
    def alone(self):
        """One change at a time. A report being written holds it for a while: the next one is told, and does not hang."""
        if not self.gate.acquire(timeout=5):
            raise ProjectError("The program is still at work on the last request (a report takes up to a minute). Try again in a moment.")
        try:
            yield
        finally:
            self.gate.release()

    def other(self) -> dict:
        """What the window that was refused can offer: the project that is open now, if any."""
        return {"name": self.project.s["name"], "folder": str(self.project.folder)} if self.project else {}

    # ---------- windows: the installed start stops the application when the last one is closed ----------

    def seen(self, page: str | None) -> None:
        if page:
            self.pages[str(page)[:64]] = time.time()
            self.had_page, self.empty_since = True, None

    def bye(self, page: str | None) -> dict:
        self.pages.pop(str(page or "")[:64], None)
        if not self.pages:
            self.empty_since = time.time()
        return {"ok": True}

    def closed_for(self) -> float | None:
        """Seconds since the last window was closed. None while one is open, and before the first one has loaded."""
        if self.pages or not self.had_page or self.empty_since is None:
            return None
        return time.time() - self.empty_since

    def quit(self) -> dict:
        self.stop.set()
        return {"ok": True}

    def seen_left(self) -> dict:
        """The user has read what the start found of an earlier copy: it is not said again."""
        self.left = []
        return {"ok": True}

    # ---------- recent projects ----------

    VIEWS = ("home", "overview", "scenarios", "compare", "sitemap", "data", "longterm", "map", "layout", "environment", "pack", "reports",
             *(f"mod:{k}" for k in modules.KEYS))
    FORMER_VIEWS = {"pack": "reports", "overview": "home"}      # pages of earlier versions, and where a project last left there opens

    def _stored(self) -> list:
        try:
            items = json.loads(CONFIG.read_text(encoding="utf-8")).get("recent", [])
        except (OSError, json.JSONDecodeError):
            items = []
        return [r for r in items if isinstance(r, dict) and r.get("folder") and (Path(r["folder"]) / "project.json").is_file()][:8]

    def _store_recent(self, items: list) -> None:
        save_config(recent=items[:8])

    @staticmethod
    def _preview(folder: str) -> str | None:
        """The picture that helps a returning user recognise a site: the layout over the wind map, else the wind map.
        Read from project.json; only a file inside the project folder."""
        try:
            res = json.loads((Path(folder) / "project.json").read_text(encoding="utf-8")).get("results") or {}
        except (OSError, json.JSONDecodeError):
            return None
        for rel in ((res.get("layout") or {}).get("map_print"), (res.get("map") or {}).get("map_print")):
            if rel:
                f = (Path(folder) / rel).resolve()
                if f.is_file() and Path(folder).resolve() in f.parents:
                    return str(f)
        return None

    def recent(self) -> list:
        """Recent projects, newest first: where the user left each one, how far it has got and whether there is a
        map to show for it."""
        out = []
        for i, r in enumerate(self._stored()):
            try:
                res = json.loads((Path(r["folder"]) / "project.json").read_text(encoding="utf-8")).get("results") or {}
            except (OSError, json.JSONDecodeError):
                res = {}
            out.append({"folder": r["folder"], "name": r.get("name") or Path(r["folder"]).name, "index": i,
                        "last_view": self.FORMER_VIEWS.get(r.get("last_view"), r.get("last_view") if r.get("last_view") in self.VIEWS else "home"),
                        "opened": r.get("opened"), "steps_done": sum(1 for s in STEPS if res.get(s)),
                        "calcs_run": sum(1 for s in STEPS if s != "pack" and res.get(s)),
                        "preview": self._preview(r["folder"]) is not None})
        return out

    def remember(self) -> None:
        if not self.project:
            return
        old = next((r for r in self._stored() if r["folder"] == str(self.project.folder)), {})
        items = [r for r in self._stored() if r["folder"] != str(self.project.folder)]
        items.insert(0, {"folder": str(self.project.folder), "name": self.project.s["name"],
                         "last_view": old.get("last_view", "home"), "opened": f"{datetime.now():%Y-%m-%d %H:%M}"})
        self._store_recent(items)

    def set_view(self, body: dict) -> dict:
        """Where the user is in the open project, so that the next opening lands there."""
        view = str(body.get("view") or "")
        if self.project and view in self.VIEWS:
            items = self._stored()
            for r in items:
                if r["folder"] == str(self.project.folder):
                    r["last_view"] = view
            self._store_recent(items)
        return {"ok": True}

    # ---------- state ----------

    def state(self) -> dict:
        from ..intake import watch  # noqa: PLC0415
        self.refresh_from_disk()
        self.tidied.wait(20)
        run = self.running()
        running = run.view(len(run.log)) if run else None
        from ..intake import ACCEPTED  # noqa: PLC0415
        from .. import demos, mapdata, workflows  # noqa: PLC0415
        from ..flow.solvers import from_outside  # noqa: PLC0415
        out = {"app": dict(describe(), projects_home=str(projects_home()), stop_outside=from_outside(), asks_on_close=self.asks, background=self.background.short(), formats=ACCEPTED, assistant_model=load_config().get("assistant_model"), ask_kinds=[[k.name, k.says] for k in KINDS],
                           reloaded_at=getattr(self, "reloaded_at", None), demos=demos.catalogue(), modules=modules.listing(), tasks=tasks.listing(), jobs=tasks.jobs(), levels=tasks.LEVEL_WORDS, workflows=workflows.listing(),
                           workflow_items=[{"key": k, "title": v[0], "kind": v[1], "module": modules.of(k)} for k, v in workflows.ITEMS.items()]),
               "recent": self.recent(),
               "project": None, "job": running, "left": self.left}
        if self.project:
            out["project"] = self.project.state()
            out["project"]["id"] = project_id(self.project.folder)
            out["project"]["held"] = self.project.held_words()
            out["project"]["map_mark"] = mapdata.mark(self.project)
            st = watch.load_status(self.project)
            st["watching"] = bool(self.watch_stop and not self.watch_stop.is_set())
            out["project"]["intake"] = st
            from .. import layouts  # noqa: PLC0415
            out["project"]["scenarios"] = layouts.table(self.project)
            out["project"]["lineup"] = self.latest_tool_run("model_lineup")
            out["project"]["workflow"] = workflows.guide(self.project)
            out["project"]["modules"] = modules.states(self.project)
            out["project"]["tasks"] = tasks.states(self.project)
            out["project"]["behind"] = standing.behind(self.project)
            out["project"]["inputs"] = sorted({*workflows.from_project(self.project), *(out["project"]["terms"].keys() - {"terms", "years"})})
            out["project"]["earlier"] = earlier.listing(self.project)
            out["project"]["layouts"] = {"kept": layouts.listing(self.project), "sets": layouts.sets(self.project),
                                         "compare": getattr(self, "compare", None) if getattr(self, "compare_for", None) == str(self.project.folder) else None}
        return out

    # ---------- projects ----------

    def set_project(self, project: Project | None) -> None:
        self.stop_watch()
        self.project = project
        if project:
            self.folders[project_id(project.folder)] = project.folder
            self.say_mended(project)
        self.remember()
        if project and project.s["data"].get("watch"):
            self.start_watch()

    @staticmethod
    def folder_for(name: str, into=None) -> dict:
        """Where a new project goes: {"folder", "there"}. It gets a folder of its own name inside the one chosen, or inside the folder
        for projects. A folder of that very name with nothing in it is the project's own already. there: a project stands there."""
        from ..folders import safe_name  # noqa: PLC0415
        own, into = safe_name(name), str(into or "").strip()
        base = Path(into).expanduser() if into else projects_home()
        if into and not base.is_absolute():
            raise ProjectError(f"Give the whole path of the folder to save in, not {into!r}. Browse chooses one.")
        if (base / "project.json").is_file():
            raise ProjectError(f"{base} is a project itself. Choose the folder that holds your projects.")
        f = base if into and base.name.casefold() == own.casefold() and not (base.is_dir() and any(base.iterdir())) else base / own
        return {"folder": str(f), "there": (f / "project.json").is_file()}

    def project_action(self, body: dict) -> dict:
        action = body.get("action")
        if self.busy():
            raise ProjectError("A run is in progress. Wait for it to finish.")
        if action == "new":
            folder = (body.get("folder") or "").strip()
            name = (body.get("name") or "").strip()
            if not name:
                raise ProjectError("Give the project a name.")
            if not folder:
                folder = self.folder_for(name, body.get("into"))["folder"]
            self.set_project(Project.create(folder, name, body.get("lat"), body.get("lon"), body.get("elevation_m")))
            if body.get("workflow"):                # a project started from a home card takes that card's workflow
                from .. import workflows  # noqa: PLC0415
                workflows.choose(self.project, str(body["workflow"]))
        elif action == "open":
            self.set_project(Project.open((body.get("folder") or "").strip()))
        elif action == "demo":
            from .. import demo, demos  # noqa: PLC0415
            key = (body.get("site") or "").strip()
            if key:                                 # one of the demonstrations on real public measurements
                meta = demos.site(key)
                safe = "".join(c if c.isalnum() or c in " -_()," else "_" for c in meta["name"]).strip()
                self.set_project(demos.open_or_create(key, projects_home() / f"Demo - {safe}"))
            else:                                   # the invented site of earlier versions, kept for those who use it
                self.set_project(demo.open_or_create(projects_home() / "Demo Ridge"))
        elif action == "job":                       # one of the jobs of the first page: a small project of its own, and what has to run in it
            try:
                p, runs, shows = tasks.begin(projects_home(), str(body.get("job") or ""), body.get("given") or {})
            except tasks.TaskError as e:
                raise ProjectError(str(e)) from e
            self.set_project(p)
            return {**self.state(), "begin": {"runs": list(runs), "shows": shows}}
        elif action == "close":
            self.set_project(None)
        else:
            raise ProjectError("Unknown action.")
        return self.state()

    def say_mended(self, project: Project) -> None:
        """Opening a project put a calculation back that the program's end had cut off, or found its files at a new place: the page says so, once."""
        for text in (project.mended, project.moved):
            if text:
                self.left = [*self.left, text]
        project.mended, project.moved = None, ""

    def need_project(self) -> Project:
        if not self.project:
            raise ProjectError("Open or create a project first.")
        self.refresh_from_disk()
        return self.project

    def refresh_from_disk(self) -> bool:
        """When another program wrote the project (a run from QGIS or from the command line), take its file as it now
        is, so that this window neither shows an older state nor saves it over the other program's work. Not while a
        run of this window holds the project: that run is the one writing."""
        p = self.project
        if p is None or self.busy() or not (p.held or p.changed_on_disk()):
            return False
        if not self.lock.acquire(timeout=0.3):
            return False
        try:
            if p.held and not p.changed_on_disk():          # its own file is closed to us: ask for it once more
                p.settle()
                return False
            p.reload()
            self.say_mended(p)
            self.reloaded_at = datetime.now().strftime("%H:%M:%S")
        except ProjectError:
            return False
        finally:
            self.lock.release()
        return True

    # ---------- runs ----------

    def halt(self) -> dict:
        """Ask the run that is going on to stop. Solvers end at once; a calculation or a tool ends at the next place it looks, within
        seconds. What it had written is put back or taken away, so the last completed result and its files stay as they were."""
        job = self.running()
        if job is None:
            raise ProjectError("Nothing is running.")
        if not job.halt.is_set():
            job.halt.set()
            job.say("Stopping ...")
        return job.view()

    def close(self, seconds: float = 10.0) -> None:
        """The program ends: a run that is going on is stopped first, so that none of its solvers outlives the program and what it had
        written is put back."""
        job = self.running()
        if job is None:
            return
        job.halt.set()
        t = time.time()
        while job.status == "running" and time.time() - t < seconds:
            time.sleep(0.05)

    def running(self) -> Job | None:
        """The run that is going on, if there is one."""
        return next((j for j in list(self.jobs.values()) if j.status == "running"), None)

    def tidy(self) -> None:
        """What a copy that ended in the middle of a CFD run left behind is ended and taken away; the page says so."""
        try:
            from ..flow import solvers  # noqa: PLC0415
            self.left = [*self.left, *solvers.tidy()]     # beside what opening a project has put in order meanwhile
        except Exception:  # noqa: BLE001  (a clean-up must never keep the program from starting)
            traceback.print_exc()
        finally:
            self.tidied.set()
        self.background.tidy()                       # the kept pictures of the street map stay within their size
        with contextlib.suppress(Exception):         # what the first page of a project needs is brought in while its user still looks for the project
            import matplotlib.path  # noqa: PLC0415
            from .. import comparison, landstates, mapdata  # noqa: F401, PLC0415
            from ..economics import record  # noqa: F401, PLC0415
            from ..environment import baseline  # noqa: F401, PLC0415

    def busy(self) -> bool:
        return self.running() is not None

    def run_workflow(self, body: dict) -> dict:
        """Run the workflow's calculations that are missing or out of date, in order; never a report."""
        from .. import workflows  # noqa: PLC0415
        project = self.need_project()
        try:
            steps = workflows.todo(project, str(body.get("workflow") or workflows.chosen(project)), again=bool(body.get("again")))
        except workflows.WorkflowError as e:
            raise ProjectError(str(e)) from e
        if not steps:
            raise ProjectError("Every calculation of this workflow is up to date. Create a report, or run it again from the menu.")
        if body.get("buildings") and "layout" in steps:       # the user was asked: homes first, then the turbines
            steps = ["buildings", *steps]
        return self.start(steps)

    def create_report(self, body: dict) -> dict:
        """Write one report now; it runs no calculation and holds back what is out of date."""
        from .. import reporting  # noqa: PLC0415
        if self.busy():
            raise ProjectError("A run is in progress. Wait for it to finish.")
        project = self.need_project()
        with self.lock:
            try:
                made = reporting.create(project, str(body.get("key") or ""), log=lambda m: None)
            except reporting.ReportError as e:
                raise ProjectError(str(e)) from e
        return {"made": made, "reports": reporting.status(project), "state": self.state()}

    def report_details(self) -> dict:
        """Who this project's reports are from: the fields, whether there is a logo, and the preparer in words."""
        from .. import issuer  # noqa: PLC0415
        d = issuer.details(self.need_project())
        return {**{k: d[k] for k in issuer.FIELDS}, "logo": bool(d["logo"]), "who": issuer.who(d), "named": issuer.named(d)}

    def save_report_details(self, body: dict) -> dict:
        """Keep them in the project and on this computer. They go nowhere else, and no calculation reads them."""
        from .. import issuer  # noqa: PLC0415
        project = self.need_project()
        values = {k: body[k] for k in (*issuer.FIELDS, "logo") if k in body}
        with self.lock:
            try:
                issuer.save(project, values)
            except issuer.IssuerError as e:
                raise ProjectError(str(e)) from e
        return {"details": self.report_details(), "state": self.state()}

    def set_workflow(self, body: dict) -> dict:
        from .. import workflows  # noqa: PLC0415
        project = self.need_project()
        try:
            workflows.choose(project, str(body.get("workflow") or ""), body.get("steps"))
        except workflows.WorkflowError as e:
            raise ProjectError(str(e)) from e
        return self.state()

    def update(self, body: dict) -> dict:
        """Brings what is out of date up to date, in the order in which one result rests on the other. A long calculation runs when it is named."""
        rows, also = standing.plan(self.need_project()), [str(k) for k in body.get("also") or []]
        go = standing.chosen(rows, also)
        steps = [_step(r) for r in go]
        if not steps:
            raise ProjectError("Nothing is out of date." if not rows else "What is out of date takes long: tick what is to run.")
        return self.start(steps, update=True, also=also, rows=go)

    def start(self, steps: list, update: bool = False, also=(), rows=()) -> dict:
        project = self.need_project()
        steps = [s for s in steps if s in Project.RUNNERS or s == "compare" or s.startswith("tool:")]   # the six steps, the buildings, the model comparison, a tool that is brought up to date
        if not steps:
            raise ProjectError("Nothing to run.")
        if self.busy():
            raise ProjectError("A run is already in progress. Wait for it to finish.")
        from .. import toolbox, workflows  # noqa: PLC0415
        rows, helper = aside.begin(project, list(rows))
        steps = [_step(r) for r in rows] if helper else steps
        job = Job(steps)
        job.update = update
        if project.s["map"].get("engine") == "cfd":
            job.long += ("map",)
        self.jobs = {job.id: job}                    # keep only the latest

        def work():
            with self.lock, stopping.heed(job.halt.is_set):
                project.halt, project.reports_with_runs = job.halt.is_set, False       # a run calculates; a report is made on the Reports page
                end, failed, ran, once_more = {"status": "done"}, [], [], update
                todo, second = list(steps), helper
                with project.reports_at_end(job.say), helper or contextlib.nullcontext():
                    while todo:
                        step = todo.pop(0)
                        if second:
                            second.when(r["key"] for r in rows[:steps.index(step)])
                        if job.halt.is_set():        # asked for in the moment an earlier calculation of this run finished
                            end = {"status": "error", "kind": "cancelled", "error": f"The run was stopped after {modules.title(job.done[-1])}. What had finished is kept, and nothing more was started."
                                   if job.done else "The run was stopped before it began."}
                            break
                        job.current = step
                        try:
                            if step == "compare":          # the model comparison, run as one of a workflow's calculations
                                workflows.run_one(project, "compare", log=job.say)
                            elif step.startswith("tool:"):
                                by = second.bring if second and step[5:] == aside.KEY else functools.partial(standing.bring, key=step[5:])
                                ran += [step[5:]] if by(project, log=job.say, stop=job.halt.is_set) else []
                            elif update:
                                ran += [step] if standing.bring(project, step, log=job.say) else []
                            else:
                                project.run(step, log=job.say)
                            job.done.append(step)
                        except (toolbox.ToolError, workflows.WorkflowError) as e:       # the others do not wait for it: what rests on it says so
                            job.say(f"  {modules.title(step)}: {e}")
                            failed.append(f"{modules.title(step)}: {e}")
                        except ProjectError as e:
                            end = {"status": "error", "error": str(e), "kind": "cancelled" if isinstance(e, RunCancelled) else error_kind(e)}
                            if isinstance(e, RunCancelled):
                                if str(e) == CANCELLED:             # the page puts the calculation's name before it, and says after it what stands
                                    end["error"] = "Stopped before it was finished, so it left no new result."
                                if job.done:
                                    end["error"] += f" What this run had finished before it is kept: {', '.join(modules.title(s) for s in job.done)}."
                            break
                        except Exception as e:  # noqa: BLE001  (shown to the user with the details kept in the log)
                            job.say(traceback.format_exc())
                            end = {"status": "error", "error": f"Something went wrong in this step ({type(e).__name__}: {e}). The details are in the working log."}
                            break
                        if once_more and not todo and not failed:          # what this update itself has put out of date: a layout that counts the loss of its own cables
                            once_more, second, todo = False, None, [_step(r) for r in standing.once_more(project, ran, also=also)]
                            job.steps = job.steps + todo
                if failed and end["status"] == "done":
                    end = {"status": "error", "error": f"{len(job.done)} of {len(steps)} were brought up to date. What could not run: " + " ".join(failed)}
                project.halt = None
                for k in sorted(end, key=lambda k: k == "status"):          # the status last: whoever sees it finds the rest in place
                    setattr(job, k, end[k])
                job.current, job.finished = None, time.time()

        threading.Thread(target=work, daemon=True).start()
        return job.view()

    # ---------- the toolbox ----------

    def tool_roots(self) -> list:
        from .. import toolbox  # noqa: PLC0415
        return [toolbox.runs_home()] + ([self.project.folder / "tools"] if self.project else [])

    def tools(self) -> dict:
        """The tools with their inputs, at once: from the list made with the program."""
        from .. import toolbox  # noqa: PLC0415
        return {"tools": toolbox.listing(), "workspaces": list(toolbox.WORKSPACES)}

    def tools_more(self) -> dict:
        """What takes longer to find out: the models with what is on this computer, and the latest runs (newest first)."""
        from .. import models  # noqa: PLC0415
        recent = []
        for root in self.tool_roots():
            if root.is_dir():
                for d in root.iterdir():
                    f = d / "run.json"
                    if f.is_file():
                        try:
                            r = json.loads(f.read_text(encoding="utf-8"))
                            recent.append({"folder": str(d), "tool": r.get("tool"), "title": r.get("title"), "at": r.get("at"),
                                           "headline": (r.get("result") or {}).get("headline") or ""})
                        except (OSError, ValueError):
                            continue
        recent.sort(key=lambda r: r["at"] or "", reverse=True)
        return {"models": models.catalogue(), "refused_models": models.refused(), "recent": recent[:15]}

    def tool_run(self, body: dict, alone: bool = False) -> dict:
        """alone: the window shows no project, so the run is kept with the tools' own runs, whatever another window has open."""
        from .. import toolbox  # noqa: PLC0415
        if self.busy():
            raise ProjectError("A run is in progress. Wait for it to finish.")
        try:
            tool = toolbox.get(str(body.get("key") or ""))
            example = bool(body.get("example"))
            values = {k: v for k, v in (body.get("values") or {}).items() if v not in (None, "")}
            if not example:
                toolbox.coerce(tool, values)                  # a missing or wrong input is said at once, not in the log
        except toolbox.ToolError as e:
            raise ProjectError(str(e)) from e
        out = None
        kept = {} if example or alone else self._terms_given(tool.key, values)
        if self.project and not example:              # a run on invented data is kept with the tools' own runs, never in the project
            out = None if alone else self.project.folder / "tools" / f"{tool.key}_{time.strftime('%Y%m%d-%H%M%S')}"
        job = Job([f"tool:{tool.key}"])
        job.tool = tool.key
        if kept:
            from ..economics import terms  # noqa: PLC0415
            job.kept = f"Kept for the whole project, under Project economics. {terms.in_words(kept)}."
            job.say(job.kept)
        self.jobs = {job.id: job}

        def work():
            job.current = job.steps[0]
            try:
                job.result = toolbox.run(tool.key, values, out=out, log=job.say, example=example, stop=job.halt.is_set, fill=False)
                job.done.append(job.steps[0])
                job.status = "done"
            except toolbox.Stopped as e:
                job.error, job.kind, job.status = str(e), "cancelled", "error"
            except (toolbox.ToolError, ProjectError) as e:
                job.error, job.kind, job.status = str(e), error_kind(e), "error"
            except Exception as e:  # noqa: BLE001
                job.say(traceback.format_exc())
                if isinstance(e, (RuntimeError, ValueError)) and str(e):
                    job.error = str(e)
                else:
                    job.error = f"Something went wrong ({type(e).__name__}: {e}). The details are in the working log."
                job.status = "error"
            job.current, job.finished = None, time.time()

        threading.Thread(target=work, daemon=True).start()
        return job.view()

    def _terms_given(self, key: str, values: dict) -> dict:
        """The first value that somebody gives for an economic term becomes the project's own (economics/terms.py): no other tool has to be told."""
        from ..economics import terms  # noqa: PLC0415
        here = values.get("project")
        if not self.project or not here or Path(str(here)).resolve() != self.project.folder.resolve():
            return {}
        new = terms.adopted(self.project, key, values)
        if new:
            with self.lock:
                self.project.update(terms.SECTION, new)
        return new

    def cost(self) -> dict:
        """The one record of the cost of the project's layout (economics/record.py)."""
        from ..economics import record  # noqa: PLC0415
        return {"record": record.of(self.need_project())}

    def again(self, key: str) -> dict:
        from .. import workflows  # noqa: PLC0415
        try:
            return workflows.again(self.need_project(), key)
        except workflows.WorkflowError as e:
            raise ProjectError(str(e)) from e

    def latest_tool_run(self, key: str) -> dict | None:
        """The newest record of a tool run inside the open project (the model comparison view shows it)."""
        from .. import workflows  # noqa: PLC0415
        return workflows.latest_tool_run(self.project, key) if self.project else None

    def tool_record(self, body: dict) -> dict:
        """The record of an earlier run, from its folder."""
        folder = Path(str(body.get("folder") or ""))
        if not any(folder.resolve().is_relative_to(r.resolve()) for r in self.tool_roots() if r.is_dir()) or not (folder / "run.json").is_file():
            raise ProjectError("That run was not found.")
        from .. import places  # noqa: PLC0415
        rec = places.at_home(json.loads((folder / "run.json").read_text(encoding="utf-8")), folder)
        if self.project and folder.resolve().is_relative_to(self.project.folder.resolve()) and not rec.get("example"):
            rec["out_of_date"] = standing.now(self.project).why(rec)
        return rec

    def set_background(self, body: dict) -> dict:
        """The user's choice of what stands behind the maps, kept for this computer."""
        return self.background.choose(body)

    def tool_map(self, body: dict, alone: bool = False) -> dict:
        """The map of a tool: of the run in "folder", or of what stands in its form ("values")."""
        from .. import mapdata, toolbox  # noqa: PLC0415
        rec = self.tool_record(body) if body.get("folder") else None
        try:
            key = toolbox.get(str((rec or {}).get("tool") or body.get("key") or "")).key
        except toolbox.ToolError as e:
            raise ProjectError(str(e)) from e
        return mapdata.tool_map(key, body.get("values") or {}, rec, None if alone else self.project)

    # ---------- daily intake ----------

    def start_watch(self) -> None:
        from ..intake import watch  # noqa: PLC0415
        project = self.need_project()
        self.stop_watch()
        stop = threading.Event()
        self.watch_stop = stop
        minutes = float(project.s["data"].get("watch_minutes") or 60)

        def say(msg):
            self.watch_log.append(f"{datetime.now():%H:%M} {msg}")
            del self.watch_log[:-200]

        threading.Thread(target=watch.watch, kwargs={"project": project, "minutes": minutes, "stop": stop, "log": say,
                                                     "lock": self.lock}, daemon=True).start()

    def stop_watch(self) -> None:
        if self.watch_stop:
            self.watch_stop.set()
        self.watch_stop = None

    def set_watch(self, body: dict) -> dict:
        project = self.need_project()
        on = bool(body.get("on"))
        vals = {"watch": on}
        if body.get("minutes") not in (None, ""):
            vals["watch_minutes"] = max(5.0, min(1440.0, float(body["minutes"])))
        if body.get("stale_hours") not in (None, ""):
            vals["stale_hours"] = max(1.0, min(24.0 * 60, float(body["stale_hours"])))
        project.update("data", vals)
        if on:
            if not project.s["data"].get("folder"):
                project.update("data", {"watch": False})
                raise ProjectError("Choose the data folder first.")
            self.start_watch()
        else:
            self.stop_watch()
        return self.state()

    def sitemap_action(self, body: dict) -> dict:
        """What the site map saves: turbines moved on it, or a boundary drawn on it."""
        from .. import sitemap  # noqa: PLC0415
        p = self.need_project()
        if self.busy():
            raise ProjectError("A step is running. Wait for it to finish, then save.")
        try:
            if body.get("action") == "turbines":
                was = p.s["layout"].get("positions_file") or ""
                saved = sitemap.save_turbines(p, body.get("turbines") or [], far=str(body.get("far") or ""))
                if saved.get("file"):                       # remembered while the program runs, so the move can be taken back
                    self.map_before = {"folder": str(p.folder), "positions_file": was, "saved": saved["file"], "settings": saved.pop("settings_before", None)}
            elif body.get("action") == "widen":             # a layout that left turbines out: search radius and map go out to them
                far = [{"id": q["name"], "km": q["dist_mast_km"]} for q in (p.result("layout") or {}).get("beyond_radius") or []]
                w = sitemap.wider(p, far) if far else None
                if w is None:
                    raise ProjectError("No turbine is left out of the layout." if not far else "The farthest turbine stands more than 30 km from the mast, and the program looks no farther.")
                sitemap.widen(p, w["to_km"])
                saved = {"widened_to_km": w["to_km"], "map": w["map"]}
            elif body.get("action") == "restore":
                b = getattr(self, "map_before", None)
                if not b or b["folder"] != str(p.folder) or (p.s["layout"].get("positions_file") or "") != b["saved"]:
                    raise ProjectError("There is no move from the map to take back: the positions the layout uses were set another way.")
                p.update("layout", {"positions_file": b["positions_file"]})
                was = b.get("settings") or {}
                if was and p.status("map") == "stale":          # the wider map has not run: its settings go back with the move
                    p.update("map", was["map"])
                    p.update("layout", was["layout"])
                saved, self.map_before = {"restored": b["positions_file"] or "the layout as the program placed it"}, None
            elif body.get("action") == "boundary":
                saved = sitemap.save_boundary(p, body.get("ring") or [])
            else:
                raise ProjectError("The map sent something the application does not know.")
        except sitemap.SiteMapError as e:
            raise ProjectError(str(e)) from e
        return {"saved": saved, "state": self.state()}

    def preview(self, body: dict) -> dict:
        """What moving the turbines would do, estimated in a moment from the last completed run (bohemian_wind.preview).
        Nothing is saved and no result changes. It answers while a run is going on, too."""
        from .. import preview  # noqa: PLC0415
        p = self.need_project()
        lay = p.result("layout")
        key = (str(p.folder), (lay or {}).get("at"))
        try:
            ctx = getattr(self, "_preview_ctx", None)
            if ctx is None or (ctx.folder, ctx.at) != key:
                ctx = self._preview_ctx = preview.Context(p)
            out = preview.estimate(ctx, body.get("turbines") or [], p)
        except preview.PreviewError as e:
            raise ProjectError(str(e)) from e
        out["rev"] = body.get("rev")
        out["layout_out_of_date"] = bool(p.stale_reason("layout"))
        return out

    def mark_assumption(self, body: dict) -> dict:
        """Say what one of the project's values is (a regulatory requirement with its source, and so on). No value changes."""
        from .. import assumptions  # noqa: PLC0415
        out = {}

        def fn(p):
            try:
                out["row"] = assumptions.mark(p, str(body.get("path") or ""), str(body.get("kind") or ""), str(body.get("source") or ""))
            except assumptions.AssumptionError as e:
                raise ProjectError(str(e)) from e
        state = self.change(fn)
        return {"row": out["row"], "state": state}

    def ask(self, body: dict) -> dict:
        """Ask Bohemian (bohemian_wind.assistant): an answer from the project's completed runs. It reads only: a
        proposal it makes is approved on the screen and goes through layout_action like any other change."""
        from .. import assistant  # noqa: PLC0415
        p = self.need_project()
        model = load_config().get("assistant_model") or None
        try:
            before = body.get("before") if isinstance(body.get("before"), dict) else None        # the panel's own memory of the last question; nothing of it is kept here
            return assistant.ask(p, str(body.get("question") or ""), model if (model or {}).get("url") else None, before, str(body.get("kind") or "") or None)
        except assistant.AskError as e:
            raise ProjectError(str(e)) from e
        except OSError as e:
            raise ProjectError(f"The local model did not answer ({e}). Questions are still recognised by their words; "
                               "check the model's address in the settings, or clear it.") from e

    def set_assistant(self, body: dict) -> dict:
        """The optional local model for Ask Bohemian: an address on this computer only, or none."""
        url, name = str(body.get("url") or "").strip(), str(body.get("name") or "").strip()
        if url:
            host = urllib.parse.urlsplit(url).hostname or ""
            if host not in ("localhost", "127.0.0.1", "::1"):
                raise ProjectError("Only a model on this computer can be used (an address starting http://localhost or "
                                   "http://127.0.0.1): nothing about the project leaves it.")
        save_config(assistant_model={"url": url, "name": name} if url else None)
        return {"ok": True, "assistant_model": load_config().get("assistant_model")}

    def layout_action(self, body: dict) -> dict:
        """Keep, copy, change, use and compare alternative layouts (bohemian_wind.layouts)."""
        from .. import layouts  # noqa: PLC0415
        action = str(body.get("action") or "")

        def do(p):
            try:
                if action == "save":
                    layouts.save(p, str(body.get("name") or ""))
                elif action == "duplicate":
                    layouts.duplicate(p, str(body.get("name") or ""), str(body.get("new") or ""))
                elif action == "move":
                    layouts.move(p, str(body.get("name") or ""), str(body.get("turbine") or ""),
                                 float(body.get("east") or 0.0), float(body.get("north") or 0.0))
                    if p.s["layout"].get("positions_file") == f"{layouts.FOLDER}/{layouts._slug(str(body.get('name')))}.geojson":
                        p.save()
                elif action == "use":
                    layouts.use(p, str(body.get("name") or ""))
                elif action == "design":
                    layouts.design_again(p)
                elif action == "new":
                    layouts.new_scenario(p, str(body.get("base") or ""), str(body.get("new") or ""),
                                         [str(t) for t in body.get("remove") or []],
                                         [(str(m["id"]), float(m["east"]), float(m["north"])) for m in body.get("moves") or []])
                elif action == "keep_and_remove":
                    base = layouts.current(p)
                    if base is None:                                   # the layout the project holds is kept first, as the parent
                        base = str(body.get("base_name") or "").strip() or ("Original layout" if not layouts.listing(p)
                                                                             else f"Layout of {p.result('layout')['at'][:16]}")
                        layouts.save(p, base)
                    layouts.new_scenario(p, base, str(body.get("new") or ""), [str(t) for t in body.get("remove") or []])
                elif action == "restore":
                    self.restored = layouts.restore(p, str(body.get("name") or ""), keep_first=body.get("keep_first") is not False)
                elif action == "delete":
                    layouts.delete(p, str(body.get("name") or ""))
                elif action == "rename":
                    layouts.rename(p, str(body.get("name") or ""), str(body.get("new") or ""))
                elif action == "choose":                               # the one that the developer has chosen: a mark, no figure changes
                    from .. import comparison  # noqa: PLC0415
                    comparison.choose(p, str(body.get("name") or ""), body.get("on") is not False)
                elif action == "compare":
                    self.compare = layouts.write_comparison(p, str(body.get("a") or ""), str(body.get("b") or ""))
                    self.compare_for = str(p.folder)
                else:
                    raise ProjectError(f"Unknown layout action: {action}")
            except (layouts.LayoutError, ValueError) as e:
                raise ProjectError(str(e)) from e
        return self.change(do)

    def before_restoring(self, name: str) -> dict:
        """What restoring this scenario changes besides the positions: the question that comes before it."""
        from .. import layouts  # noqa: PLC0415
        try:
            return layouts.before_restoring(self.need_project(), name)
        except (layouts.LayoutError, ValueError, OSError) as e:
            raise ProjectError(str(e)) from e

    def baseline_action(self, body: dict) -> dict:
        """The site baseline: an empty one to fill in, the demo's example, or the buffer of a category."""
        action = str(body.get("action") or "")
        made = {}

        def do(p):
            if action in ("template", "example"):
                made["file"] = p.baseline_template(example=action == "example")
            elif action == "buffer":
                p.set_baseline_buffer(str(body.get("key") or ""), body.get("value"))
            else:
                raise ProjectError(f"Unknown baseline action: {action}")
        out = self.change(do)
        if made:
            out["made"] = made["file"]
        return out

    # ---------- the baseline assessment ----------

    def study(self) -> dict:
        """The page of the baseline assessment: what there is to start from, the assessment as it stands, and the lists its forms need."""
        from .. import assumptions, baselines, environment_page  # noqa: PLC0415
        from ..environment import baseline, baseline_study  # noqa: PLC0415
        p = self.need_project()
        own = p.distances(2)

        def kept(c) -> str:
            """What the program keeps round a feature of this category that is added without a distance."""
            if own.get(c.key) not in (None, ""):
                return f"{float(own[c.key]):,.0f} m, your own distance"
            if c.key in baseline.ASK_FIRST and own.start.get(c.key) is not None:
                return f"{own.start[c.key]:,.0f} m, the working value of the earlier format"
            return baseline.start_text(c.key)
        out = {"stamp": self.study_stamp(), "has": bool(p.s["layout"].get("baseline_file")), "boundary": bool(p.s["layout"].get("boundary_file")), "kept": baselines.settings(p),
               "categories": [{"key": c.key, "label": c.label, "group": c.group, "kinds": c.kinds, "default": kept(c), "ask": baseline_study.WHO.get(c.key, "") if kept(c) == "not known: ask" else "", "nobuild": c.nobuild, "receptor": c.receptor, "note": c.note}
                              for c in baseline.CATEGORIES],
               "sources": [n for n, _ in baseline.SOURCES if n != "Other"], "tenure": list(baseline.TENURE), "asked": list(baseline.ASKED), "roles": baseline_study.ROLES, "kinds": list(assumptions.KINDS),
               "profiles": [], "history": [{k: v for k, v in h.items() if k != "written"} for h in baselines.history(p)], "assessment": None, "why": ""}
        try:
            out["profiles"] = [{"key": q["key"], "name": q["name"], "country": q.get("country", ""), "n": sum(1 for k in q["values"] if k.startswith(assumptions.DISTANCE))} for q in assumptions.profiles()]
        except assumptions.AssumptionError as e:
            out["profile_trouble"] = str(e)
        if out["has"]:
            try:
                out["assessment"], _, b = baselines.assessment(p)
                out["page"] = environment_page.build(p, out["assessment"], b)
                # what a stated distance can be tied to: everything but the thousands of single buildings that have no name
                centre = baseline.middle(b)
                out["places"] = [{"id": i.id, "name": i.name, "label": baseline.BY_KEY[i.category].label, "where": baseline.whereabouts(b, i, centre)}
                                 for i in [i for i in b.items if i.name or i.category not in ("building_unknown", "building", "house")][:600]]
            except ProjectError as e:
                out["why"] = str(e)
        return out

    def study_stamp(self) -> str:
        from .. import mapdata  # noqa: PLC0415
        return mapdata.mark(self.project) if self.project else ""

    def study_action(self, body: dict) -> dict:
        """A change to the baseline or to what is kept beside it: the state of the program, and a word on what was done."""
        from .. import baselines as B, environment_page  # noqa: PLC0415
        what, said = str(body.get("action") or ""), {}
        d = body.get("values") if isinstance(body.get("values"), dict) else {}
        does = {
            "add": lambda p: B.add_feature(p, d), "area": lambda p: B.draw_area(p, d.get("ring") or []), "field": B.start_field,
            "mark": lambda p: B.mark(p, d.get("marks") or [], str(d.get("by") or ""), str(d.get("date") or "")), "not-found-out": B.take_not_found_out,
            "stated": lambda p: B.add_stated(p, d), "stated-drop": lambda p: B.drop_stated(p, str(d.get("id") or "")),
            "say": lambda p: B.say(p, str(d.get("key") or ""), str(d.get("state") or ""), str(d.get("by") or ""), str(d.get("date") or ""), str(d.get("note") or "")),
            "ask": lambda p: B.ask(p, str(d.get("key") or ""), str(d.get("state") or ""), str(d.get("who") or ""), str(d.get("note") or "")),
            "tenure": lambda p: B.tenure(p, str(d.get("id") or ""), str(d.get("tenure") or ""), str(d.get("agree") or ""), str(d.get("asked") or "not asked")),
            "distance": lambda p: B.set_distance(p, str(d.get("key") or ""), d.get("value"), str(d.get("kind") or ""), str(d.get("source") or "")),
            "profile": lambda p: B.use_profile(p, str(d.get("key") or "")), "profile-keep": lambda p: B.keep_profile(p, str(d.get("name") or ""), str(d.get("country") or "")),
            "study-km": lambda p: B.set_study_km(p, d.get("km")), "write": environment_page.write_all,
        }

        def do(p):
            if what in does:
                said["did"] = does[what](p)
                return
            known, said["did"] = environment_page.actions(p, what, d)
            if not known:
                raise ProjectError(f"The page sent something the program does not know: {what or 'nothing'}.")
        state = self.change(do)
        return {"state": state, "did": said.get("did")}

    def study_look(self, body: dict) -> dict:
        """What one constraint costs, or a page of the features. Nothing in the project changes."""
        from .. import baselines as B  # noqa: PLC0415
        p, what = self.need_project(), str(body.get("what") or "")
        if what == "take-out":
            return B.take_out(p, str(body.get("key") or ""), shape=True)
        if what == "try":
            return B.try_value(p, str(body.get("key") or ""), str(body.get("value") or ""), shape=True)
        if what == "energy":
            return B.energy_without(p, str(body.get("key") or ""), log=lambda m: None)
        if what == "features":
            b = B.assessment(p)[2]
            return B.features_of(b, str(body.get("text") or ""), str(body.get("category") or ""), str(body.get("status") or ""), int(body.get("start") or 0), min(int(body.get("most") or 100), 500))
        raise ProjectError("The page asked for something the program does not know.")

    def change(self, fn) -> dict:
        """A settings change: refused while a run or a data check holds the project."""
        if self.busy() or not self.lock.acquire(timeout=0.3):
            raise ProjectError("The project is busy (a run or a data check is in progress). Try again in a moment.")
        try:
            fn(self.need_project())
        finally:
            self.lock.release()
        return self.state()

    # ---------- small services ----------

    def terrain_action(self, body: dict) -> dict:
        """A terrain tile the user already has, copied into the project. Nothing is downloaded here."""
        from .. import terrain  # noqa: PLC0415
        project = self.need_project()
        if self.busy():
            raise ProjectError("A run is in progress. Wait for it to finish.")
        src = Path(str(body.get("path") or "").strip())
        if not re.fullmatch(r"[NSns]\d{2}[EWew]\d{3}\.hgt", src.name):
            raise ProjectError("Choose an SRTM terrain tile, unzipped and named like N00E036.hgt.")
        if not src.is_file():
            raise ProjectError(f"Not found: {src}")
        try:
            terrain.read_hgt(src)
        except terrain.TerrainError as e:
            raise ProjectError(str(e)) from e
        dest = project.path("terrain", "tiles", "x").parent / (src.stem.upper() + ".hgt")
        if src.resolve() != dest.resolve():
            shutil.copyfile(src, dest)
        return {"tile": dest.stem, "state": self.state()}

    def pick(self, body: dict) -> dict:
        kind = "folder" if body.get("kind") == "folder" else "file"
        start = body.get("start") or (str(self.project.folder) if self.project else str(Path.home()))
        try:
            r = subprocess.run([sys.executable, "-c", PICKER, kind, str(body.get("title") or "Choose"), start],  # noqa: S603
                               capture_output=True, text=True, timeout=900)
        except (OSError, subprocess.TimeoutExpired) as e:
            return {"path": None, "error": f"The file window could not be opened ({e}). Type or paste the path instead."}
        if r.returncode != 0:
            return {"path": None, "error": "The file window is not available on this computer. Type or paste the path instead."}
        return {"path": r.stdout.strip() or None}

    def found(self, body: dict) -> dict:
        """The user has shown where a file is now that the project names and nobody found (places.show)."""
        from .. import places  # noqa: PLC0415
        out: dict = {}

        def do(p):
            out.update(places.show(p, str(body.get("path") or ""), str(body.get("now") or ""), bool(body.get("anyway"))))
        state = self.change(do)
        return {**out, "state": state}

    def reveal(self, body: dict) -> dict:
        if body.get("tool_folder"):              # the folder of a toolbox run
            target = Path(str(body["tool_folder"])).resolve()
            if not any(target.is_relative_to(r.resolve()) for r in self.tool_roots() if r.is_dir()) or not target.is_dir():
                raise ProjectError("That run was not found.")
        else:
            project = self.need_project()
            target = (project.folder / str(body.get("path") or "")).resolve()
            if not target.is_relative_to(project.folder.resolve()) or not target.exists():
                raise ProjectError("That file is not in the project folder.")
        try:
            if sys.platform.startswith("win"):
                os.startfile(str(target))  # noqa: S606
            else:
                subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(target)])  # noqa: S603, S607
        except OSError as e:
            raise ProjectError(f"Could not open {target} ({e}).") from e
        return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    app: App = None            # set by serve()
    port: int = 0
    server_version = "BohemianWind"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):   # quiet: the application has its own working log
        pass

    # ---------- plumbing ----------

    def _send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        try:
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)
        except ConnectionError:                 # the window was closed or has asked for something else since: nobody waits for this answer
            self.close_connection = True

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, jsonout.dumps(obj, default=str).encode("utf-8"), TYPES[".json"])

    def _fail(self, code: int, message: str) -> None:
        self._json({"error": message}, code)

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in (f"127.0.0.1:{self.port}", f"localhost:{self.port}")

    def _authorised(self) -> bool:
        return secrets.compare_digest(self.headers.get("X-BW-Token") or "", self.app.token)

    def _file(self, path: Path, root: Path) -> None:
        try:
            full = path.resolve()
            if not full.is_relative_to(root.resolve()) or not full.is_file():
                raise FileNotFoundError
            body = full.read_bytes()
        except (OSError, ValueError):
            self._fail(404, "Not found.")
            return
        ctype = TYPES.get(full.suffix.lower()) or mimetypes.guess_type(full.name)[0] or "application/octet-stream"
        extra = {}
        if full.suffix.lower() in (".csv", ".xlsx", ".kml", ".geojson"):
            extra["Content-Disposition"] = f'attachment; filename="{full.name}"'
        self._send(200, body, ctype, extra)

    # ---------- routes ----------

    def do_GET(self):  # noqa: N802
        if not self._local():
            self._fail(403, "This application answers only on this computer.")
            return
        url = urllib.parse.urlsplit(self.path)
        path = urllib.parse.unquote(url.path)
        if path in ("/", "/index.html"):
            page = (STATIC / "index.html").read_text(encoding="utf-8").replace("{{TOKEN}}", self.app.token).replace("{{COPY}}", self.app.copy)
            self._send(200, page.replace("{{VERSION}}", __version__).encode("utf-8"), TYPES[".html"])
        elif path.startswith("/static/"):
            self._file(STATIC / path[len("/static/"):], STATIC)
        elif path == "/favicon.ico":
            self._file(STATIC / "img" / "icon.png", STATIC)
        elif path.startswith("/files/"):
            parts = path.split("/", 4)      # /files/<token>/<project id>/<path in it>: a window keeps its own project's files
            root = self.app.folders.get(parts[3]) if len(parts) == 5 else None
            if root is None or not secrets.compare_digest(parts[2], self.app.token):
                self._fail(403, "Not allowed.")
                return
            self._file(root / parts[4], root)
        elif path.startswith("/terrain3d/"):   # an elevation tile of the project's own terrain, for the 3D view
            parts = path.split("/")
            if len(parts) != 7 or not secrets.compare_digest(parts[2], self.app.token) or not self.app.project or parts[3] != project_id(self.app.project.folder):
                self._fail(403, "Not allowed.")
                return
            from .. import terrain3d  # noqa: PLC0415
            try:
                z, x, y = int(parts[4]), int(parts[5]), int(parts[6].removesuffix(".png"))
                self._send(200, terrain3d.tile(self.app.project, z, x, y), "image/png")
            except (ValueError, FileNotFoundError) as e:
                self._fail(404, str(e))
        elif path.startswith("/preview/"):     # the map of a recent project, for the opening window
            parts = path.split("/")
            if len(parts) != 4 or not secrets.compare_digest(parts[2], self.app.token) or not parts[3].isdigit():
                self._fail(403, "Not allowed.")
                return
            items = self.app._stored()
            pic = self.app._preview(items[int(parts[3])]["folder"]) if int(parts[3]) < len(items) else None
            if not pic:
                self._fail(404, "Not found.")
                return
            self._file(Path(pic), Path(pic).parent)
        elif path.startswith("/toolfiles/"):   # a file of a toolbox run: /toolfiles/<token>/<run folder name>/<path in it>
            parts = path.split("/", 4)
            if len(parts) < 5 or not secrets.compare_digest(parts[2], self.app.token) or "/" in parts[3] or parts[3] in ("", ".", ".."):
                self._fail(403, "Not allowed.")
                return
            root = next((r / parts[3] for r in self.app.tool_roots() if (r / parts[3] / "run.json").is_file()), None)
            if root is None:
                self._fail(404, "Not found.")
                return
            self._file(root / parts[4], root)
        elif path.startswith("/tiles/"):       # a picture of the background the user switched on: /tiles/<token>/<which>/<zoom>/<column>/<row>
            self._tile(path.split("/"))
        elif path.startswith("/mapmade/"):     # a layer of the project's map that is worked out when it is switched on: /mapmade/<token>/<project>/<which>.png
            self._made([p for p in path.split("/") if p][1:])
        elif path.startswith("/mapfiles/"):    # the ground under a tool's places: /mapfiles/<token>/<its folder>/<file>
            from .. import mapdata  # noqa: PLC0415
            parts = path.split("/", 3)
            if len(parts) != 4 or not secrets.compare_digest(parts[2], self.app.token):
                self._fail(403, "Not allowed.")
                return
            self._file(mapdata.scratch_home() / parts[3], mapdata.scratch_home())
        elif path == "/api/background":
            self._api(lambda: self.app.background.view(), "any")
        elif path == "/api/sitemap":
            from .. import sitemap  # noqa: PLC0415
            self._api(lambda: sitemap.data(self.app.need_project()))
        elif path == "/api/layouts/table":                                   # every layout of the project in one table, with what changed and why
            from .. import comparison  # noqa: PLC0415
            base = (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("base") or [""])[0]
            self._api(lambda: comparison.table(self.app.need_project(), base))
        elif path == "/api/chosen":                                          # all that the project knows of the place of one turbine
            from .. import chosen  # noqa: PLC0415
            tid = (urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query).get("turbine") or [""])[0]
            self._api(lambda: chosen.turbine(self.app.need_project(), tid))
        elif path == "/api/sitemap/outward":                                # the map as it may be passed on, for a picture that is saved
            from .. import sitemap  # noqa: PLC0415
            self._api(lambda: sitemap.data(self.app.need_project(), True))
        elif path == "/api/tools/more":
            self._api(lambda: self.app.tools_more(), "any")
        elif path == "/api/tools":
            self._api(lambda: self.app.tools(), "any")
        elif path == "/api/reports":
            from .. import reporting  # noqa: PLC0415
            self._api(lambda: {"reports": reporting.status(self.app.need_project()), "details": self.app.report_details()})
        elif path == "/api/project-folder":   # where a new project would go
            q = urllib.parse.parse_qs(url.query)
            self._api(lambda: self.app.folder_for((q.get("name") or [""])[0], (q.get("into") or [""])[0]))
        elif path == "/api/prefill":          # a tool opened from a project starts with the project's files
            from .. import workflows  # noqa: PLC0415
            q = urllib.parse.parse_qs(url.query)
            self._api(lambda: {"tool": (q.get("tool") or [""])[0],
                               "values": workflows.prefill(self.app.need_project(), (q.get("tool") or [""])[0]),
                               "from": workflows.whence(self.app.need_project(), (q.get("tool") or [""])[0]),
                               "why_not": workflows.not_filled(self.app.need_project(), (q.get("tool") or [""])[0])})
        elif path == "/api/cost":             # the cost of the layout on the project's own table, terms and lengths
            self._api(lambda: self.app.cost())
        elif path == "/api/again":            # the inputs of a tool's newest run in this project, to run it once more
            from .. import workflows  # noqa: PLC0415
            key = (urllib.parse.parse_qs(url.query).get("tool") or [""])[0]
            self._api(lambda: {"tool": key, "values": self.app.again(key)})
        elif path == "/api/scenario":         # what restoring a kept scenario would change
            name = (urllib.parse.parse_qs(url.query).get("name") or [""])[0]
            self._api(lambda: self.app.before_restoring(name))
        elif path == "/api/study":
            self._api(self.app.study)
        elif path == "/api/land":                                            # the land left by the rules as they stand, before a layout
            from .. import landnow  # noqa: PLC0415
            self._api(lambda: landnow.told(self.app.need_project()))
        elif path == "/api/overview":
            from .. import review  # noqa: PLC0415
            self._api(lambda: review.overview(self.app.need_project()))
        elif path == "/api/assumptions":
            from .. import assumptions  # noqa: PLC0415
            self._api(lambda: {"rows": assumptions.project_rows(self.app.need_project()), "kinds": list(assumptions.KINDS),
                               "step_titles": assumptions.STEP_TITLES})
        elif path == "/ping":             # how a second start finds the copy that is running, and a window whether it still is the one it knows; it says nothing else
            self._json({"app": "bohemian-wind", "version": __version__, "copy": self.app.copy})
        elif path == "/api/state":
            self._api(lambda: self.app.state())
        elif path == "/api/job":
            q = urllib.parse.parse_qs(url.query)
            job = self.app.jobs.get((q.get("id") or [""])[0])
            self._api(lambda: job.view(int((q.get("since") or ["0"])[0])) if job else {"status": "gone"}, "any")
        else:
            self._fail(404, "Not found.")

    do_HEAD = do_GET  # noqa: N815

    def _made(self, parts: list) -> None:
        """A layer of the open project's map that is worked out at the moment somebody switches it on."""
        from .. import mapmade  # noqa: PLC0415
        p, which = self.app.project, parts[2][:-4] if len(parts) == 3 and parts[2].endswith(".png") else ""
        if len(parts) != 3 or not secrets.compare_digest(parts[0], self.app.token):
            self._fail(403, "Not allowed.")
        elif p is None or project_id(p.folder) != parts[1] or which not in mapmade.KEYS:
            self._fail(404, "Not found.")
        else:
            try:
                f = mapmade.make(p, which)
            except Exception as e:  # noqa: BLE001  (a layer that cannot be made is said on the map; the page stays)
                self._fail(503, f"This layer could not be drawn: {e}")
            else:
                self._file(f, f.parent)

    def _tile(self, parts: list) -> None:
        """One picture of the background map. Why there is none is said in words by /api/background."""
        if len(parts) != 7 or not secrets.compare_digest(parts[2], self.app.token):
            self._fail(403, "Not allowed.")
            return
        try:
            kind, body = self.app.background.tile(parts[3], int(parts[4]), int(parts[5]), int(parts[6]))
        except ValueError:
            self._fail(404, "Not found.")
        except background.NoPicture as e:
            self._fail(503 if e.said else 404, e.said or "No picture of this place.")
        else:
            self._send(200, body, kind)

    def do_POST(self):  # noqa: N802
        if not self._local():
            self._fail(403, "This application answers only on this computer.")
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n).decode("utf-8") or "{}") if n else {}
            if not isinstance(body, dict):
                raise ValueError
        except (ValueError, UnicodeDecodeError):
            self._fail(400, "The request could not be read.")
            return
        app = self.app
        if urllib.parse.urlsplit(self.path).path == "/api/bye":
            # sent by the page as its window closes, when it can set no header: the token travels in the body
            if secrets.compare_digest(str(body.get("token") or ""), app.token):
                self._json(app.bye(body.get("page")))
            else:
                self._fail(403, "Not allowed.")
            return
        routes = {
            "/api/project": lambda: app.project_action(body),
            "/api/settings": lambda: app.change(lambda p: p.update(str(body.get("section")), body.get("values") or {})),
            "/api/layout": lambda: app.layout_action(body),
            "/api/attach": lambda: app.change(lambda p: p.attach(str(body.get("kind")), body.get("path") or "")),
            "/api/baseline": lambda: app.baseline_action(body),
            "/api/turbine": lambda: app.change(lambda p: p.adopt_turbine()),
            "/api/hours": lambda: app.change(lambda p: p.fill_hours(bool(body.get("fill")), log=lambda m: None)),
            "/api/study": lambda: app.study_action(body),
            "/api/study/look": lambda: app.study_look(body),
            "/api/run": lambda: app.run_workflow(body) if body.get("workflow") is not None else app.start([s for s in body.get("steps") or [body.get("step")] if not str(s).startswith("tool:")]),
            "/api/update": lambda: app.update(body),
            "/api/workflow": lambda: app.set_workflow(body),
            "/api/report": lambda: app.create_report(body),
            "/api/report-details": lambda: app.save_report_details(body),
            "/api/stop": lambda: app.halt(),
            "/api/watch": lambda: app.set_watch(body),
            "/api/sitemap": lambda: app.sitemap_action(body),
            "/api/preview": lambda: app.preview(body),
            "/api/ask": lambda: app.ask(body),
            "/api/assumption": lambda: app.mark_assumption(body),
            "/api/assistant": lambda: app.set_assistant(body),
            "/api/terrain": lambda: app.terrain_action(body),
            "/api/tool": lambda: app.tool_run(body, alone=self.headers.get("X-BW-Project") == ""),
            "/api/toolrun": lambda: app.tool_record(body),
            "/api/pick": lambda: app.pick(body),
            "/api/found": lambda: app.found(body),
            "/api/reveal": lambda: app.reveal(body),
            "/api/view": lambda: app.set_view(body),
            "/api/quit": lambda: app.quit(),
            "/api/left": lambda: app.seen_left(),
            "/api/background": lambda: app.set_background(body),
            "/api/map/tool": lambda: app.tool_map(body, alone=self.headers.get("X-BW-Project") == ""),
        }
        path = urllib.parse.urlsplit(self.path).path
        fn = routes.get(path)
        if not fn:
            self._fail(404, "Not found.")
            return
        free = path in self.ANY_PROJECT or (path == "/api/reveal" and body.get("tool_folder")) or (path in ("/api/tool", "/api/map/tool") and self.headers.get("X-BW-Project") == "")
        self._api(fn, "any" if free else "read" if path in self.READS else "stop" if path == "/api/stop" else "change", hold=path == "/api/project")

    ANY_PROJECT = ("/api/project", "/api/pick", "/api/assistant", "/api/toolrun", "/api/quit", "/api/left", "/api/background")       # mean no project, or name it themselves
    READS = ("/api/preview", "/api/ask", "/api/reveal", "/api/map/tool", "/api/study/look")                              # change nothing in the project

    def _api(self, fn, kind: str = "read", hold: bool = False) -> None:
        """kind: "any" (no project meant), "read", "change" or "stop" (of the project the window shows). A change is matched to
        its project and carried out in one piece: no other window can open a project in between."""
        if not self._authorised():
            self._fail(403, "The page is out of date. Reload it.")
            return
        self.app.seen(self.headers.get("X-BW-Page"))
        try:
            with self.app.alone() if hold or kind == "change" else contextlib.nullcontext():      # "Stop" never waits for another request
                if kind != "any":
                    self.app.match(self.headers.get("X-BW-Project"), changes=kind != "read")
                answer = fn()
            self._json(answer)
        except OtherProject as e:
            self._json({"error": str(e), "other_project": self.app.other()}, 409)
        except (ProjectError, background.BackgroundError) as e:
            self._fail(400, str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._fail(500, f"{type(e).__name__}: {e}")


def serve(port: int = 8765, open_browser: bool = True, project=None, quiet: bool = False, server: Server | None = None, asks: bool = False):
    """Start the application. Returns (server, app, url); call server.serve_forever() to run it.

    `server`: a port that is held already and shows the starting page (early.bind): the application takes it over,
    and the next request is answered by the application. Without one, the first free port from `port` on is taken.
    `asks`: the start watches for the closing of the last window and asks what is to become of a run (desktop.py).
    """
    loading.take_turns()                          # the page asks several things at once: no thread meets what another has half loaded
    # A thread that waits for its turn gets it every 5 ms as Python comes, and opening a file gives the turn away. Reading in the modules of
    # a tool opens some thousand of them: beside a run or a map that took ten seconds, for what takes a tenth of a second alone.
    sys.setswitchinterval(0.0005)
    app = App()
    app.asks = asks
    app.tidied.clear()
    threading.Thread(target=app.tidy, daemon=True).start()
    if project:
        app.set_project(Project.open(project))
    if server is None:
        try:
            server = bind(port)
        except OSError as e:
            raise SystemExit(f"{e} Close the other copy of Bohemian Wind and start again.") from None
    p = server.server_address[1]
    server.RequestHandlerClass = type("BoundHandler", (Handler,), {"app": app, "port": p})
    url = f"http://127.0.0.1:{p}/"
    if not quiet:
        print(f"Bohemian Wind v{__version__} is running at {url}\n{APP_NOTICE}\nKeep this window open while you work. "
              "Close it (or press Ctrl+C) to stop.", flush=True)
    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    return server, app, url
