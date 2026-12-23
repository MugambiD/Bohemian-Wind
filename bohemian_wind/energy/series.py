"""A wind farm's output as a series of records, read from a file: what the loss, uncertainty and production tools work on.

The file is a table with one row a record: the program's own hourly_output_typical_year.csv and hourly_output_measured.csv
(energy/hourly.py), or any table with the same column names. Columns that are read, by name:

    after_wake_mw, gross_mw, net_mw      the farm's output, MW (at least one of them)
    wind_speed_hub_ms                    wind speed at the hub, m/s
    direction_deg                        direction the wind comes from, degrees from north
    temperature_c                        air temperature, degrees C
    month, day, hour                     or a time column (time_logger, time, timestamp)
    source                               where a filled hour came from

A file of 8,760 rows with no time at all is taken as a year from 1 January 00:00. An empty cell stays empty: a record
with no output counts neither as energy nor as calm.

[COMPLIANCE] A developer estimate stays one, however finely it is cut up: not an accredited or bankable assessment, and
not for financing decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import EnergyError
from .. import tables

HOURS_YEAR = 8760
OUTPUTS = {"after_wake_mw": "after wakes", "gross_mw": "gross", "net_mw": "net, after every loss"}
NAMES = {"ws": ("wind_speed_hub_ms", "ws", "wind_speed_ms", "wind_speed"), "wd": ("direction_deg", "wd", "wind_direction_deg", "direction"),
         "temp": ("temperature_c", "temp_c", "temperature"), "time": ("time_logger", "time", "timestamp", "datetime", "time_utc")}
MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


@dataclass
class Series:
    """One row a record. mw holds NaN where nothing is known; every other array may be missing (None)."""
    mw: np.ndarray
    step_h: float
    month: np.ndarray | None = None         # 1 to 12
    hour: np.ndarray | None = None          # 0 to 23, the hour the record starts in
    year: np.ndarray | None = None
    ws: np.ndarray | None = None
    wd: np.ndarray | None = None
    temp: np.ndarray | None = None
    column: str = "after_wake_mw"           # which output it is
    outputs: dict = field(default_factory=dict)     # every output column of the file
    source: np.ndarray | None = None
    name: str = ""

    @property
    def is_year(self) -> bool:
        """A whole year of 8,760 hours with no gap: its energy is a year's energy."""
        return len(self.mw) == HOURS_YEAR and abs(self.step_h - 1.0) < 1e-9 and bool(np.isfinite(self.mw).all())

    @property
    def gaps(self) -> str:
        """What is missing, in words; empty when every row holds an output."""
        n = int((~np.isfinite(self.mw)).sum())
        return "" if not n else f"{n:,} of the {len(self.mw):,} rows of {self.name} hold no output. Every energy here is of the other rows: no gap was filled."

    def mwh(self, mw=None) -> float:
        return float(np.nansum(self.mw if mw is None else mw) * self.step_h)


def _pick(head: list, names: tuple):
    return next((c for n in names for c in head if str(c).strip().lower() == n), None)


def read(path, column: str | None = None) -> Series:
    """The series of a file. column: the output to work on (default: after wakes, else gross, else net)."""
    p = Path(path)
    try:
        df = pd.read_csv(tables.source(p), encoding="utf-8-sig")
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise EnergyError(f"{p.name} could not be read as a table: {e}") from e
    df.columns = [str(c).strip().lower() for c in df.columns]
    if df.empty:
        raise EnergyError(f"{p.name} holds no records.")
    have = [c for c in OUTPUTS if c in df.columns]
    if not have:
        raise EnergyError(f"{p.name} has no column named {', '.join(OUTPUTS)}: the output of the farm in MW is needed.")
    if column is not None and column not in have:
        raise EnergyError(f"{p.name} has no column {column}. It has: {', '.join(have)}.")
    column = column or have[0]

    def numbers(c):
        if c is None:
            return None
        v = pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float)
        return np.where(np.isfinite(v), v, np.nan)
    outs = {c: numbers(c) for c in have}
    known = outs[column][np.isfinite(outs[column])]
    if known.size == 0 or known.min() < 0:
        raise EnergyError(f"{p.name} has a negative output, or none at all, in {column}.")
    month = hour = year = None
    step = 1.0
    tc = _pick(list(df.columns), NAMES["time"])
    if tc is not None:
        try:
            t = tables.times(df[tc], p.name)
        except tables.TableError as e:
            raise EnergyError(str(e)) from e
        if t.isna().any():
            raise EnergyError(f"{p.name} has a time that could not be read in the column {tc}.")
        month, hour, year = (t.dt.month.to_numpy(), t.dt.hour.to_numpy(), t.dt.year.to_numpy())
        if len(t) > 1:
            step = float(np.median(np.diff(t.to_numpy()).astype("timedelta64[s]").astype(float)) / 3600.0)
        if not step > 0:
            raise EnergyError(f"{p.name}: the times do not go forward.")
    elif {"month", "hour"} <= set(df.columns):
        month, hour = numbers("month").astype(int), numbers("hour").astype(int)
    elif len(df) == HOURS_YEAR:
        month = np.repeat(np.arange(1, 13), np.array(MONTH_DAYS) * 24)
        hour = np.tile(np.arange(24), 365)
    pick = lambda k: numbers(_pick(list(df.columns), NAMES[k]))  # noqa: E731
    return Series(mw=outs[column], step_h=step, month=month, hour=hour, year=year, ws=pick("ws"), wd=pick("wd"), temp=pick("temp"),
                  column=column, outputs=outs, source=df["source"].astype(str).to_numpy() if "source" in df.columns else None, name=p.name)


def farm_curve(ws, mw, width: float = 0.5) -> tuple:
    """(speeds, MW): the farm's own output against the wind speed, the mean of its records in bins of `width` m/s. It is
    what the file says of the farm (wakes averaged over the directions of each bin); a bin with no record is filled
    from its neighbours, and past the last measured bin the last value is kept."""
    ws, mw = np.asarray(ws, dtype=float), np.asarray(mw, dtype=float)
    ok = np.isfinite(ws) & np.isfinite(mw)
    if ok.any() and not (ws[ok].min() >= 0 and ws[ok].max() <= 100):
        raise EnergyError(f"The wind speeds run from {ws[ok].min():g} to {ws[ok].max():g}: they are no speeds in m/s.")
    if ok.sum() < 100:
        raise EnergyError("Fewer than 100 records hold both a wind speed and an output: no curve of the farm can be read from them.")
    b = np.round(ws[ok] / width).astype(int)
    n = np.bincount(b)
    v = np.bincount(b, weights=ws[ok])
    p = np.bincount(b, weights=mw[ok])
    use = n > 0
    speeds, power = v[use] / n[use], p[use] / n[use]
    if speeds[0] > 0:
        speeds, power = np.r_[0.0, speeds], np.r_[0.0 if speeds[0] > width else power[0], power]
    return speeds, power


def energy_against_speed(ws, mw, factors, cut_out: float = 25.0) -> np.ndarray:
    """The energy of the series when every wind speed is multiplied by each factor, over its energy as it is: the farm's
    own power function, read from its records. Above cut-out the turbines stand."""
    ws = np.asarray(ws, dtype=float)
    ok = np.isfinite(ws) & np.isfinite(np.asarray(mw, dtype=float))
    v, p = farm_curve(ws, mw)
    below = v <= cut_out
    v, p = v[below], p[below]
    base = None
    out = []
    for f in [1.0] + [float(x) for x in factors]:
        s = ws[ok] * f
        e = float(np.where(s > cut_out, 0.0, np.interp(s, v, p)).sum())
        if base is None:
            base = e
            if base <= 0:
                raise EnergyError("The series holds no energy.")
            continue
        out.append(e / base)
    return np.array(out)
