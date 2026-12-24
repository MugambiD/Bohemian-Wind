"""CFD on this computer: how many solvers suit it, and a stop that does not need the page.

    bohemian-wind cfd measure      try 1, 2, 4 and 8 solvers side by side for a few minutes and keep the best count
    bohemian-wind cfd stop         end the CFD run that is going on (the Start menu entry "Stop the CFD run" does this)
    bohemian-wind cfd trial        a real quick run on an invented hill for two minutes, then stopped: how this computer takes it
    bohemian-wind cfd use 2        choose the count yourself (auto: back to the measured or the careful one)
    bohemian-wind cfd status       what is running, and what was measured

Why a measurement: the solvers share the computer's memory traffic and its power budget. More of them side by side
are faster only up to a point that differs from one computer to the next, and beyond it the whole computer slows
down. Ten at once on a 16-thread laptop moved less air in an hour than one alone on a small server (23 Dec 2026).

[COMPLIANCE] A measurement of this computer's speed. It says nothing about the accuracy of a CFD wind map.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path

from . import cfd, computer, procs

COUNTS = (1, 2, 4, 8)
ITERATIONS = 40                    # of each solver in the measurement; the first few are left out of the pace
SKIP = 4
GAIN = 1.10                        # a larger count is taken only when it moves this much more air a second
USABLE = 3.0                       # a count is left out when a small sum takes this many times longer than with nothing running
VERSION = 1


def _probe() -> float:
    """Seconds for a small fixed sum in this program itself: how held back the computer is for other work."""
    t = time.perf_counter()
    n = 0
    for i in range(400_000):
        n += i * i % 7
    return time.perf_counter() - t


def _median(v: list) -> float:
    v = sorted(v)
    return v[len(v) // 2] if v else float("nan")


def _case(of: dict, folder: Path, stop=None) -> tuple:
    """One meshed case like a quick run over 8 km each way: a gentle hill, the wind from the west."""
    import numpy as np  # noqa: PLC0415

    from .. import terrain as tr  # noqa: PLC0415
    grid = tr.from_function(lambda x, y: 1000.0 + 80.0 * np.exp(-(x * x + y * y) / (2 * 1500.0 ** 2)), 0.0, 30.0, half_km=8, res=100)
    s = cfd.Settings(cell_m=cfd.RESOLUTIONS["quick"], iterations=ITERATIONS)
    mesh = cfd.build_mesh(grid, 270.0, 4000.0, s)
    cfd.write_case(folder, mesh, s, of)
    cfd._run(of, folder, ["blockMesh"], "log.blockMesh", 3600, stop)
    cfd.write_points(folder, mesh)
    cfd.write_fields(folder, mesh, s, of)
    control = folder / "system" / "controlDict"      # the results are written once, at the end, so that their size is known
    text = control.read_text(encoding="utf-8")
    if f"writeInterval {cfd.STABILITY_ITERATIONS};" not in text:
        raise cfd.CfdError("the standard case could not be set to write its results once")
    control.write_text(text.replace(f"writeInterval {cfd.STABILITY_ITERATIONS};", f"writeInterval {ITERATIONS};", 1), encoding="utf-8")
    nk, nj, ni = mesh.shape
    return nk * nj * ni, s


def _together(of: dict, cases: list, stop=None) -> dict:
    """Runs one solver in each case folder at the same time, at the priority of a real run. Returns the seconds each
    needed for one iteration (startup and the first iterations left out), the small sum's time meanwhile and the least
    free memory seen."""
    ps, logs = [], []
    try:
        for c in cases:
            fh = open(c / "log.simpleFoam", "w", encoding="utf-8", errors="replace")
            logs.append(fh)
            ps.append(cfd._start(of, c, ["simpleFoam"], fh))
        first, last, probes, free, clocks = [None] * len(cases), [None] * len(cases), [], [], []
        try:
            asked = computer.system()
        except Exception:  # noqa: BLE001  (a computer that gives no counters is measured without them)
            asked = None
        t0 = time.time()
        while any(p.poll() is None for p in ps):
            if stop is not None and stop():
                raise cfd.CfdError("stopped")
            if time.time() - t0 > 3600:
                raise cfd.CfdError("the measurement took longer than an hour")
            for i, c in enumerate(cases):
                n = cfd._last_iteration(c / "log.simpleFoam")
                if n is not None and (last[i] is None or n > last[i][1]):
                    last[i] = (time.time(), n)
                    if first[i] is None and n >= SKIP:
                        first[i] = last[i]
            if all(f is not None for f in first):
                probes.append(_probe())
                free.append(cfd.memory_gb(free=True))
                with contextlib.suppress(Exception):
                    clocks.append(asked.at_work())
            time.sleep(0.25)
        if stop is not None and stop():                  # ended from outside the page: a stop, not a failure
            raise cfd.CfdError("stopped")
        each = []
        for i, (c, p) in enumerate(zip(cases, ps)):
            text = (c / "log.simpleFoam").read_text(encoding="utf-8", errors="replace") if (c / "log.simpleFoam").is_file() else ""
            if p.returncode != 0 or "FOAM FATAL" in text or first[i] is None or last[i][1] <= first[i][1]:
                raise cfd.CfdError("simpleFoam did not finish the measurement:\n" + "\n".join(text.strip().splitlines()[-8:]))
            each.append((last[i][0] - first[i][0]) / (last[i][1] - first[i][1]))
        clocks = [c for c in clocks[1:] if c is not None]        # the first look speaks of the time before
        return {"each_s": each, "probe_s": _median(probes), "free_gb": min(free) if free else cfd.memory_gb(free=True), "clock_pct": sum(clocks) / len(clocks) if clocks else None,
                "written_b": sum(_written(c) for c in cases) / len(cases)}
    finally:
        for p in ps:
            if p.poll() is None:
                p.kill()
                p.wait()
            cfd._note_live(p, None)
        for fh in logs:
            fh.close()


def _written(case: Path) -> float:
    """Bytes one solver writes to the disk for one iteration of a real run: its results every STABILITY_ITERATIONS
    iterations (the size of what it wrote at the end here) and its log."""
    times = [d for d in case.iterdir() if d.is_dir() and d.name.replace(".", "", 1).isdigit() and float(d.name) > 0]
    result = max((sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) for d in times), default=0)
    log = (case / "log.simpleFoam").stat().st_size if (case / "log.simpleFoam").is_file() else 0
    return result / cfd.STABILITY_ITERATIONS + log / ITERATIONS


def choose(rows: list) -> tuple:
    """The count to use, and why: the smallest count within GAIN of the most air moved a second, among those that leave
    the computer usable. rows: [{"solvers", "us_machine", "slowed"}]."""
    ok = [r for r in rows if r["slowed"] <= USABLE] or sorted(rows, key=lambda r: r["solvers"])[:1]
    left = [r["solvers"] for r in rows if r not in ok]
    top = min(r["us_machine"] for r in ok)
    best = min((r for r in ok if r["us_machine"] <= top * GAIN), key=lambda r: r["solvers"])
    more = [r for r in ok if r["solvers"] > best["solvers"]]
    why = (f"{best['solvers']} at a time moves the most air a second on this computer" if not more else
           f"more than {best['solvers']} at a time gains less than {round((GAIN - 1) * 100)} % here")
    if left:
        why += f"; with {' and '.join(str(n) for n in left)} at a time the computer could hardly be worked on, so " + ("that count is" if len(left) == 1 else "those counts are") + " left out"
    return best["solvers"], why


def measure(counts=None, log=print, stop=None, keep: bool = True) -> dict:
    """Tries the counts one after the other on one standard case and writes what it found to the user's own folder,
    where every later run reads it. A few minutes; the computer is busy meanwhile."""
    of = cfd.find_openfoam()
    if of is None:
        raise cfd.CfdError("OpenFOAM was not found. The Windows setup program installs it with Bohemian Wind; on Linux install the openfoam package.")
    n = os.cpu_count() or 2
    halt, outer = cfd.stop_file(), stop

    def stop() -> bool:                              # the caller's own stop, or "stop the CFD run" from outside the page
        return bool(outer and outer()) or halt.is_file()
    with cfd.session("measure") as work:
        idle = _median([_probe() for _ in range(7)])
        log("CFD measure: one standard case is meshed ...")
        cells, s = _case(of, work / "case", stop)
        need = max(0.3, 1.3 * cells / 1e6)
        asked = tuple(int(c) for c in (counts or COUNTS))
        fit = [c for c in asked if c == 1 or (c <= max(1, n - 1) and c * need <= 0.8 * cfd.memory_gb(free=True))]
        rows = []
        for k in fit:
            folders = []
            for j in range(k):
                d = work / f"n{k}_{j}"
                shutil.copytree(work / "case", d)
                folders.append(d)
            got = _together(of, folders, stop)
            for d in folders:
                procs.remove(d, 5)
            each = sum(got["each_s"]) / k * 1e6 / cells
            row = {"solvers": k, "us_each": round(each, 2), "us_machine": round(each / k, 2), "slowed": round(got["probe_s"] / idle, 2) if got["probe_s"] == got["probe_s"] else 1.0,
                   "free_gb": round(got["free_gb"], 1),
                   "written_mb_min": round(k * got["written_b"] / (sum(got["each_s"]) / k) * 60 / 1e6, 2), "clock_pct": None if got["clock_pct"] is None else round(got["clock_pct"])}
            rows.append(row)
            log(f"CFD measure: {k} at a time: {row['us_machine']:.1f} microseconds a cell and iteration for the whole computer "
                f"({row['us_each']:.1f} for each solver); a small sum took {row['slowed']:.1f} times as long as with nothing running; "
                f"{row['free_gb']:.1f} GB of memory stayed free; at this pace a run writes {row['written_mb_min']:.1f} MB a minute to the disk."
                + (f" The processors at work ran at {row['clock_pct']} % of their rated clock." if row["clock_pct"] is not None else ""))
        best, why = choose(rows)
        out = {"version": VERSION, "at": time.strftime("%Y-%m-%d %H:%M"), "processors": n, "system": sys.platform, "cells": cells, "iterations": ITERATIONS,
               "rows": rows, "best": best, "why": why, "not_tried": [c for c in asked if c not in fit], "power": cfd.power_state(), "openfoam": of["label"]}
        if keep:
            f = cfd.home() / cfd.MEASURED
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(out, indent=1), encoding="utf-8")
        log(f"CFD measure: from now on {cfd.directions(best)} run{'s' if best == 1 else ''} at a time on this computer: {why}.")
        return out


def use(count: int | None) -> None:
    """The user's own count for this computer from now on; None goes back to the measured or the careful one."""
    f = cfd.home() / cfd.CHOSEN
    if count is None:
        f.unlink(missing_ok=True)
        return
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps({"solvers": max(1, int(count)), "at": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")


# ---------------------------------------------------------------- a stop that does not need the page

# ---------- a stop that needs no page, and what an earlier copy left ----------

def records() -> list:
    """The CFD work written down on this computer: (file, record, whether the program it belongs to is still at work)."""
    out = []
    for f in sorted(cfd.home().glob(cfd.RUNNING + "*.json")):
        d = procs.read(f)
        if d is not None:
            out.append((f, d, procs.same(d.get("pid"), d.get("born"))))
    return out


def going() -> dict | None:
    """The CFD work a copy of the program has going on this computer; None when there is none."""
    return next((d for _, d, alive in records() if alive), None)


def _solvers(n: int, verb: str = "") -> str:
    return f"{n} solver{'s' if n != 1 else ''}" + (f" {'were' if n != 1 else 'was'} {verb}" if verb else "")


def from_outside() -> str:
    """How to end a CFD run without the page, in the words of the page, for the way this copy was put on the computer."""
    if os.name == "nt" and Path(sys.prefix).name.lower() == "python" and (Path(sys.prefix).parent / "icon.ico").is_file():
        return "Press the Windows key, type \u201cstop the CFD run\u201d and choose \u201cBohemian Wind - stop the CFD run\u201d in the Start menu."
    return "In a terminal, type \u201cpython -m bohemian_wind cfd stop\u201d."


def stop_from_outside(wait_s: float = 10.0, log=print) -> int:
    """Ends the CFD run without the page: asks the program first (it tidies up and says "stopped"); when it does not
    answer in time, ends its solvers itself. Only a solver that the program wrote down is ended, known by its number and
    the moment it started. 0: stopped; 1: nothing was running."""
    rows = records()
    if not rows:
        log("No CFD run of Bohemian Wind is going on this computer.")
        return 1
    for f, d, alive in rows:
        if not alive:
            note = procs.clear(f, 0.0) or {}
            log(f"Bohemian Wind itself was no longer running. {_solvers(note['ended'], 'still at work and ' + ('has' if note['ended'] == 1 else 'have') + ' been ended') if note.get('ended') else 'None of its solvers was still at work'}."
                + (" Its case folder was taken away." if note.get("folder") and note.get("removed") else ""))
            continue
        try:
            f.with_name(str(d.get("stop") or cfd.STOP + str(d["pid"]))).write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
        except OSError:
            pass
        t = time.time()
        while f.is_file() and time.time() - t < wait_s:
            time.sleep(0.2)
        if not f.is_file():
            log("The CFD run was stopped. Nothing of it was kept; the last completed result is as it was.")
            continue
        ended, quiet = 0, 0
        while quiet < 3:                                       # a program that is slow, and not held, may start one more
            got = sum(procs.end(x.get("pid"), x.get("born")) for x in (procs.read(f) or d).get("solvers") or [])
            ended += got
            quiet = 0 if got else quiet + 1
            time.sleep(0.3)
        if procs.is_case_folder(d.get("work")):
            procs.remove(d["work"], 3)                         # what the program still holds it takes away itself, once it answers
        log(f"Bohemian Wind did not answer within {wait_s:.0f} seconds, so its {_solvers(ended)} {'were' if ended != 1 else 'was'} ended directly. "
            "The computer is free again; the program says that the run was stopped as soon as it answers.")
    return 0


def _strays() -> tuple:
    """Case folders whose program is gone and whose record is lost: ours by their name and by what is in them. A folder
    of a version that did not sign them is taken only when nothing has touched it for a day. (how many, megabytes)"""
    n, mb = 0, 0.0
    seen = set()
    for c in cfd.case_places():
        for d in sorted(Path(c).glob("bw-cfd-*")):
            if d in seen or not procs.is_case_folder(d):
                continue
            seen.add(d)
            owner = procs.read(d / cfd.OWNER)
            try:
                if owner is not None:
                    if procs.same(owner.get("pid"), owner.get("born")):
                        continue
                else:
                    names = [x.name for x in d.iterdir()]
                    if (not names or not all(re.fullmatch(r"sector_\d+_\d+|case|n\d+_\d+|out", x) for x in names)
                            or time.time() - max(x.stat().st_mtime for x in (d, *d.iterdir())) < 86400):
                        continue
                size = sum(x.stat().st_size for x in d.rglob("*") if x.is_file()) / 1e6
            except OSError:
                continue
            if procs.remove(d, 5):
                n, mb = n + 1, mb + size
    return n, mb


def tidy() -> list:
    """At the start of the program: what a copy that ended in the middle of its CFD work left behind is ended and taken
    away, and only that. Returns what the page says about it, one sentence or two for each; [] when there was nothing."""
    said = []
    for f, _, alive in records():
        if not alive:
            procs.clear(f, 0.0)
    for f in sorted(cfd.home().glob(procs.LEFT + "*.json")):
        d = procs.read(f)
        try:
            f.unlink()
        except OSError:
            continue
        if d is None:
            continue
        what = "a measurement of its CFD solvers" if d.get("what") == "measure" else "a CFD run"
        said.append(f"Bohemian Wind ended in the middle of {what}" + (f" that began at {str(d['started'])[:16]}" if d.get("started") else "") + ". "
                    + (f"{_solvers(int(d['ended']), 'still at work and ' + ('has' if d['ended'] == 1 else 'have') + ' been ended')}. " if d.get("ended") else "Its solvers ended with it. ")
                    + ("Its case folder was taken away. " if d.get("removed") else f"Its case folder could not be taken away and can be deleted by hand: {d.get('folder')}. ")
                    + "The last completed result is as it was.")
    n, mb = _strays()
    if n:
        said.append(f"{n} case folder{'s' if n != 1 else ''} that earlier CFD runs had left ({mb:,.0f} MB) {'were' if n != 1 else 'was'} taken away.")
    return said


def trial(minutes: float = 2.0, log=print) -> dict:
    """A real quick run on an invented hill, for a few minutes, then stopped the way the Start menu entry stops it. It
    says what a person at this computer would feel: how long this program itself needs to answer while the solvers
    work (the page is served by it), and how long the stop takes. Nothing is kept."""
    import numpy as np  # noqa: PLC0415

    from .. import terrain as tr  # noqa: PLC0415
    if going() is not None:
        raise cfd.CfdError("a CFD run is going on this computer: a trial beside it would say nothing")
    grid = tr.from_function(lambda x, y: 1000.0 + 80.0 * np.exp(-(x * x + y * y) / (2 * 1500.0 ** 2)), 0.0, 30.0, half_km=8, res=100)
    idle = _median([_probe() for _ in range(7)])
    said, out = [], {}
    work = Path(tempfile.mkdtemp(prefix="bw-trial-"))

    def go() -> None:
        try:
            cfd.run(grid, [30.0 * i for i in range(12)], work / "out", 4000.0, cfd.Settings(cell_m=cfd.RESOLUTIONS["quick"]), log=lambda m: (said.append(m), log(m)))
            out["ended"] = "finished"
        except cfd.CfdError as e:
            out["ended"] = str(e)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    probes, most, t0 = [], 0, time.time()
    try:
        while t.is_alive() and time.time() - t0 < minutes * 60.0:
            a = time.perf_counter()
            _probe()
            probes.append(time.perf_counter() - a)
            most = max(most, len((going() or {}).get("solvers", [])))
            time.sleep(0.5)
        t1 = time.time()
        code = stop_from_outside(10.0, lambda m: None) if t.is_alive() else 1
        t.join(60)
        stop_s = time.time() - t1
    finally:
        shutil.rmtree(work, ignore_errors=True)
    left = [s_ for s_ in (going() or {}).get("solvers", [])]
    res = {"solvers_most": most, "answer_idle_s": round(idle, 3), "answer_median_s": round(_median(probes), 3), "answer_worst_s": round(max(probes, default=0.0), 3),
           "stop_s": round(stop_s, 1), "stopped": code == 0 and out.get("ended") == "stopped" and not left, "ended": out.get("ended"), "minutes": round((t1 - t0) / 60.0, 1),
           "said": said, "power": cfd.power_state()}
    log(f"CFD trial: up to {most} solver{'s' if most != 1 else ''} at a time for {res['minutes']:g} minutes. This program needed {res['answer_median_s']:.2f} s for a small sum "
        f"({res['answer_worst_s']:.2f} s at worst; {res['answer_idle_s']:.2f} s with nothing running). " +
        (f"The stop took {res['stop_s']:.1f} s and no solver was left." if res["stopped"] else f"The run ended by itself or the stop failed: {out.get('ended')}."))
    return res


def status(log=print) -> int:
    d = going()
    log("No CFD run is going." if d is None else f"A CFD run is going since {d.get('started', '?')}: {len(d.get('solvers', []))} solver(s) at work.")
    c = cfd.chosen()
    if c:
        log(f"You chose {c} at a time for this computer.")
    m = cfd.measured()
    if m:
        log(f"Measured on this computer on {m['at']}: {m['best']} at a time ({m['why']}).")
        for r in m["rows"]:
            log(f"  {r['solvers']} at a time: {r['us_machine']:.1f} microseconds a cell and iteration for the whole computer; a small sum {r['slowed']:.1f} times slower.")
    else:
        st = cfd.held_back()
        log(f"This computer has not been measured: {cfd.side_by_side(288120, 12)} at a time is used" + (f", because {st}" if st else "") + ". \"bohemian-wind cfd measure\" finds the best count.")
    return 0


def _window(text: str) -> None:
    """The answer in a small window: the Start menu entry runs without a console."""
    try:
        import ctypes  # noqa: PLC0415
        ctypes.windll.user32.MessageBoxW(0, text, "Bohemian Wind", 0x40)
    except (ImportError, AttributeError, OSError):
        print(text)


def main(argv=None) -> int:
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser(prog="bohemian-wind cfd", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    st = sub.add_parser("stop", help="end the CFD run that is going on")
    st.add_argument("--window", action="store_true", help="say the outcome in a small window (for the Start menu entry)")
    st.add_argument("--wait", type=float, default=10.0, help="seconds the program has to answer before its solvers are ended directly")
    me = sub.add_parser("measure", help="find how many solvers at a time suit this computer (a few minutes)")
    me.add_argument("--counts", default="", help="for example 1,2,4")
    tr_ = sub.add_parser("trial", help="a real quick run on an invented hill for a few minutes, then stopped: how this computer takes it")
    tr_.add_argument("--minutes", type=float, default=2.0)
    us = sub.add_parser("use", help="choose the count yourself: a number, or auto")
    us.add_argument("count")
    sub.add_parser("status", help="what is running, and what was measured")
    a = ap.parse_args(argv)
    if a.cmd == "stop":
        said = []
        code = stop_from_outside(a.wait, said.append)
        _window("\n".join(said)) if a.window else print("\n".join(said))
        return code
    if a.cmd == "measure":
        try:
            measure([int(c) for c in a.counts.split(",") if c.strip()] or None)
        except cfd.CfdError as e:
            print(f"The measurement did not finish: {e}", file=sys.stderr)
            return 1
        return 0
    if a.cmd == "trial":
        try:
            res = trial(a.minutes)
        except cfd.CfdError as e:
            print(f"The trial did not run: {e}", file=sys.stderr)
            return 1
        return 0 if res["stopped"] else 3
    if a.cmd == "use":
        if a.count.strip().lower() in ("auto", "automatic", "0"):
            use(None)
        elif a.count.strip().isdigit():
            use(int(a.count))
        else:
            print("Give a number of solvers, or auto.", file=sys.stderr)
            return 2
    return status()


if __name__ == "__main__":
    sys.exit(main())
