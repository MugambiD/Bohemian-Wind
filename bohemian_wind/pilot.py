"""The browser pilot: the site check from a boundary, as a small web service.

One page with a map. The visitor draws a boundary (or pastes a GeoJSON), the service asks OpenStreetMap and the terrain
for the area and answers with the land left, a capacity with its assumptions, an evidence line for every topic, a
one-page decision record, and the boundary as a file the desktop program takes as it is.

Built to stay small: one check at a time, a cap on the area, a cap on checks per visitor and per day, nothing kept
after the answer is sent, no accounts. Run it with:   bohemian-wind pilot --host 0.0.0.0 --port 8080
BW_PILOT_OFFLINE=1 answers from an invented map on flat ground, for trying the service with no connection.
"""
from __future__ import annotations

import base64
import json
import os
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import APP_NOTICE, __version__

STATIC = Path(__file__).parent / "pilot_static"
LEAFLET = Path(__file__).parent / "app" / "static" / "vendor" / "leaflet"
MAX_BODY = 200_000            # bytes of a request
MAX_AREA_KM2 = 400.0          # of a boundary
MAX_CORNERS = 2000
PER_VISITOR_HOUR = 10
PER_DAY = 300
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
         ".png": "image/png"}
CSP = ("default-src 'self'; img-src 'self' data: blob: https://tile.openstreetmap.org; style-src 'self' 'unsafe-inline'; "
       "script-src 'self'; frame-ancestors 'none'")


class PilotError(ValueError):
    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.code = code


class Limits:
    """Who asked when: enough to keep the service inside a small allowance. Kept in memory only."""

    def __init__(self, per_visitor_hour: int = PER_VISITOR_HOUR, per_day: int = PER_DAY, clock=time.time):
        self.per_visitor_hour, self.per_day, self.clock = per_visitor_hour, per_day, clock
        self.by_visitor: dict = {}
        self.day: list = []
        self.lock = threading.Lock()

    def take(self, visitor: str) -> None:
        now = self.clock()
        with self.lock:
            self.day = [t for t in self.day if now - t < 86400]
            mine = [t for t in self.by_visitor.get(visitor, []) if now - t < 3600]
            if len(self.day) >= self.per_day:
                raise PilotError("The pilot has done all the checks it can today. Try again tomorrow, or use the desktop program: it has no limit.", 429)
            if len(mine) >= self.per_visitor_hour:
                raise PilotError(f"That is {self.per_visitor_hour} checks within the hour from this connection. Try again later, or use the desktop "
                                 "program: it has no limit.", 429)
            mine.append(now)
            self.by_visitor = {k: v for k, v in self.by_visitor.items() if v and now - v[-1] < 3600}
            self.by_visitor[visitor] = mine
            self.day.append(now)


def ring_of(body: dict) -> list:
    """[(lat, lon), ...] from {"ring": [[lat, lon], ...]} or {"geojson": a Polygon, Feature or FeatureCollection}."""
    if body.get("geojson"):
        g = body["geojson"]
        try:
            if isinstance(g, str):
                g = json.loads(g)
            if g.get("type") == "FeatureCollection":
                g = next(f for f in g["features"] if (f.get("geometry") or {}).get("type") in ("Polygon", "MultiPolygon"))
            if g.get("type") == "Feature":
                g = g["geometry"]
            coords = g["coordinates"][0] if g["type"] == "Polygon" else g["coordinates"][0][0]
            ring = [(float(p[1]), float(p[0])) for p in coords]
        except (ValueError, KeyError, TypeError, IndexError, StopIteration, AttributeError):
            raise PilotError("That is not a GeoJSON outline (a Polygon, or a file holding one).") from None
    else:
        try:
            ring = [(float(p[0]), float(p[1])) for p in body.get("ring") or []]
        except (ValueError, TypeError, IndexError):
            raise PilotError("The boundary is not a list of latitude and longitude pairs.") from None
    if len(ring) > 1 and ring[0] == ring[-1]:
        ring = ring[:-1]
    if len(ring) < 3:
        raise PilotError("A boundary needs at least three corners.")
    if len(ring) > MAX_CORNERS:
        raise PilotError(f"The boundary has {len(ring):,} corners; the pilot takes up to {MAX_CORNERS:,}. Simplify it, or use the desktop program.")
    if any(not (-90 <= a <= 90 and -180 <= b <= 180) for a, b in ring):
        raise PilotError("A corner of the boundary is off the globe: are latitude and longitude the right way round?")
    return ring


def check(body: dict, offline: bool | None = None, log=lambda m: None) -> dict:
    """Run the site check for a boundary and return everything the page shows. Nothing is kept afterwards."""
    from . import sitecheck, toolbox  # noqa: PLC0415
    from .toolbox import sitecheck as tool  # noqa: PLC0415
    offline = bool(os.environ.get("BW_PILOT_OFFLINE")) if offline is None else offline
    ring = ring_of(body)
    area = sitecheck.area_km2([ring])
    if area > MAX_AREA_KM2:
        raise PilotError(f"The boundary encloses about {area:,.0f} km²; the pilot takes up to {MAX_AREA_KM2:g} km². Use the desktop program for larger sites.")
    if area < 0.05:
        raise PilotError("The boundary encloses almost no land. Draw it round the site.")
    name = str(body.get("name") or "Site").strip()[:80] or "Site"
    with tempfile.TemporaryDirectory(prefix="bw-pilot-") as tmp:
        tmp = Path(tmp)
        b = tmp / "boundary.geojson"
        b.write_text(json.dumps(sitecheck.geojson([ring], {})), encoding="utf-8")
        values = {"boundary": str(b), "name": name, "map": "download", "terrain": "srtm"}
        if offline:
            lat0, lon0 = sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring)
            m = tmp / "invented_map.json"
            m.write_text(json.dumps(tool.example_answer(lat0, lon0)), encoding="utf-8")
            values.update(map="file", map_file=str(m), buildings_file=str(tool.example_buildings(tmp, lat0, lon0)), terrain="flat")
        for k in sitecheck.DEFAULTS:
            if body.get(k) is not None:
                values[k] = body[k]
        try:
            rec = toolbox.run("site_check", values, out=tmp / "run", log=log)
        except toolbox.ToolError as e:
            raise PilotError(str(e)) from e
        run = tmp / "run"
        r = rec["result"]
        pic = run / "site_check_map.png"
        return {"name": name, "headline": r["headline"], "tiles": r["tiles"], "tables": r["tables"], "cautions": r["cautions"], "notes": r["notes"],
                "offline": offline, "notice": APP_NOTICE, "version": __version__,
                "map_png": "data:image/png;base64," + base64.b64encode(pic.read_bytes()).decode() if pic.is_file() else None,
                "boundary_geojson": (run / "boundary.geojson").read_text(encoding="utf-8"),
                "site_check_geojson": (run / "site_check.geojson").read_text(encoding="utf-8"),
                "decision_record_html": (run / "decision_record.html").read_text(encoding="utf-8")}


class Handler(BaseHTTPRequestHandler):
    server_version = "BohemianWindPilot"
    limits: Limits = Limits()
    busy = threading.Lock()

    def log_message(self, fmt, *args):       # no visitor log: the pilot keeps nothing about who asked what
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store" if ctype.startswith("application/json") else "public, max-age=3600")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self):  # noqa: N802
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            page = (STATIC / "index.html").read_text(encoding="utf-8").replace("{{VERSION}}", __version__).replace("{{NOTICE}}", APP_NOTICE)
            self._send(200, page.encode("utf-8"), TYPES[".html"])
        elif path == "/healthz":
            self._json({"ok": True, "version": __version__})
        elif path.startswith("/static/"):
            rel = path[len("/static/"):]
            root = LEAFLET if rel.startswith("leaflet/") else STATIC
            f = (root / rel[len("leaflet/"):] if root is LEAFLET else root / rel).resolve()
            if root.resolve() not in f.parents or not f.is_file() or f.suffix not in TYPES:
                self._send(404, b"Not found.", "text/plain; charset=utf-8")
                return
            self._send(200, f.read_bytes(), TYPES[f.suffix])
        else:
            self._send(404, b"Not found.", "text/plain; charset=utf-8")

    do_HEAD = do_GET  # noqa: N815

    def do_POST(self):  # noqa: N802
        if self.path.split("?", 1)[0] != "/api/check":
            self._send(404, b"Not found.", "text/plain; charset=utf-8")
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_BODY:
                raise PilotError("The request is empty or too large.", 413)
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8"))
                if not isinstance(body, dict):
                    raise ValueError
            except (ValueError, UnicodeDecodeError):
                raise PilotError("The request could not be read.") from None
            ring_of(body)                                   # a request that cannot be answered does not use up a turn
            visitor = (self.headers.get("X-Forwarded-For") or self.client_address[0]).split(",")[0].strip()
            self.limits.take(visitor)
            if not self.busy.acquire(timeout=60):
                raise PilotError("The pilot is busy with other checks. Try again in a minute.", 503)
            try:
                self._json(check(body))
            finally:
                self.busy.release()
        except PilotError as e:
            self._json({"error": str(e)}, e.code)
        except Exception as e:  # noqa: BLE001
            self._json({"error": f"The check failed ({type(e).__name__}). Try again, or use the desktop program."}, 500)


def serve(host: str = "127.0.0.1", port: int = 8080):
    Handler.limits = Limits()
    return ThreadingHTTPServer((host, port), Handler)


def main(argv=None) -> int:
    import argparse  # noqa: PLC0415
    ap = argparse.ArgumentParser(prog="bohemian-wind pilot", description="The site check as a small web service. " + APP_NOTICE)
    ap.add_argument("--host", default="127.0.0.1", help="0.0.0.0 inside a container")
    ap.add_argument("--port", type=int, default=int(os.environ.get("PORT") or 8080))
    a = ap.parse_args(argv)
    srv = serve(a.host, a.port)
    print(f"Bohemian Wind pilot {__version__} on http://{a.host}:{a.port}/" + ("  (offline: invented map, flat ground)" if os.environ.get("BW_PILOT_OFFLINE") else ""), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0
