"""Limits by wind speed and time of day, several farms, and the plan of quieter modes.
Run: python -m pytest tests/test_noise_receptors.py -q"""
import csv
import itertools
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402
from bohemian_wind.environment import noise_bands as nb, receptors as rc  # noqa: E402

quiet = lambda m: None  # noqa: E731


def table(path, text):
    path.write_text(text, encoding="utf-8")
    return path


def test_the_limit_is_the_higher_of_the_fixed_figure_and_the_background_plus_the_allowance(tmp_path):
    lim = rc.read_limits(table(tmp_path / "l.csv", "period,limit_dba,background_plus_db,class,source\nday,45,5,,rule A\nnight,40,5,,rule A\nall,50,,landowner,agreement\n"))
    bg = rc.read_background(table(tmp_path / "b.csv", "wind_speed,background_dba\n4,30\n10,42\n"))
    assert rc.limit_for(lim, bg, "night", 4.0) == (40.0, "fixed figure")
    assert rc.limit_for(lim, bg, "night", 10.0) == (47.0, "background noise plus allowance")
    assert rc.limit_for(lim, bg, "night", 7.0)[0] == pytest.approx(41.0)                       # background 36 half way
    assert rc.limit_for(lim, bg, "day", 10.0)[0] == 47.0 and rc.limit_for(lim, bg, "day", 14.0)[0] == 45.0        # no background known past 10 m/s: the fixed figure
    assert rc.limit_for(lim, bg, "day", 4.0, "landowner")[0] == 50.0
    only = [rc.Limit("all", None, 5.0, source="x")]
    assert rc.limit_for(only, bg, "day", 14.0) == (None, "the limit follows the background noise, which is not known at this wind speed")
    by_speed = [rc.Limit("all", 42.0, ws=6.0, source="x"), rc.Limit("all", 44.0, ws=8.0, source="x")]
    assert rc.limit_for(by_speed, None, "day", 7.0)[0] == 43.0 and rc.limit_for(by_speed, None, "day", 10.0)[0] is None
    assert rc.limit_for([rc.Limit("night", 40.0, source="x")], None, "day", 5.0) == (None, "no limit was given")


def test_tables_with_faults_are_refused_with_the_row(tmp_path):
    for text, says in (("period,limit_dba,source\nnoon,45,x\n", "row 1: the period"), ("period,limit_dba,source\nday,45,\n", "say in 'source'"), ("period,limit_dba,source\nday,,x\n", "give limit_dba")):
        with pytest.raises(rc.ReceptorError, match=says):
            rc.read_limits(table(tmp_path / "l.csv", text))
    for text, says in (("mode,wind_speed,sound_power_dba\nfull,6,101\nfull,8,104\nquiet,6,99\n", "same wind speeds"), ("mode,wind_speed,sound_power_dba\nfull,6,101\nfull,6,104\n", "two rows"),
                       ("mode,wind_speed,sound_power_dba,power_kw\nfull,6,101,900\nfull,8,104,\n", "missing in others"), ("mode,wind_speed,level\nfull,6,101\n", "needs a column sound_power_dba")):
        with pytest.raises(ValueError, match=says):
            rc.read_modes(table(tmp_path / "m.csv", text))


def test_modes_are_read_and_read_between_the_speeds(tmp_path):
    m = rc.read_modes(table(tmp_path / "m.csv", "mode,wind_speed,sound_power_dba,power_kw\nquiet,6,99,800\nquiet,8,101,2000\nfull,6,101,900\nfull,8,105,2400\n"))[""]
    assert m.names == ["full", "quiet"]                                     # the loudest first, whatever the order in the file
    lw, kw = m.at(7.0)
    assert nb.add(lw).tolist() == pytest.approx([103.0, 100.0]) and kw.tolist() == [1650.0, 1400.0]
    assert nb.add(m.at(12.0)[0]).tolist() == pytest.approx([105.0, 101.0]) and nb.add(m.at(3.0)[0]).tolist() == pytest.approx([101.0, 99.0])


def random_case(rng, n=5, homes=4, neighbours=1):
    gain = 10.0 ** (rng.uniform(-68, -58, (homes, n + neighbours, 1)) / 10.0) * np.ones(8)
    own = np.r_[np.ones(n, bool), np.zeros(neighbours, bool)]
    mode_lw = [np.vstack([nb.generic(105.0 - d) for d in (0.0, 2.0, 4.0)] + [np.full(8, nb.NONE)]) for _ in range(n)]
    kw = [np.array([3000.0, 3000.0 * rng.uniform(0.85, 0.98), 3000.0 * rng.uniform(0.6, 0.84), 0.0]) for _ in range(n)]
    others = rc.energies(gain[:, ~own], np.tile(nb.generic(95.0), (neighbours, 1))).sum(axis=1)
    return gain, own, mode_lw, kw, others


def test_the_plan_is_the_best_there_is_by_trying_every_combination():
    rng = np.random.default_rng(5)
    for _ in range(6):
        gain, own, lw, kw, others = random_case(rng)
        full = rc.db(rc.energies(gain[:, own], np.array([x[0] for x in lw])).sum(axis=1) + others)
        top = np.full(4, float(full.max()) - rng.uniform(1.0, 5.0))
        r = rc.plan(gain, own, lw, kw, others, top)
        assert r["best"] and r["kept"] and (rc.db(r["after"]) <= top + 1e-6).all()
        lost = sum(k[0] - k[s] for k, s in zip(kw, r["state"]))
        a = [np.einsum("hb,mb->hm", gain[:, t], 10.0 ** (lw[t] / 10.0)) for t in range(5)]
        best = min(sum(k[0] - k[s] for k, s in zip(kw, st)) for st in itertools.product(range(4), repeat=5)
                   if (others + sum(x[:, s] for x, s in zip(a, st)) <= 10 ** (top / 10)).all())
        assert lost == pytest.approx(best, abs=0.05)                         # 1,024 combinations
        few = rc.plan(gain, own, lw, None, others, top)                      # without output: the fewest turbines told
        least = min(sum(s > 0 for s in st) for st in itertools.product(range(4), repeat=5) if (others + sum(x[:, s] for x, s in zip(a, st)) <= 10 ** (top / 10)).all())
        assert int((few["state"] > 0).sum()) == least


def test_what_no_mode_can_help_is_said():
    gain, own, lw, kw, others = random_case(np.random.default_rng(2))
    top = np.array([80.0, float(rc.db(others[1])) - 1.0, np.nan, 80.0])        # the neighbours alone are over at the second home; the third has no limit
    r = rc.plan(gain, own, lw, kw, others, top)
    assert r["beyond_help"].tolist() == [False, True, False, False] and r["kept"] and not r["state"].any()
    top = np.full(4, float(rc.db(others.max())) + 0.01)                      # room for next to nothing, and no stop allowed
    r = rc.plan(gain, own, [x[:3] for x in lw], [x[:3] for x in kw], others, top)
    assert not r["kept"] and (r["state"] == 2).all()                         # the quietest there is, and said not to be enough
    assert rc.plan(gain, own, lw, kw, others, top)["kept"]                    # with stops it is


def test_the_share_of_time_near_each_speed():
    w = rc.speed_weights(np.arange(0.5, 25.0, 1.0), 8.0, 2.0)
    assert w.sum() == pytest.approx(1 - math.exp(-(25 / 8) ** 2), abs=1e-9)
    mean = (w * np.arange(0.5, 25.0, 1.0)).sum()
    assert mean == pytest.approx(8.0 * math.gamma(1.5), rel=0.01)


def test_every_example_names_its_document_country_and_date_and_says_to_check():
    for e in rc.EXAMPLES.values():
        w = e.words()
        assert e.document in w and e.country and any(c.isdigit() for c in e.date) and "check the current rule" in w and "not a statement of what applies" in w
        assert all(x.source == "" for x in e.limits)
    assert rc.EXAMPLES["kenya_2009"].limits[-1].fixed == 35.0


def files(tmp_path, **kw):
    """One turbine of the user's and one of a neighbour, on either side of one home, on flat ground at the equator."""
    t = table(tmp_path / "t.csv", "name,latitude,longitude\nT1,0.0,36.0\n")
    n = table(tmp_path / "n.csv", f"name,latitude,longitude,farm,sound_power_dba\nT1,0.0,{36.0 + 1200 / 111_319.49:.7f},Next door,103\n")
    h = table(tmp_path / "h.csv", f"name,latitude,longitude\nHome,0.0,{36.0 + 500 / 111_319.49:.7f}\n")
    return {"turbines": str(t), "neighbours": str(n), "homes": str(h), "terrain": "flat", "map": False, "hub_m": 100, "rotor_m": 120, **kw}


def test_two_farms_add_up_by_hand(tmp_path):
    a = files(tmp_path, sound_power_dba=105, limit_day_dba=60, limit_night_dba=60)
    d = toolbox.run("noise_receptors", a, out=tmp_path / "o", log=quiet)["result"]["data"]
    both = toolbox.run("noise_bands", {k: a[k] for k in ("turbines", "homes", "terrain", "map", "hub_m", "rotor_m")} | {"sound_power_dba": 105}, out=tmp_path / "o1", log=quiet)["result"]["data"]["homes"][0]["level_dba"]
    h = d["homes"][0]
    assert h["own_dba"] == pytest.approx(both, abs=1e-6)
    assert h["level_dba"] == pytest.approx(10 * math.log10(10 ** (h["own_dba"] / 10) + 10 ** (h["neighbours_dba"] / 10))) and h["neighbours_dba"] < h["own_dba"]
    assert h["margin_db"] == pytest.approx(60 - h["level_dba"]) and not h["over_limit"] and d["plan"] == []
    rows = list(csv.DictReader(open(tmp_path / "o" / "what_each_turbine_adds.csv", encoding="utf-8")))
    assert sum(float(r["share_pct"]) for r in rows) == pytest.approx(100, abs=0.05) and {r["turbine"] for r in rows} == {"Your farm T1", "Next door T1"}     # one name twice: told apart


def test_a_limit_between_the_modes_takes_the_mode_that_is_just_quiet_enough(tmp_path):
    m = table(tmp_path / "m.csv", "mode,wind_speed,sound_power_dba,power_kw\n" + "".join(f"{n},{ws},{lw - d},{kw * f}\n" for n, d, f in (("full", 0, 1.0), ("quiet 1", 2, 0.95), ("quiet 2", 4, 0.8)) for ws, lw, kw in ((6, 101, 1000), (8, 105, 2500))))
    base = files(tmp_path, modes=str(m), limit_day_dba=70, weibull_a=8.0)
    base.pop("neighbours")
    lv = toolbox.run("noise_receptors", {**base, "limit_night_dba": 70}, out=tmp_path / "a", log=quiet)["result"]["data"]["homes"][0]["level_dba"]
    for down, mode, lost in ((1.0, "quiet 1", 125.0), (2.5, "quiet 2", 500.0), (6.0, "stop", 2500.0)):
        d = toolbox.run("noise_receptors", {**base, "limit_night_dba": lv - down}, out=tmp_path / f"b{down}", log=quiet)["result"]["data"]
        at8 = next(x for x in d["plan"] if x["ws"] == 8.0)
        assert at8["modes"] == {"T1": mode} and at8["kept"] and d["over_limit"] == 1 and d["over_with_the_plan"] == 0
        w = rc.speed_weights(np.array([6.0, 8.0]), 8.0, 2.0)
        at6 = next((x for x in d["plan"] if x["ws"] == 6.0), None)
        lost6 = {"quiet 1": 50.0, "quiet 2": 200.0, "stop": 1000.0}[at6["modes"]["T1"]] if at6 else 0.0
        assert d["energy"]["lost_mwh"] == pytest.approx(8.76 * 8 / 24 * (w[1] * lost + w[0] * lost6))
        assert all(x["period"] == "night" for x in d["plan"])
    # an allowance below the limit asks for a quieter mode; without stops the limit cannot be kept, and that is said
    d = toolbox.run("noise_receptors", {**base, "limit_night_dba": lv - 1.0, "allowance_db": 2.0}, out=tmp_path / "c", log=quiet)["result"]["data"]
    assert next(x for x in d["plan"] if x["ws"] == 8.0)["modes"] == {"T1": "quiet 2"}
    d = toolbox.run("noise_receptors", {**base, "limit_night_dba": lv - 6.0, "may_stop": False}, out=tmp_path / "d", log=quiet)["result"]["data"]
    assert d["over_with_the_plan"] == 1 and not next(x for x in d["plan"] if x["ws"] == 8.0)["kept"]


def test_neighbours_that_alone_are_over_are_named(tmp_path):
    r = toolbox.run("noise_receptors", files(tmp_path, limit_day_dba=20, limit_night_dba=20), out=tmp_path / "o", log=quiet)["result"]
    assert r["data"]["neighbours_alone_over"] == ["Home"] and "neighbours alone" in " ".join(r["cautions"]) and r["data"]["over_with_the_plan"] == 1


def test_the_example_and_a_named_example_of_limits(tmp_path):
    r = toolbox.run("noise_receptors", {}, out=tmp_path / "o", example=True, log=quiet)
    d = r["result"]["data"]
    assert d["over_limit"] == 2 and d["over_with_the_plan"] == 0 and d["proven_best"] and 0 < d["energy"]["lost_pct"] < 5
    assert all((tmp_path / "o" / f["file"]).is_file() for f in r["result"]["files"])
    k = toolbox.run("noise_receptors", {**files(tmp_path), "limit_example": "kenya_2009"}, out=tmp_path / "k", log=quiet)["result"]
    assert k["data"]["homes"][0]["limit_dba"] == 35.0 and k["data"]["homes"][0]["period"] == "night" and "Legal Notice 61" in k["notes"][0] and "check the current rule" in k["notes"][0]
    text = json.dumps([r["result"], k]).lower()
    assert not any(x in text for x in ("compliant", "complies", "approved", "bankable"))
    with pytest.raises(toolbox.ToolError, match="add up to 24"):
        toolbox.run("noise_receptors", files(tmp_path, hours="10,4,8"), out=tmp_path / "e", log=quiet)
