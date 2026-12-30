"""Cut and fill of the access roads and of a crane pad at every turbine (civil/earthworks.py)."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..civil import earthworks as ew
from ..civil import profile
from . import Param, Tool, ToolError, civilkit, common, register

STEP_M = 10.0
PAD_CELL_M = 2.0


def assumptions(a: dict) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    soil, pad = ew.Soil(), ew.Pad()
    lab, crane = "A soil investigation.", "The crane and transport requirements of the turbine chosen."
    return rows_table([
        rule_row("Crane pad, length", pad.length_m, "m", "As in a published wind farm assessment (Ballycar, Ireland, 2024: about 68 m by 25 m).", crane, run_value=float(a["pad_length_m"])),
        rule_row("Crane pad, width", pad.width_m, "m", "The same.", crane, run_value=float(a["pad_width_m"])),
        rule_row("Level circle round the turbine", pad.platform_m, "m", "A little wider than a foundation of 28 m, the same source.", "The foundation design.", run_value=float(a["platform_m"])),
        rule_row("Topsoil stripped", soil.topsoil_m, "m", "Kept apart, never used as fill.", lab, run_value=float(a["topsoil_m"])),
        rule_row("Swell of the soil on a truck", 100 * soil.swell, "per cent", "Loam, in a published table for earthmoving.", lab, run_value=float(a["swell_pct"])),
        rule_row("Shrinkage in a compacted fill", 100 * soil.shrink, "per cent", "Loam, in a published table for earthmoving.", lab, run_value=float(a["shrink_pct"])),
        rule_row("Cut slope", soil.side_cut, "to 1", "45 degrees, the steepest named for soil in the same assessment. Rock stands steeper.", lab, run_value=float(a["side_cut"])),
        rule_row("Fill slope", soil.side_fill, "to 1", "Common practice, FAO Conservation Guide 13/5.", lab, run_value=float(a["side_fill"]))])


def soil_of(a: dict) -> ew.Soil:
    return ew.Soil(float(a["swell_pct"]) / 100, float(a["shrink_pct"]) / 100, float(a["topsoil_m"]), float(a["side_cut"]), float(a["side_fill"]))


def _stations(x, y) -> tuple:
    s = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(x), np.diff(y)))])
    n = max(2, int(np.ceil(s[-1] / STEP_M)) + 1)
    q = np.linspace(0, s[-1], n)
    return np.interp(q, s, x), np.interp(q, s, y), q


def read_roads(path, turbines: list, grid, pads: dict, pad: ew.Pad) -> list:
    """The roads of a file, cut off where they run onto a pad: [{"name", "x", "y", "s", "from", "end_pad", "start_pad"}],
    each after the road it leaves."""
    out = []
    for k, (name, c) in enumerate(civilkit.lines_of(path, "roads")):
        x, y = grid.to_xy([p[0] for p in c], [p[1] for p in c])
        if not bool(np.all(grid.inside(x, y))):
            raise ToolError(f"The road {name or k + 1} leaves the terrain: is it for the same site as the turbines?")
        x, y, _ = _stations(x, y)
        ends: dict = {}
        for t in turbines:
            on = pad.distance(x - t["x"], y - t["y"], pads[t["name"]]["turn"]) <= 0
            if on[-1] and not on.all():
                cut = len(on) - int(np.argmax(~on[::-1]))
                x, y, on = x[:cut + 1], y[:cut + 1], on[:cut + 1]
                ends["end"] = t["name"]
            if on[0] and not on.all():
                cut = int(np.argmax(~on))
                x, y = x[max(0, cut - 1):], y[max(0, cut - 1):]
                ends["start"] = t["name"]
        x, y, s = _stations(x, y)
        out.append({"name": name or f"Road {k + 1}", "x": x, "y": y, "s": s, "end_pad": ends.get("end"), "start_pad": ends.get("start"), "from": None})
    for i, r in enumerate(out):
        for j, q in enumerate(out):
            if i != j and r["start_pad"] is None:
                d = np.hypot(q["x"] - r["x"][0], q["y"] - r["y"][0])
                if d.min() <= 1.5 * STEP_M and not (q["from"] and q["from"][0] == i):
                    r["from"] = (j, int(np.argmin(d)))
                    break
    order, seen = [], set()
    while len(order) < len(out):
        nxt = [i for i, r in enumerate(out) if i not in seen and (r["from"] is None or r["from"][0] in seen)] or [i for i in range(len(out)) if i not in seen][:1]
        order += nxt
        seen |= set(nxt)
    return [{**out[i], "id": i} for i in order]


def road_works(roads: list, grid, pads: dict, soil: ew.Soil, grade: float, width: float, vertical: float, values=None, weights: dict | None = None) -> list:
    """Level line and volumes of every road. weights: what cut cost against fill in an earlier run; without them it is found."""
    levels, out = {}, []
    for r in roads:
        z = np.asarray(grid.sample(r["x"], r["y"], values), dtype=float)
        t = ew.cross_slope(grid, r["x"], r["y"], values)
        start = pads[r["start_pad"]]["level"] if r["start_pad"] else levels[r["from"][0]][r["from"][1]] if r["from"] and r["from"][0] in levels else None
        end = pads[r["end_pad"]]["level"] if r["end_pad"] else None
        kw = dict(vertical_radius_m=vertical, start=start, end=end)
        if weights is None:
            h, w = ew.balanced_line(r["s"], z, t, grade, width, soil, **kw)
        else:
            w = weights[r["id"]]
            h = profile.grade_line(r["s"], z - soil.topsoil_m, grade, width=width, side_cut=soil.side_cut, side_fill=soil.side_fill, cut_weight=w, **kw)
        levels[r["id"]] = h
        v = ew.along(r["s"], z, h, t, width, soil)
        out.append({"road": r, "level": h, "ground": z, "cross": t, "weight": w, **v})
    return out


def compute(a: dict, turbines: list, grid, log) -> dict:
    """Pads, roads and the band the terrain's error gives: shared with the tool for quantities."""
    soil = soil_of(a)
    pad = ew.Pad(float(a["pad_length_m"]), float(a["pad_width_m"]), float(a["platform_m"]))
    turns = None if a.get("pad_direction_deg") is None else [np.radians(90.0 - float(a["pad_direction_deg"]))]
    here = lambda t, values=None: (lambda x, y: grid.sample(t["x"] + x, t["y"] + y, values))      # noqa: E731
    pads = {t["name"]: ew.pad_works(here(t), pad, soil, turns=turns, cell=PAD_CELL_M) for t in turbines}
    grade, width, vertical = float(a["max_gradient_pct"]) / 100.0, float(a["width_m"]), 450.0
    roads, works = [], []
    if a.get("roads"):
        roads = read_roads(a["roads"], turbines, grid, pads, pad)
        log(f"Level lines of {len(roads)} roads ...")
        works = road_works(roads, grid, pads, soil, grade, width, vertical)
    draws = []
    n = int(a["redraws"]) if a["terrain"] != "flat" else 0
    if n:
        log(f"Repeating the sum on {n} redraws of the terrain with a random error of {float(a['height_error_m']):g} m ...")
        rng = np.random.default_rng(20261)
        for _ in range(n):
            z = grid.elev + ew.random_error(grid.shape, grid.res, rng, float(a["height_error_m"]), float(a["error_length_m"]))
            p2 = {t["name"]: ew.pad_works(here(t, z), pad, soil, turns=[pads[t["name"]]["turn"]], cell=2 * PAD_CELL_M) for t in turbines}
            w2 = road_works(roads, grid, p2, soil, grade, width, vertical, values=z, weights={w["road"]["id"]: w["weight"] for w in works})
            draws.append([sum(w["cut"].sum() for w in w2), sum(w["fill"].sum() for w in w2), sum(p["cut"] for p in p2.values()), sum(p["fill"] for p in p2.values()),
                          sum(w["strip"].sum() for w in w2) + sum(p["strip"] for p in p2.values()), sum(w["area_m2"] for w in w2) + sum(p["area_m2"] for p in p2.values())])
    return {"soil": soil, "pad": pad, "pads": pads, "works": works, "draws": np.array(draws).reshape(-1, 6)}


def bands_of(draws, given: dict, soil) -> dict:
    """The band of every sum over the redraws, with the sum on the heights as given beside it: {name: {p10, p50, p90, given}}. given: cut
    and fill of the roads and of the pads, the topsoil and the ground opened. Without redraws there is none."""
    d = np.asarray(draws, dtype=float)
    if not len(d):
        return {}
    cut, fill = given["cut"], given["fill"]
    of = {"Road cut": (d[:, 0], cut[0]), "Road fill": (d[:, 1], fill[0]), "Pad cut": (d[:, 2], cut[1]), "Pad fill": (d[:, 3], fill[1]), "Cut in all": (d[:, 0] + d[:, 2], sum(cut)),
          "Fill in all": (d[:, 1] + d[:, 3], sum(fill)), LEFT: (d[:, 0] + d[:, 2] - (d[:, 1] + d[:, 3]) / (1 - soil.shrink), sum(cut) - sum(fill) / (1 - soil.shrink)),
          "Topsoil": (d[:, 4], sum(given["strip"])), "Ground opened, m²": (d[:, 5], sum(given["area"]))}
    return {k: {**ew.band(v), "given": float(base)} for k, (v, base) in of.items() if base or v.any()}


def _example(folder: Path) -> dict:
    from . import roads as road_tool  # noqa: PLC0415
    a = civilkit.invented_site(folder)
    kit = {p.key: p.default for p in (civilkit.TURBINES, *road_tool.ROAD_PARAMS)} | a | {"cell_m": 60.0, "smooth_m": 60.0}
    gate = civilkit.pair(kit, "entrance", "the entrance")
    turbines, extra, grid = civilkit.site(kit, [gate])
    p = road_tool.plan(kit, turbines, extra[0], grid, lambda m: None)
    civilkit.write_map(folder, "roads", "Access roads", [civilkit.line_feature(grid, r.line.x, r.line.y, {"part": "Road", "name": f"Road to {r.name}"}) for r in p["routes"] if r.line is not None])
    return {"turbines": a["turbines"], "terrain": "project", "project": a["project"], "roads": str(folder / "roads.geojson")}


LEFT = "Left over, a minus is to bring in"


def run(a: dict, out: Path, log) -> dict:
    turbines, _, grid = civilkit.site(a, log=log)
    c = compute(a, turbines, grid, log)
    soil, pad = c["soil"], c["pad"]
    vol = lambda v: f"{v:,.0f}"      # noqa: E731
    tot = {k: [0.0, 0.0] for k in ("cut", "fill", "strip", "area")}
    road_rows, detail, feats = [], [], []
    for w in c["works"]:
        r = w["road"]
        cut, fill, strip = (float(w[k].sum()) for k in ("cut", "fill", "strip"))
        h = ew.haul(cut, fill, soil)
        gap = w["level"] - w["ground"]
        grade = np.abs(profile.gradients(r["s"], w["level"])).max()
        road_rows.append([r["name"], round(float(r["s"][-1])), vol(cut), vol(fill), vol(h["spare"]), vol(strip), round(float(max(0, -gap.min())), 1), round(float(max(0, gap.max())), 1), round(float(grade), 1)])
        for k, v in (("cut", cut), ("fill", fill), ("strip", strip), ("area", w["area_m2"])):
            tot[k][0] += v
        run_ = 0.0
        for i in range(len(w["cut"])):
            run_ += float(w["cut"][i] - w["fill"][i] / (1 - soil.shrink))
            detail.append([r["name"], round(float(r["s"][i + 1]), 1), round(float(w["ground"][i + 1]), 2), round(float(w["level"][i + 1]), 2), round(float(100 * w["cross"][i + 1]), 1),
                           round(float(w["cut"][i]), 2), round(float(w["fill"][i]), 2), round(float(w["strip"][i]), 2), round(run_, 1)])
        feats.append(civilkit.line_feature(grid, r["x"], r["y"], {"part": "Road", "name": r["name"], "cut_m3": round(cut), "fill_m3": round(fill)}, z=w["level"]))
    pad_rows, lost = [], []
    for t in turbines:
        p = c["pads"][t["name"]]
        h = ew.haul(p["cut"], p["fill"], soil)
        towards = (90.0 - np.degrees(p["turn"])) % 360.0
        pad_rows.append([t["name"], round(p["level"], 1), round(float(towards)), round(float(grid.slope_at(t["x"], t["y"])), 1), vol(p["cut"]), vol(p["fill"]), vol(h["spare"]), vol(p["strip"]),
                         vol(p["worst"]) if len(p["all"]) > 1 else "–"])
        for k, v in (("cut", p["cut"]), ("fill", p["fill"]), ("strip", p["strip"]), ("area", p["area_m2"])):
            tot[k][1] += v
        if p["cut_off"]:
            lost.append(t["name"])
        feats.append(civilkit.ring_feature(grid, pad.outline(t["x"], t["y"], p["turn"]), {"part": "Pad", "name": f"Pad {t['name']}", "level_m": round(p["level"], 1), "cut_m3": round(p["cut"]), "fill_m3": round(p["fill"])}))
    names = civilkit.write_map(out, "earthworks", "Earthworks", feats)
    common.write_csv(out / "road_volumes.csv", ["road", "to_chainage_m", "ground_m", "road_m", "slope_across_pct", "cut_m3", "fill_m3", "topsoil_m3", "running_balance_m3"], detail)
    common.write_csv(out / "pad_volumes.csv", ["turbine", "level_m", "crane_pad_towards_deg", "slope_pct", "cut_m3", "fill_m3", "spare_m3", "topsoil_m3", "most_in_another_direction_m3"],
                     [[str(v).replace(",", "") for v in row] for row in pad_rows])
    cut, fill = sum(tot["cut"]), sum(tot["fill"])
    h = ew.haul(cut, fill, soil)
    images, tables = [], []
    bands = bands_of(c["draws"], tot, soil)
    if road_rows:
        tables.append({"title": "Roads", "head": ["Road", "Length, m", "Cut, m³", "Fill, m³", "Left over, m³", "Topsoil, m³", "Deepest cut, m", "Highest fill, m", "Steepest, %"], "rows": road_rows,
                       "note": "Cut in the ground, fill as compacted. Left over: cut less what the fill needs; a minus is soil to bring in. The stretch on a pad is counted with the pad."})
        w = max(c["works"], key=lambda q: q["road"]["s"][-1])
        fig, ax = civilkit.axes(f"Soil along {w['road']['name']}: rising is digging, falling is filling", "m along the road", "running balance, m³")
        bal = np.concatenate([[0], np.cumsum(w["cut"] - w["fill"] / (1 - soil.shrink))])
        ax.plot(w["road"]["s"], bal, color="#c8541a", lw=1.6)
        ax.axhline(0, color="#777777", lw=0.8)
        images.append({"file": civilkit.save(fig, out / "soil_balance.png"), "alt": "Running balance of cut and fill along the longest road"})
    tables.append({"title": "Crane pads", "head": ["Turbine", "Level, m", "Pad lies towards, °", "Ground slope, %", "Cut, m³", "Fill, m³", "Left over, m³", "Topsoil, m³", "Cut and fill in the worst direction, m³"], "rows": pad_rows,
                   "note": "Each pad is turned to move the least soil" + (", out of 24 directions" if a.get("pad_direction_deg") is None else ", as you set it") + ", at the level where its cut feeds its fill."})
    if bands:
        tables.insert(0, {"title": "What the error of the heights does, m³", "head": ["", "1 in 10 below", "Middle", "1 in 10 above", "On the heights as given"],
                       "rows": [[k, vol(b["p10"]), vol(b["p50"]), vol(b["p90"]), vol(b["given"])] for k, b in bands.items()],
                       "note": f"{len(c['draws'])} redraws of the terrain with a random error of {float(a['height_error_m']):g} m (one deviation) that holds together over {float(a['error_length_m']):g} m. "
                               "The redraws lie above the first figure because an error makes ground rougher. Banks, gullies and rock smaller than a cell are in neither."})
    tables.append(assumptions(a))
    cautions = []
    if a["terrain"] == "flat":
        cautions.append("No terrain heights were used: flat ground needs no cut or fill, so only the topsoil is real here.")
    else:
        text = f"Public heights with cells of {grid.res:.0f} m cannot give the volume of one pad or one bend: use the totals to compare options."
        if bands:
            text += " The first figures are the range of 8 of 10 redraws of the heights with their published error. The tables of the roads and the pads stand on the heights as given" + (
                ", which are smooth between their cells: they add up to a lower figure." if cut < bands["Cut in all"]["p10"] else ".")
        cautions.append(text)
    if lost:
        cautions.append("The side slopes of these pads run on further than was looked at, on steep ground: " + ", ".join(lost) + ". Their volume is a lower figure, and a wall or another place may be needed.")
    walls = [w["road"]["name"] for w in c["works"] if w["open_m"] > 0]
    if walls:
        cautions.append("Along part of these roads a side slope does not meet the ground within 40 m: " + ", ".join(walls) + ". They would need a wall or another line.")
    what = (f"{len(c['works'])} roads and " if c["works"] else "") + f"{len(turbines)} crane pads"
    tiles = None
    if bands:                                                             # the range first: one figure would say more than the heights can
        tell = lambda k, unit="m³", by=1.0: civilkit.span(bands[k]["p10"] / by, bands[k]["p90"] / by, unit) if k in bands else f"0 {unit}"      # noqa: E731
        headline = (f"{tell('Cut in all')} of cut and {tell('Fill in all')} of fill for {what}, in 8 of 10 redraws of the heights with their error. The heights as given, without it, make {vol(cut)} and {vol(fill)} m³"
                    + (": a lower figure." if cut < bands["Cut in all"]["p10"] else "."))
        given = lambda v: f"{vol(v)} on the heights as given"      # noqa: E731
        tiles = [{"k": "Cut", "v": tell("Cut in all"), "s": given(cut)}, {"k": "Fill, compacted", "v": tell("Fill in all"), "s": given(fill)}, {"k": LEFT, "v": tell(LEFT), "s": given(h["spare"])},
                 {"k": "Topsoil", "v": tell("Topsoil"), "s": "stripped and kept apart; " + given(sum(tot["strip"]))},
                 {"k": "Ground opened", "v": tell("Ground opened, m²", "ha", 1e4), "s": f"roads, pads and their slopes; {sum(tot['area']) / 1e4:.1f} on the heights as given"}]
    else:
        headline = f"{vol(cut)} m³ of cut and {vol(fill)} m³ of fill for {what}; " + (f"{vol(h['spare'])} m³ left over." if h["spare"] >= 0 else f"{vol(-h['spare'])} m³ to bring in.")
    return {
        "headline": headline,
        "tiles": tiles or [{"k": "Cut", "v": f"{vol(cut)} m³", "s": f"roads {vol(tot['cut'][0])}, pads {vol(tot['cut'][1])}"}, {"k": "Fill, compacted", "v": f"{vol(fill)} m³", "s": f"roads {vol(tot['fill'][0])}, pads {vol(tot['fill'][1])}"},
                  {"k": "Left over" if h["spare"] >= 0 else "To bring in", "v": f"{vol(abs(h['spare']))} m³", "s": f"{vol(abs(h['loose_spare']))} m³ on trucks"},
                  {"k": "Topsoil", "v": f"{vol(sum(tot['strip']))} m³", "s": "stripped and kept apart"}, {"k": "Ground opened", "v": f"{sum(tot['area']) / 1e4:.1f} ha", "s": "roads, pads and their slopes"}],
        "tables": tables, "cautions": cautions, "images": images,
        "notes": ["Rock, groundwater, drainage, pavement stone and the foundation's own pit are not in these volumes."] + ([] if a.get("roads") else ["Only the pads: give the roads file of the access roads tool to add the roads."]),
        "files": [{"file": names[0], "what": "Roads with their level, and the pads, for a GIS program"}, {"file": names[1], "what": "The same for Google Earth"}, {"file": "pad_volumes.csv", "what": "Every pad"},
                  {"file": "road_volumes.csv", "what": "Every 10 m of road: cut, fill, topsoil and the running balance"}],
        "data": {"cut_m3": cut, "fill_m3": fill, "spare_m3": h["spare"], "topsoil_m3": sum(tot["strip"]), "area_m2": sum(tot["area"]), "road": {k: v[0] for k, v in tot.items()}, "pads": {k: v[1] for k, v in tot.items()},
                 "road_m": sum(float(w["road"]["s"][-1]) for w in c["works"]), "bands": bands,
                 "each_pad": {n: {k: p[k] for k in ("level", "turn", "cut", "fill", "area_m2", "cut_off")} for n, p in c["pads"].items()}},
        "models_used": ["civil:earthworks"]}


WORK_PARAMS = [
    Param("roads", "Roads", "file", help="Optional: the roads.geojson of the access roads tool, or any lines. Without it, only the pads."),
    civilkit.TERRAIN, civilkit.PROJECT,
    Param("pad_length_m", "Crane pad, length", "number", default=68.0, unit="m", low=0, high=200, help="Provisional. The crane and the turbine chosen decide."),
    Param("pad_width_m", "Crane pad, width", "number", default=25.0, unit="m", low=0, high=100),
    Param("platform_m", "Level circle round the turbine", "number", default=30.0, unit="m", low=0, high=100),
    Param("width_m", "Formation width of the road", "number", default=5.0, unit="m", low=2.5, high=20, help="Running width with its shoulders."),
    Param("max_gradient_pct", "Steepest gradient along the road", "number", default=12.0, unit="%", low=2, high=25),
    Param("topsoil_m", "Topsoil stripped", "number", default=0.2, unit="m", low=0, high=2),
    Param("swell_pct", "Swell on a truck", "number", default=25.0, unit="%", low=0, high=100, advanced=True),
    Param("shrink_pct", "Shrinkage in a compacted fill", "number", default=10.0, unit="%", low=-20, high=50, advanced=True, help="Rock swells: type a minus."),
    Param("side_cut", "Cut slopes, horizontal to 1 vertical", "number", default=1.0, low=0.05, high=5, advanced=True),
    Param("side_fill", "Fill slopes, horizontal to 1 vertical", "number", default=1.5, low=0.5, high=5, advanced=True),
    Param("pad_direction_deg", "Direction of every crane pad", "number", unit="° from north", low=0, high=360, advanced=True, help="Empty: the direction that moves the least soil, turbine by turbine."),
    Param("redraws", "Redraws of the terrain with its error", "integer", default=20, low=0, high=200, advanced=True),
    Param("height_error_m", "Random error of the heights, one deviation", "number", default=ew.SRTM_SD_M, unit="m", low=0, high=30, advanced=True, help="3 m is the published figure for the public heights. A survey has far less."),
    Param("error_length_m", "Length the error holds together over", "number", default=ew.SRTM_LENGTH_M, unit="m", low=1, high=1000, advanced=True)]

register(Tool(
    "earthworks", "Earthworks of roads and crane pads", "Design",
    "Cut, fill and topsoil of the access roads and of a crane pad at every turbine, balanced where the ground allows, with the band the error of the public heights gives.",
    [civilkit.TURBINES, *WORK_PARAMS], run,
    gives="Volumes road by road and pad by pad, the level and direction of each pad, what is left over, and how sure the totals are.", label="Experimental", example=_example))
