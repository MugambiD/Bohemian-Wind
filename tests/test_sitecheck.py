"""Evidence states, the site check from a boundary, and a project's decision record.
Run: python -m pytest tests/test_sitecheck.py -q"""
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import decide, demo, sitecheck, terrain, toolbox  # noqa: E402
from bohemian_wind import evidence as ev  # noqa: E402
from bohemian_wind.toolbox import sitecheck as tool  # noqa: E402

LAT, LON, D = -5.0, 35.0, 1 / 111.0
SQUARE = [[(LAT - 2 * D, LON - 2 * D), (LAT - 2 * D, LON + 2 * D), (LAT + 2 * D, LON + 2 * D), (LAT + 2 * D, LON - 2 * D)]]


def grid(res=40.0):
    return terrain.from_function(lambda x, y: np.zeros_like(x, dtype=float), LAT, LON, half_km=4.2, res=res, source="flat")


def state(res, key):
    return next(x for x in res["evidence"] if x["key"] == key)


def quiet(*a):
    pass


def test_states_keep_none_mapped_apart_from_confirmed_absent():
    none = ev.mapped("Homes", 0, "a map")
    assert none["state"] == ev.NONE_MAPPED and none["confidence"] == ev.LOW
    absent = ev.with_person(none, {"state": "absent", "by": "A. Surveyor", "date": "2026-12-01", "note": "walked the site"})
    assert absent["state"] == ev.ABSENT and absent["confidence"] == ev.HIGH and "A. Surveyor" in absent["source"]
    assert ev.with_person(none, {"state": "absent"})["confidence"] == ev.MODERATE            # who and when not recorded
    clash = ev.with_person(ev.mapped("Homes", 12, "a map"), {"state": "absent", "by": "A", "date": "2026"})
    assert clash["state"] == ev.CONFLICTING and "12" in clash["note"]
    assert ev.with_person(none, {"state": "present", "by": "A", "date": "2026"})["state"] == ev.PRESENT
    assert ev.mapped("Homes", None, "", asked=False)["state"] == ev.UNKNOWN
    with pytest.raises(ev.EvidenceError):
        ev.with_person(none, {"state": "maybe"})
    with pytest.raises(ev.EvidenceError):
        ev.line("Homes", "probably fine")
    assert [x["state"] for x in ev.weakest([none, clash, ev.mapped("Roads", None, "", asked=False)])] == [ev.CONFLICTING, ev.UNKNOWN, ev.NONE_MAPPED]


def test_well_mapped_site_land_counted_once_and_capacity_states_its_assumptions():
    g = grid()
    layers = sitecheck.parse(tool.example_answer(LAT, LON))
    assert {k: len(v) for k, v in layers.items()} == {"homes": 20, "roads": 1, "power_lines": 1, "substations": 1, "protected": 1}
    layers, second = sitecheck.with_second(layers, [(f.coords[0][0], f.coords[0][1]) for f in layers["homes"]], g, "a second list")
    assert second == {"name": "a second list", "n": 20, "n_map": 20, "added": 0} and len(layers["homes"]) == 20
    r = sitecheck.check(SQUARE, g, layers, asked=True, terrain_known=False, second=second)
    assert r["site_km2"] == pytest.approx(16.0, rel=0.02)
    alone, added = sum(s["alone_km2"] for s in r["steps"]), sum(s["added_km2"] for s in r["steps"])
    assert alone > added + 0.5                                        # the road, the line and the reserve cross
    assert added == pytest.approx(r["excluded_km2"], abs=0.01)        # land under two rules is counted once
    assert r["left_km2"] == pytest.approx(r["site_km2"] - r["excluded_km2"], abs=0.002)
    assert float(r["_ruled"].sum()) * g.res ** 2 / 1e6 == pytest.approx(r["excluded_km2"], abs=0.002)
    # the road alone: 4 km of it inside, 250 m each side
    road = next(s for s in r["steps"] if s["key"] == "roads")
    assert road["alone_km2"] == pytest.approx(4.0 * 0.5, rel=0.06)
    cap = r["capacity"]
    assert cap["mw"] == pytest.approx(r["left_km2"] * 5.0, abs=0.51) and any("assumption" in a for a in cap["assumptions"])
    assert any("not yet known" in a and "slope" in a and "wind" in a for a in cap["assumptions"])
    assert state(r, "homes")["state"] == ev.PRESENT and state(r, "homes")["confidence"] == ev.MODERATE and "sparse" not in r
    assert state(r, "slope")["state"] == ev.UNKNOWN and state(r, "wind")["state"] == ev.UNKNOWN
    assert r["nearest_substation_km"] == pytest.approx(np.hypot(3.6, 1.5), abs=0.15) and r["homes_inside"] == 20
    twice = sitecheck.check(SQUARE, g, layers, asked=True, settings={"density_mw_km2": 10.0}, terrain_known=False, second=second)
    assert twice["capacity"]["mw"] == pytest.approx(2 * cap["mw"], abs=1.0)


def test_sparse_map_not_asked_and_conflicting_cases():
    g = grid(60.0)
    empty = sitecheck.parse({"elements": []})
    r = sitecheck.check(SQUARE, g, empty, asked=True, terrain_known=True)
    # an empty map is never read as an empty site, and no count is turned into a verdict on the map
    assert state(r, "homes")["state"] == ev.NONE_MAPPED and "not evidence that none is there" in state(r, "homes")["note"]
    assert r["map_quality"]["assessed"] is False and r["map_quality"]["verdict"] == "not assessed" and r["map_quality"]["indicators"]["things_mapped"] == 0
    assert r["excluded_km2"] == 0 and state(r, "slope")["state"] == ev.PRESENT
    r = sitecheck.check(SQUARE, g, None, asked=False)
    assert all(state(r, k)["state"] == ev.UNKNOWN for k, _ in sitecheck.LAYERS) and r["counts"]["homes"] == 0
    layers = sitecheck.parse(tool.example_answer(LAT, LON))
    r = sitecheck.check(SQUARE, g, layers, asked=True, confirmed={"protected": {"state": "absent", "by": "A", "date": "2026-12-01"},
                                                                  "power_lines": {"state": "present"}})
    assert state(r, "protected")["state"] == ev.CONFLICTING and r["evidence_counts"][ev.CONFLICTING] == 1
    assert state(r, "power_lines")["state"] == ev.PRESENT
    r = sitecheck.check(SQUARE, g, empty, asked=True, confirmed={"protected": {"state": "absent", "by": "A", "date": "2026-12-01"}})
    assert state(r, "protected")["state"] == ev.ABSENT and state(r, "homes")["state"] == ev.NONE_MAPPED
    with pytest.raises(sitecheck.SiteCheckError, match="topics are"):
        sitecheck.check(SQUARE, g, empty, asked=True, confirmed={"dragons": {"state": "absent"}})


def test_the_tool_writes_the_record_the_gis_file_and_a_boundary_a_project_takes(tmp_path):
    rec = toolbox.run("site_check", {}, out=tmp_path / "run", example=True)
    r, out = rec["result"], tmp_path / "run"
    assert "assumption" in r["headline"] and (out / "site_check_map.png").stat().st_size > 5000
    html = (out / "decision_record.html").read_text(encoding="utf-8")
    assert "none mapped" in html.lower() and "no overall score" in html.lower() and "accredited" in html
    gj = json.loads((out / "site_check.geojson").read_text(encoding="utf-8"))
    assert {f["properties"]["layer"] for f in gj["features"]} == {"boundary", "homes", "roads", "power_lines", "substations", "protected"}
    assert rec["input_files"] and rec["notice"]
    from bohemian_wind.environment import constraints
    b = constraints.read_features(out / "boundary.geojson")           # the boundary goes on into a project as it is
    assert len(b) == 1 and b[0].kind == "polygon" and len(b[0].coords[0]) >= 4
    with pytest.raises(toolbox.ToolError, match="topic: absent"):
        toolbox.run("site_check", {**rec["inputs"], "confirmed": "protected"}, out=tmp_path / "bad")
    r2 = toolbox.run("site_check", {**rec["inputs"], "confirmed": "protected: absent", "confirmed_by": "A", "confirmed_date": "2026-12-01"},
                     out=tmp_path / "clash")["result"]
    assert any("disagree" in c for c in r2["cautions"])


def test_the_demo_shows_none_mapped_apart_from_confirmed_absent(tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    p.run("data", log=lambda m: None)
    lines = {x["key"]: x for x in decide.lines(p)}
    assert lines["aviation"]["state"] == ev.ABSENT and "Demo user" in lines["aviation"]["source"]
    assert lines["telecom"]["state"] == ev.NONE_MAPPED and lines["grid"]["state"] == ev.UNKNOWN
    assert lines["protected"]["state"] == ev.PRESENT and lines["protected"]["count"] == 2 and lines["heritage"]["count"] == 1
    assert lines["homes"]["state"] == ev.PRESENT and lines["homes"]["count"] == 40 and lines["wind"]["state"] == ev.PRESENT
    rec = decide.record(p)
    html = (p.folder / rec["file"]).read_text(encoding="utf-8")
    assert "confirmed absent" in html and "none mapped" in html and "Mean wind speed" in html
    p.update("evidence", {"homes": {"state": "absent", "by": "B", "date": "2026-12-02"}, "aviation": ""})
    lines = {x["key"]: x for x in decide.lines(p)}
    assert lines["homes"]["state"] == ev.CONFLICTING and lines["aviation"]["state"] == ev.NONE_MAPPED
    from bohemian_wind.project import ProjectError
    with pytest.raises(ProjectError, match="no evidence topic"):
        p.update("evidence", {"dragons": "absent"})
    out = toolbox.run("decision_record", {"project": str(p.folder), "confirmed": "grid: present", "confirmed_by": "C"}, out=tmp_path / "rec")
    assert out["result"]["data"]["counts"][ev.CONFLICTING] == 1 and (tmp_path / "rec" / "decision_record.html").is_file()


def test_a_reported_figure_traces_to_its_input_and_run(tmp_path):
    pytest.importorskip("py_wake")
    from bohemian_wind import provenance, review
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    assert [s["state"] for s in review.stages(p)][1:3] == ["not started", "not started"]
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    rep = review.report(p)
    net = next(f for f in rep["figures"] if f["label"] == "Net energy, P50")
    lay, prov = p.result("layout"), provenance.record(p)["steps"]["layout"]
    assert net["value"] == lay["p50_gwh"] and net["step"] == "layout" and net["ran_at"] == lay["at"] and not net["stale"]
    assert net["inputs_mark"] == review._mark(prov["inputs_mark"]) and len(net["inputs_mark"]) == 12
    assert any("boundary.geojson" in f and prov["input_files"]["boundary_file"]["mark"] in f for f in net["input_files"])
    html = (p.folder / rep["file"]).read_text(encoding="utf-8")
    assert net["inputs_mark"] in html and f"{lay['p50_gwh']:.1f} GWh a year" in html and "accredited" in html and "no overall score" in html.lower()
    states = {s["key"]: s["state"] for s in rep["stages"]}
    assert states["measure"] in ("up to date", "up to date, points open") and states["design"] == "up to date, points open"       # step 5 not run
    # change an input: the figure is shown as out of date, with the reason, and its mark no longer matches the settings
    p.update("layout", {"n_turbines": 8})
    rep2 = review.report(p)
    net2 = next(f for f in rep2["figures"] if f["label"] == "Net energy, P50")
    assert net2["stale"] and "<s>" in (p.folder / rep2["file"]).read_text(encoding="utf-8")
    out = toolbox.run("project_report", {"project": str(p.folder)}, out=tmp_path / "rep")
    assert (tmp_path / "rep" / "consolidated_report.html").is_file() and any(r[5] for r in out["result"]["tables"][0]["rows"])


# ---- screening assumptions: each said for what it is; nothing shipped is a rule of any country

from bohemian_wind import assumptions as assume  # noqa: E402


def hill(res=40.0):
    """Flat in the west, a 20 % ramp in the east half."""
    return terrain.from_function(lambda x, y: np.where(x > 0, 0.20 * x, 0.0), LAT, LON, half_km=4.2, res=res, source="ramp")


def test_steep_ground_is_marked_and_ruled_out_only_when_asked():
    g = hill()
    empty = sitecheck.parse({"elements": []})
    r = sitecheck.check(SQUARE, g, empty, asked=True, terrain_known=True)
    ch = r["challenging"]
    assert ch["limit_pct"] == 15.0 and ch["limit_deg"] == pytest.approx(8.5, abs=0.05) and not ch["excluded"]
    assert ch["site_km2"] == pytest.approx(8.0, rel=0.05)                 # the east half of 16 km2, by hand
    assert r["excluded_km2"] == 0 and r["left_km2"] == pytest.approx(16.0, rel=0.02)      # marked, still counted
    assert ch["of_land_left_km2"] == pytest.approx(ch["site_km2"], abs=0.01)
    assert "marked as challenging ground, not ruled out" in state(r, "slope")["note"] and "8.5°" in state(r, "slope")["note"]
    out = sitecheck.check(SQUARE, g, empty, asked=True, terrain_known=True, settings={"slope_exclude": True})
    assert out["excluded_km2"] == pytest.approx(8.0, rel=0.05) and out["steps"][0]["key"] == "slope"
    assert assume.slope_degrees(100) == pytest.approx(45.0) and assume.slope_degrees(15) == pytest.approx(8.53, abs=0.01)


def test_homes_other_buildings_roads_and_lines_each_have_their_own_distance():
    g = grid()
    d = D
    el = [{"type": "node", "id": 1, "tags": {"building": "house"}, "lat": LAT - d, "lon": LON - d},
          {"type": "node", "id": 2, "tags": {"building": "barn"}, "lat": LAT + d, "lon": LON + d},
          {"type": "node", "id": 3, "tags": {"building": "yes", "amenity": "school"}, "lat": LAT + d, "lon": LON - d},
          {"type": "way", "id": 4, "tags": {"highway": "tertiary"}, "geometry": [{"lat": LAT, "lon": LON - 1.9 * d}, {"lat": LAT, "lon": LON + 1.9 * d}]},
          {"type": "way", "id": 5, "tags": {"power": "line"}, "geometry": [{"lat": LAT - 1.5 * d, "lon": LON - 1.9 * d}, {"lat": LAT - 1.5 * d, "lon": LON + 1.9 * d}]}]
    layers = sitecheck.parse({"elements": el})
    assert [f.props["use"] for f in layers["homes"]] == ["home", "other", "home"]
    step = lambda r, k: next(s for s in r["steps"] if s["key"] == k)  # noqa: E731
    r = sitecheck.check(SQUARE, g, layers, asked=True, terrain_known=False)
    assert r["counts"]["homes_sensitive"] == 2 and r["counts"]["other_buildings"] == 1
    circle = np.pi * 0.5 ** 2
    assert step(r, "homes")["alone_km2"] == pytest.approx(2 * circle, rel=0.04)
    assert step(r, "other_buildings")["alone_km2"] == pytest.approx(circle, rel=0.04)        # same as homes until a value is set
    r2 = sitecheck.check(SQUARE, g, layers, asked=True, terrain_known=False,
                         settings={"other_building_setback_m": 200.0, "road_setback_m": 100.0, "line_setback_m": 400.0})
    assert step(r2, "other_buildings")["alone_km2"] == pytest.approx(np.pi * 0.2 ** 2, rel=0.08)
    assert step(r2, "homes")["alone_km2"] == step(r, "homes")["alone_km2"]
    assert step(r2, "roads")["alone_km2"] == pytest.approx(3.8 * 0.2, rel=0.08) and step(r2, "power_lines")["alone_km2"] == pytest.approx(3.8 * 0.8, rel=0.08)
    # the road distance applies to the classes named: a tertiary road is left out when only primary roads are asked for
    r3 = sitecheck.check(SQUARE, g, layers, asked=True, terrain_known=False, settings={"road_classes": "primary"})
    assert step(r3, "roads")["alone_km2"] == 0 and r3["counts"]["roads_not_applied"] == 1 and "not applied" in state(r3, "roads")["note"]


def test_capacity_from_turbine_spacing_against_a_hand_count():
    g = grid(20.0)
    empty = sitecheck.parse({"elements": []})
    both = {"name": "a second list", "n": 0, "n_map": 0, "added": 0}
    base = sitecheck.check(SQUARE, g, empty, asked=True, terrain_known=False, second=both)
    assert base["capacity"]["basis"] == "capacity density" and base["capacity"]["by_spacing"] is None
    # 4 km square, 100 m rotor, 10 by 5 diameters with the wind from the north: rows 1 km apart, 500 m along a row
    r = sitecheck.check(SQUARE, g, empty, asked=True, terrain_known=False, second=both,
                        settings={"rotor_diameter_m": 100.0, "turbine_mw": 3.0, "prevailing_deg": 0.0, "spacing_downwind_d": 10.0, "spacing_crosswind_d": 5.0})
    sp = r["capacity"]["by_spacing"]
    assert sp["along_m"] == 1000 and sp["across_m"] == 500
    assert 4 * 8 <= sp["turbines"] <= 5 * 9                     # by hand: 4 or 5 rows of 8 or 9, depending on where the pattern starts
    assert r["capacity"]["basis"] == "turbine spacing" and r["capacity"]["mw"] == pytest.approx(sp["turbines"] * 3.0)
    assert r["capacity"]["by_density_mw"] == base["capacity"]["mw"] and "an assumption until a layout is run" in r["capacity"]["assumptions"][0]
    # turned a quarter: the same count, since the land is a square
    q = sitecheck.check(SQUARE, g, empty, asked=True, terrain_known=False,
                        settings={"rotor_diameter_m": 100.0, "turbine_mw": 3.0, "prevailing_deg": 90.0, "spacing_downwind_d": 10.0, "spacing_crosswind_d": 5.0})
    assert abs(q["capacity"]["by_spacing"]["turbines"] - sp["turbines"]) <= 2
    # no direction given: the downwind spacing both ways, so fewer turbines
    n = sitecheck.check(SQUARE, g, empty, asked=True, terrain_known=False,
                        settings={"rotor_diameter_m": 100.0, "turbine_mw": 3.0, "spacing_downwind_d": 10.0, "spacing_crosswind_d": 5.0})
    assert n["capacity"]["by_spacing"]["across_m"] == 1000 and 16 <= n["capacity"]["by_spacing"]["turbines"] <= 25


def test_every_default_is_said_for_what_it_is_and_profiles_need_a_source_for_a_rule(tmp_path):
    f = tmp_path / "profiles.json"
    settings, rows, prof = assume.resolve({}, None, path=f)
    assert prof["key"] == "general" and settings["home_setback_m"] == 500.0 and settings["other_building_setback_m"] is None
    assert all(r["kind"] == assume.ENGINEERING and r["provisional"] for r in rows)             # nothing shipped is a rule or a measurement
    assert not any(v[1] is not None and k == "sparse" for k, v in assume.SHIPPED.items()) and "sparse_per_km2" not in assume.SHIPPED
    settings, rows, _ = assume.resolve({"home_setback_m": 800.0, "road_setback_m": 250.0}, None, path=f)
    by = {r["key"]: r for r in rows}
    assert by["home_setback_m"]["kind"] == assume.USER and by["home_setback_m"]["shipped"] == 500.0 and settings["home_setback_m"] == 800.0
    assert by["road_setback_m"]["kind"] == assume.ENGINEERING                                  # typed, but the same as the starting value
    with pytest.raises(assume.AssumptionError):                                                # a rule must say where it is written
        assume.save_profile("Invented country, permit stage", {"home_setback_m": 700}, kinds={"home_setback_m": assume.REGULATORY}, path=f)
    with pytest.raises(assume.AssumptionError):
        assume.save_profile("general", {"home_setback_m": 700}, path=f)
    assume.save_profile("Invented country, permit stage", {"home_setback_m": 700, "line_setback_m": 300}, country="Invented",
                        kinds={"home_setback_m": assume.REGULATORY}, sources={"home_setback_m": "Invented regulation 12, clause 4"}, path=f)
    settings, rows, prof = assume.resolve({"line_setback_m": 350.0}, "invented-country-permit-stage", path=f)
    by = {r["key"]: r for r in rows}
    assert prof["country"] == "Invented" and settings["home_setback_m"] == 700.0
    assert by["home_setback_m"]["kind"] == assume.REGULATORY and "clause 4" in by["home_setback_m"]["source"]
    assert by["line_setback_m"]["kind"] == assume.USER and by["line_setback_m"]["value"] == 350.0 and by["road_setback_m"]["kind"] == assume.ENGINEERING
    with pytest.raises(assume.AssumptionError):
        assume.resolve({}, "no such profile", path=f)


def test_site_check_tool_records_its_assumptions_and_the_map_dates(tmp_path):
    args = tool._example(tmp_path / "in")
    obj = json.loads(Path(args["map_file"]).read_text())
    for i, e in enumerate(obj["elements"]):
        e["timestamp"] = f"{2015 + i % 8}-03-01T00:00:00Z"
    Path(args["map_file"]).write_text(json.dumps(obj))
    rec = toolbox.run("site_check", {**args, "home_setback_m": 600, "draw": False}, out=tmp_path / "out")
    res, d = rec["result"], rec["result"]["data"]
    by = {r["key"]: r for r in d["assumptions"]}
    assert by["home_setback_m"]["kind"] == assume.USER and by["road_setback_m"]["kind"] == assume.ENGINEERING and by["density_mw_km2"]["provisional"]
    assert "spacing_downwind_d" not in by and d["profile"]["key"] == "general"
    assert d["map_quality"]["indicators"]["newest_edit"] == "2022-03-01" and d["map_quality"]["indicators"]["median_edit_year"] in (2018, 2019)
    assert any("has not been assessed" in c and "2022-03-01" in c for c in res["cautions"])
    table = next(t for t in res["tables"] if t["title"] == "Assumptions used")
    assert any(row[0].startswith("Distance kept from homes") and row[1] == "600 m" and row[2] == assume.USER and row[4] == "500 m" for row in table["rows"])
    assert any("15 % (8.5°)" in row[1] and "provisional" in row[2] for row in table["rows"])
    html = (tmp_path / "out" / "decision_record.html").read_text(encoding="utf-8")
    assert "Assumptions used" in html and "engineering assumption (provisional)" in html and "not assessed" in html
    saved = json.loads((tmp_path / "out" / "run.json").read_text(encoding="utf-8"))        # the record keeps what was assumed
    assert any(r["key"] == "home_setback_m" and r["value"] == 600 for r in saved["result"]["data"]["assumptions"])
    with pytest.raises(toolbox.ToolError):                                                  # a rotor without a rated power is refused
        toolbox.run("site_check", {**args, "rotor_diameter_m": 150, "draw": False}, out=tmp_path / "out2")
    listed = toolbox.run("screening_profiles", {}, out=tmp_path / "prof")["result"]
    assert "regulatory" in listed["tables"][0]["note"] and listed["data"]["profiles"][0]["key"] == "general"


# ---------- the second source of buildings ----------

def _village(n=400) -> list:
    """Homes inside the square that the map does not know."""
    d = 1 / 111.0
    return [(LAT - 1.5 * d + 0.15 * d * (i % 20), LON - 1.5 * d + 0.15 * d * (i // 20)) for i in range(n)]


def _answers(monkeypatch, osm: dict, footprints):
    """The two public sources, answered here: footprints, or the error that Microsoft's side ends with."""
    from bohemian_wind.environment import buildings
    asked = []
    monkeypatch.setattr(sitecheck, "fetch", lambda *a, **k: asked.append("osm") or osm)

    def second(*a, **k):
        asked.append("microsoft")
        if isinstance(footprints, Exception):
            raise footprints
        return [(la, lo, 40.0) for la, lo in footprints], {"release": "2026-11-12", "tiles": 1 if footprints is not None else 0, "megabytes": 1.0, "list": ""}
    monkeypatch.setattr(buildings, "fetch_microsoft", second)
    return asked


def test_a_village_the_map_does_not_know_is_found_by_the_second_source(tmp_path, monkeypatch):
    """Found on 30 December 2026: 100 % free land and 250 MW were given where more than 400 buildings stand."""
    boundary = tool._example(tmp_path / "in")["boundary"]
    asked = _answers(monkeypatch, {"elements": []}, _village())
    r = toolbox.run("site_check", {"boundary": boundary, "terrain": "flat"}, out=tmp_path / "run", log=quiet)["result"]
    d = r["data"]
    assert asked == ["osm", "microsoft"] and d["homes_inside"] == 400 and d["left_share_pct"] < 40 and d["capacity"]["mw"] < 40 and not d["capacity"]["held_back"]
    homes = next(x for x in d["evidence"] if x["key"] == "homes")
    assert homes["state"] == ev.PRESENT and "OpenStreetMap shows 0" in homes["note"] and "400" in homes["note"] and "Microsoft" in homes["source"]
    assert "Microsoft Global ML Building Footprints" in d["credit"] and d["second_source"]["added"] == 400
    kept = json.loads((tmp_path / "run" / "site_check.geojson").read_text(encoding="utf-8"))
    assert sum(1 for f in kept["features"] if f["properties"].get("source") == "Microsoft's building footprints") == 400


def test_no_capacity_is_given_while_only_one_source_was_asked(tmp_path, monkeypatch):
    from bohemian_wind.environment.buildings import BuildingsError
    ex = tool._example(tmp_path / "in")
    boundary, given = ex["boundary"], {"terrain": "flat"}
    _answers(monkeypatch, {"elements": []}, BuildingsError("The list of files could not be read."))
    cases = {"unreachable": {"map": "download"}, "alone": {"map": "download", "buildings": "one"}, "saved": {"map": "file", "map_file": ex["map_file"]}, "none": {"map": "none"}}
    for name, more in cases.items():
        r = toolbox.run("site_check", {"boundary": boundary, **given, **more}, out=tmp_path / name, log=quiet)["result"]
        assert r["data"]["capacity"]["mw"] is None and "No capacity is given yet" in r["headline"] and "MW" not in r["headline"], name
        assert "No capacity is given yet" in r["cautions"][0] and next(t for t in r["tiles"] if t["k"] == "Room for about")["v"] == "not given yet"
        assert "Room for about" in (tmp_path / name / "decision_record.html").read_text(encoding="utf-8")
    assert "could not be reached" in toolbox.run("site_check", {"boundary": boundary, **given}, out=tmp_path / "again", log=quiet)["result"]["cautions"][0]
    # a person who has looked settles it
    r = toolbox.run("site_check", {"boundary": boundary, **given, "map": "download", "buildings": "one", "confirmed": "homes: absent", "confirmed_by": "A. Person", "confirmed_date": "2026-12-01"},
                    out=tmp_path / "person", log=quiet)["result"]
    assert r["data"]["capacity"]["mw"] and "room for about" in r["headline"]
    # and so does a list of one's own, also with no map
    r = toolbox.run("site_check", {"boundary": boundary, **given, "map": "none", "buildings_file": ex["buildings_file"]}, out=tmp_path / "own", log=quiet)["result"]
    assert r["data"]["capacity"]["mw"] and r["data"]["homes_inside"] == 29 and "so roads, power lines and protected areas are unknown" in " ".join(r["cautions"])


def test_an_area_that_the_footprints_do_not_cover_is_no_second_answer(tmp_path, monkeypatch):
    from bohemian_wind.environment import buildings
    _answers(monkeypatch, {"elements": []}, [])
    monkeypatch.setattr(buildings, "fetch_microsoft", lambda *a, **k: ([], {"release": "", "tiles": 0, "megabytes": 0.0, "list": ""}))
    r = toolbox.run("site_check", {"boundary": tool._example(tmp_path / "in")["boundary"], "terrain": "flat"}, out=tmp_path / "run", log=quiet)["result"]
    assert r["data"]["capacity"]["mw"] is None and "may not be covered" in r["cautions"][0]
