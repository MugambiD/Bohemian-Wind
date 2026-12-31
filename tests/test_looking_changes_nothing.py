"""A project that is only opened and looked at stays as it was, to the last byte. Two projects that Bohemian Wind 0.6.0-dev left on
the disk (data/make_projects_of_0_6_0.py says how they were made; nothing in them is real): one with every calculation, a baseline
and runs of two tools, and one that was only created."""
import hashlib
import json
import os
import sys
import tarfile
from pathlib import Path

import pytest

import on_screen
from bohemian_wind import modules
from bohemian_wind.app.server import App
from test_desktop import call

OLD = Path(__file__).resolve().parent / "data" / "projects_of_0_6_0.tar.xz"
FORMER = "/tmp/fix/out/"                                  # where the projects lay when they were made


def unpack(where: Path) -> dict:
    """The two projects as they would be on the disk of somebody who made them with 0.6.0-dev in this folder."""
    where.mkdir(parents=True, exist_ok=True)
    with tarfile.open(OLD) as t:
        t.extractall(where, **({"filter": "data"} if sys.version_info >= (3, 12) else {}))      # noqa: S202  (our own archive)
    here = json.dumps(str(where.resolve()) + ("\\" if "\\" in str(where) else "/"))[1:-1]
    for f in where.rglob("*.json"):
        text = f.read_text(encoding="utf-8")
        if FORMER in text:
            stat = f.stat()
            f.write_text(text.replace(FORMER, here), encoding="utf-8", newline="\n")
            os.utime(f, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    return {"ridge": where / "ridge", "new": where / "new"}


def as_it_is(folder: Path) -> dict:
    """Every folder, and every file with its bytes and the time it was last written."""
    return {p.relative_to(folder).as_posix(): ("folder" if p.is_dir() else (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)) for p in sorted(folder.rglob("*"))}


def said(before: dict, after: dict) -> list:
    return [f"new: {k}" for k in after if k not in before] + [f"gone: {k}" for k in before if k not in after] + [f"changed: {k}" for k in before if k in after and before[k] != after[k]]


@pytest.fixture(scope="module")
def looked_at(tmp_path_factory):
    """The program, with both projects at hand and a user folder of its own."""
    home = tmp_path_factory.mktemp("user")
    projects = unpack(home / "projects")
    with on_screen.Program(home, None) as app:
        yield app, projects


@pytest.mark.parametrize("which", ["ridge", "new"])
def test_every_answer_the_pages_ask_for_leaves_the_project_as_it_was(looked_at, which):
    app, projects = looked_at
    folder = projects[which]
    before = as_it_is(folder)
    opened = app.ask("project", {"action": "open", "folder": str(folder)})
    app.project = folder                                              # from here on each question names the project, as a window does
    p = opened["project"]
    if which == "ridge":                                              # it opens as 0.6.0-dev left it: nothing to do again
        assert {q["key"]: q["status"] for q in p["steps"] if q["key"] != "pack"} == dict.fromkeys(("data", "longterm", "map", "layout", "environment"), "done")
    pictures = []

    def pick_up(d) -> None:
        for x in d.get("layers") or []:
            if x.get("file"):
                pictures.append(f"/mapfiles/{app.token}/{x['file']}" if x.get("where") == "scratch" else f"/mapmade/{app.token}/{p['id']}/{x['file']}" if x.get("where") == "made"
                                else f"/files/{app.token}/{p['id']}/{x['file']}")              # a layer that is worked out when it is switched on is one of them
    for _ in range(2):                                                # twice: what was made the first time is found the second
        for path in ("state", "overview", "assumptions", "reports", "study", "background", "tools", "tools/more"):
            app.ask(path)
        pick_up(app.ask("sitemap"))
        for view in App.VIEWS:
            app.ask("view", {"view": view})
        for tool in app.ask("tools")["tools"]:                        # its form, filled in from the project, with the map under it
            given = app.ask("prefill?tool=" + tool["key"])["values"]
            pick_up(app.ask("map/tool", {"key": tool["key"], "values": given}))
        for run in app.ask("tools/more")["recent"]:                   # and what its runs found
            pick_up(app.ask("map/tool", {"key": run["tool"], "folder": run["folder"]}))
    if which == "ridge":
        turbines = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in app.ask("sitemap")["turbines"]]
        app.ask("preview", {"turbines": turbines, "rev": 1})
        app.ask("ask", {"question": "What is the P50?"})
        a = app.ask("study")["assessment"]
        for look in ({"what": "features"}, {"what": "take-out", "key": a["categories"][0]["key"]}):
            app.ask("study/look", look)
        assert call(app.port, f"/preview/{app.token}/0")[0] in (200, 404)
        assert len(pictures) > 10 and any("study_left" in x or "land_left" in x for x in pictures) and any("/mapmade/" in x for x in pictures)
    for x in set(pictures):
        assert app.fetch(x), f"{x} could not be had"
    after = as_it_is(folder)
    assert not said(before, after), f"looking at the project changed its folder: {said(before, after)[:12]}"


@pytest.mark.screen
def test_a_walk_through_every_page_leaves_the_project_as_it_was(tmp_path):
    folder = unpack(tmp_path / "projects")["ridge"]
    before = as_it_is(folder)
    with on_screen.browser() as b, on_screen.Program(tmp_path / "user", folder) as app:
        page = on_screen.page_of(b, app.url)
        keys = [t["key"] for t in app.ask("tools")["tools"]]
        for view in ["toolbox", *(f"ws:{w}" for w in modules.WORKSPACES), *(v for v in App.VIEWS if v not in App.FORMER_VIEWS), *(f"tool:{k}" for k in keys), "home"]:
            on_screen.go(page, view)
            page.wait_for_function("!/Opening its form|Reading where/.test(document.querySelector('#main').textContent)", timeout=30_000)
            page.wait_for_timeout(150)
        on_screen.go(page, "sitemap")                                  # every layer the project has, and the ground in three dimensions
        page.wait_for_selector("#sitemap .leaflet-map-pane", state="attached")
        if not page.locator(".bm-row").first.is_visible():
            page.locator("#sitemap button", has_text="Layers").first.click()
        n = page.locator(".bm-row input[type=checkbox]").count()
        for i in range(n):
            box = page.locator(".bm-row input[type=checkbox]").nth(i)
            if not box.is_checked():
                box.check(force=True)
        assert n > 12 and page.locator("img.bm-pic").count() >= 5, (n, page.locator("img.bm-pic").count())
        page.locator("[data-sm='3d']").click()
        page.wait_for_timeout(3000)
        page.context.close()
        assert not said(before, as_it_is(folder)), said(before, as_it_is(folder))[:12]
        assert not page.faults, page.faults[:5]
    assert not said(before, as_it_is(folder))                          # and nothing is written when the program ends


def test_a_project_last_left_on_a_page_that_is_no_more_opens_on_the_one_that_took_its_place(tmp_path, monkeypatch):
    folder = unpack(tmp_path)["new"]
    monkeypatch.setattr("bohemian_wind.app.server.CONFIG", tmp_path / "app.json")
    for left, opens in (("overview", "home"), ("pack", "reports"), ("map", "map"), ("nothing of ours", "home")):
        (tmp_path / "app.json").write_text(json.dumps({"recent": [{"folder": str(folder), "last_view": left}]}), encoding="utf-8")
        assert App().recent()[0]["last_view"] == opens
