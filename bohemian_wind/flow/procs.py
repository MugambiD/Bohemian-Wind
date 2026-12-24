"""The solver programs this program starts: known for certain, and never left behind.

A process number names nobody for long: the system gives it out again. With the moment the process started it names one
process for good. Every solver is written down with both, and a stop or a clean-up ends only a process that still has
both. Whatever else runs on the computer is left alone.

The solvers end with the program, however it ends (closed, crashed, or ended in Task Manager):

  * Windows: they belong to a job object that the system closes with the program, and closing it ends them.
  * Linux: each asks the system for a kill signal when the program ends (setpriv --pdeathsig, where there is one).
  * Everywhere: a guard, a small process of this very file, waits for the end of the program. It ends what is still at
    work, takes the case folder away and leaves a note for the next start.

A start of the program looks once more (solvers.tidy), for the day when the guard was ended too.

Only the standard library is used here: the guard starts in a moment and is no more than a bare Python.
"""
from __future__ import annotations

import ctypes
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

NO_WINDOW = 0x08000000             # subprocess.CREATE_NO_WINDOW, by number so that this file reads the same everywhere
LEFT = "cfd-left-"                 # the note a clean-up leaves for the next start: cfd-left-<number of the program>.json


# ---------- one process, for certain ----------

class _FileTime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_ulong), ("high", ctypes.c_ulong)]


def _k32():
    """kernel32 with the argument types said: a handle is wider than a plain number on 64-bit Windows."""
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    vp, dw, boo = ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int
    for name, res, args in (("OpenProcess", vp, (dw, boo, dw)), ("CloseHandle", boo, (vp,)), ("TerminateProcess", boo, (vp, ctypes.c_uint)),
                            ("WaitForSingleObject", dw, (vp, dw)), ("GetProcessTimes", boo, (vp,) + (ctypes.POINTER(_FileTime),) * 4),
                            ("CreateJobObjectW", vp, (vp, ctypes.c_wchar_p)), ("AssignProcessToJobObject", boo, (vp, vp)),
                            ("SetInformationJobObject", boo, (vp, ctypes.c_int, vp, dw)), ("GetProcessIoCounters", boo, (vp, vp))):
        f = getattr(k, name)
        f.restype, f.argtypes = res, args
    return k


_QUERY, _TERMINATE, _SYNCHRONIZE, _STILL_AT_WORK = 0x1000, 0x0001, 0x00100000, 0x102


def _born_of(k, h) -> str | None:
    if k.WaitForSingleObject(h, 0) != _STILL_AT_WORK:          # it has ended; somebody still holds its handle
        return None
    t = [_FileTime() for _ in range(4)]
    return str((t[0].high << 32) | t[0].low) if k.GetProcessTimes(h, *(ctypes.byref(x) for x in t)) else None


def born(pid) -> str | None:
    """When the process with this number started, as the system counts it; None when no such process is at work."""
    try:
        pid = int(pid)
        if pid <= 0:
            return None
        if os.name == "nt":
            k = _k32()
            h = k.OpenProcess(_QUERY | _SYNCHRONIZE, 0, pid)
            if not h:
                return None
            try:
                return _born_of(k, h)
            finally:
                k.CloseHandle(h)
        stat = Path(f"/proc/{pid}/stat")
        if stat.is_file():
            rest = stat.read_text().rpartition(")")[2].split()     # the name before it may hold blanks and brackets
            if rest[0] in "ZX":                                     # ended, and not yet waited for
                return None
            boot = Path("/proc/sys/kernel/random/boot_id")
            return f"{boot.read_text()[:8] if boot.is_file() else ''}-{rest[19]}"
        if Path("/proc/self").exists():
            return None
        out = subprocess.run(["ps", "-o", "state=,lstart=", "-p", str(pid)], capture_output=True, text=True, timeout=10).stdout.strip()
        return None if not out or out.startswith("Z") else out.split(None, 1)[1]
    except (OSError, ValueError, IndexError, AttributeError, subprocess.SubprocessError):
        return None


def same(pid, start: str | None) -> bool:
    """Whether the process that was written down is still at work: this number, started at that moment."""
    return bool(start) and born(pid) == start


def end(pid, start: str | None) -> bool:
    """End that process, and no other: a number that belongs to another process by now is left alone. True when it was
    at work and has been ended."""
    if not start:
        return False
    try:
        if os.name == "nt":
            k = _k32()
            h = k.OpenProcess(_QUERY | _SYNCHRONIZE | _TERMINATE, 0, int(pid))
            if not h:
                return False
            try:                                               # the look and the end are of one handle: nothing can come in between
                if _born_of(k, h) != start or not k.TerminateProcess(h, 1):
                    return False
                k.WaitForSingleObject(h, 5000)
                return True
            finally:
                k.CloseHandle(h)
        if born(pid) != start:
            return False
        os.kill(int(pid), signal.SIGKILL)
        return True
    except (OSError, ValueError, AttributeError):
        return False


# ---------- the solvers end with the program ----------

class _Io(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in ("reads", "writes", "others", "read_bytes", "written_bytes", "other_bytes")]


class _Basic(ctypes.Structure):
    _fields_ = [("a", ctypes.c_longlong), ("b", ctypes.c_longlong), ("flags", ctypes.c_ulong), ("c", ctypes.c_size_t), ("d", ctypes.c_size_t),
                ("e", ctypes.c_ulong), ("f", ctypes.c_size_t), ("g", ctypes.c_ulong), ("h", ctypes.c_ulong)]


class _Extended(ctypes.Structure):                              # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
    _fields_ = [("basic", _Basic), ("io", _Io), ("i", ctypes.c_size_t), ("j", ctypes.c_size_t), ("k", ctypes.c_size_t), ("l", ctypes.c_size_t)]


_JOB = None


def bind(p: subprocess.Popen) -> bool:
    """Windows: tie a solver to this program, so that the system ends it when the program ends in whatever way. True
    when it is tied. Elsewhere the ways named above do it."""
    global _JOB  # noqa: PLW0603  (one job object for the life of the program: its end is what ends the solvers)
    if os.name != "nt":
        return False
    try:
        k = _k32()
        if _JOB is None:
            job = k.CreateJobObjectW(None, None)
            info = _Extended()
            info.basic.flags = 0x2000                          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not job or not k.SetInformationJobObject(job, 9, ctypes.byref(info), ctypes.sizeof(info)):
                return False
            _JOB = job
        return bool(k.AssignProcessToJobObject(_JOB, int(p._handle)))  # noqa: SLF001
    except (OSError, AttributeError, ValueError, ctypes.ArgumentError):
        return False


def tied(cmd: list) -> list:
    """Linux: the command with a word to the system to end it when this program ends."""
    if os.name == "nt" or not sys.platform.startswith("linux"):
        return cmd
    s = shutil.which("setpriv")
    return [s, "--pdeathsig", "KILL", *cmd] if s else cmd


def written_mb(p: subprocess.Popen) -> float | None:
    """Megabytes a solver has written so far, as the system counts them; None when it does not say."""
    try:
        if os.name == "nt":
            io = _Io()
            return io.written_bytes / 1e6 if _k32().GetProcessIoCounters(int(p._handle), ctypes.byref(io)) else None  # noqa: SLF001
        for line in Path(f"/proc/{p.pid}/io").read_text().splitlines():
            if line.startswith("wchar:"):
                return int(line.split()[1]) / 1e6
    except (OSError, AttributeError, ValueError):
        pass
    return None


# ---------- what is left behind ----------

def remove(folder, seconds: float = 20.0) -> bool:
    """Take a case folder away. A solver that has just been ended, or a virus scanner, can hold a file of it for a
    moment on Windows: tried again until it is gone. True when it is."""
    folder, t = Path(folder), time.time()
    while folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
        if not folder.exists():
            break
        if time.time() - t > seconds:
            return False
        time.sleep(0.25)
    return True


def read(record) -> dict | None:
    try:
        d = json.loads(Path(record).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def write(path, d: dict) -> None:
    """All of it or nothing: a reader never finds half a record."""
    path = Path(path)
    part = path.with_name(path.name + ".part")
    part.write_text(json.dumps(d), encoding="utf-8")
    for _ in range(20):
        try:
            os.replace(part, path)
            return
        except OSError:                                        # Windows: another program is reading the old one this very moment
            time.sleep(0.05)
    path.write_text(json.dumps(d), encoding="utf-8")


def is_case_folder(folder) -> bool:
    """A folder this program made for its cases: never anything else is taken away."""
    p = Path(folder) if folder else None
    return bool(p and p.name.startswith("bw-cfd-") and p.is_dir() and not p.is_symlink())


def clear(record, wait_s: float = 5.0) -> dict | None:
    """After a program that ended in the middle of its CFD run: end the solvers it left, take its case folder away, and
    leave a note of it. None when there is nothing to clear, or when that program is still at work."""
    record = Path(record)
    d = read(record)
    if d is None:
        return None
    t = time.time()
    while same(d.get("pid"), d.get("born")):                   # it lets go of the guard a moment before it is gone
        if time.time() - t > wait_s:
            return None
        time.sleep(0.1)
    ended = sum(end(s.get("pid"), s.get("born")) for s in d.get("solvers") or [])
    work = d.get("work")
    had = is_case_folder(work)
    gone = remove(work) if had else True
    note = {"at": time.strftime("%Y-%m-%d %H:%M"), "started": d.get("started"), "what": d.get("what") or "run", "ended": ended,
            "folder": work if had else None, "removed": gone}
    try:
        record.with_name(str(d.get("stop") or "cfd-stop")).unlink(missing_ok=True)
        record.unlink()                                        # who takes the record away writes the note: it is said once
        write(record.with_name(f"{LEFT}{d.get('pid')}.json"), note)
    except OSError:
        pass
    return note


class Guard:
    """Waits beside the program while solvers are at work. It holds one end of a pipe; the system closes the other end
    with the program, whatever ended it."""

    def __init__(self, record):
        self.p = None
        flags = NO_WINDOW if os.name == "nt" else 0
        try:
            self.p = subprocess.Popen([sys.executable, "-I", "-S", str(Path(__file__).resolve()), str(record)], stdin=subprocess.PIPE,  # noqa: S603
                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=str(Path(record).parent), creationflags=flags,
                                      start_new_session=os.name != "nt")
        except (OSError, ValueError):
            pass                                               # without it the ways of the system and the next start remain

    def close(self) -> None:
        """The run ended in order, and its record is gone: the guard finds nothing to do and ends."""
        if self.p is None:
            return
        try:
            self.p.stdin.close()
            self.p.wait(10)
        except (OSError, subprocess.TimeoutExpired):
            pass


def main(argv: list) -> int:
    record = Path(argv[0])
    try:
        while os.read(0, 4096):                                # nothing is ever sent: this returns when the program is gone
            pass
    except OSError:
        pass
    # The pipe can close a moment before the program is gone, and a start without one closes it at once: from here on
    # the program itself is watched. A run that ended in order has taken its record away, and there is nothing to do.
    while record.is_file():
        d = read(record)
        if d is not None and not same(d.get("pid"), d.get("born")):
            clear(record)
            break
        time.sleep(0.25)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
