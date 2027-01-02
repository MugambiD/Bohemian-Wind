"""Reports: what the program can write today, one list for the screen, the command line and the assistant.

Each report says what it holds, whether the calculations behind it are up to date and how many points are open, and
has one action: create. A report is never a step and never counts as one. Creating one runs no calculation, and a
report whose calculations are out of date is held back, as Export does. Every report lists its open points on its
first page.

[COMPLIANCE] No report says ready, complete, compliant or approved, and none is titled an energy yield assessment
(the accredited study lenders ask for), a feasibility study or an investment readiness review. The screening notice
stays on every report.
"""
from __future__ import annotations

import re
import shutil
from datetime import datetime
from html import escape
from pathlib import Path

from . import APP_NOTICE, issuer, notices

# key, title, what it holds, calculations it needs, calculations it uses when they have run, the stages whose open points it lists
REPORTS = (
    ("site_check", "Site check record",
     "The site check's one page for a decision: land left after the siting rules, slopes, what the maps show and what is "
     "known about each topic, from the latest site check run in the project.", (), (), ("explore",)),
    ("site_baseline", "Site baseline record",
     "The Word report of the baseline assessment: what is there, the land it takes, the distances and where they come from, what is known "
     "and what is not, with the map and the photos of a visit.", (), (), ("explore",)),
    ("restrictions_record", "Restrictions record",
     "The Word report of the restrictions register, by domain: who set each restriction, on which paper, the land it takes, and what the layout "
     "does not keep. It also holds the distances not known, and the conditions and promises with their dates.", (), (), ("explore", "design")),
    ("wind_resource", "Wind resource analysis",
     "The Word report of that name: the measurement, its checks, wind statistics, the long-term correction, shear and "
     "uncertainty.", ("data",), ("longterm", "map", "layout", "environment"), ("measure",)),
    ("measurements", "Measurements and data quality",
     "The mast data report and its Excel summary: every channel, the records flagged and why, and the statistics.",
     ("data",), (), ("measure",)),
    ("flow", "Wind flow and model comparison",
     "The model comparison's maps and tables: every wind map and wake model that ran on the site, side by side, never "
     "ranked.", ("map", "compare"), ("layout",), ("measure", "design")),
    ("layout_energy", "Layout and energy estimate",
     "The micrositing Word report: wind map, siting rules, layout, energy by turbine, its uncertainty and the screening.",
     ("layout",), ("longterm", "environment"), ("measure", "design")),
    ("environment", "Environmental and permitting evidence",
     "One folder for the authorities and consultants: turbine coordinates with tip heights, GIS files, the "
     "constraint record, the noise and shadow flicker tables, maps and a summary page.",
     ("layout", "environment"), (), ("explore", "design")),
    ("works_costs", "Preliminary works, grid and costs",
     "The Word report of that name: roads, earthworks, foundations, cables, the line to the grid and your own costs for the "
     "present layout, from the tools' runs in the project.", ("layout",), (), ("design", "decide")),
    ("scenarios", "Scenario comparison",
     "The scenarios kept in the project, side by side: energy, capacity, wake loss, homes over the limits and what "
     "changed from the one before.", ("layout",), (), ("design", "decide")),
    ("decision", "Decision record",
     "The one-page record: what is known about each topic, how sure and from where, what is open, and a place for the "
     "decision and who made it.", (), (), ("explore", "measure", "design", "decide")),
    ("summary", "Project summary",
     "The project wind summary Word report: the site, the wind, the layout and the energy, each with what it rests on.",
     ("data",), ("longterm", "map", "layout", "environment"), ("explore", "measure", "design", "decide")),
    ("full", "Full project report",
     "The consolidated report: stage by stage, every figure with the run and the inputs it comes from, what is known "
     "about the site, the models and the assumptions.", (), (), ("explore", "measure", "design", "decide")),
)
KEYS = tuple(r[0] for r in REPORTS)
# what a site without a mast cannot have, and why; its results stay on the screens and in each calculation's files
NOT_WITHOUT_MAST = {
    "measurements": "A site without a mast has no measurement to report.",
    "wind_resource": "The Word reports describe a measurement campaign, and this site has no mast. Its results are on the screens and in each calculation's files.",
    "layout_energy": "The Word reports describe a measurement campaign, and this site has no mast. Its results are on the screens and in each calculation's files.",
    "summary": "The Word reports describe a measurement campaign, and this site has no mast. Its results are on the screens and in each calculation's files.",
    "environment": "The permitting evidence is built on a measured wind, and this site has no mast. The noise and shadow flicker tables are in that calculation's files.",
}
WORDS_NEVER = ("ready", "complete", "compliant", "approved")


class ReportError(ValueError):
    """A report that cannot be written now; the message says what it needs."""


def _row(key: str) -> tuple:
    for r in REPORTS:
        if r[0] == key:
            return r
    raise ReportError(f"Unknown report {key!r}. The reports are: {', '.join(KEYS)}.")


def stages_of(key: str) -> tuple:
    """The stage reviews a report covers: its open points, on the Reports page and on its own first page."""
    return _row(key)[5]


def slug(project) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", project.s["name"] or "").strip("_")[:40] or "project"


def open_points(project, stages: tuple, stg: list | None = None) -> list:
    """The stage reviews' open points of the stages a report covers, as (stage title, point). A report on the wind
    alone shows the wind map as well, so wind maps that part are named in it too."""
    from . import review  # noqa: PLC0415
    stg = stg if stg is not None else review.stages(project)
    out = [(s["title"], p) for s in stg if s["key"] in stages for p in s["open"]]
    if "measure" in stages and "design" not in stages:
        title = next((s["title"] for s in stg if s["key"] == "design"), "Design")
        out += [(title, p) for p in review.flow_points(project)]
    return out


def baseline_points(project) -> list:
    """The open points of the baseline assessment itself: what the Site baseline record lists. Without a baseline that is one:
    nothing recorded is not nothing open."""
    if not project.s["layout"].get("baseline_file"):
        return [("Baseline", "No baseline assessment yet: what stands on and round the site, and what it rules out, is not known.")]
    from . import confidential  # noqa: PLC0415
    from .project import ProjectError  # noqa: PLC0415
    try:
        return [("Baseline", o["text"]) for o in confidential.outward(project).a["open"]]
    except ProjectError:
        return []


def _calc_rows(project, keys) -> list:
    from . import workflows  # noqa: PLC0415
    memo: dict = {}
    return [{"key": k, "title": workflows.ITEMS[k][0], "state": workflows.calc_state(project, k, memo)} for k in keys]


def _files(project, key: str) -> list:
    """The report's files as they stand in the project, newest version only."""
    f, s = project.folder, slug(project)
    if key in ("site_baseline", "restrictions_record", "wind_resource", "layout_energy", "summary", "works_costs"):
        name = {"site_baseline": f"Site_Baseline_Record_{s}", "restrictions_record": f"Restrictions_Record_{s}", "wind_resource": f"Wind_Resource_Analysis_{s}", "layout_energy": f"Micrositing_{s}", "summary": f"Project_Wind_Summary_{s}",
                "works_costs": f"Preliminary_Works_and_Costs_{s}"}[key]
        return [f"reports/{name}{x}" for x in (".docx", ".pdf") if (f / "reports" / f"{name}{x}").is_file()]
    if key == "measurements":
        d = project.result("data") or {}
        return [x for x in (f"reports/Measurements_and_data_quality_{s}.html", d.get("excel")) if x and (f / x).is_file()]
    if key == "environment":
        pk = project.result("pack") or {}
        return [pk["index"]] if pk.get("index") and (f / pk["index"]).is_file() else []
    if key == "decision":
        return ["decision/decision_record.html"] if (f / "decision" / "decision_record.html").is_file() else []
    if key == "full":
        return ["reports/consolidated_report.html"] if (f / "reports" / "consolidated_report.html").is_file() else []
    name = {"flow": "Wind_flow_and_model_comparison", "scenarios": "Scenario_comparison", "site_check": "Site_check_record"}[key]
    return [f"reports/{name}_{s}.html"] if (f / "reports" / f"{name}_{s}.html").is_file() else []


def status(project, key: str | None = None):
    """One row per report (or the one asked): what it holds, its calculations and whether they are up to date, the open
    points, the files there are now, and whether it can be created and why not."""
    from . import review  # noqa: PLC0415
    rows, all_stages = [], review.stages(project)
    nomast = bool(project.result("data")) and not project.measured()
    for k, title, holds, needs, uses, stg in REPORTS:
        if key and k != key:
            continue
        calcs = _calc_rows(project, list(needs) + [u for u in uses if project.result(u) and u not in needs])
        missing = [c["title"] for c in calcs if c["key"] in needs and c["state"] in ("ready", "blocked")]
        stale = [c["title"] for c in calcs if c["state"] == "stale"]
        why = ("Needs " + ", ".join(missing) + " first." if missing else
               "Out of date: run " + ", ".join(stale) + " again first (Run workflow). Nothing out of date goes into a report." if stale and k != "full" else "")
        if k == "site_check" and not _site_check(project):
            why = "Needs a site check run in this project: open Site check in Explore and run it from the site's boundary."
        behind = _behind(project, "site_check") if k == "site_check" and not why else None
        if behind:
            why = f"Out of date. {' '.join(behind['why'])} Run “{behind['title']}” again first: nothing out of date goes into a report."
        if k in ("site_baseline", "restrictions_record") and not project.s["layout"].get("baseline_file"):
            why = "Needs a site baseline in this project: open Baseline assessment in Design and start one from open data, from a file or on the map."
        if k == "measurements" and project.result("data") and not project.result("data").get("report"):
            why = ("This mast is known from summary tables, so there are no records to report on. The wind resource analysis sets out "
                   "what the tables say.")
        works = _works(project) if k == "works_costs" and project.result("layout") else ({}, [], [])
        if k == "works_costs" and not why and not works[0]:
            why = (("Every run of roads, foundations, cables, grid or costs in this project is out of date. " if works[1] else "")
                   + "Needs a run of roads, foundations, cables, grid or costs for this layout: \"From the layout to its cost in one go\" makes them all.")
        if nomast and k in NOT_WITHOUT_MAST:
            why = NOT_WITHOUT_MAST[k]
        pts = baseline_points(project) if k in ("site_baseline", "restrictions_record") else open_points(project, stg, all_stages)
        based, made = "", _files(project, k)
        written = [x for x in made if not x.startswith("runs/")]      # what a run itself left is of that run
        older = bool(written) and _older(project, k, calcs, written, tuple(works[0]) if k == "works_costs" else ())
        if k in ("site_baseline", "restrictions_record") and project.s["layout"].get("baseline_file"):
            based = f"Baseline {project.s['layout']['baseline_file'].rsplit('/', 1)[-1]}"
        elif k == "site_check" and _site_check(project):
            based = "Site check run of " + _at(_site_check(project) / "run.json")
        elif k == "works_costs" and works[0]:
            based = f"{len(works[0])} tool run{'s' if len(works[0]) != 1 else ''}, the newest of {max(str(r.get('at') or '') for _, r in works[0].values())}"
        elif k == "flow" and project.result("map"):
            from . import workflows  # noqa: PLC0415
            rec = workflows.latest_tool_run(project, "model_lineup")
            based = f"Model comparison of {rec.get('at', '')}" if rec else ""
        rows.append({"key": k, "title": title, "holds": holds, "calculations": calcs, "based_on": based,
                     "up_to_date": all(c["state"] == "done" for c in calcs), "open": len(pts), "open_points": [p for _, p in pts],
                     "files": made, "older": older, "can_create": not why, "why_not": why,
                     "again": {"text": " ".join(behind["why"]), "tools": [{k_: behind[k_] for k_ in ("key", "title")}]} if behind else _again(works[2])})
    return rows[0] if key else rows


def _older(project, key: str, calcs: list, written: list, tools: tuple) -> bool:
    """Whether a report was written from other results than those of today. One that an earlier version wrote says only when: it is older when
    a calculation or a run it holds was made after it or is out of date, and when the cost table has changed since."""
    from . import standing  # noqa: PLC0415
    kept = (project.s.get("reports_made") or {}).get(key)
    if kept:
        return kept.get(standing.KEPT_AS) != standing.report_marks(project, key, [c["key"] for c in calcs], tools)
    from .economics import terms  # noqa: PLC0415
    from .reports import works  # noqa: PLC0415
    now, steps = standing.now(project), [c["key"] for c in calcs]
    newest = [str((project.result(q) or {}).get("at") or "") for q in steps]
    for t in (*standing.REPORT_RUNS.get(key, ()), *(works.TOOLS if key == "works_costs" else ())):
        got = now.run_of(t, True)
        if got and got[2]:                                                # it was written from a run that is out of date, or from one before that
            return True
        newest.append(str(got[1].get("at") or "") if got else "")
    table = terms.of(project).get("costs")
    if table and any("cost" in standing.STEP_GIVES.get(q, ()) for q in steps) and Path(table).is_file():
        newest.append(datetime.fromtimestamp(Path(table).stat().st_mtime).strftime("%Y-%m-%d %H:%M:%S"))      # the cost beside the layout is that of the table as it stands
    return bool(max(newest, default="") and min(datetime.fromtimestamp((project.folder / x).stat().st_mtime) for x in written).strftime("%Y-%m-%d %H:%M:%S") < max(newest))


def _behind(project, tool: str) -> dict | None:
    """The run of a tool that a report is written from, when it no longer stands: {"key", "title", "why"}."""
    from . import standing, toolbox  # noqa: PLC0415
    got = standing.now(project).run_of(tool)
    return {"key": tool, "title": toolbox.title(tool), "why": got[2]} if got and got[2] else None


def _at(run_json) -> str:
    try:
        import json  # noqa: PLC0415
        return str(json.loads(run_json.read_text(encoding="utf-8")).get("at") or "")
    except (OSError, ValueError):
        return ""


def _works(project) -> tuple:
    from .reports import works  # noqa: PLC0415
    return works.runs(project)


def _again(earlier: list) -> dict | None:
    """What a report leaves out because an earlier version worked it out in another way, and the tools that make it anew."""
    if not earlier:
        return None
    from . import toolbox  # noqa: PLC0415
    from .reports import works  # noqa: PLC0415
    return {"text": works.earlier_words(earlier), "tools": [{"key": k, "title": toolbox.title(k)} for k in dict.fromkeys(r["again"] for r in earlier)]}


def _site_check(project):
    """The folder of the newest site check run in the project that wrote its one page, or None."""
    import json  # noqa: PLC0415
    from .toolbox import is_example  # noqa: PLC0415
    folder = project.folder / "tools"
    for d in sorted(folder.glob("site_check_*"), reverse=True) if folder.is_dir() else ():
        if (d / "decision_record.html").is_file() and (d / "run.json").is_file():
            try:
                rec = json.loads((d / "run.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not is_example(rec):               # invented data is no record of this site
                return d
    return None


def _relink(html: str, was, now) -> str:
    """Point a page's relative pictures and links, written for its own folder, at the same files from another folder."""
    import os  # noqa: PLC0415
    up = os.path.relpath(was, now).replace("\\", "/")
    def fix(m):
        v = m.group(3)
        if re.match(r"^(?:[a-z][a-z0-9+.-]*:|/|#|\.\./)", v, re.I):
            return m.group(0)
        return f"{m.group(1)}={m.group(2)}{up}/{v}{m.group(2)}"
    return re.sub(r"\b(src|href)=(['\"])([^'\"]*)\2", fix, html)


def _from_now(html: str, project) -> str:
    """A run's own page as a report of this project: it names who the report is from today, not on the day of the run."""
    mine = issuer.line_html(issuer.details(project))
    was = re.search(r'<div class="small prepared">.*?</div>(?:<div class="small">.*?</div>)?', html, re.S)
    if was:
        return html[:was.start()] + mine + html[was.end():]
    at = html.find('<div class="notice">')
    return html[:at] + mine + html[at:] if at >= 0 else html


def _page(project, title: str, body: str, points: list) -> str:
    e = lambda v: escape(str(v if v is not None else ""))  # noqa: E731
    from . import trial  # noqa: PLC0415
    pts = "".join(f"<li>{e(p)}</li>" for p in points) or "<li>None recorded.</li>"
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(project.s['name'])}: {e(title)}</title>
<style>body{{font:13px/1.45 system-ui,Segoe UI,Arial,sans-serif;color:#1b1f24;max-width:980px;margin:24px auto;padding:0 20px}}
h1{{font-size:21px;margin:0 0 2px}}h2{{font-size:15px;margin:22px 0 6px}}table{{border-collapse:collapse;width:100%}}
td,th{{border-bottom:1px solid #ddd;padding:5px 8px;text-align:left;vertical-align:top}}small,.small{{color:#555;font-size:12px}}
.notice{{border:1px solid #c9b26a;background:#fbf6e3;padding:8px 10px;margin:12px 0}}.open{{border-left:3px solid #8a6d1a;padding-left:10px}}
img{{max-width:100%}}</style></head><body>
<h1>{e(project.s['name'])}: {e(title)}</h1><div class="small">Written {datetime.now():%d %B %Y, %H:%M} by Bohemian Wind {e(trial.version())}.</div>
{issuer.line_html(issuer.details(project))}
<div class="notice">{e(APP_NOTICE)}</div>
<h2>Open points</h2><ul class="open">{pts}</ul>
{body}
</body></html>"""


def create(project, key: str, log=print) -> dict:
    """Write the report now, from the results as they stand; returns {"key", "title", "files", "at"}. Runs no calculation."""
    k, title, holds, needs, uses, stg = _row(key)
    st = status(project, key)
    if not st["can_create"]:
        raise ReportError(st["why_not"])
    from . import confidential  # noqa: PLC0415
    from .project import ProjectError  # noqa: PLC0415
    if k not in ("site_baseline", "restrictions_record"):      # those are worked out anew each time
        try:
            confidential.guard(project)
        except ProjectError as x:
            raise ReportError(str(x)) from x
    points = st["open_points"]
    f, s = project.folder, slug(project)
    e = lambda v: escape(str(v if v is not None else ""))  # noqa: E731
    files: list = []
    if k in ("site_baseline", "restrictions_record", "wind_resource", "layout_energy", "summary", "works_costs"):
        from .reports import baseline_record, build, restrictions_record, works  # noqa: PLC0415
        from .reports.kit import ReportError as KitError  # noqa: PLC0415
        fn, name = {"site_baseline": (baseline_record.site_baseline, f"Site_Baseline_Record_{s}.docx"),
                    "restrictions_record": (restrictions_record.restrictions, f"Restrictions_Record_{s}.docx"),
                    "wind_resource": (build.wind_resource, f"Wind_Resource_Analysis_{s}.docx"),
                    "layout_energy": (build.micrositing, f"Micrositing_{s}.docx"),
                    "summary": (build.summary, f"Project_Wind_Summary_{s}.docx"),
                    "works_costs": (works.works_costs, f"Preliminary_Works_and_Costs_{s}.docx")}[k]
        try:
            path = fn(project, project.path("reports", name))
        except (ValueError, KitError, OSError) as x:
            raise ReportError(f"{title} not written: {x}") from x
        files.append(project.rel(path))
        try:
            from .reports import pdf  # noqa: PLC0415
            if pdf.convert([path], log=log):
                files.append(project.rel(path.with_suffix(".pdf")))
        except Exception as x:  # noqa: BLE001  (the Word file stands without its PDF copy)
            log(f"PDF copy not made: {x}")
    elif k == "measurements":
        d = project.result("data")
        src = f / d["report"]
        html = notices.refresh(src.read_text(encoding="utf-8"))
        block = ("<section style='border:1px solid #c9b26a;background:#fbf6e3;padding:8px 12px;margin:12px 0'><h2>Open points</h2><ul>"
                 + ("".join(f"<li>{e(p)}</li>" for p in points) or "<li>None recorded.</li>") + "</ul>"
                 + issuer.line_html(issuer.details(project)) + "</section>")
        m = re.search(r"<body[^>]*>", html)
        html = html[:m.end()] + block + html[m.end():] if m else block + html
        out = project.path("reports", f"Measurements_and_data_quality_{s}.html")
        html = _relink(html, src.parent, out.parent)
        out.write_text(html, encoding="utf-8")
        files += [project.rel(out)] + ([d["excel"]] if d.get("excel") and (f / d["excel"]).is_file() else [])
    elif k == "flow":
        from . import workflows  # noqa: PLC0415
        rec = workflows.latest_tool_run(project, "model_lineup")
        r, folder = rec["result"], f / "tools" / rec["folder"].replace("\\", "/").split("/")[-1]
        d = r.get("data") or {}
        n = lambda v, f: "" if v is None else format(v, f)  # noqa: E731     (no layout yet: no figure at the turbines)
        flow = "".join(f"<tr><td>{e(x.get('model'))}</td><td>{n(x.get('mean_ms'), '.2f')}</td><td>{n(x.get('mean_at_turbines_ms'), '.2f')}</td>"
                       f"<td>{n(x.get('energy_gwh'), '.1f')}</td><td>{e(x.get('label'))}</td></tr>" for x in d.get("flow") or [])
        wake = "".join(f"<tr><td>{e(x.get('model'))}</td><td>{n(x.get('wake_loss_pct'), '.2f')}</td><td>{n(x.get('after_wakes_gwh'), '.1f')}</td>"
                       f"<td>{e(x.get('label'))}</td></tr>" for x in d.get("wake") or [])
        pics = []
        for im in r.get("images") or []:
            src = folder / im["file"]
            if src.is_file():
                shutil.copyfile(src, project.path("reports", f"flow_{s}_{im['file']}"))
                pics.append(f"<figure><img src='flow_{e(s)}_{e(im['file'])}' alt='{e(im.get('alt'))}'><figcaption class='small'>{e(im.get('alt'))}</figcaption></figure>")
        body = (f"<p class='small'>The model comparison of {e(rec['at'])}, at {d.get('height_m', 0):g} m. Agreement between models is not "
                "accuracy: only a measurement neither was tied to can say which is closer, and no such measurement is on record here.</p>"
                f"<h2>Wind flow</h2><table><tr><th>Method</th><th>Mean wind, m/s</th><th>At turbines, m/s</th><th>Energy, GWh a year (preliminary)</th><th>Evidence label</th></tr>{flow}</table>"
                + (f"<h2>Wake models</h2><table><tr><th>Model</th><th>Wake loss, %</th><th>After wakes, GWh a year</th><th>Evidence label</th></tr>{wake}</table>" if wake else "")
                + "".join(pics) + "".join(f"<p class='small'>{e(c)}</p>" for c in r.get("cautions") or []))
        out = project.path("reports", f"Wind_flow_and_model_comparison_{s}.html")
        out.write_text(_page(project, title, body, points), encoding="utf-8")
        files.append(project.rel(out))
    elif k == "environment":
        project.run("pack", log=log)
        files += _files(project, "environment")
    elif k == "scenarios":
        from . import comparison, landstates, layouts  # noqa: PLC0415
        t, one = layouts.table(project), comparison.table(project)
        L = one["layouts"]
        cell = lambda x, r: e(x["says"].get(r["key"]) or "–") if x["values"].get(r["key"]) is None else f"{x['values'][r['key']]:,.{r['digits']}f}"  # noqa: E731
        rows = "".join(f"<tr><th colspan='{len(L) + 1}'>{e(name)}</th></tr>" + "".join(f"<tr><td>{e(r['label'])}{', ' + e(r['unit']) if r['unit'] else ''}</td>" + "".join(f"<td>{cell(x, r)}</td>" for x in L) + "</tr>"
                                                                                       for r in one["rows"] if r["group"] == g) for g, name in one["groups"])
        against = "".join(f"<h3>{e(x['name'])} against {e(one['base'])}</h3><p>{e('; '.join(x['changed']))}.</p><ul>" + "".join(f"<li>{e(w)}</li>" for w in x["why"] + x["mind"]) + "</ul>" for x in L if x["name"] != one["base"])
        chosen = comparison.which(project)
        made = "".join(f"<tr><td>{e(x['name'])}</td><td>{e(x.get('parent') or '')}</td><td>{e('; '.join(x.get('changes') or []))}</td><td>{e(x.get('ran_at') or '')}</td></tr>" for x in t["scenarios"])
        body = ("<h2>Every layout side by side</h2>" + (f"<p><b>The developer's choice: {e(chosen['said'])}.</b> The program recommends none.</p>" if chosen else "<p>No layout has been marked as chosen. The program recommends none.</p>")
                + "<table><tr><th></th>" + "".join(f"<th>{e(x['name'])}{'<br><small>chosen by the developer</small>' if x['chosen'] else ''}{'<br><small>in use</small>' if x['in_use'] else ''}</th>" for x in L) + f"</tr>{rows}</table>"
                "<p class='small'>The energy is that of each layout's own completed run. The costs of all stand on the costs and terms of the project as they are now. Nothing here ranks them.</p>"
                + (f"<h2>What changed, and why</h2>{against}<p class='small'>The parts of a change add up to it: each is the share that one factor has in it.</p>" if against else "")
                + (f"<h2>Where they come from</h2><table><tr><th>Scenario</th><th>Made from</th><th>What was changed</th><th>Run</th></tr>{made}</table>" if made else "")
                + "<h2>The ground under the turbines</h2><table><tr><th>Turbines (MW)</th>" + "".join(f"<th>{e(x['name'])}</th>" for x in t["scenarios"]) + "</tr>"
                + "".join(f"<tr><td>{e(r[0])}</td>" + "".join(f"<td>{e(c)}</td>" for c in r[1:]) + "</tr>" for r in landstates.rows([x["land"] for x in t["scenarios"]]))
                + f"</table><p class='small'>As the parcels, the register and the zones stand now. A turbine stands in one state. {e(landstates.RECORD)}</p>")
        out = project.path("reports", f"Scenario_comparison_{s}.html")
        out.write_text(_page(project, title, body, points), encoding="utf-8")
        files.append(project.rel(out))
    elif k == "decision":
        from . import decide  # noqa: PLC0415
        files.append(decide.record(project)["file"])
    elif k == "full":
        from . import review  # noqa: PLC0415
        files.append(review.report(project)["file"])
    elif k == "site_check":
        run = _site_check(project)
        html = _from_now(notices.refresh((run / "decision_record.html").read_text(encoding="utf-8")), project)
        target = project.path("reports", f"Site_check_record_{s}.html")
        if "<h2>Open points</h2>" not in html:            # a run from before the record put its open points at the top
            m = re.search(r"<body[^>]*>", html)
            block = ("<section style='border:1px solid #c9b26a;background:#fbf6e3;padding:8px 12px;margin:12px 0'><h2>Open points</h2><ul>"
                     + ("".join(f"<li>{e(p)}</li>" for p in points) or "<li>None recorded.</li>") + "</ul></section>")
            html = html[:m.end()] + block + html[m.end():] if m else block + html
        target.write_text(_relink(html, run, target.parent), encoding="utf-8")
        for extra in ("site_check.geojson", "evidence.csv"):     # the run's GIS file and evidence table go beside it
            if (run / extra).is_file():
                shutil.copyfile(run / extra, project.path("reports", f"Site_check_{s}_{extra}"))
                files.append(f"reports/Site_check_{s}_{extra}")
        files.insert(0, project.rel(target))
    log(f"{title}: " + ", ".join(files))
    from . import standing  # noqa: PLC0415
    at = f"{datetime.now():%Y-%m-%d %H:%M:%S}"
    project.s.setdefault("reports_made", {})[k] = {"at": at, standing.KEPT_AS: standing.report_marks(project, k, [c["key"] for c in st["calculations"]], tuple(_works(project)[0]) if k == "works_costs" else ())}
    project.save()
    return {"key": k, "title": title, "files": files, "at": at}


def main(argv, say=print) -> int:
    """bohemian-wind reports FOLDER [--create KEY] [--name N --organisation O --logo FILE --prefix P --footer LINE]: the
    reports and where each stands, or write one; the details say who the reports are from and are kept for the next."""
    from .project import Project, ProjectError  # noqa: PLC0415
    if not argv:
        say("Usage: bohemian-wind reports FOLDER [--create KEY] [--name N] [--organisation O] [--logo FILE] [--prefix P] [--footer LINE]\n"
            "keys: " + ", ".join(KEYS))
        return 2
    try:
        project = Project.open(argv[0])
        given = {k: argv[argv.index(f"--{k}") + 1] for k in (*issuer.FIELDS, "logo") if f"--{k}" in argv and argv.index(f"--{k}") + 1 < len(argv)}
        if given:
            issuer.save(project, given)
        say(f"Prepared by: {issuer.who(issuer.details(project))}")
        if "--create" in argv:
            key = argv[argv.index("--create") + 1] if argv.index("--create") + 1 < len(argv) else ""
            out = create(project, key, log=say)
            say("Written: " + ", ".join(out["files"]))
            say(APP_NOTICE)
            return 0
        for r in status(project):
            state = "up to date" if r["up_to_date"] else "calculations out of date or missing"
            say(f"{r['key']:<14} {r['title']}: {state}; {r['open']} points open" + (f"  [{r['why_not']}]" if r["why_not"] else ""))
        say(APP_NOTICE)
        return 0
    except (ProjectError, ReportError, issuer.IssuerError) as e:
        say(f"ERROR: {e}")
        return 2
