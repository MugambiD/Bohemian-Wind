"""Does a second mast help, and how should several be joined? The turbines of an operating farm play the masts.

    python tools/public_benchmarks/several_masts.py            reads results/flow_*.csv and results/turbine_positions.csv

Written down before any result (23 December 2026): in each 10-degree step of flow_on_farms.py every free turbine foretells the
others with the default linear model, alone or joined with one or two more, all at least 500 m apart and at least 500 m from
the target. Score: root mean square error, every step the same weight. The way of joining was chosen at Penmanshiel (weights
1/d) and judged once at Hill of Towie. Marks there: two masts joined 10 % or more closer than the nearer one alone; no more
than 2 % worse than their plain mean. Result: 7.5 % closer, first mark missed; second met.

[COMPLIANCE] A developer test on public data. It validates no model for another site.
"""
import itertools
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from bohemian_wind.flow import several  # noqa: E402

APART_M = 500.0
FARMS = {"Penmanshiel 2018": "flow_penmanshiel_2018", "Hill of Towie 2018": "flow_hill_of_towie_2018"}
WAYS = {"nearer mast alone": None, "plain mean": lambda d: np.ones_like(d), "weights 1/d": lambda d: 1.0 / d, "weights 1/d2": lambda d: 1.0 / d ** 2}


def load(farm: str) -> pd.DataFrame:
    at = pd.read_csv(HERE / "results" / "turbine_positions.csv")
    at = at[at.farm == farm].set_index("turbine")
    d = pd.read_csv(HERE / "results" / f"{FARMS[farm]}.csv")
    return d.assign(x=d.turbine.map(at.x_m), y=d.turbine.map(at.y_m))


def foretold(d: pd.DataFrame, masts: int) -> pd.DataFrame:
    """Every choice of that many masts and one target, in every step: the error of each way, per cent."""
    rows = []
    for step, q in d.groupby("direction"):
        seen, model, x, y = (q[c].to_numpy() for c in ("measured", "linear", "x", "y"))
        apart = np.hypot(x[:, None] - x, y[:, None] - y)
        for c in itertools.combinations(range(len(q)), masts):
            if any(apart[i, j] < APART_M for i, j in itertools.combinations(c, 2)):
                continue
            c = np.array(c)
            for t in range(len(q)):
                if t in c or apart[c, t].min() < APART_M:
                    continue
                said, dist = seen[c] * model[t] / model[c], apart[c, t]
                row = {"direction": step, "spread": 100.0 * float(np.ptp(said)) / seen[t]}
                for k, w in WAYS.items():
                    v = said[np.argmin(dist)] if w is None else (w(dist) * said).sum() / w(dist).sum()
                    row[k] = 100.0 * float(v / seen[t] - 1.0)
                w = several.weights(x[t], y[t], list(zip(x[c], y[c])))          # what the program does
                assert abs(100.0 * float((w * said).sum() / seen[t] - 1.0) - row["weights 1/d"]) < 1e-9
                rows.append(row)
    return pd.DataFrame(rows)


def score(r: pd.DataFrame) -> dict:
    return {k: float(np.sqrt((r[k] ** 2).groupby(r["direction"]).mean().mean())) for k in WAYS}


def main() -> int:
    for farm in FARMS:
        for n in (1, 2, 3):
            r = foretold(load(farm), n)
            s = score(r)
            print(f"{farm}, {n} mast{'s' if n > 1 else ''} ({len(r)} cases, {r.direction.nunique()} steps):", ", ".join(f"{k} {v:.2f} %" for k, v in s.items()) if n > 1 else f"{s['nearer mast alone']:.2f} %",
                  f"; error against disagreement of the masts: correlation {np.corrcoef(r['weights 1/d'].abs(), r['spread'])[0, 1]:.2f}" if n > 1 else "")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
