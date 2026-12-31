"""A folder as deep as people keep them, and the limit that Windows sets to the length of a path.

Windows opens no path of 260 characters or more unless "long paths" are switched on, which they are not on a new PC. The build
server's Windows has them on, so nothing there shows a file name that is too long for a user. Here the limit is laid over
Python's own ways to open and make files, on any system.
"""
import builtins
import contextlib
import errno
import io
import os
from pathlib import Path

LIMIT = 259                    # characters of a file's path; a folder is given twelve fewer, room for a name of the old form
DEEP = 119                     # the folder of the Ethiopia demonstration on the desktop of a Windows account with a long name


def folder(tmp_path, n: int = DEEP) -> Path:
    """A folder inside tmp_path whose whole path has n characters."""
    p = Path(tmp_path)
    while n - len(str(p)) > 60:
        p = p / ("a folder with a long name " + "x" * 20)
    left = n - len(str(p)) - 1
    assert left > 0, f"{tmp_path} is longer than {n} characters itself"
    p = p / ("p" * left)
    p.mkdir(parents=True)
    assert len(str(p)) == n
    return p


@contextlib.contextmanager
def windows_limit(seen: list | None = None):
    """Inside it a path longer than Windows takes is not found, as there. seen: takes every path that was asked for."""
    was = {"open": builtins.open, "io": io.open, "mkdir": os.mkdir, "os_open": os.open, "replace": os.replace, "rename": os.rename}

    def check(p, most: int = LIMIT) -> None:
        if isinstance(p, (str, bytes, os.PathLike)):
            text = os.path.abspath(os.fsdecode(p))
            if seen is not None:
                seen.append(text)
            if len(text) > most:
                raise FileNotFoundError(errno.ENOENT, "No such file or directory", text)

    def one(name, most=LIMIT):
        def inner(p, *a, **k):
            check(p, most)
            return was[name](p, *a, **k)
        return inner

    def two(name):
        def inner(a, b, **k):
            check(a), check(b)
            return was[name](a, b, **k)
        return inner
    builtins.open, io.open, os.open, os.mkdir = one("open"), one("io"), one("os_open"), one("mkdir", LIMIT - 12)
    os.replace, os.rename = two("replace"), two("rename")
    try:
        yield
    finally:
        builtins.open, io.open, os.open, os.mkdir, os.replace, os.rename = (was[k] for k in ("open", "io", "os_open", "mkdir", "replace", "rename"))
