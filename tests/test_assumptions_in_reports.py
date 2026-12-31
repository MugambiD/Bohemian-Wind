"""Every assumption behind a project's steps, said for what it is, in the reports, the consolidated report, the overview,
the command line and the assistant interface (S14, requirements 1 and 4).

Fixed before the first run: on the demo every listed value is the program's starting value and is called a provisional
engineering assumption; a value changed in the project is called user-defined; a value called a regulatory requirement
needs where it is written, and saying so changes no number, no result and no out-of-date mark; the Word reports end with
the models used and their evidence level and the assumptions of the steps they cover; the summary gives the next
investigation with its rule; the consolidated report lists both tables; no starting value is called a requirement."""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import assumptions, demo, review  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

docx = pytest.importorskip("docx")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("asm") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=lambda m: None)
    return p


def _text(path: Path) -> str:
    d = docx.Document(str(path))
    parts = [x.text for x in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts.append(" | ".join(c.text for c in row.cells))
    return "\n".join(parts)


def test_every_starting_value_is_said_to_be_a_provisional_engineering_assumption(project):
    rows = assumptions.project_rows(project)
    assert len(rows) >= 20 and all(r["kind"] in assumptions.KINDS for r in rows)
    assert all(r["kind"] == assumptions.ENGINEERING and r["provisional"] for r in rows)
    by = {r.get("path"): r for r in rows if r.get("path")}
    assert by["environment.noise_limit_dba"]["shown"] == "45 dB(A)" and by["longterm.min_r2"]["shown"] == "0.8"
    assert by["layout.rules.slope_max_pct"]["shown"] == "15 % (8.5°)"
    assert {r["step"] for r in assumptions.project_rows(project, ("environment",))} == {"environment"}
    assert any(r["step"] == "uncertainty" for r in assumptions.project_rows(project, ("longterm",)))
    used = {m["family"]: m for m in assumptions.models_used(project)}
    assert used["flow"]["label"] == "Experimental" and used["wake"]["label"] == "Calculation-verified"
    assert all(m["review"] == "none on record" for m in used.values())


def test_a_changed_value_is_user_defined_and_a_rule_needs_its_source_and_changes_no_result(project):
    before = {s: project.status(s) for s in ("layout", "environment")}
    res = json.dumps(project.s["results"], sort_keys=True, default=str)
    with pytest.raises(assumptions.AssumptionError, match="say where that is written"):
        assumptions.mark(project, "environment.noise_limit_dba", assumptions.REGULATORY, "")
    with pytest.raises(assumptions.AssumptionError):
        assumptions.mark(project, "environment.no_such", assumptions.REGULATORY, "x")
    row = assumptions.mark(project, "environment.noise_limit_dba", assumptions.REGULATORY, "Invented regulation, clause 4 (test)")
    assert row["kind"] == assumptions.REGULATORY and row["source"] == "Invented regulation, clause 4 (test)" and not row["provisional"]
    again = Project.open(project.folder)                                    # kept in the project file
    assert {r.get("path"): r for r in assumptions.project_rows(again)}["environment.noise_limit_dba"]["kind"] == assumptions.REGULATORY
    assert json.dumps(project.s["results"], sort_keys=True, default=str) == res
    assert {s: project.status(s) for s in ("layout", "environment")} == before          # nothing out of date
    row = assumptions.mark(project, "environment.noise_limit_dba", assumptions.ENGINEERING)
    assert row["kind"] == assumptions.ENGINEERING and row["provisional"]
    project.s["environment"]["sound_power_dba"] = 103.0                       # a value of the user's own
    try:
        r = {x.get("path"): x for x in assumptions.project_rows(project)}["environment.sound_power_dba"]
        assert r["kind"] == assumptions.USER and r["source"] == "set in this project" and r["shown"] == "103 dB(A)"
    finally:
        project.s["environment"]["sound_power_dba"] = 105.0
    c = assumptions.summary(project)
    assert c["provisional"] == c["total"] and "requirement of any country" in assumptions.count_text(c["total"], c["provisional"])


def test_the_reports_end_with_the_models_their_evidence_and_the_assumptions(project):
    rep = project.folder / "reports"
    mic = _text(next(rep.glob("Micrositing_*.docx")))
    assert "Assumptions and evidence" in mic and "Own linear flow model (terrain speed-up) | Experimental" in mic
    assert "Noise level used as a limit at homes | 45 dB(A) | engineering assumption (provisional)" in mic
    assert "Least monthly r²" not in mic                                         # step 2 belongs to the other report
    wra = _text(next(rep.glob("Wind_Resource_Analysis_*.docx")))
    assert "Least monthly r² for a long-term reference to be applied | 0.8" in wra and "Uncertainty of the long-term correction" in wra
    assert "Noise level used as a limit" not in wra
    summ = _text(next(rep.glob("Project_Wind_Summary_*.docx")))
    nxt = review.overview(project)["next"]
    assert nxt["what"] in summ and f"rule {nxt['rule_number']}" in summ and "not an AI suggestion" in summ
    assert "provisional engineering assumptions" in summ and "Models used" in summ


def test_the_consolidated_report_and_the_overview_carry_them(project):
    html = (project.folder / review.report(project)["file"]).read_text(encoding="utf-8")
    assert "<h2>Assumptions used</h2>" in html and "<h2>Models the figures rest on</h2>" in html
    assert "Distance kept from homes" in html and "Experimental" in html
    o = review.overview(project)["assumptions"]
    assert o["total"] == o["provisional"] and o["user"] == 0 and "starting value" in o["text"]


def test_reachable_from_the_command_line_and_the_assistant_interface(project):
    out = []
    assert assumptions.main([str(project.folder)], say=out.append) == 0
    assert "provisional engineering assumptions" in out[0] and any("environment.noise_limit_dba" in x for x in out)
    out = []
    assert assumptions.main([str(project.folder), "--mark", "map.z0_m", "--kind", "measurement-validated"], say=out.append) == 2
    from bohemian_wind import mcp
    got = json.loads(mcp.call("project_assumptions", {"folder": str(project.folder)}))
    assert "provisional" in got["summary"] and len(got["rows"]) == len(assumptions.project_rows(project))


def test_the_lengths_and_mast_position_tools_say_what_their_working_values_are(tmp_path):
    from bohemian_wind import toolbox
    rec = toolbox.run("lengths", {}, out=tmp_path / "l", example=True)
    t = {x["title"]: x for x in rec["result"]["tables"]}["Assumptions used"]
    rows = {r[0]: r for r in t["rows"]}
    assert rows["Steepest ground a road may cross"][1] == "20 % (11.3°)" and rows["Steepest ground a road may cross"][2] == "engineering assumption (provisional)"
    assert rows["Cells the ground is walked on"][1] == "100 m"
    rec = toolbox.run("lengths", {"max_slope_pct": 12}, out=tmp_path / "l2", example=True)
    rows = {r[0]: r for r in {x["title"]: x for x in rec["result"]["tables"]}["Assumptions used"]["rows"]}
    assert rows["Steepest ground a road may cross"][1] == "12 % (6.8°)" and rows["Steepest ground a road may cross"][3] == "set for this run"
    rec = toolbox.run("mast_position", {}, out=tmp_path / "m", example=True)
    rows = {r[0]: r for r in {x["title"]: x for x in rec["result"]["tables"]}["Assumptions used"]["rows"]}
    assert rows["Uncertainty next to the mast"][1] == "2 % of wind speed" and all(r[2].startswith("engineering assumption") for r in rows.values())
