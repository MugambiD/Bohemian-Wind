"""The toolbox (every tool on its own, from the screen, the command line and an assistant) and the model catalogue.
Run: python -m pytest tests/test_toolbox.py -q"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import mcp, models, toolbox  # noqa: E402


def test_the_catalogue_names_every_model_with_licence_label_and_one_default_a_family():
    rows = models.catalogue()
    fams = {r["family"] for r in rows}
    assert {"flow", "wake", "noise", "flicker", "longterm"} <= fams
    for r in rows:
        assert r["licence"] and r["method"] and r["assumptions"] and r["label"] in models.LABELS, r["key"]
    for fam in ("flow", "wake", "noise", "flicker", "longterm"):
        assert sum(r["default"] for r in rows if r["family"] == fam) == 1
    assert models.default("flow") == "linear" and models.default("wake") == "niayifar"
    # a model that is added never takes the default's place, and comes with a known label
    with pytest.raises(models.ModelError, match="never replaces"):
        models.register(models.Model("other", "flow", "n", "m", "i", "a", "c", "MIT", "s", default=True))
    with pytest.raises(models.ModelError, match="label"):
        models.register(models.Model("other", "flow", "n", "m", "i", "a", "c", "MIT", "s", label="Certified"))
    # the four levels: nothing counts as validated or recommended without its conditions, or as verified without its evidence
    assert models.LABELS == ("Experimental", "Calculation-verified", "Measurement-validated", "Recommended")
    assert not [r["key"] for r in rows if r["label"] in models.NEEDS_CONDITIONS]          # none has a measurement test on public record
    assert all(r["evidence"] and r["evidence_ref"] for r in rows if r["label"] != "Experimental")
    assert models.get("flow", "linear").label == "Experimental" and models.get("noise", "iso9613").label == "Calculation-verified"
    with pytest.raises(models.ModelError, match="which application"):
        models.register(models.Model("v", "flow", "n", "m", "i", "a", "c", "MIT", "s", label="Measurement-validated", evidence="e", evidence_ref="r"))
    with pytest.raises(models.ModelError, match="naming its evidence"):
        models.register(models.Model("c", "flow", "n", "m", "i", "a", "c", "MIT", "s", label="Calculation-verified"))
    assert "linear" in models.text() and models.main(["wake"]) == 0


def test_inputs_are_checked_before_a_tool_runs(tmp_path):
    t = toolbox.get("noise")
    with pytest.raises(toolbox.ToolError, match="Turbine positions is needed"):
        toolbox.coerce(t, {})
    f = tmp_path / "t.csv"
    f.write_text("name,latitude,longitude\nT1,-5,35\n")
    with pytest.raises(toolbox.ToolError, match="Hub height must be between 10 and 300 m, not 900"):
        toolbox.coerce(t, {"turbines": str(f), "homes": str(f), "hub_m": 900})
    with pytest.raises(toolbox.ToolError, match="no input called"):
        toolbox.coerce(t, {"turbines": str(f), "homes": str(f), "hubheight": 100})
    got = toolbox.coerce(t, {"turbines": str(f), "homes": str(f), "hub_m": "100,5", "terrain": "flat", "map": "no"})
    assert got["hub_m"] == 100.5 and got["limit_dba"] == 45.0 and got["map"] is False and got["terrain_corrections"] is False
    with pytest.raises(toolbox.ToolError, match="Unknown tool"):
        toolbox.get("nothing")


def _homes(tmp_path, metres):
    """One turbine and homes due west of it on flat ground."""
    t = tmp_path / "turbines.csv"
    t.write_text("name,latitude,longitude\nT01,0.0,36.0\n")
    h = tmp_path / "homes.csv"
    h.write_text("name,latitude,longitude\n" + "".join(f"H{int(d)},0.0,{36.0 - d / 111_319.49:.7f}\n" for d in metres))
    return {"turbines": str(t), "homes": str(h), "terrain": "flat", "map": False}


def test_noise_alone_puts_a_home_just_below_at_and_just_above_the_limit(tmp_path):
    from bohemian_wind.environment import noise
    import numpy as np
    hub, lw = 100.0, 104.0
    # the distance at which one turbine gives exactly 40 dB(A) on flat ground, by bisection on the program's own formula
    def lvl(d):
        dp = float(np.hypot(d, hub - noise.RECEIVER_HEIGHT))
        return float(noise.level(lw, dp, d, hub, noise.RECEIVER_HEIGHT, (hub + noise.RECEIVER_HEIGHT) / 2))
    lo, hi = 100.0, 5000.0
    for _ in range(60):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if lvl(mid) > 40.0 else (lo, mid)
    d40 = (lo + hi) / 2
    rec = toolbox.run("noise", {**_homes(tmp_path, [d40 - 25, d40, d40 + 25]), "hub_m": hub, "sound_power_dba": lw, "limit_dba": 40.0},
                      out=tmp_path / "out")
    homes = {h["name"]: h for h in rec["result"]["data"]["homes"]}
    near, at, far = homes[f"H{int(d40 - 25)}"], homes[f"H{int(d40)}"], homes[f"H{int(d40 + 25)}"]
    assert near["over_limit"] and not far["over_limit"]
    assert abs(at["level_dba_precise"] - 40.0) < 0.02 and near["level_dba_precise"] > 40.0 > far["level_dba_precise"]
    assert rec["result"]["data"]["over_limit"] in (1, 2)
    assert (tmp_path / "out" / "noise_at_homes.csv").is_file()
    saved = json.loads((tmp_path / "out" / "run.json").read_text())
    assert saved["inputs"]["limit_dba"] == 40.0 and len(saved["input_files"]["turbines"]["sha256"]) == 64
    assert saved["versions"]["bohemian_wind"] and "bankable" in saved["notice"] and saved["models"] == {"noise:iso9613": "1"}


def test_flicker_alone_sees_the_home_in_the_shadow_and_not_the_one_out_of_reach(tmp_path):
    rec = toolbox.run("flicker", {**_homes(tmp_path, [400, 4000]), "hub_m": 100, "rotor_m": 120, "year": 2027}, out=tmp_path / "o")
    homes = {h["name"]: h for h in rec["result"]["data"]["homes"]}
    assert homes["H400"]["hours_per_year"] > 30 and homes["H400"]["over_limit"]
    assert homes["H4000"]["hours_per_year"] == 0 and not homes["H4000"]["over_limit"]
    # the limit decides the verdict: just under the home's hours it is over, just above it is not
    h = homes["H400"]["hours_per_year"]
    for limit, over in ((h - 1, True), (h + 1, False)):
        r = toolbox.run("flicker", {**_homes(tmp_path, [400]), "hub_m": 100, "rotor_m": 120, "year": 2027,
                                    "limit_hours_year": limit, "limit_min_day": 600}, out=tmp_path / f"o{over}")
        assert r["result"]["data"]["homes"][0]["over_limit"] is over


def test_the_mast_tool_finds_the_planted_faults_without_a_project(tmp_path):
    rec = toolbox.run("mast", {}, out=tmp_path / "m", example=True)
    r = rec["result"]
    found = " ".join(r["findings"])
    assert "No data from" in found and "3.0 days" in found                       # three days with no records
    assert "WD 58 m: dead or fixed" in found and "WS 40 m: dead or fixed" in found   # the stuck vane and the dead cup
    assert "outside the physical limits" in found and "WS 80 m (1)" in found and "WS 60 m (1)" in found   # gust and deviation
    d = r["data"]
    assert d["top_height_m"] == 80.0 and d["momm_ws"] and abs(d["momm_ws"] - d["mean_ws"]) < 0.2      # the example ends with the last whole month: two months are in it twice, others each time
    assert [t["k"] for t in r["tiles"][:2]] == ["Mean wind speed", "Mean of monthly means"]
    assert all((tmp_path / "m" / f["file"]).is_file() for f in r["files"]) and rec["input_files"]["data"]["files"] == 14


def test_every_tool_is_a_command_and_an_assistant_tool(tmp_path, capsys):
    keys = [t["key"] for t in toolbox.listing()]
    assert {"mast", "noise", "flicker"} <= set(keys)
    assert toolbox.main(["list"]) == 0
    listed_text = capsys.readouterr().out
    assert all(k in listed_text for k in keys)
    assert toolbox.main(["describe", "noise"]) == 0 and "--sound_power_dba" in capsys.readouterr().out
    assert toolbox.main(["run", "noise", "--example", "--map", "false", "--out", str(tmp_path / "c")]) == 0
    assert "1 of 6 homes over 45 dB(A)" in capsys.readouterr().out
    assert toolbox.main(["run", "noise"]) == 2 and "is needed" in capsys.readouterr().err
    listed = json.loads(mcp.call("list_tools", {}))
    assert [t["key"] for t in listed["tools"]] == keys
    got = json.loads(mcp.call("run_tool", {"tool": "noise", "example": True, "inputs": {"map": False}, "out": str(tmp_path / "a")}))
    assert got["result"]["headline"].startswith("1 of 6 homes") and "bankable" in got["notice"]
    cat = json.loads(mcp.call("list_models", {"family": "wake"}))
    assert {m["key"] for m in cat["models"]} >= {"niayifar", "jensen075", "turbopark"}
    names = {t["name"] for t in mcp.TOOLS}
    assert {"list_tools", "run_tool", "list_models"} <= names
    for t in toolbox.tools():                                  # every tool says what it is for and labels its inputs
        assert t.summary and t.gives and all(p.label for p in t.params), t.key


def test_the_screen_has_the_guided_path_first_and_the_toolbox_as_a_door():
    static = Path(toolbox.__file__).parents[1] / "app" / "static"
    js, way = (static / "app.js").read_text("utf-8"), (static / "tasks.js").read_text("utf-8")
    assert "let view = 'home'" in js and "['guided', 'Guided']" in way and "kit.open('toolbox')" in way and "function viewTool(" in js
    assert "/api/tool'" in js and "Try it with invented data" in js and "never limit who may use it" in js
