"""PyWake site and wake simulation for a layout whose turbines each see their own wind (the mast's sector
climate times a ratio per turbine and sector)."""
from __future__ import annotations

import warnings
from dataclasses import dataclass
from typing import Callable

import numpy as np

from .. import climate as _climate
from .. import models as _models
from . import EnergyError

HOURS = 8766.0
WAKE_MODELS = {"niayifar": "Niayifar and Porte-Agel (2016), Gaussian wake with turbulence-dependent growth",
               "jensen075": "Jensen (1983) top-hat wake, k = 0.075",
               "turbopark": "Nygaard et al. (2022) TurbOPark"}
WS_BINS = np.arange(3.0, 25.01, 0.5)
WD_BINS = np.arange(0.0, 360.0, 2.0)


def site_for(ratio: np.ndarray, centres, f, A, k, ti: float):
    """ratio[turbine, sector]. Sectors are kept whole: each degree carries its own sector's Weibull, frequency and
    ratio. Blending neighbouring sectors smears a peaked wind rose and loses energy."""
    try:
        import xarray as xr  # noqa: PLC0415
        from py_wake.site import XRSite  # noqa: PLC0415
    except ImportError as e:  # pragma: no cover
        raise EnergyError("The energy step needs the PyWake package (pip install py_wake h5py).") from e
    deg, fd, Ad, kd = _climate.expand_degrees(np.asarray(centres, dtype=float), np.asarray(f, dtype=float),
                                              np.asarray(A, dtype=float), np.asarray(k, dtype=float))
    n_sec = len(centres)
    width = 360.0 / n_sec
    sec = (np.floor(((deg - centres[0] + width / 2) % 360) / width)).astype(int)
    ratio = np.atleast_2d(ratio)
    ds = xr.Dataset(
        data_vars={"Sector_frequency": ("wd", fd), "Weibull_A": ("wd", Ad), "Weibull_k": ("wd", kd),
                   "Speedup": (("i", "wd"), ratio[:, sec]), "TI": float(ti)},
        coords={"wd": deg, "i": np.arange(ratio.shape[0])})
    return XRSite(ds, interp_method="nearest")


def wake_model(name: str, site, wt):
    if name == "niayifar":
        from py_wake.literature.gaussian_models import Niayifar_PorteAgel_2016  # noqa: PLC0415
        return Niayifar_PorteAgel_2016(site, wt)
    if name == "jensen075":
        from py_wake.literature.noj import Jensen_1983  # noqa: PLC0415
        return Jensen_1983(site, wt, k=0.075)
    if name == "turbopark":
        from py_wake.literature.turbopark import Nygaard_2022  # noqa: PLC0415
        return Nygaard_2022(site, wt)
    if name in names():
        return _through_the_door(_models.get("wake", name), site, wt)
    raise EnergyError(f"Unknown wake model '{name}'. Choose one of: {', '.join(names())}.")


# ---------- a wake model that is added (models.py) ----------

@dataclass
class WakeCase:
    """What an added wake model is given. Arrays by turbine, wind direction and wind speed, in this order."""
    x: np.ndarray                 # [turbine] m, east
    y: np.ndarray                 # [turbine] m, north
    hub_m: np.ndarray             # [turbine]
    rotor_m: np.ndarray           # [turbine]
    wd: np.ndarray                # [direction] degrees from north, where the wind comes from
    free_ws: np.ndarray           # [turbine, direction, speed] m/s: the wind at each turbine if it stood alone, the terrain included
    ti: float                     # turbulence intensity of the free wind
    thrust: Callable              # thrust(ws) -> the thrust coefficient of each turbine at these speeds, a table with the turbines first


MOST_OF_FREE = 1.3                # a wake takes wind away; a little more than the free wind can stand beside other rotors, and no more than this


def names() -> dict:
    """{key: name} of every wake model a layout can be worked out with: the three that come with the program, and those that were added."""
    return {**WAKE_MODELS, **_models.words("wake")}


def take_in(model) -> None:
    """Nothing to prepare: a wake model is looked up where a layout is worked out."""


def _through_the_door(model, site, wt):
    """An added model in the shape of PyWake's own, so that every calculation that works with those works with it: the layout, the hourly table,
    the search and the comparisons. The model gives the wind that each turbine meets; power and energy come from the turbine's curve as for the others."""
    from py_wake.wind_farm_models.wind_farm_model import WindFarmModel  # noqa: PLC0415

    class Added(WindFarmModel):
        turbulenceModel = superpositionModel = None
        externalWindFarms: tuple = ()

        def calc_wt_interaction(self, x_ilk, y_ilk, h_ilk=None, type_i=0, wd=None, ws=None, time=False, **kw):
            if any(np.any(v) for k, v in kw.items() if k.startswith(("yaw", "tilt")) and v is not None):
                raise EnergyError(f"{model.name} knows no turbine that is turned out of the wind.")
            h, D = wt.get_defaults(len(x_ilk), type_i, h_ilk)
            wd, ws = site.get_defaults(wd, ws, time)
            x, y, h = (np.asarray(v, dtype=float).reshape(len(x_ilk), -1).mean(axis=1) for v in (x_ilk, y_ilk, h))
            lw = site.local_wind(x=x, y=y, h=h, wd=wd, ws=ws, time=time)
            kinds = np.zeros(len(x), int) + np.asarray(type_i, dtype=int)
            free = np.array(np.broadcast_to(lw.WS_ilk, (len(x), len(np.atleast_1d(wd)), 1 if time is not False else len(np.atleast_1d(ws)))), dtype=float)
            ti = np.broadcast_to(lw.TI_ilk if hasattr(lw, "TI_ilk") else 0.1, free.shape)
            of = self.get_wt_kwargs(ti, {"type_i": kinds})
            case = WakeCase(x, y, h, np.asarray(D, dtype=float), np.atleast_1d(np.asarray(wd, dtype=float)), free, float(ti.mean()), lambda v: np.asarray(wt.ct(np.asarray(v, dtype=float), **of), dtype=float))
            try:
                met = _models.checked(model, model.adapter(case), free.shape, "the wind at the turbines (turbine, direction, speed)", 0.0, MOST_OF_FREE * free + 0.01)
            except _models.ModelError as e:
                raise EnergyError(str(e)) from e
            n = (len(x), 1, 1)
            return (met, np.array(ti), np.asarray(wt.power(met, **of), dtype=float), np.asarray(wt.ct(met, **of), dtype=float), lw,
                    {"type_i": kinds, "x_ilk": x.reshape(n), "y_ilk": y.reshape(n), "h_ilk": h.reshape(n)})
    return Added(site, wt)


def _pywake_version() -> str:
    """As the installed package names it: loading PyWake takes seconds, and the list of models only says its version."""
    from importlib import metadata  # noqa: PLC0415
    try:
        return metadata.version("py_wake")
    except metadata.PackageNotFoundError:
        import py_wake  # noqa: PLC0415
        return str(py_wake.__version__)


def _pywake_state() -> tuple:
    import importlib.util  # noqa: PLC0415
    return (True, "") if importlib.util.find_spec("py_wake") else (False, "the PyWake package is not installed")


for _key, _name, _method, _lim in (
        ("niayifar", "Niayifar and Porte-Agel (2016) Gaussian wake", "Gaussian wake deficit whose growth follows the turbulence, "
         "which the wakes themselves add to.", "Flat-terrain wake physics laid over each turbine's own wind."),
        ("jensen075", "Jensen (1983) top-hat wake, k = 0.075", "Top-hat wake that widens linearly with distance.",
         "A fixed wake decay; the classic onshore value."),
        ("turbopark", "Nygaard et al. (2022) TurbOPark", "Gaussian wake with turbulence-driven expansion, made for large farms.",
         "Calibrated on offshore farms; onshore it tends to give the largest losses of the three.")):
    _models.register(_models.Model(
        _key, "wake", _name, _method, "Each turbine's sector Weibull wind, turbulence intensity, the generic turbine, the layout.",
        _lim, "Seconds for tens of turbines.", "PyWake: MIT (DTU Wind Energy)", "topfarm.pages.windenergy.dtu.dk/PyWake",
        label="Calculation-verified", evidence_ref="docs/validation.md", evidence="Single-wake and row cases with known answers, and the three models against each other "
        "(docs/validation.md). Three operating farms: the default passed its mark on gentle ground and missed it in hills; with the wind map its error behind another turbine in hills is 43 % smaller than alone "
        "(docs/validation/wakes-operating-farms.md).", default=_key == "niayifar", version=_pywake_version, available=_pywake_state))


def simulate(site, wt, x, y, model: str = "niayifar") -> tuple:
    """(gross, net after wakes): MWh a year per turbine."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sim = wake_model(model, site, wt)(np.asarray(x, dtype=float), np.asarray(y, dtype=float), wd=WD_BINS, ws=WS_BINS)
        gross = sim.aep(with_wake_loss=False).sum(["wd", "ws"]).values * 1000.0
        net = sim.aep().sum(["wd", "ws"]).values * 1000.0
    return np.asarray(gross, dtype=float), np.asarray(net, dtype=float)
