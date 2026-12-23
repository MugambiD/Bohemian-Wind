"""One turbine's yearly energy worked out from the same mast records in several ways, and why the ways differ.

The ways are in energy/methods.py. The program's own way (a Weibull in every sector) stays the default whatever comes out.

[COMPLIANCE] A comparison of calculations for one generic turbine, with no wakes and no losses: not for financing decisions.
"""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np
import pandas as pd

from ..energy import EnergyError, methods
from ..energy.turbine import RHO_SCALE_HEIGHT
from . import Param, Tool, ToolError, common, register
from .. import tables

ADEQUATE_PCT = 2.0            # the mark set for the public masts (docs/validation/energy-methods.md)


def _example(folder: Path) -> dict:
    """An invented mast in a wind with two faces: a quiet half of the year and a strong, steady monsoon."""
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(5)
    t = pd.date_range("2024-01-01", "2025-02-28 23:50", freq="10min")
    n = len(t)
    from scipy.signal import lfilter  # noqa: PLC0415
    from scipy.special import ndtr  # noqa: PLC0415
    z = lfilter([np.sqrt(1 - 0.985 ** 2)], [1, -0.985], rng.normal(size=n))
    windy = np.isin(t.month, (5, 6, 7, 8, 9))
    u = -np.log(np.clip(1 - ndtr(z), 1e-12, 1))
    ws = np.where(windy, 11.5 * u ** (1 / 5.0), 5.0 * u ** (1 / 2.0))
    wd = (np.where(windy, 235, 60) + 25 * lfilter([0.1], [1, -0.995], rng.normal(size=n)) + rng.normal(0, 8, n)) % 360
    temp = np.where(windy, 33.0, 22.0) + 5 * np.sin(2 * np.pi * (t.hour - 9) / 24) + rng.normal(0, 0.5, n)
    df = pd.DataFrame({"ws_80m": ws.round(2), "sd_80m": (0.11 * ws).round(2), "ws_60m": (ws * (60 / 80) ** 0.14).round(2), "wd_78m": wd.round(0),
                       "TA_T_5_m": temp.round(1), "PA_P_5_m": np.where(windy, 902.0, 910.0)}, index=pd.Index(t, name="Timestamp"))
    df.iloc[9000:10000] = np.nan
    f = folder / "invented_mast_timeseries.csv"
    df.to_csv(f, lineterminator="\n")
    return {"timeseries": str(f)}


def read_mast(path, height_m: float | None) -> dict:
    """Wind speed, direction, density and turbulence from a mast data run's timeseries_by_height.csv."""
    p = Path(path)
    try:
        df = pd.read_csv(tables.source(p), index_col=0)
    except (OSError, ValueError) as e:
        raise ToolError(f"{p.name} could not be read as a time series: {e}") from e
    df.index = pd.DatetimeIndex(tables.times(df.index, p.name))
    df = df[df.index.notna()].sort_index()
    df = df[~df.index.duplicated(keep="first")]

    def of(kind):
        return {float(m.group(1)): pd.to_numeric(df[c], errors="coerce") for c in df.columns if (m := re.fullmatch(kind + r"_(\d+(?:\.\d+)?)m", str(c)))}
    ws, wd, sd = of("ws"), of("wd"), of("sd")
    if not ws:
        raise ToolError(f"{p.name} has no wind speed column named like ws_80m (the mast data check writes timeseries_by_height.csv in its run folder).")
    h = max(ws) if height_m is None else min(ws, key=lambda z: abs(z - height_m))
    if height_m is not None and abs(h - height_m) > 0.6:
        raise ToolError(f"{p.name} has no wind speed at {height_m:g} m. It has: {', '.join(f'{z:g} m' for z in sorted(ws))}.")
    d = None
    for z in sorted(wd, key=lambda z: abs(z - h)):                          # the nearest vane, its gaps filled from the others
        d = wd[z] if d is None else d.fillna(wd[z])
    first = lambda pre: next((pd.to_numeric(df[c], errors="coerce") for c in df.columns if str(c).startswith(pre + "_")), None)  # noqa: E731
    ta, pa = first("TA"), first("PA")
    rho = pa * 100.0 / (287.05 * (ta + 273.15)) if ta is not None and pa is not None else None
    ti = float((sd[h] / ws[h])[(ws[h] >= 3) & sd[h].notna()].mean()) if h in sd else None
    return {"ws": ws[h], "wd": d, "rho": rho if rho is not None and rho.notna().sum() > 100 else None, "height_m": h, "ti": ti if ti and np.isfinite(ti) else None, "all": ws}


def run(a: dict, out: Path, log) -> dict:
    try:
        return _run(a, out, log)
    except EnergyError as e:
        raise ToolError(str(e)) from e


def _run(a: dict, out: Path, log) -> dict:
    from .. import climate  # noqa: PLC0415
    from ..analysis import shear  # noqa: PLC0415
    m = read_mast(a["timeseries"], a.get("height_m"))
    h, hub = m["height_m"], float(a["hub_m"])
    alpha, said = a.get("shear_exponent"), "the exponent you gave"
    if alpha is None and abs(hub - h) > 0.1:
        alpha, basis = climate.extrapolation_shear(shear({z: {"ws": v} for z, v in m["all"].items()}))
        said = f"measured, {basis}"
        if alpha is None:
            raise ToolError(f"The mast measured one height only: give a shear exponent to carry the wind to {hub:g} m, or set the hub at {h:g} m.")
    carry = (hub / h) ** float(alpha or 0.0) * float(a["speed_factor"])
    if a.get("density") is not None:
        rho0, where = float(a["density"]), "the density you gave"
    elif m["rho"] is not None:
        rho0, where = float(m["rho"].mean() * np.exp(-hub / RHO_SCALE_HEIGHT)), "measured temperature and pressure, carried to the hub"
    else:
        rho0, where = 1.225, "sea-level standard: neither temperature and pressure nor a density was given"
    ti = m["ti"] or 0.10
    curve = methods.read_curve(a["power_curve"], a["cut_out_ms"]) if a.get("power_curve") else methods.generic_curve(a["rated_kw"], a["rotor_m"], hub, rho0, ti, cut_out=a["cut_out_ms"])
    log(f"{int(m['ws'].notna().sum()):,} records at {h:g} m, carried to {hub:g} m (x {carry:.3f}) ...")
    r = methods.compare(m["ws"] * carry, m["wd"], curve, m["rho"])
    w, pct, e = r["wind"], r["pct"], r["mwh"]
    names = dict(methods.WAYS)
    why = {"records": "the yardstick", "sectors": f"the fit itself {r['parts']['fit']:+.1f} %, the balance of the seasons {r['parts']['seasons']:+.1f} %",
           "sectors_as_fitted": "every record weighs the same, so months with more records lean on it", "one": "the winds of all directions laid into one curve",
           "kept": "the mean cube and the share above the mean are the records' own", "histogram": "only the step of 0.5 m/s",
           "hourly": "swings within the hour are averaged away: more at the foot of the power curve, less near rated power",
           "density": f"wind and air density go together with r = {w['density_wind_r']:+.2f}" if w["density_wind_r"] is not None else "", "plain": "months are not in balance"}
    rows = [[names[k], f"{e[k]:,.0f}", "" if k == "records" else f"{pct[k]:+.2f}", why[k]] for k, _ in methods.WAYS if k in e]
    common.write_csv(out / "ways.csv", ["way", "mwh_a_year", "difference_pct"], [[k, f"{e[k]:.4f}", f"{pct[k]:.4f}"] for k, _ in methods.WAYS if k in e])
    s = r["sectors"]
    sec = [[f"{c:g}°", f"{100 * f:.1f}", f"{A:.2f}", f"{k:.2f}", f"{x:,.0f}"] + ([f"{y:,.0f}", f"{100 * (x - y) / e['records']:+.2f}"] if s["records_mwh"] else ["", ""])
           for c, f, A, k, x, y in zip(s["centres"], s["freq"], s["A"], s["k"], s["fitted_mwh"], s["records_mwh"] or s["fitted_mwh"])]
    common.write_csv(out / "sectors.csv", ["sector_centre_deg", "frequency", "weibull_A", "weibull_k", "fitted_mwh", "records_mwh"],
                     [[f"{c:g}", f"{f:.6f}", f"{A:.5f}", f"{k:.5f}", f"{x:.4f}", "" if not s["records_mwh"] else f"{y:.4f}"]
                      for c, f, A, k, x, y in zip(s["centres"], s["freq"], s["A"], s["k"], s["fitted_mwh"], s["records_mwh"] or s["fitted_mwh"])])
    cautions = []
    if abs(pct["sectors"]) > ADEQUATE_PCT:
        shape = abs(r["parts"]["fit"]) >= abs(r["parts"]["seasons"])
        cautions.append(f"The program's way gives {abs(pct['sectors']):.1f} % {'more' if pct['sectors'] > 0 else 'less'} energy than the records themselves. "
                        + ("The shape is the reason: this wind does not follow a Weibull closely." if shape else
                           f"The seasons are the reason, not the shape: some months hold more records than others, and only {r['calendar_months']} calendar months are whole enough to balance them."
                           if r["calendar_months"] < 12 else "The seasons are the reason, not the shape: the scaling moves every wind alike, and the months left short differ in shape as well as in mean.")
                        + " The project's annual energy rests on the same fit.")
    if w["two_peaks"]:
        cautions.append("The wind speeds pile up at two speeds. One Weibull has one peak and cannot follow that.")
    if w["calm_pct"] > 10:
        cautions.append(f"{w['calm_pct']:.0f} % of the records are under 1 m/s. A Weibull by maximum likelihood bends towards the calms, which hold no energy.")
    if "density" in pct and abs(pct["density"]) > 1:
        cautions.append(f"The air is {'thinner' if pct['density'] < 0 else 'denser'} when the wind blows: a mean density {'overstates' if pct['density'] < 0 else 'understates'} the energy by {abs(pct['density']):.1f} %.")
    if r["missing_months"]:
        from ..energy.series import MONTHS  # noqa: PLC0415
        cautions.append(f"No records in {', '.join(MONTHS[i - 1] for i in r['missing_months'])}: the other months stand for the year, in every way shown.")
    thin = 12 - r["calendar_months"] - len(r["missing_months"])
    if thin > 0:
        cautions.append(f"{thin} calendar month{'s hold' if thin != 1 else ' holds'} less than 70 % of {'their' if thin != 1 else 'its'} records in every year. The yardstick lets such a month weigh its full days all the same: read the differences with care.")
    turn = "above" if pct["sectors"] > 0 else "below"
    return {
        "headline": f"The program's Weibull in each sector comes out {abs(pct['sectors']):.1f} % {turn} the same records put through the curve one by one.",
        "tiles": [{"k": "Record by record", "v": f"{e['records'] / 1000:.2f} GWh", "s": "a year, one turbine, no wakes or losses"}, {"k": "The program's way", "v": f"{pct['sectors']:+.1f} %", "s": f"{e['sectors'] / 1000:.2f} GWh"},
                  {"k": "Hourly means", "v": f"{pct['hourly']:+.1f} %", "s": "against 10 minutes" if abs(r["interval_min"] - 10) < 0.5 else f"against {r['interval_min']:g} minutes"},
                  {"k": "Each record's density", "v": f"{pct['density']:+.1f} %" if "density" in pct else "not measured", "s": "against the mean density"},
                  {"k": "Weibull k", "v": f"{w['k']:.2f}", "s": f"furthest from the records by {w['largest_misfit_pct']:.1f} % of the time"}, {"k": "Under 1 m/s", "v": f"{w['calm_pct']:.1f} %", "s": "of the records"}],
        "tables": [{"title": "The same records, worked out in several ways", "head": ["Way", "MWh a year", "Against the records, %", "Why"], "rows": rows},
                   {"title": "Direction by direction", "head": ["Wind from", "% of the time", "Weibull A", "k", "Fitted, MWh", "Records, MWh", "Difference, % of all"], "rows": sec,
                    "note": "The records here are those with a direction. A and k as fitted, before the scaling."}],
        "cautions": cautions,
        "notes": [f"Wind at {h:g} m carried to {hub:g} m" + (f" with shear exponent {alpha:.3f} ({said})" if alpha else "") + (f", times {a['speed_factor']:g}" if a["speed_factor"] != 1 else "") + ".",
                  f"Turbine: {curve.name}, cut-out {a['cut_out_ms']:g} m/s, air density {rho0:.3f} kg/m3 ({where})." + ("" if a.get("power_curve") else f" Turbulence {ti:.2f}."),
                  "The yardstick is the records through the curve one by one. It shows what a fitted distribution adds or takes away, not what a turbine would make.",
                  "The program's default way does not change."],
        "files": [{"file": "ways.csv", "what": "Every way, in MWh a year"}, {"file": "sectors.csv", "what": "The fit and the records in every direction"}],
        "data": {k: r[k] for k in ("mwh", "pct", "parts", "missing_months", "calendar_months", "wind", "capacity_factor", "sectors", "density_share_pct")}, "models_used": [],
    }


register(Tool(
    "energy_methods", "Fitted wind against the records", "Design",
    "The yearly energy of one turbine from a mast's records, with a fitted distribution and record by record: how far they are apart, and why.",
    [Param("timeseries", "Time series of the mast", "file", required=True, help="timeseries_by_height.csv from a mast data run folder (columns such as ws_80m, wd_78m)."),
     Param("height_m", "Height to work from", "number", unit="m", low=5, high=300, help="Default: the highest."),
     Param("hub_m", "Hub height", "number", default=120.0, unit="m", low=20, high=250),
     Param("rated_kw", "Rated power", "number", default=4200.0, unit="kW", low=100, high=20000),
     Param("rotor_m", "Rotor diameter", "number", default=150.0, unit="m", low=20, high=300),
     Param("power_curve", "Your own power curve", "file", advanced=True, help="A CSV with wind_speed_ms and power_kw, in place of the generic turbine. It stays on your computer."),
     Param("cut_out_ms", "Cut-out wind speed", "number", default=25.0, unit="m/s", low=10, high=40, advanced=True),
     Param("shear_exponent", "Shear exponent", "number", low=-0.2, high=0.8, advanced=True, help="Default: measured between the mast's heights."),
     Param("speed_factor", "Wind speeds times", "number", default=1.0, low=0.5, high=2.0, advanced=True, help="A long-term factor, for example."),
     Param("density", "Air density at the hub", "number", unit="kg/m3", low=0.6, high=1.4, advanced=True)],
    run, gives="One turbine's yearly energy in nine ways, the reasons they differ, and the fit against the records in every direction.", label="Experimental", example=_example))
