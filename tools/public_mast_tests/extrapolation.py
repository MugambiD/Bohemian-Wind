"""How well the measured shear carries the wind upwards: each public mast's top height is withheld and predicted.

    python tools/public_mast_tests/extrapolation.py FOLDER [--out extrapolation_out.csv]

FOLDER holds the World Bank's mast files as they come from ENERGYDATA.info ("wind-measurements_<country>_<mast>_
wb-esmap_qc.csv", each with the "..._header.csv" or "..._header.xlsx" published beside it), in any sub-folders.
extrapolation.csv holds the figures published with the program, one row a mast, with the SHA-256 of the file each came
from. A file that differs is run and marked, never counted.

The method, fixed before any result was seen (21 December 2026):
- every wind speed column at the top height is taken out right after reading, before any check, so that nothing in the
  prediction has seen it;
- the shear exponent is the program's own, from the heights that are left;
- predicted mean = mean at the highest height left x (top / that height) ^ exponent, over the records both have;
- set beside the same with a fixed exponent of 0.14;
- pass: mean absolute error within 2 % of the measured mean, and no worse than the fixed exponent.

[COMPLIANCE] Developer screening test on public data (World Bank / ESMAP, CC BY 4.0). Not an accredited or bankable
assessment, and not for financing decisions.
"""
import argparse
import csv
import hashlib
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import pandas as pd  # noqa: E402

from bohemian_wind.analysis import analyse  # noqa: E402
from bohemian_wind.climate import extrapolation_shear  # noqa: E402
from bohemian_wind.loggers import toa5_mast as tm  # noqa: E402
from bohemian_wind.qc import run_qc  # noqa: E402
from bohemian_wind.sympro import Dataset  # noqa: E402

COLUMN = re.compile(r"^(?P<sid>[A-Za-z]+\d*)_(?P<h>\d+(?:\.\d+)?)m_(?P<stat>Avg|Std|Min|Max)$")
FIXED = 0.14


def heights(path, withhold=None):
    """The program's own way from the file to the wind at each height and the shear (loggers/toa5_mast.py, main)."""
    L = tm.load([str(path)], log=lambda m: None)
    data, infos = L["data"], L["infos"]
    if withhold is not None:
        gone = [c for c in data.columns if (m := COLUMN.match(str(c))) and m["sid"].upper().startswith("V") and abs(float(m["h"]) - withhold) < 0.05]
        data = data.drop(columns=gone)
    pts, _ = tm.build_points(data, infos)
    every = [s for s, _ in pts]
    windows, _ = tm.site_visits(data, L["prog"], L["programs"])
    ds = Dataset(files=L["paths"], data=data, columns={}, site={}, loggers=[], ipacks=[], channel_history=pd.DataFrame(),
                 duplicates_removed=L["removed"], read_errors=L["errors"], source_format=L["format"], source=L["source"],
                 conflict_times=L["conflict_times"], conflict_rows=L["conflict_rows"], conflicts=L["conflicts"], settings={})
    ds.points = {"visits": windows, "excluded": [s.label for s, temp in pts if temp]}
    q = run_qc(ds, every)
    dropped = tm.unreliable(data, every, q, tm.still_spells(data, every, q))
    gone = set(dropped["sensor"]) if len(dropped) else set()
    moved = tm.relabel_verdicts(tm.relocation_check(data, pts, q, skip=gone))
    if len(moved):
        gone |= set(moved.loc[(moved["verdict"] == "label only") & ~moved["short_spell"], "old_point"])
    an = analyse(ds, q, [s for s, temp in pts if not temp and s.label not in gone])
    return an["heights"], an["shear"]


def one(path) -> dict:
    whole, _ = heights(path)
    top = max(whole)
    left, shear = heights(path, withhold=top)
    h = max(left)
    alpha, basis = extrapolation_shear(shear)
    both = left[h]["ws"].notna() & whole[top]["ws"].reindex(left[h]["ws"].index).notna()
    if alpha is None or int(both.sum()) < 1000:
        raise ValueError("no exponent, or fewer than 1,000 records at both heights")
    seen = float(whole[top]["ws"].reindex(left[h]["ws"].index)[both].mean())
    below = float(left[h]["ws"][both].mean())
    said = below * (top / h) ** alpha
    fixed = below * (top / h) ** FIXED
    return {"top_m": top, "from_m": h, "records": int(both.sum()), "exponent": round(alpha, 4), "exponent_from": basis,
            "measured_ms": round(seen, 4), "predicted_ms": round(said, 4), "fixed_exponent_ms": round(fixed, 4),
            "error_pct": round(100 * (said / seen - 1), 3), "fixed_exponent_error_pct": round(100 * (fixed / seen - 1), 3)}


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("--out", type=Path, default=Path("extrapolation_out.csv"))
    a = a.parse_args(argv)
    known = {r["file"]: r for r in csv.DictReader(open(HERE / "extrapolation.csv", encoding="utf-8"))}
    found = {p.name: p for p in sorted(a.folder.rglob("*_qc.csv"))}
    rows = []
    for name, was in known.items():
        if name not in found:
            print(f"{name}: not in the folder, skipped")
            continue
        same = hashlib.sha256(found[name].read_bytes()).hexdigest() == was["sha256"]
        try:
            r = one(found[name])
        except (Exception, SystemExit) as e:  # noqa: BLE001  (a file that cannot be run is said, and never a pass)
            print(f"{name}: not run ({type(e).__name__}: {e})")
            continue
        rows.append({"country": was["country"], "mast": was["mast"], "file": name, "same_file": "yes" if same else "NO", **r,
                     "published_error_pct": was["error_pct"]})
        print(f"{was['country']}, {was['mast']}: {r['error_pct']:+.2f} % (published {float(was['error_pct']):+.2f} %)" + ("" if same else "  [another file: not counted]"), flush=True)
    if not rows:
        print("Nothing was run.")
        return 1
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    e = [abs(r["error_pct"]) for r in rows if r["same_file"] == "yes"]
    b = [abs(r["fixed_exponent_error_pct"]) for r in rows if r["same_file"] == "yes"]
    if e:
        print(f"{len(e)} of {len(known)} masts: mean absolute error {sum(e) / len(e):.2f} %, with a fixed exponent of {FIXED} {sum(b) / len(b):.2f} %; "
              f"{sum(x <= 2 for x in e)} within 2 %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
