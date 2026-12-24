"""A stop the user asked for, known to every part of the program that starts solver programs or works for long.

The screen's "Stop" sets it for the run that is going on; a part looks with asked(), or takes current() along into the
threads it starts (a thread does not inherit it). A long loop calls check() on its way: the run ends there, and what it had
written is put back (project.run) or taken away (toolbox.run). A part that waits for somebody else, such as a server on the
internet, waits patiently(), and one that starts another program does it with run(): neither holds a stop up.
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
import subprocess
import threading
import time

EVERY_S = 0.2                    # how often a wait looks whether a stop was asked for
_STOP: contextvars.ContextVar = contextvars.ContextVar("stop", default=None)


class Stopped(RuntimeError):
    """The user asked the run to stop."""


def current():
    """A function that says whether a stop was asked for, of the run that is going on here."""
    return _STOP.get() or (lambda: False)


def asked() -> bool:
    return bool(current()())


def check() -> None:
    """A place where a long calculation can end: raises Stopped when the user has asked for it."""
    if asked():
        raise Stopped("The run was stopped.")


def patiently(call, look=None):
    """The result of call(), or its error, where call() may wait long for somebody else. It runs beside this thread, and a stop does
    not wait with it: it is left to end by itself, and what it brings then is thrown away. So call() looks once more (check) before
    it writes anything. look: something of the caller's own that raises when the user has stopped the run."""
    if look is None and _STOP.get() is None:
        return call()                                    # nobody can ask for a stop here
    out: dict = {}
    here = contextvars.copy_context()

    def work() -> None:
        try:
            out["got"] = here.run(call)
        except BaseException as e:  # noqa: BLE001  (handed on to the caller below)
            out["error"] = e
    t = threading.Thread(target=work, daemon=True)
    t.start()
    while t.is_alive():
        t.join(EVERY_S)
        check()
        if look is not None:
            look()
    if "error" in out:
        raise out["error"]
    return out["got"]


def patient(fn):
    """For a function that waits for the internet all the way through: every call of it is patient."""
    @functools.wraps(fn)
    def call(*a, **k):
        return patiently(lambda: fn(*a, **k))
    return call


def run(cmd, timeout: float | None = None, **how) -> subprocess.CompletedProcess:
    """Another program, run to its end, with what it said. Unlike subprocess.run it ends the program on a stop, and raises Stopped."""
    with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **how) as p:  # noqa: S603
        began = time.monotonic()
        while True:
            try:
                out, err = p.communicate(timeout=EVERY_S)
                return subprocess.CompletedProcess(cmd, p.returncode, out, err)
            except subprocess.TimeoutExpired:
                late = timeout is not None and time.monotonic() - began > timeout
                if late or asked():
                    p.kill()
                    p.communicate()
                    check()
                    raise subprocess.TimeoutExpired(cmd, timeout) from None


@contextlib.contextmanager
def heed(stop):
    """While this lasts, stop() is what asked() looks at."""
    token = _STOP.set(stop)
    try:
        yield
    finally:
        _STOP.reset(token)
