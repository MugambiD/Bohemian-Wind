"""Cut and fill of a road along its line, and of a level pad for a crane and a turbine.

Road section at a station: a formation B wide at the level h, on ground that slopes t across it. With d the ground above the
formation at the centre line (cut positive), the ground stands e(u) = d + t u above it at a distance u from the centre.
  between the edges   cut = area where e > 0, fill = area where e < 0
  beyond an edge      where e there is e1 > 0, a cut slope of n to 1 meets the ground after x = e1 / (1/n - t), and adds e1 x / 2;
                      where e1 < 0, a fill slope of m to 1 meets it after x = -e1 / (1/m + t), and adds -e1 x / 2
Volumes between stations: mean of the end areas, or the prismoidal rule (A1 + 4 Am + A2) / 6 x length, which is exact for
wedges, pyramids and cones.

Pad: a rectangle for the crane beside a circle for the turbine, level at H. The dug ground is what stands above H + r / n, the
fill what lies below H - r / m, with r the distance from the pad's edge, summed over a fine grid. The best level gives as
much usable soil as the fill needs; the best direction, out of several, moves the least.

Soil: a cubic metre in the ground is 1 + swell cubic metres on a truck and 1 - shrink cubic metres in a compacted fill.
Topsoil is stripped first, kept apart and never used as fill.

What public terrain can say: error_band() repeats the sum on ground with a random error added, as large and as long as the
one published for the public heights. The spread is the least one can expect; what is smaller than a cell is not in it.

[COMPLIANCE] Quantities for comparing options, on public terrain. No survey, soil investigation, drainage or stability check.
"""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from . import CivilError, profile

SRTM_SD_M = 3.0              # one deviation of the random height error: 5 m at 90 % (Rodriguez and others, 2006)
SRTM_LENGTH_M = 60.0         # it holds together over 45 to 90 m (the same source)
MOST_SIDE_M = 40.0           # a side slope that has not met the ground after this is cut off and reported


@dataclass
class Soil:
    """Provisional values for common earth; a soil investigation replaces them."""
    swell: float = 0.25
    shrink: float = 0.10
    topsoil_m: float = 0.20
    side_cut: float = 1.0
    side_fill: float = 1.5


# ---------- roads ----------

def section(depth, cross, width: float, side_cut: float, side_fill: float) -> dict:
    """Areas of cut and fill (m2), the width the works take (m) and where a side slope never meets the ground.
    depth: ground above the formation at the centre line, m (cut positive). cross: slope of the ground across, as a ratio."""
    d, t = np.broadcast_arrays(np.asarray(depth, dtype=float), np.asarray(cross, dtype=float))
    b = width / 2.0
    left, right = d - t * b, d + t * b                                     # ground above the formation at its two edges
    pos, neg = np.maximum(left, 0) + np.maximum(right, 0), np.maximum(-left, 0) + np.maximum(-right, 0)
    mixed = left * right < 0
    with np.errstate(divide="ignore", invalid="ignore"):
        share = np.where(mixed, np.maximum(left, right) / np.abs(right - left), 0.0)     # part of the width in cut
    cut = np.where(mixed, pos * share * width / 2, pos * width / 2)
    fill = np.where(mixed, neg * (1 - share) * width / 2, neg * width / 2)
    span, lost = np.full(d.shape, float(width)), np.zeros(d.shape, bool)
    for e, s in ((right, t), (left, -t)):                                  # s: rise of the ground away from the road
        with np.errstate(divide="ignore", invalid="ignore"):
            up = np.where(1.0 / side_cut - s > 1e-9, e / (1.0 / side_cut - s), np.inf) if side_cut > 0 else np.zeros(d.shape)
            down = np.where(1.0 / side_fill + s > 1e-9, -e / (1.0 / side_fill + s), np.inf)
        x = np.where(e > 0, up, np.where(e < 0, down, 0.0))
        far = x > MOST_SIDE_M
        lost |= far
        x = np.where(far, MOST_SIDE_M, x)
        area = np.abs(e) * x / 2
        cut += np.where(e > 0, area, 0.0)
        fill += np.where(e < 0, area, 0.0)
        span += x
    return {"cut": cut, "fill": fill, "span": span, "open": lost}


def between(a0, a1, length, middle=None) -> np.ndarray:
    """Volumes between stations: the mean of the end areas, or with the area half way the prismoidal rule."""
    a0, a1, length = (np.asarray(v, dtype=float) for v in (a0, a1, length))
    return length * (a0 + a1) / 2 if middle is None else length * (a0 + 4 * np.asarray(middle, dtype=float) + a1) / 6


def along(s, ground, level, cross, width: float, soil: Soil) -> dict:
    """Cut, fill and stripped topsoil of a road, stretch by stretch, by the prismoidal rule. The mean-area sums are kept beside."""
    s, d, t = np.asarray(s, dtype=float), np.asarray(ground, dtype=float) - np.asarray(level, dtype=float), np.asarray(cross, dtype=float)
    d = d - soil.topsoil_m                                                 # what is left once the topsoil is off
    a = section(d, t, width, soil.side_cut, soil.side_fill)
    m = section((d[1:] + d[:-1]) / 2, (t[1:] + t[:-1]) / 2, width, soil.side_cut, soil.side_fill)
    ds = np.diff(s)
    cut, fill = between(a["cut"][:-1], a["cut"][1:], ds, m["cut"]), between(a["fill"][:-1], a["fill"][1:], ds, m["fill"])
    strip = between(a["span"][:-1], a["span"][1:], ds) * soil.topsoil_m
    return {"cut": cut, "fill": fill, "strip": strip, "area_m2": float((between(a["span"][:-1], a["span"][1:], ds)).sum()), "open_m": float(ds[a["open"][:-1] | a["open"][1:]].sum()),
            "end_area_cut": float(between(a["cut"][:-1], a["cut"][1:], ds).sum()), "end_area_fill": float(between(a["fill"][:-1], a["fill"][1:], ds).sum())}


def haul(cut: float, fill: float, soil: Soil) -> dict:
    """What a cut and a fill mean in trucks: cut in the ground, fill as compacted. spare: soil left over in the ground's own
    volume (negative: it must be brought in)."""
    spare = cut - fill / (1.0 - soil.shrink)
    return {"cut": float(cut), "fill": float(fill), "needed_for_fill": float(fill / (1.0 - soil.shrink)), "spare": float(spare), "loose_spare": float(spare * (1.0 + soil.swell))}


def cross_slope(grid, x, y, values=None, base_m: float | None = None) -> np.ndarray:
    """Slope of the ground across a line (a ratio, rising to its left positive), read over base_m."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    dx, dy = np.gradient(x), np.gradient(y)
    n = np.maximum(np.hypot(dx, dy), 1e-9)
    h = (base_m or grid.res) / 2.0
    lx, ly = -dy / n * h, dx / n * h
    return (grid.sample(x + lx, y + ly, values) - grid.sample(x - lx, y - ly, values)) / (2 * h)


def balanced_line(s, ground, cross, max_grade: float, width: float, soil: Soil, *, vertical_radius_m: float = 450.0, start: float | None = None,
                  end: float | None = None, tries: int = 7) -> tuple:
    """(level line, what cut cost against fill) whose usable cut comes nearest to the fill it needs, within the gradient limit."""
    lo, hi, best = 0.05, 0.95, None
    for _ in range(tries):
        w = (lo + hi) / 2
        h = profile.grade_line(s, np.asarray(ground, dtype=float) - soil.topsoil_m, max_grade, width=width, side_cut=soil.side_cut, side_fill=soil.side_fill,
                               vertical_radius_m=vertical_radius_m, start=start, end=end, cut_weight=w)
        v = along(s, ground, h, cross, width, soil)
        spare = haul(v["cut"].sum(), v["fill"].sum(), soil)["spare"]
        if best is None or abs(spare) < best[0]:
            best = (abs(spare), h, w)
        lo, hi = (w, hi) if spare > 0 else (lo, w)                          # too much cut: make cutting dearer, the line rises
    return best[1], best[2]


# ---------- pads ----------

@dataclass
class Pad:
    """A crane hardstand beside a turbine platform. The turbine stands at the origin; the crane's rectangle starts at the edge
    of the platform and runs along the direction given."""
    length_m: float = 68.0
    width_m: float = 25.0
    platform_m: float = 30.0         # diameter of the level circle round the turbine

    def distance(self, x, y, turn: float) -> np.ndarray:
        """Metres from the pad's edge, 0 inside it. turn: direction of the crane's rectangle, radians from east."""
        c, s = np.cos(turn), np.sin(turn)
        u, v = np.asarray(x) * c + np.asarray(y) * s, -np.asarray(x) * s + np.asarray(y) * c
        a = 0.35 * self.platform_m                                          # the rectangle reaches into the circle: one level surface
        du = np.maximum(np.maximum(a - u, u - (a + self.length_m)), 0.0)
        dv = np.maximum(np.abs(v) - self.width_m / 2, 0.0)
        box = np.hypot(du, dv) if self.length_m > 0 and self.width_m > 0 else np.full(np.shape(u), np.inf)
        ring = np.maximum(np.hypot(u, v) - self.platform_m / 2, 0.0) if self.platform_m > 0 else np.full(np.shape(u), np.inf)
        return np.minimum(box, ring)

    @property
    def reach(self) -> float:
        return max(self.platform_m / 2, float(np.hypot(0.35 * self.platform_m + self.length_m, self.width_m / 2)))

    def outline(self, x: float, y: float, turn: float) -> np.ndarray:
        a, w = 0.35 * self.platform_m, self.width_m / 2
        c, s = np.cos(turn), np.sin(turn)
        p = np.array([[a, -w], [a + self.length_m, -w], [a + self.length_m, w], [a, w]])
        return np.column_stack([x + p[:, 0] * c - p[:, 1] * s, y + p[:, 0] * s + p[:, 1] * c])


NEAR_M = 12.0                # side slopes are looked for this close to the pad first, and in the whole window where they run on further


@lru_cache(maxsize=96)
def _shape(length: float, width: float, platform: float, turn: float, cell: float, half: float) -> dict:
    """What does not change from one ground to the next: the distance of every cell from the pad's edge, the part of the window close to
    the pad, and for each cell the neighbour next nearer to it. A pad is laid on hundreds of grounds and levels; its shape is one."""
    ax = np.arange(-half + cell / 2, half, cell)
    X, Y = np.meshgrid(ax, ax)
    r = Pad(length, width, platform).distance(X, Y, turn)
    if not (r <= 0).any():
        raise CivilError("The pad has no area.")
    rows, cols = (np.flatnonzero((r <= NEAR_M).any(axis=k)) for k in (1, 0))
    parts = []
    for cut in ((slice(rows[0], rows[-1] + 1), slice(cols[0], cols[-1] + 1)), (slice(None), slice(None))):
        q = r[cut]
        wide = np.pad(q, 1, constant_values=np.inf)
        beside = np.stack([wide[2:, 1:-1], wide[:-2, 1:-1], wide[1:-1, 2:], wide[1:-1, :-2]]).reshape(4, -1)
        step = np.array([q.shape[1], -q.shape[1], 1, -1])
        k = beside.argmin(axis=0)
        nearer = np.arange(q.size) + np.where(beside[k, np.arange(q.size)] < q.ravel(), step[k], 0)
        edge = np.zeros(q.shape, bool)
        edge[[0, -1], :] = edge[:, [0, -1]] = True
        parts.append({"cut": cut, "r": q, "inside": q <= 0, "nearer": nearer, "edge": edge})
    return {"near": parts[0], "all": parts[1]}


def _joined(m: np.ndarray, part: dict) -> np.ndarray:
    """The cells of m that are joined to the pad: a rise further off that stands above the cut slope again is not dug. Where every cell has
    its next nearer neighbour in m or on the pad, all of them are, and nothing has to be counted."""
    with_pad = m | part["inside"]
    flat = m.ravel()
    if with_pad.ravel()[part["nearer"][flat]].all() and not (flat & (part["nearer"] == np.arange(flat.size)) & ~part["inside"].ravel()).any():
        return m
    from scipy.ndimage import label  # noqa: PLC0415
    lab, n = label(with_pad)
    return m & (lab == lab[part["inside"]][0]) if n > 1 else m


class _Laid:
    """A pad laid on a ground: what is dug and filled at any level, with side slopes that run out to the ground."""

    def __init__(self, z: np.ndarray, shape: dict, cell: float, soil: Soil):
        self.shape, self.cell2 = shape, cell * cell
        self.grounds = {}
        self.z, self.up, self.down = z, 1.0 / max(soil.side_cut, 1e-6), 1.0 / soil.side_fill

    def _lines(self, which: str) -> tuple:
        if which not in self.grounds:
            part = self.shape[which]
            z = self.z[part["cut"]]
            self.grounds[which] = (z - part["r"] * self.up, z + part["r"] * self.down)          # dug where the first stands above the level, filled where the second lies below it
        return self.grounds[which]

    def at(self, level: float) -> tuple:
        """(cut, fill, area touched, cut off at the window)."""
        for which in ("near", "all"):
            part, (over, under) = self.shape[which], self._lines(which)
            dug, filled = _joined(over > level, part), _joined(under < level, part)
            used = dug | filled | part["inside"]
            ends = bool((used & part["edge"]).any())
            if not ends:
                break
        return float((over[dug] - level).sum() * self.cell2), float((level - under[filled]).sum() * self.cell2), float(used.sum() * self.cell2), ends


def pad_works(ground, pad: Pad, soil: Soil, *, turns=None, cell: float = 1.0, level: float | None = None, margin_m: float = 40.0) -> dict:
    """The level and the direction of a pad that move the least soil with cut and fill in balance.
    ground: a function (x, y) -> height, with the turbine at (0, 0). turns: directions to try, radians (default: 24 all round).
    level: hold this level instead of balancing."""
    half = pad.reach + margin_m
    ax = np.arange(-half + cell / 2, half, cell)
    X, Y = np.meshgrid(ax, ax)
    z = np.asarray(ground(X, Y), dtype=float) - soil.topsoil_m
    turns = np.arange(24) * np.pi / 12 if turns is None else np.atleast_1d(turns)
    rows = []
    for turn in turns:
        shape = _shape(pad.length_m, pad.width_m, pad.platform_m, float(turn), float(cell), float(half))
        laid = _Laid(z, shape, cell, soil)
        if level is None:
            under = z[shape["all"]["inside"]]
            lo, hi = float(under.min()), float(under.max())
            for _ in range(24):
                mid = (lo + hi) / 2
                c, f, _, _ = laid.at(mid)
                lo, hi = (mid, hi) if c > f / (1.0 - soil.shrink) else (lo, mid)
                if hi - lo < 0.005:
                    break
            H = (lo + hi) / 2
        else:
            H = float(level)
        c, f, area, edge = laid.at(H)
        rows.append({"turn": float(turn), "level": H, "cut": c, "fill": f, "area_m2": area, "strip": area * soil.topsoil_m, "cut_off": edge})
    best = min(rows, key=lambda q: q["cut"] + q["fill"])
    return {**best, "worst": max(q["cut"] + q["fill"] for q in rows), "all": rows}


# ---------- what the terrain's error does ----------

def random_error(shape: tuple, cell: float, rng, sd: float = SRTM_SD_M, length: float = SRTM_LENGTH_M) -> np.ndarray:
    """A random height error with this deviation whose correlation falls to 1/e over this length."""
    from scipy.ndimage import gaussian_filter  # noqa: PLC0415
    # white noise smoothed by a Gaussian of deviation g has the correlation exp(-r^2 / 4 g^2): 1/e at r = 2 g
    e = gaussian_filter(rng.standard_normal(shape), length / 2.0 / cell, mode="wrap")
    return sd * e / max(float(e.std()), 1e-12)


def band(values) -> dict:
    """The middle and the 10 to 90 % band of a set of redraws."""
    v = np.asarray(values, dtype=float)
    return {"n": int(v.size), "p10": float(np.quantile(v, 0.1)), "p50": float(np.quantile(v, 0.5)), "p90": float(np.quantile(v, 0.9)), "mean": float(v.mean())}
