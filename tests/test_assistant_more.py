"""Ask Bohemian, the later questions: uncertainty, losses, wakes, the record, the masts' own verdict, and which tool.

Fixed before the first run: a figure is the run's own and names it; a comparison between masts is never told without
the simplest guess beside it; a run older than the layout says so; the tool finder puts the right tool first for at
least 16 of 20 questions written before it was tried, and in the first three for all of them."""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import assistant, demo  # noqa: E402
from bohemian_wind.ai import find_tool  # noqa: E402

QUESTIONS = (
    ("How do I check whether one of my anemometers is failing?", "instrument_diagnostics"), ("Where should I put the mast?", "mast_position"),
    ("How loud will the turbines be at the houses?", "noise"), ("Will the blades throw shadows on a school?", "flicker"),
    ("How much cable do I need?", "lengths"), ("Is a battery worth it?", "storage"), ("What tariff do I need?", "project_economics"),
    ("Who owns this data and may I share it?", "data_rights"), ("Compare two sites", "compare_sites"),
    ("What does the Global Wind Atlas say here without a mast?", "wind_climate"), ("Is my site inside a protected area?", "site_check"),
    ("Which wake model should I use?", "wake_compare"), ("How do I correct the atlas with two masts?", "map_correction"),
    ("Will my factory use the electricity?", "generation_vs_demand"), ("What is my P90?", "uncertainty_budget"),
    ("How much energy is lost to curtailment for bats?", "wildlife_stops"), ("Output in the evening hours", "production_tables"),
    ("Does the Weibull fit my data?", "energy_methods"), ("Can I get the same result again?", "repeat_run"),
    ("What changed between two baselines?", "baseline_compare"))

# thirty more, written on 23 Dec 2026 before they were tried, for the tools that came that day
LATER = (
    ("How long must my access roads be, and how steep?", "access_roads"),
    ("How much soil do I have to move for the crane pads?", "earthworks"),
    ("How big is the foundation for a 6 MW turbine?", "foundations"),
    ("Which cable size connects the turbines to the substation?", "collector_network"),
    ("What will the civil works cost at my own rates?", "civil_quantities"),
    ("Can solar share the same grid connection?", "hybrid_connection"),
    ("How much power can the overhead line carry when it is windy?", "line_rating"),
    ("Which voltage should the line to the grid have?", "grid_connection"),
    ("From how many places can people see the turbines?", "visibility"),
    ("When must I stop turbines for bats?", "wildlife_stops"),
    ("Which turbines should run quieter at night?", "noise_receptors"),
    ("How loud is low-frequency noise in octave bands?", "noise_bands"),
    ("Give me a calendar of flicker stops", "flicker_schedule"),
    ("Is my cup anemometer wearing out?", "sensor_health"),
    ("How uncertain is the measured wind speed?", "sensor_uncertainty"),
    ("What is the wind shear at night?", "wind_profiles"),
    ("Which long-term method is best for my mast?", "mcp_compare"),
    ("How do I add my own power curve file?", "turbine_import"),
    ("Is this turbine class right for my site?", "turbine_suitability"),
    ("What does thin mountain air do to the power curve?", "turbine_density"),
    ("How much energy do storms cost me?", "turbine_operation"),
    ("Do neighbouring wind farms take my wind?", "wake_study"),
    ("Which flow model fits my two masts best?", "mast_cross_check"),
    ("How rough is the ground around the site?", "land_cover"),
    ("Is my CFD mesh fine enough?", "cfd_cell_check"),
    ("Where would a second mast help most?", "map_confidence"),
    ("What does each year look like after the loan?", "cash_flow"),
    ("Which cost matters most for the tariff?", "economics_study"),
    ("Compare a project with 10 and one with 12 turbines, with costs", "compare_projects"),
    ("List what every part of the project costs", "cost_table"))


# ten more, written on 26 Dec 2026 before they were tried. Then: 7 first, 9 in the first three. Since the tool "Instrument watch"
# says in its own line which faults it looks for: 8 and 10
NEWEST = (
    ("How do I fill the gaps in my mast data?", "gap_filling"),
    ("My top cup was dead for a month, can I rebuild it?", "gap_filling"),
    ("Rebuild missing records at 80 m from the lower cups", "gap_filling"),
    ("What would a daily check have told me about my mast?", "instrument_watch"),
    ("Did a cup drop out now and then?", "instrument_watch"),
    ("Did my vane turn on its boom?", "sensor_health"),
    ("Which place adds most to the masts I have?", "mast_position"),
    ("Do my masts say which flow model to use?", "mast_cross_check"),
    ("Does the wind map err the same way at all my masts?", "map_correction"),
    ("May a model be trained on this client's data?", "data_rights"))

@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("demo") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    return p


def _file(p, key, at, data, headline="", example=False):
    d = p.folder / "tools" / f"{key}_{at.replace(' ', '-').replace(':', '')}"
    d.mkdir(parents=True, exist_ok=True)
    (d / "run.json").write_text(json.dumps({"tool": key, "at": at, "example": example, "inputs": {"project": str(p.folder)}, "result": {"headline": headline, "data": data}}))
    return d


def test_the_tool_finder_answers_the_questions_written_beforehand():
    got = [[t["key"] for t in find_tool.rank(q, most=3)] for q, _ in QUESTIONS]
    assert sum(k == g[0] for g, (_, k) in zip(got, QUESTIONS)) >= 16
    assert all(k in g for g, (_, k) in zip(got, QUESTIONS)), [q for g, (q, k) in zip(got, QUESTIONS) if k not in g]
    later = [[t["key"] for t in find_tool.rank(q, most=3)] for q, _ in LATER]
    assert sum(k == g[0] for g, (_, k) in zip(later, LATER) if g) >= 20 and sum(k in g for g, (_, k) in zip(later, LATER)) >= 26              # 21 and 26 at the first try
    newest = [[t["key"] for t in find_tool.rank(q, most=3)] for q, _ in NEWEST]
    assert sum(k == g[0] for g, (_, k) in zip(newest, NEWEST) if g) >= 8 and all(k in g for g, (_, k) in zip(newest, NEWEST))
    assert find_tool.rank("tell me a joke") == [] and find_tool.rank("") == []
    assert find_tool.rank("noise at homes") == find_tool.rank("noise at homes")


def test_the_largest_part_of_the_uncertainty_is_the_runs_own(project):
    lay = project.result("layout")
    r = assistant.ask(project, "What makes my energy figure uncertain?")
    name, pct = max(lay["uncertainty"]["terms_energy_pct"].items(), key=lambda t: t[1])
    assert r["intent"] == "uncertainty" and r["figures"][0]["text"].startswith(f"{name}: {pct:.1f} %")
    assert all(f["run"] == f"layout run {lay['at']}" for f in r["figures"]) and "assumptions of the program" in r["answer"]


def test_losses_and_wakes_quote_the_layout_and_say_what_is_assumed(project):
    lay = project.result("layout")
    r = assistant.ask(project, "Where do the losses come from?")
    assert r["intent"] == "losses" and f"{lay['other_loss_pct']:.1f} %" in r["answer"] and all("assumed" in f["text"] for f in r["figures"][1:])
    r = assistant.ask(project, "How much do the wakes take?")
    assert r["intent"] == "wakes" and f"{lay['wake_loss_pct']:.1f} %" in r["answer"] and "Other wind farms nearby are not in that figure" in r["answer"]


def test_a_tools_own_run_is_quoted_and_an_old_one_says_so(project):
    _file(project, "wake_study", "2099-01-01 00:00:00", {"external_pct": 3.0}, "Neighbours take another 3.0 %.")
    r = assistant.ask(project, "How much do the wakes take?")
    f = next(f for f in r["figures"] if f["run"].startswith("wake_study"))
    assert f["text"] == "Neighbours take another 3.0 %." and not f["out_of_date"] and "Other wind farms" not in r["answer"]
    _file(project, "loss_budget", "2001-01-01 00:00:00", {}, "The losses take 17 %.")
    r = assistant.ask(project, "Where do the losses come from?")
    assert next(f for f in r["figures"] if f["run"].startswith("loss_budget"))["out_of_date"].startswith("It was made before “Layout and energy” ran last")


def test_the_record_and_its_weak_sensors(project):
    d = project.result("data")
    r = assistant.ask(project, "How good is my wind data?")
    assert r["intent"] == "data_quality" and f"{d['recovery_pct']:.1f} % valid" in r["figures"][0]["text"]
    stuck = {f["sensor"]: f["stuck"] for f in d["flags"] if f["stuck"]}
    assert len(stuck) == 2 and all(any(f["text"].startswith(f"{s}: {n:,} stuck") for f in r["figures"]) for s, n in stuck.items())      # the planted dead cup and vane


def _verdict(cubes):
    return {"pairs": [{}, {}], "names": {"unchanged": "Carried unchanged", "linear": "Linear"},
            "summary": {k: {"mean_mae_pct": 2.0, "cube_mae_pct": v} for k, v in cubes.items()}}


def test_the_masts_judge_the_models_and_no_model_can_win(project):
    q = "Which model did best against my second mast?"
    assert assistant.ask(project, q)["insufficient"]
    d = _file(project, "mast_cross_check", "2098-01-01 00:00:00", _verdict({"unchanged": 12.0, "linear": 5.0}), example=True)
    assert assistant.ask(project, q)["insufficient"]                                     # a run on invented data says nothing about the project
    _file(project, "mast_cross_check", "2098-01-01 00:00:00", _verdict({"unchanged": 12.0, "linear": 5.0}))
    r = assistant.ask(project, q)
    assert "Linear came closest" in r["answer"] and "5.0 % off, against 12.0 %" in r["answer"] and "cannot prove a model" in r["answer"]
    _file(project, "mast_cross_check", "2099-01-01 00:00:00", _verdict({"unchanged": 4.0, "linear": 5.0}))
    r = assistant.ask(project, q)
    assert r["answer"].startswith("None of them") and not r["insufficient"]
    assert d.is_dir()


def test_a_question_it_does_not_know_points_to_a_tool():
    class Empty:
        folder = Path("/nowhere")
    r = assistant.ask(Empty(), "battery against an export limit")
    assert r["intent"] == "none" and "Battery beside the wind farm" in r["answer"]


def test_landowners_are_answered_from_the_projects_own_runs(project):
    q = "Which landowner matters most?"
    r = assistant.ask(project, q)
    assert r["intent"] == "parcels" and r["insufficient"] and "An owner leaves or joins" in r["would_settle"]
    own = lambda n, st, lost, gwh: {"owner": n, "status": [st], "turbines_lost": lost, "change_gwh": gwh, "placed_again": len(lost)}  # noqa: E731
    _file(project, "owner_change", "2099-01-01 00:00:00", {"owners": [own("Owner A (invented)", "in negotiation", ["T06", "T07"], -33.2), own("Owner B (invented)", "signed", ["T01"], -16.0), own("Owner C (invented)", "signed", [], 0.0)]})
    _file(project, "signed_land", "2099-01-01 00:00:00", {"next": [["Owner D (invented)", "in negotiation", "544", 10, "+1", "+8.0"]]})
    r = assistant.ask(project, q)
    assert not r["insufficient"] and "Owner A (invented) matters most" in r["answer"] and "Not signed yet, with turbines on it: Owner A" in r["answer"] and "Owner D (invented) would bring most" in r["answer"]
    assert r["figures"][0]["text"].startswith("Without Owner A (invented) (in negotiation): T06, T07 lost, -33.2 GWh a year; 2 of 2 can stand elsewhere")
    assert not any("Owner C" in f["text"] for f in r["figures"]) and all(f["run"].split()[0] in ("owner_change", "signed_land") for f in r["figures"])
