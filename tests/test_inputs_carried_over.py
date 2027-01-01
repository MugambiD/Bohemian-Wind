"""What one tool was given need not be typed into the next (found on 30 December 2026: the length of the line, the cost table and the
hourly files were asked for again in several tools, and comparing two layouts needed an extra file for the line)."""
import json
import shutil
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import carried, demo, layouts, toolbox, workflows
from bohemian_wind.economics import costs
from bohemian_wind.project import Project
from bohemian_wind.toolbox import econkit

quiet = lambda *a: None  # noqa: E731


@pytest.fixture(scope="module")
def ridge(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("ridge") / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False, "n_turbines": 5})
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p


@pytest.fixture()
def mine(ridge, tmp_path) -> Project:
    shutil.copytree(ridge.folder, tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


def ran(p, tool: str, at: str, inputs: dict, files: dict | None = None, example: bool = False) -> Path:
    """The record of a run, as the toolbox leaves it in the project."""
    d = p.folder / "tools" / f"{tool}_{at.replace('-', '').replace(':', '').replace(' ', '-')}"
    d.mkdir(parents=True)
    title = next(t["title"] for t in toolbox.listing() if t["key"] == tool)
    (d / "run.json").write_text(json.dumps({"tool": tool, "title": title, "at": at, "folder": str(d), "inputs": inputs, "example": example, "result": {}}), encoding="utf-8")
    for name, text in (files or {}).items():
        (d / name).write_text(text, encoding="utf-8")
    return d


def test_the_line_the_costs_and_the_tariff_go_on_to_the_next_tool(mine, tmp_path):
    p, table = mine, tmp_path / "my costs.csv"
    table.write_text("item,amount\n", encoding="utf-8")
    d = ran(p, "design_chain", "2099-01-02 10:00:00", {"line_km": 21.0, "costs": str(table), "tariff_per_mwh": 61.0, "return_pct": 8.0, "voltages_kv": "132"},
            {"quantities.csv": "item,quantity,unit\nroad,9.1,km\ncable,8.2,km\nline,23.456,km\n"})
    for tool, line in (("grid_connection", "length_km"), ("compare_projects", "line_km")):
        got = workflows.prefill(p, tool)
        assert got[line] == 23.456                                                     # as the design worked it out along its route, to the metre: rounded, the tools gave two costs
    econ = workflows.prefill(p, "cash_flow")
    assert econ["costs"] == str(table) and econ["tariff_per_mwh"] == 61.0 and econ["quantities"] == str(d / "quantities.csv") and econ["return_pct"] == 8.0      # a setting of the project
    assert "civil_bill" not in econ                                                     # that design made none
    (d / "4 Civil quantities").mkdir()
    (d / "4 Civil quantities" / "bill_of_quantities.csv").write_text("part,item,unit,quantity,rate,amount,currency\n", encoding="utf-8")
    assert workflows.prefill(p, "cost_table")["civil_bill"] == str(d / "4 Civil quantities" / "bill_of_quantities.csv")
    said = workflows.carried_over(p, "cash_flow")[1]
    assert said["costs"] == "As in “From the layout to its cost in one go”, 2 Jan, 10:00" and said["quantities"].startswith("Made by “From the layout")
    assert workflows.prefill(p, "grid_connection")["farm_mw"] == pytest.approx(p.result("layout")["capacity_mw"]) and workflows.prefill(p, "collector_network")["rated_mw"] == 4.5
    # a newer run of another tool has the last word, and an example has none
    ran(p, "economics_study", "2099-01-03 10:00:00", {"costs": str(table), "tariff_per_mwh": 70.0})
    ran(p, "cash_flow", "2099-01-04 10:00:00", {"costs": str(table), "tariff_per_mwh": 99.0}, example=True)
    assert workflows.prefill(p, "compare_projects")["tariff_per_mwh"] == 70.0


def test_what_the_project_holds_comes_from_the_project_and_not_from_a_run(mine, tmp_path):
    p, year = mine, tmp_path / "my year.csv"
    year.write_text("time,net_mw\n", encoding="utf-8")
    ran(p, "storage", "2099-01-02 10:00:00", {"generation": str(year), "generation_utc_offset_h": 3.0, "demand": str(year), "demand_utc_offset_h": 2.0, "power_mw": 10.0, "energy_mwh": 40.0})
    own = workflows._from_the_project(p, "generation_vs_demand")                       # noqa: SLF001
    got = workflows.prefill(p, "generation_vs_demand")
    assert own["generation"].endswith("typical_year.csv") and got["generation"] == own["generation"]
    assert "generation_utc_offset_h" not in got and got["demand"] == str(year) and got["demand_utc_offset_h"] == 2.0      # the clock of a file goes with that file only
    hybrid = workflows.prefill(p, "hybrid_connection")
    assert hybrid["wind"] == str(year) and hybrid["wind_utc_offset_h"] == 3.0 and hybrid["power_mw"] == 10.0
    year.unlink()
    assert "wind" not in workflows.prefill(p, "hybrid_connection")                     # a file that is gone is not given


def test_the_folder_of_the_wind_atlas_is_given_once(mine, tmp_path):
    """Several sites side by side and the first check of a site take the same folder; it had to be given to each."""
    p, atlas, own = mine, tmp_path / "atlas", tmp_path / "own"
    atlas.mkdir(), own.mkdir()
    ran(p, "compare_sites", "2099-01-02 10:00:00", {"boundaries": "sites.geojson", "atlas_dir": str(atlas)})
    assert [workflows.prefill(p, t).get("atlas_dir") for t in ("site_check", "wind_climate")] == [str(atlas)] * 2
    assert "atlas_dir" not in workflows.prefill(p, "mast_cross_check")                 # there it adds a method to the test, which is for the user to say
    p.s["map"]["gwa_dir"] = str(own)
    assert workflows.prefill(p, "site_check")["atlas_dir"] == str(own)                  # the project's own comes first


def test_the_comparison_of_the_models_takes_the_atlas_that_a_tool_was_given(mine, tmp_path):
    """It asked for the folder in the settings of the wind map, where the field is there only while the map itself is made from the atlas."""
    from test_resource import atlas_files
    p = mine
    assert carried.atlas_of(p) is None
    m = p.s["site"]
    ran(p, "compare_sites", "2099-01-02 10:00:00", {"boundaries": "sites.geojson", "atlas_dir": str(atlas_files(tmp_path / "atlas", m["lat"], m["lon"]))})
    assert carried.atlas_of(p) == str(tmp_path / "atlas")
    d = toolbox.run("model_lineup", {"project": str(p.folder)}, out=tmp_path / "lineup", log=lambda *a: None)["result"]["data"]
    assert any(r["key"] == "atlas" for r in d["flow"]) and not any("Atlas" in s["model"] for s in d["skipped"])


def test_a_design_of_an_earlier_layout_says_nothing_of_this_one(mine):
    p = mine
    ran(p, "design_chain", "2020-01-02 10:00:00", {"line_km": 21.0}, {"quantities.csv": "item,quantity,unit\nroad,9.1,km\n"})
    assert "quantities" not in workflows.prefill(p, "cost_table") and workflows.prefill(p, "grid_connection")["length_km"] == 21.0


def test_the_place_of_the_connection_stands_for_the_length(mine):
    p = mine
    ran(p, "design_chain", "2099-01-02 10:00:00", {"connection_lat": -5.2, "connection_lon": 35.1}, {"quantities.csv": "item,quantity,unit\nline,38.6,km\n"})
    got = workflows.prefill(p, "design_chain")
    assert got["connection_lat"] == -5.2 and "line_km" not in got and workflows.prefill(p, "compare_projects")["line_km"] == 38.6


def test_a_record_that_cannot_be_read_leaves_the_form_as_it_was(mine):
    p = mine
    ran(p, "design_chain", "2099-01-02 10:00:00", {"line_km": "far", "costs": 7, "voltages_kv": None, "return_pct": 900})
    (p.folder / "tools" / "storage_20990101-000000").mkdir()
    assert "line_km" not in workflows.prefill(p, "design_chain") and "costs" not in workflows.prefill(p, "cash_flow") and "tariff_per_mwh" not in workflows.prefill(p, "cash_flow")


def test_what_is_filled_in_fits_its_field(mine):
    """The number of turbines of the cost tools was filled with the name of the file of their positions."""
    for t in toolbox.listing():
        kinds = {p["key"]: p["kind"] for p in t["params"]}
        for k, v in workflows.prefill(mine, t["key"]).items():
            assert float(v) == float(v) if kinds[k] in ("number", "integer") else Path(str(v)).exists() if kinds[k] in ("file", "folder") else v not in (None, ""), (t["key"], k, v)


def test_every_name_in_the_list_is_an_input_of_that_tool():
    keys = {t["key"]: {q["key"]: q["kind"] for q in t["params"]} for t in toolbox.listing()}
    for fam, names in carried.FAMILIES.items():
        kinds = {("number" if keys[t][k] == "integer" else keys[t][k]) for t, k in names.items()}
        assert len(kinds) == 1, fam
    from bohemian_wind.toolbox import design_chain, quantities
    assert {f for m in carried.MADE.values() for _, f in m.values()} == {"quantities.csv", f"4 {design_chain.STAGES[3][1]}/{quantities.BILL}"}
    assert all(k in keys[t] for t, m in carried.MADE.items() for k in m) and set(carried.CLOCK_OF.values()) <= set(carried.FAMILIES)


def test_two_layouts_are_compared_without_an_extra_file_for_the_line(mine, tmp_path):
    p = mine
    layouts.save(p, "A")
    p.update("layout", {"n_turbines": 4})
    p.run("layout", log=quiet)
    layouts.save(p, "B")
    table = tmp_path / "costs.csv"
    whole = econkit.example_table()
    costs.write_csv(replace(whole, items=[replace(i, amount=60000.0, low=None, high=None, per="turbine") if i.key == "foundations" else i for i in whole.items]), table)      # no concrete is known here
    assert any("line" in str(i.per) for i in econkit.example_table().items)
    r = toolbox.run("compare_projects", {"project": str(p.folder), "costs": str(table), "line_km": 14.0}, out=tmp_path / "run", log=quiet)["result"]
    assert [x["name"] for x in r["data"]["alternatives"]] == ["A", "B"] and all(x["cost_of_energy"] > 0 for x in r["data"]["alternatives"])
    # a line in the file counts, and the run says so
    f = tmp_path / "shared.csv"
    f.write_text("alternative,item,quantity,unit\n,line,20,km\n", encoding="utf-8")
    r2 = toolbox.run("compare_projects", {"project": str(p.folder), "costs": str(table), "line_km": 14.0, "quantities": str(f)}, out=tmp_path / "run2", log=quiet)["result"]
    assert r2["data"]["alternatives"][0]["cost_of_energy"] > r["data"]["alternatives"][0]["cost_of_energy"] and any("that one counts" in n for n in r2["notes"])


@pytest.mark.screen
def test_the_form_says_where_a_value_is_from_and_leaves_empty_what_was_emptied(mine, tmp_path):
    import on_screen
    p = mine
    ran(p, "design_chain", "2099-01-02 10:00:00", {"line_km": 21.0, "tariff_per_mwh": 61.0})
    with on_screen.Program(tmp_path / "user", p.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        on_screen.go(page, "tool:compare_projects")
        page.wait_for_function("() => (document.querySelector('[data-tp=\"line_km\"]') || {}).value === '21'", timeout=30_000)
        said = page.inner_text(".toolform")
        assert "As in “From the layout to its cost in one go”, 2 Jan, 10:00" in said and page.input_value("[data-tp='tariff_per_mwh']") == "61"
        page.fill("[data-tp='line_km']", "")
        page.press("[data-tp='line_km']", "Tab")
        run.ask("settings", {"section": "layout", "values": {"n_turbines": 5}})         # the project moves on, and the form asks again
        on_screen.go(page, "home")
        on_screen.go(page, "tool:compare_projects")
        page.wait_for_timeout(1500)
        assert page.input_value("[data-tp='line_km']") == "" and not page.faults


def test_the_long_term_methods_begin_with_the_references_of_the_project(mine, tmp_path):
    """The project names its second reference in its long-term step, and the methods asked for it again."""
    p, era5, other = mine, tmp_path / "era5.csv", tmp_path / "other.csv"
    daily = p.resolve(p.s["longterm"]["daily_file"])
    assert daily.is_file() and [v for k, v in workflows.prefill(p, "mcp_compare").items() if k.startswith("reference")] == [str(daily)]
    p.s["longterm"]["daily_file"] = ""
    assert not [k for k in workflows.prefill(p, "mcp_compare") if k.startswith("reference")]
    for f in (era5, other):
        f.write_text("time,ws_100m\n", encoding="utf-8")
    ran(p, "mcp_compare", "2099-01-02 10:00:00", {"reference_1": str(other), "reference_2": str(era5), "download": True, "mast_utc_offset_h": 3.0})
    got = workflows.prefill(p, "mcp_compare")                                             # what the tool was given the last time
    assert (got["reference_1"], got["reference_2"], got["download"], got["mast_utc_offset_h"]) == (str(other), str(era5), True, 3.0)
    p.s["longterm"]["second_file"] = str(era5)
    got = workflows.prefill(p, "mcp_compare")                                             # the project's own comes first, and no file twice
    assert got["reference_1"] == str(era5) and "reference_2" not in got


def test_a_name_that_means_something_else_is_left_empty(mine, tmp_path):
    """The project's name is no name for a turbine, a profile or a data set, and its rotor is not the one of a turbine that is brought in."""
    p = mine
    assert workflows.prefill(p, "site_check")["name"] == p.s["name"]                       # there it is the name asked for
    for tool in ("turbine_import", "screening_profiles", "data_rights"):
        assert "name" not in workflows.prefill(p, tool), tool
    # so a turbine comes in as its file says, whatever turbine the project has now
    toolbox.run("turbine_library", {"turbine": "reference:nrel-5-126", "export": "json"}, out=tmp_path / "library", log=quiet)
    f = next(q for q in (tmp_path / "library").glob("*.json") if q.name != "run.json")
    toolbox.run("turbine_import", {**workflows.prefill(p, "turbine_import"), "file": str(f), "library": str(tmp_path / "kept")}, out=tmp_path / "in", log=quiet)
    from bohemian_wind.turbines import library
    kept = library.entries(folder=tmp_path / "kept", reference=False)
    assert [e.turbine.rotor_m for e in kept] == [126.0] and p.s["name"] not in kept[0].turbine.name
