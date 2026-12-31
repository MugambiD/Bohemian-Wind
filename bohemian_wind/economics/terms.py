"""The economic terms of a project: the return, the life, the ageing, the years of construction, the tariff and the cost table.

One place holds them: "economics" in project.json. Every tool that works out a cost reads them there, so that two figures for one layout differ
only where something else differs. What is typed in the form of one tool counts for that run. The first value that somebody gives for a term
nobody has set yet becomes the project's own.

[COMPLIANCE] The terms are the user's. The starting values are provisional working values, and there is no starting value for a price. A
comparison of options, not a financial model and not for financing decisions.
"""
from __future__ import annotations

from pathlib import Path

from ..definitions import start

SECTION = "economics"
START = {"return_pct": start("return_wanted"), "years": start("project_life"), "ageing_pct": start("ageing"), "build_pct": start("years_of_construction")}            # where every project starts
GIVEN = ("tariff_per_mwh", "costs")                                                       # nothing to start from: the program holds no price
MORE = ("first_years_pct", "curtailment_pct", "tariff_years", "after_per_mwh", "tariff_table", "tariff_rise_pct", "inflation_pct", "terms", "running_rise_pct", "start_year")
PLAIN = {"curtailment_pct": start("curtailment"), "terms": start("real_or_nominal"), "running_rise_pct": start("rise_of_running_costs")}               # of these, what says the same as nothing at all
KEYS = (*START, *GIVEN, *MORE)
PAID = ("tariff_per_mwh", "tariff_years", "after_per_mwh", "tariff_table", "tariff_rise_pct", "start_year")          # what is earned: the cost of energy does not move with it
FILES = ("costs", "tariff_table")
WHOLE = ("cash_flow", "economics_study", "compare_projects")                              # the tools that work with all of them
SOME = {"design_chain": (*START, *GIVEN), "cost_table": ("costs",), "project_economics": (*START, "tariff_per_mwh"), "loss_budget": ("years",),
        "collector_network": ("return_pct", "years"), "grid_connection": ("return_pct", "years"), "parcels": ("tariff_per_mwh",),
        **{t: ("return_pct", "years", "tariff_per_mwh") for t in ("owner_change", "signed_land", "turbine_count", "layout_search")}}
SET = "set"                                  # beside the terms: those that somebody has set


def of_tool(tool: str) -> tuple:
    """The terms that a tool takes, by the names of its own inputs. "years" and "terms" mean something else in other tools."""
    return KEYS if tool in WHOLE else SOME.get(tool, ())


def fresh() -> dict:
    return {**START, **dict.fromkeys((*GIVEN, *MORE)), SET: []}


def of(project) -> dict:
    """The terms as they stand: {name: value}, without those that nobody has given and that have no starting value. A file by its full path."""
    held = project.s.get(SECTION) or {}
    out = {k: v for k in KEYS for v in [held.get(k)] if v not in (None, "")}
    return {**START, **out, **{k: str(project.resolve(out[k])) for k in FILES if k in out}}


def is_set(project, key: str) -> bool:
    """Whether somebody has given this term. The starting value of one that nobody touched gives way to what a run was given."""
    return key in ((project.s.get(SECTION) or {}).get(SET) or [])


def build_shares(text) -> tuple:
    """The share of the capital in each year of construction, from "40, 60"."""
    parts = [x for x in str(text or "").replace("%", " ").replace(";", ",").replace(" ", ",").split(",") if x]
    return tuple(float(x) / 100.0 for x in parts) or (1.0,)


def _param(key: str) -> dict:
    """The input of the tool "Yearly cash flow" that this term is: its label, its unit, its limits."""
    from .. import toolbox  # noqa: PLC0415
    return next(p for t in toolbox.listing() if t["key"] == "cash_flow" for p in t["params"] if p["key"] == key)


def checked(values: dict) -> dict:
    """The values as they are kept: numbers within the limits of the tools. An empty one goes back to its starting value, or to none."""
    from ..project import ProjectError  # noqa: PLC0415
    out = {}
    for k, v in values.items():
        if k not in KEYS:
            raise ProjectError(f"There is no economic term {k!r}. There are: {', '.join(KEYS)}.")
        if v is None or not str(v).strip():
            out[k] = START.get(k)
            continue
        p = _param(k)
        if p["kind"] in ("number", "integer"):
            try:
                n = float(v)
            except (TypeError, ValueError):
                raise ProjectError(f"{p['label']} must be a number, not {v!r}.") from None
            lo, hi = p.get("low"), p.get("high")
            if n != n or (lo is not None and n < lo) or (hi is not None and n > hi):
                raise ProjectError(f"{p['label']} must be between {lo:g} and {hi:g}{' ' + p['unit'] if p.get('unit') else ''}.")
            if p["kind"] == "integer" and n != int(n):
                raise ProjectError(f"{p['label']} must be a whole number.")
            out[k] = int(n) if p["kind"] == "integer" else n
        elif p["kind"] == "choice":
            if v not in p["choices"]:
                raise ProjectError(f"{p['label']} is one of {', '.join(p['choices'])}, not {v!r}.")
            out[k] = v
        else:
            out[k] = str(v).strip()
        if k == "build_pct":
            try:
                shares = build_shares(out[k])
            except ValueError:
                raise ProjectError(f"{p['label']}: {v!r} was not understood. Write per cents with commas between them, for example 30, 70.") from None
            if min(shares) < 0 or abs(sum(shares) - 1.0) > 1e-6:
                raise ProjectError(f"{p['label']}: the shares must add up to 100 %, and {v} comes to {100 * sum(shares):g} %.")
    return out


def put(project, values: dict, section: dict | None = None) -> dict:
    """The project's section with these values in it, and with the note of which of them somebody has set. A file inside the project's folder
    is kept by its way from there: it goes with the folder."""
    now = {**fresh(), **((project.s.get(SECTION) or {}) if section is None else section)}
    got = checked(values)
    for k in FILES:
        if got.get(k):
            p = Path(got[k])
            if p.is_absolute() and p.resolve().is_relative_to(project.folder.resolve()):
                got[k] = p.resolve().relative_to(project.folder.resolve()).as_posix()
    now.update(got)
    given = {k for k in got if values.get(k) is not None and str(values[k]).strip()}
    now[SET] = [k for k in KEYS if k in given or (k in (now.get(SET) or []) and k not in got)]
    return now


def describe() -> dict:
    """For the screen: which terms each tool takes, and the inputs that the terms are, as the tools have them."""
    return {"of": {t: list(of_tool(t)) for t in (*WHOLE, *SOME)}, "fields": [_param(k) for k in KEYS], "more": list(MORE)}


def in_words(values: dict) -> str:
    """Terms with their values, for a line on the screen."""
    said = []
    for k, v in values.items():
        p = _param(k)
        said.append(f"{p['label']}: {Path(str(v)).name if k in FILES else v if isinstance(v, str) else f'{v:g}'}{' ' + p['unit'] if p.get('unit') else ''}")
    return "; ".join(said)


def adopted(project, tool: str, values: dict) -> dict:
    """The terms in the inputs of a tool that nobody has set in this project yet, where they say something else than the project does: they
    become the project's own, so that no other tool has to be told."""
    here = of(project)
    return {k: values[k] for k in of_tool(tool) if values.get(k) not in (None, "") and not is_set(project, k) and not same(values[k], here.get(k, PLAIN.get(k)))}


def filled(tool: str, values: dict) -> dict:
    """The inputs of a cost tool that is run in a project, on the command line or by an assistant: what was not typed comes from the project.
    Its terms, its cost table, and the lengths and quantities of the design of its layout. A form on the screen shows them before it runs."""
    names = of_tool(tool)
    if not names or not values.get("project"):
        return values
    from .. import carried  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        project = Project.open(values["project"])
    except (ProjectError, OSError, ValueError):
        return values                                      # the tool itself says what is wrong with it
    out = {k: v for k, v in of(project).items() if k in names and not (k in FILES and not Path(v).is_file())}
    if not any(values.get(k) for k in ("quantities", "civil_bill", "collector", "grid")):
        out.update(carried.made(project, tool)[0])
    return {**out, **{k: v for k, v in values.items() if v not in (None, "")}}


def same(a, b) -> bool:
    """Whether two values of a term say the same: 8 and 8.0, "40,60" and "40, 60", an empty one and none."""
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return "".join(str(a if a is not None else "").split()).replace(";", ",") == "".join(str(b if b is not None else "").split()).replace(";", ",")


def taken_over(project) -> dict:
    """The section of a project from before it had one: the life and the return beside the costs of its layout, and what the newest run of a tool
    was given for the rest. Nothing is asked again, and nothing is written until the project is saved."""
    from .. import carried  # noqa: PLC0415
    old, values = project.s["layout"].get("costs") or {}, {}
    try:
        values.update({k: v for k, v in carried.of(project, "cash_flow")[0].items() if k in KEYS})
    except Exception:  # noqa: BLE001  (a record that cannot be read gives nothing)
        values = {}
    for k, was in (("years", "years"), ("return_pct", "discount_pct")):
        if old.get(was) not in (None, "") and k not in values:
            values[k] = old[was]
    out = fresh()
    for k, v in values.items():                       # one by one: a value that a later limit refuses does not take the others along
        try:
            out = put(project, {k: v}, out)
        except Exception:  # noqa: BLE001
            continue
    return out
