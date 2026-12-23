"""The search for a layout.

  places    the cells a turbine may stand on (the buildable area, and the land that takes part), and any position given
  starts    several layouts to begin from: the one the program or the user has, the best free place one by one with the wakes
            counted, and the same with chance in it. For the most turbines: the place that shuts out the fewest others.
  moves     one turbine at a time goes to a place near by, or anywhere, or (when the number may change) comes or goes. A move
            that makes the layout better is kept; a worse one is kept with a chance that shrinks as the search goes on
            (simulated annealing, Kirkpatrick et al. 1983). A move that breaks a rule is never made.
  tidy-up   at the end every turbine is tried on every place that could still be better, until none is
  answer    the best layout of every start is worked out again with the program's full wake model, and the best of those is
            given. How far the starts lie apart is given beside it: a gain smaller than that spread means nothing.

The number of moves is fixed, not the time, so the same seed gives the same layout on any computer. A time limit is there as
a stop; when it was reached, the result says so.

[COMPLIANCE] A search finds a good layout for the wind map, the costs and the rules it was given. It does not prove that no
better one exists. Screening estimates; not for financing decisions.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import numpy as np

from ..energy import cost, placement
from . import OptimiseError
from .site import Site, money

# goal: (what the user reads, unit, is a smaller figure better)
GOALS = {"net": ("Most net energy", "MWh a year", False), "gross": ("Most energy before wakes", "MWh a year", False),
         "capacity": ("Most turbines", "turbines", False), "wake": ("Least wake loss", "%", True), "cost": ("Least cost of energy", "per MWh", True),
         "value": ("Greatest net present value", "", False), "length": ("Shortest roads and cables", "m", True),
         "homes": ("Least noise at all homes together", "dB(A)", True), "places": ("Farthest from the places to keep clear of", "m short of the distance wanted", True)}
MEASURED = {"net": "Net energy", "gross": "Energy before wakes", "capacity": "Turbines", "wake": "Wake loss", "cost": "Cost of energy", "value": "Net present value",
            "length": "Roads and cables, straight", "homes": "Noise at all homes together", "places": "Too near the places to keep clear of"}
EFFORT = {"quick": (3, 1500), "normal": (4, 5000), "thorough": (6, 15000)}      # (starts, moves of each)
OPTIONS = 40                  # places looked at together when a turbine is added


@dataclass
class Rules:
    n: int                                # the number of turbines (the most, when it may change)
    n_min: int | None = None              # None: exactly n (fewer only when no more fit)
    link_m: float | None = 2500.0         # every turbine within this distance of another
    min_cluster: int = 0                  # 0: all in one piece; else several pieces are allowed, each of at least this many
    per_parcel: int = 0                   # 0: no limit
    per_owner: int = 0


@dataclass
class Problem:
    site: Site
    x: np.ndarray                         # the places
    y: np.ndarray
    rules: Rules
    goal: str | dict = "net"              # or {goal: weight} over scales, for several at once
    keep: list = field(default_factory=list)            # places (indices) whose turbines stay
    parcel: np.ndarray | None = None      # [place]: parcel and owner, for the limits on each and for the rent
    owner: np.ndarray | None = None
    rent: dict | None = None              # {"turbine": [place] a year, "share": [place] % of revenue, "fixed": sum, "parcel_fixed": [parcel]}
    limits: list = field(default_factory=list)          # of limits.Noise, limits.Flicker
    noise: object = None                  # a limits.Noise, for the goal "homes"
    clear: np.ndarray | None = None       # [place]: metres short of the distance wanted from the places to keep clear of
    tariff: float | None = None
    other_capex: float = 0.0
    floor: dict = field(default_factory=dict)           # {goal: value}: what must not get worse than this
    scales: dict = field(default_factory=dict)

    def __post_init__(self):
        self.x, self.y = np.asarray(self.x, dtype=float), np.asarray(self.y, dtype=float)
        if not len(self.x):
            raise OptimiseError("There is no place left for a turbine: the rules and the land taking part leave no buildable ground.")
        goals = [self.goal] if isinstance(self.goal, str) else list(self.goal)
        for g in goals + list(self.floor):
            if g not in GOALS:
                raise OptimiseError(f"Unknown goal '{g}': choose one of {', '.join(GOALS)}.")
            if g in ("cost", "value") and self.site.costs is None:
                raise OptimiseError("To search by cost, enter your costs first (at least the capital cost per MW). The program holds no price list.")
            if g == "value" and self.tariff is None:
                raise OptimiseError("The net present value needs the tariff per MWh.")
            if g == "homes" and self.noise is None:
                raise OptimiseError("This goal needs the homes of the project: get the buildings or give a homes file, and run Layout and energy again.")
            if g == "places" and self.clear is None:
                raise OptimiseError("This goal needs a file of the places to keep clear of.")
        self.points = self.site.points(self.x, self.y)
        self.farm = self.site.farm(self.points)
        g = self.site.grid
        self.cell = np.full(g.shape, -1, dtype=np.int32)              # the place on each cell, for moves near by
        r, c = g.index(self.x, self.y)
        on = (np.abs(g.x[c] - self.x) < 1.0) & (np.abs(g.y[r] - self.y) < 1.0)
        self.cell[r[on], c[on]] = np.flatnonzero(on)
        self.row, self.col = r, c
        k = np.asarray(self.keep, int)
        self.kept_pieces = max(1, len(pieces(self.x[k], self.y[k], self.rules.link_m))) if len(k) else 1
        self.bars = [self.bar(q, k) for q in self.limits]              # what the turbines that stay already take over each limit
        w = self.points.free - np.quantile(self.points.free, 0.25)
        w = np.maximum(w, 0.0)
        self.draw = np.cumsum(w / w.sum() if w.sum() > 0 else np.full(len(w), 1.0 / len(w)))

    @staticmethod
    def bar(q, places) -> tuple:
        """(the amount over the limit added up over the homes, the number of homes over it) from the turbines at these places."""
        t = sum((q.col(int(i)) for i in places), np.zeros_like(q.col(0)))
        return q.excess(t), q.over(t)

    # --- what a set of places is worth ---

    def measures(self, idx, wake_mwh: float, gross_mwh: float, which) -> dict:
        """The figure of each goal asked for. wake_mwh, gross_mwh: after and before wakes, before the other losses."""
        out, idx, net = {}, np.asarray(idx, int), wake_mwh * self.site.other
        for g in which:
            if g == "net":
                v = net
            elif g == "gross":
                v = gross_mwh
            elif g == "capacity":
                v = len(idx)
            elif g == "wake":
                v = 100.0 * (1.0 - wake_mwh / gross_mwh) if gross_mwh > 0 else 0.0
            elif g == "length":
                v = self.length(idx)
            elif g in ("cost", "value"):
                m = money(self.site.costs, self.site.rated_mw * len(idx), net, self.length(idx), self.rent_of(idx, net), self.other_capex, self.tariff)
                v = m["cost_per_mwh" if g == "cost" else "value"]
                v = np.inf if v is None else v
            elif g == "homes":
                t = sum((self.noise.col(int(i)) for i in idx), np.zeros(max(len(self.noise.homes), 1)))
                v = 10.0 * np.log10(max(float(t.sum()), 1e-3))
            else:
                v = float(self.clear[idx].sum())
            out[g] = float(v)
        return out

    def length(self, idx) -> float:
        return cost.tree_length(self.x[idx], self.y[idx], self.site.costs.connection_xy if self.site.costs else None)

    def rent_of(self, idx, net_mwh: float) -> float:
        r = self.rent
        if not r:
            return 0.0
        v = float(r["turbine"][idx].sum()) + r.get("fixed", 0.0)
        if self.tariff and len(idx):                                  # in the search every turbine is given the farm's mean energy
            v += float(r["share"][idx].mean()) / 100.0 * self.tariff * net_mwh
        if r.get("parcel_fixed") is not None:
            p = np.unique(self.parcel[idx])
            v += float(r["parcel_fixed"][p[p >= 0]].sum())
        return v

    def score(self, idx, wake_mwh: float, gross_mwh: float) -> float:
        """One figure to raise; -inf when a floor is broken. A tenth of a thousandth of the energy decides between equals."""
        if len(idx) == 0:
            return -np.inf
        goal = {self.goal: 1.0} if isinstance(self.goal, str) else self.goal
        m = self.measures(idx, wake_mwh, gross_mwh, set(goal) | set(self.floor))
        for g, v in self.floor.items():
            if (m[g] > v) if GOALS[g][2] else (m[g] < v):
                return -np.inf
        s = 0.0
        for g, w in goal.items():
            s += w * (-m[g] if GOALS[g][2] else m[g]) / self.scales.get(g, 1.0)
        if goal.keys() == {"net"}:
            return s
        per = {"capacity": 1.0, "length": 1000.0, "wake": 10.0, "homes": 10.0, "places": 100.0}.get(next(iter(goal)), abs(s) or 1.0) if len(goal) == 1 else 1.0
        return s + 1e-4 * per * wake_mwh / max(self.points.free.max() * self.rules.n, 1e-9)

    # --- the rules ---

    def apart(self, i: int, others) -> bool:
        return bool(placement.spacing_ok(self.x[others], self.y[others], self.x[i], self.y[i], self.site.turbine.rotor_m, self.site.cross_d, self.site.along_d,
                                         self.site.theta).all()) if len(others) else True

    def blocked_by(self, i: int) -> np.ndarray:
        """[place]: too near place i for another turbine (i itself included)."""
        return ~placement.spacing_ok(self.x, self.y, self.x[i], self.y[i], self.site.turbine.rotor_m, self.site.cross_d, self.site.along_d, self.site.theta)

    def caps_ok(self, idx) -> bool:
        for most, of in ((self.rules.per_parcel, self.parcel), (self.rules.per_owner, self.owner)):
            if most and of is not None:
                v = of[np.asarray(idx, int)]
                v = v[v >= 0]
                if len(v) and np.bincount(v).max() > max(most, self._kept_most(of)):
                    return False
        return True

    def _kept_most(self, of) -> int:
        v = of[np.asarray(self.keep, int)] if self.keep else np.zeros(0, int)
        v = v[v >= 0]
        return int(np.bincount(v).max()) if len(v) else 0

    def linked(self, idx) -> bool:
        if not self.rules.link_m or len(idx) < 2:
            return True
        p = pieces(self.x[idx], self.y[idx], self.rules.link_m)
        if self.rules.min_cluster:
            kept = set(self.keep)
            return all(len(q) >= min(self.rules.min_cluster, self.rules.n) or all(int(idx[i]) in kept for i in q) for q in p)
        return len(p) <= self.kept_pieces

    def within(self, totals) -> bool:
        return all(q.over(t) <= n and q.excess(t) <= e + 1e-6 for q, t, (e, n) in zip(self.limits, totals, self.bars))

    def totals(self, idx) -> list:
        return [sum((q.col(int(i)) for i in idx), np.zeros_like(q.col(0))) for q in self.limits]

    def broken(self, idx) -> list:
        """Every rule the set breaks, in words; empty when it breaks none. The check made on every answer."""
        out, idx = [], [int(i) for i in idx]
        kept = set(self.keep)
        for a in range(len(idx)):
            for b in range(a):
                if not (idx[a] in kept and idx[b] in kept) and not self.apart(idx[a], [idx[b]]):
                    out.append("spacing")
        if not kept <= set(idx):
            out.append("a turbine that must stay was moved")
        if len(idx) > self.rules.n:
            out.append("more turbines than allowed")
        if not self.caps_ok(idx):
            out.append("too many turbines on one parcel or owner")
        if not self.linked(np.array(idx, int)):
            out.append("not in one piece")
        if not self.within(self.totals(idx)):
            out.append("noise or flicker limit")
        return sorted(set(out))


def pieces(x, y, link_m: float | None) -> list:
    """The groups that hops of at most link_m hold together: [[index, ...], ...]."""
    n = len(x)
    if n == 0:
        return []
    if not link_m:
        return [list(range(n))]
    near = np.hypot(x[:, None] - x[None, :], y[:, None] - y[None, :]) <= link_m
    left, out = np.ones(n, bool), []
    while left.any():
        front = np.zeros(n, bool)
        front[int(np.argmax(left))] = True
        seen = front
        while front.any():
            front = near[front].any(axis=0) & ~seen
            seen = seen | front
        out.append(np.flatnonzero(seen).tolist())
        left &= ~seen
    return out


# ---------- starting layouts ----------

def _open(p: Problem, idx) -> np.ndarray:
    """[place]: free of the spacing of every turbine that stands, inside the caps, and near enough to the others."""
    ok = np.ones(len(p.x), bool)
    for i in idx:
        ok &= ~p.blocked_by(int(i))
    for most, of in ((p.rules.per_parcel, p.parcel), (p.rules.per_owner, p.owner)):
        if most and of is not None and len(idx):
            v = of[np.asarray(idx, int)]
            full = np.flatnonzero(np.bincount(v[v >= 0], minlength=int(of.max()) + 1) >= most)
            ok &= ~np.isin(of, full)
    if p.rules.link_m and len(idx):
        near = np.zeros(len(p.x), bool)
        groups = pieces(p.x[idx], p.y[idx], p.rules.link_m)
        need = [max(0, p.rules.min_cluster - len(g)) if not all(int(idx[k]) in set(p.keep) for k in g) else 0 for g in groups] if p.rules.min_cluster else []
        spare = p.rules.n - len(idx) - sum(need)
        if p.rules.min_cluster and spare >= p.rules.min_cluster:
            return ok                                             # room for a new group of its own
        use = [g for g, q in zip(groups, need) if q > 0] if p.rules.min_cluster and spare <= 0 and any(need) else groups
        for g in use:
            for k in g:
                near |= np.hypot(p.x - p.x[idx[k]], p.y - p.y[idx[k]]) <= p.rules.link_m
        ok &= near
    return ok


def build(p: Problem, rng, begin=(), wakes: bool = True, chance: float = 0.0, pack: bool = False) -> list:
    """Places taken one by one until the number is reached or nothing fits."""
    idx = [int(i) for i in (begin if len(begin) else p.keep)]
    noise_ = rng.lognormal(0.0, chance, len(p.x)) if chance else np.ones(len(p.x))
    base, totals, shut = p.points.free * noise_, p.totals(idx), np.zeros(len(p.x), bool)
    G = p.farm.pairs(idx, idx)
    while len(idx) < p.rules.n:
        ok = _open(p, np.array(idx, int)) & ~shut
        o = np.flatnonzero(ok)
        if not len(o):
            break
        if pack:                                                  # the place that shuts out the fewest of those still open
            o = rng.choice(o, min(len(o), 48), replace=False)
            rank = o[np.argsort([int((p.blocked_by(int(k)) & ok).sum()) for k in o], kind="stable")]
        elif wakes and len(idx):
            o = o[np.argsort(-base[o], kind="stable")][:OPTIONS]
            rank = o[np.argsort(-p.farm.with_one_more(idx, G, o) * (noise_[o] if chance else 1.0), kind="stable")]
        else:
            rank = o[np.argsort(-base[o], kind="stable")][:OPTIONS]
        for i in rank.tolist():                                   # the best of them that takes no home over a limit
            new = [t + q.col(i) for t, q in zip(totals, p.limits)]
            if p.within(new):
                break
            shut[i] = True
        else:
            continue
        idx, totals = idx + [i], new
        if wakes and not pack:
            G = p.farm.pairs(idx, idx)
    return idx


def fill(p: Problem, rng, rounds: int = 60, stop=None) -> list:
    """The most turbines that fit: pack, then take a neighbourhood out and pack it again, keeping what holds as many or more."""
    best = build(p, rng, pack=True)
    for _ in range(rounds):
        if len(best) >= p.rules.n or (stop and time.time() > stop):
            break
        a = int(rng.choice(best))
        d = np.hypot(p.x[best] - p.x[a], p.y[best] - p.y[a])
        out = set(np.asarray(best)[np.argsort(d)[:max(3, len(best) // 5)]].tolist()) - set(p.keep)
        left = [i for i in best if i not in out]
        if p.rules.link_m and left and not p.rules.min_cluster and len(pieces(p.x[left], p.y[left], p.rules.link_m)) > p.kept_pieces:
            continue
        new = build(p, rng, begin=left, pack=True) if left else build(p, rng, pack=True)
        if len(new) >= len(best) and p.linked(np.array(new, int)):
            best = new
    return best


# ---------- the moves ----------

class _State:
    def __init__(self, p: Problem, idx):
        self.p, self.idx = p, np.asarray(idx, int)
        self.G = p.farm.pairs(self.idx, self.idx)
        self.totals = p.totals(self.idx)
        self.score = self._score(self.idx, self.G)

    def _score(self, idx, G) -> float:
        if not len(idx):
            return -np.inf
        return self.p.score(idx, float(p_sum(self.p.farm.energy(idx, G))), float(self.p.points.free[idx].sum()))

    def with_change(self, j: int | None, i: int | None) -> tuple:
        """(places, pairs) with turbine j moved to place i; j None: one more at i; i None: turbine j gone."""
        idx, G, f = self.idx, self.G, self.p.farm
        if i is None:
            k = np.r_[0:j, j + 1:len(idx)]
            return idx[k], G[np.ix_(k, k)]
        if j is None:
            new = np.append(idx, i)
            big = np.zeros((len(new), len(new), G.shape[2]), dtype=G.dtype)
            big[:-1, :-1], j = G, len(idx)
        else:
            new, big = idx.copy(), G.copy()
            new[j] = i
        o = np.flatnonzero(np.arange(len(new)) != j)
        big[j, o], big[o, j], big[j, j] = f.pairs([i], new[o])[0], f.pairs(new[o], [i])[:, 0], 0.0
        return new, big

    def take(self, idx, G, totals, score) -> None:
        self.idx, self.G, self.totals, self.score = idx, G, totals, score


def p_sum(a) -> float:
    return float(np.asarray(a, dtype=float).sum())


def _allowed(p: Problem, s: _State, j, i, idx) -> bool:
    """The cheap rules of a move, before its energy is worked out."""
    if i is not None:
        o = s.idx if j is None else np.delete(s.idx, j)
        if (s.idx == i).any() or not p.apart(int(i), o):
            return False
    return p.caps_ok(idx) and p.linked(idx)


def _new_totals(p: Problem, s: _State, j, i) -> list:
    return [t - (q.col(int(s.idx[j])) if j is not None else 0.0) + (q.col(int(i)) if i is not None else 0.0) for t, q in zip(s.totals, p.limits)]


def anneal(p: Problem, idx, rng, moves: int, stop: float | None = None) -> tuple:
    """(best places, record of the best score, moves made). See the text of the module."""
    s = _State(p, idx)
    best, best_score, trace = s.idx.copy(), s.score, [(0, s.score)]
    free_n = p.rules.n_min is not None
    lo = max(int(p.rules.n_min or 0), len(p.keep), 1)
    kept, g = set(int(i) for i in p.keep), p.site.grid
    if len(kept) >= len(s.idx) and not free_n:
        return best, trace, 0
    size, warm = [], max(20, moves // 50)
    T0, far, near = None, max(3, int(3000.0 / g.res)), 1.0
    for m in range(moves):
        if stop and m % 25 == 0 and time.time() > stop:
            return best, trace, m
        z = m / max(moves - 1, 1)
        j = i = None
        u = rng.random()
        if free_n and u < 0.2:
            if u < 0.1 or len(s.idx) <= lo:
                if len(s.idx) >= p.rules.n:
                    continue
                i = int(np.searchsorted(p.draw, rng.random()).clip(0, len(p.x) - 1))
            else:
                j = int(rng.integers(len(s.idx)))
        else:
            j = int(rng.integers(len(s.idx)))
            if rng.random() < 0.75:                                      # near by, less and less far
                reach = far * (near / far) ** z
                r, c = p.row[s.idx[j]] + int(round(rng.normal(0, reach))), p.col[s.idx[j]] + int(round(rng.normal(0, reach)))
                if not (0 <= r < g.shape[0] and 0 <= c < g.shape[1]):
                    continue
                i = int(p.cell[r, c])
                if i < 0:
                    continue
            elif rng.random() < 0.7:                                      # anywhere, the windier the likelier
                i = int(np.searchsorted(p.draw, rng.random()).clip(0, len(p.x) - 1))
            else:
                i = int(rng.integers(len(p.x)))
        if j is not None and int(s.idx[j]) in kept:
            continue
        idx2 = np.append(s.idx, i) if j is None else np.delete(s.idx, j) if i is None else np.where(np.arange(len(s.idx)) == j, i, s.idx)
        if not _allowed(p, s, j, i, idx2):
            continue
        new, G = s.with_change(j, i)
        v = s._score(new, G)
        if not np.isfinite(v) and np.isfinite(s.score):
            continue
        d = v - s.score
        if T0 is None:                                                    # how much a move usually changes: the first temperature
            if np.isfinite(d) and d != 0.0:
                size.append(abs(d))
            if len(size) >= warm:
                T0 = 0.3 * float(np.median(size))
            T = 0.3 * float(np.median(size)) if size else 0.0
        else:
            T = T0 * 0.003 ** z
        if d >= 0 or (T > 0 and np.isfinite(d) and rng.random() < np.exp(d / T)):
            t = _new_totals(p, s, j, i)
            if p.limits and not p.within(t):
                continue
            s.take(new, G, t, v)
            if v > best_score:
                best, best_score = new.copy(), v
        if m % max(1, moves // 50) == 0:
            trace.append((m, best_score))
    trace.append((moves, best_score))
    return best, trace, moves


def tidy(p: Problem, idx, stop: float | None = None, most: int = 512, rounds: int = 6) -> np.ndarray:
    """Every turbine tried on the places that could still be better, until none is. For energy alone the test is sharp: a place
    adds at most its own energy without wakes, so only places above what the turbine adds now need to be looked at."""
    s = _State(p, idx)
    kept, energy_only = set(int(i) for i in p.keep), p.goal == "net" and not p.floor
    for _ in range(rounds):
        moved = False
        for j in range(len(s.idx)):
            if int(s.idx[j]) in kept or (stop and time.time() > stop):
                continue
            rest, G = s.with_change(j, None)
            ok = _open(p, rest)
            ok[s.idx[j]] = False
            now, alone = float(p.farm.energy(s.idx, s.G).sum()), float(p.farm.energy(rest, G).sum())
            if energy_only:
                ok &= p.points.free > now - alone
            o = np.flatnonzero(ok)
            if not len(o):
                continue
            if energy_only:
                o = o[np.argsort(-p.points.free[o], kind="stable")][:most]
                e, top = np.full(len(o), -np.inf), now
                for a in range(0, len(o), 64):                            # windiest first: stop when not even the free wind could beat the best so far
                    if alone + p.points.free[o[a]] <= top:
                        break
                    e[a:a + 64] = p.farm.with_one_more(rest, G, o[a:a + 64])
                    top = max(top, float(e[a:a + 64].max()))
                o = o[np.argsort(-e, kind="stable")][:3]
            else:                                                         # other goals: the nearest places and the windiest
                d = np.hypot(p.x[o] - p.x[s.idx[j]], p.y[o] - p.y[s.idx[j]])
                o = np.unique(np.r_[o[np.argsort(d, kind="stable")][:24], o[np.argsort(-p.points.free[o], kind="stable")][:12]])
            for i in o.tolist():
                idx2 = np.where(np.arange(len(s.idx)) == j, i, s.idx)
                if not p.linked(idx2) or not p.caps_ok(idx2):
                    continue
                new, G2 = s.with_change(j, i)
                v = s._score(new, G2)
                if v > s.score + 1e-9 * abs(s.score):
                    t = _new_totals(p, s, j, i)
                    if p.limits and not p.within(t):
                        continue
                    s.take(new, G2, t, v)
                    moved = True
        if not moved:
            break
    return s.idx


def run(p: Problem, starts: int = 4, moves: int = 5000, seed: int = 1, seconds: float = 120.0, begin=None, log=lambda m: None) -> dict:
    """The search. begin: layouts (lists of places) to start from, before the program's own starts.

    Returns {"idx", "x", "y", "full" (the program's own energy), "score", "starts": [...], "spread_pct", "stopped", "trace"}."""
    if len(p.keep) > p.rules.n:
        raise OptimiseError(f"{len(p.keep)} turbines are to stay and only {p.rules.n} are allowed.")
    t0, rows, traces, done = time.time(), [], [], []
    begin = [list(map(int, b)) for b in begin or [] if len(b)]
    for k in range(max(1, starts)):
        rng = np.random.default_rng([int(seed), k])
        stop = t0 + seconds * (k + 1) / max(1, starts)
        t1 = time.time()
        if k < len(begin):
            name, idx = "the layout given", begin[k]
            if len(idx) < p.rules.n and p.rules.n_min is None:
                idx = build(p, rng, begin=idx)
        elif p.goal == "capacity":
            name, idx = "packed", fill(p, rng, stop=stop)
        elif k == len(begin):
            name, idx = "best place first, wakes counted", build(p, rng)
        else:
            name, idx = "the same with chance in it", build(p, rng, chance=0.015 * (k - len(begin)))
        if not len(idx):
            raise OptimiseError("No turbine could be placed under these rules.")
        if not p.linked(np.array(idx, int)):                          # a start that cannot hold together: grow one from its largest piece
            big = max(pieces(p.x[idx], p.y[idx], p.rules.link_m), key=len)
            idx = build(p, rng, begin=[idx[i] for i in big] if set(p.keep) <= {idx[i] for i in big} else [])
        idx, trace, made = anneal(p, idx, rng, moves, stop)
        idx = tidy(p, idx, stop + 0.25 * seconds / max(1, starts), rounds=3 if moves < 3000 else 6)
        bad = p.broken(idx)
        fast = _State(p, idx).score
        full = p.site.full(p.x[idx], p.y[idx])
        score = p.score(idx, float(full["wake"].sum()), float(full["gross"].sum()))
        rows.append({"start": k + 1, "from": name, "turbines": len(idx), "fast_score": fast, "score": score, "net_gwh": full["net_gwh"], "wake_loss_pct": full["wake_loss_pct"],
                     "moves": made, "seconds": round(time.time() - t1, 1), "stopped": made < moves and len(p.keep) < len(idx), "breaks": bad})
        traces.append(trace)
        done.append((idx, full, score))
        log(f"Start {k + 1} of {starts} ({name}): {len(idx)} turbines, {full['net_gwh']:.2f} GWh a year, wake loss {full['wake_loss_pct']:.2f} %.")
        if time.time() - t0 > seconds:
            break
    for b in begin:                                                   # a layout given is in the running as it stands, not only as a start
        if len(b) == len(done[0][0]) or p.rules.n_min is not None:
            full = p.site.full(p.x[b], p.y[b])
            rows.append({"start": 0, "from": "the layout given, unchanged", "turbines": len(b), "fast_score": _State(p, b).score,
                         "score": p.score(np.array(b), float(full["wake"].sum()), float(full["gross"].sum())), "net_gwh": full["net_gwh"],
                         "wake_loss_pct": full["wake_loss_pct"], "moves": 0, "seconds": 0.0, "stopped": False, "breaks": p.broken(b)})
            done.append((np.array(b, int), full, rows[-1]["score"]))
    if p.floor:                                                       # a floor is kept as the fast model counts it, so that is what ranks here
        done = [(i, f, r["fast_score"]) for (i, f, _), r in zip(done, rows)]
    sound = [k for k, r in enumerate(rows) if not r["breaks"] and np.isfinite(done[k][2])]
    if not sound:
        raise OptimiseError("No layout was found that keeps every rule (" + ", ".join(sorted({b for r in rows for b in r["breaks"]})) + "). Loosen one of them or allow fewer turbines.")
    top = max(len(done[k][0]) for k in sound) if p.rules.n_min is None else None
    pick = max((k for k in sound if top is None or len(done[k][0]) == top), key=lambda k: done[k][2])
    idx, full, score = done[pick]
    order = np.lexsort((p.x[idx], -p.y[idx]))                          # north to south, then west to east, as the program names them
    idx = np.asarray(idx)[order]
    nets = [rows[k]["net_gwh"] for k in sound if rows[k]["turbines"] == len(idx) and rows[k]["start"]]
    return {"idx": idx, "x": p.x[idx], "y": p.y[idx], "full": p.site.full(p.x[idx], p.y[idx]), "score": score, "best_start": rows[pick]["start"], "starts": rows,
            "spread_pct": 100.0 * (max(nets) / min(nets) - 1.0) if len(nets) > 1 and min(nets) > 0 else None,
            "best_two_pct": 100.0 * (sorted(nets)[-1] / sorted(nets)[-2] - 1.0) if len(nets) > 1 and min(nets) > 0 else None,
            "stopped": any(r["stopped"] for r in rows) or sum(1 for r in rows if r["start"]) < starts, "trace": traces, "seconds": round(time.time() - t0, 1)}
