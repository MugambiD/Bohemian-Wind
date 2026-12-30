"""The restrictions register of a project: one file of its own, its revisions, and every change made to it.

    constraints/YYYYMMDD_CODE_Restrictions_RevNN.geojson

One entry a restriction, with every field of environment.restrictions.FIELDS, and its outline where it has one. It is GeoJSON: plain
text that needs no library, that QGIS opens as a layer with all its fields, and that QGIS neither locks nor changes by looking at it.
Beside the entries the file keeps its changes: when, which entry, what was done, and the entry as it stood before.

A revision ends when its user closes a milestone and names it. The file stays as it is from then on, and the next revision begins with
the same entries. In between, entries change one by one in the newest file. An ID is never given twice.

Nothing here touches the site baseline: an entry points to its features by their IDs.

Projects of an earlier version hold "stated distances" with their settings. Opening such a project writes nothing: its stated
distances are read as entries, and the first change writes the file. The entries that are such a distance also stay where the earlier
version looks for them, so that no land comes free when it opens the project.

A file that cannot be read is an error, never an empty register.

[COMPLIANCE] A record of what others have set, prepared by the user, with the paper each entry rests on. It never says that a legal,
professional or financing requirement is met.
"""
from __future__ import annotations

import copy
import csv
import datetime as _dt
import hashlib
import json
import re
from pathlib import Path

from . import jsonout, paths
from .environment import baseline as bl
from .environment import restrictions as R
from .project import ProjectError

FORMAT = "1"
SUFFIX = ".geojson"
NAME_RE = re.compile(r"^(?P<date>\d{8})_(?P<code>[A-Za-z0-9][A-Za-z0-9-]*)_Restrictions_Rev(?P<rev>\d{2,3})\.geojson$", re.IGNORECASE)
NOTICE = ("A record of restrictions prepared by its user, with the paper each one rests on. It does not say that anything a law, an authority or a financier asks for has been met. "
          "It is not an environmental impact assessment, and not for financing decisions.")
COLUMN = {k: c for k, c, _ in R.FIELDS}
_LISTS = {"limit": R.LIMITS, "form": R.FORMS, "from": R.FROM, "to": R.TO, "set_by": R.SET_BY, "maturity": R.MATURITY, "status": R.STATUS, "domain": R.DOMAINS, "confidential": R.CONFIDENTIAL}
_READ: dict = {}


# ---------- one entry as a row of the file ----------

def words(r: dict) -> dict:
    """An entry as the columns of a table, in words a person reads: {column: value}."""
    out = {}
    for k, col, _ in R.FIELDS:
        v = r.get(k)
        if k == "features":
            v = "; ".join(v or [])
        elif k == "applies":
            v = "; ".join(["all works"] if R.ALL_WORKS in v else [R.WORKS[x] for x in v])
        elif k in ("known", "sloped"):
            v = "yes" if v else "no"
        elif k == "stage":
            v = "" if v is None else f"{v} {R.STAGES[v]}"
        elif k == "domain":
            v = f"{v} {R.DOMAINS[v]}" if v else ""
        elif k == "datum":
            v = R.DATUM[v] if v and r["form"] in ("surface", "volume") else ""
        elif k == "unit":
            v = R.UNITS.get(v, v)
        elif k in _LISTS:
            v = R._say(_LISTS[k][v]) if v else ""                         # noqa: SLF001
        out[col] = v
    return out


def _lonlat(kind: str, coords: list) -> list:
    if kind == "polygon":
        return [[[p[1], p[0]] for p in ring] for ring in coords]
    pts = [[p[1], p[0]] for p in coords]
    return pts[0] if kind == "point" else pts


_GEO = {"point": "Point", "line": "LineString", "polygon": "Polygon"}
_KIND = {v: k for k, v in _GEO.items()}


def geometry(shapes: list) -> dict | None:
    parts = [{"type": _GEO[s["kind"]], "coordinates": _lonlat(s["kind"], s["coords"])} for s in shapes]
    if not parts:
        return None
    if len(parts) == 1:
        return parts[0]
    kinds = {p["type"] for p in parts}
    return {"type": f"Multi{kinds.pop()}", "coordinates": [p["coordinates"] for p in parts]} if len(kinds) == 1 else {"type": "GeometryCollection", "geometries": parts}


def shapes_of(geo: dict | None, features: list | None = None) -> list:
    """The places of an entry from its geometry; features: the ID each part belongs to, "" for one of its own."""
    if not geo:
        return []
    t = geo.get("type") or ""
    parts = geo.get("geometries") or [] if t == "GeometryCollection" else [{"type": t[5:], "coordinates": c} for c in geo.get("coordinates") or []] if t.startswith("Multi") else [geo]
    out = []
    for k, p in enumerate(parts):
        kind = _KIND.get(p.get("type"))
        if kind is None:
            raise R.RestrictionError(f"A shape of the kind {p.get('type')} is not understood.")
        c = p["coordinates"]
        ll = [[(q[1], q[0]) for q in ring] for ring in c] if kind == "polygon" else [(q[1], q[0]) for q in ([c] if kind == "point" else c)]
        out.append({"kind": kind, "coords": ll, "feature": (features[k] if features and k < len(features) else "")})
    return out


def shape_of(r: dict) -> str:
    """Which feature each part of an entry's outline belongs to; "-" for one of its own."""
    return "; ".join(s["feature"] or "-" for s in r["shapes"]) if any(s["feature"] for s in r["shapes"]) else ""


def _parts_of(text) -> list | None:
    return [("" if x.strip() == "-" else x.strip()) for x in str(text).split(";")] if str(text or "").strip() else None


def wkt(geo: dict | None) -> str:
    """An outline as text for a table; QGIS reads a table with such a column as a map."""
    if not geo:
        return ""
    if geo["type"] == "GeometryCollection":
        return f"GEOMETRYCOLLECTION ({', '.join(wkt(g) for g in geo['geometries'])})"

    def level(c) -> str:
        return f"{c[0]!r} {c[1]!r}" if isinstance(c[0], (int, float)) else "(" + ", ".join(level(x) for x in c) + ")"
    c = geo["coordinates"]
    return f"{geo['type'].upper()} " + (f"({level(c)})" if geo["type"] == "Point" else level(c))


def from_wkt(text: str) -> dict:
    """The outline of a table's column, as geometry. ValueError where it cannot be read."""
    t = text.strip()
    m = re.match(r"^([A-Za-z]+)\s*(?:Z|M|ZM)?\s*(\(.*\))$", t, re.DOTALL)
    names = {x.upper(): x for x in ("Point", "LineString", "Polygon", "MultiPoint", "MultiLineString", "MultiPolygon", "GeometryCollection")}
    if not m or m.group(1).upper() not in names:
        raise ValueError("the outline is not one QGIS writes (POINT, LINESTRING, POLYGON ...)")
    kind, body = names[m.group(1).upper()], m.group(2)
    if kind == "GeometryCollection":
        parts, depth, start = [], 0, 0
        inner = body[1:-1]
        for i, ch in enumerate(inner):
            depth += (ch == "(") - (ch == ")")
            if ch == "," and depth == 0:
                parts.append(inner[start:i])
                start = i + 1
        return {"type": kind, "geometries": [from_wkt(x) for x in [*parts, inner[start:]]]}
    js = re.sub(r"(-?\d[\d.eE+-]*)\s+(-?\d[\d.eE+-]*)(?:\s+-?\d[\d.eE+-]*)*", r"[\1,\2]", body).replace("(", "[").replace(")", "]")
    c = json.loads(js)
    if kind == "Point":
        c = c[0]
    if kind == "MultiPoint" and c and isinstance(c[0][0], list):
        c = [x[0] for x in c]
    return {"type": kind, "coordinates": c}


def feature_of(r: dict) -> dict:
    p = words(r)
    if shape_of(r):
        p["shape_of"] = shape_of(r)
    return {"type": "Feature", "id": r["id"], "properties": p, "geometry": geometry(r["shapes"])}


def columns(row: dict) -> dict:
    """A row of a table, by whatever name of a column it uses (ours, the ten letters a shapefile leaves, or the field), as fields."""
    names = {}
    for k, col, _ in R.FIELDS:
        names.update({k: k, col: k})
    for k, col, _ in R.FIELDS:
        names.setdefault(col[:10], k)
    names.update({"lat": "lat", "latitude": "lat", "lon": "lon", "longitude": "lon", "distance_m": "value", "distance": "value", "place": "name", "who": "office", "document": "paper", "feature": "features", "kind": "kind", "coords": "coords", "outline": "outline", "wkt": "outline", "shape_of": "shape_of"})
    out = {}
    for c, v in row.items():
        k = names.get(re.sub(r"[^a-z0-9]+", "_", str(c).strip().lower()).strip("_"))
        if k and (v not in (None, "") or k not in out):
            out[k] = v
    return out


def from_feature(f: dict) -> dict:
    p = dict(f.get("properties") or {})
    d = columns(p)
    d["shapes"] = shapes_of(f.get("geometry"), _parts_of(p.get("shape_of")))
    return R.read(d)


# ---------- the file ----------

def parse_name(name: str) -> dict | None:
    m = NAME_RE.match(name)
    return {"date": m.group("date"), "code": m.group("code"), "rev": int(m.group("rev"))} if m else None


def _folder(project) -> Path:
    return project.folder / "constraints"


def files(project) -> list:
    """Every revision the project keeps, the newest last: [(revision, path)]."""
    f = _folder(project)
    return sorted((nm["rev"], p) for p in (f.iterdir() if f.is_dir() else []) if p.is_file() for nm in [parse_name(p.name)] if nm)


def file_now(project) -> Path | None:
    """The file in use: the one the settings name, or, where an earlier version of the program dropped that line, the newest there is."""
    kept = ((project.s.get("study") or {}).get("register") or {}).get("file")
    if kept:
        return project.folder / kept
    got = files(project)
    return got[-1][1] if got else None


def _mark(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def load_file(path) -> dict:
    """One register file: {"records", "changes", "milestone", "begun", "ids"}. Raises ProjectError with what is wrong."""
    p = Path(path)
    try:
        st = p.stat()
        key = (str(p), st.st_mtime_ns, st.st_size)
        if _READ.get("key") == key:
            return copy.deepcopy(_READ["got"])
        d = json.loads(p.read_text(encoding="utf-8-sig"))
        if not isinstance(d, dict) or d.get("type") != "FeatureCollection":
            raise ValueError("it is not a table of restrictions")
    except (OSError, ValueError) as e:
        raise ProjectError(f"The restrictions register {p.name} could not be read ({e}). Until it can be read the program works out no land: put the file back from a copy.") from e
    rows, ids = [], set()
    for k, f in enumerate(d.get("features") or [], 1):
        called = str((f.get("properties") or {}).get("id") or f.get("id") or f"entry {k}")
        try:
            r = from_feature(f)
        except (bl.BaselineError, KeyError, TypeError, ValueError, IndexError) as e:
            raise ProjectError(f"The restrictions register {p.name}, {called}: {e}") from e
        r["id"] = r["id"] or called
        if r["id"] in ids:
            raise ProjectError(f"The restrictions register {p.name} holds the ID {r['id']} twice.")
        ids.add(r["id"])
        rows.append(r)
    ch = d.get("changes") or []
    got = {"records": rows, "changes": ch, "milestone": d.get("milestone") or None, "begun": str(d.get("begun") or ""), "ids": sorted(ids | {str(x) for x in d.get("ids") or []} | {str(c.get("id")) for c in ch})}
    _READ.update(key=key, got=copy.deepcopy(got))
    return got


def write_file(path, got: dict) -> None:
    p = Path(path)
    d = {"type": "FeatureCollection", "name": p.stem, "bohemian_wind_restrictions": FORMAT, "notice": NOTICE, "begun": got["begun"], "milestone": got["milestone"], "ids": got["ids"],
         "features": [feature_of(r) for r in got["records"]], "changes": got["changes"]}
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    tmp.write_text(jsonout.dumps(d, indent=1), encoding="utf-8")
    paths.put_in_place(tmp, p)


# ---------- the register of a project ----------

def _held(project) -> list:
    return copy.deepcopy((project.s.get("study") or {}).get("stated") or [])


def _same_land(a: dict, c: dict) -> bool:
    return json.dumps([a["kind"], a["coords"], float(a["distance_m"])]) == json.dumps([c["kind"], c["coords"], float(c["distance_m"])])


def register(project) -> dict:
    """The register as it stands: {"file" (None before the first change), "rev", "date", "records", "changes", "milestone", "begun", "ids"}."""
    p, b = file_now(project), None
    held = _held(project)
    if p is None:
        if held:
            b = project.baseline()
        recs = [R.from_stated(s, b) for s in held]
        return {"file": None, "rev": 0, "date": "", "records": recs, "changes": [], "milestone": None, "begun": "", "ids": [r["id"] for r in recs]}
    got = load_file(p)
    nm = parse_name(p.name) or {"rev": 1, "date": ""}
    # what an earlier version of the program entered or corrected since: taken in, so that no land comes free
    mine = {r["id"]: k for k, r in enumerate(got["records"])}
    known, mark = ((project.s.get("study") or {}).get("register") or {}).get("mark"), _mark(p) if held else ""      # no mark: an earlier version has saved the project since
    for s in held:
        k = mine.get(s["id"])
        if k is None:
            if s["id"] in got["ids"] and known == mark:
                continue                                             # taken out of the register since
            b = b or project.baseline()
            got["records"].append(R.from_stated(s, b))
            got["ids"].append(s["id"])
        elif known in (None, mark) and R.is_plain(got["records"][k]) and not _same_land(R.to_stated(got["records"][k]), s):
            b = b or project.baseline()
            new = R.from_stated(s, b)
            got["records"][k] = {**got["records"][k], "value": new["value"], "shapes": new["shapes"], "features": new["features"]}
    return {"file": p, "rev": nm["rev"], "date": nm["date"], **got}


def records(project, b: bl.Baseline | None = None) -> list:
    """The entries as they stand, with the outlines their features have in the baseline as it is now."""
    rows = register(project)["records"]
    if not rows:
        return []
    return R.now(rows, b if b is not None else project.baseline())


def _others(rows: list) -> str:
    """A mark of the entries that keep land clear and are more than a plain distance: when it changes, a layout is out of date."""
    kept = [[r[k] for k in ("id", "limit", "form", "value", "formula", "bearing_from", "bearing_to", "height_m", "height_low_m", "height_a_m", "height_b_m", "datum", "feature_height_m", "from", "to")]
            + [[[s["kind"], s["coords"], s["feature"]] for s in r["shapes"]]] for r in rows if R.kept_by_layout(r) and not R.is_plain(r)]
    return hashlib.sha256(json.dumps(kept, default=str).encode()).hexdigest()[:16] if kept else ""


def sync(project, reg: dict, save: bool = True) -> None:
    """What the settings of the project hold of the register: the file's name, a mark of it, and the plain distances where an earlier
    version of the program looks for them."""
    d = dict(project.s.get("study") or {})
    d["stated"] = [R.to_stated(r) for r in reg["records"] if R.is_plain(r)]
    d["register"] = {"file": project.rel(reg["file"]), "mark": _mark(reg["file"]), "others": _others(reg["records"])}
    if not d["stated"]:
        d.pop("stated")
    project.s["study"] = d
    if save:
        project.save()


def refresh(project) -> bool:
    """Take in a register file that was changed outside the program (in QGIS, or by hand). True when it had changed."""
    p = file_now(project)
    if p is None or not p.is_file():
        return False
    if ((project.s.get("study") or {}).get("register") or {}).get("mark") == _mark(p):
        return False
    sync(project, register(project), save=False)
    return True


def _put(project, reg: dict) -> None:
    write_file(reg["file"], reg)
    sync(project, reg)


def _begin(project, reg: dict) -> dict:
    """The register with a file to write to: the first change makes revision 1."""
    if reg["file"] is not None:
        return reg
    from . import baselines  # noqa: PLC0415
    today = _dt.date.today()
    b = project.baseline()
    code = ((b.name or bl.parse_name(b.path.name) or {}).get("code") if b is not None else None) or baselines._code(project)      # noqa: SLF001
    rev = max([0, *[r for r, _ in files(project)]]) + 1
    return {**reg, "file": project.path("constraints", f"{today:%Y%m%d}_{code}_Restrictions_Rev{rev:02d}{SUFFIX}"), "rev": rev, "date": f"{today:%Y%m%d}", "begun": f"{today:%Y-%m-%d}"}


def _stamp() -> str:
    return _dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _change(what: str, r: dict, was: dict | None, note: str = "") -> dict:
    return {"at": _stamp(), "id": r["id"], "name": r["name"], "what": what, **({"note": note} if note else {}), "was": feature_of(was) if was is not None else None}


def _new_id(reg: dict, prefix: str) -> str:
    used = set(reg["ids"]) | {r["id"] for r in reg["records"]}
    k = 1 + max([int(m.group(1)) for x in used for m in [re.fullmatch(rf"{prefix}(\d+)", x)] if m], default=0)
    return f"{prefix}{k}"


def put(project, d: dict, note: str = "", prefix: str = "R") -> dict:
    """Add an entry, or change the one with its ID. d: fields as a form or a table gives them; a change gives only what is new."""
    b = project.baseline()
    reg = _begin(project, register(project))
    rid = str(d.get("id") or "").strip()
    k = next((i for i, r in enumerate(reg["records"]) if r["id"] == rid), None) if rid else None
    was = copy.deepcopy(reg["records"][k]) if k is not None else None
    try:
        r = R.read(merged(was, d), b)
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e
    if was is None:
        if rid and rid in reg["ids"]:
            raise ProjectError(f"The ID {rid} was used before, for an entry that has been taken out. IDs are not given twice: leave it empty.")
        r["id"] = rid or _new_id(reg, prefix)
        reg["records"].append(r)
        reg["ids"].append(r["id"])
        reg["changes"].append(_change("added", r, None, note))
    else:
        if feature_of(r) == feature_of(was):
            return r
        reg["records"][k] = r
        what = "settled" if was["status"] != r["status"] and r["settled_by"] else "changed"
        reg["changes"].append(_change(what, r, was, note))
    _put(project, reg)
    return r


def merged(was: dict | None, d: dict) -> dict:
    """An entry with some of its fields changed, as fields to be read again."""
    if was is None:
        return d
    out = {**{k: v for k, v in was.items() if k != "shapes"}, **d}
    if not (d.get("coords") or d.get("shapes") or d.get("lat") not in (None, "")):
        keep = {str(x) for x in R.ids_of(out.get("features"))}
        out["shapes"] = [s for s in was["shapes"] if not s["feature"] or s["feature"] in keep]
    return out


def drop(project, rid: str, note: str = "") -> dict:
    """Take an entry out. It stays in the list of changes, as it stood."""
    reg = _begin(project, register(project))
    k = next((i for i, r in enumerate(reg["records"]) if r["id"] == rid), None)
    if k is None:
        raise ProjectError(f"The register has no entry called {rid}.")
    r = reg["records"].pop(k)
    reg["changes"].append(_change("taken out", r, r, note))
    _put(project, reg)
    return r


def settle(project, rid: str, status: str, paper: str = "", note: str = "") -> dict:
    """A person says where an entry stands: active, disputed, or superseded by a paper."""
    return put(project, {"id": rid, "status": status, "settled_by": paper}, note)


def close_milestone(project, name: str, stage=None) -> dict:
    """The present revision ends with the name of a milestone, and stays as it is. The next one begins with the same entries."""
    name = str(name or "").strip()[:120]
    if not name:
        raise ProjectError("Name the milestone, such as scoping, or draft assessment received.")
    reg = _begin(project, register(project))
    if not reg["records"] and not reg["changes"]:
        raise ProjectError("The register is empty: there is nothing to close yet.")
    today = _dt.date.today()
    try:
        no = R.stage_no(stage)
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e
    reg["milestone"] = {"name": name, "date": f"{today:%Y-%m-%d}", "stage": no}
    write_file(reg["file"], reg)
    nm = parse_name(reg["file"].name)
    rev = max(r for r, _ in files(project)) + 1
    new = {**reg, "file": reg["file"].with_name(f"{today:%Y%m%d}_{nm['code']}_Restrictions_Rev{rev:02d}{SUFFIX}"), "rev": rev, "begun": f"{today:%Y-%m-%d}", "changes": [], "milestone": None}
    _put(project, new)
    return {"closed": reg["file"].name, "milestone": name, "file": project.rel(new["file"]), "rev": rev, "records": len(new["records"])}


def history(project) -> list:
    """The revisions of the register, the newest last."""
    now, out = file_now(project), []
    for rev, p in files(project):
        try:
            got = load_file(p)
        except ProjectError as e:
            out.append({"file": project.rel(p), "name": p.name, "rev": rev, "trouble": str(e), "now": p == now})
            continue
        out.append({"file": project.rel(p), "name": p.name, "rev": rev, "begun": got["begun"], "milestone": got["milestone"], "records": len(got["records"]), "changes": len(got["changes"]), "now": p == now})
    return out


def earlier(project, rid: str) -> list:
    """How an entry stood before, the oldest first: [{"at", "rev", "what", "note", "was" (an entry, or None before it was there)}]."""
    out = []
    for rev, p in files(project):
        for c in load_file(p)["changes"]:
            if str(c.get("id")) == rid:
                out.append({"at": c.get("at") or "", "rev": rev, "what": c.get("what") or "", "note": c.get("note") or "", "was": from_feature(c["was"]) if c.get("was") else None})
    return out


# ---------- a table brought as a file ----------

def read_table(path, b: bl.Baseline | None = None) -> list:
    """The entries of a table (CSV, Excel) or a map file (GeoJSON, shapefiles in a zip, GeoPackage, KMZ), each checked. Nothing is taken
    when a row is wrong: every one that is, is named."""
    from . import gis, tables  # noqa: PLC0415
    p = Path(path)
    if not p.is_file():
        raise ProjectError(f"Not found: {p}")
    ext, given = p.suffix.lower(), []
    try:
        if ext in (".geojson", ".json"):
            d = json.loads(p.read_text(encoding="utf-8-sig"))
            for f in d.get("features") or []:
                pr = f.get("properties") or {}
                given.append({**columns(pr), "shapes": shapes_of(f.get("geometry"), _parts_of(pr.get("shape_of")))})
        elif ext in (".zip", ".gpkg", ".kmz", ".kml", ".shp"):
            for lay in gis.read_layers(p):
                given += [{**columns(f.props), "shapes": [{"kind": f.kind, "coords": f.coords, "feature": ""}]} for f in lay.features]
        else:
            for r in tables.rows(p):
                g = columns(r)
                given.append({**g, "shapes": shapes_of(from_wkt(g["outline"]), _parts_of(g.get("shape_of")))} if str(g.get("outline") or "").strip() else g)
    except (gis.GisError, tables.TableError, OSError, ValueError, KeyError, TypeError) as e:
        raise ProjectError(f"{p.name} could not be read: {e}") from e
    from . import confidential  # noqa: PLC0415
    ours = (confidential.WITHHELD, confidential.CELLS, confidential.SAID)          # what a file that was written out says in the place of a confidential entry
    given = [g for g in given if any(v not in (None, "", []) for v in g.values()) and not str(g.get("name") or "").startswith(ours)]
    if not given:
        raise ProjectError(f"{p.name} holds no restriction.")
    out, bad = [], []
    for k, g in enumerate(given, 1):
        try:
            out.append(R.read(g, b))
        except bl.BaselineError as e:
            bad.append(f"row {k}{' (' + str(g['name']) + ')' if g.get('name') else ''}: {e}")
    if bad:
        raise ProjectError(f"{p.name} was not taken, and nothing has changed. " + " ".join(bad[:6]) + (f" And {len(bad) - 6} more." if len(bad) > 6 else ""))
    ids = [r["id"] for r in out if r["id"]]
    twice = sorted({i for i in ids if ids.count(i) > 1})
    if twice:
        raise ProjectError(f"{p.name} was not taken: the ID {twice[0]} is there twice.")
    return out


def bring(project, path) -> dict:
    """Entries from a file join the register: a new ID is a new entry, and one that is there already is corrected. One change each."""
    rows = read_table(path, project.baseline())
    reg = _begin(project, register(project))
    at = {r["id"]: k for k, r in enumerate(reg["records"])}
    gone = [r["id"] for r in rows if r["id"] and r["id"] not in at and r["id"] in reg["ids"]]
    if gone:
        raise ProjectError(f"{Path(path).name} was not taken: the ID {gone[0]} was used before, for an entry that has been taken out. IDs are not given twice.")
    new = changed = 0
    for r in rows:
        if r["id"] in at:
            was = reg["records"][at[r["id"]]]
            if feature_of(was) == feature_of(r):
                continue
            reg["records"][at[r["id"]]] = r
            reg["changes"].append(_change("changed", r, was, f"from {Path(path).name}"))
            changed += 1
        else:
            r["id"] = r["id"] or _new_id(reg, "R")
            reg["records"].append(r)
            reg["ids"].append(r["id"])
            reg["changes"].append(_change("added", r, None, f"from {Path(path).name}"))
            new += 1
    if new or changed:
        _put(project, reg)
    return {"new": new, "changed": changed, "records": len(reg["records"])}


def template_csv(example: bool = False) -> str:
    """An empty table with every column, or the same with the entries of the invented site."""
    from .environment import invented_site  # noqa: PLC0415
    return table(invented_site.records() if example else [])


# ---------- checked, and written out ----------

def check(project, today: _dt.date | None = None) -> list:
    """What a reader of the register has to know, line by line: [{"id", "name", "what", "text"}]. No verdict: what is not known, disputed,
    past its date, only recorded, or points to a feature the baseline does not hold."""
    today = today or _dt.date.today()
    soon = (project.s.get("study") or {}).get("soon_days") or R.SOON_DAYS
    b = project.baseline()
    there = {i.id for i in b.items} if b is not None else set()
    out = []
    for r in records(project, b):
        def add(what: str, text: str, r=r) -> None:
            out.append({"id": r["id"], "name": r["name"], "what": what, "text": text})
        if r["status"] == "superseded":
            continue
        lost = [f for f in r["features"] if f not in there]
        if lost:
            add("feature", f"The baseline holds no feature {', '.join(lost)}: the entry keeps the place it was set for.")
        ok, why = R.how(r)
        if not r["known"]:
            add("not known", R.NOT_KNOWN + (f" {r['ask']}" if r["ask"] else "") + f". {r['asked'].capitalize()}.")
        elif not ok:
            add("recorded", f"{R.RECORDED[0].upper()}{R.RECORDED[1:]}: {why}.")
        if r["status"] == "disputed":
            add("disputed", "Disputed. The layout keeps it until a person settles it and names the paper.")
        when = R.in_time(r, today, soon)
        if when["state"] in ("past its date", "ends soon"):
            add("date", f"Valid until {r['until']}: {when['state'] if when['state'] == 'past its date' else str(when['days']) + ' days left'}.")
        if not r["paper"] and r["set_by"] != "developer":
            add("paper", "No paper is named.")
        if not r["domain"]:
            add("domain", "It has no domain yet.")
    return out


def table(rows: list, v=None, places: dict | None = None) -> str:
    """The entries as a table for a spreadsheet, every field a column, with the outline as text at the end. v, places: what stands in the
    place of the confidential entries (confidential.Veil); the last row says how many are not shown."""
    import io  # noqa: PLC0415
    f = io.StringIO()
    w = csv.writer(f, lineterminator="\n")
    cols = [c for _, c, _ in R.FIELDS]
    w.writerow([*cols, "shape_of", "outline"])
    for r in rows:
        p = words(r)
        w.writerow([*("" if p[c] is None else p[c] for c in cols), shape_of(r), wkt(geometry(r["shapes"]))])
    if v is not None and v.entries:
        from . import confidential  # noqa: PLC0415
        name = cols.index(COLUMN["name"])
        bare = lambda ident, text, polys: ["" if k not in (0, name) else ident if k == 0 else text for k in range(len(cols))] + ["", wkt(geometry([{"kind": "polygon", "coords": q, "feature": ""} for q in polys])) if polys else ""]      # noqa: E731
        w.writerows([bare(q["code"], confidential.WITHHELD, q["polygons"]) for q in places["areas"]])
        if places["cells"]:
            w.writerow(bare("", confidential.CELLS, places["cells"]))
        w.writerow(bare("", v.said, []))
    return f.getvalue()


def main(argv=None, say=print) -> int:
    """bohemian-wind restrictions list FOLDER [--json] | check FOLDER | write FOLDER [--out DIR] | template [--out DIR] [--example]"""
    import argparse  # noqa: PLC0415

    from . import APP_NOTICE  # noqa: PLC0415
    from .project import Project  # noqa: PLC0415
    ap = argparse.ArgumentParser(prog="bohemian-wind restrictions", description="The restrictions register of a project: list it, check it, write it out, or make an empty table.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, text in (("list", "print every entry"), ("check", "print what is not known, disputed, past its date or only recorded"), ("write", "write the register as files for a GIS program and a spreadsheet")):
        q = sub.add_parser(name, help=text)
        q.add_argument("folder", help="the project's folder")
        q.add_argument("--json", action="store_true", help="print the result as JSON")
        if name != "write":
            q.add_argument("--full", action="store_true", help="with the confidential entries too: for yourself, not to pass on")
        if name == "write":
            q.add_argument("--out", help="where to write; default: constraints/assessment in the project")
    q = sub.add_parser("template", help="an empty table with every column")
    q.add_argument("--out", default=".")
    q.add_argument("--example", action="store_true", help="filled with the entries of the invented site")
    a = ap.parse_args(argv)
    if a.cmd == "template":
        f = Path(a.out) / ("restrictions_example.csv" if a.example else "restrictions_empty.csv")
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(template_csv(a.example), encoding="utf-8-sig")
        say(f"{'Invented example' if a.example else 'Empty table'}: {f}")
        return 0
    try:
        p = Project.open(a.folder)
        if a.cmd == "write":
            got = write_out(p, a.out)
            say(json.dumps(got, indent=1, ensure_ascii=False) if a.json else "\n".join([f"Written to {got['folder']}:", *(f"  {x['file']}: {x['what']}" for x in got["files"]), *got["said"], NOTICE]))
            return 0
        from . import confidential  # noqa: PLC0415
        reg, v = register(p), confidential.veil(p, None, records(p, p.baseline()))
        rows, dark = (records(p), "") if a.full or not v.entries else (v.rows, v.said)
        ids = {r["id"] for r in rows}
        if a.cmd == "check":
            found = [x for x in check(p) if x["id"] in ids]
            say(json.dumps({"entries": len(rows), "found": found, "notice": NOTICE, **({"withheld": dark} if dark else {})}, indent=1, ensure_ascii=False) if a.json
                else "\n".join([f"{len(rows)} entries.", *(f"  {x['id']} {x['name']}: {x['text']}" for x in found), *([dark] if dark else []), "Nothing here says whether a requirement is met.", APP_NOTICE]))
            return 0
        if a.json:
            say(json.dumps({"file": reg["file"].name if reg["file"] else None, "entries": [words(r) for r in rows], "revisions": history(p), "notice": NOTICE, **({"withheld": dark} if dark else {})}, indent=1, ensure_ascii=False, default=str))
            return 0
        say(f"{reg['file'].name if reg['file'] else 'The register has no file yet'}: {len(rows)} entries.")
        for r in rows:
            say(f"  {r['id']} {r['name']}: {R.LIMITS[r['limit']][0].lower()}, {R.rule_text(r)}; {R.MATURITY[r['maturity']]}, {R.STATUS[r['status']]}; {R.who_text(r)}" + (f"; {R.paper_text(r)}" if R.paper_text(r) else ""))
        if dark:
            say(dark)
        say(NOTICE)
        return 0
    except ProjectError as e:
        say(str(e))
        return 2


def write_out(project, folder=None) -> dict:
    """The register as files that leave the project: {"folder", "files", "said"}."""
    out = Path(folder) if folder else project.path("constraints", "assessment", "x").parent
    out.mkdir(parents=True, exist_ok=True)
    from . import confidential  # noqa: PLC0415
    b = project.baseline()
    v, places, origin = confidential.veil(project, b, records(project, b)), {"areas": [], "cells": []}, None
    rows = v.rows
    if v.entries:
        try:
            site = project.site()
            origin = (float(site["lat"]), float(site["lon"]))
        except (ProjectError, KeyError, TypeError, ValueError):
            origin = b.origin if b is not None else next(((q[0], q[1]) for e in v.entries if e.record for s in e.record["shapes"] for q in R._flat(s["kind"], s["coords"])), (0.0, 0.0))      # noqa: SLF001
        places = v.places(R.Turbine(*project._tip_rotor(), project.foundation_m()), project.distances(), origin)       # noqa: SLF001
    (out / "restrictions.csv").write_text(table(rows, v, places), encoding="utf-8-sig")
    feats = [feature_of(r) for r in rows]
    for what, polys in [(confidential.WITHHELD, [(q["code"], p) for q in places["areas"] for p in q["polygons"]]), (confidential.CELLS, [(f"C{k}", p) for k, p in enumerate(places["cells"], 1)])]:
        feats += [{"type": "Feature", "id": code, "properties": {"id": code, "name": what}, "geometry": {"type": "Polygon", "coordinates": [[[q[1], q[0]] for q in ring] for ring in p]}} for code, p in polys]
    d = {"type": "FeatureCollection", "name": "restrictions", "notice": NOTICE, **({"withheld": v.said} if v.said else {}), "features": feats}
    (out / "restrictions.geojson").write_text(jsonout.dumps(d, indent=1), encoding="utf-8")
    files_ = [{"file": "restrictions.csv", "what": "Every restriction with every field, for a spreadsheet"}, {"file": "restrictions.geojson", "what": "The same with the outlines, for QGIS"}]
    from . import standards  # noqa: PLC0415
    what = {"four_numbers.csv": "Four published numbers beside the layout", "reviewer_questions.csv": "What a reviewer asks, with the answers and their papers", "conditions_and_promises.csv": "Conditions and promises with their dates"}
    for name, (head, lines) in standards.tables(standards.page(project, rows, True)).items():
        with open(out / name, "w", encoding="utf-8-sig", newline="") as fh:
            w = csv.writer(fh)
            w.writerows([[(NOTICE if name != "reviewer_questions.csv" else f"{standards.EXAMPLES} {standards.NOTICE}") + (f" {v.said}" if v.said else "")], head, *lines])
        files_.append({"file": name, "what": what[name]})
    return {"folder": str(out), "files": files_, "said": [v.said] if v.said else []}
