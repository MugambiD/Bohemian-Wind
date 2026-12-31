"""Stage reviews of a project and one consolidated report, in which every figure names the step, the run and the
inputs it comes from.

Four stages, as a developer walks them: Explore (the site), Measure (the wind), Design (the layout), Decide. A stage
is "up to date", "up to date, points open", "out of date" or "not started": no score, the open points are listed. A
calculation that is up to date matches its inputs; it settles nothing, so its open points stay in view: every warning
of a step, the most serious first and a repeated one once, and the homes over a noise or shadow flicker level.
The report is one HTML page. Each figure carries its trace: the step that made it, when that step ran, the mark of
the step's inputs (the same mark the provenance record keeps), and the files it read. A figure of a step that is
out of date is shown struck through with the reason, never as if it still stood.
"""
from __future__ import annotations

from datetime import datetime
from html import escape

from . import decide, provenance, trial
from . import evidence as ev

STAGES = (("explore", "Explore: the site"), ("measure", "Measure: the wind"), ("design", "Design: the layout"), ("decide", "Decide"))
STEP_STAGE = {"data": "measure", "longterm": "measure", "map": "design", "layout": "design", "environment": "design", "pack": "decide"}


def _mark(v) -> str:
    """A short, stable mark of a step's inputs for the page (the full fingerprint is in the provenance record)."""
    import hashlib  # noqa: PLC0415
    import json  # noqa: PLC0415
    return "" if v is None else hashlib.sha256(json.dumps(v, sort_keys=True, default=str).encode()).hexdigest()[:12]


def figures(project) -> list:
    """Every headline figure with its trace: {"label", "value", "text", "step", "ran_at", "inputs_mark", "files", "stale"}."""
    prov = provenance.record(project)["steps"]
    out = []

    def add(step, label, value, text, files=""):
        e, res = prov[step], project.result(step) or {}
        out.append({"label": label, "value": value, "text": text, "step": step, "ran_at": res.get("at"), "inputs_mark": _mark(e.get("inputs_mark")),
                    "input_files": [f"{v['name']} ({v['mark']})" for v in (e.get("input_files") or {}).values()], "files": files,
                    "stale": project.stale_reason(step) or ""})
    d, lt, mp, lay, env = (project.result(s) for s in ("data", "longterm", "map", "layout", "environment"))
    if d:
        clim = project.climate()
        if project.measured(clim):
            add("data", f"Measured mean wind speed at {clim['height_m']:g} m", clim["mean_ws"], f"{clim['mean_ws']:.2f} m/s", d.get("climate", ""))
            add("data", "Valid records", clim.get("recovery_pct"), f"{clim.get('recovery_pct') or 0:.1f} %", d.get("run_dir", ""))
            if (clim.get("summary") or {}).get("position_basis"):      # a mast known from tables: how its position is known
                add("data", "Mast position", None, clim["summary"]["position_basis"], d.get("climate", ""))
        else:
            add("data", f"Wind at {clim['height_m']:g} m, not measured ({clim['source']['name']})", clim["mean_ws"], f"{clim['mean_ws']:.2f} m/s", d.get("climate", ""))
    if lt and lt.get("long_term"):
        add("longterm", "Long-term mean wind speed", lt["long_term"], f"{lt['long_term']:.2f} m/s (factor {lt.get('factor', 1):.3f}"
            + ("" if lt.get("applied") is not False else ", not applied") + ")", "longterm/longterm.json")
    if mp:
        add("map", f"Wind map at {mp.get('height_m', 0):g} m", mp.get("max_ws"), f"{mp.get('min_ws', 0):.1f} to {mp.get('max_ws', 0):.1f} m/s", mp.get("map", ""))
    if lay:
        add("layout", "Installed capacity", lay["capacity_mw"], f"{lay['n_placed']} turbines, {lay['capacity_mw']:.1f} MW", "layout/turbines.csv")
        add("layout", "Wake loss", lay["wake_loss_pct"], f"{lay['wake_loss_pct']:.1f} %", "layout/layout.json")
        if lay.get("uncertainty"):
            add("layout", "Net energy, P50", lay["p50_gwh"], f"{lay['p50_gwh']:.1f} GWh a year", "layout/layout.json")
            if lay["uncertainty"].get("withheld"):          # complex terrain: no P75 or P90 (energy.exceedance)
                add("layout", "P75 and P90", None, lay["uncertainty"]["instead"], "layout/layout.json")
            else:
                add("layout", "P90, 10-year average", lay["uncertainty"]["p90_10_year"], f"{lay['uncertainty']['p90_10_year']:.1f} GWh a year", "layout/layout.json")
        else:
            g = lay["range"]
            add("layout", "Net energy, indication (no wind measured)", lay["p50_gwh"],
                f"about {lay['p50_gwh']:.0f} GWh a year, range {g['low_gwh']:.0f} to {g['high_gwh']:.0f}", "layout/layout.json")
    if env:
        add("environment", "Homes over the noise level", env["noise"]["over_limit"], f"{env['noise']['over_limit']:,} of {env['noise']['n_receptors']:,}", "environment/")
        add("environment", "Homes over a shadow flicker limit", env["flicker"]["over_limit"], f"{env['flicker']['over_limit']:,} of {env['flicker']['n_receptors']:,}", "environment/")
    return out


UP_TO_DATE, POINTS_OPEN, OUT_OF_DATE, NOT_STARTED = "up to date", "up to date, points open", "out of date", "not started"


def severity(text: str, kind: str = "warnings") -> int:
    """How serious a warning is, for the order of the open points: a model used outside its range first, then the
    other warnings, then the cautions. The steps' own order is kept within each."""
    t = str(text).lower()
    if t.startswith("no homes are loaded") or "data folder could not be opened" in t:       # what is missing comes before everything else
        return -1
    if "outside its range" in t or "outside the range" in t:
        return 0
    return 1 if kind == "warnings" else 2


def warnings_of(project, steps) -> list:
    """Every warning and caution of the steps, the most serious first, each text once."""
    found = []
    for s in steps:
        r = project.result(s) or {}
        for kind in ("warnings", "cautions"):
            for i, w in enumerate(r.get(kind) or []):
                found.append((severity(w, kind), steps.index(s), i, str(w)))
    return list(dict.fromkeys(w for *_, w in sorted(found)))


def key_sentence(text: str) -> str:
    """The part of a warning that says what is wrong: for a model outside its range, that clause; else the first sentence."""
    import re  # noqa: PLC0415
    parts = [x.strip() for x in re.split(r"(?<=[.;])\s+", str(text)) if x.strip()]
    hit = next((x for x in parts if "outside its range" in x.lower() or "outside the range" in x.lower()), None)
    out = (hit or (parts[0] if parts else str(text))).rstrip(";")
    return out if out.endswith(".") else out + "."


def energy_caution(project) -> str | None:
    """The most serious caution the energy figure rests on, in one line (shown under the P50)."""
    if not project.result("layout"):
        return None
    w = [x for x in warnings_of(project, ["layout", "map"]) if severity(x) >= 0]      # homes say nothing of the energy
    return key_sentence(w[0]) if w else None


def homes_points(project) -> list:
    """Homes over the noise level and over a shadow flicker limit, as open points of Design."""
    env = project.result("environment")
    if not env or project.stale_reason("environment"):
        return []
    out, nz, fl = [], env["noise"], env["flicker"]
    if nz.get("over_limit"):
        out.append(f"{nz['over_limit']:,} of {nz['n_receptors']:,} homes are over the {float(nz.get('limit_dba') or 0):g} dB(A) noise level used for screening.")
    if fl.get("over_limit"):
        out.append(f"{fl['over_limit']:,} of {fl['n_receptors']:,} homes are over a shadow flicker limit in the worst case "
                   "(the astronomical case: the sun always out and the rotor always facing it).")
    return out


LOOK_SHARE_PCT = 25.0              # wind maps more than 5 % apart on this share of the area leave an open point (a screening choice)
SPREAD_PCT = 5.0                   # flow methods whose mean wind at the turbines differs by more than this do too


def flow_points(project) -> list:
    """Where the project's own model comparisons found the wind maps apart, as open points of Design. A comparison
    made before the present wind map says nothing about it and is passed over."""
    from . import workflows  # noqa: PLC0415
    mp = project.result("map")
    if not mp or project.stale_reason("map"):
        return []
    out = []
    fresh = lambda rec: bool(rec) and not rec.get("out_of_date")  # noqa: E731
    rec = workflows.latest_tool_run(project, "flow_compare")
    d = ((rec or {}).get("result") or {}).get("data") or {}
    if fresh(rec) and float(d.get("look_share_pct") or 0) >= LOOK_SHARE_PCT:
        out.append(f"Two wind maps of this site part by more than 5 % on {d['look_share_pct']:g} % of the area "
                   f"({d.get('name_a')} against {d.get('name_b')}). Neither is shown to be right: a second measurement would tell.")
    rec = workflows.latest_tool_run(project, "model_lineup")
    d = ((rec or {}).get("result") or {}).get("data") or {}
    ws = [r["mean_at_turbines_ms"] if r.get("mean_at_turbines_ms") is not None else r.get("mean_ms") for r in d.get("flow") or []]
    ws = [float(w) for w in ws if w is not None]
    if fresh(rec) and len(ws) > 1 and 100.0 * (max(ws) - min(ws)) / min(ws) > SPREAD_PCT:
        where = "at the turbines" if any(r.get("mean_at_turbines_ms") is not None for r in d["flow"]) else "over the map"
        out.append(f"{len(ws)} wind flow methods give {min(ws):.2f} to {max(ws):.2f} m/s {where}, {100.0 * (max(ws) - min(ws)) / min(ws):.0f} % "
                   "apart. The layout and energy rest on one of them.")
    return out


def restriction_points(project) -> list:
    """What the baseline and the restrictions register leave open, for the first stage: distances not known, questions nobody has asked,
    restrictions in dispute, and papers past their end or near it. As it may leave the project: a review goes into reports."""
    if not project.s["layout"].get("baseline_file"):
        return []
    from . import confidential  # noqa: PLC0415
    from .environment import baseline as bl  # noqa: PLC0415
    from .project import ProjectError  # noqa: PLC0415
    try:
        a = confidential.outward(project).a
    except ProjectError:                                            # the baseline cannot be read: its own page says why
        return []
    out, by = [], {}
    for r in a["not_known"]["rows"]:
        k = bl.low(bl.BY_KEY[r["category"]].label) if r.get("category") else r["name"]
        by.setdefault((k, r.get("ask") or "whoever is responsible"), []).append(r)
    if by:
        n = a["not_known"]["n"]
        out.append(f"{n} distance{'' if n == 1 else 's'} not known: " + "; ".join(f"{k}{f' ({len(v)})' if len(v) > 1 else ''}, ask {who}" for (k, who), v in by.items()) + ".")
    return out + [o["text"] for o in a["open"] if o["key"] in ("asked", "restr_disputed", "restr_past", "restr_soon", "restr_not_asked", "restr_blind")]


def stages(project, lines: list | None = None, figs: list | None = None) -> list:
    from .project import STEP_NAMES  # noqa: PLC0415
    lines = decide.lines(project) if lines is None else lines
    figs = figures(project) if figs is None else figs
    out, seen = [], set()
    for key, title in STAGES:
        steps = [s for s, st in STEP_STAGE.items() if st == key]
        opens, done, stale = [], [], []
        for s in steps:
            if project.result(s):
                (stale if project.stale_reason(s) else done).append(s)
                if project.stale_reason(s):
                    opens.append(f"{STEP_NAMES[s]} is out of date: {project.stale_reason(s)}")
        if key == "explore":
            mine = [x for x in lines if x["key"] != "wind"]
            started = any(x["state"] != ev.UNKNOWN for x in mine)
            opens += [f"{x['topic']}: {x['state']}." + (f" {x['note'].split('. ')[0]}." if x["state"] == ev.PARTLY else "") for x in ev.weakest(mine)] + restriction_points(project)
            state = NOT_STARTED if not started else POINTS_OPEN if opens else UP_TO_DATE
        elif key == "decide":                      # a report is never a step: no permitting pack is asked for here
            rec = (project.folder / "decision" / "decision_record.html").is_file()
            if not rec:
                opens.append("No decision record has been written yet.")
            state = NOT_STARTED if not rec else POINTS_OPEN if opens else UP_TO_DATE
        else:
            if key == "measure" and project.result("data"):
                if not project.measured():
                    opens.append("No wind was measured at the site: everything downstream is an indication.")
                elif not (project.result("longterm") or {}).get("long_term"):
                    opens.append("No long-term correction has been made.")
            opens += warnings_of(project, done)                     # every warning, the most serious first
            if key == "design":
                from . import comparison  # noqa: PLC0415
                opens += flow_points(project) + homes_points(project) + comparison.open_point(project)
            missing = [s for s in steps if not project.result(s) and not (s == "longterm" and project.result("data") and not project.measured())]
            if done and missing:
                opens.append("Not run yet: " + ", ".join(STEP_NAMES[s] for s in missing) + ".")
            state = NOT_STARTED if not done and not stale else OUT_OF_DATE if stale and not done else POINTS_OPEN if opens else UP_TO_DATE
        opens.sort(key=lambda o: severity(o) >= 0)                  # what is missing first: homes nobody loaded, files that did not open
        mine = [o for o in dict.fromkeys(opens) if o not in seen]   # a point repeated by a later stage is counted once
        seen.update(mine)
        out.append({"key": key, "title": title, "state": state, "open": mine,
                    "figures": [f for f in figs if STEP_STAGE.get(f["step"]) == key]})
    return out


def report(project, made: datetime | None = None) -> dict:
    """Write reports/consolidated_report.html; returns {"file", "stages", "figures", "lines"}."""
    from . import issuer  # noqa: PLC0415
    from .project import APP_NOTICE, STEP_NAMES  # noqa: PLC0415
    made = made or datetime.now()
    lines, figs = decide.lines(project), figures(project)
    st = stages(project, lines, figs)
    e = lambda v: escape(str(v if v is not None else ""))  # noqa: E731
    colour = {UP_TO_DATE: "#1d6f5c", POINTS_OPEN: "#8a6d1a", OUT_OF_DATE: "#a33a2a", NOT_STARTED: "#666"}
    parts = []
    for s in st:
        rows = "".join(f"<tr><td>{e(f['label'])}</td><td>{'<s>' if f['stale'] else '<b>'}{e(f['text'])}{'</s>' if f['stale'] else '</b>'}"
                       f"{'<br><small>out of date: ' + e(f['stale']) + '</small>' if f['stale'] else ''}</td>"
                       f"<td><small>{e(STEP_NAMES.get(f['step'], f['step']))}, run {e(f['ran_at'])}<br>inputs {e(f['inputs_mark']) or 'not marked'}"
                       f"{'<br>read: ' + e('; '.join(f['input_files'])) if f['input_files'] else ''}{'<br>in: ' + e(f['files']) if f['files'] else ''}</small></td></tr>"
                       for f in s["figures"])
        parts.append(f"<h2>{e(s['title'])} <span style='color:{colour[s['state']]};font-weight:600'>· {e(s['state'])}</span></h2>"
                     + (f"<table><tr><th>Figure</th><th>Value</th><th>Where it comes from</th></tr>{rows}</table>" if rows else "")
                     + ("<ul>" + "".join(f"<li>{e(o)}</li>" for o in s["open"]) + "</ul>" if s["open"] else "<p class='small'>No open points recorded.</p>"))
    from . import assumptions  # noqa: PLC0415
    used = assumptions.models_used(project)
    arows = assumptions.project_rows(project)
    m_rows = "".join(f"<tr><td>{e(m['what'])}</td><td>{e(m['model'])}</td><td>{e(m['label'])}</td><td>{e(m['review'])}</td></tr>" for m in used)
    a_rows = "".join(f"<tr><td>{e(assumptions.STEP_TITLES.get(r['step'], r['step']))}</td><td>{e(r['label'])}</td><td>{e(r['shown'])}</td>"
                     f"<td>{e(r['kind'] + (' (provisional)' if r['provisional'] else ''))}</td><td>{e(r['source'])}</td></tr>" for r in arows)
    ev_rows = "".join(f"<tr><td>{e(x['topic'])}</td><td>{e(x['state'])}{' (' + format(x['count'], ',') + ')' if x.get('count') else ''}</td><td>{e(x['confidence'])}</td>"
                      f"<td>{e(x['source'])}</td><td>{e(x['note'])}</td></tr>" for x in lines)
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(project.s['name'])}: consolidated report</title>
<style>body{{font:13px/1.45 system-ui,Segoe UI,Arial,sans-serif;color:#1b1f24;max-width:980px;margin:24px auto;padding:0 20px}}
h1{{font-size:21px;margin:0 0 2px}}h2{{font-size:15px;margin:22px 0 6px}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:5px 8px;text-align:left;vertical-align:top}}small,.small{{color:#555;font-size:12px}}
.notice{{border:1px solid #c9b26a;background:#fbf6e3;padding:8px 10px;margin:12px 0}}s{{color:#888}}</style></head><body>
<h1>{e(project.s['name'])}: consolidated report</h1><div class="small">Written {made:%d %B %Y, %H:%M} by Bohemian Wind {e(trial.version())}. Stage by stage, with the trace of every figure.</div>
{issuer.line_html(issuer.details(project))}
<div class="notice">{e(APP_NOTICE)}</div>
<h2>Open points</h2>
{"<ul>" + "".join(f"<li>{e(s['title'])}: {e(o)}</li>" for s in st for o in s["open"]) + "</ul>" if any(s["open"] for s in st) else "<p class='small'>None recorded.</p>"}
{''.join(parts)}
<h2>What is known about the site</h2>
<table><tr><th>Topic</th><th>State</th><th>Confidence</th><th>Source</th><th>Note</th></tr>{ev_rows}</table>
<p class="small">"None mapped" means the source holds none: it is not a confirmation that none is there. There is no overall score.</p>
<h2>Models the figures rest on</h2>
<table><tr><th>What</th><th>Model</th><th>Evidence level</th><th>Independent review</th></tr>{m_rows}</table>
<p class="small">Experimental: working, with its assumptions and limits written down. Calculation-verified: checked against analytical
solutions, published examples or values calculated independently. Neither means tested against measurements this project did not use.</p>
<h2>Assumptions used</h2>
<table><tr><th>Step</th><th>Setting</th><th>Value</th><th>Kind</th><th>From</th></tr>{a_rows}</table>
<p class="small">{e(assumptions.count_text(len(arows), sum(r['provisional'] for r in arows)))}</p>
<h2>How to check a figure</h2>
<p class="small">Each figure names its calculation and the mark of that calculation's inputs. The same marks are in the project's provenance record. A calculation whose
inputs are unchanged gives the same figures when run again: bohemian-wind run "{e(project.folder.name)}" &lt;step&gt;.</p>
</body></html>"""
    path = project.path("reports", "consolidated_report.html")
    path.write_text(html, encoding="utf-8")
    return {"file": project.rel(path), "stages": st, "figures": figs, "lines": lines}


# ---------- the project overview (doc 47 section 2a, U7) ----------

# The rules for the next investigation, in the order they are tried. Each names what it rests on and the evidence
# that would change it. Fixed rules, never a guess: the first that applies is the answer, and the others that apply
# are listed after it.
NEXT_RULES = (
    ("no_wind", "Find out what wind the site has",
     "Nothing about the wind has been run: no mast data, no atlas, no table.",
     "A mast file, or the Global Wind Atlas for a site without a mast."),
    ("not_measured", "Measure the wind at the site",
     "The wind is modelled, not measured: every energy figure downstream is an indication with a range, and no P90 is given.",
     "Twelve months or more of mast or LiDAR data near hub height. The campaign planner compares candidate positions."),
    ("short_record", "Keep measuring until the record covers every month of the year",
     "The record covers {months} of the 12 calendar months: the seasons it misses are not in the mean.",
     "Twelve calendar months of valid data."),
    ("no_longterm", "Correct the measured wind to the long term",
     "The measured mean stands for its own months only: no long-term correction has been made or applied.",
     "A long-term reference (MERRA-2 or ERA5) that follows the mast closely (r² of 0.80 or more on monthly means)."),
    ("conflicting", "Settle where the sources disagree: {topics}",
     "Two sources say different things about {topics}.", "A check on the ground or in the register."),
    ("homes", "Map the homes round the site",
     "No homes are mapped: noise and shadow flicker cannot be screened, and \"none mapped\" is not \"none there\".",
     "Buildings from open data (Land and constraints, Get buildings) checked against imagery, or a survey."),
    ("stale", "Run what is out of date again: {steps}",
     "These results no longer match their settings or the calculations before them, so the overview leaves their figures out.",
     "A completed run of each."),
    ("no_layout", "Place a first layout", "There is a wind map but no layout: energy, noise and flicker are unknown.",
     "A run of Layout and energy."),
    ("no_screening", "Screen noise and shadow flicker for the layout", "The layout has not been screened.",
     "A run of Noise and shadow flicker."),
    ("noise_over", "Reduce the homes over the noise level",
     "{n} homes stand over the {limit:g} dB(A) level used for screening.",
     "A layout with fewer homes over the level (the scenario manager compares them), or the real limit for this site."),
    ("flicker_over", "Reduce the homes over a shadow flicker limit",
     "{n} homes are over a shadow flicker limit in the worst case: the astronomical case, with the sun always out and the "
     "rotor always facing it.",
     "A layout with fewer homes over the limit, the expected hours with the site's sunshine and wind, or the real limit "
     "for this site. Turbines can also be stopped at the minutes that cause it."),
    ("partly", "Settle what is known in part: {topics}", "There is a record of {topics}, and it leaves a part open.",
     "The open part entered: for land, the agreements for the parcels the turbines and the roads stand on."),
    ("unknown", "Answer what nobody has checked yet: {topics}",
     "Nobody has recorded a check on {topics}.", "A person's recorded check, with who and when."),
    ("decision", "Write the decision record", "Nothing open stops a decision: the record has not been written yet.",
     "The one-page decision record (Decide workspace)."),
)


# Where each question belongs, so that a task asks only what is its own: the modules (modules.py) it is settled in, or the
# calculation it is about. "stale", "conflicting", "partly" and "unknown" speak of several calculations or topics at once: there each brings its own.
RULE_MODULES = {"no_wind": ("prospecting", "campaign", "measurement"), "not_measured": ("campaign", "measurement"),
                "short_record": ("campaign", "measurement"), "no_longterm": ("measurement",), "homes": ("land", "environment"), "decision": ("reviews",)}
RULE_CALC = {"no_layout": "layout", "no_screening": "environment", "noise_over": "environment", "flicker_over": "environment"}
TOPIC_MODULES = {"homes": ("land", "environment"), "exclusions": ("land",), "boundary": ("prospecting", "land"),
                 "protected": ("land", "environment"), "heritage": ("land", "environment"), "aviation": ("environment",),
                 "telecom": ("environment",), "land_rights": ("land",), "grid": ("grid",)}
SEVERAL = {"stale": "steps", "conflicting": "topics", "partly": "topics", "unknown": "topics"}


LABEL_ORDER = ("Experimental", "Calculation-verified", "Measurement-validated", "Recommended")


def _weakest_label(labels: list):
    """A figure is only as far tested as the least tested model it rests on."""
    known = [x for x in labels if x in LABEL_ORDER]
    return min(known, key=LABEL_ORDER.index) if known else None


def overview(project) -> dict:
    """What the developer sees each time the project is reopened: boundary and layout, capacity and energy with
    their evidence label and run, the measurement campaign, land, environmental constraints and homes affected, the
    data gaps, recent changes from the run record, and the next investigation with its reason. Drawn from the
    decision record's lines (decide) and the stage reviews (this module); nothing is kept twice."""
    from . import assumptions, layouts, models, modules, workflows  # noqa: PLC0415
    from .project import STEP_NAMES  # noqa: PLC0415
    lines = decide.lines(project)
    figs = figures(project)
    stg = stages(project, lines, figs)
    res = {s: project.result(s) for s in ("data", "longterm", "map", "layout", "environment", "pack")}
    stale = [s for s in res if res[s] and project.stale_reason(s)]
    by = {(f["step"], f["label"]): f for f in figs}

    def fig(step, label):
        f = by.get((step, label))
        return None if not f else dict(f, run=f"{step} run {f['ran_at']}")
    lay, env, d = res["layout"], res["environment"], res["data"]
    wake = models.get("wake", lay["wake_model"]) if lay and lay.get("wake_model") in models.keys("wake") else None
    flow = models.get("flow", project.flow_model("map")) if res["map"] else None
    energy = None
    if lay:
        energy = fig("layout", "Net energy, P50") or fig("layout", "Net energy, indication (no wind measured)")
    campaign = None
    if d:
        clim = project.climate()
        from .intake import watch  # noqa: PLC0415
        st = watch.load_status(project)
        flagged = [f["sensor"] for f in d.get("flags") or [] if any((f.get(k) or 0) > 0 for k in ("stuck", "spike", "range", "inconsistent", "no_signal", "profile", "availability", "other_heights"))]
        campaign = {"measured": project.measured(clim), "recovery_pct": d.get("recovery_pct"), "period": d.get("period"),
                    "months": int(clim.get("calendar_months") or 0), "last_data": (d.get("period") or [None, None])[1],
                    "last_checked": (st.get("history") or [{}])[-1].get("at") if st.get("history") else None,
                    "sensors_flagged": flagged, "source": (clim.get("source") or {}).get("name") if not project.measured(clim) else None}
    line = {x["key"]: x for x in lines}
    land = line.get("land_rights")
    constraints = [x for x in lines if x["key"] in ("exclusions", "boundary", "protected", "heritage", "aviation", "telecom")]
    homes = None
    if env:
        homes = {"noise_over": env["noise"]["over_limit"], "noise_limit_dba": env["noise"].get("limit_dba"),
                 "flicker_over": env["flicker"]["over_limit"], "assessed": env["noise"]["n_receptors"],
                 "stale": project.stale_reason("environment") or "", "ran_at": env.get("at")}
    gaps = [f"{x['topic']}: {x['state']}" for x in ev.weakest(lines)]
    changes = sorted(((r.get("at") or "", "Permit evidence written" if s == "pack" else f"{assumptions.STEP_TITLES.get(s, s)} run") for s, r in res.items() if r), reverse=True)[:6]
    sc = layouts.table(project)
    changes += [(r["saved"], f"Scenario '{r['name']}' kept" + (f" (from {r['parent']}: {'; '.join(r['changes'])})" if r["parent"] else ""))
                for r in sc["scenarios"]]
    changes = sorted(changes, reverse=True)[:8]

    applies = []
    if not d:
        applies.append(("no_wind", {}))
    elif campaign and not campaign["measured"]:
        applies.append(("not_measured", {}))
    else:
        if campaign["months"] < 12:
            applies.append(("short_record", {"months": campaign["months"]}))
        lt = res["longterm"] or {}
        if not lt.get("long_term") or lt.get("applied") is False:
            applies.append(("no_longterm", {}))
    topics = lambda state: [(x["topic"], TOPIC_MODULES.get(x["key"], ())) for x in lines if x["state"] == state and x["key"] != "wind"]  # noqa: E731
    conflicting = topics(ev.CONFLICTING)
    if conflicting:
        applies.append(("conflicting", conflicting))
    if (line.get("homes") or {}).get("state") == ev.NONE_MAPPED:
        applies.append(("homes", {}))
    if stale:
        applies.append(("stale", [(STEP_NAMES[s], (modules.of(s) or "reporting",)) for s in stale]))
    if res["map"] and not lay:
        applies.append(("no_layout", {}))
    if lay and not env:
        applies.append(("no_screening", {}))
    if homes and homes["noise_over"] and not homes["stale"]:
        applies.append(("noise_over", {"n": homes["noise_over"], "limit": float(homes["noise_limit_dba"] or 0)}))
    if homes and homes["flicker_over"] and not homes["stale"]:
        applies.append(("flicker_over", {"n": f"{homes['flicker_over']:,}"}))
    partly = topics(ev.PARTLY)
    if partly:
        applies.append(("partly", partly))
    unknown = topics(ev.UNKNOWN)
    if unknown:
        applies.append(("unknown", unknown))
    if not applies and not (project.folder / "decision" / "decision_record.html").is_file():
        applies.append(("decision", {}))
    rules = {r[0]: r for r in NEXT_RULES}
    order = [r[0] for r in NEXT_RULES]
    applies.sort(key=lambda a: order.index(a[0]))

    def asked(key, v):
        _, what, why, would = rules[key]
        v = {SEVERAL[key]: ", ".join(name for name, _ in v)} if key in SEVERAL else v
        return {"rule": key, "what": what.format(**v), "why": why.format(**v), "would_change_it": would, "rule_number": order.index(key) + 1}

    def first_for(task: str):
        """The first question that belongs to this task, with only what is its own named in it. A task with the stage reviews
        asks the project's first question: they hold whatever is open anywhere."""
        mods, calcs = {modules.of(k) for k, _ in workflows.items(project, task)}, workflows.calculations(project, task)
        if "reviews" in mods:
            return nxt[0] if nxt else None
        for key, v in applies:
            if key in SEVERAL:
                v = [x for x in v if set(x[1]) & mods]
                mine = bool(v)
            else:
                mine = RULE_CALC[key] in calcs if key in RULE_CALC else bool(set(RULE_MODULES[key]) & mods)
            if mine:
                return asked(key, v)
        return None
    nxt = [asked(key, v) for key, v in applies]
    by_task = {w: first_for(w) for w in workflows.KEYS}
    return {"name": project.s.get("name"), "boundary": line.get("boundary"),
            "layout": None if not lay else {"turbines": lay["n_placed"], "capacity": fig("layout", "Installed capacity"),
                                            "picture": lay.get("map_print") or lay.get("map"), "turbine": (lay.get("turbine") or {}).get("name")},
            "energy": energy, "energy_label": _weakest_label([m.label for m in (wake, flow) if m]),     # the figure rests on both
            "energy_model": wake.name if wake else None,
            "flow_label": flow.label if flow else None, "flow_model": flow.name if flow else None,
            "scenario": sc["current"], "campaign": campaign, "land": land, "constraints": constraints, "homes": homes,
            "gaps": gaps, "stale": {s: project.stale_reason(s) for s in stale}, "changes": [{"at": a, "what": w} for a, w in changes],
            "next": nxt[0] if nxt else None, "also": nxt[1:4], "next_by_task": by_task,
            "stages": [{"title": s["title"], "state": s["state"], "open": s["open"][:4]} for s in stg],
            "open_points": [{"key": s["key"], "title": s["title"], "state": s["state"], "points": s["open"]} for s in stg],
            "open_count": sum(len(s["open"]) for s in stg), "energy_caution": energy_caution(project),
            "assumptions": _assumption_counts(project),
            "notice": "Screening estimates. Not for financing decisions."}


def _assumption_counts(project) -> dict:
    from . import assumptions  # noqa: PLC0415
    c = assumptions.summary(project)
    return {**c, "text": assumptions.count_text(c["total"], c["provisional"])}


def overview_main(argv, say=print) -> int:
    from .project import Project, ProjectError  # noqa: PLC0415
    if not argv:
        say("Usage: bohemian-wind overview FOLDER")
        return 2
    try:
        o = overview(Project.open(argv[0]))
    except ProjectError as e:
        say(f"ERROR: {e}")
        return 2
    say(o["name"] or "")
    for k in ("layout", "energy"):
        f = (o["layout"] or {}).get("capacity") if k == "layout" else o["energy"]
        if f:
            say(f"  {f['label']}: {f['text']}  [{f['step']} run {f['ran_at']}{'; OUT OF DATE: ' + f['stale'] if f['stale'] else ''}]")
    if o["energy_label"]:
        say(f"  Evidence label of the energy figure (its least tested model): {o['energy_label']}")
    if o["homes"]:
        h = o["homes"]
        say(f"  Homes over {h['noise_limit_dba']:g} dB(A): {h['noise_over']} of {h['assessed']}; over a flicker limit: {h['flicker_over']}  [environment run {h['ran_at']}]")
    for g in o["gaps"]:
        say(f"  Gap: {g}")
    if o["next"]:
        n = o["next"]
        say(f"Next investigation (rule {n['rule_number']}): {n['what']}\n  Why: {n['why']}\n  What would change it: {n['would_change_it']}")
    say(o["notice"])
    return 0
