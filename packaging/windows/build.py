#!/usr/bin/env python3
r"""Builds the Windows installer of Bohemian Wind. Run on 64-bit Windows with the Python that is to be shipped:

    python packaging\windows\build.py bundle     [--work build\windows] [--commit SHA]
    python packaging\windows\build.py installer  [--work build\windows] [--out dist]

"bundle" makes <work>\bundle, the folder the installer copies to the user's computer:

    python\                      this Python (python.org's build, with tcl/tk), told to see nothing outside the bundle
    python\Lib\site-packages\    the packages pinned in requirements.txt beside this file, and Bohemian Wind itself
    openfoam\                    the OpenFOAM programs the CFD wind map runs as separate processes (GPL-3.0), their
                                 libraries, OpenFOAM's etc folder, and its complete source code (openfoam\source)
    licenses\                    the licence of Bohemian Wind, of Python, of every package and of the libraries in them
    icon.ico, README.txt, BUILD.txt

"installer" turns that folder into <out>\BohemianWind-<version>-Setup.exe with Inno Setup 6 (ISCC.exe). Between the
two the build server runs every test inside the bundle (check.py), so what is tested is what is shipped.

"msix" turns the same folder into <out>\BohemianWind-<version>.msix, the package for the Microsoft Store (MakeAppx.exe
of the Windows SDK). It is not signed: the Store signs what it publishes. The identity comes from Partner Center
and is kept in msix\identity.json (--name, --publisher, --publisher-name or MSIX_NAME, MSIX_PUBLISHER,
MSIX_PUBLISHER_NAME take its place); without that file the package carries a test identity. Run it after "installer": it compiles the Python files
of the bundle again, so that the copy in the read-only folder of a Store app never needs to.

    python packaging\windows\build.py msix       [--work build\windows] [--out dist]

"openfoam" puts OpenFOAM's programs alone into <out>\openfoam, for the tests of the build server.

The build stops when the bundle holds a package or a library file that notices.json does not list, when a package
declares a GPL licence that the list does not expect, or when the bundle's Python cannot import everything.
"""
from __future__ import annotations

import argparse
import fnmatch
import hashlib
import importlib.metadata as md
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LEFT_OUT_TOP = {"doc", "scripts", "share", "include", "libs", "tools", "news.txt"}
LEFT_OUT_LIB = {"site-packages", "test", "idlelib", "turtledemo", "ensurepip", "venv"}
MUST_IMPORT = ("tkinter", "_tkinter", "ssl", "sqlite3", "ctypes", "bohemian_wind", "bohemian_wind.app.desktop", "numpy", "scipy",
               "pandas", "matplotlib", "xarray", "py_wake", "h5py", "netCDF4", "rasterio", "openpyxl", "PIL")
LICENCE_FILE = re.compile(r"(?i)(licen[cs]e|copying|notice|authors|copyright)")
NOTICES = json.loads((HERE / "notices.json").read_text(encoding="utf-8"))


# OpenFOAM for the CFD wind map: OpenCFD's own Windows build (cross-compiled with MinGW-w64), pinned by its hash, and
# the source code it was built from, shipped beside it (GPL-3.0, section 6). Only what blockMesh and simpleFoam need is
# taken; build.py checks that every library they load is there.
OPENFOAM = {
    "version": "v2606",
    "windows": ("https://sourceforge.net/projects/openfoam/files/v2606/OpenFOAM-v2606-windows-mingw.exe/download",
                "020321d58b42e1d2ad0b616cdde17f92503608edd902388fb8c73e94e9cb1e25"),
    "source": ("https://dl.openfoam.com/source/v2606/OpenFOAM-v2606.tgz",
               "2a1310e3ed192cc4c521e1d22dcc176f57bec61160c878dc4348f21d6672294d"),
    "source_too": "https://sourceforge.net/projects/openfoam/files/v2606/OpenFOAM-v2606.tgz/download",      # when the first does not answer
    "programs": ["blockMesh.exe", "simpleFoam.exe"],
    # loaded at run time by name (controlDict "libs"), so not found by following the programs' imports
    "loaded": ["libatmosphericModels.dll"],
}
WINDOWS_DLLS = {"kernel32.dll", "advapi32.dll", "msvcrt.dll", "user32.dll", "ws2_32.dll", "shell32.dll", "ole32.dll",
                "psapi.dll", "dbghelp.dll", "bcrypt.dll", "ntdll.dll", "secur32.dll", "crypt32.dll"}


class BuildError(SystemExit):
    def __init__(self, msg: str):
        super().__init__(f"BUILD STOPPED: {msg}")


def say(msg: str) -> None:
    print(msg, flush=True)


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    say("  $ " + " ".join(str(c) for c in cmd)[:400])
    return subprocess.run([str(c) for c in cmd], check=True, **kw)  # noqa: S603


def run_kept(cmd: list) -> subprocess.CompletedProcess:
    """run, with the output kept and the exit code left to the caller."""
    say("  $ " + " ".join(str(c) for c in cmd)[:400])
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, errors="replace")  # noqa: S603


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def about() -> tuple:
    """(version, the notice shown at the foot of the application), read from the package itself."""
    sys.path.insert(0, str(REPO))
    try:
        from bohemian_wind import APP_NOTICE, __version__  # noqa: PLC0415
    finally:
        sys.path.remove(str(REPO))
    return __version__, APP_NOTICE


def app_version() -> str:
    return about()[0]


def store_version(version: str) -> str:
    """0.3.9-dev -> 1.3.9.0: the version of the Store package. The Store takes no version that starts with 0 and keeps
    the fourth number for itself, so the first number is the application's plus one, for good: 1.0.0 will be 2.0.0.0,
    and every later version stays higher than the one before."""
    nums = ([int(n) for n in re.findall(r"\d+", version)[:3]] + [0, 0, 0])[:3]
    return f"{nums[0] + 1}.{nums[1]}.{nums[2]}.0"


def numeric_version(version: str) -> str:
    """0.2.0-dev -> 0.2.0.0: the four numbers Windows keeps for a program."""
    nums = [int(n) for n in re.findall(r"\d+", version)[:3]]
    return ".".join(str(n) for n in (nums + [0, 0, 0, 0])[:4])


# ---------- the bundle ----------

def copy_python(dest: Path) -> Path:
    base = Path(sys.base_prefix)
    if not (base / "python.exe").is_file() or not (base / "Lib" / "os.py").is_file():
        raise BuildError(f"{base} is not a Python installed from python.org (no python.exe with Lib beside it).")

    def left_out(folder: str, names: list) -> list:
        rel = Path(folder).resolve().relative_to(base.resolve())
        out = [n for n in names if n == "__pycache__" or n.lower().endswith((".pdb", ".pyc"))]
        if rel == Path("."):
            out += [n for n in names if n.lower() in LEFT_OUT_TOP]
        elif rel == Path("Lib"):
            out += [n for n in names if n.lower() in LEFT_OUT_LIB]
        return out

    shutil.copytree(base, dest, ignore=left_out)
    (dest / "Lib" / "site-packages").mkdir(parents=True)
    for exe in ("python.exe", "pythonw.exe"):
        if not (dest / exe).is_file():
            raise BuildError(f"{exe} is missing from {base}.")
    pth = dest / f"python{sys.version_info.major}{sys.version_info.minor}._pth"
    # With this file Python looks nowhere else: not in PYTHONPATH, not in the registry, not in the user's own packages.
    pth.write_text("Lib\nDLLs\nLib\\site-packages\nimport site\n", encoding="ascii")
    return dest


def install_packages(site: Path, work: Path) -> None:
    pip = [sys.executable, "-m", "pip", "--disable-pip-version-check", "--no-input"]
    run(pip + ["install", "--no-compile", "--only-binary=:all:", "--no-warn-script-location", "--target", site,
               "-r", HERE / "requirements.txt"])
    wheels = work / "wheel"
    shutil.rmtree(wheels, ignore_errors=True)
    run(pip + ["wheel", "--no-deps", "--wheel-dir", wheels, REPO])
    wheel = next(wheels.glob("bohemian_wind-*.whl"))
    run(pip + ["install", "--no-compile", "--no-deps", "--no-warn-script-location", "--target", site, wheel])
    for extra in ("bin", "Scripts", "share"):                # start files that name this build machine's Python
        shutil.rmtree(site / extra, ignore_errors=True)


def probe(python: Path, bundle: Path) -> dict:
    """What the bundle's own Python sees, asked with a hostile environment to show that it looks nowhere else."""
    code = ("import importlib, json, sys\n"
            f"mods = {list(MUST_IMPORT)!r}\n"
            "out = {'path': sys.path, 'isolated': sys.flags.isolated, 'version': sys.version.split()[0], 'modules': {}}\n"
            "for m in mods:\n"
            "    mod = importlib.import_module(m)\n"
            "    out['modules'][m] = [str(getattr(mod, '__version__', '')), str(getattr(mod, '__file__', ''))]\n"
            "import tkinter\n"
            "out['tcl'] = tkinter.Tcl().eval('info patchlevel')      # the Tcl library is found and starts\n"
            "print('PROBE ' + json.dumps(out))\n")
    env = {**os.environ, "PYTHONPATH": str(REPO), "PYTHONHOME": str(REPO), "PYTHONUSERBASE": str(REPO)}
    r = subprocess.run([str(python), "-c", code], capture_output=True, text=True, env=env, cwd=REPO)  # noqa: S603
    line = next((x for x in r.stdout.splitlines() if x.startswith("PROBE ")), None)
    if r.returncode or not line:
        raise BuildError(f"the bundle's Python cannot import everything:\n{r.stdout[-1500:]}\n{r.stderr[-3000:]}")
    out = json.loads(line[6:])
    inside = str(bundle.resolve()).lower()
    stray = [p for p in out["path"] if p and not str(Path(p).resolve()).lower().startswith(inside)]
    if stray:
        raise BuildError(f"the bundle's Python looks outside the bundle: {stray}")
    for m, (_, where) in out["modules"].items():
        if where and not str(Path(where).resolve()).lower().startswith(inside):
            raise BuildError(f"{m} was imported from outside the bundle: {where}")
    if not (bundle / "python" / "tcl").is_dir():
        raise BuildError("the tcl folder is missing: the file windows of the application would not open.")
    return out


def signatures(python_dir: Path) -> list:
    """Who signed the Python programs that are passed on. They must be python.org's own."""
    files = [python_dir / n for n in ("python.exe", "pythonw.exe", f"python{sys.version_info.major}{sys.version_info.minor}.dll")]
    ps = ("$ErrorActionPreference='Stop'; " + "; ".join(
        f"$s = Get-AuthenticodeSignature -LiteralPath '{f}'; Write-Output ('{f.name}|' + $s.Status + '|' + $s.SignerCertificate.Subject)"
        for f in files))
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, text=True)  # noqa: S603, S607
    rows = [x.split("|", 2) for x in r.stdout.splitlines() if x.count("|") >= 2]
    if r.returncode or len(rows) != len(files):
        raise BuildError(f"the signatures of the Python programs could not be read:\n{r.stdout}\n{r.stderr}")
    for name, status, subject in rows:
        if status != "Valid" or "Python Software Foundation" not in subject:
            raise BuildError(f"{name} is not signed by the Python Software Foundation ({status}; {subject}).")
    return rows


# ---------- licences ----------

def declared(dist) -> str:
    m = dist.metadata
    first = ((m.get("License") or "").strip().splitlines() or [""])[0]
    classifiers = "; ".join(c.split("::")[-1].strip() for c in m.get_all("Classifier", []) if c.startswith("License ::"))
    return " | ".join(x for x in (m.get("License-Expression") or "", first[:80], classifiers) if x)


def collect_package_notices(site: Path, licenses: Path) -> list:
    """The licence files of every package, copied where they are easy to find, and the list of what is inside.
    Stops at a package that notices.json does not know, and at a declared GPL licence it does not expect."""
    rows, unknown, surprises = [], [], []
    for dist in sorted(md.distributions(path=[str(site)]), key=lambda d: norm(d.metadata["Name"])):
        name, version = norm(dist.metadata["Name"]), dist.version
        expected = NOTICES["packages"].get(name)
        says = declared(dist)
        if expected is None:
            unknown.append(f"{name} {version} (declares: {says or 'nothing'})")
            continue
        if "GPL" in says.upper() and "GPL" not in expected.upper():
            surprises.append(f"{name} {version} declares '{says}', the list expects '{expected}'")
        dest = licenses / "packages" / f"{name}-{version}"
        n = 0
        for f in dist.files or []:
            parts = Path(str(f)).parts
            if not parts or not parts[0].endswith(".dist-info") or not LICENCE_FILE.search(parts[-1]):
                continue
            src = Path(dist.locate_file(f))
            if src.is_file():
                dest.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(src, dest / "__".join(parts[1:]))
                n += 1
        rows.append((name, version, expected, says, n))
    if unknown:
        raise BuildError("packages in the bundle that notices.json does not list (read their licences, then add them):\n  "
                         + "\n  ".join(unknown))
    if surprises:
        raise BuildError("licences that changed:\n  " + "\n  ".join(surprises))
    missing = sorted(set(NOTICES["packages"]) - {r[0] for r in rows})
    if missing:
        raise BuildError(f"notices.json lists packages that are not in the bundle: {', '.join(missing)}")
    lines = ["Packages inside this installation, with the licence each is passed on under.",
             "Their own licence files are in the folders beside this file; a package with 0 files states its licence",
             "in its description only.", "",
             f"{'package':22s} {'version':18s} {'files':>5s}  licence", "-" * 100]
    lines += [f"{n:22s} {v:18s} {k:5d}  {lic}" + (f"\n{'':48s}(the package says: {says})" if says else "")
              for n, v, lic, says, k in rows]
    (licenses / "PACKAGES.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return rows


def library_of(filename: str) -> dict | None:
    plain = re.sub(r"-[0-9a-f]{32}(?=\.dll$)", "", filename, flags=re.I)      # wheels add a mark to the names of their libraries
    for lib in NOTICES["libraries"]:
        if any(fnmatch.fnmatchcase(plain.lower(), pat.lower()) for pat in lib["files"]):
            return lib
    return None


def collect_library_notices(bundle: Path, licenses: Path) -> list:
    """Every .dll in the bundle against the list of libraries. Stops at one the list does not know."""
    found, unknown = {}, []
    for f in sorted(bundle.rglob("*.dll")):
        lib = library_of(f.name)
        rel = f.relative_to(bundle).as_posix()
        if lib is None:
            unknown.append(rel)
        else:
            found.setdefault(lib["name"], []).append(rel)
    if unknown:
        raise BuildError("library files in the bundle that notices.json does not list (find out what they are and under "
                         "which licence, then add them):\n  " + "\n  ".join(unknown))
    texts = licenses / "libraries"
    texts.mkdir(parents=True, exist_ok=True)
    for f in sorted((HERE / "licenses").glob("*.txt")):
        shutil.copyfile(f, texts / f.name)
    lines = ["Libraries inside the packages and inside Python (the .dll files of this installation), each with its licence,",
             "where its source is, and where its licence text is in this folder. All are passed on unchanged.", "",
             NOTICES["copyleft"], ""]
    rows = []
    for lib in NOTICES["libraries"]:
        files = found.get(lib["name"])
        if not files:
            continue
        if lib.get("text") and not (texts / lib["text"]).is_file():
            raise BuildError(f"the licence text {lib['text']} of {lib['name']} is missing from packaging/windows/licenses.")
        where = f"libraries/{lib['text']}" if lib.get("text") else lib.get("where", "")
        lines += [lib["name"], f"    licence: {lib['licence']}", f"    source:  {lib['source']}", f"    text:    {where}",
                  f"    files:   {len(files)}: " + ", ".join(sorted({Path(x).name for x in files})), ""]
        rows.append((lib["name"], lib["licence"], len(files)))
    (licenses / "LIBRARIES.txt").write_text("\n".join(lines), encoding="utf-8")
    return rows


def pe_imports(path: Path) -> list:
    """Names of the DLLs a Windows program or library imports (its import table), lower case."""
    import struct  # noqa: PLC0415
    b = Path(path).read_bytes()
    pe = struct.unpack_from("<I", b, 0x3C)[0]
    if b[pe:pe + 4] != b"PE\0\0":
        raise BuildError(f"{path.name} is not a Windows program file.")
    n_sec, opt_size = struct.unpack_from("<H", b, pe + 6)[0], struct.unpack_from("<H", b, pe + 20)[0]
    opt = pe + 24
    magic = struct.unpack_from("<H", b, opt)[0]
    dd = opt + (112 if magic == 0x20B else 96)
    imp_rva = struct.unpack_from("<I", b, dd + 8)[0]
    secs = [struct.unpack_from("<8sIIII", b, opt + opt_size + 40 * i) for i in range(n_sec)]

    def off(rva):
        for _, vsize, vaddr, rsize, raw in secs:
            if vaddr <= rva < vaddr + max(vsize, rsize):
                return rva - vaddr + raw
        raise BuildError(f"{path.name}: an address outside its sections.")

    out, d = [], off(imp_rva) if imp_rva else None
    while d is not None:
        name_rva = struct.unpack_from("<I", b, d + 12)[0]
        if not name_rva:
            break
        o = off(name_rva)
        out.append(b[o:b.index(b"\0", o)].decode("ascii").lower())
        d += 20
    return out


def fetch(url: str, sha256: str, dest: Path, *others: str) -> Path:
    """A download, kept between builds, checked against its pinned hash. others: further places that offer the same
    file; the tries go round them, and the hash settles that it is the same one."""
    import urllib.error  # noqa: PLC0415
    import urllib.request  # noqa: PLC0415
    if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == sha256:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    import time  # noqa: PLC0415
    tries = 5                                    # mirrors drop connections (a build of 0.3.5-dev failed on one): try again
    for attempt in range(1, tries + 1):
        place = (url, *others)[(attempt - 1) % (1 + len(others))]
        say(f"   downloading {place}" + (f" (attempt {attempt} of {tries})" if attempt > 1 else ""))
        try:
            with urllib.request.urlopen(urllib.request.Request(place, headers={"User-Agent": "bohemian-wind-build"}), timeout=600) as r, \
                    open(dest, "wb") as fh:
                shutil.copyfileobj(r, fh)
            break
        except (OSError, urllib.error.URLError) as e:      # ConnectionResetError, timeouts and HTTP errors among them
            if attempt == tries:
                raise BuildError(f"{dest.name} could not be downloaded after {tries} attempts: {e}") from e
            say(f"   the download failed ({e}); trying again in {15 * attempt} s")
            time.sleep(15 * attempt)
    got = hashlib.sha256(dest.read_bytes()).hexdigest()
    if got != sha256:
        raise BuildError(f"{dest.name} is not the file this build was written for (SHA-256 {got}).")
    return dest


def seven_zip() -> str:
    for c in (shutil.which("7z"), r"C:\Program Files\7-Zip\7z.exe", r"C:\Program Files (x86)\7-Zip\7z.exe"):
        if c and Path(c).is_file():
            return c
    raise BuildError("7-Zip is needed to unpack OpenFOAM's Windows package.")


def add_openfoam(bundle: Path, work: Path, for_tests: bool = False) -> list:
    r"""OpenFOAM's programs and libraries into bundle\openfoam, its etc folder, its licence and its source code.
    Returns the library file names taken. for_tests: the programs alone, for a machine that runs the tests and passes
    nothing on."""
    v = OPENFOAM["version"]
    dl = work / "downloads"
    exe = fetch(*OPENFOAM["windows"], dl / f"OpenFOAM-{v}-windows-mingw.exe")
    src = None if for_tests else fetch(*OPENFOAM["source"], dl / f"OpenFOAM-{v}.tgz", OPENFOAM["source_too"])
    un = work / "openfoam-unpacked"
    shutil.rmtree(un, ignore_errors=True)
    z = seven_zip()
    run([z, "x", "-y", f"-o{un}", exe, "msys64.7z", "licenses"])
    run([z, "x", "-y", f"-o{un / 'm'}", un / "msys64.7z", f"msys64/home/ofuser/OpenFOAM/OpenFOAM-{v}/platforms",
         f"msys64/home/ofuser/OpenFOAM/OpenFOAM-{v}/etc", f"msys64/home/ofuser/OpenFOAM/OpenFOAM-{v}/LICENSE.md"])
    root = un / "m" / "msys64" / "home" / "ofuser" / "OpenFOAM" / f"OpenFOAM-{v}"
    binsrc = root / "platforms" / "win64MingwDPInt32Opt" / "bin"
    have = {f.name.lower(): f for f in binsrc.iterdir() if f.is_file()}
    have["libpstream.dll"] = binsrc / "libPstream.dll-dummy"          # serial runs: no MPI library needed
    dest = bundle / "openfoam"
    (dest / "bin").mkdir(parents=True)
    taken, todo, missing = {}, [n.lower() for n in OPENFOAM["programs"] + OPENFOAM["loaded"]], set()
    while todo:
        n = todo.pop()
        if n in taken:
            continue
        f = have.get(n)
        if f is None:
            raise BuildError(f"OpenFOAM's Windows package has no {n}.")
        name = "libPstream.dll" if n == "libpstream.dll" else f.name
        taken[n] = name
        shutil.copyfile(f, dest / "bin" / name)
        for d in pe_imports(f):
            if d in have:
                todo.append(d)
            elif d not in WINDOWS_DLLS:
                missing.add(d)
    if missing:
        raise BuildError("OpenFOAM's programs need libraries that are neither in its package nor part of Windows: "
                         + ", ".join(sorted(missing)))
    shutil.copytree(root / "etc", dest / "etc")
    (dest / "VERSION").write_text(v, encoding="ascii")
    if for_tests:
        return sorted(taken.values())
    (dest / "source").mkdir()
    shutil.copyfile(src, dest / "source" / src.name)
    shutil.copyfile(root / "LICENSE.md", dest / "COPYING.txt")                  # the GPL beside the programs as well
    (dest / "README.txt").write_text(f"""OpenFOAM {v} for the CFD wind map of Bohemian Wind

These are programs and libraries of OpenFOAM {v}, free software from OpenCFD Ltd (www.openfoam.com), taken unchanged
from OpenCFD's own Windows package (OpenFOAM-{v}-windows-mingw.exe, cross-compiled with MinGW-w64), with OpenFOAM's
etc folder. libPstream.dll is that package's serial variant (libPstream.dll-dummy), so that no MPI library is needed.

Bohemian Wind runs blockMesh.exe and simpleFoam.exe as separate programs: it writes their input files and reads
their output files. It contains none of OpenFOAM's code and is not linked with it.

Licence: GNU General Public License, version 3 or (at your option) any later version; the text is in
COPYING.txt beside this file. You may copy, change and pass on these programs under its terms.
There is NO WARRANTY, to the extent permitted by law.

Source code: the complete source code of OpenFOAM {v} is in the folder "source" beside this file
({src.name}, SHA-256 {OPENFOAM['source'][1]}), and at {OPENFOAM['source'][0]}.
How OpenCFD builds the Windows package: doc/Build.md and the MinGW cross-compilation notes in that source.

The GCC runtime libraries (libstdc++-6.dll, libgcc_s_seh-1.dll) are under GPL-3.0 with the GCC Runtime Library
Exception (..\\licenses\\libraries\\GCC-Runtime-Library-Exception.txt); libwinpthread-1.dll is from MinGW-w64; libz.dll
is zlib.

OpenFOAM(R) is a registered trade mark of OpenCFD Ltd. Bohemian Wind is not approved or endorsed by OpenCFD Ltd.
""", encoding="utf-8", newline="\r\n")
    return sorted(taken.values())


def write_readme(bundle: Path, version: str) -> None:
    notice = about()[1]
    (bundle / "README.txt").write_text(f"""Bohemian Wind {version}

Free, open-source wind project development: site checks, mast data, wind maps, layout and energy, noise and shadow
flicker, scenarios and reports.

{notice}

Start it from the Start menu (Bohemian Wind). It opens in a window of its own and stops when that window is closed.
Projects are kept in Documents\\Bohemian Wind unless you choose another folder. Removing the program (Settings,
Apps) leaves your projects where they are.

It runs on this computer only. It sends nothing anywhere, and downloads only what a project asks for: reference
wind data (NASA POWER), terrain heights (SRTM) and, when you press "Get buildings", building outlines
(OpenStreetMap and Microsoft).

If something goes wrong, the messages are in the file app.log in the folder .bohemian-wind of your user folder.

Licences: Bohemian Wind is under the MIT licence (licenses\\Bohemian-Wind-LICENSE.txt). It comes with Python and
open-source packages under their own licences; all of them are in the folder "licenses" (start with PACKAGES.txt
and LIBRARIES.txt). The CFD wind map runs OpenFOAM, free software under the GNU General Public License v3, as
separate programs: they, their licence and their complete source code are in the folder "openfoam" (README.txt).

Source and help: https://github.com/MugambiD/bohemian-wind
""", encoding="utf-8", newline="\r\n")


def mark_trial(site: Path, commit: str) -> str:
    """Marks a bundle as a trial: a file in the package with the short number of its commit (bohemian_wind/trial.py reads it)."""
    short = commit.strip().lower()[:7]
    if not re.fullmatch(r"[0-9a-f]{7}", short):
        raise BuildError("a trial names its commit: --trial needs --commit with the full number.")
    (site / "bohemian_wind" / "TRIAL.txt").write_text(short + "\n", encoding="ascii")
    return short


def trial_of(bundle: Path) -> str:
    """The commit a bundle is a trial of, or "" for a bundle that may be released."""
    f = bundle / "python" / "Lib" / "site-packages" / "bohemian_wind" / "TRIAL.txt"
    return f.read_text(encoding="ascii").strip() if f.is_file() else ""


def setup_name(version: str, trial: str = "") -> str:
    """The name of the setup program. A trial carries the word and its commit, so that nobody takes it for the release."""
    return f"BohemianWind-{version}-trial-{trial}-Setup.exe" if trial else f"BohemianWind-{version}-Setup.exe"


def build_bundle(work: Path, commit: str, trial: bool = False) -> None:
    if sys.platform != "win32" or sys.maxsize < 2 ** 32:
        raise BuildError("the bundle is built on 64-bit Windows only.")
    version = app_version()
    bundle = work / "bundle"
    if bundle.exists():
        shutil.rmtree(bundle)
    say(f"Bohemian Wind {version}: bundle in {bundle}")
    say(f"1. Python {sys.version.split()[0]} from {sys.base_prefix}")
    python_dir = copy_python(bundle / "python")
    signed = signatures(python_dir)
    say("   signed by: " + "; ".join(f"{n}: {s.split(',')[0]}" for n, _, s in signed))
    say("2. Packages")
    site = python_dir / "Lib" / "site-packages"
    install_packages(site, work)
    if trial:
        say(f"   a trial of commit {mark_trial(site, commit)}: not a release")
    say("2b. OpenFOAM for the CFD wind map")
    of_files = add_openfoam(bundle, work)
    say(f"   {len(of_files)} files: " + ", ".join(of_files))
    say("3. What the bundle's own Python sees")
    seen = probe(python_dir / "python.exe", bundle)
    say("   " + ", ".join(f"{m} {v[0]}" for m, v in seen["modules"].items() if v[0]) + f", Tcl {seen['tcl']}")
    say("4. Licences")
    licenses = bundle / "licenses"
    licenses.mkdir(exist_ok=True)
    shutil.copyfile(REPO / "LICENSE", licenses / "Bohemian-Wind-LICENSE.txt")
    shutil.copyfile(REPO / "THIRD_PARTY_NOTICES.md", licenses / "THIRD_PARTY_NOTICES.md")
    shutil.copyfile(python_dir / "LICENSE.txt", licenses / "Python-LICENSE.txt")
    packages = collect_package_notices(site, licenses)
    libraries = collect_library_notices(bundle, licenses)
    say(f"   {len(packages)} packages, {len(libraries)} libraries in {sum(n for _, _, n in libraries)} files, every one on the list")
    shutil.copyfile(REPO / "icon.ico", bundle / "icon.ico")
    write_readme(bundle, version)
    files = [f for f in bundle.rglob("*") if f.is_file()]
    (bundle / "BUILD.txt").write_text("\n".join([
        f"Bohemian Wind {version}", *([f"TRIAL build of commit {commit[:7]}: not a release"] if trial else []), f"commit: {commit or 'not given'}",
        f"built:  {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC",
        f"Python: {sys.version.split()[0]} (python.org build; python.exe, pythonw.exe and the Python library signed by the "
        "Python Software Foundation, checked at build time)",
        "", "Packages:"] + [f"  {n}=={v}" for n, v, *_ in packages] + [""]), encoding="utf-8")
    say(f"Bundle ready: {len(files):,} files, {sum(f.stat().st_size for f in files) / 1e6:,.0f} MB")


# ---------- the installer ----------

def find_iscc() -> Path:
    hit = shutil.which("ISCC") or shutil.which("iscc")
    if hit:
        return Path(hit)
    for root in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")):
        if root and (Path(root) / "Inno Setup 6" / "ISCC.exe").is_file():
            return Path(root) / "Inno Setup 6" / "ISCC.exe"
    raise BuildError("Inno Setup 6 was not found (ISCC.exe). Install it from https://jrsoftware.org/isdl.php")


def build_installer(work: Path, out: Path) -> Path:
    bundle = work / "bundle"
    if not (bundle / "BUILD.txt").is_file():
        raise BuildError(f"no bundle in {bundle}: run 'build.py bundle' first.")
    version = app_version()
    out.mkdir(parents=True, exist_ok=True)
    trial = trial_of(bundle)
    run([find_iscc(), "/Qp", f"/DAppVersion={version}", f"/DNumericVersion={numeric_version(version)}", *([f"/DTrial={trial}"] if trial else []),
         f"/DBundle={bundle.resolve()}", f"/DOutDir={out.resolve()}", f"/DRepo={REPO}", HERE / "installer.iss"])
    exe = out / setup_name(version, trial)
    if not exe.is_file():
        raise BuildError(f"Inno Setup finished without writing {exe}.")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    (out / (exe.name + ".sha256")).write_text(f"{digest}  {exe.name}\n", encoding="ascii")
    shutil.copyfile(bundle / "BUILD.txt", out / "BUILD.txt")
    shutil.copyfile(bundle / "licenses" / "PACKAGES.txt", out / "PACKAGES.txt")
    shutil.copyfile(bundle / "licenses" / "LIBRARIES.txt", out / "LIBRARIES.txt")
    say(f"Installer: {exe} ({exe.stat().st_size / 1e6:,.0f} MB)\nSHA-256:   {digest}")
    return exe


# ---------- the Store package ----------

# The build server's own identity, used until Partner Center's is given. The Store refuses a package that does not
# carry the identity it reserved for the app, so a package with this one can only be installed by hand, for a check.
TEST_IDENTITY = {"Name": "BohemianRenewables.BohemianWind.Check", "Publisher": "CN=Bohemian Renewables Check",
                 "PublisherDisplayName": "Bohemian Renewables"}
# Where Windows puts a Store app: C:\Program Files\WindowsApps\<name>_<version>_x64__<13 characters>\. Python on a
# computer without long paths switched on opens nothing whose full path passes 259 characters.
WINDOWSAPPS = len("C:\\Program Files\\WindowsApps\\") + len("_x64__") + 13 + 1
MAX_PATH = 259


def find_sdk_tool(name: str) -> Path:
    """MakeAppx.exe or SignTool.exe of the newest Windows SDK on this computer."""
    hit = shutil.which(name)
    if hit:
        return Path(hit)
    kits = Path(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)") / "Windows Kits" / "10" / "bin"
    found = sorted(kits.glob(f"10.*/x64/{name}"), key=lambda f: [int(x) for x in f.parent.parent.name.split(".")])
    if not found:
        raise BuildError(f"{name} was not found: it comes with the Windows SDK (Windows Kits\\10).")
    return found[-1]


def msix_identity(name: str = "", publisher: str = "", publisher_name: str = "") -> dict:
    given = {"Name": name or os.environ.get("MSIX_NAME", ""), "Publisher": publisher or os.environ.get("MSIX_PUBLISHER", ""),
             "PublisherDisplayName": publisher_name or os.environ.get("MSIX_PUBLISHER_NAME", "")}
    if not any(given.values()):
        kept = HERE / "msix" / "identity.json"
        if not kept.is_file():
            return dict(TEST_IDENTITY)
        read = json.loads(kept.read_text(encoding="utf-8"))
        given = {k: str(read.get(k, "")) for k in given}
    if not all(given.values()):
        raise BuildError("the Store identity needs all three values from Partner Center (Product identity): "
                         "Package/Identity/Name, Package/Identity/Publisher and Package/Identity/PublisherDisplayName.")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{2,49}", given["Name"]):
        raise BuildError(f"{given['Name']!r} is not a package name (3 to 50 letters, digits, dots and hyphens).")
    if not given["Publisher"].startswith("CN="):
        raise BuildError(f"{given['Publisher']!r} is not a publisher: Partner Center gives one that starts with CN=.")
    return given


RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(10)), *(f"lpt{i}" for i in range(10))}
FOOTPRINT = {"appxmanifest.xml", "appxblockmap.xml", "appxsignature.p7x", "[content_types].xml"}


def msix_name_ok(dest: str) -> bool:
    """A path a package can hold: no part a name Windows reserves (CON, AUX, NUL...), with a character it refuses, or
    ending in a dot or a space, and no file of the package's own at its root except the manifest."""
    parts = dest.split("\\")
    for part in parts:
        if not part or part != part.rstrip(". ") or re.search(r'[<>:"/|?*\x00-\x1f]', part):
            return False
        if part.split(".")[0].lower() in RESERVED:
            return False
    if parts[-1].lower() == "[content_types].xml" or parts[0].lower() == "appxmetadata":
        return False
    return not (len(parts) == 1 and parts[0].lower() in FOOTPRINT - {"appxmanifest.xml"})


def msix_manifest(identity: dict, version: str) -> str:
    from xml.sax.saxutils import escape  # noqa: PLC0415
    text = (HERE / "msix" / "AppxManifest.xml").read_text(encoding="utf-8")
    for key, value in {**identity, "Version": store_version(version)}.items():
        text = text.replace("{" + key + "}", escape(value, {'"': "&quot;"}))
    left = re.findall(r"\{[A-Za-z]+\}", text)
    if left:
        raise BuildError(f"the package manifest still holds {left}.")
    return text


def build_msix(work: Path, out: Path, identity: dict) -> Path:
    bundle = work / "bundle"
    if not (bundle / "BUILD.txt").is_file():
        raise BuildError(f"no bundle in {bundle}: run 'build.py bundle' first.")
    version = app_version()
    say(f"Store package of Bohemian Wind {version} as {identity['Name']} ({identity['Publisher']})")
    say("1. The Python files compiled once more, to be used as they are (a Store app's folder cannot be written)")
    python = bundle / "python" / "python.exe"
    r = run_kept([python, "-m", "compileall", "-q", "-f", "-j", "0", "--invalidation-mode", "unchecked-hash", bundle / "python" / "Lib"])
    if r.returncode:
        say("   files Python itself cannot compile (they are never imported):\n" + (r.stdout + r.stderr)[-1500:])
    stage = work / "msix"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    (stage / "AppxManifest.xml").write_text(msix_manifest(identity, version), encoding="utf-8")
    pairs = [(stage / "AppxManifest.xml", "AppxManifest.xml")]
    pairs += [(f, "Assets\\" + f.name) for f in sorted((HERE / "msix" / "Assets").glob("*.png"))]
    pairs += [(f, str(f.relative_to(bundle))) for f in sorted(bundle.rglob("*")) if f.is_file()]
    # MakeAppx takes no file named [Content_Types].xml, wherever it lies: a package keeps that name for itself.
    # python-docx carries one in the unpacked copy of its default template, which it never opens (it reads
    # templates\default.docx), so that folder stays out of the Store package. Anything else of that name stops the build.
    unpacked = "python\\Lib\\site-packages\\docx\\templates\\default-docx-template\\"
    pairs = [(f, d) for f, d in pairs if not d.startswith(unpacked)]
    if not (bundle / "python" / "Lib" / "site-packages" / "docx" / "templates" / "default.docx").is_file():
        raise BuildError("python-docx no longer carries templates\\default.docx: see what it opens before leaving its unpacked copy out.")
    longest = max(pairs, key=lambda p: len(p[1]))[1]
    room = MAX_PATH - WINDOWSAPPS - len(identity["Name"]) - len(store_version(version))
    say(f"2. {len(pairs):,} files; the longest path inside is {len(longest)} characters ({room} allowed): {longest}")
    if len(longest) > room:
        raise BuildError(f"{longest} would pass {MAX_PATH} characters in the folder of a Store app.")
    refused = [dest for _, dest in pairs if not msix_name_ok(dest)]
    if refused:
        raise BuildError(f"{len(refused)} file names a package cannot hold (a name Windows reserves, a character it "
                         f"refuses, or a name ending in a dot or space): {refused[:10]}")
    marks = {}
    for _, dest in pairs:
        for ch in {c for c in dest if not (c.isalnum() or c in "._-\\ ")}:
            marks.setdefault(ch, []).append(dest)
    if marks:
        say("   other characters in file names: " + "; ".join(f"{ch!r} in {len(v)} ({v[0]})" for ch, v in sorted(marks.items())))
    odd = [dest for _, dest in pairs if not dest.isascii()]
    if odd:
        say(f"   {len(odd)} file names outside ASCII, kept (the list is read as UTF-8): {odd[:5]}")
    mapping = stage / "mapping.txt"
    mapping.write_text("[Files]\n" + "".join(f'"{src}" "{dest}"\n' for src, dest in pairs), encoding="utf-8-sig")
    out.mkdir(parents=True, exist_ok=True)
    pkg = out / f"BohemianWind-{version}.msix"
    say("3. MakeAppx")
    r = run_kept([find_sdk_tool("makeappx.exe"), "pack", "/o", "/f", mapping, "/p", pkg])
    log = out / "makeappx.log"
    log.write_text(r.stdout + r.stderr, encoding="utf-8")
    if r.returncode or not pkg.is_file():
        lines = (r.stdout + r.stderr).splitlines()
        near = "\n".join(x for x in lines if x.strip() and not x.startswith("Processing "))[-3000:]
        raise BuildError(f"MakeAppx could not make the package (all of its output: {log}):\n{near}")
    digest = hashlib.sha256(pkg.read_bytes()).hexdigest()
    (out / (pkg.name + ".sha256")).write_text(f"{digest}  {pkg.name}\n", encoding="ascii")
    (out / "AppxManifest.xml").write_text(msix_manifest(identity, version), encoding="utf-8")
    say(f"Store package: {pkg} ({pkg.stat().st_size / 1e6:,.0f} MB)\nSHA-256:       {digest}")
    return pkg


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("stage", choices=("bundle", "installer", "msix", "openfoam"))
    ap.add_argument("--work", default=str(REPO / "build" / "windows"))
    ap.add_argument("--out", default=str(REPO / "dist"))
    ap.add_argument("--commit", default="")
    ap.add_argument("--trial", action="store_true", help="bundle: a trial of this commit, not a release: its setup, its foot line and its records say so")
    ap.add_argument("--name", default="", help="msix: Package/Identity/Name from Partner Center")
    ap.add_argument("--publisher", default="", help="msix: Package/Identity/Publisher (CN=...)")
    ap.add_argument("--publisher-name", default="", help="msix: Package/Identity/PublisherDisplayName")
    a = ap.parse_args(argv)
    if a.stage == "bundle":
        build_bundle(Path(a.work), a.commit, a.trial)
    elif a.stage == "openfoam":                       # for the build server's own tests: BW_OPENFOAM_DIR names the folder
        shutil.rmtree(Path(a.out) / "openfoam", ignore_errors=True)
        say(f"OpenFOAM {OPENFOAM['version']}: {len(add_openfoam(Path(a.out), Path(a.work), for_tests=True))} program and library files in {Path(a.out) / 'openfoam'}")
    elif a.stage == "installer":
        build_installer(Path(a.work), Path(a.out))
    else:
        build_msix(Path(a.work), Path(a.out), msix_identity(a.name, a.publisher, a.publisher_name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
