"""How much does one turbulence for the year hide in the wake loss? A calculation on the public masts, not a test of the model.

    python tools/public_mast_tests/wake_turbulence.py FOLDER [--out FOLDER]

FOLDER holds the World Bank's mast files as they come from ENERGYDATA.info (see extrapolation.py). For each mast the wake loss of one
reference farm (20 generic turbines of 4.5 MW, 163 m rotor and 120 m hub; 4 rows 7 rotor diameters apart, 4 diameters within
the row, turned across the mast's main energy direction) is worked out twice with the default wake model:
- with the mean turbulence of the records from 3 m/s, as the program takes it
- with the turbulence of each record
Everything else is the same: records, power curve, layout. The speed goes from the top cup to 120 m with an exponent of 0.14,
and the turbulence of the top cup is used as it is. Masts need 20,000 records with speed, scatter and direction.

[COMPLIANCE] Developer calculation on public data (World Bank / ESMAP, CC BY 4.0). Not an accredited or bankable assessment, and
not for financing decisions.
"""
import argparse
import csv
import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1])]
warnings.filterwarnings("ignore")
from bohemian_wind import analysis  # noqa: E402
from bohemian_wind import mastdata  # noqa: E402
from bohemian_wind.energy import wake_study as ws  # noqa: E402
from bohemian_wind.energy import wakes  # noqa: E402
from bohemian_wind.energy.turbine import Turbine, generic_model  # noqa: E402

RATED_KW, ROTOR_M, HUB_M, DENSITY, EXPONENT, LEAST_RECORDS = 4500.0, 163.0, 120.0, 1.1, 0.14, 20000


def farm() -> tuple:
    """The farm's power by turbulence, direction and speed, and without wakes, in MW."""
    from py_wake.site import UniformSite  # noqa: PLC0415
    gx, gy = np.meshgrid(np.arange(5) * 4 * ROTOR_M, np.arange(4) * 7 * ROTOR_M)
    x, y = gx.ravel() - gx.mean(), gy.ravel() - gy.mean()
    wt = generic_model(Turbine("reference", RATED_KW, ROTOR_M, HUB_M), DENSITY, 0.10)       # one power curve: only the wake differs
    return ws.power_by_turbulence(lambda ti: wakes.wake_model("niayifar", UniformSite(p_wd=[1.0], ti=ti), wt), x, y, np.zeros(len(x), int), len(x), wt.power)


def one(path: Path, tab: np.ndarray, free: np.ndarray) -> dict | None:
    with tempfile.TemporaryDirectory() as tmp:
        m = mastdata.open_mast(path, tmp, log=lambda s: None, other_heights=False)
        c = sorted(m.cups(), key=lambda s: (-s.height, -int(m.qc["valid"][s.label].sum())))[0]
        wd = analysis.direction_series(m.ds.data, m.qc["valid"], c.height, m.vanes())
        j = pd.concat([m.series(c), m.series(c, "SD"), wd], axis=1, keys=["u", "s", "d"]).astype(float).dropna()
    j = j[(j.u > 0.5) & (j.s > 0)]
    if len(j) < LEAST_RECORDS:
        return None
    ti, u = (j.s / j.u).clip(upper=1.0), j.u * (HUB_M / c.height) ** EXPONENT
    year, a = float(ti[j.u >= 3].mean()), np.radians(j.d)
    main = np.degrees(np.arctan2((j.u ** 3 * np.sin(a)).sum(), (j.u ** 3 * np.cos(a)).sum()))
    r = ws.over_the_records(tab, free, u, (j.d - main) % 360.0, ti, j.index.hour, year)
    by_hour = ti[(j.u >= 5) & (j.u <= 11)].groupby(lambda s: s.hour).median()
    return {"height_m": c.height, "records": len(j), "turbulence_year_pct": round(100 * year, 1), "calmest_hour_pct": round(100 * by_hour.min(), 1),
            "roughest_hour_pct": round(100 * by_hour.max(), 1), "wake_loss_one_pct": round(r["one_pct"], 2), "wake_loss_own_pct": round(r["own_pct"], 2)}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--out", type=Path, default=HERE)
    a = ap.parse_args(argv)
    tab, free = farm()
    rows = []
    for r in csv.DictReader(open(HERE / "extrapolation.csv", encoding="utf-8")):
        found = next(a.folder.rglob(r["file"]), None)
        got = one(found, tab, free) if found else None
        if got:
            rows.append({"country": r["country"], "mast": r["mast"], **got})
            print(r["mast"], got["wake_loss_one_pct"], got["wake_loss_own_pct"], flush=True)
    d = pd.DataFrame(rows)
    d.to_csv(a.out / "wake_turbulence.csv", index=False)
    more = d.wake_loss_own_pct - d.wake_loss_one_pct
    print(f"{len(d)} masts: {more.mean():.2f} points more with each record's own turbulence ({more.min():.2f} to {more.max():.2f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
