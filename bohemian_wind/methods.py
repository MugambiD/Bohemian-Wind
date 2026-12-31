"""When a tool works out its figures in another way than an earlier version did.

A run keeps the number of the method it was made with ("method" in run.json). When a change makes the same inputs give another figure,
the number of the tool goes up here, with what the runs before it did. Wherever such a run would be used the program names it, says why
it is not taken, and offers to run it again. The run itself stays in its folder as it was made.

A record without a number is from before the numbers were kept. What it did is read from the record itself.
"""
from __future__ import annotations


def _losses_on_a_typed_wind(rec: dict) -> str:
    """Until 0.8.0-dev, without an hourly file of a whole year. The input "project" came with the repair: a record that has it is of today."""
    i = rec.get("inputs") or {}
    if i.get("generation") or "project" in i:
        return ""
    wind = [i.get(k) if isinstance(i.get(k), (int, float)) else v for k, v in (("weibull_a", 8.0), ("weibull_k", 2.0))]
    return f"worked out the losses over the year on a general wind (A {wind[0]:g} m/s, k {wind[1]:g}) and not on this project's own output"


def _loss_taken_twice(rec: dict) -> str:
    """Until 0.8.0-dev, and in the trials before 31 December 2026: a project's own output came with the electrical loss that its layout assumes
    taken off, and the loss of the cables or of the line was taken off again."""
    i = rec.get("inputs") or {}
    own = str(i.get("generation") or "").replace("\\", "/").endswith("layout/hourly_output_typical_year.csv") or (i.get("project") and not i.get("generation"))
    return "started from an energy that had lost the electrical loss of the layout already, and took the loss off once more" if own else ""


# tool: ((number, what a run before it did, or "" for one that the change does not touch), ...)
CHANGES = {
    "collector_network": ((2, _losses_on_a_typed_wind), (3, _loss_taken_twice)),
    "grid_connection": ((2, _losses_on_a_typed_wind), (3, _loss_taken_twice)),
}


def number(tool: str) -> int:
    """The number of a tool's method today."""
    return max([n for n, _ in CHANGES.get(tool, ())], default=1)


def earlier(rec: dict) -> list:
    """What this run did in another way than its tool does today, one text for each change. Empty for a run of today's method."""
    made = rec.get("method")
    since = [was for n, was in CHANGES.get(rec.get("tool"), ()) if not (isinstance(made, int) and made >= n)]
    return [t for t in (was(rec) for was in since) if t]
