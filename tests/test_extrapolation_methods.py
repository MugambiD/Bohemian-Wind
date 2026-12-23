"""The comparison of ways to carry the wind upwards (tools/public_mast_tests/extrapolation_methods.py): its arithmetic on an
invented wind, its split of the masts, and the published page against the published figures."""
import csv
import re
import sys
from collections import Counter
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools" / "public_mast_tests"
sys.path[:0] = [str(ROOT), str(TOOLS)]
if not (TOOLS / "extrapolation_methods.py").is_file():
    pytest.skip("the tools folder is not beside the tests", allow_module_level=True)

import extrapolation_methods as em  # noqa: E402

ROWS = [{**r, "error_pct": float(r["error_pct"]), "cube_error_pct": float(r["cube_error_pct"])} for r in csv.DictReader(open(TOOLS / "extrapolation_methods.csv", encoding="utf-8"))]
KNOWN = {r["mast"]: r for r in csv.DictReader(open(TOOLS / "extrapolation.csv", encoding="utf-8"))}
PAGE = (ROOT / "docs" / "validation" / "extrapolation-methods.md").read_text(encoding="utf-8")


def test_every_mast_is_there_in_its_group_and_the_present_way_gives_the_published_figure():
    assert {r["mast"] for r in ROWS} == set(KNOWN) and Counter(r["method"] for r in ROWS) == {k: 47 for k in em.pf.METHODS}
    for r in ROWS:
        assert r["group"] == em.group_of(KNOWN[r["mast"]]["sha256"])
        if r["method"] == "present":
            assert r["error_pct"] == pytest.approx(float(KNOWN[r["mast"]]["error_pct"]), abs=0.002), r["mast"]
    assert Counter(r["group"] for r in ROWS if r["method"] == "present") == {"hold-out": 26, "development": 21}


def test_the_page_says_what_the_figures_say():
    dev, held = ([r for r in ROWS if r["group"] == g] for g in ("development", "hold-out"))
    d, h, every, cube = em.table(dev), em.table(held), em.table(ROWS), em.table(held, "cube_error_pct")
    said = re.findall(r"^\| \**([^|*]+?)\**(?: \(\*\*the candidate\*\*\))? \| \**([\d.]+)\** \| \**([\d.]+)\** \| ([\d.]+) \| ([+-][\d.]+) \| ([\d.]+) \| (\d+) \| ([\d.]+) \| ([\d.]+) \|$", PAGE, re.M)
    assert len(said) == 13
    for k, (_, a, b, c, bias, rms, n, most, cu) in zip(em.pf.METHODS, said):
        got = [d.loc[k, "mean absolute error"], h.loc[k, "mean absolute error"], every.loc[k, "mean absolute error"], every.loc[k, "bias"], every.loc[k, "root mean square"],
               every.loc[k, "within 2 %"], every.loc[k, "largest"], cube.loc[k, "mean absolute error"]]
        for x, y, tol in zip(got, (a, b, c, bias, rms, n, most, cu), (0.006, 0.006, 0.006, 0.006, 0.006, 0, 0.06, 0.06)):
            assert abs(x - float(y)) <= tol, (k, x, y)
    # the candidate is the best of the development group, and it does not beat the present way on the masts held out
    assert d["mean absolute error"].idxmin() == "fit"
    gain, low, high, better, n = em.against(held, "fit")
    assert (round(gain, 2), better, n) == (0.10, 10, 26) and low < 0 < high and "**No.**" in PAGE


def test_the_score_and_the_interval_by_hand():
    i = pd.date_range("2025-01-01", periods=20000, freq="10min")
    u = pd.Series(8 + 3 * np.sin(np.arange(len(i)) / 50.0), index=i)
    f = pd.DataFrame({h: u * (h / 60.0) ** 0.2 for h in (20.0, 40.0, 60.0)})
    seen = u * (80 / 60) ** 0.2 * 1.02
    seen.iloc[:500] = np.nan
    got, n, m = em.score(f, seen, 80.0, None)
    assert n == 19500 and m == pytest.approx(float(seen.mean()))
    assert got["present"][0] == pytest.approx(100 * (1 / 1.02 - 1)) and got["present"][1] == pytest.approx(100 * (1 / 1.02 ** 3 - 1)) and "sector" not in got      # no vane, no sectors
    rows = [{"mast": str(k), "method": m, "error_pct": e} for k in range(30) for m, e in (("present", 1.0), ("x", -0.5))]
    assert em.against(rows, "x") == (-0.5, -0.5, -0.5, 30, 30)
