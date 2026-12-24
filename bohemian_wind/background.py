"""The picture behind the map, from the internet: off until the user switches it on.

Three choices, kept for this computer and never in a project:

    terrain   the project's own ground; nothing is asked of anybody (the way the program starts)
    streets   the street map of OpenStreetMap, from the tile server of the OpenStreetMap Foundation
    own       a source the user names: an XYZ or WMTS address and its credit line. Its terms are the user's matter.

The page never asks a map server itself: it asks this program, and the program asks the server, one picture at a time and
only for the area on the screen. The rules of OpenStreetMap's tile server (operations.osmfoundation.org/policies/tiles,
read 24 December 2026) are kept here and nowhere else:

- its address is used as given, and can be changed without a new version (setting "tile_server", or BOHEMIAN_WIND_TILES);
- every request names this program, its version and its repository in the User-Agent. It never poses as a browser, sends
  no Referer (the rule for a program that is not a web page) and never asks for a copy past the server's own cache;
- a picture is kept on disk and used again for as long as the server's headers say, and for seven days at least. After
  that it is asked for with the marks the server gave (ETag, Last-Modified), so that an unchanged one costs nothing;
- nothing is fetched ahead or in bulk, and few requests go out side by side;
- a refusal (also one that comes as a picture with the header "x-blocked") is said in words, the terrain shows, and the
  server is left alone for a while.

The address of a source of the user's own may hold a key. It is written to the settings of this computer only: no error
message, project, run record or report holds it.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from email.utils import parsedate_to_datetime
from pathlib import Path

from . import __version__

REPOSITORY = "https://github.com/MugambiD/Bohemian-Wind"
AGENT = f"Bohemian-Wind/{__version__} (+{REPOSITORY})"
STREETS = "https://tile.openstreetmap.org/{z}/{x}/{y}.png"
STREETS_CREDIT = "© OpenStreetMap contributors"
CHOICES = ("terrain", "streets", "own")
WEEK_S = 7 * 24 * 3600                 # the least time a street picture is used again
AT_ONCE = 4                            # requests side by side to one server
TIMEOUT_S = 15.0
MOST_MB = 400                          # what is kept on disk before the oldest go
IN_HAND = 300                          # pictures held in memory while the program runs
QUIET_S = {"refused": 3600.0, "often": 300.0, "silent": 20.0}      # how long a server is left alone after each
FOLDER = "map pictures"


class BackgroundError(ValueError):
    """An address or a choice the program cannot use; the message says what to change."""


class NoPicture(Exception):
    """There is no picture to show here. said: in words, for the page, or empty where the source has none at this place."""

    def __init__(self, said: str = "", kind: str = ""):
        super().__init__(said)
        self.said, self.kind = said, kind


def cache_root() -> Path:
    root = os.environ.get("BOHEMIAN_WIND_CACHE")
    return (Path(root) if root else Path.home() / ".bohemian-wind" / "cache") / FOLDER


def _open(url: str, headers: dict, timeout: float = TIMEOUT_S):
    """The one place that touches the network (the tests replace it, or give a server of their own)."""
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)      # noqa: S310  (the scheme is checked)


# ---------- addresses ----------

_KNOWN = {"z": "z", "x": "x", "y": "y", "zoom": "z", "tilematrix": "z", "tilecol": "x", "tilerow": "y", "-y": "-y", "s": "s", "q": "q", "quadkey": "q", "r": "r"}
_MARK = re.compile(r"\{([^{}]*)\}")


def check_address(address) -> str:
    """The address of a map source as the program can use it, or BackgroundError in plain words.

    XYZ: https://…/{z}/{x}/{y}.png, with {-y} for rows counted from the south, {s} for a letter of the server, or {q} for
    addresses that take one key. WMTS: the tile address of the service with {TileMatrix}, {TileCol} and {TileRow}."""
    a = str(address or "").strip()
    if not a:
        raise BackgroundError("Write the address of your map source, with {z}, {x} and {y} where the zoom, the column and the row go.")
    parts = urllib.parse.urlsplit(a)
    if parts.scheme.lower() not in ("http", "https") or not parts.netloc:
        raise BackgroundError("The address of a map source begins with https:// (or http://).")
    if any(c.isspace() for c in a):
        raise BackgroundError("The address holds a space. Copy it again, in one piece.")
    if "getcapabilities" in a.lower():
        raise BackgroundError("That is the address of the service's own description. Copy the address of its tiles from it (a WMTS service calls it "
                              "ResourceURL): it holds {TileMatrix}, {TileCol} and {TileRow}.")
    marks = [m.strip().lower() for m in _MARK.findall(a)]
    unknown = [m for m, low in zip(_MARK.findall(a), marks) if low not in _KNOWN]
    if unknown:
        raise BackgroundError(f"The address still holds {{{unknown[0]}}}: write its value there, as the source describes it.")
    has = {_KNOWN[m] for m in marks}
    if "q" not in has and not ({"z", "x"} <= has and has & {"y", "-y"}):
        raise BackgroundError("The address must say where the zoom, the column and the row go: {z}, {x} and {y}, or for a WMTS service {TileMatrix}, {TileCol} and {TileRow}.")
    return a


def _quadkey(z: int, x: int, y: int) -> str:
    return "".join(str(((x >> i) & 1) + 2 * ((y >> i) & 1)) for i in range(z - 1, -1, -1))


def address_of(template: str, z: int, x: int, y: int) -> str:
    has = {"z": str(z), "x": str(x), "y": str(y), "-y": str(2 ** z - 1 - y), "s": "abc"[(x + y) % 3], "q": _quadkey(z, x, y), "r": ""}
    return _MARK.sub(lambda m: has[_KNOWN[m.group(1).strip().lower()]], template)


# ---------- one server ----------

class Source:
    """Pictures of one server: asked for as its rules say, and kept as its headers say."""

    def __init__(self, name: str, template: str, words: str, least_s: float | None, zoom: int, folder: Path):
        self.name, self.template, self.words, self.least_s, self.zoom, self.folder = name, template, words, least_s, zoom, folder
        self.lock, self.turn = threading.Lock(), threading.BoundedSemaphore(AT_ONCE)
        self.hand: OrderedDict = OrderedDict()
        self.quiet_until, self.said, self.kind = 0.0, "", ""
        self.asked = 0                                  # requests sent since the program started

    def _path(self, z: int, x: int, y: int) -> Path:
        return self.folder / str(z) / str(x) / f"{y}.tile"

    def _kept(self, z: int, x: int, y: int) -> tuple | None:
        """(what is known of a picture, the picture) from memory or disk."""
        with self.lock:
            if (z, x, y) in self.hand:
                self.hand.move_to_end((z, x, y))
                return self.hand[(z, x, y)]
        try:
            raw = self._path(z, x, y).read_bytes()
            head, body = raw.split(b"\n", 1)
            got = (json.loads(head), body)
        except (OSError, ValueError):
            return None
        self._hold((z, x, y), got)
        return got

    def _hold(self, key: tuple, got: tuple) -> None:
        with self.lock:
            self.hand[key] = got
            self.hand.move_to_end(key)
            while len(self.hand) > IN_HAND:
                self.hand.popitem(last=False)

    def _keep(self, z: int, x: int, y: int, about: dict, body: bytes) -> None:
        self._hold((z, x, y), (about, body))
        if about.get("disk") is False:
            return
        f = self._path(z, x, y)
        with contextlib.suppress(OSError):              # a full disk costs a second request, never the map
            f.parent.mkdir(parents=True, exist_ok=True)
            part = f.with_suffix(f".{os.getpid()}.{threading.get_ident()}.part")
            part.write_bytes(json.dumps(about).encode("utf-8") + b"\n" + body)
            os.replace(part, f)

    def _until(self, headers, now: float) -> tuple:
        """(until when a picture may be used again, whether it may be kept on disk), from the server's own headers."""
        cc = str(headers.get("Cache-Control") or "").lower()
        m = re.search(r"max-age\s*=\s*\"?(\d+)", cc)
        s = None
        if m:
            age = str(headers.get("Age") or "0")
            s = max(0.0, int(m.group(1)) - (int(age) if age.isdigit() else 0))
        elif headers.get("Expires"):
            try:
                s = max(0.0, parsedate_to_datetime(str(headers.get("Expires"))).timestamp() - now)
            except (TypeError, ValueError):
                s = 0.0
        if self.least_s is not None:
            return now + max(s or 0.0, self.least_s), True
        if "no-store" in cc or s is None:                # a source of the user's own: nothing is kept that its server does not allow
            return now + 6 * 3600, False
        return now + s, True

    def _refuse(self, kind: str, said: str, seconds: float | None = None) -> NoPicture:
        self.quiet_until, self.kind, self.said = time.time() + (QUIET_S[kind] if seconds is None else seconds), kind, said
        return NoPicture(said, kind)

    def tile(self, z: int, x: int, y: int) -> tuple:
        """(content type, picture). NoPicture when there is none to show, with what to say."""
        if not (0 <= z <= self.zoom and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            raise NoPicture()
        now = time.time()
        old = self._kept(z, x, y)
        if old and old[0]["until"] > now:
            return old[0]["type"], old[1]
        if now < self.quiet_until:
            if old:                                     # an old picture is better than none while the server is left alone
                return old[0]["type"], old[1]
            raise NoPicture(self.said, self.kind)
        headers = {"User-Agent": AGENT, "Accept": "image/*"}
        if old and old[0].get("etag"):
            headers["If-None-Match"] = old[0]["etag"]
        if old and old[0].get("modified"):
            headers["If-Modified-Since"] = old[0]["modified"]
        with self.turn:
            if time.time() < self.quiet_until and not old:      # another request heard the refusal while this one waited
                raise NoPicture(self.said, self.kind)
            self.asked += 1
            try:
                with _open(address_of(self.template, z, x, y), headers) as r:
                    head, body = r.headers, r.read(4_000_000)
            except urllib.error.HTTPError as e:
                with contextlib.suppress(Exception):
                    e.close()
                if e.code == 304 and old:
                    until, _ = self._until(e.headers, now)
                    self._keep(z, x, y, {**old[0], "until": until}, old[1])
                    return old[0]["type"], old[1]
                if e.code in (400, 404, 410, 416, 204):
                    raise NoPicture() from None          # the source has no picture of this place
                if old and e.code >= 500:
                    return old[0]["type"], old[1]
                wait = str(e.headers.get("Retry-After") or "") if e.headers else ""
                if e.code == 429:
                    raise self._refuse("often", f"{self.words} asks for fewer requests just now (429). The project's own terrain is shown, and the program asks again later.",
                                       float(wait) if wait.isdigit() else None) from None
                if e.code >= 500:
                    raise self._refuse("silent", f"{self.words} has a fault of its own at the moment ({e.code}). The project's own terrain is shown.") from None
                raise self._refuse("refused", f"{self.words} refuses the pictures ({e.code}). The project's own terrain is shown." + self._hint()) from None
            except (OSError, ValueError) as e:            # no connection, a name that does not resolve, a certificate, a timeout
                if old:
                    return old[0]["type"], old[1]
                raise self._refuse("silent", f"{self.words} did not answer. Is this computer online? The project's own terrain is shown.") from e
        if head.get("x-blocked") is not None:             # the refusal of OpenStreetMap's server comes as a picture with the code 200
            raise self._refuse("refused", f"{self.words} refuses the pictures at the moment. The project's own terrain is shown." + self._hint())
        kind = str(head.get("Content-Type") or "").split(";")[0].strip().lower()
        if not kind.startswith("image/") or kind == "image/svg+xml" or not body:
            raise self._refuse("refused", f"{self.words} gave something that is not a picture. The project's own terrain is shown." + self._hint())
        until, disk = self._until(head, now)
        self._keep(z, x, y, {"type": kind, "until": until, "etag": head.get("ETag"), "modified": head.get("Last-Modified"), "at": now, "disk": disk}, body)
        self.said = self.kind = ""
        return kind, body

    def _hint(self) -> str:
        return " Its server is left alone for an hour." if self.name == "streets" else " Look at the address and at the key in it, if it has one."


# ---------- the choice of this computer ----------

class Background:
    """What stands behind the map on this computer. load and save read and write the program's own settings."""

    def __init__(self, load, save):
        self.load, self.save = load, save
        self.sources: dict = {}
        self.lock = threading.Lock()

    def _set(self) -> dict:
        s = self.load().get("background")
        return s if isinstance(s, dict) else {}

    def choice(self) -> str:
        c = self._set().get("choice")
        return c if c in CHOICES and (c != "own" or self._set().get("address")) else "terrain"

    def _source(self, kind: str) -> Source:
        s = self._set()
        if kind == "streets":
            template = os.environ.get("BOHEMIAN_WIND_TILES") or self.load().get("tile_server") or STREETS
            made = ("streets", template, "The tile server of OpenStreetMap", WEEK_S, 19)
        else:
            template = str(s.get("address") or "")
            made = ("own", template, "Your map source", None, 22)
        mark = f"{kind}-{hashlib.sha256(template.encode('utf-8')).hexdigest()[:12]}"
        with self.lock:
            if mark not in self.sources:
                self.sources[mark] = Source(*made, cache_root() / mark)
            return self.sources[mark]

    def short(self) -> dict:
        """What every screen needs: the choice and its name, never an address."""
        c = self.choice()
        return {"choice": c, "name": {"terrain": "Terrain only", "streets": "Streets (OpenStreetMap)", "own": "My own map source"}[c]}

    def view(self) -> dict:
        """What the control on the map shows."""
        s, c = self._set(), self.choice()
        out = {**self.short(), "told": bool(s.get("told")), "address": s.get("address") or "", "credit": s.get("credit") or "", "said": "", "kept_mb": round(self.kept() / 1e6, 1)}
        out["credit_shown"] = {"terrain": "", "streets": STREETS_CREDIT, "own": s.get("credit") or ""}[c]
        out["zoom"] = 19 if c == "streets" else 22
        if c != "terrain":
            src = self._source(c)
            out["said"], out["asked"] = src.said, src.asked
        return out

    def choose(self, body: dict) -> dict:
        """Take the user's choice: {"choice", "address", "credit"}, or {"forget": true} to remove the kept pictures."""
        if body.get("forget"):
            self.forget()
            return self.view()
        c = str(body.get("choice") or "")
        if c not in CHOICES:
            raise BackgroundError("Choose the terrain, the streets or your own map source.")
        s = dict(self._set(), choice=c)
        if c == "streets":
            s["told"] = True
        if c == "own":
            address = check_address(body.get("address") if body.get("address") is not None else s.get("address"))
            credit = " ".join(str(body.get("credit") if body.get("credit") is not None else s.get("credit") or "").split())[:200]
            if not credit:
                raise BackgroundError("Write the credit line your source asks for. It stands on the map and on every picture made from it.")
            s.update(address=address, credit=credit)
        self.save(background=s)
        if c != "terrain":                               # chosen again: a server that was left alone is asked once more
            self._source(c).quiet_until = 0.0
            self._source(c).said = ""
        return self.view()

    def tile(self, kind: str, z: int, x: int, y: int) -> tuple:
        """A picture of the background that is switched on; none of any other."""
        if kind == "terrain" or kind != self.choice():
            raise NoPicture("The background from the internet is switched off.", "off")
        return self._source(kind).tile(z, x, y)

    @staticmethod
    def kept() -> int:
        try:
            return sum(f.stat().st_size for f in cache_root().rglob("*.tile"))
        except OSError:
            return 0

    def forget(self) -> None:
        shutil.rmtree(cache_root(), ignore_errors=True)
        with self.lock:
            self.sources.clear()

    @staticmethod
    def tidy(most_mb: float = MOST_MB) -> int:
        """Keep the store of pictures within its size: the oldest go first. Returns how many went."""
        try:
            files = sorted(((f.stat().st_mtime, f.stat().st_size, f) for f in cache_root().rglob("*.tile")), key=lambda t: t[0])
        except OSError:
            return 0
        over, gone = sum(f[1] for f in files) - most_mb * 1e6, 0
        for _, size, f in files:
            if over <= 0:
                break
            with contextlib.suppress(OSError):
                f.unlink()
                over -= size
                gone += 1
        return gone
