"""Long-term methods and references side by side, tested on time they have not seen, with the reasons for the one recommended.

Nothing in a project is changed: its long-term correction stays the monthly index until its owner decides otherwise.

[COMPLIANCE] Developer-prepared screening estimates: not an accredited or bankable long-term correction, and not for financing decisions.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from .. import checked, longterm
from .. import models
from ..longterm import mcp, reference_check as rc, references, testing
from ..definitions import setting
from . import Param, Tool, ToolError, common, register
from .. import tables

FILES = ("reference_1", "reference_2", "reference_3")
LONG_YEARS = 20
AUTO = "recommended"


def _example(folder: Path) -> dict:
    """An invented mast (thirteen months, every ten minutes) and two invented references of eleven years. The first sees the mast's
    weather well; the second sees it less well and steps up by 8 % half-way."""
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(26)
    last = date.today().year - 1
    t = pd.date_range(f"{last - 10}-01-01", f"{last + 1}-01-01", freq="h", inclusive="left")
    memory = lambda phi: pd.Series(rng.standard_normal(len(t))).ewm(alpha=1 - phi, adjust=False).mean().to_numpy() * np.sqrt(1 - phi ** 2) / (1 - phi)  # noqa: E731
    weather, day, hour = memory(0.97), t.dayofyear.to_numpy(), t.hour.to_numpy()
    luck = {y: v for y, v in zip(range(last - 10, last + 1), rng.normal(0, 0.18, 11))}
    luck[last] = 0.45                                                                       # the measured year is a windy one
    true = 6.4 + 1.1 * np.sin(2 * np.pi * (day - 40) / 365) + 0.5 * np.sin(2 * np.pi * hour / 24) + 2.0 * weather + np.array([luck[y] for y in t.year])
    turn = (70 + 55 * memory(0.985)) % 360
    first = np.maximum(0.1, 0.4 + 0.88 * true + 0.7 * memory(0.8))
    second = np.maximum(0.1, 1.0 + 0.72 * true + 1.6 * memory(0.9)) * np.where(t.year >= last - 5, 1.08, 1.0)
    for name, v, d in (("Invented reanalysis A.csv", first, turn), ("Invented reanalysis B.csv", second, (turn + 8) % 360)):
        pd.DataFrame({"time": t.strftime("%Y-%m-%d %H:%M"), "wind_speed_100m": v.round(2), "wind_direction_100m": d.round(0)}).to_csv(folder / name, index=False)
    m = t >= pd.Timestamp(f"{last - 1}-12-01")
    ten = pd.date_range(t[m][0], t[-1] + pd.Timedelta(minutes=50), freq="10min")
    ws = np.maximum(0, np.repeat(true[m], 6) * 1.04 + rng.normal(0, 0.5, len(ten)))
    pd.DataFrame({"Timestamp": ten.strftime("%Y-%m-%d %H:%M"), "ws_80m": ws.round(2), "wd_78m": (np.repeat(turn[m], 6) + 12 + rng.normal(0, 6, len(ten))).round(0) % 360}).to_csv(folder / "timeseries_by_height.csv", index=False)
    return {"timeseries": str(folder / "timeseries_by_height.csv"), "reference_1": str(folder / "Invented reanalysis A.csv"), "reference_2": str(folder / "Invented reanalysis B.csv")}


# ---------- inputs ----------

def _mast_file(a: dict) -> tuple:
    """(time series file, site) from a file, a run folder or a project folder."""
    site = {}
    path = Path(a["timeseries"]) if a.get("timeseries") else None
    if a.get("project"):
        folder = Path(a["project"])
        if (folder / "project.json").is_file():
            from ..project import Project, ProjectError  # noqa: PLC0415
            try:
                p = Project.open(folder)
                s = p.site(need_position=False)
                site = {"lat": s.get("lat"), "lon": s.get("lon"), "elevation_m": s.get("elevation_m")}
                d = p.result("data") or {}
            except ProjectError as e:
                raise ToolError(str(e)) from e
            if path is None and d.get("run_dir"):
                path = checked.find(folder / d["run_dir"])
        else:
            path = path or checked.newest(folder)
        if path is None or not path.is_file():
            raise ToolError("No checked records were found in that folder. Run the mast data check first, or give its timeseries_by_height.csv.")
    if path is None:
        raise ToolError("Give the mast's time series (timeseries_by_height.csv from a mast data run), or the project or run folder that holds it.")
    clim = path.parent / "climate.json"
    if clim.is_file():
        s = json.loads(clim.read_text(encoding="utf-8")).get("site") or {}
        site = {k: site.get(k) if site.get(k) is not None else s.get(k) for k in ("lat", "lon", "elevation_m")}
    for k in ("lat", "lon", "elevation_m"):
        if a.get(k) is not None:
            site[k] = float(a[k])
    return path, site


def _mast_table(path: Path, height_m) -> tuple:
    """(speed, direction or None, height) of the mast's records, on the logger's own clock."""
    from ..energy import EnergyError, hourly  # noqa: PLC0415
    import re  # noqa: PLC0415
    df = checked.read(path)
    head = df.columns
    heights = sorted(float(m.group(1)) for c in head if (m := re.fullmatch(r"ws_([\d.]+)m", str(c))))
    if not heights:
        raise ToolError(f"{path.name} has no wind speed columns named like ws_80m. The mast data check writes timeseries_by_height.csv in that shape.")
    h = heights[-1] if height_m is None else min(heights, key=lambda z: abs(z - float(height_m)))
    if height_m is not None and abs(h - float(height_m)) > 0.6:
        raise ToolError(f"The mast has no wind speed at {float(height_m):g} m. Its heights are {', '.join(f'{z:g}' for z in heights)} m.")
    if path.name in hourly.TIMESERIES:
        try:
            ws, wd, _ = hourly._read_series(path.parent, h)                                 # noqa: SLF001 (the reader of the hourly output)
            return ws, wd, h
        except EnergyError as e:
            raise ToolError(str(e)) from e
    t = pd.DatetimeIndex(tables.times(df.index, path.name))
    ok = t.notna()
    vanes = {float(m.group(1)): c for c in head if (m := re.fullmatch(r"wd_([\d.]+)m", str(c)))}
    column = lambda c: pd.Series(pd.to_numeric(df[c], errors="coerce").to_numpy()[ok], t[ok])  # noqa: E731
    return column(f"ws_{h:g}m"), column(vanes[min(vanes, key=lambda z: abs(z - h))]) if vanes else None, h


def _thermometer(path: Path) -> pd.Series | None:
    """The mast's temperature, where the time series carries it: the sun's day tells the logger's clock better than the wind does."""
    df = checked.read(path)
    c = next(iter(checked.of_kind(df.columns, "T")), None)
    if c is None:
        return None
    t = pd.DatetimeIndex(tables.times(df.index, path.name))
    v = pd.Series(pd.to_numeric(df[c], errors="coerce").to_numpy()[t.notna()], t[t.notna()])
    return v if v.notna().sum() > 1000 else None


def _clock_seen(ws: pd.Series, air: pd.Series | None, refs: dict) -> dict | None:
    """Whether the mast's clock, as it was read, stays the same to the end (mcp.clock): from the thermometer where mast and reference both have one, else from the wind."""
    hourly = [r for r in refs.values() if r.step_h <= 1.0]
    for r in hourly:
        if air is not None and "t2m_c" in r.table and r.table["t2m_c"].notna().any():
            got = mcp.clock(air, r.table["t2m_c"])
            if got:
                return {**got, "from": "thermometer", "reference": r.name}
    seen = [{**g, "from": "wind", "reference": r.name} for r in hourly if (g := mcp.clock(ws, r.table["ws"]))]
    return max(seen, key=lambda g: g["r"]) if seen else None


def _references(a: dict, site: dict, ws: pd.Series, log) -> dict:
    near = (site["lat"], site["lon"]) if site.get("lat") is not None and site.get("lon") is not None else None
    out: dict = {}
    for k in FILES:
        if not a.get(k):
            continue
        try:
            r = references.read(a[k], near=near, height_m=a.get("reference_height_m"), column=a.get("reference_column"), utc_offset_h=a.get("reference_utc_offset_h"))
        except ValueError as e:
            raise ToolError(f"Reference file {Path(a[k]).name}: {e}.") from e
        name, i = r.name, 2
        while r.name in out:
            r.name, i = f"{name} ({i})", i + 1
        out[r.name] = r
    if a.get("download"):
        if near is None:
            raise ToolError("Give the latitude and longitude of the mast to download NASA POWER for its position.")
        last = date.today().year - 1
        try:
            r = references.fetch_power(*near, min(last - int(a["years"]) + 1, ws.index[0].year), max(last, ws.index[-1].year), Path.home() / ".bohemian-wind" / "references", log)
        except ValueError as e:
            raise ToolError(str(e)) from e
        out[r.name] = r
    if not out:
        raise ToolError("Give at least one reference file, or ask for NASA POWER to be downloaded. " + references.ERA5_HOW)
    return out


# ---------- pictures ----------

def _style():
    from .. import report  # noqa: PLC0415  (sets the program's chart style)
    return report.plt, report.PALETTE, report


def _plot_methods(path: Path, rows: list, names: list) -> None:
    plt, colours, st = _style()
    keys = [m for m in mcp.ordered() if any(r["method"] == m.key and not r["refused"] for r in rows)]
    colour = {n: colours[i] for i, n in enumerate(names)}
    fig, axes = plt.subplots(1, 2, figsize=(9.2, 0.42 * len(keys) + 1.5), sharey=True)
    for ax, what, title in zip(axes, ("mean_error_pct", "cube_error_pct"), ("Mean wind speed", "Mean cube (energy follows it)")):
        for i, m in enumerate(keys):
            for r in [r for r in rows if r["method"] == m.key and not r["refused"]]:
                n = len(r["references"])
                alone = r["method"] == "none"
                ax.plot(r[what], i, "D" if alone or n > 1 else "o", ms=8, color=st.INK2 if alone or n > 1 else colour[r["references"][0]], mec=st.SURFACE, mew=1.5, zorder=3)
        base = next((r[what] for r in rows if r["method"] == "none" and not r["refused"]), None)
        if base is not None:
            ax.axvline(base, color=st.MUTED, lw=1, ls=(0, (4, 3)), zorder=1)
        ax.set_title(title, loc="left")
        ax.set_xlabel("error on the parts left out, %")
        ax.set_xlim(left=0)
        ax.grid(axis="y", visible=False)
    axes[0].set_yticks(range(len(keys)), [m.title for m in keys])
    axes[0].invert_yaxis()
    marks = [plt.Line2D([], [], marker="o", ls="", ms=8, color=colour[n], label=n) for n in names]
    marks += [plt.Line2D([], [], marker="D", ls="", ms=7, color=st.INK2, label="no reference, or all together"), plt.Line2D([], [], color=st.MUTED, lw=1, ls=(0, (4, 3)), label="no correction")]
    fig.legend(handles=marks, loc="lower center", ncols=min(4, len(marks)), bbox_to_anchor=(0.5, -0.02))
    fig.tight_layout(rect=(0, 0.05, 1, 1))
    fig.savefig(path, dpi=130, bbox_inches="tight")
    plt.close(fig)


def _plot_months(path: Path, c: mcp.Hours, height: float) -> None:
    plt, colours, st = _style()
    fig, ax = plt.subplots(figsize=(9.2, 3.4))
    f = pd.DataFrame(np.column_stack([c.y, c.X]), index=c.t, columns=["mast", *c.names])
    m = pd.concat([rc.monthly_means(f[k], c.step_h) for k in f], axis=1).dropna()
    m = m.reindex(pd.period_range(m.index[0], m.index[-1], freq="M"))                       # a month without data is a gap, not a line
    x = m.index.to_timestamp()
    ax.plot(x, m["mast"], "-o", color=st.INK, ms=5, label=f"Mast at {height:g} m")
    for i, n in enumerate(c.names):
        ax.plot(x, m[n], "-o", color=colours[i], ms=5, label=n)
    ax.set_ylabel("monthly mean, m/s")
    ax.set_title("Mast and references, month by month, on the hours they share", loc="left")
    ax.set_ylim(bottom=0)
    ax.legend(ncols=min(4, len(c.names) + 1), loc="lower left")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def _plot_years(path: Path, monthly: dict, campaign: tuple) -> None:
    plt, colours, st = _style()
    fig, ax = plt.subplots(figsize=(9.2, 3.4))
    for i, (n, m) in enumerate(monthly.items()):
        y = rc.yearly_means(m)
        if len(y):
            ax.plot(y.index, 100 * (y / y.mean() - 1), "-o", color=colours[i], ms=5, label=n)
    ax.axhline(0, color=st.MUTED, lw=1)
    ax.axvspan(campaign[0], campaign[1], color=st.SEQ[1], zorder=0, label="measured")
    ax.xaxis.set_major_locator(plt.MaxNLocator(integer=True))
    ax.set_ylabel("yearly mean against its own mean, %")
    ax.set_title("The references' own years: does each hold still?", loc="left")
    ax.legend(ncols=4, loc="best")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# ---------- the run ----------

def _f(v, d=1) -> str:
    return "–" if v is None else f"{v:.{d}f}"


def _to_step(refs: dict, ws, wd) -> tuple:
    """Everything on the coarsest step among the references. Daily values of local days: the mast's days are cut the same way."""
    step = max(r.step_h for r in refs.values())
    if step > 24:
        raise ToolError("A reference with monthly values can only serve the monthly index of the project's Long-term correction. Give hourly or daily values.")
    day = next((r.day_offset_h for r in refs.values() if r.step_h == step), 0.0) if step == 24 else 0.0
    tables = {}
    for n, r in refs.items():
        same = abs(r.step_h - step) < 1e-6 and (step < 24 or r.day_offset_h == day)
        tables[n] = r.table[["ws", "wd"]] if same else mcp.average(r.table["ws"], r.table["wd"] if r.table["wd"].notna().any() else None, step, -day)
    try:
        return mcp.average(ws, wd, step, -day), tables, step
    except ValueError as e:
        raise ToolError(str(e)) from e


def run(a: dict, out: Path, log) -> dict:
    path, site = _mast_file(a)
    ws, wd, height = _mast_table(path, a.get("height_m"))
    refs = _references(a, site, ws, log)
    clock, changed, air = float(a["mast_utc_offset_h"] or 0.0), None, _thermometer(path)
    if a.get("clock_change"):
        try:
            changed = pd.Timestamp(str(a["clock_change"]))
        except ValueError as e:
            raise ToolError("The moment the clock was changed must be a date, or a date and a time: 2017-02-08 or 2017-02-08 10:30.") from e
        if a.get("clock_after_h") is None:
            raise ToolError("Give the clock after the change too: hours ahead of UTC.")
    after = None if changed is None else float(a["clock_after_h"])
    ws, wd, air = (mcp.on_utc(v, clock, changed, after) for v in (ws, wd, air))
    seen = _clock_seen(ws, air, refs)
    mast, tables, step = _to_step(refs, ws, wd)
    try:
        c = mcp.concurrent(mast, tables)
    except mcp.Refusal as e:
        raise ToolError(f"{e} The mast measured from {ws.index[0]:%Y-%m-%d} to {ws.index[-1]:%Y-%m-%d}; " + "; ".join(f"{n} runs from {t.index[0]:%Y-%m-%d} to {t.index[-1]:%Y-%m-%d}" for n, t in tables.items()) + ".") from e
    if c.days < mcp.MIN_DAYS:
        raise ToolError(f"Mast and references share {c.days} days. {mcp.MIN_DAYS} are needed before anything can be learned.")
    names = list(c.names)
    monthly = {n: rc.monthly_means(t["ws"], step) for n, t in tables.items()}
    lags = {n: mcp.lag(mast, t) for n, t in tables.items()} if step <= 6 else {}
    checks = {}
    for n in names:
        own = mcp.concurrent(mast, {n: tables[n]})
        checks[n] = rc.assess(own, n, monthly[n], lags.get(n), site, refs[n].site())
        log(f"{n}: {checks[n]['verdict']}")
    rejected = [n for n in names if checks[n]["verdict"] == rc.REJECTED]
    moved = {}
    if a["correct_lag"]:
        moved = {n: g["lag_h"] for n, g in lags.items() if g["lag_h"]}

    # tests on time left out
    whole_year = len(checks[names[0]]["calendar_months"]) == 12
    deciding = "weeks" if whole_year else "seasons"
    a["learned"] = bool(a["learned"]) or (a["method"] in mcp.METHODS and mcp.METHODS[a["method"]].learned)       # a learned method that is asked for by name is tested like the others
    tests = {d: testing.out_of_time(mast, tables, d, correct_lag=bool(a["correct_lag"]), learned=bool(a["learned"]), rejected=rejected, say=log) for d in ("weeks", "seasons", "years")}
    main = tests[deciding]
    if moved:
        tables = {n: mcp.shifted(t, moved.get(n, 0.0)) for n, t in tables.items()}
        c = mcp.concurrent(mast, tables)

    # the long-term mean by every way
    spans = {}
    for n in names:
        try:
            spans[n] = longterm.default_years(monthly[n], int(a["years"]))
        except longterm.ReferenceError_:
            spans[n] = (int(tables[n].index[0].year), int(tables[n].index[-1].year))
    y0, y1 = max(s[0] for s in spans.values()), min(s[1] for s in spans.values())
    if y1 < y0:
        raise ToolError("The references share no year: they cannot be compared over the same long-term years. Give references that overlap.")
    target = mcp.hours_of(tables, f"{y0}-01-01", f"{y1 + 1}-01-01")
    result = {}
    for r in main["rows"]:
        r["long_term"] = None
        if r["refused"]:
            continue
        use = tuple(r["references"])
        try:
            fitted = mcp.fit(r["method"], c.only(*use))
            p, d = fitted.predict(target.only(*use))
        except mcp.Refusal as e:
            r["refused"] = str(e)
            continue
        r["long_term"], r["info"] = testing.long_mean(target.t, p[0]), {k: v for k, v in fitted.info.items() if not callable(v)}
        result[(r["method"], r["reference"])] = (p[0], d[0])
    good = [n for n in names if n not in rejected]
    apart = {}
    for m in mcp.METHODS:
        v = [r["long_term"] for r in main["rows"] if r["method"] == m and r["long_term"] and r["reference"] in good]
        if len(v) > 1:
            apart[m] = 100.0 * (max(v) / min(v) - 1.0)
    ref_for = {n: monthly[n] for n in names}
    months = checks[names[0]]["months"]
    calendar = checks[names[0]]["calendar_months"]

    def budget(r) -> dict:
        use = tuple(r["references"])
        spread = None if mcp.METHODS[r["method"]].slow else testing.learning_spread(c.only(*use), r["method"], target.only(*use))
        key = (r["method"], r["reference"])
        share = {d: next((testing.unexplained(t, x) for x in t["rows"] if (x["method"], x["reference"]) == key), None) for d, t in tests.items() if d != "years"}
        return testing.uncertainty(r["method"], spread, share["weeks"], ref_for[(good or names)[0] if r["method"] == "none" else use[0]], months, calendar, apart.get(r["method"], apart.get("linear") if len(use) > 1 else None), share["seasons"])
    row_of = {(r["method"], r["reference"]): r for r in main["rows"] if not r["refused"]}
    first = testing.recommend(main, rejected)
    if first["method"] is None:                                       # a short record: a part held back for the test leaves too little to learn from
        why = next((r["refused"] for r in main["rows"] if r["refused"]), "")
        raise ToolError(f"Mast and references share {c.days} days. That is too few to test any way on time it has not seen" + (f": with a part of them held back, {why}" if why else "") + ". Come back with a longer record.")
    budgets = {}
    for key in dict.fromkeys([("none", "none"), (first["method"], first["reference"]), *[("monthly_index", n) for n in names]]):
        if key in row_of:
            log(f"Uncertainty: {mcp.METHODS[key[0]].title}")
            budgets[key] = budget(row_of[key])
    say = testing.recommend(main, rejected, budgets, all_seasons=whole_year)
    key = (say["method"], say["reference"])
    pick = row_of[key]
    title = lambda k: mcp.METHODS[k[0]].title + ("" if k[0] == "none" else f" with {k[1]}")  # noqa: E731

    # the series written
    chosen, why_series = key, "the way recommended"
    if a["method"] != AUTO:
        options = [r for r in main["rows"] if r["method"] == a["method"] and not r["refused"] and r["long_term"] and not set(r["references"] if r["method"] != "none" else ()) & set(rejected)]
        if not options:
            bad = next((r["refused"] for r in main["rows"] if r["method"] == a["method"] and r["refused"]), "its references are rejected, or it needs more of them")
            raise ToolError(f"No series can be written with '{mcp.METHODS[a['method']].title}': {bad}.")
        best = min(options, key=lambda r: r["mean_error_pct"])
        chosen, why_series = (best["method"], best["reference"]), "the way you asked for"
    measured = testing.long_mean(c.t, c.y)
    series = pd.DataFrame({"time_utc": target.t.strftime("%Y-%m-%d %H:%M"), "wind_speed_ms": np.round(result[chosen][0], 2), "direction_deg": np.round(result[chosen][1], 0),
                           "measured_ms": mast["ws"].reindex(target.t).round(3).to_numpy()})
    series.to_csv(out / "long_term_series.csv", index=False, lineterminator="\n")

    # tables
    other = {d: {(r["method"], r["reference"]): r for r in tests[d]["rows"] if not r["refused"] and r["parts"]} for d in tests}
    head = ["Method", "Reference", "Mean: error, %", "Mean: bias, %", "Mean cube: error, %", "Months: RMSE, %", "Kolmogorov distance", "Earth mover's distance, m/s"]
    also = [d for d in ("weeks", "seasons", "years") if d != deciding and tests[d]["parts"]]
    rows, flat, parts = [], [], []
    for r in main["rows"]:
        name = [mcp.METHODS[r["method"]].title, "–" if r["method"] == "none" else r["reference"]]
        if r["refused"]:
            rows.append(name + ["refused"] + [""] * (len(head) - 3 + len(also) + 1))
        else:
            rows.append(name + [_f(r["mean_error_pct"]), f"{r['mean_bias_pct']:+.1f}", _f(r["cube_error_pct"]), _f(r["month_rmse_pct"]), _f(r["ks"], 3), _f(r["emd_ms"], 2)]
                        + [_f((other[d].get((r["method"], r["reference"])) or {}).get("mean_error_pct")) for d in also] + [_f(r["long_term"], 2)])
        flat.append([r["method"], r["reference"], r["refused"] or ""] + ["" if r["refused"] else round(r[k], 4) if r[k] is not None else "" for k in
                    ("mean_error_pct", "mean_bias_pct", "cube_error_pct", "cube_bias_pct", "month_rmse_pct", "ks", "emd_ms", "long_term")])
        for d, t in tests.items():
            parts += [[d, r["method"], r["reference"], p["part"], p["steps"], round(p["measured"], 4), round(p["predicted"], 4), round(p["mean_pct"], 3), round(p["cube_pct"], 3)]
                      for p in (other[d].get((r["method"], r["reference"])) or {"parts": []})["parts"]]
    common.write_csv(out / "methods.csv", ["method", "reference", "refused", "mean_error_pct", "mean_bias_pct", "cube_error_pct", "cube_bias_pct", "month_rmse_pct", "ks", "emd_ms", "long_term_ms"], flat)
    common.write_csv(out / "method_tests.csv", ["test", "method", "reference", "part", "steps", "measured_ms", "predicted_ms", "mean_error_pct", "cube_error_pct"], parts)
    ref_rows, reasons, ref_flat = [], [], []
    for n in names:
        k, r = checks[n], refs[n]
        s = k["steadiness"] or {}
        quarter = [q["r_day"] for q in k["by_quarter"].values() if q["r_day"] is not None]
        ref_rows.append([n, k["verdict"], f"{r.table.index[0]:%Y} to {r.table.index[-1]:%Y}", k["days"], _f(k["r_step"], 2), _f(k["r_day"], 2), _f(k["r_month"], 2), _f(min(quarter), 2) if quarter else "–", _f(k["r_day_within_months"], 2),
                         f"{s['trend_pct_decade']:+.1f}" if s else "–", f"{s['step_pct']:+.1f} after {s['step_after']}" if s and s["step_chance"] < rc.CHANCE else "none found" if s else "–", _f(k["overlap_pct"], 0)])
        reasons += [[n if i == 0 else "", x] for i, x in enumerate([*k["reasons"], f"Read as: {r.kind}.", *r.notes])]
        ref_flat.append([n, k["verdict"], " ".join(k["reasons"]), r.file, r.kind, r.licence, r.credit, r.height_m, r.lat, r.lon, k["days"], k["months"], k["r_step"], k["r_day"], k["r_month"], k["r_day_within_months"],
                         k["overlap_pct"], s.get("trend_pct_decade"), s.get("trend_chance"), s.get("step_after"), s.get("step_pct"), s.get("step_chance"), (lags.get(n) or {}).get("lag_h")])
    common.write_csv(out / "references.csv", ["reference", "verdict", "reasons", "file", "kind", "licence", "credit", "height_m", "lat", "lon", "shared_days", "shared_months", "r_step", "r_day", "r_month",
                                              "r_day_within_months", "overlap_pct", "trend_pct_decade", "trend_chance", "step_after", "step_pct", "step_chance", "best_lag_h"], ref_flat)
    tab_tests = {"title": f"Every method, tested on {'weeks' if deciding == 'weeks' else 'seasons'} it had not seen",
                 "head": head + [f"{testing.DESIGNS[d]}: error, %" for d in also] + [f"Long-term mean, m/s ({y0} to {y1})"], "rows": rows,
                 "note": f"Errors are means over {len(main['parts'])} parts left out in turn, sign dropped; the bias keeps the sign. " + ("The test by weeks decides, because all twelve calendar months were measured." if whole_year else
                         "The test by seasons decides, because calendar months are missing.") + " Refusals and their reasons are in methods.csv and below."}
    tables = [{"title": "The references", "head": ["Reference", "Verdict", "Years", "Shared days", f"r, {'hour' if step == 1 else f'{step:g} h' if step < 24 else 'day'}", "r, day", "r, month", "r, day: weakest quarter", "r, day, season taken out",
                                                   "Trend, % a decade", "Step, %", "Overlap, %"], "rows": ref_rows, "note": "r: correlation with the mast on the hours both have. A rejected reference is tested and shown, and never carried."},
              {"title": "What stands behind each verdict", "head": ["Reference", "Reason"], "rows": reasons}, tab_tests]
    if budgets:
        tables.append({"title": "Uncertainty of the long-term mean, % of wind speed, one standard deviation", "head": ["Way", "Long-term mean, m/s", "Learning", "Years", "Seasons", "Reference", "Together"],
                       "rows": [[title(k), _f(row_of[k]["long_term"], 2), _f(b["learning"]) if b["learning_known"] else "not worked out", _f(b["years"]), _f(b["seasons"]), _f(b["reference"]), _f(b["total"])] for k, b in budgets.items()],
                       "note": "Learning: the campaign's weeks drawn again. Years: the luck of the measured period, read off the reference. Not in it: instruments, height, a change of climate, a drift the references share. Not a P90."})
    refused = {}
    for r in main["rows"]:
        if r["refused"]:
            refused.setdefault((mcp.METHODS[r["method"]].title, r["refused"]), []).append(r["reference"])
    if refused:
        tables.append({"title": "Methods that refused", "head": ["Method", "Reference", "Why"], "rows": [[m, ", ".join(rs), w] for (m, w), rs in refused.items()]})
    tables.append({"title": "What each method assumes", "head": ["Method", "What it does", "What it assumes", "When it refuses"], "rows": [[m.title, m.what, m.assumes, m.refuses] for m in mcp.ordered(bool(a["learned"]))]})
    tables.append(_assumptions(a))

    _plot_methods(out / "methods.png", main["rows"], names)
    _plot_months(out / "months.png", c, height)
    _plot_years(out / "years.png", monthly, (c.t[0].year + (c.t[0].dayofyear - 1) / 366 - 0.5, c.t[-1].year + c.t[-1].dayofyear / 366 - 0.5))

    came = {m.key: m for m in models.added("longterm", "ai")}
    cautions, between = [models.untested(came[k]) for k in dict.fromkeys((key[0], chosen[0])) if k in came], []
    if rejected:
        cautions.append(f"Rejected: {', '.join(rejected)}. " + " ".join(checks[n]["reasons"][0] for n in rejected))
    if len(rejected) == len(names):
        cautions.append("No reference is fit to carry this campaign to the long term. The measured mean stands, with the luck of its period in it.")
    if not whole_year:
        cautions.append(f"Only {len(calendar)} of the 12 calendar months were measured. Every figure for the year leans on the reference for the others.")
    for n, g in lags.items():
        if abs(g["lag_h"]) >= rc.LAG_H and g["r_best"] - g["r_now"] >= rc.LAG_GAIN:
            cautions.append(f"{n} fits better when moved by {g['lag_h']:+g} hours (r {g['r_best']:.2f} against {g['r_now']:.2f}). " + ("It was moved, as you asked." if moved.get(n) else f"Nothing was moved. The mast's clock was read as UTC{clock:+g} h: check it."))
    if seen and seen["change"]:
        g = seen["change"]
        cautions.append(f"The mast's clock seems to have been changed about {g['last_day_before']}, by {g['after_h'] - g['before_h']:+g} hours (seen from the {seen['from']} against {seen['reference']}, day by day). Hours on one side of that day "
                        "stand against the wrong hours of the reference. Nothing was moved. Look at the site log, then give the moment of the change and the clock after it under the further inputs.")
    for i, n in enumerate(names):
        for o in names[i + 1:]:
            b = rc.between(monthly[n], monthly[o])
            if b and b["step_chance"] < rc.CHANCE and abs(b["step_pct"]) >= rc.RATIO_STEP_PCT:
                between.append({"references": [n, o], **b})
                cautions.append(f"The ratio of {n} to {o} steps by {b['step_pct']:+.1f} % after {b['step_after']}: one of the two changed, and their yearly means alone need not show it. Find out which before relying on either.")
    yr = other["years"]
    if yr and key in yr and ("none", "none") in yr:
        cautions.append(f"One year for another, tested {len(tests['years']['parts'])} ways: {title(key)} was off by {yr[key]['mean_error_pct']:.1f} %, no correction by {yr[('none', 'none')]['mean_error_pct']:.1f} %. Two answers prove nothing alone; they are the closest thing to the real question.")
    notes = ["Nothing in the project was changed. Its long-term correction stays the monthly index until you decide otherwise.",
             *say["why"], f"The mast's records at {height:g} m were read as UTC{clock:+g} h" + (f" until {changed:%Y-%m-%d %H:%M} and UTC{after:+g} h from then on" if changed is not None else "") + f" and averaged to {'hours' if step == 1 else f'{step:g} hours' if step < 24 else 'days'}.",
             *(f"Credit: {r.credit} ({r.licence})" if r.credit else f"{n}: its licence is yours to check." for n, r in refs.items())]
    notes.append("How far to trust a recommendation: at 20 public masts, one year learned and the months after it predicted, it did no better than the project's own monthly index with the closer of two references. "
                 "What mattered was how well the reference follows the mast (docs/validation/long-term-methods.md).")
    if not a["learned"]:
        notes.append("A learned method (gradient boosting) can be tested beside these: switch it on under the further inputs. It takes a minute or so.")
    if chosen != key:
        if row_of[chosen]["mean_error_pct"] > row_of[("none", "none")]["mean_error_pct"]:
            cautions.append(f"The series was written with {title(chosen)}, as you asked. On the parts left out it did worse than no correction ({row_of[chosen]['mean_error_pct']:.1f} % against {row_of[('none', 'none')]['mean_error_pct']:.1f} %).")
        notes.append(f"The series was written with {title(chosen)}, {why_series}, not with the way recommended.")
    u = budgets.get(key)
    change = 100.0 * (pick["long_term"] / measured - 1.0)
    return {
        "headline": f"{title(key)} is what these measurements support: a long-term mean of {pick['long_term']:.2f} m/s at {height:g} m" + (f", {change:+.1f} % on the {measured:.2f} m/s measured" if key[0] != "none" else ", the measured year as it stands")
                    + (f", give or take about {u['total']:.0f} %." if u else "."),
        "tiles": [{"k": "Recommended", "v": mcp.METHODS[key[0]].title, "s": "no reference carried" if key[0] == "none" else f"with {key[1]}"},
                  {"k": "Long-term mean", "v": f"{pick['long_term']:.2f} m/s", "s": f"at {height:g} m, {y0} to {y1}"}, {"k": "Measured", "v": f"{measured:.2f} m/s", "s": f"{months} months, mean of monthly means"},
                  {"k": "Uncertainty", "v": f"about {u['total']:.0f} %" if u else "–", "s": "one standard deviation of the long-term mean"},
                  {"k": "Error on time not seen", "v": f"{pick['mean_error_pct']:.1f} %", "s": f"no correction {row_of[('none', 'none')]['mean_error_pct']:.1f} %" if ("none", "none") in row_of else ""},
                  {"k": "References", "v": f"{len(good)} of {len(names)}", "s": "fit to be used"}],
        "tables": tables, "cautions": cautions, "notes": notes,
        "files": [{"file": "long_term_series.csv", "what": f"The long-term wind hour by hour, {y0} to {y1}, by {title(chosen)} ({why_series})" if step == 1 else f"The long-term wind, {y0} to {y1}, by {title(chosen)}"},
                  {"file": "references.csv", "what": "Every reference with its figures, verdict and reasons"}, {"file": "methods.csv", "what": "Every method and reference with its errors"},
                  {"file": "method_tests.csv", "what": "Every part left out: measured and predicted"}],
        "images": [{"file": "methods.png", "alt": "Error of every method on time it had not seen"}, {"file": "months.png", "alt": "Mast and references month by month"}, {"file": "years.png", "alt": "Yearly means of the references"}],
        "data": {"recommendation": {**say, "long_term_ms": pick["long_term"], "measured_ms": measured, "change_pct": change, "uncertainty": u}, "series": {"method": chosen[0], "reference": chosen[1], "file": "long_term_series.csv"},
                 "long_term_years": [y0, y1], "height_m": height, "step_h": step, "references": {n: {**refs[n].describe(), "check": {k: v for k, v in checks[n].items() if k != "lag"}, "lag": lags.get(n), "moved_h": moved.get(n, 0.0)} for n in names},
                 "between_references": between, "clock": {"ahead_h": clock, "changed": None if changed is None else str(changed), "after_h": after, "seen": seen}, "deciding_test": deciding, "tests": {d: {**t, "rows": [{k: v for k, v in r.items() if k != "info"} for r in t["rows"]]} for d, t in tests.items()},
                 "fits": {f"{r['method']} | {r['reference']}": r.get("info") for r in main["rows"] if not r["refused"]}, "uncertainty": {f"{k[0]} | {k[1]}": b for k, b in budgets.items()}},
        "models_used": sorted({f"{came[r['method']].family if r['method'] in came else 'longterm'}:{r['method']}" for r in main["rows"] if not r["refused"] and r["method"] != "none"})}


def _assumptions(a: dict) -> dict:
    from ..assumptions import rows_table, rule_row, setting_row  # noqa: PLC0415
    rows = [rule_row("Shared days a method needs", mcp.MIN_DAYS, "days", "A quarter of a year.", "Evidence from masts of different lengths."),
            rule_row("The same, where hours are divided by direction or learned freely", mcp.MIN_DAYS_FINE, "days", "Half a year.", "The same."),
            rule_row("Hours a direction needs for a line of its own", mcp.MIN_SECTOR, "", "Fewer hours make a line of chance.", "The same."),
            rule_row("Daily correlation below which a reference is doubted", rc.DAILY_R, "", "Below it, it explains about a third of the day-to-day changes.", "Errors of long-term means against correlation on public masts."),
            rule_row("Monthly r squared below which a reference is doubted", longterm.MIN_R2, "", "The limit of the project's Long-term correction.", "The same."),
            rule_row("Difference between methods that counts as none", testing.MARGIN["mean"], "% of the mean", "Below what a mast can show.", "The calibration uncertainty of the cups."),
            rule_row("Uncertainty for relying on one reference", 3.0, "% of wind speed", "The figure of the program's uncertainty budget.", "A second reference: half the distance between the two."),
            setting_row("years", a["years"], "reference_years")]
    return rows_table(rows)


register(Tool(
    "mcp_compare", "Long-term methods and references compared", "Measure",
    "Carries a mast's campaign to the long term in up to eleven ways with one or more references, tests each on weeks and seasons it has not seen, and says which one the measurements support and why. "
    "No correction can win. It never changes a project's own correction.",
    [Param("timeseries", "Time series of the mast", "file", help="timeseries_by_height.csv from a mast data run: a time column, ws_80m ..., and wd_78m ... where there is a vane."),
     Param("project", "Or a project or run folder", "folder", help="The checked records and the position are taken from it. Nothing in it is changed."),
     Param("reference_1", "Reference file", "file", help="ERA5 or ERA5-Land from Copernicus (CSV or netCDF, zip as it comes), NASA POWER hourly or daily, a second mast's timeseries_by_height.csv, or a table with a time and a wind speed."),
     Param("reference_2", "Second reference file", "file", help="A second view of the past narrows the doubt more than any method."),
     Param("reference_3", "Third reference file", "file", advanced=True),
     Param("download", "Download NASA POWER (MERRA-2) for the mast's position", "bool", default=False, help="About 0.3 MB for each year, no account. Kept on this computer. Needs the position and the internet."),
     setting("lat", label="Latitude of the mast", help="Only if the file or folder does not carry it."),
     setting("lon", label="Longitude of the mast"),
     setting("mast_utc_offset_h", help="East Africa 3, Zambia 2, UTC 0. The result says when another clock would fit better."),
     setting("height_m", of="work_height", help="Leave empty for the highest."),
     setting("years", of="reference_years", help="The last whole years that all references have, up to this number."),
     setting("method", of="long_term_method", choices=(AUTO, *(m.key for m in mcp.ordered())), words={AUTO: "The recommended one", **{m.key: m.title for m in mcp.ordered()}}, models=("longterm", "ai"), advanced=True, help="The comparison is the same; only the hourly file changes."),
     Param("learned", "Also test a learned method", "bool", default=False, help="Gradient boosting. Needs the optional package scikit-learn and about a minute.", advanced=True),
     Param("correct_lag", "Move each reference to the hour at which it fits best", "bool", default=False, help="Off: a shift is only reported. In the tests the shift is found on the learned part alone.", advanced=True),
     Param("clock_change", "The moment the logger's clock was changed", "text", help="As the logger wrote it: 2017-02-08 or 2017-02-08 10:30. The records themselves stay as they are.", advanced=True),
     Param("clock_after_h", "Clock after that change, hours ahead of UTC", "number", low=-12, high=14, advanced=True),
     setting("elevation_m", advanced=True),
     Param("reference_height_m", "Height of the wind to take from the reference files", "number", unit="m", low=1, high=300, help="Where a file holds several, such as 100 m and 10 m.", advanced=True),
     Param("reference_column", "Wind speed column of a table the program does not know", "text", advanced=True),
     Param("reference_utc_offset_h", "Clock of a table or second mast, hours ahead of UTC", "number", low=-12, high=14, advanced=True)],
    run, gives="What each reference is worth and why, every method's error on time it had not seen, the simplest way the evidence supports with its reasons and uncertainty, and the long-term wind hour by hour.",
    label="Experimental", example=_example))
