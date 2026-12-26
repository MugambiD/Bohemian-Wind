"""Correct a wind map with measured masts: the Global Wind Atlas or any wind-speed raster, tested on the masts themselves."""
from __future__ import annotations

import csv
import math
from pathlib import Path

import numpy as np

from .. import correction as cor
from .. import gridfile
from . import Param, Tool, ToolError, register


def _example(folder: Path) -> dict:
    """An invented map, 40 km across, that reads 8 % low in the west and 2 % low in the east, and six invented masts
    that measured the wind the map should have given."""
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0, n, d = 1.0, 36.0, 160, 0.0025
    lat = lat0 + (np.arange(n) + 0.5) * d
    lon = lon0 + (np.arange(n) + 0.5) * d
    LAT, LON = np.meshgrid(lat, lon, indexing="ij")
    truth = 7.0 + 1.2 * np.sin((LAT - lat0) * 9.0) * np.cos((LON - lon0) * 7.0) + 0.8 * (LAT - lat0) / (n * d)
    bias = 0.92 + 0.06 * (LON - lon0) / (n * d)
    g = {"west": lon0, "south": lat0, "dlon": d, "dlat": d, "nx": n, "ny": n}
    gridfile.write_geo(folder / "invented_map_100m", g, truth * bias, use_rasterio=False)
    picks = [(20, 25), (40, 120), (70, 60), (100, 140), (130, 30), (145, 95)]
    with open(folder / "invented_masts.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "lat", "lon", "height_m", "mean_ws", "period"])
        for i, (r, c) in enumerate(picks, start=1):
            w.writerow([f"Mast {chr(64 + i)}", f"{lat[r]:.5f}", f"{lon[c]:.5f}", 100, f"{truth[r, c]:.3f}", "invented"])
    return {"source": "file", "map_file": str(folder / "invented_map_100m.asc"), "map_height_m": 100.0,
            "masts": str(folder / "invented_masts.csv"), "height_m": 100.0, "lat": f"{lat[80]:.5f}", "lon": f"{lon[80]:.5f}"}


def _assumption_table(a: dict) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    rows = [rule_row("Distance at which the nearest mast and the one factor weigh the same", cor.RANGE_KM, "km",
                     "Masts closer than this mostly speak for their surroundings; farther away the one factor takes over.",
                     "A distance learnt from masts tested by leaving each out, by terrain.", run_value=float(a["range_km"])),
            rule_row("Shortest distance counted", cor.NEAR_KM, "km", "So a mast never weighs without limit at its own cell.",
                     "The map's cell size."),
            rule_row("Change of mean error that counts as better or worse", cor.VERDICT_PP, "percentage points",
                     "Fixed before any result; smaller changes read 'no change'.", "Decided by the user."),
            rule_row("Masts needed to test a correction", cor.MIN_TEST, "", "Each is predicted from the others.", "—"),
            rule_row("Height difference allowed between a map of one height and a mast", cor.HEIGHT_TOL_M, "m",
                     "No shear is assumed to bridge a larger gap.", "A map at the mast's height.")]
    return rows_table(rows)


def run(a: dict, out: Path, log) -> dict:
    try:
        if a["source"] == "atlas":
            src = cor.MapSource(atlas_dir=a.get("atlas_dir"))
            height = float(a["height_m"])
        else:
            if not a.get("map_file"):
                raise ToolError("Choose the map file: a GeoTIFF or an ESRI ASCII grid in latitude and longitude.")
            src = cor.MapSource(raster=a["map_file"], raster_height_m=a.get("map_height_m"))
            height = src.height_m
        if not a.get("masts"):
            raise ToolError("Choose the mast table (CSV): name, lat, lon, height_m, mean_ws.")
        masts = cor.read_masts(a["masts"])
        range_km = float(a.get("range_km") or cor.RANGE_KM)
        res = cor.assess(src, masts, range_km)
        point = None
        if a.get("lat") not in (None, "") and a.get("lon") not in (None, ""):
            point = cor.at_point(src, res, float(a["lat"]), float(a["lon"]), height)
    except cor.CorrectionError as e:
        raise ToolError(str(e)) from e

    used, t = res["used"], res["test"]
    cautions = ["Screening estimates: a corrected map carries the masts' own uncertainty, and a correction "
                "tested on few masts can mislead. The map as it was is kept beside every corrected value."]
    for x in res["left_out"]:
        cautions.append(f"{x['name']} was not used: {x['why']}.")
    if src.kind == "atlas" and any(abs(m["height_m"] - height) > cor.HEIGHT_TOL_M for m in used):
        cautions.append(f"Each mast's ratio was taken at its own height and is applied at {height:g} m: the atlas's error is "
                        "taken to be the same at both heights.")
    close = [m["name"] for m in used if m["nearest_other_km"] is not None and m["nearest_other_km"] < 1.0]
    if close:
        cautions.append(f"{', '.join(close)} stand{'s' if len(close) == 1 else ''} within 1 km of another mast: such pairs test "
                        "each other generously.")
    far = [m["name"] for m in used if m["nearest_other_km"] is not None and m["nearest_other_km"] > 3 * range_km]
    if far:
        cautions.append(f"{', '.join(far)} {'is' if len(far) == 1 else 'are'} more than {3 * range_km:g} km from any other mast: "
                        f"{'its' if len(far) == 1 else 'their'} distance-weighted values are close to the one factor.")

    s = res["at_masts"]
    lead = (f"At {len(used)} mast{'s' if len(used) != 1 else ''} the map stood {abs(s['bias_pct']):.1f} % "
            f"{'low' if s['bias_pct'] < 0 else 'high'} on average (mean error {s['mae_pct']:.1f} %).")
    if t["tested"]:
        ts = t["stats"]
        test_line = (f" Each mast predicted from the others only: as mapped {ts['original']['mae_pct']:.1f} %, one factor "
                     f"{ts['one_factor']['mae_pct']:.1f} % ({t['one_factor_verdict']}), distance-weighted "
                     f"{ts['weighted']['mae_pct']:.1f} % ({t['weighted_verdict']}).")
    else:
        test_line = f" Too few masts to test a correction ({cor.MIN_TEST} are needed): the corrected values are untested."
        cautions.append(f"Only {len(used)} mast{'s' if len(used) != 1 else ''} could be used: a correction cannot be tested by "
                        "leaving masts out, so nothing says whether it helps.")
    point_line = ""
    if point:
        point_line = (f" At the point: {point['original_ms']:.2f} m/s as mapped, {point['one_factor_ms']:.2f} by one factor, "
                      f"{point['weighted_ms']:.2f} distance-weighted (nearest mast {point['nearest_mast']}, "
                      f"{point['nearest_mast_km']:.1f} km).")

    tiles = [{"k": "Masts compared", "v": str(len(used)), "s": f"of {len(masts)} given; map at {src.heights()}"},
             {"k": "Map at the masts", "v": f"{s['bias_pct']:+.1f} %", "s": f"mean error {s['mae_pct']:.1f} %, before any correction"},
             {"k": "One factor", "v": f"× {res['factor']:.3f}", "s": "median of measured over mapped"}]
    if t["tested"]:
        ts = t["stats"]
        tiles += [{"k": "One factor, tested", "v": f"{ts['one_factor']['mae_pct']:.1f} %",
                   "s": f"{t['one_factor_verdict']}: as mapped {ts['original']['mae_pct']:.1f} %; better at {t['one_factor_better_at']} "
                        f"of {ts['original']['n']}"},
                  {"k": "Distance-weighted, tested", "v": f"{ts['weighted']['mae_pct']:.1f} %",
                   "s": f"{t['weighted_verdict']}: better at {t['weighted_better_at']} of {ts['original']['n']}"}]
    if point:
        tiles.append({"k": f"At the point, {height:g} m", "v": f"{point['weighted_ms']:.2f} m/s",
                      "s": f"distance-weighted; as mapped {point['original_ms']:.2f}, one factor {point['one_factor_ms']:.2f}"})

    by_name = {r["name"]: r for r in t["rows"]}
    rows = []
    for m in used:
        r = by_name.get(m["name"], {})
        rows.append([m["name"], f"{m['height_m']:g}", round(m["mean_ws"], 2), round(m["map_ws"], 2), round(m["error_pct"], 1),
                     "–" if m["nearest_other_km"] is None else round(m["nearest_other_km"], 1),
                     *[("–" if k not in r else round(r[k], 1)) for k in ("one_factor_pct", "weighted_pct")]])
    tables = [{"title": "Each mast", "head": ["Mast", "Height, m", "Measured, m/s", "Mapped, m/s", "Map error, %", "Nearest other mast, km",
                                              "One factor, error left out, %", "Distance-weighted, error left out, %"],
               "rows": rows, "note": "'Left out': the mast predicted from the other masts only, never from itself."}]
    if t["tested"]:
        ts = t["stats"]
        tables.append({"title": "Test by leaving each mast out", "head": ["", "Bias, %", "Mean error, %", "RMSE, %", "Within ±10 %", "Within ±15 %", "Verdict"],
                       "rows": [[lab, round(ts[k]["bias_pct"], 1), round(ts[k]["mae_pct"], 1), round(ts[k]["rmse_pct"], 1),
                                 ts[k]["within_10"], ts[k]["within_15"], v]
                                for lab, k, v in (("As mapped", "original", "the reference"),
                                                  ("One factor", "one_factor", t["one_factor_verdict"]),
                                                  ("Distance-weighted", "weighted", t["weighted_verdict"]))],
                       "note": f"'Improved' and 'worse' mean a change of the mean error of {cor.VERDICT_PP:g} percentage points or "
                               "more; no ranking beyond that."})
    tables.append(_assumption_table({"range_km": range_km}))

    files = []
    with open(out / "masts.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "lat", "lon", "height_m", "measured_ms", "mapped_ms", "map_error_pct", "ratio", "nearest_other_km",
                    "left_out_one_factor_pct", "left_out_weighted_pct"])
        for m in used:
            r = by_name.get(m["name"], {})
            w.writerow([m["name"], m["lat"], m["lon"], m["height_m"], m["mean_ws"], round(m["map_ws"], 4), round(m["error_pct"], 3),
                        round(m["ratio"], 5), "" if m["nearest_other_km"] is None else round(m["nearest_other_km"], 3),
                        "" if "one_factor_pct" not in r else round(r["one_factor_pct"], 3),
                        "" if "weighted_pct" not in r else round(r["weighted_pct"], 3)])
    files.append({"file": "masts.csv", "what": "Each mast: measured, mapped, the ratio and the test"})
    maps = {}
    if a.get("write_maps", True):
        try:
            extra = [(point["lat"], point["lon"])] if point else []
            g, orig, one, wtd = cor.corrected_maps(src, res, height, float(a.get("margin_km") or 10.0), extra)
            for stem, vals, what in (("map_as_given", orig, "The map as given, over the same area"),
                                     ("map_one_factor", one, "Corrected by one factor"),
                                     ("map_distance_weighted", wtd, "Corrected by the masts, weighted by distance")):
                p = gridfile.write_geo(out / f"{stem}_{height:g}m", g, vals)
                files.append({"file": p.name, "what": what + f", {height:g} m (WGS84)"})
            with np.errstate(invalid="ignore"):
                change = 100.0 * (wtd / orig - 1.0)
            maps = {"cells": int(g["nx"] * g["ny"]), "weighted_change_min_pct": float(np.nanmin(change)),
                    "weighted_change_max_pct": float(np.nanmax(change))}
        except cor.CorrectionError as e:
            cautions.append(str(e))
    notes = [f"Map: {src.name}" + (f" at {height:g} m" if src.kind == "atlas" else f", {height:g} m") + ".",
             "Each mast's mean must be long-term (a full year or more, corrected): a short or seasonal mean moves every "
             "corrected value.", "Nothing here replaces a mast at the site: it says how far the map can be trusted near the masts given."]
    common = cor.common_error([m["ratio"] for m in used])
    if "same_way" in common:
        notes.insert(0, f"Do the masts err the same way? Their mean error is {common['times_its_uncertainty']:.1f} times its own uncertainty, and they scatter by {common['scatter_pct']:.0f} % round it. "
                     + ("That is a common error, which a factor can take out." if common["same_way"] else
                        "They err in different ways, so a factor carries the error of some to others. The map as it is may be the better choice here."))
    data = {"common_error": common, "masts_used": len(used), "masts_given": len(masts), "left_out": res["left_out"], "factor": res["factor"],
            "range_km": range_km, "at_masts": s, "test": {k: v for k, v in t.items() if k != "rows"}, "test_rows": t["rows"],
            "point": point, "maps": maps, "height_m": height,
            "masts": [{k: m[k] for k in ("name", "lat", "lon", "height_m", "mean_ws", "map_ws", "ratio", "error_pct")} for m in used]}
    return {"headline": lead + test_line + point_line, "tiles": tiles, "tables": tables, "cautions": cautions, "notes": notes,
            "files": files, "data": data,
            "models_used": [src.model, "correction:one_factor", "correction:distance_weighted"] if src.kind == "atlas"
            else ["correction:one_factor", "correction:distance_weighted"]}


register(Tool(
    "map_correction", "Correct a wind map with masts", "Design",
    "Compare the Global Wind Atlas, or any wind map, with masts' long-term means; correct it two ways and test each by "
    "predicting every mast from the others. The map as given is kept beside the corrected ones.",
    [Param("source", "Map", "choice", default="atlas", choices=("atlas", "file"), words={"atlas": "Global Wind Atlas files", "file": "A wind map of mine"},
           help="A wind map of yours is one wind-speed raster (GeoTIFF or ESRI ASCII grid) in latitude and longitude, such as the one a project writes for QGIS."),
     Param("atlas_dir", "Folder with the Global Wind Atlas files", "folder",
           help="Wind speed GeoTIFFs at one or more heights (names like KEN_wind-speed_100m.tif)."),
     Param("map_file", "Map file", "file", help="A GeoTIFF or an ESRI ASCII grid in latitude and longitude (WGS84)."),
     Param("map_height_m", "Height of the wind in the map file", "number", unit="m", low=2, high=400),
     Param("masts", "Mast table (CSV)", "file", required=True,
           help="name, lat, lon, height_m, mean_ws: the long-term mean wind speed measured at each mast, in m/s."),
     Param("height_m", "Height of the corrected map (atlas)", "number", default=100.0, unit="m", low=10, high=300),
     Param("lat", "A point to give the wind at, latitude", "number", low=-90, high=90),
     Param("lon", "A point to give the wind at, longitude", "number", low=-180, high=180),
     Param("range_km", "Distance at which a mast and the one factor weigh the same", "number", default=cor.RANGE_KM, unit="km",
           low=1, high=500, advanced=True),
     Param("margin_km", "Map round the masts, margin", "number", default=10.0, unit="km", low=0, high=200, advanced=True),
     Param("write_maps", "Write the corrected maps", "bool", default=True, advanced=True)],
    run, gives="How far the map stands from the masts, two corrected maps with the map as given beside them, a test of each "
               "correction on the masts, and the wind at a point three ways.",
    label="Experimental", example=_example))
