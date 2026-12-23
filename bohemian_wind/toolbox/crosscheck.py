"""Set the flow models against two or more masts: each mast predicts the others, on the records they share."""
from __future__ import annotations

import csv
from pathlib import Path

import numpy as np
import pandas as pd

from ..flow import crosscheck as cc
from ..flow import fields
from . import Param, Tool, ToolError, common, register

NAMES = {"unchanged": "Carried unchanged", "linear": "Linear, map terrain only", "linear_wide": "Linear, wide terrain", "roughness": "Linear with roughness map", "atlas": "Global Wind Atlas pattern", "windninja": "WindNinja"}
SECTORS = 12
HEIGHT_TOL_M = 3.0


def _example(folder: Path) -> dict:
    """Two invented masts 3 km apart over an invented hill: the second stands on it. A year of hourly values."""
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(4)
    t = pd.date_range("2023-01-01", periods=8760, freq="h")
    base = 7.0 * rng.weibull(2.1, t.size) * (1 + 0.15 * np.sin(np.arange(t.size) / 8760 * 2 * np.pi))
    wd = (90 + 35 * rng.standard_normal(t.size)) % 360
    up = np.where((wd > 45) & (wd < 135), 1.16, 1.05)
    a, b = base + 0.3 * rng.standard_normal(t.size), base * up + 0.4 * rng.standard_normal(t.size)
    for name, ws in (("mast_a", a), ("mast_b", b)):
        pd.DataFrame({"ws_80m": np.clip(ws, 0, None).round(2), "wd_78m": wd.round(0)}, index=t).to_csv(folder / f"{name}.csv", index_label="Timestamp")
    with open(folder / "masts.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["name", "lat", "lon", "file"])
        w.writerows([["Mast A", 1.0, 36.0, "mast_a.csv"], ["Mast B", 1.0, 36.027, "mast_b.csv"]])
    return {"masts": str(folder / "masts.csv"), "height_m": 80, "terrain": "invented hill"}


def _series_file(where: Path) -> Path:
    """The program's series by height: a file as given, or the newest one in a run's or a project's folder."""
    if where.is_file():
        return where
    if where.is_dir():
        hits = sorted(where.glob("timeseries_by_height.csv")) or sorted(where.glob("runs/*/timeseries_by_height.csv"), key=lambda p: p.stat().st_mtime)
        if hits:
            return hits[-1]
    raise ToolError(f"No series was found at {where}: give a CSV with a time column, wind speeds named ws_80m and directions named wd_78m, or a folder of a mast analysis.")


def _nearest(cols, prefix: str, height: float) -> tuple:
    best = None
    for c in cols:
        try:
            h = float(c[len(prefix):].rstrip("m")) if c.startswith(prefix) else None
        except ValueError:
            h = None
        if h is not None and (best is None or abs(h - height) < abs(best[0] - height)):
            best = (h, c)
    return best or (None, None)


def read_masts(path, height: float) -> list:
    rows, here = list(csv.DictReader(open(path, newline="", encoding="utf-8-sig"))), Path(path).parent
    need = {"name", "lat", "lon", "file"}
    if not rows or not need <= {k.strip().lower() for k in rows[0]}:
        raise ToolError(f"{Path(path).name} needs the columns name, lat, lon and file, one row a mast.")
    out = []
    for i, raw in enumerate(rows, 2):
        r = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
        f = Path(r["file"]).expanduser()
        f = _series_file(f if f.is_absolute() else here / f)
        try:
            lat, lon = float(r["lat"]), float(r["lon"])
            df = pd.read_csv(f, index_col=0, parse_dates=True)
        except ValueError as e:
            raise ToolError(f"{Path(path).name}, line {i}: {e}") from e
        h, wc = _nearest(df.columns, "ws_", height)
        hd, dc = _nearest(df.columns, "wd_", height)
        if wc is None or dc is None:
            raise ToolError(f"{f.name} ({r['name']}) needs a wind speed column (ws_80m) and a direction column (wd_78m).")
        if abs(h - height) > HEIGHT_TOL_M:
            raise ToolError(f"{r['name']} has no wind speed within {HEIGHT_TOL_M:g} m of {height:g} m: the nearest is {h:g} m. Choose a height that every mast measured: "
                            "carrying one of them up first would test the shear, not the flow model.")
        df = df[~df.index.duplicated()].sort_index()
        try:
            turn = float(r.get("direction_offset_deg") or 0.0)
        except ValueError as e:
            raise ToolError(f"{Path(path).name}, line {i}: direction_offset_deg must be a number of degrees.") from e
        out.append(cc.Mast(r["name"], lat, lon, h, pd.to_numeric(df[wc], errors="coerce"), (pd.to_numeric(df[dc], errors="coerce") + turn) % 360.0))
    if len(out) < 2:
        raise ToolError("Two masts or more are needed: one predicts, the other judges.")
    return out


def _grid(m: cc.Mast, half_km: float, a: dict, log):
    if a["terrain"] == "invented hill":
        from .. import terrain  # noqa: PLC0415
        east = (36.027 - m.lon) * _per_degree(m.lat)[0]
        return terrain.from_function(lambda x, y: 90.0 * np.exp(-((x - east) ** 2 + y ** 2) / 900.0 ** 2), m.lat, m.lon, half_km=half_km, res=100.0, source="an invented hill")
    return common.grid_for(m.lat, m.lon, half_km, 50.0 if half_km <= 20 else 90.0, a["terrain"], log=log)


def run(a: dict, out: Path, log) -> dict:
    height = float(a["height_m"])
    masts = read_masts(a["masts"], height)
    centres = np.arange(SECTORS) * 360.0 / SECTORS
    limit = float(a["max_km"])
    engines = ["linear"] + (["linear_wide"] if a["terrain"] == "srtm" else []) + (["roughness"] if a.get("landcover") or a.get("fetch_landcover") else []) + (["atlas"] if a.get("atlas_dir") else []) + (["windninja"] if a.get("windninja") else [])
    if a.get("windninja"):
        ok, why = fields._models.get("flow", "windninja").available()
        if not ok:
            raise ToolError(f"{why}. It is free, from the US Forest Service; install it, or leave this choice off.")
    pairs, skipped, ground, land = [], [], {}, {}
    for m in masts:
        others = []
        for o in masts:
            if o is m:
                continue
            mx, my = _per_degree(m.lat)
            d = float(np.hypot((o.lat - m.lat) * my, (o.lon - m.lon) * mx)) / 1000.0
            if d > limit:
                skipped.append(f"{m.name} to {o.name}: {d:.0f} km apart, beyond the {limit:g} km asked for")
                continue
            others.append((o, d))
        if not others:
            continue
        half = max(d for _, d in others) + 4.0
        grid = _grid(m, max(8.0, half), a, log)
        ground[m.name] = (float(grid.sample(0.0, 0.0)), float(grid.steep_share_round(0.0, 0.0)[0]))
        settings = {"tiles_dir": str(common.tiles_home()), "fetch_tiles": True, "log": log} if a["terrain"] == "srtm" else {}
        if "roughness" in engines:
            f = a.get("landcover")
            if not f:
                from ..flow import roughness  # noqa: PLC0415
                try:
                    f = roughness.fetch_worldcover(m.lat, m.lon, float(np.ceil(float(grid.x[-1]) / 1000.0 + roughness.REACH_M / 1000.0)) + 1.0, common.tiles_home().parent / "land cover", log)
                except roughness.RoughnessError as e:
                    raise ToolError(str(e)) from e
            settings = {**settings, "landcover_file": str(f), "roughness_table": a.get("table") or ""}
        ratio = {}
        for key in engines:
            log(f"{m.name}: {NAMES[key]} ...")
            try:
                r = fields._models.get("flow", key).adapter(fields.FlowContext(grid=grid, centres=centres, height_m=height, z0_m=float(a["z0_m"]), gwa_dir=a.get("atlas_dir"), settings=settings))
            except fields.FlowError as e:
                raise ToolError(f"{NAMES[key]}: {e}") from e
            ratio[key] = r
        for o, d in others:
            x, y = (float(v) for v in grid.to_xy(o.lat, o.lon))
            got = {k: np.array([float(r.grid.sample(x, y, r.ratio[i])) for i in range(SECTORS)]) for k, r in ratio.items()}
            try:
                p = cc.pair(m, o, got, centres)
            except cc.CrossCheckError as e:
                skipped.append(str(e))
                continue
            p["distance_km"] = d
            p["elevation_difference_m"] = float(grid.sample(x, y)) - ground[m.name][0]
            p["steep_to_pct"] = float(grid.steep_share_round(x, y)[0])
            p["steep_from_pct"] = ground[m.name][1]
            pairs.append(p)
    if not pairs:
        raise ToolError("No two masts could be compared: " + "; ".join(skipped) + ".")
    s = cc.summary(pairs)
    f1 = lambda v: f"{v:+.1f}"          # noqa: E731
    keys = ["unchanged"] + engines
    rows = [[f"{p['from']} to {p['to']}", f"{p['distance_km']:.1f}", f"{p['elevation_difference_m']:+.0f}", f"{p['records']:,}", f"{p['correlation']:.2f}", f"{p['mean_to']:.2f}",
             *[f1(p["models"][k]["mean_pct"]) for k in keys], *[f1(p["models"][k]["cube_pct"]) for k in keys]] for p in pairs]
    tables = [{"title": "Over all pairs", "head": ["Method", "Mean speed, mean error %", "Speed cubed, mean error %", "By direction, %", "Better than unchanged: mean", "Better than unchanged: cubed"],
               "rows": [[NAMES[k], f"{v['mean_mae_pct']:.1f}", f"{v['cube_mae_pct']:.1f}", f"{v['sector_rms_pct']:.1f}", "–" if k == "unchanged" else f"{v['better_mean']} of {v['pairs']}",
                         "–" if k == "unchanged" else f"{v['better_cube']} of {v['pairs']}"] for k, v in s.items()],
               "note": "Mean absolute errors. Nothing is ranked: a few pairs do not choose a model."},
              {"title": "Each pair", "head": ["Pair", "Distance, km", "Height difference, m", "Shared records", "Correlation", "Measured, m/s", *[f"Mean: {NAMES[k].lower()}, %" for k in keys],
                                              *[f"Cubed: {NAMES[k].lower()}, %" for k in keys]], "rows": rows}]
    big = max(pairs, key=lambda p: p["models"]["linear"]["sector_rms_pct"])
    tables.append({"title": f"By direction: {big['from']} to {big['to']}, where the directions fit the linear model least", "head": ["Wind from, °", "Energy share, %", "Measured ratio", *[NAMES[k] for k in engines]],
                   "rows": [[f"{int(c)}", f"{100 * big['models']['linear']['energy_share'][i]:.0f}", "–" if big["models"]["linear"]["measured_ratio"][i] is None else f"{big['models']['linear']['measured_ratio'][i]:.2f}",
                             *[f"{big['models'][k]['ratio'][i]:.2f}" for k in engines]] for i, c in enumerate(centres)]})
    common.write_csv(out / "pairs.csv", ["from", "to", "distance_km", "elevation_difference_m", "steep_from_pct", "steep_to_pct", "records", "first", "last", "correlation", "mean_from_ms", "mean_to_ms",
                                         *[f"{k}_{f}" for k in keys for f in ("mean_pct", "cube_pct", "sector_rms_pct")]],
                     [[p["from"], p["to"], round(p["distance_km"], 3), round(p["elevation_difference_m"], 1), round(p["steep_from_pct"], 1), round(p["steep_to_pct"], 1), p["records"], p["first"], p["last"],
                       round(p["correlation"], 4), round(p["mean_from"], 4), round(p["mean_to"], 4), *[round(p["models"][k][f], 3) for k in keys for f in ("mean_pct", "cube_pct", "sector_rms_pct")]] for p in pairs])
    common.write_csv(out / "sectors.csv", ["from", "to", "direction_deg", "energy_share", "measured_ratio", *engines],
                     [[p["from"], p["to"], int(c), round(p["models"]["linear"]["energy_share"][i], 4), p["models"]["linear"]["measured_ratio"][i], *[round(p["models"][k]["ratio"][i], 4) for k in engines]]
                      for p in pairs for i, c in enumerate(centres)])
    cautions = []
    u, worst = s["unchanged"], []
    for k in engines:
        if s[k]["mean_mae_pct"] >= u["mean_mae_pct"] or s[k]["cube_mae_pct"] >= u["cube_mae_pct"]:
            worst.append(NAMES[k].lower())
    if worst:
        cautions.append(f"Here the simplest guess, the first mast's wind carried unchanged, did as well or better in the mean or in the cube than: {', '.join(worst)}. "
                        "Such a model adds nothing these masts can see: find out why before relying on it between them.")
    for p in pairs:
        v = p["models"]["linear"]
        if abs(v["mean_pct"]) < 2.0 and v["sector_rms_pct"] > 8.0:
            cautions.append(f"{p['from']} to {p['to']}: the linear model's mean is within 2 %, but its ratios by direction are {v['sector_rms_pct']:.0f} % off. Errors that cancel are not skill.")
    if any(max(p["steep_from_pct"], p["steep_to_pct"]) > 5.0 for p in pairs):
        cautions.append("Steep ground lies round at least one mast: linear models are not meant for it, and neither is one roughness for the map.")
    if len(pairs) < 6:
        cautions.append(f"{len(pairs)} predictions from {len(masts)} masts: narrow evidence, about these masts only.")
    skipped = list(dict.fromkeys(skipped))
    best = min(engines, key=lambda k: s[k]["cube_mae_pct"])
    return {
        "headline": f"{len(pairs)} predictions between {len(masts)} masts. Carried unchanged, the mean wind is {u['mean_mae_pct']:.1f} % off and the cube {u['cube_mae_pct']:.1f} %; "
                    + "; ".join(f"{NAMES[k].lower()} {s[k]['mean_mae_pct']:.1f} % and {s[k]['cube_mae_pct']:.1f} %" for k in engines) + ".",
        "tiles": [{"k": "Predictions", "v": str(len(pairs)), "s": f"{len(masts)} masts, {height:g} m"}] +
                 [{"k": NAMES[k], "v": f"{v['mean_mae_pct']:.1f} %", "s": f"mean wind; cube {v['cube_mae_pct']:.1f} %"} for k, v in s.items()],
        "tables": tables, "cautions": cautions,
        "notes": ["Same records at both masts: season and gaps play no part in the errors.", "The directions are taken as the files give them. A vane that is off feeds every model the wrong wind: the project's long-term step sets each mast's directions against a reanalysis.", "The cube of the speed stands for the energy in the wind. An error in it is about three times that of the speed when nothing else is wrong.",
                  *([f"Left out: {'; '.join(skipped)}."] if skipped else []), *([fields.GWA_CREDIT] if "atlas" in engines else [])],
        "files": [{"file": "pairs.csv", "what": "Every pair with every figure"}, {"file": "sectors.csv", "what": "Measured and modelled ratios by direction"}],
        "data": {"summary": s, "names": {k: NAMES[k] for k in s}, "pairs": pairs, "skipped": skipped, "lowest_cube_error": best}, "models_used": [f"flow:{k}" for k in engines],
    }


def _per_degree(lat: float) -> tuple:
    from ..terrain import metres_per_degree  # noqa: PLC0415
    return metres_per_degree(lat)


register(Tool(
    "mast_cross_check", "Test the flow models on your masts", "Design",
    "Each mast predicts the others with every flow model, on the records they share: errors in the mean wind, in its cube and by direction, beside the wind carried unchanged.",
    [Param("masts", "Mast list (CSV)", "file", required=True, help="Columns name, lat, lon, file; direction_offset_deg turns a mast's directions, where its vane is known to be off. The file is a mast analysis's timeseries_by_height.csv, its folder, or your own CSV with ws_80m and wd_78m."),
     Param("height_m", "Height every mast measured", "number", default=80.0, unit="m", low=5, high=300),
     Param("terrain", "Terrain heights", "choice", default="srtm", choices=("srtm", "flat", "invented hill"), help="srtm: downloaded once (NASA/USGS) and kept. The invented hill belongs to the example."),
     Param("fetch_landcover", "Download land cover for the roughness model", "bool", default=False, help="ESA WorldCover, a few MB for each mast, kept on this computer."),
     Param("landcover", "Or your own land-cover file", "file", help="A GeoTIFF that reaches 20 km beyond the masts."),
     Param("table", "Your own table of roughness lengths", "file", advanced=True),
     Param("atlas_dir", "Folder with Global Wind Atlas files", "folder", help="To test the atlas pattern too."),
     Param("windninja", "Also WindNinja", "bool", default=False, help="Where the program WindNinja is installed: some minutes for each mast.", advanced=True),
     Param("z0_m", "Roughness length for the linear model", "number", default=0.05, unit="m", low=0.0002, high=2.0, advanced=True),
     Param("max_km", "Longest distance between two masts", "number", default=30.0, unit="km", low=0.1, high=60, advanced=True)],
    run, gives="Errors of each flow model at every mast, beside the wind carried unchanged, and the ratios by direction in a file.", label="Experimental", example=_example))
