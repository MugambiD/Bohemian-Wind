"""The panel that opens when a turbine is chosen on the map: its nearest home with the noise and the shadow flicker there, its parcel, the rules its place
breaks, its road and its cable. Every figure is the one that the record it comes from holds, and what nobody has recorded is said to be not known.

Until 0.8.0-dev each of them stood on a page of its own. Everything here is invented."""
import json
import math
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import chosen, demo, landstates, mapdata, register  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.terrain import metres_per_degree  # noqa: E402
from test_the_ground_under_the_turbines import land_of  # noqa: E402
from test_works_report import chain_run  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("chosen") / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False})
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=quiet)
    land_of(p)
    chain_run(p)
    return p.folder


@pytest.fixture
def project(made, tmp_path) -> Project:
    shutil.copytree(made, tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


def away(a, b) -> float:
    mx, my = metres_per_degree((a["lat"] + b["lat"]) / 2.0)
    return math.hypot((a["lon"] - b["lon"]) * mx, (a["lat"] - b["lat"]) * my)


def test_the_nearest_home_with_what_the_screening_found_there(project):
    env, lay = project.result("environment"), project.result("layout")
    noise, flicker = ({r["name"]: r for r in env[k]["receptors"]} for k in ("noise", "flicker"))
    for q in lay["positions"]:
        h = chosen.turbine(project, q["id"])["home"]
        near = min((r for r in env["noise"]["receptors"] if r.get("lat") is not None), key=lambda r: away(q, r))      # noqa: B023
        assert h["distance_m"] == pytest.approx(away(q, near), abs=0.6), q["id"]
        n, f = noise[h["name"]], flicker[h["name"]]
        assert h["screened"] == "up to date" and h["noise"]["level_dba"] == n["level_dba"] and h["noise"]["limit_dba"] == env["noise"]["limit_dba"] and h["noise"]["over"] == n["over_limit"]
        assert h["flicker"]["hours_per_year"] == f["hours_per_year"] and h["flicker"]["over"] == f["over_limit"]


def test_the_parcel_and_every_rule_that_the_place_breaks(project):
    q = project.result("layout")["positions"][1]
    register.put(project, {"name": "Old shaft (invented)", "lat": q["lat"], "lon": q["lon"], "limit": "no_turbine", "form": "distance", "value": 120, "set_by": "authority", "office": "Mining office (invented)"})
    rec = {r["id"]: r for r in landstates.of(project)["turbines"]}
    for q in project.result("layout")["positions"]:
        x = chosen.turbine(project, q["id"])["land"]
        r = rec[str(q["id"])]
        assert (x["state"], x["parcel"], x["agreement"]) == (r["state"], r["parcel"], r["agreement"]), q["id"]
    a, b = (chosen.turbine(project, project.result("layout")["positions"][k]["id"])["land"] for k in (0, 1))
    assert a["state"] == "signed" and not any("Old shaft" in t for t in a["rules"])
    assert b["state"] == "restricted" and any("Old shaft (invented)" in t for t in b["rules"]) and b["parcel"] == "P1"


def test_the_road_and_the_cable_of_the_last_run_and_that_they_are_out_of_date_once_the_layout_moves(project):
    files = mapdata.works_files(project)
    roads = [f["properties"] for f in json.loads(Path(files["roads"][0]).read_text(encoding="utf-8"))["features"]]
    seen = {q["id"]: chosen.turbine(project, q["id"]) for q in project.result("layout")["positions"]}
    for tid, x in seen.items():
        mine = [p for p in roads if str(p.get("to") or "") == tid]
        if mine:
            assert x["road"]["length_m"] == pytest.approx(sum(p["length_m"] for p in mine)) and not x["road"]["out_of_date"], tid
        else:
            assert "why" in x["road"]
        assert x["cable"].get("length_m", 0) > 0 or "why" in x["cable"]
    assert sum("length_m" in x["road"] for x in seen.values()) > 3 and sum("length_m" in x["cable"] for x in seen.values()) == len(seen)
    project.update("layout", {"n_turbines": len(seen) - 1})
    project.run("layout", log=quiet)
    x = chosen.turbine(project, project.result("layout")["positions"][0]["id"])
    assert x["cable"]["out_of_date"] and x["cable"]["because"] and x["home"]["screened"] == "out of date"


def test_what_nobody_has_recorded_is_said_to_be_not_known(tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False, "n_turbines": 3})
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    tid = p.result("layout")["positions"][0]["id"]
    x = chosen.turbine(p, tid)
    assert x["home"]["screened"] == "not run" and x["home"]["distance_m"] > 0 and "noise" not in x["home"]
    assert x["land"].get("parcel") in (None, "") and x["road"] == {"why": "No roads have been laid out yet."} and x["cable"] == {"why": "No cables have been laid out yet."}
    assert chosen.turbine(p, "T99") == {"id": "T99", "unknown": True}
    p.s["layout"].update(receptors_file="", buildings_file="", baseline_file="")
    assert "no homes" in chosen.turbine(p, tid)["home"]["why"]
