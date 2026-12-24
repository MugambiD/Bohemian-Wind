"""What the computer goes through while the solvers work: free memory, writing to the disk, paging and the processors'
clock, read every quarter of a minute and kept in a table beside the run (computer.csv).

A run that takes a computer to its knees leaves here what it was short of. Every figure is one the system gives to any
program; where it gives none, the cell stays empty. Nothing leaves the computer.
"""
from __future__ import annotations

import collections
import csv
import ctypes
import os
import re
import threading
import time
from pathlib import Path

from . import cfd

EVERY_S = 15.0
LOOK_S = 0.2                                           # how long the processors are watched to see which of them are at work
LOOKS = 5                                              # and how often, until one is found: the system moves work from one to another at times
BUSY = 0.5                                             # one is at work when it had something to do for this share of that time
LAST = 4                                               # readings the clock of a run is judged on: the last minute
COLUMNS = ("time", "minutes", "solvers_at_work", "memory_free_gb", "disk_written_mb_min", "written_by_the_solvers_mb_min", "paging_mb_min",
           "processor_clock_pct", "microseconds_a_cell_and_iteration", "power", "clock_of_those_at_work_pct")


def of_those_at_work(clocks: list | None, was: list | None, now: list | None) -> float | None:
    """The mean clock of the processors that had something to do between two looks. One that has nothing to do is slowed down to save
    power, and says nothing of how a busy one fares. was, now: (idle, all) of each processor's time."""
    if not clocks or not was or not now or not len(clocks) == len(was) == len(now):
        return None
    busy = [c for c, (i0, t0), (i1, t1) in zip(clocks, was, now) if t1 > t0 and 1.0 - (i1 - i0) / (t1 - t0) >= BUSY]
    return sum(busy) / len(busy) if busy else None


class _DiskPerformance(ctypes.Structure):             # DISK_PERFORMANCE
    _fields_ = [(n, ctypes.c_longlong) for n in ("read", "written", "read_time", "write_time", "idle_time")] + \
               [(n, ctypes.c_ulong) for n in ("reads", "writes", "queue", "splits")] + \
               [("asked_at", ctypes.c_longlong), ("number", ctypes.c_ulong), ("name", ctypes.c_wchar * 8)]


class _Processor(ctypes.Structure):                   # PROCESSOR_POWER_INFORMATION
    _fields_ = [(n, ctypes.c_ulong) for n in ("number", "most_mhz", "now_mhz", "limit_mhz", "deepest", "state")]


class _Spent(ctypes.Structure):                       # SYSTEM_PROCESSOR_PERFORMANCE_INFORMATION
    _fields_ = [(n, ctypes.c_longlong) for n in ("idle", "kernel", "user", "dpc", "interrupt")] + [("interrupts", ctypes.c_ulong)]


class _Windows:
    """Four plain questions to the system, each answered from what it counts anyway: what the disks have written, what
    moved between memory and disk, the processors' clock, and which of them are at work. The performance counters of Windows are not used: the first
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
        self.was, self.spent = self._look(), self._time_spent()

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

    def _clocks(self) -> list | None:
        """Each processor's clock in per cent of the rated one."""
        a = (_Processor * (os.cpu_count() or 1))()
        if self.power.CallNtPowerInformation(11, None, 0, a, ctypes.sizeof(a)) != 0 or not all(x.most_mhz for x in a):
            return None
        return [100.0 * min(x.now_mhz, x.limit_mhz or x.now_mhz) / x.most_mhz for x in a]

    def _time_spent(self) -> list | None:
        """(idle, all) of each processor's time since the computer started. The system counts the idle time as its own, too."""
        a, n = (_Spent * (os.cpu_count() or 1))(), ctypes.c_ulong()
        if self.nt.NtQuerySystemInformation(8, a, ctypes.sizeof(a), ctypes.byref(n)) != 0:
            return None
        return [(x.idle, x.kernel + x.user) for x in a]

    def at_work(self) -> float | None:
        """The clock of the processors at work since this was asked last, in per cent of the rated one."""
        was, self.spent = self.spent, self._time_spent()
        return of_those_at_work(self._clocks(), was, self.spent)

    def find_at_work(self) -> float | None:
        """The same, watched for a moment now. Work that moved from one processor to another in that moment kept neither of them busy:
        then the next moment is watched."""
        for _ in range(LOOKS):
            self.at_work()
            time.sleep(LOOK_S)
            got = self.at_work()
            if got is not None:
                return got
        return None

    def read(self) -> dict:
        now, was = self._look(), self.was
        self.was = now
        minutes = max(1e-6, (now[0] - was[0]) / 60)

        def rate(i, size):
            return (now[i] - was[i]) * size / 1e6 / minutes if None not in (now[i], was[i]) and now[i] >= was[i] else None
        every = self._clocks()
        return {"disk_mb_min": rate(1, 1), "paging_mb_min": rate(2, 4096), "clock_pct": sum(every) / len(every) if every else None,
                "clock_at_work_pct": self.find_at_work() if every else None}

    def close(self) -> None:
        pass


class _Linux:
    def __init__(self):
        self.was, self.spent = self._look(), self._time_spent()

    @staticmethod
    def _look() -> tuple:
        disk = 0
        for line in Path("/proc/diskstats").read_text().splitlines():
            f = line.split()
            if re.fullmatch(r"(sd[a-z]+|vd[a-z]+|xvd[a-z]+|nvme\d+n\d+|mmcblk\d+)", f[2]):
                disk += int(f[9]) * 512
        m = {k: int(v) for k, v in re.findall(r"^(pswpin|pswpout) (\d+)", Path("/proc/vmstat").read_text(), re.M)}
        return time.time(), disk, sum(m.values()) * 4096

    @staticmethod
    def _clocks() -> list | None:
        """Each processor's clock in per cent of the rated one, where the system names a rated one (its highest is another matter)."""
        out = []
        for i in range(os.cpu_count() or 1):
            d = Path(f"/sys/devices/system/cpu/cpu{i}/cpufreq")
            if not (d / "base_frequency").is_file():
                return None
            out.append(100.0 * int((d / "scaling_cur_freq").read_text()) / int((d / "base_frequency").read_text()))
        return out

    @staticmethod
    def _time_spent() -> list | None:
        rows = [[int(v) for v in line.split()[1:9]] for line in Path("/proc/stat").read_text().splitlines() if re.match(r"cpu\d", line)]
        return [(r[3] + r[4], sum(r)) for r in rows]

    at_work, find_at_work = _Windows.at_work, _Windows.find_at_work

    def read(self) -> dict:
        now, was = self._look(), self.was
        self.was = now
        minutes = max(1e-6, (now[0] - was[0]) / 60)
        every = self._clocks()
        return {"disk_mb_min": (now[1] - was[1]) / 1e6 / minutes, "paging_mb_min": (now[2] - was[2]) / 1e6 / minutes,
                "clock_pct": sum(every) / len(every) if every else None, "clock_at_work_pct": self.find_at_work() if every else None}

    def close(self) -> None:
        pass


def system():
    """What can be asked of this computer."""
    return _Windows() if os.name == "nt" else _Linux()


class Meter:
    """Reads the computer every EVERY_S seconds until it is closed, in a thread of its own, and writes each reading to
    the table at once: what was read stays readable when the computer stops answering."""

    def __init__(self, folder, at_work, pace=lambda: None, written=lambda: None):
        self.rows, self.least, self.last = 0, None, {}
        self.clocks = collections.deque(maxlen=LAST)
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
            self._system = system()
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
        if got.get("clock_at_work_pct") is not None and self._at_work():
            self.clocks.append(got["clock_at_work_pct"])
        self.rows += 1
        if self.file:
            def r(v, n=1):
                return "" if v is None else round(v, n) if n else round(v)
            with open(self.file, "a", newline="", encoding="utf-8") as fh:
                csv.writer(fh).writerow([time.strftime("%Y-%m-%d %H:%M:%S"), r((now - self._t0) / 60), self._at_work(), r(free, 2), r(got.get("disk_mb_min")),
                                         r(by_run), r(got.get("paging_mb_min")), r(got.get("clock_pct"), 0), r(self._pace(), 2),
                                         "battery" if power.get("battery") else "battery saver" if power.get("saver") else "mains" if power.get("battery") is False else "",
                                         r(got.get("clock_at_work_pct"), 0)])
        return self.last

    def clock(self) -> float | None:
        """The clock of the processors at work over the last minute, in per cent of the rated one; None until there are readings enough
        or where the system does not say."""
        return sum(self.clocks) / len(self.clocks) if len(self.clocks) == LAST else None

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
        if m.get("clock_at_work_pct") is not None:
            out.append(f"the processors at work at {m['clock_at_work_pct']:.0f} % of their rated clock")
        return ", ".join(out)

    def close(self) -> None:
        self._end.set()
        self._thread.join(2)
        if self._system:
            try:
                self._system.close()
            except Exception:  # noqa: BLE001
                pass
