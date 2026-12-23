"""What the wakes of a layout rest on: neighbours, directions, turbulence, how wakes add up, and the push of the farm itself.

One figure for "the wake loss" hides choices. This module changes them one at a time on the same wind and layout:

neighbours      the loss with and without the turbines of other wind farms: what they take is the external wake loss
direction       the loss and the energy of every wind direction
turbulence      calm nights have little turbulence and long wakes, hot days much and short ones: the loss at a low and a
                high turbulence intensity stands for the two (a proxy for the stability of the air, not a model of it)
adding up       overlapping wakes added linearly, as squares, or by the deepest one only
blockage        the wind slows in front of a farm too. Two engineering models of the induction in front of rotors, solved
                with every turbine acting on every other. No agreement exists on its size; shown apart, never added in
turbulence at the turbine   the turbulence each turbine meets, the wakes' own included
stops           turbines stopped for given wind directions, and what that costs or saves

All of it runs on PyWake (DTU Wind Energy, MIT). Sources: Niayifar and Porte-Agel (2016); Troldborg and Meyer Forsting
(2017) and the 2020 revision of the self-similar induction; the hybrid induction of PyWake; Frandsen (2007) and Crespo and
Hernandez (1996) for added turbulence.

[COMPLIANCE] Developer screening estimates. The neighbours are what the user lists: a wind farm that is not in the file
is not in the result.
"""
from __future__ import annotations

import warnings

import numpy as np

from . import EnergyError
from .wakes import WD_BINS, WS_BINS

ADDING = {"as the model": None, "linear": "LinearSum", "squares": "SquaredSum", "deepest": "MaxSum"}
BLOCKAGE = {"self-similar induction": "SelfSimilarityDeficit2020", "hybrid induction": "HybridInduction"}


def _parts(name: str, adding: str | None = None) -> dict:
    """The pieces of one of the program's wake models, so that one of them can be changed."""
    from py_wake import superposition_models as sup  # noqa: PLC0415
    from py_wake.deficit_models.gaussian import NiayifarGaussianDeficit  # noqa: PLC0415
    from py_wake.deficit_models.noj import NOJDeficit  # noqa: PLC0415
    from py_wake.rotor_avg_models.area_overlap_model import AreaOverlapAvgModel  # noqa: PLC0415
    from py_wake.rotor_avg_models.gaussian_overlap_model import GaussianOverlapAvgModel  # noqa: PLC0415
    from py_wake.deficit_models.utils import ct2a_mom1d  # noqa: PLC0415
    from py_wake.turbulence_models.crespo import CrespoHernandez  # noqa: PLC0415
    added = CrespoHernandez(ct2a=ct2a_mom1d, c=[0.73, 0.8325, 0.0325, -0.32], addedTurbulenceSuperpositionModel=sup.SqrMaxSum())      # as in PyWake's own build of the 2016 model
    if name == "niayifar":
        out = {"wake_deficitModel": NiayifarGaussianDeficit(a=[0.3837, 0.003678], ceps=0.2, ct2a=ct2a_mom1d, rotorAvgModel=GaussianOverlapAvgModel(), use_effective_ws=True, use_effective_ti=True),
               "superpositionModel": sup.LinearSum(), "turbulenceModel": added}
    elif name == "jensen075":
        out = {"wake_deficitModel": NOJDeficit(k=0.075, rotorAvgModel=AreaOverlapAvgModel()), "superpositionModel": sup.SquaredSum(), "turbulenceModel": added}
    else:
        raise EnergyError("The parts of this wake model cannot be changed one by one: choose Niayifar and Porte-Agel, or Jensen.")
    if adding and ADDING[adding]:
        out["superpositionModel"] = getattr(sup, ADDING[adding])()
    return out


def farm_model(name: str, site, wt, adding: str | None = None, blockage: str | None = None):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        from py_wake.wind_farm_models import All2AllIterative, PropagateDownwind  # noqa: PLC0415
        parts = _parts(name, adding)
        if blockage:
            from py_wake import deficit_models as dm  # noqa: PLC0415
            from py_wake.superposition_models import LinearSum  # noqa: PLC0415
            # the induction is added up by itself: it can speed the wind up beside a rotor, and squares lose the sign
            return All2AllIterative(site, wt, blockage_deficitModel=getattr(dm, BLOCKAGE[blockage])(superpositionModel=LinearSum()), **parts)
        return PropagateDownwind(site, wt, **parts)


def run(model, x, y, kinds, own: int, wd=WD_BINS, ws=WS_BINS) -> dict:
    """The first `own` turbines are the project's. MWh a year: gross, net, and both by direction."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        sim = model(np.asarray(x, float), np.asarray(y, float), type=np.asarray(kinds, int), wd=np.asarray(wd, float), ws=ws)
        g, n = sim.aep(with_wake_loss=False).transpose("wt", "wd", "ws").values * 1000.0, sim.aep().transpose("wt", "wd", "ws").values * 1000.0
        ti = sim.TI_eff.broadcast_like(sim.WS_eff).transpose("wt", "wd", "ws").values if "TI_eff" in sim else None
        p = sim.P.broadcast_like(sim.WS_eff).transpose("wt", "wd", "ws").values if "P" in sim else None
    g, n = g[:own], n[:own]
    return {"gross": g.sum((1, 2)), "net": n.sum((1, 2)), "gross_wd": g.sum((0, 2)), "net_wd": n.sum((0, 2)), "gross_wt_wd": g.sum(2), "net_wt_wd": n.sum(2), "ti": None if ti is None else ti[:own], "p": None if p is None else p[:own], "wd": np.asarray(wd, float)}


def loss_pct(r: dict) -> float:
    return float(100.0 * (1.0 - r["net"].sum() / r["gross"].sum()))


def by_sector(r: dict, width: float = 30.0) -> list:
    """[{centre, energy share, loss}] of the project's turbines, sectors centred on north."""
    k = np.floor(((r["wd"] + width / 2) % 360.0) / width).astype(int)
    n = int(round(360.0 / width))
    g, e = np.bincount(k, weights=r["gross_wd"], minlength=n), np.bincount(k, weights=r["net_wd"], minlength=n)
    return [{"direction": i * width, "energy_share_pct": float(100.0 * g[i] / g.sum()), "loss_pct": float(100.0 * (1.0 - e[i] / g[i])) if g[i] > 0 else 0.0} for i in range(n)]


def turbulence_at(r: dict, at_ws: float = 15.0) -> np.ndarray:
    """Mean over the directions (weighted by how often they blow) of the turbulence each turbine meets, wakes included,
    at one free wind speed."""
    j = int(np.argmin(np.abs(WS_BINS - at_ws)))
    w = r["p"].sum(2)
    return (r["ti"][:, :, j] * w).sum(1) / w.sum(1)


def in_range(wd, start: float, end: float) -> np.ndarray:
    """Directions from start round to end, clockwise."""
    a = np.asarray(wd, float) % 360.0
    s, e = float(start) % 360.0, float(end) % 360.0
    return (a >= s) & (a <= e) if s <= e else (a >= s) | (a <= e)


def with_stops(build, x, y, kinds, own: int, stops: list) -> dict:
    """The net energy when turbines stand still for some wind directions. stops: [(index, start, end)] of the
    project's turbines. A turbine that stands still makes no wake. build() gives the farm model."""
    x, y, kinds = np.asarray(x, float), np.asarray(y, float), np.asarray(kinds, int)
    still = np.zeros((own, WD_BINS.size), bool)
    for i, a, b in stops:
        still[i] |= in_range(WD_BINS, a, b)
    net, base = np.zeros(own), run(build(), x, y, kinds, own)
    sets = {}
    for d in range(WD_BINS.size):
        sets.setdefault(tuple(np.flatnonzero(still[:, d])), []).append(d)
    for off, ds in sets.items():
        if not off:
            net += base["net_wt_wd"][:, ds].sum(1)
            continue
        on = np.array([i for i in range(x.size) if i not in off])
        mine = [i for i in on if i < own]
        r = run(build(), x[on], y[on], kinds[on], len(mine))                # every direction, so that the bins keep their width
        net[mine] += r["net_wt_wd"][:, ds].sum(1)
    return {"net": net, "base": base, "hours_share": float(still.any(0).mean())}
