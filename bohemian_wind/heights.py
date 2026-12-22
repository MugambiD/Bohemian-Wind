"""Which measurement height to work from: what each height's record can carry, and the one the evidence favours.

Every later step (long-term correction, wind map, energy) starts from one height of the mast. The highest is the usual
choice, because it leaves the least to extrapolate. It is a poor one when its cup was dead for months: the mean of the
months it did measure is then the mean of those seasons, not of the year.

The rule, on purpose a plain one that can be read and argued with: work from the highest height that
  1. season:       covers as many calendar months as the best height does (a month counts with 70 % of its records valid);
  2. completeness: has at least 70 % of its records valid over the campaign;
  3. quality:      follows another height of the mast from day to day (r of the daily means 0.90 or more). Two good cups on
                   one mast do so almost without fail; one that does not has a fault the record checks did not find.
When no height passes all three: the one with the most calendar months, then the one that follows, then the best recovery.
Height itself is the last word: of the heights that pass, the highest, and the figure for what a lower one costs is given.

The same rule serves every kind of data this program reads: it works on the checked series of each height, which every
logger reader hands over in one form. Monthly summary tables hold no records, so rules 1 and 2 are applied to the months
and rule 3 cannot be (the advice says so). A wind atlas or a table of sectors has no sensors, and gets no advice.

The program advises and never switches by itself: the highest height is used until the user chooses another
(Mast data, "Height to work from"), and the advice, the figures behind it and the choice are written with the run.
"""
from __future__ import annotations

import calendar

import numpy as np
import pandas as pd

MIN_SHARE = 0.70             # the share of valid records a month, and a campaign, needs (as climate.MIN_MONTH_SHARE)
FOLLOW_R = 0.90              # daily means of two heights of one mast: 0.96 or more on 95 % of the heights of 40 public masts
FOLLOW_DAYS = 30             # days in common before two heights are compared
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


def daily_agreement(hs: dict, interval_s: float = 600.0) -> dict:
    """{height: (height it follows best, r of their daily means)}; (None, None) where no two can be compared. A day counts
    with half of its records valid at both heights, and its two means are taken over those records."""
    need, out, seen = 43200.0 / interval_s, {}, {}
    for h in hs:
        found = []
        for k in hs:
            if k == h:
                continue
            pair = (min(h, k), max(h, k))
            if pair not in seen:
                both = pd.concat([hs[pair[0]]["ws"], hs[pair[1]]["ws"]], axis=1).dropna().resample("D").agg(["mean", "size"])
                days = both[both.iloc[:, 1] >= need].iloc[:, [0, 2]] if len(both) else both
                seen[pair] = (round(float(np.corrcoef(days.iloc[:, 0], days.iloc[:, 1])[0, 1]), 3)
                              if len(days) >= FOLLOW_DAYS and days.iloc[:, 0].std() > 0 and days.iloc[:, 1].std() > 0 else None)
            if seen[pair] is not None:
                found.append((seen[pair], -abs(k - h), float(k)))
        out[h] = (max(found)[2], max(found)[0]) if found else (None, None)
    return out


def lost_to_faults(qcr: dict, sensors: list) -> dict:
    """{height: per cent of the campaign's records in which a cup there logged a value and the checks left none standing}."""
    expected = max(int(qcr["time"].get("expected") or 0), 1)
    out = {}
    for h in {s.height for s in sensors if s.kind == "wind_speed" and s.height}:
        cups = [s.label for s in sensors if s.kind == "wind_speed" and s.height == h and s.label in qcr["valid"]]
        if cups:
            logged = pd.concat([~qcr["flags"][c]["missing"] for c in cups], axis=1).any(axis=1)
            good = pd.concat([qcr["valid"][c] for c in cups], axis=1).any(axis=1)
            out[float(h)] = round(100.0 * float((logged & ~good).sum()) / expected, 1)
    return out


def assess(hs: dict, time_qc: dict, in_use: float, faults: dict | None = None) -> dict:
    """hs: analysis heights {height: {"ws": series of valid means}}; time_qc: qc["time"]; faults: lost_to_faults(). Returns
    {"in_use_m", "recommended_m", "agrees", "reason", "warning", "season_effect_pct", "heights": [one row a height], ...}."""
    interval = float(time_qc.get("interval_s") or 600.0)
    expected = max(int(time_qc.get("expected") or 0), 1)
    follows = daily_agreement(hs, interval)
    rows, months = [], {}
    for h in sorted(hs, reverse=True):
        ws = hs[h]["ws"]
        months[h], usable = _months(ws, interval)
        lost = next((v for k, v in (faults or {}).items() if abs(k - h) < 0.05), None)
        rows.append({"height_m": float(h), "recovery_pct": round(100.0 * float(ws.notna().sum()) / expected, 1), "usable_months": usable,
                     "calendar_months": len(months[h]), "missing_calendar_months": [m for m in range(1, 13) if m not in months[h]],
                     "longest_gap_days": round(_longest_gap_days(ws, time_qc.get("start") or ws.index[0], time_qc.get("end") or ws.index[-1], interval), 1),
                     "lost_to_faults_pct": lost, "follows_height_m": follows[h][0], "daily_r": follows[h][1]})

    def season(h, judge):
        """How far the records h kept are from the whole year, per cent, judged by the height `judge`."""
        if h == judge or not months[judge]:
            return None
        whole = float(np.mean(list(months[judge].values())))
        part = float(hs[judge]["ws"][hs[h]["ws"].reindex(hs[judge]["ws"].index).notna()].mean())
        return round(100.0 * (part / whole - 1.0), 1) if np.isfinite(part) and whole > 0 else None

    return _advise(rows, float(in_use), season)


def assess_months(months: dict, in_use: float, span_days: float) -> dict:
    """The same advice from monthly tables: {pd.Period: {"share": valid share, "mean": {height: m/s}}}. No record is at hand, so
    quality cannot be weighed, and the advice says that."""
    heights = sorted({h for m in months.values() for h in m["mean"]}, reverse=True)
    rows, cal = [], {}
    for h in heights:
        by = {}
        for p, m in months.items():
            if h in m["mean"] and m["share"] >= MIN_SHARE:
                by.setdefault(p.month, []).append(m["mean"][h])
        cal[h] = {k: float(np.mean(v)) for k, v in by.items()}
        days = sum(m["share"] * p.days_in_month for p, m in months.items() if h in m["mean"])
        rows.append({"height_m": float(h), "recovery_pct": round(100.0 * days / span_days, 1) if span_days > 0 else 0.0,
                     "usable_months": sum(len(v) for v in by.values()), "calendar_months": len(cal[h]),
                     "missing_calendar_months": [m for m in range(1, 13) if m not in cal[h]], "longest_gap_days": None,
                     "lost_to_faults_pct": None, "follows_height_m": None, "daily_r": None})

    def season(h, judge):
        if h == judge or not cal[judge]:
            return None
        kept = [(m["share"] * p.days_in_month, m["mean"][judge]) for p, m in months.items() if h in m["mean"] and judge in m["mean"]]
        w, whole = sum(a for a, _ in kept), float(np.mean(list(cal[judge].values())))
        return round(100.0 * (sum(a * b for a, b in kept) / w / whole - 1.0), 1) if w > 0 and whole > 0 else None

    out = _advise(rows, float(in_use), season)
    out["not_weighed"] = "Monthly tables hold no records, so data quality could not be weighed: only the season and how complete each height is."
    out["reason"] += " " + out["not_weighed"]
    return out


def _advise(rows: list, in_use: float, season) -> dict:
    """The rule itself, on one row per height (highest first). season(height, judge): the seasonal effect in per cent."""
    best = max(r["calendar_months"] for r in rows)
    compared = [r for r in rows if r["daily_r"] is not None]
    for r in rows:
        r["follows"] = None if r["daily_r"] is None else bool(r["daily_r"] >= FOLLOW_R)
        r["complete"] = bool(r["calendar_months"] == best and best > 0 and r["recovery_pct"] >= 100.0 * MIN_SHARE)
        r["passes"] = r["complete"] and r["follows"] is not False
    full = [r for r in rows if r["passes"]]
    rec = full[0] if full else max(rows, key=lambda r: (r["calendar_months"], r["follows"] is not False, r["recovery_pct"], r["height_m"]))
    judge = rec["height_m"]                                          # the seasons the other heights kept are judged by the one recommended
    for r in rows:
        r["season_effect_pct"] = season(r["height_m"], judge)
    use = next(r for r in rows if r["height_m"] == in_use)
    out = {"in_use_m": in_use, "recommended_m": rec["height_m"], "agrees": rec["height_m"] == in_use, "heights": rows, "judged_by_m": judge,
           "season_effect_pct": None, "extra_uncertainty_pct": None, "warning": "", "reason": ""}
    say = lambda r: f"{r['height_m']:g} m gave {r['recovery_pct']:.1f} % valid data and covers {r['calendar_months']} calendar months"      # noqa: E731
    odd = [r for r in compared if not r["follows"]]
    doubt = ""
    if odd and len(odd) == len(compared):
        doubt = (f"No two heights of this mast follow each other from day to day (daily r {max(r['daily_r'] for r in odd):.2f} at best; "
                 f"{FOLLOW_R:.2f} or more is usual). One of the cups has a fault the checks did not find, and the records cannot say which. "
                 "Look at both series before going on.")
    elif use in odd:
        doubt = (f"The {use['height_m']:g} m wind does not follow the other heights from day to day (daily r {use['daily_r']:.2f} at best; "
                 f"{FOLLOW_R:.2f} or more is usual): it has a fault the checks did not find.")
    if out["agrees"]:
        higher = [r for r in rows if r["height_m"] > use["height_m"]]
        out["reason"] = say(use) + (": the only height measured." if len(rows) == 1 else
                                    ": the highest height with a complete record." if use["passes"] and not higher else
                                    f", more than the {'heights' if len(higher) > 1 else 'height'} above it." if higher else ": the best of the heights measured.")
        out["warning"] = doubt
        return out
    out["season_effect_pct"] = eff = season(use["height_m"], rec["height_m"])
    out["reason"] = f"{say(rec)}; {say(use)}."
    if rec["height_m"] < use["height_m"]:
        from .energy.budget import V_PER_10M_PCT  # noqa: PLC0415
        out["extra_uncertainty_pct"] = cost = round(V_PER_10M_PCT * (use["height_m"] - rec["height_m"]) / 10.0, 1)
        gone = [m for m in use["missing_calendar_months"] if m not in rec["missing_calendar_months"]]
        why = "" if use["complete"] else (
            f"The {use['height_m']:g} m record holds {use['recovery_pct']:.1f} % valid measurements"
            + (f", and {_names(gone)} {'is' if len(gone) == 1 else 'are'} not covered" if gone else "")
            + f". The {rec['height_m']:g} m record holds {rec['recovery_pct']:.1f} % and covers {rec['calendar_months']} calendar months."
            + ("" if eff is None else f" Judged by the {rec['height_m']:g} m wind, what the {use['height_m']:g} m record did keep is "
               + (f"{abs(eff):.1f} % {'windier' if eff > 0 else 'calmer'} than" if abs(eff) >= 0.5 else "about as windy as")
               + (" the whole year." if rec["calendar_months"] == 12 else f" those {rec['calendar_months']} months together.")))
        out["warning"] = " ".join(x for x in (why, doubt,
            f"Look at the {rec['height_m']:g} m record before going on: set {rec['height_m']:g} as the height to work from in Mast data, "
            f"or keep {use['height_m']:g} m with a reason. For a hub above {use['height_m']:g} m, the lower height leaves "
            f"{use['height_m'] - rec['height_m']:g} m more to carry the wind up: about {cost:.1f} % of wind speed more uncertainty by this program's own rule.") if x)
    else:
        out["warning"] = " ".join(x for x in (f"You chose to work from {use['height_m']:g} m. The {rec['height_m']:g} m record above it is as complete, "
                                              "and leaves less to extrapolate." if use["complete"] else
                                              f"You chose to work from {use['height_m']:g} m. {say(rec)}, more than {use['height_m']:g} m does.", doubt) if x)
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
