"""Thirteen small points of a test on a real project (30 December 2026): words that told one thing in three ways, a card that was a
moment behind, a line to wait in, a log that buried its real errors."""
import io
import os
import re
import shutil
import socket
import struct
import threading
import time
from contextlib import redirect_stderr
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from bohemian_wind import climate, demo, land, longterm, toolbox
from bohemian_wind.app import server
from bohemian_wind.environment import buildings
from bohemian_wind.folders import safe_name
from bohemian_wind.longterm import evidence
from bohemian_wind.project import Project, ProjectError
from bohemian_wind.toolbox import parcels
from bohemian_wind.turbines import generic, library, series

quiet = lambda *a: None  # noqa: E731


@pytest.fixture(scope="module")
def ridge(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("ridge") / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False, "n_turbines": 4})
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=quiet)
    return p


# ---------- L1: the length of a record ----------

def test_the_length_of_a_record_is_told_in_one_measure(ridge):
    period = ["2019-01-18 00:00:00", "2019-11-30 23:50:00"]
    assert climate.length_words(period, 10) == "10.4 months, 10 of them with at least 70 % valid data"
    assert climate.length_words(["2019-01-01", "2022-07-02"], 41) == "3.5 years, 41 calendar months of it with at least 70 % valid data"
    r = ridge.result("data")
    said = climate.length_words(r["period"])
    tile = next(t for t in toolbox.run("mast", {"data": ridge.s["data"]["folder"] if Path(ridge.s["data"]["folder"]).is_absolute() else str(ridge.folder / ridge.s["data"]["folder"])},
                                       out=ridge.folder / "mast tool", log=quiet)["result"]["tiles"] if t["k"] == "Period")
    assert tile["v"] == said and f"{r['months_usable']} calendar months" in tile["s"] and re.fullmatch(r"\d+\.\d (months|years)", said)


# ---------- L2: a second reference that was given ----------

def test_a_second_reference_is_not_advised_once_it_was_given():
    mast = [7.0, 7.6, 8.1, 8.4, 7.9, 7.1, 6.4, 6.0, 6.2, 6.5, 6.8, 7.2]
    first = pd.Period("2020-01", "M")
    clim = {"height_m": 80.0, "monthly": {str(first + i): {"mean": v, "share": 0.98} for i, v in enumerate(mast)}}
    months = pd.period_range(first - 120, periods=180, freq="M")
    loose = pd.Series([7.0 + 0.4 * np.sin(p.month) + (0.3 * mast[p.month - 1] - 2.1) for p in months], index=months)
    close = pd.Series([0.9 * mast[p.month - 1] for p in months], index=months)
    for other, wanted in ((None, "Try a second reference"), (loose * 1.02, "a third reanalysis"), (close, "let the closer one be carried")):
        res = longterm.correct(clim, loose)
        if other is not None:
            res["second"] = longterm.second_reference(clim, other, res, "ERA5")
        res = longterm.weak_reference(res, 0.8)
        g = " ".join(evidence.gather(res, clim, loose)["guidance"])
        assert wanted in g and (other is None) == ("Try a second reference" in g) and (other is None) == ("can be given as the second reference" in " ".join(res["cautions"]))
    beside = evidence.gather(longterm.weak_reference(longterm.correct(clim, loose), 0.8), clim, loose, beside=True)
    assert not any("second reference" in x for x in beside["guidance"])


# ---------- L3: the temperature that a mast measured ----------

def test_the_turbine_tools_find_the_air_temperature_under_every_loggers_name(tmp_path):
    t = pd.date_range("2025-01-01", periods=300, freq="10min")
    for name in ("TA2_T_77_m", "Ch15_T_77_m", "temp_5m", "T_10m"):
        pd.DataFrame({"ws_80m": 7.0, name: 21.5}, index=t).rename_axis("Timestamp").to_csv(tmp_path / f"{name}.csv")
        r = series.read(tmp_path / f"{name}.csv")
        assert r.temp is not None and r.temp.mean() == pytest.approx(21.5), name


# ---------- L4: how a count of homes comes about ----------

def test_a_count_of_homes_says_where_it_comes_from(ridge):
    o = {"yours": 0, "fetched": 945, "baseline": 573, "in_baseline": 567, "inside": 1043, "outside": 475}
    assert buildings.counted(o) == "945 from the open data and 573 of the site baseline. The other 567 buildings fetched lie in the study area of the baseline, which counts alone there"
    assert buildings.counted({"yours": 0, "fetched": 1512}) == "" == buildings.counted(None)
    env = ridge.result("environment")
    assert env["receptor_origin"]["inside"] == env["noise"]["n_receptors"]


# ---------- L5: three lengths of road ----------

def test_every_length_of_road_says_what_it_is(tmp_path):
    roads = toolbox.run("access_roads", {}, out=tmp_path / "r", example=True, log=quiet)["result"]
    bill = toolbox.run("civil_quantities", {"redraws": 0}, out=tmp_path / "q", example=True, log=quiet)["result"]
    assert "with the stretch on each pad" in roads["tiles"][0]["s"] and "without the stretch on each pad" in bill["tiles"][0]["s"]
    from bohemian_wind.toolbox import layout_search
    assert "links the turbines with each other" in layout_search.NOTE_LINKS


# ---------- L6: a parcel whose status is unknown ----------

def test_unknown_is_a_status_and_no_word_to_explain():
    def said(*words):
        L = SimpleNamespace(parcels=[SimpleNamespace(id=str(i), status=land.status_of(w), status_said=w, owner_given=True) for i, w in enumerate(words)], overlaps=lambda: [], gaps=lambda: [])
        return " ".join(parcels.record_cautions(L, None))
    assert said("unknown", "Unknown", "not known", "n/a", "?", "signed") == ""
    assert "'imetiwa saini'" in said("unknown", "imetiwa saini") and "'unknown'" not in said("unknown", "imetiwa saini")


# ---------- L7: a folder for a new project ----------

def test_a_new_project_gets_a_folder_of_its_own_name(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "projects_home", lambda: tmp_path / "home")
    into = tmp_path / "Work"
    into.mkdir()
    (into / "notes.txt").write_text("mine", encoding="utf-8")
    go = server.App.folder_for
    assert go("Long Hill, Kenya", str(into)) == {"folder": str(into / "Long Hill, Kenya"), "there": False}
    assert go("Long Hill")["folder"] == str(tmp_path / "home" / "Long Hill")
    (into / "Hill").mkdir()
    assert go("hill", str(into / "Hill"))["folder"] == str(into / "Hill")              # an empty folder of that very name is the project's own
    (into / "Hill" / "data.csv").write_text("x", encoding="utf-8")
    assert go("Hill", str(into / "Hill"))["folder"] == str(into / "Hill" / "Hill")     # with something in it, it is a folder to save in
    app = server.App()
    app.project_action({"action": "new", "name": "Long Hill, Kenya", "into": str(into)})
    assert app.project.folder == into / "Long Hill, Kenya" and (into / "Long Hill, Kenya" / "project.json").is_file() and not (into / "project.json").exists()
    assert go("Long Hill, Kenya", str(into))["there"]
    with pytest.raises(ProjectError, match="is a project itself"):
        go("Another", str(into / "Long Hill, Kenya"))
    with pytest.raises(ProjectError, match="whole path"):
        go("Another", "Work")
    assert [safe_name(n) for n in ("a/b:c", "  ", "con", "Ngong – “Hills”.", "x" * 300)] == ["a_b_c", "project", "_con", "Ngong – “Hills”", "x" * 120]


# ---------- L9 and L10: turbines ----------

def test_the_library_counts_the_turbine_it_has_just_taken_in(tmp_path):
    r = toolbox.run("turbine_library", {"library": str(tmp_path / "lib"), "turbine": "reference:iea-3.4-130", "keep": True}, out=tmp_path / "o", log=quiet)["result"]
    assert r["tiles"][0] == {"k": "Your own", "v": "1", "s": "turbines"} and len(library.entries(folder=tmp_path / "lib", reference=False)) == 1
    assert any("was copied into your library" in n for n in r["notes"])


def test_the_sizes_of_the_layout_stand_beside_other_turbines(tmp_path):
    pytest.importorskip("py_wake")
    a = {"turbines": "4.5 MW, 163 m rotor; reference:iea-3.4-130", "hub_m": "120", "mean_ws": 7.5, "air_density_site": 1.1}
    r = toolbox.run("turbine_compare", a, out=tmp_path / "o", log=quiet)["result"]
    own, other = r["data"]["turbines"]
    assert own["name"] == "Generic 4.5 MW / 163 m" and other["ref"] == "reference:iea-3.4-130" and any("no maker's figure" in n for n in r["notes"])
    from bohemian_wind.energy.turbine import PRESETS, generic_model
    t = generic.turbine(PRESETS["4.5 MW, 163 m rotor"], 120, 1.1, 0.12)
    v = np.array([5.0, 8.0, 11.0, 20.0])
    assert np.interp(v, *t.mode().tables[0].arrays()[:2]) == pytest.approx(np.asarray(generic_model(PRESETS["4.5 MW, 163 m rotor"], 1.1, 0.12).power(v)) / 1000.0, rel=2e-3)      # the layout's own curve
    with pytest.raises(toolbox.ToolError, match="sizes that Layout and energy offers can be named too: 3.4 MW"):
        toolbox.run("turbine_compare", {**a, "turbines": "4.5 MW - 163"}, out=tmp_path / "x", log=quiet)


# ---------- L12: connections that end ----------

def test_a_window_that_goes_away_writes_nothing_into_the_log(tmp_path):
    said = io.StringIO()
    with redirect_stderr(said):
        s, app, url = server.serve(port=0, open_browser=False, quiet=True)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        port = s.server_address[1]
        ask = f"GET /static/app.js HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n".encode()
        for request in (ask, ask, b"GET /static/app", b""):
            with socket.create_connection(("127.0.0.1", port), timeout=5) as c:
                c.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if os.name == "nt" else "ii", 1, 0))      # closed without a word, as a window does
                c.sendall(request)
        time.sleep(0.8)
        with socket.create_connection(("127.0.0.1", port), timeout=5) as c:                      # and the program answers the next one
            c.sendall(ask.replace(b"HTTP/1.1", b"HTTP/1.0"))
            assert c.recv(200).split()[1] == b"200"

        class Broken(server.Handler):
            def do_GET(self):
                raise RuntimeError("a real fault")
        s.RequestHandlerClass = Broken
        with socket.create_connection(("127.0.0.1", port), timeout=5) as c:
            c.sendall(ask)
            c.recv(10)
        time.sleep(0.3)
        s.shutdown()
        s.server_close()
    assert "Connection" not in said.getvalue() and "a real fault" in said.getvalue()


# ---------- L13: tables across pages ----------

def test_no_page_begins_or_ends_with_one_row_of_a_table(tmp_path):
    docx = pytest.importorskip("docx")
    from bohemian_wind.reports.kit import Report
    r = Report("A report", "Example", "X-1", ["One line"], pd.Timestamp("2026-12-30"))
    r.table(["A", "B"], [[i, i] for i in range(40)], caption="Many rows")
    r.p("What stands above a table without a caption")
    r.kv([("a", "1"), ("b", "2"), ("c", "3")], caption=None)
    r.table(["A"], [["only one"]], caption="One row")
    d = docx.Document(str(r.save(tmp_path / "r.docx")))
    keeps = lambda row: all(p.paragraph_format.keep_with_next for c in row.cells for p in c.paragraphs)      # noqa: E731
    many, few, one = d.tables[-3:]
    assert [i for i, row in enumerate(many.rows) if keeps(row)] == [0, 1, 39] and [keeps(row) for row in few.rows] == [True, True, False] and [keeps(row) for row in one.rows] == [True, False]
    above = next(p for p in d.paragraphs if p.text.startswith("What stands above"))
    assert above.paragraph_format.keep_with_next


# ---------- the small findings of the trial two days before ----------

def test_the_log_of_a_layout_counts_a_confidential_entry_and_does_not_call_it_more(tmp_path):
    from bohemian_wind import register
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"refine": False, "n_turbines": 3})
    for s in ("data", "longterm", "map"):
        p.run(s, log=quiet)
    s = p.site()
    said = []
    e = {"lat": s["lat"] + 0.03, "lon": s["lon"], "limit": "no_turbine", "form": "distance", "value": 300, "set_by": "authority", "office": "Office (invented)", "domain": "02"}
    register.put(p, {**e, "name": "Shrine", "confidential": "area"})
    p.run("layout", log=said.append)
    assert any("1 restriction of the register kept, not named here." in x for x in said) and not any("Shrine" in x or "and 1 more" in x for x in said)
    register.put(p, {**e, "name": "Well", "lon": s["lon"] + 0.02})
    said.clear()
    p.run("layout", log=said.append)
    assert any("2 restrictions of the register kept: 300 m from Well; 1 confidential, not named here." in x for x in said)


def test_the_code_of_an_area_never_lies_on_a_turbine():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    from bohemian_wind.environment import baseline_picture
    fig = plt.figure(figsize=(6, 5), dpi=120)
    ax = fig.add_axes([0.1, 0.1, 0.8, 0.8])
    ax.set_xlim(0, 10), ax.set_ylim(0, 10), ax.set_aspect("equal")
    a, codes, names = np.linspace(0, 2 * np.pi, 60), [], []
    for i, (x, y, r) in enumerate(((3, 3, 1.0), (6, 6, 0.1))):
        x, y = x + r * np.cos(a), y + r * np.sin(a)
        codes.append((ax.annotate(f"A{i + 1}", (x.max(), y.mean()), xytext=(4, 0), textcoords="offset points", ha="left", va="center", fontsize=7.6), x, y))
    for n, x in (("T1", 6.35), ("T2", 5.6)):
        names.append(ax.annotate(n, (x, 5.8), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=6.4))
    baseline_picture._clear_of_the_names(fig, ax, codes, names)                          # noqa: SLF001
    box = [t.get_window_extent() for t, *_ in codes]
    assert not any(b.overlaps(n.get_window_extent()) for b in box for n in names) and codes[0][0].xy == pytest.approx((3.0, 3.0), abs=0.01)
    plt.close(fig)


# ---------- in the browser: L1, L7, L8 and L11 ----------

@pytest.mark.screen
def test_on_the_page(ridge, tmp_path):
    import on_screen
    shutil.copytree(ridge.folder, tmp_path / "Demo Ridge")
    p = Project.open(tmp_path / "Demo Ridge")
    shutil.copytree(p.folder / "data", tmp_path / "Second mast")
    with on_screen.Program(tmp_path / "user", p.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        # L1: the page of the mast tells the length as the reports do
        on_screen.go(page, "data")
        want = climate.length_words(p.result("data")["period"])
        page.wait_for_function("w => document.querySelector('main').innerText.replace(/\\s+/g, ' ').includes(w)", arg=want, timeout=20_000)
        # L8: a second report waits in line, and both are written
        page.evaluate("""() => { const own = window.fetch; window.fetch = async (u, o) => { if (String(u).includes('/api/report') && !String(u).includes('reports') && o && o.method === 'POST') await new Promise(r => setTimeout(r, 1500)); return own(u, o); }; window.open = () => null; }""")
        on_screen.go(page, "reports")
        page.wait_for_selector("[data-rep='measurements']")
        page.click("[data-rep='measurements']")
        page.click("[data-rep='decision']")
        page.click("[data-rep='scenarios']")
        page.wait_for_function("() => document.querySelector(\"[data-rep='decision']\").innerText.startsWith('In line')")
        assert page.inner_text("[data-rep='measurements']") == "Writing ..."
        page.click("[data-rep='scenarios']")                                             # a second click takes it off the line
        page.wait_for_function("() => document.querySelector(\"[data-rep='scenarios']\").innerText === 'Create'")
        page.wait_for_function("() => [...document.querySelectorAll('[data-rep]')].every(b => b.innerText === 'Create')", timeout=120_000)
        rows = {r["key"]: r["files"] for r in run.ask("reports")["reports"]}
        assert rows["measurements"] and rows["decision"] and not page.faults
        # a calculation started meanwhile: the line waits for it, and nothing is lost
        assert not rows["scenarios"]
        page.click("[data-rep='measurements']")
        page.click("[data-rep='scenarios']")
        page.wait_for_function("() => document.querySelector(\"[data-rep='scenarios']\").innerText.startsWith('In line')")
        page.evaluate("() => { window.__b = document.createElement('button'); window.__b.dataset.run = 'environment'; document.querySelector('main').append(window.__b); window.__b.click(); }")
        for _ in range(240):
            if next(r["files"] for r in run.ask("reports")["reports"] if r["key"] == "scenarios"):
                break
            time.sleep(0.5)
        assert next(r["files"] for r in run.ask("reports")["reports"] if r["key"] == "scenarios") and not page.faults
        # L11: a form filled from the project follows it to another data folder; what was typed stays
        on_screen.go(page, "tool:sensor_health")
        page.wait_for_function("() => (document.querySelector('[data-tp=\"data\"]') || {}).value", timeout=20_000)
        first = page.input_value("[data-tp='data']")
        on_screen.go(page, "tool:instrument_watch")
        page.wait_for_function("() => (document.querySelector('[data-tp=\"data\"]') || {}).value", timeout=20_000)
        page.fill("[data-tp='data']", str(tmp_path / "typed by hand"))
        page.press("[data-tp='data']", "Tab")
        run.ask("settings", {"section": "data", "values": {"folder": str(tmp_path / "Second mast")}})
        page.reload()
        on_screen.go(page, "tool:sensor_health")
        page.wait_for_function("f => ((document.querySelector('[data-tp=\"data\"]') || {}).value || '').endsWith(f)", arg="Second mast", timeout=20_000)
        assert not first.endswith("Second mast")
        # a ticked box is told as "yes", and "Confidential" stands beside the name of a restriction
        page.evaluate("async () => {}")
        on_screen.go(page, "tool:turbine_library")
        page.fill("[data-tp='turbine']", "reference:iea-3.4-130")
        page.check("[data-tp='keep']")
        page.click("[data-act='tool-run']")
        page.wait_for_function("() => (document.querySelector('.sf-sum') || {innerText: ''}).innerText.includes('Copy the reference turbine into my library: yes')", timeout=60_000)
        # L7: the form says where the new project goes
        run.ask("project", {"action": "close"})
        page.reload()
        page.click("[data-act='start-panel'][data-panel='open']")
        page.fill("#op-folder", "an earlier folder")
        page.click("[data-act='start-panel'][data-panel='new']")
        page.click("[data-act='start-panel'][data-panel='open']")
        page.keyboard.type("x")                                                          # what stood there is replaced, not added to
        assert page.input_value("#op-folder") == "x"
        page.click("[data-act='start-panel'][data-panel='new']")
        page.fill("#np-folder", str(tmp_path / "Second mast"))
        page.fill("#np-name", "Long Hill, Kenya")
        page.wait_for_function("f => document.querySelector('#np-goes').textContent.endsWith(f)", arg=str(Path("Second mast") / "Long Hill, Kenya"), timeout=10_000)
        page.click("[data-act='new']")
        page.wait_for_function("() => !document.querySelector('#np-name')")
        assert (tmp_path / "Second mast" / "Long Hill, Kenya" / "project.json").is_file() and not page.faults
