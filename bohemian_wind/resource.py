"""A wind climate for a site without a mast: from the Global Wind Atlas, or from a table of sectors.

Step 1 normally turns a mast's records into the wind climate every later step works from (climate.py). A site that
has no mast yet can still be screened: this module writes the same hand-off from other sources, and marks it as not
measured. The later steps read that mark: they give the energy as a range, never a P50 with a P90 beneath it, because
the uncertainty of a wind nobody measured at the site is not something a budget of terms can state.

    atlas   mean wind speed (and the Weibull shape, when its layer is there) from Global Wind Atlas GeoTIFFs at the
            reference point; the wind rose from a reanalysis (NASA POWER daily wind at 50 m), or none
    table   a CSV with one row per direction sector: centre_deg, frequency, and Weibull A and k (or the mean speed)

Sources and licences: Global Wind Atlas 4.0 (DTU, World Bank Group, Vortex, ESMAP), CC BY 4.0; NASA POWER (MERRA-2),
public. The program code is MIT.
"""
from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import numpy as np

from . import models as _models
from . import stopping, tables

ATLAS_SPEED_UNCERTAINTY_PCT = 15.0   # of wind speed: how far an atlas value has stood from a mast's on the sites this
#                                      program was tried on, rounded up. A provisional sensitivity case: the low and high
#                                      wind are this share below and above. Not a statistical uncertainty and not a P90.
TABLE_SPEED_UNCERTAINTY_PCT = 15.0   # a table carries no statement of where its wind came from: the same allowance
DEFAULT_K = 2.0                      # Weibull shape assumed when the atlas's shape layer is not in the folder
ROSE_YEARS = 5
MIN_ROSE_DAYS = 300
ATLAS_CREDIT = ("Global Wind Atlas 4.0 (DTU Wind and Energy Systems, World Bank Group, Vortex, ESMAP), globalwindatlas.info, "
                "CC BY 4.0")
ROSE_CREDIT = "NASA POWER (MERRA-2 reanalysis), daily wind at 50 m"
KINDS = {"mast": "A met mast (logger files)", "atlas": "No mast: Global Wind Atlas", "table": "No mast: a table of sectors"}


class ResourceError(ValueError):
    pass


def _weibull_A(mean: float, k: float) -> float:
    return float(mean) / math.gamma(1.0 + 1.0 / float(k))


def find_shape_layers(folder) -> dict:
    """{height in m: path} of the atlas's Weibull shape GeoTIFFs (names like KEN_combined-Weibull-k_100m.tif)."""
    out = {}
    for p in sorted(Path(folder).glob("*.tif")) + sorted(Path(folder).glob("*.tiff")):
        m = re.search(r"weibull[-_ ]?k[-_ ]?(\d+)\s*m", p.name, re.I)
        if m:
            out[float(m.group(1))] = p
    return out


def read_power_daily(path) -> tuple:
    """(speeds, directions) of the days of a NASA POWER daily file that have both."""
    try:
        par = json.loads(Path(path).read_text(encoding="utf-8"))["properties"]["parameter"]
        ws, wd = par["WS50M"], par["WD50M"]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise ResourceError(f"{Path(path).name} is not a NASA POWER daily file with wind speed and direction at 50 m "
                            "(WS50M and WD50M).") from e
    days = [d for d in ws if d in wd and float(ws[d]) > -900 and float(wd[d]) > -900]
    return np.array([float(ws[d]) for d in days]), np.array([float(wd[d]) for d in days])


@stopping.patient
def fetch_rose(lat: float, lon: float, dest_dir, today: date | None = None, years: int = ROSE_YEARS, timeout: float = 60.0) -> Path:
    """Downloads NASA POWER's daily wind speed and direction at 50 m for the last complete years. Needs internet."""
    from .longterm import power_url  # noqa: PLC0415
    today = today or date.today()
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    url = power_url(lat, lon, "daily", f"{today.year - years}0101", f"{today.year - 1}1231", "WS50M,WD50M")
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "bohemian-wind"})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (fixed https host)
            body = r.read()
        json.loads(body)["properties"]["parameter"]["WD50M"]
    except (urllib.error.URLError, OSError, KeyError, ValueError) as e:
        raise ResourceError(f"Could not download the wind directions from NASA POWER ({e}). Check the internet connection, "
                            "give a daily file downloaded in a browser, or run without a wind rose.") from e
    path = dest / "power_daily_rose.json"
    stopping.check()
    path.write_bytes(body)
    return path


def rose_from_daily(ws, wd, n_sectors: int = 12) -> tuple:
    """(frequency, mean speed relative to the all-direction mean) per sector, from daily means. Days are the unit: a
    day's direction is its vector mean, so winds that turn within the day are smoothed towards the prevailing one."""
    ws, wd = np.asarray(ws, dtype=float), np.asarray(wd, dtype=float)
    if ws.size < MIN_ROSE_DAYS:
        raise ResourceError(f"The wind-direction file holds {ws.size} days; at least {MIN_ROSE_DAYS} are needed for a wind rose.")
    width = 360.0 / n_sectors
    sec = (np.floor(((wd + width / 2) % 360.0) / width)).astype(int) % n_sectors
    mean = float(ws.mean())
    freq, ratio = np.zeros(n_sectors), np.ones(n_sectors)
    for i in range(n_sectors):
        m = sec == i
        freq[i] = m.mean()
        if m.sum() >= 5:
            ratio[i] = float(ws[m].mean()) / mean
    ratio /= float((freq * ratio).sum())             # the sectors' means average back to the all-direction mean
    return freq, ratio


def _climate(height_m: float, freq, means, ks, site: dict, source: dict, alpha, alpha_basis: str, n_sectors: int,
             no_direction: bool) -> dict:
    freq = np.asarray(freq, dtype=float)
    freq = freq / freq.sum()
    means, ks = np.asarray(means, dtype=float), np.asarray(ks, dtype=float)
    mean = float((freq * means).sum())
    k_all = float((freq * ks).sum())
    width = 360.0 / n_sectors
    return {
        "height_m": float(height_m), "n_sectors": int(n_sectors),
        "sectors": [{"centre": i * width, "freq": float(freq[i]), "A": _weibull_A(means[i], ks[i]), "k": float(ks[i]),
                     "mean": float(means[i]), "records": 0} for i in range(n_sectors)],
        "no_direction": bool(no_direction), "mean_ws": mean, "momm_ws": mean, "calendar_months": 12,
        "weibull_A": _weibull_A(mean, k_all), "weibull_k": k_all,
        "shear": {"alpha": None if alpha is None else float(alpha), "basis": alpha_basis, "alpha_all_heights": None, "warning": ""},
        "ti": {"mean_above_3": None, "representative_15": None},
        "density": {"mean": None, "sensor_height_m": None, "pressure_hpa": None, "pressure_valid_pct": None,
                    "pressure_sensor_height_m": None, "temperature_c": None},
        "monthly": {}, "heights": [{"height_m": float(height_m), "mean_ws": mean, "momm_ws": mean, "recovery_pct": None,
                                    "weibull_A": _weibull_A(mean, k_all), "weibull_k": k_all}],
        "direction_days": None, "period": [None, None], "records": 0, "recovery_pct": None,
        "site": {"name": site.get("name") or "", "lat": site.get("lat"), "lon": site.get("lon"),
                 "elevation_m": site.get("elevation_m")},
        "source_format": source["kind"], "source": source,
    }


def atlas_climate(gwa_dir, lat: float, lon: float, height_m: float = 100.0, site: dict | None = None,
                  rose_file=None, n_sectors: int = 12) -> dict:
    """Wind climate at (lat, lon) from the Global Wind Atlas GeoTIFFs in gwa_dir. rose_file: a NASA POWER daily file
    with WS50M and WD50M, or None for no wind rose (every direction the same)."""
    from .flow import fields  # noqa: PLC0415
    if not gwa_dir or not Path(gwa_dir).is_dir():
        raise ResourceError("Choose the folder that holds the Global Wind Atlas GeoTIFF files for this area (wind speed at "
                            "one or more heights; download them from globalwindatlas.info).")
    layers = fields.find_gwa_layers(gwa_dir)
    if not layers:
        raise ResourceError(f"No Global Wind Atlas wind-speed files were found in {gwa_dir} (names like "
                            "KEN_wind-speed_100m.tif).")
    try:
        nearest, interp = fields.atlas_at(layers, height_m, lat, lon)
    except fields.FlowError as e:
        raise ResourceError(str(e)) from e
    if not np.isfinite(nearest):
        raise ResourceError(f"The atlas files in {gwa_dir} do not cover {lat:.4f}, {lon:.4f}.")
    hs = sorted(layers)
    alpha, basis = None, "one atlas height: no shear from the atlas"
    if len(hs) >= 2:
        lo = max([h for h in hs if h < height_m], default=hs[0])
        hi = min([h for h in hs if h > lo and h >= height_m], default=hs[-1])
        if hi > lo:
            a, b = fields.atlas_at(layers, lo, lat, lon)[0], fields.atlas_at(layers, hi, lat, lon)[0]
            if a > 0 and b > 0:
                alpha, basis = math.log(b / a) / math.log(hi / lo), f"atlas, {lo:g}-{hi:g} m (modelled, not measured)"
    k, k_basis = DEFAULT_K, f"assumed {DEFAULT_K:g} (the atlas's Weibull shape file is not in the folder)"
    shapes = find_shape_layers(gwa_dir)
    if shapes:
        hk = min(shapes, key=lambda h: abs(h - height_m))
        got = fields._gwa_point(shapes[hk], lat, lon)[0]      # noqa: SLF001
        if np.isfinite(got) and 1.0 <= got <= 4.5:
            k, k_basis = float(got), f"atlas, {hk:g} m"
    cautions = []
    if rose_file:
        freq, ratio = rose_from_daily(*read_power_daily(rose_file), n_sectors=n_sectors)
        rose = f"{ROSE_CREDIT}: the direction of daily means, so winds that turn within a day are smoothed"
        no_direction = False
    else:
        freq, ratio, no_direction = np.full(n_sectors, 1.0 / n_sectors), np.ones(n_sectors), True
        rose = "none: every direction is given the same wind"
    if abs(interp - nearest) / nearest > 0.03:
        cautions.append(f"The atlas gives {nearest:.2f} m/s at its grid point nearest the position and {interp:.2f} m/s "
                        "interpolated between the points round it: the ground changes quickly here, and the atlas's 250 m "
                        "grid does not resolve it.")
    source = {"kind": "atlas", "measured": False, "name": "Global Wind Atlas, no mast",
              "credit": ATLAS_CREDIT + ("; " + ROSE_CREDIT if rose_file else ""),
              "speed_uncertainty_pct": ATLAS_SPEED_UNCERTAINTY_PCT, "rose": rose, "weibull_k": k_basis,
              "atlas_nearest_ms": round(nearest, 3), "atlas_interpolated_ms": round(interp, 3), "cautions": cautions,
              "heights_m": hs}
    return _climate(height_m, freq, nearest * ratio, np.full(n_sectors, k), {**(site or {}), "lat": lat, "lon": lon},
                    source, alpha, basis, n_sectors, no_direction)


def table_climate(path, site: dict | None = None, height_m=None) -> dict:
    """Wind climate from a CSV with one row per sector: centre_deg, frequency (any unit), and A and k, or mean_ws
    (k then assumed 2). A line 'height_m,<value>' anywhere, or the height_m argument, gives the height."""
    p = Path(path)
    if not p.is_file():
        raise ResourceError("Choose the wind table: a CSV with one row per direction sector (centre_deg, frequency, A, k).")
    rows, h = [], height_m
    lines = tables.cells(tables.text_of(p))
    head = None
    for r in lines:
        c = [x.strip() for x in r]
        if c[0].lower() in ("height_m", "height") and len(c) > 1:
            try:
                h = float(c[1])
            except ValueError as e:
                raise ResourceError(f"The height in {p.name} is not a number: {c[1]!r}.") from e
            continue
        if head is None:
            head = [x.lower() for x in c]
            continue
        rows.append(dict(zip(head, c)))
    if head is None or "centre_deg" not in head or "frequency" not in head or not ({"a", "k"} <= set(head) or "mean_ws" in head):
        raise ResourceError(f"{p.name} needs the columns centre_deg, frequency and either A and k or mean_ws.")
    if h is None:
        raise ResourceError(f"{p.name} does not say at what height the wind is: add a line 'height_m,100'.")
    try:
        centres = [float(r["centre_deg"]) % 360.0 for r in rows]
        freq = [float(r["frequency"]) for r in rows]
        if {"a", "k"} <= set(head):
            ks = [float(r["k"]) for r in rows]
            means = [float(r["a"]) * math.gamma(1 + 1 / k) for r, k in zip(rows, ks)]
        else:
            ks, means = [DEFAULT_K] * len(rows), [float(r["mean_ws"]) for r in rows]
    except (ValueError, ZeroDivisionError) as e:
        raise ResourceError(f"{p.name} has a value that is not a number: {e}.") from e
    n = len(rows)
    if n not in (8, 12, 16, 36) or sorted(round(c, 3) for c in centres) != [round(i * 360.0 / n, 3) for i in range(n)]:
        raise ResourceError(f"{p.name} needs 8, 12, 16 or 36 sectors with centres evenly spaced from 0 degrees (north); "
                            f"it has {n} row{'' if n == 1 else 's'}.")
    if min(freq) < 0 or sum(freq) <= 0 or not all(0 < m < 40 for m in means) or not all(1.0 <= k <= 5.0 for k in ks):
        raise ResourceError(f"{p.name} has a frequency below zero, a mean wind speed outside 0 to 40 m/s or a Weibull k "
                            "outside 1 to 5.")
    order = np.argsort(centres)
    source = {"kind": "table", "measured": False, "name": f"Wind table {p.name}, no mast",
              "credit": f"Wind table supplied by the user ({p.name})", "speed_uncertainty_pct": TABLE_SPEED_UNCERTAINTY_PCT,
              "rose": "from the table", "weibull_k": "from the table" if {"a", "k"} <= set(head) else f"assumed {DEFAULT_K:g}",
              "cautions": []}
    return _climate(float(h), np.array(freq)[order], np.array(means)[order], np.array(ks)[order], site or {}, source, None,
                    "a table of one height: no shear given", n, False)


def measured(clim: dict) -> bool:
    """False for a climate nobody measured at the site (atlas, table); True for a mast's, old files included."""
    return bool((clim.get("source") or {}).get("measured", True))


def energy_range(p50_gwh: float, energy_per_speed: float, speed_pct: float) -> dict:
    """What the wind allowance does to the energy: low and high by the layout's own sensitivity of energy to wind
    speed (energy_per_speed: per cent of energy for one per cent of speed)."""
    s, e = float(energy_per_speed), float(speed_pct) / 100.0
    low, high = p50_gwh * (1 - e) ** s, p50_gwh * (1 + e) ** s
    return {"low_gwh": float(low), "central_gwh": float(p50_gwh), "high_gwh": float(high), "speed_pct": float(speed_pct),
            "energy_per_speed": s,
            "basis": f"the wind taken {speed_pct:g} % lower and higher than the source gives, carried to energy by this "
                     f"layout's sensitivity ({s:.2f} % of energy for 1 % of wind speed). A sensitivity case, provisional: "
                     "not a statistical uncertainty, and no exceedance level follows from it"}


_models.register(_models.Model(
    "atlas_point", "resource", "Global Wind Atlas at a point (no mast)",
    "Mean wind speed and Weibull shape read from the atlas's grid point nearest the position; wind rose from reanalysis daily means.",
    "Global Wind Atlas GeoTIFFs (wind speed; Weibull k when available); position; optionally a NASA POWER daily file.",
    "The atlas is a model on a 250 m grid, not a measurement; the energy is given as a range and no exceedance level.",
    "Seconds.", "Program code MIT; atlas data CC BY 4.0; NASA POWER public", "globalwindatlas.info; power.larc.nasa.gov",
    label="Experimental", evidence="Atlas against two of the masts this program was tried on: within 1 % at one, 13 % high at the other.",
    default=False, bundled=True))
_models.register(_models.Model(
    "mast", "resource", "Met mast records",
    "Checked ten-minute records at the top measurement height: sector frequencies and Weibull fits.",
    "Logger files of a met mast.", "The wind at the mast; carried elsewhere by a flow model.",
    "Seconds to minutes.", "MIT", "This program", label="Calculation-verified", evidence_ref="docs/validation.md",
    evidence="An independent reproduction: public ESMAP mast records give the monthly mean the campaign's own report gives.", default=True, bundled=True))
_models.register(_models.Model(
    "table", "resource", "Wind table (no mast)",
    "One row per direction sector: frequency and Weibull A and k, or the mean speed.",
    "A CSV table and its height.", "Only as good as where the table came from; the energy is given as a range.",
    "Seconds.", "MIT", "This program", label="Experimental", evidence="Reading checked; no evidence about any table's content.",
    default=False, bundled=True))
