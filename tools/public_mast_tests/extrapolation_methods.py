"""Which way of carrying the wind upwards does best? 13 ways on 47 public masts (60 to 80 m) and on three public LiDARs (80 to 160 m).

    python tools/public_mast_tests/extrapolation_methods.py FOLDER [--out FOLDER] [--group development|hold-out|all]

FOLDER holds the World Bank's mast files as they come from ENERGYDATA.info (see extrapolation.py), the LiDAR files among them.

The method, fixed before any figure but the present way's was seen (23 December 2026):
- Every cup at the top height is taken out right after reading, before any check. What is left goes through the program's
  reading and checks, and each way (bohemian_wind/profiles.py, METHODS) carries the highest height left to the top.
- Masts are split by the last hexadecimal digit of the file's SHA-256 in extrapolation.csv: 0 to 7 development, 8 to f
  hold-out. The way with the lowest mean absolute error on the first group is the candidate. On the second it is set against
  the present way once. "Better" needs a lower error and a 95 % bootstrap interval of the difference that lies below nought.
- Score: the error of the mean over the records both heights have; also the error of the mean cube, which energy follows.
- LiDARs: heights to 80 m go in, 100 to 160 m are predicted. Nothing is chosen on them.

[COMPLIANCE] Developer screening test on public data (World Bank / ESMAP, CC BY 4.0). Not an accredited or bankable
assessment, and not for financing decisions.
"""
import argparse
import csv
import hashlib
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import extrapolation as base  # noqa: E402
from bohemian_wind import profiles as pf  # noqa: E402
from bohemian_wind.analysis import analyse  # noqa: E402
from bohemian_wind.loggers import toa5_mast as tm  # noqa: E402
from bohemian_wind.qc import run_qc  # noqa: E402
from bohemian_wind.sympro import Dataset  # noqa: E402

LIDARS = ("ayshalidar", "debrebirhanlidar", "seladingaylidar")
LIDAR_TOP, LIDAR_TARGETS = 80.0, (100.0, 120.0, 140.0, 160.0)


def group_of(sha: str) -> str:
    return "development" if int(sha[-1], 16) < 8 else "hold-out"


def score(frame: pd.DataFrame, seen: pd.Series, z: float, wd) -> tuple:
    """({way: (error of the mean, error of the mean cube, scatter record by record)}, records, measured mean), errors in per
    cent, over the records in which the highest height left and the measured one are both valid."""
    top = max(frame.columns)
    seen = seen.reindex(frame.index)
    both = (frame[top].notna() & seen.notna()).to_numpy()
    s = seen.to_numpy(dtype=float)[both]
    m, c = float(s.mean()), float((s ** 3).mean())
    out = {}
    for k in pf.METHODS:
        try:
            v = pf.carry(frame, z, k, wd).to_numpy(dtype=float)[both]
        except ValueError:
            continue
        out[k] = (100 * (float(v.mean()) / m - 1), 100 * (float((v ** 3).mean()) / c - 1), 100 * float(np.sqrt(((v - s) ** 2).mean())) / m)
    return out, int(both.sum()), m


def mast(path) -> tuple:
    """(heights left, direction, top height, what the top measured)."""
    whole, _ = base.heights(path)
    top = max(whole)
    left, sh = base.heights(path, withhold=top)
    frame = pd.DataFrame({h: left[h]["ws"] for h in sorted(sh["heights"])})        # as the program: heights never measured together with the rest stay out
    if max(left) not in frame:
        raise ValueError("the highest height left was not measured together with the others")
    return frame, left[max(left)]["wd"], top, whole[top]["ws"]


def lidar(path) -> tuple:
    """(heights to 80 m, direction, {target: what it measured}); the heights above 80 m are taken out before the checks."""
    def go(keep):
        L = tm.load([str(path)], log=lambda m: None)
        data = L["data"]
        gone = [c for c in data.columns if (m := base.COLUMN.match(str(c).replace("_Avail", "_Avg"))) and not keep(float(m["h"]))]
        data = data.drop(columns=gone)
        pts, _ = tm.build_points(data, L["infos"])
        ds = Dataset(files=L["paths"], data=data, columns={}, site={}, loggers=[], ipacks=[], channel_history=pd.DataFrame(), source_format=L["format"], source=L["source"])
        ds.points = {"visits": [], "excluded": []}
        q = run_qc(ds, [s for s, _ in pts])
        return analyse(ds, q, [s for s, t in pts if not t])["heights"]
    low, high = go(lambda h: h <= LIDAR_TOP), go(lambda h: True)
    return pd.DataFrame({h: low[h]["ws"] for h in sorted(low)}), low[max(low)]["wd"], {z: high[z]["ws"] for z in LIDAR_TARGETS if z in high}


def table(rows: list, what: str = "error_pct") -> pd.DataFrame:
    e = pd.DataFrame(rows).pivot_table(index="mast", columns="method", values=what, sort=False)
    e = e[[k for k in pf.METHODS if k in e]]
    return pd.DataFrame({"masts": e.notna().sum(), "mean absolute error": e.abs().mean(), "bias": e.mean(), "root mean square": np.sqrt((e ** 2).mean()),
                         "within 2 %": (e.abs() <= 2).sum(), "largest": e.abs().max()})


def against(rows: list, a: str, b: str = "present", draws: int = 10000) -> tuple:
    """(mean difference of the absolute errors a - b over the masts, its 95 % bootstrap interval, masts on which a is better, masts)."""
    d = pd.DataFrame(rows).pivot_table(index="mast", columns="method", values="error_pct", sort=False)
    x = (d[a].abs() - d[b].abs()).dropna().to_numpy()
    m = x[np.random.default_rng(20261223).integers(0, len(x), (draws, len(x)))].mean(axis=1)
    return float(x.mean()), float(np.quantile(m, 0.025)), float(np.quantile(m, 0.975)), int((x < 0).sum()), len(x)


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("--out", type=Path, default=Path("extrapolation_methods_out"))
    a.add_argument("--group", choices=("development", "hold-out", "all"), default="all")
    a.add_argument("--lidars", action="store_true", help="the LiDARs only")
    a = a.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    found = {p.name: p for p in sorted(a.folder.rglob("*_qc.csv"))}
    rows = []
    for r in [] if a.lidars else csv.DictReader(open(HERE / "extrapolation.csv", encoding="utf-8")):
        g = group_of(r["sha256"])
        if a.group not in ("all", g):
            continue
        if r["file"] not in found:
            print(f"{r['file']}: not in the folder, skipped")
            continue
        if hashlib.sha256(found[r["file"]].read_bytes()).hexdigest() != r["sha256"]:
            print(f"{r['file']}: another file than the one published, not counted")
            continue
        try:
            frame, wd, top, seen = mast(found[r["file"]])
            got, n, m = score(frame, seen, top, wd)
        except (Exception, SystemExit) as e:  # noqa: BLE001  (a file that cannot be run is said, and never a pass)
            print(f"{r['mast']}: not run ({type(e).__name__}: {e})", flush=True)
            continue
        for k, (e1, e3, s) in got.items():
            rows.append({"country": r["country"], "mast": r["mast"], "group": g, "from_m": max(frame.columns), "to_m": top, "records": n, "measured_ms": round(m, 4), "method": k,
                         "error_pct": round(e1, 3), "cube_error_pct": round(e3, 3), "record_scatter_pct": round(s, 2)})
        print(f"{r['country']}, {r['mast']} ({g}): " + ", ".join(f"{k} {v[0]:+.2f}" for k, v in got.items()) + f"; published {float(r['error_pct']):+.2f}", flush=True)
    if rows:
        name = f"extrapolation_methods{'' if a.group == 'all' else '_' + a.group}.csv"
        pd.DataFrame(rows).to_csv(a.out / name, index=False, lineterminator="\n")
        for g in ("development", "hold-out"):
            q = [r for r in rows if r["group"] == g]
            if q:
                print(f"\n{g}\n{table(q).round(2).to_string()}\nmean cube\n{table(q, 'cube_error_pct').round(2).to_string()}")
    if a.group == "all" or a.lidars:
        out = []
        for name in LIDARS:
            p = next((v for k, v in found.items() if name in k), None)
            if p is None:
                print(f"{name}: not in the folder, skipped")
                continue
            frame, wd, seen = lidar(p)
            for z, s in seen.items():
                got, n, m = score(frame, s, z, wd)
                for k, (e1, e3, sc) in got.items():
                    out.append({"site": name.replace("lidar", ""), "from_m": max(frame.columns), "to_m": z, "records": n, "measured_ms": round(m, 4), "method": k, "error_pct": round(e1, 3),
                                "cube_error_pct": round(e3, 3), "record_scatter_pct": round(sc, 2)})
        if out:
            d = pd.DataFrame(out)
            d.to_csv(a.out / "extrapolation_methods_lidar.csv", index=False, lineterminator="\n")
            print(d.pivot_table(index=["site", "to_m"], columns="method", values="error_pct", sort=False).round(2).to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
