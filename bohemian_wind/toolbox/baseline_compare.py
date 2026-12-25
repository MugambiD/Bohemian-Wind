"""Two baselines of one site: the one from the desk against the one checked in the field, or any two revisions. Which features came, went
or changed, and what each does to the land and the capacity."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .. import terrain
from ..environment import baseline as bl
from ..environment.constraints import Feature, polygon_mask
from . import Param, Tool, ToolError, common, register

MOVED_M = 5.0


def _area(b, grid) -> np.ndarray:
    inside = np.zeros(grid.shape, bool)
    for poly in b.project_area:
        inside |= polygon_mask(grid, Feature("polygon", [list(r) for r in poly]))
    return inside


def _centre(it) -> tuple:
    pts = it.coords[0] if it.kind == "polygon" else it.coords
    return float(np.mean([p[0] for p in pts])), float(np.mean([p[1] for p in pts]))


def _shape(it) -> tuple:
    """The outline as it lies on the ground: an area is the same area whichever corner it starts at and whichever way round it runs."""
    pts = it.coords[0] if it.kind == "polygon" else it.coords
    r = [(round(p[0], 6), round(p[1], 6)) for p in pts]
    if it.kind == "polygon" and len(r) > 3 and r[0] == r[-1]:
        q = r[:-1]
        k = q.index(min(q))
        q = q[k:] + q[:k]
        r = min(q, [q[0], *q[:0:-1]])
    return it.kind, len(pts), tuple(v for p in r for v in p)


def what_changed(a, b, tip_m: float, rotor_m: float, overrides: dict | None = None) -> list:
    """How one feature differs between two baselines, in the words of the list of categories. [] when it is the same."""
    what = []
    if a.category != b.category:
        what.append(f"{bl.low(bl.BY_KEY[a.category].label)} to {bl.low(bl.BY_KEY[b.category].label)}")
    ba, bb = bl.buffer_of(a, overrides, tip_m, rotor_m)[0], bl.buffer_of(b, overrides, tip_m, rotor_m)[0]
    if abs(ba - bb) > 0.05:
        what.append(f"buffer {ba:g} m to {bb:g} m")
    if a.nobuild != b.nobuild:
        what.append("now no-build" if b.nobuild else "no longer no-build")
    if _shape(a) != _shape(b):
        (la, lo), (lb, lob) = _centre(a), _centre(b)
        m_lon, m_lat = terrain.metres_per_degree((la + lb) / 2.0)
        d = float(np.hypot((lb - la) * m_lat, (lob - lo) * m_lon))
        what.append(f"moved {d:.0f} m" if d > MOVED_M else "outline redrawn")
    return what


def compare(b1, b2, tip_m: float = 200.0, rotor_m: float = 160.0, density_mw_km2: float = 5.0, res: float = 25.0,
            overrides: dict | None = None) -> dict:
    """What changed between two baselines of one site, and the land each change takes or gives inside the project area."""
    lat0, lon0 = b2.origin if any(b2.origin) else b1.origin
    pts = [p for b in (b1, b2) for poly in b.project_area for r in poly for p in r]
    if not pts:
        raise ToolError("A baseline without a project area cannot be compared: the land is counted inside it.")
    m_lon, m_lat = terrain.metres_per_degree(lat0)
    half = max(max(abs(p[0] - lat0) for p in pts) * m_lat, max(abs(p[1] - lon0) for p in pts) * m_lon) / 1000.0 + 1.0
    if (2000.0 * half / res) ** 2 > 2.5e6:
        res = float(np.ceil(2000.0 * half / 1500.0 / 5.0) * 5.0)
    grid = terrain.from_function(lambda x, y: np.zeros_like(x, dtype=float), lat0, lon0, half_km=half, res=res, source="flat")
    cell = grid.res ** 2 / 1e6
    out = {}
    masks = {}
    for tag, b in (("1", b1), ("2", b2)):
        inside = _area(b, grid)
        each = {}                                # each feature in its own window of the grid: thousands of buildings fit in memory
        for it in b.items:
            if it.id:
                got = bl.window_mask(it, grid, bl.buffer_of(it, overrides, tip_m, rotor_m)[0])
                each[it.id] = None if got is None else (got[0], got[1], got[2] & inside[got[0], got[1]])
        cover = np.zeros(grid.shape, np.int32)
        for w in each.values():
            if w is not None:
                cover[w[0], w[1]] += w[2]
        masks[tag] = (inside, each, cover)
        out[f"area_{tag}_km2"] = float(inside.sum() * cell)
        out[f"left_{tag}_km2"] = float((inside & (cover == 0)).sum() * cell)
    i1 = {it.id: it for it in b1.items if it.id}
    i2 = {it.id: it for it in b2.items if it.id}
    rows = []

    def alone(tag, fid):                         # land this feature rules out that nothing else in its baseline does
        _, each, cover = masks[tag]
        w = each[fid]
        return 0.0 if w is None else float((w[2] & (cover[w[0], w[1]] == 1)).sum() * cell)

    def taken(tag, fid):
        w = masks[tag][1][fid]
        return 0.0 if w is None else float(w[2].sum() * cell)

    for fid in sorted(set(i1) | set(i2)):
        a, b = i1.get(fid), i2.get(fid)
        if a and b:
            what = what_changed(a, b, tip_m, rotor_m, overrides)
            if not what:
                continue
            took1, took2 = taken("1", fid), taken("2", fid)
            rows.append({"id": fid, "category": b.category, "change": "changed: " + ", ".join(what), "ruled_out_1_km2": round(took1, 4),
                         "ruled_out_2_km2": round(took2, 4), "land_effect_km2": round(alone("1", fid) - alone("2", fid), 4)})
        elif b:
            rows.append({"id": fid, "category": b.category, "change": "added", "ruled_out_1_km2": 0.0,
                         "ruled_out_2_km2": round(taken("2", fid), 4), "land_effect_km2": round(-alone("2", fid), 4)})
        else:
            rows.append({"id": fid, "category": a.category, "change": "removed", "ruled_out_1_km2": round(taken("1", fid), 4),
                         "ruled_out_2_km2": 0.0, "land_effect_km2": round(alone("1", fid), 4)})
    for r in rows:
        r["capacity_effect_mw"] = round(r["land_effect_km2"] * density_mw_km2, 1)
    rows.sort(key=lambda r: r["land_effect_km2"])
    out.update(rows=rows, change_km2=out["left_2_km2"] - out["left_1_km2"], density_mw_km2=density_mw_km2,
               capacity_change_mw=(out["left_2_km2"] - out["left_1_km2"]) * density_mw_km2,
               area_changed=abs(out["area_2_km2"] - out["area_1_km2"]) > 2 * cell, res_m=grid.res,
               unchanged=len(set(i1) & set(i2)) - sum(1 for r in rows if r["change"].startswith("changed")))
    return out


def run(a: dict, out: Path, log) -> dict:
    try:
        b1, b2 = bl.read(a["first"], check_name=False), bl.read(a["second"], check_name=False)
    except bl.BaselineError as e:
        raise ToolError(str(e)) from e
    for b in (b1, b2):
        if not b.ok:
            raise ToolError(f"{b.path.name} has errors and cannot be compared: {bl.first_errors(b)}")
    over, mixed = None, b1.format != b2.format
    if mixed:                                    # nine categories have a starting distance in the earlier format only: the same one is held on both sides, so that no land comes or goes by the format
        over = bl.Distances({}, {k: bl.buffer_rule_m(bl.BY_KEY[k].buffer, 0.0, 0.0) for k in bl.ASK_FIRST})
    r = compare(b1, b2, float(a["tip_m"]), float(a["rotor_m"]), float(a["density_mw_km2"]), overrides=over)
    rows = r["rows"]
    common.write_csv(out / "baseline_changes.csv", ["id", "category", "change", "ruled_out_first_km2", "ruled_out_second_km2", "land_effect_km2", "capacity_effect_mw"],
                     [[x["id"], x["category"], x["change"], x["ruled_out_1_km2"], x["ruled_out_2_km2"], x["land_effect_km2"], x["capacity_effect_mw"]] for x in rows])
    n = {k: sum(1 for x in rows if x["change"].startswith(k)) for k in ("added", "removed", "changed")}
    history = []
    for b in (b1, b2):
        nm = b.name or bl.parse_name(b.path.name) or {}
        history.append([b.path.name, nm.get("date", ""), f"{bl.STAGE.get(nm.get('n'), 'Baseline')}, Rev {nm.get('rev', '?')}" if nm else "name not in the standard form",
                        round(r["area_1_km2" if b is b1 else "area_2_km2"], 2), round(r["left_1_km2" if b is b1 else "left_2_km2"], 2)])
    cautions = []
    unknown = 0 if mixed else sum(1 for it in b2.items if bl.buffer_of(it, None, float(a["tip_m"]), float(a["rotor_m"]))[1] == "not known")
    if mixed:
        cautions.append("One file is of format 1, the other of format 2. The nine categories without a starting distance in format 2 are counted with the one of format 1 on both sides, as working values of the earlier format.")
    elif unknown:
        cautions.append(f"In the later file {unknown} distance{'s are' if unknown != 1 else ' is'} not known: {'they take' if unknown != 1 else 'it takes'} no land in these figures.")
    if r["area_changed"]:
        cautions.append(f"The project area itself changed, from {r['area_1_km2']:.2f} to {r['area_2_km2']:.2f} km²: part of the difference in land comes from that.")
    return {
        "headline": f"{n['added']} added, {n['removed']} removed, {n['changed']} changed. Land left for turbines goes from {r['left_1_km2']:.2f} to "
                    f"{r['left_2_km2']:.2f} km² ({r['change_km2']:+.2f} km², about {r['capacity_change_mw']:+.0f} MW at {r['density_mw_km2']:g} MW per km²).",
        "tiles": [{"k": "Land left, first", "v": f"{r['left_1_km2']:.2f} km²", "s": f"of {r['area_1_km2']:.2f} km²"},
                  {"k": "Land left, second", "v": f"{r['left_2_km2']:.2f} km²", "s": f"of {r['area_2_km2']:.2f} km²"},
                  {"k": "Change", "v": f"{r['change_km2']:+.2f} km²", "s": f"about {r['capacity_change_mw']:+.0f} MW: an assumption of {r['density_mw_km2']:g} MW per km²"},
                  {"k": "Features", "v": f"+{n['added']} / -{n['removed']} / {n['changed']} changed", "s": f"{r['unchanged']} unchanged"}],
        "tables": [{"title": "Boundary and baseline history", "head": ["File", "Date", "Revision", "Project area, km²", "Land left, km²"], "rows": history},
                   {"title": "Every change, largest loss of land first", "head": ["ID", "Category", "Change", "Ruled out before, km²", "Ruled out after, km²", "Land effect, km²", "Capacity effect, MW"],
                    "rows": [[x["id"], x["category"], x["change"], x["ruled_out_1_km2"], x["ruled_out_2_km2"], x["land_effect_km2"], x["capacity_effect_mw"]] for x in rows],
                    "note": "Land effect: land this feature alone takes (minus) or gives back (plus) inside the project area. Where two features cover the "
                            "same land, neither is charged with it, so the effects need not add up to the total."}],
        "cautions": cautions,
        "notes": [f"Buffers as the baseline rules give them for a tip height of {float(a['tip_m']):g} m and a rotor of {float(a['rotor_m']):g} m; terrain and wind are not in this comparison.",
                  f"Counted on {r['res_m']:g} m cells."],
        "files": [{"file": "baseline_changes.csv", "what": "Every change with its land and capacity effect"}],
        "data": r, "models_used": [],
    }


register(Tool(
    "baseline_compare", "Two baselines compared", "Explore",
    "The baseline of a site from the desk and the one checked in the field, or any two revisions, side by side: the features added, removed and changed, and the land and capacity each change takes or gives.",
    [Param("first", "The earlier baseline", "file", required=True, help="A site baseline file (zip of shapefiles, GeoPackage or KMZ)."),
     Param("second", "The later baseline", "file", required=True),
     Param("tip_m", "Tip height of the turbine", "number", default=200.0, unit="m", low=50, high=350),
     Param("rotor_m", "Rotor diameter", "number", default=160.0, unit="m", low=40, high=300),
     Param("density_mw_km2", "Capacity for each km² of land", "number", default=5.0, unit="MW/km²", low=0.5, high=20, advanced=True)],
    run, gives="Every change with the land and the capacity it costs or frees, and the boundary history.", label="Experimental"))
