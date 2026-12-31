"""Parcels and owners: areas, distances, overlaps, gaps, access and rent against figures worked by hand, and the words of an
agreement read the careful way. Everything is invented. Run: python -m pytest tests/test_land.py -q"""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import gis, land, terrain, toolbox  # noqa: E402
from bohemian_wind.environment import constraints  # noqa: E402

G = terrain.from_function(lambda x, y: np.zeros_like(x), -5.0, 35.0, half_km=5.0, res=100.0)


def box(x0, y0, x1, y1):
    return [tuple(float(v) for v in G.to_latlon(x, y)) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))]


def parcel(pid, owner, status, *boxes, **kw):
    return land.Parcel(pid, owner, status, status, [[box(*b)] for b in boxes], **kw)


def three_in_a_row(**kw):
    """A, B and C stand side by side from west to east, 1,000 m x 1,000 m each."""
    return [parcel("A", "Ann", "signed", (0, 0, 1000, 1000), **kw), parcel("B", "Ben", "signed", (1000, 0, 2000, 1000)), parcel("C", "Cat", "signed", (2000, 0, 3000, 1000))]


@pytest.mark.parametrize("said, status", [
    ("Lease signed", "signed"), ("signed", "signed"), ("Owned by the project", "signed"), ("option", "signed"),
    ("unsigned", "unknown"), ("Not signed", "unknown"), ("not yet signed", "unknown"), ("unsecured", "unknown"), ("no agreement", "unknown"), ("lease expired", "unknown"),
    ("title disputed", "unknown"), ("to be signed in May", "in negotiation"), ("agreed in principle", "in negotiation"), ("draft lease", "in negotiation"), ("negotiating", "in negotiation"),
    ("Refused to sign", "refused"), ("declined", "refused"), ("", "unknown"), (None, "unknown"), ("blue", "unknown"), ("designed", "unknown")])
def test_what_is_not_clearly_an_agreement_is_never_counted_as_one(said, status):
    assert land.status_of(said) == status


def test_the_users_own_words_come_first():
    w = land.read_words("imetiwa saini = signed; hapana = refused\nblue=in negotiation")
    assert land.status_of("Imetiwa saini 2025", w) == "signed" and land.status_of("hapana", w) == "refused" and land.status_of("blue", w) == "in negotiation"
    with pytest.raises(land.LandError, match="four are"):
        land.read_words("yes=approved")
    with pytest.raises(land.LandError, match="word = status"):
        land.read_words("yes")


@pytest.mark.parametrize("said, open_", [("", False), ("unknown", False), ("not signed", False), ("no agreement", False), ("none", False), ("lease signed", False), ("refused", False), ("in talks", False),
                                         ("lease expired", True), ("title disputed", True), ("option lapsed", True), ("imetiwa saini", True), ("blue", True)])
def test_a_record_that_leaves_a_question_open_is_told_from_a_plain_one(said, open_):
    assert bool(land.doubt(land.status_of(said), said)) is open_


def test_a_file_is_read_with_its_fields_and_a_table_replaces_them(tmp_path):
    feats = [{"type": "Feature", "properties": {"Plot_No": n, "Landowner": o, "Rights": s, "rent_per_turbine": r},
              "geometry": {"type": "Polygon", "coordinates": [[[lo, la] for la, lo in box(*b)]]}}
             for n, o, s, r, b in (("1", "Ann", "lease signed", "4,000", (0, 0, 100, 100)), ("2", "Ben", "", None, (100, 0, 200, 100)), ("1", "Ann", "lease signed", "4,000", (300, 0, 400, 100)))]
    f = tmp_path / "p.geojson"
    f.write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    P = land.read(f)
    assert [(p.id, p.owner, p.status, len(p.parts)) for p in P] == [("1", "Ann", "signed", 2), ("2", "Ben", "unknown", 1)] and P[0].rent == {"per_turbine": 4000.0}
    t = tmp_path / "t.csv"
    t.write_text("parcel_id;owner;status;revenue_share_pct;setback_m\n2;;in talks;1.5;250\n;Ann;refused;;\n", encoding="utf-8")
    P = land.read(f, t)
    assert (P[1].status, P[1].rent, P[1].setback_m, P[0].status) == ("in negotiation", {"revenue_pct": 1.5}, 250.0, "refused")
    for text, says in (("parcel_id,status\n9,signed\n", "no parcel '9'"), ("owner,status\nAnne,signed\n", "did you mean 'Ann'"), ("parcel_id,rent_per_mw\n1,lots\n", "must be a number"),
                       ("parcel_id,revenue_share_pct\n1,140\n", "between 0 and 100")):
        t.write_text(text, encoding="utf-8")
        with pytest.raises(land.LandError, match=says):
            land.read(f, t)
    feats[2]["properties"]["Landowner"] = "Cat"                                  # one number, two owners
    f.write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    with pytest.raises(land.LandError, match="used for two owners"):
        land.read(f)


def test_kml_and_shapefile_keep_the_owner_too(tmp_path):
    ring = " ".join(f"{lo},{la},0" for la, lo in box(0, 0, 100, 100))
    k = tmp_path / "p.kml"
    k.write_text(f'<kml xmlns="http://www.opengis.net/kml/2.2"><Document><Placemark><name>K1</name><ExtendedData><Data name="owner"><value>Ann</value></Data>'
                 f'<SchemaData><SimpleData name="status">option signed</SimpleData></SchemaData></ExtendedData><Polygon><outerBoundaryIs><LinearRing><coordinates>{ring}</coordinates>'
                 "</LinearRing></outerBoundaryIs></Polygon></Placemark></Document></kml>", encoding="utf-8")
    p = land.read(k)[0]
    assert (p.id, p.owner, p.status) == ("K1", "Ann", "signed")
    assert constraints.read_features(k)[0].props == {"owner": "Ann", "status": "option signed"}
    parts = gis.write_shapefile(tmp_path / "s", "polygon", [gis.GFeature("polygon", [box(0, 0, 100, 100)], {"parcel_id": "S1", "owner": "Ben", "status": "refused"})],
                                [("parcel_id", "C", 20, 0), ("owner", "C", 40, 0), ("status", "C", 40, 0)], gis.GEOGRAPHIC)
    p = land.read(next(q for q in parts if str(q).endswith(".shp")))[0]
    assert (p.id, p.owner, p.status) == ("S1", "Ben", "refused")


def test_areas_distances_and_holes_by_hand():
    hole = land.Parcel("H", "Hal", "signed", "", [[box(0, 0, 1000, 1000), box(400, 400, 600, 600)]])
    L = land.Land([hole, parcel("A", "Ann", "signed", (2000, 0, 3000, 500))], G.to_xy)
    assert L.area_m2 == pytest.approx([1e6 - 4e4, 5e5], rel=1e-6)
    x, y = [500, 300, 1500, 2500, 5000, 1000 + 300], [500, 500, 500, 250, 0, 1000 + 400]
    d = L.distances(x, y, 800.0)
    assert d[0] == pytest.approx([100, -100, 500, 800, 800, 500], abs=0.01)       # in the hole, in the farm, east of it, far, far, off the corner (3-4-5)
    assert d[1, 3] == pytest.approx(-250, abs=0.01) and d[1, 2] == pytest.approx(500, abs=0.01)
    assert L.hosts(x, y).tolist() == [-1, 0, -1, 1, -1, -1]


def test_an_owner_who_leaves_takes_every_parcel_and_the_setback_applies():
    P = three_in_a_row() + [parcel("A2", "ann", "in negotiation", (0, 1000, 1000, 2000))]      # the same owner, written in small letters
    assert list(land.owners(P)) == ["Ann", "Ben", "Cat"] and land.find(P, "ANN") == [0, 3] and land.find(P, "a2") == [3]
    take = land.taking_part(P, out=["Ann"])
    assert take.tolist() == [False, True, True, False] and land.taking_part(P, "signed").tolist() == [True, True, True, False]
    assert land.taking_part(P, "signed", in_=["A2"]).all()
    with pytest.raises(land.LandError, match="did you mean 'Ben'"):
        land.find(P, "Benn")
    L = land.Land(P, G.to_xy)
    x = np.array([500.0, 1050.0, 1099.0, 1101.0, 1950.0, 2950.0, 3500.0])
    F = L.field(x, np.full(7, 500.0), neighbour_m=100.0)
    assert F.why(take).tolist() == [2, 3, 3, 0, 0, 0, 1]                        # on Ann's land; 50 and 99 m from it; 101 m; ...; outside the file
    assert F.why(np.ones(4, bool)).tolist() == [0, 0, 0, 0, 0, 0, 1]            # with Ann, no distance is kept to her land
    F = L.field(x, np.full(7, 500.0), 100.0, between_m=60.0, outside_m=60.0)
    assert F.why(np.ones(4, bool)).tolist() == [0, 4, 0, 0, 4, 5, 1]            # 50 m from another owner's edge; 50 m from the edge of the file
    P[0].setback_m = 300.0                                                       # her own figure comes before the general one
    assert land.Land(P, G.to_xy).field([1250.0, 1350.0], [500.0, 500.0], 100.0).why(take).tolist() == [3, 0]


def test_two_parcels_of_one_owner_need_no_distance_between_them():
    P = [parcel("A", "Ann", "signed", (0, 0, 1000, 1000)), parcel("B", "Ann", "signed", (1000, 0, 2000, 1000))]
    assert land.Land(P, G.to_xy).field([990.0], [500.0], 100.0, between_m=80.0, outside_m=80.0).why([True, True]).tolist() == [0]


def test_double_claims_and_forgotten_ground_are_found_and_measured():
    P = [parcel("A", "Ann", "signed", (0, 0, 1000, 1000)), parcel("B", "Ben", "signed", (900, 0, 2000, 1000)),                 # 100 m x 1,000 m claimed twice
         parcel("C", "Cat", "signed", (0, 1000, 800, 2000)), parcel("D", "Dan", "signed", (1000, 1000, 2000, 2000)), parcel("E", "Eve", "signed", (0, 2000, 2000, 2500))]
    L = land.Land(P, G.to_xy)
    assert L.overlaps() == [("A", "B", pytest.approx(10.0, rel=0.01))]
    (gx, gy, ha), = L.gaps()                                                     # 200 m x 1,000 m that nobody drew
    assert ha == pytest.approx(20.0, rel=0.05) and gx == pytest.approx(900, abs=15) and gy == pytest.approx(1500, abs=15)
    assert land.Land(three_in_a_row(), G.to_xy).overlaps() == [] and land.Land(three_in_a_row(), G.to_xy).gaps() == []
    F = L.field([950.0], [500.0], 0.0)                                           # on ground both claim, both must take part
    assert F.allowed([True, True, True, True, True]).tolist() == [True] and F.allowed([True, False, True, True, True]).tolist() == [False]


def test_the_project_splits_or_loses_its_access_without_one_owner():
    L = land.Land(three_in_a_row(), G.to_xy)
    x, y = [500.0, 1500.0, 2500.0], [500.0, 500.0, 500.0]
    everyone, no_ben = [True, True, True], [True, False, True]
    assert L.pieces(everyone, x, y, access_xy=(0.0, 500.0)) == {"pieces": 1, "label": [1, 1, 1], "cut_off": 0}
    r = L.pieces(no_ben, [500.0, 2500.0], [500.0, 500.0], access_xy=(0.0, 500.0))
    assert r["pieces"] == 2 and r["cut_off"] == 1                                 # Cat's turbine no longer reaches the road in the west
    assert L.pieces(no_ben, [500.0, 2500.0], [500.0, 500.0], over_outside=True)["pieces"] == 1       # round Ben's farm, over ground outside the file
    apart = [parcel("A", "Ann", "signed", (0, 0, 1000, 1000)), parcel("B", "Ben", "signed", (1040, 0, 2000, 1000)), parcel("C", "Cat", "signed", (2150, 0, 3000, 1000))]
    assert land.Land(apart, G.to_xy).pieces(everyone, x, y)["pieces"] == 2        # a 40 m road reserve is crossed, 150 m of nobody's land is not


def test_the_rent_by_hand():
    P = three_in_a_row(rent={"fixed": 1000.0, "per_turbine": 4000.0, "revenue_pct": 2.0})
    P[1].rent, P[2].rent = {"per_mw": 900.0}, {"fixed": 500.0}
    kw = dict(rated_mw=5.0, energy_mwh=[10_000.0, 12_000.0, 9_000.0], tariff=70.0)
    r = land.rent_of(P, [True] * 3, [0, 0, 1], **kw)
    assert r["by_parcel"] == [1000 + 2 * 4000 + 0.02 * 70 * 22_000, 5 * 900, 500] and r["total"] == pytest.approx(9000 + 30_800 + 4500 + 500)
    assert land.rent_of(P, [True] * 3, [0, 0, 1], fixed_on="parcels with a turbine", **kw)["by_parcel"][2] == 0.0
    assert land.rent_of(P, [True, True, False], [0, 0, 1], **kw)["by_parcel"][2] == 0.0          # out: no rent
    none = land.rent_of(P, [True] * 3, [0, 0, 1], 5.0, [1.0, 1.0, 1.0])
    assert none["share_missing"] and none["by_parcel"][0] == 9000                                 # no tariff: the share is not made up


def test_the_tool_reads_the_invented_file_and_refuses_with_a_reason(tmp_path):
    rec = toolbox.run("parcels", {"out": "Eshe (invented); P02"}, out=tmp_path / "o", example=True, log=lambda m: None)
    d = rec["result"]["data"]
    assert len(d["parcels"]) == 16 and len(d["owners"]) == 14 and d["owners"]["Eshe (invented)"] == ["P04", "P12"]
    assert not {"P02", "P04", "P05", "P12"} & set(d["taking_part"]) and len(d["taking_part"]) == 12                # taken out, taken out, refused
    assert d["overlaps"][0][:2] == ["P05", "P06"] and d["overlaps"][0][2] == pytest.approx(150 * 1625 / 1e4, rel=0.01)       # by hand
    assert d["gaps"][0]["hectares"] == pytest.approx(260 * 1625 / 1e4, rel=0.03)
    assert d["rent_a_year"] == 12 * 300
    edited = (tmp_path / "o" / "terms_to_edit.csv").read_text(encoding="utf-8").replace("refused", "signed")
    (tmp_path / "terms.csv").write_text(edited, encoding="utf-8")
    again = toolbox.run("parcels", {"terms": str(tmp_path / "terms.csv")}, out=tmp_path / "p", example=True, log=lambda m: None)["result"]["data"]
    assert len(again["taking_part"]) == 16                                       # the table written out can be edited and given back
    with pytest.raises(toolbox.ToolError, match="No owner and no parcel is called 'Zed'"):
        toolbox.run("parcels", {"out": "Zed"}, out=tmp_path / "q", example=True, log=lambda m: None)
    text = json.dumps(rec["result"]).lower()
    assert "title search" in text and not any(w in text for w in ("bankable", "approved", "compliant"))
