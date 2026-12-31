"""Two flow maps and two wake engines set against each other.
Run: python -m pytest tests/test_model_compare.py -q"""
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import toolbox  # noqa: E402


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    pytest.importorskip("py_wake")
    from bohemian_wind import demo
    p = demo.create(tmp_path_factory.mktemp("cmp") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    return p


def test_a_flow_method_against_itself_gives_zero_and_blank_cells_stay_blank(project, tmp_path):
    rec = toolbox.run("flow_compare", {"project": str(project.folder), "a": "linear", "b": "linear"}, out=tmp_path / "same")
    d = rec["result"]["data"]
    assert d["max_abs_pct"] == 0.0 and d["agree_share_pct"] == 100.0 and d["look_share_pct"] == 0.0 and d["blank_share_pct"] == 0.0
    assert "no difference anywhere" in rec["result"]["headline"] and (tmp_path / "same" / "difference_map.png").stat().st_size > 5000
    # another roughness: a difference away from the reference point, none at it; every turbine is in the table
    rec = toolbox.run("flow_compare", {"project": str(project.folder), "a": "linear", "b": "linear", "z0_b": 0.5}, out=tmp_path / "rough")
    d = rec["result"]["data"]
    assert 0 < d["max_abs_pct"] < 15 and d["points"][0]["diff_pct"] == 0.0 and len(d["points"]) == 1 + project.result("layout")["n_placed"]
    assert rec["models"]["flow:linear"]
    # a second map that covers only part of the first: the rest is blank, not filled and not counted
    from bohemian_wind.flow import compare, fields
    wf = project.wind_field(120.0)
    half = float(wf.grid.x[-1]) / 2
    ry, rx = wf.grid.crop_slices(half)
    small = fields.WindField(grid=wf.grid.crop(half), height_m=wf.height_m, centres=wf.centres, ratio=wf.ratio[:, ry, rx],
                             mean_ws=wf.mean_ws[ry, rx] * 1.1, mast_mean_ws=wf.mast_mean_ws, engine="linear")
    r = compare.compare(wf, small)
    assert 60 < r["blank_share_pct"] < 80 and np.isnan(r["_pct"][0, 0]) and r["mean_diff_pct"] == pytest.approx(10.0, abs=1e-6)
    with pytest.raises(compare.CompareError, match="different heights"):
        compare.compare(wf, fields.WindField(grid=wf.grid, height_m=80.0, centres=wf.centres, ratio=wf.ratio, mean_ws=wf.mean_ws,
                                             mast_mean_ws=1.0, engine="linear"))


def test_two_wake_engines_read_the_same_wind_and_part_only_on_the_wakes(project, tmp_path):
    pytest.importorskip("floris")
    rec = toolbox.run("wake_compare", {"project": str(project.folder), "first": "jensen075", "second": "floris_jensen"}, out=tmp_path / "w")
    d = rec["result"]["data"]
    assert d["gross_second_gwh"] == pytest.approx(d["gross_first_gwh"], rel=0.005)        # same wind, same curve
    assert len(d["turbines"]) == project.result("layout")["n_placed"] and "floris" in rec["versions"]
    assert rec["models"]["wake:floris_jensen"] and rec["label"] == "Experimental"


def test_the_comparison_opens_with_two_models_that_come_with_the_program(project, tmp_path, monkeypatch):
    """Found on 31 December 2026 on a Windows laptop: the form opened with a FLORIS model, which the setup does not hold, and its own
    example stopped at once."""
    from bohemian_wind import models, workflows
    for name in ("floris", "foxes"):
        monkeypatch.setitem(sys.modules, name, None)                         # as on a computer where nobody has installed them
    second = next(p for p in toolbox.get("wake_compare").params if p.key == "second")
    assert models.get("wake", second.default).bundled and models.get("wake", second.default).available()[0]
    r = toolbox.run("wake_compare", {}, out=tmp_path / "own", log=lambda m: None, example=True)["result"]
    assert r["data"]["first"] == "niayifar" != r["data"]["second"] and r["data"]["wake_loss_second_pct"] != r["data"]["wake_loss_first_pct"]
    assert all(("(not part of the setup)" in w) == (not models.get("wake", k).bundled) for k, w in second.words.items())
    # a layout made with that very model is compared with another one, and the same model twice is said to be the same
    assert "second" not in workflows.prefill(project, "wake_compare")
    monkeypatch.setitem(project.result("layout"), "wake_model", "jensen075")
    assert workflows.prefill(project, "wake_compare")["second"] == "niayifar"
    same = toolbox.run("wake_compare", {"project": str(project.folder), "first": "jensen075"}, out=tmp_path / "same", log=lambda m: None)["result"]
    assert same["data"]["wake_loss_first_pct"] == same["data"]["wake_loss_second_pct"] and "are the same one" in same["cautions"][0]


def test_every_tool_opens_with_models_that_come_with_the_program():
    from bohemian_wind import models
    models._load()
    outside = {k for (_, k), m in models._REGISTRY.items() if not m.bundled}
    assert outside and not [(t["key"], p["key"]) for t in toolbox.listing() for p in t["params"] if str(p["default"]) in outside]


def test_the_same_jensen_wake_in_both_engines_on_a_tight_row():
    pytest.importorskip("floris")
    pytest.importorskip("py_wake")
    from bohemian_wind.energy import floris_engine, wakes
    from bohemian_wind.energy.turbine import Turbine, generic_model
    t = Turbine("Generic 4 MW", 4000, 130, 110)
    wt = generic_model(t, 1.225, 0.1)
    centres = np.arange(0, 360, 30.0)
    f = np.r_[np.full(9, 0.02), 0.78, np.full(2, 0.02)]                     # mostly from the west, along the row
    A, k = np.full(12, 9.0), np.full(12, 2.0)
    x, y = np.arange(5) * 5 * 130.0, np.zeros(5)
    g1, n1 = wakes.simulate(wakes.site_for(np.ones((5, 12)), centres, f, A, k, 0.1), wt, x, y, "jensen075")
    g2, n2 = floris_engine.simulate(wt, 110, 130, x, y, centres, f, A, k, 0.1, "floris_jensen")
    assert g2.sum() == pytest.approx(g1.sum(), rel=0.005)
    l1, l2 = 1 - n1.sum() / g1.sum(), 1 - n2.sum() / g2.sum()
    assert 0.10 < l1 < 0.35 and l2 == pytest.approx(l1, rel=0.2)             # one wake law, two programs
    assert np.argmin(n1) != 0 and np.argmin(n2) != 0 and n2[0] == pytest.approx(g2[0], rel=0.03)
    from bohemian_wind import models
    assert models.get("wake", "floris_gauss").label == "Experimental" and models.default("wake") == "niayifar"


def test_foxes_gives_the_same_jensen_wake_and_a_gaussian_wake_near_pywakes_on_the_same_row():
    pytest.importorskip("foxes")
    pytest.importorskip("py_wake")
    from bohemian_wind import models
    from bohemian_wind.energy import foxes_engine, wakes
    from bohemian_wind.energy.turbine import Turbine, generic_model
    t = Turbine("Generic 4 MW", 4000, 130, 110)
    wt = generic_model(t, 1.225, 0.1)
    centres = np.arange(0, 360, 30.0)
    f = np.r_[np.full(9, 0.02), 0.78, np.full(2, 0.02)]
    A, k = np.full(12, 9.0), np.full(12, 2.0)
    x, y = np.arange(5) * 5 * 130.0, np.zeros(5)
    site = wakes.site_for(np.ones((5, 12)), centres, f, A, k, 0.1)
    g1, n1 = wakes.simulate(site, wt, x, y, "jensen075")
    g2, n2 = foxes_engine.simulate(wt, 110, 130, x, y, centres, f, A, k, 0.1, "foxes_jensen")
    assert g2.sum() == pytest.approx(g1.sum(), rel=0.005)                     # the same curve and wind: the same gross energy
    l1, l2 = 1 - n1.sum() / g1.sum(), 1 - n2.sum() / g2.sum()
    assert l2 == pytest.approx(l1, rel=0.2) and n2[0] == pytest.approx(g2[0], rel=0.03)
    g3, n3 = wakes.simulate(site, wt, x, y, "niayifar")
    g4, n4 = foxes_engine.simulate(wt, 110, 130, x, y, centres, f, A, k, 0.1, "foxes_gauss")
    l3, l4 = 1 - n3.sum() / g3.sum(), 1 - n4.sum() / g4.sum()
    assert 0.05 < l4 < 0.40 and l4 == pytest.approx(l3, rel=0.35)            # one family of wake, two programs, no added turbulence
    assert models.get("wake", "foxes_gauss").label == "Experimental" and models.default("wake") == "niayifar"
