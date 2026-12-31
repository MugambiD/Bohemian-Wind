"""Confidential entries on everything that leaves the project: every file is opened and searched. Invented names; the invented demo site."""
import hashlib
import io
import json
import re
import shutil
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import baselines, confidential, demo, register, reporting, sitecheck, standards, toolbox  # noqa: E402
from bohemian_wind.environment import desk_baseline as dk  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

quiet = lambda m: None  # noqa: E731
# words that stand nowhere else: the name, the source, the note and the paper of what is confidential
SECRET = ("Zorbaquill", "Quendrelix", "Vobbleth", "Ipsomark")
NAMES = re.compile("|".join(SECRET), re.I)


@pytest.fixture(autouse=True)
def nothing_is_asked(monkeypatch):
    def no(*a, **k):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(sitecheck, "ask", no)


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map"):
        p.run(s, log=quiet)
    baselines.start_desk(p, answer=dk.read_answer(Path(__file__).with_name("invented_map_answer.json")), log=quiet)
    return p.folder


def with_secrets(built: Path, folder: Path, way: str) -> tuple:
    """The demo project with a nest and a home that are confidential, and a restriction that is."""
    shutil.copytree(built, folder)
    p = Project.open(folder)
    lat, lon = p.site()["lat"], p.site()["lon"]
    a, b, c = (lat + 0.0312, lon + 0.0089), (lat + 0.0205, lon - 0.0061), (lat - 0.0117, lon + 0.0072)
    nest = baselines.add_feature(p, {"kind": "point", "coords": [list(a)], "category": "biodiversity", "name": "Zorbaquill nest", "source": "Field visit", "notes": "Quendrelix saw it", "distance_m": 700})["id"]
    home = baselines.add_feature(p, {"kind": "point", "coords": [list(b)], "category": "house", "name": "Zorbaquill home", "source": "Field visit", "notes": "Quendrelix"})["id"]
    confidential.set_feature(p, nest, way)
    confidential.set_feature(p, home, way)
    tied = register.put(p, {"name": "Vobbleth ring", "features": [nest], "limit": "no_turbine", "form": "distance", "value": 900, "set_by": "specialist", "office": "Ipsomark office", "domain": "04", "paper": "Ipsomark letter"})
    own = register.put(p, {"name": "Vobbleth shrine", "lat": c[0], "lon": c[1], "limit": "no_works", "form": "distance", "value": 300, "set_by": "authority", "office": "Ipsomark office", "domain": "02", "paper": "Ipsomark letter", "confidential": way})
    return p, {"nest": nest, "home": home, "tied": tied["id"], "own": own["id"]}, {"nest": a, "home": b, "own": c}


def write_everything(p: Project) -> list:
    """Every kind of file the program writes of a project, apart from what it keeps for itself: its settings, the baseline files, and the
    settings and the files of each scenario it can go back to (the project folder is not a thing to pass on: confidential.FOLDER)."""
    p.run("layout", log=quiet)
    p.run("environment", log=quiet)
    baselines.write(p)
    out = p.folder / "written out"
    register.write_out(p, out / "register")
    toolbox.run("restrictions_register", {"project": str(p.folder)}, out=out / "tool", log=quiet)
    lay = p.result("layout")["positions"]
    given = {"project": str(p.folder), "turbines": str(p.folder / "layout" / "turbines.csv"), "restrictions": str(register.file_now(p)), "terrain": "project"}
    toolbox.run("access_roads", {**given, "entrance_lat": min(t["lat"] for t in lay) - 0.012, "entrance_lon": lay[0]["lon"]}, out=out / "roads", log=quiet)
    toolbox.run("collector_network", {"turbines": given["turbines"], "restrictions": given["restrictions"], "rated_mw": 5.0}, out=out / "cables", log=quiet)
    made = []
    for key in reporting.KEYS:
        try:
            made.append(reporting.create(p, key, log=quiet))
        except (ProjectError, reporting.ReportError):
            continue
    assert len(made) >= 4
    p.save()
    keep = {"project.json"}
    files = []
    for f in sorted(p.folder.rglob("*")):
        rel = f.relative_to(p.folder).as_posix()
        if f.is_file() and f.name not in keep and not rel.startswith(("constraints/open data", "constraints/photos", ".", "data/", "map/", "cache/", "history/", "layouts/.runs/", "layouts/.files/")) and not (rel.startswith("constraints/") and not rel.startswith("constraints/assessment/")):
            files.append(f)
    return files


def texts(path: Path) -> list:
    """Every piece of text in a file, and in the files inside it."""
    out = []

    def one(name: str, data: bytes):
        if name.lower().endswith((".zip", ".kmz", ".docx", ".xlsx", ".pptx")):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for n in z.namelist():
                    one(f"{name}/{n}", z.read(n))
        elif name.lower().endswith((".png", ".jpg", ".npz", ".shp", ".shx", ".tif", ".pdf", ".rels", ".ttf", ".woff2")):
            return
        else:
            out.append((name, data.decode("utf-8", "replace")))
    one(path.name, path.read_bytes())
    return out


def numbers_near(text: str, at: tuple, tol: float) -> bool:
    """Whether a latitude and a longitude stand in a text, both within tol degrees of a place."""
    f = np.array([float(x) for x in re.findall(r"-?\d+\.\d{3,}", text)])
    if not len(f):
        return False
    la, lo = np.abs(f - at[0]) < tol, np.abs(f - at[1]) < tol
    n = np.nonzero(la)[0]
    return any(lo[max(0, k - 2):k + 3].any() for k in n)


@pytest.fixture(scope="module", params=["area", "generalised", "left_out"])
def written(request, built, tmp_path_factory):
    p, ids, at = with_secrets(built, tmp_path_factory.mktemp(request.param) / "ridge", request.param)
    return request.param, p, ids, at, write_everything(p)


def test_no_file_names_what_is_confidential(written):
    way, p, ids, at, files = written
    assert len(files) > 40
    own = {hashlib.sha256(f.read_bytes()).hexdigest() for f in (p.folder / "constraints").rglob("*") if f.is_file()}
    assert {hashlib.sha256(f.read_bytes()).hexdigest() for f in (p.folder / "layouts" / ".files").iterdir()} <= own | {hashlib.sha256(f.read_bytes()).hexdigest() for f in files}      # what a scenario carries is a copy of the project's own file, and nothing more
    for f in files:
        for name, text in texts(f):
            m = NAMES.search(text)
            assert not m, (way, f.relative_to(p.folder).as_posix(), name, text[max(0, m.start() - 80):m.end() + 60])


def test_no_file_gives_the_place_away(written):
    """Generalised and left out: neither the place of an entry nor a point of its outline, in any file."""
    way, p, ids, at, files = written
    if way == "area":
        pytest.skip("its area is shown")
    for f in files:
        for name, text in texts(f):
            for k, q in at.items():
                assert not numbers_near(text, q, 2e-5), (way, k, f.relative_to(p.folder).as_posix(), name)


def test_the_files_say_how_many_and_keep_the_figures_true(written):
    way, p, ids, at, files = written
    a = baselines.assessment(p)[0]
    folder = p.folder / "constraints" / "assessment"
    got = json.loads((folder / "assessment.json").read_text(encoding="utf-8"))
    for k, name in (("left_km2", "all_together_left_km2"), ("no_build_km2", "no_build_km2"), ("no_turbine_km2", "no_turbine_km2"), ("left_pct", "left_pct")):
        assert got[name] == a[k], k
    w = got["withheld"]
    assert w["n"] == 4 and w[way] == 4
    said = w["text"]
    assert "4" in said and ("more than the land left" in said) == (way != "area")
    for f in ("assessment.csv",):
        assert said in (folder / f).read_text(encoding="utf-8").replace('"', "")
    z = next(folder.glob("*_assessment.zip"))
    with zipfile.ZipFile(z) as q:
        assert said in q.read("READ_ME.txt").decode()
    with zipfile.ZipFile(next(folder.glob("*_assessment.kmz"))) as q:
        assert said in q.read("doc.kml").decode()
    out = p.folder / "written out" / "register"
    assert said in (out / "restrictions.csv").read_text(encoding="utf-8-sig") and json.loads((out / "restrictions.geojson").read_text(encoding="utf-8"))["withheld"] == said
    assert all(said in (out / n).read_text(encoding="utf-8-sig") for n in ("four_numbers.csv", "reviewer_questions.csv", "conditions_and_promises.csv"))
    rows = {r["key"]: r for r in a["categories"]}
    shown = {r["key"]: r for r in got["categories"]}
    for k, r in shown.items():                                                    # a category without a confidential feature keeps its three figures
        if k not in ("biodiversity", "house"):
            assert r["by_itself_km2"] == rows[k]["takes_km2"] and r["only_this_one_km2"] == rows[k]["alone_km2"], k


def test_what_stands_in_their_place(written):
    way, p, ids, at, files = written
    folder = p.folder / "constraints" / "assessment"
    areas = folder / "restricted_areas.zip"
    from bohemian_wind import gis
    from bohemian_wind.environment.constraints import Feature
    if way == "left_out":
        assert not areas.exists() and not (p.folder / "written out" / "register" / "restricted_areas.zip").exists()
        return
    feats = [f for lay in gis.read_layers(areas) for f in lay.features]
    from bohemian_wind.terrain import from_function
    lat0, lon0 = p.site()["lat"], p.site()["lon"]
    g = from_function(lambda x, y: 0.0 * x, lat0, lon0, 5, 100, source="flat")
    if way == "area":
        assert len({f.props["ID"].split("-")[0] for f in feats}) >= 3 and {f.props["What"] for f in feats} == {confidential.WITHHELD}
        return
    corners = set()
    for f in feats:
        assert f.props["What"] == confidential.CELLS and len(f.coords) == 1
        ring = f.coords[0]
        x, y = g.to_xy(np.array([q[0] for q in ring]), np.array([q[1] for q in ring]))
        assert np.ptp(x) == pytest.approx(1000, abs=0.5) and np.ptp(y) == pytest.approx(1000, abs=0.5) and len({(round(a), round(b)) for a, b in zip(x, y)}) == 4      # whole cells of 1 km
        corners |= {(round(a / 1000), round(b / 1000)) for a, b in zip(x, y)}
        assert all(abs(a / 1000 - round(a / 1000)) < 1e-3 for a in x) and Feature is not None                                                    # on a net that does not follow the entry
    assert corners


def test_the_layout_is_the_same_with_and_without_the_marks(built, tmp_path):
    p, ids, at = with_secrets(built, tmp_path / "a", "left_out")
    wf, t = p.wind_field(p.turbine().hub_m, quiet), p.turbine()
    dark = p.land_rules(wf, t, quiet)
    for k in ("nest", "home"):
        confidential.set_feature(p, ids[k], "")
    register.put(p, {"id": ids["own"], "confidential": ""})
    open_ = p.land_rules(wf, t, quiet)
    assert (dark["mask"] == open_["mask"]).all() and dark["report"]["buildable_km2"] == open_["report"]["buildable_km2"]
    assert (dark["seen"] & ~dark["mask"]).any() and open_["seen"] is open_["mask"]                          # a picture shows more land than there is, and the report says so
    assert "more than the land left" in dark["report"]["withheld"] and "withheld" not in open_["report"]
    assert not confidential.outward(p).veil.entries and confidential.outward(p).a["withheld"] is None


def test_the_record_inside_the_project_stays_whole(built, tmp_path):
    p, ids, at = with_secrets(built, tmp_path / "a", "left_out")
    a, _, b = baselines.assessment(p)
    assert any(i.name == "Zorbaquill nest" for i in b.items) and {ids["tied"], ids["own"]} <= {r["id"] for r in a["restrictions"]}
    o = confidential.outward(p)
    assert o.veil.of_record[ids["tied"]].way == "left_out"                                                  # it belongs to the nest
    codes = {e.code for e in o.veil.entries}
    assert codes == {"A1", "A2", "A3", "A4"} and {e.code for e in confidential.outward(Project.open(p.folder)).veil.entries} == codes
    confidential.set_cell(p, 2000)
    assert confidential.settings(Project.open(p.folder))["cell_m"] == 2000.0
    for bad in (lambda: confidential.set_cell(p, 10), lambda: confidential.set_feature(p, "nothing", "area"), lambda: confidential.set_feature(p, ids["nest"], "secret")):
        with pytest.raises(ProjectError):
            bad()
    assert "Pass on what is written out" in confidential.FOLDER


def test_the_command_line_shows_what_may_be_passed_on(built, tmp_path, capsys):
    p, ids, at = with_secrets(built, tmp_path / "a", "generalised")
    for cmd in (["list", str(p.folder)], ["list", str(p.folder), "--json"], ["check", str(p.folder)], ["check", str(p.folder), "--json"], ["write", str(p.folder)]):
        assert register.main(cmd) == 0
        text = capsys.readouterr().out
        assert not NAMES.search(text) and "generalised to cells of 1 km" in text, cmd
    assert register.main(["list", str(p.folder), "--full"]) == 0 and "Vobbleth" in capsys.readouterr().out
    # a table written out and brought back holds the entries that were shown, and no row that stands for a confidential one
    register.put(p, {"name": "Open one", "limit": "conditional", "form": "project", "set_by": "authority", "office": "Nature office (invented)"})
    register.write_out(p, tmp_path / "out")
    assert [r["name"] for r in register.read_table(tmp_path / "out" / "restrictions.csv")] == ["Open one"]
    assert standards.page(p, confidential.veil(p).rows, True)["conditions"] == []


def test_a_result_that_may_still_name_it_is_not_passed_on(built, tmp_path):
    shutil.copytree(built, tmp_path / "a")
    p = Project.open(tmp_path / "a")
    lat, lon = p.site()["lat"], p.site()["lon"]
    r = register.put(p, {"name": "Vobbleth ring", "lat": lat, "lon": lon, "limit": "no_turbine", "form": "distance", "value": 500, "set_by": "specialist", "office": "Ipsomark office"})
    p.run("layout", log=quiet)
    assert NAMES.search(json.dumps(p.result("layout")))
    confidential.guard(p)
    register.put(p, {"id": r["id"], "confidential": "area"})
    with pytest.raises((ProjectError, reporting.ReportError), match="Run it again"):
        reporting.create(p, "layout_energy", log=quiet)
    p.run("layout", log=quiet)
    assert not NAMES.search(json.dumps(p.result("layout")))
    confidential.guard(p)


# ---------- the map as a picture ----------

def secret_free(d, at, way: str) -> None:
    text = json.dumps(d, ensure_ascii=False)
    assert not NAMES.search(text), text[max(0, NAMES.search(text).start() - 100):][:200]
    if way != "area":
        assert not any(numbers_near(text, tuple(reversed(q)), 2e-5) or numbers_near(text, q, 2e-5) for q in at.values())


def test_the_map_that_is_saved_shows_what_may_be_passed_on(written, monkeypatch, tmp_path):
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    from bohemian_wind import mapdata
    way, p, ids, at, files = written
    full, out = mapdata.project_map(p), mapdata.project_map(p, True)
    assert full["confidential"] and NAMES.search(json.dumps(full)) and not full["said"]                    # on the screen the project's own map
    secret_free(out, at, way)
    assert "Not shown here" in out["said"] and not [n for n in out["notes"] if "could not be drawn" in n]
    keys = {x["key"] for x in out["layers"]}
    assert ({"withheld", "withheld_cells"} & keys) == {"area": {"withheld"}, "generalised": {"withheld_cells"}, "left_out": set()}[way]
    from PIL import Image
    pic = lambda d, k: np.asarray(Image.open(mapdata.scratch_home() / next(x for x in d["layers"] if x["key"] == k)["file"]))[..., 3] > 0  # noqa: E731
    more = pic(out, "land_left") & ~pic(full, "land_left")
    assert more.any() == (way == "left_out")                                                                   # drawn as free, and the sentence under the picture says so


@pytest.fixture(scope="module")
def chrome():
    import on_screen
    with on_screen.browser() as b:
        yield b


@pytest.mark.screen
def test_the_button_draws_that_picture(built, chrome, tmp_path):
    import on_screen
    p, ids, at = with_secrets(built, tmp_path / "projects" / "ridge", "area")
    p.run("layout", log=quiet)
    with on_screen.Program(tmp_path, p.folder, BOHEMIAN_WIND_CACHE=str(tmp_path / "cache")) as app:
        page = on_screen.page_of(chrome, app.url, accept_downloads=True)
        page.evaluate("() => { window.__words = []; const f = CanvasRenderingContext2D.prototype.fillText; CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { window.__words.push(String(t)); return f.call(this, t, ...a); }; }")
        on_screen.go(page, "sitemap")
        page.wait_for_selector('[data-bm="picture"]')
        on_screen.until(lambda: page.evaluate("() => document.querySelectorAll('#sitemap .sm-turbine').length") > 0, 30, "the map")
        page.evaluate("() => { window.__words = []; }")
        with page.expect_download() as d:
            page.click('[data-bm="picture"]')
        d.value.save_as(tmp_path / "map.png")
        words = " ".join(page.evaluate("() => window.__words"))
        assert "Restricted area, reason withheld" in words and "Not shown here" in words and not NAMES.search(words)
        from PIL import Image
        assert min(Image.open(tmp_path / "map.png").size) > 600 and page.evaluate("() => document.querySelectorAll('.leaflet-container').length") == 1
        page.context.close()


@pytest.fixture(scope="module")
def laid_out(built, tmp_path_factory) -> Path:
    """The demo project with a layout, and nothing confidential in it yet."""
    folder = shutil.copytree(built, tmp_path_factory.mktemp("laid") / "ridge")
    Project.open(folder).run("layout", log=quiet)
    return folder


@pytest.mark.parametrize("way", ["area", "generalised", "left_out"])
def test_what_is_not_kept_is_said_without_its_reason(laid_out, tmp_path, way):
    """A record that left a confidential entry out of the list of what is not kept would say that all is kept."""
    p = Project.open(shutil.copytree(laid_out, tmp_path / "ridge"))
    before = confidential.outward(p).a
    assert any(f["key"] == "turbines_fine" for f in before["findings"]) and not any(f["key"].startswith("withheld") for f in before["findings"])
    first = p.result("layout")["positions"][0]
    register.put(p, {"name": "Vobbleth shrine", "lat": first["lat"], "lon": first["lon"], "limit": "no_turbine", "form": "distance", "value": 40, "set_by": "authority", "office": "Ipsomark office", "paper": "Ipsomark letter", "confidential": way})
    full, out = baselines.assessment(p)[0], confidential.outward(p).a
    mine = [f["text"] for f in full["findings"] if "Vobbleth shrine" in f["text"]]
    assert len(mine) == 1 and first["id"] in mine[0]
    said = [f for f in out["findings"] if f["key"].startswith("withheld")]
    text = " ".join(f["text"] for f in said)
    assert said and said[0] is out["findings"][0] and said[0]["now"] and not NAMES.search(text)
    assert not any(f["key"] == "turbines_fine" for f in out["findings"])                     # "all turbines stand outside the no-turbine area" would not be true
    if way == "area":
        assert text.startswith(f"Restricted area, reason withheld (A1): not kept in the present layout ({first['id']} to move or drop)")
    else:
        assert "1 turbine of the present layout stands where an entry that is not shown here does not want it." in text and first["id"] not in text
    reporting.create(p, "restrictions_record", log=quiet)
    word = "".join(x for f in (p.folder / "reports").glob("Restrictions_Record*.docx") for n, x in texts(f) if n.endswith("word/document.xml"))
    plain = re.sub(r"<[^>]+>", "", word)
    assert said[0]["text"] in plain.replace("&amp;", "&") and "Nothing that the program can work out" not in plain and not NAMES.search(plain)
