"""A single logger file is enough wherever logger files are asked for, and one doubtful record gives one sentence."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

import test_height_every_format as mast  # noqa: E402

from bohemian_wind import intake, toolbox  # noqa: E402
from bohemian_wind.loggers import toa5_mast as tm  # noqa: E402
from bohemian_wind.points import Sensor  # noqa: E402

quiet = lambda *_: None  # noqa: E731
JS = (Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static" / "app.js").read_text(encoding="utf-8")


@pytest.mark.parametrize("write", [mast.write_toa5, mast.write_sympro, mast.write_nomad2])
def test_one_file_is_accepted_where_a_folder_is(tmp_path, write):
    (tmp_path / "data").mkdir()
    write(tmp_path / "data")
    f = sorted(tmp_path.joinpath("data").iterdir())[0]
    whole = intake.run_checks(f, tmp_path / "out", log=quiet)
    assert whole["climate"] and "warnings" not in whole
    given = toolbox.get("mast").params[0]
    assert given.or_file and toolbox.coerce(toolbox.get("mast"), {"data": str(f)})["data"] == str(f.resolve())
    with pytest.raises(toolbox.ToolError, match="neither a folder nor a file"):
        toolbox.coerce(toolbox.get("mast"), {"data": str(tmp_path / "nothing")})
    with pytest.raises(toolbox.ToolError, match="the folder was not found"):
        toolbox.coerce(toolbox.get("wake_study"), {"project": str(f)})


def test_choose_file_opens_a_window_that_shows_files():
    assert """[data-toolform] [data-pick="file"]""" in JS and "Choose folder" in JS and "p.or_file" in JS


def test_one_record_of_eleven_sensors_is_one_warning_with_its_real_reason():
    t = pd.date_range("2018-05-12 20:00", periods=12, freq="10min")
    at = t[5]
    data, sensors, valid = pd.DataFrame(index=t), [], {}
    for i in range(11):
        s = Sensor(i + 1, "wind_speed", "anem", 80.0 - i, "N", "m/s", {"Avg": f"S{i}_Avg", "Std": f"S{i}_Std"}, name=f"Cup {i + 1}")
        data[f"S{i}_Avg"], data[f"S{i}_Std"] = 7.0, 0.7
        data.loc[at, f"S{i}_Std"] = np.nan
        sensors.append(s)
        valid[s.label] = pd.Series(True, index=t)
    said = [{"column": f"a{i}", "reason": why, "sensor": f"S{i}", "times": pd.DatetimeIndex([at])} for i in range(11) for why in ("erroneous - all zeros", "missing data")]
    infos, qcr = [{"remarks": said}], {"valid": valid}
    _, layers = tm.campaign_layers(infos, sensors, data, qcr)
    got = tm.campaign_findings(infos, sensors, data, qcr, layers)
    assert len(got) == 1
    assert got[0].startswith("11 sensors (Cup 1, Cup 2, Cup 3, Cup 4 and 7 more): the campaign marked one record (erroneous - all zeros; missing data), 12 May 2018 20:50.")
    assert got[0].endswith("Only the standard deviation is missing in the file; the means are there and used.")
    data["S0_Std"] = 0.7                                                # one cup has everything: it is told apart
    got = tm.campaign_findings(infos, sensors, data, qcr, layers)
    assert len(got) == 2 and "Cup 1: the campaign marked one record" in got[0] and "found nothing wrong with. It is used" in got[0]
