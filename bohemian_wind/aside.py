"""The longest result of an update, worked out beside the others.

After a turbine was moved, *From the layout to its cost* takes as long as everything else that does not wait for it. So an update gives it
to a second copy of the program without a window, and goes on with the rest. It is the very same calculation: the same function, the same
inputs, the same folder for its result. Only the place where it runs is another one.

  when           an update that holds it and, beside it, at least WORTH_S seconds of other results that do not rest on it
  not when       the computer has less than FREE_MB of memory left, or one processor: then one comes after the other, as before
  the helper     starts while the layout is worked out, so its start costs no time. It is asked once the layout stands, and ends with the update
  a stop         reaches it too: it takes its half-made folder away, as a tool does that is stopped
  when it fails  by itself (ended from outside, no memory), or takes far longer than the last time: it is ended, the result is worked out
                 here, and the working log says so

Nothing listens on the network: the two copies talk through a pipe.
"""
from __future__ import annotations

import contextlib
import ctypes
import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import stopping
from .flow import procs

KEY = "design_chain"
WORTH_S = 2.0                    # seconds of other results beside it, by what each took the last time: below it a second copy gains nothing
FREE_MB = 2000                   # the second copy takes about 450 MB, and the computer keeps the rest
END_S = 20.0                     # how long a helper that was stopped may take to clear up after itself
BEGIN_S = 120.0                  # how long it may take to load and to read the project; then the result is worked out here
TIMES = 10                       # and how many times as long as the last time it may calculate, on top of BEGIN_S
START = "import os, sys; sys.path.insert(0, sys.argv[1]); from bohemian_wind import aside; aside.serve(sys.argv[2]); os._exit(0)"       # at once: a thread still listens


def free_mb() -> float | None:
    """The memory that is free on this computer, in MB; None where it is not known."""
    try:
        if os.name == "nt":
            class Status(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("total", "free", "pages", "free_pages", "virtual", "free_virtual", "more")]
            s = Status()
            s.length = ctypes.sizeof(Status)
            return s.free / 2**20 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)) else None
        with open("/proc/meminfo", encoding="ascii") as fh:
            return next(float(line.split()[1]) / 1024 for line in fh if line.startswith("MemAvailable"))
    except (OSError, ValueError, AttributeError, StopIteration):
        return None


def _rest_on_it(rows: list) -> set:
    on = {KEY}
    for _ in rows:
        on |= {r["key"] for r in rows if set(r["after"]) & on}
    return on


def worth_it(rows: list) -> bool:
    """Whether a second copy of the program makes this update shorter, and the computer has room for it."""
    mine = next((r for r in rows if r["key"] == KEY), None)
    if mine is None or (os.cpu_count() or 1) < 2 or os.environ.get("BW_ONE_BY_ONE"):
        return False
    on, first = _rest_on_it(rows), set(mine["after"])
    beside = sum(r["seconds"] or 0.0 for r in rows if r["key"] not in on and r["key"] not in first)
    return min(beside, mine["seconds"] or 0.0) >= WORTH_S and (free_mb() or 0.0) >= FREE_MB


def begin(project, rows: list) -> tuple:
    """(the same results in the order in which they come, the helper or None). With a helper, what does not rest on its result comes first,
    then that one, then the others."""
    if not worth_it(rows):
        return rows, None
    try:
        mine = next(r for r in rows if r["key"] == KEY)
        helper = Helper(project.folder, mine["after"], BEGIN_S + TIMES * (mine["seconds"] or 0.0))
    except OSError:                                                # no second copy can be started here: one after the other, as before
        return rows, None
    on = _rest_on_it(rows)
    return [r for r in rows if r["key"] not in on] + [r for r in rows if r["key"] in on], helper


class Helper:
    """A second copy of the program that works out one result of a project."""

    def __init__(self, folder, after=(), limit_s: float = 600.0):
        self.folder, self.after, self.said, self.kept, self.asked, self.end, self.out = Path(folder), set(after), queue.Queue(), [], False, None, None
        self.limit_s, self.until = limit_s, None
        flags = {"creationflags": procs.NO_WINDOW} if os.name == "nt" else {}
        self.p = subprocess.Popen(procs.tied([sys.executable, "-c", START, str(Path(__file__).resolve().parents[1]), str(self.folder)]),      # noqa: S603
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, **flags)
        procs.bind(self.p)
        threading.Thread(target=self._listen, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *e) -> None:
        self.close()

    def _listen(self) -> None:
        for line in self.p.stdout:
            try:
                self.said.put(json.loads(line))
            except ValueError:
                continue
        self.said.put({"gone": True})

    def _tell(self, word: str) -> bool:
        try:
            self.p.stdin.write((word + "\n").encode())
            self.p.stdin.flush()
        except (OSError, ValueError):
            return False
        return True

    def _next(self, log, stop) -> dict:
        """The next word of the helper that is no line for the log. A stop is handed on once. A helper that is over its time is ended."""
        told = False
        while True:
            try:
                m = self.said.get(timeout=stopping.EVERY_S)
            except queue.Empty:
                if self.until is not None and time.monotonic() > self.until:
                    self.p.kill()
                    return {"gone": True}
                if not told and stop is not None and stop():
                    told = self._tell("stop")
                continue
            if "log" in m:
                log(m["log"])
            else:
                return m

    def when(self, done) -> None:
        """Begin, once all that the result rests on is there. Returns when the helper has read how the project stands, so that what comes
        next may change the project."""
        if self.asked or not self.after <= set(done):
            return
        self.asked, self.until = True, time.monotonic() + BEGIN_S
        if self._tell("go"):
            m = self._next(self.kept.append, None)
            self.until = time.monotonic() + self.limit_s
            self.out = m.get("out")
            if "out" not in m:
                self.end = m
        else:
            self.end = {"gone": True}

    def bring(self, project, log=print, stop=None) -> bool:
        """The result, as standing.bring gives it: whether it ran, or the error it ended with."""
        from . import standing, toolbox  # noqa: PLC0415
        from .project import CANCELLED, RunCancelled  # noqa: PLC0415
        for m in self.kept:
            log(m)
        while self.asked and self.end is None:
            self.end = self._next(log, stop)
        end = self.end or {"gone": True}
        if end.get("stopped"):
            raise RunCancelled(CANCELLED)
        if "error" in end:
            raise toolbox.ToolError(end["error"])
        if "ran" in end:
            return end["ran"]
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.p.wait(END_S)
        self._clear()
        log("  The second copy of the program that worked on this ended without a result. It is worked out here once more.")
        return standing.bring(project, KEY, log, stop)

    def _clear(self) -> None:
        if self.out and not (Path(self.out) / "run.json").is_file():
            shutil.rmtree(self.out, ignore_errors=True)

    def close(self) -> None:
        """The helper ends; one that is still at work is stopped first, and leaves nothing half made."""
        if self.asked and self.end is None:
            self._tell("stop")
        try:
            self.p.stdin.close()
        except OSError:
            pass
        try:
            self.p.wait(END_S)
        except subprocess.TimeoutExpired:
            self.p.kill()
            self.p.wait()
        self._clear()


def _own_words():
    """What the program that asked says, to be read by a thread of its own, and nothing left at the place where everything else looks for it.
    On Windows a thread that waits at the standard input holds up whoever only asks what that input is, and nearly every library does so in
    the moment it is loaded: the calculation would stand still at its first import."""
    words = open(os.dup(0), "rb", buffering=0)  # noqa: SIM115
    nothing = os.open(os.devnull, os.O_RDONLY)
    os.dup2(nothing, 0)
    os.close(nothing)
    if os.name == "nt":
        import msvcrt  # noqa: PLC0415
        k = ctypes.windll.kernel32
        k.SetStdHandle.argtypes = (ctypes.c_ulong, ctypes.c_void_p)
        k.SetStdHandle(ctypes.c_ulong(-10 & 0xFFFFFFFF), msvcrt.get_osfhandle(0))
    return words


def serve(folder) -> None:
    """The helper's own side: it loads what the calculation needs, waits for "go", and says every line of the log and the end on its output."""
    say_to, sys.stdout = sys.stdout.buffer, sys.stderr or open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115  (nothing else may write into the pipe)
    asks, lock = _own_words(), threading.Lock()

    def tell(**m) -> None:
        with lock:
            say_to.write((json.dumps(m) + "\n").encode())
            say_to.flush()
    from . import standing, toolbox, workflows  # noqa: PLC0415
    from .project import Project, ProjectError, RunCancelled  # noqa: PLC0415
    from .toolbox import design_chain  # noqa: F401, PLC0415  (loaded before it is asked for)
    words: queue.Queue = queue.Queue()
    halt = threading.Event()

    def listen() -> None:
        for line in iter(asks.readline, b""):
            words.put(line.strip())
            if line.strip() == b"stop":
                halt.set()
        halt.set()                                                 # the program that asked is gone
        words.put(b"")
    threading.Thread(target=listen, daemon=True).start()
    if words.get() != b"go":
        return
    try:
        p = Project.open(folder)
        p.reports_with_runs, p.halt = False, halt.is_set
        ran = standing.bring(p, KEY, log=lambda m: tell(log=str(m)), stop=halt.is_set, begins=lambda out: tell(out=str(out)))
        tell(ran=ran)
    except RunCancelled:
        tell(stopped=True)
    except (toolbox.ToolError, ProjectError, workflows.WorkflowError) as e:
        tell(error=str(e))
