"""Word report of the preliminary works, the grid and the costs: what the tools of modules 8 to 10 found for a project's
present layout, set out in one document.

It calculates nothing. Each part comes from the newest run of its tool in the project, alone or as a stage of "From the
layout to its cost in one go". A run made before the present layout is named and left out, and so is one that an earlier
version of the program worked out in another way: the report says what was different, and which tool to run again.

[COMPLIANCE] Preliminary quantities from public terrain and rough rules, and costs that are the user's own. Not a design, not
a price, not a feasibility study, and not for financing decisions. The notice stands on the cover and at the end.
"""
from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from .. import issuer, places
from .kit import NOTICE, TEXT_W_CM, Report

# part of the report: (tool, what it is called there, how many of its tables are printed; the others are named)
PARTS = (
    ("Roads and earthworks", (("access_roads", "Roads to the turbines", 2), ("earthworks", "Soil to move", 3))),
    ("Foundations and quantities", (("foundations", "Foundations", 2), ("civil_quantities", "Quantities of the civil works", 1))),
    ("Cables and the line to the grid", (("collector_network", "Cables between the turbines", 2), ("grid_connection", "Line to the grid", 2),
                                         ("line_rating", "The line and the weather", 2), ("hybrid_connection", "Wind and sun on one line", 2))),
    ("Costs", (("cost_table", "Capital and yearly costs", 5),)),
    ("Year by year", (("cash_flow", "Cash flow", 3), ("economics_study", "What moves the result", 2))),
)
TOOLS = tuple(t for _, ts in PARTS for t, *_ in ts)
NAMES = {t: n for _, ts in PARTS for t, n, _ in ts}
CHAIN = "design_chain"                     # the tool that makes all of them, one after the other
MOST_COLUMNS, MOST_ROWS = 8, 40
ASSUMED = "Assumptions used"               # the tools' table of that name: gathered in one at the end
CHAR_CM, PAD_CM = 0.176, 0.44              # a letter of the table's print, and the margins of a cell


def _records(project):
    """(folder, record) of every tool run kept in the project, those inside a chain among them."""
    root = project.folder / "tools"
    for f in [*root.glob("*/run.json"), *root.glob("design_chain_*/*/run.json")] if root.is_dir() else ():
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and rec.get("tool") in TOOLS and isinstance(rec.get("result"), dict):
            yield f.parent, places.at_home(rec, f.parent)


def runs(project) -> tuple:
    """({tool: (folder, record)} for the present layout, [titles of tools that only ran before it], [runs for this layout that an earlier
    version worked out in another way: {"tool", "title", "at", "version", "why", "again", "instead"}]). again: the tool that makes it anew;
    instead: an older run that this change does not touch stands in its place."""
    from .. import methods  # noqa: PLC0415
    from ..toolbox import is_example  # noqa: PLC0415
    since = str((project.result("layout") or {}).get("at") or "")
    kept = [(f, r) for f, r in _records(project) if not is_example(r) and not _elsewhere(project, r)]
    # a cost inside a chain that was given the energy after the chain's own losses rests on those losses
    chains = {f.parent for f, r in kept if f.parent.name.startswith(CHAIN) and methods.earlier(r)}
    now, before, other = {}, {}, {}
    for folder, rec in kept:
        at, why = str(rec.get("at") or ""), methods.earlier(rec)
        if not why and folder.parent in chains and (rec.get("inputs") or {}).get("energy_gwh") is not None:
            why = ["took the energy after the losses that this version worked out"]
        box = before if at < since else other if why else now
        if rec["tool"] not in box or at > str(box[rec["tool"]][1].get("at") or ""):
            box[rec["tool"]] = (folder, rec, why) if box is other else (folder, rec)
    earlier = [{"tool": t, "title": NAMES[t], "at": str(other[t][1].get("at") or ""), "version": str((other[t][1].get("versions") or {}).get("bohemian_wind") or ""),
                "why": other[t][2], "again": CHAIN if other[t][0].parent.name.startswith(CHAIN) else t, "instead": t in now}
               for t in TOOLS if t in other and (t not in now or str(other[t][1].get("at") or "") > str(now[t][1].get("at") or ""))]
    return now, [NAMES[t] for t in TOOLS if t in before and t not in now and t not in other], earlier


def _and(names: list) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


def earlier_words(rows: list) -> str:
    """The runs that are left out because an earlier version worked them out in another way: which, when, with what, why, and what to run."""
    from .. import toolbox  # noqa: PLC0415
    if not rows:
        return ""
    groups: dict = {}
    for r in rows:
        groups.setdefault((r["at"][:10], r["version"], tuple(r["why"])), []).append(r)
    said = []
    for (day, version, why), rs in groups.items():
        when = f"{datetime.strptime(day, '%Y-%m-%d'):%d %B %Y}".lstrip("0") if day else "a day it does not name"
        said.append(f"{_and([r['title'] for r in rs])}, run on {when} with version {version or 'unknown'}, {'; '.join(why)}.")
    held = [r["title"] for r in rows if r["instead"]]
    if held:
        said.append(f"For {_and(held)} an older run stands in {'its' if len(held) == 1 else 'their'} place.")
    again = list(dict.fromkeys(r["again"] for r in rows))
    return ("Left out, because an earlier version of the program worked these out in another way. " + " ".join(said)
            + f" Run {_and([f'“{toolbox.title(k)}”' for k in again])} again, and this report holds {'it' if len(rows) == 1 else 'them'}.")


def _elsewhere(project, rec: dict) -> bool:
    """A run that names another project."""
    named = (rec.get("inputs") or {}).get("project")
    try:
        return bool(named) and Path(str(named)).resolve() != project.folder.resolve()
    except OSError:
        return False


def two_answers(found: dict) -> str:
    """The cash flow and the study of what moves it each give a cost of energy. Two runs with different settings give two of them, and a
    report that holds both says so and why. Empty when the two agree as printed, or one is not there."""
    from .. import toolbox  # noqa: PLC0415
    runs_ = [found[k][1] for k in ("cash_flow", "economics_study") if k in found]
    costs = [(r["result"].get("data") or {}).get("cost_of_energy") for r in runs_]
    if len(costs) < 2 or not all(costs) or f"{costs[0]:.1f}" == f"{costs[1]:.1f}":
        return ""
    differ = []
    for p in next(t["params"] for t in toolbox.listing() if t["key"] == "economics_study"):
        key, was = p["key"], [(r.get("inputs") or {}).get(p["key"]) for r in runs_]
        if key == "project" or key not in (runs_[0].get("inputs") or {}):
            continue
        if p["kind"] in ("file", "folder"):
            marks = [((r.get("input_files") or {}).get(key) or {}).get("sha256") for r in runs_]
            if marks[0] != marks[1]:
                differ.append(f"{p['label']} ({'another file' if all(marks) else 'given to one of them only'})")
            continue
        given = [v not in (None, "") for v in was]
        was = [v if g else p.get("default") for v, g in zip(was, given)]
        if key in ("energy_gwh", "capacity_mw", "turbines", "rotor_m") and not all(given):        # left to the project, which is the same for both
            continue
        said = [f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else "none" if v in (None, "") else str(v) for v in was]
        if said[0] != said[1]:
            unit = f" {p['unit']}" if p.get("unit") else ""
            differ.append(f"{p['label']} ({said[0]} and {said[1]}{unit})")
    money = (runs_[0]["result"].get("data") or {}).get("currency") or ""
    why = f"The two runs were given different settings: {'; '.join(differ)}." if differ else "The two runs were made with the same settings at different times: something they rest on has changed between them."
    return (f"This report holds two costs of energy: {costs[0]:.1f} {money} per MWh from Cash flow and {costs[1]:.1f} from What moves the result. {why} "
            "Run one of them again with the settings of the other, and one figure is left.")


def _widths(head: list, rows: list) -> list:
    """Column widths in cm: each holds its longest word, and what is left goes to those with more to say."""
    def text(v):
        return "" if v is None else str(v)
    least = [max([1.12 * len(w) for w in text(h).split()] + [len(w) for r in rows for w in text(r[i] if i < len(r) else "").split()] + [2]) for i, h in enumerate(head)]
    want = [max([1.12 * len(text(h)), *[len(text(r[i] if i < len(r) else "")) for r in rows]]) for i, h in enumerate(head)]
    least, want = [min(v, 26) * CHAR_CM + PAD_CM for v in least], [min(v, 46) * CHAR_CM + PAD_CM for v in want]
    spare, wish = TEXT_W_CM - sum(least), [max(w - m, 0.0) for w, m in zip(want, least)]
    return [m + max(spare, 0.0) * (w / sum(wish) if sum(wish) else 1 / len(least)) for m, w in zip(least, wish)]


def _table(doc, t: dict, said: list) -> None:
    head, rows = [str(h) for h in t.get("head") or []], [list(r) for r in t.get("rows") or []]
    if not head or not rows:
        return
    if len(head) > MOST_COLUMNS:
        left = "; ".join(head[MOST_COLUMNS:])
        said.append(f"{t.get('title') or 'A table'}: {left} {'is' if len(head) == MOST_COLUMNS + 1 else 'are'} in the run's folder.")
        head, rows = head[:MOST_COLUMNS], [r[:MOST_COLUMNS] for r in rows]
    wide = _widths(head, rows[:MOST_ROWS])
    doc.table(head, rows[:MOST_ROWS], widths=wide, caption=str(t.get("title") or "Result"), size=8.5 if sum(wide) <= TEXT_W_CM + 0.01 else max(8.5 * TEXT_W_CM / sum(wide), 6.5))
    if len(rows) > MOST_ROWS:
        doc.small(f"{len(rows) - MOST_ROWS} more rows in the run's folder.")
    if t.get("note"):
        doc.small(str(t["note"]))


def works_costs(project, path, date: datetime | None = None) -> Path:
    from .build import _open_points, _slug  # noqa: PLC0415
    lay = project.result("layout")
    if not lay:
        raise ValueError("Run Layout and energy first.")
    found, older, earlier = runs(project)
    if not found:
        raise ValueError("No run of roads, foundations, cables, grid or costs for the present layout. " + earlier_words(earlier))
    date, name = date or datetime.now(), project.s["name"] or "Project"
    t, u = lay["turbine"], lay.get("uncertainty") or {}
    doc = Report("Preliminary Works, Grid and Costs", name, f"WRK-{_slug(name)}-{date:%Y%m%d}", ["Roads, foundations, cables, grid connection and costs of one layout"], date,
                 by=issuer.details(project))
    doc.control(basis=[("Layout", f"{lay['n_placed']} turbines, {lay['capacity_mw']:.1f} MW, hub height {t['hub_m']:g} m, worked out on {lay.get('at', '')}"),
                       ("Energy", f"{lay['p50_gwh']:.1f} GWh a year, P50" + (" (complex terrain: needs an independent flow study)" if u.get("withheld") else "")),
                       ("Prices", "Those of the user's own cost table. The program holds no price list."),
                       ("Ground", "Terrain from a public or loaded height model. No survey and no soil investigation, unless a part says so.")])
    _open_points(doc, project, "works_costs")
    assumed = []
    parts = [(title, [(k, n, m) for k, n, m in tools if k in found]) for title, tools in PARTS]
    parts = [(title, tools) for title, tools in parts if tools]
    titles = ["The figures in short", *[title for title, _ in parts], "What was assumed", "The runs behind this report", "What comes next"]
    doc.contents()

    doc.h1(titles[0])
    rows = [("Turbines", f"{lay['n_placed']} × {t['rated_kw'] / 1000:g} MW = {lay['capacity_mw']:.1f} MW")]
    for _, tools in parts:
        rows += [(n, str(found[k][1]["result"].get("headline") or "")) for k, n, _ in tools]
    doc.kv(rows, caption="One line for each part")
    if older:
        doc.flag(f"Left out, because made before the present layout: {', '.join(older)}. Run {'them' if len(older) > 1 else 'it'} again to have {'them' if len(older) > 1 else 'it'} here.", label="Check:")
    if earlier:
        doc.flag(earlier_words(earlier), label="Check:")
    if two_answers(found):
        doc.flag(two_answers(found), label="Check:")
    missing = [n for title, tools in PARTS for k, n, _ in tools if k not in found and n not in older and n not in [r["title"] for r in earlier] and k not in ("line_rating", "hybrid_connection", "economics_study")]
    if missing:
        doc.p(f"Not worked out for this layout: {', '.join(missing).lower()}.")
    doc.flag(NOTICE)

    for title, tools in parts:
        doc.h1(title)
        for k, n, most in tools:
            folder, rec = found[k]
            r, said = rec["result"], []
            doc.h2(n)
            doc.p(str(r.get("headline") or ""))
            tiles = [(str(x.get("k") or ""), " · ".join(str(v) for v in (x.get("v"), x.get("s")) if v)) for x in r.get("tiles") or []]
            if tiles:
                doc.kv(tiles, caption=None)
            for im in (r.get("images") or [])[:1]:
                pic = folder / str(im.get("file") or "")
                if pic.suffix.lower() in (".png", ".jpg", ".jpeg"):
                    doc.figure(pic, str(im.get("alt") or n), 14.0)
            held = [tb for tb in r.get("tables") or [] if tb.get("title") != ASSUMED and tb.get("rows")]
            assumed += [[n, *row[:3]] for tb in r.get("tables") or [] if tb.get("title") == ASSUMED for row in tb.get("rows") or []]
            for tb in held[:most]:
                _table(doc, tb, said)
            if held[most:]:
                said.append("Also in the run's folder: " + "; ".join(str(tb.get("title")).lower() for tb in held[most:]) + ".")
            for s in said:
                doc.small(s)
            if r.get("cautions"):
                doc.flag([str(c) for c in r["cautions"][:8]] + ([f"{len(r['cautions']) - 8} more in the run's folder."] if len(r["cautions"]) > 8 else []), label="Check:")
            for x in (r.get("notes") or [])[:4]:
                doc.small(str(x))

    doc.h1(titles[-3])
    if assumed:
        doc.p("Working values for a first look, where nothing better was given. No regulation and no measurement stands behind them.")
        seen = []
        for part, setting, value, kind in assumed:
            row = [str(setting), str(value), str(kind).replace(" (provisional)", ""), part]
            same = next((q for q in seen if q[:3] == row[:3]), None)
            if same is None:
                seen.append(row)
            elif part not in same[3]:
                same[3] += f"; {part}"
        doc.table(["Setting", "Value", "Kind", "Used for"], seen, widths=[5.6, 2.9, 3.4, 4.0], caption=ASSUMED, numeric_from=None)
    else:
        doc.p("The runs list no assumption of their own.")

    doc.h1(titles[-2])
    doc.p("Every figure of this report comes from one of these runs, kept in the project's folder with its inputs, settings and versions.")
    doc.table(["Part", "Run", "Evidence level", "Files it was given"],
              [[n, str(found[k][1].get("at") or ""), str(found[k][1].get("label") or ""), ", ".join(sorted({str(m.get("name")) for q, m in (found[k][1].get("input_files") or {}).items() if q != "project" and isinstance(m, dict) and m.get("name")})) or "–"]
               for _, tools in parts for k, n, _ in tools], widths=[4.6, 3.2, 3.2, 4.9], caption="Runs", numeric_from=None)
    doc.small("Experimental: the calculation works and its assumptions and limits are written down. Nobody outside has reviewed it.")

    doc.h1(titles[-1])
    doc.bullets(["Survey the ground along the roads and at each turbine, and have a geotechnical study decide the foundations.",
                 "Ask the grid operator for the connection point, the voltage and the limits it sets: the line here is a sketch.",
                 "Replace the example cables, conductors and transformers by those of your suppliers.",
                 "Put quotations in place of every cost that is an estimate, and have the taxes, the debt and the tariff checked by those who know them.",
                 "Commission an independent energy yield assessment before any financing decision."])
    doc.flag(NOTICE)
    return doc.save(path)
