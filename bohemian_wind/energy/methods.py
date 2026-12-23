"""The yearly energy of one turbine worked out in several ways from the same records: what a fitted distribution adds or takes away.

The program's yearly energy rests on a Weibull distribution fitted in every direction sector. That is what a wind map and a
wake model need, and it is an approximation: the wind need not follow a Weibull. The same records can also be put through
the same power curve one by one. The difference is not noise and not an opinion. It is worked out here, and taken apart:

    record by record     every record through the curve; each calendar month weighs as its share of a year, so a month
                         that was measured twice, or lost half its records, does not lean on the result. The yardstick
    fitted, by sector    the program's way: a Weibull per sector by maximum likelihood, scaled to the mean of monthly means
    fitted, one          one Weibull for all directions
    fitted, energy kept  a Weibull per sector that keeps the mean cube of the wind and the share of records above the mean
    histogram            speeds counted in steps of 0.5 m/s (for one turbine in one wind the sectors make no difference to it)
    hourly means         the records averaged to hours first: the swings within the hour are lost
    each density         every record with its own air density, by the speed that carries the same power
    plain count          every record weighing the same, whatever the month

Seasons and density: when the air is thin in the windy months, a year at its mean density gives more than the turbine will.
A record's density r against the mean r0 acts below rated power like a speed factor (r / r0)^(1/3).

Sources: the density correction by equivalent wind speed is the usual one for pitch-regulated turbines (IEC 61400-12-1);
the fit that keeps the energy is the rule WAsP describes (European Wind Atlas, Troen and Petersen, 1989).

[COMPLIANCE] One turbine with a generic or a user's own power curve, no wakes and no losses: a comparison of ways to
calculate. Not an energy assessment, not accredited or bankable, and not for financing decisions.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
import pandas as pd

from .. import climate as _climate
from ..analysis import momm, sector, weibull_fit
from . import EnergyError
from .. import tables

HOURS = 8766.0
DV = 0.05
DAYS = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])
WAYS = (("records", "Record by record, months in balance (the yardstick)"), ("sectors", "Weibull in each sector, scaled (the program's way)"),
        ("sectors_as_fitted", "Weibull in each sector, as fitted"), ("one", "One Weibull for all directions, scaled"),
        ("kept", "Weibull in each sector that keeps the energy, scaled"), ("histogram", "Histogram in steps of 0.5 m/s"),
        ("hourly", "Hourly means, one by one"), ("density", "Record by record, each with its own air density"), ("plain", "Record by record, every record the same weight"))


class Curve:
    """A power curve as a function of the wind speed: straight lines between its points, nought past cut-out."""

    def __init__(self, speeds, kw, cut_out: float = 25.0, name: str = "generic"):
        v, p = np.asarray(speeds, dtype=float), np.asarray(kw, dtype=float)
        if len(v) < 3 or v.shape != p.shape or not (np.isfinite(v).all() and np.isfinite(p).all()) or (np.diff(v) <= 0).any() or p.min() < 0 or p.max() <= 0:
            raise EnergyError("A power curve needs three points or more, with rising wind speeds and powers of nought or more.")
        self.v, self.p, self.cut_out, self.name, self.rated_kw = v, p, float(cut_out), name, float(p.max())

    def __call__(self, ws):
        ws = np.asarray(ws, dtype=float)
        return np.where((ws < self.v[0]) | (ws > self.cut_out), 0.0, np.interp(ws, self.v, self.p))


def generic_curve(rated_kw: float, rotor_m: float, hub_m: float, rho: float, ti: float, cut_in: float = 3.0, cut_out: float = 25.0) -> Curve:
    """The program's generic turbine (energy/turbine.py) at the site's air density."""
    from .turbine import Turbine, generic_model  # noqa: PLC0415
    wt = generic_model(Turbine("generic", rated_kw, rotor_m, hub_m, cut_in, cut_out), rho, ti)
    v = np.round(np.arange(0.0, cut_out + 1e-9, 0.01), 3)
    return Curve(v, np.maximum(np.asarray(wt.power(v), dtype=float), 0.0) / 1000.0, cut_out, f"generic {rated_kw / 1000:g} MW, {rotor_m:g} m rotor")


def read_curve(path, cut_out: float = 25.0) -> Curve:
    """The user's own curve: a CSV with wind_speed_ms and power_kw."""
    df = pd.read_csv(tables.source(path), encoding="utf-8-sig")
    df.columns = [str(c).strip().lower() for c in df.columns]
    if not {"wind_speed_ms", "power_kw"} <= set(df.columns):
        raise EnergyError(f"{Path(path).name} needs the columns wind_speed_ms and power_kw.")
    return Curve(pd.to_numeric(df["wind_speed_ms"], errors="coerce"), pd.to_numeric(df["power_kw"], errors="coerce"), cut_out, Path(path).stem)


# ---------- the distributions ----------

def fits(ws: pd.Series, wd: pd.Series | None, n: int = 12) -> tuple:
    """(centres, frequency, A, k) by the rules of climate.from_analysis: maximum likelihood per sector, a sector with few
    records borrowing the shape of all directions."""
    v = ws.dropna()
    A_all, k_all = weibull_fit(v)
    if not np.isfinite(k_all):
        raise EnergyError("Fewer than 50 valid wind speeds: no distribution can be fitted.")
    centres = np.arange(n) * 360.0 / n
    if wd is None or not wd.notna().any():
        return centres, np.full(n, 1.0 / n), np.full(n, A_all), np.full(n, k_all)
    m = ws.notna() & wd.notna()
    sec, x = sector(wd[m], n).to_numpy(dtype=int), ws[m].to_numpy(dtype=float)
    f, A, k = np.zeros(n), np.full(n, A_all), np.full(n, k_all)
    for i in range(n):
        s = x[sec == i]
        f[i] = len(s) / len(x)
        if len(s) >= _climate.MIN_SECTOR_RECORDS:
            A[i], k[i] = weibull_fit(s)
        elif len(s):
            A[i] = s.mean() / math.gamma(1 + 1 / k_all)
    return centres, f, A, k


def fit_energy_kept(x) -> tuple:
    """(A, k) of the Weibull with the records' mean cube and their share above the mean. The scale follows from the cube,
    A^3 = <v^3> / Gamma(1 + 3/k); the shape is the k for which exp(-(mean / A)^k) is the share above the mean."""
    from scipy.optimize import brentq  # noqa: PLC0415
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    if len(x) < 50 or x.mean() <= 0:
        return np.nan, np.nan
    mean, cube, above = x.mean(), (x ** 3).mean(), (x > x.mean()).mean()
    scale = lambda k: (cube / math.gamma(1 + 3 / k)) ** (1 / 3)  # noqa: E731
    gap = lambda k: (mean / scale(k)) ** k + math.log(above)  # noqa: E731
    ks = np.geomspace(0.6, 12.0, 60)
    g = np.array([gap(k) for k in ks])
    turn = np.flatnonzero(np.sign(g[:-1]) != np.sign(g[1:]))
    if not len(turn):
        return weibull_fit(x)
    near = weibull_fit(x)[1]                                 # more than one root: the one nearest the usual shape
    roots = [brentq(gap, ks[i], ks[i + 1]) for i in turn]
    k = min(roots, key=lambda q: abs(q - near))
    return scale(k), k


def weibull_energy(curve: Curve, f, A, k) -> np.ndarray:
    """MWh a year from each sector, by the program's own sum (assess.sector_energy_tables: steps of 0.05 m/s to 30)."""
    v = np.arange(DV / 2, 30.0, DV)
    p = curve(v) / 1000.0
    f, A, k = (np.asarray(q, dtype=float)[:, None] for q in (f, A, k))
    pdf = (k / A) * (v[None, :] / A) ** (k - 1) * np.exp(-(v[None, :] / A) ** k)
    return (f * pdf * p[None, :]).sum(axis=1) * DV * HOURS


def month_weights(month: np.ndarray, valid: np.ndarray) -> tuple:
    """(weight of every record, adding to 1; calendar months with no record). A month weighs its days in a year, whatever
    the records it holds; months never measured are left out, and the rest stand for the year."""
    n = np.bincount(month[valid], minlength=13)[1:13].astype(float)
    share = np.where(n > 0, DAYS, 0.0)
    share /= share.sum() or 1.0
    w = np.where(valid, (share / np.maximum(n, 1.0))[month - 1], 0.0)
    return w, [i + 1 for i in range(12) if n[i] == 0]


# ---------- what kind of wind ----------

def two_peaks(ws, bandwidth: float = 0.5, rise: float = 1.10) -> bool:
    """Whether the wind speeds pile up at two speeds: a smoothed histogram with two maxima, each at least a tenth higher than
    the valley between them."""
    from scipy.ndimage import gaussian_filter1d  # noqa: PLC0415
    x = np.asarray(ws, dtype=float)
    h, _ = np.histogram(x[np.isfinite(x)], np.arange(0.0, 40.01, 0.1))
    d = gaussian_filter1d(h.astype(float), bandwidth / 0.1, mode="reflect")
    top = [i for i in range(len(d)) if (i == 0 or d[i] > d[i - 1]) and (i == len(d) - 1 or d[i] >= d[i + 1]) and d[i] > 0.02 * d.max()]
    for a, b in ((a, b) for n, a in enumerate(top) for b in top[n + 1:]):
        if min(d[a], d[b]) >= rise * d[a:b + 1].min():
            return True
    return False


def describe(ws: pd.Series, rho: pd.Series | None = None) -> dict:
    x = ws.dropna().to_numpy(dtype=float)
    A, k = weibull_fit(x)
    s = np.sort(x)
    cdf = 1.0 - np.exp(-(s / A) ** k)
    n = len(s)
    ks = float(max((np.arange(1, n + 1) / n - cdf).max(), (cdf - np.arange(n) / n).max()))
    out = {"records": n, "mean_ws": float(x.mean()), "calm_pct": float(100 * (x < 1.0).mean()), "k": float(k), "two_peaks": bool(two_peaks(x)), "largest_misfit_pct": 100 * ks, "density_wind_r": None}
    if rho is not None:
        ok = ws.notna() & rho.notna()
        if ok.sum() > 100 and float(rho[ok].std()) > 0:
            out["density_wind_r"] = float(np.corrcoef(ws[ok], rho[ok])[0, 1])
    return out


# ---------- every way on the same records ----------

def compare(ws: pd.Series, wd: pd.Series | None, curve: Curve, rho: pd.Series | None = None, n_sectors: int = 12) -> dict:
    """ws: wind speeds at the hub, indexed by time; wd: directions; rho: air densities (only their ratio to the mean is
    used; the curve stands for the mean). Returns MWh a year for each way, and the parts of the program's difference."""
    from .hourly import hours  # noqa: PLC0415
    ws = pd.to_numeric(ws, errors="coerce").where(lambda s: s >= 0)
    valid = ws.notna().to_numpy()
    if valid.sum() < 1000:
        raise EnergyError("Fewer than 1,000 valid records: too few to compare ways of working out a year.")
    t = ws.index[valid]
    interval = float(np.median(np.diff(t.values).astype("timedelta64[s]").astype(float)))
    month, v = ws.index.month.to_numpy(), ws.to_numpy(dtype=float)
    w, missing = month_weights(month, valid)
    p = np.where(valid, curve(np.nan_to_num(v)), 0.0) / 1000.0                       # MW
    e = {"records": float((w * p).sum() * HOURS), "plain": float(p[valid].mean() * HOURS)}
    h = hours(ws, wd)
    hv = h["ws"].notna().to_numpy()
    hw, _ = month_weights(h.index.month.to_numpy(), hv)
    hm = np.where(hv, curve(np.nan_to_num(h["ws"].to_numpy(dtype=float))), 0.0) / 1000.0
    e["hourly"] = float((hw * hm).sum() * HOURS)
    # the fitted ways, with the program's own rule for the scale (climate.speed_scale)
    centres, f, A, k = fits(ws, wd, n_sectors)
    mm, ncal = momm(ws, interval)

    def scaled(f_, A_, k_):
        clim = {"sectors": [{"centre": c, "freq": x, "A": a_, "k": b_} for c, x, a_, b_ in zip(np.arange(len(f_)) * 360.0 / len(f_), f_, A_, k_)], "height_m": 0.0,
                "calendar_months": ncal, "momm_ws": mm if np.isfinite(mm) else None}
        return _climate.speed_scale(clim)["scale"]
    by_sector = weibull_energy(curve, f, A * scaled(f, A, k), k)
    e["sectors"], e["sectors_as_fitted"] = float(by_sector.sum()), float(weibull_energy(curve, f, A, k).sum())
    A1, k1 = (np.array([q]) for q in weibull_fit(ws.dropna()))
    one = np.array([1.0])
    e["one"] = float(weibull_energy(curve, one, A1 * scaled(one, A1, k1), k1).sum())
    d = wd.to_numpy(dtype=float) if wd is not None else np.full(len(ws), np.nan)
    known = valid & np.isfinite(d)
    sec = np.where(known, ((np.nan_to_num(d) % 360.0 + 180.0 / n_sectors) // (360.0 / n_sectors) % n_sectors).astype(int), -1)
    Ag, kg = A.copy(), k.copy()
    for i in range(n_sectors):
        x = v[sec == i] if known.any() else v[valid]
        if len(x) >= _climate.MIN_SECTOR_RECORDS:
            Ag[i], kg[i] = fit_energy_kept(x)
    e["kept"] = float(weibull_energy(curve, f, Ag * scaled(f, Ag, kg), kg).sum())
    b = np.minimum(np.nan_to_num(v) / 0.5, 99).astype(int)                                 # histogram: each step at its middle
    hist = np.bincount(np.where(valid, b, 0), weights=w, minlength=100)
    e["histogram"] = float((hist * curve((np.arange(100) + 0.5) * 0.5)[:100]).sum() / 1000.0 * HOURS)
    if rho is not None and rho.reindex(ws.index)[valid].notna().any():
        r = rho.reindex(ws.index).to_numpy(dtype=float)
        have = valid & np.isfinite(r)
        ww, _ = month_weights(month, have)
        mean = float((ww * np.nan_to_num(r)).sum())
        eq = np.nan_to_num(v) * np.cbrt(np.where(np.isfinite(r), r, mean) / mean)
        e["density"] = float((w * np.where(valid, curve(eq), 0.0)).sum() / 1000.0 * HOURS)
        density_share = float(100.0 * have.sum() / valid.sum())
    else:
        density_share = 0.0
    ref = e["records"]
    if ref <= 0:
        raise EnergyError("The wind never reaches the turbine's cut-in speed: there is no energy to compare.")
    pct = {key: 100.0 * (x / ref - 1.0) for key, x in e.items()}
    # why the program's way differs: the fit itself, and the balance of the seasons
    parts = {"fit": 100.0 * (e["sectors_as_fitted"] - e["plain"]) / ref,
             "seasons": 100.0 * ((e["sectors"] - e["sectors_as_fitted"]) - (e["records"] - e["plain"])) / ref}
    # direction by direction: the records with a direction against the fitted curve
    kw, _ = month_weights(month, known)
    seen = np.bincount(np.where(known, sec, 0), weights=np.where(known, kw * p, 0.0), minlength=n_sectors) * HOURS if known.any() else None
    return {"mwh": e, "pct": pct, "parts": parts, "missing_months": missing, "calendar_months": int(ncal), "interval_min": interval / 60.0, "density_share_pct": density_share,
            "sectors": {"centres": centres.tolist(), "freq": f.tolist(), "A": A.tolist(), "k": k.tolist(), "fitted_mwh": by_sector.tolist(), "records_mwh": None if seen is None else seen.tolist()},
            "capacity_factor": ref / (curve.rated_kw / 1000.0 * HOURS), "wind": describe(ws, rho)}
