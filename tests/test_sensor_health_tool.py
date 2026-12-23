"""The sensor health tool on its own invented mast: the planted faults are named, nothing is changed, and the draft it writes
is refused by the mast analysis until a person signs it."""
import csv
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import mastdata, models, modules, toolbox  # noqa: E402

quiet = lambda *_: None  # noqa: E731


@pytest.fixture(scope="module")
def rec(tmp_path_factory):
    out = tmp_path_factory.mktemp("sensor health")
    return toolbox.run("sensor_health", {}, out=out, log=quiet, example=True), out


def test_the_planted_faults_are_found_and_nothing_else(rec):
    r = rec[0]["result"]
    look = [f for f in r["data"]["findings"] if f["level"] == "look"]
    assert [f["what"] for f in look] == ["V2 WS 80 m", "D1 WD 78 m", "D2 WD 58 m"]          # the cup that reads low, the dead band, the vane that turned
    (p,) = r["data"]["pairs"]
    (s,) = p["steps"]
    assert s["at"].startswith("2026-04-19") and s["size"] == pytest.approx(-2.53, abs=0.1) and p[p["who"][0]["who"]] == "V2 WS 80 m"
    assert {p["shadow"][k]["verdict"] for k in "ab"} == {"agrees with the boom"}
    assert "Nothing was changed" in r["headline"] and rec[0]["label"] == "Experimental" and rec[0]["models"] == {"measurement:sensor_health": "1"}
    assert models.get("measurement", "sensor_health").label == "Experimental" and modules.of("tool:sensor_health") == "measurement"


def test_the_files_are_there_and_the_draft_does_nothing_unsigned(rec, tmp_path):
    record, out = rec
    r = record["result"]
    assert all((out / f["file"]).is_file() for f in r["files"]) and all((out / i["file"]).is_file() for i in r["images"])
    rows = list(csv.DictReader(open(out / "ratio_by_direction.csv", encoding="utf-8")))
    assert len(rows) == 72 and {x["use"] for x in rows} >= {"a", "b", "either"}
    draft = out / "exclusions_draft.csv"
    data = record["inputs"]["data"]
    with pytest.raises(toolbox.ToolError, match="nobody has signed it"):
        toolbox.run("mast", {"data": data, "exclusions": str(draft)}, out=tmp_path / "a", log=quiet)
    signed = tmp_path / "signed.csv"
    signed.write_text("\n".join(ln[:-2] + ",A. Engineer," if ln.startswith("2026") else ln for ln in draft.read_text(encoding="utf-8").splitlines()) + "\n", encoding="utf-8")
    # looked at again with the signed lines applied: the step is no longer there, because the cup is set aside from that day
    m = mastdata.open_mast(data, tmp_path, log=quiet, exclusions=signed)
    from bohemian_wind import sensors
    h = sensors.health(m)
    assert not h["pairs"][0]["change"]["steps"] and not any("change" in v and v["change"]["steps"] for v in h["vanes"])


def test_what_it_cannot_read_is_refused_with_words(tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(toolbox.ToolError, match="No logger files were recognised"):
        toolbox.run("sensor_health", {"data": str(empty)}, out=tmp_path / "o", log=quiet)
    (empty / "wind_summary.json").write_text(json.dumps({"months": {}}), encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="Monthly summary tables hold no records"):
        toolbox.run("sensor_health", {"data": str(empty)}, out=tmp_path / "p", log=quiet)


def test_boom_directions_that_name_no_cup_are_refused(rec, tmp_path):
    with pytest.raises(toolbox.ToolError, match="The cups are: V1 WS 80 m"):
        toolbox.run("sensor_health", {"data": rec[0]["inputs"]["data"], "booms": "X9=10"}, out=tmp_path / "o", log=quiet)
