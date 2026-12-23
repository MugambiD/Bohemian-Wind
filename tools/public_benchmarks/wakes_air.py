"""Wakes in calm and in turbulent air, against operating wind farms (BW-16 and BW-17).

    python tools/public_benchmarks/wakes_air.py KEY STATIC.csv SCADA.zip [SCADA2.zip ...] --farm kelmarsh|penmanshiel|towie [--out wakes_air_out]

Same farms, pairs, sectors and speed bins as wakes.py. The turbulence is what the upstream turbine itself recorded: the
standard deviation of its wind speed over the speed. Both questions and their marks were written down on 23 December 2026
before any run; Kelmarsh 2018 set the script up, and Kelmarsh 2019, Penmanshiel 2018 and Hill of Towie 2018 were judged once.

BW-16. In every sector and bin the records are split at the median turbulence. D is the power ratio in the turbulent half
less the one in the calm half: what the ground and the machines do is in both, and falls out.
  Mark 1: D is above zero in 80 % of the sectors or more. Mark 2: the default model at the turbulence of each half has an
  error of D at least 20 % below that of the same model at one turbulence.
BW-17. All records together: the power ratio with one turbulence, the mean from 3 m/s as the program takes it, and with each
record's own turbulence.
  Mark 1: the mean absolute error is at least 5 % lower with the records' own. Mark 2: the absolute mean error is smaller in
  two of the three farms or more.

[COMPLIANCE] A developer test on public data. It validates no model for another farm.
"""
import argparse
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import flow_on_farms as ff  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import wakes as w  # noqa: E402

MODEL = "niayifar"
GRID = np.array([.03, .05, .07, .09, .11, .13, .16, .20, .25, .32])       # turbulence of the tables; linear between


def halves(pairs, t, data, curve, turn) -> list:
    out = []
    for p in pairs:
        j = w.selected(p, t, data, curve, turn)
        j = j[j["sd"].notna()].assign(ti=lambda q: q.sd / q.ws)
        for lo in w.BINS[:-1]:
            q = j[(j.ws >= lo) & (j.ws < lo + 1)]
            if len(q) < 2 * w.MIN_RECORDS:
                continue
            m = q.ti.median()
            calm, rough = q[q.ti <= m], q[q.ti > m]
            if min(len(calm), len(rough)) >= w.MIN_RECORDS:
                out.append((p, lo, calm, rough))
    return out


def whole(pairs, t, data, curve, turn) -> list:
    out = []
    for p in pairs:
        j = w.selected(p, t, data, curve, turn)
        j = j[j["sd"].notna() & (j.ws >= 3)].assign(ti=lambda q: (q.sd / q.ws).clip(upper=1))
        n = j.groupby(np.floor(j.ws)).ws.transform("size")
        k = j[(j.ws >= min(w.BINS[:-1])) & (j.ws < max(w.BINS)) & (n >= 2 * w.MIN_RECORDS)]
        if len(k):
            out.append((p, j, k))
    return out


def measured(p, q, t) -> float:
    return float((q.kw_down / t.rated_kw[p["down"]]).mean() / (q.kw / t.rated_kw[p["up"]]).mean())


def power(table, i, q) -> np.ndarray:
    ws, wd, tab = table
    return np.asarray(w.look(tab[MODEL][i], ws, wd, q.ws, q.dir), dtype=float)


def own(tables, i, q) -> np.ndarray:
    z = np.stack([power(m, i, q) for m in tables])
    v = np.clip(q.ti.to_numpy(), GRID[0], GRID[-1])
    a = np.clip(np.searchsorted(GRID, v) - 1, 0, len(GRID) - 2)
    g, r = (v - GRID[a]) / (GRID[a + 1] - GRID[a]), np.arange(len(v))
    return z[a, r] * (1 - g) + z[a + 1, r] * g


def run(name: str, static: Path, zips: list, out: Path, cache: Path) -> pd.DataFrame:
    t, data = ff.load(name, static, zips, out, cache)
    data, curve, _ = w.prepare(t, data)
    pairs = sorted(w.pairs(t), key=lambda p: p["spacing_d"])
    turn, pairs = w.turn_of_farm(pairs[0], t, data, curve), pairs[1:]     # the closest pair turned the farm: not scored

    split = halves(pairs, t, data, curve, turn)
    calm, rough = (np.concatenate([h[k].ti for h in split]) for k in (2, 3))
    level = {"calm": float(np.median(calm)), "rough": float(np.median(rough)), "one": float(np.median(np.r_[calm, rough]))}
    T = {k: w.tables(t, curve, v, [MODEL]) for k, v in level.items()}

    def ratio(p, q, k):
        return power(T[k], p["down"], q).mean() / power(T[k], p["up"], q).mean()

    d = pd.DataFrame([{"up": t.name[p["up"]], "down": t.name[p["down"]], "spacing_d": p["spacing_d"],
                       "d_measured": measured(p, h, t) - measured(p, c, t), "d_model": ratio(p, h, "rough") - ratio(p, c, "calm"),
                       "d_one_turbulence": ratio(p, h, "one") - ratio(p, c, "one")} for p, _, c, h in split])
    d = d.groupby(["up", "down"], as_index=False).mean()

    every = whole(pairs, t, data, curve, turn)
    year = float(np.concatenate([j.ti for _, j, _ in every]).mean())
    grid, single = [w.tables(t, curve, float(v), [MODEL]) for v in GRID], w.tables(t, curve, year, [MODEL])
    r = pd.DataFrame([{"up": t.name[p["up"]], "down": t.name[p["down"]], "records": len(k), "ratio_measured": measured(p, k, t),
                       "ratio_one_turbulence": power(single, p["down"], k).mean() / power(single, p["up"], k).mean(),
                       "ratio_own_turbulence": own(grid, p["down"], k).mean() / own(grid, p["up"], k).mean()} for p, _, k in every])
    print("turbulence, %: " + ", ".join(f"{k} {100 * v:.1f}" for k, v in {**level, "year": year}.items()))
    return d.merge(r, on=["up", "down"], how="outer")


def score(r: pd.DataFrame) -> dict:
    d, m, o = r.d_measured, r.d_model, r.d_one_turbulence
    a, b = r.ratio_one_turbulence - r.ratio_measured, r.ratio_own_turbulence - r.ratio_measured
    return {"sectors": int(d.notna().sum()), "calm_deeper_pct": 100 * float((d.dropna() > 0).mean()), "d_measured": float(d.mean()), "d_model": float(m.mean()),
            "mae_d_model": float((m - d).abs().mean()), "mae_d_one": float((o - d).abs().mean()), "mae_one": float(a.abs().mean()), "mae_own": float(b.abs().mean()),
            "bias_one": float(a.mean()), "bias_own": float(b.mean())}


def main() -> None:
    a = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    a.add_argument("key")
    a.add_argument("static", type=Path)
    a.add_argument("zips", type=Path, nargs="+")
    a.add_argument("--farm", choices=("kelmarsh", "penmanshiel", "towie"), required=True)
    a.add_argument("--out", type=Path, default=Path("wakes_air_out"))
    a.add_argument("--cache", type=Path)
    a = a.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    r = run(a.farm, a.static, a.zips, a.out, a.cache or a.out / "cache")
    r.round(4).to_csv(a.out / f"wakes_air_{a.key}.csv", index=False)
    print("; ".join(f"{k} {v:.4g}" for k, v in score(r).items()))


if __name__ == "__main__":
    main()
