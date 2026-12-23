"""What each turbine of a layout is worth to the farm: the energy it adds, and the road and cable that only it needs.

Energy   the whole farm is worked out again without the turbine. What the turbine adds is its own energy less what its
         wake takes from the others, so it is always the difference of two farms and never a share.
Roads    a planned network is a tree: every road starts at another road or at the entrance. Without a turbine its road is
         needed only as far as the last road that leaves it for a turbine that stays.
Cables   without a turbine, the cable behind it runs on to the next one: along the same way where that is shorter, else
         straight across, as winding as the cables it replaces.

Groups are taken out together: all the turbines that one road leads to. Two turbines at the end of a long road each look
cheap alone, because the other one keeps the road.

[COMPLIANCE] A developer's comparison of positions. Not a design and not a decision.
"""
from __future__ import annotations

import numpy as np

from . import EnergyError
from . import wake_study, wakes

WD, WS = np.arange(0.0, 360.0, 3.0), np.arange(3.0, 25.01, 1.0)              # coarser than the layout's own run: every figure is a difference, scaled to it


class Farm:
    """One layout, with any of its turbines left out."""

    def __init__(self, x, y, ratio, centres, f, A, k, ti: float, turbine, model: str):
        self.x, self.y, self.ratio = np.asarray(x, float), np.asarray(y, float), np.asarray(ratio, float)
        self._site = lambda r: wakes.site_for(r, centres, f, A, k, ti)
        self.turbine, self.model = turbine, model
        self.net = self._net(np.arange(self.x.size))

    def _net(self, keep) -> np.ndarray:
        r = wake_study.run(wakes.wake_model(self.model, self._site(self.ratio[keep]), self.turbine), self.x[keep], self.y[keep], [0] * len(keep), len(keep), wd=WD, ws=WS)
        return r["net"]

    def without(self, out: set) -> dict:
        """own: what those left out make in the whole farm; adds: what the farm loses without them. In the unit of net."""
        keep = np.array([i for i in range(self.x.size) if i not in out], int)
        if not keep.size:
            raise EnergyError("The farm needs at least one turbine that stays.")
        left = float(self._net(keep).sum())
        return {"own": float(self.net[sorted(out)].sum()), "adds": float(self.net.sum()) - left}


def _along(line: np.ndarray, p) -> float:
    """How far along a line the point nearest to p lies, in metres."""
    a, d = line[:-1], np.diff(line, axis=0)
    n = np.hypot(*d.T)
    t = np.clip(np.where(n > 0, ((p - a) * d).sum(1) / np.where(n > 0, n * n, 1.0), 0.0), 0.0, 1.0)
    away = np.hypot(*(a + t[:, None] * d - p).T)
    i = int(np.argmin(away))
    return float(n[:i].sum() + t[i] * n[i])


class Roads:
    """A tree of roads: {turbine: (the turbine whose road it leaves, or None; its line, from start to turbine)}."""

    def __init__(self, roads: dict):
        self.roads = {k: (p if p in roads else None, np.asarray(v, float)) for k, (p, v) in roads.items()}
        self.length = {k: float(np.hypot(*np.diff(v, axis=0).T).sum()) for k, (_, v) in self.roads.items()}
        self.leaves: dict = {}
        for k, (p, v) in self.roads.items():
            if p is not None:
                self.leaves.setdefault(p, []).append((k, _along(self.roads[p][1], v[0])))
        for k in self.roads:
            seen, at = set(), k
            while at is not None:
                if at in seen:
                    raise EnergyError("The roads run in a circle: they must start at an entrance or at another road.")
                seen.add(at)
                at = self.roads[at][0]

    def needed(self, k, out: set) -> float:
        """Metres of the road to k that the turbines that stay still use."""
        if k not in out:
            return self.length[k]
        return max([at for c, at in self.leaves.get(k, []) if self.needed(c, out) > 0], default=0.0)

    def saved(self, out: set) -> float:
        return sum(max(0.0, self.length[k] - self.needed(k, out)) for k in out if k in self.length)

    def beyond(self, k) -> set:
        """k and every turbine reached by a road that leaves its road."""
        return {k}.union(*(self.beyond(c) for c, _ in self.leaves.get(k, [])))


class Cables:
    """A tree of cables: {turbine: (the next point towards the substation, metres of cable)}; points: {name: (x, y)}."""

    def __init__(self, cables: dict, points: dict):
        self.next, self.points = dict(cables), points

    def _straight(self, a, b) -> float:
        return float(np.hypot(self.points[a][0] - self.points[b][0], self.points[a][1] - self.points[b][1]))

    def saved(self, out: set) -> float:
        before = sum(m for _, m in self.next.values())
        after = 0.0
        for k, (to, m) in self.next.items():
            if k in out:
                continue
            chain, winding = m, m / max(self._straight(k, to), 1.0)
            while to in out:
                on, more = self.next[to]
                chain, winding, to = chain + more, max(winding, more / max(self._straight(to, on), 1.0)), on
            after += min(chain, self._straight(k, to) * winding)
        return before - after
