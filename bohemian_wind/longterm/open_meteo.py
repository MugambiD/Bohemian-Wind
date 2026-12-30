"""The CSV that open-meteo.com gives for a place: some lines about the place, an empty line, then the table, with the unit behind the name
of each column. The easiest way to have ERA5 for a mast, since it asks for no account.

frame() makes the table that the readers of a reference take: plain column names, UTC, m/s, °C, Pa, and the place in columns of its own.
The file does not say which model its wind comes from. That is said beside the reference, because the choice "Best match" of that
service can change its model within the series, and a series that does is no steady reference.
"""
from __future__ import annotations

import io
import re

import numpy as np
import pandas as pd

HEAD = ("latitude", "longitude", "utc_offset_seconds")
UNIT = re.compile(r"^\s*(.*?)\s*\(([^()]*)\)\s*$")
SPEED = {"m/s": 1.0, "km/h": 1.0 / 3.6, "mp/h": 0.44704, "mph": 0.44704, "kn": 0.514444, "knots": 0.514444}
CREDIT = "Weather data by Open-Meteo.com (CC BY 4.0), made from the public reanalyses and forecasts of the weather services, ERA5 of Copernicus among them."
MODEL = ("From open-meteo.com. The file does not say which model its wind comes from. For a steady reference it has to be one model over all the years: "
         "choose ERA5 there, not 'Best match'.")


def is_one(text: str) -> bool:
    first = [c.strip().lower() for c in text[:400].splitlines()[0].split(",")] if text.strip() else []
    return all(h in first for h in HEAD) and "time" not in first


def frame(text: str, name: str = "The file") -> tuple:
    """(the table, what is to be said of it). Raises ValueError with what is wrong."""
    blocks = [b for b in re.split(r"\r?\n[,\s]*\r?\n", text.strip()) if b.strip()]
    if len(blocks) < 2:
        raise ValueError(f"{name} has the heading of an Open-Meteo file and no table under it")
    places = pd.read_csv(io.StringIO(blocks[0]))
    places.columns = [str(c).strip().lower() for c in places.columns]
    df = pd.read_csv(io.StringIO(blocks[1]))                       # the first table: hourly where hours were asked for
    if not len(places) or "time" not in {str(c).strip().lower() for c in df.columns}:
        raise ValueError(f"{name} has the heading of an Open-Meteo file, and its table has no time column")
    names, said = {}, []
    for c in df.columns:
        m = UNIT.match(str(c))
        plain, unit = (m.group(1).strip().lower(), m.group(2).strip()) if m else (str(c).strip().lower(), "")
        names[c] = plain
        if plain.startswith(("wind_speed", "windspeed")):
            f = SPEED.get(unit.lower())
            if f is None:
                raise ValueError(f"{name}: the wind speed is in '{unit}', which is not a unit the program knows")
            if f != 1.0:
                df[c] = pd.to_numeric(df[c], errors="coerce") * f
                said.append(f"{plain} turned from {unit} into m/s")
        elif plain.startswith("temperature") and unit.upper().endswith("F"):
            df[c] = (pd.to_numeric(df[c], errors="coerce") - 32.0) / 1.8
        elif "pressure" in plain and unit.lower() == "hpa":
            df[c] = pd.to_numeric(df[c], errors="coerce") * 100.0
    df = df.rename(columns=names)
    df = df.rename(columns={c: "wind_speed" + c[len("windspeed"):] for c in df.columns if c.startswith("windspeed")} | {c: "wind_direction" + c[len("winddirection"):] for c in df.columns if c.startswith("winddirection")})
    at = places.set_index("location_id") if "location_id" in places and "location_id" in df else None
    of = lambda key: df["location_id"].map(at[key]) if at is not None else places[key].iloc[0]      # noqa: E731
    if at is None and len(places) > 1:
        raise ValueError(f"{name} names {len(places)} places and does not say which row belongs to which")
    t = df["time"]
    when = pd.to_datetime(t, unit="s", errors="coerce") if pd.api.types.is_numeric_dtype(t) else pd.to_datetime(t, errors="coerce") - pd.to_timedelta(np.asarray(of("utc_offset_seconds"), dtype=float), unit="s")
    if not pd.api.types.is_numeric_dtype(t) and np.any(np.asarray(of("utc_offset_seconds"), dtype=float) != 0):
        said.append("its local time turned into UTC")
    df["time"] = when.dt.strftime("%Y-%m-%d %H:%M")
    df["latitude"], df["longitude"] = of("latitude"), of("longitude")
    df = df.drop(columns=[c for c in ("location_id",) if c in df])
    return df, MODEL + (f" Read with {' and '.join(said)}." if said else "")
