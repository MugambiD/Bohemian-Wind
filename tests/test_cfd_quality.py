"""The checks on a CFD solution: the published grid-convergence example, a series with a known order, and what an
unsettled run is called. Run: python -m pytest tests/test_cfd_quality.py -q"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import terrain  # noqa: E402
from bohemian_wind.flow import cfd, cfd_quality as q, fields, windninja  # noqa: E402


def test_the_published_example_of_the_grid_convergence_index():
    """Celik and others (2008), Table 1, first column: 6.063, 5.972 and 5.863 on ratios of 1.5 and 1.333."""
    r = q.gci(6.063, 5.972, 5.863, (1.0, 1.5, 2.0))
    assert float(r["order"]) == pytest.approx(1.53, abs=0.005) and float(r["extrapolated"]) == pytest.approx(6.1685, abs=0.0001)
    assert float(r["change_pct"]) == pytest.approx(1.5, abs=0.05) and float(r["gci_pct"]) == pytest.approx(2.2, abs=0.05)


def test_a_series_made_with_a_known_order_gives_it_back_and_its_limit():
    h = np.array([50.0, 70.0, 100.0])
    f = [np.array([1.2, 0.8]) + np.array([2e-5, -1e-5]) * v ** 2 for v in h]
    r = q.gci(*f, h)
    assert r["order"] == pytest.approx([2.0, 2.0], abs=1e-6) and r["extrapolated"] == pytest.approx([1.2, 0.8], abs=1e-9)
    assert not r["oscillating"].any()
    up_down = q.gci(1.00, 1.02, 1.01, h)
    assert bool(up_down["oscillating"])
    with pytest.raises(ValueError, match="must grow"):
        q.gci(1, 1, 1, (100, 50, 25))


def test_two_meshes_take_the_wide_factor():
    assert float(q.two_mesh(1.0, 1.04, 50, 100)) == pytest.approx(12.0) and q.two_mesh(1.0, 1.0, 50, 100) == 0
    with pytest.raises(ValueError, match="coarser"):
        q.two_mesh(1.0, 1.0, 100, 100)


def test_an_unsettled_direction_counts_with_the_energy_it_brings():
    good, bad = {"stable": True}, {"stable": False}
    assert q.settled([good] * 4)["state"] == "settled"
    assert q.settled([good, good, bad, good], [0.5, 0.3, 0.02, 0.18])["state"] == "mostly settled"
    assert q.settled([good, bad, good, good], [0.5, 0.15, 0.17, 0.18])["state"] == "partly settled"
    r = q.settled([bad, good, good, good], [0.5, 0.15, 0.17, 0.18])
    assert r["state"] == "not settled" and "not a result" in r["text"] and r["energy_share_pct"] == pytest.approx(50)
    assert q.settled([None, good])["state"] == "not settled"                  # a direction with no solution at all


def test_a_cfd_map_that_has_not_settled_says_so(tmp_path):
    g = terrain.from_function(lambda x, y: np.zeros_like(x), 1.0, 36.0, half_km=2.0, res=200.0)
    c = np.arange(4) * 90.0
    meta = {"version": cfd.VERSION, "core_half_m": 2000.0, "settings": cfd.Settings(cell_m=200).as_dict(), "sectors": [{"stable": i != 0} for i in range(4)]}
    np.savez(tmp_path / "cfd.npz", speeds=np.ones((4, 2) + g.shape, "float32"), heights=np.array([80.0, 120.0]), centres=c)
    (tmp_path / "cfd.json").write_text(__import__("json").dumps(meta), encoding="utf-8")
    r = fields._flow_cfd(fields.FlowContext(grid=g, centres=c, height_m=100.0, cfd_dir=tmp_path, energy_share=[0.6, 0.2, 0.1, 0.1]))
    assert "has not settled" in " ".join(r.cautions) and "60 % of the wind's energy" in " ".join(r.cautions)
    r = fields._flow_cfd(fields.FlowContext(grid=g, centres=c, height_m=100.0, cfd_dir=tmp_path, energy_share=[0.01, 0.4, 0.3, 0.29]))
    assert "has not settled" not in " ".join(r.cautions) and "still moving" in " ".join(r.cautions)


# ---------- WindNinja, an outside program ----------

def test_the_terrain_file_and_the_command_windninja_gets(tmp_path):
    g = terrain.from_function(lambda x, y: 100 + x / 100 + y / 50, 10.0, 20.0, half_km=1.0, res=100.0)
    windninja.write_terrain(g, tmp_path / "t.asc")
    x, y, v = windninja.read_ascii(tmp_path / "t.asc")
    assert x == pytest.approx(g.x, abs=1e-3) and y == pytest.approx(g.y, abs=1e-3) and v == pytest.approx(g.elev, abs=0.01)      # north is up, and comes back the right way
    assert "Transverse_Mercator" in (tmp_path / "t.prj").read_text() and "20.0" in (tmp_path / "t.prj").read_text()
    cmd = windninja.command(Path("w"), tmp_path / "t.asc", tmp_path, 370.0, 80, 0.05, 120, 2)
    assert cmd[cmd.index("--input_direction") + 1] == "10.00" and cmd[cmd.index("--vegetation") + 1] == "brush" and cmd[cmd.index("--output_wind_height") + 1] == "80"


def test_windninja_is_offered_only_where_it_is_installed(monkeypatch):
    monkeypatch.setattr(windninja, "find", lambda: None)
    m = fields._models.get("flow", "windninja")
    assert m.available() == (False, "WindNinja was not found on this computer") and not m.bundled and not m.default
    g = terrain.from_function(lambda x, y: np.zeros_like(x), 1.0, 36.0, half_km=1.0, res=100.0)
    with pytest.raises(fields.FlowError, match="not found"):
        windninja._flow(fields.FlowContext(grid=g, centres=[0.0], height_m=80.0))


@pytest.mark.skipif(windninja.find() is None, reason="WindNinja is not installed")
def test_windninja_over_flat_ground_and_a_hill():
    flat = terrain.from_function(lambda x, y: np.zeros_like(x), 1.0, 36.0, half_km=3.0, res=100.0)
    r = windninja._flow(fields.FlowContext(grid=flat, centres=[0.0], height_m=80.0))
    assert r.ratio == pytest.approx(1.0, abs=0.01)
    hill = terrain.from_function(lambda x, y: 200 * np.exp(-(x ** 2 + y ** 2) / 600.0 ** 2), 1.0, 36.0, half_km=3.0, res=100.0)
    r = windninja._flow(fields.FlowContext(grid=hill, centres=[270.0], height_m=80.0, mast_xy=(-2500.0, 0.0)))
    assert float(hill.sample(0.0, 0.0, r.ratio[0])) > 1.05


# ---------- where the map can be trusted ----------

def test_the_uncertainty_map_is_the_energy_steps_own_rule():
    from bohemian_wind.energy import budget
    from bohemian_wind.flow import confidence as cf
    g = terrain.from_function(lambda x, y: 0.02 * x, 1.0, 36.0, half_km=6.0, res=200.0)
    X, _ = g.mesh()
    ws = 7.0 * (1 + X / 1e5)
    r = cf.uncertainty_map(g, ws, [{"x": 0.0, "y": 0.0}])
    i, j = g.index(4000.0, 3000.0)
    assert r["pct"][i, j] == pytest.approx(budget.horizontal_pct(5.0, 80.0, float(ws[i, j]) / 7.0), rel=1e-6)
    assert r["pct"][g.index(0.0, 0.0)] == pytest.approx(budget.H_BASE_PCT)
    two = cf.uncertainty_map(g, ws, [{"x": 0.0, "y": 0.0}, {"x": 4000.0, "y": 3000.0}])
    assert two["pct"][i, j] == pytest.approx(budget.H_BASE_PCT) and two["nearest"][i, j] == 1 and (two["pct"] <= r["pct"] + 1e-9).all()


def test_steep_ground_round_a_cell_is_counted_as_the_point_check_counts_it():
    from bohemian_wind.flow import confidence as cf
    g = terrain.from_function(lambda x, y: 900 * np.exp(-((x - 2000) ** 2 + y ** 2) / 800.0 ** 2), 1.0, 36.0, half_km=8.0, res=100.0)
    m = cf.steep_share_map(g)
    for x, y in ((0.0, 0.0), (2000.0, 0.0), (-3000.0, 1000.0)):
        assert float(m[g.index(x, y)]) == pytest.approx(float(g.steep_share_round(x, y)[0]), abs=0.6)
    assert cf.terrain_class(float(m[g.index(2000.0, 0.0)]), 800) == "complex" and cf.terrain_class(0.0, 20) == "flat" and cf.terrain_class(0.0, 90) == "rolling" and cf.terrain_class(5.0, 90) == "hilly"


def test_the_tool_draws_it_and_names_a_place_for_one_more_mast(tmp_path):
    from bohemian_wind import toolbox
    r = toolbox.run("map_confidence", example=True, out=tmp_path / "a", log=lambda m: None)["result"]
    d = r["data"]
    assert (tmp_path / "a" / "wind_map_uncertainty.png").is_file() and d["next_mast"]["mean_then_pct"] < d["next_mast"]["mean_now_pct"] and len(d["turbines"]) == 10
