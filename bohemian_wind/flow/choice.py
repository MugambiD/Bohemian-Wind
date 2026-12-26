"""Which flow model do these masts speak for? One frame for every model, in which "evidence insufficient" is an answer.

The unit is a pair of masts, both ways round together: two ways of one pair are not two proofs. The rule takes the
simplest model that no finer one beats by a point in the mean of the speed cubed, so nothing is preferred for being
advanced. And the rule itself is tested: each pair is left out, the model is chosen on the others, and the choice is
judged on the pair left out, beside the program's default. Only a choice that does better there than the default, on
enough pairs, is called one.

[COMPLIANCE] A developer screening test. It validates no model for other sites and awards no label.
"""
from __future__ import annotations

import numpy as np

ORDER = ("unchanged", "linear", "linear_wide", "roughness", "atlas", "windninja", "cfd")      # from the simplest to the most advanced
DEFAULT = "linear"
LEAST_PAIRS, LEAST_MASTS = 6, 4
WORTH = 1.0                 # percentage points of the mean cube's error that a finer model must win, and the choice over the default
SHARE = 2.0 / 3.0           # of the pairs left out at which the choice does at least as well as the default
INSUFFICIENT = "Evidence insufficient"


def units(pairs: list) -> list:
    """One entry for each pair of masts: {model: mean absolute error of the cube over the ways round it was run}, for the models that every pair has."""
    keys = [k for k in ORDER if pairs and all(k in p["models"] for p in pairs)]
    got: dict = {}
    for p in pairs:
        got.setdefault(tuple(sorted((p["from"], p["to"]))), []).append(p)
    return [{"masts": m, "errors": {k: float(np.mean([abs(p["models"][k]["cube_pct"]) for p in q])) for k in keys}} for m, q in sorted(got.items())]


def pick(us: list) -> str:
    """The simplest model that no finer one beats by WORTH over these pairs."""
    best = None
    for k in us[0]["errors"]:
        e = float(np.mean([u["errors"][k] for u in us]))
        if best is None or e < best[1] - WORTH:
            best = (k, e)
    return best[0]


def seen(pairs: list) -> dict:
    """How far the pairs reach: distance, height difference and steep ground."""
    f = {"distance_km": lambda p: p.get("distance_km"), "elevation_difference_m": lambda p: None if p.get("elevation_difference_m") is None else abs(p["elevation_difference_m"]),
         "steep_pct": lambda p: max((v for v in (p.get("steep_from_pct"), p.get("steep_to_pct")) if v is not None), default=None)}
    return {k: max((v for v in map(g, pairs) if v is not None), default=None) for k, g in f.items()}


def judge(pairs: list, default: str = DEFAULT, site: dict | None = None) -> dict:
    """{"answer", "model", "why", …}. site: {"distance_km", "elevation_difference_m", "steep_pct"} of the turbines from the mast, if known."""
    us = units(pairs)
    masts = {m for u in us for m in u["masts"]}
    out = {"pairs": len(us), "masts": len(masts), "default": default, "least_pairs": LEAST_PAIRS, "least_masts": LEAST_MASTS, "reach": seen(pairs), "rows": [], "model": None}

    def stop(why):
        return {**out, "answer": INSUFFICIENT, "why": why + " The program's own model stays."}

    if not us or default not in us[0]["errors"] or len(us[0]["errors"]) < 2:
        return stop("No pair of masts was run with the default and another model.")
    out["picked_on_all"] = pick(us)
    out["errors"] = {k: float(np.mean([u["errors"][k] for u in us])) for k in us[0]["errors"]}
    if len(us) < LEAST_PAIRS or len(masts) < LEAST_MASTS:
        return stop(f"{len(us)} pair{'' if len(us) == 1 else 's'} of masts from {len(masts)} masts. It takes {LEAST_PAIRS} pairs from {LEAST_MASTS} masts before they can choose a model.")
    for i, u in enumerate(us):
        k = pick(us[:i] + us[i + 1:])
        out["rows"].append({"left_out": u["masts"], "chosen": k, "chosen_error": u["errors"][k], "default_error": u["errors"][default]})
    gain = float(np.mean([r["default_error"] - r["chosen_error"] for r in out["rows"]]))
    good = float(np.mean([r["chosen_error"] <= r["default_error"] + 1e-9 for r in out["rows"]]))
    out.update(gain_points=gain, at_least_as_good=good)
    k = out["picked_on_all"]
    if k == default:
        return {**out, "answer": "The default holds", "model": default, "why": f"No simpler model does as well, and no finer one is better by {WORTH:g} point, on {len(us)} pairs."}
    if gain < WORTH or good < SHARE:
        return stop(f"On all pairs together another model looks better, but chosen on the others and judged on the pair left out it gains {gain:.1f} points and holds at {100 * good:.0f} % of the pairs. "
                    f"It takes {WORTH:g} point and two thirds.")
    beyond = [k2 for k2, v in (site or {}).items() if v is not None and out["reach"].get(k2) is not None and v > out["reach"][k2]]
    if beyond:
        return stop("The turbines lie beyond what the pairs of masts have seen (" + ", ".join(b.replace("_", " ").rsplit(" ", 1)[0] for b in beyond) + ").")
    return {**out, "answer": "The masts speak for another model", "model": k, "why": f"Chosen on the other pairs and judged on the one left out, it gains {gain:.1f} points in the mean cube, on {len(us)} pairs."}
