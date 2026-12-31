"""Compare two flow methods (or two settings of one) on a project's terrain and wind climate."""
from __future__ import annotations

import textwrap
from pathlib import Path

from . import Param, Tool, ToolError, common, register


def _example(folder: Path) -> dict:
    from datetime import date  # noqa: PLC0415

    from .. import demo  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    for step in ("data", "longterm"):
        p.run(step, log=lambda m: None)
    return {"project": str(p.folder), "a": "linear", "b": "linear", "z0_b": 0.5}


def run(a: dict, out: Path, log) -> dict:
    from .. import models  # noqa: PLC0415
    from ..flow import compare as cmp  # noqa: PLC0415
    from ..flow import fields  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(a["project"])
        clim = p.climate()
        m = p.s["map"]
        factor = p.speed_scale(clim)["scale"]
        alpha, _ = p.alpha(clim)
        offset, _ = p.vane_offset()
        grid = p.grid()
        height = float(a["height_m"] or m["height_m"])
        made = {}
        for side in ("a", "b"):
            eng = a[side]
            z0 = float(a[f"z0_{side}"] or m["z0_m"])
            key = (eng, z0)
            if key in made:
                continue
            model = models.get("flow", eng)
            ok, why = model.available() if model.available else (True, "")
            if not ok:
                raise ToolError(f"{model.name} cannot run here: {why}.")
            if eng == "cfd":
                p.ensure_cfd(grid, clim, offset, log)
            gwa = p.resolve(m.get("gwa_dir")) if eng == "atlas" else None
            if eng == "atlas" and not gwa:
                raise ToolError("The atlas pattern needs the project's folder of Global Wind Atlas files (the wind map's settings).")
            log(f"{model.name} at {height:g} m ...")
            made[key] = fields.wind_field(grid, clim, height, eng, z0_m=z0, lt_factor=factor, alpha=alpha, gwa_dir=gwa,
                                          keep_half_m=float(m["half_km"]) * 1000.0, rotate_deg=offset, cfd_dir=p.folder / "cfd",
                                          settings=p.flow_settings(log, eng))
    except (ProjectError, fields.FlowError, models.ModelError) as e:
        raise ToolError(str(e)) from e
    ka, kb = (a["a"], float(a["z0_a"] or m["z0_m"])), (a["b"], float(a["z0_b"] or m["z0_m"]))
    fa, fb = made[ka], made[kb]
    name = lambda k: models.get("flow", k[0]).name + (f" (roughness {k[1]:g} m)" if ka[0] == kb[0] else "")  # noqa: E731
    pts = [{"name": q["id"], "x": q["x"], "y": q["y"]} for q in ((p.result("layout") or {}).get("positions") or [])]
    try:
        r = cmp.compare(fa, fb, [{"name": "Reference point (mast)", "x": 0.0, "y": 0.0}] + pts, name(ka), name(kb))
    except cmp.CompareError as e:
        raise ToolError(str(e)) from e
    cmp.difference_map(fa, r, out / "difference_map.png", pts)
    f = lambda v, d=2: "" if v is None else f"{v:.{d}f}"  # noqa: E731
    common.write_csv(out / "points.csv", ["point", "first_ms", "second_ms", "difference_ms", "difference_pct"],
                     [[q["name"], f(q["a"], 3), f(q["b"], 3), f(q["diff_ms"], 3), f(q["diff_pct"])] for q in r["points"]])
    same = ka == kb
    data = {k: v for k, v in r.items() if not k.startswith("_")}
    return {"headline": ("The same method with the same settings: no difference anywhere, as it must be." if same else
                         f"The two maps are within {cmp.AGREE_PCT:g} % of each other on {r['agree_share_pct']:g} % of the area, between "
                         f"{cmp.AGREE_PCT:g} and {cmp.LOOK_PCT:g} % apart on {r['review_share_pct']:g} % and more than {cmp.LOOK_PCT:g} % apart on "
                         f"{r['look_share_pct']:g} %. Agreement between two models is not accuracy against measurements."),
            "tiles": [{"k": "Close agreement", "v": f"{r['agree_share_pct']:g} %", "s": f"of the area, within {cmp.AGREE_PCT:g} %"},
                      {"k": "Review", "v": f"{r['review_share_pct']:g} %", "s": f"of the area, {cmp.AGREE_PCT:g} to {cmp.LOOK_PCT:g} % apart"},
                      {"k": "Investigate", "v": f"{r['look_share_pct']:g} %", "s": f"of the area, more than {cmp.LOOK_PCT:g} % apart"},
                      {"k": "Largest difference", "v": f"{r['max_abs_pct']:.1f} %", "s": f"{r['max_abs_ms']:.2f} m/s"},
                      {"k": "Mean wind, first / second", "v": f"{r['mean_a']:.2f} / {r['mean_b']:.2f} m/s", "s": f"at {height:g} m"},
                      {"k": "Not covered by both", "v": f"{r['blank_share_pct']:g} %", "s": "left blank"}],
            "tables": [{"title": f"At the points: {r['name_a']} against {r['name_b']}",
                        "head": ["Point", "First, m/s", "Second, m/s", "Difference, m/s", "Difference, %"],
                        "rows": [[q["name"], f(q["a"]), f(q["b"]) or "not covered", f(q["diff_ms"]), f(q["diff_pct"], 1)] for q in r["points"]],
                        "note": "Both maps are tied to the reference point, so they agree there by construction."}],
            "cautions": ([] if same else ["A difference shows where the methods part. It does not show which is right, and two maps that "
                                          "agree may both be wrong: only a measurement that neither map was tied to can tell.",
                                          f"The {cmp.AGREE_PCT:g} % and {cmp.LOOK_PCT:g} % bands are provisional screening choices, not values from a standard."]),
            "notes": list(dict.fromkeys(fa.notes + fb.notes))[:6],
            "images": [{"file": "difference_map.png", "alt": "Map of the difference between the two wind maps"}],
            "files": [{"file": "difference_map.png", "what": "The difference map"}, {"file": "points.csv", "what": "Both maps at the points"}],
            "models_used": [f"flow:{ka[0]}", f"flow:{kb[0]}"], "data": data}


def _engines() -> tuple:
    from ..flow import fields  # noqa: PLC0415
    return fields.engines()


def _names(family: str, keys) -> dict:
    """What the form calls each model. One that does not come with the program says so: it runs only where the user has installed it."""
    from .. import models  # noqa: PLC0415
    return {k: models.get(family, k).name + ("" if models.get(family, k).bundled else " (not part of the setup)") for k in keys}


register(Tool(
    "flow_compare", "Compare two wind maps", "Design",
    "Set two flow methods, or two settings of one, against each other on a project's terrain: where they agree and where they part.",
    [Param("project", "Project folder", "folder", required=True, help="A project whose mast data has been checked."),
     Param("a", "First method", "choice", default="linear", choices=_engines(), words=_names("flow", _engines())),
     Param("b", "Second method", "choice", default="linear", choices=_engines(), words=_names("flow", _engines())),
     Param("height_m", "Height above ground", "number", unit="m", low=10, high=300, help="Default: the project's map height."),
     Param("z0_a", "Roughness length for the first", "number", unit="m", low=0.0002, high=2.0, advanced=True),
     Param("z0_b", "Roughness length for the second", "number", unit="m", low=0.0002, high=2.0, advanced=True)],
    run, gives="A difference map, the share of the area where the two agree, and both maps at the turbines.", example=_example))


# ---------- a second wake engine beside the first ----------

def _wake_example(folder: Path) -> dict:
    from datetime import date  # noqa: PLC0415

    from .. import demo  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    return {"project": str(p.folder)}


def run_wake(a: dict, out: Path, log) -> dict:
    import numpy as np  # noqa: PLC0415

    from .. import climate as _climate  # noqa: PLC0415
    from .. import models  # noqa: PLC0415
    from ..energy import EnergyError, floris_engine, foxes_engine, wakes  # noqa: PLC0415
    from ..energy.turbine import curve_words, from_dict, generic_model  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(a["project"])
        lay = p.result("layout")
        if not lay:
            raise ToolError("This project has no layout yet: place the turbines first.")
        clim = p.climate()
        scale = p.speed_scale(clim)["scale"]
        alpha, _ = p.alpha(clim)
    except ProjectError as e:
        raise ToolError(str(e)) from e
    t = lay["turbine"]
    turbine = from_dict(t)
    wt = generic_model(turbine, float(lay.get("rho_hub") or 1.225), float(lay["ti"]))
    centres, f, A, k = _climate.at_height(clim, turbine.hub_m, alpha=alpha, factor=scale)
    x = np.array([q["x"] for q in lay["positions"]], float)
    y = np.array([q["y"] for q in lay["positions"]], float)
    ids = [q["id"] for q in lay["positions"]]
    first = a["first"] or lay["wake_model"]
    second = a["second"] or next(k for k in models.keys("wake") if k != first and models.get("wake", k).bundled)
    for key in (first, second):
        m = models.get("wake", key)
        ok, why = m.available() if m.available else (True, "")
        if not ok:
            raise ToolError(f"{m.name} cannot run here: {why}.")

    def sim(key):
        log(f"{models.get('wake', key).name} ...")
        try:
            if key in floris_engine.FLORIS_MODELS:
                return floris_engine.simulate(wt, turbine.hub_m, turbine.rotor_m, x, y, centres, f, A, k, float(lay["ti"]), key)
            if key in foxes_engine.FOXES_MODELS:
                return foxes_engine.simulate(wt, turbine.hub_m, turbine.rotor_m, x, y, centres, f, A, k, float(lay["ti"]), key)
            site = wakes.site_for(np.ones((len(x), len(centres))), centres, f, A, k, float(lay["ti"]))
            return wakes.simulate(site, wt, x, y, key)
        except EnergyError as e:
            raise ToolError(str(e)) from e
    (g1, n1), (g2, n2) = sim(first), sim(second)
    loss = lambda g, n: 100.0 * (1.0 - n / g)  # noqa: E731
    rows = [[i, f"{loss(a1, b1):.2f}", f"{loss(a2, b2):.2f}", f"{loss(a2, b2) - loss(a1, b1):+.2f}", f"{b1:.0f}", f"{b2:.0f}"]
            for i, a1, b1, a2, b2 in zip(ids, g1, n1, g2, n2)]
    common.write_csv(out / "wake_by_turbine.csv", ["turbine", "wake_loss_first_pct", "wake_loss_second_pct", "difference_points",
                                                   "after_wake_first_mwh", "after_wake_second_mwh"], rows)
    l1, l2 = float(loss(g1.sum(), n1.sum())), float(loss(g2.sum(), n2.sum()))
    n_first, n_second = models.get("wake", first).name, models.get("wake", second).name
    worst = int(np.argmax(np.abs(loss(g2, n2) - loss(g1, n1))))
    return {"headline": f"Wake loss {l1:.2f} % with the first model and {l2:.2f} % with the second, on the same wind and layout.",
            "tiles": [{"k": "Wake loss, first", "v": f"{l1:.2f} %", "s": n_first},
                      {"k": "Wake loss, second", "v": f"{l2:.2f} %", "s": n_second},
                      {"k": "Difference", "v": f"{l2 - l1:+.2f} points", "s": "second minus first"},
                      {"k": "Gross energy, first / second", "v": f"{g1.sum() / 1000:.1f} / {g2.sum() / 1000:.1f} GWh",
                       "s": "the two engines read the same wind and curve"},
                      {"k": "Turbine they part most on", "v": ids[worst], "s": f"{rows[worst][3]} points"}],
            "tables": [{"title": "Turbine by turbine", "head": ["Turbine", "Wake loss first, %", "Wake loss second, %", "Difference, points",
                                                                 "After wakes first, MWh", "After wakes second, MWh"], "rows": rows,
                        "note": "Both engines were given the reference point's wind at every turbine (no terrain speed-up), "
                                f"{curve_words(turbine)} and the same turbulence, so the figures differ from the layout's own, which gives each turbine its own wind."}],
            "cautions": (["The first model and the second are the same one: there is no difference, as it must be. Choose another to compare."] if first == second else []) + [
                "Two wake models agreeing does not prove either. The spread between them is a measure of what is not known "
                "about the wake loss of this layout."],
            "notes": [f"The layout's own result ({lay['wake_model_name']}, each turbine in its own wind): wake loss {lay['wake_loss_pct']:.2f} %."],
            "files": [{"file": "wake_by_turbine.csv", "what": "Every turbine under both models"}],
            "models_used": [f"wake:{first}", f"wake:{second}"],
            "data": {"first": first, "second": second, "wake_loss_first_pct": l1, "wake_loss_second_pct": l2,
                     "gross_first_gwh": float(g1.sum() / 1000), "gross_second_gwh": float(g2.sum() / 1000),
                     "turbines": [{"id": i, "first_pct": float(loss(a1, b1)), "second_pct": float(loss(a2, b2))}
                                  for i, a1, b1, a2, b2 in zip(ids, g1, n1, g2, n2)]}}


def _wake_keys() -> tuple:
    from .. import models  # noqa: PLC0415
    return tuple(models.keys("wake"))


register(Tool(
    "wake_compare", "Compare two wake models", "Design",
    "A second opinion on a layout's wake loss: two wake models on the same wind and layout. FLORIS and FOXES, two other engines, can be chosen where they are installed.",
    [Param("project", "Project folder", "folder", required=True, help="A project with a layout."),
     Param("first", "First wake model", "choice", choices=_wake_keys(), words=_names("wake", _wake_keys()), help="Default: the one the layout was made with."),
     Param("second", "Second wake model", "choice", default="jensen075", choices=_wake_keys(), words=_names("wake", _wake_keys()),
           help="It opens with the plain top-hat wake of Jensen: it comes with the program, and it is built in another way than the Gaussian wake that layouts are made with.")],
    run_wake, gives="The wake loss under both models, turbine by turbine, and where they part most.", label="Experimental",
    example=_wake_example))


# ---------- every model on one site, side by side (the model comparison view, U5) ----------

def _lineup_example(folder: Path) -> dict:
    from .. import demo  # noqa: PLC0415
    p = demo.open_or_create(folder / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout"):
        p.run(step, log=lambda m: None)
    return {"project": str(p.folder)}


def _side_by_side(fields_: list, names: list, turbines: list, path) -> None:
    """The wind maps of the methods next to one another, on one colour scale."""
    import matplotlib  # noqa: PLC0415
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    lo = min(float(np.nanpercentile(f.mean_ws, 1)) for f in fields_)
    hi = max(float(np.nanpercentile(f.mean_ws, 99)) for f in fields_)
    fig, axes = plt.subplots(1, len(fields_), figsize=(4.2 * len(fields_), 4.2), squeeze=False)
    for ax, f, n in zip(axes[0], fields_, names):
        g = f.grid
        im = ax.imshow(f.mean_ws, origin="lower", extent=(g.x[0] / 1000, g.x[-1] / 1000, g.y[0] / 1000, g.y[-1] / 1000),
                       vmin=lo, vmax=hi, cmap="viridis")
        if turbines:
            ax.plot([t["x"] / 1000 for t in turbines], [t["y"] / 1000 for t in turbines], "k^", ms=4)
        ax.set_title("\n".join(textwrap.wrap(n, 34)), fontsize=9)       # long model names wrap instead of running into the next map
        ax.set_xlabel("km east of the reference point", fontsize=8)
        ax.tick_params(labelsize=7)
    axes[0][0].set_ylabel("km north", fontsize=8)
    fig.colorbar(im, ax=axes[0].tolist(), shrink=0.8, label=f"mean wind speed, m/s at {fields_[0].height_m:g} m")
    fig.savefig(path, dpi=110)
    plt.close(fig)


def run_lineup(a: dict, out: Path, log) -> dict:
    """Every flow model that can run here and every wake model, on this site, one table each. Nothing is ranked."""
    import json  # noqa: PLC0415
    import time as _time  # noqa: PLC0415

    import numpy as np  # noqa: PLC0415

    from .. import models, preview  # noqa: PLC0415
    from ..flow import compare as cmp  # noqa: PLC0415
    from ..flow import fields  # noqa: PLC0415
    from ..project import Project, ProjectError  # noqa: PLC0415
    try:
        p = Project.open(a["project"])
        clim = p.climate()
        m = p.s["map"]
        lay = p.result("layout") if p.status("layout") == "done" else None
        height = float(lay["turbine"]["hub_m"]) if lay else float(m["height_m"])
        factor = p.speed_scale(clim)["scale"]
        alpha, _ = p.alpha(clim)
        offset, _ = p.vane_offset()
        grid = p.grid()
    except ProjectError as e:
        raise ToolError(str(e)) from e
    ref_key = m["engine"]
    turbines = [{"name": q["id"], "x": q["x"], "y": q["y"]} for q in (lay or {}).get("positions") or []]
    ctx = None
    if lay:
        try:
            ctx = preview.Context(p)
        except preview.PreviewError:
            ctx = None
    flow_rows, made, skipped = [], {}, []
    for key in models.keys("flow"):
        mod = models.get("flow", key)
        ok, why = mod.available() if mod.available else (True, "")
        if key == "cfd":
            # Never started from here (it takes hours): a stored run is read, and reading one needs no OpenFOAM.
            if not (p.folder / "cfd" / "cfd.npz").is_file():
                skipped.append({"model": mod.name, "why": "no CFD run in this project yet: it takes hours, so it is started "
                                                          "from the wind map, never from here" + ("" if ok else f" ({why})")})
                continue
        elif not ok:
            skipped.append({"model": mod.name, "why": why})
            continue
        if key == "atlas" and not p.resolve(m.get("gwa_dir")):
            skipped.append({"model": mod.name, "why": "needs the project's folder of Global Wind Atlas files (the wind map's settings)"})
            continue
        if key == "several" and not p.resolve(m.get("masts_file")):
            skipped.append({"model": mod.name, "why": "needs a list of masts (the wind map's settings)"})
            continue
        log(f"{mod.name} at {height:g} m ...")
        t0 = _time.perf_counter()
        try:
            wf = fields.wind_field(grid, clim, height, key, z0_m=float(m["z0_m"]), lt_factor=factor, alpha=alpha,
                                   gwa_dir=p.resolve(m.get("gwa_dir")) if key == "atlas" else None,
                                   keep_half_m=float(m["half_km"]) * 1000.0, rotate_deg=offset, cfd_dir=p.folder / "cfd",
                                   settings=p.flow_settings(log, key, fetch=False))
        except fields.FlowError as e:
            skipped.append({"model": mod.name, "why": str(e)})
            continue
        made[key] = wf
        row = {"key": key, "model": mod.name, "label": mod.label, "seconds": round(_time.perf_counter() - t0, 1),
               "method": mod.method, "assumptions": mod.assumptions, "reference": key == ref_key}
        if key == "cfd":            # read from the stored run: say how long that run took, not how long reading it did
            try:
                row["stored_run_s"] = float(json.loads((p.folder / "cfd" / "cfd.json").read_text(encoding="utf-8"))["seconds"])
            except (OSError, ValueError, KeyError, TypeError):
                pass
        flow_rows.append(row)
    if not made:
        raise ToolError("No flow model could run on this project: " + "; ".join(f"{s['model']}: {s['why']}" for s in skipped))
    ref = made.get(ref_key) or next(iter(made.values()))
    ref_key = ref.engine
    free_ref = None
    if ctx is not None:
        def free_energy(wf):
            x = np.array([t["x"] for t in turbines], float)
            y = np.array([t["y"] for t in turbines], float)
            dens = np.asarray(ctx.grid.sample(x, y, ctx.dens), float)
            r, c = wf.grid.index(x, y)
            return sum(np.interp(wf.ratio[s, r, c] * dens, ctx.s_grid, ctx.tables[s]) for s in range(len(ctx.centres)))
        free_ref = free_energy(ref)
    per_turbine = {t["name"]: {} for t in turbines}
    images = []
    for row in flow_rows:
        wf = made[row["key"]]
        r = cmp.compare(ref, wf, turbines, models.get("flow", ref_key).name, row["model"])
        row["mean_ms"] = round(r["mean_b"], 2)
        row["mean_at_turbines_ms"] = (round(float(np.mean([q["b"] for q in r["points"] if q["b"] is not None])), 2)
                                      if turbines and any(q["b"] is not None for q in r["points"]) else None)
        row["against_reference"] = None if row["reference"] else {
            "mean_diff_pct": round(r["mean_diff_pct"], 2), "agree_share_pct": r["agree_share_pct"],
            "review_share_pct": r["review_share_pct"], "look_share_pct": r["look_share_pct"], "max_abs_pct": round(r["max_abs_pct"], 1)}
        for q in r["points"]:
            per_turbine[q["name"]][row["key"]] = q["b"]
        if ctx is not None and lay:
            fe = free_energy(wf)
            ratio = np.where(free_ref > 0, fe / np.where(free_ref > 0, free_ref, 1.0), 1.0)
            row["energy_gwh"] = round(float(sum(q["p50_mwh"] * f for q, f in zip(lay["positions"], ratio))) / 1000.0, 1)
        else:
            row["energy_gwh"] = None
        if not row["reference"]:
            img = f"difference_{row['key']}.png"
            cmp.difference_map(ref, r, out / img, turbines)
            images.append({"file": img, "alt": f"Where {row['model']} parts from {models.get('flow', ref_key).name}"})
    _side_by_side([made[r["key"]] for r in flow_rows], [r["model"] for r in flow_rows], turbines, out / "maps_side_by_side.png")
    images.insert(0, {"file": "maps_side_by_side.png", "alt": "The wind maps of every method side by side, on one colour scale"})

    wake_rows = []
    if lay:
        from .. import climate as _climate  # noqa: PLC0415
        from ..energy import EnergyError, floris_engine, foxes_engine, wakes  # noqa: PLC0415
        from ..energy.turbine import curve_words, from_dict, generic_model  # noqa: PLC0415
        t = lay["turbine"]
        turbine = from_dict(t)
        wt = generic_model(turbine, float(lay.get("rho_hub") or 1.225), float(lay["ti"]))
        centres, f, A, k = _climate.at_height(clim, turbine.hub_m, alpha=alpha, factor=factor)
        x = np.array([q["x"] for q in lay["positions"]], float)
        y = np.array([q["y"] for q in lay["positions"]], float)
        for key in models.keys("wake"):
            mod = models.get("wake", key)
            ok, why = mod.available() if mod.available else (True, "")
            if not ok:
                skipped.append({"model": mod.name, "why": why})
                continue
            log(f"{mod.name} ...")
            t0 = _time.perf_counter()
            try:
                if key in floris_engine.FLORIS_MODELS:
                    g, n = floris_engine.simulate(wt, turbine.hub_m, turbine.rotor_m, x, y, centres, f, A, k, float(lay["ti"]), key)
                elif key in foxes_engine.FOXES_MODELS:
                    g, n = foxes_engine.simulate(wt, turbine.hub_m, turbine.rotor_m, x, y, centres, f, A, k, float(lay["ti"]), key)
                else:
                    site = wakes.site_for(np.ones((len(x), len(centres))), centres, f, A, k, float(lay["ti"]))
                    g, n = wakes.simulate(site, wt, x, y, key)
            except EnergyError as e:
                skipped.append({"model": mod.name, "why": str(e)})
                continue
            wake_rows.append({"key": key, "model": mod.name, "label": mod.label, "seconds": round(_time.perf_counter() - t0, 1),
                              "wake_loss_pct": round(100.0 * (1.0 - float(n.sum()) / float(g.sum())), 2),
                              "after_wakes_gwh": round(float(n.sum()) / 1000.0, 1), "reference": key == lay.get("wake_model"),
                              "method": mod.method})
    withheld = ("No measurement withheld from these maps is on record for this site (a second mast the maps were not tied "
                "to). Without one, this view cannot say which method is closer to the truth, and it does not rank them.")
    ref_name = models.get("flow", ref_key).name
    rows_t = [[tid] + [("" if v.get(r["key"]) is None else f"{v[r['key']]:.2f}") for r in flow_rows] for tid, v in per_turbine.items()]
    common.write_csv(out / "flow_at_turbines.csv", ["turbine"] + [r["key"] for r in flow_rows], rows_t)
    tables = [{"title": "Wind flow models on this site", "head": ["Method", "Mean wind, m/s", "At the turbines, m/s",
                                                                    "Energy, GWh a year (preliminary)", "Runtime, s", "Evidence label"],
               "rows": [[r["model"] + (" (the map in use)" if r["reference"] else ""), f"{r['mean_ms']:.2f}",
                         "" if r["mean_at_turbines_ms"] is None else f"{r['mean_at_turbines_ms']:.2f}",
                         "" if r["energy_gwh"] is None else f"{r['energy_gwh']:.1f}", f"{r['seconds']:.1f}", r["label"]] for r in flow_rows],
               "note": f"Heights {height:g} m. Energy: the layout's completed result for each turbine, scaled by how much more or less "
                       "wind the method gives there (no new wake run): preliminary, never in a report."}]
    if wake_rows:
        tables.append({"title": "Wake models on this layout", "head": ["Model", "Wake loss, %", "After wakes, GWh a year", "Runtime, s", "Evidence label"],
                       "rows": [[r["model"] + (" (the model in use)" if r["reference"] else ""), f"{r['wake_loss_pct']:.2f}",
                                 f"{r['after_wakes_gwh']:.1f}", f"{r['seconds']:.2f}", r["label"]] for r in wake_rows],
                       "note": f"Every wake model is given the reference point's wind at every turbine, {curve_words(turbine)} and the same "
                               "turbulence, so the losses differ from the layout's own, which gives each turbine its own wind."})
    if turbines:
        tables.append({"title": "Turbine by turbine: mean wind, m/s", "head": ["Turbine"] + [r["model"] for r in flow_rows], "rows": rows_t,
                       "note": "Every method is tied to the mast, so they agree there by construction."})
    spread = [r["mean_at_turbines_ms"] for r in flow_rows if r["mean_at_turbines_ms"] is not None]
    head = (f"{len(flow_rows)} flow method{'s' if len(flow_rows) != 1 else ''} and {len(wake_rows)} wake model{'s' if len(wake_rows) != 1 else ''} "
            f"on this site" + (f": wind at the turbines from {min(spread):.2f} to {max(spread):.2f} m/s" if len(spread) > 1 else "")
            + ". Agreement between models is not accuracy against measurements.")
    return {"headline": head,
            "tiles": [{"k": r["model"], "v": f"{r['mean_ms']:.2f} m/s", "s": r["label"]} for r in flow_rows],
            "tables": tables,
            "cautions": [withheld, "The methods differ because they treat terrain differently: the linear model adds a speed-up "
                         "from the slopes, the atlas pattern carries the Global Wind Atlas's own variation, CFD solves the flow. "
                         "Where they part most, a second mast would settle it."],
            "notes": [f"Not run: {s['model']} ({s['why']})." for s in skipped],
            "images": images, "files": [{"file": "flow_at_turbines.csv", "what": "Every method's wind at every turbine"}] + [{"file": q["file"], "what": q["alt"]} for q in images],
            "models_used": [f"flow:{r['key']}" for r in flow_rows] + [f"wake:{r['key']}" for r in wake_rows],
            "data": {"height_m": height, "reference": ref_key, "flow": flow_rows, "wake": wake_rows, "curve": curve_words(turbine) if wake_rows else None, "skipped": skipped,
                     "turbines": per_turbine, "withheld": withheld, "ranked": False}}


register(Tool(
    "model_lineup", "Every model on this site", "Design",
    "Each wind flow model that can run here and each wake model, side by side on the project: wind, energy, runtime and evidence label. Nothing is ranked.",
    [Param("project", "Project folder", "folder", required=True, help="A project whose wind map has been run; with a layout it adds energy and wakes.")],
    run_lineup, gives="Both tables, maps side by side, a difference map for each method, and the wind of every method at every turbine.",
    example=_lineup_example))
