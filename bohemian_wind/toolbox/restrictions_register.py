"""The restrictions register of a project, as a list with what is open in it. No verdict: it says what is written, not whether it is met."""
from __future__ import annotations

from pathlib import Path

from .. import register as reg
from .. import confidential, standards
from ..environment import baseline as bl
from ..environment import restrictions as R
from . import Param, Tool, ToolError, register
from .review import open_project


def _example(folder: Path) -> dict:
    from .. import demo  # noqa: PLC0415
    from ..environment import invented_site  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    m_lat, m_lon = demo.LAT - invented_site.LAT, demo.LON - invented_site.LON

    def moved(s: dict) -> dict:
        shift = lambda q: (q[0] + m_lat, q[1] + m_lon)      # noqa: E731
        return {**s, "feature": "", "coords": [[shift(q) for q in ring] for ring in s["coords"]] if s["kind"] == "polygon" else [shift(q) for q in s["coords"]]}
    for r in invented_site.records():
        reg.put(p, {**{k: v for k, v in r.items() if k not in ("shapes", "features")}, "shapes": [moved(s) for s in r["shapes"]]})
    return {"project": str(p.folder)}


def run(a: dict, out: Path, log) -> dict:
    from ..project import ProjectError  # noqa: PLC0415
    p = open_project(a["project"])
    try:
        rows, book = confidential.veil(p).rows, reg.register(p)
        dom = R.domain_key(a.get("domain"))
        found = reg.check(p)
        files = reg.write_out(p, out)
        std = standards.page(p, rows, True)
    except (ProjectError, bl.BaselineError) as e:
        raise ToolError(str(e)) from e
    if dom:
        rows = [r for r in rows if r["domain"] == dom]
    log(f"{len(rows)} entries.")
    live = [r for r in rows if r["status"] != "superseded"]
    ids = {r["id"] for r in rows}
    found = [x for x in found if x["id"] in ids]
    n = lambda what: sum(1 for x in found if x["what"] == what)      # noqa: E731
    firm = [r for r in live if r["maturity"] in ("agreed", "condition")]
    row = lambda r: [r["id"], r["name"], R.LIMITS[r["limit"]][0], R.rule_text(r), R.applies_text(r), R.who_text(r), R.MATURITY[r["maturity"]], R.STATUS[r["status"]], R.paper_text(r), r["until"]]      # noqa: E731
    return {
        "headline": f"The register holds {len(live)} restriction{'s' if len(live) != 1 else ''}" + (f" under {R.DOMAINS[dom].lower()}" if dom else "") + f": {n('not known')} with a value not known, {n('disputed')} disputed, {n('recorded')} recorded and not checked by the program."
                    if rows else "The register holds nothing yet" + (f" under {R.DOMAINS[dom].lower()}." if dom else "."),
        "tiles": [{"k": "Conditions and promises", "v": str(len(firm)), "s": "agreed, or a condition of an authority"}, {"k": "Not known", "v": str(n("not known")), "s": "to ask"}, {"k": "Dates", "v": str(n("date")), "s": "past, or ending soon"}],
        "tables": [{"title": R.DOMAINS.get(d, "Without a domain"), "head": ["ID", "Name", "What is limited", "The rule", "Holds for", "Set by", "Maturity", "Status", "Paper", "Valid until"], "rows": [row(r) for r in rows if r["domain"] == d]}
                   for d in (*R.DOMAINS, "") if any(r["domain"] == d for r in rows)]
                  + [{"title": "Four published numbers beside the layout", "head": ["Number", "Value", "For the layout", "Why", "Source"], "rows": [[q["name"], q["value"], q["state"], q["why"], q["source"]] for q in std["numbers"]],
                      "note": "Published by the World Bank Group for wind energy in 2015. Which rules hold for this project is for its authorities and financiers to say."}]
                  + ([{"title": "Conditions and promises", "head": ["ID", "Name", "What was agreed or asked", "Set by", "Paper", "Valid until", "By its dates"], "rows": [[q["id"], q["name"], q["rule"], q["who"], q["paper"], q["until"], q["time"]] for q in std["conditions"]]}] if std["conditions"] else [])
                  + [{"title": "What a reviewer asks", "head": ["Standard", "Applies", "Answered yes", "No", "Not known"], "rows": [[f"{s['key']} {s['title']}", s["applies"]["state"], *(sum(q["state"] == k for q in s["questions"]) for k in standards.ANSWERS)] for s in std["standards"]],
                      "note": f"{standards.EXAMPLES} Every question with its answer and paper is in reviewer_questions.csv."}]
                  + ([{"title": "What is open in it", "head": ["ID", "Name", "What"], "rows": [[x["id"], x["name"], x["text"]] for x in found]}] if found else []),
        "cautions": files["said"],
        "notes": ["The register says what others have set and on which paper. It does not say that a requirement is met.",
                  f"Its file in the project: {book['file'].name}." if book["file"] else "It has no file yet: the first change on the page writes one."],
        "files": files["files"],
        "data": {"entries": [reg.words(r) for r in rows], "found": found, "numbers": std["numbers"], "standards": std["standards"], "conditions": std["conditions"]},
        "models_used": []}


register(Tool(
    "restrictions_register", "Restrictions register", "Design",
    "Every restriction the project has recorded, by domain: what is limited, by what rule, who set it and on which paper, with what is not known, disputed or past its date.",
    [Param("project", "Project folder", "folder", required=True, help="A Bohemian Wind project (the folder with project.json)."),
     Param("domain", "Only one domain", "choice", choices=("", *R.DOMAINS.values()), default="", help="Empty: all fifteen.")],
    run, gives="The register as tables by domain, what is open in it, and the same as a spreadsheet and a map file.", label="Experimental", example=_example))
