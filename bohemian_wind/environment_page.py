"""The page of Environmental and social screening in its seven parts, and what each part needs beside the assessment itself.

The parts are no steps: none has to come before another. The list here is the one list of them: the module page, the page of the
baseline, the Word record and the guide take it from here, as they take the fifteen domains from environment/restrictions.py and the
things to look for from environment/domains.json.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import confidential, libraries, modules, register, standards, works_held, workflows
from .environment import baseline as bl
from .environment import baseline_study as bs
from .environment import restrictions as R
from .modules import ENVIRONMENT_PARTS as PARTS

DOMAIN_FILE = Path(__file__).with_name("environment") / "domains.json"


def domains() -> list:
    """The fifteen domains in their order: what to look for, what a study covers, where the list comes from, and the categories under each."""
    given = {d["key"]: d for d in json.loads(DOMAIN_FILE.read_text(encoding="utf-8"))["domains"]}
    return [{"key": k, "label": label, **{q: given[k][q] for q in ("look", "study", "sources")}, "categories": [c.key for c in bl.CATEGORIES if R.DOMAIN_OF.get(c.key) == k]} for k, label in R.DOMAINS.items()]


def lists() -> dict:
    """The fixed lists of the register, for its form."""
    pairs = lambda d: [[k, v[0] if isinstance(v, tuple) else v] for k, v in d.items()]      # noqa: E731
    return {"limits": [[k, v[0], v[1]] for k, v in R.LIMITS.items()], "forms": [[k, v[0], v[1]] for k, v in R.FORMS.items()], "works": pairs(R.WORKS), "from": pairs(R.FROM), "to": pairs(R.TO), "set_by": pairs(R.SET_BY),
            "maturity": pairs(R.MATURITY), "status": pairs(R.STATUS), "stages": [[str(k), v] for k, v in enumerate(R.STAGES)] if isinstance(R.STAGES, (tuple, list)) else pairs(R.STAGES), "asked": list(bl.ASKED), "datum": pairs(R.DATUM), "units": pairs(R.UNITS),
            "confidential": [[k, v, R.CONFIDENTIAL_TEXT.get(k, "")] for k, v in R.CONFIDENTIAL.items()], "domains": pairs(R.DOMAINS), "rule_fields": [list(x) for x in libraries.RULE_FIELDS], "how_read": list(libraries.HOW_READ)}


def values(b: bl.Baseline | None) -> dict:
    """{category: the published values that could inform it}, for the categories in the baseline and those whose distance is asked."""
    keys = {i.category for i in b.items} | set(bl.ASK_FIRST) if b is not None else set(bl.ASK_FIRST)
    return {k: [libraries.shown(v) for v in vs] for k in keys if (vs := libraries.values(k))}


def tools(project) -> dict:
    """{tool: its latest run in the project}: when, and its headline."""
    out = {}
    for _, _, items in PARTS:
        for i in items:
            rec = workflows.latest_tool_run(project, i[5:]) if i.startswith("tool:") else None
            if rec and isinstance(rec.get("result"), dict):
                out[i[5:]] = {"at": rec.get("at") or "", "headline": rec["result"].get("headline") or ""}
    return out


def clock(project) -> dict | None:
    """The stops on one clock, from the latest run of their tool, and whether a tool it rests on has run since."""
    rec = workflows.latest_tool_run(project, "stops_one_clock")
    if not rec:
        return None
    newer = [t for t in ("wildlife_stops", "flicker_schedule", "noise_receptors") if (r := workflows.latest_tool_run(project, t)) and str(r.get("at") or "") > str(rec.get("at") or "")]
    late = str((project.result("layout") or {}).get("at") or "") > str(rec.get("at") or "")
    return {"at": rec.get("at") or "", "headline": rec["result"].get("headline") or "", "stale": bool(newer) or late, **rec["result"].get("data", {})}


def build(project, a: dict | None, b: bl.Baseline | None) -> dict:
    """What the seven parts show beside the assessment."""
    S = (project.s.get("study") or {})
    rows = project.restrictions(b)
    v = confidential.veil(project, b, rows) if confidential.is_veiled(project) else None
    secret = confidential.settings(project)
    env = project.result("environment")
    return {
        "parts": modules.parts(), "domains": domains(), "lists": lists(), "values": values(b), "not_opened": libraries.not_opened(),
        "reaches": [{"key": k, "label": q[0], "km": km, "start": q[1], "why": q[2]} for k, q in libraries.REACHES.items() for km in (libraries.reaches(S.get("reach"))[k],)], "world_heritage": libraries.WORLD_HERITAGE,
        "rules": [{**r, "source": libraries.rule_source(r)} for r in _rules()], "standards": standards.page(project, rows), "tools": tools(project), "clock": clock(project),
        "screening": None if not env else {"at": env.get("at") or "", "stale": bool(project.stale_reason("environment")), "homes": (env.get("noise") or {}).get("n_receptors"), "over": (env.get("noise") or {}).get("over_limit"), "limit": (env.get("noise") or {}).get("limit_dba"),
                                         "highest": (env.get("noise") or {}).get("highest_dba"), "flicker_over": (env.get("flicker") or {}).get("over_limit"), "hours": (env.get("flicker") or {}).get("highest_hours")},
        "secret": {"features": secret["features"], "cell_m": secret["cell_m"], "folder": confidential.FOLDER, "said": v.said if v is not None else "",
                   "entries": [{"code": e.code, "way": e.way, "way_text": R.CONFIDENTIAL[e.way], "id": e.feature or e.record["id"], "kind": "feature" if e.feature else "restriction", "own": bool(e.feature) or bool(e.record.get("confidential"))} for e in v.entries] if v is not None else []},
        "grounds": {k: q["label"] for k, q in {w: {"label": works_held.GROUND[w]} for w in works_held.GROUND}.items()}, "words": {"by": bs.BY, "only": bs.ONLY, "all": bs.ALL},
        "records": {r["id"]: {**{k: q for k, q in r.items() if k != "shapes"}, "drawn": [s["kind"] for s in r["shapes"] if not s["feature"]]} for r in rows}, "changes": _changes(project), "foundation_m": S.get("foundation_m"),
    }


def _rules() -> list:
    try:
        return libraries.rules()
    except libraries.LibraryError:
        return []


def _changes(project, most: int = 40) -> list:
    """The latest changes of the register, the newest first: when, which entry, what, and how it stood before."""
    out = []
    for c in reversed(register.register(project)["changes"][-most:]):
        out.append({"at": c.get("at"), "id": c.get("id"), "name": c.get("name"), "what": c.get("what"), "note": c.get("note") or "", "was": R.rule_text(register.from_feature(c["was"])) if isinstance(c.get("was"), dict) and c["was"].get("properties") else ""})
    return out


# ---------- what the page sends ----------

def actions(project, what: str, d: dict):
    """One change from the page: (whether it was one of these, what was done)."""
    from . import baselines as B  # noqa: PLC0415
    t = lambda k: str(d.get(k) if d.get(k) is not None else "").strip()      # noqa: E731
    does = {
        "restriction": lambda: _told(register.put(project, d.get("fields") or {}, t("note"))), "restriction-drop": lambda: _told(register.drop(project, t("id"), t("note"))),
        "settle": lambda: _told(register.settle(project, t("id"), t("status"), t("paper"), t("note"))), "milestone": lambda: register.close_milestone(project, t("name"), t("stage") or None),
        "restriction-file": lambda: register.bring(project, t("file")), "restriction-write": lambda: _written(project), "restriction-table": lambda: _table(project, bool(d.get("example"))), "stage": lambda: B.set_stage(project, t("stage")), "soon-days": lambda: B.set_soon_days(project, t("days")),
        "foundation": lambda: B.set_foundation(project, t("m")), "leave-open": lambda: B.leave_open(project, t("key")), "take-value": lambda: B.take_value(project, t("key"), t("value")), "reach": lambda: B.set_reach(project, t("key"), t("km")),
        "rule-save": lambda: libraries.save_rule(d.get("fields") or {}), "rule-drop": lambda: libraries.drop_rule(t("id")), "secret": lambda: confidential.set_feature(project, t("id"), t("way")), "secret-cell": lambda: confidential.set_cell(project, t("m")),
        "applies": lambda: standards.set_applies(project, t("key"), t("state"), t("paper")), "answer": lambda: standards.set_answer(project, t("key"), t("state"), t("paper"), t("note")),
        "question": lambda: standards.put_question(project, t("standard"), t("text"), t("key")), "question-drop": lambda: standards.drop_question(project, t("key")), "questions-back": lambda: standards.bring_back(project),
        "noise-basis": lambda: standards.set_noise(project, d.get("wind_ms"), d.get("height_m"), d.get("la90_off_db")),
    }
    if what not in does:
        return False, None
    from .project import ProjectError  # noqa: PLC0415
    try:
        return True, does[what]()
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e


def _told(r: dict) -> dict:
    return {"id": r["id"], "name": r["name"], "rule": R.rule_text(r)}


def _table(project, example: bool) -> dict:
    """An empty table with every column, or one with the entries of an invented site, beside the files the page writes."""
    f = project.path("constraints", "assessment", "restrictions_example.csv" if example else "restrictions_empty.csv")
    f.write_text(register.template_csv(example), encoding="utf-8-sig")
    return {"folder": project.rel(f.parent), "files": [{"file": f.name, "what": "The entries of an invented site: one for each kind of limit and each form of rule" if example else "An empty table with every column, to be filled in and brought"}], "said": []}


def write_all(project) -> dict:
    """The baseline as it was assessed, and with it the register, the four numbers and the lists of the last part: one folder to take away."""
    from . import baselines as B  # noqa: PLC0415
    got = B.write(project)
    return {**got, "files": [*got["files"], *(_written(project)["files"] if register.records(project) else [])]}


def _written(project) -> dict:
    got = register.write_out(project)
    return {**got, "folder": project.rel(Path(got["folder"]))}
