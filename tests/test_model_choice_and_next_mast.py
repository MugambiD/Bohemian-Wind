"""Which flow model the masts speak for, with "evidence insufficient" as an answer; and what a further mast adds to
those that stand. All invented. Run: python -m pytest tests/test_model_choice_and_next_mast.py -q"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.flow import choice  # noqa: E402

quiet = lambda s: None  # noqa: E731


def pairs(errors: dict, n=8, spread=0.3, seed=1):
    """n pairs of masts in a chain, both ways round, with about these errors in the mean cube."""
    rng = np.random.default_rng(seed)
    return [{"from": f"M{a}", "to": f"M{b}", "distance_km": 5.0, "elevation_difference_m": 40.0, "steep_from_pct": 1.0, "steep_to_pct": 2.0,
             "models": {k: {"cube_pct": s * (e + spread * rng.normal())} for k, e in errors.items()}} for i in range(n) for a, b, s in ((i, i + 1, 1), (i + 1, i, -1))]


def test_a_finer_model_is_chosen_only_when_it_wins_on_pairs_it_was_not_chosen_on():
    r = choice.judge(pairs({"unchanged": 14.0, "linear": 9.0, "windninja": 5.0}))
    assert r["model"] == "windninja" and r["answer"].startswith("The masts speak for") and r["pairs"] == 8 and r["gain_points"] > 3
    near = choice.judge(pairs({"unchanged": 14.0, "linear": 9.0, "windninja": 8.6}))
    assert near["model"] == "linear" and near["answer"] == "The default holds"                      # better by less than a point: the simpler one stays
    simple = choice.judge(pairs({"unchanged": 4.0, "linear": 9.0, "windninja": 3.8}))
    assert simple["model"] == "unchanged"                                                           # the simplest may win too


def test_few_pairs_or_few_masts_are_insufficient_however_good_they_look():
    e = {"unchanged": 14.0, "linear": 9.0, "windninja": 1.0}
    r = choice.judge(pairs(e, n=5))
    assert r["answer"] == choice.INSUFFICIENT and r["model"] is None and "5 pairs of masts from 6 masts" in r["why"] and "own model stays" in r["why"]
    same = pairs(e, n=1) * 8                                                                         # one pair, eight times
    assert choice.judge(same)["pairs"] == 1 and choice.judge(same)["answer"] == choice.INSUFFICIENT
    assert choice.judge([])["answer"] == choice.INSUFFICIENT


def test_luck_at_one_pair_does_not_choose_a_model():
    p = pairs({"unchanged": 14.0, "linear": 6.0, "windninja": 6.0}, spread=0.0)
    for q in p[:2]:
        q["models"]["linear"]["cube_pct"] = 40.0                                                     # the default fails at a single pair
    r = choice.judge(p)
    assert r["picked_on_all"] == "windninja" and r["answer"] == choice.INSUFFICIENT and r["model"] is None


def test_turbines_beyond_what_the_pairs_have_seen_leave_the_default():
    p = pairs({"unchanged": 14.0, "linear": 9.0, "windninja": 5.0})
    assert choice.judge(p, site={"distance_km": 4.0, "steep_pct": 1.0})["model"] == "windninja"
    far = choice.judge(p, site={"distance_km": 12.0, "steep_pct": 30.0})
    assert far["answer"] == choice.INSUFFICIENT and "beyond" in far["why"] and "distance" in far["why"] and "steep" in far["why"]


def test_the_tool_on_two_masts_says_evidence_insufficient(tmp_path):
    r = toolbox.run("mast_cross_check", example=True, out=tmp_path / "a", log=quiet)["result"]
    assert r["data"]["choice"]["answer"] == choice.INSUFFICIENT and r["tables"][1]["rows"][0][0] == "Evidence insufficient"


def points(path, rows):
    path.write_text("name,latitude,longitude\n" + "".join(f"{n},{la},{lo}\n" for n, la, lo in rows), encoding="utf-8")
    return str(path)


def test_the_next_mast_is_ranked_by_what_it_adds(tmp_path):
    t = points(tmp_path / "t.csv", [(f"W{i}", -5.0, 35.0 + 0.003 * i) for i in range(5)] + [(f"E{i}", -5.0, 35.09 + 0.003 * i) for i in range(5)])
    c = points(tmp_path / "c.csv", [("Beside the old one", -5.0, 35.008), ("Between", -5.0, 35.05), ("In the east", -5.0, 35.097)])
    m = points(tmp_path / "m.csv", [("Old mast", -5.0, 35.006)])
    v = {"turbines": t, "candidates": c, "terrain": "flat", "mast_height_m": 100.0, "hub_m": 100.0}
    alone = toolbox.run("mast_position", v, out=tmp_path / "a", log=quiet)["result"]
    assert alone["data"]["best"] == "Between" and "today" not in alone["data"] and "with_masts_pct" not in alone["data"]["candidates"][0]
    r = toolbox.run("mast_position", {**v, "masts": m}, out=tmp_path / "b", log=quiet)["result"]
    rows = {q["name"]: q for q in r["data"]["candidates"]}
    assert r["data"]["best"] == "In the east" and "adds most" in r["headline"] and rows["In the east"]["speaks_for"] == 5
    today = r["data"]["today"]["today_pct"]
    assert all(q["with_masts_pct"] <= today + 1e-9 for q in rows.values()) and rows["Beside the old one"]["with_masts_pct"] > today - 0.2
    assert rows["Between"]["combined_pct"] == next(q for q in alone["data"]["candidates"] if q["name"] == "Between")["combined_pct"]        # by itself as before
    only = points(tmp_path / "o.csv", [("Beside the old one", -5.0, 35.008)])
    r = toolbox.run("mast_position", {**v, "candidates": only, "masts": m}, out=tmp_path / "c", log=quiet)["result"]
    assert any("No candidate adds much" in x for x in r["cautions"])


def test_one_mast_gives_the_figure_it_has_as_a_candidate(tmp_path):
    t = points(tmp_path / "t.csv", [(f"W{i}", -5.0, 35.0 + 0.003 * i) for i in range(5)])
    m = points(tmp_path / "m.csv", [("Old mast", -5.0, 35.006)])
    v = {"turbines": t, "candidates": m, "terrain": "flat", "mast_height_m": 100.0, "hub_m": 120.0}
    r = toolbox.run("mast_position", {**v, "masts": m}, out=tmp_path / "a", log=quiet)["result"]
    assert r["data"]["today"]["today_pct"] == pytest.approx(r["data"]["candidates"][0]["combined_pct"], abs=0.011)
