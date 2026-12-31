"""How the farm's output is spread over the hours of a year, from what the project itself knows.

A loss in a cable or a line grows with the square of the load, so the electrical tools need to know how many hours of a year the farm
runs at each load. A layout's typical year says it. A mast that has not measured every calendar month gives no typical year, and
until 0.8.0-dev the tools then fell back to a wind of A 8 m/s and k 2 that belongs to no project: 216 GWh a year stood beside a
layout of 306 GWh. This finds the best the project has:

  1. the layout's typical year;
  2. else every hour that was measured, each calendar month with its own weight;
  3. else, for a project without a mast, the wind climate of the project at hub height through the turbine's power curve.

2 and 3 are then weighted so that the year gives the layout's own energy. Hours of high output count a little more or a little
less, as an exponential of the output (the change of the weights that says the least beyond the energy it has to meet). No
hour's output is changed, so the farm never runs above its rated power and never below nought. A typical year that would pass
the rated power when it is brought to the layout's energy is weighted the same way.

Hours that never come up to the energy asked for cannot be weighted to it: the next of the three is taken then. Where none of
them reaches it, the nearest is used and says by how much it falls short.

It is the output that enters the cables: after the wakes and every other loss of the layout, and before its electrical loss. That loss is
what the cables, the transformers and the line are worked out for, so what the layout assumes for it is not taken off here
(energy/record.py). The year has 8,766 hours, the average year that the P50 of a layout stands for.

[COMPLIANCE] A spread over the hours for screening losses, not a forecast of any hour.
"""
from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

HOURS_P50 = 8766.0            # the annual energy of a layout is per average year
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
LEAST_HOURS = 2000            # with fewer measured hours the wind climate says more
REACHED = 1e-3                # of the capacity factor: hours that come this near to the energy of the layout have reached it


@dataclass
class Spread:
    share: np.ndarray             # output over the installed power, 0 to 1
    hours: np.ndarray             # hours a year at each; they add up to 8,766
    source: str                   # in words, for the notes and the first line of a tool
    own: bool = True              # from the project; False: a wind that somebody typed
    short: str = ""               # what has to be said where the hours do not reach the energy of the layout

    @property
    def capacity_factor(self) -> float:
        return float((self.share * self.hours).sum() / self.hours.sum())


def weighted(share: np.ndarray, weight: np.ndarray, target: float) -> np.ndarray:
    """The weights changed by exp(a x output) so that the mean output is the target. They add up to 1. A target that no weights can give, at
    or beyond the lowest or the highest output, leaves them as they were: whoever asks has to look whether it was reached (of_project)."""
    x, w = np.asarray(share, dtype=float), np.asarray(weight, dtype=float)
    w = w / w.sum()
    if not x.min() < target < x.max():
        return w

    def mean(a):
        e = w * np.exp(a * (x - x.max() if a > 0 else x - x.min()))
        return float((e * x).sum() / e.sum()), e / e.sum()
    lo, hi = -60.0, 60.0
    for _ in range(80):
        a = 0.5 * (lo + hi)
        if mean(a)[0] < target:
            lo = a
        else:
            hi = a
    return mean(0.5 * (lo + hi))[1]


def _typical(f: Path, mw: float, cf: float) -> Spread | None:
    with open(f, encoding="utf-8-sig", newline="") as fh:
        x = np.array([float(r["net_mw"]) for r in csv.DictReader(fh)]) / mw
    if len(x) < 8000 or not x.mean() > 0:
        return None
    y, w, text = np.clip(x * cf / x.mean(), 0, 1), np.ones(len(x)), "the layout's typical year, hour by hour"
    if abs(float(y.mean()) - cf) > REACHED * cf:                             # hours at the rated power cannot give more
        w, text = weighted(y, w, cf), text + "; its hours of high output count a little more, because no hour can pass the rated power"
    return Spread(y, HOURS_P50 * w / w.sum(), text)


def _measured(f: Path, mw: float, cf: float, upon: float) -> Spread | None:
    """upon: the output that enters the cables over the net output in the file."""
    months, x = [], []
    with open(f, encoding="utf-8-sig", newline="") as fh:
        for r in csv.DictReader(fh):
            if r.get("net_mw"):
                months.append(int(r["time_logger"][5:7]))
                x.append(float(r["net_mw"]))
    if len(x) < LEAST_HOURS:
        return None
    m, x = np.array(months), np.clip(np.array(x) * upon / mw, 0, 1)
    days = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], dtype=float)
    n = np.bincount(m, minlength=13)[1:]
    w = (days / np.maximum(n, 1))[m - 1]
    gone = [MONTHS[i] for i in range(12) if not n[i]]
    text = f"the {len(x):,} hours of output that the mast measured, weighted to the year's energy of the layout" + (
        f"; no hour of {' and '.join(gone) if len(gone) < 3 else str(len(gone)) + ' calendar months'} was measured, so the other months stand for {'it' if len(gone) == 1 else 'them'}" if gone else "")
    return Spread(x, HOURS_P50 * weighted(x, w, cf), text)


def _climate(project, lay: dict, cf: float) -> Spread:
    """A Weibull wind with the mean speed at the turbines and the shape of the project's own climate, through the turbine's curve."""
    from ..project import ProjectError  # noqa: PLC0415
    from . import EnergyError  # noqa: PLC0415
    from .turbine import RHO_SCALE_HEIGHT, generic_model  # noqa: PLC0415
    k, u = _shape(project.climate()), float(np.mean([q["free_ws"] for q in lay["positions"]]))
    a, v = u / math.gamma(1.0 + 1.0 / k), np.arange(0.05, 25.0, 0.1)
    p = np.exp(-(((v - 0.05) / a) ** k)) - np.exp(-(((v + 0.05) / a) ** k))
    curve = "the turbine's power curve"
    try:
        t = project.turbine()
        rho = 1.225 * math.exp(-(float(lay["positions"][0].get("ground_elev_m") or 0.0) + t.hub_m) / RHO_SCALE_HEIGHT)
        out = np.asarray(generic_model(t, rho, 0.1).power(v), dtype=float) / (1000.0 * t.rated_kw)
    except (ProjectError, EnergyError, ImportError, KeyError):
        out, curve = np.where(v < 3.0, 0.0, np.minimum(1.0, (v ** 3 - 27.0) / (12.0 ** 3 - 27.0))), "a plain power curve"
    out = np.append(np.clip(out, 0, 1), 0.0)                                 # above cut-out: no output
    p = np.append(p, max(0.0, 1.0 - p.sum()))
    out = out * min(1.0, max(0.5, cf / max(float((out * p).sum()), 1e-9)))   # the wakes and the other losses take their share of every hour
    return Spread(out, HOURS_P50 * weighted(out, p, cf), f"the project's own wind climate at hub height ({u:.1f} m/s, k {k:.1f}) through {curve}, weighted to the year's energy of the layout")


def _shape(c: dict) -> float:
    """The Weibull shape with the same spread about the mean as all the sectors together."""
    from ..climate import sector_arrays  # noqa: PLC0415
    _, f, a, k = sector_arrays(c)
    g = np.vectorize(math.gamma)
    want = float((f * a ** 2 * g(1 + 2 / k)).sum()) / float((f * a * g(1 + 1 / k)).sum()) ** 2
    lo, hi = 0.8, 8.0
    for _ in range(60):
        q = 0.5 * (lo + hi)
        lo, hi = (q, hi) if math.gamma(1 + 2 / q) / math.gamma(1 + 1 / q) ** 2 > want else (lo, q)
    return 0.5 * (lo + hi)


def of_project(project) -> Spread:
    """The spread of what a project's layout feeds into its cables. ValueError when the project has no layout, or nothing to spread it by."""
    from . import record  # noqa: PLC0415
    lay = project.result("layout")
    if not lay:
        raise ValueError("The project has no layout yet: run Layout and energy first.")
    mw, h, enters = float(lay["capacity_mw"]), lay.get("hourly") or {}, record.into_the_cables(lay)
    cf = enters * 1000.0 / HOURS_P50 / mw
    typical, measured = (project.folder / str(h.get(k) or "none") for k in ("typical_csv", "measured_csv"))
    ways = (lambda: _typical(typical, mw, cf) if typical.is_file() else None, lambda: _measured(measured, mw, cf, enters / float(lay["p50_gwh"])) if measured.is_file() else None,
            lambda: _climate(project, lay, cf))
    best = None
    for way in ways:
        got = way()
        if got is None:
            continue
        off = abs(got.capacity_factor - cf)
        if off <= REACHED * cf:
            return got
        if best is None or off < best[0]:
            best = (off, got)
    got = best[1]
    got.short = (f"The hours of this project give {100 * got.capacity_factor:.1f} % of its full output over the year, and the energy of its layout asks for {100 * cf:.1f} %. No hour can pass the rated power, so the two "
                 "cannot be brought together, and every loss over the year rests on the hours as they are. Check the power of the turbines, the losses and the wind of the layout.")
    return got
