"""The model catalogue: every calculation method the program can run, with what it needs, what it assumes, its
licence, its version and how far it has been tested.

A model plugs in through an adapter: a function that takes the shared inputs of its family and returns results in
common units. The families and their adapters:

flow     adapter(ctx) -> FlowResult      wind speed at every cell over the speed at the reference point, per sector
wake     adapter(inflow, turbine, x, y)  -> (gross, net) MWh a year per turbine
noise, flicker, longterm                 listed here; their adapters live with their steps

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

from dataclasses import asdict, dataclass, field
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
            "layout": "Turbine positions", "economics": "Project economics", "ai": "Learned adjustments (optional)", "preview": "Live preview while moving turbines (never a result)"}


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

    def describe(self) -> dict:
        d = {k: v for k, v in asdict(self).items() if k not in ("version", "available", "adapter")}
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


def _load() -> None:
    """Bring in the modules that register models (cheap: they import their heavy packages only when run)."""
    from .flow import fields  # noqa: F401, PLC0415
    from .energy import wakes  # noqa: F401, PLC0415
    for name in ("flow.windninja", "energy.floris_engine", "energy.foxes_engine", "environment.noise", "environment.noise_bands", "environment.flicker",
                 "longterm", "resource", "correction", "ai.diagnostics", "preview", "turbines.density", "turbines.suitability", "civil.models",
                 "electrical.models", "economics.models", "sensors", "sensor_uncertainty", "profiles", "optimise"):
        try:
            __import__(f"{__package__}.{name}")
        except ImportError:
            pass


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


def versions() -> dict:
    """Versions of every available model, for the record kept with a result."""
    return {f"{r['family']}:{r['key']}": r["version"] for r in catalogue() if r["available"] and r["version"]}


def text(rows: list | None = None) -> str:
    rows = catalogue() if rows is None else rows
    out, fam = [], None
    for r in rows:
        if r["family"] != fam:
            fam = r["family"]
            out.append(f"\n{r['family_name']}")
        mark = " (default)" if r["default"] else ""
        state = "" if r["available"] else f"  [not available: {r['not_available_because']}]"
        out.append(f"  {r['key']:<14} {r['name']}{mark}\n{'':17}{r['label']}{' (for: ' + r['conditions'] + ')' if r.get('conditions') else ''}; {r['licence']}"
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
    return 0
