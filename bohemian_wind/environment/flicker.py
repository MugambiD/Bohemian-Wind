"""Shadow flicker at homes: the astronomical worst case.

Assumptions (all on the high side): the sun always shines, the rotor always turns and always faces the sun, and
nothing stands between the turbine and the home (no hills, trees or walls). For every time step of a year and
every turbine-home pair within range, the home is in flicker when the line from the home to the sun passes
through the rotor. With the rotor facing the sun this is: the sun lies within the rotor's apparent radius of the
hub as seen from the home. Results are hours a year and the longest total in one day, per home.

The expected case (optional) sets three things against the worst case, each from figures the project has:
  the sun     the share of daylight with direct sun, month by month, as entered;
  the rotor   it faces the wind, not the sun: for each sector of the wind rose the rotor disc stands across that
              sector's direction, and a home is in flicker only when the line to the sun passes through that disc;
  running     the share of the time the turbine turns in that sector (wind between cut-in and cut-out).
The three are taken as independent of one another and of the time of day, which is the usual statistical
treatment; it gives expected hours a year, not the hours of any one year, and no figure for a single day.

A budget (optional) is the expected hours a year a home may have. Where a home is over it, the turbines that
shade it are stopped for the share of their shading time that brings the home down to the budget; the energy
this costs is reported.

Terrain (optional, terrain_hides=True): a minute counts only if the sun is in view from the window. The line from
the eye towards the sun is followed over the terrain, cell by cell, to the edge of the grid; where the ground rises
above it, the sun is hidden and the minute is dropped. This takes in both a hill between the home and the turbine
and a hill behind the turbine that the sun has set behind. Terrain beyond the grid hides nothing. The expected
case and the budget follow the same minutes, and each home keeps its hours without terrain for comparison.

[COMPLIANCE] A screening. Trees, walls and buildings are still ignored, and so are hills unless terrain is chosen.
A permit application needs the study the country's rules ask for.
"""
from __future__ import annotations

import numpy as np

from .. import stopping
from ..terrain import Grid
from . import solar

EYE_HEIGHT = 2.0
MIN_SUN_ELEVATION = 3.0
MAX_DISTANCE_ROTORS = 10.0


def year_times(year: int, step_min: int = 1, days=None) -> np.ndarray:
    """UTC time steps of a year (or of the given day numbers, 0 = 1 January)."""
    start = np.datetime64(f"{year}-01-01T00:00:00")
    n_days = int((np.datetime64(f"{year + 1}-01-01") - np.datetime64(f"{year}-01-01")) / np.timedelta64(1, "D"))
    day_list = np.arange(n_days) if days is None else np.asarray(days, dtype=int)
    per_day = 1440 // step_min
    offs = (day_list[:, None] * 1440 + np.arange(per_day)[None, :] * step_min).ravel()
    return start + offs.astype("timedelta64[m]")


def sun_hidden(grid: Grid, x: float, y: float, z: float, sun: np.ndarray) -> np.ndarray:
    """For an eye at (x, y) and z metres above sea level, and sun directions sun[n, 3] (unit vectors east, north, up):
    does the terrain hide the sun? The line from the eye towards the sun is followed in steps of one cell to the edge
    of the grid, and the sun is hidden where the ground stands above the line. Terrain beyond the grid hides nothing.
    A direction stops being followed once its line is above the highest ground of the grid."""
    sun = np.atleast_2d(np.asarray(sun, dtype=float))
    hidden = np.zeros(len(sun), bool)
    flat = np.hypot(sun[:, 0], sun[:, 1])
    rising = sun[:, 2] / np.maximum(flat, 1e-12)                 # metres up per metre across
    dx, dy = sun[:, 0] / np.maximum(flat, 1e-12), sun[:, 1] / np.maximum(flat, 1e-12)
    top = float(np.nanmax(grid.elev))
    if not len(sun) or z >= top:
        return hidden
    reach = np.where(flat > 1e-9, (top - z) / np.maximum(rising, 1e-12), 0.0)    # past this, the line clears every hill
    step = grid.res
    live = np.flatnonzero(reach > 0)
    k = 1
    while len(live):
        s = k * step
        px, py = x + s * dx[live], y + s * dy[live]
        inside = grid.inside(px, py)
        above = inside & (grid.sample(px, py) > z + s * rising[live])
        hidden[live[above]] = True
        keep = inside & ~above & (s < reach[live])
        live = live[keep]
        k += 1
    return hidden


class _Steps:
    """The sun's directions of a year, a few minutes together, so that only those are looked at that can lie behind a rotor. The sun moves slowly:
    where the first direction of a block is further from the hub than the rotor's edge and the block's own spread together, none of its steps can be
    behind the disc. Every step that is left is judged by itself, as all of them would be."""

    def __init__(self, sun: np.ndarray, size: int = 12):
        self.sun, self.size, n = sun, size, len(sun)
        self.first = np.arange(0, n, size)
        inside = np.clip((sun * sun[self.first].repeat(size, axis=0)[:n]).sum(axis=1), -1.0, 1.0)
        self.spread = np.arccos(np.minimum.reduceat(inside, self.first)) + 1e-6 if n else np.zeros(0)      # a block that runs over a night spreads far, and is looked at every time
        self.lead = sun[self.first]

    def behind(self, towards: np.ndarray, sine: float) -> np.ndarray:
        """The steps with the sun no further from this direction than the angle with this sine."""
        near = np.flatnonzero(np.arccos(np.clip(self.lead @ towards, -1.0, 1.0)) <= np.arcsin(sine) + self.spread)
        k = (self.first[near][:, None] + np.arange(self.size)[None, :]).ravel()
        k = k[k < len(self.sun)]
        return k[self.sun[k] @ towards >= np.sqrt(1.0 - sine ** 2)]


def _expected_inputs(e: dict, n_turbines: int) -> dict:
    centres = np.asarray(e["centres"], dtype=float)
    n = len(centres)
    if not 1 <= n <= 32:
        raise ValueError("The expected case of shadow flicker takes a wind rose of 1 to 32 sectors.")
    freq = np.asarray(e["freq"], dtype=float)
    freq = freq / freq.sum()
    run = np.asarray(e.get("run", 1.0), dtype=float)
    run = np.clip(np.broadcast_to(run if run.ndim == 2 else np.atleast_1d(run)[None, :], (n_turbines, n)), 0.0, 1.0)
    sun = e.get("sunshine")
    entered = sun is not None
    sun = np.clip(np.broadcast_to(np.atleast_1d(np.asarray(1.0 if sun is None else sun, dtype=float)), (12,)), 0.0, 1.0)
    rad = np.radians(centres)                                    # the rotor's axis lies along the wind: east, north, up
    normals = np.column_stack([np.sin(rad), np.cos(rad), np.zeros(n)])
    return {"n": n, "freq": freq, "run": np.array(run), "sunshine": np.array(sun), "entered": entered, "normals": normals}


def _through_disc(sun: np.ndarray, to_hub: np.ndarray, normals: np.ndarray, radius: float) -> np.ndarray:
    """[step, sector]: does the line from the home towards the sun pass through the rotor disc that stands across
    the wind of that sector? to_hub: from the eye to the hub. The disc's plane holds the hub; the line meets it at
    eye + lam * sun, and counts when that point is within the radius of the hub."""
    sn = sun @ normals.T                                         # [step, sector]
    hn = to_hub @ normals.T                                      # [sector]
    with np.errstate(divide="ignore", invalid="ignore"):
        lam = hn[None, :] / sn
        off = lam[:, :, None] * sun[:, None, :] - to_hub[None, None, :]
        ok = (np.abs(sn) > 1e-9) & (lam > 0) & (np.einsum("ijk,ijk->ij", off, off) <= radius * radius)
    return ok


def at_receptors(grid: Grid, turbines: list, receptors: list, hub_m: float, rotor_m: float, year: int,
                 step_min: int = 1, limit_hours_year: float = 30.0, limit_min_day: float = 30.0,
                 utc_offset_h: float | None = None, days=None, min_sun_elevation: float = MIN_SUN_ELEVATION,
                 max_distance_rotors: float = MAX_DISTANCE_ROTORS, eye_height: float = EYE_HEIGHT,
                 expected: dict | None = None, budget_hours: float | None = None, terrain_hides: bool = False) -> dict:
    """turbines, receptors: dicts with x, y in local metres. utc_offset_h: where the days are split, as hours ahead
    of UTC (default: the zone of the site's longitude, which keeps midnight in the dark; it is not the civil time of
    the country and changes no figure unless the sun is up at that midnight). The verdicts against the two limits go
    by the hours and minutes as shown in the tables.

    expected: the figures for the expected case: {"centres": sector centres in degrees the wind comes from,
    "freq": their frequencies, "run": the share of time running, per sector or [turbine, sector], "sunshine": the
    share of daylight with direct sun, one value or twelve (January first)}. budget_hours: see the module text.
    terrain_hides: a minute counts only if the terrain leaves the sun in view from the window (sun_hidden)."""
    R = rotor_m / 2.0
    ex = _expected_inputs(expected, len(turbines)) if expected else None
    lat0, lon0 = grid.lat0, grid.lon0
    off = round(lon0 / 15.0) if utc_offset_h is None else utc_offset_h
    t = year_times(year, step_min, days)
    elev, az = solar.position(t, lat0, lon0)
    up = elev >= min_sun_elevation
    t, sun = t[up], solar.unit_vector(elev[up], az[up])
    local_day = ((t + np.timedelta64(int(round(off * 60)), "m")).astype("datetime64[D]")).astype("int64")
    day_ids, day_index = np.unique(local_day, return_inverse=True)

    tx = np.array([q["x"] for q in turbines], dtype=float)
    ty = np.array([q["y"] for q in turbines], dtype=float)
    tz = grid.sample(tx, ty) + hub_m
    by_turbine = np.zeros((len(turbines), len(t)), bool)        # steps when a turbine shades any receptor
    blocks = _Steps(sun)
    rows = []
    if ex:
        month = (t.astype("datetime64[M]").astype("int64") % 12)
        sun_share = ex["sunshine"][month]                                    # per step
        bits = np.uint32(1) << np.arange(ex["n"], dtype=np.uint32)
        seen = np.zeros((len(turbines), len(t)), np.uint32)                  # per step: the sectors in which a turbine shades a home
        seen_over = np.zeros((len(turbines), len(t)), np.uint32)             # the same, for homes over the budget only
        stop_share = np.zeros(len(turbines))
    for rc in receptors:
        stopping.check()                                         # a home takes a moment, thousands of them minutes
        ez = float(grid.sample(rc["x"], rc["y"])) + eye_height
        v = np.column_stack([tx - rc["x"], ty - rc["y"], tz - ez])
        dist = np.linalg.norm(v, axis=1)
        in_range = np.flatnonzero((dist <= max_distance_rotors * rotor_m) & (dist > R))
        if not len(in_range):           # most homes of a large survey: no turbine near enough, nothing to work out
            rows.append({"name": rc["name"], "hours_per_year": 0.0, "max_minutes_per_day": 0.0, "days_with_flicker": 0,
                         "over_hours_limit": False, "over_day_limit": False, "over_limit": False, "turbines": [],
                         "nearest_turbine_m": round(float(np.hypot(tx - rc["x"], ty - rc["y"]).min()), 0) if len(tx) else None,
                         "lat": rc.get("lat"), "lon": rc.get("lon"), "x": rc["x"], "y": rc["y"],
                         **({"hours_per_year_without_terrain": 0.0, "over_limit_without_terrain": False} if terrain_hides else {})})
            continue
        shaded = np.zeros(len(t), bool)
        causes = []
        mine = []                                                # expected case: (turbine, steps, [step, sector] hit)
        hits = [(j, blocks.behind(v[j] / dist[j], R / dist[j])) for j in in_range]          # the steps with the sun behind each rotor
        terrain_more = {}
        if terrain_hides:
            bare = np.zeros(len(t), bool)
            for _, idx in hits:
                bare[idx] = True
            all_ = np.flatnonzero(bare)
            in_view = np.ones(len(t), bool)
            in_view[all_[sun_hidden(grid, rc["x"], rc["y"], ez, sun[all_])]] = False
            hits = [(j, idx[in_view[idx]]) for j, idx in hits]
            bare_day = np.bincount(day_index[all_], minlength=len(day_ids)) * float(step_min)
            bare_h = float(len(all_) * step_min / 60.0)
            terrain_more = {"hours_per_year_without_terrain": round(bare_h, 1),
                            "over_limit_without_terrain": bool(bare_h > limit_hours_year
                                                               or (len(bare_day) and bare_day.max() > limit_min_day))}
        for j, idx in hits:
            if len(idx):
                shaded[idx] = by_turbine[j, idx] = True
                causes.append((turbines[j].get("id", str(j + 1)), float(len(idx) * step_min / 60.0)))
                if ex:
                    mine.append((j, idx, _through_disc(sun[idx], v[j], ex["normals"], R)))
        steps = np.flatnonzero(shaded)
        per_day = np.bincount(day_index[steps], minlength=len(day_ids)) * float(step_min)
        full_hours = float(len(steps) * step_min / 60.0)                 # judged at full precision, shown to 0.1 h
        hours = round(full_hours, 1)
        worst_day = round(float(per_day.max()), 0) if len(per_day) else 0.0
        causes.sort(key=lambda c: -c[1])
        more = {}
        if ex:
            chance = np.zeros((len(steps), ex["n"]))             # per step of the worst case (no other can count) and sector: the chance a running rotor shades the home
            for j, idx, disc in mine:
                k = np.searchsorted(steps, idx)
                chance[k] = np.maximum(chance[k], disc * ex["run"][j][None, :])
            exp_h = float((sun_share[steps] * (chance @ ex["freq"])).sum() * step_min / 60.0)
            over_b = budget_hours is not None and exp_h > budget_hours
            for j, idx, disc in mine:
                packed = (disc * bits[None, :]).sum(axis=1).astype(np.uint32)
                seen[j, idx] |= packed
                if over_b:
                    seen_over[j, idx] |= packed
                    stop_share[j] = max(stop_share[j], 1.0 - budget_hours / exp_h)
            more = {"expected_hours_per_year": round(exp_h, 1),
                    "over_budget": bool(over_b) if budget_hours is not None else None}
        rows.append({"name": rc["name"], "hours_per_year": hours, "max_minutes_per_day": worst_day, **more,
                     "days_with_flicker": int((per_day > 0).sum()),
                     "over_hours_limit": bool(full_hours > limit_hours_year), "over_day_limit": bool(per_day.max() > limit_min_day if len(per_day) else False),
                     "over_limit": bool(full_hours > limit_hours_year or (len(per_day) and per_day.max() > limit_min_day)),
                     "turbines": [c[0] for c in causes[:4]],
                     "nearest_turbine_m": round(float(np.hypot(tx - rc["x"], ty - rc["y"]).min()), 0),
                     "lat": rc.get("lat"), "lon": rc.get("lon"), "x": rc["x"], "y": rc["y"], **terrain_more})
    rows.sort(key=lambda r: -r["hours_per_year"])
    total_steps = float(len(year_times(year, step_min, days)))
    shutdown = float(by_turbine.sum() / (len(turbines) * total_steps)) if len(turbines) else 0.0
    extra = {}
    if ex:
        for r in rows:
            r.setdefault("expected_hours_per_year", 0.0)
            r.setdefault("over_budget", False if budget_hours is not None else None)

        def turbine_hours(mask):                                             # expected hours a year each turbine shades a home
            out = np.zeros(len(mask))
            for j, row in enumerate(mask):
                some = np.flatnonzero(row)
                out[j] = (((row[some, None] & bits[None, :]) != 0) * (ex["freq"] * ex["run"][j])[None, :]).sum(axis=1) @ sun_share[some] * step_min / 60.0
            return out

        if len(turbines):
            run_all = (ex["run"] @ ex["freq"])                               # share of the year each turbine runs
            any_h, over_h = turbine_hours(seen), turbine_hours(seen_over) * stop_share
            hours_year = total_steps * step_min / 60.0
            running = np.maximum(run_all * hours_year, 1e-9)
            extra = {"expected": {
                "highest_hours": max((r["expected_hours_per_year"] for r in rows), default=None),
                "sunshine_share": [round(float(x), 3) for x in ex["sunshine"]], "sunshine_entered": ex["entered"],
                "running_share_pct": round(100.0 * float(run_all.mean()), 1),
                "stop_whenever_shading_pct": round(100.0 * float((any_h / running).mean()), 3),
                "per_turbine_hours": {turbines[j].get("id", str(j + 1)): round(float(any_h[j]), 1) for j in range(len(turbines))},
                "method": "expected case: the rotor stands across the wind of each sector of the wind rose; running between "
                          "cut-in and cut-out; " + ("direct sun for the share of daylight entered, month by month"
                                                    if ex["entered"] else "the sun taken to shine all day (no sunshine share entered)")
                          + "; sun, wind direction and running taken as independent"}}
            if budget_hours is not None:
                extra["budget"] = {
                    "hours": budget_hours, "homes_over": sum(bool(r["over_budget"]) for r in rows),
                    "shutdown_loss_pct": round(100.0 * float((over_h / running).mean()), 3),
                    "per_turbine_stop_hours": {turbines[j].get("id", str(j + 1)): round(float(over_h[j]), 1)
                                               for j in range(len(turbines)) if over_h[j] > 0},
                    "method": "each turbine that shades a home over the budget is stopped for the share of its shading "
                              "time that brings the worst such home down to the budget; the energy lost is taken at the "
                              "turbine's mean output while running"}
    if terrain_hides:
        extra["terrain"] = {"over_limit_without_terrain": sum(bool(r["over_limit_without_terrain"]) for r in rows),
                            "highest_hours_without_terrain": max((r["hours_per_year_without_terrain"] for r in rows), default=None),
                            "homes_with_minutes_hidden": sum(r["hours_per_year_without_terrain"] > r["hours_per_year"] for r in rows)}
    return {"receptors": rows, "year": year, "step_min": step_min, "limit_hours_year": limit_hours_year, **extra,
            "terrain_hides": bool(terrain_hides),
            "limit_min_day": limit_min_day, "n_receptors": len(rows),
            "with_any_flicker": sum(r["hours_per_year"] > 0 for r in rows),
            "over_hours_limit": sum(r["over_hours_limit"] for r in rows),
            "over_day_limit": sum(r["over_day_limit"] for r in rows),
            "over_limit": sum(r["over_limit"] for r in rows),
            "highest_hours": rows[0]["hours_per_year"] if rows else None,
            "highest_minutes_day": max((r["max_minutes_per_day"] for r in rows), default=None),
            "shutdown_upper_bound_pct": round(100.0 * shutdown, 3),
            "per_turbine_hours": {turbines[j].get("id", str(j + 1)): round(float(by_turbine[j].sum() * step_min / 60.0), 1)
                                  for j in range(len(turbines))},
            "method": f"astronomical worst case; sun at least {min_sun_elevation:g} deg above the horizon; "
                      + ("a minute counts only when the terrain leaves the sun in view from the window; " if terrain_hides
                         else "hills ignored; ") + "within "
                      f"{max_distance_rotors:g} rotor diameters; eye height {eye_height:g} m; days counted from "
                      f"midnight at UTC{off:+g} h" + ("" if utc_offset_h is not None else ", the zone of the site's longitude")}


from .. import models as _models  # noqa: E402

_models.register(_models.Model(
    "astronomical", "flicker", "Astronomical worst-case shadow flicker",
    "The sun's position every minute of a year; a minute counts when the line from the window to the sun passes through the rotor disc.",
    "Turbine and home positions, hub height, rotor diameter, terrain heights, the year.",
    "Worst case: clear sky, rotor always turning and facing the home, no obstacle; the sun as a point. Hills hide the sun only if chosen.",
    "Seconds to a minute.", "MIT (part of Bohemian Wind)", "bohemian_wind/environment/flicker.py",
    label="Calculation-verified", evidence_ref="docs/validation.md", evidence="Geometry cases with known answers (docs/validation.md).", default=True, version=lambda: "1"))
