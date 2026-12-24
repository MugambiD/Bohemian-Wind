"""A stop the user asked for, known to every part of the program that starts solver programs or works for long.

The screen's "Stop" sets it for the run that is going on; a part looks with asked(), or takes current() along into the
threads it starts (a thread does not inherit it).
"""
from __future__ import annotations

import contextlib
import contextvars

_STOP: contextvars.ContextVar = contextvars.ContextVar("stop", default=None)


def current():
    """A function that says whether a stop was asked for, of the run that is going on here."""
    return _STOP.get() or (lambda: False)


def asked() -> bool:
    return bool(current()())


@contextlib.contextmanager
def heed(stop):
    """While this lasts, stop() is what asked() looks at."""
    token = _STOP.set(stop)
    try:
        yield
    finally:
        _STOP.reset(token)
