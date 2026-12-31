"""Which long-term method, with which reference, do the measurements themselves support?

Every method is tested on hours it has not seen, and "not seen" is taken strictly: whole weeks or months are left out, with a
day on both sides of them, never single hours. The hour before and the hour after say almost what an hour says, so a test
on hours picked by chance flatters every method, the most flexible ones most. Everything a method learns (lines, percentiles,
scatter, the time shift where one is asked for) comes from the hours left in.

Three tests, three questions
  weeks     every tenth week is left out, ten times over, until every week was out once. The seasons stay in. How well does a
            method give weather it has not seen? It is the test that counts when all twelve calendar months were measured.
  seasons   two months in a row are left out at a time. How well does a method stand in for a season that was not measured?
            It is the test that counts when calendar months are missing.
  years     with 22 usable months or more: learn from the first twelve, predict the rest; then the other way round. It asks the
            real question, one year for another, but gives two answers only: shown, and not used to choose.

What is measured on the hours left out: the error of the mean wind speed and of the mean cube (which energy follows; no power
curve in it), the error of single monthly means, and how far the two distributions lie apart (Kolmogorov's distance, the
largest gap between the two cumulative curves; the earth mover's distance, the mean shift in m/s from one to the other).

What is recommended: the simplest method whose error cannot be told from the best one's, for the mean and for the mean cube
alike. "Cannot be told" means that the mean difference, paired part by part, is no larger than its standard error (the rule of
one standard error of Breiman and others, 1984), or below MARGIN. Then it must still beat no correction where it matters, over
years: a correction is recommended only if its uncertainty for the long-term mean comes out below that of leaving the
measured year as it is. No correction can win.

The uncertainty of the long-term mean (one standard deviation, % of wind speed) is the root of the sum of the squares of
  learning  how much the answer moves when the campaign's weeks are drawn again with replacement (block bootstrap, month by
            month, so that every season keeps its share)
  years     how far a stretch as long as the campaign lies from a usual one, read off the reference's own record, times the
            share the method left unexplained in the test by weeks. For no correction the share is the whole of it, and the
            learning part, which is the same thing seen from the campaign, is not added: the larger of the two counts
  seasons   with calendar months missing: how far the measured months lie from the whole year in the reference, times the share
            the method left unexplained in the test by seasons (for no correction, the whole of it)
  reference one reference is one view of the past: 3 %, or with two references half the distance between their answers and
            1 % at least (the figures of the program's uncertainty budget, energy/budget.py)
It rests on one assumption nothing here can test: that what holds from week to week holds from year to year. Not in it: the
instruments, the height, a change of climate, and a drift both references share.

Source of the rule: L. Breiman, J. Friedman, R. Olshen, C. Stone, "Classification and Regression Trees" (1984), section 3.4.

[COMPLIANCE] Screening estimates by a developer, not an accredited or bankable uncertainty analysis; no P90 comes from here.
"""
from __future__ import annotations

import math
from dataclasses import replace

import numpy as np
import pandas as pd

from ..energy.budget import reference_pct
from . import mcp, reference_check
from .mcp import Hours, Refusal

FOLDS = 10
SEASON_DAYS = 61
GAP_DAYS = 1
DRAWS = 20
YEARS_TEST_MONTHS = 22
MIN_COMMON_MONTHS = 10
MARGIN = {"mean": 0.5, "cube": 1.5}      # % of the mean, and of the mean cube: a difference no mast could show
RESAMPLES = 60
WEEK = 7
LONG_TARGET = 3000                      # steps of the long-term years the bootstrap predicts, spread evenly (the mean needs no more)
DESIGNS = {"weeks": "Weeks left out", "seasons": "Two months left out at a time", "years": "One year for another"}


# ---------- what is left out ----------

def folds(t: pd.DatetimeIndex, design: str) -> list:
    """[(name, test mask, learning mask)]. Every step is tested once ("years": in the part that is not learned from). The days
    next to a part left out are in neither."""
    day = (t.normalize() - t[0].normalize()).days.to_numpy()
    if design == "weeks":
        block = day // WEEK
        n = min(FOLDS, len(np.unique(block)) // 2)
        part = block % n if n >= 3 else np.zeros(len(t), dtype=int)
        names = [f"part {k + 1}" for k in range(n)]
    elif design == "seasons":
        n = max(3, int(round((day[-1] + 1) / SEASON_DAYS)))
        part = np.minimum(day * n // (day[-1] + 1), n - 1)
        names = [f"{t[part == k][0]:%b %Y} to {t[part == k][-1]:%b %Y}" if (part == k).any() else "" for k in range(n)]
    elif design == "years":
        per = t.to_period("M")
        counts = pd.Series(1, index=per).groupby(level=0).sum()
        whole = np.array([p.days_in_month for p in counts.index]) * 24.0 / _step(t)
        good = counts.index[counts.to_numpy() >= reference_check.MIN_MONTH_SHARE * whole]
        if len(good) < YEARS_TEST_MONTHS:
            return []
        out = []
        for name, learn in (("first year learned, the rest predicted", (per >= good[0]) & (per < good[0] + 12)),
                            ("last year learned, the rest predicted", (per > good[-1] - 12) & (per <= good[-1]))):
            rest = ~learn & per.isin(good)
            if len(set(per[learn].month) & set(per[rest].month)) >= MIN_COMMON_MONTHS:
                out.append((name, rest, learn))
        return out
    else:
        raise ValueError(f"Unknown test {design!r}: one of {', '.join(DESIGNS)}.")
    out = []
    for k in range(n):
        test = part == k
        if not test.any() or test.all():
            continue
        near = set()
        for d in np.unique(day[test]):
            near.update(range(d - GAP_DAYS, d + GAP_DAYS + 1))
        out.append((names[k], test, ~np.isin(day, list(near))))
    return out


def _step(t) -> float:
    return mcp.step_of(t)


def _balanced_mean(v: np.ndarray, month: np.ndarray, months=None) -> float:
    """The mean of the calendar months' means (months given), or the plain mean."""
    if months is None:
        return float(v.mean())
    return float(np.mean([v[..., month == m].mean() for m in months]))


def scores(t: pd.DatetimeIndex, y: np.ndarray, p: np.ndarray, by_month: bool = False) -> dict:
    """The error of predictions p (draws, steps) on the measured y. by_month: every calendar month weighs the same."""
    month = t.month.to_numpy()
    months = np.unique(month) if by_month else None
    m, c = _balanced_mean(y, month, months), _balanced_mean(y ** 3, month, months)
    return {"measured": m, "predicted": _balanced_mean(p, month, months), "mean_pct": 100.0 * (_balanced_mean(p, month, months) / m - 1.0),
            "cube_pct": 100.0 * (_balanced_mean(p ** 3, month, months) / c - 1.0)}


def shape(t: pd.DatetimeIndex, y: np.ndarray, p: np.ndarray, step_h: float) -> dict:
    """Error of single monthly means (root mean square, % of the measured mean) and the distance of the distributions."""
    from scipy.stats import wasserstein_distance  # noqa: PLC0415
    per = pd.Series(t.to_period("M").astype(str))
    n = per.groupby(per).size()
    days = np.array([pd.Period(k, "M").days_in_month for k in n.index])
    keep = n.index[n.to_numpy() >= 0.5 * days * 24.0 / step_h]
    a = pd.Series(y).groupby(per).mean().reindex(keep)
    b = pd.Series(p.mean(axis=0)).groupby(per).mean().reindex(keep)
    pooled = np.sort(p.ravel())
    ys = np.sort(y)
    grid = np.concatenate([ys, pooled])
    ks = float(np.max(np.abs(np.searchsorted(ys, grid, side="right") / len(ys) - np.searchsorted(pooled, grid, side="right") / len(pooled))))
    return {"month_rmse_pct": float(100.0 * np.sqrt(np.mean((b - a) ** 2)) / y.mean()) if len(keep) >= 2 else None, "ks": ks,
            "emd_ms": float(wasserstein_distance(ys, pooled))}


# ---------- the test ----------

def combinations(names: tuple, learned: bool = True, rejected=()) -> list:
    """[(method, references)]: no correction once, every method of one reference with each, the others with all together. A rejected
    reference is tried by itself, and kept out of those that take several."""
    out, together = [("none", (names[0],))], tuple(n for n in names if n not in rejected) or tuple(names)
    for m in mcp.ordered(learned):
        if m.several or m.learned:
            out += [(m.key, together)] if m.learned or len(together) > 1 else []
        elif m.key != "none":
            out += [(m.key, (n,)) for n in names]
    return out


def label(refs: tuple, method: str = "") -> str:
    return "none" if method == "none" else " + ".join(refs)


def out_of_time(mast: pd.DataFrame, refs: dict, design: str, combos: list | None = None, correct_lag: bool = False, learned: bool = True,
                rejected=(), say=lambda m: None) -> dict:
    """Test every method and reference on the parts left out. mast, refs: tables on one time step (mcp.average, and ws, wd by
    reference). correct_lag: the time shift of each reference is found on the hours learned from, each time anew.
    Returns {"design", "parts", "rows"}; a row holds the error of every part and their summary, or why the method refused."""
    c = mcp.concurrent(mast, refs)
    parts = folds(c.t, design)
    combos = combos or combinations(c.names, learned, rejected)
    err = {k: [] for k in combos}
    got = {k: ([], [], []) for k in combos}
    refused: dict = {}
    for i, (name, test, learn) in enumerate(parts):
        a, b = c.take(learn), c.take(test)
        if correct_lag:
            seen = mast[mast.index.isin(a.t)]
            moved = {n: mcp.shifted(refs[n], mcp.lag(seen, refs[n])["lag_h"]) for n in c.names}
            h = mcp.concurrent(mast, moved)
            a, b = h.take(h.t.isin(a.t)), h.take(h.t.isin(b.t))
        a = replace(a, holes=design == "weeks")
        for key in combos:
            if key in refused:
                continue
            method, names = key
            try:
                p, _ = mcp.fit(method, a.only(*names), seed=i).predict(blind(b).only(*names), DRAWS, seed=i)
            except Refusal as e:
                refused[key] = str(e)
                continue
            s = _year_scores(a, b, p) if design == "years" else scores(b.t, b.y, p)
            err[key].append({"part": name, "steps": len(b), **s})
            got[key][0].append(b.t)
            got[key][1].append(b.y)
            got[key][2].append(p)
        say(f"  {DESIGNS[design]}: {i + 1} of {len(parts)}")
    rows = []
    for key in combos:
        row = {"method": key[0], "references": list(key[1]), "reference": label(key[1], key[0]), "refused": refused.get(key), "parts": err[key]}
        if not row["refused"] and err[key]:
            e, q = np.array([p["mean_pct"] for p in err[key]]), np.array([p["cube_pct"] for p in err[key]])
            t = got[key][0][0].append(got[key][0][1:])
            y, p = np.concatenate(got[key][1]), np.concatenate(got[key][2], axis=1)
            row.update(mean_error_pct=float(np.abs(e).mean()), mean_bias_pct=float(e.mean()), cube_error_pct=float(np.abs(q).mean()), cube_bias_pct=float(q.mean()),
                       **shape(t, y, p, c.step_h))
        rows.append(row)
    return {"design": design, "title": DESIGNS[design], "parts": [p[0] for p in parts], "rows": rows, "steps": len(c)}


def blind(h: Hours) -> Hours:
    """The hours to be predicted, with the mast's own wind taken away: a method cannot look at what it is not given."""
    return replace(h, y=None, yd=None)


def _year_scores(a: Hours, b: Hours, p: np.ndarray) -> dict:
    """Over the calendar months both years have, each weighing the same: otherwise a longer season would pass for a windier year."""
    both = np.isin(b.t.month, np.intersect1d(np.unique(a.t.month), np.unique(b.t.month)))
    return scores(b.t[both], b.y[both], p[:, both], by_month=True)


# ---------- the long-term mean and its uncertainty ----------

def long_mean(t: pd.DatetimeIndex, ws: np.ndarray) -> float:
    return _balanced_mean(ws, t.month.to_numpy(), np.unique(t.month))


def resampled(c: Hours, rng) -> Hours:
    """The campaign with its weeks drawn again with replacement, month by month."""
    block = ((c.t.normalize() - c.t[0].normalize()).days.to_numpy()) // WEEK
    blocks, first = np.unique(block, return_index=True)
    month = c.t.month.to_numpy()[first]
    where = {b: np.flatnonzero(block == b) for b in blocks}
    pick = [where[b] for m in np.unique(month) for b in rng.choice(blocks[month == m], int((month == m).sum()))]
    return c.take(np.concatenate(pick))


def learning_spread(c: Hours, method: str, target: Hours, n: int | None = None, seed: int = 0) -> float | None:
    """Standard deviation, in %, of the long-term mean over campaigns drawn again week by week. Few weeks a month understate
    the spread by the root of (k-1)/k, k weeks a month; that is made good."""
    n = n or RESAMPLES
    rng = np.random.default_rng(seed)
    thin = target.take(np.arange(0, len(target), max(1, _coprime(len(target) // LONG_TARGET))))
    out = []
    for i in range(n):
        try:
            p, _ = mcp.fit(method, resampled(c, rng), seed=i).predict(thin, 1, seed=i)
        except Refusal:
            continue
        out.append(long_mean(thin.t, p[0]))
    if len(out) < 0.8 * n:
        return None
    k = max(2.0, c.days / WEEK / len(np.unique(c.t.month)))
    return float(100.0 * np.std(out, ddof=1) / np.mean(out) * math.sqrt(k / (k - 1.0)))


def _coprime(n: int) -> int:
    """The next step length that visits every hour of the day and drifts through the seasons."""
    n = max(1, int(n))
    while n > 1 and math.gcd(n, 24) != 1:
        n += 1
    return n


def unexplained(test: dict, row: dict) -> float | None:
    """The share of the week-to-week departures a method leaves: its squared errors over those of no correction."""
    base = next((r for r in test["rows"] if r["method"] == "none"), None)
    if not base or base["refused"] or row["refused"] or not row["parts"]:
        return None
    b = np.array([p["mean_pct"] for p in base["parts"]])
    e = np.array([p["mean_pct"] for p in row["parts"]])
    return float(min(1.0, (e ** 2).sum() / (b ** 2).sum())) if (b ** 2).sum() > 0 else 1.0


def uncertainty(method: str, spread: float | None, share: float | None, ref_monthly: pd.Series, months: int, calendar_months, difference_pct: float | None = None,
                share_seasons: float | None = None) -> dict:
    """The four parts and their sum, in % of wind speed, one standard deviation. spread: learning_spread; share: unexplained in the
    test by weeks; share_seasons: the same in the test by seasons; difference_pct: between the answers with two references."""
    years = reference_check.window_spread(ref_monthly, max(1, int(months)))
    known = years is not None
    years = years if known else 6.0 / math.sqrt(max(months, 12) / 12.0)                       # the budget's own year-to-year figure
    gap = 0.0 if len(set(calendar_months)) == 12 else abs(reference_check.season_gap(ref_monthly, calendar_months))
    if method == "none":
        p = {"learning": 0.0, "years": max(years, spread or 0.0), "seasons": gap, "reference": 0.0}
    else:
        p = {"learning": spread or 0.0, "years": years * math.sqrt(1.0 if share is None else share),
             "seasons": gap * math.sqrt(1.0 if share_seasons is None else share_seasons), "reference": reference_pct(difference_pct)}
    return {**{k: round(v, 2) for k, v in p.items()}, "total": round(math.sqrt(sum(v * v for v in p.values())), 2), "learning_known": method == "none" or spread is not None,
            "years_from_reference": known}


# ---------- what the evidence supports ----------

def _against(row: dict, best: dict, what: str) -> tuple:
    """(mean difference of the absolute errors, its standard error), part by part."""
    d = np.abs([p[f"{what}_pct"] for p in row["parts"]]) - np.abs([p[f"{what}_pct"] for p in best["parts"]])
    return float(d.mean()), float(d.std(ddof=1) / math.sqrt(len(d))) if len(d) > 1 else 0.0


def as_good(rows: list, what: str) -> tuple:
    """(the row with the smallest error, the rows that cannot be told from it)."""
    best = min(rows, key=lambda r: r[f"{what}_error_pct"])
    keep = []
    for r in rows:
        d, se = _against(r, best, what)
        if d <= max(se, MARGIN[what]):
            keep.append(r)
    return best, keep


def recommend(test: dict, rejected=(), budgets: dict | None = None, all_seasons: bool = True) -> dict:
    """The simplest method whose errors cannot be told from the best, with the reasons in words. rejected: references that are
    not to be used. budgets: (method, reference) -> uncertainty; with it, a correction must beat no correction over years."""
    rows = [r for r in test["rows"] if not r["refused"] and r["parts"] and (r["method"] == "none" or not set(r["references"]) & set(rejected))]
    beside = list(dict.fromkeys(mcp.METHODS[r["method"]].title for r in rows if mcp.METHODS[r["method"]].added))
    rows = [r for r in rows if not mcp.METHODS[r["method"]].added]
    if not rows:
        return {"method": None, "reference": None, "references": [], "why": ["No method could be tested on these data."], "changed_by_years": False}
    title = lambda r: mcp.METHODS[r["method"]].title + ("" if r["method"] == "none" else f" with {r['reference']}")  # noqa: E731
    best_m, good_m = as_good(rows, "mean")
    best_c, good_c = as_good(rows, "cube")
    both = [r for r in good_m if any(r is g for g in good_c)]
    why = [f"Test by {'weeks' if test['design'] == 'weeks' else 'seasons'} left out, {len(test['parts'])} parts. Smallest error of the mean: {title(best_m)}, {best_m['mean_error_pct']:.1f} %. "
           f"Smallest error of the mean cube: {title(best_c)}, {best_c['cube_error_pct']:.1f} %."]
    if both:
        why.append(f"{len(both)} of {len(rows)} tested ways cannot be told from the best on both counts: the difference is within its standard error or below {MARGIN['mean']:g} % of the mean ({MARGIN['cube']:g} % of the mean cube).")
    else:
        both = good_c
        why.append("No way is as good as the best on both counts. The mean cube decides, because energy follows it.")
    pick = min(both, key=lambda r: (mcp.METHODS[r["method"]].order, r["mean_error_pct"] / MARGIN["mean"] + r["cube_error_pct"] / MARGIN["cube"]))
    none = next((r for r in rows if r["method"] == "none"), None)
    why.append(f"{title(pick)} is the simplest of them: error of the mean {pick['mean_error_pct']:.1f} %, of the mean cube {pick['cube_error_pct']:.1f} %"
               + (f"; with no correction {none['mean_error_pct']:.1f} % and {none['cube_error_pct']:.1f} %." if none is not None and pick is not none else "."))
    changed = False
    if budgets and pick["method"] != "none" and none is not None and all_seasons:
        a, b = budgets.get((pick["method"], pick["reference"])), budgets.get(("none", "none"))
        if a and b:
            if a["total"] >= b["total"]:
                why.append(f"Over years the correction does not pay: its uncertainty for the long-term mean is about {a['total']:.1f} %, that of leaving the measured mean as it is about {b['total']:.1f} %. "
                           "The reference's own doubt costs more than the luck of the measured period. No correction is the better choice here"
                           + ("; a second reference that agrees would change this." if a["reference"] >= 3.0 else "."))
                pick, changed = none, True
            else:
                why.append(f"Over years it still pays: the uncertainty of the long-term mean is about {a['total']:.1f} % with it, about {b['total']:.1f} % without any correction.")
    if pick["method"] == "none" and not changed:
        why.append("No reference tested here gives the weeks left out better than the rest of the measured year does.")
    if rejected:
        why.append(f"Tested and shown, but not considered: every method with {', '.join(rejected)} (rejected, see its reasons).")
    if beside:
        why.append(f"Tested and shown beside them, but not recommended by itself: {', '.join(beside)}. A model that was added is Experimental. To use it, choose it by name.")
    return {"method": pick["method"], "reference": pick["reference"], "references": [] if pick["method"] == "none" else pick["references"], "why": why, "changed_by_years": changed,
            "as_good": [(r["method"], r["reference"]) for r in both]}
