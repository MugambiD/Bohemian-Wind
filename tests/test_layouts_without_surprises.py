"""Layouts and scenarios without surprises: no turbine is lost without a question, a restore says what it changes, and a kept
scenario can be deleted.

Found on 30 December 2026: a turbine dragged more than 8 km from the mast was dropped and only a small note said so; restoring a
scenario took the site baseline off the project again, with no word; and the list of scenarios could only grow."""
import json
import shutil
from datetime import date

import pytest

pytest.importorskip("py_wake")

from bohemian_wind import demo, layouts, preview, sitemap  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

quiet = lambda m: None  # noqa: E731


@pytest.fixture(scope="module")
def ridge(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("ridge") / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False, "n_turbines": 6})
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p


@pytest.fixture()
def mine(ridge, tmp_path) -> Project:
    shutil.copytree(ridge.folder, tmp_path / "Demo Ridge")
    return Project.open(tmp_path / "Demo Ridge")


def on_map(p, **moved) -> list:
    """The turbines of the layout as the map sends them; moved: T01=km north of the mast."""
    site = p.site()
    return [{"id": q["id"], "lat": site["lat"] + moved[q["id"]] / 111.2 if q["id"] in moved else q["lat"], "lon": site["lon"] if q["id"] in moved else q["lon"]} for q in p.result("layout")["positions"]]


# ---------- a turbine that stands too far out ----------

def test_a_turbine_too_far_out_is_asked_about_before_anything_is_saved(mine):
    p, reach = mine, sitemap.reach_km(mine)
    at = on_map(p, T01=reach + 0.4)
    said = preview.estimate(preview.Context(p), at, p)
    assert [t["id"] for t in said["too_far"]] == ["T01"] and any("asks what is to happen" in w for w in said["warnings"])
    before = (p.folder / "project.json").read_bytes()
    ask = sitemap.save_turbines(p, at)["ask"]
    assert [t["id"] for t in ask["far"]] == ["T01"] and ask["of"] == 6 and ask["reach_km"] == reach and ask["wider"]["to_km"] == pytest.approx(reach + 0.5, abs=0.11)
    assert (p.folder / "project.json").read_bytes() == before and not p.s["layout"]["positions_file"]
    # left out: as the user said, and the result says it before any figure
    assert sitemap.save_turbines(p, at, far="leave")["moved"]
    p.run("layout", log=quiet)
    lay = p.result("layout")
    assert lay["n_placed"] == 5 and [b["name"] for b in lay["beyond_radius"]] == ["T01"]


def test_a_turbine_that_is_kept_takes_the_search_with_it(mine):
    p, reach, half = mine, sitemap.reach_km(mine), mine.s["map"]["half_km"]
    assert half > reach + 0.5                                             # the wind map of the demo is wider than its search
    r = sitemap.save_turbines(p, on_map(p, T01=reach + 0.4), far="keep")
    to = p.s["layout"]["rules"]["radius_km"]
    assert to >= reach + 0.4 and p.s["map"]["half_km"] == half and r["settings_before"]["layout"]["rules"]["radius_km"] == reach
    assert p.redo("layout") == []                                         # the map holds it already: only the layout runs
    p.run("layout", log=quiet)
    lay = p.result("layout")
    assert lay["n_placed"] == 6 and not lay["beyond_radius"] and "T01" in {q["id"] for q in lay["positions"]}


def test_the_wind_map_goes_out_with_it_where_it_is_too_small(mine):
    p, half = mine, mine.s["map"]["half_km"]
    ask = sitemap.save_turbines(p, on_map(p, T01=half + 0.4))["ask"]
    assert ask["wider"]["map"] and ask["wider"]["to_km"] > half
    sitemap.save_turbines(p, on_map(p, T01=half + 0.4), far="keep")
    assert p.s["map"]["half_km"] == p.s["layout"]["rules"]["radius_km"] == ask["wider"]["to_km"]
    assert p.redo("layout") == ["map"]                                    # the wider map runs first, and the page asks for both


def test_nobody_is_sent_farther_than_the_program_looks(mine):
    far = [{"id": "T01", "km": 31.2}]
    assert sitemap.wider(mine, far) is None
    with pytest.raises(sitemap.SiteMapError, match="30 km at most"):
        sitemap.save_turbines(mine, on_map(mine, T01=31.2), far="keep")


def test_a_layout_with_every_turbine_in_reach_is_not_asked_about(mine):
    r = sitemap.save_turbines(mine, on_map(mine, T01=2.0))
    assert "ask" not in r and r["file"] and [m["id"] for m in r["moved"]] == ["T01"]


# ---------- restoring a scenario ----------

def test_a_restore_says_first_which_settings_it_brings_back(mine):
    p = mine
    layouts.save(p, "A")
    assert layouts.before_restoring(p, "A") == {"name": "A", "changes": [], "unkept": False, "files": [], "moved_aside": [], "why_stale": ""}
    p.update("layout", {"rules": {"receptor_setback_m": 650}, "boundary_file": "", "n_turbines": 5})
    p.update("environment", {"noise_limit_dba": 43})
    was = json.dumps(p.s, sort_keys=True, default=str)
    q = layouts.before_restoring(p, "A")
    got = {c["what"]: (c["now"], c["then"]) for c in q["changes"]}
    assert got["Setback from homes, m"] == ("650", "500") and got["Site boundary"][0] == "none" and got["Site boundary"][1].endswith(".geojson")
    assert got["Number of turbines"] == ("5", "6") and got["Noise level used, dB(A)"] == ("43", "45") and len(got) == 4
    assert json.dumps(p.s, sort_keys=True, default=str) == was                      # asking changes nothing
    layouts.restore(p, "A")
    assert p.s["layout"]["rules"]["receptor_setback_m"] == 500 and p.status("layout") == "done"


def test_what_has_changed_outside_the_settings_is_said_too(mine):
    p = mine
    layouts.save(p, "A")
    p.run("map", log=quiet)
    assert layouts.before_restoring(p, "A")["why_stale"] == ""                      # the same wind map, worked out once more
    p.update("data", {"direction_offset_deg": 12.0})
    p.run("map", log=quiet)
    assert "has changed since" in layouts.before_restoring(p, "A")["why_stale"]


def test_the_layout_of_now_is_kept_first_unless_nobody_wants_it(mine):
    p = mine
    layouts.save(p, "A")
    p.update("layout", {"n_turbines": 5})
    p.run("layout", log=quiet)
    assert layouts.before_restoring(p, "A")["unkept"]
    layouts.restore(p, "A", keep_first=False)
    assert [x["name"] for x in layouts.listing(p)] == ["A"]
    p.update("layout", {"n_turbines": 4})
    p.run("layout", log=quiet)
    layouts.restore(p, "A")
    names = [x["name"] for x in layouts.listing(p)]
    assert len(names) == 2 and any(n.startswith("Before restoring A") for n in names)


# ---------- deleting one ----------

def test_a_kept_scenario_goes_with_its_files_and_nothing_else(mine):
    p, folder = mine, mine.folder / layouts.FOLDER
    layouts.save(p, "A")
    layouts.new_scenario(p, "A", "B", remove_ids=["T02"])
    with pytest.raises(layouts.LayoutError, match="is in use"):
        layouts.delete(p, "B")                                            # the layout takes its positions now
    p.run("layout", log=quiet)
    layouts.save(p, "B")
    with pytest.raises(layouts.LayoutError, match="is in use"):
        layouts.delete(p, "B")
    layouts.duplicate(p, "A", "Draft")
    layouts.delete(p, "Draft")
    rest = {f.name for f in folder.glob("B*")}
    result = p.result("layout")["at"]
    assert layouts.delete(p, "A") == {"deleted": "A"}
    assert not list(folder.glob("A.*")) and not (folder / layouts.RUNS / "A").exists() and {f.name for f in folder.glob("B*")} == rest
    t = layouts.table(p)
    assert [r["name"] for r in t["scenarios"]] == ["B"] and t["scenarios"][0]["parent"] == "A" and not t["drafts"] and p.result("layout")["at"] == result
    with pytest.raises(layouts.LayoutError, match="no scenario named"):
        layouts.delete(p, "A")


def test_the_command_line_says_what_would_go_before_it_deletes(mine):
    p, said = mine, []
    layouts.save(p, "A")
    p.update("layout", {"n_turbines": 5})
    p.run("layout", log=quiet)
    assert layouts.main(["delete", str(p.folder), "A"], say=said.append) == 0 and "--yes" in said[-1] and layouts.listing(Project.open(p.folder))
    assert layouts.main(["delete", str(p.folder), "A", "--yes"], say=said.append) == 0 and not layouts.listing(Project.open(p.folder))


# ---------- the questions on the page ----------

@pytest.mark.screen
def test_the_page_asks_before_it_restores_and_before_it_deletes(mine, tmp_path):
    import on_screen
    p = mine
    layouts.save(p, "A")
    p.update("layout", {"rules": {"receptor_setback_m": 650}, "n_turbines": 5})
    p.run("layout", log=quiet)
    layouts.save(p, "B")
    with on_screen.Program(tmp_path / "user", p.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        on_screen.go(page, "scenarios")
        page.click("[data-scn='restore'][data-name='A']")
        page.wait_for_selector(".other-card table")
        asked = page.inner_text(".other-card")
        assert "Setback from homes, m" in asked and "650" in asked and "500" in asked
        page.keyboard.press("Escape")                                     # the last answer: leave everything as it is
        assert page.is_hidden("#other") and run.ask("state")["project"]["layout"]["rules"]["receptor_setback_m"] == 650
        page.click("[data-scn='restore'][data-name='A']")
        page.click("[data-answer='restore']")
        page.wait_for_function("() => [...document.querySelectorAll('table.side thead th')].some(h => /^A/.test(h.innerText) && /In use/.test(h.innerText))")
        assert run.ask("state")["project"]["layout"]["rules"]["receptor_setback_m"] == 500
        page.click("[data-scn='delete'][data-name='B']")
        page.wait_for_selector("[data-answer='delete']")
        assert "cannot be undone" in page.inner_text(".other-card")
        page.click("[data-answer='delete']")
        page.wait_for_function("() => !document.querySelector(\"[data-name='B']\")")
        assert [r["name"] for r in run.ask("state")["project"]["scenarios"]["scenarios"]] == ["A"] and not page.faults


@pytest.mark.screen
def test_the_map_asks_about_a_turbine_that_would_be_left_out(mine, tmp_path):
    import on_screen
    p, reach = mine, sitemap.reach_km(mine)
    with on_screen.Program(tmp_path / "user", p.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        at = on_map(p, T01=reach + 0.4)
        page.evaluate("""at => { const real = window.fetch; window.__sent = [];
          window.fetch = (u, o) => { if (String(u).endsWith('/api/sitemap') && o && o.body && JSON.parse(o.body).action === 'turbines') { const q = JSON.parse(o.body); q.turbines = at; window.__sent.push(q); o = { ...o, body: JSON.stringify(q) }; } return real(u, o); }; }""", at)
        on_screen.go(page, "layout")
        page.wait_for_selector(".sm-turbine", timeout=60_000)
        box = page.query_selector(".sm-turbine").bounding_box()
        page.mouse.move(box["x"] + 13, box["y"] + 13)
        page.mouse.down()
        page.mouse.move(box["x"] + 43, box["y"] + 33, steps=6)
        page.mouse.up()
        page.wait_for_selector("[data-sm='save']:not([disabled])")
        page.click("[data-sm='save']")
        page.wait_for_selector("[data-answer='leave']", timeout=20_000)
        assert "T01" in page.inner_text(".other-card") and "5 of 6" in page.inner_text(".other-card")
        page.click("[data-answer='back']")
        assert not run.ask("state")["project"]["layout"]["positions_file"]
        page.click("[data-sm='save']")
        page.click("[data-answer='leave']")
        page.wait_for_function("() => !document.querySelector('#foot .stop')", timeout=90_000)
        on_screen.go(page, "layout")
        page.wait_for_selector("#left-out", timeout=90_000)
        assert "1 of the 6 turbines is not in these figures" in page.inner_text("#left-out") and page.query_selector("[data-act='widen']")
        assert [q.get("far") for q in page.evaluate("() => window.__sent")] == [None, None, "leave"] and not page.faults


@pytest.mark.screen
def test_the_line_above_the_map_says_that_an_estimate_is_on_its_way(mine, tmp_path):
    """The first estimate reads the finished layout and takes some seconds on a laptop. The line went on asking for a turbine to be dragged."""
    import on_screen
    with on_screen.Program(tmp_path / "user", mine.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        on_screen.go(page, "layout")
        page.wait_for_selector(".sm-turbine", timeout=60_000)
        page.wait_for_function("() => !document.querySelector('.map-wait')")
        assert "Drag a turbine" in page.inner_text("#work") and page.is_hidden("#sm-draft")      # nothing is said on the map until a turbine is moved
        held = []
        page.route("**/api/preview", lambda r: held.append(r))
        box = page.query_selector(".sm-turbine").bounding_box()

        def pull(x, y):
            page.mouse.move(box["x"] + 13 + x, box["y"] + 13 + y)
            page.mouse.down()
            page.mouse.move(box["x"] + 33 + x, box["y"] + 23 + y, steps=6)
            page.mouse.up()
        pull(0, 0)
        page.wait_for_function("() => document.querySelector('#sm-line').textContent.includes('Working out the estimate')")
        on_screen.until(lambda: held, 10, "the question for an estimate")
        held.pop().fulfill(status=400, json={"error": "An invented reason."})
        page.wait_for_function("() => document.querySelector('#sm-line').textContent.includes('No estimate')")
        assert "An invented reason." in page.inner_text("#sm-preview")
        page.unroute_all(behavior="ignoreErrors")
        pull(20, 10)
        page.wait_for_function("() => document.querySelector('#sm-line').textContent.includes('GWh a year')", timeout=30_000)
        assert not page.faults
