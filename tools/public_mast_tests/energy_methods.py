"""How far a fitted Weibull is from the records themselves, in yearly energy: every public mast, every way.

    python tools/public_mast_tests/energy_methods.py FOLDER [--out energy_methods_out.csv] [--keep RECORDS]

FOLDER holds the World Bank's mast files as they come from ENERGYDATA.info ("wind-measurements_<country>_<mast>_
wb-esmap_qc.csv", each with the header sheet published beside it), in any sub-folders. The published figures stand in
docs/validation/energy-methods.md, one row a mast. extrapolation.csv names the files, with the SHA-256 of each; a file that
differs is run and marked. --keep puts the checked records of each mast in a folder, so that a second run is quick.

The method, fixed before any result was seen (23 December 2026):
- the program's own reading and checks give the 10-minute wind speeds at the top height, the directions and the air
  densities; no wind is carried to another height;
- one generic turbine (4.2 MW, 150 m rotor, the mast's mean air density, turbulence 0.10), no wakes, no losses;
- the yearly energy record by record, each calendar month weighing its days, is the yardstick; every other way
  (bohemian_wind/energy/methods.py) is set against it on the same records;
- twice: on the wind as measured, and with every wind speed multiplied so that the mean is 7.5 m/s, a wind a project
  would be built on;
- the program's way is called adequate for screening when its mean absolute difference is at most 2 % and no mast is off
  by more than 5 %, at 7.5 m/s. Masts without twelve calendar months are shown and not counted.

[COMPLIANCE] Developer screening test on public data (World Bank / ESMAP, CC BY 4.0). It compares ways to calculate; it
says nothing of the energy of any site. Not accredited or bankable, and not for financing decisions.
"""
import argparse
import csv
import hashlib
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import extrapolation as ex  # noqa: E402  (the reading and the checks, as in the test of the shear)
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from bohemian_wind.energy import methods  # noqa: E402
from bohemian_wind.energy.turbine import air_density  # noqa: E402
from bohemian_wind.loggers import esmap  # noqa: E402

RATED_KW, ROTOR_M, TI, MEAN_WS = 4200.0, 150.0, 0.10, 7.5
PCT = [k for k, _ in methods.WAYS if k != "records"]


def records(path, keep: Path | None = None) -> dict:
    """Wind speed, direction and air density at the mast's top height, after the program's checks."""
    kept = keep / (path.name.replace("wind-measurements_", "").replace("_wb-esmap_qc.csv", "") + ".npz") if keep else None
    if kept and kept.is_file():
        z = np.load(kept)
        t = pd.DatetimeIndex(z["time"].astype("datetime64[s]"))
        return {"ws": pd.Series(z["ws"], t), "wd": pd.Series(z["wd"], t), "rho": pd.Series(z["rho"], t), "top": float(z["top"])}
    got, analyse = {}, ex.analyse

    def and_keep(*a, **k):
        got["an"] = analyse(*a, **k)
        return got["an"]
    ex.analyse = and_keep
    try:
        hs, _ = ex.heights(path)
    finally:
        ex.analyse = analyse
    top = max(hs)
    ws = hs[top]["ws"]
    none = pd.Series(np.nan, ws.index)
    wd, rho = hs[top].get("wd"), (got["an"].get("density") or {}).get("rho")
    out = {"ws": ws, "wd": none if wd is None else wd.reindex(ws.index), "rho": none if rho is None else rho.reindex(ws.index), "top": float(top)}
    if kept:
        keep.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(kept, time=ws.index.values.astype("datetime64[s]").astype("int64"), **{k: np.asarray(out[k], dtype=float) for k in ("ws", "wd", "rho")}, top=top)
    return out


def one(path, keep=None) -> dict:
    r = records(path, keep)
    rho = r["rho"] if r["rho"].notna().any() else None
    if rho is not None:
        mean_rho = float(rho.mean())
    else:
        sheet = esmap.header_sheet(path)
        mean_rho = air_density((esmap.read_header(sheet) if sheet else {}).get("elevation_m"), r["top"])[0]
    curve = methods.generic_curve(RATED_KW, ROTOR_M, r["top"], mean_rho, TI)
    a = methods.compare(r["ws"], r["wd"], curve, rho)
    b = methods.compare(r["ws"] * MEAN_WS / a["wind"]["mean_ws"], r["wd"], curve, rho)
    w = a["wind"]
    num = lambda v, d=3: "" if v is None else round(v, d)  # noqa: E731
    row = {"height_m": r["top"], "records": w["records"], "calendar_months": a["calendar_months"], "mean_ms": num(w["mean_ws"]), "calms_pct": num(w["calm_pct"], 1), "weibull_k": num(w["k"]),
           "two_peaks": "yes" if w["two_peaks"] else "no", "largest_misfit_pct": num(w["largest_misfit_pct"], 2), "density_wind_r": num(w["density_wind_r"], 2), "density_kg_m3": num(mean_rho)}
    for tag, x in (("", a), ("_at_7_5", b)):
        row[f"capacity_factor{tag}"] = num(x["capacity_factor"], 4)
        row.update({f"{k}_pct{tag}": num(x["pct"].get(k)) for k in PCT})
        row[f"of_which_fit_pct{tag}"], row[f"of_which_seasons_pct{tag}"] = num(x["parts"]["fit"]), num(x["parts"]["seasons"])
    return row


def published() -> dict:
    """The figures of the program's way on the page, by mast: {(country, mast): row}."""
    page = (HERE.parents[1] / "docs" / "validation" / "energy-methods.md").read_text(encoding="utf-8")
    cells = [[c.strip() for c in line.strip("|").split("|")] for line in page.splitlines() if line.startswith("| ")]
    keys = ("country", "mast", "calendar_months", "mean_ms", "calms_pct", "weibull_k", "sectors_pct", "sectors_pct_at_7_5", "of_which_fit_pct_at_7_5", "of_which_seasons_pct_at_7_5")
    return {(c[0], c[1]): dict(zip(keys, c)) for c in cells if len(c) == len(keys) and c[2].isdigit()}


def summary(rows: list) -> list:
    """Mean, mean absolute and largest difference of every way over the masts with twelve calendar months."""
    full = [r for r in rows if int(r["calendar_months"]) == 12]
    out = []
    for tag in ("", "_at_7_5"):
        for k in PCT:
            v = np.array([float(r[f"{k}_pct{tag}"]) for r in full if r.get(f"{k}_pct{tag}") not in ("", None)])
            if len(v):
                out.append({"way": k, "wind": "as measured" if not tag else "mean 7.5 m/s", "masts": len(v), "mean": v.mean(), "mean_abs": np.abs(v).mean(), "largest": v[np.abs(v).argmax()],
                            "over_2": int((np.abs(v) > 2).sum()), "over_5": int((np.abs(v) > 5).sum())})
    return out


def main(argv=None) -> int:
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("--out", type=Path, default=Path("energy_methods_out.csv"))
    a.add_argument("--keep", type=Path)
    a = a.parse_args(argv)
    known = {r["file"]: r for r in csv.DictReader(open(HERE / "extrapolation.csv", encoding="utf-8"))}
    said = published()
    found = {p.name: p for p in sorted(a.folder.rglob("*_qc.csv"))}
    rows = []
    for name, was in known.items():
        if name not in found:
            print(f"{name}: not in the folder, skipped")
            continue
        sha = hashlib.sha256(found[name].read_bytes()).hexdigest()
        try:
            r = one(found[name], a.keep)
        except (Exception, SystemExit) as e:  # noqa: BLE001  (a file that cannot be run is said, and never counted)
            print(f"{name}: not run ({type(e).__name__}: {e})")
            continue
        rows.append({"country": was["country"], "mast": was["mast"], "file": name, "sha256": sha, **r})
        old = said.get((was["country"], was["mast"]))
        print(f"{was['country']}, {was['mast']}: {r['sectors_pct']:+.2f} % as measured, {r['sectors_pct_at_7_5']:+.2f} % at 7.5 m/s"
              + (f" (published {float(old['sectors_pct']):+.2f}, {float(old['sectors_pct_at_7_5']):+.2f})" if old else "") + ("" if sha == was["sha256"] else "  [another file]"), flush=True)
    if not rows:
        print("Nothing was run.")
        return 1
    with open(a.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    for s in summary(rows):
        print(f"{s['wind']:<14}{s['way']:<20}{s['masts']} masts: mean {s['mean']:+.2f} %, mean absolute {s['mean_abs']:.2f} %, largest {s['largest']:+.2f} %, over 2 %: {s['over_2']}, over 5 %: {s['over_5']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
