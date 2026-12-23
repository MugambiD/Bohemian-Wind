"""The page on wake models says what the kept result files say."""
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
RESULTS, PAGE = ROOT / "tools" / "public_benchmarks" / "results", (ROOT / "docs" / "validation" / "wakes-operating-farms.md").read_text(encoding="utf-8")


def scored(name: str) -> pd.DataFrame:
    d = pd.read_csv(RESULTS / f"{name}.csv")
    return d[d["used_to_turn"] == "no"]


def mae(d: pd.DataFrame, column: str | None) -> pd.Series:
    """One figure a sector: the mean over its speed bins."""
    return (d["measured_ratio"] - (d[column] if column else 1.0)).abs().groupby([d["up"], d["down"]]).mean()


def cells(start: str, label: str) -> list:
    table = PAGE.split(start)[1].split("\n\n")[0]
    return [c.strip().strip("*") for c in next(ln for ln in table.splitlines() if ln.startswith(f"| {label} |")).split("|")[2:-1]]


@pytest.mark.parametrize("name, column", [("kelmarsh_2019", 0), ("penmanshiel_2018", 1), ("hill_of_towie_2018", 2)])
def test_the_table_with_the_wind_map_is_that_of_the_files(name, column):
    d, start = scored(f"wakes_with_map_{name}"), "| Mean absolute error of the power ratio |"
    both = "linear map, niayifar"
    for label, key in (("Neither", None), ("Wakes alone", "niayifar"), ("Wind map alone", "linear map"), ("**Wind map and wakes, the defaults**", both)):
        assert float(cells(start, label)[column]) == pytest.approx(mae(d, key).mean(), abs=6e-4), (name, label)
    assert float(cells(start, "Bias of both")[column].replace("−", "-")) == pytest.approx((d[both] - d["measured_ratio"]).mean(), abs=6e-4)
    better = mae(d, both) < mae(d, "linear map")
    assert cells(start, "Both closer than the map alone")[column] == f"{better.sum()} of {len(better)} ({100 * better.mean():.0f} %)"


@pytest.mark.parametrize("name", ["kelmarsh_2019", "penmanshiel_2018"])
def test_adding_the_map_did_not_move_the_wakes_alone(name):
    a, b = pd.read_csv(RESULTS / f"wakes_{name}.csv"), pd.read_csv(RESULTS / f"wakes_with_map_{name}.csv")
    assert (a["measured_ratio"] == b["measured_ratio"]).all() and (a["niayifar"] == b["niayifar"]).all()


@pytest.mark.parametrize("name, row, column", [("kelmarsh_2019", "Niayifar and Porté-Agel (the default)", 0), ("penmanshiel_2018", "Niayifar and Porté-Agel (the default)", 2)])
def test_the_first_table_is_that_of_the_files(name, row, column):
    d = scored(f"wakes_{name}")
    assert float(cells("| **Model** |", row)[column]) == pytest.approx(mae(d, "niayifar").mean(), abs=6e-4)


AIR = ("kelmarsh_2019", "penmanshiel_2018", "hill_of_towie_2018")


def air(name: str) -> pd.DataFrame:
    return pd.read_csv(RESULTS / f"wakes_air_{name}.csv")


@pytest.mark.parametrize("column, name", enumerate(AIR))
def test_the_tables_on_calm_and_turbulent_air_are_those_of_the_files(column, name):
    d, one, two = air(name), "| Calm half against turbulent half |", "| All records together |"
    number = lambda start, label: float(cells(start, label)[column].replace("−", "-").replace(" %", ""))  # noqa: E731
    assert number(one, "*D* measured") == pytest.approx(d.d_measured.mean(), abs=6e-4)
    assert number(one, "*D* of the default model") == pytest.approx(d.d_model.mean(), abs=6e-4)
    assert number(one, "Mean absolute error of *D*") == pytest.approx((d.d_model - d.d_measured).abs().mean(), abs=6e-4)
    assert number(one, "The same with one turbulence for both halves") == pytest.approx((d.d_one_turbulence - d.d_measured).abs().mean(), abs=6e-4)
    assert number(one, "Sectors with *D* above zero") == pytest.approx(100 * (d.d_measured > 0).mean(), abs=0.6)
    for way, words in (("one", "one turbulence"), ("own", "each record its own")):
        e = d[f"ratio_{way}_turbulence"] - d.ratio_measured
        assert number(two, f"Mean absolute error, {words}") == pytest.approx(e.abs().mean(), abs=1e-3)
        assert number(two, f"Bias, {words}") == pytest.approx(e.mean(), abs=1e-3)


def test_the_marks_on_calm_and_turbulent_air_are_told_as_they_fell():
    d = pd.concat([air(n) for n in AIR])
    assert len(d) == 149 and "in 76 % of the 149 sectors" in PAGE and round(100 * (d.d_measured > 0).mean()) == 76
    of_d = 1 - (d.d_model - d.d_measured).abs().mean() / (d.d_one_turbulence - d.d_measured).abs().mean()
    whole = 1 - (d.ratio_own_turbulence - d.ratio_measured).abs().mean() / (d.ratio_one_turbulence - d.ratio_measured).abs().mean()
    assert round(100 * of_d) == 29 and "is 29 % smaller" in PAGE and round(100 * whole) == 2 and "The error is 2 % smaller" in PAGE


def test_the_calculation_on_the_masts_is_told_as_the_file_has_it():
    d = pd.read_csv(ROOT / "tools" / "public_mast_tests" / "wake_turbulence.csv")
    more = d.wake_loss_own_pct - d.wake_loss_one_pct
    assert (len(d), round(more.mean(), 1), round(more.min(), 1), round(more.max(), 1)) == (46, 0.9, 0.2, 2.3) and (more > 0).all()
    assert round(more[d.country == "Zambia"].mean(), 1) == 1.5
    assert "46 public masts" in PAGE and "0.9 points" in PAGE and "from 0.2 to 2.3" in PAGE and "Zambia, 1.5 on average" in PAGE
