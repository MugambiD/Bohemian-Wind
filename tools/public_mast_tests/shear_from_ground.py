"""Does the ground upwind foretell the shear a mast measures? Land cover, and land cover with tree heights, on the public masts.

    python tools/public_mast_tests/shear_from_ground.py FOLDER [--group development|hold-out|all] [--out FOLDER] [--maps FOLDER]

FOLDER holds the World Bank's mast files as they come from ENERGYDATA.info (see extrapolation.py). Land cover and tree
heights are downloaded for each mast (about 2 MB each) and kept in the folder given with --maps.

Written down before any result (23 December 2026):
- Records with 7 m/s or more at the top height; sectors of 30 degrees with 150 records or more; masts with 4 such sectors.
- Measured: the exponent between the lowest cup height from 30 m up and the top, from the means of the same records.
- Models, neutral, no figure fitted to the masts: 0.14 everywhere; land cover (bohemian_wind/flow/roughness.py); land cover
  with tree heights.
- Score: mean absolute error over the sectors of a mast, then over masts. Masts split as in extrapolation_methods.py. The
  form of the tree heights (mean of a 10 m cell, its 95th percentile, or one for each use) was chosen on the first group.
- Marks on the hold-out group: where trees stand on a tenth of the ground or more within 5 km, tree heights 10 % better than
  land cover alone; elsewhere no more than 2 % worse; land cover 10 % better than 0.14.

Result (shear_from_ground.csv): first mark missed, second met, third missed. See docs/validation/flow-models.md.

[COMPLIANCE] Developer screening test on public data (World Bank / ESMAP, ESA WorldCover, Canopy Height Maps v2; CC BY 4.0).
Not an accredited or bankable assessment, and not for financing decisions.
"""
import argparse
import csv
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import extrapolation_methods as em  # noqa: E402
from bohemian_wind.flow import roughness as R  # noqa: E402
from bohemian_wind.loggers import toa5_mast as tm  # noqa: E402

LEAST_MS, LEAST_RECORDS, LEAST_SECTORS, LOWEST_M, HALF_KM = 7.0, 150, 4, 30.0, 21.0
FIXED = 0.14


def by_sector(low: pd.Series, top: pd.Series, direction: pd.Series, z_low: float, z_top: float) -> pd.DataFrame:
    """The exponent in each 30-degree sector, from the means of the records both heights have in fast wind."""
    a = pd.concat([low, top, direction], axis=1, keys=["low", "top", "dir"]).dropna()
    a = a[(a.top >= LEAST_MS) & (a.low > 0.5)]
    sector = np.floor(((a.dir + 15.0) % 360.0) / 30.0).astype(int) % 12
    g = a.groupby(sector).agg(low=("low", "mean"), top=("top", "mean"), records=("top", "size"))
    g = g[g.records >= LEAST_RECORDS]
    return g.assign(exponent=np.log(g.top / g.low) / np.log(z_top / z_low))


def foretold(rmap, sector: int, z_low: float, z_top: float) -> float:
    d = float(rmap.displaced(0.0, 0.0, sector * 30.0, 30.0)[0])
    u = R.speeds(R.rings_upwind(rmap, 0.0, 0.0, sector * 30.0, 30.0), np.array([z_low, z_top]) - d)[0]
    return float(np.log(u[1] / u[0]) / np.log(z_top / z_low))


def one(path: Path, maps: Path) -> list:
    frame, direction, top, seen = em.mast(path)
    loaded = tm.load([str(path)], log=lambda m: None)
    at = tm.gps_position(loaded["data"]) or tm.header_site(loaded["infos"])
    low = min(c for c in frame.columns if c >= LOWEST_M)
    g = by_sector(frame[low], seen, direction, low, top)
    if len(g) < LEAST_SECTORS:
        return []
    lat, lon = float(at["lat"]), float(at["lon"])
    cover, trees = R.fetch_worldcover(lat, lon, HALF_KM, maps, log=lambda s: None), R.fetch_trees(lat, lon, HALF_KM, maps, log=lambda s: None)
    plain, tall = R.from_rasters([cover], lat, lon, HALF_KM), R.from_rasters([cover], lat, lon, HALF_KM, trees=trees)
    share = R.from_rasters([cover], lat, lon, 5.0, trees=trees).tree_share
    return [{"sector_deg": int(s) * 30, "records": int(g.records[s]), "from_m": low, "to_m": top, "trees_within_5km_pct": round(100 * share, 2),
             "measured": round(float(g.exponent[s]), 4), "land_cover": round(foretold(plain, s, low, top), 4), "with_trees": round(foretold(tall, s, low, top), 4)} for s in g.index]


def score(d: pd.DataFrame) -> pd.DataFrame:
    """Mean absolute error of each model at each mast, with the share of trees round it."""
    d = d.assign(fixed=FIXED)
    ways = ["fixed", "land_cover", "with_trees"]
    e = d[ways].sub(d.measured, axis=0).abs().groupby(d.mast).mean()
    return e.assign(trees=d.groupby("mast").trees_within_5km_pct.first(), group=d.groupby("mast").group.first())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--group", default="all", choices=("development", "hold-out", "all"))
    ap.add_argument("--out", type=Path, default=HERE)
    ap.add_argument("--maps", type=Path, default=Path("shear_from_ground_maps"))
    a = ap.parse_args(argv)
    rows = []
    for r in csv.DictReader(open(HERE / "extrapolation.csv", encoding="utf-8")):
        group = em.group_of(r["sha256"])
        found = next(a.folder.rglob(r["file"]), None)
        if (a.group != "all" and group != a.group) or found is None:
            continue
        got = one(found, a.maps)
        print(f"{r['mast']}: {len(got)} sectors", flush=True)
        rows += [{"country": r["country"], "mast": r["mast"], "group": group, **g} for g in got]
    d = pd.DataFrame(rows)
    d.to_csv(a.out / "shear_from_ground.csv", index=False)
    s = score(d)
    for g, q in s.groupby("group"):
        w = q.trees >= 10.0
        for name, part in (("trees on a tenth or more", q[w]), ("fewer trees", q[~w]), ("all", q)):
            print(f"{g}, {name} ({len(part)} masts):", part[["fixed", "land_cover", "with_trees"]].mean().round(4).to_dict())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
