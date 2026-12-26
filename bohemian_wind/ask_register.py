"""What Ask Bohemian says of the restrictions register: how many entries it holds and in which state, and the land they
take. The counts come from the register, the land from the baseline assessment that counts it; nothing is worked out
here. It reads and never judges: whether a rule is met, or anything is compliant or approved, is not in any answer.
Confidential entries are counted and not named, because an answer can leave the project through an outside assistant.

[COMPLIANCE] Developer screening estimates, quoted from the project's own record. Not for financing decisions.
"""
from __future__ import annotations

import re

from .assistant import INSUFFICIENT, _answer, _fig

MOST = 8                 # entries named in one answer


def _rows(project) -> tuple:
    """(the entries that may be named, how many are confidential, what the register is called)."""
    from . import confidential, register  # noqa: PLC0415
    from .environment.baseline import BaselineError  # noqa: PLC0415
    try:
        rows, book = project.restrictions(), register.register(project)
        shown = confidential.veil(project).rows if confidential.is_veiled(project) else rows
    except BaselineError:
        return [], 0, "restrictions register"
    ids = {r["id"] for r in shown}
    return [r for r in rows if r["id"] in ids], len(rows) - len(ids), f"restrictions register, revision {book['rev']}" if book.get("file") else "restrictions register"


def _n(n: int, one: str = "entry", many: str = "entries") -> str:
    return f"{n} {one if n == 1 else many}"


def counts(project) -> list:
    """The register's states as figures, for an answer that may not judge."""
    rows, hidden, name = _rows(project)
    live = [r for r in rows if r["status"] != "superseded"]
    if not rows and not hidden:
        return []
    from .environment import restrictions as R  # noqa: PLC0415
    figs = [_fig(f"{_n(len(live) + hidden)} in force in the restrictions register: {sum(r['status'] == 'disputed' for r in live)} disputed, {sum(not r['known'] for r in live)} with a value not known", name)]
    by = [(R.MATURITY[k], sum(r["maturity"] == k for r in live)) for k in R.MATURITY]
    return figs + [_fig("How firm they are: " + ", ".join(f"{n} {w}" for w, n in by if n), name)] * bool(live)


def _line(r: dict) -> str:
    from .environment import restrictions as R  # noqa: PLC0415
    who, paper = R.who_text(r), R.paper_text(r)
    return f"{r['id']} {r['name']}: {R.LIMITS[r['limit']][0]}, {R.rule_text(r)}" + (f" ({who})" if who else "") + (f". Paper: {paper}" if paper else ". No paper recorded")


def restrictions(project, q: str, ids=None) -> dict:
    rows, hidden, name = _rows(project)
    if not rows and not hidden:
        return _answer("restrictions", f"{INSUFFICIENT}: the restrictions register holds nothing yet.", insufficient=True,
                       would_settle="Entries on the page Environmental and social screening: what is limited, by whom and on which paper.")
    live = [r for r in rows if r["status"] != "superseded"]
    asked = [(w, take, some) for w, pattern, take, some in (
        ("disputed", r"\bdisput\w*|\bcontested\b", lambda r: r["status"] == "disputed", live), ("with a value not known", r"\bnot known\b|\bunknown\b|\bto ask\b|\bno value\b", lambda r: not r["known"], live),
        ("superseded", r"\bsupersed\w*|\bold\b|\breplaced\b", lambda r: r["status"] == "superseded", rows), ("active", r"\bactive\b|\bin force\b", lambda r: r["status"] == "active", live),
        ("agreed, or a condition of an authority", r"\bagreed\b|\bconditions?\b|\bpromis\w*", lambda r: r["maturity"] in ("agreed", "condition"), live)) if re.search(pattern, q, re.I)]
    figs = counts(project)
    if asked:
        what, take, some = asked[0]
        got = [r for r in some if take(r)]
        text = f"{_n(len(got))} of the register {'is' if len(got) == 1 else 'are'} {what}." if not what.startswith("with") else f"{_n(len(got))} of the register {'has' if len(got) == 1 else 'have'} a value not known: that is a question to ask, never a zero."
    else:
        got = live
        text = f"The register holds {_n(len(live) + hidden)} in force" + (f" and {_n(len(rows) - len(live))} superseded" if len(rows) > len(live) else "") + "."
    figs += [_fig(_line(r), name) for r in got[:MOST]]
    if len(got) > MOST:
        text += f" The first {MOST} are listed; all of them stand on the page Environmental and social screening."
    if hidden:
        text += f" {_n(hidden, 'confidential entry is', 'confidential entries are')} counted and not named here."
    return _answer("restrictions", text + " The register says what others have set and on which paper. It does not say that a requirement is met.", figs)


def restrictions_land(project, q: str, ids=None) -> dict:
    from . import baselines  # noqa: PLC0415
    from .environment import baseline_study as bs  # noqa: PLC0415
    from .environment.baseline import BaselineError  # noqa: PLC0415
    rows, hidden, name = _rows(project)
    if not rows and not hidden:
        return {**restrictions(project, q), "intent": "restrictions_land"}
    try:
        a = baselines.look(project)
    except (BaselineError, ValueError) as e:
        return _answer("restrictions_land", f"{INSUFFICIENT}: the land cannot be counted. {e}", counts(project), insufficient=True,
                       would_settle="A project area and its baseline, on the page Environmental and social screening.")
    may = {r["id"] for r in rows}
    run = f"baseline assessment of {name}"
    got = [r for r in a["restrictions"] if r["id"] in may and r["status"] != "superseded"]
    took = sorted((r for r in got if r["takes_km2"] is not None), key=lambda r: (-r["alone_km2"], -r["takes_km2"]))
    figs = [_fig(f"{bs.ALL}: turbines may not stand on {a['no_turbine_km2']:.2f} km² of {a['area_km2']:.2f} km², every reason together; {a['left_km2']:.2f} km² is left", run)]
    figs += [_fig(f"{r['id']} {r['name']}: {bs.BY.lower()} {r['takes_km2']:.2f} km², {bs.ONLY.lower()} {r['alone_km2']:.2f} km²", run) for r in took[:MOST]]
    without = [r for r in got if r["takes_km2"] is None]
    text = (f"{_n(len(took))} of the register {'keeps' if len(took) == 1 else 'keep'} turbines off land. "
            + (f"Taken out alone, {took[0]['name']} would give back the most: {took[0]['alone_km2']:.2f} km². " if took and took[0]["alone_km2"] > 0 else "") + bs.WHY_THREE)
    if without:
        text += f" {_n(len(without))} {'limits' if len(without) == 1 else 'limit'} something else, or {'has' if len(without) == 1 else 'have'} no value yet, and {'takes' if len(without) == 1 else 'take'} no land here: {', '.join(r['id'] for r in without[:MOST])}."
    if hidden:
        text += f" {_n(hidden, 'confidential entry is', 'confidential entries are')} in the figures and not named here."
    return _answer("restrictions_land", text, figs)


HANDLERS = {"restrictions": restrictions, "restrictions_land": restrictions_land}
