"""Reading long-term references as users have them, hour by hour, and fetching the one that needs no account.

What is read, by what is in the file and never by its name alone
- ERA5 and ERA5-Land from the Copernicus Climate Data Store: the point time series as CSV or netCDF, in the zip it comes in
  or taken out of it, and the older netCDF files of "single levels", packed numbers and the split between final and preliminary
  data (expver) included. Wind from u and v at 100 m where the file has it, else at 10 m; temperature and pressure too.
- NASA POWER (MERRA-2): hourly or daily, JSON or CSV, in UTC or in its "local solar time", which is UTC plus the longitude over 15,
  rounded to whole hours. (POWER writes local solar time unless it is asked for UTC. It is put back to UTC here.)
- A second mast: timeseries_by_height.csv of a mast data run, any height.
- A table of your own: a time column and a wind speed, or u and v; a direction where there is one.

All of it ends as one table in UTC with ws, wd and, where known, t2m_c and ps_kpa, and with the source, licence and credit it must be
shown with. A file with several points gives the one nearest the mast when the mast's position is known, and says which; without a
position it is refused. Doubtful files are refused with the reason: a reference that is read wrongly does more harm than none.

Fetching: NASA POWER hourly (about 0.3 MB and a second for each year at one point), only when asked. ERA5 is not fetched. The one open copy
that needs no account and can be read with free tools (NSF NCAR's, on Amazon) keeps each hour's whole map together: one month at one point
took 117 MB and 23 seconds on 23 December 2026, so twenty years would take 28 GB. ERA5_HOW says how to get it from Copernicus.

[COMPLIANCE] References are model data or another mast's data. How far one fits a site is judged in longterm/reference_check.py.
"""
from __future__ import annotations

import io
import json
import re
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .. import paths, stopping, tables
from . import SPEED_NAMES, TIME_NAMES, checked_speed, checked_speed_or_component, mcp, one_record_per_time, parsed_times, power_url

ERA5_CREDIT = ("Copernicus Climate Change Service (2025): ERA5 hourly time-series data on single levels from 1940 to present. Climate Data Store. "
               "DOI 10.24381/1cf1ad76. Contains Copernicus Climate Change Service information; neither the European Commission nor ECMWF is responsible for its use.")
LAND_CREDIT = ("Copernicus Climate Change Service (2025): ERA5-Land hourly time-series data from 1950 to present. Climate Data Store. DOI 10.24381/ee82e357. "
               "Contains Copernicus Climate Change Service information; neither the European Commission nor ECMWF is responsible for its use.")
POWER_CREDIT = "NASA Langley Research Center POWER Project: MERRA-2 wind speed and direction at 50 m."
CC_BY, PUBLIC, OWN = "CC BY 4.0", "public domain (NASA)", "yours to check: the file does not say"
ERA5_HOW = ("ERA5 for a point, free, with an account at Copernicus: open cds.climate.copernicus.eu and register. Find the dataset 'ERA5 hourly time-series data on single "
            "levels from 1940 to present'. Under Download choose '100m u-component of wind' and '100m v-component of wind', the position of the mast, the last "
            "twenty years or more up to the end of the campaign, and CSV. Accept the licence (CC BY 4.0) and submit. Give the zip here as it comes.")
PAIRS = (("u100", "v100", 100.0), ("100u", "100v", 100.0), ("var_100u", "var_100v", 100.0), ("100m_u_component_of_wind", "100m_v_component_of_wind", 100.0),
         ("u10", "v10", 10.0), ("10u", "10v", 10.0), ("var_10u", "var_10v", 10.0), ("10m_u_component_of_wind", "10m_v_component_of_wind", 10.0), ("u", "v", None))
DIRECTIONS = ("wind_direction_100m", "wd100", "wd100m", "wd50m", "wind_direction_50m", "wind_direction", "winddirection", "wind_direction_10m", "wd", "wdir", "direction", "dir")
SPEEDS = tuple(dict.fromkeys((*SPEED_NAMES[:5], "wind_speed_50m", *SPEED_NAMES[5:], "wind_speed_10m")))
T2M, SP = ("t2m", "2t", "2m_temperature", "temperature_2m"), ("sp", "surface_pressure", "ps")
LATS, LONS = ("latitude", "lat"), ("longitude", "lon", "long", "lng")
FAR_POINT_KM = 60.0            # a grid point this far from the mast is not the mast's cell
MIN_ROWS = 60


@dataclass
class Reference:
    """One reference, ready to set against a mast. table: ws, wd (and t2m_c, ps_kpa) by time in UTC."""
    name: str
    table: pd.DataFrame
    kind: str
    licence: str
    credit: str
    height_m: float | None = None
    lat: float | None = None
    lon: float | None = None
    elevation_m: float | None = None
    file: str = ""
    notes: list = field(default_factory=list)
    day_offset_h: float = 0.0       # daily values of days that begin at local midnight: how far that is ahead of UTC

    @property
    def step_h(self) -> float:
        return mcp.step_of(self.table.index)

    def site(self) -> dict:
        return {"lat": self.lat, "lon": self.lon, "elevation_m": self.elevation_m}

    def describe(self) -> dict:
        t = self.table.index
        return {"name": self.name, "kind": self.kind, "file": self.file, "first": f"{t[0]:%Y-%m-%d %H:%M}", "last": f"{t[-1]:%Y-%m-%d %H:%M}", "step_h": self.step_h, "values": len(t),
                "height_m": self.height_m, "lat": self.lat, "lon": self.lon, "elevation_m": self.elevation_m, "direction": bool(self.table["wd"].notna().any()),
                "licence": self.licence, "credit": self.credit, "notes": self.notes}


def _speed_direction(u, v) -> tuple:
    """Speed, and the direction the wind comes from: u blows to the east, v to the north."""
    u, v = np.asarray(u, dtype=float), np.asarray(v, dtype=float)
    return np.hypot(u, v), np.degrees(np.arctan2(-u, -v)) % 360.0


def _made(name, kind, licence, credit, t, cols: dict, notes, file, **kw) -> Reference:
    """Every reader ends here: one value a time step, in order, speeds that can be wind speeds."""
    f = pd.DataFrame(cols, index=pd.DatetimeIndex(t))
    f = f[f.index.notna()]
    f["ws"] = checked_speed(f["ws"], file, "wind speed")
    wind = f[["ws"] + (["wd"] if "wd" in f else [])]
    if "wd" in f:
        wind = wind.assign(wd=wind["wd"].where((wind["wd"] >= 0) & (wind["wd"] <= 360)))
    known = wind.dropna(subset=["ws"])
    one = one_record_per_time(known.fillna({"wd": -1.0}) if "wd" in f else known, file)
    out = f[~f.index.duplicated(keep="first")].reindex(one.index)
    out["ws"], out["wd"] = one["ws"], one["wd"].where(one["wd"] >= 0) if "wd" in one else np.nan
    if len(out) < MIN_ROWS:
        raise ValueError(f"{file} holds {len(out)} usable values: too few for a reference")
    return Reference(name, out, kind, licence, credit, file=file, notes=[n for n in notes if n], **kw)


# ---------- tables ----------

def _columns(df: pd.DataFrame) -> dict:
    return {str(c).strip().lower(): c for c in df.columns}


def _first(names, cols):
    return next((cols[n] for n in names if n in cols), None)


def _one_point(lat: np.ndarray, lon: np.ndarray, near, file: str) -> tuple:
    """(rows to keep, lat, lon, note): the only point of a table, or the one nearest the mast."""
    pts = np.unique(np.column_stack([np.round(lat, 4), np.round(lon, 4)]), axis=0)
    pts = pts[np.isfinite(pts).all(axis=1)]
    if len(pts) == 0:
        return np.ones(len(lat), dtype=bool), None, None, ""
    note = ""
    if len(pts) > 1:
        if not near:
            raise ValueError(f"{file} holds {len(pts)} locations. A reference is the wind at one point: give the position of the mast, and the nearest is taken, or a file with one point")
        i = _nearest(pts[:, 0], pts[:, 1], near)
        note = f"The file holds {len(pts)} points; the one nearest the mast is used ({pts[i][0]:g}, {pts[i][1]:g})."
        pts = pts[[i]]
    la, lo = float(pts[0][0]), float(pts[0][1])
    return (np.abs(lat - la) < 6e-5) & (np.abs(lon - lo) < 6e-5), la, lo, note


def _nearest(lat, lon, near) -> int:
    from .reference_check import distance_km  # noqa: PLC0415
    return int(np.argmin([distance_km(near[0], near[1], a, b) for a, b in zip(lat, lon)]))


def _era5_kind(height: float | None, lat, lon, hint: str) -> tuple:
    """(name, credit, note). 100 m wind exists in ERA5 only. A 10 m file is ERA5-Land when it says so or when its point stands
    on the 0.1 degree grid and not on ERA5's 0.25 degree one; where the point stands on both, the file cannot tell."""
    on = lambda v, g: v is None or abs(v / g - round(v / g)) < 1e-3  # noqa: E731
    if height == 100.0:
        return "ERA5 at 100 m", ERA5_CREDIT, ""
    if "land" in hint.lower() or (lat is not None and not (on(lat, 0.25) and on(lon, 0.25)) and on(lat, 0.1) and on(lon, 0.1)):
        return "ERA5-Land at 10 m", LAND_CREDIT, "ERA5-Land has wind at 10 m only: it says little about the hours of the day and the shear at mast height."
    if lat is not None and on(lat, 0.1) and on(lon, 0.1):
        return "ERA5 or ERA5-Land at 10 m", ERA5_CREDIT, "The file does not say whether it is ERA5 or ERA5-Land: credit the one you downloaded. Both have this point."
    return "ERA5 at 10 m", ERA5_CREDIT, "The wind at 100 m follows a mast better than that at 10 m: choose the 100 m components if you download again."


def _read_table(raw: bytes, file: str, near, height_m, column, utc_offset_h, hint: str) -> Reference:
    if b"-BEGIN HEADER-" in raw[:4000]:
        return _power_csv(raw.decode("utf-8-sig", errors="replace"), file)
    from . import open_meteo  # noqa: PLC0415
    meteo = ""
    try:
        text = tables.plain(raw, file)
        if open_meteo.is_one(text):
            df, meteo = open_meteo.frame(text, file)
        else:
            df = pd.read_csv(io.StringIO(text), comment="#", sep=None, engine="python") if text[:4000].count(",") < 2 else pd.read_csv(io.StringIO(text), comment="#")
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"{file} could not be read as a table ({e})") from e
    cols = _columns(df)
    heights = {float(m.group(1)): c for c in df.columns if (m := re.fullmatch(r"ws_([\d.]+)m", str(c)))}
    if heights and not column:
        return _second_mast(df, heights, file, height_m, utc_offset_h)
    tcol = _first(TIME_NAMES, cols)
    if tcol is None:
        raise ValueError(f"{file} has no time column (looked for: {', '.join(TIME_NAMES)}). Its columns are: {', '.join(map(str, df.columns[:12]))}")
    t = pd.DatetimeIndex(parsed_times(df[tcol], file)) - pd.Timedelta(hours=float(utc_offset_h or 0.0))
    lat = lon = None
    note = ""
    la, lo = _first(LATS, cols), _first(LONS, cols)
    if la is not None and lo is not None:
        keep, lat, lon, note = _one_point(pd.to_numeric(df[la], errors="coerce").to_numpy(dtype=float), pd.to_numeric(df[lo], errors="coerce").to_numpy(dtype=float), near, file)
        df, t = df[keep], t[keep]
    pairs = [(cols[a], cols[b], h) for a, b, h in PAIRS if a in cols and b in cols]
    if height_m:
        pairs = [p for p in pairs if p[2] == float(height_m)] or pairs
    out, kw = {}, {"lat": lat, "lon": lon}
    if column:
        if str(column).strip().lower() not in cols:
            raise ValueError(f"{file} has no column '{column}'. Its columns are: {', '.join(map(str, df.columns[:12]))}")
        pairs = []
    if pairs:
        u, v = (checked_speed_or_component(df[c], file, f"component {c}") for c in pairs[0][:2])
        out["ws"], out["wd"] = _speed_direction(u, v)
        kw["height_m"] = pairs[0][2]
        copernicus = kw["height_m"] is not None and str(tcol).lower() in ("valid_time", "time")
    else:
        s = cols[str(column).strip().lower()] if column else _first(SPEEDS, cols)
        if s is None:
            raise ValueError(f"{file} has neither a wind speed column nor the two wind components (u100 and v100). Name the column that holds the wind speed. Its columns are: {', '.join(map(str, df.columns[:12]))}")
        d = _first(DIRECTIONS, cols)
        out["ws"] = pd.to_numeric(df[s], errors="coerce").where(lambda x: x > -900).to_numpy(dtype=float)
        if d is not None:
            out["wd"] = pd.to_numeric(df[d], errors="coerce").to_numpy(dtype=float)
        m = re.search(r"(\d{2,3})\s*m?$", str(s))
        kw["height_m"] = float(m.group(1)) if m else height_m
        copernicus = False
        note = " ".join(x for x in (note, f"Wind speed from the column {s}" + (f", direction from {d}." if d is not None else "; no direction column was found.")) if x)
    for key, names, turn in (("t2m_c", T2M, lambda x: np.where(x > 150, x - 273.15, x)), ("ps_kpa", SP, lambda x: np.where(x > 2000, x / 1000.0, x))):
        c = _first(names, cols)
        if c is not None:
            out[key] = turn(pd.to_numeric(df[c], errors="coerce").to_numpy(dtype=float))
    if copernicus:
        name, credit, said = _era5_kind(kw["height_m"], lat, lon, hint)
        return _made(name, "ERA5 point file (Copernicus)", CC_BY, credit, t, out, [note, said, _late(t)], file, **kw)
    if meteo:
        return _made(Path(file).stem, "Open-Meteo point file", CC_BY, open_meteo.CREDIT, t, out, [note, meteo, _late(t)], file, **kw)
    return _made(Path(file).stem, "table", OWN, "", t, out, [note, "The times are read as UTC." if not utc_offset_h else f"The times are read as UTC{utc_offset_h:+g} h."], file, **kw)


def _late(t) -> str:
    """The last three months of ERA5 are preliminary (ERA5T)."""
    last = pd.Timestamp(np.max(np.asarray(t[~pd.isna(t)])))
    return "Its last months may still be the preliminary ERA5T, which Copernicus replaces after two to three months." if (pd.Timestamp(date.today()) - last).days < 92 else ""


def _second_mast(df: pd.DataFrame, heights: dict, file: str, height_m, utc_offset_h) -> Reference:
    h = max(heights) if not height_m else min(heights, key=lambda z: abs(z - float(height_m)))
    if height_m and abs(h - float(height_m)) > 0.6:
        raise ValueError(f"{file} has no wind speed at {float(height_m):g} m. Its heights are: {', '.join(f'{z:g}' for z in sorted(heights))} m")
    t = pd.DatetimeIndex(pd.to_datetime(df.iloc[:, 0], errors="coerce"))
    vanes = {float(m.group(1)): c for c in df.columns if (m := re.fullmatch(r"wd_([\d.]+)m", str(c)))}
    ok = t.notna()
    wd = pd.Series(pd.to_numeric(df[vanes[min(vanes, key=lambda z: abs(z - h))]], errors="coerce").to_numpy()[ok], t[ok]) if vanes else None
    f = mcp.average(pd.Series(pd.to_numeric(df[heights[h]], errors="coerce").to_numpy()[ok], t[ok]), wd, 1.0, float(utc_offset_h or 0.0)).dropna(subset=["ws"])
    return _made(f"{Path(file).stem} at {h:g} m", "second mast", OWN, "", f.index, {"ws": f["ws"].to_numpy(), "wd": f["wd"].to_numpy()},
                 [f"Hourly means of the records at {h:g} m, from a clock taken as UTC{float(utc_offset_h or 0.0):+g} h. A mast measures for years at best: check that its instruments never changed."], file, height_m=h)


# ---------- NASA POWER ----------

def _power_made(ws: dict, t, file, lat, lon, elevation, step, solar: bool, versions: str = "") -> Reference:
    if solar and step == "hourly":
        t = t - pd.Timedelta(hours=round(lon / 15.0))
    cols = {"ws": np.where(np.asarray(ws["WS50M"], dtype=float) > -900, ws["WS50M"], np.nan)}
    for key, name in (("wd", "WD50M"), ("t2m_c", "T2M"), ("ps_kpa", "PS")):
        if name in ws:
            cols[key] = np.where(np.asarray(ws[name], dtype=float) > -900, ws[name], np.nan)
    notes = [f"Local solar time in the file: moved by {-round(lon / 15.0):+d} hours to UTC." if solar and step == "hourly" else
             "Daily means of local days: the mast's days are cut the same way." if solar else "", "The latest weeks of NASA POWER come from another model (GEOS-IT)." if _late(t) else "", versions]
    return _made("MERRA-2 at 50 m (NASA POWER)", f"NASA POWER {step}", PUBLIC, POWER_CREDIT, t, cols, notes, file, height_m=50.0, lat=lat, lon=lon, elevation_m=elevation,
                 day_offset_h=float(round(lon / 15.0)) if solar and step == "daily" else 0.0)


def _power_json(j: dict, file: str) -> Reference:
    try:
        p = j["properties"]["parameter"]
        lon, lat, *z = [float(v) for v in j["geometry"]["coordinates"]]
        keys = list(p["WS50M"])
    except (KeyError, TypeError, ValueError) as e:
        raise ValueError(f"{file} is not a NASA POWER file with WS50M, the wind speed at 50 m") from e
    n = len(keys[0]) if keys else 0
    if n not in (8, 10):
        raise ValueError(f"{file} holds monthly values. The methods here learn hour by hour or day by day: download the hourly series")
    t = pd.to_datetime(pd.Index(keys), format="%Y%m%d%H" if n == 10 else "%Y%m%d")
    solar = str((j.get("header") or {}).get("time_standard", "LST")).upper() != "UTC"
    return _power_made({k: [float(v.get(q, -999.0)) for q in keys] for k, v in p.items()}, t, file, lat, lon, z[0] if z else None, "hourly" if n == 10 else "daily", solar)


def _power_csv(text: str, file: str) -> Reference:
    head, _, body = text.partition("-END HEADER-")
    df = pd.read_csv(io.StringIO(body.lstrip("\r\n")))
    where = re.search(r"Latitude\s+(-?[\d.]+)\s+Longitude\s+(-?[\d.]+)", head, re.I)
    z = re.search(r"region\s*=\s*(-?[\d.]+)\s*met", head, re.I)
    if "WS50M" not in df or not where or not {"YEAR", "MO", "DY"} <= set(df.columns):
        raise ValueError(f"{file} is not a NASA POWER hourly or daily file with WS50M, the wind speed at 50 m")
    hourly = "HR" in df
    t = pd.to_datetime(dict(year=df["YEAR"], month=df["MO"], day=df["DY"], hour=df["HR"] if hourly else 0))
    return _power_made({c: df[c].to_numpy(dtype=float) for c in df.columns if c in ("WS50M", "WD50M", "T2M", "PS")}, pd.DatetimeIndex(t), file, float(where.group(1)),
                       float(where.group(2)), float(z.group(1)) if z else None, "hourly" if hourly else "daily", " in UTC" not in head)


@stopping.patient
def fetch_power(lat: float, lon: float, first_year: int, last_year: int, dest, log=lambda m: None, timeout: float = 120.0, today: date | None = None) -> Reference:
    """NASA POWER hourly (MERRA-2 at 50 m, UTC), a file for every year in dest. Years already there are not asked for again, so a
    download that broke off goes on where it stopped; the current year is asked for each time. Needs the internet; no account."""
    today = today or date.today()
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("The position of the mast is needed to download a reference.")
    first_year, last_year = max(2001, int(first_year)), min(today.year, int(last_year))
    if first_year > last_year:
        raise ValueError("NASA POWER's hourly wind starts in 2001: choose later years.")
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    tables, last = [], None
    for y in range(first_year, last_year + 1):
        path = dest / f"power_hourly_{lat:.4f}_{lon:.4f}_{y}.json"
        got = None
        if path.is_file() and y < today.year:
            try:
                got = _power_json(json.loads(path.read_text(encoding="utf-8")), path.name)
            except ValueError:
                got = None                                                       # a broken or half-written file: ask again
            if got is not None and got.table.index[-1] < pd.Timestamp(y, 12, 31) and date.fromtimestamp(path.stat().st_mtime) < date(y + 1, 4, 1):
                got = None                                                       # fetched while its last weeks were not out yet
        if got is None:
            end = f"{y}1231" if y < today.year else f"{today:%Y%m%d}"
            url = power_url(lat, lon, "hourly", f"{y}0101", end, "WS50M,WD50M,T2M,PS") + "&time-standard=UTC"
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "bohemian-wind"}), timeout=timeout) as r:  # noqa: S310 (fixed https host)
                    body = r.read()
                j = json.loads(body)
                if y == today.year and tables and sum(v > -900 for v in j["properties"]["parameter"]["WS50M"].values()) < 48:
                    log(f"NASA POWER has nothing of {y} yet: its hours come some weeks late.")
                    continue
                got = _power_json(j, path.name)
            except (urllib.error.URLError, OSError, ValueError, KeyError) as e:
                raise ValueError(f"NASA POWER did not give {y} ({e}). {len(tables)} years are kept in {dest}: run again and it goes on from there.") from e
            part = path.with_suffix(".part")
            stopping.check()
            part.write_bytes(body)
            paths.last_name(part, path)
        tables.append(got.table)
        last = got
        log(f"NASA POWER hourly, {y} ({y - first_year + 1} of {last_year - first_year + 1})")
    whole = pd.concat(tables).sort_index()
    last.table = whole[~whole.index.duplicated(keep="first")]
    last.file = f"NASA POWER hourly, {first_year} to {last_year}"
    return last


# ---------- netCDF ----------

def _read_netcdf(path: Path, file: str, near, height_m) -> Reference:
    try:
        import xarray as xr  # noqa: PLC0415
        ds = xr.open_dataset(path)
    except ImportError as e:
        raise ValueError(f"{file} is a netCDF file: the packages xarray and h5netcdf read it (pip install xarray h5netcdf). A CSV from Copernicus needs neither") from e
    except Exception as e:  # noqa: BLE001
        raise ValueError(f"{file} could not be read as netCDF ({e})") from e
    with ds:
        names = {str(v).lower(): v for v in ds.data_vars}
        pairs = [(names[a], names[b], h) for a, b, h in PAIRS if a in names and b in names]
        if height_m:
            pairs = [p for p in pairs if p[2] == float(height_m)] or pairs
        if not pairs:
            raise ValueError(f"{file} holds no wind components (u100 and v100, or u10 and v10). It holds: {', '.join(map(str, list(ds.data_vars)[:12]))}")
        coords = {str(c).lower(): c for c in ds.coords}
        tname, la, lo = _first(("valid_time", "time"), coords), _first(LATS, coords), _first(LONS, coords)
        if tname is None:
            raise ValueError(f"{file} has no time coordinate")
        want = {"u": pairs[0][0], "v": pairs[0][1]}
        for key, options in (("t", T2M), ("p", SP)):
            v = _first(options, names)
            if v is not None:
                want[key] = v
        pick, lat, lon, note = {}, None, None, ""
        if la is not None and lo is not None:
            lats, lons = np.atleast_1d(ds[la].values).astype(float), np.atleast_1d(ds[lo].values).astype(float)
            west = (lons + 180.0) % 360.0 - 180.0
            if len(lats) * len(lons) > 1 and not near:
                raise ValueError(f"{file} holds {len(lats) * len(lons)} grid points. A reference is the wind at one point: give the position of the mast, and the nearest is taken")
            i = int(np.argmin(np.abs(lats - near[0]))) if near else 0
            j = int(np.argmin(np.abs((west - near[1] + 180.0) % 360.0 - 180.0))) if near else 0
            lat, lon = float(lats[i]), float(west[j])
            pick = {d: k for d, k in ((ds[la].dims[0] if ds[la].dims else None, i), (ds[lo].dims[0] if ds[lo].dims else None, j)) if d is not None}
            if len(lats) * len(lons) > 1:
                note = f"The file holds {len(lats) * len(lons)} grid points; the one nearest the mast is used ({lat:g}, {lon:g})."
        got = {}
        for key, v in want.items():
            a = ds[v].isel({d: k for d, k in pick.items() if d in ds[v].dims}).squeeze(drop=True)
            for d in [d for d in a.dims if d != ds[tname].dims[0]]:                      # expver: final data where there are any, else preliminary
                first = a.isel({d: 0})
                for k in range(1, a.sizes[d]):
                    first = first.fillna(a.isel({d: k}))
                a = first
            got[key] = np.atleast_1d(np.asarray(a.values, dtype=float))
        t = pd.DatetimeIndex(np.atleast_1d(ds[tname].values))
        hint = file + " " + " ".join(str(v) for v in ds.attrs.values())[:2000]
    ws, wd = _speed_direction(got["u"], got["v"])
    cols = {"ws": ws, "wd": wd}
    if "t" in got:
        cols["t2m_c"] = np.where(got["t"] > 150, got["t"] - 273.15, got["t"])
    if "p" in got:
        cols["ps_kpa"] = np.where(got["p"] > 2000, got["p"] / 1000.0, got["p"])
    name, credit, said = _era5_kind(pairs[0][2], lat, lon, hint)
    return _made(name, "ERA5 netCDF (Copernicus)", CC_BY, credit, t, cols, [note, said, _late(t)], file, height_m=pairs[0][2], lat=lat, lon=lon)


# ---------- any file ----------

def read(path, near: tuple | None = None, height_m: float | None = None, column: str | None = None, utc_offset_h: float | None = None, name: str | None = None) -> Reference:
    """A reference from a file as it is. near: (lat, lon) of the mast, to choose among several points. height_m: which wind to take when
    the file has several. column: the wind speed column of a table the program does not know. utc_offset_h: how far the clock of a
    table or a second mast is ahead of UTC (Copernicus and NASA POWER files say it themselves)."""
    p = Path(path)
    if not p.is_file():
        raise ValueError(f"the reference file was not found: {p}")
    r = _any(tables.text_of(p).encode("utf-8") if p.suffix.lower() in tables.WORKBOOKS else p.read_bytes(), p.name, near, height_m, column, utc_offset_h, p)
    if near and r.lat is not None:
        from .reference_check import distance_km  # noqa: PLC0415
        km = distance_km(near[0], near[1], r.lat, r.lon)
        if km > FAR_POINT_KM and r.kind != "second mast":
            r.notes.append(f"Its point stands {km:.0f} km from the mast: check that the right position was downloaded.")
    if name:
        r.name = name
    return r


def _any(raw: bytes, file: str, near, height_m, column, utc_offset_h, path: Path | None = None, hint: str = "") -> Reference:
    low = file.lower()
    if raw[:4] == b"PK\x03\x04":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            inner = [n for n in z.namelist() if n.lower().endswith((".csv", ".txt", ".nc", ".nc4", ".json"))]
            if not inner:
                raise ValueError(f"{file} holds no CSV or netCDF file")
            good, why = [], []
            for n in inner:                                                           # Copernicus sets wind and waves apart, in one zip
                try:
                    good.append(_any(z.read(n), f"{Path(file).name} ({Path(n).name})", near, height_m, column, utc_offset_h, hint=file + n))
                except ValueError as e:
                    why.append(str(e))
        if len(good) != 1:
            raise ValueError(f"{file} holds {len(good)} files with wind; it should hold one" if good else why[0])
        return good[0]
    if raw[:4] == b"\x89HDF" or raw[:3] == b"CDF":
        if path is not None:
            return _read_netcdf(path, file, near, height_m)
        with tempfile.TemporaryDirectory() as d:                                      # inside a zip: the reader wants a file
            f = Path(d) / "reference.nc"
            f.write_bytes(raw)
            return _read_netcdf(f, file, near, height_m)
    if raw[:4] == b"GRIB":
        raise ValueError(f"{file} is a GRIB file, which the program does not read. Download the same data as CSV or netCDF")
    if raw[:1] == b"{" or low.endswith(".json"):
        try:
            return _power_json(json.loads(raw), file)
        except json.JSONDecodeError as e:
            raise ValueError(f"{file} could not be read as JSON ({e})") from e
    return _read_table(raw, file, near, height_m, column, utc_offset_h, hint or file)
