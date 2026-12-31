"""The substation, its transformers and the line to the grid: several connections side by side (electrical/export.py)."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from ..electrical import ElectricalError, collector
from ..electrical import export as ex
from . import Param, Tool, ToolError, civilkit, common, register
from .collector import PROJECT, SCALE, duration_of, own_year, typed_wind
from .. import tables

COLUMNS = ("name", "voltage_kv", "length_km", "latitude", "longitude", "aluminium_mm2", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "ampacity_a", "circuits", "bundle", "spacing_m",
           "transformers", "transformer_mva", "iron_loss_kw", "load_loss_kw", "uk_pct", "limit_mw", "line_cost_per_km", "other_cost")
STUDY = (("Capacity of the grid", "Being near a line or a substation says nothing about what it can take."), ("Short circuit", "The turbines' share, and what the breakers must open."),
         ("Protection", "Settings, earthing and what happens when the line trips."), ("Stability and fault ride-through", "How farm and grid behave after a fault."),
         ("Harmonics, flicker and resonance", "Cables and reactors can meet a frequency of the converters."), ("Voltage control and the grid code", "The rules of the country for reactive power, voltage and frequency."))


def alternatives(path) -> list:
    """The connections of a CSV, one a row; empty cells are left out."""
    p = Path(path)
    rows = tables.rows(p)
    if not rows:
        raise ToolError(f"{p.name} holds no connection.")
    odd = sorted(set(rows[0]) - set(COLUMNS) - {""})
    if odd:
        raise ToolError(f"{p.name}: the column {odd[0]!r} is not known. The columns are: {', '.join(COLUMNS)}.")
    out = []
    for i, r in enumerate(rows, 1):
        d = {"name": r.get("name") or f"Connection {i}"}
        for k in COLUMNS[1:]:
            if r.get(k):
                try:
                    d[k] = float(r[k].replace(",", "."))
                except ValueError:
                    raise ToolError(f"{p.name}, {d['name']}: {k} is not a number ({r[k]!r}).") from None
        if "voltage_kv" not in d:
            raise ToolError(f"{p.name}, {d['name']}: the voltage (voltage_kv) is needed.")
        out.append(d)
    return out


def connection(d: dict, a: dict, mva: float, station: dict | None) -> tuple:
    """(the connection of one row, notes on what was worked out for it)."""
    kv, said = float(d["voltage_kv"]), []
    if d.get("length_km") is not None:
        km = float(d["length_km"])
    elif d.get("latitude") is not None and d.get("longitude") is not None:
        if station is None:
            raise ToolError(f"{d['name']}: it has a place and no length. Give the place of the substation, or type the length.")
        from ..terrain import metres_per_degree  # noqa: PLC0415
        mx, my = metres_per_degree((station["lat"] + d["latitude"]) / 2)
        km = float(np.hypot((d["longitude"] - station["lon"]) * mx, (d["latitude"] - station["lat"]) * my)) / 1000.0 * float(a["route_factor"])
    else:
        raise ToolError(f"{d['name']}: give the length of the line (length_km), or the place of the connection.")
    hz = float(a["frequency_hz"])
    typed = [d.get(k) for k in ("r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "ampacity_a")]
    if all(v is not None for v in typed):
        circuit = ex.Circuit("your own data", *(float(v) for v in typed))
        if circuit.r <= 0 or circuit.x <= 0 or circuit.c < 0 or circuit.amps <= 0:
            raise ToolError(f"{d['name']}: resistance, reactance and ampacity must be above zero.")
    elif any(v is not None for v in typed):
        raise ToolError(f"{d['name']}: give all four of r_ohm_per_km, x_ohm_per_km, c_nf_per_km and ampacity_a, or none of them.")
    else:
        circuit = ex.overhead(ex.acsr(float(d.get("aluminium_mm2") or a["aluminium_mm2"])), float(d.get("spacing_m") or ex.spacing_for(kv)), bundle=int(d.get("bundle") or 1), hz=hz,
                              air_c=float(a["hot_air_c"]), wind_ms=float(a["slow_wind_ms"]))
        said.append("example conductor")
    count = int(d.get("transformers") or a["transformers"])
    size = d.get("transformer_mva") or a.get("transformer_mva")
    size = float(size) if size else ex.rating_for(mva, count, float(a["mean_air_c"]), float(a["overload_pct"]))
    t = ex.example_transformer(size)
    if d.get("iron_loss_kw") is not None and d.get("load_loss_kw") is not None:
        t = ex.Transformer(size, float(d["iron_loss_kw"]), float(d["load_loss_kw"]), float(d.get("uk_pct") or t.uk_pct), t.i0_pct)
    else:
        said.append("example transformer losses")
        t = ex.Transformer(size, t.iron_kw, t.copper_kw, float(d.get("uk_pct") or t.uk_pct), t.i0_pct)
    return ex.Connection(d["name"], kv, km, circuit, int(d.get("circuits") or 1), t, count), said


def assumptions(a: dict) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    grid = "The connection agreement and the grid code."
    return rows_table([
        rule_row("Hot air for the rating of the line", 40.0, "°C", "With slow wind, full sun (1,000 W/m²) and a conductor at 75 °C.", "Weather measured along the route.", run_value=float(a["hot_air_c"])),
        rule_row("Slow wind for the rating of the line", 0.6, "m/s", "Across the line; common in line ratings.", "Weather measured along the route.", run_value=float(a["slow_wind_ms"])),
        rule_row("Yearly mean air at the transformers", 25.0, "°C", "Each degree over 20 °C takes 1 per cent off their rating.", "The site's own temperature.", run_value=float(a["mean_air_c"])),
        rule_row("Transformers side by side", 2, "", "One can fail and part of the farm still feeds in.", "The substation design.", run_value=int(a["transformers"])),
        rule_row("Power factor at the point of connection", 0.95, "", "Wanted both ways at full load.", grid, run_value=float(a["power_factor"])),
        rule_row("Line longer than the straight way by", 1.1, "times", "For a connection given by its place.", "The route survey.", run_value=float(a["route_factor"]))])


def _example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "connections.csv"
    f.write_text("name,voltage_kv,length_km,aluminium_mm2,circuits,transformers\nNorth substation,66,9,240,2,2\nWest substation,132,22,240,1,2\nEast substation,132,48,400,1,2\nSouth substation,220,75,400,1,2\n", encoding="utf-8")
    return {"farm_mw": 85.0, "alternatives": str(f), "collector_mvar": 0.9}


def _beside_the_layout(project: str | None) -> list:
    """What the layout itself counts beside the energy that this design brings to the grid."""
    if not project:
        return []
    from ..energy import record  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        lay = Project.open(project).result("layout")
    except ProjectError:
        return []
    return [f"The turbines feed {record.into_the_cables(lay):,.1f} GWh a year into the cables. The layout counts {float(lay['p50_gwh']):,.1f} GWh at the grid connection, {record.in_words(lay)}. "
            "Only one of the two losses counts at a time: Layout and energy holds the choice."] if lay else []


def run(a: dict, out: Path, log) -> dict:
    farm, hz, pf = float(a["farm_mw"]), float(a["frequency_hz"]), float(a["power_factor"])
    station = civilkit.pair(a, "substation", "the substation")
    if a.get("alternatives"):
        rows_in = alternatives(a["alternatives"])
    else:
        volts = [v.strip() for v in str(a.get("voltages_kv") or "").replace(";", ",").split(",") if v.strip()]
        if a.get("length_km") is None or not volts:
            raise ToolError("Give a file of connections, or the length of the line and one or more voltages.")
        try:
            rows_in = [{"name": f"{float(v):g} kV", "voltage_kv": float(v), "length_km": float(a["length_km"])} for v in volts]
        except ValueError:
            raise ToolError(f"The voltages must be numbers with commas between them, not {a['voltages_kv']!r}.") from None
    for r in rows_in:
        if not 1.0 <= r["voltage_kv"] <= 765.0:
            raise ToolError(f"{r['name']}: a voltage of {r['voltage_kv']:g} kV is outside 1 to 765 kV.")
    names = [r["name"] for r in rows_in]
    if len(set(names)) != len(names):
        raise ToolError("Two connections have the same name.")
    dur = duration_of(a, farm)
    cables, of_project = a.get("collector_loss_pct"), own_year(a)
    dur.share = dur.share * (1.0 - float(cables or 0.0) / 100.0)                    # what is left of it at the busbar of the substation
    q_idle, own = float(a["collector_mvar"]), farm * float(np.tan(np.arccos(float(a["turbine_pf"]))))
    allowed = ex.temperature_factor(float(a["mean_air_c"])) * (1 + float(a["overload_pct"]) / 100.0)
    value, lf, cur = a.get("loss_value"), collector.life(float(a["years"]), float(a["return_pct"])), str(a.get("currency") or "USD")[:8]
    data, cautions, examples = {}, [dur.short] if dur.short else [], set()
    for r in rows_in:
        try:
            c, said = connection(r, a, farm / pf, station)
            examples |= set(said)
            cap, stop = ex.most_power(c, farm, allowed, pf, q_idle, hz)
            if r.get("limit_mw") is not None and r["limit_mw"] < cap:
                cap, stop = float(r["limit_mw"]), "the limit you typed"
            full = c.solve(cap, q_idle, hz)
            y = ex.year(c, farm, dur, 0.0, q_idle, hz, cap)
            need = ex.reactive_need(c, cap, pf, q_idle, own * cap / farm, hz)
            lim = ex.limits(c.circuit, c.km, c.kv, c.circuits, hz, float(a["voltage_limit_pct"]))
        except ElectricalError as e:
            raise ToolError(f"{r['name']}: {e}") from None
        lost = y["line_mwh"] + y["copper_mwh"] + y["iron_mwh"]
        cost = None if r.get("line_cost_per_km") is None and r.get("other_cost") is None else c.km * float(r.get("line_cost_per_km") or 0.0) + float(r.get("other_cost") or 0.0)
        one_out = min(1.0, (c.count - 1) * c.transformer.mva * allowed / farm)
        data[c.name] = {"kv": c.kv, "km": c.km, "circuits": c.circuits, "line": c.circuit.__dict__, "transformers": c.count, "transformer": c.transformer.__dict__, "carries_mw": cap, "stopped_by": stop, **lim, **y, "lost_mwh": lost,
                        "loss_full_mw": float(cap - full["p"][0]), "loss_full_pct": float(100 * (cap - full["p"][0]) / cap) if cap else 0.0, "loss_year_pct": 100 * lost / max(y["made_mwh"] - y["held_back_mwh"], 1e-9),
                        "voltage_rise_pct": float(100 * (full["v_line_pu"][0] - 1)), "line_load": float(full["amps"][0] / c.circuit.amps), "transformer_load": float(full["transformer_load"][0]), "one_out": one_out,
                        "reactive": need, "cost": cost, "loss_value_today": None if value is None else (lost + y["held_back_mwh"]) * float(value) * lf}
        d = data[c.name]
        if stop:
            cautions.append(f"{c.name}: {stop} carries {cap:.0f} of {farm:g} MW. {y['held_back_mwh']:,.0f} MWh a year would be held back.")
        if abs(d["voltage_rise_pct"]) > float(a["voltage_limit_pct"]):
            cautions.append(f"{c.name}: the voltage at the substation stands {d['voltage_rise_pct']:+.1f} % off that of the grid at full load.")
        if lim["angle_mw"] < farm:
            cautions.append(f"{c.name}: at this length the angle across the line passes 30° at {lim['angle_mw']:.0f} MW. Stability needs a study before anything else.")
    n = lambda v, k=0: f"{v:,.{k}f}"      # noqa: E731
    main = [[k, f"{d['kv']:g}", n(d["km"], 1), d["circuits"], f"{d['transformers']} x {d['transformer']['mva']:g}", n(d["carries_mw"]), n(d["loss_full_pct"], 2), n(d["lost_mwh"]), n(d["loss_year_pct"], 2), n(d["delivered_mwh"] / 1000, 1), f"{d['voltage_rise_pct']:+.1f}"]
            + ([("–" if d["cost"] is None else n(d["cost"]))] if any(x["cost"] is not None for x in data.values()) else []) + ([n(d["loss_value_today"])] if value is not None else []) for k, d in data.items()]
    limits = [[k, n(d["thermal_mva"]), n(d["sil_mw"]), "over 4 x the rating" if d["voltage_mw"] == np.inf else n(d["voltage_mw"]), "no limit" if d["angle_mw"] == np.inf else n(d["angle_mw"]), f"{100 * d['line_load']:.0f}", f"{100 * d['transformer_load']:.0f}", f"{100 * d['one_out']:.0f}"] for k, d in data.items()]
    react = [[k, f"{d['reactive']['q_full']:+.1f}", f"{d['reactive']['q_none']:+.1f}", f"±{d['reactive']['want']:.1f}", f"{d['reactive']['give']:+.1f}", f"{d['reactive']['take']:+.1f}", f"{d['reactive']['idle']:+.1f}", n(d["reactive"]["short_give"], 1), n(d["reactive"]["short_take"], 1)]
             for k, d in data.items()]
    parts = [[k, n(d["line_mwh"]), n(d["copper_mwh"]), n(d["iron_mwh"]), n(d["held_back_mwh"])] for k, d in data.items()]
    common.write_csv(out / "connections.csv", ["connection", "voltage_kv", "length_km", "circuits", "r_ohm_per_km", "x_ohm_per_km", "c_nf_per_km", "ampacity_a", "transformers", "transformer_mva", "iron_loss_kw", "load_loss_kw", "carries_mw", "stopped_by", "thermal_mva", "natural_load_mw",
                                              "voltage_limit_mw", "angle_30_mw", "loss_full_mw", "line_loss_mwh", "transformer_load_loss_mwh", "transformer_iron_loss_mwh", "held_back_mwh", "delivered_mwh", "voltage_change_pct", "q_full_mvar", "q_no_wind_mvar", "add_to_give_mvar",
                                              "add_to_take_mvar", "cost"],
                     [[k, d["kv"], round(d["km"], 2), d["circuits"], round(d["line"]["r"], 4), round(d["line"]["x"], 4), round(d["line"]["c"], 2), round(d["line"]["amps"]), d["transformers"], d["transformer"]["mva"], round(d["transformer"]["iron_kw"], 1), round(d["transformer"]["copper_kw"], 1),
                       round(d["carries_mw"], 2), d["stopped_by"], round(d["thermal_mva"], 1), round(d["sil_mw"], 1), "" if d["voltage_mw"] == np.inf else round(d["voltage_mw"], 1), "" if d["angle_mw"] == np.inf else round(d["angle_mw"], 1), round(d["loss_full_mw"], 3), round(d["line_mwh"], 1),
                       round(d["copper_mwh"], 1), round(d["iron_mwh"], 1), round(d["held_back_mwh"], 1), round(d["delivered_mwh"], 1), round(d["voltage_rise_pct"], 2), round(d["reactive"]["q_full"], 2), round(d["reactive"]["q_none"], 2), round(d["reactive"]["give"], 2), round(d["reactive"]["take"], 2),
                       "" if d["cost"] is None else round(d["cost"], 2)] for k, d in data.items()])
    fig, ax = civilkit.axes("Energy lost between the collector and the grid", "MWh a year", "", size=(8.6, 1.3 + 0.55 * len(data)))
    left = np.zeros(len(data))
    for part, colour, label in (("line_mwh", "#2a6f97", "Line"), ("copper_mwh", "#c8541a", "Transformers under load"), ("iron_mwh", "#8d949c", "Transformers, iron")):
        v = np.array([d[part] for d in data.values()])
        ax.barh(list(data), v, left=left, color=colour, label=label, height=0.6)
        left += v
    ax.invert_yaxis()
    ax.legend(fontsize=8, frameon=False, loc="lower right", bbox_to_anchor=(1.0, 1.0), ncols=3)
    ax.set_title(ax.get_title(loc="left"), loc="left", fontsize=10, fontweight="bold", pad=22)
    image = {"file": civilkit.save(fig, out / "losses.png"), "alt": "Bars of the yearly energy lost in the line and the transformers of each connection"}
    if examples:
        cautions.append(f"Worked out by the program and no product: {' and '.join(sorted(examples))}. Type the data of the real line and transformers when you have them.")
    cautions.append("Nothing here says that the grid can take this power. Ask the grid company before you compare costs.")
    first, last = min(data.values(), key=lambda d: d["loss_year_pct"]), max(data.values(), key=lambda d: d["loss_year_pct"])
    tables = [{"title": "The connections side by side", "head": ["Connection", "kV", "Line, km", "Circuits", "Transformers, MVA", "Carries, MW", "Loss at full load, %", "Lost a year, MWh", "Loss a year, %", "Delivered, GWh a year", "Voltage change, %"]
               + ([f"Your costs, {cur}"] if any(d["cost"] is not None for d in data.values()) else []) + ([f"Lost energy over the life, {cur} today"] if value is not None else []), "rows": main,
               "note": "In the order you gave, not ranked. Carries: within the rating of the line and of the transformers in this air, with room for the reactive power wanted" + (", and your limit." if any("limit_mw" in r for r in rows_in) else ".")},
              {"title": "Where the energy is lost, MWh a year", "head": ["Connection", "Line", "Transformers under load", "Transformers, iron", "Held back"], "rows": parts},
              {"title": "What caps the line, MW", "head": ["Connection", "By heat, MVA", "Natural load", f"Voltage moved {float(a['voltage_limit_pct']):g} %", "Angle of 30°", "Line used, %", "Transformers used, %", "Farm left with one transformer out, %"], "rows": limits,
               "note": "Short lines are capped by heat, longer ones by voltage and then by the angle. The angle is a stand-in for stability, which only a grid study can settle."},
              {"title": "Reactive power, Mvar", "head": ["Connection", "Reaches the grid at full load", "With no wind", f"Wanted for a power factor of {pf:g}", "Add at the busbar to give it", "Add to take it", "Add with no wind for none", "Short of giving", "Short of taking"], "rows": react,
               "note": f"Turbines at unity in the first two columns. Plus gives reactive power (capacitors), minus takes it (reactors). Short: what is left after the turbines give or take what a power factor of {float(a['turbine_pf']):g} allows them."},
              {"title": "What only a grid study can say", "head": ["Point", "Why"], "rows": [list(r) for r in STUDY]}, assumptions(a)]
    return {"headline": (f"{len(data)} connections for {farm:g} MW lose between {first['loss_year_pct']:.1f} and {last['loss_year_pct']:.1f} % of the energy a year." if len(data) > 1 else
            f"{next(iter(data))}: {first['delivered_mwh'] / 1000:,.1f} GWh a year reach the grid and {first['loss_year_pct']:.1f} % is lost on the way.") + typed_wind(dur),
            "tiles": [{"k": k, "v": f"{d['delivered_mwh'] / 1000:,.1f} GWh", "s": f"a year; {d['loss_year_pct']:.1f} % lost, {d['km']:.0f} km at {d['kv']:g} kV"} for k, d in list(data.items())[:5]],
            "tables": tables, "cautions": cautions, "images": [image],
            "notes": [(f"The energy is what reaches the busbar of the substation: {float(cables):.2f} % is lost in the cables before it, as given." if cables is not None else
                       "The energy is taken as what reaches the busbar of the substation. No loss in the cables before it was given, so none is taken off: the tool Cables from the turbines to the substation works it out."),
                      f"Load over the year: {100 * dur.capacity_factor:.0f} % ({dur.source}).", *_beside_the_layout(of_project)],
            "files": [{"file": "connections.csv", "what": "Every connection with its data and results"}],
            "data": {"connections": data, "farm_mw": farm, "capacity_factor": dur.capacity_factor, "collector_loss_pct": cables}, "models_used": ["electrical:radial_flow", "electrical:grid_connection"]}


register(Tool(
    "grid_connection", "Substation and line to the grid", "Decide",
    "Connections side by side: transformers, line, what each can carry, losses and energy delivered over the year, voltage, and the reactive power to add. No ranking, and no grid study.",
    [Param("farm_mw", "Power of the wind farm", "number", required=True, unit="MW", low=0.1, high=5000),
     Param("alternatives", "Connections to compare", "file", help="Optional: a CSV, one connection a row. Needed: name, voltage_kv, and length_km or latitude and longitude. If you like: " + ", ".join(COLUMNS[5:]) + "."),
     Param("length_km", "Or the length of the line", "number", unit="km", low=0, high=600, help="Without a file: one length, at each voltage below."),
     Param("voltages_kv", "Voltages to compare", "text", default="66, 132", help="kV, with commas between them. Used without a file."),
     Param("aluminium_mm2", "Aluminium in each conductor", "number", default=240.0, unit="mm²", low=25, high=1000, help="For the example conductor, when none is given in the file."),
     Param("generation", "Hourly generation", "file", help="Optional: a layout's hourly_output_typical_year.csv. Without it the project below is used, and without a project the wind climate you type."),
     PROJECT,
     Param("weibull_a", "Wind climate, scale A", "number", default=8.0, unit="m/s", low=2, high=20, help="At hub height; used without an hourly file and without a project. The result then says that this wind belongs to no project."),
     Param("weibull_k", "Wind climate, shape k", "number", default=2.0, low=1, high=6), SCALE,
     Param("power_factor", "Power factor wanted at the connection", "number", default=0.95, low=0.8, high=1.0),
     Param("turbine_pf", "Power factor the turbines can hold", "number", default=1.0, low=0.8, high=1.0, help="1: they give no reactive power. 0.95 is common; the maker says."),
     Param("collector_loss_pct", "Energy lost in the cables before the substation", "number", unit="%", low=0, high=30, help="From the tool Cables from the turbines to the substation. In a project it is filled in from its newest run."),
     Param("collector_mvar", "Reactive power the collector cables make", "number", default=0.0, unit="Mvar", low=0, high=200, help="From the collector network tool."),
     Param("transformers", "Transformers side by side", "integer", default=2, low=1, high=8),
     Param("transformer_mva", "Rating of each transformer", "number", unit="MVA", low=0.5, high=1000, help="Empty: the smallest common size that carries the farm."),
     Param("loss_value", "Value of a lost MWh", "number", low=0, high=1e6, help="Optional: puts the lost energy beside your costs."),
     Param("substation_lat", "Substation, latitude", "number", low=-90, high=90, advanced=True, help="For connections given by their place."),
     Param("substation_lon", "Substation, longitude", "number", low=-180, high=180, advanced=True),
     Param("route_factor", "Line longer than the straight way by", "number", default=1.1, unit="times", low=1, high=3, advanced=True),
     Param("mean_air_c", "Yearly mean air at the transformers", "number", default=25.0, unit="°C", low=-20, high=45, advanced=True),
     Param("overload_pct", "Overload allowed on the transformers", "number", default=0.0, unit="%", low=0, high=50, advanced=True),
     Param("hot_air_c", "Hot air for the rating of the line", "number", default=40.0, unit="°C", low=0, high=55, advanced=True),
     Param("slow_wind_ms", "Slow wind for the rating of the line", "number", default=0.6, unit="m/s", low=0, high=10, advanced=True),
     Param("voltage_limit_pct", "Voltage change to warn at", "number", default=5.0, unit="%", low=0.5, high=20, advanced=True),
     Param("rated_speed_ms", "Rated wind speed of the plain power curve", "number", default=12.0, unit="m/s", low=6, high=20, advanced=True),
     Param("frequency_hz", "Grid frequency", "number", default=50.0, unit="Hz", low=16, high=60, advanced=True),
     Param("years", "Life", "number", default=25.0, unit="years", low=1, high=60, advanced=True),
     Param("return_pct", "Return you want, a year", "number", default=8.0, unit="%", low=0, high=40, advanced=True),
     Param("currency", "Currency", "text", default="USD", advanced=True)],
    run, gives="What each connection carries, loses and delivers, its voltage and reactive power, your costs, and what only a grid study can say.", label="Experimental", example=_example))
