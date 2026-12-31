"""Several sites side by side: the same site check on every boundary of one file, in one table. No score, no ranking."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .. import evidence as ev
from . import Param, Tool, ToolError, common, register
from . import sitecheck as one
from .sitecheck import BOTH, ONE, example_answer, example_buildings, said_mw

MOST = 40            # boundaries in one file
MOST_ASKED = 12      # boundaries the public map is asked for in one run: each is a request to a free server


def outlines(path) -> list:
    """The closed areas of a file as [{"name", "rings"}] (the outline, then its holes), in the file's order; a name used twice is numbered."""
    out = []
    for i, f in enumerate(f for f in common.features(path) if f.kind == "polygon"):
        out.append({"name": str(f.name or f"Site {i + 1}").strip(), "rings": [[tuple(p) for p in r] for r in f.coords]})
    if len(out) < 2:
        raise ToolError(f"{Path(path).name} holds {len(out)} closed area{'' if len(out) == 1 else 's'}: two or more boundaries are needed to compare. "
                        "For one site, use Site check from a boundary.")
    if len(out) > MOST:
        raise ToolError(f"{Path(path).name} holds {len(out)} closed areas; at most {MOST} are compared in one run.")
    seen: dict = {}
    names = [s["name"] for s in out]
    for s in out:
        n = s["name"]
        seen[n] = seen.get(n, 0) + 1
        if names.count(n) > 1:
            s["name"] = f"{n} ({seen[n]})"
    return out


def _state(lines: list, topic: str) -> str:
    return next((x["state"] for x in lines if x["topic"].lower().startswith(topic)), ev.UNKNOWN)


def _example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    d = 1 / 111.0

    def box(name, lat, lon, ns, ew):
        ring = [[lon - ew * d, lat - ns * d], [lon + ew * d, lat - ns * d], [lon + ew * d, lat + ns * d], [lon - ew * d, lat + ns * d], [lon - ew * d, lat - ns * d]]
        return {"type": "Feature", "properties": {"name": name}, "geometry": {"type": "Polygon", "coordinates": [ring]}}
    b = folder / "three_invented_sites.geojson"
    b.write_text(json.dumps({"type": "FeatureCollection", "features": [box("Village side (invented)", -5.0, 35.0, 2, 2), box("Open side (invented)", -4.96, 35.0, 1.5, 2.5),
                                                                       box("Small block (invented)", -5.03, 35.03, 1, 1)]}), encoding="utf-8")
    m = folder / "map_answer.json"
    m.write_text(json.dumps(example_answer(-5.0, 35.0)), encoding="utf-8")
    return {"boundaries": str(b), "map": "file", "map_file": str(m), "buildings_file": str(example_buildings(folder)), "terrain": "flat"}


def run(a: dict, out: Path, log) -> dict:
    from . import coerce, get  # noqa: PLC0415
    sites = outlines(a["boundaries"])
    if a["map"] == "download" and len(sites) > MOST_ASKED:
        raise ToolError(f"The public map is asked once for every site: at most {MOST_ASKED} in one run, and this file holds {len(sites)}. "
                        "Split the file, or set the map to 'file' or 'none'.")
    shared = {k: a.get(k) for k in ("map", "map_file", "buildings", "buildings_file", "terrain", "atlas_dir", "wind_height_m", "profile", "home_setback_m", "road_setback_m",
                                    "line_setback_m", "slope_exclude", "density_mw_km2")}
    tool, got = get("site_check"), []
    for i, s in enumerate(sites):
        log(f"{s['name']} ({i + 1} of {len(sites)}) ...")
        d = out / f"{i + 1:02d}_{re.sub(r'[^A-Za-z0-9]+', '_', s['name']).strip('_')[:40] or 'site'}"
        d.mkdir(parents=True, exist_ok=True)
        b = d / "boundary_given.geojson"
        b.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": s["name"]},
                     "geometry": {"type": "Polygon", "coordinates": [[[lon, lat] for lat, lon in r] for r in s["rings"]]}}]}), encoding="utf-8")
        r = one.run(coerce(tool, {**shared, "boundary": str(b), "name": s["name"], "draw": True}), d, log)
        got.append({"name": s["name"], "folder": d.name, "record": r, "res": r["data"]})
    names = [g["name"] for g in got]

    def line(label, fn):
        return [label] + [fn(g["res"]) for g in got]
    asked = a["map"] != "none"
    rows = [line("Inside the boundary, km²", lambda r: f"{r['site_km2']:.1f}"),
            line("Land left by the rules, km²", lambda r: f"{r['left_km2']:.1f} ({r['left_share_pct']:.0f} %)"),
            line("Room for about, MW (an assumption)", lambda r: said_mw(r["capacity"]).replace(" MW", "")),
            line("Steeper than the slope threshold, km²", lambda r: f"{r['challenging']['site_km2']:.1f}" if r["challenging"]["known"] else "not known"),
            line("Wind as the atlas models it, m/s", lambda r: f"{r['wind']['mean_ms']:.1f} ({r['wind']['low_ms']:.1f} to {r['wind']['high_ms']:.1f})" if r["wind"] else "not known"),
            line("Mapped buildings inside", lambda r: f"{r['homes_inside']:,}" if r["homes_inside"] is not None else "not known"),
            line("Nearest mapped substation, km from the centre", lambda r: f"{r['nearest_substation_km']:.1f}" if r["nearest_substation_km"] is not None else "none mapped" if asked else "not known"),
            line("Protected areas", lambda r: _state(r["evidence"], "protected")),
            line("How complete the map is", lambda r: r["map_quality"]["verdict"]),
            line("Topics not settled", lambda r: len(ev.weakest(r["evidence"])))]
    common.write_csv(out / "sites_side_by_side.csv", ["figure"] + names, rows)
    mw = [g["res"]["capacity"]["mw"] for g in got if g["res"]["capacity"]["mw"] is not None]
    held = [g for g in got if g["res"]["capacity"]["held_back"]]
    cautions = ["The capacity is the land left times one assumed density: it says nothing about the wind, the grid or who owns the land."]
    if any(g["res"]["wind"] is None for g in got):
        cautions.append("The wind is not known at every site: choose the folder with the Global Wind Atlas files to have it in the table.")
    if not asked:
        cautions.append(f"The map was not asked, so {'' if a.get('buildings_file') else 'homes, '}roads, power lines and protected areas are unknown at every site.")
    why: dict = {}                                 # a list of buildings can cover some of the sites and not the others: each group with its own reason
    for g in held:
        why.setdefault((g["res"]["capacity"]["held_back"], g["res"]["capacity"]["second_source_says"]), []).append(g["name"])
    cautions[:0] = [f"No capacity is given yet for {'any site' if len(names_) == len(got) else ', '.join(names_)}: {held_back}. " + (f"{says} " if says else "")
                    + "Ask both sources, or choose a list of buildings of your own that covers every site." for (held_back, says), names_ in why.items()]
    return {
        "headline": f"{len(got)} sites checked the same way: " + (f"room for about {min(mw):.0f} to {max(mw):.0f} MW each" + (f", and none given for {len(held)} of them yet" if held else "") if mw else "no capacity is given yet: the buildings were not asked of two sources that speak of these places") + ". Nothing is scored or ranked.",
        "tiles": [{"k": g["name"], "v": said_mw(g["res"]["capacity"]), "s": f"{g['res']['left_km2']:.1f} of {g['res']['site_km2']:.1f} km² left; {len(ev.weakest(g['res']['evidence']))} topics not settled"} for g in got[:8]],
        "tables": [{"title": "The sites side by side", "head": ["Figure"] + names, "rows": rows,
                    "note": "In the order of the file. A single score would hide which line is weak, so none is given."}],
        "cautions": cautions,
        "notes": ["Every site had the same rules, distances and map source. Its own record holds the assumptions and what is open."],
        "files": [{"file": "sites_side_by_side.csv", "what": "The table"}] + [{"file": f"{g['folder']}/decision_record.html", "what": f"{g['name']}: one page for the decision"} for g in got],
        "images": [{"file": f"{g['folder']}/{i['file']}", "alt": f"{g['name']}: the boundary, the land ruled out and what the map shows"} for g in got[:6] for i in g["record"]["images"]],
        "data": {"sites": [{"name": g["name"], "site_km2": g["res"]["site_km2"], "left_km2": g["res"]["left_km2"], "capacity_mw": g["res"]["capacity"]["mw"],
                            "homes_inside": g["res"]["homes_inside"], "nearest_substation_km": g["res"]["nearest_substation_km"],
                            "wind_ms": (g["res"]["wind"] or {}).get("mean_ms"), "not_settled": len(ev.weakest(g["res"]["evidence"]))} for g in got]},
        "models_used": [],
    }


register(Tool(
    "compare_sites", "Several sites side by side", "Explore",
    "The same site check on every boundary of one file, in one table: land left, room, wind, homes, grid and what is not settled. Nothing is ranked.",
    [Param("boundaries", "Site boundaries", "file", required=True, help="One KML, KMZ or GeoJSON file with a closed outline for each site, each with its name."),
     Param("map", "Map layers", "choice", default="download", choices=("download", "file", "none"), words=common.MAP,
           help="OpenStreetMap is asked once for every site. A saved answer has to cover them all. With nothing from the map its topics stay 'unknown'."),
     Param("map_file", "Saved map answer", "file", help="An Overpass JSON answer that covers every site."),
     Param("buildings", "Buildings", "choice", default=BOTH, choices=(BOTH, ONE), words={BOTH: "OpenStreetMap and Microsoft's footprints", ONE: "The map alone"},
           help="The map often misses the homes of the countryside, so a second source is asked too. With the map alone no capacity is given."),
     Param("buildings_file", "Or your own list as the second source", "file", help="Points with latitude and longitude that cover every site."),
     Param("terrain", "Terrain heights", "choice", default="srtm", choices=("srtm", "flat"), words=common.heights("srtm", "flat"),
           help=f"{common.HEIGHTS_KEPT} Without heights the slope stays 'unknown'."),
     Param("atlas_dir", "Folder with the Global Wind Atlas files", "folder", help="Optional. Without it the wind is 'unknown'."),
     Param("wind_height_m", "Height of the wind", "number", default=100.0, unit="m", low=10, high=300, advanced=True),
     Param("profile", "Screening profile", "text", advanced=True, help="A named set of screening values kept on this computer. Empty: the program's provisional starting values."),
     Param("home_setback_m", "Distance kept from homes and sensitive buildings", "number", unit="m", low=0, high=5000, advanced=True),
     Param("road_setback_m", "Distance kept from main roads", "number", unit="m", low=0, high=5000, advanced=True),
     Param("line_setback_m", "Distance kept from power lines", "number", unit="m", low=0, high=5000, advanced=True),
     Param("slope_exclude", "Rule out ground steeper than the threshold", "bool", default=False, advanced=True),
     Param("density_mw_km2", "Capacity for each km² of land left", "number", unit="MW/km²", low=0.5, high=20, advanced=True)],
    run, gives="One table of every site, each site's one-page record, its map and a GIS file.", label="Experimental", example=_example))
