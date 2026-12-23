"""Which tool answers a question: the tools ranked by the words they share with it. No model, no network, no learning.

Every tool describes itself (title, summary, what it gives, its inputs). A question's words are cut to their stems,
a short list of everyday words is turned into the words the tools use ("house" to "home"), and each tool scores the
words it holds: rare words count more than common ones, a word in the title more than one in a help text. The same
question always gives the same list. When no word fits, the list is empty and nothing is suggested.
"""
from __future__ import annotations

import math
import re

WEIGHT = {"title": 4.0, "key": 3.0, "summary": 2.0, "gives": 1.5, "params": 0.7}
STOP = set("a an and are as at be but by can could do does for from get give given had has have how i if in into is it its may me might much many my need no not of on "
           "one or our out over please say should site so some such tell than that the their them then there these they this those to tool use using very want was way we were "
           "what when where whether which who whose why will with within without would you your project wind farm turbine turbines bohemian show find make work".split())
# everyday words and the words the tools use for the same thing
SAME = {"house": "home", "houses": "home", "household": "home", "village": "home", "school": "home", "neighbour": "home", "neighbours": "home", "loud": "noise", "sound": "noise", "decibel": "noise",
        "shadow": "flicker", "shadows": "flicker", "blade": "flicker rotor", "sensor": "instrument anemometer", "sensors": "instrument anemometer", "logger": "mast", "met": "mast", "tower": "mast",
        "electricity": "energy output", "power": "energy output", "produce": "output", "production": "output", "generate": "generation", "consume": "demand", "consumption": "demand", "factory": "demand", "load": "demand",
        "price": "tariff cost", "money": "cost", "expensive": "cost", "profit": "return", "irr": "return tariff", "lcoe": "cost energy", "loan": "debt", "bank": "debt",
        "landowner": "parcel land owner", "landowners": "parcel land owner", "farmer": "parcel land owner", "plot": "parcel", "owns": "rights owner", "share": "rights", "permission": "rights",
        "cables": "cable", "road": "road", "roads": "road", "atlas": "atlas", "p90": "p90 exceedance uncertainty", "p75": "p75 exceedance uncertainty", "sure": "uncertainty", "risk": "uncertainty", "uncertain": "uncertainty",
        "bird": "wildlife", "birds": "wildlife", "bat": "wildlife", "bats": "wildlife", "park": "protected", "reserve": "protected", "again": "repeat again", "reproduce": "repeat again",
        "hourly": "hour", "evening": "hour day", "night": "hour day", "season": "month", "seasonal": "month", "weibull": "weibull fitted distribution", "failing": "drag learned check", "broken": "drag learned check", "accurate": "error test", "see": "seen", "visible": "seen", "view": "seen", "add": "bring",
        "neighbouring": "neighbour other nearby", "drop": "worth brings", "worst": "worth brings dearest", "weakest": "worth brings"}


def stem(w: str) -> str:
    for end in ("ations", "ation", "ingly", "ings", "ing", "ies", "ed", "es", "s"):
        if w.endswith(end) and len(w) - len(end) >= 3:
            return w[: -len(end)] + ("y" if end == "ies" else "")
    return w


def words(text: str, question: bool = False) -> list:
    out = []
    for w in re.findall(r"[a-z][a-z0-9]*", str(text).lower().replace("_", " ")):
        if question and w in SAME:
            out += [stem(x) for x in SAME[w].split()] + [stem(w)]
        elif w not in STOP:
            out.append(stem(w))
    return list(dict.fromkeys(out)) if question else out


def _fields(t) -> dict:
    return {"title": words(t.title), "key": words(t.key), "summary": words(t.summary), "gives": words(t.gives or ""),
            "params": words(" ".join(f"{p.label} {p.help or ''}" for p in t.params))}


def rank(question: str, tools=None, most: int = 3) -> list:
    """[{key, title, summary, workspace, score, words}] of the tools that fit best, best first. Tools far behind the
    first are left out."""
    if tools is None:
        from .. import toolbox  # noqa: PLC0415
        tools = toolbox.tools()
    fields = [(t, _fields(t)) for t in tools]
    ask = words(question, True)
    n = len(fields)
    df = {w: sum(any(w in f for f in fs.values()) for _, fs in fields) for w in ask}
    found = []
    for t, fs in fields:
        s, hit = 0.0, []
        for w in ask:
            if not df[w]:
                continue
            best = max((WEIGHT[k] for k, f in fs.items() if w in f), default=0.0)
            if best:
                s += best * math.log(1.0 + n / df[w])
                hit.append(w)
        if s:
            found.append({"key": t.key, "title": t.title, "summary": t.summary, "workspace": t.workspace, "score": round(s, 2), "words": hit})
    found.sort(key=lambda q: (-q["score"], q["key"]))
    return [q for q in found[:most] if q["score"] >= 0.4 * found[0]["score"]] if found else []
