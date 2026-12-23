"""The electrical works' entries in the model catalogue."""
from __future__ import annotations

from .. import models

_MIT = "MIT (part of Bohemian Wind)"
_V1 = lambda: "1"      # noqa: E731

models.register(models.Model(
    "radial_flow", "electrical", "Load flow of a radial network",
    "Backward and forward sweep over pi circuits with fixed power at the turbines and a fixed voltage at the substation, at a hundred load levels for the year.",
    "Lengths, resistance, reactance, capacitance and rating of each stretch, the turbines' power, an hourly output or a wind climate.",
    "Three equal phases, steady state, constant resistance at working temperature; no losses in the insulation or the screens.",
    "Instant.", _MIT, "bohemian_wind/electrical/flow.py", label="Experimental", evidence_ref="docs/methods/collector-network.md",
    evidence="Against pandapower (an independent open load flow program) on random networks, and against a two-node case solved by hand.", version=_V1))
models.register(models.Model(
    "collector_layouts", "electrical", "Collector layouts by rule",
    "Shortest tree (Prim); a tree with a limit on the turbines behind a cable (Esau and Williams, improved); strings (Clarke and Wright's savings and a sweep, improved). Crossings are avoided where another link exists.",
    "Positions of the turbines and the substation, the rating of the largest cable, roads if given.",
    "Good answers found by rule, not proven best ones. Straight lines unless roads are given; no land, soil or crossing of streams.",
    "Seconds for a hundred turbines.", _MIT, "bohemian_wind/electrical/collector.py", evidence_ref="docs/methods/collector-network.md",
    evidence="Eight small farms against every possible layout: the shortest strings found in seven, 2.6 % longer in one. No built network to compare with.", version=_V1))
models.register(models.Model(
    "grid_connection", "electrical", "Transformers and line to the point of connection",
    "Transformers in parallel and a line as a pi circuit corrected for its length, solved by the radial load flow; ratings from the heat balance of a conductor in hot, slow air and from the mean air at the transformers.",
    "Power of the farm, voltage, length, conductor and transformers of each connection, a power factor to reach, an hourly output or a wind climate.",
    "Three equal phases, steady state, fixed voltage at the grid. Nothing is known of the grid behind it. Example conductors and transformer losses when none are typed.",
    "Seconds.", _MIT, "bohemian_wind/electrical/export.py", label="Experimental", evidence_ref="docs/methods/grid-connection.md",
    evidence="Load flow against pandapower at three voltages, line constants against a textbook case and an open table, line rating against published examples of the standard and the open package linerate.", version=_V1))
models.register(models.Model(
    "line_rating", "electrical", "Rating of an overhead conductor in the weather of the hour",
    "The steady heat balance of a bare conductor (IEEE Std 738): its own losses and the sun against wind, still air and radiation.",
    "Resistance and diameter of the conductor, air temperature, wind at the line and its angle, sun.",
    "Steady state; one conductor, one weather record for the whole line; sag, joints and equipment left out.",
    "Instant.", _MIT, "bohemian_wind/electrical/rating.py", label="Experimental", evidence_ref="docs/methods/line-rating-and-hybrid.md",
    evidence="Published examples of IEEE Std 738 and CIGRE brochure 601, and the open package linerate in four kinds of weather.", version=_V1))
