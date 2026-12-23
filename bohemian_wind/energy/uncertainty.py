"""The uncertainty of a wind farm's energy, component by component, and the exceedance levels that follow from it.

Two things are kept apart from the first line to the last. How well the long-term mean is known: errors of the sensors,
of the long-term correction, of the wind map, of the power curve. They are the same in every year, and no number of years
makes them smaller. And how much one year differs from the next: that is the weather, and it averages out over years. A
P90 over one year holds both; a P90 of the long-term mean holds only the first.

A component is one standard deviation (1 sigma), in per cent of the wind speed or of the energy, with a basis (calculated,
measured or assumed), a distribution and a source in words. A component of the wind speed is carried into the energy by
the sensitivity: how many per cent the energy changes for one per cent of wind speed, or, when the hourly output is
given, the farm's own energy at every wind speed (its power function), which is not a straight line.

Two ways to combine them
- analytical: sigma^2 = sum over i, j of s_i s_j r_ij, with r the correlation of the errors. Normal, straight lines. With
  every r at nought it is the root of the sum of squares, the program's own rule (budget.uncertainty).
- Monte Carlo: many farms are drawn, each with its own error in every component (linked as the matrix says, through
  a Gaussian copula) and its own run of years; the energy of each is worked out and the levels are counted. It takes
  distributions that are not normal and a sensitivity that is not a straight line. With straight lines the errors add, as
  in the analytical way; with the farm's power function the errors of the energy act on what the wind gives. The draw is
  seeded: the same inputs give the same figures. Every level comes with its sampling error, from the order statistics of the draw.

The mean of n years: the year-to-year sigma over the root of n when years are independent. With a link of rho from one
year to the next (first-order autoregressive), the variance of the mean is sigma^2 / n x (1 + 2 sum (1 - k/n) rho^k).

Correlations: the matrix is the user's to give. It must be symmetric, with ones on the diagonal and no set of links that
cannot all be true at once (positive semi-definite). One that is not is refused, and mended only when asked, to the
nearest matrix that can be (N. J. Higham, Computing the nearest correlation matrix, IMA Journal of Numerical Analysis 22,
329-343, 2002), with the largest change reported.

Where it does not apply (allowed): over complex terrain and at a site without measurements the program gives no
exceedance level at all (energy/exceedance.py).

[COMPLIANCE] Exceedance levels of a developer's screening estimate, most of whose components are assumed. Not an
accredited or bankable assessment, and not for financing decisions.
"""
from __future__ import annotations

import csv
import math
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from . import EnergyError, budget, exceedance

SPEED, ENERGY = "speed", "energy"
DISTS = ("normal", "triangular", "uniform", "lognormal")
BASES = ("calculated", "measured", "assumed", "not considered")
GROUPS = (("measurement", "Measurement"), ("data_recovery", "Data recovery"), ("reference", "Reference data"), ("long_term", "Long-term correction"),
          ("interannual", "Year-to-year variability"), ("climate", "Future climate"), ("vertical", "Vertical extrapolation"), ("horizontal", "Horizontal extrapolation and flow"),
          ("wake", "Wakes"), ("power_curve", "Power curve"), ("losses", "Losses"), ("model", "Model"))
NAMES = dict(GROUPS)
YEARLY = "interannual"                                        # the one component that averages out over the years
PERIODS = (1, 5, 10, 20)
LEVELS = (50, 75, 90, 95, 99)
Z = {50: 0.0, 75: budget.Z75, 90: budget.Z90, 95: 1.6449, 99: 2.3263}      # P75 and P90 as everywhere in the program
MONTE_CARLO_N, SEED = 100_000, 20261223
FACTORS = np.round(np.arange(0.40, 1.601, 0.01), 2)          # wind speed factors a farm's power function is read at

TODAY = {budget.MEASUREMENT: "measurement", budget.LONG_TERM: "long_term", budget.REFERENCE: "reference", budget.REFERENCE_TWO: "reference",
         budget.VERTICAL: "vertical", budget.HORIZONTAL: "horizontal", "Wake model": "wake", "Other losses": "losses"}


@dataclass
class Component:
    group: str
    name: str
    sigma_pct: float | None                # 1 sigma; None when not considered
    unit: str = SPEED
    dist: str = "normal"
    basis: str = "assumed"
    source: str = ""


def component(group, name=None, sigma_pct=None, unit=SPEED, dist="normal", basis="assumed", source="") -> Component:
    low = str(group or "").strip().lower()
    group = next((k for k, n in GROUPS if low in (k, n.lower())), low)
    if group not in NAMES:
        raise EnergyError(f"'{low}' is not a kind of uncertainty. The kinds are: {', '.join(NAMES)}.")
    name = str(name or NAMES[group]).strip()
    unit, dist, basis = (str(v or d).strip().lower() for v, d in ((unit, SPEED), (dist, "normal"), (basis, "assumed")))
    for v, allowed, what in ((unit, (SPEED, ENERGY), "unit"), (dist, DISTS, "distribution"), (basis, BASES, "basis")):
        if v not in allowed:
            raise EnergyError(f"'{name}' has the {what} '{v}'. Use one of: {', '.join(allowed)}.")
    if sigma_pct is None or str(sigma_pct).strip() == "" or basis == "not considered":
        if basis != "not considered":
            raise EnergyError(f"'{name}' has no figure. Give 1 sigma in per cent, or the basis 'not considered'.")
        return Component(group, name, None, unit, dist, basis, str(source or "").strip())
    try:
        s = float(sigma_pct)
    except (TypeError, ValueError):
        raise EnergyError(f"The uncertainty of '{name}' is not a number.") from None
    if not (math.isfinite(s) and 0.0 <= s <= 60.0):
        raise EnergyError(f"The uncertainty of '{name}' is {s:g} %. Give 1 sigma from 0 to 60 %.")
    source = str(source or "").strip()
    if basis in ("calculated", "measured") and not source:
        raise EnergyError(f"'{name}' is called {basis}: say in 'source' how.")
    return Component(group, name, s, unit, dist, basis, source)


def from_budget(speed_terms: dict | None = None, energy_terms: dict | None = None, iav_speed: float = budget.DEFAULT_IAV_SPEED) -> list:
    """The program's own terms (budget.uncertainty) as components, in the same order, and the year-to-year one last."""
    out = [component(TODAY.get(n, "model"), n, v, SPEED, source="the program's working assumption")
           for n, v in (budget.DEFAULT_SPEED_UNCERTAINTY if speed_terms is None else speed_terms).items()]
    out += [component(TODAY.get(n, "power_curve" if "power curve" in n.lower() else "model"), n, v, ENERGY, source="the program's working assumption")
            for n, v in (budget.DEFAULT_ENERGY_UNCERTAINTY if energy_terms is None else energy_terms).items()]
    return out + [component(YEARLY, "Year-to-year variability of the wind", iav_speed, SPEED, source="the program's working assumption")]


def lasting(components: list) -> list:
    """The components that are the same in every year, those with a figure."""
    return [c for c in components if c.group != YEARLY and c.sigma_pct is not None]


def yearly(components: list) -> Component | None:
    rows = [c for c in components if c.group == YEARLY and c.sigma_pct is not None]
    if len(rows) > 1:
        raise EnergyError("Year-to-year variability stands in more than one row: keep one.")
    return rows[0] if rows else None


def twice(components: list) -> list:
    """What a table of components may hold twice, in words."""
    out, on = [], [c for c in components if c.sigma_pct]
    names = [c.name.lower() for c in on]
    for n in sorted({n for n in names if names.count(n) > 1}):
        raise EnergyError(f"'{n}' stands in the table twice. Keep one row.")
    if any(c.group == "data_recovery" for c in on) and any(c.group == "measurement" and "recovery" in c.name.lower() for c in on):
        out.append("Data recovery has a row of its own and is named in the measurement row as well: take it out of one of them.")
    unc = [c for c in on if c.group == "long_term" and "no long-term correction" in c.source.lower()]
    if unc and any(c.group == "reference" for c in on):
        out.append("There is no long-term correction, and yet a row for the reference data: without a correction there is no reference to doubt.")
    return out


# ---------- where no exceedance level may be given ----------

def allowed(complex_terrain: bool | None = None, measured: bool | None = None, layout: dict | None = None) -> None:
    """Refuses, in the program's own words, over complex terrain and without measurements. layout: a layout result, whose
    own flags decide; without one the two answers must be given."""
    no_mast = f"N{exceedance.kept_layout({}, {'uncertainty': None})[1][1:]}. A site without measurements has a range, not exceedance levels."
    if layout is not None:
        if layout.get("uncertainty") is None:
            raise EnergyError(no_mast)
        reason = exceedance.held_back(layout)
        if reason:
            raise EnergyError(f"No P75, no P90 and no energy uncertainty: {exceedance.instead(reason)}. {exceedance.why(layout, reason)}")
        return
    if measured is None or complex_terrain is None:
        raise EnergyError("Say whether the wind was measured at the site and whether the terrain is complex: without measurements, or over complex terrain, no P75 or P90 is given.")
    if not measured:
        raise EnergyError(no_mast)
    if complex_terrain:
        raise EnergyError(f"No P75, no P90 and no energy uncertainty: {exceedance.INSTEAD}. Over complex terrain the program's way of carrying the wind's uncertainty into the "
                          "energy is not reliable.")


# ---------- correlation ----------

def correlation(names: list, pairs: dict | None = None) -> np.ndarray:
    """The matrix for components `names`, all independent but for `pairs` {(name, name): r}."""
    r = np.eye(len(names))
    for (a, b), v in (pairs or {}).items():
        i, j = names.index(a), names.index(b)
        r[i, j] = r[j, i] = float(v)
    return r


def lowest(r: np.ndarray) -> float:
    return float(np.linalg.eigvalsh(r).min())


def nearest_correlation(a: np.ndarray, tol: float = 1e-10, rounds: int = 2000) -> np.ndarray:
    """The correlation matrix nearest to a symmetric one (Higham 2002: alternating projections with Dykstra's step)."""
    y, ds = (a + a.T) / 2.0, np.zeros_like(a)
    for _ in range(rounds):
        r = y - ds
        w, v = np.linalg.eigh(r)
        x = (v * np.maximum(w, 0.0)) @ v.T
        ds = x - r
        was, y = y, x.copy()
        np.fill_diagonal(y, 1.0)
        if np.abs(y - was).max() < tol:
            break
    w, v = np.linalg.eigh(y)                                  # the last crumbs below nought taken off
    x = (v * np.maximum(w, 0.0)) @ v.T
    d = np.sqrt(np.diag(x))
    return x / np.outer(d, d)


def checked(r, n: int, repair: bool = False) -> tuple:
    """(the matrix, what was changed, or ""). Refuses what is not a correlation matrix, unless told to mend it."""
    r = np.asarray(r, dtype=float)
    if r.shape != (n, n):
        raise EnergyError(f"The correlation matrix is {r.shape[0]} by {r.shape[-1]} and there are {n} components.")
    if not np.isfinite(r).all() or np.abs(r).max() > 1.0 + 1e-12:
        raise EnergyError("A correlation is a number from -1 to 1.")
    if np.abs(r - r.T).max() > 1e-9:
        i, j = np.unravel_index(int(np.abs(r - r.T).argmax()), r.shape)
        raise EnergyError(f"The correlation matrix is not symmetric: row {i + 1}, column {j + 1} says {r[i, j]:g} and row {j + 1}, column {i + 1} says {r[j, i]:g}.")
    if np.abs(np.diag(r) - 1.0).max() > 1e-9:
        raise EnergyError("A component is fully correlated with itself: the diagonal of the correlation matrix must be 1.")
    if n and lowest(r) < -1e-9:
        if not repair:
            raise EnergyError(f"These correlations cannot all be true at once (the matrix has a negative eigenvalue, {lowest(r):.3f}). Change one, or ask for the nearest "
                              "matrix that can be.")
        fixed = nearest_correlation(r)
        return fixed, f"The correlations could not all be true at once: they were moved to the nearest set that can be, by up to {np.abs(fixed - r).max():.2f}."
    return r, ""


def read_correlation(path, components: list) -> np.ndarray:
    """A CSV: either the square table this module writes (names in the first row and column), or rows of a, b, rho, where a
    and b are the names or the kinds of components (a kind stands for every component of it)."""
    names = [c.name for c in components]
    rows = [r for r in csv.reader(Path(path).read_text(encoding="utf-8-sig").splitlines()) if any(x.strip() for x in r)]
    if len(rows) < 2:
        raise EnergyError(f"{Path(path).name} holds no correlation.")
    number = lambda t: float(str(t).strip())  # noqa: E731
    head = [x.strip() for x in rows[0]]
    try:
        if [h.lower() for h in head[:3]] == ["a", "b", "rho"]:
            def hits(t):
                t = t.strip()
                got = [i for i, c in enumerate(components) if t.lower() in (c.name.lower(), c.group, NAMES[c.group].lower())]
                if not got:
                    raise EnergyError(f"{Path(path).name}: there is no component '{t}'. They are: {'; '.join(names)}.")
                return got
            r = np.eye(len(names))
            for row in rows[1:]:
                for i in hits(row[0]):
                    for j in hits(row[1]):
                        if i != j:
                            r[i, j] = r[j, i] = number(row[2])
            return r
        if sorted(head[1:]) != sorted(names) or sorted(x[0].strip() for x in rows[1:]) != sorted(names):
            raise EnergyError(f"{Path(path).name} does not name the same components as the table. They are: {'; '.join(names)}.")
        r = np.zeros((len(names), len(names)))
        for row in rows[1:]:
            for h, v in zip(head[1:], row[1:]):
                r[names.index(row[0].strip()), names.index(h)] = number(v)
        return r
    except (ValueError, IndexError) as e:
        raise EnergyError(f"{Path(path).name} has a cell that is not a number, or a row too short ({e}).") from e


def write_correlation(r, components: list, path) -> str:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow([""] + [c.name for c in components])
        for c, row in zip(components, np.asarray(r)):
            w.writerow([c.name] + [f"{v:.6g}" for v in row])
    return Path(path).name


COLUMNS = ("group", "name", "sigma_pct", "unit", "dist", "basis", "source")


def write_components(components: list, path) -> str:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, COLUMNS, lineterminator="\n")
        w.writeheader()
        for c in components:
            w.writerow({**asdict(c), "sigma_pct": "" if c.sigma_pct is None else repr(float(c.sigma_pct))})
    return Path(path).name


def read_components(path) -> list:
    rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(Path(path).read_text(encoding="utf-8-sig").splitlines())]
    if not rows:
        raise EnergyError(f"{Path(path).name} holds no component.")
    unknown = sorted(set(rows[0]) - set(COLUMNS))
    if unknown:
        raise EnergyError(f"{Path(path).name} has a column '{unknown[0]}' the program does not know. Its columns are: {', '.join(COLUMNS)}.")
    return [component(**r) for r in rows]


# ---------- the two ways ----------

def years_share(n: int, autocorrelation: float = 0.0) -> float:
    """Variance of the mean of n years over the variance of one, when each year is linked to the one before."""
    if not -1.0 < autocorrelation < 1.0:
        raise EnergyError("The link from one year to the next is a number between -1 and 1.")
    return (1.0 + 2.0 * sum((1.0 - k / n) * autocorrelation ** k for k in range(1, n))) / n


def energy_sigmas(components: list, sensitivity: float) -> np.ndarray:
    return np.array([c.sigma_pct * (sensitivity if c.unit == SPEED else 1.0) for c in components], dtype=float)


def combined(sig: np.ndarray, r: np.ndarray | None = None) -> float:
    return math.sqrt(max(float(sig @ sig) if r is None else float(sig @ r @ sig), 0.0))


def analytical(components: list, p50: float, sensitivity: float, r: np.ndarray | None = None, autocorrelation: float = 0.0, periods=PERIODS) -> dict:
    """Sigmas in per cent of the energy and the levels in the unit of p50: {"long_term": ..., 1: ..., 10: ...}."""
    long = combined(energy_sigmas(lasting(components), sensitivity), r)
    y = yearly(components)
    yr = float(energy_sigmas([y], sensitivity)[0]) if y else 0.0
    sig = {"long_term": long, **{n: math.sqrt(long ** 2 + yr ** 2 * years_share(n, autocorrelation)) for n in periods}}
    return {"sigma_pct": sig, "yearly_pct": yr, "levels": {k: {p: p50 * (1.0 - Z[p] * s / 100.0) for p in LEVELS} for k, s in sig.items()}}


def shares(components: list, sensitivity: float, r: np.ndarray | None = None, years: int | None = None, autocorrelation: float = 0.0) -> list:
    """Each component's share of the variance (of the long-term mean, or of the mean of `years` years), the largest first: its
    own square and half of what it shares with each other one. The shares add to 100 %; one can be negative when it offsets
    another."""
    comps = lasting(components)
    sig = energy_sigmas(comps, sensitivity)
    r = np.eye(len(sig)) if r is None else r
    part = list(sig * (r @ sig))
    rows = [{"name": c.name, "group": c.group, "sigma_energy_pct": float(s), "variance": float(v)} for c, s, v in zip(comps, sig, part)]
    y = yearly(components)
    if years and y:
        s = float(energy_sigmas([y], sensitivity)[0])
        rows.append({"name": y.name, "group": y.group, "sigma_energy_pct": s * math.sqrt(years_share(years, autocorrelation)), "variance": s * s * years_share(years, autocorrelation)})
    total = sum(x["variance"] for x in rows)
    for x in rows:
        x["share_pct"] = 100.0 * x["variance"] / total if total > 0 else 0.0
        x["sigma_without_pct"] = math.sqrt(max(total - x["variance"], 0.0)) if np.allclose(r, np.eye(len(sig))) else None
    if rows and rows[0]["sigma_without_pct"] is None:                     # with links, taking one out changes the others' part
        for i in range(len(comps)):
            keep = [j for j in range(len(comps)) if j != i]
            rows[i]["sigma_without_pct"] = math.sqrt(max(float(sig[keep] @ r[np.ix_(keep, keep)] @ sig[keep]) + sum(x["variance"] for x in rows[len(comps):]), 0.0))
        for x in rows[len(comps):]:
            x["sigma_without_pct"] = combined(sig, r)
    return sorted(rows, key=lambda x: -x["share_pct"])


def drawn(z: np.ndarray, sigma: float, dist: str) -> np.ndarray:
    """Relative errors with mean nought and standard deviation sigma (a fraction), from standard normal numbers."""
    from scipy.special import ndtr  # noqa: PLC0415
    if dist == "normal":
        return sigma * z
    if dist == "lognormal":                                    # a factor with mean 1: it can never go below nought
        t = math.log1p(sigma ** 2)
        return np.exp(math.sqrt(t) * z - t / 2.0) - 1.0
    u = ndtr(z)
    if dist == "uniform":
        return sigma * math.sqrt(3.0) * (2.0 * u - 1.0)
    half = sigma * math.sqrt(6.0)                              # triangular, symmetric
    return np.where(u < 0.5, half * (np.sqrt(2.0 * u) - 1.0), half * (1.0 - np.sqrt(2.0 * (1.0 - u))))


def monte_carlo(components: list, p50: float, sensitivity: float, r: np.ndarray | None = None, autocorrelation: float = 0.0, periods=PERIODS, n: int = MONTE_CARLO_N,
                seed: int = SEED, power=None) -> dict:
    """The levels counted from n drawn farms. power: (speed factors, energy over the central energy), the farm's own power
    function, in place of the straight line with the slope `sensitivity`."""
    if not 1000 <= n <= 2_000_000:
        raise EnergyError("The number of draws must be from 1,000 to 2,000,000.")
    rng = np.random.default_rng(int(seed))
    comps, y = lasting(components), yearly(components)
    speed, energy = np.zeros(n), np.zeros(n)
    if comps:
        z = rng.standard_normal((n, len(comps)))
        if r is not None:
            w, v = np.linalg.eigh(r)
            z = z @ (v * np.sqrt(np.maximum(w, 0.0))).T
        for i, c in enumerate(comps):
            e = drawn(z[:, i], c.sigma_pct / 100.0, c.dist)
            if c.unit == SPEED:
                speed += e
            else:
                energy += e
    if power is None:                                          # straight lines: every error adds, as in the analytical way
        of = lambda d, e: 1.0 + sensitivity * d + e  # noqa: E731
        outside = 0.0
    else:                                                      # the wind through the farm's curve, the other errors on what it gives
        f, ratio = np.asarray(power[0], dtype=float), np.asarray(power[1], dtype=float)
        of = lambda d, e: np.interp(1.0 + d, f, ratio) * (1.0 + e)  # noqa: E731
        outside = float(((1.0 + speed < f[0]) | (1.0 + speed > f[-1])).mean())
    out = {"long_term": of(speed, energy)}
    total, link = np.zeros(n), None
    for k in range(1, max(periods) + 1):
        if y is None:
            anomaly = 0.0
        else:                                                  # one year after another, each linked to the last
            e = rng.standard_normal(n)
            link = e if link is None else autocorrelation * link + math.sqrt(1.0 - autocorrelation ** 2) * e
            anomaly = drawn(link, y.sigma_pct / 100.0, y.dist)
        total += of(speed, energy + anomaly) if y is not None and y.unit == ENERGY else of(speed + anomaly, energy)
        if k in periods:
            out[k] = total / k
    levels, errors, steps = {}, {}, []
    for key, v in out.items():
        s = np.sort(v)
        levels[key] = {p: float(p50 * np.quantile(s, 1 - p / 100.0)) for p in LEVELS}
        errors[key] = {p: p50 * _sampling_error(s, 1 - p / 100.0) for p in LEVELS}
    for part in (n // 16, n // 8, n // 4, n // 2, n):
        s = np.sort(out[1][:part])
        steps.append({"draws": part, "p50": float(p50 * np.quantile(s, 0.5)), "p90": float(p50 * np.quantile(s, 0.1)), "p90_error": p50 * _sampling_error(s, 0.1)})
    return {"levels": levels, "sampling_error": errors, "convergence": steps, "sigma_pct": {k: float(100 * v.std(ddof=1)) for k, v in out.items()},
            "mean": {k: float(p50 * v.mean()) for k, v in out.items()}, "outside_share": outside, "draws": n, "seed": int(seed),
            "one_year": {p: float(p50 * np.quantile(out[1], p / 100.0)) for p in range(1, 100)}, "sample": out}


def _sampling_error(s: np.ndarray, q: float) -> float:
    """1 sigma of a level counted from a sorted draw: a quarter of the distance between the ranks two binomial standard
    deviations below and above it. It asks nothing of the distribution."""
    n = len(s)
    d = 2.0 * math.sqrt(n * q * (1 - q))
    lo, hi = max(0, int(math.floor(n * q - d))), min(n - 1, int(math.ceil(n * q + d)))
    return float(s[hi] - s[lo]) / 4.0


# ---------- writing the figures ----------

def decimals(sigma: float) -> int:
    """How many decimals a figure deserves: those that leave its uncertainty two significant digits (as the Guide to the
    expression of uncertainty in measurement, JCGM 100:2008, section 7.2.6, advises). Negative: rounded to tens."""
    return 0 if not (sigma > 0 and math.isfinite(sigma)) else 1 - int(math.floor(math.log10(sigma)))


def honest(value: float, sigma: float) -> str:
    d = decimals(sigma)
    return f"{round(value, d):,.{max(d, 0)}f}"
