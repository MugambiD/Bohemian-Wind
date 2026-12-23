"""The flow models against the Askervein hill: a 116 m hill in the Outer Hebrides, measured in 1983 by some 50 anemometers.

    python tools/public_benchmarks/askervein.py [--data FOLDER] [--cfd 80 57 40] [--windninja] [--out askervein_out]

The terrain and the measurements are the IEA Wind Task 31 benchmark set (Zenodo record 4095052, CC BY 4.0, CENER; from
Taylor and Teunissen 1983 and 1985). They are downloaded to FOLDER when they are not there.

What is compared: the fractional speed-up at 10 m above ground for the wind from 210 degrees (run TU03-B): the wind at a
point over the wind at the reference site 3 km upwind, less one. Roughness length 0.03 m, as the benchmark gives it.
Points behind the crest (north-east of it) are counted apart: the flow separates there, which no linear or
mass-conserving model can show.

--cfd runs OpenFOAM, which must be installed: a few minutes at 80 m cells, an hour or so at 40 m, on two processors.

[COMPLIANCE] A developer test on public data. It validates no model for a site.
"""
import argparse
import csv
import math
import sys
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import numpy as np  # noqa: E402
from scipy.interpolate import LinearNDInterpolator, RegularGridInterpolator  # noqa: E402

from bohemian_wind.flow import cfd, linear  # noqa: E402
from bohemian_wind.terrain import Grid  # noqa: E402

URL = "https://zenodo.org/api/records/4095052/files/{}/content"
FILES = ("askervein_elevation-roughness.map", "askervein_validation1.txt")
TOP = (75387.0, 23735.0)                       # hill top, metres on the benchmark's own grid
REFERENCE = (74300.0, 20980.0)
WIND, Z, Z0 = 210.0, 10.0, 0.03
BEHIND = ("ANE20", "ANE40", "AANE20", "AANE30", "AANE40", "AANE60")


def data(folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        if not (folder / f).is_file():
            print(f"Downloading {f} from Zenodo ...")
            urllib.request.urlretrieve(URL.format(f), folder / f)          # noqa: S310


def contours(path: Path) -> tuple:
    """Points and heights of the contour lines (a map file: lines with one number and a count are heights)."""
    lines = path.read_text(encoding="latin-1").split("\n")[4:]
    pts, z, i = [], [], 0
    while i < len(lines):
        head = lines[i].split()
        i += 1
        if not head:
            continue
        n, vals = int(float(head[-1])), []
        while len(vals) < 2 * n:
            vals += [float(v) for v in lines[i].split()]
            i += 1
        if len(head) != 3:                      # height alone, or roughness, roughness and height
            pts.append(np.array(vals).reshape(n, 2))
            z.append(np.full(n, float(head[-2])))
    return np.concatenate(pts), np.concatenate(z)


def terrain(folder: Path, half: float = 6000.0, res: float = 25.0) -> Grid:
    p, z = contours(folder / FILES[0])
    p, first = np.unique(p.round(1), axis=0, return_index=True)
    a = np.arange(-half, half + res / 2, res)
    X, Y = np.meshgrid(a, a)
    e = LinearNDInterpolator(p - np.array(TOP), z[first])(X, Y)
    return Grid(x=a, y=a.copy(), elev=np.nan_to_num(e), lat0=57.19, lon0=-7.37, source="Askervein benchmark, Zenodo 4095052")


def measured(folder: Path) -> list:
    out = []
    for r in csv.DictReader(open(folder / FILES[1], encoding="utf-8")):
        f = float(r["FSR"])
        if f > -900 and r["Name"] != "RS" and float(r["H(m)"]) == Z:
            out.append({"point": r["Name"], "x": float(r["X(m)"]) - TOP[0], "y": float(r["Y(m)"]) - TOP[1], "measured": f})
    return out


def top_profile(folder: Path) -> list:
    """The speed-up over the hill top at each height that both the hill top and the reference site measured with cups."""
    top, ref = {}, {}
    for r in csv.DictReader(open(folder / FILES[1], encoding="utf-8")):
        if r["Name"] in ("HT", "RS") and r["Sensor"].strip() in ("AES cups", "AES cup"):
            (top if r["Name"] == "HT" else ref)[float(r["H(m)"])] = float(r["S(m/s)"])
    return [{"height_m": h, "measured": top[h] / ref[h] - 1.0} for h in sorted(top) if h in ref and h >= 5]


def score(rows: list, key: str) -> dict:
    out = {}
    for name, sel in (("windward and crest", [r for r in rows if r["point"] not in BEHIND]), ("behind the crest", [r for r in rows if r["point"] in BEHIND])):
        d = np.array([r[key] - r["measured"] for r in sel if r.get(key) is not None])
        out[name] = (len(d), float(np.sqrt((d ** 2).mean())), float(d.mean()))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=Path("askervein_data"))
    ap.add_argument("--out", type=Path, default=Path("askervein_out"))
    ap.add_argument("--cfd", type=float, nargs="*", default=[], help="cell sizes in metres")
    ap.add_argument("--windninja", action="store_true")
    a = ap.parse_args(argv)
    data(a.data)
    a.out.mkdir(parents=True, exist_ok=True)
    g, rows = terrain(a.data), measured(a.data)
    at = lambda grid, v, x, y: float(RegularGridInterpolator((grid.y, grid.x), v)([[y, x]])[0])      # noqa: E731
    ref = (REFERENCE[0] - TOP[0], REFERENCE[1] - TOP[1])
    keys = ["linear"]
    s = 1.0 + linear.speedup(g.elev, g.res, WIND, Z, Z0).speedup
    for r in rows:
        r["linear"] = at(g, s, r["x"], r["y"]) / at(g, s, *ref) - 1.0
    prof = top_profile(a.data)
    for q in prof:
        v = 1.0 + linear.speedup(g.elev, g.res, WIND, q["height_m"], Z0).speedup
        q["linear"] = at(g, v, 0.0, 0.0) / at(g, v, *ref) - 1.0
    if a.windninja:
        from bohemian_wind.flow import fields, windninja  # noqa: PLC0415
        w = windninja._flow(fields.FlowContext(grid=g.crop(4000.0), centres=[WIND], height_m=Z, z0_m=Z0, settings={"mesh_m": 40.0}))
        keys.append("windninja")
        for r in rows:
            r["windninja"] = at(w.grid, w.ratio[0], r["x"], r["y"]) / at(w.grid, w.ratio[0], *ref) - 1.0
    for cell in a.cfd:
        k, here = f"cfd_{cell:g}m", a.out / f"cfd_{cell:g}m"
        if not (here / "cfd.npz").is_file():
            st = cfd.Settings(cell_m=cell, buffer_m=2500.0, z0_m=Z0, iterations=1200, workers=1, first_layer_m=3.0, layers=32, top_above_m=1500.0)
            cfd.run(g, [WIND], here, 1000.0, st, heights=(5, 8, 10, 15, 24, 34, 50, 80, 120))
        sp, hs, _, _ = cfd.load(here)
        core = g.crop(1000.0)
        free = cfd._u_star(Z0) / cfd.KAPPA * math.log((Z + Z0) / Z0)           # the wind that enters, over flat ground: the reference site's
        v = sp[0, list(hs).index(Z)] / free - 1.0
        keys.append(k)
        for r in rows:
            r[k] = at(core, v, r["x"], r["y"]) if max(abs(r["x"]), abs(r["y"])) <= 1000.0 else None
        for q in prof:
            u0 = cfd._u_star(Z0) / cfd.KAPPA * math.log((q["height_m"] + Z0) / Z0)
            q[k] = at(core, sp[0, list(hs).index(q["height_m"])] / u0 - 1.0, 0.0, 0.0) if q["height_m"] in list(hs) else None
    with open(a.out / "askervein.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["point", "x_m", "y_m", "behind_crest", "measured", *keys])
        w.writerows([[r["point"], r["x"], r["y"], "yes" if r["point"] in BEHIND else "no", r["measured"], *["" if r[k] is None else round(r[k], 4) for k in keys]] for r in rows])
    with open(a.out / "askervein_hill_top.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        cols = ["height_m", "measured", *[k for k in keys if k in prof[0]]]
        w.writerow(cols)
        w.writerows([["" if q.get(c) is None else round(q[c], 4) for c in cols] for q in prof])
    print("Over the hill top, against the reference site at the same height:")
    for q in prof:
        print(f"  {q['height_m']:>4.0f} m: measured {q['measured']:.2f}" + "".join(f", {k} {q[k]:.2f}" for k in keys if q.get(k) is not None))
    print(f"{'':14s}{'windward and crest':>36s}{'behind the crest':>36s}   hill top (measured {next(r['measured'] for r in rows if r['point'] == 'HT'):.2f})")
    for k in keys:
        q = score(rows, k)
        top = next(r[k] for r in rows if r["point"] == "HT")
        print(f"{k:14s}" + "".join(f"{f'rms {v[1]:.3f}, bias {v[2]:+.3f}, {v[0]} points':>30s}" for v in q.values()) + f"   {top:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
