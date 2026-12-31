"""What is known about a site, said the same way everywhere.

Six states, kept apart on purpose. "None mapped" is not "confirmed absent": a map that shows no homes may be a map
nobody drew. Only a person who looked (on the ground, or in a register) can confirm an absence.

    confirmed present   a source shows it, or a person confirmed it
    confirmed absent    a person checked and found none
    none mapped         the source was asked and holds none: not the same as none there
    known in part       a source holds some of it and leaves the rest open: parcels on record, and not all of them signed
    conflicting         two sources, or a source and a person, disagree
    unknown             nothing was asked, or the question could not be answered

Each line also carries where it comes from, how much of the site the source covers, and a confidence (High, Moderate,
Low, Unassessed). There is no single site score: a score hides which line is weak.
"""
from __future__ import annotations

from datetime import datetime
from html import escape

PRESENT, ABSENT, NONE_MAPPED, PARTLY, CONFLICTING, UNKNOWN = ("confirmed present", "confirmed absent", "none mapped", "known in part", "conflicting", "unknown")
STATES = (PRESENT, ABSENT, NONE_MAPPED, PARTLY, CONFLICTING, UNKNOWN)
HIGH, MODERATE, LOW, UNASSESSED = "High", "Moderate", "Low", "Unassessed"
CONFIDENCE = (HIGH, MODERATE, LOW, UNASSESSED)
MEANING = {
    PRESENT: "A source shows it, or a person confirmed it.",
    ABSENT: "A person checked and found none.",
    NONE_MAPPED: "The source was asked and holds none. That is not the same as none being there.",
    PARTLY: "A source holds some of it, and a part is open: the note says which.",
    CONFLICTING: "Two sources, or a source and a person, disagree: settle it before relying on either.",
    UNKNOWN: "Nothing was asked, or the question could not be answered.",
}


class EvidenceError(ValueError):
    pass


def line(topic: str, state: str, source: str = "", coverage: str = "", confidence: str = UNASSESSED, note: str = "",
         count: int | None = None, key: str = "") -> dict:
    if state not in STATES:
        raise EvidenceError(f"Unknown evidence state {state!r}.")
    if confidence not in CONFIDENCE:
        raise EvidenceError(f"Unknown confidence {confidence!r}.")
    return {"key": key or topic.lower().replace(" ", "_"), "topic": topic, "state": state, "source": source, "coverage": coverage,
            "confidence": confidence, "note": note, "count": count}


def mapped(topic: str, count: int | None, source: str, asked: bool = True, key: str = "", coverage: str = "") -> dict:
    """The state a map source gives: asked and found some, asked and found none, or not asked. How complete the source
    is here is not judged from a count: a source that holds nothing is never evidence that nothing is there."""
    if not asked or count is None:
        return line(topic, UNKNOWN, source, "not asked", UNASSESSED, "The source was not asked or did not answer.", None, key)
    if count > 0:
        return line(topic, PRESENT, source, coverage or "the area asked for", MODERATE,
                    "Mapped by volunteers or a model: what is shown is there, what is not shown may still be.", count, key)
    return line(topic, NONE_MAPPED, source, coverage or "the area asked for", LOW,
                "None in the source. That is not evidence that none is there: how complete the source is here has not been "
                "assessed. Check on recent imagery or on the ground.", 0, key)


def with_person(item: dict, said: dict | None) -> dict:
    """A person's word set against a line. said: {"state": "absent" or "present", "by": .., "date": .., "note": ..}."""
    if not said:
        return item
    what = str(said.get("state") or "").strip().lower()
    if what not in ("absent", "present"):
        raise EvidenceError(f"A confirmation says 'absent' or 'present', not {said.get('state')!r}.")
    who = " ".join(str(v) for v in (said.get("by"), said.get("date")) if v) or "a person, not named"
    note = str(said.get("note") or "").strip()
    src = f"confirmed by {who}" + (f": {note}" if note else "")
    out = dict(item)
    mapped_present = item["state"] == PRESENT and (item.get("count") or 0) > 0
    if what == "absent" and mapped_present:
        out.update(state=CONFLICTING, confidence=LOW, source=f"{item['source']}; {src}",
                   note=f"The source shows {item['count']:,}, and a person confirmed none: one of the two is wrong.")
    elif what == "absent":
        out.update(state=ABSENT, confidence=HIGH if said.get("by") and said.get("date") else MODERATE, source=src,
                   note="A person checked and found none." + ("" if said.get("by") and said.get("date") else " When is not recorded." if said.get("by")
                                                               else " Who checked is not recorded." if said.get("date") else " Who checked, and when, is not recorded."))
    else:
        out.update(state=PRESENT, confidence=HIGH if said.get("by") and said.get("date") else MODERATE,
                   source=f"{item['source']}; {src}" if item["source"] and item["state"] != UNKNOWN else src,
                   note="A person confirmed it." if item["state"] != NONE_MAPPED
                   else "A person confirmed it, though the source holds none: the source is incomplete here.")
    return out


def counts(lines: list) -> dict:
    return {s: sum(1 for x in lines if x["state"] == s) for s in STATES}


def weakest(lines: list) -> list:
    """The lines a decision should not rest on yet: conflicting first, then unknown, then known in part, then none mapped."""
    order = {CONFLICTING: 0, UNKNOWN: 1, PARTLY: 2, NONE_MAPPED: 3}
    return sorted([x for x in lines if x["state"] in order], key=lambda x: order[x["state"]])


def text(lines: list) -> str:
    return "\n".join(f"  {x['topic']}: {x['state']}" + (f" ({x['count']:,})" if x.get("count") else "")
                     + f"; confidence {x['confidence']}; {x['source'] or 'no source'}" for x in lines)


def record_html(title: str, question: str, facts: list, lines: list, open_points: list, notice: str,
                decision: dict | None = None, made: datetime | None = None, trace: list | None = None,
                assumptions: dict | None = None, by: dict | None = None) -> str:
    """One page: the question, the figures with where each comes from, the evidence lines, what is open, and a place
    for the decision. by: who it is from (issuer.details). facts: [(label, value, where it comes from)]; trace: [(what, file or run)]."""
    made = made or datetime.now()
    d = decision or {}
    from . import issuer  # noqa: PLC0415
    e = lambda v: escape(str(v if v is not None else ""))  # noqa: E731
    colour = {PRESENT: "#1d6f5c", ABSENT: "#1d6f5c", NONE_MAPPED: "#8a6d1a", PARTLY: "#8a6d1a", CONFLICTING: "#a33a2a", UNKNOWN: "#666"}
    rows = "".join(
        f"<tr><td>{e(x['topic'])}</td><td style='color:{colour[x['state']]};font-weight:600'>{e(x['state'])}"
        f"{' (' + format(x['count'], ',') + ')' if x.get('count') else ''}</td><td>{e(x['confidence'])}</td>"
        f"<td>{e(x['source'])}{'; covers ' + e(x['coverage']) if x.get('coverage') else ''}</td><td>{e(x['note'])}</td></tr>" for x in lines)
    fact_rows = "".join(f"<tr><td>{e(a)}</td><td><b>{e(b)}</b></td><td>{e(c)}</td></tr>" for a, b, c in facts)
    opens = "".join(f"<li>{e(o)}</li>" for o in open_points) or "<li>Nothing recorded as open.</li>"
    assume_html = ""
    if assumptions:
        assume_html = ("<h2>Assumptions used</h2><table><tr>" + "".join(f"<th>{e(h)}</th>" for h in assumptions["head"]) + "</tr>"
                       + "".join("<tr>" + "".join(f"<td>{e(c)}</td>" for c in r) + "</tr>" for r in assumptions["rows"])
                       + f"</table><p class='small'>{e(assumptions.get('note'))}</p>")
    traces = "".join(f"<li>{e(a)}: {e(b)}</li>" for a, b in (trace or []))
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(title)}: decision record</title>
<style>body{{font:13px/1.45 system-ui,Segoe UI,Arial,sans-serif;color:#1b1f24;max-width:900px;margin:24px auto;padding:0 20px}}
h1{{font-size:20px;margin:0 0 2px}}h2{{font-size:14px;margin:18px 0 6px}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:5px 8px;text-align:left;vertical-align:top}}th{{font-weight:600}}
.notice{{border:1px solid #c9b26a;background:#fbf6e3;padding:8px 10px;margin:12px 0}}.small{{color:#555;font-size:12px}}
.box{{border:1px solid #bbb;padding:10px;min-height:52px}}@media print{{body{{margin:0}}}}</style></head><body>
<h1>{e(title)}: decision record</h1><div class="small">Written {made:%d %B %Y, %H:%M}. One page: what was asked, what is known, what is not.</div>
{issuer.line_html(by or {})}
<div class="notice">{e(notice)}</div>
<h2>The question</h2><p>{e(question)}</p>
<h2>Open points</h2><p class="small">Open before a decision rests on this.</p><ul>{opens}</ul>
<h2>The figures, and where each comes from</h2><table><tr><th>Figure</th><th>Value</th><th>From</th></tr>{fact_rows}</table>
<h2>What is known about the site</h2>
<table><tr><th>Topic</th><th>State</th><th>Confidence</th><th>Source and cover</th><th>Note</th></tr>{rows}</table>
<p class="small">"None mapped" means the source holds none: it is not a confirmation that none is there. There is no overall score: read the lines.</p>
{assume_html}
<h2>Decision</h2><div class="box">{e(d.get('decision')) or '&nbsp;'}</div>
<p class="small">Decided by: {e(d.get('by')) or '________________'} &nbsp; Date: {e(d.get('date')) or '____________'} &nbsp; Next review: {e(d.get('review')) or '____________'}</p>
{'<h2>Trace</h2><ul class="small">' + traces + '</ul>' if traces else ''}
</body></html>"""
