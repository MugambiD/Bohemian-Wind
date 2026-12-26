"""Ways to correct a wind map, compared at masts that had no part in them: the map as it is, the map carried from the
nearest mast by a flow model, one factor, and a relation learned from traits of the sites.

A correction that is tried on the masts it was made from always looks good. So the unit here is the independent site
(masts within 50 km are one), and what is held out is a whole region, with every site in it. A verdict needs enough of
both. Below that the frame shows what there is, says how much is missing, and learns nothing: with a few sites a
learned relation finds a pattern in anything.

  python -m bohemian_wind.ai.map_frame sites.csv --out <folder>

sites.csv: name, lat, lon, measured_ms, map_ms; optional region and physical_ms (the value carried from the nearest
other mast by a flow model); every other column of numbers is a trait of the site, such as elevation_m or map_shear.
measured_ms is a long-term mean, map_ms the map's value at the same height.

[COMPLIANCE] A research aid, Experimental. It changes no map and no project. Not for financing decisions.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

from .. import correction, tables

# Fixed on 26 December 2026, before anything was learned from a site. A result never changes them.
SAME_SITE_KM = 50.0
SAME_REGION_KM = 300.0
LEAST = {"sites": 65, "regions": 10, "held_out_sites": 20, "held_out_regions": 4}
GAIN_POINTS, GAIN_SHARE = 3.0, 0.2          # least useful fall of the mean absolute error: percentage points, and share of it
REGION_WORSE, SITE_WORSE, SITES_WORSE = 1.0, 5.0, 0.1      # largest worsening: a region's mean, a site's error, share of sites
PENALTIES = (1.0, 3.0, 10.0, 30.0, 100.0, 300.0, 1000.0)
ARMS = ("map as it is", "carried from the nearest mast", "one factor", "learned")
KNOWN = ("name", "lat", "lon", "measured_ms", "map_ms", "region", "physical_ms")


class FrameError(ValueError):
    pass


def joined(lat, lon, km: float) -> np.ndarray:
    """Group numbers: places nearer than km are one group, and so are the neighbours of neighbours."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    n, group = len(lat), np.arange(len(lat))
    for i in range(n):
        near = np.flatnonzero(correction.distance_km(lat[i], lon[i], lat, lon) < km)
        for g in {group[j] for j in near}:
            group[group == g] = group[i]
    return np.unique(group, return_inverse=True)[1]


def read_sites(path) -> list:
    rows = tables.cells(tables.text_of(Path(path)))
    if len(rows) < 2:
        raise FrameError(f"{Path(path).name} holds no site.")
    head = [c.strip().lower() for c in rows[0]]
    for need in ("name", "lat", "lon", "measured_ms", "map_ms"):
        if need not in head:
            raise FrameError(f"{Path(path).name} has no column {need}.")
    out = []
    for i, r in enumerate(rows[1:], start=2):
        d = dict(zip(head, (c.strip() for c in r)))
        if not any(d.values()):
            continue
        s = {"name": d["name"], "region": d.get("region", ""), "traits": {}}
        for k in head:
            if k in ("name", "region"):
                continue
            try:
                v = float(d.get(k) or "nan")
            except ValueError as e:
                raise FrameError(f"line {i}: {k} is not a number: {d[k]!r}") from e
            if k in KNOWN:
                s[k] = v
            else:
                s["traits"][k] = v
        if not (np.isfinite([s["lat"], s["lon"], s["measured_ms"], s["map_ms"]]).all() and s["measured_ms"] > 0 and s["map_ms"] > 0):
            raise FrameError(f"line {i}: {s['name']} needs a position and two wind speeds above 0.")
        out.append(s)
    return out


def independent(sites: list) -> list:
    """One entry for each independent site: masts within 50 km are averaged (their ratios), and the region is added."""
    if not sites:
        return []
    g = joined([s["lat"] for s in sites], [s["lon"] for s in sites], SAME_SITE_KM)
    out = []
    names = sorted({k for s in sites for k in s["traits"]})
    for k in range(g.max() + 1):
        q = [s for s, x in zip(sites, g) if x == k]
        ratio = float(np.exp(np.mean([np.log(s["measured_ms"] / s["map_ms"]) for s in q])))
        phys = [s["physical_ms"] / s["measured_ms"] for s in q if np.isfinite(s.get("physical_ms", np.nan))]
        out.append({"name": " + ".join(s["name"] for s in q), "masts": len(q), "lat": float(np.mean([s["lat"] for s in q])), "lon": float(np.mean([s["lon"] for s in q])), "ratio": ratio,
                    "physical": float(np.mean(phys)) if phys else None, "given": q[0]["region"], "traits": {t: float(np.mean([s["traits"].get(t, np.nan) for s in q])) for t in names}})
    given = all(s["given"] for s in out)
    r = np.unique([s["given"] for s in out], return_inverse=True)[1] if given else joined([s["lat"] for s in out], [s["lon"] for s in out], SAME_REGION_KM)
    for s, x in zip(out, r):
        s["region"] = int(x)
    return out


def common_error(ratios) -> dict:
    """Do the sites err the same way? The mean of the map's error, how far the sites scatter round it, and the mean against its own uncertainty."""
    return correction.common_error(ratios)


# ---------- the arms ----------

def _design(sites: list, names: list, like: tuple | None = None) -> tuple:
    X = np.array([[s["traits"].get(k, np.nan) for k in names] for s in sites], float).reshape(len(sites), len(names))
    if like is None:
        with np.errstate(invalid="ignore"):
            mid, wide = np.nanmean(X, axis=0), np.nanstd(X, axis=0)
        like = (np.nan_to_num(mid), np.where(np.isfinite(wide) & (wide > 1e-12), wide, 1.0))
    Z = np.nan_to_num((X - like[0]) / like[1])                              # a trait nobody gave says nothing
    return np.column_stack([np.ones(len(sites)), np.clip(Z, -3, 3)]), like


def fit(sites: list, names: list, penalty: float) -> tuple:
    """Ridge on the logarithm of measured over mapped. The constant is held back as the traits are, so that few sites correct little."""
    X, like = _design(sites, names)
    y = np.log([s["ratio"] for s in sites])
    return np.linalg.solve(X.T @ X + penalty * np.eye(X.shape[1]), X.T @ y), like


def predict(model: tuple, sites: list, names: list) -> np.ndarray:
    return np.exp(_design(sites, names, model[1])[0] @ model[0])


def _split(sites: list):
    regions = sorted({s["region"] for s in sites})
    for r in regions:
        yield r, [s for s in sites if s["region"] != r], [s for s in sites if s["region"] == r]


def penalty_from(sites: list, names: list) -> float:
    """The penalty that does best when each region of these sites is left out in turn. The held-out region has no part in it."""
    best = None
    for p in PENALTIES:
        e = [abs(f / s["ratio"] - 1.0) for _, learn, held in _split(sites) if learn for f, s in zip(predict(fit(learn, names, p), held, names), held)]
        if e and (best is None or np.mean(e) < best[0] - 1e-9):
            best = (float(np.mean(e)), p)
    return best[1] if best else PENALTIES[-1]


def evidence(sites: list) -> dict:
    n = {r: sum(s["region"] == r for s in sites) for r in {s["region"] for s in sites}}
    return {"sites": len(sites), "regions": len(n), "enough": len(sites) >= LEAST["sites"] and len(n) >= LEAST["regions"],
            "missing_sites": max(LEAST["sites"] - len(sites), 0), "missing_regions": max(LEAST["regions"] - len(n), 0)}


def compare(sites: list, names: list | None = None) -> dict:
    """Every arm at every independent site, its whole region left out. The learned arm runs only where the evidence is enough."""
    sites = independent(sites)
    if len(sites) < 2:
        raise FrameError("Two independent sites are the least that can be set against each other.")
    names = sorted({k for s in sites for k, v in s["traits"].items() if np.isfinite(v)}) if names is None else names
    ev = evidence(sites)
    rows = []
    for region, learn, held in _split(sites):
        factor = correction.one_factor([s["ratio"] for s in learn]) if learn else None
        learned = predict(fit(learn, names, penalty_from(learn, names)), held, names) if ev["enough"] else [None] * len(held)
        for s, k in zip(held, learned):
            e = {"map as it is": 100 * (1 / s["ratio"] - 1), "carried from the nearest mast": None if s["physical"] is None else 100 * (s["physical"] - 1),
                 "one factor": None if factor is None else 100 * (factor / s["ratio"] - 1), "learned": None if k is None else 100 * (float(k) / s["ratio"] - 1)}
            rows.append({"name": s["name"], "region": region, "errors": e})
    out = {"evidence": ev, "least": LEAST, "traits": names, "rows": rows, "arms": {}, "regions": {}}
    for a in ARMS:
        e = np.array([r["errors"][a] for r in rows if r["errors"][a] is not None], float)
        out["arms"][a] = {"sites": int(len(e)), "mae_pct": float(np.abs(e).mean()) if len(e) else None, "bias_pct": float(e.mean()) if len(e) else None}
    for r in sorted({s["region"] for s in sites}):
        q = [s["ratio"] for s in sites if s["region"] == r]
        out["regions"][r] = {"sites": len(q), **(common_error(q) if len(q) >= 3 else {})}
    out.update(verdict(out))
    return out


def verdict(res: dict) -> dict:
    """The learned arm against the better of the map as it is and the one factor, by the marks above."""
    if not res["evidence"]["enough"]:
        ev = res["evidence"]
        want = [f"{ev['missing_sites']} more independent sites" if ev["missing_sites"] else "", f"{ev['missing_regions']} more regions" if ev["missing_regions"] else ""]
        return {"verdict": "not enough sites", "why": f"{ev['sites']} independent sites in {ev['regions']} regions. It takes {' and '.join(w for w in want if w)}. Nothing was learned from them."}
    base = min(("map as it is", "one factor"), key=lambda a: res["arms"][a]["mae_pct"])
    b, k = res["arms"][base]["mae_pct"], res["arms"]["learned"]["mae_pct"]
    d = np.array([abs(r["errors"]["learned"]) - abs(r["errors"][base]) for r in res["rows"]])
    reg = np.array([r["region"] for r in res["rows"]])
    by = {int(r): float(d[reg == r].mean()) for r in np.unique(reg)}
    marks = {"useful": b - k >= GAIN_POINTS and b - k >= GAIN_SHARE * b, "no region worse": max(by.values()) <= REGION_WORSE, "few sites much worse": float((d > SITE_WORSE).mean()) <= SITES_WORSE}
    word = "improved" if all(marks.values()) else "worse" if k > b + correction.VERDICT_PP else "no change"
    return {"verdict": word, "against": base, "gain_points": b - k, "marks": marks, "change_by_region": by, "sites_much_worse_share": float((d > SITE_WORSE).mean()),
            "why": f"Mean error {k:.1f} % against {b:.1f} % for the {base}, each region left out in turn."}


def run(path, out, log=print) -> dict:
    res = compare(read_sites(path))
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "map_frame.json").write_text(json.dumps(res, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    with open(out / "sites.csv", "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["site", "region", *(f"{a}: error, %" for a in ARMS)])
        w.writerows([r["name"], r["region"], *("" if r["errors"][a] is None else round(r["errors"][a], 2) for a in ARMS)] for r in res["rows"])
    log(f"{res['verdict']}. {res['why']}")
    for a, x in res["arms"].items():
        log(f"  {a}: " + (f"mean error {x['mae_pct']:.1f} %, leaning {x['bias_pct']:+.1f} %, at {x['sites']} sites" if x["sites"] else "not run"))
    return res


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m bohemian_wind.ai.map_frame", description="Ways to correct a wind map, compared at sites whose whole region was left out.")
    p.add_argument("sites", help="CSV: name, lat, lon, measured_ms, map_ms, and traits of each site")
    p.add_argument("--out", required=True, help="folder for the comparison")
    a = p.parse_args(argv)
    try:
        run(a.sites, a.out)
    except (FrameError, correction.CorrectionError, OSError, ValueError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
