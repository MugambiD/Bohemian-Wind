"""What a project knows, in evidence lines (evidence.py), and its one-page decision record.

The lines come from what the project holds: its wind (measured or not), the files given for homes, exclusion zones and
the boundary, the buildings fetched from open data, and what a person has confirmed (kept in the project under
"evidence": {topic key: {"state": "absent" or "present", "by", "date", "note"}}). Topics nobody has looked at stay
"unknown": the record says so instead of leaving them out.
"""
from __future__ import annotations

import re
from datetime import datetime

from . import evidence as ev
from .energy.turbine import called

PERSON_TOPICS = (("protected", "Protected areas"), ("heritage", "Graves, shrines and heritage sites"),
                 ("aviation", "Airfields, radar and flight paths"), ("telecom", "Telecom masts and radio links"),
                 ("land_rights", "Land rights and who holds them"), ("grid", "Grid connection point and capacity"))
# the words by which a zone of the exclusions file is taken to answer a topic; a topic without words is a person's to answer
WORDS = {"protected": re.compile(r"protected|reserve|national park|conservancy|sanctuary|ramsar|wetland", re.I),
         "heritage": re.compile(r"grave|burial|shrine|heritage|cemetery|sacred|monument", re.I),
         "aviation": re.compile(r"airfield|airstrip|airport|aerodrome|runway|radar|flight", re.I),
         "telecom": re.compile(r"telecom|radio|microwave|antenna|cell tower|mobile mast", re.I)}
# the domains of the restrictions register that answer a topic; telecom has none of its own and is told by its words
DOMAINS = {"heritage": ("02",), "protected": ("03",), "aviation": ("08",)}
FILE_TOPICS = (("homes", "Homes and other buildings"), ("exclusions", "Exclusion zones, roads and lines"), ("boundary", "Site boundary"))
TOPIC_KEYS = tuple(k for k, _ in FILE_TOPICS + PERSON_TOPICS)


def _features(project, key: str):
    """(features or None when no file is given, file name)."""
    from .environment import constraints  # noqa: PLC0415
    f = project.resolve(project.s["layout"].get(key))
    if not f or not f.is_file():
        return None, ""
    try:
        return constraints.read_features(f), f.name
    except constraints.ConstraintError:
        return None, f.name


def _from_baseline(project) -> dict:
    """What the site baseline knows of each topic. {} when it cannot be read: the line then says where it comes from, as before."""
    from . import baselines  # noqa: PLC0415
    from .project import ProjectError  # noqa: PLC0415
    try:
        return baselines.evidence_of(project)
    except ProjectError:
        return {}


def _from_register(project) -> tuple:
    """({topic: the entries of the restrictions register that answer it}, whether some are kept confidential and not among them)."""
    from . import confidential  # noqa: PLC0415
    from .project import ProjectError  # noqa: PLC0415
    try:
        b = project.baseline()
        rows = [r for r in project.restrictions(b) if r.get("status") != "superseded"]
        dark = set(confidential.veil(project, b, rows).of_record) if rows and confidential.is_veiled(project) else set()       # the record is read outside the project
    except (ProjectError, OSError, ValueError):
        return {}, False
    out: dict = {}
    for r in rows:
        if r["id"] in dark:
            continue
        for key, _ in PERSON_TOPICS:
            if r.get("domain") in DOMAINS.get(key, ()) or (key == "telecom" and WORDS[key].search(" ".join(str(r.get(k) or "") for k in ("name", "notes", "office")))):
                out.setdefault(key, []).append(r)
    return out, bool(dark)


def _with_register(item: dict, rows: list) -> dict:
    """What the register holds of a topic, on top of what the other sources say. Somebody named the place: that is stronger than a map
    that shows none."""
    from .environment import restrictions as restr  # noqa: PLC0415
    names = "; ".join(f"{r['name']} ({restr.rule_text(r)})" for r in rows[:4]) + (f"; and {len(rows) - 4} more" if len(rows) > 4 else "")
    papers = all(r.get("paper") for r in rows)
    text = f"In the restrictions register: {names}." + ("" if papers else " Not every entry names a paper.") + (" Not all are agreed." if any(r.get("maturity") not in ("agreed", "condition") for r in rows) else "")
    if item["state"] == ev.PRESENT and item.get("count"):
        return {**item, "note": f"{item['note']} {text}".strip(), "source": f"{item['source']}; the restrictions register"}
    return {**item, "state": ev.PRESENT, "count": len(rows), "source": "the restrictions register", "coverage": "what was entered",
            "confidence": ev.MODERATE if papers else ev.LOW, "note": text + (" No map or file names one." if item["state"] == ev.NONE_MAPPED else "")}


def _land_rights(project) -> dict | None:
    """What the parcels say of whose land it is. Settled only where every parcel is signed, else known in part: the parcels are on record and
    a part of the agreements is open. None without parcels."""
    from . import land  # noqa: PLC0415
    got, name = land.in_project(project)
    if not got:
        return None
    signed = all(p.status == land.SIGNED for p in got)
    return ev.line(dict(PERSON_TOPICS)["land_rights"], ev.PRESENT if signed else ev.PARTLY, f"the parcel file {name}", "the parcels of that file", ev.LOW,
                   f"{land.said(got)}. " + ("" if signed else "It is not settled for all of them. ") + "This is your own record of the agreements, not a title search.", None, "land_rights")


def lines(project) -> list:
    said = project.s.get("evidence") or {}
    L = project.s["layout"]
    out = []
    # the wind
    if project.result("data"):
        clim = project.climate()
        if project.measured(clim):
            lt = project.result("longterm") or {}
            months = int(clim.get("calendar_months") or 0)
            corrected = bool(lt.get("long_term")) and lt.get("applied") is not False and not project.stale_reason("longterm")
            conf = ev.HIGH if months >= 12 and corrected else ev.MODERATE if months >= 12 else ev.LOW
            out.append(ev.line("Wind", ev.PRESENT, f"met mast, {clim.get('recovery_pct') or 0:.0f} % valid records", f"the mast's position, at {clim['height_m']:g} m",
                               conf, f"Measured over {months} of the 12 calendar months; "
                               + ("corrected to the long term." if corrected else "no long-term correction applied."), None, "wind"))
        else:
            out.append(ev.line("Wind", ev.UNKNOWN, clim["source"]["name"], "a model value at the reference point", ev.LOW,
                               "Not measured: modelled by the source, which may stand 15 % or more from a mast.", None, "wind"))
    else:
        out.append(ev.line("Wind", ev.UNKNOWN, "", "not asked", ev.UNASSESSED, "No wind data has been read yet.", None, "wind"))
    # what the project's files show
    based: dict = {}
    homes, hname = _features(project, "receptors_file")
    fetched = project.result("buildings") or {}
    n_fetched = (fetched.get("n_osm") or 0) + (fetched.get("n_added_from_microsoft") or 0) if L.get("buildings_file") else 0
    if L.get("baseline_file"):
        src = f"site baseline {project.resolve(L['baseline_file']).name}"
        based = _from_baseline(project)
        for key, topic in FILE_TOPICS:
            out.append(ev.with_person(based.get(key) or ev.line(topic, ev.PRESENT, src, "the baseline's area", ev.MODERATE,
                                                                "From the site baseline file; see its revision and date.", None, key), said.get(key)))
    else:
        if homes is not None or n_fetched:
            n = (len([f for f in homes if f.kind == "point"]) if homes is not None else 0) + int(n_fetched or 0)
            src = "; ".join(x for x in ((f"the project's file {hname}" if homes is not None else ""),
                                        ("buildings fetched from open data" if n_fetched else "")) if x)
            item = ev.mapped(FILE_TOPICS[0][1], n, src, True, "homes", "the area the sources cover")
        else:
            item = ev.mapped(FILE_TOPICS[0][1], None, "", False, key="homes")
        out.append(ev.with_person(item, said.get("homes")))
        ex, ename = _features(project, "exclusions_file")
        out.append(ev.with_person(ev.mapped(FILE_TOPICS[1][1], None if ex is None else len(ex), f"the project's file {ename}" if ename else "",
                                            ex is not None, "exclusions", "the area the file covers"), said.get("exclusions")))
        b, bname = _features(project, "boundary_file")
        nb = None if b is None else len([f for f in b if f.kind == "polygon"])
        out.append(ev.with_person(ev.mapped(FILE_TOPICS[2][1], nb, f"the project's file {bname}" if bname else "", b is not None,
                                            "boundary", "the site"), said.get("boundary")))
    # what only a person or a register can say
    ex, ename = _features(project, "exclusions_file")
    book, quiet = _from_register(project)
    for key, topic in PERSON_TOPICS:
        if key in based:
            item = based[key]
        elif key == "land_rights" and (rights := _land_rights(project)):
            item = rights
        elif key in WORDS and ex is not None:
            w = WORDS[key]
            n = len([f for f in ex if w.search(f.name or "") or w.search(" ".join(str(v) for v in f.props.values()))])
            item = ev.mapped(topic, n, f"the project's file {ename}", True, key, "the area the file covers")
            if n == 0:
                item["note"] = "The exclusions file names none. That is what the file holds, not a check on the ground or in a register."
            else:
                item["note"] = "Named in the exclusions file."
        else:
            item = ev.line(topic, ev.UNKNOWN, "", "not asked", ev.UNASSESSED, "Nobody has recorded a check.", None, key)
        if book.get(key):
            item = _with_register(item, book[key])
        elif quiet and item["state"] in (ev.NONE_MAPPED, ev.UNKNOWN):        # said of every topic alike, so that it tells of none
            item = {**item, "note": f"{item['note']} Entries of the register that are kept confidential are not told here."}
        out.append(ev.with_person(item, said.get(key)))
    return out


def facts(project) -> tuple:
    """([(figure, value, from)], [(what, file)]) from the results that are up to date."""
    f, trace = [], []

    def good(step):
        return project.result(step) if project.result(step) and not project.stale_reason(step) else None
    d, lt, lay, env = good("data"), good("longterm"), good("layout"), good("environment")
    if d:
        clim = project.climate()
        sc = project.speed_scale(clim) if (lt or not project.measured(clim) or not project.result("longterm")) else None
        if sc:
            f.append((f"Mean wind speed at {clim['height_m']:g} m", f"{sc['mean_ws']:.2f} m/s", sc["short"]))
        basis = (clim.get("summary") or {}).get("position_basis")
        if basis:                                # a mast known from tables: how its position is known, wherever the project is judged
            f.append(("Mast position", basis, "as stated with the summary tables"))
        trace.append(("Wind climate", d.get("climate") or ""))
    if lay:
        t = lay["turbine"]
        f.append(("Layout", f"{lay['n_placed']} x {t['rated_kw'] / 1000:g} MW = {lay['capacity_mw']:.1f} MW", f"{called(t) or 'generic turbine'}, hub {t['hub_m']:g} m; Layout and energy"))
        from . import comparison  # noqa: PLC0415
        if comparison.which(project):
            f.append(("Chosen layout", comparison.which(project)["said"], "marked by the developer under Scenarios; the program recommends none"))
        if lay.get("uncertainty"):
            u = lay["uncertainty"]
            f.append(("Net energy, P50", f"{lay['p50_gwh']:.0f} GWh a year", f"wake loss {lay['wake_loss_pct']:.1f} %, other losses {lay['other_loss_pct']:.1f} %"))
            if u.get("withheld"):                           # complex terrain: no P75 or P90 (energy.exceedance)
                f.append(("P75 and P90", u["instead"], u["why"]))
            else:
                f.append(("P90, 10-year average", f"{u['p90_10_year']:.0f} GWh a year", f"uncertainty {u['sigma_pct']['10_year']:.1f} % of energy: the developer's working terms"))
        else:
            g = lay["range"]
            f.append(("Net energy, indication", f"about {lay['p50_gwh']:.0f} GWh a year, range {g['low_gwh']:.0f} to {g['high_gwh']:.0f}",
                      "no wind measured: " + g["basis"]))
        from . import landstates  # noqa: PLC0415
        under = landstates.of(project) or {}
        if under.get("said"):
            f.append(("Ground under the turbines", under["said"], (f"the parcel file {under['source']} and the ground that is closed" if under["source"] else "the ground that is closed; no land parcels have been given")
                      + ". " + landstates.RECORD))
        trace.append(("Layout and energy", "layout/layout.json, layout/turbines.csv"))
    if env:
        nz, fl = env["noise"], env["flicker"]
        f.append(("Homes over the noise level", f"{nz['over_limit']:,} of {nz['n_receptors']:,}", "ISO 9613-2 screening; Noise and shadow flicker"))
        f.append(("Homes over a shadow flicker limit", f"{fl['over_limit']:,} of {fl['n_receptors']:,}", "worst case, astronomical; Noise and shadow flicker"))
        trace.append(("Noise and shadow flicker", "environment/"))
    return f, trace


def record(project, question: str = "", decision: dict | None = None, made: datetime | None = None) -> dict:
    """Write decision/decision_record.html in the project; returns {"file", "lines", "facts", "open"}."""
    from . import issuer  # noqa: PLC0415
    from .project import APP_NOTICE, STEP_NAMES  # noqa: PLC0415
    ls = lines(project)
    fs, trace = facts(project)
    opens = [f"{x['topic']}: {x['state']}. {x['note']}" for x in ev.weakest(ls)]
    for step in ("data", "longterm", "map", "layout", "environment"):
        why = project.stale_reason(step)
        if why:
            opens.append(f"{STEP_NAMES[step]} is out of date and its figures are left out: {why}")
    from . import review  # noqa: PLC0415
    for st in review.stages(project, ls):            # the stage reviews' points: warnings, homes over the limits
        if st["key"] != "explore":
            opens += [x for x in st["open"] if x not in opens]
    question = question or "Does this site go to the next stage, and what has to be settled first?"
    html = ev.record_html(project.s["name"] or "Project", question, fs, ls, opens, APP_NOTICE, decision, made,
                          trace + [("Settings and results", "project.json")], by=issuer.details(project))
    path = project.path("decision", "decision_record.html")
    path.write_text(html, encoding="utf-8")
    return {"file": project.rel(path), "lines": ls, "facts": fs, "open": opens, "counts": ev.counts(ls)}
