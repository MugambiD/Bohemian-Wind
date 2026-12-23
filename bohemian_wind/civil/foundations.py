"""The size of a gravity foundation, its concrete and steel, and how hard each position is to build on.

A round slab that thickens towards a pedestal, buried under backfill. It stands by its weight. Loads at the top of the
pedestal: V down, H sideways, M overturning. At the underside the moment is M + H x arm, the weight W = V + concrete + soil - water.

  eccentricity     e = M / W
  overturning      W R / M at least the factor set (1.5)
  contact          e at most a share of the radius R: 0.59 R leaves half the base pressed under the extreme load,
                   and R / 4 in normal operation, so that no edge lifts day after day (the kernel of a round base)
  pressure         W over Meyerhof's effective area, the part of the disc centred on the load:
                   A = 2 (R^2 arccos(e/R) - e sqrt(R^2 - e^2)),  as long as 2 sqrt(R^2 - e^2) against 2 (R - e) wide
                   at most what the soil bears: typed, or Meyerhof's formula for friction, cohesion and weight over a factor (3)
  sliding          W tan(friction under the base) / H at least the factor set (1.5)

The least diameter that passes them all is the size. When no loads are typed they come from a rough rule, said to be one:
steady thrust at rated wind, 0.5 rho A Vr^2 Ct at hub height, times a factor for gusts and dynamics.

[COMPLIANCE] A screening of size and quantity, not a design. No fatigue, reinforcement, settlement, stiffness, frost,
earthquake or soil investigation. The maker's loads and a foundation engineer decide.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import CivilError

RHO, WATER, G = 1.225, 9.81, 9.81        # kg/m3, kN/m3, m/s2
CP_ETA, CT = 0.45, 0.80                  # power taken and thrust at rated wind of a generic turbine
HEAD_KG_M2 = 28.0                        # rotor and nacelle for each m2 swept: 350 t on 126 m and 676 t on 178 m (the public 5 and 10 MW reference turbines)
TOWER = (0.3973, -1414.0)                # tower mass, kg = 0.3973 x swept area x hub height - 1414 (NREL cost and scaling model, 2006)


@dataclass
class Loads:
    moment_knm: float
    horizontal_kn: float
    vertical_kn: float
    source: str = "typed"
    normal: float = 0.5                  # moment and side load in normal operation, as a share of the extreme ones


@dataclass
class Shape:
    diameter_m: float
    depth_m: float = 3.0             # underside below the ground
    pedestal_m: float = 6.0          # diameter of the pedestal
    above_m: float = 0.2             # pedestal above the ground
    edge_m: float = 0.6              # thickness of the slab at its rim
    centre_m: float = 2.3            # and at the pedestal

    @property
    def concrete_m3(self) -> float:
        R, r = self.diameter_m / 2, min(self.pedestal_m, self.diameter_m) / 2
        cone = np.pi * (self.centre_m - self.edge_m) / 3 * (R * R + R * r + r * r)
        return float(np.pi * R * R * self.edge_m + cone + np.pi * r * r * (self.depth_m + self.above_m - self.centre_m))

    @property
    def backfill_m3(self) -> float:
        R, r = self.diameter_m / 2, min(self.pedestal_m, self.diameter_m) / 2
        return float(max(0.0, np.pi * R * R * self.depth_m - (self.concrete_m3 - np.pi * r * r * self.above_m)))

    def pit_m3(self, side: float = 1.0, room_m: float = 0.5) -> float:
        """The hole: room_m wider than the slab all round, with sloping sides."""
        r = self.diameter_m / 2 + room_m
        q = r + side * self.depth_m
        return float(np.pi * self.depth_m / 3 * (r * r + r * q + q * q))


@dataclass
class Ground:
    bearing_kpa: float | None = None      # what the soil may carry; None: from friction, cohesion and weight
    friction_deg: float = 30.0
    cohesion_kpa: float = 0.0
    weight_kn_m3: float = 18.0            # of the soil, natural (or saturated, with the water at the surface)
    water_at_surface: bool = False
    base_friction: float = 2.0 / 3.0      # friction under the base, as a share of the soil's own angle


@dataclass
class Rules:
    overturning: float = 1.5
    contact: float = 0.59                 # largest eccentricity, as a share of the radius
    bearing: float = 3.0
    sliding: float = 1.5
    concrete_kn_m3: float = 25.0


def thrust_kn(rated_mw: float, rotor_m: float) -> tuple:
    """(steady thrust at rated wind, kN, and the rated wind, m/s) of a generic turbine."""
    half = 0.5 * RHO * np.pi * rotor_m ** 2 / 4
    v = (rated_mw * 1e6 / (half * CP_ETA)) ** (1 / 3)
    return float(half * v * v * CT / 1000.0), float(v)


def rough_loads(rated_mw: float, rotor_m: float, hub_m: float, gust: float = 2.0) -> Loads:
    """Extreme loads at the foot of the tower by a rule of thumb: gust x the steady thrust at rated wind."""
    t, _ = thrust_kn(rated_mw, rotor_m)
    area = np.pi * rotor_m ** 2 / 4
    mass = HEAD_KG_M2 * area + TOWER[0] * area * hub_m + TOWER[1]
    return Loads(gust * t * hub_m, gust * t, float(mass * G / 1000.0), f"rough rule: {gust:g} x the thrust at rated wind ({t:.0f} kN)", normal=1.0 / gust)


def effective(radius: float, e: float) -> tuple:
    """(area, width, length) of the part of a round base centred on a load at the distance e from its middle."""
    if e >= radius:
        return 0.0, 0.0, 0.0
    a = 2.0 * (radius ** 2 * np.arccos(e / radius) - e * np.sqrt(radius ** 2 - e ** 2))
    b, L = 2.0 * (radius - e), 2.0 * np.sqrt(radius ** 2 - e ** 2)
    long = np.sqrt(a * L / b)
    return float(a), float(long * b / L), float(long)


def meyerhof_factors(friction_deg: float) -> tuple:
    """(Nc, Nq, N gamma)."""
    f = np.radians(friction_deg)
    nq = np.exp(np.pi * np.tan(f)) * np.tan(np.pi / 4 + f / 2) ** 2
    nc = 5.14 if friction_deg < 1e-6 else (nq - 1) / np.tan(f)
    return float(nc), float(nq), float(abs(nq - 1) * np.tan(1.4 * f))


def bearing_capacity(g: Ground, width: float, length: float, depth: float, tilt_deg: float) -> float:
    """What the soil carries before it fails, kPa: Meyerhof's formula with his factors of shape, depth and inclination (1963)."""
    f = g.friction_deg
    w = g.weight_kn_m3 - (WATER if g.water_at_surface else 0.0)
    nc, nq, ng = meyerhof_factors(f)
    kp = np.tan(np.pi / 4 + np.radians(f) / 2) ** 2
    ratio, deep = width / length, depth / width
    sc, dc = 1 + 0.2 * kp * ratio, 1 + 0.2 * np.sqrt(kp) * deep
    sq, dq = (1 + 0.1 * kp * ratio, 1 + 0.1 * np.sqrt(kp) * deep) if f >= 10 else (1.0, 1.0)
    ic = (1 - min(tilt_deg, 90.0) / 90.0) ** 2
    ig = (1 - min(tilt_deg / f, 1.0)) ** 2 if f > 0 else 0.0
    return float(g.cohesion_kpa * nc * sc * dc * ic + w * depth * nq * sq * dq * ic + 0.5 * w * width * ng * sq * dq * ig)


def check(shape: Shape, loads: Loads, ground: Ground, rules: Rules, arm_m: float | None = None) -> dict:
    """The checks of one size. arm_m: from the underside to where H acts (default: the top of the pedestal)."""
    R = shape.diameter_m / 2
    r = min(shape.pedestal_m, shape.diameter_m) / 2
    below = shape.concrete_m3 - np.pi * r * r * shape.above_m
    up = WATER * (below + shape.backfill_m3) if ground.water_at_surface else 0.0
    W = loads.vertical_kn + rules.concrete_kn_m3 * shape.concrete_m3 + ground.weight_kn_m3 * shape.backfill_m3 - up
    M = loads.moment_knm + loads.horizontal_kn * (shape.depth_m + shape.above_m if arm_m is None else arm_m)
    out = {"weight_kn": float(W), "moment_knm": float(M), "eccentricity_m": float(M / W) if W > 0 else np.inf}
    e = out["eccentricity_m"]
    area, width, length = effective(R, e)
    out.update(area_m2=area, width_m=width, length_m=length)
    out["overturning"] = float(W * R / M) if M > 0 else np.inf
    out["pressure_kpa"] = float(W / area) if area > 0 else np.inf
    tilt = float(np.degrees(np.arctan2(loads.horizontal_kn, W)))
    if ground.bearing_kpa is not None:
        out["capacity_kpa"], out["allowed_kpa"] = None, float(ground.bearing_kpa)
    else:
        q = bearing_capacity(ground, width, length, shape.depth_m, tilt) if area > 0 else 0.0
        out["capacity_kpa"], out["allowed_kpa"] = q, q / rules.bearing
    # clay that has no time to drain (friction angle 0) holds by its strength on the effective area (EN 1997-1, 6.5.3), other soil by friction
    grip = area * ground.cohesion_kpa if ground.friction_deg == 0 else W * np.tan(np.radians(ground.friction_deg * ground.base_friction))
    out["sliding"] = float(grip / loads.horizontal_kn) if loads.horizontal_kn > 0 else np.inf
    used = {"overturning": rules.overturning / out["overturning"], "contact": e / (rules.contact * R), "contact in operation": loads.normal * e / (R / 4),
            "pressure": out["pressure_kpa"] / out["allowed_kpa"] if out["allowed_kpa"] else np.inf, "sliding": rules.sliding / out["sliding"] if out["sliding"] > 0 else np.inf}
    out["used"] = {k: float(v) for k, v in used.items()}
    out["governs"] = max(used, key=used.get)
    out["passes"] = bool(max(used.values()) <= 1.0 + 1e-9)
    return out


def shaped(diameter: float, depth: float, pedestal: float) -> Shape:
    """A slab whose thickness follows its diameter: a twelfth at the pedestal and a forty-fifth at the rim, 0.4 m at least."""
    edge = max(0.4, diameter / 45.0)
    return Shape(diameter, depth, pedestal, edge_m=edge, centre_m=float(np.clip(diameter / 12.0, edge, depth)))


def size(loads: Loads, ground: Ground, rules: Rules, depth_m: float = 3.0, pedestal_m: float = 6.0, step_m: float = 0.1, most_m: float = 60.0) -> tuple:
    """(the least shape that passes, its checks)."""
    d = pedestal_m
    while d <= most_m + 1e-9:
        s = shaped(d, depth_m, pedestal_m)
        c = check(s, loads, ground, rules)
        if c["passes"]:
            return s, c
        d += step_m
    raise CivilError(f"No round foundation up to {most_m:g} m passes on this soil: it needs piles, better soil, or other loads. The last check to fail was {c['governs']}.")


# ---------- how hard a position is to build on ----------

CLASSES = {"pad_slope_pct": ((10.0, "gentle"), (20.0, "moderate"), (None, "steep")),
           "access_gradient_pct": ((8.0, "gentle"), (12.0, "moderate"), (None, "steep")),
           "road_m": ((500.0, "near"), (2000.0, "some way off"), (None, "far"))}


def class_of(key: str, value: float | None) -> str:
    """The class of one figure; "unknown" when it was not given. The figures are never added up into one score."""
    if value is None or not np.isfinite(value):
        return "unknown"
    return next(name for top, name in CLASSES[key] if top is None or value <= top)
