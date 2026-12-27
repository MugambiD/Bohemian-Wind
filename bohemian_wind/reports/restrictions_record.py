"""Word report of the restrictions register: every restriction, by domain, with who set it and on which paper.

It calculates nothing: the land of each entry, the turbines and the works that do not keep it are the baseline assessment's, the stops
are those of the latest run of their tool, and the four numbers are the page's. What is confidential leaves as it was chosen.

[COMPLIANCE] A record prepared by its user. It gives no verdict on what a law, an authority or a financier asks for. The notice stands
on the cover's page and at the end.
"""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from ..environment import baseline as bl
from ..environment import baseline_study as bs
from ..environment import restrictions as R
from ..confidential import WITHHELD
from .kit import NOTICE, Report

FLAG = ("A restrictions record is prepared by its user. It lists what authorities, specialists, financiers and neighbours have asked for, and what the developer has promised, as it was entered, each with its paper. "
        "It does not say that anything a law, an authority or a financier asks for has been met, and it takes the place of no paper it names. Results are screening estimates, not for financing decisions. Local law comes first.")
MOST = 80
OPEN = ("not_known", "reach", "restr", "tenure", "asked", "outer_zone", "species")


def _km2(v) -> str:
    return "" if v is None else f"{v:.2f}"


def _state(r: dict) -> str:
    """How the present layout and the works stand to an entry, in the words of the page: kept, not kept, not known, or not checked."""
    if r["status"] == "superseded":
        return "takes nothing"
    out, x = [], next((q for q in r["layouts"] if q["now"]), None)
    if x and x["state"] in ("kept", "not kept", "not known"):
        near = "; ".join(str(t["id"]) for t in x["too_near"][:8]) + (" ..." if len(x["too_near"]) > 8 else "")
        out.append(x["state"] + (f": {near}" if near else ""))
        if x["blades"]:
            out.append("blades reach in: " + ", ".join(f"{t['id']} ({t['m']} m)" for t in x["blades"][:8]))
    c = r.get("value_check")
    if c:
        out.append(c["state"] + (f": {'; '.join(q['name'] for q in c['named'][:4])}" if c["named"] else f" ({c['why']})" if c["why"] and c["state"] != "kept" else ""))
    out += [f"not kept by {w['label']}" for w in r.get("works") or [] if w["state"] == "not kept"]
    return "; ".join(out) or ("in the stops" if r["limit"] == "operating" and not r["said"] else "not checked" if r["said"] or not r["known"] else "no layout")


def _firm(r: dict) -> str:
    """How firm an entry is and where it stands, by its paper and its dates."""
    t = [r["maturity_text"]]
    if r["status"] != "active":
        t.append(r["status_text"] + (f" by {r['settled_by']}" if r["status"] == "superseded" and r["settled_by"] else ""))
    if r["time"] == "past its date":
        t.append(f"past its date ({r['until']})")
    elif r["time"] == "ends soon":
        t.append(f"ends in {r['days']} days ({r['until']})")
    elif r["until"]:
        t.append(f"valid until {r['until']}")
    if r["time"] == "not yet in force":
        t.append(f"in force from {r['starts']}")
    return ", ".join(t)


def _asks(r: dict) -> str:
    rule = r["rule"] if r["known"] else f"value not known, ask {r['ask'] or 'whoever set it'}"
    return f"{r['limit_text']}: {rule}. Holds for {r['applies_text']}" + (f". {r['window']}" if r["window"] and r["window"] not in rule else "") + (f". {r['said'][0].upper()}{r['said'][1:]}" if r["said"] else "") + "."


def _dark_state(q: dict | None) -> str:
    """How the present layout and the works stand to an area that is shown without its reason."""
    if not q or not q["state"]:
        return ""
    return q["state"] + (f": {'; '.join(q['turbines'][:8])}" + (" ..." if len(q["turbines"]) > 8 else "") if q["turbines"] else "") + (f", not kept by {', '.join(R.WORKS[w] for w in q['works'])}" if q["works"] else "")


def write(path, a: dict, picture, std: dict, clock: dict | None, domains: list, changes: list, *, name: str, doc_id: str, date: datetime | None = None, by: dict | None = None) -> Path:
    """The record as a Word file. a: the assessment as it leaves the project; std: standards.page(); domains: environment_page.domains()."""
    date, G = date or datetime.now(), a["register"]
    rows, nm = a["restrictions"], a.get("name") or {}
    held = [r for r in rows if r["status"] != "superseded"]
    dark = (a.get("withheld") or {}).get("entries") or {"n": 0, "live": 0, "text": "", "areas": {}}      # the confidential entries: counted, and not named
    of_shown = " among the entries shown here" if dark["n"] else ""
    doc = Report("Restrictions Record", name, doc_id, [f"Register, revision {G['rev']}" if G["file"] else "Register, no revision kept yet"], date, by=by)
    doc.control(basis=[("Register", f"{G['file'] or 'not written yet'}: {G['n']} entr{'y' if G['n'] == 1 else 'ies'}{', ' + dark['text'] if dark['n'] else ''}; {G['active']} active, {G['disputed']} disputed, {G['superseded']} superseded"),
                       ("Baseline", f"{a['file']}, revision {nm.get('rev', '?')}, {'checked in the field' if a['stage'] == 'field' else 'from a desk: nobody has checked it on the ground'}"),
                       ("Turbine", f"{a['tip_m']:g} m to the blade tip, rotor {a['rotor_m']:g} m"),
                       ("Layout", f"{a['layout']['turbines']} turbines" + (", out of date" if a["layout"]["stale"] else "") if a["layout"]["turbines"] else "none yet"),
                       ("Where the project stands", G["stage_text"] or "not said")])
    doc.flag(FLAG)
    pts = [o["text"] for o in a["open"] if o["key"].startswith(OPEN)]
    doc.cover_note(f"{len(pts)} point{'' if len(pts) == 1 else 's'} open, listed before the contents." if pts else "No open points recorded.")
    doc.title("Open points")
    if pts:
        doc.bullets(pts)
    else:
        doc.small("None recorded.")
    doc.contents()

    doc.h1("What the layout does not keep")
    told = [f["text"] for f in a["findings"] if f["key"].startswith(("stated:", "restriction:", "works:", "value:", "withheld"))]
    if told:
        doc.bullets(told)
    else:
        doc.p("Nothing that the program can work out. That says nothing about the entries whose value is not known, or that are only recorded." if a["layout"]["turbines"] else "There is no layout yet to hold against the register.")
    if over := next((f["text"] for f in a["findings"] if f["key"] == "blades"), ""):
        doc.p(over)

    doc.h1("The land that is left")
    doc.p(f"Of {bl.km2_text(a['area_km2'])} km² of project area, {a['left_km2']:.2f} km² is left for turbines with every constraint of the baseline and every active entry of this register, each piece of ground counted once."
          + (f" {a['not_known']['text'][0].upper()}{a['not_known']['text'][1:]}." if a["not_known"]["n"] else ""))
    if a.get("left_without_disputed_km2") is not None:
        doc.p(f"{G['disputed']} entr{'y is' if G['disputed'] == 1 else 'ies are'} disputed. Without {'it' if G['disputed'] == 1 else 'them'} {a['left_without_disputed_km2']:.2f} km² would be left. The layout keeps what is disputed until a person settles it and names the paper.")
    if a.get("withheld"):
        doc.p(a["withheld"]["text"])
        if a["withheld"]["areas"]:
            doc.table(["Area", "km²", "The layout"], [[q["name"], _km2(q["km2"]), _dark_state(dark["areas"].get(q["code"]))] for q in a["withheld"]["areas"][:MOST]], widths=[8.6, 2.2, 5.1], caption="Restricted areas shown without their reason", numeric_from=None)
    doc.figure(picture, "The project area, the land left, and the restrictions that have a place", 15.0)
    doc.table(["Domain", f"{bs.BY}, km²", f"{bs.ONLY}, km²", "Restrictions"], [[f"{d['key']} {d['label']}".strip(), _km2(d["takes_km2"]), _km2(d["alone_km2"]), str(len(d["restrictions"]))] for d in a["domains"] if d["takes_km2"] or d["restrictions"]]
              + [[bs.ALL, _km2(a["area_km2"] - a["left_km2"]), "", str(len(held) + dark["live"])]], widths=[8.4, 2.5, 2.7, 2.3], caption="The land by domain, with what the baseline holds of it", numeric_from=1)
    if dark["live"]:
        doc.small(f"The last line counts {dark['live']} entr{'y' if dark['live'] == 1 else 'ies'} that no domain names here.")
    doc.small(bs.WHY_THREE)

    doc.h1("The restrictions, by domain")
    if not G["n"]:
        doc.p("The register holds nothing yet.")
    elif dark["n"]:
        doc.p(f"The register holds {G['n']} entr{'y' if G['n'] == 1 else 'ies'}, {dark['text']}." + ("" if rows else " None is listed by its domain, because a domain would give the reason away."))
    for d in [*domains, {"key": "", "label": "No domain given"}]:
        mine = [r for r in rows if (r["domain"] or "") == d["key"]]
        if not mine:
            continue
        doc.h2(d["label"] + (f" ({d['key']})" if d["key"] else ""))
        doc.table(["ID", "Restriction, and what it asks", "Set by, and how firm", "Paper", f"{bs.BY}, km²", f"{bs.ONLY}, km²", "The layout"],
                  [[r["id"], f"{r['name']}. {_asks(r)}" + (f" Species: {r['species']}." if r["species"] else ""), f"{r['who']}: {_firm(r)}", r["paper_text"] or "none named", _km2(r["takes_km2"]), _km2(r["alone_km2"]), _state(r)] for r in mine],
                  widths=[1.0, 4.3, 2.9, 2.4, 1.2, 1.3, 2.8], caption=f"Restrictions: {bl.low(d['label'])}", numeric_from=None)
    doc.small("The layout keeps every active entry it can work out, so the strictest governs. “Recorded, not checked by the program” is never counted as kept. A paper is named, not reproduced: it is kept by the user.")

    doc.h1("Distances that are not known")
    nk = a["not_known"]["rows"]
    if nk:
        doc.p("Where no distance is known, only the feature's own ground is ruled out, and nothing is drawn round it. It is not clear either.")
        doc.table(["What", "Ask", "Asked"], [[(q["name"] + (f": {bl.low(bl.BY_KEY[q['category']].label)}" if q.get("category") else "")) if q["name"] else bl.BY_KEY[q["category"]].label if q.get("category") else q["id"], q.get("ask") or "whoever is responsible", q.get("asked") or "not asked"] for q in nk[:MOST]],
                  widths=[7.6, 5.6, 2.7], caption="Whom to ask", numeric_from=None)
        if len(nk) > MOST:
            doc.small(f"{len(nk) - MOST} more in the program.")
    if (more := a["not_known"]["n"] - len(nk)) > 0:
        doc.p(f"{more} {'more ' if nk else ''}distance{'s are' if more != 1 else ' is'} not known, for {'entries that are' if more != 1 else 'an entry that is'} not shown here.")
    elif not nk:
        doc.p("None.")

    doc.h1("Roads, cables and the other works")
    W = a.get("works") or {}
    def not_kept(works: str) -> str:
        """The entries that these works do not keep, by name, and the confidential ones by their code."""
        mine = [r["name"] for r in held if (any(q["now"] and q["state"] == "not kept" for q in r["layouts"]) if works == "turbines" else any(w["works"] == works and w["state"] == "not kept" for w in r.get("works") or []))]
        return "; ".join(mine + [f"{WITHHELD} ({code})" for code, q in dark["areas"].items() if (q["turbines"] if works == "turbines" else works in q["works"])])
    doc.table(["Works", "From", "Closed, km²", "Left, km²", "Not kept"],
              [[f"{g['label'][0].upper()}{g['label'][1:]}", ("the present layout" if a["layout"]["turbines"] else "no layout yet") if g["works"] == "turbines" else (W.get(g["works"]) or {}).get("from") or "not held by the project: not checked",
                _km2(g["closed_km2"]), _km2(g["left_km2"]), not_kept(g["works"])] for g in a["by_works"]], widths=[2.6, 4.6, 2.0, 2.0, 4.7], caption="Each kind of works by itself", numeric_from=None)
    doc.small("An area without turbines does not stop a road. An area without any works stops everything.")

    doc.h1("Stops and quiet modes")
    op = [r for r in held if r["limit"] == "operating"]
    if op:
        doc.table(["ID", "Rule", "When", "Set by"], [[r["id"], r["name"], r["window"] or r["rule"], r["who"]] for r in op], widths=[1.2, 5.4, 5.2, 4.1], caption="Operating rules in the register", numeric_from=None)
    if clock:
        doc.p(clock["headline"] + (" A tool it rests on, or the layout, has run since." if clock["stale"] else ""))
        doc.table(["Rule", f"{bs.BY}, MWh a year", "%", f"{bs.ONLY}, MWh a year", "%"], [[q["name"], f"{q['by_itself_mwh_a_year']:,.0f}", f"{q['by_itself_pct']:.2f}", f"{q['only_mwh_a_year']:,.0f}", f"{q['only_pct']:.2f}"] for q in clock.get("rules") or []]
                  + [[bs.ALL, f"{clock['all_mwh_a_year']:,.0f}", f"{clock['all_pct']:.2f}", "", ""]], widths=[6.3, 2.8, 1.8, 3.2, 1.8], caption="The energy the stops take, predicted", numeric_from=1)
        doc.small("Each step of time is counted once in the last line. A loss that is measured at the turbines is another thing.")
    elif not op:
        doc.p(f"None entered{of_shown}, and none worked out.")
    else:
        doc.small("Their energy has not been worked out together yet.")

    doc.h1("Four published numbers beside the layout")
    doc.table(["Number", "For the layout", "Why", "Source"], [[f"{q['name']}: {q['value']} ({q['kind']})", q["state"], q["why"] + (". " + "; ".join(f"{n['place']}: {', '.join(x for x in (n['says'], ', '.join(str(t) for t in n['turbines'][:5])) if x)}" for n in q["named"][:6]) if q["named"] else ""), f"{q['source']}, read on {q['read_on']}"]
                                                               for q in std["numbers"]], widths=[4.2, 2.0, 5.2, 4.5], caption="Published numbers, and how the layout stands to them", numeric_from=None)
    doc.small("Which rules hold for this project is for its authorities and financiers to say.")

    doc.h1("What a reviewer will ask")
    doc.p(f"{std['examples']} {std['text'][0].upper()}{std['text'][1:]}.")
    for s in std["standards"]:
        doc.h2(f"Performance Standard {s['key']}: {bl.low(s['title'])}")
        doc.p(f"Whether it applies: {s['applies']['state']}" + (f", {s['applies']['paper']}" if s["applies"].get("paper") else "") + ".")
        if s["questions"]:
            doc.table(["Question", "Answer", "Paper"], [[q["text"] + ("" if q["yours"] else f" ({q['where']})"), q["state"], q["paper"]] for q in s["questions"]], widths=[9.4, 2.2, 4.3], caption=f"Questions: {bl.low(s['title'])}", numeric_from=None)

    doc.h1("Conditions and promises")
    if std["conditions"]:
        doc.table(["ID", "What was agreed or asked", "Paper", "By its dates"], [[q["id"], f"{q['name']}. {q['limit']}: {q['rule']} ({q['maturity']})", f"{q['who']}" + (f". {q['paper']}" if q["paper"] else ""), q["time"] + (f", until {q['until']}" if q["until"] else "")] for q in std["conditions"]],
                  widths=[1.2, 6.6, 5.2, 2.9], caption="Entries that are agreed, or a condition of somebody", numeric_from=None)
        doc.small("In force, or past its date, by the dates on the paper. A mark is no reminder.")
    else:
        doc.p(f"None{of_shown or ' in the register yet'}.")

    doc.h1("Revisions")
    if G["history"]:
        doc.table(["File", "Milestone", "Entries", ""], [[h["name"], f"{h['milestone']['name']}, {h['milestone']['date']}" if h.get("milestone") else "", str(h["records"]), "in use" if h.get("now") else ""] for h in G["history"][-20:]], widths=[7.4, 5.2, 1.6, 1.7], caption="Revisions of the register in the project", numeric_from=None)
    if changes:
        doc.table(["When", "ID", "What", "Before"], [[c["at"], c["id"], c["what"] + (f": {c['note']}" if c["note"] else ""), c["was"]] for c in changes[:MOST]], widths=[3.0, 1.2, 5.8, 5.9], caption="The latest changes in this revision", numeric_from=None)
    elif not G["history"]:
        doc.p("The register has not been written to a file yet.")
    doc.flag(FLAG)
    doc.small(NOTICE)
    return doc.save(path)


def restrictions(project, path, date: datetime | None = None) -> Path:
    """The record of the open project's register, as it leaves the project."""
    import tempfile  # noqa: PLC0415

    from .. import baselines, confidential, environment_page, issuer, standards  # noqa: PLC0415
    from ..environment import baseline_picture  # noqa: PLC0415
    from ..environment import desk_baseline as dk  # noqa: PLC0415
    from .build import _slug  # noqa: PLC0415
    o = confidential.outward(project)
    a, date, name = o.a, date or datetime.now(), project.s["name"] or "Project"
    shown = {r["id"] for r in o.rows}
    turbines = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in (project.result("layout") or {}).get("positions") or []]
    with tempfile.TemporaryDirectory(prefix="bw_record_") as tmp:
        pic = Path(tmp) / "restrictions.png"
        baseline_picture.draw(pic, o.b, o.land, a, f"Restrictions: {name}", f"Register, revision {a['register']['rev']}" if a["register"]["file"] else "Register, no revision kept yet", turbines, [R.to_stated(r) for r in o.rows if R.is_plain(r)],
                              dk.credit_line(o.b), entries_=baselines.register_shapes(project, a, o.land, o.rows), withheld=confidential.drawn(o))
        return write(path, a, pic, standards.page(project, o.rows, True), environment_page.clock(project), environment_page.domains(), [c for c in environment_page._changes(project, MOST) if c["id"] in shown],      # noqa: SLF001
                     name=name, doc_id=f"RES-{_slug(name)}-{date:%Y%m%d}", date=date, by=issuer.details(project))
