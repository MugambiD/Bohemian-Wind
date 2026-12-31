"""The electrical tools use the project's own output through the year, and a month that was not measured is filled only when asked.

Found on 30 December 2026: a mast without a December gives no typical year. "From the layout to its cost" then took a wind of A 8 m/s
and k 2 that belongs to no project, and a works report said 216 GWh a year beside a layout of 306 GWh. Nothing in the first line
said so.

Run: python -m pytest tests/test_the_projects_own_year.py -q"""
import csv
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import demo, toolbox, workflows  # noqa: E402
from bohemian_wind.electrical import flow  # noqa: E402
from bohemian_wind.energy import months, spread  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

quiet = lambda *_: None  # noqa: E731


@pytest.fixture(scope="module")
def without_december(tmp_path_factory) -> Project:
    """The invented demonstration with every December taken out of its records, and its layout."""
    p = demo.create(tmp_path_factory.mktemp("year") / "site", today=date(2026, 11, 18))
    folder = Path(p.resolve(p.s["data"]["folder"]))
    for f in folder.rglob("*.dat"):
        lines = f.read_text(encoding="utf-8").splitlines(keepends=True)
        f.write_text("".join(x for i, x in enumerate(lines) if i < 4 or x[6:8] != "12"), encoding="utf-8")
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p


def test_no_typical_year_and_the_reason(without_december):
    h = without_december.result("layout")["hourly"]
    assert h["typical_csv"] is None and h["missing_months"] == ["December"]
    assert "generation" not in workflows.prefill(without_december, "collector_network") and "generation" not in workflows.prefill(without_december, "storage")
    assert "December" in workflows.not_filled(without_december, "storage")["generation"]
    assert workflows.prefill(without_december, "loss_budget")["generation"].endswith("hourly_output_measured.csv")      # a tool that takes measured months gets them


def test_the_spread_is_the_projects_own_and_gives_the_layouts_energy(without_december):
    """The output that enters the cables: the layout's energy with its assumed electrical loss given back (energy/record.py)."""
    lay = without_december.result("layout")
    s = spread.of_project(without_december)
    cf = lay["p50_gwh"] / 0.975 * 1000 / 8766 / lay["capacity_mw"]
    assert abs(s.capacity_factor - cf) < 1e-6 and abs(s.hours.sum() - 8766) < 1e-6
    assert s.share.min() >= 0 and s.share.max() <= 1 and "no hour of December was measured" in s.source
    d = flow.from_shares(s.share, s.hours, s.source)
    assert abs(d.capacity_factor - cf) < 1e-3 and not d.typed
    # without the measured hours: the project's own climate, and still the layout's energy
    c = spread._climate(without_december, lay, cf)
    assert abs(c.capacity_factor - cf) < 1e-6 and "wind climate at hub height" in c.source
    # the weights change no more than they have to: with nothing to meet they stay as they are
    x, w = np.linspace(0, 1, 50), np.ones(50)
    assert np.allclose(spread.weighted(x, w, float(x.mean())), w / 50, atol=1e-9)


def test_the_chain_and_the_tools_rest_on_it_and_a_typed_wind_is_named_first(without_december, tmp_path):
    p, lay = without_december, without_december.result("layout")
    rec = toolbox.run("design_chain", {"project": str(p.folder), "line_km": 9}, out=tmp_path / "chain", log=quiet)["result"]
    assert "do not rest on this project" not in rec["headline"] and "no hour of December was measured" in rec["data"]["year_from"]
    grid = json.loads(next((tmp_path / "chain").glob("6 */run.json")).read_text(encoding="utf-8"))["result"]
    made = next(iter(grid["data"]["connections"].values()))["made_mwh"]
    assert abs(made / 1000 / (lay["p50_gwh"] / 0.975 * (1 - rec["data"]["cable_loss_pct"] / 100)) - 1) < 1e-6            # one energy in every report of the project
    given = {"turbines": str(p.folder / "layout" / "turbines.csv"), "rated_mw": lay["capacity_mw"] / lay["n_placed"]}
    own = toolbox.run("collector_network", {**given, "project": str(p.folder)}, out=tmp_path / "own", log=quiet)["result"]
    typed = toolbox.run("collector_network", given, out=tmp_path / "typed", log=quiet)["result"]
    assert "typed in the form" not in own["headline"] and "The losses over the year rest on a wind of A 8 m/s and k 2, typed in the form and not taken from a project." in typed["headline"]
    line = toolbox.run("grid_connection", {"farm_mw": 40, "length_km": 10}, out=tmp_path / "line", log=quiet)["result"]
    assert "typed in the form and not taken from a project" in line["headline"]


def test_a_month_is_filled_when_asked_and_marked_and_taken_out_again(without_december, tmp_path):
    p = without_december
    before = p.result("layout")["p50_gwh"]
    o = p.fill_hours(True, log=quiet)
    f = p.folder / o["typical_csv"]
    rows = list(csv.DictReader(open(f, encoding="utf-8")))      # noqa: SIM115
    filled = [r for r in rows if r["source"].startswith("filled")]
    assert len(rows) == 8760 and len(filled) == 31 * 24 and {r["month"] for r in filled} == {"12"}
    assert o["filled_months"] == ["December"] and [m["month"] for m in o["by_month"] if m.get("filled")] == ["Dec"]
    assert any("was not measured" in n and "no measurement" in n for n in o["notes"]) and "filled" in (p.folder / o["readme"]).read_text(encoding="utf-8")
    assert abs(o["typical_gwh"] - before * 8760 / 8766) < 0.01 * before and p.result("layout")["p50_gwh"] == before and p.status("layout") == "done"
    assert json.loads((p.folder / "layout" / "layout.json").read_text(encoding="utf-8"))["hourly"]["filled_months"] == ["December"]
    assert workflows.prefill(p, "storage")["generation"] == str(f)
    # the choice stays with the project when the layout runs again
    p.run("layout", log=quiet)
    assert p.result("layout")["hourly"]["filled_months"] == ["December"]
    o = p.fill_hours(False, log=quiet)
    assert o["typical_csv"] is None and not f.exists() and not any("Hourly output" in w and "filled" in w for w in p.result("layout")["warnings"])
    assert Project.open(p.folder).status("layout") == "done"


def test_a_layout_from_before_says_what_to_do(without_december):
    t = without_december.folder / "layout" / "farm_table.npz"
    kept = t.read_bytes()
    t.unlink()
    try:
        with pytest.raises(ProjectError, match="Run Layout and energy once more, then fill the month"):
            without_december.fill_hours(True, log=quiet)
    finally:
        t.write_bytes(kept)


def truth(years=8, seed=4):
    """Hours of an invented reference in UTC, and the mast's hours on a logger three hours ahead of UTC."""
    t = pd.date_range("2015-01-01", periods=years * 8766, freq="h")
    rng = np.random.default_rng(seed)
    slow = pd.Series(rng.standard_normal(len(t))).ewm(alpha=0.03, adjust=False).mean().to_numpy() * 8
    ref = 6.0 + 1.5 * np.cos(2 * np.pi * (t.month - 1) / 12) + 1.0 * np.sin(2 * np.pi * (t.hour - 9) / 24) + slow
    ref = np.clip(ref, 0.2, None)
    mast = np.clip(1.25 * ref - 0.5 + rng.normal(0, 0.6, len(t)), 0.1, None)
    wd = (90 + 40 * np.sin(np.arange(len(t)) / 90.0)) % 360
    return pd.DataFrame({"ws": ref, "wd": wd}, index=t), pd.DataFrame({"ws": mast, "wd": wd}, index=t + pd.Timedelta(hours=3))


def test_the_month_made_from_hours_is_the_month_that_was_there():
    ref, mast = truth()
    year = mast["2020-01-01":"2020-12-31 23:00"].copy()
    gone = year.copy()
    gone.loc[gone.index.month == 12, "ws"] = np.nan
    assert months.missing(gone) == [12]
    made, said, facts = months.from_hours(gone, ref, [12])
    assert facts["moved_h"] == -3.0 and facts["r"] > 0.9 and said[12].startswith("reference 20") and len(made[12]) == 744
    long = mast[mast.index.month == 12]["ws"]
    assert abs(made[12]["ws"].mean() / long.mean() - 1) < 0.05 and abs(made[12]["ws"].std() / long.std() - 1) < 0.15
    by_hour = made[12]["ws"].groupby(level=1).mean()
    assert abs((by_hour.idxmax() - long.groupby(long.index.hour).mean().idxmax() + 12) % 24 - 12) <= 3                 # its day runs with the logger's clock


def test_the_month_made_from_monthly_means_keeps_their_ratio():
    ref, mast = truth()
    gone = mast["2020-01-01":"2020-12-31 23:00"].copy()
    gone.loc[gone.index.month == 12, "ws"] = np.nan
    monthly = ref["ws"].groupby(ref.index.to_period("M")).mean()
    made, said, facts = months.from_months(gone, monthly, [12])
    by = monthly.groupby(monthly.index.month).mean()
    near = 1 if said[12].split(" ")[0].endswith("-01") else 11
    assert facts["way"] == "months" and abs(made[12]["ws"].mean() / gone["ws"][gone.index.month == near].mean() - by[12] / by[near]) < 1e-9
    with pytest.raises(months.CannotFill, match="holds no mean for December"):
        months.from_months(gone, monthly[monthly.index.month != 12], [12])


def test_a_reference_that_does_not_follow_the_mast_makes_no_month():
    ref, mast = truth()
    gone = mast["2020-01-01":"2020-12-31 23:00"].copy()
    gone.loc[gone.index.month == 12, "ws"] = np.nan
    noise = ref.copy()
    noise["ws"] = np.random.default_rng(1).weibull(2, len(ref)) * 7
    with pytest.raises(months.CannotFill):
        months.from_hours(gone, noise, [12])
