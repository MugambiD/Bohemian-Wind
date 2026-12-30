"""Folders for results. Every run and every pack gets a folder of its own: a file of an earlier run can then never
pass for one of the latest, and nothing a user put beside an earlier result is written over."""
from __future__ import annotations

import re
from pathlib import Path


def safe_name(name: str, instead: str = "project") -> str:
    """A name as a folder may carry it on every system: the signs that Windows refuses become "_"."""
    s = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(name or "")).strip(" .")
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", s, re.I):      # names Windows keeps for itself
        s = "_" + s
    return s[:120].rstrip(". ") if s.strip("_ ") else instead


def fresh_folder(parent, name: str, sep: str = "_") -> Path:
    """Makes parent/name and returns it. When that exists already, name_2, name_3 and so on: the names stay readable
    and sort in the order they were made."""
    parent = Path(parent)
    parent.mkdir(parents=True, exist_ok=True)
    for i in range(1, 10_000):
        p = parent / (name if i == 1 else f"{name}{sep}{i}")
        try:
            p.mkdir()
            return p
        except FileExistsError:
            continue
    raise OSError(f"No free folder name left for {name} in {parent}.")
