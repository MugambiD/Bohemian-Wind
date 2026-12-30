"""Whatever logger a mast has, every tool that measures takes its project.

Found on 30 December 2026 on a real mast with NRG's original .rld files: the mast data check read them well, and then the long-term
methods, the gaps, the cross-check between masts and the sensor tools refused the project, because the check left its records under
another name and in another shape than for any other logger.

One invented mast is written in each format that the program reads (test_height_every_format), and its project goes through every
tool of "Measurement analysis and monitoring".

Run: python -m pytest tests/test_every_logger_through_the_measure_tools.py -q"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import test_height_every_format as every  # noqa: E402

from bohemian_wind import checked, modules, toolbox, workflows  # noqa: E402
from bohemian_wind.flow import masts  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.toolbox import mcp_compare  # noqa: E402

quiet = lambda *_: None  # noqa: E731
LOGGERS = [k for k in every.FORMATS if "summary" not in k and "LiDAR" not in k]      # monthly summaries hold no records
WHOLE = ("NRG SymphoniePRO", "Campbell TOA5")                                        # through every tool; the others through those that read the records
RECORDS = ("instrument_diagnostics", "gap_filling")


def reference(folder: Path) -> Path:
    """Three years of an invented reanalysis that knows the mast's windy March and April."""
    t = pd.date_range("2019-01-01", "2021-12-31 23:00", freq="h")
    rng = np.random.default_rng(5)
    v = np.where(np.isin(t.month, (3, 4)), 8.0, 5.6) + 1.2 * np.sin(np.arange(len(t)) / 50.0) + rng.normal(0, 0.5, len(t))
    f = folder / "Invented reanalysis.csv"
    pd.DataFrame({"time": t.strftime("%Y-%m-%d %H:%M"), "wind_speed_100m": np.clip(v, 0.2, None).round(2),
                  "wind_direction_100m": ((200 + 40 * np.sin(np.arange(len(t)) / 50.0)) % 360).round(0)}).to_csv(f, index=False)
    return f


def project_of(name: str, tmp_path: Path) -> Project:
    if name.endswith("coded columns"):
        pytest.importorskip("openpyxl")
    data = tmp_path / "the mast's files"
    data.mkdir()
    every.FORMATS[name](data)
    p = Project.create(tmp_path / "project", f"Mast of {name}", -1.30, 36.80, 1700)
    p.update("data", {"folder": str(data)})
    p.run("data", log=quiet)
    return p


def long_term(p: Project, tmp_path: Path) -> None:
    """The long-term methods read the project's records. Four months are too few to test a method on, and the tool says that, not that there are none."""
    given = {**workflows.prefill(p, "mcp_compare"), "height_m": 60}
    f, _site = mcp_compare._mast_file({k: v for k, v in given.items() if k != "timeseries"})
    ws, wd, h = mcp_compare._mast_table(f, 60)
    assert h == 60 and ws.notna().sum() > 10_000 and wd.notna().sum() > 10_000
    with pytest.raises(toolbox.ToolError, match=r"share 12\d days\. That is too few to test any way on time it has not seen"):
        toolbox.run("mcp_compare", {**given, "reference_1": str(reference(tmp_path))}, out=p.folder / "tools" / "mcp_compare_1", log=quiet)


@pytest.mark.parametrize("name", LOGGERS)
def test_the_project_of_every_logger_goes_through_the_measure_tools(tmp_path, name):
    p = project_of(name, tmp_path)
    run = p.folder / p.result("data")["run_dir"]
    assert (run / checked.NAME).is_file(), sorted(f.name for f in run.iterdir())
    got = checked.read(run / checked.NAME)
    assert {"ws_80m", "ws_60m", "sd_80m", "sd_60m"} <= set(got.columns) and any(c.startswith("wd_") for c in got.columns) and any(c.startswith("valid_") for c in got.columns)
    assert abs(pd.to_numeric(got["ws_60m"]).mean() - every.mast()[1][60].mean()) < 0.1

    offered = [i["key"][5:] for m in modules.listing() if m["key"] == "measurement" for i in m["items"] if i["key"].startswith("tool:")]
    assert {*RECORDS, "mcp_compare", "sensor_health", "mast", "wind_profiles", "sensor_uncertainty", "instrument_watch"} <= set(offered)
    for key in offered if name in WHOLE else RECORDS:
        if key in ("data_rights", "mcp_compare"):                                   # the one reads no records, the other comes next
            continue
        rec = toolbox.run(key, workflows.prefill(p, key), out=p.folder / "tools" / f"{key}_1", log=quiet)
        assert rec["result"]["headline"], key
    long_term(p, tmp_path)
    # and the comparison of several masts takes the project's folder as one of them
    ws, wd, h = masts.series(p.folder, 60.0)
    assert h == 60.0 and ws.notna().sum() > 10_000 and wd.notna().sum() > 10_000


def test_a_run_from_before_is_read_in_the_same_shape(tmp_path):
    """A project whose mast was checked by 0.8.0-dev holds only the file with the logger's own channel names."""
    p = project_of("NRG SymphoniePRO", tmp_path)
    run = p.folder / p.result("data")["run_dir"]
    new = checked.read(run / checked.NAME).apply(pd.to_numeric)
    old = checked.read(run / checked.FLAGS).apply(pd.to_numeric)
    assert list(new.columns) == list(old.columns) and len(new) == len(old)
    off = (new - old).abs().max().dropna()                                    # the older file was rounded once already: one step of the last figure, no more
    assert (new.isna() == old.isna()).all().all() and all(v <= (0.1001 if c.startswith("wd_") else 0.0101) for c, v in off.items()), off.to_dict()
    (run / checked.NAME).unlink()
    assert checked.find(run).name == checked.FLAGS and checked.newest(p.folder) == checked.find(run)
    for key in RECORDS:
        assert toolbox.run(key, workflows.prefill(p, key), out=p.folder / "tools" / f"{key}_1", log=quiet)["result"]["headline"], key
    long_term(p, tmp_path)


def test_the_text_files_made_of_rld_files_are_found_in_the_project(tmp_path):
    """The sensor tools take the folder of .rld files that the project works from: the mast data check has converted them already."""
    raw = tmp_path / "TG mast (raw)"
    raw.mkdir()
    (raw / "000001_2021-03-01_00.00_000001.rld").write_bytes(b"not text")
    alone = tmp_path / "alone"
    with pytest.raises(toolbox.ToolError, match="Run Mast data on them in a project first"):
        toolbox.run("sensor_health", {"data": str(raw)}, out=alone / "tools" / "sensor_health_1", log=quiet)
    project = tmp_path / "project"
    from bohemian_wind.pipeline import safe_name  # noqa: PLC0415
    text = project / "converted" / safe_name(raw.name)
    text.mkdir(parents=True)
    every.write_sympro(text)
    said = []
    rec = toolbox.run("sensor_health", {"data": str(raw)}, out=project / "tools" / "sensor_health_1", log=said.append)
    assert rec["result"]["headline"] and any("text files that the mast data check made of the .rld files are read" in s for s in said)


def test_the_thermometer_is_known_by_every_loggers_name():
    names = ["Timestamp", "ws_80m", "TA_T_10_m", "TA2_T_77_m", "Ch15_T_77_m", "PA1_P_6_m", "Ch17_P_6_m", "RH1_RH_6_m", "Ch20_RH_6_m", "valid_Ch15_T_77_m"]
    assert checked.of_kind(names, "T") == ["TA_T_10_m", "TA2_T_77_m", "Ch15_T_77_m"]
    assert checked.of_kind(names, "P") == ["PA1_P_6_m", "Ch17_P_6_m"] and checked.of_kind(names, "RH") == ["RH1_RH_6_m", "Ch20_RH_6_m"]
    assert checked.column("T 77 m N (Ch15)") == "Ch15_T_77_m" and checked.column("TA2 T 77 m") == "TA2_T_77_m" and checked.column("WS 80 m NNE (2) (Ch7)") == "Ch7_WS_80_m"
