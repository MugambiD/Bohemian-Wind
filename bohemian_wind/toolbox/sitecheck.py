"""Site check from a boundary: what public sources show inside and round it, and what they do not."""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .. import assumptions as assume
from .. import evidence as ev
from .. import issuer, sitecheck
from ..project import APP_NOTICE
from ..definitions import ASKED, setting
from . import Param, Tool, ToolError, common, file_mark, register, remark


def example_answer(lat0: float = -5.0, lon0: float = 35.0) -> dict:
    """An invented map answer: a village, a road, a power line with a substation and a reserve."""
    d = 1 / 111.0                                   # about a kilometre of latitude
    el = [{"type": "way", "id": 100 + i, "tags": {"building": "yes"}, "center": {"lat": lat0 - 1.6 * d + 0.07 * d * (i % 5), "lon": lon0 - 1.2 * d + 0.08 * d * (i // 5)}}
          for i in range(20)]
    el.append({"type": "way", "id": 1, "tags": {"highway": "secondary", "name": "Invented road"},
               "geometry": [{"lat": lat0 - 3.5 * d, "lon": lon0 + 0.6 * d}, {"lat": lat0 + 3.5 * d, "lon": lon0 + 1.0 * d}]})
    el.append({"type": "way", "id": 2, "tags": {"power": "line", "voltage": "132000"},
               "geometry": [{"lat": lat0 + 1.2 * d, "lon": lon0 - 4 * d}, {"lat": lat0 + 1.5 * d, "lon": lon0 + 4 * d}]})
    el.append({"type": "node", "id": 3, "tags": {"power": "substation", "voltage": "132000"}, "lat": lat0 + 1.5 * d, "lon": lon0 + 3.6 * d})
    el.append({"type": "way", "id": 4, "tags": {"leisure": "nature_reserve", "name": "Invented reserve"},
               "geometry": [{"lat": lat0 + 0.9 * d + a, "lon": lon0 - 2.4 * d + b} for a, b in ((0, 0), (1.5 * d, 0), (1.5 * d, 1.4 * d), (0, 1.4 * d), (0, 0))]})
    return {"elements": el}


def _example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0, d = -5.0, 35.0, 1 / 111.0
    ring = [(lon0 - 2 * d, lat0 - 2 * d), (lon0 + 2 * d, lat0 - 2 * d), (lon0 + 2 * d, lat0 + 2 * d), (lon0 - 2 * d, lat0 + 2 * d), (lon0 - 2 * d, lat0 - 2 * d)]
    b = folder / "boundary.geojson"
    b.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "Invented site"},
                 "geometry": {"type": "Polygon", "coordinates": [[list(p) for p in ring]]}}]}), encoding="utf-8")
    m = folder / "map_answer.json"
    m.write_text(json.dumps(example_answer(lat0, lon0)), encoding="utf-8")
    return {"boundary": str(b), "map": "file", "map_file": str(m), "buildings_file": str(example_buildings(folder, lat0, lon0)), "terrain": "flat", "name": "Invented site"}


def example_buildings(folder: Path, lat0: float = -5.0, lon0: float = 35.0) -> Path:
    """An invented second source: the village of the map a few metres off, and nine homes that the map does not show."""
    d = 1 / 111.0
    pts = [(e["center"]["lat"] + 0.004 * d, e["center"]["lon"] - 0.005 * d) for e in example_answer(lat0, lon0)["elements"] if "building" in e["tags"]]
    pts += [(lat0 - 0.9 * d + 0.12 * d * (i % 3), lon0 + 1.3 * d + 0.12 * d * (i // 3)) for i in range(9)]
    f = folder / "second_source_invented.csv"
    f.write_text("name,latitude,longitude\n" + "".join(f"F{i + 1:02d},{la:.6f},{lo:.6f}\n" for i, (la, lo) in enumerate(pts)), encoding="utf-8")
    return f


def _confirmed(a: dict) -> dict:
    out = {}
    for part in str(a.get("confirmed") or "").replace(";", ",").split(","):
        if not part.strip():
            continue
        if ":" not in part and "=" not in part:
            raise ToolError(f"A confirmation reads 'topic: absent' or 'topic: present'; {part.strip()!r} does not.")
        k, v = part.replace("=", ":").split(":", 1)
        out[k.strip().lower().replace(" ", "_")] = {"state": v.strip().lower(), "by": a.get("confirmed_by") or "",
                                                    "date": a.get("confirmed_date") or "", "note": a.get("confirmed_note") or ""}
    return out


def said_mw(cap: dict) -> str:
    return "not given yet" if cap["held_back"] else f"{cap['mw']:.0f} MW"


BOTH, OWN, ONE = "both", "file", "one"
FOOTPRINTS = "Microsoft's building footprints"
KEPT = "buildings_second_source.csv"            # what the second source showed, kept with the run: it serves again as a list of one's own


def _km(v: float) -> str:
    return f"{v:,.0f} km" if v >= 10 else f"{v:.1f} km"


def _for_here(obj: dict, layers: dict, grid, name: str) -> str:
    """Why a saved answer of the map cannot be one for this area; empty when it can. An answer that this program saved says for which area
    it was asked; any other is known by where its things stand."""
    area = obj.get("_area")
    (south, north), (west, east) = ((float(v) for v in q) for q in grid.to_latlon([grid.x[0], grid.x[-1]], [grid.y[0], grid.y[-1]])[:2])
    if isinstance(area, list) and len(area) == 4:
        s, w, n, e = (float(v) for v in area)
        if not (s <= (south + north) / 2 <= n and w <= (west + east) / 2 <= e):
            return f"{name} is the map's answer for another place."
        return ""
    points = [p for fs in layers.values() for f in fs for p in (f.coords[0] if f.kind == "polygon" else f.coords)]
    here, away = sitecheck.speaks_of(points, grid)
    return "" if here or not points else f"{name} holds nothing in this area: what stands nearest in it is {_km(away)} away, so it is taken to be the map's answer for another place."


def _kept_answer(out: Path, boundary) -> tuple:
    """(the map's answer, its day) that the newest earlier check of this very boundary kept in the same project, for a day on which no map
    server can be reached. (None, "") without one."""
    home = next((p for p in out.resolve().parents if p.name == "tools"), None)
    here = file_mark(Path(boundary)).get("sha256")
    for f in sorted([*home.glob("site_check_*/map_answer.json"), *home.glob("compare_sites_*/*/map_answer.json")], key=lambda f: f.stat().st_mtime, reverse=True) if home and here else ():
        try:
            rec, own = f.parent / "run.json", f.parent / "boundary_given.geojson"
            was = file_mark(own) if own.is_file() else (json.loads(rec.read_text(encoding="utf-8")).get("input_files") or {}).get("boundary")
            if f.parent != out.resolve() and (was or {}).get("sha256") == here:
                return json.loads(f.read_text(encoding="utf-8")), f"{datetime.fromtimestamp(f.stat().st_mtime):%d %B %Y}".lstrip("0")
        except (OSError, ValueError, AttributeError):
            continue
    return None, ""


def _second_source(a: dict, layers: dict | None, grid, out: Path, log) -> tuple:
    """(layers, what the second source of buildings said or None, why it was not asked, its credit)."""
    from ..environment import buildings  # noqa: PLC0415
    how = OWN if a.get("buildings_file") else a.get("buildings") or BOTH
    if how == OWN:
        if not a.get("buildings_file"):
            raise ToolError("Choose the list of buildings that is to be the second source, or have both public sources asked.")
        name = Path(a["buildings_file"]).name
        points = [(p["lat"], p["lon"]) for p in common.latlon_points(a["buildings_file"], "B", "buildings")]
        here, away = sitecheck.speaks_of(points, grid)
        if not here:
            log(f"  {name} holds no building here: it is not counted as a source.")
            return layers, None, (f"{name} holds {len(points):,} building{'' if len(points) == 1 else 's'} and none of them in this area. The nearest stands {_km(away)} from it, so the list says nothing about this place."), ""
        layers, said = sitecheck.with_second(layers, points, grid, f"the list {name}")
        return layers, said, "", ""
    if how == ONE or a["map"] == "none":
        return layers, None, "", ""
    if a["map"] == "file":
        return layers, None, "The saved answer of the map is one source." if layers else "", ""
    south, west = (float(v) for v in grid.to_latlon(float(grid.x[0]), float(grid.y[0])))
    north, east = (float(v) for v in grid.to_latlon(float(grid.x[-1]), float(grid.y[-1])))
    log(f"Asking {FOOTPRINTS} as well: the map alone often misses the homes of the countryside ...")
    try:
        points, info = buildings.fetch_microsoft(south, west, north, east, buildings.default_cache(), log=log)
    except (buildings.BuildingsError, OSError) as e:
        log(f"  {e} The check goes on with the map alone, and gives no capacity.")
        return layers, None, f"{FOOTPRINTS} could not be reached ({str(e).rstrip('.')}).", ""
    if not info["tiles"]:
        log(f"  {FOOTPRINTS} hold no file for this area.")
        return layers, None, f"{FOOTPRINTS} hold nothing for this area: it may not be covered.", ""
    common.write_csv(out / KEPT, ["name", "latitude", "longitude", "source", "area_m2"],
                     [[f"MS {i + 1:06d}", f"{la:.7f}", f"{lo:.7f}", "microsoft", area] for i, (la, lo, area) in enumerate(points)])
    layers, said = sitecheck.with_second(layers, points, grid, FOOTPRINTS)
    log(f"  {said['n']:,} footprints, {said['added']:,} of them not on the map.")
    return layers, {**said, "release": info["release"]}, "", buildings.ATTRIBUTION["microsoft"]


def run(a: dict, out: Path, log) -> dict:
    polys = common.boundary(a["boundary"])                        # each area with its holes: land inside a hole is not part of the site
    try:
        lat0, lon0, half_km, res = sitecheck._grid(polys, None)      # noqa: SLF001
    except sitecheck.SiteCheckError as e:
        raise ToolError(str(e)) from e
    grid = common.grid_for(lat0, lon0, half_km, res, a["terrain"], log=log)
    layers, asked, source, meta, elsewhere = None, False, sitecheck.OSM_NAME, None, ""
    try:
        numbers, rows, prof = assume.resolve({k: a.get(k) for k in assume.SHIPPED}, a.get("profile") or None)
    except assume.AssumptionError as e:
        raise ToolError(str(e)) from e
    if bool(a.get("rotor_diameter_m")) != bool(a.get("turbine_mw")):
        raise ToolError("To count turbines by spacing, give both the rotor diameter and the rated power of one turbine.")
    try:
        if a["map"] == "file":
            if not a.get("map_file"):
                raise ToolError("Choose the saved map answer (an Overpass JSON file), or set the map to 'download' or 'none'.")
            try:
                obj = json.loads(Path(a["map_file"]).read_text(encoding="utf-8"))
            except (OSError, ValueError) as e:
                raise ToolError(f"{Path(a['map_file']).name} could not be read as a map answer: {e}") from e
            layers, asked, source = sitecheck.parse(obj), True, f"{sitecheck.OSM_NAME} (saved answer {Path(a['map_file']).name})"
            meta = sitecheck.answer_meta(obj)
            elsewhere = _for_here(obj, layers, grid, Path(a["map_file"]).name)
            if elsewhere:
                log(f"  {elsewhere}")
                layers, asked, meta = None, False, None
        elif a["map"] == "download":
            X, Y = grid.mesh()
            south, west = grid.to_latlon(float(grid.x[0]), float(grid.y[0]))
            north, east = grid.to_latlon(float(grid.x[-1]), float(grid.y[-1]))
            log("Asking OpenStreetMap for buildings, main roads, power lines, substations and protected areas ...")
            try:
                obj = sitecheck.fetch(float(south), float(west), float(north), float(east), log=log)
                obj["_area"] = [float(south), float(west), float(north), float(east)]          # for which place it was asked: the file may be used again
                (out / "map_answer.json").write_text(json.dumps(obj), encoding="utf-8")
                layers, asked, meta = sitecheck.parse(obj), True, sitecheck.answer_meta(obj)
            except sitecheck.SiteCheckError as e:
                obj, day = _kept_answer(out, a["boundary"])
                if obj is None:
                    log(f"  {e} The check goes on without the map: those topics are 'unknown'.")
                else:
                    log(f"  {e} The answer of {day}, kept with an earlier check of this boundary, stands in.")
                    (out / "map_answer.json").write_text(json.dumps(obj), encoding="utf-8")
                    layers, asked, meta = sitecheck.parse(obj), True, sitecheck.answer_meta(obj)
                    source = f"{sitecheck.OSM_NAME} (its answer of {day})"
                    remark(f"OpenStreetMap could not be reached. Its answer of {day} stands in, kept with an earlier check of the same boundary: what was mapped since is not in it.")
        layers, second, not_asked, credit = _second_source(a, layers, grid, out, log)
        settings = {**numbers, "slope_exclude": bool(a.get("slope_exclude")), "road_classes": a.get("road_classes") or None,
                    "rotor_diameter_m": a.get("rotor_diameter_m"), "turbine_mw": a.get("turbine_mw"), "prevailing_deg": a.get("prevailing_deg")}
        res_ = sitecheck.check(polys, grid, layers, asked, settings, gwa_dir=a.get("atlas_dir") or None,
                               wind_height_m=float(a["wind_height_m"]), confirmed=_confirmed(a), terrain_known=a["terrain"] != "flat",
                               source=source, map_meta=meta, second=second)
        res_["credit"] = "; ".join(x for x in (res_["credit"], credit) if x)
        res_["capacity"]["second_source_says"] = not_asked if res_["capacity"]["held_back"] else ""
    except (sitecheck.SiteCheckError, ev.EvidenceError) as e:
        raise ToolError(str(e)) from e
    name = str(a.get("name") or Path(a["boundary"]).stem)
    inside, ruled, L, steep = res_.pop("_inside"), res_.pop("_ruled"), res_.pop("_layers"), res_.pop("_steep")
    (out / "site_check.geojson").write_text(json.dumps(sitecheck.geojson(polys, L)), encoding="utf-8")
    (out / "boundary.geojson").write_text(json.dumps(sitecheck.geojson(polys, {})), encoding="utf-8")
    images = []
    if a.get("draw", True):
        try:
            sitecheck.draw(out / "site_check_map.png", grid, {**res_, "_inside": inside, "_ruled": ruled, "_layers": L, "_steep": steep}, polys, f"Site check: {name}")
            images = [{"file": "site_check_map.png", "alt": "Map of the boundary with the land ruled out and what the map shows"}]
        except Exception:  # noqa: BLE001  (a map is a help, not the result)
            pass
    sp = res_["capacity"]["by_spacing"]
    if not sp:                                     # spacing is not used: say so rather than list values that did nothing
        rows = [r for r in rows if not r["key"].startswith("spacing_")]
    else:
        rows = [r for r in rows if r["key"] != "density_mw_km2" and (sp["prevailing_deg"] is not None or r["key"] != "spacing_crosswind_d")]
    if a.get("other_building_setback_m") is None:
        rows = [({**r, "value": numbers["home_setback_m"], "source": "same as for homes until a value is set"}
                 if r["key"] == "other_building_setback_m" else r) for r in rows]
    extra = [{"key": "slope_exclude", "label": "Ground steeper than the slope threshold", "value": None, "unit": "", "kind": assume.USER if a.get("slope_exclude") else assume.ENGINEERING,
              "source": "set for this run" if a.get("slope_exclude") else "the program's starting choice (provisional)", "shipped": None,
              "provisional": not a.get("slope_exclude"), "basis": "", "to_replace": "",
              "text": "ruled out" if a.get("slope_exclude") else "marked as challenging, not ruled out", "shipped_text": "marked as challenging, not ruled out"},
             {"key": "road_classes", "label": "Roads the road distance applies to", "value": None, "unit": "", "kind": assume.USER if a.get("road_classes") else assume.ENGINEERING,
              "source": "set for this run" if a.get("road_classes") else "the program's starting choice (provisional)", "shipped": None,
              "provisional": not a.get("road_classes"), "basis": "", "to_replace": "",
              "text": str(res_["settings"]["road_classes"]).replace("|", ", ").replace(",", ", ").replace("  ", " "), "shipped_text": sitecheck.ROADS.replace("|", ", ")}]
    atable = assume.table(rows)
    atable["rows"] += [[x["label"], x["text"], x["kind"] + (" (provisional)" if x["provisional"] else ""), x["source"], x["shipped_text"]] for x in extra]
    res_["assumptions"] = [{k: v for k, v in r.items()} for r in rows + extra]
    res_["profile"] = prof
    ch, q = res_["challenging"], res_["map_quality"]
    cap, w, c = res_["capacity"], res_["wind"], res_["evidence_counts"]
    lines = res_["evidence"]
    weak = ev.weakest(lines)
    facts = [("Area inside the boundary", f"{res_['site_km2']:.1f} km²", "the boundary file"),
             ("Land left by the rules", f"{res_['left_km2']:.1f} km² ({res_['left_share_pct']:.0f} %)", "the rules below; each piece of land counted once"),
             ("Room for about", said_mw(cap), "; ".join([cap["held_back"][0].upper() + cap["held_back"][1:]] if cap["held_back"] else cap["assumptions"])),
             ("Challenging ground", (f"{ch['site_km2']:.1f} km² steeper than {ch['limit_pct']:g} % ({ch['limit_deg']:g}°), "
                                     + ("ruled out" if ch["excluded"] else f"of which {ch['of_land_left_km2']:.1f} km² is in the land left")) if ch["known"] else "not known",
              "SRTM terrain heights" if ch["known"] else "no terrain heights used"),
             ("Wind, as the atlas models it", f"{w['mean_ms']:.1f} m/s at {w['height_m']:g} m ({w['low_ms']:.1f} to {w['high_ms']:.1f})" if w else "not known",
              "Global Wind Atlas, not measured" if w else "no atlas files given"),
             ("Nearest mapped substation", f"{res_['nearest_substation_km']:.1f} km from the centre" if res_["nearest_substation_km"] is not None else "none mapped",
              source if asked else "the map was not asked"),
             ("How complete the map is here", q["verdict"], q["note"] or "the map was not asked")]
    opens = [f"{x['topic']}: {x['state']}. {x['note']}" for x in weak]
    (out / "decision_record.html").write_text(ev.record_html(
        name, "Is this site worth the next step: a visit, a land search and a measurement campaign?", facts, lines, opens, APP_NOTICE,
        made=datetime.now(), trace=[("Inputs, settings and versions", "run.json in this folder"), ("What the map showed", "site_check.geojson"),
                                    ("Screening profile", prof["name"])],
        assumptions=atable, by=issuer.details()),
        encoding="utf-8")
    common.write_csv(out / "evidence.csv", ["topic", "state", "count", "confidence", "source", "coverage", "note"],
                     [[x["topic"], x["state"], "" if x["count"] is None else x["count"], x["confidence"], x["source"], x["coverage"], x["note"]] for x in lines])
    cautions = []
    if asked:
        ind = q["indicators"]
        dated = (f" Last edit in the answer: {ind['newest_edit']}; half of what it holds was last edited in {ind['median_edit_year']} or earlier."
                 if ind.get("newest_edit") else " The answer carries no edit dates.")
        cautions.append(("How complete the map is here has not been assessed. " if not second else
                         f"The map holds {second['n'] - second['added']:,} of the {second['n']:,} buildings in {second['name']} here. How complete it is otherwise has not been assessed. ")
                        + f"It holds {ind['things_mapped']:,} thing{'' if ind['things_mapped'] == 1 else 's'} over {ind['area_asked_km2']:g} km²."
                        + dated + " A map that shows nothing is never evidence that nothing is there: compare with recent imagery before trusting any 'none mapped'.")
    if c[ev.CONFLICTING]:
        cautions.append("A source and a person disagree on " + ", ".join(x["topic"].lower() for x in lines if x["state"] == ev.CONFLICTING)
                        + ": settle it before relying on either.")
    if cap["held_back"]:
        cautions.insert(0, f"No capacity is given yet: {cap['held_back']}. " + (f"{not_asked} " if not_asked else "")
                        + ("Choose a list with their coordinates as the second source: buildings.csv of a project, or points set on a recent picture of the site." if "none of them has a place" in cap["held_back"] else
                           "Ask both sources, choose a list of buildings of your own, or have somebody look at a recent picture of the site and enter what they found (What a person has checked)."))
    elif not_asked:                                # a person has settled it, and a list that was given says nothing here
        cautions.append(not_asked)
    if elsewhere:
        cautions.append(f"{elsewhere} Ask the map anew, or choose the answer that was saved for this place.")
    if not asked:
        cautions.append(f"The map was not asked, so {'' if second else 'homes, '}roads, power lines and protected areas are unknown and nothing is ruled out for them.")
    return {
        "headline": f"{res_['left_km2']:.1f} of {res_['site_km2']:.1f} km² is left by the rules applied"
                    + (f". No capacity is given yet: {cap['held_back']}. " if cap["held_back"] else f": room for about {cap['mw']:.0f} MW " + (f"({sp['turbines']} turbines of {sp['turbine_mw']:g} MW at the spacing set: an assumption). " if sp
                       else f"at {cap['density_mw_km2']:g} MW per km² (an assumption for a first look). "))
                    + (f"{len(weak)} topic{'s' if len(weak) != 1 else ''} not settled." if weak else "Every topic has a source."),
        "tiles": [{"k": "Inside the boundary", "v": f"{res_['site_km2']:.1f} km²", "s": ""},
                  {"k": "Left by the rules", "v": f"{res_['left_km2']:.1f} km²", "s": f"{res_['left_share_pct']:.0f} % of the site" + (", before the homes that this check does not know" if cap["held_back"] else "")},
                  {"k": "Room for about", "v": said_mw(cap), "s": ("homes are here, and none has a place yet" if "none of them has a place" in cap["held_back"] else "the buildings were not asked of two sources") if cap["held_back"] else (f"{sp['turbines']} turbines by spacing: an assumption" if sp else f"at {cap['density_mw_km2']:g} MW per km²: a provisional assumption")},
                  {"k": "Challenging ground", "v": (f"{ch['site_km2']:.1f} km²" if ch["known"] else "not known"),
                   "s": (f"steeper than {ch['limit_pct']:g} % ({ch['limit_deg']:g}°); " + ("ruled out" if ch["excluded"] else "marked, not ruled out")) if ch["known"] else "no terrain heights used"},
                  {"k": "Wind (atlas)", "v": f"{w['mean_ms']:.1f} m/s" if w else "not known", "s": f"at {w['height_m']:g} m, not measured" if w else "no atlas files given"},
                  {"k": "Mapped buildings inside", "v": f"{res_['homes_inside']:,}" if asked or second else "not known", "s": f"{res_['counts']['homes']:,} within {sitecheck.MARGIN_KM:g} km" + (", from two sources" if asked and second else ", from one source" if asked or second else "") if asked or second else ""},
                  {"k": "Nearest substation", "v": f"{res_['nearest_substation_km']:.1f} km" if res_["nearest_substation_km"] is not None else ("none mapped" if asked else "not known"), "s": ""}],
        "tables": [{"title": "What is known", "head": ["Topic", "State", "Found", "Confidence", "Source"],
                    "rows": [[x["topic"], x["state"], "" if x["count"] is None else x["count"], x["confidence"], x["source"]] for x in lines],
                    "note": "'None mapped' means the source holds none: it does not confirm that none is there."},
                   {"title": "Land ruled out", "head": ["Rule", "On its own, km²", "Not already ruled out above, km²"],
                    "rows": [[s["rule"], s["alone_km2"], s["added_km2"]] for s in res_["steps"]],
                    "note": f"Ruled out in all: {res_['excluded_km2']:.2f} km². Land under two rules is counted once."},
                   atable],
        "findings": [f"{x['topic']}: {x['note']}" for x in lines if x["state"] in (ev.PRESENT, ev.ABSENT) and x["note"]][:8],
        "cautions": cautions, "notes": ([] if cap["held_back"] else cap["assumptions"]) + ([res_["credit"]] if res_["credit"] else []),
        "files": [{"file": "decision_record.html", "what": "One page for the decision: figures, evidence, what is open"},
                  {"file": "site_check.geojson", "what": "The boundary and what the map showed, for a GIS program"},
                  {"file": "boundary.geojson", "what": "The boundary alone: a project's layout takes it as the site boundary"},
                  {"file": "evidence.csv", "what": "The evidence lines"}] + ([{"file": KEPT, "what": "The buildings of the second source, as they were asked"}] if (out / KEPT).is_file() else []) + [{"file": i["file"], "what": "The map"} for i in images],
        "images": images, "data": res_, "models_used": [],
    }


register(Tool(
    "site_check", "Site check from a boundary", "Explore",
    "What public sources show inside a boundary: wind indication, slope, buildings, roads, power lines, substations and protected areas, and what is not known.",
    [Param("boundary", "Site boundary", "file", required=True, help="A closed outline: KML, KMZ or GeoJSON, for example drawn in Google Earth."),
     Param("name", "Name of the site", "text"),
     setting("map", of="open_data", choices=("download", "file", "none"), words=common.MAP, help="With nothing from the map its topics stay 'unknown'."),
     Param("map_file", "Saved map answer", "file", help="An Overpass JSON answer, such as map_answer.json from an earlier run."),
     Param("buildings", "Buildings", "choice", default=BOTH, choices=(BOTH, ONE), words={BOTH: "OpenStreetMap and Microsoft's footprints", ONE: "The map alone"},
           help="The map often misses the homes of the countryside, so a second source is asked too. Its file for the area can be some tens of MB, and is kept on this computer. With the map alone no capacity is given."),
     Param("buildings_file", "Or your own list as the second source", "file", help="Points with latitude and longitude, or a map file: buildings.csv of a project, the list an earlier check kept, or what somebody drew from a recent picture."),
     common_terrain := setting("terrain", choices=("srtm", "flat"), words=common.heights("srtm", "flat"), help=f"{common.HEIGHTS_KEPT} Without heights the slope stays 'unknown'."),
     Param("atlas_dir", "Folder with the Global Wind Atlas files", "folder", help="Optional. Without it the wind is 'unknown'."),
     setting("wind_height_m", advanced=True),
     Param("profile", "Screening profile", "text", advanced=True,
           help="A named set of screening values kept on this computer (tool: Screening profiles). Empty: the program's provisional starting values."),
     setting("home_setback_m", default=ASKED, advanced=True, help="Starting value 500 m: a provisional screening distance, not a rule of any country."),
     setting("other_building_setback_m", advanced=True, help="Sheds, barns, warehouses and the like, by the map's own tag. Empty: the same as for homes."),
     setting("road_setback_m", default=ASKED, advanced=True, help="Starting value 250 m, provisional."),
     Param("road_classes", "Roads the distance applies to", "text", advanced=True,
           help="OpenStreetMap classes, for example 'motorway, trunk, primary'. Empty: motorway to tertiary."),
     setting("line_setback_m", default=ASKED, advanced=True, help="Starting value 250 m, provisional; set apart from the road distance."),
     setting("protected_buffer_m", default=ASKED, advanced=True, help="Starting value 0 m."),
     setting("slope_max_pct", default=ASKED, advanced=True, help="In percent (rise over run), not degrees: the starting value 15 % is 8.5°."),
     Param("slope_exclude", "Rule out the challenging ground", "bool", default=False, advanced=True,
           help="Off: steep ground is marked and still counted. On: it is ruled out."),
     setting("density_mw_km2", default=ASKED, advanced=True, help="Starting value 5 MW/km², provisional. Not used when a rotor diameter and a rated power are given."),
     Param("rotor_diameter_m", "Rotor diameter of the turbine in mind", "number", unit="m", low=20, high=300, advanced=True,
           help="With the rated power: turbines are counted at a spacing on the land left, in place of the capacity density."),
     Param("turbine_mw", "Rated power of one turbine", "number", unit="MW", low=0.1, high=30, advanced=True),
     Param("prevailing_deg", "Prevailing wind direction", "number", unit="°", low=0, high=360, advanced=True,
           help="The direction the wind mostly comes from. Empty: the downwind spacing is kept in every direction."),
     setting("spacing_downwind_d", default=ASKED, advanced=True, help="Starting value 7, provisional."),
     setting("spacing_crosswind_d", default=ASKED, advanced=True, help="Starting value 4, provisional."),
     Param("confirmed", "What a person has checked", "text", advanced=True,
           help="For example 'protected: absent, homes: present'. Topics: homes, roads, power_lines, substations, protected."),
     Param("confirmed_by", "Checked by", "text", advanced=True), Param("confirmed_date", "Checked on", "text", advanced=True),
     Param("confirmed_note", "How it was checked", "text", advanced=True),
     setting("draw", advanced=True)],
    run, gives="Land left and a capacity with its assumptions, an evidence line for every topic, a one-page decision record and a GIS file.",
    label="Experimental", example=_example))


def _profiles(a: dict, out: Path, log) -> dict:
    """List the screening profiles, or keep one."""
    try:
        if a.get("name"):
            vals = {k: a.get(k) for k in assume.SHIPPED if a.get(k) is not None}
            kind = a.get("kind") or assume.USER
            assume.save_profile(a["name"], vals, a.get("country") or "", a.get("stage") or "", a.get("technology") or "",
                                {k: kind for k in vals}, {k: a.get("source") for k in vals} if a.get("source") else None, a.get("note") or "")
        ps = assume.profiles()
    except assume.AssumptionError as e:
        raise ToolError(str(e)) from e
    rows = []
    for p_ in ps:
        for k, v in p_["values"].items():
            lab, shipped, unit = assume.what(k) or (k, None, "")
            rows.append([p_["name"], p_.get("country") or "", lab, assume.shown(v, unit),
                         (assume.ENGINEERING + " (provisional)") if p_["built_in"] else p_["kinds"].get(k, assume.USER),
                         "" if p_["built_in"] else p_["sources"].get(k, "")])
    return {"headline": f"{len(ps)} screening profile{'s' if len(ps) != 1 else ''}: the program's own and {len(ps) - 1} of yours."
                        + (f" '{a['name']}' is kept." if a.get("name") else ""),
            "tiles": [{"k": "Profiles", "v": str(len(ps)), "s": "kept on this computer"}],
            "tables": [{"title": "Profiles and their values", "head": ["Profile", "Country", "Setting", "Value", "Kind", "Where it is written"], "rows": rows,
                        "note": "The program ships no regulatory value for any country. A value called a regulatory requirement must name where it is written."}],
            "findings": [], "cautions": [], "notes": [f"Kept in {assume.home()}"], "files": [], "images": [],
            "data": {"profiles": ps, "kinds": list(assume.KINDS)}, "models_used": []}


register(Tool(
    "screening_profiles", "Screening profiles", "Explore",
    "Named sets of screening values for a country, a project stage or a turbine class, each value said for what it is: an assumption, a rule, or your own.",
    [Param("name", "Name of a profile to keep", "text", help="Empty: the profiles are listed and nothing is changed."),
     Param("country", "Country", "text"), Param("stage", "Project stage", "text"), Param("technology", "Turbine class or technology", "text"),
     setting("kind", of="kind_of_values", choices=(assume.USER, assume.REGULATORY, assume.ENGINEERING, assume.VALIDATED), help="A regulatory requirement or a measurement-validated value needs a source."),
     Param("source", "Where the values are written", "text", help="For a rule: the regulation and clause. For a derived value: where the derivation can be read."),
     Param("note", "Note", "text")]
    + [setting(k, default=ASKED, low=None, high=None, advanced=True) for k, v in assume.SHIPPED.items() if v[3] == "site_check"],
    _profiles, gives="The list of profiles with every value, its kind and its source.", label="Experimental"))
