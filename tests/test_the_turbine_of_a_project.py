"""The turbine of a project: named the same everywhere, carried by the project, and never one that nobody knows.

Found on 30 December 2026 with a turbine of the library in a real layout: a report called the turbine generic and corrected itself two
lines below; a tool compared the wakes with a general curve; a name that is no turbine was taken, with the sizes of the one before it;
and the project did not run on another computer.

Run: python -m pytest tests/test_the_turbine_of_a_project.py -q"""
import json
import re
import shutil
import sys
import zipfile
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import demo, reporting, toolbox  # noqa: E402
from bohemian_wind.energy import budget  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402
from bohemian_wind.turbines import invented, library  # noqa: E402

quiet = lambda *_: None  # noqa: E731


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """(project with a layout of a library turbine that may be passed on, its library)."""
    root = tmp_path_factory.mktemp("turbine")
    with pytest.MonkeyPatch.context() as m:
        m.setenv(library.ENV, str(root / "library"))
        library._CARRIED.clear()
        e, _ = library.add(invented.turbine())
        p = demo.create(root / "site", today=date(2026, 11, 18))
        p.update("layout", {"turbine": e.turbine.name, "n_turbines": 4, "refine": False})      # by its name alone
        for s in ("data", "longterm", "map", "layout", "environment"):
            p.run(s, log=quiet)
        yield p, e, root


def words(f: Path) -> str:
    if f.suffix == ".docx":
        with zipfile.ZipFile(f) as z:
            return re.sub(r"<[^>]+>", " ", re.sub(r"</w:p>", "\n", z.read("word/document.xml").decode("utf-8")))
    return re.sub(r"<[^>]+>", " ", f.read_text(encoding="utf-8"))


def test_a_turbine_is_chosen_by_its_name_and_brings_its_sizes(made):
    p, e, _ = made
    L = p.s["layout"]
    assert L["turbine"] == e.project_key and (L["rated_kw"], L["rotor_m"]) == (e.turbine.rated_kw, e.turbine.rotor_m)


def test_a_name_that_is_no_turbine_is_refused_and_the_nearest_are_named(made):
    p, e, _ = made
    before = dict(p.s["layout"])
    for wrong in ("NREL 6 MW - 170 m", "exmple 4.0 MW - 150 m", "Vestas"):
        with pytest.raises(ProjectError, match="There is no turbine called .* so the turbine was not changed") as err:
            p.update("layout", {"turbine": wrong})
        assert "Another size" not in str(err.value) and p.s["layout"] == before, wrong
        if wrong != "Vestas":
            assert "The nearest: " in str(err.value)
    assert e.turbine.name in str(pytest.raises(ProjectError, p.update, "layout", {"turbine": "exmple 4.0 MW - 150 m"}).value)
    with pytest.raises(ProjectError, match="Copy it into your library first"):
        p.update("layout", {"turbine": "reference:nrel-5-126"})
    q = Project(p.folder, json.loads(json.dumps(p.s)))
    q.save = lambda: None
    q.update("layout", {"turbine": "4.2 mw, 150 m rotor"})
    assert q.s["layout"]["turbine"] == "4.2 MW, 150 m rotor" and q.s["layout"]["rated_kw"] == 4200
    q.update("layout", {"turbine": "custom", "rated_kw": 5000, "rotor_m": 155})
    assert q.turbine().name == "Generic 5 MW / 155 m"


def test_every_text_names_the_turbine_of_the_layout(made, tmp_path):
    p, e, _ = made
    lay = p.result("layout")
    assert not [t for t in lay["warnings"] + lay["notes"] if "generic turbine" in t.lower() or "turbine generic" in t or "does not hold for this layout" in t]
    assert [k for k in lay["uncertainty"]["terms_energy_pct"] if "urve" in k] == [f"Power curve ({e.turbine.name}, not warranted for this site)"]
    assert lay["uncertainty"]["terms_energy_pct"][f"Power curve ({e.turbine.name}, not warranted for this site)"] == budget.DEFAULT_ENERGY_UNCERTAINTY[budget.GENERIC_CURVE]
    seen = 0
    for key in ("wind_resource", "layout_energy", "environment", "decision", "summary", "full"):
        try:
            got = reporting.create(p, key, log=quiet)
        except reporting.ReportError:
            continue
        for f in (p.folder / x for x in got["files"]):
            if f.suffix in (".docx", ".html"):
                t = words(f)
                seen += 1
                bad = [x.strip()[:160] for x in t.splitlines() if re.search(r"generic (turbine|machine|class)|turbine is generic|does not hold for this layout", x, re.IGNORECASE)]
                assert not bad, (key, f.name, bad)
    assert seen >= 4


def test_the_wake_tools_use_its_curve_and_say_whose_it_is(made, tmp_path):
    p, e, _ = made
    lay = p.result("layout")
    own = toolbox.run("wake_study", {"project": str(p.folder)}, out=tmp_path / "study", log=quiet)["result"]
    assert f"the curves of {e.turbine.name}, from the turbine library" in own["notes"][0] and "eneric" not in own["notes"][0]
    generic = json.loads(json.dumps(p.s))
    generic["results"]["layout"]["turbine"].pop("library")
    other = tmp_path / "generic"
    shutil.copytree(p.folder, other)
    (other / "project.json").write_text(json.dumps(generic), encoding="utf-8")
    plain = toolbox.run("wake_study", {"project": str(other)}, out=tmp_path / "plain", log=quiet)["result"]
    assert "a generic curve for a turbine of this size" in plain["notes"][0] and plain["data"] != own["data"]                 # another curve, other wakes
    side = toolbox.run("wake_compare", {"project": str(p.folder), "second": "jensen075"}, out=tmp_path / "side", log=quiet)["result"]
    assert f"the curves of {e.turbine.name}, from the turbine library and the same turbulence" in side["tables"][0]["note"]
    assert lay["turbine"]["library"] == e.project_key


def test_the_project_runs_on_a_computer_without_the_turbine(made, tmp_path, monkeypatch):
    p, e, _ = made
    copy = Path(shutil.copytree(p.folder, tmp_path / "sent"))
    f = copy / "turbines" / e.id / "v001.json"
    assert f.read_bytes() == (library.home() / e.id / "v001.json").read_bytes()
    monkeypatch.setenv(library.ENV, str(tmp_path / "another library"))
    monkeypatch.setattr(library, "_CARRIED", {})
    q = Project.open(copy)
    assert q.turbine().library == e.project_key and q.state()["turbine_where"] == {"in_library": False, "in_project": True, "private": False, "name": e.turbine.name}
    q.run("layout", log=quiet)
    assert q.result("layout")["p50_gwh"] == pytest.approx(p.result("layout")["p50_gwh"], rel=1e-9)
    assert not (tmp_path / "another library").exists()                                        # nothing was put there unasked
    q.adopt_turbine()
    assert library.get(e.ref).sha256 == e.sha256 and q.state()["turbine_where"]["in_library"]
    # another turbine of the same name and version there: the project keeps its own
    d = json.loads(f.read_text(encoding="utf-8"))
    monkeypatch.setenv(library.ENV, str(tmp_path / "third"))
    t = invented.turbine()
    t.mode().tables[0].power_kw[8] += 7
    assert library.add(t)[0].project_key == e.project_key
    assert library.get(e.project_key).sha256 == d["sha256"] and Project.open(copy).state()["turbine_where"]["in_library"] is False


def test_a_project_from_before_without_its_turbine_says_what_to_do(made, tmp_path, monkeypatch):
    p, e, _ = made
    copy = Path(shutil.copytree(p.folder, tmp_path / "old"))
    shutil.rmtree(copy / "turbines")
    monkeypatch.setenv(library.ENV, str(tmp_path / "empty"))
    monkeypatch.setattr(library, "_CARRIED", {})
    q = Project.open(copy)
    with pytest.raises(ProjectError, match=re.escape(f"This project's turbine, {e.turbine.name}, is not in the turbine library on this computer, and the project carries no copy of it")):
        q.turbine()
    assert q.state()["turbine_where"]["in_project"] is False


def test_a_layout_of_an_earlier_version_names_its_turbine_too(made, tmp_path):
    p, e, _ = made
    copy = Path(shutil.copytree(p.folder, tmp_path / "earlier"))
    d = json.loads((copy / "project.json").read_text(encoding="utf-8"))
    lay = d["results"]["layout"]
    lay["warnings"][0:0] = [f"This layout was worked out with {e.turbine.name} from the turbine library on this computer (version 1, Normal mode; source: public), not with the program's generic turbine. Where a text or a report of this "
                            "project calls the turbine generic, or says that no manufacturer's curve was used, that does not hold for this layout. It runs up to 30 m/s."]
    lay["uncertainty"]["terms_energy_pct"] = {(budget.GENERIC_CURVE if "urve" in k else k): v for k, v in lay["uncertainty"]["terms_energy_pct"].items()}
    (copy / "project.json").write_text(json.dumps(d), encoding="utf-8")
    got = Project.open(copy).result("layout")
    assert got["warnings"][0] == f"This layout was worked out with {e.turbine.name} from the turbine library on this computer (version 1, Normal mode; source: public). It runs up to 30 m/s."
    assert budget.GENERIC_CURVE not in got["uncertainty"]["terms_energy_pct"] and list(got["uncertainty"]["terms_energy_pct"].values()) == list(lay["uncertainty"]["terms_energy_pct"].values())
