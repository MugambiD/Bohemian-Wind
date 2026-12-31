"""The four jobs of the first page: analyse a met mast, calculate noise, make a wind map, assess an existing layout. Each begins there, without a full
project and without another step before it. Everything here is invented."""
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demo, tasks, toolbox  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
PLACE = {"lat": demo.LAT, "lon": demo.LON}


@pytest.fixture(scope="module")
def ridge(tmp_path_factory) -> Project:
    p = demo.create(tmp_path_factory.mktemp("jobs") / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False, "n_turbines": 4})
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p


def with_ground(p: Project, ridge: Project) -> Project:
    """The terrain that the program would ask the internet for."""
    p.path("terrain", "grid.npz").parent.mkdir(exist_ok=True)
    shutil.copy2(ridge.folder / "terrain" / "grid.npz", p.path("terrain", "grid.npz"))
    return p


def test_two_open_a_tool_that_runs_on_files_of_its_own_and_two_begin_a_small_project():
    J = {j["key"]: j for j in tasks.jobs()}
    assert list(J) == ["mast", "noise", "windmap", "existing"]
    listed = {t["key"]: t for t in toolbox.listing()}
    for k in ("mast", "noise"):
        t = listed[J[k]["opens"].split(":")[1]]
        assert t["has_example"] and not any(q["key"] == "project" and q["required"] for q in t["params"])
    assert J["windmap"]["runs"] == ["data", "map"] and J["existing"]["runs"] == ["data", "map", "layout"]


def test_a_wind_map_from_the_files_of_a_mast(ridge, tmp_path):
    home = tmp_path / "home"
    p, runs, shows = tasks.begin(home, "windmap", {"wind": "mast", "source": str(ridge.folder / "data"), "name": "My hill", **PLACE})
    assert p.folder == home / "My hill" and shows == "map"
    with_ground(p, ridge)
    for s in runs:
        p.run(s, log=quiet)
    assert p.status("map") == "done" and p.result("data")["mean_ws"] == ridge.result("data")["mean_ws"]
    # a second one of the same name stands beside the first
    q, _, _ = tasks.begin(home, "windmap", {"wind": "mast", "source": str(ridge.folder / "data"), "name": "My hill", **PLACE})
    assert q.folder == home / "My hill 2" and p.folder.is_dir()


def test_an_existing_layout_with_its_own_turbine(ridge, tmp_path):
    f = ridge.folder / "layout" / "turbines.csv"
    p, runs, shows = tasks.begin(tmp_path / "home", "existing", {"wind": "mast", "source": str(ridge.folder / "data"), "positions": str(f), "turbine": "custom", "rated_kw": "3000", "rotor_m": "120", "hub_m": "100", **PLACE})
    assert shows == "layout" and runs[-1] == "layout" and p.s["map"]["height_m"] == 100
    with_ground(p, ridge)
    for s in runs:
        p.run(s, log=quiet)
    lay, was = p.result("layout"), ridge.result("layout")["positions"]
    assert lay["turbine"]["rated_kw"] == 3000 and lay["turbine"]["hub_m"] == 100 and lay["p50_gwh"] > 5
    assert [(round(q["lat"], 5), round(q["lon"], 5)) for q in lay["positions"]] == [(round(q["lat"], 5), round(q["lon"], 5)) for q in was]      # not one is moved


def test_what_is_missing_is_said_before_anything_is_made(ridge, tmp_path):
    home, data = tmp_path / "home", str(ridge.folder / "data")
    for given, says in (({}, "Choose the logger files of the mast"), ({"source": str(tmp_path / "nowhere")}, "There is nothing at"), ({"wind": "atlas", "source": data}, "Give the latitude and the longitude"),
                        ({"wind": "a guess", "source": data}, "The wind comes from one of these")):
        with pytest.raises(tasks.TaskError, match=says):
            tasks.begin(home, "windmap", given)
    with pytest.raises(tasks.TaskError, match="Choose the file with the turbine positions"):
        tasks.begin(home, "existing", {"source": data})
    with pytest.raises(tasks.TaskError, match="No job of the first page"):
        tasks.begin(home, "mast", {})                                       # that one opens its tool
    bad = tmp_path / "positions.csv"
    bad.write_text("nothing,of,ours\n1,2,3\n", encoding="utf-8")
    with pytest.raises((ProjectError, ValueError)):
        tasks.begin(home, "existing", {"source": data, "positions": str(bad), **PLACE})
    assert not home.exists() or not list(home.iterdir())                    # and what could not be set up is not left behind


@pytest.mark.screen
def test_from_the_first_page(ridge, tmp_path):
    import on_screen
    with on_screen.Program(tmp_path / "user", None) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1366, 768)
        page.wait_for_selector(".jobs .task")
        assert page.locator(".jobs .task b").all_inner_texts() == [j["title"] for j in tasks.jobs()]
        for key, form in (("mast", "[data-toolform]"), ("noise", "[data-toolform]")):
            page.click(f'.jobs [data-start="{key}"]')
            page.wait_for_selector(form)
            assert page.locator("[data-act='tool-run']").count() >= 1
            on_screen.go(page, "home")
            page.wait_for_selector(".jobs .task")
        page.click('.jobs [data-start="windmap"]')
        page.click('[data-job-go="windmap"]')
        page.wait_for_selector("#jobform [role=alert]")
        assert "Choose the logger files of the mast" in page.inner_text("#jobform [role=alert]") and page.locator("#jobform").count() == 1
        page.fill("#jb-source", str(ridge.folder / "data"))
        page.click("#jobform summary")
        page.fill("#jb-name", "My hill")
        page.click('[data-job-go="windmap"]')
        page.wait_for_function("() => document.querySelector('.page.stage[data-stage=\"map\"]')", timeout=60_000)      # it goes on at the page of the map
        on_screen.until(lambda: any(s["key"] == "data" and s["result"] for s in run.ask("state")["project"]["steps"]), 120, "the mast was not read")
        assert run.ask("state")["project"]["name"] == "My hill"
        page.context.close()
