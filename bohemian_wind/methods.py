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


def _before(does: str, when=lambda i: True):
    """A change that the record of a run does not name: one of today keeps the marks of what it rests on (standing.py), one from before has none.
    when: whether the change touches a run with these inputs."""
    return lambda rec: does if not isinstance(rec.get("rests_on"), dict) and when(rec.get("inputs") or {}) else ""


def _without(key: str, does: str, when=lambda i: True):
    """A change that came with an input of its own: a record that has the input is of today."""
    return lambda rec: does if key not in (rec.get("inputs") or {}) and when(rec.get("inputs") or {}) else ""


ONE_SOURCE = "gave a capacity on the buildings of one source alone"
STRAIGHT = "priced the roads and the cables of a kept layout on the shortest straight tree between its turbines, where a design had laid them out too"
LAND = "read the land rights in another way, left out the ground that is closed to turbines, and took the lengths of a straight tree"
TOPICS = "had not read the restrictions register and the land parcels before it said what is known"
AGEING = "worked out the cost of energy without the ageing and the years of construction of the project"
CLOSED = "could lay a road through a place that the site baseline keeps clear"

# tool: ((number, what a run before it did, or "" for one that the change does not touch), ...)
CHANGES = {
    "collector_network": ((2, _losses_on_a_typed_wind), (3, _loss_taken_twice)),
    "grid_connection": ((2, _losses_on_a_typed_wind), (3, _loss_taken_twice)),
    "site_check": ((2, _without("buildings", ONE_SOURCE)),),
    "compare_sites": ((2, _without("buildings", ONE_SOURCE)),),
    "scenarios": ((2, _without("status_words", LAND)),),
    "compare_projects": ((2, _without("line_km", STRAIGHT, lambda i: bool(i.get("project")))),),
    "decision_record": ((2, _before(TOPICS)),),
    "project_report": ((2, _before(TOPICS)),),
    **{t: ((2, _before(AGEING, lambda i: bool(i.get("capex_per_mw")))),) for t in ("layout_search", "turbine_count", "owner_change", "signed_land")},
    **{t: ((2, _before(CLOSED, lambda i: bool(i.get("baseline")))),) for t in ("access_roads", "lengths")},
}


def number(tool: str) -> int:
    """The number of a tool's method today."""
    return max([n for n, _ in CHANGES.get(tool, ())], default=1)


def earlier(rec: dict) -> list:
    """What this run did in another way than its tool does today, one text for each change. Empty for a run of today's method."""
    made = rec.get("method")
    since = [was for n, was in CHANGES.get(rec.get("tool"), ()) if not (isinstance(made, int) and made >= n)]
    return [t for t in (was(rec) for was in since) if t]
