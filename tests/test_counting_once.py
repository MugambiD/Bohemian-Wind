"""Counting once: the three figures of every restriction, category and domain, and all stops on one clock. Marks worked out by hand; invented sites."""
import csv
import json
import math
import shutil
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import baselines, demo, register, sitecheck, toolbox  # noqa: E402
from bohemian_wind.environment import baseline as bl  # noqa: E402
from bohemian_wind.environment import baseline_study as bs  # noqa: E402
from bohemian_wind.environment import desk_baseline as dk  # noqa: E402
from bohemian_wind.environment import invented_site as site  # noqa: E402
from bohemian_wind.environment import one_clock as oc  # noqa: E402
from bohemian_wind.environment import restrictions as R  # noqa: E402
from bohemian_wind.environment import wildlife as wl  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

quiet = lambda m: None  # noqa: E731
WILDLIFE, FLICKER, NOISE = (0.761851, 512.9177), (510, 463.95), (2, -2.293984, 2)


@pytest.fixture(autouse=True)
def nothing_is_asked(monkeypatch):
    def no(*a, **k):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(sitecheck, "ask", no)


# ---------- land ----------

def bare(half_m: float = 3000.0) -> bl.Baseline:
    """A square of open ocean, 2 half_m wide, with nothing in it."""
    b = bl.Baseline(path=Path("20261201_INV_Baseline1A_Rev00.kmz"), project_area=[[site.ring(-half_m, -half_m, half_m, half_m)]])
    return b


def circle(ident, x, y, m, **more) -> dict:
    lat, lon = site.at(x, y)
    r = R.read({"name": f"Place {ident}", "lat": lat, "lon": lon, "limit": "no_turbine", "form": "distance", "value": m, "set_by": "specialist", "office": "Bird office (invented)", **more})
    r["id"] = ident
    return r


def lens(r: float, d: float) -> float:
    """The ground two circles of the same radius share, their middles d apart: 2 r^2 acos(d / 2r) - d/2 sqrt(4 r^2 - d^2)."""
    return 2 * r * r * math.acos(d / (2 * r)) - d / 2 * math.sqrt(4 * r * r - d * d)


def test_two_circles_that_overlap_worked_out_by_hand():
    r, d = 1000.0, 1000.0
    a, _ = bs.assess(bare(), 195.0, 150.0, held=[circle("R1", -d / 2, 0, r, domain="04"), circle("R2", d / 2, 0, r, domain="05")], res=10.0)
    one, both = math.pi * r * r / 1e6, lens(r, d) / 1e6                                    # 3.1416 and 1.2284 km2
    rows = {q["id"]: q for q in a["restrictions"]}
    for k in ("R1", "R2"):
        assert rows[k]["takes_km2"] == pytest.approx(one, rel=0.01) and rows[k]["alone_km2"] == pytest.approx(one - both, rel=0.01)
    everything = a["area_km2"] - a["edge_km2"] - a["left_km2"]
    assert everything == pytest.approx(2 * one - both, rel=0.01)
    assert rows["R1"]["alone_km2"] + rows["R2"]["alone_km2"] < everything < rows["R1"]["takes_km2"] + rows["R2"]["takes_km2"]
    dom = {q["key"]: q for q in a["domains"]}
    assert dom["04"]["takes_km2"] == rows["R1"]["takes_km2"] and dom["05"]["alone_km2"] == rows["R2"]["alone_km2"] and dom["02"]["takes_km2"] == 0
    assert bs.BY in a["why_three"] and bs.ONLY in a["why_three"] and bs.ALL in a["why_three"]


def test_two_in_one_domain_count_once_in_it():
    r, d = 1000.0, 1000.0
    a, L = bs.assess(bare(), 195.0, 150.0, held=[circle("R1", -d / 2, 0, r, domain="04"), circle("R2", d / 2, 0, r, domain="04")], res=10.0)
    birds = next(q for q in a["domains"] if q["key"] == "04")
    whole = (2 * math.pi * r * r - lens(r, d)) / 1e6
    assert birds["takes_km2"] == pytest.approx(whole, rel=0.01) and birds["alone_km2"] == birds["takes_km2"]      # the shared ground comes back with both
    out = bs.take_out(a, L, bare(), "domain:04", 5.0)
    assert out["freed_km2"] == birds["alone_km2"] and out["by_itself_km2"] == pytest.approx(whole, rel=0.01)
    one = bs.take_out(a, L, bare(), "restriction:R1", 5.0)
    assert one["freed_km2"] < one["by_itself_km2"] == pytest.approx(math.pi, rel=0.01) and one["by_itself_mw"] == pytest.approx(5 * math.pi, rel=0.01)


def test_the_figures_of_the_domains_hold_every_category_once():
    a, L = bs.assess(site.baseline(), site.TIP, site.ROTOR, held=site.records(), terrain=site.grid(), today=site.DAY)
    assert sorted(k for d in a["domains"] for k in d["categories"]) == sorted(r["key"] for r in a["categories"])
    assert sorted(k for d in a["domains"] for k in d["restrictions"]) == sorted(r["id"] for r in a["restrictions"] if r["status"] != "superseded")
    for d in a["domains"]:
        some = np.zeros(L.grid.shape, bool)
        for k in d["categories"]:
            some |= L.cats.get(k, some)
        for i in d["restrictions"]:
            some |= L.stated.get(i, some)
        assert d["takes_km2"] == round(L.km2(some & L.inside), 4), d["key"]
        rest = np.zeros(L.grid.shape, bool)
        for k, m in L.cats.items():
            if k not in d["categories"]:
                rest |= m
        for i, m in L.stated.items():
            if i not in d["restrictions"]:
                rest |= m
        assert d["alone_km2"] == round(L.km2(some & L.inside & ~L.edge & ~rest), 4), d["key"]


def test_the_land_of_each_kind_of_works_by_itself():
    ring = [{"kind": "polygon", "coords": [site.ring(-500, -500, 500, 500)]}]
    held = [R.read({"name": "A", "limit": "no_works", "form": "outline", "shapes": ring, "set_by": "authority", "office": "O"}), R.read({"name": "B", "limit": "no_turbine", "form": "outline", "shapes": ring, "set_by": "authority", "office": "O"}),
            R.read({"name": "C", "limit": "hold", "form": "distance", "value": 300, "lat": site.at(1500, 1500)[0], "lon": site.at(1500, 1500)[1], "applies": "cables", "set_by": "authority", "office": "O"})]
    for k, r in enumerate(held):
        r["id"] = f"R{k + 1}"
    a, _ = bs.assess(bare(), 195.0, 150.0, held=held, res=10.0)
    w = {q["works"]: q for q in a["by_works"]}
    assert set(w) == set(R.WORKS)
    assert w["roads"]["closed_km2"] == pytest.approx(1.0, rel=0.03) and [q["id"] for q in w["roads"]["restrictions"]] == ["R1"]
    assert w["cables"]["closed_km2"] == pytest.approx(1.0 + math.pi * 0.09, rel=0.03) and w["cables"]["restrictions"][1]["alone_km2"] == pytest.approx(math.pi * 0.09, rel=0.03)
    assert w["turbines"]["left_km2"] == a["left_km2"] and w["turbines"]["restrictions"][0]["alone_km2"] == 0      # the two outlines are the same ground
    assert w["roads"]["left_km2"] + w["roads"]["closed_km2"] == pytest.approx(a["area_km2"], abs=1e-3)


def test_a_disputed_one_is_shown_with_it_and_without_it():
    held = [circle("R1", 0, 0, 1000, status="disputed"), circle("R2", 1200, 0, 500)]
    a, _ = bs.assess(bare(), 195.0, 150.0, held=held, res=10.0)
    assert a["left_without_disputed_km2"] - a["left_km2"] == pytest.approx(next(r for r in a["restrictions"] if r["id"] == "R1")["alone_km2"], abs=1e-3) and a["register"]["disputed"] == 1


# ---------- the clock ----------

HOURS = np.datetime64("2027-03-10T00:00:00") + np.arange(24) * np.timedelta64(3600, "s")


def test_one_day_of_two_turbines_worked_out_by_hand():
    """10 MW all day; T1 gives 60 % of it and T2 40 %. Nobody may turn from 18:00 to 06:00. T1 throws a shadow from 17:30 to 18:20. From 22:00
    to 07:00 T2 gives up a tenth.

    By itself: 12 h x 10 MW = 120 MWh; 50 min x 6 MW = 5 MWh; 9 h x 0.4 MW = 3.6 MWh: 128.6 in all.
    Only this one: the shadow before 18:00, 30 min x 6 MW = 3 MWh; the quiet mode after 06:00, 1 h x 0.4 MW = 0.4 MWh; the night 123.4 - 8.6 = 114.8.
    All together: 120 + 3 + 0.4 = 123.4 MWh."""
    c = oc.clock(HOURS, np.full(24, 10.0), 1.0, 1.0)
    assert c.pieces == 60 and len(c.t) == 1440
    night = wl.share(wl.rule("Night", None, "18:00", "06:00"), c.t, c.step_h, 0.0, 0.0, 0.0)[0]
    shadow = {0: oc.stops(c, np.array(["2030-03-10T17:30"], "datetime64[s]"), np.array(["2030-03-10T18:20"], "datetime64[s]"))}      # a calendar of another year
    calm = np.where(oc.period_of(c, 7.0, (12.0, 3.0, 9.0)) == 2, 0.1, 0.0)
    rules = [oc.Rule("Night", "wildlife", night), oc.Rule("Shadow", "flicker", shadow.get), oc.Rule("Quiet", "noise", lambda i: calm if i == 1 else None)]
    r = oc.count(c, ["T1", "T2"], [0.6, 0.4], rules)
    got = {q["name"]: (round(q["by_itself_mwh"], 4), round(q["only_mwh"], 4)) for q in r["rules"]}
    assert got == {"Night": (120.0, 114.8), "Shadow": (5.0, 3.0), "Quiet": (3.6, 0.4)}
    assert r["all_mwh"] == pytest.approx(123.4, abs=1e-3) and r["whole_mwh"] == pytest.approx(240.0)
    assert sum(q["only_mwh"] for q in r["rules"]) < r["all_mwh"] < sum(q["by_itself_mwh"] for q in r["rules"])
    assert [(q["kind"], round(q["by_itself_mwh"], 4), round(q["only_mwh"], 4)) for q in r["kinds"]] == [("wildlife", 120.0, 114.8), ("flicker", 5.0, 3.0), ("noise", 3.6, 0.4)]
    # the share of the farm's output in each hour: all of it at night; in the hour of 17:00 half an hour of T1; from 06:00 a tenth of T2
    assert r["share"][20] == pytest.approx(1.0) and r["share"][17] == pytest.approx(0.3) and r["share"][6] == pytest.approx(0.04) and r["share"][12] == 0
    assert r["all_hours"] == pytest.approx(2 * 12 + 0.5 + 0.1, abs=1e-3)                    # turbine-hours


def test_a_stop_for_two_reasons_in_the_same_ten_minutes_is_lost_once():
    c = oc.clock(HOURS, np.full(24, 6.0), 1.0, 1.0)
    at = lambda a, b: oc.stops(c, np.array([f"2027-03-10T{a}"], "datetime64[s]"), np.array([f"2027-03-10T{b}"], "datetime64[s]"))  # noqa: E731
    same = [oc.Rule("Bats", "wildlife", at("18:00", "18:10")), oc.Rule("Shadow", "flicker", {0: at("18:00", "18:10")}.get)]
    r = oc.count(c, ["T1"], [1.0], same)
    assert r["all_mwh"] == pytest.approx(1.0) and all(q["by_itself_mwh"] == pytest.approx(1.0) and q["only_mwh"] == 0 for q in r["rules"])
    # a quiet mode in the same step as a stop: the stop counts
    r = oc.count(c, ["T1"], [1.0], [same[0], oc.Rule("Quiet", "noise", lambda i: np.full(len(c.t), 0.2))])
    assert r["all_mwh"] == pytest.approx(1.0 + 0.2 * 6.0 * (24 - 1 / 6)) and r["rules"][0]["only_mwh"] == pytest.approx(0.8)


def test_overlapping_stops_of_one_calendar_and_part_of_a_step():
    c = oc.clock(HOURS, np.ones(24), 1.0, 60.0)
    s = oc.stops(c, np.array(["2027-03-10T05:15", "2027-03-10T05:30"], "datetime64[s]"), np.array(["2027-03-10T05:45", "2027-03-10T06:15"], "datetime64[s]"))
    assert s[5] == pytest.approx(0.75) and s[6] == pytest.approx(0.25) and s.sum() == pytest.approx(1.0)


def test_windows_over_midnight_the_new_year_and_by_the_sun():
    t = np.datetime64("2026-12-20T00:00:00") + np.arange(30 * 24) * np.timedelta64(3600, "s")
    on = lambda r, **k: wl.share(r, t, 1.0, -5.0, 35.0, 0.0, **k)[0]  # noqa: E731
    clock = lambda s: t.tolist().index(np.datetime64(s).astype("datetime64[s]").tolist())  # noqa: E731
    x = on(wl.rule("n", "12", "22:00", "04:00"))                                           # December nights: the one of the 31st runs into January
    assert x[clock("2026-12-31T23:00")] == 1 and x[clock("2027-01-01T03:00")] == 1 and x[clock("2027-01-01T05:00")] == 0 and x[clock("2027-01-01T23:00")] == 0
    d = wl.Rule("d", None, ("clock", 22.0), ("clock", 4.0), dates=((12, 30), (1, 2)))         # from one year into the next, both days included
    y = on(d)
    assert [int(y[clock(f"{q}T23:00")]) for q in ("2026-12-29", "2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03")] == [0, 1, 1, 1, 1, 0]
    assert y[clock("2027-01-03T03:00")] == 1 and y[clock("2027-01-04T03:00")] == 0             # the night that begins on the 2nd
    z = on(wl.Rule("all day", dates=((12, 30), (1, 2))))
    assert z.sum() == 4 * 24
    rise, sets = wl.sun_times(np.array([np.datetime64("2027-01-01")]), -5.0, 35.0, 0.0)
    s = on(wl.rule("s", None, "sunset", "sunset+1"))
    k = clock(str(sets[0].astype("datetime64[h]")))
    left = 1 - (sets[0] - t[k]) / np.timedelta64(3600, "s")
    assert s[k] == pytest.approx(left, abs=1 / 12 + 1e-6) and s[k] + s[k + 1] == pytest.approx(1.0, abs=1 / 12 + 1e-6)


# ---------- the tool, on runs of the three others ----------

@pytest.fixture(scope="module")
def example(tmp_path_factory) -> dict:
    f = tmp_path_factory.mktemp("clock")
    return {"inputs": toolbox.get("stops_one_clock").example(f), "folder": f}


def go(example, tmp_path, name="run", **more):
    return toolbox.run("stops_one_clock", {**example["inputs"], **more}, out=tmp_path / name, log=quiet)["result"]


def test_the_three_tools_on_one_clock(example, tmp_path):
    res = go(example, tmp_path)
    d = res["data"]
    assert [q["kind"] for q in d["rules"]] == ["wildlife", "wildlife", "flicker", "noise"] and d["missing"] == [] and d["step_min"] == 1.0 and d["output_shared_by"] == "energy"
    alone = json.loads((example["folder"] / "wildlife" / "run.json").read_text())["result"]["data"]
    for q, w in zip(d["rules"], alone["rules"]):                                            # the same rules in the tool of their own, in pieces of five minutes
        assert q["by_itself_pct"] == pytest.approx(w["lost_pct"], rel=0.005)
    assert max(q["by_itself_pct"] for q in d["rules"]) <= d["all_pct"] < sum(q["by_itself_pct"] for q in d["rules"])
    assert sum(q["only_pct"] for q in d["rules"]) < d["all_pct"]
    rows = list(csv.DictReader(open(tmp_path / "run" / "all_stops_by_record.csv", encoding="utf-8-sig")))
    lost, whole = sum(float(r["lost_mwh"]) for r in rows), sum(float(r["output_mw"] or 0) for r in rows)
    assert len(rows) == 8760 and 100 * lost / whole == pytest.approx(d["all_pct"], rel=1e-3)
    text = json.dumps(res)
    assert "Energy alone" not in text and "predicted" in text and "By itself" in text


def test_each_of_the_three_tools_gives_the_figures_it_gave(example):
    """The three tools run with the figures of version 0.7.0-dev. Marks taken with that version's own code on the same invented inputs."""
    get = lambda k: json.loads((example["folder"] / k / "run.json").read_text())["result"]["data"]  # noqa: E731
    w, f, n = get("wildlife"), get("flicker"), get("noise")
    assert (round(w["lost_pct"], 6), round(w["hours_a_year"], 4)) == WILDLIFE
    assert (f["stops"], round(f["stop_hours"], 4)) == FLICKER
    assert (n["over_limit"], round(n["least_margin_db"], 6), len(n["plan"])) == NOISE


def test_what_the_project_does_not_hold_is_said(example, tmp_path):
    res = go(example, tmp_path, noise_run=None)
    assert res["data"]["missing"][0]["kind"] == "noise" and "no run of Noise limits" in res["cautions"][0]
    with pytest.raises(toolbox.ToolError, match="no hourly output"):
        go(example, tmp_path, "b", generation=None)
    with pytest.raises(toolbox.ToolError, match="nothing to put on the clock"):
        go(example, tmp_path, "c", noise_run=None, flicker_run=None, wildlife_run=None)
    # a run for other positions is left out, and said
    t = tmp_path / "moved.csv"
    t.write_text(Path(example["inputs"]["turbines"]).read_text().replace("35.0", "35.1"), encoding="utf-8")
    res = go(example, tmp_path, "d", turbines=str(t))
    assert {q["kind"] for q in res["data"]["missing"]} == {"flicker", "noise"} and "other turbine positions" in res["cautions"][0]
    with pytest.raises(toolbox.ToolError, match="is not a run of"):
        go(example, tmp_path, "e", noise_run=example["inputs"]["flicker_run"])


def test_the_operating_rules_of_the_register_join_in(example, tmp_path):
    p = tmp_path / "book.geojson"
    p.write_text(json.dumps({"type": "FeatureCollection", "features": [register.feature_of(r) for r in site.records()]}), encoding="utf-8")
    res = go(example, tmp_path, restrictions=str(p), wildlife_run=None, noise_run=None, utc_offset_h=3.0)
    book = [q for q in res["data"]["rules"] if q["kind"] == "register"]
    assert [q["key"] for q in book] == ["R14"] and book[0]["by_itself_pct"] > 0
    assert [q["id"] for q in res["data"]["recorded"]] == ["R16"] and "not checked by the program" in " ".join(res["cautions"])


# ---------- in a project ----------

@pytest.fixture(scope="module")
def ridge(tmp_path_factory) -> Project:
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    baselines.start_desk(p, answer=dk.read_answer(Path(__file__).with_name("invented_map_answer.json")), log=quiet)
    return p


def test_the_energy_of_one_restriction_both_ways(ridge, tmp_path):
    shutil.copytree(ridge.folder, tmp_path / "ridge")
    p = Project.open(tmp_path / "ridge")
    lat, lon = p.site()["lat"], p.site()["lon"]
    r = register.put(p, {"name": "Roost", "lat": lat, "lon": lon, "limit": "no_turbine", "form": "distance", "value": 900, "set_by": "specialist", "office": "Bat office (invented)", "domain": "05"})
    was = json.dumps(p.s, sort_keys=True, default=str)
    out = baselines.energy_without(p, f"restriction:{r['id']}", quiet)
    e = out["energy"]
    assert e["bare"]["gwh"] >= e["with"]["gwh"] - 0.5 and e["by_itself_gwh"] == pytest.approx(e["bare"]["gwh"] - e["alone"]["gwh"], abs=0.011) and e["gwh"] is not None
    assert out["by_itself_km2"] >= out["freed_km2"] and json.dumps(p.s, sort_keys=True, default=str) == was
    land = lambda **k: p.land_rules(p.wind_field(p.turbine().hub_m, quiet), p.turbine(), quiet, **k)["mask"]  # noqa: E731
    everything, none, only = land(), land(only=""), land(only=f"restriction:{r['id']}")
    assert not (everything & ~only).any() and not (only & ~none).any() and only.sum() < none.sum()
    d = land(without="domain:05")
    assert (d == land(without=f"restriction:{r['id']}")).all() or d.sum() > land(without=f"restriction:{r['id']}").sum()


def test_the_months_of_a_rule_are_said_as_a_person_says_them():
    from bohemian_wind.environment.wildlife import months, months_text
    said = lambda t: months_text(months(t))  # noqa: E731
    assert [said(t) for t in ("4-10", "11-2", "6", "3;5;9", "1-12", "12-1")] == ["months 4 to 10", "months 11 to 2", "month 6", "months 3, 5 and 9", "every month", "months 12 to 1"]
