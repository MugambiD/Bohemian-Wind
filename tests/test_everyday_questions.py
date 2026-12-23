"""Ask Bohemian knows the everyday questions, answers them from the completed runs, and says when there is nothing to answer from."""
from datetime import date

import pytest

from bohemian_wind import assistant, demo, everyday
from bohemian_wind.project import Project

ASKED = {
    "What is the mean wind speed?": "wind_speed", "How windy is it?": "wind_speed", "what's the average wind at the mast": "wind_speed",
    "Where does the wind come from?": "wind_direction", "What is the prevailing wind direction?": "wind_direction",
    "How many turbines are there?": "turbines", "Which turbine was used?": "turbines", "What is the capacity factor?": "turbines", "How far apart are the turbines?": "turbines",
    "How long did the mast measure?": "mast", "How tall is the mast?": "mast", "Which month is the windiest?": "seasons",
    "How turbulent is the site?": "air", "What is the shear?": "air", "What is the air density?": "air", "Was the data corrected to the long term?": "long_term",
    "Is this a good site?": "good_site", "How far is the nearest home?": "homes", "How many homes have shadow flicker?": "flicker",
    "How much does it cost?": "cost", "How much land is left for turbines?": "land", "Where is the grid?": "topic", "Are there protected areas nearby?": "topic",
    "Is everything up to date?": "standing", "What have I run?": "standing", "How do I make a report?": "reports", "What does P90 mean?": "meaning", "What is a wake?": "meaning",
    "What is the elevation of the site?": "wind_map", "Where is the best wind?": "wind_map", "What are the risks?": "missing",
    # and those it knew before are still the same kind
    "What is P50?": "energy", "How much energy does the layout give?": "energy", "Why is T07 producing less?": "turbine_low", "What if I remove T07?": "remove",
    "How good is my wind data?": "data_quality", "Which homes are over the noise level?": "noise", "How much do the wakes take?": "wakes", "Where do the losses come from?": "losses",
    "Which tool checks an anemometer?": "which_tool", "Is my mast representative of the site?": "representative", "What am I missing?": "missing",
    "What makes my energy figure uncertain?": "uncertainty", "Which landowner matters most?": "parcels", "Which model did best against my second mast?": "model_best",
}


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("ask") / "Demo Ridge", today=date(2026, 7, 26))
    p.reports_with_runs = False
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=lambda m: None)
    return p


@pytest.mark.parametrize("q", ASKED)
def test_an_everyday_question_is_recognised_and_answered(project, q):
    r = assistant.ask(project, q)
    assert r["intent"] == ASKED[q] and "did not recognise" not in r["answer"] and r["notice"] and r["how"].endswith("no language model was used")
    if ASKED[q] not in ("meaning", "cost", "topic", "parcels", "remove"):
        assert r["figures"] and all(f["run"] for f in r["figures"])


def test_the_figures_are_the_runs_own(project):
    c, lay, env = project.climate(), project.result("layout"), project.result("environment")
    said = lambda q: assistant.ask(project, q)["answer"]  # noqa: E731
    assert f"{c['mean_ws']:.2f} m/s at {c['height_m']:g} m" in said("What is the mean wind speed?")
    assert f"{100 * lay['capacity_factor']:.1f} %" in said("What is the capacity factor?") and f"{lay['n_placed']} turbines" in said("How many turbines are there?")
    assert f"{env['noise']['nearest_home_m']:,.0f} m" in said("How far is the nearest home?")
    top = max(c["sectors"], key=lambda s: s["freq"])
    assert f"({top['centre']:.0f}°)" in said("Where does the wind come from?") and "from the east" in said("Where does the wind come from?")
    assert "gives no verdict" in said("Is this a good site?") and "no prices of its own" in said("What does it cost?")
    assert "Generic turbines" in said("Which turbine was used?")


def test_a_run_out_of_date_is_said(project, tmp_path):
    import shutil
    shutil.copytree(project.folder, tmp_path / "p")
    p = Project.open(tmp_path / "p")
    p.update("layout", {"n_turbines": 4})
    r = assistant.ask(p, "Is everything up to date?")
    assert r["answer"].startswith("Out of date: Layout and energy")
    assert all(f["out_of_date"] for f in assistant.ask(p, "How many turbines are there?")["figures"])


def test_an_empty_project_gets_an_honest_answer_to_every_question(tmp_path):
    p = Project.create(tmp_path / "p", "Hill", 1.0, 36.0, 500)
    for q in ASKED:
        r = assistant.ask(p, q)
        assert r["answer"] and (r["insufficient"] or r["intent"] in ("meaning", "standing", "reports", "good_site", "missing", "which_tool", "topic", "remove")), q
    assert "gives no verdict" in assistant.ask(p, "Is this a good site?")["answer"]


def test_a_word_is_explained_and_unknown_questions_are_still_refused(project):
    for w in everyday.MEANS:
        assert assistant.ask(project, f"What does {w} mean?")["answer"] == everyday.MEANS[w]
    assert assistant.ask(project, "Tell me a joke")["intent"] == "none"
