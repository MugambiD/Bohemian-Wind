"""What the works of a project meet: its roads, cables, line and substation against the restrictions that hold for them, the ground they
open against an allowance, and the levels at homes against a threshold.

Each kind of works is checked by itself. The shapes come from the latest runs of the tools inside the project: the access roads, the
cables and the substation, the straight line to the connection point, and the crane pads. A kind the project does not hold is said to be
not checked, never kept.

A road through an area without turbines is not named. One through an area without any works is, with the metres of it that lie there.

[COMPLIANCE] A comparison of what the user has recorded with what the tools have drawn. No statement that a requirement is met.
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

import numpy as np

from .environment import baseline as bl
from .environment import restrictions as R

STEP_M = 10.0                                         # a line is looked at every so many metres
CHAIN = "design_chain"
CABLES_DRAWN = "strings"                              # of the layouts of cables the tool draws, the one most farms are built with
GROUND = {"roads": "access roads", "cables": "cables between the turbines", "line": "the straight line from the substation to the connection point", "substation": "the substation", "storage": "a battery's place", "temporary": "the crane pads"}


def _runs(project, *tools) -> list:
    """The latest run of each of these tools in the project, the newest first. The folder is the one in the project, wherever that was moved to."""
    from . import workflows  # noqa: PLC0415
    got = [workflows.latest_tool_run(project, t) for t in tools]
    got = [{**r, "folder": str(project.folder / "tools" / re.split(r"[\\/]", str(r.get("folder") or "").rstrip("\\/"))[-1])} for r in got if r]
    return sorted((r for r in got if isinstance(r.get("result"), dict)), key=lambda r: str(r.get("at") or ""), reverse=True)


def _folder(rec: dict, stage: str = "") -> Path:
    d = Path(str(rec.get("folder") or ""))
    if stage and rec.get("tool") == CHAIN:
        got = [x for x in d.iterdir() if x.is_dir() and x.name.endswith(stage)] if d.is_dir() else []
        return got[0] if got else d / stage
    return d


def _features(path: Path) -> list:
    try:
        return list(json.loads(path.read_text(encoding="utf-8")).get("features") or [])
    except (OSError, ValueError, AttributeError):
        return []


def _shape(f: dict) -> dict | None:
    g = f.get("geometry") or {}
    c = g.get("coordinates")
    kind = {"Point": "point", "LineString": "line", "Polygon": "polygon"}.get(g.get("type"))
    if kind is None or not c:
        return None
    ll = [[(p[1], p[0]) for p in ring] for ring in c] if kind == "polygon" else [(p[1], p[0]) for p in ([c] if kind == "point" else c)]
    return {"name": str((f.get("properties") or {}).get("name") or ""), "kind": kind, "coords": ll}


def held(project) -> dict:
    """{kind of works: {"held", "shapes", "from", "at"}} for every kind but the turbines."""
    out = {k: {"held": False, "shapes": [], "from": "", "at": "", "what": GROUND[k]} for k in R.WORKS if k != "turbines"}

    def put(kind: str, feats: list, rec: dict) -> bool:
        shapes = [s for s in (_shape(f) for f in feats) if s]
        if shapes and not out[kind]["held"]:
            out[kind].update(held=True, shapes=shapes, at=str(rec.get("at") or ""), half_m=float((rec.get("inputs") or {}).get("width_m") or 5.0) / 2 if kind == "roads" else 0.0, **{"from": str(rec.get("title") or rec.get("tool") or "")})
        return bool(shapes)
    for rec in _runs(project, "access_roads", CHAIN):
        if put("roads", [f for f in _features(_folder(rec, "Access roads") / "roads.geojson") if (f.get("properties") or {}).get("part") == "Road"], rec):
            break
    for rec in _runs(project, "collector_network", CHAIN):
        feats = _features(_folder(rec, "Cables between the turbines") / "collector.geojson")
        cables = [f for f in feats if (f.get("properties") or {}).get("part") == "Cable"]
        if not cables:
            continue
        names = [(f.get("properties") or {}).get("layout") for f in cables]
        drawn = CABLES_DRAWN if CABLES_DRAWN in names else names[0]
        put("cables", [f for f in cables if (f.get("properties") or {}).get("layout") == drawn], rec)
        put("substation", [f for f in feats if (f.get("properties") or {}).get("name") == "Substation"], rec)
        break
    for rec in _runs(project, CHAIN):
        i, s = rec.get("inputs") or {}, out["substation"]["shapes"]
        if s and i.get("connection_lat") not in (None, "") and i.get("connection_lon") not in (None, ""):
            a, b = s[0]["coords"][0], (float(i["connection_lat"]), float(i["connection_lon"]))
            put("line", [{"properties": {"name": "Line to the connection point"}, "geometry": {"type": "LineString", "coordinates": [[a[1], a[0]], [b[1], b[0]]]}}], rec)
    for rec in _runs(project, "earthworks", CHAIN):
        if put("temporary", [f for f in _features(_folder(rec, "Earthworks") / "earthworks.geojson") if (f.get("properties") or {}).get("part") == "Pad"], rec):
            break
    return out


def footprint_ha(project) -> dict | None:
    """The ground the works open, as the latest earthworks worked it out: {"ha", "of", "at"}; None where the project holds none."""
    for rec in _runs(project, "earthworks", CHAIN):
        d = rec["result"].get("data") or {}
        if rec.get("tool") == CHAIN:
            try:
                d = (json.loads((_folder(rec, "Earthworks") / "run.json").read_text(encoding="utf-8")).get("result") or {}).get("data") or {}
            except (OSError, ValueError):
                d = {}
        if d.get("area_m2"):
            return {"ha": float(d["area_m2"]) / 1e4, "of": "roads and crane pads", "at": str(rec.get("at") or "")}
    return None


def along(P: np.ndarray) -> np.ndarray:
    """A line as (x, y, metres it stands for), close enough together that nothing of it is missed. A single point stands for 0 m."""
    if len(P) == 1:
        return np.column_stack([P, [0.0]])
    out = []
    for p, q in zip(P[:-1], P[1:]):
        L = float(np.hypot(*(q - p)))
        n = max(1, int(np.ceil(L / STEP_M)))
        t = (np.arange(n) + 0.5) / n
        out.append(np.column_stack([p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]), np.full(n, L / n)]))
    return np.vstack(out)


def _points(s: dict, to_xy) -> np.ndarray:
    out = []
    for ring in s["coords"] if s["kind"] == "polygon" else [s["coords"]]:
        a = np.array(ring, dtype=float)
        x, y = to_xy(a[:, 0], a[:, 1])
        out.append(along(np.column_stack([np.atleast_1d(x), np.atleast_1d(y)])))
    return np.vstack(out)


def inside_m(r: dict, P: np.ndarray, kind: str, to_xy, T: R.Turbine) -> float | None:
    """How many metres of a shape a restriction does not want; 0 for a point that stands in it, None where it is kept."""
    bad = R.spots(r, P[:, 0], P[:, 1], to_xy, T, works=kind)["bad"]
    return float(P[bad, 2].sum()) if bad.any() else None


def check(rows: list, works: dict, to_xy, T: R.Turbine) -> dict:
    """Every restriction against every kind of works it holds for: {id: [{"works", "state", "why", "named": [{"name", "m"}]}]}.
    state: "kept", "not kept", "not known", or "not checked" for a kind the project does not hold."""
    T.half = {k: w["half_m"] for k, w in works.items() if w.get("half_m")}
    drawn = {k: [(s, _points(s, to_xy)) for s in w["shapes"]] for k, w in works.items() if w["held"]}
    out = {}
    for r in rows:
        mine = []
        for k, w in works.items():
            if not R.holds_for(r, k) or r["status"] == "superseded" or r["form"] not in R.PLACED or r["limit"] not in R.CLEARS:
                continue
            row = {"works": k, "label": R.WORKS[k], "state": "", "why": "", "named": []}
            mine.append(row)
            if not w["held"]:
                row.update(state="not checked", why=f"the project holds no drawing of {GROUND[k]}")
            elif not r["known"]:
                row.update(state="not known", why=R.NOT_KNOWN)
            elif not R.how(r)[0]:
                row.update(state="not known", why=R.how(r)[1])
            elif r["limit"] == "height" or r["form"] == "surface":
                row.update(state="not known", why="the height of these works is not held")
            elif not R.kept_by_layout(r, k):
                row.update(state="", why="agreed in writing")
            else:
                for s, P in drawn[k]:
                    if (m := inside_m(r, P, k, to_xy, T)) is not None:
                        row["named"].append({"name": s["name"] or GROUND[k], "m": round(m)})
                row["state"] = "not kept" if row["named"] else "kept"
        if mine:
            out[r["id"]] = mine
    return out


def not_kept_text(r: dict, row: dict) -> str:
    parts = [n["name"] + (f" ({n['m']:,} m of it)" if n["m"] else "") for n in row["named"][:6]]
    return (f"A restriction is not kept by {row['label']}: {R.at_text(r)}, by {R.who_text(r)}. It holds for: {', '.join(parts)}" + (f" and {len(row['named']) - 6} more" if len(row["named"]) > 6 else "") + ".")


def allowance(r: dict, foot: dict | None) -> dict:
    """The largest area that may be disturbed against the ground the works open."""
    if not r["known"]:
        return {"state": "not known", "why": R.NOT_KNOWN}
    if foot is None:
        return {"state": "not known", "why": "the project holds no footprint of its works: run the earthworks"}
    over = foot["ha"] > r["value"]
    return {"state": "not kept" if over else "kept", "why": f"{foot['of']} open {foot['ha']:,.1f} of {r['value']:,.1f} hectares. Cables, the substation, camps and storage are not in it"}


# ---------- levels at homes ----------

def levels(project, outward: bool = False) -> dict:
    """What the noise and shadow flicker screening gives for every home: {"noise": [{"name", "lat", "lon", "db", "nearest", "m"}], "flicker":
    [{"name", "lat", "lon", "h_year", "min_day", "turbines"}], "at", "stale"}; {} before there is one. The result keeps the first 500 homes.
    Where there are more, all are read from its table, whose columns have names of their own."""
    e = project.result("environment")
    if not e:
        return {}
    nz, fl = e.get("noise") or {}, e.get("flicker") or {}

    def rows(d: dict, rel, take) -> list:
        listed = d.get("receptors") or []
        if len(listed) < int(d.get("n_receptors") or len(listed)) and rel and (project.folder / rel).is_file():
            with open(project.folder / rel, encoding="utf-8-sig", newline="") as fh:
                listed = list(csv.DictReader(fh))
        return [take(q) for q in listed] + [{**take(q), **({"name": "a place that is not shown here", "nearest": "", "turbines": []} if outward else {})} for q in d.get("withheld") or []]

    def num(q: dict, *keys):
        for k in keys:
            if q.get(k) not in (None, ""):
                return float(q[k])
        return None
    name = lambda q: bl.told(str(q.get("name") or q.get("home") or q.get("receptor") or ""), str(q.get("called") or q.get("what") or q.get("what_it_is") or ""), str(q.get("where") or ""))      # noqa: E731
    return {"noise": rows(nz, e.get("noise_csv"), lambda q: {"name": name(q), "id": str(q.get("id") or ""), "lat": num(q, "lat", "latitude"), "lon": num(q, "lon", "longitude"), "db": num(q, "level_dba_precise", "level_dba_2_decimals", "level_dba"), "nearest": str(q.get("nearest_turbine") or ""),
                                                             "m": num(q, "distance_m")}),
            "flicker": rows(fl, e.get("flicker_csv"), lambda q: {"name": name(q), "id": str(q.get("id") or ""), "lat": num(q, "lat", "latitude"), "lon": num(q, "lon", "longitude"), "h_year": num(q, "hours_per_year", "hours_per_year_worst_case"), "min_day": num(q, "max_minutes_per_day"),
                                                                 "turbines": q.get("turbines") if isinstance(q.get("turbines"), list) else [t for t in str(q.get("turbines") or "").replace(";", " ").split() if t]}),
            "at": e.get("at") or "", "stale": bool(project.stale_reason("environment"))}


def threshold(r: dict, got: dict, to_xy) -> dict:
    """A threshold for noise or shadow flicker at homes: at the places the restriction names, or at every home where it names none."""
    if not r["known"]:
        return {"state": "not known", "why": R.NOT_KNOWN, "named": []}
    which = {"db": ("noise", "db"), "h_year": ("flicker", "h_year"), "min_day": ("flicker", "min_day")}[r["unit"]]
    rows = (got or {}).get(which[0]) or []
    if not rows:
        return {"state": "not known", "why": "noise and shadow flicker have not been worked out for this layout, or no home is known", "named": []}
    if got["stale"]:
        return {"state": "not known", "why": "the noise and flicker screening is older than the layout: run it again", "named": []}
    if all(q[which[1]] is None for q in rows):
        return {"state": "not known", "why": f"the screening holds no {'level' if which[0] == 'noise' else 'shadow flicker'} for its homes: run it again", "named": []}
    missing = []
    if r["shapes"]:
        x, y = (np.atleast_1d(v) for v in to_xy(np.array([q["lat"] for q in rows], dtype=float), np.array([q["lon"] for q in rows], dtype=float)))
        pick = np.zeros(len(rows), bool)
        for s in r["shapes"]:
            near = R._gap(s, {**r, "to": "nearest"}, x, y, to_xy)[0] <= 60.0                # noqa: SLF001  (a home stands in the table at its point nearest to the turbines)
            pick |= near
            if not near.any():
                missing.append(s["feature"] or r["name"])
        rows = [q for q, k in zip(rows, pick) if k]
    bad = [q for q in rows if q[which[1]] is not None and q[which[1]] > r["value"]]
    named = [{"name": q["name"], "v": round(q[which[1]], 1), "turbines": [q["nearest"]] if which[0] == "noise" else q["turbines"]} for q in sorted(bad, key=lambda q: -q[which[1]])]
    if missing and not bad:
        return {"state": "not known", "why": f"{', '.join(missing[:5])} {'is' if len(missing) == 1 else 'are'} not among the homes of the screening", "named": []}
    what = "in the worst case" if which[0] == "flicker" else "by the program's screening"
    return {"state": "not kept" if bad else "kept", "why": f"{len(bad):,} of {len(rows):,} place{'s' if len(rows) != 1 else ''} above it, {what}", "named": named}
