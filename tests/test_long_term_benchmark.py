"""The page on long-term methods quotes the published table and nothing else, and the table holds what the protocol promised.
Run: python -m pytest tests/test_long_term_benchmark.py -q"""
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "tools" / "public_mast_tests"))

import long_term_methods as lm  # noqa: E402
from bohemian_wind.longterm import mcp  # noqa: E402

PAGE = (REPO / "docs" / "validation" / "long-term-methods.md").read_text(encoding="utf-8")
FIRST, SECOND = "one clock", "clock may change"


@pytest.fixture(scope="module")
def rows():
    return pd.read_csv(REPO / "tools" / "public_mast_tests" / "long_term_methods.csv", keep_default_na=False)


def test_both_runs_hold_every_mast_method_and_reference_with_the_refusals(rows):
    assert set(rows["run"]) == {FIRST, SECOND} and not set(lm.DEVELOPMENT) & set(lm.HOLD_OUT)
    for run in (FIRST, SECOND):
        f = rows[rows["run"] == run]
        assert set(f["mast"]) == set(lm.DEVELOPMENT + lm.HOLD_OUT) and set(f.loc[f["group"] == "hold-out", "mast"]) == set(lm.HOLD_OUT)
        for m in mcp.METHODS:
            assert (f["method"] == m).any(), m
        empty = f[f["mean_error_pct"] == ""]
        assert len(empty) and empty["note"].str.startswith("refused").all()                # what has no figure says why
        assert (f["calendar_months"].astype(int) >= 10).all()
    steady = rows[rows["mast"].str.startswith("zambia")].drop(columns="run")               # no clock to mend there: the two runs are one
    a, b = (steady[rows.loc[steady.index, "run"] == r].reset_index(drop=True) for r in (FIRST, SECOND))
    assert a.equals(b)


def test_every_figure_of_the_result_tables_is_the_tables(rows):
    first = rows[rows["test"] == "first year learned"]
    for run, group in ((FIRST, "hold-out"), (SECOND, "hold-out"), (SECOND, "all")):
        f = first[(first["run"] == run) & ((first["group"] == group) | (group == "all"))]
        cube = lm.summary(f, "cube_error_pct").set_index(["method", "reference"])["mae"]
        for x in lm.summary(f).itertuples():
            shown = f"| {x.mae:.2f} | {x.bias:+.2f} | {x.worst:,.1f} |"
            line = next((ln for ln in PAGE.splitlines() if shown in ln and ln.rstrip().endswith(f"{cube[(x.method, x.reference)]:,.2f} |")), None)
            assert line, (run, group, x.method, x.reference, shown)
            assert x.method == "none" or f"{x.to_none:+.2f} ({x.none_low:+.2f} to {x.none_high:+.2f}) | {x.to_none_word} |" in line


def test_the_answer_on_the_page_is_the_one_the_table_gives(rows):
    """The pass mark for a new default, applied to the ten masts kept back: better than no correction and than the index as shipped."""
    first = rows[rows["test"] == "first year learned"]
    for run in (FIRST, SECOND):
        s = lm.summary(first[(first["run"] == run) & (first["group"] == "hold-out")])
        passed = s[(s["to_none_word"] == "better") & (s["to_shipped_word"] == "better")]
        assert not len(passed), passed
    assert "**No method earned the default's place.**" in PAGE and "**It is not told apart from either.**" in PAGE
    f = first[(first["run"] == FIRST) & (first["group"] == "hold-out")]
    error = lambda m, ref: f[(f["method"] == m) & (f["reference"] == ref)].set_index("mast")["mean_error_pct"].astype(float).sort_index().to_numpy()  # noqa: E731
    for ref in ("MERRA-2", "ERA5"):                                                         # the rule for a loose reference held on masts it was not set on
        d = lm.difference(error("index as shipped", ref), error("monthly_index", ref))
        assert lm.word(d) == "better" and f"from {np.abs(error('monthly_index', ref)).mean():.2f} to {np.abs(error('index as shipped', ref)).mean():.2f} %" in PAGE


def test_the_page_carries_its_notice_and_its_sources():
    assert "[COMPLIANCE]" in PAGE and "No independent reviewer has checked it" in PAGE
    for credit in ("ENERGYDATA.info", "NASA Langley Research Center POWER Project", "Copernicus Climate Change Service", "Open-Meteo"):
        assert credit in PAGE
    assert not re.search(r"\b(None|nan)\b", PAGE)
