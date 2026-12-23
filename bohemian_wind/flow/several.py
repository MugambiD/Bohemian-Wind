"""One wind map from several masts.

Every mast carries its own wind over the map with the linear flow model, and the maps are joined with weights 1/d, d being
the distance from each mast. The result passes through every mast: beside one, the others hardly count.

Method
1. The project's own mast (the main one) gives the climate, the long-term level and the wind directions.
2. For every other mast, the wind it measured over the wind of the main mast is taken in each wind sector, from the records
   both hold (measured()). So no season and no gap of one mast tilts the map, and the long-term level of the main mast
   counts for all. A sector with fewer than OWN_RECORDS shared records takes the flow model's ratio, times what the other
   sectors show of the model's error.
3. The masts measured at their own height, the map is wanted at hub height, and the speed-up over a hill fades with height.
   So what is measured is the model's error at the masts' height, and the model carries it up:
   q_k(s) at hub height = measured ratio(s) x model at hub height(s) / model at the masts' height(s).
4. ratio(s, x) = sum over masts k of w_k(x) q_k(s) R_k(s, x), with q_k of step 3 (1 for the main mast) and R_k the linear
   model's ratio of the wind at x to the wind at mast k.

What the tests say (BW-15, docs/validation/flow-models.md): between the turbines of a hilly farm, held out, two masts joined
in this way were 7.5 % closer than the nearer one alone (the mark, 10 %, was missed) and three were 10 % closer. That two masts agree at a place
said nothing of the error there.

What it leaves out: how the model's error changes from the masts' height to hub height; a mast that is wrong by 3 % pulls the
map round it by 3 %; linear flow, with its limits on steep ground.

[COMPLIANCE] A developer screening model, labelled Experimental. Not an accredited or bankable flow model.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import crosscheck as cc

MAIN_M = 300.0              # the main mast of the list stands this close to the project's position, or closer
OWN_RECORDS = 200           # shared records a sector needs for a measured ratio of its own
__version__ = "0.1.0-dev"


class SeveralError(RuntimeError):
    """A problem the user can fix; the message says how."""


@dataclass
class Tied:
    """What a second mast says against the main one."""
    name: str
    x: float
    y: float
    q: np.ndarray                 # [sector] wind at this mast over the wind at the main one, measured, at the masts' height
    own: np.ndarray               # [sector] True where the sector had records enough
    records: int
    months: int                   # calendar months the shared records touch
    bias: float                   # measured over modelled, all sectors together
    mean: float                   # of the shared records
    main_mean: float


def weights(x, y, masts_xy) -> np.ndarray:
    """[mast, ...] weights 1/d of each mast at each place; they add up to one."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    w = np.array([1.0 / np.maximum(np.hypot(x - a, y - b), 1.0) for a, b in masts_xy])
    return w / w.sum(axis=0)


def main_of(masts: list, xy: list, at=(0.0, 0.0)) -> int:
    """Which mast of the list is the project's own."""
    d = [float(np.hypot(a - at[0], b - at[1])) for a, b in xy]
    i = int(np.argmin(d))
    if d[i] > MAIN_M:
        raise SeveralError(f"The project's own mast is not in the list: the nearest one, {masts[i].name}, stands {d[i] / 1000:.1f} km from the project's position. "
                           "Put its series in the list too, because the others are set against it on the records they share.")
    return i


def measured(main: cc.Mast, other: cc.Mast, model, centres, at=(0.0, 0.0)) -> Tied:
    """The other mast's wind over the main one's, sector by sector (the main mast's directions). model: [sector] the flow
    model's ratio between the two."""
    j = cc.shared(main, other)
    if len(j) < cc.MIN_RECORDS:
        raise SeveralError(f"{main.name} and {other.name} share {len(j):,} records: at least {cc.MIN_RECORDS:,} are needed to set one against the other.")
    model = np.asarray(model, dtype=float)
    sec, n = cc.sector_of(j["da"], centres), len(centres)
    ua, ub = j["ua"].to_numpy(), j["ub"].to_numpy()
    count, sa, sb = (np.bincount(sec, weights=v, minlength=n) for v in (np.ones(len(j)), ua, ub))
    bias = float(ub.sum() / (ua * model[sec]).sum())
    own = (count >= OWN_RECORDS) & (sa > 0)
    q = np.where(own, sb / np.where(sa > 0, sa, 1.0), model * bias)
    return Tied(other.name, float(at[0]), float(at[1]), q, own, int(len(j)), int(pd.DatetimeIndex(j.index).month.nunique()), bias, float(ub.mean()), float(ua.mean()))


def join(ratios: list, q: list, w: np.ndarray) -> np.ndarray:
    """[sector, ...]: the masts' maps joined. ratios[k]: [sector, ...] over mast k; q[k]: [sector]; w: [mast, ...]."""
    total = np.zeros_like(np.asarray(ratios[0], dtype=float))
    for r, a, v in zip(ratios, q, w):
        total += np.asarray(a, dtype=float).reshape((-1,) + (1,) * (total.ndim - 1)) * np.asarray(r) * v
    return total


def foretell(masts: list, xy: list, carry: np.ndarray, centres) -> list:
    """Each mast foretold by the others: by each alone, and by all joined, on the records they all share.
    carry: [from, to, sector] the flow model's ratios. Errors of the mean and of the mean cube, per cent."""
    out = []
    for t, target in enumerate(masts):
        others = [k for k in range(len(masts)) if k != t]
        frame = pd.concat([target.ws.rename("target"), *[masts[k].ws.rename(f"u{k}") for k in others], *[masts[k].wd.rename(f"d{k}") for k in others]], axis=1, join="inner").dropna()
        if len(frame) < cc.MIN_RECORDS:
            out.append({"name": target.name, "records": int(len(frame)), "alone": {}, "joined": None})
            continue
        seen = frame["target"].to_numpy()
        said = {k: frame[f"u{k}"].to_numpy() * carry[k, t][cc.sector_of(frame[f"d{k}"], centres)] for k in others}
        w = weights(xy[t][0], xy[t][1], [xy[k] for k in others])
        both = sum(v * said[k] for v, k in zip(w, others))

        def err(u):
            return {"mean_pct": 100.0 * float(u.mean() / seen.mean() - 1.0), "cube_pct": 100.0 * float((u ** 3).mean() / (seen ** 3).mean() - 1.0)}
        near = min(others, key=lambda k: np.hypot(xy[k][0] - xy[t][0], xy[k][1] - xy[t][1]))
        out.append({"name": target.name, "records": int(len(frame)), "measured": float(seen.mean()), "nearest": masts[near].name, "alone": {masts[k].name: err(u) for k, u in said.items()},
                    "joined": err(both) if len(others) > 1 else None})
    return out
