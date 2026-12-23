"""The civil works' entries in the model catalogue."""
from __future__ import annotations

from .. import models

_MIT = "MIT (part of Bohemian Wind)"
_V1 = lambda: "1"      # noqa: E731

models.register(models.Model(
    "access_roads", "civil", "Access roads by least effort over cells and headings",
    "Dijkstra's search over 32 headings, the gradient judged along the direction of travel, curves of a least radius and hairpins; then a level line of least cut and fill.",
    "Terrain heights, turbine positions, the entrance or existing roads, limits on gradient, radius and slope across.",
    "Public 30 m terrain smoothed over two cells; one vehicle; junctions, soil, drainage design and land boundaries left out.",
    "Seconds to a minute.", _MIT, "bohemian_wind/civil/roads.py", evidence_ref="docs/methods/access-roads.md",
    evidence="Planes and hills whose answer is known: the climb on a plane came out 19 to 27 % longer than the least possible. No built road to compare with.", version=_V1))
models.register(models.Model(
    "earthworks", "civil", "Cut and fill by sections and by a fine grid",
    "Roads: areas of the section on sloping ground, the prismoidal rule between stations, a level line that balances cut and fill within the gradient limit. "
    "Pads: the level and direction that move the least soil. The sum is repeated on terrain with its published random error.",
    "Terrain heights, the roads' lines, the size of the pads, side slopes, topsoil, swell and shrinkage of the soil.",
    "One soil for the whole site; no rock, groundwater, drainage or stability; nothing smaller than a terrain cell.",
    "Seconds to a minute.", _MIT, "bohemian_wind/civil/earthworks.py", evidence_ref="docs/methods/earthworks.md",
    evidence="Shapes worked by hand, within 1 %. On public 30 m terrain the height error alone multiplies the volume of a gentle site. No built earthwork to compare with.", version=_V1))
models.register(models.Model(
    "gravity_base", "civil", "Round gravity foundation, checked as a rigid body",
    "Overturning, eccentricity, pressure over Meyerhof's effective area against a typed pressure or his bearing capacity formula, and sliding; the least diameter that passes.",
    "Loads at the foot of the tower (typed, or a rough rule from power, rotor and hub height), soil friction, cohesion and weight, depth.",
    "A rigid round slab on one level soil; static loads. No fatigue, reinforcement, settlement, stiffness or earthquake. The rough rule for the loads is not verified.",
    "Instant.", _MIT, "bohemian_wind/civil/foundations.py", label="Experimental", evidence_ref="docs/methods/foundations.md",
    evidence="The checks against a published worked example (Demirci, 2023: 2 MW turbine, 19 m base) and Meyerhof's published factors. The loads of the rough rule are not part of it.", version=_V1))
