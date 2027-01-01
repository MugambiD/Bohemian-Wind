"""Paths as Windows takes them.

Windows measures a path as it is written, not the place it leads to, and allows 259 characters unless "long paths"
are switched on (they are off on a new PC). A data folder kept as "../../../data" from a project deep in its own
folders passes that length and is reported as missing, although the folder itself has a short path; so does every
file opened through it. Found on a real PC with real mast data, never on Linux.
"""
from __future__ import annotations

import contextlib
import os
import shutil
import time
from pathlib import Path

WINDOWS = os.name == "nt"
WINDOWS_PATH_LIMIT = 259            # characters
EXTENDED = "\\\\?\\"                 # what a path starts with when Windows is to take it whatever its length


def tidy(p) -> Path:
    """On Windows, the path without its steps back to a folder above ("..").

    Windows works such steps out from the text of the path, so doing the same here changes nothing but the length.
    Elsewhere the path is left as it is: there a step back from a linked folder leads to the real folder above it,
    which the text alone does not show.
    """
    p = Path(p)
    if WINDOWS and ".." in p.parts:
        return Path(os.path.normpath(p))
    return p


def extended(p) -> str:
    """The path in the form Windows takes whatever its length: \\\\?\\C:\\..., or \\\\?\\UNC\\server\\... for a folder of the
    network. Elsewhere the full path as it is."""
    text = str(p)
    if not WINDOWS:
        return os.path.abspath(text)
    if text.startswith(EXTENDED):
        return text
    full = os.path.abspath(text)
    return EXTENDED + ("UNC" + full[1:] if full.startswith("\\\\") else full)


def reach(p) -> Path:
    """A path that opens: the one given, or its extended form where Windows would refuse it for its length alone."""
    return Path(extended(p)) if WINDOWS and len(str(p)) > WINDOWS_PATH_LIMIT else Path(p)


def shown(p) -> str:
    """The path as people write it, without the mark of the extended form."""
    text = str(p)
    if text.startswith(EXTENDED + "UNC\\"):
        return "\\\\" + text[len(EXTENDED) + 4:]
    return text[len(EXTENDED):] if text.startswith(EXTENDED) else text


def walk(folder, onerror=None):
    """os.walk that also sees the folders and files whose path is longer than Windows opens by itself: they were passed
    over without a word. Gives (folder, folders, names) as os.walk does; open a file with reach(folder / name)."""
    top = Path(folder)
    if not WINDOWS:
        for here, dirs, names in os.walk(top, onerror=onerror):
            yield Path(here), dirs, names
        return
    root = extended(top)
    for here, dirs, names in os.walk(root, onerror=onerror):
        rel = os.path.relpath(here, root)
        yield top if rel == "." else top / rel, dirs, names


def files(folder) -> list:
    """Every file under a folder, each as a path that opens."""
    return [f for here, _, names in walk(folder) for n in names if (f := reach(here / n)).is_file()]


def too_long(p) -> str:
    """What to add to a "not found" message when the length of the path is the likely reason, else nothing."""
    n = len(shown(p))
    if WINDOWS and n > WINDOWS_PATH_LIMIT:
        return (f" (its path has {n} characters, and Windows allows {WINDOWS_PATH_LIMIT}: move the folder nearer to the "
                "top of the drive, or switch on long paths in Windows)")
    return ""


LOOKED_AT_S = 6.0           # how long a finished file or folder asks again for its last name


def last_name(part, place, wait_s: float | None = None) -> None:
    """The finished file or folder `part` gets its last name `place`.

    Windows refuses that for as long as another program has the file open, or any file in the folder: a virus scan or the
    search index looks at every file that was just written. It is asked again for wait_s seconds (LOOKED_AT_S when none is
    given). After that a copy gets the name, which a program that only reads lets through. An OSError when that is refused
    too: then nothing stands at `place` that did not stand there before, and `part` is whole.
    """
    part, place = Path(part), Path(place)
    until, pause = time.monotonic() + (LOOKED_AT_S if wait_s is None else wait_s), 0.02
    while True:
        try:
            os.replace(part, place)
            return
        except PermissionError:
            if time.monotonic() >= until:
                break
            time.sleep(pause)
            pause = min(0.25, pause * 1.6)
    if place.exists():
        if part.is_dir() or place.is_dir():
            raise PermissionError(13, "Access is denied", str(place))
        put_in_place(part, place, 0.0)
        return
    try:
        if part.is_dir():
            shutil.copytree(part, place)
        else:
            shutil.copy2(part, place)
    except OSError:
        if place.is_dir():
            shutil.rmtree(place, ignore_errors=True)
        else:
            with contextlib.suppress(OSError):
                place.unlink()
        raise
    if part.is_dir():
        shutil.rmtree(part, ignore_errors=True)
    else:
        with contextlib.suppress(OSError):
            part.unlink()


def put_in_place(part, path, wait_s: float = 2.0) -> None:
    """The finished file `part` takes the place of `path` in one piece.

    Windows refuses that for as long as another program has the old file open: a virus scan, a backup, an editor, a script
    that looks at it. It is asked again for wait_s seconds. After that the new content is written into the old file, which a
    program that only reads it lets through; `part` is taken away only when all of it stands there. PermissionError when the
    file stays closed to us: `part` is then still there, whole.
    """
    part, path = Path(part), Path(path)
    until, pause = time.monotonic() + wait_s, 0.02
    while True:
        try:
            os.replace(part, path)
            return
        except PermissionError:
            if time.monotonic() >= until:
                break
            time.sleep(pause)
            pause = min(0.25, pause * 1.6)
    data = part.read_bytes()
    with open(path, "r+b") as f:
        f.write(data)
        f.truncate()
        f.flush()
        with contextlib.suppress(OSError):
            os.fsync(f.fileno())
    with contextlib.suppress(OSError):
        part.unlink()
