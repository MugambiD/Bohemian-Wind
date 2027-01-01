"""Performance numbers anyone can repeat on their own computer: how long the program takes to start, to run the
demonstration's six steps, to give a live preview, and how much memory it used.

    bohemian-wind bench                    # prints a table and writes bench-<date>.json in the current folder
    bohemian-wind bench --out numbers.json
    bohemian-wind bench --quick            # start-up, the measurement step and the preview only

Nothing leaves the computer: the demonstration is built from invented data on this machine, and the program's window
is started on this computer only, answering its own requests. The numbers are kept with the computer's description
(processor, cores, memory, operating system), so two computers can be compared. The demonstration project is made
in a temporary folder and removed afterwards unless --keep names a folder.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import shutil
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from . import APP_NOTICE, __version__

STEPS = ("data", "longterm", "map", "layout", "environment", "pack")


def peak_memory_mb() -> float | None:
    """The most memory this process has held so far, in MB (None where the system does not say)."""
    try:
        if sys.platform == "win32":
            import ctypes  # noqa: PLC0415
            from ctypes import wintypes  # noqa: PLC0415

            class PMC(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD), ("PeakWorkingSetSize", ctypes.c_size_t),
                            ("WorkingSetSize", ctypes.c_size_t), ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaPagedPoolUsage", ctypes.c_size_t), ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                            ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                            ("PeakPagefileUsage", ctypes.c_size_t)]
            pmc = PMC()
            pmc.cb = ctypes.sizeof(PMC)
            me, ask = ctypes.WinDLL("kernel32").GetCurrentProcess, ctypes.WinDLL("psapi").GetProcessMemoryInfo
            me.restype, ask.argtypes = wintypes.HANDLE, (wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD)      # a handle is as wide as an address: without this Windows refuses it
            ok = ask(me(), ctypes.byref(pmc), pmc.cb)
            return round(pmc.PeakWorkingSetSize / 2 ** 20, 1) if ok else None
        import resource  # noqa: PLC0415
        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return round(peak / (2 ** 20 if sys.platform == "darwin" else 2 ** 10), 1)
    except Exception:  # noqa: BLE001
        return None


def machine() -> dict:
    """What the numbers were measured on."""
    ram = None
    try:
        if sys.platform == "win32":
            import ctypes  # noqa: PLC0415

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            ms = MS()
            ms.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(ms))
            ram = ms.ullTotalPhys
        elif hasattr(os, "sysconf"):
            ram = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES")
    except Exception:  # noqa: BLE001
        ram = None
    return {"system": f"{platform.system()} {platform.release()}", "machine": platform.machine(),
            "processor": platform.processor() or "", "cores": os.cpu_count(), "memory_gb": round(ram / 2 ** 30, 1) if ram else None,
            "python": platform.python_version(), "frozen": bool(getattr(sys, "frozen", False))}


def _time(fn):
    t0 = time.perf_counter()
    out = fn()
    return time.perf_counter() - t0, out


def run(quick: bool = False, keep=None, log=print) -> dict:
    """Measure; return the record (see the module's text)."""
    rec = {"program": f"Bohemian Wind {__version__}", "when": datetime.now().isoformat(timespec="seconds"), "computer": machine(),
           "quick": quick, "seconds": {}, "notes": [], "notice": APP_NOTICE}
    s = rec["seconds"]
    work = Path(keep) if keep else Path(tempfile.mkdtemp(prefix="bohemian-bench-"))
    try:
        # start-up: the window's engine starts and answers its first page and its first state
        from .app.server import serve  # noqa: PLC0415
        t0 = time.perf_counter()
        server, app, url = serve(8790, open_browser=False, quiet=True)
        import threading  # noqa: PLC0415
        th = threading.Thread(target=server.serve_forever, daemon=True)
        th.start()
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                r.read()
            s["start_to_first_page"] = time.perf_counter() - t0
            req = urllib.request.Request(url.rstrip("/") + "/api/state", headers={"X-BW-Token": app.token})
            with urllib.request.urlopen(req, timeout=60) as r:
                r.read()
            s["start_to_first_state"] = time.perf_counter() - t0
        finally:
            server.shutdown()
            server.server_close()
        log(f"Start-up: first page {s['start_to_first_page']:.2f} s")

        from . import demo  # noqa: PLC0415
        folder = work / "Bench demonstration"
        if folder.exists():
            shutil.rmtree(folder)
        s["make_demo_project"], project = _time(lambda: demo.create(folder))
        log(f"Demonstration project made in {s['make_demo_project']:.1f} s")
        steps = STEPS if not quick else ("data",)
        for step in steps:
            s[f"step_{step}"], _ = _time(lambda st=step: project.run(st, log=lambda m: None))
            log(f"Step {step}: {s[f'step_{step}']:.1f} s")
        data = project.result("data") or {}
        n = data.get("records") or data.get("n_records")
        if n and s.get("step_data"):
            rec["records_per_second"] = round(float(n) / s["step_data"])
        if not quick:
            s["six_steps"] = sum(s[f"step_{st}"] for st in STEPS)
            from . import preview  # noqa: PLC0415
            s["preview_prepare"], ctx = _time(lambda: preview.Context(project))
            turbines = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in ctx.base]
            turbines[0] = {**turbines[0], "lat": turbines[0]["lat"] + 0.0027}          # about 300 m to the north
            times = [_time(lambda: preview.estimate(ctx, turbines))[0] for _ in range(5)]
            s["preview_one_move_median"] = sorted(times)[2]
            log(f"Preview of one move: {1000 * s['preview_one_move_median']:.1f} ms")
        else:
            rec["notes"].append("Quick: the wind map, layout, noise and flicker, permitting evidence and the preview were not timed.")
        rec["peak_memory_mb"] = peak_memory_mb()
        rec["notes"].append("The demonstration is a small site (10 turbines, invented mast of 14 months): a real project with "
                            "more data, a larger map or CFD takes longer.")
    finally:
        if not keep:
            shutil.rmtree(work, ignore_errors=True)
    rec["seconds"] = {k: round(v, 3) for k, v in s.items()}
    return rec


def text(rec: dict) -> str:
    c = rec["computer"]
    lines = [f"{rec['program']} on {c['system']}, {c['cores']} cores" + (f", {c['memory_gb']:g} GB" if c["memory_gb"] else "")
             + (f", {c['processor']}" if c["processor"] else ""), ""]
    for k, v in rec["seconds"].items():
        lines.append(f"  {k.replace('_', ' '):<30} {v * 1000:8.1f} ms" if v < 1 else f"  {k.replace('_', ' '):<30} {v:8.2f} s")
    if rec.get("records_per_second"):
        lines.append(f"  {'mast records per second':<30} {rec['records_per_second']:8d}")
    if rec.get("peak_memory_mb"):
        lines.append(f"  {'peak memory':<30} {rec['peak_memory_mb']:8.0f} MB")
    return "\n".join(lines + [""] + rec["notes"])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bohemian-wind bench", description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", help="where to write the numbers (JSON); default bench-<date>.json in this folder")
    ap.add_argument("--quick", action="store_true", help="start-up, the measurement step and the preview's set-up only")
    ap.add_argument("--keep", help="make the demonstration project in this folder and keep it")
    args = ap.parse_args(argv)
    rec = run(quick=args.quick, keep=args.keep)
    out = Path(args.out or f"bench-{datetime.now():%Y%m%d-%H%M}.json")
    out.write_text(json.dumps(rec, indent=1), encoding="utf-8")
    print("\n" + text(rec) + f"\n\nWritten to {out.resolve()}")
    return 0
