"""How long the program takes for the work of a real project, how much memory it holds, and which files it leaves that nobody reads.

    python tools/speed.py "<project folder>" [--runs 5] [--out speed.json] [--only chain,start,pages,open,reports,update,memory,files]

`bohemian-wind bench` times the demonstration on any computer. This script times a project that somebody has worked on: from the layout
to its cost, the start with that project, the change from one page to another, the site map, the estimate after a turbine is moved, the
reports, and the update after one change. It works on a copy in a temporary folder and never writes into the project it is given. The
project's steps have to be up to date, and "From the layout to its cost in one go" must have run in it once: its inputs are taken again.

Every figure is the middle one of the runs, with the lowest and the highest beside it. The times hold for the computer they were taken on.
For each part the table and the results file say how many runs were expected, how many were completed and how many failed. A figure of a part
with a run missing is marked "incomplete", and the script then ends with exit code 1: such a figure is not one to compare.
Needs Playwright with a browser for the start, the pages and the memory, and psutil for memory and processor: without them these parts are named as failed.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import traceback
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(REPO), str(REPO / "tests")]
os.environ.setdefault("BW_NO_PDF", "1")
PARTS = ("open", "chain", "reports", "update", "start", "pages", "memory", "files")
STEPS = ("data", "longterm", "map", "layout", "environment")


def quiet(*a, **k) -> None:
    pass


def timed(fn) -> tuple:
    t0 = time.perf_counter()
    got = fn()
    return time.perf_counter() - t0, got


def say(name: str, **got) -> None:
    print("@" + json.dumps({"what": name, **got}, default=str), flush=True)


@contextlib.contextmanager
def one_run(i: int):
    """A run of a part: that it was completed is said at its end, and a run that fails says why and lets the next one begin."""
    try:
        yield
    except Exception as e:  # noqa: BLE001  (whatever it is, the table has to say that this run is missing)
        traceback.print_exc()
        print("@" + json.dumps({"run": i + 1, "failed": f"{type(e).__name__}: {e}"[:300]}), flush=True)
    else:
        print("@" + json.dumps({"run": i + 1, "failed": ""}), flush=True)


# ---------- inside a process of its own, as a run of the program is ----------

def peak_mb() -> float:
    from bohemian_wind.bench import peak_memory_mb
    return peak_memory_mb() or 0.0


def processor_s() -> float:
    import psutil
    me = psutil.Process()
    return sum(x.cpu_times().user + x.cpu_times().system for x in [me, *me.children(recursive=True)])


def part_open(p: Path, n: int) -> None:
    from bohemian_wind.project import Project
    for i in range(n):
        with one_run(i):
            t, project = timed(lambda: Project.open(p))
            s, _ = timed(project.save)
            say("Opening a project (its file)", s=t)
            say("Saving a project", s=s)


def nothing_kept() -> None:
    """A stage that was asked the very same before is taken from there, and so are the volumes worked out last. What is timed here is the work itself."""
    from bohemian_wind import standing
    from bohemian_wind.toolbox import earthworks
    standing.answered = lambda *a, **k: None
    earthworks._LAST.clear()


def part_chain(p: Path, n: int) -> None:
    from bohemian_wind import toolbox, workflows
    from bohemian_wind.project import Project
    for i in range(n):
        with one_run(i):
            inputs = workflows.again(Project.open(p), "design_chain")
            nothing_kept()
            c0 = processor_s()
            t, rec = timed(lambda: toolbox.run("design_chain", inputs, out=p / "tools" / f"design_chain_20990101-{i:06d}", log=quiet))
            say("From the layout to its cost", s=t, processor_s=processor_s() - c0, peak_mb=peak_mb(), headline=rec["result"]["headline"],
                stages={f.parent.name: json.loads(f.read_text(encoding="utf-8"))["seconds"] for f in sorted(Path(rec["folder"]).glob("*/run.json"))})


def part_reports(p: Path, n: int) -> None:
    from bohemian_wind import reporting
    from bohemian_wind.project import Project
    for i in range(n):
        with one_run(i):
            project, each, failed = Project.open(p), {}, []
            t0 = time.perf_counter()
            for row in reporting.status(project):
                try:
                    each[row["key"]] = round(timed(lambda: reporting.create(project, row["key"], log=quiet))[0], 2)    # noqa: B023
                except reporting.ReportError as e:
                    failed.append(f"{row['key']}: {e}")
            say("All reports", s=time.perf_counter() - t0, reports=len(each), each=each, not_made=failed, peak_mb=peak_mb())


def part_update(p: Path, n: int) -> None:
    """One turbine moved by 60 m, and all that rests on it once more: the layout, noise and shadow flicker, and the chain to the cost."""
    from bohemian_wind import sitemap, toolbox, workflows
    from bohemian_wind.project import Project
    for i in range(n):
        with one_run(i):
            project = Project.open(p)
            project.reports_with_runs = False
            spots = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in project.result("layout")["positions"]]
            spots[0]["lat"] += (60 if i % 2 == 0 else -60) / 111_000
            t0, each = time.perf_counter(), {}
            each["saved"] = timed(lambda: sitemap.save_turbines(project, spots))[0]                                     # noqa: B023
            for s in STEPS:
                if project.status(s) != "done":
                    each[s] = timed(lambda: project.run(s, log=quiet))[0]                                                # noqa: B023
            nothing_kept()
            inputs = workflows.again(project, "design_chain")
            each["design_chain"] = timed(lambda: toolbox.run("design_chain", inputs, out=p / "tools" / f"design_chain_20990201-{i:06d}", log=quiet))[0]    # noqa: B023
            say("Update after one change", s=time.perf_counter() - t0, each={k: round(v, 1) for k, v in each.items()}, peak_mb=peak_mb())


def part_files(p: Path, n: int) -> None:
    """Which files a full round of work writes into the project that no part of the program opens again, and that no list shows the user."""
    with one_run(0):
        seen: dict = {}

        def hook(event, args):
            if event == "open" and isinstance(args[0], (str, bytes, os.PathLike)):
                text = os.path.abspath(os.fsdecode(args[0]))
                if text.startswith(str(p)):
                    mode, flags = args[1] or "", args[2] or 0
                    wrote = any(c in mode for c in "wax+") or bool(flags & (os.O_WRONLY | os.O_RDWR))
                    seen.setdefault(text, {"w": 0, "r": 0})["w" if wrote else "r"] += 1
            elif event == "os.rename" and str(args[0]) in seen:
                seen[os.path.abspath(str(args[1]))] = seen.pop(str(args[0]))
        from bohemian_wind import reporting, toolbox, workflows
        from bohemian_wind.project import Project
        before = {str(f) for f in p.rglob("*") if f.is_file()}
        sys.addaudithook(hook)
        project = Project.open(p)
        project.reports_with_runs = False
        for s in STEPS:
            project.run(s, log=quiet)
        rec = toolbox.run("design_chain", workflows.again(project, "design_chain"), out=p / "tools" / "design_chain_20990301-000000", log=quiet)
        for row in reporting.status(project):
            try:
                reporting.create(project, row["key"], log=quiet)
            except reporting.ReportError:
                pass
        told = json.dumps(project.s, default=str) + "".join(f.read_text(encoding="utf-8") for f in Path(rec["folder"]).rglob("run.json"))
        rows = [(os.path.relpath(f, p), Path(f).stat().st_size) for f, x in seen.items() if x["w"] and not x["r"] and Path(f).is_file()]
        silent = [r for r in rows if Path(r[0]).name not in told]
        new = [f for f in p.rglob("*") if f.is_file() and str(f) not in before]
        say("Files in between that nobody reads", s=0.0, count=len(silent), kb=round(sum(x for _, x in silent) / 1024), new_files=len(new),
            new_mb=round(sum(f.stat().st_size for f in new) / 2 ** 20, 1), names=sorted(silent, key=lambda r: -r[1])[:40])


# ---------- the program in a window ----------

def the_program(p: Path, home: Path, n: int, parts: list) -> None:
    import psutil
    from on_screen import Program, browser, go, page_of
    settled = """async view => { const t0 = performance.now(); const a = document.createElement('a'); a.href = '#';
      if (view.startsWith('ws:')) a.dataset.ws = view.slice(3); else a.dataset.go = view; document.body.appendChild(a);
      let last = performance.now(); const o = new MutationObserver(() => { last = performance.now(); }); o.observe(document.querySelector('#main'), { childList: true, subtree: true });
      a.click(); a.remove(); while (performance.now() - last < 250) await new Promise(r => setTimeout(r, 20)); o.disconnect(); return last - t0; }"""
    drawn = "() => { const m = document.querySelector('.sitemap-page #sitemap'); return m && m.querySelectorAll('.leaflet-marker-icon').length && m.querySelector('.leaflet-image-layer') && !m.querySelector('.map-wait'); }"
    with browser() as b:
        for i in range(n):
            with one_run(i):
                cache = home / f"cache{i}"                                                   # the first map of a computer that has not drawn this project yet
                t, run = timed(lambda: Program(home, p, BOHEMIAN_WIND_CACHE=str(cache)))     # noqa: B023
                try:
                    t2, page = timed(lambda: page_of(b, run.url))                            # noqa: B023
                    if "start" in parts:
                        say("Start, until the program answers", s=t)
                        say("Start, the first page after that", s=t2)
                    if "pages" in parts:
                        for k in ("first", "again"):
                            t0 = time.perf_counter()
                            go(page, "sitemap")
                            page.wait_for_function(drawn, timeout=180_000)
                            say(f"Site map, {k}", s=time.perf_counter() - t0)
                            go(page, "reports")
                            page.wait_for_timeout(1500)
                        for k in range(2):
                            for ws in ("Explore", "Measure", "Design", "Decide"):
                                say("Changing the workspace" + (", the first time" if not k else ""), s=page.evaluate(settled, "ws:" + ws) / 1000, page=ws)
                        spots = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in run.ask("sitemap")["turbines"]]
                        for k in ("first", "again"):
                            spots[0]["lat"] += 60 / 111_000
                            say(f"Estimate after a turbine is moved, {k}", s=timed(lambda: run.ask("preview", {"turbines": spots, "rev": 1}))[0])          # noqa: B023
                        say("Opening a project (until its page stands)", s=reopened(page, p))
                    if "memory" in parts:
                        me = psutil.Process(run.p.pid)
                        page.wait_for_timeout(1500)
                        c0 = me.cpu_times()
                        page.wait_for_timeout(20_000)
                        c1 = me.cpu_times()
                        say("At rest with the project open", s=0.0, memory_mb=round(me.memory_info().rss / 2 ** 20), processor_pct=round(100 * (c1.user + c1.system - c0.user - c0.system) / 20, 2))
                    assert not page.faults, page.faults
                    page.context.close()
                finally:
                    run.close()


def reopened(page, p: Path) -> float:
    page.evaluate("""async f => { const t = document.querySelector('meta[name="bw-token"]').content;
        await fetch('/api/project', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-BW-Token': t }, body: JSON.stringify({ action: 'close' }) }); }""", str(p))
    t0 = time.perf_counter()
    page.evaluate("""async f => { const t = document.querySelector('meta[name="bw-token"]').content;
        await fetch('/api/project', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-BW-Token': t }, body: JSON.stringify({ action: 'open', folder: f }) }); }""", str(p))
    page.reload()
    page.wait_for_function("document.querySelector('#main .page') !== null", timeout=120_000)
    return time.perf_counter() - t0


# ---------- the table ----------

def child(part: str, p: Path, n: int, home: Path, *more: str) -> tuple:
    """(the figures of a part, how its runs went: {"part", "expected", "completed", "failed", "why"}). A process that ended before its last run leaves runs that
    were never completed: they count as failed."""
    env = {**os.environ, "BOHEMIAN_WIND_CACHE": str(home / "cache")}
    r = subprocess.run([sys.executable, __file__, str(p), "--runs", str(n), "--inside", part, *more], env=env, capture_output=True, text=True, encoding="utf-8", errors="replace")
    said = [json.loads(x[1:]) for x in r.stdout.splitlines() if x.startswith("@")]
    done = sum("run" in x and not x["failed"] for x in said)
    why = [f"run {x['run']}: {x['failed']}" for x in said if x.get("failed")] + ([f"the process ended with exit code {r.returncode}"] if r.returncode else [])
    if done < n:
        print(f"{part}: {n - done} of {n} runs failed\n{r.stderr[-3000:]}", file=sys.stderr)
    return [{**x, "part": part} for x in said if "what" in x], {"part": part, "expected": n, "completed": done, "failed": n - done, "why": why}


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("project")
    ap.add_argument("--runs", type=int, default=5)
    ap.add_argument("--out", default="speed.json")
    ap.add_argument("--only", default=",".join(PARTS))
    ap.add_argument("--inside", help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.inside:
        globals()[f"part_{a.inside}"](Path(a.project), a.runs)
        return 0
    parts, rows, went = [x for x in PARTS if x in a.only.split(",")], [], []
    for part in [x for x in parts if x not in ("start", "pages", "memory")] + (["window"] if {"start", "pages", "memory"} & set(parts) else []):
        with tempfile.TemporaryDirectory(prefix="bw_speed_", ignore_cleanup_errors=True) as t:
            copy, home = Path(t) / Path(a.project).name, Path(t) / "home"
            home.mkdir()
            shutil.copytree(a.project, copy)
            got, how = child(part, copy, 1 if part == "files" else a.runs, home, *(["--only", ",".join(parts)] if part == "window" else []))
            rows += got
            went.append({**how, **({"holds": [x for x in ("start", "pages", "memory") if x in parts]} if part == "window" else {})})
    from bohemian_wind.bench import machine
    table = {}
    for r in rows:
        table.setdefault(r["what"], []).append(r)
    print(f"{platform.node()}: {json.dumps(machine())}")
    missing = {h["part"]: f"INCOMPLETE: {h['completed']} of {h['expected']} runs" for h in went if h["failed"]}
    for what, rs in table.items():
        s = sorted(r["s"] for r in rs)
        more = {k: v for k, v in rs[-1].items() if k not in ("what", "s", "stages", "each", "names", "page", "part")}
        print(f"{what:52s} {statistics.median(s):8.2f} s  ({s[0]:.2f} to {s[-1]:.2f}, {len(s)} runs)  {missing.get(rs[0]['part'], '')}{more or ''}")
    for h in went:
        print(f"{', '.join(h.get('holds') or [h['part']])}: {h['expected']} run{'s' if h['expected'] != 1 else ''} expected, {h['completed']} completed, {h['failed']} failed" + "".join(f"\n    {w}" for w in h["why"]))
    Path(a.out).write_text(json.dumps({"machine": machine(), "project": Path(a.project).name, "complete": not missing, "parts": went, "rows": [{**r, **({"incomplete": missing[r["part"]]} if r["part"] in missing else {})} for r in rows]}, indent=1, default=str), encoding="utf-8")
    return 1 if missing else 0


def part_window(p: Path, n: int) -> None:
    only = sys.argv[sys.argv.index("--only") + 1].split(",") if "--only" in sys.argv else ["start", "pages", "memory"]
    the_program(p, p.parent / "home", n, only)


if __name__ == "__main__":
    raise SystemExit(main())
