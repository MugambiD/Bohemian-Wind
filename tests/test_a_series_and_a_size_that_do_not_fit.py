"""An hourly series that cannot give the energy asked for says so, and nothing is brought to another size without asking.

An independent review of 31 December 2026 asked a series for a capacity factor of 42 % and got 27.5 %, and gave the output of 84 MW to 42 MW of turbines: both went through without a word. The series here are invented."""
import csv
import shutil
import sys
import types
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demo, toolbox, workflows  # noqa: E402
from bohemian_wind.energy import hourly, record, spread  # noqa: E402
from bohemian_wind.toolbox import ToolError, demand  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
YEAR = 8760


def series(path, v, more=None):
    rows = zip(range(1, len(v) + 1), v)
    path.write_text("hour_of_year,net_mw\n" + "".join(f"{i},{x:.5f}\n" for i, x in rows), encoding="utf-8")
    return path


def invented(tmp_path, share, mw=84.0, cf=0.42) -> types.SimpleNamespace:
    """A project with nothing but a layout and its typical year. share: its output hour by hour, over its power."""
    (tmp_path / "layout").mkdir(parents=True)
    series(tmp_path / "layout" / "typical.csv", np.asarray(share) * mw)
    p50 = cf * mw * 8766 / 1000.0
    lay = {"capacity_mw": mw, "p50_gwh": p50, "gross_gwh": p50, "wake_loss_pct": 0.0, "after_wake_gwh": p50, "losses": [], "hourly": {"typical_csv": "layout/typical.csv", "measured_csv": None}}
    return types.SimpleNamespace(folder=tmp_path, result=lambda k: lay if k == "layout" else None)


@pytest.mark.parametrize("asked", [0.42, 0.55])
def test_hours_that_cannot_reach_the_energy_say_by_how_much(tmp_path, monkeypatch, asked):
    """Every hour of this wind farm gives 27.5 % of its power: no weight of the hours makes 42 %, nor 55 %."""
    flat = spread.Spread(np.full(YEAR, 0.275), np.full(YEAR, 8766.0 / YEAR), "hours that are all alike")
    monkeypatch.setattr(spread, "_climate", lambda *_: flat)
    monkeypatch.setattr(spread, "_typical", lambda *_: flat)
    got = spread.of_project(invented(tmp_path, np.full(YEAR, 0.275), cf=asked))
    assert got.capacity_factor == pytest.approx(0.275) and f"27.5 % of its full output over the year, and the energy of its layout asks for {100 * asked:.1f} %" in got.short


def test_a_year_that_would_pass_the_rated_power_is_weighted_and_keeps_its_energy(tmp_path):
    rng = np.random.default_rng(3)
    x = np.clip(rng.beta(0.6, 1.4, YEAR) * 1.1, 0, 1)
    for asked in (0.42, 0.55):
        p = invented(tmp_path / f"{asked}", x, cf=asked)
        got = spread.of_project(p)
        assert not got.short and got.capacity_factor == pytest.approx(asked, rel=1e-3) and got.share.max() <= 1 and got.hours.sum() == pytest.approx(8766)
        assert "no hour can pass the rated power" in got.source
    same = spread.of_project(invented(tmp_path / "as it is", x * 0.5, cf=float((x * 0.5).mean())))              # nothing to put right: every hour counts the same
    assert np.ptp(same.hours) < 1e-9 and same.source == "the layout's typical year, hour by hour"


def test_the_next_best_hours_are_taken_where_the_first_cannot_reach(tmp_path, monkeypatch):
    good = spread.Spread(np.array([0.0, 0.84]), np.array([4383.0, 4383.0]), "the wind climate of the project")
    monkeypatch.setattr(spread, "_climate", lambda *_: good)
    got = spread.of_project(invented(tmp_path, np.full(YEAR, 0.275), cf=0.42))
    assert got.capacity_factor == pytest.approx(0.42) and not got.short                     # an even year is only scaled: it reaches 42 % by itself


def test_the_tools_say_it_first(tmp_path, monkeypatch):
    p = demo.open_or_create(tmp_path / "Demo Ridge")
    for s in ("data", "longterm", "map", "layout"):
        if not p.result(s):
            p.run(s, log=quiet)
    real = spread.of_project

    def short(project):
        s = real(project)
        s.short = "The hours of this project give 27.5 % of its full output over the year, and the energy of its layout asks for 42.0 %."
        return s
    monkeypatch.setattr(spread, "of_project", short)
    for tool, more in (("collector_network", {}), ("grid_connection", {"length_km": 9.0})):
        r = toolbox.run(tool, {**workflows.prefill(p, tool), **more}, out=tmp_path / tool, log=quiet)["result"]
        assert r["cautions"][0].startswith("The hours of this project give 27.5 %"), tool


def test_a_typical_year_that_cannot_be_brought_to_the_p50_is_marked_and_refused_by_the_hourly_tools(tmp_path):
    p = demo.open_or_create(tmp_path / "Demo Ridge")
    for s in ("data", "longterm", "map", "layout"):
        if not p.result(s):
            p.run(s, log=quiet)
    lay = p.result("layout")
    f = p.folder / lay["hourly"]["typical_csv"]
    needs = {"generation_vs_demand": {"generation": str(f), "constant_demand_mw": 5.0}, "storage": {"generation": str(f), "power_mw": 5.0, "energy_mwh": 20.0, "export_limit_mw": 10.0}}
    for tool, a in needs.items():
        toolbox.run(tool, a, out=tmp_path / f"{tool} as it is", log=quiet)
    p.s["results"]["layout"]["p50_gwh"] = 1.35 * lay["p50_gwh"]                               # as if the hours had fallen short of the energy
    p.save()
    for tool, a in needs.items():
        with pytest.raises(ToolError, match="could not be brought to the energy of the layout.*not scaled without your word"):
            toolbox.run(tool, a, out=tmp_path / f"{tool} short", log=quiet)
    mine = tmp_path / "my own copy.csv"
    shutil.copyfile(f, mine)
    toolbox.run("generation_vs_demand", {"generation": str(mine), "constant_demand_mw": 5.0}, out=tmp_path / "own", log=quiet)      # a series that somebody gives as his own is his own


def test_the_file_of_hours_says_when_it_falls_short(tmp_path, monkeypatch):
    p = demo.open_or_create(tmp_path / "Demo Ridge")
    for s in ("data", "longterm", "map", "layout"):
        if not p.result(s):
            p.run(s, log=quiet)
    assert "short" not in p.result("layout")["hourly"]
    real = hourly.calibrate
    monkeypatch.setattr(hourly, "calibrate", lambda ws, wd, table, other, target: real(ws, wd, table, other, 3.0 * target))        # an energy that no wind up to 1.6 times this one gives
    p.update("layout", {"n_turbines": int(p.result("layout")["n_placed"]) - 1})

    def ask(ws, wd, table, other, target):
        s, e = real(ws, wd, table, other, 3.0 * target)
        return s, e / 3.0
    monkeypatch.setattr(hourly, "calibrate", ask)
    p.run("layout", log=quiet)
    h = p.result("layout")["hourly"]
    assert "multiplied by 1.60" in h["short"] and h["short"] in h["cautions"]


@pytest.mark.parametrize("make, says", [(lambda v: np.sort(v)[::-1], "sorted by size"), (np.sort, "sorted by size")])
def test_hours_that_were_sorted_are_no_year_for_a_battery_or_a_demand(tmp_path, make, says):
    v = 20 + 15 * np.sin(np.arange(YEAR) / 7.0)
    f = series(tmp_path / "curve.csv", make(v))
    for tool, a in (("generation_vs_demand", {"constant_demand_mw": 5.0}), ("storage", {"power_mw": 5.0, "energy_mwh": 20.0, "export_limit_mw": 10.0})):
        with pytest.raises(ToolError, match=says):
            toolbox.run(tool, {"generation": str(f), **a}, out=tmp_path / tool, log=quiet)
    order = np.random.default_rng(1).permutation(YEAR)
    g = tmp_path / "shuffled.csv"
    with open(g, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([("hour_of_year", "net_mw"), *((int(i) + 1, round(float(v[i]), 4)) for i in order)])
    with pytest.raises(ToolError, match="order in which they ran"):
        demand.output_of(g)
    assert demand.output_of(series(tmp_path / "right.csv", v)).size == YEAR and demand.output_of(series(tmp_path / "even.csv", np.full(YEAR, 5.0))).max() == 5.0


def test_no_output_is_brought_to_another_size_without_asking(tmp_path):
    p = demo.open_or_create(tmp_path / "Demo Ridge")
    for s in ("data", "longterm", "map", "layout"):
        if not p.result(s):
            p.run(s, log=quiet)
    lay = p.result("layout")
    mw, half = float(lay["capacity_mw"]), float(lay["turbine"]["rated_kw"]) / 2000.0
    at = lambda tool, **a: toolbox.run(tool, {**workflows.prefill(p, tool), **a}, out=tmp_path / f"{tool} {len(list(tmp_path.iterdir()))}", log=quiet)["result"]  # noqa: E731
    with pytest.raises(ToolError, match="not brought to another size without your word"):
        at("collector_network", rated_mw=half)
    with pytest.raises(ToolError, match="not brought to another size without your word"):
        at("grid_connection", farm_mw=mw / 2, length_km=9.0)
    assert "as you asked" in " ".join(at("grid_connection", farm_mw=mw / 2, length_km=9.0, scale_output=True)["notes"])
    with pytest.raises(ToolError, match="not brought to another size"):
        at("production_tables", capacity_mw=2 * mw)
    with pytest.raises(ToolError, match="above the capacity given"):
        at("loss_budget", capacity_mw=mw / 2, generation=str(p.folder / lay["hourly"]["typical_csv"]), export_limit_mw=mw / 4)
    typed = at("project_economics", capacity_mw=mw / 2, capex_per_mw=1.3e6)
    assert any("It was not brought to another size" in c for c in typed["cautions"])
    small = series(tmp_path / "smaller.csv", (20 + 20 * np.sin(np.arange(YEAR) / 7.0)) * mw / 90.0)                # somebody's own hours, of a farm half as large
    assert "never passes" in at("collector_network", generation=str(small))["cautions"][0]
    # the energy that the tools work with is the record's, whatever the hours do
    assert at("grid_connection", length_km=9.0)["data"]["connections"] and record.into_the_cables(lay) > lay["p50_gwh"]
