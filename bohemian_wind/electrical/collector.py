"""The cables that gather the turbines' power at the substation: three ways to lay them, sized and compared.

  shortest tree      the least length that joins every turbine (Prim). No limit on what one cable carries: a lower bound
                     that often needs cables side by side near the substation.
  branches           a tree in which no cable carries more turbines than the largest cable can (Esau and Williams, 1966):
                     each turbine starts with its own cable to the substation, and the link that saves the most is made first;
                     then turbines are hung on a nearer one while that helps.
  strings            no branches: each cable runs from turbine to turbine (Clarke and Wright's savings, 1964, and a sweep round the
                     substation; the shorter is improved by moving and reversing stretches).

A link that would cross one already laid is not made where another exists; what still crosses is counted. All three are good
answers found by rule, not proven best ones. Lengths are straight, or along roads that are given.

Each stretch gets the smallest cable that carries its current, or the cheapest over the life when prices and the value of a
lost MWh are typed.

[COMPLIANCE] A comparison of layouts, not a design: no short circuit, protection, switching, earthing, joints, soil survey or
land agreement."""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import ElectricalError, flow
from .cables import Cable


# ---------- lengths ----------

def straight(xy: np.ndarray) -> np.ndarray:
    return np.hypot(xy[:, None, 0] - xy[None, :, 0], xy[:, None, 1] - xy[None, :, 1])


class Along:
    """Lengths along given lines (roads): the nodes are joined to the nearest point of a line and follow the lines."""

    def __init__(self, xy: np.ndarray, lines: list, snap_m: float = 25.0):
        from scipy.sparse import coo_matrix  # noqa: PLC0415
        from scipy.sparse.csgraph import connected_components, dijkstra  # noqa: PLC0415
        from scipy.spatial import cKDTree  # noqa: PLC0415
        pts, a, b, of_line, along = [], [], [], [], []
        run = [np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(np.asarray(ln, dtype=float), axis=0).T))]) for ln in lines]
        foot = np.full((len(xy), 2), np.inf)                              # where each node meets its nearest line: distance, metres along it
        whose = np.zeros(len(xy), int)
        for m, (ln, s) in enumerate(zip(lines, run)):
            A, d = np.asarray(ln, dtype=float)[:-1], np.diff(np.asarray(ln, dtype=float), axis=0)
            f = np.clip(((xy[:, None, :] - A[None]) * d[None]).sum(axis=2) / np.maximum((d ** 2).sum(axis=1), 1e-12)[None], 0, 1)
            gap = np.hypot(*np.moveaxis(xy[:, None, :] - A[None] - f[..., None] * d[None], 2, 0))
            k = gap.argmin(axis=1)
            here = np.arange(len(xy))
            nearer = gap[here, k] < foot[:, 0]
            foot[nearer] = np.column_stack([gap[here, k], s[k] + f[here, k] * np.diff(s)[k]])[nearer]
            whose[nearer] = m
        for m, (ln, s) in enumerate(zip(lines, run)):                     # points every 25 m, so that crossing roads find each other
            ln = np.asarray(ln, dtype=float)
            if s[-1] <= 0:
                continue
            q = np.unique(np.concatenate([s, np.linspace(0, s[-1], int(np.ceil(s[-1] / 25.0)) + 1), foot[whose == m, 1]]))
            k0 = len(pts)
            pts += list(np.column_stack([np.interp(q, s, ln[:, 0]), np.interp(q, s, ln[:, 1])]))
            of_line += [m] * len(q)
            along += list(q)
            a += list(range(k0, len(pts) - 1))
            b += list(range(k0 + 1, len(pts)))
        if not pts:
            raise ElectricalError("The roads file holds no line.")
        P = np.array(pts)
        tree = cKDTree(P)
        near = tree.query_pairs(snap_m, output_type="ndarray")            # junctions: points of different lines, or of one that comes back to itself
        ol, al = np.array(of_line), np.array(along)
        near = near[(ol[near[:, 0]] != ol[near[:, 1]]) | (np.abs(al[near[:, 0]] - al[near[:, 1]]) > 4 * snap_m)]
        self.off, at = tree.query(xy)
        n = len(P)
        P = np.vstack([P, xy])
        a = np.concatenate([a, near[:, 0], np.arange(n, n + len(xy))]).astype(int)
        b = np.concatenate([b, near[:, 1], at]).astype(int)
        ab = np.unique(np.sort(np.column_stack([a, b]), axis=1), axis=0)   # each link once: a matrix would add up the lengths of a link given twice
        a, b = ab[:, 0], ab[:, 1]
        d = np.maximum(np.hypot(*(P[a] - P[b]).T), 1e-6)
        g = coo_matrix((np.concatenate([d, d]), (np.concatenate([a, b]), np.concatenate([b, a]))), shape=(len(P), len(P))).tocsr()
        count, of = connected_components(g, directed=False)
        apart = [i for i in range(len(xy)) if of[n + i] != of[n]]
        if apart:
            raise ElectricalError(f"The roads do not join every turbine to the substation ({len(apart)} are cut off): the lines may not meet. Leave the roads out for straight lengths.")
        self.P, self.n = P, n
        self.length, self.pred = dijkstra(g, directed=False, indices=np.arange(n, n + len(xy)), return_predecessors=True)
        self.length = self.length[:, n:]

    def path(self, i: int, j: int) -> np.ndarray:
        k, out = self.n + j, []
        while k >= 0:
            out.append(k)
            k = int(self.pred[i, k])
        return self.P[out[::-1]]

    def trench(self, edges: list) -> float:
        """Metres of road with a cable beside it, each counted once however many cables share it."""
        used = set()
        for i, j in edges:
            k = self.n + j
            while (m := int(self.pred[i, k])) >= 0:
                used.add((min(k, m), max(k, m)))
                k = m
        return float(sum(np.hypot(*(self.P[a] - self.P[b])) for a, b in used))


# ---------- crossings ----------

def crosses(p, q, A: np.ndarray, B: np.ndarray) -> np.ndarray:
    """Which of the segments A[i] to B[i] cross the segment p to q between their ends."""
    if not len(A):
        return np.zeros(0, bool)
    side = lambda o, a, b: (a[..., 0] - o[..., 0]) * (b[..., 1] - o[..., 1]) - (a[..., 1] - o[..., 1]) * (b[..., 0] - o[..., 0])      # noqa: E731
    p, q = np.asarray(p, dtype=float), np.asarray(q, dtype=float)
    P, Q = np.broadcast_to(p, A.shape), np.broadcast_to(q, A.shape)
    tol = 1e-6 * max(1.0, float(np.hypot(*(q - p)))) * 1e2
    a, b, c, d = side(P, Q, A), side(P, Q, B), side(A, B, P), side(A, B, Q)
    return (a * b < 0) & (c * d < 0) & (np.minimum(np.minimum(abs(a), abs(b)), np.minimum(abs(c), abs(d))) > tol)


def count_crossings(xy: np.ndarray, edges: list) -> int:
    if len(edges) < 2:
        return 0
    E = np.array(edges)
    A, B = xy[E[:, 0]], xy[E[:, 1]]
    return int(sum(crosses(A[i], B[i], A[i + 1:], B[i + 1:]).sum() for i in range(len(E) - 1)))


# ---------- the three layouts: lists of (node, node nearer the substation) ----------

def shortest_tree(D: np.ndarray) -> list:
    """Prim's algorithm from node 0."""
    n = len(D)
    left = np.ones(n, bool)
    left[0] = False
    best, near, out = D[0].copy(), np.zeros(n, int), []
    for _ in range(n - 1):
        j = int(np.argmin(np.where(left, best, np.inf)))
        out.append((j, int(near[j])))
        left[j] = False
        closer = left & (D[j] < best)
        near[closer], best[closer] = j, D[j][closer]
    return out


def branches(D: np.ndarray, most: int, xy: np.ndarray | None = None, others: list = ()) -> list:
    """The tree with at most `most` turbines behind any cable: Esau and Williams' and the others given, each improved; the
    shortest is taken. xy: to avoid crossings."""
    found = [relink(D, e, most, xy) for e in (esau_williams(D, most, xy), *others)]
    return min(found, key=lambda e: (count_crossings(xy, e) if xy is not None else 0, sum(D[a, b] for a, b in e)))


def relink(D: np.ndarray, edges: list, most: int, xy=None, rounds: int = 400) -> list:
    """Hang a turbine, with all behind it, on a nearer one while that shortens the tree, fits the cable and crosses nothing."""
    n = len(D)
    up = np.zeros(n, int)
    for a, b in edges:
        up[a] = b
    for _ in range(rounds):
        head = np.arange(n)                                               # the turbine next to the substation on each one's way
        for _ in range(n):
            nxt = np.where(up[head] > 0, up[head], head)
            if (nxt == head).all():
                break
            head = nxt
        inside = np.zeros((n, n), bool)                                   # inside[k, j]: j hangs behind k
        for j in range(1, n):
            k = j
            while k:
                inside[k, j] = True
                k = up[k]
        size = inside.sum(axis=1)
        full = np.bincount(head[1:], minlength=n)[head]
        fits = np.where(head[:, None] == head[None, :], True, full[None, :] + size[:, None] <= most)
        fits[:, 0] = size <= most
        gain = np.where(fits & ~inside, D[np.arange(n), up][:, None] - D, -np.inf)
        gain[0] = -np.inf
        done = True
        for q in np.argsort(-gain, axis=None)[:50]:
            k, j = divmod(int(q), n)
            if gain[k, j] <= 1e-6:
                break
            if xy is not None:
                E = np.array([(a, up[a]) for a in range(1, n) if a != k])
                if len(E) and crosses(xy[k], xy[j], xy[E[:, 0]], xy[E[:, 1]]).any():
                    continue
            up[k], done = j, False
            break
        if done:
            break
    return rooted(n, [(a, int(up[a])) for a in range(1, n)])


def esau_williams(D: np.ndarray, most: int, xy: np.ndarray | None = None) -> list:
    n = len(D)
    comp = np.arange(n)
    gate = {i: i for i in range(1, n)}                                    # the turbine through which each group reaches the substation
    size = {i: 1 for i in range(1, n)}
    links: list = []
    barred = np.zeros((n, n), bool)
    while True:
        c = comp[1:]
        gates = np.array([D[0, gate[k]] for k in c])
        sizes = np.array([size[k] for k in c])
        ok = (c[:, None] != c[None, :]) & (sizes[:, None] + sizes[None, :] <= most) & ~barred[1:, 1:]
        gain = np.where(ok, gates[:, None] - D[1:, 1:], -np.inf)          # give up my group's cable, link to yours
        k = int(np.argmax(gain))
        i, j = k // (n - 1) + 1, k % (n - 1) + 1
        if gain.flat[k] <= 1e-9:
            break
        if xy is not None:
            now = links + [(g, 0) for m, g in gate.items() if m != comp[i]]
            E = np.array(now)
            if len(E) and crosses(xy[i], xy[j], xy[E[:, 0]], xy[E[:, 1]]).any():
                barred[i, j] = True
                continue
        links.append((i, j))
        a, b = int(comp[i]), int(comp[j])
        size[b] += size.pop(a)
        gate.pop(a)
        comp[comp == a] = b
    return rooted(n, links + [(g, 0) for g in gate.values()])


def rooted(n: int, edges: list) -> list:
    """The edges of a tree as (node, node nearer the substation)."""
    kids: dict = {}
    for a, b in edges:
        kids.setdefault(a, []).append(b)
        kids.setdefault(b, []).append(a)
    out, seen, todo = [], {0}, [0]
    while todo:
        a = todo.pop(0)
        for b in kids.get(a, []):
            if b not in seen:
                seen.add(b)
                out.append((b, a))
                todo.append(b)
    if len(seen) != n:
        raise ElectricalError("A turbine was left without a cable.")
    return out


def _length(D, route: list) -> float:
    return float(D[0, route[0]] + sum(D[a, b] for a, b in zip(route[:-1], route[1:])))


def _tidy(D, route: list) -> list:
    """A string made shorter by reversing stretches of it, its far end left free."""
    r, better = list(route), True
    while better:
        better = False
        for i in range(len(r)):
            for j in range(i + 1, len(r)):
                q = r[:i] + r[i:j + 1][::-1] + r[j + 1:]
                if _length(D, q) < _length(D, r) - 1e-9:
                    r, better = q, True
    return r


def _edges(routes: list) -> list:
    return [(b, a) for r in routes for a, b in zip([0] + r[:-1], r)]


def _savings(D: np.ndarray, most: int, xy) -> list:
    routes = [[i] for i in range(1, len(D))]
    barred: set = set()
    while len(routes) > 1:
        best = (1e-9, None)
        for a in range(len(routes)):
            for b in range(a + 1, len(routes)):
                A, B = routes[a], routes[b]
                if len(A) + len(B) > most:
                    continue
                have = D[0, A[0]] + D[0, B[0]]
                for x in ((A[::-1], B), (A, B), (A, B[::-1]), (B, A)):    # which ends meet; the substation is joined to the first
                    if (x[0][-1], x[1][0]) in barred:
                        continue
                    save = have - D[x[0][-1], x[1][0]] - D[0, x[0][0]]
                    if save > best[0]:
                        best = (save, (a, b, x[0] + x[1], (x[0][-1], x[1][0])))
        if best[1] is None:
            break
        a, b, new, link = best[1]
        if xy is not None:
            E = np.array(_edges([r for k, r in enumerate(routes) if k not in (a, b)] + [new]))
            hit = sum(crosses(xy[i], xy[j], xy[E[:, 0]], xy[E[:, 1]]).any() for i, j in (link, (0, new[0])))
            if hit:
                barred.add(link)
                continue
        routes = [r for k, r in enumerate(routes) if k not in (a, b)] + [new]
    return routes


def _sweep(D: np.ndarray, most: int, xy: np.ndarray) -> list:
    n = len(D) - 1
    turn = np.argsort(np.arctan2(xy[1:, 1] - xy[0, 1], xy[1:, 0] - xy[0, 0])) + 1
    best = None
    for s in range(min(n, most)):
        t = np.roll(turn, -s)
        routes = [_tidy(D, sorted((int(k) for k in t[i:i + most]), key=lambda k: D[0, k])) for i in range(0, n, most)]
        length = sum(_length(D, r) for r in routes)
        if best is None or length < best[0]:
            best = (length, routes)
    return best[1]


def _improve(D: np.ndarray, routes: list, most: int, xy, rounds: int = 60) -> list:
    """Move single turbines to a better place in any string while that shortens the whole and adds no crossing."""
    routes = [_tidy(D, r) for r in routes]
    now = count_crossings(xy, _edges(routes)) if xy is not None else 0
    for _ in range(rounds):
        best = (1e-6, None)
        for a, A in enumerate(routes):
            for i, k in enumerate(A):
                rest = A[:i] + A[i + 1:]
                gain = _length(D, A) - (_length(D, rest) if rest else 0.0)
                for b, B in enumerate(routes):
                    T = rest if a == b else B
                    if not T or len(T) + 1 > most:
                        continue
                    base = _length(D, T)
                    for j in range(len(T) + 1):
                        q = T[:j] + [k] + T[j:]
                        g = gain - (_length(D, q) - base)
                        if g > best[0]:
                            new = [r for r in ([q if c == b else rest if c == a else r for c, r in enumerate(routes)] if a != b else [q if c == a else r for c, r in enumerate(routes)]) if r]
                            if xy is None or count_crossings(xy, _edges(new)) <= now:
                                best = (g, new)
        if best[1] is None:
            break
        routes = [_tidy(D, r) for r in best[1]]
        now = min(now, count_crossings(xy, _edges(routes))) if xy is not None else 0
    return routes


def strings(D: np.ndarray, most: int, xy: np.ndarray, avoid: bool = True) -> list:
    """Routes from the substation outwards, each at most `most` turbines long: the shorter of two rules, improved."""
    line = xy if avoid else None
    options = [_savings(D, most, line), _sweep(D, most, xy)]
    if len(D) <= 61:
        options = [_improve(D, r, most, line) for r in options]
    key = lambda r: (count_crossings(xy, _edges(r)) if avoid else 0, sum(_length(D, q) for q in r))      # noqa: E731
    return min(options, key=key)


# ---------- sizing and losses ----------

@dataclass
class Sized:
    """A network with a cable on every stretch."""
    name: str
    edges: list                      # (node, node nearer the substation)
    length: np.ndarray               # m of each stretch
    behind: np.ndarray               # turbines behind each stretch
    cable: list                      # Cable of each stretch
    side: np.ndarray                 # cables laid side by side
    full: dict = field(default_factory=dict)      # flow at full load
    year_mwh: float = 0.0
    energy_mwh: float = 0.0
    loss_by_level: np.ndarray | None = None
    year_by_stretch: np.ndarray | None = None     # MWh a year
    idle: dict = field(default_factory=dict)      # flow with no wind

    @property
    def cable_m(self) -> float:
        return float((self.length * self.side).sum())

    def net(self, hz: float) -> flow.Branches:
        n = len(self.edges)
        at = np.zeros(n, int)
        parent = np.zeros(n, int)
        for k, (a, b) in enumerate(self.edges):
            at[a - 1], parent[a - 1] = k, b
        km = self.length[at] / 1000.0
        c = [self.cable[k] for k in at]
        m = self.side[at]
        return flow.Branches(parent, np.array([q.r for q in c]) * km / m, np.array([q.x for q in c]) * km / m, 2 * np.pi * hz * np.array([q.c for q in c]) * 1e-9 * km * m)


def turbines_behind(n: int, edges: list) -> np.ndarray:
    up = {a: b for a, b in edges}
    count = np.zeros(n, int)
    for k in range(1, n):
        a, steps = k, 0
        while a:
            count[a] += 1
            a, steps = up[a], steps + 1
            if steps > n:
                raise ElectricalError("The network has a loop.")
    return np.array([count[a] for a, _ in edges])


def per_cable(cable: Cable, kv: float, turbine_mva: float) -> int:
    """How many turbines this cable can carry."""
    return int(np.floor(np.sqrt(3) * kv * cable.amps / 1000.0 / turbine_mva + 1e-9))


def sized(name: str, edges: list, D: np.ndarray, cables: list, *, kv: float, turbine_mw: float, pf: float, duration: flow.Duration, slack: float = 0.0,
          hz: float = 50.0, loss_value: float | None = None, life_factor: float = 1.0) -> Sized:
    """Cables, flow and yearly loss of a layout. loss_value: what a lost MWh is worth; with prices on the cables the cheapest over
    the life is taken (life_factor: what a yearly sum is worth today), else the smallest that carries the current."""
    n = len(D)
    length = np.array([D[a, b] for a, b in edges]) * (1.0 + slack)
    behind = turbines_behind(n, edges)
    mva = turbine_mw / pf
    amps = behind * mva * 1000.0 / (np.sqrt(3) * kv)
    biggest = max(cables, key=lambda c: c.amps)
    side = np.maximum(1, np.ceil(amps / biggest.amps - 1e-9)).astype(int)
    by_value = loss_value is not None and all(c.price is not None for c in cables)

    def pick(k: int, floor: float) -> Cable:
        fits = [c for c in cables if c.amps >= floor - 1e-9] or [biggest]
        if not by_value:
            return min(fits, key=lambda c: c.amps)
        I = amps[k] / side[k]                                                                      # noqa: E741
        lost = lambda c: 3 * I ** 2 * c.r * 1e-6 * duration.loss_factor * float(duration.hours.sum())      # noqa: E731, B023  (MWh a year for each km)
        return min(fits, key=lambda c: 1000.0 * c.price + lost(c) * loss_value * life_factor)
    out = Sized(name, edges, length, behind, [pick(k, amps[k] / side[k]) for k in range(len(edges))], side)
    p = np.full((n - 1, 1), turbine_mw)
    q = p * np.tan(np.arccos(pf))
    for _ in range(6):                                                                             # the charging and the voltage move the current a little
        full = flow.solve(out.net(hz), p, q, kv)
        real = np.array([full["amps"][a - 1, 0] for a, _ in edges]) / out.side
        over = [k for k in range(len(edges)) if real[k] > out.cable[k].amps * (1 + 1e-9)]
        if not over:
            break
        for k in over:
            if real[k] > biggest.amps * (1 + 1e-9):
                out.side[k] += 1
                out.cable[k] = pick(k, real[k] * (out.side[k] - 1) / out.side[k])
            else:
                out.cable[k] = pick(k, real[k])
    out.full = {**full, "amps_each": real, "load": real / np.array([c.amps for c in out.cable])}
    share = duration.share
    year = flow.solve(out.net(hz), p * share[None, :], q * share[None, :], kv)
    out.loss_by_level = year["loss_mw"].sum(axis=0)
    out.year_mwh = float((out.loss_by_level * duration.hours).sum())
    out.year_by_stretch = (year["loss_mw"] * duration.hours[None, :]).sum(axis=1)[[a - 1 for a, _ in edges]]
    out.idle = flow.solve(out.net(hz), 0 * p, 0 * q, kv)
    out.energy_mwh = float((n - 1) * turbine_mw * (share * duration.hours).sum())
    return out


def price_of(s: Sized) -> float | None:
    if any(c.price is None for c in s.cable):
        return None
    return float(sum(L * m * c.price for L, m, c in zip(s.length, s.side, s.cable)))


def life(years: float, return_pct: float) -> float:
    """What one a year is worth today."""
    r = return_pct / 100.0
    return years if r <= 0 else (1 - (1 + r) ** -years) / r
