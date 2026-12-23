"""The energy of a library turbine on a wind climate, and the turbine as PyWake takes it.

The year's energy is the sum over the sectors and over narrow wind speed bins of the time spent in each bin (from the
Weibull distribution, exactly) times the power at the bin's middle.

[COMPLIANCE] Gross energy of one turbine standing alone: no wakes, no losses, no uncertainty. Not a yield figure.
"""
from __future__ import annotations

import numpy as np

from . import TurbineError
from .definition import Turbine
from .density import Curve, at_density

HOURS = 8766.0
STEP = 0.02                   # m/s
CT_WAKE = 0.999               # wake models take a higher thrust coefficient as this


def gross_mwh(curve: Curve, f, A, k, hours: float = HOURS) -> float:
    """MWh a year of one turbine. f, A, k: one value, or one for each sector (f adds up to 1)."""
    f, A, k = (np.atleast_1d(np.asarray(x, float)) for x in (f, A, k))
    edges = np.unique(np.r_[np.arange(curve.cut_in, curve.cut_out, STEP), curve.cut_out])
    p = curve.power((edges[1:] + edges[:-1]) / 2.0)
    cdf = 1.0 - np.exp(-(edges[None, :] / A[:, None]) ** k[:, None])
    return float(hours * (f[:, None] * np.diff(cdf, axis=1) * p[None, :]).sum() / 1000.0)


def at_site(t: Turbine, curve: Curve, f, A, k) -> dict:
    """The figures set beside one another when turbines are compared."""
    mwh = gross_mwh(curve, f, A, k)
    return {"gross_mwh": mwh, "capacity_factor": mwh * 1000.0 / (t.rated_kw * HOURS), "full_load_hours": mwh * 1000.0 / t.rated_kw, "mwh_per_m2": mwh / t.area,
            "specific_power_w_m2": t.specific_power, "rated_ws": curve.rated_ws, "how": curve.how, "notes": list(curve.notes)}


def pywake_turbine(t: Turbine, hub_m: float, rho: float, mode: str = "", method: str = "iec"):
    """A PyWake wind turbine with this mode's curve in the site's air."""
    from py_wake.wind_turbines import WindTurbine  # noqa: PLC0415
    from py_wake.wind_turbines.power_ct_functions import PowerCtTabular  # noqa: PLC0415
    c = at_density(t, rho, mode, method)
    if c.ct is None:
        raise TurbineError(f"{t.name} has no thrust curve, and wakes cannot be worked out without one. Ask the maker for the thrust coefficients, or choose another turbine.")
    e = 1e-8
    ws = np.r_[0.0, c.cut_in - e, c.ws, c.cut_out + e, 100.0]
    p, ct = np.r_[0.0, 0.0, c.power_kw, 0.0, 0.0], np.r_[0.0, 0.0, np.clip(c.ct, 0.0, CT_WAKE), 0.0, 0.0]
    return WindTurbine(t.name, diameter=t.rotor_m, hub_height=float(hub_m), powerCtFunction=PowerCtTabular(ws, p, "kW", ct))
