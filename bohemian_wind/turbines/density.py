"""A turbine's power curve in the air of the site.

Thin air carries less energy, so a curve stated for 1.225 kg/m³ is too good for a warm or high site. Three ways to the
site's curve, the best first:

1. Tables of the maker for several air densities: read between the two nearest, straight in density at each wind speed.
   Below rated power, power goes with density at a given speed, so a straight line is right there; near rated it stays
   between two real curves and so cannot overshoot.
2. One table, pitch-regulated turbine: every wind speed of the table is moved so that density x speed cubed stays the same,
       v_site = v_table x (density_table / density_site) ^ (1/3)
   with the power kept. This is the usual scaling of the power-performance standard (IEC 61400-12-1). The power
   coefficient stays what it was, and the highest power does too.
3. The same with a larger exponent near rated power, after Svenningsen (2010, EMD): 1/3 up to 7.5 m/s, rising in a
   straight line to 2/3 from 12.5 m/s. It gives less than the plain scaling in thin air near rated power. The two speeds
   were chosen for turbines that reach rated power at 12 to 13 m/s, and it is not always the closer of the two: compare()
   sets both against the maker's own tables where there are any.
For a stall-regulated turbine the power itself goes with density at every wind speed.

Outside the densities of the tables, the nearest table is scaled (2 or 3) and the result says how far it was carried.

[COMPLIANCE] A calculated curve is not a warranted one. Ask the maker for the curve at the site's air density.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from .. import models as _models
from . import TurbineError
from .definition import RHO0, Mode, Table, Turbine, cp_of

METHODS = {"iec": "wind speeds x (density ratio) ^ 1/3 (IEC 61400-12-1)", "refined": "the same with a larger exponent near rated (Svenningsen 2010)"}
LOW, HIGH = 7.5, 12.5         # m/s: where the refined exponent leaves 1/3 and where it reaches 2/3
SAME = 0.0005                 # kg/m3: closer than this is the same density
FAR = 0.15                    # kg/m3: a table carried further than this is called out
EPS = 1e-6


@dataclass
class Curve:
    """The curve of one mode in the site's air, from cut-in to cut-out; zero outside."""
    ws: np.ndarray
    power_kw: np.ndarray
    ct: np.ndarray | None
    rho: float
    how: str = ""
    notes: list = field(default_factory=list)

    @property
    def cut_in(self) -> float:
        return float(self.ws[0])

    @property
    def cut_out(self) -> float:
        return float(self.ws[-1])

    def power(self, v):
        return np.interp(np.asarray(v, float), self.ws, self.power_kw, left=0.0, right=0.0)

    def thrust(self, v):
        if self.ct is None:
            raise TurbineError("This curve has no thrust coefficients.")
        return np.interp(np.asarray(v, float), self.ws, self.ct, left=0.0, right=0.0)

    @property
    def rated_ws(self) -> float:
        """The lowest wind speed with 99 % of the highest power."""
        return float(np.interp(0.99 * self.power_kw.max(), np.maximum.accumulate(self.power_kw) + np.arange(len(self.ws)) * 1e-9, self.ws))


def exponent(ws, method: str = "iec"):
    if method not in METHODS:
        raise TurbineError(f"The density method {method!r} is not known: {' or '.join(METHODS)}.")
    ws = np.asarray(ws, float)
    return np.full(ws.shape, 1.0 / 3.0) if method == "iec" else 1.0 / 3.0 + np.clip((ws - LOW) / (HIGH - LOW), 0.0, 1.0) / 3.0


def _within(ws, p, ct, lo: float, hi: float) -> tuple:
    """A curve cut to its cut-in and cut-out. Between cut-in and the first point the power goes with the speed cubed;
    after the last point it is kept."""
    ws, p = np.asarray(ws, float), np.asarray(p, float)
    if lo < ws[0]:
        ws, p = np.r_[lo, ws], np.r_[p[0] * (lo / ws[0]) ** 3 if ws[0] > 0 else p[0], p]
        ct = None if ct is None else np.r_[ct[0], ct]
    if hi > ws[-1]:
        ws, p = np.r_[ws, hi], np.r_[p, p[-1]]
        ct = None if ct is None else np.r_[ct, ct[-1]]
    grid = np.r_[lo, ws[(ws > lo + EPS) & (ws < hi - EPS)], hi]
    return grid, np.maximum(np.interp(grid, ws, p), 0.0), None if ct is None else np.interp(grid, ws, ct)


def scaled(tab: Table, rho: float, method: str = "iec", regulation: str = "pitch") -> tuple:
    """(wind speeds, power kW, thrust coefficient) of one table carried to another density, before cut-in and cut-out."""
    ws, p, ct = tab.arrays()
    r = tab.air_density / rho
    if regulation == "stall":
        return ws, p / r, ct
    return ws * r ** exponent(ws, method), p, ct


def _ends(m: Mode) -> tuple:
    first = min((float(v) for t in m.tables for v, p in zip(t.ws, t.power_kw) if p > 0), default=0.0)
    return m.cut_in if m.cut_in is not None else first, m.cut_out if m.cut_out is not None else max(float(t.ws[-1]) for t in m.tables)


def at_density(t: Turbine, rho: float, mode: str = "", method: str = "iec", only: float | None = None) -> Curve:
    """The curve of a mode at the site's air density. only: work from this one table's density, as if it were the only one."""
    exponent([0.0], method)
    if not 0.5 <= rho <= 1.5:
        raise TurbineError(f"An air density of {rho:g} kg/m³ is outside 0.5 to 1.5.")
    m = t.mode(mode)
    tabs = sorted((x for x in m.tables if x.air_density is not None and (only is None or abs(x.air_density - only) < SAME)), key=lambda x: x.air_density)
    if not tabs:
        raise TurbineError(f"{t.name}, {m.name}: no table states " + ("its air density." if only is None else f"an air density of {only:g} kg/m³."))
    lo, hi = _ends(m)
    near = min(tabs, key=lambda x: abs(x.air_density - rho))
    notes = []
    if abs(near.air_density - rho) < SAME:
        ws, p, ct = near.arrays()
        how = f"the table for {near.air_density:g} kg/m³ as it stands"
    elif tabs[0].air_density < rho < tabs[-1].air_density:
        a = max((x for x in tabs if x.air_density < rho), key=lambda x: x.air_density)
        b = min((x for x in tabs if x.air_density > rho), key=lambda x: x.air_density)
        w = (rho - a.air_density) / (b.air_density - a.air_density)
        ws = np.union1d(a.ws, b.ws)
        (_, pa, ca), (_, pb, cb) = a.arrays(), b.arrays()
        p = (1 - w) * np.interp(ws, a.ws, pa) + w * np.interp(ws, b.ws, pb)
        ct = None if ca is None or cb is None else (1 - w) * np.interp(ws, a.ws, ca) + w * np.interp(ws, b.ws, cb)
        how = f"read between the tables for {a.air_density:g} and {b.air_density:g} kg/m³"
    else:
        ws, p, ct = scaled(near, rho, method, t.regulation)
        how = (f"the table for {near.air_density:g} kg/m³, power x density ratio (stall-regulated)" if t.regulation == "stall" else
               f"the table for {near.air_density:g} kg/m³, {METHODS[method]}")
        off = abs(near.air_density - rho)
        if off > FAR:
            notes.append(f"The curve was carried {off:.2f} kg/m³ from the density it is stated for, to {rho:.3f}: ask the maker for a table nearer the site's air.")
    return Curve(*_within(ws, p, ct, lo, hi), float(rho), how, notes)


def verify(t: Turbine, tab: Table, rho: float, method: str = "iec") -> dict:
    """What a scaling must keep: the highest power (no overshoot) and, for the plain scaling, the power coefficient."""
    ws, p, _ = scaled(tab, rho, method, t.regulation)
    w0 = np.asarray(tab.ws, float)
    cp0, cp1 = cp_of(tab.power_kw, w0, t.area, tab.air_density), cp_of(p, ws, t.area, rho)
    below = (np.asarray(tab.power_kw) > 0) & (np.asarray(tab.power_kw) < 0.9 * max(tab.power_kw))
    return {"overshoot_kw": float(max(0.0, p.max() - max(tab.power_kw))), "highest_cp_before": float(cp0.max()), "highest_cp_after": float(cp1.max()),
            "cp_change_below_rated": float(np.abs(cp1[below] - cp0[below]).max()) if below.any() else 0.0, "speeds_rise": bool((np.diff(ws) > 0).all())}


def compare(t: Turbine, rho: float, f, A, k, mode: str = "") -> dict:
    """The year's energy of one turbine by every way there is to the site's density, on one wind climate, and how well each
    scaling finds the maker's own tables."""
    from .energy import gross_mwh  # noqa: PLC0415
    m = t.mode(mode)
    dens = sorted(x.air_density for x in m.tables if x.air_density is not None)
    if not dens:
        raise TurbineError(f"{t.name}, {m.name}: no table states its air density.")
    base = min(dens, key=lambda d: abs(d - RHO0))
    ways = {}
    if len(dens) > 1 and dens[0] - SAME <= rho <= dens[-1] + SAME:
        ways["tables"] = at_density(t, rho, mode)
    for method in ("iec", "refined"):
        ways[method] = at_density(t, rho, mode, method, only=base)
    plain = at_density(t, base, mode, only=base)
    rows = [{"way": key, "how": c.how, "mwh": gross_mwh(c, f, A, k)} for key, c in ways.items()]
    rows.append({"way": "none", "how": f"no correction: the table for {base:g} kg/m³ used as it stands", "mwh": gross_mwh(plain, f, A, k)})
    best = rows[0]["mwh"]
    for r in rows:
        r["against_first_pct"] = 100.0 * (r["mwh"] / best - 1.0) if best > 0 else 0.0
    found = []
    for d in dens:                                              # each other table of the maker, predicted from the base table
        if abs(d - base) < SAME:
            continue
        real = at_density(t, d, mode, only=d)
        e = gross_mwh(real, f, A, k)
        for method in ("iec", "refined"):
            c = at_density(t, d, mode, method, only=base)
            v = np.arange(0.0, max(real.cut_out, c.cut_out), 0.1)
            diff = c.power(v) - real.power(v)
            i = int(np.argmax(np.abs(diff)))
            found.append({"density": d, "from": base, "method": method, "energy_error_pct": 100.0 * (gross_mwh(c, f, A, k) / e - 1.0) if e > 0 else 0.0,
                          "largest_kw": float(diff[i]), "at_ms": float(v[i])})
    return {"rho": float(rho), "base": base, "ways": rows, "curves": ways, "against_tables": found, "checks": verify(t, next(x for x in m.tables if x.air_density == base), rho)}


for _key, _name, _method, _assume, _default in (
        ("iec", "Power curve in the site's air: wind speed scaling", "A maker's table is read between two densities where there are two; else every wind speed of the table is moved by the cube "
         "root of the density ratio and the power is kept (pitch-regulated), or the power goes with density (stall-regulated).",
         "The power depends on density x speed cubed alone. Turbulence, shear and the turbine's own control at low density are left out.", True),
        ("refined", "Power curve in the site's air: larger exponent near rated (Svenningsen 2010)", "As the wind speed scaling, with the exponent rising from 1/3 at 7.5 m/s to 2/3 at 12.5 m/s.",
         "The two wind speeds were chosen for turbines rated at 12 to 13 m/s. It is not always closer to a maker's own tables than the plain scaling.", False)):
    _models.register(_models.Model(
        _key, "density", _name, _method, "The turbine's power and thrust table with its air density, and the site's air density.", _assume, "At once.", "MIT (part of Bohemian Wind)",
        "bohemian_wind/turbines/density.py", label="Calculation-verified", evidence_ref="docs/methods/air-density-power-curve.md",
        evidence="A curve that depends on density x speed cubed alone, for which the answer is exact, and PyWake's own density scaling." if _key == "iec" else
        "The published exponents at and between the two wind speeds, by hand.", default=_default, version=lambda: "1"))
