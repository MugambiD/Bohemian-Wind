"""The sizes that Layout and energy offers, as turbines that the turbine tools can take.

They are ratings and rotors and nobody's product. Their curve is the one a layout uses for them (energy/turbine.py), worked out for the
air and the turbulence asked for, so nothing has to be corrected afterwards.
"""
from __future__ import annotations

import numpy as np

from .definition import Mode, Provenance, Table, Turbine

NOTE = "the program's own curve for a turbine of this size, as a layout uses it. It is no maker's figure"


def named(text: str):
    """The size with this name, as the layout calls it ("4.5 MW, 163 m rotor") or as its reports do ("Generic 4.5 MW / 163 m"); else None."""
    from ..energy.turbine import PRESETS  # noqa: PLC0415
    low = " ".join(str(text or "").lower().split())
    return next((t for k, t in PRESETS.items() if low in (k.lower(), t.name.lower())), None)


def names() -> list:
    from ..energy.turbine import PRESETS  # noqa: PLC0415
    return list(PRESETS)


def turbine(size, hub_m: float, rho: float, ti: float) -> Turbine:
    """That size with its curve at one hub height, one air density and one turbulence intensity."""
    from ..energy.turbine import Turbine as LayoutTurbine  # noqa: PLC0415
    from ..energy.turbine import generic_model  # noqa: PLC0415
    wt = generic_model(LayoutTurbine(size.name, size.rated_kw, size.rotor_m, float(hub_m), size.cut_in, size.cut_out), float(rho), float(ti))
    v = np.round(np.arange(size.cut_in, size.cut_out + 1e-9, 0.25), 3)
    p, ct = np.maximum(np.asarray(wt.power(v), dtype=float), 0.0) / 1000.0, np.clip(np.asarray(wt.ct(v), dtype=float), 0.0, None)
    table = Table(float(rho), [float(x) for x in v], [float(x) for x in p], [float(x) for x in ct])
    return Turbine(size.name, float(size.rated_kw), float(size.rotor_m), [float(size.hub_m)], "nobody: a size, not a product", "pitch", modes=[Mode("Normal", "normal", [table], size.cut_in, None, size.cut_out)],
                   provenance=Provenance("generic", "The program's generic turbine", may_share=True))
