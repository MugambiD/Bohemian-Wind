"""One definition for each quantity: its name, its unit, what it means, where it starts, where that value is from and what takes its place. Two tools
do not start at two values without a reason in words, the results and the reports say what the definition says, and a tool that is opened in a project
begins with what the project holds.
Run: python -m pytest tests/test_one_definition.py -q"""
import dataclasses
import os
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
os.environ.setdefault("BW_NO_PDF", "1")

import settings_list  # noqa: E402

from bohemian_wind import assumptions, carried, definitions, demo, toolbox, workflows  # noqa: E402
from bohemian_wind.project import Project, defaults  # noqa: E402

quiet = lambda m: None  # noqa: E731
INPUTS = [(t["key"], p) for t in toolbox.listing() for p in t["params"]]


def test_no_setting_starts_at_two_values_without_a_reason():
    assert definitions.unexplained(toolbox.listing()) == []                       # 14 names before
    for tool, p in INPUTS:
        if p["of"] and p["default"] is not None and p["default"] != definitions.start(p["of"]):
            assert p["why"], f"{tool}.{p['key']}"
        assert not p["why"] or p["default"] != definitions.start(p["of"]), f"{tool}.{p['key']} gives a reason for a value that is no other one"


def test_the_measure_finds_what_it_is_for():
    a = lambda tool, **p: {"key": tool, "params": [{"key": "hub_m", "default": 120.0, "of": "", "why": "", **p}]}       # noqa: E731
    assert definitions.unexplained([a("one"), a("two", default=100.0)]) == ["hub_m"]
    assert definitions.unexplained([a("one", of="hub_height"), a("two", of="hub_height", default=100.0)]) == ["hub_m"]
    assert definitions.unexplained([a("one", of="hub_height"), a("two", of="hub_height", default=100.0, why="It is said why.")]) == []
    assert definitions.unexplained([a("one", of="hub_height"), a("two", default=100.0)]) == ["hub_m"]                       # one of them has no definition


def test_every_number_that_starts_with_a_value_has_a_definition_with_a_source():
    seen: dict = {}
    for tool, p in INPUTS:
        if p["kind"] in ("number", "integer") and not p["of"]:
            assert p["default"] is None, f"{tool}.{p['key']} starts at {p['default']}, and nothing says where that is from"
            seen.setdefault(p["key"], []).append(tool)
    assert not {k: v for k, v in seen.items() if len(v) > 1}, "a number that several tools ask for has one definition"
    for q in definitions.QUANTITIES.values():
        assert q.start is None or q.source, q.key
        assert q.low is None or q.start is None or q.kind not in ("number", "integer") or q.low <= q.start <= q.high, q.key
        assert "bankable" not in q.source + q.meaning and "USD" not in q.source


def test_another_start_needs_a_reason_and_a_name_of_two_meanings_says_which():
    with pytest.raises(ValueError, match="give the reason"):
        definitions.setting("hub_m", default=100.0)
    p = definitions.setting("hub_m", default=100.0, why="A small turbine.", low=20)
    assert (p.label, p.unit, p.default, p.low, p.high, p.of) == ("Hub height", "m", 100.0, 20, 300, "hub_height")
    with pytest.raises(ValueError, match="reference_years, project_life"):
        definitions.setting("years")
    assert definitions.setting("years", of="reference_years").default == 20 and definitions.setting("years", of="project_life").default == 25
    with pytest.raises(ValueError, match="no quantity that is defined"):
        definitions.setting("no_such_name")


def test_a_new_project_and_the_calculations_start_at_the_same_values():
    held = defaults()

    def at(path):
        x = held
        for part in path.split("."):
            x = x.get(part) if isinstance(x, dict) else None
        return x
    for name, keys in definitions.NAMES.items():
        if "." in name and at(name) is not None and name != "environment.year":
            want = definitions.IN_A_PROJECT[name][0] if name in definitions.IN_A_PROJECT else definitions.start(keys[0])
            assert at(name) == want, name
    from bohemian_wind.civil import earthworks, foundations, roads  # noqa: PLC0415
    from bohemian_wind.economics import cashflow  # noqa: PLC0415
    from bohemian_wind.energy import cost, uncertainty  # noqa: PLC0415
    from bohemian_wind import correction  # noqa: PLC0415
    from bohemian_wind.flow import compare  # noqa: PLC0415
    from bohemian_wind.turbines import suitability  # noqa: PLC0415
    lim, soil, pad, rules, ground, of = roads.Limits(), earthworks.Soil(), earthworks.Pad(), foundations.Rules(), foundations.Ground(), definitions.start
    pairs = [(lim.grade_pct, "steepest_road"), (lim.radius_m, "least_radius"), (lim.width_m, "running_width"), (lim.cross_pct, "ground_across"), (lim.side_cut, "cut_slope"), (lim.side_fill, "fill_slope"),
             (soil.topsoil_m, "topsoil"), (100 * soil.swell, "swell"), (100 * soil.shrink, "shrinkage"), (soil.side_cut, "cut_slope"), (soil.side_fill, "fill_slope"),
             (pad.length_m, "pad_length"), (pad.width_m, "pad_width"), (pad.platform_m, "platform"), (rules.bearing, "bearing_safety"), (ground.friction_deg, "friction_of_the_soil"), (ground.weight_kn_m3, "weight_of_the_soil"),
             (suitability.EXTREME_SHEAR, "extreme_shear"), (uncertainty.MONTE_CARLO_N, "draws"), (correction.RANGE_KM, "range_of_a_mast"), (compare.AGREE_PCT, "maps_agree"), (compare.LOOK_PCT, "maps_differ")]
    for value, key in pairs:
        assert value == pytest.approx(of(key)), key
    c = cashflow.Case(1.0)
    assert (c.life, c.rate_pct, c.ageing_pct, c.curtailment_pct, c.running_rise_pct) == (of("project_life"), of("return_wanted"), of("ageing"), of("curtailment"), of("rise_of_running_costs"))
    assert (cost.Costs(1.0, 1.0).years, cost.Costs(1.0, 1.0).discount_pct) == (of("project_life"), of("return_wanted"))


def test_the_result_names_a_setting_as_its_form_does():
    rec = toolbox.run("collector_network", example=True, log=quiet)["result"]
    table = next(t for t in rec["tables"] if t["title"] == "Assumptions used")
    form = {p["label"]: p for t, p in INPUTS if t == "collector_network"}
    said = {r[0]: r[1] for r in table["rows"]}
    for label in ("Voltage of the cables", "Extra length", "Share of the cable rating kept", "Soil temperature"):
        assert label in said and label in form, label
    assert said["Voltage of the cables"] == "33 kV" and said["Extra length"] == "5 per cent"
    a = assumptions.setting_row("max_gradient_pct", 14)
    assert a["shown"] == "14 % (8.0°)" and a["kind"] == assumptions.USER and a["shipped_shown"] == "12 % (6.8°)" and "Ballycar" in a["basis"]


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("definitions") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p


def test_a_tool_that_is_opened_in_a_project_begins_with_what_the_project_holds(project):
    s, held = project.s, definitions.known(project)
    assert set(held) <= set(definitions.HELD)
    hub, rotor, kw = s["layout"]["hub_m"], s["layout"]["rotor_m"], project.result("layout")["turbine"]["rated_kw"]
    given = {t["key"]: workflows.prefill(project, t["key"]) for t in toolbox.listing()}
    for tool, p in INPUTS:
        if p["of"] in held and p["key"] not in workflows.NOT_TAKEN.get(tool, {}):
            assert given[tool].get(p["key"]) == held[p["of"]], f"{tool}.{p['key']}"
    assert given["energy_methods"]["rated_kw"] == kw and given["foundations"]["rated_mw"] == kw / 1000 == given["civil_quantities"]["rated_mw"]              # 4,200 kW, and nothing, before
    assert given["baseline_assessment"]["tip_m"] == hub + rotor / 2 and given["wind_climate"]["height_m"] == hub == given["land_cover"]["height_m"]
    assert "rated_kw" not in given["turbine_import"] and "rotor_m" not in given["turbine_import"] and "wind_height_m" not in given["site_check"] and "altitude_m" not in given["noise_bands"]
    p = Project.open(project.folder)
    p.s["environment"].update(noise_limit_dba=41.0, year=2031)                    # what the project is told, its tools are told
    p.s["layout"].update(hub_m=140.0)
    assert workflows.prefill(p, "noise_receptors")["limit_night_dba"] == 41.0 == workflows.prefill(p, "noise")["limit_dba"] and workflows.prefill(p, "flicker")["year"] == 2031
    assert workflows.prefill(p, "baseline_compare")["tip_m"] == 140 + rotor / 2 and workflows.prefill(p, "noise")["hub_m"] == 140.0
    for tool, names in workflows.NOT_TAKEN.items():                                # and every exception has its reason
        assert all(len(why) > 20 for why in names.values()) and set(names) <= {q["key"] for t, q in INPUTS if t == tool}, tool


def test_what_is_carried_from_one_tool_to_another_is_one_quantity():
    of = {(t, p["key"]): p["of"] for t, p in INPUTS}
    for family, names in carried.FAMILIES.items():
        assert len({of[t, k] for t, k in names.items()}) == 1, family


def test_the_page_says_what_the_program_does():
    assert settings_list.PAGE.read_text(encoding="utf-8") == settings_list.page(), "run python tools/settings_list.py"


def test_a_tool_declares_a_setting_and_changes_only_what_is_its_own():
    """A definition is not written again in a tool: what differs there is a value, a range or a text of its own."""
    fields = {f.name for f in dataclasses.fields(toolbox.Param)}
    assert {"of", "why"} <= fields
    for tool, p in INPUTS:
        if p["of"]:
            q = definitions.QUANTITIES[p["of"]]
            assert p["unit"] == q.unit, f"{tool}.{p['key']}"
            assert p["low"] is None or q.low is None or q.low <= p["low"], f"{tool}.{p['key']}"
            assert p["high"] is None or q.high is None or p["high"] <= q.high, f"{tool}.{p['key']}"
