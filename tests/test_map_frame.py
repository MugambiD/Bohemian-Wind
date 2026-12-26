"""Ways to correct a wind map: a verdict needs enough independent sites and whole regions left out, a relation that is
there is found, one that is not there is not, and with few sites nothing is learned. Every site here is invented.
Run: python -m pytest tests/test_map_frame.py -q"""
import csv
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import correction  # noqa: E402
from bohemian_wind.ai import map_frame as mf  # noqa: E402


def world(regions=12, each=7, slope=0.0, common=0.0, seed=1, scatter=0.05):
    """Sites 100 km apart in regions 1,500 km apart: a common error, and a part that goes with one trait."""
    rng = np.random.default_rng(seed)
    out = []
    for r in range(regions):
        for i in range(each):
            t = rng.normal()
            ratio = np.exp(common + slope * t + scatter * rng.normal())
            out.append({"name": f"R{r}S{i}", "region": "", "lat": -30.0 + 5 * r, "lon": 20.0 + 1.0 * i + 15 * (r % 2), "measured_ms": 7.0 * ratio, "map_ms": 7.0, "physical_ms": float("nan"),
                        "traits": {"map_shear": t, "elevation_m": 1000 + 300 * rng.normal()}})
    return out


def test_masts_near_each_other_are_one_site_and_their_neighbours_one_region():
    s = mf.independent([{"name": n, "region": "", "lat": 0.0, "lon": x, "measured_ms": m, "map_ms": 6.0, "traits": {}} for n, x, m in (("a", 0.0, 6.6), ("b", 0.2, 6.0), ("c", 2.0, 6.0), ("d", 4.0, 6.0), ("e", 40.0, 6.0))])
    assert [x["name"] for x in s] == ["a + b", "c", "d", "e"] and abs(s[0]["ratio"] - np.sqrt(1.1)) < 1e-12
    assert s[0]["region"] == s[1]["region"] == s[2]["region"] != s[3]["region"]        # a neighbour of a neighbour belongs to it


def test_with_few_sites_nothing_is_learned_and_the_answer_says_how_many_are_missing():
    res = mf.compare(world(4, 5, slope=0.2))
    assert res["verdict"] == "not enough sites" and "45 more independent sites and 6 more regions" in res["why"]
    assert res["arms"]["learned"]["sites"] == 0 and res["arms"]["map as it is"]["sites"] == res["arms"]["one factor"]["sites"] == 20
    many_near = [dict(s, lat=0.0, lon=0.001 * i) for i, s in enumerate(world(12, 7))]
    with pytest.raises(mf.FrameError):
        mf.compare(many_near)                                                    # eighty masts on one hill are one site


def test_a_relation_that_is_there_is_found_in_regions_that_were_left_out():
    res = mf.compare(world(12, 7, slope=0.12))
    a = res["arms"]
    assert res["verdict"] == "improved" and all(res["marks"].values()) and a["learned"]["mae_pct"] < 0.6 * a["map as it is"]["mae_pct"]
    assert res["evidence"]["sites"] == 84 and res["evidence"]["regions"] == 12


def test_a_relation_that_is_not_there_is_not_found_and_a_common_error_is_the_factors():
    none = [mf.compare(world(12, 7, seed=k)) for k in (1, 2, 3)]
    assert all(r["verdict"] in ("no change", "worse") and abs(r["gain_points"]) < 1.0 for r in none)
    common = mf.compare(world(12, 7, common=0.15, seed=4))
    assert common["against"] == "one factor" and common["verdict"] != "improved" and common["arms"]["one factor"]["mae_pct"] < 0.5 * common["arms"]["map as it is"]["mae_pct"]


def test_the_region_left_out_has_no_part_in_its_own_correction():
    a, b = world(12, 7, slope=0.12), world(12, 7, slope=0.12)
    for s in b[:7]:
        s["measured_ms"] *= 3.0                                                  # another truth in the first region
    ra, rb = mf.compare(a)["rows"], mf.compare(b)["rows"]
    for x, y in zip(ra[:7], rb[:7]):
        assert x["name"] == y["name"]
        assert abs((x["errors"]["learned"] / 100 + 1) - 3.0 * (y["errors"]["learned"] / 100 + 1)) < 1e-9        # the same corrected map, set against the other truth


def test_what_a_file_must_hold(tmp_path, capsys):
    f = tmp_path / "sites.csv"
    s = world(12, 7, slope=0.12)
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "lat", "lon", "measured_ms", "map_ms", "map_shear"])
        w.writerows([x["name"], x["lat"], x["lon"], x["measured_ms"], x["map_ms"], x["traits"]["map_shear"]] for x in s)
    assert mf.main([str(f), "--out", str(tmp_path / "out")]) == 0
    got = json.loads((tmp_path / "out" / "map_frame.json").read_text(encoding="utf-8"))
    assert got["verdict"] == "improved" and got["traits"] == ["map_shear"] and got["least"] == mf.LEAST
    f.write_text("name,lat,lon,map_ms\na,0,0,7\n", encoding="utf-8")
    assert mf.main([str(f), "--out", str(tmp_path / "out")]) == 1 and "no column measured_ms" in capsys.readouterr().err


def test_a_common_error_is_told_from_errors_of_both_signs():
    low = correction.common_error([1.10, 1.14, 1.12, 1.09])
    mixed = correction.common_error([0.95, 1.12, 0.97, 1.05])
    assert low["same_way"] and low["map_error_pct"] < -8 and not mixed["same_way"] and mixed["times_its_uncertainty"] < 1
    assert correction.common_error([1.1, 1.2]) == {"masts": 2}


def test_the_marks_are_the_ones_written_down_before():
    assert mf.LEAST == {"sites": 65, "regions": 10, "held_out_sites": 20, "held_out_regions": 4}
    assert (mf.GAIN_POINTS, mf.GAIN_SHARE, mf.REGION_WORSE, mf.SITE_WORSE, mf.SITES_WORSE, mf.SAME_SITE_KM, mf.SAME_REGION_KM) == (3.0, 0.2, 1.0, 5.0, 0.1, 50.0, 300.0)
