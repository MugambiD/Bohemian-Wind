"""Pictures of a layout search: the land with who takes part, today's positions and the new ones; how the search got better."""
from __future__ import annotations

from pathlib import Path

import numpy as np


def layout_map(path, site, title: str, subtitle: str = "", land=None, take=None, today=None, new=None, lines=None, allowed=None) -> Path:
    """today, new: [(name, x, y)]. lines: roads as lists of (x, y). allowed: cells where a turbine may stand."""
    from .. import maps  # noqa: PLC0415
    from matplotlib.lines import Line2D  # noqa: PLC0415
    from matplotlib.patches import Patch  # noqa: PLC0415
    g = site.grid
    fig, ax, t = maps._figure(g, "light", title, subtitle)      # noqa: SLF001  (one look for every map of the program)
    ax.imshow(maps.hillshade(g), origin="lower", extent=maps._extent(g), cmap="gray", vmin=-0.6, vmax=1.15, alpha=0.55, zorder=1)      # noqa: SLF001
    handles = []
    if allowed is not None:
        veil = np.zeros(allowed.shape + (4,))
        veil[..., :3] = (0.06, 0.51, 0.48)
        veil[..., 3] = np.where(allowed, 0.22, 0.0)
        ax.imshow(veil, origin="lower", extent=maps._extent(g), interpolation="nearest", zorder=2)      # noqa: SLF001
        handles.append(Patch(facecolor=(0.06, 0.51, 0.48, 0.30), edgecolor="none", label="A turbine may stand here"))
    if land is not None:
        for i, parts in enumerate(land.shapes):
            on = take is None or bool(take[i])
            for rings in parts:
                r = np.vstack([rings[0], rings[0][:1]]) / 1000.0
                if not on:
                    ax.fill(r[:, 0], r[:, 1], facecolor="none", edgecolor=maps.STATUS["critical"], hatch="///", lw=0, alpha=0.45, zorder=3)
                ax.plot(r[:, 0], r[:, 1], color=t["ink2"] if on else maps.STATUS["critical"], lw=0.8 if on else 1.3, zorder=4)
            if len(land.parcels) <= 80:
                b = land.box[i]
                ax.annotate(land.parcels[i].id, ((b[0] + b[1]) / 2000.0, (b[2] + b[3]) / 2000.0), color=t["muted"], fontsize=6.5, ha="center", va="center", zorder=5)
        handles.append(Line2D([], [], color=t["ink2"], lw=0.8, label="Parcel taking part"))
        if take is not None and not np.all(take):
            handles.append(Patch(facecolor="none", edgecolor=maps.STATUS["critical"], hatch="///", label="Parcel not taking part"))
    for w in lines or []:
        w = np.asarray(w, dtype=float) / 1000.0
        ax.plot(w[:, 0], w[:, 1], color=t["built"], lw=1.4, zorder=6)
    if lines:
        handles.append(Line2D([], [], color=t["built"], lw=1.4, label="Road and cable, first sketch"))
    if today:
        ax.plot([q[1] / 1000 for q in today], [q[2] / 1000 for q in today], marker="o", ms=9, mfc="none", mec=t["muted"], mew=1.3, ls="none", zorder=7)
        handles.append(Line2D([], [], marker="o", ms=8, mfc="none", mec=t["muted"], mew=1.3, ls="none", label="Today"))
    if new:
        handles.append(maps._turbines(ax, t, [{"id": q[0], "x": q[1], "y": q[2]} for q in new]))      # noqa: SLF001
    handles.append(maps._mast(ax, t))      # noqa: SLF001
    pts = [(q[1], q[2]) for q in (today or []) + (new or [])]
    box = [min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts)] if pts else [g.x[0], g.x[-1], g.y[0], g.y[-1]]
    if allowed is not None and allowed.any():
        r, c = np.nonzero(allowed)
        box = [min(box[0], g.x[c].min()), max(box[1], g.x[c].max()), min(box[2], g.y[r].min()), max(box[3], g.y[r].max())]
    half = max(box[1] - box[0], box[3] - box[2]) / 2000.0 + 0.6
    mx, my = (box[0] + box[1]) / 2000.0, (box[2] + box[3]) / 2000.0
    corner = {"upper left": (-1, 1), "upper right": (1, 1), "lower left": (-1, -1), "lower right": (1, -1)}      # the one that hides the fewest turbines
    hides = {k: sum(1 for x, y in pts if (x / 1000.0 - mx) * a > 0.30 * half and (y / 1000.0 - my) * b > 0.45 * half) for k, (a, b) in corner.items()}
    maps._legend(ax, t, handles, min(hides, key=hides.get))      # noqa: SLF001
    ax.set_xlim(mx - half, mx + half)
    ax.set_ylim(my - half, my + half)
    ax.set_aspect("equal")
    return maps._save(fig, path)      # noqa: SLF001


def curve(path, title: str, x_label: str, y_label: str, series: list, marks=None) -> Path:
    """series: [(label, xs, ys)]; marks: [(x, text)]."""
    from .. import maps  # noqa: PLC0415
    import matplotlib.pyplot as plt  # noqa: PLC0415
    t = maps.THEMES["light"]
    plt.rcParams.update({"font.family": maps._font(), "font.size": 9})      # noqa: SLF001
    fig, ax = plt.subplots(figsize=(8.0, 4.4), dpi=150, facecolor=t["plane"])
    colours = [t["wind"][5], t["mast"], t["home"], t["muted"], "#7A5BA6", "#8A6D3B"]
    for i, (label, xs, ys) in enumerate(series):
        ax.plot(xs, ys, color=colours[i % len(colours)], lw=1.8, marker="o" if len(xs) <= 40 else None, ms=4, label=label)
    for x, text in marks or []:
        ax.axvline(x, color=t["muted"], lw=1.0, ls="--")
        ax.annotate(text, (x, ax.get_ylim()[1]), xytext=(4, -10), textcoords="offset points", fontsize=8, color=t["ink2"])
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.grid(True, axis="y", color=t["line"], lw=0.6)
    ax.set_title(title, loc="left", color=t["ink"], fontsize=11, fontweight="bold")
    ax.set_xlabel(x_label, color=t["ink2"])
    ax.set_ylabel(y_label, color=t["ink2"])
    if len(series) > 1:
        ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    return maps._save(fig, path)      # noqa: SLF001
