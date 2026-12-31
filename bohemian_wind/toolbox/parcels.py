"""Land parcels and their owners: what the file says, what it does not, and which turbines stand on whose land."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .. import land, landstates, terrain
from . import Param, Tool, ToolError, common, register
from .review import open_project

# the inputs every tool that works with parcels shares
PARCELS = Param("parcels", "Land parcels", "file", required=True,
                help="Closed areas (GeoJSON, KML, KMZ, zipped shapefile, GeoPackage), with fields such as parcel_id, owner, status, rent_per_turbine, setback_m.")
TERMS = Param("terms", "Table of owners, agreements and rents", "file",
              help="Optional: a CSV with a column parcel_id (or owner) and any of owner, status, rent_fixed, rent_per_turbine, rent_per_mw, revenue_share_pct, "
                   "setback_m. What it says replaces the map file's.")
WORDS = Param("status_words", "Your own words for a status", "text", advanced=True,
              help="For example: imetiwa saini = signed; hapana = refused. The four are: " + ", ".join(land.STATUSES) + ".")
SETBACKS = [Param("setback_m", "Distance to land that does not take part", "number", unit="m", low=0, high=5000,
                  help="Leave empty for half a rotor diameter, so that no blade passes over it. A parcel's own setback_m comes first."),
            Param("between_m", "Distance to the edge between two owners who both take part", "number", default=0.0, unit="m", low=0, high=5000, advanced=True),
            Param("outside_m", "Distance to ground outside every parcel", "number", unit="m", low=0, high=5000, advanced=True,
                  help="Leave empty for the same distance as to land that does not take part.")]
RENT_ON = Param("fixed_rent_on", "The fixed rent of a parcel is due on", "choice", default="every parcel taking part",
                choices=("every parcel taking part", "parcels with a turbine"), advanced=True)


def load(a: dict) -> list:
    try:
        return land.read(a["parcels"], a.get("terms"), land.read_words(a.get("status_words")))
    except land.LandError as e:
        raise ToolError(str(e)) from e


def record_cautions(L: land.Land, to_latlon) -> list:
    """What is wrong or missing in the parcel file itself."""
    out = []
    ov, gaps = L.overlaps(), L.gaps()
    if ov:
        out.append(f"{len(ov)} pair{'s' if len(ov) != 1 else ''} of parcels claim the same ground: " + "; ".join(f"{a} and {b} ({h:g} ha)" for a, b, h in ov[:6])
                   + (" and others" if len(ov) > 6 else "") + ". Both owners must take part before a turbine may stand there. Settle the boundary with a surveyor.")
    if gaps:
        at = [to_latlon(x, y) for x, y, _ in gaps[:4]]
        out.append(f"{len(gaps)} piece{'s' if len(gaps) != 1 else ''} of ground between the parcels belong{'s' if len(gaps) == 1 else ''} to none of them: "
                   + "; ".join(f"{h:g} ha at {float(la):.5f}, {float(lo):.5f}" for (_, _, h), (la, lo) in zip(gaps, at)) + ". Find out whose it is.")
    bare = [p.id for p in L.parcels if not p.owner_given]
    if bare:
        out.append(f"{len(bare)} parcel{'s have' if len(bare) != 1 else ' has'} no owner in the file: {', '.join(bare[:8])}{' and others' if len(bare) > 8 else ''}. Each is taken as an owner of its own.")
    odd = sorted({p.status_said for p in L.parcels if p.status == land.UNKNOWN and not land.SAYS_UNKNOWN.search(p.status_said)})
    if odd:
        out.append("Counted as unknown, because the program does not take these words for an agreement: " + ", ".join(f"'{s}'" for s in odd[:8]) + ". Say what they mean under 'Your own words for a status'.")
    return out


def _example(folder: Path) -> dict:
    g = terrain.from_function(lambda x, y: np.zeros_like(x), -5.0, 35.0, half_km=1.0, res=500.0)
    return {"parcels": str(land.invented(folder / "parcels_invented.geojson", g.to_latlon))}


def run(a: dict, out: Path, log) -> dict:
    P = load(a)
    p = open_project(a["project"]) if a.get("project") else None
    lay = p.result("layout") if p else None
    pts = [q for x in P for part in x.parts for q in part[0]]
    if lay:
        g = terrain.Grid.load(p.folder / "terrain" / "grid.npz")
        to_xy, to_latlon = g.to_xy, g.to_latlon
    else:
        lat0, lon0 = common.centre_of([{"lat": q[0], "lon": q[1]} for q in pts])
        flat = terrain.from_function(lambda x, y: np.zeros_like(x), lat0, lon0, half_km=1.0, res=500.0)
        to_xy, to_latlon = flat.to_xy, flat.to_latlon
    try:
        L = land.Land(P, to_xy)
        take = land.taking_part(P, a["taking_part"], land.names(a.get("out")), land.names(a.get("added")))
    except land.LandError as e:
        raise ToolError(str(e)) from e
    turbines = lay["positions"] if lay else []
    host = L.hosts(*to_xy([q["lat"] for q in turbines], [q["lon"] for q in turbines])) if turbines else np.zeros(0, int)
    rated = float(lay["turbine"]["rated_kw"]) / 1000.0 if lay else 0.0
    rent = land.rent_of(P, take, host, rated, [q["p50_mwh"] for q in turbines], a.get("tariff_per_mwh"), a["fixed_rent_on"])
    cautions, build = record_cautions(L, to_latlon), None
    if lay:
        rotor = float(lay["turbine"]["rotor_m"])
        near = rotor / 2.0 if a.get("setback_m") is None else float(a["setback_m"])
        edge = near if a.get("outside_m") is None else float(a["outside_m"])
        x, y = to_xy([q["lat"] for q in turbines], [q["lon"] for q in turbines])
        why = L.field(x, y, near, float(a["between_m"]), edge).why(take)
        for code, text in land.WHY.items():
            hit = [q["id"] for q, w in zip(turbines, why) if w == code]
            if hit:
                cautions.append(f"{', '.join(hit[:12])}{' and others' if len(hit) > 12 else ''}: {text}.")
        try:
            mask = np.load(p.folder / "layout" / "buildable.npz")["mask"].astype(bool)
            wf = p.wind_field(float(lay["turbine"]["hub_m"])).grid
            r, c = np.nonzero(mask)
            F = L.field(wf.x[c], wf.y[r], near, float(a["between_m"]), edge)
            inside, km2 = F.d <= 0, wf.res ** 2 / 1e6
            build = {"each": (inside.sum(axis=1) * km2 * 100.0).tolist(), "left_km2": float(F.allowed(take).sum() * km2), "all_km2": float(mask.sum() * km2)}
        except (OSError, KeyError, ValueError):
            build = None
    if rent["share_missing"]:
        cautions.append("A share of the revenue is in the file, but no tariff was given: that part of the rent is not in the sum.")
    ha = np.array(L.area_m2) / 1e4
    by_status = {s: float(sum(h for h, q in zip(ha, P) if q.status == s)) for s in land.STATUSES}
    money = lambda v: f"{v:,.0f}"      # noqa: E731
    rows = [[q.id, q.owner, q.status, q.status_said or "nothing written", f"{h:,.1f}", "yes" if t else "no"]
            + ([f"{build['each'][i]:,.1f}"] if build else []) + ([int((host == i).sum())] if lay else []) + ([money(rent["by_parcel"][i])] if rent["given"] else [])
            for i, (q, h, t) in enumerate(zip(P, ha, take))]
    head = ["Parcel", "Owner", "Status", "As written", "Hectares", "Takes part"] + (["Buildable, ha"] if build else []) + (["Turbines today"] if lay else []) + (["Rent a year"] if rent["given"] else [])
    own = [[name, len(idx), ", ".join(dict.fromkeys(P[i].status for i in idx)), f"{ha[idx].sum():,.1f}"] + ([int(np.isin(host, idx).sum())] if lay else [])
           + ([money(sum(rent["by_parcel"][i] for i in idx))] if rent["given"] else []) for name, idx in L.owners.items()]
    common.write_csv(out / "parcels.csv", head, rows)
    common.write_csv(out / "terms_to_edit.csv", ["parcel_id", "owner", "status", *land.RENT.values(), "setback_m"],
                     [[q.id, q.owner if q.owner_given else "", q.status, *[q.rent.get(k, "") for k in land.RENT], "" if q.setback_m is None else q.setback_m] for q in P])
    (out / "parcels_as_read.geojson").write_text(json.dumps(land.geojson(L, take=take), indent=1), encoding="utf-8")
    under = landstates.outward(landstates.Ground(p, P, Path(str(a["parcels"])).name).under(lay)) if lay else None
    split = [n for n, idx in L.owners.items() if len(idx) > 1]
    signed = 100.0 * by_status[land.SIGNED] / max(ha.sum(), 1e-9)
    return {
        "headline": f"{len(P)} parcels of {len(L.owners)} owners, {ha.sum():,.0f} ha: {signed:.0f} % of the ground is signed"
                    + (f"; of the {len(turbines)} turbines {under['states'][land.SIGNED]['turbines']} stand on signed land." if lay else "."),
        "tiles": [{"k": s[0].upper() + s[1:], "v": f"{v:,.0f} ha", "s": f"{sum(1 for q in P if q.status == s)} of {len(P)} parcels"} for s, v in by_status.items()]
                 + ([{"k": "Buildable on land taking part", "v": f"{build['left_km2']:.2f} km²", "s": f"of {build['all_km2']:.2f} km² inside the siting rules"}] if build else []),
        "tables": ([{"title": "The ground under the turbines", "head": ["State", "Turbines", "Capacity, MW"], "rows": [[landstates.NAMES[s], v["turbines"], f"{v['mw']:.1f}"] for s, v in under["states"].items()],
                     "note": " ".join(["A turbine stands in one state, so the six add up to the layout.", landstates.OWN, *under["notes"]])}]
                   + ([landstates.listed(under, "What counts is the ground under the tower. Blades that reach over a neighbour's land are named above.")] if under["turbines"] else []) if lay else [])
                  + [{"title": "The parcels", "head": head, "rows": rows,
                    "note": "The status is counted from the words in the file. It is your own record, not a title search."},
                   {"title": "The owners", "head": ["Owner", "Parcels", "Status", "Hectares"] + (["Turbines today"] if lay else []) + (["Rent a year"] if rent["given"] else []), "rows": own}],
        "cautions": cautions,
        "notes": ([f"Owners with land in more than one parcel: {', '.join(split)}. An owner who leaves takes all of it."] if split else [])
                 + (["The rents are the ones in your file. " + ("The fixed rent is counted on " + a["fixed_rent_on"] + ".")] if rent["given"] else [])
                 + ["Edit terms_to_edit.csv and give it as the table of agreements: the map file itself never needs to change."],
        "files": [{"file": "parcels.csv", "what": "The parcels as counted"}, {"file": "terms_to_edit.csv", "what": "The same, to edit and give back as the table of agreements"},
                  {"file": "parcels_as_read.geojson", "what": "The parcels with their status, for a GIS program"}],
        "data": {"parcels": L.table(), "owners": {k: [P[i].id for i in v] for k, v in L.owners.items()}, "hectares": by_status, "overlaps": L.overlaps(),
                 "gaps": [{"lat": float(to_latlon(x, y)[0]), "lon": float(to_latlon(x, y)[1]), "hectares": h} for x, y, h in L.gaps()],
                 "taking_part": [q.id for q, t in zip(P, take) if t], "rent_a_year": rent["total"] if rent["given"] else None, "buildable": build,
                 "turbines": [{"id": q["id"], "parcel": P[h].id if h >= 0 else None} for q, h in zip(turbines, host)], "states": under["states"] if lay else None},
        "models_used": [],
    }


register(Tool(
    "parcels", "Land parcels and owners", "Explore",
    "Reads a parcel file with its owners and agreements, checks it for double claims and gaps, and says which turbines stand on whose land and what rent is due.",
    [PARCELS, TERMS, Param("project", "Project folder", "folder", help="Optional: adds the buildable ground and the turbines of its layout to each parcel."),
     Param("taking_part", "Who takes part", "choice", default="all but refused", choices=land.TAKING_PART),
     Param("out", "Owners or parcels taken out", "text", help="Names as in the file, with ';' between them."),
     Param("added", "Owners or parcels added", "text", help="Names as in the file, with ';' between them."),
     Param("tariff_per_mwh", "Tariff per MWh", "number", low=0, high=1e6, help="Only for a rent that is a share of the revenue."), WORDS, *SETBACKS, RENT_ON],
    run, gives="Every parcel and owner with status, area, turbines and rent, the faults of the file, and a table of agreements to edit.", label="Experimental", example=_example))
