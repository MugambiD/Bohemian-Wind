"""The parts of the program are loaded by one thread at a time.

A page asks for several things at once, each answered by a thread of its own, and in the first seconds after the start
each answer brings in the libraries it needs. Python lets threads load side by side. When two of them each wait for a
part that the other is loading, one is given a part that is only half there, and what the user asked for ends with an
error ("partially initialized module 'matplotlib.pyplot'", "deadlock detected by _ModuleLock"). Pressing again worked,
but nobody should have to.

take_turns() makes a thread wait until another has finished loading, whatever the two need. A part that is loaded
already is never waited for. It is called where the program starts (server.serve), not by what a script imports.

Only the standard library is used here.
"""
from __future__ import annotations

import builtins
import importlib
import os
import sys
import threading

WAIT_S = 60.0                    # a turn that does not come: go on as Python does by itself, rather than wait for ever
_turn = threading.RLock()        # the thread that loads may load more: a library brings in others


def _whole(name: str) -> bool:
    """The part is loaded, and not by a thread that is still at it."""
    m = sys.modules.get(name)
    return m is not None and not getattr(getattr(m, "__spec__", None), "_initializing", False)


def _there(name: str, scope, wanted, level: int) -> bool:
    """Everything that one import statement names is loaded and whole."""
    if level:                                                        # from .. import x: said from the package it stands in
        base = (scope or {}).get("__package__") or ""
        for _ in range(level - 1):
            base = base.rpartition(".")[0]
        if not base:
            return False
        name = f"{base}.{name}" if name else base
    if not _whole(name):
        return False
    held = getattr(sys.modules[name], "__dict__", {})                # what is not there is asked for in turn
    return all(_whole(f"{name}.{x}") if f"{name}.{x}" in sys.modules else x in held for x in wanted or ())


def take_turns() -> None:
    """From here on one thread at a time loads. Calling it again changes nothing."""
    # Pictures are only ever drawn into files here. Said before the drawing library is loaded, no part of the program
    # has to change it afterwards, which would reach into the library while another thread is still loading it.
    os.environ["MPLBACKEND"] = "Agg"
    if "matplotlib" in sys.modules:
        sys.modules["matplotlib"].use("Agg")
    real, by_name = builtins.__import__, importlib.import_module
    if getattr(real, "takes_turns", False):
        return

    def in_turn(what, *args):
        turn = _turn
        mine = turn.acquire(timeout=WAIT_S)
        try:
            return what(*args)
        finally:
            if mine:
                turn.release()

    def load(name, globals=None, locals=None, fromlist=(), level=0):  # noqa: A002  (the names Python gives them)
        if _there(name, globals, fromlist, level):
            return real(name, globals, locals, fromlist, level)
        return in_turn(real, name, globals, locals, fromlist, level)

    def import_module(name, package=None):
        if not name.startswith(".") and _whole(name):
            return sys.modules[name]
        return in_turn(by_name, name, package)

    load.takes_turns = import_module.takes_turns = True
    builtins.__import__, importlib.import_module = load, import_module


def _new_turn() -> None:
    """In a copy of this process the thread that held the turn is not there to give it back."""
    global _turn
    _turn = threading.RLock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_new_turn)
