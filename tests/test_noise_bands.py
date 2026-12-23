"""Noise in octave bands: published test cases, other calculations of the same method, and cases with known answers.
Run: python -m pytest tests/test_noise_bands.py -q"""
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import models, terrain as tr, toolbox  # noqa: E402
from bohemian_wind.environment import contours, noise, noise_bands as nb  # noqa: E402

# ISO/TR 17534-3:2015, test cases T01 to T08: a point source of 93 dB in every band, 1 m high at (10, 10), a receiver 4 m
# high at (200, 50), 20 °C and 70 %. Expected dB(A) by band and in all, as a public declaration of conformity prints them.
DP = math.hypot(190.0, 40.0)
CASES = {"T01": ([13.70, 23.76, 31.10, 36.17, 38.95, 39.37, 36.47, 23.94], 44.29), "T02": ([13.70, 20.07, 24.42, 30.00, 36.11, 37.53, 34.63, 22.10], 41.53),
         "T03": ([13.70, 16.38, 17.73, 23.83, 33.27, 35.69, 32.79, 20.26], 39.14), "T04": ([13.70, 20.14, 26.63, 32.84, 36.95, 37.77, 34.87, 22.35], 42.23),
         "T05": ([8.70, 18.76, 26.11, 31.18, 33.95, 34.37, 31.48, 18.95], 39.30), "T06": ([13.68, 19.55, 21.10, 26.04, 34.82, 37.03, 34.13, 21.58], 40.59),
         "T07": ([9.16, 19.22, 26.57, 31.63, 34.41, 34.83, 31.92, 19.37], 39.75), "T08": ([8.66, 14.75, 21.12, 25.81, 27.26, 27.21, 22.04, 6.92], 32.48)}
POINTS = (np.arange(2000) + 0.5) / 2000


def at(name, rise, factors, band=None):
    """The level of a case: rise, how much higher the receiver stands than the source, both above the sea."""
    d = math.hypot(DP, rise)
    a_gr = nb.ground(np.array(DP), np.array(1.0), np.array(4.0), *factors)
    lv = 93.0 - 20.0 * math.log10(d) - 11.0 - nb.air_absorption(20.0, 70.0) * d / 1000.0 - a_gr + nb.A_WEIGHT
    if band is not None:
        lv = lv - np.maximum(nb.barrier(band, d) - np.maximum(a_gr, 0.0), 0.0)
    want, total = CASES[name]
    assert np.allclose(lv, want, atol=0.05), (name, np.round(lv - want, 3))
    assert float(nb.add(lv)) == pytest.approx(total, abs=0.05), name


def along(g1, g2, g3):
    x = 10.0 + 190.0 * POINTS                                            # three kinds of ground, with edges at x = 50 and 150
    return nb.region_factors(POINTS, np.where(x < 50, g1, np.where(x < 150, g2, g3)), np.array(DP), 1.0, 4.0)


def test_the_published_cases_on_flat_and_rising_ground():
    for name, g in (("T01", 0.0), ("T02", 0.5), ("T03", 1.0)):
        at(name, 3.0, (g, g, g))
    at("T04", 3.0, along(0.2, 0.5, 0.9))
    at("T06", 13.0, along(0.9, 0.5, 0.2))                                # the receiver stands on ground 10 m higher


def test_the_published_case_with_a_long_wall():
    u = np.linalg.solve(np.array([[190.0, -165.0], [40.0, 420.0]]), np.array([90.0, 230.0]))[0]       # where the way crosses the wall
    t = np.sort(np.r_[POINTS, u])
    heights = np.where(t == u, 6.0, 0.0)
    band = nb.rubber_band(t, heights, DP, 1.0, 4.0)
    assert int(band["edges"]) == 1
    at("T08", 3.0, along(0.9, 0.5, 0.2), band)


def test_the_single_band_formula_of_the_screening_against_two_published_cases():
    """The alternative ground attenuation, which noise.py uses at 500 Hz, here for every band."""
    for name, rise, hm in (("T05", 3.0, 2.5), ("T07", 13.0, 5.0)):
        lv = noise.level(93.0 + nb.A_WEIGHT, math.hypot(DP, rise), DP, 1.0, 4.0, hm, nb.air_absorption(20.0, 70.0))
        assert np.allclose(lv, CASES[name][0], atol=0.05) and float(nb.add(lv)) == pytest.approx(CASES[name][1], abs=0.05)


def test_air_absorption_against_the_tables_of_the_standard_and_of_the_danish_order():
    table = {(10, 70): (0.1, 0.4, 1.0, 1.9, 3.7, 9.7, 32.8, 117), (20, 70): (0.1, 0.3, 1.1, 2.8, 5.0, 9.0, 22.9, 76.6), (30, 70): (0.1, 0.3, 1.0, 3.1, 7.4, 12.7, 23.1, 59.3),
             (15, 20): (0.3, 0.6, 1.2, 2.7, 8.2, 28.2, 88.8, 202), (15, 50): (0.1, 0.5, 1.2, 2.2, 4.2, 10.8, 36.2, 129), (15, 80): (0.1, 0.3, 1.1, 2.4, 4.1, 8.3, 23.7, 82.8)}
    for (t, h), want in table.items():
        got = nb.air_absorption(t, h)
        assert all(abs(g - w) <= 0.05 + 0.003 * w for g, w in zip(got, want)), (t, h, got)       # the rounding of the table (4.151 is printed 4.1)
    assert np.allclose(nb.air_absorption(10, 80), nb.AIR_10_80, rtol=0.02, atol=0.01)
    assert nb.pressure_kpa(0) == pytest.approx(101.325) and nb.pressure_kpa(2000) == pytest.approx(79.5, abs=0.1)
    with pytest.raises(ValueError, match="humidity"):
        nb.air_absorption(20, 0)


def test_the_two_screening_formulas_against_a_printed_table():
    """Five walls worked out in an open article on the editions of 1996 and 2024: D_z at 500 Hz (c = 343 m/s)."""
    def dz(top, near, far, edition):
        hs, hr, dp = 0.5, 4.0, near + far
        first, last, d = math.hypot(near, top - hs), math.hypot(far, hr - top), math.hypot(dp, hr - hs)
        z = (first + last - d) * (1.0 if top > hs + (hr - hs) * near / dp else -1.0)
        return round(float(nb.barrier({"edges": 1, "first": first, "last": last, "between": 0.0, "longer": z}, d, edition, 343.0, (500,))[0]), 1)
    for top, near, far, new, old in ((4.0, 20, 30, 8.7, 8.8), (8.0, 30, 470, 10.9, 11.2), (2.5, 20, 280, 3.7, 5.4), (2.5, 20, 980, 0.4, 4.8)):
        assert (dz(top, near, far, 2024), dz(top, near, far, 1996)) == (new, old)
    grazing = 0.5 + 3.5 * 20 / 300 - 0.13
    assert (dz(grazing, 20, 280, 2024), dz(grazing, 20, 280, 1996)) == pytest.approx((1.3, 4.8), abs=0.1)
    # never more than 20 dB over one edge and 25 dB over several
    high = {"edges": np.array([1, 2]), "first": np.full(2, 500.0), "last": np.full(2, 500.0), "between": np.array([0.0, 300.0]), "longer": np.full(2, 200.0)}
    assert np.allclose(nb.barrier(high, np.full(2, 1000.0))[:, -1], [20.0, 25.0])


def test_the_rubber_band_over_hills():
    t = np.linspace(0, 1, 101)[1:-1]
    x = 1000.0 * t
    two = np.where(np.isclose(x, 300), 80.0, np.where(np.isclose(x, 600), 60.0, 0.0))
    b = nb.rubber_band(t, np.stack([two, 0 * x, np.where(np.isclose(x, 500), 40.0, 0.0)]), 1000.0, 50.0, 4.0)
    assert b["edges"].tolist() == [2, 0, 1] and b["longer"][1] == 0
    parts = (math.hypot(300, 30), math.hypot(300, 20), math.hypot(400, 56))
    assert (b["first"][0], b["between"][0], b["last"][0]) == pytest.approx(parts)
    assert b["longer"][0] == pytest.approx(sum(parts) - math.hypot(1000, 46))
    # a hill below the line between the two tops touches nothing, and the way back is as long as the way there
    b3 = nb.rubber_band(t, np.where(np.isclose(x, 450), 65.0, two), 1000.0, 50.0, 4.0)
    back = nb.rubber_band(t, two[::-1], 1000.0, 4.0, 50.0)
    assert int(b3["edges"]) == 2 and float(back["longer"]) == pytest.approx(float(b["longer"][0]))


def test_against_the_iso_model_of_pywake_on_flat_ground():
    iso = pytest.importorskip("py_wake.noise_models.iso")
    g = tr.from_function(lambda x, y: 0 * x, 0.0, 0.0, half_km=3, res=100)
    T = [{"id": "A", "x": 0.0, "y": 0.0}, {"id": "B", "x": 400.0, "y": -300.0}]
    R = [{"name": "a", "x": 600.0, "y": 100.0}, {"name": "b", "x": -900.0, "y": 1200.0}]
    use = [0, 1, 2, 3, 4, 5, 7]                                          # PyWake has no ground effect of its own at 4 kHz
    lw = nb.generic(105.0)
    lw[7] = 80.0
    for factor in (0.0, 0.5, 1.0):
        m = nb.METHODS["iso_1996"]
        mine = nb.levels(nb.transfer(nb.paths(g, T, R, 110.0, 150.0, 4.0), m, g=factor), lw)["by_band"][:, use]
        f = nb.EXACT[use]
        pw = iso.ISONoiseModel(np.array([0.0, 400.0]), np.array([0.0, -300.0]), 110.0, f, np.tile(lw[use], (2, 1)))
        other = np.zeros((2, 7))
        ground = pw.ground_eff
        pw.ground_eff = lambda *a: _at_nominal(pw, ground, a, use)       # its ground effect wants the round names of the bands
        other = np.asarray(pw(np.array([600.0, -900.0]), np.array([100.0, 1200.0]), 4.0, 101325.0, 10.0, 70.0, factor)[1]).reshape(2, 7)
        assert np.allclose(np.maximum(mine, -60.0), np.maximum(other, -60.0), atol=0.05), (factor, np.round(mine - other, 3))


def _at_nominal(model, ground, args, use):
    keep, model.freqs = model.freqs, np.array([float(nb.BANDS[i]) for i in use])
    try:
        return ground(*args)
    finally:
        model.freqs = keep


def flat(half_km=4, res=50):
    return tr.from_function(lambda x, y: 1000.0 + 0 * x, 0.0, 36.0, half_km=half_km, res=res)


ONE = [{"id": "T1", "x": 0.0, "y": 0.0}]


def test_the_named_methods_by_hand():
    g, home = flat(), [{"name": "h", "x": 800.0, "y": 0.0}]
    lw = nb.generic(105.0)
    assert float(nb.add(lw)) == pytest.approx(105.0)

    def level(key, **kw):
        m = nb.METHODS[key]
        return nb.levels(nb.transfer(nb.paths(g, ONE, home, 120.0, 160.0, m.receiver_m), m, **kw), lw)["by_band"][0]
    de = lw - 20 * math.log10(math.hypot(800, 116)) - 11 + 3 - nb.air_absorption(10, 70) * math.hypot(800, 116) / 1000        # German: 3 dB louder, air at 10 °C and 70 %
    assert np.allclose(level("interim_2015")[:7], de[:7], atol=1e-6)
    dk = lw - 10 * math.log10(800 ** 2 + 118.5 ** 2) - 11 + 1.5 - np.array(nb.AIR_10_80) * math.hypot(800, 118.5) / 1000
    assert np.allclose(level("denmark_onshore")[:7], dk[:7], atol=1e-6)
    uk = 105 - 20 * math.log10(math.hypot(800, 116)) - 11 + 3 - 1.0 * math.hypot(800, 116) / 1000                             # no bands known: 1 dB/km for all
    assert float(nb.add(level("ioa_2013_no_bands"))) == pytest.approx(uk, abs=1e-6)
    assert np.allclose(level("iso_1996"), level("ioa_2013"))                                                                  # the same on flat ground
    # the long-term correction: nothing within 10 (hs + hr) = 1,240 m, then growing towards C0
    assert np.allclose(level("iso_1996", c0=2.0), level("iso_1996"))
    m = nb.METHODS["iso_1996"]
    p = nb.paths(g, ONE, [{"name": "far", "x": 2480.0, "y": 0.0}], 120.0, 160.0, 4.0)
    assert np.allclose(nb.transfer(p, m) - nb.transfer(p, m, c0=2.0), 1.0)
    # the 2024 edition: the ground counts in full when source or receiver is low, and hardly when both are high and near
    low, high = (nb.ground(np.array(dp), np.array(hs), np.array(hr), 0, 0, 0, 2024)[3] for dp, hs, hr in ((1000.0, 120.0, 4.0), (5.0, 120.0, 110.0)))
    assert low == pytest.approx(nb.ground(np.array(1000.0), np.array(120.0), np.array(4.0), 0, 0, 0)[3], abs=0.01)
    assert high == pytest.approx(-10 * math.log10(1 + (10 ** 0.3 - 1) * (25 + 10 ** 2) / (25 + 230 ** 2)), abs=1e-9) and abs(high) < 0.02


def test_hills_and_valleys_by_the_method_that_is_named():
    home = [{"name": "h", "x": 1500.0, "y": 0.0}]
    ridge = tr.from_function(lambda x, y: 1000.0 + 250.0 * np.exp(-((x - 750.0) / 120.0) ** 2), 0.0, 36.0, half_km=3, res=20)
    valley = tr.from_function(lambda x, y: 1000.0 - 150.0 * np.exp(-((x - 750.0) / 400.0) ** 2), 0.0, 36.0, half_km=3, res=20)
    lw = nb.generic(105.0)

    def total(grid, key, **kw):
        m = nb.METHODS[key]
        return float(nb.levels(nb.transfer(nb.paths(grid, ONE, home, 120.0, 160.0, m.receiver_m), m, **kw), lw)["total"][0])
    assert total(ridge, "ioa_2013") - total(ridge, "ioa_2013", screening="none") == pytest.approx(-2.0)
    assert total(valley, "ioa_2013") - total(valley, "ioa_2013", valley=False) == pytest.approx(3.0)
    assert total(valley, "ioa_2013", g=0.0) - total(valley, "ioa_2013", g=0.0, valley=False) == pytest.approx(1.5)
    full = total(ridge, "iso_1996", screening="none") - total(ridge, "iso_1996")
    assert 8.0 < full < 25.0                                                                             # the standard alone lets a hill take off this much
    assert 2.0 < total(ridge, "iso_2024", screening="none") - total(ridge, "iso_2024") <= 3.0 + 1e-9          # with the limit for turbines
    assert total(ridge, "denmark_onshore") == pytest.approx(total(ridge, "denmark_onshore", screening="none"))
    # and the same corrections as the single-band screening finds
    p = nb.paths(ridge, ONE, home, 120.0, 160.0, 4.0)
    assert p["tip_hidden"].all() and p["edges"][0, 0] >= 1


def test_a_hill_that_takes_too_much_off_is_said():
    from bohemian_wind.toolbox.noise_bands import hills_words
    ridge = tr.from_function(lambda x, y: 1000.0 + 250.0 * np.exp(-((x - 750.0) / 120.0) ** 2), 0.0, 36.0, half_km=3, res=20)
    lw = nb.generic(105.0)
    p = nb.paths(ridge, ONE, [{"name": "h", "x": 1500.0, "y": 0.0}, {"name": "clear", "x": -1500.0, "y": 0.0}], 120.0, 160.0, 4.0)
    for key, own, said in (("interim_2015", {}, True), ("interim_2015", {"screening_max": 2.0}, False), ("ioa_2013", {}, False), ("iso_2024", {}, False)):
        words = hills_words(p, nb.METHODS[key], own, lw, nb.levels(nb.transfer(p, nb.METHODS[key], **own), lw)["total"])
        assert bool(words) == said and (not said or "at 1 home." in words)


def test_hard_ground_from_a_map_counts_by_stretch():
    g = flat()
    X, _ = g.mesh()
    home = [{"name": "h", "x": 3900.0, "y": 0.0}]                         # beyond 30 (hs + hr): all three stretches
    m = nb.METHODS["iso_1996"]
    soft, water, near = (nb.transfer(nb.paths(g, ONE, home, 80.0, 100.0, 4.0, hard=h), m, g=1.0) for h in (np.zeros(g.shape, bool), np.ones(g.shape, bool), X > 3780.0))
    assert np.allclose(soft, nb.transfer(nb.paths(g, ONE, home, 80.0, 100.0, 4.0), m, g=1.0))
    assert np.allclose(water, nb.transfer(nb.paths(g, ONE, home, 80.0, 100.0, 4.0), m, g=0.0))
    assert (near[0, 0, 1:] > soft[0, 0, 1:]).all() and (near[0, 0, 1:] < water[0, 0, 1:]).all()           # only the 120 m by the home are hard


def test_the_map_agrees_with_the_homes():
    hills = tr.from_function(lambda x, y: 900.0 + 80.0 * np.sin(x / 700.0) * np.cos(y / 900.0), 0.0, 36.0, half_km=3, res=25)
    T = ONE + [{"id": "T2", "x": 500.0, "y": 300.0}]
    rng = np.random.default_rng(1)
    homes = [{"name": str(i), "x": float(x), "y": float(y)} for i, (x, y) in enumerate(rng.uniform(-2500, 2500, (60, 2)))]
    m, lw = nb.METHODS["ioa_2013"], nb.generic(105.0)
    want = nb.levels(nb.transfer(nb.paths(hills, T, homes, 120.0, 150.0, 4.0), m, valley=False, screening="none"), lw)["total"]
    field = nb.on_grid(hills, T, lw, 120.0, 150.0, m, valley=False, screening="none")
    got = hills.sample([h["x"] for h in homes], [h["y"] for h in homes], field)
    assert np.abs(got - want).max() < 0.3
    lines = contours.isolines(hills, field, [40.0])
    lon, lat = np.array(lines["features"][0]["geometry"]["coordinates"]).T
    x, y = hills.to_xy(lat, lon)
    assert np.allclose(hills.sample(x, y, field), 40.0, atol=0.15)


def test_spectra_are_read_in_the_ways_people_keep_them(tmp_path):
    a = tmp_path / "a.csv"
    a.write_text("band_hz,level_db\n" + "".join(f"{b},{v}\n" for b, v in zip(nb.BANDS, (85, 93, 97, 99, 99, 96, 90, 78))), encoding="utf-8")
    one = nb.read_spectra(a)[0]
    assert one["levels"].tolist() == [85, 93, 97, 99, 99, 96, 90, 78] and one["total"] == pytest.approx(10 * math.log10(sum(10 ** (v / 10) for v in one["levels"])))
    raw = nb.read_spectra(a, "none")[0]
    assert np.allclose(raw["levels"] - one["levels"], nb.A_WEIGHT)
    b = tmp_path / "b.csv"
    thirds = [t for k in range(8) for t in [q for q, i in nb.THIRDS.items() if i == k]]
    b.write_text("mode;wind_speed;" + ";".join(map(str, thirds)) + "\nquiet;6;" + ";".join(["90,0"] * 24) + "\nfull;8;" + ";".join(["92,0"] * 24) + "\n", encoding="utf-8")
    two = nb.read_spectra(b)
    assert [(r["mode"], r["ws"]) for r in two] == [("quiet", 6.0), ("full", 8.0)] and np.allclose(two[0]["levels"], 90.0 + 10 * math.log10(3))
    for text, says in (("band_hz,level_db\n63,85\n125,93\n", "at least five"), ("x,y\n1,2\n", "not a spectrum"), ("band_hz,level_db\n" + "".join(f"{q},45\n" for q in nb.BANDS), "no wind turbine"),
                       ("63,125,250,500,1000\n80,90,x,99,98\n", "not a number")):
        a.write_text(text, encoding="utf-8")
        with pytest.raises(ValueError, match=says):
            nb.read_spectra(a)
    s = nb.generic(105.0)
    assert float(nb.add(s)) == pytest.approx(105.0) and s[7] == nb.NONE and float(nb.add(np.array(nb.GENERIC))) == pytest.approx(0.0, abs=0.02)     # published against its total


def test_the_tool_alone_and_what_it_says(tmp_path):
    r = toolbox.run("noise_bands", {}, out=tmp_path / "o", example=True, log=lambda m: None)
    d = r["result"]["data"]
    assert d["method"] == "ioa_2013" and d["n_receptors"] == 6 and set(d["by_method_at_the_loudest"]) == {*nb.METHODS, "single"}
    assert r["models"] == {"noise:octave_bands": "1", "noise:iso9613": "1"} and "check the current rule" in r["result"]["tables"][1]["note"]
    assert all((tmp_path / "o" / f["file"]).is_file() for f in r["result"]["files"]) and len(r["result"]["files"]) == 5
    assert json.loads((tmp_path / "o" / "noise_lines.geojson").read_text())["features"]
    lv = [h["level_dba"] for h in d["homes"]]
    assert lv == sorted(lv, reverse=True)
    # no spectrum: said, and the total holds; a choice against the document: said
    r2 = toolbox.run("noise_bands", {**{k: v for k, v in r["inputs"].items() if k in ("turbines", "homes")}, "terrain": "flat", "map": False, "ground_factor": 0.0, "sound_power_dba": 106},
                     out=tmp_path / "o2", log=lambda m: None)
    said = " ".join(r2["result"]["cautions"])
    assert "No spectrum was given" in said and "ground factor" in said and "It is no turbine's own" in " ".join(r2["result"]["notes"])
    text = json.dumps(r["result"]).lower()
    assert "compliant" not in text and "approved" not in text


def test_every_method_names_its_document_and_the_catalogue_its_evidence():
    for m in nb.METHODS.values():
        assert m.source and any(c.isdigit() for c in m.where) and m.says and m.screening in ("iso", "tip", "none")
    c = models.get("noise", "octave_bands")
    assert c.label == "Calculation-verified" and not c.default and "17534-3" in c.evidence and models.default("noise") == "iso9613"
