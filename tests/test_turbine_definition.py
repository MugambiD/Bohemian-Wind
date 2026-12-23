"""The turbine definition: its file, its schema and what the checks find. Every curve here is invented.
Run: python -m pytest tests/test_turbine_definition.py -q"""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind.turbines import TurbineError, check, definition, errors, invented  # noqa: E402


def make(**k):
    return invented.turbine(**k)


def words(t, level=None):
    return " | ".join(f.text for f in check(t) if level in (None, f.level))


def test_a_sound_turbine_passes_and_its_file_comes_back_the_same():
    t = make()
    assert not errors(check(t)) and not [f for f in check(t) if f.level == "question"], words(t)
    d = json.loads(json.dumps(t.to_dict()))
    back = definition.from_dict(d)
    assert back == t and back.fingerprint() == t.fingerprint() and len(t.fingerprint()) == 64
    assert t.specific_power == pytest.approx(4e6 / (np.pi * 75 ** 2)) and t.iec_class == "IIB"
    assert t.mode().name == "Normal" and t.mode("quiet 101").kind == "noise-reduced"
    with pytest.raises(TurbineError, match="Its modes are: Normal, Quiet 101, High wind"):
        t.mode("Silent")
    back.modes[0].tables[0].power_kw[5] += 1.0
    assert back.fingerprint() != t.fingerprint()                                   # one figure changed: another mark


def test_the_schema_accepts_what_the_program_writes_and_refuses_a_wrong_key():
    js = pytest.importorskip("jsonschema")
    schema = json.loads(definition.SCHEMA_FILE.read_text("utf-8"))
    d = json.loads(json.dumps(make().to_dict()))
    js.Draft202012Validator.check_schema(schema)
    js.validate(d, schema)
    for change in ({"rated_power": 4.0}, {"rated_power_kw": "4 MW"}, {"modes": []}):
        with pytest.raises(js.ValidationError):
            js.validate({**d, **change}, schema)
    with pytest.raises(TurbineError, match="not known: 'rated_power'"):
        definition.from_dict({**d, "rated_power": 4.0})
    with pytest.raises(TurbineError, match="Rated power .* must be a number"):
        definition.from_dict({**d, "rated_power_kw": "4 MW"})
    with pytest.raises(TurbineError, match="later version"):
        definition.from_dict({**d, "format_version": 9})
    with pytest.raises(TurbineError, match="not a turbine file"):
        definition.from_dict({"name": "x"})


def plant(change, level, text, **k):
    """One fault put into a turbine that has none: the check must name it."""
    t = make(**k)
    change(t)
    found = [f for f in check(t) if f.level == level]
    assert any(text in f.text for f in found), (text, [(f.level, f.text) for f in check(t)])
    return t


def tab(t, i=0):
    return t.modes[0].tables[i]


def test_each_planted_fault_is_found_and_said_in_words():
    def swap(t):
        tab(t).ws[4], tab(t).ws[5] = tab(t).ws[5], tab(t).ws[4]
    plant(swap, "error", "do not rise from row to row: row 6 has 5 m/s after 5.5 m/s")
    plant(lambda t: setattr(tab(t), "power_kw", [p / 1000 for p in tab(t).power_kw]), "error", "looks like MW")
    plant(lambda t: setattr(tab(t), "power_kw", [p * 1000 for p in tab(t).power_kw]), "error", "looks like W.")
    plant(lambda t: setattr(tab(t), "power_kw", [p * 1.2 for p in tab(t).power_kw]), "error", "20 % above the rated")
    plant(lambda t: setattr(tab(t), "power_kw", [p * 1.05 for p in tab(t).power_kw]), "question", "above the rated")
    plant(lambda t: setattr(t, "rated_kw", 4.0), "error", "the rating looks like MW")
    plant(lambda t: setattr(t, "rated_kw", 4e6), "error", "the rating looks like W")
    plant(lambda t: setattr(tab(t), "air_density", None), "error", "air density the curve is stated for is missing")
    plant(lambda t: setattr(tab(t), "air_density", 1225.0), "error", "outside 0.7 to 1.4")
    plant(lambda t: setattr(tab(t), "ct", None), "question", "No thrust coefficients")
    plant(lambda t: setattr(tab(t), "ct", [c * 900 for c in tab(t).ct]), "error", "thrust in kN")
    plant(lambda t: tab(t).ct.__setitem__(0, 1.1), "question", "above 1 at 3 m/s")
    plant(lambda t: tab(t).ct.__setitem__(8, -0.1), "error", "negative at 7 m/s")
    plant(lambda t: setattr(tab(t), "ct", [0.3] * len(tab(t).ws)), "error", "more than the thrust times the wind speed")
    plant(lambda t: setattr(tab(t), "ct", [min(c, 0.47) for c in tab(t).ct]), "question", "lower than momentum theory needs")
    plant(lambda t: tab(t).power_kw.pop(), "error", "not the same length")
    plant(lambda t: tab(t).power_kw.__setitem__(8, tab(t).power_kw[8] - 300), "question", "The power falls between 6.5 and 7 m/s")
    plant(lambda t: setattr(t.modes[0], "tables", [tab(t), copy.deepcopy(tab(t))]), "error", "same air density")
    plant(lambda t: setattr(t.modes[0], "recut_in", 27.0), "error", "starts again at a lower wind speed")
    plant(lambda t: setattr(t.modes[0], "cut_in", 26.0), "error", "not below the cut-out")
    plant(lambda t: setattr(t.modes[0], "cut_out", 28.0), "question", "before the cut-out at 28 m/s")
    plant(lambda t: setattr(t.modes[0], "cut_out", None), "question", "cut-out wind speed is not given")
    plant(lambda t: setattr(t, "hub_heights_m", [60.0]), "error", "does not fit a 150 m rotor")
    plant(lambda t: setattr(t.temperature, "derating", [[30, 80], [40, 90]]), "error", "rising temperatures")
    plant(lambda t: setattr(t.modes[0].sound, "lwa", [x - 60 for x in t.modes[0].sound.lwa]), "error", "sound pressure level")
    plant(lambda t: t.modes[0].sound.octaves.__setitem__("500", [x + 10 for x in t.modes[0].sound.octaves["500"]]), "question", "octave bands add up")
    plant(lambda t: setattr(t, "wind_class", "S"), "question", "Class S has limits of its own")
    plant(lambda t: setattr(t.modes[1], "kind", "normal"), "question", "only one, should be the normal")
    plant(lambda t: setattr(t.provenance, "document", ""), "question", "document the figures come from is not named", private=True)

    def turned(t):                                                                 # two tables changed over
        tab(t, 0).air_density, tab(t, 1).air_density = 1.075, 0.95
    plant(turned, "question", "denser air should give more")

    def louder(t):
        t.modes[1].sound.lwa = [x + 8 for x in t.modes[1].sound.lwa]
        t.modes[1].sound.octaves = {}
    plant(louder, "question", "louder than the normal one")


def test_the_betz_limit_and_the_question_band_are_where_they_should_be():
    """A power coefficient put by hand just under and just over each limit."""
    t = make(densities=(1.225,))
    i = tab(t).ws.index(7.0)
    wind = 0.5 * 1.225 * np.pi * 75.0 ** 2 * 7.0 ** 3 / 1000.0                     # kW in the wind through the rotor
    for cp, level, text in ((0.519, None, ""), (0.521, "question", "0.521"), (0.592, "question", "0.592"), (0.594, "error", "Betz")):
        q = copy.deepcopy(t)
        tab(q).power_kw[i] = cp * wind
        tab(q).ct[i] = 0.92
        about = [f for f in check(q) if "power coefficient" in f.text]
        assert ([f.level for f in about] == ([level] if level else [])) and (not text or text in about[0].text), (cp, about)
    assert definition.cp_limit(8 / 9) == pytest.approx(16 / 27)                    # Betz: Ct = 8/9 gives Cp = 16/27
    assert definition.cp_of([1000.0], [10.0], 1000.0, 1.0)[0] == pytest.approx(1e6 / (0.5 * 1000.0 * 1000.0))


def test_classes_are_read_as_people_write_them():
    f = definition.split_class
    assert f("IIB") == ("II", "B") and f("IEC IIIa") == ("III", "A") and f("1B") == ("I", "B") and f("2A+") == ("II", "A+") and f("S") == ("S", "") and f("") == ("", "")
    with pytest.raises(TurbineError, match="for example IIB"):
        f("IVX")


def test_what_may_be_passed_on():
    p = make(private=True)
    assert p.private
    p.provenance.may_share = None
    assert p.private and "treated as private" in words(p, "note")
    p.provenance.may_share = True
    assert not p.private and not make().private
