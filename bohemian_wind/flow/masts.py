"""A list of masts with their series, as the flow tests and the map tied to several masts read it.

The list is a CSV with the columns name, lat, lon and file; direction_offset_deg turns a mast's directions where its vane
is known to be off. A file is a mast analysis's timeseries_by_height.csv, the folder of a run or a project, or a table with a
time column, wind speeds named ws_80m and directions named wd_78m.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .. import tables
from .crosscheck import CrossCheckError, Mast

HEIGHT_TOL_M = 3.0


def _series_file(where: Path) -> Path:
    """The program's series by height: a file as given, or the newest one in a run's or a project's folder."""
    if where.is_file():
        return where
    if where.is_dir():
        hits = sorted(where.glob("timeseries_by_height.csv")) or sorted(where.glob("runs/*/timeseries_by_height.csv"), key=lambda p: p.stat().st_mtime)
        if hits:
            return hits[-1]
    raise CrossCheckError(f"No series was found at {where}: give a CSV with a time column, wind speeds named ws_80m and directions named wd_78m, or a folder of a mast analysis.")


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


def files(path) -> list:
    """The list itself and every series it names, for a mark of what a result was made from. Files that are not there are left out."""
    path, out = Path(path), []
    if not path.is_file():
        return out
    out.append(path)
    try:
        for r in tables.rows(path):
            if r.get("file"):
                f = Path(r["file"]).expanduser()
                out.append(_series_file(f if f.is_absolute() else path.parent / f))
    except (CrossCheckError, tables.TableError, OSError):
        pass
    return out


def series(where, height: float, name: str = "") -> tuple:
    """(wind speed, direction, the height the speed was measured at) of one mast, nearest to the height asked for."""
    f = _series_file(Path(where))
    df = pd.read_csv(tables.source(f), index_col=0)
    df.index = pd.DatetimeIndex(tables.times(df.index, f.name))
    h, wc = _nearest(df.columns, "ws_", height)
    _, dc = _nearest(df.columns, "wd_", height)
    if wc is None or dc is None:
        raise CrossCheckError(f"{f.name} ({name or 'a mast'}) needs a wind speed column (ws_80m) and a direction column (wd_78m).")
    if abs(h - height) > HEIGHT_TOL_M:
        raise CrossCheckError(f"{name or f.name} has no wind speed within {HEIGHT_TOL_M:g} m of {height:g} m: the nearest is {h:g} m. Choose a height that every mast measured: "
                              "carrying one of them up first would test the shear, not the flow model.")
    df = df[df.index.notna()]
    df = df[~df.index.duplicated()].sort_index()
    return pd.to_numeric(df[wc], errors="coerce"), pd.to_numeric(df[dc], errors="coerce"), h


def read_masts(path, height: float, least: int = 2) -> list:
    rows, here = tables.rows(path), Path(path).parent
    need = {"name", "lat", "lon", "file"}
    if not rows or not need <= set(rows[0]):
        raise CrossCheckError(f"{Path(path).name} needs the columns name, lat, lon and file, one row a mast.")
    out = []
    for i, r in enumerate(rows, 2):
        f = Path(r["file"]).expanduser()
        try:
            lat, lon = float(r["lat"]), float(r["lon"])
            ws, wd, h = series(f if f.is_absolute() else here / f, height, r["name"])
        except ValueError as e:
            raise CrossCheckError(f"{Path(path).name}, line {i}: {e}") from e
        try:
            turn = float(r.get("direction_offset_deg") or 0.0)
        except ValueError as e:
            raise CrossCheckError(f"{Path(path).name}, line {i}: direction_offset_deg must be a number of degrees.") from e
        out.append(Mast(r["name"], lat, lon, h, ws, (wd + turn) % 360.0, turn))
    if len(out) < least:
        raise CrossCheckError("Two masts or more are needed: one predicts, the other judges.")
    return out
