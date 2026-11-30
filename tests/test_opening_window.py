"""The opening window (0.3.6-dev, after an outside design note of 1 Dec 2026): a returning user resumes the last
project where they left it, with a map of the site when there is one. Invented data only."""
import json

import pytest

from bohemian_wind import demo
from bohemian_wind.app import server as srv
from bohemian_wind.project import STEPS


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config" / "config.json")
    a = srv.App()
    yield a


def test_a_project_reopens_where_it_was_left_with_its_map(app, tmp_path):
    p = demo.open_or_create(tmp_path / "A very long folder name for a project kept deep in the documents" / "Demo")
    for step in STEPS[:4]:
        p.run(step, log=lambda m: None)
    blank = demo.open_or_create(tmp_path / "second")                     # no steps run: no map to show
    st = app.project_action({"action": "open", "folder": str(blank.folder)})
    assert st["recent"][0]["last_view"] == "home" and not st["recent"][0]["preview"] and st["recent"][0]["steps_done"] == 0
    st = app.project_action({"action": "open", "folder": str(p.folder)})
    first = st["recent"][0]
    assert first["folder"] == str(p.folder) and first["steps_done"] == 4 and first["preview"] and first["opened"]
    app.set_view({"view": "layout"})
    app.set_view({"view": "../../etc"})                                 # not a screen: ignored
    st = app.project_action({"action": "close"})
    assert [r["name"] for r in st["recent"]][:2] == [p.s["name"], blank.s["name"]]
    assert st["recent"][0]["last_view"] == "layout" and st["recent"][1]["last_view"] == "home"
    st = app.project_action({"action": "open", "folder": str(p.folder)})  # opening again keeps where it was left
    assert st["recent"][0]["last_view"] == "layout"
    pic = app._preview(str(p.folder))
    assert pic and pic.endswith(".png") and str(p.folder) in pic
    stored = json.loads(srv.CONFIG.read_text(encoding="utf-8"))["recent"]
    assert stored[0]["last_view"] == "layout" and len(stored) == 2


def test_the_preview_never_reaches_outside_the_project_folder(app, tmp_path):
    p = demo.open_or_create(tmp_path / "demo")
    s = json.loads((p.folder / "project.json").read_text(encoding="utf-8"))
    s.setdefault("results", {})["layout"] = {"map_print": "../../outside.png"}
    (tmp_path / "outside.png").write_bytes(b"\x89PNG")
    (p.folder / "project.json").write_text(json.dumps(s), encoding="utf-8")
    assert app._preview(str(p.folder)) is None
