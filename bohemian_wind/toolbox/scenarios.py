"""The kept layouts of a project side by side, with the ground each one stands on: whose it is, and what is closed."""
from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import numpy as np

from .. import land, landstates, layouts
from ..economics import record
from . import Tool, ToolError, common, register
from .parcels import PARCELS, TERMS, WORDS, load
from .review import PROJECT, open_project


def _example(folder: Path) -> dict:
    p = common.example_project(folder, "data", "longterm", "map", "layout", "environment")
    if len(layouts.listing(p)) < 2:
        layouts.demo_alternatives(p)                      # keeps the designed layout and puts a changed copy beside it
        try:
            layouts.use(p, layouts.DEMO_TRY)              # the changed copy is run and kept, so there are two to compare
            p.run("layout", log=lambda m: None)
            p.run("environment", log=lambda m: None)
            layouts.save(p, layouts.DEMO_TRY)
        except Exception:  # noqa: BLE001  (one layout still makes a table)
            pass
    import json  # noqa: PLC0415
    lay = p.result("layout")["positions"]
    lats, lons = [q["lat"] for q in lay], [q["lon"] for q in lay]
    mid, pad = float(np.median(lats)), 0.01
    west, east = min(lons) - pad, max(lons) + pad

    def poly(name, south, north, rights):
        return {"type": "Feature", "properties": {"name": name, "rights": rights},
                "geometry": {"type": "Polygon", "coordinates": [[[west, south], [east, south], [east, north], [west, north], [west, south]]]}}
    f = folder / "parcels_invented.geojson"
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [poly("North farm (invented)", mid, max(lats) + pad, "lease signed"),
                                                                       poly("South farm (invented)", min(lats) - pad / 4, mid, "negotiating")]}), encoding="utf-8")
    return {"project": str(p.folder), "parcels": str(f)}


def run(a: dict, out: Path, log) -> dict:
    p = open_project(a["project"])
    names = [x["name"] for x in layouts.listing(p)]
    if not names:
        raise ToolError("This project has no kept layouts yet. In Layout and energy, under 'Alternative layouts', keep the layout you have, "
                        "change it, run Layout and energy, then Noise and shadow flicker, and keep it again under another name.")
    try:                                          # the parcels of the form, else those that the project's tools worked with last
        ground = landstates.Ground(p, load(a), Path(str(a["parcels"])).name) if a.get("parcels") else landstates.ground(p)
    except land.LandError as e:
        raise ToolError(str(e)) from e
    cols, data = [], []
    for n in names:
        k = layouts.kept(p, n)
        f, s, lay = k["figures"], k.get("screening") or {}, layouts.layout_of(p, n)
        q, how, _ = record.quantities(p, lay, f"layout '{n}'", own=False)
        c = record.figure(p, lay, n) or {}
        p90, no_p90 = layouts.p90(p, k)                    # None and the reason over complex terrain or with no mast
        d = {"name": n, "turbines": f["n_placed"], "capacity_mw": f["capacity_mw"], "net_gwh": f["p50_gwh"], "p90_gwh": p90, "no_p90": no_p90,
             "wake_loss_pct": f["wake_loss_pct"], "noise_homes_over": s.get("noise_homes_over"), "flicker_homes_over": s.get("flicker_homes_over"),
             "road_km": q["road"].value, "cable_km": q["cable"].value, "lengths": how,
             "cost_per_mwh": c.get("cost_of_energy"), "currency": c.get("currency"), "cost_lengths": c.get("lengths"), "cost_on": c.get("on"), "no_cost": c.get("why"), "screened": bool(s)}
        d["land"] = landstates.outward(ground.under(lay))
        data.append(d)
    best = max(data, key=lambda d: d["net_gwh"])

    def fmt(v, digits=1):
        return "not screened" if v is None else f"{v:,.{digits}f}"
    rows = [["Turbines"] + [d["turbines"] for d in data], ["Capacity, MW"] + [fmt(d["capacity_mw"]) for d in data],
            ["Net energy, GWh a year"] + [fmt(d["net_gwh"]) for d in data],
            ["P90 over 10 years, GWh a year"] + [d["no_p90"] if d["p90_gwh"] is None else fmt(d["p90_gwh"]) for d in data],
            ["Wake loss, %"] + [fmt(d["wake_loss_pct"], 2) for d in data],
            ["Homes over the noise level"] + [fmt(d["noise_homes_over"], 0) for d in data],
            ["Homes over a flicker limit"] + [fmt(d["flicker_homes_over"], 0) for d in data],
            ["Roads, km"] + [fmt(d["road_km"], 2) for d in data], ["Cables, km"] + [fmt(d["cable_km"], 2) for d in data], ["Roads and cables from"] + [d["lengths"] for d in data]]
    if any(d["cost_per_mwh"] or d["no_cost"] for d in data):
        rows.append(["Cost of energy, per MWh"] + [f"{d['cost_per_mwh']:.1f} {d['currency']}, {d['cost_lengths']}" if d["cost_per_mwh"] else "not known" for d in data])
    grounds = [d["land"] for d in data]
    rows += ([["Parcels with a turbine"] + [g["parcels_used"] for g in grounds]] if ground.parcels else []) + landstates.rows(grounds)
    common.write_csv(out / "scenarios.csv", ["figure"] + names, rows)
    tables = [{"title": "The kept layouts side by side", "head": ["Figure"] + names, "rows": rows,
               "note": f"A turbine stands in one of the six states, so they add up to the layout. {landstates.TOWER} {landstates.OWN}"}]
    listed = [[d["name"], r["id"], r["state"], r["parcel"] or "none", r["agreement"] or "none on record", r["why"]] for d in data for r in d["land"]["turbines"] if r["state"] != land.SIGNED]
    if listed:
        tables.append({"title": "The turbines that do not stand on signed land", "head": ["Layout", "Turbine", "Counted as", "Parcel", "Agreement", "Why"], "rows": listed})
    if ground.parcels:
        tables.append({"title": "The parcels", "head": ["Parcel", "As written", "Counted as"],
                       "rows": [[q.id, q.status_said or "nothing written", land.CHECK if land.doubt(q.status, q.status_said) else q.status] for q in ground.parcels],
                       "note": "The state is read from the words of the parcel file, or of your table of agreements."})
    cautions = []
    for d in data:
        no = {s: d["land"]["states"][s]["turbines"] for s in (land.REFUSED, land.RESTRICTED) if d["land"]["states"][s]["turbines"]}
        if no:
            cautions.append(f"'{d['name']}' has " + " and ".join(f"{n} turbine{'s' if n != 1 else ''} {landstates.ON[s]}" for s, n in no.items()) + ".")
    for g in grounds:
        cautions += [n for n in g["notes"] if n not in cautions]
    cautions += [f"The cost of energy of '{d['name']}' is not known: {d['no_cost']}" for d in data if d["no_cost"]]
    if not all(d["screened"] for d in data):
        cautions.append("Not every layout was kept with its noise and flicker screening: run Noise and shadow flicker before keeping a layout, to compare the homes affected.")
    try:
        for i in range(1, len(names)):
            cautions += [w for w in layouts.compare(p, names[0], names[i])["warnings"] if w not in cautions and "screening" not in w]
    except layouts.LayoutError:
        pass
    return {
        "headline": f"{len(names)} kept layout{'s' if len(names) != 1 else ''}: '{best['name']}' gives the most energy ({best['net_gwh']:.1f} GWh a year)"
                    + (f"; of its {best['turbines']} turbines {best['land']['states'][land.SIGNED]['turbines']} stand on signed land." if ground.parcels else "."),
        "tiles": [{"k": d["name"], "v": f"{d['net_gwh']:.1f} GWh", "s": f"{d['turbines']} turbines, wake loss {d['wake_loss_pct']:.1f} %"} for d in data[:6]],
        "tables": tables, "cautions": cautions,
        "notes": ["Energy alone does not choose a layout: read the homes affected, the lengths and the land beside it."],
        "files": [{"file": "scenarios.csv", "what": "The table, for a spreadsheet"}],
        "data": {"scenarios": data, "parcels": [{"name": q.id, "said": q.status_said, "status": q.status} for q in ground.parcels] or None, "parcels_file": ground.source or None},
        "models_used": [],
    }


register(Tool(
    "scenarios", "Layouts and land side by side", "Explore",
    "Every kept layout of a project in one table: energy, wakes, homes affected, lengths, cost, and the ground its turbines stand on, in six states.",
    [PROJECT, replace(PARCELS, required=False, help="Optional: the parcels that this project worked with last are taken. " + PARCELS.help), TERMS, WORDS],
    run, gives="One table across the kept layouts with the turbines and megawatts on signed, negotiating, unknown, refused and restricted land, and what is still open.",
    label="Experimental", example=_example))
