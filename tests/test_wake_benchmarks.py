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
