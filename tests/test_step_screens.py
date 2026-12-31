"""The step screens: results first, a run bar that stays in view, settings folded once a step has run,
and a side rail that fits a short laptop window. The interface is plain JavaScript and CSS: these tests read them."""
from pathlib import Path
import re

STATIC = Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static"
JS = (STATIC / "app.js").read_text("utf-8")
CSS = (STATIC / "app.css").read_text("utf-8")


def test_every_step_screen_has_the_run_bar_then_the_settings_then_the_results():
    view = JS[JS.index("function viewStep"):JS.index("function renderMain")]
    assert view.index("runBar(key, st)") < view.index("settingsFold(key, st)") < view.index('id="results"')
    assert "runCard" not in JS and "run-card" not in JS          # the old button under the settings is gone
    assert ".cols" not in CSS and ".inputs" not in CSS           # and so is the narrow column of results


def test_the_run_bar_says_where_the_step_stands_and_stays_in_view():
    parts = JS[JS.index("function runBarParts"):JS.index("function runBar(")]
    for head in ("'Working'", "'Working on another calculation'", "'Waiting for an earlier calculation'", "'Out of date'", "'Up to date'", "'Not run yet'"):
        assert head in parts
    assert "st.why" in parts and "data-first" in parts           # the reason, and the earlier steps run first
    assert re.search(r"\.runbar \{[^}]*position: sticky;[^}]*top: 0;", CSS)
    assert 'role="status"' in JS                                 # a change of status is announced
    refresh = JS[JS.index("function refreshStatus"):JS.index("async function saveSettings")]
    assert "runBarParts(view, st)" in refresh and "settingsSummary(view)" in refresh   # updated in place on a change


def test_the_settings_are_open_until_the_step_has_run_and_the_users_choice_is_kept():
    fold = JS[JS.index("function settingsFold"):JS.index("function intakeCard")]
    assert "settingsOpen[key] ?? !st.result" in fold
    assert "details[data-fold] > summary" in JS and "settingsOpen[fold.parentElement.dataset.fold]" in JS
    summary = JS[JS.index("function settingsSummary"):JS.index("function settingsFold")]
    for key in ("'data'", "'longterm'", "'map'", "'layout'", "'environment'"):
        assert f"key === {key}" in summary                       # each step says in one line what it was run with


def test_everything_about_kept_layouts_stands_on_one_page():
    """The layout's own page keeps it under a name and says how its homes stand; all that compares, copies and moves kept layouts is under Scenarios."""
    page = JS[JS.index("function viewScenarios()"):JS.index("async function scenarioPreview")]
    for part in ("sideTable(R)", "twoLayouts(c)", "byMetres()", 'data-scn="new"', 'id="scn-keep"'):
        assert part in page, part
    layout = JS[JS.index("function afterLayout(st)"):JS.index("function stepStage(key, st)")]
    assert 'data-scn="keep"' in layout and 'data-run="environment"' in layout and "layoutsCard" not in JS


def test_the_rail_fits_a_laptop_at_125_percent():
    assert "@media (min-width: 761px) and (max-height: 780px)" in CSS
    short = CSS[CSS.index("@media (min-width: 761px) and (max-height: 545px)"):]
    assert ".mast li:not(.current) .label small { display: none; }" in short[:short.index("}\n}") + 3]


def test_print_leaves_out_the_controls():
    printed = CSS[CSS.index("@media print"):]
    assert ".runbar" in printed[:printed.index("}")] and "details.settings" in printed[:printed.index("}")]


def test_the_look_is_light_by_default_and_follows_the_computer_to_dark():
    root = CSS[CSS.index(":root {"):CSS.index("}", CSS.index(":root {"))]
    assert "color-scheme: light dark" in root and "--plane: #F5F5F7" in root        # doc 60: the Studio look, soft grey and white
    dark = CSS[CSS.index("@media (prefers-color-scheme: dark)"):]
    assert "--plane: #0A1210" in dark[:dark.index("}\n}")]
    assert "backdrop-filter" in CSS and '"Segoe UI"' in root                         # frosted bars; the computer's own typeface
    # the maps have a light version and a dark one: the dark one with the dark look, whether the computer or the switch chose it
    pic = JS[JS.index("function mapPic"):JS.index("function runBarParts")]
    assert "isDark()" in pic and "prefers-color-scheme: dark" in JS
    for key in ("r.map_print", "r.noise_map_print", "r.flicker_map_print"):
        assert key in JS
