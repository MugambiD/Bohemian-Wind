"""A second wake engine: FLORIS (NREL, BSD 3-Clause), beside PyWake.

It is an optional package (pip install floris) and is listed as Experimental: it never takes the place of the
default wake model. Its use here is a second opinion on the wake loss of a layout: both engines get the same
inflow (the reference point's sector wind at hub height at every turbine, no terrain speed-up), the same layout and
the same generic power and thrust curve, and the turbines are set side by side.
"""
from __future__ import annotations

import warnings

import numpy as np

from .. import climate as _climate
from .. import models as _models
from . import EnergyError

FLORIS_MODELS = {"floris_gauss": ("gauss", "FLORIS Gaussian wake (Bastankhah and Porte-Agel; Niayifar turbulence)"),
                 "floris_jensen": ("jensen", "FLORIS Jensen top-hat wake"),
                 "floris_turbopark": ("turbopark", "FLORIS TurbOPark"),
                 "floris_empgauss": ("empirical_gauss", "FLORIS empirical Gaussian wake")}
WS = np.arange(3.0, 25.01, 0.5)
WD = np.arange(0.0, 360.0, 3.0)
HOURS = 8766.0


def _state() -> tuple:
    import importlib.util  # noqa: PLC0415
    return (True, "") if importlib.util.find_spec("floris") else (False, "the FLORIS package is not installed (pip install floris)")


def _version() -> str:
    from importlib import metadata  # noqa: PLC0415  (loading FLORIS takes a second or more)
    return metadata.version("floris")


def curve(wt) -> dict:
    """The generic turbine's power (kW) and thrust coefficient by wind speed, as PyWake holds them: the same curve
    for both engines."""
    ws = np.arange(0.0, 30.01, 0.5)
    power = np.asarray(wt.power(ws), dtype=float) / 1000.0
    ct = np.clip(np.asarray(wt.ct(ws), dtype=float), 0.0, 0.999)
    return {"wind_speed": ws.tolist(), "power": power.tolist(), "thrust_coefficient": ct.tolist()}


def rose_table(centres, f, A, k) -> np.ndarray:
    """Frequency of every (direction, speed) bin from the sector Weibulls; sums to the share of time within WS."""
    deg, fd, Ad, kd = _climate.expand_degrees(np.asarray(centres, float), np.asarray(f, float), np.asarray(A, float), np.asarray(k, float))
    step = WD[1] - WD[0]
    out = np.zeros((len(WD), len(WS)))
    lo, hi = WS - 0.25, WS + 0.25
    for i, d in enumerate(WD):
        idx = (np.round(d + np.arange(-(step - 1) / 2, step / 2)).astype(int)) % 360
        for j in idx:
            cdf = lambda v: 1.0 - np.exp(-(np.maximum(v, 0.0) / Ad[j]) ** kd[j])  # noqa: E731
            out[i] += fd[j] * (cdf(hi) - cdf(lo))
    return out


def simulate(wt, hub_m: float, rotor_m: float, x, y, centres, f, A, k, ti: float, model: str = "floris_gauss") -> tuple:
    """(gross, net after wakes): MWh a year per turbine, with the reference point's wind at every turbine."""
    if model not in FLORIS_MODELS:
        raise EnergyError(f"Unknown FLORIS wake model '{model}'. Choose one of: {', '.join(FLORIS_MODELS)}.")
    try:
        from floris import FlorisModel, WindRose  # noqa: PLC0415
    except ImportError as e:
        raise EnergyError("This comparison needs the FLORIS package (pip install floris).") from e
    c = curve(wt)
    turbine = {"turbine_type": "generic", "hub_height": float(hub_m), "rotor_diameter": float(rotor_m), "TSR": 8.0,
               "operation_model": "simple",
               "power_thrust_table": {**c, "ref_air_density": 1.225, "ref_tilt": 0.0, "cosine_loss_exponent_yaw": 1.88,
                                      "cosine_loss_exponent_tilt": 1.88}}
    freq = rose_table(centres, f, A, k)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        import floris as _floris  # noqa: PLC0415
        import yaml  # noqa: PLC0415  (comes with FLORIS)
        from pathlib import Path  # noqa: PLC0415
        d = yaml.safe_load((Path(_floris.__file__).parent / "default_inputs.yaml").read_text(encoding="utf-8"))
        d["farm"]["turbine_type"] = [turbine]
        d["farm"].pop("turbine_library_path", None)
        d["farm"]["layout_x"], d["farm"]["layout_y"] = [float(v) for v in x], [float(v) for v in y]
        d["wake"]["model_strings"]["velocity_model"] = FLORIS_MODELS[model][0]
        if model == "floris_jensen":
            d["wake"]["wake_velocity_parameters"]["jensen"]["we"] = 0.075
            d["wake"]["model_strings"]["turbulence_model"] = "none"
            d["wake"]["model_strings"]["deflection_model"] = "none"
            d["wake"]["model_strings"]["combination_model"] = "sosfs"
        if model == "floris_turbopark":
            d["wake"]["model_strings"]["deflection_model"] = "none"
        if model == "floris_empgauss":
            d["wake"]["model_strings"]["turbulence_model"] = "wake_induced_mixing"
            d["wake"]["model_strings"]["deflection_model"] = "empirical_gauss"
            d["wake"]["wake_turbulence_parameters"].setdefault("wake_induced_mixing", {"atmospheric_ti_gain": 0.0})
        for k_ in ("enable_secondary_steering", "enable_yaw_added_recovery", "enable_transverse_velocities"):
            d["wake"][k_] = False                             # no turbine is yawed here
        d["flow_field"]["air_density"] = 1.225                # the curve is already at the site's air density
        d["flow_field"]["wind_shear"] = 0.0
        d["flow_field"]["wind_veer"] = 0.0
        fm = FlorisModel(d)
        rose = WindRose(wind_directions=WD, wind_speeds=WS, ti_table=float(ti), freq_table=freq / freq.sum())
        fm.set(wind_data=rose, reference_wind_height=float(hub_m))
        fm.run()
        net = np.asarray(fm.get_expected_turbine_powers(), dtype=float)
        fm.run_no_wake()
        gross = np.asarray(fm.get_expected_turbine_powers(), dtype=float)
    scale = float(freq.sum()) * HOURS / 1e6                     # W on average over the hours within the speed range -> MWh a year
    return gross * scale, net * scale


for _key, (_vel, _name) in FLORIS_MODELS.items():
    _models.register(_models.Model(
        _key, "wake", _name, f"FLORIS velocity model '{_vel}', run by NREL's FLORIS on the layout with one wind for the whole farm.",
        "The reference point's sector wind at hub height, turbulence intensity, the generic turbine's curve, the layout.",
        "The same wind at every turbine: terrain speed-ups are left out, so it is a second opinion on the wake loss, not a second "
        "energy estimate.", "Seconds for tens of turbines.", "FLORIS: BSD 3-Clause (NREL)", "github.com/NREL/floris",
        label="Experimental", evidence="Compared with PyWake on a row of turbines (same Jensen wake: the two agree closely).",
        bundled=False, version=_version, available=_state))
