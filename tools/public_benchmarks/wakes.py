"""Wake models against operating wind farms: Kelmarsh and Penmanshiel (United Kingdom), ten-minute turbine records.

    python tools/public_benchmarks/wakes.py STATIC.csv SCADA.zip [SCADA2.zip ...] [--out wakes_out] [--models niayifar jensen075 ...]

The records are open (CC BY 4.0, Cubico Sustainable Investments; Zenodo 5841834 and 5946808). STATIC is the farm's
"..._WT_static.csv" (positions, hub heights), the zips are its yearly SCADA files. About 300 MB a year.

The question, written down before any file was opened (23 December 2026): in the sectors where one turbine stands in
the wake of another that is itself in free wind, does the model's ratio of their powers come closer to the measured
one than "no wake" does? Pass: in at least 80 % of the waked sectors.

- Pairs: the target 2 to 12 rotor diameters behind; no third turbine upwind of the first within 20 diameters.
  Sector: 30 degrees round the line between them. Speed bins of 1 m/s from 5 to 11 m/s, at least 30 records each.
- Inflow: the speed, direction and turbulence the upstream turbine itself recorded; never anything of the target.
- Power through the median power curve of the farm's own turbines in free wind; thrust from the program's generic
  curve. No manufacturer curve is used.
- Two scores: the power ratio as recorded, and that ratio over the one the same two turbines show when both stand in
  free wind, which takes out ground, hub height and machine.
- Directions: every turbine is turned to the farm's median direction, and the farm by one angle, found from the deficit of
  the closest pair. That pair is then left out of the score.

With --ground (BW-11, written down on 23 December 2026 before it was run): each turbine first gets its own wind from the
program's wind map, as in the program. The map alone is then what the wakes have to beat, by the same mark.

    python tools/public_benchmarks/wakes.py METADATA.csv 2018.zip --farm towie --ground linear roughness
    python tools/public_benchmarks/wakes.py - SMARTEOLE-WFC-open-dataset.zip --farm smarteole --ground linear          (BW-12)

[COMPLIANCE] A developer test on public data. It validates no model for another farm.
"""
import argparse
import csv
import re
import sys
import warnings
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

warnings.filterwarnings("ignore")
SECTOR, NEAR_D, FAR_D, CLEAR_D = 30.0, 2.0, 12.0, 20.0
BINS, MIN_RECORDS = np.arange(5.0, 11.01, 1.0), 30
CURTAILED = 0.15
COLUMNS = {"Wind speed (m/s)": "ws", "Wind speed, Standard deviation (m/s)": "sd", "Wind direction (°)": "wd", "Nacelle position (°)": "yaw", "Power (kW)": "kw",
           "Blade angle (pitch position) A (°)": "pitch"}


def wrap(a):
    return (np.asarray(a, dtype=float) + 180.0) % 360.0 - 180.0


def farm(static: Path) -> pd.DataFrame:
    t = pd.read_csv(static, encoding="utf-8-sig")
    out = pd.DataFrame({"name": t["Title"].astype(str), "rated_kw": t["Rated power (kW)"], "hub_m": t["Hub Height (m)"], "rotor_m": t["Rotor Diameter (m)"],
                        "lat": t["Latitude"], "lon": t["Longitude"], "ground_m": t["Elevation (m)"]}).dropna(subset=["lat", "lon"]).reset_index(drop=True)
    from bohemian_wind.terrain import metres_per_degree  # noqa: PLC0415
    mx, my = metres_per_degree(float(out["lat"].mean()))
    out["x"], out["y"] = (out["lon"] - out["lon"].mean()) * mx, (out["lat"] - out["lat"].mean()) * my
    return out


def scada(zips: list, names: list, cache: Path) -> dict:
    """{turbine: records}: the few columns needed, read once and kept."""
    cache.mkdir(parents=True, exist_ok=True)
    parts: dict = {n: [] for n in names}
    for z in zips:
        with zipfile.ZipFile(z) as f:
            for n in f.namelist():
                m = re.match(r".*Turbine_Data_(.+?)_(\d{4}-\d\d-\d\d)", n)
                if not m:
                    continue
                name = m.group(1).replace("_", " ")
                hit = next((k for k in names if re.sub(r"\D", "", k).lstrip("0") == re.sub(r"\D", "", name).lstrip("0")), None)
                if hit is None:
                    continue
                c = cache / f"{Path(z).stem}_{Path(n).stem}.pkl"
                if c.is_file():
                    parts[hit].append(pd.read_pickle(c))
                    continue
                with f.open(n) as fh:
                    skip = 0
                    for line in fh:
                        if line.startswith(b"# Date and time"):
                            break
                        skip += 1
                with f.open(n) as fh:
                    head = pd.read_csv(fh, skiprows=skip, nrows=0).columns
                keep = [head[0]] + [h for h in head if h in COLUMNS]
                with f.open(n) as fh:
                    d = pd.read_csv(fh, skiprows=skip, usecols=keep, index_col=0, parse_dates=True).rename(columns=COLUMNS)
                d = d[~d.index.duplicated()].astype("float32")
                d.to_pickle(c)
                parts[hit].append(d)
    return {k: pd.concat(v).sort_index() for k, v in parts.items() if v}


def upwind_of(t: pd.DataFrame, i: int, direction: float, reach_d: float, half: float) -> list:
    """Turbines that stand upwind of turbine i for the wind from `direction`, within reach and half-angle."""
    out = []
    for j in range(len(t)):
        dx, dy = t.x[j] - t.x[i], t.y[j] - t.y[i]
        if j != i and np.hypot(dx, dy) <= reach_d * t.rotor_m[i] and abs(wrap(np.degrees(np.arctan2(dx, dy)) - direction)) <= half:
            out.append(j)
    return out


def pairs(t: pd.DataFrame) -> list:
    out = []
    for u in range(len(t)):
        for v in range(len(t)):
            if u == v:
                continue
            dx, dy = t.x[u] - t.x[v], t.y[u] - t.y[v]
            d = float(np.hypot(dx, dy) / t.rotor_m[u])
            line = float(np.degrees(np.arctan2(dx, dy)) % 360.0)          # the wind that blows from the first to the second
            if NEAR_D <= d <= FAR_D and not upwind_of(t, u, line, CLEAR_D, SECTOR / 2 + 10.0):
                out.append({"up": u, "down": v, "line": line, "spacing_d": d})
    return out


def median_curve(ws, kw, edges) -> np.ndarray:
    i = np.digitize(ws, edges) - 1
    return np.array([np.median(kw[i == k]) if (i == k).sum() >= 20 else np.nan for k in range(len(edges) - 1)])


def prepare(t: pd.DataFrame, data: dict) -> tuple:
    """Directions brought together, the power curve in free wind, the turbulence. Returns (data, curve, notes)."""
    names, notes = list(t.name), []
    wd = pd.concat({n: data[n]["wd"] for n in names if n in data}, axis=1).dropna(thresh=max(3, len(names) // 2))
    run = pd.concat({n: data[n]["kw"] for n in names if n in data}, axis=1).reindex(wd.index) > 0.05 * t.rated_kw.iloc[0]
    wd = wd.where(run)
    s, c = np.sin(np.radians(wd)), np.cos(np.radians(wd))
    mid = np.degrees(np.arctan2(s.median(axis=1), c.median(axis=1)))
    for n in wd:
        d = pd.Series(wrap(wd[n] - mid), index=wd.index).dropna()
        off, by_month = float(d.median()), d.groupby(d.index.month).median()
        data[n] = data[n].assign(wd=(data[n]["wd"] - off) % 360.0)
        notes.append(f"{n}: turned by {-off:+.1f} deg; month to month {by_month.min() - off:+.1f} to {by_month.max() - off:+.1f}")
    edges = np.arange(2.75, 25.3, 0.5)
    ws, kw = [], []
    for i, n in enumerate(names):
        if n not in data:
            continue
        d = data[n].dropna(subset=["ws", "kw", "wd"])
        free = np.array([not upwind_of(t, i, float(a), CLEAR_D, 25.0) for a in range(360)])
        ok = free[np.round(d["wd"]).astype(int) % 360] & (d["kw"] > 0.01 * t.rated_kw[i])
        ws.append(d["ws"][ok].to_numpy())
        kw.append(d["kw"][ok].to_numpy() / t.rated_kw[i])
    ws, kw = np.concatenate(ws), np.concatenate(kw)
    curve = median_curve(ws, kw, edges)
    mids = 0.5 * (edges[1:] + edges[:-1])
    ok = np.isfinite(curve)
    return data, (mids[ok], curve[ok]), notes


def selected(p: dict, t: pd.DataFrame, data: dict, curve: tuple, turn: float, half: float = SECTOR / 2) -> pd.DataFrame:
    a, b = data[t.name[p["up"]]], data[t.name[p["down"]]]
    j = a.join(b[["kw", "pitch"]] if "pitch" in b else b[["kw"]], rsuffix="_down", how="inner").dropna(subset=["ws", "wd", "kw", "kw_down"])
    j["dir"] = (j["wd"] + turn) % 360.0
    ra, rb = t.rated_kw[p["up"]], t.rated_kw[p["down"]]
    want = np.interp(j["ws"], *curve)
    ok = (np.abs(wrap(j["dir"] - p["line"])) <= half) & (j["ws"] >= BINS[0]) & (j["ws"] < BINS[-1]) & (j["kw"] > 0.01 * ra) & (j["kw_down"] > 0.01 * rb) \
        & (np.abs(j["kw"] / ra / np.maximum(want, 1e-6) - 1.0) <= CURTAILED)
    if "pitch_down" in j:
        ok &= ~(j["pitch_down"] > 5.0)                        # the target is being held back
    j = j[ok]
    return j.assign(ratio_kw=(j["kw_down"] / rb) / (j["kw"] / ra))


def free_ratio(p: dict, t: pd.DataFrame, data: dict, curve: tuple, turn: float) -> pd.Series:
    """Power of the target over the first turbine's by speed bin while both stand in free wind: what ground, hub height and machine
    do between them without any wake."""
    clear = {i: np.array([not upwind_of(t, i, float(a), CLEAR_D, 20.0) for a in range(360)]) for i in (p["up"], p["down"])}
    j = selected({**p, "line": 0.0}, t, data, curve, turn, half=180.0)
    k = np.round(j["dir"]).astype(int) % 360
    j = j[clear[p["up"]][k] & clear[p["down"]][k]]
    g = j.groupby(np.floor(j["ws"]))
    out = (g["kw_down"].mean() / t.rated_kw[p["down"]]) / (g["kw"].mean() / t.rated_kw[p["up"]])
    return out[g.size() >= 2 * MIN_RECORDS]


def turn_of_farm(p: dict, t: pd.DataFrame, data: dict, curve: tuple) -> float:
    """The angle that puts the deepest deficit of one pair on the line between its turbines: a bell curve fitted to the ratio."""
    from scipy.optimize import curve_fit  # noqa: PLC0415
    j = selected(p, t, data, curve, 0.0, half=45.0)
    x = wrap(j["dir"] - p["line"])
    b = np.arange(-45, 46, 3.0)
    i = np.digitize(x, b) - 1
    m = np.array([j["ratio_kw"][i == k].median() if (i == k).sum() >= 15 else np.nan for k in range(len(b) - 1)])
    c = b[:-1] + 1.5
    ok = np.isfinite(m)
    f = lambda v, base, depth, mid, wide: base - depth * np.exp(-0.5 * ((v - mid) / wide) ** 2)      # noqa: E731
    got, _ = curve_fit(f, c[ok], m[ok], p0=(1.0, 0.4, float(c[ok][np.argmin(m[ok])]), 8.0), bounds=([0.7, 0.05, -40, 2], [1.4, 1.0, 40, 20]), maxfev=20000)
    return float(-got[2])


def tables(t: pd.DataFrame, curve: tuple, ti: float, models: list) -> tuple:
    """{model: [turbine, direction, speed] power over rated}, for the whole farm in one wind."""
    from bohemian_wind.energy import wakes  # noqa: PLC0415
    from bohemian_wind.energy.turbine import Turbine, generic_model  # noqa: PLC0415
    from py_wake.site import UniformSite  # noqa: PLC0415
    from py_wake.wind_turbines import WindTurbine, WindTurbines  # noqa: PLC0415
    from py_wake.wind_turbines.power_ct_functions import PowerCtTabular  # noqa: PLC0415
    ws, wd = np.arange(3.0, 14.01, 0.5), np.arange(0.0, 360.0, 1.0)
    u = np.arange(3.0, 25.01, 0.5)
    kinds, which = [], []
    for i in range(len(t)):
        key = (t.rated_kw[i], t.rotor_m[i], t.hub_m[i])
        if key not in kinds:
            kinds.append(key)
        which.append(kinds.index(key))
    made = []
    for rated, rotor, hub in kinds:
        g = generic_model(Turbine("generic", rated, rotor, hub), 1.225, ti)
        made.append(WindTurbine(f"{hub:g}", rotor, hub, PowerCtTabular(u, np.interp(u, curve[0], curve[1], left=0.0) * 1000.0, "kW", np.asarray(g.ct(u), float))))
    wt = WindTurbines.from_WindTurbine_lst(made) if len(made) > 1 else made[0]
    site = UniformSite(p_wd=[1.0], ti=ti)
    out = {}
    for m in models:
        if m.startswith("floris"):
            out[m] = _floris(t, u, curve, ti, m, ws, wd, made)
            continue
        if m == "bastankhah":
            from py_wake.literature.gaussian_models import Bastankhah_PorteAgel_2014  # noqa: PLC0415
            w = Bastankhah_PorteAgel_2014(site, wt, k=0.0324555)
        else:
            w = wakes.wake_model(m, site, wt)
        r = w(t.x.to_numpy(), t.y.to_numpy(), type=which, wd=wd, ws=ws)
        out[m] = np.asarray(r.Power) / 1e6
    return ws, wd, out


def _floris(t, u, curve, ti, model, ws, wd, made) -> np.ndarray:
    import floris  # noqa: PLC0415
    import yaml  # noqa: PLC0415
    from floris import FlorisModel  # noqa: PLC0415

    from bohemian_wind.energy.floris_engine import FLORIS_MODELS  # noqa: PLC0415
    d = yaml.safe_load((Path(floris.__file__).parent / "default_inputs.yaml").read_text(encoding="utf-8"))
    ct = np.clip(np.asarray(made[0].ct(u), float), 0.0001, 0.999)
    d["farm"]["turbine_type"] = [{"turbine_type": f"t{i}", "hub_height": float(h), "rotor_diameter": float(r), "TSR": 8.0, "operation_model": "simple",
                                  "power_thrust_table": {"wind_speed": u.tolist(), "power": (np.interp(u, curve[0], curve[1], left=0.0) * 1000.0).tolist(), "thrust_coefficient": ct.tolist(),
                                                         "ref_air_density": 1.225, "ref_tilt": 0.0, "cosine_loss_exponent_yaw": 1.88, "cosine_loss_exponent_tilt": 1.88}}
                                 for i, (h, r) in enumerate(zip(t.hub_m, t.rotor_m))]
    d["farm"].pop("turbine_library_path", None)
    d["farm"]["layout_x"], d["farm"]["layout_y"] = [float(v) for v in t.x], [float(v) for v in t.y]
    d["wake"]["model_strings"]["velocity_model"] = FLORIS_MODELS[model][0]
    for k in ("enable_secondary_steering", "enable_yaw_added_recovery", "enable_transverse_velocities"):
        d["wake"][k] = False
    d["flow_field"].update(air_density=1.225, wind_shear=0.0, wind_veer=0.0, reference_wind_height=float(t.hub_m.max()))
    fm = FlorisModel(d)
    WD, WS = np.meshgrid(wd, ws, indexing="ij")
    fm.set(wind_directions=WD.ravel(), wind_speeds=WS.ravel(), turbulence_intensities=np.full(WD.size, float(ti)), reference_wind_height=float(t.hub_m.max()))
    fm.run()
    return np.moveaxis(np.asarray(fm.get_turbine_powers()).reshape(len(wd), len(ws), len(t)), 2, 0) / 1e6


def look(tab: np.ndarray, ws, wd, u, d) -> np.ndarray:
    """tab[direction, speed] at records, linear in both, round the compass."""
    fd = np.asarray(d, float) % 360.0 / (wd[1] - wd[0])
    i = np.floor(fd).astype(int) % len(wd)
    a = fd - np.floor(fd)
    fu = np.clip((np.asarray(u, float) - ws[0]) / (ws[1] - ws[0]), 0, len(ws) - 1.0001)
    j = fu.astype(int)
    b = fu - j
    k = (i + 1) % len(wd)
    return (tab[i, j] * (1 - a) + tab[k, j] * a) * (1 - b) + (tab[i, j + 1] * (1 - a) + tab[k, j + 1] * a) * b


def grounds(t: pd.DataFrame, engines: list) -> dict:
    """{engine: [direction in whole degrees, turbine] speed ratio} from the program's wind map, as in flow_on_farms.py."""
    import flow_on_farms as ff  # noqa: PLC0415
    from bohemian_wind.toolbox import common  # noqa: PLC0415
    centres = np.arange(12) * 30.0
    made = ff.modelled(t, engines, centres, {"tiles_dir": str(common.tiles_home()), "fetch_tiles": True, "log": print})
    return {k: np.array([ff.at(made[k], centres, float(d)) for d in range(360)]) for k in engines}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("static", type=Path)
    ap.add_argument("scada", type=Path, nargs="+")
    ap.add_argument("--out", type=Path, default=Path("wakes_out"))
    ap.add_argument("--models", nargs="+", default=["niayifar", "jensen075", "turbopark", "bastankhah"])
    ap.add_argument("--farm", choices=("kelmarsh", "penmanshiel", "towie", "smarteole"), default="kelmarsh")
    ap.add_argument("--ground", nargs="+", default=[], choices=("linear", "linear_wide", "roughness"))
    ap.add_argument("--cache", type=Path)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    import flow_on_farms as ff  # noqa: PLC0415
    t, data = ff.load(a.farm, a.static, a.scada, a.out, a.cache or a.out / "cache")
    data, curve, notes = prepare(t, data)
    print("\n".join(notes))
    ps = pairs(t)
    if not ps:
        print("No pair stands as the test needs.")
        return 1
    ps.sort(key=lambda p: p["spacing_d"])
    first = ps[0]
    turn = turn_of_farm(first, t, data, curve)
    print(f"{len(ps)} pairs. The farm is turned by {turn:+.1f} deg, from {t.name[first['up']]} to {t.name[first['down']]} ({first['spacing_d']:.1f} D), which is left out of the score.")
    rows, chosen = [], [(p, selected(p, t, data, curve, turn)) for p in ps]
    allti = pd.concat([(j["sd"] / j["ws"]) for _, j in chosen if "sd" in j]) if chosen else pd.Series(dtype=float)
    ti = float(allti.median()) if allti.notna().sum() > 100 else 0.10
    ws, wd, tab = tables(t, curve, ti, a.models)
    land = grounds(t, a.ground) if a.ground else {}
    print(f"Turbulence intensity of the inflow {100 * ti:.1f} % (median, nacelle anemometer).")
    for p, j in chosen:
        free = free_ratio(p, t, data, curve, turn)
        for lo in BINS[:-1]:
            q = j[(j["ws"] >= lo) & (j["ws"] < lo + 1.0)]
            if len(q) < MIN_RECORDS:
                continue
            r = {"up": t.name[p["up"]], "down": t.name[p["down"]], "spacing_d": round(p["spacing_d"], 2), "line_deg": round(p["line"], 1), "speed_bin": f"{lo:g} to {lo + 1:g}", "records": len(q),
                 "used_to_turn": "yes" if p is first else "no", "measured_ratio": float((q["kw_down"] / t.rated_kw[p["down"]]).mean() / (q["kw"] / t.rated_kw[p["up"]]).mean())}
            r["free_wind_ratio"] = float(free[lo]) if lo in free.index else np.nan
            for m, v in tab.items():
                r[m] = float(look(v[p["down"]], ws, wd, q["ws"], q["dir"]).mean() / look(v[p["up"]], ws, wd, q["ws"], q["dir"]).mean())
            for g, v in land.items():
                k = np.round(q["dir"]).astype(int) % 360
                there = q["ws"].to_numpy() * v[k, p["down"]] / v[k, p["up"]]
                r[f"{g} map"] = float(np.interp(there, *curve, left=0.0).mean() / np.interp(q["ws"], *curve, left=0.0).mean())
                for m, w in tab.items():
                    r[f"{g} map, {m}"] = float(look(w[p["down"]], ws, wd, there, q["dir"]).mean() / look(w[p["up"]], ws, wd, q["ws"], q["dir"]).mean())
            rows.append(r)
    d = pd.DataFrame(rows)
    d.round(4).to_csv(a.out / "wakes.csv", index=False, quoting=csv.QUOTE_MINIMAL)
    s = d[d["used_to_turn"] == "no"]
    report(s, list(tab), "Main score: the power ratio as recorded")
    q = s.dropna(subset=["free_wind_ratio"])
    for g in a.ground:
        report(s, [f"{g} map, {m}" for m in tab], f"With the wind map ({g}): what the wakes add to it", f"{g} map")
    if len(q):
        report(q.assign(measured_ratio=q["measured_ratio"] / q["free_wind_ratio"]), list(tab), "Second score: the same, over the ratio of the two turbines when both stand in free wind")
    return 0


def report(s: pd.DataFrame, models: list, title: str, against: str | None = None) -> None:
    sec = s.groupby(["up", "down"])
    print(f"\n{title}")
    base = sec.apply(lambda g: float((g["measured_ratio"] - (g[against] if against else 1.0)).abs().mean()))
    print(f"{len(sec)} waked sectors, {len(s)} bins, {int(s['records'].sum()):,} records. Measured ratio {s['measured_ratio'].mean():.3f} on average.")
    print(f"{against or 'no wake':14s} MAE of the power ratio {base.mean():.3f}")
    for m in models:
        e = sec.apply(lambda g: float((g["measured_ratio"] - g[m]).abs().mean()))
        bias = float((s[m] - s["measured_ratio"]).mean())
        print(f"{m:14s} MAE of the power ratio {e.mean():.3f}, bias {bias:+.3f}, better than {against or 'no wake'} in {int((e < base).sum())} of {len(e)} sectors ({100 * float((e < base).mean()):.0f} %)")


if __name__ == "__main__":
    sys.exit(main())
