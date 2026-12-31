"""Several masts on one site: what each says of the others, and what the turbines get when all of them count."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from ..flow import crosscheck as cc
from ..flow import fields, masts, several
from ..definitions import setting
from . import Param, Tool, ToolError, common, register


def _example(folder: Path) -> dict:
    """The invented demonstration with two more masts: the wind of its own mast, carried over by the flow model, 4 % more at
    one and 3 % less at the other, with scatter."""
    from .models_compare import _lineup_example  # noqa: PLC0415
    from ..project import Project  # noqa: PLC0415
    p = Project.open(_lineup_example(folder)["project"])
    d = p.result("data")
    own = p.folder / d["run_dir"] / "timeseries_by_height.csv"
    clim, grid, site = p.climate(), p.grid(), p.site()
    h, where, rng = float(clim["height_m"]), folder / "masts", np.random.default_rng(7)
    where.mkdir(parents=True, exist_ok=True)
    s = masts.series(own, h)
    j = pd.concat([s[0], s[1]], axis=1, keys=["u", "d"]).dropna()
    centres = np.arange(12) * 30.0
    ratio = fields.linear_ratios(grid, centres, h, float(p.s["map"]["z0_m"]))
    rows = [["Own mast", f"{site['lat']:.6f}", f"{site['lon']:.6f}", str(own)]]
    for name, x, y, more in (("North mast", 300.0, 2600.0, 1.04), ("South mast", -200.0, -2400.0, 0.97)):
        r, c = grid.index(x, y)
        u = j["u"] * ratio[cc.sector_of(j["d"], centres), r, c] * more + 0.3 * rng.standard_normal(len(j))
        f = where / f"{name.split()[0].lower()}.csv"
        pd.DataFrame({f"ws_{h:g}m": np.clip(u, 0, None).round(2), f"wd_{h:g}m": j["d"].round(0)}, index=j.index).to_csv(f, index_label="Timestamp")
        la, lo = (float(v) for v in grid.to_latlon(x, y))
        rows.append([name, f"{la:.6f}", f"{lo:.6f}", str(f)])
    with open(where / "masts.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "lat", "lon", "file"])
        w.writerows(rows)
    return {"project": str(p.folder), "masts": str(where / "masts.csv")}


def run(a: dict, out: Path, log) -> dict:
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(a["project"])
        clim = p.climate()
        if not p.measured(clim):
            raise ToolError("This project has no mast of its own: the others are set against it.")
        lay = p.result("layout") if p.status("layout") == "done" else None
        hub = float(((lay or {}).get("turbine") or {}).get("hub_m") or p.s["map"]["height_m"])
        height = float(a["height_m"]) if a.get("height_m") else float(clim["height_m"])
        grid, m = p.grid(), p.s["map"]
        factor, (alpha, _), (offset, _) = p.speed_scale(clim)["scale"], p.alpha(clim), p.vane_offset()
    except ProjectError as e:
        raise ToolError(str(e)) from e
    given = masts.read_masts(a["masts"], height)
    xy = [tuple(float(v) for v in grid.to_xy(q.lat, q.lon)) for q in given]
    i0 = several.main_of(given, xy)
    args = {"z0_m": float(m["z0_m"]), "lt_factor": factor, "alpha": alpha, "keep_half_m": float(m["half_km"]) * 1000.0, "rotate_deg": offset}
    try:
        log(f"The map from {given[i0].name} alone ...")
        one = fields.wind_field(grid, clim, hub, "linear", **args)
        log(f"The map from {len(given)} masts ...")
        all_ = fields.wind_field(grid, clim, hub, "several", settings={"masts_file": str(a["masts"]), "masts_height_m": height, "vane_offset_deg": offset}, **args)
    except fields.FlowError as e:
        raise ToolError(str(e)) from e

    # each mast foretold by the others, at the masts' own height
    log("Each mast foretold by the others ...")
    centres = np.arange(len(one.centres)) * 360.0 / len(one.centres)
    if not given[i0].turned and offset:
        given[i0].wd = (given[i0].wd + offset) % 360.0
    low = fields.linear_ratios(grid, centres, height, float(m["z0_m"]))
    at = np.array([[low[s][grid.index(*q)] for s in range(len(centres))] for q in xy])
    carry = at[None, :, :] / at[:, None, :]
    told = several.foretell(given, xy, carry, centres)
    f1 = lambda v: "–" if v is None else f"{v:+.1f}"      # noqa: E731
    rows = []
    for t in told:
        near, joined = t["alone"].get(t.get("nearest")), t["joined"]
        rows.append([t["name"], f"{t['records']:,}", f"{t['measured']:.2f}" if "measured" in t else "–", t.get("nearest") or "–", f1(near and near["mean_pct"]), f1(near and near["cube_pct"]),
                     f1(joined and joined["mean_pct"]), f1(joined and joined["cube_pct"])])
    fair = [t for t in told if t["joined"]]
    mae = lambda pick: float(np.mean([abs(pick(t)) for t in fair])) if fair else None     # noqa: E731
    near_err, join_err = mae(lambda t: t["alone"][t["nearest"]]["mean_pct"]), mae(lambda t: t["joined"]["mean_pct"])

    turbines = [{"name": t["id"], "x": t["x"], "y": t["y"]} for t in (lay or {}).get("positions") or []]
    each = []
    order = [i0] + [k for k in range(len(given)) if k != i0]
    for t in turbines:
        was, now = (float(w.grid.sample(t["x"], t["y"], w.mean_ws)) for w in (one, all_))
        share = several.weights(t["x"], t["y"], [xy[k] for k in order])
        each.append({"turbine": t["name"], "one_ms": was, "several_ms": now, "change_pct": 100.0 * (now / was - 1.0), "weights": {given[k].name: float(v) for k, v in zip(order, share)}})
    change = float(np.mean([e["change_pct"] for e in each])) if each else 100.0 * float(all_.mean_ws.mean() / one.mean_ws.mean() - 1.0)
    names = [given[k].name for k in order]
    common.write_csv(out / "turbines.csv", ["turbine", "one_mast_ms", "several_masts_ms", "change_pct", *[f"weight_{n}" for n in names]],
                     [[e["turbine"], round(e["one_ms"], 3), round(e["several_ms"], 3), round(e["change_pct"], 2), *[round(e["weights"][n], 3) for n in names]] for e in each])
    tables = [{"title": "Each mast, foretold by the others", "head": ["Mast", "Shared records", "Measured, m/s", "Nearest mast", "From it alone: mean, %", "cube, %", "From all the others: mean, %", "cube, %"], "rows": rows,
               "note": "Errors on the records all masts hold. With two masts there is nothing to join: each only foretells the other."}]
    if each:
        tables.append({"title": f"Each turbine at {hub:g} m", "head": ["Turbine", f"From {given[i0].name} alone, m/s", "From all masts, m/s", "Change, %", *[f"Weight of {n}" for n in names]],
                       "rows": [[e["turbine"], f"{e['one_ms']:.2f}", f"{e['several_ms']:.2f}", f"{e['change_pct']:+.1f}", *[f"{e['weights'][n]:.2f}" for n in names]] for e in each]})
    cautions = list(all_.cautions)
    if fair and join_err >= near_err:
        cautions.append(f"Here the masts joined foretell each other no better ({join_err:.1f} % off) than the nearest one alone ({near_err:.1f} %). Find out which mast is odd before all of them count.")
    if len(given) == 2:
        cautions.append("With two masts, nothing here can say which of them is wrong when they part.")
    where = f"the {len(each)} turbines" if each else "the map"
    return {"headline": f"With {len(given)} masts the wind over {where} is {change:+.1f} % from the map of {given[i0].name} alone."
                        + (f" Foretold by the others, a mast is {join_err:.1f} % off in the mean, and {near_err:.1f} % by the nearest one alone." if fair else ""),
            "tiles": [{"k": "Masts", "v": str(len(given)), "s": f"at {height:g} m; the map at {hub:g} m"}, {"k": "Change of the wind", "v": f"{change:+.1f} %", "s": f"mean over {where}"},
                      *([{"k": "Largest change", "v": f"{max(each, key=lambda e: abs(e['change_pct']))['change_pct']:+.1f} %", "s": max(each, key=lambda e: abs(e["change_pct"]))["turbine"]}] if each else []),
                      *([{"k": "Error between masts", "v": f"{join_err:.1f} %", "s": f"joined; nearest alone {near_err:.1f} %"}] if fair else [])],
            "tables": tables, "cautions": cautions,
            "notes": [*all_.notes, "To use this map: Wind map, method \"Own linear flow model, tied to several masts\", with the same list.",
                      "That masts agree at a place is no proof that the map is right there: in the test on an operating farm it said nothing of the error."],
            "files": [{"file": "turbines.csv", "what": "Every turbine, with the weight of each mast"}] if each else [],
            "data": {"masts": names, "change_pct": change, "turbines": each, "foretold": told, "error_nearest_pct": near_err, "error_joined_pct": join_err, "height_m": height, "hub_m": hub},
            "models_used": ["flow:linear", "flow:several"]}


register(Tool(
    "several_masts", "Several masts on one site", "Design",
    "Two, three or more masts joined and combined in one wind map: each foretells the others, and the wind at every turbine from all of them stands beside that from the project's own mast alone.",
    [Param("project", "Project", "folder", required=True, help="A project with a mast of its own."),
     Param("masts", "List of masts (CSV)", "file", required=True, help="Columns name, lat, lon, file, the project's own mast among them; direction_offset_deg turns a mast's directions, where its vane is known to be off. "
                                                                      "The file is a mast analysis's timeseries_by_height.csv, its folder, or a table with ws_80m and wd_78m."),
     setting("height_m", of="height_every_mast_measured", help="Leave empty for the height the project works from.")],
    run, gives="The error of each mast foretold by the others, and each turbine's wind with one mast and with all.", label="Experimental", example=_example))
