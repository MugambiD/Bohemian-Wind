"""Looking for a better layout: many layouts tried with a fast wind-farm model, the best few worked out again in full.

  fast     the fast model: every wake taken from the program's own wake model once, then read from a table
  site     a project's wind, turbine and ground as the search needs them, and the full calculation of a layout
  limits   noise and shadow flicker at homes, quick enough to be asked for every move
  search   the search itself: several starts, simulated annealing, a last tidy-up, the spread between the starts
  owners   what changes when a landowner leaves or joins, and what each owner is worth to the project

The fast model only ranks layouts. Every figure that is given to the user comes from the program's full wake model.

[COMPLIANCE] Developer-prepared screening estimates for comparing layouts. A search finds good positions for the wind map,
the costs and the rules it is given: it is not a proof that they are the best, and not for financing decisions.
"""
from __future__ import annotations


class OptimiseError(ValueError):
    """Something the user can change; the message says what."""


from .. import models as _models  # noqa: E402

_models.register(_models.Model(
    "greedy_swap", "layout", "Best cells first, then swaps", "The windiest cell first, then the windiest that keeps the spacing; the most-waked "
    "turbines are then tried elsewhere and moved when the energy of the farm rises.", "Wind map, buildable area, turbine, spacing, number of turbines.",
    "Every turbine starts at its windiest free cell; few swaps are tried.", "Seconds.", "MIT (part of Bohemian Wind)", "bohemian_wind/energy/placement.py",
    evidence_ref="docs/methods/layout-search.md", evidence="Set against the search with several starts on two public sites, 10 to 30 turbines: its layouts give 0.4 to 1.6 % less "
    "energy by the same wind map and wakes.", default=True, version=lambda: "1"))
_models.register(_models.Model(
    "annealing", "layout", "Search with several starts (simulated annealing)", "Several starting layouts, each changed by thousands of small moves; worse "
    "ones are accepted less and less often. The best of every start is worked out again with the full wake model, and the best of those is given.",
    "A project with a completed layout; optionally parcels, homes, noise and flicker limits and the user's costs.",
    "The rules, the wind map and the costs are taken as given. The search does not prove that no better layout exists.",
    "Seconds to a few minutes.", "MIT (part of Bohemian Wind)", "bohemian_wind/optimise/search.py", label="Experimental",
    evidence="Finds the true best of every combination in cases small enough to try them all; gives the same layout for the same seed; never breaks a "
             "planted rule (docs/methods/layout-search.md). Whether the energy gained is real rests on the wind map.",
    evidence_ref="docs/methods/layout-search.md", version=lambda: "1"))
_models.register(_models.Model(
    "fast_wakes", "layout", "Fast wind-farm model of the search", "One wake of the chosen wake model, worked out once and read from a table; the energy of each "
    "turbine from the site's own wind distribution, every 2 degrees of wind direction.", "The wind map, the turbine and the wake model of the project.",
    "The turbulence that wakes add is left out. It only ranks layouts: the full wake model gives every figure shown.", "Half a millisecond a layout of ten turbines.",
    "MIT (part of Bohemian Wind)", "bohemian_wind/optimise/fast.py", label="Experimental",
    evidence="Within 0.6 % of the full model's energy for twelve turbines, and within 0.3 % of the same difference from layout to layout, for each of the three "
             "wake models (docs/methods/layout-search.md).", evidence_ref="docs/methods/layout-search.md", version=lambda: "1"))
