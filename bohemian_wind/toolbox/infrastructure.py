"""Lengths of the cables and roads between the turbines and of the line to the grid: straight, and routed over the ground.

With a central substation, the program looks for the open spot from which the ways to all the turbines take the least
effort together, and links every turbine to it. With a baseline, roads and cables keep out of the areas named in
ROUTE_KEEPS_OUT, each with its own buffer; rivers, roads and lines are crossed. All of it is a first sketch, not a design."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import Param, Tool, ToolError, common, keepout, register

ROUTE_RES_M = 100.0          # the ground is walked on cells of this size
SLOPE_SOFT_PCT = 8.0         # a road or trench on ground this steep costs twice the flat metre
SUBSTATION_SLOPE_PCT = 12.0  # a substation platform is looked for on ground no steeper than this
# constraints of the baseline studies that a road or cable goes round, with their buffers
ROUTE_KEEPS_OUT = ("cemetery", "sacred_site", "heritage", "water_point", "water_body", "wetland", "protected_area", "biodiversity",
                   "quarry", "military", "land_unavailable")


def _assumption_table(a: dict) -> dict:
    from ..assumptions import rule_row, rows_table  # noqa: PLC0415
    rows = [rule_row("Ground walked on cells of", ROUTE_RES_M, "m", "Fine enough for a first route; a design uses a survey.",
                     "A finer grid where the terrain allows.", run_value=float(a.get("cell_m") or ROUTE_RES_M)),
            rule_row("Slope at which a metre of road or trench costs twice a flat metre", SLOPE_SOFT_PCT, "%",
                     "The cost of a metre rises with the square of the slope over this.", "Costs from the civil works contractor."),
            rule_row("Steepest ground a road may cross", 20.0, "%", "Ground steeper than this is closed to the route.",
                     "The transport requirements of the turbine chosen.", run_value=float(a["max_slope_pct"])),
            rule_row("Roads and cables", "share one route", "", "Cables are laid along the access roads.", "The collector design.")]
    if a.get("substation") == "central":
        rows.append(rule_row("Steepest ground for the substation", SUBSTATION_SLOPE_PCT, "%", "A level platform needs little earthwork on ground like this.",
                             "The civil works contractor and the grid company."))
    return rows_table(rows)


def tree_edges(x, y, root: int = 0) -> list:
    """Edges (i, j) of the shortest tree linking the points: Prim's algorithm from the root."""
    x, y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    n = len(x)
    left = np.ones(n, bool)
    left[root] = False
    dist = np.hypot(x - x[root], y - y[root])
    near = np.full(n, root)
    edges = []
    for _ in range(n - 1):
        j = int(np.argmin(np.where(left, dist, np.inf)))
        edges.append((int(near[j]), j))
        left[j] = False
        d = np.hypot(x - x[j], y - y[j])
        closer = left & (d < dist)
        near[closer], dist[closer] = j, d[closer]
    return edges


def tree_over(effort, root: int = 0) -> list:
    """Edges (i, j) of the tree of least effort over a table of the effort between every two points: Prim's algorithm.
    A point no way leads to is linked to the root, so that it is measured straight and said to be closed off."""
    effort = np.asarray(effort, dtype=float)
    n = len(effort)
    left = np.ones(n, bool)
    left[root] = False
    dist, near, edges = effort[root].copy(), np.full(n, root), []
    for _ in range(n - 1):
        j = int(np.argmin(np.where(left, dist, np.inf))) if np.isfinite(dist[left]).any() else int(np.flatnonzero(left)[0])
        edges.append((int(near[j]), j))
        left[j] = False
        closer = left & (effort[j] < dist)
        near[closer], dist[closer] = j, effort[j][closer]
    return edges


class Router:
    """Least-effort paths over a terrain grid: eight directions, steeper cells cost more, cells above the limit are closed.
    closed: cells of the same grid that a route keeps out of."""

    def __init__(self, grid, max_slope_pct: float, closed=None, cell_m: float | None = None):
        from scipy.sparse import coo_matrix  # noqa: PLC0415
        step = self.step = max(1, int(round((cell_m or ROUTE_RES_M) / grid.res)))
        self.x, self.y = grid.x[::step], grid.y[::step]
        slope = self.slope = grid.slope_pct[::step, ::step]
        self.shape = slope.shape
        ny, nx = self.shape
        res = float(self.x[1] - self.x[0])
        weight = 1.0 + (slope / SLOPE_SOFT_PCT) ** 2
        self.open = slope <= max_slope_pct
        if closed is not None:
            self.open = self.open & ~closed[::step, ::step]
        idx = np.arange(ny * nx).reshape(ny, nx)
        rows, cols, cost, length = [], [], [], []
        for dy, dx in ((0, 1), (1, 0), (1, 1), (1, -1)):
            a = idx[max(0, -dy):ny - max(0, dy), max(0, -dx):nx - max(0, dx)]
            b = idx[max(0, dy):ny - max(0, -dy), max(0, dx):nx - max(0, -dx)]
            ok = (self.open.ravel()[a] & self.open.ravel()[b]).ravel()
            d = res * float(np.hypot(dy, dx))
            w = (weight.ravel()[a] + weight.ravel()[b]).ravel() / 2.0
            rows += [a.ravel()[ok], b.ravel()[ok]]
            cols += [b.ravel()[ok], a.ravel()[ok]]
            cost += [d * w[ok]] * 2
            length += [np.full(int(ok.sum()), d)] * 2
        rows, cols = np.concatenate(rows), np.concatenate(cols)
        n = ny * nx
        self.cost = coo_matrix((np.concatenate(cost), (rows, cols)), shape=(n, n)).tocsr()
        self.res = res

    def node(self, px: float, py: float) -> int:
        i = int(np.clip(round((py - self.y[0]) / self.res), 0, self.shape[0] - 1))
        j = int(np.clip(round((px - self.x[0]) / self.res), 0, self.shape[1] - 1))
        return i * self.shape[1] + j

    def effort_from(self, a: tuple) -> np.ndarray:
        """The effort of the way from a to every cell, as a grid (infinite where no way leads)."""
        from scipy.sparse.csgraph import dijkstra  # noqa: PLC0415
        return dijkstra(self.cost, directed=False, indices=self.node(*a)).reshape(self.shape)

    def path(self, a: tuple, b: tuple) -> tuple:
        """(length in metres along the path, [(x, y), ...]) from a to b, or (None, []) when the steep ground closes every way."""
        from scipy.sparse.csgraph import dijkstra  # noqa: PLC0415
        s, t = self.node(*a), self.node(*b)
        if s == t:
            return float(np.hypot(a[0] - b[0], a[1] - b[1])), [a, b]
        dist, pred = dijkstra(self.cost, directed=False, indices=s, return_predecessors=True)
        if not np.isfinite(dist[t]):
            return None, []
        nodes = [t]
        while nodes[-1] != s:
            nodes.append(int(pred[nodes[-1]]))
        nodes.reverse()
        nx = self.shape[1]
        pts = [(float(self.x[k % nx]), float(self.y[k // nx])) for k in nodes]
        pts = pull(pts, self)                       # cut the staircase the grid makes of a straight run
        pts[0], pts[-1] = a, b
        return float(sum(np.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(pts[:-1], pts[1:]))), pts

    def clear(self, p: tuple, q: tuple) -> bool:
        """Is the straight run from p to q open ground all the way, and no steeper on average than the path's cells?"""
        n = max(2, int(np.hypot(q[0] - p[0], q[1] - p[1]) / (self.res / 2)) + 1)
        xs, ys = np.linspace(p[0], q[0], n), np.linspace(p[1], q[1], n)
        i = np.clip(np.round((ys - self.y[0]) / self.res).astype(int), 0, self.shape[0] - 1)
        j = np.clip(np.round((xs - self.x[0]) / self.res).astype(int), 0, self.shape[1] - 1)
        return bool(self.open[i, j].all())


def pull(pts: list, router: Router) -> list:
    """Keep only the corners a taut string would touch, where the ground between them is open."""
    out, i = [pts[0]], 0
    while i < len(pts) - 1:
        j = len(pts) - 1
        while j > i + 1 and not router.clear(pts[i], pts[j]):
            j -= 1
        out.append(pts[j])
        i = j
    return out


def constraint_masks(baseline, grid, tip_m: float, rotor_m: float, over=None, rows: list = (), cell_m: float = 0.0, points: list = (), wide_m: float = 0.0) -> tuple:
    """(cells a road keeps out of, cells a substation keeps out of, cells inside the project area, the names of the first). over: the
    project's own distances by category; rows: the entries of a restrictions register and the features of the baseline (keepout.of_baseline), of
    which those for roads and for a substation hold. cell_m, points: see keepout.shut. wide_m: half the width of the road."""
    from ..environment import baseline as bl  # noqa: PLC0415
    from ..environment import restrictions as restr  # noqa: PLC0415
    from ..environment.constraints import Feature, polygon_mask  # noqa: PLC0415
    import copy  # noqa: PLC0415
    road, anything = np.zeros(grid.shape, bool), np.zeros(grid.shape, bool)
    part = copy.copy(baseline)
    part.items = [i for i in baseline.items if i.category in ROUTE_KEEPS_OUT]
    named = []
    for label, mask in bl.siting_layers(part, grid, tip_m, rotor_m, over) if part.items else []:
        road |= mask
        named.append(label)
    for _, mask in bl.siting_layers(baseline, grid, tip_m, rotor_m, over) if baseline.items else []:
        anything |= mask
    if rows:
        size = restr.Turbine(tip_m, rotor_m, half={"roads": wide_m})
        road |= keepout.shut(rows, "roads", grid, size, cell_m, points)
        named += [restr.layer_label(r, size) for r in keepout.of(rows, "roads") if r.get("of") != keepout.BASELINE]          # those of the baseline stand there by their kind
        anything |= keepout.shut([r for r in rows if r.get("of") != keepout.BASELINE], "substation", grid, size)
    inside = np.zeros(grid.shape, bool)
    for rings in baseline.project_area:
        inside |= polygon_mask(grid, Feature("polygon", rings))
    return road, anything, inside, named


def central_spot(router: Router, points: list, allowed, clear_m: float) -> tuple | None:
    """The allowed cell from which the ways to all the points take the least effort together, clear_m or more from each of
    them: (x, y), or None when there is none. allowed: cells of the router, True where a substation may stand."""
    total = np.zeros(router.shape)
    for q in points:
        e = router.effort_from(q)
        total += np.where(np.isfinite(e), e, 1e7)            # a point closed off everywhere does not decide the place
    xx, yy = np.meshgrid(router.x, router.y)
    ok = allowed & router.open & (router.slope <= SUBSTATION_SLOPE_PCT)
    for px, py in points:
        ok &= np.hypot(xx - px, yy - py) >= clear_m
    if not ok.any():
        return None
    k = int(np.argmin(np.where(ok, total, np.inf)))
    return float(xx.ravel()[k]), float(yy.ravel()[k])


def _example(folder: Path) -> dict:
    """Four turbines on the corners of a 1 km square and a substation 2 km east of it, on flat ground."""
    folder.mkdir(parents=True, exist_ok=True)
    lat0, lon0, m = -5.0, 35.0, 1 / 110_574.0
    k = 1 / 110_899.0                                # degrees of longitude for a metre at this latitude, near enough
    t = folder / "turbines.csv"
    t.write_text("name,latitude,longitude\n" + "".join(f"T{i + 1:02d},{lat0 + dy * m:.7f},{lon0 + dx * k:.7f}\n"
                                                         for i, (dx, dy) in enumerate(((-500, -500), (500, -500), (500, 500), (-500, 500)))), encoding="utf-8")
    return {"turbines": str(t), "terrain": "flat", "connection_lat": lat0, "connection_lon": lon0 + 2500 * k}


def own_terrain(project, pts: list, what: str = "A turbine, the entrance of the roads or the connection point"):
    """The terrain a project already holds: nothing is downloaded. what: which of the points may lie outside it, for the message."""
    from .. import terrain  # noqa: PLC0415
    f = Path(str(project or "")) / "terrain" / "grid.npz"
    if not project or not f.is_file():
        raise ToolError("This project holds no terrain yet: run its wind map first, or choose the public heights.")
    grid = terrain.Grid.load(f)
    if not all(bool(grid.inside(*grid.to_xy(q["lat"], q["lon"]))) for q in pts):
        raise ToolError(f"{what} lies outside the project's terrain. Choose the public heights, or draw the wind map wider.")
    return grid


def run(a: dict, out: Path, log) -> dict:
    turbines = common.latlon_points(a["turbines"], "T", "turbines")
    if len(turbines) < 2:
        raise ToolError("At least two turbines are needed to measure anything between them.")
    conn = None
    if a.get("connection_lat") is not None and a.get("connection_lon") is not None:
        conn = {"name": "Connection point", "lat": float(a["connection_lat"]), "lon": float(a["connection_lon"])}
    elif (a.get("connection_lat") is None) != (a.get("connection_lon") is None):
        raise ToolError("Give both the latitude and the longitude of the connection point, or neither.")
    pts = turbines + ([conn] if conn else [])
    lat0, lon0 = common.centre_of(pts)
    half = common.span_km(pts, pts, lat0, lon0) + 1.0
    if half > 45:
        raise ToolError("The points spread over more than 80 km: are latitude and longitude the right way round?")
    central = a.get("substation") == "central"
    cell = float(a.get("cell_m") or ROUTE_RES_M)
    grid = own_terrain(a.get("project"), pts) if a["terrain"] == "project" else common.grid_for(lat0, lon0, half, 50.0 if half <= 12 else ROUTE_RES_M, a["terrain"], log=log)
    base = None
    if a.get("baseline"):
        from ..environment import baseline as bl  # noqa: PLC0415
        try:
            base = bl.read(a["baseline"])
        except bl.BaselineError as e:
            raise ToolError(str(e)) from None
        if not base.ok:
            raise ToolError("The baseline has errors: " + bl.first_errors(base))
    elif a.get("restrictions"):
        base = keepout.empty_base()
    P = common.locate(pts, grid)
    x, y = np.array([p["x"] for p in P[:len(turbines)]]), np.array([p["y"] for p in P[:len(turbines)]])
    rotor, tip = float(a.get("rotor_m") or 140.0), float(a.get("hub_m") or 100.0) + float(a.get("rotor_m") or 140.0) / 2
    over, held = keepout.kept_clear(a, base)
    held = held + (keepout.of_baseline(a["baseline"], base, over, tip, rotor) if a.get("baseline") else [])
    road_shut, no_station, area, kept_out = constraint_masks(base, grid, tip, rotor, over, held, cell or ROUTE_RES_M, list(zip(x, y))) if base else (None, None, None, [])
    router = Router(grid, float(a["max_slope_pct"]), road_shut, cell) if a["terrain"] != "flat" or central or base else None
    names, spot = [t["name"] for t in turbines], None
    if central:
        spots = np.ones(router.shape, bool)
        if base:
            spots = ((area if base.project_area else True) & ~no_station)[::router.step, ::router.step]
        spot = central_spot(router, list(zip(x, y)), spots, 1.1 * tip)
        if spot is None:
            raise ToolError(f"No spot was found for a substation: open ground up to {SUBSTATION_SLOPE_PCT:g} % steep"
                            + (", inside the project area and outside every buffer," if base else "") + f" at least {1.1 * tip:.0f} m from every turbine.")
        x, y, names = np.append(x, spot[0]), np.append(y, spot[1]), names + ["Substation"]
        hub = len(turbines)
        points = list(zip(x, y))
        effort = np.array([[e[router.node(*q) // router.shape[1], router.node(*q) % router.shape[1]] for q in points]
                           for e in (router.effort_from(q) for q in points)])
        edges = tree_over(effort, root=hub)
    else:
        hub = int(np.argmin(np.hypot(x - P[-1]["x"], y - P[-1]["y"]))) if conn else 0      # the turbine the export line starts from
        edges = tree_edges(x, y, root=hub)
    rows, lines, blocked = [], [], []

    def measure(kind, p, q, name_p, name_q):
        straight = float(np.hypot(q[0] - p[0], q[1] - p[1]))
        routed, path = (straight, [p, q]) if router is None else router.path(p, q)
        if routed is None:
            blocked.append(f"{name_p} to {name_q}")
            routed, path = straight, [p, q]
        routed = max(routed, straight)
        rows.append([kind, name_p, name_q, round(straight), round(routed), round(100 * (routed / straight - 1), 1) if straight else 0.0])
        lines.append((kind, path))
        return straight, routed

    tot = {"between": [0.0, 0.0], "export": [0.0, 0.0]}
    for i, j in edges:
        s, r = measure("Road and cable" if central else "Between turbines", (x[i], y[i]), (x[j], y[j]), names[i], names[j])
        tot["between"][0] += s
        tot["between"][1] += r
    if conn:
        s, r = measure("To the connection point", (x[hub], y[hub]), (P[-1]["x"], P[-1]["y"]), names[hub], "Connection point")
        tot["export"] = [s, r]
    common.write_csv(out / "lengths.csv", ["part", "from", "to", "straight_m", "routed_m", "longer_pct"], rows)
    feats = []
    for kind, path in lines:
        ll = [grid.to_latlon(px, py) for px, py in path]
        feats.append({"type": "Feature", "properties": {"part": kind}, "geometry": {"type": "LineString", "coordinates": [[float(lo), float(la)] for la, lo in ll]}})
    station = None
    if spot:
        la, lo = grid.to_latlon(*spot)
        station = {"lat": float(la), "lon": float(lo), "slope_pct": round(float(grid.slope_at(*spot)), 1)}
        feats.append({"type": "Feature", "properties": {"part": "Substation"}, "geometry": {"type": "Point", "coordinates": [float(lo), float(la)]}})
    import json  # noqa: PLC0415
    (out / "routes.geojson").write_text(json.dumps({"type": "FeatureCollection", "features": feats}), encoding="utf-8")
    b, e = tot["between"], tot["export"]
    cautions = []
    if a["terrain"] == "flat":
        cautions.append("No terrain heights were used: the routed lengths equal the straight ones. Choose terrain heights to route round steep ground.")
    if blocked:
        cautions.append("No way was found on ground under the slope limit for: " + "; ".join(blocked) + ". Their straight length is shown; expect more.")
    if held:
        from ..environment.restrictions import Turbine  # noqa: PLC0415
        cautions += keepout.still_met(held, "roads", [(k, p) for k, p in lines], grid, Turbine(tip, rotor))
    if central:
        cautions.append("The substation is the spot with the easiest ways to all the turbines. The grid company, a soil survey and the land agreements decide where it can stand.")
    between = "From the substation to every turbine" if central else "Between turbines"
    return {
        "headline": (f"{b[1] / 1000:.1f} km of road and cable link the {len(turbines)} turbines to a central substation, as routed ({b[0] / 1000:.1f} km straight)"
                     if central else f"{b[1] / 1000:.1f} km of cable and road between the {len(turbines)} turbines as routed ({b[0] / 1000:.1f} km straight)")
                    + (f", and {e[1] / 1000:.1f} km to the connection point ({e[0] / 1000:.1f} km straight)." if conn else "."),
        "tiles": [{"k": f"{between}, straight", "v": f"{b[0] / 1000:.2f} km", "s": "the shortest tree linking them"},
                  {"k": f"{between}, routed", "v": f"{b[1] / 1000:.2f} km", "s": f"{100 * (b[1] / b[0] - 1) if b[0] else 0:+.0f} % over the ground"},
                  {"k": "To the connection, straight", "v": f"{e[0] / 1000:.2f} km" if conn else "not given", "s": f"from {names[hub]}" if conn else ""},
                  {"k": "To the connection, routed", "v": f"{e[1] / 1000:.2f} km" if conn else "not given", "s": ""}]
                 + ([{"k": "Central substation", "v": f"{station['lat']:.5f}, {station['lon']:.5f}", "s": f"on ground {station['slope_pct']:g} % steep"}] if station else []),
        "tables": [{"title": "Every stretch", "head": ["Part", "From", "To", "Straight, m", "Routed, m", "Longer by, %"], "rows": rows,
                    "note": "Straight: as the crow flies. Routed: the easiest way over the ground on "
                            f"{router.res if router else cell:g} m cells, steeper ground costing more and ground over {float(a['max_slope_pct']):g} % closed. "
                            + ("Kept out of: " + "; ".join(kept_out) + ". " if kept_out else "") + "Neither is a design: no land boundaries, crossings or soil."},
                   _assumption_table(a)],
        "cautions": cautions,
        "notes": ["The tree is the shortest that links every turbine; a real collector system follows feeder ratings and roads.",
                  "Roads and cables are taken to share one route."],
        "files": [{"file": "lengths.csv", "what": "Every stretch, straight and routed"}, {"file": "routes.geojson", "what": "The routes, for a GIS program"}],
        "data": {"between_straight_m": b[0], "between_routed_m": b[1], "export_straight_m": e[0] if conn else None,
                 "export_routed_m": e[1] if conn else None, "edges": [[names[i], names[j]] for i, j in edges],
                 "blocked": blocked, "substation": station, "kept_out_of": kept_out},
        "models_used": [],
    }


register(Tool(
    "lengths", "Road, cable and grid line lengths", "Design",
    "The length of cables and roads between the turbines, or from a central substation to each of them, and of the line to the connection point: as the crow flies, and routed over the ground.",
    [Param("turbines", "Turbine positions", "file", required=True, help=f"One point per turbine: {common.POINT_FILES}."),
     Param("connection_lat", "Connection point, latitude", "number", low=-90, high=90),
     Param("connection_lon", "Connection point, longitude", "number", low=-180, high=180),
     Param("substation", "Substation", "choice", default="none", choices=("none", "central"), words={"none": "None", "central": "A central one"},
           help="A central one: the program finds the spot with the easiest ways to all the turbines, and links each of them to it."),
     Param("baseline", "Site baseline", "file",
           help="Optional: roads and cables keep out of nests, sacred sites, wetlands and the like, and the substation out of every buffer."),
     keepout.param("Roads and cables keep out of its areas without any works, and the substation too."),
     Param("terrain", "Terrain heights", "choice", default="srtm", choices=("srtm", "project", "flat"), words=common.heights("srtm", "project", "flat"),
           help=f"With heights the routes go round steep ground; on flat ground there are straight lengths only. {common.HEIGHTS_KEPT} The other two work offline."),
     Param("max_slope_pct", "Steepest ground a road may cross", "number", default=20.0, unit="%", low=3, high=60, advanced=True),
     Param("cell_m", "Cells the ground is walked on", "number", default=ROUTE_RES_M, unit="m", low=25, high=200, advanced=True),
     Param("project", "Project folder", "folder", advanced=True, help="Only for the terrain of a project."),
     Param("hub_m", "Hub height", "number", default=100.0, unit="m", low=20, high=250, advanced=True),
     Param("rotor_m", "Rotor diameter", "number", default=140.0, unit="m", low=10, high=300, advanced=True)],
    run, gives="Straight and routed lengths for every stretch, with totals, and the routes as a GIS file.", label="Experimental", example=_example))
