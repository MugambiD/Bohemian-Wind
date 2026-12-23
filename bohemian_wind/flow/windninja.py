"""WindNinja as an outside flow model: mass-conserving wind over terrain, run as a separate program.

WindNinja was written at the Missoula Fire Sciences Laboratory of the US Forest Service (Forthofer, Butler and
Wagenbrenner 2014, Int. J. Wildland Fire 23). Its own part is in the public domain; additions are under a BSD
licence. Bohemian Wind does not ship it and holds none of its code: when it is installed on the computer, this
module writes the terrain to a file, starts WindNinja's command-line program once for each wind direction and reads
the grids it writes.

What it does: it starts from a uniform wind with a logarithmic profile over the ground and changes it as little as
possible so that air is neither made nor lost over the terrain. It is quick and stands steep ground without failing.
What it does not do: it solves no momentum equation. Air does not separate behind a ridge, no pressure field slows
it in front of one, and speed-up over a crest is only what the squeezing of the air gives. Its momentum solver, its
daily slope winds and its stability option are not used here.

It was made for the wind near the ground in fire weather, not for hub heights over a year. Set it beside another
model. [COMPLIANCE] A developer screening model. Not an accredited or bankable flow model.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from .. import models as _models
from .fields import FlowContext, FlowError, FlowResult

VEGETATION = ((0.03, "grass"), (0.25, "brush"), (99.0, "trees"))      # by roughness length, up to (metres)
INPUT_HEIGHT_M, INPUT_SPEED = 100.0, 10.0
MAX_CELLS = 200                       # cells across the map WindNinja is asked for
CREDIT = "WindNinja (US Forest Service, Missoula Fire Sciences Laboratory), run as a separate program."


def find() -> Path | None:
    """WindNinja's command-line program: BW_WINDNINJA (the file or its folder), the PATH, or the usual Windows folder."""
    exe = "WindNinja_cli.exe" if os.name == "nt" else "WindNinja_cli"
    given = os.environ.get("BW_WINDNINJA")
    if given:
        for p in (Path(given), Path(given) / exe, Path(given) / "bin" / exe):
            if p.is_file():
                return p
    found = shutil.which("WindNinja_cli")
    if found:
        return Path(found)
    if os.name == "nt":
        for root in (Path("C:/WindNinja"), Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "WindNinja"):
            hits = sorted(root.glob("WindNinja-*/bin/WindNinja_cli.exe"))
            if hits:
                return hits[-1]
    return None


def version(exe: Path | None = None) -> str:
    exe = exe or find()
    if exe is None:
        return ""
    try:
        out = subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=30, env=_env(exe), check=False).stdout
        m = re.search(r"\d+\.\d+(\.\d+)?", out)
        return m.group(0) if m else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _env(exe: Path) -> dict:
    env = dict(os.environ)
    if not env.get("WINDNINJA_DATA"):
        for p in (exe.parent.parent / "share" / "windninja", exe.parent.parent / "data"):
            if (p / "date_time_zonespec.csv").is_file():
                env["WINDNINJA_DATA"] = str(p)
    return env


def write_terrain(grid, path: Path) -> None:
    """The terrain as an ESRI ASCII grid in metres round the reference point, with a transverse Mercator projection
    centred there."""
    res = grid.res
    with open(path, "w", encoding="ascii", newline="\n") as fh:
        fh.write(f"ncols {grid.x.size}\nnrows {grid.y.size}\nxllcorner {grid.x[0] - res / 2:.3f}\nyllcorner {grid.y[0] - res / 2:.3f}\ncellsize {res:.6f}\nNODATA_value -9999\n")
        np.savetxt(fh, np.nan_to_num(grid.elev)[::-1], fmt="%.2f")
    path.with_suffix(".prj").write_text(
        'PROJCS["Local",GEOGCS["GCS_WGS_1984",DATUM["D_WGS_1984",SPHEROID["WGS_1984",6378137.0,298.257223563]],PRIMEM["Greenwich",0.0],'
        f'UNIT["Degree",0.0174532925199433]],PROJECTION["Transverse_Mercator"],PARAMETER["False_Easting",0.0],PARAMETER["False_Northing",0.0],'
        f'PARAMETER["Central_Meridian",{grid.lon0:.8f}],PARAMETER["Scale_Factor",1.0],PARAMETER["Latitude_Of_Origin",{grid.lat0:.8f}],UNIT["Meter",1.0]]', encoding="ascii")


def read_ascii(path: Path) -> tuple:
    """(x, y, values south to north) of an ESRI ASCII grid."""
    with open(path, encoding="ascii", errors="replace") as fh:
        head = {}
        for _ in range(6):
            k, v = fh.readline().split()[:2]
            head[k.lower()] = float(v)
        a = np.loadtxt(fh)
    a = np.where(a == head.get("nodata_value", -9999.0), np.nan, a)[::-1]
    c = head["cellsize"]
    return head["xllcorner"] + (np.arange(a.shape[1]) + 0.5) * c, head["yllcorner"] + (np.arange(a.shape[0]) + 0.5) * c, a


def command(exe: Path, terrain: Path, out: Path, direction: float, height_m: float, z0_m: float, mesh_m: float, threads: int) -> list:
    veg = next(name for limit, name in VEGETATION if z0_m <= limit)
    return [str(exe), "--num_threads", str(threads), "--elevation_file", str(terrain), "--initialization_method", "domainAverageInitialization",
            "--input_speed", f"{INPUT_SPEED:g}", "--input_speed_units", "mps", "--output_speed_units", "mps", "--input_direction", f"{direction % 360.0:.2f}",
            "--input_wind_height", f"{INPUT_HEIGHT_M:g}", "--units_input_wind_height", "m", "--output_wind_height", f"{height_m:g}", "--units_output_wind_height", "m",
            "--vegetation", veg, "--mesh_resolution", f"{mesh_m:g}", "--units_mesh_resolution", "m", "--write_ascii_output", "true",
            "--ascii_out_resolution", f"{mesh_m:g}", "--units_ascii_out_resolution", "m", "--output_path", str(out)]


def run_direction(exe: Path, terrain: Path, work: Path, direction: float, height_m: float, z0_m: float, mesh_m: float, threads: int, timeout: float = 3600.0) -> tuple:
    out = work / f"d{int(round(direction * 10)):04d}"
    out.mkdir(parents=True, exist_ok=True)
    flags = 0x08000000 if os.name == "nt" else 0
    try:
        p = subprocess.run(command(exe, terrain, out, direction, height_m, z0_m, mesh_m, threads), capture_output=True, text=True, timeout=timeout, env=_env(exe), cwd=str(out),
                           creationflags=flags, check=False)
    except (OSError, subprocess.SubprocessError) as e:
        raise FlowError(f"WindNinja could not be run: {e}") from e
    hits = sorted(out.glob("*_vel.asc"))
    if p.returncode != 0 or not hits:
        tail = " ".join((p.stdout + p.stderr).strip().splitlines()[-3:])
        raise FlowError(f"WindNinja gave no result for the wind from {direction:.0f}°: {tail}")
    return read_ascii(hits[-1])


def _flow(c: FlowContext) -> FlowResult:
    import tempfile  # noqa: PLC0415

    from scipy.interpolate import RegularGridInterpolator  # noqa: PLC0415
    exe = find()
    if exe is None:
        raise FlowError("WindNinja was not found on this computer.")
    grid = c.grid
    mesh = float((c.settings or {}).get("mesh_m") or max(grid.res, (grid.x[-1] - grid.x[0]) / MAX_CELLS))
    work = Path(tempfile.mkdtemp(prefix="bw-ninja-"))
    X, Y = np.meshgrid(np.asarray(grid.x), np.asarray(grid.y))
    ratio = np.empty((len(c.centres),) + grid.shape)
    try:
        write_terrain(grid, work / "terrain.asc")
        for i, d in enumerate(np.asarray(c.centres, dtype=float)):
            x, y, v = run_direction(exe, work / "terrain.asc", work, float(d), c.height_m, c.z0_m, mesh, max(1, (os.cpu_count() or 2) - 1))
            f = RegularGridInterpolator((y, x), np.where(np.isfinite(v), v, np.nanmean(v)), bounds_error=False, fill_value=None)
            here = float(f([[c.mast_xy[1], c.mast_xy[0]]])[0])
            ratio[i] = f((np.clip(Y, y[0], y[-1]), np.clip(X, x[0], x[-1]))) / here
    finally:
        shutil.rmtree(work, ignore_errors=True)
    veg = next(name for limit, name in VEGETATION if c.z0_m <= limit)
    return FlowResult(ratio, grid, c.keep_half_m,
                      [f"WindNinja {version(exe)}: conservation of mass over the terrain, {mesh:g} m mesh, vegetation '{veg}' everywhere, neutral air. No flow separation, "
                       "no slope winds.", CREDIT],
                      ["WindNinja's mass-conserving solver was made for the wind near the ground. At hub height it tends to give small speed-ups over ridges and none of the shelter behind them."])


_models.register(_models.Model(
    "windninja", "flow", "WindNinja (mass-conserving, outside program)",
    "A uniform wind changed as little as possible so that mass is conserved over the terrain (Forthofer and others, 2014), one run per wind direction.",
    "Terrain grid, a vegetation type taken from the roughness length; WindNinja installed on the computer.",
    "Neutral air; no momentum, so no separation behind ridges; made for wind near the ground.", "About a minute for twelve directions.",
    "WindNinja is in the public domain (US Government work) with BSD additions; it runs as a separate program and is not shipped", "https://github.com/firelab/windninja",
    label="Experimental", evidence_ref="docs/validation/flow-models.md", evidence="Flat ground gives the reference wind everywhere. Between the turbines of two hilly farms its error was 11 and 31 % smaller than taking the wind as "
    "the same everywhere; far too weak on the top of the Askervein hill (docs/validation/flow-models.md).",
    bundled=False, version=lambda: version(), available=lambda: (True, "") if find() else (False, "WindNinja was not found on this computer"), adapter=_flow))
