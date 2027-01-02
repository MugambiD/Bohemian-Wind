"""Whose land it is: parcels, their owners, where each agreement stands, the rent, and the distances kept to a neighbour.

A parcel file is any map file with closed areas (GeoJSON, KML, KMZ, a shapefile, a GeoPackage). Its own fields are read
when they are there: the parcel's number, the owner, the status of the agreement, the rent and a setback. A CSV table
can stand beside it and say the same things parcel by parcel, or owner by owner; what the table says counts.

  status    the words in the file are mapped to four: signed, in negotiation, refused, unknown. The user can map more
            words. A word that is not understood counts as unknown, never as signed.
  rent      a fixed sum a year for the parcel, a sum for each turbine, a sum for each MW, a share of the revenue from the
            turbines on the parcel. Every figure is the user's own: the program holds no rents.
  setback   the distance a turbine keeps from the land of an owner who does not take part, from the edge between two
            owners who both do, and from ground outside every parcel. A parcel can carry a distance of its own.

An owner who is taken out leaves with every parcel of theirs, and the setback to those parcels then applies. Where two
parcels of the file overlap, the ground counts as both owners': both must take part before a turbine may stand on it.

[COMPLIANCE] The parcels, owners and agreements are the developer's own record. This is not a title search and not legal
advice, and no figure here may be used for financing decisions.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from . import tables

SIGNED, TALKS, REFUSED, UNKNOWN = "signed", "in negotiation", "refused", "unknown"
STATUSES = (SIGNED, TALKS, REFUSED, UNKNOWN)
RESTRICTED, CHECK = "restricted", "needs a check"           # two more for the ground under a turbine (landstates.py)
TAKING_PART = ("all but refused", "signed", "signed and in negotiation", "all")
RENT = {"fixed": "rent_fixed", "per_turbine": "rent_per_turbine", "per_mw": "rent_per_mw", "revenue_pct": "revenue_share_pct"}
FIELDS = {"id": ("parcel_id", "parcel", "parcel_no", "plot", "plot_no", "lr_no", "title_no", "id", "name"),
          "owner": ("owner", "landowner", "land_owner", "owner_name", "proprietor"),
          "status": ("status", "rights", "land_rights", "landrights", "tenure", "agreement"),
          "rent_fixed": ("rent_fixed", "rent_per_parcel", "fixed_rent", "rent_parcel"),
          "rent_per_turbine": ("rent_per_turbine", "rent_per_t", "rent_turb", "rent_wtg"),
          "rent_per_mw": ("rent_per_mw", "rent_mw"),
          "revenue_share_pct": ("revenue_share_pct", "revenue_share", "rev_share", "royalty_pct"),
          "setback_m": ("setback_m", "setback")}
GAP_M = 15.0            # ground between two parcels narrower than this is taken as a drawing gap, not as someone else's land
BRIDGE_M = 60.0         # a road is taken to cross ground of nobody's this wide (a road reserve, a drawing gap) between two parcels
RASTER_CELLS = 1_200_000

# read in this order: a refusal first, then what is no agreement (any more), then talks, then an agreement
_REFUSED = re.compile(r"\b(refus|declin|reject|withdr|not interested|opted out|will not)", re.I)
_NONE = re.compile(r"\b(un(signed|secured|leased|agreed)|not (yet )?(signed|secured|leased|agreed)|no (lease|agreement|option|rights?|contract)|none|"
                   r"expired|lapsed|terminated|cancel|disput|contested|unknown)", re.I)
_LAPSED = re.compile(r"\b(expired|lapsed|terminated|cancel|disput|contested)", re.I)
SAYS_UNKNOWN = re.compile(r"^\W*$|\b(unknown|not known|not asked|n/?a)\b", re.I)       # the file itself says that nobody knows: no word to explain
_TALKS = re.compile(r"\b(negoti|talk|pending|offer|draft|in progress|discuss|to be signed|awaiting|in principle|verbal|mou|loi|letter of intent)", re.I)
_SIGNED = re.compile(r"\b(signed|lease|leased|owned|own|option|secured|agreed|agreement|title|executed|registered)\b", re.I)


class LandError(ValueError):
    """A problem with a parcel file or a name; the message says what to change."""


def read_words(text) -> dict:
    """The user's own words for a status, written as 'imetiwa saini = signed; hapana = refused'."""
    out = {}
    for part in re.split(r"[;\n]", str(text or "")):
        if not part.strip():
            continue
        if "=" not in part:
            raise LandError(f"The status words are written as 'word = status', one after the other with ';' between them, not {part.strip()!r}.")
        word, status = (s.strip().lower() for s in part.split("=", 1))
        if status not in STATUSES or not word:
            raise LandError(f"'{status}' is not a status the program knows. The four are: {', '.join(STATUSES)}.")
        out[word] = status
    return out


def status_of(text, words: dict | None = None) -> str:
    """One of STATUSES from what a parcel's field says. The user's own words come first; what is not understood is unknown."""
    t = str(text or "").strip().lower()
    if not t:
        return UNKNOWN
    if t in STATUSES:
        return t
    for w, s in sorted((words or {}).items(), key=lambda q: -len(q[0])):
        if re.search(rf"(?<!\w){re.escape(w)}(?!\w)", t):
            return s
    return REFUSED if _REFUSED.search(t) else UNKNOWN if _NONE.search(t) else TALKS if _TALKS.search(t) else SIGNED if _SIGNED.search(t) else UNKNOWN


def doubt(status: str, said: str) -> str:
    """Why the record of a parcel has to be looked at before anybody can count on it, "" when it is plain: an agreement that has ended or is
    disputed, and words that the program does not know. A file that says nothing, or that there is no agreement, is plain."""
    said = str(said or "").strip()
    if status != UNKNOWN or SAYS_UNKNOWN.search(said):
        return ""
    if _LAPSED.search(said):
        return f"the file says “{said}”"
    return "" if _NONE.search(said) else f"the program does not know the words “{said}”"


@dataclass
class Parcel:
    id: str
    owner: str
    status: str = UNKNOWN
    status_said: str = ""
    parts: list = field(default_factory=list)       # [[ring, hole, ...], ...], a ring is [(lat, lon), ...]
    rent: dict = field(default_factory=dict)        # {"fixed", "per_turbine", "per_mw", "revenue_pct"}: only what was given
    setback_m: float | None = None                  # the distance this parcel asks for, in place of the general one
    owner_given: bool = True


def _pick(low: dict, key: str):
    return next((low[k] for k in FIELDS[key] if low.get(k) not in (None, "")), None)


def _number(v, what: str, where: str, high: float = 1e12) -> float | None:
    if v in (None, ""):
        return None
    try:
        x = float(str(v).replace(" ", "").replace(",", "").rstrip("%"))
    except ValueError:
        raise LandError(f"{where}: {what} must be a number, not {v!r}.") from None
    if not 0.0 <= x <= high:
        raise LandError(f"{where}: {what} must be between 0 and {high:g}, not {x:g}.")
    return x


def _terms(low: dict, where: str) -> dict:
    out = {"rent": {}}
    for k, name in RENT.items():
        v = _number(_pick(low, name), name.replace("_", " "), where, 100.0 if k == "revenue_pct" else 1e12)
        if v is not None:
            out["rent"][k] = v
    out["setback_m"] = _number(_pick(low, "setback_m"), "the setback", where, 5000.0)
    return out


def given(project) -> list:
    """The parcel files that the tools of this project were given, the newest first: [{"path", "terms", "words", "name", "lost"}]. The first
    one that can be read is the project's. Where the file itself is not on this computer, or its table of agreements is not, the copy that
    the tool Land parcels and owners left in the project speaks for it. lost: the table that is gone, where nothing can speak for it."""
    from . import carried, standing  # noqa: PLC0415
    ran = [(f, r) for f, r in standing.runs(project) if r["tool"] in carried.LAND and (r.get("inputs") or {}).get("parcels")]
    rows = [(f, r["inputs"]) for f, r in sorted(ran, key=lambda q: standing.given_at(q[1]), reverse=True)]
    out = []
    for _, a in rows:
        if "terms" not in a:                            # a version of the tool that did not ask for the table: the one another run had with the same file
            a = {**next((b for _, b in rows if "terms" in b and str(b["parcels"]) == str(a["parcels"])), {}), **a}
        path, terms, said_ = Path(str(a["parcels"])), a.get("terms"), str(a["parcels"])
        gone = bool(terms) and not Path(str(terms)).is_file()
        one = {"path": path, "terms": None if gone else terms, "words": a.get("status_words"), "name": re.split(r"[\\/]", said_)[-1], "lost": re.split(r"[\\/]", str(terms))[-1] if gone else ""}
        if gone or not path.is_file():
            copy = next((c for f, b in rows if str(b["parcels"]) == said_ and str(b.get("terms") or "") == str(terms or "") and (c := f / "parcels_as_read.geojson").is_file()), None)
            if copy is not None:
                one |= {"path": copy, "terms": None, "lost": ""}
        if one["path"].is_file() and one not in out:
            out.append(one)
    return out


_READ: dict = {}


def held(project) -> tuple:
    """(the parcels that the project's tools worked with last, what given() says of their file); ([], None) where none was given."""
    from .standing import file_mark  # noqa: PLC0415
    for one in given(project):
        key = (str(one["path"]), file_mark(one["path"]), str(one["terms"] or ""), file_mark(one["terms"]) if one["terms"] else "", str(one["words"] or ""))
        if key not in _READ:
            try:
                got = read(one["path"], one["terms"], read_words(one["words"]))
            except (LandError, OSError, ValueError):
                got = None
            if len(_READ) > 20:
                _READ.clear()
            _READ[key] = got
        if _READ[key]:
            return _READ[key], one
    return [], None


def in_project(project) -> tuple:
    """(the parcels that the project's tools worked with last, the name of their file); ([], "") where none was given."""
    got, one = held(project)
    return got, one["name"] if one else ""


def said(parcels: list) -> str:
    """Where the agreements stand, in words: "46 parcels: 31 signed, 9 in negotiation, 6 unknown"."""
    n = {s: sum(1 for p in parcels if p.status == s) for s in STATUSES}
    return f"{len(parcels):,} parcel{'s' if len(parcels) != 1 else ''}: " + ", ".join(f"{v:,} {s}" for s, v in n.items() if v)


def read(path, terms=None, words: dict | None = None) -> list:
    """The parcels of a map file. terms: a CSV table with a column for the parcel (or the owner) and any of owner, status,
    rent_fixed, rent_per_turbine, rent_per_mw, revenue_share_pct and setback_m; what it says replaces the map file's."""
    from .environment import constraints  # noqa: PLC0415
    try:
        feats = [f for f in constraints.read_features(path) if f.kind == "polygon"]
    except constraints.ConstraintError as e:
        raise LandError(str(e)) from e
    if not feats:
        raise LandError(f"No parcels (closed areas) were found in {Path(path).name}.")
    out: dict = {}
    for i, f in enumerate(feats):
        low = {str(k).strip().lower(): v for k, v in (f.props or {}).items()}
        pid = str(_pick(low, "id") or f.name or f"Parcel {i + 1}").strip()
        owner, said = str(_pick(low, "owner") or "").strip(), str(_pick(low, "status") or "").strip()
        if pid in out:                                         # a parcel in several pieces, or a number used twice
            have = out[pid]
            if owner and have.owner_given and owner.lower() != have.owner.lower():
                raise LandError(f"The parcel number '{pid}' is used for two owners ({have.owner} and {owner}). Give each parcel its own number.")
            have.parts.append(f.coords)
            continue
        t = _terms(low, f"Parcel {pid}")
        out[pid] = Parcel(pid, owner or f"owner of {pid} (not named)", status_of(said, words), said, [f.coords], t["rent"], t["setback_m"], bool(owner))
    parcels = list(out.values())
    if terms:
        _apply_table(parcels, terms, words)
    return parcels


def _apply_table(parcels: list, path, words) -> None:
    rows = tables.rows(path)
    if not rows:
        raise LandError(f"{Path(path).name} holds no rows. It needs a column for the parcel or the owner.")
    by_id = {p.id.lower(): p for p in parcels}
    for n, r in enumerate(rows, 2):
        low = {str(k or "").strip().lower(): (v or "").strip() if isinstance(v, str) else v for k, v in r.items()}
        pid, owner = _pick(low, "id"), _pick(low, "owner")
        if pid:
            if str(pid).lower() not in by_id:
                raise LandError(f"{Path(path).name}, line {n}: the map file has no parcel '{pid}'{_near(pid, [p.id for p in parcels])}.")
            hit = [by_id[str(pid).lower()]]
        elif owner:
            hit = [p for p in parcels if p.owner.lower() == str(owner).lower()]
            if not hit:
                raise LandError(f"{Path(path).name}, line {n}: no parcel belongs to '{owner}'{_near(owner, [p.owner for p in parcels])}.")
        else:
            continue
        t = _terms(low, f"{Path(path).name}, line {n}")
        said = _pick(low, "status")
        for p in hit:
            if owner:
                p.owner, p.owner_given = str(owner), True
            if said:
                p.status, p.status_said = status_of(said, words), str(said)
            p.rent = {**p.rent, **t["rent"]}
            if t["setback_m"] is not None:
                p.setback_m = t["setback_m"]


def _near(name, names) -> str:
    m = difflib.get_close_matches(str(name).lower(), [str(n).lower() for n in names], n=1, cutoff=0.6)
    return f" (did you mean '{next(n for n in names if str(n).lower() == m[0])}'?)" if m else ""


def owners(parcels: list) -> dict:
    """{owner: [index of each parcel]}, in the order of the file. Names that differ only in capitals are one owner."""
    out, seen = {}, {}
    for i, p in enumerate(parcels):
        name = seen.setdefault(p.owner.strip().lower(), p.owner.strip())
        out.setdefault(name, []).append(i)
    return out


def names(text) -> list:
    """Names typed in one box, with ';' or a new line between them (a comma is kept: 'Mwangi, J.' is one name)."""
    return [s.strip() for s in re.split(r"[;\n]", str(text or "")) if s.strip()]


def find(parcels: list, name: str) -> list:
    """The parcels a typed name stands for: every parcel of that owner, or the one parcel of that number."""
    n = str(name).strip().lower()
    hit = next((v for k, v in owners(parcels).items() if k.lower() == n), None) or [i for i, p in enumerate(parcels) if p.id.lower() == n]
    if not hit:
        raise LandError(f"No owner and no parcel is called '{name}'{_near(name, list(owners(parcels)) + [p.id for p in parcels])}.")
    return hit


def taking_part(parcels: list, who: str = TAKING_PART[0], out=(), in_=()) -> np.ndarray:
    """Which parcels take part [parcel]: a rule by status, then the owners or parcels taken out, then those added."""
    if who not in TAKING_PART:
        raise LandError(f"Who takes part must be one of: {', '.join(TAKING_PART)}; not {who!r}.")
    ok = {"all but refused": (SIGNED, TALKS, UNKNOWN), "signed": (SIGNED,), "signed and in negotiation": (SIGNED, TALKS), "all": STATUSES}[who]
    take = np.array([p.status in ok for p in parcels], bool)
    for n in out:
        take[find(parcels, n)] = False
    for n in in_:
        take[find(parcels, n)] = True
    return take


# ---------- geometry ----------

def _seg_dist2(px, py, segs) -> np.ndarray:
    """Smallest squared distance of each point to any of the segments [(ax, ay, bx, by), ...], worked in blocks."""
    out = np.full(px.shape, np.inf)
    if not len(segs):
        return out
    s = np.asarray(segs, dtype=float)
    step = max(1, int(2_000_000 // max(len(px), 1)))
    for i in range(0, len(s), step):
        ax, ay, bx, by = (s[i:i + step, k][:, None] for k in range(4))
        dx, dy = bx - ax, by - ay
        L2 = np.maximum(dx * dx + dy * dy, 1e-12)
        t = np.clip(((px[None, :] - ax) * dx + (py[None, :] - ay) * dy) / L2, 0.0, 1.0)
        out = np.minimum(out, ((px[None, :] - ax - t * dx) ** 2 + (py[None, :] - ay - t * dy) ** 2).min(axis=0))
    return out


def _area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


class Land:
    """The parcels laid out in local metres. to_xy(lat, lon) -> (x, y), for example a terrain grid's own."""

    def __init__(self, parcels: list, to_xy):
        self.parcels = parcels
        self.shapes, self.segs, self.box, self.area_m2 = [], [], [], []
        for p in parcels:
            parts = []
            for part in p.parts:
                rings = [np.column_stack(to_xy([q[0] for q in r], [q[1] for q in r])) for r in part]
                rings = [r[:-1] if len(r) > 1 and np.allclose(r[0], r[-1]) else r for r in rings]
                rings = [r for r in rings if len(r) >= 3 and _area(r) > 1.0]
                if rings:
                    parts.append(rings)
            if not parts:
                raise LandError(f"Parcel {p.id} has no area: its outline has fewer than three corners or folds onto itself.")
            segs = np.vstack([np.column_stack([r, np.roll(r, -1, axis=0)]) for rings in parts for r in rings])
            allp = np.vstack([rings[0] for rings in parts])
            self.shapes.append(parts)
            self.segs.append(segs)
            self.box.append((allp[:, 0].min(), allp[:, 0].max(), allp[:, 1].min(), allp[:, 1].max()))
            self.area_m2.append(sum(_area(rings[0]) - sum(_area(h) for h in rings[1:]) for rings in parts))
        self.owners = owners(parcels)
        self.owner_of = np.zeros(len(parcels), int)
        for k, idx in enumerate(self.owners.values()):
            self.owner_of[idx] = k
        self._outer = None
        self._raster = None

    # --- points against parcels ---

    def _inside(self, i: int, x, y) -> np.ndarray:
        from matplotlib.path import Path as MplPath  # noqa: PLC0415
        pts, out = np.column_stack([x, y]), np.zeros(len(x), bool)
        for rings in self.shapes[i]:
            hit = MplPath(rings[0]).contains_points(pts)
            for h in rings[1:]:
                hit &= ~MplPath(h).contains_points(pts)
            out |= hit
        return out

    def distances(self, x, y, reach: float) -> np.ndarray:
        """[parcel, point]: metres from the point to the parcel, below zero inside it (metres to its own edge). Beyond reach
        only 'reach' is given: nothing here looks farther."""
        x, y = np.atleast_1d(np.asarray(x, dtype=float)), np.atleast_1d(np.asarray(y, dtype=float))
        out = np.full((len(self.parcels), len(x)), float(reach), dtype=np.float32)
        for i, (x0, x1, y0, y1) in enumerate(self.box):
            k = np.flatnonzero((x >= x0 - reach) & (x <= x1 + reach) & (y >= y0 - reach) & (y <= y1 + reach))
            if len(k):
                d = np.sqrt(_seg_dist2(x[k], y[k], self.segs[i]))
                inside = self._inside(i, x[k], y[k])
                out[i, k] = np.where(inside, -d, np.minimum(d, reach))
        return out

    def outer_segments(self, step: float = 25.0) -> np.ndarray:
        """The pieces of the parcels' edges with no other parcel within GAP_M beyond them: the edge of the whole file."""
        if self._outer is None:
            pieces, own = [], []
            for i, segs in enumerate(self.segs):
                for ax, ay, bx, by in segs:
                    n = max(1, int(np.ceil(np.hypot(bx - ax, by - ay) / step)))
                    t = np.linspace(0.0, 1.0, n + 1)
                    pieces.append(np.column_stack([ax + t[:-1] * (bx - ax), ay + t[:-1] * (by - ay), ax + t[1:] * (bx - ax), ay + t[1:] * (by - ay)]))
                    own += [i] * n
            s, own = np.vstack(pieces), np.array(own)
            mx, my = (s[:, 0] + s[:, 2]) / 2, (s[:, 1] + s[:, 3]) / 2
            L = np.maximum(np.hypot(s[:, 2] - s[:, 0], s[:, 3] - s[:, 1]), 1e-9)
            nx, ny = -(s[:, 3] - s[:, 1]) / L * GAP_M, (s[:, 2] - s[:, 0]) / L * GAP_M
            covered = np.ones(len(s), bool)                       # both sides of the piece lie in a parcel
            for sign in (1.0, -1.0):
                px, py, hit = mx + sign * nx, my + sign * ny, np.zeros(len(s), bool)
                for i, (x0, x1, y0, y1) in enumerate(self.box):
                    k = np.flatnonzero(~hit & (px >= x0) & (px <= x1) & (py >= y0) & (py <= y1))
                    if len(k):
                        hit[k] |= self._inside(i, px[k], py[k])
                covered &= hit
            self._outer = s[~covered]
        return self._outer

    def field(self, x, y, neighbour_m: float, between_m: float = 0.0, outside_m: float = 0.0) -> "Field":
        """What allowed() needs at a set of points, worked out once: the answers for any set of owners are then immediate."""
        top = max([neighbour_m, between_m, outside_m, 1.0] + [p.setback_m or 0.0 for p in self.parcels])
        x, y = np.atleast_1d(np.asarray(x, dtype=float)), np.atleast_1d(np.asarray(y, dtype=float))
        d = self.distances(x, y, top + 1.0)
        out = np.full(len(x), np.inf)
        if outside_m > 0:
            out = np.sqrt(_seg_dist2(x, y, self.outer_segments()))
        ask = np.array([neighbour_m if p.setback_m is None else p.setback_m for p in self.parcels], dtype=float)
        return Field(self, d, out, ask, float(between_m), float(outside_m))

    # --- the parcels as cells: overlaps, gaps, pieces ---

    def raster(self) -> dict:
        if self._raster is None:
            b = np.array(self.box)
            pad = 200.0
            x0, x1, y0, y1 = b[:, 0].min() - pad, b[:, 1].max() + pad, b[:, 2].min() - pad, b[:, 3].max() + pad
            res = float(max(5.0, np.ceil(np.sqrt((x1 - x0) * (y1 - y0) / RASTER_CELLS))))
            xs, ys = np.arange(x0 + res / 2, x1, res), np.arange(y0 + res / 2, y1, res)
            cells, first, pairs = [], np.full((len(ys), len(xs)), -1, dtype=np.int32), set()
            for i, (bx0, bx1, by0, by1) in enumerate(self.box):
                c0, c1 = np.searchsorted(xs, [bx0, bx1 + res])
                r0, r1 = np.searchsorted(ys, [by0, by1 + res])
                sl = (slice(r0, r1), slice(c0, c1))
                X, Y = np.meshgrid(xs[sl[1]], ys[sl[0]])
                m = self._inside(i, X.ravel(), Y.ravel()).reshape(X.shape) if X.size else np.zeros(X.shape, bool)
                cells.append((sl, m))
                was = first[sl]
                pairs |= {(int(j), i) for j in np.unique(was[m & (was >= 0)])}
                was[m & (was < 0)] = i
            self._raster = {"res": res, "x": xs, "y": ys, "cells": cells, "first": first, "pairs": sorted(pairs)}
        return self._raster

    def _union(self, take) -> np.ndarray:
        r = self.raster()
        m = np.zeros(r["first"].shape, bool)
        for i in np.flatnonzero(take):
            sl, c = r["cells"][i]
            m[sl] |= c
        return m

    def overlaps(self, least_m2: float = 500.0) -> list:
        """Pairs of parcels that claim the same ground, the largest first: (id, id, hectares). Slivers of drawing are left out."""
        out = []
        for i, j in self.raster()["pairs"]:                       # each pair measured again on 400 x 400 points of its own box
            a, b = self.box[i], self.box[j]
            x0, x1, y0, y1 = max(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), min(a[3], b[3])
            t = (np.arange(400) + 0.5) / 400.0
            X, Y = np.meshgrid(x0 + t * (x1 - x0), y0 + t * (y1 - y0))
            m2 = float((self._inside(i, X.ravel(), Y.ravel()) & self._inside(j, X.ravel(), Y.ravel())).mean() * (x1 - x0) * (y1 - y0))
            if m2 >= least_m2:
                out.append((self.parcels[i].id, self.parcels[j].id, round(m2 / 1e4, 2)))
        return sorted(out, key=lambda q: -q[2])

    def gaps(self, least_m2: float = 500.0) -> list:
        """Ground shut in between the parcels that belongs to none of them: [(x, y, hectares)], the largest first."""
        from scipy import ndimage  # noqa: PLC0415
        r = self.raster()
        lab, n = ndimage.label(r["first"] < 0)
        if n < 2:
            return []
        edge = set(np.unique(np.r_[lab[0], lab[-1], lab[:, 0], lab[:, -1]]).tolist())
        size = np.bincount(lab.ravel(), minlength=n + 1) * r["res"] ** 2
        hit = [k for k in range(1, n + 1) if k not in edge and size[k] >= least_m2]
        mid = ndimage.center_of_mass(lab > 0, lab, hit) if hit else []
        return sorted(((float(np.interp(c[1], np.arange(len(r["x"])), r["x"])), float(np.interp(c[0], np.arange(len(r["y"])), r["y"])),
                        round(float(size[k]) / 1e4, 2)) for k, c in zip(hit, mid)), key=lambda q: -q[2])

    def pieces(self, take, x, y, access_xy=None, over_outside: bool = False) -> dict:
        """Into how many separate pieces the turbines at x, y fall when a road may only cross land taking part (and, with
        over_outside, ground outside every parcel). Ground of nobody's up to BRIDGE_M wide is crossed. access_xy: where the
        road reaches the site; the turbines it cannot reach are counted."""
        from scipy import ndimage  # noqa: PLC0415
        r = self.raster()
        take = np.asarray(take, bool)
        part, closed = self._union(take), self._union(~take)
        if over_outside:
            way = ~closed
        else:
            k = max(1, int(np.ceil(BRIDGE_M / 2.0 / r["res"])))
            far = ndimage.distance_transform_edt(~part) <= k                                     # grown, then shrunk back: closes narrow gaps
            way = (ndimage.distance_transform_edt(far) > k) | part
            way &= ~closed
        lab, _ = ndimage.label(way, structure=np.ones((3, 3), int))
        col = np.clip(((np.asarray(x, dtype=float) - r["x"][0]) / r["res"]).round().astype(int), 0, len(r["x"]) - 1)
        row = np.clip(((np.asarray(y, dtype=float) - r["y"][0]) / r["res"]).round().astype(int), 0, len(r["y"]) - 1)
        mine = lab[row, col] if len(col) else np.zeros(0, int)
        out = {"pieces": int(len(set(mine[mine > 0].tolist())) + (mine == 0).sum()), "label": mine.tolist(), "cut_off": None}
        if access_xy is not None:
            X, Y = np.meshgrid(r["x"], r["y"])
            near = np.hypot(X - access_xy[0], Y - access_xy[1]) <= max(BRIDGE_M, 2 * r["res"])
            doors = set(np.unique(lab[near & (lab > 0)]).tolist())
            out["cut_off"] = int(sum(1 for m in mine if m not in doors))
        return out

    # --- who stands where, and what it costs ---

    def hosts(self, x, y) -> np.ndarray:
        """[point]: the index of the parcel the point stands on (the first of the file that holds it), or -1."""
        d = self.distances(x, y, 1.0)
        inside = d <= 0
        return np.where(inside.any(axis=0), np.argmax(inside, axis=0), -1)

    def table(self) -> list:
        return [{"parcel": p.id, "owner": p.owner, "owner_given": p.owner_given, "status": p.status, "status_said": p.status_said,
                 "hectares": round(a / 1e4, 2), "pieces": len(p.parts), "setback_m": p.setback_m, "rent": p.rent} for p, a in zip(self.parcels, self.area_m2)]


@dataclass
class Field:
    """Distances of a fixed set of points to every parcel, so that owners can come and go without new geometry."""
    land: Land
    d: np.ndarray                 # [parcel, point], below zero inside
    out: np.ndarray               # [point]: metres to the edge of the whole parcel file
    ask: np.ndarray               # [parcel]: the setback to it when it does not take part
    between_m: float
    outside_m: float

    def allowed(self, take) -> np.ndarray:
        return self.why(take) == 0

    def why(self, take) -> np.ndarray:
        """[point]: 0 a turbine may stand here; 1 on no parcel; 2 on a parcel that does not take part; 3 too near such a
        parcel; 4 too near another owner's edge; 5 too near the edge of the whole file."""
        take = np.asarray(take, bool)
        n = self.d.shape[1]
        code = np.zeros(n, int)
        inside = self.d <= 0
        on = (inside & take[:, None]).any(axis=0)
        if self.outside_m > 0:
            code[self.out < self.outside_m] = 5
        if self.between_m > 0 and take.any():
            own = self.land.owner_of
            host = np.argmax(inside & take[:, None], axis=0)
            other = (own[:, None] != own[host][None, :]) & take[:, None]
            code[np.where(other, self.d, np.inf).min(axis=0) < self.between_m] = 4
        if (~take).any():
            code[(self.d[~take] < self.ask[~take][:, None]).any(axis=0)] = 3
            code[inside[~take].any(axis=0)] = 2
        code[~on & (code != 2)] = 1
        return code


WHY = {1: "on ground of no parcel in the file", 2: "on land that does not take part", 3: "inside the setback to land that does not take part",
       4: "inside the setback to another owner's edge", 5: "inside the setback to the edge of the parcel file"}


def rent_of(parcels: list, take, hosts, rated_mw: float, energy_mwh=None, tariff: float | None = None, fixed_on: str = "every parcel taking part") -> dict:
    """The rent of a year: {"total", "by_parcel": [...], "share_missing": a share of revenue was given and no tariff}.
    hosts: the parcel each turbine stands on; energy_mwh: each turbine's yearly energy after every loss."""
    hosts, take = np.asarray(hosts, int), np.asarray(take, bool)
    energy = np.zeros(len(hosts)) if energy_mwh is None else np.asarray(energy_mwh, dtype=float)
    by, missing = [], False
    for i, p in enumerate(parcels):
        mine = hosts == i
        n, r = int(mine.sum()), p.rent
        due = take[i] and (n > 0 or fixed_on == "every parcel taking part")
        v = (r.get("fixed", 0.0) if due else 0.0) + n * (r.get("per_turbine", 0.0) + rated_mw * r.get("per_mw", 0.0))
        if r.get("revenue_pct") and n:
            if tariff is None:
                missing = True
            else:
                v += r["revenue_pct"] / 100.0 * float(tariff) * float(energy[mine].sum())
        by.append(float(v))
    return {"total": float(sum(by)), "by_parcel": by, "share_missing": missing, "given": any(p.rent for p in parcels)}


def geojson(land: Land, to_latlon=None, take=None) -> dict:
    """The parcels with the status as counted, for a GIS program or the site map."""
    feats = []
    for i, (p, a) in enumerate(zip(land.parcels, land.area_m2)):
        rings = [[[[round(float(q[1]), 7), round(float(q[0]), 7)] for q in r] for r in part] for part in p.parts]
        g = {"type": "Polygon", "coordinates": rings[0]} if len(rings) == 1 else {"type": "MultiPolygon", "coordinates": rings}
        props = {"name": p.id, "owner": p.owner, "status": p.status, "status_as_written": p.status_said, "hectares": round(a / 1e4, 2), "setback_m": p.setback_m,
                 **{RENT[k]: v for k, v in p.rent.items()}}
        if take is not None:
            props["taking_part"] = "yes" if take[i] else "no"
        feats.append({"type": "Feature", "properties": props, "geometry": g})
    return {"type": "FeatureCollection", "features": feats}


def invented(path, to_latlon, west=-3400.0, east=3300.0, south=-6500.0, north=6500.0, rows: int = 8) -> Path:
    """An invented parcel file for the demonstrations and the tests: two columns of farms, two owners with land in two places,
    one refusal, one strip nobody drew and one double claim. Every name in it is made up."""
    import json  # noqa: PLC0415
    who = ["Baraka", "Chausiku", "Daudi", "Eshe", "Faraja", "Goma", "Baraka", "Hamisi", "Imani", "Juma", "Kito", "Eshe", "Lulu", "Mosi", "Neema", "Omari"]
    said = {"Baraka": "lease signed", "Chausiku": "lease signed", "Daudi": "negotiating", "Eshe": "lease signed", "Faraja": "refused", "Goma": "option signed",
            "Hamisi": "in talks", "Imani": "lease signed", "Juma": "", "Kito": "lease signed", "Lulu": "offer made", "Mosi": "lease signed", "Neema": "lease signed", "Omari": "option signed"}
    mid, step, feats = (west + east) / 2.0, (north - south) / rows, []
    for i in range(rows * 2):
        c, r = i % 2, i // 2
        x0, x1 = (west, mid) if c == 0 else (mid, east)
        y0, y1 = south + r * step, south + (r + 1) * step
        if i == 5:
            x0 -= 150.0                                    # a double claim with the farm to the west
        if i == 9:
            x0 += 260.0                                    # a strip that nobody drew
        o = who[i % len(who)]
        ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        ll = [to_latlon(px, py) for px, py in ring]
        feats.append({"type": "Feature", "properties": {"parcel_id": f"P{i + 1:02d}", "owner": f"{o} (invented)", "status": said[o], "rent_per_turbine": 4000 + 250 * (i % 4),
                                                        "rent_fixed": 300}, "geometry": {"type": "Polygon", "coordinates": [[[round(float(lo), 7), round(float(la), 7)] for la, lo in ll]]}})
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}, indent=1), encoding="utf-8")
    return path
