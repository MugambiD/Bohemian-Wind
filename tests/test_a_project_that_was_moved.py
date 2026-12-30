"""A project that is moved together with its files finds them again, and asks once for what it cannot find.

Found on 30 December 2026: the project kept full paths to the wind data, the second reference and the atlas, so that after a move of
the folder the next run would not find them."""
import csv
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import demo, places
from bohemian_wind.project import Project, ProjectError

quiet = lambda *a: None  # noqa: E731


def second_reference(f: Path) -> Path:
    """An invented second reference: 20 years of monthly means."""
    f.parent.mkdir(parents=True, exist_ok=True)
    with open(f, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["date", "wind_speed"])
        for y in range(2005, 2026):
            for m in range(1, 13):
                w.writerow([f"{y}-{m:02d}-01", round(6.5 + 0.8 * ((m * 7 + y) % 5) / 5.0, 2)])
    return f


@pytest.fixture(scope="module")
def tree(tmp_path_factory):
    """One folder with a project and, beside it, the files it works from; the two steps that read them have run."""
    root = tmp_path_factory.mktemp("tree") / "Ridge work"
    p = demo.create(root / "Demo Ridge", today=date(2026, 11, 18))
    shutil.copytree(p.folder / "data", root / "Datasets" / "Mast")
    p.update("data", {"folder": str(root / "Datasets" / "Mast")})
    p.update("longterm", {"second_file": str(second_reference(root / "Datasets" / "Reference" / "second.csv"))})
    (root / "Datasets" / "Atlas").mkdir()
    (root / "Datasets" / "Atlas" / "XXX_wind-speed_100m.tif").write_bytes(b"not read here")
    p.update("map", {"gwa_dir": str(root / "Datasets" / "Atlas")})
    for s in ("data", "longterm", "map"):
        p.run(s, log=quiet)
    assert [p.status(s) for s in ("data", "longterm", "map")] == ["done"] * 3
    return root


@pytest.fixture()
def copy(tree, tmp_path):
    """The same, moved to another place under another name; at the place it was there is nothing any more."""
    shutil.copytree(tree, tmp_path / "Another name")
    away = tree.rename(tree.with_name("not here"))
    yield tmp_path / "Another name"
    away.rename(tree)


def up_to_date(p) -> list:
    return [p.status(s) for s in ("data", "longterm", "map")]


def test_what_was_moved_with_the_project_is_found_and_nothing_is_out_of_date(copy):
    before = (copy / "Demo Ridge" / "project.json").read_bytes()
    p = Project.open(copy / "Demo Ridge")
    assert Path(p.s["data"]["folder"]) == copy / "Datasets" / "Mast" and Path(p.s["longterm"]["second_file"]).is_file() and Path(p.s["map"]["gwa_dir"]).is_dir()
    assert up_to_date(p) == ["done"] * 3 and not p.missing() and "nothing has to run again" in p.moved
    assert (copy / "Demo Ridge" / "project.json").read_bytes() == before               # opening alone writes nothing
    p.run("data", log=quiet)                                                           # and the next run finds its files
    assert p.status("data") == "done"
    assert not Project.open(copy / "Demo Ridge").moved                                 # said once: the new paths are kept now


def test_a_project_of_an_earlier_version_finds_the_same_folders_beside_it(copy):
    f = copy / "Demo Ridge" / "project.json"
    s = json.loads(f.read_text(encoding="utf-8"))
    del s["places"]
    f.write_text(json.dumps(s), encoding="utf-8")
    p = Project.open(copy / "Demo Ridge")
    assert Path(p.s["data"]["folder"]) == copy / "Datasets" / "Mast" and up_to_date(p) == ["done"] * 3


def test_another_file_at_the_same_place_is_not_taken_for_the_old_one(copy):
    (copy / "Datasets" / "Reference" / "second.csv").write_text("date,wind_speed\n2020-01-01,5\n", encoding="utf-8")
    p = Project.open(copy / "Demo Ridge")
    assert [m["what"] for m in p.missing()] == ["the second reference"] and Path(p.s["data"]["folder"]).is_dir()


def test_one_file_shown_finds_the_others_by_the_same_move(copy, tmp_path):
    shutil.move(copy / "Datasets", tmp_path / "Elsewhere" / "Data of the ridge")
    p = Project.open(copy / "Demo Ridge")
    gone = p.missing()
    assert {m["what"] for m in gone} == {"the wind data", "the second reference", "the Global Wind Atlas files"} and [m["kind"] for m in gone] == ["folder", "file", "folder"]
    new = tmp_path / "Elsewhere" / "Data of the ridge"
    out = places.show(p, gone[1]["path"], str(new / "Reference" / "second.csv"))
    assert len(out["found"]) == 3 and not p.missing() and Path(p.s["data"]["folder"]) == new / "Mast" and up_to_date(p) == ["done"] * 3
    assert not Project.open(p.folder).missing()                                        # it is kept


def test_other_content_is_taken_only_as_a_new_choice(copy, tmp_path):
    (copy / "Datasets" / "Reference" / "second.csv").unlink()
    p = Project.open(copy / "Demo Ridge")
    other = second_reference(tmp_path / "third.csv")
    other.write_text(other.read_text(encoding="utf-8") + "2026-01-01,6.1\n", encoding="utf-8")
    old = p.s["longterm"]["second_file"]
    assert places.show(p, old, str(other))["different"] and p.s["longterm"]["second_file"] == old
    out = places.show(p, old, str(other), anyway=True)
    assert out["new_choice"] and p.s["longterm"]["second_file"] == str(other) and p.status("longterm") == "stale" and p.status("data") == "done"
    with pytest.raises(ProjectError, match="was not found"):
        places.show(p, str(other), str(tmp_path / "nothing.csv"))


def test_a_path_of_another_system_is_read_for_what_it_is():
    assert places.full("C:\\Users\\A\\data") and places.full("//server/share") and places.full("/home/a") and not places.full("constraints/boundary.geojson") and not places.full("")
    begins, now = places._moved_with("C:\\Users\\A\\Desktop\\Work\\Data\\mast.csv", Path("/home/b/Work/Data/mast.csv"))      # noqa: SLF001
    assert begins == ["C:", "Users", "A", "Desktop"] and now == Path("/home/b")
    assert places._by_move("C:\\Users\\A\\Desktop\\Atlas\\x.tif", (begins, now)) == Path("/home/b/Atlas/x.tif")              # noqa: SLF001
    assert places._by_move("D:\\Other\\x.tif", (begins, now)) is None                                                       # noqa: SLF001


@pytest.mark.screen
def test_the_page_asks_for_a_file_that_nobody_finds(copy, tmp_path):
    import on_screen
    shutil.move(copy / "Datasets", tmp_path / "Data")
    with on_screen.Program(tmp_path / "user", copy / "Demo Ridge") as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        page.wait_for_selector("#gone-files")
        said = page.inner_text("#gone-files")
        assert "3 files are not where they were" in said and "The wind data" in said and "found by the same move" in said
        page.evaluate("""now => { const real = window.fetch; window.fetch = (u, o) => String(u).endsWith('/api/pick') ? Promise.resolve(new Response(JSON.stringify({ path: now }), { status: 200 })) : real(u, o); }""", str(tmp_path / "Data" / "Mast"))
        page.click("[data-act='show-file']")
        page.wait_for_function("() => !document.querySelector('#gone-files')", timeout=20_000)
        P = run.ask("state")["project"]
        assert not P["missing"] and [s["status"] for s in P["steps"][:3]] == ["done"] * 3 and not page.faults
