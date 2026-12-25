"""The baseline assessment on files of the user's own: a boundary or a baseline file, open data if wanted, and what it rules out."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .. import assumptions as assume
from .. import issuer, jsonout
from ..environment import baseline as bl
from ..environment import baseline_picture
from ..environment import baseline_study as bs
from ..environment import desk_baseline as dk
from . import Param, Tool, ToolError, common, register


def _example(folder: Path) -> dict:
    from .. import demo, terrain  # noqa: PLC0415
    folder.mkdir(parents=True, exist_ok=True)
    grid = terrain.from_function(demo.ground, demo.LAT, demo.LON, 10, 100)
    (folder / "boundary.geojson").write_text(json.dumps(demo.constraints_files(grid)["boundary.geojson"]), encoding="utf-8")
    (folder / "map_answer.json").write_text(json.dumps(demo.map_answer()), encoding="utf-8")
    m_lat, m_lon = grid.to_latlon(0.0, 1000.0)[0] - demo.LAT, grid.to_latlon(1000.0, 0.0)[1] - demo.LON
    rows = [f"T{i + 1},{demo.LAT + y * m_lat:.6f},{demo.LON + x * m_lon:.6f}" for i, (x, y) in enumerate(((0.0, 2.4), (0.0, 1.4), (0.0, 0.4), (0.0, -0.6), (0.1, -1.3), (0.1, -3.9)))]
    (folder / "turbines.csv").write_text("name,lat,lon\n" + "\n".join(rows) + "\n", encoding="utf-8")
    (folder / "stated.csv").write_text("place,feature,distance_m,who,role,date,document\nRidge View Camp (invented),n315,5000,Heritage office (invented),authority,2026-10-05,Letter 12\n", encoding="utf-8")
    return {"boundary": str(folder / "boundary.geojson"), "map": "file", "map_file": str(folder / "map_answer.json"), "turbines": str(folder / "turbines.csv"), "stated": str(folder / "stated.csv"),
            "take_out": "building_unknown", "name": "Demo Ridge (invented)"}


def _stated(path, b: bl.Baseline) -> list:
    from .. import tables  # noqa: PLC0415
    out = []
    for i, r in enumerate(tables.rows(path), 1):
        r = {str(k).strip().lower(): v for k, v in r.items()}
        try:
            out.append({**bs.read_stated({**r, "distance_m": r.get("distance_m") or r.get("distance"), "role": (r.get("role") or "authority").strip().lower()}, b), "id": f"S{i}"})
        except bl.BaselineError as e:
            raise ToolError(f"Stated distances, row {i}: {e}") from e
    if not out:
        raise ToolError("The file of stated distances holds no row. Its columns: place, feature (or lat and lon), distance_m, who, role, date, document.")
    return out


def _key(text: str) -> str:
    t = text.strip()
    if ":" in t or t in bl.BY_KEY:
        return t
    got, _ = bl.match_category(t)
    if got is None:
        raise ToolError(f"“{t}” is not a category of the baseline. Give one of the list, or feature:<its ID>.")
    return got


def run(a: dict, out: Path, log) -> dict:
    tip, rotor = float(a["tip_m"]), float(a["rotor_m"])
    try:
        prof = assume.profile(a.get("profile") or None)
    except assume.AssumptionError as e:
        raise ToolError(str(e)) from e
    over = {k[len(assume.DISTANCE):]: v for k, v in prof["values"].items() if k.startswith(assume.DISTANCE)}
    basis = {k: {"kind": prof["kinds"].get(assume.DISTANCE + k), "source": prof["sources"].get(assume.DISTANCE + k, ""), "profile": prof["name"]} for k in over}
    name = str(a.get("name") or Path(a.get("baseline") or a.get("boundary") or "Site").stem)
    b = None
    if a.get("baseline"):
        b = bl.read(a["baseline"], check_name=False)
        if not b.ok:
            bl.write_checklist(b, out, over, tip, rotor)
            raise ToolError(f"{b.path.name} has errors and cannot be assessed: {bl.first_errors(b)}")
        log(f"{b.path.name}: {len(b.items):,} features.")
    elif not a.get("boundary"):
        raise ToolError("Give the project area: a boundary file, or a baseline file that holds one.")
    made = None
    if b is None or a["map"] != "none":
        try:
            area = b or dk.from_boundary([[tuple(q) for q in r] for r in p] for p in common.boundary(a["boundary"]))
        except bl.BaselineError as e:
            raise ToolError(str(e)) from e
        if a["map"] == "file" and not a.get("map_file"):
            raise ToolError("Choose the saved map answer, or set the map to “download” or “none”.")
        try:
            answer = None
            if a["map"] == "download":
                log(f"Asking OpenStreetMap for the features of the study area ({float(a['study_km']):g} km round the project area). The corners of the area are sent, and nothing else.")
                answer = dk.fetch(area, float(a["study_km"]), over, tip, rotor, log)
                dk.keep_answer(answer, out / "openstreetmap.json.gz")
            elif a["map"] == "file":
                answer = dk.read_answer(a["map_file"])
            if answer is not None:
                made = dk.make(area, answer, float(a["study_km"]), over, tip, rotor, name[:12] or "SITE", date.today())
        except bl.BaselineError as e:
            raise ToolError(str(e)) from e
        if made is not None and b is not None:                      # the user's own features stay, and stand before the map's
            own = {i.id for i in b.items}
            made.items = [*b.items, *[i for i in made.items if i.id not in own and dk.of_the_map(i)]]
            made.given_exclusion, made.given_buffer, made.survey = b.given_exclusion, b.given_buffer, b.survey
        if made is not None:
            path = dk.write(made, out)
        else:
            area.path = Path(bl.next_name(area, code="SITE"))
            path = bl.write(area, out / area.path.name) if b is None else None
        if path is not None:
            b = bl.read(path)
            if not b.ok:
                raise ToolError(f"The baseline made from the map does not pass its own check: {bl.first_errors(b)}")
            log(f"{path.name}: {len(b.items):,} features.")
    turbines = [{"id": t["name"], "lat": t["lat"], "lon": t["lon"]} for t in common.latlon_points(a["turbines"], "T", "turbines")] if a.get("turbines") else []
    stated = _stated(a["stated"], b) if a.get("stated") else []
    try:
        r, land = bs.assess(b, tip, rotor, over, basis, stated, layouts=[{"name": "the turbines given", "now": True, "turbines": turbines}] if turbines else [])
        density = float(a["density_mw_km2"])
        freed = None
        if a.get("take_out"):
            freed = bs.take_out(r, land, b, _key(str(a["take_out"])), density, shape=True)
            hours = a.get("full_load_hours")
            freed["freed_gwh"] = round(freed["freed_mw"] * float(hours) / 1000.0, 1) if hours else None
    except bl.BaselineError as e:
        raise ToolError(str(e)) from e
    osm = dk.from_osm(b)
    credit = dk.credit_line(b)
    held = bs.stated_now(stated, b)
    baseline_picture.draw(out / "baseline_map.png", b, land, r, f"Baseline assessment: {name}", f"{b.path.name}; tip height {tip:g} m, rotor {rotor:g} m", turbines, held, credit)
    stem = f"{b.path.stem}_assessment"
    got = bl.export(b, out, stem, over, tip, rotor, turbines_latlon=[(t["lat"], t["lon"]) for t in turbines] or None)
    feats = [{"type": "Feature", "properties": {"layer": "boundary", "name": q["called"], "id": q["id"]}, "geometry": {"type": "Polygon", "coordinates": [[[x[1], x[0]] for x in ring] for ring in p]}} for p, q in zip(b.project_area, r["areas"])]
    for part, mask in (("no-turbine area", land.no_turbine & land.inside), ("no-build area", land.no_build & land.inside), ("land left", land.left)):
        feats += [{"type": "Feature", "properties": {"layer": part, "name": part}, "geometry": {"type": "Polygon", "coordinates": [[[x[1], x[0]] for x in ring] for ring in p]}} for p in bs.outlines(mask, land.grid)]
    if freed:
        feats += [{"type": "Feature", "properties": {"layer": "land it frees", "name": freed["label"]}, "geometry": {"type": "Polygon", "coordinates": [[[x[1], x[0]] for x in ring] for ring in p]}} for p in freed.pop("shape")]
    (out / "assessment.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    rows = [[q["label"], q["n"], q["state"], bs.distance_text(q), (q["distance_kind"] or "none yet") + (" (provisional)" if q["distance_provisional"] else ""), round(q["takes_km2"], 3), round(q["alone_km2"], 3)] for q in r["categories"]]
    empty = [[q["label"], q["state"], q["note"]] for q in r["empty"]]
    common.write_csv(out / "assessment.csv", ["what", "features", "known", "distance", "kind_of_value", "by_itself_km2", "only_this_one_km2"], rows + ([[r["not_known"]["text"], "", "", "", "", "", ""]] if r["not_known"]["n"] else []) + [[q[0], "none mapped" if q[1] == "none mapped" else "", q[1], "", "", "", ""] for q in empty])
    (out / "assessment.json").write_text(jsonout.dumps(bs.for_file({**r, "taken_out": freed}), indent=1, default=str), encoding="utf-8")
    files = [{"file": got["zip"].name, "what": "The baseline as assessed, for a GIS program: every feature with its category, distance, source and date, and the no-build and no-turbine areas"},
             {"file": got["kmz"].name, "what": "The same for Google Earth"}, {"file": "assessment.geojson", "what": "The areas: no-build, no-turbine and the land left"}, {"file": "assessment.csv", "what": "The table by category"},
             {"file": "assessment.json", "what": "Everything the assessment found"}, {"file": "baseline_map.png", "what": "The map"}]
    if b.path.parent.resolve() == out.resolve():
        files.insert(0, {"file": b.path.name, "what": "The baseline file: bring it into a project, or go on with it in a GIS program"})
    if a.get("record"):
        from ..reports import baseline_record  # noqa: PLC0415
        baseline_record.write(out / "Site_Baseline_Record.docx", r, b, out / "baseline_map.png", name=name, doc_id=f"BAS-{date.today():%Y%m%d}", by=issuer.details(), photos=Path(a["photos"]) if a.get("photos") else None,
                              layout=f"{len(turbines)} turbine positions given" if turbines else "")
        files.append({"file": "Site_Baseline_Record.docx", "what": "The Site baseline record, in Word"})
    acts = [f["text"] for f in r["findings"] if f["level"] in ("act", "look")]
    st = [[s["place"], f"{s['distance_m']:,.0f}", s["who"] or s["role_text"], " ".join(x for x in (s["date"], s["document"]) if x), x["nearest"] if x else "", x["nearest_m"] if x else "", ("yes" if x["kept"] else "NO") if x else "", ", ".join(str(t["id"]) for t in x["too_near"]) if x else ""]
          for s in r["stated"] for x in (s["layouts"][:1] or [None])]
    c, rec = r["costs_most"], r["receptors"]
    tabs = [{"title": "What is there, and what it takes", "head": ["What", "Features", "Known", "Distance kept", "Kind of value", f"{bs.BY}, km²", f"{bs.ONLY}, km²"], "rows": rows,
             "note": bs.WHY_THREE + " The starting distances are provisional engineering assumptions, not any country's rules."}]
    if st:
        tabs.insert(0, {"title": "Distances somebody has stated", "head": ["Place", "Distance, m", "Stated by", "When and where", "Nearest turbine", "At, m", "Kept", "To move or drop"], "rows": st, "note": "Counted from the tower to the nearest point of the place."})
    if freed:
        tabs.append({"title": "One constraint taken out", "head": ["Without", "Land it frees, km²", "Land left, km²", f"Capacity at {density:g} MW per km²", "Energy, GWh a year"],
                     "rows": [[freed["label"], round(freed["freed_km2"], 3), round(freed["left_without_km2"], 3), freed["freed_mw"], "not known: give the full-load hours" if freed["freed_gwh"] is None else freed["freed_gwh"]]],
                     "note": "The capacity goes by a rule of thumb, and the energy by the full-load hours you give. In a project with a wind map the program places the turbines again instead."})
    tabs.append({"title": "Not in this baseline", "head": ["What", "Known", "Why"], "rows": empty, "note": "“None mapped” means that the map was asked and holds none: that is not the same as none there."})
    if r["turbines_stand"]:
        tabs.insert(0, {"title": "Turbines that stand where the baseline does not want them", "head": ["Turbine", "Where it stands", "IDs"], "rows": [[q["turbine"], q["text"], ", ".join(q["features"])] for q in r["turbines_stand"]]})
    tabs.append({"title": "The single features that cost the most", "head": ["What", "Name", "Where", "Distance kept, m", f"{bs.ONLY}, km²", "ID"],
                 "rows": [[q["label"], q["name"], q["where"], q["distance_m"], round(q["alone_km2"], 3), q["id"]] for q in r["features_alone"]]})
    return {
        "headline": ("Desk baseline: nobody has checked it on the ground. " if r["stage"] == "desk" else "") + (acts[0] + " " if acts and r["findings"][0]["level"] == "act" else "") + f"{r['left_km2']:.1f} of {bl.km2_text(r['area_km2'])} km² is left after the baseline ({r['left_pct']:.0f} %), before slope and wind."
                    + (f" {c['label']} costs the most: {c['alone_km2']:.2f} km² come back without it." if c else "") + (f" {r['not_known']['text']}." if r["not_known"]["n"] else ""),
        "tiles": [{"k": "Land left", "v": f"{r['left_km2']:.1f} km²", "s": f"{r['left_pct']:.0f} % of the project area" + (f"; {r['not_known']['n']} distances not known" if r["not_known"]["n"] else "")}, {"k": "No-turbine area", "v": f"{r['no_turbine_km2']:.1f} km²", "s": "features and the distance kept from each"},
                  {"k": "No-build area", "v": f"{r['no_build_km2']:.1f} km²", "s": "nothing may be built here"},
                  {"k": "Homes", "v": f"{rec['homes']:,}", "s": f"and {rec['possible_homes']:,} possible: known only from a map"},
                  {"k": "Stated distances", "v": f"{len(r['stated'])}", "s": ("none given" if not stated else "no turbines given" if not turbines else f"{sum(1 for s in r['stated'] if any(x['kept'] is False for x in s['layouts']))} not kept")}],
        "tables": tabs, "findings": [f["text"] for f in r["findings"]], "cautions": [bs.NOTICE], "notes": [o["text"] for o in r["open"]] + ([dk.CREDIT] if osm else []),
        "files": files, "images": [{"file": "baseline_map.png", "alt": "The project area with the no-build area, the no-turbine area and the land left"}], "data": {**r, "taken_out": freed}, "models_used": [],
    }


register(Tool(
    "baseline_assessment", "Baseline assessment: what is there, and what it rules out", "Design",
    "From a boundary or a baseline file, with open data if you ask for it: every constraint of the site with the land it takes, the land left, the distances somebody has stated, and what nobody has checked.",
    [Param("boundary", "Project area", "file", help="An outline: KML, KMZ, GeoJSON or a zipped shapefile. Not needed when the baseline file holds one."),
     Param("baseline", "Baseline file", "file", help="A site baseline of yours: zip of shapefiles, GeoPackage or KMZ. Empty: it begins from the boundary."),
     Param("map", "Open data", "choice", default="download", choices=("download", "file", "none"), words=common.MAP, help="OpenStreetMap is asked with the corners of the study area, and with nothing else."),
     Param("map_file", "Saved map answer", "file", help="openstreetmap.json.gz of an earlier run, or an Overpass JSON answer."),
     Param("name", "Name of the site", "text"),
     Param("turbines", "Turbine positions", "file", help=f"To check a layout: {common.POINT_FILES}."),
     Param("stated", "Distances somebody has stated", "file", help="CSV or Excel: place, feature (its ID) or lat and lon, distance_m, who, role (authority, expert, neighbour or developer), date, document."),
     Param("take_out", "One constraint to take out", "text", help="A category, for example “river”, or feature:<ID>. The land it frees is shown."),
     Param("tip_m", "Tip height of the turbine", "number", default=200.0, unit="m", low=50, high=350), Param("rotor_m", "Rotor diameter", "number", default=160.0, unit="m", low=40, high=300),
     Param("study_km", "Study area round the project area", "number", default=2.0, unit="km", low=0.2, high=20, advanced=True),
     Param("profile", "Screening profile", "text", advanced=True, help="Its distances are used in place of the starting values and of the features' own."),
     Param("density_mw_km2", "Capacity for each km² of land", "number", default=5.0, unit="MW/km²", low=0.5, high=20, advanced=True, help="A rule of thumb for the land a constraint frees."),
     Param("full_load_hours", "Full-load hours a year", "number", unit="h", low=500, high=6500, advanced=True, help="From a layout or a wind estimate of yours: turns the land a constraint frees into energy."),
     Param("record", "Write the Site baseline record (Word)", "bool", default=False), Param("photos", "Folder with the photos of the visit", "folder", advanced=True)],
    run, gives="The no-build and no-turbine areas, the land left, what each constraint costs, stated distances kept or not, and map files.", label="Experimental", example=_example))
