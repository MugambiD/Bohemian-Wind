"""What the computer goes through while the solvers work: free memory, writing to the disk, paging and the processors'
clock, read every quarter of a minute and kept in a table beside the run (computer.csv).

A run that takes a computer to its knees leaves here what it was short of. Every figure is one the system gives to any
program; where it gives none, the cell stays empty. Nothing leaves the computer.
"""
from __future__ import annotations

import csv
import ctypes
import os
import re
import threading
import time
from pathlib import Path

from . import cfd

EVERY_S = 15.0
COLUMNS = ("time", "minutes", "solvers_at_work", "memory_free_gb", "disk_written_mb_min", "written_by_the_solvers_mb_min", "paging_mb_min",
           "processor_clock_pct", "microseconds_a_cell_and_iteration", "power")
COUNTERS = {"disk": r"\PhysicalDisk(_Total)\Disk Write Bytes/sec", "paging": r"\Memory\Pages/sec",
            "clock": r"\Processor Information(_Total)\% Processor Performance"}


class _Value(ctypes.Structure):                       # PDH_FMT_COUNTERVALUE holding a double
    _fields_ = [("status", ctypes.c_ulong), ("value", ctypes.c_double)]


class _Windows:
    """The system's own performance counters, asked for by their English names so that they work in every language."""

    def __init__(self):
        self.pdh = ctypes.WinDLL("pdh")
        vp, dw, ws = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_wchar_p
        for name, args in (("PdhOpenQueryW", (ws, ctypes.c_size_t, vp)), ("PdhAddEnglishCounterW", (vp, ws, ctypes.c_size_t, vp)),
                           ("PdhCollectQueryData", (vp,)), ("PdhGetFormattedCounterValue", (vp, dw, vp, vp)), ("PdhCloseQuery", (vp,))):
            f = getattr(self.pdh, name)
            f.restype, f.argtypes = ctypes.c_long, args
        self.q = ctypes.c_void_p()
        if self.pdh.PdhOpenQueryW(None, 0, ctypes.byref(self.q)):
            raise OSError("no performance counters")
        self.c = {}
        for k, path in COUNTERS.items():
            h = ctypes.c_void_p()
            if self.pdh.PdhAddEnglishCounterW(self.q, path, 0, ctypes.byref(h)) == 0:
                self.c[k] = h
        self.pdh.PdhCollectQueryData(self.q)           # a rate is the change since the look before

    def read(self) -> dict:
        self.pdh.PdhCollectQueryData(self.q)
        out = {}
        for k, h in self.c.items():
            v = _Value()
            if self.pdh.PdhGetFormattedCounterValue(h, 0x200 | 0x8000, None, ctypes.byref(v)) == 0:       # as a double, not cut at 100
                out[k] = float(v.value)
        return {"disk_mb_min": out["disk"] * 60 / 1e6 if "disk" in out else None,
                "paging_mb_min": out["paging"] * 4096 * 60 / 1e6 if "paging" in out else None, "clock_pct": out.get("clock")}

    def close(self) -> None:
        self.pdh.PdhCloseQuery(self.q)


class _Linux:
    def __init__(self):
        self.was = self._look()

    @staticmethod
    def _look() -> tuple:
        disk = 0
        for line in Path("/proc/diskstats").read_text().splitlines():
            f = line.split()
            if re.fullmatch(r"(sd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+)", f[2]):
                disk += int(f[9]) * 512
        m = {k: int(v) for k, v in re.findall(r"^(pswpin|pswpout) (\d+)", Path("/proc/vmstat").read_text(), re.M)}
        return time.time(), disk, sum(m.values()) * 4096

    def read(self) -> dict:
        now, was = self._look(), self.was
        self.was = now
        minutes = max(1e-6, (now[0] - was[0]) / 60)
        cpu0 = Path("/sys/devices/system/cpu/cpu0/cpufreq")
        clock = None
        if (cpu0 / "scaling_cur_freq").is_file() and (cpu0 / "cpuinfo_max_freq").is_file():
            clock = 100.0 * int((cpu0 / "scaling_cur_freq").read_text()) / int((cpu0 / "cpuinfo_max_freq").read_text())
        return {"disk_mb_min": (now[1] - was[1]) / 1e6 / minutes, "paging_mb_min": (now[2] - was[2]) / 1e6 / minutes, "clock_pct": clock}

    def close(self) -> None:
        pass


class Meter:
    """Reads the computer every EVERY_S seconds until it is closed, in a thread of its own, and writes each reading to
    the table at once: what was read stays readable when the computer stops answering."""

    def __init__(self, folder, at_work, pace=lambda: None, written=lambda: None):
        self.rows, self.least, self.last = 0, None, {}
        self._at_work, self._pace, self._written = at_work, pace, written
        self._t0, self._was = time.time(), (time.time(), None)
        self._end = threading.Event()
        self.file = Path(folder) / "computer.csv"
        try:
            self._system = _Windows() if os.name == "nt" else _Linux()
        except Exception:  # noqa: BLE001  (a computer that gives no counters is measured by its memory alone)
            self._system = None
        try:
            with open(self.file, "w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerow(COLUMNS)
        except OSError:
            self.file = None
        self._thread = threading.Thread(target=self._go, daemon=True)
        self._thread.start()

    def _go(self) -> None:
        while not self._end.wait(EVERY_S):
            try:
                self.look()
            except Exception:  # noqa: BLE001  (a reading that fails is left out; the run goes on)
                continue

    def look(self) -> dict:
        now = time.time()
        got = self._system.read() if self._system else {}
        free = cfd.memory_gb(free=True)
        mb = self._written()
        t, was = self._was
        by_run = (mb - was) / max(1e-6, (now - t) / 60) if mb is not None and was is not None else None
        self._was = (now, mb)
        power = cfd.power_state()
        self.least = free if self.least is None else min(self.least, free)
        self.last = {**got, "free_gb": free, "by_run_mb_min": by_run}
        self.rows += 1
        if self.file:
            def r(v, n=1):
                return "" if v is None else round(v, n)
            with open(self.file, "a", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerow([time.strftime("%Y-%m-%d %H:%M:%S"), r((now - self._t0) / 60), self._at_work(), r(free, 2), r(got.get("disk_mb_min")),
                                         r(by_run), r(got.get("paging_mb_min")), r(got.get("clock_pct"), 0), r(self._pace(), 2),
                                         "battery" if power.get("battery") else "battery saver" if power.get("saver") else "mains" if power.get("battery") is False else ""])
        return self.last

    def words(self) -> str:
        """For the run's log: "9.8 GB of memory free (least so far 9.1), 14 MB a minute written to the disk"."""
        m = self.last
        if not m:
            return ""
        out = [f"{m['free_gb']:.1f} GB of memory free (least so far {self.least:.1f})"]
        disk = m.get("disk_mb_min") if m.get("disk_mb_min") is not None else m.get("by_run_mb_min")
        if disk is not None:
            out.append(f"{disk:.0f} MB a minute written to the disk")
        if (m.get("paging_mb_min") or 0) >= 60:
            out.append(f"{m['paging_mb_min']:.0f} MB a minute moved between memory and disk for want of memory")
        if m.get("clock_pct") is not None and os.name == "nt":
            out.append(f"processors at {m['clock_pct']:.0f} % of their rated clock")
        return ", ".join(out)

    def close(self) -> None:
        self._end.set()
        self._thread.join(5)
        if self._system:
            try:
                self._system.close()
            except Exception:  # noqa: BLE001
                pass
