"""The turbine library: versions kept, search, comparison, private figures, and the reference turbines that ship.
Run: python -m pytest tests/test_turbine_library.py -q"""
import copy
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind.turbines import TurbineError, check, errors, formats, invented, library  # noqa: E402

NAMES = ("vestas", "siemens", "gamesa", "nordex", "enercon", "goldwind", "envision", "general electric", "suzlon", "senvion", "acciona", "mingyang", "sany", "windey")


def test_a_new_import_never_writes_over_an_earlier_one(tmp_path):
    t = invented.turbine()
    e, new = library.add(t, tmp_path, "first")
    assert new and e.version == 1 and e.ref == "example-4.0-mw-150-m-invented@1" and e.sha256 == t.fingerprint()
    first = (tmp_path / e.id / "v001.json").read_bytes()
    again, new = library.add(copy.deepcopy(t), tmp_path)
    assert not new and again.version == 1                                          # the same content is not stored twice
    other_day = copy.deepcopy(t)
    other_day.provenance.entered_on = "2027-01-01"
    assert library.add(other_day, tmp_path)[1] is False
    u = copy.deepcopy(t)
    u.mode().tables[2].power_kw[10] += 5.0
    e2, new = library.add(u, tmp_path, "corrected at 8 m/s")
    assert new and e2.version == 2 and (tmp_path / e.id / "v001.json").read_bytes() == first
    assert library.get(e.id, tmp_path).version == 2 and library.get(f"{e.id}@1", tmp_path).turbine == t
    assert library.get(t.name, tmp_path).version == 2                              # by its name as well
    assert library.get(e.project_key, tmp_path).version == 1                       # a project keeps the version it named
    d = library.differences(library.get(f"{e.id}@1", tmp_path).turbine, e2.turbine)
    assert len(d) == 1 and "largest change at 8 m/s" in d[0][0] and not library.differences(t, t)


def test_a_faulty_turbine_is_not_stored_and_an_edited_file_is_noticed(tmp_path):
    t = invented.turbine()
    t.mode().tables[0].air_density = None
    with pytest.raises(TurbineError, match="not stored.*air density"):
        library.add(t, tmp_path)
    assert not list(tmp_path.iterdir())
    e, _ = library.add(invented.turbine(), tmp_path)
    f = tmp_path / e.id / "v001.json"
    d = json.loads(f.read_text("utf-8"))
    d["turbine"]["modes"][0]["tables"][0]["power_kw"][4] += 1
    f.write_text(json.dumps(d), encoding="utf-8")
    with pytest.raises(TurbineError, match="changed after it was stored"):
        library.get(e.id, tmp_path)


def test_looking_makes_no_folder_and_names_are_safe_on_every_computer(tmp_path):
    root = tmp_path / "none"
    assert all(e.shipped for e in library.entries(folder=root)) and not root.exists()
    with pytest.raises(TurbineError, match="reference:iea-3.4-130"):
        library.get("nothing", root)
    assert library.slug("Ünïcode / 4.2 MW: \\ x*?") == "unicode-4.2-mw-x" and library.slug("CON") == "t-con" and library.slug("..x..") == "x"
    with pytest.raises(TurbineError, match="needs a name"):
        library.slug("***")
    t = invented.turbine(name="../../outside")
    e, _ = library.add(t, root)
    assert (root / e.id / "v001.json").is_file() and e.id == "outside"


def test_search_and_the_newest_version_first(tmp_path):
    library.add(invented.turbine(), tmp_path, "from the north office")
    t = invented.turbine(5000.0, 160.0, name="Invented 5.0", private=True)
    library.add(t, tmp_path)
    t.provenance.document = "Letter 7"
    library.add(t, tmp_path)
    assert [e.ref for e in library.entries("invented 5.0", tmp_path)] == ["invented-5.0@2"]
    assert [e.version for e in library.entries("invented 5.0", tmp_path, every_version=True)] == [1, 2]
    assert [e.id for e in library.entries("north", tmp_path)] == ["example-4.0-mw-150-m-invented"]
    assert {e.ref for e in library.entries("reference iea", tmp_path)} == {"reference:iea-3.4-130", "reference:iea-15-240"}
    row = library.entries("letter 7", tmp_path)[0].row()
    assert row["private"] and row["thrust"] and row["sound"] and row["densities_kg_m3"] == [0.95, 1.075, 1.225] and row["specific_power_w_m2"] == 248.7


def test_private_figures_do_not_leave_by_the_door_for_sharing(tmp_path):
    e, _ = library.add(invented.turbine(private=True), tmp_path / "lib")
    out = tmp_path / "x.json"
    with pytest.raises(TurbineError, match="marked as not to be passed on"):
        library.export(e, out)
    assert not out.exists()
    library.export(e, out, to_share=False)                                          # for the user's own use, still marked
    assert formats.read(out).private
    t = invented.turbine(private=True)
    t.provenance.may_share = None
    e, _ = library.add(t, tmp_path / "lib")
    with pytest.raises(TurbineError, match="nobody has recorded"):
        library.export(e, tmp_path / "y.csv")
    t.provenance.may_share = True
    e, _ = library.add(t, tmp_path / "lib")
    assert "sound" in library.export(e, tmp_path / "y.csv") and (tmp_path / "y.csv").is_file()


def test_the_reference_turbines_are_public_credited_and_nobodys_product():
    got = library.shipped()
    assert len(got) == 7 and {"iea-3.4-130", "nrel-5-126", "iea-15-240"} <= {e.id for e in got}
    said = (library.SHIPPED / "SOURCES.md").read_text("utf-8")
    for e in got:
        t = e.turbine
        assert not errors(check(t)) and t.provenance.kind == "public" and t.provenance.licence and t.provenance.credit and t.provenance.document and not t.private, e.id
        assert e.id in said and t.maker == "" and "reference" in t.name
        assert not any(n in json.dumps(t.to_dict()).lower() for n in NAMES), e.id
    for f in ("LICENSE-turbine-models.txt", "LICENSE-IEA-Wind-Task-37.txt"):
        assert (library.SHIPPED / f).stat().st_size > 1000 and f in said
    # known figures of the public documents
    five = library.get("reference:nrel-5-126").turbine
    tab = five.mode().tables[0]
    assert np.interp(8.0, tab.ws, tab.power_kw) == pytest.approx(1771.0, rel=0.01) and five.hub_heights_m == [90.0]
    iea = library.get("reference:iea-3.4-130").turbine
    assert iea.iec_class == "IIIA" and iea.rated_kw == 3370.0 and iea.mode().cut_in == 4.0


def test_the_generic_turbine_stays_what_it_was():
    from bohemian_wind.energy.turbine import PRESETS
    assert list(PRESETS) == ["3.4 MW, 136 m rotor", "4.2 MW, 150 m rotor", "4.5 MW, 163 m rotor", "6.2 MW, 175 m rotor", "6.6 MW, 170 m rotor"]
