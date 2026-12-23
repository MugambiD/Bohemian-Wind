"""Wind flow models between the turbines of an operating wind farm on hilly ground.

    python tools/public_benchmarks/flow_on_farms.py penmanshiel STATIC.csv SCADA.zip [SCADA2.zip ...] [--atlas FOLDER] [--windninja] [--trees]
    python tools/public_benchmarks/flow_on_farms.py towie METADATA.csv 2018.zip
    ... --cfd 240,270,210,170 [--cell 100]      CFD (OpenFOAM) at these directions beside the others; about an hour on two cores

The turbines of a farm are many anemometers at hub height. Where several of them stand in free wind at once, the ratios
between their winds are what the ground does, and a flow model should give them. Records are open, CC BY 4.0: Penmanshiel
and Kelmarsh (Cubico Sustainable Investments; Zenodo 5946808 and 5841834), Hill of Towie (A. Clerc and E. Lingkan; Zenodo 14870023).

Written down before any result (23 December 2026):
- A turbine's wind speed is its power put back through one curve, the farm's own median curve, the same for all, between
  5 and 85 % of rated power, in normal operation. Its shape falls out of the ratios.
- Directions as in wakes.py: every turbine turned to the farm's median, the farm by the wake of its closest pair.
- Steps of 10 degrees. A turbine is free when no other stands within 25 rotor diameters upwind, 20 degrees to either side.
  A step needs three free turbines and 60 records with their mean between 6 and 10 m/s.
- Measured: a free turbine's mean speed over the mean of all free turbines. Model: the same from the model's ratios.
- Score: root mean square of model less measured, every step the same weight, beside the guess that nothing differs.
  Mark: 10 % below that guess at Hill of Towie, which was held out. Second score: every turbine's own mean over its steps
  taken out of both, so that a machine that runs well or badly does not count.

[COMPLIANCE] A developer test on public data. It validates no model for another site.
"""
import argparse
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import wakes  # noqa: E402
from wakes import median_curve, wrap  # noqa: E402

STEP, REACH_D, HALF, LEAST_FREE, LEAST_RECORDS, SPEEDS, SHEAR = 10.0, 25.0, 20.0, 3, 60, (6.0, 10.0), 0.2
LOAD = (0.05, 0.85)
NAMES = {"unchanged": "No difference", "linear": "Linear, map terrain only", "linear_wide": "Linear, wide terrain", "roughness": "Linear with roughness map", "trees": "Linear with roughness map and tree heights",
         "atlas": "Global Wind Atlas pattern", "windninja": "WindNinja", "cfd": "CFD"}


def towie(zips: list, t: pd.DataFrame, station: dict, cache: Path) -> dict:
    """Hill of Towie's monthly tables: speed, direction (nacelle), power and pitch of each turbine."""
    cache.mkdir(parents=True, exist_ok=True)
    parts = []
    want = {"tblSCTurbine_": ["wtc_AcWindSp_mean", "wtc_AcWindSp_stddev", "wtc_NacelPos_mean", "wtc_PitcPosA_mean"], "tblSCTurGrid_": ["wtc_ActPower_mean"]}
    for z in zips:
        c = cache / f"{Path(z).stem}.pkl"
        if not c.is_file():
            made = []
            with zipfile.ZipFile(z) as f:
                months = sorted(n[len("tblSCTurbine_"):] for n in f.namelist() if n.startswith("tblSCTurbine_"))
                for m in months:
                    q = [pd.read_csv(f.open(k + m), usecols=["TimeStamp", "StationId", *cols], parse_dates=["TimeStamp"]).set_index(["StationId", "TimeStamp"]) for k, cols in want.items()]
                    made.append(q[0][~q[0].index.duplicated()].join(q[1][~q[1].index.duplicated()], how="inner").astype("float32"))
            pd.concat(made).to_pickle(c)
        parts.append(pd.read_pickle(c))
    d = pd.concat(parts)
    d = d[~d.index.duplicated()].rename(columns={"wtc_AcWindSp_mean": "ws", "wtc_AcWindSp_stddev": "sd", "wtc_NacelPos_mean": "wd", "wtc_PitcPosA_mean": "pitch", "wtc_ActPower_mean": "kw"})
    return {n: d.loc[station[n]].sort_index() for n in t.name if station[n] in d.index.get_level_values(0)}


def free_in(t: pd.DataFrame, i: int, direction: float) -> bool:
    return not wakes.upwind_of(t, i, direction, REACH_D, HALF)


def speeds(t: pd.DataFrame, data: dict, curve: tuple) -> pd.DataFrame:
    """Every turbine's wind speed from its power through the one curve; blank outside normal operation."""
    ws, share = np.asarray(curve[0]), np.maximum.accumulate(np.asarray(curve[1]))
    keep = np.r_[True, np.diff(share) > 1e-6]
    out = {}
    for i, n in enumerate(t.name):
        d = data[n]
        p = d["kw"] / t.rated_kw[i]
        want = np.interp(d["ws"], ws, share)
        ok = (p >= LOAD[0]) & (p <= LOAD[1]) & (np.abs(p / np.maximum(want, 1e-6) - 1.0) <= wakes.CURTAILED)
        out[n] = pd.Series(np.interp(p, share[keep], ws[keep]), index=d.index).where(ok)
    return pd.DataFrame(out)


def measured(t: pd.DataFrame, data: dict, v: pd.DataFrame, turn: float) -> list:
    """[{direction, turbines, ratios, records}] for every step with enough free turbines and records."""
    wd = pd.DataFrame({n: data[n]["wd"] for n in t.name})
    s, c = np.sin(np.radians(wd)), np.cos(np.radians(wd))
    farm = (np.degrees(np.arctan2(s.median(axis=1), c.median(axis=1))) + turn) % 360.0
    out = []
    for a in np.arange(0.0, 360.0, STEP):
        free = [i for i in range(len(t)) if free_in(t, i, a)]
        if len(free) < LEAST_FREE:
            continue
        q = v.loc[np.abs(wrap(farm - a)) <= STEP / 2, [t.name[i] for i in free]].dropna()
        q = q[q.mean(axis=1).between(*SPEEDS)]
        if len(q) < LEAST_RECORDS:
            continue
        m = q.mean().to_numpy()
        out.append({"direction": float(a), "free": free, "ratio": m / m.mean(), "records": len(q)})
    return out


def modelled(t: pd.DataFrame, engines: list, centres, settings: dict, atlas=None, z0: float = 0.05) -> dict:
    """{model: [sector, turbine] ratio to the middle of the farm} at the hub height most turbines have."""
    from bohemian_wind.flow import fields, roughness  # noqa: PLC0415
    from bohemian_wind.toolbox import common  # noqa: PLC0415
    lat, lon = float(t.lat.mean()), float(t.lon.mean())
    hub = float(t.hub_m.mode().iloc[0])
    grid = common.grid_for(lat, lon, 8.0, 50.0, "srtm", log=print)
    xy = [grid.to_xy(a, b) for a, b in zip(t.lat, t.lon)]
    out = {}
    for key in engines:
        kept, model = settings, "roughness" if key == "trees" else key
        if model == "roughness":
            f = roughness.fetch_worldcover(lat, lon, float(np.ceil(float(grid.x[-1]) / 1000.0 + roughness.REACH_M / 1000.0)) + 1.0, common.tiles_home().parent / "land cover", print)
            kept = {**settings, "landcover_file": str(f), "roughness_table": ""}
        if key == "trees":
            kept["trees_file"] = str(roughness.fetch_trees(lat, lon, float(np.ceil(float(grid.x[-1]) / 1000.0 + roughness.REACH_M / 1000.0)) + 1.0, common.tiles_home().parent / "land cover", print))
        r = fields._models.get("flow", model).adapter(fields.FlowContext(grid=grid, centres=centres, height_m=hub, z0_m=z0, gwa_dir=atlas, settings=kept))
        out[key] = np.array([[float(r.grid.sample(x, y, r.ratio[s])) for x, y in xy] for s in range(len(centres))])
    out["unchanged"] = np.ones((len(centres), len(t)))
    shear = (t.hub_m.to_numpy() / hub) ** SHEAR
    return {k: v * shear for k, v in out.items()}


def at(table: np.ndarray, centres, direction: float) -> np.ndarray:
    n = len(centres)
    p = ((direction - centres[0]) % 360.0) / (360.0 / n)
    i, w = int(np.floor(p)) % n, p - np.floor(p)
    return (1.0 - w) * table[i] + w * table[(i + 1) % n]


def compare(t: pd.DataFrame, seen: list, models: dict, centres) -> pd.DataFrame:
    rows = []
    for s in seen:
        said = {k: at(v, centres, s["direction"])[s["free"]] for k, v in models.items()}
        for j, i in enumerate(s["free"]):
            rows.append({"direction": s["direction"], "turbine": t.name[i], "records": s["records"], "free": len(s["free"]), "measured": s["ratio"][j], **{k: v[j] / v.mean() for k, v in said.items()}})
    return pd.DataFrame(rows)


def score(d: pd.DataFrame, models) -> pd.DataFrame:
    """RMS of model less measured (each step the same weight), and the correlation with what was measured."""
    w = 1.0 / d.groupby("direction")["measured"].transform("size")
    rows = {}
    pattern = d.copy()
    for c in ["measured", *models]:
        pattern[c] = d[c] - d.groupby("turbine")[c].transform("mean")
    for k in models:
        e, q = d[k] - d["measured"], pattern[k] - pattern["measured"]
        lasting = d.groupby("turbine")[[k, "measured"]].mean()
        rows[k] = {"rms_pct": 100 * float(np.sqrt((w * e ** 2).sum() / w.sum())), "r": float(np.corrcoef(d[k], d["measured"])[0, 1]) if d[k].std() > 1e-9 else np.nan,
                   "rms_pattern_pct": 100 * float(np.sqrt((w * q ** 2).sum() / w.sum())), "r_by_turbine": float(np.corrcoef(lasting[k], lasting["measured"])[0, 1]) if lasting[k].std() > 1e-9 else np.nan}
    out = pd.DataFrame(rows).T
    out["against_no_model_pct"] = 100.0 * (out["rms_pct"] / out.loc["unchanged", "rms_pct"] - 1.0)
    return out


def with_cfd(t: pd.DataFrame, d: pd.DataFrame, directions: list, cell_m: float, folder: Path, hub_m: float) -> pd.DataFrame:
    """The rows of `d` at these directions, with the program's CFD beside the other models. One direction, one run: nothing between them."""
    from bohemian_wind.flow import cfd  # noqa: PLC0415
    from bohemian_wind.toolbox import common  # noqa: PLC0415
    g = common.grid_for(float(t.lat.mean()), float(t.lon.mean()), 12.0, 50.0, "srtm", log=print)
    half = float(max(abs(t.x).max(), abs(t.y).max())) + 1500.0
    r = cfd.run(g, directions, folder, half, cfd.Settings(cell_m=cell_m, iterations=1200, workers=1))
    core = g.crop(half)
    ratio = cfd.ratios(np.load(folder / "cfd.npz")["speeds"], r["heights"], hub_m, core)
    xy = dict(zip(t.name, (core.to_xy(a, b) for a, b in zip(t.lat, t.lon))))
    return beside(d, directions, {n: [float(core.sample(*xy[n], ratio[i])) for i in range(len(directions))] for n in t.name})


def beside(d: pd.DataFrame, directions: list, said: dict) -> pd.DataFrame:
    q = d[d.direction.isin(directions)].copy()
    q["cfd"] = [said[n][directions.index(a)] for n, a in zip(q.turbine, q.direction)]
    q["cfd"] /= q.groupby("direction")["cfd"].transform("mean")
    return q


def smarteole(z: Path, cache: Path) -> tuple:
    """Sole du Moulin Vieux, France (SMARTEOLE Wind Farm Control open dataset, Engie Green and partners; Zenodo 7342466, Etalab
    open licence 2.0): (turbines, {turbine: ten-minute records}). Derated minutes are left out for their turbine, and ten
    minutes in which turbine 6 was steered on purpose for all."""
    cache.mkdir(parents=True, exist_ok=True)
    kept, top = cache / "smarteole.pkl", "SMARTEOLE-WFC-open-dataset/SMARTEOLE_WakeSteering_"
    with zipfile.ZipFile(z) as f:
        c = pd.read_csv(f.open(top + "Coordinates_staticData.csv")).query("Turbine.str.startswith('SMV')", engine="python")
        if not kept.is_file():
            head = pd.read_csv(f.open(top + "SCADA_1minData.csv"), nrows=0).columns
            want = {f"{a}_{i}{b}": (f"SMV{i}", k) for i in range(1, 8) for a, b, k in (("active_power", "_avg", "kw"), ("wind_speed", "_avg", "ws"), ("wind_speed", "_std", "sd1"), ("wind_direction", "_avg", "wd"), ("blade_1_pitch_angle", "_avg", "pitch"), ("derate", "", "derate"))}
            d = pd.read_csv(f.open(top + "SCADA_1minData.csv"), usecols=["time", *[c_ for c_ in head if c_ in want]], parse_dates=["time"]).set_index("time")
            s = pd.read_csv(f.open(top + "ControlLog_1minData.csv"), usecols=["time", "control_log_offset_active_avg"], parse_dates=["time"]).set_index("time")
            steered = s["control_log_offset_active_avg"].fillna(0).gt(0).resample("10min").max()
            made = {}
            for n in c.Turbine:
                q = d[[k for k, v in want.items() if v[0] == n and k in d]].rename(columns={k: v[1] for k, v in want.items()})
                q = q[q["derate"].fillna(1) == 0].drop(columns="derate")
                a = np.radians(q["wd"])
                g = q.assign(sin=np.sin(a), cos=np.cos(a), ws2=q["ws"] ** 2 + q["sd1"] ** 2).resample("10min")
                m = g.mean()
                m["wd"] = np.degrees(np.arctan2(m["sin"], m["cos"])) % 360.0
                m["sd"] = np.sqrt((m["ws2"] - m["ws"] ** 2).clip(lower=0))
                m = m[(g["kw"].count() >= 8)]
                made[n] = m[~steered.reindex(m.index).fillna(False).astype(bool)][["ws", "sd", "wd", "kw", "pitch"]]
            pd.to_pickle(made, kept)
    t = pd.DataFrame({"name": c.Turbine, "rated_kw": 2050.0, "hub_m": 80.0, "rotor_m": 82.0, "lat": c.Latitude, "lon": c.Longitude, "ground_m": np.nan}).reset_index(drop=True)
    from bohemian_wind.terrain import metres_per_degree  # noqa: PLC0415
    mx, my = metres_per_degree(float(t.lat.mean()))
    t["x"], t["y"] = (t.lon - t.lon.mean()) * mx, (t.lat - t.lat.mean()) * my
    return t, pd.read_pickle(kept)


def load(name: str, static: Path, zips: list, out: Path, cache: Path) -> tuple:
    """(the turbines, {turbine: records}) of one of the farms."""
    if name == "smarteole":
        return smarteole(Path(zips[0]), cache)
    if name == "towie":
        m = pd.read_csv(static, encoding="utf-8-sig").rename(columns={"Turbine Name": "Title"}).assign(**{"Elevation (m)": np.nan})
        m.to_csv(out / "static.csv", index=False)
        t = wakes.farm(out / "static.csv")
        data = towie(zips, t, dict(zip(m["Title"], m["Station ID"])), cache)
    else:
        t = wakes.farm(static)
        data = wakes.scada(zips, list(t.name), cache)
    return t[t.name.isin(list(data))].reset_index(drop=True), data


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("farm", choices=("penmanshiel", "kelmarsh", "towie", "smarteole"))
    ap.add_argument("static", type=Path)
    ap.add_argument("scada", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, default=Path("flow_farm_out"))
    ap.add_argument("--cache", type=Path)
    ap.add_argument("--atlas")
    ap.add_argument("--windninja", action="store_true")
    ap.add_argument("--trees", action="store_true", help="the roughness model with a map of tree heights as well")
    ap.add_argument("--cfd", help="directions, with commas")
    ap.add_argument("--cell", type=float, default=100.0)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    cache = a.cache or a.out / "cache"
    t, data = load(a.farm, a.static, a.scada, a.out, cache)
    data, curve, notes = wakes.prepare(t, data)
    print("\n".join(notes))
    ps = sorted(wakes.pairs(t), key=lambda p: p["spacing_d"])
    turn = wakes.turn_of_farm(ps[0], t, data, curve)
    print(f"The farm is turned by {turn:+.1f} deg, from {t.name[ps[0]['up']]} to {t.name[ps[0]['down']]}.")
    seen = measured(t, data, speeds(t, data, curve), turn)
    print(f"{len(seen)} direction steps with {LEAST_FREE} free turbines or more; {sum(len(s['free']) for s in seen)} values.")
    centres = np.arange(12) * 30.0
    engines = ["linear", "linear_wide", "roughness"] + (["trees"] if a.trees else []) + (["atlas"] if a.atlas else []) + (["windninja"] if a.windninja else [])
    from bohemian_wind.toolbox import common  # noqa: PLC0415
    models = modelled(t, engines, centres, {"tiles_dir": str(common.tiles_home()), "fetch_tiles": True, "log": print}, a.atlas)
    d = compare(t, seen, models, centres)
    d.round(5).to_csv(a.out / f"flow_{a.farm}.csv", index=False)
    s = score(d, ["unchanged", *engines])
    s.index = [NAMES[k] for k in s.index]
    print(s.round(2).to_string())
    if a.cfd:
        q = with_cfd(t, d, [float(v) for v in a.cfd.split(",")], a.cell, a.out / f"cfd_{a.farm}_{a.cell:g}", float(t.hub_m.mode().iloc[0]))
        q.round(5).to_csv(a.out / f"flow_{a.farm}_cfd.csv", index=False)
        print(score(q, ["unchanged", *engines, "cfd"]).round(2).to_string())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
