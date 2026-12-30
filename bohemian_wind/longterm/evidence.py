"""What a long-term reference showed against the mast, kept whole whether its factor is applied or not.

A reference that is rejected is still evidence: about the reference, about the site, and sometimes about a fault in the
mast's data. So the comparison is always written with the result: every month with its use, the correlation and how
firmly this many months fix it, what the factor would have given, the reason it was or was not applied, and a few plain checks
that tell a weak reference from a mistake in the data:
- the range the true r could lie in with this number of months (95 %, Fisher's transformation): with eight it is wide;
- r with one month left out at a time: one odd month can make or break it;
- r with the reference moved by one month either way: a better fit there points at wrong dates;
- r day by day, where the days are at hand: good by day and poor by month is a matter of season or drift, poor by both
  is a reference that sees another wind;
- the ground of the reference's grid cell against the mast's: hundreds of metres apart, and the reference cannot see the
  valley or the ridge the mast stands on.
The guidance says what to look at. It never changes a result.
"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd

GROUND_GAP_M = 300.0           # a cell this far above or below the mast stands on other ground
SHIFT_GAIN = 0.15              # r must rise by this much, and to SHIFT_R or more, before a shifted month is worth a question
SHIFT_R = 0.70
ONE_MONTH = 0.20               # one month moves r by this much: it decides the answer
MIN_DAYS = 90
FILE, FILE_OTHER = "reference_evidence.csv", "reference_evidence_other.csv"


def _r(a, b) -> float | None:
    a, b = np.asarray(a, dtype=float), np.asarray(b, dtype=float)
    ok = np.isfinite(a) & np.isfinite(b)
    a, b = a[ok], b[ok]
    return float(np.corrcoef(a, b)[0, 1]) if len(a) >= 3 and a.std() > 0 and b.std() > 0 else None


def interval(r: float, n: int) -> list | None:
    """The 95 % range of a correlation from n pairs (Fisher's transformation); None below five pairs."""
    if n < 5 or not math.isfinite(r) or abs(r) >= 1.0:
        return None
    z, half = math.atanh(r), 1.959964 / math.sqrt(n - 3)
    return [round(math.tanh(z - half), 2), round(math.tanh(z + half), 2)]


def daily_r(clim: dict, daily_path) -> dict | None:
    """r between the mast's daily means and the reference's, on the measured days. None when the days are not at hand."""
    dd = (clim or {}).get("direction_days")
    if not dd or not daily_path or not Path(daily_path).is_file():
        return None
    try:
        p = json.loads(Path(daily_path).read_text(encoding="utf-8"))["properties"]["parameter"]["WS50M"]
        ref = pd.Series(p, dtype=float)
        ref.index = pd.to_datetime(ref.index, format="%Y%m%d")
    except (OSError, KeyError, ValueError, TypeError):
        return None
    mast = pd.Series(dd["ws"], index=pd.date_range(dd["first"], periods=len(dd["ws"]), freq="D"), dtype=float)
    both = pd.concat([mast, ref[ref > -900]], axis=1, join="inner").dropna()
    r = _r(both.iloc[:, 0], both.iloc[:, 1]) if len(both) >= MIN_DAYS else None
    return None if r is None else {"r": round(r, 2), "days": int(len(both))}


def months(res: dict, clim: dict) -> list:
    """Every month of the campaign, with what became of it: used, too few records, or left out with the reference."""
    used = {m["month"]: m for m in res["monthly"]}
    dropped = {m["month"]: m for m in res.get("reference_months_left_out") or []}
    thin = {m["month"] for m in res.get("partial_months_used") or []}
    rows = []
    for k, v in sorted((clim.get("monthly") or {}).items()):
        row = {"month": k, "mast_ms": round(float(v["mean"]), 3), "valid_share_pct": round(100.0 * float(v["share"]), 1), "reference_ms": None}
        if k in used:
            row["reference_ms"] = round(used[k]["reference"], 3)
            row["use"] = "used, with fewer valid records than usual, to complete the year" if k in thin else "used"
        elif k in dropped:
            row["reference_ms"] = round(dropped[k]["reference"], 3)
            row["use"] = "left out: the reference's month breaks the usual mast-to-reference ratio"
        else:
            row["use"] = "left out: too few valid records, or not in the reference"
        rows.append(row)
    return rows


def gather(res: dict, clim: dict, ref: pd.Series, daily_path=None, cell_elevation_m=None, mast_elevation_m=None,
           beside: bool = False) -> dict:
    """res: the finished comparison (weak_reference has run). ref: the monthly reference series. beside: this reference was
    set beside the one carried forward and corrects nothing. Returns the record kept under "evidence" in the result."""
    pairs = res["monthly"]
    n, r = len(pairs), float(res.get("r") or 0.0)
    mast = pd.Series({pd.Period(p["month"], "M"): p["mast"] for p in pairs}, dtype=float)
    rs = pd.Series({pd.Period(p["month"], "M"): p["reference"] for p in pairs}, dtype=float)
    factor = float(res["reference_factor"] if res.get("applied") is False else res["factor"])
    gave = float(res["reference_long_term"] if res.get("applied") is False else res["long_term"])
    out = {"months": n, "r": round(r, 3), "r_squared": round(r * r, 3), "r_range_95": interval(r, n),
           "factor": round(factor, 4), "long_term_it_gives": round(gave, 3), "applied": bool(res.get("applied")) and not beside,
           "campaign_months": months(res, clim), "one_month_out": None, "shifted": None, "daily": daily_r(clim, daily_path),
           "ground": None, "reason": "", "guidance": []}
    if n >= 5:
        each = {str(p): _r(mast.drop(p), rs.drop(p)) for p in mast.index}
        each = {k: v for k, v in each.items() if v is not None}
        if each:
            far = max(each, key=lambda k: abs(each[k] - r))
            out["one_month_out"] = {"lowest": round(min(each.values()), 2), "highest": round(max(each.values()), 2), "month_that_matters_most": far,
                                    "r_without_it": round(each[far], 2)}
        moved = {}
        for k in (-1, 1):
            v = _r(mast.to_numpy(), ref.reindex(mast.index + k).to_numpy(dtype=float))
            if v is not None:
                moved[k] = round(v, 2)
        out["shifted"] = {"reference_one_month_earlier": moved.get(-1), "reference_one_month_later": moved.get(1)}
    if cell_elevation_m is not None and mast_elevation_m is not None:
        out["ground"] = {"reference_cell_m": round(float(cell_elevation_m)), "mast_m": round(float(mast_elevation_m)),
                         "difference_m": round(float(cell_elevation_m) - float(mast_elevation_m))}
    floor = float(res.get("min_r2") or 0.0)
    if beside:
        out["reason"] = (f"Set beside the reference carried forward, and corrects nothing. "
                         + (f"When its months rise, the mast's do not (r {r:.2f} over {n} months)." if res.get("against") else
                            f"It explains {100 * r * r:.0f} % of the mast's month-to-month changes (r {r:.2f} over {n} months).")
                         + f" Its factor would have been {factor:.3f} and the long-term mean {gave:.2f} m/s.")
    elif res.get("against"):
        out["reason"] = (f"Not applied. When the reference's months rise, the mast's do not (r {r:.2f} over {n} months), so it says nothing about "
                         f"the years around the campaign. Its factor would have been {factor:.3f} and the long-term mean {gave:.2f} m/s.")
    elif res.get("applied") is False:
        out["reason"] = (f"Not applied. The reference explains {100 * r * r:.0f} % of the mast's month-to-month changes (r {r:.2f} over {n} months), "
                         f"below the {100 * floor:.0f} % asked for. Its factor would have been {factor:.3f} and the long-term mean {gave:.2f} m/s.")
    elif r * r < floor:
        out["reason"] = (f"Applied with a caution. The reference explains only {100 * r * r:.0f} % of the mast's month-to-month changes (r {r:.2f} over "
                         f"{n} months), below the {100 * floor:.0f} % asked for. It stands in for the calendar months that were not measured.")
    else:
        out["reason"] = f"Applied. The reference explains {100 * r * r:.0f} % of the mast's month-to-month changes (r {r:.2f} over {n} months)."
    if r * r < floor or res.get("against"):
        out["guidance"] = _guidance(out, res, clim, beside)
    return out


def _guidance(e: dict, res: dict, clim: dict, beside: bool = False) -> list:
    """What to look at, the likeliest first. Only what these figures point at, then the steps that always help. beside: this reference is
    the second of two."""
    g, r = [], e["r"]
    d = e["ground"]
    if d and abs(d["difference_m"]) >= GROUND_GAP_M:
        g.append(f"The reference stands on other ground: its grid cell lies at {d['reference_cell_m']:,} m, the mast at {d['mast_m']:,} m. A valley or a "
                 "ridge smaller than the cell makes a wind of its own, with its own seasons. No setting here can mend that.")
    s = e["shifted"] or {}
    better = [(v, w) for v, w in ((s.get("reference_one_month_earlier"), "earlier"), (s.get("reference_one_month_later"), "later")) if v is not None]
    if better and max(better)[0] >= max(SHIFT_R, r + SHIFT_GAIN):
        v, w = max(better)
        g.append(f"Check the dates. With the reference one month {w}, r would be {v:.2f} in place of {r:.2f}: a logger clock, a day-month order or a "
                 "file name may be wrong.")
    o = e["one_month_out"]
    if o and abs(o["r_without_it"] - r) >= ONE_MONTH:
        name = pd.Period(o["month_that_matters_most"], "M").strftime("%B %Y")
        g.append(f"Look at {name}. Without it, r would be {o['r_without_it']:.2f} in place of {r:.2f}. Check that month's records for icing, a failing cup or gaps.")
    day = e["daily"]
    if day:
        if day["r"] >= 0.6:
            g.append(f"Day by day the two do follow each other (r {day['r']:.2f} over {day['days']} days), so the reference sees the same weather and "
                     "parts from the mast over the seasons. Look for a cup that drifts or a height that changes, then for a local seasonal wind.")
        else:
            g.append(f"Day by day they do not follow each other either (r {day['r']:.2f} over {day['days']} days): the reference sees another wind. "
                     "Check the mast's position first, then look for another reference.")
    ci = e["r_range_95"]
    if ci and ci[1] - ci[0] >= 0.5:
        g.append(f"{e['months']} months say little about a correlation: the true one could lie anywhere from {ci[0]:.2f} to {ci[1]:.2f}. More months settle it.")
    hc = (clim.get("height_choice") or {})
    if hc.get("warning"):
        g.append(f"Another height of the mast has the better record: try {hc['recommended_m']:g} m (Mast data, Height to work from) and compare again.")
    two = res.get("second")
    if two:                                                             # a second one was given: advise what is left to do
        own, other = e["r_squared"], max(0.0, float(two["r"])) ** 2
        if other > own + 0.01 and other >= float(res.get("min_r2") or 0.0):
            g.append(f"The other reference follows the mast more closely (r squared {other:.2f} against {own:.2f}): let the closer one be carried (Long-term correction, Reference carried forward).")
        else:
            g.append(f"Two references stand beside this mast by now, with an r squared of {own:.2f} and {other:.2f}. A nearby station with ten years or more of its own measurements, or more months "
                     "from this mast, says more than a third reanalysis.")
    elif not beside:
        g.append("Try a second reference: ERA5 for this position, or a nearby station with ten years or more. It is set beside the first, and the closer one is carried.")
    if res.get("applied") is False:
        g.append("Until then the measured mean stands, with the wider uncertainty of a campaign without long-term correction.")
    return g


def write(folder: Path, e: dict, name: str = FILE) -> str:
    """The months as a file of their own, beside longterm.json."""
    rows = e["campaign_months"]
    with open(Path(folder) / name, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["month", "mast_ms", "valid_share_pct", "reference_ms", "use"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    return name
