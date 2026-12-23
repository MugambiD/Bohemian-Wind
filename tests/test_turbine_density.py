"""Power curves in the site's air, and the energy of a library turbine, against hand figures, closed forms and PyWake.
Run: python -m pytest tests/test_turbine_density.py -q"""
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import models  # noqa: E402
from bohemian_wind.turbines import TurbineError, density, energy, invented, library  # noqa: E402
from bohemian_wind.turbines.definition import Table, cp_of  # noqa: E402


def smooth(rho=None):
    """The invented turbine: its power depends on density x speed cubed alone, so the exact answer is known at any density."""
    return invented.turbine(densities=(0.95, 1.075, 1.225) if rho is None else rho)


def test_the_plain_scaling_is_exact_where_power_depends_on_density_times_speed_cubed():
    t = smooth((1.225,))
    for rho in (0.90, 1.0, 1.15, 1.30):
        c = density.at_density(t, rho)
        inside = (c.ws > c.cut_in) & (c.ws < c.cut_out)
        assert np.allclose(c.power_kw[inside], invented.power(c.ws[inside], 4000.0, 150.0, rho), atol=0.01)
        assert np.allclose(c.ct[inside], invented.thrust(c.power_kw[inside], c.ws[inside], 150.0, rho), atol=2e-4)
        assert c.cut_in == 3.0 and c.cut_out == 25.0 and c.power([2.99, 25.01]).tolist() == [0.0, 0.0]


def test_the_plain_scaling_is_pywakes_own():
    pytest.importorskip("py_wake")
    from py_wake.wind_turbines.power_ct_functions import DensityCompensation, PowerCtTabular
    t = library.get("reference:iea-3.4-130").turbine
    tab = t.mode().tables[0]
    wake = PowerCtTabular(tab.ws, tab.power_kw, "kW", tab.ct, additional_models=[DensityCompensation(1.225)])
    v = np.arange(5.0, 23.0, 0.25)                                    # away from the ends, where the two treat cut-in and cut-out in their own way
    for rho in (0.95, 1.10):
        c = density.at_density(t, rho)
        assert np.allclose(c.power(v), wake(v, run_only=0, Air_density=rho) / 1000.0, atol=1e-6)
        assert np.allclose(c.thrust(v), wake(v, run_only=1, Air_density=rho), atol=1e-9)


def test_between_two_tables_and_beyond_them():
    t = smooth()
    at = density.at_density(t, 1.0)
    assert "read between the tables for 0.95 and 1.075" in at.how and not at.notes
    # by hand at 6 m/s, far below rated: power is linear in density, 0.44 x half x 1.0 x area x 6 cubed
    assert at.power(6.0) == pytest.approx(0.44 * 0.5 * 1.0 * np.pi * 75 ** 2 * 216 / 1000, rel=1e-4)
    a, b = (dict(zip(x.ws, x.power_kw)) for x in t.mode().tables[:2])
    assert at.power(9.0) == pytest.approx(0.6 * a[9.0] + 0.4 * b[9.0])          # (1.0 - 0.95) / 0.125 = 0.4
    exact = density.at_density(t, 1.075)
    assert "as it stands" in exact.how and np.array_equal(exact.power_kw, t.mode().tables[1].power_kw)
    out = density.at_density(t, 0.75)
    assert "the table for 0.95" in out.how and any("carried 0.20 kg/m³" in n for n in out.notes)


@pytest.mark.parametrize("method", ["iec", "refined"])
def test_no_overshoot_and_the_power_coefficient_is_kept(method):
    for t in (smooth((1.225,)), library.get("reference:nrel-6-170").turbine, library.get("reference:iea-15-240").turbine):
        tab = t.mode().tables[0]
        for rho in np.linspace(0.80, 1.35, 12):
            v = density.verify(t, tab, rho, method)
            assert v["overshoot_kw"] == 0.0 and v["speeds_rise"] and v["highest_cp_after"] < 16 / 27, (t.name, rho)
            c = density.at_density(t, rho, method=method)
            assert c.power_kw.max() <= max(tab.power_kw) + 1e-9
            if method == "iec":
                assert v["cp_change_below_rated"] < 1e-9 and v["highest_cp_after"] == pytest.approx(v["highest_cp_before"], abs=1e-9)


def test_the_refined_exponent_by_hand():
    assert density.exponent([5.0, 7.5, 10.0, 12.5, 15.0], "refined") == pytest.approx([1 / 3, 1 / 3, 1 / 2, 2 / 3, 2 / 3])
    assert density.exponent([5.0, 15.0]) == pytest.approx([1 / 3, 1 / 3])
    # as windpowerlib writes it: v / 15 - 1 / 6 between the two speeds
    v = np.linspace(7.5, 12.5, 11)
    assert density.exponent(v, "refined") == pytest.approx(v / 15 - 1 / 6)
    ws, p, _ = density.scaled(Table(1.225, [5.0, 10.0, 15.0], [500.0, 3000.0, 4000.0]), 1.0, "refined")
    assert ws == pytest.approx([5 * 1.225 ** (1 / 3), 10 * 1.225 ** 0.5, 15 * 1.225 ** (2 / 3)]) and list(p) == [500.0, 3000.0, 4000.0]
    # thinner air: the refined way gives less than the plain one near rated, and the same below 7.5 m/s
    t = smooth((1.225,))
    a, b = density.at_density(t, 1.0), density.at_density(t, 1.0, method="refined")
    assert b.power(11.0) < a.power(11.0) - 50 and b.power(6.0) == pytest.approx(a.power(6.0))


def test_a_stall_regulated_turbine_follows_the_density_at_every_speed():
    t = smooth((1.225,))
    t.regulation = "stall"
    c = density.at_density(t, 1.0)
    tab = t.mode().tables[0]
    assert np.allclose(c.power_kw, np.array(tab.power_kw) / 1.225) and "stall" in c.how
    assert cp_of(c.power(8.0), 8.0, t.area, 1.0) == pytest.approx(cp_of(np.interp(8.0, tab.ws, tab.power_kw), 8.0, t.area, 1.225))


def closed_form_mwh(ws, p, A, k, hours=8766.0):
    """The mean of a curve of straight lines under a Weibull wind, without any steps in wind speed: by parts, the mean is the
    sum of each line's slope times the integral of exp(-(v/A)^k) over it (an incomplete gamma function), plus the jumps."""
    from scipy.special import gamma, gammainc
    ws, p = np.asarray(ws, float), np.asarray(p, float)
    s = lambda v: np.exp(-(v / A) ** k)  # noqa: E731
    area = lambda v: A / k * gamma(1 / k) * gammainc(1 / k, (v / A) ** k)  # noqa: E731
    mean = p[0] * s(ws[0]) + (np.diff(p) / np.diff(ws) * np.diff(area(ws))).sum() - p[-1] * s(ws[-1])
    return hours * mean / 1000.0


def test_the_years_energy_against_a_closed_form_and_pywake():
    for ref in ("reference:iea-3.4-130", "reference:nrel-6-170"):
        t = library.get(ref).turbine
        c = density.at_density(t, 1.10)
        for A, k in ((7.0, 1.8), (9.0, 2.4)):
            assert energy.gross_mwh(c, 1.0, A, k) == pytest.approx(closed_form_mwh(c.ws, c.power_kw, A, k), rel=1e-5), ref
    f, A, k = np.array([0.7, 0.3]), np.array([8.0, 6.0]), np.array([2.2, 1.7])
    assert energy.gross_mwh(c, f, A, k) == pytest.approx(sum(energy.gross_mwh(c, fi, a, b) for fi, a, b in zip(f, A, k)))
    pytest.importorskip("py_wake")
    from py_wake.literature.noj import Jensen_1983
    from py_wake.site import UniformWeibullSite
    t = library.get("reference:iea-3.4-130").turbine
    wt = energy.pywake_turbine(t, 110.0, 1.10)
    sim = Jensen_1983(UniformWeibullSite([1.0], [8.5], [2.1], 0.1), wt)([0.0], [0.0], wd=[0.0], ws=np.arange(0.05, 30.0, 0.1))
    own = energy.gross_mwh(density.at_density(t, 1.10), 1.0, 8.5, 2.1, hours=8760.0)
    assert float(sim.aep().sum()) * 1000.0 == pytest.approx(own, rel=1e-4) and own == pytest.approx(13424.0, rel=1e-4)
    site = energy.at_site(t, density.at_density(t, 1.225), 1.0, 8.0, 2.0)
    assert site["capacity_factor"] == pytest.approx(site["gross_mwh"] * 1000 / (3370 * 8766)) and 9.0 < site["rated_ws"] < 11.0


def test_the_ways_are_set_beside_one_another_and_against_the_makers_tables():
    r = density.compare(smooth(), 1.0, 1.0, 7.5, 2.0)
    ways = {x["way"]: x for x in r["ways"]}
    assert list(ways) == ["tables", "iec", "refined", "none"] and ways["none"]["against_first_pct"] > 5.0
    assert abs(ways["iec"]["against_first_pct"]) < 0.5 and ways["refined"]["mwh"] < ways["iec"]["mwh"]
    plain = [x for x in r["against_tables"] if x["method"] == "iec"]
    assert {x["density"] for x in plain} == {0.95, 1.075} and max(abs(x["energy_error_pct"]) for x in plain) < 0.1      # exact but for the straight lines
    assert r["checks"]["overshoot_kw"] == 0.0


def test_what_is_refused_and_what_the_catalogue_says():
    t = smooth()
    for call, text in ((lambda: density.at_density(t, 0.3), "outside 0.5 to 1.5"), (lambda: density.at_density(t, 1.0, method="best"), "not known"),
                       (lambda: density.at_density(t, 1.0, only=1.2), "no table states an air density of 1.2"),
                       (lambda: energy.pywake_turbine(library.get("reference:nrel-atb-4-150").turbine, 110, 1.225), "no thrust curve")):
        with pytest.raises(TurbineError, match=text):
            call()
    assert models.get("density", "iec").label == "Calculation-verified" and models.default("density") == "iec" and not models.get("density", "refined").default
