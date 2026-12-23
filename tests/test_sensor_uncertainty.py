"""The uncertainty budget of the cups (bohemian_wind/sensor_uncertainty.py): each term against a published worked value, a
hand calculation or a direct simulation, the rules for adding them, and what must be refused."""
import sys
from math import sqrt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_sensors as invented  # noqa: E402

from bohemian_wind import models  # noqa: E402
from bohemian_wind import sensor_uncertainty as su  # noqa: E402
from bohemian_wind import sensors as sn  # noqa: E402


def test_the_accuracy_class_term_gives_the_published_figure():
    # NRG Systems, #40C Anemometer Uncertainty (2015): class A 2.4 at 4 m/s, largest deviation 0.168 m/s; the standard uncertainty is that over the root of three
    assert su.operation_ms(4.0, 2.4) * sqrt(3) == pytest.approx(0.168, abs=1e-12)
    assert su.CLASS_DEFAULT == 2.4


def test_the_mast_slows_the_wind_as_the_recommended_practice_says():
    # IEA Recommended Practice 11, 5.2: with CT 0.5 a deficit of 1 % at 3.7 face widths from the centre and of 0.5 % at 5.7 (read off its figure)
    assert su.lattice_deficit_pct(1.0, 3.7, 0.5) == pytest.approx(1.0, abs=0.12)
    assert su.lattice_deficit_pct(1.0, 5.7, 0.5) == pytest.approx(0.5, abs=0.06)
    assert su.lattice_deficit_pct(1.0, 50.0, 0.5) == 0.0                                     # far away: nothing, never less than nothing
    assert su.thrust_coefficient(0.2, "triangular, round members") == pytest.approx(2.1 * 0.8 * 0.2)
    with pytest.raises(su.UncertaintyError, match="between 0.1 and 0.3"):
        su.thrust_coefficient(0.4, "triangular, round members")


def test_the_generic_values_add_up_as_their_source_says():
    good, poor = su.rss(v[0] for v in su.IEA_PCT.values()), su.rss(v[1] for v in su.IEA_PCT.values())
    assert poor == pytest.approx(7.37, abs=0.01)                                            # the source: "in excess of 7 %"
    assert good == pytest.approx(1.31, abs=0.01)                                            # the source rounds up to 1.5 %
    assert su.generic("mast") == pytest.approx(1.0) and su.generic("mast", "good") == 0.5


def test_a_cup_with_a_certificate_and_one_without():
    rows = su.cup_budget(8.0, {"expanded_ms": 0.08, "coverage_k": 2.0, "class_index": 1.5, "calibrated_by": "a tunnel"}, "good", gaps_pct=0.3)
    by = {r["source"]: r for r in rows}
    assert by["calibration"]["pct"] == pytest.approx(0.5) and not by["calibration"]["generic"] and "k = 2" in by["calibration"]["from"]
    assert by["operation"]["pct"] == pytest.approx(100 * 0.09 * 1.5 / sqrt(3) / 8.0)
    assert by["mounting"]["pct"] == pytest.approx(sqrt(0.25 + 0.25 + 0.01 + 0.04)) and by["mounting"]["generic"]
    assert su.total(rows) == pytest.approx(sqrt(sum(r["pct"] ** 2 for r in rows)))
    bare = su.cup_budget(8.0)
    assert all(r["generic"] for r in bare if r["source"] != "gaps") and 2.5 < su.total(bare) < 4.0     # nothing known: more than the handbook's 1.3 to 2.5 % for good practice


def test_two_cups_the_limits_of_the_correlation():
    one = [{"source": s, "pct": 1.0, "from": "", "generic": False} for s in su.SOURCES]
    alone = {s: 0.0 for s in su.SOURCES}
    same = {s: 1.0 for s in su.SOURCES}
    # independent and equal: down by the square root of two (Wind Resource Assessment Handbook); shared: no gain; one cup only: its own
    assert su.total(su.pair_budget(one, one, 0.5, alone)) == pytest.approx(su.total(one) / sqrt(2))
    assert su.total(su.pair_budget(one, one, 0.5, same)) == pytest.approx(su.total(one))
    assert su.total(su.pair_budget(one, one, 1.0, alone)) == pytest.approx(su.total(one))
    usual = su.total(su.pair_budget(one, one, 0.5))
    assert su.total(one) / sqrt(2) < usual < su.total(one)
    # against a direct draw of the two cups' errors
    rng = np.random.default_rng(4)
    z = rng.multivariate_normal([0, 0], [[1.0, 0.5 * 1.0 * 2.0], [0.5 * 1.0 * 2.0, 4.0]], 400_000)
    a, b = [{"source": "calibration", "pct": 1.0, "from": "", "generic": False}], [{"source": "calibration", "pct": 2.0, "from": "", "generic": False}]
    assert su.total(su.pair_budget(a, b, 0.7)) == pytest.approx(float((0.7 * z[:, 0] + 0.3 * z[:, 1]).std()), rel=0.01)
    with pytest.raises(su.UncertaintyError, match="between -1 and 1"):
        su.pair_budget(one, one, 0.5, {"calibration": 1.4})


def test_gaps_cost_what_a_direct_simulation_says():
    """A wind of independent days: the mean of the days kept scatters about the whole as finite sampling says, and one long
    gap in a windy season costs more than the same loss in single hours."""
    rng = np.random.default_rng(1)
    days = 360
    idx = pd.date_range("2025-01-01", periods=days * 24, freq="h")
    x = pd.Series(np.repeat(rng.normal(8, 2, days), 24), index=idx)
    kept = pd.Series(np.repeat(rng.random(days) > 0.3, 24), index=idx)
    n = int(kept.sum() / 24)
    theory = 100 * x.std() / x.mean() * sqrt((1 / n) * (1 - n / days))
    assert su.gap_effect_pct(kept, x) == pytest.approx(theory, rel=0.25)
    season = x + 2 * np.cos(2 * np.pi * np.arange(len(x)) / len(x))
    block = pd.Series(np.arange(len(x)) >= 0.25 * len(x), index=idx)
    single = pd.Series(rng.random(len(x)) > 0.25, index=idx)
    assert su.gap_effect_pct(block, season) > 5 * su.gap_effect_pct(single, season)
    assert su.gap_effect_pct(pd.Series(True, index=idx), x) == 0.0


def test_certificates_are_read_or_refused_with_the_line(tmp_path):
    f = tmp_path / "certificates.csv"
    f.write_text("sensor,expanded_ms,coverage_k,class_index,type,calibrated_by\nV1,0.1,2,1.5,Cup X,A tunnel\nV2,,,,,\n", encoding="utf-8")
    c = su.read_certificates(f)
    assert c["V1"]["expanded_ms"] == 0.1 and c["V1"]["type"] == "Cup X" and "expanded_ms" not in c["V2"]
    for text, why in (("sensor,expanded_ms\nV1,0.1\n", "coverage factor k is needed"), ("sensor,expanded_ms,expanded_pct,coverage_k\nV1,0.1,1,2\n", "not both"),
                      ("name\nV1\n", "is not known"), ("sensor,class_index\nV1,-2\n", "line 2: class_index"), ("", "is empty")):
        f.write_text(text, encoding="utf-8")
        with pytest.raises(su.UncertaintyError, match=why):
            su.read_certificates(f)


def test_a_whole_mast_and_what_a_step_adds():
    good = invented.mast()
    b = su.budgets(good, sn.health(good), {"A": {"expanded_ms": 0.1, "coverage_k": 2.0, "type": "x"}, "B": {"expanded_ms": 0.1, "coverage_k": 2.0, "type": "y"}})
    top = b["heights"][0]
    a, c = (next(x for x in b["cups"] if x["sensor"].startswith(k)) for k in "AB")
    assert top["height_m"] == 80.0 and top["total_pct"] < min(a["total_pct"], c["total_pct"]) and 0 < top["weight_first"] < 1
    assert next(r for r in top["rows"] if r["source"] == "operation")["correlation"] == 0.5       # two types of cup
    by = {r["source"]: r for r in a["rows"]}
    assert "swings by" in by["mounting"]["from"] and by["mounting"]["pct"] == pytest.approx(sqrt(1.2), abs=0.05)   # the invented mast disturbs nothing outside the shadow: boom and clamps are left
    assert "no change of 0.5 % or more" in by["change"]["from"]
    bad = invented.mast(change=lambda f: f.__setitem__("A", f["A"] * np.where(f.index >= invented.after(210), 0.96, 1.0)))
    b2 = su.budgets(bad, sn.health(bad))
    worn, other = ({r["source"]: r for r in next(x for x in b2["cups"] if x["sensor"].startswith(k))["rows"]} for k in "AB")
    assert worn["change"]["pct"] > 0.9 and "not put right" in worn["change"]["from"] and other["change"]["pct"] == 0.2 and "is the one that changed" in other["change"]["from"]
    lone = next(x for x in b["cups"] if x["sensor"].startswith("C"))
    assert "no companion to watch it" in next(r for r in lone["rows"] if r["source"] == "change")["from"]
    with pytest.raises(su.UncertaintyError, match="no cup of this mast"):
        su.budgets(good, sn.health(good), {"Z9": {}})
    geo = su.budgets(good, sn.health(good), geometry={"face_m": 0.5, "boom_m": 2.0, "solidity": 0.2, "section": "triangular, round members"})
    assert "mast face 0.5 m" in next(r for r in geo["cups"][0]["rows"] if r["source"] == "mounting")["from"]
    d = models.get("measurement", "cup_budget")
    assert d.label == "Calculation-verified" and d.evidence and d.evidence_ref == "tests/test_sensor_uncertainty.py"


def test_the_tool_on_its_own_invented_mast(tmp_path):
    from bohemian_wind import toolbox
    rec = toolbox.run("sensor_uncertainty", {}, out=tmp_path / "o", log=lambda *_: None, example=True)
    r = rec["result"]
    top = r["data"]["heights"][0]
    assert top["height_m"] == 80.0 and top["cups"] == ["V2 WS 80 m", "V1 WS 80 m"] or set(top["cups"]) == {"V1 WS 80 m", "V2 WS 80 m"}
    assert 0.5 < top["total_pct"] < 3.0 and "one sigma" in r["headline"] and rec["models"]["measurement:cup_budget"] == "1"
    assert any("generic" in c for c in r["cautions"]) and any("not put right" in c for c in r["cautions"])            # the planted step is in the budget until it is settled
    assert (tmp_path / "o" / "sensor_uncertainty.csv").is_file() and len(rec["input_files"]["certificates"]["sha256"]) == 64
    with pytest.raises(toolbox.ToolError, match="needs all three"):
        toolbox.run("sensor_uncertainty", {"data": rec["inputs"]["data"], "mast_face_m": 0.5}, out=tmp_path / "p", log=lambda *_: None)
