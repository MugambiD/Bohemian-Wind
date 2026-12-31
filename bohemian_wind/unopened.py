"""Files of a data folder that could not be opened or read: what is said about them, and where.

A logger file that cannot be opened used to be counted in the working log only, and the checks then reported the time
it covers as a gap in the measurements. It is a different thing: the mast measured, and the file is there. So it is the
first finding of the checks, an open point of the stage review and of the reports, and a gap in the same days names it.

A raw file (.rld) that has no text is told the same way, by the reason that its converter gave (convert.py).
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from . import paths

FILE = "unopened.json"
LISTED = 3                                  # folders named in the sentence; the file in the run folder has them all
_DAY = re.compile(r"(?<!\d)((?:19|20)\d\d)([-_.]?)(0[1-9]|1[0-2])\2(0[1-9]|[12]\d|3[01])(?!\d)")


def days_in(name: str) -> list:
    """The dates written in a file's or a folder's name (20260211, 2026-02-11 or 2026_02_11)."""
    out = []
    for y, _, m, d in _DAY.findall(str(name)):
        try:
            out.append(date(int(y), int(m), int(d)))
        except ValueError:
            continue
    return out


def ignore(name: str) -> bool:
    """The lock file Excel and Word keep beside an open document is nobody's data."""
    return Path(paths.shown(name)).name.startswith("~$")


def rows(found: list) -> list:
    """[(path, why)] as {"file", "folder", "why", "from", "to"}, each file once. The dates are those the file's name
    holds, else those of its folder."""
    out, seen = [], set()
    for f, why in found:
        p = Path(paths.shown(f))
        if str(p) in seen or ignore(p):
            continue
        seen.add(str(p))
        days, by = days_in(p.name), "file"
        if not days:
            days, by = days_in(p.parent.name), "folder"
        out.append({"file": p.name, "folder": str(p.parent), "why": str(why).strip().rstrip("."),
                    "from": f"{min(days):%Y-%m-%d}" if days else "", "to": f"{max(days):%Y-%m-%d}" if days else "", "dates_by": by if days else ""})
    return sorted(out, key=lambda r: (r["folder"], r["file"]))


def _span(group: list) -> str:
    known = [r for r in group if r["from"]]
    if not known:
        return "their dates are not in the names"
    a, b = (date.fromisoformat(f(r[k] for r in known)) for f, k in ((min, "from"), (max, "to")))
    by = "the names of the files" if all(r["dates_by"] == "file" for r in known) else "the name of the folder"
    return (f"{a:%d %b %Y} to {b:%d %b %Y}" if a != b else f"{a:%d %b %Y}") + f" by {by}"


def _raw(rs: list) -> str:
    """The sentence on raw files that were not converted to text, by the reason, "" without any."""
    if not rs:
        return ""
    n, by = len(rs), {}
    for r in rs:
        by.setdefault(r["why"], []).append(r)
    each = sorted(by.items(), key=lambda q: -len(q[1]))
    parts = [f"{len(g):,} because {why[0].lower() + why[1:] if why[:1] == 'T' else why} ({g[0]['file']}{f' and {len(g) - 1:,} more' if len(g) > 1 else ''}; {_span(g)})" for why, g in each[:LISTED]]
    return (f"{n:,} raw file{'' if n == 1 else 's'} (.rld) of the data folder {'was' if n == 1 else 'were'} not converted to text, so what {'it holds' if n == 1 else 'they hold'} is missing from every result: "
            f"{'; '.join(parts)}{f'; and others for {len(each) - LISTED} more reasons' if len(each) > LISTED else ''}. A gap in the same days need not be one in the measurements.")


def finding(rs: list) -> str:
    """The first finding of the checks, or "" when every file was opened."""
    raw, rs = [r for r in rs if r["file"].lower().endswith(".rld")], [r for r in rs if not r["file"].lower().endswith(".rld")]
    if not rs:
        return _raw(raw)
    n, by = len(rs), {}
    for r in rs:
        by.setdefault(r["folder"], []).append(r)
    parts = [f"{len(g):,} in the folder \u201c{Path(folder).name}\u201d ({_span(g)}; {g[0]['why']})" for folder, g in list(by.items())[:LISTED]]
    more = len(by) - len(parts)
    one = n == 1
    return (f"{n:,} file{'' if one else 's'} of the data folder could not be opened, so what {'it holds' if one else 'they hold'} is missing "
            f"from every result: {'; '.join(parts)}{f'; and others in {more:,} more folder' + ('' if more == 1 else 's') if more > 0 else ''}. "
            f"This is no gap in the measurements. Make the file{'' if one else 's'} readable, then check the mast data again." + (f" {_raw(raw)}" if raw else ""))


def beside(rs: list, start, end) -> str:
    """What a gap from start to end is told apart by: how many of these files are from the same days."""
    a, b = f"{start:%Y-%m-%d}", f"{end:%Y-%m-%d}"
    n = sum(1 for r in rs if r["from"] and r["from"] <= b and r["to"] >= a)
    undated = sum(1 for r in rs if not r["from"])
    if n:
        return f" {n:,} file{' that covers' if n == 1 else 's that cover'} these days could not be {'read' if any(r['file'].lower().endswith('.rld') for r in rs) else 'opened'}: the mast may have measured then."
    if undated:
        return f" {undated:,} file{'' if undated == 1 else 's'} without a date in the name could not be opened: {'it' if undated == 1 else 'they'} may hold these days."
    return ""


def save(run_dir, rs: list) -> None:
    if rs:
        (Path(run_dir) / FILE).write_text(json.dumps(rs, indent=1), encoding="utf-8")


def load(run_dir) -> list:
    f = Path(run_dir) / FILE
    return json.loads(f.read_text(encoding="utf-8")) if f.is_file() else []
