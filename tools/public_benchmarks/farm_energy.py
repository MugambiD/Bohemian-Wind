"""The whole chain on an operating farm: from the wind of the turbines in free wind to every turbine's energy over a year.

    python tools/public_benchmarks/farm_energy.py penmanshiel STATIC.csv SCADA.zip [SCADA2.zip ...]
    python tools/public_benchmarks/farm_energy.py towie METADATA.csv 2018.zip

Written down before any result (23 December 2026). Do the wind map and the wake model together give every turbine's energy
better than neither, and how far is the farm's total off?
- Records in which every turbine produces, at least two turbines other than the one scored stand in free wind (no other within
  25 rotor diameters upwind, 20 degrees to either side), and the one scored runs normally (its power within 15 % of the farm's
  curve at its own nacelle speed, or within 3 % of rated power of it).
- Inflow: the nacelle speed of each free turbine over its ratio in the wind map; the median. Never anything of the turbine scored.
- Prediction: that inflow times the turbine's ratio, through the wake model, through the farm's own median power curve.
- Four ways: neither model, the wind map alone, the wakes alone, both. Beside them both with the roughness map.
- Marks: with both, the farm within 5 % and the mean absolute error of the turbines at least 30 % smaller than with neither.
  Penmanshiel set the test up. Hill of Towie was held out.
The power curve is the farm's own, so this tests wind and wakes, not a power curve.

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
import wakes  # noqa: E402
from wakes import wrap  # noqa: E402

WAYS = {"neither": ("unchanged", False), "wind map": ("linear", False), "wakes": ("unchanged", True), "both": ("linear", True), "both, roughness map": ("roughness", True)}
LEAST_FREE = 2


def with_wakes(t: pd.DataFrame, curve: tuple, ratio: np.ndarray, centres, ti: float) -> tuple:
    """(speeds, directions, [turbine, direction, speed] power over rated) for one inflow over the farm, each turbine's wind
    changed by its ratio in the wind map, with the program's default wakes."""
    from bohemian_wind.energy import wakes as ew  # noqa: PLC0415
    from bohemian_wind.energy.turbine import Turbine, generic_model  # noqa: PLC0415
    from py_wake.wind_turbines import WindTurbine, WindTurbines  # noqa: PLC0415
    from py_wake.wind_turbines.power_ct_functions import PowerCtTabular  # noqa: PLC0415
    ws, wd, u = np.arange(3.0, 25.01, 0.5), np.arange(0.0, 360.0, 2.0), np.arange(3.0, 30.01, 0.5)
    kinds, which = [], []
    for i in range(len(t)):
        key = (t.rated_kw[i], t.rotor_m[i], t.hub_m[i])
        if key not in kinds:
            kinds.append(key)
        which.append(kinds.index(key))
    made = []
    for rated, rotor, hub in kinds:
        g = generic_model(Turbine("generic", rated, rotor, hub), 1.225, ti)
        made.append(WindTurbine(f"{hub:g}", rotor, hub, PowerCtTabular(u, np.interp(u, curve[0], curve[1], left=0.0) * 1000.0, "kW", np.asarray(g.ct(np.minimum(u, 25.0)), float))))
    n = len(centres)
    fine = np.array([ff.at(ratio, centres, a) for a in np.arange(0.0, 360.0, 10.0)]).T                    # 36 steps: the ratio changes evenly between the sectors
    site = ew.site_for(fine, np.arange(0.0, 360.0, 10.0), np.full(36, 1 / 36), np.full(36, 8.0), np.full(36, 2.0), ti)
    del n
    r = ew.wake_model("niayifar", site, WindTurbines.from_WindTurbine_lst(made) if len(made) > 1 else made[0])(t.x.to_numpy(), t.y.to_numpy(), type=which, wd=wd, ws=ws)
    return ws, wd, np.asarray(r.Power) / 1e6


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("farm", choices=("penmanshiel", "kelmarsh", "towie"))
    ap.add_argument("static", type=Path)
    ap.add_argument("scada", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, default=Path("farm_energy_out"))
    ap.add_argument("--cache", type=Path)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    t, data = ff.load(a.farm, a.static, a.scada, a.out, a.cache or a.out / "cache")
    data, curve, _ = wakes.prepare(t, data)
    curve = (np.asarray(curve[0]), np.maximum.accumulate(np.minimum(np.asarray(curve[1]), 1.0)))
    ps = sorted(wakes.pairs(t), key=lambda p: p["spacing_d"])
    turn = wakes.turn_of_farm(ps[0], t, data, curve)
    names = list(t.name)
    ws, kw, wd = (pd.DataFrame({n: data[n][c] for n in names}) for c in ("ws", "kw", "wd"))
    s, c = np.sin(np.radians(wd)), np.cos(np.radians(wd))
    direction = (np.degrees(np.arctan2(s.median(axis=1), c.median(axis=1))) + turn) % 360.0
    share = kw / t.rated_kw.to_numpy()
    on = (share > 0.01).all(axis=1) & ws.notna().all(axis=1) & direction.notna()
    ws, share, direction = ws[on], share[on], direction[on]
    want = pd.DataFrame(np.interp(ws, *curve), index=ws.index, columns=names)
    normal = ((share - want).abs() <= np.maximum(wakes.CURTAILED * want, 0.03)).to_numpy()
    step = (np.round(direction.to_numpy() / 5.0).astype(int) % 72)
    free = np.array([[ff.free_in(t, i, 5.0 * k) for i in range(len(t))] for k in range(72)])[step]
    sd = pd.concat([(data[n]["sd"] / data[n]["ws"]).rename(n) for n in names if "sd" in data[n]], axis=1) if any("sd" in data[n] for n in names) else None
    ti = float(np.nanmedian(sd.to_numpy())) if sd is not None and sd.notna().to_numpy().sum() > 1000 else 0.10
    print(f"{len(ws):,} records with every turbine producing; turbulence {100 * ti:.0f} %; the farm turned by {turn:+.1f} deg.")
    centres = np.arange(12) * 30.0
    from bohemian_wind.toolbox import common  # noqa: PLC0415
    ratio = ff.modelled(t, ["linear", "roughness"], centres, {"tiles_dir": str(common.tiles_home()), "fetch_tiles": True, "log": print})
    d, u, p = direction.to_numpy(), ws.to_numpy(), share.to_numpy()
    out = {n: {"records": 0, "measured": 0.0} for n in names}
    for way, (flow, wake) in WAYS.items():
        r = np.array([wakes.look(np.repeat(ratio[flow][:, i][:, None], 2, axis=1), np.array([0.0, 1.0]), centres, np.zeros(len(d)), d) for i in range(len(t))]).T
        tab = with_wakes(t, curve, ratio[flow], centres, ti) if wake else None
        for i, n in enumerate(names):
            others = free.copy()
            others[:, i] = False
            ok = normal[:, i] & (others.sum(1) >= LEAST_FREE)
            q = np.where(others, u / r, np.nan)[ok]
            inflow = np.nanmedian(q, axis=1)
            said = wakes.look(tab[2][i], tab[0], tab[1], inflow, d[ok]) if wake else np.interp(inflow * r[ok, i], *curve, left=0.0)
            out[n].update(records=int(ok.sum()), measured=float(p[ok, i].sum()) * t.rated_kw[i] / 6000.0)
            out[n][way] = float(said.sum()) * t.rated_kw[i] / 6000.0
    e = pd.DataFrame(out).T
    e.index.name = "turbine"
    e.round(2).to_csv(a.out / f"energy_{a.farm}.csv")
    print(summary(e).round(2).to_string())
    return 0


def summary(e: pd.DataFrame) -> pd.DataFrame:
    """Farm total and turbine by turbine, per cent, for each way."""
    rows = {}
    for w in [w for w in WAYS if w in e]:
        err = 100.0 * (e[w] / e["measured"] - 1.0)
        rows[w] = {"farm_total_pct": 100.0 * (e[w].sum() / e["measured"].sum() - 1.0), "turbine_mae_pct": err.abs().mean(), "largest_pct": err.loc[err.abs().idxmax()]}
    return pd.DataFrame(rows).T


if __name__ == "__main__":
    raise SystemExit(main())
