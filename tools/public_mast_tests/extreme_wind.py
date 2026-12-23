"""The 50-year wind from one year of a public mast, set against the other year of the same mast.

    python tools/public_mast_tests/extreme_wind.py FOLDER [--out extreme_wind_out.csv]

FOLDER holds the World Bank's mast files, as for extrapolation.py. extreme_wind.csv holds the figures published with the
program, one row a mast.

The method and the pass marks, fixed before any result was seen (23 December 2026):
- the wind at each mast's top height after the program's own checks; at least 0.8 years of valid records in all twelve
  calendar months, else no 50-year wind (the program's own rule);
- masts with 1.9 years or more are cut in the middle, and each half must meet the same rule;
- mark 1: the storm values of the two halves differ by less than 1.645 of their joint standard error at 80 % of the masts;
- mark 2: the first half's storm value is above the second half's highest 10-minute mean at 95 % of the masts.
Both marks were missed by the storm method. The figures of the monthly maxima, which had no mark, are beside them.

[COMPLIANCE] Developer screening test on public data (World Bank / ESMAP, CC BY 4.0). Not an accredited or bankable
assessment, and not for financing decisions.
"""
import argparse
import csv
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parents[1]))

from bohemian_wind.turbines import suitability as su  # noqa: E402

COLUMNS = ("country", "mast", "file", "valid_years", "mean_ms", "highest_ms", "storms_v50", "storms_se", "monthly_v50", "monthly_se", "first_storms", "first_storms_se", "first_monthly", "first_monthly_se",
           "first_highest", "second_storms", "second_storms_se", "second_monthly", "second_monthly_se", "second_highest")


def values(ws, name: str) -> dict:
    """The two values with their errors and the highest record, or nothing where the program gives none."""
    if su.refusal(su.coverage(ws)):
        return {}
    s, m = su.v50_storms(ws), su.v50_maxima(ws, "M")
    out = {f"{name}storms_v50" if not name else f"{name}storms": s["v50"], f"{name}storms_se": s["se"], f"{name}highest_ms" if not name else f"{name}highest": float(ws.max())}
    if m:
        out |= {f"{name}monthly_v50" if not name else f"{name}monthly": m["v50"], f"{name}monthly_se": m["se"]}
    return out


def one(ws) -> dict:
    ws = ws.dropna()
    c = su.coverage(ws)
    r = {"valid_years": c["valid_years"], "mean_ms": float(ws.mean()), "highest_ms": float(ws.max()), **values(ws, "")}
    if "storms_v50" in r and c["span_days"] >= 1.9 * 365.25:
        mid = ws.index[0] + (ws.index[-1] - ws.index[0]) / 2
        a, b = values(ws[:mid], "first_"), values(ws[mid:], "second_")
        if a and b:
            r |= a | b
    return r


def summary(rows: list) -> list:
    """The two marks, in words, from rows of numbers."""
    n = lambda r, k: float(r[k])  # noqa: E731
    both = [r for r in rows if r.get("first_storms") not in (None, "")]
    out = [f"{len(rows)} masts, {sum(r.get('storms_v50') in (None, '') for r in rows)} with less than a year of valid records (no 50-year wind), {len(both)} cut in two"]
    for w in ("storms", "monthly"):
        z = [abs(n(r, f"first_{w}") - n(r, f"second_{w}")) / math.hypot(n(r, f"first_{w}_se"), n(r, f"second_{w}_se")) for r in both]
        out.append(f"{w}: the halves agree at {sum(x < 1.645 for x in z)} of {len(z)}; the first half's value is above the second half's highest at "
                   f"{sum(n(r, f'first_{w}') > n(r, 'second_highest') for r in both)}, the other way round at {sum(n(r, f'second_{w}') > n(r, 'first_highest') for r in both)}")
    return out


def main(argv=None) -> int:
    import extrapolation as ex  # noqa: PLC0415
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("folder", type=Path)
    a.add_argument("--out", type=Path, default=Path("extreme_wind_out.csv"))
    a.add_argument("--only", default="", help="masts whose file name holds this text")
    a = a.parse_args(argv)
    found = {p.name: p for p in sorted(a.folder.rglob("*_qc.csv"))}
    rows = []
    for r in csv.DictReader(open(HERE / "extrapolation.csv", encoding="utf-8")):
        if r["file"] not in found or a.only not in r["file"]:
            continue
        hs, _ = ex.heights(found[r["file"]])
        rows.append({"country": r["country"], "mast": r["mast"], "file": r["file"], **one(hs[max(hs)]["ws"])})
        print(f"{r['country']}, {r['mast']}: " + (f"{rows[-1]['storms_v50']:.1f} m/s" if "storms_v50" in rows[-1] else "no 50-year wind"), flush=True)
    write(rows, a.out)
    print("\n".join(summary(rows)))
    return 0


def write(rows: list, path) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows({k: (f"{v:.3f}" if isinstance(v, float) else v) for k, v in r.items()} for r in rows)


if __name__ == "__main__":
    sys.exit(main())
