"""The map of a baseline assessment as a picture, for the Word record and for a run on its own: the project area with the no-build
area, the no-turbine area and the land left, the features that rule it out, the stated distances and the turbines."""
from __future__ import annotations

import numpy as np

from ..notices import MAP_FOOT
from . import baseline as bl
from .baseline_study import Land

INK, GREY = "#1a1a1a", "#5b6470"
EDGE, FOOT_PT = 0.02, 5.8
LEFT, NO_TURBINE, NO_BUILD = "#a9d8c9", "#f0d3a6", "#c98b7c"
FAMILY = {"People": "#1f5fbf", "Structures": "#5b4bb3", "Roads and lines": "#5b4636", "Water": "#1779b5", "Nature and land": "#2f7d4f", "Other": "#6b7280"}
LINE = {"highway": (2.4, "-"), "main_road": (1.9, "-"), "minor_road": (1.4, "-"), "track": (0.9, "--"), "railway": (1.8, ":"), "transmission_line": (1.5, "-."), "distribution_line": (1.1, "-."),
        "river": (1.8, "-"), "stream": (1.2, "-"), "drainage": (0.8, "--")}
MARK = {"house": "o", "building_unknown": "o", "school": "p", "health": "P", "worship": "h", "lodge": "D", "tower": "^", "substation": "s", "heritage": "d", "biodiversity": "*", "airfield": "X", "viewpoint": "v"}


def draw(path, b: bl.Baseline, land: Land, a: dict, title: str, subtitle: str = "", turbines: list | None = None, stated: list | None = None, credit: str = "", dpi: int = 150, entries_: list | None = None, withheld: list | None = None):
    """Write the picture (PNG). Drawn to the project area and a little round it: what lies beyond is cut at the frame, not left out.
    withheld: the areas shown without their reason, [{"code", "polygons", "state"}], each with its code beside it."""
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    from matplotlib.colors import ListedColormap  # noqa: PLC0415
    from matplotlib.lines import Line2D  # noqa: PLC0415
    from matplotlib.patches import Patch  # noqa: PLC0415
    g = land.grid
    x0, x1, y0, y1 = (float(v) for v in (g.x[0], g.x[-1], g.y[0], g.y[-1]))
    pad = 0.09 * max(x1 - x0, y1 - y0)
    w, h = x1 - x0 + 2 * pad, y1 - y0 + 2 * pad
    wide = 8.2
    fig = plt.figure(figsize=(wide, min(max(wide * h / w * 0.80 + 1.9, 5.4), 10.6)), dpi=dpi)
    ax = fig.add_axes([0.075, 0.185, 0.90, 0.725])
    show = np.full(g.shape, np.nan)
    show[land.inside] = 0
    show[land.inside & (land.no_turbine | land.edge)] = 1
    show[land.inside & land.no_build] = 2
    k = lambda v: np.asarray(v, dtype=float) / 1000.0      # noqa: E731
    half = g.res / 2.0
    ax.imshow(show, origin="lower", extent=[k(x0 - half), k(x1 + half), k(y0 - half), k(y1 + half)], cmap=ListedColormap([LEFT, NO_TURBINE, NO_BUILD]), vmin=0, vmax=2, interpolation="nearest", zorder=1)

    def xy(ring):
        x, y = g.to_xy(np.array([p[0] for p in ring], dtype=float), np.array([p[1] for p in ring], dtype=float))
        return k(x), k(y)
    used: dict = {}
    order = {"polygon": 0, "line": 1, "point": 2}
    many = sum(1 for i in b.items if i.kind == "point") > 400
    for it in sorted(b.items, key=lambda i: order[i.kind]):
        c = bl.BY_KEY[it.category]
        colour = FAMILY.get(c.group, GREY)
        if it.kind == "polygon":
            for ring in it.coords:
                ax.plot(*xy(ring), color=colour, lw=1.0, zorder=3)
        elif it.kind == "line":
            lw, ls = LINE.get(it.category, (1.0, "-"))
            ax.plot(*xy(it.coords), color=colour, lw=lw, ls=ls, zorder=3)
        else:
            unknown = it.category == "building_unknown"
            home = unknown or it.category == "house"
            ax.plot(*xy(it.coords), marker=MARK.get(it.category, "s"), ms=(2.0 if many else 3.2) if home else 5.6, mfc="white" if unknown else colour, mec=colour, mew=0.7, ls="", zorder=4)
        used.setdefault(c.key, (c, it.kind))
    for p in b.project_area:
        for ring in p:
            ax.plot(*xy(ring), color=INK, lw=2.0, zorder=5)
    from . import desk_baseline as dk  # noqa: PLC0415
    for p in b.study_area if b.study_area and not b.study_made else bl._study_hull(b):      # noqa: SLF001
        ax.plot(*xy(p[0]), color=INK, lw=0.9, ls=(0, (6, 4)), zorder=5)
    kept = {s["id"]: next((q["kept"] for q in s["layouts"] if q["now"]), None) for s in a.get("stated") or []}
    for s in stated or []:
        if s["kind"] == "point":
            origin = bl.Baseline(path=b.path, origin=tuple(s["coords"][0]))
            rings = [dk._round(origin, *s["coords"][0], float(s["distance_m"]), 120)[0]]      # noqa: SLF001
        else:
            tmp = bl.Baseline(path=b.path, origin=b.origin, items=[bl.Item("stated", "", s["kind"], s["coords"], "other", s["id"], buffer_file=float(s["distance_m"]))])
            rings = [q[0] for q in bl.area_polygons(tmp, None, 0.0, 0.0, res=max(10.0, float(s["distance_m"]) / 100.0))]
        for ring in rings:
            ax.plot(*xy(ring), color="#b3261e" if kept.get(s["id"]) is False else "#8a1f7a", lw=2.0 if kept.get(s["id"]) is False else 1.5, ls=(0, (7, 4)), zorder=6)
    ways = {"kept": {"color": "#8a1f7a", "lw": 1.5}, "not kept": {"color": "#b3261e", "lw": 2.0}, "open": {"color": "#8a1f7a", "lw": 1.3, "ls": ":"}}      # the other entries of the register
    for e in entries_ or []:
        for kind, c in e["shapes"]:
            if kind == "point":
                ax.plot(*xy(c), marker="D", ms=5.5, mfc="none", mec=ways[e["state"]]["color"], mew=1.2, ls="", zorder=6)
            for ring in c if kind == "polygon" else [c] if kind == "line" else []:
                ax.plot(*xy(ring), **ways[e["state"]], zorder=6)
    grey = {"color": INK, "lw": 1.6}
    codes, names = [], []
    for q in withheld or []:                                               # an area without its reason: its outline and its code, so that the reader can find it
        look = ways["not kept"] if q["state"] == "not kept" else grey
        for poly in q["polygons"]:
            for ring in poly:
                ax.plot(*xy(ring), **look, zorder=6)
        x, y = xy(max((poly[0] for poly in q["polygons"]), key=len))
        codes.append((ax.annotate(q["code"], (x.max(), (y.min() + y.max()) / 2), xytext=(4, 0), textcoords="offset points", ha="left", va="center", fontsize=7.6, fontweight="bold", color=look["color"], zorder=9,
                                  path_effects=_edge(), annotation_clip=True), x, y))
    for t in turbines or []:
        x, y = xy([(t["lat"], t["lon"])])
        ax.plot(x, y, marker="o", ms=8.5, mfc="#0F2742", mec="white", mew=1.0, ls="", zorder=7)
        names.append(ax.annotate(str(t["id"]), (x[0], y[0]), xytext=(0, 7), textcoords="offset points", ha="center", fontsize=6.4, color=INK, zorder=8, path_effects=_edge()))
    ax.set_xlim(k(x0 - pad), k(x1 + pad))
    ax.set_ylim(k(y0 - pad), k(y1 + pad))
    ax.set_aspect("equal")
    ax.tick_params(labelsize=7.5, colors=GREY)
    ax.set_xlabel("km east", fontsize=8, color=GREY)
    ax.set_ylabel("km north", fontsize=8, color=GREY)
    for s in ax.spines.values():
        s.set_color("#c8ccd1")
    ax.annotate("N", xy=(0.965, 0.965), xytext=(0.965, 0.90), xycoords="axes fraction", textcoords="axes fraction", ha="center", va="center", fontsize=9, fontweight="bold",
                arrowprops={"arrowstyle": "-|>", "color": INK, "lw": 1.4}, color=INK, zorder=9)
    entries = [Patch(fc=LEFT, ec="none", label=f"Land left ({a['left_km2']:.1f} km²" + (f"; {bl.unknown_text(a['not_known']['n'])}" if (a.get("not_known") or {}).get("n") else "") + ")"), Patch(fc=NO_TURBINE, ec="none", label=f"No-turbine area ({a['no_turbine_km2']:.1f} km²)"),
               Patch(fc=NO_BUILD, ec="none", label=f"No-build area ({a['no_build_km2']:.1f} km²)"), Line2D([], [], color=INK, lw=2.0, label="Project area"),
               Line2D([], [], color=INK, lw=0.9, ls=(0, (6, 4)), label="Study area")]
    if turbines:
        entries.append(Line2D([], [], marker="o", ms=7, mfc="#0F2742", mec="white", ls="", label="Turbine, present layout"))
    if any(v is not False for v in kept.values()):
        entries.append(Line2D([], [], color="#8a1f7a", lw=1.5, ls=(0, (7, 4)), label="Stated distance"))
    if any(v is False for v in kept.values()):
        entries.append(Line2D([], [], color="#b3261e", lw=2.0, ls=(0, (7, 4)), label="Stated distance, not kept"))
    for state, words in (("kept", "Restriction"), ("not kept", "Restriction, not kept"), ("open", "Restriction without land")):
        if any(e["state"] == state for e in entries_ or []):
            entries.append(Line2D([], [], **ways[state], label=words))
    for bad, words in ((False, "Restricted area, reason withheld"), (True, "Restricted area, reason withheld, not kept")):
        if any((q["state"] == "not kept") == bad for q in withheld or []):
            entries.append(Line2D([], [], **(ways["not kept"] if bad else grey), label=words))
    room = 20 - len(entries)
    top = sorted(used.values(), key=lambda q: -next((r["takes_km2"] for r in a["categories"] if r["key"] == q[0].key), 0.0))
    for c, kind in top[:room]:
        colour = FAMILY.get(c.group, GREY)
        if kind == "polygon":
            entries.append(Line2D([], [], color=colour, lw=1.0, marker="s", mfc="none", ms=6, ls="", label=c.label))
        elif kind == "line":
            lw, ls = LINE.get(c.key, (1.0, "-"))
            entries.append(Line2D([], [], color=colour, lw=lw, ls=ls, label=c.label))
        else:
            entries.append(Line2D([], [], marker=MARK.get(c.key, "s"), ms=4 if c.key in ("house", "building_unknown") else 5.6, mfc="white" if c.key == "building_unknown" else colour, mec=colour, ls="", label=c.label))
    # the lines at the foot are broken where the page ends, and the legend and the map stand above them
    foot = [(line, INK) for line in _lines(fig, (a.get("withheld") or {}).get("text") or "", FOOT_PT)] + [(line, GREY) for line in _lines(fig, MAP_FOOT + (" " + credit if credit else ""), FOOT_PT)]
    step = FOOT_PT * 1.35 / 72.0 / fig.get_figheight()
    for i, (line, colour) in enumerate(reversed(foot)):
        fig.text(EDGE, 0.010 + i * step, line, fontsize=FOOT_PT, color=colour)
    up = max(0.0, 0.010 + len(foot) * step + 0.004 - 0.028)
    ax.set_position([0.075, 0.185 + up, 0.90, 0.725 - up])
    fig.legend(handles=entries, loc="lower left", bbox_to_anchor=(0.02, 0.028 + up), ncol=4, fontsize=6.6, frameon=False, handlelength=1.9, columnspacing=1.3, labelspacing=0.5)
    fig.text(0.02, 0.972, title, fontsize=12.5, fontweight="bold", color=INK, va="top")
    if subtitle:
        fig.text(0.02, 0.940, subtitle, fontsize=8.4, color=GREY, va="top")
    _clear_of_the_names(fig, ax, codes, names)
    fig.savefig(path, facecolor="white")
    plt.close(fig)
    return path


def _clear_of_the_names(fig, ax, codes: list, names: list) -> None:
    """The code of an area stands inside it where there is room, else beside it, and never on the name or the mark of a turbine."""
    if not codes:
        return
    fig.draw_without_rendering()
    r = fig.canvas.get_renderer()
    taken = [n.get_window_extent(r).expanded(1.1, 1.2) for n in names]
    taken += [type(b).from_extents(b.x0, b.y0 - 16 * fig.dpi / 72.0, b.x1, b.y1) for b in taken]              # the turbine under its name
    for text, x, y in codes:
        own = text.get_window_extent(r)
        (left, low), (right, high) = ax.transData.transform([(x.min(), y.min()), (x.max(), y.max())])
        mx, my, gap = (x.min() + x.max()) / 2, (y.min() + y.max()) / 2, 4
        inside = [((mx, my), (0, 0), "center", "center")] if right - left > 1.6 * own.width and high - low > 1.8 * own.height else []
        for at, off, ha, va in (*inside, ((x.max(), my), (gap, 0), "left", "center"), ((x.min(), my), (-gap, 0), "right", "center"), ((mx, y.min()), (0, -gap), "center", "top"), ((mx, y.max()), (0, gap), "center", "bottom")):
            text.xy, text.xyann = at, off
            text.set_ha(ha)
            text.set_va(va)
            box = text.get_window_extent(r)
            if not any(box.overlaps(t) for t in taken) and ax.get_window_extent(r).contains(*box.min) and ax.get_window_extent(r).contains(*box.max):
                break
        else:                                                              # no place is free: beside it on the right, as it was
            text.xy, text.xyann = (x.max(), my), (gap, 0)
            text.set_ha("left")
            text.set_va("center")
        taken.append(text.get_window_extent(r))


def _lines(fig, text: str, points: float) -> list:
    """The text in lines that fit between the two edges of the page, measured as they are drawn."""
    out: list = []
    probe, pen = fig.text(0, 0, "", fontsize=points), fig.canvas.get_renderer()
    for word in text.split():
        probe.set_text(f"{out[-1]} {word}" if out else word)
        if out and probe.get_window_extent(pen).width <= (1.0 - 2 * EDGE) * fig.bbox.width:
            out[-1] += f" {word}"
        else:
            out.append(word)
    probe.remove()
    return out


def _edge() -> list:
    from matplotlib import patheffects  # noqa: PLC0415
    return [patheffects.withStroke(linewidth=2.2, foreground="white")]
