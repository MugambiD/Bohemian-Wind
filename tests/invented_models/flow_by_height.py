"""An invented wind flow model for the tests: the higher the ground, the windier. It says nothing about any real place."""
import numpy as np

from bohemian_wind.flow.fields import FlowContext, FlowResult
from bohemian_wind.models import Model, add


def by_height(c: FlowContext) -> FlowResult:
    row, col = c.grid.index(*c.mast_xy)
    higher = c.grid.elev - c.grid.elev[row, col]
    one = np.clip(1.0 + 0.0008 * higher, 0.6, 1.6)
    return FlowResult(ratio=np.repeat(one[None], len(c.centres), axis=0), grid=c.grid, keep_half_m=c.keep_half_m, notes=["Invented: 0.08 % more wind for every metre of height."])


add(Model("invented_flow", "flow", "Invented flow model (tests)", "0.08 % more wind for every metre above the reference point, the same from every direction.",
          "Terrain heights.", "Invented for the tests.", "Less than a second.", "MIT (part of the tests)", "tests/invented_models/flow_by_height.py", version=lambda: "1", adapter=by_height))
