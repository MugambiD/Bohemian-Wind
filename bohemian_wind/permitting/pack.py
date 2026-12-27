"""Builds the permitting pack from a project's latest results."""
from __future__ import annotations

import csv
import html
import json
import shutil
from datetime import datetime
from pathlib import Path

from .. import issuer, notices, trial
from .. import climate as _climate
from ..environment.baseline import home_told
from ..folders import fresh_folder
from ..terrain import utm

NAVY, TEAL, TINT = "#222952", "#008781", "#E6F3F2"

CSS = f"""
*{{box-sizing:border-box}}body{{font-family:Lato,'Segoe UI',Arial,sans-serif;color:#16202A;background:#EEF1F0;margin:0}}
main{{max-width:1000px;margin:0 auto;background:#fff;padding:36px 44px 56px}}
header{{display:flex;justify-content:space-between;align-items:flex-end;border-bottom:3px solid {TEAL};padding-bottom:14px}}
header img{{height:44px}}header p{{margin:0;color:#4A5560;font-size:12px;text-align:right}}
h1{{color:{NAVY};font-size:26px;margin:26px 0 4px}}h2{{color:{NAVY};font-size:17px;margin:34px 0 8px}}
h3{{color:{TEAL};font-size:13.5px;margin:20px 0 6px}}p,li{{font-size:13px;line-height:1.5;max-width:74ch}}
.lead{{font-size:14.5px;color:#4A5560}}.flag{{background:#FFF6DD;border-left:4px solid #EDA100;padding:10px 14px;font-size:12.5px;margin:16px 0}}.flag.incomplete{{background:#FDECEA;border-left-color:#B3261E}}.flag.incomplete ul{{margin:6px 0 0;padding-left:18px}}
.tiles{{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:16px 0}}
.tile{{background:{TINT};border-radius:6px;padding:11px 13px}}.tile b{{display:block;font-size:20px;color:{NAVY}}}
.tile span{{font-size:11.5px;color:#4A5560}}
.tw{{overflow-x:auto}}table{{border-collapse:collapse;font-size:12px;margin:8px 0;width:100%;font-variant-numeric:tabular-nums}}
th,td{{border-bottom:1px solid #DCE3E1;padding:5px 8px;text-align:left;white-space:nowrap}}
th{{background:{NAVY};color:#fff;font-weight:600}}td.wrap{{white-space:normal}}
td.over{{color:#B3261E;font-weight:700}}img.map{{width:100%;border:1px solid #DCE3E1;margin:8px 0}}
footer{{margin-top:40px;border-top:1px solid #DCE3E1;padding-top:12px;font-size:11.5px;color:#4A5560}}
@media print{{body{{background:#fff}}main{{padding:0}}h2{{break-after:avoid}}table,img{{break-inside:avoid}}}}
"""


def _e(v) -> str:
    return html.escape(str(v))


def _table(head: list, rows: list, over_col: int | None = None) -> str:
    out = ["<div class='tw'><table><tr>" + "".join(f"<th>{_e(h)}</th>" for h in head) + "</tr>"]
    for r in rows:
        cells = []
        for i, v in enumerate(r):
            cls = " class='over'" if over_col is not None and i == over_col and str(v).startswith("Over") else ""
            cells.append(f"<td{cls}>{_e(v)}</td>")
        out.append("<tr>" + "".join(cells) + "</tr>")
    out.append("</table></div>")
    return "".join(out)


def _kml(name: str, turbines: list, mast: dict, homes: list, tip_m: float) -> str:
    def mark(n, lat, lon, desc, style):
        return (f"<Placemark><name>{_e(n)}</name><description>{_e(desc)}</description><styleUrl>#{style}</styleUrl>"
                f"<Point><coordinates>{lon:.6f},{lat:.6f},0</coordinates></Point></Placemark>")
    parts = ['<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>',
             f"<name>{_e(name)}: indicative layout</name>",
             "<description>Developer layout for discussion. Positions may change.</description>"]
    for sid, colour in (("turbine", "ff818700"), ("mast", "ff2659d9"), ("home", "ffe58739")):   # KML colours: aabbggrr
        parts.append(f'<Style id="{sid}"><IconStyle><color>{colour}</color><scale>1.0</scale></IconStyle></Style>')
    parts.append("<Folder><name>Turbines</name>")
    parts += [mark(t["id"], t["lat"], t["lon"], f"Ground {t['ground_elev_m']:.0f} m; blade tip {tip_m:.1f} m above ground", "turbine")
              for t in turbines]
    parts.append("</Folder><Folder><name>Met mast</name>")
    parts.append(mark("Met mast", mast["lat"], mast["lon"], "Measurement mast", "mast"))
    parts.append("</Folder>")
    if homes:
        parts.append("<Folder><name>Homes assessed</name>")
        parts += [mark(h["name"], h["lat"], h["lon"], "Receptor used for the noise and flicker screening", "home") for h in homes]
        parts.append("</Folder>")
    parts.append("</Document></kml>")
    return "".join(parts)


def _sources(bld: dict | None) -> str:
    src = (bld or {}).get("sources") or {}
    names = [n for k, n in (("osm", "OpenStreetMap"), ("microsoft", "Microsoft's building footprints")) if (src.get(k) or {}).get("ok")]
    return " and ".join(names) + (f", fetched {bld['fetched']}" if bld and bld.get("fetched") else "") if names else "open data"


def _open_block(project) -> str:
    """The summary page's first block after the notice: the open points, and what nobody has checked yet."""
    from .. import decide, reporting  # noqa: PLC0415
    from .. import evidence as ev  # noqa: PLC0415
    topics = [x for x in decide.lines(project)
              if x["key"] in ("protected", "heritage", "aviation", "telecom", "land_rights", "grid") and x["state"] in (ev.UNKNOWN, ev.NONE_MAPPED)]
    unchecked = [f"{x['topic']} ({x['state']})" for x in topics]
    pts = [p for _, p in reporting.open_points(project, ("explore", "design"))
           if not any(p.startswith(x["topic"] + ":") for x in topics)]        # said once, in the list of what nobody checked
    out = "<div class='flag'><b>Open points</b><ul>" + ("".join(f"<li>{_e(x)}</li>" for x in pts) or "<li>None recorded.</li>") + "</ul></div>"
    if unchecked:
        out += ("<div class='flag'><b>Not checked by anyone yet</b><p>" + _e("; ".join(unchecked)) + ". This pack shows what the "
                "maps and the screening hold; it is not a check of these topics, and \"none mapped\" is not \"none there\".</p></div>")
    return out


def _labels(project) -> dict:
    """The evidence label of each model the pack's figures rest on; the energy takes the least tested of flow and wake."""
    from .. import assumptions, review  # noqa: PLC0415
    lab = {m["family"]: m["label"] for m in assumptions.models_used(project)}
    lab["energy"] = review._weakest_label([lab.get("flow"), lab.get("wake")]) or ""
    return lab


def _incomplete(missing: list) -> str:
    """The flag at the top of the summary when the pack lacks a file its results point to. A screening never run
    is a different thing, and is said in its own section."""
    if not missing:
        return ""
    items = "".join(f"<li><b>{_e(m['file'])}</b>: {_e(m['what'])}. Expected at {_e(m['expected_at'])}; {_e(m['why'])}.</li>" for m in missing)
    return (f"<div class='flag incomplete'><b>Incomplete pack.</b> The results this pack is built on point to "
            f"{len(missing)} file{'s' if len(missing) != 1 else ''} that could not be included. Do not send it on as it is: run the "
            f"steps that made them again, then build the pack again.<ul>{items}</ul></div>")


def _gis_files(project, lay: dict, t: dict, out_dir: Path, put, log) -> None:
    import zipfile  # noqa: PLC0415

    from .. import gis  # noqa: PLC0415
    site = project.site()
    crs = gis.crs_for(site["lat"], site["lon"])
    fields = [("ID", "C", 20, 0), ("Hub_m", "N", 8, 1), ("Rotor_m", "N", 8, 1), ("Tip_m", "N", 8, 1), ("Ground_m", "N", 9, 1),
              ("Easting", "N", 12, 1), ("Northing", "N", 12, 1)]
    feats = [gis.GFeature("point", [(p["lat"], p["lon"])], {"ID": p["id"], "Hub_m": t["hub_m"], "Rotor_m": t["rotor_m"],
                                                           "Tip_m": t["tip_height_m"], "Ground_m": round(p["ground_elev_m"], 1),
                                                           "Easting": p["easting"], "Northing": p["northing"]})
             for p in lay["positions"]]
    tmp = out_dir / ".turbines"
    parts = gis.write_shapefile(tmp / "turbines", "point", feats, fields, crs)
    with zipfile.ZipFile(put("turbines_shapefile.zip", f"Turbine positions as a shapefile in {crs.name} (EPSG:{crs.epsg})"),
                         "w", zipfile.ZIP_DEFLATED) as z:
        for q in parts:
            z.write(q, q.name)
    for q in parts:
        q.unlink()
    tmp.rmdir()
    used = lay.get("baseline")
    if not used:
        return
    from ..environment import baseline  # noqa: PLC0415
    from .. import confidential  # noqa: PLC0415
    from ..environment.restrictions import Turbine  # noqa: PLC0415
    veil = confidential.veil(project)
    b = veil.b
    tip, rotor = float(t["tip_height_m"]), float(t["rotor_m"])
    overrides = project.distances()
    stem = Path(used["file"]).stem + "_as_used"
    out = baseline.export(b, out_dir, stem, overrides, tip, rotor, turbines_latlon=[(p["lat"], p["lon"]) for p in lay["positions"]],
                          crs=crs, note=veil.said)
    for q in confidential.write_places(out_dir, veil.places(Turbine(tip, rotor, project.foundation_m()), overrides, (site["lat"], site["lon"])), veil, b.origin) if veil.entries else []:
        put(q["file"], q["what"])
    files_ = {"zip": out["zip"].name, "kmz": out["kmz"].name}
    put(files_["zip"], "The site baseline as the layout used it: its layers, each feature's buffer, one point per receptor (the one "
                       "nearest the turbines), and the exclusion and buffer areas drawn from the features (shapefiles)")
    put(files_["kmz"], "The same site baseline, for Google Earth")
    chk = baseline.write_checklist(b, out_dir, overrides, tip, rotor)
    put(chk["md"].name, "The check of the site baseline against the baseline rules")
    chk["csv"].unlink(missing_ok=True)


def build(project, log=print) -> dict:
    """project: bohemian_wind.project.Project with a layout result. Returns the pack's files (paths relative to the
    project folder)."""
    from .. import confidential  # noqa: PLC0415
    confidential.guard(project)
    lay = project.result("layout")
    env = project.result("environment") if project.status("environment") == "done" else None
    env_old = project.stale_reason("environment")      # a screening that is out of date stays out of the pack, and the pack says so
    if env_old:
        log(f"The noise and shadow flicker screening is out of date and is left out of the pack. {env_old}")
    data, lt, wmap = project.result("data") or {}, project.result("longterm"), project.result("map") or {}
    name = project.s["name"]
    site = project.site()
    stamp = f"{datetime.now():%Y-%m-%d}"
    # a folder of its own: a second pack on the same day used to be written into the first, where the maps and tables
    # of a screening that is no longer part of the pack stayed behind as if they were
    out_dir = fresh_folder(project.path("permitting", "x").parent, f"pack_{stamp}")
    t = lay["turbine"]
    files = []
    origin = lay.get("receptor_origin") or {}                      # where the homes came from (project.receptors)
    bld = project.result("buildings") if origin.get("fetched") else None

    missing = []                                 # files the results point to that could not be put in the pack

    def put(fname: str, what: str) -> Path:
        files.append({"file": project.rel(out_dir / fname), "what": what})
        return out_dir / fname

    # 1 turbine coordinates
    with open(put("turbine_coordinates.csv", "Turbine positions: latitude and longitude (WGS 84), UTM, ground elevation, hub and tip heights"),
              "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["id", "latitude_wgs84", "longitude_wgs84", "utm_zone", "easting_m", "northing_m", "ground_elevation_m_amsl",
                    "hub_height_m_agl", "rotor_diameter_m", "tip_height_m_agl", "tip_elevation_m_amsl"])
        for p in lay["positions"]:
            w.writerow([p["id"], f"{p['lat']:.6f}", f"{p['lon']:.6f}", p["utm_zone"], p["easting"], p["northing"],
                        f"{p['ground_elev_m']:.1f}", t["hub_m"], t["rotor_m"], t["tip_height_m"], p["tip_amsl_m"]])
    # 2 GIS files
    homes = (env or {}).get("noise", {}).get("receptors", [])
    feats = [{"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(p["lon"], 6), round(p["lat"], 6)]},
              "properties": {"kind": "turbine", "id": p["id"], "ground_elevation_m": round(p["ground_elev_m"], 1),
                             "hub_height_m": t["hub_m"], "tip_height_m": t["tip_height_m"]}} for p in lay["positions"]]
    feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(site["lon"], 6), round(site["lat"], 6)]},
                  "properties": {"kind": "met mast"}})
    for h in homes:
        feats.append({"type": "Feature", "geometry": {"type": "Point", "coordinates": [round(h["lon"], 6), round(h["lat"], 6)]},
                      "properties": {"kind": "home", "name": h["name"]}})
    n_homes = int(((env or {}).get("noise") or {}).get("n_receptors") or len(homes))
    which = "assessed homes" if len(homes) >= n_homes else f"the {len(homes)} homes with the highest noise levels (of {n_homes:,} assessed)"
    put("layout.geojson", f"Turbines, mast and {which} for GIS software (WGS 84)").write_text(
        json.dumps({"type": "FeatureCollection", "features": feats}, indent=1), encoding="utf-8")
    put("layout.kml", "The same, for Google Earth").write_text(_kml(name, lay["positions"], site, homes, t["tip_height_m"]), encoding="utf-8")
    # 3 constraints
    with open(put("constraints_applied.csv", "Each siting rule and the area it removed"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["rule", "area_removed_km2", "area_left_km2"])
        for s in lay["constraints"]["steps"]:
            w.writerow([s["rule"], s["removed_km2"], s["left_km2"]])
        if (lay["constraints"] or {}).get("not_known_text"):
            w.writerow([lay["constraints"]["not_known_text"], "", ""])
    # turbines as a shapefile in the site's UTM zone, for the GIS team; the site baseline as the layout used it
    try:
        _gis_files(project, lay, t, out_dir, put, log)
    except Exception as e:  # noqa: BLE001  (the pack stands without them)
        log(f"GIS files not added to the pack: {e}")
    # 4 copies of tables and maps
    for rel, fname, what in ((lay.get("map_print"), "map_layout.png", "Layout over the wind map"),
                             (wmap.get("map_print"), "map_wind.png", "Wind map"),
                             ((env or {}).get("noise_map_print"), "map_noise.png", "Noise screening map"),
                             ((env or {}).get("flicker_map_print"), "map_shadow_flicker.png", "Shadow flicker screening map"),
                             ((env or {}).get("noise_csv"), "noise_at_homes.csv", "Noise level at each home against the limit"),
                             ((env or {}).get("flicker_csv"), "shadow_flicker_at_homes.csv", "Worst-case shadow flicker at each home"),
                             ("layout/beyond_radius.csv" if lay.get("beyond_radius") else None, "turbines_left_out.csv",
                              "Turbine positions given but left out: too far from the mast for its data to stand for them"),
                             (((env or {}).get("not_assessed") or {}).get("csv"), "homes_not_assessed.csv",
                              "Homes outside the terrain of the wind map: not assessed for noise or shadow flicker")):
        if rel and (project.folder / rel).is_file():
            shutil.copyfile(project.folder / rel, put(fname, what))
        elif rel:                                # the results say it was made: it has been moved or deleted since
            missing.append({"file": fname, "what": what, "expected_at": rel, "why": "the file is no longer in the project folder"})
    raster = wmap.get("raster")
    extra = [(raster, Path(raster).name, "The wind map as a GIS raster on WGS84 latitude and longitude (mean wind speed, m/s), for QGIS")] if raster else []
    if raster and raster.lower().endswith(".asc"):
        extra.append((str(Path(raster).with_suffix(".prj").as_posix()), Path(raster).with_suffix(".prj").name, "Its coordinate system (WGS84)"))
    for rel, fname, what in [(lay.get("kmz"), "wind_map_and_layout.kmz", "Wind map in its wind speed classes with the turbines, key and energy rose, for Google Earth")] + extra:
        if rel and (project.folder / rel).is_file():
            shutil.copyfile(project.folder / rel, put(fname, what))
        elif rel:
            missing.append({"file": fname, "what": what, "expected_at": rel, "why": "the file is no longer in the project folder"})
    try:                                         # the Word reports, written afresh from the results the pack stands on
        from ..reports import build as _reports  # noqa: PLC0415
        for r in _reports.write_all(project, log=log)["files"]:
            shutil.copyfile(project.folder / r["file"], put(Path(r["file"]).name, f"{r['what']} ({'PDF' if r['file'].lower().endswith('.pdf') else 'Word'})"))
    except Exception as e:  # noqa: BLE001
        log(f"Reports not added to the pack: {e}")
        missing.append({"file": "Word and PDF reports", "what": "The wind resource analysis and the other reports",
                        "expected_at": "reports/", "why": f"they could not be written: {e}"})
    if missing:
        log(f"INCOMPLETE PACK: {len(missing)} expected file{'s' if len(missing) != 1 else ''} could not be included: "
            + "; ".join(f"{m['file']} ({m['why']})" for m in missing) + ". Run the steps that made them again, then build the pack again.")
    by = issuer.details(project)                 # who the pack is from: the user, never the maker of the program
    if by["logo"]:
        shutil.copyfile(by["logo"], out_dir / "logo.png")

    # 5 summary page
    u = lay["uncertainty"]
    labels = _labels(project)
    mz = utm(site["lat"], site["lon"])
    tiles = [(f"{lay['n_placed']} × {t['rated_kw'] / 1000:g} MW", "Turbines (the user's own turbine data)" if t.get("library") else "Turbines (generic class)"), (f"{lay['capacity_mw']:.1f} MW", "Installed capacity"),
             (f"{t['hub_m']:g} m / {t['tip_height_m']:g} m", "Hub height / blade tip height"),
             (f"{lay['p50_gwh']:.0f} GWh/yr", f"Net energy, P50 (screening estimate) · {labels.get('energy', '')}")]
    rows_t = [[p["id"], f"{p['lat']:.6f}", f"{p['lon']:.6f}", p["utm_zone"], f"{p['easting']:.0f}", f"{p['northing']:.0f}",
               f"{p['ground_elev_m']:.0f}", f"{p['tip_amsl_m']:.0f}"] for p in lay["positions"]]
    sec = [f"""<header><div>{f'<img src="logo.png" alt="{_e(issuer.who(by))}">' if by["logo"] else f'<b>{_e(by["organisation"] or by["name"])}</b>'}</div>
<p>Permitting support pack{f'<br>{_e(by["prefix"])}PACK-{_e(stamp)}' if by["prefix"] else f'<br>{_e(stamp)}'}<br>Prepared by: {_e(issuer.who(by))}<br>Made with Bohemian Wind v{_e(trial.version())}</p></header>
<h1>{_e(name)}</h1><p class="lead">Indicative wind farm layout and screening results, prepared to open discussions with
authorities and consultants.</p>
<div class="flag"><b>[COMPLIANCE]</b> {_e(notices.estimate_note(lay))} The noise and shadow flicker figures are screening
calculations. This pack does not replace the environmental and social impact assessment, accredited noise and
flicker studies, aviation clearance or grid studies that a permit may need, and it makes no statement about what
the law requires. Turbine positions are indicative and may change.</div>
{_incomplete(missing)}
{_open_block(project)}
<div class="tiles">{''.join(f"<div class='tile'><b>{_e(a)}</b><span>{_e(b)}</span></div>" for a, b in tiles)}</div>"""]
    sec.append(f"""<h2>1. Site and measurement</h2>
<p>Met mast at {site['lat']:.6f}, {site['lon']:.6f} (WGS 84; UTM zone {mz['zone']}{mz['hemisphere']}, {mz['easting']:.0f} E,
{mz['northing']:.0f} N){f", ground elevation about {site['elevation_m']:.0f} m" if site.get('elevation_m') is not None else ""}.
Measured {_e(str(data.get('period', ['', ''])[0])[:10])} to {_e(str(data.get('period', ['', ''])[1])[:10])}:
mean wind speed {data.get('mean_ws', float('nan')):.2f} m/s at {data.get('top_height_m', 0):g} m over all valid records{f" ({data['momm_ws']:.2f} m/s as the mean of monthly means)" if data.get('momm_ws') else ""}, {data.get('recovery_pct', 0):.1f} % valid data
({_e(data.get('format', ''))}).
{(f"No long-term correction was applied: the reference {_climate.loose_words(lt)}, so the mean of the {lt['months']} months used, {lt['measured']:.2f} m/s at {lt['height_m']:g} m, stands for the long term." if lt.get('applied') is False else f"Long-term mean {lt['long_term']:.2f} m/s at {lt['height_m']:g} m: the mean of the {lt['months']} months used, {lt['measured']:.2f} m/s, times a long-term factor of {lt['factor']:.3f} (monthly correlation r = {lt['r']:.2f}).") if lt else "No long-term correction was applied."}</p>""")
    if (out_dir / "map_layout.png").is_file():
        sec.append("<h2>2. Layout</h2><img class='map' src='map_layout.png' alt='Layout map'>")
    sec.append("<h3>Turbine positions</h3>" + _table(
        ["Turbine", "Latitude", "Longitude", "UTM zone", "Easting, m", "Northing, m", "Ground, m amsl", "Blade tip, m amsl"], rows_t))
    sec.append(f"<p>Turbine class: {_e(t['name'])}, rotor {t['rotor_m']:g} m, hub height {t['hub_m']:g} m, blade tip {t['tip_height_m']:g} m "
               "above ground. "
               + (f"The turbine is {_e(t.get('name') or t['library'])} from the user's own library; using it here is not a choice of make or model.</p>" if t.get("library") else
                  "A generic turbine of this size was used; the make and model are not chosen.</p>"))
    sec.append("<h2>3. Siting rules applied</h2>" + _table(
        ["Rule", "Area removed, km²", "Area left, km²"],
        [[s["rule"], f"{s['removed_km2']:.2f}", f"{s['left_km2']:.2f}"] for s in lay["constraints"]["steps"]]))
    if lay["constraints"].get("withheld"):
        sec.append(f"<p>{_e(lay['constraints']['withheld'])}</p>")
    sec.append(f"<p>Buildable area after all rules: {lay['constraints']['buildable_km2']:.1f} km².{' ' + lay['constraints']['not_known_text'] + '.' if lay['constraints'].get('not_known_text') else ''} The rules and buffer distances are the "
               "developer's own; confirm them against the requirements that apply to the site.</p>")
    levels = ([["P75 and P90", u["instead"]]] if u.get("withheld") else             # complex terrain (energy.exceedance)
              [["P75 / P90, 10-year average", f"{u['p75_10_year']:.0f} / {u['p90_10_year']:.0f} GWh a year"],
               ["P90, any single year", f"{u['p90_1_year']:.0f} GWh"]])
    sec.append("<h2>4. Energy estimate</h2>\n" + _table(["Item", "Value"], [
        ["Gross energy (no wakes, no losses)", f"{lay['gross_gwh']:.0f} GWh a year"],
        ["Wake loss", f"{lay['wake_loss_pct']:.1f} % ({lay['wake_model_name']})"],
        ["Other losses", f"{lay['other_loss_pct']:.1f} %"], ["Net energy, P50", f"{lay['p50_gwh']:.0f} GWh a year"],
        ["Capacity factor", f"{100 * lay['capacity_factor']:.1f} %"]] + levels)
        + "\n" + (f"<p>{_e(u['why'])}</p>" if u.get("withheld") else "") + f"\n<p>{_e(notices.estimate_note(lay))}</p>")
    checks = list(dict.fromkeys((lay.get("warnings") or []) + ((lt or {}).get("cautions") or [])))
    if checks:
        sec.append("<div class='flag'><b>Check before relying on these figures</b><ul>"
                   + "".join(f"<li>{_e(c)}</li>" for c in checks) + "</ul></div>")
    n = 5
    if env:
        nz, fl = env["noise"], env["flicker"]
        sec.append(f"""<h2>{n}. Noise screening</h2>
<p>{nz['n_receptors']:,} homes assessed; {nz['over_limit']:,} above the {nz['limit_dba']:g} dB(A) level used here
({nz['over_limit_with_uncertainty']:,} with a {nz['uncertainty_db']:g} dB allowance). Sound power {nz['sound_power_dba']:g} dB(A) per turbine.
Method: {_e(nz['method'])}. Evidence label: {_e(labels.get('noise', ''))}.</p>""")
        if nz.get("terrain"):
            nt = nz["terrain"]
            sec.append(f"<p>Terrain: the corrections of the Institute of Acoustics' Good Practice Guide raise the level by 3 dB on paths "
                       f"across concave ground ({nt['homes_concave']:,} homes have at least one) and lower it by 2 dB where the ground "
                       f"hides a blade tip from the home ({nt['homes_tip_hidden']:,} homes). Taken together they raise the level at "
                       f"{nt['homes_raised']:,} homes and lower it at {nt['homes_lowered']:,}. The map follows the same corrections.</p>")
        if origin.get("fetched"):
            sec.append(f"<p>Where the homes come from: {origin['fetched']:,} buildings from open data ({_e(_sources(bld))})"
                       + (f" and {origin['yours']:,} marked by the developer" if origin.get("yours") else "")
                       + (f"; the developer's file took {origin['taken_out']:,} buildings out" if origin.get("taken_out") else "")
                       + ". Every building is counted as a home. The open data list buildings of every kind, the footprints "
                       "are machine detections in imagery, and none of it was surveyed on the ground.</p>")
            gaps = [w for w in (bld or {}).get("warnings") or []]
            if gaps:
                sec.append("<div class='flag'><b>Where the building sources disagree</b><ul>"
                           + "".join(f"<li>{_e(g)}</li>" for g in gaps) + "</ul></div>")
        na = env.get("not_assessed")
        if na:                                  # homes the screening could not reach are said, never dropped without a word
            near = int(na.get("within_reach") or 0)
            sec.append(f"<p>Not assessed: {na['n']:,} of the {na['of']:,} homes lie outside the terrain of the wind map, the "
                       f"nearest {na['nearest_turbine_m'] / 1000:.1f} km from a turbine. "
                       + (f"{near:,} of them {'is' if near == 1 else 'are'} near enough for noise over the level used or for "
                          "shadow flicker. " if near else
                          f"All of them are more than {env['reach_m'] / 1000:.1f} km from every turbine, beyond the reach of "
                          "noise over the level used and of shadow flicker by the methods used here. ")
                       + "They are listed in homes_not_assessed.csv.</p>")
        if env.get("cautions"):
            sec.append("<div class='flag'><b>The screening is incomplete</b><ul>"
                       + "".join(f"<li>{_e(c)}</li>" for c in env["cautions"]) + "</ul></div>")
        if (out_dir / "map_noise.png").is_file():
            sec.append("<img class='map' src='map_noise.png' alt='Noise map'>")
        if nz.get("withheld_text"):
            sec.append(f"<p>{_e(nz['withheld_text'])}</p>")
        sec.append(_table(["Home", "Level, dB(A)", "With allowance", "Nearest turbine", "Distance, m", "Against the level used"],
                          [[home_told(r), f"{r['level_dba']:.1f}", f"{r['level_plus_uncertainty_dba']:.1f}", r["nearest_turbine"],
                            f"{r['distance_m']:.0f}", "Over" if r["over_limit"] else "Within"] for r in nz["receptors"][:25]], over_col=5))
        if nz["n_receptors"] > 25:
            sec.append(f"<p>The 25 highest of {nz['n_receptors']:,} homes are shown; the full list is in noise_at_homes.csv.</p>")
        n += 1
        sec.append(f"""<h2>{n}. Shadow flicker screening</h2>
<p>{fl['with_any_flicker']:,} of {fl['n_receptors']:,} homes could see flicker; {fl['over_limit']:,} exceed {fl['limit_hours_year']:g} hours a year or
{fl['limit_min_day']:g} minutes a day in the astronomical worst case (sun always shining, rotor always turning and facing the
sun, {"no tree or wall in between; the hills taken into account" if fl.get("terrain_hides") else "nothing in between"}). Real flicker is a fraction of this. Stopping turbines whenever a home could be affected would cost at most
{fl['shutdown_upper_bound_pct']:.2f} % of operating time. Method: {_e(fl['method'])}. Evidence label: {_e(labels.get('flicker', ''))}.</p>""")
        if fl.get("expected"):
            ex, bud = fl["expected"], fl.get("budget")
            sec.append(f"<p>Expected case: at most {ex['highest_hours']:.0f} hours a year at a home. {_e(ex['method'][0].upper() + ex['method'][1:])}."
                       + (f" With a budget of {bud['hours']:g} expected hours a year per home, {bud['homes_over']:,} homes are over it; "
                          f"stopping the turbines as far as needed would cost {bud['shutdown_loss_pct']:.2f} % of the energy." if bud else "")
                       + "</p>")
        if fl.get("terrain"):
            ft = fl["terrain"]
            sec.append(f"<p>Terrain: a minute counts only when the hills leave the sun in view from the window. They hide some of the "
                       f"minutes at {ft['homes_with_minutes_hidden']:,} homes; {fl['over_limit']:,} homes are above a limit, against "
                       f"{ft['over_limit_without_terrain']:,} if the hills are ignored, and the highest worst case falls from "
                       f"{ft['highest_hours_without_terrain']:.0f} to {fl['highest_hours']:.0f} hours a year.</p>")
        if (out_dir / "map_shadow_flicker.png").is_file():
            sec.append("<img class='map' src='map_shadow_flicker.png' alt='Shadow flicker map'>")
        shown = [r for r in fl["receptors"] if r["hours_per_year"] > 0][:25]
        more = fl["with_any_flicker"] - len(shown)
        hills = bool(fl.get("terrain"))
        sec.append(_table(["Home", "Hours a year, worst case"] + (["Without the hills, hours"] if hills else [])
                          + ["Longest day, min", "Days", "Turbines", "Against the limits used"],
                          [[home_told(r), f"{r['hours_per_year']:.1f}"]
                           + ([f"{r.get('hours_per_year_without_terrain', r['hours_per_year']):.1f}"] if hills else [])
                           + [f"{r['max_minutes_per_day']:.0f}", r["days_with_flicker"],
                              ", ".join(r["turbines"]), "Over" if r["over_limit"] else "Within"] for r in shown],
                          over_col=6 if hills else 5)
                   if shown else "<p>No home is within range of flicker.</p>")
        if shown and more > 0:
            sec.append(f"<p>The {len(shown)} longest of {fl['with_any_flicker']:,} homes with flicker are shown; the full list is in "
                       "shadow_flicker_at_homes.csv.</p>")
        n += 1
    else:
        sec.append(f"<h2>{n}. Noise and shadow flicker</h2><p>Not included: "
                   + (f"the screening is out of date. {_e(env_old)} Run Noise and shadow flicker again, then create this evidence again."
                      if env_old else "run Noise and shadow flicker with the homes round the site, then create this evidence again.") + "</p>")
        n += 1
    credits = list(dict.fromkeys((wmap.get("credits") or []) + ([lt["credit"]] if lt and lt.get("credit") else [])))
    if origin.get("fetched") and bld:
        credits += [f"Buildings. {a} The lists of homes in this pack are drawn from it: keep this notice with them."
                    for a in bld.get("attribution") or []]
    sec.append(f"""<h2>{n}. What this pack is based on</h2>
<ul>{''.join(f'<li>{_e(x)}</li>' for x in lay.get('notes', []))}</ul>
<h3>Data sources</h3><ul>{''.join(f'<li>{_e(c)}</li>' for c in credits) or '<li>Project measurements and files supplied by the developer.</li>'}</ul>
<h3>Usually still needed for a permit</h3>
<ul><li>Environmental and social impact assessment by a registered expert, including birds and bats, and consultation with the community.</li>
<li>Noise and shadow flicker studies to the standard the authority asks for, with the chosen turbine's data.</li>
<li>Aviation and telecommunication clearances: the coordinates and tip elevations in turbine_coordinates.csv are the usual starting point.</li>
<li>Land agreements, grid connection study and the energy regulator's licences.</li></ul>
<p>The list is a reminder, not legal advice: requirements differ by country and change.</p>
<h3>Files in this pack</h3>{_table(["File", "What it holds"], [[Path(f["file"]).name, f["what"]] for f in files])}
<footer>{f'{_e(by["footer"])}<br>' if by["footer"] else ''}Prepared by: {_e(issuer.who(by))}. Made with Bohemian Wind v{_e(trial.version())}, free open-source software.</footer>""")
    page = (f"<!doctype html><html lang='en'><head><meta charset='utf-8'><title>{_e(name)}: permitting support pack</title>"
            f"<style>{CSS}</style></head><body><main>{''.join(sec)}</main></body></html>")
    index = out_dir / "index.html"
    index.write_text(page, encoding="utf-8")
    log(f"Permitting evidence: {len(files) + 1} files in {project.rel(out_dir)}.")
    if missing:
        with open(out_dir / "INCOMPLETE_PACK.txt", "w", encoding="utf-8") as fh:
            fh.write("This pack is incomplete. The results it is built on point to these files, which could not be included:\n\n")
            fh.writelines(f"- {m['file']}: {m['what']}. Expected at {m['expected_at']}; {m['why']}.\n" for m in missing)
            fh.write("\nRun the steps that made them again, then build the pack again.\n")
    return {"folder": project.rel(out_dir), "index": project.rel(index), "files": files, "with_environment": bool(env),
            "environment_out_of_date": bool(env_old), "incomplete": bool(missing), "missing": missing}
