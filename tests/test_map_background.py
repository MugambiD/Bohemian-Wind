"""The background of the map from the internet: off until the user switches it on, asked for as the rules of the tile
server say, kept and used again, and a refusal said in words. Against a tile server of the test's own."""
import io
import json
import threading
import time
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from bohemian_wind import __version__, background
from bohemian_wind.app import server as srv


def picture(colour=(210, 224, 205)) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (256, 256), colour).save(b, "PNG")
    return b.getvalue()


class TileServer:
    """A map server that writes down what it is asked. how: "", "403", "429", "500", "blocked" (a picture with the header
    x-blocked, as OpenStreetMap's server refuses), "html" or "404"."""

    def __init__(self, headers: dict | None = None):
        me, self.asked, self.how, self.headers = self, [], "", {"Cache-Control": "max-age=3600", "ETag": '"v1"'} if headers is None else headers
        body = picture()

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                me.asked.append({"path": self.path, "headers": {k.lower(): v for k, v in self.headers.items()}})
                code, out, kind, extra = 200, body, "image/png", {}
                if me.how in ("403", "404", "500"):
                    code, out, kind = int(me.how), b"no", "text/plain"
                elif me.how == "429":
                    code, out, kind, extra = 429, b"slowly", "text/plain", {"Retry-After": "2"}
                elif me.how == "blocked":
                    extra = {"x-blocked": "1"}
                elif me.how == "html":
                    out, kind = b"<html>sign in</html>", "text/html"
                elif self.headers.get("If-None-Match") and self.headers["If-None-Match"] == me.headers.get("ETag"):
                    code, out = 304, b""
                self.send_response(code)
                for k, v in {**me.headers, **extra, "Content-Type": kind, "Content-Length": str(len(out))}.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(out)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.address = f"http://127.0.0.1:{self.http.server_address[1]}"
        self.template = self.address + "/{z}/{x}/{y}.png"
        threading.Thread(target=self.http.serve_forever, daemon=True).start()

    def close(self):
        self.http.shutdown()
        self.http.server_close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


@pytest.fixture
def tiles():
    with TileServer() as t:
        yield t


@pytest.fixture
def bg(tmp_path, monkeypatch, tiles):
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("BOHEMIAN_WIND_TILES", tiles.template)
    kept = {}
    return background.Background(lambda: dict(kept), lambda **k: kept.update(k))


def test_nothing_is_asked_until_the_user_switches_it_on(bg, tiles):
    assert bg.choice() == "terrain" and bg.short() == {"choice": "terrain", "name": "Terrain only"}
    with pytest.raises(background.NoPicture, match="switched off"):
        bg.tile("streets", 10, 600, 500)
    assert tiles.asked == [] and bg.view()["credit_shown"] == ""
    v = bg.choose({"choice": "streets"})
    assert v["choice"] == "streets" and v["told"] and v["credit_shown"] == "© OpenStreetMap contributors"
    assert tiles.asked == []                                                       # the choice alone asks for nothing either
    assert bg.tile("streets", 10, 600, 500) == ("image/png", picture())
    bg.choose({"choice": "terrain"})
    with pytest.raises(background.NoPicture):
        bg.tile("streets", 10, 600, 500)                                           # switched off again: not even a kept one
    assert len(tiles.asked) == 1


def test_the_program_names_itself_and_never_poses_as_a_browser(bg, tiles):
    bg.choose({"choice": "streets"})
    bg.tile("streets", 11, 1200, 1000)
    h = tiles.asked[0]["headers"]
    assert tiles.asked[0]["path"] == "/11/1200/1000.png"
    assert h["user-agent"] == f"Bohemian-Wind/{__version__} (+https://github.com/MugambiD/Bohemian-Wind)" and "mozilla" not in h["user-agent"].lower()
    assert "referer" not in h and "cookie" not in h and "no-cache" not in json.dumps(h).lower() and "pragma" not in h
    assert background.STREETS == "https://tile.openstreetmap.org/{z}/{x}/{y}.png"


def test_a_second_look_asks_for_nothing_for_seven_days_and_then_only_whether_it_changed(bg, tiles, monkeypatch):
    bg.choose({"choice": "streets"})
    for _ in range(3):
        bg.tile("streets", 12, 2400, 2000)
    assert len(tiles.asked) == 1
    bg.sources.clear()                                                             # the program was started again: from the disk
    bg.tile("streets", 12, 2400, 2000)
    assert len(tiles.asked) == 1                                                   # its headers say an hour: seven days hold
    now = time.time()
    monkeypatch.setattr(background.time, "time", lambda: now + 6.9 * 86400)
    bg.tile("streets", 12, 2400, 2000)
    assert len(tiles.asked) == 1
    monkeypatch.setattr(background.time, "time", lambda: now + 7.1 * 86400)
    assert bg.tile("streets", 12, 2400, 2000)[1] == picture()
    assert len(tiles.asked) == 2 and tiles.asked[1]["headers"]["if-none-match"] == '"v1"'
    bg.tile("streets", 12, 2400, 2000)
    assert len(tiles.asked) == 2                                                   # unchanged: good for seven days more
    tiles.headers = {"Cache-Control": "max-age=2592000"}                           # a server that says a month is taken at its word
    bg.tile("streets", 12, 2401, 2000)
    monkeypatch.setattr(background.time, "time", lambda: now + 30 * 86400)
    bg.tile("streets", 12, 2401, 2000)
    assert len(tiles.asked) == 3


@pytest.mark.parametrize("how, words", [("403", "refuses the pictures (403)"), ("blocked", "refuses the pictures at the moment"), ("429", "asks for fewer requests"),
                                        ("500", "fault of its own"), ("html", "not a picture")])
def test_a_refusal_is_said_in_words_and_the_server_is_left_alone(bg, tiles, how, words):
    bg.choose({"choice": "streets"})
    bg.tile("streets", 12, 1, 1)
    tiles.how = how
    with pytest.raises(background.NoPicture) as e:
        bg.tile("streets", 12, 1, 2)
    assert words in e.value.said and "The tile server of OpenStreetMap" in e.value.said and "terrain is shown" in e.value.said
    assert bg.view()["said"] == e.value.said
    n = len(tiles.asked)
    for y in range(3, 9):
        with pytest.raises(background.NoPicture):
            bg.tile("streets", 12, 1, y)
    assert len(tiles.asked) == n                                                   # not asked again and again
    assert bg.tile("streets", 12, 1, 1)[0] == "image/png"                          # what was kept still shows
    tiles.how = ""
    bg.choose({"choice": "streets"})                                               # the user chooses it again: one more try
    assert bg.tile("streets", 12, 1, 2)[0] == "image/png" and bg.view()["said"] == ""


def test_no_connection_is_said_too_and_a_place_without_a_picture_is_not_a_fault(bg, tiles, monkeypatch):
    bg.choose({"choice": "streets"})
    tiles.how = "404"
    with pytest.raises(background.NoPicture) as e:
        bg.tile("streets", 12, 5, 5)
    assert e.value.said == "" and bg.view()["said"] == ""
    monkeypatch.setenv("BOHEMIAN_WIND_TILES", "http://127.0.0.1:9/{z}/{x}/{y}.png")
    with pytest.raises(background.NoPicture, match="did not answer. Is this computer online"):
        bg.tile("streets", 12, 5, 6)
    for bad in ((20, 1, 1), (3, 8, 1), (3, 1, -1)):
        with pytest.raises(background.NoPicture):
            bg.tile("streets", *bad)


def test_a_source_of_the_users_own_follows_its_own_headers(bg, tiles, tmp_path, monkeypatch):
    with pytest.raises(background.BackgroundError, match="credit line"):
        bg.choose({"choice": "own", "address": tiles.address + "/k/{z}/{x}/{y}?key=SECRET-7741"})
    v = bg.choose({"choice": "own", "address": tiles.address + "/k/{TileMatrix}/{TileCol}/{TileRow}?key=SECRET-7741", "credit": "© A survey office"})
    assert v["credit_shown"] == "© A survey office" and bg.short()["name"] == "My own map source"
    bg.tile("own", 14, 9000, 8000)
    assert tiles.asked[0]["path"] == "/k/14/9000/8000?key=SECRET-7741"
    now = time.time()
    monkeypatch.setattr(background.time, "time", lambda: now + 3700)
    bg.tile("own", 14, 9000, 8000)
    assert len(tiles.asked) == 2                                                   # an hour, as its server says: no seven days here
    tiles.headers = {"Cache-Control": "no-store"}
    bg.tile("own", 14, 9001, 8000)
    assert not any(p.name == "8000.tile" and p.parent.name == "9001" for p in background.cache_root().rglob("*.tile"))      # not kept where it may not be
    tiles.headers, tiles.how = {"Expires": formatdate(now + 9000, usegmt=True)}, "403"
    with pytest.raises(background.NoPicture) as e:
        bg.tile("own", 14, 9002, 8000)
    assert "SECRET" not in e.value.said and "key in it" in e.value.said            # the address is in no message
    assert not any(b"SECRET" in p.read_bytes() for p in background.cache_root().rglob("*") if p.is_file()) and "SECRET" not in str(list(background.cache_root().rglob("*")))


def test_addresses_are_checked_in_plain_words():
    ok = background.check_address
    assert ok(" https://a.b/{z}/{x}/{y}.jpg ") == "https://a.b/{z}/{x}/{y}.jpg"
    assert background.address_of("https://{s}.a.b/{z}/{x}/{-y}", 3, 2, 1) == "https://a.a.b/3/2/6" and background.address_of("https://a/{q}", 3, 3, 5) == "https://a/213"
    assert background.address_of(ok("https://a/w?REQUEST=GetTile&TILEMATRIX=G:{TileMatrix}&TILEROW={TileRow}&TILECOL={TileCol}"), 5, 7, 9) == "https://a/w?REQUEST=GetTile&TILEMATRIX=G:5&TILEROW=9&TILECOL=7"
    for bad, words in (("", "Write the address"), ("ftp://a/{z}/{x}/{y}", "begins with https"), ("https://a/{z}/{x}.png", "must say where"), ("https://a/b?request=GetCapabilities&{z}{x}{y}", "description"),
                       ("https://a/{Style}/{z}/{x}/{y}", "still holds {Style}"), ("https://a/{z}/ {x}/{y}", "a space"), ("C:\\maps\\{z}\\{x}\\{y}.png", "begins with https")):
        with pytest.raises(background.BackgroundError, match=words):
            ok(bad)


def test_the_kept_pictures_stay_within_their_size_and_can_be_removed(bg, tiles):
    bg.choose({"choice": "streets"})
    for x in range(12):
        bg.tile("streets", 12, x, 1)
    size = bg.kept()
    assert size > 0 and bg.tidy(most_mb=size / 2e6) >= 5 and bg.kept() <= size / 2
    bg.choose({"forget": True})
    assert bg.kept() == 0 and bg.choice() == "streets"


def test_the_choice_is_kept_for_this_computer_and_the_page_asks_no_other_server(tmp_path, monkeypatch, tiles):
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    monkeypatch.setenv("BOHEMIAN_WIND_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("BOHEMIAN_WIND_TILES", tiles.template)
    app = srv.App()
    assert app.state()["app"]["background"]["choice"] == "terrain"
    app.set_background({"choice": "own", "address": tiles.address + "/{z}/{x}/{y}?key=SECRET-7741", "credit": "© A survey office"})
    assert json.loads((tmp_path / "config.json").read_text())["background"]["choice"] == "own"
    s = srv.App().state()                                                          # started again: as it was left
    assert s["app"]["background"] == {"choice": "own", "name": "My own map source"} and "SECRET" not in json.dumps(s)
    assert "http" not in srv.CSP and "img-src 'self' data:;" in srv.CSP
    js = "".join((Path(srv.STATIC) / n).read_text(encoding="utf-8") for n in ("app.js", "map.js"))
    assert "L.tileLayer(`${o.tiles}" in js and "https://tile" not in js            # the page's own tiles come from the program
    assert "(tile.openstreetmap.org): to draw them the program sends it the area you look at, and nothing of your project." in js
