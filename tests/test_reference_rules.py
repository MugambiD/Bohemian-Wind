"""Which long-term reference corrects the mast, and when none does. Invented data only."""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import climate as _climate, demo, longterm  # noqa: E402
from bohemian_wind.energy import budget  # noqa: E402
from bohemian_wind.project import ProjectError  # noqa: E402

TODAY = date(2026, 3, 2)


def _res(r, months=12, factor=1.05, measured=6.0):
    return {"r": r, "factor": factor, "measured": measured, "long_term": measured * factor, "calendar_months": months,
            "indicative": months < 12, "cautions": []}


def test_a_loose_reference_corrects_nothing_and_says_what_it_would_have_given():
    tight = longterm.weak_reference(_res(0.95))
    assert tight["applied"] and tight["factor"] == 1.05 and not tight["cautions"]
    loose = longterm.weak_reference(_res(0.66))                          # r squared 0.44, as NASA POWER at one public mast
    assert loose["applied"] is False and loose["factor"] == 1.0 and loose["long_term"] == 6.0
    assert loose["reference_factor"] == 1.05 and loose["reference_long_term"] == pytest.approx(6.3)
    assert loose["r2"] == pytest.approx(0.4356) and "not applied" in loose["cautions"][0] and "ERA5" in loose["cautions"][0]
    assert longterm.weak_reference(_res(0.66), min_r2=0.4)["applied"]    # the floor is the project's to set
    part = longterm.weak_reference(_res(0.66, months=8))                 # a part year still needs the factor for its gaps
    assert part["applied"] and part["factor"] == 1.05 and "rough guide" in part["cautions"][0]


def test_a_reference_that_moves_against_the_mast_is_never_applied():
    for r, months in ((-0.19, 8), (-0.95, 12), (0.0, 8)):                # not for a part year, not for a large r squared
        out = longterm.weak_reference(_res(r, months=months, factor=1.16, measured=7.4))
        assert out["applied"] is False and out["factor"] == 1.0 and out["long_term"] == 7.4 and out["against"]
        assert out["reference_factor"] == 1.16 and "do not follow the reference at all" in out["cautions"][0]
        assert ("nothing stands for the calendar months not measured" in out["cautions"][0]) == (months < 12)
        assert "does not follow the mast" in _climate.loose_words(out)
    assert longterm.pick(_res(0.5), _res(-0.97))[0] == "first" and longterm.pick(_res(-0.97), _res(0.9))[0] == "second"


def test_the_closer_reference_is_carried_and_a_near_tie_keeps_the_first():
    assert longterm.pick(_res(0.66), _res(0.97))[0] == "second"
    assert longterm.pick(_res(0.95), _res(0.90))[0] == "first"
    use, why = longterm.pick(_res(0.950), _res(0.952))                   # 0.9025 against 0.9063: within the margin
    assert use == "first" and "does not follow the mast more closely" in why
    assert longterm.pick(_res(0.66), _res(0.99, months=9))[0] == "first"  # fewer calendar months: not taken


def test_an_unapplied_factor_leaves_the_measured_mean_and_the_uncertainty_of_an_uncorrected_campaign():
    clim = {"height_m": 80.0, "calendar_months": 12, "momm_ws": 6.0,
            "sectors": [{"centre": 30.0 * i, "freq": 1 / 12, "A": 6.77, "k": 2.0} for i in range(12)]}
    lt = longterm.weak_reference(_res(0.66))
    s = _climate.speed_scale(clim, lt)
    assert s["mean_ws"] == pytest.approx(6.0) and "not applied" in s["short"] and "too loosely" in s["basis"]
    corrected = budget.speed_terms_for({"pct": 3.0, "corrected": True})
    uncorrected = budget.speed_terms_for({"pct": 4.2, "corrected": False})
    assert budget.REFERENCE in corrected and budget.REFERENCE not in uncorrected


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("rules") / "Demo Ridge", today=TODAY)
    p.run("data", log=lambda m: None)
    p.run("longterm", log=lambda m: None)
    return p


def _mast_like(p, name="close.csv"):
    """A second reference that follows the demo mast month for month: its own monthly means in the campaign, the
    demo reference scaled to them elsewhere."""
    v = json.loads((p.folder / "longterm" / "demo_reference_monthly.json").read_text())["properties"]["parameter"]["WS50M"]
    mast = _climate.monthly_series(p.climate())
    ref = pd.Series({pd.Period(f"{k[:4]}-{k[4:]}", "M"): x for k, x in v.items() if k[4:] != "13"}).sort_index()
    scale = float(mast.mean() / ref.reindex(mast.index).mean())
    rows = [f"{q}-15,{(mast[q] if q in mast.index else scale * x):.4f}\n" for q, x in ref.items()]
    f = p.folder / "longterm" / name
    f.write_text("date,ws\n" + "".join(rows))
    return f


def _loosened(p, name="loose_monthly.json"):
    """The demo's monthly reference with its campaign months pushed up and down by turns: a reference that follows
    the mast only loosely, as NASA POWER did at one of the public Zambia masts."""
    f = p.folder / "longterm" / "demo_reference_monthly.json"
    j = json.loads(f.read_text())
    v = j["properties"]["parameter"]["WS50M"]
    for n, k in enumerate(sorted(k for k in v if k[4:] != "13" and k[:4] >= "2025")):
        v[k] = v[k] * (1.18 if n % 2 else 0.84)
    (p.folder / "longterm" / name).write_text(json.dumps(j))
    return f"longterm/{name}"


def test_new_projects_carry_the_closer_reference_and_say_why(project):
    assert project.s["longterm"]["carry"] == "best" and project.s["longterm"]["min_r2"] == 0.8
    usual = project.s["longterm"]["monthly_file"]
    project.update("longterm", {"monthly_file": _loosened(project)})
    first = dict(project.run("longterm", log=lambda m: None))
    assert first["applied"] is False and first["r2"] < 0.8 and first["r2"] == pytest.approx(first["r"] ** 2)
    project.update("longterm", {"second_file": str(_mast_like(project))})
    said = []
    lt = project.run("longterm", log=said.append)
    assert lt["carried"] == "second" and lt["r"] > 0.999 and "follows the mast more closely" in lt["carried_why"]
    assert lt["applied"] and lt["factor"] != 1.0                                          # the close one corrects the mast
    assert lt["second"]["long_term"] == pytest.approx(first["reference_long_term"])       # the loose one is set beside it
    assert any("Carried forward: the second reference" in str(m) for m in said)
    project.update("longterm", {"carry": "first"})
    assert project.stale_reason("longterm")                                               # the choice changes the result
    lt = project.run("longterm", log=lambda m: None)
    assert "carried" not in lt and lt["applied"] is False and lt["long_term"] == pytest.approx(first["long_term"])
    project.update("longterm", {"second_file": "", "carry": "best", "monthly_file": usual})
    assert project.run("longterm", log=lambda m: None)["applied"]


def test_a_floor_the_reference_misses_leaves_the_factor_out_of_every_result(project):
    project.update("longterm", {"min_r2": 0.9999})
    said = []
    lt = project.run("longterm", log=said.append)
    assert lt["applied"] is False and lt["factor"] == 1.0 and lt["long_term"] == pytest.approx(lt["measured"])
    assert any("not applied" in str(m) for m in said)
    u = project.long_term_uncertainty(project.climate())
    assert u["corrected"] is False and "no long-term correction" in u["basis"]
    assert project.speed_scale()["mean_ws"] == pytest.approx(lt["measured"])
    for step in ("map", "layout"):
        project.run(step, log=lambda m: None)
    terms = project.result("layout")["uncertainty"]["terms_energy_pct"]
    assert budget.REFERENCE not in terms and budget.REFERENCE_TWO not in terms
    docx = pytest.importorskip("docx")
    wra = next(project.folder / x["file"] for x in project.result("layout")["reports"] if "Wind_Resource" in x["file"])
    d = docx.Document(str(wra))
    text = "\n".join([q.text for q in d.paragraphs] + [c.text for t in d.tables for row in t.rows for c in row.cells])
    assert "not applied" in text and f"{lt['reference_factor']:.3f}" in text
    with pytest.raises(ProjectError, match="r squared"):
        project.update("longterm", {"min_r2": 1.5})
        project.run("longterm", log=lambda m: None)
    project.update("longterm", {"min_r2": 0.8})
    assert project.run("longterm", log=lambda m: None)["applied"]


def test_a_carry_rule_the_step_does_not_know_is_refused(project):
    project.update("longterm", {"carry": "average"})
    with pytest.raises(ProjectError, match="'first', 'second' or 'best'"):
        project.run("longterm", log=lambda m: None)
    project.update("longterm", {"carry": "best"})
    assert np.isfinite(project.run("longterm", log=lambda m: None)["factor"])
