"""The program itself in a browser, for the tests that look at its screens and at what it leaves running.

A computer without a browser or without OpenFOAM skips such a test. Where BW_TEST_NEEDS names them ("browser,openfoam")
they have to be there, and a missing one fails the test: the build server says so, and nothing is skipped in silence.
"""
import contextlib
import ctypes
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from bohemian_wind.flow import procs
from test_desktop import REPO, call, free_port

NEEDED = {x.strip() for x in (os.environ.get("BW_TEST_NEEDS") or "").split(",") if x.strip()}
WINDOWS = os.name == "nt"


def missing(what: str, why: str) -> None:
    if what in NEEDED:
        pytest.fail(f"{why} (BW_TEST_NEEDS asks for: {', '.join(sorted(NEEDED))})")
    pytest.skip(why)


@contextlib.contextmanager
def browser():
    """Chrome or Edge as they are on the computer, or the browser that Playwright brings."""
    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError:
        missing("browser", "Playwright is not installed")
    with sync_playwright() as pw:
        b = None
        for how in ({"channel": "chrome"}, {"channel": "msedge"}, {}, {"executable_path": shutil.which("google-chrome") or shutil.which("chromium") or ""}):
            if how.get("executable_path") == "":
                continue
            try:
                b = pw.chromium.launch(**how)
                break
            except Error:
                continue
        if b is None:
            missing("browser", "no browser on this computer")
        try:
            yield b
        finally:
            b.close()


def page_of(b, url: str, width: int = 1366, height: int = 860, theme: str = "light", **kw):
    """A window on the program, loaded. Scripts of the test may run in it, and what goes wrong in it is kept in page.faults."""
    page = b.new_context(viewport={"width": width, "height": height}, color_scheme=theme, bypass_csp=True, **kw).new_page()
    page.faults = []
    page.on("pageerror", lambda e: page.faults.append(str(e)))
    page.goto(url)
    page.wait_for_function("document.querySelector('#main .page, #main .home') !== null", timeout=120_000)
    page.evaluate("""() => { window.__said = []; new MutationObserver(l => l.forEach(m => m.addedNodes.forEach(n => window.__said.push(n.textContent)))).observe(document.querySelector('#toast'), { childList: true }); }""")
    return page


def go(page, view: str) -> None:
    """Opens a screen as a link to it does: "map", "mod:land", "tool:mast_position", "ws:Design"."""
    page.evaluate("""v => { const a = document.createElement('a'); a.href = '#'; if (v.startsWith('ws:')) a.dataset.ws = v.slice(3); else a.dataset.go = v;
                     document.body.appendChild(a); a.click(); a.remove(); }""", view)


def panel(page, tab: str = "inspect") -> None:
    """Opens the panel at the right, which is folded at the start: "inspect" (what is chosen, evidence, questions) or "guide" (the workflow)."""
    if page.get_attribute('[data-top="right"]', "aria-pressed") != "true":
        page.click('[data-top="right"]')
    if page.locator(f'#inspector [data-tab="{tab}"]').count():
        page.click(f'#inspector [data-tab="{tab}"]')


def rail(page) -> None:
    """Opens the list of tasks at the left, which is folded at the start."""
    if page.get_attribute('[data-top="left"]', "aria-pressed") != "true":
        page.click('[data-top="left"]')


def show(page, what: str) -> None:
    """What the canvas of a page with a map shows: "map", "chart", "table" or "all"."""
    b = page.locator(f'.canvas [data-canvas="{what}"]')
    if b.get_attribute("aria-selected") != "true":
        b.click()
    page.wait_for_selector(f".canvas-body.in-{what}")


# ---------- the program, started as a user starts it ----------

class Program:
    """One running copy, with a user folder and a folder for temporary files of its own."""

    def __init__(self, home: Path, project: Path | None = None, command: str = "app", port: int | None = None, **env):
        self.home, self.port, self.project = Path(home), port or free_port(), project
        self.temp = self.home / "temp"
        self.temp.mkdir(parents=True, exist_ok=True)
        t = str(self.temp)
        self.env = {**os.environ, "HOME": str(self.home), "USERPROFILE": str(self.home), "LOCALAPPDATA": t, "TEMP": t, "TMP": t, "TMPDIR": t, "BW_NO_PDF": "1",
                    "BOHEMIAN_WIND_CACHE": str(self.home / ".bohemian-wind" / "cache"), **env}
        self.log = self.home / f"program-{self.port}.log"
        self._out = open(self.log, "w", encoding="utf-8")                                  # noqa: SIM115
        args = ["--no-browser"] if command == "app" else ["--no-window"]
        self.p = subprocess.Popen([sys.executable, "-m", "bohemian_wind", command, *args, "--port", str(self.port), *(["--project", str(project)] if project else [])],
                                  cwd=REPO, env=self.env, stdout=self._out, stderr=subprocess.STDOUT)
        t0 = time.time()
        while True:
            try:
                status, answer = call(self.port, "/ping")
                if status == 200 and not answer.get("starting"):
                    break
            except OSError:
                pass
            assert self.p.poll() is None and time.time() - t0 < 120, "the program did not come up:\n" + self.said()
            time.sleep(0.2)
        self.url = f"http://127.0.0.1:{self.port}/"
        self.token = re.search(r'name="bw-token" content="([^"]+)"', call(self.port, "/")[1]).group(1)

    def said(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")[-4000:]

    def ask(self, path: str, body=None) -> dict:
        import urllib.request
        me = "" if self.project is None or path == "state" else self.ask("state")["project"]["id"]
        req = urllib.request.Request(self.url + "api/" + path, data=None if body is None else json.dumps(body).encode(),
                                     headers={"X-BW-Token": self.token, "Content-Type": "application/json", **({"X-BW-Project": me} if path != "state" else {})})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=60) as r:
            return json.loads(r.read())

    def fetch(self, path: str) -> bytes:
        """A picture or a file, as a page loads it."""
        import urllib.request
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(self.url.rstrip("/") + urllib.request.quote(path), timeout=60) as r:
            return r.read()

    def command(self, *args, timeout: float = 120) -> subprocess.CompletedProcess:
        """Another copy of the program, as the Start menu or a terminal runs it."""
        return subprocess.run([sys.executable, "-m", "bohemian_wind", *args], cwd=REPO, env=self.env, capture_output=True, text=True, timeout=timeout)

    def close(self) -> None:
        if self.p.poll() is None:
            self.p.kill()
            self.p.wait(30)
        self._out.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    # ---------- its solvers, seen from outside ----------

    def record(self) -> dict | None:
        """What the program wrote down of its CFD work."""
        for f in (self.home / ".bohemian-wind").glob("cfd-running-*.json"):
            return procs.read(f)
        return None

    def solvers(self, n: int, seconds: float = 300) -> tuple:
        """Waits until n solvers are at work. ([(number, start)], the case folder)"""
        t0 = time.time()
        while time.time() - t0 < seconds:
            d = self.record() or {}
            at_work = [x for x in d.get("solvers") or [] if x["program"].lower().startswith("simplefoam") and procs.same(x["pid"], x["born"])]
            if len(at_work) >= n:
                mine = dict(children(d["pid"]))
                # on Linux a solver starts through "nice", which hands over to it a moment later; and one may just have ended
                if any(mine.get(x["pid"]) == "nice" or not procs.same(x["pid"], x["born"]) for x in at_work):
                    time.sleep(0.05)
                    continue
                assert all(mine.get(x["pid"], "").lower().startswith("simplefoam") for x in at_work), "a solver at work is not a child of the program"
                return [(x["pid"], x["born"]) for x in d["solvers"]], Path(d["work"])
            assert self.p.poll() is None, "the program ended:\n" + self.said()
            time.sleep(0.2)
        raise AssertionError(f"no {n} solvers at work after {seconds:.0f} s:\n" + self.said())


def all_gone(solvers: list, seconds: float) -> float:
    """Waits until none of them is at work any more, for so long at most; how long it took."""
    t0 = time.time()
    while True:
        left = [pid for pid, start in solvers if procs.same(pid, start)]
        if not left:
            return time.time() - t0
        assert time.time() - t0 < seconds, f"{len(left)} of {len(solvers)} solvers are still at work after {seconds:.0f} s"
        time.sleep(0.05)


def appears(page, app, test: str, seconds: float, where: str = "#main", arg=None) -> None:
    """Waits until test (a function of the page) holds. When it does not, the failure tells what the page showed instead, every
    message it gave, and the last lines of the program."""
    try:
        page.wait_for_function(test, arg=arg, timeout=1000 * seconds)
    except Exception as e:
        shown = page.evaluate("w => (document.querySelector(w) || document.querySelector('#main') || {}).innerText || ''", where)
        raise AssertionError(f"not seen after {seconds:.0f} s: {test[:160]}\n--- {where} shows:\n{shown[:1500]}\n--- messages: {page.evaluate('() => window.__said || []')}\n--- faults: {page.faults}\n"
                             f"--- the program:\n{app.said()[-1500:]}") from e


def until(what, seconds: float, why: str):
    t0 = time.time()
    while True:
        got = what()
        if got:
            return got
        assert time.time() - t0 < seconds, f"{why} (after {seconds:.0f} s)"
        time.sleep(0.1)


# ---------- processes ----------

def children(parent: int) -> list:
    """[(number, name)] of the processes that this one started and that are at work."""
    if WINDOWS:
        class Entry(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("usage", ctypes.c_ulong), ("pid", ctypes.c_ulong), ("heap", ctypes.c_size_t), ("module", ctypes.c_ulong),
                        ("threads", ctypes.c_ulong), ("parent", ctypes.c_ulong), ("priority", ctypes.c_long), ("flags", ctypes.c_ulong), ("name", ctypes.c_wchar * 260)]
        k = ctypes.WinDLL("kernel32")
        k.CreateToolhelp32Snapshot.restype, k.CreateToolhelp32Snapshot.argtypes = ctypes.c_void_p, (ctypes.c_ulong, ctypes.c_ulong)
        for f in (k.Process32FirstW, k.Process32NextW):
            f.argtypes = (ctypes.c_void_p, ctypes.c_void_p)
        k.CloseHandle.argtypes = (ctypes.c_void_p,)
        h, e, out = k.CreateToolhelp32Snapshot(2, 0), Entry(), []
        e.size = ctypes.sizeof(Entry)
        more = k.Process32FirstW(h, ctypes.byref(e))
        while more:
            if e.parent == parent:
                out.append((e.pid, e.name))
            more = k.Process32NextW(h, ctypes.byref(e))
        k.CloseHandle(h)
        return out
    out = []
    for d in Path("/proc").glob("[0-9]*"):
        try:
            name, _, rest = (d / "stat").read_text().partition("(")[2].rpartition(")")
        except OSError:
            continue
        if int(rest.split()[1]) == parent:
            out.append((int(d.name), name))
    return out


def hold(pid: int, on: bool = True) -> None:
    """The process stands still, as on a computer that gives it no time at all; on=False lets it go on."""
    if not WINDOWS:
        os.kill(pid, signal.SIGSTOP if on else signal.SIGCONT)
        return
    k, n = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll")
    k.OpenProcess.restype, k.OpenProcess.argtypes = ctypes.c_void_p, (ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong)
    k.CloseHandle.argtypes = (ctypes.c_void_p,)
    h = k.OpenProcess(0x0800, 0, pid)
    assert h, "the process cannot be held"
    f = n.NtSuspendProcess if on else n.NtResumeProcess
    f.argtypes = (ctypes.c_void_p,)
    f(h)
    k.CloseHandle(h)


def bystander(folder: Path) -> subprocess.Popen:
    """A program of somebody else with the solver's very name: simpleFoam."""
    if WINDOWS:
        exe = folder / "simpleFoam.exe"
        shutil.copyfile(Path(os.environ["SystemRoot"]) / "System32" / "cmd.exe", exe)
        return subprocess.Popen([str(exe), "/q", "/k"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)      # waits for a line that never comes
    exe = folder / "simpleFoam"
    exe.write_text("#!/bin/sh\nwhile :; do sleep 1; done\n", encoding="utf-8")
    exe.chmod(0o755)
    return subprocess.Popen([str(exe)])
