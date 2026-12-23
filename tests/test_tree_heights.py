"""Trees with a height in the roughness model: roughness and lift from the height, and the reading of the maps."""
import math
import sys
from pathlib import Path

import numpy as np
import pytest

rasterio = pytest.importorskip("rasterio")
from rasterio.transform import from_origin  # noqa: E402

from bohemian_wind import terrain, toolbox  # noqa: E402
from bohemian_wind.flow import fields  # noqa: E402
from bohemian_wind.flow import roughness as R  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
LAT, LON = 1.0, 36.0
quiet = lambda *a, **k: None  # noqa: E731


def raster(path, a, d, crs="EPSG:4326", x0=None, y0=None, nodata=None, dtype="uint8"):
    n = a.shape[0]
    x0, y0 = (LON - n * d / 2, LAT + n * d / 2) if x0 is None else (x0, y0)
    with rasterio.open(path, "w", driver="GTiff", height=n, width=n, count=1, dtype=dtype, crs=crs, transform=from_origin(x0, y0, d, d), nodata=nodata) as f:
        f.write(a.astype(dtype), 1)
    return path


@pytest.fixture(scope="module")
def maps(tmp_path_factory):
    """Grass everywhere; in the east the land cover says trees, 15 m high to 0.1 degrees out and 1 m beyond."""
    t = tmp_path_factory.mktemp("trees")
    n, d = 600, 0.001
    cover, high = np.full((n, n), 30), np.zeros((n, n))
    cover[:, 330:] = 10
    high[:, 330:400], high[:, 400:] = 15, 1
    return {"cover": raster(t / "cover.tif", cover, d, nodata=0), "trees": raster(t / "trees.tif", high, d, nodata=255), "dir": t}


def test_the_height_gives_roughness_and_lift(maps):
    m = R.from_rasters([maps["cover"]], LAT, LON, 25.0, trees=maps["trees"])
    in_wood, thin, open_ground = (6000.0, 0.0), (15000.0, 0.0), (-6000.0, 0.0)
    assert math.exp(m.at(*in_wood)) == pytest.approx(1.5) and math.exp(m.at(*thin)) == pytest.approx(0.10) and math.exp(m.at(*open_ground)) == pytest.approx(0.03)
    lift = R.RoughnessMap(m.x, m.y, m.d)
    assert lift.at(*in_wood) == pytest.approx(10.0) and lift.at(*thin) == 0 and lift.at(*open_ground) == 0
    assert m.tree_height == pytest.approx(15.0) and 0.10 < m.tree_share < 0.20 and m.trees_missing < 0.01
    without = R.from_rasters([maps["cover"]], LAT, LON, 25.0)
    assert without.d is None and math.exp(without.at(*in_wood)) == pytest.approx(1.0)


def test_the_lift_is_felt_over_ten_times_itself_upwind():
    a = np.arange(-600.0, 601.0, 3.0)
    d = np.where(np.meshgrid(a, a)[0] >= 0, 9.0, 0.0)                    # trees east of x = 0
    m = R.RoughnessMap(a, a.copy(), np.zeros_like(d), d=d)
    assert m.displaced(500.0, 0.0, 90.0, 30.0) == pytest.approx(9.0) and m.displaced(-500.0, 0.0, 90.0, 30.0) == pytest.approx(0.0)
    # 30 m inside the edge, wind from the open: 90 m are felt, weights falling from 1 to 0; the first third is trees: 1 - (2/3)^2
    assert m.displaced(30.0, 0.0, 270.0, 1.0)[0] == pytest.approx(9.0 * (1 - (2 / 3) ** 2), abs=0.8)
    assert R.RoughnessMap(a, a.copy(), np.zeros_like(d)).displaced(500.0, 0.0, 90.0, 30.0) == pytest.approx(0.0)


def test_over_a_wide_forest_the_profile_is_the_log_law_above_the_lifted_ground():
    a = np.arange(-25000.0, 25001.0, 100.0)
    h = 15.0
    m = R.RoughnessMap(a, a.copy(), np.full((a.size, a.size), np.log(0.1 * h)), d=np.full((a.size, a.size), 2 / 3 * h))
    lift = m.displaced(0.0, 0.0, 0.0, 30.0)[0]
    u = R.speeds(R.rings_upwind(m, 0.0, 0.0, 0.0, 30.0), np.array([60.0, 120.0]) - lift)[0]
    assert u[1] / u[0] == pytest.approx(math.log(110 / 1.5) / math.log(50 / 1.5))


def test_the_grid_gives_what_the_points_give_and_nothing_changes_without_trees(maps):
    m = R.from_rasters([maps["cover"]], LAT, LON, 26.0, trees=maps["trees"])
    g = terrain.from_function(lambda x, y: np.zeros_like(x), LAT, LON, half_km=5.0, res=100.0)
    centres = np.arange(4) * 90.0
    whole = R.ratio_grid(m, g, (0.0, 0.0), centres, 100.0, step_m=100.0)
    X, Y = np.meshgrid(g.x[::10], g.y[::10])
    assert whole[:, ::10, ::10].reshape(4, -1) == pytest.approx(R.ratios(m, X, Y, (0.0, 0.0), centres, 100.0), abs=0.002)
    i, j = g.index(0.0, 0.0)
    assert whole[:, i, j] == pytest.approx(1.0, abs=1e-9)
    wood, grass = g.index(4500.0, 0.0), g.index(-4500.0, 0.0)
    from_open = whole[3, wood[0], wood[1]]                                 # wind from the west has the forest for 1 km only: the lift is felt, the drag hardly
    assert (whole[:3, wood[0], wood[1]] < 0.95).all() and 0.95 < from_open < 1.0 and (whole[:, grass[0], grass[1]] > 0.98).all()
    bare = R.from_rasters([maps["cover"]], LAT, LON, 26.0, trees=raster(maps["dir"] / "none.tif", np.zeros((600, 600)), 0.001, nodata=255))
    assert bare.tree_share == 0 and (bare.d == 0).all()


def test_heights_in_another_projection_and_with_holes(maps, tmp_path):
    mx = 111319.49 * LON                                                  # web Mercator, 25 m cells, 20 m trees everywhere but for a hole
    my = math.log(math.tan(math.pi / 4 + math.radians(LAT) / 2)) * 6378137.0
    a = np.full((2400, 2400), 20.0)
    a[:, :600] = 255
    f = raster(tmp_path / "merc.tif", a, 25.0, "EPSG:3857", mx - 30000, my + 30000, nodata=255)
    m = R.from_rasters([maps["cover"]], LAT, LON, 25.0, trees=f)
    assert math.exp(m.at(0.0, 0.0)) == pytest.approx(2.0) and m.tree_height == pytest.approx(20.0)
    assert m.trees_missing == pytest.approx(0.2, abs=0.02) and math.exp(m.at(-20000.0, 0.0)) == pytest.approx(0.03)
    with pytest.raises(R.RoughnessError, match="holds nothing for this place"):
        R.from_rasters([maps["cover"]], LAT, LON, 25.0, trees=raster(tmp_path / "far.tif", np.full((50, 50), 10), 0.001, x0=100.0, y0=50.0, nodata=255))
    (tmp_path / "no.tif").write_text("not a map", encoding="utf-8")
    with pytest.raises(R.RoughnessError, match="not a map the program can read"):
        R.from_rasters([maps["cover"]], LAT, LON, 25.0, trees=tmp_path / "no.tif")


def test_a_users_own_roughness_lengths_stay_and_only_the_lift_is_added(maps, tmp_path):
    z0 = raster(tmp_path / "z0.tif", np.full((600, 600), 0.4), 0.001, dtype="float32")
    m = R.from_rasters([z0], LAT, LON, 25.0, what="roughness", trees=maps["trees"])
    assert np.exp(m.ln_z0) == pytest.approx(0.4, rel=1e-5) and m.d.max() == pytest.approx(10.0)


def test_the_flow_model_says_what_the_trees_do(maps):
    g = terrain.from_function(lambda x, y: np.zeros_like(x), LAT, LON, half_km=5.0, res=200.0)
    c = {"grid": g, "centres": np.arange(12) * 30.0, "height_m": 100.0, "keep_half_m": 4000.0}
    plain = fields._flow_roughness(fields.FlowContext(**c, settings={"landcover_file": str(maps["cover"])}))
    tall = fields._flow_roughness(fields.FlowContext(**c, settings={"landcover_file": str(maps["cover"]), "trees_file": str(maps["trees"])}))
    said = " ".join(tall.notes)
    assert "15 m high on average" in said and "lift the wind" in said and "counted twice" in said and "not a canopy with a height" in " ".join(plain.notes)
    assert any("Their height is not in the map" in s for s in plain.cautions) and not any("Their height is not in the map" in s for s in tall.cautions)
    k = tall.grid.index(3800.0, 0.0)
    assert (tall.ratio[:, k[0], k[1]] < plain.ratio[:, k[0], k[1]]).all()


def test_the_tool_and_the_project_use_the_heights(maps, tmp_path):
    v = {"lat": LAT, "lon": LON, "source": "file", "file": str(maps["cover"]), "trees_file": str(maps["trees"]), "half_km": 5, "height_m": 100}
    r = toolbox.run("land_cover", v, out=tmp_path / "a", log=quiet)["result"]
    t = r["data"]["trees"]
    assert t["height_m"] == pytest.approx(15.0) and len(t["lifted_m"]) == 12 and t["mean_z0_without_m"] != pytest.approx(r["data"]["mean_z0_m"])
    assert "Lifted by trees, m" in r["tables"][1]["head"] and len(r["tables"][1]["head"]) == len(r["tables"][1]["rows"][0])
    assert any("Do not take the shear from the ground" in n for n in r["notes"])
    p = Project.create(tmp_path / "p", "Trees")
    assert "trees_file" not in p.roughness_settings()
    kept = p.path("terrain", "trees.tif")
    kept.write_bytes(Path(maps["trees"]).read_bytes())
    assert p.roughness_settings()["trees_file"] == str(kept)
    p.s["map"]["trees_file"] = "none"
    assert "trees_file" not in p.roughness_settings()
    p.s["map"]["trees_file"] = str(maps["cover"])
    assert p.roughness_settings()["trees_file"] == str(maps["cover"])


def test_tile_names_and_what_is_fetched(tmp_path, monkeypatch):
    assert R.quadkey(-11.8, 31.45) == "3001211" and R.quadkey(57.3, -3.0) == "0311332" and R.quadkey(55.9, -2.3) == "0311333"
    x, y = (int(v) for v in (0, 0))
    tile = 2 * math.pi * 6378137.0 / 2 ** 7                               # a tile of the web map at level 7, coarse cells of 2 km
    key = R.quadkey(LAT, LON)
    for i, ch in enumerate(key):
        x, y = 2 * x + (ch in "13"), 2 * y + (ch in "23")
    west, north = -math.pi * 6378137.0 + x * tile, math.pi * 6378137.0 - y * tile
    n = 156
    raster(tmp_path / f"{key}.tif", np.full((n, n), 12), tile / n, "EPSG:3857", west, north, nodata=255)
    real = rasterio.open
    monkeypatch.setattr(R, "TREES", str(tmp_path / "{key}.tif"))
    monkeypatch.setattr(rasterio, "open", lambda p, *a, **k: real(str(p).replace("/vsicurl/", ""), *a, **k))
    said = []
    f = R.fetch_trees(LAT, LON, 10.0, tmp_path / "kept", log=said.append)
    with real(f) as s:
        assert s.crs.to_epsg() == 3857 and set(np.unique(s.read(1))) <= {12, 255}
    assert "tree heights" in said[0] and R.fetch_trees(LAT, LON, 10.0, tmp_path / "kept", log=said.append) == f and len(said) == 1


# ---------- what the page says of the masts ----------

def test_the_page_holds_what_the_shear_test_found():
    pd = pytest.importorskip("pandas")
    sys.path.insert(0, str(ROOT / "tools" / "public_mast_tests"))
    import shear_from_ground as sg
    d = pd.read_csv(ROOT / "tools" / "public_mast_tests" / "shear_from_ground.csv")
    s = sg.score(d)
    s = s[s.group == "hold-out"]
    ways, page = ["fixed", "land_cover", "with_trees"], (ROOT / "docs" / "validation" / "flow-models.md").read_text(encoding="utf-8")
    table = page.split("| Mean absolute error of the exponent, second group |")[1].split("\n\n")[0].splitlines()
    for name, part in (("Trees on a tenth", s[s.trees >= 10]), ("Fewer trees", s[s.trees < 10]), ("All ", s)):
        row = next(ln for ln in table if ln.startswith(f"| {name}")).split("|")
        assert str(len(part)) in row[1] and [float(c) for c in row[2:5]] == pytest.approx(part[ways].mean().tolist(), abs=0.0006), name


def test_the_exponent_of_a_known_profile_comes_back():
    pd = pytest.importorskip("pandas")
    sys.path.insert(0, str(ROOT / "tools" / "public_mast_tests"))
    import shear_from_ground as sg
    rng, t = np.random.default_rng(1), pd.date_range("2024-01-01", periods=6000, freq="10min")
    top, way = pd.Series(rng.uniform(5, 15, 6000), index=t), pd.Series(rng.uniform(0, 360, 6000), index=t)
    low = top * 0.5 ** np.where(way < 180, 0.1, 0.3)
    g = sg.by_sector(low, top, way, 40.0, 80.0)
    assert len(g) == 12 and g.exponent[2] == pytest.approx(0.1) and g.exponent[8] == pytest.approx(0.3)


def test_new_land_cover_or_trees_put_the_wind_map_out_of_date(maps, tmp_path):
    """The maps a tool puts into a project are inputs of the wind map, although no setting names them."""
    p = Project.create(tmp_path / "p", "Marks")
    other = p.inputs("map")
    p.path("terrain", "landcover.tif").write_bytes(Path(maps["cover"]).read_bytes())
    assert p.inputs("map") == other                                       # the linear model does not read them
    p.s["map"]["engine"] = "roughness"
    with_cover = p.inputs("map")
    p.path("terrain", "trees.tif").write_bytes(Path(maps["trees"]).read_bytes())
    assert p.inputs("map") != with_cover
    p.s["map"]["trees_file"] = "none"
    assert p.inputs("map") != with_cover                                  # a choice was made, and it is a setting
