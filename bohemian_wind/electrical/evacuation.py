"""How much of each hour's power gets out: under a fixed line rating, a rating that follows the weather, and a limit of the grid.

The wind that turns the turbines also cools the line, so a line can often carry more in the hours that need it. The rating of
each hour is that of rating.py for the hour's wind and air. The wind at the line is taken from the hub's by a power law, and it
is assumed to blow at a small angle to the line: a line has bends, and the span the wind runs along decides.

[COMPLIANCE] A first look at whether the question is worth a study. A line is run on measured temperatures and sags, by its
owner. One weather record does not hold along a route, and sheltered spans are warmer."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import rating
from .export import Conductor


@dataclass(frozen=True)
class Still:
    """The weather of a fixed rating."""
    air_c: float = 40.0
    wind_ms: float = 0.6
    sun_w_m2: float = 1000.0
    angle_deg: float = 90.0


def at_line(wind_hub, hub_m: float, line_m: float = 10.0, shear: float = 0.2) -> np.ndarray:
    """Wind at the height of the line from that at the hub."""
    return np.maximum(np.asarray(wind_hub, dtype=float), 0.0) * (line_m / hub_m) ** shear


def mva(cond: Conductor, kv: float, circuits: int, air_c, wind_ms, *, tc: float = 75.0, sun_w_m2=1000.0, angle_deg=90.0, height_m: float = 0.0) -> np.ndarray:
    """What the line may carry in this weather, MVA."""
    hot = cond.r20 * (1 + 0.00403 * (tc - 20.0))
    amps = rating.ampacity(tc, air_c, wind_ms, cond.diameter_mm, hot, sun_w_m2=sun_w_m2, angle_deg=angle_deg, height_m=height_m)
    return np.sqrt(3) * kv * np.asarray(amps, dtype=float) * circuits / 1000.0


def out(power_mw, limit_mw) -> dict:
    """What gets out and what is held back, hour by hour, under a limit that may change by the hour."""
    p = np.asarray(power_mw, dtype=float)
    lim = np.broadcast_to(np.asarray(limit_mw, dtype=float), p.shape)
    sent = np.minimum(p, lim)
    held = p - sent
    return {"sent": sent, "held": held, "hours": int((held > 1e-9).sum()), "sent_mwh": float(sent.sum()), "held_mwh": float(held.sum())}
