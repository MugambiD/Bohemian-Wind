"""The turbine library: a folder on the user's own computer, one sub-folder a turbine, one file a version.

    Bohemian Wind projects/Turbine library/<turbine>/v001.json, v002.json, ...

A new import never writes over an earlier one: it becomes the next version, and a project that uses a version keeps it.
Nothing is sent anywhere. The environment variable BOHEMIAN_WIND_TURBINES names another folder.

Beside the user's turbines stand the public reference turbines that come with the program (shipped/, their sources and
licences in shipped/SOURCES.md). They are read-only and are nobody's product.

A manufacturer's figures are given to a developer under terms. They are marked, they stay on this computer, and an
export meant for someone else refuses them unless the user has recorded that they may be passed on.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from . import TurbineError
from .definition import Turbine, check, errors, from_dict

SHIPPED = Path(__file__).with_name("shipped")
ENV = "BOHEMIAN_WIND_TURBINES"
PUBLIC = "reference"                       # how a shipped turbine is named: reference:iea-3.4-130
IN_PROJECT = re.compile(r"\[library ([a-z0-9.\-]+) v(\d+)(?:, mode (.+))?\]$")


@dataclass(frozen=True)
class Entry:
    id: str
    version: int
    turbine: Turbine
    sha256: str
    added: str = ""
    note: str = ""
    shipped: bool = False

    @property
    def ref(self) -> str:
        return f"{PUBLIC}:{self.id}" if self.shipped else f"{self.id}@{self.version}"

    @property
    def project_key(self) -> str:
        """The name a project's turbine setting carries, readable and exact."""
        return f"{self.turbine.name} [library {self.id} v{self.version}]"

    def row(self) -> dict:
        t = self.turbine
        return {"ref": self.ref, "name": t.name, "maker": t.maker, "rated_kw": t.rated_kw, "rotor_m": t.rotor_m, "specific_power_w_m2": round(t.specific_power, 1),
                "hub_heights_m": list(t.hub_heights_m), "design_class": t.iec_class, "modes": [m.name for m in t.modes],
                "densities_kg_m3": sorted({x.air_density for x in t.mode().tables}), "thrust": all(x.ct is not None for x in t.mode().tables),
                "sound": any(m.sound for m in t.modes), "source": t.provenance.kind, "document": t.provenance.document, "private": t.private, "version": self.version,
                "shipped": self.shipped, "added": self.added, "note": self.note, "sha256": self.sha256}


def home(folder=None) -> Path:
    """The library's folder. It is made by the first import, not by looking."""
    return Path(folder or os.environ.get(ENV) or Path.home() / "Bohemian Wind projects" / "Turbine library").expanduser()


def slug(name: str) -> str:
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode("ascii").lower()
    s = re.sub(r"[^a-z0-9.]+", "-", s).strip("-.")[:60].strip("-.")
    if not s:
        raise TurbineError("The turbine needs a name with letters or figures in it.")
    if re.fullmatch(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", s):      # names Windows keeps for itself
        s = "t-" + s
    return s


def _load(path: Path) -> Entry:
    try:
        d = json.loads(path.read_text("utf-8"))
        t = from_dict(d["turbine"])
        e = Entry(path.parent.name, int(path.stem[1:]), t, t.fingerprint(), str(d.get("added") or ""), str(d.get("note") or ""))
    except (OSError, KeyError, ValueError, TypeError) as ex:
        raise TurbineError(f"{path.name} of {path.parent.name} in the turbine library cannot be read: {ex}.") from None
    if d.get("sha256") != e.sha256:
        raise TurbineError(f"{path.name} of {path.parent.name} in the turbine library was changed after it was stored (its mark does not agree): import the turbine again "
                           "as a new version instead of editing the file.")
    return e


def versions(id_: str, folder=None) -> list:
    """The version numbers of a turbine, oldest first."""
    d = home(folder) / id_
    return sorted(int(p.stem[1:]) for p in d.glob("v*.json") if re.fullmatch(r"v\d+", p.stem)) if d.is_dir() else []


def add(t: Turbine, folder=None, note: str = "") -> tuple:
    """Store a turbine: (entry, whether it is new). The checks run first, and an error stops it. The same content again gives
    the version that is there."""
    bad = errors(check(t))
    if bad:
        raise TurbineError("The turbine was not stored. " + " ".join(f"{f.where}: {f.text}" for f in bad[:4]) + (f" And {len(bad) - 4} more." if len(bad) > 4 else ""))
    id_, mark = slug(t.name), t.fingerprint()
    old = versions(id_, folder)
    for v in old:
        e = _load(home(folder) / id_ / f"v{v:03d}.json")
        if _same(e.turbine, t):
            return e, False
    d = home(folder) / id_
    d.mkdir(parents=True, exist_ok=True)
    v = (old[-1] if old else 0) + 1
    path = d / f"v{v:03d}.json"
    body = {"turbine": t.to_dict(), "sha256": mark, "added": f"{datetime.now():%Y-%m-%d %H:%M}", "note": note.strip()}
    with open(path, "x", encoding="utf-8") as fh:                 # "x": never over a file that is there
        fh.write(json.dumps(body, indent=1, ensure_ascii=False) + "\n")
    return _load(path), True


def _same(a: Turbine, b: Turbine) -> bool:
    """The same turbine but for the day it was entered."""
    x, y = a.to_dict(), b.to_dict()
    for d in (x, y):
        d["provenance"].pop("entered_on", None)
    return x == y


def shipped() -> list:
    out = []
    for p in sorted(SHIPPED.glob("*.json")):
        t = from_dict(json.loads(p.read_text("utf-8")))
        out.append(Entry(p.stem, 1, t, t.fingerprint(), shipped=True))
    return out


def get(ref: str, folder=None) -> Entry:
    """The turbine of a reference: "name" (its newest version), "name@2", "reference:iea-3.4-130", or a project's own key. A key of a
    project that carries its turbine (keep_in) gives the project's own copy: another computer's library may hold something else by that name."""
    ref = str(ref or "").strip()
    m = IN_PROJECT.search(ref)
    if m:
        own = _CARRIED.get((m.group(1), int(m.group(2)))) if folder is None else None
        if own is not None and own.is_file():
            return _load(own)
        ref = f"{m.group(1)}@{m.group(2)}"
    if ref.startswith(f"{PUBLIC}:"):
        for e in shipped():
            if e.id == ref.split(":", 1)[1].strip().lower():
                return e
        raise TurbineError(f"There is no reference turbine {ref!r}. They are: {', '.join(e.ref for e in shipped())}.")
    id_, _, v = ref.partition("@")
    id_ = id_ if (home(folder) / id_).is_dir() and re.fullmatch(r"[a-z0-9.\-]+", id_) else (slug(id_) if id_ else "")
    have = versions(id_, folder) if id_ else []
    if not have:
        plain = next((e for e in shipped() if e.id == ref.strip().lower()), None)      # "IEA-3.4-130" typed as people say it
        if plain is not None:
            return plain
        known = [e.ref for e in entries(folder=folder, reference=True)]
        raise TurbineError(f"There is no turbine {ref!r} in the library on this computer ({home(folder)}). It holds: {', '.join(known[:20])}.")
    if v and (not v.isdigit() or int(v) not in have):
        raise TurbineError(f"{id_} has no version {v}: it has {', '.join(map(str, have))}.")
    return _load(home(folder) / id_ / f"v{int(v) if v else have[-1]:03d}.json")


def entries(words: str = "", folder=None, every_version: bool = False, reference: bool = True) -> list:
    """The turbines whose name, maker, class, document or note hold every word given; the user's own first."""
    out = []
    root = home(folder)
    for d in sorted(p for p in root.iterdir() if p.is_dir()) if root.is_dir() else []:
        v = versions(d.name, folder)
        for n in (v if every_version else v[-1:]):
            out.append(_load(d / f"v{n:03d}.json"))
    out += shipped() if reference else []
    want = [w for w in str(words or "").lower().split() if w]

    def text(e):
        t = e.turbine
        return " ".join([e.ref, t.name, t.maker, t.iec_class, t.provenance.kind, t.provenance.document, e.note, f"{t.rated_kw / 1000:g}MW", f"{t.rated_kw:g}kW", f"{t.rotor_m:g}m",
                         *(m.name for m in t.modes)]).lower()
    return [e for e in out if all(w in text(e) for w in want)]


def differences(a: Turbine, b: Turbine) -> list:
    """What changed between two turbines or two versions, in words: [(what, first, second)]."""
    import numpy as np  # noqa: PLC0415
    f = lambda v: "not given" if v in (None, "", []) else ", ".join(f"{x:g}" for x in v) if isinstance(v, list) else f"{v:g}" if isinstance(v, float) else str(v)  # noqa: E731
    out = [(k, f(x), f(y)) for k, x, y in (("Name", a.name, b.name), ("Rated power, kW", a.rated_kw, b.rated_kw), ("Rotor diameter, m", a.rotor_m, b.rotor_m),
                                           ("Hub heights, m", a.hub_heights_m, b.hub_heights_m), ("Design class", a.iec_class, b.iec_class),
                                           ("Source", a.provenance.kind, b.provenance.kind), ("Document", a.provenance.document, b.provenance.document),
                                           ("Document date", a.provenance.document_date, b.provenance.document_date)) if x != y]
    for m in a.modes:
        n = next((x for x in b.modes if x.name == m.name), None)
        if n is None:
            out.append((f"Mode {m.name}", "there", "not there"))
            continue
        out += [(f"{m.name}: {k}", f(x), f(y)) for k, x, y in (("cut-in, m/s", m.cut_in, n.cut_in), ("cut-out, m/s", m.cut_out, n.cut_out), ("re-cut-in, m/s", m.recut_in, n.recut_in)) if x != y]
        ta, tb = ({x.air_density: x for x in q.tables} for q in (m, n))
        for rho in sorted(set(ta) | set(tb)):
            if rho not in ta or rho not in tb:
                out.append((f"{m.name}: table for {rho:g} kg/m³", "there" if rho in ta else "not there", "there" if rho in tb else "not there"))
                continue
            x, y = ta[rho], tb[rho]
            v = np.union1d(x.ws, y.ws)
            pa, pb = np.interp(v, x.ws, x.power_kw), np.interp(v, y.ws, y.power_kw)
            i = int(np.argmax(np.abs(pa - pb)))
            if abs(pa[i] - pb[i]) > 1e-6:
                out.append((f"{m.name}, {rho:g} kg/m³: power, largest change at {v[i]:g} m/s", f"{pa[i]:,.1f} kW", f"{pb[i]:,.1f} kW"))
            if (x.ct is None) != (y.ct is None):
                out.append((f"{m.name}, {rho:g} kg/m³: thrust", "not given" if x.ct is None else "given", "not given" if y.ct is None else "given"))
            elif x.ct is not None:
                ca, cb = np.interp(v, x.ws, x.ct), np.interp(v, y.ws, y.ct)
                j = int(np.argmax(np.abs(ca - cb)))
                if abs(ca[j] - cb[j]) > 1e-9:
                    out.append((f"{m.name}, {rho:g} kg/m³: thrust coefficient, largest change at {v[j]:g} m/s", f"{ca[j]:.3f}", f"{cb[j]:.3f}"))
    out += [(f"Mode {n.name}", "not there", "there") for n in b.modes if n.name not in {m.name for m in a.modes}]
    return out


def export(entry: Entry, path, to_share: bool = True) -> list:
    """Write a turbine of the library to a file; returns what that format could not hold. to_share: the file is meant for
    someone else, and a private turbine is refused."""
    from . import formats  # noqa: PLC0415
    t = entry.turbine
    if to_share and t.private:
        p = t.provenance
        why = "are marked as not to be passed on" if p.may_share is False else "come from a manufacturer, and nobody has recorded that they may be passed on"
        raise TurbineError(f"{t.name} was not exported for sharing: its figures {why}. Ask {t.maker or 'the maker'} for that permission and import the turbine again saying so, or "
                           "export it for your own use.")
    return formats.write(t, path)


# ---------- a library turbine in a project ----------

CARRIED = "turbines"                       # in the project's folder: the turbine its layout names, stored as in the library
_CARRIED: dict = {}                        # (id, version) -> its file, of the project in use


def carried_by(project_folder) -> None:
    """A project is opened, or asks for its turbine: the turbines it carries are known by their names from here on, and those of the project
    before it no longer."""
    _CARRIED.clear()
    for p in (Path(project_folder) / CARRIED).glob("*/v*.json"):
        if re.fullmatch(r"v\d+", p.stem):
            _CARRIED[(p.parent.name, int(p.stem[1:]))] = p


def keep_in(project_folder, key: str) -> str:
    """Give a project a copy of the library turbine its layout names, so that it runs on another computer too. Figures that may not be
    passed on are not copied: a project is a thing people pass on. Says "kept", "private", or "" when there is no such turbine here."""
    m = IN_PROJECT.search(str(key or ""))
    if not m:
        return ""
    here = Path(project_folder) / CARRIED / m.group(1) / f"v{int(m.group(2)):03d}.json"
    if here.is_file():
        return "kept"
    there = home() / m.group(1) / here.name
    try:
        e = _load(there)
    except TurbineError:
        return ""
    if e.turbine.private:
        return "private"
    here.parent.mkdir(parents=True, exist_ok=True)
    here.write_bytes(there.read_bytes())
    _CARRIED[(m.group(1), int(m.group(2)))] = here
    return "kept"


def file_of(project_folder, key: str) -> Path | None:
    """The file that holds the library turbine of a project's layout: the project's own copy, or the one in the library on this computer."""
    m = IN_PROJECT.search(str(key or ""))
    if not m:
        return None
    name = f"v{int(m.group(2)):03d}.json"
    return next((f for f in (Path(project_folder) / CARRIED / m.group(1) / name, home() / m.group(1) / name) if f.is_file()), None)


def where(project_folder, key: str) -> dict:
    """Where the turbine of a project's layout is found: {"in_library", "in_project", "private", "name"}, for the screen."""
    m = IN_PROJECT.search(str(key or ""))
    if not m:
        return {}
    name = f"v{int(m.group(2)):03d}.json"
    own, lib = Path(project_folder) / CARRIED / m.group(1) / name, home() / m.group(1) / name
    out = {"in_library": False, "in_project": own.is_file(), "private": False, "name": str(key)[:m.start()].strip()}
    try:
        e = _load(own) if own.is_file() else None
        if lib.is_file():
            q = _load(lib)
            out.update(in_library=e is None or q.sha256 == e.sha256, private=q.turbine.private if e is None else False)
    except TurbineError:
        pass
    return out


def reference_like(key: str, size: dict | None = None) -> Entry | None:
    """The reference turbine whose first copy a project's turbine is, known by its name and by the size the finished layout kept. For a
    project from before projects carried their turbine, on a computer whose library holds none by that name: every copy of the program
    brings the reference turbines along."""
    m = IN_PROJECT.search(str(key or ""))
    if not m or int(m.group(2)) != 1 or versions(m.group(1)):
        return None
    for e in shipped():
        own = {"rated_kw": e.turbine.rated_kw, "rotor_m": e.turbine.rotor_m}
        if slug(e.turbine.name) == m.group(1) and all(abs(float(size[k]) - v) < 0.5 for k, v in own.items() if (size or {}).get(k)):
            return e
    return None


def adopt(project_folder, key: str) -> Entry:
    """The turbine that came with a project, stored in the library on this computer as well."""
    m = IN_PROJECT.search(str(key or ""))
    own = Path(project_folder) / CARRIED / (m.group(1) if m else "") / f"v{int(m.group(2)) if m else 0:03d}.json"
    if not m or not own.is_file():
        raise TurbineError("This project carries no turbine of its own.")
    e = _load(own)
    return add(e.turbine, note=e.note or "came with a project")[0]


def named(name: str) -> str:
    """The key a project's setting takes for a turbine named by a person: its full key, its name, or its id with or without a version."""
    e = get(name)
    if e.shipped:                                                  # a public reference turbine: the library keeps a copy of it, and the project names that version
        e = add(e.turbine, note="a copy of the reference turbine")[0]
    key = str(name).strip() if in_project(name) else e.project_key
    for_layout(key, max((e.turbine.hub_heights_m or [0.0])[0], e.turbine.rotor_m / 2 + 15))          # it needs its thrust curve
    return key


def nearest(name: str, others=()) -> list:
    """The names most like a name that is not there: what a person may have meant."""
    import difflib  # noqa: PLC0415
    known = {k.lower(): k for k in (*others, *(e.turbine.name for e in entries(reference=False)))}
    low = str(name).lower()
    return [known[k] for k in dict.fromkeys(difflib.get_close_matches(low, known, 3, 0.3) + [k for k in known if any(w in k for w in re.findall(r"\d+(?:\.\d+)?", low))])][:4]

def in_project(key) -> bool:
    """Whether a project's turbine setting names a turbine of the library."""
    return bool(IN_PROJECT.search(str(key or "")))


def for_layout(key: str, hub_m: float):
    """The library turbine a project names, as the energy step takes it. It needs a thrust curve, for the wakes."""
    from ..energy.turbine import Turbine as LayoutTurbine  # noqa: PLC0415
    e, m = get(key), IN_PROJECT.search(key)
    t = e.turbine
    mode = t.mode(m.group(3) or "")
    if any(x.ct is None for x in mode.tables):
        raise TurbineError(f"{t.name} has no thrust curve, and a layout's wakes cannot be worked out without one. Ask the maker for the thrust coefficients, or choose another turbine.")
    if hub_m < t.rotor_m / 2 + 15:
        raise TurbineError("The hub height leaves less than 15 m between the blade tip and the ground.")
    cut_out = mode.cut_out if mode.cut_out is not None else max(x.ws[-1] for x in mode.tables)
    return LayoutTurbine(t.name, t.rated_kw, t.rotor_m, hub_m, mode.cut_in if mode.cut_in is not None else mode.tables[0].ws[0], cut_out, key)


def wake_turbine(key: str, hub_m: float, rho: float):
    """The same turbine for PyWake, its curve in the site's air."""
    from .energy import pywake_turbine  # noqa: PLC0415
    m = IN_PROJECT.search(key)
    return pywake_turbine(get(key).turbine, hub_m, rho, m.group(3) or "")


def said_with_layout(key: str) -> str:
    """What a layout made with a library turbine says about it, wherever its result is shown."""
    e, m = get(key), IN_PROJECT.search(key)
    t, p = e.turbine, e.turbine.provenance
    mode = t.mode(m.group(3) or "")
    text = (f"This layout was worked out with {t.name} from the turbine library on this computer (version {e.version}, {mode.name} mode; source: {p.kind}" + (f", {p.document}" if p.document else "")
            + ").")
    if t.private:
        text += " Its figures are marked as not to be passed on: ask the maker before you pass on energy figures that follow from them."
    if mode.cut_out is not None and mode.cut_out > 25.0:
        text += f" It runs up to {mode.cut_out:g} m/s; the energy above 25 m/s is not counted in a layout."
    return text


_BEFORE = re.compile(r", not with the program's generic turbine\. Where a text or a report of this project calls the turbine generic, .*? that does not hold for this layout\.")


def said_today(lay: dict) -> None:
    """A layout that an earlier version made with a library turbine: its stored words name that turbine now, where they called it generic
    or corrected themselves. No figure is touched."""
    from ..energy import budget  # noqa: PLC0415
    from ..energy.turbine import called  # noqa: PLC0415
    own = called(lay.get("turbine"))
    if not own:
        return
    for k in ("cautions", "warnings", "notes"):
        if isinstance(lay.get(k), list):
            lay[k] = [_BEFORE.sub(".", x) if isinstance(x, str) else x for x in lay[k]]
    u = lay.get("uncertainty")
    if isinstance(u, dict) and budget.GENERIC_CURVE in (u.get("terms_energy_pct") or {}):
        named = next(k for k in budget.energy_terms_for(lay["turbine"]) if k.startswith("Power curve"))
        u["terms_energy_pct"] = {named if k == budget.GENERIC_CURVE else k: v for k, v in u["terms_energy_pct"].items()}


def references() -> list:
    """The public reference turbines that a layout can use and the library holds no copy of yet: [{"key", "name", sizes}]. Chosen in a project, one of
    them is copied into the library."""
    try:
        own = {e.turbine.name: e.turbine for e in entries(reference=False)}
        return [{"key": e.ref, "name": e.turbine.name, "rated_kw": e.turbine.rated_kw, "rotor_m": e.turbine.rotor_m} for e in shipped()
                if not (e.turbine.name in own and _same(own[e.turbine.name], e.turbine)) and e.turbine.hub_heights_m and all(x.ct is not None for x in e.turbine.mode().tables)]
    except (TurbineError, OSError):
        return []


def choices() -> list:
    """The user's own turbines that a layout can use, for the turbine setting of a project: [{"key", name, sizes}]. A library that
    cannot be read never stops the program."""
    out = []
    try:
        for e in entries(reference=False):
            t = e.turbine
            if t.hub_heights_m and all(x.ct is not None for x in t.mode().tables):
                out.append({"key": e.project_key, **for_layout(e.project_key, max(t.hub_heights_m[0], t.rotor_m / 2 + 15)).as_dict()})
    except (TurbineError, OSError):
        pass
    return out
