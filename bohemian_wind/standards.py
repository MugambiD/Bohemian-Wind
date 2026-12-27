"""Standards, conditions and promises: three lists and no verdict.

A. Four published numbers of the World Bank Group's wind guideline, set beside the layout: kept, not kept or not known, with the homes
   and the turbines named.
B. What a reviewer asks by the eight IFC Performance Standards: questions in our own words, each answered yes, no or not known with
   the paper that says so. They are examples and not the standard. An answer without a paper stays not known.
C. Conditions and promises: the entries of the restrictions register that are agreed or a condition, with their papers and dates.

Which rules bind a project is for its authorities and its financiers to say. Nothing here says that a requirement is met.

[COMPLIANCE] A list prepared by its user. Not an assessment against any standard, not a legal opinion, and not for financing decisions.
"""
from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

import numpy as np

from . import baselines, confidential, libraries, register, works_held
from .environment import baseline as bl
from .environment import restrictions as R

NOTICE = ("A list prepared by its user. It sets published numbers beside a layout and keeps answers with their papers. It does not say that anything a law, an authority or a financier asks for has been met. "
          "It is no assessment against a standard, and not for financing decisions.")
EXAMPLES = "Examples of what a reviewer asks, in our own words. They are not the standard: read it at its source."
FILE = Path(__file__).with_name("environment") / "reviewer_questions.json"
KEPT, NOT_KEPT, NOT_KNOWN = "kept", "not kept", "not known"
ANSWERS = ("yes", "no", NOT_KNOWN)
NUMBERS = (("setback", "wbg_setback"), ("flicker_year", "wbg_flicker_year"), ("flicker_day", "wbg_flicker_day"), ("noise", "wbg_noise_screen"))
NOISE_REACH_M, NOISE_WIND_MS, NOISE_HEIGHT_M = 2000.0, 10.0, 10.0
DARK = "a place that is not shown here"
SCREENING_LEVEL = "35 dB(A) is a screening level and no limit: it tells whether a detailed noise study is due."


# ---------- what the user has said ----------

def settings(project) -> dict:
    d = (project.s.get("study") or {}).get("standards") or {}
    return {k: dict(d.get(k) or {}) for k in ("noise", "applies", "answers", "texts")} | {"own": [dict(q) for q in d.get("own") or []], "taken_out": list(d.get("taken_out") or [])}


def _put(project, d: dict) -> None:
    d = {k: v for k, v in d.items() if v}
    baselines._put(project, standards=d or None)                              # noqa: SLF001


def _text(v, what: str, most: int = 600) -> str:
    t = re.sub(r"\s+", " ", str(v or "")).strip()
    if len(t) > most:
        raise register.ProjectError(f"{what} is longer than {most} letters.")
    return t


def listed() -> list:
    return json.loads(FILE.read_text(encoding="utf-8"))["standards"]


def about() -> dict:
    return {k: v for k, v in json.loads(FILE.read_text(encoding="utf-8")).items() if k != "standards"}


def set_applies(project, key: str, state: str, paper: str = "") -> None:
    """Whether a standard applies to this project: yes, no or not known, with the paper that says so."""
    if key not in {s["key"] for s in listed()}:
        raise register.ProjectError(f"There is no Performance Standard {key!r}: they go from 1 to 8.")
    d = settings(project)
    _answer(d["applies"], key, state, paper)
    _put(project, d)


def set_answer(project, key: str, state: str, paper: str = "", note: str = "") -> None:
    d = settings(project)
    if key not in {q["key"] for s in _with_yours(d) for q in s["questions"]}:
        raise register.ProjectError(f"There is no question called {key!r}.")
    _answer(d["answers"], key, state, paper, note)
    _put(project, d)


def _answer(into: dict, key: str, state: str, paper: str, note: str = "") -> None:
    state = str(state or NOT_KNOWN).strip().lower()
    if state not in ANSWERS:
        raise register.ProjectError("An answer is yes, no or not known.")
    paper, note = _text(paper, "The paper"), _text(note, "The note")
    if state == NOT_KNOWN and not paper and not note:
        into.pop(key, None)
    else:
        into[key] = {"state": state, "paper": paper, **({"note": note} if note else {}), "at": date.today().isoformat()}


def put_question(project, standard: str, text: str, key: str = "") -> str:
    """A question of the user's own under a standard, or, with the key of one that is there, new words for it. Returns its key."""
    text, d = _text(text, "The question"), settings(project)
    if not text:
        raise register.ProjectError("The question is empty.")
    if key:
        mine = next((q for q in d["own"] if q["key"] == key), None)
        if mine is not None:
            mine["text"] = text
        elif key in {q["key"] for s in listed() for q in s["questions"]}:
            d["texts"][key] = text
        else:
            raise register.ProjectError(f"There is no question called {key!r}.")
    else:
        if standard not in {s["key"] for s in listed()}:
            raise register.ProjectError("Say under which of the eight standards the question stands.")
        n = 1 + max((int(q["key"].rsplit("own", 1)[1]) for q in d["own"] if q["key"].startswith(f"{standard}.own")), default=0)
        key = f"{standard}.own{n}"
        d["own"].append({"key": key, "standard": standard, "text": text})
    _put(project, d)
    return key


def drop_question(project, key: str) -> None:
    d = settings(project)
    if any(q["key"] == key for q in d["own"]):
        d["own"] = [q for q in d["own"] if q["key"] != key]
    elif key in {q["key"] for s in listed() for q in s["questions"]}:
        d["taken_out"] = sorted({*d["taken_out"], key})
    else:
        raise register.ProjectError(f"There is no question called {key!r}.")
    d["answers"].pop(key, None)
    d["texts"].pop(key, None)
    _put(project, d)


def bring_back(project) -> None:
    """The questions of the program that were taken out or reworded, as they were."""
    d = settings(project)
    d["taken_out"], d["texts"] = [], {}
    _put(project, d)


def set_noise(project, wind_ms=None, height_m=None, la90_off_db=None) -> None:
    """What the sound power of the noise screening is stated for, and what is taken off its level for LA90. Empty: not said."""
    def num(v, what, lo, hi):
        if v in (None, ""):
            return None
        try:
            x = float(str(v).replace(",", "."))
        except ValueError:
            raise register.ProjectError(f"{what} is not a number ({v!r}).") from None
        if not lo <= x <= hi:
            raise register.ProjectError(f"{what} is {x:g}: it must be from {lo:g} to {hi:g}.")
        return x
    d = settings(project)
    d["noise"] = {k: v for k, v in (("wind_ms", num(wind_ms, "The wind speed", 1, 30)), ("height_m", num(height_m, "The height", 2, 250)), ("la90_off_db", num(la90_off_db, "What is taken off for LA90", 0, 5))) if v is not None}
    _put(project, d)


# ---------- A: four published numbers ----------

def places(project, outward: bool = False) -> list:
    """Every mapped place where people live, stay or work, at its point nearest to the turbines, with the nearest turbine. outward: a
    confidential place counts and is not named."""
    lay = project.result("layout") or {}
    turbines = lay.get("positions") or []
    if not turbines:
        return []
    from .terrain import from_function  # noqa: PLC0415
    lat0, lon0 = (float(np.mean([t[k] for t in turbines])) for k in ("lat", "lon"))
    grid, outside = from_function(lambda x, y: 0.0 * x, lat0, lon0, 40.0, 1000.0, source="flat"), []
    rows, _ = project.receptors(grid, outside, turbines)
    x, y = grid.to_xy(np.array([t["lat"] for t in turbines]), np.array([t["lon"] for t in turbines]))
    out = []
    for r in rows + outside:
        d = np.hypot(np.atleast_1d(x) - r["x"], np.atleast_1d(y) - r["y"])
        k = int(d.argmin())
        if outward and confidential.is_dark(r):
            out.append({"name": DARK, "m": float(d[k]), "turbine": "a turbine", "all": [""] * len(d), "d": np.sort(d), "dark": True})
            continue
        out.append({"name": bl.told(str(r.get("name") or r.get("id") or "a home"), str(r.get("called") or r.get("category") or ""), str(r.get("where") or "")), "m": float(d[k]), "turbine": str(turbines[k].get("id") or turbines[k].get("name") or f"T{k + 1}"),
                    "all": [str(turbines[j].get("id") or "") for j in np.argsort(d)], "d": np.sort(d)})
    return out


def _row(key: str, v: dict, state: str, why: str, named: list | None = None, **more) -> dict:
    return {"key": key, "name": v["name"], "value": libraries.value_text(v), "kind": v["kind"], "measured": v["measured"], "source": libraries.source_text(v), "link": v["link"], "read_on": v["read_on"], "state": state, "why": why, "named": named or [], **more}


def numbers(project, outward: bool = False) -> list:
    """The four numbers beside the present layout. "kept" is said only of what was worked out for homes that are mapped."""
    vals = {k: libraries.value(i) for k, i in NUMBERS}
    lay = project.result("layout") or {}
    if not lay.get("positions"):
        return [_row(k, v, NOT_KNOWN, "there is no layout yet") for k, v in vals.items()]
    if project.stale_reason("layout"):
        return [_row(k, v, NOT_KNOWN, "the layout is out of date: run Layout and energy again") for k, v in vals.items()]
    try:
        homes = places(project, outward)
    except (bl.BaselineError, register.ProjectError) as e:
        return [_row(k, v, NOT_KNOWN, str(e)) for k, v in vals.items()]
    if not homes:
        return [_row(k, v, NOT_KNOWN, "no home or other place where people stay is mapped. That does not mean that there is none") for k, v in vals.items()]
    out = []
    tip = project._tip_rotor()[0]                                              # noqa: SLF001
    need = 1.5 * tip
    near = sorted((h for h in homes if h["m"] < need - 0.5), key=lambda h: h["m"])
    out.append(_row("setback", vals["setback"], NOT_KEPT if near else KEPT, f"1.5 × {tip:,.0f} m is {need:,.0f} m. " + (f"{len(near):,} of {len(homes):,} mapped places stand nearer" if near else
               f"The nearest of {len(homes):,} mapped places is " + (lambda h: h["name"] if h.get("dark") else f"{h['name']}, {h['m']:,.0f} m from {h['turbine']}")(min(homes, key=lambda h: h["m"]))),
               [{"place": h["name"], "turbines": [] if h.get("dark") else [t for t, m in zip(h["all"], h["d"]) if m < need - 0.5], "says": "" if h.get("dark") else f"{h['m']:,.0f} m"} for h in near]))
    got = works_held.levels(project, outward)
    old = "the noise and flicker screening is older than the layout: run it again" if got and got["stale"] else "noise and shadow flicker have not been worked out for this layout"
    ready = bool(got) and not got["stale"]
    for key, field, unit in (("flicker_year", "h_year", "h"), ("flicker_day", "min_day", "min")):
        rows = [q for q in (got.get("flicker") or []) if q[field] is not None] if ready else []
        if not rows:
            out.append(_row(key, vals[key], NOT_KNOWN, old if not ready else "no home was in reach of the screening" if not got.get("flicker") else "the screening holds no shadow flicker for its homes: run it again"))
            continue
        top, limit = max(rows, key=lambda q: q[field]), float(vals[key]["value"])
        bad = sorted((q for q in rows if q[field] > limit + 1e-9), key=lambda q: -q[field])
        out.append(_row(key, vals[key], NOT_KEPT if bad else KEPT, f"In the worst case the most is {top[field]:,.1f} {unit} at {top['name']}" + (f"; {len(bad):,} of {len(rows):,} places are above it" if bad else f", of {len(rows):,} places"),
                        [{"place": q["name"], "turbines": q["turbines"], "says": f"{q[field]:,.1f} {unit}"} for q in bad]))
    out.append(_noise(project, vals["noise"], got if ready else {}, old))
    return out


def _noise(project, v: dict, got: dict, old: str) -> dict:
    said = settings(project)["noise"]
    rows = [q for q in got.get("noise") or [] if q["db"] is not None and q["m"] is not None]
    if not rows:
        return _row("noise", v, NOT_KNOWN, old + ". " + SCREENING_LEVEL)
    near = sorted((q for q in rows if q["m"] <= NOISE_REACH_M), key=lambda q: -q["db"])
    wrong = []
    if said.get("wind_ms") != NOISE_WIND_MS or said.get("height_m") != NOISE_HEIGHT_M:
        wrong.append("the sound power of the run is stated for " + (f"{said['wind_ms']:g} m/s at {said['height_m']:g} m height" if said.get("wind_ms") and said.get("height_m") else "a wind that nobody has said") + ", and the number is meant for 10 m/s at 10 m height")
    if said.get("la90_off_db") is None:
        wrong.append("the level of the run is LAeq, and the number is meant as LA90")
    off = float(said.get("la90_off_db") or 0.0)
    if not near:
        return _row("noise", v, NOT_KNOWN if wrong else KEPT, "No mapped place stands within 2,000 m of a turbine. " + SCREENING_LEVEL)
    lv = [{"place": q["name"], "turbines": [q["nearest"]] if q["nearest"] else [], "says": f"{q['db'] - off:,.1f} dB(A)" + (f" at {q['m']:,.0f} m" if q["nearest"] else "")} for q in near]
    text = f"The program's level at the {len(near):,} mapped place{'s' if len(near) != 1 else ''} within 2,000 m goes up to {near[0]['db'] - off:,.1f} dB(A), at {near[0]['name']}. "
    if wrong:
        return _row("noise", v, NOT_KNOWN, text + "It is not judged: " + "; ".join(wrong) + ". " + SCREENING_LEVEL, levels=lv, not_judged=wrong)
    bad = [q for q, r in zip(lv, near) if r["db"] - off > float(v["value"])]
    return _row("noise", v, NOT_KEPT if bad else KEPT, text + SCREENING_LEVEL, bad, levels=lv)


# ---------- B: what a reviewer asks ----------

def _with_yours(d: dict) -> list:
    out = []
    for s in listed():
        qs = [{**q, "text": d["texts"].get(q["key"], q["text"]), "yours": False, "reworded": q["key"] in d["texts"]} for q in s["questions"] if q["key"] not in d["taken_out"]]
        qs += [{"key": q["key"], "text": q["text"], "where": "", "yours": True, "reworded": False} for q in d["own"] if q["standard"] == s["key"]]
        out.append({**s, "questions": qs})
    return out


def _said(a: dict | None) -> dict:
    a = a or {}
    state = a.get("state") or NOT_KNOWN
    bare = state != NOT_KNOWN and not a.get("paper")
    return {"state": NOT_KNOWN if bare else state, "said": state, "paper": a.get("paper") or "", "note": a.get("note") or "", "at": a.get("at") or "", "why": f"answered {state}, no paper named yet" if bare else ""}


def questions(project, records: list | None = None) -> list:
    """The eight standards with their questions, what was answered, and how many entries the register holds in their domains."""
    d, rows = settings(project), register.records(project) if records is None else records
    out = []
    for s in _with_yours(d):
        mine = [r for r in rows if r["domain"] in s["domains"] and r["status"] != "superseded"]
        out.append({"key": s["key"], "title": s["title"], "applies": _said(d["applies"].get(s["key"])), "holds": {"domains": [R.DOMAINS[k] for k in s["domains"]], "n": len(mine), "ids": [r["id"] for r in mine]},
                    "questions": [{**{k: q[k] for k in ("key", "text", "where", "yours", "reworded")}, **_said(d["answers"].get(q["key"]))} for q in s["questions"]]})
    return out


# ---------- C: conditions and promises ----------

def conditions(project, records: list | None = None, today: date | None = None) -> list:
    """The entries of the register that are agreed or a condition, with their paper and dates. One past its date stays in the list."""
    soon = baselines.settings(project)["soon_days"] or R.SOON_DAYS
    out = []
    for r in register.records(project) if records is None else records:
        if r["maturity"] not in ("agreed", "condition") or r["status"] == "superseded":
            continue
        t = R.in_time(r, today or date.today(), soon)
        out.append({"id": r["id"], "name": r["name"], "maturity": R.MATURITY[r["maturity"]], "limit": R.LIMITS[r["limit"]][0], "rule": R.rule_text(r), "who": R.who_text(r), "paper": R.paper_text(r), "date": r["date"], "until": r["until"], "time": t["state"],
                    "days": t["days"], "status": R.STATUS[r["status"]], "said": "" if R.how(r)[0] or not r["known"] else R.RECORDED, "confidential": r["confidential"]})
    return out


def page(project, records: list | None = None, outward: bool = False) -> dict:
    """The three lists, for the page, the record and the files. outward: as they may leave the project."""
    rows = register.records(project, project.baseline()) if records is None else records
    b = questions(project, rows)
    qs = [q for s in b for q in s["questions"]]
    count = {k: sum(1 for q in qs if q["state"] == k) for k in ANSWERS}
    return {"notice": NOTICE, "examples": EXAMPLES, "about": about(), "numbers": numbers(project, outward), "noise": settings(project)["noise"], "standards": b, "conditions": conditions(project, rows),
            "taken_out": len(settings(project)["taken_out"]), "count": count, "text": f"{count['yes']} answered yes, {count['no']} no, {count[NOT_KNOWN]} not known"}


def tables(p: dict) -> dict:
    """The three lists as rows for a spreadsheet: {file name: (columns, rows)}."""
    return {
        "four_numbers.csv": (["number", "value", "kind", "for_the_layout", "why", "places_and_turbines", "source"],
                             [[q["name"], q["value"], q["kind"], q["state"], q["why"], "; ".join(f"{n['place']}: {n['says']} ({', '.join(n['turbines'][:6])})" for n in q["named"]), q["source"]] for q in p["numbers"]]),
        "reviewer_questions.csv": (["standard", "title", "applies", "applies_paper", "question", "paragraphs", "answer", "paper", "note", "own_question"],
                                   [[s["key"], s["title"], s["applies"]["state"], s["applies"]["paper"], q["text"], q["where"], q["state"] + (f" ({q['why']})" if q["why"] else ""), q["paper"], q["note"], "yes" if q["yours"] else "no"] for s in p["standards"] for q in s["questions"]]),
        "conditions_and_promises.csv": (["id", "name", "maturity", "what_is_limited", "rule", "set_by", "paper", "date", "valid_until", "by_its_dates", "status"],
                                        [[q["id"], q["name"], q["maturity"], q["limit"], q["rule"], q["who"], q["paper"], q["date"], q["until"], q["time"], q["status"]] for q in p["conditions"]])}
