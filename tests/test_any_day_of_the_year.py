"""The program works on every day of the year. On 1 January 2027 the invented demonstration could not be made, and with it every tool that shows itself on it:
its reference has a daily part for the year that has begun, which comes four days late, and in the first days of January there was none."""
import json
from datetime import date

import numpy as np
import pandas as pd
import pytest

from bohemian_wind import demo, longterm


@pytest.fixture(scope="module")
def mast():
    t = pd.date_range("2025-11-01", "2026-12-31 23:50", freq="10min")
    return pd.DataFrame({"V1_80m_Avg": 7 + np.sin(np.arange(len(t)) / 900.0)}, index=t)


@pytest.mark.parametrize("today", [date(2027, 1, 1), date(2027, 1, 4), date(2027, 1, 5), date(2027, 1, 6), date(2027, 2, 1), date(2028, 2, 29), date(2027, 12, 31)])
def test_the_invented_reference_is_made_and_read(mast, today, tmp_path):
    monthly, daily = demo.reference(mast, today)
    days = daily["properties"]["parameter"]["WS50M"]
    assert len(days) == max(0, (today - date(today.year, 1, 1)).days - 3)
    for name, d in (("m.json", monthly), ("d.json", daily)):
        (tmp_path / name).write_text(json.dumps(d), encoding="utf-8")
    s = longterm.read_power(tmp_path / "m.json", tmp_path / "d.json")
    assert s.index[0] == pd.Period("2001-01", "M") and s.index[-1] >= pd.Period(f"{today.year - 1}-12", "M") and longterm.default_years(s)[1] == today.year - 1


def test_a_demonstration_made_on_new_years_day_runs(tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2027, 1, 1))
    for step in ("data", "longterm"):
        p.run(step, log=lambda *a: None)
    lt = p.result("longterm")
    assert p.status("longterm") == "done" and lt["months"] >= 12 and 0.9 < lt["factor"] < 1.1
