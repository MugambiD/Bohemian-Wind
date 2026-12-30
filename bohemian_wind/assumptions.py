"""The screening assumptions the program starts from, each said for what it is.

A default is a number somebody chose. Four kinds are kept apart, so that a screening choice is never read as an
engineering conclusion:

    engineering assumption   a working value for a first look; no regulation and no measurement stands behind it
    regulatory requirement   a rule that applies to the site, entered by the user with where it is written
    user-defined             a value the user set for this run or keeps in a screening profile
    measurement-validated    a value derived from recorded measurements, with where the derivation can be read

Every default the program ships is an engineering assumption and is marked provisional: it is to be replaced by a value
derived from public measurement data as the benchmarks are run. The program ships no regulatory value for any country:
setbacks and limits differ by country and by project, and none has been verified here.

A screening profile is a named set of values for a country, a project stage or a turbine class, kept on the user's own
computer (~/.bohemian-wind/screening_profiles.json). The built-in profile is the general one below.

[COMPLIANCE] These are screening settings for a developer's first look. They are not a constraint study and not a
statement of what any authority requires.
"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime
from pathlib import Path

ENGINEERING, REGULATORY, USER, VALIDATED = ("engineering assumption", "regulatory requirement", "user-defined",
                                            "measurement-validated")
KINDS = (ENGINEERING, REGULATORY, USER, VALIDATED)
GENERAL = "general"
REACH = "reach."                         # and how far out something is looked for and asked about, in km: "reach.airfield" (libraries.py)
DISTANCE = "distance."                   # a profile may also hold the distance of a baseline category: "distance.river" (environment.baseline)
FORMAT = "bohemian-wind-screening-profiles/1"


class AssumptionError(ValueError):
    pass


def slope_degrees(pct: float) -> float:
    """A slope in percent (rise over run, times 100) as an angle in degrees. 15 % is 8.5 degrees; 100 % is 45."""
    return math.degrees(math.atan(float(pct) / 100.0))


# key: (label, value, unit, tool, basis, how it is to be replaced)
SHIPPED = {
    "density_mw_km2": ("Capacity for each km² of land left", 5.0, "MW/km²", "site_check",
                       "A common rule of thumb for a first look (for example NREL technical report TP-7A40-52360, 2011, appendix A, which "
                       "also gives 1 to 11 MW/km² for built plants). Real density follows from rotor diameter, spacing, the shape of the "
                       "land and the prevailing wind.",
                       "Give a rotor diameter and a rated power and the capacity is counted from turbine spacing instead."),
    "home_setback_m": ("Distance kept from homes and other sensitive buildings", 500.0, "m", "site_check",
                       "A screening distance. The distance a project needs follows from noise, shadow flicker, turbine size and the "
                       "rules that apply to the site.",
                       "Set from the project's own noise and flicker runs, or from the applicable rule entered in a profile."),
    "other_building_setback_m": ("Distance kept from buildings that are not homes", None, "m", "site_check",
                                 "Until a value is set, buildings mapped as sheds, barns, warehouses and the like are kept at the same "
                                 "distance as homes.",
                                 "Set by the user for the project; tip height is a common starting point."),
    "road_setback_m": ("Distance kept from main roads", 250.0, "m", "site_check",
                       "A screening distance, of the order of a tip height and a margin.",
                       "Set from turbine dimensions and the road authority's rule for the site."),
    "line_setback_m": ("Distance kept from power lines", 250.0, "m", "site_check",
                       "A screening distance, set apart from the road distance.",
                       "Set from the line's voltage and corridor width, turbine dimensions and the grid operator's rule."),
    "protected_buffer_m": ("Distance kept from protected areas", 0.0, "m", "site_check",
                           "Protected areas are ruled out whole; no further distance is added.", "Set from the applicable rule."),
    "slope_max_pct": ("Slope above which ground is marked challenging", 15.0, "%", "site_check",
                      "A screening threshold for crane pads and access roads: 15 % is 8.5 degrees. Steeper ground is marked, and is ruled "
                      "out only when the user asks.",
                      "Set from the transport and crane requirements of the turbine chosen."),
    "spacing_downwind_d": ("Spacing along the prevailing wind", 7.0, "rotor diameters", "site_check",
                           "A common first-look spacing; used only when a rotor diameter is given.",
                           "Replaced by a layout run, which places turbines by energy and wakes."),
    "spacing_crosswind_d": ("Spacing across the prevailing wind", 4.0, "rotor diameters", "site_check",
                            "A common first-look spacing; used only when a rotor diameter and a prevailing direction are given.",
                            "Replaced by a layout run."),
    "atlas_speed_allowance_pct": ("Low and high case for a wind nobody measured", 15.0, "% of wind speed", "wind_climate",
                                  "A sensitivity case, not a statistical uncertainty and not a P90: the low and high wind are the atlas "
                                  "value less and plus this share.",
                                  "Replaced as atlas values are compared with public masts in the open benchmark programme."),
    "map_close_pct": ("Two wind maps within this are in close agreement", 2.0, "%", "flow_compare",
                      "A screening band. Two models that agree may both be wrong: agreement is not accuracy against measurements.",
                      "Replaced when maps are tested against withheld masts."),
    "map_investigate_pct": ("Two wind maps further apart than this need investigating", 5.0, "%", "flow_compare",
                            "A screening band; between the two bands a place is worth a review.",
                            "Replaced when maps are tested against withheld masts."),
}


def home() -> Path:
    return Path.home() / ".bohemian-wind" / "screening_profiles.json"


def what(key: str) -> tuple | None:
    """(label, the program's starting value, unit) of a value a profile can hold, or None: the settings above, and the distance
    kept round each category of the site baseline."""
    if key in SHIPPED:
        return SHIPPED[key][0], SHIPPED[key][1], SHIPPED[key][2]
    if key.startswith(DISTANCE):
        from .environment import baseline  # noqa: PLC0415
        c = baseline.BY_KEY.get(key[len(DISTANCE):])
        if c is not None:
            return f"Distance kept round: {c.label.lower()}", None, "m"
    if key.startswith(REACH):
        from . import libraries  # noqa: PLC0415
        r = libraries.REACHES.get(key[len(REACH):])
        if r is not None:
            return f"Looked for and asked about: {r[0].lower()}", r[1], "km"
    return None


def _load(path: Path | None = None) -> dict:
    p = Path(path) if path else home()
    if not p.exists():
        return {}
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise AssumptionError(f"The screening profiles file could not be read ({p}): {e}") from e
    return dict(obj.get("profiles") or {})


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", str(name).strip().lower()).strip("-")
    if not s:
        raise AssumptionError("A profile needs a name.")
    if s == GENERAL:
        raise AssumptionError("'general' is the built-in profile; give yours another name.")
    return s


def profiles(path: Path | None = None) -> list:
    """The built-in general profile, then the user's own."""
    out = [{"key": GENERAL, "name": "General screening (provisional)", "country": "", "stage": "first look", "technology": "",
            "values": {k: v[1] for k, v in SHIPPED.items() if v[3] == "site_check" and v[1] is not None},
            "kinds": {}, "sources": {}, "note": "The program's own starting values. None is a regulatory requirement of any country.",
            "built_in": True}]
    for key, p in sorted(_load(path).items()):
        out.append({"key": key, "built_in": False, **p})
    return out


def profile(key: str | None, path: Path | None = None) -> dict:
    key = (key or GENERAL).strip().lower()
    for p in profiles(path):
        if p["key"] == key or p["name"].lower() == key:
            return p
    raise AssumptionError(f"No screening profile is called {key!r}. Known: {', '.join(p['key'] for p in profiles(path))}.")


def save_profile(name: str, values: dict, country: str = "", stage: str = "", technology: str = "", kinds: dict | None = None,
                 sources: dict | None = None, note: str = "", path: Path | None = None) -> dict:
    """Keep a named set of screening values. A value called a regulatory requirement or measurement-validated must say
    where that is written: a regulation by name and clause, or where the derivation can be read."""
    key = slug(name)
    kinds, sources = dict(kinds or {}), dict(sources or {})
    clean = {}
    for k, v in (values or {}).items():
        known = what(k)
        if known is None:
            raise AssumptionError(f"{k!r} is not a screening setting. Settings: {', '.join(SHIPPED)}, {DISTANCE}<category> for a distance of the site baseline, and {REACH}<what> for how far something is asked about.")
        if v is None or v == "":
            continue
        try:
            clean[k] = float(v)
        except (TypeError, ValueError) as e:
            raise AssumptionError(f"{known[0]}: {v!r} is not a number.") from e
        if clean[k] < 0:
            raise AssumptionError(f"{known[0]} cannot be negative.")
        kind = kinds.get(k) or USER
        if kind not in KINDS:
            raise AssumptionError(f"{kind!r} is not a kind of value. Kinds: {', '.join(KINDS)}.")
        if kind in (REGULATORY, VALIDATED) and not str(sources.get(k) or "").strip():
            raise AssumptionError(f"{known[0]} is called a {kind}: say where that is written (source).")
        kinds[k] = kind
    if not clean:
        raise AssumptionError("A profile needs at least one value.")
    p = Path(path) if path else home()
    all_ = _load(p)
    all_[key] = {"name": str(name).strip(), "country": str(country or "").strip(), "stage": str(stage or "").strip(),
                 "technology": str(technology or "").strip(), "values": clean, "kinds": {k: kinds[k] for k in clean},
                 "sources": {k: str(sources[k]).strip() for k in clean if sources.get(k)}, "note": str(note or "").strip(),
                 "saved": datetime.now().strftime("%Y-%m-%d %H:%M")}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"format": FORMAT, "profiles": all_}, indent=1), encoding="utf-8")
    return {"key": key, "built_in": False, **all_[key]}


def resolve(given: dict, profile_key: str | None = None, tool: str = "site_check", path: Path | None = None) -> tuple:
    """(settings, rows): the value each setting takes, and a line for the record saying what kind of value it is.
    given: what the user set for this run (None where nothing was set). Order: this run, then the profile, then shipped."""
    prof = profile(profile_key, path)
    settings, rows = {}, []
    for key, (label, shipped, unit, owner, basis, replace) in SHIPPED.items():
        if owner != tool:
            continue
        if key in prof["values"] and not prof["built_in"]:
            base, kind = float(prof["values"][key]), prof["kinds"].get(key) or USER
            source = prof["sources"].get(key) or f"profile '{prof['name']}'"
        else:
            base, kind, source = shipped, ENGINEERING, "the program's starting value (provisional)"
        run_value = given.get(key)
        if run_value is not None and (base is None or float(run_value) != float(base)):
            value, kind, source = float(run_value), USER, "set for this run"
        else:
            value = base
        settings[key] = value
        rows.append({"key": key, "label": label, "value": value, "unit": unit, "kind": kind, "source": source,
                     "shipped": shipped, "provisional": kind == ENGINEERING, "basis": basis, "to_replace": replace})
    return settings, rows, {"key": prof["key"], "name": prof["name"], "country": prof.get("country", ""),
                            "stage": prof.get("stage", ""), "technology": prof.get("technology", "")}


def shown(value, unit: str) -> str:
    if value is None:
        return "not set"
    if unit == "%":
        return f"{value:g} % ({slope_degrees(value):.1f}°)" if value else "0 %"
    return f"{value:g} {unit}"


def table(rows: list) -> dict:
    """The assumptions as a table for a result screen or a report."""
    return {"title": "Assumptions used", "head": ["Setting", "Value", "Kind", "From", "Program's starting value"],
            "rows": [[r["label"], shown(r["value"], r["unit"]), r["kind"] + (" (provisional)" if r["provisional"] else ""), r["source"],
                      shown(r["shipped"], r["unit"])] for r in rows],
            "note": "An engineering assumption is a working value for a first look: no regulation and no measurement stands behind it. "
                    "Set the values that apply to the site, or keep them in a screening profile."}


# ---------- a project's own assumptions (S14, requirement 1 and 4) ----------
#
# The settings of the six steps that are working values rather than facts about the site, and the program's fixed
# working rules behind its uncertainty and its screening. Each is said for what it is: the program's provisional
# starting value, or a value set in this project. The reports, the consolidated report and the overview list them.

# dotted path in the project's settings: (step, label, unit, basis, how it is to be replaced)
PROJECT = {
    "longterm.min_r2": ("longterm", "Least monthly r² for a long-term reference to be applied", "",
                        "A working rule: a reference that follows the mast's monthly means less closely than this is shown but "
                        "not applied, and the measured mean stands.",
                        "Replaced by the open benchmark of long-term correction on public masts."),
    "map.z0_m": ("map", "Surface roughness length used by the wind map", "m",
                 "One roughness for the whole map, of open farmland with scattered trees.",
                 "Set from a land-cover map or a site visit."),
    "layout.along_d": ("layout", "Least turbine spacing along the prevailing wind", "rotor diameters",
                       "A common first-look spacing for placing turbines.", "Replaced by the turbine supplier's spacing limits."),
    "layout.cross_d": ("layout", "Least turbine spacing across the prevailing wind", "rotor diameters",
                       "A common first-look spacing for placing turbines.", "Replaced by the turbine supplier's spacing limits."),
    "layout.rules.slope_max_pct": ("layout", "Steepest ground a turbine is placed on", "%",
                                   "A screening threshold for crane pads and access roads.",
                                   "Set from the transport and crane requirements of the turbine chosen."),
    "layout.rules.exclusion_buffer_m": ("layout", "Distance kept from excluded areas", "m",
                                        "A screening distance round each area marked as excluded.", "Set from the applicable rule."),
    "layout.rules.line_buffer_m": ("layout", "Distance kept from power lines and roads", "m",
                                   "A screening distance, of the order of a tip height and a margin.",
                                   "Set from turbine dimensions and the line or road authority's rule."),
    "layout.rules.receptor_setback_m": ("layout", "Distance kept from homes", "m",
                                        "A screening distance. The distance a project needs follows from noise, shadow flicker, "
                                        "turbine size and the rules that apply to the site.",
                                        "Set from the project's own noise and flicker runs, or from the applicable rule."),
    "environment.sound_power_dba": ("environment", "Sound power of each turbine", "dB(A)",
                                    "A generic value for a modern turbine of this class; no manufacturer's figure was used.",
                                    "The supplier's declared sound power for the turbine and mode chosen."),
    "environment.noise_limit_dba": ("environment", "Noise level used for screening at homes", "dB(A)",
                                    "A screening level. Limits differ by country, by time of day and by the measure used.",
                                    "The limit that applies to the site, entered with where it is written."),
    "environment.flicker_hours_limit": ("environment", "Shadow flicker hours a year used for screening", "hours",
                                        "A screening level on the astronomical worst case, widely used in first looks.",
                                        "The limit that applies to the site, entered with where it is written."),
    "environment.flicker_minutes_limit": ("environment", "Shadow flicker minutes a day used for screening", "minutes",
                                          "A screening level on the astronomical worst case, widely used in first looks.",
                                          "The limit that applies to the site, entered with where it is written."),
}

STEP_TITLES = {"data": "Mast data", "longterm": "Long-term correction", "map": "Wind map", "layout": "Layout and energy",
               "environment": "Noise and shadow flicker", "pack": "Environmental and permitting evidence",
               "uncertainty": "Uncertainty (long-term correction and energy)"}


def _at(d: dict, path: str):
    for part in path.split("."):
        if not isinstance(d, dict) or part not in d:
            return None
        d = d[part]
    return d


def _shown_value(value, unit: str) -> str:
    if value is None:
        return "not set"
    if isinstance(value, bool):
        return "on" if value else "off"
    if unit == "%":
        return f"{float(value):g} % ({slope_degrees(float(value)):.1f}°)"
    if unit == "":
        return f"{float(value):g}"
    return f"{float(value):g} {unit}"


def _row(step, label, value, unit, kind, source, shipped, basis, replace) -> dict:
    return {"step": step, "label": label, "value": value, "unit": unit, "kind": kind, "source": source, "shipped": shipped,
            "provisional": kind == ENGINEERING, "basis": basis, "to_replace": replace,
            "shown": _shown_value(value, unit) if not isinstance(value, str) else value,
            "shipped_shown": _shown_value(shipped, unit) if not isinstance(shipped, str) else shipped}


def project_rows(project, steps=None) -> list:
    """Every assumption behind the project's steps, each with its kind and where it came from. steps: only these."""
    from .energy import budget  # noqa: PLC0415
    from .project import DEFAULT_ALPHA, defaults  # noqa: PLC0415
    base, s = defaults(), project.s
    kinds = s.get("assumption_kinds") or {}          # {path: {"kind": ..., "source": ...}} entered by the user
    want = set(steps) if steps else None
    rows = []

    def add(path, step, label, unit, basis, replace):
        if want and step not in want:
            return
        value, shipped = _at(s, path), _at(base, path)
        mark = kinds.get(path) or {}
        if mark.get("kind") in (REGULATORY, VALIDATED) and mark.get("source"):
            kind, source = mark["kind"], mark["source"]
        elif value == shipped or value is None:
            kind, source = ENGINEERING, "the program's starting value (provisional)"
        else:
            kind, source = USER, mark.get("source") or "set in this project"
        rows.append({**_row(step, label, value, unit, kind, source, shipped, basis, replace), "path": path,
                     "marked": mark.get("kind") or ""})
        if path == "layout.rules.receptor_setback_m" and not project.homes_given():
            rows[-1]["shown"] = "no homes loaded: kept from none"

    if not want or "data" in want:
        a = _at(s, "data.shear_alpha")
        if a not in (None, ""):
            rows.append(_row("data", "Shear exponent used in place of the measured one", float(a), "", USER, "set in this project",
                             None, "Used for every height carried from the mast.", "Measured from two or more heights."))
        else:
            one_height = False
            try:
                one_height = str(project.alpha(project.climate())[1]).startswith("no shear measured")
            except Exception:  # noqa: BLE001 (no climate yet: nothing assumed)
                one_height = False
            if one_height:
                rows.append(_row("data", "Shear exponent (one height measured)", DEFAULT_ALPHA, "", ENGINEERING,
                                 "the program's starting value (provisional)", DEFAULT_ALPHA,
                                 "A power-law exponent often used for open land when only one height is measured.",
                                 "Measured from two or more heights on the mast."))
    for path, (step, label, unit, basis, replace) in PROJECT.items():
        add(path, step, label, unit, basis, replace)
    if not want or "layout" in want:
        lay = s.get("layout") or {}
        from .turbines import library  # noqa: PLC0415
        own = library.in_project(lay.get("turbine"))
        rows.append(_row("layout", "Turbine power and thrust curves", lay["turbine"] if own else "generic for the class (no manufacturer's curve)", "",
                         USER if own else ENGINEERING, "chosen from the turbine library on this computer" if own else "the program's working rule", "generic",
                         "The curves the user brought in, carried to the site's air density; their source is kept with the turbine." if own else
                         "Built from the rated power, rotor and hub height given; no manufacturer's curve enters the program.",
                         "The supplier's curves, used under the supplier's terms on the user's own computer."))
        given = {x["item"]: x for x in budget.losses_table(lay.get("losses"))}
        shipped = {x.item: x for x in budget.DEFAULT_LOSSES}
        for item, x in given.items():
            same = item in shipped and float(x["pct"]) == float(shipped[item].pct)
            rows.append(_row("layout", f"Loss: {item}", float(x["pct"]), "% of energy", ENGINEERING if same else USER,
                             "the program's starting value (provisional)" if same else "set in this project",
                             float(shipped[item].pct) if item in shipped else None, x.get("basis") or "",
                             "The project's own availability, electrical and curtailment figures."))
    if not want or want & {"longterm", "layout"}:
        rule = "the program's working rule"
        rows += [
            _row("uncertainty", "Uncertainty of carrying the mast's wind to a turbine",
                 f"{budget.H_BASE_PCT:g} % next to the mast, +{budget.H_PER_KM_PCT:g} % a km, +{budget.H_PER_50M_PCT:g} % for each 50 m of "
                 f"height difference, a quarter of the speed-up, ×{budget.H_COMPLEX_FACTOR:g} in complex terrain", "", ENGINEERING, rule, "",
                 "A developer's working rule for a screening flow model, not a value from a standard.",
                 "Replaced as wind maps are tested against withheld masts."),
            _row("uncertainty", "Uncertainty of carrying the wind to hub height",
                 f"{budget.V_BASE_PCT:g} % within the heights measured, +{budget.V_PER_10M_PCT:g} % for each 10 m above the top cup "
                 f"({budget.V_PER_10M_UNCLEAN_PCT:g} % where the profile is not clean)", "", ENGINEERING, rule, "",
                 "A developer's working rule.", "Replaced as vertical extrapolation is tested on public masts."),
            _row("uncertainty", "Uncertainty of the long-term correction",
                 _lt_rule(budget) + f"; {budget.REFERENCE_PCT:g} % more for relying on one reanalysis",
                 "", ENGINEERING, rule, "", "A developer's working rule.", "Replaced by the open benchmark of long-term correction."),
            _row("uncertainty", "Year-to-year variability of the mean wind speed", float(budget.DEFAULT_IAV_SPEED), "% of wind speed",
                 ENGINEERING, rule, float(budget.DEFAULT_IAV_SPEED), "A typical value used when the reference gives none.",
                 "The variability of the long-term reference at the site."),
        ] + [_row("uncertainty", f"Energy uncertainty: {k}", float(v), "% of energy", ENGINEERING, rule, float(v),
                  "A developer's working rule.", "Replaced by the turbine supplier's data and the project's own figures.")
             for k, v in budget.energy_terms_for((project.result("layout") or {}).get("turbine")).items()]
    return rows


def _lt_rule(budget) -> str:
    """The long-term term as words: 3 % with 12 calendar months or more, 6 % with 6 to 11, 10 % with fewer."""
    steps, parts = sorted(budget.LT_CORRECTED_PCT, reverse=True), []
    for i, (m, pct) in enumerate(steps):
        if i == 0:
            parts.append(f"{pct:g} % with {m} calendar months or more")
        elif m > 0:
            parts.append(f"{pct:g} % with {m} to {steps[i - 1][0] - 1}")
        else:
            parts.append(f"{pct:g} % with fewer")
    return ", ".join(parts)


def models_used(project) -> list:
    """The models the project's completed steps rest on, each with its evidence label and review line."""
    from . import models  # noqa: PLC0415
    s, res = project.s, project.s.get("results") or {}
    out = []

    def add(what, family, key):
        try:
            m = models.get(family, key)
        except Exception:  # noqa: BLE001 (a key the catalogue does not hold is left out, not guessed)
            return
        out.append({"what": what, "family": family, "key": key, "model": m.name, "label": m.label,
                    "review": (getattr(m, "review", "") or "").strip() or "none on record"})

    if res.get("data"):
        src = project.source() if hasattr(project, "source") else "mast"
        add("Wind at the site", "resource", {"atlas": "atlas_point", "table": "table"}.get(src, "mast"))
    if res.get("longterm"):
        add("Long-term correction", "longterm", "monthly_index")
    if res.get("map"):
        add("Wind across the site", "flow", res["map"].get("engine") or (s.get("map") or {}).get("engine") or "linear")
    if res.get("layout"):
        add("Wakes and energy", "wake", res["layout"].get("wake_model") or (s.get("layout") or {}).get("wake") or "niayifar")
    if res.get("environment"):
        add("Noise at homes", "noise", "iso9613")
        add("Shadow flicker", "flicker", "astronomical")
    return out


def rule_row(label, value, unit, basis, replace, run_value=None) -> dict:
    """One working value of a tool, for its result's table: the program's (provisional), or set for this run."""
    if run_value is not None and (value is None or float(run_value) != float(value)):
        return _row("tool", label, float(run_value), unit, USER, "set for this run", value, basis, replace)
    return _row("tool", label, value, unit, ENGINEERING, "the program's working rule (provisional)", value, basis, replace)


def rows_table(rows: list) -> dict:
    """A tool's assumptions as a table for its result."""
    return {"title": "Assumptions used", "head": ["Setting", "Value", "Kind", "From"],
            "rows": [[r["label"], r["shown"], r["kind"] + (" (provisional)" if r["provisional"] else ""), r["source"]] for r in rows],
            "note": "An engineering assumption is a working value for a first look: no regulation and no measurement stands behind it."}


def count_text(n: int, provisional: int) -> str:
    """'27 working values stand behind ...' in words that fit the counts."""
    if n == 0:
        return "No working value stands behind these calculations."
    head = f"{n} working value{'s stand' if n != 1 else ' stands'} behind the calculations covered here. "
    if provisional == n:
        what = ("All of them are" if n > 1 else "It is") + " the program's own starting value" + ("s" if n > 1 else "")
    elif provisional == 0:
        return head + ("All of them were" if n > 1 else "It was") + " set in this project."
    else:
        what = f"{provisional} of them {'are' if provisional > 1 else 'is'} the program's own starting value{'s' if provisional > 1 else ''}"
    tail = ((": provisional engineering assumptions, with no regulation and no measurement behind them, and none a requirement of "
             "any country.") if provisional > 1 else (": a provisional engineering assumption, with no regulation and no measurement "
                                                      "behind it, and not a requirement of any country."))
    tail += "" if provisional == n else f" The other {n - provisional} {'were' if n - provisional > 1 else 'was'} set in this project."
    return head + what + tail


def project_table(rows: list) -> dict:
    return {"title": "Assumptions used", "head": ["Step", "Setting", "Value", "Kind", "From"],
            "rows": [[STEP_TITLES.get(r["step"], r["step"]), r["label"], r["shown"],
                      r["kind"] + (" (provisional)" if r["provisional"] else ""), r["source"]] for r in rows],
            "note": "An engineering assumption is a working value for a first look: no regulation and no measurement stands behind it. "
                    "None of the program's starting values is a regulatory requirement of any country."}


def summary(project) -> dict:
    """Counts for the overview: how many assumptions are the program's provisional values, how many were set here."""
    rows = project_rows(project)
    return {"total": len(rows), "provisional": sum(r["provisional"] for r in rows),
            "user": sum(r["kind"] == USER for r in rows), "regulatory": sum(r["kind"] == REGULATORY for r in rows),
            "validated": sum(r["kind"] == VALIDATED for r in rows)}


def mark(project, path: str, kind: str, source: str = "") -> dict:
    """Say what one of the project's values is: a regulatory requirement (with where it is written), measurement-validated
    (with where the derivation can be read), or back to what the program finds by itself (an engineering assumption when it
    is the starting value, user-defined when it was changed). Changes no value and no result; the next reports carry it."""
    if path not in PROJECT:
        raise AssumptionError(f"{path!r} is not one of the project's assumptions. They are: {', '.join(PROJECT)}.")
    kind = str(kind or "").strip().lower()
    if kind not in KINDS:
        raise AssumptionError(f"{kind!r} is not a kind of value. Kinds: {', '.join(KINDS)}.")
    source = str(source or "").strip()
    if kind in (REGULATORY, VALIDATED) and not source:
        raise AssumptionError(f"{PROJECT[path][1]} is called a {kind}: say where that is written (source).")
    marks = dict(project.s.get("assumption_kinds") or {})
    if kind in (REGULATORY, VALIDATED):
        marks[path] = {"kind": kind, "source": source, "when": datetime.now().strftime("%Y-%m-%d %H:%M")}
    else:
        marks.pop(path, None)
    project.s["assumption_kinds"] = marks
    project.save()
    return next(r for r in project_rows(project) if r.get("path") == path)


def main(argv=None, say=print) -> int:
    """bohemian-wind assumptions PROJECT [--mark PATH --kind KIND --source TEXT]"""
    import argparse  # noqa: PLC0415

    from .project import Project, ProjectError  # noqa: PLC0415
    ap = argparse.ArgumentParser(prog="bohemian-wind assumptions",
                                 description="List the assumptions behind a project's steps, each said for what it is, or mark one.")
    ap.add_argument("project", help="project folder")
    ap.add_argument("--mark", metavar="PATH", help="the setting to mark, e.g. environment.noise_limit_dba")
    ap.add_argument("--kind", choices=KINDS, help="what the value is")
    ap.add_argument("--source", default="", help="where it is written: a regulation by name and clause, or a derivation")
    ap.add_argument("--json", action="store_true", help="print the rows as JSON")
    a = ap.parse_args(argv)
    try:
        project = Project.open(a.project)
        if a.mark:
            if not a.kind:
                raise AssumptionError("Give --kind with --mark.")
            row = mark(project, a.mark, a.kind, a.source)
            say(f"{row['label']}: {row['shown']}, {row['kind']} ({row['source']}).")
            return 0
        rows = project_rows(project)
    except (AssumptionError, ProjectError) as e:
        say(str(e))
        return 2
    if a.json:
        say(json.dumps(rows, indent=1, default=str))
        return 0
    say(count_text(len(rows), sum(r["provisional"] for r in rows)))
    for r in rows:
        say(f"  {STEP_TITLES.get(r['step'], r['step'])} | {r['label']}: {r['shown']} | {r['kind']}{' (provisional)' if r['provisional'] else ''}"
            f" | {r['source']}{' | ' + r['path'] if r.get('path') else ''}")
    return 0
