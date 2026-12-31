"""Decide: the evidence lines of a project and its one-page decision record."""
from __future__ import annotations

from pathlib import Path

from .. import decide
from .. import evidence as ev
from . import Param, Tool, ToolError, common, register

PROJECT = Param("project", "Project folder", "folder", required=True, help="A Bohemian Wind project (the folder with project.json).")


def open_project(folder):
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        return Project.open(folder)
    except ProjectError as e:
        raise ToolError(str(e)) from e


def _example(folder: Path) -> dict:
    return {"project": str(common.example_project(folder, "data").folder)}


def run_record(a: dict, out: Path, log) -> dict:
    from ..project import ProjectError  # noqa: PLC0415
    p = open_project(a["project"])
    said = {}
    for part in str(a.get("confirmed") or "").replace(";", ",").split(","):
        if part.strip():
            if ":" not in part and "=" not in part:
                raise ToolError(f"A confirmation reads 'topic: absent' or 'topic: present'; {part.strip()!r} does not.")
            k, v = part.replace("=", ":").split(":", 1)
            said[k.strip().lower().replace(" ", "_")] = {"state": v.strip().lower(), "by": a.get("confirmed_by") or "",
                                                         "date": a.get("confirmed_date") or "", "note": a.get("confirmed_note") or ""}
    try:
        if said:
            p.update("evidence", said)
        decision = {k: a.get(k2) for k, k2 in (("decision", "decision"), ("by", "decided_by"), ("date", "decided_date"), ("review", "next_review"))
                    if a.get(k2)}
        rec = decide.record(p, str(a.get("question") or ""), decision or None)
    except (ProjectError, ev.EvidenceError) as e:
        raise ToolError(str(e)) from e
    (out / "decision_record.html").write_text((p.folder / rec["file"]).read_text(encoding="utf-8"), encoding="utf-8")
    c, lines = rec["counts"], rec["lines"]
    return {
        "headline": f"{len(lines)} topics: {c[ev.PRESENT]} confirmed present, {c[ev.ABSENT]} confirmed absent, {c[ev.NONE_MAPPED]} none mapped, "
                    f"{c[ev.PARTLY]} known in part, {c[ev.CONFLICTING]} conflicting, {c[ev.UNKNOWN]} unknown. The record is one page.",
        "tiles": [{"k": s.capitalize(), "v": str(c[s]), "s": ev.MEANING[s]} for s in ev.STATES],
        "tables": [{"title": "What is known", "head": ["Topic", "State", "Found", "Confidence", "Source"],
                    "rows": [[x["topic"], x["state"], "" if x["count"] is None else x["count"], x["confidence"], x["source"]] for x in lines],
                    "note": "'None mapped' means the source holds none: it does not confirm that none is there."},
                   {"title": "The figures", "head": ["Figure", "Value", "From"], "rows": [list(f) for f in rec["facts"]]}],
        "cautions": rec["open"][:12],
        "notes": ["There is no overall score: a score hides which line is weak.",
                  f"The record is also kept in the project: {rec['file']}."],
        "files": [{"file": "decision_record.html", "what": "One page: the question, the figures, the evidence, what is open, the decision"}],
        "data": {"counts": c, "lines": lines, "open": rec["open"]}, "models_used": [],
    }


register(Tool(
    "decision_record", "Evidence and decision record", "Decide",
    "What a project knows, topic by topic (confirmed, none mapped, known in part, conflicting, unknown), and a one-page record for the decision.",
    [PROJECT, Param("question", "The question being decided", "text"),
     Param("confirmed", "What a person has checked", "text",
           help="For example 'aviation: absent, protected: present'. Topics: " + ", ".join(decide.TOPIC_KEYS) + ". Kept in the project."),
     Param("confirmed_by", "Checked by", "text"), Param("confirmed_date", "Checked on", "text"),
     Param("confirmed_note", "How it was checked", "text"),
     Param("decision", "The decision", "text", advanced=True), Param("decided_by", "Decided by", "text", advanced=True),
     Param("decided_date", "Date of the decision", "text", advanced=True), Param("next_review", "Next review", "text", advanced=True)],
    run_record, gives="An evidence line for every topic and a one-page decision record, kept in the project.", label="Experimental",
    example=_example))


def run_report(a: dict, out: Path, log) -> dict:
    from .. import review  # noqa: PLC0415
    from ..project import ProjectError  # noqa: PLC0415
    p = open_project(a["project"])
    try:
        rep = review.report(p)
    except ProjectError as e:
        raise ToolError(str(e)) from e
    (out / "consolidated_report.html").write_text((p.folder / rep["file"]).read_text(encoding="utf-8"), encoding="utf-8")
    st, figs = rep["stages"], rep["figures"]
    n_open = sum(len(s["open"]) for s in st)
    return {
        "headline": "; ".join(f"{s['title'].split(':')[0]}: {s['state']}" for s in st) + f". {n_open} open point{'s' if n_open != 1 else ''}.",
        "tiles": [{"k": s["title"], "v": s["state"], "s": f"{len(s['open'])} open"} for s in st],
        "tables": [{"title": "Every figure and where it comes from", "head": ["Figure", "Value", "Step", "Run", "Inputs mark", "Out of date"],
                    "rows": [[f["label"], f["text"], f["step"], f["ran_at"] or "", f["inputs_mark"], f["stale"]] for f in figs]}],
        "cautions": [f"{s['title'].split(':')[0]}: {o}" for s in st for o in s["open"]][:15],
        "notes": [f"The report is also kept in the project: {rep['file']}.", "A stage has a state and its open points, never a score."],
        "files": [{"file": "consolidated_report.html", "what": "Stage reviews, every figure with its trace, and what is known about the site"}],
        "data": {"stages": [{k: s[k] for k in ("key", "state", "open")} for s in st], "figures": figs}, "models_used": [],
    }


register(Tool(
    "project_report", "Stage reviews and consolidated report", "Decide",
    "One report for a project: each stage with its state and open points, and every figure with the step, the run and the inputs it comes from.",
    [PROJECT], run_report, gives="A one-file report, and the stage states with what is still open.", label="Experimental", example=_example))
