"""Two windows on one running copy: what is typed or run in one never reaches the project of the other."""
import json
import threading

import pytest

from bohemian_wind.app import server as srv
from bohemian_wind.project import Project
from test_app import _call
from test_desktop import free_port


@pytest.fixture
def two(tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    one, other = (Project.create(tmp_path / n, n, lat, 36.0, 500) for n, lat in (("One", 1.0), ("Other", 2.0)))
    server, app, url = srv.serve(free_port(), open_browser=False, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield one, other, app, url
    server.shutdown()
    server.server_close()


def stored(p):
    return (p.folder / "project.json").read_bytes()


def open_in(url, app, p, shows=""):
    code, body, _ = _call(url + "api/project", token=app.token, body={"action": "open", "folder": str(p.folder)}, shows=shows)
    assert code == 200
    return json.loads(body)["project"]["id"]


CHANGES = [("settings", {"section": "layout", "values": {"n_turbines": 4}}), ("run", {"steps": ["data"]}), ("run", {"workflow": "farm"}),
           ("layout", {"action": "save", "name": "x"}), ("attach", {"kind": "homes", "path": "x.csv"}), ("baseline", {"action": "template"}),
           ("workflow", {"workflow": "impact"}), ("report", {"key": "summary"}), ("report-details", {"name": "x"}), ("watch", {"on": True}),
           ("sitemap", {"action": "boundary", "ring": []}), ("assumption", {"path": "x"}), ("terrain", {"path": "x"}), ("view", {"view": "data"}),
           ("stop", {}), ("tool", {"key": "farm", "values": {}})]


def test_nothing_from_one_window_reaches_the_project_of_the_other(two):
    one, other, app, url = two
    a = open_in(url, app, one)                                                    # window A shows One
    b = open_in(url, app, other)                                                  # window B opens Other
    assert a != b and app.project.folder == other.folder
    before = stored(one), stored(other)
    for path, body in CHANGES:
        code, answer, _ = _call(url + "api/" + path, token=app.token, body=body, shows=a)
        d = json.loads(answer)
        assert code == 409 and d["other_project"]["name"] == "Other" and "Another window opened Other" in d["error"], path
        code, answer, _ = _call(url + "api/" + path, token=app.token, body=body, shows="")          # a window that shows no project
        assert code == 409 or path == "tool", path
    assert (stored(one), stored(other)) == before and not app.busy()
    # nor does A read the other project as its own
    for path in ("state", "overview", "reports", "sitemap", "assumptions"):
        assert _call(url + "api/" + path, token=app.token, shows=a)[0] == 409, path
    assert _call(url + "api/settings", token=app.token, body=CHANGES[0][1], shows=b)[0] == 200 and Project.open(other.folder).s["layout"]["n_turbines"] == 4


def test_a_window_can_take_its_project_back_and_the_other_one_is_told(two):
    one, other, app, url = two
    a = open_in(url, app, one)
    b = open_in(url, app, other)
    assert open_in(url, app, one, shows=a) == a
    assert _call(url + "api/settings", token=app.token, body=CHANGES[0][1], shows=a)[0] == 200
    code, answer, _ = _call(url + "api/settings", token=app.token, body=CHANGES[0][1], shows=b)
    assert code == 409 and json.loads(answer)["other_project"]["name"] == "One"
    _call(url + "api/project", token=app.token, body={"action": "close"}, shows=a)
    code, answer, _ = _call(url + "api/settings", token=app.token, body=CHANGES[0][1], shows=b)
    assert code == 409 and json.loads(answer) == {"error": "Another window closed the project. Nothing was changed.", "other_project": {}}


def test_each_window_keeps_the_files_of_its_own_project(two):
    one, other, app, url = two
    for p in (one, other):
        (p.folder / "map.txt").write_text(p.s["name"], encoding="utf-8")
    a, b = open_in(url, app, one), open_in(url, app, other)
    assert [_call(f"{url}files/{app.token}/{q}/map.txt")[1] for q in (a, b)] == [b"One", b"Other"]


def test_a_change_that_does_not_say_its_project_is_refused(two):
    import urllib.error
    import urllib.request
    one, _, app, url = two
    open_in(url, app, one)
    before = stored(one)
    req = urllib.request.Request(url + "api/settings", data=json.dumps(CHANGES[0][1]).encode(), headers={"X-BW-Token": app.token, "Content-Type": "application/json"})
    with pytest.raises(urllib.error.HTTPError) as e:
        urllib.request.urlopen(req, timeout=30)
    assert e.value.code == 400 and b"Reload it" in e.value.read() and stored(one) == before


def test_no_project_can_be_opened_between_the_check_and_the_change(two, monkeypatch):
    one, other, app, url = two
    a = open_in(url, app, one)
    inside, go = threading.Event(), threading.Event()
    real = Project.update

    def slow(self, section, values):
        inside.set()
        assert go.wait(20)
        return real(self, section, values)
    monkeypatch.setattr(Project, "update", slow)
    got = {}
    first = threading.Thread(target=lambda: got.update(a=_call(url + "api/settings", token=app.token, body=CHANGES[0][1], shows=a)[0]))
    first.start()
    assert inside.wait(20)
    second = threading.Thread(target=lambda: got.update(b=open_in(url, app, other)))
    second.start()
    second.join(0.5)
    assert app.project.folder == one.folder                                       # it waits for the change
    go.set()
    first.join(20)
    second.join(20)
    assert got["a"] == 200 and Project.open(one.folder).s["layout"]["n_turbines"] == 4 and app.project.folder == other.folder


def test_two_pages_in_a_browser(two):
    api = pytest.importorskip("playwright.sync_api")
    one, other, app, url = two
    app.set_project(Project.open(one.folder))
    with api.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch()
        except api.Error:
            pytest.skip("no browser on this computer")
        of = browser.new_context(bypass_csp=True)                                  # the test itself evaluates scripts in the page
        a, b = of.new_page(), of.new_page()
        a.goto(url)
        a.wait_for_function("document.querySelector('#rail').textContent.length > 50")
        b.goto(url)
        b.wait_for_function("document.querySelector('#rail').textContent.length > 50")
        b.evaluate("""async f => { const h = { 'X-BW-Token': document.querySelector('meta[name=bw-token]').content, 'Content-Type': 'application/json', 'X-BW-Project': '' };
                      await fetch('/api/project', { method: 'POST', headers: h, body: JSON.stringify({ action: 'open', folder: f }) }); }""", str(other.folder))
        b.reload()
        b.wait_for_function("document.body.textContent.includes('Other')")
        before = stored(one), stored(other)
        a.bring_to_front()
        a.evaluate("window.dispatchEvent(new Event('focus'))")                     # the window looks when the user comes back to it
        a.wait_for_selector("#other:not([hidden])")
        text = a.inner_text("#other")
        assert "Another window opened Other" in text and "This window still shows One" in text and a.evaluate("document.querySelector('#app').inert")
        assert (stored(one), stored(other)) == before
        a.click("[data-other=mine]")
        a.wait_for_selector("#other", state="hidden")
        assert app.project.folder == one.folder
        b.bring_to_front()
        b.evaluate("window.dispatchEvent(new Event('focus'))")
        b.wait_for_selector("#other:not([hidden])")
        b.click("[data-other=open]")
        b.wait_for_selector("#other", state="hidden")
        assert "One" in b.inner_text("#rail") + b.inner_text("#topbar")
        browser.close()
