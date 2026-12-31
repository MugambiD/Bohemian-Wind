"""The wind farm's output hour by hour: the measured wind at the mast, carried to the hub height and through the
layout, as a file for hybrid design tools (wind with solar and batteries) and for anyone who needs the farm's
shape over the day and the year rather than one annual figure.

Method
1. The mast's checked records at the height the project works from (step 1's time series) are averaged to hours;
   an hour needs two thirds of its records. The direction is the speed-weighted vector mean of the vane nearest that height,
   its gaps filled from the other vanes as step 1 does, turned by the project's vane correction.
2. Each hour's speed is carried to the hub height with the step's shear exponent and multiplied by the step's
   speed scale (the long-term correction), the same factors the annual energy rests on.
3. The farm's output for every direction (2 degrees) and mast speed (0.5 m/s) comes from the layout's own PyWake
   run: each turbine's wind (its speed-up from the wind map, the air density at its ground), the wake model and
   the generic power curve. An hour's output is read from that table (linear between speeds, the direction's
   2-degree bin; the frequency-weighted mean over directions for an hour with no direction), and the other
   losses of the table of assumptions are taken off.
4. A typical year of 8,760 hours (no 29 February): each calendar month is the measured month with the most hours;
   a missing hour is taken from the same hour in another year's month, else from the mean of that month's hours
   of the day. Every hour says where it came from.
5. The typical year's energy is set to the step's P50 (scaled to 8,760 hours): every speed is multiplied by one
   factor found by bisection, so no hour exceeds what the turbines can give. The factor is reported, and far
   from 1 it is a caution. The measured-period file uses the same factor.

[COMPLIANCE] A developer estimate from generic turbines, not an accredited or bankable energy yield assessment;
it must not be used for financing decisions. No manufacturer power curve is used or shipped.
"""
from __future__ import annotations

import math
import re
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

from .. import climate as _climate
from ..notices import HOURLY_NOTE as NOTICE
from . import EnergyError
from . import months as months_
from .. import tables

WS_STEP = 0.5
WS_MAX = 40.0
WD_STEP = 2.0
WD_CHUNK = 30                 # directions per PyWake call: memory grows with turbines squared times directions
HOURS_YEAR = 8760
HOURS_P50 = 8766.0            # the annual energy of step 4 is per average year (wakes.HOURS)
FACTOR_CAUTION = 0.05         # a calibration factor further than this from 1 is called out
SHORT = 0.005                 # hours that hold this much less or more than the P50 asks for were not brought to it
FILLED_CAUTION_PCT = 10.0
TIMESERIES = ("timeseries_by_height.csv", "timeseries_with_flags.csv")
FILES = ("hourly_output_typical_year.csv", "hourly_output_measured.csv", "hourly_output_README.txt")
TABLE = "farm_table.npz"      # the farm's output for every wind, kept with the layout: the hours can be written again without the wakes being worked out again
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def farm_table(site, wt, x, y, model: str, centres, f) -> dict:
    """The farm's output in MW for every direction bin and mast hub-height speed: gross (no wakes) and after
    wakes, with the frequency of each direction bin for hours whose direction is missing."""
    from . import wakes  # noqa: PLC0415
    ws = np.arange(0.0, WS_MAX + 1e-9, WS_STEP)
    wd = np.arange(0.0, 360.0, WD_STEP)
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    gross, net = np.zeros((len(wd), len(ws))), np.zeros((len(wd), len(ws)))
    wfm = wakes.wake_model(model, site, wt)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        for i in range(0, len(wd), WD_CHUNK):
            sim = wfm(x, y, wd=wd[i:i + WD_CHUNK], ws=ws)
            net[i:i + WD_CHUNK] = sim.Power.sum("wt").values / 1e6
            free = np.asarray(sim.WS.values, dtype=float)                       # [wt, wd, ws]: each turbine's own wind
            gross[i:i + WD_CHUNK] = np.asarray(wt.power(free), dtype=float).sum(axis=0) / 1e6
    deg, fd, _, _ = _climate.expand_degrees(np.asarray(centres, dtype=float), np.asarray(f, dtype=float),
                                            np.ones(len(f)), np.ones(len(f)))
    w = np.interp(wd, deg, fd)
    w = w / w.sum() if w.sum() > 0 else np.full(len(wd), 1.0 / len(wd))
    return {"ws": ws, "wd": wd, "gross_mw": gross, "net_mw": net, "weights": w}


def _read_series(run_dir: Path, height_m: float, scatter: bool = False) -> tuple:
    """(speed, direction or None, file name): the checked records at the climate's height from step 1's time series.
    With scatter also the standard deviation within each record, or None where the file has none, before the file name."""
    run_dir = Path(run_dir)
    path = next((run_dir / n for n in TIMESERIES if (run_dir / n).is_file()), None)
    if path is None:
        raise EnergyError("The mast data check left no time series of checked records (monthly summary tables have none): the "
                          "hour-by-hour output needs the logger records.")
    head = list(pd.read_csv(tables.source(path), nrows=0).columns)
    if path.name == TIMESERIES[0]:
        speeds = {float(m.group(1)): c for c in head if (m := re.fullmatch(r"ws_([\d.]+)m", c))}
        vanes = {c: float(m.group(1)) for c in head if (m := re.fullmatch(r"wd_([\d.]+)m", c))}
    else:
        speeds = {float(m.group(1)): c for c in head if (m := re.fullmatch(r"WS_([\d.]+)m_combined", c))}
        vanes = {c: float(m.group(1)) for c in head if (m := re.fullmatch(r"WD_([\d.]+)m_combined", c))}
    if not speeds:
        raise EnergyError(f"The mast data check's time series ({path.name}) holds no combined wind speed column.")
    h = min(speeds, key=lambda z: abs(z - height_m))
    if abs(h - height_m) > 0.6:
        raise EnergyError(f"The mast data check's time series has no wind speed at {height_m:g} m, the height of the wind climate: "
                          "check the mast data again.")
    spread = next((c for c in (f"sd_{h:g}m", f"SD_{h:g}m_combined") if c in head), None) if scatter else None
    cols = [0] + sorted({head.index(speeds[h])} | {head.index(c) for c in (*vanes, *([spread] if spread else []))})     # by position: an unnamed time column too
    df = pd.read_csv(tables.source(path), usecols=cols, index_col=0)
    df.index = pd.to_datetime(df.index, errors="coerce")
    df = df[df.index.notna()].sort_index()
    df = df[~df.index.duplicated(keep="first")]
    ws = pd.to_numeric(df[speeds[h]], errors="coerce")
    wd = None
    for c in sorted(vanes, key=lambda c: abs(vanes[c] - height_m)):        # nearest vane first, the others fill its gaps
        d = pd.to_numeric(df[c], errors="coerce")
        wd = d if wd is None else wd.fillna(d)
    if scatter:
        return ws, wd, pd.to_numeric(df[spread], errors="coerce") if spread else None, path.name
    return ws, wd, path.name


def hours(ws: pd.Series, wd: pd.Series | None) -> pd.DataFrame:
    """Hourly mean speed and speed-weighted vector-mean direction; an hour needs two thirds of its records."""
    ws = ws.where(ws >= 0)
    t = ws.dropna().index
    step = float(np.median(np.diff(t.values).astype("timedelta64[s]").astype(float))) if len(t) > 1 else 600.0
    per_hour = max(1, int(round(3600.0 / step))) if step > 0 else 6
    need = max(1, math.ceil(per_hour * 2.0 / 3.0))
    n = ws.resample("h").count()
    out = pd.DataFrame({"ws": ws.resample("h").mean().where(n >= need)})
    out["wd"] = np.nan
    if wd is not None:
        m = ws.notna() & wd.notna()
        if m.any():
            rad = np.radians(wd[m].astype(float))
            u = (ws[m] * np.sin(rad)).resample("h").sum()
            v = (ws[m] * np.cos(rad)).resample("h").sum()
            nd = ws[m].resample("h").count()
            deg = (np.degrees(np.arctan2(u, v)) % 360.0).where(nd >= need)
            out["wd"] = deg.reindex(out.index)
    out.loc[out["ws"].isna(), "wd"] = np.nan
    return out


def typical_year(h: pd.DataFrame, made: dict | None = None, said: dict | None = None) -> tuple:
    """(8,760 hours with ws, wd and source, {month number: 'YYYY-MM' it came from}). made, said: the calendar months that were not measured
    and that the user asked to have filled (energy.months); their hours are marked "filled"."""
    made, said = made or {}, said or {}
    h = h[h["ws"].notna()]
    if h.empty:
        raise EnergyError("No hour of the mast record has enough valid records.")
    per = h.index.to_period("M")
    counts = h.groupby(per).size()
    chosen, missing = {}, []
    for m in range(1, 13):
        c = counts[[p.month == m for p in counts.index]]
        if len(c):
            chosen[m] = max(c.index, key=lambda p: (int(c[p]), p.year))       # most hours; the later year on a tie
        elif m not in made:
            missing.append(MONTHS[m - 1])
    if missing:
        raise EnergyError(f"The mast record holds no hour in {', '.join(missing)}: a typical year needs every calendar "
                          "month. Only the measured-period file was written.")
    ref = pd.date_range("2001-01-01", periods=HOURS_YEAR, freq="h")
    key = pd.MultiIndex.from_arrays([h.index.year, h.index.month, h.index.day, h.index.hour])
    meas = pd.DataFrame({"ws": h["ws"].to_numpy(), "wd": h["wd"].to_numpy()}, index=key)
    meas = meas[~meas.index.duplicated(keep="first")]
    out = pd.DataFrame(index=ref, columns=["ws", "wd", "source"])
    out["ws"], out["wd"], out["source"] = np.nan, np.nan, ""
    years_by_month = {m: [p.year for p in sorted([p for p in counts.index if p.month == m], key=lambda p: -int(counts[p]))]
                      for m in range(1, 13)}
    for m in range(1, 13):
        sel = ref.month == m
        idx = ref[sel]
        if m not in chosen:                                        # not measured: made from the reference
            got = made[m].reindex(pd.MultiIndex.from_arrays([idx.day, idx.hour]))
            by_hour = made[m]["ws"].groupby(level=1).mean()
            out.iloc[np.flatnonzero(sel), 0] = np.where(got["ws"].notna(), got["ws"], by_hour.reindex(idx.hour).fillna(made[m]["ws"].mean()).to_numpy())
            out.iloc[np.flatnonzero(sel), 1] = got["wd"].to_numpy()
            out.iloc[np.flatnonzero(sel), 2] = f"filled, {said.get(m, 'reference')}"
            continue
        first = chosen[m].year
        for yi, y in enumerate([first] + [y for y in years_by_month[m] if y != first]):
            todo = sel & (out["source"] == "").to_numpy()
            if not todo.any():
                break
            k = pd.MultiIndex.from_arrays([np.full(int(todo.sum()), y), ref[todo].month, ref[todo].day, ref[todo].hour])
            got = meas.reindex(k)
            ok = got["ws"].notna().to_numpy()
            rows = np.flatnonzero(todo)[ok]
            out.iloc[rows, 0] = got["ws"].to_numpy()[ok]
            out.iloc[rows, 1] = got["wd"].to_numpy()[ok]
            out.iloc[rows, 2] = f"{'measured' if yi == 0 else 'other year'} {y}-{m:02d}"
        todo = sel & (out["source"] == "").to_numpy()
        if todo.any():                                             # the month's mean for that hour of the day
            hm = h[h.index.month == m]
            rad = np.radians(hm["wd"].astype(float))
            g = pd.DataFrame({"ws": hm["ws"], "u": hm["ws"] * np.sin(rad), "v": hm["ws"] * np.cos(rad)}).groupby(hm.index.hour)
            mean = g.mean()
            hrs = idx.hour[todo[sel]]
            rows = np.flatnonzero(todo)
            out.iloc[rows, 0] = mean["ws"].reindex(hrs).to_numpy()
            dirs = (np.degrees(np.arctan2(mean["u"], mean["v"])) % 360.0).reindex(hrs).to_numpy()
            out.iloc[rows, 1] = dirs
            out.iloc[rows, 2] = "hour-of-day mean"
    out["ws"] = out["ws"].astype(float)
    out["wd"] = out["wd"].astype(float)
    return out, {m: str(chosen[m]) if m in chosen else f"filled, {said.get(m, 'reference')}" for m in range(1, 13)}


def output(ws, wd, table: dict) -> tuple:
    """(gross, after wakes) in MW for hourly mast hub-height speeds and directions (NaN direction: the
    frequency-weighted mean over directions)."""
    ws = np.clip(np.nan_to_num(np.asarray(ws, dtype=float), nan=0.0), 0.0, WS_MAX)
    wd = np.asarray(wd, dtype=float)
    pos = ws / WS_STEP
    lo = np.minimum(np.floor(pos).astype(int), len(table["ws"]) - 2)
    t = pos - lo
    have = np.isfinite(wd)
    row = np.where(have, np.round(np.nan_to_num(wd) / WD_STEP).astype(int) % len(table["wd"]), 0)
    res = []
    for name in ("gross_mw", "net_mw"):
        T = table[name]
        mean = table["weights"] @ T
        a = np.where(have, T[row, lo], mean[lo])
        b = np.where(have, T[row, lo + 1], mean[lo + 1])
        res.append(a * (1.0 - t) + b * t)
    return res[0], res[1]


def calibrate(ws, wd, table: dict, other: float, target_mwh: float) -> tuple:
    """(speed factor, energy in MWh with it) so that the hours' net energy meets the target."""
    def energy(s):
        return float(output(ws * s, wd, table)[1].sum() * other)
    lo, hi = 0.6, 1.6
    e_lo, e_hi = energy(lo), energy(hi)
    if target_mwh <= e_lo:
        return lo, e_lo
    if target_mwh >= e_hi:
        return hi, e_hi
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if energy(mid) < target_mwh:
            lo = mid
        else:
            hi = mid
        if hi - lo < 1e-6:
            break
    s = 0.5 * (lo + hi)
    return s, energy(s)


def said_today(lay: dict) -> None:
    """A layout of a version that did not keep what its hours are made from: a month that the mast missed cannot be filled in it, and its page
    says so with the way to it. The versions before 0.8.1 wrote the month into a note and nothing else."""
    h = lay.get("hourly")
    if not isinstance(h, dict) or h.get("typical_csv") or h.get("missing_months"):
        return
    m = next((m for m in (re.search(r"holds no hour in ([^:]+): a typical year", str(n)) for n in h.get("notes") or []) if m), None)
    if m:
        gone = m.group(1)
        many = "," in gone or " and " in gone
        by = f"version {lay['made_with']}" if lay.get("made_with") else "an earlier version"
        h["no_offer"] = (f"The mast has no hour in {gone}, so there is no typical year yet. This layout was made with {by}, which did not keep what the hours are made from, so {'the months cannot' if many else gone + ' cannot'} be filled "
                         f"in it. Run Layout and energy once more: {'they' if many else 'it'} can then be filled here from the long-term reference.")


def write(folder, run_dir, table: dict, *, climate_height_m: float, hub_m: float, alpha: float, scale: float,
          vane_offset_deg: float, other: float, capacity_mw: float, p50_gwh: float, site_name: str = "",
          log=lambda m: None, library: str = "", fill=None) -> dict:
    """Write the hourly files into folder (the project's layout folder) and return what they hold. library: the turbine of the
    user's library the layout was made with; empty for the generic one. fill: asked for the calendar months that were not measured,
    with the mast's hours and the list of those months; it gives (made, said, facts) of energy.months, or raises CannotFill."""
    folder = Path(folder)
    for old in FILES:
        (folder / old).unlink(missing_ok=True)
    ws10, wd10, source_file = _read_series(run_dir, climate_height_m)
    h = hours(ws10, wd10)
    if vane_offset_deg:
        h["wd"] = (h["wd"] + vane_offset_deg) % 360.0
    carry = (hub_m / climate_height_m) ** alpha * scale
    h["ws"] = h["ws"] * carry
    notes, cautions = [], []
    out = {"factor": 1.0, "carry": float(carry), "source_file": source_file, "notes": notes, "cautions": cautions,
           "measured_csv": None, "typical_csv": None, "readme": None, "capacity_mw": float(capacity_mw)}
    target = p50_gwh * 1000.0 * HOURS_YEAR / HOURS_P50
    ty, months, made, said = None, {}, {}, {}
    gone = months_.missing(h)
    if gone and len(gone) < 12:
        out["missing_months"] = [MONTHS[m - 1] for m in gone]
        if fill is not None:
            try:
                made, said, out["filled_with"] = fill(h, gone)
            except months_.CannotFill as e:
                out["cannot_fill"] = str(e)
                cautions.append(f"{months_.in_words(gone)} could not be filled: {e}")
    try:
        ty, months = typical_year(h, made, said)
    except EnergyError as e:
        notes.append(str(e))
    if made and ty is not None:
        out["filled_months"] = [MONTHS[m - 1] for m in sorted(made)]
        notes.append(f"{months_.in_words(sorted(made))} {'was' if len(made) == 1 else 'were'} not measured. " + ("Its" if len(made) == 1 else "Their") + " hours are made from the long-term reference and are marked "
                     f"\"filled\" in the file ({'; '.join(said[m] for m in sorted(made))}). They give the year its shape and are no measurement; the P50 is the same with and without them.")
    if ty is not None:
        s, e = calibrate(ty["ws"].to_numpy(), ty["wd"].to_numpy(), table, other, target)
        raw = float(output(ty["ws"].to_numpy(), ty["wd"].to_numpy(), table)[1].sum() * other)
        out["factor"], out["raw_gwh"] = float(s), raw / 1000.0
        if abs(e / target - 1.0) > SHORT:
            out["short"] = (f"The hours cannot be brought to the P50: with every wind speed multiplied by {s:.2f}, as far as the program goes, they give {e / 1000:.1f} GWh a year and the P50 asks for {target / 1000:.1f} GWh. "
                            "The tools that go from hour to hour refuse this file.")
            cautions.append(out["short"])
        elif abs(s - 1.0) > FACTOR_CAUTION:
            cautions.append(f"To give the P50, every hourly wind speed had to be multiplied by {s:.3f}: the hours "
                            f"alone give {raw / 1000:.1f} GWh a year against {target / 1000:.1f} GWh. The measured months "
                            "differ from the wind climate the energy rests on (a short or gappy record, or a fitted "
                            "distribution far from the records): use the file's shape with care.")
        filled = float((~ty["source"].str.startswith("measured")).mean() * 100.0)
        out["filled_pct"] = round(filled, 1)
        if filled > FILLED_CAUTION_PCT:
            cautions.append(f"{filled:.0f} % of the typical year's hours were not measured in the month chosen for them "
                            f"and were filled from {'the long-term reference, ' if made else ''}another year or from the month's mean day: the hour-to-hour "
                            "swings there are smoother than real ones.")
        ws_ty = ty["ws"].to_numpy() * s
        g, n = output(ws_ty, ty["wd"].to_numpy(), table)
        net = n * other
        frame = pd.DataFrame({"hour_of_year": np.arange(1, HOURS_YEAR + 1), "month": ty.index.month, "day": ty.index.day,
                              "hour": ty.index.hour, "wind_speed_hub_ms": np.round(ws_ty, 2),
                              "direction_deg": np.round(ty["wd"].to_numpy(), 0), "gross_mw": np.round(g, 3),
                              "after_wake_mw": np.round(n, 3), "net_mw": np.round(net, 3),
                              "capacity_factor": np.round(net / capacity_mw, 4), "source": ty["source"].to_numpy()})
        path = folder / "hourly_output_typical_year.csv"
        frame.to_csv(path, index=False, lineterminator="\n")
        out["typical_csv"] = path.name
        out["months_used"] = {MONTHS[m - 1]: v for m, v in months.items()}
        out["typical_gwh"] = float(net.sum() / 1000.0)
        out["capacity_factor"] = float(net.mean() / capacity_mw)
        out["by_month"] = [{"month": MONTHS[m - 1][:3], **({"filled": True} if m in made else {}), "gwh": round(float(net[ty.index.month == m].sum()) / 1000.0, 2),
                            "capacity_factor": round(float(net[ty.index.month == m].mean() / capacity_mw), 3)}
                           for m in range(1, 13)]
        by_hour = pd.Series(net).groupby(ty.index.hour).mean()
        out["by_hour_mw"] = [round(float(v), 2) for v in by_hour]
        out["calm_hours"] = int((net < 0.05 * capacity_mw).sum())
        log(f"Hourly output, typical year: {out['typical_gwh']:.1f} GWh ({100 * out['capacity_factor']:.1f} % capacity factor), "
            f"wind speeds times {s:.3f} to meet the P50; {out['filled_pct']:.1f} % of hours filled.")
    s = out["factor"]
    ws_m = h["ws"].to_numpy() * s
    g, n = output(ws_m, h["wd"].to_numpy(), table)
    have = h["ws"].notna().to_numpy()
    net = np.where(have, n * other, np.nan)
    meas = pd.DataFrame({"time_logger": h.index.strftime("%Y-%m-%d %H:%M"),
                         "wind_speed_hub_ms": np.round(np.where(have, ws_m, np.nan), 2),
                         "direction_deg": np.round(h["wd"].to_numpy(), 0),
                         "gross_mw": np.round(np.where(have, g, np.nan), 3),
                         "after_wake_mw": np.round(np.where(have, n, np.nan), 3), "net_mw": np.round(net, 3),
                         "capacity_factor": np.round(net / capacity_mw, 4)})
    path = folder / "hourly_output_measured.csv"
    meas.to_csv(path, index=False, lineterminator="\n")
    out["measured_csv"] = path.name
    out["measured_hours"], out["period_hours"] = int(have.sum()), int(len(h))
    out["measured_first"], out["measured_last"] = f"{h.index[0]:%Y-%m-%d %H:%M}", f"{h.index[-1]:%Y-%m-%d %H:%M}"
    if np.isfinite(net).any():
        out["measured_capacity_factor"] = float(np.nanmean(net) / capacity_mw)
    notes.append("Times are the logger's clock, as the mast data check read it (often UTC, sometimes local time; the logger's "
                 "settings say which). Match them with the solar data's time zone before combining.")
    readme = folder / "hourly_output_README.txt"
    readme.write_text(_readme(out, site_name, climate_height_m, hub_m, alpha, scale, vane_offset_deg, other,
                              capacity_mw, p50_gwh, library), encoding="utf-8")
    out["readme"] = readme.name
    return out


def _readme(o: dict, site_name: str, top: float, hub: float, alpha: float, scale: float, offset: float,
            other: float, capacity: float, p50: float, library: str = "") -> str:
    lines = [f"Hourly wind farm output{': ' + site_name if site_name else ''}", "",
             f"[COMPLIANCE] {NOTICE if not library else NOTICE.replace('for a generic turbine', 'for a turbine of the library on their computer')}", "",
             "Files",
             "  hourly_output_typical_year.csv  8,760 hours (no 29 February) for hybrid design tools; its year's net energy "
             "is the P50 scaled to 8,760 hours." if o.get("typical_csv") else
             "  No typical year: " + "; ".join(n for n in o["notes"] if "calendar" in n),
             f"  hourly_output_measured.csv      every hour of the mast record, {o['measured_first']} to {o['measured_last']} "
             "(logger time); empty where the hour had too few valid records.", "",
             "Columns",
             "  wind_speed_hub_ms   wind at the mast, carried to the hub height (m/s)",
             "  direction_deg       direction the wind comes from, degrees from north (empty: none measured that hour)",
             "  gross_mw            the farm's output with no wakes, each turbine in its own wind",
             "  after_wake_mw       after the wakes of the other turbines",
             "  net_mw              after wakes and the other losses of the table of assumptions",
             f"  capacity_factor     net_mw over the installed {capacity:g} MW",
             "  source              (typical year) measured YYYY-MM, other year YYYY-MM (same hour, another year), "
             "hour-of-day mean (that month's mean day)" + (", or filled (no measurement: made from the long-term reference)" if o.get("filled_months") else ""), "",
             "How it was made",
             f"  Speeds: the records at {top:g} m averaged to hours (two thirds of an hour's records needed), carried to "
             f"{hub:g} m with shear exponent {alpha:.3f}, times the speed scale {scale:.3f} the annual energy rests on "
             "(the long-term correction, or the measured months balanced)"
             + (f", directions turned by {offset:+g} degrees (vane correction)" if offset else "") + ".",
             f"  Output: the layout's PyWake run, every 2 degrees and 0.5 m/s, then other losses x {other:.4f}.",
             f"  Calibration: every speed times {o['factor']:.4f} so that the typical year gives the P50 of {p50:.2f} GWh "
             "a year (scaled to 8,760 hours)." if o.get("typical_csv") else "  No calibration: no typical year.",
             "", "Notes"] + [f"  - {n}" for n in o["notes"] + o["cautions"]] + [
             "", ("The turbine is generic. A manufacturer's power curve, availability" if not library else f"The turbine is {library}, with the curve kept in that library. Availability") + " and grid limits change the hourly "
             "output: an independent assessment is needed before any financing decision.", ""]
    return "\n".join(lines)
