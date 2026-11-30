"""Outside review of 0.3.5-dev (1 Dec 2026): a pack that lacked a file its results point to said nothing, and a
home at 35.04 dB(A) against a limit of 35.0 counted as within it. Invented data only."""
import shutil

import numpy as np
import pytest

from bohemian_wind import demo, terrain
from bohemian_wind.environment import modes, noise
from bohemian_wind.project import STEPS


def test_a_level_just_over_the_limit_counts_as_over_though_it_shows_at_the_limit():
    g = terrain.from_function(lambda x, y: 0.0 * x, 0.0, 30.0, half_km=3, res=100)
    T, H = [{"id": "T1", "x": 0.0, "y": 0.0}], [{"name": "home", "x": -600.0, "y": 0.0}]
    full = float(noise.propagation(g, T, H, 100.0)[0, 0] + 105.0)
    limit = round(full - 0.04, 2)                                      # the home is 0.04 dB over
    r = noise.at_receptors(g, T, H, 100.0, 105.0, limit=limit)
    home = r["receptors"][0]
    assert home["over_limit"] and r["over_limit"] == 1                  # before: rounded first, then judged within the limit
    assert home["borderline"] and r["borderline"] == 1 and home["level_dba_precise"] == pytest.approx(full, abs=0.006)
    assert "before rounding" in r["method"]
    under = noise.at_receptors(g, T, H, 100.0, 105.0, limit=round(full + 0.04, 2))["receptors"][0]
    assert not under["over_limit"] and under["borderline"]
    far = noise.at_receptors(g, T, H, 100.0, 105.0, limit=full + 3.0)["receptors"][0]
    assert not far["over_limit"] and not far["borderline"]
    # the quiet-mode search judges the same way: a home 0.04 dB over needs a quieter mode
    table = modes.read_modes([{"name": "A", "sound_power_dba": 104.0, "energy_pct": 97}], 105.0)
    q = modes.strategy(noise.propagation(g, T, H, 100.0), limit, table)
    assert q["homes_over_before"] == 1 and q["modes"] == ["A"] and q["within_limit"]


def test_a_pack_that_lacks_a_file_its_results_point_to_says_so_and_names_it(tmp_path):
    p = demo.open_or_create(tmp_path / "demo")
    for step in STEPS[:5]:
        p.run(step, log=lambda m: None)
    said = []
    p.run("pack", log=said.append)
    whole = p.result("pack")
    assert not whole["incomplete"] and whole["missing"] == []
    assert "Incomplete pack" not in (p.folder / whole["index"]).read_text(encoding="utf-8")
    gone = p.folder / p.result("environment")["noise_csv"]                   # moved away after step 5
    shutil.move(gone, tmp_path / "elsewhere.csv")
    said.clear()
    p.run("pack", log=said.append)
    r = p.result("pack")
    assert r["incomplete"] and [m["file"] for m in r["missing"]] == ["noise_at_homes.csv"]
    assert r["missing"][0]["expected_at"] == "environment/noise_at_homes.csv"
    page = (p.folder / r["index"]).read_text(encoding="utf-8")
    assert "Incomplete pack" in page and "noise_at_homes.csv" in page and "no longer in the project folder" in page
    assert (p.folder / r["folder"] / "INCOMPLETE_PACK.txt").is_file()
    assert any(m.startswith("INCOMPLETE PACK: 1 expected file") for m in said)
    assert r["with_environment"]                                         # a screening that ran is not the same as one never run
