"""Flow models against masts: one mast predicts another, and what the other one measured is the judge.

For every ordered pair of masts, each flow model gives, for every wind direction, the ratio of the wind at the second
mast to the wind at the first. The first mast's records times those ratios are the prediction, record by record, and
only records that both masts hold are used, so no season or gap can make a model look good or bad.

Four figures judge it:
  mean     error of the mean wind speed
  cube     error of the mean of the speed cubed, which is what turns into energy: two errors that cancel in the mean
           do not cancel here
  sectors  how far the ratios by direction are from the measured ones, weighted by the energy each direction brings:
           a model that is right for the wrong reason shows here
  unchanged   the same three figures for the simplest guess, the first mast's wind carried across as it is

A model is only worth using here when it does better than that guess. A few pairs say little, and masts that differ
in height, ground or distance from the turbines say little about the turbines.

[COMPLIANCE] A developer screening test. It validates no model for other sites and awards no label.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

MIN_RECORDS = 1000          # fewer shared records than about a week of ten-minute values say nothing
MIN_SECTOR = 30             # records a direction needs for its own measured ratio


class CrossCheckError(RuntimeError):
    """A problem the user can fix; the message says how."""


@dataclass
class Mast:
    name: str
    lat: float
    lon: float
    height_m: float
    ws: pd.Series                 # wind speed at height_m, m/s, by time
    wd: pd.Series                 # wind direction, degrees, by time
    turned: float = 0.0           # degrees already added to the directions, as the list asked


def shared(a: Mast, b: Mast) -> pd.DataFrame:
    """The records both masts hold: speed at both, direction at the first."""
    j = pd.concat([a.ws.rename("ua"), a.wd.rename("da"), b.ws.rename("ub")], axis=1, join="inner").dropna()
    return j[(j["ua"] >= 0) & (j["ub"] >= 0)]


def sector_of(direction, centres) -> np.ndarray:
    n = len(centres)
    return np.floor(((np.asarray(direction, dtype=float) - float(centres[0]) + 180.0 / n) % 360.0) / (360.0 / n)).astype(int) % n


def score(j: pd.DataFrame, ratio, centres) -> dict:
    """How well sector ratios carry the first mast's records to the second."""
    ratio = np.asarray(ratio, dtype=float)
    sec = sector_of(j["da"], centres)
    said = j["ua"].to_numpy() * ratio[sec]
    ub, ua = j["ub"].to_numpy(), j["ua"].to_numpy()
    n = len(centres)
    count = np.bincount(sec, minlength=n)
    with np.errstate(invalid="ignore", divide="ignore"):
        seen = np.bincount(sec, weights=ub, minlength=n) / np.bincount(sec, weights=ua, minlength=n)
    seen = np.where(count >= MIN_SECTOR, seen, np.nan)
    energy = np.bincount(sec, weights=ua ** 3, minlength=n)
    ok = np.isfinite(seen)
    w = np.where(ok, energy, 0.0)
    rel = np.where(ok, ratio / np.where(ok, seen, 1.0) - 1.0, 0.0)
    return {"mean_pct": 100.0 * (said.mean() / ub.mean() - 1.0), "cube_pct": 100.0 * ((said ** 3).mean() / (ub ** 3).mean() - 1.0),
            "sector_rms_pct": 100.0 * float(np.sqrt((w * rel ** 2).sum() / max(w.sum(), 1e-12))),
            "measured_ratio": [None if not np.isfinite(v) else float(v) for v in seen], "ratio": [float(v) for v in ratio],
            "energy_share": [float(v) for v in energy / max(energy.sum(), 1e-12)]}


def pair(a: Mast, b: Mast, ratios: dict, centres) -> dict:
    """One ordered pair. ratios: {model: [sector] ratio at b over a}. "unchanged" is added."""
    j = shared(a, b)
    if len(j) < MIN_RECORDS:
        raise CrossCheckError(f"{a.name} and {b.name} share {len(j):,} records with speeds at both and a direction at the first: at least {MIN_RECORDS:,} are needed.")
    out = {"from": a.name, "to": b.name, "records": int(len(j)), "first": str(j.index[0]), "last": str(j.index[-1]),
           "months": int(pd.DatetimeIndex(j.index).month.nunique()), "correlation": float(np.corrcoef(j["ua"], j["ub"])[0, 1]),
           "mean_from": float(j["ua"].mean()), "mean_to": float(j["ub"].mean()), "models": {}}
    for key, r in {"unchanged": np.ones(len(centres)), **ratios}.items():
        out["models"][key] = score(j, r, centres)
    return out


def summary(pairs: list) -> dict:
    """Mean absolute errors over the pairs, per model, over the pairs every model has."""
    keys = list(dict.fromkeys(k for p in pairs for k in p["models"]))
    common = [p for p in pairs if all(k in p["models"] for k in keys)]
    out = {}
    for k in keys:
        rows = [p["models"][k] for p in common]
        base = [p["models"]["unchanged"] for p in common]
        if not rows:
            continue
        mae = lambda f: float(np.mean([abs(r[f]) for r in rows]))      # noqa: E731
        out[k] = {"pairs": len(rows), "mean_mae_pct": mae("mean_pct"), "cube_mae_pct": mae("cube_pct"), "sector_rms_pct": float(np.mean([r["sector_rms_pct"] for r in rows])),
                  "mean_bias_pct": float(np.mean([r["mean_pct"] for r in rows])),
                  "better_mean": int(sum(abs(r["mean_pct"]) < abs(q["mean_pct"]) for r, q in zip(rows, base))),
                  "better_cube": int(sum(abs(r["cube_pct"]) < abs(q["cube_pct"]) for r, q in zip(rows, base)))}
    return out
