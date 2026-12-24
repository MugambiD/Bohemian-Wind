"""Turbine noise at homes: a screening calculation after ISO 9613-2 (general method of calculation, A-weighted
levels at 500 Hz, the standard's alternative method for ground attenuation).

For each turbine and receptor:   L = Lw + D_omega - A_div - A_atm - A_gr
  A_div   geometric spreading: 20 log10(d) + 11, d = distance from the hub to the receiver in metres
  A_atm   air absorption: alpha x d / 1000 (alpha 1.9 dB/km at 500 Hz, 10 C, 70 % humidity)
  A_gr    ground attenuation: 4.8 - (2 hm / d)(17 + 300 / d), not below 0; hm = mean height of the sound path
          above the ground, taken along the terrain profile
  D_omega correction for the reflection in the ground near the source, which belongs with this A_gr
Turbines are added on an energy basis. Terrain is used for heights and for hm; screening by hills and
buildings is ignored, which errs on the loud side.

Terrain corrections (optional, terrain_corrections=True), after the UK Institute of Acoustics' Good Practice Guide
to the application of ETSU-R-97 (2013), for each turbine and receptor:
  +3 dB   where the path runs across a concave ground profile (a valley, or ground that falls away between turbine
          and receptor), by the guide's test hm >= 1.5 x |hs - hr| / 2, with hs and hr the source and receiver
          heights above their own ground;
  -2 dB   where the terrain hides the highest point of the rotor (hub height plus half the rotor diameter) from the
          receptor: the guide limits terrain screening to 2 dB, and allows it only without a line of sight to the tip.
          The line of sight is tested on SCREEN_POINTS points of the terrain profile; buildings and trees are ignored.
Both can apply to one path. Without them, valleys are not added and hills screen nothing.

[COMPLIANCE] A screening: no measured background noise, no manufacturer octave-band data, no tonal or
low-frequency assessment. A permit application needs an accredited noise study to the rules of the country.
"""
from __future__ import annotations

import numpy as np

from .. import stopping
from ..terrain import Grid

ALPHA_500HZ = 1.9            # dB/km
RECEIVER_HEIGHT = 4.0        # m above ground (ISO 9613-2 practice for dwellings)
PROFILE_POINTS = 40
UNCERTAINTY_DB = 2.0         # allowance added to every level for the second verdict ("over with allowance")
CONCAVE_DB = 3.0             # IOA Good Practice Guide: propagation across a concave ground profile
SCREEN_DB = 2.0              # IOA Good Practice Guide: the most terrain screening allowed, without a line of sight to the tip
SCREEN_POINTS = 200          # terrain points on each line of sight to the blade tip


def level(lw: float, d, dp, hs, hr, hm, alpha: float = ALPHA_500HZ):
    """Sound pressure level in dB(A) from one source. d: hub-to-receiver distance; dp: its horizontal part;
    hs, hr: source and receiver heights above their own ground; hm: mean path height above ground."""
    d, dp = np.asarray(d, dtype=float), np.asarray(dp, dtype=float)
    a_div = 20.0 * np.log10(d) + 11.0
    a_atm = alpha * d / 1000.0
    a_gr = np.maximum(4.8 - (2.0 * np.asarray(hm, dtype=float) / d) * (17.0 + 300.0 / d), 0.0)
    d_omega = 10.0 * np.log10(1.0 + (dp ** 2 + (hs - hr) ** 2) / (dp ** 2 + (hs + hr) ** 2))
    return lw + d_omega - a_div - a_atm - a_gr


def reach_m(lw: float, limit: float, n_turbines: int, alpha: float = ALPHA_500HZ) -> float:
    """The distance from the nearest turbine beyond which n_turbines together stay under limit, whatever the terrain:
    every turbine is taken to stand at that same distance, with the whole ground reflection (D_omega at its largest,
    3 dB) and no ground attenuation. A home farther away than this from every turbine cannot be over the limit by
    the method of this module."""
    top = lw + 10.0 * np.log10(2.0) + 10.0 * np.log10(max(int(n_turbines), 1)) - 11.0 - limit
    lo, hi = 1.0, 1.0e6
    for _ in range(60):                                   # 20 log10(d) + alpha d / 1000 grows with d: halve the bracket
        mid = float(np.sqrt(lo * hi))
        if 20.0 * np.log10(mid) + alpha * mid / 1000.0 < top:
            lo = mid
        else:
            hi = mid
    return hi


def add_levels(levels, axis=0):
    """Energy sum of levels in dB."""
    return 10.0 * np.log10(np.sum(10.0 ** (np.asarray(levels, dtype=float) / 10.0), axis=axis))


def _mean_path_height(grid: Grid, xs, ys, zs_abs, xr, yr, zr_abs):
    """Mean height of the straight sound path above the ground, from the terrain profile under it. Takes single
    values or arrays that broadcast together (sources against receivers); the last axis added is the profile."""
    t = (np.arange(PROFILE_POINTS) + 0.5) / PROFILE_POINTS
    xs, ys, zs_abs, xr, yr, zr_abs = (np.asarray(v, dtype=float)[..., None] for v in (xs, ys, zs_abs, xr, yr, zr_abs))
    ground = grid.sample(xs + t * (xr - xs), ys + t * (yr - ys))
    hm = np.maximum(zs_abs + t * (zr_abs - zs_abs) - ground, 0.0).mean(axis=-1)
    return float(hm) if hm.ndim == 0 else hm


def terrain_corrections(grid: Grid, tx, ty, tz_hub, tz_tip, rx, ry, zr, hm, hub_m: float,
                        receiver_height: float = RECEIVER_HEIGHT) -> tuple:
    """The IOA Good Practice Guide's corrections, in dB, for paths from turbines (tx, ty; hub and tip heights above sea
    level tz_hub, tz_tip) to receivers (rx, ry; zr above sea level), arrays that broadcast together; hm: the mean
    path heights. Returns (correction, concave, hidden)."""
    concave = np.asarray(hm, dtype=float) >= 1.5 * abs(hub_m - receiver_height) / 2.0
    t = (np.arange(SCREEN_POINTS) + 0.5) / SCREEN_POINTS
    tx, ty, tz_tip, rx, ry, zr = (np.asarray(v, dtype=float)[..., None] for v in (tx, ty, tz_tip, rx, ry, zr))
    ground = grid.sample(tx + t * (rx - tx), ty + t * (ry - ty))
    hidden = (ground > tz_tip + t * (zr - tz_tip)).any(axis=-1)
    return np.where(concave, CONCAVE_DB, 0.0) - np.where(hidden, SCREEN_DB, 0.0), concave, hidden


def at_receptors(grid: Grid, turbines: list, receptors: list, hub_m: float, lw: float, limit: float = 45.0,
                 uncertainty_db: float = UNCERTAINTY_DB, alpha: float = ALPHA_500HZ,
                 receiver_height: float = RECEIVER_HEIGHT, terrain_corrections_on: bool = False,
                 rotor_m: float | None = None) -> dict:
    """turbines, receptors: dicts with x, y (local metres) and id / name. Returns a row per receptor and totals.
    lw: the sound power level of every turbine, or one per turbine (quiet modes). Receptors are worked through in
    blocks, so that tens of thousands of homes take seconds, not minutes. terrain_corrections_on: the IOA Good
    Practice Guide's corrections for valleys and for hills that hide the blade tips (rotor_m needed)."""
    if terrain_corrections_on and not rotor_m:
        raise ValueError("The terrain corrections need the rotor diameter, for the height of the blade tip.")
    rows = []
    lw = np.asarray(lw, dtype=float) if np.ndim(lw) else float(lw)
    tx = np.array([t["x"] for t in turbines], dtype=float)
    ty = np.array([t["y"] for t in turbines], dtype=float)
    tz = grid.sample(tx, ty) + hub_m
    rx_all = np.array([rc["x"] for rc in receptors], dtype=float)
    ry_all = np.array([rc["y"] for rc in receptors], dtype=float)
    block = max(1, int(400_000 // max(len(tx) * PROFILE_POINTS, 1)))        # about 400,000 profile points at a time
    for i0 in range(0, len(receptors), block):
        stopping.check()
        rx, ry = rx_all[i0:i0 + block, None], ry_all[i0:i0 + block, None]     # [receptor, turbine]
        zr = grid.sample(rx, ry) + receiver_height
        dp = np.hypot(tx[None, :] - rx, ty[None, :] - ry)
        d = np.sqrt(dp ** 2 + (tz[None, :] - zr) ** 2)
        hm = _mean_path_height(grid, tx[None, :], ty[None, :], tz[None, :], rx, ry, zr)
        each = level(lw, d, dp, hub_m, receiver_height, hm, alpha)
        if terrain_corrections_on:
            corr, concave, hidden = terrain_corrections(grid, tx[None, :], ty[None, :], tz[None, :],
                                                        tz[None, :] + rotor_m / 2.0, rx, ry, zr, hm, hub_m, receiver_height)
            flat_total = add_levels(each, axis=1)
            each = each + corr
        total = add_levels(each, axis=1)
        near = np.argmin(dp, axis=1)
        for k, rc in enumerate(receptors[i0:i0 + block]):
            # the verdict goes by the level as calculated, not as rounded for the tables: 35.04 dB(A) against a limit
            # of 35.0 is over it, though it shows as 35.0. Such a home is marked borderline, with two decimals.
            j, full = int(near[k]), float(total[k])
            tot = round(full, 1)
            rows.append({"name": rc["name"], "level_dba": tot, "level_dba_precise": round(full, 2),
                         "level_plus_uncertainty_dba": round(full + uncertainty_db, 1),
                         "nearest_turbine": turbines[j].get("id", str(j + 1)), "distance_m": round(float(dp[k, j]), 0),
                         "loudest_single_dba": round(float(each[k].max()), 1), "over_limit": bool(full > limit),
                         "borderline": bool(abs(full - limit) < 0.05 or abs(full + uncertainty_db - limit) < 0.05),
                         "over_limit_with_uncertainty": bool(full + uncertainty_db > limit),
                         "lat": rc.get("lat"), "lon": rc.get("lon"), "x": rc["x"], "y": rc["y"]})
            if terrain_corrections_on:
                rows[-1].update(terrain_correction_db=round(full - float(flat_total[k]), 2),
                                concave_paths=int(concave[k].sum()), hidden_tips=int(hidden[k].sum()))
    rows.sort(key=lambda r: (-r["level_dba_precise"], -r["level_dba"]))
    return {"receptors": rows, "limit_dba": limit, "uncertainty_db": uncertainty_db,
            "sound_power_dba": float(lw.max()) if np.ndim(lw) else lw,
            "over_limit": sum(r["over_limit"] for r in rows),
            "over_limit_with_uncertainty": sum(r["over_limit_with_uncertainty"] for r in rows),
            "highest_dba": rows[0]["level_dba"] if rows else None, "n_receptors": len(rows),
            "nearest_home_m": min((r["distance_m"] for r in rows), default=None),
            "borderline": sum(r["borderline"] for r in rows),
            "terrain_corrections": bool(terrain_corrections_on),
            "method": "ISO 9613-2 general method, A-weighted at 500 Hz, alternative ground attenuation; "
                      f"air absorption {alpha:g} dB/km; receiver {receiver_height:g} m above ground; "
                      + (f"terrain corrections of the IOA Good Practice Guide (+{CONCAVE_DB:g} dB across concave ground, "
                         f"-{SCREEN_DB:g} dB where the terrain hides the blade tip); " if terrain_corrections_on
                         else "terrain screening ignored; ")
                      + "a home is over the limit when its calculated level exceeds it, before rounding for the tables"}


MAP_POINTS = 200            # with the terrain corrections, the map's paths are walked on about MAP_POINTS² points


def _simple_levels(grid: Grid, turbines: list, hub_m: float, lw, X, Y, zr, alpha, receiver_height) -> np.ndarray:
    """Levels at points X, Y (receivers zr above sea level) with the mean path height taken between the two end
    points, as on flat ground."""
    lw = np.broadcast_to(np.asarray(lw, dtype=float), (len(turbines),))
    energy = np.zeros(np.shape(X))
    for t, lw_t in zip(turbines, lw):
        stopping.check()
        zs = float(grid.sample(t["x"], t["y"])) + hub_m
        dp = np.maximum(np.hypot(X - t["x"], Y - t["y"]), 1.0)
        d = np.sqrt(dp ** 2 + (zs - zr) ** 2)
        hm = np.maximum((hub_m + receiver_height) / 2.0, 0.0)
        energy += 10.0 ** (level(lw_t, d, dp, hub_m, receiver_height, hm, alpha) / 10.0)
    return 10.0 * np.log10(np.maximum(energy, 1e-12))


def on_grid(grid: Grid, turbines: list, hub_m: float, lw, alpha: float = ALPHA_500HZ,
            receiver_height: float = RECEIVER_HEIGHT, terrain_corrections_on: bool = False,
            rotor_m: float | None = None) -> np.ndarray:
    """Noise level at every cell, for a map. Without the terrain corrections, the mean path height is taken between
    the two end points (no terrain profile), which is close enough for a picture.

    With them (terrain_corrections_on, rotor_m needed), the map follows the same calculation as the homes: every
    path is walked over the terrain for its mean height, and the IOA corrections for concave ground and hidden blade
    tips are added. That is done on about MAP_POINTS x MAP_POINTS points of the grid; what it changes against the
    simple calculation is filled in between them, so the map keeps its full detail near the turbines."""
    X, Y = grid.mesh()
    zr = grid.elev + receiver_height
    full = _simple_levels(grid, turbines, hub_m, lw, X, Y, zr, alpha, receiver_height)
    if not terrain_corrections_on or not len(turbines):
        return full
    if not rotor_m:
        raise ValueError("The terrain corrections need the rotor diameter, for the height of the blade tip.")
    ny, nx = grid.shape
    stride = max(1, int(np.ceil(max(nx, ny) / MAP_POINTS)))
    cols = np.unique(np.r_[np.arange(0, nx, stride), nx - 1])
    rows = np.unique(np.r_[np.arange(0, ny, stride), ny - 1])
    cx, cy = grid.x[cols], grid.y[rows]
    CX, CY = np.meshgrid(cx, cy)
    pts = [{"x": float(a), "y": float(b)} for a, b in zip(CX.ravel(), CY.ravel())]
    prop = propagation(grid, turbines, pts, hub_m, alpha, receiver_height, True, rotor_m)
    lw_t = np.broadcast_to(np.asarray(lw, dtype=float), (len(turbines),))
    walked = add_levels(prop + lw_t[None, :], axis=1).reshape(CX.shape)
    simple = full[np.ix_(rows, cols)]
    delta = walked - simple
    across = np.array([np.interp(grid.x, cx, row) for row in delta])        # [coarse row, every column]
    filled = np.array([np.interp(grid.y, cy, col) for col in across.T]).T     # [every row, every column]
    return full + filled


def propagation(grid: Grid, turbines: list, receptors: list, hub_m: float, alpha: float = ALPHA_500HZ,
                receiver_height: float = RECEIVER_HEIGHT, terrain_corrections_on: bool = False,
                rotor_m: float | None = None) -> np.ndarray:
    """[receptor, turbine]: what the path adds to a turbine's sound power level to give its level at the home (a
    negative number of dB). The same calculation as at_receptors, kept apart so that the turbines' sound power
    levels can be varied without walking the terrain again."""
    if terrain_corrections_on and not rotor_m:
        raise ValueError("The terrain corrections need the rotor diameter, for the height of the blade tip.")
    tx = np.array([t["x"] for t in turbines], dtype=float)
    ty = np.array([t["y"] for t in turbines], dtype=float)
    tz = grid.sample(tx, ty) + hub_m
    out = np.zeros((len(receptors), len(turbines)))
    block = max(1, int(400_000 // max(len(tx) * PROFILE_POINTS, 1)))
    for i0 in range(0, len(receptors), block):
        stopping.check()
        rx = np.array([rc["x"] for rc in receptors[i0:i0 + block]], dtype=float)[:, None]
        ry = np.array([rc["y"] for rc in receptors[i0:i0 + block]], dtype=float)[:, None]
        zr = grid.sample(rx, ry) + receiver_height
        dp = np.hypot(tx[None, :] - rx, ty[None, :] - ry)
        d = np.sqrt(dp ** 2 + (tz[None, :] - zr) ** 2)
        hm = _mean_path_height(grid, tx[None, :], ty[None, :], tz[None, :], rx, ry, zr)
        out[i0:i0 + block] = level(0.0, d, dp, hub_m, receiver_height, hm, alpha)
        if terrain_corrections_on:
            out[i0:i0 + block] += terrain_corrections(grid, tx[None, :], ty[None, :], tz[None, :], tz[None, :] + rotor_m / 2.0,
                                                      rx, ry, zr, hm, hub_m, receiver_height)[0]
    return out


from .. import models as _models  # noqa: E402

_models.register(_models.Model(
    "iso9613", "noise", "ISO 9613-2 general method at 500 Hz",
    "Geometric spreading, air absorption and the alternative ground attenuation, A-weighted at 500 Hz, summed over the turbines.",
    "Turbine and home positions, hub height, the sound power level of the turbine, terrain heights.",
    "Downwind propagation; one frequency; terrain screening ignored unless the IOA Good Practice Guide corrections are chosen.",
    "Seconds, also for tens of thousands of homes.", "MIT (part of Bohemian Wind)", "bohemian_wind/environment/noise.py",
    label="Calculation-verified", evidence_ref="docs/validation.md", evidence="Cases with hand-calculated answers, the terrain corrections included (docs/validation.md).",
    default=True, version=lambda: "1"))
