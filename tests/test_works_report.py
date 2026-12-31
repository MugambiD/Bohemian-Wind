"""The Word report of the works, the grid and the costs: only runs for the present layout, nothing worked out anew."""
import json
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("docx")
from bohemian_wind import demo, reporting, toolbox  # noqa: E402
from bohemian_wind.reports import works  # noqa: E402
from bohemian_wind.toolbox import econkit  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731


def chain_run(p, costs=False, stamp="20260101-000000", **more):
    """The chain, kept in the project as the program's window keeps it."""
    pos = p.result("layout")["positions"]
    v = {"project": str(p.folder), "entrance_lat": pos[0]["lat"] - 0.006, "entrance_lon": pos[0]["lon"] - 0.006, "line_km": 8.0, **more}
    if costs:
        from bohemian_wind.economics import costs as c  # noqa: PLC0415
        c.write_csv(econkit.example_table(), p.folder / "my_costs.csv")
        v.update(costs=str(p.folder / "my_costs.csv"), tariff_per_mwh=70)
    return toolbox.run("design_chain", v, out=p.folder / "tools" / f"design_chain_{stamp}", log=quiet)


def words(path) -> str:
    import re  # noqa: PLC0415
    return re.sub(r"<[^>]+>", " ", zipfile.ZipFile(path).read("word/document.xml").decode("utf-8"))


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.open_or_create(tmp_path_factory.mktemp("works") / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        if not p.result(step):
            p.run(step, log=quiet)
    return p


def test_the_report_waits_for_a_run_and_says_which(project):
    st = reporting.status(project, "works_costs")
    assert not st["can_create"] and "From the layout to its cost in one go" in st["why_not"]
    with pytest.raises(reporting.ReportError, match="one go"):
        reporting.create(project, "works_costs", log=quiet)


def test_every_stage_of_the_chain_stands_in_it_with_the_figures_of_its_run(project):
    rec = chain_run(project, costs=True)
    assert rec["result"]["data"]["cost_of_energy"]
    now, older, _ = works.runs(project)
    assert set(now) == {"access_roads", "earthworks", "foundations", "civil_quantities", "collector_network", "grid_connection", "cost_table", "cash_flow"} and not older
    st = reporting.status(project, "works_costs")
    assert st["can_create"] and st["based_on"].startswith("8 tool runs")
    marks = {f: f.stat().st_mtime_ns for f in (project.folder / "tools").rglob("*") if f.is_file()}
    made = reporting.create(project, "works_costs", log=quiet)
    text = words(project.folder / made["files"][0])
    for _, (_, r) in now.items():
        assert " ".join(r["result"]["headline"].split()) in " ".join(text.split())
    assert "not an accredited or bankable" in text and "The program holds no price list" in text and "Open points" in text
    assert not [w for w in ("feasibility study", "investment", "energy yield assessment of") if w in text.lower().replace("energy yield assessment and", "")]
    assert {f: f.stat().st_mtime_ns for f in marks} == marks                      # nothing was run again


def test_a_run_for_another_project_or_on_invented_data_or_for_other_places_stays_out(project, tmp_path):
    folder = project.folder / "tools" / "design_chain_20260101-000000"
    kept = {}
    for f in folder.glob("*/run.json"):
        kept[f] = f.read_text(encoding="utf-8")
    try:
        roads, soil, base = (next(f for f in kept if json.loads(kept[f])["tool"] == k) for k in ("access_roads", "earthworks", "foundations"))
        for f, change in ((roads, {"rests_on": {"given": {"turbines": "another place"}}}), (soil, {"example": True}), (base, None)):
            r = json.loads(kept[f])
            if change is None:
                r["inputs"]["project"] = str(tmp_path)
            else:
                r.update(change)
            f.write_text(json.dumps(r), encoding="utf-8")
        now, older, _ = works.runs(project)
        rest_on_them = ["Quantities of the civil works", "Capital and yearly costs", "Cash flow"]
        assert older == ["Roads to the turbines", *rest_on_them] and not {"access_roads", "earthworks", "foundations", "cost_table", "cash_flow"} & set(now) and "grid_connection" in now
        text = words(works.works_costs(project, tmp_path / "w.docx"))
        assert f"Left out, because out of date: Roads to the turbines, {', '.join(rest_on_them)}." in text and "Not worked out for this layout" in text
    finally:
        for f, t in kept.items():
            f.write_text(t, encoding="utf-8")


def test_columns_hold_their_longest_word_and_fill_the_page():
    head = ["Turbine", "Leaves from", "Length, m", "Steepest, %", "Climb, m", "Deepest cut, m", "Highest fill, m", "Hairpins"]
    w = works._widths(head, [["T01", "the road to T02", 500, 2.3, 0, 0.0, 0.0, 0]])
    assert sum(w) == pytest.approx(works.TEXT_W_CM) and all(x >= max(len(q) for q in h.split()) * works.CHAR_CM for x, h in zip(w, head))
    assert works._widths(["A", "B"], [["x", "y"]]) == pytest.approx([works.TEXT_W_CM / 2] * 2)


def test_two_costs_of_energy_in_one_report_are_told_with_their_reason(project, tmp_path):
    """Found on 31 December 2026: 55.3 on one page and 58.4 on another. The first run knew of no ageing, the second of 0.4 % a year."""
    now, _, _ = works.runs(project)
    assert "cash_flow" in now and works.two_answers(now) == ""                                    # one of them alone says nothing
    folder, rec = now["cash_flow"]
    cost = rec["result"]["data"]["cost_of_energy"]
    given = {**rec["inputs"], "ageing_pct": 0.4, "build_pct": "40, 60", "rotor_m": 120.0}
    study = {**rec, "tool": "economics_study", "inputs": given, "result": {"headline": "What moves it.", "data": {"cost_of_energy": cost + 3.1}}}
    said = works.two_answers({**now, "economics_study": (folder, study)})
    assert f"{cost:.1f}" in said and f"{cost + 3.1:.1f}" in said and "ageing, a year (0 and 0.4 %)" in said and "construction (100 and 40, 60)" in said
    assert "Rotor" not in said and "Tariff" not in said                                           # the rotor of the other is the project's own, and the tariff is the same
    without = {**study, "input_files": {k: m for k, m in rec["input_files"].items() if k != "civil_bill"}}
    assert "(given to one of them only)" in works.two_answers({**now, "economics_study": (folder, without)})
    assert works.two_answers({**now, "economics_study": (folder, {**study, "result": {"data": {"cost_of_energy": cost + 0.001}}})}) == ""
    # and it stands in the report, before the parts it speaks of: two runs on the project's terms that something else sets apart
    d = project.folder / "tools" / "economics_study_20990101-000000"
    d.mkdir(parents=True)
    try:
        other = {**study, "at": "2099-01-01 00:00:00", "folder": str(d)}
        (d / "run.json").write_text(json.dumps({**other, "inputs": {**rec["inputs"], "energy_gwh": 150.0}}), encoding="utf-8")
        text = " ".join(words(works.works_costs(project, tmp_path / "two.docx")).split())
        assert text.index("This report holds two costs of energy") < text.index("Roads and earthworks", text.index("One line for each part"))
        # one with terms of its own is what somebody tried: it is named and left out, and one cost is left
        (d / "run.json").write_text(json.dumps(other), encoding="utf-8")
        assert "economics_study" not in works.runs(project)[0] and works.runs(project)[1] == [] and [n for n, _ in works.tried(project)] == ["What moves the result"]
        text = " ".join(words(works.works_costs(project, tmp_path / "one.docx")).split())
        assert "This report holds two costs of energy" not in text and "on other terms than the project's: What moves the result. Energy lost to ageing, a year: 0.4 % in this run, 0 % in the project." in text
    finally:
        (d / "run.json").unlink()
        d.rmdir()
