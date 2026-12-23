"""The wakes of a layout taken apart: every part checked on layouts whose answer is known beforehand."""
import json

import numpy as np
import pytest

pytest.importorskip("py_wake")

from bohemian_wind.energy import wake_study as w, wakes  # noqa: E402
from bohemian_wind.energy.turbine import Turbine, generic_model  # noqa: E402

D = 130.0
T = Turbine("t", 3450, D, 100)
WS = np.arange(4.0, 25.01, 1.0)


def quiet(*a):
    pass


def _site(n, ti=0.1, sectors=12):
    c = np.arange(sectors) * 360.0 / sectors
    return wakes.site_for(np.ones((n, sectors)), c, np.full(sectors, 1.0 / sectors), np.full(sectors, 9.0), np.full(sectors, 2.2), ti)


def _model(n, ti=0.1, **k):
    return w.farm_model("niayifar", _site(n, ti), generic_model(T, 1.1, ti), **k)


def test_the_parts_put_together_give_the_programs_own_wake_model():
    x, y = np.arange(6) * 4 * D, np.array([0, 40, 0, -60, 0, 30.0])
    for name in ("niayifar", "jensen075"):
        gross, net = wakes.simulate(_site(6), generic_model(T, 1.1, 0.1), x, y, name)
        r = w.run(w.farm_model(name, _site(6), generic_model(T, 1.1, 0.1)), x, y, [0] * 6, 6)
        assert r["gross"] == pytest.approx(gross, rel=1e-9) and r["net"] == pytest.approx(net, rel=1e-9)


def test_a_neighbour_far_beside_takes_nothing_and_one_in_front_takes_from_its_own_direction_only():
    x, y = np.array([0.0, 0.0]), np.array([0.0, 6 * D])                       # the second stands north of the first
    r = w.run(_model(2), x, y, [0, 0], 1)
    s = {q["direction"]: q["loss_pct"] for q in w.by_sector(r)}
    assert s[0] > 5 and s[90] == pytest.approx(0, abs=1e-6) and s[180] == pytest.approx(0, abs=1e-6)
    assert sum(q["energy_share_pct"] for q in w.by_sector(r)) == pytest.approx(100)
    far = w.run(_model(2), np.array([0.0, 0.0]), np.array([0.0, 4e5]), [0, 0], 1)
    assert w.loss_pct(far) < 0.05


def test_calm_air_makes_longer_wakes_and_the_wakes_add_turbulence():
    x, y = np.arange(5) * 5 * D, np.zeros(5)
    calm, rough = (w.loss_pct(w.run(_model(5, t), x, y, [0] * 5, 5)) for t in (0.06, 0.16))
    assert calm > rough > 0
    r = w.run(_model(5, 0.10), x, y, [0] * 5, 5)
    ti = w.turbulence_at(r)
    assert (ti >= 0.10 - 1e-9).all() and ti[2] > 0.10


def test_adding_up_linearly_takes_most_and_the_deepest_alone_least():
    x, y = np.arange(6) * 4 * D, np.zeros(6)
    lin, sq, deep = (w.loss_pct(w.run(_model(6, adding=a), x, y, [0] * 6, 6)) for a in ("linear", "squares", "deepest"))
    assert lin > sq > deep


def test_blockage_slows_the_turbine_in_front():
    x, y = np.arange(4) * 3 * D, np.zeros(4)
    for name in w.BLOCKAGE:
        free, blocked = (w.run(_model(4, blockage=b), x, y, [0] * 4, 4, wd=[270.0], ws=WS)["net"] for b in (None, name))
        assert blocked[0] < free[0]                                          # wind from the west: the first turbine feels the others behind it
        assert 0 < 1 - blocked[0] / free[0] < 0.05


def test_blockage_goes_with_every_wake_model_on_offer():
    """Two rows, so that the induction also speeds the wind up between them: the Jensen wake adds up in squares and could not take that."""
    x, y = np.array([0.0, 0.0, 5 * D, 5 * D]), np.array([0.0, 2.5 * D, 0.0, 2.5 * D])
    for wake in ("niayifar", "jensen075"):
        for name in w.BLOCKAGE:
            out = w.run(w.farm_model(wake, _site(4), generic_model(T, 1.1, 0.1), blockage=name), x, y, [0] * 4, 4, wd=np.arange(0.0, 360.0, 30.0), ws=WS)
            free = w.run(w.farm_model(wake, _site(4), generic_model(T, 1.1, 0.1)), x, y, [0] * 4, 4, wd=np.arange(0.0, 360.0, 30.0), ws=WS)
            assert abs(out["net"].sum() / free["net"].sum() - 1) < 0.05, (wake, name)


def test_directions_run_clockwise_through_north():
    assert w.in_range([350, 0, 10, 180], 340, 20).tolist() == [True, True, True, False]
    assert w.in_range([80, 90, 100], 85, 95).tolist() == [False, True, False]


def test_a_stopped_turbine_loses_its_own_energy_and_frees_the_one_behind():
    x, y = np.array([0.0, 3 * D]), np.zeros(2)
    out = w.with_stops(lambda: _model(2), x, y, [0, 0], 2, [(0, 255.0, 285.0)])
    base = out["base"]["net"]
    d = w.in_range(wakes.WD_BINS, 255, 285)
    assert out["net"][0] == pytest.approx(base[0] - out["base"]["net_wt_wd"][0, d].sum(), rel=1e-9)
    assert out["net"][1] == pytest.approx(base[1] + (out["base"]["gross_wt_wd"][1, d] - out["base"]["net_wt_wd"][1, d]).sum(), rel=1e-6)
    none = w.with_stops(lambda: _model(2), x, y, [0, 0], 2, [])
    assert none["net"] == pytest.approx(base)


def test_the_tool_gives_the_layouts_own_wake_loss_and_names_what_it_left_out(tmp_path):
    from bohemian_wind import toolbox
    from bohemian_wind.project import Project
    t = toolbox.get("wake_study")
    a = t.example(tmp_path)
    lay = Project.open(a["project"]).result("layout")
    res = toolbox.run("wake_study", {"project": a["project"], "wake": lay["wake_model"], "blockage": False}, out=tmp_path / "a", log=quiet)["result"]
    assert res["data"]["internal_pct"] == pytest.approx(lay["wake_loss_pct"], abs=0.02)
    assert any("No neighbouring wind farm" in c for c in res["cautions"])
    res = toolbox.run("wake_study", {**a, "blockage": False}, out=tmp_path / "b", log=quiet)["result"]
    assert res["data"]["external_pct"] > 0.2 and res["data"]["neighbours"] == 5
    assert res["data"]["all_pct"] >= res["data"]["internal_pct"]
    near = toolbox.run("wake_study", {**a, "reach_km": 0.6, "stops": "", "blockage": False}, out=tmp_path / "c", log=quiet)["result"]
    assert near["data"]["neighbours"] == 0 and any("left out" in c for c in near["cautions"])
    with pytest.raises(toolbox.ToolError):
        toolbox.run("wake_study", {**a, "stops": "nonsense"}, out=tmp_path / "d", log=quiet)
    json.dumps(res["data"])


# ---------- the mast's records, each with its own turbulence ----------

def _row():
    x, y = np.arange(4) * 5 * D, np.zeros(4)
    wt = generic_model(T, 1.1, 0.1)
    return (x, y, *w.power_by_turbulence(lambda v: w.farm_model("niayifar", _site(4, v), wt), x, y, [0] * 4, 4, wt.power))


def test_a_record_gets_the_power_that_the_wake_model_gives_for_its_wind():
    x, y, net, free = _row()
    sim = w.farm_model("niayifar", _site(4, 0.09), generic_model(T, 1.1, 0.1))(x, y, wd=[270.0], ws=[8.0])
    assert w.power_of_records(net, [8.0], [270.0], [0.09])[0] == pytest.approx(float(sim.Power.sum()) / 1e6, rel=1e-6)
    between = w.power_of_records(net, [8.0] * 3, [270.0] * 3, [0.09, 0.10, 0.11])
    assert between[1] == pytest.approx((between[0] + between[2]) / 2) and between[0] < between[2]          # calm air: less left behind the first
    assert w.power_of_records(net, [2.0, 26.0], [270.0] * 2, [0.1] * 2).tolist() == [0.0, 0.0]
    assert w.power_of_records(net, [8.0], [359.0], [0.1])[0] == pytest.approx(w.power_of_records(net, [8.0], [0.0], [0.1])[0])


def test_the_mix_of_calm_and_turbulent_hours_takes_more_than_their_mean():
    _, _, net, free = _row()
    n = 4800
    u, d, hour = np.full(n, 8.0), np.full(n, 270.0), np.arange(n) % 24
    even = w.over_the_records(net, free, u, d, np.full(n, 0.12), hour, 0.12)
    assert even["own_pct"] == pytest.approx(even["one_pct"]) and even["one_pct"] > 5
    ti = np.where(hour < 12, 0.05, 0.19)
    mixed = w.over_the_records(net, free, u, d, ti, hour, 0.12)
    assert mixed["one_pct"] == pytest.approx(even["one_pct"]) and mixed["own_pct"] > mixed["one_pct"] + 0.5
    assert [q["records"] for q in mixed["day"]] == [600] * 8 and sum(q["energy_share_pct"] for q in mixed["day"]) == pytest.approx(100)
    assert mixed["day"][0]["loss_pct"] > mixed["day"][7]["loss_pct"] and mixed["day"][0]["turbulence"] == pytest.approx(0.05)
    with pytest.raises(w.EnergyError):
        w.over_the_records(net, free, np.zeros(n), d, ti, hour, 0.12)


def test_the_tool_works_out_every_record_and_says_when_it_cannot(tmp_path):
    from bohemian_wind import toolbox
    from bohemian_wind.project import Project
    a = toolbox.get("wake_study").example(tmp_path)
    plain = {"project": a["project"], "blockage": False}
    res = toolbox.run("wake_study", plain, out=tmp_path / "a", log=quiet)["result"]
    got = res["data"]["by_record"]
    assert got["one_pct"] == pytest.approx(res["data"]["all_pct"], abs=0.25)                               # the records and the year's statistics agree
    assert (tmp_path / "a" / "wakes_by_time_of_day.csv").is_file() and any(t["title"] == "Over the day" for t in res["tables"])
    off = toolbox.run("wake_study", {**plain, "records": False}, out=tmp_path / "b", log=quiet)["result"]
    assert off["data"]["by_record"] is None and off["data"]["all_pct"] == res["data"]["all_pct"]
    p = Project.open(a["project"])
    f = p.path(p.result("data")["run_dir"]) / "timeseries_by_height.csv"
    import pandas as pd
    d = pd.read_csv(f)
    d.drop(columns=[c for c in d if c.startswith("sd_")]).to_csv(f, index=False)
    none = toolbox.run("wake_study", plain, out=tmp_path / "c", log=quiet)["result"]
    assert none["data"]["by_record"] is None and any("no standard deviation" in c for c in none["cautions"])
    assert none["data"]["all_pct"] == res["data"]["all_pct"]
