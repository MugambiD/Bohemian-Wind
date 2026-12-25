"""Shapefiles, GeoPackages and the site baseline. Run: python -m pytest tests/test_baseline.py -q

Every site here is invented (the demo site, Demo Ridge): no real baseline is used in the tests.
"""
import shutil
import sqlite3
import struct
import sys
import zipfile
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, gis, terrain  # noqa: E402
from bohemian_wind.environment import baseline as bl  # noqa: E402
from bohemian_wind.environment import constraints as cs  # noqa: E402

LAT, LON = demo.LAT, demo.LON
M_LAT, M_LON = 110574.0, 111320.0 * np.cos(np.radians(LAT))


def ll(pts):
    """Local metres east and north of the demo mast to (lat, lon)."""
    return [(LAT + y / M_LAT, LON + x / M_LON) for x, y in pts]


def ring(pts):
    r = ll(pts)
    return [r + r[:1]]


def feat(kind, pts, **props):
    return gis.GFeature(kind, ring(pts) if kind == "polygon" else ll(pts), props)


def zip_layers(folder: Path, name: str, layers: dict, crs=None, drop=()) -> Path:
    """layers: {layer name: (geometry, features, fields)} written as shapefiles and zipped under name."""
    crs = crs or gis.crs_for(LAT, LON)
    work = folder / f".{name}"
    out = folder / name
    with zipfile.ZipFile(out, "w") as z:
        for lname, (geom, feats, fields) in layers.items():
            for q in gis.write_shapefile(work / lname, geom, feats, fields, crs):
                if q.suffix not in drop:
                    z.write(q, q.name)
    shutil.rmtree(work)
    return out


AREA = [(-3400, -6600), (3300, -6800), (3600, 6500), (-3200, 6900)]
F = bl.TEMPLATE_FIELDS


def project_area():
    return ("polygon", [feat("polygon", AREA, ID="PA", Source="Other", Notes="")], bl.AREA_FIELDS)


# ---------- gis ----------

def test_shapefile_round_trip_in_utm(tmp_path):
    crs = gis.crs_for(LAT, LON)
    assert (crs.zone, crs.south, crs.epsg) == (36, True, 32736)
    holed = gis.GFeature("polygon", ring([(-1000, -1000), (1000, -1000), (1000, 1000), (-1000, 1000)])
                         + ring([(-200, -200), (200, -200), (200, 200), (-200, 200)]), {"Name": "field", "Size": 4.0})
    gis.write_shapefile(tmp_path / "areas", "polygon", [holed], [("Name", "C", 20, 0), ("Size", "N", 8, 1)], crs)
    gis.write_shapefile(tmp_path / "pts", "point", [feat("point", [(10, 20)], Name="a"), feat("point", [(-5, 7)], Name="b")],
                        [("Name", "C", 5, 0)], crs)
    lay = gis.read_layers(tmp_path / "areas.shp")[0]
    assert lay.geometry == "polygon" and lay.crs == crs and not lay.problems
    f = lay.features[0]
    assert len(f.coords) == 2 and f.props["Name"] == "field" and f.props["Size"] == pytest.approx(4.0)
    for got, want in zip(f.coords, holed.coords):          # the writer may turn a ring round: compare as sets of corners
        g, w = np.asarray(got, dtype=float), np.asarray(want, dtype=float)
        assert len(g) == len(w)
        assert np.abs(g[:, None, :] - w[None, :, :]).max(axis=2).min(axis=0).max() < 1e-7
        assert np.abs(g[:, None, :] - w[None, :, :]).max(axis=2).min(axis=1).max() < 1e-7
    pts = gis.read_layers(tmp_path / "pts.shp")[0]
    assert [p.props["Name"] for p in pts.features] == ["a", "b"]
    assert np.allclose(pts.features[0].coords[0], ll([(10, 20)])[0], atol=1e-8)
    lat, lon = gis.utm_to_latlon(*gis.utm_forward(LAT, LON, 36, True), 36, True)
    assert abs(lat - LAT) < 1e-9 and abs(lon - LON) < 1e-9


def test_missing_part_and_foreign_datum_are_refused(tmp_path):
    lays = {"Point": ("point", [feat("point", [(0, 0)], Category="Borehole", ID="B1")], F)}
    no_prj = zip_layers(tmp_path, "no_prj.zip", lays, drop=(".prj",))
    lay = gis.read_layers(no_prj)[0]
    assert any(q["code"] == "E04" and q["level"] == "error" for q in lay.problems)
    with pytest.raises(cs.ConstraintError, match="prj"):
        cs.read_features(no_prj)
    arc = zip_layers(tmp_path, "arc.zip", lays, drop=(".prj",))
    with zipfile.ZipFile(arc, "a") as z:
        z.writestr("Point.prj", 'PROJCS["Arc_1960_UTM_Zone_36S",GEOGCS["GCS_Arc_1960",DATUM["D_Arc_1960",SPHEROID['
                                '"Clarke_1880_RGS",6378249.145,293.465]],PRIMEM["Greenwich",0],UNIT["Degree",0.0174532925199433]],'
                                'PROJECTION["Transverse_Mercator"],PARAMETER["False_Easting",500000],PARAMETER["False_Northing",'
                                '10000000],PARAMETER["Central_Meridian",33],PARAMETER["Scale_Factor",0.9996],'
                                'PARAMETER["Latitude_Of_Origin",0],UNIT["Meter",1]]')
    lay = gis.read_layers(arc)[0]
    assert any(q["code"] == "E05" for q in lay.problems) and not lay.features
    wkt2 = ('PROJCRS["WGS 84 / UTM zone 35S",BASEGEOGCRS["WGS 84",DATUM["World Geodetic System 1984",ELLIPSOID["WGS 84",'
            '6378137,298.257223563]]],CONVERSION["UTM zone 35S",METHOD["Transverse Mercator"],PARAMETER["Latitude of natural '
            'origin",0],PARAMETER["Longitude of natural origin",27],PARAMETER["Scale factor at natural origin",0.9996],'
            'PARAMETER["False easting",500000],PARAMETER["False northing",10000000]],CS[Cartesian,2],LENGTHUNIT["metre",1]]')
    assert gis.parse_wkt(wkt2) == gis.utm_crs(35, True)


def _gpkg(path: Path, srs: int, tables: dict) -> None:
    """A minimal GeoPackage: tables {name: (geometry type, [(wkb, {field: value})])}."""
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE gpkg_spatial_ref_sys (srs_name TEXT, srs_id INTEGER PRIMARY KEY, organization TEXT, "
                "organization_coordsys_id INTEGER, definition TEXT, description TEXT)")
    con.execute("INSERT INTO gpkg_spatial_ref_sys VALUES (?,?,?,?,?,?)", ("WGS 84 / UTM 36S", srs, "EPSG", srs,
                                                                         gis.crs_from_epsg(srs).wkt(), ""))
    con.execute("CREATE TABLE gpkg_contents (table_name TEXT PRIMARY KEY, data_type TEXT, identifier TEXT, description TEXT, "
                "last_change TEXT, min_x REAL, min_y REAL, max_x REAL, max_y REAL, srs_id INTEGER)")
    con.execute("CREATE TABLE gpkg_geometry_columns (table_name TEXT, column_name TEXT, geometry_type_name TEXT, srs_id INTEGER, "
                "z TINYINT, m TINYINT)")
    for name, (gtype, rows) in tables.items():
        fields = list(rows[0][1])
        con.execute(f'CREATE TABLE "{name}" (fid INTEGER PRIMARY KEY, geom BLOB, ' + ", ".join(f'"{k}" TEXT' for k in fields) + ")")
        con.execute("INSERT INTO gpkg_contents VALUES (?,?,?,?,?,?,?,?,?,?)", (name, "features", name, "", "", 0, 0, 0, 0, srs))
        con.execute("INSERT INTO gpkg_geometry_columns VALUES (?,?,?,?,?,?)", (name, "geom", gtype, srs, 0, 0))
        for wkb, props in rows:
            blob = b"GP" + bytes([0, 1]) + struct.pack("<i", srs) + wkb       # no envelope, little endian
            con.execute(f'INSERT INTO "{name}" (geom, ' + ", ".join(f'"{k}"' for k in props) + ") VALUES (?" + ",?" * len(props) + ")",
                        (blob, *props.values()))
    con.commit()
    con.close()


def test_geopackage(tmp_path):
    crs = gis.utm_crs(36, True)
    e, n = gis.utm_forward(LAT, LON, 36, True)
    pt = struct.pack("<BI2d", 1, 1, e + 100.0, n + 50.0)
    sq = [(e, n), (e + 500, n), (e + 500, n + 500), (e, n + 500), (e, n)]
    poly = struct.pack("<BIII", 1, 3, 1, len(sq)) + b"".join(struct.pack("<2d", *q) for q in sq)
    _gpkg(tmp_path / "site.gpkg", crs.epsg, {"Receptor": ("POINT", [(pt, {"Category": "Home", "ID": "H1"})]),
                                             "ProjectArea": ("POLYGON", [(poly, {"ID": "PA"})])})
    layers = {lay.name: lay for lay in gis.read_layers(tmp_path / "site.gpkg")}
    assert set(layers) == {"Receptor", "ProjectArea"}
    h = layers["Receptor"].features[0]
    assert h.props == {"Category": "Home", "ID": "H1"} or h.props.get("ID") == "H1"
    lat, lon = h.coords[0]
    assert np.allclose(gis.utm_forward(lat, lon, 36, True), (e + 100.0, n + 50.0), atol=1e-3)
    assert layers["ProjectArea"].features[0].kind == "polygon"


def test_constraints_read_shapefiles_and_refuse_metres(tmp_path):
    lays = {"zones": ("polygon", [feat("polygon", [(0, 0), (500, 0), (500, 500)], name="Wetland")], [("name", "C", 20, 0)])}
    z = zip_layers(tmp_path, "zones.zip", lays)
    got = cs.read_features(z)
    assert got[0].kind == "polygon" and got[0].name == "Wetland"
    with zipfile.ZipFile(z) as zz:
        zz.extractall(tmp_path / "loose")
    assert cs.read_features(tmp_path / "loose" / "zones.shp")[0].name == "Wetland"
    e, n = gis.utm_forward(LAT, LON, 36, True)
    (tmp_path / "metres.geojson").write_text('{"type":"FeatureCollection","features":[{"type":"Feature","properties":{},'
                                             f'"geometry":{{"type":"Point","coordinates":[{e},{n}]}}}}]}}', encoding="utf-8")
    with pytest.raises(cs.ConstraintError, match="not latitude and longitude"):
        cs.read_features(tmp_path / "metres.geojson")


# ---------- the baseline ----------

def test_demo_example_is_clean(tmp_path):
    z = demo.baseline_example(tmp_path, date(2026, 6, 10), fmt=1)
    assert z.name == "20260610_DEMO_Baseline1_Rev00.zip"
    b = bl.read(z)
    assert b.ok and not b.warnings, b.issues
    assert b.name == {"date": "20260610", "code": "DEMO", "n": 1, "rev": 0, "ext": "zip"}
    assert len(b.items) == 35 and len(bl.receptor_groups(b)) == 17          # 13 homes and 4 villages
    cats = {r["key"]: r for r in bl.summary(b)["categories"]}
    assert cats["house"]["buffers_m"] == [500.0] and cats["met_mast"]["buffers_m"] == [320.0]   # 2 rotors of 160 m
    assert cats["fence"]["buffers_m"] == [0.0] and cats["protected_area"]["nobuild"] == 1


def test_name_rule(tmp_path):
    z = demo.baseline_example(tmp_path, date(2026, 6, 10))
    bad = tmp_path / "site baseline final.zip"
    shutil.copyfile(z, bad)
    assert [e["code"] for e in bl.read(bad).errors] == ["E02"]
    assert bl.read(bad, check_name=False).ok
    future = tmp_path / "20990101_DEMO_Baseline2_Rev01.zip"
    shutil.copyfile(z, future)
    assert "future" in bl.read(future).errors[0]["text"]
    assert bl.parse_name("20260610_ZM-11_Baseline 2_Rev03_KMZ.kmz") == {"date": "20260610", "code": "ZM-11", "n": 2, "rev": 3,
                                                                       "ext": "kmz"}
    assert [e["code"] for e in bl.read(tmp_path / "x.shp").errors] == ["E01"]


def test_categories_are_read_from_what_people_write():
    for text, key in (("House_011", "house"), ("Houses inhabited", "house"), ("Runofff", "drainage"), ("Dam02", "water_body"),
                      ("Molasses trough", "farm_structure"), ("Track_002", "track"), ("Telecommunication tower", "tower"),
                      ("33 kV line", "distribution_line"), ("Abandoned house", "ruin"), ("Local landing strip", "airfield"),
                      ("Trignometric station", "survey_beacon"), ("Borehole", "water_point")):
        assert bl.match_category(text)[0] == key, text
    assert bl.match_category("Spaceport") == (None, "none")
    assert bl.base_id("House_011-3-3") == "House_011" and bl.base_id("H07") == "H07"
    for name, role in (("20260519_XX001_Baseline 2_Immission_Rev00", "receptor"), ("Project Area", "project_area"),
                       ("Project area 2km buffer", "study_area"), ("Exclusion", "exclusion"), ("GPS tracks", "survey"),
                       ("Contours", None)):
        assert bl.role_of(name) == role, name
    assert {c.key for c in bl.CATEGORIES} == set(bl.BY_KEY) and len(bl.CATEGORIES) == 54
    guide = (Path(__file__).resolve().parents[1] / "docs" / "site-baseline.md").read_text(encoding="utf-8")
    assert bl.guide_table() in guide                 # the guide's table comes from the code
    for c in bl.CATEGORIES:                          # the guide's list is the code's list
        assert f"**{c.label}**" in guide and bl.buffer_rule_text(c.buffer) in guide, c.label
    for c in bl.CATEGORIES:
        assert c.kinds and set(c.kinds) <= set("PLA") and bl.buffer_rule_m(c.buffer, 200, 160) >= 0


def test_a_messy_baseline_reports_every_rule(tmp_path):
    desc = [("Descriptio", "C", 40, 0), ("Buffer", "N", 8, 1), ("Notes", "C", 40, 0)]
    pts = [feat("point", [(500, 500)], Descriptio="Borehole_01", Buffer=None, Notes=""),
           feat("point", [(900, 900)], Descriptio="Village", Buffer=None, Notes=""),               # a village is an area
           feat("point", [(150000, 0)], Descriptio="Borehole_02", Buffer=None, Notes=""),          # 150 km away
           feat("point", [(700, -400)], Descriptio="Other", Buffer=None, Notes="a sign"),          # Other needs its buffer
           feat("point", [(-700, -400)], Descriptio="Spaceport", Buffer=None, Notes="")]
    lines = [feat("line", [(0, 0), (900, 100)], Descriptio="Runofff", Buffer=85.0, Notes=""),
             feat("line", [(0, 300), (900, 400)], Descriptio="Runofff", Buffer=90.0, Notes=""),
             feat("line", [(-500, 0), (-500, 0)], Descriptio="Track_002", Buffer=None, Notes="")]    # no length
    polys = [feat("polygon", [(0, 2000), (400, 2400), (400, 2000), (0, 2400)], Descriptio="Dam", Buffer=None, Notes="")]   # a bow tie
    homes = [feat("point", [(1000 + dx, -2000 + dy)], Descriptio="House_011", Buffer=None, Notes="")
             for dx, dy in ((0, 0), (12, 0), (12, 12), (0, 12), (6, 16))]                      # the corners of an outline
    homes += [feat("point", [(-1500, 1500)], Descriptio="House_012", Buffer=None, Notes="")]
    z = zip_layers(tmp_path, "20260519_ZZ01_Baseline2_Rev00.zip",
                   {"ProjectArea": project_area(), "Point": ("point", pts, desc), "Line": ("line", lines, desc),
                    "Polygon": ("polygon", polys, desc), "Immission": ("point", homes, desc),
                    "Contours": ("line", [feat("line", [(0, 0), (10, 10)], Descriptio="1650", Buffer=None, Notes="")], desc)})
    b = bl.read(z)
    errors, warnings = {e["code"] for e in b.errors}, {w["code"] for w in b.warnings}
    assert errors == {"E06", "E11", "E12", "E13", "E14", "E15", "E16"}, b.errors
    assert {"W01", "W02", "W05", "W08", "W12", "W16", "W19"} <= warnings, b.warnings
    e15 = next(e for e in b.errors if e["code"] == "E15")
    assert e15["id"] == "Borehole_02" and "147 km from the project area" in e15["text"]
    groups = {g["id"]: g for g in bl.receptor_groups(b)}
    assert len(groups["House_011"]["points"]) == 5 and "House_012" in groups
    w = bl.write_checklist(b, tmp_path)
    md = w["md"].read_text(encoding="utf-8")
    assert "cannot be used" in md and "E15" in md and "Nothing here is an accredited or bankable assessment" in md


def test_buffer_given_as_text_is_an_error(tmp_path):
    fields = [("Category", "C", 20, 0), ("ID", "C", 10, 0), ("Buffer_m", "C", 10, 0), ("Source", "C", 20, 0)]
    z = zip_layers(tmp_path, "20260519_ZZ02_Baseline1_Rev00.zip",
                   {"ProjectArea": project_area(),
                    "Point": ("point", [feat("point", [(0, 0)], Category="Borehole", ID="B1", Buffer_m="lots", Source="Field visit"),
                                        feat("point", [(50, 0)], Category="Borehole", ID="B2", Buffer_m="120,5", Source="GPS")], fields)})
    b = bl.read(z)
    assert [(e["code"], e["id"]) for e in b.errors] == [("E17", "B1")]
    assert b.items[0].buffer_file == pytest.approx(120.5) and b.items[0].source == "Field visit"


def test_buffers_their_order_and_the_receptor_point_nearest_the_turbines(tmp_path):
    b = bl.read(demo.baseline_example(tmp_path, date(2026, 6, 10)))
    home = next(i for i in b.items if i.id == "H01")
    assert bl.buffer_of(home, None, 200, 160) == (500.0, "default")
    home.buffer_file = 650.0
    assert bl.buffer_of(home, None, 200, 160) == (650.0, "file")
    assert bl.buffer_of(home, {"house": 400}, 200, 160) == (400.0, "yours")
    rows = {r["name"]: r for r in bl.receptor_rows(b, lambda la, lo: ((np.asarray(lo) - LON) * M_LON, (np.asarray(la) - LAT) * M_LAT),
                                                    turbines_xy=np.array([[3600.0, -3000.0]]))}
    v = rows["VI01"]                     # the village round (3600, -1500): its edge nearest a turbine to the south
    assert v["source"] == "baseline" and v["n_points"] > 50 and v["y"] < -2000 and abs(v["x"] - 3600) < 800


def test_siting_layers_and_the_project_area(tmp_path):
    b = bl.read(demo.baseline_example(tmp_path, date(2026, 6, 10), fmt=1))
    g = terrain.from_function(lambda x, y: 1500.0 + 0 * x, LAT, LON, half_km=8.0, res=50.0, source="flat")
    layers = bl.siting_layers(b, g, 200.0, 160.0, {"house": 600})
    labels = [lab for lab, _ in layers]
    assert labels[0] == "Home, lived in: 600 m (13)" and "Fence, wall or hedge" not in " ".join(labels)
    assert any(lab.startswith("Protected area: 500 m") for lab in labels)
    rules = cs.Rules(radius_km=7.0, boundary_label="the project area", boundary_setback_m=80.0)
    ok, rep = cs.buildable(g, rules, boundary=[cs.Feature("polygon", p, "pa") for p in b.project_area], layers=layers)
    steps = [s["rule"] for s in rep["steps"]]
    assert steps[1:3] == ["Outside the project area", "Within 80 m of the edge of the project area (the rotor radius)"]
    hx, hy = g.to_xy(*next(i for i in b.items if i.id == "H01").coords[0])
    r, c = g.index(np.array([hx + 550.0]), np.array([hy]))
    assert not ok[r, c].any()                                   # 550 m from a home with a 600 m buffer
    r, c = g.index(np.array([0.0]), np.array([0.0]))
    assert not ok[r, c].any()                                   # the met mast keeps two rotors clear


def test_template_example_and_check_command(tmp_path, capsys):
    t = bl.template(tmp_path, "XX 001!", 2, gis.utm_crs(35, True), date(2026, 6, 10))
    assert t.name == "20260610_XX001_Baseline1B_Rev00.zip"
    names = zipfile.ZipFile(t).namelist()
    for layer in ("ProjectArea", "StudyArea", "Point", "Line", "Polygon", "Receptor", "Survey"):
        for ext in (".shp", ".shx", ".dbf", ".prj", ".cpg"):
            assert f"20260610_XX001_Baseline1B_Rev00_{layer}{ext}" in names
    assert "categories.csv" in names and "README.txt" in names
    assert bl.main(["check", str(t), "--no-write"]) == 1                 # empty: no project area
    assert "E08" in capsys.readouterr().out
    assert bl.main(["example", "--out", str(tmp_path)]) == 0
    ex = next(tmp_path.glob("*_DEMO_Baseline1A_Rev00.zip"))
    assert bl.main(["check", str(ex)]) == 0 and (tmp_path / "baseline_check.md").is_file()
    assert bl.main(["categories"]) == 0 and "Home, lived in" in capsys.readouterr().out


@pytest.mark.parametrize("fmt", [1, 2])
def test_export_reads_back_clean(tmp_path, fmt):
    b = bl.read(demo.baseline_example(tmp_path, date(2026, 6, 10), fmt=fmt))
    out = bl.export(b, tmp_path, "used", {"house": 600}, 200.0, 160.0, turbines_latlon=[(LAT, LON)])
    assert out["layers"]["receptor"] == 17 and out["layers"]["exclusion"] >= 1 and out["layers"]["buffer"] >= 1
    again = bl.read(out["zip"], check_name=False)
    assert again.ok and not again.warnings, again.issues
    homes = [i for i in again.items if i.category == "house" and i.role == "receptor"]
    assert len(homes) == 13
    pts = [i for i in again.items if i.role == "point"]
    assert {i.id for i in pts} >= {"MM01", "BH01"}
    with zipfile.ZipFile(out["kmz"]) as z:
        kml = z.read("doc.kml").decode("utf-8")
    assert kml.count("<Folder>") == 8 and "VI01" in kml


# ---------- in a project ----------

def test_project_with_a_baseline(tmp_path):
    pytest.importorskip("py_wake")
    from bohemian_wind.project import Project, ProjectError
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    example = next((p.folder / "constraints").glob("*_DEMO_Baseline1A_Rev00.zip"))
    bad = tmp_path / "20261118_DEMO_Baseline1_Rev01.zip"
    with zipfile.ZipFile(example) as src, zipfile.ZipFile(bad, "w") as dst:
        for n in src.namelist():
            if not n.endswith("_ProjectArea.prj"):
                dst.writestr(n, src.read(n))
    with pytest.raises(ProjectError, match="not taken"):
        p.attach("baseline", bad)
    p = Project.open(p.folder)
    assert p.state()["baseline_refused"]["errors"] >= 1 and (p.folder / "constraints" / "baseline_check.md").is_file()
    rel = p.attach("baseline", example)
    assert rel == f"constraints/{example.name}" and p.state()["baseline_refused"] is None
    assert p.state()["baseline"]["receptors"] == 17
    quiet = lambda m: None  # noqa: E731
    for step in ("data", "longterm", "map", "layout", "environment", "pack"):
        p.run(step, log=quiet)
    lay = p.result("layout")
    rules = [s["rule"] for s in lay["constraints"]["steps"]]
    assert "Outside the project area" in rules and any(r.startswith("Home, lived in: 500 m") for r in rules)
    assert not any(r.startswith("Exclusion zones") for r in rules)                        # the old files are not used
    assert lay["baseline"]["file"] == rel and lay["receptor_origin"]["baseline"] == 17
    env = p.result("environment")
    names = {h["name"] for h in env["noise"]["receptors"]}
    assert {"H01", "VI01"} <= names
    pack = p.result("pack")
    files = {Path(f["file"]).name for f in pack["files"]}
    assert {"turbines_shapefile.zip", f"{example.stem}_as_used.zip", f"{example.stem}_as_used.kmz", "baseline_check.md"} <= files
    turbines = gis.read_layers(p.folder / pack["folder"] / "turbines_shapefile.zip")[0]
    assert len(turbines.features) == len(lay["positions"]) and turbines.crs.epsg == 32736
    p.set_baseline_buffer("house", 700)
    assert p.status("layout") == "stale"
    with pytest.raises(ProjectError):
        p.set_baseline_buffer("spaceport", 10)
    p.update("layout", {"baseline_file": ""})
    assert p.state()["baseline"] is None and p.baseline() is None


def test_an_exclusion_field_of_distances_is_the_no_build_width(tmp_path):
    fields = [("Descriptio", "C", 30, 0), ("Exclusion", "N", 6, 0), ("Buffer", "N", 6, 0), ("Source", "C", 20, 0)]
    pts = [feat("point", [(0, 0)], Descriptio="Telecommunication Tower_001", Exclusion=15, Buffer=220, Source="Site Visit"),
           feat("point", [(900, 0)], Descriptio="Watering Trough_001", Exclusion=3, Buffer=85, Source="Site Visit"),
           feat("point", [(-900, 0)], Descriptio="Borehole_001", Exclusion=0, Buffer=85, Source="Site Visit")]
    z = zip_layers(tmp_path, "20260519_ZZ03_Baseline1_Rev00.zip", {"ProjectArea": project_area(), "Point": ("point", pts, fields)})
    b = bl.read(z)
    assert b.ok and any(i["code"] == "W17" for i in b.issues)
    got = {i.id: (i.nobuild, i.nobuild_m) for i in b.items}
    assert got == {"Telecommunication Tower_001": (True, 15.0), "Watering Trough_001": (True, 3.0), "Borehole_001": (False, None)}
    out = bl.export(b, tmp_path, "used", None, 200.0, 160.0, with_areas=True)
    again = bl.read(out["zip"], check_name=False)
    assert {i.id: i.nobuild_m for i in again.items if i.role == "point"}["Telecommunication Tower_001"] == 15.0


def test_shapes_beyond_the_index_are_left_out(tmp_path):
    fields = [("Category", "C", 20, 0), ("ID", "C", 10, 0), ("Source", "C", 20, 0)]
    one = [feat("point", [(0, 0)], Category="Borehole", ID="B1", Source="Field visit")]
    three = one + [feat("point", [(50, 0)], Category="Borehole", ID="B2", Source="Field visit"),
                   feat("point", [(90, 0)], Category="Borehole", ID="B3", Source="Field visit")]
    crs = gis.crs_for(LAT, LON)
    gis.write_shapefile(tmp_path / "a" / "Point", "point", one, fields, crs)
    gis.write_shapefile(tmp_path / "b" / "Point", "point", three, fields, crs)
    shp = (tmp_path / "b" / "Point.shp").read_bytes()
    (tmp_path / "a" / "Point.shp").write_bytes(shp)          # a .shp saved later than its index and table
    lay = gis.read_layers(tmp_path / "a" / "Point.shp")[0]
    assert len(lay.features) == 1 and [q["code"] for q in lay.problems] == ["W22"]
