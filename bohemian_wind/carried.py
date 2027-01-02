"""What an earlier run of a tool in this project was given, and what it found, for the next tool that asks the same.

The length of the line, the cost table, the tariff, the demand, the parcels: several tools of one project need them, and each asked
for them again. A form that opens takes them from the newest run that had them, and says from which. Only the inputs named here are
carried, where they mean the same in both tools; what a project holds itself (its turbines, its homes, its own hourly output) comes
from the project and never from a run.
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

# one input under each name it has in the tools: {family: {tool: input}}
_ECON = ("cash_flow", "economics_study", "compare_projects")
_COSTS = ("design_chain", "cost_table", *_ECON)
LAND = ("parcels", "owner_change", "signed_land", "scenarios", "layout_search", "turbine_count", "layout_quiet_modes")          # the tools that are given parcels
FAMILIES = {
    "costs": {t: "costs" for t in _COSTS},
    **{k: {t: k for t in _ECON} for k in ("tariff_years", "after_per_mwh", "tariff_table", "tariff_rise_pct", "inflation_pct", "running_rise_pct", "start_year", "years", "ageing_pct", "build_pct",
                                          "first_years_pct", "curtailment_pct")},
    **{k: {t: k for t in ("design_chain", *_ECON)} for k in ("tariff_per_mwh", "return_pct")},
    "real_or_nominal": {t: "terms" for t in _ECON},
    "link_costs": {t: "link_costs" for t in ("economics_study", "compare_projects")},
    "line_km": {"design_chain": "line_km", "grid_connection": "length_km", "compare_projects": "line_km"},
    "voltages_kv": {"design_chain": "voltages_kv", "grid_connection": "voltages_kv"},
    **{k: {t: k for t in ("design_chain", "lengths")} for k in ("connection_lat", "connection_lon")},
    "connections": {"grid_connection": "alternatives"},
    "generation": {"storage": "generation", "generation_vs_demand": "generation", "line_rating": "generation", "hybrid_connection": "wind"},
    "generation_utc_offset_h": {"storage": "generation_utc_offset_h", "generation_vs_demand": "generation_utc_offset_h", "hybrid_connection": "wind_utc_offset_h"},
    "demand": {"storage": "demand", "generation_vs_demand": "demand"}, "demand_utc_offset_h": {"storage": "demand_utc_offset_h", "generation_vs_demand": "demand_utc_offset_h"},
    **{k: {"storage": k, "hybrid_connection": k} for k in ("power_mw", "energy_mwh", "round_trip_pct")},
    "solar": {"hybrid_connection": "solar"}, "solar_utc_offset_h": {"hybrid_connection": "solar_utc_offset_h"},
    "parcels": {t: "parcels" for t in LAND},
    "owners_table": {t: "terms" for t in LAND}, "status_words": {t: "status_words" for t in LAND},
    "entrance_lat": {"access_roads": "entrance_lat", "design_chain": "entrance_lat", "layout_search": "access_lat"},
    "entrance_lon": {"access_roads": "entrance_lon", "design_chain": "entrance_lon", "layout_search": "access_lon"},
    "existing_roads": {"access_roads": "existing_roads", "design_chain": "existing_roads"},
    "masts": {"several_masts": "masts", "mast_cross_check": "masts"},
    "neighbours": {t: "neighbours" for t in ("noise_receptors", "flicker_schedule", "visibility", "wake_study")},
    "viewpoints": {"visibility": "viewpoints"},
    "atlas_dir": {t: "atlas_dir" for t in ("compare_sites", "site_check", "wind_climate")},
    **{k: {"mcp_compare": k} for k in ("reference_1", "reference_2", "reference_3", "download", "mast_utc_offset_h")},
}
# what a run leaves behind that another tool takes as an input: {tool: {input: (the tool that made it, its file)}}
MADE = {t: {"quantities": ("design_chain", "quantities.csv"), "civil_bill": ("design_chain", "4 Civil quantities/bill_of_quantities.csv")} for t in ("cost_table", "cash_flow", "economics_study")}
LENGTHS_IN = ("quantities", "civil_bill", "collector", "grid")          # the inputs by which a cost tool is given lengths and quantities
# the clock of a series goes with the series, and with no other
CLOCK_OF = {"generation_utc_offset_h": "generation", "demand_utc_offset_h": "demand", "solar_utc_offset_h": "solar"}
MADE_HERE = ("tools", "layout", "layouts", "environment", "maps", "runs", "reports", "longterm", "converted", "permitting", "decision", "terrain", ".set-aside")      # folders the program fills
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def _runs(project) -> dict:
    """{tool: the folder of its newest run in the project}; runs on invented data are passed over."""
    from . import standing  # noqa: PLC0415
    now, out = standing.now(project), {}
    for t in sorted({t for f in FAMILIES.values() for t in f}):
        got = now.run_of(t)
        if got:
            out[t] = got[1]
    return out


def _when(rec: dict) -> str:
    """The run in words: its tool, and the day and the time."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})[T ](\d{2}:\d{2})", str(rec.get("at") or ""))
    return f"“{rec.get('title') or rec.get('tool')}”" + (f", {int(m.group(3))} {MONTHS[int(m.group(2)) - 1]}, {m.group(4)}" if m else "")


def _file(project, path: str) -> str | None:
    """A file of the user's own that still is where it was, or was found after a move. Not one that the program made in the project: that one
    comes from the project itself, as it stands now. A cost table that somebody keeps in the project's folder is his own."""
    from . import places  # noqa: PLC0415
    p = Path(path)
    if not p.exists():
        p = places.look(project, path) or p
    try:
        if not p.exists():
            return None
        inside = p.resolve().relative_to(project.folder.resolve()).parts if p.resolve().is_relative_to(project.folder.resolve()) else ()
        return None if len(inside) > 1 and inside[0] in MADE_HERE else str(p)
    except OSError:
        return None


def atlas_of(project) -> str | None:
    """The folder of the Global Wind Atlas that this project has: the one of its wind map or its wind without a mast, else the one that a tool was given last."""
    from . import standing  # noqa: PLC0415
    s = project.s
    own = [(s.get("map") or {}).get("gwa_dir"), (s.get("data") or {}).get("atlas_dir")]
    given = sorted((r for r in _runs(project).values() if (r.get("inputs") or {}).get("atlas_dir")), key=standing.given_at, reverse=True)
    return next((f for f in (_file(project, str(v)) for v in [*own, *(r["inputs"]["atlas_dir"] for r in given)] if v) if f), None)


def _line_found(rec: dict) -> float | None:
    """The length of the line as the design worked it out along its route."""
    try:
        with open(Path(str(rec.get("folder") or "-")) / "quantities.csv", newline="", encoding="utf-8") as fh:
            return next((round(float(r["quantity"]), 3) for r in csv.DictReader(fh) if r.get("item") == "line" and r.get("unit") == "km"), None)
    except (OSError, ValueError, KeyError, TypeError):
        return None


def of(project, tool: str, own=()) -> tuple:
    """({input: value}, {input: where it is from}) that earlier runs in this project have for a tool. own: the inputs that the project
    itself gives this tool."""
    from . import standing, toolbox  # noqa: PLC0415
    params = {p["key"]: p for t in toolbox.listing() if t["key"] == tool for p in t["params"]}
    mine = {fam: names[tool] for fam, names in FAMILIES.items() if tool in names and names[tool] in params}
    made_there = {k: v for k, v in MADE.get(tool, {}).items() if k in params}
    if not mine and not made_there:
        return {}, {}
    runs, values, said, by = _runs(project), {}, {}, {}
    for fam, key in sorted(mine.items(), key=lambda q: q[0] in CLOCK_OF):            # a series first, then its clock
        if key in own or (fam in CLOCK_OF and CLOCK_OF[fam] not in by):
            continue
        best = None
        for t, name in FAMILIES[fam].items():
            rec = runs.get(t)
            if fam in CLOCK_OF and rec is not by[CLOCK_OF[fam]]:
                continue
            v = (rec.get("inputs") or {}).get(name) if rec else None
            if rec and fam == "line_km" and t == "design_chain":
                v = _line_found(rec) or v                      # along the route, where a place was given and no length
            if v in (None, "") or (best and standing.given_at(rec) <= standing.given_at(best[1])):
                continue
            kind = params[key]["kind"]
            if kind in ("file", "folder"):
                v = _file(project, str(v))
            elif kind in ("number", "integer"):
                try:
                    v = int(float(v)) if kind == "integer" else float(v)
                except (TypeError, ValueError):
                    v = None
                lo, hi = params[key].get("low"), params[key].get("high")
                if v is not None and ((lo is not None and v < lo) or (hi is not None and v > hi)):
                    v = None
            elif kind == "choice" and v not in params[key]["choices"]:
                v = None
            if v not in (None, "") and v != params[key].get("default"):
                best = (v, rec)
        if best:
            values[key], said[key], by[fam] = best[0], f"As in {_when(best[1])}", best[1]
    if "connection_lat" in values and "connection_lon" in values:       # the place says it: a length beside it would be a second answer
        values.pop("line_km", None), said.pop("line_km", None)
    if values.get("alternatives"):
        values.pop("length_km", None), said.pop("length_km", None)
    got, from_ = _made(project, {k: v for k, v in made_there.items() if k not in own}, runs)
    return {**values, **got}, {**said, **from_}


def without_a_road(rec: dict | None) -> list:
    """The turbines that no road reached in a design. Its lengths and quantities would price them at nothing, so nothing is priced on them."""
    from .energy.record import data_of  # noqa: PLC0415
    try:
        return list(data_of(Path(str(rec["folder"]))).get("unreached") or []) if rec else []
    except (OSError, ValueError, KeyError):
        return []


def no_road_in(folder) -> list:
    """The same for a file that lies in the folder of a design or of one of its stages."""
    at = next((f for f in (Path(folder), Path(folder).parent) if f.name.startswith("design_chain_")), None)
    return without_a_road({"folder": str(at)}) if at else []


def not_whole(project, tool: str) -> str:
    """Why a cost tool does not get the lengths of the last design, though there is one: "" when it does, or when there is none."""
    if tool not in MADE:
        return ""
    gone = without_a_road(_runs(project).get("design_chain"))
    return "" if not gone else (f"The last run of “From the layout to its cost” found no road to {', '.join(gone[:6])}{' and more' if len(gone) > 6 else ''}. Its lengths and quantities would price the roads too low, "
                                "so they are not used. Until a road reaches every turbine, the costs stand on rough lengths.")


def _made(project, made: dict, runs: dict) -> tuple:
    from . import standing  # noqa: PLC0415
    now, values, said = standing.now(project), {}, {}
    for key, (t, name) in made.items():
        rec = runs.get(t)
        if rec and now.file_stands(rec, name) and not without_a_road(rec):               # worked out for the layout of now, and for no other
            values[key], said[key] = str(Path(str(rec["folder"])) / name), f"Made by {_when(rec)}"
    return values, said


def made(project, tool: str) -> tuple:
    """({input: file}, {input: where it is from}): the lengths and the quantities that the design of this project's layout gave, for a cost tool."""
    return _made(project, MADE.get(tool, {}), _runs(project))
