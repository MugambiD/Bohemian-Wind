"""What an overhead conductor may carry in the weather of the hour.

Heat in equals heat out for a bare round conductor, in W a metre (the steady-state balance of IEEE Std 738, in SI units):

  I^2 R(Tc) + sun = wind + radiation
  radiation   17.8 D e ((Tc + 273) / 100)^4 - ((Ta + 273) / 100)^4)
  sun         absorptivity x irradiance x D
  wind        the largest of three: still air 3.645 rho^0.5 D^0.75 (Tc - Ta)^1.25, and for the Reynolds number N = D rho V / mu
              K (1.01 + 1.35 N^0.52) k (Tc - Ta)  and  K 0.754 N^0.6 k (Tc - Ta), K for the angle between wind and line

rho, mu and k are those of air at the mean of the conductor's and the air's temperature.

[COMPLIANCE] The rating of one plain conductor. Sag, joints, clearances, breakers and transformers can bind before it, and one
weather record does not hold along a whole line."""
from __future__ import annotations

import numpy as np


def air(film_c, height_m: float = 0.0) -> tuple:
    """(density, viscosity, conductivity) of air at this temperature."""
    t = np.asarray(film_c, dtype=float)
    rho = (1.293 - 1.525e-4 * height_m + 6.379e-9 * height_m ** 2) / (1 + 0.00367 * t)
    return rho, 1.458e-6 * (t + 273.0) ** 1.5 / (t + 383.4), 2.424e-2 + 7.477e-5 * t - 4.407e-9 * t ** 2


def losses(tc, ta, wind_ms, diameter_mm: float, *, angle_deg=90.0, emissivity: float = 0.8, height_m: float = 0.0) -> tuple:
    """(wind and still-air cooling, radiation), W/m, of a conductor at tc in air at ta."""
    tc, ta, v = (np.asarray(q, dtype=float) for q in (tc, ta, wind_ms))
    d = diameter_mm / 1000.0
    dt = np.maximum(tc - ta, 0.0)
    rho, mu, k = air((tc + ta) / 2, height_m)
    still = 3.645 * rho ** 0.5 * d ** 0.75 * dt ** 1.25
    n = d * rho * np.maximum(v, 0.0) / mu
    f = np.radians(np.asarray(angle_deg, dtype=float))
    turn = 1.194 - np.cos(f) + 0.194 * np.cos(2 * f) + 0.368 * np.sin(2 * f)
    slow, fast = turn * (1.01 + 1.35 * n ** 0.52) * k * dt, turn * 0.754 * n ** 0.6 * k * dt
    cool = np.where(v > 0, np.maximum(np.maximum(slow, fast), still), still)
    return cool, 17.8 * d * emissivity * (((tc + 273) / 100) ** 4 - ((ta + 273) / 100) ** 4)


def ampacity(tc: float, ta, wind_ms, diameter_mm: float, r_ohm_per_km: float, *, sun_w_m2=1000.0, angle_deg=90.0, emissivity: float = 0.8,
             absorptivity: float = 0.8, height_m: float = 0.0) -> np.ndarray:
    """Current in A that holds the conductor at tc. r_ohm_per_km: its resistance at tc."""
    c, r = losses(tc, ta, wind_ms, diameter_mm, angle_deg=angle_deg, emissivity=emissivity, height_m=height_m)
    sun = absorptivity * np.asarray(sun_w_m2, dtype=float) * diameter_mm / 1000.0
    return np.sqrt(np.maximum(c + r - sun, 0.0) / (r_ohm_per_km / 1000.0))
