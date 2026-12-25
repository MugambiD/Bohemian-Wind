"""A timetable of stops for wildlife, from rules you type, and the time and energy it takes from the farm's hourly output."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from . import Param, Tool, ToolError, common, register, remark
from .demand import MONTHS
from .. import tables
from ..environment import baseline_study as bs

NAMES = {"mw": ("after_wake_mw", "net_mw", "gross_mw", "generation_mw", "mw"), "ws": ("wind_speed_hub_ms", "wind_speed_ms", "wind_speed", "ws"), "temp": ("temperature_c", "temp_c", "temperature"),
         "rain": ("rain_mm", "rain_mm_h", "precipitation_mm", "rain"), "time": ("time_logger", "time", "timestamp", "datetime", "time_utc")}


def _example(folder: Path) -> dict:
    """A year of hours at an invented place, with wind, temperature and output, and two invented rules."""
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(8)
    h = np.arange(8760)
    ws = np.clip(7.2 + 1.6 * np.sin(2 * np.pi * (h % 24 - 14) / 24) + 1.2 * np.sin(2 * np.pi * h / 8760) + 2.3 * np.convolve(rng.normal(0, 1, 8760 + 11), np.ones(12) / 12 ** 0.5, "valid"), 0, 24)
    temp = 21 + 6 * np.sin(2 * np.pi * (h % 24 - 9) / 24) + 2 * np.cos(2 * np.pi * h / 8760) + rng.normal(0, 1, 8760)
    mw = 50 * np.clip((ws ** 3 - 27) / (12 ** 3 - 27), 0, 1)
    t = pd.date_range("2027-01-01", periods=8760, freq="h")
    f = folder / "hourly_output.csv"
    pd.DataFrame({"month": t.month, "day": t.day, "hour": t.hour, "after_wake_mw": mw.round(3), "wind_speed_hub_ms": ws.round(2), "temperature_c": temp.round(1)}).to_csv(f, index=False)
    r = folder / "rules.csv"
    r.write_text("name,months,from,to,wind_below,temp_above,rain_below,turbines_pct\nInvented night rule,10-4,sunset-0.5,sunrise,5.5,12,,100\nInvented evening rule,3-5,sunset,sunset+2,7,,,40\n", encoding="utf-8")
    return {"generation": str(f), "rules": str(r), "latitude": -5.0, "longitude": 35.0, "utc_offset_h": 3.0, "year": 2027}


def _series(path, year: int) -> dict:
    p = Path(path)
    try:
        df = pd.read_csv(tables.source(p), encoding="utf-8-sig")
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise ToolError(f"{p.name} could not be read as a table: {e}") from e
    df.columns = [str(c).strip().lower() for c in df.columns]
    col = {k: next((n for n in v if n in df.columns), None) for k, v in NAMES.items()}
    if col["mw"] is None:
        raise ToolError(f"{p.name} has no column named {', '.join(NAMES['mw'])}: the output of the farm in MW is needed.")
    num = lambda k: None if col[k] is None else pd.to_numeric(df[col[k]], errors="coerce").to_numpy(dtype=float)      # noqa: E731
    if col["time"]:
        t = tables.times(df[col["time"]], p.name)
        if t.isna().any():
            raise ToolError(f"{p.name} has a time that could not be read in the column {col['time']}.")
        t = t.to_numpy().astype("datetime64[s]")
    elif {"month", "day", "hour"} <= set(df.columns):
        try:
            t = pd.to_datetime(pd.DataFrame({"year": year, "month": df["month"], "day": df["day"]})).to_numpy().astype("datetime64[s]") + (df["hour"].to_numpy(dtype=float) * 3600).astype("timedelta64[s]")
        except ValueError as e:
            raise ToolError(f"{p.name}: the month, day and hour of a row are no date in {year} ({e}).") from e
    elif len(df) == 8760:
        t = np.datetime64(f"{year}-01-01T00:00:00") + np.arange(8760) * np.timedelta64(3600, "s")
        if year % 4 == 0:
            t[t >= np.datetime64(f"{year}-02-29")] += np.timedelta64(86400, "s")
    else:
        raise ToolError(f"{p.name} needs a time: the columns month, day and hour, a column time, or 8,760 rows from 1 January 00:00.")
    gap = np.diff(t).astype(float)
    if len(t) < 2 or (gap <= 0).any():
        raise ToolError(f"{p.name}: the times do not go forward from row to row.")
    mw = num("mw")
    if not np.isfinite(mw).any() or np.nanmin(mw) < 0:
        raise ToolError(f"{p.name} has a negative output, or none at all, in {col['mw']}.")
    empty = int((~np.isfinite(mw)).sum())
    if empty:
        remark(f"{empty:,} of the {len(mw):,} rows of {p.name} hold no output. Every energy here is of the other rows: no gap was filled.")
    return {"t": t, "step_h": float(np.median(gap)) / 3600.0, "mw": mw, "ws": num("ws"), "temp": num("temp"), "rain": num("rain"), "column": col["mw"]}


def run(a: dict, out: Path, log) -> dict:
    from ..environment import wildlife as wl  # noqa: PLC0415
    try:
        if a.get("rules"):
            rules = wl.read_rules(a["rules"])
        else:
            rules = [wl.rule("Your rule", a["months"], a["start"], a["end"], a["wind_below"], a["temp_above"], a["rain_below"], a["turbines_pct"])]
    except wl.RuleError as e:
        raise ToolError(str(e)) from e
    year = int(a["year"] or date.today().year + 1)
    s = _series(a["generation"], year)
    lat, lon, off = float(a["latitude"]), float(a["longitude"]), float(a["utc_offset_h"])
    year = int(str(s["t"][0])[:4])
    utc = s["t"] - np.timedelta64(int(round(off * 3600)), "s")
    step = s["step_h"]
    shares, blind = [], []
    try:
        for r in rules:
            x, b = wl.share(r, utc, step, lat, lon, off, s["ws"], s["temp"], s["rain"])
            shares.append(x)
            blind.append(int(b.sum()))
    except wl.RuleError as e:
        raise ToolError(str(e)) from e
    both = wl.together(shares)
    mw = np.nan_to_num(s["mw"])
    whole = float(mw.sum() * step)
    if whole <= 0:
        raise ToolError("The series holds no energy.")
    lost = lambda x: float((mw * x).sum() * step)      # noqa: E731
    hours = lambda x: float(x.sum() * step)            # noqa: E731
    a_year = 8766.0 / (len(s["t"]) * step)
    month = s["t"].astype("datetime64[M]").astype("int64") % 12
    total, h_all = lost(both), hours(both)
    only = [total - (lost(wl.together(shares[:k] + shares[k + 1:])) if len(shares) > 1 else 0.0) for k in range(len(shares))]
    # the clock of each rule, on the 15th of every month
    clock = []
    show = lambda v: "–" if np.isnat(v) else str((v + np.timedelta64(int(round(off * 3600)) + 30, "s")).astype("datetime64[m]"))[11:16]      # noqa: E731
    mid = np.array([np.datetime64(f"{year}-{m:02d}-15") for m in range(1, 13)])
    rise, sets = wl.sun_times(mid, lat, lon, off)
    for m in range(12):
        row = [MONTHS[m], show(rise[m]), show(sets[m])]
        for r in rules:
            if r.months and m + 1 not in r.months:
                row.append("–")
            elif r.start is None:
                row.append("all day")
            else:
                w = wl.windows(r, mid[m:m + 1], lat, lon, off)
                row.append(f"{show(w[0][0])} to {show(w[1][0])}")
        clock.append(row)
    common.write_csv(out / "stops_by_record.csv", ["time", "output_mw", "share_stopped", "lost_mw", "output_left_mw"] + [f"share_{i + 1}" for i in range(len(rules))],
                     [[str(t).replace("T", " ")[:16], "" if not np.isfinite(v) else round(float(v), 4), round(float(x), 4), round(float(m * x), 4), round(float(m * (1 - x)), 4)] + [round(float(q[i]), 4) for q in shares]
                      for i, (t, v, m, x) in enumerate(zip(s["t"], s["mw"], mw, both))])
    orders = [o for r in rules for o in wl.clock_orders(r, lat, lon, off, year)]
    common.write_csv(out / "curtailment_orders_by_clock_hour.csv", list(orders[0]) if orders else ["name"], [list(o.values()) for o in orders])
    by_month = [[MONTHS[m], f"{hours(both[month == m]):,.0f}", f"{lost(np.where(month == m, both, 0)):,.1f}", f"{100 * lost(np.where(month == m, both, 0)) / max(float(mw[month == m].sum() * step), 1e-9):.2f}"] for m in range(12) if (month == m).any()]
    words = lambda r: ", ".join(x for x in (  # noqa: E731
        f"months {' '.join(map(str, r.months))}" if r.months else "", "" if r.start is None else f"{say(r.start)} to {say(r.end)}", "" if r.wind_below is None else f"wind below {r.wind_below:g} m/s",
        "" if r.temp_above is None else f"warmer than {r.temp_above:g} °C", "" if r.rain_below is None else f"rain below {r.rain_below:g} mm an hour", "" if r.turbines_pct == 100 else f"{r.turbines_pct:g} % of the turbines") if x)
    cautions = [c for c in (
        "The file has no rain: the condition on rain was left out, so the turbines stand more often than the rule asks." if s["rain"] is None and any(r.rain_below is not None for r in rules) else "",
        f"In {max(blind):,} records a value a rule needs is missing: the condition was taken as met." if any(blind) else "",
        f"The series covers {len(s['t']) * step / 24:,.0f} days, not a year: the figures for a year scale it up." if abs(a_year - 1) > 0.01 else "",
        f"The output used is {s['column']}, from which other losses may still have to be taken." if s["column"] in ("after_wake_mw", "gross_mw") else "") if c]
    return {
        "headline": f"The rules stop the farm for {h_all * a_year:,.0f} hours a year ({100 * h_all / (len(s['t']) * step):.1f} % of the time) and take {100 * total / whole:.2f} % of its energy.",
        "tiles": [{"k": "Energy lost", "v": f"{100 * total / whole:.2f} %", "s": f"{total * a_year:,.0f} MWh a year"}, {"k": "Time stopped", "v": f"{h_all * a_year:,.0f} h", "s": f"{100 * h_all / (len(s['t']) * step):.1f} % of the time"},
                  {"k": "Rules", "v": str(len(rules)), "s": "yours"}],
        "tables": [{"title": "What each rule takes", "head": ["Rule", "When it holds", "Hours", f"{bs.BY}, MWh", "%", f"{bs.ONLY}, MWh", "%"],
                    "rows": [[r.name, words(r), f"{hours(x):,.0f}", f"{lost(x):,.0f}", f"{100 * lost(x) / whole:.2f}", f"{y:,.0f}", f"{100 * y / whole:.2f}"] for r, x, y in zip(rules, shares, only)]
                    + ([[bs.ALL, "where two hold, the one that stops more", f"{h_all:,.0f}", f"{total:,.0f}", f"{100 * total / whole:.2f}", "", ""]] if len(rules) > 1 else []),
                    "note": "Hours are farm hours: an hour with 40 % of the turbines stopped counts 0.4." + (" " + THREE if len(rules) > 1 else "")},
                   {"title": f"The clock on the 15th of each month (UTC{off:+g} h)", "head": ["Month", "Sunrise", "Sunset"] + [r.name for r in rules], "rows": clock},
                   {"title": "By month", "head": ["Month", "Hours stopped", "Energy lost, MWh", "% of the month"], "rows": by_month}],
        "cautions": cautions,
        "notes": ["The figures in the rules are yours. The program makes no statement about what they do for any animal: that is for an ecologist.",
                  "Sunset and sunrise are for a level horizon. A window that crosses midnight belongs to the month it begins in. An hour in which the sun sets counts for the part after sunset.",
                  "curtailment_orders_by_clock_hour.csv holds the same rules by whole hours, widened to hold every minute, for a table of losses that knows no sunset. It takes a little more."],
        "files": [{"file": "stops_by_record.csv", "what": "Every record with the share stopped and the output left"}, {"file": "curtailment_orders_by_clock_hour.csv", "what": "The rules by month and clock hour, for a loss table"}],
        "data": {"lost_pct": 100 * total / whole, "lost_mwh_a_year": total * a_year, "hours_a_year": h_all * a_year, "rules": [{"name": r.name, "hours": hours(x), "lost_mwh": lost(x), "lost_pct": 100 * lost(x) / whole, "records_with_a_value_missing": b} for r, x, b in zip(rules, shares, blind)]},
        "models_used": []}


THREE = (f"“{bs.BY}” is what a rule would take if it were the only one. “{bs.ONLY}” is what comes back when it alone is taken out. Where two rules hold in the same hour, the figures “{bs.BY}” add up to more than "
         f"“{bs.ALL}” and the figures “{bs.ONLY}” to less.")


def say(m: tuple) -> str:
    kind, v = m
    if kind == "clock":
        return f"{int(v):02d}:{int(round(v % 1 * 60)):02d}"
    return kind if not v else f"{abs(v):g} h {'after' if v > 0 else 'before'} {kind}"


register(Tool(
    "wildlife_stops", "Stops for wildlife: time and energy", "Design",
    "A timetable of stops from rules you type (months, hours round sunset and sunrise, low wind, warm air, no rain) and the share of the time and energy it takes, hour by hour.",
    [Param("generation", "Hourly output", "file", required=True, help="A layout's hourly_output_typical_year.csv, or a table with an output in MW, wind speed and temperature, and month, day, hour or time."),
     Param("latitude", "Latitude", "number", required=True, low=-66, high=66), Param("longitude", "Longitude", "number", required=True, low=-180, high=180),
     Param("utc_offset_h", "Clock of the output, hours from UTC", "number", required=True, low=-12, high=14, help="East Africa is 3."),
     Param("rules", "Rules", "file", help="CSV: name, months, from, to, wind_below, temp_above, rain_below, turbines_pct. Empty: one rule from the figures below."),
     Param("months", "Months", "text", help="Such as 4-10, or 11-2 over the turn of the year. Empty: all."),
     Param("start", "From", "text", default="sunset", help="sunset, sunset-0.5 (half an hour before), sunrise+1 or a time such as 18:30."), Param("end", "To", "text", default="sunrise"),
     Param("wind_below", "Wind at the hub below", "number", unit="m/s", low=0, high=40, help="From your ecologist or the authority: the program suggests no figure."),
     Param("temp_above", "Air warmer than", "number", unit="°C", low=-40, high=50), Param("rain_below", "Rain below", "number", unit="mm/h", low=0, high=200, help="Used only when the file has a column rain_mm."),
     Param("turbines_pct", "Share of the turbines that stop", "number", default=100.0, unit="%", low=0, high=100),
     Param("year", "Year for the sun", "integer", low=1950, high=2099, advanced=True, help="When the file has no year. Default: next year.")],
    run, gives="Hours and energy lost by rule and month, the clock times through the year, every record with what is left, and the rules in the form a loss table reads.", label="Experimental", example=_example))
