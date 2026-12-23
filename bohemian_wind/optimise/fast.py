"""The fast wind-farm model of the layout search: thousands of layouts a minute, ranked as the full model ranks them.

  the wake       one turbine's wake is worked out once with the program's own wake model (whichever is chosen): how much the
                 wind is slowed at every distance behind it and to its side, averaged over a rotor standing there. It is then
                 read from that table. How the slowing changes with wind speed is taken from the same calculation.
  several wakes  are added the way the chosen model adds them (plainly, or as the root of the sum of squares), and a turbine
                 that itself stands in a wake casts a weaker one where the model says so
  the energy     every 2 degrees of wind direction, each turbine's yearly energy from the site's own wind distribution in that
                 sector, read from a table by the wind ratio of its place and by how much the wakes slow it

What it leaves out against the full model: the turbulence that wakes add (wakes then fade a little faster), and the small
change in the shape of the wake with wind speed. So its figures only rank layouts; none is given as a result.

[COMPLIANCE] A search aid, never an energy estimate.
"""
from __future__ import annotations

import warnings
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from ..energy import wakes
from ..energy.turbine import Turbine, generic_model

REF_WS = 8.0                      # the wind speed the wake table is made at (thrust at its plateau, most of the energy near it)
SHAPE_WS = (3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 11.0, 12.0, 13.0, 14.0, 16.0, 18.0, 21.0, 25.0)
FAR_D = 130.0                     # no wake is looked at farther than this many rotor diameters
U_STEP, Q_STEP, Q_MAX = 0.03, 0.03, 4.5      # the table read by the search: root of the distance, distance to the side over the wake's width
DIR_STEP = 2.0                    # degrees, as in the full model
FAN = 22                          # directions looked at to each side of the line between two turbines when one is added (44 degrees)
DELTA = np.linspace(0.0, 0.9, 46)            # how much the wakes slow the wind, as a share: the energy table's second side
RHO = np.arange(0.30, 2.0001, 0.01)          # wind ratio to the mast (density included): the energy table's first side


def _width(x_d):
    """The width, in rotor diameters, the distance to the side is counted in: near the wake's own at every distance."""
    return 0.6 + 0.045 * np.asarray(x_d, dtype=float)


@dataclass(frozen=True)
class WakeTable:
    model: str
    rotor: float
    values: np.ndarray            # [root of the distance, distance to the side]: share by which the wind is slowed at REF_WS
    shape_ws: np.ndarray
    shape: np.ndarray             # the slowing at each wind speed over that at REF_WS
    squares: bool                 # wakes are added as the root of the sum of squares (else plainly)
    basis: str                    # what the slowing is a share of: "effective", "free" or "own" (the wind of the turbine behind)

    def at(self, dx, dy, sin, cos) -> np.ndarray:
        """dx, dy: from the turbine that casts the wake to the one behind, any shape; sin, cos of the directions the wind comes
        from. Returns [..., direction]."""
        dx, dy = np.asarray(dx, dtype=np.float32)[..., None], np.asarray(dy, dtype=np.float32)[..., None]
        down = -(dx * sin + dy * cos) / self.rotor
        ok = down > 0.05
        down = np.where(ok, down, 0.05)
        q = np.abs(dy * sin - dx * cos) / self.rotor / (0.6 + 0.045 * down)
        i = (np.sqrt(down) / U_STEP + 0.5).astype(np.int32)
        j = (q / Q_STEP + 0.5).astype(np.int32)
        ok &= (i < self.values.shape[0]) & (j < self.values.shape[1])
        return np.where(ok, self.values[np.where(ok, i, 0), np.where(ok, j, 0)], 0.0).astype(np.float32)


@lru_cache(maxsize=16)
def wake_table(model: str, turbine: Turbine, rho: float, ti: float) -> WakeTable:
    """One wake of the program's own model, sampled by rotors that take nothing from the wind, and spread over a fine table."""
    from py_wake.site import UniformSite  # noqa: PLC0415
    from py_wake.wind_turbines import WindTurbine, WindTurbines  # noqa: PLC0415
    from py_wake.wind_turbines.power_ct_functions import PowerCtTabular  # noqa: PLC0415
    from scipy.interpolate import RegularGridInterpolator  # noqa: PLC0415
    D = turbine.rotor_m
    probe = WindTurbine("probe", D, turbine.hub_m, PowerCtTabular([0, 50], [0, 0], "w", [0, 0]))
    both = WindTurbines.from_WindTurbine_lst([generic_model(turbine, rho, ti), probe])
    x_d = np.unique(np.r_[0.25, 0.75, np.geomspace(1.5, FAR_D, 20)])
    q = np.r_[np.linspace(0.0, 1.2, 9), np.linspace(1.4, Q_MAX, 10)]
    X, Q = np.meshgrid(x_d, q, indexing="ij")
    Y = Q * _width(X)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wfm = wakes.wake_model(model, UniformSite([1.0], ti=ti), both)

        def slowed(x, y, ws):
            sim = wfm(np.r_[0.0, x] * D, np.r_[0.0, y] * D, type=np.r_[0, np.ones(len(x), int)], wd=[270], ws=ws)
            return 1.0 - np.asarray(sim.WS_eff.values)[1:, 0, :] / np.asarray(ws)[None, :]
        d = np.nan_to_num(slowed(X.ravel(), Y.ravel(), [REF_WS])[:, 0]).reshape(X.shape)
        s = np.nan_to_num(slowed(np.array([4.0, 7.0, 12.0]), np.zeros(3), list(SHAPE_WS)))
    u = np.arange(0.0, np.sqrt(FAR_D), U_STEP)
    qq = np.arange(0.0, Q_MAX, Q_STEP)
    f = RegularGridInterpolator((np.sqrt(x_d), q), np.clip(d, 0.0, 0.95), bounds_error=False, fill_value=None)
    U, QQ = np.meshgrid(np.maximum(u, np.sqrt(x_d[0])), qq, indexing="ij")
    ref = s[:, SHAPE_WS.index(REF_WS)][:, None]
    dm = getattr(wfm, "wake_deficitModel", None)
    key = str(getattr(dm, "WS_key", "WS_ilk"))
    return WakeTable(model, float(D), np.clip(f((U, QQ)), 0.0, 0.95).astype(np.float32), np.array(SHAPE_WS),
                     (s / np.where(ref > 0, ref, 1.0)).mean(axis=0), "Squared" in type(wfm.superpositionModel).__name__,
                     "own" if "jlk" in key else "effective" if "eff" in key else "free")


def energy_table(wt, f, A, k, shape_ws, shape) -> np.ndarray:
    """[sector, wind ratio, slowing]: MWh a year one turbine draws from a sector whose wind is scaled by the ratio and slowed by
    its wakes (the slowing given at REF_WS, less at other wind speeds as the wake table says)."""
    dv = 0.1
    v = np.arange(dv / 2, 32.0, dv)
    speed = v[None, :] * RHO[:, None]                                                         # [ratio, v]
    g = np.interp(speed, shape_ws, shape)
    seen = speed[:, None, :] * (1.0 - DELTA[None, :, None] * g[:, None, :])                    # [ratio, slowing, v]
    fine = np.arange(0.0, 70.0, 0.02)
    p = np.interp(seen, fine, np.asarray(wt.power(fine), dtype=float) / 1e6)
    out = np.empty((len(f), len(RHO), len(DELTA)), dtype=np.float32)
    for s, (fi, ai, ki) in enumerate(zip(f, A, k)):
        pdf = (ki / ai) * (v / ai) ** (ki - 1) * np.exp(-(v / ai) ** ki)
        out[s] = fi * (p @ pdf) * dv * wakes.HOURS
    return out


class Points:
    """Places a turbine may stand, with everything about each that does not depend on the other turbines."""

    def __init__(self, x, y, rho, tables):
        self.x, self.y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        self.rho = np.asarray(rho, dtype=np.float32)                                          # [point, sector], density included
        fr = np.clip((self.rho - RHO[0]) / (RHO[1] - RHO[0]), 0.0, len(RHO) - 1.001)
        i = fr.astype(int)
        w = (fr - i).astype(np.float32)[..., None]                                            # single precision: a large site has tens of thousands of places
        s = np.arange(self.rho.shape[1])[None, :]
        self.curve = (tables[s, i] * (1.0 - w) + tables[s, i + 1] * w).astype(np.float32)      # [point, sector, slowing]
        self.free = self.curve[:, :, 0].sum(axis=1).astype(float)                              # MWh a year with no wake

    def __len__(self):
        return len(self.x)


class FastFarm:
    """The energy of any set of points, and of the sets one move away from it."""

    def __init__(self, points: Points, table: WakeTable, centres):
        n_sec = len(centres)
        width = 360.0 / n_sec
        deg = np.arange(0.0, 360.0, DIR_STEP)
        # each sector is held whole, as in the full model: a direction belongs to the sector it falls in
        self.sec = np.floor(((deg - centres[0] + width / 2.0) % 360.0) / width).astype(int) % n_sec
        self.share = (1.0 / np.bincount(self.sec, minlength=n_sec))[self.sec].astype(np.float32)
        self.sin, self.cos = np.sin(np.radians(deg)).astype(np.float32), np.cos(np.radians(deg)).astype(np.float32)
        self.points, self.table = points, table
        self.d_step = float(DELTA[1] - DELTA[0])
        self.nd = np.arange(len(deg))

    def pairs(self, a, b) -> np.ndarray:
        """[a, b, direction]: how much a turbine at each point a slows the wind at each point b."""
        P = self.points
        a, b = np.asarray(a, int), np.asarray(b, int)
        g = self.table.at(P.x[b][None, :] - P.x[a][:, None], P.y[b][None, :] - P.y[a][:, None], self.sin, self.cos)
        return g * g if self.table.squares else g

    def _weights(self, idx) -> np.ndarray:
        """[turbine, direction]: the wind of the turbine that casts the wake (1 where the model counts by the turbine behind)."""
        if self.table.basis == "own":
            return np.ones((len(idx), len(self.sec)), dtype=np.float32)
        w = self.points.rho[np.asarray(idx, int)][:, self.sec]
        return w * w if self.table.squares else w

    def _delta(self, total, w) -> np.ndarray:
        d = total / w
        return np.sqrt(d) if self.table.squares else d

    def _energy(self, idx, delta) -> np.ndarray:
        """MWh a year of each turbine; delta [turbine, direction]."""
        k = np.clip(delta, 0.0, 0.8999) / self.d_step
        i = k.astype(np.int32)
        w = k - i
        c, t = self.points.curve, np.asarray(idx, int)[:, None]
        return ((c[t, self.sec, i] * (1.0 - w) + c[t, self.sec, i + 1] * w) * self.share).sum(axis=1)

    def energy(self, idx, G=None) -> np.ndarray:
        """MWh a year of each turbine of the set, wakes taken off."""
        idx = np.asarray(idx, int)
        if len(idx) < 2:
            return self.points.free[idx].copy()
        G = self.pairs(idx, idx) if G is None else G
        w = self._weights(idx)
        d = self._delta((G * w[:, None, :]).sum(axis=0), w)
        if self.table.basis == "effective":                      # a turbine in a wake casts a weaker one: one round is enough to rank
            e = np.clip(1.0 - d, 0.1, 1.0)
            d = self._delta((G * (w * (e * e if self.table.squares else e))[:, None, :]).sum(axis=0), w)
        return self._energy(idx, d)

    def _behind(self, a, b) -> tuple:
        """([a, b, direction number], the slowing in those directions): only the directions in which b can stand in the wake of a,
        FAN of them to each side of the line that joins the two."""
        P = self.points
        dx, dy = P.x[b][None, :] - P.x[a][:, None], P.y[b][None, :] - P.y[a][:, None]
        k = np.rint(np.degrees(np.arctan2(-dx, -dy)) / DIR_STEP).astype(int)
        k = (k[..., None] + np.arange(-FAN, FAN + 1)) % len(self.sec)
        g = self.table.at(dx, dy, self.sin[k], self.cos[k])
        return k, g * g if self.table.squares else g

    def _terms(self, t, k, delta) -> np.ndarray:
        """MWh a year of the turbines t in the directions k, slowed by delta (arrays that broadcast together)."""
        q = np.clip(delta, 0.0, 0.8999) / self.d_step
        i = q.astype(np.int32)
        f, s, c = q - i, self.sec[k], self.points.curve
        return (c[t, s, i] * (1.0 - f) + c[t, s, i + 1] * f) * self.share[k]

    def with_one_more(self, idx, G, options) -> np.ndarray:
        """[option]: MWh a year of the whole set when one turbine more stands at each option. The wakes' second round is taken
        from the set as it is, so the figures choose between options; the set chosen is worked out again by energy()."""
        idx, options = np.asarray(idx, int), np.asarray(options, int)
        if not len(idx):
            return self.points.free[options].copy()
        w = self._weights(idx)
        total = (G * w[:, None, :]).sum(axis=0)
        e = np.ones_like(w)
        if self.table.basis == "effective":
            e = np.clip(1.0 - self._delta(total, w), 0.1, 1.0)
            if self.table.squares:
                e = e * e
            total = (G * (w * e)[:, None, :]).sum(axis=0)
        every, n = np.arange(len(self.sec)), np.arange(len(idx))
        now = self._terms(idx[:, None], every[None, :], self._delta(total, w))                 # [turbine, direction], without the new one
        wo = self._weights(options)
        k, g = self._behind(options, idx)                                                      # the new one's wake on the set
        o = np.arange(len(options))
        d = self._delta(total[n[None, :, None], k] + g * wo[o[:, None, None], k], w[n[None, :, None], k])
        change = (self._terms(idx[None, :, None], k, d) - now[n[None, :, None], k]).sum(axis=(1, 2))
        k, g = self._behind(idx, options)                                                      # the set's wakes on the new one
        nd = len(self.sec)
        onto = np.bincount((o[None, :, None] * nd + k).ravel(), weights=(g * (w * e)[n[:, None, None], k]).ravel(), minlength=len(o) * nd).reshape(len(o), nd)
        return float(now.sum()) + change + self._energy(options, self._delta(onto, wo))
