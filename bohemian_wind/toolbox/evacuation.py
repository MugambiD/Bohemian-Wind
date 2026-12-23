"""Hour by hour: what a fixed line rating, a weather-following one and a grid limit let out (electrical/evacuation.py); and wind,
sun and a battery behind one connection (with the battery rule of storage.py)."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np

from ..electrical import evacuation as ev
from ..electrical import export as ex
from . import Param, Tool, ToolError, civilkit, common, register
from .demand import HOURS, MONTH_DAYS, MONTHS, _column
from .storage import dispatch, summary

MW = ("net_mw", "generation_mw", "mw")


def hourly(path, what: str) -> np.ndarray:
    v = _column(path, MW, what)
    if v.size != HOURS:
        raise ToolError(f"{Path(path).name} holds {v.size:,} hours of {what}; a year of 8,760 is needed.")
    return v


def weather(path) -> dict:
    """Columns of an hourly weather file: air_c, wind_ms (at the line) or wind_speed_hub_ms, sun_w_m2 if there is one."""
    p = Path(path)
    with p.open(newline="", encoding="utf-8-sig") as f:
        rows = [{(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(f)]
    if len(rows) != HOURS:
        raise ToolError(f"{p.name} holds {len(rows):,} hours of weather; the same 8,760 hours as the generation are needed.")
    names = {"air_c": ("air_c", "air_temperature_c", "temperature_c", "temp_c"), "wind_ms": ("wind_ms", "wind_speed_10m_ms"), "wind_speed_hub_ms": ("wind_speed_hub_ms",), "sun_w_m2": ("sun_w_m2", "ghi_w_m2", "ghi")}
    got = {}
    for key, options in names.items():
        col = next((c for c in options if c in rows[0]), None)
        if col:
            try:
                got[key] = np.array([float(r[col]) for r in rows])
            except (TypeError, ValueError):
                raise ToolError(f"{p.name}: the column {col} has an hour that is empty or not a number.") from None
            if not np.isfinite(got[key]).all() or key != "air_c" and got[key].min() < 0 or key == "air_c" and (got[key].min() < -60 or got[key].max() > 60):
                raise ToolError(f"{p.name}: the column {col} has a value that cannot be right.")
    if "air_c" not in got:
        raise ToolError(f"{p.name} needs a column air_c (air temperature, °C).")
    return got


def months(v: np.ndarray) -> list:
    e = np.cumsum((0,) + MONTH_DAYS) * 24
    return [float(v[e[m]:e[m + 1]].sum()) for m in range(12)]


def _wind_year(rng) -> tuple:
    """An invented year of wind at the hub (m/s) and of a farm's output as a share of its power."""
    h = np.arange(HOURS)
    slow = np.convolve(rng.normal(0, 1, HOURS + 47), np.ones(48) / np.sqrt(48), "valid")
    v = np.clip(8.3 + 1.3 * np.sin(2 * np.pi * (h % 24 - 15) / 24) + 1.4 * np.sin(2 * np.pi * (h / HOURS - 0.3)) + 2.4 * slow + rng.normal(0, 0.8, HOURS), 0, 28)
    return v, np.where((v < 3) | (v > 25), 0.0, np.clip((v ** 3 - 27) / (12.0 ** 3 - 27), 0, 1)) * 0.93


# ---------- the line and the weather ----------

def _rating_example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(5)
    v, share = _wind_year(rng)
    h = np.arange(HOURS)
    air = 23 + 6 * np.sin(2 * np.pi * (h % 24 - 9) / 24) + 3 * np.sin(2 * np.pi * (h / HOURS - 0.05)) + rng.normal(0, 0.7, HOURS)
    sun = np.maximum(0, 950 * np.sin(np.pi * (h % 24 - 6) / 12)) * np.where((h % 24 >= 6) & (h % 24 <= 18), 1, 0)
    (folder / "generation.csv").write_text("net_mw\n" + "".join(f"{100 * s:.3f}\n" for s in share), encoding="utf-8")
    (folder / "weather.csv").write_text("air_c,wind_speed_hub_ms,sun_w_m2\n" + "".join(f"{a:.1f},{w:.2f},{s:.0f}\n" for a, w, s in zip(air, v, sun)), encoding="utf-8")
    return {"generation": str(folder / "generation.csv"), "weather": str(folder / "weather.csv"), "voltage_kv": 66.0, "aluminium_mm2": 150.0}


def run_rating(a: dict, out: Path, log) -> dict:
    p = hourly(a["generation"], "generation")
    w = weather(a["weather"])
    kv, n, pf = float(a["voltage_kv"]), int(a["circuits"]), float(a["power_factor"])
    typed = [a.get(k) for k in ("r20_ohm_per_km", "diameter_mm")]
    if (typed[0] is None) != (typed[1] is None):
        raise ToolError("Give both the resistance and the diameter of the conductor, or neither.")
    cond = ex.Conductor("your own conductor", float(typed[0]), float(typed[1])) if typed[0] is not None else ex.acsr(float(a["aluminium_mm2"]))
    if "wind_ms" in w:
        wind, whence = w["wind_ms"], "the wind_ms column, taken as the wind at the line"
    elif "wind_speed_hub_ms" in w:
        wind = ev.at_line(w["wind_speed_hub_ms"], float(a["hub_m"]), float(a["line_m"]), float(a["shear"]))
        whence = f"the hub's wind brought down from {float(a['hub_m']):g} to {float(a['line_m']):g} m"
    else:
        raise ToolError(f"{Path(a['weather']).name} needs a column wind_ms (wind at the line) or wind_speed_hub_ms.")
    tc = float(a["conductor_c"])
    fixed = pf * float(ev.mva(cond, kv, n, float(a["hot_air_c"]), float(a["slow_wind_ms"]), tc=tc))
    follow = pf * ev.mva(cond, kv, n, w["air_c"], wind, tc=tc, sun_w_m2=w.get("sun_w_m2", np.full(HOURS, 1000.0)), angle_deg=float(a["wind_angle_deg"]))
    caps = [float(a[k]) for k in ("equipment_mw", "grid_limit_mw") if a.get(k) is not None]
    ceiling = min(caps) if caps else np.inf
    cases = {"No limit": np.inf, "Fixed rating": min(fixed, ceiling), "Rating that follows the weather": np.minimum(follow, ceiling)}
    got = {k: ev.out(p, v) for k, v in cases.items()}
    total = float(p.sum())
    F, W = got["Fixed rating"], got["Rating that follows the weather"]
    under = int((follow < fixed).sum())
    rows = [[k, f"{g['sent_mwh'] / 1000:,.2f}", f"{g['held_mwh']:,.0f}", f"{100 * g['held_mwh'] / total if total else 0:.2f}", f"{g['hours']:,}"] for k, g in got.items()]
    q = [float(np.quantile(follow, x)) for x in (0.01, 0.1, 0.5, 0.9)]
    busy = p >= 0.8 * p.max() if p.max() > 0 else np.zeros(HOURS, bool)
    common.write_csv(out / "hourly_limits.csv", ["hour_of_year", "generation_mw", "air_c", "wind_at_line_ms", "fixed_limit_mw", "weather_limit_mw", "held_back_fixed_mw", "held_back_weather_mw"],
                     [[i + 1, round(float(p[i]), 3), round(float(w["air_c"][i]), 1), round(float(wind[i]), 2), round(float(min(fixed, ceiling)), 2), round(float(min(follow[i], ceiling)), 2), round(float(F["held"][i]), 3), round(float(W["held"][i]), 3)] for i in range(HOURS)])
    fig, ax = civilkit.axes("What the line may carry against what the farm makes", "share of the year, %", "MW")
    s = np.linspace(0, 100, HOURS)
    ax.plot(s, np.sort(p)[::-1], color="#222952", lw=1.6, label="Farm")
    ax.plot(s, np.sort(np.minimum(follow, ceiling))[::-1], color="#008781", lw=1.6, label="Line, following the weather")
    ax.axhline(min(fixed, ceiling), color="#c8541a", lw=1.4, ls="--", label="Line, fixed rating")
    ax.legend(fontsize=8, frameon=False)
    image = {"file": civilkit.save(fig, out / "limits.png"), "alt": "The farm's output and the two line limits, each sorted from the highest hour to the lowest"}
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    owner = "The owner of the line."
    table = rows_table([rule_row("Hot air of the fixed rating", 40.0, "°C", "With full sun.", owner, run_value=float(a["hot_air_c"])), rule_row("Slow wind of the fixed rating", 0.6, "m/s", "Across the line.", owner, run_value=float(a["slow_wind_ms"])),
                        rule_row("Hottest conductor", 75.0, "°C", "Common for aluminium on steel; sag decides.", owner, run_value=tc), rule_row("Angle between the wind and the line", 20.0, "°", "A line has bends: the span the wind runs along decides.", "Wind direction and the route.", run_value=float(a["wind_angle_deg"])),
                        rule_row("Wind shear down to the line", 0.2, "", "Over open country with some bushes and trees.", "Measured wind at the height of the line.", run_value=float(a["shear"]))])
    cautions = [f"In {under:,} hours the weather allows less than the fixed rating: still, hot or sheltered hours. A rating that follows the weather works both ways."] if under else []
    cautions += ["The owner of the line decides its rating, from measured temperature and sag. One weather record does not hold along a route.", "The voltage, the transformers and the grid behind can bind before the line does."]
    if a.get("equipment_mw") is None:
        cautions.append("No limit was given for the equipment at the ends of the line. Breakers and transformers do not gain from the wind.")
    return {"headline": f"A fixed rating of {min(fixed, ceiling):.0f} MW holds back {F['held_mwh']:,.0f} MWh a year ({100 * F['held_mwh'] / total if total else 0:.1f} %); one that follows the weather holds back {W['held_mwh']:,.0f} MWh.",
            "tiles": [{"k": "Fixed rating", "v": f"{fixed:.0f} MW", "s": f"{float(a['hot_air_c']):g} °C, {float(a['slow_wind_ms']):g} m/s"}, {"k": "In the weather, middle hour", "v": f"{q[2]:.0f} MW", "s": f"{q[1]:.0f} MW in the worst tenth"},
                      {"k": "Held back, fixed", "v": f"{F['held_mwh']:,.0f} MWh", "s": f"in {F['hours']:,} hours"}, {"k": "Held back, weather", "v": f"{W['held_mwh']:,.0f} MWh", "s": f"in {W['hours']:,} hours"}],
            "tables": [{"title": "What gets out in a year", "head": ["Limit", "Sent, GWh", "Held back, MWh", "Held back, %", "Hours limited"], "rows": rows},
                       {"title": "The rating in the weather, MW", "head": ["Fixed", "Worst 1 % of hours", "Worst tenth", "Middle", "Best tenth", "Middle when the farm runs above 80 %"], "rows": [[f"{fixed:.0f}", *[f"{x:.0f}" for x in q], f"{np.median(follow[busy]):.0f}" if busy.any() else "–"]]},
                       {"title": "Held back by month, MWh", "head": ["Limit", *MONTHS], "rows": [[k, *[f"{x:,.0f}" for x in months(got[k]["held"])]] for k in ("Fixed rating", "Rating that follows the weather")]}, table],
            "cautions": cautions, "images": [image], "files": [{"file": "hourly_limits.csv", "what": "Every hour: output, weather, both limits and what each holds back"}],
            "notes": [f"Wind at the line: {whence}. Sun: {'from the weather file' if 'sun_w_m2' in w else '1,000 W/m² in every hour, the careful side'}.", f"Room is kept for a power factor of {pf:g}."],
            "data": {"fixed_mw": fixed, "weather_mw_quantiles": dict(zip(("p01", "p10", "p50", "p90"), q)), "ceiling_mw": None if ceiling == np.inf else ceiling, "hours_below_fixed": under, "generation_mwh": total,
                     "cases": {k: {x: g[x] for x in ("sent_mwh", "held_mwh", "hours")} for k, g in got.items()}}, "models_used": ["electrical:line_rating"]}


register(Tool(
    "line_rating", "Line limit that follows the weather", "Decide",
    "What a line lets out hour by hour with a fixed rating and with one that follows the wind and the air, and the energy held back by each.",
    [Param("generation", "Hourly generation", "file", required=True, help="8,760 hours with a column net_mw: a layout's hourly_output_typical_year.csv."),
     Param("weather", "Hourly weather", "file", required=True, help="The same 8,760 hours with air_c and wind_ms (at the line) or wind_speed_hub_ms; sun_w_m2 if you have it."),
     Param("voltage_kv", "Voltage of the line", "number", required=True, unit="kV", low=1, high=765),
     Param("aluminium_mm2", "Aluminium in each conductor", "number", default=240.0, unit="mm²", low=25, high=1000, help="For an example conductor, when the two values below are empty."),
     Param("r20_ohm_per_km", "Resistance of the conductor at 20 °C", "number", unit="Ω/km", low=0.001, high=5, help="Optional, with its diameter: your own conductor."),
     Param("diameter_mm", "Diameter of the conductor", "number", unit="mm", low=3, high=80), Param("circuits", "Circuits", "integer", default=1, low=1, high=6),
     Param("grid_limit_mw", "Limit set by the grid", "number", unit="MW", low=0, high=100000, help="Optional: no hour goes above it."),
     Param("equipment_mw", "Limit of breakers and transformers", "number", unit="MW", low=0, high=100000, help="Optional: they do not gain from the wind."),
     Param("hub_m", "Hub height", "number", default=100.0, unit="m", low=10, high=300, help="With wind_speed_hub_ms: the height of that wind."),
     Param("power_factor", "Power factor on the line", "number", default=0.95, low=0.8, high=1.0, advanced=True), Param("line_m", "Height of the line", "number", default=10.0, unit="m", low=5, high=100, advanced=True),
     Param("shear", "Wind shear down to the line", "number", default=0.2, low=0, high=0.6, advanced=True), Param("wind_angle_deg", "Angle between the wind and the line", "number", default=20.0, unit="°", low=0, high=90, advanced=True),
     Param("conductor_c", "Hottest conductor", "number", default=75.0, unit="°C", low=50, high=150, advanced=True), Param("hot_air_c", "Hot air of the fixed rating", "number", default=40.0, unit="°C", low=0, high=55, advanced=True),
     Param("slow_wind_ms", "Slow wind of the fixed rating", "number", default=0.6, unit="m/s", low=0, high=10, advanced=True)],
    run_rating, gives="The two limits hour by hour, the energy each holds back by month, and how often the weather allows less than the fixed rating.", label="Experimental", example=_rating_example))


# ---------- wind, sun and a battery behind one connection ----------

def _hybrid_example(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(8)
    _, share = _wind_year(rng)
    h = np.arange(HOURS)
    clear = np.clip(1 - rng.beta(1.2, 4.0, 365), 0.15, 1)[h // 24]
    sun = np.where((h % 24 >= 6) & (h % 24 < 18), np.sin(np.pi * (h % 24 + 0.5 - 6) / 12), 0.0) * clear * (0.95 + 0.05 * np.cos(4 * np.pi * h / HOURS))
    (folder / "wind.csv").write_text("net_mw\n" + "".join(f"{60 * s:.3f}\n" for s in share), encoding="utf-8")
    (folder / "solar.csv").write_text("net_mw\n" + "".join(f"{40 * max(0.0, s):.3f}\n" for s in sun), encoding="utf-8")
    return {"wind": str(folder / "wind.csv"), "solar": str(folder / "solar.csv"), "connection_mw": 60.0, "power_mw": 15.0, "energy_mwh": 60.0}


def run_hybrid(a: dict, out: Path, log) -> dict:
    wind, solar = hourly(a["wind"], "wind generation"), hourly(a["solar"], "solar generation")
    shift = int(round(float(a["wind_utc_offset_h"]) - float(a["solar_utc_offset_h"])))
    if shift:                                                               # the sun is moved onto the wind's clock
        solar = np.roll(solar, shift)
    limit, P, E = float(a["connection_mw"]), float(a["power_mw"]), float(a["energy_mwh"])
    if (P > 0) != (E > 0):
        raise ToolError("Give both the power and the energy of the battery, or leave both at 0.")
    rt, none = float(a["round_trip_pct"]) / 100.0, np.zeros(HOURS)
    go = lambda gen, p=0.0, e=0.0: dispatch(gen, none, limit, p, e, rt, False, True)      # noqa: E731
    both = wind + solar
    cases = {"Wind alone": (wind, go(wind)), "Sun alone": (solar, go(solar)), "Both": (both, go(both))}
    if P > 0:
        cases["Both with the battery"] = (both, go(both, P, E))
    data, rows = {}, []
    for k, (gen, r) in cases.items():
        s = summary(r, E if "battery" in k else 0.0)
        sent = r["exported"] + r["to_grid"]
        d = data[k] = {"made_mwh": float(gen.sum()), "sent_mwh": float(sent.sum()), "held_back_mwh": s["curtailed"], "battery_loss_mwh": s["lost"], "left_in_battery_mwh": r["end_mwh"] - r["start_mwh"], "from_battery_mwh": s["to_grid"],
                       "connection_used_pct": float(100 * sent.mean() / limit) if limit else 0.0, "hours_at_limit": int((sent >= limit - 1e-6).sum()), "cycles": s["cycles"]}
        rows.append([k, f"{d['made_mwh'] / 1000:,.1f}", f"{d['sent_mwh'] / 1000:,.1f}", f"{d['held_back_mwh']:,.0f}", f"{100 * d['held_back_mwh'] / d['made_mwh'] if d['made_mwh'] else 0:.1f}", f"{d['battery_loss_mwh']:,.0f}", f"{d['connection_used_pct']:.0f}", f"{d['hours_at_limit']:,}"])
    B, last = cases["Both"], list(cases)[-1]
    cut = B[1]["curtailed"]
    with np.errstate(divide="ignore", invalid="ignore"):
        by_sun = float(np.where(both > 0, cut * solar / np.where(both > 0, both, 1.0), 0.0).sum())
    flat = lambda v: v.std() < 1e-12      # noqa: E731
    together = None if flat(wind) or flat(solar) else float(np.corrcoef(wind, solar)[0, 1])
    more = []
    for f in (0.0, 0.5, 1.0, 1.5, 2.0):
        g = wind + f * solar
        s = summary(go(g, P, E), E)
        sent = s["exported"] + s["to_grid"]
        more.append([f"{f:g} x", f"{f * solar.max():,.0f}", f"{g.sum() / 1000:,.1f}", f"{sent / 1000:,.1f}", f"{s['curtailed']:,.0f}", f"{100 * s['curtailed'] / g.sum() if g.sum() else 0:.1f}"])
    r = cases[last][1]
    common.write_csv(out / "hybrid_hourly.csv", ["hour_of_year", "wind_mw", "solar_mw", "sent_directly_mw", "into_battery_mw", "out_of_battery_mw", "held_back_mw", "stored_mwh"],
                     [[i + 1] + [round(float(x[i]), 3) for x in (wind, solar, r["exported"], r["charged"], r["to_grid"], r["curtailed"], r["level"])] for i in range(HOURS)])
    fig, ax = civilkit.axes("A mean day behind the connection", "hour of the day", "MW")
    day = lambda v: v.reshape(365, 24).mean(axis=0)      # noqa: E731
    ax.stackplot(np.arange(24), day(wind), day(solar), colors=["#2a6f97", "#e0a526"], labels=["Wind", "Sun"], alpha=0.85)
    ax.plot(np.arange(24), day(r["exported"] + r["to_grid"]), color="#222952", lw=1.8, label="Sent to the grid")
    ax.axhline(limit, color="#c8541a", ls="--", lw=1.3, label="Connection")
    ax.legend(fontsize=8, frameon=False, ncols=4, loc="upper left", bbox_to_anchor=(0, 1.02))
    ax.set_ylim(0, 1.18 * max(limit, float((day(wind) + day(solar)).max())))
    image = {"file": civilkit.save(fig, out / "hybrid_day.png"), "alt": "Mean output of wind and sun through the day, what is sent to the grid, and the limit of the connection"}
    H = data[last]
    off = abs(H["made_mwh"] - H["sent_mwh"] - H["held_back_mwh"] - H["battery_loss_mwh"] - H["left_in_battery_mwh"])
    cautions = ["Whether one connection may serve wind, sun and storage, and under which rules, is for the grid company and the regulator."]
    if together is not None and together > 0.1:
        cautions.append(f"Wind and sun rise together here (correlation {together:+.2f} hour by hour): they compete for the connection.")
    if solar[np.arange(HOURS) % 24 == 0].sum() > 0.01 * solar.sum():
        cautions.append("The solar file has output at midnight on the wind's clock: check the two time zones.")
    return {"headline": f"Behind a connection of {limit:g} MW, wind and sun together send {data['Both']['sent_mwh'] / 1000:,.1f} GWh a year and hold back {data['Both']['held_back_mwh']:,.0f} MWh"
                        + (f"; a battery of {P:g} MW and {E:g} MWh brings that down to {H['held_back_mwh']:,.0f} MWh." if P > 0 else "."),
            "tiles": [{"k": k, "v": f"{d['sent_mwh'] / 1000:,.1f} GWh", "s": f"{d['held_back_mwh']:,.0f} MWh held back; connection used {d['connection_used_pct']:.0f} %"} for k, d in data.items()],
            "tables": [{"title": "Alone and together", "head": ["", "Made, GWh", "Sent, GWh", "Held back, MWh", "Held back, %", "Lost in the battery, MWh", "Connection used, %", "Hours at the limit"], "rows": rows,
                        "note": f"Of what both hold back without a battery, {by_sun:,.0f} MWh is sun and {data['Both']['held_back_mwh'] - by_sun:,.0f} MWh wind, shared hour by hour as they were made."},
                       {"title": "With more or less sun" + (", the same battery" if P > 0 else ""), "head": ["Solar file times", "Solar peak, MW", "Made, GWh", "Sent, GWh", "Held back, MWh", "Held back, %"], "rows": more}],
            "cautions": cautions, "images": [image], "files": [{"file": "hybrid_hourly.csv", "what": f"Every hour of the year: {last.lower()}"}],
            "notes": [f"Every hour balances: made = sent + held back + lost in the battery + left in it (off by {off:.6f} MWh over the year).", "The battery stores only what the connection would hold back, and sends it when there is room. No price, forecast or ageing.",
                      "The solar output is your file, as it is: this program makes no solar yield estimate." + (f" Wind and sun, hour by hour: correlation {together:+.2f}." if together is not None else "")],
            "data": {"cases": data, "held_back_sun_mwh": by_sun, "correlation": together, "more_sun": more, "off_mwh": off}, "models_used": []}


register(Tool(
    "hybrid_connection", "Wind, sun and a battery on one connection", "Decide",
    "Wind and solar output behind one connection, hour by hour, with a battery if you like: what is sent, what is held back, and how well the connection is used, alone and together.",
    [Param("wind", "Hourly wind generation", "file", required=True, help="8,760 hours with a column net_mw: a layout's hourly_output_typical_year.csv."),
     Param("solar", "Hourly solar generation", "file", required=True, help="8,760 hours with a column net_mw, from your solar design program."),
     Param("connection_mw", "Limit of the connection", "number", required=True, unit="MW", low=0.1, high=100000),
     Param("power_mw", "Battery power", "number", default=0.0, unit="MW", low=0, high=10000), Param("energy_mwh", "Battery energy", "number", default=0.0, unit="MWh", low=0, high=100000),
     Param("round_trip_pct", "Round-trip efficiency", "number", default=85.0, unit="%", low=30, high=100, advanced=True, help="A provisional starting value: use the battery maker's figure."),
     Param("wind_utc_offset_h", "Clock of the wind file, hours from UTC", "number", default=0.0, low=-12, high=14, advanced=True), Param("solar_utc_offset_h", "Clock of the solar file, hours from UTC", "number", default=0.0, low=-12, high=14, advanced=True)],
    run_hybrid, gives="Energy sent and held back for wind alone, sun alone, both, and both with the battery, other amounts of sun, and every hour in a file.", label="Experimental", example=_hybrid_example))
