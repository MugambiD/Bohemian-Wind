"""The project overview (U7) and every model on one site (U5).

Fixed before the first run:
  overview: every figure names the step and the run it comes from; a figure that rests on several models carries the
  least tested label; the next investigation is the first applicable rule of a fixed list and always gives its reason
  and the evidence that would change it; a missing result is never shown as zero.
  lineup: the method in use compared with itself differs by zero everywhere, and its energy is step 4's own figure;
  nothing is ranked; a method that cannot run says why; the withheld-measurement statement is always there.
Run: python -m pytest tests/test_overview_and_lineup.py -q"""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import demo, review, toolbox  # noqa: E402

quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    return demo.create(tmp_path_factory.mktemp("demo") / "Demo Ridge", today=date(2026, 11, 18))


def test_the_next_investigation_follows_the_fixed_rules_in_order(project):
    p = project
    o = review.overview(p)
    assert o["next"]["rule"] == "no_wind" and o["energy"] is None and o["layout"] is None and o["homes"] is None   # nothing is a zero
    p.run("data", log=quiet)
    o = review.overview(p)
    assert o["next"]["rule"] == "no_longterm" and o["next"]["why"] and o["next"]["would_change_it"]
    assert o["campaign"]["measured"] and o["campaign"]["months"] == 12 and o["campaign"]["recovery_pct"] == pytest.approx(99.3, abs=0.05)
    assert {"V4 WS 40 m", "D2 WD 58 m"} <= set(o["campaign"]["sensors_flagged"])      # the planted dead cup and stuck vane
    for s in ("longterm", "map"):
        p.run(s, log=quiet)
    assert review.overview(p)["next"]["rule"] == "no_layout"
    p.run("layout", log=quiet)
    assert review.overview(p)["next"]["rule"] == "no_screening"
    p.run("environment", log=quiet)
    o = review.overview(p)
    # homes over a shadow flicker limit are a rule of their own, straight after the noise rule (doc 61)
    assert p.result("environment")["flicker"]["over_limit"] > 0
    assert o["next"]["rule"] == "flicker_over" and "worst case" in o["next"]["why"]
    assert any(x["rule"] == "unknown" and "Land rights" in x["what"] for x in o["also"])
    numbers = [r[0] for r in review.NEXT_RULES]
    assert o["next"]["rule_number"] == numbers.index("flicker_over") + 1 == numbers.index("noise_over") + 2
    design = next(s for s in o["open_points"] if s["key"] == "design")
    assert any("shadow flicker limit in the worst case" in t for t in design["points"])
    assert not any("permitting pack" in t.lower() for x in o["open_points"] for t in x["points"])       # a report is never a step
    assert o["open_count"] == sum(len(x["points"]) for x in o["open_points"])


def test_every_figure_names_its_run_and_carries_the_weakest_label(project):
    for s in ("data", "longterm", "map", "layout", "environment"):
        if project.status(s) != "done":
            project.run(s, log=quiet)
    o = review.overview(project)
    lay = project.result("layout")
    for f in (o["energy"], o["layout"]["capacity"]):
        assert f["step"] == "layout" and f["ran_at"] == lay["at"] and f["inputs_mark"] and not f["stale"]
    assert o["energy_label"] == "Experimental"                  # the wake model is Calculation-verified, the default flow model is not
    assert o["homes"]["ran_at"] == project.result("environment")["at"]
    assert o["changes"][0]["at"] >= o["changes"][-1]["at"]
    project.update("layout", {"n_turbines": 9})                 # a change puts the layout out of date
    o = review.overview(project)
    assert o["energy"]["stale"] and "layout" in o["stale"] and any(a["rule"] == "stale" for a in [o["next"]] + o["also"])
    project.update("layout", {"n_turbines": 10})


def test_every_model_on_this_site_never_ranks_and_the_method_in_use_matches_itself(project, tmp_path):
    for s in ("data", "longterm", "map", "layout"):
        if project.status(s) != "done":
            project.run(s, log=quiet)
    rec = toolbox.run("model_lineup", {"project": str(project.folder)}, out=tmp_path / "lineup", log=quiet)
    d = rec["result"]["data"]
    ref = next(r for r in d["flow"] if r["reference"])
    assert ref["key"] == project.s["map"]["engine"] and ref["against_reference"] is None
    assert ref["energy_gwh"] == pytest.approx(project.result("layout")["p50_gwh"], abs=0.1)
    assert d["ranked"] is False and "best" not in json.dumps(rec["result"]).lower()
    assert "No measurement withheld" in d["withheld"]
    assert any("Global Wind Atlas" in s["model"] for s in d["skipped"])            # the demo has no atlas files: said, not hidden
    assert all(r["label"] for r in d["flow"] + d["wake"])
    keys = [r["key"] for r in d["wake"]]
    assert {"niayifar", "turbopark"} <= set(keys) and any("jensen" in k for k in keys)
    assert all(0.0 <= r["wake_loss_pct"] < 10.0 for r in d["wake"])
    assert (tmp_path / "lineup" / "maps_side_by_side.png").is_file() and (tmp_path / "lineup" / "flow_at_turbines.csv").is_file()
    assert "maps_side_by_side.png: The wind maps of every method" in toolbox.text(rec)          # the command line can print it
