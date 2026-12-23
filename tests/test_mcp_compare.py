"""The comparison of long-term methods as a tool: from files or a project folder to a recommendation with its reasons, and nothing of a
project changed. Run: python -m pytest tests/test_mcp_compare.py -q"""
import json
import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from bohemian_wind import modules, toolbox  # noqa: E402
from bohemian_wind.longterm import references, testing  # noqa: E402
from bohemian_wind.toolbox import mcp_compare  # noqa: E402
from test_measure_correlate_predict import long_record  # noqa: E402


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(testing, "RESAMPLES", 6)
    monkeypatch.setattr(testing, "DRAWS", 3)


def quiet(m):
    return None


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    """An invented mast of one year, and three references of twelve: one good, one against the seasons, one with daily values."""
    d = tmp_path_factory.mktemp("mcp")
    ref, mast = long_record(years=(2013, 2024))
    year = mast.loc["2024"]
    season = 2.5 * np.cos(2 * np.pi * ref.index.dayofyear.to_numpy() / 365)
    run = d / "run"
    run.mkdir()
    pd.DataFrame({"Timestamp": year.index + pd.Timedelta(hours=3), "ws_80m": (year["ws"] + 1.5 * season[ref.index.year == 2024]).clip(lower=0).round(3), "ws_60m": 5.0,
                  "wd_78m": year["wd"].round(0) % 360}).to_csv(run / "timeseries_by_height.csv", index=False)
    (run / "climate.json").write_text(json.dumps({"site": {"name": "Invented", "lat": 45.0, "lon": 10.0, "elevation_m": 900.0}}))
    out = {"run": run}
    for name, ws in (("good", ref["ws"] + 1.5 * season + 3), ("against", (ref["ws"] - season).clip(lower=0.1))):
        out[name] = d / f"{name}.csv"
        pd.DataFrame({"time": ref.index, "wind_speed_100m": ws.clip(lower=0).round(3), "wind_direction_100m": ref["wd"].round(0) % 360}).to_csv(out[name], index=False)
    day = (ref["ws"] + 1.5 * season + 3).clip(lower=0).resample("D").mean()
    out["daily"] = d / "daily.csv"
    pd.DataFrame({"time": day.index, "wind_speed_100m": day.round(3)}).to_csv(out["daily"], index=False)
    return out


def test_the_example_runs_and_names_a_simple_way_with_its_reasons(tmp_path):
    rec = toolbox.run("mcp_compare", example=True, out=tmp_path / "o", log=quiet)
    r = rec["result"]
    d = r["data"]
    say = d["recommendation"]
    assert say["reference"] == "Invented reanalysis A" and say["method"] in ("monthly_index", "variance_ratio", "linear", "total_least_sq", "quantile_map")
    assert d["references"]["Invented reanalysis B"]["check"]["verdict"] == "uncertain" and d["between_references"][0]["step_after"] in range(2000, 2100)
    assert say["change_pct"] < -1 and 1.5 < say["uncertainty"]["total"] < 5                                 # a windy year, brought down
    assert any("is the simplest of them" in n for n in r["notes"]) and any("stays the monthly index" in n for n in r["notes"])
    s = pd.read_csv(tmp_path / "o" / "long_term_series.csv", parse_dates=["time_utc"])
    y0, y1 = d["long_term_years"]
    assert len(s) == len(pd.date_range(f"{y0}-01-01", f"{y1 + 1}-01-01", freq="h", inclusive="left")) and s["wind_speed_ms"].notna().all()
    by = s.groupby(s["time_utc"].dt.month)["wind_speed_ms"].mean().mean()
    assert by == pytest.approx(say["long_term_ms"], abs=0.01) and s["measured_ms"].notna().sum() > 8000 and s["direction_deg"].between(0, 360).all()
    for f in [x["file"] for x in r["files"]] + [x["file"] for x in r["images"]]:
        assert (tmp_path / "o" / f).stat().st_size > 200, f
    assert rec["models"]["longterm:linear"] == "1" and "longterm:learned" not in rec["models"] and "bankable" in rec["notice"]
    assert not re.search(r"\b(None|nan|NaN)\b", toolbox.text(rec))
    json.dumps(rec)


def few(*keys):
    return lambda names, learned=True, rejected=(): [("none", (names[0],))] + [(k, (n,)) for k in keys for n in names]


def test_a_run_folder_gives_records_and_position_and_a_reference_against_the_mast_is_never_carried(files, tmp_path, monkeypatch):
    monkeypatch.setattr(testing, "combinations", few("monthly_index", "variance_ratio", "linear", "matrix"))
    before = {p: p.read_bytes() for p in files["run"].iterdir()}
    base = {"project": str(files["run"]), "mast_utc_offset_h": 3}
    rec = toolbox.run("mcp_compare", {**base, "reference_1": str(files["against"])}, out=tmp_path / "a", log=quiet)
    r = rec["result"]
    d = r["data"]
    assert d["references"]["against"]["check"]["verdict"] == "rejected" and d["recommendation"]["method"] == "none" and d["series"]["method"] == "none"
    assert "No correction" in r["headline"] and any("runs against the mast" in c for c in r["cautions"]) and any("No reference is fit" in c for c in r["cautions"])
    kept = pd.read_csv(tmp_path / "a" / "references.csv").iloc[0]
    assert kept["verdict"] == "rejected" and kept["r_month"] < 0 and "runs against the mast" in kept["reasons"]          # its evidence is kept
    assert pd.read_csv(tmp_path / "a" / "methods.csv")["mean_error_pct"].notna().sum() == 5                             # and its tests
    with pytest.raises(toolbox.ToolError, match="No series can be written"):
        toolbox.run("mcp_compare", {**base, "reference_1": str(files["against"]), "method": "linear"}, out=tmp_path / "b", log=quiet)
    # beside a good one: the good one is carried, on the clock given, and the series can be written another way
    rec = toolbox.run("mcp_compare", {**base, "reference_1": str(files["against"]), "reference_2": str(files["good"]), "method": "matrix"}, out=tmp_path / "c", log=quiet)
    d = rec["result"]["data"]
    assert d["recommendation"]["reference"] in ("good", "none") and d["recommendation"]["uncertainty"]["reference"] in (0.0, 3.0)      # one reference left: 3 %
    assert d["series"] == {"method": "matrix", "reference": "good", "file": "long_term_series.csv"} and d["references"]["good"]["lag"]["lag_h"] == 0
    assert any("not with the way recommended" in n for n in rec["result"]["notes"]) or d["recommendation"]["method"] == "matrix"
    assert d["references"]["good"]["check"]["verdict"] != "rejected" and d["height_m"] == 80
    assert before == {p: p.read_bytes() for p in files["run"].iterdir()}                                                 # nothing in the folder was touched


def test_a_wrong_clock_is_reported_and_moved_only_when_asked(files, tmp_path, monkeypatch):
    monkeypatch.setattr(testing, "combinations", few("linear"))
    base = {"timeseries": str(files["run"] / "timeseries_by_height.csv"), "reference_1": str(files["good"])}
    rec = toolbox.run("mcp_compare", base, out=tmp_path / "a", log=quiet)                                                # the logger ran three hours ahead
    c = rec["result"]["cautions"]
    assert any("-3 hours" in x and "Nothing was moved" in x for x in c) and rec["result"]["data"]["references"]["good"]["moved_h"] == 0
    asked = toolbox.run("mcp_compare", {**base, "correct_lag": True}, out=tmp_path / "b", log=quiet)["result"]["data"]
    assert asked["references"]["good"]["moved_h"] == -3
    err = [next(r for r in d["tests"]["weeks"]["rows"] if r["method"] == "linear")["month_rmse_pct"] for d in (rec["result"]["data"], asked)]
    assert err[1] <= err[0] + 0.1


def test_a_clock_changed_on_the_way_is_called_out_and_put_right_when_told(files, tmp_path, monkeypatch):
    monkeypatch.setattr(testing, "combinations", few("linear"))
    m = pd.read_csv(files["run"] / "timeseries_by_height.csv", parse_dates=["Timestamp"])
    late = m["Timestamp"] >= "2024-07-01"
    m.loc[late, "Timestamp"] -= pd.Timedelta(hours=3)                                                                    # from then on the logger ran on UTC
    (tmp_path / "timeseries_by_height.csv").write_text(m.to_csv(index=False))
    base = {"timeseries": str(tmp_path / "timeseries_by_height.csv"), "reference_1": str(files["good"]), "mast_utc_offset_h": 3}
    r = toolbox.run("mcp_compare", base, out=tmp_path / "a", log=quiet)["result"]
    seen = r["data"]["clock"]["seen"]["change"]
    assert seen["after_h"] - seen["before_h"] == -3 and abs(pd.Timestamp(seen["last_day_before"]) - pd.Timestamp("2024-07-01")) < pd.Timedelta(days=8)
    assert any("clock seems to have been changed" in c and "Nothing was moved" in c for c in r["cautions"])
    told = toolbox.run("mcp_compare", {**base, "clock_change": "2024-06-30 21:00", "clock_after_h": 0}, out=tmp_path / "b", log=quiet)["result"]
    assert told["data"]["clock"]["seen"]["change"] is None and not any("clock" in c for c in told["cautions"])
    assert told["data"]["references"]["good"]["check"]["r_step"] > r["data"]["references"]["good"]["check"]["r_step"] + 0.01
    with pytest.raises(toolbox.ToolError, match="clock after the change"):
        toolbox.run("mcp_compare", {**base, "clock_change": "2024-06-30"}, out=tmp_path / "c", log=quiet)
    with pytest.raises(toolbox.ToolError, match="must be a date"):
        toolbox.run("mcp_compare", {**base, "clock_change": "in summer", "clock_after_h": 0}, out=tmp_path / "d", log=quiet)


def test_daily_values_and_a_download_when_asked(files, tmp_path, monkeypatch):
    monkeypatch.setattr(testing, "combinations", few("monthly_index", "linear", "matrix"))
    rec = toolbox.run("mcp_compare", {"project": str(files["run"]), "mast_utc_offset_h": 3, "reference_1": str(files["daily"])}, out=tmp_path / "a", log=quiet)
    d = rec["result"]["data"]
    assert d["step_h"] == 24 and d["references"]["daily"]["check"]["r_day"] > 0.9
    refused = {r["method"]: r["refused"] for r in d["tests"]["weeks"]["rows"]}
    assert "wind direction" in refused["matrix"] and refused["linear"] is None
    asked = []

    def fetch(lat, lon, first, last, dest, log):
        asked.append((lat, lon, first, last, str(dest)))
        r = references.read(files["good"])
        r.name, r.credit, r.licence = "MERRA-2 at 50 m (NASA POWER)", references.POWER_CREDIT, references.PUBLIC
        return r
    monkeypatch.setattr(mcp_compare.references, "fetch_power", fetch)
    monkeypatch.setattr(testing, "combinations", few("linear"))
    rec = toolbox.run("mcp_compare", {"project": str(files["run"]), "mast_utc_offset_h": 3, "download": True}, out=tmp_path / "b", log=quiet)
    assert asked[0][:2] == (45.0, 10.0) and asked[0][3] - asked[0][2] >= 19 and ".bohemian-wind" in asked[0][4]
    assert any("NASA Langley" in n for n in rec["result"]["notes"])


def test_what_is_missing_is_said_in_words(files, tmp_path):
    ts = str(files["run"] / "timeseries_by_height.csv")
    go = lambda **v: toolbox.run("mcp_compare", v, out=tmp_path / "x", log=quiet)  # noqa: E731
    with pytest.raises(toolbox.ToolError, match="cds.climate.copernicus.eu"):
        go(timeseries=ts)
    with pytest.raises(toolbox.ToolError, match="mast's time series"):
        go(reference_1=str(files["good"]))
    with pytest.raises(toolbox.ToolError, match="latitude and longitude"):
        (tmp_path / "alone").mkdir()
        (tmp_path / "alone" / "mast.csv").write_text(Path(ts).read_text())
        go(timeseries=str(tmp_path / "alone" / "mast.csv"), download=True)
    with pytest.raises(toolbox.ToolError, match="no wind speed at 100 m"):
        go(timeseries=ts, reference_1=str(files["good"]), height_m=100)
    old = pd.read_csv(files["good"])
    old[old["time"] < "2020"].to_csv(tmp_path / "old.csv", index=False)
    with pytest.raises(toolbox.ToolError, match="share no time.*old runs from 2013-01-01 to 2019-12-31"):
        go(timeseries=ts, reference_1=str(tmp_path / "old.csv"))
    short = pd.read_csv(ts).iloc[:24 * 40]
    short.to_csv(tmp_path / "timeseries_by_height.csv", index=False)
    with pytest.raises(toolbox.ToolError, match="share 40 days|share 41 days"):
        go(timeseries=str(tmp_path / "timeseries_by_height.csv"), reference_1=str(files["good"]))


def test_the_tool_stands_in_the_measurement_module():
    assert modules.of("tool:mcp_compare") == "measurement" and toolbox.get("mcp_compare").workspace == "Measure" and toolbox.get("mcp_compare").label == "Experimental"
