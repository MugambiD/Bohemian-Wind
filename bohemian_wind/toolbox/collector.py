"""The cables from the turbines to the substation: three layouts sized, with losses, voltages and reactive power (electrical/collector.py)."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..electrical import ElectricalError, cables, flow
from ..electrical import collector as net
from . import Param, Tool, ToolError, civilkit, common, keepout, register
from .demand import _column

LAYOUTS = (("tree", "Shortest tree"), ("branches", "Branches"), ("strings", "Strings"))


def assumptions(a: dict, own_cables: bool) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    rows = [rule_row("Voltage of the cables", 33.0, "kV", "Common for wind farms.", "The connection agreement.", run_value=float(a["voltage_kv"])),
            rule_row("Extra length", 5.0, "per cent", "Slack, bends and the tails into each turbine.", "The cable route survey.", run_value=float(a["slack_pct"])),
            rule_row("Cable rating kept", 0.9, "of the table", "For cables side by side and warmer ground.", "The derating of the cable maker for the ground measured.", run_value=float(a["derating"]))]
    if not own_cables:
        rows += [rule_row("Cables", "worked out from the conductor size", "", "Invented cables: aluminium, plastic insulated, three touching in the ground. No product.", "The cable maker's data sheet."),
                 rule_row("Ground", 25.0, "°C", "With 1.2 K m/W and 0.8 m of cover, for the example cables.", "Measured soil temperature and thermal resistivity.", run_value=float(a["soil_c"]))]
    return rows_table(rows)


def own_year(a: dict) -> str | None:
    """The project whose own output the hours are: the one that is given, or the one whose layout wrote the file of hours. Such a file holds
    the energy after the electrical loss that the layout counts, and that loss is what is worked out here."""
    f = a.get("generation")
    if not f:
        return a.get("project")
    from ..project import Project, ProjectError  # noqa: PLC0415
    home = Path(str(f)).resolve().parent.parent
    if not (home / "project.json").is_file():
        return None
    try:
        p = Project.open(home)
        own = ((p.result("layout") or {}).get("hourly") or {}).get("typical_csv")
        return str(home) if own and (home / own).resolve() == Path(str(f)).resolve() else None
    except (ProjectError, OSError):
        return None


SMALLER = 0.6                 # of the rated power: a year of hours that never comes up to it speaks of another wind farm


def duration_of(a: dict, rated_mw: float) -> flow.Duration:
    home = own_year(a)
    if a.get("generation") and not home:
        mw = _column(a["generation"], ("net_mw", "generation_mw", "mw"), "generation")
        if mw.size < 8000:
            raise ToolError(f"{Path(a['generation']).name} holds {mw.size:,} hours; about a year (8,760) is needed.")
        if mw.max() > 1.02 * rated_mw:
            raise ToolError(f"{Path(a['generation']).name} goes up to {mw.max():.1f} MW, more than the {rated_mw:g} MW of these turbines: are the number and the rated power right?")
        got = flow.from_hours(mw, rated_mw)
        if mw.max() < SMALLER * rated_mw:
            got.short = (f"{Path(a['generation']).name} never passes {mw.max():.1f} MW in the whole year, and these turbines have {rated_mw:g} MW. It may be the output of a smaller wind farm: "
                         "it is taken as it is, and brought to no other size.")
        return got
    if home:                                                          # what the project itself knows of its output, before the electrical loss
        from ..energy import EnergyError, spread  # noqa: PLC0415
        from ..project import Project, ProjectError  # noqa: PLC0415
        try:
            p = Project.open(home)
            s = spread.of_project(p)
            mw = float(p.result("layout")["capacity_mw"])
        except (ProjectError, EnergyError, ValueError, KeyError) as e:
            raise ToolError(f"The output of the project's layout could not be read: {e} Give an hourly generation, or take the project out to use a wind you type.") from e
        said = s.source
        if abs(rated_mw / mw - 1.0) > 0.02:                           # another wind farm than the one that was worked out
            if not a.get("scale_output"):
                raise ToolError(f"The project's layout has {mw:g} MW and {rated_mw:g} MW are given here. Its output is not brought to another size without your word: give the power of the layout, "
                                f"or tick “{SCALE.label}” under More settings.")
            said += f"; brought from the layout's {mw:g} MW to {rated_mw:g} MW, as you asked: another wind farm has other wakes"
        got = flow.from_shares(s.share, s.hours, said, year_h=float(s.hours.sum()))
        got.short = s.short
        return got
    return flow.from_weibull(float(a["weibull_a"]), float(a["weibull_k"]), rated=float(a["rated_speed_ms"]))


def typed_wind(dur: flow.Duration) -> str:
    """What the first line of a result says when the losses over the year rest on no project's output."""
    return f" The losses over the year rest on {dur.typed}, typed in the form and not taken from a project." if dur.typed else ""


SCALE = Param("scale_output", "Bring the project's output to this power", "bool", default=False, advanced=True, help="Only for a wind farm of another size than the project's layout. The output is then the layout's, hour by hour, "
              "times the power given over the layout's. Its wakes and its places stay the layout's, so it is a rough guess.")
PROJECT = Param("project", "Or a project", "folder", help="Optional: its layout's own output through the year, after the wakes and every other loss and before the electrical one.")


def cables_of(a: dict, kv: float) -> tuple:
    """(cables with their derated ampacity, the user's own?)"""
    try:
        own = cables.read(a["cables"]) if a.get("cables") else None
        table = own or cables.examples(kv, hz=float(a["frequency_hz"]), soil_c=float(a["soil_c"]))
    except ElectricalError as e:
        raise ToolError(str(e)) from None
    return cables.derated(table, float(a["derating"])), own is not None


def middle(xy: np.ndarray) -> np.ndarray:
    """The point with the least distances to all the turbines together (Weiszfeld's rule)."""
    c = xy.mean(axis=0)
    for _ in range(200):
        d = np.maximum(np.hypot(*(xy - c).T), 1.0)
        c = (xy / d[:, None]).sum(axis=0) / (1 / d).sum()
    return c


def build(a: dict, xy: np.ndarray, roads: list | None, log=lambda m: None, bends: keepout.Round | None = None) -> dict:
    """The three layouts, sized. xy: the substation first, then the turbines. bends: the ways round what is closed, where there is any."""
    n = len(xy) - 1
    kv, mw, pf = float(a["voltage_kv"]), float(a["rated_mw"]), float(a["power_factor"])
    table, own = cables_of(a, kv)
    big = max(net.per_cable(c, kv, mw / pf) for c in table)
    if big < 1:
        raise ToolError(f"The largest cable cannot carry one turbine of {mw:g} MW at {kv:g} kV: add a larger cable or raise the voltage.")
    most = min(big, int(a["max_per_string"])) if a.get("max_per_string") else big
    dur = duration_of(a, n * mw)
    try:
        way = net.Along(xy, roads) if roads else bends
        D = way.length if way else net.straight(xy)
        line = None if roads else xy
        log(f"Laying out {n} turbines, at most {most} to a cable ...")
        routes = net.strings(D, most, xy, avoid=not roads)
        plans = {"tree": net.shortest_tree(D), "strings": net._edges(routes)}                      # noqa: SLF001
        plans["branches"] = net.branches(D, most, line, [plans["strings"]])
        kw = dict(kv=kv, turbine_mw=mw, pf=pf, duration=dur, slack=float(a["slack_pct"]) / 100.0, hz=float(a["frequency_hz"]), loss_value=a.get("loss_value"), life_factor=net.life(float(a["years"]), float(a["return_pct"])))
        done = {k: net.sized(t, plans[k], D, table, **kw) for k, t in LAYOUTS}
    except ElectricalError as e:
        raise ToolError(str(e)) from None
    return {"layouts": done, "most": most, "cables": table, "own": own, "duration": dur, "way": way, "D": D, "kv": kv, "mw": mw, "pf": pf, "n": n}


def _example(folder: Path) -> dict:
    """Seventeen turbines in two bent rows with three stragglers, and a substation between them: invented."""
    folder.mkdir(parents=True, exist_ok=True)
    m_lat, m_lon = 1 / 110_574.0, 1 / 110_899.0
    t = folder / "turbines.csv"
    pts = [(x, 900 + 250 * np.sin(x / 700)) for x in range(-1800, 1801, 600)] + [(x + 200, -800 + 200 * np.cos(x / 800)) for x in range(-1800, 1801, 600)] + [(2500, 100), (1300, 150), (-2700, -100)]
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{-5 + y * m_lat:.7f},{35 + x * m_lon:.7f}\n" for i, (x, y) in enumerate(pts)), encoding="utf-8")
    return {"turbines": str(t), "rated_mw": 5.0, "substation_lat": -5.0, "substation_lon": 35.0 - 300 * m_lon}


def run(a: dict, out: Path, log) -> dict:
    station = civilkit.pair(a, "substation", "the substation")
    turbines, extra, grid = civilkit.site({**a, "terrain": "flat"}, [station], res=200.0, log=log)
    T = np.array([[t["x"], t["y"]] for t in turbines])
    if len(T) < 2:
        raise ToolError("At least two turbines are needed for a collector network.")
    s_xy = np.array([extra[0]["x"], extra[0]["y"]]) if extra else middle(T)
    xy = np.vstack([s_xy, T])
    names = ["Substation"] + [t["name"] for t in turbines]
    roads = None
    if a.get("roads"):
        roads = [np.column_stack(grid.to_xy([p[0] for p in c], [p[1] for p in c])) for _, c in civilkit.lines_of(a["roads"], "roads")]
    rows, size = [], None
    if a.get("restrictions"):
        from ..environment.restrictions import Turbine  # noqa: PLC0415
        rows, size = keepout.kept_clear(a)[1], Turbine()
    bends = keepout.Round(xy, rows, grid, size) if rows and not roads else None
    b = build(a, xy, roads, log, bends if bends and bends.ways else None)
    register_rows = rows
    way, kv, mw, n = b["way"], b["kv"], b["mw"], b["n"]
    value, lf = a.get("loss_value"), net.life(float(a["years"]), float(a["return_pct"]))
    cur = str(a.get("currency") or "USD")[:8]
    rows, sect, feats, data = [], [], [], {}
    priced = all(net.price_of(s) is not None for s in b["layouts"].values())
    for key, title in LAYOUTS:
        s = b["layouts"][key]
        full, idle = s.full, s.idle
        v = 100.0 * (full["v_kv"][1:, 0] / kv - 1.0)
        feeders = sum(p == 0 for _, p in s.edges)
        crossing = net.count_crossings(xy, s.edges) if way is None else None
        loss = float(full["loss_mw"].sum())
        trench = way.trench(s.edges) if way else float(s.length.sum() / (1 + float(a["slack_pct"]) / 100.0))
        d = {"feeders": int(feeders), "cable_m": s.cable_m, "trench_m": trench, "most_behind": int(s.behind.max()), "side_by_side": int(s.side.max()), "crossings": crossing, "loss_full_mw": loss, "loss_full_pct": 100 * loss / (n * mw),
             "loss_year_mwh": s.year_mwh, "loss_year_pct": 100 * s.year_mwh / s.energy_mwh if s.energy_mwh else 0.0, "highest_load": float(full["load"].max()), "voltage_rise_pct": float(v[np.argmax(np.abs(v))]),
             "charging_mvar": full["charging_mvar"], "q_full_mvar": float(full["to_grid"][0].imag), "q_idle_mvar": float(idle["to_grid"][0].imag), "price": net.price_of(s)}
        if value is not None:
            d["lost_value_today"] = s.year_mwh * float(value) * lf
        data[key] = d
        rows.append([title, feeders, f"{s.cable_m / 1000:.2f}", f"{trench / 1000:.2f}", int(s.behind.max()), int(s.side.max()), "–" if crossing is None else crossing, f"{d['loss_full_pct']:.2f}", f"{s.year_mwh:,.0f}", f"{d['loss_year_pct']:.2f}",
                     f"{d['voltage_rise_pct']:+.2f}", f"{100 * d['highest_load']:.0f}"] + ([f"{d['price']:,.0f}"] if priced else []) + ([f"{d['lost_value_today']:,.0f}"] if value is not None else []))
        for k, (i, j) in enumerate(s.edges):
            path = way.path(j, i) if way else np.array([xy[j], xy[i]])
            c = s.cable[k]
            sect.append([title, names[i], names[j], int(s.behind[k]), round(float(s.length[k]), 1), int(s.side[k]), c.name, round(float(full["amps_each"][k]), 1), round(100 * float(full["load"][k]), 1), round(1000 * float(full["loss_mw"][i - 1, 0]), 2),
                         round(float(s.year_by_stretch[k]), 2), round(float(full["v_kv"][i, 0]), 3), round(float(100 * (full["v_kv"][i, 0] / kv - 1)), 3)])
            feats.append(civilkit.line_feature(grid, path[:, 0], path[:, 1], {"part": "Cable", "name": f"{names[i]} to {names[j]}", "layout": key, "turbines_behind": int(s.behind[k]), "cable": c.name, "side_by_side": int(s.side[k]), "length_m": round(float(s.length[k]))}))
    la, lo = grid.to_latlon(*s_xy)
    feats.append(civilkit.point_feature(la, lo, {"part": "Point", "name": "Substation"}))
    common.write_csv(out / "stretches.csv", ["layout", "from", "towards_substation", "turbines_behind", "length_m", "cables_side_by_side", "cable", "current_a_each", "load_pct", "loss_full_kw", "loss_year_mwh", "voltage_kv", "voltage_change_pct"], sect)
    common.write_csv(out / "cables_used.csv", ["cable", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "ampacity_a_after_derating", "turbines_it_can_carry", "price_per_m"],
                     [[c.name, round(c.r, 4), round(c.x, 4), round(c.c, 1), round(c.amps, 1), net.per_cable(c, kv, mw / b["pf"]), "" if c.price is None else c.price] for c in b["cables"]])
    files = civilkit.write_map(out, "collector", "Collector network", feats)
    images = _pictures(out, b, xy, names, way)
    limit = float(a["voltage_limit_pct"])
    cautions = [b["duration"].short] if b["duration"].short else []
    if not extra:
        cautions.append(f"No substation was given: it was put at {float(la):.5f}, {float(lo):.5f}, the point nearest to all the turbines together. The land, the ground and the grid company decide where it can stand.")
    for key, title in LAYOUTS:
        d = data[key]
        if abs(d["voltage_rise_pct"]) > limit:
            cautions.append(f"{title}: the voltage at a turbine moves by {d['voltage_rise_pct']:+.1f} % at full load, beyond the {limit:g} % you set.")
        if d["crossings"]:
            cautions.append(f"{title}: {d['crossings']} crossing(s) of cables are left.")
    places = keepout.of_the_project(a["project"]) if a.get("project") else []           # what the baseline closes: the cables do not go round it yet, so it is said
    if register_rows or places:
        from ..environment.restrictions import Turbine  # noqa: PLC0415
        drawn = [(f"The cable from {names[i]} to {names[j]}", way.path(j, i) if way else np.array([xy[j], xy[i]])) for i, j in dict.fromkeys(tuple(e) for key, _ in LAYOUTS for e in b["layouts"][key].edges)]
        met = [keepout.still_met(rows_, kind, lines, grid, size or Turbine()) for rows_ in (register_rows, places) for kind, lines in (("cables", drawn), ("substation", [("The substation", xy[:1])]))]
        cautions += [c for some in met for c in some]
        if met[2]:
            cautions.append("Cables go round the areas of a restrictions register, and not round those of the site baseline. Enter the place in the register as an area without any works, or let the cables follow the roads.")
    if data["tree"]["side_by_side"] > 1:
        cautions.append(f"The shortest tree gathers more than one cable can carry: up to {data['tree']['side_by_side']} lie side by side in one trench, where they warm each other. Take it as the least trench, not as a layout to build.")
    if not b["own"]:
        cautions.append("The cables are invented examples, worked out from the size of the conductor. Give the data of real cables before you compare costs.")
    q = b["duration"]
    first = data["branches"]
    counts: dict = {}
    for key, title in LAYOUTS:
        s = b["layouts"][key]
        for c, L, m in zip(s.cable, s.length, s.side):
            counts.setdefault(c.name, dict.fromkeys(data, 0.0))[key] += float(L * m)
    order = [c.name for c in b["cables"]]
    tables = [{"title": "Three ways to lay the cables", "head": ["Layout", "Cables into the substation", "Cable, km", "Trench, km", "Most turbines on one", "Side by side", "Crossings", "Loss at full load, %", "Loss a year, MWh", "Loss a year, %", "Voltage change, %", "Highest load of a cable, %"]
               + ([f"Cables, {cur}"] if priced else []) + ([f"Lost energy over the life, {cur} today"] if value is not None else []), "rows": rows,
               "note": "Side by side, not ranked. The shortest tree is the least trench; branches need switches where cables meet; strings are the simplest to isolate."
                       + (" Lengths follow the roads given." if roads else " Lengths are straight lines, with the extra length added." + (" Where the register closes the ground, they go round it." if way else ""))},
              {"title": "Cable by size, km", "head": ["Cable"] + [t for _, t in LAYOUTS], "rows": [[k] + [f"{counts[k][x] / 1000:.2f}" for x, _ in LAYOUTS] for k in order if k in counts]},
              {"title": "Reactive power at the substation, Mvar", "head": ["Layout", "Made by the cables", "Sent to the grid at full load", "Sent with no wind"],
               "rows": [[t, f"{data[k]['charging_mvar']:.2f}", f"{data[k]['q_full_mvar']:+.2f}", f"{data[k]['q_idle_mvar']:+.2f}"] for k, t in LAYOUTS]},
              assumptions(a, b["own"])]
    return {
        "headline": f"{n} turbines of {mw:g} MW need {first['cable_m'] / 1000:.1f} km of cable in branches or {data['strings']['cable_m'] / 1000:.1f} km in strings, losing {first['loss_year_pct']:.2f} and {data['strings']['loss_year_pct']:.2f} % of the energy a year.{typed_wind(q)}",
        "tiles": [{"k": "Turbines to a cable", "v": f"at most {b['most']}", "s": f"{mw:g} MW each at {kv:g} kV"}, {"k": "Branches", "v": f"{first['cable_m'] / 1000:.2f} km", "s": f"{first['loss_year_mwh']:,.0f} MWh lost a year"},
                  {"k": "Strings", "v": f"{data['strings']['cable_m'] / 1000:.2f} km", "s": f"{data['strings']['loss_year_mwh']:,.0f} MWh lost a year"}, {"k": "Shortest tree", "v": f"{data['tree']['trench_m'] / 1000:.2f} km", "s": "the least trench"},
                  {"k": "Load over the year", "v": f"{100 * q.capacity_factor:.0f} %", "s": q.source}],
        "tables": tables, "cautions": cautions, "images": images,
        "notes": ["Loss at full load is over the rated power, loss a year over the energy the turbines feed in. Only the cables lose here: not the turbine transformers, the substation or the line to the grid.",
                  ("Each stretch has the cable that costs least over the life, with your prices and your value of a lost MWh." if value is not None and priced else "Each stretch has the smallest cable that carries its current. Type prices in the cable table and the value of a lost MWh to weigh thicker cables against losses.")],
        "files": [{"file": files[0], "what": "The three layouts, for a GIS program (the field layout tells them apart)"}, {"file": files[1], "what": "The same for Google Earth"}, {"file": "stretches.csv", "what": "Every stretch: cable, load, loss and voltage"}, {"file": "cables_used.csv", "what": "The cable data used"}],
        "data": {"layouts": data, "most_per_cable": b["most"], "capacity_factor": q.capacity_factor, "loss_factor": q.loss_factor, "substation": {"lat": float(la), "lon": float(lo), "given": bool(extra)}, "energy_mwh": b["layouts"]["branches"].energy_mwh},
        "models_used": ["electrical:radial_flow", "electrical:collector_layouts"]}


def _pictures(out: Path, b: dict, xy: np.ndarray, names: list, way) -> list:
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    fig, axes = plt.subplots(1, 3, figsize=(13.0, 4.8), dpi=120, constrained_layout=True)
    size = [c.name for c in b["cables"]]
    tones = plt.get_cmap("viridis_r")(np.linspace(0.08, 0.98, len(size)))
    for ax, (key, title) in zip(axes, LAYOUTS):
        s = b["layouts"][key]
        for k, (i, j) in enumerate(s.edges):
            p = way.path(j, i) if way else np.array([xy[j], xy[i]])
            w = size.index(s.cable[k].name)
            ax.plot(p[:, 0] / 1000, p[:, 1] / 1000, color=tones[w], lw=1.4 + 0.6 * w)
        ax.plot(xy[1:, 0] / 1000, xy[1:, 1] / 1000, "o", ms=5, color="#222952")
        ax.plot(*(xy[0] / 1000), "s", ms=9, color="#008781")
        ax.set_title(f"{title}: {s.cable_m / 1000:.1f} km", loc="left", fontsize=10, fontweight="bold")
        ax.set_aspect("equal")
        ax.set_xlabel("km east", fontsize=8.5)
        ax.tick_params(labelsize=8)
        for e in ("top", "right"):
            ax.spines[e].set_visible(False)
    axes[0].set_ylabel("km north", fontsize=8.5)
    fig.legend([plt.Line2D([], [], color=tones[i], lw=1.4 + 0.6 * i) for i in range(len(size))], size, loc="outside lower center", ncols=len(size), fontsize=8, frameon=False)
    return [{"file": civilkit.save(fig, out / "collector.png"), "alt": "The three cable layouts side by side, thicker and darker lines for larger cables"}]


register(Tool(
    "collector_network", "Cables from the turbines to the substation", "Design",
    "The collector cables as a shortest tree, as branches and as strings: each stretch sized, with losses at full load and over the year, voltage change, reactive power and lengths, side by side.",
    [civilkit.TURBINES,
     Param("rated_mw", "Rated power of a turbine", "number", required=True, unit="MW", low=0.01, high=30),
     Param("substation_lat", "Substation, latitude", "number", low=-90, high=90, help="Leave empty to put it nearest to all the turbines together."),
     Param("substation_lon", "Substation, longitude", "number", low=-180, high=180),
     Param("cables", "Your cables", "file", help="Optional: a CSV with name, r_ohm_per_km, x_ohm_per_km, c_nf_per_km, ampacity_a, and price_per_m if you like. Without it, invented example cables are used."),
     Param("roads", "Roads to follow", "file", help="Optional: the roads.geojson of the access roads tool. The cables then run along the roads; the substation must be on one of them."),
     keepout.param("Without roads to follow, the cables go round its areas without any works."),
     Param("generation", "Hourly generation", "file", help="Optional: a layout's hourly_output_typical_year.csv, for the losses over the year. Without it the project below is used, and without a project the wind climate you type."),
     PROJECT,
     Param("weibull_a", "Wind climate, scale A", "number", default=8.0, unit="m/s", low=2, high=20, help="At hub height; used without an hourly file and without a project. The result then says that this wind belongs to no project."),
     Param("weibull_k", "Wind climate, shape k", "number", default=2.0, low=1, high=6), SCALE,
     Param("voltage_kv", "Voltage", "number", default=33.0, unit="kV", low=1, high=150),
     Param("loss_value", "Value of a lost MWh", "number", low=0, high=1e6, help="Optional, with prices in the cable table: each stretch then gets the cable that costs least over the life."),
     Param("max_per_string", "Most turbines to a cable", "integer", low=1, high=100, advanced=True, help="Empty: as many as the largest cable carries."),
     Param("power_factor", "Power factor at the turbines", "number", default=1.0, low=0.8, high=1.0, advanced=True, help="Below 1: the turbines also send reactive power."),
     Param("derating", "Share of the cable rating kept", "number", default=0.9, low=0.3, high=1.2, advanced=True),
     Param("soil_c", "Soil temperature", "number", default=25.0, unit="°C", low=0, high=50, advanced=True, help="For the example cables."),
     Param("slack_pct", "Extra length", "number", default=5.0, unit="%", low=0, high=50, advanced=True),
     Param("voltage_limit_pct", "Voltage change to warn at", "number", default=5.0, unit="%", low=0.5, high=20, advanced=True),
     Param("rated_speed_ms", "Rated wind speed of the plain power curve", "number", default=12.0, unit="m/s", low=6, high=20, advanced=True),
     Param("frequency_hz", "Grid frequency", "number", default=50.0, unit="Hz", low=16, high=60, advanced=True),
     Param("years", "Life", "number", default=25.0, unit="years", low=1, high=60, advanced=True),
     Param("return_pct", "Return you want, a year", "number", default=8.0, unit="%", low=0, high=40, advanced=True),
     Param("currency", "Currency", "text", default="USD", advanced=True)],
    run, gives="Lengths, cable sizes, losses, voltages and reactive power of three layouts, each stretch in a file, and the layouts for a GIS program.", label="Experimental", example=_example))
