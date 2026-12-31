"""What a restrictions register and a site baseline close to a road, a cable or a substation, for the tools that lay them out."""
from __future__ import annotations

from pathlib import Path

import numpy as np

from . import Param, ToolError

HELP = "Optional: the register file of a project. "


def param(what: str) -> Param:
    return Param("restrictions", "Restrictions register", "file", advanced=True, help=HELP + what)


def empty_base():
    from ..environment import baseline as bl  # noqa: PLC0415
    return bl.Baseline(path=Path("none"), project_area=[])


def kept_clear(a: dict, base=None) -> tuple:
    """(what the project keeps of the starting distances of format 1, the entries of a restrictions register) for a tool."""
    from .. import register as reg  # noqa: PLC0415
    from ..environment import baseline as bl  # noqa: PLC0415
    from ..environment import restrictions as restr  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    over, rows = None, []
    try:
        if a.get("project"):
            mine = Project.open(a["project"]).distances()
            over = bl.Distances({}, mine.start, mine.open)
        if a.get("restrictions"):
            rows = restr.now(reg.load_file(a["restrictions"])["records"], base)
            home = Path(a["restrictions"]).resolve().parents[1]
            if (home / "project.json").is_file():                 # an entry is at least as confidential as the feature it belongs to
                from .. import confidential  # noqa: PLC0415
                p = Project.open(home)
                ways = confidential.ways(p, p.baseline(), rows)[1]
                rows = [{**r, "confidential": ways.get(r["id"], r["confidential"])} for r in rows]
    except ProjectError as e:
        raise ToolError(str(e)) from None
    return over, rows


def of_baseline(path, b, over, tip_m: float, rotor_m: float) -> list:
    """The features of a site baseline (path: its file) that close ground to works, as entries like those of a register: so they are widened,
    weighed and held against the finished line in the same way. Each has the distance that the land rules give it."""
    from .. import confidential  # noqa: PLC0415
    from ..environment import baseline as bl  # noqa: PLC0415
    from ..environment import restrictions as restr  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    from .infrastructure import ROUTE_KEEPS_OUT  # noqa: PLC0415
    its = [(i, bl.buffer_of(i, over, tip_m, rotor_m)[0]) for i in b.items if i.category in ROUTE_KEEPS_OUT]
    its = [(i, d if i.kind == "polygon" else max(d, i.nobuild_m or 5.0)) for i, d in its if d > 0 or i.nobuild]
    if not its:
        return []
    marked, home = {}, Path(path).resolve().parents[1]
    if (home / "project.json").is_file():
        try:
            marked = confidential.ways(Project.open(home), b, [])[0]
        except ProjectError as e:
            raise ToolError(str(e)) from None
    middle = bl.middle(b)
    return [{**restr.empty(), "id": i.id, "name": bl.said(i.name, bl.BY_KEY[i.category].label, bl.whereabouts(b, i, middle)), "limit": "no_works", "form": "distance" if d > 0 else "outline", "value": d or None,
             "from": "works", "to": "nearest", "applies": [restr.ALL_WORKS], "shapes": [{"kind": i.kind, "coords": i.coords, "feature": i.id}], "confidential": marked.get(i.id, ""), "of": BASELINE} for i, d in its]


def of_the_project(folder) -> list:
    """The features of the baseline of a project that close ground to works, for a tool that names them and does not go round them."""
    from ..environment import baseline as bl  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(folder)
        b, mine = p.baseline(), p.distances()
    except (ProjectError, bl.BaselineError):
        return []
    return of_baseline(b.path, b, bl.Distances({}, mine.start, mine.open), 170.0, 140.0) if b is not None and b.ok else []


BASELINE = "baseline"
QUIET = "A confidential feature of the site baseline"


def of(rows: list, kind: str) -> list:
    """The entries that hold for this kind of works by where it lies. A height limit says nothing about a road."""
    from ..environment import restrictions as restr  # noqa: PLC0415
    return [r for r in rows if r["limit"] != "height" and r["form"] not in ("surface", "volume") and restr.kept_by_layout(r, kind)]


def shut(rows: list, kind: str, grid, T, cell_m: float = 0.0, points: list = ()) -> np.ndarray:
    """The cells of the grid closed to this kind of works. cell_m: the cells its way is searched on. A way is drawn between the middles of
    cells, so the ground within most of a cell of a restriction is closed too, except beside the points the way has to reach."""
    from ..environment import restrictions as restr  # noqa: PLC0415
    exact, near = np.zeros(grid.shape, bool), np.zeros(grid.shape, bool)
    more = 0.75 * cell_m + 0.75 * grid.res
    for r in of(rows, kind):
        exact |= restr.cells(r, grid, T, None, None, kind)[0]
        if cell_m > 0:
            wider = {**r, "form": "corridor" if r["form"] == "corridor" else "distance", "formula": "", "value": restr.distance_m(r, T) + more, "from": "works"}
            near |= restr.cells(wider, grid, T, None, None, kind)[0]
    for x, y in points if near.any() else ():
        (i, j), w = grid.index(x, y), int(np.ceil(2.0 * cell_m / grid.res))
        near[max(0, int(i) - w):int(i) + w + 1, max(0, int(j) - w):int(j) + w + 1] = False
    return exact | near


def still_met(rows: list, kind: str, lines: list, grid, T) -> list:
    """One sentence for every restriction that a drawn line runs through all the same. lines: [(name, points in metres)]."""
    from ..environment import restrictions as restr  # noqa: PLC0415
    from ..works_held import along, inside_m  # noqa: PLC0415
    out, drawn = [], [(name, along(np.asarray(p, dtype=float))) for name, p in lines]
    if not drawn:
        return out
    ends = np.vstack([p[:, :2] for _, p in drawn])
    low, high = ends.min(axis=0), ends.max(axis=0)
    for r in of(rows, kind):
        corners = np.vstack([np.column_stack(grid.to_xy(*np.array([q for ring in (s["coords"] if s["kind"] == "polygon" else [s["coords"]]) for q in ring], dtype=float).T)) for s in r["shapes"]])
        far = restr.reach_m(r, T, kind)
        if (corners.min(axis=0) - far > high).any() or (corners.max(axis=0) + far < low).any():
            continue                                                        # a baseline can hold thousands of features: only those beside the lines are measured
        named = [(name, m) for name, p in drawn if (m := inside_m(r, p, kind, grid.to_xy, T)) is not None]
        if named and r.get("of") == BASELINE:
            what = QUIET if r["confidential"] else f"{r['name'][:1].upper()}{r['name'][1:]} ({r['id']})"
            out.append(what + (f" is to be kept clear by {r['value']:,.0f} m, and is not: " if r["value"] else " is to be left alone, and is not: ")
                       + ", ".join(f"{n} runs {m:,.0f} m {'nearer than that' if r['value'] else 'through it'}" if m else f"{n} stands {'nearer than that' if r['value'] else 'in it'}" for n, m in named[:5])
                       + (f" and {len(named) - 5} more" if len(named) > 5 else "") + ".")
        elif named:
            out.append((restr.QUIET if r["confidential"] else f"{r['name']} ({r['id']})") + " is not kept: " + ", ".join(f"{n} runs {m:,.0f} m through it" if m else f"{n} stands in it" for n, m in named[:5]) + (f" and {len(named) - 5} more" if len(named) > 5 else "") + ".")
    return out


class Round:
    """Cables in straight lines that go round what a register closes to them. length, path and trench as electrical.collector.Along has them."""

    def __init__(self, xy: np.ndarray, rows: list, grid, T, kind: str = "cables"):
        from scipy.sparse.csgraph import dijkstra  # noqa: PLC0415
        from .. import terrain  # noqa: PLC0415
        from ..works_held import along, inside_m  # noqa: PLC0415
        from .infrastructure import Router, pull  # noqa: PLC0415
        self.xy, n = np.asarray(xy, dtype=float), len(xy)
        d = self.xy[:, None, :] - self.xy[None, :, :]
        self.length, self.ways = np.hypot(d[..., 0], d[..., 1]), {}
        rows = of(rows, kind)
        half = float(np.abs(self.xy).max()) / 1000.0 + 1.0
        res = float(np.clip(np.ceil(half * 2000.0 / 400.0), 10.0, 60.0))
        fine = terrain.from_function(lambda x, y: 0.0 * x, grid.lat0, grid.lon0, half, res, source="flat")
        closed = shut(rows, kind, fine, T, res, list(self.xy)) if rows else np.zeros(fine.shape, bool)
        self.closed_off: list = []
        if not closed.any():
            return
        router = Router(fine, 1e9, closed, res)
        hit = {}
        for i in range(n):
            for j in range(i + 1, n):
                p, q = tuple(self.xy[i]), tuple(self.xy[j])
                if not router.clear(p, q) and any(inside_m(r, along(np.array([p, q])), kind, fine.to_xy, T) is not None for r in rows):
                    hit.setdefault(i, []).append(j)
        wide = router.shape[1]
        for i, js in hit.items():
            s = router.node(*self.xy[i])
            dist, pred = dijkstra(router.cost, directed=False, indices=s, return_predecessors=True)
            for j in js:
                k = router.node(*self.xy[j])
                if not np.isfinite(dist[k]):
                    self.closed_off.append((i, j))
                    continue
                nodes = [k]
                while nodes[-1] != s:
                    nodes.append(int(pred[nodes[-1]]))
                pts = pull([(float(router.x[m % wide]), float(router.y[m // wide])) for m in nodes[::-1]], router)
                pts[0], pts[-1] = tuple(self.xy[i]), tuple(self.xy[j])
                self.ways[i, j] = np.array(pts)
                self.length[i, j] = self.length[j, i] = float(np.hypot(*np.diff(self.ways[i, j], axis=0).T).sum())

    def path(self, i: int, j: int) -> np.ndarray:
        if (i, j) in self.ways:
            return self.ways[i, j]
        return self.ways[j, i][::-1] if (j, i) in self.ways else np.array([self.xy[i], self.xy[j]])

    def trench(self, edges: list) -> float:
        return float(sum(self.length[i, j] for i, j in edges))
