"""The decision record reads the restrictions register and the parcels before it says that nothing is known.

Found on 30 December 2026: a record said "Graves: none mapped" and "Land rights: unknown" while the register held a burial ground and
46 parcels were loaded."""
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import decide, demo, land, mapdata, register, review, toolbox
from bohemian_wind import evidence as ev
from bohemian_wind.project import Project

quiet = lambda *a: None  # noqa: E731


@pytest.fixture(scope="module")
def ridge(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("ridge") / "Demo Ridge", today=date(2026, 11, 18))
    p.run("data", log=quiet)
    return p


@pytest.fixture()
def mine(ridge, tmp_path, monkeypatch) -> Project:
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    shutil.copytree(ridge.folder, tmp_path / "Demo Ridge")
    p = Project.open(tmp_path / "Demo Ridge")
    p.update("layout", {"exclusions_file": ""})                   # the demo's own zones name a shrine: here nothing is known at first
    return p


def topic(p, key: str) -> dict:
    return next(x for x in decide.lines(p) if x["key"] == key)


def entry(p, **more) -> dict:
    s = p.site()
    return register.put(p, {"kind": "point", "coords": [(s["lat"] + 0.01, s["lon"] + 0.01)], "limit": "no_works", "form": "distance", "value": 300, "set_by": "promise", "office": "Elders (invented)",
                            "maturity": "agreed", **more})


def test_a_burial_ground_of_the_register_is_in_the_record(mine):
    p = mine
    assert topic(p, "heritage")["state"] in (ev.NONE_MAPPED, ev.UNKNOWN)
    entry(p, name="Burial ground (invented)", domain="02", paper="Minutes (invented)", date="2026-11-18")
    x = topic(p, "heritage")
    assert x["state"] == ev.PRESENT and x["count"] == 1 and "Burial ground (invented)" in x["note"] and "300 m" in x["note"] and "restrictions register" in x["source"]
    assert topic(p, "protected")["state"] in (ev.NONE_MAPPED, ev.UNKNOWN)                      # one entry says nothing of another topic
    entry(p, name="Microwave link east (invented)", domain="11", kind="line", form="corridor", limit="no_turbine", coords=[(p.site()["lat"], p.site()["lon"] + 0.02), (p.site()["lat"] + 0.02, p.site()["lon"] + 0.02)])
    x = topic(p, "telecom")
    assert x["state"] == ev.PRESENT and x["confidence"] == ev.LOW and "Not every entry names a paper" in x["note"]
    out = decide.record(p)
    page = (p.folder / out["file"]).read_text(encoding="utf-8")
    assert "Burial ground (invented)" in page and not any(o.startswith("Graves") for o in out["open"])


def test_a_superseded_entry_does_not_count_and_a_person_who_found_none_is_a_conflict(mine):
    p = mine
    r = entry(p, name="Old grave (invented)", domain="02", status="superseded", settled_by="Letter 2", paper="Letter 1", date="2026-01-01")
    assert topic(p, "heritage")["state"] != ev.PRESENT and r["id"]
    entry(p, name="Shrine (invented)", domain="02", paper="Letter 3", date="2026-02-01")
    p.update("evidence", {"heritage": {"state": "absent", "by": "A. Person", "date": "2026-11-01"}})
    assert topic(p, "heritage")["state"] == ev.CONFLICTING


def test_a_confidential_entry_is_not_told_and_not_denied_either(mine):
    p = mine
    entry(p, name="Vobbleth shrine", domain="02", paper="Ipsomark letter", date="2026-02-01", confidential="area")
    L = decide.lines(p)
    assert "Vobbleth" not in json.dumps(L) and "Ipsomark" not in json.dumps(L)
    open_ = [x for x in L if x["key"] in decide.WORDS or x["key"] in ("land_rights", "grid")]
    open_ = [x for x in open_ if x["state"] in (ev.NONE_MAPPED, ev.UNKNOWN)]
    assert len(open_) >= 5 and all("kept confidential are not told here" in x["note"] for x in open_)      # said of each alike: it points at none


def test_the_parcels_answer_for_the_land_rights(mine, tmp_path):
    p = mine
    assert topic(p, "land_rights")["note"] == "Nobody has recorded a check."
    s = p.site()
    f = land.invented(tmp_path / "parcels.geojson", lambda x, y: (s["lat"] + y / 111_200.0, s["lon"] + x / 111_200.0))
    toolbox.run("parcels", {"parcels": str(f)}, out=p.folder / "tools" / "parcels_20261118-100000", log=quiet)
    got, name = land.in_project(p)
    x = topic(p, "land_rights")
    assert name == "parcels.geojson" and f"{len(got)} parcels: " in x["note"] and "not a title search" in x["note"] and x["source"] == "the parcel file parcels.geojson"
    assert x["state"] == ev.PARTLY and "not settled for all" in x["note"]                      # some of them are not signed; "unknown" stood above the counted parcels before
    said = land.said(got)
    o = review.overview(p)
    points = [q for s in review.stages(p) for q in s["open"] if q.startswith("Land rights")]
    assert points == [f"{x['topic']}: known in part. {said}."] and o["land"]["state"] == "known in part"
    ask = next(q for q in [o["next"], *o["also"]] if q and q["rule"] == "partly")
    assert "Land rights" in ask["what"] and not any("Land rights" in q["what"] for q in [o["next"], *o["also"]] if q and q["rule"] == "unknown")
    rec = decide.record(p, "Shall the campaign go on?")
    page = (p.folder / rec["file"]).read_text(encoding="utf-8")
    row = page[page.index("<td>Land rights and who holds them</td>"):].split("</tr>")[0]
    assert "known in part" in row and said in row and "unknown</td>" not in row and rec["counts"][ev.PARTLY] == 1
    # the file is not on this computer any more: the copy in the project speaks for it, on the page of the land and on the map too
    Path(f).unlink()
    assert land.in_project(p)[1] == "parcels.geojson" and [q.status for q in land.in_project(p)[0]] == [q.status for q in got]
    assert topic(p, "land_rights")["note"] == x["note"] and review.overview(p)["land"]["note"] == x["note"]
    assert any(q["key"] == "parcels" for q in mapdata.project_map(p)["layers"])


def test_every_parcel_signed_settles_it_as_far_as_the_file_goes(mine, tmp_path):
    p, s = mine, mine.site()
    d = 0.01
    ring = lambda i: [[s["lon"] + d * i, s["lat"]], [s["lon"] + d * (i + 1), s["lat"]], [s["lon"] + d * (i + 1), s["lat"] + d], [s["lon"] + d * i, s["lat"] + d], [s["lon"] + d * i, s["lat"]]]      # noqa: E731
    f = tmp_path / "signed.geojson"
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"parcel_id": f"P{i}", "owner": f"Owner {i}", "status": "signed"},
                                                                       "geometry": {"type": "Polygon", "coordinates": [ring(i)]}} for i in range(3)]}), encoding="utf-8")
    toolbox.run("parcels", {"parcels": str(f)}, out=p.folder / "tools" / "parcels_20261118-110000", log=quiet)
    x = topic(p, "land_rights")
    assert x["state"] == ev.PRESENT and x["confidence"] == ev.LOW and "3 parcels: 3 signed" in x["note"]
