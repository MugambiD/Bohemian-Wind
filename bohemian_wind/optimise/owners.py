"""An owner leaves or joins: what is lost, what can be placed again, what a new layout would give, and what each owner is worth.

  lost     the turbines on the land that left, or inside the setback to it, are gone; the rest stay
  again    as many are placed again on the land that is left; the rest stay
  anew     the whole layout is looked for again

Each is worked out with the program's full wake model, the roads over the ground, the noise and flicker at the homes, the rent
and the user's own costs, and set beside today's layout. What each owner is worth is the change when that owner alone leaves:
that table uses the fast model, brought to the level of today's full figure, and says so.

[COMPLIANCE] Screening estimates for talks and for comparing layouts; not a valuation of any land and not for financing decisions.
"""
from __future__ import annotations

import copy

import numpy as np

from .. import land as _land
from . import OptimiseError, limits, search
from .site import Site, money

HOMES = ("no worse than today", "within the limits", "report only")
MOVED_M = 1.0


class Study:
    """One project, one parcel file and one set of rules; owners come and go."""

    def __init__(self, site: Site, parcels: list, neighbour_m: float | None = None, between_m: float = 0.0, outside_m: float | None = None, goal: str = "net",
                 tariff: float | None = None, other_capex: float = 0.0, fixed_on: str = "every parcel taking part", homes: str = HOMES[0], per_parcel: int = 0, per_owner: int = 0,
                 link_m: float | None = -1.0, min_cluster: int = 0, access_xy=None, lw: float | None = None, noise_limit: float | None = None, clear=None):
        if homes not in HOMES:
            raise OptimiseError(f"The homes rule must be one of: {', '.join(HOMES)}.")
        self.site, self.goal, self.tariff, self.other_capex, self.fixed_on, self.homes = site, goal, tariff, float(other_capex), fixed_on, homes
        self.neighbour_m = site.turbine.rotor_m / 2.0 if neighbour_m is None else float(neighbour_m)
        self.between_m, self.outside_m = float(between_m), self.neighbour_m if outside_m is None else float(outside_m)
        self.per_parcel, self.per_owner, self.min_cluster, self.access_xy = int(per_parcel or 0), int(per_owner or 0), int(min_cluster or 0), access_xy
        self.link_m = site.link_m if link_m == -1.0 else link_m
        self.lw, self.noise_limit, self.clear = lw, noise_limit, clear
        self.land = _land.Land(parcels, site.grid.to_xy) if parcels else None
        g = site.grid
        r, c = np.nonzero(site.mask)
        self.cx, self.cy = g.x[c], g.y[r]                                     # the buildable cells
        self.tx, self.ty = np.array([q["x"] for q in site.today], dtype=float), np.array([q["y"] for q in site.today], dtype=float)
        self.ids = [q["id"] for q in site.today]
        self.x, self.y = np.r_[self.cx, self.tx], np.r_[self.cy, self.ty]       # every place that can come into it, today's positions last
        self.nc = len(self.cx)
        self.field = self.land.field(self.x, self.y, self.neighbour_m, self.between_m, self.outside_m) if self.land else None
        self.host = self.land.hosts(self.x, self.y) if self.land else np.full(len(self.x), -1)
        self._cells = None
        self._noise = self._flicker = None
        self.watch_flicker = True
        self.goals = {goal}                                                   # every goal that will be asked for (the noise at homes needs preparing)
        self._today = None

    # --- land ---

    def closed(self, take) -> np.ndarray | None:
        """Cells of the ground a road keeps out of: the parcels that do not take part."""
        if self.land is None or np.all(take):
            return None
        if self._cells is None:
            X, Y = self.site.grid.mesh()
            self._cells = np.stack([self.land._inside(i, X.ravel(), Y.ravel()).reshape(X.shape) for i in range(len(self.land.parcels))])      # noqa: SLF001
        return self._cells[~np.asarray(take, bool)].any(axis=0)

    def lost(self, before, after) -> tuple:
        """(indices of today's turbines that have to go, {index: why}). A turbine that already stood on no parcel, or near an edge,
        before the change is not taken away by it."""
        if self.land is None:
            return np.zeros(0, int), {}
        a, b = self.field.why(before)[self.nc:], self.field.why(after)[self.nc:]
        gone = np.flatnonzero((b != 0) & ((a == 0) | np.isin(b, (2, 3))))
        return gone, {int(i): _land.WHY[int(b[i])] for i in gone}

    # --- one layout, every figure ---

    def _limits(self) -> list:
        if self.homes == "report only" or not self.site.homes:
            return []
        if self._noise is None:
            self._noise = limits.Noise(self.site, self.x, self.y, self.lw, self.noise_limit)
            self._flicker = limits.Flicker(self.site, self.x, self.y, careful=self.homes == HOMES[1]) if self.watch_flicker else None
        return [q for q in (self._noise, self._flicker) if q is not None and len(q.homes)]

    def problem(self, take, n: int, keep=(), n_min: int | None = None, goal=None) -> tuple:
        """(the search problem on the land that takes part, the place of each of today's turbines in it)."""
        ok = self.field.allowed(take) if self.land else np.ones(len(self.x), bool)
        ok[self.nc:] = True                                                    # today's positions are listed; the search moves to them only if allowed
        use = np.flatnonzero(ok)
        good = self.field.allowed(take)[self.nc:] if self.land else np.ones(len(self.tx), bool)
        keep = [int(k) for k in keep]
        drop = [self.nc + i for i in range(len(self.tx)) if not good[i] and i not in keep]
        use = use[~np.isin(use, drop)]
        where = {int(p): k for k, p in enumerate(use)}
        L, host = self.land, self.host[use]
        rent = None
        if L is not None and any(p.rent for p in L.parcels):
            get = lambda k: np.r_[[p.rent.get(k, 0.0) for p in L.parcels], 0.0][host]      # noqa: E731  (the last entry: on no parcel)
            fixed = np.array([p.rent.get("fixed", 0.0) for p in L.parcels])
            every = self.fixed_on == "every parcel taking part"
            rent = {"turbine": get("per_turbine") + self.site.rated_mw * get("per_mw"), "share": get("revenue_pct"),
                    "fixed": float(fixed[np.asarray(take, bool)].sum()) if every else 0.0, "parcel_fixed": None if every else fixed}
        owner = np.where(host >= 0, L.owner_of[host], -1) if L is not None else None
        lim = [_Seen(q, use) for q in self._limits()]
        noise = None
        if "homes" in self.goals:
            if self.homes == "report only" and self.site.homes:
                self._noise = self._noise or limits.Noise(self.site, self.x, self.y, self.lw, self.noise_limit)
            noise = _Seen(self._noise, use) if self._noise is not None else None
        p = search.Problem(self.site, self.x[use], self.y[use], search.Rules(n, n_min, self.link_m, self.min_cluster, self.per_parcel, self.per_owner), goal or self.goal,
                           [where[self.nc + i] for i in keep], host if L is not None else None, owner, rent, lim, noise,
                           None if self.clear is None else self.clear[use], self.tariff, self.other_capex)
        if self.homes == HOMES[0] and lim:                                    # today's layout sets the bar where it is already over
            today = [p.bar(q, range(self.nc, self.nc + len(self.tx))) for q in self._limits()]
            p.bars = [(max(a[0], b[0]), max(a[1], b[1])) for a, b in zip(p.bars, today)]
        return p, {i: where.get(self.nc + i) for i in range(len(self.tx))}

    def figures(self, x, y, take, full: dict | None = None, homes: bool = True) -> dict:
        s = self.site
        x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
        full = full or s.full(x, y)
        host = self.land.hosts(x, y) if self.land and len(x) else np.full(len(x), -1)
        crossed = None
        if self.land is not None:                                              # a parcel a turbine stands on is crossed, whatever its status
            crossed = np.asarray(take, bool).copy()
            crossed[host[host >= 0]] = True
        ways = s.ways(x, y, self.closed(crossed)) if len(x) else {"routed_m": 0.0, "straight_m": 0.0, "blocked": 0, "lines": []}
        rent = _land.rent_of(self.land.parcels, take, host, s.rated_mw, full["net"], self.tariff, self.fixed_on) if self.land else {"total": 0.0, "share_missing": False, "given": False}
        m = money(s.costs, s.rated_mw * len(x), full["net_gwh"] * 1000.0, ways["routed_m"], rent["total"], self.other_capex, self.tariff)
        out = {"x": x, "y": y, "host": host, "turbines": len(x), "capacity_mw": s.rated_mw * len(x), "gross_gwh": full["gross_gwh"], "wake_loss_pct": full["wake_loss_pct"],
               "net_gwh": full["net_gwh"], "net_mwh": full["net"], "road_km": ways["routed_m"] / 1000.0, "straight_km": ways["straight_m"] / 1000.0, "blocked": ways["blocked"], "lines": ways["lines"],
               "rent": rent["total"] if rent["given"] else None, "share_missing": rent["share_missing"], "cost_per_mwh": m["cost_per_mwh"], "value": m["value"]}
        if self.land is not None and len(x):
            out["pieces"] = self.land.pieces(crossed, x, y, self.access_xy)
            out["pieces_round"] = self.land.pieces(crossed, x, y, self.access_xy, over_outside=True)
        if homes:
            out["homes"] = limits.in_full(s, x, y, self.lw, self.noise_limit)
        return out

    def named(self, x, y, start: int | None = None) -> list:
        """Names for a set of positions: a turbine that stands where one stands today keeps its name; the others take the names left
        over, so that the moves together are as short as they can be; those beyond today's number get new names."""
        from scipy.optimize import linear_sum_assignment  # noqa: PLC0415
        out = [None] * len(x)
        if len(self.tx) and len(x):
            d = np.hypot(np.asarray(x)[:, None] - self.tx[None, :], np.asarray(y)[:, None] - self.ty[None, :])
            for i, j in zip(*np.nonzero(d <= MOVED_M)):
                out[i] = (self.ids[j], float(d[i, j]))
            taken = {v[0] for v in out if v}
            i_, j_ = np.array([i for i, v in enumerate(out) if v is None], int), np.array([j for j, t in enumerate(self.ids) if t not in taken], int)
            for i, j in zip(*linear_sum_assignment(d[np.ix_(i_, j_)])):
                out[i_[i]] = (self.ids[j_[j]], float(d[i_[i], j_[j]]))
        k, used = start or len(self.ids), set(self.ids)
        for i, v in enumerate(out):
            if v is None:
                k += 1
                while f"T{k:02d}" in used:
                    k += 1
                out[i], _ = (f"T{k:02d}", None), used.add(f"T{k:02d}")
        return out

    def today(self, take) -> dict:
        if self._today is None:
            self._today = self.figures(self.tx, self.ty, take)
            self._today["names"] = [(i, 0.0) for i in self.ids]
        return self._today

    # --- the three answers ---

    def change(self, before, after, n: int | None = None, starts: int = 2, moves: int = 1500, seed: int = 1, seconds: float = 120.0, log=lambda m: None) -> dict:
        """Today, and the three answers when the land taking part goes from `before` to `after`. n: turbines wanted (today's number)."""
        before, after = np.asarray(before, bool), np.asarray(after, bool)
        gone, why = self.lost(before, after)
        stay = [i for i in range(len(self.tx)) if i not in set(gone.tolist())]
        n = len(self.tx) if n is None else int(n)
        out = {"today": self.today(before), "gone": [self.ids[i] for i in gone], "why": {self.ids[i]: w for i, w in why.items()}, "notes": []}
        f = self.figures(self.tx[stay], self.ty[stay], after)
        f["names"] = [(self.ids[i], 0.0) for i in stay]
        out["lost"] = f
        out["kept_wrong"] = {k: v for k, v in self.already_wrong(after).items() if k not in out["gone"]}
        out["again"] = out["anew"] = None
        log(f"{len(gone)} turbine{'s' if len(gone) != 1 else ''} lost, {len(stay)} stay: {f['net_gwh']:.1f} GWh a year.")
        try:
            if n > len(stay):
                p, where = self.problem(after, n, keep=stay)
                begin = [[where[i] for i in range(len(self.tx)) if where[i] is not None]] if not len(gone) else None
                r = search.run(p, starts, moves, seed, seconds / 2.0, begin, log)
                out["again"] = self._answer(r, after, p)
                again = r
            else:
                out["again"], again = f, None
        except OptimiseError as e:
            out["again"], again = f, None
            out["notes"].append(f"None of the lost turbines could be placed again: {e}")
        try:
            p, where = self.problem(after, n)
            begin = [[where[i] for i in stay if where[i] is not None]]
            if again is not None:
                at = {(round(float(a), 2), round(float(b), 2)): k for k, (a, b) in enumerate(zip(p.x, p.y))}
                b = [at.get((round(float(a), 2), round(float(b), 2))) for a, b in zip(again["x"], again["y"])]
                begin = [b] if None not in b else begin
            begin = [b for b in begin if len(b) and not [w for w in p.broken(b) if w != "more turbines than allowed"]]
            r = search.run(p, starts, moves, seed, seconds / 2.0, begin, log)
            out["anew"] = self._answer(r, after, p)
        except OptimiseError as e:
            out["notes"].append(f"No new layout was found: {e}")
        return out

    def _answer(self, r: dict, take, p) -> dict:
        f = self.figures(r["x"], r["y"], take, r["full"])
        f.update(names=self.named(r["x"], r["y"]), search={k: r[k] for k in ("starts", "spread_pct", "best_two_pct", "stopped", "seconds", "best_start")}, breaks=p.broken(r["idx"]), trace=r["trace"])
        return f

    # --- what each owner is worth ---

    def worth(self, take, log=lambda m: None) -> list:
        """One line for each owner who takes part: the change when that owner alone leaves. Fast model for the energy (brought to the
        level of today's full figure), straight roads; a first idea, not the answer of change()."""
        take = np.asarray(take, bool)
        s, n = self.site, len(self.tx)
        P = s.points(self.tx, self.ty)
        F = s.farm(P)
        t = self.today(take)
        level = t["net_gwh"] * 1000.0 / float(F.energy(np.arange(n)).sum())
        cells = s.grid.res ** 2 / 1e6
        have = self.field.allowed(take)[:self.nc]
        root = s.costs.connection_xy if s.costs else None
        from ..energy import cost  # noqa: PLC0415
        rows = []
        for name, idx in self.land.owners.items():
            if not take[idx].any():
                continue
            left = take.copy()
            left[idx] = False
            was, now = self.field.why(take)[self.nc:], self.field.why(left)[self.nc:]
            gone = np.flatnonzero((now != 0) & (was == 0) | np.isin(self.host[self.nc:], idx))      # only what this owner takes away
            stay = np.array([i for i in range(n) if i not in set(gone.tolist())], int)
            net = level * float(F.energy(stay).sum()) if len(stay) else 0.0
            km = cost.tree_length(self.tx[stay], self.ty[stay], root) / 1000.0 if len(stay) else 0.0
            rent = _land.rent_of(self.land.parcels, left, self.host[self.nc:][stay], s.rated_mw, np.full(len(stay), net / max(len(stay), 1)), self.tariff, self.fixed_on)
            m = money(s.costs, s.rated_mw * len(stay), net, km * 1000.0, rent["total"], self.other_capex, self.tariff)
            pc = self.land.pieces(self._crossed(left, stay), self.tx[stay], self.ty[stay], self.access_xy) if len(stay) else {"pieces": 0, "cut_off": None}
            back = self._place_again(left, stay) if len(gone) else (0, net)
            rows.append({"owner": name, "parcels": [self.land.parcels[i].id for i in idx], "status": sorted({self.land.parcels[i].status for i in idx}),
                         "turbines_lost": [self.ids[i] for i in gone], "net_gwh": net / 1000.0, "change_gwh": net / 1000.0 - t["net_gwh"],
                         "buildable_lost_km2": float((have & ~self.field.allowed(left)[:self.nc]).sum() * cells), "straight_km": km, "rent": rent["total"] if rent["given"] else None,
                         "cost_per_mwh": m["cost_per_mwh"], "value": m["value"], "pieces": pc["pieces"], "cut_off": pc["cut_off"],
                         "placed_again": back[0], "net_again_gwh": back[1] * (level if len(gone) else 1.0) / 1000.0})
        base = self.land.pieces(self._crossed(take, np.arange(n)), self.tx, self.ty, self.access_xy)
        for r in rows:
            r["splits"] = r["pieces"] > max(1, base["pieces"]) and len(r["turbines_lost"]) < n
            r["cuts_access"] = bool(self.access_xy is not None and (r["cut_off"] or 0) > (base["cut_off"] or 0))
        return sorted(rows, key=lambda r: r["change_gwh"])

    def _crossed(self, take, idx) -> np.ndarray:
        """The parcels a road may cross: those taking part and those a turbine of today (idx) stands on."""
        out, h = np.asarray(take, bool).copy(), self.host[self.nc:][np.asarray(idx, int)]
        out[h[h >= 0]] = True
        return out

    def already_wrong(self, take) -> dict:
        """Today's turbines that the rules would not allow where they stand: {id: why}."""
        if self.land is None:
            return {}
        return {self.ids[i]: _land.WHY[int(w)] for i, w in enumerate(self.field.why(take)[self.nc:]) if w}

    def _place_again(self, take, stay) -> tuple:
        """(how many of the lost find a place, best free place first with the wakes counted; the fast energy with them)."""
        q = copy.copy(self)
        q.homes = "report only"                                              # the homes are looked at in the full answer
        try:
            p, _ = q.problem(take, len(self.tx), keep=stay.tolist(), goal="net")
        except OptimiseError:
            return 0, 0.0
        idx = search.build(p, np.random.default_rng(0))
        return len(idx) - len(stay), float(p.farm.energy(idx).sum())


class _Seen:
    """A limit seen from a part of the places: the search numbers the places it may use, the limit keeps them all, so that what was
    worked out for one set of owners serves the next."""

    def __init__(self, whole, use):
        self.whole, self.use, self.homes = whole, use, whole.homes

    def col(self, i: int) -> np.ndarray:
        return self.whole.col(int(self.use[i]))

    def excess(self, total) -> float:
        return self.whole.excess(total)

    def over(self, total) -> int:
        return self.whole.over(total)
