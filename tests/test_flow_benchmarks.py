"""The page on flow models says what the kept result files say, and the score is worked out as the page tells."""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "public_benchmarks"))
pd = pytest.importorskip("pandas")
import farm_energy  # noqa: E402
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
    label = {"unchanged": "No difference between turbines", "linear": "Linear (the default)", "linear_wide": "Linear, wide terrain", "roughness": "Linear with a roughness map", "trees": "The same, with tree heights",
             "atlas": "Global Wind Atlas pattern", "windninja": "WindNinja"}
    for k in s.index:
        row = next(ln for ln in table.splitlines() if ln.startswith(f"| {label[k]} |"))
        assert float(row.split("|")[column + 1].strip().strip("*")) == pytest.approx(s.loc[k, "rms_pct"], abs=0.011), (name, k)


def test_the_cfd_table_is_scored_on_the_same_measurements_as_the_others():
    both = []
    for name, n in (("flow_hill_of_towie_2018", 31), ("flow_penmanshiel_2018", 10)):
        q = pd.read_csv(RESULTS / f"{name}_cfd.csv")
        m = q.merge(pd.read_csv(RESULTS / f"{name}.csv"), on=["direction", "turbine"], suffixes=("", "_whole"))
        assert len(m) == len(q) == n and (m["measured"] == m["measured_whole"]).all() and (m["linear"] == m["linear_whole"]).all()
        assert q.groupby("direction")["cfd"].mean().to_numpy() == pytest.approx(1.0, abs=1e-4)
        both.append(q)
    q = pd.concat(both).assign(unchanged=1.0)
    table = PAGE.split("| Error, % of wind speed | Towie 240°")[1].split("\n\n")[0]
    for k, label in (("unchanged", "No difference between turbines"), ("linear", "Linear (the default)"), ("cfd", "CFD, 100 m cells")):
        cells = [float(c.strip().strip("*")) for c in next(ln for ln in table.splitlines() if ln.startswith(f"| {label} |")).split("|")[2:9]]
        asked = ["unchanged", k] if k != "unchanged" else [k]
        want = [ff.score(q[q.direction == a], asked).loc[k, "rms_pct"] for a in (240.0, 270.0, 210.0, 170.0, 250.0, 200.0)]
        assert cells == pytest.approx([*want, ff.score(q, asked).loc[k, "rms_pct"]], abs=0.011), k


def test_the_pairs_table_is_the_mean_of_the_kept_predictions():
    rows = [r for r in csv.DictReader(open(RESULTS / "flow_mast_pairs.csv", encoding="utf-8")) if r["directions"] == "turned back" or r["from"] in ("kagbeni", "tangbe")]
    table = PAGE.split("| Mean absolute error over ten predictions |")[1].split("\n\n")[0]
    for key, label in (("unchanged", "Carried across unchanged"), ("linear", "Linear (the default)"), ("roughness", "Linear with a roughness map"), ("atlas", "Global Wind Atlas pattern"), ("windninja", "WindNinja")):
        mine = [r for r in rows if r["model"] == key]
        assert len(mine) == 10
        cells = [c.strip().strip("*") for c in next(ln for ln in table.splitlines() if ln.startswith(f"| {label} |")).split("|")[2:4]]
        for c, col in zip(cells, ("mean_pct", "cube_pct")):
            assert float(c) == pytest.approx(np.mean([abs(float(r[col])) for r in mine]), abs=0.051)


@pytest.mark.parametrize("name, column", [("energy_penmanshiel_2018", 1), ("energy_hill_of_towie_2018", 2), ("energy_kelmarsh_2019", 3)])
def test_the_page_on_farm_energy_holds_what_the_result_files_give(name, column):
    page = (ROOT / "docs" / "validation" / "farm-energy.md").read_text(encoding="utf-8")
    s = farm_energy.summary(pd.read_csv(RESULTS / f"{name}.csv", index_col=0))
    table = page.split("| | Penmanshiel | Hill of Towie | Kelmarsh |")[1].split("\n\n")[0]
    for way, label in (("neither", "Neither model"), ("wind map", "Wind map alone"), ("wakes", "Wakes alone"), ("both", "**Both**"), ("both, roughness map", "Both, with a roughness map")):
        c = next(ln for ln in table.splitlines() if ln.startswith(f"| {label} |")).split("|")[column + 1].replace("\u2212", "-").strip().strip("*")
        total, mae = (float(v) for v in (c.split("%")[0], c.split("(")[1].split("%")[0]))
        assert total == pytest.approx(s.loc[way, "farm_total_pct"], abs=0.051) and mae == pytest.approx(s.loc[way, "turbine_mae_pct"], abs=0.051), (name, way)


def test_the_first_run_at_hill_of_towie_is_kept_and_told():
    page = (ROOT / "docs" / "validation" / "farm-energy.md").read_text(encoding="utf-8")
    s = farm_energy.summary(pd.read_csv(RESULTS / "energy_hill_of_towie_2018_first_run.csv", index_col=0))
    assert s.loc["both", "farm_total_pct"] == pytest.approx(-8.0, abs=0.051) and "gave \u22128.0 %" in page and "9.4 %" in page
