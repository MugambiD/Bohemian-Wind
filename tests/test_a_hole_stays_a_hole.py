"""A hole in a boundary stays a hole: in every file format that is read, and in everything that works with an area. The two site-check tools, which lost it until 0.8.0-dev, are held in
test_a_first_look_promises_no_more_than_is_known.py. Everything here is invented: 4.05 km x 4.05 km with 2.05 km x 2.05 km taken out, 12.2 km2 (the edges lie between the points of the 50 m grid)."""
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import baselines, demo, gis, landstates, mapdata, terrain, toolbox  # noqa: E402
from bohemian_wind.environment import constraints  # noqa: E402
from bohemian_wind.environment import desk_baseline as dk  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.toolbox import layout_goals, noise_bands  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
G = terrain.from_function(lambda x, y: np.zeros_like(x), -5.0, 35.0, half_km=4.0, res=50.0)


def square(half, turn=False):
    ring = [tuple(float(v) for v in G.to_latlon(x, y)) for x, y in ((-half, -half), (half, -half), (half, half), (-half, half), (-half, -half))]
    return ring[::-1] if turn else ring


OUTER, INNER, KM2 = square(2025), square(1025, turn=True), 4.05 ** 2 - 2.05 ** 2
IN_THE_HOLE, ON_THE_LAND = tuple(float(v) for v in G.to_latlon(0, 0)), tuple(float(v) for v in G.to_latlon(1500, 0))


def geojson(path):
    path.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"name": "Ring (invented)"},
                                                                           "geometry": {"type": "Polygon", "coordinates": [[[b, a] for a, b in r] for r in (OUTER, INNER)]}}]}), encoding="utf-8")
    return path


def kml_text():
    said = lambda r: " ".join(f"{b},{a},0" for a, b in r)  # noqa: E731
    return ('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>Ring (invented)</name><Polygon><outerBoundaryIs><LinearRing><coordinates>'
            f"{said(OUTER)}</coordinates></LinearRing></outerBoundaryIs><innerBoundaryIs><LinearRing><coordinates>{said(INNER)}</coordinates></LinearRing></innerBoundaryIs></Polygon></Placemark></Document></kml>")


def write(tmp_path, kind):
    if kind == "geojson":
        return geojson(tmp_path / "ring.geojson")
    if kind == "kml":
        (tmp_path / "ring.kml").write_text(kml_text(), encoding="utf-8")
        return tmp_path / "ring.kml"
    if kind == "kmz":
        with zipfile.ZipFile(tmp_path / "ring.kmz", "w") as z:
            z.writestr("doc.kml", kml_text())
        return tmp_path / "ring.kmz"
    if kind == "multi":
        f = tmp_path / "multi.geojson"
        f.write_text(json.dumps({"type": "Feature", "properties": {}, "geometry": {"type": "MultiPolygon", "coordinates": [[[[b, a] for a, b in r] for r in (OUTER, INNER)]]}}), encoding="utf-8")
        return f
    parts = gis.write_shapefile(tmp_path / "ring", "polygon", [gis.GFeature("polygon", [OUTER, INNER], {"Name": "Ring"})], [("Name", "C", 20, 0)], gis.crs_for(-5.0, 35.0))
    with zipfile.ZipFile(tmp_path / "ring.zip", "w") as z:
        for p in parts:
            z.write(p, Path(p).name)
    return tmp_path / "ring.zip"


@pytest.mark.parametrize("kind", ["geojson", "kml", "kmz", "multi", "shapefile"])
def test_every_format_keeps_it(tmp_path, kind):
    f = [q for q in constraints.read_features(write(tmp_path, kind)) if q.kind == "polygon"]
    assert len(f) == 1 and len(f[0].coords) == 2
    mask = constraints.polygon_mask(G, f[0])
    assert float(mask.sum()) * G.res ** 2 / 1e6 == pytest.approx(KM2, rel=0.01) and not mask[G.index(0, 0)] and mask[G.index(1500, 0)]


def test_the_project_area_the_baseline_and_the_map_keep_it(tmp_path):
    p = Project.create(tmp_path / "p", "Ring (invented)", -5.0, 35.0, 1000)
    p.update("layout", {"boundary_file": str(geojson(tmp_path / "ring.geojson"))})
    drawn = [q for q in mapdata.of_project(p, "land")["layers"] if q["key"] == "boundary"][0]["features"] if hasattr(mapdata, "of_project") else mapdata.polygons([f.coords for f in p.features("boundary")], "x")
    assert len(drawn[0]["geometry"]["coordinates"]) == 2
    b = baselines._area(p)
    assert dk.bl.project_area_km2(b) == pytest.approx(KM2, rel=0.01)
    r = toolbox.run("baseline_assessment", {"boundary": str(tmp_path / "ring.geojson"), "map": "none"}, out=tmp_path / "ba", log=quiet)["result"]
    assert "12.2 km" in json.dumps(r, ensure_ascii=False)


def test_the_layout_and_the_ground_under_it_keep_it(tmp_path):
    from bohemian_wind.environment.constraints import Rules, buildable
    ring = constraints.read_features(geojson(tmp_path / "ring.geojson"))
    mask, rep = buildable(G, Rules(radius_km=3.9, slope_max_pct=30, elevation_max_m=None, min_mean_ws=None, exclusion_buffer_m=0, line_buffer_m=0, receptor_setback_m=0), boundary=ring)
    assert rep["buildable_km2"] == pytest.approx(KM2, rel=0.01) and not mask[G.index(0, 0)]
    # a closed zone with a hole leaves the ground in the hole free
    mask, rep = buildable(G, Rules(radius_km=3.9, slope_max_pct=30, elevation_max_m=None, min_mean_ws=None, exclusion_buffer_m=0, line_buffer_m=0, receptor_setback_m=0), exclusions=ring)
    assert mask[G.index(0, 0)] and not mask[G.index(1500, 0)]
    p = demo.create(tmp_path / "Demo Ridge")
    p.s["layout"].update(boundary_file=str(tmp_path / "ring.geojson"))
    lay = {"capacity_mw": 12.0, "turbine": {"hub_m": 100, "rotor_m": 160, "rated_kw": 6000}, "positions": [{"id": "T1", "lat": IN_THE_HOLE[0], "lon": IN_THE_HOLE[1]}, {"id": "T2", "lat": ON_THE_LAND[0], "lon": ON_THE_LAND[1]}]}
    got = landstates.Ground(p, []).under(lay)["turbines"]
    assert got[0]["state"] == "needs a check" and "outside the site boundary" in got[0]["why"] and got[1]["state"] == "unknown"


def test_places_to_keep_clear_and_hard_ground_keep_it(tmp_path):
    f = geojson(tmp_path / "ring.geojson")
    short = layout_goals._clear(f, 300.0)(type("Site", (), {"grid": G}))
    x, y = np.array([0.0, 1500.0, 925.0, 2125.0]), np.zeros(4)
    assert short(x, y) == pytest.approx([0.0, 300.0, 200.0, 200.0], abs=1.0)             # in the hole 1,025 m from the edge; on the area; 100 m from it on either side
    hard = noise_bands.hard_cells(G, f)
    assert not hard[G.index(0, 0)] and hard[G.index(1500, 0)]
