"""The kept layouts of a project side by side, with the land each one stands on and whose it is."""
from __future__ import annotations

import re
from pathlib import Path

import numpy as np

from .. import layouts
from ..energy import cost
from . import Param, Tool, ToolError, common, register
from .review import PROJECT, open_project

RIGHTS_FIELDS = ("rights", "land_rights", "landrights", "status", "tenure", "agreement")
SECURED = re.compile(r"lease|owned|own |option|secured|signed|agreed|title", re.I)
TALKS = re.compile(r"negoti|talk|pending|offer|draft|in progress|discuss", re.I)
STATES = ("secured", "in talks", "no rights recorded")


def rights_state(text) -> str:
    """One of STATES from what a parcel's rights field says. Anything not understood counts as no rights recorded."""
    t = str(text or "").strip()
    if not t or re.search(r"\b(no|none|not|refus|declin|disput|un(signed|secured|leased|agreed))\w*", t, re.I):
        return STATES[2]
    return STATES[0] if SECURED.search(t) else STATES[1] if TALKS.search(t) else STATES[2]


def _inside(lat: float, lon: float, ring: list) -> bool:
    x, y, inside = lon, lat, False
    for (y1, x1), (y2, x2) in zip(ring, ring[1:] + ring[:1]):
        if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
            inside = not inside
    return inside


def read_parcels(path) -> list:
    out = []
    for i, f in enumerate(f for f in common.features(path) if f.kind == "polygon"):
        low = {str(k).lower(): v for k, v in (f.props or {}).items()}
        said = next((low[k] for k in RIGHTS_FIELDS if low.get(k) not in (None, "")), "")
        out.append({"name": f.name or f"Parcel {i + 1}", "ring": [tuple(p) for p in f.coords[0]], "holes": [[tuple(p) for p in r] for r in f.coords[1:]],
                    "rights_said": str(said), "rights": rights_state(said)})
    if not out:
        raise ToolError(f"No parcels (closed areas) were found in {Path(path).name}.")
    return out


def assign(positions: list, parcels: list) -> list:
    """For each turbine: the parcel it stands on (the first that holds it) and that parcel's rights, or None."""
    out = []
    for q in positions:
        hit = next((p for p in parcels if _inside(q["lat"], q["lon"], p["ring"]) and not any(_inside(q["lat"], q["lon"], h) for h in p["holes"])), None)
        out.append({"id": q["id"], "parcel": hit["name"] if hit else None, "rights": hit["rights"] if hit else None})
    return out


def land(positions: list, parcels: list) -> dict:
    a = assign(positions, parcels)
    return {"parcels_used": len({x["parcel"] for x in a if x["parcel"]}), "outside": sum(1 for x in a if not x["parcel"]),
            **{s: sum(1 for x in a if x["rights"] == s) for s in STATES}, "turbines": a}


def _example(folder: Path) -> dict:
    from .. import demo  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout", "environment"):
        if p.status(step) != "done":
            p.run(step, log=lambda m: None)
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
    parcels = read_parcels(a["parcels"]) if a.get("parcels") else None
    cols, data = [], []
    for n in names:
        k = layouts.kept(p, n)
        f, s, c = k["figures"], k.get("screening") or {}, k.get("cost") or {}
        x, y = [q["x"] for q in k["positions"]], [q["y"] for q in k["positions"]]
        p90, no_p90 = layouts.p90(p, k)                    # None and the reason over complex terrain or with no mast
        d = {"name": n, "turbines": f["n_placed"], "capacity_mw": f["capacity_mw"], "net_gwh": f["p50_gwh"], "p90_gwh": p90, "no_p90": no_p90,
             "wake_loss_pct": f["wake_loss_pct"], "noise_homes_over": s.get("noise_homes_over"), "flicker_homes_over": s.get("flicker_homes_over"),
             "links_km": (c["link_m"] if c.get("link_m") else cost.tree_length(x, y)) / 1000.0,
             "cost_per_mwh": c.get("cost_of_energy_per_mwh"), "currency": c.get("currency"), "screened": bool(s)}
        if parcels:
            d["land"] = land(k["positions"], parcels)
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
            ["Cables and roads between turbines, km (straight tree)"] + [fmt(d["links_km"], 2) for d in data]]
    if any(d["cost_per_mwh"] for d in data):
        rows.append(["Cost of energy, per MWh (first figure)"] + ["no costs entered" if not d["cost_per_mwh"] else f"{d['cost_per_mwh']:.1f} {d['currency']}" for d in data])
    if parcels:
        rows += [["Parcels with a turbine"] + [d["land"]["parcels_used"] for d in data],
                 ["Turbines on land with rights secured"] + [d["land"]["secured"] for d in data],
                 ["Turbines on land in talks"] + [d["land"]["in talks"] for d in data],
                 ["Turbines on land with no rights recorded"] + [d["land"]["no rights recorded"] for d in data],
                 ["Turbines outside every parcel"] + [d["land"]["outside"] for d in data]]
    common.write_csv(out / "scenarios.csv", ["figure"] + names, rows)
    tables = [{"title": "The kept layouts side by side", "head": ["Figure"] + names, "rows": rows}]
    cautions = []
    if parcels:
        tables.append({"title": "The parcels", "head": ["Parcel", "Rights as written", "Counted as"], "rows": [[q["name"], q["rights_said"] or "nothing written", q["rights"]] for q in parcels],
                       "note": "The rights are read from the parcel file's own field (rights, status or tenure). It is the developer's record, not a title search."})
        worst = max(data, key=lambda d: d["land"]["no rights recorded"] + d["land"]["outside"])
        open_n = worst["land"]["no rights recorded"] + worst["land"]["outside"]
        if open_n:
            cautions.append(f"'{worst['name']}' has {open_n} turbine{'s' if open_n != 1 else ''} on land with no rights recorded or outside every parcel.")
    if not all(d["screened"] for d in data):
        cautions.append("Not every layout was kept with its noise and flicker screening: run Noise and shadow flicker before keeping a layout, to compare the homes affected.")
    try:
        for i in range(1, len(names)):
            cautions += [w for w in layouts.compare(p, names[0], names[i])["warnings"] if w not in cautions and "screening" not in w]
    except layouts.LayoutError:
        pass
    return {
        "headline": f"{len(names)} kept layout{'s' if len(names) != 1 else ''}: '{best['name']}' gives the most energy ({best['net_gwh']:.1f} GWh a year)"
                    + (f"; {best['land']['secured']} of its {best['turbines']} turbines stand on land with rights secured." if parcels else "."),
        "tiles": [{"k": d["name"], "v": f"{d['net_gwh']:.1f} GWh", "s": f"{d['turbines']} turbines, wake loss {d['wake_loss_pct']:.1f} %"} for d in data[:6]],
        "tables": tables, "cautions": cautions,
        "notes": ["Energy alone does not choose a layout: read the homes affected, the lengths and the land beside it."],
        "files": [{"file": "scenarios.csv", "what": "The table, for a spreadsheet"}],
        "data": {"scenarios": data, "parcels": [{k: q[k] for k in ("name", "rights_said", "rights")} for q in parcels] if parcels else None},
        "models_used": [],
    }


register(Tool(
    "scenarios", "Layouts and land side by side", "Explore",
    "Every kept layout of a project in one table: energy, wakes, homes affected, lengths, cost, and the parcels its turbines stand on with their land rights.",
    [PROJECT, Param("parcels", "Land parcels", "file",
                    help="Optional. Closed areas (KML, KMZ, GeoJSON, zipped shapefile), each with a name and a field 'rights' (for example: lease signed, negotiating, none).")],
    run, gives="One table across the kept layouts, the parcels with their rights, and what is still open.", label="Experimental", example=_example))
