"""Where to put a mast: candidate positions compared by how well each would speak for the turbines, and a field list."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..energy import budget
from ..modules import MAST_CHECKLIST as CHECKLIST
from . import Param, Tool, ToolError, common, register


def _example(folder: Path) -> dict:
    """Six turbines along a ridge and two candidate mast positions: one on the ridge among them, one down on the plain."""
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0 = -5.0, 35.0
    t = folder / "turbines.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{lat0 + 0.005 * (i - 2.5):.6f},{lon0:.6f}\n" for i in range(6)), encoding="utf-8")
    c = folder / "candidates.csv"
    c.write_text(f"name,latitude,longitude\nOn the ridge,{lat0:.6f},{lon0 + 0.002:.6f}\nBy the road,{lat0 - 0.02:.6f},{lon0 + 0.03:.6f}\n", encoding="utf-8")
    return {"turbines": str(t), "candidates": str(c), "terrain": "flat", "mast_height_m": 100.0, "hub_m": 120.0}


def score(cands: list, turbines: list, grid, mast_height_m: float, hub_m: float, terrain_known: bool) -> list:
    """For each candidate: the uncertainty of carrying its wind to the turbines, by the rule the energy step uses."""
    tx, ty = np.array([t["x"] for t in turbines]), np.array([t["y"] for t in turbines])
    tz = np.array([float(grid.sample(t["x"], t["y"])) for t in turbines])
    vertical = budget.vertical_pct(hub_m, mast_height_m, True)
    rows = []
    for c in cands:
        if not grid.inside(c["x"], c["y"]):
            raise ToolError(f"The candidate {c['name']} lies outside the area of the turbines and its surroundings.")
        z = float(grid.sample(c["x"], c["y"]))
        dist = np.hypot(tx - c["x"], ty - c["y"]) / 1000.0
        steep_c = float(grid.steep_share_round(c["x"], c["y"], budget.STEEP_RADIUS_M, budget.STEEP_LIMIT_PCT)[0]) if terrain_known else float("nan")
        each = []
        for j in range(len(turbines)):
            steep_t = float(grid.steep_share_round(tx[j], ty[j], budget.STEEP_RADIUS_M, budget.STEEP_LIMIT_PCT)[0]) if terrain_known else float("nan")
            cx = budget.is_complex(None if np.isnan(steep_c) else steep_c, None if np.isnan(steep_t) else steep_t)
            each.append(budget.horizontal_pct(float(dist[j]), float(tz[j] - z), 1.0, cx))     # no flow model yet: no speed-up part
        horizontal = float(np.mean(each))
        rows.append({"name": c["name"], "lat": c["lat"], "lon": c["lon"], "ground_m": round(z, 1),
                     "below_turbines_m": round(float(tz.mean() - z), 1), "mean_km": round(float(dist.mean()), 2),
                     "far_km": round(float(dist.max()), 2), "within_2km": int((dist <= 2.0).sum()),
                     "slope_pct": round(float(grid.slope_at(c["x"], c["y"])), 1) if terrain_known else None,
                     "steep_share_pct": None if np.isnan(steep_c) else round(steep_c, 1),
                     "horizontal_pct": round(horizontal, 2), "worst_turbine_pct": round(float(max(each)), 2), "vertical_pct": round(vertical, 2),
                     "combined_pct": round(float(np.hypot(horizontal, vertical)), 2), "each": each})
    return sorted(rows, key=lambda r: r["combined_pct"])


def beside(rows: list, have: list) -> dict:
    """What each candidate adds to the masts that stand already. Every turbine is spoken for by the mast that carries its wind to
    it and to hub height best, by the same rule. Returns the uncertainty with today's masts, and gives each candidate its own."""
    def together(ms: list) -> tuple:
        h = np.array([m["each"] for m in ms])
        v = np.array([m["vertical_pct"] for m in ms])
        who = np.argmin(np.hypot(h, v[:, None]), axis=0)
        return round(float(np.hypot(h[who, np.arange(h.shape[1])].mean(), v[who].mean())), 2), who
    today, _ = together(have)
    for r in rows:
        r["with_masts_pct"], who = together([*have, r])
        r["speaks_for"] = int((who == len(have)).sum())
    return {"today_pct": today}


def _assumption_table() -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    rows = [rule_row("Uncertainty next to the mast", budget.H_BASE_PCT, "% of wind speed", "A developer's working rule for a screening flow model.",
                     "Replaced as wind maps are tested against withheld masts."),
            rule_row("Added for each km to the turbine", budget.H_PER_KM_PCT, "% of wind speed", "A developer's working rule.",
                     "Replaced as wind maps are tested against withheld masts."),
            rule_row("Added for each 50 m of height difference", budget.H_PER_50M_PCT, "% of wind speed", "A developer's working rule.",
                     "Replaced as wind maps are tested against withheld masts."),
            rule_row("Steep terrain: share of ground steeper than "
                     f"{budget.STEEP_LIMIT_PCT:g} % within {budget.STEEP_RADIUS_M / 1000:g} km above which the figure is tripled",
                     budget.COMPLEX_SHARE_PCT, "%", "A developer's working rule for where a linear flow model leaves its range.",
                     "Replaced as wind maps are tested in complex terrain."),
            rule_row("Uncertainty to hub height", budget.V_BASE_PCT, "% of wind speed",
                     f"Plus {budget.V_PER_10M_PCT:g} % for each 10 m the hub stands above the mast top. A developer's working rule.",
                     "Replaced as vertical extrapolation is tested on public masts.")]
    return rows_table(rows)


def run(a: dict, out: Path, log) -> dict:
    turbines = common.latlon_points(a["turbines"], "T", "turbine positions (or points spread over the area the turbines will stand in)")
    cands = common.latlon_points(a["candidates"], "M", "candidate mast positions")
    masts = common.latlon_points(a["masts"], "A", "masts you have") if a.get("masts") else []
    lat0, lon0 = common.centre_of(turbines + cands + masts)
    half = common.span_km(turbines, cands + masts, lat0, lon0) + budget.STEEP_RADIUS_M / 1000.0 + 0.5
    if half > 45:
        raise ToolError("The candidates and the turbines are more than 80 km apart: are both files in the same place?")
    if a["terrain"] == "project":
        from .infrastructure import own_terrain  # noqa: PLC0415
        grid = own_terrain(a.get("project"), turbines + cands + masts, "A turbine or a candidate for the mast")
    else:
        grid = common.grid_for(lat0, lon0, half, 50.0 if half <= 12 else 90.0, a["terrain"], log=log)
    known = a["terrain"] != "flat"
    rows = score(common.locate(cands, grid), common.locate(turbines, grid), grid, float(a["mast_height_m"]), float(a["hub_m"]), known)
    now = None
    if masts:
        now = beside(rows, score(common.locate(masts, grid), common.locate(turbines, grid), grid, float(a.get("masts_height_m") or a["mast_height_m"]), float(a["hub_m"]), known))
        rows.sort(key=lambda r: (r["with_masts_pct"], r["combined_pct"]))
    for r in rows:
        r.pop("each")
    best = rows[0]
    common.write_csv(out / "candidates.csv", list(rows[0]), [list(r.values()) for r in rows])
    (out / "field_checklist.txt").write_text("Field checklist for a met mast\n\n" + "".join(f"[ ] {c}\n" for c in CHECKLIST)
                                             + "\nA working list of a developer's own. It replaces no standard and no authority's requirement.\n", encoding="utf-8")
    gap = float(a["hub_m"]) - float(a["mast_height_m"])
    cautions = []
    if not known:
        cautions.append("No terrain heights were used: height differences and steep ground are not in the comparison.")
    if gap > 0:
        cautions.append(f"The hub stands {gap:g} m above the mast top: every 10 m adds {budget.V_PER_10M_PCT:g} % of wind speed to the uncertainty. "
                        "A taller mast, or a lidar beside it, closes the gap.")
    by = "with_masts_pct" if now else "combined_pct"
    if now and now["today_pct"] - best["with_masts_pct"] < 0.5:
        cautions.append(f"No candidate adds much: with the masts you have the figure is {now['today_pct']:.1f} %, with the best candidate beside them {best['with_masts_pct']:.1f} %. A taller mast, or a longer record, may serve you better.")
    if len(rows) > 1 and rows[1][by] - best[by] < 0.5:
        cautions.append("The best two candidates are within half a per cent of each other: let access, land and security decide.")
    if best["far_km"] > 5 and not now:
        cautions.append(f"The farthest turbine is {best['far_km']:.1f} km from the best candidate: one mast will not speak for the whole site. Consider a second position.")
    head = f"{best['name']} adds most to the masts you have: {best['with_masts_pct']:.1f} % of wind speed with it, {now['today_pct']:.1f} % today." if now else (
        f"{best['name']} speaks best for the turbines: {best['combined_pct']:.1f} % of wind speed to carry its wind to them and to hub height"
        + (f", against {rows[-1]['combined_pct']:.1f} % for {rows[-1]['name']}." if len(rows) > 1 else "."))
    more = [{"title": "Beside the masts you have, best first", "head": ["Candidate", "With it, %", "Less than today, points", "Turbines it speaks for better"],
             "rows": [[r["name"], r["with_masts_pct"], round(now["today_pct"] - r["with_masts_pct"], 2), f"{r['speaks_for']} of {len(turbines)}"] for r in rows],
             "note": f"Today {now['today_pct']:g} % with {len(masts)} mast{'' if len(masts) == 1 else 's'}. Every turbine is spoken for by the mast that carries its wind to it best, by the same working rule."}] if now else []
    return {
        "headline": head,
        "tiles": [{"k": "Best candidate", "v": best["name"], "s": f"{best['mean_km']:.1f} km from the turbines on average"},
                  {"k": "To the turbines", "v": f"{best['horizontal_pct']:.1f} %", "s": "of wind speed, 1 sigma; worst turbine " + f"{best['worst_turbine_pct']:.1f} %"},
                  {"k": "To hub height", "v": f"{best['vertical_pct']:.1f} %", "s": f"mast {float(a['mast_height_m']):g} m, hub {float(a['hub_m']):g} m"},
                  {"k": "Turbines within 2 km", "v": f"{best['within_2km']} of {len(turbines)}", "s": ""}],
        "tables": more + [{"title": "Candidates, best first" if not now else "Each candidate by itself", "head": ["Candidate", "Ground, m", "Below the turbines, m", "Mean distance, km", "Farthest, km", "Within 2 km",
                                                              "To the turbines, %", "To hub height, %", "Together, %"],
                    "rows": [[r["name"], r["ground_m"], r["below_turbines_m"], r["mean_km"], r["far_km"], r["within_2km"], r["horizontal_pct"], r["vertical_pct"], r["combined_pct"]] for r in rows],
                    "note": "Per cent of wind speed, 1 sigma, by the rule the energy step applies: "
                            f"{budget.H_BASE_PCT:g} % next to the mast, {budget.H_PER_KM_PCT:g} % for each km, {budget.H_PER_50M_PCT:g} % for each 50 m of ground height, "
                            f"three times that in steep terrain. A developer's working rule, not a standard's."},
                   _assumption_table()],
        "findings": [f"[ ] {c}" for c in CHECKLIST], "cautions": cautions,
        "notes": ["The comparison is about representativeness only. Land, access, permits and security decide as much: see the field checklist."],
        "files": [{"file": "candidates.csv", "what": "Every candidate with its figures"}, {"file": "field_checklist.txt", "what": "The field checklist, to print"}],
        "data": {"candidates": rows, "best": best["name"], **({"today": now, "masts": [m["name"] for m in masts]} if now else {})}, "models_used": [],
    }


register(Tool(
    "mast_position", "Where to put the mast", "Measure",
    "Candidate mast positions compared by how well each would speak for the turbines, and a field checklist for the installation.",
    [Param("turbines", "Turbine positions, or points over the area", "file", required=True, help=f"One point each: {common.POINT_FILES}."),
     Param("candidates", "Candidate mast positions", "file", required=True, help=f"One point each: {common.POINT_FILES}."),
     Param("masts", "Masts you have already", "file", help=f"One point each. The candidates are then ranked by what each adds to them. {common.POINT_FILES}."),
     Param("masts_height_m", "Height of the top anemometer on them", "number", unit="m", low=10, high=200, advanced=True, help="Leave empty if it is that of the new mast."),
     Param("mast_height_m", "Height of the top anemometer", "number", default=100.0, unit="m", low=10, high=200),
     Param("hub_m", "Hub height planned", "number", default=120.0, unit="m", low=40, high=250),
     Param("terrain", "Terrain heights", "choice", default="srtm", choices=("srtm", "project", "flat"), words=common.heights("srtm", "project", "flat"),
           help=f"{common.HEIGHTS_KEPT} The other two work offline. The project's own terrain is the one its energy rests on."),
     Param("project", "Project folder", "folder", advanced=True, help="Only for the terrain of a project.")],
    run, gives="Each candidate's distance, height difference and the uncertainty of carrying its wind to the turbines, and a checklist to print.",
    label="Experimental", example=_example))
