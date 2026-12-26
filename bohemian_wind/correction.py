"""Correcting a wind map with measured masts (Experimental).

A map of mean wind speed, from the Global Wind Atlas or any wind-speed raster in latitude and longitude (the wind map a
project writes for QGIS among them), is compared with the long-term mean measured at masts. Two corrections are made,
and both are tested on the masts themselves by leaving each out in turn and predicting it from the others:

- one factor: the median, over the masts, of measured / map, applied everywhere;
- distance-weighted: each mast's own ratio, weighted by the inverse square of the distance, fading to the one factor
  far from every mast (at RANGE_KM the nearest mast and the one factor weigh the same).

The original map is never changed: the corrected maps are written beside a copy of it, and every value is given
three ways (as mapped, one factor, distance-weighted). Whether a correction helped is said by the test, in words fixed
before any result ("improved", "no change", "worse"), and the original is always kept.

[COMPLIANCE] Developer-prepared screening estimates: not an accredited or bankable assessment, and not for financing
decisions.
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import gridfile
from . import models as _models
from . import tables

RANGE_KM = 25.0          # where the nearest mast's own ratio and the one factor weigh the same
NEAR_KM = 0.5            # a nearer distance counts as this, so a mast never weighs without limit
VERDICT_PP = 0.5         # change of mean absolute error, in percentage points, that counts as better or worse
COMMON = 2.0             # the mean error of the masts over its own uncertainty from which they are said to err the same way
MIN_TEST = 3             # masts needed to test a correction by leaving each out
HEIGHT_TOL_M = 5.0       # a map of one height is compared only with masts this close to it
MAX_CELLS = 4_000_000    # largest corrected map written (2,000 by 2,000 cells)
EARTH_KM = 6371.0

MAST_COLUMNS = {"name": ("name", "mast", "id", "site"), "lat": ("lat", "latitude"), "lon": ("lon", "long", "longitude", "lng"),
                "height_m": ("height_m", "height", "h", "height (m)"),
                "mean_ws": ("mean_ws", "mean", "mean_ms", "measured_ms", "measured", "ws", "mean wind speed", "mean_wind_speed"),
                "period": ("period", "note", "notes")}


class CorrectionError(RuntimeError):
    """A problem the user can fix; the message says how."""


# ---------- inputs ----------

def read_masts(path) -> list:
    """Masts from a CSV: name, lat, lon, height_m and mean_ws (the long-term mean measured there); optional period."""
    path = Path(path)
    if not path.is_file():
        raise CorrectionError(f"No mast table at {path}.")
    rows = tables.cells(tables.text_of(path))
    if len(rows) < 2:
        raise CorrectionError(f"{path.name} holds no mast: give a heading row and one row per mast.")
    head = [c.strip().lower() for c in rows[0]]
    col = {}
    for key, names in MAST_COLUMNS.items():
        for i, h in enumerate(head):
            if h in names:
                col[key] = i
                break
    missing = [k for k in ("lat", "lon", "height_m", "mean_ws") if k not in col]
    if missing:
        raise CorrectionError(f"{path.name} lacks the column{'s' if len(missing) > 1 else ''} {', '.join(missing)}. Columns: "
                              "name, lat, lon, height_m, mean_ws (the long-term mean wind speed measured there, m/s).")
    masts, seen = [], {}
    for n, r in enumerate(rows[1:], start=2):
        def get(k):
            i = col.get(k)
            return r[i].strip() if i is not None and i < len(r) else ""
        try:
            lat, lon, h, ws = float(get("lat")), float(get("lon")), float(get("height_m")), float(get("mean_ws"))
        except ValueError as e:
            raise CorrectionError(f"{path.name}, row {n}: latitude, longitude, height and mean wind speed must be numbers.") from e
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise CorrectionError(f"{path.name}, row {n}: {lat}, {lon} is not a latitude and longitude.")
        if not 2 <= h <= 400:
            raise CorrectionError(f"{path.name}, row {n}: a height of {h:g} m is outside 2 to 400 m.")
        if not 0.5 <= ws <= 30:
            raise CorrectionError(f"{path.name}, row {n}: a mean wind speed of {ws:g} m/s cannot be right.")
        name = get("name") or f"Mast {n - 1}"
        if name in seen:
            seen[name] += 1
            name = f"{name} ({seen[name]})"
        else:
            seen[name] = 1
        masts.append({"name": name, "lat": lat, "lon": lon, "height_m": h, "mean_ws": ws, "period": get("period")})
    return masts


class MapSource:
    """A wind-speed map: the Global Wind Atlas layers in a folder (any height between them), or one raster of one height."""

    def __init__(self, atlas_dir=None, raster=None, raster_height_m=None):
        from .flow import fields  # noqa: PLC0415
        self._fields = fields
        if raster:
            if raster_height_m is None:
                raise CorrectionError("Give the height of the wind in the map file (the height its wind speeds are for).")
            try:
                self.g, self.values = gridfile.read(raster)
            except gridfile.GridFileError as e:
                raise CorrectionError(str(e)) from e
            self.kind, self.height_m, self.name = "raster", float(raster_height_m), Path(raster).name
            self.layers = None
            self.model = "the map file given"
        elif atlas_dir:
            if not Path(atlas_dir).is_dir():
                raise CorrectionError(f"No folder at {atlas_dir}.")
            self.layers = fields.find_gwa_layers(atlas_dir)
            if not self.layers:
                raise CorrectionError(f"No Global Wind Atlas wind-speed files in {atlas_dir} (names like KEN_wind-speed_100m.tif).")
            if not gridfile.has_rasterio():
                raise CorrectionError("Reading the Global Wind Atlas files needs the 'rasterio' package (the Windows setup "
                                      "program carries it).")
            self.kind, self.height_m, self.name = "atlas", None, "Global Wind Atlas"
            self.model = "resource:atlas_point"
        else:
            raise CorrectionError("Give the map: a folder of Global Wind Atlas files, or one wind-speed raster with its height.")

    def heights(self) -> str:
        if self.kind == "atlas":
            return ", ".join(f"{h:g}" for h in sorted(self.layers)) + " m"
        return f"{self.height_m:g} m"

    def at(self, lat: float, lon: float, height_m: float) -> tuple:
        """(map value, why not) at a point and height; the value of the map cell or atlas grid point that holds it."""
        if self.kind == "atlas":
            try:
                v = self._fields.atlas_at(self.layers, height_m, lat, lon)[0]
            except Exception as e:  # noqa: BLE001
                return float("nan"), f"the atlas could not be read there ({e})"
            return (v, "") if np.isfinite(v) and v > 0 else (float("nan"), "outside the atlas files, or no value there")
        if abs(height_m - self.height_m) > HEIGHT_TOL_M:
            return float("nan"), (f"measured at {height_m:g} m and the map is for {self.height_m:g} m: give the mean at the map's "
                                  "height, or a map at the mast's height")
        v = gridfile.value_at(self.g, self.values, lat, lon)
        return (v, "") if np.isfinite(v) and v > 0 else (float("nan"), "outside the map, or an empty cell")

    def window(self, south, west, north, east, height_m):
        """(geometry, values) of the map over a box, on the map's own grid (no resampling)."""
        if self.kind == "raster":
            g, v = self.g, self.values
            r0 = max(0, int(math.floor((south - g["south"]) / g["dlat"])))
            r1 = min(g["ny"], int(math.ceil((north - g["south"]) / g["dlat"])))
            c0 = max(0, int(math.floor((west - g["west"]) / g["dlon"])))
            c1 = min(g["nx"], int(math.ceil((east - g["west"]) / g["dlon"])))
            if r1 <= r0 or c1 <= c0:
                raise CorrectionError("The masts lie outside the map file.")
            sub = {"west": g["west"] + c0 * g["dlon"], "south": g["south"] + r0 * g["dlat"], "dlon": g["dlon"],
                   "dlat": g["dlat"], "nx": c1 - c0, "ny": r1 - r0}
            sub["north"], sub["east"] = sub["south"] + sub["ny"] * sub["dlat"], sub["west"] + sub["nx"] * sub["dlon"]
            return sub, v[r0:r1, c0:c1]
        return atlas_window(self.layers, height_m, south, west, north, east)


def atlas_window(layers: dict, height_m: float, south, west, north, east) -> tuple:
    """The atlas over a box at height_m, on the atlas's own grid; between two layers by the power law the two give."""
    import rasterio  # noqa: PLC0415
    from rasterio.windows import from_bounds  # noqa: PLC0415
    hs = sorted(layers)
    lo = max([h for h in hs if h <= height_m], default=hs[0])
    hi = min([h for h in hs if h >= height_m], default=hs[-1])

    def read(path):
        with rasterio.open(path) as src:
            win = from_bounds(west, south, east, north, transform=src.transform).round_offsets().round_lengths()
            data = src.read(1, window=win, boundless=True, fill_value=np.nan).astype(float)
            tf = src.window_transform(win)
            nodata = src.nodata
        if nodata is not None:
            data[data == nodata] = np.nan
        data[data <= 0] = np.nan
        return tf, data

    tf, a = read(layers[lo])
    if a.size > MAX_CELLS:
        raise CorrectionError(f"The area round the masts holds {a.size:,} atlas cells, more than the {MAX_CELLS:,} a map file is "
                              "written for: the test and the values at the masts are still given.")
    if lo != hi:
        tf_b, b = read(layers[hi])
        if b.shape != a.shape or abs(tf_b.c - tf.c) > 1e-9 or abs(tf_b.f - tf.f) > 1e-9:
            raise CorrectionError("The atlas files of the two heights are not on the same grid.")
        with np.errstate(invalid="ignore", divide="ignore"):
            a = a * (height_m / lo) ** (np.log(b / a) / math.log(hi / lo))
    ny, nx = a.shape
    g = {"west": tf.c, "north": tf.f, "dlon": tf.a, "dlat": -tf.e, "nx": nx, "ny": ny}
    g["south"], g["east"] = g["north"] - ny * g["dlat"], g["west"] + nx * g["dlon"]
    return g, a[::-1, :]


# ---------- the corrections ----------

def distance_km(lat1, lon1, lat2, lon2):
    """Great-circle distance in km (arrays allowed)."""
    p1, p2 = np.radians(lat1), np.radians(lat2)
    dphi, dlam = p2 - p1, np.radians(np.asarray(lon2) - np.asarray(lon1))
    h = np.sin(dphi / 2) ** 2 + np.cos(p1) * np.cos(p2) * np.sin(dlam / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


def one_factor(ratios) -> float:
    return float(np.median(np.asarray(ratios, dtype=float)))


def weighted_ratio(lat, lon, masts: list, factor: float, range_km: float = RANGE_KM):
    """Distance-weighted ratio at a point (or arrays of points): sum(w_i r_i) + w0 factor, over the sum of the weights;
    w_i = 1 / max(d_i, NEAR_KM)^2 and w0 = 1 / range_km^2."""
    w0 = 1.0 / range_km ** 2
    num = np.full(np.shape(lat), w0 * factor, dtype=float)
    den = np.full(np.shape(lat), w0, dtype=float)
    for m in masts:
        d = np.maximum(distance_km(lat, lon, m["lat"], m["lon"]), NEAR_KM)
        w = 1.0 / d ** 2
        num += w * m["ratio"]
        den += w
    out = num / den
    return float(out) if np.ndim(out) == 0 else out


def common_error(ratios) -> dict:
    """Do the masts err the same way? The mean of the map's error, the scatter of the masts round it, and the mean over its
    own uncertainty. A factor takes the mean out and puts its uncertainty in: it breaks even near 1, and is worth a try
    from COMMON on. Below that it carries the error of some masts to others that have none."""
    r = np.log(np.asarray(ratios, dtype=float))
    n = len(r)
    if n < MIN_TEST:
        return {"masts": n}
    sd = float(r.std(ddof=1))
    t = abs(float(r.mean())) / max(sd / math.sqrt(n), 1e-9)
    return {"masts": n, "map_error_pct": 100.0 * (math.exp(-float(r.mean())) - 1.0), "scatter_pct": 100.0 * sd, "times_its_uncertainty": t, "same_way": t >= COMMON}


def _err(pred, meas) -> float:
    return 100.0 * (pred / meas - 1.0)


def _stats(errs) -> dict:
    e = np.asarray([x for x in errs if x is not None and np.isfinite(x)], dtype=float)
    if not len(e):
        return {"n": 0}
    return {"n": int(len(e)), "bias_pct": float(e.mean()), "mae_pct": float(np.abs(e).mean()),
            "rmse_pct": float(np.sqrt((e ** 2).mean())), "within_10": int((np.abs(e) <= 10).sum()),
            "within_15": int((np.abs(e) <= 15).sum())}


def verdict(mae_original: float, mae_corrected: float) -> str:
    """'improved', 'no change' or 'worse': the change of mean absolute error against VERDICT_PP, fixed before any result."""
    if mae_corrected <= mae_original - VERDICT_PP:
        return "improved"
    if mae_corrected >= mae_original + VERDICT_PP:
        return "worse"
    return "no change"


def leave_one_out(used: list, range_km: float = RANGE_KM) -> dict:
    """Each mast predicted from the others only: errors of the map as it is, the one factor and the distance-weighted
    ratio. The mast left out never enters its own prediction."""
    rows = []
    for i, m in enumerate(used):
        others = [o for j, o in enumerate(used) if j != i]
        if not others:
            continue
        f = one_factor([o["ratio"] for o in others])
        w = weighted_ratio(m["lat"], m["lon"], others, f, range_km)
        nearest = min(float(distance_km(m["lat"], m["lon"], o["lat"], o["lon"])) for o in others)
        rows.append({"name": m["name"], "original_pct": _err(m["map_ws"], m["mean_ws"]),
                     "one_factor_pct": _err(m["map_ws"] * f, m["mean_ws"]),
                     "weighted_pct": _err(m["map_ws"] * w, m["mean_ws"]), "nearest_other_km": nearest})
    out = {"rows": rows, "tested": len(used) >= MIN_TEST}
    if out["tested"]:
        s = {k: _stats([r[f"{k}_pct"] for r in rows]) for k in ("original", "one_factor", "weighted")}
        out["stats"] = s
        for k in ("one_factor", "weighted"):
            out[f"{k}_verdict"] = verdict(s["original"]["mae_pct"], s[k]["mae_pct"])
            out[f"{k}_better_at"] = sum(abs(r[f"{k}_pct"]) < abs(r["original_pct"]) for r in rows)
            out[f"{k}_worse_at"] = sum(abs(r[f"{k}_pct"]) > abs(r["original_pct"]) for r in rows)
    return out


def assess(source: MapSource, masts: list, range_km: float = RANGE_KM) -> dict:
    """The map at every mast, which masts can be used (and why not the others), the corrections and their test."""
    used, left_out = [], []
    for m in masts:
        v, why = source.at(m["lat"], m["lon"], m["height_m"])
        if np.isfinite(v):
            used.append({**m, "map_ws": v, "ratio": m["mean_ws"] / v})
        else:
            left_out.append({"name": m["name"], "why": why})
    if not used:
        raise CorrectionError("No mast could be compared with the map: " + "; ".join(f"{x['name']}: {x['why']}" for x in left_out) + ".")
    for m in used:
        m["error_pct"] = _err(m["map_ws"], m["mean_ws"])
        others = [o for o in used if o is not m]
        m["nearest_other_km"] = min((float(distance_km(m["lat"], m["lon"], o["lat"], o["lon"])) for o in others), default=None)
    factor = one_factor([m["ratio"] for m in used])
    return {"used": used, "left_out": left_out, "factor": factor, "range_km": float(range_km),
            "at_masts": _stats([m["error_pct"] for m in used]), "test": leave_one_out(used, range_km)}


def at_point(source: MapSource, res: dict, lat: float, lon: float, height_m: float) -> dict:
    v, why = source.at(lat, lon, height_m)
    if not np.isfinite(v):
        raise CorrectionError(f"The map has no value at {lat:.4f}, {lon:.4f}: {why}.")
    w = weighted_ratio(lat, lon, res["used"], res["factor"], res["range_km"])
    near = min(res["used"], key=lambda m: float(distance_km(lat, lon, m["lat"], m["lon"])))
    return {"lat": lat, "lon": lon, "height_m": height_m, "original_ms": v, "one_factor_ms": v * res["factor"],
            "weighted_ms": v * w, "weighted_ratio": w, "nearest_mast": near["name"],
            "nearest_mast_km": float(distance_km(lat, lon, near["lat"], near["lon"]))}


def corrected_maps(source: MapSource, res: dict, height_m: float, margin_km: float, extra_points=()) -> tuple:
    """(geometry, original, one factor, distance-weighted) over the masts and any extra points, margin_km round them."""
    pts = [(m["lat"], m["lon"]) for m in res["used"]] + list(extra_points)
    lats, lons = [p[0] for p in pts], [p[1] for p in pts]
    mid = math.radians(sum(lats) / len(lats))
    dlat = margin_km / 111.2
    dlon = margin_km / max(111.2 * math.cos(mid), 1e-6)
    g, orig = source.window(min(lats) - dlat, min(lons) - dlon, max(lats) + dlat, max(lons) + dlon, height_m)
    if g["nx"] * g["ny"] > MAX_CELLS:
        raise CorrectionError(f"The area round the masts holds {g['nx'] * g['ny']:,} map cells, more than the {MAX_CELLS:,} a map "
                              "file is written for: the test and the values at the masts are still given.")
    lat_c, lon_c = gridfile.cell_centres(g)
    LAT, LON = np.meshgrid(lat_c, lon_c, indexing="ij")
    w = weighted_ratio(LAT, LON, res["used"], res["factor"], res["range_km"])
    return g, orig, orig * res["factor"], orig * w


_models.register(_models.Model(
    "one_factor", "correction", "One factor from the masts",
    "The median, over the masts, of the measured long-term mean over the map's value there, applied to the whole map.",
    "A wind-speed map (Global Wind Atlas or a raster) and masts with their long-term mean.",
    "The map's error is the same everywhere; each mast's mean is long-term and right; the ratio at a mast's height holds at "
    "the map's height.", "Seconds.", "MIT", "This program", label="Experimental",
    evidence="Tested on each use by leaving each mast out; no test on record beyond that.", default=False, bundled=True))
_models.register(_models.Model(
    "distance_weighted", "correction", "Distance-weighted from the masts",
    f"Each mast's own ratio weighted by the inverse square of the distance, fading to the one factor far from every mast "
    f"(the nearest mast and the one factor weigh the same at {RANGE_KM:g} km).",
    "A wind-speed map (Global Wind Atlas or a raster) and masts with their long-term mean.",
    "The map's error changes smoothly with distance and not with the terrain between masts; as for one factor otherwise.",
    "Seconds.", "MIT", "This program", label="Experimental",
    evidence="Tested on each use by leaving each mast out; no test on record beyond that.", default=False, bundled=True))
