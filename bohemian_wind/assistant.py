"""Ask Bohemian: questions about a project, answered from its run record.

The assistant is a reader of the project, not a calculator. It answers a question by finding which kind of question
it is (an intent), reading the completed runs that answer it, and quoting their figures with the run they come from.
It never works out a new number in prose and never changes one: anything that would change a result is put forward
as a proposal (a new scenario), which the user approves on the screen before anything runs, and the original stays.
"Evidence insufficient" is an answer it gives, with what would settle the question.

It works with no AI model at all: a question is read by its whole words (questions.py, where the kinds stand in one
list), and where two kinds fit it asks which was meant. A local language model can be named
in the settings to recognise questions worded in other ways; it is then asked only which intent a question is and
which turbine or home it names, never for a figure. Only a model on this computer is used (an address on localhost);
nothing about the project leaves the computer.

    bohemian-wind ask FOLDER "Why is T07 producing less?"

[COMPLIANCE] Developer screening estimates, quoted from the project's own completed runs. Not for financing decisions.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request

from . import APP_NOTICE
from .notices import NO_VERDICT, NOT_FOR_BANKS
from .questions import BY_KEY, TURBINE, Reading, read, spelt

INSUFFICIENT = "Evidence insufficient"
NUMBER_DBA = re.compile(r"(\d{2,3}(?:\.\d)?)\s*dB", re.I)

EXAMPLES = ("What is the mean wind speed?", "Where does the wind come from?", "How many turbines are there?", "Is everything up to date?", "Why is T07 producing less?", "What if I remove T07?", "What if I remove every turbine above 40 dB(A) at the nearest home?",
            "What am I missing?", "Is my mast representative of the site?", "Which model did best against my second mast?",
            "How much energy does the layout give?", "Which homes are over the noise level?", "Which landowner matters most?",
            "What makes my energy figure uncertain?", "Where do the losses come from?", "How much do the wakes take?", "How good is my wind data?",
            "Which tool checks an anemometer?")


class AskError(ValueError):
    pass


def _run(project, step: str) -> tuple:
    """(result, its run name, why it is out of date or '')."""
    r = project.result(step)
    if not r:
        return None, "", ""
    return r, f"{step} run {r.get('at')}", project.stale_reason(step) or ""


def _fig(text: str, run: str, stale: str = "") -> dict:
    return {"text": text, "run": run, "out_of_date": stale}


def _answer(intent: str, text: str, figures=(), proposal=None, insufficient: bool = False, would_settle: str = "") -> dict:
    return {"intent": intent, "answer": text, "figures": list(figures), "proposal": proposal, "insufficient": insufficient,
            "would_settle": would_settle, "notice": APP_NOTICE}


# ---------- the intents ----------

def turbine_low(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay:
        return _answer("turbine_low", f"{INSUFFICIENT}: there is no layout yet.", insufficient=True, would_settle="A run of Layout and energy.")
    pos = lay["positions"]
    want = (ids or [m.upper() for m in TURBINE.findall(q)])
    t = next((p for p in pos if p["id"].upper() in want), None) if want else min(pos, key=lambda p: p["p50_mwh"])
    if t is None:
        return _answer("turbine_low", f"This layout has no turbine {', '.join(want)}: it has {', '.join(p['id'] for p in pos)}.")
    n = len(pos)
    mean_p50 = sum(p["p50_mwh"] for p in pos) / n
    mean_ws = sum(p["free_ws"] for p in pos) / n
    mean_wake = sum(p["wake_loss_pct"] for p in pos) / n
    rank = sorted(pos, key=lambda p: p["p50_mwh"]).index(t) + 1
    figs = [_fig(f"{t['id']}: {t['p50_mwh']:,.0f} MWh a year net; the layout's turbines average {mean_p50:,.0f}", run, stale),
            _fig(f"{t['id']}: free wind {t['free_ws']:.2f} m/s at hub height; the layout's average {mean_ws:.2f} m/s", run, stale),
            _fig(f"{t['id']}: wake loss {t['wake_loss_pct']:.1f} %; the layout's average {mean_wake:.1f} %", run, stale)]
    reasons = []
    if t["free_ws"] < mean_ws - 0.05:
        reasons.append(f"it stands where the wind map gives less wind ({t['free_ws']:.2f} against {mean_ws:.2f} m/s)")
    if t["wake_loss_pct"] > mean_wake + 0.2:
        reasons.append(f"it stands more in other turbines' wakes ({t['wake_loss_pct']:.1f} against {mean_wake:.1f} %)")
    lead = (f"{t['id']} is number {rank} of {n} by energy. " + ("It yields less because " + " and ".join(reasons) + "."
            if reasons else "It is close to the layout's average in both wind and wake loss."))
    if stale:
        lead += f" The layout run is out of date ({stale}): these figures are from before the change."
    return _answer("turbine_low", lead + " Both come from the wind map and the wake model of the completed run, not from a measurement at the turbine.", figs)


def remove(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay or project.status("layout") != "done":
        return _answer("remove", f"{INSUFFICIENT}: a scenario is made from an up-to-date layout, and there is none.", insufficient=True,
                       would_settle="A completed run of Layout and energy.")
    pos = {p["id"].upper(): p["id"] for p in lay["positions"]}
    m = NUMBER_DBA.search(q)
    if m and ("nearest home" in q.lower() or "above" in q.lower() or "over" in q.lower()):
        env, erun, estale = _run(project, "environment")
        if not env or estale:
            return _answer("remove", f"{INSUFFICIENT}: the noise screening is {'out of date' if env else 'not run'}, so the homes above "
                           f"{m.group(1)} dB(A) are not known.", insufficient=True, would_settle="A completed run of Noise and shadow flicker.")
        level = float(m.group(1))
        homes = [h for h in env["noise"]["receptors"] if h["level_dba"] > level]
        if not homes:
            return _answer("remove", f"No home is above {level:g} dB(A) in the screening, so no turbine would go.",
                           [_fig(f"Highest level at a home: {env['noise'].get('highest_dba', 0):.1f} dB(A)", erun)])
        near = sorted({h["nearest_turbine"] for h in homes})
        figs = [_fig(f"{len(homes)} homes above {level:g} dB(A); their nearest turbines: {', '.join(near)}", erun)]
        prop = {"action": "keep_and_remove", "remove": near, "new": f"Below {level:g} dB(A)",
                "says": f"A new scenario without {', '.join(near)}, made from the layout in use, which stays as it is. Nothing runs until you approve."}
        return _answer("remove", f"Taking out the turbine nearest to each home above {level:g} dB(A) would remove {', '.join(near)}. "
                       "That is the nearest turbine, not necessarily the loudest at each home: run the scenario to see the new levels.", figs, prop)
    want = [pos[i.upper()] for i in (ids or TURBINE.findall(q)) if i.upper() in pos]
    if not want:
        return _answer("remove", "Name the turbines to take out, for example T07.")
    tot = sum(p["p50_mwh"] for p in lay["positions"] if p["id"] in want)
    figs = [_fig(f"{', '.join(want)} yield{'s' if len(want) == 1 else ''} {tot:,.0f} MWh a year in the completed run", run)]
    prop = {"action": "keep_and_remove", "remove": want, "new": f"Without {' '.join(want)}",
            "says": f"A new scenario without {', '.join(want)}, made from the layout in use, which stays as it is. Nothing runs until you approve."}
    return _answer("remove", f"I can make a scenario without {', '.join(want)}. The farm loses at least what "
                   f"{'it yields' if len(want) == 1 else 'they yield'}, less any wake the others no longer lose; the preview gives a "
                   "preliminary figure at once and the full run the result.", figs, prop)


def missing(project, q: str, ids=None) -> dict:
    from . import review  # noqa: PLC0415
    o = review.overview(project)
    n = o["next"]
    figs = [_fig(g, "decision record lines") for g in o["gaps"]] + [_fig(f"{k} out of date: {w}", f"{k} run") for k, w in o["stale"].items()]
    text = (f"Next: {n['what']}. Why: {n['why']} What would change it: {n['would_change_it']}" if n else "Nothing is open on the decision record.")
    if o["also"]:
        text += " Also open: " + "; ".join(x["what"] for x in o["also"]) + "."
    return _answer("missing", text + " (From the overview's fixed rules, not a guess.)", figs)


def _tool(project, key: str, after: str = "") -> tuple:
    """(the newest run of a tool in this project, its data, its run name, why it is out of date or ''). after: a step
    whose newer run makes the tool's run old."""
    from . import workflows  # noqa: PLC0415
    rec = workflows.latest_tool_run(project, key)
    if not rec:
        return None, {}, "", ""
    at, step = str(rec.get("at") or ""), project.result(after) if after else None
    old = f"{after} ran again on {step['at']}" if step and str(step.get("at") or "") > at else ""
    return rec, (rec.get("result") or {}).get("data") or {}, f"{key} run {at}", old


def _short(name: str) -> str:
    return re.sub(r"\s*\([^)]*\)", "", str(name)).strip()


def model_best(project, q: str, ids=None) -> dict:
    from . import models  # noqa: PLC0415
    rec, d, run, _ = _tool(project, "mast_cross_check")
    if rec and d.get("summary") and d.get("pairs"):
        return _from_masts(d, run)
    used = [models.get("flow", project.flow_model("map"))]
    lay = project.result("layout")
    if lay and lay.get("wake_model") in models.keys("wake"):
        used.append(models.get("wake", lay["wake_model"]))
    figs = [_fig(f"{m.name}: {m.label}", "model catalogue") for m in used]
    return _answer("model_best", f"{INSUFFICIENT}: no measurement withheld from the models is on record for this project (a second mast "
                   "neither model was tied to). Without one, no model can be said to have done best here, and agreement between "
                   "models is not accuracy.", figs, insufficient=True,
                   would_settle="A second mast or LiDAR that the maps are not tied to, then 'Test the flow models on your masts' (Design).")


def _from_masts(d: dict, run: str) -> dict:
    """The models as the masts judged them: closest on the mean of the cube, which is what turns into energy, and
    never without the simplest guess beside it."""
    names = d.get("names") or {}
    rows = sorted(d["summary"].items(), key=lambda kv: kv[1]["cube_mae_pct"])
    call = lambda k: "the wind carried across unchanged" if k == "unchanged" else str(names.get(k) or k)  # noqa: E731
    n = len(d["pairs"])
    figs = [_fig(f"{names.get(k) or k}: off by {v['mean_mae_pct']:.1f} % on the mean wind and {v['cube_mae_pct']:.1f} % on the mean of the cube", run) for k, v in rows]
    best, none = rows[0], d["summary"].get("unchanged")
    if best[0] == "unchanged":
        text = f"None of them: over {n} predictions between your masts, {call('unchanged')} came closest to the energy in the wind, ahead of every model."
    else:
        text = f"Over {n} predictions between your masts, {call(best[0])} came closest to the energy in the wind"
        text += f": {best[1]['cube_mae_pct']:.1f} % off, against {none['cube_mae_pct']:.1f} % with {call('unchanged')}." if none else "."
    if n < 6:
        text += " So few predictions cannot prove a model: another pair of masts could turn the order round."
    return _answer("model_best", text, figs, would_settle="More masts, or a longer time that they share.")


def uncertainty(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay or not lay.get("uncertainty"):
        why = "there is no layout yet" if not lay else "no wind was measured here, so there is a range and no uncertainty budget"
        return _answer("uncertainty", f"{INSUFFICIENT}: {why}.", insufficient=True, would_settle="A mast's record checked, then a run of Layout and energy.")
    u = lay["uncertainty"]
    terms = sorted((u.get("terms_energy_pct") or {}).items(), key=lambda t: -t[1])
    total = sum(v * v for _, v in terms) or 1.0
    figs = [_fig(f"{k}: {v:.1f} % of the energy, {100 * v * v / total:.0f} % of the variance", run, stale) for k, v in terms[:5]]
    if u.get("withheld"):
        text = f"No P75 or P90 is given: {u['why']}"
    else:
        text = f"1 sigma is {u['sigma_pct']['10_year']:.0f} % of the energy over ten years. The largest part: {_short(terms[0][0]).lower()}."
    rec, d, brun, bold = _tool(project, "uncertainty_budget", "layout")
    if rec:
        figs.append(_fig(rec["result"].get("headline") or "Uncertainty budget run", brun, bold))
    return _answer("uncertainty", text + " Most of these terms are assumptions of the program, not findings of the site.", figs,
                   would_settle="The table can be changed and linked in 'Uncertainty and exceedance levels' (Design).")


def losses(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay:
        return _answer("losses", f"{INSUFFICIENT}: there is no layout yet.", insufficient=True, would_settle="A run of Layout and energy.")
    rows = sorted(lay.get("losses") or [], key=lambda r: -float(r["pct"]))
    figs = [_fig(f"Wakes: {lay['wake_loss_pct']:.1f} % (calculated)", run, stale)] + [_fig(f"{r['item']}: {float(r['pct']):g} % (assumed: {r['basis']})", run, stale) for r in rows if float(r["pct"])]
    rec, d, brun, bold = _tool(project, "loss_budget", "layout")
    if rec:
        figs.append(_fig(rec["result"].get("headline") or "Loss table run", brun, bold))
    return _answer("losses", f"Wakes take {lay['wake_loss_pct']:.1f} % and the other losses {lay['other_loss_pct']:.1f} %. The other losses come from the "
                   "table of assumptions, not from this site.", figs, would_settle="'Losses of the wind farm' (Design) works out the ones that follow the hours.")


def wakes(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay:
        return _answer("wakes", f"{INSUFFICIENT}: there is no layout yet.", insufficient=True, would_settle="A run of Layout and energy.")
    worst = sorted((p for p in lay["positions"] if p.get("wake_loss_pct") is not None), key=lambda p: -p["wake_loss_pct"])[:3]
    figs = [_fig(f"Wake loss of the farm: {lay['wake_loss_pct']:.1f} % ({lay.get('wake_model_name') or lay['wake_model']})", run, stale)]
    figs += [_fig(f"{p['id']}: {p['wake_loss_pct']:.1f} %", run, stale) for p in worst]
    rec, d, wrun, wold = _tool(project, "wake_study", "layout")
    if rec:
        figs.append(_fig(rec["result"].get("headline") or "Wake study run", wrun, wold))
    settle = "" if rec and not wold else "'What the wake loss rests on' (Design) adds other wind farms, calm and turbulent air, and blockage."
    return _answer("wakes", f"The turbines' own wakes take {lay['wake_loss_pct']:.1f} %."
                   + ("" if d.get("external_pct") else " Other wind farms nearby are not in that figure."), figs, would_settle=settle)


def data_quality(project, q: str, ids=None) -> dict:
    d, run, stale = _run(project, "data")
    if not d:
        return _answer("data_quality", f"{INSUFFICIENT}: no mast data has been checked.", insufficient=True, would_settle="A run of the mast data step.")
    if not project.measured():
        return _answer("data_quality", f"{INSUFFICIENT}: no wind was measured at this site.", insufficient=True, would_settle="A mast or a LiDAR.")
    figs = [_fig(f"{d['recovery_pct']:.1f} % valid at {d['top_height_m']:g} m, {d['calendar_months']} of 12 calendar months, {d['period'][0][:10]} to {d['period'][1][:10]}", run, stale)]
    for w in (d.get("height_warning"), d.get("shear_warning")):
        if w:
            figs.append(_fig(str(w), run, stale))
    kinds = {"no_signal": "no signal", "stuck": "stuck", "range": "out of range", "spike": "a spike", "inconsistent": "inconsistent", "conflict": "in conflict", "profile": "against the profile", "other_heights": "against the other heights"}
    flags = []
    for f in d.get("flags") or []:
        why = {name: int(f.get(k) or 0) for k, name in kinds.items() if int(f.get(k) or 0)}
        if why:
            flags.append((sum(why.values()), f["sensor"], ", ".join(f"{n:,} {name}" for name, n in sorted(why.items(), key=lambda t: -t[1]))))
    figs += [_fig(f"{s}: {what}", run, stale) for _, s, what in sorted(flags, reverse=True)[:6]]
    enough = d["recovery_pct"] >= 90 and int(d["calendar_months"]) >= 12
    text = ("The record holds all twelve calendar months with " if int(d["calendar_months"]) >= 12 else f"The record holds {d['calendar_months']} of twelve calendar months with ")
    text += f"{d['recovery_pct']:.0f} % valid data at the height in use" + ("." if enough else ": short of the year at 90 % that is usual practice.")
    if flags:
        text += f" Records of {len(flags)} sensor{'s' if len(flags) != 1 else ''} were set aside as faulty: a check of the sensors shows whether more is wrong than was found."
    return _answer("data_quality", text, figs)


def which_tool(project, q: str, ids=None) -> dict:
    from .ai import find_tool  # noqa: PLC0415
    got = find_tool.rank(q)
    if not got:
        return _answer("which_tool", "No tool's description shares a word with that question. The list of tools is under Tools.")
    return _answer("which_tool", "These fit the question best: " + "; ".join(f"{t['title']} ({t['workspace']})" for t in got) + ". (Found by the words they share with it.)",
                   [_fig(f"{t['title']}: {t['summary']}", "list of tools") for t in got])


def representative(project, q: str, ids=None) -> dict:
    mp, mrun, mstale = _run(project, "map")
    lay, lrun, _ = _run(project, "layout")
    figs = []
    if mp:
        figs.append(_fig(f"Wind map: {mp.get('min_ws', 0):.1f} to {mp.get('max_ws', 0):.1f} m/s at {mp.get('height_m', 0):g} m across the area", mrun, mstale))
    if lay:
        far = max(p.get("dist_mast_km") or 0 for p in lay["positions"])
        figs.append(_fig(f"Farthest turbine from the mast: {far:.1f} km", lrun))
    return _answer("representative", f"{INSUFFICIENT}: one mast cannot show how well it stands for ground it does not measure; the "
                   "wind map's spread says how much the model thinks the wind varies, not whether it is right there.", figs,
                   insufficient=True, would_settle="A second measurement on the ground in question, compared with what the map gave there before.")


def energy(project, q: str, ids=None) -> dict:
    lay, run, stale = _run(project, "layout")
    if not lay:
        return _answer("energy", f"{INSUFFICIENT}: there is no layout yet.", insufficient=True, would_settle="A run of Layout and energy.")
    figs = [_fig(f"{lay['n_placed']} turbines, {lay['capacity_mw']:.1f} MW", run, stale)]
    if lay.get("uncertainty"):
        u = lay["uncertainty"]
        figs += [_fig(f"Net energy P50 {lay['p50_gwh']:.1f} GWh a year after {lay['wake_loss_pct']:.1f} % wake loss and {lay['other_loss_pct']:.1f} % other losses", run, stale),
                 _fig(f"No P75 and no P90: {u['instead']}. {u['why']}" if u.get("withheld")
                      else f"P90 over 10 years {u['p90_10_year']:.1f} GWh a year", run, stale)]
    else:
        g = lay["range"]
        figs.append(_fig(f"About {lay['p50_gwh']:.0f} GWh a year, range {g['low_gwh']:.0f} to {g['high_gwh']:.0f} (no wind measured)", run, stale))
    return _answer("energy", "From the completed layout run" + (f", which is out of date ({stale})" if stale else "") + ".", figs)


def noise(project, q: str, ids=None) -> dict:
    from .environment.baseline import home_told  # noqa: PLC0415
    env, run, stale = _run(project, "environment")
    if not env:
        return _answer("noise", f"{INSUFFICIENT}: the noise screening has not been run.", insufficient=True, would_settle="A run of Noise and shadow flicker.")
    nz = env["noise"]
    over = [h for h in nz["receptors"] if h.get("over_limit")]
    figs = [_fig(f"{nz['over_limit']:,} of {nz['n_receptors']:,} homes over {nz['limit_dba']:g} dB(A)", run, stale)]
    figs += [_fig(f"{home_told(h)}: {h['level_dba']:.1f} dB(A), nearest turbine {h['nearest_turbine']} at {h['distance_m']:.0f} m", run, stale) for h in over[:12]]
    return _answer("noise", ("No mapped home is over the level used." if not over else f"{len(over)} mapped homes are over the level used.")
                   + " Only mapped homes are screened: none mapped is not none there.", figs)


def parcels(project, q: str, ids=None) -> dict:
    """Which land matters most: from the project's own runs of the landowner tools, never a rank of its own."""
    rec, d, run, old = _tool(project, "owner_change", "layout")
    rec2, d2, run2, old2 = _tool(project, "signed_land", "layout")
    figs, said = [], []
    owners = [o for o in d.get("owners") or [] if o.get("turbines_lost")]
    if owners:
        for o in owners[:6]:
            back = o.get("placed_again")
            figs.append(_fig(f"Without {o['owner']} ({', '.join(o.get('status') or []) or 'status not given'}): {', '.join(o['turbines_lost'])} lost, {o['change_gwh']:+.1f} GWh a year"
                             + (f"; {back} of {len(o['turbines_lost'])} can stand elsewhere" if isinstance(back, int) else ""), run, old))
        open_ = [o for o in owners if "signed" not in (o.get("status") or [])]
        said.append(f"{owners[0]['owner']} matters most to today's layout: {len(owners[0]['turbines_lost'])} turbines stand or fall with that land."
                    + (f" Not signed yet, with turbines on it: {', '.join(o['owner'] for o in open_[:4])}." if open_ else " Every owner with a turbine has signed."))
    if d2.get("next"):
        for r in d2["next"][:4]:
            figs.append(_fig(f"If {r[0]} ({r[1]}) signed next: {r[4]} turbines and {r[5]} GWh a year on signed land", run2, old2))
        said.append(f"On signed land alone, the signature of {d2['next'][0][0]} would bring most.")
    if said:
        return _answer("parcels", " ".join(said) + " This is about energy and turbines only: rent, access and people are yours to weigh.", figs)
    return _answer("parcels", f"{INSUFFICIENT}: this project holds no run that sets its turbines beside the landowners, so there is nothing to rank "
                   "them by.", insufficient=True,
                   would_settle="A parcel file with owners and their agreements, then 'An owner leaves or joins' or 'Layouts on signed land' (Explore), which show "
                                "the turbines on each owner's land and what the project is without it.")


HANDLERS = {"turbine_low": turbine_low, "remove": remove, "missing": missing, "model_best": model_best,
            "representative": representative, "energy": energy, "noise": noise, "parcels": parcels, "uncertainty": uncertainty,
            "losses": losses, "wakes": wakes, "data_quality": data_quality, "which_tool": which_tool}


# [COMPLIANCE] A question about banks, loans, lenders, investors or bankability, in any words, is answered with "No" first.
_BANKS = re.compile(r"""\b(?:bank(?!s?\s+of\s+the\s+river)\w*|(?:un|non-?)bank\w*|loan\w*|lend\w*|lent|borrow\w*|mortgage\w*|collateral|debt\w*|dscr|creditor\w*|
    credit[- ]?worth\w*|credit\s+(?:committee|approval|facility|line|agreement)|financ\w*|refinanc\w*|fund(?:s|ed|er|ers|ing|raising)?|
    invest(?:s|ed|or|ors|ing|able|ment|ments)?|equity|shareholders?|venture\s+capital|raise\s+(?:money|capital)|dfis?|term\s+sheet|due\s+diligence|
    accredit\w*|benki|mkopo|mikopo|wa?wekezaji|mwekezaji|banque\w*|bancable\w*|banc[oa]\w*|banc[aá]vel|bankf[aä]hig\w*|kredit\w*|darlehen\w*)\b""", re.I | re.X)
_OTHER_BANKS = re.compile(r"\b(?:river|capacitor|battery|batteries|data|condenser|transformer)\s+banks?\b", re.I)
_CERTIFIED = re.compile(r"\bcertif(?:ied|ication|y)\b", re.I)
_A_THING_CERTIFIED = re.compile(r"\b(?:anemometers?|cups?|sensors?|vanes?|calibrat\w*|instruments?|turbines?|blades?|towers?|loggers?)\b", re.I)


# [COMPLIANCE] A question that asks for a verdict on compliance or approval gets none, whoever asks and however it is worded.
_VERDICT = re.compile(r"""\b(?:non-?)?complian(?:t|ce)\b|\bcompl(?:y|ies|ied|ying)\b|\bapprov(?:ed|al|als|able|es?)\b|\blawful\w*\b|\b(?:il)?legal(?:ly)?\b|\bcleared\b(?!\s+(?:land|ground|forest|bush|of))|
    \b(?:is|are|was|were|will|would|can|has|have|does|do|did|may)\b.*\b(?:allowed|permitted|authori[sz]ed|licen[cs]ed|permissible)\b|\bpermits?\b.*\b(?:granted|given|issued|refused|in\s+order|valid|ok(?:ay)?|fine)\b|
    \b(?:pass(?:ed|es)?|fail(?:ed|s)?)\b.*\b(?:esia|eia|impact\s+assessment|audit|inspection|permit\w*|authority|regulator|standards?)\b|\b(?:esia|eia|impact\s+assessment|audit|inspection)\b.*\b(?:pass(?:ed|es)?|fail(?:ed|s)?|accept\w*|ok(?:ay)?|fine)\b|
    \b(?:meets?|satisf\w+|fulfil\w*|within|in\s+line\s+with|against)\b.*\b(?:ifc|performance\s+standards?|ps\s?\d|the\s+law|regulations?|legal|world\s+bank)\b|\b(?:by|to|with|respects?|break(?:s|ing)?|against|obeys?|follows?)\s+(?:the\s+|all\s+)?(?:laws?|regulations?|national\s+rules?)\b|
    \b(?:laws?|regulations?|authorit(?:y|ies)|ministry|agency|county|council)\b.*\b(?:permits?|allows?|accepts?|says?\s+yes|signed\s+off)\b|\b(?:have|has|got|get|already|hold)\b.*\b(?:environmental|building|construction|operating|generation)\s+(?:licen[cs]e|permit)\b|
    \bgreen\s+light\b|\bsigned?\s+off\s+by\b|\bin\s+breach\b|\bviolat\w+\b""", re.I | re.X)
_A_TOOL_ASKED = re.compile(r"\b(?:which|what)\s+tool\b|\bis\s+there\s+a\s+tool\b", re.I)


def asks_for_a_verdict(q: str) -> bool:
    """Does the question ask whether something is compliant, approved, permitted or lawful?"""
    return bool(_VERDICT.search(spelt(str(q))))


def no_verdict(project, q: str) -> dict:
    """No verdict, and what the register holds, by state and never by judgement."""
    from . import ask_register  # noqa: PLC0415
    figs = ask_register.counts(project)
    return _answer("no_verdict", NO_VERDICT, figs, would_settle="The written word of the authority or the body concerned. Record it, with its paper, in the restrictions register.")


def about_banks(q: str) -> bool:
    """Does the question touch banks, loans, lenders, investors or bankability, or ask whether this is certified?"""
    text = _OTHER_BANKS.sub(" ", str(q))
    return bool(_BANKS.search(text) or (_CERTIFIED.search(text) and not _A_THING_CERTIFIED.search(text)))


def not_for_banks(project, q: str) -> dict:
    """The plain "No", and after it only the tool that was asked for: no figure of the project stands beside it."""
    text = NOT_FOR_BANKS
    if _A_TOOL_ASKED.search(q):
        text += " " + which_tool(project, q)["answer"]
    return _answer("not_for_banks", text, would_settle="An energy yield assessment by an independent, accredited body, on the site's own measurements.")


def intent_of(q: str) -> str | None:
    """The kind of question that is plainly meant, or None: not recognised, or two that fit equally (questions.read)."""
    return read(str(q)).kind


def read_only(q: str, before: dict | None = None) -> tuple:
    """How a question is read, without a project: (kind, "none", "not_for_banks" or "no_verdict", the two to ask back, turbines)."""
    if about_banks(q):
        return "not_for_banks", (), ()
    if asks_for_a_verdict(q):
        return "no_verdict", (), ()
    r = read(q, before)
    return r.kind or "none", r.either, r.turbines


def handlers() -> dict:
    from . import ask_register, everyday  # noqa: PLC0415
    return {**everyday.HANDLERS, **HANDLERS, **ask_register.HANDLERS}


def _local_model(question: str, url: str, model: str) -> tuple:
    """Ask a model on this computer (an OpenAI-style address on localhost) which intent the question is and which
    turbines it names. Returns (intent or None, [turbine ids]). Nothing but the question and the intent names is sent."""
    host = urllib.parse.urlsplit(url).hostname or ""
    if host not in ("localhost", "127.0.0.1", "::1"):
        raise AskError("Only a model on this computer is used (an address on localhost): nothing about the project leaves it.")
    prompt = ("Classify the question into exactly one of these intents: " + ", ".join(handlers()) +
              ". Reply with JSON only: {\"intent\": \"...\", \"turbines\": [\"T07\"]}. Question: " + question)
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0}).encode()
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:          # noqa: S310 (localhost only, checked above)
        text = json.loads(r.read())["choices"][0]["message"]["content"]
    m = re.search(r"\{.*\}", text, re.S)
    got = json.loads(m.group(0)) if m else {}
    k = got.get("intent")
    return (k if k in handlers() else None), [str(t).upper() for t in got.get("turbines") or [] if TURBINE.fullmatch(str(t))]


BY_WORDS = "Question recognised by its words; no language model was used"


def ask(project, question: str, model: dict | None = None, before: dict | None = None, kind: str | None = None) -> dict:
    """The answer to one question about the project: {"intent", "answer", "figures": [{"text", "run"}], "proposal",
    "insufficient", "would_settle", "how", "turbines", "choices"}. model: {"url", "name"} of a local model, optional.
    before: {"kind", "turbines"} of the question before, which the panel remembers while it is open. kind: the one of two
    that the user chose. choices: the two kinds when the question fits both, for the user to choose from."""
    q = str(question or "").strip()
    if not q:
        raise AskError("Ask a question about this project.")
    if about_banks(q):
        return {**not_for_banks(project, q), "how": BY_WORDS, "question": q, "turbines": [], "choices": []}
    if asks_for_a_verdict(q):
        return {**no_verdict(project, q), "how": BY_WORDS, "question": q, "turbines": [], "choices": []}
    got, how, ids = read(q, before), BY_WORDS, None
    if kind:
        if kind not in handlers():
            raise AskError("That kind of question is not known.")
        got, how = Reading(kind, (), got.turbines, got.follows), "You chose which was meant; no language model was used"
    elif got.follows and got.kind:
        how = f"Read with the question before: {BY_KEY[got.kind].name}" + (f", {', '.join(got.turbines)}" if got.turbines else "") + "; no language model was used"
    key = got.kind
    if key is None and not got.either and model and model.get("url"):
        key, ids = _local_model(q, model["url"], model.get("name") or "")
        how = f"Question recognised by the local model {model.get('name') or ''}: it chose the kind of question only; every figure is the program's"
    if key is None and got.either:
        a, b = (BY_KEY[k] for k in got.either)
        out = _answer("which_kind", f"Did you mean {a.name}, or {b.name}?")
        out["choices"] = [{"kind": k.key, "name": k.name, "says": k.says} for k in (a, b)]
        how = "The question fits two kinds, so nothing was answered yet; no language model was used"
    elif key is None:
        from .ai import find_tool  # noqa: PLC0415
        tools = find_tool.rank(q)
        out = _answer("none", "I answer from this project's completed runs, and did not recognise that question. "
                      + ("A tool may answer it: " + "; ".join(f"{t['title']} ({t['workspace']})" for t in tools) + ". " if tools else "")
                      + "Or try: " + "; ".join(EXAMPLES) + ".", [_fig(f"{t['title']}: {t['summary']}", "list of tools") for t in tools])
    else:
        out = handlers()[key](project, q, ids or list(got.turbines) or None)
    return {"choices": [], **out, "how": how, "question": q, "turbines": list(ids or got.turbines)}


def main(argv, say=print) -> int:
    from .project import Project, ProjectError  # noqa: PLC0415
    if argv and argv[0] == "--score":
        from . import questions  # noqa: PLC0415
        return questions.main(argv[1:], say)
    if len(argv) < 2:
        say('Usage: bohemian-wind ask FOLDER "question"\n       bohemian-wind ask --score QUESTIONS.csv [--sheet SCORES.csv]')
        return 2
    try:
        r = ask(Project.open(argv[0]), " ".join(argv[1:]))
    except (AskError, ProjectError) as e:
        say(f"ERROR: {e}")
        return 2
    say(r["answer"])
    for c in r["choices"]:
        say(f"  {c['name']}: {c['says']}")
    for f in r["figures"]:
        say(f"  {f['text']}  [{f['run']}{'; OUT OF DATE: ' + f['out_of_date'] if f['out_of_date'] else ''}]")
    if r["would_settle"]:
        say(f"What would settle it: {r['would_settle']}")
    if r["proposal"]:
        say(f"Proposal (not run): {r['proposal']['says']} To make it: bohemian-wind layout new FOLDER BASE NAME "
            + " ".join(f"--remove {t}" for t in r["proposal"]["remove"]))
    say(APP_NOTICE)
    return 0
