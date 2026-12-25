"""The everyday questions Ask Bohemian answers: the mean wind, the wind's direction, how many turbines, what is up to date,
what a word means. Each answer quotes the project's completed runs, like every other one (assistant.py); nothing is
worked out here that a run did not write.

[COMPLIANCE] Developer screening estimates, quoted from the project's own completed runs. Not for financing decisions.
"""
from __future__ import annotations

import re

from .assistant import INSUFFICIENT, _answer, _fig, _run

COMPASS = ("north", "north-north-east", "north-east", "east-north-east", "east", "east-south-east", "south-east", "south-south-east",
           "south", "south-south-west", "south-west", "west-south-west", "west", "west-north-west", "north-west", "north-north-west")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
MEANS = {
    "p50": "P50 is the yearly energy that is as likely to be passed as missed.",
    "p75": "P75 is the yearly energy that is passed with a probability of 75 %, as far as the uncertainties entered are right.",
    "p90": "P90 is the yearly energy that is passed with a probability of 90 %, as far as the uncertainties entered are right.",
    "capacity factor": "The capacity factor is the energy of a year, divided by what the turbines would give at full power all year.",
    "wake": "A wake is the slower and rougher air behind a turbine. The wake loss is the energy the turbines take from each other that way.",
    "shear": "Wind shear is how much the wind grows with height. The shear exponent says how fast: 0.14 is usual over open, flat ground.",
    "turbulence": "Turbulence intensity is how much the wind varies within ten minutes, as a share of its mean.",
    "weibull": "The Weibull A and k describe how often each wind speed blows: A follows the mean, and a higher k means steadier wind.",
    "recovery": "Data recovery is the share of the records of a period that are there and passed the checks.",
    "long-term": "The long-term correction sets the months measured against many years of a reference, so that a windy or calm year does not mislead.",
    "setback": "A setback is the distance turbines keep from something, for example from homes.",
    "flicker": "Shadow flicker is the moving shadow of the blades on a home. The worst case counts every hour the sun could cast it.",
    "roughness": "Roughness length says how much the ground slows the wind: about 0.03 m for short grass, 1 m and more for towns and forest.",
    "complex terrain": "Ground is called complex when much of it near a turbine is steeper than 30 %: simple flow models are outside their range there.",
    "air density": "Air density is the mass of a cubic metre of air. Thinner air gives less energy at the same wind.",
    "hub height": "Hub height is how high the middle of the rotor stands above the ground.",
}


def _day(t) -> str:
    y, m, d = str(t)[:10].split("-")
    return f"{int(d)} {MONTHS[int(m) - 1]} {y}"


def _none(kind: str, what: str, step: str) -> dict:
    return _answer(kind, f"{INSUFFICIENT}: {what}.", insufficient=True, would_settle=f"A run of {step}.")


def _wind(project):
    d, run, stale = _run(project, "data")
    return (d, project.climate(), run, stale) if d else (None, None, "", "")


def _how(project, clim) -> str:
    return "" if project.measured(clim) else f" Nobody measured this wind: it comes from {(clim.get('source') or {}).get('name') or 'another source'}."


def wind_speed(project, q: str, ids=None) -> dict:
    d, c, run, stale = _wind(project)
    if not d:
        return _none("wind_speed", "no mast data has been checked", "Mast data")
    figs = [_fig(f"{c['mean_ws']:.2f} m/s at {c['height_m']:g} m, the mean of all valid records", run, stale)]
    if c.get("momm_ws") is not None:
        figs.append(_fig(f"{c['momm_ws']:.2f} m/s at {c['height_m']:g} m as the mean of monthly means", run, stale))
    others = [h for h in c.get("heights") or [] if h["height_m"] != c["height_m"]]
    figs += [_fig(f"{h['mean_ws']:.2f} m/s at {h['height_m']:g} m", run, stale) for h in others[:5]]
    lt, lrun, lold = _run(project, "longterm")
    if lt and lt.get("long_term"):
        figs.append(_fig(f"{lt['long_term']:.2f} m/s at {lt['height_m']:g} m, corrected to the long term" + ("" if lt.get("applied") is not False else " (not applied)"), lrun, lold))
    word = "measured" if project.measured(c) else "taken"
    return _answer("wind_speed", f"The mean wind speed {word} is {c['mean_ws']:.2f} m/s at {c['height_m']:g} m." + _how(project, c), figs)


def wind_direction(project, q: str, ids=None) -> dict:
    d, c, run, stale = _wind(project)
    if not d:
        return _none("wind_direction", "no mast data has been checked", "Mast data")
    if c.get("no_direction") or not c.get("sectors"):
        return _answer("wind_direction", f"{INSUFFICIENT}: no wind direction was measured.", insufficient=True, would_settle="A wind vane, or the wind rose of a reference.")
    top = sorted(c["sectors"], key=lambda s: -s["freq"])[:3]
    name = lambda deg: COMPASS[round(deg % 360 / 22.5) % 16]  # noqa: E731
    return _answer("wind_direction", f"The wind comes most often from the {name(top[0]['centre'])} ({top[0]['centre']:.0f}°), {100 * top[0]['freq']:.0f} % of the time." + _how(project, c),
                   [_fig(f"From {s['centre']:.0f}°: {100 * s['freq']:.1f} % of the time" + (f", {s['mean']:.2f} m/s on average" if s.get("mean") else ""), run, stale) for s in top])


def air(project, q: str, ids=None) -> dict:
    """Turbulence, shear, air density and the Weibull figures."""
    d, c, run, stale = _wind(project)
    if not d:
        return _none("air", "no mast data has been checked", "Mast data")
    sh, ti, rho, figs = c.get("shear") or {}, c.get("ti") or {}, c.get("density") or {}, []
    if sh.get("alpha") is not None:
        figs.append(_fig(f"Shear exponent {sh['alpha']:.3f} ({sh.get('basis') or 'as measured'})", run, stale))
    if ti.get("mean_above_3") is not None:
        figs.append(_fig(f"Turbulence intensity {100 * ti['mean_above_3']:.1f} % on average above 3 m/s", run, stale))
    if ti.get("representative_15") is not None:
        figs.append(_fig(f"Representative turbulence at 15 m/s: {100 * ti['representative_15']:.1f} %", run, stale))
    if rho.get("mean") is not None:
        figs.append(_fig(f"Air density {rho['mean']:.3f} kg/m³ at the mast", run, stale))
    if c.get("weibull_A") is not None:
        figs.append(_fig(f"Weibull A {c['weibull_A']:.2f} m/s and k {c['weibull_k']:.2f} at {c['height_m']:g} m", run, stale))
    if not figs:
        return _answer("air", f"{INSUFFICIENT}: the mast's files hold none of these.", insufficient=True, would_settle="Cups at two heights, and a pressure and a temperature sensor.")
    low = q.lower()
    first = next((f["text"] for w, k in (("shear", "Shear"), ("turbulen", "Turbulence"), ("gust", "Turbulence"), ("densit", "Air density"), ("weibull", "Weibull"))
                  if w in low for f in figs if f["text"].startswith(k)), figs[0]["text"])
    return _answer("air", first + "." + _how(project, c), figs)


def seasons(project, q: str, ids=None) -> dict:
    d, c, run, stale = _wind(project)
    if not d or not c.get("monthly"):
        return _none("seasons", "no monthly means are there", "Mast data")
    by: dict = {}
    for k, v in c["monthly"].items():
        if (v.get("share") or 0) >= 0.7:
            by.setdefault(int(str(k)[-2:]), []).append(v["mean"])
    if not by:
        return _answer("seasons", f"{INSUFFICIENT}: no month has 70 % of its records.", insufficient=True, would_settle="A longer record.")
    rank = sorted(((sum(v) / len(v), m) for m, v in by.items()), reverse=True)
    (hi, a), (lo, b) = rank[0], rank[-1]
    short = "" if len(by) == 12 else f" Only {len(by)} of the 12 calendar months were measured well enough."
    return _answer("seasons", f"The windiest month measured is {MONTHS[a - 1]} ({hi:.2f} m/s) and the calmest {MONTHS[b - 1]} ({lo:.2f} m/s), at {c['height_m']:g} m." + short,
                   [_fig(f"{MONTHS[m - 1]}: {v:.2f} m/s", run, stale) for v, m in rank])


def mast(project, q: str, ids=None) -> dict:
    d, c, run, stale = _wind(project)
    if not d:
        return _none("mast", "no mast data has been checked", "Mast data")
    if not project.measured(c):
        return _answer("mast", "There is no mast in this project." + _how(project, c), [_fig(f"Wind given at {c['height_m']:g} m", run, stale)])
    a, b, hs = _day(d["period"][0]), _day(d["period"][1]), [h["height_m"] for h in c.get("heights") or []]
    figs = [_fig(f"Records from {a} to {b}, {d['calendar_months']} of 12 calendar months", run, stale),
            _fig(f"Wind measured at {', '.join(f'{h:g}' for h in hs)} m", run, stale), _fig(f"{d['recovery_pct']:.1f} % valid at {d['top_height_m']:g} m", run, stale)]
    if (c.get("site") or {}).get("elevation_m") is not None:
        figs.append(_fig(f"Ground at the mast: {float(c['site']['elevation_m']):,.0f} m above sea level", run, stale))
    return _answer("mast", f"The mast measured from {a} to {b}, with its highest anemometer in use at {d['top_height_m']:g} m.", figs)


def long_term(project, q: str, ids=None) -> dict:
    lt, run, stale = _run(project, "longterm")
    if not lt or not lt.get("long_term"):
        return _none("long_term", "no long-term correction has been made", "Long-term correction")
    figs = [_fig(f"Factor {lt['factor']:.3f}: from {lt['measured']:.2f} to {lt['long_term']:.2f} m/s at {lt['height_m']:g} m", run, stale),
            _fig(f"r² {lt['r2']:.2f} over {lt['months']} months shared with the reference", run, stale)]
    if lt.get("lt_years"):
        figs.append(_fig(f"Long-term years: {lt['lt_years'][0]} to {lt['lt_years'][-1]}", run, stale))
    used = "It is applied to the later steps." if lt.get("applied") is not False else "It is not applied: the reference does not follow the mast well enough."
    return _answer("long_term", f"The measured mean is multiplied by {lt['factor']:.3f} to stand for the long term. {used}", figs)


def wind_map(project, q: str, ids=None) -> dict:
    mp, run, stale = _run(project, "map")
    if not mp:
        return _none("wind_map", "there is no wind map yet", "Wind map")
    from . import models  # noqa: PLC0415
    figs = [_fig(f"{mp['min_ws']:.1f} to {mp['max_ws']:.1f} m/s at {mp['height_m']:g} m over {mp['area_km2']:.0f} km²", run, stale),
            _fig(f"Ground from {mp['elev_min']:,.0f} to {mp['elev_max']:,.0f} m above sea level", run, stale)]
    try:
        figs.append(_fig(f"Method: {models.get('flow', project.flow_model('map')).name}", run, stale))
    except Exception:  # noqa: BLE001  (a method the catalogue does not hold is not named)
        pass
    lay, lrun, lold = _run(project, "layout")
    if lay and lay.get("positions"):
        t = max(lay["positions"], key=lambda p: p["free_ws"])
        figs.append(_fig(f"The windiest turbine position is {t['id']}: {t['free_ws']:.2f} m/s", lrun, lold))
    if re.search(r"elevation|altitude|how high", q, re.I):
        return _answer("wind_map", f"The ground of the area mapped lies between {mp['elev_min']:,.0f} and {mp['elev_max']:,.0f} m above sea level.", figs)
    return _answer("wind_map", f"The wind map goes up to {mp['max_ws']:.1f} m/s at {mp['height_m']:g} m. It is a model's picture away from the mast: the map on the screen shows where.", figs)


def turbines(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay:
        return _none("turbines", "there is no layout yet", "Layout and energy")
    t, s = lay["turbine"], lay.get("spacing") or {}
    figs = [_fig(f"{lay['n_placed']} × {t['name']}, {lay['capacity_mw']:.1f} MW", run, stale), _fig(f"Hub height {t['hub_m']:g} m, rotor {t['rotor_m']:g} m", run, stale),
            _fig(f"Capacity factor {100 * lay['capacity_factor']:.1f} %, {lay['full_load_hours']:,.0f} full-load hours a year", run, stale)]
    if s.get("closest_pair_d"):
        figs.append(_fig(f"The closest two turbines stand {s['closest_pair_d']:.1f} rotor diameters apart", run, stale))
    kind = "Generic turbines of this size were used, not a manufacturer's." if str(t.get("name")).startswith("Generic") else "The turbine is one of your own library."
    if "capacity factor" in q.lower() or "full load" in q.lower() or "full-load" in q.lower():
        return _answer("turbines", f"The capacity factor is {100 * lay['capacity_factor']:.1f} %. {kind}", figs)
    if s.get("closest_pair_d") and re.search(r"apart|spacing", q, re.I):
        return _answer("turbines", f"The closest two turbines stand {s['closest_pair_d']:.1f} rotor diameters apart ({s['closest_pair_d'] * t['rotor_m']:,.0f} m).", figs)
    return _answer("turbines", f"The layout has {lay['n_placed']} turbines, {lay['capacity_mw']:.1f} MW. {kind}", figs)


def homes(project, q: str, ids=None) -> dict:
    from .environment import constraints  # noqa: PLC0415
    lay, run, stale = _run(project, "layout")
    env, erun, eold = _run(project, "environment")
    if lay and not constraints.homes_loaded(lay):
        return _answer("homes", f"{INSUFFICIENT}: {constraints.NO_HOMES[0].lower() + constraints.NO_HOMES[1:]}", insufficient=True, would_settle="The buildings from open data, or a homes file, then a new layout.")
    if not env:
        return _none("homes", "the homes have not been screened", "Noise and shadow flicker")
    nz, fl = env["noise"], env["flicker"]
    figs = [_fig(f"The home nearest to a turbine stands {nz['nearest_home_m']:,.0f} m from it", erun, eold), _fig(f"{nz['n_receptors']:,} homes screened", erun, eold),
            _fig(f"{nz['over_limit']:,} over the noise level, {fl['over_limit']:,} over a shadow flicker limit in the worst case", erun, eold)]
    return _answer("homes", f"The nearest home stands {nz['nearest_home_m']:,.0f} m from a turbine; {nz['n_receptors']:,} mapped homes were screened. None mapped is not none there.", figs)


def flicker(project, q: str, ids=None) -> dict:
    from .environment.baseline import home_told  # noqa: PLC0415
    env, run, stale = _run(project, "environment")
    if not env:
        return _none("flicker", "the shadow flicker screening has not been run", "Noise and shadow flicker")
    fl = env["flicker"]
    over = [h for h in fl["receptors"] if h.get("over_limit")]
    figs = [_fig(f"{fl['over_limit']:,} of {fl['n_receptors']:,} homes over {fl['limit_hours_year']:g} hours a year or {fl['limit_min_day']:g} minutes a day", run, stale)]
    figs += [_fig(f"{home_told(h)}: {h['hours_per_year']:.0f} hours a year, {h['max_minutes_per_day']:.0f} minutes on the worst day", run, stale) for h in over[:10]]
    return _answer("flicker", (f"{fl['over_limit']:,} mapped homes are over a shadow flicker limit" if over else "No mapped home is over a shadow flicker limit")
                   + " in the worst case: the sun always out and the rotor always facing it.", figs)


def cost(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    c = (lay or {}).get("cost") or {}
    if not c.get("cost_of_energy_per_mwh"):
        return _answer("cost", f"{INSUFFICIENT}: no costs have been entered. The program holds no prices of its own.", insufficient=True,
                       would_settle="Your own costs under Project economics (Decide), then a run of Layout and energy.")
    return _answer("cost", f"With the costs you entered, the energy costs {c['cost_of_energy_per_mwh']:.1f} {c['currency']} per MWh: a first figure for comparing layouts.",
                   [_fig(f"Capital cost {c['capex'] / 1e6:,.1f} million {c['currency']} for {lay['capacity_mw']:.1f} MW", run, stale),
                    _fig(f"{c['link_m'] / 1000:.1f} km of cables and roads", run, stale)])


def land(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    rep = (lay or {}).get("constraints") or {}
    if not rep.get("steps"):
        return _none("land", "the land left is worked out when the turbines are placed", "Layout and energy")
    first = rep["steps"][0]["removed_km2"] + rep["steps"][0]["left_km2"]
    return _answer("land", f"{rep['buildable_km2']:.1f} km² of the {first:.1f} km² looked at are left for turbines after your rules." + (f" {rep['not_known_text']}." if rep.get("not_known_text") else ""),
                   [_fig(f"{s['rule']}: takes {s['removed_km2']:.2f} km²", run, stale) for s in rep["steps"]])


TOPICS = (("grid", ("grid", "substation", "power line", "transmission", "connection point")), ("land_rights", ("land right", "who owns", "land title", "lease")),
          ("protected", ("protected", "national park", "reserve", "birds", "bats", "wildlife")), ("heritage", ("heritage", "grave", "shrine", "sacred")),
          ("aviation", ("airport", "airfield", "aviation", "radar", "flight path")), ("telecom", ("telecom", "radio link", "microwave link")),
          ("exclusions", ("road",)), ("boundary", ("boundary",)))


def topic(project, q: str, ids=None) -> dict:
    """What is known of the grid, the land, protected areas and the like: the lines of the decision record."""
    from . import decide  # noqa: PLC0415
    low = q.lower()
    key = next((k for k, words in TOPICS if any(w in low for w in words)), "grid")
    x = next((r for r in decide.lines(project) if r["key"] == key), None)
    if not x:
        return _answer("topic", f"{INSUFFICIENT}: nothing is recorded on that.", insufficient=True, would_settle="An entry on the site's checks (Decision record).")
    unknown = x["state"] in ("unknown", "none mapped")
    text = f"{x['topic']}: {x['state']}." + (f" {x['note']}" if x.get("note") else "")
    return _answer("topic", (f"{INSUFFICIENT}. " if unknown else "") + text, [_fig(f"Source: {x['source']}", "decision record lines")] if x.get("source") else [],
                   insufficient=unknown, would_settle="A check by someone who knows the site, entered in the decision record." if unknown else "")


def standing(project, q: str, ids=None) -> dict:
    """What has run, when, and what is out of date."""
    from .project import STEP_NAMES  # noqa: PLC0415
    figs, old, never = [], [], []
    for k in ("data", "longterm", "map", "layout", "environment"):
        r, run, stale = _run(project, k)
        if not r:
            never.append(STEP_NAMES[k])
            continue
        figs.append(_fig(f"{STEP_NAMES[k]}: run {str(r.get('at'))[:16]}", run, stale))
        if stale:
            old.append(f"{STEP_NAMES[k]} ({stale.rstrip('.')})")
    text = "Nothing has been run yet." if not figs else "Every calculation that ran is up to date." if not old else f"Out of date: {'; '.join(old)}."
    if never and figs:
        text += f" Not run yet: {', '.join(never)}."
    return _answer("standing", text + (" Up to date says that a run matches its inputs, not that it is right." if figs else ""), figs)


def good_site(project, q: str, ids=None) -> dict:
    """No verdict: what was found, and what is open."""
    from . import review  # noqa: PLC0415
    figs = []
    for fn in (wind_speed, wind_map, turbines, homes):
        a = fn(project, "")
        figs += a["figures"][:1]
    stg = review.stages(project)
    pts = [p for s in stg for p in s["open"]]
    figs += [_fig(p, "stage reviews") for p in pts[:4]]
    return _answer("good_site", f"The program gives no verdict on a site. It shows what was found and what is open: {len(pts)} point{'' if len(pts) == 1 else 's'} "
                   f"{'is' if len(pts) == 1 else 'are'} open now. Nearby land, people, grid and rights weigh as much as the wind, and they are yours to judge.", figs,
                   would_settle="The open points, listed on the overview.")


def reports(project, q: str, ids=None) -> dict:
    from . import reporting  # noqa: PLC0415
    rows = reporting.status(project)
    can = [r for r in rows if r["can_create"]]
    return _answer("reports", "Open Reports (Decide), and choose Create beside the one you want. " + (f"{len(can)} can be written now: {', '.join(r['title'] for r in can)}." if can
                   else "None can be written yet: a report needs its calculations first."),
                   [_fig(f"{r['title']}: {r['open']} point{'' if r['open'] == 1 else 's'} open", "Reports") for r in can])


def meaning(project, q: str, ids=None) -> dict:
    low = q.lower().replace("long term", "long-term")
    key = next((k for k in sorted(MEANS, key=len, reverse=True) if k in low), None)
    if key is None:
        return _answer("meaning", "I can explain: " + ", ".join(sorted(MEANS)) + ".")
    return _answer("meaning", MEANS[key])


HANDLERS = {f.__name__: f for f in (wind_speed, wind_direction, air, seasons, mast, long_term, wind_map, turbines, homes, flicker, cost, land, topic, standing,
                                    good_site, reports, meaning)}
_NAMES = "|".join(re.escape(k) for k in MEANS).replace("long\\-term", "long[- ]term")
# in this order; the kinds of question assistant.py has known from the start are looked for between the first and the second list
FIRST = tuple((k, re.compile(p, re.I)) for k, p in (
    ("meaning", rf"\bwhat (?:does|do) (?:the |a |an )?.*\b(?:mean|stand for)\b|\b(?:explain|define|meaning of|definition of)\b|\bwhat(?:'s| is| are) (?:a |an )?(?:{_NAMES})\??\s*$(?<!p50\?)(?<!p90\?)(?<!p75\?)(?<!p50)(?<!p90)(?<!p75)"),
    ("standing", r"\bup[- ]to[- ]date\b|\bout[- ]of[- ]date\b|\bstale\b|\bwhat (?:has|have) (?:been |i |we )*(?:been )?run\b|\bwhen (?:was|did) .*\b(?:run|ran)\b|\bhow far (?:am i|are we|is the project)\b"),
    ("reports", r"\b(?:make|create|write|get|print|export|download|produce)\b.*\breports?\b|\bwhich reports?\b|\bwhere (?:is|are) .*\breports?\b"),
    ("good_site", r"\b(?:good|bad|suitable|worth|viable|promising|any good)\b.*\b(?:site|place|location|project)\b|\b(?:site|place|location|project)\b.*\b(?:any good|good|bad|suitable|worth|viable|promising)\b|\bshould (?:i|we) build\b"),
    ("cost", r"\bcosts?\b|\bprices?\b|\bexpensive\b|\blcoe\b|\bcapex\b|\bopex\b"),
    ("long_term", r"\blong[- ]term\b|\bcorrection factor\b|\breference\b.*\b(?:follow|match|agree)\b"),
    ("flicker", r"\bflicker\b|\bshadows?\b"),
    ("wind_direction", r"\b(?:which|what) direction\b|\bwind direction\b|\bprevailing\b|\bwind rose\b|\bwhere does the wind (?:come|blow)\b|\bdirection of the wind\b"),
    ("seasons", r"\b(?:windiest|calmest|best|worst|which) (?:month|season)\b|\bseason(?:s|al)?\b|\bmonthly\b|\bmonths? (?:is|are) (?:the )?(?:windiest|calmest)\b"),
    ("air", r"\bshear\b|\bturbulen\w+\b|\bgusts?\b|\bair densit\w+\b|\bweibull\b"),
    ("wind_map", r"\bwindiest (?:spot|place|part|area|point|turbine|position)\b|\bwind map\b|\bwhere is (?:the )?(?:best|most|strongest) wind\b|\bwhere .*\bwind(?:s)? (?:is |are )?(?:best|strongest)\b|\belevation\b|\baltitude\b|\bhow high is the (?:site|ground|land)\b"),
    ("wind_speed", r"\b(?:mean|average|typical|annual|measured)\b.*\bwind(?: ?speeds?)?\b|\bwind ?speeds?\b|\bhow (?:windy|strong|fast)\b|\bhow much wind\b|\bwhat is the wind\b(?! farm)"),
    ("mast", r"\bhow (?:long|many (?:months|years|days)) .*\b(?:measur\w+|data|mast|record\w*|campaign)\b|\bhow (?:tall|high) is (?:the|my) mast\b|\bmast(?:'s)? height\b|\bwhat height\b.*\bmeasur\w+\b|\bwhen (?:was|were|did) .*\bmeasur\w+\b|\bperiod\b.*\b(?:data|measur\w+)\b"),
    ("homes", r"\b(?:nearest|closest|how (?:close|far|many)).*\b(?:homes?|houses?|people|buildings?|villages?|dwellings?)\b|\bdistance (?:to|from) .*\b(?:homes?|houses?)\b"),
    ("land", r"\bhow (?:much|big|large) .*\b(?:land|area|space|ground|site)\b|\bland (?:is )?left\b|\bbuildable\b|\bsize of the (?:site|area|land)\b"),
    ("topic", r"\bgrid\b|\bsubstations?\b|\btransmission\b|\bprotected areas?\b|\bnational park\b|\bbirds?\b|\bbats?\b|\bwildlife\b|\bheritage\b|\bgraves?\b|\bshrines?\b|\bairports?\b|\bairfields?\b|\baviation\b|\bradar\b|\btelecom\w*\b|\bwho owns\b|\bland rights?\b"),
    ("turbines", r"\bhow many turbines\b|\bnumber of turbines\b|\bcapacity factor\b|\bfull[- ]load hours?\b|\b(?:which|what) (?:type of |kind of |size of )?turbines?\b(?!.*\b(?:less|lowest|worst|least|loud\w*|near\w*)\b)|\bhub height\b|\brotor\b|\bhow far apart\b|\bspacing\b|\bhow (?:big|tall|large) are the turbines\b"),
))


def intent_of(q: str) -> str | None:
    return next((k for k, p in FIRST if p.search(q)), None)
