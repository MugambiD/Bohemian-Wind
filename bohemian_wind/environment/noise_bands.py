"""Turbine noise in octave bands: the general method of ISO 9613-2, and the ways several countries apply it to turbines.

The screening of noise.py works with one figure, at 500 Hz. Here the sound of a turbine is followed band by band, 63 Hz to
8 kHz, because air takes the high notes and leaves the low ones, and ground and hills treat each band in their own way.

For each turbine, home and band:   L = Lw - A_div - A_atm - A_gr - A_bar,   then the bands are A-weighted and added.
  A_div   spreading: 20 log10(d) + 11, d from the hub to the receiver
  A_atm   air absorption, worked out from temperature, humidity and pressure (the formula of ISO 9613-1), or the fixed
          table a national rule names
  A_gr    ground, band by band, in three stretches with a ground factor each (0 hard, 1 soft): 30 source heights from the
          turbine, 30 receiver heights from the home, and what is left between them
  A_bar   the hills in between, as thin edges: the shortest line over the tops (a rubber band drawn from hub to receiver
          over the terrain) is longer than the straight line by z, and z gives the screening. At most 20 dB over one edge
          and 25 dB over several. Only a hill that cuts the straight line counts: flat ground is no screen.

Named ways of applying it (METHODS), each with its source and date. A name says how that document calculates. It is no
statement of what any authority asks for today: check the current rule.

Options on top, as in noise.py: +3 dB across a valley and at most 2 dB for a hill that hides the blade tips (UK good
practice guide), the long-term weather correction C_met of ISO 9613-2 with a C0 that the user gives, and a user's own
limit on what hills may take off.

Sources: ISO 9613-1:1993; ISO 9613-2:1996 and its 2024 edition (the ground factor for high paths and the new screening
formula, as open papers print them); ISO/TR 17534-3:2015 for how several edges are taken together; Institute of
Acoustics, Good Practice Guide to the application of ETSU-R-97, May 2013, section 4.3; DIN/NALS, Interimsverfahren,
version 2015-05.1; Danish statutory orders 1284 of 2011 and 135 of 2019. The generic spectrum is the reference spectrum
of the German LAI guidance of 30 June 2016 (mean of 56 turbines of 250 kW to 2 MW).

[COMPLIANCE] A screening: sound power as typed or read, downwind propagation, no trees or buildings, no reflections, no
tones, no low-frequency noise indoors and no amplitude modulation. A permit application needs an accredited noise study
to the rules of the country.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from . import noise
from .. import models as _models
from .. import tables

BANDS = (63, 125, 250, 500, 1000, 2000, 4000, 8000)
EXACT = 1000.0 * 10.0 ** (0.3 * np.arange(-4, 4))                      # the true middles of the bands, which the air formula wants
A_WEIGHT = np.array([-26.2, -16.1, -8.6, -3.2, 0.0, 1.2, 1.0, -1.1])
THIRDS = {b: k for k, tri in enumerate(((50, 63, 80), (100, 125, 160), (200, 250, 315), (400, 500, 630), (800, 1000, 1250), (1600, 2000, 2500),
                                        (3150, 4000, 5000), (6300, 8000, 10000))) for b in tri}
SPEED_OF_SOUND = 340.0                    # m/s, as the standard takes it for the wavelength
PROFILE_POINTS = 200                      # terrain points under each path
NONE = -99.0                              # a band with no sound
AIR_10_80 = (0.11, 0.38, 1.02, 2.0, 3.6, 8.8, 29.0, 104.5)            # dB/km at 10 C and 80 %: table 1.2 of the Danish order

# A-weighted, each band against the total. 8 kHz is not given: air removes it within a few hundred metres.
GENERIC = (-20.3, -11.9, -7.7, -5.5, -6.0, -8.0, -12.0, NONE)


@dataclass(frozen=True)
class Method:
    key: str
    name: str
    source: str
    where: str                            # country and date, or "international"
    ground: str = "general"               # "general": by ground factors; "fixed": the figure in agr; "cnossos": cnossos.py, hills included
    agr: float = 0.0
    g: float = 0.5
    receiver_m: float = 4.0
    temp_c: float = 10.0
    humidity: float = 70.0
    air: tuple | None = None              # a fixed table, dB/km, in place of the formula
    screening: str = "iso"                # "iso" (thin edges), "tip" (2 dB when the tips are hidden) or "none"
    screening_max: float | None = None    # a limit on what hills take off, dB
    valley: bool = False
    edition: int = 1996
    says: str = ""
    carry: Callable | None = field(default=None, repr=False)      # a method that was added and works the whole way out by itself (SoundCase -> dB)


@dataclass
class SoundCase:
    """What an added noise method is given: every way from a turbine to a home. Arrays by home and turbine, in this order."""
    distance_m: np.ndarray        # [home, turbine] from the hub to the ear, in a straight line
    along_ground_m: np.ndarray    # [home, turbine] the same on the map
    hub_m: np.ndarray             # [turbine] above its ground
    receiver_m: float             # the ear above its ground
    mean_height_m: np.ndarray     # [home, turbine] mean height of that straight line above the ground
    tip_hidden: np.ndarray        # [home, turbine] whether the ground hides even the blade tips
    grid: object                  # the terrain (terrain.Grid): grid.sample(x, y) gives the height of the ground anywhere, for a method that follows it
    turbines_xy: np.ndarray       # [turbine, 2] m, east and north
    homes_xy: np.ndarray          # [home, 2]
    ground_factor: float          # 0 hard, 1 soft
    temperature_c: float
    humidity_pct: float
    pressure_kpa: float
    bands_hz: tuple = BANDS


MOST_DB = 10.0                    # sound grows weaker on its way; the ground and a valley give back a few decibels, and no more than this


def take_in(model) -> None:
    """A noise method that was added (models.py) stands beside the named ones: chosen, compared at the loudest homes, drawn on the map."""
    m = model.more
    METHODS[model.key] = Method(model.key, model.name, model.source, str(m.get("where") or "added to this program"), g=float(m.get("ground_factor", 0.5)), receiver_m=float(m.get("receiver_m", 4.0)),
                                temp_c=float(m.get("temperature_c", 10.0)), humidity=float(m.get("humidity_pct", 70.0)), screening="none", says=model.assumptions, carry=model.adapter)


METHODS = {m.key: m for m in (
    Method("iso_1996", "ISO 9613-2:1996, general method", "ISO 9613-2:1996, sections 7.1 to 7.4", "international, 1996",
           says="Written for sources up to about 30 m above the ground and homes up to 1 km away: turbines are outside both."),
    Method("iso_2024", "ISO 9613-2:2024, with hills limited to 3 dB", "ISO 9613-2:2024, sections 7.3 and 7.4, and the limit of its annex D as open papers report it",
           "international, 2024", screening_max=3.0, edition=2024, valley=False,
           says="A new screening formula, and less ground effect where source and receiver are both high against the distance, which hardly touches homes. "
                "An amendment that takes the screening formula back to 1996 was a draft in 2026. The annex also adds for valleys by a test of its own, which is not applied here."),
    Method("ioa_2013", "UK good practice guide (G 0.5, receiver 4 m)", "Institute of Acoustics, Good Practice Guide to the application of ETSU-R-97, May 2013, section 4.3",
           "United Kingdom, May 2013", screening="tip", valley=True,
           says="The sound power must hold an allowance for uncertainty. The guide takes 2 dB off the result to compare it with a limit in LA90; this program does not."),
    Method("ioa_2013_no_bands", "UK good practice guide, no spectrum known", "the same guide, paragraph 4.3.3: hard ground and the air absorption of 250 Hz for the whole level",
           "United Kingdom, May 2013", ground="fixed", agr=-3.0, screening="tip", valley=True, air=(1.0,) * 8, g=0.0,
           says="For a turbine whose octave bands are not known."),
    Method("interim_2015", "German interim method (no ground attenuation)", "DIN/NALS, Interimsverfahren zur Prognose der Geräuschimmissionen von Windkraftanlagen, version 2015-05.1",
           "Germany, 2015; named by the LAI guidance of 30 June 2016", ground="fixed", agr=-3.0,
           says="For hubs above 50 m: one reflection in the ground and no loss to it."),
    Method("denmark_onshore", "Danish order, turbines on land", "Bekendtgørelse om støj fra vindmøller, no. 1284 of 2011 and no. 135 of 2019, annex 1",
           "Denmark, 2011 and 2019", ground="fixed", agr=-1.5, receiver_m=1.5, humidity=80.0, air=AIR_10_80, screening="none",
           says="Flat ground is taken everywhere. The order also limits low-frequency noise indoors, which is not calculated here."),
    Method("nz_6808", "NZS 6808:2010 as Australian studies apply it", "ISO 9613-2:1996 with G 0.5 at 1.5 m, 10 °C and 70 %, as printed in public assessments to NZS 6808:2010",
           "New Zealand 2010; Victoria, Australia", receiver_m=1.5, screening="tip", valley=True,
           says="The standard itself leaves the choice of the method open."),
    Method("cnossos_2015", "CNOSSOS-EU, favourable air", "Commission Directive (EU) 2015/996, annex, section 2.5, read as ISO/TR 17534-4:2020 does; G 0.5, 10 °C and 70 % are this program's choice",
           "European Union, 2015", ground="cnossos", screening="none",
           says="Made for noise maps of roads, railways and industry. No document that asks for it for wind turbines is known to this program. It is worked out for air that carries the sound well all the time, unless you give a share."),
)}
DEFAULT = "ioa_2013"


# ---------- air ----------

def pressure_kpa(altitude_m: float) -> float:
    """The pressure of the standard atmosphere at a height above the sea."""
    return 101.325 * (1.0 - 2.25577e-5 * float(altitude_m)) ** 5.25588


def air_absorption(temp_c: float, humidity: float, kpa: float = 101.325, freq=EXACT) -> np.ndarray:
    """dB per km at each frequency, by the formula of ISO 9613-1: two gases that relax, and friction."""
    if not (-40.0 <= temp_c <= 60.0 and 1.0 <= humidity <= 100.0 and 40.0 <= kpa <= 110.0):
        raise ValueError("Air absorption needs a temperature of -40 to 60 °C, a humidity of 1 to 100 % and a pressure of 40 to 110 kPa.")
    f = np.asarray(freq, dtype=float)
    t = temp_c + 273.15
    p, tr = kpa / 101.325, t / 293.15
    h = humidity * 10.0 ** (4.6151 - 6.8346 * (273.16 / t) ** 1.261) / p                     # water vapour, per cent of the molecules
    oxygen = p * (24.0 + 4.04e4 * h * (0.02 + h) / (0.391 + h))
    nitrogen = p * tr ** -0.5 * (9.0 + 280.0 * h * np.exp(-4.170 * (tr ** (-1.0 / 3.0) - 1.0)))
    return 1000.0 * 8.686 * f ** 2 * (1.84e-11 / p * tr ** 0.5 + tr ** -2.5 * (0.01275 * np.exp(-2239.1 / t) / (oxygen + f ** 2 / oxygen)
                                                                               + 0.1068 * np.exp(-3352.0 / t) / (nitrogen + f ** 2 / nitrogen)))


# ---------- ground ----------

def _region(g, h, dp) -> np.ndarray:
    """The attenuation of the stretch by the source or by the receiver, [..., band]: table 3 of ISO 9613-2."""
    g, h, dp = np.broadcast_arrays(*(np.asarray(v, dtype=float) for v in (g, h, dp)))
    far = 1.0 - np.exp(-dp / 50.0)
    a = 1.5 + 3.0 * np.exp(-0.12 * (h - 5.0) ** 2) * far + 5.7 * np.exp(-0.09 * h ** 2) * (1.0 - np.exp(-2.8e-6 * dp ** 2))
    b = 1.5 + 8.6 * np.exp(-0.09 * h ** 2) * far
    c = 1.5 + 14.0 * np.exp(-0.46 * h ** 2) * far
    d = 1.5 + 5.0 * np.exp(-0.9 * h ** 2) * far
    high = -1.5 * (1.0 - g)
    return np.stack([np.full(g.shape, -1.5), -1.5 + g * a, -1.5 + g * b, -1.5 + g * c, -1.5 + g * d, high, high, high], axis=-1)


def ground(dp, hs, hr, g_source, g_middle, g_receiver, edition: int = 1996) -> np.ndarray:
    """A_gr in dB, [..., band]. Negative: the ground makes it louder."""
    dp, hs, hr = (np.asarray(v, dtype=float) for v in (dp, hs, hr))
    near = 30.0 * (hs + hr)
    q = np.where(dp <= near, 0.0, 1.0 - near / np.maximum(dp, 1e-9))
    middle = -3.0 * q[..., None] * np.concatenate([np.ones(np.shape(q) + (1,)), np.repeat(np.broadcast_to(1.0 - np.asarray(g_middle, dtype=float), np.shape(q))[..., None], 7, axis=-1)], axis=-1)
    a = _region(g_source, hs, dp) + _region(g_receiver, hr, dp) + middle
    if edition >= 2024:                    # the ground matters less where the heights are large against the distance
        k = ((dp ** 2 + (hs - hr) ** 2) / (dp ** 2 + (hs + hr) ** 2))[..., None]
        a = -10.0 * np.log10(1.0 + (10.0 ** (-a / 10.0) - 1.0) * k)
    return a


def region_factors(t, g_profile, dp, hs, hr) -> tuple:
    """(source, middle, receiver) ground factors from the factors g_profile[..., point] along a path (t: 0 at the source, 1
    at the receiver): the mean over 30 source heights, over 30 receiver heights and over what is left between."""
    t = np.asarray(t, dtype=float)
    g = np.asarray(g_profile, dtype=float)
    dp = np.asarray(dp, dtype=float)[..., None]
    s = t * dp
    near_s, near_r = s <= np.asarray(30.0 * np.asarray(hs, dtype=float))[..., None], (dp - s) <= np.asarray(30.0 * np.asarray(hr, dtype=float))[..., None]
    mid = ~near_s & ~near_r

    def mean(m, fallback):
        n = m.sum(axis=-1)
        return np.where(n > 0, (g * m).sum(axis=-1) / np.maximum(n, 1), fallback)
    whole = g.mean(axis=-1)
    return mean(near_s, g[..., 0]), mean(mid, whole), mean(near_r, g[..., -1])


# ---------- hills ----------

def rubber_band(t, heights, dp, zs, zr) -> dict:
    """The shortest line over the ground from the source to the receiver, for many paths at once. t: the points of the
    profile as shares of the way, 0 to 1 (neither end); heights[..., point] above sea level. From where the line stands
    it goes to the point it sees at the steepest angle, until that is the receiver. Returns edges (how many it touches),
    first and last (m, from the source to the first edge and from the last to the receiver), between (m) and longer (m,
    the band less the straight line; 0 where nothing is in the way)."""
    heights = np.asarray(heights, dtype=float)
    shape, n = heights.shape[:-1], heights.shape[-1]
    H = heights.reshape(-1, n)
    dp_, zs_, zr_ = (np.broadcast_to(np.asarray(v, dtype=float), shape).reshape(-1).copy() for v in (dp, zs, zr))
    s = np.asarray(t, dtype=float)[None, :] * dp_[:, None]
    m = len(dp_)
    edges, first, last, between = np.zeros(m, int), np.zeros(m), np.zeros(m), np.zeros(m)
    x, z = np.zeros(m), zs_.copy()
    line = zs_[:, None] + (zr_ - zs_)[:, None] * np.asarray(t)[None, :]
    live = np.flatnonzero((H > line + 1e-9).any(axis=1))
    for _ in range(n):
        if not len(live):
            break
        ahead = s[live] - x[live, None]
        with np.errstate(divide="ignore", invalid="ignore"):
            slope = np.where(ahead > 1e-9, (H[live] - z[live, None]) / ahead, -np.inf)
        k = slope.argmax(axis=1)
        steepest = slope[np.arange(len(live)), k]
        home = (zr_[live] - z[live]) / np.maximum(dp_[live] - x[live], 1e-9)
        go = steepest > home + 1e-12
        done, live2, k2 = live[~go], live[go], k[go]
        last[done] = np.hypot(dp_[done] - x[done], zr_[done] - z[done])
        nx, nz = s[live2, k2], H[live2, k2]
        step = np.hypot(nx - x[live2], nz - z[live2])
        start = edges[live2] == 0
        first[live2[start]] = step[start]
        between[live2[~start]] += step[~start]
        x[live2], z[live2] = nx, nz
        edges[live2] += 1
        live = live2
    d = np.hypot(dp_, zr_ - zs_)
    longer = np.where(edges > 0, first + between + last - d, 0.0)
    return {k: v.reshape(shape) for k, v in (("edges", edges), ("first", first), ("last", last), ("between", between), ("longer", longer))}


def barrier(band: dict, d, edition: int = 1996, c: float = SPEED_OF_SOUND, freq=BANDS) -> np.ndarray:
    """D_z in dB, [..., band]: what the edges of rubber_band take off, before the ground effect they replace. Paths that no
    edge cuts give 0. edition 1996 or 2024: the two formulas for the bending of the sound over long distances."""
    lam = c / np.asarray(freq, dtype=float)
    z, first, last, e, n = (np.asarray(band[k], dtype=float)[..., None] for k in ("longer", "first", "last", "between", "edges"))
    d = np.asarray(d, dtype=float)[..., None]
    many = (1.0 + (5.0 * lam / np.maximum(e, 1e-6)) ** 2) / (1.0 / 3.0 + (5.0 * lam / np.maximum(e, 1e-6)) ** 2)
    c3 = np.where(n > 1, many, 1.0)
    with np.errstate(divide="ignore", invalid="ignore"):
        if edition >= 2024:
            z_min = -2.0 * lam / (20.0 * c3)
            k = np.exp(-np.sqrt((np.maximum(first, last) + e) * np.minimum(first, last) * d / (2.0 * np.maximum(z - z_min, 1e-12))) / 2000.0)
            dz = 10.0 * np.log10(np.maximum(1.0 + (2.0 + 20.0 / lam * c3 * z) * k, 1.0))
        else:
            k = np.where(z > 0, np.exp(-np.sqrt(first * last * d / (2.0 * np.maximum(z, 1e-12))) / 2000.0), 1.0)
            dz = 10.0 * np.log10(np.maximum(3.0 + 20.0 / lam * c3 * z * k, 1.0))
    return np.where(n > 0, np.minimum(dz, np.where(n > 1, 25.0, 20.0)), 0.0)


# ---------- paths over the terrain ----------

def paths(grid, turbines: list, receptors: list, hub_m: float, rotor_m: float | None, receiver_m: float, hills: bool = True, hard=None, cnossos_g: float | None = None) -> dict:
    """What every path from a turbine to a receptor looks like, [receptor, turbine]: distances, mean height above the
    ground, whether the ground hides the blade tips, and the rubber band over the hills. A turbine may carry its own
    "hub_m" and "rotor_m". hard: cells of the grid where the ground is hard (water, rock, tarmac), as true and false;
    with it the share of hard ground in the three stretches is given. cnossos_g: the ground factor to work out the losses
    of CNOSSOS-EU with (see own_ground); left out, they are not."""
    tx, ty = (np.array([q[k] for q in turbines], dtype=float) for k in ("x", "y"))
    rx, ry = (np.array([q[k] for q in receptors], dtype=float) for k in ("x", "y"))
    hub = np.array([float(q.get("hub_m") or hub_m) for q in turbines])
    rotor = np.array([float(q.get("rotor_m") or rotor_m or 0.0) for q in turbines])
    R, T = len(rx), len(tx)
    zs, zr = grid.sample(tx, ty) + hub, grid.sample(rx, ry) + receiver_m
    dp = np.maximum(np.hypot(rx[:, None] - tx[None, :], ry[:, None] - ty[None, :]), 1.0)
    out = {"dp": dp, "d": np.sqrt(dp ** 2 + (zr[:, None] - zs[None, :]) ** 2), "hs": hub, "hr": float(receiver_m), "hm": np.zeros((R, T)), "tip_hidden": np.zeros((R, T), bool),
           "grid": grid, "turbines": np.column_stack([tx, ty]), "homes": np.column_stack([rx, ry])}
    out |= {k: np.zeros((R, T)) for k in ("edges", "first", "last", "between", "longer")}
    if hard is not None:
        out |= {k: np.zeros((R, T)) for k in ("hard_s", "hard_m", "hard_r")}
    if cnossos_g is not None:
        from . import cnossos  # noqa: PLC0415
        out |= {"cnossos_h": np.zeros((R, T, 8)), "cnossos_f": np.zeros((R, T, 8))}
    t = (np.arange(PROFILE_POINTS) + 0.5) / PROFILE_POINTS
    block = max(1, int((1_000_000 if cnossos_g is None else 400_000) // max(T * PROFILE_POINTS, 1)))
    for a in range(0, R, block):
        s = slice(a, min(a + block, R))
        px = tx[None, :, None] + t * (rx[s, None, None] - tx[None, :, None])
        py = ty[None, :, None] + t * (ry[s, None, None] - ty[None, :, None])
        ground_z = grid.sample(px, py)
        line = zs[None, :, None] + t * (zr[s, None, None] - zs[None, :, None])
        out["hm"][s] = np.maximum(line - ground_z, 0.0).mean(axis=-1)
        if hills:
            tip = zs + rotor / 2.0
            out["tip_hidden"][s] = (ground_z > tip[None, :, None] + t * (zr[s, None, None] - tip[None, :, None])).any(axis=-1)
            for k, v in rubber_band(t, ground_z, dp[s], zs[None, :], zr[s, None]).items():
                out[k][s] = v
        rock = None
        if hard is not None:
            row, col = grid.index(px, py)
            rock = hard[row, col].astype(float)
            out["hard_s"][s], out["hard_m"][s], out["hard_r"][s] = region_factors(t, rock, dp[s], hub[None, :], receiver_m)
        if cnossos_g is not None:
            n = ground_z.shape[0] * T
            g = np.full((n, PROFILE_POINTS), cnossos_g) if rock is None else cnossos_g * (1.0 - rock.reshape(n, -1))
            for k, fav in (("cnossos_h", False), ("cnossos_f", True)):
                a = cnossos.attenuation(t, ground_z.reshape(n, -1), dp[s].ravel(), np.broadcast_to(zs[None, :], dp[s].shape).ravel(), np.broadcast_to(zr[s, None], dp[s].shape).ravel(), g, g[:, 0], fav)
                out[k][s] = a.reshape(-1, T, 8)
    return out


def transfer(p: dict, method: Method, *, g: float | None = None, temp_c: float | None = None, humidity: float | None = None, kpa: float = 101.325,
             valley: bool | None = None, screening: str | None = None, screening_max: float | None = None, c0: float = 0.0, favourable: float = 1.0) -> np.ndarray:
    """[receptor, turbine, band]: what the way adds to a turbine's sound power level in each band (a negative number), for
    the paths p. None: as the method says. favourable: for CNOSSOS-EU, the share of the time in which the air bends sound
    down (0 to 1)."""
    g = method.g if g is None else float(g)
    if method.carry is not None:
        case = SoundCase(p["d"], p["dp"], p["hs"], p["hr"], p["hm"], p["tip_hidden"], p["grid"], p["turbines"], p["homes"], g, method.temp_c if temp_c is None else float(temp_c), method.humidity if humidity is None else float(humidity), float(kpa))
        return _models.checked(_models.get("noise", method.key), method.carry(case), (*p["d"].shape, len(BANDS)), "the way of the sound (home, turbine, octave band)", high=MOST_DB)
    air = np.array(method.air) if method.air is not None and temp_c is None and humidity is None else \
        air_absorption(method.temp_c if temp_c is None else temp_c, method.humidity if humidity is None else humidity, kpa)
    dp, d = p["dp"], p["d"]
    if method.ground == "cnossos":
        a_gr = -10.0 * np.log10(favourable * 10.0 ** (-p["cnossos_f"] / 10.0) + (1.0 - favourable) * 10.0 ** (-p["cnossos_h"] / 10.0))
    elif method.ground == "fixed":
        a_gr = np.full(dp.shape + (8,), method.agr)
    else:
        gs, gm, gr = ((g * (1.0 - p[k]) for k in ("hard_s", "hard_m", "hard_r")) if "hard_s" in p else (g, g, g))
        a_gr = ground(dp, p["hs"][None, :], p["hr"], gs, gm, gr, method.edition)
    out = -(20.0 * np.log10(d) + 11.0)[..., None] - air * d[..., None] / 1000.0 - a_gr
    screening = screening or method.screening
    most = method.screening_max if screening_max is None else screening_max
    if screening == "iso":
        a_bar = np.maximum(barrier(p, d, method.edition) - np.maximum(a_gr, 0.0), 0.0)       # the edge takes the place of the ground effect
        out -= a_bar if most is None else np.minimum(a_bar, most)
    elif screening == "tip":
        out -= np.where(p["tip_hidden"], min(noise.SCREEN_DB, noise.SCREEN_DB if most is None else most), 0.0)[..., None]
    if method.valley if valley is None else valley:
        hard = method.ground == "fixed" or g == 0.0
        concave = p["hm"] >= 1.5 * np.abs(p["hs"][None, :] - p["hr"]) / 2.0
        out += np.where(concave, noise.CONCAVE_DB / (2.0 if hard else 1.0), 0.0)[..., None]  # the guide halves it on hard ground
    if c0:
        near = 10.0 * (p["hs"][None, :] + p["hr"])
        out -= np.where(dp <= near, 0.0, c0 * (1.0 - near / dp))[..., None]
    return out


def own_ground(method: Method, g: float | None = None) -> float | None:
    """What paths() wants as cnossos_g: the ground factor for a method that works its own ground out, None for the others."""
    return None if method.ground != "cnossos" else method.g if g is None else float(g)


def add(levels, axis=-1):
    """Energy sum of levels in dB."""
    return 10.0 * np.log10(np.maximum(np.sum(10.0 ** (np.asarray(levels, dtype=float) / 10.0), axis=axis), 1e-12))


def levels(tr: np.ndarray, spectra) -> dict:
    """dB(A) at the receptors. spectra: A-weighted sound power by band, one row for every turbine or [turbine, band].
    Returns total [receptor], by_band [receptor, band] and by_turbine [receptor, turbine]."""
    each = tr + np.broadcast_to(np.asarray(spectra, dtype=float), tr.shape[1:])
    return {"total": add(each.reshape(len(tr), -1)), "by_band": add(each, axis=1), "by_turbine": add(each, axis=2)}


def on_grid(grid, turbines: list, spectra, hub_m: float, rotor_m: float | None, method: Method, *, receiver_m: float | None = None, points: int = 110, hard=None, **kw) -> np.ndarray:
    """dB(A) at every cell, for a map. The whole calculation is made on about points x points places; what it differs from
    plain spreading by is smooth and is filled in between them, while the spreading itself is worked out in every cell, so
    the map stays sharp near the turbines. kw: as transfer."""
    receiver_m = method.receiver_m if receiver_m is None else receiver_m
    spectra = np.broadcast_to(np.asarray(spectra, dtype=float), (len(turbines), 8))
    ny, nx = grid.shape
    cols, rows = (np.unique(np.r_[np.arange(0, n, max(1, int(np.ceil(n / points)))), n - 1]) for n in (nx, ny))
    zs = [float(grid.sample(q["x"], q["y"])) + float(q.get("hub_m") or hub_m) for q in turbines]
    power = 10.0 ** (add(spectra) / 10.0)

    def spread(X, Y, Z):
        e = np.zeros(np.shape(X))
        for q, z, w in zip(turbines, zs, power):
            e += w / np.maximum((X - q["x"]) ** 2 + (Y - q["y"]) ** 2 + (Z + receiver_m - z) ** 2, 1.0)
        return 10.0 * np.log10(e)
    CX, CY = np.meshgrid(grid.x[cols], grid.y[rows])
    pts = [{"x": float(a), "y": float(b)} for a, b in zip(CX.ravel(), CY.ravel())]
    tr = transfer(paths(grid, turbines, pts, hub_m, rotor_m, receiver_m, hard=hard, cnossos_g=own_ground(method, kw.get("g"))), method, **kw)
    diff = levels(tr, spectra)["total"].reshape(CX.shape) - spread(CX, CY, grid.elev[np.ix_(rows, cols)])
    across = np.array([np.interp(grid.x, grid.x[cols], r) for r in diff])
    filled = np.array([np.interp(grid.y, grid.y[rows], c) for c in across.T]).T
    X, Y = grid.mesh()
    return spread(X, Y, grid.elev) + filled


# ---------- spectra ----------

def generic(total_dba: float) -> np.ndarray:
    """The generic spectrum scaled to a total in dB(A)."""
    s = np.array(GENERIC)
    return np.where(s > NONE, s - add(s) + float(total_dba), NONE)


def _band_of(name) -> int | None:
    m = re.fullmatch(r"(?:lwa?_?|f_?|hz_?|band_?)?(\d+(?:\.\d+)?)\s*(k)?\s*(?:hz)?", str(name).strip().lower())
    return None if not m else int(round(float(m.group(1)) * (1000 if m.group(2) else 1)))


def read_spectra(path, weighting: str = "A") -> list:
    """Spectra from a CSV: [{"mode", "ws", "levels" (A-weighted, 8 bands), "total"}]. Either one row a spectrum, with a
    column for each band (63, 125 ... 8000, or the 24 third octaves 50 ... 10000) and columns mode and wind_speed when
    there are several; or two columns, band and level, for one spectrum. weighting: "A", or "none" for levels that are
    not weighted yet; a column "weighting" in the file goes first."""
    p = Path(path)
    rows = tables.rows(p, lower=False)
    if not rows:
        raise ValueError(f"{p.name} holds no spectrum.")
    cols = {k: _band_of(k) for k in rows[0]}
    known = [k for k, b in cols.items() if b in THIRDS]

    def num(v, what):
        try:
            return float(str(v).replace(",", "."))
        except ValueError:
            raise ValueError(f"{p.name}: {what} is not a number ({v!r}).") from None
    low = {k.lower(): k for k in rows[0]}
    if len(known) < 3:
        bk = next((low[k] for k in low if k in ("band", "band_hz", "frequency", "frequency_hz", "hz")), None)
        lk = next((low[k] for k in low if k.startswith(("level", "lw", "sound_power", "db"))), None)
        if not bk or not lk:
            raise ValueError(f"{p.name} is not a spectrum: give a column for each octave band (63, 125, ... 8000), or two columns, band_hz and level_db.")
        raw = [({_band_of(r[bk]): num(r[lk], f"the level at {r[bk]} Hz") for r in rows if r[lk]}, rows[0])]
    else:
        raw = [({cols[k]: num(r[k], f"the level in the column {k}") for k in known if r[k]}, r) for r in rows]
    out = []
    for i, (bands, r) in enumerate(raw):
        if any(b not in THIRDS for b in bands):
            raise ValueError(f"{p.name}: {next(b for b in bands if b not in THIRDS)} Hz is not the middle of an octave or a third octave between 50 Hz and 10 kHz.")
        thirds = any(b not in BANDS for b in bands)
        lv = np.full(8, NONE)
        for b, v in bands.items():
            k = THIRDS[b]
            lv[k] = add([lv[k], v]) if thirds and lv[k] > NONE else v
        if (lv > NONE).sum() < 5:
            raise ValueError(f"{p.name}, spectrum {i + 1}: only {(lv > NONE).sum()} of the eight octave bands are there; at least five are needed.")
        w = (r.get(low.get("weighting", "")) or weighting).strip().lower()
        if w not in ("a", "db(a)", "dba", "none", "z", "lin", "linear", "unweighted"):
            raise ValueError(f"{p.name}: the weighting is A or none, not {w!r}.")
        if w not in ("a", "db(a)", "dba"):
            if thirds:
                raise ValueError(f"{p.name}: third octaves are read A-weighted only; weight them first, or give octave bands.")
            lv = np.where(lv > NONE, lv + A_WEIGHT, NONE)
        total = float(add(lv))
        if not 60.0 <= total <= 130.0:
            raise ValueError(f"{p.name}, spectrum {i + 1}: the bands add up to {total:.1f} dB(A), which is no wind turbine's sound power. Are they weighted as you say?")
        ws = next((r[low[k]] for k in low if k in ("wind_speed", "wind_speed_ms", "ws") and r[low[k]]), "")
        out.append({"mode": (r.get(low.get("mode", "")) or "full").strip(), "ws": num(ws, "the wind speed") if ws else None, "levels": lv, "total": total})
    return out



_models.register(_models.Model(
    "octave_bands", "noise", "ISO 9613-2 in octave bands, 63 Hz to 8 kHz",
    "Spreading, air absorption from temperature, humidity and pressure, ground effect by band in three stretches, hills as thin edges; summed over bands and turbines. "
    "Named ways of applying it: UK guide 2013, German interim method 2015, Danish order, NZS 6808 as applied in Australia, ISO 1996 and 2024; and CNOSSOS-EU beside them.",
    "Turbine and home positions, hub height, a sound power spectrum (typed, read, or a generic one scaled to the total), terrain heights.",
    "Downwind propagation; a point source at the hub; no trees, buildings or reflections; the generic spectrum comes from turbines up to 2 MW.",
    "Seconds for hundreds of homes.", "MIT (part of Bohemian Wind)", "bohemian_wind/environment/noise_bands.py",
    label="Experimental", evidence_ref="docs/methods/noise-bands.md",
    evidence="The published test cases T01 to T04, T06 and T08 of ISO/TR 17534-3, every band within 0.05 dB; TC01 to TC07 of ISO/TR 17534-4 for CNOSSOS-EU, within 0.02 dB; PyWake's own ISO 9613-2 on flat ground; the air table of the standard.",
    version=lambda: "1"))
