"""How well the default wind map carries the wind sideways: one public mast predicts another 5 to 15 km away.

    python tools/public_mast_tests/wind_map_pairs.py FOLDER [--out pairs_out]

FOLDER holds the World Bank's files of the ten masts in pairs.csv, as they come from ENERGYDATA.info, in any sub-folders
(each "..._qc.csv" with the "..._header.csv" published beside it). The terrain (SRTM) is downloaded for each mast.
pairs.csv holds the figures published with the program, one row a direction.

The method, fixed before any result was seen (21 December 2026):
- both masts are cut to the months they share, at least six;
- the program's own steps 1 and 3 run on one mast, unchanged, and its wind map is read at the other, at 80 m;
- set against what the other mast measured, and beside the simplest guess: the first mast's own mean, carried unchanged;
- pass: a lower mean absolute error than that guess, over all pairs.

[COMPLIANCE] Developer screening test on public data (World Bank / ESMAP, CC BY 4.0; SRTM, USGS). Not an accredited or
bankable assessment, and not for financing decisions.
"""
import argparse
import csv
import math
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import numpy as np  # noqa: E402
from scipy.interpolate import RegularGridInterpolator  # noqa: E402

from bohemian_wind.loggers import esmap  # noqa: E402
from bohemian_wind.loggers import toa5_mast as tm  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

HEIGHT = 80.0
WINDOW = {"from": None, "to": None}
_read = esmap.read_esmap


def _windowed(path, channels=None):
    """The program's reader, with both masts cut to the time they share: the one thing changed here."""
    info, df = _read(path, channels)
    return info, df if WINDOW["from"] is None else df.loc[WINDOW["from"]:WINDOW["to"]]


tm.TEXT_READERS = tuple((sniff, _windowed if read is _read else read) for sniff, read in tm.TEXT_READERS)


def quiet(_):
    return None


def project(folder: Path, data: Path, pos, half_km: float) -> Project:
    p = Project.create(folder, folder.name, *pos)
    p.s["data"]["folder"] = str(data)
    p.s["map"].update(height_m=HEIGHT, half_km=half_km)
    p.save()
    p.run("data", log=quiet)
    return p


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("--out", type=Path, default=Path("pairs_out"))
    a = a.parse_args(argv)
    known = list(csv.DictReader(open(HERE / "pairs.csv", encoding="utf-8")))
    shutil.rmtree(a.out / "projects", ignore_errors=True)
    rows = []
    for i, r in enumerate(known):
        src, dst = r["from_mast"], r["to_mast"]
        files = {}
        for m in (src, dst):
            qc = sorted(a.folder.rglob(f"wind-measurements_*_{m}_wb-esmap_qc.csv"))
            if qc and (head := esmap.header_sheet(qc[0])):
                own = a.out / "data" / m                        # one mast to a folder, as the program reads them
                own.mkdir(parents=True, exist_ok=True)
                for f in (qc[0], head):
                    if not (own / f.name).is_file():
                        shutil.copy2(f, own / f.name)
                h = esmap.read_header(own / head.name)
                files[m] = (own, (float(h["lat"]), float(h["lon"]), h.get("elevation_m")))
        if len(files) < 2:
            print(f"{src} to {dst}: files not in the folder, skipped")
            continue
        WINDOW.update({"from": r["window_start"], "to": r["window_end"]})
        half = max(8.0, math.ceil(float(r["distance_km"]) + 4.0))
        P = project(a.out / "projects" / f"{i}-from-{src}", *files[src], half)
        P.run("map", log=quiet)
        wf = P.wind_field(HEIGHT, log=quiet)
        lat, lon, _ = files[dst][1]
        x, y = wf.grid.to_xy(np.array([lat]), np.array([lon]))
        said = float(RegularGridInterpolator((wf.grid.y, wf.grid.x), wf.mean_ws)([[y[0], x[0]]])[0])
        guess = float(P.speed_scale(P.climate())["mean_ws"])
        O = project(a.out / "projects" / f"{i}-at-{dst}", *files[dst], half)
        seen = float(O.speed_scale(O.climate())["mean_ws"])
        rows.append({**{k: r[k] for k in ("country", "from_mast", "to_mast", "distance_km", "calendar_months", "complex_terrain")},
                     "measured_ms": round(seen, 4), "predicted_ms": round(said, 4), "no_model_ms": round(guess, 4),
                     "error_pct": round(100 * (said / seen - 1), 3), "no_model_error_pct": round(100 * (guess / seen - 1), 3),
                     "published_error_pct": r["error_pct"]})
        print(f"{src} to {dst}: {rows[-1]['error_pct']:+.2f} % (published {float(r['error_pct']):+.2f} %), with no model {rows[-1]['no_model_error_pct']:+.2f} %", flush=True)
    WINDOW.update({"from": None, "to": None})
    if not rows:
        print("Nothing was run.")
        return 1
    with open(a.out / "pairs_out.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(rows)} of {len(known)} directions: mean absolute error {np.mean([abs(r['error_pct']) for r in rows]):.2f} %, "
          f"with no model {np.mean([abs(r['no_model_error_pct']) for r in rows]):.2f} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
