"""The substation and the line to the grid: line constants against a textbook case and an open table, the rating of a conductor
against published examples, the load flow against pandapower, long lines against their exact equations, and energy that adds up.
Run: python -m pytest tests/test_grid_connection.py -q   (pandapower and linerate are optional; their tests are skipped without them)"""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import models, toolbox  # noqa: E402
from bohemian_wind.electrical import ElectricalError, flow, rating  # noqa: E402
from bohemian_wind.electrical import export as ex  # noqa: E402

quiet = lambda m: None  # noqa: E731
YEAR = flow.from_weibull(8.0, 2.0)


def test_line_constants_of_a_textbook_case():
    """Drake conductor, phases 20, 20 and 38 feet apart (24.8 feet in the mean), 60 Hz: 0.788 ohm a mile and 8.85e-12 F a metre in
    Grainger and Stevenson, Power System Analysis, chapters 4 and 5."""
    ft = 0.3048
    k = ex.overhead(ex.Conductor("Drake", 0.0728, 2000 * 0.0462 * ft, gmr=0.0373 / 0.0462), 24.8 * ft, hz=60.0)
    assert k.x * 1.609344 == pytest.approx(0.788, abs=0.001) and k.c * 1e-12 == pytest.approx(8.85e-12, rel=0.001)
    # two conductors 0.4 m apart: by hand, GMR of the pair = sqrt(r' d)
    one = ex.Conductor("c", 0.1, 20.0, gmr=0.8)
    two = ex.overhead(one, 6.0, bundle=2, bundle_m=0.4)
    assert two.x == pytest.approx(2 * np.pi * 50 * 2e-4 * np.log(6.0 / np.sqrt(0.008 * 0.4))) and two.r == pytest.approx(ex.overhead(one, 6.0).r / 2)


def test_example_conductors_against_an_open_table():
    """The standard 110 kV overhead types of pandapower (BSD licence): ohm/km at 20 C, nF/km, A in air of 35 C with 0.6 m/s."""
    for al, (r, x, c, amps) in {149: (0.194, 0.41, 8.75, 470), 243: (0.1188, 0.39, 9.0, 645), 490: (0.059, 0.37, 9.75, 960)}.items():
        k = ex.overhead(ex.acsr(al), ex.spacing_for(110.0), tc=80.0, air_c=35.0, wind_ms=0.6, sun_w_m2=900.0)
        assert k.r / (1 + 0.00403 * 60) == pytest.approx(r, rel=0.01) and k.x == pytest.approx(x, rel=0.02)
        assert k.c == pytest.approx(c, rel=0.03) and k.amps == pytest.approx(amps, rel=0.04)


def test_the_rating_of_a_conductor_against_published_examples():
    # IEEE Std 738, annex B: Drake, 40 C air, 0.61 m/s across, conductor at 100.7 C: 83.061 W/m carried off by the wind
    wind, _ = rating.losses(100.7, 40.0, 0.61, 28.12, emissivity=0.5)
    assert float(wind) == pytest.approx(83.061, rel=0.001)
    # CIGRE technical brochure 601, annex E, example A: 39.1 W/m radiated at 100 C
    assert float(rating.losses(100.0, 40.0, 0.61, 28.1)[1]) == pytest.approx(39.1, abs=0.1)
    # the balance itself: at the current found, heat made plus sun equals heat lost
    amps = float(rating.ampacity(80.0, 30.0, 2.0, 25.0, 0.12, sun_w_m2=800.0))
    assert amps ** 2 * 0.12e-3 + 0.8 * 800 * 0.025 == pytest.approx(float(sum(rating.losses(80.0, 30.0, 2.0, 25.0))))
    # more wind, colder air, less sun and wind across the line all help; air as hot as the conductor leaves nothing
    a = lambda **k: float(rating.ampacity(75.0, k.pop("ta", 30.0), k.pop("v", 1.0), 21.8, 0.147, **k))      # noqa: E731
    assert a(v=5.0) > a() and a(ta=10.0) > a() and a(sun_w_m2=0.0) > a() and a(angle_deg=20.0) < a() and a(v=0.0) < a() and a(ta=75.0) == 0.0


@pytest.mark.parametrize("ta,v,angle,tc", [(40, 0.61, 90, 100), (20, 3.0, 90, 75), (10, 8.0, 30, 75), (35, 0.0, 90, 80)])
def test_the_rating_against_the_open_package_linerate(ta, v, angle, tc):
    pytest.importorskip("linerate")
    from linerate.models.ieee738 import IEEE738
    from linerate.types import Conductor, Span, Tower, Weather
    c = Conductor(conductor_diameter=0.02814, emissivity=0.8, solar_absorptivity=0.8, temperature1=25, temperature2=75, resistance_at_temperature1=7.283e-5, resistance_at_temperature2=8.688e-5, core_diameter=10.4e-3,
                  outer_layer_strand_diameter=4.4e-3, aluminium_cross_section_area=float("nan"), constant_magnetic_effect=1, current_density_proportional_magnetic_effect=0, max_magnetic_core_relative_resistance_increase=1)
    span = Span(conductor=c, start_tower=Tower(latitude=30, longitude=0.0001, altitude=0), end_tower=Tower(latitude=30, longitude=-0.0001, altitude=0), num_conductors=1)
    m = IEEE738(span, Weather(air_temperature=ta, wind_direction=np.radians(90 - angle), wind_speed=v, ground_albedo=0, clearness_ratio=1), np.datetime64("2016-06-10 11:00"))
    sun, r = float(m.compute_solar_heating()), float(m.compute_resistance(tc, np.nan))
    mine = float(rating.ampacity(tc, ta, v, 28.14, 1000 * r, sun_w_m2=sun / (0.8 * 0.02814), angle_deg=angle))
    assert mine == pytest.approx(float(m.compute_steady_state_ampacity(tc, tolerance=1e-9)), rel=0.001)


def test_a_long_line_follows_its_exact_equations():
    lossless = ex.Circuit("l", 1e-9, 0.4, 9.0, 1000.0)
    w = 2 * np.pi * 50
    beta = np.sqrt(0.4 * w * 9e-9)
    z, y = ex.pi(lossless, 400.0)
    f = flow.solve(flow.Branches(np.array([0]), np.array([z.real]), np.array([z.imag]), np.array([y.imag])), [0.0], [0.0], 220.0)
    assert f["v_kv"][1, 0] / 220.0 == pytest.approx(1 / np.cos(beta * 400.0), rel=1e-6)                 # the open end of a long line rises
    zc = np.sqrt(0.4 / (w * 9e-9))
    lim = ex.limits(lossless, 400.0, 220.0)
    assert lim["sil_mw"] == pytest.approx(220.0 ** 2 / zc) and lim["angle_mw"] == pytest.approx(220.0 ** 2 * 0.5 / (zc * np.sin(beta * 400.0)))
    # at its natural load the line neither makes nor takes reactive power, and its voltage stays level
    f = flow.solve(flow.Branches(np.array([0]), np.array([z.real]), np.array([z.imag]), np.array([y.imag])), [lim["sil_mw"]], [0.0], 220.0)
    assert f["v_kv"][1, 0] == pytest.approx(220.0, rel=1e-5) and abs(f["to_grid"][0].imag) < 0.01
    # St. Clair's published curve reaches the natural load at about 300 miles (with some 35 degrees across the line itself)
    k = ex.limits(ex.overhead(ex.acsr(400), 7.6, hz=60.0), 300 * 1.609344, 345.0, hz=60.0, angle_deg=35.0)
    assert k["angle_mw"] / k["sil_mw"] == pytest.approx(1.0, abs=0.05)


@pytest.mark.parametrize("kv,km,circuits,p,q", [(66, 20, 2, 60, -10), (132, 40, 1, 110, 5), (132, 40, 1, 0, 2), (220, 200, 1, 110, -10)])
def test_against_pandapower(kv, km, circuits, p, q):
    pp = pytest.importorskip("pandapower")
    k, t = ex.overhead(ex.acsr(240), ex.spacing_for(kv)), ex.example_transformer(63.0)
    c = ex.Connection("a", kv, km, k, circuits, t, 2)
    g = pp.create_empty_network(f_hz=50)
    a, b, m = pp.create_bus(g, kv), pp.create_bus(g, kv), pp.create_bus(g, 33.0)
    pp.create_ext_grid(g, a, 1.0)
    z, y = ex.pi(k, km, circuits)
    pp.create_line_from_parameters(g, a, b, 1.0, z.real, z.imag, y.imag / (2 * np.pi * 50) * 1e9, 5.0)
    pp.create_transformer_from_parameters(g, b, m, t.mva, kv, 33.0, 0.1 * t.copper_kw / t.mva, t.uk_pct, t.iron_kw, t.i0_pct, parallel=2)
    pp.create_sgen(g, m, p, q)
    pp.runpp(g, tolerance_mva=1e-10, trafo_model="pi", numba=False)
    s = c.solve(p, q)
    assert s["p"][0] == pytest.approx(-g.res_ext_grid.p_mw[0], abs=1e-6) and s["q"][0] == pytest.approx(-g.res_ext_grid.q_mvar[0], abs=1e-6)
    assert s["line_mw"][0] == pytest.approx(g.res_line.pl_mw[0], abs=1e-6) and s["copper_mw"][0] + s["iron_mw"][0] == pytest.approx(g.res_trafo.pl_mw[0], abs=1e-6)
    assert [1.0, s["v_line_pu"][0], s["v_bus_pu"][0]] == pytest.approx(list(g.res_bus.vm_pu), abs=1e-8)


def test_losses_by_hand_and_a_year_that_adds_up():
    # 80 MW over 10 km of two circuits of 0.1 ohm/km at 132 kV: 0.5 ohm x (80 / 132)^2 = 0.184 MW, less a little for the voltage rise
    c = ex.Connection("h", 132.0, 10.0, ex.Circuit("c", 0.1, 0.4, 0.0, 600.0), 2, ex.Transformer(50.0, 20.0, 200.0), 2)
    s = c.solve(80.0, 0.0)
    assert s["line_mw"][0] == pytest.approx(0.1837, rel=0.02) and s["copper_mw"][0] == pytest.approx(0.4 * 0.8 ** 2, rel=0.02)      # 200 kW each at full load, at 80 %
    assert s["iron_mw"][0] == pytest.approx(0.040, rel=0.02) and s["transformer_load"][0] == pytest.approx(0.8, rel=0.01)
    y = ex.year(c, 80.0, YEAR, cap_mw=60.0)
    assert y["made_mwh"] == pytest.approx(80 * YEAR.capacity_factor * 8760) and y["held_back_mwh"] > 0
    assert y["made_mwh"] == pytest.approx(y["held_back_mwh"] + y["delivered_mwh"] + y["line_mwh"] + y["copper_mwh"] + y["iron_mwh"], rel=1e-9)
    assert y["iron_mwh"] == pytest.approx(0.040 * 8760, rel=0.02)
    # what stops it: 100 A a circuit carry sqrt(3) x 132 x 0.2 = 45.7 MVA
    thin = ex.Connection("t", 132.0, 10.0, ex.Circuit("c", 0.1, 0.4, 0.0, 100.0), 2, ex.Transformer(50.0, 20.0, 200.0), 2)
    cap, why = ex.most_power(thin, 80.0, 1.0)
    assert why == "the line" and cap == pytest.approx(45.7, rel=0.02) and ex.most_power(thin, 40.0, 1.0) == (40.0, "")
    assert ex.most_power(c, 150.0, 0.9)[1] == "the transformers" and ex.most_power(c, 150.0, 0.9)[0] == pytest.approx(90.0, rel=0.02)
    assert ex.most_power(thin, 80.0, 1.0, pf=0.95)[0] == pytest.approx(0.95 * cap, rel=0.005)


def test_transformer_sizes_and_the_reactive_power_to_add():
    assert ex.rating_for(85.0, 2, 25.0) == 50.0 and ex.rating_for(85.0, 2, 20.0) == 50.0 and ex.rating_for(85.0, 1, 40.0) == 125.0      # 42.5 / 0.95; 85 / 0.8 = 106
    assert ex.rating_for(85.0, 2, 25.0, overload_pct=20.0) == 40.0 and ex.temperature_factor(20.0) == 1.0
    with pytest.raises(ElectricalError, match="more of them"):
        ex.rating_for(900.0, 1)
    # the open table's three transformers are met by the rule for the example losses
    for mva, iron, copper in ((25, 14, 102.5), (40, 18, 136.0), (63, 22, 201.6)):
        t = ex.example_transformer(mva)
        assert t.iron_kw == pytest.approx(iron, rel=0.03) and t.copper_kw == pytest.approx(copper, rel=0.07)
    c = ex.Connection("r", 132.0, 40.0, ex.overhead(ex.acsr(240), 5.3), 1, ex.example_transformer(63.0), 2)
    n = ex.reactive_need(c, 85.0, 0.95, q_idle=1.0, own_mvar=20.0)
    p = c.solve(85.0, 1.0 + n["give"])
    assert p["q"][0] == pytest.approx(n["want"], abs=1e-4) and c.solve(85.0, 1.0 + n["take"])["q"][0] == pytest.approx(-n["want"], abs=1e-4)
    assert abs(c.solve(0.0, 1.0 + n["idle"])["q"][0]) < 1e-4 and n["short_give"] == pytest.approx(n["give"] - 20.0) and n["take"] < 0 < n["give"]


def test_the_tool_compares_and_does_not_rank(tmp_path):
    rec = toolbox.run("grid_connection", {}, out=tmp_path / "g", example=True, log=quiet)
    r, d = rec["result"], rec["result"]["data"]["connections"]
    assert list(d) == ["North substation", "West substation", "East substation", "South substation"] and [q[0] for q in r["tables"][0]["rows"]] == list(d)
    for q in d.values():
        assert q["made_mwh"] == pytest.approx(q["delivered_mwh"] + q["lost_mwh"] + q["held_back_mwh"], rel=1e-9) and q["carries_mw"] == 85.0
    text = str(r).lower()
    assert "best" not in text and "recommended" not in text and any("Nothing here says that the grid can take this power" in c for c in r["cautions"])
    assert {q[0] for q in next(t for t in r["tables"] if t["title"].startswith("What only a grid study"))["rows"]} >= {"Short circuit", "Protection", "Capacity of the grid"}
    rows = list(csv.DictReader(open(tmp_path / "g" / "connections.csv", encoding="utf-8")))
    assert len(rows) == 4 and float(rows[1]["delivered_mwh"]) == pytest.approx(d["West substation"]["delivered_mwh"], abs=0.1)
    assert models.get("electrical", "grid_connection").label == "Calculation-verified" and rec["label"] == "Experimental"


def test_the_users_own_data_places_costs_and_limits(tmp_path):
    f = tmp_path / "c.csv"
    f.write_text("name,voltage_kv,latitude,longitude,r_ohm_per_km,x_ohm_per_km,c_nf_per_km,ampacity_a,limit_mw,line_cost_per_km,other_cost\nA,132,-5.0,35.1803,0.12,0.4,9,600,50,1000,5000\n", encoding="utf-8")
    r = toolbox.run("grid_connection", {"farm_mw": 85, "alternatives": str(f), "substation_lat": -5.0, "substation_lon": 35.0, "route_factor": 1.0, "loss_value": 50}, out=tmp_path / "a", log=quiet)["result"]
    d = r["data"]["connections"]["A"]
    assert d["km"] == pytest.approx(20.0, abs=0.02) and d["cost"] == pytest.approx(25_000, abs=30) and d["carries_mw"] == 50.0 and "the limit you typed" in " ".join(r["cautions"])
    assert d["held_back_mwh"] > 0 and d["loss_value_today"] > 0 and "example conductor" not in " ".join(r["cautions"])
    two = toolbox.run("grid_connection", {"farm_mw": 45, "length_km": 15, "voltages_kv": "66; 132"}, out=tmp_path / "b", log=quiet)["result"]["data"]["connections"]
    assert two["66 kV"]["held_back_mwh"] == 0
    assert two["66 kV"]["line_mwh"] == pytest.approx(4 * two["132 kV"]["line_mwh"], rel=0.06)                 # half the voltage, four times the loss
    for text, say in (("name,voltage_kv\nA,132\n", "length of the line"), ("name,voltage_kv,length_km,colour\nA,132,3,red\n", "'colour' is not known"), ("name,voltage_kv,length_km,r_ohm_per_km\nA,132,3,1\n", "all four"),
                      ("name,voltage_kv,length_km\nA,132,3\nA,66,3\n", "same name"), ("name,voltage_kv,length_km\nA,x,3\n", "not a number")):
        f.write_text(text, encoding="utf-8")
        with pytest.raises(toolbox.ToolError, match=say):
            toolbox.run("grid_connection", {"farm_mw": 85, "alternatives": str(f)}, out=tmp_path / "x", log=quiet)
    with pytest.raises(toolbox.ToolError, match="file of connections"):
        toolbox.run("grid_connection", {"farm_mw": 85}, out=tmp_path / "x", log=quiet)
