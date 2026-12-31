"""No road runs through ground that is closed to it, in a project with a site baseline and no restrictions register as in one with a register. Until 0.8.0-dev a small closed place of a
baseline was missed between the cells of the search, a road was pulled through it by its share of a leg, and *From the layout to its cost* did not read the baseline at all. Everything here is invented."""
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import confidential, gis, terrain, toolbox  # noqa: E402
from bohemian_wind.environment import baseline as bl  # noqa: E402
from bohemian_wind.environment.restrictions import Turbine  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.toolbox import civilkit, keepout  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731


def baseline(folder, places, buffer, lat0=-5.0, lon0=35.0, half=3400.0) -> Path:
    """A baseline file with one feature at each place (metres east and north), and a project area round it."""
    mlon, mlat = terrain.metres_per_degree(lat0)
    ll = lambda x, y: (lat0 + y / mlat, lon0 + x / mlon)  # noqa: E731
    ring = [ll(*p) for p in ((-half, -half), (half, -half), (half, half), (-half, half), (-half, -half))]
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / "20261231_TEST_Baseline1A_Rev01.zip"
    of = lambda i: dict(Category="Grave or cemetery", ID=f"G{i + 1:02d}", Source="Field visit", Buffer_m=buffer, NoBuild="", Receptor="", Status="", Photo="", Notes="")  # noqa: E731
    with zipfile.ZipFile(f, "w") as z:
        for name, kind, feats, fields in (("ProjectArea", "polygon", [gis.GFeature("polygon", [ring], dict(ID="PA", Source="Other", Notes=""))], bl.AREA_FIELDS),
                                          ("Point", "point", [gis.GFeature("point", [ll(*p)], of(i)) for i, p in enumerate(places)], bl.TEMPLATE_FIELDS)):
            for q in gis.write_shapefile(folder / "w" / name, kind, feats, fields, gis.crs_for(lat0, lon0)):
                z.write(q, q.name)
    assert bl.read(f).ok
    return f


def lines(path, lat0=-5.0, lon0=35.0, part="Road") -> dict:
    mlon, mlat = terrain.metres_per_degree(lat0)
    return {f["properties"]["name"]: np.array([[(p[0] - lon0) * mlon, (p[1] - lat0) * mlat] for p in f["geometry"]["coordinates"]])
            for f in json.loads(Path(path).read_text(encoding="utf-8"))["features"] if f["properties"]["part"] == part}


def nearest(drawn: dict, places) -> float:
    return min(float(np.hypot(*(line - np.array(p)).T).min()) for line in drawn.values() for p in places)


@pytest.fixture(scope="module")
def ridge(tmp_path_factory) -> dict:
    d = tmp_path_factory.mktemp("ridge")
    Project.create(d / "site" / "invented site", "Ridge (invented)", -5.0, 35.0, 1200)
    return {"at": d, "site": civilkit.invented_site(d / "site")}


# (place, distance to keep): in 0.8.0-dev the road came as near as 95, 83, 81, 0, 3 and 1 m
@pytest.mark.parametrize("place, keep", [((-1900, -297), 100), ((12, -411), 100), ((911, 936), 100), ((-704, -342), 20), ((651, -1032), 20), ((937, 533), 20)])
def test_the_road_keeps_the_distance_to_a_place_of_the_baseline(ridge, tmp_path, place, keep):
    r = toolbox.run("access_roads", {**ridge["site"], "baseline": str(baseline(tmp_path, [place], keep))}, out=tmp_path / "run", log=quiet)["result"]
    assert not r["data"]["unreached"] and nearest(lines(tmp_path / "run" / "roads.geojson"), [place]) >= keep + 2.5          # the edge of a road 5 m wide
    assert not any("kept clear" in c or "left alone" in c for c in r["cautions"]) and any("Grave or cemetery" in n for n in r["notes"])


def test_where_closed_ground_shuts_every_way_there_is_no_road(ridge, tmp_path):
    wall = [(-600, y) for y in range(-3300, 3301, 150)]                                                                               # a row of graves from edge to edge
    r = toolbox.run("access_roads", {**ridge["site"], "baseline": str(baseline(tmp_path, wall, 100))}, out=tmp_path / "run", log=quiet)["result"]
    assert len(r["data"]["unreached"]) == 5 and any("areas kept clear close every way" in c for c in r["cautions"])


def test_a_shared_route_misses_no_small_place_between_its_cells(tmp_path):
    t = tmp_path / "t.csv"
    mlon, mlat = terrain.metres_per_degree(-5.0)
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i + 1},{-5 + y / mlat:.7f},{35 + x / mlon:.7f}\n" for i, (x, y) in enumerate(((-900, 0), (900, 0)))), encoding="utf-8")
    place = (40, 40)                                                                                                                  # between the 100 m cells the ground is walked on
    r = toolbox.run("lengths", {"turbines": str(t), "terrain": "flat", "baseline": str(baseline(tmp_path, [place], 30))}, out=tmp_path / "run", log=quiet)["result"]
    c = np.array(json.loads((tmp_path / "run" / "routes.geojson").read_text(encoding="utf-8"))["features"][0]["geometry"]["coordinates"])
    line = np.column_stack([(c[:, 0] - 35.0) * mlon, (c[:, 1] + 5.0) * mlat])
    dense = np.vstack([np.linspace(a, b, 60) for a, b in zip(line[:-1], line[1:])])
    assert np.hypot(*(dense - np.array(place)).T).min() >= 30 and not any("kept clear" in q for q in r["cautions"])


def test_a_line_that_still_runs_through_is_named_and_a_confidential_place_is_not(tmp_path):
    p = Project.create(tmp_path / "p", "Ridge (invented)", -5.0, 35.0, 1200)
    p.attach("baseline", baseline(tmp_path / "b", [(0, 0), (1500, 60)], 40))
    b, G = p.baseline(), terrain.from_function(lambda x, y: np.zeros_like(x), -5.0, 35.0, half_km=3.0, res=50.0)
    rows = keepout.of_baseline(b.path, b, None, 170.0, 140.0)
    road = [("The road to T1", np.array([[-1000.0, 0.0], [2000.0, 0.0]]))]
    said = keepout.still_met(rows, "roads", road, G, Turbine(170.0, 140.0, half={"roads": 2.5}))
    assert len(said) == 1 and "(G01) is to be kept clear by 40 m, and is not: The road to T1 runs 80 m nearer than that" in said[0]          # 60 m is far enough
    confidential.set_feature(p, "G01", confidential.LEFT_OUT)
    p.save()
    rows = keepout.of_the_project(p.folder)
    said = keepout.still_met(rows, "roads", road, G, Turbine(170.0, 140.0, half={"roads": 2.5}))
    assert len(said) == 1 and said[0].startswith("A confidential feature of the site baseline") and "G01" not in said[0] and "rave" not in said[0]


def test_the_chain_reads_the_baseline_and_the_cables_say_what_they_run_through(tmp_path):
    rec = toolbox.run("design_chain", out=tmp_path / "plain", log=quiet, example=True)
    a = {k: v for k, v in rec["inputs"].items() if v is not None}
    p = Project.open(a["project"])
    lat0, lon0 = p.site()["lat"], p.site()["lon"]
    mlon, mlat = terrain.metres_per_degree(lat0)
    T = np.array([[(q["lon"] - lon0) * mlon, (q["lat"] - lat0) * mlat] for q in p.result("layout")["positions"]])
    where = [(q["lat"], q["lon"]) for q in p.result("layout")["positions"]]
    away = lambda c: float(np.hypot(*(T - c).T).min())  # noqa: E731
    plain, cables = lines(next((tmp_path / "plain").glob("1 */roads.geojson")), lat0, lon0), lines(next((tmp_path / "plain").glob("5 */collector.geojson")), lat0, lon0, "Cable")
    on_road = max((c for line in plain.values() for c in line[20:-20]), key=lambda c: min(away(c), 600.0))
    on_cable = max(((q[0] + q[-1]) / 2 for q in cables.values()), key=away)
    places = [tuple(float(v) for v in c) for c in (on_road, on_cable)]
    p.attach("baseline", baseline(tmp_path / "b", places, 30, lat0, lon0, 9000.0))
    p.attach("positions", p.folder / "layout" / "turbines.csv")                                                                       # they stay where they are
    p.run("layout", log=quiet)
    assert np.allclose([(q["lat"], q["lon"]) for q in p.result("layout")["positions"]], where, atol=1e-6)
    again = toolbox.run("design_chain", a, out=tmp_path / "closed", log=quiet)
    assert nearest(plain, places[:1]) < 1 and nearest(lines(next((tmp_path / "closed").glob("1 */roads.geojson")), lat0, lon0), places) >= 32.5
    got, before = again["result"]["data"], rec["result"]["data"]
    assert got["cable_km"] == before["cable_km"]                                                                                      # a longer cable waits for a decision
    assert any("The cable from" in c and "nearer than that" in c for c in again["result"]["cautions"])
    assert any("not round those of the site baseline" in c for c in again["result"]["cautions"])
