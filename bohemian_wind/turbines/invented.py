"""An invented turbine, for trying the tools and for the tests. It is nobody's machine: its curves come from two lines
of formula, so every figure worked out from them can be checked by hand.

Power: the smaller of rated power and cp x half x density x area x wind speed cubed, with a rounded corner. It depends on
density x speed cubed alone, so the usual density scaling is exact for it. Thrust: what simple momentum theory needs for
that power with 90 % of it reaching the grid.
"""
from __future__ import annotations

import math

import numpy as np

from .definition import Mode, Provenance, Sound, Table, Temperature, Turbine

CP, CORNER, EFFICIENCY = 0.44, 8.0, 0.90


def power(ws, rated_kw: float, rotor_m: float, rho: float, cp: float = CP):
    ws = np.asarray(ws, float)
    x = cp * 0.5 * rho * math.pi * rotor_m ** 2 / 4.0 * ws ** 3 / 1000.0 / rated_kw
    return rated_kw * x / (1.0 + x ** CORNER) ** (1.0 / CORNER)


def thrust(power_kw, ws, rotor_m: float, rho: float):
    ws = np.asarray(ws, float)
    cp = np.asarray(power_kw, float) / EFFICIENCY * 1000.0 / (0.5 * rho * math.pi * rotor_m ** 2 / 4.0 * np.maximum(ws, 0.1) ** 3)
    a = np.linspace(0.0, 1.0 / 3.0, 2001)
    return np.interp(cp, 4 * a * (1 - a) ** 2, 4 * a * (1 - a))


def turbine(rated_kw: float = 4000.0, rotor_m: float = 150.0, hubs=(110.0, 130.0), densities=(0.95, 1.075, 1.225), name: str = "Example 4.0 MW, 150 m (invented)",
            private: bool = False) -> Turbine:
    ws = np.arange(3.0, 25.01, 0.5)
    low = np.arange(3.0, 20.01, 0.5)
    high = np.arange(3.0, 30.01, 0.5)
    r = lambda v, n=3: [round(float(x), n) for x in v]  # noqa: E731

    def table(v, rated, rho, cp=CP, limit=None):
        p = power(v, rated, rotor_m, rho, cp)
        p = p if limit is None else np.minimum(p, limit * rated_kw)
        return Table(rho, r(v), r(p), r(thrust(p, v, rotor_m, rho), 4))
    falling = np.interp(high, [22.0, 30.0], [1.0, 0.3])
    storm = lambda rho: np.minimum(power(high, rated_kw, rotor_m, rho), falling * rated_kw)  # noqa: E731
    v_s = [4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0, 12.0]
    bands = {"63": -20.0, "125": -13.0, "250": -8.0, "500": -5.5, "1000": -5.0, "2000": -8.0, "4000": -14.0, "8000": -25.0}
    fix = -10.0 * math.log10(sum(10 ** (b / 10.0) for b in bands.values()))          # the bands add up to the total

    def sound(levels):
        return Sound(v_s, levels, "hub height", {k: [round(x + b + fix, 2) for x in levels] for k, b in bands.items()}, 1.5)
    loud, quiet = [94.0, 96.0, 99.5, 102.5, 104.5, 105.0, 105.0, 105.0], [94.0, 96.0, 99.0, 100.5, 101.0, 101.0, 101.0, 101.0]
    modes = [Mode("Normal", "normal", [table(ws, rated_kw, d) for d in densities], 3.0, 10.5, 25.0, 22.0, sound(loud)),
             Mode("Quiet 101", "noise-reduced", [table(low, 0.75 * rated_kw, d, 0.40) for d in densities], 3.0, 10.0, 20.0, 18.0, sound(quiet),
                  "Not above 20 m/s."),
             Mode("High wind", "high-wind", [Table(d, r(high), r(storm(d)), r(thrust(storm(d), high, rotor_m, d), 4)) for d in densities], 3.0, 10.5, 30.0, 27.0, None,
                  "Power is lowered from 22 m/s instead of stopping at 25 m/s.")]
    return Turbine(name, rated_kw, rotor_m, list(hubs), "nobody: invented figures", "pitch", "II", "B", {}, modes,
                   Temperature(-20.0, 45.0, [[30.0, 100.0], [40.0, 80.0], [45.0, 50.0]]), "",
                   Provenance("manufacturer-supplied" if private else "generic", "Invented for trying the program; no real turbine", "2026-12-23", "the program", "2026-12-23",
                              not private, "", "", "", "", ["Invented figures: the curves are formulas, not measurements."]))
