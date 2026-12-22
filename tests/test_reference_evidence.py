"""A reference that is turned down keeps its evidence: the correlation, what it would have given, every month, the reason,
and what to look at. Nothing here may change a result."""
import json
import math
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import climate as _climate, demo, longterm  # noqa: E402
from bohemian_wind.longterm import evidence  # noqa: E402

quiet = lambda *_: None  # noqa: E731


def pair(mast, ref_of, start="2020-01", years=15):
    """A campaign from `start` with these monthly means, and a reference series over `years`: ref_of(month number, index
    in the campaign or None)."""
    first = pd.Period(start, "M")
    clim = {"height_m": 80.0, "monthly": {str(first + i): {"mean": float(v), "share": 0.98} for i, v in enumerate(mast)}}
    months = pd.period_range(first - 12 * (years - 2), periods=12 * years, freq="M")
    ref = pd.Series([ref_of(p.month, (p - first).n if 0 <= (p - first).n < len(mast) else None) for p in months], index=months, dtype=float)
    return clim, ref


def compare(clim, ref, min_r2=0.8, **more):
    res = longterm.weak_reference(longterm.correct(clim, ref), min_r2)
    before = json.dumps(res, sort_keys=True, default=str)
    e = evidence.gather(res, clim, ref, **more)
    assert json.dumps(res, sort_keys=True, default=str) == before                      # looking changes nothing
    return res, e


WIND = [7.0, 7.6, 8.1, 8.4, 7.9, 7.1, 6.4, 6.0, 6.2, 6.5, 6.8, 7.2]


def test_a_reference_that_runs_against_the_mast_is_not_applied_and_nothing_of_it_is_lost():
    clim, ref = pair(WIND, lambda m, i: 12.0 - WIND[m - 1] + (0.05 * (i % 3) if i is not None else 0.0))
    res, e = compare(clim, ref, cell_elevation_m=4800, mast_elevation_m=2800)
    assert res["applied"] is False and res["factor"] == 1.0 and res["against"] and res["long_term"] == res["measured"]
    assert e["applied"] is False and e["r"] == pytest.approx(res["r"], abs=1e-3) and e["r"] < -0.95 and e["r_squared"] > 0.9
    assert e["factor"] == pytest.approx(res["reference_factor"], abs=1e-4) and e["long_term_it_gives"] == pytest.approx(res["reference_long_term"], abs=1e-3)
    assert "When the reference's months rise, the mast's do not" in e["reason"] and f"{res['reference_factor']:.3f}" in e["reason"]
    assert len(e["campaign_months"]) == 12 and all(m["reference_ms"] is not None and m["use"] == "used" for m in e["campaign_months"])
    assert e["ground"]["difference_m"] == 2000 and any("other ground" in g and "4,800 m" in g for g in e["guidance"])
    assert any("second reference" in g for g in e["guidance"]) and any("measured mean stands" in g for g in e["guidance"])


def test_wrong_dates_and_one_odd_month_are_pointed_at():
    # the reference is right and the mast's dates are one month out
    clim, ref = pair(WIND, lambda m, i: WIND[m % 12])
    _, e = compare(clim, ref)
    assert e["shifted"]["reference_one_month_earlier"] == pytest.approx(1.0, abs=0.01)
    assert any(g.startswith("Check the dates. With the reference one month earlier") for g in e["guidance"])
    # one month of the mast is wrong: an iced cup in August
    bad = list(WIND)
    bad[7] = 13.0
    clim, ref = pair(bad, lambda m, i: WIND[m - 1])
    _, e = compare(clim, ref)
    assert e["one_month_out"]["month_that_matters_most"] == "2020-08" and e["one_month_out"]["r_without_it"] > 0.99
    assert any(g.startswith("Look at August 2020.") for g in e["guidance"])


def test_day_by_day_tells_a_drifting_mast_from_a_reference_that_sees_another_wind(tmp_path):
    days = pd.date_range("2020-01-01", "2020-12-31", freq="D")
    rng = np.random.default_rng(4)
    w = rng.normal(0, 1.5, len(days))
    drift = np.linspace(2.5, -2.5, len(days))
    mast, there = 7 + w + drift, 7 + w
    monthly = pd.Series(mast, days).groupby(days.to_period("M")).mean()
    near = pd.Series(there, days).groupby(days.to_period("M")).mean()
    clim, ref = pair(list(monthly), lambda m, i: near.iloc[i] if i is not None else 7.0)
    clim["direction_days"] = {"first": "2020-01-01", "ws": [round(float(x), 1) for x in mast], "deg": [90] * len(days)}
    f = tmp_path / "daily.json"
    f.write_text(json.dumps({"properties": {"parameter": {"WS50M": {f"{d:%Y%m%d}": float(x) for d, x in zip(days, there)}}}}))
    _, e = compare(clim, ref, daily_path=f)
    assert e["daily"]["days"] == 366 and e["daily"]["r"] > 0.6 and any("Look for a cup that drifts" in g for g in e["guidance"])
    f.write_text(json.dumps({"properties": {"parameter": {"WS50M": {f"{d:%Y%m%d}": float(x) for d, x in zip(days, 7 + rng.normal(0, 1.5, len(days)))}}}}))
    _, e = compare(clim, ref, daily_path=f)
    assert e["daily"]["r"] < 0.3 and any("the reference sees another wind" in g for g in e["guidance"])
    assert evidence.daily_r({}, f) is None and evidence.daily_r(clim, tmp_path / "none.json") is None


def test_the_range_of_a_correlation_is_fishers():
    z, half = math.atanh(0.6), 1.959964 / math.sqrt(9)
    assert evidence.interval(0.6, 12) == [round(math.tanh(z - half), 2), round(math.tanh(z + half), 2)] == [0.04, 0.87]
    assert evidence.interval(0.6, 4) is None and evidence.interval(1.0, 12) is None


def test_a_reference_that_fits_gives_its_figures_and_no_homework():
    clim, ref = pair(WIND, lambda m, i: 0.8 * WIND[m - 1])
    res, e = compare(clim, ref)
    assert res["applied"] and e["applied"] and e["guidance"] == [] and e["reason"].startswith("Applied. The reference explains 100 %")


def test_months_left_out_are_listed_with_the_reason():
    clim, ref = pair(WIND + [7.0], lambda m, i: 0.8 * WIND[m - 1])
    clim["monthly"]["2021-01"]["share"] = 0.30
    _, e = compare(clim, ref)
    last = e["campaign_months"][-1]
    assert last["month"] == "2021-01" and last["valid_share_pct"] == 30.0 and last["use"].startswith("left out: too few valid records")


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("evidence") / "Demo Ridge", today=date(2026, 3, 2))
    p.run("data", log=quiet)
    return p


def test_a_project_keeps_the_evidence_shows_it_and_reports_it(project):
    p = project
    f = p.folder / "longterm" / "demo_reference_monthly.json"
    j = json.loads(f.read_text())
    v = j["properties"]["parameter"]["WS50M"]
    mast = _climate.monthly_series(p.climate())
    for q, x in mast.items():
        v[f"{q.year}{q.month:02d}"] = float(2 * mast.mean() - x)                        # the demo's reference turned upside down
    (p.folder / "longterm" / "against.json").write_text(json.dumps(j))
    usual = p.s["longterm"]["monthly_file"]
    p.update("longterm", {"monthly_file": "longterm/against.json"})
    said = []
    lt = p.run("longterm", log=said.append)
    e = lt["evidence"]
    assert lt["applied"] is False and lt["factor"] == 1.0 and e["r"] < -0.9 and e["guidance"]
    assert any("To look at:" in str(m) for m in said)
    t = pd.read_csv(p.folder / lt["evidence_file"])
    assert list(t.columns) == ["month", "mast_ms", "valid_share_pct", "reference_ms", "use"] and len(t) == len(p.climate()["monthly"])
    assert json.loads((p.folder / "longterm" / "longterm.json").read_text("utf-8"))["evidence"]["r"] == e["r"]
    # a second reference that fits: it is carried, and the one turned down stays in the record beside it
    rows = "".join(f"{q}-15,{(mast[q] if q in mast.index else 6.5):.4f}\n" for q in pd.period_range("2010-01", mast.index[-1], freq="M"))
    (p.folder / "longterm" / "close.csv").write_text("date,ws\n" + rows)
    p.update("longterm", {"second_file": str(p.folder / "longterm" / "close.csv")})
    lt = p.run("longterm", log=quiet)
    assert lt["carried"] == "second" and lt["applied"] and lt["evidence"]["r"] > 0.999
    other = lt["evidence_other"]
    assert other["r"] == pytest.approx(e["r"]) and other["factor"] == pytest.approx(e["factor"]) and not other["applied"]
    assert other["reason"].startswith("Set beside the reference carried forward") and (p.folder / lt["evidence_other_file"]).is_file()
    docx = pytest.importorskip("docx")
    p.update("longterm", {"second_file": "", "monthly_file": "longterm/against.json"})
    p.run("longterm", log=quiet)
    assert not (p.folder / "longterm" / "reference_evidence_other.csv").exists()
    for s in ("map", "layout"):
        p.run(s, log=quiet)
    wra = next(p.folder / x["file"] for x in p.result("layout")["reports"] if "Wind_Resource" in x["file"])
    d = docx.Document(str(wra))
    text = "\n".join([q.text for q in d.paragraphs] + [c.text for tb in d.tables for row in tb.rows for c in row.cells])
    assert "When the reference's months rise, the mast's do not" in text and "the true correlation could lie between" in text
    assert "To look at:" in text and e["campaign_months"][0]["month"] in text and "not applied" in text
    p.update("longterm", {"monthly_file": usual})
    assert p.run("longterm", log=quiet)["applied"]
