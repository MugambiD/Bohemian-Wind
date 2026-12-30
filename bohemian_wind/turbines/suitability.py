"""A site set beside the limits of a turbine's design class, item by item: a screening, never a verdict.

Turbines are designed for classes of wind (IEC 61400-1): a reference wind speed Vref (the 10-minute mean passed once in 50
years on average) of 50, 42.5 or 37.5 m/s for the classes I, II and III, a yearly mean of 0.2 Vref, and a turbulence class
with an expected intensity Iref at 15 m/s of 0.18 (A+), 0.16 (A), 0.14 (B) or 0.12 (C). Class S has limits of its own,
typed by the user from the maker's document.

What is worked out
- The 50-year wind. (a) Independent storms (after Cook 1982 and Harris 1999): the strongest storms, at least 48 hours
  apart, about 20 a year; the squares of their speeds above the next strongest are taken to fall off exponentially, which
  is the upper tail of a Gumbel distribution. (b) Yearly maxima, from five years on, and monthly maxima, with a Gumbel
  distribution fitted by probability-weighted moments. (c) Beside them, for comparison only, five times the mean wind and
  the value that follows from the Weibull shape. The uncertainty given is that of the fit; the choice of years is not in it.
  The ways do not always agree, and tests on public masts showed that the storm fit can come out too low where
  thunderstorms bring the strongest winds. So the highest of the ways that rest on maxima is set beside the class, with the
  whole range of them all: "within" only when that range lies under the limit.
- The 3-second gust: 1.4 times the 50-year mean, and the measured gust factor of the strongest records when gusts are there.
- Turbulence: the representative standard deviation, mean + 1.28 standard deviations (the 90 % value) in each 1 m/s bin,
  against Iref (0.75 V + 5.6).
- Effective turbulence, with the wakes of the neighbours (Frandsen 2007): in a neighbour's wake sqrt(V² / (1.5 + 0.8 d /
  sqrt(Ct))² + sigma²) with d in rotor diameters, 21.6 degrees wide, up to 10 diameters away; the directions are averaged
  with the Wohler exponent m of the material.
- Shear, inflow angle (a plane fitted to the ground within five hub heights), air density and temperature.

[COMPLIANCE] A developer's screening on measured or calculated site figures. It is not a load calculation. Only the
manufacturer's site suitability assessment settles whether a turbine may stand on a site.
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

from .. import models as _models
from ..climate import span_words
from . import TurbineError
from .definition import RHO0, Turbine

SETTLES = "Only the manufacturer's site suitability assessment settles whether this turbine may stand here."
VREF = {"I": 50.0, "II": 42.5, "III": 37.5}
IREF = {"A+": 0.18, "A": 0.16, "B": 0.14, "C": 0.12}
VAVE, SHEAR, INFLOW_DEG = 0.2, (0.0, 0.2), 8.0           # mean wind over Vref; power-law exponent; degrees
TEMP_NORMAL, TEMP_EXTREME = (-10.0, 40.0), (-20.0, 50.0)  # degrees C, normal operation and survival
GUST, EXTREME_SHEAR = 1.4, 0.11                            # 3 s gust over the 10-minute mean; exponent of the extreme profile
APART_H, STORMS_A_YEAR = 48.0, 20
LEAST_SPAN_DAYS, LEAST_VALID_YEARS, SHORT_YEARS, FEW_YEARS = 355.0, 0.8, 7.0, 5
INDEPENDENT_A_YEAR = 0.438 * 52560.0                       # independent 10-minute values a year (EWTS II)
BIN_RECORDS = 20
WAKE_REACH_D, WAKE_DEG = 10.0, 21.6
COMPLEX_FACTOR = 1.15                                      # turbulence components not measured on complex ground
EULER = 0.5772156649015329
LIMIT_KEYS = {"vref_ms": "50-year wind (Vref), m/s", "vave_ms": "yearly mean wind, m/s", "iref": "turbulence intensity at 15 m/s (Iref)", "ve50_ms": "50-year 3-second gust, m/s",
              "shear_max": "largest shear exponent", "shear_min": "smallest shear exponent", "inflow_max_deg": "largest inflow angle, degrees", "density_max_kg_m3": "highest air density, kg/m³",
              "temp_min_c": "lowest temperature, °C", "temp_max_c": "highest temperature, °C"}


# ---------- the class ----------

def limits(t: Turbine | None = None, wind_class: str = "", turbulence_class: str = "", typed: dict | None = None) -> dict:
    """The limits of a class. typed: figures of the user's own, which go before the class (all of them for class S)."""
    wc, tc = wind_class or (t.wind_class if t else ""), turbulence_class or (t.turbulence_class if t else "")
    own = {**((t.class_limits if t else {}) or {}), **{k: float(v) for k, v in (typed or {}).items() if v not in (None, "")}}
    unknown = sorted(set(own) - set(LIMIT_KEYS))
    if unknown:
        raise TurbineError(f"The class limit {unknown[0]!r} is not known. The limits are: {', '.join(LIMIT_KEYS)}.")
    if not wc and "vref_ms" not in own:
        raise TurbineError("The turbine has no design class: choose I, II or III, or type the limits of class S from the maker's document.")
    if wc == "S" and "vref_ms" not in own:
        raise TurbineError("Class S has limits of its own: type at least the 50-year wind speed (vref_ms) from the maker's document.")
    vref = own.get("vref_ms", VREF.get(wc))
    iref = own.get("iref", IREF.get(tc))
    standard = wc != "S"
    return {"class": f"{wc}{tc}" or "own limits", "vref_ms": vref, "vave_ms": own.get("vave_ms", VAVE * vref if standard else None), "iref": iref,
            "ve50_ms": own.get("ve50_ms", GUST * vref), "shear_min": own.get("shear_min", SHEAR[0]), "shear_max": own.get("shear_max", SHEAR[1] if standard else None),
            "inflow_max_deg": own.get("inflow_max_deg", INFLOW_DEG if standard else None), "density_max_kg_m3": own.get("density_max_kg_m3", RHO0 if standard else None),
            "temp_min_c": own.get("temp_min_c", TEMP_NORMAL[0] if standard else None), "temp_max_c": own.get("temp_max_c", TEMP_NORMAL[1] if standard else None),
            "typed": sorted(own)}


def class_sigma(v, iref: float):
    """The class's representative standard deviation of the wind speed, m/s (normal turbulence model)."""
    return iref * (0.75 * np.asarray(v, float) + 5.6)


# ---------- the 50-year wind ----------

def gumbel_fit(x) -> tuple:
    """(location, scale) of a Gumbel distribution by probability-weighted moments."""
    x = np.sort(np.asarray(x, float))
    n = len(x)
    if n < 3:
        raise TurbineError("A Gumbel distribution needs at least three maxima.")
    b0, b1 = x.mean(), float((np.arange(n) / (n - 1) * x).mean())
    scale = (2.0 * b1 - b0) / math.log(2.0)
    return float(b0 - EULER * scale), float(scale)


def gumbel_value(location: float, scale: float, years: float, per_year: float = 1.0) -> float:
    """The value passed once in so many years on average, from the distribution of maxima drawn per_year times a year."""
    p = (1.0 - 1.0 / years) ** (1.0 / per_year)
    return location - scale * math.log(-math.log(p))


def gumbel_error(scale: float, n: int, years: float, per_year: float = 1.0) -> float:
    """Standard error of that value for a fit by probability-weighted moments (Phien 1987)."""
    p = (1.0 - 1.0 / years) ** (1.0 / per_year)
    y = -math.log(-math.log(p))
    return scale * math.sqrt((1.1128 + 0.4574 * y + 0.8046 * y * y) / n)


def coverage(ws: pd.Series) -> dict:
    """How much of a year the record holds: what decides whether a 50-year figure is given at all."""
    s = ws.dropna()
    if len(s) < 2:
        raise TurbineError("The time series holds no valid wind speed.")
    step = float(np.median(np.diff(s.index.values).astype("timedelta64[s]").astype(float)))
    return {"step_min": step / 60.0, "valid_years": len(s) * step / 3600.0 / 8766.0, "span_days": (s.index[-1] - s.index[0]).total_seconds() / 86400.0,
            "months": int(s.index.month.nunique()), "first": f"{s.index[0]:%Y-%m-%d}", "last": f"{s.index[-1]:%Y-%m-%d}"}


def refusal(c: dict) -> str:
    """Why no 50-year wind is given, or nothing."""
    if c["span_days"] < LEAST_SPAN_DAYS or c["valid_years"] < LEAST_VALID_YEARS or c["months"] < 12:
        return (f"No 50-year wind is given: the record holds {span_words(365.25 * c['valid_years'])} of valid records, from {c['first']} to {c['last']}. "
                "It needs a whole year at least, with every calendar month in it, and even that says little.")
    return ""


def storms(ws: pd.Series, count: int, apart_h: float = APART_H) -> pd.Series:
    """The strongest storms: the highest record, then the highest at least apart_h hours from every one taken, and so on."""
    s = ws.dropna()
    day = s.groupby(s.index.floor("6h")).idxmax()                        # the highest of every six hours holds every storm's peak
    peaks = s.loc[day].sort_values(ascending=False, kind="stable")
    t, v = peaks.index.values.astype("datetime64[s]").astype(np.int64), peaks.to_numpy()
    free, keep = np.ones(len(v), bool), []
    for i in range(len(v)):
        if free[i]:
            keep.append(i)
            if len(keep) == count:
                break
            free &= np.abs(t - t[i]) >= apart_h * 3600.0
    return peaks.iloc[keep]


def v50_storms(ws: pd.Series, years: float = 50.0, per_year: int = STORMS_A_YEAR, apart_h: float = APART_H) -> dict:
    """The 50-year wind from independent storms. With M storms above the next strongest peak u, in squared speeds: the mean
    excess s over u² is the scale, the storms above u come (M + 1/2) / R times a year, and the value for T years is
    u² + s ln(T (M + 1/2) / R)."""
    from scipy.special import digamma  # noqa: PLC0415
    c = coverage(ws)
    m = max(8, int(round(per_year * c["valid_years"])))
    p = storms(ws, m + 1, apart_h)
    if len(p) < 9:
        raise TurbineError("There are too few separate storms in the record.")
    m = len(p) - 1
    q = p.to_numpy() ** 2
    s = float((q[:m] - q[m]).mean())
    rise = float(digamma(m + 1)) - math.log(c["valid_years"]) + math.log(-1.0 / math.log(1.0 - 1.0 / years))
    x = q[m] + s * rise
    se = s / math.sqrt(m) * math.sqrt(1.0 + rise * rise)
    v = math.sqrt(x)
    return {"method": "independent storms", "v50": v, "se": se / (2.0 * v), "n": m, "threshold": float(p.iloc[m]), "peaks": p}


def v50_maxima(ws: pd.Series, freq: str, years: float = 50.0) -> dict | None:
    """The 50-year wind from yearly ("Y") or monthly ("M") maxima; None when there are too few whole periods."""
    s = ws.dropna()
    step_h = coverage(ws)["step_min"] / 60.0
    per = s.index.to_period(freq)
    g = s.groupby(per)
    hours = pd.Series({k: (k.end_time - k.start_time).total_seconds() / 3600.0 for k in g.groups})
    mx = g.max()[(g.size() * step_h / hours) >= 0.7]
    if len(mx) < (FEW_YEARS if freq == "Y" else 11):
        return None
    a, b = gumbel_fit(mx.to_numpy())
    n_year = 1.0 if freq == "Y" else 12.0
    return {"method": "yearly maxima, Gumbel" if freq == "Y" else "monthly maxima, Gumbel", "v50": gumbel_value(a, b, years, n_year), "se": gumbel_error(b, len(mx), years, n_year), "n": len(mx)}


def v50_weibull(mean_ws: float, k: float, years: float = 50.0) -> float:
    """What the Weibull shape alone says: the highest of the independent 10-minute values of a year (European Wind Turbine
    Standards II). At k = 1.77 it is five times the mean."""
    A = mean_ws / math.gamma(1.0 + 1.0 / k)
    return A * (-math.log(1.0 - (1.0 - 1.0 / years) ** (1.0 / INDEPENDENT_A_YEAR))) ** (1.0 / k)


def extreme(ws: pd.Series, mean_ws: float, k: float | None, gust: pd.Series | None = None) -> dict:
    """The 50-year wind at the height of the record, by every way the record allows, with cautions on its length."""
    c = coverage(ws)
    out = {"coverage": c, "ways": [], "cautions": [], "refused": refusal(c), "highest_measured": float(ws.max()), "highest_at": str(ws.idxmax())[:16], "best": None}
    simple = [{"method": "five times the mean wind", "v50": 5.0 * mean_ws, "se": None, "n": None}]
    if k:
        simple.append({"method": "from the Weibull shape", "v50": v50_weibull(mean_ws, k), "se": None, "n": None})
    if out["refused"]:
        out["simple"] = simple
        return out
    first = v50_storms(ws)
    out["peaks"] = first.pop("peaks")
    maxima = [first] + [r for r in (v50_maxima(ws, "Y"), v50_maxima(ws, "M")) if r]
    out["ways"], out["storms"] = maxima + simple, first
    out["best"] = max(maxima, key=lambda r: r["v50"])
    out["range"] = (min(r["v50"] - 1.645 * r["se"] for r in maxima), max(r["v50"] + 1.645 * r["se"] for r in maxima))
    if out["highest_measured"] > first["v50"]:
        out["cautions"].append(f"The record holds a 10-minute mean of {out['highest_measured']:.1f} m/s, above the {first['v50']:.1f} m/s the storm method gives for 50 years: the strongest winds here "
                               "do not follow the ordinary ones (thunderstorms, for example), and the storm method is too low.")
    if gust is not None and gust.notna().any():
        both = ws.notna() & gust.notna() & (ws >= first["threshold"])
        if int(both.sum()) >= 10:
            out["gust_factor"] = float((gust[both] / ws[both]).mean())
            out["highest_gust"] = float(gust.max())
    y = c["valid_years"]
    if y < SHORT_YEARS:
        out["cautions"].append(f"The 50-year wind rests on {y:.1f} years of records" + (", which is very little" if y < FEW_YEARS else ", fewer than seven")
                               + ": a year without a rare storm says nothing about the storm. The range given is that of the fit alone and does not hold the difference between years. "
                                 "Tropical cyclones and the outflow of thunderstorms need a study of their own.")
    if c["step_min"] > 15:
        out["cautions"].append(f"The records are means of {c['step_min']:.0f} minutes, and the class is written for 10-minute means, whose highest values are greater: the 50-year wind comes out too low.")
    return out


# ---------- turbulence ----------

def turbulence_bins(ws: pd.Series, sd: pd.Series, to_hub: float = 1.0, factor: float = 1.0) -> pd.DataFrame:
    """Representative turbulence in 1 m/s bins of the hub-height wind. to_hub: what the wind speed is multiplied by to reach the
    hub; the standard deviation is taken to stay the same with height. factor: for the turbulence components."""
    ok = ws.notna() & sd.notna() & (ws > 0) & (sd >= 0)
    v, s = ws[ok].to_numpy(float) * to_hub, sd[ok].to_numpy(float) * factor
    b = np.rint(v).astype(int)
    g = pd.DataFrame({"bin": b, "s": s}).groupby("bin")["s"]
    out = pd.DataFrame({"records": g.size(), "sigma_mean": g.mean(), "sigma_sd": g.std(ddof=1)})
    out["sigma_rep"] = out["sigma_mean"] + 1.28 * out["sigma_sd"]
    out = out[(out.index >= 3)]
    out["ti_mean"], out["ti_rep"] = out["sigma_mean"] / out.index, out["sigma_rep"] / out.index
    return out


def judged_bins(vref: float, rated_ws: float | None = None, cut_out: float | None = None) -> tuple:
    """The wind speeds over which turbulence is set beside the class: from 60 % of rated wind speed to cut-out when the turbine is
    known, else 0.2 to 0.4 Vref."""
    return (0.6 * rated_ws, cut_out) if rated_ws and cut_out else (0.2 * vref, 0.4 * vref)


def wake_sigma(v, d, ct, sigma):
    """Standard deviation of the wind in a neighbour's wake, d rotor diameters behind it (Frandsen)."""
    return np.sqrt((np.asarray(v, float) / (1.5 + 0.8 * np.asarray(d, float) / np.sqrt(ct))) ** 2 + np.asarray(sigma, float) ** 2)


def effective_sigma(v, sigma, ct, neighbours, m: float = 10.0, rose=None) -> np.ndarray:
    """Effective standard deviation at one turbine for each wind speed. v, sigma (ambient, representative) and ct: arrays by wind
    speed. neighbours: [(distance in rotor diameters, bearing in degrees)]. rose: share of the time by degree, [speed,
    360] or [360]; None: the same from everywhere. In the overlap of two wakes the stronger counts."""
    v, sigma = np.asarray(v, float), np.asarray(sigma, float)
    ct = np.clip(np.asarray(ct, float), 1e-4, 1.0)
    fine = np.arange(0.0, 360.0, 0.2) + 0.1
    s = np.repeat(sigma[:, None], len(fine), axis=1)
    for d, bearing in neighbours:
        if d >= WAKE_REACH_D or d <= 0:
            continue
        inside = np.abs((fine - bearing + 180.0) % 360.0 - 180.0) < WAKE_DEG / 2.0
        s[:, inside] = np.maximum(s[:, inside], wake_sigma(v, d, ct, sigma)[:, None])
    if rose is None:
        p = np.full((len(v), len(fine)), 1.0 / len(fine))
    else:
        p = np.atleast_2d(np.asarray(rose, float))[:, np.minimum(np.rint(fine).astype(int) % 360, 359)]
        p = np.broadcast_to(p, (len(v), len(fine)))
        p = p / p.sum(axis=1, keepdims=True)
    return (p * s ** m).sum(axis=1) ** (1.0 / m)


def neighbours_of(i: int, x, y, rotor_m: float) -> list:
    """[(distance in rotor diameters, bearing)] of the turbines within the reach of a wake, the nearest first."""
    dx, dy = np.asarray(x, float) - x[i], np.asarray(y, float) - y[i]
    d = np.hypot(dx, dy) / rotor_m
    b = np.degrees(np.arctan2(dx, dy)) % 360.0
    return sorted((float(d[j]), float(b[j])) for j in range(len(d)) if j != i and 0 < d[j] < WAKE_REACH_D)


def rose_by_speed(v, centres, f, A, k) -> np.ndarray:
    """[wind speed, 360]: how the time at each wind speed is shared among the directions, from the sector Weibulls."""
    from .. import climate as _climate  # noqa: PLC0415
    _, fd, Ad, kd = _climate.expand_degrees(*(np.asarray(q, float) for q in (centres, f, A, k)))
    v = np.asarray(v, float)[:, None]
    p = fd * kd / Ad * (v / Ad) ** (kd - 1) * np.exp(-(v / Ad) ** kd)
    tot = p.sum(axis=1, keepdims=True)
    return np.where(tot > 0, p / np.where(tot > 0, tot, 1.0), 1.0 / 360.0)


# ---------- shear, ground ----------

def shear_range(heights: dict, wd: pd.Series | None = None, least_ws: float = 3.0) -> dict | None:
    """The power-law exponent between the top height and the one nearest to half of it: for all records, by sector (12) and by
    hour of the day. heights: {metres: wind speed series}."""
    if len(heights) < 2:
        return None
    top = max(heights)
    low = min((h for h in heights if top / h >= 1.15), key=lambda h: abs(h - top / 2.0), default=None)
    if low is None:
        return None
    a, b = heights[top], heights[low]
    ok = a.notna() & b.notna() & (a >= least_ws) & (b > 0)
    if int(ok.sum()) < 500:
        return None
    ln = math.log(top / low)
    alpha = lambda q: float(np.log(a[q].mean() / b[q].mean()) / ln)  # noqa: E731
    out = {"top": float(top), "low": float(low), "all": alpha(ok), "records": int(ok.sum()), "sectors": {}, "hours": {}}
    for h in range(24):
        q = ok & (a.index.hour == h)
        if int(q.sum()) >= 50:
            out["hours"][h] = alpha(q)
    if wd is not None:
        sec = (np.floor(((wd + 15.0) % 360.0) / 30.0)).where(wd.notna())
        for n in range(12):
            q = ok & (sec == n)
            if int(q.sum()) >= 200:
                out["sectors"][30 * n] = alpha(q)
    return out


def inflow(grid, x: float, y: float, hub_m: float, directions=None) -> dict:
    """The slope of a plane through the foot of the turbine, fitted to the ground within five hub heights, along each wind
    direction: positive when the wind comes uphill. directions: share of the time by degree (360), for the mean."""
    r = 5.0 * hub_m
    X, Y = grid.mesh()
    near = np.hypot(X - x, Y - y) <= r
    edge = min(x - grid.x[0], grid.x[-1] - x, y - grid.y[0], grid.y[-1] - y)
    if int(near.sum()) < 12 or edge < 0.9 * r:
        return {"known": False, "why": "the terrain grid is too coarse or ends too near"}
    z0 = float(grid.sample(x, y))
    M = np.column_stack([X[near] - x, Y[near] - y])
    dz = np.asarray(grid.elev, float)[near] - z0
    (sx, sy), *_ = np.linalg.lstsq(M, dz, rcond=None)
    deg = np.arange(360.0)
    rad = np.radians(deg)
    slope = np.degrees(np.arctan(-(sx * np.sin(rad) + sy * np.cos(rad))))             # wind from deg blows towards deg + 180
    w = np.full(360, 1.0 / 360.0) if directions is None else np.asarray(directions, float) / np.sum(directions)
    left = dz - M @ np.array([sx, sy])
    return {"known": True, "steepest_deg": float(np.degrees(np.arctan(math.hypot(sx, sy)))), "worst_from_deg": float(deg[int(np.argmax(slope))]), "mean_abs_deg": float((w * np.abs(slope)).sum()),
            "roughest_m": float(np.abs(left).max()), "radius_m": r}


# ---------- item by item ----------

def item(name: str, site: str, limit: str, state: str, basis: str) -> dict:
    assert state in ("within", "outside", "not known")
    return {"item": name, "site": site, "limit": limit, "state": state, "basis": basis}


def beside(value, lo=None, hi=None) -> str:
    if value is None or (lo is None and hi is None) or not np.isfinite(value):
        return "not known"
    return "within" if (lo is None or value >= lo - 1e-9) and (hi is None or value <= hi + 1e-9) else "outside"


def extreme_items(lim: dict, ex: dict, to_hub: float, rho: float | None, ratio: float = 1.0) -> list:
    """The 50-year wind and the gust at the hub of one position. to_hub: what carries the record's height to the hub."""
    vref, vg = lim["vref_ms"], lim["ve50_ms"]
    if ex["best"] is None:
        return [item("50-year wind, 10-minute mean", "not given", f"at most {vref:g} m/s", "not known", ex["refused"]), item("50-year gust, 3 seconds", "not given", f"at most {vg:g} m/s", "not known", "needs the 50-year wind")]
    v, lo, hi = (x * to_hub * ratio for x in (ex["best"]["v50"], *ex["range"]))
    judge = lambda best, top, limit: "outside" if best > limit + 1e-9 else "within" if top <= limit + 1e-9 else "not known"  # noqa: E731
    out = [item("50-year wind, 10-minute mean", f"{v:.1f} m/s ({lo:.1f} to {hi:.1f})", f"at most {vref:g} m/s", judge(v, hi, vref),
                f"the highest of the ways that rest on maxima ({ex['best']['method']}), {ex['coverage']['valid_years']:.1f} years; in brackets the 90 % ranges of them all"
                + ("; the limit lies inside the range, so this record cannot settle it" if v <= vref < hi else "")
                + ("" if rho is None else f"; the same push at {RHO0:g} kg/m³ as {v * math.sqrt(rho / RHO0):.1f} m/s"))]
    g = ex.get("gust_factor")
    used = max(GUST, g or 0.0)
    out.append(item("50-year gust, 3 seconds", f"{v * used:.1f} m/s", f"at most {vg:g} m/s", judge(v * used, hi * used, vg), f"{used:.2f} x the 50-year wind"
                    + (f"; measured gusts were {g:.2f} times the mean in the strongest records" if g else "; no gusts in the record, so the standard's own factor")))
    return out


def wind_items(lim: dict, mean_hub: float | None, k: float | None) -> list:
    out = [item("Yearly mean wind at the hub", "not known" if mean_hub is None else f"{mean_hub:.2f} m/s", "not given" if lim["vave_ms"] is None else f"at most {lim['vave_ms']:g} m/s",
                beside(mean_hub, hi=lim["vave_ms"]), "class mean wind: 0.2 Vref" if "vave_ms" not in lim["typed"] else "limit as typed")]
    if mean_hub and k and lim["vave_ms"]:
        v = np.arange(0.2 * lim["vref_ms"], 0.4 * lim["vref_ms"] + 0.01, 0.5)
        A = mean_hub / math.gamma(1 + 1 / k)
        # The time above each speed, not the density at it: a site calmer than its class has more hours right at the class's mean wind.
        r = np.exp(-(v / A) ** k) / np.exp(-math.pi / 4 * (v / lim["vave_ms"]) ** 2)
        i = int(np.argmax(r))
        out.append(item("Time in strong wind", f"up to {100 * r[i]:.0f} % of the class's, above {v[i]:g} m/s", "at most 100 %", beside(float(r[i]), hi=1.0),
                        f"share of the time above each speed from {v[0]:g} to {v[-1]:g} m/s; Weibull shape {k:.2f} against the class's Rayleigh distribution"))
    elif mean_hub:
        out.append(item("Time in strong wind", "not known", "at most the class's", "not known", "no Weibull shape"))
    return out


def turbulence_item(name: str, bins: pd.DataFrame | None, sigma, lim: dict, band: tuple, basis: str) -> tuple:
    """(item, rows by wind speed). sigma: representative or effective standard deviation for each bin."""
    if lim["iref"] is None:
        return item(name, "not judged", "not given", "not known", "the turbine has no turbulence class"), []
    if bins is None or not len(bins):
        return item(name, "not known", f"class curve, Iref {lim['iref']:g}", "not known", "no standard deviations in the record"), []
    v = bins.index.to_numpy(float)
    top = class_sigma(v, lim["iref"])
    s = np.asarray(sigma, float)
    enough = (bins["records"].to_numpy() >= BIN_RECORDS) & np.isfinite(s)
    in_band = (v >= band[0] - 0.5) & (v <= band[1] + 0.5)
    rows = [{"ws": float(a), "records": int(n), "ti": float(b / a) if np.isfinite(b) else None, "class_ti": float(c / a), "judged": bool(e and i), "over": bool(b > c) if np.isfinite(b) else None}
            for a, n, b, c, e, i in zip(v, bins["records"], s, top, enough, in_band)]
    use = enough & in_band
    if not use.any():
        return item(name, "not known", f"class curve, Iref {lim['iref']:g}", "not known", f"no bin from {band[0]:.0f} to {band[1]:.0f} m/s holds {BIN_RECORDS} records"), rows
    r = np.where(use, s / top, -1.0)
    j = int(np.argmax(r))
    over = [f"{a:g}" for a in v[use & (s > top)]]
    missing = [a for a in range(int(math.ceil(band[0])), int(math.floor(band[1])) + 1) if a not in set(v[use].astype(int))]
    said = basis + f"; judged from {v[use][0]:g} to {v[use][-1]:g} m/s"
    said += f"; above the class at {', '.join(over)} m/s" if over else ""
    said += f"; too few records at {missing[0]:g} m/s" + (f" to {missing[-1]:g} m/s" if len(missing) > 1 else "") if missing else ""
    return item(name, f"{100 * s[j] / v[j]:.1f} % at {v[j]:g} m/s, " + ("furthest over the limit" if over else "nearest to the limit"), f"{100 * top[j] / v[j]:.1f} % there (Iref {lim['iref']:g})", "outside" if over else "within", said), rows


def shear_item(lim: dict, sh: dict | None) -> dict:
    lo, hi = lim["shear_min"], lim["shear_max"]
    limit = "not given" if hi is None else f"{lo:g} to {hi:g}"
    if sh is None:
        return item("Wind shear exponent", "not known", limit, "not known", "needs the wind at two heights at least 15 % apart")
    said = f"{sh['low']:g} to {sh['top']:g} m, wind above 3 m/s"
    for key, what in (("sectors", "by direction"), ("hours", "by hour of the day")):
        if sh[key]:
            said += f"; {what} {min(sh[key].values()):.2f} to {max(sh[key].values()):.2f}"
    return item("Wind shear exponent", f"{sh['all']:.3f}", limit, beside(sh["all"], lo, hi) if hi is not None else "not known", said)


def inflow_item(lim: dict, fl: dict | None) -> dict:
    hi = lim["inflow_max_deg"]
    limit = "not given" if hi is None else f"at most {hi:g}°"
    if not fl or not fl["known"]:
        return item("Inflow angle", "not known", limit, "not known", (fl or {}).get("why") or "no terrain given")
    return item("Inflow angle", f"{fl['steepest_deg']:.1f}° at most", limit, beside(fl["steepest_deg"], hi=hi),
                f"slope of a plane fitted to the ground within {fl['radius_m']:.0f} m, wind from {fl['worst_from_deg']:.0f}°; {fl['mean_abs_deg']:.1f}° on average. The flow at the hub follows the ground less than this")


def air_items(lim: dict, rho: float | None, temp: pd.Series | None, t: Turbine | None = None, basis: str = "") -> list:
    dm = lim["density_max_kg_m3"]
    out = [item("Air density at the hub", "not known" if rho is None else f"{rho:.3f} kg/m³", "not given" if dm is None else f"at most {dm:g} kg/m³", beside(rho, hi=dm), basis or "yearly mean")]
    lo, hi = lim["temp_min_c"], lim["temp_max_c"]
    limit = "not given" if lo is None and hi is None else f"{'' if lo is None else f'{lo:g}'} to {'' if hi is None else f'{hi:g}'} °C"
    if temp is None or not temp.notna().any():
        return out + [item("Air temperature", "not known", limit, "not known", "no temperature in the record")]
    x = temp.dropna()
    beyond = (x < lo if lo is not None else False) | (x > hi if hi is not None else False)
    hours = float(np.mean(beyond)) * 8766.0 if np.ndim(beyond) else 0.0
    said = f"{len(x):,} records; {hours:.0f} hours a year outside the limits" if np.ndim(beyond) else f"{len(x):,} records"
    for end, tail in ((x.min(), x.quantile(0.001)), (x.max(), x.quantile(0.999))):
        if abs(end - tail) > 10.0:
            said += f"; {end:.1f} °C stands more than 10 degrees from nearly all the others: check the thermometer's record"
    if t is not None and t.temperature.max_c is not None:
        said += f"; this turbine stops above {t.temperature.max_c:g} °C"
    return out + [item("Air temperature", f"{x.min():.1f} to {x.max():.1f} °C", limit, "not known" if lo is None and hi is None else "outside" if hours >= 1.0 else "within", said)]


_models.register(_models.Model(
    "class_screening", "suitability", "Site figures beside the limits of a design class",
    "The 50-year wind from independent storms (Cook 1982, Harris 1999), representative turbulence by wind speed, effective turbulence after Frandsen, shear, inflow angle, density and "
    "temperature, each beside the limits of IEC 61400-1 classes or limits typed by the user.",
    "The mast's checked time series (wind speeds, standard deviations, temperature), the turbine and its class; the layout and the terrain for wakes and inflow.",
    "Storms are alike and independent, and their squared speeds fall off exponentially; the standard deviation of the wind does not change with height; one kind of turbine. No loads are worked out.",
    "Seconds.", "MIT (part of Bohemian Wind)", "bohemian_wind/turbines/suitability.py", label="Experimental",
    evidence_ref="docs/methods/turbine-suitability.md", evidence="Each formula against scipy, PyWake or a hand calculation (docs/methods/turbine-suitability.md); the 50-year wind has no measurement to be checked against.", default=True, version=lambda: "1"))
