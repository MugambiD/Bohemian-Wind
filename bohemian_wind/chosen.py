"""One turbine of the layout, with all that the project knows of the place where it stands: for the panel that opens when it is chosen on the map.

The energy, the wind and the wakes are in the layout's own table. This adds what other records hold, each with where it comes from and whether that
is up to date: the nearest home with its noise and shadow flicker, the parcel and its agreement, the rules that the place breaks, and the road and
the cable that a run has laid to it. Nothing is worked out anew but distances, and what nobody has recorded is said to be not known.

[COMPLIANCE] The parcels, agreements and restrictions are the developer's own record. This is no title search and no legal advice.
"""
from __future__ import annotations

import math

from . import land, landstates


def _metres(lat, lon, lat1, lon1) -> float:
    from .terrain import metres_per_degree  # noqa: PLC0415
    mx, my = metres_per_degree((lat + lat1) / 2.0)
    return math.hypot((lon1 - lon) * mx, (lat1 - lat) * my)


def _homes(project, lay: dict) -> list:
    """The homes that the siting rules and the noise work with, as the map draws them."""
    from . import landnow, mapdata  # noqa: PLC0415
    from .terrain import Grid  # noqa: PLC0415
    f, far = project.folder / "terrain" / "grid.npz", []
    plan = Grid.load(f) if f.is_file() else landnow.plain(project)
    if plan is None:
        return []
    rows, _ = project.receptors(plan, far, lay["positions"])
    return [r for r in rows + far if r.get("lat") is not None][:mapdata.MOST_POINTS * 10]


def _home(project, lay: dict, q: dict) -> dict:
    from .project import ProjectError  # noqa: PLC0415
    try:
        homes = _homes(project, lay)
    except (ProjectError, OSError, ValueError) as e:
        return {"why": f"The homes could not be read: {e}"}
    if not homes:
        return {"why": "The project holds no homes, so none is known near it."}
    near = min(homes, key=lambda r: _metres(q["lat"], q["lon"], r["lat"], r["lon"]))
    name = str(near.get("name") or "")
    out = {"name": name, "called": str(near.get("called") or near.get("what") or ""), "distance_m": round(_metres(q["lat"], q["lon"], near["lat"], near["lon"]), 1)}
    env = project.result("environment")
    if not env:
        return {**out, "screened": "not run"}
    n = next((r for r in env["noise"]["receptors"] if r["name"] == name), None)
    f = next((r for r in env["flicker"]["receptors"] if r["name"] == name), None)
    out["screened"] = "out of date" if project.stale_reason("environment") else "up to date"
    if n:
        out["noise"] = {"level_dba": n["level_dba"], "with_allowance_dba": n["level_plus_uncertainty_dba"], "limit_dba": env["noise"]["limit_dba"], "over": n["over_limit"], "over_with_allowance": n["over_limit_with_uncertainty"]}
    if f:
        out["flicker"] = {"hours_per_year": f["hours_per_year"], "minutes_per_day": f["max_minutes_per_day"], "over": f["over_limit"]}
    return out


def _land(project, lay: dict, q: dict) -> dict:
    """The parcel, the agreement and every rule that the place does not keep, not only the first that counts for its state."""
    rec = landstates.of(project, lay)
    if not rec or rec.get("why"):
        return {"why": (rec or {}).get("why", "")}
    row = next((r for r in rec["turbines"] if r["id"] == str(q["id"])), None)
    if row is None:
        return {"why": ""}
    out = {"state": row["state"], "parcel": row["parcel"], "agreement": row["agreement"], "parcels": rec["parcels"], "why": row["why"] or ("The reason is kept confidential." if row["withheld"] else "")}
    t = lay.get("turbine") or {}
    with landstates._ONE:                                          # noqa: SLF001
        said, _ = landstates.ground(project)._reasons([{"id": 0, "lat": float(q["lat"]), "lon": float(q["lon"])}], float(t["hub_m"]), float(t["rotor_m"]))      # noqa: SLF001
    told = lambda s: list(dict.fromkeys(x for x, dark in said[0].get(s, []) if not dark))      # noqa: E731
    out["rules"] = told(land.RESTRICTED)
    out["checks"] = [x for x in told(land.CHECK)]
    return out


def _run(project, made: tuple, tool: str) -> dict:
    """When the run of a map file was made, and what has changed since."""
    from . import standing  # noqa: PLC0415
    got = standing.now(project).run_of("design_chain" if (made[2].get("tool") == "design_chain") else tool)
    why = list(got[2]) if got and str(got[1].get("at")) == str(made[1]) else standing.now(project).why(made[2])
    return {"at": made[1], "out_of_date": bool(why), "because": " ".join(why)}


def _road(project, q: dict, files: dict) -> dict:
    from . import mapdata  # noqa: PLC0415
    if "roads" not in files:
        return {"why": "No roads have been laid out yet."}
    feats = [f["properties"] for f in mapdata._geojson(files["roads"][0])]                                        # noqa: SLF001
    mine = [p for p in feats if str(p.get("to") or "") == str(q["id"])]
    run = _run(project, files["roads"], "access_roads")
    if not mine:
        return {**run, "why": "No road of the run ends here: it stands on the way to another turbine, or none reaches it." if feats else "The run laid out no road."}
    return {**run, "length_m": sum(float(p.get("length_m") or 0) for p in mine), "from": str(mine[0].get("from") or ""), "steepest_pct": mine[0].get("steepest_pct")}


def _cable(project, q: dict, files: dict) -> dict:
    from . import mapdata  # noqa: PLC0415
    if "collector" not in files:
        return {"why": "No cables have been laid out yet."}
    run, tid = _run(project, files["collector"], "collector_network"), str(q["id"])
    feats, _ = mapdata.cables_of(files["collector"][0])
    mine = next((p for p in (f["properties"] for f in feats) if str(p.get("name") or "").startswith(f"{tid} to ")), None)
    if not mine:
        return {**run, "why": "The run has no cable from this turbine."}
    return {**run, "to": str(mine["name"]).split(" to ", 1)[1], "length_m": float(mine.get("length_m") or 0), "cable": str(mine.get("cable") or ""), "side_by_side": int(mine.get("side_by_side") or 1), "layout": str(mine.get("layout") or "")}


def turbine(project, tid: str) -> dict:
    """{"id", "home", "land", "road", "cable"} of one turbine of the project's layout; None for a turbine that is not in it."""
    from . import mapdata  # noqa: PLC0415
    lay = project.result("layout")
    q = next((x for x in (lay or {}).get("positions") or [] if str(x["id"]) == str(tid)), None)
    if q is None:
        return {"id": str(tid), "unknown": True}
    files = mapdata.works_files(project)
    return {"id": str(tid), "slope_pct": q.get("slope_pct"), "tip_height_m": q.get("tip_height_m"), "home": _home(project, lay, q), "land": _land(project, lay, q), "road": _road(project, q, files), "cable": _cable(project, q, files)}
