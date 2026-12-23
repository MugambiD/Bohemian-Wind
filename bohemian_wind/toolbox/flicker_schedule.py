"""Shadow flicker from several farms at windows that face one way, and a calendar of stops that keeps every home within your limits."""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

import numpy as np

from . import Param, Tool, ToolError, common, places, register
from .screening import HOMES, TERRAIN, TURBINES, _HUB, _MAP, _ROTOR, _maps

MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _example(folder: Path) -> dict:
    """Three turbines, one of a neighbour and four homes to the west and east: invented, on flat ground."""
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0 = -5.0, 35.0
    at = lambda east, north: f"{lat0 + north / 110_575.0:.6f},{lon0 + east / 110_900.0:.6f}"      # noqa: E731
    write = lambda name, text: (folder / name).write_text(text, encoding="utf-8")                  # noqa: E731
    write("turbines.csv", "name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{at(0, 500 * i)}\n" for i in range(3)))
    write("neighbours.csv", f"name,latitude,longitude,farm,hub_m,rotor_m\nN01,{at(-1500, 600)},West farm,90,110\n")
    write("homes.csv", "name,latitude,longitude,facing\n" + "".join(f"{n},{at(e, m)},{f}\n" for n, e, m, f in [("Home A", -700, 300, ""), ("Home B", 800, 700, ""), ("Home C", -900, 1150, "90"), ("Home D", -650, 850, "270")]))
    write("wind_rose.csv", "direction_deg,frequency,running\n" + "".join(f"{d},{f},0.85\n" for d, f in zip(range(0, 360, 30), (2, 6, 16, 24, 20, 12, 7, 4, 3, 2, 2, 2))))
    return {**{k: str(folder / f"{k}.csv") for k in ("turbines", "neighbours", "homes")}, "rose": str(folder / "wind_rose.csv"), "sunshine": "0.65", "mean_output_kw": 1500.0, "utc_offset_h": 3.0, "terrain": "flat", "year": 2027}


def _expected(a: dict, n: int) -> tuple:
    """(what flicker's expected case wants or None, in words)"""
    if not a.get("rose") and not a.get("sunshine"):
        return None, ""
    sun = None
    if a.get("sunshine"):
        try:
            sun = [float(x) for x in str(a["sunshine"]).replace(";", ",").split(",") if x.strip()]
        except ValueError:
            sun = []
        if len(sun) not in (1, 12) or min(sun) < 0 or max(sun) > 1:
            raise ToolError("The share of daylight with sun is one figure from 0 to 1, or twelve, January first, with commas between them.")
    centres, freq, run = np.arange(0, 360, 30.0), np.ones(12), np.ones(12)
    if a.get("rose"):
        with open(a["rose"], encoding="utf-8-sig", newline="") as fh:
            rows = [{(k or "").strip().lower(): v for k, v in r.items()} for r in csv.DictReader(fh)]
        try:
            centres, freq = (np.array([float(r[k]) for r in rows]) for k in ("direction_deg", "frequency"))
            run = np.array([float(r.get("running") or 1.0) for r in rows])
        except (KeyError, TypeError, ValueError):
            raise ToolError(f"{Path(a['rose']).name} needs the columns direction_deg and frequency, and if known running (the share of the time the turbine turns, 0 to 1).") from None
        if not 4 <= len(centres) <= 32 or freq.min() < 0 or freq.sum() <= 0 or run.min() < 0 or run.max() > 1:
            raise ToolError(f"{Path(a['rose']).name}: 4 to 32 directions, frequencies of nought or more, and running from 0 to 1.")
    words = (f"sun for {'the share of daylight you gave' if sun else 'all of the daylight (no share given)'}; the rotor stands across the wind of {'your wind rose' if a.get('rose') else 'every direction alike (no wind rose given)'}")
    return {"centres": centres, "freq": freq, "run": np.tile(run, (n, 1)), "sunshine": sun}, words


def _chart(s, h: int, stopped, turbs: list, own, home: str, path: Path) -> None:
    """The shadows of one home: the day of the year across, the clock up, stops drawn over what is left."""
    from .. import maps  # noqa: PLC0415
    plt, t = maps.plt, maps.THEMES["light"]
    plt.rcParams.update({"font.family": maps._font(), "font.size": 9})                 # noqa: SLF001
    fig = plt.figure(figsize=(9, 4.6), dpi=150, facecolor=t["plane"])
    ax = fig.add_axes([0.075, 0.13, 0.9, 0.70], facecolor=t["surface"])
    clock = (s.local - s.local.astype("datetime64[D]")).astype("timedelta64[m]").astype(int) / 60.0
    x = (s.local.astype("datetime64[D]") - s.days[0]).astype(int)
    first, last = np.full(len(s.days), np.nan), np.full(len(s.days), np.nan)
    np.fmin.at(first, s.day, clock)
    np.fmax.at(last, s.day, clock)
    d = (s.days - s.days[0]).astype(int)
    ax.fill_between(d, first, last, color=t["line"], alpha=0.45, lw=0, label="Sun more than 3° up")
    cut = np.zeros(len(s.t), bool)
    for j, idx in s.hits[h].items():
        cut[idx] |= stopped[j, idx]
    still = s.minutes(h, stopped)
    theirs = s.minutes(h, None, only=~own)
    for on, colour, name in ((cut & ~still, t["home"], "Taken away by the stops"), (still & ~theirs, t["mast"], "Shadow that stays"), (still & theirs, t["ink"], "Shadow of a neighbour, stays")):
        if on.any():
            ax.plot(x[on], clock[on], ls="none", marker="s", ms=2.3, mew=0, color=colour, label=name)
    ax.set_xlim(0, len(s.days))
    marks = [int((np.datetime64(f"{str(s.days[len(s.days) // 2])[:4]}-{m:02d}-01") - s.days[0]).astype(int)) for m in range(1, 13)]
    ax.set_xticks(marks, MONTHS)
    ax.set_ylim(np.floor(np.nanmin(first)) - 0.5, np.ceil(np.nanmax(last)) + 0.5)
    ax.yaxis.set_major_formatter(lambda v, _: f"{int(v):02d}:00")
    ax.set_ylabel("Clock at the site", color=t["ink2"])
    ax.tick_params(colors=t["muted"], labelsize=8, length=3, width=0.6)
    for sp in ax.spines.values():
        sp.set_color(t["line"])
    fig.text(0.075, 0.945, f"Shadow flicker at {home}, worst case", color=t["ink"], fontsize=12, fontweight="bold", va="center")
    ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=4, frameon=False, fontsize=8, labelcolor=t["ink2"], markerscale=3, borderaxespad=0.2)
    fig.text(0.075, 0.03, maps.FOOT, color=t["muted"], fontsize=7, va="center")
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)


def run(a: dict, out: Path, log) -> dict:
    from ..environment import flicker_plan as fp  # noqa: PLC0415
    turbs = places.turbines(a["turbines"], a.get("neighbours"), a["hub_m"], a["rotor_m"])
    homes = places.read(a["homes"], "H", "homes")
    for h in homes:
        h["facing"], h["eye_m"] = places.number(h, "facing", 0, 360), places.number(h, "window_m", 0.5, 100)
    grid, turbs, homes = places.on_the_ground(turbs, homes, a["terrain"], log)
    flat = a["terrain"] == "flat"
    hills = bool(a["terrain_hides"]) and not flat
    own = np.array([t["own"] for t in turbs])
    year = int(a["year"] or date.today().year + 1)
    ex, ex_words = _expected(a, len(turbs))
    log(f"Following the sun through {year} at {len(homes):,} homes ...")
    try:
        s = fp.shadows(grid, turbs, homes, year, offset_h=a["utc_offset_h"], zone=a["time_zone"], blade_width_m=a["blade_width_m"], hills=hills, expected=ex)
    except ValueError as e:
        raise ToolError(str(e)) from e
    H_max, D_max = float(a["limit_hours_year"]), float(a["limit_min_day"])
    r = fp.stops(s, own, H_max, D_max)
    guard = int(a["guard_min"])
    cal = fp.calendar(s, r["stopped"], guard)
    names = [t["name"] for t in turbs]
    rows = []
    for i, h in enumerate(homes):
        on, left = s.minutes(i), s.minutes(i, r["stopped"])
        by = sorted(((float(len(k)) * s.step_min / 60.0, j) for j, k in s.hits[i].items()), reverse=True)
        rows.append({"name": h["name"], "lat": h["lat"], "lon": h["lon"], "x": h["x"], "y": h["y"], "facing": h["facing"], "hours_per_year": float(on.sum() * s.step_min / 60.0), "max_minutes_per_day": float(s.per_day(on).max(initial=0)),
                     "days": int((s.per_day(on) > 0).sum()), "neighbours_hours": float(s.minutes(i, None, only=~own).sum() * s.step_min / 60.0), "expected_hours": s.expected[i] if s.expected else None,
                     "after_hours": float(left.sum() * s.step_min / 60.0), "after_max_minutes": float(s.per_day(left).max(initial=0)), "over_limit": r["over_before"][i], "kept": r["kept"][i], "turbines": [names[j] for _, j in by], "i": i})
    rows.sort(key=lambda q: -q["hours_per_year"])
    over, still = sum(q["over_limit"] for q in rows), [q["name"] for q in rows if not q["kept"]]
    minutes = sum(q["minutes"] for q in cal)
    n_own = int(own.sum())
    share = 100.0 * minutes / (n_own * 60.0 * 24.0 * (366 if year % 4 == 0 else 365))
    kw = a["mean_output_kw"]
    mwh = minutes / 60.0 * kw / 1000.0 if kw else None
    sensor = None
    if ex and ex["sunshine"] is not None:
        sun = np.broadcast_to(np.asarray(ex["sunshine"], dtype=float), (12,))
        sensor = sum(q["minutes"] * float(sun[int(str(q["start"])[5:7]) - 1]) for q in cal) / 60.0
    clock = lambda v: str(v.astype("datetime64[m]"))[11:16]      # noqa: E731
    common.write_csv(out / "flicker_at_homes.csv", ["home", "latitude", "longitude", "window_faces_deg", "hours_per_year_worst_case", "max_minutes_per_day", "days_with_flicker", "of_which_neighbours_alone_hours", "expected_hours_per_year", "over_limit",
                                                    "hours_with_the_stops", "max_minutes_with_the_stops", "within_with_the_stops", "turbines"],
                     [[q["name"], q["lat"], q["lon"], "" if q["facing"] is None else q["facing"], round(q["hours_per_year"], 2), round(q["max_minutes_per_day"]), q["days"], round(q["neighbours_hours"], 2), "" if q["expected_hours"] is None else round(q["expected_hours"], 2),
                       "yes" if q["over_limit"] else "no", round(q["after_hours"], 2), round(q["after_max_minutes"]), "yes" if q["kept"] else "no", " ".join(q["turbines"])] for q in rows])
    files = [{"file": "flicker_at_homes.csv", "what": "Every home with its hours, before and with the stops"}]
    if cal:
        common.write_csv(out / "stop_calendar.csv", ["turbine", "date", "stop", "run_again", "minutes", "stop_utc", "run_again_utc"],
                         [[names[q["turbine"]], str(q["start"])[:10], clock(q["start"]), clock(q["end"]), q["minutes"], str(q["start_utc"]) + "Z", str(q["end_utc"]) + "Z"] for q in cal])
        (out / "stop_calendar.ics").write_text(fp.ics(cal, names, f"Shadow flicker, stops for {year}"), encoding="utf-8", newline="")
        files += [{"file": "stop_calendar.csv", "what": "Every stop: turbine, date, clock times"}, {"file": "stop_calendar.ics", "what": "The same for a calendar program"}]
    images = []
    if a["map"]:
        images = _maps("flicker", out, grid, turbs, rows, rotor_m=max(t["rotor_m"] for t in turbs), subtitle=f"{len(turbs)} turbines of {len({t['farm'] for t in turbs})} farms, year {year}; worst case")
        if rows and rows[0]["hours_per_year"] > 0:
            _chart(s, rows[0]["i"], r["stopped"], turbs, own, rows[0]["name"], out / "shadow_calendar.png")
            images.append({"file": "shadow_calendar.png", "alt": f"When {rows[0]['name']} is in shadow, by day and hour, and what the stops take away"})
        files += [{"file": i["file"], "what": "The map" if i["file"].startswith("flicker") else "The shadows of the home with most of them, through the year"} for i in images]
    by_month = []
    for j in sorted({q["turbine"] for q in cal}):
        mine = [q for q in cal if q["turbine"] == j]
        for m in range(1, 13):
            k = [q for q in mine if int(str(q["start"])[5:7]) == m]
            if k:
                by_month.append([names[j], MONTHS[m - 1], len({str(q["start"])[:10] for q in k}), f"{sum(q['minutes'] for q in k) / 60:.1f}", clock_range(k, clock)])
    offset = round(grid.lon0 / 15.0) if a["utc_offset_h"] is None else a["utc_offset_h"]
    zone_words = a["time_zone"] or f"UTC{offset:+g} h"
    cautions = [c for c in (
        f"The clock times are at {zone_words}, the zone of the site's longitude, which may not be the clock of the country. Give the hours from UTC." if a["utc_offset_h"] is None and not a["time_zone"] and cal else "",
        f"Still over a limit with every stop your own turbines can make: {', '.join(still[:6])}. The shadow of a neighbour is in it. Your own turbines are stopped so far that they add nothing there." if still else "",
        "Worst case: the sun always shines, the rotor always turns and faces the sun, and no tree, wall, building or curtain is in between. The stops are worked out on that.",
        "The stops come out of a screening. A turbine's shadow module, with a light sensor, is set by its maker.") if c]
    where = f"up to {fp.blade_reach_m(a['blade_width_m']):,.0f} m, where a blade {a['blade_width_m']:g} m wide covers a fifth of the sun" if a["blade_width_m"] else "up to ten rotor diameters"
    has_nb = bool((~own).any())
    stop_text = f" Stopping turbines for {minutes / 60:,.0f} turbine-hours a year ({share:.2f} % of the time) brings {'all' if not still else f'all but {len(still)}'} within." if over else ""
    return {
        "headline": f"{over} of {len(rows)} homes over {H_max:g} hours a year or {D_max:g} minutes a day in the worst case." + stop_text,
        "tiles": [{"k": "Homes over a limit", "v": str(over), "s": f"of {len(rows)}"}, {"k": "Most hours a year", "v": f"{rows[0]['hours_per_year']:.1f} h", "s": f"{rows[0]['name']}, worst case"},
                  {"k": "Over with the stops", "v": str(len(still)), "s": f"{len(cal):,} stops in {year}"}, {"k": "Time stopped", "v": f"{minutes / 60:,.1f} h", "s": f"{share:.2f} % of the time of {n_own} turbines"}]
        + ([{"k": "Energy the stops cost", "v": f"{mwh:,.1f} MWh", "s": f"at {kw:g} kW, your figure"}] if mwh is not None else []),
        "tables": [{"title": "Homes, most hours first", "head": ["Home", "Window faces", "Hours a year", "Most minutes in a day", "Days"] + (["Neighbours alone, h"] if has_nb else []) + (["Expected hours"] if ex else []) + ["Over a limit", "With the stops, h", "Most minutes", "Turbines"],
                    "rows": [[q["name"], "every side" if q["facing"] is None else f"{q['facing']:.0f}°", f"{q['hours_per_year']:.1f}", f"{q['max_minutes_per_day']:.0f}", q["days"]] + ([f"{q['neighbours_hours']:.1f}"] if has_nb else [])
                             + ([f"{q['expected_hours']:.1f}"] if ex else []) + ["yes" if q["over_limit"] else "no", f"{q['after_hours']:.1f}", f"{q['after_max_minutes']:.0f}", " ".join(q["turbines"])] for q in rows[:200]],
                    "note": f"Shadows count {where}, with the sun at least 3° up" + (", and hills can hide it." if hills else "; hills are ignored.")}]
        + ([{"title": "The stops, by turbine and month", "head": ["Turbine", "Month", "Days", "Hours", f"Between ({zone_words})"], "rows": by_month, "note": f"Every stop with its date is in stop_calendar.csv. {guard} minutes are added before and after each shadow."}] if cal else []),
        "cautions": cautions,
        "notes": [f"Limits: {H_max:g} hours a year and {D_max:g} minutes a day, worst case. These are your figures; 30 and 30 are what the World Bank Group's wind guideline of August 2015 recommends. Check the current rule."]
        + ([f"Expected hours: {ex_words}. Sun, wind direction and running are taken as independent. The limits and stops go by the worst case."] if ex else [])
        + ([f"With a light sensor the turbines would stand only when the sun shines: about {sensor:,.0f} hours instead of {minutes / 60:,.0f}."] if sensor is not None and cal else [])
        + ["A window without a direction is taken as a glass house, open to every side. Trees and buildings are left out."],
        "files": files, "images": images, "models_used": ["flicker:astronomical"],
        "data": {"year": year, "over_limit": over, "over_with_the_stops": len(still), "stops": len(cal), "stop_hours": minutes / 60.0, "stop_share_pct": share, "energy_mwh": mwh, "stop_hours_with_a_light_sensor": sensor,
                 "homes": [{k: q[k] for k in ("name", "hours_per_year", "max_minutes_per_day", "neighbours_hours", "expected_hours", "after_hours", "after_max_minutes", "over_limit", "kept", "turbines")} for q in rows[:500]]}}


def clock_range(rows: list, clock) -> str:
    """Earliest stop to latest start again; mornings and evenings apart."""
    parts = []
    for early in (True, False):
        k = [q for q in rows if (clock(q["start"]) < "12:00") == early]
        if k:
            parts.append(f"{min(clock(q['start']) for q in k)} to {max(clock(q['end']) for q in k)}")
    return ", ".join(parts)


register(Tool(
    "flicker_schedule", "Shadow flicker stops and neighbours", "Design",
    "Shadow flicker with neighbouring farms added and windows that face one way, the hours to expect, and a calendar of stops, by turbine, date and clock time, that keeps every home within your limits.",
    [TURBINES, HOMES, _HUB, _ROTOR, places.NEIGHBOURS,
     Param("limit_hours_year", "Limit, hours a year", "number", default=30.0, low=0, high=500), Param("limit_min_day", "Limit, minutes a day", "number", default=30.0, low=0, high=600),
     Param("utc_offset_h", "Clock of the site, hours from UTC", "number", low=-12, high=14, help="East Africa is 3. Empty: from the longitude, which may not be the clock of the country."),
     Param("time_zone", "Or its time zone by name", "text", advanced=True, help="Such as Europe/Berlin, where the clock changes in summer."),
     Param("year", "Year", "integer", low=1950, high=2099, advanced=True, help="Default: next year."), TERRAIN,
     Param("terrain_hides", "Hills can hide the sun", "bool", default=False, help="Needs terrain heights."),
     Param("blade_width_m", "Mean width of the blade", "number", unit="m", low=0.3, high=8, advanced=True, help="Shadows then count as far as the blade covers a fifth of the sun. Empty: ten rotor diameters."),
     Param("guard_min", "Minutes added before and after each shadow", "integer", default=2, unit="min", low=0, high=30, advanced=True, help="The sun is a disc and takes about a minute to go behind the blade tip, and a rotor needs time to stop."),
     Param("sunshine", "Share of daylight with sun", "text", help="One figure from 0 to 1, or twelve for the months, with commas. For the hours to expect."),
     Param("rose", "Wind rose", "file", help="CSV: direction_deg, frequency, and running (share of the time the turbine turns, 0 to 1). For the hours to expect."),
     Param("mean_output_kw", "Mean output of a turbine while it runs", "number", unit="kW", low=0, high=30000, help="Your figure, for the energy the stops cost."), _MAP],
    run, gives="Each home's hours before and with the stops, a calendar of stops as a table and for a calendar program, the time and energy they cost, a map and a picture of the year.", label="Experimental", example=_example))
