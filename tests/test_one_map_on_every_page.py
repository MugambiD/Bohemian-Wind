"""The map in the browser: the same one on every page, with no connection, with one selection, and with a background from the
internet only when it was switched on. Six demonstrations, a tile server of the test's own, and 5,000 buildings."""
import json
import math
import os
import random
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

import on_screen
from bohemian_wind import __version__, demo, demos, terrain
from test_map_background import TileServer

pytestmark = pytest.mark.screen
SITES = ["demo-ridge", *demos.KEYS]
# the five pages named first, with the layers each has to show in a finished demonstration
PAGES = {"mod:land": ("relief", "land_left", "homes", "mast"), "mod:environment": ("relief", "turbines", "homes_noise", "noise_lines"),
         "mod:campaign": ("relief", "contours", "turbines", "mast"), "mod:turbines": ("relief", "wind", "land_left", "turbines", "mast"),
         "mod:flow": ("relief", "contours", "wind", "turbines", "mast")}
MAKE = """
import sys
from pathlib import Path
from datetime import date
from bohemian_wind import demo, demos
key, folder = sys.argv[1], Path(sys.argv[2])
p = demo.create(folder, today=date(2026, 11, 18)) if key == "demo-ridge" else demos.create(key, folder)
for s in ("data", "longterm", "map", "layout", "environment"):
    p.run(s, log=lambda m: None)
"""
DEAD = "http://127.0.0.1:9"            # nobody listens there: whatever asks for anything outside this computer fails
CUT = {"HTTP_PROXY": DEAD, "HTTPS_PROXY": DEAD, "http_proxy": DEAD, "https_proxy": DEAD, "NO_PROXY": "127.0.0.1,localhost", "no_proxy": "127.0.0.1,localhost"}

# what a map shows: read from the component itself, and from the pixels of its drawing
SEEN = """() => { const el = document.querySelector('#sitemap'), M = window.__map;
  const c = el.querySelector('canvas.leaflet-zoom-animated'), g = c && c.getContext('2d'); let ink = 0;
  if (g && c.width) { const d = g.getImageData(0, 0, c.width, c.height).data; for (let i = 3; i < d.length; i += 4 * 7) if (d[i]) ink++; }
  return { pictures: [...el.querySelectorAll('img.bm-pic')].map(i => [i.alt, i.complete && i.naturalWidth > 0]), turbines: el.querySelectorAll('.sm-turbine').length, mast: el.querySelectorAll('.sm-mast').length,
    ink, tiles: el.querySelectorAll('.leaflet-tile').length, on: M.data.layers.filter(x => M.isOn(x.key)).map(x => x.key), size: [el.clientWidth, el.clientHeight] }; }"""
# window.__map: the map that is on the screen. One map of the project goes from page to page; the overview, the start page and a tool's own files have maps of their own
HOOK = """() => { const make = window.BWMap.create, all = []; window.BWMap.create = (...a) => { const m = make(...a); all.push(m); return m; };
  Object.defineProperty(window, '__map', { configurable: true, get: () => all.filter(m => m.el.isConnected && m.el.offsetWidth).pop() || null, set: () => { all.length = 0; } }); }"""


def drawn(page, view: str, seconds: float = 20) -> dict:
    """Opens a page and waits until its map stands: the one of now. The map of a moment ago stays there to look at until then, and says so."""
    on_screen.go(page, view)
    seen = {}

    def ready() -> bool:
        if not page.evaluate("() => !!window.__map && window.__map.el.isConnected && !!window.__map.el.querySelector('.leaflet-map-pane') && !document.querySelector('.map-wait')"):
            return False
        seen.update(page.evaluate(SEEN))
        return all(ok for _, ok in seen["pictures"]) and (seen["ink"] > 0 or not seen["on"])
    on_screen.until(ready, seconds, f"the map of {view}")
    return seen


@pytest.fixture(scope="module")
def finished(tmp_path_factory) -> dict:
    """The six demonstrations with their five calculations, two made at a time. BW_TEST_FINISHED: a folder that has them already."""
    if os.environ.get("BW_TEST_FINISHED"):
        return {k: Path(os.environ["BW_TEST_FINISHED"]) / k for k in SITES}
    root = tmp_path_factory.mktemp("six")
    out, todo, at_work = {}, list(SITES), []
    while todo or at_work:
        while todo and len(at_work) < max(2, (os.cpu_count() or 2) // 2):
            k = todo.pop(0)
            at_work.append((k, subprocess.Popen([sys.executable, "-c", MAKE, k, str(root / k)], cwd=on_screen.REPO, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                                env={**os.environ, "BW_NO_PDF": "1", "HOME": str(root / "user"), "USERPROFILE": str(root / "user")})))
        k, p = at_work.pop(0)
        said, _ = p.communicate(timeout=900)
        assert p.returncode == 0, said[-3000:]
        out[k] = root / k
    return out


@pytest.fixture(scope="module")
def chrome():
    with on_screen.browser() as b:
        yield b


def test_five_module_pages_show_the_map_with_the_network_cut(finished, chrome, tmp_path):
    with TileServer() as tiles:
        for site, folder in finished.items():
            home = tmp_path / site
            with on_screen.Program(home, shutil.copytree(folder, home / "projects" / site), BOHEMIAN_WIND_TILES=tiles.template, **CUT) as app:
                page = on_screen.page_of(chrome, app.url)
                asked = []
                page.on("request", lambda r, asked=asked: asked.append(r.url))
                page.evaluate(HOOK)
                for view, wanted in PAGES.items():
                    seen = drawn(page, view)
                    assert set(wanted) <= set(seen["on"]), (site, view, seen["on"])
                    assert len(seen["pictures"]) == len([k for k in seen["on"] if k in ("relief", "wind", "land_left")]) and seen["ink"] > 20, (site, view, seen)
                    if "turbines" in wanted:
                        assert seen["turbines"] == 10, (site, view)
                    assert seen["mast"] == (1 if "mast" in seen["on"] else 0) and seen["size"][1] >= 300
                    text = page.inner_text("#sitemap")
                    assert "Background" in text and re.search(r"\d+ k?m\b", text), (site, view)          # its controls and its scale
                assert not page.faults and "NO_GROUND" not in page.inner_text("#sitemap")
                assert not [u for u in asked if not u.startswith(app.url)], site                      # the page asked nobody but the program
                page.context.close()
        assert tiles.asked == []                                                                    # and the program asked no map server


def test_every_other_page_with_a_map_has_the_same_one(finished, chrome, tmp_path):
    with on_screen.Program(tmp_path, shutil.copytree(finished["demo-ridge"], tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        for view in ("home", "sitemap", "map", "layout", "environment", "mod:prospecting", "mod:infrastructure", "mod:grid", "mod:measurement", "mod:reviews", "mod:reporting"):
            seen = drawn(page, view)
            assert "relief" in seen["on"] and seen["ink"] > 0, view
            assert page.evaluate("() => document.querySelectorAll('.leaflet-container').length") == 1
        # the small map of the overview opens the site map
        drawn(page, "home")
        page.click("#sitemap", position={"x": 60, "y": 60})
        page.wait_for_selector(".sitemap-page")
        # what the user switches off stays off on every page, and what he switches on again comes back on every page
        drawn(page, "mod:flow")
        wind = lambda: page.locator('.bm-row input[data-layer="wind"]')      # noqa: E731
        for on in (False, True):
            if not wind().is_visible():
                page.click('[data-bm="layers"]')
            wind().click()
            assert all(("wind" in seen["on"]) == on for seen in (page.evaluate(SEEN), drawn(page, "mod:turbines"), drawn(page, "layout"), drawn(page, "mod:flow"))), on
        assert not page.faults
        page.context.close()


def test_a_turbine_chosen_on_any_map_is_chosen_in_the_table_the_chart_and_the_right_panel(finished, chrome, tmp_path):
    with on_screen.Program(tmp_path, shutil.copytree(finished["demo-ridge"], tmp_path / "projects" / "ridge"), **CUT) as app:
        page = on_screen.page_of(chrome, app.url, width=1500)
        page.evaluate(HOOK)
        for n, view in enumerate(("sitemap", "layout", "environment", "map", "mod:turbines", "mod:flow", "mod:environment", "mod:campaign", "mod:infrastructure", "mod:grid")):
            drawn(page, view)
            t = f"T{n % 10 + 1:02d}"
            page.evaluate("t => window.__map.turbines.find(q => q.id === t).marker.getElement().click()", t)
            assert f"Turbine {t}" in page.inner_text("#inspector"), view
            assert page.evaluate("() => [...document.querySelectorAll('.sm-turbine.sel')].map(e => e.title.slice(0, 3))") == [t], view
            on_screen.go(page, "layout")
            page.click('[data-canvas="table"]')
            assert page.inner_text("tr[data-sel].sel td:first-child").strip() == t, view
            page.click('[data-canvas="chart"]')
            assert page.get_attribute("rect.bar.sel", "aria-label") == t, view
            page.click('[data-canvas="map"]')
        # and the other way round: chosen in the table, shown on the map
        on_screen.go(page, "layout")
        page.click('[data-canvas="table"]')
        page.click('tr[data-sel="turbine:T07"]')
        page.click('[data-canvas="map"]')
        page.wait_for_selector(".sm-turbine.sel")
        assert page.get_attribute(".sm-turbine.sel", "title").startswith("T07")
        # a home on the map of the noise screening
        drawn(page, "environment")
        home = page.evaluate("""() => { const x = window.__map.data.layers.find(q => q.key === 'homes_noise').points[0], m = window.__map.map; m.setView([x[0], x[1]], 14, { animate: false });
          const p = m.latLngToContainerPoint([x[0], x[1]]), r = document.querySelector('#sitemap').getBoundingClientRect(); return { name: x[2], x: r.left + p.x, y: r.top + p.y }; }""")
        page.mouse.click(home["x"], home["y"])
        assert home["name"] in page.inner_text("#inspector") and "Noise level" in page.inner_text("#inspector")
        page.click('[data-canvas="table"]')
        assert page.inner_text("tr[data-sel].sel td:first-child").strip() == home["name"]
        assert not page.faults
        page.context.close()


def test_a_tool_with_places_shows_its_map_first(chrome, tmp_path):
    with on_screen.Program(tmp_path, None, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        for key, turbines, marks in (("mast_position", 6, 2), ("noise_receptors", 6, 2)):
            on_screen.go(page, f"tool:{key}")
            page.evaluate("() => { window.__map = null; }")
            page.click('[data-act="tool-example"]')
            page.wait_for_selector(".canvas #sitemap .sm-turbine", timeout=90_000)
            assert page.inner_text('.canvas-bar [aria-selected="true"]') == "Map" and page.locator(".canvas-bar [data-canvas]").all_inner_texts()[:2] == ["Map", "Table"]
            assert page.locator("#sitemap .sm-turbine").count() == turbines
            assert page.evaluate("n => window.__map.data.layers.some(x => x.kind === 'marks' && x.points.length === n && window.__map.isOn(x.key))", marks)
            assert "made up" in " ".join(page.evaluate("() => window.__map.data.notes"))
        # a candidate chosen in the table is chosen on the map
        on_screen.go(page, "tool:mast_position")
        page.click('[data-act="tool-example"]')
        page.wait_for_selector(".canvas #sitemap .sm-turbine", timeout=90_000)
        page.click('[data-canvas="table"]')
        page.click('tr[data-place="By the road"]')
        page.click('[data-canvas="map"]')
        page.wait_for_selector("#sitemap .sm-turbine")
        assert page.evaluate("() => window.__map.map && document.querySelector('#tool-places') === null")
        assert not page.faults
        page.context.close()


def test_the_streets_show_when_they_are_switched_on_and_a_refusal_is_said_in_words(finished, chrome, tmp_path):
    with TileServer() as tiles, on_screen.Program(tmp_path, shutil.copytree(finished["demo-ridge"], tmp_path / "projects" / "ridge"), BOHEMIAN_WIND_TILES=tiles.template, BOHEMIAN_WIND_CACHE=str(tmp_path / "cache")) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        asked = []
        page.on("request", lambda r: asked.append(r.url))
        drawn(page, "mod:land")
        assert tiles.asked == [] and "terrain only" in page.inner_text("#foot")
        page.select_option('[data-bm="background"]', "streets")
        said = page.inner_text(".bm-sheet")
        assert "the OpenStreetMap Foundation (tile.openstreetmap.org)" in said and "the area you look at" in said and tiles.asked == []      # nothing goes out before the word is given
        page.click('.bm-sheet [type="submit"]')
        on_screen.until(lambda: page.evaluate("() => [...document.querySelectorAll('.bm-tile .leaflet-tile')].filter(i => i.complete && i.naturalWidth).length") >= 4, 20, "the street pictures")
        n = len(tiles.asked)
        assert n >= 4 and all(a["headers"]["user-agent"] == f"Bohemian-Wind/{__version__} (+https://github.com/MugambiD/Bohemian-Wind)" for a in tiles.asked)
        shown = page.evaluate("() => document.querySelectorAll('.bm-tile .leaflet-tile').length")
        assert n <= shown + 2                                                                          # only what is on the screen
        assert "Streets from OpenStreetMap" in page.inner_text("#foot") and "© OpenStreetMap contributors" in page.inner_text(".leaflet-control-attribution")
        at = page.evaluate("() => { const m = window.__map.map; return [m.getCenter().lat, m.getCenter().lng, m.getZoom()]; }")
        # a second look at the same place asks for nothing: after another page, and after a new start of the program
        drawn(page, "mod:flow")
        page.evaluate("a => window.__map.map.setView([a[0], a[1]], a[2], { animate: false })", at)
        drawn(page, "mod:land")
        page.wait_for_timeout(800)
        assert len({a["path"] for a in tiles.asked}) == len(tiles.asked)
        page.reload()
        page.wait_for_selector("#main .page, #main .home")
        page.evaluate(HOOK)
        loaded = "() => { const t = [...document.querySelectorAll('.bm-tile .leaflet-tile')]; return t.length >= 4 && t.every(i => i.complete && i.naturalWidth); }"
        on_screen.until(lambda: page.evaluate(loaded), 20, "the street pictures of the overview")      # it has a small map of its own, which asks for pictures of its own
        n = len(tiles.asked)
        drawn(page, "mod:land")
        page.evaluate("a => window.__map.map.setView([a[0], a[1]], a[2], { animate: false })", at)
        page.wait_for_timeout(800)
        assert len(tiles.asked) == n and page.input_value('[data-bm="background"]') == "streets"      # the choice was kept
        # refused: in words, and the terrain is there
        tiles.how = "blocked"
        page.evaluate("a => window.__map.map.setView([a[0] + 0.3, a[1] + 0.3], a[2], { animate: false })", at)
        page.wait_for_selector(".bm-strip:not([hidden])")
        assert "refuses the pictures" in page.inner_text(".bm-strip") and "terrain is shown" in page.inner_text(".bm-strip")
        assert page.evaluate("() => { const i = document.querySelector('img.bm-pic'); return i.complete && i.naturalWidth > 0; }")
        assert not [u for u in asked if not u.startswith(app.url)]                                     # the page itself never spoke to the map server
        page.context.close()


def everything_in(folder: Path) -> str:
    """The text of every file under a folder, the parts of zipped ones (Word, Excel, KMZ) included."""
    out = []
    for f in folder.rglob("*"):
        if f.is_file():
            raw = f.read_bytes()
            out += [str(f), raw.decode("latin-1")]
            if raw[:2] == b"PK":
                with zipfile.ZipFile(f) as z:
                    out += [z.read(n).decode("latin-1") for n in z.namelist()]
    return "\n".join(out)


def test_the_address_of_a_source_of_ones_own_stays_with_the_computers_settings(finished, chrome, tmp_path):
    with TileServer() as tiles, on_screen.Program(tmp_path, shutil.copytree(finished["demo-ridge"], tmp_path / "projects" / "ridge"), BOHEMIAN_WIND_CACHE=str(tmp_path / "cache")) as app:
        page = on_screen.page_of(chrome, app.url, accept_downloads=True)
        page.evaluate(HOOK)
        page.evaluate("() => { window.__words = []; const f = CanvasRenderingContext2D.prototype.fillText; CanvasRenderingContext2D.prototype.fillText = function (t, ...a) { window.__words.push(String(t)); return f.call(this, t, ...a); }; }")
        drawn(page, "sitemap")
        page.select_option('[data-bm="background"]', "own")
        assert "Its terms are your matter" in page.inner_text(".bm-sheet") and "never in a project or a report" in page.inner_text(".bm-sheet")
        page.fill('.bm-sheet [name="address"]', "https://maps.example/{z}/{x}.png")
        page.click('.bm-sheet [type="submit"]')
        page.wait_for_selector(".bm-err:not([hidden])")
        assert "must say where the zoom" in page.inner_text(".bm-err")
        page.fill('.bm-sheet [name="address"]', tiles.address + "/imagery-kestrel/{z}/{x}/{y}?key=SECRET-KESTREL")
        page.fill('.bm-sheet [name="credit"]', "© An imagery office, licence 12")
        page.click('.bm-sheet [type="submit"]')
        on_screen.until(lambda: page.evaluate("() => [...document.querySelectorAll('.bm-tile .leaflet-tile')].filter(i => i.complete && i.naturalWidth).length") >= 4, 20, "the pictures of the source")
        assert "© An imagery office, licence 12" in page.inner_text(".leaflet-control-attribution") and "My own map source" in page.inner_text("#foot")
        # a picture of the map as it stands: with its legend, its scale, its credits and the notice
        page.evaluate("() => { window.__words = []; }")
        with page.expect_download() as d:
            page.click('[data-bm="picture"]')
        d.value.save_as(tmp_path / "map.png")
        from PIL import Image
        w, h = Image.open(tmp_path / "map.png").size
        assert w > 1200 and h > 900 and d.value.suggested_filename.endswith(".png")
        words = " ".join(page.evaluate("() => window.__words"))
        for part in ("Legend", "Relief", "Turbines (10)", "Met mast", "© An imagery office, licence 12", "Terrain: invented terrain", "Screening estimates", "must not be used for financing decisions", " km"):
            assert part in words, part
        # a run, a report, a tool: none of them knows the address
        app.ask("tool", {"key": "lengths", "values": {"turbines": str(app.project / "layout" / "turbines.csv"), "connection_lat": demo.LAT, "connection_lon": demo.LON + 0.05, "terrain": "flat"}})
        on_screen.until(lambda: app.ask("state")["job"] is None, 60, "the tool")
        report = next(r for r in app.ask("reports")["reports"] if r["can_create"])
        app.ask("report", {"key": report["key"]})
        state = json.dumps(app.ask("state"))
        page.context.close()
        inside = everything_in(app.project) + everything_in(tmp_path / "cache") + state
        assert "kestrel" not in inside.lower() and list((app.project / "tools").glob("lengths_*/run.json"))
        assert "SECRET-KESTREL" in (tmp_path / ".bohemian-wind" / "config.json").read_text(encoding="utf-8")
        assert "KESTREL" not in app.said()


def test_five_thousand_buildings_move_without_stutter(finished, chrome, tmp_path, record_property):
    folder = shutil.copytree(finished["demo-ridge"], tmp_path / "projects" / "many")
    r = random.Random(4)
    m_lon, m_lat = terrain.metres_per_degree(demo.LAT)
    rows = ["name,latitude,longitude"] + [f"B{i:04d},{demo.LAT + r.gauss(0, 2500) / m_lat:.6f},{demo.LON + r.gauss(0, 2500) / m_lon:.6f}" for i in range(5000)]
    (tmp_path / "homes.csv").write_text("\n".join(rows), encoding="utf-8")
    from bohemian_wind.project import Project
    Project.open(folder).attach("receptors", tmp_path / "homes.csv")
    with on_screen.Program(tmp_path, folder, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        drawn(page, "mod:land")
        assert page.evaluate("() => window.__map.data.layers.find(x => x.key === 'homes').points.length") >= 5000
        box = page.query_selector("#sitemap").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
        page.evaluate("() => { window.__f = []; let was = performance.now(); const step = t => { window.__f.push(t - was); was = t; window.__on = requestAnimationFrame(step); }; window.__on = requestAnimationFrame(step); }")
        page.mouse.move(x, y)
        page.mouse.down()
        for i in range(90):                                                                            # a slow circle, as a hand moves a map
            page.mouse.move(x + 90 * math.sin(i / 14), y + 70 * (math.cos(i / 14) - 1))
        page.mouse.up()
        page.mouse.wheel(0, -240)
        page.wait_for_timeout(700)
        frames = sorted(page.evaluate("() => { cancelAnimationFrame(window.__on); return window.__f.slice(2); }"))
        page.context.close()
    middle, nine, worst = frames[len(frames) // 2], frames[int(len(frames) * 0.95)], frames[-1]
    print(f"\n5,000 buildings: {len(frames)} frames, half of them within {middle:.1f} ms, 95 % within {nine:.1f} ms, the longest {worst:.0f} ms")
    record_property("frame_ms", {"median": middle, "p95": nine, "longest": worst})
    assert middle <= 34 and nine <= 60 and worst <= 250


def test_no_map_stays_empty_after_somebody_else_touched_the_project(finished, chrome, tmp_path):
    """QGIS or the command line writes the project while its window is open, or another window opens a second project: every page draws its map again."""
    from bohemian_wind.project import Project
    ridge, second = (shutil.copytree(finished["demo-ridge"], tmp_path / "projects" / n) for n in ("ridge", "second"))
    with on_screen.Program(tmp_path / "user", ridge, **CUT) as app:
        page = on_screen.page_of(chrome, app.url)
        page.evaluate(HOOK)
        drawn(page, "home")
        p = Project.open(ridge)                                                                        # another program
        p.s["environment"]["noise_limit_dba"] = 41.0
        p.save()
        page.evaluate("() => { window.__map = null; window.dispatchEvent(new Event('focus')); }")
        page.wait_for_function("() => window.__said.some(t => t.includes('changed by another program'))")
        for view in ("home", "sitemap", "layout"):
            assert drawn(page, view)["turbines"] == 10, view
        other = on_screen.page_of(chrome, app.url)                                                     # another window
        other.evaluate("""async f => { const h = { 'X-BW-Token': document.querySelector('meta[name=bw-token]').content, 'Content-Type': 'application/json', 'X-BW-Project': '' };
                          await fetch('/api/project', { method: 'POST', headers: h, body: JSON.stringify({ action: 'open', folder: f }) }); }""", str(second))
        page.bring_to_front()
        page.evaluate("() => window.dispatchEvent(new Event('focus'))")
        page.wait_for_selector("#other:not([hidden])")
        page.click("[data-other=mine]")
        page.wait_for_selector("#other", state="hidden")
        for view in ("sitemap", "home", "layout"):
            assert drawn(page, view)["turbines"] == 10, view
            assert page.evaluate("() => document.querySelector('#sitemap').contains(window.__map.el) && window.__map.el.clientHeight > 100"), view      # the one map of the project, in its place
        assert not page.faults
        other.context.close()
        page.context.close()


def test_the_place_under_the_pointer_and_the_ruler_agree_with_the_program(chrome, tmp_path):
    with on_screen.Program(tmp_path, None) as app:
        page = on_screen.page_of(chrome, app.url)
        for lat, lon in ((-1.2921, 36.8219), (10.45, 42.25), (24.52, 68.2), (-9.95, 147.76), (0.0001, 33.0), (-4.98, 35.999), (61.5, -149.9)):
            js, py = page.evaluate("q => window.BWMap.utm(q[0], q[1])", [lat, lon]), terrain.utm(lat, lon)
            assert js["zone"] == py["zone"] and js["south"] == (py["hemisphere"] == "S")
            assert abs(js["easting"] - py["easting"]) < 0.001 and abs(js["northing"] - py["northing"]) < 0.001
        m_lon, m_lat = terrain.metres_per_degree(-1.3)
        assert abs(page.evaluate("() => window.BWMap.metres([-1.3, 36.8], [-1.3, 36.9])") - 0.1 * m_lon) < 0.01
        assert abs(page.evaluate("() => window.BWMap.metres([-1.35, 36.8], [-1.25, 36.8])") - 0.1 * m_lat) < 0.01
        assert page.evaluate("() => [[0, 1], [1, 0], [0, -1]].map(d => Math.round(window.BWMap.bearing([0, 36], [d[1] * 0.01, 36 + d[0] * 0.01])))") == [0, 90, 180]
        page.context.close()
