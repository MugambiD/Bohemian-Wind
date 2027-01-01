"""The live preview while turbines are moved, a run that is cancelled, and a move that is taken back.

What the preview must do was fixed before it was first run against the full calculation:
  1. turbines left where they are show exactly the completed run's figures;
  2. the simple wake behind one turbine is the hand formula;
  3. after three turbines are moved 300 m or more on the demo site, the preview's farm energy stands within 1 % of
     the full run's, and each moved turbine's within 3 %;
  4. it answers in under a second, for ten turbines and for a hundred;
  5. it writes nothing: no file, no result, no change of any step's state;
  6. a cancelled run of step 4 leaves the last completed result as it was, and taking the move back brings the
     step back up to date without a rerun;
  7. that holds wherever the cancel falls: before the calculation, while the step's files are being written, and
     after the new result has been stored while the reports are written. Every file is then as it was before.
  8. (fixed 21 Dec, before the first comparison) a turbine added on the map: the preview's farm energy within 2 % of
     the full run's and the added turbine's within 5 %; no turbine already there gains energy from it.
Run: python -m pytest tests/test_preview.py -q"""
import json
import sys
import threading
import time
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import demo, models, preview, sitemap  # noqa: E402
from bohemian_wind.app import server as srv  # noqa: E402
from bohemian_wind.project import RunCancelled  # noqa: E402
from bohemian_wind.terrain import metres_per_degree  # noqa: E402

quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("demo") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=quiet)
    return p


def shifted(turbines, moves):
    out = [dict(t) for t in turbines]
    for i, (east, north) in moves.items():
        m_lon, m_lat = metres_per_degree(out[i]["lat"])
        out[i]["lon"] += east / m_lon
        out[i]["lat"] += north / m_lat
    return out


def files_of(p):
    return {str(f.relative_to(p.folder)): (f.stat().st_size, f.stat().st_mtime_ns) for f in p.folder.rglob("*") if f.is_file()}


def test_unmoved_turbines_show_the_completed_run_exactly_and_nothing_is_written(project):
    ctx = preview.Context(project)
    lay = project.result("layout")
    turbines = sitemap.data(project)["turbines"]               # the site map draws its own pictures: before the count
    before, at = files_of(project), lay["at"]
    r = preview.estimate(ctx, turbines)
    assert r["preliminary"] is True and r["moved"] == [] and r["change_gwh"] == 0.0
    assert r["total_gwh"] == pytest.approx(lay["p50_gwh"], abs=0.006) and r["based_on_run"] == at
    for row, q in zip(r["turbines"], lay["positions"]):
        assert row["preliminary_mwh"] == pytest.approx(q["p50_mwh"], abs=0.06) and row["change_mwh"] == 0.0
    assert files_of(project) == before and project.result("layout")["at"] == at and project.status("layout") == "done"
    assert "noise" in r["out_of_date_for_draft"] and "not checked" in r["not_checked"]


def test_the_simple_wake_behind_one_turbine_is_the_hand_formula(project, monkeypatch):
    monkeypatch.setattr(preview, "SUB", (0.0,))             # the sector's centre line only, so one wake and one formula
    ctx = preview.Context(project)
    s = int(np.argmax(ctx.tables.sum(axis=1)))                 # the windiest sector
    th = np.radians(ctx.centres[s])
    R, x_down = ctx.rotor / 2.0, 8.0 * ctx.rotor
    ux, uy = -np.sin(th), -np.cos(th)                          # the way that sector's wind blows
    x, y = np.array([0.0, x_down * ux]), np.array([0.0, x_down * uy])
    # one sector only, flat ratio, so the downstream turbine sees a single wake on the sector's centre line
    keep = (ctx.tables.copy(), ctx.ratio, ctx.dens)
    try:
        ctx.tables = np.where(np.arange(len(ctx.centres))[:, None] == s, ctx.tables, 0.0)
        ctx.ratio = np.ones_like(ctx.ratio)
        ctx.dens = np.ones_like(ctx.dens)
        free, net = ctx.simple(x, y)
        by_hand = ctx.deficit0[s] / (1.0 + preview.WAKE_K * x_down / R) ** 2
        want = np.interp(1.0 - by_hand, ctx.s_grid, ctx.tables[s])
        assert net[0] == pytest.approx(free[0], rel=1e-9) and free[1] == pytest.approx(free[0], rel=1e-9)
        assert net[1] == pytest.approx(want, rel=1e-9) and net[1] < free[1]
        side = ctx.simple(np.array([0.0, 6.0 * ctx.rotor * uy]), np.array([0.0, -6.0 * ctx.rotor * ux]))[1]
        assert side[1] == pytest.approx(free[1], rel=1e-9)     # abreast of it: no wake
    finally:
        ctx.tables, ctx.ratio, ctx.dens = keep


def test_preview_against_the_full_run_after_three_turbines_are_moved(project, tmp_path):
    ctx = preview.Context(project)
    base = sitemap.data(project)["turbines"]
    moves = {1: (350.0, 0.0), 4: (-320.0, 120.0), 7: (300.0, -150.0)}
    moved = shifted(base, moves)
    t0 = time.perf_counter()
    r = preview.estimate(ctx, moved)
    took = time.perf_counter() - t0
    assert took < 1.0 and r["ms"] < 1000 and sorted(r["moved"]) == sorted(base[i]["id"] for i in moves)
    # the full calculation on a copy, so the module's project keeps its completed run
    import shutil
    copy = tmp_path / "copy"
    shutil.copytree(project.folder, copy)
    from bohemian_wind.project import Project
    q = Project.open(copy) if hasattr(Project, "open") else Project(copy)
    sitemap.save_turbines(q, moved)
    q.run("layout", log=quiet)
    full = q.result("layout")
    record = {"preview_gwh": r["total_gwh"], "full_gwh": round(full["p50_gwh"], 2), "completed_gwh": r["completed_gwh"],
              "farm_difference_pct": round(100 * (r["total_gwh"] / full["p50_gwh"] - 1), 3),
              "turbines": {row["id"]: round(100 * (row["preliminary_mwh"] / f["p50_mwh"] - 1), 2) for row, f in zip(r["turbines"], full["positions"])},
              "preview_ms": r["ms"]}
    print("PREVIEW-RECORD " + json.dumps(record))
    assert abs(record["farm_difference_pct"]) <= 1.0, record
    for i in moves:
        assert abs(record["turbines"][base[i]["id"]]) <= 3.0, record
    full_change = full["p50_gwh"] - r["completed_gwh"]
    if abs(full_change) > 0.003 * r["completed_gwh"]:           # a change large enough to have a direction
        assert np.sign(r["change_gwh"]) == np.sign(full_change), record


def test_preview_is_quick_for_a_hundred_turbines_and_says_what_it_cannot_judge(project):
    ctx = preview.Context(project)
    base = sitemap.data(project)["turbines"]
    far = shifted(base, {0: (60000.0, 0.0)})                    # dragged off the wind map
    r = preview.estimate(ctx, far)
    assert r["total_gwh"] is None and r["turbines"][0]["preliminary_mwh"] is None and "beyond the edge" in r["warnings"][0]   # never a zero
    close = shifted(base, {})
    close[1]["lat"], close[1]["lon"] = close[0]["lat"], close[0]["lon"] + 0.0005
    assert any("rotor diameters" in w for w in preview.estimate(ctx, close)["warnings"])
    with pytest.raises(preview.PreviewError):                   # a turbine the completed layout does not have
        preview.estimate(ctx, base[:-1] + [dict(base[-1], id="X99")])
    with pytest.raises(preview.PreviewError):                   # the same turbine twice
        preview.estimate(ctx, base + [base[0]])
    rng = np.random.default_rng(7)                              # a hundred turbines scattered over the map: time only
    x, y = rng.uniform(-5000, 5000, 100), rng.uniform(-5000, 5000, 100)
    t0 = time.perf_counter()
    ctx.simple(x, y)
    assert time.perf_counter() - t0 < 1.0
    m = next(m for m in models.catalogue() if m["family"] == "preview")
    assert m["label"] == "Experimental" and not m["default"] and m["independent_review"] == "none on record"


def test_a_cancelled_run_changes_nothing_and_the_move_can_be_taken_back(project, tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    app = srv.App()
    app.project = project
    lay = project.result("layout")
    at, energy = lay["at"], lay["p50_gwh"]
    base = sitemap.data(project)["turbines"]
    moved = shifted(base, {2: (300.0, 0.0)})
    pre = app.preview({"turbines": moved, "rev": 5})
    assert pre["rev"] == 5 and pre["preliminary"] and project.result("layout")["at"] == at
    out = app.sitemap_action({"action": "turbines", "turbines": moved})
    assert out["saved"]["moved"] and project.status("layout") == "stale"
    project.halt = lambda: True                                   # the user pressed Cancel before the run got anywhere
    with pytest.raises(RunCancelled):
        project.run("layout", log=quiet)
    project.halt = None
    assert project.result("layout")["at"] == at and project.result("layout")["p50_gwh"] == energy     # the last result stands
    assert project.status("layout") == "stale"                    # and is still said to be out of date for the saved move
    # through the application: the job ends as cancelled, not as finished and not as a fault
    job = app.start(["layout"])
    app.halt()
    for _ in range(600):
        j = app.jobs[job["id"]].view()
        if j["status"] != "running":
            break
        time.sleep(0.1)
    assert j["status"] == "error" and j["kind"] == "cancelled" and j["done"] == [] and project.result("layout")["at"] == at
    back = app.sitemap_action({"action": "restore"})
    assert "restored" in back["saved"] and project.status("layout") == "done" and project.result("layout")["at"] == at
    with pytest.raises(Exception, match="no move from the map"):
        app.sitemap_action({"action": "restore"})
    # a preview asked for while a run holds the project still answers
    app.sitemap_action({"action": "turbines", "turbines": moved})
    job = app.start(["layout"])
    t0 = time.perf_counter()
    during = app.preview({"turbines": shifted(base, {2: (300.0, 0.0), 5: (0.0, 250.0)}), "rev": 9})
    assert during["rev"] == 9 and time.perf_counter() - t0 < 5.0
    for _ in range(1200):
        if app.jobs[job["id"]].view()["status"] != "running":
            break
        time.sleep(0.1)
    assert app.jobs[job["id"]].view()["status"] == "done" and project.result("layout")["at"] != at


def test_the_screen_keeps_a_preview_apart_from_a_result():
    js = (Path(srv.STATIC) / "app.js").read_text(encoding="utf-8")
    assert "if (r.rev !== SM.rev || !SM.draft) return;" in js                      # an answer to an earlier edit is dropped
    assert "SM.draft.rev > ran" in js and "for your earlier positions" in js      # a finished run does not clear a newer draft
    for words in ("Preliminary", "never a result", "Out of date for this draft", "Return to original", "This run didn’t finish", "You stopped this run.",
                  "Too late to stop"):
        assert words in js, words
    # a project left on the site map must not break the start screen when the program is opened again
    # (and every other screen that is not a step has its own name there: scenarios and the model comparison since U5 and U6)
    line = next(x for x in js.splitlines() if "const viewName" in x)
    assert "v === 'sitemap' ? 'Site map'" in line and "STEP[v] ?" in line and "sitemap" in srv.App.VIEWS
    for v in srv.App.VIEWS:
        if v.startswith("mod:"):                                                    # a module's page has the module's own title
            assert "modOf(String(v).slice(4))" in line
        elif v not in ("home", "overview", "data", "longterm", "map", "layout", "environment", "pack"):
            assert f"v === '{v}' ?" in line, v


def test_a_run_cancelled_while_it_writes_puts_every_file_back(project):
    project.reports_with_runs = True                             # as from the command line: the reports are the last thing written
    base = sitemap.data(project)["turbines"]
    if project.status("layout") != "done":                        # an earlier test may have left a saved move behind
        project.run("layout", log=quiet)
        base = sitemap.data(project)["turbines"]
    sitemap.save_turbines(project, shifted(base, {6: (0.0, 280.0)}))
    assert project.status("layout") == "stale"
    lay = project.result("layout")
    at, energy = lay["at"], lay["p50_gwh"]
    watched = lambda: {k: v for k, v in files_of(project).items() if k.split("/")[0] in ("layout", "reports", "project.json", "provenance.json")}  # noqa: E731
    settings = json.dumps(project.s, sort_keys=True, default=str)
    before = watched()

    def cancel_when(trigger):
        seen = {"go": False, "said": []}

        def log(m):
            seen["said"].append(m)
            if trigger(m):
                seen["go"] = True
        project.halt = lambda: seen["go"] or trigger("")
        with pytest.raises(RunCancelled):
            project.run("layout", log=log)
        project.halt = None
        return seen["said"]

    # while the step's own files are being written: the maps and the hourly file are done, the result is not yet stored
    said = cancel_when(lambda m: m.startswith("Hourly output"))
    assert any(m.startswith("Hourly output") for m in said) and not any(m.startswith("Reports:") for m in said)
    after = watched()
    assert {k: v for k, v in after.items() if k != "project.json"} == {k: v for k, v in before.items() if k != "project.json"}
    assert project.result("layout")["at"] == at and project.result("layout")["p50_gwh"] == energy and project.status("layout") == "stale"
    assert json.dumps(project.s, sort_keys=True, default=str) == settings and not (project.folder / ".set-aside").exists()
    # after the new result was stored, while the reports are written: the stored result goes back too
    said = cancel_when(lambda m: project.result("layout")["at"] != at)
    assert any("P50" in m or "GWh a year" in m for m in said)                      # it had got as far as its summary line
    after = watched()
    assert {k: v for k, v in after.items() if k != "project.json"} == {k: v for k, v in before.items() if k != "project.json"}
    assert project.result("layout")["at"] == at and project.result("layout")["p50_gwh"] == energy and project.status("layout") == "stale"
    assert json.loads((project.folder / "project.json").read_text(encoding="utf-8"))["results"]["layout"]["at"] == at
    assert json.dumps(project.s, sort_keys=True, default=str) == settings
    # with no way to stop it (the command line), nothing is set aside and the step runs as before
    project.run("layout", log=quiet)
    assert project.result("layout")["at"] != at and project.status("layout") == "done" and not (project.folder / ".set-aside").exists()


def test_a_turbine_left_out_is_removed_its_neighbours_lose_its_wake_and_the_rest_is_unchanged(project):
    """Removal (doc 47 section 3): the removed turbine yields nothing and casts no wake; a turbine it never waked keeps
    exactly its completed figure; one it waked gains; the farm total is the sum of what is left."""
    ctx = preview.Context(project)
    base = sitemap.data(project)["turbines"]
    gone = base[6]["id"]
    r = preview.estimate(ctx, [t for t in base if t["id"] != gone])
    row = {q["id"]: q for q in r["turbines"]}
    assert r["removed"] == [gone] and row[gone]["preliminary_mwh"] == 0.0 and row[gone]["removed"]
    assert r["turbines_left"] == len(base) - 1 and r["capacity_mw"] == pytest.approx((len(base) - 1) * ctx.rated_mw, abs=0.05)
    gains = [q for q in r["turbines"] if not q.get("removed") and q["change_mwh"] > 0.05]
    assert all(q["change_mwh"] >= -0.05 for q in r["turbines"] if not q.get("removed"))     # nobody loses when a wake goes
    assert gains, "some turbine stood in the removed turbine's wake on the demo site"
    kept = sum(q["preliminary_mwh"] for q in r["turbines"])
    assert r["total_gwh"] == pytest.approx(kept / 1000.0, abs=0.01)
    assert r["total_gwh"] < r["completed_gwh"]                                         # it loses at least the turbine's own energy


def test_a_turbine_moved_onto_land_the_last_run_ruled_out_is_said_at_once(project):
    """Fixed before the first run: the buildable area of the last run is read; a turbine moved onto a cell it leaves out
    is named in a warning and in "ruled_out"; one moved onto a buildable cell is not; unmoved turbines are never named."""
    ctx = preview.Context(project)
    assert ctx.buildable is not None and ctx.buildable.shape == ctx.grid.shape
    base = sitemap.data(project)["turbines"]
    g = ctx.grid
    bx, by = g.to_xy(np.array([base[0]["lat"]]), np.array([base[0]["lon"]]))
    r0, c0 = g.index(bx, by)
    rows, cols = np.nonzero(~ctx.buildable)
    d = np.hypot(g.x[cols] - bx[0], g.y[rows] - by[0])
    i = int(np.argmin(np.where(d > 200, d, np.inf)))                 # the nearest ruled-out cell more than 200 m away
    lat, lon = g.to_latlon(g.x[cols[i]], g.y[rows[i]])
    moved = [dict(t) for t in base]
    moved[0]["lat"], moved[0]["lon"] = float(lat), float(lon)
    r = preview.estimate(ctx, moved)
    assert r["ruled_out"] == [base[0]["id"]] and any("siting rules of the last run" in w for w in r["warnings"])
    rows, cols = np.nonzero(ctx.buildable)
    d = np.hypot(g.x[cols] - bx[0], g.y[rows] - by[0])
    i = int(np.argmin(np.where(d > 200, d, np.inf)))
    lat, lon = g.to_latlon(g.x[cols[i]], g.y[rows[i]])
    moved[0]["lat"], moved[0]["lon"] = float(lat), float(lon)
    r = preview.estimate(ctx, moved)
    assert r["ruled_out"] == [] and "buildable area of the last completed run" in r["not_checked"]
    assert preview.estimate(ctx, base)["ruled_out"] == []


def test_a_turbine_added_on_the_map_against_the_full_run(project, tmp_path):
    ctx = preview.Context(project)
    base = sitemap.data(project)["turbines"]
    # the open place 600 m from a turbine that lies farthest from every other turbine, on land the last run allowed
    best = None
    for t in base:
        m_lon, m_lat = metres_per_degree(t["lat"])
        for ang in range(0, 360, 45):
            e, n = 600 * np.sin(np.radians(ang)), 600 * np.cos(np.radians(ang))
            lat, lon = t["lat"] + n / m_lat, t["lon"] + e / m_lon
            x, y = ctx.grid.to_xy(lat, lon)
            if not ctx.grid.inside(x, y) or (ctx.buildable is not None and not ctx.buildable[ctx.grid.index(x, y)]):
                continue
            gap = min(np.hypot((lon - u["lon"]) * m_lon, (lat - u["lat"]) * m_lat) for u in base)
            if best is None or gap > best[0]:
                best = (gap, lat, lon)
    assert best and best[0] > 400
    sent = [dict(t) for t in base] + [{"id": "New 1", "lat": best[1], "lon": best[2], "new": True}]
    r = preview.estimate(ctx, sent)
    assert r["added"] == ["New 1"] and r["turbines_left"] == len(base) + 1 and r["ruled_out"] == []
    new = next(x for x in r["turbines"] if x.get("added"))
    assert new["preliminary_mwh"] > 0 and r["total_gwh"] > r["completed_gwh"]
    assert all(x["preliminary_mwh"] <= x["completed_mwh"] + 1e-6 for x in r["turbines"] if not x.get("added"))
    with pytest.raises(preview.PreviewError):                 # an added turbine may not take a name the layout has
        preview.estimate(ctx, [dict(t) for t in base] + [{"id": base[0]["id"], "lat": best[1], "lon": best[2], "new": True}])
    import shutil
    copy = tmp_path / "copy"
    shutil.copytree(project.folder, copy)
    from bohemian_wind.project import Project
    q = Project.open(copy) if hasattr(Project, "open") else Project(copy)
    saved = sitemap.save_turbines(q, sent)
    assert [a["was"] for a in saved["added"]] == ["New 1"] and saved["added"][0]["id"] not in {t["id"] for t in base}
    q.run("layout", log=quiet)
    full = q.result("layout")
    assert full["n_placed"] == len(base) + 1
    f_new = next(x for x in full["positions"] if x["id"] == saved["added"][0]["id"])
    record = {"preview_gwh": r["total_gwh"], "full_gwh": round(full["p50_gwh"], 2), "completed_gwh": r["completed_gwh"],
              "farm_difference_pct": round(100 * (r["total_gwh"] / full["p50_gwh"] - 1), 3),
              "added_preview_mwh": new["preliminary_mwh"], "added_full_mwh": round(f_new["p50_mwh"], 1),
              "added_difference_pct": round(100 * (new["preliminary_mwh"] / f_new["p50_mwh"] - 1), 2)}
    print("ADD-RECORD " + json.dumps(record))
    assert abs(record["farm_difference_pct"]) <= 2.0, record
    assert abs(record["added_difference_pct"]) <= 5.0, record


@pytest.mark.parametrize("key, value, said", [("z0_m", 0, "Roughness length must be between"), ("half_km", 0, "Area half-width must be between"), ("z0_m", None, "Roughness length is missing")])
def test_a_setting_no_map_can_be_made_with_is_named_in_the_words_of_its_field(project, tmp_path, key, value, said):
    """It was typed for the next wind map, and a turbine is moved before that one is run: the estimate answered with "index 1 is out of bounds"."""
    import shutil  # noqa: PLC0415
    from bohemian_wind.project import Project, ProjectError  # noqa: PLC0415
    p = Project.open(shutil.copytree(project.folder, tmp_path / "site"))
    p.update("map", {key: value})
    with pytest.raises(ProjectError, match=said):
        preview.Context(p)
    p.update("map", {key: project.s["map"][key], "height_m": None})            # the height of the map is no part of the estimate
    preview.Context(p)
