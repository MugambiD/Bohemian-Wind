"""The site baseline of a project: three ways to make one, its revisions, and the baseline assessment.

Three ways in. A desk baseline from open data (environment.desk_baseline), a baseline file of the user's own, or features added on
the map. Every change made in the program is the next revision: a new file in the project's constraints/ folder, named by the rules.
The file that came in is never written to, and the earlier revisions stay beside it.

What is entered in the program and is not part of the map is kept with the project's settings, under "study":

    register   the file of the restrictions register in use (register.py), and a mark of it
    stated     the entries of the register that are one plain distance, where an earlier version of the program looks for them
    stage      where the project stands, one of the sixteen stages; nothing is managed by it
    soon_days  a paper is marked when it ends within so many days
    foundation_m  half the width of a foundation, where the user has given it
    reach      how far out something is asked about, in km, where the project does not use the starting reach (libraries.py)
    said       what a person confirmed about a category: present or absent, by whom and when
    asked      whether a constraint was asked about or agreed in writing, and with whom
    areas      whose land each outline of the project area is, and who must agree
    basis      where a category's own value comes from (a rule and its clause, a screening profile, the user)

The assessment itself is environment.baseline_study: the same calculation for a project, for a file on its own and for a report.

[COMPLIANCE] A screening record prepared by the user. It is not an environmental impact assessment, and nothing made here says that a
legal requirement is met.
"""
from __future__ import annotations

import copy
import datetime as _dt
import json
import re
import shutil
import threading
from pathlib import Path

import numpy as np

from . import assumptions as assume
from . import jsonout, libraries, register, works_held
from .environment import baseline as bl
from .environment import baseline_study as bs
from .environment import desk_baseline as dk
from .environment import restrictions as restr
from .project import ProjectError

KEPT = {"stated": [], "said": {}, "asked": {}, "areas": {}, "basis": {}, "study_km": None, "register": {}, "stage": None, "soon_days": None, "foundation_m": None, "reach": {}, "standards": {}, "confidential": {}}
OUT = ("constraints", "assessment")
PICTURES = (".jpg", ".jpeg", ".png", ".webp", ".heic", ".tif", ".tiff")
MARKS = {"confirmed": "Verified", "changed": "Changed", "not visited": "Not visited"}
_CACHE: dict = {}
_STATED: dict = {}
_LOCK = threading.RLock()


def settings(project) -> dict:
    d = project.s.get("study") or {}
    return {k: copy.deepcopy(d.get(k) if d.get(k) is not None else v) for k, v in KEPT.items()}


def _put(project, **values) -> None:
    d = {**settings(project), **values}
    d = {k: v for k, v in d.items() if v not in ([], {}, None)}
    if d:
        project.s["study"] = d
    else:
        project.s.pop("study", None)
    project.save()


def _code(project) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", str(project.s.get("name") or ""))[:10].upper() or "PROJECT"


def _need(project) -> bl.Baseline:
    b = project.baseline()
    if b is None:
        raise ProjectError("The project has no site baseline yet: start one from open data, bring a file, or add the first feature on the map.")
    return b


def _area(project) -> bl.Baseline:
    """The project area to start from: that of the baseline there is, or the site boundary."""
    b = project.baseline()
    if b is not None:
        return b
    polys = [f for f in project.features("boundary") if f.kind == "polygon"]
    if not polys:
        raise ProjectError("First the project area: give a site boundary under Land and constraints, or draw it on the map.")
    try:
        return dk.from_boundary([f.coords for f in polys], [f.name or "" for f in polys], source="Site boundary of the project")
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e


def _join(project, b: bl.Baseline) -> dict:
    """What the project knew before joins a baseline begun here: its own zones and lines, its homes, and the buildings it fetched.
    From then on the baseline stands for them, in the layout as in the noise and flicker screening, so no land may come free and no
    home may be lost on the way."""
    from .environment import buildings  # noqa: PLC0415
    rel = project.s["layout"].get("buildings_file")
    f = project.folder / rel if rel else None
    try:
        fetched = buildings.load(f) if f is not None and f.is_file() else []
    except buildings.BuildingsError as e:
        raise ProjectError(str(e)) from e
    own, R = project.features("receptors"), project.s["layout"].get("rules") or {}
    rows, _ = buildings.combine(fetched, own, b.xy)
    zones = dk.join_zones(b, project.features("exclusions"), float(R.get("exclusion_buffer_m") or 0.0), float(R.get("line_buffer_m") or 0.0))
    return {**dk.join_homes(b, rows, [m for m in own if buildings.NOT_A_HOME.match(m.name or "")]), "zones": zones}


def _keep_setback(project) -> None:
    """The project's own setback from homes goes on as its value for homes and for buildings that may be homes, and, where it is the
    larger one, for schools, clinics, places of worship, lodges and villages: they counted as homes too. A baseline begun here
    takes no rule of the user's back to a starting value."""
    L, (tip, rotor) = project.s["layout"], project._tip_rotor()           # noqa: SLF001
    try:
        mine = float((L.get("rules") or {}).get("receptor_setback_m"))
    except (TypeError, ValueError):
        return
    for key in ("house", "building_unknown", "settlement", "school", "health", "worship", "lodge"):
        start = bl.buffer_of(bl.Item("point", "", "point", [], key, ""), {}, tip, rotor)[0]
        if key not in (L.get("baseline_buffers") or {}) and (mine > start + 0.5 or (key in ("house", "building_unknown") and mine < start - 0.5)):
            set_distance(project, key, mine, source="the project's setback from homes")


# ---------- revisions ----------

def history(project) -> list:
    """Every baseline file the project keeps, the newest revision last: [{"file", "name", "n", "rev", "date", "now"}]."""
    folder, now = project.folder / "constraints", project.s["layout"].get("baseline_file")
    out = []
    for f in folder.iterdir() if folder.is_dir() else []:
        nm = bl.parse_name(f.name)
        if nm and f.is_file():
            out.append({"file": project.rel(f), "name": f.name, "n": nm["n"], "rev": nm["rev"], "date": nm["date"], "now": project.rel(f) == now, "written": f.stat().st_mtime})
    return sorted(out, key=lambda r: (r["n"], r["rev"], r["date"], r["written"]))


def _use(project, path: Path) -> bl.Baseline:
    """Make a file in constraints/ the project's baseline, with its check list. The one before it stays where it is."""
    b = bl.read(path)
    if not b.ok:
        raise ProjectError(f"The baseline {path.name} has errors: {bl.first_errors(b, 3)}")
    project.keep_start(b.format)
    tip, rotor = project._tip_rotor()                                     # noqa: SLF001
    over = project.distances()
    bl.write_checklist(b, project.path("constraints", "x").parent, over, tip, rotor)
    project.s["layout"]["baseline_file"] = project.rel(path)
    project.s["results"]["baseline"] = bl.summary(b, over, tip, rotor)
    project.s["results"].pop("baseline_refused", None)
    project.save()
    return b


def _free(project, name: str) -> Path:
    """The path of the next revision: a name no file of the project has yet."""
    nm = bl.parse_name(name)
    taken = [h["rev"] for h in history(project) if h["n"] == nm["n"]]
    rev = max([nm["rev"], *[r + 1 for r in taken]])
    return project.path("constraints", f"{nm['date']}_{nm['code']}_Baseline{bl.TAGS[nm['n']]}_Rev{rev:02d}.zip")


def revise(project, change, n: int | None = None, start: bl.Baseline | None = None) -> bl.Baseline:
    """The next revision: the present baseline (or start) with change(b) made to it, written as a new file and put in use. When the
    new file does not pass the check nothing is kept, and the reason is given."""
    b = start if start is not None else project.baseline()
    first = b is None
    b = copy.deepcopy(_area(project) if first else b)
    if first:
        _join(project, b)
    change(b)
    path = _free(project, bl.next_name(b, n=n, code=_code(project)))
    bl.write(b, path, dk.sources_text(b) if dk.open_data(b) else "")
    got = bl.read(path)
    if not got.ok:
        why = bl.first_errors(got, 3)
        path.unlink(missing_ok=True)
        raise ProjectError(f"The change was not taken: {why}")
    if first:
        _keep_setback(project)
    return _use(project, path)


def start_desk(project, answer: dict | None = None, study_km: float | None = None, log=print) -> dict:
    """A desk baseline from OpenStreetMap for the project area, asked for now (or from an answer kept earlier). Where there is a
    baseline already, the map's features are renewed and everything else stays: what was added by hand, and what somebody has
    looked at on the ground."""
    area = _area(project)
    now = project.baseline()
    km = float(study_km if study_km not in (None, "") else settings(project)["study_km"] or bl.STUDY_KM)
    if not 0.2 <= km <= 20.0:
        raise ProjectError("The study area reaches 0.2 to 20 km round the project area.")
    tip, rotor = project._tip_rotor()                                     # noqa: SLF001
    over = project.distances(2)
    try:
        if answer is not None and answer.get("_invented"):
            log("This is the invented demonstration: its own invented map answers. Nothing is asked of the internet.")
        if answer is None:
            log(f"Asking OpenStreetMap for the features of the study area ({km:g} km round the project area). The corners of the area are sent, and nothing else.")
            answer = dk.fetch(area, km, over, tip, rotor, log, project.check_cancelled)
            dk.keep_answer(answer, project.path("constraints", "open data", f"openstreetmap_{_dt.date.today():%Y%m%d}.json.gz"))
        made = dk.make(area, answer, km, over, tip, rotor, _code(project), _dt.date.today())
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e
    kept = 0
    if now is not None:
        out_ = {g.get("id") for g in now.about.get("gone") or []}
        mine = [i for i in now.items if not dk.renewed(i) or i.status in bs.GROUND or (i.category == "house" and i.given != dk.OWN_NAME)]
        ids = {i.id for i in mine}
        made.items = mine + [i for i in made.items if i.id not in ids and i.id not in out_]
        made.about = {**{k: v for k, v in now.about.items() if k == "gone"}, **made.about}
        made.given_exclusion, made.given_buffer, made.survey = now.given_exclusion, now.given_buffer, now.survey
        made.areas, made.name, made.path = now.areas, now.name, now.path
        kept = len(mine)
    joined = _join(project, made)

    def nothing(_b) -> None:
        return None
    if now is None:
        _keep_setback(project)
        path = _free(project, made.path.name)
        bl.write(made, path, dk.sources_text(made))
        b = _use(project, path)
    else:
        b = revise(project, nothing, start=made)
    _put(project, study_km=None if km == bl.STUDY_KM else km)
    log(f"{b.path.name}: {len(b.items):,} features" + (f", {kept:,} of them from before" if kept else "") + ". Nobody has checked them on the ground.")
    if any(joined.values()):
        log("With them " + bs.joined_text(joined) + " that the project held already.")
    return {"file": project.rel(b.path), "features": len(b.items), "kept": kept, "server": made.about.get("server", "")}


def _new_id(b: bl.Baseline, prefix: str = "A") -> str:
    used = {i.id for i in b.items} | {g.get("id") for g in b.about.get("gone") or []}
    k = 1
    while f"{prefix}{k:02d}" in used:
        k += 1
    return f"{prefix}{k:02d}"


def _shape(d: dict) -> tuple:
    """(kind, coordinates) of something drawn on the map: [[lat, lon], ..]."""
    kind = str(d.get("kind") or "")
    try:
        pts = [(float(p[0]), float(p[1])) for p in d.get("coords") or []]
        if any(not (-90 <= a <= 90 and -180 <= c <= 180) for a, c in pts):
            raise ValueError
    except (TypeError, ValueError, IndexError):
        raise ProjectError("The place drawn is not a latitude and longitude.") from None
    need = {"point": 1, "line": 2, "polygon": 3}
    if kind not in need:
        raise ProjectError("A feature is a point, a line or an area.")
    if len(pts) < need[kind]:
        raise ProjectError({"point": "Click on the map where it is.", "line": "A line needs at least two points.", "polygon": "An area needs at least three corners."}[kind])
    if kind == "polygon":
        return kind, [pts + pts[:1] if pts[0] != pts[-1] else pts]
    return kind, pts[:1] if kind == "point" else pts


def feature(b: bl.Baseline, d: dict) -> bl.Item:
    """One feature as entered on the map or in the form, checked in words a person can act on."""
    kind, coords = _shape(d)
    key = str(d.get("category") or "")
    if key not in bl.BY_KEY:
        raise ProjectError("Choose what it is: one of the categories of the list.")
    c = bl.BY_KEY[key]
    letter = bl.KIND_LETTER[kind]
    if letter not in c.kinds:
        raise ProjectError(f"{c.label} is drawn as {' or '.join('an area' if k == 'A' else 'a ' + bl.KIND_WORD[k] for k in c.kinds)}, not as {'an area' if letter == 'A' else 'a ' + bl.KIND_WORD[letter]}.")
    own = None
    if d.get("distance_m") not in (None, ""):
        try:
            own = float(str(d["distance_m"]).replace(",", ""))
            if not 0.0 <= own <= 20000.0:
                raise ValueError
        except ValueError:
            raise ProjectError("The distance kept is a number of metres from 0 to 20,000.") from None
    if key == "other" and own is None:
        raise ProjectError("Something of the category Other needs its own distance, and a word on what it is.")
    src = str(d.get("source") or "").strip()[:40]
    if not src:
        raise ProjectError("Say where it is known from: satellite imagery, a field visit, a survey, an authority.")
    day = bl._date(d.get("date"))                                          # noqa: SLF001
    if d.get("date") and not day:
        raise ProjectError("The date is written as 2026-12-24, or a year alone.")
    nb, rc = d.get("nobuild"), d.get("receptor")
    asked = str(d.get("asked") or "")
    return bl.Item(role=kind, layer="", kind=kind, coords=coords, category=key, id=str(d.get("id") or "").strip()[:40] or _new_id(b), source=bl._source(src)[0], given=src,      # noqa: SLF001
                   buffer_file=own, nobuild=c.nobuild if nb is None else bool(nb), receptor=c.receptor if rc is None else bool(rc), notes=str(d.get("notes") or "").strip()[:200],
                   status="New" if d.get("visit") else str(d.get("status") or ""), photo="", name=str(d.get("name") or "").strip()[:80], date=day,
                   tenure=str(d.get("tenure") or "") if d.get("tenure") in bl.TENURE else "", agree=str(d.get("agree") or "").strip()[:60], asked=asked if asked in bl.ASKED else "")


def add_feature(project, d: dict) -> dict:
    """A point, a line or an area added on the map: the next revision. The first one of a project without a baseline makes the
    baseline, on the project area. A nest or roost with an expert's name also becomes a stated distance."""
    made = {}

    def change(b: bl.Baseline) -> None:
        it = feature(b, d)
        if any(i.id == it.id for i in b.items):
            raise ProjectError(f"The baseline has a feature called {it.id} already.")
        if d.get("photo"):
            it.photo = keep_photo(project, d["photo"], it.id)
        b.items.append(it)
        made["item"] = it
    b = revise(project, change, n=2 if d.get("visit") else None)
    it = made["item"]
    if it.category in bs.SURVEY_ONLY and str(d.get("expert") or "").strip() and it.buffer_file:
        add_stated(project, {"feature": it.id, "place": it.name, "distance_m": it.buffer_file, "who": d["expert"], "role": "expert", "date": d.get("date") or "",
                             "document": d.get("document") or "", "species": d.get("species") or ""})
    return {"file": project.rel(b.path), "id": it.id, "features": len(b.items)}


def draw_area(project, ring: list) -> dict:
    """The project area drawn on the map: the site boundary where there is no baseline, else a further revision with one outline more."""
    _, coords = _shape({"kind": "polygon", "coords": ring})
    if project.baseline() is None:
        from . import sitemap  # noqa: PLC0415
        try:
            dk.from_boundary([coords])                                       # an outline that no baseline could use is refused here, while its corners are still on the map
            return sitemap.save_boundary(project, [list(p) for p in coords[0][:-1]])
        except (bl.BaselineError, sitemap.SiteMapError) as e:
            raise ProjectError(str(e)) from e

    def change(b: bl.Baseline) -> None:
        b.project_area = [*b.project_area, coords]
        b.areas = [*(b.areas if len(b.areas) == len(b.project_area) - 1 else [{} for _ in b.project_area[:-1]]),
                   {"id": f"PA{len(b.project_area)}", "source": "Drawn on the map", "name": "", "notes": "", "date": f"{_dt.date.today():%Y-%m-%d}", "tenure": "", "agree": "", "asked": ""}]
        if b.study_area and not b.study_made:
            b.study_area = bl._study_hull(b, float(b.about.get("study_km") or bl.STUDY_KM))      # noqa: SLF001
    b = revise(project, change)
    return {"file": project.rel(b.path), "corners": len(coords[0]) - 1}


# ---------- the visit ----------

def keep_photo(project, source, fid: str) -> str:
    """A copy of a photo in the project, by the name the feature's record carries. The original stays where it is."""
    src = Path(str(source))
    if not src.is_file():
        raise ProjectError(f"The photo was not found: {src}")
    if src.suffix.lower() not in PICTURES:
        raise ProjectError(f"{src.name} is not a picture (JPG, PNG, WebP, HEIC or TIFF).")
    safe = re.sub(r"[^A-Za-z0-9_-]", "_", fid)[:40]
    k, dest = 1, project.path("constraints", "photos", f"{safe}{src.suffix.lower()}")
    while dest.exists():
        if dest.resolve() == src.resolve():
            return dest.name
        k += 1
        dest = project.path("constraints", "photos", f"{safe}_{k}{src.suffix.lower()}")
    shutil.copyfile(src, dest)
    return dest.name


def start_field(project) -> dict:
    """The check in the field begins: the present baseline as Baseline1B, every feature "Not visited" until somebody has been there."""
    b = _need(project)
    if (b.name or {}).get("n") == 2:
        raise ProjectError("The field check has begun already: its features are marked as they are seen.")

    def change(x: bl.Baseline) -> None:
        for i in x.items:
            i.status = i.status or "Not visited"
    got = revise(project, change, n=2)
    return {"file": project.rel(got.path), "features": len(got.items)}


def mark(project, marks: list, by: str = "", date: str = "") -> dict:
    """What the visit found, feature by feature, as the next revision of the field baseline. marks: [{"id", "is", "photo", "note",
    "category", "name", "distance_m"}]; "is": confirmed, changed, gone, not visited, home (somebody lives there) or not a home.

    A feature that is gone leaves the map, and stays in the record with its photo: it takes no land any more."""
    _need(project)
    day = bl._date(date) or f"{_dt.date.today():%Y-%m-%d}"                 # noqa: SLF001
    if not marks:
        raise ProjectError("Mark at least one feature first.")
    did: dict = {}

    def change(b: bl.Baseline) -> None:
        where: dict = {}
        for i in b.items:
            i.status = i.status or "Not visited"
            where.setdefault(i.id, []).append(i)
        gone = list(b.about.get("gone") or [])
        for m in marks:
            fid, what = str(m.get("id") or ""), str(m.get("is") or "").lower()
            its = where.get(fid)
            if not its:
                raise ProjectError(f"The baseline has no feature called {fid}.")
            photo = keep_photo(project, m["photo"], fid) if m.get("photo") else ""
            note = "; ".join(x for x in (str(m.get("note") or "").strip(), f"seen by {by}" if by else "") if x)
            for i in its:
                if what == "gone":
                    gone.append({"id": i.id, "name": i.name, "category": i.category, "photo": photo or i.photo, "note": note, "date": day, "source": i.given or i.source,
                                 "at": [round(float(np.mean([p[k] for p in (i.coords[0] if i.kind == "polygon" else i.coords)])), 6) for k in (0, 1)]})
                    continue
                if what in MARKS:
                    i.status = MARKS[what]
                elif what in ("home", "not a home"):
                    i.category, i.status = ("house" if what == "home" else "building"), "Verified"
                    c = bl.BY_KEY[i.category]
                    i.receptor, i.nobuild = c.receptor, c.nobuild
                    i.notes = i.notes.replace(dk.NOT_KNOWN, "")                    # somebody has looked now
                    note = "; ".join(x for x in ("somebody lives here" if what == "home" else "nobody lives here", note) if x)
                else:
                    raise ProjectError("A feature is confirmed, changed, gone, a home, not a home or not visited.")
                if m.get("category"):
                    if m["category"] not in bl.BY_KEY or bl.KIND_LETTER[i.kind] not in bl.BY_KEY[m["category"]].kinds:
                        raise ProjectError(f"{fid} cannot be a {m['category']}.")
                    i.category = m["category"]
                    i.receptor, i.nobuild = bl.BY_KEY[i.category].receptor, bl.BY_KEY[i.category].nobuild
                    i.status = "Changed"
                if m.get("name"):
                    i.name = str(m["name"]).strip()[:80]
                if m.get("distance_m") not in (None, ""):
                    i.buffer_file = float(m["distance_m"])
                if photo:
                    i.photo = "; ".join(x for x in (i.photo, photo) if x)[:80]
                if note:
                    i.notes = "; ".join(x for x in (note, i.notes) if x)[:200]
                if i.status in bs.GROUND:
                    i.date = day
            if what == "gone":
                b.items = [i for i in b.items if i.id != fid]
            did[what] = did.get(what, 0) + 1
        b.about = {**b.about, **({"gone": gone} if gone else {})}
    got = revise(project, change, n=2)
    return {"file": project.rel(got.path), "marked": did, "features": len(got.items)}


def take_not_found_out(project) -> dict:
    """The features a brought file marks as not found leave the map and stay in the record."""
    b = _need(project)
    ids = list(dict.fromkeys(i.id for i in b.items if i.status == "Not found"))
    return mark(project, [{"id": i, "is": "gone", "note": "marked as not found in the file"} for i in ids])


def visit(project) -> dict | None:
    """What the visit changed: the desk baseline against the field baseline, in features, in land left and in receptors."""
    b2 = project.baseline()
    if b2 is None or (b2.name or bl.parse_name(b2.path.name) or {}).get("n") != 2:
        return None
    first = [h for h in history(project) if h["n"] == 1]
    if not first:
        return None
    b1 = bl.read(project.folder / first[-1]["file"], check_name=False)
    if not b1.ok:
        return None
    tip, rotor = project._tip_rotor()                                      # noqa: SLF001
    r = bs.visit_effect(b1, b2, tip, rotor, project.distances(), None, _origin(project, b2), project.restrictions(b2), _terrain(project), project.foundation_m())
    r1, r2 = bs.receptors(b1), bs.receptors(b2)
    status = [i.status for i in b2.items]
    gone = [g for g in b2.about.get("gone") or []]
    return {"desk": first[-1]["name"], "field": b2.path.name, "confirmed": status.count("Verified"), "changed": status.count("Changed"), "new": status.count("New"),
            "gone": len(gone), "not_visited": len(status) - sum(status.count(s) for s in bs.GROUND), "left_desk_km2": r["left_desk_km2"], "left_field_km2": r["left_field_km2"],
            "change_km2": r["change_km2"], "receptors_desk": r1, "receptors_field": r2, "rows": r["rows"][:200], "rows_all": len(r["rows"])}


# ---------- what is entered beside the map ----------

def add_stated(project, d: dict) -> dict:
    """A distance somebody has stated for a named place: an entry of the register, no turbine within it, from the tower to the nearest point."""
    b = project.baseline()
    try:
        s = bs.read_stated(d, b)
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e
    r = restr.from_stated(s, b)
    return restr.to_stated(register.put(project, {k: v for k, v in r.items() if k != "id" or v}, prefix="S"))


def drop_stated(project, sid: str) -> None:
    if not any(r["id"] == sid for r in register.register(project)["records"]):
        raise ProjectError("There is no such stated distance.")
    register.drop(project, sid)


def say(project, key: str, state: str, by: str = "", date: str = "", note: str = "") -> None:
    """A person's word on a category: "present" or "absent"; "" takes it back. A word on birds and bats needs the expert and the date."""
    if key not in bl.BY_KEY:
        raise ProjectError(f"Unknown category {key!r}.")
    said = settings(project)["said"]
    if not state:
        said.pop(key, None)
    else:
        if state not in ("present", "absent"):
            raise ProjectError("A person confirms that something is present or absent.")
        day = bl._date(date)                                               # noqa: SLF001
        if date and not day:
            raise ProjectError("The date is written as 2026-12-24.")
        if state == "absent" and not str(by).strip():
            raise ProjectError("Say who looked: an absence rests on somebody who was there or who asked the authority.")
        if key in bs.SURVEY_ONLY and not (str(by).strip() and day):
            raise ProjectError("Birds and bats: name the expert and the date of the survey.")
        said[key] = {"state": state, "by": str(by).strip()[:120], "date": day, "note": str(note).strip()[:200]}
    _put(project, said=said)


def ask(project, key: str, state: str, who: str = "", note: str = "") -> None:
    """Whether a constraint was asked about: not asked, asked, agreed in writing. A field, not a task."""
    if key not in bl.BY_KEY:
        raise ProjectError(f"Unknown category {key!r}.")
    if state not in bl.ASKED:
        raise ProjectError(f"The state is one of: {', '.join(bl.ASKED)}.")
    asked = settings(project)["asked"]
    if state == "not asked" and not str(who).strip() and not str(note).strip():
        asked.pop(key, None)
    else:
        asked[key] = {"state": state, "who": str(who).strip()[:120], "note": str(note).strip()[:200]}
    _put(project, asked=asked)


def tenure(project, aid: str, kind: str = "", agree: str = "", asked: str = "not asked") -> None:
    """Whose land an outline of the project area is, and who must agree. Empty: not known."""
    b = _need(project)
    if aid not in {r["id"] for r in bs.area_rows(b, {})}:
        raise ProjectError(f"The project area has no outline called {aid}.")
    if kind and kind not in bl.TENURE:
        raise ProjectError(f"Land is {', '.join(bl.TENURE)}, or not known.")
    if asked not in bl.ASKED:
        raise ProjectError(f"The state is one of: {', '.join(bl.ASKED)}.")
    areas = settings(project)["areas"]
    areas[aid] = {"tenure": kind, "agree": str(agree).strip()[:120], "asked": asked}
    _put(project, areas=areas)


def set_distance(project, key: str, value, kind: str = "", source: str = "") -> None:
    """The distance of a category in this project, with what kind of value it is; empty: the feature's own, or the starting value."""
    kind = kind or assume.USER
    if kind not in assume.KINDS:
        raise ProjectError(f"A value is one of: {', '.join(assume.KINDS)}.")
    if kind in (assume.REGULATORY, assume.VALIDATED) and value not in (None, "") and not str(source).strip():
        raise ProjectError(f"A {kind} says where it is written: the regulation and its clause, or where the derivation can be read.")
    project.set_baseline_buffer(key, value)
    basis = settings(project)["basis"]
    basis.pop(key, None)
    if value not in (None, "") and (kind != assume.USER or str(source).strip()):
        basis[key] = {"kind": kind, "source": str(source).strip()[:200]}
    _put(project, basis=basis)


def use_profile(project, key: str) -> dict:
    """The distances of a screening profile become this project's: a value for each category the profile has one for. The others
    are left as they are."""
    try:
        p = assume.profile(key)
    except assume.AssumptionError as e:
        raise ProjectError(str(e)) from e
    vals = {k[len(assume.DISTANCE):]: v for k, v in p["values"].items() if k.startswith(assume.DISTANCE)}
    reach = {k[len(assume.REACH):]: v for k, v in p["values"].items() if k.startswith(assume.REACH)}
    if not vals and not reach:
        raise ProjectError(f"The profile “{p['name']}” holds no distance for a category of the baseline.")
    basis = settings(project)["basis"]
    for c, v in vals.items():
        project.set_baseline_buffer(c, v)
        basis[c] = {"kind": p["kinds"].get(assume.DISTANCE + c, assume.USER), "source": p["sources"].get(assume.DISTANCE + c, ""), "profile": p["name"]}
    _put(project, basis=basis, reach={**settings(project)["reach"], **reach})
    return {"profile": p["name"], "values": len(vals) + len(reach)}


def set_reach(project, what: str, km) -> None:
    """How far out something is asked about in this project; empty: the starting reach."""
    if what not in libraries.REACHES:
        raise ProjectError(f"Unknown reach {what!r}.")
    own = settings(project)["reach"]
    if km in (None, ""):
        own.pop(what, None)
    else:
        try:
            v = float(str(km).replace(",", ""))
            if not 0 <= v <= 200:
                raise ValueError
        except ValueError:
            raise ProjectError("A reach for asking is a number of kilometres from 0 to 200.") from None
        own[what] = v
    _put(project, reach=own)


def set_stage(project, stage) -> None:
    """Where the project stands, one of the sixteen stages; empty: not said. One line on the page: nothing is managed by it."""
    try:
        _put(project, stage=restr.stage_no(stage) if str(stage if stage is not None else "").strip() else None)
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e


def _count(v, what: str, lo: float, hi: float) -> float | None:
    if v in (None, ""):
        return None
    try:
        x = float(str(v).replace(",", "."))
        if not lo <= x <= hi:
            raise ValueError
    except ValueError:
        raise ProjectError(f"{what}: a number from {lo:g} to {hi:g}.") from None
    return x


def set_soon_days(project, days) -> None:
    """How many days before its end an entry of the register is marked; empty: 180."""
    v = _count(days, "Days before the end", 1, 1500)
    _put(project, soon_days=None if v is None or int(v) == restr.SOON_DAYS else int(v))


def set_foundation(project, metres) -> None:
    """Half the width of a foundation, for the distances counted from its edge; empty: not known, and half the rotor is counted."""
    _put(project, foundation_m=_count(metres, "Half the width of the foundation, m", 1, 40))


def leave_open(project, key: str) -> None:
    """The first of the three choices for a category whose distance is asked: nothing is held round it until somebody has answered. A
    working distance the project had for it, of its own or of the earlier format, ends."""
    if key not in bl.ASK_FIRST:
        raise ProjectError("Only a category whose distance is asked can be left open.")
    L = project.s["layout"]
    start = dict(L.get("baseline_start") or {})
    if start.pop(key, None) is not None:
        L["baseline_start"] = start
    L["baseline_open"] = sorted({*(L.get("baseline_open") or []), key})      # for a baseline that is still one of format 1, and for the one that follows it
    set_distance(project, key, "")


def take_value(project, key: str, vid: str) -> dict:
    """A published value taken as the project's own working distance for a category."""
    v = _published(vid, key)
    m = bl.buffer_rule_m(v["formula"], *project._tip_rotor()) if v.get("formula") else float(v["value"])              # noqa: SLF001
    set_distance(project, key, m, assume.USER, f"a published value taken as a working value: {libraries.source_text(v)}")
    return {"category": key, "value_m": m, "source": libraries.source_text(v)}


def _published(vid: str, key: str) -> dict:
    try:
        v = libraries.value(vid)
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e
    if key not in v["for"]:
        raise ProjectError(f"That value was not published for {bl.low(bl.BY_KEY[key].label) if key in bl.BY_KEY else key}.")
    if not libraries.can_be_tried(v):
        raise ProjectError(f"It is a {v['kind']}: it only widens what the page asks about, and is never drawn as an area without turbines.")
    return v


def try_value(project, key: str, vid: str, shape: bool = False) -> dict:
    """The third choice: a published value tried as a scenario. The land with it beside the land as it is; the project does not change."""
    v = _published(vid, key)
    a, land, b = assessment(project)
    its = [i for i in b.items if i.category == key and i.status != "Not found"]
    if not its:
        raise ProjectError(f"The baseline holds no {bl.low(bl.BY_KEY[key].label)}.")
    T = restr.Turbine(a["tip_m"], a["rotor_m"], project.foundation_m())
    r = {**restr.empty(), "id": "trial", "name": v["name"], "limit": "no_turbine", "form": "distance", "value": v["value"] if not v.get("formula") else None, "formula": v.get("formula") or "", "from": v["from"], "to": v["to"], "applies": ["turbines"],
         "set_by": "developer", "maturity": "working", "status": "active", "shapes": [{"kind": i.kind, "coords": i.coords, "feature": i.id} for i in its]}
    taken = restr.cells(r, land.grid, T, *bs.heights_on(land.grid, _terrain(project) if v["from"] == "tip_3d" else None))[0] & land.left
    left = land.left & ~taken
    lay = next((x for x in layouts_of(project) if x["now"]), None)
    near = restr.against([r], lay["turbines"], land.grid.to_xy, T)[0] if lay else None
    out = {"key": key, "label": bl.BY_KEY[key].label, "value": libraries.shown(v), "features": len(its), "rule": restr.rule_text(r), "left_km2": a["left_km2"], "left_with_km2": round(land.km2(left), 4), "takes_km2": round(land.km2(taken), 4),
           "turbines_nearer": [t["id"] for t in near["too_near"]] if near else [], "of": len(lay["turbines"]) if lay else 0, "project_changed": False}
    if shape:
        out["shape"] = bs.outlines(taken, land.grid)
    return out


def keep_profile(project, name: str, country: str = "") -> dict:
    """This project's own distances, kept as a screening profile on this computer for other projects."""
    over = {k: v for k, v in (project.s["layout"].get("baseline_buffers") or {}).items() if v not in (None, "")}
    if not over:
        raise ProjectError("There is no distance of your own to keep yet: set one for a category first.")
    basis = settings(project)["basis"]
    try:
        old = assume.profile(assume.slug(name))
    except assume.AssumptionError:
        old = {"values": {}, "kinds": {}, "sources": {}}
    try:
        p = assume.save_profile(name, {**old["values"], **{assume.DISTANCE + k: v for k, v in over.items()}}, country or old.get("country", ""), old.get("stage", ""), old.get("technology", ""),
                                {**old["kinds"], **{assume.DISTANCE + k: (basis.get(k) or {}).get("kind") or assume.USER for k in over}},
                                {**old["sources"], **{assume.DISTANCE + k: (basis.get(k) or {}).get("source") for k in over if (basis.get(k) or {}).get("source")}}, old.get("note", ""))
    except assume.AssumptionError as e:
        raise ProjectError(str(e)) from e
    return {"profile": p["name"], "values": len(over)}


# ---------- the assessment ----------

def layouts_of(project) -> list:
    """The present layout, and every scenario kept or being changed: what the stated distances are checked against."""
    from . import layouts  # noqa: PLC0415
    out = []
    lay = project.result("layout")
    if lay and lay.get("positions"):
        out.append({"name": "the present layout", "now": True, "turbines": [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in lay["positions"]]})
    folder = project.folder / layouts.FOLDER
    for x in layouts.sets(project):
        try:
            feats = json.loads((folder / f"{x['key']}.geojson").read_text(encoding="utf-8"))["features"]
            t = [{"id": str(f["properties"].get("name")), "lat": float(f["geometry"]["coordinates"][1]), "lon": float(f["geometry"]["coordinates"][0])} for f in feats]
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            continue
        if t:
            out.append({"name": x["name"], "now": False, "turbines": t})
    return out


def _fetched_inside(project, b: bl.Baseline) -> list:
    """The buildings "Get buildings" fetched within the study area: another count of the same homes."""
    rel = project.s["layout"].get("buildings_file")
    f = project.folder / rel if rel else None
    if f is None or not f.is_file():
        return []
    from .environment import buildings  # noqa: PLC0415
    try:
        rows = buildings.load(f)
    except buildings.BuildingsError:
        return []
    n = int(b.in_study_area(np.array([r["lat"] for r in rows]), np.array([r["lon"] for r in rows])).sum()) if rows else 0
    return [{"what": "the buildings fetched from OpenStreetMap and Microsoft", "n": n, "then": " They join this baseline when you ask the open map from this page."}]


def _mark(project) -> str:
    L, lay = project.s["layout"], project.result("layout") or {}
    reg = register.file_now(project)
    files = [L.get("baseline_file"), L.get("buildings_file"), project.rel(reg) if reg is not None else None, "terrain/grid.npz"]
    tools = project.folder / "tools"
    runs = sorted(d.name for d in tools.iterdir() if d.name.startswith(("access_roads_", "collector_network_", "design_chain_", "earthworks_"))) if tools.is_dir() else []
    stamps = []
    for rel in files:
        f = project.folder / rel if rel else None
        stamps.append([rel, f.stat().st_mtime_ns, f.stat().st_size] if f is not None and f.is_file() else [rel])
    kept = project.folder / "layouts"
    sets = [[f.name, f.stat().st_mtime_ns] for f in sorted(kept.glob("*json"))] if kept.is_dir() else []      # the turbines of each scenario, and its name
    return json.dumps([stamps, runs, (project.result("environment") or {}).get("at"), L.get("baseline_buffers") or {}, L.get("baseline_start") or {}, L.get("baseline_open") or [], project.s.get("study") or {}, project._tip_rotor(), lay.get("at"), sets, f"{_dt.date.today()}"], sort_keys=True, default=str)      # noqa: SLF001


def _terrain(project):
    """The ground heights the project holds, or None."""
    f = project.folder / "terrain" / "grid.npz"
    if not f.is_file():
        return None
    from .terrain import Grid  # noqa: PLC0415
    return Grid.load(f)


def _origin(project, b: bl.Baseline) -> tuple:
    """Where distances are measured from: the place the project's wind map is measured from, so that a turbine the layout keeps
    outside a distance is outside it here too."""
    try:
        s = project.site()
        return float(s["lat"]), float(s["lon"])
    except (ProjectError, KeyError, TypeError, ValueError) as e:
        if b is None:
            raise ProjectError("The place of this project is not known yet, so nothing can be measured in it.") from e
        return b.origin


def _of_one_state(project, work):
    """(what work(mark) makes, the mark of the project it belongs to). Another request may change the project while this one reads
    it: then it is worked out again, so that figures are never kept, or shown as up to date, for a state they do not belong to."""
    for last in (False, False, False, False, True):
        mark_ = _mark(project)
        try:
            got = work(mark_)
        except Exception:
            if last or _mark(project) == mark_:
                raise
            continue
        if _mark(project) == mark_:
            break
    return got, mark_


def assessment(project) -> tuple:
    """(the assessment, the land it was counted on, the baseline). Worked out once for a state of the project and kept in memory."""
    def work(mark_: str) -> tuple:
        hit = _CACHE.get(str(project.folder))
        if hit and hit[0] == mark_:
            return hit[1:]
        b = _need(project)
        register.refresh(project)
        a, land = _assemble(project, b, register.register(project))
        return a, land, b
    with _LOCK:
        got, mark_ = _of_one_state(project, work)
        _CACHE.clear()                                                      # one project at a time: the land of a large site is tens of megabytes
        _CACHE[str(project.folder)] = (mark_, *got)
        return got


def look(project) -> dict:
    """The assessment for a reader that may change nothing: the one in memory when it fits this state, else worked out without writing."""
    hit = _CACHE.get(str(project.folder))
    if hit and hit[0] == _mark(project):
        return hit[1]
    return _assemble(project, _need(project), register.register(project))[0]


def _assemble(project, b: bl.Baseline, reg: dict, hidden: dict | None = None) -> tuple:
    """The assessment of a baseline and a register, with what only a project knows of it. hidden: the cells of entries that are not shown."""
    S, (tip, rotor) = settings(project), project._tip_rotor()                                          # noqa: SLF001
    a, land = bs.assess(b, tip, rotor, project.distances(), S["basis"], None, S["said"], S["asked"], S["areas"], layouts_of(project),
                        _origin(project, b), other_counts=_fetched_inside(project, b), held=reg["records"], terrain=_terrain(project), foundation_m=project.foundation_m(), soon_days=S["soon_days"], reach=S["reach"],
                        hidden=hidden)
    a["register"] = {**a["register"], "file": reg["file"].name if reg["file"] else "", "rev": reg["rev"], "history": register.history(project), "stage": S["stage"],
                     "stage_text": restr.STAGES[S["stage"]] if S["stage"] is not None else ""}
    _works(project, a, b, reg["records"], tip, rotor, land.grid.to_xy, hidden is not None)
    lay = project.result("layout") or {}
    a["layout"] = {"turbines": len(lay.get("positions") or []), "at": lay.get("at") or "", "p50_gwh": lay.get("p50_gwh"), "capacity_mw": lay.get("capacity_mw"), "left_km2": (lay.get("constraints") or {}).get("buildable_km2"),
                   "stale": bool(lay) and bool(project.stale_reason("layout"))}
    a["views"] = _views(project, b, lay)
    a["history"] = [{k: v for k, v in h.items() if k != "written"} for h in history(project)]
    if a["stage"] == "desk" and b.about.get("asked_at") and not project.s["layout"].get("buildings_file") and not project.s.get("demo"):
        a["open"].append({"key": "one_source", "text": "Only OpenStreetMap was asked for buildings, and it misses many homes away from towns. “Get buildings” under Land and constraints also reads what a machine "
                          "found in pictures from above (Microsoft's footprints); they join this baseline when you ask the open map again."})
    a["visit"] = visit(project)
    a["study_km"] = S["study_km"] or b.about.get("study_km") or bl.STUDY_KM
    return a, land


def _works(project, a: dict, b: bl.Baseline, rows: list, tip: float, rotor: float, to_xy, outward: bool = False) -> None:
    """Roads, cables, the line, the substation and the crane pads against the restrictions that hold for them, the ground they open
    against an allowance, and the levels at homes against a threshold: each into its row of the register."""
    held = works_held.held(project)
    rows = restr.now(rows, b)
    by = works_held.check(rows, held, to_xy, restr.Turbine(tip, rotor, project.foundation_m()))
    foot, got = (works_held.footprint_ha(project) if any(r["form"] == "allowance" for r in rows) else None), (works_held.levels(project, outward) if any(r["form"] == "threshold" for r in rows) else {})
    a["works"] = {k: {q: w[q] for q in ("held", "from", "at", "what")} | {"n": len(w["shapes"]), "label": restr.WORKS[k]} for k, w in held.items()}
    acts = []
    for r, row in zip(rows, a["restrictions"]):
        row["works"] = by.get(r["id"], [])
        acts += [{"level": "act", "key": f"works:{r['id']}:{w['works']}", "now": True, "text": works_held.not_kept_text(r, w)} for w in row["works"] if w["state"] == "not kept"]
        row["value_check"] = None
        if r["status"] != "superseded" and restr.how(r)[0] or not r["known"]:
            if r["form"] == "allowance":
                row["value_check"] = {**works_held.allowance(r, foot), "named": []}
            elif r["form"] == "threshold" and r["unit"] in ("db", "h_year", "min_day"):
                row["value_check"] = works_held.threshold(r, got, to_xy)
        c = row["value_check"]
        if c and c["state"] == "not kept":
            acts.append({"level": "act", "key": f"value:{r['id']}", "now": True, "text": f"{r['name']}: {restr.rule_text(r)}, by {restr.who_text(r)}, is not kept: {c['why']}" + (". " + ", ".join(f"{n['name']} ({n['v']:g})" for n in c["named"][:6])
                         + (f" and {len(c['named']) - 6} more" if len(c["named"]) > 6 else "") if c["named"] else "") + "."})
    first = sum(1 for f in a["findings"] if f["level"] == "act")
    a["findings"][first:first] = acts


def _flat(project, b: bl.Baseline | None):
    """to_xy of the place everything is measured from, without a grid."""
    from .terrain import Grid  # noqa: PLC0415
    lat0, lon0 = _origin(project, b)
    return Grid(x=np.array([0.0, 1.0]), y=np.array([0.0, 1.0]), elev=np.zeros((2, 2)), lat0=lat0, lon0=lon0, source="flat").to_xy


def stated_by_layout(project) -> dict:
    """{a layout's name: the stated distances it does not keep, each with the turbines that stand too near}, for the table of
    layouts. {} when nobody has stated a distance: nothing is read then."""
    if not project.s["layout"].get("baseline_file") or not any(restr.is_plain(r) for r in register.register(project)["records"]):
        return {}

    def work(mark_: str) -> dict:
        hit = _STATED.get(str(project.folder))
        if hit and hit[0] == mark_:
            return hit[1]
        b = _need(project)
        stated, to_xy = project.stated_distances(b), _flat(project, b)
        out = {}
        for x in layouts_of(project):
            rows = [{"place": r["place"], "distance_m": r["distance_m"], "nearest": r["nearest"], "nearest_m": r["nearest_m"], "too_near": [t["id"] for t in r["too_near"]]}
                    for r in bs.check_stated(stated, x["turbines"], to_xy)]
            out["" if x["now"] else x["name"]] = rows
        return out
    with _LOCK:
        out, mark_ = _of_one_state(project, work)
        _STATED.clear()
        _STATED[str(project.folder)] = (mark_, out)
        return out


# the topics of the decision page, and the categories of the baseline that answer each
TOPICS = {"homes": ("house", "building_unknown", "settlement", "school", "health", "worship", "lodge", "workplace", "building"), "protected": ("protected_area", "outer_zone", "wildlife_corridor"),
          "heritage": ("cemetery", "sacred_site", "heritage"), "aviation": ("airfield", "radar"), "telecom": ("tower",)}


def evidence_of(project, b: bl.Baseline | None = None) -> dict:
    """{topic: evidence line} of the baseline, for the decision page: what it holds, whether somebody has seen it, and where a
    map holds none, that this is not the same as none there."""
    if b is None:
        from . import confidential  # noqa: PLC0415
        b = confidential.veil(project, _need(project)).b                     # the decision record is read outside the project
    said = settings(project)["said"]
    name = project.resolve(project.s["layout"]["baseline_file"]).name
    return {t: bs.topic_line(b, [bl.BY_KEY[k] for k in keys], said, f"site baseline {name}", t) for t, keys in TOPICS.items()}


def _views(project, b: bl.Baseline, lay: dict) -> list:
    if not any(i.category in bs.LOOKING for i in b.items):
        return []
    ground = _terrain(project)
    if ground is None:
        return []
    t = lay.get("turbine") or {}
    return bs.looked_at(b, ground, lay.get("positions") or [], float(t.get("hub_m") or 0.0), float(t.get("rotor_m") or 0.0))


def features_of(b: bl.Baseline, text: str = "", category: str = "", status: str = "", start: int = 0, most: int = 100) -> dict:
    """The features as a list for the screen, a page at a time."""
    t, centre = text.strip().lower(), bl.middle(b)
    rows = [i for i in b.items if (not category or i.category == category) and (not status or (i.status or "Not visited") == status)
            and (not t or t in f"{i.id} {i.name} {bl.BY_KEY[i.category].label} {i.notes}".lower())]
    return {"n": len(rows), "start": start, "rows": [{"id": i.id, "name": i.name, "category": i.category, "label": bl.BY_KEY[i.category].label, "where": bl.whereabouts(b, i, centre), "kind": i.kind, "status": i.status or "", "source": i.given or i.source,
                                                      "date": i.date, "notes": i.notes, "own_m": i.buffer_file, "photo": i.photo, "receptor": i.receptor} for i in rows[start:start + most]]}


def register_shapes(project, a: dict, land, rows: list) -> list:
    """The entries of the register that are more than one plain distance, as shapes for a map or a picture: [{"id", "name", "text",
    "state": "kept" | "not kept" | "open", "shapes": [(kind, coords)]}]. What the program works out is the ground it rules out; an entry
    whose value is not known, or that is only recorded, is its own place ("open")."""
    T = restr.Turbine(a["tip_m"], a["rotor_m"], project.foundation_m())
    told, out = {r["id"]: r for r in a["restrictions"]}, []
    for r in rows:
        if r["status"] == "superseded" or restr.is_plain(r) or not r["shapes"]:
            continue
        works = next((w for w in restr.WORKS if restr.kept_by_layout(r, w)), None)
        t = told.get(r["id"]) or {}
        now = next((x for x in t.get("layouts") or [] if x.get("now")), None)
        bad = bool(now and now["state"] == "not kept") or any(w["state"] == "not kept" for w in t.get("works") or [])
        got = []
        if works:
            z = bs.heights_on(land.grid, _terrain(project)) if r["form"] in ("surface", "volume") or r["from"] == "tip_3d" else (None, None)
            got = [("polygon", p) for p in bs.outlines(restr.cells(r, land.grid, T, *z, works)[0], land.grid)]
        out.append({"id": r["id"], "name": r["name"], "text": f"{restr.LIMITS[r['limit']][0]}: {restr.rule_text(r)}" + (". Not kept" if bad else ""), "state": "not kept" if got and bad else "kept" if got else "open",
                    "shapes": got or [(s["kind"], s["coords"]) for s in r["shapes"]]})
    return out


def take_out(project, key: str, shape: bool = False) -> dict:
    """What one constraint costs: the land that comes free without it. shape: with that land as areas for the map."""
    a, land, b = assessment(project)
    try:
        return bs.take_out(a, land, b, key, assume.SHIPPED["density_mw_km2"][1], shape)
    except bl.BaselineError as e:
        raise ProjectError(str(e)) from e


def set_study_km(project, km) -> None:
    """How far the study area reaches round the project area, for the next question to open data."""
    try:
        v = float(km)
        if not 0.2 <= v <= 20.0:
            raise ValueError
    except (TypeError, ValueError):
        raise ProjectError("The study area reaches 0.2 to 20 km round the project area.") from None
    _put(project, study_km=None if v == bl.STUDY_KM else v)


def energy_without(project, key: str, log=print) -> dict:
    """What one constraint costs in energy, two ways. Only this one: the same number of turbines placed twice by the same rules, with
    everything in place and without this one constraint. By itself: with no constraint of the baseline and the register, and with this one
    alone. By the layout's own calculation without fine-tuning. Nothing of it is kept as a result.

    It is a difference between two quick layouts, to say whether a constraint is worth a conversation. It is not the energy of a
    layout: run Layout and energy for that."""
    from .energy import EnergyError, assess, record  # noqa: PLC0415
    from .energy.turbine import air_density  # noqa: PLC0415
    from .project import _num  # noqa: PLC0415
    out = take_out(project, key)
    if not project.result("map"):
        return {**out, "energy": None, "why": "There is no wind map yet: run the wind map, and the energy can be worked out."}
    L, turbine, clim, site = project.s["layout"], project.turbine(), project.climate(), project.site()
    wf = project.wind_field(turbine.hub_m, log)
    grid = wf.grid
    quiet = lambda m: None                                                  # noqa: E731, ARG005
    base, free = (project.land_rules(wf, turbine, quiet, without=k) for k in ("", key))      # "": with everything in place
    elev = site.get("elevation_m") if site.get("elevation_m") is not None else float(grid.sample(0.0, 0.0))
    d = clim.get("density") or {}
    rho, _ = air_density(elev, turbine.hub_m, d.get("mean"), d.get("sensor_height_m"), reference=(project.result("longterm") or {}).get("reference_air"))
    n = int(_num(L.get("n_turbines"), "Number of turbines", 1, 150))
    kw = dict(lt_factor=project.speed_scale(clim)["scale"], alpha=project.alpha(clim)[0], rho_hub=rho, cross_d=float(L.get("cross_d")), along_d=float(L.get("along_d")),
              link_m=_num(L.get("link_m"), "Link distance", 0, 20000, True) or None, wake=L.get("wake") or "niayifar", refine=False, losses=record.losses_of(project), top_m=clim.get("height_m"),
              log=quiet)

    def place(mask) -> dict | None:
        project.check_cancelled()
        try:
            r = assess.design(wf, clim, mask, turbine, n, **kw)
        except EnergyError as e:
            log(f"  {e}")
            return None
        return {"turbines": r["n_placed"], "gwh": round(r["p50_gwh"], 2), "wake_loss_pct": round(r["wake_loss_pct"], 2)}
    log(f"{n} turbines placed with every constraint in place ...")
    was = place(base["mask"])
    log(f"... and without this: {bl.low(out['label'])} ...")
    now = place(free["mask"])
    e = {"with": was, "without": now, "n_asked": n, "left_km2": round(base["report"]["buildable_km2"], 3), "left_without_km2": round(free["report"]["buildable_km2"], 3)}
    log("... with none of the constraints, and with this one alone ...")
    bare, lone = (project.land_rules(wf, turbine, quiet, only=k) for k in ("", key))
    nothing, alone = place(bare["mask"]), place(lone["mask"])
    e["bare"], e["alone"] = nothing, alone
    if nothing and alone:
        e["by_itself_gwh"], e["by_itself_turbines"] = round(nothing["gwh"] - alone["gwh"], 2), nothing["turbines"] - alone["turbines"]
        e["by_itself_pct"] = round(100.0 * (1.0 - alone["gwh"] / nothing["gwh"]), 2) if nothing["gwh"] else None
    if was and now:
        e["gwh"], e["pct"] = round(now["gwh"] - was["gwh"], 2), round(100.0 * (now["gwh"] / was["gwh"] - 1.0), 2) if was["gwh"] else None
        e["turbines"] = now["turbines"] - was["turbines"]
        rated = float(turbine.rated_kw) / 1000.0
        if out.get("freed_mw") and now["turbines"]:                       # the land alone: by the rule of thumb, at what these turbines yield
            e["per_mw_gwh"] = round(now["gwh"] / (now["turbines"] * rated), 3)
            e["freed_gwh"] = round(out["freed_mw"] * e["per_mw_gwh"], 1)
    return {**out, "energy": e, "why": "" if was and now else "No layout can be placed on the land that is left."}


# ---------- files ----------

OWN_FILES = ("restricted_areas.zip", "restricted_areas.kmz", "stated_distances.zip", "assessment.csv", "assessment.json", "SOURCES.txt")
TABLE = ("category", "group", "features", "state", "confidence", "distance_m", "distance_kind", "distance_from", "by_itself_km2", "only_this_one_km2", "asked", "asked_who", "receptors")


def write(project) -> dict:
    """The assessment as files for a GIS program and a spreadsheet, in constraints/assessment/: the baseline with its no-build and
    no-turbine areas (shapefiles and a KMZ), the stated distances, the table, and the whole of it as JSON."""
    import csv  # noqa: PLC0415

    from . import gis  # noqa: PLC0415
    from . import confidential  # noqa: PLC0415
    o = confidential.outward(project)
    a, b, said = o.a, o.b, o.veil.said
    folder = project.path(*OUT, "x").parent
    for old in folder.iterdir():                                            # the files of the last time, and no other: something of the user's may lie here
        if old.is_file() and (old.name in OWN_FILES or re.fullmatch(r".+_assessment\.(zip|kmz)", old.name)):
            old.unlink()
    tip, rotor = project._tip_rotor()                                       # noqa: SLF001
    over = project.distances()
    lay = project.result("layout") or {}
    stem = f"{b.path.stem}_assessment"
    files = bl.export(b, folder, stem, over, tip, rotor, turbines_latlon=[(p["lat"], p["lon"]) for p in lay.get("positions") or []] or None, note=said)
    made = [{"file": files["zip"].name, "what": "The baseline as it was assessed, for QGIS and other GIS programs: every feature with its category and distance, one point a receptor, the no-build and the no-turbine area"},
            {"file": files["kmz"].name, "what": "The same for Google Earth"}]
    made += confidential.write_places(folder, o.places, o.veil, b.origin)
    st = [restr.to_stated(r) for r in o.rows if restr.is_plain(r)]
    if st:
        S = bl.Baseline(path=Path("s"), origin=b.origin)
        rings = []
        for s in st:
            S.items = [bl.Item("stated", "", s["kind"], s["coords"], "other", s["id"], buffer_file=float(s["distance_m"]))]
            for k, p in enumerate(bl.area_polygons(S, None, 0.0, 0.0, res=max(10.0, float(s["distance_m"]) / 200.0)), 1):
                rings.append(gis.GFeature("polygon", p, {"ID": s["id"] + (f"-{k}" if k > 1 else ""), "Place": s["place"], "Distance_m": s["distance_m"], "Stated_by": s["who"] or bs.ROLES[s["role"]],
                                                        "Role": s["role"], "Date": s["date"], "Document": s["document"], "Species": s["species"]}))
        parts = gis.write_shapefile(folder / "stated_distances", "polygon", rings, [("ID", "C", 12, 0), ("Place", "C", 120, 0), ("Distance_m", "N", 10, 1), ("Stated_by", "C", 120, 0), ("Role", "C", 12, 0),
                                                                                      ("Date", "C", 10, 0), ("Document", "C", 200, 0), ("Species", "C", 80, 0)], gis.crs_for(*b.origin))
        import zipfile  # noqa: PLC0415
        with zipfile.ZipFile(folder / "stated_distances.zip", "w", zipfile.ZIP_DEFLATED) as z:
            for f in parts:
                z.write(f, f.name)
                f.unlink()
            if said:
                z.writestr("READ_ME.txt", said + "\n")
        made.append({"file": "stated_distances.zip", "what": "The areas of the stated distances, with who stated each, when and where it is written"})
    with open(folder / "assessment.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(TABLE)
        for r in a["categories"]:
            d = r["distances_m"]
            w.writerow([r["label"], r["group"], r["n"], r["state"], r["confidence"], bs.distance_text(r) if r["not_known"] else f"{d[0]:g}" if len(d) == 1 else f"{d[0]:g} to {d[-1]:g}", r["distance_kind"], r["distance_source"], r["takes_km2"],
                        r["alone_km2"], r["asked"], r["asked_who"], r["receptors"]])
        for r in a["empty"]:
            w.writerow([r["label"], r["group"], "none mapped" if r["state"] == "none mapped" else "", r["state"], r["confidence"], "", "", "", "", "", "", "", ""])
        for q in (a["withheld"] or {}).get("areas", []):
            w.writerow([q["name"], "", "", "", "", "", "", "", q["km2"], "", "", "", ""])
        for text in (a["not_known"]["text"] if a["not_known"]["n"] else "", said):
            if text:
                w.writerow([text, *[""] * (len(TABLE) - 1)])
    made.append({"file": "assessment.csv", "what": "The table by category"})
    (folder / "assessment.json").write_text(jsonout.dumps(bs.for_file(a), indent=1, default=str), encoding="utf-8")
    made.append({"file": "assessment.json", "what": "Everything the assessment found, for another program"})
    if dk.open_data(b):
        (folder / "SOURCES.txt").write_text(dk.sources_text(b), encoding="utf-8")
        made.append({"file": "SOURCES.txt", "what": "The credit and the licence of the open data"})
    return {"folder": project.rel(folder), "files": made}
