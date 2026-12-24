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


class _DiskPerformance(ctypes.Structure):             # DISK_PERFORMANCE
    _fields_ = [(n, ctypes.c_longlong) for n in ("read", "written", "read_time", "write_time", "idle_time")] + \
               [(n, ctypes.c_ulong) for n in ("reads", "writes", "queue", "splits")] + \
               [("asked_at", ctypes.c_longlong), ("number", ctypes.c_ulong), ("name", ctypes.c_wchar * 8)]


class _Processor(ctypes.Structure):                   # PROCESSOR_POWER_INFORMATION
    _fields_ = [(n, ctypes.c_ulong) for n in ("number", "most_mhz", "now_mhz", "limit_mhz", "deepest", "state")]


class _Windows:
    """Three plain questions to the system, each answered from what it counts anyway: what the disks have written, what
    moved between memory and disk, and the processors' clock. The performance counters of Windows are not used: the first
    look at them can load those of every program that is installed, and nothing here may cost the run any time."""

    def __init__(self):
        k = self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        vp, dw = ctypes.c_void_p, ctypes.c_ulong
        k.CreateFileW.restype, k.CreateFileW.argtypes = vp, (ctypes.c_wchar_p, dw, dw, vp, dw, dw, vp)
        k.DeviceIoControl.restype, k.DeviceIoControl.argtypes = ctypes.c_int, (vp, dw, vp, dw, vp, dw, vp, vp)
        k.CloseHandle.restype, k.CloseHandle.argtypes = ctypes.c_int, (vp,)
        self.nt, self.power = ctypes.WinDLL("ntdll"), ctypes.WinDLL("powrprof")
        self.nt.NtQuerySystemInformation.restype, self.nt.NtQuerySystemInformation.argtypes = ctypes.c_long, (dw, vp, dw, vp)
        self.power.CallNtPowerInformation.restype, self.power.CallNtPowerInformation.argtypes = ctypes.c_long, (ctypes.c_int, vp, dw, vp, dw)
        self.was = self._look()

    def _written(self) -> int | None:
        """Bytes written to all disks since the computer started. A handle that asks for no access may be had by any user."""
        total, seen = 0, False
        for i in range(16):
            h = self.k.CreateFileW(f"\\\\.\\PhysicalDrive{i}", 0, 3, None, 3, 0, None)
            if h in (None, ctypes.c_void_p(-1).value):
                break
            try:
                d, n = _DiskPerformance(), ctypes.c_ulong()
                if self.k.DeviceIoControl(h, 0x70020, None, 0, ctypes.byref(d), ctypes.sizeof(d), ctypes.byref(n), None):
                    total, seen = total + d.written, True
            finally:
                self.k.CloseHandle(h)
        return total if seen else None

    def _paged(self) -> int | None:
        """Pages read from and written to the disk for want of memory since the computer started (SYSTEM_PERFORMANCE_INFORMATION)."""
        buf, n = (ctypes.c_ulong * 256)(), ctypes.c_ulong()
        if self.nt.NtQuerySystemInformation(2, buf, ctypes.sizeof(buf), ctypes.byref(n)) != 0:
            return None
        return buf[20] + buf[24]                       # PageReadCount and DirtyPagesWriteCount

    def _look(self) -> tuple:
        return time.time(), self._written(), self._paged()

    def _clock(self) -> float | None:
        n = os.cpu_count() or 1
        a = (_Processor * n)()
        if self.power.CallNtPowerInformation(11, None, 0, a, ctypes.sizeof(a)) != 0 or not a[0].most_mhz:
            return None
        return 100.0 * sum(min(x.now_mhz, x.limit_mhz or x.now_mhz) / x.most_mhz for x in a if x.most_mhz) / n

    def read(self) -> dict:
        now, was = self._look(), self.was
        self.was = now
        minutes = max(1e-6, (now[0] - was[0]) / 60)

        def rate(i, size):
            return (now[i] - was[i]) * size / 1e6 / minutes if None not in (now[i], was[i]) and now[i] >= was[i] else None
        return {"disk_mb_min": rate(1, 1), "paging_mb_min": rate(2, 4096), "clock_pct": self._clock()}

    def close(self) -> None:
        pass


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
        self._system = None
        try:
            with open(self.file, "w", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerow(COLUMNS)
        except OSError:
            self.file = None
        self._thread = threading.Thread(target=self._go, daemon=True)
        self._thread.start()

    def _go(self) -> None:
        try:                                           # here and not before the run: nothing the system is slow to answer may hold the solvers up
            self._system = _Windows() if os.name == "nt" else _Linux()
        except Exception:  # noqa: BLE001  (a computer that gives no counters is measured by its memory alone)
            self._system = None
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
        self._thread.join(2)
        if self._system:
            try:
                self._system.close()
            except Exception:  # noqa: BLE001
                pass
