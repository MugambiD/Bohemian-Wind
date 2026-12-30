"""The interactive site map: what it draws offline, and that a dragged turbine or a drawn boundary is saved and used.
Run: python -m pytest tests/test_sitemap.py -q"""
import json
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, mapdata, sitemap  # noqa: E402
from bohemian_wind.app import server  # noqa: E402
from bohemian_wind.terrain import metres_per_degree  # noqa: E402


def test_map_works_offline_and_a_dragged_turbine_is_saved_and_the_layout_rerun(tmp_path, monkeypatch):
    pytest.importorskip("py_wake")
    import urllib.request

    def no_network(*a, **k):
        raise AssertionError("the site map must not use the network")
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    layers = lambda d: {x["key"]: x for x in d["layers"]}      # noqa: E731
    d = sitemap.data(p)                                   # before any step: the terrain, the site's shapes, the land the rules leave, no turbines
    assert {"relief", "contours", "boundary", "homes", "land_left"} <= set(layers(d)) and not {"wind", "turbines"} & set(layers(d))
    assert layers(d)["land_left"]["note"] == "No turbine is placed on it yet."
    assert d["turbines"] == [] and d["bounds"][0][0] < d["bounds"][1][0]
    assert len(layers(d)["homes"]["points"]) == 40 and len(layers(d)["boundary"]["features"]) == 1
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    d = sitemap.data(p)
    assert {"relief", "wind", "turbines", "land_left"} <= set(layers(d)) and all((mapdata.scratch_home() / layers(d)[k]["file"]).stat().st_size > 2000 for k in ("relief", "wind"))
    assert d["point"]["label"] == "Met mast" and len(d["turbines"]) == 10
    before = p.result("layout")
    moved = [dict(t) for t in d["turbines"]]
    m_lon, m_lat = metres_per_degree(moved[2]["lat"])
    moved[2]["lon"] += 300.0 / m_lon                      # T03 dragged 300 m east
    assert sitemap.save_turbines(p, d["turbines"]) == {"moved": [], "added": [], "file": None}   # nothing moved or added: nothing saved
    saved = sitemap.save_turbines(p, moved)
    assert saved["moved"] == [{"id": moved[2]["id"], "moved_m": 300}] and p.s["layout"]["positions_file"] == saved["file"]
    assert p.status("layout") == "stale"
    p.run("layout", log=lambda m: None)
    after = p.result("layout")
    q0, q1 = before["positions"][2], after["positions"][2]
    assert q1["x"] - q0["x"] == pytest.approx(300.0, abs=2.0) and abs(q1["y"] - q0["y"]) < 2.0
    assert all(abs(a["x"] - b["x"]) < 1.0 for a, b in zip(before["positions"][:2], after["positions"][:2])) and after["p50_gwh"] != before["p50_gwh"]
    with pytest.raises(sitemap.SiteMapError, match="do not match"):
        sitemap.save_turbines(p, moved[:-1])
    # a boundary drawn on the map becomes the site boundary
    ring = [[demo.LAT - 0.03, demo.LON - 0.02], [demo.LAT - 0.03, demo.LON + 0.02], [demo.LAT + 0.03, demo.LON + 0.02], [demo.LAT + 0.03, demo.LON - 0.02]]
    got = sitemap.save_boundary(p, ring)
    assert got["corners"] == 4 and p.s["layout"]["boundary_file"] == got["file"] and len(p.features("boundary")) == 1
    gj = json.loads((p.folder / got["file"]).read_text(encoding="utf-8"))
    assert gj["features"][0]["geometry"]["coordinates"][0][0] == gj["features"][0]["geometry"]["coordinates"][0][-1]
    with pytest.raises(sitemap.SiteMapError, match="three corners"):
        sitemap.save_boundary(p, ring[:2])


def test_the_page_carries_the_map_library_from_this_computer_and_asks_no_other_server():
    static = Path(server.STATIC)
    page = (static / "index.html").read_text(encoding="utf-8")
    assert "/static/vendor/leaflet/leaflet.js" in page and "http" not in page.split("<body>")[0].replace("http-equiv", "")
    assert (static / "vendor" / "leaflet" / "leaflet.js").stat().st_size > 100_000 and "BSD 2-Clause" in (static / "vendor" / "leaflet" / "LICENSE").read_text()
    assert page.index("/static/map.js") < page.index("/static/app.js") and "https://" not in server.CSP            # one map for every page; the background comes through the program (test_map_background.py)
    notices = Path(__file__).resolve().parents[1] / "THIRD_PARTY_NOTICES.md"      # beside the tests in the source tree; not in an installed bundle
    assert not notices.is_file() or "Leaflet" in notices.read_text(encoding="utf-8")
