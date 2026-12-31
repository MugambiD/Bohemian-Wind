"""One record of the energy of a layout, from the wind to the grid connection. Every tool, cost and report reads it here.

    gross energy  -  the wakes  -  each other loss of the layout, once  -  the electrical loss  =  energy at the grid connection

The electrical loss is one of two, and never both: the share that the table of losses assumes for cables, transformers and line, or what
this project's own cables, transformers and line give, worked out over the year. The assumed one stands until the user chooses the other
(layout.electrical = "calculated"); Layout and energy then runs with it, and the record says which one it holds and where it is from.

A layout that has run holds all of it, and so does a scenario that is kept. The P50 is the energy of an average year of 8,766 hours.

[COMPLIANCE] A screening estimate, not an accredited or bankable energy assessment, and not for financing decisions.
"""
from __future__ import annotations

import json
from pathlib import Path

ASSUMED, CALCULATED = "assumed", "calculated"
GROUP = "electrical"
CABLES, GRID = "Cables between the turbines", "Transformers and line to the grid"
LAYOUT = "strings"                  # of the three ways to lay the cables, the one most wind farms are built with (toolbox/design_chain.py)


def _is_electrical(row: dict) -> bool:
    return str(row.get("group") or "").strip().lower().startswith(GROUP)


def _left(rows) -> float:
    out = 1.0
    for r in rows:
        out *= 1.0 - float(r.get("pct") or 0.0) / 100.0
    return out


def assumed_rows(lay: dict) -> list:
    """The electrical rows of the table of losses as the user has them, whichever loss this layout counts."""
    kept = (lay.get("electrical") or {}).get("assumed")
    return kept if kept is not None else [r for r in lay.get("losses") or [] if _is_electrical(r)]


def losses_of(project) -> list:
    """The table of losses that the project counts now: the user's, or with the electrical loss of the project's own design in it. What works out
    the energy of another layout of the project takes it too, so that the two can be set side by side."""
    from . import budget  # noqa: PLC0415
    L, lay = project.s["layout"], project.result("layout") or {}
    if L.get("electrical") == CALCULATED and (lay.get("electrical") or {}).get("how") == CALCULATED:
        return counted(budget.losses_table(L.get("losses")), lay["electrical"])[0]
    return budget.losses_table(L.get("losses"))


def into_the_cables(lay: dict) -> float:
    """GWh a year that the turbines feed into the cables: after the wakes and every other loss, before the electrical one."""
    others = [r for r in lay.get("losses") or [] if not _is_electrical(r)]
    wakes = lay.get("after_wake_gwh")
    if wakes is None or not lay.get("losses"):                       # a layout of an early version: back from its net energy
        return float(lay["p50_gwh"]) / _left(r for r in lay.get("losses") or [] if _is_electrical(r))
    return float(wakes) * _left(others)


def with_assumed(lay: dict) -> float:
    """GWh a year at the grid connection with the electrical loss that the table assumes."""
    return into_the_cables(lay) * _left(assumed_rows(lay))


def with_design(lay: dict, cables_pct: float, grid_pct: float) -> float:
    """GWh a year at the grid connection with the losses of cables, transformers and line as they were worked out."""
    return into_the_cables(lay) * (1.0 - cables_pct / 100.0) * (1.0 - grid_pct / 100.0)


def design_rows(design: dict) -> list:
    """Two rows for the table of losses in place of the assumed ones."""
    return [{"group": "Electrical", "item": CABLES, "pct": design["cables_pct"], "basis": f"calculated: load flow over the year, {LAYOUT}"},
            {"group": "Electrical", "item": GRID, "pct": design["grid_pct"], "basis": f"calculated: load flow over the year, {design['line']}"}]


def counted(rows: list, design: dict | None) -> tuple:
    """(the table of losses a layout runs with, what it says of its electrical loss). design: that of design_of(), None for the assumed one."""
    mine, others = [r for r in rows if _is_electrical(r)], [r for r in rows if not _is_electrical(r)]
    if design is None:
        return rows, {"how": ASSUMED, "pct": 100.0 * (1.0 - _left(mine))}
    at = next((i for i, r in enumerate(rows) if _is_electrical(r)), len(rows))
    ours = design_rows(design)
    return [r for r in rows[:at] if not _is_electrical(r)] + ours + [r for r in rows[at:] if not _is_electrical(r)] if others else ours, {
        "how": CALCULATED, "pct": 100.0 * (1.0 - _left(ours)), "assumed": mine, **{k: design[k] for k in ("cables_pct", "grid_pct", "line", "from")}}


# ---------- the project's own design ----------

_READ: dict = {}


def data_of(folder: Path) -> dict:
    """The figures of the run in a folder."""
    f = Path(folder) / "run.json"
    key = (str(f), f.stat().st_mtime_ns)
    if key not in _READ:
        if len(_READ) > 60:
            _READ.clear()
        _READ[key] = (json.loads(f.read_text(encoding="utf-8")).get("result") or {}).get("data") or {}
    return _READ[key]


def design_of(project, lay: dict | None = None, any_layout: bool = False) -> dict | None:
    """The electrical losses that this project's own cables, transformers and line give, from the newest run of each tool, alone or in the
    chain, that was made for these turbines and this output: {"cables_pct", "grid_pct", "pct", "line", "from"}. None without both, or when
    the line would hold energy back: that is a limit of the connection and no loss of a cable. any_layout: the last ones known, for a layout
    that is about to run."""
    from .. import methods, standing  # noqa: PLC0415
    lay = lay or project.result("layout")
    if not lay:
        return None
    now = standing.Now(project, lay)

    def newest(tool: str) -> tuple | None:
        for folder, rec in standing.runs(project, tool, True):
            marks = rec.get(standing.KEPT_AS) or {}
            here = (marks.get("parts") or {}).get("year") == now.part("year") and (marks.get("given") or {}).get("turbines", now.part("positions")) == now.part("positions")
            if marks and not methods.earlier(rec) and (here or any_layout):
                try:
                    return folder, data_of(folder)
                except (OSError, ValueError):
                    continue
        return None
    cab, grid = newest("collector_network"), newest("grid_connection")
    if not cab or not grid:
        return None
    line = best_line(grid[1].get("connections") or {})
    net = (cab[1].get("layouts") or {}).get(LAYOUT)
    if not net or line is None or line[1].get("held_back_mwh"):
        return None
    c, g = float(net["loss_year_pct"]), float(line[1]["loss_year_pct"])
    return {"cables_pct": c, "grid_pct": g, "pct": 100.0 * (1.0 - (1.0 - c / 100.0) * (1.0 - g / 100.0)), "line": line[0],
            "from": [p.relative_to(project.folder).as_posix() for p, _ in (cab, grid)]}


def best_line(connections: dict) -> tuple | None:
    """Of the connections of one run, (its name, its figures) for the one that loses the least and holds nothing back."""
    return min(connections.items(), key=lambda kv: kv[1]["lost_mwh"] if not kv[1]["held_back_mwh"] else float("inf")) if connections else None


def behind(project, lay: dict) -> str:
    """Why a layout that counts the calculated loss does not count the one of today; empty when it does, or when nothing newer is known."""
    if (project.s.get("layout") or {}).get("electrical") != CALCULATED:
        return ""
    was, now = lay.get("electrical") or {}, design_of(project, lay)
    if now is None or (was.get("how") == CALCULATED and all(abs(float(was.get(k) or 0.0) - now[k]) < 5e-4 for k in ("cables_pct", "grid_pct"))):
        return ""
    counts = f"{float(was['pct']):.2f} %" if was.get("pct") is not None else "the assumed one"
    return f"This project's own cables, transformers and line lose {now['pct']:.2f} % of the energy now, and the layout counts {counts}."


# ---------- the record ----------

def of(lay: dict) -> dict:
    """The record of a layout that has run, or of a scenario that is kept: each step from the gross energy to the grid connection."""
    after = float(lay.get("after_wake_gwh") or lay["gross_gwh"] * (1.0 - lay["wake_loss_pct"] / 100.0))
    left, rows = after, []
    for r in lay.get("losses") or []:
        lost = left * float(r.get("pct") or 0.0) / 100.0
        rows.append({"group": r.get("group") or "", "item": r.get("item") or "", "pct": float(r.get("pct") or 0.0), "gwh": lost, "basis": r.get("basis") or "", "electrical": _is_electrical(r)})
        left -= lost
    said = lay.get("electrical") or {"how": ASSUMED, "pct": 100.0 * (1.0 - _left(assumed_rows(lay)))}
    return {"gross_gwh": float(lay["gross_gwh"]), "wake_loss_pct": float(lay["wake_loss_pct"]), "wakes_gwh": float(lay["gross_gwh"]) - after,
            "losses": rows, "electrical": said, "into_the_cables_gwh": into_the_cables(lay), "at_grid_gwh": float(lay["p50_gwh"]), "hours_per_year": float(lay.get("hours_per_year") or 8766.0)}


def in_words(lay: dict) -> str:
    """Which electrical loss the energy of a layout holds."""
    e = of(lay)["electrical"]
    if e.get("how") == CALCULATED:
        return f"with the electrical loss of this project's own design, {float(e['pct']):.2f} %: cables {e['cables_pct']:.2f} %, transformers and line {e['grid_pct']:.2f} %"
    return f"with the {float(e.get('pct') or 0.0):g} % that the layout assumes for cables, transformers and line" if e.get("pct") else "with no electrical loss in the table"
