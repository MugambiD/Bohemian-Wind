"""From the substation to the grid: transformers, the line, their losses, and what they leave for reactive power.

The chain is: collector busbar - transformers side by side - line - point of connection, where the grid holds the voltage. All
of it is referred to the voltage of the line and solved by the load flow of flow.py.

  transformer   series impedance uk Un^2 / Sn, iron as a shunt P0 (split between its two sides); the smallest rating that
                carries the farm, less 1 % for each degree of the yearly mean air above 20 C
  line          resistance at working temperature, reactance 2 pi f 2e-7 ln(GMD / GMR), capacitance 2 pi e0 / ln(GMD / r);
                as a pi circuit corrected for its length (hyperbolic functions)
  limits        thermal: the current of the conductor in hot, slow air (rating.py)
                natural load: SIL = V^2 / Zc
                by voltage: the power whose flow moves the voltage by a set share, at unity power factor
                by angle: V^2 sin(angle) / (Zc sin(beta l)), a stand-in for stability that only a grid study can give
  reactive      what the point of connection receives with the turbines at unity, and what must be added at the busbar to reach
                a power factor there, both ways

[COMPLIANCE] A comparison of connections, not a grid study. The capacity of the grid, short circuit, protection, stability,
harmonics, flicker and the rules of the grid code are left out, and any of them can rule a connection out."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import ElectricalError, flow, rating

E0 = 8.854e-12
RATINGS_MVA = (6.3, 8, 10, 12.5, 16, 20, 25, 31.5, 40, 50, 63, 80, 100, 125, 160, 200, 250, 315, 400)      # the preferred steps of transformer sizes


# ---------- lines ----------

@dataclass(frozen=True)
class Conductor:
    """One bare conductor of a phase."""
    name: str
    r20: float                   # ohm/km at 20 C
    diameter_mm: float
    gmr: float = 0.809           # geometric mean radius over the radius (26/7 aluminium on steel)


@dataclass(frozen=True)
class Circuit:
    """A line or cable circuit as the load flow sees it: ohm/km, nF/km and A for one circuit."""
    name: str
    r: float
    x: float
    c: float
    amps: float


def acsr(aluminium_mm2: float) -> Conductor:
    """An aluminium conductor on a steel core worked out from its aluminium area: no product."""
    return Conductor(f"{aluminium_mm2:g} mm² aluminium on steel (example)", 28.9 / aluminium_mm2, float(np.sqrt(4 * 1.16 * aluminium_mm2 / np.pi / 0.757)))


def spacing_for(kv: float) -> float:
    """A working distance between phases, m: 1.2 m and 3.1 m more for each 100 kV."""
    return 1.2 + 0.031 * kv


def overhead(cond: Conductor, spacing_m: float, *, bundle: int = 1, bundle_m: float = 0.4, hz: float = 50.0, tc: float = 75.0, air_c: float = 40.0, wind_ms: float = 0.6,
             sun_w_m2: float = 1000.0) -> Circuit:
    """Constants and rating of an overhead circuit. spacing_m: geometric mean distance between the phases."""
    r = cond.diameter_mm / 2000.0
    if bundle > 1:                                                    # conductors on a circle
        big = bundle_m / (2 * np.sin(np.pi / bundle))
        eq = lambda q: (bundle * q * big ** (bundle - 1)) ** (1 / bundle)      # noqa: E731
    else:
        eq = lambda q: q      # noqa: E731
    hot = cond.r20 * (1 + 0.00403 * (tc - 20.0))
    amps = bundle * float(rating.ampacity(tc, air_c, wind_ms, cond.diameter_mm, hot, sun_w_m2=sun_w_m2))
    return Circuit(cond.name + (f", {bundle} a phase" if bundle > 1 else ""), hot / bundle, float(2 * np.pi * hz * 2e-4 * np.log(spacing_m / eq(cond.gmr * r))),
                   float(2 * np.pi * E0 / np.log(spacing_m / eq(r)) * 1e12), amps)


def pi(circuit: Circuit, km: float, circuits: int = 1, hz: float = 50.0) -> tuple:
    """(series impedance in ohm, shunt admittance in siemens) of the whole line, corrected for its length."""
    z = complex(circuit.r, circuit.x) / circuits
    y = 1j * 2 * np.pi * hz * circuit.c * 1e-9 * circuits
    if km <= 0 or abs(y) == 0:
        return z * km, y * km
    g = np.sqrt(z * y) * km
    return complex(z * km * np.sinh(g) / g), complex(y * km * np.tanh(g / 2) / (g / 2))


def limits(circuit: Circuit, km: float, kv: float, circuits: int = 1, hz: float = 50.0, voltage_pct: float = 5.0, angle_deg: float = 30.0) -> dict:
    """What caps the power of a line, MW: heat, voltage and angle, beside its natural load."""
    w = 2 * np.pi * hz
    c = circuit.c * 1e-9
    zc = np.sqrt(circuit.x / (w * c)) / circuits
    beta = np.sqrt(circuit.x * w * c) * km
    out = {"thermal_mva": float(np.sqrt(3) * kv * circuit.amps * circuits / 1000.0), "sil_mw": float(kv * kv / zc),
           "angle_mw": float(kv * kv * np.sin(np.radians(angle_deg)) / (zc * np.sin(beta))) if 0 < beta < np.pi / 2 else np.inf}
    z, y = pi(circuit, km, circuits, hz)
    if km <= 0:
        return {**out, "voltage_mw": np.inf}
    net = flow.Branches(np.array([0]), np.array([z.real]), np.array([z.imag]), np.array([y.imag]))
    base = float(flow.solve(net, [0.0], [0.0], kv)["v_kv"][1, 0])       # the empty line's own rise is not the load's doing
    lo, hi = 0.0, 4.0 * out["thermal_mva"]

    def moved(p: float) -> bool:
        try:
            return abs(float(flow.solve(net, [p], [0.0], kv)["v_kv"][1, 0]) - base) > voltage_pct / 100.0 * kv
        except ElectricalError:
            return True
    if not moved(hi):
        return {**out, "voltage_mw": np.inf}
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if moved(mid) else (mid, hi)
    return {**out, "voltage_mw": float(lo)}


# ---------- transformers ----------

@dataclass(frozen=True)
class Transformer:
    mva: float
    iron_kw: float               # losses with no load
    copper_kw: float             # losses at its rating
    uk_pct: float = 12.0
    i0_pct: float = 0.06


def example_transformer(mva: float) -> Transformer:
    """Losses that grow with the rating as in the open standard types of pandapower (25, 40 and 63 MVA, 110/20 kV): 14 and 102 kW at
    25 MVA."""
    return Transformer(mva, 14.0 * (mva / 25.0) ** 0.49, 102.0 * (mva / 25.0) ** 0.74)


def rating_for(mva: float, count: int, air_c: float = 25.0, overload_pct: float = 0.0) -> float:
    """The smallest preferred rating with which `count` transformers carry this, in this yearly mean air."""
    keep = temperature_factor(air_c) * (1 + overload_pct / 100.0)
    for r in RATINGS_MVA:
        if count * r * keep >= mva - 1e-9:
            return float(r)
    raise ElectricalError(f"{count} transformer(s) of {RATINGS_MVA[-1]:g} MVA do not carry {mva:,.0f} MVA: take more of them.")


def temperature_factor(air_c: float) -> float:
    """Share of its rating a transformer may carry all year: 1 % less for each degree of the yearly mean above 20 C."""
    return float(np.clip(1.0 - 0.01 * (air_c - 20.0), 0.5, 1.2))


# ---------- the whole connection ----------

@dataclass
class Connection:
    name: str
    kv: float
    km: float
    circuit: Circuit
    circuits: int
    transformer: Transformer
    count: int
    grid_pu: float = 1.0

    def net(self, hz: float) -> flow.Branches:
        """Node 1: the substation's busbar at the line. Node 2: the collector busbar, referred to the line's voltage."""
        z, y = pi(self.circuit, self.km, self.circuits, hz)
        t = self.transformer
        base = self.kv ** 2 / t.mva
        rt = t.copper_kw / 1000.0 / t.mva * base
        xt = np.sqrt(max((t.uk_pct / 100.0 * base) ** 2 - rt ** 2, 0.0))
        p0, s0 = t.iron_kw / 1000.0, t.i0_pct / 100.0 * t.mva
        iron = self.count * complex(p0, -np.sqrt(max(s0 ** 2 - p0 ** 2, 0.0))) / self.kv ** 2
        r = np.array([z.real if self.km > 0 else 1e-9, rt / self.count])
        x = np.array([z.imag if self.km > 0 else 1e-9, xt / self.count])
        return flow.Branches(np.array([0, 1]), r, x, np.array([y.imag, 0.0]), np.array([0.0, iron / 2, iron / 2]))

    def solve(self, p_mw, q_mvar, hz: float = 50.0) -> dict:
        p, q = np.atleast_1d(np.asarray(p_mw, dtype=float)), np.atleast_1d(np.asarray(q_mvar, dtype=float))
        f = flow.solve(self.net(hz), np.vstack([np.zeros_like(p), p]), np.vstack([np.zeros_like(q), q + 0 * p]), self.kv * self.grid_pu)
        got = f["to_grid"]
        line, copper = f["loss_mw"][0], f["loss_mw"][1]
        return {"p": got.real, "q": got.imag, "line_mw": line, "copper_mw": copper, "iron_mw": p - got.real - line - copper, "amps": f["amps"][0] / self.circuits, "v_line_pu": f["v_kv"][1] / self.kv,
                "v_bus_pu": f["v_kv"][2] / self.kv, "transformer_load": f["amps"][1] * np.sqrt(3) * self.kv / 1000.0 / (self.count * self.transformer.mva)}

    def reactive_for(self, p_mw: float, q_target: float, hz: float = 50.0, q0: float = 0.0) -> float:
        """Mvar to add at the collector busbar, beside q0 already there, for q_target at the point of connection."""
        a, b = 0.0, 1.0
        fa = self.solve(p_mw, q0 + a, hz)["q"][0] - q_target
        for _ in range(40):
            fb = self.solve(p_mw, q0 + b, hz)["q"][0] - q_target
            if abs(fb) < 1e-7 or abs(fb - fa) < 1e-14:
                break
            a, b, fa = b, b - fb * (b - a) / (fb - fa), fb
        return float(b)


def year(c: Connection, farm_mw: float, duration: flow.Duration, q_share: float = 0.0, q_idle: float = 0.0, hz: float = 50.0, cap_mw: float | None = None) -> dict:
    """Losses, energy delivered and energy held back over a year. q_share: Mvar of the farm for each MW; q_idle: Mvar the collector
    cables make. cap_mw: the most that may be sent into the transformers."""
    p = duration.share * farm_mw
    sent = p if cap_mw is None else np.minimum(p, cap_mw)
    s = c.solve(sent, q_idle + q_share * sent, hz)
    h = duration.hours
    total = lambda v: float((v * h).sum())      # noqa: E731
    return {"made_mwh": total(p), "held_back_mwh": total(p - sent), "delivered_mwh": total(s["p"]), "line_mwh": total(s["line_mw"]), "copper_mwh": total(s["copper_mw"]), "iron_mwh": total(s["iron_mw"])}


def reactive_need(c: Connection, farm_mw: float, pf: float, q_idle: float = 0.0, own_mvar: float = 0.0, hz: float = 50.0) -> dict:
    """Reactive power at the point of connection, and what must be added at the busbar for a power factor there, both ways.
    own_mvar: what the turbines can make or take at full load."""
    full, none = c.solve(farm_mw, q_idle, hz), c.solve(0.0, q_idle, hz)
    want = float(full["p"][0]) * np.tan(np.arccos(pf))
    give, take = c.reactive_for(farm_mw, want, hz, q_idle), c.reactive_for(farm_mw, -want, hz, q_idle)
    return {"q_full": float(full["q"][0]), "q_none": float(none["q"][0]), "want": float(want), "give": give, "take": take, "idle": c.reactive_for(0.0, 0.0, hz, q_idle),
            "short_give": float(max(0.0, give - own_mvar)), "short_take": float(max(0.0, -take - own_mvar))}


def most_power(c: Connection, farm_mw: float, allowed: float, pf: float = 1.0, q_idle: float = 0.0, hz: float = 50.0) -> tuple:
    """(MW the connection carries without passing the rating of the line or `allowed` times that of the transformers, which of
    them stops it or nothing). pf: room is kept for the reactive power of this power factor."""
    def stop(p: float) -> str:
        try:
            s = c.solve(p, q_idle, hz)
        except ElectricalError:
            return "the voltage"
        return "the line" if s["amps"][0] > pf * c.circuit.amps * (1 + 1e-9) else "the transformers" if s["transformer_load"][0] > pf * allowed * (1 + 1e-9) else ""
    why = stop(farm_mw)
    if not why:
        return float(farm_mw), ""
    lo, hi = 0.0, float(farm_mw)
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if not stop(mid) else (lo, mid)
    return float(lo), stop(hi) or why
