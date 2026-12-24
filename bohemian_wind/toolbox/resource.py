"""A wind climate for a place without a mast, on its own: from the Global Wind Atlas or from a table of sectors."""
from __future__ import annotations

from pathlib import Path

from .. import climate as _climate
from .. import resource
from . import Param, Tool, ToolError, register


def _example(folder: Path) -> dict:
    """An invented table: twelve sectors, most of the wind from the east."""
    folder.mkdir(parents=True, exist_ok=True)
    t = folder / "wind_table.csv"
    freq = [3, 4, 9, 22, 14, 6, 4, 5, 9, 12, 8, 4]
    a = [6.0, 6.4, 7.6, 9.1, 8.4, 6.8, 6.0, 6.2, 7.0, 7.8, 7.0, 6.2]
    t.write_text("height_m,100\ncentre_deg,frequency,A,k\n" + "".join(f"{i * 30},{f},{x},2.2\n" for i, (f, x) in enumerate(zip(freq, a))),
                 encoding="utf-8")
    return {"source": "table", "table": str(t)}


def run(a: dict, out: Path, log) -> dict:
    site = {"lat": a.get("lat"), "lon": a.get("lon")}
    try:
        if a["source"] == "atlas":
            if a.get("lat") is None or a.get("lon") is None:
                raise ToolError("Give the latitude and longitude of the point.")
            rose = a.get("rose_file") or None
            clim = resource.atlas_climate(a.get("atlas_dir"), float(a["lat"]), float(a["lon"]), float(a["height_m"]), site, rose)
        else:
            if not a.get("table"):
                raise ToolError("Choose the wind table (CSV).")
            clim = resource.table_climate(a["table"], site)
    except resource.ResourceError as e:
        raise ToolError(str(e)) from e
    _climate.save(out / "climate.json", clim)
    src = clim["source"]
    rows = [[f"{s['centre']:g}", round(100 * s["freq"], 1), round(s["mean"], 2), round(s["A"], 2), round(s["k"], 2)] for s in clim["sectors"]]
    sh = clim["shear"]
    return {
        "headline": f"{clim['mean_ws']:.2f} m/s at {clim['height_m']:g} m from {src['name'].split(',')[0]}. Not measured: an "
                    f"indication, which may stand {src['speed_uncertainty_pct']:g} % or more from what a mast would give.",
        "tiles": [{"k": "Mean wind speed", "v": f"{clim['mean_ws']:.2f} m/s", "s": f"at {clim['height_m']:g} m, not measured"},
                  {"k": "Low and high case", "v": f"± {src['speed_uncertainty_pct']:g} %", "s": "a sensitivity case, provisional: not a statistical uncertainty; no exceedance level follows"},
                  {"k": "Weibull shape", "v": f"{clim['weibull_k']:.2f}", "s": src["weibull_k"]},
                  {"k": "Shear exponent", "v": "–" if sh["alpha"] is None else f"{sh['alpha']:.3f}", "s": sh["basis"]}],
        "tables": [{"title": "Wind by direction", "head": ["Sector centre, deg", "Frequency, %", "Mean, m/s", "Weibull A, m/s", "Weibull k"],
                    "rows": rows}],
        "cautions": ["No wind was measured: use this to choose where to measure, not to plan on."] + list(src.get("cautions") or []),
        "notes": [f"Wind rose: {src['rose']}.", f"Source: {src['credit']}.",
                  "To carry this into a project, choose 'No mast yet' under 'Where the wind comes from' in Mast data and give the same source."],
        "files": [{"file": "climate.json", "what": "The wind climate, in the form the later steps read"}],
        "data": {"mean_ws": clim["mean_ws"], "height_m": clim["height_m"], "weibull_k": clim["weibull_k"], "alpha": sh["alpha"],
                 "measured": False, "speed_uncertainty_pct": src["speed_uncertainty_pct"]},
        "models_used": ["resource:atlas_point" if a["source"] == "atlas" else "resource:table"],
    }


register(Tool(
    "wind_climate", "Wind at a place without a mast", "Explore",
    "The wind climate at a point from the Global Wind Atlas, or from a table of sectors: mean, rose, Weibull and shear. An indication, not a measurement.",
    [Param("source", "Source", "choice", default="atlas", choices=("atlas", "table"), words={"atlas": "Global Wind Atlas files", "table": "A table of the wind by direction"}),
     Param("lat", "Latitude", "number", low=-90, high=90), Param("lon", "Longitude", "number", low=-180, high=180),
     Param("atlas_dir", "Folder with the Global Wind Atlas files", "folder",
           help="GeoTIFF wind speed layers from globalwindatlas.info at one or more heights; the Weibull shape layer too if you have it."),
     Param("height_m", "Height of the wind", "number", default=100.0, unit="m", low=10, high=300),
     Param("rose_file", "NASA POWER daily file for the wind rose", "file", advanced=True,
           help="Daily WS50M and WD50M (JSON) from power.larc.nasa.gov. Without it every direction is given the same wind."),
     Param("table", "Wind table (CSV)", "file", help="A line for each direction: centre_deg, frequency, A, k (or mean_ws), and a line 'height_m,100'.")],
    run, gives="The mean wind speed with a low and a high case, the wind by direction, and a climate file a project can use.",
    label="Experimental", example=_example))
