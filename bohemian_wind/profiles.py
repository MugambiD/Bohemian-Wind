"""The wind's profile and climate at a mast, beyond one exponent: shear and roughness by direction, month, hour and speed, the
exponent of every record, veer, the wind over a rotor, turbulence, air density, and how much of a year the record covers.

Shear
- Power law: u2 / u1 = (z2 / z1) ^ a. The exponent of a class (a sector, a month) comes from the ratio of the means of the
  records in that class, as the program's own shear does. With more than two heights, also a least-squares line of ln(u) on ln(z).
- Log law: u2 / u1 = ln(z2 / z0) / ln(z1 / z0), solved for the roughness length z0. It holds for a neutral atmosphere over even
  ground. By night, or behind trees, z0 is a fitting number and no longer a property of the ground. Where the wind does not
  grow with height there is none.
- Every record has an exponent of its own as well, from two heights or from all of them.

Rotor-equivalent wind speed: the speed of an even wind that carries the same energy through the rotor, the cube root of the
area mean of (u cos(veer))^3 (Wagner and others 2011; the idea is in IEC 61400-12-1). The profile above the top sensor is not measured:
the share of the rotor there is given with the figure.

Carrying the wind to another height: carry() holds the usual ways side by side. They are compared on public masts in
docs/validation/extrapolation-methods.md. The program's default is "present", and nothing here changes it.

Sources: S. Emeis, Wind Energy Meteorology (2013), on profiles; R. Wagner, M. Courtney, J. Gottschall, P. Lindelow-Marsden,
Accounting for the speed shear in wind turbine power performance measurement, Wind Energy 14 (2011) 993-1004.
[COMPLIANCE] Screening description of the measured wind: not an accredited or bankable assessment, and not for financing
decisions.
"""
from __future__ import annotations

import calendar

import numpy as np
import pandas as pd

from . import models as _models
from .analysis import momm, sector, shear
from .climate import MIN_PAIR_RATIO, extrapolation_shear

MIN_WS = 3.0                 # m/s at every height, as the program's own shear
MIN_CLASS = 100              # records in a class before it has a figure of its own
SECTORS = 12
FIXED = 0.14
REP = 1.28                   # mean + 1.28 standard deviations: the 90th percentile of a normal distribution
METHODS = {"present": "the program's own: one exponent, the two highest heights", "fixed": "a fixed exponent of 0.14", "fit": "one exponent fitted to all heights",
           "sector": "an exponent for each of 12 directions", "hour": "an exponent for each hour of the day", "month": "an exponent for each calendar month",
           "month-hour": "an exponent for each hour of each month", "speed": "an exponent for each m/s of wind", "record": "each record's own exponent, two highest heights",
           "record fit": "each record's own exponent, all heights", "log": "log law, one roughness length", "log sector": "log law, a roughness for each of 12 directions",
           "trend": "the exponent goes on changing as it does between the layers below"}


# ---------- two heights ----------

def exponent(u1, u2, z1: float, z2: float):
    """The power-law exponent between two heights."""
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.log(np.asarray(u2, dtype=float) / np.asarray(u1, dtype=float)) / np.log(z2 / z1)


def roughness(u1: float, u2: float, z1: float, z2: float) -> float | None:
    """The roughness length, m, that carries u1 at z1 to u2 at z2 by the log law; None where the wind does not grow with height."""
    if not (np.isfinite(u1) and np.isfinite(u2)) or u2 <= u1 or u1 <= 0:
        return None
    return float(np.exp((u2 * np.log(z1) - u1 * np.log(z2)) / (u2 - u1)))


def log_factor(ratio, z1: float, z2: float, z3: float):
    """u3 / u2 by the log law, from ratio = u2 / u1: the wind grows by the same amount for each equal step of ln(z). The same
    line as with a roughness length, and it also holds where the wind falls with height and no roughness exists."""
    r = np.asarray(ratio, dtype=float)
    return 1.0 + (1.0 - 1.0 / r) * np.log(z3 / z2) / np.log(z2 / z1)


def fit(means: dict) -> dict:
    """{height: mean} -> the least-squares power law over all heights, with how far each height lies off it."""
    z = np.array(sorted(means))
    u = np.array([means[h] for h in z], dtype=float)
    a, b = np.polyfit(np.log(z), np.log(u), 1)
    on = np.exp(b) * z ** a
    return {"alpha": float(a), "off_pct": {float(h): float(100 * (x / y - 1)) for h, x, y in zip(z, u, on)}, "u1": float(np.exp(b))}


def record_exponents(frame: pd.DataFrame, min_ws: float = MIN_WS) -> pd.Series:
    """The exponent of every record in which all heights (the columns) read min_ws or more, by least squares over them."""
    z = np.log(np.array([float(c) for c in frame.columns]))
    ok = (frame >= min_ws).all(axis=1).to_numpy()
    y = np.log(frame.to_numpy(dtype=float)[ok])
    d = z - z.mean()
    out = np.full(len(frame), np.nan)
    out[ok] = (y * d).sum(axis=1) / (d ** 2).sum()
    return pd.Series(out, index=frame.index)


# ---------- classes ----------

def sun_up(index: pd.DatetimeIndex, lat: float, lon: float, utc_offset_h: float) -> np.ndarray:
    """True while the sun is above the horizon (declination and equation of time by Spencer's series)."""
    from .sensors import equation_of_time_h  # noqa: PLC0415
    g = 2 * np.pi * (index.dayofyear.to_numpy() - 1) / 365.0
    dec = (0.006918 - 0.399912 * np.cos(g) + 0.070257 * np.sin(g) - 0.006758 * np.cos(2 * g) + 0.000907 * np.sin(2 * g) - 0.002697 * np.cos(3 * g) + 0.00148 * np.sin(3 * g))
    solar = index.hour.to_numpy() + index.minute.to_numpy() / 60.0 - utc_offset_h + lon / 15.0 + equation_of_time_h(index.dayofyear)
    h = np.radians(15.0 * (solar - 12.0))
    p = np.radians(lat)
    return np.sin(p) * np.sin(dec) + np.cos(p) * np.cos(dec) * np.cos(h) > 0


def class_of(kind: str, frame: pd.DataFrame, wd: pd.Series | None) -> pd.Series | None:
    """The class of each record: "sector" (0 to 11), "hour", "month", "month-hour" or "speed" (whole m/s of the mean over the
    heights: classing by one height alone would lean the shear, since chance highs at that height go with low shear)."""
    i = frame.index
    if kind == "sector":
        return None if wd is None else sector(wd, SECTORS).astype("float")
    if kind == "hour":
        return pd.Series(i.hour, index=i, dtype=float)
    if kind == "month":
        return pd.Series(i.month, index=i, dtype=float)
    if kind == "month-hour":
        return pd.Series(i.month * 100 + i.hour, index=i, dtype=float)
    if kind == "speed":
        return np.floor(frame.mean(axis=1, skipna=False)).clip(upper=20)
    raise ValueError(kind)


def top_pair(heights) -> tuple:
    """The two heights the program's own shear for carrying upwards rests on (climate.extrapolation_shear)."""
    hs = sorted(heights)
    return next(((lo, hs[-1]) for lo in reversed(hs[:-1]) if hs[-1] / lo >= MIN_PAIR_RATIO), (hs[0], hs[-1]))


def by_class(frame: pd.DataFrame, classes: pd.Series, pair: tuple | None = None, min_ws: float = MIN_WS) -> pd.DataFrame:
    """Per class: records, the means at both heights, the exponent and the roughness length, over the records in which every
    height reads min_ws or more. A class under MIN_CLASS records gets no figures."""
    lo, hi = pair or top_pair(frame.columns)
    ok = (frame >= min_ws).all(axis=1) & classes.notna()
    g = frame[ok].groupby(classes[ok])
    m = g[[lo, hi]].mean()
    out = pd.DataFrame({"records": g.size(), "mean_low": m[lo], "mean_high": m[hi]})
    thin = out["records"] < MIN_CLASS
    out["alpha"] = pd.Series(exponent(m[lo], m[hi], lo, hi), index=m.index).mask(thin)
    out["z0"] = [None if t else roughness(a, b, lo, hi) for a, b, t in zip(m[lo], m[hi], thin)]
    return out


# ---------- to another height ----------

def carry(frame: pd.DataFrame, z: float, method: str = "present", wd: pd.Series | None = None, min_ws: float = MIN_WS) -> pd.Series:
    """The wind of the highest height (a column of frame) carried to z metres, record by record, by one of METHODS. Every
    way uses the heights in frame only. Classes that are too thin, and records too light to have an exponent of their own,
    take the program's one exponent."""
    hs = sorted(float(c) for c in frame.columns)
    top = hs[-1]
    u = frame[top]
    if method == "fixed":
        return u * (z / top) ** FIXED
    sh = shear({h: {"ws": frame[h]} for h in hs}, min_ws=min_ws)
    a0, _ = extrapolation_shear(sh)
    if a0 is None:
        raise ValueError("no shear can be measured between these heights")
    if method == "present":
        return u * (z / top) ** a0
    use = [h for h in sh["heights"]]                              # heights never measured together with the rest are left out, as the program does
    lo, hi = top_pair(use)
    if hi != top:
        raise ValueError("the highest height was not measured together with the others")
    part = frame[use]
    if method == "fit":
        return u * (z / top) ** float(sh["alpha_fit"])
    if method in ("sector", "hour", "month", "month-hour", "speed"):
        k = class_of(method, part, wd)
        if k is None:
            raise ValueError("a direction is needed for classes by sector")
        t = by_class(part, k, (lo, hi), min_ws)
        a = k.map(t["alpha"]).fillna(a0)
        return u * (z / top) ** a
    if method in ("record", "record fit"):
        a = record_exponents(part[[lo, hi]] if method == "record" else part, min_ws).fillna(a0)
        return u * (z / top) ** a
    ok = (part >= min_ws).all(axis=1)
    m = part[ok].mean()
    if method == "log":
        return u * float(log_factor(m[hi] / m[lo], lo, hi, z))
    if method == "log sector":
        k = class_of("sector", part, wd)
        if k is None:
            raise ValueError("a direction is needed for classes by sector")
        t = by_class(part, k, (lo, hi), min_ws)
        f = pd.Series(log_factor(t["mean_high"] / t["mean_low"], lo, hi, z), index=t.index).where(t["records"] >= MIN_CLASS)
        return u * k.map(f).fillna(float(log_factor(m[hi] / m[lo], lo, hi, z)))
    if method == "trend":
        below = [h for h in use if lo / h >= MIN_PAIR_RATIO]
        if not below:
            raise ValueError("the change of the shear with height needs three heights")
        b = below[-1]
        a1, a2 = float(exponent(m[b], m[lo], b, lo)), float(exponent(m[lo], m[hi], lo, hi))
        mid = lambda p, q: (np.log(p) + np.log(q)) / 2.0          # noqa: E731
        a3 = a2 + (a2 - a1) / (mid(lo, hi) - mid(b, lo)) * (mid(hi, z) - mid(lo, hi))
        return u * (z / top) ** a3
    raise ValueError(f"unknown method {method!r}: choose one of {', '.join(METHODS)}")


# ---------- the rotor ----------

def _slices(n: int = 200) -> tuple:
    """Heights across a rotor of radius 1 about its hub, and the share of the disc in each slice."""
    e = np.linspace(-1.0, 1.0, n + 1)
    f = lambda y: y * np.sqrt(np.maximum(0.0, 1 - y * y)) + np.arcsin(y)      # noqa: E731
    return (e[:-1] + e[1:]) / 2.0, np.diff(f(e)) / np.pi


def rotor_equivalent(speed, hub_m: float, rotor_m: float, veer_deg_per_m: float = 0.0) -> float:
    """The rotor-equivalent wind speed of a profile: speed(z) gives the wind at height z (an array of heights)."""
    y, share = _slices()
    z = hub_m + y * rotor_m / 2.0
    if z[0] <= 0:
        raise ValueError("the rotor reaches the ground")
    u = np.asarray(speed(z), dtype=float) * np.cos(np.radians(veer_deg_per_m * (z - hub_m)))
    return float(np.cbrt((share * u ** 3).sum()))


def rotor_factor(alpha, hub_m: float, rotor_m: float, veer_deg_per_m: float = 0.0) -> np.ndarray:
    """Rotor-equivalent speed over hub speed for a power-law profile, for each exponent."""
    y, share = _slices()
    z = 1.0 + y * rotor_m / 2.0 / hub_m
    if z[0] <= 0:
        raise ValueError("the rotor reaches the ground")
    turn = np.cos(np.radians(veer_deg_per_m * y * rotor_m / 2.0)) ** 3
    a = np.atleast_1d(np.asarray(alpha, dtype=float))
    out = np.empty(len(a))
    for i in range(0, len(a), 20000):                              # in parts, to keep the memory small
        out[i:i + 20000] = np.cbrt((share * turn * z ** (3.0 * a[i:i + 20000, None])).sum(axis=1))
    return out


def above_share(hub_m: float, rotor_m: float, top_m: float) -> float:
    """The share of the rotor's area above a height."""
    y = float(np.clip((top_m - hub_m) / (rotor_m / 2.0), -1.0, 1.0))
    return float(0.5 - (y * np.sqrt(1 - y * y) + np.arcsin(y)) / np.pi)


# ---------- veer ----------

def veer(d_low: pd.Series, d_high: pd.Series, z_low: float, z_high: float, ws: pd.Series, day: np.ndarray) -> dict:
    """How the direction turns with height, degrees per 100 m, clockwise positive, over records of 4 m/s or more.
    Two vanes never point north alike. Their constant difference cannot be told from a constant veer. By day in a strong wind
    the air is well mixed and turns little, so the difference left then (8 m/s or more) is given as the likely mounting
    offset, and the figures are given with it taken out as well."""
    from .sensors import circ_diff  # noqa: PLC0415
    ok = (d_low.notna() & d_high.notna() & (ws >= 4.0)).to_numpy()
    if ok.sum() < 1000:
        return {}
    d = pd.Series(circ_diff(d_high, d_low), index=d_low.index)[ok]
    dd = np.asarray(day, dtype=bool)[ok]
    per = 100.0 / (z_high - z_low)
    mixed = dd & (ws[ok] >= 8.0).to_numpy()
    off = float(d[mixed].median()) if mixed.sum() >= 200 else None
    mid = lambda x: float(x.median()) if len(x) >= MIN_CLASS else None        # noqa: E731
    hour = d.groupby(d.index.hour).median()
    return {"low_m": z_low, "high_m": z_high, "records": int(ok.sum()), "difference_deg": mid(d), "day_deg": mid(d[dd]), "night_deg": mid(d[~dd]),
            "mounting_offset_deg": off, "per_100m": mid(d) * per, "day_per_100m": None if mid(d[dd]) is None else mid(d[dd]) * per,
            "night_per_100m": None if mid(d[~dd]) is None else mid(d[~dd]) * per,
            "night_less_day_per_100m": None if None in (mid(d[dd]), mid(d[~dd])) else (mid(d[~dd]) - mid(d[dd])) * per,
            "clean_per_100m": None if off is None else (mid(d) - off) * per, "by_hour": hour * per if off is None else (hour - off) * per}


# ---------- turbulence ----------

def turbulence(ws: pd.Series, sd: pd.Series, wd: pd.Series | None) -> dict:
    """Turbulence intensity (standard deviation over mean) by 1 m/s of wind and by direction: mean, standard deviation, the
    90th percentile as counted, and the representative value (mean + 1.28 standard deviations), which equals it only when
    the values are normally spread."""
    ok = ws.notna() & sd.notna() & (ws >= 2.0)
    v, ti = ws[ok], (sd / ws)[ok]
    def table(k):
        g = ti.groupby(k)
        t = pd.DataFrame({"records": g.size(), "mean": g.mean(), "sd": g.std(), "p90": g.quantile(0.9)})
        t["representative"] = t["mean"] + REP * t["sd"]
        return t
    speed = table(np.floor(v + 0.5).astype(int))
    out = {"by_speed": speed[speed.index <= 30], "mean_above_3": float(ti[v >= 3].mean()) if (v >= 3).any() else None}
    if wd is not None:
        near = (v >= 4) & wd[ok].notna()
        if near.any():
            out["by_sector"] = table(sector(wd[ok], SECTORS).where(near).astype("float"))
    return out


# ---------- how much of a year ----------

def coverage(ws: pd.Series, wd: pd.Series | None, interval_s: float) -> dict:
    """How the valid records spread over calendar months, hours and directions, and how far the mean moves when each month, or
    each hour of each month, counts the same."""
    v = ws.dropna()
    per = 86400.0 / interval_s
    first, last = ws.index[0], ws.index[-1]
    days = pd.Series(1, index=pd.date_range(first.floor("D"), last, freq="D"))
    asked = days.groupby(days.index.month).sum() * per
    got = v.groupby(v.index.month).agg(["size", "mean"])
    months = pd.DataFrame({"records": got["size"], "mean": got["mean"], "asked": asked}).reindex(range(1, 13))
    months["records"] = months["records"].fillna(0).astype(int)
    months["valid_pct"] = (100.0 * months["records"] / months["asked"]).clip(upper=100.0)
    months["share_pct"] = 100.0 * months["records"] / max(len(v), 1)
    hours = v.groupby(v.index.hour).agg(["size", "mean"]).reindex(range(24))
    cell = v.groupby([v.index.month, v.index.hour]).agg(["size", "mean"])
    cell = cell[cell["size"] >= 6]
    plain = float(v.mean())
    mm, n = momm(v, interval_s)
    out = {"months": months, "hours": pd.DataFrame({"records": hours["size"].fillna(0).astype(int), "share_pct": 100.0 * hours["size"].fillna(0) / max(len(v), 1), "mean": hours["mean"]}),
           "mean": plain, "calendar_months": int(got.shape[0]), "months_70pct": n, "momm": None if not np.isfinite(mm) else float(mm),
           "momm_change_pct": None if not np.isfinite(mm) else 100.0 * (mm / plain - 1.0),
           # the mean when every hour of every calendar month counts the same: only with all 288 of them
           "cells": int(len(cell)), "even": None if len(cell) < 288 else float(cell["mean"].mean()), "years": float(((last - first).total_seconds() + interval_s) / 86400.0 / 365.25)}
    out["even_change_pct"] = None if out["even"] is None else 100.0 * (out["even"] / plain - 1.0)
    if wd is not None:
        m = ws.notna() & wd.notna()
        s = sector(wd[m], SECTORS)
        out["sectors"] = pd.DataFrame({"records": s.value_counts(), "mean": ws[m].groupby(s).mean()}).reindex(range(SECTORS))
        out["sectors"]["records"] = out["sectors"]["records"].fillna(0).astype(int)
        out["sectors"]["share_pct"] = 100.0 * out["sectors"]["records"] / max(int(m.sum()), 1)
        out["no_direction_pct"] = 100.0 * float((ws.notna() & wd.isna()).sum()) / max(len(v), 1)
    return out


def month_name(i) -> str:
    return calendar.month_abbr[int(i)]


_models.register(_models.Model(
    "profile_descriptors", "measurement", "Wind profile and climate descriptors",
    "Power-law exponent and roughness length by class from ratios of means, least-squares exponent of every record, veer of two vanes, rotor-equivalent speed of a power-law profile, turbulence by speed and sector, coverage of the year.",
    "Checked records at two or more heights; a second vane for veer; hub and rotor for the rotor-equivalent speed.",
    "One exponent holds over the rotor. The wind above the top sensor is carried there, not measured. A constant offset between two vanes cannot be told from veer.",
    "Seconds.", "MIT (part of Bohemian Wind)", "bohemian_wind/profiles.py", label="Calculation-verified",
    evidence="Exact profiles returned to their own exponent and roughness length; the rotor-equivalent speed against the closed form for a linear profile; the fit against numpy's own; day length against the almanac; planted classes and veer recovered.",
    evidence_ref="tests/test_profiles.py", default=False, bundled=True, version=lambda: "1"))
