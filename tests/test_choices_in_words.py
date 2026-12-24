"""A choice on a tool's form is said in words, never by the code the program has for it, and "Where to put the mast" can take the
terrain the project already holds: it needs no internet then, and speaks of the same ground as the project's energy."""
import json
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demo, terrain, toolbox, workflows  # noqa: E402
from bohemian_wind.toolbox import listed  # noqa: E402

quiet = lambda m: None  # noqa: E731
CODE = re.compile(r"[a-z0-9]+(?:_[a-z0-9]+)+|srtm|flat|atlas|iec|file|download|table|linear|cfd|roughness|several|windninja|turbopark|niayifar|jensen075|matrix|learned|central|refined|nominal|real")


def test_no_choice_is_shown_by_its_code():
    shown = [(t["key"], p["label"], p.get("words", {}).get(str(c), str(c))) for t in listed.read() for p in t["params"] if p["kind"] == "choice" for c in p["choices"]]
    assert len(shown) > 200
    codes = [x for x in shown if CODE.fullmatch(x[2])]
    assert not codes, f"{len(codes)} choices are shown as codes: {codes[:12]}"
    for t in listed.read():                                                    # the words belong to choices there are, and no two of one input say the same
        for p in t["params"]:
            words = p.get("words", {})
            assert set(words) <= {str(c) for c in p["choices"]}, (t["key"], p["key"])
            assert len({w.lower() for w in words.values()}) == len(words), (t["key"], p["key"])
            spoken = [c for c in map(str, p["choices"]) if CODE.fullmatch(c) and re.search(rf"\b{c}\b['’”]?:", p["help"])]
            assert not spoken and "terrain: project" not in p["help"], (t["key"], p["key"], p["help"])      # nor does the help speak of codes


def test_a_choice_is_understood_by_its_code_and_by_its_words():
    t = toolbox.get("noise")
    given = {p.key: 1 for p in t.params if p.required and p.kind in ("number", "integer")}
    files = {p.key: __file__ for p in t.params if p.required and p.kind == "file"}
    for said in ("flat", "No heights: flat ground", "no heights: flat ground"):
        assert toolbox.coerce(t, {**given, **files, "terrain": said, "sound_power_dba": 105, "hub_m": 100, "rotor_m": 120})["terrain"] == "flat"
    with pytest.raises(toolbox.ToolError, match="must be one of: srtm, flat"):
        toolbox.coerce(t, {**given, **files, "terrain": "a hill", "sound_power_dba": 105, "hub_m": 100, "rotor_m": 120})


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    p = demo.create(tmp_path_factory.mktemp("mast") / "A project", today=date(2026, 11, 18))
    assert "terrain" not in workflows.prefill(p, "mast_position") or (p.folder / "terrain" / "grid.npz").is_file()
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=quiet)
    return p


def test_where_to_put_the_mast_takes_the_projects_own_terrain_without_the_internet(project, tmp_path, monkeypatch):
    pytest.importorskip("py_wake")

    def no_network(*_, **__):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(urllib.request, "urlopen", no_network)
    given = workflows.prefill(project, "mast_position")
    assert given["terrain"] == "project" and given["project"] == str(project.folder)
    assert "terrain" not in workflows.prefill(project, "lengths")                  # what the other tools begin with has not changed
    grid = terrain.Grid.load(project.folder / "terrain" / "grid.npz")
    c = tmp_path / "candidates.csv"
    c.write_text(f"name,latitude,longitude\nMiddle,{grid.lat0:.6f},{grid.lon0:.6f}\nNorth,{grid.lat0 + 0.02:.6f},{grid.lon0:.6f}\n", encoding="utf-8")
    r = toolbox.run("mast_position", {**given, "candidates": str(c)}, out=tmp_path / "run", log=quiet)
    ground = {row["name"]: row["ground_m"] for row in r["result"]["data"]["candidates"]}
    x, y = grid.to_xy(grid.lat0 + 0.02, grid.lon0)
    assert ground["Middle"] == pytest.approx(float(grid.sample(0.0, 0.0)), abs=0.06) and ground["North"] == pytest.approx(float(grid.sample(x, y)), abs=0.06)
    assert r["result"]["data"]["candidates"][0]["steep_share_pct"] is not None and not any("No terrain heights" in x for x in r["result"]["cautions"])
    c.write_text(f"name,latitude,longitude\nFar away,{grid.lat0 + 0.4:.6f},{grid.lon0:.6f}\n", encoding="utf-8")
    with pytest.raises(toolbox.ToolError, match="A turbine or a candidate for the mast lies outside the project's terrain. Choose the public heights"):
        toolbox.run("mast_position", {**given, "candidates": str(c)}, out=tmp_path / "far", log=quiet)


@pytest.mark.screen
def test_the_form_says_it_in_words_and_has_chosen_the_projects_terrain(project, tmp_path):
    import on_screen  # noqa: PLC0415
    with on_screen.browser() as b, on_screen.Program(tmp_path / "user", project.folder) as app:
        page = on_screen.page_of(b, app.url)
        on_screen.go(page, "tool:mast_position")
        page.wait_for_function("(document.querySelector('[data-tp=terrain]') || {}).value === 'project'", timeout=30_000)
        seen = page.evaluate("() => { const s = document.querySelector('[data-tp=terrain]'); return [s.tagName, s.selectedOptions[0].text, [...s.options].map(o => o.text)]; }")
        assert seen == ["SELECT", "The terrain of this project", ["Public heights (SRTM, 30 m)", "The terrain of this project", "No heights: flat ground"]], json.dumps(seen)
        assert not page.faults
