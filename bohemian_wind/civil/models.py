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
    "Seconds to a minute.", _MIT, "bohemian_wind/civil/roads.py", version=_V1))
