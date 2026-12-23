"""A mast's checked time series, as the turbine tools take it: wind speeds, standard deviations and gusts by height, the
direction and the air temperature. Reads the file the mast data check leaves in its run folder (timeseries_by_height.csv
or timeseries_with_flags.csv), or a CSV with a time column and columns named ws_80m, sd_80m, gust_80m, wd_78m, temp_5m.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

from . import TurbineError
from .. import tables

_NUM = r"(\d+(?:\.\d+)?)"
_KINDS = {"ws": rf"(?i)ws_{_NUM}m(?:_combined)?", "sd": rf"(?i)(?:sd|std|ws_sd)_{_NUM}m(?:_combined)?", "gust": rf"(?i)(?:gust|max|ws_max)_{_NUM}m(?:_combined)?",
          "wd": rf"(?i)wd_{_NUM}m(?:_combined)?", "temp": rf"(?i)(?:temp(?:erature)?|t|\w+_t)_{_NUM}_?m"}


@dataclass
class Record:
    """What a file holds. ws, sd, gust: {height: series}; wd: the vane nearest the top, its gaps filled from the others."""
    ws: dict
    sd: dict = field(default_factory=dict)
    gust: dict = field(default_factory=dict)
    wd: pd.Series | None = None
    temp: pd.Series | None = None
    temp_m: float | None = None
    file: str = ""

    @property
    def top(self) -> float:
        return max(self.ws)

    def nearest(self, height: float | None) -> float:
        """The measured height nearest to the one asked for; the highest when none is asked for."""
        return self.top if height is None else min(self.ws, key=lambda h: abs(h - height))


def read(path) -> Record:
    path = Path(path)
    try:
        df = pd.read_csv(tables.source(path), index_col=0, low_memory=False)
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise TurbineError(f"{path.name} could not be read as a time series: {e}.") from None
    try:
        df.index = pd.DatetimeIndex(tables.times(df.index, path.name))
    except tables.TableError as e:
        raise TurbineError(str(e)) from None
    df = df[df.index.notna()].sort_index()
    df = df[~df.index.duplicated(keep="first")]
    if len(df) < 2:
        raise TurbineError(f"{path.name} holds no times in its first column.")
    got: dict = {k: {} for k in _KINDS}
    for c in df.columns:
        name = str(c).strip()
        for k, pattern in _KINDS.items():
            m = re.fullmatch(pattern, name)
            if m and not name.lower().startswith("valid"):
                got[k].setdefault(float(m.group(1)), pd.to_numeric(df[c], errors="coerce"))
                break
    if not got["ws"]:
        raise TurbineError(f"{path.name} has no wind speed column named like ws_80m. The mast data check leaves timeseries_by_height.csv in its run folder.")
    ws = {h: s.where((s >= 0) & (s < 75)) for h, s in got["ws"].items() if s.notna().any()}
    if not ws:
        raise TurbineError(f"{path.name} holds no valid wind speed.")
    top, wd = max(ws), None
    for h in sorted(got["wd"], key=lambda z: abs(z - top)):
        s = got["wd"][h].where((got["wd"][h] >= 0) & (got["wd"][h] <= 360)) % 360.0
        wd = s if wd is None else wd.fillna(s)
    temp_m = max((h for h, s in got["temp"].items() if s.notna().any()), default=None)
    temp = None if temp_m is None else got["temp"][temp_m].where((got["temp"][temp_m] > -60) & (got["temp"][temp_m] < 65))
    return Record(ws, {h: s.where((s >= 0) & (s < 30)) for h, s in got["sd"].items()}, {h: s.where((s > 0) & (s < 110)) for h, s in got["gust"].items()}, wd, temp, temp_m, path.name)


def exponent(r: Record) -> float | None:
    """The power-law exponent from the mean wind at the top and at the nearest height at least 15 % lower."""
    low = max((h for h in r.ws if r.top / h >= 1.15), default=None)
    if low is None:
        return None
    a, b = r.ws[r.top], r.ws[low]
    ok = a.notna() & b.notna() & (a >= 3.0) & (b > 0)
    return None if int(ok.sum()) < 500 else float(np.log(a[ok].mean() / b[ok].mean()) / math.log(r.top / low))
