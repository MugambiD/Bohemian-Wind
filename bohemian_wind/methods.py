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


# tool: ((number, what a run before it did, or "" for one that the change does not touch), ...)
CHANGES = {
    "collector_network": ((2, _losses_on_a_typed_wind),),
    "grid_connection": ((2, _losses_on_a_typed_wind),),
}


def number(tool: str) -> int:
    """The number of a tool's method today."""
    return max([n for n, _ in CHANGES.get(tool, ())], default=1)


def earlier(rec: dict) -> list:
    """What this run did in another way than its tool does today, one text for each change. Empty for a run of today's method."""
    made = rec.get("method")
    since = [was for n, was in CHANGES.get(rec.get("tool"), ()) if not (isinstance(made, int) and made >= n)]
    return [t for t in (was(rec) for was in since) if t]
