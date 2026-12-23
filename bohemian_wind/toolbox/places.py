"""Turbines of several farms, homes and viewpoints, read with what else their file says of them (farm, hub height, class ...)."""
from __future__ import annotations

import csv
from pathlib import Path

from . import Param, ToolError, common

NEIGHBOURS = Param("neighbours", "Turbines of neighbouring farms", "file", advanced=False,
                   help=f"One point per turbine ({common.POINT_FILES}); columns or fields farm, hub_m and rotor_m if they differ from yours.")


def read(path, prefix: str, what: str) -> list:
    """Points as common.latlon_points gives them, each with "more": every other column of a CSV or field of a layer, by
    its name in small letters."""
    pts = common.latlon_points(path, prefix, what)
    more = []
    if Path(path).suffix.lower() == ".csv":
        with open(path, encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh):
                low = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k is not None and not isinstance(v, list)}
                try:
                    float(next(low[k] for k in ("lat", "latitude", "y") if k in low)), float(next(low[k] for k in ("lon", "long", "lng", "longitude", "x") if k in low))
                except (ValueError, StopIteration):
                    continue                                                  # the rows latlon_points leaves out
                more.append(low)
    else:
        more = [{str(k).lower(): v for k, v in (f.props or {}).items()} for f in common.features(path) if f.kind == "point"]
    if len(more) != len(pts):
        more = [{} for _ in pts]
    return [{**p, "more": m} for p, m in zip(pts, more)]


def number(p: dict, key: str, low: float, high: float):
    """A figure from a point's other columns, or None."""
    v = p["more"].get(key)
    if v in (None, ""):
        return None
    try:
        x = float(str(v).replace(",", "."))
    except ValueError:
        raise ToolError(f"{p['name']}: {key} is not a number ({v!r}).") from None
    if not low <= x <= high:
        raise ToolError(f"{p['name']}: {key} is {x:g}; it must be from {low:g} to {high:g}.")
    return x


def turbines(path, neighbours, hub_m: float, rotor_m: float) -> list:
    """Every turbine with "own", "farm", "type", "hub_m" and "rotor_m". A name used twice gets its farm in front."""
    out = []
    for f, own in ((path, True), (neighbours, False)):
        if not f:
            continue
        for p in read(f, "T" if own else "N", "turbines"):
            farm = str(p["more"].get("farm") or ("Your farm" if own else "Neighbour"))
            out.append({"name": p["name"], "lat": p["lat"], "lon": p["lon"], "own": own, "farm": farm, "type": str(p["more"].get("type") or "").lower(),
                        "hub_m": number(p, "hub_m", 20, 250) or hub_m, "rotor_m": number(p, "rotor_m", 10, 300) or rotor_m, "more": p["more"]})
    seen = [t["name"] for t in out]
    for t in out:
        if seen.count(t["name"]) > 1:
            t["name"] = f"{t['farm']} {t['name']}"
        t["id"] = t["name"]
    return out


def on_the_ground(turbs: list, points: list, terrain: str, log, margin_km: float = 1.0, most_km: float = 40.0, res: float | None = None) -> tuple:
    """(grid, turbines, points) with x and y, on terrain that reaches margin_km past them all."""
    lat0, lon0 = common.centre_of([t for t in turbs if t.get("own", True)] or turbs)
    half = common.span_km(turbs, points, lat0, lon0) + margin_km
    if half > most_km:
        raise ToolError(f"The points spread over {2 * half:.0f} km: are the files in the same place, with latitude and longitude the right way round?")
    res = res or (30.0 if half <= 12 else 60.0 if half <= 25 else 90.0)
    grid = common.grid_for(lat0, lon0, half, res, terrain, log=log)
    return grid, common.locate(turbs, grid), common.locate(points, grid)
