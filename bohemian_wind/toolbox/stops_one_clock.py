"""Every stop and quiet mode the project holds, for wildlife, shadow flicker and noise, on one clock: what each takes, and all of them counted once."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from . import Param, Tool, ToolError, common, file_mark, register, remark
from .demand import MONTHS
from .. import tables
from ..environment import baseline_study as bs

LENGTHS = (12.0, 4.0, 8.0)                       # hours of day, evening and night when nobody says
ENERGY = ("net_p50_mwh", "net_mwh", "energy_mwh", "net_gwh", "energy_gwh")
FLICKER_MIN = 1.0


def _example(folder: Path) -> dict:
    """Six invented turbines, with a run of each of the three tools on them."""
    from . import get, run as run_tool  # noqa: PLC0415
    quiet = lambda m: None                                          # noqa: E731, ARG005
    folder.mkdir(parents=True, exist_ok=True)
    wild, noise = get("wildlife_stops").example(folder / "in wildlife"), get("noise_receptors").example(folder / "in noise")
    t = folder / "turbines.csv"
    rows = tables.rows(noise["turbines"])
    t.write_text("name,latitude,longitude,net_p50_mwh\n" + "".join(f"{r['name']},{r['latitude']},{r['longitude']},{17000 - 150 * i}\n" for i, r in enumerate(rows)), encoding="utf-8")
    homes = {"turbines": str(t), "homes": noise["homes"], "terrain": "flat", "map": False}
    run_tool("wildlife_stops", wild, out=folder / "wildlife", log=quiet)
    run_tool("flicker_schedule", {**homes, "utc_offset_h": 3.0, "year": 2027}, out=folder / "flicker", log=quiet)
    run_tool("noise_receptors", {**noise, **homes}, out=folder / "noise", log=quiet)
    return {"generation": wild["generation"], "turbines": str(t), **{f"{k}_run": str(folder / k / "run.json") for k in ("wildlife", "flicker", "noise")}}


def _record(path, tool: str, title: str) -> dict:
    p = Path(path)
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise ToolError(f"{p.name} is not the record of a run ({e}). Give the run.json of the tool {title}.") from e
    if not isinstance(rec, dict) or rec.get("tool") != tool:
        raise ToolError(f"{p.name} is not a run of the tool {title}.")
    return {**rec, "here": p.parent}


def _same_place(rec: dict, turbines: str, names: list) -> str:
    """Why a run cannot be used with these turbines, or ""."""
    from .. import standing  # noqa: PLC0415
    kept = ((rec.get(standing.KEPT_AS) or {}).get("given") or {}).get("turbines")
    if kept and kept == standing.mark(standing.places_of(turbines)):      # the same places, whatever else stands in the file of the turbines
        return ""
    was = (rec.get("input_files") or {}).get("turbines") or {}
    if was.get("sha256") and was["sha256"] == file_mark(Path(turbines))["sha256"]:
        return ""
    p = Path(str((rec.get("inputs") or {}).get("turbines") or ""))
    if not p.is_file() or file_mark(p).get("sha256") != was.get("sha256"):
        return "it was worked out for other turbine positions: run it again"
    a, b = ({q["name"]: (round(q["lat"], 6), round(q["lon"], 6)) for q in common.latlon_points(str(f), "T", "turbines")} for f in (p, turbines))
    return "" if all(a.get(n) == b.get(n) for n in names) else "it was worked out for other turbine positions: run it again"


def _weights(path) -> tuple:
    """(turbine names, each one's part of the farm's output, whether the file says their energy)"""
    pts, more = common.points_and_fields(path, "T", "turbines")
    names, e = [p["name"] for p in pts], []
    for m in more:
        v = next((m[k] for k in ENERGY if m.get(k) not in (None, "")), None)
        try:
            e.append(float(str(v).replace(",", ".")))
        except ValueError:
            e.append(np.nan)
    e = np.array(e)
    known = bool(np.isfinite(e).all() and (e >= 0).all() and e.sum() > 0)
    return names, e / e.sum() if known else np.full(len(names), 1.0 / len(names)), known


def _say(m: tuple | None) -> str:
    from .wildlife_stops import say  # noqa: PLC0415
    return "" if m is None else say(m)


def _when(r) -> str:
    from ..environment import wildlife as wl  # noqa: PLC0415
    return ", ".join(x for x in (
        wl.months_text(r.months) if r.months else "", f"{r.dates[0][1]}.{r.dates[0][0]}. to {r.dates[1][1]}.{r.dates[1][0]}." if r.dates else "", "" if r.start is None else f"{_say(r.start)} to {_say(r.end)}",
        "" if r.wind_below is None else f"wind below {r.wind_below:g} m/s", "" if r.temp_above is None else f"warmer than {r.temp_above:g} °C", "" if r.rain_below is None else f"rain below {r.rain_below:g} mm an hour",
        "" if r.turbines_pct == 100 else f"{r.turbines_pct:g} % of the turbines") if x)


def of_register(rows: list) -> tuple:
    """(the operating rules of a register that can be put on a clock, [the ID, name and reason of those that cannot])."""
    from ..environment import restrictions as R, wildlife as wl  # noqa: PLC0415
    good, not_ = [], []
    for r in rows:
        if r["confidential"]:
            r = {**r, "name": R.QUIET}
        if r["limit"] != "operating" or r["status"] == "superseded" or not R.holds_for(r, "turbines"):
            continue
        ok, why = R.how(r)
        if ok and r["event"]:
            ok, why = False, "it waits for something that is detected: enter its hours as a rule of your own"
        if ok:
            try:
                x = wl.rule(f"{r['name']} ({r['id']})", r["months"], r["hour_from"], r["hour_to"], r["wind_below"], r["temp_above"], r["rain_below"]) if (
                    r["months"] or r["hour_from"] or r["wind_below"] is not None or r["temp_above"] is not None or r["rain_below"] is not None) else wl.Rule(f"{r['name']} ({r['id']})")
            except wl.RuleError as e:
                ok, why = False, str(e)
            else:
                if r["dates"]:
                    a, b = r["dates"].split(" to ")
                    x = wl.Rule(**{**x.__dict__, "dates": tuple(tuple(int(v) for v in q.split("-")) for q in (a, b))})
                good.append((r["id"], x))
        if not ok:
            not_.append((r["id"], r["name"], why))
    return good, not_


def _noise(rec: dict, c, names: list, day_from: float, missing: list) -> object | None:
    """The share each turbine gives up in the plan of quiet modes, as a function of its number."""
    from ..environment import one_clock as oc, receptors as rc  # noqa: PLC0415
    from .noise_receptors import _limits  # noqa: PLC0415
    a, plan = rec["inputs"], rec["here"] / "mode_plan.csv"
    if not plan.is_file():
        if (rec["result"].get("data") or {}).get("over_limit"):
            missing.append(("noise", "the run looked for no quieter modes"))
        return None                                               # every home is within its limit: no turbine is told anything
    rows = tables.rows(plan)
    full = {}
    if a.get("modes") and Path(a["modes"]).is_file() and file_mark(Path(a["modes"]))["sha256"] == ((rec.get("input_files") or {}).get("modes") or {}).get("sha256"):
        table = rc.read_modes(a["modes"], "none" if a.get("weighting") == "not weighted" else "A")
        from . import places  # noqa: PLC0415
        for t in places.turbines(a["turbines"], None, a["hub_m"], a["rotor_m"]) if Path(a["turbines"]).is_file() else []:
            full[t["name"]] = next((table[k] for k in (t["type"], t["farm"].lower(), "") if k in table), None)
    levels = tables.rows(rec["here"] / "levels_by_wind_speed.csv")
    speeds = sorted({float(q["wind_speed"]) for q in levels if q.get("wind_speed") not in (None, "")})
    share, lacking = {}, set()
    for q in rows:
        ws = float(q["wind_speed"]) if q.get("wind_speed") not in (None, "") else None
        if q["mode"] == rc.STOP:
            v = 1.0
        else:
            m = full.get(q["turbine"])
            kw = None if m is None or m.kw is None else float(m.at(ws)[1][0])
            if not kw or q.get("power_given_up_kw") in (None, ""):
                lacking.add(q["turbine"])
                continue
            v = min(1.0, max(0.0, float(q["power_given_up_kw"]) / kw))
        share[q["turbine"], oc.PERIODS.index(q["time_of_day"]), 0 if ws is None else speeds.index(ws)] = v
    if lacking:
        missing.append(("noise", f"the plan tells {len(lacking)} turbine{'s' if len(lacking) != 1 else ''} a quieter mode without its output: give the output of every mode (power_kw) in the table of modes. Only its stops are counted"))
    if not share:
        return None
    lengths = tuple(_limits(a, rc)[2][p] for p in rc.PERIODS)
    if speeds and c.more["ws"] is None:
        missing.append(("noise", "the plan goes by the wind speed, and the hourly output has none"))
        return None
    p, v = oc.period_of(c, day_from, lengths), oc.nearest_speed(c.more["ws"], speeds) if speeds else np.zeros(len(c.t), np.int16)
    P = np.zeros((len(names), 3, max(len(speeds), 1) + 1), np.float32)
    for (t, k, j), x in share.items():
        P[names.index(t), k, j] = x
    P[:, :, -1] = P[:, :, :-1].max(axis=2)                       # a wind speed that is not known counts against the output
    return lambda i: P[i, p, v]


def run(a: dict, out: Path, log) -> dict:
    from ..environment import one_clock as oc, wildlife as wl  # noqa: PLC0415
    from . import keepout  # noqa: PLC0415
    from .wildlife_stops import _series  # noqa: PLC0415
    names, part, known = _weights(a["turbines"])
    missing: list = []
    runs = {}
    for k, tool, title in (("wildlife", "wildlife_stops", "Stops for wildlife: time and energy"), ("flicker", "flicker_schedule", "Shadow flicker stops and neighbours"), ("noise", "noise_receptors", "Noise limits, neighbours and quiet modes")):
        if not a.get(f"{k}_run"):
            missing.append((k, f"the project holds no run of {title}"))
            continue
        rec = _record(a[f"{k}_run"], tool, title)
        why = _same_place(rec, a["turbines"], names) if k != "wildlife" else ""
        if why:
            missing.append((k, why))
        else:
            runs[k] = rec
    if not a.get("generation"):
        raise ToolError("There is no hourly output of the farm, so there is no figure. Run Layout and energy, or give a table with an output in MW and a time.")
    said = (runs.get("wildlife") or {}).get("inputs") or {}
    pick = lambda key, *more: next((v for v in (a.get(key), said.get(key), *more) if v is not None), None)      # noqa: E731
    pts = common.latlon_points(a["turbines"], "T", "turbines")
    lat0, lon0 = common.centre_of(pts)
    flick = (runs.get("flicker") or {}).get("inputs") or {}
    lat, lon, off = float(pick("latitude", lat0)), float(pick("longitude", lon0)), pick("utc_offset_h", flick.get("utc_offset_h"))
    if off is None:
        off = float(round(lon / 15.0))
        remark(f"Nobody gave the clock of the output: UTC{off:+g} h was taken from the longitude, which may not be the clock of the country. Give the hours from UTC.")
    off = float(off)
    year = int(pick("year") or flick.get("year") or 2027)
    s = _series(a["generation"], year)
    book, not_worked = of_register(keepout.kept_clear({"restrictions": a.get("restrictions")})[1]) if a.get("restrictions") else ([], [])
    rules_w = []
    if "wildlife" in runs:
        try:
            if said.get("rules"):
                if not Path(said["rules"]).is_file():
                    raise ToolError(f"The rules of the run of Stops for wildlife are no longer there ({Path(said['rules']).name}). Run it again.")
                rules_w = wl.read_rules(said["rules"])
                if file_mark(Path(said["rules"]))["sha256"] != ((runs["wildlife"].get("input_files") or {}).get("rules") or {}).get("sha256"):
                    remark(f"{Path(said['rules']).name} has changed since the run of Stops for wildlife: the rules are taken as the file stands now.")
            else:
                rules_w = [wl.rule("Your rule", *(said.get(k) for k in ("months", "start", "end", "wind_below", "temp_above", "rain_below")), said.get("turbines_pct", 100.0))]
        except wl.RuleError as e:
            raise ToolError(str(e)) from e
    calendar = []
    if "flicker" in runs:
        f = runs["flicker"]["here"] / "stop_calendar.csv"
        calendar = tables.rows(f) if f.is_file() else []
        if not calendar and (runs["flicker"]["result"].get("data") or {}).get("stops"):
            missing.append(("flicker", "its calendar of stops is no longer there: run it again"))
    finest = min([s["step_h"] * 60.0] + ([float(wl.PIECE_MIN)] if rules_w or book else []) + ([FLICKER_MIN] if calendar else []))
    c = oc.clock(s["t"], s["mw"], s["step_h"], finest, ws=s["ws"], temp=s["temp"], rain=s["rain"])
    log(f"{len(names)} turbines on one clock, in steps of {c.step_h * 60:g} minutes ...")
    rules, blind = [], 0
    try:
        for key, r, kind in [("", r, "wildlife") for r in rules_w] + [(k, r, "register") for k, r in book]:
            x, b = wl.share(r, c.t - np.timedelta64(int(round(off * 3600)), "s"), c.step_h, lat, lon, off, c.more["ws"], c.more["temp"], c.more["rain"])
            blind = max(blind, int(b.reshape(-1, c.pieces).any(axis=1).sum()))
            rules.append(oc.Rule(r.name, kind, x, key, _when(r)))
    except wl.RuleError as e:
        raise ToolError(str(e)) from e
    if calendar:
        strange = sorted({q["turbine"] for q in calendar} - set(names))
        if strange:
            raise ToolError(f"The calendar of flicker stops names turbines that are not in {Path(a['turbines']).name}: {', '.join(strange[:5])}.")
        day = lambda v: np.array([np.datetime64(q[v].rstrip("Z")) for q in calendar if q["turbine"] == n], dtype="datetime64[s]") + np.timedelta64(int(round(off * 3600)), "s")      # noqa: E731
        got = {}
        for n in {q["turbine"] for q in calendar}:
            got[names.index(n)] = oc.stops(c, day("stop_utc"), day("run_again_utc"))
        rules.append(oc.Rule("Shadow flicker: the calendar of stops", "flicker", got.get, "", f"{len(calendar):,} stops of {len(got)} turbines"))
    if "noise" in runs:
        g = _noise(runs["noise"], c, names, float(a["day_from"]), missing)
        if g is not None:
            rules.append(oc.Rule("Noise: the plan of quiet modes", "noise", g, "", "by time of day and wind speed"))
    if not rules:
        raise ToolError("There is nothing to put on the clock. " + "; ".join(f"{oc.KINDS[k]}: {why}" for k, why in missing) + ".")
    r = oc.count(c, names, part, rules)
    whole, a_year = r["whole_mwh"], 8766.0 / (len(s["t"]) * s["step_h"])
    if whole <= 0:
        raise ToolError("The series holds no energy.")
    pct = lambda v: 100.0 * v / whole      # noqa: E731
    cells = lambda q: [f"{q['hours'] * a_year:,.0f}", f"{q['by_itself_mwh'] * a_year:,.0f}", f"{pct(q['by_itself_mwh']):.2f}", f"{q['only_mwh'] * a_year:,.0f}", f"{pct(q['only_mwh']):.2f}"]      # noqa: E731
    head = ["Turbine-hours", f"{bs.BY}, MWh", "%", f"{bs.ONLY}, MWh", "%"]
    all_row = [f"{r['all_hours'] * a_year:,.0f}", f"{r['all_mwh'] * a_year:,.0f}", f"{pct(r['all_mwh']):.2f}", "", ""]
    mw = np.nan_to_num(s["mw"])
    share, step = r["share"], s["step_h"]
    month = s["t"].astype("datetime64[M]").astype("int64") % 12
    by_month = [[MONTHS[m], f"{float((mw * share)[month == m].sum() * step):,.1f}", f"{100 * float((mw * share)[month == m].sum()) / max(float(mw[month == m].sum()), 1e-9):.2f}"] for m in range(12) if (month == m).any()]
    common.write_csv(out / "all_stops_by_record.csv", ["time", "output_mw", "share_lost", "lost_mwh", "output_left_mw"],
                     [[str(t).replace("T", " ")[:16], "" if not np.isfinite(v) else round(float(v), 4), round(float(x), 5), round(float(m * x * step), 5), round(float(m * (1 - x)), 4)] for t, v, m, x in zip(s["t"], s["mw"], mw, share)])
    common.write_csv(out / "three_figures.csv", ["rule", "kind", "id", "when", "turbine_hours_a_year", "by_itself_mwh_a_year", "by_itself_pct", "only_this_one_mwh_a_year", "only_this_one_pct"],
                     [[q["name"], oc.KINDS[q["kind"]], q["key"], q["when"], round(q["hours"] * a_year, 1), round(q["by_itself_mwh"] * a_year, 2), round(pct(q["by_itself_mwh"]), 4), round(q["only_mwh"] * a_year, 2), round(pct(q["only_mwh"]), 4)] for q in r["rules"]]
                     + [["All together", "", "", "", round(r["all_hours"] * a_year, 1), round(r["all_mwh"] * a_year, 2), round(pct(r["all_mwh"]), 4), "", ""]])
    added = sum(q["by_itself_mwh"] for q in r["rules"])
    many = len(rules) > 1
    cautions = [x for x in (
        "Not counted: " + "; ".join(f"{oc.KINDS[k].lower()} ({why})" for k, why in missing) + "." if missing else "",
        "Recorded in the register, not checked by the program: " + "; ".join(f"{n} ({i}): {why}" for i, n, why in not_worked) + "." if not_worked else "",
        "" if known else "The file of the turbines gives no energy: every turbine was given the same part of the farm's output.",
        f"In {blind:,} records a value a rule needs is missing: the condition was taken as met." if blind else "",
        f"The series covers {len(s['t']) * step / 24:,.0f} days, not a year: the figures for a year scale it up." if abs(a_year - 1) > 0.01 else "",
        "A rule for a part of the turbines is spread over all of them, because nobody has said which ones." if any(q.turbines_pct < 100 for q in rules_w) else "",
        "The file has no rain: a condition on rain was left out, so the turbines stand more often than the rule asks." if s["rain"] is None and any(q.rain_below is not None for q in rules_w + [x for _, x in book]) else "") if x]
    return {
        "headline": f"All rules together take {pct(r['all_mwh']):.2f} % of the energy, {r['all_mwh'] * a_year:,.0f} MWh a year, each step of time counted once." + (f" Added up one by one they would seem to take {pct(added):.2f} %." if f"{pct(added):.2f}" != f"{pct(r['all_mwh']):.2f}" else ""),
        "tiles": [{"k": bs.ALL, "v": f"{pct(r['all_mwh']):.2f} %", "s": f"{r['all_mwh'] * a_year:,.0f} MWh a year, predicted"}]
        + [{"k": f"{q['name']}, {bs.BY.lower()}", "v": f"{pct(q['by_itself_mwh']):.2f} %", "s": f"{bs.ONLY.lower()}: {pct(q['only_mwh']):.2f} %"} for q in r["kinds"]],
        "tables": [{"title": "What each rule takes in a year, predicted", "head": ["Rule", "When it holds", *head], "rows": [[q["name"], q["when"], *cells(q)] for q in r["rules"]] + ([[bs.ALL, "in each step the rule that takes most", *all_row]] if many else []),
                    "note": WHY if many else "A turbine-hour is one turbine stopped for an hour; an hour at 40 % less counts 0.4."}]
        + ([{"title": "By kind of rule", "head": ["Kind", "Rules", *head], "rows": [[q["name"], q["n"], *cells(q)] for q in r["kinds"]] + [[bs.ALL, len(rules), *all_row]]}] if len(r["kinds"]) > 1 else [])
        + [{"title": "All together, by month", "head": ["Month", "Energy lost, MWh", "% of the month"], "rows": by_month}],
        "cautions": cautions,
        "notes": [f"In every step of {c.step_h * 60:g} minutes, and for every turbine, the rule that takes most counts. Nothing is taken twice across wildlife, shadow flicker and noise. The three tools keep their own results.",
                  f"The project holds the output of the farm, not of each turbine: it was shared out by {'the energy of each turbine in a year' if known else 'the number of turbines'}.",
                  f"The clock is UTC{off:+g} h. For the quiet modes the day begins at {int(a['day_from']):02d}:{round(a['day_from'] % 1 * 60):02d}; the wind speeds of their plan are taken as those at the hub.",
                  "This is a predicted loss. What the turbines lose in operation is measured at them, and belongs in a table of its own."]
        + ["To count it once in the energy of a layout, enter the total in place of the losses for noise, shadow flicker and wildlife, and not beside them."],
        "files": [{"file": "three_figures.csv", "what": "Every rule with its three figures"}, {"file": "all_stops_by_record.csv", "what": "Every record with the share lost, counted once, and the output left"}],
        "data": {"all_pct": pct(r["all_mwh"]), "all_mwh_a_year": r["all_mwh"] * a_year, "turbine_hours_a_year": r["all_hours"] * a_year, "step_min": c.step_h * 60, "turbines": len(names), "output_shared_by": "energy" if known else "number",
                 "rules": [{**{k: q[k] for k in ("key", "name", "kind", "when")}, "turbine_hours_a_year": q["hours"] * a_year, "by_itself_mwh_a_year": q["by_itself_mwh"] * a_year, "by_itself_pct": pct(q["by_itself_mwh"]),
                            "only_mwh_a_year": q["only_mwh"] * a_year, "only_pct": pct(q["only_mwh"])} for q in r["rules"]],
                 "kinds": [{"kind": q["kind"], "name": q["name"], "n": q["n"], "by_itself_pct": pct(q["by_itself_mwh"]), "only_pct": pct(q["only_mwh"])} for q in r["kinds"]],
                 "missing": [{"kind": k, "why": why} for k, why in missing], "recorded": [{"id": i, "name": n, "why": why} for i, n, why in not_worked]},
        "models_used": []}


WHY = (f"“{bs.BY}” is what a rule would take if it were the only one. “{bs.ONLY}” is what comes back when it alone is taken out. Where two hold for a turbine in the same step, the figures “{bs.BY}” add up to more than "
       f"“{bs.ALL}”, because that step is in both, and the figures “{bs.ONLY}” add up to less, because it is in neither. A turbine-hour is one turbine stopped for an hour; an hour at 40 % less counts 0.4.")


register(Tool(
    "stops_one_clock", "All stops and quiet modes on one clock", "Design",
    "The stops for wildlife, the calendar of flicker stops, the plan of quiet modes and the operating rules of the register together, in steps of minutes, each step counted once.",
    [Param("generation", "Hourly output", "file", help="A layout's hourly_output_typical_year.csv, or a table with an output in MW, wind speed and temperature, and a time. Without it there is no figure."),
     Param("turbines", "Turbines", "file", required=True, help=f"One point per turbine ({common.POINT_FILES}). A column net_p50_mwh shares the farm's output between them, as in a layout's turbines.csv."),
     Param("wildlife_run", "Run of Stops for wildlife", "file", help="Its run.json. Its rules are used, on the output given here."),
     Param("flicker_run", "Run of Shadow flicker stops", "file", help="The run.json of Shadow flicker stops and neighbours, with its calendar beside it."),
     Param("noise_run", "Run of Noise limits and quiet modes", "file", help="The run.json of Noise limits, neighbours and quiet modes, with its plan beside it."),
     Param("restrictions", "Restrictions register", "file", help="Its operating rules by months, dates, hours, wind, temperature or rain join in."),
     Param("day_from", "The day begins at", "number", default=7.0, unit="h", low=0, high=24, help="For the plan of quiet modes, which knows how long day, evening and night last and not when they begin. A working figure: the rule on noise of the country says it."),
     Param("latitude", "Latitude", "number", low=-66, high=66, advanced=True, help="Empty: as in the run for wildlife, or the middle of the turbines."), Param("longitude", "Longitude", "number", low=-180, high=180, advanced=True),
     Param("utc_offset_h", "Clock of the output, hours from UTC", "number", low=-12, high=14, advanced=True, help="Empty: as in the run for wildlife or for flicker. East Africa is 3."),
     Param("year", "Year for the sun", "integer", low=1950, high=2099, advanced=True, help="When the file has no year.")],
    run, gives="For every rule what it takes by itself and what comes back without it, for all of them what they take together, by month, and every record with the share lost.", label="Experimental", example=_example))
