"""What a layout search needs from a project, and the full calculation of any set of positions.

The wind, the turbine, the air, the losses and the wake model are those of the project's completed layout run, read the same
way, so that the energy given here for today's positions is the energy the run itself gave (a test holds this).

[COMPLIANCE] Developer-prepared screening estimates for comparing layouts; not for financing decisions.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field

import numpy as np

from .. import climate as _climate
from ..energy import assess, budget, cost, placement, record, wakes
from ..energy.turbine import air_density, generic_model
from . import OptimiseError, fast


@dataclass
class Site:
    grid: object
    ratio: np.ndarray                    # [sector, row, col]: wind ratio to the mast at hub height
    centres: np.ndarray
    f: np.ndarray
    A: np.ndarray
    k: np.ndarray
    turbine: object
    rho: float
    ti: float
    wake: str
    other: float                         # what is left after every loss but the wakes, as a factor
    mask: np.ndarray                     # buildable cells of the last layout run
    cross_d: float = 3.0
    along_d: float = 7.0
    link_m: float | None = 2500.0
    today: list = field(default_factory=list)       # the completed layout's positions: {"id", "x", "y", "lat", "lon", "p50_mwh"}
    costs: cost.Costs | None = None
    homes: list = field(default_factory=list)
    noise: dict = field(default_factory=dict)       # sound power, limit, terrain corrections, as the project has them
    flicker: dict = field(default_factory=dict)
    ground: object = None                           # the wider terrain grid, for noise at homes beyond the wind map

    def __post_init__(self):
        self.wt = generic_model(self.turbine, self.rho, self.ti)
        self.theta = _climate.energy_direction(self.centres, self.f, self.A, self.k)
        self.dens = assess.density_factor(self.grid.elev, float(self.grid.sample(0.0, 0.0)))
        self.rated_mw = self.turbine.rated_kw / 1000.0
        self._tables = None
        self._routers = {}

    def ratios(self, x, y) -> np.ndarray:
        """[point, sector]: wind ratio with the density in it, read between the cells (on a cell centre: the cell's own)."""
        return np.stack([self.grid.sample(x, y, r) for r in self.ratio], axis=1) * np.asarray(self.grid.sample(x, y, self.dens))[:, None]

    def points(self, x, y) -> fast.Points:
        if self._tables is None:
            t = fast.wake_table(self.wake, self.turbine, round(self.rho, 4), round(self.ti, 4))
            self._tables = t, fast.energy_table(self.wt, self.f, self.A, self.k, t.shape_ws, t.shape)
        return fast.Points(x, y, self.ratios(np.asarray(x, dtype=float), np.asarray(y, dtype=float)), self._tables[1])

    def farm(self, points: fast.Points) -> fast.FastFarm:
        self.points(points.x[:1], points.y[:1])
        return fast.FastFarm(points, self._tables[0], self.centres)

    def full(self, x, y) -> dict:
        """The program's own calculation: MWh a year before wakes, after wakes and after every loss, for each turbine."""
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        if not len(x):
            z = np.zeros(0)
            return {"gross": z, "wake": z, "net": z, "gross_gwh": 0.0, "wake_loss_pct": 0.0, "net_gwh": 0.0}
        s = wakes.site_for(self.ratios(x, y), self.centres, self.f, self.A, self.k, self.ti)
        gross, net = wakes.simulate(s, self.wt, x, y, self.wake)
        return {"gross": gross, "wake": net, "net": net * self.other, "gross_gwh": float(gross.sum() / 1000.0),
                "wake_loss_pct": float(100.0 * (1.0 - net.sum() / gross.sum())), "net_gwh": float(net.sum() * self.other / 1000.0)}

    def router(self, closed=None, max_slope_pct: float = 20.0):
        """Ways over the ground (toolbox.infrastructure): steep ground costs more, ground over the limit and the closed cells none."""
        from ..toolbox.infrastructure import Router  # noqa: PLC0415
        key = (max_slope_pct, None if closed is None else closed.tobytes())
        if key not in self._routers:
            if len(self._routers) > 8:
                self._routers.clear()
            self._routers[key] = Router(self.grid, max_slope_pct, closed)
        return self._routers[key]

    def ways(self, x, y, closed=None, max_slope_pct: float = 20.0) -> dict:
        """Road and cable that link the turbines (and the connection point of the costs, when there is one): the tree of least
        effort over the ground, and the straight tree beside it."""
        from ..toolbox.infrastructure import tree_over  # noqa: PLC0415
        root = self.costs.connection_xy if self.costs else None
        pts = ([tuple(root)] if root is not None else []) + list(zip(np.asarray(x, dtype=float).tolist(), np.asarray(y, dtype=float).tolist()))
        straight = cost.tree_length(x, y, root)
        if len(pts) < 2:
            return {"routed_m": 0.0, "straight_m": straight, "blocked": 0, "lines": []}
        r = self.router(closed, max_slope_pct)
        effort = np.array([e[[r.node(*q) // r.shape[1] for q in pts], [r.node(*q) % r.shape[1] for q in pts]] for e in (r.effort_from(p) for p in pts)])
        total, blocked, lines = 0.0, 0, []
        for i, j in tree_over(effort):
            length, path = r.path(pts[i], pts[j])
            d = float(np.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]))
            if length is None:
                blocked, length, path = blocked + 1, d, [pts[i], pts[j]]
            total += max(length, d)
            lines.append(path)
        return {"routed_m": total, "straight_m": straight, "blocked": blocked, "lines": lines}


def from_project(project) -> Site:
    """The site of a project whose Layout and energy has run and is up to date."""
    lay = project.result("layout")
    if not lay or not lay.get("positions"):
        raise OptimiseError("This project has no completed layout yet: run Layout and energy first. It also works out the buildable area.")
    why = project.stale_reason("layout")
    if why:
        raise OptimiseError(f"The layout is out of date. {why} Run Layout and energy again first.")
    try:
        mask = np.load(project.folder / "layout" / "buildable.npz")["mask"].astype(bool)
    except (OSError, KeyError, ValueError):
        raise OptimiseError("The buildable area of the last layout run is missing: run Layout and energy again.") from None
    L, E = project.s["layout"], project.s["environment"]
    turbine, clim = project.turbine(), project.climate()
    wf = project.wind_field(turbine.hub_m)
    grid, place = wf.grid, project.site()
    if mask.shape != grid.shape:
        raise OptimiseError("The buildable area and the wind map do not belong together: run Layout and energy again.")
    alpha, _ = project.alpha(clim)
    _, f, A, k = _climate.at_height(clim, turbine.hub_m, alpha=alpha, factor=project.speed_scale(clim)["scale"])
    elev = place.get("elevation_m") if place.get("elevation_m") is not None else float(grid.sample(0.0, 0.0))
    d = clim.get("density") or {}
    rho, _ = air_density(elev, turbine.hub_m, d.get("mean"), d.get("sensor_height_m"), reference=(project.result("longterm") or {}).get("reference_air"))
    costs = project._costs(grid)      # noqa: SLF001
    ground = project.grid()
    homes, _ = project.receptors(ground, None, lay["positions"])
    x, y = grid.to_xy(np.array([q["lat"] for q in lay["positions"]]), np.array([q["lon"] for q in lay["positions"]]))
    today = [{"id": q["id"], "x": float(a), "y": float(b), "lat": q["lat"], "lon": q["lon"], "p50_mwh": q["p50_mwh"]} for q, a, b in zip(lay["positions"], x, y)]
    return Site(grid, np.asarray(wf.ratio, dtype=float), np.asarray(wf.centres, dtype=float), np.asarray(f, dtype=float), np.asarray(A, dtype=float),
                np.asarray(k, dtype=float), turbine, float(rho), float((clim.get("ti") or {}).get("mean_above_3") or 0.12), L.get("wake") or "niayifar",
                budget.loss_factor(record.losses_of(project)), mask, float(L.get("cross_d") or 3.0), float(L.get("along_d") or 7.0), float(L.get("link_m") or 0.0) or None,
                today, costs, homes, {"lw": float(E["sound_power_dba"]), "limit": float(E["noise_limit_dba"]), "terrain": bool(E.get("terrain_corrections"))},
                {"hours": float(E["flicker_hours_limit"]), "minutes": float(E["flicker_minutes_limit"]), "year": int(E["year"]), "terrain": bool(E.get("terrain_flicker"))}, ground)


def with_costs(site: Site, capex_per_mw=None, opex_per_mw_year=None, link_per_m=None, years=None, discount_pct=None, currency=None, project=None) -> Site:
    """The same site with the costs typed in the tool in place of the project's, where any was. project: its other terms count as well."""
    from ..economics import terms  # noqa: PLC0415
    c = copy.copy(site.costs)
    given = {"capex_per_mw": capex_per_mw, "opex_per_mw_year": opex_per_mw_year, "link_per_m": link_per_m, "years": years, "discount_pct": discount_pct, "currency": currency}
    given = {k: v for k, v in given.items() if v not in (None, "")}
    if c is None:
        of = {k: v for k, v in terms.of(project).items() if k in ("ageing_pct", "build_pct")} if project is not None else {}
        c = cost.read({**of, **given}) if given.get("capex_per_mw") else None
    else:
        for k, v in given.items():
            setattr(c, k, v if k == "currency" else float(v))
    out = copy.copy(site)
    out.costs = c
    return out


def money(costs: cost.Costs | None, mw: float, net_mwh: float, length_m: float, rent: float = 0.0, other_capex: float = 0.0, tariff: float | None = None) -> dict:
    """Cost of energy and, with a tariff, the net present value, on the user's own costs. As energy.cost.of_layout, with the
    rent among the yearly costs and any capital cost that does not depend on the turbines (the grid line) beside the rest.

        cost of energy = (capital x recovery factor + running cost + rent) / energy
        value          = (tariff x energy - running cost - rent) / recovery factor - capital

    with the ageing and the years of construction of the project counted as there."""
    if costs is None or net_mwh <= 0:
        return {"cost_per_mwh": None, "value": None}
    capital = costs.capex_per_mw * mw + costs.link_per_m * length_m + other_capex
    running = costs.opex_per_mw_year * mw + rent
    return {"cost_per_mwh": costs.per_mwh(capital, running, net_mwh), "capital": capital, "running": running,
            "value": None if tariff is None else costs.worth(float(tariff), capital, running, net_mwh)}


def spacing_free(xs, ys, x0, y0, site: Site) -> np.ndarray:
    return placement.spacing_ok(xs, ys, x0, y0, site.turbine.rotor_m, site.cross_d, site.along_d, site.theta)
