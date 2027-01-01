"""Access roads over the terrain with a limit on the gradient along the road, not on the slope of the ground.

A road may run along a steep hillside if it climbs slowly. So each step of the search is judged by its rise along the
direction of travel, and the slope across it only makes it dearer, up to a limit.

  search     least effort (Dijkstra) over cells and headings: 32 directions, so the road knows where it comes from.
             A turn of angle t between two legs is allowed when a curve of the least radius R fits: R tan(t/2) <= half
             of each leg. A hairpin (a half circle of radius R or a little more) is a step of its own.
  effort     metres x (1 + side cut), dearer for a stream to cross, a hairpin and a turn, cheaper on a road that exists.
             Side cut: the balanced cut of a formation B wide on ground of slope t across it, B^2 t / (8 (1 - n t)) a metre,
             against SIDE_CUT_M3 = a metre that costs twice.
  network    the turbine cheapest to reach is joined first, and the next ones may leave from any road already placed.
  line       the staircase of the cells is pulled straight where the same limits allow it, and each corner becomes a curve.
  level      civil/profile.py: cut and fill as small as the gradient limit allows.

The gradient in the search is that of the ground smoothed over two cells (a Gaussian whose deviation is one): a road's
cut and fill levels out what is shorter, and the random error of the public heights, 45 to 90 m long, with it. The level line then holds the limit exactly, and its depth of cut and fill is reported.

A long load on a bend, in steady turning (a rigid body turns about one point): the axle line of the trailer touches its
innermost circle at a distance a behind the kingpin, a = L (1 - steer / 2) for a rear bogie L behind it that steers from 0
(fixed) to 1 (follows the kingpin's circle).
  innermost circle  sqrt(R^2 - a^2)       rear bogie  sqrt(R^2 - a^2 + (L - a)^2)       blade tip  sqrt(R^2 - a^2 + (L - a + overhang)^2)
That is the room of a full circle; a short bend needs less. The widening of the running surface follows Cain and Langdon
(1982), as given in FAO Conservation Guide 13/5, chapter 3: (R - sqrt(R^2 - L^2)) (1 - exp(0.216 - 0.015 D R / L)), D in degrees.

[COMPLIANCE] A first sketch on public terrain: no survey, land agreement, soil, drainage design or transport study.
"""
from __future__ import annotations

import heapq
from dataclasses import dataclass, field

import numpy as np

from . import CivilError, profile

_QUARTER = ((0, 1), (1, 3), (1, 2), (2, 3), (1, 1), (3, 2), (2, 1), (3, 1))
MOVES = tuple(m for turn in ((1, 0), (0, 1), (-1, 0), (0, -1)) for m in ((a * turn[0] + b * turn[1], b * turn[0] - a * turn[1]) for a, b in _QUARTER))      # (north, east), anticlockwise
SIDE_CUT_M3 = 5.0            # a metre of road with this much side cut costs as much again as a flat metre
TURN_M = 10.0                # a turn of 45 degrees counts as this many metres: fewer needless bends
HAIRPIN_M = 150.0            # a hairpin's platform counts as this many metres beside its own length
MOST_CELLS = 40_000          # the search grid is made coarser above this
JUNCTION_DEG = 45.0          # a side road leaves a road already placed within this angle of the way the trucks come (its first curve may add to it)
SHARP_DEG = 100.0            # a side road that turns off by more than this needs a turning head
BIG = 1e6
FAR_M = 1e12                 # further than any way, and nearer than a way that is closed
BLOCK = 1024                 # cells worked on at a time


@dataclass
class Limits:
    """What a road may do. Provisional screening values: the transport study of the turbine chosen replaces them."""
    grade_pct: float = 12.0          # steepest gradient along the road
    radius_m: float = 50.0           # least radius of the centre line
    width_m: float = 5.0             # running width
    cross_pct: float = 50.0          # steepest ground across the road
    side_cut: float = 1.0            # cut slope, horizontal to one vertical
    side_fill: float = 1.5           # fill slope, horizontal to one vertical
    vertical_radius_m: float = 450.0
    smooth_m: float | None = None    # the ground is smoothed over this before its gradient is judged; None: two cells
    hairpins: bool = True
    hairpin_grade_pct: float = 8.0
    hairpin_depth_m: float = 3.0     # cut on one leg and fill on the other that a hairpin's platform may need
    reuse: float = 0.35              # a metre of existing road against a metre of new road
    crossing_m: float = 200.0        # a stream crossing counts as this many metres


# ---------- long loads on bends ----------

def widening(radius_m: float, wheelbase_m: float, deflection_deg: float | None = None) -> float:
    """Off-tracking of a truck on a curve, m: how far its last axle runs inside its first. Without an angle: a full circle."""
    R, L = float(radius_m), float(wheelbase_m)
    if R <= L:
        raise CivilError(f"A truck with a wheelbase of {L:g} m cannot follow a curve of radius {R:g} m.")
    full = R - np.sqrt(R * R - L * L)
    if deflection_deg is None:
        return float(full)
    return float(full * max(0.0, 1.0 - np.exp(0.216 - 0.015 * abs(deflection_deg) * R / L)))


def sweep(radius_m: float, bogie_m: float, overhang_m: float, vehicle_m: float = 3.0, steer: float = 1.0) -> dict | None:
    """The strip a long load sweeps on a full circle, seen from the centre line: metres inside it, outside it and in all.
    bogie_m: from the kingpin to the rear bogie. None when the load cannot follow the circle."""
    a = bogie_m * (1.0 - steer / 2.0)
    if radius_m <= a:
        return None
    touch2 = radius_m ** 2 - a ** 2
    tip = np.sqrt(touch2 + (bogie_m - a + overhang_m) ** 2)
    inner = np.sqrt(touch2) - vehicle_m / 2
    outer = max(tip, radius_m) + vehicle_m / 2
    return {"inside": float(radius_m - inner), "outside": float(outer - radius_m), "width": float(outer - inner)}


def radius_for(clear_m: float, bogie_m: float, overhang_m: float, vehicle_m: float = 3.0, steer: float = 1.0) -> float:
    """The least radius at which the load stays inside a strip clear_m wide."""
    if clear_m <= vehicle_m:
        raise CivilError(f"A strip {clear_m:g} m wide does not hold a vehicle {vehicle_m:g} m wide.")
    lo, hi = bogie_m * (1.0 - steer / 2.0) + 1e-6, 1e5
    for _ in range(100):
        mid = (lo + hi) / 2
        s = sweep(mid, bogie_m, overhang_m, vehicle_m, steer)
        lo, hi = (mid, hi) if s is None or s["width"] > clear_m else (lo, mid)
    return float(hi)


# ---------- streams ----------

def drainage(z: np.ndarray, cell_m: float) -> tuple:
    """(area draining through each cell in km2, the cell each one drains to, -1 at the edge). Hollows are filled from their
    lowest way out (priority flood, Barnes and others 2014), and each cell drains to its steepest neighbour (D8)."""
    ny, nx = z.shape
    flat = z.ravel()
    done = np.zeros(ny * nx, bool)
    down = np.full(ny * nx, -1)
    heap = []
    edge = np.zeros((ny, nx), bool)
    edge[[0, -1], :] = edge[:, [0, -1]] = True
    for k in np.flatnonzero(edge):
        heap.append((float(flat[k]), int(k)))
        done[k] = True
    heapq.heapify(heap)
    order = []
    level = flat.astype(float).copy()
    near = [(dy, dx, float(np.hypot(dy, dx))) for dy in (-1, 0, 1) for dx in (-1, 0, 1) if dy or dx]
    while heap:
        h, k = heapq.heappop(heap)
        order.append(k)
        i, j = divmod(k, nx)
        for dy, dx, _ in near:
            a, b = i + dy, j + dx
            if 0 <= a < ny and 0 <= b < nx:
                q = a * nx + b
                if not done[q]:
                    done[q] = True
                    down[q] = k                                      # the way out found by the flood; bettered below
                    level[q] = max(level[q], h + 1e-6)
                    heapq.heappush(heap, (float(level[q]), q))
    L = level.reshape(ny, nx)
    best = np.zeros((ny, nx))
    to = down.reshape(ny, nx).copy()
    idx = np.arange(ny * nx).reshape(ny, nx)
    for dy, dx, d in near:
        me = (slice(max(0, -dy), ny - max(0, dy)), slice(max(0, -dx), nx - max(0, dx)))
        it = (slice(max(0, dy), ny - max(0, -dy)), slice(max(0, dx), nx - max(0, -dx)))
        drop = (L[me] - L[it]) / d
        better = (drop > best[me]) & ~edge[me]
        best[me] = np.where(better, drop, best[me])
        to[me] = np.where(better, idx[it], to[me])
    to = to.ravel()
    area = np.full(ny * nx, (cell_m / 1000.0) ** 2)
    for k in np.argsort(-level, kind="stable"):
        if to[k] >= 0:
            area[to[k]] += area[k]
    return area.reshape(ny, nx), to.reshape(ny, nx)


def crossings(x, y, s, segs: np.ndarray, info=None, merge_m: float = 50.0) -> list:
    """Where the line x, y (with its chainage s) cuts the segments (x1, y1, x2, y2): [{"s", "x", "y", "i"}], those closer
    together than merge_m counted once."""
    segs = np.asarray(segs, dtype=float).reshape(-1, 4)
    if not len(segs) or len(x) < 2:
        return []
    x, y, s = (np.asarray(v, dtype=float) for v in (x, y, s))
    out = []
    ax, ay = segs[:, 0], segs[:, 1]
    ux, uy = segs[:, 2] - ax, segs[:, 3] - ay
    for i in range(len(x) - 1):
        vx, vy = x[i + 1] - x[i], y[i + 1] - y[i]
        den = vx * uy - vy * ux
        with np.errstate(divide="ignore", invalid="ignore"):
            t = ((ax - x[i]) * uy - (ay - y[i]) * ux) / den
            r = ((ax - x[i]) * vy - (ay - y[i]) * vx) / den
        for q in np.flatnonzero((den != 0) & (t >= 0) & (t < 1) & (r >= 0) & (r <= 1)):
            out.append({"s": float(s[i] + t[q] * (s[i + 1] - s[i])), "x": float(x[i] + t[q] * vx), "y": float(y[i] + t[q] * vy), "i": int(q)})
    out.sort(key=lambda c: c["s"])
    kept = []
    for c in out:
        if not kept or c["s"] - kept[-1]["last"] > merge_m:
            kept.append({**c, "last": c["s"]})
        else:
            kept[-1]["last"] = c["s"]
            if info is not None and info[c["i"]] > info[kept[-1]["i"]]:
                kept[-1]["i"] = c["i"]
    return [{k: c[k] for k in ("s", "x", "y", "i")} for c in kept]


# ---------- the ground a road is searched on ----------

class Ground:
    """The search grid: the terrain sampled on cells that suit the least radius, inside the window of the points."""

    def __init__(self, grid, points: list, lim: Limits, *, cell_m: float = 30.0, margin_m: float | None = None, closed=None, roads=None,
                 streams=None, stream_km2: float = 0.0):
        from scipy.ndimage import gaussian_filter  # noqa: PLC0415
        self.grid, self.lim = grid, lim
        px, py = np.array([p[0] for p in points], dtype=float), np.array([p[1] for p in points], dtype=float)
        span = max(px.max() - px.min(), py.max() - py.min())
        margin = float(margin_m if margin_m is not None else max(1000.0, 0.3 * span))
        x0, x1 = max(px.min() - margin, grid.x[0]), min(px.max() + margin, grid.x[-1])
        y0, y1 = max(py.min() - margin, grid.y[0]), min(py.max() + margin, grid.y[-1])
        needed = 2.0 * lim.radius_m * np.tan(np.arctan2(1, 3) / 2)          # the smallest turn between two headings must fit one cell
        cell = max(float(cell_m), needed * 1.0001, float(np.sqrt((x1 - x0) * (y1 - y0) / MOST_CELLS)))
        self.cell = cell
        self.x, self.y = np.arange(x0, x1 + 1e-6, cell), np.arange(y0, y1 + 1e-6, cell)
        X, Y = np.meshgrid(self.x, self.y)
        self.shape = X.shape
        self.raw = grid.sample(X, Y)
        self.smooth_m = float(2.0 * cell if lim.smooth_m is None else lim.smooth_m)
        fine = grid.elev if self.smooth_m <= 0 else gaussian_filter(grid.elev, self.smooth_m / grid.res / 2.0, mode="nearest")
        self.soft = fine                                                    # the smoothed ground on the terrain's own cells
        self.z = grid.sample(X, Y, fine)
        self.gy, self.gx = np.gradient(self.z, cell)
        r, c = grid.index(X, Y)
        self.shut = np.zeros(self.shape, bool) if closed is None else np.asarray(closed, bool)[r, c]
        self.road = self._near(roads, 0.75 * cell)
        self.stream_from = "none"
        self.segs, self.seg_info = np.zeros((0, 4)), None
        if streams is not None and len(streams):
            self.stream_from = "file"
            self.segs = np.asarray(streams, dtype=float)
        elif stream_km2 > 0 and np.ptp(self.raw) > 1.0:
            area, to = drainage(self.raw, cell)
            k = np.flatnonzero((area.ravel() >= stream_km2) & (to.ravel() >= 0))
            if len(k):
                nx, t = self.shape[1], to.ravel()[k]
                self.stream_from = "terrain"
                self.segs = np.column_stack([self.x[k % nx], self.y[k // nx], self.x[t % nx], self.y[t // nx]])
                self.seg_info = area.ravel()[k]
        self.wet = self._near(self.segs, 0.71 * cell)

    def _near(self, segs, radius: float) -> np.ndarray:
        """Cells within radius of any of the segments."""
        out = np.zeros(self.shape, bool)
        if segs is None or not len(segs):
            return out
        ax, ay, bx, by = np.asarray(segs, dtype=float).T
        at = lambda v, line: np.clip(np.floor((v - line[0]) / self.cell), 0, len(line)).astype(int)      # noqa: E731
        c0, c1 = at(np.minimum(ax, bx) - radius, self.x), at(np.maximum(ax, bx) + radius + 2 * self.cell, self.x)
        r0, r1 = at(np.minimum(ay, by) - radius, self.y), at(np.maximum(ay, by) + radius + 2 * self.cell, self.y)
        size = np.column_stack([r1 - r0, c1 - c0])
        for high, wide in np.unique(size, axis=0):                       # those with a window of one size together
            if high <= 0 or wide <= 0:
                continue
            k = np.flatnonzero((size == (high, wide)).all(axis=1))[:, None, None]
            r, c = np.broadcast_arrays(r0[k] + np.arange(high)[None, :, None], c0[k] + np.arange(wide)[None, None, :])
            X, Y, dx, dy = self.x[c] - ax[k], self.y[r] - ay[k], bx[k] - ax[k], by[k] - ay[k]
            L2 = dx * dx + dy * dy
            t = np.clip((X * dx + Y * dy) / np.where(L2 > 0, L2, 1.0), 0, 1)
            near = np.hypot(X - t * dx, Y - t * dy) <= radius
            out[r[near], c[near]] = True
        return out

    def cell_of(self, px, py) -> np.ndarray:
        j = np.clip(np.round((np.asarray(px, dtype=float) - self.x[0]) / self.cell).astype(int), 0, self.shape[1] - 1)
        i = np.clip(np.round((np.asarray(py, dtype=float) - self.y[0]) / self.cell).astype(int), 0, self.shape[0] - 1)
        return i * self.shape[1] + j

    def side(self, cross: np.ndarray) -> np.ndarray:
        """Metres a metre of road counts for on ground of this slope (a ratio) across it."""
        t = np.minimum(np.abs(cross), 0.95 / max(self.lim.side_cut, 1e-6))
        return 1.0 + (self.lim.width_m ** 2 * t / (8.0 * (1.0 - self.lim.side_cut * t))) / SIDE_CUT_M3

    def level(self, px, py) -> np.ndarray:
        """The smoothed ground at points."""
        return self.grid.sample(px, py, self.soft)


# ---------- the search ----------

def turn_fits(h_in: int, h_out: int, cell: float, radius: float) -> float | None:
    """The angle (radians) between two headings when a curve of this radius fits between their legs, else None."""
    a, b = MOVES[h_in], MOVES[h_out]
    t = abs((np.arctan2(b[0], b[1]) - np.arctan2(a[0], a[1]) + np.pi) % (2 * np.pi) - np.pi)
    if t > np.radians(100.0):
        return None
    leg = cell * min(np.hypot(*a), np.hypot(*b))
    return float(t) if radius * np.tan(t / 2) <= leg / 2 * (1 + 1e-9) else None


class Network:
    """The search over cells and headings. State: the cell x 32 + the heading a road arrives with."""

    def __init__(self, ground: Ground):
        from scipy.sparse import csr_matrix  # noqa: PLC0415
        g, lim = ground, ground.lim
        self.g = g
        ny, nx = g.shape
        N, H, cell = ny * nx, len(MOVES), g.cell
        gmax = lim.grade_pct / 100.0
        pad = 3
        wide = lambda a, fill: np.pad(a, pad, constant_values=fill)      # noqa: E731

        def seen(padded, dy, dx):
            return padded[pad + dy:pad + dy + ny, pad + dx:pad + dx + nx]
        Z, S, R, W = wide(g.z, np.nan), wide(g.shut, True), wide(g.road, False), wide(g.wet, False)
        GX, GY = wide(g.gx, 0.0), wide(g.gy, 0.0)
        cost = np.full((H, N), np.inf)
        for h, (dy, dx) in enumerate(MOVES):
            d = cell * float(np.hypot(dy, dx))
            uy, ux = dy * cell / d, dx * cell / d
            z1 = seen(Z, dy, dx)
            ok = ~g.shut & ~seen(S, dy, dx) & (np.abs(z1 - g.z) <= gmax * d * (1 + 1e-9))
            on_road = g.road & seen(R, dy, dx)
            m = max(abs(dy), abs(dx))
            if (abs(dy), abs(dx)) == (1, 1):
                mid = (g.z + z1 + seen(Z, 0, dx) + seen(Z, dy, 0)) / 4
                ok &= (np.abs(mid - g.z) <= gmax * d / 2 * (1 + 1e-9)) & (np.abs(z1 - mid) <= gmax * d / 2 * (1 + 1e-9))
                ok &= ~(seen(S, 0, dx) & seen(S, dy, 0))
            elif m > 1:                                                  # the points between: each on a line of the grid, between two cells
                last = g.z
                for k in range(1, m + 1):
                    fy, fx = dy * k / m, dx * k / m
                    a, b = (int(np.floor(fy)), int(np.floor(fx))), (int(np.ceil(fy)), int(np.ceil(fx)))
                    t = abs(fy - a[0]) + abs(fx - a[1])
                    now = seen(Z, *a) * (1 - t) + seen(Z, *b) * t
                    ok &= np.abs(now - last) <= gmax * d / m * (1 + 1e-9)
                    ok &= ~(seen(S, *a) & seen(S, *b)) if 0 < t < 1 else ~seen(S, *a)
                    last = now
            cross = 0.5 * (-g.gx * uy + g.gy * ux - seen(GX, dy, dx) * uy + seen(GY, dy, dx) * ux)
            ok &= np.abs(cross) <= lim.cross_pct / 100.0
            c = d * np.where(on_road, lim.reuse, g.side(cross)) + np.where(seen(W, dy, dx) & ~g.wet & ~on_road, lim.crossing_m, 0.0)
            cost[h] = np.where(ok, c, np.inf).ravel()
        flip, flip_to = [], []
        cells = np.arange(N)
        if lim.hairpins:
            for h, (dy, dx) in enumerate(MOVES):
                for side in (1, -1):
                    oy, ox = side * dx, -side * dy                       # across the heading: right angles on the grid
                    k = int(np.ceil(2 * lim.radius_m / (cell * np.hypot(oy, ox)) - 1e-9))
                    oy, ox = k * oy, k * ox
                    chord = cell * float(np.hypot(oy, ox))
                    u = np.array((dy, dx)) / np.hypot(dy, dx)
                    ay, ax = np.round(np.array((oy, ox)) / 2 + u * chord / 2 / cell).astype(int)     # the top of the bend
                    p = max(abs(oy), abs(ox), abs(ay), abs(ax))
                    big = lambda a, fill: np.pad(a, p, constant_values=fill)      # noqa: E731, B023
                    at = lambda a, y, x: a[p + y:p + y + ny, p + x:p + x + nx]      # noqa: E731, B023
                    Zp, Sp = big(g.z, np.nan), big(g.shut, True)
                    arc = np.pi * chord / 2
                    rise = np.abs(at(Zp, oy, ox) - g.z)
                    top = at(Zp, ay, ax)
                    room = 2 * lim.hairpin_depth_m
                    gh = min(gmax, lim.hairpin_grade_pct / 100.0)
                    ok = ~g.shut & ~at(Sp, oy, ox) & ~at(Sp, ay, ax) & (rise <= gh * arc + room)
                    ok &= (np.abs(top - g.z) <= gh * arc / 2 + room) & (np.abs(at(Zp, oy, ox) - top) <= gh * arc / 2 + room)
                    slope = np.hypot(g.gx, g.gy)
                    back = (h + H // 2) % H                              # the bend is left straight: the next step along the way back belongs to it
                    lands = np.clip(cells + oy * nx + ox, 0, N - 1)
                    flip.append(np.where(ok.ravel(), (arc * g.side(np.minimum(slope, 0.9)) + HAIRPIN_M).ravel() + cost[back][lands], np.inf))
                    flip_to.append((oy * nx + ox + MOVES[back][0] * nx + MOVES[back][1], back))
        turns = [[(h2, t) for h2 in range(H) if (t := turn_fits(h1, h2, cell, lim.radius_m)) is not None] for h1 in range(H)]
        if min(len(t) for t in turns) < 3:
            raise CivilError("The least radius is too large for the cells the ground is searched on.")
        # each state has the same number of ways on, one after the other in the graph; a way that is closed costs without end and is never taken
        most = max(len(t) for t in turns)
        width = most + (2 if lim.hairpins else 0)
        ways = np.concatenate([cost, *(np.asarray(flip) for _ in range(bool(flip))), np.full((1, N), np.inf)])
        which, turning, ahead = np.full((H, width), len(ways) - 1), np.zeros((H, width)), np.zeros((H, width), dtype=int)
        for h1 in range(H):
            for k, (h2, t) in enumerate(turns[h1]):
                which[h1, k], turning[h1, k], ahead[h1, k] = h2, TURN_M * t / (np.pi / 4), (MOVES[h2][0] * nx + MOVES[h2][1]) * H + h2
            for k in range(width - most):
                which[h1, most + k], ahead[h1, most + k] = H + 2 * h1 + k, flip_to[2 * h1 + k][0] * H + flip_to[2 * h1 + k][1]
        data, to = np.empty((N, H, width)), np.empty((N, H, width), np.int32)
        for first in range(0, N, BLOCK):                                 # a block of cells at a time: what is read and written lies close together
            some = slice(first, first + BLOCK)
            data[some] = (ways[:, some][which] + turning[:, :, None]).transpose(2, 0, 1)
            to[some] = np.clip(cells[some, None, None] * H + ahead, 0, N * H - 1)
        self.graph = csr_matrix((data.ravel(), to.ravel(), np.arange(0, data.size + 1, width)), shape=(N * H, N * H))
        self.N, self.H = N, H
        self.dist = np.full(N * H, np.inf)
        self.pred = np.full(N * H, -1, np.int32)

    def states(self, cells, along=None) -> np.ndarray:
        """The states a road can leave these cells in. along: the direction (radians) the trucks come at each cell, for a side road they
        can turn into; without it, any heading."""
        src = (np.asarray(cells, dtype=int)[:, None] * self.H + np.arange(self.H)[None, :])
        if along is not None:
            way = np.array([np.arctan2(dy, dx) for dy, dx in MOVES])
            off = np.abs((way[None, :] - np.asarray(along)[:, None] + np.pi) % (2 * np.pi) - np.pi)
            src = src[off <= np.radians(JUNCTION_DEG)]
        return np.unique(src.ravel())

    def spread(self, states, limit: float = np.inf) -> None:
        """Let roads leave from these states too, and bring the effort up to date as far as this from them."""
        from scipy.sparse.csgraph import dijkstra  # noqa: PLC0415
        if not len(states):
            return
        d, p, _ = dijkstra(self.graph, directed=True, indices=states, return_predecessors=True, min_only=True, limit=min(limit, FAR_M))
        better = np.flatnonzero(d < self.dist)
        self.dist[better] = d[better]
        self.pred[better] = np.where(p[better] < 0, -1, p[better])

    def grow(self, cells, limit: float = np.inf, along=None) -> None:
        """Add cells a road can be joined at and bring the effort to everywhere up to date."""
        self.spread(self.states(cells, along), limit)

    def reach(self, cell: int) -> tuple:
        """(effort, state) of the best arrival at a cell."""
        k = int(cell) * self.H
        h = int(np.argmin(self.dist[k:k + self.H]))
        return float(self.dist[k + h]), k + h

    def trace(self, state: int) -> list:
        """States from the start to this one."""
        out = [int(state)]
        while self.pred[out[-1]] >= 0:
            out.append(int(self.pred[out[-1]]))
        return out[::-1]


# ---------- from cells to a line ----------

def _pull(g: Ground, pts: np.ndarray, d_in, d_out, came: float | None = None, reach: int = 30) -> tuple:
    """The vertices of the cheapest line through a choice of the points, under the same limits as the search.
    d_in, d_out: directions the line must keep at its ends (beside a hairpin). came: the direction (radians) the trucks come from, at a junction."""
    lim, n = g.lim, len(pts)
    if n <= 2:
        return pts, True
    R, gmax = lim.radius_m, lim.grade_pct / 100.0
    K = min(reach, n - 1)
    leg, eff, ang = (np.full((n, K), np.inf) for _ in range(3))
    for j in range(n - 1):
        k = np.arange(j + 1, min(n, j + 1 + K))
        d = pts[k] - pts[j]
        L = np.hypot(d[:, 0], d[:, 1])
        L = np.maximum(L, 1e-6)
        m = max(3, int(np.ceil(L.max() / (g.cell / 2))) + 1)
        f = np.linspace(0, 1, m)[None, :]
        X, Y = pts[j][0] + d[:, :1] * f, pts[j][1] + d[:, 1:] * f
        z = g.level(X, Y)
        w = np.maximum(np.round(g.cell / (L / (m - 1))), 1).astype(int)          # a cell's length, in samples of this leg
        over = np.zeros(len(k))
        for v in np.unique(w):
            v = min(int(v), m - 1)
            q = np.minimum(w, m - 1) == v
            over[q] = np.maximum(np.abs(z[q, v:] - z[q, :-v]).max(axis=1) / (v * L[q] / (m - 1)) - gmax, 0.0)
        cc = g.cell_of(X, Y)
        ux, uy = d[:, 0] / L, d[:, 1] / L
        cross = -g.gx.ravel()[cc] * uy[:, None] + g.gy.ravel()[cc] * ux[:, None]
        road, wet = g.road.ravel()[cc], g.wet.ravel()[cc]
        per = np.where(road, lim.reuse, g.side(cross))
        c = L * per.mean(axis=1) + lim.crossing_m * (wet[:, 1:] & ~wet[:, :-1] & ~road[:, 1:]).sum(axis=1)
        c += BIG * g.shut.ravel()[cc].mean(axis=1) * L / g.cell + 200.0 * L * over / gmax + 50.0 * L * np.maximum(np.abs(cross).max(axis=1) - lim.cross_pct / 100.0, 0.0)
        leg[j, :len(k)], eff[j, :len(k)], ang[j, :len(k)] = L, c, np.arctan2(d[:, 1], d[:, 0])
    best = np.full((n, K), np.inf)                         # least effort of a line whose last leg is j -> j + 1 + k
    back = np.full((n, K), -1)

    def bend(a, b, la, lb):
        t = np.abs((b - a + np.pi) % (2 * np.pi) - np.pi)
        short = np.maximum(R * np.tan(np.minimum(t, 3.0) / 2) - np.minimum(la, lb), 0.0)
        return TURN_M * t / (np.pi / 4) + 1e3 * (short > 1e-6) + 100.0 * short
    first = eff[0] + (bend(np.arctan2(d_in[1], d_in[0]), ang[0], 0.0, leg[0] / 2) if d_in is not None else 0.0)
    if came is not None:
        first = first + 100.0 * np.maximum(np.degrees(np.abs((ang[0] - came + np.pi) % (2 * np.pi) - np.pi)) - SHARP_DEG, 0.0)
    best[0] = np.where(np.isfinite(eff[0]), first, np.inf)
    for j in range(1, n - 1):
        i = np.arange(max(0, j - K), j)
        q = j - i - 1
        prior, a_in, l_in = best[i, q], ang[i, q], leg[i, q]
        ok = np.isfinite(eff[j])
        tot = prior[:, None] + eff[j][None, ok] + bend(a_in[:, None], ang[j][None, ok], np.where(i == 0, 1.0, 0.5)[:, None] * l_in[:, None], leg[j][None, ok] / 2)
        w = np.argmin(tot, axis=0)
        best[j, ok], back[j, ok] = tot[w, np.arange(tot.shape[1])], i[w]
    i = np.arange(max(0, n - 1 - K), n - 1)
    q = n - 2 - i
    last = best[i, q] + (bend(ang[i, q], np.arctan2(d_out[1], d_out[0]), leg[i, q] / 2, 0.0) if d_out is not None else 0.0)
    j = int(i[np.argmin(last)])
    chain, k = [n - 1, j], n - 1
    while j != 0:
        j, k = int(back[j, k - j - 1]), j
        chain.append(j)
    return pts[chain[::-1]], bool(last.min() < BIG)


def _arc(p, q, d, steps: int = 12) -> np.ndarray:
    """Half circle from p to q that leaves p along the direction d (at right angles to pq)."""
    p, q = np.asarray(p, dtype=float), np.asarray(q, dtype=float)
    m, r = (p + q) / 2, np.hypot(*(q - p)) / 2
    t = np.linspace(0, np.pi, steps + 1)
    return m + (p - m)[None, :] * np.cos(t)[:, None] + (np.asarray(d, dtype=float) * r)[None, :] * np.sin(t)[:, None]


@dataclass
class Line:
    """A road's centre line, sampled every step or closer."""
    x: np.ndarray
    y: np.ndarray
    s: np.ndarray
    curves: list = field(default_factory=list)     # {"from", "to", "radius_m", "angle_deg", "hairpin"}
    level: np.ndarray | None = None                # of the road
    ground: np.ndarray | None = None

    @property
    def length(self) -> float:
        return float(self.s[-1])

    def at(self, s) -> tuple:
        return np.interp(s, self.s, self.x), np.interp(s, self.s, self.y)


def _curved(vertices: np.ndarray, radius: float, step: float = 5.0) -> tuple:
    """(points, curves) of a line whose corners are rounded with the radius, or with the largest one that fits.
    Two corners share the leg between them; the first and the last leg belong to one corner alone."""
    v = np.asarray(vertices, dtype=float)
    pts, curves = [v[0]], []
    length = lambda: float(np.sum(np.hypot(*np.diff(np.array(pts), axis=0).T))) if len(pts) > 1 else 0.0      # noqa: E731
    for i in range(1, len(v) - 1):
        a, b = v[i] - v[i - 1], v[i + 1] - v[i]
        la, lb = np.hypot(*a), np.hypot(*b)
        if la < 1e-6 or lb < 1e-6:
            continue
        ua, ub = a / la, b / lb
        turn = np.arctan2(ua[0] * ub[1] - ua[1] * ub[0], ua @ ub)
        t = abs(turn)
        if t < np.radians(0.5):
            pts.append(v[i])
            continue
        room = min(la * (1.0 if i == 1 else 0.5), lb * (1.0 if i == len(v) - 2 else 0.5))
        r = min(radius, room / np.tan(t / 2))
        T = r * np.tan(t / 2)
        p0 = v[i] - ua * T
        centre = p0 + np.sign(turn) * r * np.array([-ua[1], ua[0]])
        a0 = np.arctan2(*(p0 - centre)[::-1])
        m = max(2, int(np.ceil(r * t / step)) + 1)
        pts.append(p0)
        s0 = length()
        pts += [centre + r * np.array([np.cos(q), np.sin(q)]) for q in (a0 + turn * np.linspace(0, 1, m))[1:]]
        curves.append({"from": s0, "to": length(), "radius_m": float(r), "angle_deg": float(np.degrees(t)), "hairpin": False})
    pts.append(v[-1])
    return np.array(pts), curves


def to_line(net: Network, states: list, start=None, end=None, came: float | None = None, step: float = 10.0) -> Line:
    """The centre line of a traced route. start, end: the exact points its ends are drawn to."""
    g, H, nx = net.g, net.H, net.g.shape[1]
    xy = lambda k: np.array([g.x[(k // H) % nx], g.y[(k // H) // nx]])      # noqa: E731
    parts, cur = [], [xy(states[0])]
    for a, b in zip(states[:-1], states[1:]):
        if (b % H) == ((a % H) + H // 2) % H:                 # only a hairpin turns right round
            u = np.array(MOVES[a % H][::-1], dtype=float)
            parts.append((np.array(cur), u / np.hypot(*u)))
            cur = [xy(b) - g.cell * np.array(MOVES[b % H][::-1], dtype=float), xy(b)]
        else:
            cur.append(xy(b))
    parts.append((np.array(cur), None))
    if start is not None:
        parts[0][0][0] = start
    if end is not None:
        parts[-1][0][-1] = end
    all_pts, curves, total = [], [], 0.0
    for i, (p, u) in enumerate(parts):
        d_in = -parts[i - 1][1] if i else None
        v = _pull(g, p, d_in, u, came if i == 0 else None)[0] if len(p) > 1 else p
        q, cv = _curved(v, g.lim.radius_m) if len(v) > 1 else (v, [])
        for c in cv:
            curves.append({**c, "from": c["from"] + total, "to": c["to"] + total})
        if all_pts:
            q = q[1:] if np.allclose(q[0], all_pts[-1][-1]) else q
        if len(q):
            joined = np.vstack([all_pts[-1][-1:], q]) if all_pts else q
            total += float(np.hypot(*np.diff(joined, axis=0).T).sum())
            all_pts.append(q)
        if u is not None:
            after = parts[i + 1][0][0]
            fine = _arc(p[-1], after, u, max(12, int(np.pi * np.hypot(*(after - p[-1])) / 2 / 5)))
            n0 = total
            total += float(np.hypot(*np.diff(fine, axis=0).T).sum())
            curves.append({"from": n0, "to": total, "radius_m": float(np.hypot(*(after - p[-1])) / 2), "angle_deg": 180.0, "hairpin": True})
            all_pts.append(fine[1:])
    P = np.vstack(all_pts)
    keep = np.concatenate([[True], np.hypot(*np.diff(P, axis=0).T) > 1e-6])
    P = P[keep]
    s = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(P, axis=0).T))])
    n = max(2, int(np.ceil(s[-1] / step)) + 1)                 # even stations, and every point of the curves kept in between
    even = np.linspace(0, s[-1], n)
    return Line(np.interp(even, s, P[:, 0]), np.interp(even, s, P[:, 1]), even, curves)


@dataclass
class Route:
    name: str                       # the turbine it serves
    line: Line | None
    joins: str = ""                 # where it leaves from
    why: str = ""                   # when there is none
    effort: float = float("nan")
    turn_deg: float | None = None   # what a truck turns through to take it, where it leaves a road already placed


def routes(ground: Ground, targets: list, names: list, start: tuple | None = None, start_name: str = "the entrance", net: Network | None = None, log=lambda m: None) -> tuple:
    """(roads to the targets, the search). start: where the road comes in; without one the existing roads, and without
    those the first target."""
    g = ground
    net = net or Network(g)
    left = list(range(len(targets)))
    placed: list = []                                             # (x, y, name) of every road placed
    done: list = [None] * len(targets)
    leave: list = []                                              # where roads can leave from: [states, the effort their surroundings are known to]
    if start is not None:
        leave.append([net.states([int(g.cell_of(*start))]), -1.0])
        placed.append((np.array([start[0]]), np.array([start[1]]), start_name))
    if g.road.any():
        leave.append([net.states(np.flatnonzero((g.road & ~g.shut).ravel())), -1.0])
    elif start is None:
        leave.append([net.states([int(g.cell_of(*targets[0]))]), -1.0])
        placed.append((np.array([targets[0][0]]), np.array([targets[0][1]]), names[0]))
        done[0] = Route(names[0], None, why="", joins="the roads start here")
        left.remove(0)
    cells = {i: int(g.cell_of(*targets[i])) for i in left}
    turned = False                                                # side roads may no longer be reached without turning round

    def look(far: float) -> None:
        """Bring the effort up to date as far as this from every road placed. A metre of road counts for one at least, so what lies further
        than that from every target left leads to none of them."""
        new = [w for w in leave if w[1] < far]
        if new:
            a = np.concatenate([w[0] for w in new])
            net.spread(a[_apart(g, a // net.H, [cells[i] for i in left]) <= far], far)
            for w in new:
                w[1] = far

    def nearest() -> tuple:
        """(the target cheapest to reach, its effort). The surroundings of the roads are searched no further than that: what lies beyond the
        nearest target changes neither which one it is nor the way to it."""
        far = 1.5 * (min(float(_apart(g, w[0] // net.H, [cells[i] for i in left]).min()) for w in leave if len(w[0])) + 4.0 * g.cell)
        while True:
            effort = {i: net.reach(cells[i])[0] for i in left}
            i = min(left, key=lambda q: effort[q])
            looked = min(w[1] for w in leave)
            if effort[i] <= looked or looked == np.inf:
                return i, effort[i]
            if np.isfinite(effort[i]):
                look(effort[i])
            else:
                far = max(far, 2.0 * looked)
                look(far if far < 10.0 * g.cell * max(g.shape) else np.inf)
    while left:
        i, effort = nearest()
        if not np.isfinite(effort) and not turned and len(placed) > 1:
            turned = True
            leave.append([net.states(np.concatenate([g.cell_of(px, py) for px, py, _ in placed])), -1.0])
            continue
        if not np.isfinite(effort):
            for q in left:
                done[q] = Route(names[q], None, why="no route")
            break
        states = net.trace(net.reach(cells[i])[1])
        c0 = states[0] // net.H
        p0 = np.array([g.x[c0 % g.shape[1]], g.y[c0 // g.shape[1]]])
        joins, best, came = "the existing road", np.inf, None
        for px, py, nm in placed:                                 # the exact point of a road already drawn
            d = np.hypot(px - p0[0], py - p0[1])
            k = int(np.argmin(d))
            if d[k] < min(best, 1.5 * g.cell):
                best, joins, at = float(d[k]), nm, np.array([px[k], py[k]])
                came = None if len(px) < 2 else np.arctan2(py[max(k, 1)] - py[max(k, 1) - 1], px[max(k, 1)] - px[max(k, 1) - 1])
        if best < np.inf:
            p0 = at
        if len(states) < 2:                                       # it stands on a road already
            line = Line(np.array([p0[0], targets[i][0]]), np.array([p0[1], targets[i][1]]), np.array([0.0, max(1e-3, float(np.hypot(*(p0 - np.array(targets[i])))))]))
        else:
            line = to_line(net, states, start=p0, end=np.array(targets[i], dtype=float), came=came)
        side = joins not in ("the existing road", start_name)
        done[i] = Route(names[i], line, joins=f"the road to {joins}" if side else joins, effort=effort)
        if side and came is not None:
            k = min(len(line.x) - 1, 3)
            goes = np.arctan2(line.y[k] - line.y[0], line.x[k] - line.x[0])
            done[i].turn_deg = float(np.degrees(abs((goes - came + np.pi) % (2 * np.pi) - np.pi)))
        placed.append((line.x, line.y, names[i]))
        left.remove(i)
        log(f"Road to {names[i]}: {line.length:,.0f} m.")
        leave.append([net.states(g.cell_of(line.x, line.y), None if turned else np.arctan2(np.gradient(line.y), np.gradient(line.x))), -1.0])
    return done, net


def _apart(g: Ground, cells: np.ndarray, others: list) -> np.ndarray:
    """Straight metres from each of these cells to the nearest of the others."""
    nx, b = g.shape[1], np.asarray(others)
    one, back = np.unique(cells, return_inverse=True)
    return g.cell * np.hypot((one // nx)[:, None] - (b // nx)[None, :], (one % nx)[:, None] - (b % nx)[None, :]).min(axis=1)[back]


def why_not(grid, points: list, lim: Limits, start: tuple | None, targets: list, **kw) -> list:
    """What closes the way to each target: every limit is loosened alone, and those that open a way are named.
    start: None to leave from the existing roads."""
    from dataclasses import replace  # noqa: PLC0415
    known: dict = {}

    def opens(target, **change) -> bool:
        key = tuple(sorted((a, str(b)) for a, b in change.items()))
        if key not in known:
            k = dict(kw)
            if "closed" in change:
                k["closed"] = None
            g = Ground(grid, points, replace(lim, **{a: b for a, b in change.items() if a != "closed"}), **k)
            net = Network(g)
            net.grow([int(g.cell_of(*start))] if start is not None else np.flatnonzero((g.road & ~g.shut).ravel()))
            known[key] = (g, net.dist.reshape(-1, net.H).min(axis=1))
        g, dist = known[key]
        return bool(np.isfinite(dist[int(g.cell_of(*target))]))

    def steeper(target, factors, last: float) -> str | None:
        for f in factors:
            if opens(target, grade_pct=f * lim.grade_pct):
                lo, hi = last, f
                for _ in range(3):
                    mid = (lo + hi) / 2
                    lo, hi = (lo, mid) if opens(target, grade_pct=mid * lim.grade_pct) else (mid, hi)
                return f"the ground is too steep for {lim.grade_pct:g} %: a way opens at about {hi * lim.grade_pct:.1f} %"
            last = f
        return None

    def reason(target) -> str:
        out = [steeper(target, (1.25, 1.5), 1.0)]
        if kw.get("closed") is not None and opens(target, closed=None):
            out.append("the areas kept clear close every way")
        if opens(target, cross_pct=300.0):
            out.append(f"every way crosses a hillside steeper than {lim.cross_pct:g} %")
        if opens(target, radius_m=max(10.0, lim.radius_m / 3)):
            out.append(f"no way has room for curves of {lim.radius_m:.0f} m")
        out = [o for o in out if o] or [steeper(target, (2.0, 3.0), 1.5)]
        return "; or ".join(o for o in out if o) or "no single limit explains it: gradient, side slope, curves or areas kept clear close it together"
    return [reason(t) for t in targets]


def give_levels(ground: Ground, done: list, *, cut_weight: float = 0.5) -> None:
    """Level lines of every road placed, each tied to the level of the road it leaves."""
    lim = ground.lim
    placed = {}
    for r in sorted([r for r in done if r.line is not None], key=lambda r: r.effort):
        ln = r.line
        ln.ground = np.asarray(ground.grid.sample(ln.x, ln.y), dtype=float)
        at = None
        if r.joins.startswith("the road to ") and (p := placed.get(r.joins[len("the road to "):])) is not None:
            k = int(np.argmin(np.hypot(p.x - ln.x[0], p.y - ln.y[0])))
            at = float(p.level[k])
        ln.level = profile.grade_line(ln.s, ln.ground, lim.grade_pct / 100.0, width=lim.width_m, side_cut=lim.side_cut, side_fill=lim.side_fill,
                                      vertical_radius_m=lim.vertical_radius_m, start=at, cut_weight=cut_weight)
        placed[r.name] = ln


def classes(lines: list, edges=(4.0, 8.0, 10.0, 12.0)) -> list:
    """[(from %, to % or None, metres)] of road by the gradient of its level line."""
    g = np.concatenate([np.abs(profile.gradients(ln.s, ln.level)) for ln in lines]) if lines else np.zeros(0)
    d = np.concatenate([np.diff(ln.s) for ln in lines]) if lines else np.zeros(0)
    e = [0.0, *edges, np.inf]
    q = np.digitize(np.round(g, 6), e[1:-1], right=True)
    return [(a, None if b == np.inf else b, float(d[q == i].sum())) for i, (a, b) in enumerate(zip(e[:-1], e[1:]))]
