"""The page of Environmental and social screening, its form and the Restrictions record say what is so: the hours of flicker of a site with
more than 500 homes, the entries of the register that are shown without a reason, the distances that nobody knows, the blades over closed
ground, and a trial build as what it is. Everything on the invented ridge."""
import random
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import on_screen  # noqa: E402
import ridge_register  # noqa: E402
from bohemian_wind import baselines, confidential, demo, mapdata, modules, register, reporting, sitecheck, standards, trial, works_held  # noqa: E402
from bohemian_wind.environment import baseline as bl  # noqa: E402
from bohemian_wind.environment import baseline_picture, baseline_study  # noqa: E402
from bohemian_wind.environment import restrictions as R  # noqa: E402
from bohemian_wind.project import LISTED_HOMES, Project  # noqa: E402
from test_one_map_on_every_page import CUT, HOOK, drawn  # noqa: E402
from test_the_baseline_on_its_page import new_figures, part  # noqa: E402

quiet = lambda m: None  # noqa: E731
OFFICE = {"set_by": "authority", "office": "Heritage office (invented)"}


@pytest.fixture(autouse=True)
def nothing_is_asked(monkeypatch):
    def no(*a, **k):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(sitecheck, "ask", no)
    monkeypatch.setenv("BW_NO_PDF", "1")


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    baselines.start_desk(p, demo.map_answer(), log=quiet)
    return p.folder


@pytest.fixture
def ridge(built, tmp_path) -> Project:
    return Project.open(shutil.copytree(built, tmp_path / "ridge"))


def record(p: Project) -> tuple:
    """(all the words of the Restrictions record, its tables)"""
    from docx import Document
    d = Document(str(p.folder / reporting.create(p, "restrictions_record", log=quiet)["files"][0]))
    tables = [[[c.text for c in r.cells] for r in t.rows] for t in d.tables]
    return "\n".join([q.text for q in d.paragraphs] + [" | ".join(r) for t in tables for r in t]), tables


def shrine(p: Project, k: int = 5, **more) -> dict:
    """A closed area with a turbine of the layout in its middle."""
    t = p.result("layout")["positions"][k]
    return register.put(p, {"name": "Zorbaquill shrine", "domain": "02", "limit": "no_works", "form": "outline", "kind": "polygon", "coords": ridge_register.around((t["lat"], t["lon"]), 300, 4), "paper": "Letter 9", **OFFICE, **more})


# ---------- flicker and noise with more homes than the project file lists ----------

def test_a_site_with_501_homes_has_its_flicker_hours(ridge, tmp_path):
    pos, r = ridge.result("layout")["positions"], random.Random(1)
    rows = ["name,latitude,longitude"] + [f"H{i:03d},{pos[i % len(pos)]['lat'] + r.uniform(-.004, .004):.6f},{pos[i % len(pos)]['lon'] + r.choice((-1, 1)) * r.uniform(.0052, .02):.6f}" for i in range(LISTED_HOMES + 1)]
    (tmp_path / "homes.csv").write_text("\n".join(rows), encoding="utf-8")
    ridge.s["layout"]["baseline_file"] = None
    ridge.attach("receptors", tmp_path / "homes.csv")
    ridge.run("layout", log=quiet)
    ridge.run("environment", log=quiet)
    fl, nz = ridge.result("environment")["flicker"], ridge.result("environment")["noise"]
    assert fl["n_receptors"] == LISTED_HOMES + 1 and len(fl["receptors"]) == LISTED_HOMES                 # the project file lists the first 500: the rest stands in the table
    got = works_held.levels(ridge)
    assert len(got["flicker"]) == len(got["noise"]) == LISTED_HOMES + 1 and all(q["h_year"] is not None and q["min_day"] is not None for q in got["flicker"])
    assert max(q["h_year"] for q in got["flicker"]) == fl["highest_hours"] > 30
    assert max(q["db"] for q in got["noise"]) == max(q["level_dba_precise"] for q in nz["receptors"])      # at the same precision as with fewer homes
    for key, field in (("flicker_year", "h_year"), ("flicker_day", "min_day")):
        n, q = sum(q[field] > 30 for q in got["flicker"]), next(q for q in standards.numbers(ridge) if q["key"] == key)
        assert n and q["state"] == "not kept" and len(q["named"]) == n and f"{n:,} of {LISTED_HOMES + 1:,} places are above it" in q["why"]
    # a limit of the register at a receptor reads the same hours
    entry = lambda v, u: {**R.read({"name": "Limit", "limit": "receptor", "form": "threshold", "value": v, "unit": u, **OFFICE})}  # noqa: E731
    for unit, field in (("hours a year", "h_year"), ("minutes on the worst day", "min_day"), ("dB(A)", "db")):
        top = max(q[field] for q in got["noise" if field == "db" else "flicker"])
        assert works_held.threshold(entry(top - 0.5, unit), got, None)["state"] == "not kept" and works_held.threshold(entry(top + 0.5, unit), got, None)["state"] == "kept", unit


def test_a_table_without_hours_is_never_called_kept_or_out_of_reach():
    r = R.read({"name": "Limit", "limit": "receptor", "form": "threshold", "value": 30, "unit": "hours a year", **OFFICE})
    got = {"flicker": [{"name": "H1", "lat": 0.0, "lon": 0.0, "h_year": None, "min_day": 5.0, "turbines": []}], "noise": [], "stale": False}
    said = works_held.threshold(r, got, None)
    assert said["state"] == "not known" and "holds no shadow flicker" in said["why"]


# ---------- the entries that are shown without a reason ----------

def test_the_record_counts_an_entry_that_is_shown_without_its_reason(ridge):
    made = shrine(ridge, confidential="area")
    text, tables = record(ridge)
    assert "Zorbaquill" not in text and "Letter 9" not in text
    assert "1 entry, 1 of them shown without its reason (A1); 1 active, 0 disputed, 0 superseded" in text
    assert "0 entries" not in text and "holds nothing yet" not in text and "None in the register yet" not in text
    land = next(t for t in tables if t[0][:2] == ["Area", "km²"])
    assert land[1][0] == "Restricted area, reason withheld (A1)" and land[1][2].startswith("not kept: T06")
    assert next(r for t in tables if t[0][0] == "Domain" for r in t if r[0] == "All together")[3] == "1"
    assert next(r for t in tables if t[0][0] == "Works" for r in t if r[0] == "Turbines")[4] == "Restricted area, reason withheld (A1)"
    # beside others, and in the other two ways
    ridge_register.fill(ridge)
    for way, said in (("area", "1 of them shown without its reason (A1)"), ("generalised", "1 of them generalised"), ("left_out", "1 of them left out")):
        register.put(ridge, {"id": made["id"], "confidential": way})
        text, tables = record(ridge)
        assert f"10 entries, {said}; 8 active, 1 disputed, 1 superseded" in text and "Zorbaquill" not in text, way
        assert ("(A1)" in text) == (way == "area")
    # what is disputed and not shown is still counted beside the land it takes
    register.settle(ridge, made["id"], "disputed", "", "")
    assert "2 entries are disputed" in record(ridge)[0]


def test_a_register_without_entries_still_says_so(ridge):
    text, _ = record(ridge)
    assert "0 entries; 0 active" in text and "The register holds nothing yet." in text


def test_the_printed_map_draws_and_names_the_area_and_no_line_is_cut(ridge, monkeypatch, tmp_path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    shrine(ridge, confidential="area")
    o, kept = confidential.outward(ridge), []
    monkeypatch.setattr(plt, "close", kept.append)
    credit = "© OpenStreetMap contributors, ODbL. Buildings: Microsoft, CDLA Permissive 2.0."
    long = {**o.a, "withheld": {**o.a["withheld"], "text": "Not shown here: the reason of 1 restricted area; 2 entries generalised to cells of 1 km; 3 entries left out. " + "Every figure is worked out with all of them, so the land shown here as free is more than the land left. " * 2}}
    baseline_picture.draw(tmp_path / "map.png", o.b, o.land, long, "Restrictions", "Register", [], [], credit, withheld=confidential.drawn(o))
    fig = kept[0]
    pen, ax = fig.canvas.get_renderer(), fig.axes[0]
    foot = [t for t in fig.texts if t.get_position()[1] < 0.15]
    said = " ".join(t.get_text() for t in sorted(foot, key=lambda t: -t.get_position()[1]))
    assert credit in said and long["withheld"]["text"].strip() in said                                     # every word is there
    probe = fig.text(0, 0, long["withheld"]["text"], fontsize=foot[0].get_fontsize())                      # in one line it would run out of the page, in any font
    assert probe.get_window_extent(pen).width > fig.bbox.width and len(foot) >= 3
    probe.remove()
    boxes = [t.get_window_extent(pen) for t in foot]
    assert all(b.x0 >= 0 and b.x1 <= fig.bbox.width and b.y0 >= 0 for b in boxes)                         # whole, from edge to edge
    boxes.sort(key=lambda b: b.y0)
    assert all(a.y1 <= b.y0 + 1 for a, b in zip(boxes, boxes[1:]))                                         # and none over another
    legend = fig.legends[0].get_window_extent(pen)
    assert boxes[-1].y1 <= legend.y0 + 2 and legend.y1 <= ax.get_tightbbox(pen).y0 + 2
    code = next(t for t in ax.texts if t.get_text() == "A1")
    t = ridge.result("layout")["positions"][5]
    x, y = o.land.grid.to_xy(t["lat"], t["lon"])
    assert abs(code.xy[1] - float(y) / 1000) < 0.05 and abs(code.xy[0] - float(x) / 1000) < 0.05          # inside its outline, where there is room
    assert any("Restricted area, reason withheld" in q.get_text() for q in fig.legends[0].get_texts())
    monkeypatch.undo()
    plt.close(fig)


# ---------- distances that nobody knows ----------

def test_one_distance_is_one_distance(ridge):
    assert bl.unknown_text(1) == "1 distance not known" and bl.unknown_text(7) == "7 distances not known"
    ridge.run("layout", log=quiet)                          # one that is out of date gives way to the land by the rules of now
    lay = ridge.result("layout")
    lay["constraints"]["not_known"] = 1
    assert modules.fact(ridge, "land").endswith("; 1 distance not known")
    layers = {x["key"]: x["name"] for x in mapdata.project_map(ridge)["layers"]}
    assert "after slope and wind; 1 distance not known)" in layers["land_left"] and "before slope and wind; 7 distances not known)" in layers["study_left"]


# ---------- closed ground, and what is counted from where ----------

def beside(p: Project, off_m: float, **more) -> dict:
    """A closed area whose near edge stands so many metres east of the sixth turbine."""
    t = p.result("layout")["positions"][5]
    corners = [ridge_register.off((t["lat"], t["lon"]), n, e) for n, e in ((-200, off_m), (-200, off_m + 150), (200, off_m + 150), (200, off_m))]
    return register.put(p, {"name": "Old camp (invented)", "domain": "02", "limit": "no_turbine", "form": "outline", "kind": "polygon", "coords": corners, **OFFICE, **more})


def test_the_page_says_when_blades_reach_into_a_closed_area(ridge):
    half = ridge._tip_rotor()[1] / 2
    r = beside(ridge, 26)
    a = baselines.assessment(ridge)[0]
    row = next(q for q in a["restrictions"] if q["id"] == r["id"])["layouts"][0]
    assert row["state"] == "kept" and [t["id"] for t in row["blades"]] == ["T06"] and row["blades"][0]["m"] == pytest.approx(half - 26, abs=1)
    f = next(f for f in a["findings"] if f["key"] == "blades")
    assert f["level"] == "look" and re.search(r"The blades of \d+ turbines? reach", f["text"]) and f"T06, {row['blades'][0]['m']} m into Old camp (invented)" in f["text"]
    text, tables = record(ridge)
    assert f["text"] in text and f"blades reach in: T06 ({row['blades'][0]['m']} m)" in text
    # counted from the blade tip the same area is not kept, and the page has nothing more to say of its blades
    register.put(ridge, {"id": r["id"], "from": "tip_plan"})
    a = baselines.assessment(ridge)[0]
    row = next(q for q in a["restrictions"] if q["id"] == r["id"])
    assert row["layouts"][0]["state"] == "not kept" and row["layouts"][0]["blades"] == [] and "kept clear by the blade tip in plan" in row["rule"]
    assert "T06 (reaches" in next(f["text"] for f in a["findings"] if f["key"] == f"restriction:{r['id']}") and "Old camp" not in next((f["text"] for f in a["findings"] if f["key"] == "blades"), "")
    # and an area farther off than the blades reach says nothing
    register.drop(ridge, r["id"])
    far = beside(ridge, half + 5)
    assert next(q for q in baselines.assessment(ridge)[0]["restrictions"] if q["id"] == far["id"])["layouts"][0]["blades"] == []


def test_a_layout_keeps_an_outline_by_the_line_that_was_chosen(ridge):
    half = ridge._tip_rotor()[1] / 2
    r = beside(ridge, -40, **{"from": "tip_plan"})
    ridge.run("layout", log=quiet)
    p, grid = ridge.result("layout")["positions"], baselines.assessment(ridge)[1].grid
    x, y = grid.to_xy(np.array([t["lat"] for t in p]), np.array([t["lon"] for t in p]))
    rows = register.records(ridge)
    d = R._gap(next(q for q in rows if q["id"] == r["id"])["shapes"][0], {"to": "nearest"}, x, y, grid.to_xy)[0]
    assert d.min() >= half - 1


def test_blades_over_an_area_of_the_baseline_and_over_a_confidential_one(ridge):
    t, half = ridge.result("layout")["positions"][5], ridge._tip_rotor()[1] / 2
    ring = [list(ridge_register.off((t["lat"], t["lon"]), n, e)) for n, e in ((-200, 30), (-200, 180), (200, 180), (200, 30))]
    made = baselines.add_feature(ridge, {"kind": "polygon", "coords": ring, "category": "cemetery", "name": "Zorbaquill graves", "source": "Field visit"})
    a = baselines.assessment(ridge)[0]                                                                    # no distance is known: its own ground is all that is ruled out
    got = next(q for q in a["blades"] if q["id"] == f"feature:{made['id']}")
    assert got["turbine"] == "T06" and got["place"].startswith("Zorbaquill graves (grave or cemetery") and got["m"] == pytest.approx(half - 30, abs=1)
    confidential.set_feature(ridge, made["id"], "area")
    said = next(f["text"] for f in confidential.outward(ridge).a["findings"] if f["key"] == "blades")
    assert f"T06, {got['m']} m into restricted area, reason withheld (A1)" in said and "Zorbaquill" not in said
    confidential.set_feature(ridge, made["id"], "left_out")
    said = next(f["text"] for f in confidential.outward(ridge).a["findings"] if f["key"] == "blades")
    assert "The blades of 1 turbine reach into ground that is not shown here." in said and "T06" not in said
    assert baseline_study.blades_text([], 2).startswith("The blades of 2 turbines reach into ground")


# ---------- a trial says that it is one ----------

def test_a_record_made_with_a_trial_says_so(ridge, monkeypatch, tmp_path):
    monkeypatch.setattr(trial, "FILE", tmp_path / "no-trial.txt")                          # these tests run inside a trial setup too
    assert "Generated by Bohemian Wind v" in record(ridge)[0] and "trial" not in record(ridge)[0].lower()
    f = tmp_path / "TRIAL.txt"
    f.write_text("abc1234\n", encoding="ascii")
    monkeypatch.setattr(trial, "FILE", f)
    assert re.search(r"Generated by Bohemian Wind v\S+ \(trial of commit abc1234, not a release\)", record(ridge)[0])


# ---------- on the screen ----------

@pytest.fixture(scope="module")
def chrome():
    with on_screen.browser() as b:
        yield b


def opened(chrome, app, key: str = "there", **kw):
    page = on_screen.page_of(chrome, app.url, **kw)
    page.evaluate(HOOK)
    on_screen.go(page, "baseline")
    new_figures(page)
    part(page, key)
    return page


STILL = "() => { const d = document.scrollingElement; return [d.scrollTop, document.body.scrollTop, d.scrollHeight - innerHeight, document.querySelector('#topbar').getBoundingClientRect().top, Math.round(document.querySelector('#foot').getBoundingClientRect().bottom - innerHeight)]; }"


@pytest.mark.screen
def test_the_page_never_scrolls_as_a_whole(built, chrome, tmp_path):
    with on_screen.Program(tmp_path, shutil.copytree(built, tmp_path / "projects" / "ridge"), **CUT) as app:
        for w, h in ((1366, 731), (900, 700)):
            page = opened(chrome, app, "rules", width=w, height=h)
            on_screen.panel(page, "guide")                                                                # the twelve modules of the guide, each with words for a screen reader, reach far below the window
            page.wait_for_selector(".gm", state="attached")
            page.evaluate("() => document.querySelectorAll('details').forEach(d => { d.open = true; })")
            page.click('[data-base="rule-new"]')
            page.wait_for_selector("#rule-form")
            page.evaluate("() => { document.querySelector('#rule-form').scrollIntoView({ block: 'start' }); document.querySelectorAll('.sr').forEach(x => x.scrollIntoView()); window.scrollTo(0, 5000); document.body.scrollTop = 5000; }")
            assert page.evaluate(STILL) == [0, 0, 0, 0, 0], (w, h)
            page.evaluate("() => document.querySelector('#rule-form').scrollIntoView({ block: 'start' })")
            assert page.evaluate("() => { const r = document.querySelector('#rule-form').getBoundingClientRect(), m = document.querySelector('#main').getBoundingClientRect(); return r.top >= m.top - 1 && r.top < m.top + 120; }")
            assert not page.faults
            page.context.close()


@pytest.mark.screen
def test_the_form_promises_no_distance_that_is_not_kept(built, chrome, tmp_path):
    p = Project.open(shutil.copytree(built, tmp_path / "projects" / "ridge"))
    p.set_baseline_buffer("quarry", 650)
    p.save()
    with on_screen.Program(tmp_path, p.folder, **CUT) as app:
        page = opened(chrome, app)
        page.click('details[data-fold="base-add"] > summary')
        seen = {}
        for kind in ("polygon", "point"):
            page.click(f'.baseways [data-base="draw"][data-kind="{kind}"]')
            page.click('[data-base="draw-type"]')
            for key in bl.ASK_FIRST:
                if page.locator(f'#ba-cat option[value="{key}"]').count():
                    page.select_option("#ba-cat", key)
                    seen[key] = (page.inner_text(".baseadd"), page.get_attribute("#ba-dist", "placeholder"))
            page.select_option("#ba-cat", "house")
            assert "Distance kept if you give none: 500 m." in page.inner_text(".baseadd") and page.get_attribute("#ba-dist", "placeholder") == "500 m"
            page.click('.baseadd [data-base="draw-cancel"]')
        assert set(seen) == set(bl.ASK_FIRST)
        for key, (text, hint) in seen.items():
            if key == "quarry":
                assert "Distance kept if you give none: 650 m, your own distance." in text and hint.startswith("650 m")
                continue
            assert "Distance not known: ask" in text and hint == "not known: ask" and "Distance kept if you give none" not in text, key
        assert "ask the families and the community" in seen["cemetery"][0]
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_an_outline_is_counted_from_where_the_person_says(built, chrome, tmp_path):
    p = Project.open(shutil.copytree(built, tmp_path / "projects" / "ridge"))
    r = beside(p, 26)
    with on_screen.Program(tmp_path, p.folder, **CUT) as app:
        page = opened(chrome, app, "rules")
        row = f'tr[data-rule="{r["id"]}"]'
        assert "Kept" in page.inner_text(row) and "blades reach in: T06" in page.inner_text(row)
        page.click(f'{row} [data-base="rule-edit"]')
        assert page.eval_on_selector("#rr-from", "s => s.value") == "tower" and page.locator("#rr-from option").count() == 3 and "says so" in page.inner_text("#rule-form") and page.locator("#rr-known").count() == 0
        page.select_option("#rr-from", "tip_plan")
        assert "No blade stands over the area either" in page.inner_text("#rule-form")
        with page.expect_response(lambda q: q.url.split("?")[0].endswith("/api/study") and q.request.method == "GET", timeout=60_000):
            page.click('[data-base="rule-put"]')
        new_figures(page)
        assert "Not kept" in page.inner_text(row) and re.search(r"T06 reaches \d+ m in", page.inner_text(row)) and "kept clear by the blade tip in plan" in page.inner_text(row)
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_whom_to_ask_begins_with_whom_to_ask_and_the_land_left_says_what_is_still_to_come(built, chrome, tmp_path):
    with on_screen.Program(tmp_path, shutil.copytree(built, tmp_path / "projects" / "ridge"), **CUT) as app:
        page = opened(chrome, app, "ask")
        first = page.locator(".mside .card").first.inner_text()
        assert first.startswith("Whom to ask") and "7 distances not known" in first and "Grave or cemetery: ask the families and the community" in first and "0 features" not in page.inner_text(".mside")
        for key in ("there", "rules", "layout"):
            part(page, key)
            text = page.inner_text(".basepage")
            assert "efore slope, wind and the search radius" in text and "7 distances not known" in text, key
            assert key == "there" or re.search(r"search radius \([\d.]+ km² after them, in the (last|present) layout\)", text), key
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_the_wheel_zooms_a_map_that_fills_its_place_and_moves_a_page_that_can_move(built, chrome, tmp_path):
    zoom = "() => window.__map.map.getZoom()"

    def middle(page) -> tuple:
        box = page.query_selector("#sitemap").bounding_box()
        return box["x"] + box["width"] / 2, box["y"] + min(box["height"], 400) / 2

    def wheel(page, d: int, at: str) -> tuple:
        look = f"() => document.querySelector('{at}').scrollTop"
        z, s = page.evaluate(zoom), page.evaluate(look)
        page.mouse.wheel(0, d)
        page.wait_for_timeout(600)
        return page.evaluate(zoom) - z, page.evaluate(look) - s
    with on_screen.Program(tmp_path, shutil.copytree(built, tmp_path / "projects" / "ridge"), **CUT) as app:
        # the map fills its place beside the column: over it the wheel zooms, as in a program for maps, and over the column the column moves
        page = opened(chrome, app)
        drawn(page, "baseline")
        page.mouse.move(*middle(page))
        z, s = wheel(page, -240, "#work")
        assert z > 0 and s == 0 and not page.locator(".bm-wheel").is_visible()
        box = page.query_selector("#work").bounding_box()
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        z, s = wheel(page, 240, "#work")
        assert z == 0 and s > 0 and not page.faults
        page.context.close()
        # in a narrow window the map stands above the column and the page moves: the wheel moves it, and zooms the map only when asked
        page = opened(chrome, app, width=820, height=700)
        drawn(page, "baseline")
        page.locator("#sitemap").scroll_into_view_if_needed()
        x, y = middle(page)
        page.mouse.move(x, y)
        z, s = wheel(page, 120, "#main")
        assert z == 0 and s > 0 and "hold Ctrl" in page.inner_text(".bm-wheel")
        wheel(page, -120, "#main")
        page.mouse.move(x, y + 3)
        page.keyboard.down("Control")
        z, s = wheel(page, -240, "#main")
        page.keyboard.up("Control")
        assert z > 0 and s == 0
        page.mouse.move(5, 300)                                                                             # out of the map and back: the page again
        page.mouse.move(x, y)
        assert wheel(page, 120, "#main")[0] == 0
        wheel(page, -120, "#main")
        page.mouse.click(x, y)
        z, s = wheel(page, -240, "#main")
        assert z > 0 and s == 0
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_a_tool_that_was_open_before_the_data_is_filled_in_when_the_data_is_there(chrome, tmp_path):
    p = demo.create(tmp_path / "projects" / "ridge", today=date(2026, 11, 18))
    with on_screen.Program(tmp_path, p.folder, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        on_screen.go(page, "tool:instrument_diagnostics")
        page.wait_for_selector("#tp-timeseries")
        page.wait_for_timeout(800)
        assert page.input_value("#tp-timeseries") == ""
        on_screen.go(page, "data")
        page.click('#main [data-run="data"]')
        on_screen.until(lambda: any(s["key"] == "data" and s["result"] for s in app.ask("state")["project"]["steps"]) and (app.ask("state").get("job") or {}).get("status") != "running", 240, "the mast data did not end")
        page.wait_for_timeout(2500)
        on_screen.go(page, "tool:instrument_diagnostics")
        page.wait_for_selector("#tp-timeseries")
        on_screen.appears(page, app, "() => document.querySelector('#tp-timeseries').value.endsWith('timeseries_by_height.csv')", 15)
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_an_answer_from_before_a_change_does_not_bring_the_old_figures_back(ridge, chrome, tmp_path):
    """The window looks now and then whether another program has changed the project. Such a look, asked before a change and answered after
    it, showed the page as it was before, with the new distance gone, until the next look."""
    folder = shutil.move(str(ridge.folder), str(tmp_path / "projects" / "ridge"))
    with on_screen.Program(tmp_path, Path(folder), **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        on_screen.go(page, "baseline")
        new_figures(page)
        part(page, "ask")
        late = []
        page.route("**/api/state*", lambda route: late.append((route, route.fetch())))                       # asked now, on its way for a while
        page.evaluate("() => window.dispatchEvent(new Event('focus'))")
        on_screen.until(lambda: page.wait_for_timeout(50) or late, 20, "the window did not look")

        def figures(route):
            if route.request.method == "GET" and late:
                first, answer = late.pop()
                first.fulfill(response=answer)                                                              # and here it is, between the change and its figures
            route.continue_()
        page.route("**/api/study", figures)
        row = 'tr[data-asked="cemetery"]'
        page.click(f'{row} [data-base="edit"]')
        page.fill("#bd-m", "150")
        page.click('[data-base="distance"]')
        on_screen.until(lambda: page.wait_for_timeout(50) or not late, 20, "the page did not ask for its figures")
        page.wait_for_timeout(1500)
        part(page, "there")
        part(page, "ask")
        new_figures(page)
        assert "150 m" in page.inner_text(row) and "Not known" not in page.inner_text(row)
        assert not page.faults
        page.context.close()
