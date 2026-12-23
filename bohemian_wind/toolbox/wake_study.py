"""What a layout's wake loss rests on: neighbours, direction, turbulence, how wakes add up, blockage, stops."""
from __future__ import annotations

import csv
import re
from pathlib import Path

import numpy as np

from ..energy import EnergyError
from ..energy import wake_study as ws_
from . import Param, Tool, ToolError, common, register

STOP = re.compile(r"^\s*([^:]+?)\s*:\s*([\d.]+)\s*-\s*([\d.]+)\s*$")


def _example(folder: Path) -> dict:
    from .models_compare import _wake_example  # noqa: PLC0415
    from ..project import Project  # noqa: PLC0415
    a = _wake_example(folder)
    p = Project.open(a["project"])
    s, pos = p.site(), p.result("layout")["positions"]
    with open(folder / "neighbours.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "latitude", "longitude", "hub_m", "rotor_m", "rated_kw"])
        x0, y0 = max(q["x"] for q in pos) + 900.0, float(np.mean([q["y"] for q in pos]))
        from ..terrain import metres_per_degree  # noqa: PLC0415
        mx, my = metres_per_degree(s["lat"])
        for i in range(5):
            w.writerow([f"N{i + 1}", f"{s['lat'] + (y0 + (i - 2) * 500.0) / my:.6f}", f"{s['lon'] + x0 / mx:.6f}", 100, 130, 3450])
    first = pos[0]["id"]
    return {**a, "neighbours": str(folder / "neighbours.csv"), "stops": f"{first}: 60-120"}


def neighbours(path, own) -> list:
    """The turbines of other wind farms: positions from any point file; hub, rotor and rating from a CSV's columns."""
    from ..energy.turbine import Turbine  # noqa: PLC0415
    pts = common.latlon_points(path, "N", "neighbours")
    rows = []
    if Path(path).suffix.lower() == ".csv":
        rows = [{k.strip().lower(): (v or "").strip() for k, v in r.items() if k} for r in csv.DictReader(open(path, newline="", encoding="utf-8-sig"))]
    out = []
    for i, p in enumerate(pts):
        r = rows[i] if i < len(rows) and len(rows) == len(pts) else {}
        try:
            t = Turbine("neighbour", float(r.get("rated_kw") or own.rated_kw), float(r.get("rotor_m") or own.rotor_m), float(r.get("hub_m") or own.hub_m))
        except ValueError as e:
            raise ToolError(f"{Path(path).name}, {p['name']}: hub_m, rotor_m and rated_kw must be numbers.") from e
        out.append({**p, "turbine": t, "given": bool(r.get("rotor_m"))})
    return out


def run(a: dict, out: Path, log) -> dict:
    from .. import climate as _climate  # noqa: PLC0415
    from ..energy import wakes  # noqa: PLC0415
    from ..energy.assess import density_factor  # noqa: PLC0415
    from ..energy.turbine import Turbine, generic_model  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(a["project"])
        lay = p.result("layout")
        if not lay:
            raise ToolError("This project has no layout yet: place the turbines first.")
        clim = p.climate()
        scale, (alpha, _) = p.speed_scale(clim)["scale"], p.alpha(clim)
        t = lay["turbine"]
        own = Turbine(t["name"], t["rated_kw"], t["rotor_m"], t["hub_m"])
        wf = p.wind_field(own.hub_m, log)
    except ProjectError as e:
        raise ToolError(str(e)) from e
    pos = lay["positions"]
    x, y, ids = np.array([q["x"] for q in pos], float), np.array([q["y"] for q in pos], float), [q["id"] for q in pos]
    n = len(ids)
    others = neighbours(a["neighbours"], own) if a.get("neighbours") else []
    far = []
    if others:
        ox, oy = np.array([wf.grid.to_xy(o["lat"], o["lon"]) for o in others], float).T
        near = np.array([np.hypot(x - xx, y - yy).min() for xx, yy in zip(ox, oy)]) <= float(a["reach_km"]) * 1000.0
        far = [o["name"] for o, k in zip(others, near) if not k]
        others, ox, oy = [o for o, k in zip(others, near) if k], ox[near], oy[near]
        if len(others) and min(np.hypot(x - xx, y - yy).min() for xx, yy in zip(ox, oy)) < 1.0:
            raise ToolError("A neighbour stands on one of the project's own turbines: is the file the project's own layout?")
    else:
        ox = oy = np.array([])
    ti = float(lay["ti"])
    _, f, A, k = _climate.at_height(clim, own.hub_m, alpha=alpha, factor=scale)
    X, Y = np.concatenate([x, ox]), np.concatenate([y, oy])
    inside = np.asarray(wf.grid.inside(X, Y))
    ratio = np.ones((X.size, len(wf.centres)))
    dens = density_factor(wf.grid.elev, float(wf.grid.sample(0.0, 0.0)))
    for i in np.flatnonzero(inside):
        ratio[i] = np.array([float(wf.grid.sample(X[i], Y[i], wf.ratio[s])) for s in range(len(wf.centres))]) * float(wf.grid.sample(X[i], Y[i], dens))
    with __import__("warnings").catch_warnings():
        __import__("warnings").simplefilter("ignore")
        from py_wake.wind_turbines import WindTurbines  # noqa: PLC0415
        kinds, lst = [0] * n, [own]
        for o in others:
            if o["turbine"] not in lst:
                lst.append(o["turbine"])
            kinds.append(lst.index(o["turbine"]))

        def turbines(t_i):
            made = [generic_model(q, float(lay.get("rho_hub") or 1.225), t_i) for q in lst]
            return made[0] if len(made) == 1 else WindTurbines.from_WindTurbine_lst(made)

        def study(m, t_i=ti, adding=None, blockage=None, count=X.size):
            site = wakes.site_for(ratio[:count], wf.centres, f, A, k, t_i)
            return ws_.farm_model(m, site, turbines(t_i), adding, blockage)
        base = a["wake"]
        try:
            log("The project's turbines alone ...")
            alone = ws_.run(study(base, count=n), x, y, kinds[:n], n)
            everyone = alone
            if others:
                log(f"With {len(others)} turbines of other wind farms ...")
                everyone = ws_.run(study(base), X, Y, kinds, n)
            internal = ws_.loss_pct(alone)
            external = 100.0 * (1.0 - everyone["net"].sum() / alone["net"].sum())
            log("Turbulence, adding up and blockage ...")
            low, high = float(a["ti_low_pct"]) / 100.0, float(a["ti_high_pct"]) / 100.0
            turb = [(v, ws_.loss_pct(ws_.run(study(base, t_i=v), X, Y, kinds, n))) for v in (low, ti, high)]
            add = [(name, ws_.loss_pct(ws_.run(study(base, adding=name), X, Y, kinds, n))) for name in ("linear", "squares", "deepest")]
            block = []
            if a["blockage"]:
                wd, wsp = np.arange(0.0, 360.0, 10.0), np.arange(4.0, 25.01, 1.0)
                ref = ws_.run(study(base), X, Y, kinds, n, wd=wd, ws=wsp)
                for name in ws_.BLOCKAGE:
                    r = ws_.run(study(base, blockage=name), X, Y, kinds, n, wd=wd, ws=wsp)
                    block.append((name, 100.0 * (1.0 - r["net"].sum() / ref["net"].sum())))
            stopped, stops = None, []
            if a.get("stops"):
                for part in [q for q in a["stops"].split(";") if q.strip()]:
                    m = STOP.match(part)
                    if not m or m.group(1) not in ids:
                        raise ToolError(f"'{part.strip()}' is not a stop. Write the turbine and the directions, for example {ids[0]}: 250-290; {ids[-1]}: 80-100.")
                    stops.append((ids.index(m.group(1)), float(m.group(2)), float(m.group(3))))
                log("Turbines stopped for some directions ...")
                stopped = ws_.with_stops(lambda: study(base), X, Y, kinds, n, stops)
        except EnergyError as e:
            raise ToolError(str(e)) from e
    total = ws_.loss_pct(everyone)
    sectors, ti_at = ws_.by_sector(everyone), ws_.turbulence_at(everyone)
    each_i, each_t = 100.0 * (1.0 - alone["net"] / alone["gross"]), 100.0 * (1.0 - everyone["net"] / everyone["gross"])
    rows = [[ids[i], f"{each_i[i]:.1f}", *([f"{100 * (1 - everyone['net'][i] / alone['net'][i]):.1f}"] if others else []), f"{each_t[i]:.1f}", f"{100 * ti:.1f}", f"{100 * ti_at[i]:.1f}"] for i in range(n)]
    common.write_csv(out / "wakes_by_turbine.csv", ["turbine", "internal_loss_pct", *(["external_loss_pct"] if others else []), "all_wakes_loss_pct", "ambient_ti_pct", "mean_ti_with_wakes_at_15ms_pct"], rows)
    common.write_csv(out / "wakes_by_direction.csv", ["direction_deg", "energy_share_pct", "wake_loss_pct"], [[f"{s['direction']:g}", round(s["energy_share_pct"], 2), round(s["loss_pct"], 2)] for s in sectors])
    spread = [v for _, v in turb] + [v for _, v in add]
    head = ["Turbine", "Own farm, %", *(["Neighbours, %"] if others else []), "All wakes, %", "Turbulence of the site, %", "Met with wakes, at 15 m/s, %"]
    tables = [{"title": "What the wake loss rests on", "head": ["Choice", "Wake loss, %", "Against the layout's choice, points"],
               "rows": [["As the layout has it", f"{total:.2f}", "–"], *[[f"Turbulence {100 * v:.0f} %" + (" (calm nights)" if v == low else " (hot days)" if v == high else ""), f"{q:.2f}", f"{q - total:+.2f}"] for v, q in turb if v != ti],
                        *[[f"Overlapping wakes: {nm}", f"{q:.2f}", f"{q - total:+.2f}"] for nm, q in add]], "note": "One choice changed at a time. The spread is what is not known about the wakes, not an error bar."},
              {"title": "By wind direction", "head": ["Wind from, °", "Share of the energy, %", "Wake loss, %"], "rows": [[f"{s['direction']:g}", f"{s['energy_share_pct']:.0f}", f"{s['loss_pct']:.1f}"] for s in sectors]},
              {"title": "Each turbine", "head": head, "rows": rows}]
    if block:
        tables.insert(1, {"title": "Blockage: the wind slowing in front of the farm", "head": ["Model of the induction", "Energy taken, % (minus: a gain)"], "rows": [[nm, f"{q:.2f}"] for nm, q in block],
                          "note": "The turbines behind slow the wind of those in front, and the air pushed aside speeds up beside them, so the sum can go either way. Not part of any figure above, and not in the layout's energy. Engineers do not agree on its size."})
    cautions = []
    if stopped is not None:
        lost = 100.0 * (1.0 - stopped["net"].sum() / everyone["net"].sum())
        tables.append({"title": "With the stops", "head": ["", "GWh a year"], "rows": [["Without stops", f"{everyone['net'].sum() / 1000:.2f}"], ["With them", f"{stopped['net'].sum() / 1000:.2f}"],
                                                                                         ["Cost" if lost >= 0 else "Gain", f"{abs(lost):.2f} %"]], "note": "After wakes, before the other losses. A stopped turbine makes no wake."})
    if far:
        cautions.append(f"{len(far)} of the neighbours stand more than {float(a['reach_km']):g} km away and were left out.")
    if others and not all(o["given"] for o in others):
        cautions.append("Some neighbours have no hub height, rotor or rating in the file: the project's own turbine stands in for them.")
    if others and not inside[n:].all():
        cautions.append("Some neighbours stand outside the wind map: the wind of the mast is taken there.")
    if not others:
        cautions.append("No neighbouring wind farm was given. That is not a finding that there is none.")
    if abs(internal - float(lay["wake_loss_pct"])) > 0.3 and base == lay.get("wake_model"):
        cautions.append(f"The layout's own wake loss is {lay['wake_loss_pct']:.2f} %, and here {internal:.2f} %: the layout may be out of date.")
    data = {"internal_pct": internal, "external_pct": external if others else None, "all_pct": total, "sectors": sectors, "turbulence": [[float(v), float(q)] for v, q in turb], "adding": add, "blockage_pct": dict(block),
            "turbines": [{"id": ids[i], "internal_pct": float(each_i[i]), "all_pct": float(each_t[i]), "ti_with_wakes_pct": float(100 * ti_at[i])} for i in range(n)], "neighbours": len(others),
            "stops_cost_pct": None if stopped is None else 100.0 * (1.0 - stopped["net"].sum() / everyone["net"].sum())}
    return {"headline": f"Wakes of the farm's own turbines take {internal:.1f} %" + (f", the neighbours another {external:.1f} %" if others else "") + f". The other choices put the total between {min(spread):.1f} and {max(spread):.1f} %.",
            "tiles": [{"k": "Own wakes", "v": f"{internal:.1f} %", "s": f"{n} turbines"}, *([{"k": "Neighbours' wakes", "v": f"{external:.1f} %", "s": f"{len(others)} turbines within {float(a['reach_km']):g} km"}] if others else []),
                      {"k": "Spread of the choices", "v": f"{min(spread):.1f} to {max(spread):.1f} %", "s": "turbulence and adding up"},
                      *([{"k": "Blockage", "v": f"{min(q for _, q in block):.1f} to {max(q for _, q in block):.1f} %", "s": "two models, not added in"}] if block else [])],
            "tables": tables, "cautions": cautions,
            "notes": ["Each turbine in its own wind from the wind map, as in the layout. Generic turbines: thrust, not only size, sets a wake.", "Low and high turbulence stand for stable nights and convective days. The year's wind is not split between them here.",
                      "Tested against two operating wind farms, the program's default wake model came closest of five, and missed its mark in hills (docs/validation/wakes-operating-farms.md)."],
            "files": [{"file": "wakes_by_turbine.csv", "what": "Every turbine"}, {"file": "wakes_by_direction.csv", "what": "Every direction"}], "data": data, "models_used": [f"wake:{base}"]}


register(Tool(
    "wake_study", "What the wake loss rests on", "Design",
    "A layout's wakes taken apart: other wind farms nearby, wind direction, turbulence, how overlapping wakes add up, blockage, and turbines stopped for some directions.",
    [Param("project", "Project", "folder", required=True, help="A project with a layout."),
     Param("neighbours", "Turbines of other wind farms", "file", help=f"{common.POINT_FILES}. A CSV may also hold hub_m, rotor_m and rated_kw."),
     Param("wake", "Wake model", "choice", default="niayifar", choices=("niayifar", "jensen075")),
     Param("stops", "Turbines stopped for some directions", "text", help="For example T03: 250-290; T05: 80-100 (degrees, clockwise)."),
     Param("ti_low_pct", "Low turbulence intensity", "number", default=6.0, unit="%", low=2, high=30, help="Calm, stable nights."),
     Param("ti_high_pct", "High turbulence intensity", "number", default=16.0, unit="%", low=2, high=40, help="Hot days with rising air."),
     Param("reach_km", "Neighbours counted within", "number", default=15.0, unit="km", low=0.5, high=100, advanced=True),
     Param("blockage", "Also the blockage of the farm", "bool", default=True, advanced=True)],
    run, gives="Own and neighbours' wake loss, loss by direction and turbine, the turbulence each turbine meets, and how far other choices move the total.", label="Experimental", example=_example))
