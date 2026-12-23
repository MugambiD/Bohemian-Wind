"""The adaptive workspace, first part: the design system (doc 60: the Studio look, teal on a soft grey plane, the
computer's own typeface, line icons, light and dark), the frame (top bar, panels, status line), the home screen with
its six tasks, the canvas with one selection across map, chart
and table, and the ways on when something is missing or a run does not finish.
The interface is plain JavaScript and CSS: these tests read them, and run the application's own code behind them.
Run: python -m pytest tests/test_workspace.py -q"""
import re
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, toolbox  # noqa: E402
from bohemian_wind.app import server  # noqa: E402
from bohemian_wind.project import STEPS, ProjectError  # noqa: E402

STATIC = Path(server.STATIC)
JS = (STATIC / "app.js").read_text("utf-8")
CSS = (STATIC / "app.css").read_text("utf-8")
PAGE = (STATIC / "index.html").read_text("utf-8")
quiet = lambda m: None  # noqa: E731


# ---------- the design system ----------

def _tokens(block: str) -> dict:
    return {k: v.strip() for k, v in re.findall(r"(--[a-z0-9-]+):\s*([^;]+);", block)}


def _light_dark() -> tuple:
    light = _tokens(CSS[CSS.index(":root {"):CSS.index("@media (prefers-color-scheme: dark)")])
    d = CSS[CSS.index("@media (prefers-color-scheme: dark)"):]
    return light, {**light, **_tokens(d[:d.index("}\n}")])}


def _luminance(hex_colour: str) -> float:
    r, g, b = (int(hex_colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    lin = lambda c: c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4  # noqa: E731
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def _contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def test_the_look_is_the_studio_look_with_a_teal_accent_in_light_and_in_dark():
    """Doc 60, A2: Studio's tokens exactly, light and dark; no navy top bar; the switch in the top bar can choose either."""
    light, dark = _light_dark()
    want = {"--plane": "#F5F5F7", "--surface": "#FFFFFF", "--ink": "#1D1D1F", "--muted": "#6E6E73", "--signal": "#007A74",
            "--good": "#0a7d0a", "--warning": "#B25E00", "--critical": "#C4302B", "--radius": "14px", "--rail": "230px"}
    assert {k: light[k] for k in want} == want and dark["--signal"] == "#34C77B" and dark["--plane"] == "#0A1210"
    assert "--navy" not in CSS and "#topbar {" in CSS and "background: var(--surface)" in CSS[CSS.index("#topbar {"):]
    assert ':root[data-theme="dark"]' in CSS and ':root:not([data-theme="light"])' in CSS and "applyTheme()" in JS


def test_text_and_controls_are_readable_in_both_looks():
    """WCAG 2.1: 4.5 to 1 for text, 3 to 1 for the marks a state is read from. Checked on every pair the screens use."""
    for name, t in zip(("light", "dark"), _light_dark()):
        text = [("--ink", "--plane"), ("--ink", "--surface"), ("--ink", "--raised"), ("--ink-2", "--plane"), ("--ink-2", "--surface"),
                ("--muted", "--plane"), ("--muted", "--surface"), ("--signal-ink", "--signal"), ("--teal-light", "--surface"),
                ("--teal-light", "--plane"), ("--ink-2", "--raised"), ("--muted", "--raised")]
        marks = [("--signal", "--surface"), ("--signal", "--plane"), ("--warning", "--surface"), ("--critical", "--surface"), ("--good", "--surface"),
                 ("--series-1", "--surface"), ("--series-2", "--surface"), ("--series-3", "--surface")]
        for pairs, least in ((text, 4.5), (marks, 3.0)):
            for fg, bg in pairs:
                assert t[fg].startswith("#") and t[bg].startswith("#"), (name, fg, bg)
                assert _contrast(t[fg], t[bg]) >= least, f"{name}: {fg} {t[fg]} on {bg} {t[bg]} is {_contrast(t[fg], t[bg]):.2f} to 1"


def test_the_typeface_is_the_computers_own():
    """Doc 60, A2: Studio's font stack, the computer's own typeface (Segoe UI on Windows); nothing fetched from outside."""
    root = CSS[CSS.index(":root {"):CSS.index("@media (prefers-color-scheme: dark)")]
    assert '"Segoe UI"' in root and "-apple-system" in root and "Inter" not in root and CSS.count("@font-face") == 0
    assert "http" not in CSS.replace("http-equiv", "")


def test_line_icons_take_the_place_of_emoji_and_stray_glyphs():
    assert not re.search("[\u2190-\u21ff\u2300-\u27bf\u2b00-\u2bff\U0001F000-\U0001FAFF]", JS)
    icons = JS[JS.index("const ICON = {"):JS.index("// ---------- small helpers ----------")]
    for name in ("explore", "measure", "flow", "farm", "impact", "compare", "undo", "out", "gear", "map", "chart", "table"):
        assert re.search(rf"\b{name}: '<svg viewBox=\"0 0 24 24\" fill=\"none\" stroke=\"currentColor\" stroke-width=\"1.75\"", icons), name
    assert "prefers-reduced-motion" in CSS


# ---------- the frame and the home screen ----------

def test_the_frame_has_a_top_bar_two_panels_that_fold_a_canvas_and_one_status_line():
    for part in ('id="topbar"', 'id="rail"', 'id="main"', 'id="inspector"', 'id="foot"', 'data-split="left"', 'data-split="right"'):
        assert part in PAGE
    top = JS[JS.index("function renderTop"):JS.index("function applyUI")]
    # doc 60, A3: the four workspaces are menus; all tools, the guided workflow, undo, saved, export, the panels, the look
    for part in ('data-top="ws:${w}"', 'data-go="toolbox"', "All modules", 'data-top="guide"', 'data-top="undo"', 'data-top="export"', 'data-top="left"',
                 'data-top="right"', 'data-top="theme"', 'data-top="settings"', "Saved"):
        assert part in top
    menus = JS[JS.index("function wsMenu("):JS.index("function placeMenu")]
    assert "MODS().filter(m => m.workspace === w)" in menus and 'data-ws="${w}"' in menus      # built from the one list of modules
    guide = JS[JS.index("function guidePanel"):JS.index("function renderInspector")]
    assert 'class="itabs"' in JS and 'data-act="run-workflow"' in guide and 'id="gw-pick"' in guide      # the workflow and its switch (doc 61)
    assert "const WSS = ['Explore', 'Measure', 'Design', 'Decide'];" in JS and tuple(toolbox.WORKSPACES) == ("Explore", "Measure", "Design", "Decide")
    assert "avatar" not in JS and "Sign in" not in JS                           # no accounts: a settings control, not a person
    foot = JS[JS.index("function renderFoot"):JS.index("function renderTop")]
    for part in ("Saved locally", "Offline", "Demo data", "Screening estimates", "Not for financing decisions", 'id="coords"', "Working:"):
        assert part in foot
    assert re.search(r"#app \{[^}]*grid-template-rows: var\(--top\) minmax\(0, 1fr\) var\(--foot\)", CSS)
    assert "localStorage.getItem('bw-ui')" in JS and "try {" in JS[JS.index("const UI = "):JS.index("const keepUI")]     # a failed store never stops the screen


def test_home_asks_one_question_and_each_of_the_six_tasks_reaches_something_that_exists():
    home = JS[JS.index("const TASKS = ["):JS.index("function viewWorkspace")]
    assert "What would you like to do today?" in home
    titles = re.findall(r"title: '([^']+)'", home)
    assert titles == ["Explore a site", "Analyse wind data", "Compare wind flow", "Design a wind farm", "Noise and flicker", "Compare scenarios"]      # doc 60, Part B
    tools = {t["key"] for t in toolbox.listing()}
    for go in re.findall(r"'tool:([a-z_]+)'", home):
        assert go in tools, go                                                  # a task never points at a tool that is not there
    from bohemian_wind.app.server import App
    for step in re.findall(r"step: '([a-z]+)'", home):
        assert step in STEPS or step in App.VIEWS, step                        # a step of the guided path, or a project screen (scenarios)
    for part in ('data-act="demo"', "modBoard()", "Or open any of the twelve modules", "Try a demonstration", 'data-panel="new"', 'data-panel="open"', 'data-act="resume"', "Recent projects"):
        assert part in home
    assert "No account" in home


def test_every_tool_stays_reachable_from_the_screen_the_command_line_and_the_assistant():
    from bohemian_wind import mcp
    keys = [t["key"] for t in toolbox.listing()]
    assert len(keys) == 30      # screening profiles joined the sixteen, then every model on this site (U5), the map correction (M9), then several sites, the battery and the cost of energy; then the eight for roads, earthworks, foundations, quantities, cables and the connection
    from bohemian_wind import modules
    assert {i["key"] for m in modules.listing() for i in m["items"] if i["kind"] == "tool"} == {f"tool:{k}" for k in keys}      # each is on its module's page, in its menu and in the left panel
    import json
    for name in ("list_tools", "list_modules", "list_models", "list_workflows"):
        assert json.loads(mcp.call(name, {})), name                            # a list cut short is no list: it must arrive whole
    assert {"list_tools", "run_tool", "list_models"} <= {t["name"] for t in mcp.TOOLS}
    assert toolbox.main(["list"]) == 0


# ---------- the canvas and the selection ----------

def test_the_canvas_shows_one_result_as_map_chart_or_table_with_one_selection():
    assert "const CANVAS = { map: ['map'], layout: ['map', 'chart', 'table'], environment: ['map', 'chart', 'table'] };" in JS
    body = JS[JS.index("function canvasBody"):JS.index("function canvasBlock")]
    assert "'turbine:' + p.id" in body and "'home:' + x.name" in body and "Wind at ${num(hub, 0)} m, m/s" in body      # a wind speed says its height
    block = JS[JS.index("function canvasBlock"):JS.index("function select(")]
    assert 'id="canvas-ev"' in block and "evidenceLine(evidenceFor(key))" in block          # label, run state and source once, above what they cover
    assert re.search(r"\.canvas-bar \{[^}]*position: sticky", CSS)
    sel = JS[JS.index("function applySelection"):JS.index("function renderMain")]
    assert "[data-sel]" in sel and "SM.markers" in sel and "SM.homes" in sel and "renderInspector()" in sel and "setView" in sel
    assert "m.on('click', () => select('turbine', t.id, 'map'));" in JS and "select('home', h.name, 'map')" in JS
    render = JS[JS.index("function renderMain"):JS.index("function render(")]
    assert "restoreDrafts()" in render and "applySelection('render')" in render            # drawn again, the screen keeps what was typed and chosen
    assert "SEL = null" not in JS[JS.index("const wsb = "):JS.index("const task = ")]       # a change of workspace does not clear the selection
    # the first press on the map does not move the page, or the click would miss the turbine
    assert "focus.call(el, { ...o, preventScroll: true })" in JS[JS.index("SM.map = L.map(el"):][:400]


def test_complete_describes_the_run_and_the_label_describes_the_model():
    ev = JS[JS.index("function runState"):JS.index("function renderFoot")]
    for word in ("'Running'", "'Not run'", "'Out of date'", "'Up to date'"):         # "Complete" became "Up to date" (doc 61)
        assert word in ev
    assert "it does not make the model validated" in JS and "never limits who may use it" in JS
    export = JS[JS.index("function exportItems"):JS.index("function renderInspector")]
    assert "stale: st.status !== 'done'" in export and "Out of date: run it again to export it." in export     # nothing out of date goes out


# ---------- what is missing, and a run that does not finish ----------

def test_the_screen_says_what_is_missing_and_how_to_go_on():
    for copy in ("Add a mast file to see wind speed and data quality.",
                 "We couldn’t read this file. Check the supported formats or choose another file.",
                 "Terrain is unavailable for this boundary. Terrain-dependent results are paused.",
                 "This run didn’t finish."):
        assert copy in JS, copy
    assert "no sound power data. Add it to calculate noise." in JS and "never counted as no homes over the level" in JS
    panel = JS[JS.index("const RECOVER = {"):JS.index("function viewHome")]
    for act in ('data-act="choose-data"', 'data-act="load-terrain"', 'data-act="review-noise"', 'data-go="tool:flicker"', 'data-act="retry"', 'data-act="dismiss-error"'):
        assert act in panel, act
    assert "Your last completed result is kept" in panel and "had ?" in panel             # the way back shows only when there is a result to go back to
    tool = JS[JS.index("function viewTool"):JS.index("function readToolForm")]
    assert 'data-act="tool-choose"' in tool and "Try demo data" in tool


def test_the_application_says_what_sort_of_trouble_stopped_a_run():
    from bohemian_wind import intake, terrain
    try:
        try:
            raise intake.IntakeError("No logger files were recognised here.")
        except intake.IntakeError as e:
            raise ProjectError(str(e)) from e
    except ProjectError as e:
        assert server.error_kind(e) == "import"
    try:
        try:
            raise terrain.TerrainError("Terrain tiles missing: N00E036.")
        except terrain.TerrainError as e:
            raise ProjectError(str(e)) from e
    except ProjectError as e:
        assert server.error_kind(e) == "terrain"
    assert server.error_kind(ProjectError("Sound power level is missing.")) == "noise_input"
    assert server.error_kind(ProjectError("Give the project a name.")) == "" and server.error_kind(ValueError("x")) == ""
    assert server.Job(["data"]).view()["kind"] == ""


def _wait(app, timeout=240):
    t0 = time.time()
    while app.busy():
        assert time.time() - t0 < timeout, "the run did not end"
        time.sleep(0.2)
    return next(iter(app.jobs.values()))


def test_a_failed_import_and_a_missing_input_leave_the_last_result_and_the_settings_in_place(tmp_path, monkeypatch):
    pytest.importorskip("py_wake")
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=quiet)
    app = server.App()
    app.set_project(p)
    assert "TOA5" in app.state()["app"]["formats"]                              # the formats the screen names beside a refused file
    before = dict(p.result("data"))
    folder = p.s["data"]["folder"]
    empty = tmp_path / "empty"
    empty.mkdir()
    (empty / "notes.txt").write_text("nothing to read")
    app.change(lambda q: q.update("data", {"folder": str(empty)}))
    app.start(["data"])
    job = _wait(app)
    assert job.status == "error" and job.kind == "import" and job.view()["kind"] == "import"
    assert p.result("data") == before                                           # the measurements read earlier are still there
    app.change(lambda q: q.update("data", {"folder": folder}))
    assert next(s for s in app.state()["project"]["steps"] if s["key"] == "data")["status"] == "done"    # put back: up to date, with no rerun
    noise = p.result("environment")["noise"]["over_limit"]
    app.change(lambda q: q.update("environment", {"sound_power_dba": None}))
    app.start(["environment"])
    job = _wait(app)
    assert job.status == "error" and job.kind == "noise_input"
    assert p.result("environment")["noise"]["over_limit"] == noise              # no zero put in the place of the missing result
    app.change(lambda q: q.update("environment", {"sound_power_dba": 105.0}))
    assert next(s for s in app.state()["project"]["steps"] if s["key"] == "environment")["status"] == "done"
    # the same trouble in a tool that runs on its own, with no project
    app.set_project(None)
    app.tool_run({"key": "mast", "values": {"data": str(empty)}})
    job = _wait(app)
    assert job.status == "error" and job.kind == "import"


def test_a_terrain_tile_of_the_users_own_is_taken_without_a_download(tmp_path, monkeypatch):
    import urllib.request

    def no_network(*a, **k):
        raise AssertionError("loading a local terrain tile must not use the network")
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    app = server.App()
    app.set_project(p)
    tile = tmp_path / "n05e035.hgt"
    np.full((1201, 1201), 1500, dtype=">i2").tofile(tile)
    got = app.terrain_action({"path": str(tile)})
    assert got["tile"] == "N05E035" and (p.folder / "terrain" / "tiles" / "N05E035.hgt").stat().st_size == tile.stat().st_size
    with pytest.raises(ProjectError, match="named like N00E036.hgt"):
        app.terrain_action({"path": str(tmp_path / "terrain.tif")})
    bad = tmp_path / "N06E035.hgt"
    bad.write_bytes(b"not a tile")
    with pytest.raises(ProjectError, match="not an SRTM .hgt tile"):
        app.terrain_action({"path": str(bad)})
    with pytest.raises(ProjectError, match="Not found"):
        app.terrain_action({"path": str(tmp_path / "N07E035.hgt")})


def test_undo_sends_back_the_settings_as_they_stood():
    save = JS[JS.index("function before(section, values)"):JS.index("document.addEventListener('click'")]
    assert "UNDO.push({ folder: S.project.folder, section, values: was })" in save and "JSON.stringify(was) !== JSON.stringify(values)" in save
    assert "u.folder !== S.project.folder" in save                              # never into another project
    assert "saveSettings(u.section, u.values, true, true)" in save
