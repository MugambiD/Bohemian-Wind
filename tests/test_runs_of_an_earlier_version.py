"""A run that an earlier version worked out in another way is not taken for one of today: it is named, with the reason, and offered again.

Found on 31 December 2026 in a full test of the repairs: the report on the works of a project made with 0.8.0-dev still said that 216.4 GWh
a year reach the grid, beside a layout of 305.9 GWh. That version had worked out the losses in the cables and the line on a general wind.
"""
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("docx")
from bohemian_wind import demo, reporting, toolbox, workflows  # noqa: E402
from bohemian_wind.reports import works  # noqa: E402
from bohemian_wind import methods  # noqa: E402
from test_works_report import chain_run, words  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
CABLES, LINE = "collector_network", "grid_connection"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.open_or_create(tmp_path_factory.mktemp("earlier") / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        if not p.result(step):
            p.run(step, log=quiet)
    chain_run(p, costs=True)
    return p


def as_0_8_0_left_it(p, losses=None) -> None:
    """The records as that version wrote them: no number of a method, no marks, no project among the inputs of the cables and the line."""
    for f in sorted((p.folder / "tools").glob("design_chain_*/*/run.json")):
        r = json.loads(f.read_text(encoding="utf-8"))
        for k in ("method", "rests_on", "result_mark", "question"):
            r.pop(k, None)
        if r["tool"] in (CABLES, LINE):
            r["inputs"].pop("project", None)
            r["versions"]["bohemian_wind"] = "0.8.0-dev"
            if r["tool"] == LINE:
                r["result"]["tiles"][0]["v"] = "216.4 GWh"
        elif losses and r["tool"] in ("cost_table", "cash_flow"):
            r["inputs"]["energy_gwh"] = losses
        f.write_text(json.dumps(r), encoding="utf-8")


@pytest.fixture
def project(made):
    """The project with its runs as 0.8.0-dev would have left them; put back afterwards."""
    was = {f: f.read_text(encoding="utf-8") for f in (made.folder / "tools").glob("design_chain_*/*/run.json")}
    as_0_8_0_left_it(made)
    yield made
    for f, text in was.items():
        f.write_text(text, encoding="utf-8")


def test_every_run_keeps_the_number_of_its_method(made):
    now, older, earlier = works.runs(made)
    assert {CABLES, LINE} <= set(now) and not older and not earlier
    assert now[CABLES][1]["method"] == methods.number(CABLES) == 3 and all(r["method"] == methods.number(t) for t, (_, r) in now.items()) and now["foundations"][1]["method"] == 1


def test_the_report_names_the_run_says_why_and_leaves_its_figures_out(project, tmp_path):
    now, older, earlier = works.runs(project)
    assert not {CABLES, LINE} & set(now) and not older and "cost_table" in now
    assert [r["tool"] for r in earlier] == [CABLES, LINE] and {r["again"] for r in earlier} == {"design_chain"}
    text = " ".join(words(works.works_costs(project, tmp_path / "w.docx")).split())
    day = f"{date.fromisoformat(earlier[0]['at'][:10]):%d %B %Y}".lstrip("0")
    said = (f"Cables between the turbines and Line to the grid, run on {day} with version 0.8.0-dev, worked out the losses over the year on a general wind "
            "(A 8 m/s, k 2) and not on this project's own output. Run “From the layout to its cost in one go” again, and this report holds them.")
    assert said in text and "216.4" not in text
    assert text.index("Left out, because an earlier version") < text.index("Roads and earthworks", text.index("One line for each part"))
    assert "Not worked out for this layout" not in text                              # they were: the line above says what became of them


def test_a_run_on_the_projects_own_hours_is_the_same_in_both_versions(project):
    f = next(f for f in (project.folder / "tools").glob("design_chain_*/*/run.json") if json.loads(f.read_text(encoding="utf-8"))["tool"] == LINE)
    r = json.loads(f.read_text(encoding="utf-8"))
    f.write_text(json.dumps({**r, "inputs": {**r["inputs"], "generation": "hourly_output_typical_year.csv"}}), encoding="utf-8")
    now, _, earlier = works.runs(project)
    assert LINE in now and [r["tool"] for r in earlier] == [CABLES]


def test_a_cost_that_was_given_the_energy_after_those_losses_goes_with_them(project):
    as_0_8_0_left_it(project, losses=30.0)
    now, _, earlier = works.runs(project)
    assert not {"cost_table", "cash_flow"} & set(now) and [r["title"] for r in earlier][-2:] == ["Capital and yearly costs", "Cash flow"]
    assert "took the energy after the losses that this version worked out" in works.earlier_words(earlier)


def test_an_older_run_that_the_change_does_not_touch_stands_in_and_the_report_says_so(project, made):
    f = next(f for f in (made.folder / "tools").glob("design_chain_*/*/run.json") if json.loads(f.read_text(encoding="utf-8"))["tool"] == LINE)
    r = json.loads(f.read_text(encoding="utf-8"))
    own = made.folder / "tools" / "grid_connection_20260101-000000"
    own.mkdir()
    try:
        (own / "run.json").write_text(json.dumps({**r, "method": 2, "at": made.result("layout")["at"], "folder": str(own)}), encoding="utf-8")
        now, _, earlier = works.runs(project)
        assert now[LINE][0] == own and [r["instead"] for r in earlier] == [False, True]
        assert "For Line to the grid an older run stands in its place." in works.earlier_words(earlier)
    finally:
        (own / "run.json").unlink()
        own.rmdir()


def test_the_reports_page_offers_the_run_again_with_its_inputs(project):
    st = reporting.status(project, "works_costs")
    assert st["can_create"] and st["again"]["tools"] == [{"key": "design_chain", "title": "From the layout to its cost in one go"}] and "0.8.0-dev" in st["again"]["text"]
    again = workflows.again(project, "design_chain")
    assert again["project"] == str(project.folder) and again["line_km"] == 8.0 and again["costs"].endswith("my_costs.csv") and "substation_lat" not in again
    toolbox.coerce(toolbox.get("design_chain"), again)                              # it can run as it is
    with pytest.raises(workflows.WorkflowError, match="has not run in this project"):
        workflows.again(project, "visibility")


@pytest.mark.screen
def test_one_click_on_the_reports_page_runs_it_again(project, tmp_path):
    from on_screen import Program, browser, go, page_of  # noqa: PLC0415
    with browser() as b:
        with Program(tmp_path / "home", project.folder) as prog:
            page = page_of(b, prog.url)
            go(page, "reports")
            page.wait_for_selector("#rep-works_costs [data-act='tool-again']")
            assert "worked out the losses over the year on a general wind" in page.inner_text("#rep-works_costs")
            page.click("#rep-works_costs [data-act='tool-again']")
            page.wait_for_function("() => /finished in/.test(window.__said.join(' '))", timeout=180_000)
            assert "km of cable" in page.inner_text("#results")
            go(page, "reports")
            page.wait_for_function("() => { const r = document.querySelector('#rep-works_costs'); return r && !r.querySelector('[data-act=\"tool-again\"]') && !/Reading where/.test(document.querySelector('#main').innerText); }")
            assert not page.faults
    for f in (project.folder / "tools").glob("design_chain_*"):
        if f.name != "design_chain_20260101-000000":
            shutil.rmtree(f)
