"""Three layers of the map are worked out only when somebody switches them on: the slope of the ground, the land cover and the wakes. The list names them, the
map opens without them, and a look at them writes nothing into the project. Everything here is invented."""
import math
import shutil
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demo, mapdata, mapmade  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.terrain import Grid  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("layers") / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False, "n_turbines": 5})
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p.folder


@pytest.fixture
def project(made, tmp_path, monkeypatch) -> Project:
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    shutil.copytree(made, tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


def files(folder: Path) -> dict:
    return {str(f.relative_to(folder)): f.stat().st_mtime_ns for f in folder.rglob("*") if f.is_file()}


def test_the_list_names_them_and_nothing_is_worked_out_until_one_is_asked_for(project, monkeypatch):
    before = files(project.folder)
    monkeypatch.setattr(mapmade, "deficit", lambda *a, **k: pytest.fail("the wakes were worked out though nobody asked for them"))
    got = {x["key"]: x for x in mapdata.project_map(project)["layers"]}
    assert {"slope", "wakes"} <= set(got) and "land_cover" not in got                       # the project holds no land cover
    assert all(got[k]["waits"] and got[k]["classes"] and got[k]["bounds"] for k in ("slope", "wakes"))
    assert not list(mapdata.kept(project).glob("made_*")) and not any(k in v for v in mapdata.MODULE_LAYERS.values() for k in mapmade.KEYS)      # no page starts with one
    monkeypatch.undo()
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(project.folder.parent / "cache"))
    a = mapmade.make(project, "slope")
    at = a.stat().st_mtime_ns
    assert mapmade.make(project, "slope") == a and a.stat().st_mtime_ns == at                # once, and kept
    assert files(project.folder) == before


def test_the_slope_is_the_one_that_the_siting_rules_read(project):
    from PIL import Image
    grid = Grid.load(project.folder / "terrain" / "grid.npz")
    im = np.asarray(Image.open(mapmade.make(project, "slope")).convert("RGBA"))
    v, n = grid.slope_pct, im.shape[0] // grid.slope_pct.shape[0]
    assert n >= 1 and im.shape[0] == n * v.shape[0] and im.shape[1] == n * v.shape[1]
    for i, j in [(k, m) for k in range(3, v.shape[0], 17) for m in range(5, v.shape[1], 19)]:
        px = im[im.shape[0] - 1 - (i * n + n // 2), j * n + n // 2]                         # the picture is north up, the grid counts from the south
        want = next((c for low, _, c in reversed(mapmade.SLOPE) if v[i, j] >= low), None)
        assert (px[3] == 0) if want is None else tuple(px[:3]) == mapmade._rgb(want), (i, j, v[i, j])      # noqa: SLF001


def test_the_wakes_lie_behind_the_turbines_and_not_before_them(project):
    x, y, slower = mapmade.deficit(project)
    w, lay = mapmade._wind(project), project.result("layout")                               # noqa: SLF001
    d, t = lay["turbine"]["rotor_m"], math.radians(w["wd"])
    down = (-math.sin(t), -math.cos(t))                                                     # where the wind goes
    at = lambda px, py: float(slower[int(np.argmin(np.abs(y - py))), int(np.argmin(np.abs(x - px)))])      # noqa: E731
    far = lambda q: q["x"] * down[0] + q["y"] * down[1]                                     # noqa: E731
    first, last = min(lay["positions"], key=far), max(lay["positions"], key=far)
    assert at(last["x"] + 4 * d * down[0], last["y"] + 4 * d * down[1]) > 10.0              # four rotors behind the last one
    assert abs(at(first["x"] - 4 * d * down[0], first["y"] - 4 * d * down[1])) < 0.5        # and nothing before the first one
    assert -0.01 <= np.nanmin(slower) and np.nanmax(slower) < 100.01                        # at the rotor itself the model stands still
    layer = next(q for q in mapdata.project_map(project)["layers"] if q["key"] == "wakes")
    assert f"wind from {w['wd']}° at {w['ws']:g} m/s" in layer["name"] and "the loss of a year is in Layout and energy" in layer["note"]


def test_the_wakes_are_drawn_again_for_another_layout_and_not_for_one_out_of_date(project):
    a = mapmade.make(project, "wakes")
    old = a.read_bytes()
    project.update("layout", {"n_turbines": 3})
    assert "wakes" not in {q["key"] for q in mapdata.project_map(project)["layers"]}        # of a layout that no longer holds nothing is offered
    project.run("layout", log=quiet)
    assert "wakes" in {q["key"] for q in mapdata.project_map(project)["layers"]} and mapmade.make(project, "wakes").read_bytes() != old


def test_the_land_cover_in_the_words_of_its_table(project, tmp_path):
    rasterio = pytest.importorskip("rasterio")
    from PIL import Image
    grid = Grid.load(project.folder / "terrain" / "grid.npz")
    (s, w), (n, e) = mapdata.bounds_of(grid)
    v = np.full((60, 60), 30, np.uint8)
    v[:, 30:], v[50:, :10] = 10, 80                                                         # grass in the west, trees in the east, water in the south-west corner
    f = tmp_path / "cover.tif"
    with rasterio.open(f, "w", driver="GTiff", height=60, width=60, count=1, dtype="uint8", crs="EPSG:4326", transform=rasterio.transform.from_bounds(w, s, e, n, 60, 60)) as dst:
        dst.write(v, 1)
    project.s["map"]["landcover_file"] = str(f)
    layer = next(q for q in mapdata.project_map(project)["layers"] if q["key"] == "land_cover")
    from bohemian_wind.flow import roughness
    assert [c[0] for c in layer["classes"]] == [str(roughness.TABLE[c][0]) for c in (10, 30, 80)] and f.name in layer["note"]
    im = np.asarray(Image.open(mapmade.make(project, "land_cover")).convert("RGBA"))
    H, W = im.shape[:2]
    for (i, j), c in {(H // 4, W // 4): 30, (H // 2, 3 * W // 4): 10, (H - 3, 3): 80}.items():
        assert tuple(im[i, j][:3]) == mapmade._rgb(mapmade.COVER[c]), c                     # noqa: SLF001


def test_the_page_gets_the_picture_and_nobody_else(project, tmp_path):
    import on_screen
    from bohemian_wind.app.server import project_id
    with on_screen.Program(tmp_path / "user", project.folder) as run:
        layer = next(x for x in run.ask("sitemap")["layers"] if x["key"] == "slope")
        get = lambda token, who, name: urllib.request.urlopen(f"{run.url}mapmade/{token}/{who}/{name}?v={layer['v']}", timeout=60)      # noqa: E731, S310
        me = project_id(project.folder)
        with get(run.token, me, layer["file"]) as r:
            assert r.status == 200 and r.headers["Content-Type"] == "image/png" and r.read(8) == b"\x89PNG\r\n\x1a\n"
        for token, who, name, code in (("another", me, layer["file"], 403), (run.token, "another", layer["file"], 404), (run.token, me, "everything.png", 404)):
            with pytest.raises(urllib.error.HTTPError) as err:
                get(token, who, name)
            assert err.value.code == code
