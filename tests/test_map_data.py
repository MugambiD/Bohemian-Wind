"""What the maps show: one list of layers for the site map, the modules and the tools, made from what is on this computer."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from datetime import date
from pathlib import Path

import numpy as np
import pytest

from bohemian_wind import demo, mapdata, modules, terrain, toolbox
from bohemian_wind.app import server as srv
from bohemian_wind.project import Project

quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def ridge(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("ridge") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=quiet)
    return p


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "home")
    (tmp_path / "home").mkdir()


def by_key(d) -> dict:
    return {x["key"]: x for x in d["layers"]}


def test_a_finished_project_shows_everything_it_holds(ridge):
    d = mapdata.project_map(ridge)
    L = by_key(d)
    assert set(L) == {"relief", "contours", "wind", "turbines", "mast", "homes", "homes_noise", "homes_flicker", "noise_lines", "flicker_reach", "boundary", "zones", "land_left"}
    assert d["notes"] == [] and len(d["turbines"]) == 10 and d["rotor_m"] > 50 and d["point"]["label"] == "Met mast"
    for k in ("relief", "contours", "wind", "land_left"):
        assert (ridge.folder / L[k]["file"]).stat().st_size > 500 and L[k]["file"].startswith("map_layers/")
    assert L["contours"]["credit"].startswith("Terrain: invented") and L["wind"]["classes"] and all(c[1].startswith("#") for c in L["wind"]["classes"])
    assert f"{ridge.result('layout')['constraints']['buildable_km2']:.1f} km²" in L["land_left"]["name"]
    env = ridge.result("environment")
    seen = {q[2]: q for q in L["homes_noise"]["points"]}
    for r in env["noise"]["receptors"]:                       # the figures of the screening, unchanged
        assert abs(seen[r["name"]][3] - r["level_dba"]) < 0.051 and (seen[r["name"]][4] == 2) == bool(r["over_limit"])
    assert {f["properties"]["level"] for f in L["noise_lines"]["features"]} >= {40.0, env["noise"]["limit_dba"]}
    for module, on in d["defaults"].items():                  # every module starts with something on
        assert module in (*modules.KEYS, "sitemap", "overview", "baseline") and any(k in L for k in on), module
    assert set(modules.KEYS) <= set(d["defaults"])
    json.dumps(d)


def test_looking_changes_nothing_in_the_project_file(ridge):
    before = (ridge.folder / "project.json").read_bytes()
    mapdata.project_map(ridge)
    assert (ridge.folder / "project.json").read_bytes() == before and not ridge.changed_on_disk()
    assert all(ridge.status(s) == "done" for s in ("data", "longterm", "map", "layout", "environment"))


def test_two_windows_may_ask_at_the_same_moment_and_no_plotting_library_is_needed(ridge, tmp_path):
    import shutil
    shutil.rmtree(ridge.folder / "map_layers", ignore_errors=True)
    got, wrong = [], []

    def ask():
        try:
            got.append(json.dumps(mapdata.project_map(ridge), sort_keys=True))
        except Exception as e:  # noqa: BLE001
            wrong.append(e)
    ts = [threading.Thread(target=ask) for _ in range(6)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not wrong and len(set(got)) == 1 and not list((ridge.folder / "map_layers").glob("*.part*"))
    shutil.rmtree(ridge.folder / "map_layers")
    code = ("import sys\nfrom bohemian_wind.project import Project\nfrom bohemian_wind import mapdata\n"
            f"d = mapdata.project_map(Project.open({str(ridge.folder)!r}))\nassert any(x['key'] == 'wind' for x in d['layers'])\nprint('matplotlib.pyplot' in sys.modules)")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=Path(__file__).resolve().parents[1], timeout=120)
    assert r.returncode == 0 and r.stdout.strip() == "False", r.stderr[-1500:]


@pytest.mark.parametrize(("source", "makes", "layer"), [("terrain/grid.npz", "relief_picture", "relief"), ("maps/windfield_{h:g}m.npz", "wind_picture", "wind")])
def test_a_picture_never_passes_for_one_of_a_file_that_a_run_has_replaced_meanwhile(ridge, tmp_path, monkeypatch, source, makes, layer):
    """The page asks for its map while a run writes new files. The picture is then newer than the file and yet made of the old one."""
    p = Project.open(shutil.copytree(ridge.folder, tmp_path / "copy"))
    shutil.rmtree(p.folder / "map_layers", ignore_errors=True)
    file = p.folder / source.format(h=float(p.result("map")["height_m"]))
    draw, drawn = getattr(mapdata, makes), []

    def while_a_run_writes(what, path):
        out = draw(what, path)
        if not drawn:                                                 # the run puts another file in its place just now
            time.sleep(0.02)
            new = file.with_name("new" + file.suffix)
            shutil.copyfile(file, new)
            new.replace(file)
            os.utime(file)
            time.sleep(0.02)
            os.utime(path)                                            # ... and the picture is finished last
        drawn.append(path)
        return out
    monkeypatch.setattr(mapdata, makes, while_a_run_writes)
    mapdata.project_map(p)
    assert len(drawn) == 1
    assert layer in by_key(mapdata.project_map(p)) and len(drawn) == 2      # made again, of the file that is there now
    mapdata.project_map(p)
    assert len(drawn) == 2                                            # and then kept


def test_the_ground_says_no_more_than_its_heights_can_carry(tmp_path):
    g = terrain.from_function(lambda x, y: 500 + 8 * np.sin(x / 900) * np.cos(y / 700) + 2 * np.sin(x / 130), 1.0, 36.0, half_km=4, res=50, source="SRTM 1 arc-second: N01E036")
    assert mapdata.contour_lines(g, tmp_path / "c.json")["step_m"] == 5                       # radar heights are good to several metres
    g.source = "my survey"
    assert mapdata.contour_lines(g, tmp_path / "c.json")["step_m"] <= 2
    steep = terrain.from_function(lambda x, y: 1000 + 0.3 * x, 1.0, 36.0, half_km=4, res=50, source="SRTM")
    c = mapdata.contour_lines(steep, tmp_path / "d.json")
    lines = json.loads((tmp_path / "d.json").read_text())["lines"]
    assert c["step_m"] == 200 and len(lines) >= 10
    for h, pts in lines:                                                                       # a slope of 0.3: each line stands where its height is
        x, _ = steep.to_xy(np.array([p[0] for p in pts]), np.array([p[1] for p in pts]))
        assert np.abs(1000 + 0.3 * x - h).max() < 3
    from PIL import Image
    mapdata.relief_picture(g, tmp_path / "r.png")
    a = np.asarray(Image.open(tmp_path / "r.png").convert("RGB")).astype(float)
    assert a.shape[0] >= 600 and 150 < a.mean() < 245 and a.std() > 3                          # light, and not a blank
    flat = terrain.from_function(lambda x, y: 0 * x + 10.0, 1.0, 36.0, half_km=2, res=50)
    mapdata.relief_picture(flat, tmp_path / "f.png")
    assert np.asarray(Image.open(tmp_path / "f.png").convert("RGB")).std(axis=(0, 1)).max() == 0      # flat ground looks flat
    assert mapdata.contour_lines(flat, tmp_path / "e.json")["n"] == 0


def test_a_project_without_terrain_still_has_a_map(tmp_path):
    from bohemian_wind.project import Project
    p = Project.create(tmp_path / "p", "Hill", 1.0, 36.0, 1000)
    d = mapdata.project_map(p)
    assert d["notes"] == [mapdata.NO_GROUND] and d["centre"] == [1.0, 36.0] and [x["key"] for x in d["layers"]] == ["mast"]
    (south, west), (north, east) = d["view"]                                                   # a mast alone opens on the area its wind map covers
    assert (north - south) * 111.2 == pytest.approx(2 * p.s["map"]["half_km"], rel=0.01) == pytest.approx((east - west) * 111.2, rel=0.01)
    empty = Project.create(tmp_path / "q", "Nowhere")
    d = mapdata.project_map(empty)
    assert d["centre"] is None and d["layers"] == [] and d["notes"]


def test_a_tool_shows_the_places_it_was_given_and_what_it_found(tmp_path):
    for key, layers, turbines in (("mast_position", {"candidates"}, 6), ("noise_receptors", {"homes", "neighbours", "homes_noise"}, 6), ("parcels", {"parcels"}, 0),
                                  ("collector_network", set(), 17), ("visibility", {"viewpoints", "neighbours", "visibility"}, 6), ("flicker", {"homes", "homes_flicker"}, 4)):
        rec = toolbox.run(key, {}, out=tmp_path / key, log=quiet, example=True)
        d = mapdata.tool_map(key, {}, rec, None)
        assert layers <= set(by_key(d)) and len(d["turbines"]) == turbines, key
        assert d["notes"] == [mapdata.INVENTED] and "relief" not in by_key(d)                  # an example's places are made up: no real ground under them
        assert d["view"][0][0] < d["view"][1][0]
    rec = json.loads((tmp_path / "mast_position" / "run.json").read_text(encoding="utf-8"))
    names = [q[2] for q in by_key(mapdata.tool_map("mast_position", {}, rec, None))["candidates"]["points"]]
    assert names == [r[0] for r in rec["result"]["tables"][0]["rows"]]                         # the candidates of the table, by the same names
    rec = json.loads((tmp_path / "collector_network" / "run.json").read_text(encoding="utf-8"))
    d = mapdata.tool_map("collector_network", {}, rec, None)
    cables = {x["name"]: x["key"] in d["on"] for x in d["layers"] if x["kind"] == "result"}
    assert cables == {"Cables, shortest tree": False, "Cables in branches": False, "Cables in strings": True}      # three layouts lie over each other: one shows


def test_a_tool_on_the_open_project_stands_on_the_projects_own_map(ridge):
    rec = toolbox.run("lengths", {"turbines": str(ridge.folder / "layout" / "turbines.csv"), "connection_lat": demo.LAT, "connection_lon": demo.LON + 0.05, "terrain": "flat"}, out=ridge.folder / "tools" / "lengths_20261224-010203", log=quiet)
    d = mapdata.tool_map("lengths", {}, rec, ridge)
    assert d["own"] and {"relief", "turbines", "mast"} <= set(by_key(d)) and any(x["group"] == "Result" for x in d["layers"])
    assert [t["id"] for t in d["turbines"]] == [q["id"] for q in ridge.result("layout")["positions"]]
    m = mapdata.project_map(ridge)                                                             # and the roads and cables of that run are on every other map
    assert "cables" in by_key(m) or "roads" in by_key(m)
    form = mapdata.tool_map("mast_position", {"turbines": str(ridge.folder / "layout" / "turbines.csv")}, None, ridge)
    assert form["own"] and len(form["turbines"]) == 10
    assert mapdata.tool_map("cash_flow", {"project": str(ridge.folder)}, None, ridge)["layers"] == []      # nothing in it has a place: no map


def test_every_tool_with_a_place_in_its_inputs_says_so():
    for t in toolbox.listing():
        assert t["places"] == mapdata.holds_places([(p["key"], p["kind"]) for p in t["params"]]), t["key"]
    has = {t["key"] for t in toolbox.listing() if t["places"]}
    assert {"mast_position", "noise", "access_roads", "collector_network", "visibility", "site_check", "parcels", "several_masts"} <= has and not {"cash_flow", "storage", "turbine_library"} & has


def test_the_application_serves_the_maps_and_their_pictures(ridge, tmp_path, monkeypatch):
    from test_desktop import call, free_port
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    server, app, url = srv.serve(free_port(), open_browser=False, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        app.set_project(ridge)
        app.tidied.set()
        mark = app.state()["project"]["map_mark"]
        d = app.tool_map({"key": "mast_position", "values": {"turbines": str(ridge.folder / "layout" / "turbines.csv")}})
        assert d["own"] and app.state()["project"]["map_mark"] == mark                          # looking changed nothing
        assert call(port, "/tiles/wrong/streets/3/1/1")[0] == 403 and call(port, f"/tiles/{app.token}/streets/3/1/1")[0] == 503      # switched off
        assert call(port, "/mapfiles/wrong/x/y.png")[0] == 403 and call(port, f"/mapfiles/{app.token}/../../config.json")[0] in (400, 404)
        ridge.update("layout", {"n_turbines": 9})
        assert app.state()["project"]["map_mark"] != mark                                       # a change: the page asks for the map again
        ridge.update("layout", {"n_turbines": 10})
    finally:
        server.shutdown()
        server.server_close()
