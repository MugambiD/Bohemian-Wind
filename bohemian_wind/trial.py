"""Whether this copy is a trial build: a setup made from a commit that has not been released.

The build server writes TRIAL.txt into the package of such a setup (packaging/windows/build.py bundle --trial), with the short
number of the commit. The repository and a released setup hold no such file. A trial says so in the name of its setup program, in
the foot line of every screen, under About and in the record of what a project was made with, so that nobody takes it for the
released version of the same number.
"""
from __future__ import annotations

import re
from pathlib import Path

FILE = Path(__file__).with_name("TRIAL.txt")


def commit() -> str:
    """The commit of a trial build, or "" for any other copy."""
    try:
        m = re.match(r"[0-9a-f]{7,40}", FILE.read_text(encoding="ascii").strip())
    except (OSError, UnicodeDecodeError):
        return ""
    return m.group(0)[:7] if m else ""


def version() -> str:
    """The version as a report, a map file or a page that leaves the program names it: a trial is not taken for the release of its number."""
    from . import __version__  # noqa: PLC0415
    c = commit()
    return __version__ + (f" (trial of commit {c}, not a release)" if c else "")
