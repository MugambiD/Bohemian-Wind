"""The model catalogue: every calculation method the program can run, with what it needs, what it assumes, its
licence, its version and how far it has been tested.

One door for a model that is added: one file, laid into the folder more_models of the program, that ends with add(Model(...)). The program
finds it at the next start. It stands on the screens, on the command line, for the assistant and in the reports, beside the models that come
with the program, and nothing else has to be changed. A model that is only being tried can lie in a folder of your own that the environment
variable BOHEMIAN_WIND_MODELS names. How to write one, family by family, is in docs/methods/adding-a-model.md.

A model plugs in through its adapter: a function that takes the shared inputs of its family and returns results in common units.

flow       adapter(FlowContext) -> FlowResult       the wind speed at every cell over the speed at the reference point, by direction (flow/fields.py)
wake       adapter(WakeCase) -> wind speeds         the wind each turbine meets behind the others, by direction and speed, m/s (energy/wakes.py)
longterm   adapter(Hours, seed) -> function         learns from the hours that mast and reference share; the function gives the mast's wind for other hours (longterm/mcp.py)
noise      adapter(SoundCase) -> dB                 what the way adds to a turbine's sound power at each home, in eight octave bands (environment/noise_bands.py)
ai         adapter(table, values) -> function       learns values from a table of numbers and gives them for another table; used for the long term and for gaps

Evidence labels say how far a model has been tested. They never restrict who may use it:
Experimental            integrated and working, with documented assumptions and limits
Calculation-verified    checked against analytical solutions, published examples or independently calculated values
Measurement-validated   tested against independent real measurements the model did not see, under stated conditions
Recommended             enough evidence for use within a stated range of conditions (for a defined application)

Passing a calculation check proves the arithmetic, not that the method fits a site. A result another party reproduced
from the same measurements is an independent reproduction: it counts as calculation-verified, not as validation.
Validation is by application, terrain and conditions, so a validated or recommended model names them (conditions).

Three things are kept apart: a calculation check (the arithmetic is right), a measurement validation (the method fits
the conditions named) and an independent review (a named outside party read the method and the evidence). A label says
nothing about review: each model carries its own review line, and "none on record" is the truth until one has happened.

A model that is added never replaces a default: the defaults are named here and change only by a decision.
[COMPLIANCE] Every model gives developer-prepared screening estimates, whatever its label.
"""
from __future__ import annotations

import hashlib
import importlib
import importlib.util
import os
import re
import sys
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

LABELS = ("Experimental", "Calculation-verified", "Measurement-validated", "Recommended")
LABEL_MEANING = {
    "Experimental": "Integrated and working, with documented assumptions and limits. Not yet checked against known answers.",
    "Calculation-verified": "Checked against analytical solutions, published examples or independently calculated values. "
                            "That proves the calculation, not that the method fits a given site.",
    "Measurement-validated": "Tested against independent real measurements the model did not see, under the conditions named.",
    "Recommended": "Recommended for a defined application: enough evidence for use within the range of conditions named.",
}
NEEDS_CONDITIONS = ("Measurement-validated", "Recommended")
FAMILIES = {"flow": "Wind flow over terrain", "wake": "Wakes and farm energy", "noise": "Noise at homes",
            "flicker": "Shadow flicker", "longterm": "Long-term correction", "resource": "Wind resource without a mast",
            "correction": "Wind-map correction by measured masts", "measurement": "Measurements: sensors and wind profiles",
            "density": "Power curve at the site's air density", "suitability": "Turbine suitability screening",
            "civil": "Preliminary civil works", "electrical": "Preliminary electrical works",
            "layout": "Turbine positions", "economics": "Project economics", "ai": "Learned methods (optional)", "preview": "Live preview while moving turbines (never a result)"}


@dataclass
class Model:
    key: str
    family: str
    name: str
    method: str
    inputs: str
    assumptions: str
    computing: str
    licence: str
    source: str
    label: str = "Experimental"
    evidence: str = ""                 # what the label rests on
    evidence_ref: str = ""             # where that evidence can be read (a page of the docs, a test file)
    conditions: str = ""               # for a validated or recommended model: the application, terrain and conditions
    review: str = ""                   # an independent review: who, when and where it can be read; empty: none on record
    default: bool = False              # the family's guided default
    bundled: bool = True               # comes with the program; False: an optional install of the user's
    version: Callable[[], str] | None = field(default=None, repr=False)
    available: Callable[[], tuple] | None = field(default=None, repr=False)   # -> (bool, why not)
    adapter: Callable | None = field(default=None, repr=False)
    more: dict = field(default_factory=dict, repr=False)       # what the tools of its family want to know beside, for a model that is added (docs/methods/adding-a-model.md)
    file: str = ""                     # the name of the file it was added with; empty: it is a part of the program

    def describe(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if k not in ("version", "available", "adapter", "more")}
        try:
            d["version"] = self.version() if self.version else ""
        except Exception:  # noqa: BLE001
            d["version"] = ""
        try:
            ok, why = self.available() if self.available else (True, "")
        except Exception as e:  # noqa: BLE001
            ok, why = False, str(e)
        d["available"], d["not_available_because"] = bool(ok), why
        d["family_name"] = FAMILIES.get(self.family, self.family)
        d["label_meaning"] = LABEL_MEANING.get(self.label, "")
        d["independent_review"] = self.review.strip() or "none on record"
        return d


_REGISTRY: dict = {}


class ModelError(RuntimeError):
    pass


def register(model: Model) -> Model:
    if model.label not in LABELS:
        raise ModelError(f"Unknown evidence label {model.label!r} for {model.key}.")
    if model.label in NEEDS_CONDITIONS and not model.conditions.strip():
        raise ModelError(f"{model.key} is labelled {model.label} without saying for which application and conditions.")
    if model.label != "Experimental" and not (model.evidence.strip() and model.evidence_ref.strip()):
        raise ModelError(f"{model.key} is labelled {model.label} without naming its evidence and where it can be read.")
    if model.family not in FAMILIES:
        raise ModelError(f"Unknown model family {model.family!r} for {model.key}.")
    key = (model.family, model.key)
    if model.default and any(m.default for k, m in _REGISTRY.items() if k[0] == model.family and k != key):
        raise ModelError(f"The family {model.family} has its default already: a model that is added never replaces it.")
    _REGISTRY[key] = model
    return model


def _own() -> None:
    """Bring in the program's own modules that register models (cheap: they import their heavy packages only when run)."""
    from .flow import fields  # noqa: F401, PLC0415
    from .energy import wakes  # noqa: F401, PLC0415
    for name in ("flow.windninja", "energy.floris_engine", "energy.foxes_engine", "environment.noise", "environment.noise_bands", "environment.flicker",
                 "longterm", "resource", "correction", "ai.diagnostics", "preview", "turbines.density", "turbines.suitability", "civil.models",
                 "electrical.models", "economics.models", "sensors", "sensor_uncertainty", "profiles", "optimise"):
        try:
            __import__(f"{__package__}.{name}")
        except ImportError:
            pass


def _load() -> None:
    _own()
    added()


# ---------- the door ----------

FOLDER = Path(__file__).with_name("more_models")          # one file here is one model more
OUTSIDE = "BOHEMIAN_WIND_MODELS"                          # folders of the user's own, for a model that is being tried
DOORS = {"flow": (), "wake": ("energy.wakes",), "longterm": ("longterm.mcp",), "noise": ("environment.noise_bands",), "ai": ("longterm.mcp", "gaps")}       # whose take_in(model) puts it to use
TOLD = ("name", "method", "inputs", "assumptions", "computing", "licence", "source")
FILE_MARK = "file "                                       # in the version of a model that was added: which state of its file it was
_ADDED: dict = {}                                         # {file: [its models]}
_REFUSED: dict = {}                                       # {file: why it could not be taken in}
_AT: list = []                                            # the file that is being read
_LOOKED: list = ["", -1e9, []]                            # the folders named then, when they were looked through, and what lay in them
LOOK_AGAIN_S = 2.0                                        # they are asked about many times over while one screen is made
_MARKS: dict = {}                                         # {(family, key): the mark of the file it came with, as that file was when it was read}


def add(model: Model) -> Model:
    """A model through the door. It is Experimental, never a default, and never takes the place of another: a label is raised by a decision on
    its evidence, and a default by a decision on the program."""
    where = f"the {model.family} model {model.key!r}"
    if model.family not in DOORS:
        raise ModelError(f"No model of the family {model.family!r} can be added. The families with a door are: {', '.join(DOORS)}.")
    if not re.fullmatch(r"[a-z][a-z0-9_]{2,40}", str(model.key)):
        raise ModelError(f"{model.key!r} is no key for a model: small letters, digits and _, three signs or more.")
    empty = [k for k in TOLD if not str(getattr(model, k) or "").strip()]
    if empty:
        raise ModelError(f"For {where} nothing is said about: {', '.join(empty)}. Nobody could judge its results without that.")
    if not callable(model.adapter):
        raise ModelError(f"For {where} there is no adapter: the function that does the work.")
    if model.label != "Experimental":
        raise ModelError(f"{where[0].upper() + where[1:]} calls itself {model.label}. A model comes in as Experimental, and its label is raised by a decision on its evidence.")
    if model.default:
        raise ModelError(f"{where[0].upper() + where[1:]} calls itself the default. A model that is added never takes the place of one.")
    if (model.family, model.key) in _REGISTRY:
        raise ModelError(f"There is {'an' if model.family == 'ai' else 'a'} {model.family} model {model.key!r} already. A model that is added never takes the place of another: give it a key of its own.")
    model.bundled = bool(_AT) and Path(_AT[-1]).parent == FOLDER
    model.file = Path(_AT[-1]).name if _AT else "a program of your own"
    model.adapter = _in_words(model, model.adapter)
    mark, own = hashlib.sha256(Path(_AT[-1]).read_bytes()).hexdigest()[:10] if _AT else "none", model.version
    model.version = lambda: f"{own() if own else ''} ({FILE_MARK}{mark})".strip()       # which state of the file made a result can be told ever after
    for name in DOORS[model.family]:
        importlib.import_module(f"{__package__}.{name}").take_in(model)
    _REGISTRY[(model.family, model.key)] = model
    _MARKS[(model.family, model.key)] = mark
    _ADDED.setdefault(_AT[-1] if _AT else f"{model.family}:{model.key}", []).append(model)
    return model


def _in_words(model: Model, work: Callable) -> Callable:
    """The adapter of an added model: what goes wrong inside it is said in a sentence that names it, and not as a line of its code."""
    def run(*a, **k):
        try:
            said = work(*a, **k)
            return _in_words(model, said) if callable(said) else said        # what it learned is asked later, and can fail then
        except Exception as e:
            if type(e).__module__.startswith("bohemian_wind."):              # a stop, or a refusal in the program's own words
                raise
            here, why = model.available() if model.available else (True, "")
            if not here:
                raise ModelError(f"{model.name} cannot run here: {why}.") from e
            raise ModelError(f"{model.name} could not work this out ({type(e).__name__}: {e}).") from e
    return run


def checked(model: Model, values, shape: tuple, what: str, low: float | None = None, high=None):
    """What an added model gave, as numbers in a table of this shape; else a sentence that says what is wrong with it. A figure that cannot be
    is stopped here, before anything is worked out from it. high: one limit, or a table of them."""
    import numpy as np  # noqa: PLC0415
    try:
        v = np.asarray(values, dtype=float)
    except (TypeError, ValueError):
        raise ModelError(f"{model.name} gave no numbers for {what}.") from None
    if v.shape != tuple(shape):
        raise ModelError(f"{model.name} gave a table of {' x '.join(map(str, v.shape)) or 'one value'} for {what}, and {' x '.join(map(str, shape))} were asked for.")
    if not np.isfinite(v).all():
        raise ModelError(f"{model.name} left {int((~np.isfinite(v)).sum()):,} of {v.size:,} values empty for {what}.")
    if (low is not None and (v < low).any()) or (high is not None and (v > high).any()):
        raise ModelError(f"{model.name} gave values for {what} that cannot be: from {v.min():.4g} to {v.max():.4g}.")
    return v


def _files() -> list:
    """The files in the program's own folder and in those that the user names, in the order of their names."""
    named, now = os.environ.get(OUTSIDE) or "", time.monotonic()
    if named != _LOOKED[0] or now - _LOOKED[1] > LOOK_AGAIN_S:
        folders = [FOLDER, *(Path(x.strip()).expanduser() for x in named.split(os.pathsep) if x.strip())]
        _LOOKED[:] = [named, now, [f for d in folders if d.is_dir() for f in sorted(d.glob("*.py")) if not f.name.startswith("_")]]
    return _LOOKED[2]


def added(*families: str) -> list:
    """The models that came through the door, of these families or of all. A file that cannot be taken in stops nothing: refused() says why."""
    for f in _files():
        name = str(f)
        if name in _ADDED or name in _REFUSED or name in _AT:
            continue
        _own()                                             # first the program's own: none of their keys can be taken
        _AT.append(name)
        try:
            spec = importlib.util.spec_from_file_location(f"bohemian_wind_model_{f.stem}", f)
            module = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = module
            spec.loader.exec_module(module)
            if name not in _ADDED:
                raise ModelError("it adds no model: it has to end with add(Model(...))")
        except Exception as e:  # noqa: BLE001  (somebody else's file: whatever goes wrong in it is said, and the program runs without it)
            _REFUSED[name] = f"{type(e).__name__}: {e}" if not isinstance(e, ModelError) else str(e)
        finally:
            _AT.pop()
    return [m for ms in _ADDED.values() for m in ms if not families or m.family in families]


def refused() -> list:
    """[{"file", "why"}]: the files in the folders of the door that could not be taken in."""
    added()
    return [{"file": Path(f).name, "why": why} for f, why in _REFUSED.items()]


def called(family: str, key: str, names: dict | None = None) -> str:
    """The name of a model in a text or a list: from the names given, else from the catalogue, else its key."""
    if key in (names or {}):
        return names[key]
    try:
        return get(family, key).name
    except ModelError:
        return str(key)


def mark_of(family: str, key: str) -> str:
    """The mark of the file that a model was added with, "" for one of the program's own: a setting that names an added model stands for what
    its file holds, so that a result made with another state of it is known to be out of date."""
    added(family)
    return _MARKS.get((family, str(key)), "")


def changed(used: dict) -> list:
    """Why a result made with these models ({"family:key": version}) can no longer be taken as today's: a model that was added has another file
    now, or is not here. The program's own models are left to methods.py, which knows what each change did."""
    out = []
    for name, was in (used or {}).items():
        if FILE_MARK not in str(was):
            continue
        family, _, key = str(name).partition(":")
        try:
            m = get(family, key)
        except ModelError:
            out.append(f"It was made with a model that was added to the program and is not here now ({name}).")
            continue
        if m.version() != was:
            out.append(f"The file of the model {m.name} has changed since.")
    return out


def untested(model: Model) -> str:
    """What a result says beside itself when a model that was added made it."""
    return (f"{model.name} is listed as Experimental: it runs and its inputs are documented, but its results have not been compared with published cases in this program. "
            "Set it beside another method.")


def words(*families: str) -> dict:
    """{key: name} of the models that came through the door: what a list to choose from has more than the program's own."""
    return {m.key: m.name for m in added(*families)}


def get(family: str, key: str) -> Model:
    _load()
    try:
        return _REGISTRY[(family, key)]
    except KeyError:
        raise ModelError(f"Unknown {family} model {key!r}. Choose one of: {', '.join(keys(family))}.") from None


def keys(family: str) -> list:
    _load()
    return [k for f, k in _REGISTRY if f == family]


def default(family: str) -> str:
    _load()
    return next(k for (f, k), m in _REGISTRY.items() if f == family and m.default)


def catalogue(family: str | None = None) -> list:
    _load()
    order = list(FAMILIES)
    rows = [m.describe() for (f, _), m in _REGISTRY.items() if family in (None, f)]
    return sorted(rows, key=lambda r: (order.index(r["family"]), not r["default"], r["name"].lower()))


def versions(only=None) -> dict:
    """Versions of the available models, for the record kept with a result: of all of them, or of those named ("family:key") and no other,
    for to describe a model can mean to look for its program."""
    _load()
    rows = [m.describe() for (f, k), m in _REGISTRY.items() if only is None or f"{f}:{k}" in only]
    return {f"{r['family']}:{r['key']}": r["version"] for r in rows if r["available"] and r["version"]}


def text(rows: list | None = None) -> str:
    rows = catalogue() if rows is None else rows
    out, fam, wide = [], None, max([14, *(len(r["key"]) for r in rows)])
    for r in rows:
        if r["family"] != fam:
            fam = r["family"]
            out.append(f"\n{r['family_name']}")
        mark = " (default)" if r["default"] else f" (added with {r['file']})" if r.get("file") else ""
        state = "" if r["available"] else f"  [not available: {r['not_available_because']}]"
        out.append(f"  {r['key']:<{wide}} {r['name']}{mark}\n{'':{wide + 3}}{r['label']}{' (for: ' + r['conditions'] + ')' if r.get('conditions') else ''}; {r['licence']}"
                   + (f"; version {r['version']}" if r["version"] else "") + state)
    return "\n".join(out).lstrip("\n")


def main(argv=None) -> int:
    import argparse  # noqa: PLC0415
    import json  # noqa: PLC0415
    ap = argparse.ArgumentParser(prog="bohemian-wind models", description="The models the program can run, with licence, "
                                 "version and how far each has been tested.")
    ap.add_argument("family", nargs="?", choices=list(FAMILIES), help="one family only")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    rows = catalogue(a.family)
    print(json.dumps(rows, indent=1) if a.json else text(rows))
    for x in refused():
        print(f"\n{x['file']} could not be taken in: {x['why']}", file=sys.stderr if a.json else sys.stdout)
    return 0
