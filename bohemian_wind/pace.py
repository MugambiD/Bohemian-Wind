"""The program asks Windows for the full speed of the processor.

Bohemian Wind calculates in a program that has no window of its own: the window on the screen belongs to the browser that shows it. Windows gives the
programs at work behind the one in front the slower cores of a laptop and a low clock, and cannot know that the user is waiting for this one. On a laptop on
1 January 2027 the same work, from the layout to its cost, took 8 s at best, and 20 to 30 s behind the browser.

The request holds for this program alone and ends with it. No setting of Windows is changed, no priority is raised, and the CFD solvers stay below the
programs the user works with. BOHEMIAN_WIND_PACE=windows leaves the choice to Windows, for a laptop that has to last on its battery."""
from __future__ import annotations

import os

EXECUTION_SPEED, POWER_THROTTLING = 0x1, 4          # PROCESS_POWER_THROTTLING_EXECUTION_SPEED; ProcessPowerThrottling (processthreadsapi.h)


def _windows():
    import ctypes  # noqa: PLC0415
    from ctypes import wintypes  # noqa: PLC0415

    class State(ctypes.Structure):
        _fields_ = [("Version", wintypes.DWORD), ("ControlMask", wintypes.DWORD), ("StateMask", wintypes.DWORD)]
    k = ctypes.WinDLL("kernel32")
    k.GetCurrentProcess.restype = wintypes.HANDLE
    for f in (k.SetProcessInformation, k.GetProcessInformation):
        f.argtypes, f.restype = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD), wintypes.BOOL
    return k, State, ctypes


def full() -> bool:
    """Ask for it. Whether the system has taken the request: False on a system that has no such thing, which changes nothing."""
    if os.name != "nt" or (os.environ.get("BOHEMIAN_WIND_PACE") or "").strip().lower() == "windows":
        return False
    try:
        k, State, ctypes = _windows()
        s = State(1, EXECUTION_SPEED, 0)            # this program decides about the slowing down, and it is off
        return bool(k.SetProcessInformation(k.GetCurrentProcess(), POWER_THROTTLING, ctypes.byref(s), ctypes.sizeof(s)))
    except (OSError, AttributeError):               # before Windows 10, version 1709
        return False


def asked() -> bool | None:
    """Whether this program runs under that request now; None where the system cannot say."""
    if os.name != "nt":
        return None
    try:
        k, State, ctypes = _windows()
        s = State(1, 0, 0)
        ok = k.GetProcessInformation(k.GetCurrentProcess(), POWER_THROTTLING, ctypes.byref(s), ctypes.sizeof(s))
        return bool(s.ControlMask & EXECUTION_SPEED) and not s.StateMask & EXECUTION_SPEED if ok else None
    except (OSError, AttributeError):
        return None
