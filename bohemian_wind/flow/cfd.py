"""CFD wind map: steady RANS with OpenFOAM, run as a separate program.

OpenFOAM is free software from OpenCFD Ltd (www.openfoam.com) under the GNU General Public License, version 3.
Bohemian Wind does not include or link any of its code. It writes an OpenFOAM case as text files, starts
OpenFOAM's own programs (blockMesh, postProcess, simpleFoam) as separate processes and reads their result files
back. OpenFOAM(R) is a registered trade mark of OpenCFD Ltd; this software is not approved or endorsed by OpenCFD.

Method, for each wind direction sector:
1. A square domain turned so that the wind blows along +x. The map area sits in the middle at the chosen cell
   size; round it a buffer whose cells grow outwards and whose terrain is blended to flat towards the edges, so
   the wind enters over level ground.
2. A terrain-following mesh of hexahedra: blockMesh builds the topology of one structured block, and the points
   are then moved onto the terrain, with layers that grow geometrically from a first cell of a few metres up to a
   flat top well above the highest ground.
3. Steady RANS, k-epsilon with the constants of a neutral atmospheric surface layer; logarithmic inflow
   (Richards and Hoxey 1993); rough-wall functions with one roughness length; symmetry at the top and the sides.
4. The wind speed at a set of heights above ground is read column by column and interpolated onto the map grid.
   Every result is a ratio to the speed at the mast at the same height, as for the other engines.

Stops at: one roughness length everywhere, neutral stability, no forest canopy, no Coriolis turning, no thermal
effects. Steady RANS resolves separation behind steep ridges only roughly.
[COMPLIANCE] A developer screening model. Not an accredited or bankable flow study; complex-terrain flow modelling
for financing belongs with an independent assessor.
"""
from __future__ import annotations

import concurrent.futures as cf
import contextlib
import ctypes
import gzip
import json
import math
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

import numpy as np

from .. import jsonout
from ..terrain import Grid
from . import procs

KAPPA, CMU = 0.41, 0.09
U_REF, Z_REF = 10.0, 100.0         # the inflow's speed at its reference height: ratios do not depend on it
STABILITY_ITERATIONS = 100     # results are written this often; the last two are compared
STABLE_PCT = 0.5               # the speeds round hub height moved less than this over the last STABILITY_ITERATIONS
PROGRESS_EVERY_S = 300.0       # how often a long run says where it is
MIN_ITERATIONS = 500           # a run that is steady after this many iterations ends there ...
EARLY_STOP_PCT = 0.2           # ... when the wind round hub height moved less than this over the last STABILITY_ITERATIONS
HEIGHTS = (10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120, 130, 140, 150, 160, 180, 200, 250)
VERSION = 1                        # of what a stored CFD result holds
CREDIT = ("CFD: OpenFOAM, free software from OpenCFD Ltd under the GNU General Public License v3 (source code at "
          "www.openfoam.com), run as a separate program. OpenFOAM is a registered trade mark of OpenCFD Ltd; this "
          "software is not approved or endorsed by OpenCFD Ltd.")
RESOLUTIONS = {"quick": 200.0, "standard": 100.0, "fine": 50.0}
PROGRAMS = ("blockMesh", "simpleFoam")


class CfdError(RuntimeError):
    pass


@dataclass
class Settings:
    cell_m: float = 100.0              # horizontal cell size over the map area
    buffer_m: float | None = None      # buffer round the map area (default: 40 % of the half-width, at least 3 km)
    growth: float = 1.12               # cell growth across the buffer
    max_cell_m: float = 600.0
    layers: int = 30
    first_layer_m: float = 4.0
    top_above_m: float = 2500.0        # flat top this far above the highest ground
    z0_m: float = 0.05
    iterations: int = 1200
    workers: int | None = None         # sectors run side by side (default: side_by_side, which leaves the computer usable)

    def as_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------- finding OpenFOAM

def find_openfoam() -> dict | None:
    """Where OpenFOAM's programs are, and the environment they need: {"bin", "env", "label"}; None when not found.
    Looked for in order: BW_OPENFOAM_DIR (the setup program puts a copy next to the application), the programs on
    the PATH (a Linux package), and the usual Linux install folders."""
    env = dict(os.environ)
    exe = ".exe" if os.name == "nt" else ""
    roots = []
    if env.get("BW_OPENFOAM_DIR"):
        roots.append(Path(env["BW_OPENFOAM_DIR"]))
    here = Path(sys.executable).resolve().parent
    roots += [here / "openfoam", here.parent / "openfoam"]
    for root in roots:
        bins = [root / "bin", root / "platforms" / "win64MingwDPInt32Opt" / "bin", root]
        for b in bins:
            if (b / f"simpleFoam{exe}").is_file():
                of = _windows_env(root, b, env) if os.name == "nt" else {"bin": str(b), "env": env, "label": str(root)}
                vfile = root / "VERSION"
                of["version"] = vfile.read_text(encoding="utf-8").strip() if vfile.is_file() else of["env"].get("WM_PROJECT_VERSION", "")
                return of
    found = shutil.which("simpleFoam")
    if found:
        e = _source_bashrc(env)
        return {"bin": str(Path(found).parent), "env": e, "label": found, "version": e.get("WM_PROJECT_VERSION", "")}
    for bashrc in sorted(Path("/usr/lib/openfoam").glob("openfoam*/etc/bashrc")) + sorted(Path("/opt").glob("OpenFOAM*/etc/bashrc")):
        e = _source_bashrc(env, bashrc)
        b = shutil.which("simpleFoam", path=e.get("PATH"))
        if b:
            return {"bin": str(Path(b).parent), "env": e, "label": str(bashrc.parents[1]), "version": e.get("WM_PROJECT_VERSION", "")}
    return None


def release(of: dict | None) -> int:
    """OpenFOAM.com release as a number (v2606 -> 2606); 0 when unknown. From v2006 the rough-wall function for the
    atmosphere lives in its own library under another name."""
    m = re.search(r"(\d{4})", str((of or {}).get("version") or ""))
    return int(m.group(1)) if m else 0


def _source_bashrc(env: dict, bashrc: Path | None = None) -> dict:
    """The environment after OpenFOAM's bashrc (Linux). The Debian package needs WM_PROJECT_DIR for its etc files."""
    cands = [bashrc] if bashrc else [Path("/usr/share/openfoam/etc/bashrc")]
    for rc in cands:
        if rc and rc.is_file():
            try:
                out = subprocess.run(["bash", "-c", f". '{rc}' >/dev/null 2>&1; env -0"], capture_output=True, timeout=60,
                                     env=env, check=False).stdout
                return dict(kv.split("=", 1) for kv in out.decode("utf-8", "replace").split("\0") if "=" in kv)
            except (OSError, subprocess.SubprocessError):
                pass
    return env


def _windows_env(root: Path, bindir: Path, env: dict) -> dict:
    """The variables the MinGW build of OpenFOAM reads, set without its own batch files."""
    e = dict(env)
    e["WM_PROJECT_DIR"] = str(root)
    e["WM_PROJECT"] = "OpenFOAM"
    e["FOAM_ETC"] = str(root / "etc")
    libs = [p for p in (root / "platforms" / "win64MingwDPInt32Opt" / "lib", root / "lib", root / "bin", bindir) if p.is_dir()]
    for sub in ("dummy", "msmpi", "sys-mpi"):
        for base in list(libs):
            if (base / sub).is_dir():
                libs.append(base / sub)
    e["PATH"] = os.pathsep.join([str(bindir)] + [str(p) for p in libs] + [env.get("PATH", "")])
    e["FOAM_LIBBIN"] = str(libs[0]) if libs else str(bindir)
    e.setdefault("HOME", str(Path.home()))
    vfile = root / "VERSION"
    if vfile.is_file():
        e["WM_PROJECT_VERSION"] = vfile.read_text(encoding="utf-8").strip()
    return {"bin": str(bindir), "env": e, "label": str(root)}


def available() -> bool:
    return find_openfoam() is not None


# ---------------------------------------------------------------- geometry

def axis_nodes(core_half: float, cell: float, total_half: float, growth: float, max_cell: float) -> np.ndarray:
    """Node positions along one axis: uniform cells over -core_half..core_half, then cells growing outwards to
    total_half."""
    n_core = max(2, int(math.ceil(2 * core_half / cell)))
    core = np.linspace(-core_half, core_half, n_core + 1)
    out, x, d = [], core_half, cell
    while x < total_half - 1e-6:
        d = min(d * growth, max_cell)
        x = min(x + d, total_half)
        if total_half - x < 0.3 * d:
            x = total_half
        out.append(x)
    side = np.array(out)
    return np.concatenate([-side[::-1], core, side])


def layer_fractions(n: int, first: float, height: float) -> np.ndarray:
    """n + 1 fractions from 0 to 1 whose first step is first/height and whose steps grow by a constant ratio."""
    if first * n >= height:
        return np.linspace(0.0, 1.0, n + 1)
    lo, hi = 1.0 + 1e-9, 2.0
    for _ in range(200):
        r = 0.5 * (lo + hi)
        if first * (r ** n - 1) / (r - 1) > height:
            hi = r
        else:
            lo = r
    steps = first * r ** np.arange(n)
    z = np.concatenate([[0.0], np.cumsum(steps)])
    return z / z[-1]


def frame(direction_deg: float) -> tuple:
    """Unit vectors (east, north) of the turned frame: e1 along the wind (it comes from direction_deg), e2 to its
    left."""
    t = math.radians(direction_deg)
    e1 = np.array([-math.sin(t), -math.cos(t)])
    e2 = np.array([math.cos(t), -math.sin(t)])
    return e1, e2


@dataclass
class Mesh:
    xs: np.ndarray            # node positions along the wind (turned frame)
    ys: np.ndarray            # across
    ground: np.ndarray        # [j, i] node ground, metres above the base level
    fractions: np.ndarray     # layer fractions, k = 0..nk
    top: float                # height of the flat top above the base level
    base: float               # metres above sea level of the base level (the flat ground at the inflow)
    direction_deg: float
    core_half: float

    @property
    def shape(self) -> tuple:  # cells: (nk, nj, ni)
        return len(self.fractions) - 1, len(self.ys) - 1, len(self.xs) - 1

    def points(self) -> np.ndarray:
        """[k, j, i, 3] in blockMesh's order: i fastest, then j, then k."""
        nz = len(self.fractions)
        g = self.ground[None, :, :]
        z = g + (self.top - g) * self.fractions[:, None, None]
        X = np.broadcast_to(self.xs[None, None, :], z.shape)
        Y = np.broadcast_to(self.ys[None, :, None], z.shape)
        return np.stack([X, Y, z], axis=-1).reshape(nz, len(self.ys), len(self.xs), 3)


def build_mesh(grid: Grid, direction_deg: float, core_half: float, s: Settings) -> Mesh:
    buffer = s.buffer_m if s.buffer_m is not None else max(3000.0, 0.4 * core_half)
    total = core_half + buffer
    xs = axis_nodes(core_half, s.cell_m, total, s.growth, s.max_cell_m)
    ys = xs.copy()
    e1, e2 = frame(direction_deg)
    XP, YP = np.meshgrid(xs, ys)                     # [j, i]
    wx, wy = XP * e1[0] + YP * e2[0], XP * e1[1] + YP * e2[1]
    terr = np.asarray(grid.sample(wx, wy), dtype=float)
    r0, c0 = grid.crop_slices(core_half)
    base = float(np.median(grid.elev[r0, c0]))
    d = np.maximum(np.abs(XP), np.abs(YP)) - core_half
    w = np.where(d <= 0, 1.0, 0.5 * (1 + np.cos(np.pi * np.clip(d / buffer, 0, 1))))
    ground = w * (terr - base)
    top = float(ground.max()) + s.top_above_m
    fr = layer_fractions(s.layers, s.first_layer_m, top - float(np.median(ground)))
    return Mesh(xs=xs, ys=ys, ground=ground, fractions=fr, top=top, base=base, direction_deg=float(direction_deg),
                core_half=core_half)


# ---------------------------------------------------------------- the case files

def _header(cls: str, obj: str, location: str = "") -> str:
    loc = f' location "{location}";' if location else ""
    return f"FoamFile {{ version 2.0; format ascii; class {cls};{loc} object {obj}; }}\n"


def _u_star(z0: float) -> float:
    return KAPPA * U_REF / math.log((Z_REF + z0) / z0)


def write_case(case: Path, mesh: Mesh, s: Settings, of: dict | None = None) -> None:
    case = Path(case)
    libs = "libs (atmosphericModels);\n" if release(of) >= 2006 else ""
    for sub in ("system", "constant", "0"):
        (case / sub).mkdir(parents=True, exist_ok=True)
    nk, nj, ni = mesh.shape
    (case / "system" / "blockMeshDict").write_text(_header("dictionary", "blockMeshDict") + f"""convertToMeters 1;
vertices ( (0 0 0) (1 0 0) (1 1 0) (0 1 0) (0 0 1) (1 0 1) (1 1 1) (0 1 1) );
blocks ( hex (0 1 2 3 4 5 6 7) ({ni} {nj} {nk}) simpleGrading (1 1 1) );
boundary (
  inlet {{ type patch; faces ((0 4 7 3)); }}
  outlet {{ type patch; faces ((1 2 6 5)); }}
  ground {{ type wall; faces ((0 3 2 1)); }}
  top {{ type symmetry; faces ((4 5 6 7)); }}
  sides {{ type symmetry; faces ((0 1 5 4) (3 7 6 2)); }}
);
""")
    (case / "system" / "controlDict").write_text(_header("dictionary", "controlDict") + f"""application simpleFoam;
startFrom latestTime; startTime 0; stopAt endTime; endTime {int(s.iterations)}; deltaT 1;
writeControl timeStep; writeInterval {STABILITY_ITERATIONS}; purgeWrite 2;
writeFormat ascii; writePrecision 7; writeCompression on; timeFormat general; timePrecision 6; runTimeModifiable false;
{libs}""")
    (case / "system" / "fvSchemes").write_text(_header("dictionary", "fvSchemes") + """ddtSchemes { default steadyState; }
gradSchemes { default Gauss linear; grad(U) cellLimited Gauss linear 1; grad(k) cellLimited Gauss linear 1; grad(epsilon) cellLimited Gauss linear 1; }
divSchemes {
  default none;
  div(phi,U) bounded Gauss linearUpwind grad(U);
  div(phi,k) bounded Gauss upwind;
  div(phi,epsilon) bounded Gauss upwind;
  div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear limited corrected 0.5; }
interpolationSchemes { default linear; }
snGradSchemes { default limited corrected 0.5; }
wallDist { method meshWave; }
""")
    (case / "system" / "fvSolution").write_text(_header("dictionary", "fvSolution") + """solvers {
  p { solver GAMG; smoother GaussSeidel; tolerance 1e-7; relTol 0.05; }
  "(U|k|epsilon)" { solver smoothSolver; smoother symGaussSeidel; tolerance 1e-7; relTol 0.1; }
}
SIMPLE {
  nNonOrthogonalCorrectors 1; consistent yes;
  residualControl { p 2e-4; U 2e-5; "(k|epsilon)" 2e-5; }
}
relaxationFactors { equations { U 0.7; ".*" 0.5; } fields { p 0.5; } }
""")
    (case / "constant" / "transportProperties").write_text(_header("dictionary", "transportProperties")
                                                           + "transportModel Newtonian;\nnu 1.5e-05;\n")
    (case / "constant" / "turbulenceProperties").write_text(_header("dictionary", "turbulenceProperties") + """simulationType RAS;
RAS { RASModel kEpsilon; turbulence on; printCoeffs on;
  kEpsilonCoeffs { Cmu 0.09; C1 1.44; C2 1.92; C3 0; sigmak 1.0; sigmaEps 1.17; } }
""")


def write_points(case: Path, mesh: Mesh) -> None:
    pts = mesh.points().reshape(-1, 3)
    body = "\n".join(f"({x:.3f} {y:.3f} {z:.3f})" for x, y, z in pts)
    with gzip.open(Path(case) / "constant" / "polyMesh" / "points.gz", "wt", encoding="ascii") as fh:
        fh.write(_header("vectorField", "points", "constant/polyMesh") + f"{len(pts)}\n(\n{body}\n)\n")
    plain = Path(case) / "constant" / "polyMesh" / "points"
    if plain.is_file():
        plain.unlink()


def _text(path: Path) -> str:
    """A file OpenFOAM wrote, plain or compressed."""
    p = Path(path)
    if p.is_file():
        return p.read_text(encoding="utf-8", errors="replace")
    if Path(str(p) + ".gz").is_file():
        with gzip.open(str(p) + ".gz", "rt", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    raise CfdError(f"{p.name} was not written")


def _read_list(path: Path, kind: str) -> tuple:
    """(internal values, {patch: values}) of an OpenFOAM field file, ascii, plain or gzip."""
    p = Path(path)
    txt = _text(p)

    def parse(block: str, n: int) -> np.ndarray:
        if kind == "vector":
            v = np.array(block.replace("(", " ").replace(")", " ").split(), dtype=float)
            return v[:3 * n].reshape(n, 3)
        return np.array(block.split()[:n], dtype=float)

    m = re.search(r"internalField\s+nonuniform\s+List<\w+>\s*(\d+)\s*\(", txt)
    if not m:
        raise CfdError(f"{p.name}: no field values found")
    n = int(m.group(1))
    start = m.end()
    end = txt.index("\n)", start) if kind == "vector" else txt.index(")", start)
    internal = parse(txt[start:end], n)
    patches = {}
    for pm in re.finditer(r"\n\s*(\w+)\s*\{[^{}]*?value\s+nonuniform\s+List<\w+>\s*(\d+)\s*\(", txt):
        nn = int(pm.group(2))
        s0 = pm.end()
        e0 = txt.index("\n)", s0) if kind == "vector" else txt.index(")", s0)
        patches[pm.group(1)] = parse(txt[s0:e0], nn)
    return internal, patches


def cell_heights(mesh: Mesh) -> np.ndarray:
    """[k, j, i] height of each cell centre above the ground under its column. blockMesh numbers the cells of one
    block i fastest, then j, then k, as it does the points."""
    nk, nj, ni = mesh.shape
    pts = mesh.points()
    zc = 0.125 * sum(pts[a:a + nk, b:b + nj, c:c + ni, 2] for a in (0, 1) for b in (0, 1) for c in (0, 1))
    g = mesh.ground
    gc = 0.25 * (g[:-1, :-1] + g[1:, :-1] + g[:-1, 1:] + g[1:, 1:])
    return zc - gc[None]


def patch_face_centres(case: Path, patch: str, mesh: Mesh) -> np.ndarray:
    """[face, 3] centres of one patch's faces in the order of the mesh files (read from them, so that no
    assumption about blockMesh's face order is needed)."""
    poly = Path(case) / "constant" / "polyMesh"
    b = _text(poly / "boundary")
    blk = re.search(patch + r"\s*\{([^{}]*)\}", b)
    if not blk:
        raise CfdError(f"patch {patch} not found in the mesh")
    n = int(re.search(r"nFaces\s+(\d+)", blk.group(1)).group(1))
    start = int(re.search(r"startFace\s+(\d+)", blk.group(1)).group(1))
    txt = _text(poly / "faces")
    m = re.search(r"\n(\d+)\s*\n\(\n", txt)
    lines = txt[m.end():].split("\n", start + n + 1)[start:start + n]
    idx = np.array(" ".join(ln[ln.index("(") + 1:ln.index(")")] for ln in lines).split(), dtype=np.int64).reshape(n, 4)
    pts = mesh.points().reshape(-1, 3)
    return pts[idx].mean(axis=1)


def write_fields(case: Path, mesh: Mesh, s: Settings, of: dict | None = None) -> None:
    """Initial and boundary fields. The inflow is the logarithmic profile over the flat ground at the inlet; the
    inside starts from the same profile over the local ground."""
    case = Path(case)
    hag = np.maximum(cell_heights(mesh), 0.1).ravel()
    z0, us = s.z0_m, _u_star(s.z0_m)
    k0 = us * us / math.sqrt(CMU)

    def prof(h):
        h = np.maximum(h, 0.1)
        return us / KAPPA * np.log((h + z0) / z0), us ** 3 / (KAPPA * (h + z0))

    ui, ei = prof(hag)
    inlet = patch_face_centres(case, "inlet", mesh)
    ub, eb = prof(inlet[:, 2] - 0.0)                          # the inlet's ground is the base level
    vec = lambda a: "\n".join(f"({v:.4f} 0 0)" for v in a)     # noqa: E731
    sca = lambda a: "\n".join(f"{v:.6g}" for v in a)           # noqa: E731

    def field(name, cls, dims, internal, bc):
        (case / "0" / name).write_text(_header(cls, name, "0") + f"dimensions {dims};\n{internal}\nboundaryField\n{{\n{bc}\n}}\n")

    sym = "  top { type symmetry; }\n  sides { type symmetry; }"
    field("U", "volVectorField", "[0 1 -1 0 0 0 0]", f"internalField nonuniform List<vector> {len(ui)}\n(\n{vec(ui)}\n);",
          f"  inlet {{ type fixedValue; value nonuniform List<vector> {len(ub)}\n(\n{vec(ub)}\n); }}\n"
          "  outlet { type inletOutlet; inletValue uniform (0 0 0); value uniform (0 0 0); }\n"
          "  ground { type noSlip; }\n" + sym)
    field("p", "volScalarField", "[0 2 -2 0 0 0 0]", "internalField uniform 0;",
          "  inlet { type zeroGradient; }\n  outlet { type fixedValue; value uniform 0; }\n  ground { type zeroGradient; }\n" + sym)
    field("k", "volScalarField", "[0 2 -2 0 0 0 0]", f"internalField uniform {k0:.6g};",
          f"  inlet {{ type fixedValue; value uniform {k0:.6g}; }}\n"
          f"  outlet {{ type inletOutlet; inletValue uniform {k0:.6g}; value uniform {k0:.6g}; }}\n"
          f"  ground {{ type kqRWallFunction; value uniform {k0:.6g}; }}\n" + sym)
    field("epsilon", "volScalarField", "[0 2 -3 0 0 0 0]", f"internalField nonuniform List<scalar> {len(ei)}\n(\n{sca(ei)}\n);",
          f"  inlet {{ type fixedValue; value nonuniform List<scalar> {len(eb)}\n(\n{sca(eb)}\n); }}\n"
          f"  outlet {{ type inletOutlet; inletValue uniform {float(eb.min()):.6g}; value uniform {float(eb.min()):.6g}; }}\n"
          f"  ground {{ type epsilonWallFunction; value uniform {float(ei.max()):.6g}; }}\n" + sym)
    field("nut", "volScalarField", "[0 2 -1 0 0 0 0]", "internalField uniform 0;",
          "  inlet { type calculated; value uniform 0; }\n  outlet { type calculated; value uniform 0; }\n"
          f"  ground {{ type {'atmNutkWallFunction' if release(of) >= 2006 else 'nutkAtmRoughWallFunction'}; z0 uniform {z0:g}; value uniform 0; }}\n" + sym)


# ---------------------------------------------------------------- running

def _last_iteration(log: Path) -> int | None:
    """The iteration a running solver has reached, from the end of its log."""
    try:
        with open(log, "rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 8192))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return None
    hits = re.findall(r"\nTime = (\d+)", tail)
    return int(hits[-1]) if hits else None


NO_WINDOW, BELOW_NORMAL = 0x08000000, 0x00004000               # Windows: no console flashing; every other program goes first
_READING = threading.Lock()                                    # one direction at a time is meshed or read in this program itself: its
                                                               # own page has to answer in between, and it would be no faster side by side


def _command(of: dict, case: Path, args: list) -> list:
    """The command of one OpenFOAM program. On Linux it starts through "nice", which hands over to it: below the
    priority of the programs the user works with, as BELOW_NORMAL does on Windows."""
    exe = Path(of["bin"]) / (args[0] + (".exe" if os.name == "nt" else ""))
    cmd = [str(exe) if exe.is_file() else args[0]] + args[1:] + ["-case", str(case)]
    nice = None if os.name == "nt" else shutil.which("nice")
    return [nice, "-n", "10", *cmd] if nice else cmd


_LIVE = {}                                                     # process number -> {"pid", "born", "program"}, of the solvers at work now
_LIVE_LOCK = threading.Lock()


def _note_live(p, name: str | None) -> None:
    """Keeps the list of this program's solvers, in memory and in the record that a stop from outside the page, the
    guard and the next start read. name None: it has ended."""
    with _LIVE_LOCK:
        if name is None:
            _LIVE.pop(p.pid, None)
        else:
            _LIVE[p.pid] = {"pid": p.pid, "born": procs.born(p.pid), "program": name}
        f = running_file()
        try:
            d = procs.read(f)
            if d is not None:
                procs.write(f, {**d, "solvers": [v for _, v in sorted(_LIVE.items())]})
        except OSError:
            pass                                               # the list is a help for ending them from outside, never a reason to fail


_WRITTEN = {}                                                  # process number and start -> megabytes written, of every solver of this run


def solvers_written_mb() -> float:
    return float(sum(_WRITTEN.values()))


def _start(of: dict, case: Path, args: list, out) -> subprocess.Popen:
    """Starts one OpenFOAM program: below the priority of the programs the user works with, tied to this program so
    that it ends with it, and written down."""
    flags = NO_WINDOW | BELOW_NORMAL if os.name == "nt" else 0
    p = subprocess.Popen(procs.tied(_command(of, case, args)), stdout=out, stderr=subprocess.STDOUT, env=of["env"], cwd=str(case), creationflags=flags)
    procs.bind(p)
    _note_live(p, args[0])
    return p


def outside(cmd: list, log: Path, env: dict, cwd: Path, timeout: float, stop=None) -> tuple:
    """Runs another solver program (WindNinja) under the same rules as OpenFOAM's: written down, ended with this
    program, and stopped when the user asks. (its exit code, what it said); CfdError "stopped" after a stop."""
    from .. import stopping  # noqa: PLC0415
    stop, asked = stop or stopping.current(), stop_file()
    flags = NO_WINDOW if os.name == "nt" else 0
    with open(log, "w", encoding="utf-8", errors="replace") as fh:
        p = subprocess.Popen(procs.tied([str(c) for c in cmd]), stdout=fh, stderr=subprocess.STDOUT, env=env, cwd=str(cwd), creationflags=flags)
        procs.bind(p)
        _note_live(p, Path(str(cmd[0])).stem)
        t0 = time.time()
        try:
            while p.poll() is None:
                if stop() or asked.is_file() or time.time() - t0 > timeout:
                    p.kill()
                    p.wait()
                    raise CfdError("stopped" if stop() or asked.is_file() else f"took longer than {hours_words(timeout / 3600.0)}")
                time.sleep(0.1)
        finally:
            _note_live(p, None)
    if stop() or asked.is_file():
        raise CfdError("stopped")
    return p.returncode, log.read_text(encoding="utf-8", errors="replace")


@contextlib.contextmanager
def session(what: str = "run", keep: bool = False):
    """The case folder of one piece of CFD work, and all that keeps its solvers from outliving the program: the record
    of the work, the guard that reads it when the program is gone, and the clean-up at the end, whatever the end."""
    work = work_folder()
    record, asked = running_file(), stop_file()
    me = {"pid": os.getpid(), "born": procs.born(os.getpid()), "started": time.strftime("%Y-%m-%d %H:%M:%S"), "what": what}
    guard = None
    try:
        record.parent.mkdir(parents=True, exist_ok=True)
        asked.unlink(missing_ok=True)                  # a stop left over from an earlier run is not meant for this one
        procs.write(work / OWNER, me)
        procs.write(record, {**me, "solvers": [], "work": str(work), "stop": asked.name})
        guard = procs.Guard(record)
    except OSError:
        pass
    try:
        yield work
    finally:
        try:
            if keep:
                (work / OWNER).unlink(missing_ok=True)
            else:
                procs.remove(work)
            for f in (record, asked):
                f.unlink(missing_ok=True)
        except OSError:
            pass
        if guard is not None:
            guard.close()


def _run(of: dict, case: Path, args: list, logname: str, timeout: float | None = None, stop=None, on_progress=None,
         check=None) -> str:
    """Runs one OpenFOAM program. check: called every half second while it runs; when it returns True the program
    is ended there (its last complete result is used) and no error is raised."""
    log = Path(case) / logname
    with open(log, "w", encoding="utf-8", errors="replace") as fh:
        p = _start(of, case, args, fh)
        try:
            t0 = last = time.time()
            while p.poll() is None:
                if stop is not None and stop():
                    p.kill()
                    p.wait()                                   # gone before its folder is cleared away
                    raise CfdError("stopped")
                if timeout and time.time() - t0 > timeout:
                    p.kill()
                    p.wait()
                    raise CfdError(f"{args[0]} took longer than {timeout / 3600:.1f} hours")
                if time.time() - last > PACE_EVERY_S:
                    last = time.time()
                    mb = procs.written_mb(p)
                    if mb is not None:
                        _WRITTEN[(p.pid, t0)] = mb
                    n = _last_iteration(log) if on_progress is not None else None
                    if n is not None:
                        on_progress(n)
                if check is not None and check():
                    p.kill()
                    p.wait()
                    return log.read_text(encoding="utf-8", errors="replace")
                time.sleep(0.5)
        finally:
            _note_live(p, None)
    if stop is not None and stop():                            # ended from outside the page (stop_from_outside): a stop, not a failure
        raise CfdError("stopped")
    text = log.read_text(encoding="utf-8", errors="replace")
    if p.returncode != 0 or "FOAM FATAL" in text:
        tail = "\n".join(text.strip().splitlines()[-12:])
        raise CfdError(f"{args[0]} failed:\n{tail}")
    return text


def residuals(log_text: str) -> dict:
    """Last initial residual of each solved field, the iterations run and whether the residual targets were met."""
    last = {}
    for m in re.finditer(r"Solving for (\w+), Initial residual = ([0-9.eE+-]+)", log_text):
        last[m.group(1)] = float(m.group(2))
    its = re.findall(r"\nTime = (\d+)", log_text)
    return {"residuals": last, "iterations": int(its[-1]) if its else 0,
            "converged": "SIMPLE solution converged" in log_text}


def run_sector(case: Path, grid: Grid, direction_deg: float, core_half: float, s: Settings, of: dict,
               heights=HEIGHTS, stop=None, on_progress=None) -> dict:
    """Mesh, solve and read one sector. Returns the speeds at `heights` above ground on the turned frame's
    column centres, and how the solution went."""
    case = Path(case)
    if case.exists():
        shutil.rmtree(case, ignore_errors=True)

    def go_on() -> None:
        if stop is not None and stop():
            raise CfdError("stopped")
    with _READING:
        go_on()
        mesh = build_mesh(grid, direction_deg, core_half, s)
        write_case(case, mesh, s, of)
    _run(of, case, ["blockMesh"], "log.blockMesh", 3600, stop)
    with _READING:
        go_on()
        write_points(case, mesh)
        write_fields(case, mesh, s, of)
    nk, nj, ni = mesh.shape
    hag = cell_heights(mesh)
    core = (np.abs(0.5 * (mesh.xs[1:] + mesh.xs[:-1]))[None, :] <= core_half) & (np.abs(0.5 * (mesh.ys[1:] + mesh.ys[:-1]))[:, None] <= core_half)
    hub = [i for i, h in enumerate(heights) if 60 <= h <= 160] or list(range(len(heights)))

    def column_speeds(tdir) -> np.ndarray:
        with _READING:
            go_on()
            U, _ = _read_list(tdir / "U", "vector")
            return at_heights(np.hypot(U[:, 0], U[:, 1]).reshape(nk, nj, ni), hag, heights)

    def time_dirs() -> list:
        return sorted((float(p.name), p) for p in case.iterdir() if p.is_dir() and re.fullmatch(r"\d+(\.\d+)?", p.name) and p.name != "0")

    def moved(a, b) -> float:
        """How much the wind round hub height changed between two results, over the map area (99th percentile, %)."""
        return 100.0 * float(np.percentile(np.abs(a[hub] / b[hub] - 1.0)[:, core], 99))

    seen = {"at": None, "speeds": None, "prev_at": None, "moved": None, "early": False}

    def steady_now() -> bool:
        """After each write (every STABILITY_ITERATIONS): compare with the one before; steady enough after
        MIN_ITERATIONS ends the run. Steep ground seldom meets the residual targets, but its wind settles."""
        ts = time_dirs()
        if not ts or ts[-1][0] == seen["at"]:
            return False
        t, tdir = ts[-1]
        it = _last_iteration(case / "log.simpleFoam")
        if it is None or it <= t:                       # the solver may still be writing this result
            return False
        try:
            sp = column_speeds(tdir)
        except (CfdError, OSError, ValueError):       # a stop asked for meanwhile is seen at the next look, half a second on
            return False
        if seen["speeds"] is not None:
            seen["moved"], seen["prev_at"] = moved(sp, seen["speeds"]), seen["at"]
        seen["at"], seen["speeds"] = t, sp
        if seen["moved"] is not None and t >= MIN_ITERATIONS and seen["moved"] < EARLY_STOP_PCT:
            seen["early"] = True
            return True
        return False

    t0 = time.time()
    text = _run(of, case, ["simpleFoam"], "log.simpleFoam", 48 * 3600, stop, on_progress, steady_now)
    info = residuals(text)
    info["seconds"] = round(time.time() - t0, 1)
    if seen["early"]:
        out = seen["speeds"]
        info["iterations"] = int(seen["at"])
        info["moved_pct"], info["moved_over"] = round(seen["moved"], 3), int(seen["at"] - seen["prev_at"])
        info["stopped_steady"] = True
    else:
        times = time_dirs()
        if not times:
            raise CfdError("simpleFoam wrote no result")
        out = column_speeds(times[-1][1])
        if len(times) > 1 and times[-1][0] > times[-2][0]:
            info["moved_pct"] = round(moved(out, column_speeds(times[-2][1])), 3)
            info["moved_over"] = int(times[-1][0] - times[-2][0])
        else:
            info["moved_pct"], info["moved_over"] = None, 0
        info["stopped_steady"] = False
    info["stable"] = bool(info["converged"] or (info["moved_pct"] is not None and info["moved_pct"] < STABLE_PCT))
    info.update({"direction_deg": float(direction_deg), "cells": int(nk * nj * ni), "shape": [nk, nj, ni]})
    return {"speeds": out, "xc": 0.5 * (mesh.xs[1:] + mesh.xs[:-1]), "yc": 0.5 * (mesh.ys[1:] + mesh.ys[:-1]),
            "info": info}


def at_heights(speed: np.ndarray, hag: np.ndarray, heights) -> np.ndarray:
    """The speed at each of `heights` above ground, column by column: straight lines between the cell centres, and the
    lowest or highest cell's speed beyond them. All columns at once, with the figures numpy.interp gives one by one."""
    nk = speed.shape[0]
    out = np.empty((len(heights),) + speed.shape[1:])
    for n, h in enumerate(heights):
        k = (hag <= h).sum(axis=0)                             # cells at or below this height in each column
        lo = np.clip(k - 1, 0, nk - 2)[None]
        x0, x1 = np.take_along_axis(hag, lo, 0)[0], np.take_along_axis(hag, lo + 1, 0)[0]
        f0, f1 = np.take_along_axis(speed, lo, 0)[0], np.take_along_axis(speed, lo + 1, 0)[0]
        mid = (f1 - f0) / (x1 - x0) * (h - x0) + f0
        out[n] = np.where(k == 0, speed[0], np.where(k >= nk, speed[nk - 1], mid))
    return out


def to_grid(sector: dict, direction_deg: float, grid: Grid) -> np.ndarray:
    """[height, row, col] speeds of one sector on the map grid: bilinear in the turned frame."""
    from scipy.interpolate import RegularGridInterpolator  # noqa: PLC0415
    e1, e2 = frame(direction_deg)
    X, Y = grid.mesh()
    xp, yp = X * e1[0] + Y * e1[1], X * e2[0] + Y * e2[1]
    pts = np.stack([yp.ravel(), xp.ravel()], axis=-1)
    out = np.empty((sector["speeds"].shape[0],) + grid.shape)
    for h in range(sector["speeds"].shape[0]):
        f = RegularGridInterpolator((sector["yc"], sector["xc"]), sector["speeds"][h], bounds_error=False, fill_value=None)
        out[h] = f(pts).reshape(grid.shape)
    return out


def memory_gb(free: bool = False) -> float:
    """Physical memory of this computer in GB, or what is free of it now (8 and 4 when it cannot be read). simpleFoam
    needs about 1.3 GB a million cells, so the memory as well as the processors sets how many sectors run side by side."""
    try:
        if os.name == "nt":
            import ctypes  # noqa: PLC0415

            class MS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
            m = MS()
            m.dwLength = ctypes.sizeof(MS)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return (m.ullAvailPhys if free else m.ullTotalPhys) / 1e9
        if free:                                      # what programs can have without swapping, the files kept in memory included
            hit = re.search(r"MemAvailable:\s+(\d+) kB", Path("/proc/meminfo").read_text())
            if hit:
                return int(hit.group(1)) * 1024 / 1e9
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_AVPHYS_PAGES" if free else "SC_PHYS_PAGES") / 1e9
    except (OSError, ValueError, AttributeError):
        return 4.0 if free else 8.0


CAREFUL_MOST = 4                   # solvers at a time on a computer nobody has measured: never more than this
SLOW_FACTOR = 2.0                  # the solvers are held back when they run this many times slower than estimated
RATED_PCT = 99.5                   # and when the processors at work run below this share of their rated clock: it reads as less than 100 %
PACE_AFTER_S = 120.0               # the pace is first judged when solvers have been at work this long
PACE_EVERY_S = 10.0                # how often a solver's log is read for the iteration it has reached
PACE_OVER_S = 20.0                 # a solver counts in the pace once it has been read over this long
PACE_LOOK_S = 2.0                  # how often the run looks at its own pace
MEASURED = "cfd-solvers.json"      # in the user's own folder: what "measure" found for this computer
CHOSEN = "cfd-choice.json"         # there too: the count the user chose for this computer, when they did
RAN = "cfd-pace.json"              # there too: the pace this computer showed in its own CFD runs, by how many solvers were at work
RUNNING, STOP = "cfd-running-", "cfd-stop-"      # there too, with the number of the program: the CFD work going on, and a stop asked for from outside the page
OWNER = "bohemian-wind.json"       # in a case folder: the program it belongs to


def home() -> Path:
    from .. import issuer  # noqa: PLC0415
    return issuer.home()


def running_file(pid: int | None = None) -> Path:
    """The record of the CFD work of one copy of the program: a stop from outside the page, the guard and the next
    start read it."""
    return home() / f"{RUNNING}{pid or os.getpid()}.json"


def stop_file(pid: int | None = None) -> Path:
    return home() / f"{STOP}{pid or os.getpid()}"


class _PowerStatus(ctypes.Structure):                 # Windows' SYSTEM_POWER_STATUS
    _fields_ = ([(n, ctypes.c_ubyte) for n in ("ACLineStatus", "BatteryFlag", "BatteryLifePercent", "SystemStatusFlag")] +
                [(n, ctypes.c_ulong) for n in ("BatteryLifeTime", "BatteryFullLifeTime")])


def power_state(kernel32=None, supplies: Path | None = None) -> dict:
    """What the system says of its power: {"battery": on its battery, "saver": battery saver on}; None where it does not
    say. A computer on its battery or with the saver on is held back by the system, and CFD takes longer. A weak
    charger is not seen here (Windows calls it "plugged in"): the clock of the processors at work and the pace of the
    first minutes show that."""
    out = {"battery": None, "saver": None}
    try:
        if kernel32 is None and os.name == "nt":
            kernel32 = ctypes.windll.kernel32
        if kernel32 is not None:
            st = _PowerStatus()
            if kernel32.GetSystemPowerStatus(ctypes.byref(st)):
                out["battery"] = {0: True, 1: False}.get(int(st.ACLineStatus))
                out["saver"] = bool(st.SystemStatusFlag & 1)
            return out
        root = Path("/sys/class/power_supply") if supplies is None else Path(supplies)
        mains = [p for p in root.iterdir() if (p / "type").read_text().strip() in ("Mains", "USB")] if root.is_dir() else []
        if mains and any((p / "type").read_text().strip() == "Battery" for p in root.iterdir()):
            out["battery"] = not any((p / "online").read_text().strip() == "1" for p in mains)
    except Exception:  # noqa: BLE001  (a question to the system that must never stop a run)
        pass
    return out


def held_by(state: dict | None = None) -> str:
    """What holds this computer back: "battery", "saver", "clock", or "" when nothing says that it is held back. state: what power_state
    gives, and "clock_pct" once solvers are at work (computer.Meter.clock): with nothing to do the processors are slowed down in any
    case, so their clock says nothing before."""
    st = power_state() if state is None else state
    clock = st.get("clock_pct")
    return "battery" if st.get("battery") else "saver" if st.get("saver") else "clock" if clock is not None and clock < RATED_PCT else ""


def held_back(state: dict | None = None) -> str:
    """The same in words for the log."""
    st = power_state() if state is None else state
    return {"battery": "it runs on its battery", "saver": "its battery saver is on", "": "",
            "clock": f"its processors work at {st.get('clock_pct') or 0:.0f} % of their rated clock" + (", although it is on mains power" if st.get("battery") is False else "")}[held_by(st)]


def what_to_check(state: dict) -> str:
    """What the user can look at when the processors work below their rated clock and no battery explains it."""
    if held_by(state) != "clock":
        return ""
    mode = 'the power mode of Windows (Settings, System, Power & battery: "Best performance" while it is plugged in)' if os.name == "nt" else "the power mode of the system"
    return f"What you can check: {mode}, the performance or cooling setting of the computer's maker, and heat (a blocked fan or air inlet, a warm place)."


def careful(processors: int) -> int:
    """Solvers at a time on a computer nobody has measured: one for every four processors, CAREFUL_MOST at most. The
    solvers share the computer's memory traffic: ten at once on a 16-thread laptop moved less air in an hour than one
    alone on a small server (23 Dec 2026), and the laptop could not be worked on."""
    return max(1, min(CAREFUL_MOST, processors // 4))


def measured(processors: int | None = None) -> dict | None:
    """What "measure" found on this computer, when it still is this computer (same processors and system)."""
    try:
        d = json.loads((home() / MEASURED).read_text(encoding="utf-8"))
        if d.get("processors") == (processors or os.cpu_count()) and d.get("system") == sys.platform and int(d.get("best", 0)) >= 1:
            return d
    except (OSError, ValueError, TypeError):
        pass
    return None


def ran(processors: int | None = None) -> list:
    """What this computer's own CFD runs have shown, when it still is this computer: rows {"solvers", "us_machine", "at",
    "battery" (on its battery or with the saver on), "clock_pct", "cells"}, one for each count of solvers and state of power."""
    try:
        d = json.loads((home() / RAN).read_text(encoding="utf-8"))
        if d.get("processors") == (processors or os.cpu_count()) and d.get("system") == sys.platform:
            return [r for r in d.get("rows") or [] if isinstance(r, dict) and int(r.get("solvers") or 0) >= 1 and float(r.get("us_machine") or 0) > 0]
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    return []


def remember_pace(us: float, solvers: int, cells: int, state: dict | None = None) -> None:
    """A run writes down the pace it has shown so far, so that the next estimate on this computer starts from it and not from
    other computers. The row for the same count of solvers and the same state of power is replaced: the last run counts."""
    try:
        st = power_state() if state is None else state
        battery = held_by(st) in ("battery", "saver")
        rows = [r for r in ran() if not (int(r["solvers"]) == int(solvers) and bool(r.get("battery")) == battery)]
        rows.append({"solvers": int(solvers), "us_machine": round(float(us), 3), "at": time.strftime("%Y-%m-%d %H:%M"), "battery": battery,
                     "clock_pct": None if st.get("clock_pct") is None else round(float(st["clock_pct"])), "cells": int(cells)})
        home().mkdir(parents=True, exist_ok=True)
        procs.write(home() / RAN, {"processors": os.cpu_count(), "system": sys.platform, "rows": sorted(rows, key=lambda r: (r["solvers"], r["battery"]))})
    except Exception:  # noqa: BLE001  (a note for the next run: it must never stop this one)
        pass


def chosen() -> int | None:
    """The count the user chose for this computer (the tool "CFD: solvers on this computer"), when they chose one."""
    try:
        n = int(json.loads((home() / CHOSEN).read_text(encoding="utf-8")).get("solvers") or 0)
        return n if n >= 1 else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def side_by_side(cells: int, sectors: int, processors: int | None = None, total: float | None = None, free: float | None = None,
                 best: int | None = None, slow: bool | None = None) -> int:
    """How many sectors run at a time, so that the computer can still be worked on. The count measured on this computer
    when there is one (best), else a careful one; half of it when the system holds the computer back (slow). Never
    every processor; the solvers take at most 60 % of the memory and 80 % of what is free of it now."""
    here = processors is None                         # this very computer, not one a caller describes
    n = processors or os.cpu_count() or 2
    if best is None and here:
        best = (measured() or {}).get("best")
    if slow is None:
        slow = bool(held_back()) if here else False
    want = int(best) if best else careful(n)
    if slow:
        want = max(1, want // 2)
    need = max(0.3, 1.3 * cells / 1e6)
    room = min(0.6 * (memory_gb() if total is None else total), 0.8 * (memory_gb(free=True) if free is None else free))
    return max(1, min(want, max(1, n - 1), int(room / need), sectors))


def case_places() -> list:
    """Where the case folders are made: a path without spaces, because OpenFOAM is not at ease with spaces in file
    names, and project folders often have them ("Bohemian Wind\\projects")."""
    import tempfile  # noqa: PLC0415
    cands = [tempfile.gettempdir(), os.environ.get("LOCALAPPDATA", ""), os.environ.get("SystemDrive", "C:") + os.sep if os.name == "nt" else "/tmp"]
    return [c for c in dict.fromkeys(cands) if c and " " not in c and Path(c).is_dir()]


def work_folder() -> Path:
    """A fresh folder for the cases."""
    import tempfile  # noqa: PLC0415
    for c in case_places():
        try:
            return Path(tempfile.mkdtemp(prefix="bw-cfd-", dir=c))
        except OSError:
            continue
    raise CfdError("No folder without spaces in its path could be made for the CFD cases.")


MACHINE_US_16 = 3.1               # microseconds per cell and iteration for a whole 16-thread laptop running sectors side by side
                                  # (measured: 12 sectors of 288,120 cells, 1,200 iterations, 3.5 hours, OpenFOAM's Windows build)
ONE_SECTOR_US = 5.0               # the same for one sector running alone (measured on two Linux computers with 2 processors:
                                  # about 3 with nothing else running, 6 to 7 with the computer busy, 23 Dec 2026)


def estimate(core_half: float, s: Settings, sectors: int) -> dict:
    """Cells per sector, how many run at a time, and the run time: likely (most sectors settle after about 60 % of the
    iteration limit) and at most. The pace is this computer's own when it was measured (see solvers.measure), else
    that of two other computers; "basis" says which, and a run is judged against it ("us"). The time comes from the pace
    this computer showed in a CFD run of its own, when it has made one with as many solvers at a time or nearly
    ("time_basis": "last run", "us_time", "time_seen"). While the sectors run, the time left comes from their own pace."""
    buffer = s.buffer_m if s.buffer_m is not None else max(3000.0, 0.4 * core_half)
    n = len(axis_nodes(core_half, s.cell_m, core_half + buffer, s.growth, s.max_cell_m)) - 1
    cells = n * n * s.layers
    slow = held_back()
    own = s.workers or chosen()                        # asked for by the caller, or chosen by the user for this computer
    workers = max(1, min(own, sectors)) if own else side_by_side(cells, sectors)
    us, basis = max(MACHINE_US_16, ONE_SECTOR_US / max(1, workers)), "other computers"
    m = measured()
    if m:
        rows = sorted((abs(r["solvers"] - workers), r["us_machine"]) for r in m.get("rows", []) if r.get("us_machine"))
        if rows:
            us, basis = float(rows[0][1]), "this computer"
    if slow:
        us *= SLOW_FACTOR                             # a provisional figure: a computer on its battery was not measured
    us_time, time_basis, seen = us, basis, None
    battery = held_by() in ("battery", "saver")
    runs = [r for r in ran() if bool(r.get("battery")) == battery]      # a run on its battery says nothing of one on mains power, nor the other way round
    if runs:
        gap = min(abs(int(r["solvers"]) - workers) for r in runs)       # the run with the nearest count of solvers; of two, the later
        row = max((r for r in runs if abs(int(r["solvers"]) - workers) == gap), key=lambda r: str(r.get("at") or ""))
        m_gap = min((abs(r["solvers"] - workers) for r in m.get("rows", []) if r.get("us_machine")), default=None) if m else None
        # a whole run counts for more than the short measurement, unless the measurement tried a nearer count or was made after the run
        if m_gap is None or battery or gap < m_gap or (gap == m_gap and str(row.get("at") or "") >= str(m.get("at") or "")):
            us_time, time_basis, seen = float(row["us_machine"]), "last run", row.get("at")
    full = cells * sectors * s.iterations * us_time * 1e-6 / 3600.0
    return {"cells_per_sector": cells, "workers": workers, "hours": round(0.6 * full, 1), "hours_at_most": round(full, 1),
            "us": us, "basis": basis, "held_back": slow, "chosen": bool(own), "us_time": us_time, "time_basis": time_basis, "time_seen": seen}


ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001


def keep_awake(on: bool, kernel32=None) -> bool:
    """Ask Windows not to go to sleep while a CFD run goes on, and allow it again afterwards. The computer can still
    be put to sleep by hand, and the screen still turns off. Does nothing on other systems. Returns whether the
    request was made."""
    if kernel32 is None:
        if os.name != "nt":
            return False
        try:
            import ctypes  # noqa: PLC0415
            kernel32 = ctypes.windll.kernel32
        except (ImportError, AttributeError, OSError):
            return False
    try:
        return bool(kernel32.SetThreadExecutionState(ES_CONTINUOUS | (ES_SYSTEM_REQUIRED if on else 0)))
    except Exception:  # noqa: BLE001  (a run must not fail for this)
        return False


def hours_words(h: float) -> str:
    """How long, as one says it: "6 minutes", never "0.1 hours"."""
    if h < 1.5:
        n = max(1, round(h * 60)) if h > 0 else 0
        return f"{n} minute{'s' if n != 1 else ''}"
    n = round(h, 1) if h < 10 else round(h)
    return f"{n:g} hours"


def directions(n: int) -> str:
    return f"{n} wind direction{'s' if n != 1 else ''}"


def _on(at) -> str:
    """", on 24 December 2026" for a time as the records keep it; "" when it cannot be read."""
    try:
        d = datetime.strptime(str(at)[:10], "%Y-%m-%d")
        return f", on {d.day} {d:%B %Y}"
    except ValueError:
        return ""


def start_line(est: dict, sectors: int) -> str:
    """What a run says before its first solver starts: how many at a time and why, and what the time rests on."""
    n = est["workers"]
    why = ("as you chose" if est["chosen"] else "as measured on this computer" if est["basis"] == "this computer" and not est["held_back"]
           else "few, so that the computer can still be worked on")
    time_ = (f"likely about {hours_words(est['hours'])}, at most {hours_words(est['hours_at_most'])}" +
             (f" at the pace of this computer's last CFD run ({est['us_time']:.1f} microseconds a cell and iteration{_on(est.get('time_seen'))})" if est.get("time_basis") == "last run" else
              " at the pace measured on this computer" if est["basis"] == "this computer" else
              ", going by other computers: this one has not been measured, and after two minutes the run says what its own pace gives"))
    held = (f" This computer is held back: {est['held_back']}. The run takes longer than on mains power" +
            ("" if est["chosen"] or sectors == 1 else ", and fewer wind directions run at a time") + ".") if est["held_back"] else ""
    if sectors == 1:
        return f"CFD: 1 wind direction, {est['cells_per_sector']:,} cells, below the priority of your other programs; {time_}.{held}"
    return (f"CFD: {sectors} wind directions, {est['cells_per_sector']:,} cells each, {n} at a time ({why}), below the priority of "
            f"your other programs; {time_}.{held}")


def run(grid: Grid, centres, out_dir, core_half: float, s: Settings | None = None, heights=HEIGHTS, log=print,
        stop=None, keep_cases: bool = False) -> dict:
    """Every sector, side by side up to est["workers"] at a time; fewer from the moment the solvers turn out to be held
    back. Writes cfd.npz (speeds [sector, height, row, col] on the grid's cells within core_half) and cfd.json
    (settings and how each sector went) to out_dir, and computer.csv there: what the computer went through meanwhile.
    Ends when `stop` says so, or when a stop is asked for from outside the page (stop_from_outside)."""
    from .computer import Meter  # noqa: PLC0415
    s = s or Settings()
    of = find_openfoam()
    if of is None:
        raise CfdError("OpenFOAM was not found. The Windows setup program installs it with Bohemian Wind; on Linux install "
                       "the openfoam package.")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    centres = [float(c) for c in centres]
    est = estimate(core_half, s, len(centres))
    log(start_line(est, len(centres)))
    ry, rx = grid.crop_slices(core_half)
    cg = grid.crop(core_half)
    speeds = np.empty((len(centres), len(heights)) + cg.shape)
    infos = [None] * len(centres)
    t0 = time.time()
    abort = threading.Event()            # one sector failed, or the user stopped: end the others too
    asked = stop_file()

    def halted() -> bool:
        return abort.is_set() or bool(stop and stop()) or asked.is_file()

    reached = {}                                       # sector -> (time, iteration) last read from its log
    first = {}                                         # sector -> (time, iteration) first read: the pace is counted from there
    finished = set()
    at_work = set()
    room = threading.Condition()
    limit = {"n": est["workers"], "said": False}
    told = {held_by(): est["held_back"]}               # what holds the computer back, as far as the log has said it: the start names a battery

    def seen(i: int, n: int) -> None:
        reached[i] = (time.time(), n)
        first.setdefault(i, reached[i])

    def one(work, i):
        with room:                                     # in the order of the wind directions, as many at a time as the limit says
            while (len(at_work) >= limit["n"] or any(j < i and j not in at_work and j not in finished for j in range(i))) and not halted():
                room.wait(0.5)
            at_work.add(i)
        try:
            return i, run_sector(work / f"sector_{i:02d}_{int(round(centres[i])) % 360:03d}", grid, centres[i], core_half, s, of,
                                 heights, halted, lambda n, i=i: seen(i, n))
        finally:
            with room:
                at_work.discard(i)
                room.notify_all()

    def pace() -> float | None:
        """Microseconds a cell and iteration for the whole computer, from what the solvers at work have done since
        each was first read; None until they have something to show."""
        rate = 0.0
        for i in list(at_work):
            a, b = first.get(i), reached.get(i)
            if a and b and b[0] - a[0] >= PACE_OVER_S and b[1] > a[1]:
                rate += (b[1] - a[1]) / (b[0] - a[0])
        return 1e6 / (rate * est["cells_per_sector"]) if rate > 0 else None

    def left_hours(us: float) -> float:
        done = sum(min(reached[i][1], s.iterations) for i in reached if i not in finished) + s.iterations * len(finished)
        return max(0.0, (s.iterations * len(centres) - done) * est["cells_per_sector"] * us * 1e-6 / 3600.0)

    def report(meter):
        """Two minutes in: this computer's own pace, and fewer at a time when the solvers are held back. Then every
        few minutes: where the sectors are, and the time left at the pace so far. Each time with the free memory and
        what goes to the disk, so that a run on a computer it is too much for leaves its trace in the log. A clock below the
        rated one is said once, with what the user can check, whenever it shows: heat comes late. The number at a time stays then:
        the computer can be worked on with it, and fewer would only make the run longer."""
        tick = threading.Event()
        last = time.time()
        while not tick.wait(PACE_LOOK_S):
            if abort.is_set() or len(finished) == len(centres):
                return
            us = pace()
            started = min((a[0] for a in first.values()), default=None)
            computer = f" The computer: {meter.words()}." if meter.words() else ""
            state = {**power_state(), "clock_pct": meter.clock()}
            by, why, check = held_by(state), held_back(state), what_to_check(state)
            if not limit["said"] and us and started and time.time() - started >= PACE_AFTER_S:
                limit["said"] = True
                slow = us / est["us"]
                remember_pace(us, len(at_work), est["cells_per_sector"], state)
                if slow > SLOW_FACTOR:
                    fewer = max(1, limit["n"] // 2)
                    told[by] = why
                    than = "estimated" if est.get("time_basis") != "last run" else "measured on this computer" if est["basis"] == "this computer" else "on other computers of its size"
                    log(f"CFD: the solvers run {slow:.1f} times slower than {than} ({us:.1f} against {est['us']:.1f} microseconds a cell "
                        f"and iteration). This computer is held back: {why or 'it may be on a weak charger, short of free memory, or busy with other work'}. " +
                        (f"{check} " if check else "") +
                        (f"From here on {fewer} wind direction{'s run' if fewer != 1 else ' runs'} at a time instead of {limit['n']}, so that the "
                         "computer stays usable; the ones at work now finish first. " if fewer < limit["n"] and not est["chosen"] else "") +
                        f"At this pace the run takes at most about {hours_words(left_hours(us))} more. \"Stop\" ends it and keeps nothing of it.{computer}")
                    if not est["chosen"]:
                        with room:
                            limit["n"] = fewer
                else:
                    log(f"CFD: at this computer's own pace ({us:.1f} microseconds a cell and iteration) the run takes at most about "
                        f"{hours_words(left_hours(us))} more; a direction ends sooner once its wind has settled.{computer}")
                last = time.time()
            if limit["said"] and by and by not in told:
                told[by] = why
                log(f"CFD: this computer is held back: {why}. " + (check or "The run takes longer than on mains power."))
            if time.time() - last < PROGRESS_EVERY_S:
                continue
            last = time.time()
            running = {i: reached[i][1] for i in at_work if i in reached}
            if not running:
                continue
            if us:                                     # the pace so far is what the next estimate on this computer starts from
                remember_pace(us, len(running), est["cells_per_sector"], state)
            done_its = sum(min(n, s.iterations) for n in running.values()) + s.iterations * len(finished)
            total_its = s.iterations * len(centres)
            spent = time.time() - t0
            left = spent * (total_its / max(done_its, 1) - 1.0)
            lo, hi = min(running.values()), max(running.values())
            log(f"CFD: {len(finished)} of {directions(len(centres))} done; the {len(running)} at work {'are' if len(running) != 1 else 'is'} at iteration "
                f"{lo}" + (f" to {hi}" if hi != lo else "") + f" of at most {s.iterations}. At most about {hours_words(max(left, 0) / 3600.0)} "
                f"left at the pace so far; a direction ends sooner once its wind has settled.{computer}")

    with session("run", keep=keep_cases) as work:
        _WRITTEN.clear()
        meter = Meter(out_dir, lambda: len(at_work), pace, solvers_written_mb)
        threading.Thread(target=report, args=(meter,), daemon=True).start()
        if keep_awake(True):
            log("CFD: the computer is asked to stay awake until the run ends (it can still be put to sleep by hand).")
        try:
            with cf.ThreadPoolExecutor(max_workers=len(centres)) as pool:
                futs = [pool.submit(one, work, i) for i in range(len(centres))]
                done = 0
                for fut in cf.as_completed(futs):
                    try:
                        i, res = fut.result()
                    except BaseException:
                        abort.set()
                        raise
                    speeds[i] = to_grid(res, centres[i], cg)
                    infos[i] = res["info"]
                    finished.add(i)
                    done += 1
                    r = res["info"]
                    how = ("converged" if r["converged"] else
                           f"settled: the wind round hub height moved {r['moved_pct']:.2f} % over the last {r['moved_over']} iterations"
                           if r["stable"] else f"not steady: the wind round hub height still moved {r['moved_pct']} % over the last "
                           f"{r['moved_over']} iterations")
                    log(f"CFD: wind from {centres[i]:.0f} deg done ({done} of {len(centres)}), {r['iterations']} iterations, {how}, "
                        f"{hours_words(r['seconds'] / 3600.0)}.")
        finally:
            keep_awake(False)
            if len(finished) != len(centres):
                abort.set()
            meter.close()
        meta = {"version": VERSION, "centres": centres, "heights": list(heights), "core_half_m": core_half,
                "settings": s.as_dict(), "sectors": infos, "openfoam": of["label"], "seconds": round(time.time() - t0, 1),
                "held_back": "; ".join(w for w in told.values() if w),
                "grid": {"lat0": grid.lat0, "lon0": grid.lon0, "res": cg.res, "shape": list(cg.shape)}}
        if keep_cases:
            meta["cases"] = str(work)
        np.savez_compressed(out_dir / "cfd.npz", speeds=speeds.astype("float32"), heights=np.array(heights, dtype=float),
                            centres=np.array(centres))
        (out_dir / "cfd.json").write_text(jsonout.dumps(meta, indent=1), encoding="utf-8")
    return meta


def load(out_dir) -> tuple:
    """(speeds [sector, height, row, col], heights, centres, meta) of a stored run."""
    d = np.load(Path(out_dir) / "cfd.npz")
    meta = json.loads((Path(out_dir) / "cfd.json").read_text(encoding="utf-8"))
    return d["speeds"].astype(float), d["heights"], d["centres"], meta


def ratios(speeds: np.ndarray, heights, height_m: float, grid: Grid, mast_xy=(0.0, 0.0)) -> np.ndarray:
    """[sector, row, col] speed relative to the mast at the same height, from stored speeds (log-linear between the
    stored heights)."""
    h = np.asarray(heights, dtype=float)
    if not h[0] <= height_m <= h[-1]:
        raise CfdError(f"The CFD run holds heights {h[0]:g} to {h[-1]:g} m; {height_m:g} m is outside them.")
    j = int(np.clip(np.searchsorted(h, height_m) - 1, 0, len(h) - 2))
    w = math.log(height_m / h[j]) / math.log(h[j + 1] / h[j])
    s = speeds[:, j] * (1 - w) + speeds[:, j + 1] * w
    mast = np.array([float(grid.sample(*mast_xy, values=s[i])) for i in range(s.shape[0])])
    return s / mast[:, None, None]
