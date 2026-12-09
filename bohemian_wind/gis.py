"""Map files from GIS software: ESRI shapefiles (loose or zipped), GeoPackages and KML/KMZ with folders, read and
written without GDAL.

Two coordinate systems are accepted, because they are the two a wind farm's files should be in: WGS 84 latitude and
longitude (EPSG:4326), and WGS 84 / UTM, any zone, north or south (EPSG:326xx and 327xx). Anything else, such as the
Arc 1950 and Arc 1960 datums of older national maps in East and Southern Africa, is refused with its name, so that
it is reprojected in QGIS rather than read a few hundred metres out.

Everything comes out in latitude and longitude, as the rest of Bohemian Wind works:
- a point is [(lat, lon)]
- a line is [(lat, lon), ...]
- a polygon is a list of rings, the outline first and its holes after it

A shapefile polygon with several outlines comes out as one feature per outline, with the same attributes.

Each layer also carries what was found wrong while reading it (missing parts of a shapefile, a record count that does
not match, a ring that is not closed), as `problems`: the site baseline (environment.baseline) turns them into its
check list, and the simple readers (environment.constraints) refuse a file on the serious ones.
"""
from __future__ import annotations

import io
import math
import re
import sqlite3
import struct
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import numpy as np

from .terrain import WGS84_A, WGS84_F, utm as _utm_forward

SHP_PARTS = (".shp", ".shx", ".dbf", ".prj", ".cpg")
NEEDED_PARTS = (".shp", ".shx", ".dbf", ".prj")


class GisError(RuntimeError):
    pass


# ---------- coordinate systems ----------

GEO_WKT = ('GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],'
           'PRIMEM["Greenwich",0.0],UNIT["Degree",0.0174532925199433]]')


def utm_wkt(zone: int, south: bool) -> str:
    return (f'PROJCS["WGS_1984_UTM_Zone_{zone}{"S" if south else "N"}",{GEO_WKT},PROJECTION["Transverse_Mercator"],'
            f'PARAMETER["False_Easting",500000.0],PARAMETER["False_Northing",{10000000.0 if south else 0.0}],'
            f'PARAMETER["Central_Meridian",{zone * 6 - 183:.1f}],PARAMETER["Scale_Factor",0.9996],'
            f'PARAMETER["Latitude_Of_Origin",0.0],UNIT["Meter",1.0]]')


@dataclass(frozen=True)
class Crs:
    kind: str                     # "geographic" or "utm"
    zone: int | None = None
    south: bool | None = None

    @property
    def name(self) -> str:
        return "WGS 84 (latitude and longitude)" if self.kind == "geographic" else \
            f"WGS 84 / UTM zone {self.zone}{'S' if self.south else 'N'}"

    @property
    def epsg(self) -> int:
        return 4326 if self.kind == "geographic" else (32700 if self.south else 32600) + int(self.zone)

    def wkt(self) -> str:
        return GEO_WKT if self.kind == "geographic" else utm_wkt(int(self.zone), bool(self.south))

    def to_latlon(self, x, y) -> tuple:
        """Coordinates of this system to latitude and longitude (arrays or numbers)."""
        if self.kind == "geographic":
            return np.asarray(y, dtype=float), np.asarray(x, dtype=float)
        return utm_to_latlon(x, y, int(self.zone), bool(self.south))

    def from_latlon(self, lat, lon) -> tuple:
        if self.kind == "geographic":
            return np.asarray(lon, dtype=float), np.asarray(lat, dtype=float)
        lat, lon = np.atleast_1d(np.asarray(lat, dtype=float)), np.atleast_1d(np.asarray(lon, dtype=float))
        e, n = np.empty(len(lat)), np.empty(len(lat))
        for i, (a, b) in enumerate(zip(lat, lon)):
            u = utm_forward(float(a), float(b), int(self.zone), bool(self.south))
            e[i], n[i] = u
        return e, n


GEOGRAPHIC = Crs("geographic")


def utm_crs(zone: int, south: bool) -> Crs:
    return Crs("utm", int(zone), bool(south))


def crs_for(lat: float, lon: float) -> Crs:
    """The UTM zone a place lies in."""
    u = _utm_forward(lat, lon)
    return utm_crs(u["zone"], u["hemisphere"] == "S")


def utm_forward(lat: float, lon: float, zone: int, south: bool) -> tuple:
    """Latitude and longitude to easting and northing in a given zone (also one next to the place's own)."""
    n = WGS84_F / (2 - WGS84_F)
    A = WGS84_A / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64)
    alpha = (n / 2 - 2 * n ** 2 / 3 + 5 * n ** 3 / 16, 13 * n ** 2 / 48 - 3 * n ** 3 / 5, 61 * n ** 3 / 240)
    phi, lam = math.radians(lat), math.radians(lon) - math.radians(zone * 6 - 183)
    c = 2 * math.sqrt(n) / (1 + n)
    t = math.sinh(math.atanh(math.sin(phi)) - c * math.atanh(c * math.sin(phi)))
    xi, eta = math.atan2(t, math.cos(lam)), math.atanh(math.sin(lam) / math.sqrt(1 + t * t))
    e = eta + sum(a * math.cos(2 * j * xi) * math.sinh(2 * j * eta) for j, a in enumerate(alpha, 1))
    nn = xi + sum(a * math.sin(2 * j * xi) * math.cosh(2 * j * eta) for j, a in enumerate(alpha, 1))
    return 500000.0 + 0.9996 * A * e, (10000000.0 if south else 0.0) + 0.9996 * A * nn


def utm_to_latlon(easting, northing, zone: int, south: bool) -> tuple:
    """WGS 84 / UTM to latitude and longitude, by the Krueger series (within a millimetre inside the zone)."""
    E = np.asarray(easting, dtype=float)
    N = np.asarray(northing, dtype=float)
    n = WGS84_F / (2 - WGS84_F)
    A = WGS84_A / (1 + n) * (1 + n ** 2 / 4 + n ** 4 / 64)
    beta = (n / 2 - 2 * n ** 2 / 3 + 37 * n ** 3 / 96, n ** 2 / 48 + n ** 3 / 15, 17 * n ** 3 / 480)
    delta = (2 * n - 2 * n ** 2 / 3 - 2 * n ** 3, 7 * n ** 2 / 3 - 8 * n ** 3 / 5, 56 * n ** 3 / 15)
    xi = (N - (10000000.0 if south else 0.0)) / (0.9996 * A)
    eta = (E - 500000.0) / (0.9996 * A)
    xi1 = xi - sum(b * np.sin(2 * j * xi) * np.cosh(2 * j * eta) for j, b in enumerate(beta, 1))
    eta1 = eta - sum(b * np.cos(2 * j * xi) * np.sinh(2 * j * eta) for j, b in enumerate(beta, 1))
    chi = np.arcsin(np.sin(xi1) / np.cosh(eta1))
    phi = chi + sum(d * np.sin(2 * j * chi) for j, d in enumerate(delta, 1))
    lam = math.radians(zone * 6 - 183) + np.arctan2(np.sinh(eta1), np.cos(xi1))
    return np.degrees(phi), np.degrees(lam)


_WGS84_DATUM = re.compile(r"WGS[ _]?(19)?84|WORLD GEODETIC SYSTEM 1984", re.I)


def _wkt_params(text: str) -> dict:
    out = {}
    for name, val in re.findall(r'PARAMETER\s*\[\s*"([^"]+)"\s*,\s*([-+0-9.eE]+)', text):
        out[re.sub(r"[^a-z]", "", name.lower())] = float(val)
    return out


def parse_wkt(text: str) -> Crs:
    """The coordinate system of a .prj file or a GeoPackage definition (WKT 1, ESRI or OGC, or WKT 2). Raises
    GisError naming the system when it is neither WGS 84 latitude and longitude nor WGS 84 / UTM."""
    t = " ".join((text or "").split())
    if not t:
        raise GisError("the coordinate system is not given (the .prj part is empty)")
    head = re.match(r'\s*(\w+)\s*\[\s*"([^"]*)"', t)
    kind, name = (head.group(1).upper(), head.group(2)) if head else ("", "")
    datum = re.search(r'DATUM\s*\[\s*"([^"]*)"', t, re.I)
    datum_name = datum.group(1) if datum else ""
    if not _WGS84_DATUM.search(datum_name or name):
        raise GisError(f"the coordinate system is {name or 'unknown'} (datum {datum_name or 'not given'}), not WGS 84")
    if kind in ("GEOGCS", "GEOGCRS", "GEODCRS", "GEOGRAPHICCRS"):
        return GEOGRAPHIC
    if kind not in ("PROJCS", "PROJCRS", "PROJECTEDCRS"):
        raise GisError(f"the coordinate system '{name or t[:60]}' is not read")
    p = _wkt_params(t)
    cm = p.get("centralmeridian", p.get("longitudeofnaturalorigin", p.get("longitudeofcenter")))
    k = p.get("scalefactor", p.get("scalefactoratnaturalorigin"))
    fe, fn = p.get("falseeasting"), p.get("falsenorthing")
    lat0 = p.get("latitudeoforigin", p.get("latitudeofnaturalorigin", 0.0))
    is_tm = re.search(r"TRANSVERSE[ _]MERCATOR", t, re.I) is not None
    unit_ok = re.search(r'UNIT\s*\[\s*"(METRE|METER|M)"', t[t.upper().rfind("UNIT"):] if "UNIT" in t.upper() else "", re.I)
    if is_tm and None not in (cm, k, fe, fn) and abs(k - 0.9996) < 1e-9 and abs(fe - 500000.0) < 1e-6 \
            and abs(lat0 or 0.0) < 1e-9 and (abs(fn) < 1e-6 or abs(fn - 1e7) < 1e-6):
        zone = (cm + 183.0) / 6.0
        if abs(zone - round(zone)) < 1e-9 and 1 <= round(zone) <= 60:
            if not unit_ok:
                raise GisError(f"the coordinate system {name} is not in metres")
            return utm_crs(int(round(zone)), abs(fn - 1e7) < 1e-6)
    raise GisError(f"the coordinate system is {name or 'a projection'}, not WGS 84 / UTM")


def crs_from_epsg(code: int) -> Crs:
    code = int(code)
    if code == 4326:
        return GEOGRAPHIC
    if 32601 <= code <= 32660:
        return utm_crs(code - 32600, False)
    if 32701 <= code <= 32760:
        return utm_crs(code - 32700, True)
    raise GisError(f"the coordinate system is EPSG:{code}, not WGS 84 or WGS 84 / UTM")


# ---------- features and layers ----------

@dataclass
class GFeature:
    kind: str                     # "point", "line" or "polygon"
    coords: list                  # as the module's docstring says, in latitude and longitude
    props: dict = field(default_factory=dict)
    record: int = 0               # its record number in the layer, from 1
    part: int = 0                 # 0 for a single part; 1, 2 ... for the parts of a multi-part record
    closed_by_reader: bool = False


@dataclass
class Layer:
    name: str
    geometry: str                 # "point", "line", "polygon", "mixed" or "none"
    features: list = field(default_factory=list)
    crs: Crs | None = None
    fields: list = field(default_factory=list)
    records: int = 0
    source: str = ""              # the file (or the file inside a zip) it came from
    problems: list = field(default_factory=list)   # [{"level": "error"|"warning", "code": .., "text": ..}]

    def problem(self, level: str, code: str, text: str) -> None:
        self.problems.append({"level": level, "code": code, "text": text})


def _signed_area(xy: np.ndarray) -> float:
    x, y = xy[:, 0], xy[:, 1]
    return 0.5 * float(np.dot(x[:-1], y[1:]) - np.dot(x[1:], y[:-1]))


def _inside(pt, ring: np.ndarray) -> bool:
    x, y = pt
    xs, ys = ring[:, 0], ring[:, 1]
    j = np.roll(np.arange(len(ring)), 1)
    cross = ((ys > y) != (ys[j] > y)) & (x < (xs[j] - xs) * (y - ys) / np.where(ys[j] == ys, 1e-300, ys[j] - ys) + xs)
    return bool(np.count_nonzero(cross) % 2)


def _rings_to_polygons(rings: list) -> list:
    """Shapefile rings (x, y arrays, in file coordinates) to polygons: outlines run clockwise, holes counter-clockwise.
    Each hole goes with the outline that contains it. Returns [[outline, hole, ...], ...]."""
    outers, holes = [], []
    for r in rings:
        if len(r) < 2:
            continue
        (outers if _signed_area(r) <= 0 else holes).append(r)
    if not outers:                         # all drawn counter-clockwise (some programs do): take them as outlines
        outers, holes = holes, []
    polys = [[o] for o in outers]
    for h in holes:
        home = next((p for p in polys if _inside(tuple(h[0]), p[0])), None)
        if home is not None:
            home.append(h)
        else:                              # a hole inside no outline: take it as an outline of its own
            polys.append([h])
    return polys


def _close(ring: np.ndarray) -> tuple:
    if len(ring) and (ring[0] != ring[-1]).any():
        return np.vstack([ring, ring[:1]]), True
    return ring, False


# ---------- dBASE (.dbf) ----------

def read_dbf(data: bytes, encoding: str | None = None) -> tuple:
    """(fields as (name, type, length, decimals), rows as dicts, deleted record numbers from 1)."""
    if len(data) < 32:
        raise GisError("the .dbf part is empty or cut short")
    n, header_len, rec_len = struct.unpack("<IHH", data[4:12])
    fields = []
    pos = 32
    while pos + 32 <= len(data) and data[pos] != 0x0D:
        d = data[pos:pos + 32]
        fields.append((d[:11].split(b"\0")[0].decode("latin-1").strip(), chr(d[11]), d[16], d[17]))
        pos += 32
    enc = encoding or "utf-8"
    rows, deleted = [], []
    for i in range(n):
        start = header_len + i * rec_len
        rec = data[start:start + rec_len]
        if len(rec) < rec_len:
            raise GisError(f"the .dbf part is cut short: {i} of {n} records")
        if rec[:1] == b"*":
            deleted.append(i + 1)
        row, p = {}, 1
        for name, typ, length, dec in fields:
            raw = rec[p:p + length]
            p += length
            if typ in ("N", "F"):
                s = raw.decode("latin-1").strip().replace(",", ".")
                try:
                    v = float(s) if s and set(s) != {"*"} else None
                except ValueError:
                    v = None
                row[name] = int(v) if v is not None and dec == 0 and v.is_integer() and abs(v) < 2 ** 53 else v
            elif typ == "L":
                s = raw.decode("latin-1").strip().upper()
                row[name] = True if s in ("T", "Y") else False if s in ("F", "N") else None
            elif typ == "D":
                s = raw.decode("latin-1").strip()
                row[name] = f"{s[:4]}-{s[4:6]}-{s[6:8]}" if len(s) == 8 and s.isdigit() else (s or None)
            elif typ == "I" and length == 4:
                row[name] = struct.unpack("<i", raw)[0]
            else:
                try:
                    s = raw.decode(enc)
                except UnicodeDecodeError:
                    s = raw.decode("latin-1")
                row[name] = s.strip().replace("\x00", "") or None
        rows.append(row)
    return fields, rows, deleted


def _encoding(cpg: bytes | None) -> str | None:
    if not cpg:
        return None
    name = cpg.decode("latin-1").strip().lower().replace(" ", "")
    aliases = {"utf8": "utf-8", "utf-8": "utf-8", "65001": "utf-8", "ansi1252": "cp1252", "1252": "cp1252",
               "iso88591": "latin-1", "iso-8859-1": "latin-1", "88591": "latin-1"}
    name = aliases.get(name, name)
    try:
        "".encode(name)
        return name
    except LookupError:
        return None


# ---------- shapefiles ----------

_TYPES = {0: None, 1: "point", 11: "point", 21: "point", 8: "multipoint", 18: "multipoint", 28: "multipoint",
          3: "line", 13: "line", 23: "line", 5: "polygon", 15: "polygon", 25: "polygon", 31: "multipatch"}


def read_shapefile(parts: dict, name: str, source: str = "") -> Layer:
    """One layer from the parts of a shapefile: {".shp": bytes, ".shx": .., ".dbf": .., ".prj": .., ".cpg": ..}.
    Missing parts and damage are recorded as problems; only a missing or unreadable .shp raises."""
    layer = Layer(name=name, geometry="none", source=source)
    shp = parts.get(".shp")
    if not shp:
        raise GisError(f"{name}: the .shp part is missing")
    for ext in NEEDED_PARTS[1:]:
        if parts.get(ext) is None:
            layer.problem("error", "E04", f"the {ext} part is missing: a shapefile is read with its .shp, .shx, .dbf and "
                                          ".prj parts together")
    if len(shp) < 100 or struct.unpack(">i", shp[:4])[0] != 9994:
        raise GisError(f"{name}: the .shp part is not a shapefile")
    stype = struct.unpack("<i", shp[32:36])[0]
    kind = _TYPES.get(stype, "unknown")
    if kind in ("unknown", "multipatch"):
        raise GisError(f"{name}: shapes of type {stype} are not read (points, lines and polygons are)")
    # coordinate system
    crs = None
    if parts.get(".prj") is not None:
        try:
            crs = parse_wkt(parts[".prj"].decode("latin-1"))
        except GisError as e:
            layer.problem("error", "E05", f"{e}. Reproject the layer to WGS 84 or WGS 84 / UTM (in QGIS: Export, Save "
                                          "Features As, and choose the CRS)")
    layer.crs = crs
    # attributes
    rows, deleted = [], set()
    if parts.get(".dbf") is not None:
        try:
            fields, rows, dl = read_dbf(parts[".dbf"], _encoding(parts.get(".cpg")))
            layer.fields = [f[0] for f in fields]
            deleted = set(dl)
        except GisError as e:
            layer.problem("error", "E19", f"the attribute table cannot be read: {e}")
    # shapes
    shapes, pos, total = [], 100, len(shp)
    while pos + 8 <= total:
        num, length = struct.unpack(">ii", shp[pos:pos + 8])
        content = shp[pos + 8:pos + 8 + 2 * length]
        pos += 8 + 2 * length
        if len(content) < 4:
            break
        t = struct.unpack("<i", content[:4])[0]
        k = _TYPES.get(t)
        if k is None:
            shapes.append((num, None, None))
            continue
        if k == "point":
            x, y = struct.unpack("<2d", content[4:20])
            shapes.append((num, "point", [np.array([[x, y]])]))
        elif k == "multipoint":
            npts = struct.unpack("<i", content[36:40])[0]
            pts = np.frombuffer(content[40:40 + 16 * npts], dtype="<f8").reshape(-1, 2)
            shapes.append((num, "multipoint", [pts[i:i + 1] for i in range(len(pts))]))
        else:
            nparts, npts = struct.unpack("<2i", content[36:44])
            idx = list(struct.unpack(f"<{nparts}i", content[44:44 + 4 * nparts])) + [npts]
            off = 44 + 4 * nparts
            pts = np.frombuffer(content[off:off + 16 * npts], dtype="<f8").reshape(-1, 2)
            shapes.append((num, k, [pts[idx[i]:idx[i + 1]] for i in range(nparts)]))
    shx_n = (len(parts[".shx"]) - 100) // 8 if parts.get(".shx") is not None else None
    if shx_n is not None and shx_n < len(shapes) and (not rows or len(rows) == shx_n):
        # shapes after the last one the index and the table know: GIS programs read the index and never show them
        layer.problem("warning", "W22", f"the .shp holds {len(shapes) - shx_n} shapes beyond the {shx_n} its index and its "
                                        "table hold: GIS programs do not show them, and they are left out. Save the layer "
                                        "again to drop them, or draw them again if they are meant to be there")
        shapes = shapes[:shx_n]
    elif shx_n is not None and shx_n != len(shapes):
        layer.problem("error", "E19", f"the .shx part indexes {shx_n} shapes and the .shp holds {len(shapes)}: the "
                                      "parts come from different saves of the layer")
    layer.records = len(shapes)
    if rows and len(rows) != len(shapes):
        layer.problem("error", "E19", f"the .dbf holds {len(rows)} records and the .shp {len(shapes)} shapes: the parts "
                                      "come from different saves of the layer")
    if crs is None:
        crs_use = None
    else:
        crs_use = crs
    kinds = set()
    for i, (num, k, geoms) in enumerate(shapes):
        rec = i + 1
        if rec in deleted:
            continue
        props = dict(rows[i]) if i < len(rows) else {}
        if k is None or not geoms:
            layer.problem("warning", "W20", f"record {rec} has no shape (a null shape): left out")
            continue
        if crs_use is None:
            continue                          # cannot place it: the layer's coordinate system is unknown
        conv = [np.column_stack(crs_use.to_latlon(g[:, 0], g[:, 1])) if len(g) else g for g in geoms]
        if k in ("point", "multipoint"):
            kinds.add("point")
            for j, g in enumerate(conv):
                layer.features.append(GFeature("point", [tuple(map(float, g[0]))], props, rec, j + 1 if len(conv) > 1 else 0))
        elif k == "line":
            kinds.add("line")
            for j, g in enumerate(conv):
                layer.features.append(GFeature("line", [tuple(map(float, p)) for p in g], props, rec, j + 1 if len(conv) > 1 else 0))
        else:
            kinds.add("polygon")
            polys = _rings_to_polygons(list(geoms))
            for j, poly in enumerate(polys):
                rings, fixed = [], False
                for r in poly:
                    r, c = _close(r)
                    fixed |= c
                    lat, lon = crs_use.to_latlon(r[:, 0], r[:, 1])
                    rings.append([(float(a), float(b)) for a, b in zip(lat, lon)])
                layer.features.append(GFeature("polygon", rings, props, rec, j + 1 if len(polys) > 1 else 0, fixed))
    layer.geometry = kinds.pop() if len(kinds) == 1 else ("mixed" if kinds else {"point": "point", "multipoint": "point",
                                                                                 "line": "line", "polygon": "polygon"}.get(kind, "none"))
    return layer


def _shp_sets(names: list) -> dict:
    """{stem path: {ext: name}} for the shapefile parts among file names (paths inside a zip, or on disk)."""
    sets: dict = {}
    for n in names:
        p = PurePosixPath(n.replace("\\", "/"))
        ext = p.suffix.lower()
        if ext == ".xml" and p.name.lower().endswith(".shp.xml"):
            continue
        if ext in SHP_PARTS:
            sets.setdefault(str(p.with_suffix("")), {})[ext] = n
    return {k: v for k, v in sets.items() if ".shp" in v or ".dbf" in v}


def read_zip(path) -> list:
    """Every layer in a zip: shapefiles (in any folder), a GeoPackage, or KML."""
    p = Path(path)
    try:
        z = zipfile.ZipFile(p)
    except zipfile.BadZipFile as e:
        raise GisError(f"{p.name} is not a readable zip file") from e
    with z:
        names = [n for n in z.namelist() if not n.endswith("/") and not PurePosixPath(n).name.startswith(("._", "~"))
                 and "__MACOSX" not in n]
        layers = []
        for stem, ps in sorted(_shp_sets(names).items()):
            name = PurePosixPath(stem).name
            if ".shp" not in ps:
                lay = Layer(name=name, geometry="none", source=f"{p.name}/{stem}")
                lay.problem("error", "E04", "the .shp part is missing")
                layers.append(lay)
                continue
            data = {ext: z.read(n) for ext, n in ps.items()}
            layers.append(read_shapefile(data, name, f"{p.name}/{stem}.shp"))
        for n in names:
            low = n.lower()
            if low.endswith(".gpkg"):
                layers.extend(read_gpkg_bytes(z.read(n), f"{p.name}/{n}"))
            elif low.endswith(".kml"):
                layers.extend(read_kml_layers(z.read(n).decode("utf-8", errors="replace"), f"{p.name}/{n}"))
        return layers


def read_layers(path) -> list:
    """The layers of a map file: a zip of shapefiles, a .shp with its parts beside it, a GeoPackage, a KMZ or KML."""
    p = Path(path)
    if not p.is_file():
        raise GisError(f"File not found: {p}")
    ext = p.suffix.lower()
    if ext == ".zip":
        return read_zip(p)
    if ext == ".shp":
        parts = {}
        for e in SHP_PARTS:
            for cand in (p.with_suffix(e), p.with_suffix(e.upper())):
                if cand.is_file():
                    parts[e] = cand.read_bytes()
                    break
        return [read_shapefile(parts, p.stem, str(p))]
    if ext == ".gpkg":
        return read_gpkg_bytes(p.read_bytes(), str(p))
    if ext == ".kmz":
        try:
            with zipfile.ZipFile(p) as z:
                kml = next((n for n in z.namelist() if n.lower().endswith(".kml")), None)
                if kml is None:
                    raise GisError(f"{p.name} holds no KML file")
                return read_kml_layers(z.read(kml).decode("utf-8", errors="replace"), str(p))
        except zipfile.BadZipFile as e:
            raise GisError(f"{p.name} is not a readable KMZ file") from e
    if ext == ".kml":
        return read_kml_layers(p.read_text(encoding="utf-8-sig", errors="replace"), str(p))
    raise GisError(f"{p.name}: not a map file read here (zip of shapefiles, .shp, GeoPackage, KMZ or KML)")


# ---------- GeoPackage ----------

def _wkb(buf: bytes, pos: int = 0) -> tuple:
    """(kind, [arrays of x, y], next position) from well-known binary; kind is point, line or polygon, with the parts of
    a multi-geometry as separate arrays (a polygon's parts are lists of rings)."""
    order = "<" if buf[pos] == 1 else ">"
    t = struct.unpack(order + "I", buf[pos + 1:pos + 5])[0]
    pos += 5
    has_srid = bool(t & 0x20000000)
    z = bool(t & 0x80000000)
    m = bool(t & 0x40000000)
    t &= 0x0FFFFFFF
    if t >= 1000:
        z, m = z or (t // 1000) in (1, 3), m or (t // 1000) in (2, 3)
        t %= 1000
    if has_srid:
        pos += 4
    dims = 2 + int(z) + int(m)

    def pts(count: int, at: int) -> tuple:
        a = np.frombuffer(buf[at:at + 8 * dims * count], dtype=order + "f8").reshape(-1, dims)[:, :2]
        return a, at + 8 * dims * count

    if t == 1:
        a, pos = pts(1, pos)
        return "point", [a], pos
    if t == 2:
        n = struct.unpack(order + "I", buf[pos:pos + 4])[0]
        a, pos = pts(n, pos + 4)
        return "line", [a], pos
    if t == 3:
        nr = struct.unpack(order + "I", buf[pos:pos + 4])[0]
        pos += 4
        rings = []
        for _ in range(nr):
            n = struct.unpack(order + "I", buf[pos:pos + 4])[0]
            a, pos = pts(n, pos + 4)
            rings.append(a)
        return "polygon", [rings], pos
    if t in (4, 5, 6, 7):
        n = struct.unpack(order + "I", buf[pos:pos + 4])[0]
        pos += 4
        kinds, parts = set(), []
        for _ in range(n):
            k, g, pos = _wkb(buf, pos)
            kinds.add(k)
            parts.extend(g)
        kind = kinds.pop() if len(kinds) == 1 else ("mixed" if kinds else "none")
        return kind, parts, pos
    raise GisError(f"geometry type {t} is not read")


def _gpkg_geometry(blob: bytes) -> tuple:
    if blob is None:
        return None, []
    if blob[:2] != b"GP":
        raise GisError("a geometry is not in the GeoPackage format")
    flags = blob[3]
    env = (flags >> 1) & 0x07
    size = {0: 0, 1: 32, 2: 48, 3: 48, 4: 64}.get(env, 0)
    if flags & 0x10:
        return None, []
    k, g, _ = _wkb(blob, 8 + size)
    return k, g


def read_gpkg_bytes(data: bytes, source: str) -> list:
    import os
    import tempfile
    fd, tmp = tempfile.mkstemp(suffix=".gpkg")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        return read_gpkg(tmp, source)
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def read_gpkg(path, source: str | None = None) -> list:
    """Every feature table of a GeoPackage, as layers."""
    src = source or str(path)
    try:
        con = sqlite3.connect(f"file:{Path(path).as_posix()}?mode=ro", uri=True)
    except sqlite3.Error as e:
        raise GisError(f"{Path(src).name} cannot be opened: {e}") from e
    layers = []
    try:
        try:
            tables = con.execute("SELECT table_name FROM gpkg_contents WHERE data_type = 'features'").fetchall()
        except sqlite3.Error as e:
            raise GisError(f"{Path(src).name} is not a GeoPackage (no gpkg_contents table)") from e
        for (table,) in tables:
            lay = Layer(name=table, geometry="none", source=f"{src}:{table}")
            row = con.execute("SELECT column_name, srs_id FROM gpkg_geometry_columns WHERE table_name = ?", (table,)).fetchone()
            if not row:
                lay.problem("error", "E03", "the table has no geometry column")
                layers.append(lay)
                continue
            gcol, srs = row
            srow = con.execute("SELECT organization, organization_coordsys_id, definition FROM gpkg_spatial_ref_sys "
                               "WHERE srs_id = ?", (srs,)).fetchone()
            try:
                if srow and str(srow[0]).upper() == "EPSG":
                    lay.crs = crs_from_epsg(int(srow[1]))
                elif srow:
                    lay.crs = parse_wkt(srow[2] or "")
                else:
                    raise GisError(f"the coordinate system (srs_id {srs}) is not described in the GeoPackage")
            except GisError as e:
                lay.problem("error", "E05", f"{e}. Reproject the layer to WGS 84 or WGS 84 / UTM")
            cur = con.execute(f'SELECT * FROM "{table}"')        # noqa: S608 (table names come from the file's own catalogue)
            cols = [d[0] for d in cur.description]
            lay.fields = [c for c in cols if c != gcol]
            kinds = set()
            for i, rec in enumerate(cur.fetchall(), 1):
                lay.records += 1
                vals = dict(zip(cols, rec))
                blob = vals.pop(gcol, None)
                try:
                    k, geoms = _gpkg_geometry(blob)
                except (GisError, struct.error, ValueError) as e:
                    lay.problem("error", "E13", f"feature {i}: its geometry cannot be read ({e})")
                    continue
                if not geoms:
                    lay.problem("warning", "W20", f"feature {i} has no geometry: left out")
                    continue
                if lay.crs is None:
                    continue
                props = {c: (v.decode("utf-8", "replace") if isinstance(v, bytes) else v) for c, v in vals.items()}
                many = len(geoms) > 1
                for j, g in enumerate(geoms):
                    if k == "polygon":
                        kinds.add("polygon")
                        rings, fixed = [], False
                        for r in g:
                            r, c = _close(np.asarray(r))
                            fixed |= c
                            lat, lon = lay.crs.to_latlon(r[:, 0], r[:, 1])
                            rings.append([(float(a), float(b)) for a, b in zip(lat, lon)])
                        lay.features.append(GFeature("polygon", rings, props, i, j + 1 if many else 0, fixed))
                    elif k in ("line", "point"):
                        kinds.add(k)
                        lat, lon = lay.crs.to_latlon(g[:, 0], g[:, 1])
                        lay.features.append(GFeature(k, [(float(a), float(b)) for a, b in zip(lat, lon)], props, i, j + 1 if many else 0))
                    else:
                        lay.problem("error", "E09", f"feature {i}: a collection of mixed geometries is not read")
            lay.geometry = kinds.pop() if len(kinds) == 1 else ("mixed" if kinds else "none")
            layers.append(lay)
    finally:
        con.close()
    return layers


# ---------- KML with folders ----------

def _kml_clean(text: str) -> ET.Element:
    text = re.sub(r'\sxmlns(:\w+)?="[^"]+"', "", text)
    text = re.sub(r"<(/?)\w+:", r"<\1", text)
    text = re.sub(r"\s\w+:(\w+)=", r" \1=", text)
    return ET.fromstring(text)


def _kml_pts(s: str | None) -> list:
    out = []
    for tok in (s or "").split():
        q = tok.split(",")
        if len(q) >= 2:
            try:
                out.append((float(q[1]), float(q[0])))
            except ValueError:
                continue
    return out


def _placemark(pm: ET.Element, rec: int) -> list:
    props = {}
    for d in pm.iter("Data"):
        props[d.get("name") or ""] = (d.findtext("value") or "").strip() or None
    for d in pm.iter("SimpleData"):
        props[d.get("name") or ""] = (d.text or "").strip() or None
    nm = (pm.findtext("name") or "").strip()
    if nm and "name" not in {k.lower() for k in props}:
        props["Name"] = nm
    desc = (pm.findtext("description") or "").strip()
    if desc and "description" not in {k.lower() for k in props} and "<" not in desc:
        props["Description"] = desc
    feats = []
    geoms = [g for g in pm.iter() if g.tag in ("Point", "LineString", "Polygon")]
    for j, g in enumerate(geoms):
        part = j + 1 if len(geoms) > 1 else 0
        if g.tag == "Point":
            c = _kml_pts(g.findtext("coordinates"))
            if c:
                feats.append(GFeature("point", c[:1], props, rec, part))
        elif g.tag == "LineString":
            c = _kml_pts(g.findtext("coordinates"))
            feats.append(GFeature("line", c, props, rec, part))
        else:
            rings, fixed = [], False
            outer = g.find("outerBoundaryIs")
            if outer is not None:
                rings.append(_kml_pts(outer.findtext(".//coordinates")))
            for inner in g.findall("innerBoundaryIs"):
                rings.append(_kml_pts(inner.findtext(".//coordinates")))
            closed = []
            for r in rings:
                if r and r[0] != r[-1]:
                    r = r + [r[0]]
                    fixed = True
                closed.append(r)
            feats.append(GFeature("polygon", closed, props, rec, part, fixed))
    return feats


def read_kml_layers(text: str, source: str) -> list:
    """A KML document's top-level folders as layers (a document without folders is one layer). Attributes come from
    ExtendedData (Data or SimpleData), with the placemark's name and description."""
    try:
        root = _kml_clean(text)
    except ET.ParseError as e:
        raise GisError(f"{Path(source).name}: the KML cannot be read ({e})") from e
    doc = root.find("Document") if root.tag != "Document" else root
    doc = doc if doc is not None else root
    folders = doc.findall("Folder")
    while len(folders) == 1 and folders[0].findall("Folder") and not folders[0].findall("Placemark"):
        folders = folders[0].findall("Folder")             # a single folder that only holds folders: look inside
    groups = [((f.findtext("name") or "").strip() or f"Folder {i + 1}", f) for i, f in enumerate(folders)]
    loose = doc.findall("Placemark")
    if not groups or loose:
        groups.append(((doc.findtext("name") or Path(source).stem).strip(), None))
    layers = []
    for name, el in groups:
        lay = Layer(name=name, geometry="none", crs=GEOGRAPHIC, source=f"{source}:{name}")
        pms = list(el.iter("Placemark")) if el is not None else loose
        keys: list = []
        kinds = set()
        for i, pm in enumerate(pms, 1):
            fs = _placemark(pm, i)
            if not fs:
                lay.problem("warning", "W20", f"placemark {i} has no point, line or polygon: left out")
            for f in fs:
                kinds.add(f.kind)
                for k in f.props:
                    if k not in keys:
                        keys.append(k)
            lay.features.extend(fs)
        lay.records = len(pms)
        lay.fields = keys
        lay.geometry = kinds.pop() if len(kinds) == 1 else ("mixed" if kinds else "none")
        layers.append(lay)
    return layers


# ---------- writing shapefiles ----------

def _dbf_bytes(fields: list, rows: list) -> bytes:
    """fields: (name, type "C" or "N", length, decimals); rows: dicts."""
    header_len = 32 + 32 * len(fields) + 1
    rec_len = 1 + sum(f[2] for f in fields)
    out = io.BytesIO()
    import datetime as _dt
    today = _dt.date.today()
    out.write(struct.pack("<BBBBIHH20x", 3, today.year - 1900, today.month, today.day, len(rows), header_len, rec_len))
    for name, typ, length, dec in fields:
        out.write(struct.pack("<11sc4xBB14x", name.encode("ascii")[:10], typ.encode("ascii"), length, dec))
    out.write(b"\r")
    for r in rows:
        out.write(b" ")
        for name, typ, length, dec in fields:
            v = r.get(name)
            if typ == "N":
                if v is None or v == "":
                    s = " " * length
                else:
                    s = (f"{float(v):.{dec}f}" if dec else f"{int(round(float(v)))}").rjust(length)[:length]
                out.write(s.encode("ascii"))
            else:
                b = ("" if v is None else str(v)).encode("utf-8")[:length]
                while True:                              # never cut a character in two
                    try:
                        b.decode("utf-8")
                        break
                    except UnicodeDecodeError:
                        b = b[:-1]
                out.write(b.ljust(length, b" "))
    out.write(b"\x1a")
    return out.getvalue()


def write_shapefile(stem: Path, geometry: str, features: list, fields: list, crs: Crs) -> list:
    """Write stem.shp, .shx, .dbf, .prj and .cpg. features: GFeature-like objects of the one geometry given ("point",
    "line" or "polygon"), in latitude and longitude, with props holding the field values. Returns the paths written."""
    stem = Path(stem)
    code = {"point": 1, "line": 3, "polygon": 5}[geometry]
    recs = []
    allx, ally = [], []
    for f in features:
        if geometry == "point":
            x, y = crs.from_latlon([f.coords[0][0]], [f.coords[0][1]])
            body = struct.pack("<i2d", 1, float(np.atleast_1d(x)[0]), float(np.atleast_1d(y)[0]))
            allx.append(float(np.atleast_1d(x)[0]))
            ally.append(float(np.atleast_1d(y)[0]))
        else:
            rings = f.coords if geometry == "polygon" else [f.coords]
            arrs = []
            for k, r in enumerate(rings):
                a = np.asarray(r, dtype=float)
                x, y = crs.from_latlon(a[:, 0], a[:, 1])
                xy = np.column_stack([np.atleast_1d(x), np.atleast_1d(y)])
                if geometry == "polygon":
                    if (xy[0] != xy[-1]).any():
                        xy = np.vstack([xy, xy[:1]])
                    clockwise = _signed_area(xy) < 0
                    if (k == 0) != clockwise:            # outline clockwise, holes counter-clockwise
                        xy = xy[::-1]
                arrs.append(xy)
            pts = np.vstack(arrs)
            allx.extend(pts[:, 0].tolist())
            ally.extend(pts[:, 1].tolist())
            idx, n = [], 0
            for a in arrs:
                idx.append(n)
                n += len(a)
            body = struct.pack("<i4d2i", code, pts[:, 0].min(), pts[:, 1].min(), pts[:, 0].max(), pts[:, 1].max(),
                               len(arrs), len(pts))
            body += struct.pack(f"<{len(idx)}i", *idx) + pts.astype("<f8").tobytes()
        recs.append(body)
    bbox = (min(allx), min(ally), max(allx), max(ally)) if allx else (0.0, 0.0, 0.0, 0.0)

    def header(length_words: int) -> bytes:
        return struct.pack(">i5ii", 9994, 0, 0, 0, 0, 0, length_words) + struct.pack("<2i4d4d", 1000, code, *bbox, 0, 0, 0, 0)

    shp, shx = io.BytesIO(), io.BytesIO()
    off = 50
    shx_body = io.BytesIO()
    shp_body = io.BytesIO()
    for i, b in enumerate(recs, 1):
        shx_body.write(struct.pack(">2i", off, len(b) // 2))
        shp_body.write(struct.pack(">2i", i, len(b) // 2) + b)
        off += 4 + len(b) // 2
    shp.write(header(50 + len(shp_body.getvalue()) // 2))
    shp.write(shp_body.getvalue())
    shx.write(header(50 + 4 * len(recs)))
    shx.write(shx_body.getvalue())
    stem.parent.mkdir(parents=True, exist_ok=True)
    out = []
    for ext, data in ((".shp", shp.getvalue()), (".shx", shx.getvalue()),
                      (".dbf", _dbf_bytes(fields, [f.props for f in features])),
                      (".prj", crs.wkt().encode("ascii")), (".cpg", b"UTF-8")):
        p = stem.with_suffix(ext)
        p.write_bytes(data)
        out.append(p)
    return out
