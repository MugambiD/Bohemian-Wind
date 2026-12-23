"""The page on flow models says what the kept result files say, and the score is worked out as the page tells."""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "public_benchmarks"))
pd = pytest.importorskip("pandas")
import flow_on_farms as ff  # noqa: E402

RESULTS, PAGE = ROOT / "tools" / "public_benchmarks" / "results", (ROOT / "docs" / "validation" / "flow-models.md").read_text(encoding="utf-8")


def test_the_score_of_a_perfect_and_of_an_empty_model():
    rows = [{"direction": a, "turbine": t, "records": 100, "free": 3, "measured": m, "right": m, "unchanged": 1.0} for a in (0.0, 10.0) for t, m in zip("ABC", (0.9, 1.0, 1.1))]
    s = ff.score(pd.DataFrame(rows), ["unchanged", "right"])
    assert s.loc["right", "rms_pct"] == pytest.approx(0) and s.loc["right", "r"] == pytest.approx(1)
    assert s.loc["unchanged", "rms_pct"] == pytest.approx(100 * np.sqrt(0.02 / 3))


def test_a_direction_between_two_sectors_takes_both_and_wraps_at_north():
    centres, table = np.arange(12) * 30.0, np.arange(12.0)[:, None]
    assert ff.at(table, centres, 45.0)[0] == pytest.approx(1.5) and ff.at(table, centres, 345.0)[0] == pytest.approx(5.5)


@pytest.mark.parametrize("name, column", [("flow_hill_of_towie_2018", 1), ("flow_penmanshiel_2018", 2), ("flow_kelmarsh_2019", 3)])
def test_the_page_holds_what_the_result_files_give(name, column):
    d = pd.read_csv(RESULTS / f"{name}.csv")
    keys = [k for k in ff.NAMES if k in d and k != "unchanged"]
    shear = d["unchanged"] if "unchanged" in d else 1.0                     # Kelmarsh's towers differ in height
    s = ff.score(d.assign(unchanged=shear), ["unchanged", *keys])
    table = PAGE.split("| Error, % of wind speed |")[1].split("\n\n")[0]
    label = {"unchanged": "No difference between turbines", "linear": "Linear (the default)", "linear_wide": "Linear, wide terrain", "roughness": "Linear with a roughness map",
             "atlas": "Global Wind Atlas pattern", "windninja": "WindNinja"}
    for k in s.index:
        row = next(ln for ln in table.splitlines() if ln.startswith(f"| {label[k]} |"))
        assert float(row.split("|")[column + 1].strip().strip("*")) == pytest.approx(s.loc[k, "rms_pct"], abs=0.011), (name, k)


def test_the_pairs_table_is_the_mean_of_the_kept_predictions():
    rows = [r for r in csv.DictReader(open(RESULTS / "flow_mast_pairs.csv", encoding="utf-8")) if r["directions"] == "turned back" or r["from"] in ("kagbeni", "tangbe")]
    table = PAGE.split("| Mean absolute error over ten predictions |")[1].split("\n\n")[0]
    for key, label in (("unchanged", "Carried across unchanged"), ("linear", "Linear (the default)"), ("roughness", "Linear with a roughness map"), ("atlas", "Global Wind Atlas pattern"), ("windninja", "WindNinja")):
        mine = [r for r in rows if r["model"] == key]
        assert len(mine) == 10
        cells = [c.strip().strip("*") for c in next(ln for ln in table.splitlines() if ln.startswith(f"| {label} |")).split("|")[2:4]]
        for c, col in zip(cells, ("mean_pct", "cube_pct")):
            assert float(c) == pytest.approx(np.mean([abs(float(r[col])) for r in mine]), abs=0.051)
