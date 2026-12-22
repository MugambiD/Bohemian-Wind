"""Which measurement height to work from: what each height's record can carry, and the one the evidence favours.

Every later step (long-term correction, wind map, energy) starts from one height of the mast. The highest is the usual
choice, because it leaves the least to extrapolate. It is a poor one when its cup was dead for months: the mean of the
months it did measure is then the mean of those seasons, not of the year.

The rule, on purpose a plain one that can be read and argued with: work from the highest height that
  1. covers as many calendar months as the best height does (a month counts with 70 % of its records valid), and
  2. has at least 70 % of its records valid over the campaign.
When no height passes both, the one with the most calendar months, then the best recovery.

The program advises and never switches by itself: the highest height is used until the user chooses another
(Mast data, "Height to work from"), and the advice, the figures behind it and the choice are written with the run.
"""
from __future__ import annotations

import calendar

import numpy as np
import pandas as pd

MIN_SHARE = 0.70             # the share of valid records a month, and a campaign, needs (as climate.MIN_MONTH_SHARE)
SAME_HEIGHT_M = 1.0          # a height asked for within this of a cup is that cup


def pick(heights, wanted) -> float | None:
    """The measured height meant by the one asked for, or None when no cup stands there."""
    hs = [float(h) for h in heights]
    if wanted in (None, "") or not hs:
        return None
    near = min(hs, key=lambda h: abs(h - float(wanted)))
    return near if abs(near - float(wanted)) <= SAME_HEIGHT_M else None


def _months(ws: pd.Series, interval_s: float) -> tuple:
    """({calendar month: mean of its usable months}, number of usable months)."""
    g = ws.groupby(ws.index.to_period("M"))
    n, mean = g.count(), g.mean()
    need = np.array([p.days_in_month for p in n.index]) * 86400.0 / interval_s * MIN_SHARE
    ok = mean[n.to_numpy() >= need]
    by = ok.groupby(ok.index.month).mean()
    return {int(k): float(v) for k, v in by.items()}, int(len(ok))


def _longest_gap_days(ws: pd.Series, start, end, interval_s: float) -> float:
    t = ws.index[ws.notna()]
    if not len(t):
        return (pd.Timestamp(end) - pd.Timestamp(start)).total_seconds() / 86400.0
    edges = pd.DatetimeIndex([pd.Timestamp(start)]).append(t).append(pd.DatetimeIndex([pd.Timestamp(end)]))
    return max(0.0, float(np.max(np.diff(edges.to_numpy()) / np.timedelta64(1, "s")) - interval_s) / 86400.0)


def _names(months) -> str:
    m = [calendar.month_name[i] for i in sorted(months)]
    return m[0] if len(m) == 1 else ", ".join(m[:-1]) + " and " + m[-1] if m else ""


def assess(hs: dict, time_qc: dict, in_use: float) -> dict:
    """hs: analysis heights {height: {"ws": series of valid means}}; time_qc: qc["time"]. Returns
    {"in_use_m", "recommended_m", "agrees", "reason", "warning", "season_effect_pct", "heights": [one row a height]}."""
    interval = float(time_qc.get("interval_s") or 600.0)
    expected = max(int(time_qc.get("expected") or 0), 1)
    daily = {h: d["ws"].resample("D").mean() for h, d in hs.items()}
    rows, months = [], {}
    for h in sorted(hs, reverse=True):
        ws = hs[h]["ws"]
        months[h], usable = _months(ws, interval)
        others = [k for k in hs if k != h]
        near = min(others, key=lambda k: abs(k - h)) if others else None
        both = pd.concat([daily[h], daily[near]], axis=1).dropna() if near is not None else pd.DataFrame()
        r = float(np.corrcoef(both.iloc[:, 0], both.iloc[:, 1])[0, 1]) if len(both) > 30 and both.iloc[:, 0].std() > 0 and both.iloc[:, 1].std() > 0 else None
        rows.append({"height_m": float(h), "recovery_pct": round(100.0 * float(ws.notna().sum()) / expected, 1), "usable_months": usable,
                     "calendar_months": len(months[h]), "missing_calendar_months": [m for m in range(1, 13) if m not in months[h]],
                     "longest_gap_days": round(_longest_gap_days(ws, time_qc.get("start") or ws.index[0], time_qc.get("end") or ws.index[-1], interval), 1),
                     "follows_height_m": near, "daily_r": None if r is None else round(r, 3)})
    best = max(r["calendar_months"] for r in rows)
    for r in rows:
        r["complete"] = bool(r["calendar_months"] == best and best > 0 and r["recovery_pct"] >= 100.0 * MIN_SHARE)
    full = [r for r in rows if r["complete"]]
    rec = full[0] if full else max(rows, key=lambda r: (r["calendar_months"], r["recovery_pct"], r["height_m"]))
    use = next(r for r in rows if r["height_m"] == float(in_use))
    out = {"in_use_m": float(in_use), "recommended_m": rec["height_m"], "agrees": rec["height_m"] == float(in_use), "heights": rows,
           "season_effect_pct": None, "warning": "", "reason": ""}
    say = lambda r: f"{r['height_m']:g} m gave {r['recovery_pct']:.1f} % valid data and covers {r['calendar_months']} calendar months"      # noqa: E731
    if out["agrees"]:
        higher = [r for r in rows if r["height_m"] > use["height_m"]]
        out["reason"] = say(use) + (": the highest height with a complete record." if use["complete"] and not higher else
                                    f", more than the {'heights' if len(higher) > 1 else 'height'} above it." if higher else ": the best of the heights measured.")
        return out
    a, b = hs[rec["height_m"]]["ws"], hs[float(in_use)]["ws"]
    if months[rec["height_m"]]:
        whole, part = float(np.mean(list(months[rec["height_m"]].values()))), float(a[b.reindex(a.index).notna()].mean())
        if np.isfinite(part) and whole > 0:
            out["season_effect_pct"] = round(100.0 * (part / whole - 1.0), 1)
    gone = [m for m in use["missing_calendar_months"] if m not in rec["missing_calendar_months"]]
    out["reason"] = f"{say(rec)}; {say(use)}."
    if rec["height_m"] < use["height_m"]:
        out["warning"] = (f"The {use['height_m']:g} m cup returned {use['recovery_pct']:.1f} % valid measurements"
                          + (f", and {_names(gone)} {'is' if len(gone) == 1 else 'are'} not covered" if gone else "")
                          + f". The {rec['height_m']:g} m cup returned {rec['recovery_pct']:.1f} % and covers {rec['calendar_months']} calendar months."
                          + (f" Judged by the {rec['height_m']:g} m cup, the records the {use['height_m']:g} m cup did keep are "
                             f"{abs(out['season_effect_pct']):.1f} % {'windier' if out['season_effect_pct'] > 0 else 'calmer'} than "
                             + ("the whole year." if rec["calendar_months"] == 12 else f"those {rec['calendar_months']} months together.")
                             if out["season_effect_pct"] is not None and abs(out["season_effect_pct"]) >= 1.0 else "")
                          + f" Look at the {rec['height_m']:g} m record before going on: set {rec['height_m']:g} as the height to work from in Mast data, or keep {use['height_m']:g} m with a reason.")
    else:
        out["warning"] = (f"You chose to work from {use['height_m']:g} m. The {rec['height_m']:g} m cup above it has a record as complete, "
                          "and leaves less to extrapolate.")
    return out


def chosen(hs: dict, wanted) -> float:
    """The height to work from: the one asked for, or the highest. ValueError names the heights there are."""
    if wanted in (None, ""):
        return max(hs)
    h = pick(hs, wanted)
    if h is None:
        raise ValueError(f"No anemometer with usable data stands at {float(wanted):g} m. Choose one of "
                         + ", ".join(f"{x:g}" for x in sorted(hs, reverse=True)) + " m, or leave the height empty.")
    return next(k for k in hs if float(k) == h)
