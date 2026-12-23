"""Ground and hills between a turbine and a home by CNOSSOS-EU, the common European method for noise maps.

The method knows two states of the air. In the homogeneous one sound goes straight. In the favourable one, downwind or on
a clear night, it is bent down and follows arcs of a radius of 8 times the distance, at least 1,000 m. For each state the
loss over the ground, or over the hills that cut the way, is worked out in eight bands. The level over the long run is the
energy mean of the two, by the share of the time the air is favourable.

  ground   the terrain under the path is replaced by the straight line that fits it best; heights are taken square to it. The
           loss follows from these heights, the distance and the ground factor (0 hard, 1 soft)
  hills    a rubber band over the terrain, straight or bent as the air has it. The ground on the turbine's side of the first
           edge and on the home's side of the last each keep a loss of their own
  edges just below the line of sight count in the bands where the method's own test (after Rayleigh) says so

Source: Commission Directive (EU) 2015/996 of 19 May 2015, annex, section 2.5, with ISO/TR 17534-4:2020 for how it is to be
read. Left out: sound round the side of a hill or a building, reflections, and the sources of the method (roads, railways,
aircraft).

[COMPLIANCE] The method was made for noise maps of roads, railways and industry. No document that asks for it for wind
turbines is known to this program. A screening, like every other result here.
"""
from __future__ import annotations

import numpy as np

C = 340.0
BANDS = np.array([63.0, 125, 250, 500, 1000, 2000, 4000, 8000])
LAMBDA = C / BANDS
MOST = 25.0                                        # dB over edges, at most


def ground(dp, zs, zr, g_path, g_w, g_m, favourable: bool) -> np.ndarray:
    """Loss over ground without edges, dB, [..., band]. zs, zr: heights above the mean plane; dp: distance along it.
    g_path: mean ground factor under the path; g_w and g_m: the factors the method uses for the wave and for the limit."""
    dp, zs, zr, g_path, g_w, g_m = (np.asarray(v, dtype=float)[..., None] for v in np.broadcast_arrays(dp, zs, zr, g_path, g_w, g_m))
    dp, both = np.maximum(dp, 0.1), np.maximum(zs + zr, 1e-6)
    low = -3.0 * (1.0 - g_m)
    if favourable:
        up = 6e-3 * dp / both
        zs, zr = zs + 2e-4 * (zs / both) ** 2 * dp ** 2 / 2.0 + up, zr + 2e-4 * (zr / both) ** 2 * dp ** 2 / 2.0 + up
        low = low * np.where(dp <= 30.0 * both, 1.0, 1.0 + 2.0 * (1.0 - 30.0 * both / dp))
    k, f = 2.0 * np.pi * BANDS / C, BANDS
    g = np.maximum(g_w, 1e-9)
    w = 0.0185 * f ** 2.5 * g ** 2.6 / (f ** 1.5 * g ** 2.6 + 1.3e3 * f ** 0.75 * g ** 1.3 + 1.16e6)
    cf = dp * (1.0 + 3.0 * w * dp * np.exp(-np.sqrt(w * dp))) / (1.0 + w * dp)
    q = lambda z: z ** 2 - np.sqrt(2.0 * cf / k) * z + cf / k      # noqa: E731
    a = np.maximum(-10.0 * np.log10(np.maximum(4.0 * k ** 2 / dp ** 2 * q(zs) * q(zr), 1e-30)), low)
    return np.where(g_path > 0, a, low if favourable else -3.0)


def _diffraction(delta, e=0.0) -> np.ndarray:
    """Loss over edges for a path longer by delta, dB, [..., band]; e: from the first edge to the last."""
    delta, e = np.asarray(delta, dtype=float)[..., None], np.asarray(e, dtype=float)[..., None]
    r = (5.0 * LAMBDA / np.maximum(e, 1e-6)) ** 2
    x = 40.0 / LAMBDA * np.where(e > 0.3, (1.0 + r) / (1.0 / 3.0 + r), 1.0) * delta
    return np.where(x >= -2.0, 10.0 * np.log10(np.maximum(3.0 + x, 1.0)), 0.0)


def _plane(s, h, use) -> tuple:
    """(a, b) of the line a s + b that fits the points in use best."""
    n = np.maximum(use.sum(axis=-1), 1)
    ms, mh = (s * use).sum(axis=-1) / n, (h * use).sum(axis=-1) / n
    ds = (s - ms[..., None]) * use
    a = (ds * h).sum(axis=-1) / np.maximum((ds * ds).sum(axis=-1), 1e-9)
    return a, mh - a * ms


def _foot(s, z, a, b) -> tuple:
    """(height above the plane, not below 0; where its foot stands along the plane; the mirror image in the plane)."""
    n = np.sqrt(1.0 + a * a)
    h = np.maximum((z - a * s - b) / n, 0.0)
    return h, (s + a * (z - b)) / n, s + 2.0 * h * a / n, z - 2.0 * h / n


def _mean(v, use, else_):
    n = use.sum(axis=-1)
    return np.where(n > 0, (v * use).sum(axis=-1) / np.maximum(n, 1), else_)


def attenuation(t, heights, dp, zs, zr, g, g_source, favourable: bool) -> np.ndarray:
    """Loss over ground and hills, dB, [path, band], negative where the ground makes it louder. t: the points of the
    profile as shares of the way; heights[path, point] and zs, zr above sea level; dp: the way on the map; g[path, point]:
    ground factors; g_source: the one at the turbine."""
    h = np.asarray(heights, dtype=float)
    n, m = h.shape
    dp, zs, zr, g_source = (np.broadcast_to(np.asarray(v, dtype=float), (n,)) for v in (dp, zs, zr, g_source))
    g = np.broadcast_to(np.asarray(g, dtype=float), h.shape)
    s = np.asarray(t, dtype=float)[None, :] * dp[:, None]
    d = np.hypot(dp, zr - zs)
    gamma = np.maximum(1000.0, 8.0 * d)
    length = (lambda c: 2.0 * gamma * np.arcsin(np.minimum(c / (2.0 * gamma), 1.0))) if favourable else (lambda c: c)
    bulge = s * (dp[:, None] - s) / (2.0 * gamma[:, None]) if favourable else 0.0     # how far the bent way runs above the straight one
    line = zs[:, None] + (zr - zs)[:, None] * np.asarray(t)[None, :]
    lower = h - bulge                                                                 # with the terrain lowered by it, the way is straight again
    every = np.ones(h.shape, bool)

    # no edge at all
    a, b = _plane(s, h, every)
    ys, xs, _, _ = _foot(np.zeros(n), zs, a, b)
    yr, xr, _, _ = _foot(dp, zr, a, b)
    along = np.maximum(xr - xs, 0.1)
    gp = _mean(g, every, g_source)
    near = 30.0 * np.maximum(ys + yr, 1e-6)
    gq = np.where(along > near, gp, gp * along / near + g_source * (1.0 - along / near))
    out = ground(along, ys, yr, gp, gp if favourable else gq, gq, favourable)

    # the band over the hills: first and last edge, and the way between them
    blocked = (lower > line + 1e-9).any(axis=1)
    first, last = np.zeros(n, int), np.zeros(n, int)
    between = np.zeros(n)                                                             # along the arcs or straight lines
    live, x, z, zt = np.flatnonzero(blocked), np.zeros(n), zs.copy(), zs.copy()
    started = np.zeros(n, bool)
    for _ in range(m):
        if not len(live):
            break
        ahead = s[live] - x[live, None]
        with np.errstate(divide="ignore", invalid="ignore"):
            slope = np.where(ahead > 1e-9, (lower[live] - z[live, None]) / ahead, -np.inf)
        k = slope.argmax(axis=1)
        go = slope[np.arange(len(live)), k] > (zr[live] - z[live]) / np.maximum(dp[live] - x[live], 1e-9) + 1e-12
        i, k = live[go], k[go]
        step = np.zeros(n)
        step[i] = np.hypot(s[i, k] - x[i], h[i, k] - zt[i])
        step = length(step)
        between[i[started[i]]] += step[i[started[i]]]
        first[i[~started[i]]] = k[~started[i]]
        last[i], started[i] = k, True
        x[i], z[i], zt[i] = s[i, k], lower[i, k], h[i, k]
        live = i
    # an edge just below the line: the one with the least detour, where nothing blocks
    gap = line - lower
    with np.errstate(divide="ignore", invalid="ignore"):
        detour = np.where((s > 1e-6) & (dp[:, None] - s > 1e-6), gap ** 2 * (1.0 / s + 1.0 / (dp[:, None] - s)), np.inf)
    just = detour.argmin(axis=1)
    first, last = np.where(blocked, first, just), np.where(blocked, last, just)

    r = np.arange(n)
    s1, z1, s2, z2 = s[r, first], h[r, first], s[r, last], h[r, last]
    left, right = s <= s1[:, None], s >= s2[:, None]
    a1, b1 = _plane(s, h, left)
    a2, b2 = _plane(s, h, right)
    ys, xs, sx, sz = _foot(np.zeros(n), zs, a1, b1)
    yo, xo, _, _ = _foot(s1, z1, a1, b1)
    yq, xq, _, _ = _foot(s2, z2, a2, b2)
    yr, xr, rx, rz = _foot(dp, zr, a2, b2)

    def longer(px, pz, qx, qz):
        """The way over the edges from p to q less the way straight on; below 0 where the edge lies under the line."""
        po, oq, pq = np.hypot(s1 - px, z1 - pz), np.hypot(qx - s2, z2 - qz), np.hypot(qx - px, qz - pz)
        over = length(po) + between + length(oq) - length(pq)
        at = pz + (qz - pz) * (s1 - px) / np.where(qx == px, 1.0, qx - px)               # the line above the (single) edge
        under = z1 < at + ((s1 - px) * (qx - s1) / (2.0 * gamma) if favourable else 0.0)
        if favourable:                                                                # after the directive: by the point where the straight line passes the edge
            pa, aq = np.hypot(s1 - px, at - pz), np.hypot(qx - s1, at - qz)
            below = 2.0 * length(pa) + 2.0 * length(aq) - length(po) - length(oq) - length(pq)
        else:
            below = -over
        return np.where(under & (first == last), below, over)
    delta = longer(np.zeros(n), zs, dp, zr)
    image_s, image_r, images = longer(sx, sz, dp, zr), longer(np.zeros(n), zs, rx, rz), longer(sx, sz, rx, rz)
    g1, g2 = _mean(g, left, g_source), _mean(g, right, g[:, -1])
    d1, d2 = np.maximum(xo - xs, 0.1), np.maximum(xr - xq, 0.1)
    near = 30.0 * np.maximum(ys + yo, 1e-6)
    gq = np.where(d1 > near, g1, g1 * d1 / near + g_source * (1.0 - d1 / near))
    side_s = ground(d1, ys, yo, g1, g1 if favourable else gq, gq, favourable)
    side_r = ground(d2, yq, yr, g2, g2, g2, favourable)
    whole = _diffraction(delta, between)
    part = lambda side, im: -20.0 * np.log10(1.0 + (10.0 ** (-side / 20.0) - 1.0) * 10.0 ** (-(_diffraction(im, between) - whole) / 20.0))      # noqa: E731
    edge = np.minimum(whole, MOST) + part(side_s, image_s) + part(side_r, image_r)
    counts = blocked[:, None] | ((delta[:, None] > -LAMBDA / 20.0) & (delta[:, None] > LAMBDA / 4.0 - images[:, None]))
    return np.where(counts, edge, out)
