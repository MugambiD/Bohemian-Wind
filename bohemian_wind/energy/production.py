"""When and from where a wind farm produces: its output by month and hour of the day, by month, and by wind direction.

Everything is a sum over the records of the farm's output (energy/series.py), and every table closes: its parts add to the
energy of the records, to the last digit the file holds. What cannot be placed (a record with no direction) has a row of
its own and is not spread over the others.

By turbine, the direction comes from the layout's own wake calculation, run again on the project's wind and summed by
direction in place of all at once.

[COMPLIANCE] Tables of a developer's estimate for a generic turbine. Not an accredited or bankable assessment, and not for
financing decisions.
"""
from __future__ import annotations

import warnings

import numpy as np

from . import EnergyError
from .series import MONTH_DAYS, MONTHS, Series

MONTH_SHARE = 0.70                       # a measured month counts towards a range with this share of its hours


def _timed(s: Series) -> np.ndarray:
    if s.month is None or s.hour is None:
        raise EnergyError(f"{s.name or 'The series'} has no month and hour of its records, and is not a year of 8,760 hours: it cannot be put on a calendar.")
    return np.isfinite(s.mw)


def month_by_hour(s: Series) -> dict:
    """{"mw": mean output [month, hour], "records": how many stand behind each, "mwh": their energy}. The energy adds to
    the energy of the series."""
    ok = _timed(s)
    at = (s.month[ok].astype(int) - 1) * 24 + s.hour[ok].astype(int)
    n = np.bincount(at, minlength=288).reshape(12, 24)
    total = np.bincount(at, weights=s.mw[ok], minlength=288).reshape(12, 24)
    with np.errstate(invalid="ignore"):
        return {"mw": np.where(n > 0, total / np.maximum(n, 1), np.nan), "records": n, "mwh": total * s.step_h}


def monthly(s: Series, capacity_mw: float) -> list:
    """For each calendar month: energy of its records, capacity factor, and how far its days differ (the output of the day
    passed on nine days of ten, and on one of ten)."""
    ok = _timed(s)
    out = []
    per_day = int(round(24 / s.step_h))
    for m in range(1, 13):
        x = s.mw[ok & (s.month == m)]
        e = float(x.sum() * s.step_h)
        whole = s.mw[s.month == m]
        days = whole[:len(whole) // per_day * per_day].reshape(-1, per_day).mean(axis=1) if len(whole) >= per_day else np.array([])
        days = days[np.isfinite(days)] / capacity_mw
        out.append({"month": MONTHS[m - 1], "gwh": e / 1000.0, "records": int(len(x)), "capacity_factor": float(x.mean() / capacity_mw) if len(x) else None,
                    "poor_day": float(np.quantile(days, 0.1)) if len(days) >= 20 else None, "good_day": float(np.quantile(days, 0.9)) if len(days) >= 20 else None})
    return out


def month_ranges(s: Series, capacity_mw: float) -> list:
    """From a series of real months: for each calendar month, the capacity factor of each year it was measured in (with at
    least MONTH_SHARE of its hours), the lowest and the highest."""
    ok = _timed(s)
    if s.year is None:
        raise EnergyError(f"{s.name or 'The series'} has no dates: a range over the years needs the measured hours.")
    out = []
    for m in range(1, 13):
        got = {}
        for y in np.unique(s.year):
            k = ok & (s.month == m) & (s.year == y)
            if k.sum() * s.step_h >= MONTH_SHARE * MONTH_DAYS[m - 1] * 24:
                got[int(y)] = float(s.mw[k].mean() / capacity_mw)
        out.append({"month": MONTHS[m - 1], "years": got, "low": min(got.values()) if got else None, "high": max(got.values()) if got else None})
    return out


def by_direction(s: Series, sectors: int = 12) -> dict:
    """Energy from each direction sector (sector 0 round north), and the energy of the records with no direction."""
    if s.wd is None:
        raise EnergyError(f"{s.name or 'The series'} has no wind direction.")
    ok = np.isfinite(s.mw)
    known = ok & np.isfinite(s.wd)
    width = 360.0 / sectors
    sec = ((s.wd[known] % 360.0 + width / 2) // width % sectors).astype(int)
    return {"centres": [i * width for i in range(sectors)], "mwh": np.bincount(sec, weights=s.mw[known], minlength=sectors) * s.step_h,
            "hours": np.bincount(sec, minlength=sectors) * s.step_h, "no_direction_mwh": float(s.mw[ok & ~known].sum() * s.step_h), "no_direction_hours": float((ok & ~known).sum() * s.step_h)}


def by_direction_and_turbine(project, sectors: int = 12, log=lambda m: None) -> dict:
    """MWh a year of every turbine from every direction, after wakes and the layout's other losses, from the layout's own
    wake model on the project's own wind: {"ids", "centres", "mwh" [turbine, sector], "p50_mwh" (the layout's own)}."""
    from .. import climate as _climate  # noqa: PLC0415
    from . import assess, budget, wakes  # noqa: PLC0415
    from .turbine import Turbine, generic_model  # noqa: PLC0415
    lay = project.result("layout")
    if not lay:
        raise EnergyError("This project has no layout yet: run Layout and energy first.")
    t = lay["turbine"]
    turbine = Turbine(t["name"], t["rated_kw"], t["rotor_m"], t["hub_m"], t.get("cut_in", 3.0), t.get("cut_out", 25.0))
    clim = project.climate()
    field = project.wind_field(turbine.hub_m, log=log)
    grid, centres = field.grid, field.centres
    _, f, A, k = _climate.at_height(clim, turbine.hub_m, alpha=project.alpha(clim)[0], factor=project.speed_scale(clim)["scale"])
    wt = generic_model(turbine, float(lay["rho_hub"]), float(lay["ti"]))
    x, y = (np.array([q[c] for q in lay["positions"]], dtype=float) for c in ("x", "y"))
    dens = np.asarray(grid.sample(x, y, assess.density_factor(grid.elev, float(grid.sample(0.0, 0.0)))), dtype=float)
    ratio = np.stack([np.asarray(grid.sample(x, y, field.ratio[i]), dtype=float) for i in range(len(centres))], axis=1) * dens[:, None]
    width = 360.0 / sectors
    mwh = np.zeros((len(x), sectors))
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sim = wakes.wake_model(lay["wake_model"], wakes.site_for(ratio, centres, f, A, k, float(lay["ti"])), wt)(x, y, wd=wakes.WD_BINS, ws=wakes.WS_BINS)
        each = np.asarray(sim.aep().sum("ws").transpose("wt", "wd").values, dtype=float) * 1000.0
    sec = ((wakes.WD_BINS + width / 2) // width % sectors).astype(int)
    for i in range(sectors):
        mwh[:, i] = each[:, sec == i].sum(axis=1)
    return {"ids": [q["id"] for q in lay["positions"]], "centres": [i * width for i in range(sectors)], "mwh": mwh * budget.loss_factor(lay.get("losses")),
            "p50_mwh": [float(q["p50_mwh"]) for q in lay["positions"]], "wake_model": lay["wake_model"]}
