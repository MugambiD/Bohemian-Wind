"""What a turbine gives when it does not always run in its normal mode: a schedule of modes, storm stops and hot air,
worked out record by record from a time series of the wind at hub height.

1. Storm stops. Above the cut-out (10-minute mean) the turbine stops, and it starts again only when the wind has fallen to
   the re-cut-in. The wind between the two after a stop is lost, which a power curve alone does not show.
2. Schedule. Rules, read from the first to the last; the first that fits a record decides. A rule names a mode of the
   turbine (or a stop) and when it holds: hours of the day, months, wind directions, wind speeds, air temperatures. That
   is how quiet modes at night, or stops for bats and birds, are written down.
3. Hot air. The power is held below the highest power the maker allows at each air temperature; above the highest
   temperature (or below the lowest) the turbine stops.

Each loss is worked out on what the one before it left, so that the factors multiply, as in the table of losses of the
energy step. Every calendar month counts by its length, however many of its records are valid.

[COMPLIANCE] Calculated on the wind of one measured period and on the curves given; the turbine's real control uses
shorter means, gusts and component temperatures. For a permit or a contract the maker's own figures are needed.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

from . import TurbineError
from .definition import Turbine
from .density import at_density
from .energy import HOURS

STOP = "stop"
GAP_H = 1.0                   # after a longer gap in the record nothing is known: the turbine is taken to run again
LAPSE = 0.0065                # K/m
DAYS = np.array([31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31])


@dataclass(frozen=True)
class Rule:
    """When a mode is used. Empty limits do not limit. Hours and directions may run over midnight and over north."""
    name: str
    mode: str                                    # the name of a mode, or "stop"
    hours: tuple | None = None                   # (22.0, 6.0): from 22:00, up to but not including 06:00
    months: tuple = ()                           # (4, 5, 6)
    sector: tuple | None = None                  # (300.0, 30.0): clockwise from 300 to 30 degrees, both included
    ws: tuple | None = None                      # (lowest, highest) m/s at hub height, None for open; the lowest is included
    temp: tuple | None = None                    # (lowest, highest) degrees C, None for open; the lowest is included
    reason: str = ""

    def fits(self, hour, month, wd, ws, temp) -> np.ndarray:
        ok = np.ones(len(ws), bool)
        if self.hours:
            a, b = self.hours
            ok &= (hour >= a) & (hour < b) if a < b else (hour >= a) | (hour < b)
        if self.months:
            ok &= np.isin(month, self.months)
        if self.sector:
            a, b = self.sector[0] % 360.0, self.sector[1] % 360.0
            inside = (wd >= a) & (wd <= b) if a <= b else (wd >= a) | (wd <= b)
            ok &= inside & np.isfinite(wd)
        for lim, v in ((self.ws, ws), (self.temp, temp)):
            if lim:
                ok &= np.isfinite(v)
                ok &= (v >= lim[0]) if lim[0] is not None else True
                ok &= (v < lim[1]) if lim[1] is not None else True
        return ok

    def words(self) -> str:
        f = lambda lim, unit: (f"{lim[0]:g} to {lim[1]:g}" if None not in lim else f"from {lim[0]:g}" if lim[0] is not None else f"below {lim[1]:g}") + " " + unit  # noqa: E731
        said = [f"{int(self.hours[0]):02d}:{round(60 * (self.hours[0] % 1)):02d} to {int(self.hours[1]):02d}:{round(60 * (self.hours[1] % 1)):02d}" if self.hours else "",
                "months " + ", ".join(map(str, self.months)) if self.months else "", f"wind from {self.sector[0]:g} to {self.sector[1]:g} degrees" if self.sector else "",
                f(self.ws, "m/s") if self.ws else "", f(self.temp, "°C") if self.temp else ""]
        return "; ".join(x for x in said if x) or "always"


def read_schedule(path) -> list:
    """Rules from a CSV: name, mode, from_hour, to_hour, months, from_deg, to_deg, ws_min, ws_max, temp_min, temp_max, reason.
    Only name and mode are needed; an empty cell sets no limit; months as "4;5;6" or "4-9"."""
    text = Path(path).read_text("utf-8-sig")
    delim = ";" if text.splitlines() and text.splitlines()[0].count(";") > text.splitlines()[0].count(",") else ","
    known = ("name", "mode", "from_hour", "to_hour", "months", "from_deg", "to_deg", "ws_min", "ws_max", "temp_min", "temp_max", "reason")
    rules = []
    for i, row in enumerate(csv.DictReader(text.splitlines(), delimiter=delim), 2):
        row = {str(k or "").strip().lower(): (v or "").strip() for k, v in row.items() if not isinstance(v, list)}
        odd = [k for k in row if k and k not in known]
        if odd:
            raise TurbineError(f"The schedule has a column that is not known: {odd[0]!r}. The columns are: {', '.join(known)}.")
        if not any(row.values()):
            continue
        if not row.get("mode"):
            raise TurbineError(f"Row {i} of the schedule names no mode: write a mode of the turbine, or stop.")

        def num(k, lo, hi):
            v = row.get(k)
            if not v:
                return None
            m = re.fullmatch(r"(\d{1,2}):(\d{2})", v) if "hour" in k else None
            try:
                x = int(m[1]) + int(m[2]) / 60.0 if m else float(v)
            except ValueError:
                raise TurbineError(f"Row {i} of the schedule: {k} must be a number, not {v!r}.") from None
            if not lo <= x <= hi:
                raise TurbineError(f"Row {i} of the schedule: {k} is {x:g}, outside {lo:g} to {hi:g}.")
            return x

        def pair(a, b, lo, hi, both=False):
            x, y = num(a, lo, hi), num(b, lo, hi)
            if both and (x is None) != (y is None):
                raise TurbineError(f"Row {i} of the schedule gives only one of {a} and {b}.")
            return None if x is None and y is None else (x, y)
        months = []
        for part in re.split(r"[;,\s]+", row.get("months") or ""):
            m = re.fullmatch(r"(\d{1,2})(?:-(\d{1,2}))?", part)
            if part and not m:
                raise TurbineError(f"Row {i} of the schedule: the months {row['months']!r} are not understood; write 4;5;6 or 4-9.")
            if m:
                a, b = int(m[1]), int(m[2] or m[1])
                if not (1 <= a <= 12 and 1 <= b <= 12):
                    raise TurbineError(f"Row {i} of the schedule: a month is not between 1 and 12.")
                months += list(range(a, b + 1)) if a <= b else list(range(a, 13)) + list(range(1, b + 1))
        hours = pair("from_hour", "to_hour", 0, 24, True)
        if hours and hours[0] == hours[1]:
            hours = None
        rules.append(Rule(row.get("name") or f"Rule {i - 1}", row["mode"], hours, tuple(sorted(set(months))), pair("from_deg", "to_deg", 0, 360, True),
                          pair("ws_min", "ws_max", 0, 60), pair("temp_min", "temp_max", -60, 70), row.get("reason") or ""))
    if not rules:
        raise TurbineError("The schedule holds no rule.")
    return rules


def storm_stops(ws: np.ndarray, hours_since: np.ndarray, cut_out: float, recut_in: float | None) -> np.ndarray:
    """Whether the turbine stands still because of a storm at each record. hours_since: hours from the record before (by the
    clock), so that a gap in the record is seen."""
    ws = np.asarray(ws, float)
    back = cut_out if recut_in is None else recut_in
    say = np.full(len(ws), np.nan)
    say[ws <= back] = 0.0
    valid = np.isfinite(ws)
    seen = pd.Series(np.where(valid, np.cumsum(hours_since), np.nan)).ffill().shift(1)     # the time of the last valid record
    gap = np.cumsum(hours_since) - seen.to_numpy()
    say[valid & (gap > GAP_H + 1e-9) & (ws <= cut_out)] = 0.0
    say[ws > cut_out] = 1.0
    return pd.Series(say).ffill().fillna(0.0).to_numpy().astype(bool) & valid


def month_weights(index: pd.DatetimeIndex, valid: np.ndarray) -> tuple:
    """(hours a year each valid record stands for, calendar months covered): every calendar month counts by its length."""
    m = index.month.to_numpy() - 1
    n = np.bincount(m[valid], minlength=12)
    have = n > 0
    if not have.any():
        raise TurbineError("The time series holds no valid wind speed.")
    share = np.where(have, DAYS, 0.0)
    per = np.where(have, share / share.sum() * HOURS / np.maximum(n, 1), 0.0)
    return np.where(valid, per[m], 0.0), int(have.sum())


def simulate(t: Turbine, series: pd.DataFrame, rho: float, rules: list | None = None, method: str = "iec", clock_offset_h: float = 0.0,
             temp_above_sensor_m: float = 0.0) -> dict:
    """series: a time index with "ws" (hub height, m/s) and, where known, "wd" (degrees) and "temp" (degrees C).
    clock_offset_h: added to the record's clock to give the local time of the schedule. temp_above_sensor_m: how far the hub
    stands above the thermometer; the air is taken 6.5 °C a kilometre colder."""
    s = series.sort_index()
    if s.index.has_duplicates:
        s = s[~s.index.duplicated()]
    ws = pd.to_numeric(s["ws"], errors="coerce").to_numpy(float)
    ws = np.where(ws < 0, np.nan, ws)
    wd = pd.to_numeric(s["wd"], errors="coerce").to_numpy(float) if "wd" in s else np.full(len(s), np.nan)
    temp = pd.to_numeric(s["temp"], errors="coerce").to_numpy(float) - LAPSE * temp_above_sensor_m if "temp" in s else np.full(len(s), np.nan)
    ok = np.isfinite(ws)
    w, months = month_weights(s.index, ok)
    step = np.r_[0.0, np.diff(s.index.values).astype("timedelta64[s]").astype(float) / 3600.0]
    local = s.index + pd.Timedelta(hours=clock_offset_h)
    hour, month = local.hour.to_numpy() + local.minute.to_numpy() / 60.0, local.month.to_numpy()
    v = np.nan_to_num(ws, nan=0.0)
    energy = lambda p: float((p * w).sum() / 1000.0)  # noqa: E731  (kW x hours -> MWh)
    curves, power, stopped = {}, {}, {}
    for m in t.modes:
        c = curves[m.name] = at_density(t, rho, m.name, method)
        stopped[m.name] = storm_stops(ws, step, c.cut_out, m.recut_in)
        power[m.name] = np.where(ok & ~stopped[m.name], c.power(v), 0.0)
    normal = t.mode()
    ideal = np.where(ok, curves[normal.name].power(v), 0.0)
    e0 = energy(ideal)
    if e0 <= 0:
        raise TurbineError("The turbine gives no energy in this wind.")
    losses, notes = [], []
    now, e_now = power[normal.name], energy(power[normal.name])

    def add(item, before, after, hours, basis, replaces=""):
        losses.append({"group": "Calculated from the time series", "item": item, "pct": 100.0 * (1.0 - after / before) if before > 0 else 0.0, "basis": basis, "kind": "calculated",
                       "mwh": before - after, "pct_of_normal": 100.0 * (before - after) / e0, "hours": hours, "replaces": replaces})
    lost = stopped[normal.name] & (ideal > 0)
    storm = ok & (ws > curves[normal.name].cut_out)
    if normal.recut_in is None:
        notes.append("The re-cut-in wind speed is not known: the turbine was taken to start again as soon as the wind is at the cut-out, which leaves out the loss after a storm.")
    add("Waiting for the wind to fall after a storm stop", e0, e_now, float(w[lost].sum()),
        f"cut-out {curves[normal.name].cut_out:g} m/s, " + ("re-cut-in not known" if normal.recut_in is None else f"re-cut-in {normal.recut_in:g} m/s")
        + f"; above the cut-out {w[storm].sum():.0f} hours a year, which the power curve already leaves out")
    rules = list(rules or [])
    taken = np.zeros(len(s), bool)
    cap = np.full(len(s), t.rated_kw)
    for r in rules:
        if r.mode.strip().lower() != STOP:
            t.mode(r.mode)                                         # an unknown mode is said at once
        if r.sector and not np.isfinite(wd).any():
            raise TurbineError(f"The rule {r.name!r} needs the wind direction, and the time series has none.")
        if r.temp and not np.isfinite(temp).any():
            raise TurbineError(f"The rule {r.name!r} needs the air temperature, and the time series has none.")
        hit = ok & ~taken & r.fits(hour, month, wd, v, temp)
        taken |= hit
        name = None if r.mode.strip().lower() == STOP else t.mode(r.mode).name
        after = np.where(hit, 0.0 if name is None else power[name], now)
        e_after = energy(after)
        blind = ok & ~np.isfinite(wd) if r.sector else np.zeros(len(s), bool)
        add(f"{'Stop' if name is None else 'Mode ' + name}: {r.name}", e_now, e_after, float(w[hit].sum()),
            r.words() + (f"; {r.reason}" if r.reason else "") + (f"; {100 * blind.sum() / ok.sum():.1f} % of the records have no direction and were left in the normal mode" if blind.any() else ""),
            "Operational curtailment")
        now, e_now = after, e_after
    lim = t.temperature
    if lim.derating or lim.max_c is not None or lim.min_c is not None:
        known = ok & np.isfinite(temp)
        if known.any():
            tk = np.where(known, temp, 0.0)
            if lim.derating:
                cap = np.where(known, np.interp(tk, [r[0] for r in lim.derating], [r[1] for r in lim.derating]) / 100.0 * t.rated_kw, cap)
            off = known & ((tk > lim.max_c if lim.max_c is not None else False) | (tk < lim.min_c if lim.min_c is not None else False))
            after = np.where(off, 0.0, np.minimum(now, cap))
            e_after = energy(after)
            add("Power held back or stopped by air temperature", e_now, e_after, float(w[after < now - 1e-9].sum()),
                f"the maker's table against the measured temperature, {np.nanmin(temp[known]):.1f} to {np.nanmax(temp[known]):.1f} °C at hub height; "
                f"{100 * known.sum() / ok.sum():.0f} % of the records have a temperature", "part of Degradation, soiling, temperature and altitude derating")
            now, e_now = after, e_after
        else:
            notes.append("The turbine has temperature limits, but the time series has no temperature: that loss is not known, which does not mean it is nil.")
    else:
        notes.append("The turbine's temperature limits are not in its definition: a loss in hot air is not known, which does not mean it is nil.")
    if months < 12:
        notes.append(f"The time series covers {months} of the twelve calendar months: the figures stand for those months, not for a year.")
    if step[1:].size and np.median(step[1:]) > 0.5:
        notes.append("The records are longer than ten minutes: short storms are averaged away, and the loss after a storm stop comes out too small.")
    by_mode = [{"mode": m.name, "kind": m.kind, "mwh": energy(power[m.name]), "against_normal_pct": 100.0 * (energy(power[m.name]) / energy(power[normal.name]) - 1.0),
                "highest_kw": float(curves[m.name].power_kw.max()), "how": curves[m.name].how} for m in t.modes]
    return {"normal_mwh": e0, "final_mwh": e_now, "losses": losses, "by_mode": by_mode, "months": months, "records": int(ok.sum()), "valid_pct": 100.0 * ok.sum() / len(s),
            "total_loss_pct": 100.0 * (1.0 - e_now / e0), "capacity_factor": e_now * 1000.0 / (t.rated_kw * HOURS), "notes": notes, "rho": float(rho),
            "power_kw": pd.Series(np.where(ok, now, np.nan), index=s.index), "mean_ws": float((np.nan_to_num(ws) * w).sum() / w.sum())}
