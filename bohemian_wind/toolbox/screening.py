"""Noise and shadow flicker from turbine positions and homes alone: no mast, no wind map, no layout step."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np

from . import Param, Tool, ToolError, common, register

TERRAIN = Param("terrain", "Terrain heights", "choice", default="srtm", choices=("srtm", "flat"), words=common.heights("srtm", "flat"),
                help=f"{common.HEIGHTS_KEPT} Flat ground works offline.")
TURBINES = Param("turbines", "Turbine positions", "file", required=True, help=f"One point per turbine: {common.POINT_FILES}.")
HOMES = Param("homes", "Homes", "file", required=True, help=f"One point per home: {common.POINT_FILES}.")


def _example(folder: Path) -> dict:
    """Four turbines in a row and homes on a line away from them, on flat ground at an invented place."""
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0 = -5.0, 35.0
    t = folder / "turbines.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{lat0 + 0.004 * i:.6f},{lon0:.6f}\n" for i in range(4)), encoding="utf-8")
    h = folder / "homes.csv"
    h.write_text("name,latitude,longitude\n" + "".join(f"Home {int(d)} m,{lat0 + 0.006:.6f},{lon0 - d / 110_500.0:.6f}\n"
                                                         for d in (350, 500, 700, 1000, 1500, 2500)), encoding="utf-8")
    return {"turbines": str(t), "homes": str(h), "terrain": "flat"}


def _place(a: dict, log):
    turbines = common.latlon_points(a["turbines"], "T", "turbines")
    homes = common.latlon_points(a["homes"], "H", "homes")
    lat0, lon0 = common.centre_of(turbines)
    half = common.span_km(turbines, homes, lat0, lon0) + 1.0
    if half > 40:
        raise ToolError(f"The homes and turbines spread over {2 * half:.0f} km: are both files in the same place, with "
                        "latitude and longitude the right way round?")
    res = 30.0 if half <= 12 else 60.0 if half <= 25 else 90.0
    grid = common.grid_for(lat0, lon0, half, res, a["terrain"], log=log)
    turbines = [{**p, "id": p["name"]} for p in common.locate(turbines, grid)]
    return grid, turbines, common.locate(homes, grid)


def _maps(kind: str, out: Path, grid, turbines, homes, **kw) -> list:
    try:
        from .. import maps  # noqa: PLC0415
        fn = maps.noise_map if kind == "noise" else maps.flicker_map
        if kind == "noise":
            fn(grid, kw["levels"], turbines, homes, out / "noise_map.png", limit=kw["limit"], theme="light", subtitle=kw["subtitle"])
            return [{"file": "noise_map.png", "alt": "Map of the noise level round the turbines, with the homes"}]
        fn(grid, turbines, homes, out / "flicker_map.png", rotor_m=kw["rotor_m"], theme="light", subtitle=kw["subtitle"])
        return [{"file": "flicker_map.png", "alt": "Map of the homes with shadow flicker round the turbines"}]
    except Exception:  # noqa: BLE001  (a map is a help, not the result)
        return []


def run_noise(a: dict, out: Path, log) -> dict:
    from ..environment import noise  # noqa: PLC0415
    grid, turbines, homes = _place(a, log)
    flat = a["terrain"] == "flat"
    gpg = bool(a["terrain_corrections"]) and not flat
    if a["terrain_corrections"] and flat:
        log("The terrain corrections need terrain heights: left out on flat ground.")
    nz = noise.at_receptors(grid, turbines, homes, a["hub_m"], a["sound_power_dba"], limit=a["limit_dba"],
                            terrain_corrections_on=gpg, rotor_m=a["rotor_m"])
    rows = nz["receptors"]
    common.write_csv(out / "noise_at_homes.csv",
                     ["home", "latitude", "longitude", "level_dba", "level_plus_uncertainty_dba", "limit_dba", "over_limit",
                      "nearest_turbine", "distance_m", "level_dba_2_decimals", "borderline"],
                     [[r["name"], r["lat"], r["lon"], r["level_dba"], r["level_plus_uncertainty_dba"], a["limit_dba"],
                       "yes" if r["over_limit"] else "no", r["nearest_turbine"], r["distance_m"], r.get("level_dba_precise", ""),
                       "yes" if r.get("borderline") else "no"] for r in rows])
    images = []
    if a["map"]:
        levels = noise.on_grid(grid, turbines, a["hub_m"], a["sound_power_dba"], terrain_corrections_on=gpg, rotor_m=a["rotor_m"])
        images = _maps("noise", out, grid, turbines, rows, levels=levels, limit=a["limit_dba"],
                       subtitle=f"{len(turbines)} turbines at {a['sound_power_dba']:g} dB(A); " + ("flat ground assumed" if flat else grid.source or "terrain"))
    over, unc = nz["over_limit"], nz["over_limit_with_uncertainty"]
    return {"headline": f"{over} of {len(rows)} homes over {a['limit_dba']:g} dB(A); the highest level is {nz['highest_dba']:.1f} dB(A).",
            "tiles": [{"k": "Homes over the limit", "v": str(over), "s": f"of {len(rows)}; limit {a['limit_dba']:g} dB(A)"},
                      {"k": "Highest level", "v": f"{nz['highest_dba']:.1f} dB(A)", "s": rows[0]["name"]},
                      {"k": "Over with the uncertainty added", "v": str(unc), "s": f"+{nz['uncertainty_db']:g} dB"},
                      {"k": "Nearest home", "v": f"{nz['nearest_home_m']:.0f} m", "s": "from a turbine"}],
            "tables": [{"title": "Homes, loudest first", "head": ["Home", "Level, dB(A)", "With uncertainty", "Nearest turbine", "Distance, m", "Over the limit"],
                        "rows": [[r["name"], f"{r['level_dba']:.1f}", f"{r['level_plus_uncertainty_dba']:.1f}", r["nearest_turbine"],
                                  f"{r['distance_m']:.0f}", "yes" if r["over_limit"] else "borderline" if r.get("borderline") else "no"] for r in rows[:200]],
                        "note": nz["method"] + "."}],
            "cautions": (["Flat ground was assumed: a valley between a turbine and a home raises the level, a hill between them lowers it."] if flat else []),
            "notes": ["The sound power level is your figure: take it from the turbine supplier for the wind speed the limit applies to.",
                      "A noise study for a permit follows the country's own rules; this is a screening."],
            "files": [{"file": "noise_at_homes.csv", "what": "Every home with its level"}] + [{"file": i["file"], "what": "The map"} for i in images],
            "images": images, "models_used": ["noise:iso9613"],
            "data": {k: nz[k] for k in ("over_limit", "over_limit_with_uncertainty", "highest_dba", "n_receptors", "nearest_home_m", "borderline", "method")}
            | {"homes": [{k: r[k] for k in ("name", "level_dba", "level_dba_precise", "over_limit", "distance_m", "nearest_turbine")} for r in rows[:500]]}}


def run_flicker(a: dict, out: Path, log) -> dict:
    from ..environment import flicker  # noqa: PLC0415
    grid, turbines, homes = _place(a, log)
    flat = a["terrain"] == "flat"
    hides = bool(a["terrain_hides"]) and not flat
    year = int(a["year"] or date.today().year + 1)
    fl = flicker.at_receptors(grid, turbines, homes, a["hub_m"], a["rotor_m"], year, step_min=1,
                              limit_hours_year=a["limit_hours_year"], limit_min_day=a["limit_min_day"], terrain_hides=hides)
    rows = fl["receptors"]
    common.write_csv(out / "flicker_at_homes.csv",
                     ["home", "latitude", "longitude", "hours_per_year_worst_case", "max_minutes_per_day", "days_with_flicker",
                      "over_limit", "turbines", "nearest_turbine_m"],
                     [[r["name"], r["lat"], r["lon"], r["hours_per_year"], r["max_minutes_per_day"], r["days_with_flicker"],
                       "yes" if r["over_limit"] else "no", " ".join(r["turbines"]), r["nearest_turbine_m"]] for r in rows])
    images = _maps("flicker", out, grid, turbines, rows, rotor_m=a["rotor_m"],
                   subtitle=f"{len(turbines)} turbines, rotor {a['rotor_m']:g} m, year {year}; worst case") if a["map"] else []
    return {"headline": f"{fl['over_limit']} of {len(rows)} homes over a limit; {fl['with_any_flicker']} with any flicker "
                        f"(worst case {fl['highest_hours'] or 0:.0f} hours a year).",
            "tiles": [{"k": "Homes over a limit", "v": str(fl["over_limit"]), "s": f"{a['limit_hours_year']:g} h a year or {a['limit_min_day']:g} min a day"},
                      {"k": "Homes with any flicker", "v": str(fl["with_any_flicker"]), "s": f"of {len(rows)}"},
                      {"k": "Most hours a year", "v": f"{fl['highest_hours'] or 0:.1f} h", "s": rows[0]["name"] if rows else ""},
                      {"k": "Most minutes in a day", "v": f"{fl['highest_minutes_day'] or 0:.0f} min", "s": "worst case"}],
            "tables": [{"title": "Homes, most hours first", "head": ["Home", "Hours a year", "Most minutes in a day", "Days", "Turbines", "Over a limit"],
                        "rows": [[r["name"], f"{r['hours_per_year']:.1f}", f"{r['max_minutes_per_day']:.0f}", r["days_with_flicker"],
                                  " ".join(r["turbines"]), "yes" if r["over_limit"] else "no"] for r in rows[:200]],
                        "note": fl["method"] + "."}],
            "cautions": ["Worst case: the sun always shines, the rotor always turns and always faces the home, and no tree, wall or "
                         "curtain is in between. The hours a home really sees are fewer."],
            "notes": ["Flat ground was assumed." if flat else "Ground heights of the turbines and homes come from the terrain."],
            "files": [{"file": "flicker_at_homes.csv", "what": "Every home with its hours"}] + [{"file": i["file"], "what": "The map"} for i in images],
            "images": images, "models_used": ["flicker:astronomical"],
            "data": {k: fl[k] for k in ("over_limit", "with_any_flicker", "highest_hours", "highest_minutes_day", "n_receptors", "method", "year")}
            | {"homes": [{k: r[k] for k in ("name", "hours_per_year", "max_minutes_per_day", "over_limit")} for r in rows[:500]]}}


_HUB = Param("hub_m", "Hub height", "number", default=120.0, unit="m", low=20, high=250)
_ROTOR = Param("rotor_m", "Rotor diameter", "number", default=150.0, unit="m", low=20, high=300)
_MAP = Param("map", "Draw a map", "bool", default=True, advanced=True)

register(Tool(
    "noise", "Noise at homes", "Design",
    "The noise level at every home from turbine positions alone. No mast, wind map or project needed.",
    [TURBINES, HOMES, _HUB, _ROTOR,
     Param("sound_power_dba", "Sound power level of a turbine", "number", default=105.0, unit="dB(A)", low=85, high=120),
     Param("limit_dba", "Noise limit at a home", "number", default=45.0, unit="dB(A)", low=20, high=80), TERRAIN,
     Param("terrain_corrections", "Terrain corrections (valleys and hidden blade tips)", "bool", default=False, advanced=True,
           help="The corrections of the UK Institute of Acoustics' Good Practice Guide. They need terrain heights."), _MAP],
    run_noise, gives="Each home's level against the limit, a table and a map.", label="Calculation-verified", example=_example))

register(Tool(
    "flicker", "Shadow flicker at homes", "Design",
    "Worst-case shadow flicker at every home from turbine positions alone. No mast, wind map or project needed.",
    [TURBINES, HOMES, _HUB, _ROTOR,
     Param("limit_hours_year", "Limit, hours a year", "number", default=30.0, low=0, high=500),
     Param("limit_min_day", "Limit, minutes a day", "number", default=30.0, low=0, high=600),
     Param("year", "Year", "integer", low=1950, high=2099, advanced=True, help="Default: next year."), TERRAIN,
     Param("terrain_hides", "Hills can hide the sun", "bool", default=False, advanced=True, help="Needs terrain heights."), _MAP],
    run_flicker, gives="Each home's hours a year and minutes a day against the limits, a table and a map.", label="Calculation-verified",
    example=_example))
