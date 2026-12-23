"""Turbine files in and out: the round trips, the layouts read, and what is refused. Every curve here is invented.
Run: python -m pytest tests/test_turbine_formats.py -q"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind.turbines import TurbineError, check, errors, formats, invented  # noqa: E402


@pytest.fixture()
def t():
    return invented.turbine()


def same_curves(a, b, tol=1e-9):
    assert {m.name for m in a.modes} == {m.name for m in b.modes}
    for m in a.modes:
        n = b.mode(m.name)
        assert (m.kind, m.cut_in, m.cut_out, m.recut_in) == (n.kind, n.cut_in, n.cut_out, n.recut_in), m.name
        one, two = ({x.air_density: x for x in q.tables} for q in (m, n))
        assert set(one) == set(two)
        for rho in one:
            for k in ("ws", "power_kw", "ct"):
                assert np.allclose(getattr(one[rho], k), getattr(two[rho], k), rtol=0, atol=tol), (m.name, rho, k)


def test_json_brings_back_everything_and_keeps_its_own_provenance(t, tmp_path):
    assert formats.write(t, tmp_path / "a.json") == []
    back = formats.read(tmp_path / "a.json")
    assert back == t and back.fingerprint() == t.fingerprint()
    typed = formats.read(tmp_path / "a.json", name="Another name", design_class="IIIA", hub_heights_m="100, 120")
    assert (typed.name, typed.iec_class, typed.hub_heights_m) == ("Another name", "IIIA", [100.0, 120.0]) and typed.modes == t.modes


@pytest.mark.parametrize("kind", ["csv", "wtg"])
def test_csv_and_wtg_bring_back_every_mode_and_density_and_say_what_they_lose(t, tmp_path, kind):
    f = tmp_path / f"a.{kind}"
    lost = formats.write(t, f)
    assert any("sound" in x for x in lost) and "temperature limits" in lost
    back = formats.read(f)
    same_curves(t, back)
    assert (back.name, back.maker, back.rotor_m, back.hub_heights_m) == (t.name, t.maker, t.rotor_m, t.hub_heights_m)
    assert back.rated_kw == pytest.approx(t.rated_kw, rel=2e-3)
    assert not errors(check(back)) and len(back.provenance.file_sha256) == 64 and back.provenance.file_name == f.name
    if kind == "csv":
        assert back.iec_class == "IIB" and back.provenance.kind == "generic" and back.mode().rated_ws == 10.5
    else:
        assert any("does not state the rated power" in n for n in back.provenance.notes) and any("105 dB(A)" in n for n in back.provenance.notes)


def test_pywake_reads_the_same_curve_from_our_wtg_as_we_do(t, tmp_path):
    """An independent reader of the same format: DTU's own."""
    pytest.importorskip("py_wake")
    from py_wake.wind_turbines import WindTurbine
    formats.write(t, tmp_path / "a.wtg")
    wt = WindTurbine.from_WAsP_wtg(str(tmp_path / "a.wtg"))
    tab = next(x for x in t.mode().tables if x.air_density == 1.225)
    v = np.array(tab.ws)
    assert wt.diameter() == t.rotor_m and wt.hub_height() == t.hub_heights_m[0]
    assert np.allclose(wt.power(v) / 1000.0, tab.power_kw, atol=1e-6) and np.allclose(wt.ct(v), tab.ct, atol=1e-9)


def rows(rho=1.225, scale=1.0):
    v = np.arange(3.0, 26.0)
    p = invented.power(v, 3000.0, 130.0, rho)
    return v, np.round(p * scale, 5), np.round(invented.thrust(p, v, 130.0, rho), 4)


def test_plain_tables_with_other_delimiters_units_and_headings(tmp_path):
    v, p, ct = rows()
    comma = lambda x: f"{x:g}".replace(".", ",")  # noqa: E731
    a = tmp_path / "semicolon.csv"
    a.write_text("Turbine;Invented 3.0\nRotor diameter (m);130\nAir density;1,225\n\nWind speed [m/s];Power [MW];Ct\n"
                 + "".join(f"{comma(x)};{comma(q / 1000)};{comma(c)}\n" for x, q, c in zip(v, p, ct)), encoding="cp1252")
    got = formats.read(a)
    tab = got.mode().tables[0]
    assert got.name == "Invented 3.0" and got.rotor_m == 130.0 and tab.air_density == 1.225 and np.allclose(tab.power_kw, p, atol=0.01) and not errors(check(got))
    b = tmp_path / "no unit.csv"
    b.write_text("ws,power,ct\n" + "".join(f"{x},{q / 1000},{c}\n" for x, q, c in zip(v, p, ct)))
    said = formats.read(b, rotor_m=130, rated_kw=3000, air_density=1.225)
    assert any("looks like MW" in f.text for f in check(said)) and any("does not name the unit" in n for n in said.provenance.notes)
    assert not errors(check(formats.read(b, rotor_m=130, rated_kw=3000, air_density=1.225, power_unit="MW")))
    assert any("air density the curve is stated for is missing" in f.text for f in check(formats.read(b, rotor_m=130, rated_kw=3000, power_unit="MW")))
    with pytest.raises(TurbineError, match="rotor diameter is not in the file"):
        formats.read(b)
    c = tmp_path / "gap.csv"
    c.write_text("ws [m/s],power [kW],ct\n" + "".join(f"{x},{'' if x == 9 else q},{y}\n" for x, q, y in zip(v, p, ct)))
    with pytest.raises(TurbineError, match="power is empty at 9 m/s"):
        formats.read(c, rotor_m=130)
    d = tmp_path / "kmh.csv"
    d.write_text("wind speed [km/h],power [kW]\n" + "".join(f"{x * 3.6},{q}\n" for x, q in zip(v, p)))
    with pytest.raises(TurbineError, match="give them in m/s"):
        formats.read(d, rotor_m=130)


def test_a_column_for_each_density_and_thrust_as_a_force(tmp_path):
    v, p1, c1 = rows(1.0)
    _, p2, c2 = rows(1.225)
    f = tmp_path / "wide.csv"
    f.write_text("Wind speed [m/s],Power 1.000 [kW],Power 1.225 [kW],Ct 1.000,Ct 1.225\n" + "".join(",".join(map(str, r)) + "\n" for r in zip(v, p1, p2, c1, c2)))
    t = formats.read(f, rotor_m=130, rated_kw=3000, name="Wide")
    tabs = {x.air_density: x for x in t.mode().tables}
    assert set(tabs) == {1.0, 1.225} and np.allclose(tabs[1.0].power_kw, p1) and np.allclose(tabs[1.225].ct, c2) and not errors(check(t))
    force = c2 * 0.5 * 1.225 * np.pi * 65.0 ** 2 * v ** 2 / 1000.0
    g = tmp_path / "force.csv"
    g.write_text("Wind Speed [m/s],Power [kW],Thrust [kN]\n" + "".join(f"{x},{q},{k}\n" for x, q, k in zip(v, p2, force)))
    t = formats.read(g, rotor_m=130, air_density=1.225)
    assert np.allclose(t.mode().tables[0].ct, c2, atol=1e-4) and any("from the thrust force" in n for n in t.provenance.notes)


def test_excel_with_a_sheet_for_each_mode(tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    v, p, ct = rows()
    wb = openpyxl.Workbook()
    s = wb.active
    s.title = "Data sheet"
    for r in (("Manufacturer", "nobody"), ("Turbine", "Invented 3.0"), ("Rated power", "3.0 MW"), ("Rotor diameter", "130 m"), ("Hub heights", "90; 110"), ("Air density", 1.225), ("IEC class", "IIIA")):
        s.append(r)
    for name, k in (("Mode 0", 1.0), ("Noise mode 2", 0.8)):
        s = wb.create_sheet(name)
        s.append(["Some words above the table"])
        s.append(["Wind speed (m/s)", "Power (kW)", "Thrust coefficient"])
        for x, q, c in zip(v, p, ct):
            s.append([float(x), float(min(q, 3000 * k)), float(c)])
        s.append(["Valid for clean blades"])
    wb.save(tmp_path / "book.xlsx")
    t = formats.read(tmp_path / "book.xlsx")
    assert (t.name, t.maker, t.rated_kw, t.hub_heights_m, t.iec_class) == ("Invented 3.0", "nobody", 3000.0, [90.0, 110.0], "IIIA")
    assert [(m.name, m.kind) for m in t.modes] == [("Mode 0", "normal"), ("Noise mode 2", "noise-reduced")]
    assert max(t.modes[1].tables[0].power_kw) == 2400.0 and len(t.modes[0].tables[0].ws) == len(v)


def test_the_layout_of_the_public_turbine_models_repository(tmp_path):
    """The folders, the column names and the YAML sheet of NREL's turbine-models, with an invented curve in them."""
    v, p, ct = rows()
    cp = p * 1000 / (0.5 * 1.225 * np.pi * 65.0 ** 2 * v ** 3)
    data, specs = tmp_path / "data" / "Onshore", tmp_path / "specs" / "Onshore"
    data.mkdir(parents=True)
    specs.mkdir(parents=True)
    f = data / "Invented_Reference_3MW_130.csv"
    f.write_text("Wind Speed [m/s],Power [kW],Cp [-],Thrust [kN],Ct [-]\n" + "".join(f"{a},{b},{c},{1},{d}\n" for a, b, c, d in zip(v, p, cp, ct)))
    bare = formats.read(f)
    assert (bare.rated_kw, bare.rotor_m, bare.hub_heights_m) == (3000.0, 130.0, []) and any("file's name" in n for n in bare.provenance.notes)
    (specs / "Invented_Reference_3MW_130.yaml").write_text(
        "name: Invented_Reference #N/A\nrated_power: 3000 #kW\nrated_wind_speed: 11 #m/s\ncut_in_wind_speed: 3 #m/s\ncut_out_wind_speed: 25 #m/s\nrotor_diameter: 130 #m\n"
        "hub_height: 110 #m\ncontrol: Pitch Regulated #N/A\niec_class: IIIa #N/A\ngroup: Onshore\npower_curve_file: Onshore/Invented_Reference_3MW_130.csv\nmanufacturer: #N/A\n")
    for path in (f, specs / "Invented_Reference_3MW_130.yaml"):
        t = formats.read(path)
        assert (t.name, t.hub_heights_m, t.iec_class, t.mode().cut_out) == ("Invented_Reference", [110.0], "IIIA", 25.0)
        assert t.mode().tables[0].air_density == 1.225 and any("columns agree with" in n for n in t.provenance.notes) and not errors(check(t))
    # a coefficient before the generator's losses says nothing about the density, and is not used as if it did
    f.write_text("Wind Speed [m/s],Power [kW],Cp [-],Ct [-]\n" + "".join(f"{a},{b},{c / 0.944},{d}\n" for a, b, c, d in zip(v, p, cp, ct)))
    t = formats.read(f)
    assert t.mode().tables[0].air_density is None and any("before the generator's losses" in n for n in t.provenance.notes)


def test_windio_floris_and_the_programs_own_curve(tmp_path):
    pytest.importorskip("yaml")
    v, p, ct = rows()
    lst = lambda a: "[" + ", ".join(f"{float(x)}" for x in a) + "]"  # noqa: E731
    w = tmp_path / "windio.yaml"
    w.write_text(f"name: Invented windIO\nhub_height: 110.0\nrotor_diameter: 130.0\nperformance:\n  rated_power: 3000000\n  cutin_wind_speed: 3.0\n  cutout_wind_speed: 25.0\n"
                 f"  power_curve:\n    power_values: {lst(p * 1000)}\n    power_wind_speeds: {lst(v)}\n  Ct_curve:\n    Ct_values: {lst(ct)}\n    Ct_wind_speeds: {lst(v)}\n")
    t = formats.read(w, air_density=1.225)
    assert t.rated_kw == 3000.0 and np.allclose(t.mode().tables[0].power_kw, p) and not errors(check(t))
    only = tmp_path / "ct only.yaml"
    only.write_text(f"name: x\nhub_height: 110.0\nrotor_diameter: 130.0\nperformance:\n  rated_power: 3000000\n  Ct_curve:\n    Ct_values: {lst(ct)}\n    Ct_wind_speeds: {lst(v)}\n")
    with pytest.raises(TurbineError, match="no power curve"):
        formats.read(only)
    fl = tmp_path / "floris.yaml"
    fl.write_text(f"turbine_type: invented\nhub_height: 110.0\nrotor_diameter: 130.0\nTSR: 8.0\npower_thrust_table:\n  ref_air_density: 1.225\n  wind_speed: {lst([0, *v, 25.02, 50])}\n"
                  f"  power: {lst([0, *p, 0, 0])}\n  thrust_coefficient: {lst([0, *ct, 0, 0])}\n")
    t = formats.read(fl)
    assert t.mode().cut_in == 3.0 and t.mode().cut_out == 25.0 and t.mode().tables[0].ws[-1] == 25.0 and not errors(check(t))
    pytest.importorskip("py_wake")
    from bohemian_wind.energy.floris_engine import curve
    from bohemian_wind.energy.turbine import Turbine, generic_model
    own = tmp_path / "generic.json"
    own.write_text(json.dumps(curve(generic_model(Turbine("Generic 4.5 MW / 163 m", 4500, 163, 120), 1.225, 0.1))))
    t = formats.read(own, name="Generic", rated_kw=4500, rotor_m=163, hub_heights_m=120, air_density=1.225, kind="generic")
    assert not errors(check(t)) and t.mode().cut_out == 25.0 and max(t.mode().tables[0].power_kw) == pytest.approx(4500, rel=0.01)


def test_hub_heights_as_people_write_them():
    for text, want in (("110; 130", [110, 130]), ("110, 130", [110, 130]), ("110,130", [110, 130]), ("110,5", [110.5]), ("99.5 m / 120 m", [99.5, 120]), ("140", [140]), (115, [115]), ("", [])):
        assert formats._heights(text) == want, text


def test_what_is_refused(tmp_path):
    f = tmp_path / "x.pdf"
    f.write_bytes(b"%PDF")
    with pytest.raises(TurbineError, match="not read"):
        formats.read(f)
    bomb = tmp_path / "x.wtg"
    bomb.write_text('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY b "ccc">]><WindTurbineGenerator/>')
    with pytest.raises(TurbineError, match="for safety"):
        formats.read(bomb)
    bomb.write_text("<Other/>")
    with pytest.raises(TurbineError, match="not a WAsP turbine"):
        formats.read(bomb)
    j = tmp_path / "x.json"
    j.write_text("{")
    with pytest.raises(TurbineError, match="not a whole JSON"):
        formats.read(j)
    c = tmp_path / "x.csv"
    c.write_text("a,b\n1,2\n")
    with pytest.raises(TurbineError, match="No power curve was found"):
        formats.read(c)
    with pytest.raises(TurbineError, match="not something that can be given"):
        formats.read(c, colour="red")
    with pytest.raises(TurbineError, match="not found"):
        formats.read(tmp_path / "none.csv")


def test_a_private_turbine_says_so_in_every_file(tmp_path):
    t = invented.turbine(private=True)
    for k in ("json", "csv", "wtg"):
        formats.write(t, tmp_path / f"p.{k}")
    assert '"may_share": false' in (tmp_path / "p.json").read_text("utf-8") and "# may share: no" in (tmp_path / "p.csv").read_text("utf-8")
    assert "NOT TO BE PASSED ON" in (tmp_path / "p.wtg").read_text("utf-8") and formats.read(tmp_path / "p.csv").private
