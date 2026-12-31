"""One door for models (31 December 2026): a model of wind flow, wakes, long-term correction, noise, or one that learns, is added as one new
file and appears on the screen, on the command line, for the assistant and in the reports, with nothing else changed.

The five models of tests/invented_models are invented and stay here. Every copy of the program that knows them is a process of its own, as a
user starts it, so that no other test meets them.
Run: python -m pytest tests/test_one_door_for_models.py -q"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from bohemian_wind import definitions, models, toolbox

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
FIVE = {("flow", "invented_flow"): "Invented flow model (tests)", ("wake", "invented_wake"): "Invented wake model (tests)", ("longterm", "invented_longterm"): "Invented long-term method (tests)",
        ("noise", "invented_noise"): "Invented noise method (tests)", ("ai", "invented_learned"): "Invented learned method (tests)"}
CHOICES = {("flow_compare", "a"): ("invented_flow",), ("flow_compare", "b"): ("invented_flow",), ("wake_compare", "first"): ("invented_wake",), ("wake_compare", "second"): ("invented_wake",),
           ("mcp_compare", "method"): ("invented_longterm", "invented_learned"), ("noise_bands", "method"): ("invented_noise",), ("noise_receptors", "method"): ("invented_noise",),
           ("gap_filling", "method"): ("invented_learned",)}


def program(models_in, *args, code: str = "", timeout: float = 600):
    """Another copy of the program, with these folders of models: a command of it, or a few lines that use it."""
    env = {**os.environ, "PYTHONPATH": str(REPO), models.OUTSIDE: os.pathsep.join(str(x) for x in np.atleast_1d(models_in)) if models_in is not None else ""}
    return subprocess.run([sys.executable, *(["-c", code] if code else ["-m", "bohemian_wind"]), *map(str, args)], cwd=REPO, env=env, capture_output=True, text=True, encoding="utf-8", timeout=timeout)


def answer(r) -> dict:
    assert r.returncode == 0, r.stderr[-3000:]
    return json.loads(r.stdout[r.stdout.index("\x01") + 1:] if "\x01" in r.stdout else r.stdout)


@pytest.fixture(scope="module")
def folder(tmp_path_factory) -> Path:
    return Path(shutil.copytree(HERE / "invented_models", tmp_path_factory.mktemp("models") / "of mine", ignore=shutil.ignore_patterns("__pycache__")))


WORK = r"""
import json, sys
from datetime import date
from pathlib import Path
from bohemian_wind import assumptions, demo, layouts, models, provenance, reporting, standing, toolbox, workflows
from bohemian_wind import mcp as assistant
from bohemian_wind.project import Project
quiet = lambda *a: None
p = demo.create(Path(sys.argv[1]), today=date(2026, 11, 18))
p.update("layout", {"refine": False, "n_turbines": 5})
for s in ("data", "longterm", "map", "layout", "environment"):
    p.run(s, log=quiet)
before = {"p50": p.result("layout")["p50_gwh"], "wake": p.result("layout")["wake_loss_pct"]}
p.update("map", {"engine": "invented_flow"}); p.update("layout", {"wake": "invented_wake"})
for s in ("map", "layout", "environment"):
    p.run(s, log=quiet)
lay = p.result("layout")
out = {"before": before, "after": {"p50": lay["p50_gwh"], "wake": lay["wake_loss_pct"], "name": lay["wake_model_name"], "engine": lay["engine"], "cautions": lay["warnings"], "checks": sorted(lay["wake_checks"])},
       "map_cautions": p.result("map")["warnings"], "state": {s: p.status(s) for s in ("map", "layout", "environment")}, "p50_hours": sum(1 for _ in open(p.folder / "layout" / "hourly_output_typical_year.csv")) if (p.folder / "layout" / "hourly_output_typical_year.csv").is_file() else 0}
rows = []
for tool, more in (("noise_bands", {"method": "invented_noise", "map": False}), ("gap_filling", {"method": "invented_learned"}), ("mcp_compare", {"method": "invented_longterm"}), ("wake_compare", {})):
    given = {**workflows.prefill(p, tool), **more}
    rec = json.loads(assistant.call("run_tool", {"tool": tool, "inputs": given, "out": str(p.folder / "tools" / f"{tool}_20261231-120000")}))
    rows.append({"tool": tool, "models": rec["models"], "headline": rec["result"]["headline"], "cautions": rec["result"]["cautions"], "stands": standing.Now(p).why(standing.runs(p, tool)[0][1])})
out["tools"] = rows
out["used"] = assumptions.models_used(p)
out["reports"] = {k: reporting.create(p, k, log=quiet)["files"] for k in ("wind_resource", "layout_energy", "full")}
out["list_models"] = json.loads(assistant.call("list_models", {}))["models"]
out["choices"] = {t: json.loads(assistant.call("list_tools", {"tool": t}))["tools"][0]["params"] for t in ("mcp_compare", "noise_bands", "wake_compare")}
print("\x01" + json.dumps(out, default=str))
"""


@pytest.fixture(scope="module")
def site(folder, tmp_path_factory) -> tuple:
    """(the folder of an invented project whose wind map, wakes and tools were worked out with the invented models, what came out)."""
    home = tmp_path_factory.mktemp("door") / "Demo Ridge"
    return home, answer(program(folder, home, code=WORK))


def words_of(docx: Path) -> str:
    from docx import Document
    d = Document(str(docx))
    return "\n".join([q.text for q in d.paragraphs] + [c.text for t in d.tables for r in t.rows for c in r.cells])


def test_the_program_comes_without_any():
    """No real model comes in now: the folder is empty, and every list is as it was."""
    assert [f.name for f in models.FOLDER.glob("*.py")] == ["__init__.py"]
    assert not models.added() and not models.refused()
    assert not any(k.startswith("invented") for f in models.FAMILIES for k in models.keys(f))
    held = json.loads((REPO / "bohemian_wind" / "toolbox" / "tools.json").read_text(encoding="utf-8"))
    assert "invented_" not in json.dumps(held)
    assert {(t["key"], p["key"]) for t in held for p in t["params"] if p.get("models")} == set(CHOICES)       # and every choice of a model is open to one that is added
    assert not definitions.unexplained(toolbox.listing())


def test_one_file_is_one_model_more(folder):
    plain, more = (answer(program(x, "models", "--json")) for x in (None, folder))
    new = {(m["family"], m["key"]): m for m in more if m["file"]}
    assert {k: m["name"] for k, m in new.items()} == FIVE
    assert [m for m in more if not m["file"]] == plain                                                      # the others are what they were, their defaults too
    for m in new.values():
        assert m["label"] == "Experimental" and not m["default"] and not m["bundled"] and m["available"]
        assert m["version"].startswith("1 (file ") and (folder / m["file"]).is_file()                       # which state of the file made a result
    said = program(folder, "models").stdout
    assert all(f"{n} (added with " in said for n in FIVE.values())


def test_on_the_command_line(folder, tmp_path):
    for (tool, p), keys in CHOICES.items():
        d = answer(program(folder, "tool", "describe", tool, "--json"))
        q = next(x for x in d["params"] if x["key"] == p)
        assert set(keys) <= set(q["choices"]) and all("(tests)" in q["words"][k] for k in keys), (tool, p)
    r = program(folder, "tool", "run", "noise_bands", "--example", "--method", "invented_noise", "--map", "no", "--out", tmp_path / "noise")
    assert r.returncode == 0, r.stderr
    assert "by the Invented noise method (tests)" in r.stdout and "CHECK: Invented noise method (tests) is listed as Experimental" in r.stdout
    kept = json.loads((tmp_path / "noise" / "run.json").read_text(encoding="utf-8"))
    assert kept["models"]["noise:invented_noise"].startswith("1 (file ")
    # spreading and 3 dB a kilometre, summed over the turbines, worked out here a second time
    loudest = kept["result"]["data"]["homes"][0]
    assert loudest["level_dba"] == pytest.approx(kept["result"]["data"]["by_method_at_the_loudest"]["invented_noise"])
    r = program(folder, "tool", "run", "noise_bands", "--example", "--method", "invented_noise", "--hills", "thin edges", "--out", tmp_path / "hills")
    assert r.returncode != 0 and "works hills, valleys and the correction C0 out in its own way" in r.stdout + r.stderr
    r = program(None, "tool", "run", "noise_bands", "--example", "--method", "invented_noise", "--out", tmp_path / "none")
    assert r.returncode != 0 and "must be one of" in r.stdout + r.stderr                                    # without the file nobody knows it


def test_a_project_is_worked_out_with_them(site):
    _, got = site
    a, b = got["after"], got["before"]
    assert a["engine"] == "invented_flow" and a["name"] == FIVE["wake", "invented_wake"]
    assert a["p50"] != b["p50"] and 0 < a["wake"] < 20
    assert a["checks"] == sorted(k for k in ("jensen075", "niayifar", "turbopark"))                         # the program's own stand beside it, to compare
    assert any(c.startswith("Invented wake model (tests) is listed as Experimental") for c in a["cautions"])
    assert any(c.startswith("Invented flow model (tests) is listed as Experimental") for c in got["map_cautions"])
    assert got["p50_hours"] == 8761 and set(got["state"].values()) == {"done"}                              # its hours of a typical year too
    for t in got["tools"]:
        assert not t["stands"], t
    of = {t["tool"]: t for t in got["tools"]}
    assert "Invented noise method (tests)" in of["noise_bands"]["headline"]
    assert set(of["mcp_compare"]["models"]) >= {"longterm:invented_longterm", "longterm:linear"} and "wake:invented_wake" in of["wake_compare"]["models"]
    assert "ai:invented_learned" in of["gap_filling"]["models"]


def test_the_assistant_knows_them(site):
    _, got = site
    assert {(m["family"], m["key"]): m["name"] for m in got["list_models"] if m.get("file")} == FIVE
    for t, params in got["choices"].items():
        for (tool, p), keys in CHOICES.items():
            if tool == t:
                assert set(keys) <= set(next(q for q in params if q["key"] == p)["choices"]), (t, p)


def test_the_reports_name_every_one(site):
    home, got = site
    used = {(m["family"], m["key"]): m for m in got["used"]}
    assert set(FIVE) <= set(used)
    assert all(used[k]["label"] == "Experimental" and used[k]["review"] == "none on record" for k in FIVE)
    wind, energy = (words_of(home / next(f for f in got["reports"][k] if f.endswith(".docx"))) for k in ("wind_resource", "layout_energy"))
    page = (home / got["reports"]["full"][0]).read_text(encoding="utf-8")
    assert FIVE["longterm", "invented_longterm"] in wind and FIVE["ai", "invented_learned"] in wind
    assert "is carried over the terrain with Invented flow model (tests)" in energy and energy.count(FIVE["wake", "invented_wake"]) >= 2
    for name in FIVE.values():
        assert f"<td>{name}</td><td>Experimental</td><td>none on record</td>" in page, name


AGAIN = r"""
import json, sys
from bohemian_wind import standing
from bohemian_wind.project import Project
p = Project.open(sys.argv[1])
now = standing.Now(p)
print("\x01" + json.dumps({"steps": {s: [p.status(s), p.stale_reason(s)] for s in ("map", "layout", "environment")}, "tools": {t: now.why(standing.runs(p, t)[0][1]) for t in ("noise_bands", "gap_filling", "mcp_compare")},
                          "results": p.result("layout")["p50_gwh"]}))
"""


def test_a_result_is_as_old_as_the_file_of_its_model(site, folder, tmp_path):
    """A model whose file was changed is another model: what the earlier one gave is out of date, with the reason, and it stays readable."""
    home, got = site
    mine = shutil.copytree(folder, tmp_path / "mine")
    same = answer(program(mine, home, code=AGAIN))
    assert {v[0] for v in same["steps"].values()} == {"done"} and not any(same["tools"].values())           # another folder, the same files: the same models
    f = mine / "wake_in_line.py"
    f.write_text(f.read_text(encoding="utf-8").replace("0.94 **", "0.90 **"), encoding="utf-8")
    f = mine / "noise_plain.py"
    f.write_text(f.read_text(encoding="utf-8").replace("- 3.0 *", "- 4.0 *"), encoding="utf-8")
    new = answer(program(mine, home, code=AGAIN))
    assert new["steps"]["map"][0] == "done" and new["steps"]["layout"] == ["stale", "A setting or a file it works from was changed after it ran."] and new["steps"]["environment"][0] == "stale"
    assert new["tools"]["noise_bands"][0] == "The file of the model Invented noise method (tests) has changed since." and not new["tools"]["gap_filling"]
    gone = answer(program(None, home, code=AGAIN))                                                          # a colleague's computer, without them
    assert gone["steps"]["map"][0] == gone["steps"]["layout"][0] == "stale" and gone["results"] == got["after"]["p50"]
    assert gone["tools"]["gap_filling"] == ["It was made with a model that was added to the program and is not here now (ai:invented_learned)."]


def test_a_model_that_was_added_is_never_recommended_by_itself(folder, tmp_path):
    """However well it does in the test: it stands beside the program's own, and is used when its name is chosen."""
    code = r"""
import json
from pathlib import Path
import numpy as np
from bohemian_wind import gaps, models, toolbox
from bohemian_wind.longterm import mcp, testing
models.added()
part = [{"part": str(i), "mean_pct": 0.0, "cube_pct": 0.0} for i in range(4)]
bad = [{**x, "mean_pct": 3.0, "cube_pct": 9.0} for x in part]
row = lambda m, parts, e, c: {"method": m, "references": ["A"], "reference": "none" if m == "none" else "A", "refused": None, "parts": parts, "mean_error_pct": e, "cube_error_pct": c}
test = {"design": "weeks", "parts": part, "rows": [row("none", bad, 3.0, 9.0), row("linear", bad, 3.0, 9.0), row("invented_longterm", part, 0.0, 0.0)]}
say = testing.recommend(test)
hidden = [{"length": "1 day", "method": m, "error_pct": e, "cube_error_pct": e, "rmse_ms": e} for m, e in (("one factor", 4.0), ("straight line", 5.0), ("invented_learned", 0.0))]
print("\x01" + json.dumps({"method": say["method"], "why": say["why"], "gaps": gaps.judge(hidden)["propose"], "order": [m.key for m in mcp.ordered()], "default": {f: models.default(f) for f in ("flow", "wake", "longterm")}}))
"""
    got = answer(program(folder, code=code))
    assert got["method"] in ("none", "linear") and got["gaps"] == "one factor"
    assert any("not recommended by itself: Invented long-term method (tests)" in w for w in got["why"])
    assert got["order"][-2:] == ["invented_longterm", "invented_learned"] and got["default"] == {f: models.default(f) for f in ("flow", "wake", "longterm")}


GOOD = '''from bohemian_wind.models import Model, add
def work(c):
    return c.free_ws
add(Model("mine", "wake", "Mine", "what it does", "what it needs", "what it assumes", "a second", "MIT", "where from", adapter=work{more}))
'''


def test_what_is_not_let_in_is_said_and_stops_nothing(folder, tmp_path):
    d = tmp_path / "wrong"
    d.mkdir()
    for name, text in {
            "a_taken_key": GOOD.format(more="").replace('"mine"', '"jensen075"'), "b_raised_label": GOOD.format(more=', label="Calculation-verified"'), "c_default": GOOD.format(more=", default=True"),
            "d_no_adapter": GOOD.format(more="").replace("adapter=work", "adapter=None"), "e_no_door": GOOD.format(more="").replace('"wake"', '"layout"'), "f_untold": GOOD.format(more="").replace('"what it assumes"', '" "'),
            "g_odd_key": GOOD.format(more="").replace('"mine"', '"My model!"'), "h_not_python": "this is no Python", "i_adds_nothing": "x = 1\n", "j_needs_more": "import a_package_nobody_has\n",
            "_left_alone": "raise SystemExit('a file whose name begins with _ is never read')"}.items():
        (d / f"{name}.py").write_text(text, encoding="utf-8")
    r = program([d, folder], "models")
    assert r.returncode == 0, r.stderr
    said = {x.split(".py could not be taken in: ")[0]: x.split(" could not be taken in: ")[1] for x in r.stdout.splitlines() if " could not be taken in: " in x}
    assert sorted(said) == sorted(["a_taken_key", "b_raised_label", "c_default", "d_no_adapter", "e_no_door", "f_untold", "g_odd_key", "h_not_python", "i_adds_nothing", "j_needs_more"])
    for name, words in {"a_taken_key": "There is a wake model 'jensen075' already", "b_raised_label": "calls itself Calculation-verified. A model comes in as Experimental", "c_default": "calls itself the default",
                        "d_no_adapter": "there is no adapter", "e_no_door": "No model of the family 'layout' can be added. The families with a door are: flow, wake, longterm, noise, ai.",
                        "f_untold": "nothing is said about: assumptions", "g_odd_key": "is no key for a model", "h_not_python": "SyntaxError", "i_adds_nothing": "it adds no model", "j_needs_more": "a_package_nobody_has"}.items():
        assert words in said[name], (name, said[name])
    assert all(n in r.stdout for n in FIVE.values()) and "Jensen (1983) top-hat wake" in r.stdout and "nobody" not in r.stdout.replace(said["j_needs_more"], "")


def test_a_model_that_goes_wrong_says_so_and_gives_no_figure(tmp_path):
    """Whatever an added model gives is looked at before anything is worked out from it."""
    d = tmp_path / "faulty"
    d.mkdir()
    for name, body in {"breaks": "return 1 / 0", "too_few": "return c.free_ws[:-1]", "empty": "return c.free_ws * float('nan')", "too_windy": "return 2 * c.free_ws", "below": "return c.free_ws - 99", "words": "return 'much'"}.items():
        (d / f"{name}.py").write_text(GOOD.format(more="").replace("return c.free_ws", body).replace('"mine", "wake", "Mine"', f'"{name}", "wake", "The one that {name}"'), encoding="utf-8")
    code = r"""
import json
import numpy as np
from bohemian_wind.energy import EnergyError, wakes
from bohemian_wind.energy.turbine import PRESETS, generic_model
t = next(iter(PRESETS.values()))
wt = generic_model(t, 1.1, 0.1)
site = wakes.site_for(np.ones((2, 12)), np.arange(12) * 30.0, np.full(12, 1 / 12), np.full(12, 8.0), np.full(12, 2.0), 0.1)
out = {}
for k in ("breaks", "too_few", "empty", "too_windy", "below", "words"):
    try:
        wakes.simulate(site, wt, [0, 600], [0, 0], k)
        out[k] = "a figure"
    except EnergyError as e:
        out[k] = str(e)
print("\x01" + json.dumps(out))
"""
    got = answer(program(d, code=code))
    for k, words in {"breaks": "could not work this out (ZeroDivisionError", "too_few": "gave a table of 1 x 180 x", "empty": "left ", "too_windy": "that cannot be", "below": "that cannot be", "words": "gave no numbers"}.items():
        assert got[k].startswith(f"The one that {k}") and words in got[k], (k, got[k])


def test_an_added_wake_model_is_worked_out_as_the_programs_own(tmp_path):
    """An adapter that gives what the library's own Jensen wake gives comes out the same to the last figure, turbine by turbine."""
    d = tmp_path / "again"
    d.mkdir()
    (d / "again.py").write_text('''from bohemian_wind.energy import wakes
from bohemian_wind.models import Model, add
HELD = {}
def work(c):
    sim = wakes.wake_model("jensen075", HELD["site"], HELD["wt"])(c.x, c.y, wd=c.wd, ws=wakes.WS_BINS)
    return sim.WS_eff.transpose("wt", "wd", "ws").values
add(Model("again", "wake", "Jensen once more", "m", "i", "a", "c", "l", "s", adapter=work))
''', encoding="utf-8")
    code = r"""
import json, sys
import numpy as np
from bohemian_wind import models
from bohemian_wind.energy import wakes
from bohemian_wind.energy.turbine import PRESETS, generic_model
models.added()
wt = generic_model(next(iter(PRESETS.values())), 1.1, 0.12)
rng = np.random.default_rng(1)
x, y = rng.uniform(0, 6000, 12), rng.uniform(0, 5000, 12)
site = wakes.site_for(1 + 0.1 * rng.random((12, 12)), np.arange(12) * 30.0, rng.dirichlet(np.ones(12)), 7 + rng.random(12), 2 + 0.3 * rng.random(12), 0.12)
sys.modules["bohemian_wind_model_again"].HELD.update(site=site, wt=wt)
a, b = wakes.simulate(site, wt, x, y, "jensen075"), wakes.simulate(site, wt, x, y, "again")
print("\x01" + json.dumps({"apart": max(float(np.abs(p - q).max()) for p, q in zip(a, b)), "loss": 100 * (1 - float(a[1].sum() / a[0].sum()))}))
"""
    got = answer(program(d, code=code))
    assert got["apart"] < 1e-9 and got["loss"] > 1


def test_the_example_of_the_handbook_runs(tmp_path):
    """The model that the page shows, taken from the page: the turbine behind another meets 5 % less wind, and the first one all of it."""
    page = (REPO / "docs" / "methods" / "adding-a-model.md").read_text(encoding="utf-8")
    (tmp_path / "from_the_page.py").write_text(page.split("```python\n")[1].split("```")[0], encoding="utf-8")
    code = r"""
import json
import numpy as np
from py_wake.site import UniformSite
from bohemian_wind import models
from bohemian_wind.energy import wakes
from bohemian_wind.energy.turbine import PRESETS, generic_model
t = next(iter(PRESETS.values()))
sim = wakes.wake_model("same_share", UniformSite([1.0], ti=0.1), generic_model(t, 1.225, 0.1))([0, 5 * t.rotor_m, 40 * t.rotor_m], [0, 0, 0], wd=[270, 90, 0], ws=[8.0, 10.0])
print("\x01" + json.dumps({"met": sim.WS_eff.transpose("wt", "wd", "ws").values.tolist(), "names": models.words("wake")}))
"""
    got = answer(program(tmp_path, code=code))
    assert got["names"] == {"same_share": "The same share behind every turbine"}
    assert np.allclose(got["met"], [[[8, 10], [7.6, 9.5], [8, 10]], [[7.6, 9.5], [8, 10], [8, 10]], [[8, 10], [8, 10], [8, 10]]])


def test_a_model_that_cannot_run_on_this_computer_says_why(tmp_path):
    (tmp_path / "elsewhere.py").write_text(GOOD.format(more=', available=lambda: (False, "it needs the program Nowhere 3")').replace("    return c.free_ws", "    import a_package_nobody_has"), encoding="utf-8")
    code = r"""
import json
import numpy as np
from bohemian_wind.energy import EnergyError, wakes
from bohemian_wind.energy.turbine import PRESETS, generic_model
try:
    wakes.simulate(wakes.site_for(np.ones((2, 12)), np.arange(12) * 30.0, np.full(12, 1 / 12), np.full(12, 8.0), np.full(12, 2.0), 0.1), generic_model(next(iter(PRESETS.values())), 1.1, 0.1), [0, 600], [0, 0], "mine")
except EnergyError as e:
    print("\x01" + json.dumps({"why": str(e)}))
"""
    assert answer(program(tmp_path, code=code))["why"] == "Mine cannot run here: it needs the program Nowhere 3."
    assert "[not available: it needs the program Nowhere 3]" in program(tmp_path, "models").stdout


@pytest.mark.screen
def test_on_the_screen(site, folder, tmp_path):
    import on_screen
    home, _ = site
    mine = shutil.copytree(folder, tmp_path / "with a faulty one")
    (mine / "half_done.py").write_text("x = 1\n", encoding="utf-8")
    choices = "id => [...document.querySelector(id).options].map(o => o.textContent.trim())"
    with on_screen.Program(tmp_path / "user", shutil.copytree(home, tmp_path / "Demo Ridge"), **{models.OUTSIDE: str(mine)}) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        for view, name in (("map", FIVE["flow", "invented_flow"]), ("layout", FIVE["wake", "invented_wake"])):
            on_screen.go(page, view)
            page.wait_for_function("n => [...document.querySelectorAll('#main select option')].some(o => o.textContent.trim() === n && o.selected)", arg=name, timeout=20_000)
        for (tool, p), keys in CHOICES.items():
            on_screen.go(page, f"tool:{tool}")
            page.wait_for_selector(f"#tp-{p}", state="attached", timeout=20_000)
            assert {FIVE[f, k] for f, k in FIVE if k in keys} <= set(page.evaluate(choices, f"#tp-{p}")), (tool, p)
        on_screen.go(page, "toolbox")
        page.wait_for_function("() => document.querySelector('.models-cat')", timeout=60_000)
        said = page.evaluate("() => document.querySelector('.models-cat').textContent.replace(/\\s+/g, ' ')")
        for (_, k), name in FIVE.items():
            assert f"{name} (added with " in said, k
        assert "half_done.py could not be taken in: it adds no model" in said
        assert page.faults == []
