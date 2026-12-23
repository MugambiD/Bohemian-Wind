"""Noise and shadow flicker at homes, quick enough to be asked for every move of a layout search.

  noise     what each place adds to the level at every home, by the program's own method (environment.noise.propagation, the
            terrain walked), kept the first time it is worked out; the turbines are then only added up. Homes more than FAR_M
            from a place get nothing from it: at that distance one turbine is far under any limit.
  flicker   the worst-case hours a year and minutes a day one turbine gives a home, by where the home stands from it, worked
            out once for the site's latitude on flat ground with the program's own method. The hours of several turbines are
            added. Careful (to stay within a limit): the largest value round the home and the minutes added too, so that the
            figure is not too small. Else (to compare two layouts): read between the cells, and the minutes near those of the
            worst turbine, since two turbines seldom shade a home on the same days (POWER). The final layout is worked out again
            in full, terrain included when the project asks for it.

What is over a limit already because of turbines that must stay does not stop the search: the number of homes over the limit
and the amount over it, added up, may not grow beyond that.

[COMPLIANCE] A screening for comparing layouts, not a permit study.
"""
from __future__ import annotations

import numpy as np

from ..environment import flicker, noise

FAR_M = 5000.0
STEP_MIN = 1
CELL_M = 80.0
POWER = 4.0                  # minutes a day of several turbines: (sum of m^4)^(1/4), a little over the largest of them


class Noise:
    def __init__(self, site, x, y, lw: float | None = None, limit: float | None = None):
        q = site.noise
        self.site, self.x, self.y = site, np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        self.lw, self.limit = float(q["lw"] if lw is None else lw), float(q["limit"] if limit is None else limit)
        hx, hy = np.array([h["x"] for h in site.homes], dtype=float), np.array([h["y"] for h in site.homes], dtype=float)
        near = np.zeros(len(hx), bool)
        reach = min(FAR_M, noise.reach_m(self.lw + (noise.CONCAVE_DB if q.get("terrain") else 0.0), self.limit, 60))
        if len(hx) and len(self.x):                           # homes no candidate can bring over the limit are left out
            from scipy.spatial import cKDTree  # noqa: PLC0415
            near = cKDTree(np.column_stack([self.x, self.y])).query(np.column_stack([hx, hy]))[0] <= reach
        self.homes = [h for h, k in zip(site.homes, near) if k]
        self.hx, self.hy = hx[near], hy[near]
        self._col = {}

    def col(self, i: int) -> np.ndarray:
        """[home]: sound energy the place i adds (10 to the power level / 10)."""
        c = self._col.get(i)
        if c is None:
            c = np.zeros(len(self.homes))
            k = np.flatnonzero(np.hypot(self.hx - self.x[i], self.hy - self.y[i]) <= FAR_M)
            if len(k):
                p = noise.propagation(self.site.ground, [{"x": self.x[i], "y": self.y[i]}], [self.homes[j] for j in k], self.site.turbine.hub_m,
                                      terrain_corrections_on=bool(self.site.noise.get("terrain")), rotor_m=self.site.turbine.rotor_m)[:, 0]
                c[k] = 10.0 ** ((self.lw + p) / 10.0)
            self._col[i] = c
        return c

    def excess(self, total: np.ndarray) -> float:
        """Decibels over the limit, added up over the homes."""
        return float(np.maximum(10.0 * np.log10(np.maximum(total, 1e-12)) - self.limit, 0.0).sum())

    def over(self, total: np.ndarray) -> int:
        return int((10.0 * np.log10(np.maximum(total, 1e-12)) > self.limit).sum())


class Flicker:
    _tables: dict = {}

    def __init__(self, site, x, y, hours: float | None = None, minutes: float | None = None, careful: bool = True):
        q, t = site.flicker, site.turbine
        self.careful, self.power = careful, 1.0 if careful else POWER
        self.x, self.y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        self.hours, self.minutes = float(q["hours"] if hours is None else hours), float(q["minutes"] if minutes is None else minutes)
        self.reach = flicker.MAX_DISTANCE_ROTORS * t.rotor_m
        hx, hy = np.array([h["x"] for h in site.homes], dtype=float), np.array([h["y"] for h in site.homes], dtype=float)
        near = np.zeros(len(hx), bool)
        if len(hx) and len(self.x):
            from scipy.spatial import cKDTree  # noqa: PLC0415
            near = cKDTree(np.column_stack([self.x, self.y])).query(np.column_stack([hx, hy]))[0] <= self.reach
        self.homes = [h for h, k in zip(site.homes, near) if k]
        self.hx, self.hy = hx[near], hy[near]
        key = (round(site.grid.lat0, 2), round(site.grid.lon0, 2), t.hub_m, t.rotor_m, int(q["year"]))
        if key not in self._tables:
            self._tables[key] = self._table(site, int(q["year"]))
        self.axis, self.h, self.m = self._tables[key]
        self._col = {}

    def _table(self, site, year: int) -> tuple:
        from .. import terrain  # noqa: PLC0415
        g = terrain.from_function(lambda a, b: np.zeros_like(a), site.grid.lat0, site.grid.lon0, half_km=self.reach / 1000.0 + 0.5, res=500.0)
        n = int(np.ceil(self.reach / CELL_M))
        ax = np.arange(-n, n + 1) * CELL_M
        X, Y = np.meshgrid(ax, ax)
        rows = flicker.at_receptors(g, [{"x": 0.0, "y": 0.0}], [{"name": str(i), "x": float(a), "y": float(b)} for i, (a, b) in enumerate(zip(X.ravel(), Y.ravel()))],
                                    site.turbine.hub_m, site.turbine.rotor_m, year, step_min=STEP_MIN)["receptors"]
        h, m = np.zeros(X.size), np.zeros(X.size)
        for r in rows:
            h[int(r["name"])], m[int(r["name"])] = r["hours_per_year"], r["max_minutes_per_day"]
        return ax, h.reshape(X.shape), m.reshape(X.shape)

    def col(self, i: int) -> np.ndarray:
        """[hours a year at every home, then minutes a day (to the power) at every home] from the place i."""
        c = self._col.get(i)
        if c is None:
            n = len(self.homes)
            c = np.zeros(2 * n)
            dx, dy = self.hx - self.x[i], self.hy - self.y[i]
            k = np.flatnonzero(np.hypot(dx, dy) <= self.reach)
            if len(k):
                fx, fy = (dx[k] - self.axis[0]) / CELL_M, (dy[k] - self.axis[0]) / CELL_M
                a, b = np.floor(fx).astype(int), np.floor(fy).astype(int)
                a1, b1 = np.minimum(a + 1, len(self.axis) - 1), np.minimum(b + 1, len(self.axis) - 1)
                u, v = fx - a, fy - b
                for col, tab in ((k, self.h), (k + n, self.m)):
                    near = [tab[b, a], tab[b, a1], tab[b1, a], tab[b1, a1]]
                    c[col] = np.maximum.reduce(near) if self.careful else near[0] * (1 - u) * (1 - v) + near[1] * u * (1 - v) + near[2] * (1 - u) * v + near[3] * u * v
                c[k + n] = c[k + n] ** self.power
            self._col[i] = c
        return c

    def _minutes(self, total: np.ndarray) -> np.ndarray:
        m = np.maximum(total[len(self.homes):], 0.0)
        return m if self.careful else m ** (1.0 / self.power)

    def excess(self, total: np.ndarray) -> float:
        n = len(self.homes)
        return float((np.maximum(total[:n] - self.hours, 0.0) / max(self.hours, 1.0)).sum() + (np.maximum(self._minutes(total) - self.minutes, 0.0) / max(self.minutes, 1.0)).sum())

    def over(self, total: np.ndarray) -> int:
        n = len(self.homes)
        return int(((total[:n] > self.hours) | (self._minutes(total) > self.minutes)).sum())


def in_full(site, x, y, lw: float | None = None, limit: float | None = None, with_flicker: bool = True) -> dict:
    """The homes over the limits for a finished layout, by the program's own noise and flicker methods as the project sets them.
    Homes too far from every turbine to be over a limit are counted, not worked out."""
    q, f, t = site.noise, site.flicker, site.turbine
    out = {"homes": len(site.homes), "noise_over": 0, "noise_highest": None, "flicker_over": 0, "flicker_hours": None}
    if not site.homes or not len(x):
        return out
    lw, limit = float(q["lw"] if lw is None else lw), float(q["limit"] if limit is None else limit)
    ts = [{"id": f"N{i + 1}", "x": float(a), "y": float(b)} for i, (a, b) in enumerate(zip(x, y))]
    hx, hy = np.array([h["x"] for h in site.homes], dtype=float), np.array([h["y"] for h in site.homes], dtype=float)
    d = np.min(np.hypot(hx[:, None] - np.asarray(x)[None, :], hy[:, None] - np.asarray(y)[None, :]), axis=1)
    reach = max(noise.reach_m(lw + (noise.CONCAVE_DB if q.get("terrain") else 0.0), limit, len(ts)), float(np.min(d)) + 1.0)
    near = [h for h, k in zip(site.homes, d) if k <= reach]
    r = noise.at_receptors(site.ground, ts, near, t.hub_m, lw, limit=limit, terrain_corrections_on=bool(q.get("terrain")), rotor_m=t.rotor_m)
    out.update(noise_over=r["over_limit"], noise_highest=r["highest_dba"], noise_homes=[h["name"] for h in r["receptors"] if h["over_limit"]])
    near = [h for h, k in zip(site.homes, d) if k <= flicker.MAX_DISTANCE_ROTORS * t.rotor_m + 200.0]
    if with_flicker and near:
        r = flicker.at_receptors(site.ground, ts, near, t.hub_m, t.rotor_m, int(f["year"]), limit_hours_year=f["hours"], limit_min_day=f["minutes"], terrain_hides=bool(f.get("terrain")))
        out.update(flicker_over=r["over_limit"], flicker_hours=r["highest_hours"], flicker_homes=[h["name"] for h in r["receptors"] if h["over_limit"]])
    return out
