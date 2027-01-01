#!/usr/bin/env python3
r"""Checks of the Windows bundle and of the installer, run by the build server after build.py (and by hand, on Windows):

    python packaging\windows\check.py tests      <work>   every test of the repository, run by the bundle's own Python
    python packaging\windows\check.py installer  <out>    install, run the demo and the installed start, uninstall
    python packaging\windows\check.py msix       <out>    the Store package: install it, start it from its Start-menu
                                                         entry, run the demo inside it, remove it (build server only)
    python packaging\windows\check.py standard-user <out> the setup program run by an ordinary Windows user with no
                                                         administrator rights: install where Setup proposes, run the
                                                         demo, uninstall (build server only: it makes a local user
                                                         for the check and removes it again)

"tests" needs BW_DEMO_CSV for the synthetic-mast tests (see .github/workflows/tests.yml) and the internet for pytest.
"installer" works on a copy of the user folder made for the check, so nothing of the person running it is touched,
except that the program is installed and removed again (it refuses to run where Bohemian Wind is already installed).
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LOCAL = urllib.request.build_opener(urllib.request.ProxyHandler({}))
APP_ID = "{6C0E7B5B-9B7E-4C55-A1B7-4E0F5C6F2D31}_is1"


class CheckError(SystemExit):
    def __init__(self, msg: str):
        super().__init__(f"CHECK FAILED: {msg}")


def say(msg: str) -> None:
    print(msg, flush=True)


def run(cmd: list, **kw) -> subprocess.CompletedProcess:
    say("  $ " + " ".join(str(c) for c in cmd)[:300])
    return subprocess.run([str(c) for c in cmd], **kw)  # noqa: S603


# ---------- every test, inside the bundle ----------

def side_by_side(python, files: list, also_on_path: list, env: dict, out: Path, workers: int | None = None) -> tuple:
    """The tests of these files, a few files at a time, as many at once as the machine has processors (four at most). One after the other they took
    from one to more than two hours on the build server. (passed, left out); CheckError when one fails or a part does not come to its end."""
    workers = workers or max(1, min(4, os.cpu_count() or 1))
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    files = sorted(files, key=lambda f: (-f.stat().st_size, f.name))                      # the long ones first, so that none is left for the end
    n = max(1, min(len(files), 6 * workers))
    parts = [files[i::n] for i in range(n)]

    def one(i: int) -> tuple:
        code = (f"import sys; sys.path.extend({also_on_path!r}); import pytest; "
                f"raise SystemExit(pytest.main([*{[str(f) for f in parts[i]]!r}, '-q', '-rs', '-p', 'no:cacheprovider', '--rootdir', {str(REPO)!r}]))")
        said, t0 = out / f"part-{i + 1:02d}.txt", time.time()
        with open(said, "w", encoding="utf-8") as f:
            r = subprocess.run([str(python), "-X", "utf8", "-c", code], env=env, cwd=REPO, stdout=f, stderr=subprocess.STDOUT)  # noqa: S603
        text = said.read_text(encoding="utf-8", errors="replace")
        end = next((x for x in reversed(text.splitlines()) if re.search(r"\d+ (passed|failed|skipped|error)|no tests ran", x)), "")
        say(f"  part {i + 1} of {n}, {len(parts[i])} files, {time.time() - t0:.0f} s: {end.strip('= ') or 'no end'}")
        good = bool(end) and (r.returncode == 0 or (r.returncode == 5 and not re.search(r"\d+ (failed|error)", end)))      # 5: every test of it was left out
        return good, text, *(int(m.group(1)) if (m := re.search(rf"(\d+) {w}", end)) else 0 for w in ("passed", "skipped"))
    with ThreadPoolExecutor(workers) as pool:
        got = list(pool.map(one, range(n)))
    for good, text, _, _ in got:
        for x in text.splitlines() if good else []:
            if x.startswith("SKIPPED"):
                say("  " + x)
    bad = [i + 1 for i, g in enumerate(got) if not g[0]]
    for i in bad:
        say(f"---------- part {i} ----------\n{got[i - 1][1]}")
    if bad:
        raise CheckError(f"tests failed inside the bundle: part {', '.join(map(str, bad))} of {n}.")
    return sum(g[2] for g in got), sum(g[3] for g in got)


def tests(work: Path) -> None:
    python = work / "bundle" / "python" / "python.exe"
    if not python.is_file():
        raise CheckError(f"no bundle in {work}: run 'build.py bundle' first.")
    tools = work / "pytest"
    shutil.rmtree(tools, ignore_errors=True)
    r = run([sys.executable, "-m", "pip", "--disable-pip-version-check", "install", "--quiet", "--target", tools, "pytest"])
    if r.returncode:
        raise CheckError("pytest could not be fetched.")
    # pytest comes from a folder outside the bundle, put last on the path: every package the tests use is the bundle's.
    env = {**os.environ, "BW_TEST_INSTALLED": "1", "MPLBACKEND": "Agg"}
    passed, skipped = side_by_side(python, sorted((REPO / "tests").glob("test_*.py")), [str(tools)], env, work / "test-output")
    say(f"Every test passed inside the bundle: {passed:,} passed, {skipped:,} left out.")
    demo = work / "demo-project"
    shutil.rmtree(demo, ignore_errors=True)
    r = run([python, "-m", "bohemian_wind", "demo", demo], cwd=work)
    if r.returncode or not any((demo / "permitting").glob("pack_*/index.html")):
        raise CheckError("the demo project did not run every calculation and its permitting evidence inside the bundle.")
    shutil.rmtree(demo, ignore_errors=True)
    say("The demo project ran every calculation and its permitting evidence inside the bundle.")
    # CFD on this very machine: how many solvers suit it, then a real quick run stopped the way the Start menu entry stops it
    person = work / "cfd-user"
    shutil.rmtree(person, ignore_errors=True)
    person.mkdir()
    env = {**os.environ, "USERPROFILE": str(person), "HOME": str(person)}
    r = run([python, "-m", "bohemian_wind", "cfd", "measure", "--counts", "1,2,3"], env=env, cwd=work)
    if r.returncode:
        raise CheckError("the CFD solvers could not be measured inside the bundle.")
    r = run([python, "-m", "bohemian_wind", "cfd", "trial", "--minutes", "2.5"], env=env, cwd=work, capture_output=True, text=True)
    print(r.stdout, flush=True)
    last = next((x for x in reversed(r.stdout.splitlines()) if x.startswith("CFD trial:")), "")
    got = re.search(r"\(([\d.]+) s at worst.*The stop took ([\d.]+) s and no solver was left", last)
    if r.returncode or not got:
        raise CheckError(f"the CFD trial run did not end with a clean stop inside the bundle:\n{r.stdout[-2000:]}\n{r.stderr[-2000:]}")
    if float(got.group(1)) > 2.0 or float(got.group(2)) > 10.0:
        raise CheckError(f"during the CFD trial the program needed {got.group(1)} s to answer (2 allowed) and {got.group(2)} s to stop (10 allowed).")
    shutil.rmtree(person, ignore_errors=True)
    say("CFD: the solvers were measured, the program answered while they worked, and a stop from outside the page ended the run.")


# ---------- the installer ----------

def ping(port: int) -> bool:
    try:
        with LOCAL.open(f"http://127.0.0.1:{port}/ping", timeout=2) as r:
            return json.loads(r.read()).get("app") == "bohemian-wind"
    except (OSError, ValueError):
        return False


def processes():
    """The program's own way to name a process for certain (flow/procs.py needs nothing but Python)."""
    import importlib.util  # noqa: PLC0415
    spec = importlib.util.spec_from_file_location("bw_procs", REPO / "bohemian_wind" / "flow" / "procs.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def wait_for(what, seconds: float, step: float = 0.5):
    t0 = time.time()
    while time.time() - t0 < seconds:
        got = what()
        if got:
            return got
        time.sleep(step)
    return None


def registered() -> str | None:
    """Where Windows says Bohemian Wind is installed for this user, or None."""
    import winreg  # noqa: PLC0415
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_ID}") as k:
            return str(winreg.QueryValueEx(k, "InstallLocation")[0])
    except OSError:
        return None


def start_times(python: Path, pythonw: Path, env: dict, target: Path, person: Path, n: int = 5) -> None:
    """How long the installed program takes until it answers, n times: from the click to its first sign on the screen, and until the page can
    be used. It is told and stops nothing: a build machine is no user's laptop, and the figure is there to be compared with the next build."""
    state_file, first, ready = person / ".bohemian-wind" / "app.json", [], []
    for _ in range(n):
        with contextlib.suppress(OSError):
            state_file.unlink()
        t0 = time.time()
        p = subprocess.Popen([str(pythonw), "-m", "bohemian_wind", "desktop", "--no-window"], env=env, cwd=target)  # noqa: S603
        try:
            def answers(whole: bool) -> bool:
                try:
                    port = json.loads(state_file.read_text(encoding="utf-8"))["port"] if state_file.is_file() else 8765      # the port it asks for first
                    with LOCAL.open(f"http://127.0.0.1:{port}/ping", timeout=5) as r:
                        got = json.loads(r.read())
                    return got.get("app") == "bohemian-wind" and not (whole and got.get("starting"))
                except (OSError, ValueError, KeyError):
                    return False
            if wait_for(lambda: answers(False), 60, 0.05):
                first.append(time.time() - t0)
            if wait_for(lambda: answers(True), 60, 0.05):
                ready.append(time.time() - t0)
        finally:
            run([python, "-m", "bohemian_wind", "desktop", "--quit"], env=env, cwd=target, capture_output=True, text=True, timeout=120)
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(timeout=60)
            if p.poll() is None:
                p.kill()
    for what, took in (("the first sign", first), ("the page can be used", ready)):
        if took:
            say(f"   start of the installed program, {what}: {sorted(took)[len(took) // 2]:.1f} s, the middle one of {len(took)} ({min(took):.1f} to {max(took):.1f})")


def installer(out: Path) -> None:
    exes = sorted(out.glob("BohemianWind-*-Setup.exe"))
    if len(exes) != 1:
        raise CheckError(f"expected one setup program in {out}, found {len(exes)}.")
    exe = exes[0]
    if registered():
        raise CheckError(f"Bohemian Wind is already installed here ({registered()}): this check installs and removes it.")
    scratch = Path(tempfile.mkdtemp(prefix="bw-check-")).resolve()      # the long form: Windows may hand out C:\Users\RUNNER~1\...
    target = scratch / "Bohemian Wind"                 # a folder name with a space, as a user's would have
    person = scratch / "user folder"                   # the application's settings and log go here, not to the real user
    person.mkdir()
    start_menu = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Bohemian Wind.lnk"
    stop_entry = start_menu.with_name("Bohemian Wind - stop the CFD run.lnk")       # works when the page does not answer
    env = {**os.environ, "USERPROFILE": str(person), "HOME": str(person), "BOHEMIAN_WIND_CLOSE_AFTER_S": "2",
           "PYTHONPATH": str(REPO), "PYTHONHOME": str(REPO)}      # hostile on purpose: the installed Python must ignore both
    log = out / "install.log"
    say(f"1. Install {exe.name} ({exe.stat().st_size / 1e6:,.0f} MB) into {target}")
    t0 = time.time()
    r = run([exe, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/CURRENTUSER", f"/DIR={target}", f"/LOG={log}"])
    if r.returncode:
        raise CheckError(f"the setup program ended with {r.returncode}; see {log}.")
    python, pythonw = target / "python" / "python.exe", target / "python" / "pythonw.exe"
    for f in (python, pythonw, target / "icon.ico", target / "README.txt", target / "licenses" / "PACKAGES.txt",
              target / "licenses" / "LIBRARIES.txt", target / "licenses" / "Python-LICENSE.txt", start_menu, stop_entry):
        if not f.is_file():
            raise CheckError(f"after the installation {f} is missing.")
    n = sum(1 for f in target.rglob("*") if f.is_file())
    say(f"   installed in {time.time() - t0:.0f} s: {n:,} files; registered at {registered()}")
    if not registered() or Path(registered()).resolve() != target.resolve():
        raise CheckError("Windows does not list the installation where it was made.")
    try:
        say("2. The installed copy looks nowhere but in its own folder")
        code = ("import sys, bohemian_wind, numpy, py_wake, rasterio, tkinter; "
                "print('SEEN', bohemian_wind.__file__, '|', bohemian_wind.__version__, '|', sys.flags.isolated, '|', ';'.join(sys.path))")
        r = run([python, "-c", code], env=env, cwd=REPO, capture_output=True, text=True)
        seen = next((x for x in r.stdout.splitlines() if x.startswith("SEEN ")), "")
        if r.returncode or not seen:
            raise CheckError(f"the installed Python does not start cleanly:\n{r.stdout}\n{r.stderr[-2000:]}")
        where, version, _, path = [x.strip() for x in seen[5:].split("|")]
        inside = target.resolve()
        stray = [p for p in [where, *path.split(";")] if p and inside not in [Path(p).resolve(), *Path(p).resolve().parents]]
        if stray:
            raise CheckError(f"the installed copy looks outside its folder {inside}: {stray}")
        say(f"   Bohemian Wind {version} from {where}")

        r = run([python, "-m", "bohemian_wind", "cfd", "stop"], env=env, cwd=scratch, capture_output=True, text=True)
        if r.returncode != 1 or "No CFD run of Bohemian Wind is going" not in r.stdout:
            raise CheckError(f"\"stop the CFD run\" does not say that nothing is running:\n{r.stdout}\n{r.stderr[-2000:]}")
        say("   \"stop the CFD run\" answers when nothing is running")

        say("3. The demo project, every calculation and its permitting evidence, by the installed copy")
        demo = scratch / "demo project"
        r = run([python, "-m", "bohemian_wind", "demo", demo], env=env, cwd=scratch)
        if r.returncode or not any((demo / "permitting").glob("pack_*/index.html")):
            raise CheckError("the demo project did not run every calculation and its permitting evidence in the installed copy.")

        try:
            start_times(python, pythonw, env, target, person)
        except Exception as e:  # noqa: BLE001  (a time that could not be taken is no fault of the setup)
            say(f"   the start was not timed: {type(e).__name__}: {e}")

        say("4. The installed start, as the Start-menu entry runs it (no console), then a second start, then stop")
        port = 8765
        first = subprocess.Popen([str(pythonw), "-m", "bohemian_wind", "desktop", "--no-window"], env=env, cwd=target)  # noqa: S603
        try:
            state_file = person / ".bohemian-wind" / "app.json"
            if not wait_for(state_file.is_file, 120):
                raise CheckError("the installed start did not come up (no app.json after two minutes).")
            port = int(json.loads(state_file.read_text(encoding="utf-8"))["port"])
            if not wait_for(lambda: ping(port), 30):
                raise CheckError(f"the installed start wrote its state but does not answer on port {port}.")
            with LOCAL.open(f"http://127.0.0.1:{port}/", timeout=10) as page:
                html = page.read().decode("utf-8")
            token = re.search(r'name="bw-token" content="([^"]+)"', html).group(1)
            req = urllib.request.Request(f"http://127.0.0.1:{port}/api/state", headers={"X-BW-Token": token, "X-BW-Page": "check"})
            with LOCAL.open(req, timeout=30) as st:
                state = json.loads(st.read())
            if state["app"]["version"] != version:
                raise CheckError(f"the page answers as version {state['app']['version']}, the package is {version}.")
            for asset in ("/static/app.js", "/static/app.css", "/static/img/icon.png", "/static/fonts/lato-latin-400-normal.woff2",
                          "/static/fonts/inter-latin-wght-normal.woff2"):
                with LOCAL.open(f"http://127.0.0.1:{port}{asset}", timeout=10) as a:
                    if a.status != 200 or not a.read(16):
                        raise CheckError(f"{asset} is not served by the installed copy.")
            second = run([pythonw, "-m", "bohemian_wind", "desktop", "--no-window"], env=env, cwd=target, timeout=120)
            if second.returncode or first.poll() is not None:
                raise CheckError("a second start did not leave the first copy running and end by itself.")
            log_text = (person / ".bohemian-wind" / "app.log").read_text(encoding="utf-8")
            if "is running at" not in log_text:
                raise CheckError(f"without a console the messages should be in app.log; it holds:\n{log_text[-800:]}")
            r = run([python, "-m", "bohemian_wind", "desktop", "--quit"], env=env, cwd=target, capture_output=True, text=True, timeout=120)
            if r.returncode or "has stopped" not in r.stdout or first.wait(timeout=60) != 0:
                raise CheckError(f"the running copy did not stop when asked: {r.stdout} {r.stderr[-500:]}")
            say(f"   ran on port {port}, served its page, kept one copy, wrote its log, stopped when asked")
            # and the end by itself when its last window is closed
            third = subprocess.Popen([str(pythonw), "-m", "bohemian_wind", "desktop", "--no-window"], env=env, cwd=target)  # noqa: S603
            try:
                if not wait_for(state_file.is_file, 120):
                    raise CheckError("the installed start did not come up a second time.")
                port = int(json.loads(state_file.read_text(encoding="utf-8"))["port"])
                if not wait_for(lambda: ping(port), 30):
                    raise CheckError(f"the installed start does not answer on port {port} the second time.")
                with LOCAL.open(f"http://127.0.0.1:{port}/", timeout=10) as page:
                    token = re.search(r'name="bw-token" content="([^"]+)"', page.read().decode("utf-8")).group(1)
                for path, body in (("/api/state", None), ("/api/bye", json.dumps({"token": token, "page": "w"}).encode())):
                    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body,
                                                 headers={"X-BW-Token": token, "X-BW-Page": "w", "Content-Type": "application/json"})
                    LOCAL.open(req, timeout=30).close()
                if third.wait(timeout=60) != 0:
                    raise CheckError("the installed start did not end cleanly after its last window was closed.")
                say("   ended by itself after its last window was closed")
            finally:
                if third.poll() is None:
                    third.kill()
        finally:
            if first.poll() is None:
                first.kill()
    finally:
        say("5. Uninstall")
        unins = target / "unins000.exe"
        if unins.is_file():
            run([unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"])
            # the uninstaller works from a copy of itself and returns at once: wait until it has finished
            wait_for(lambda: not target.exists() and not registered() and not start_menu.exists() and not stop_entry.exists(), 180)
    left = [str(f.relative_to(target)) for f in target.rglob("*")] if target.exists() else []
    if left or registered() or start_menu.exists() or stop_entry.exists():
        raise CheckError(f"after the removal: {len(left)} files left ({left[:8]}), registered: {registered()}, "
                         f"Start-menu entries still there: {start_menu.exists() or stop_entry.exists()}.")
    shutil.rmtree(scratch, ignore_errors=True)
    say("The installer installs, the installed copy works, and the removal leaves nothing behind.")


# ---------- the Store package ----------

def powershell(script: str, what: str) -> str:
    """Windows PowerShell 5.1, which has the Appx commands. Its output; a failure stops the check."""
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",  # noqa: S603,S607
                        "$ErrorActionPreference = 'Stop'; " + script], capture_output=True, text=True, errors="replace")
    if r.returncode:
        raise CheckError(f"{what}:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r.stdout.strip()


def find_signtool() -> Path:
    kits = Path(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)") / "Windows Kits" / "10" / "bin"
    found = sorted(kits.glob("10.*/x64/signtool.exe"), key=lambda f: [int(x) for x in f.parent.parent.name.split(".")])
    if not found:
        raise CheckError("SignTool.exe of the Windows SDK was not found.")
    return found[-1]


def quit_app(port: int) -> None:
    with LOCAL.open(f"http://127.0.0.1:{port}/", timeout=10) as page:
        token = re.search(r'name="bw-token" content="([^"]+)"', page.read().decode("utf-8")).group(1)
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/quit", data=b"{}", method="POST",
                                 headers={"X-BW-Token": token, "Content-Type": "application/json"})
    LOCAL.open(req, timeout=10).close()


def msix(out: Path) -> None:
    """The Store package, the way a Store user gets it: installed by Windows into its read-only folder, started by
    Windows from its Start-menu entry (in the package's context), the demo run inside that context, then removed.
    Windows installs only a signed package, so this signs a copy with a certificate made for the check and trusted on
    this computer for the length of it. It uses the user folder of the account that runs it: build server only."""
    import zipfile  # noqa: PLC0415
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise CheckError("the package check trusts a certificate of its own on this computer and starts the program in "
                         "your own user folder: it runs on the build server only.")
    pkgs = sorted(out.glob("BohemianWind-*.msix"))
    if len(pkgs) != 1:
        raise CheckError(f"expected one package in {out}, found {len(pkgs)}.")
    pkg = pkgs[0]
    manifest = zipfile.ZipFile(pkg).read("AppxManifest.xml").decode("utf-8")
    ident = re.search(r'<Identity Name="([^"]+)" Publisher="([^"]+)" Version="([^"]+)"', manifest)
    name, publisher, pversion = ident.groups()
    publisher = publisher.replace("&quot;", '"').replace("&amp;", "&")
    scratch = Path(tempfile.mkdtemp(prefix="bw-msix-", dir=str(out.parent))).resolve()   # not under AppData (step 4), no space
    if " " in str(scratch):
        raise CheckError(f"the check's folder {scratch} must have no space in its path: put the package elsewhere.")
    signed = scratch / pkg.name
    shutil.copyfile(pkg, signed)
    pfx, cer = scratch / "check.pfx", scratch / "check.cer"
    say(f"1. Sign a copy of {pkg.name} ({pkg.stat().st_size / 1e6:,.0f} MB) for the check, as {publisher}")
    thumb = powershell(
        f"$c = New-SelfSignedCertificate -Type Custom -Subject '{publisher}' -KeyUsage DigitalSignature "
        "-FriendlyName 'Bohemian Wind package check' -CertStoreLocation Cert:\\CurrentUser\\My "
        "-TextExtension @('2.5.29.37={text}1.3.6.1.5.5.7.3.3', '2.5.29.19={text}'); "
        f"$pw = ConvertTo-SecureString -String 'check' -Force -AsPlainText; "
        f"Export-PfxCertificate -Cert $c -FilePath '{pfx}' -Password $pw | Out-Null; "
        f"Export-Certificate -Cert $c -FilePath '{cer}' | Out-Null; "
        f"Import-Certificate -FilePath '{cer}' -CertStoreLocation Cert:\\LocalMachine\\TrustedPeople | Out-Null; "
        "$c.Thumbprint", "the check's certificate could not be made")
    r = run([find_signtool(), "sign", "/fd", "SHA256", "/f", pfx, "/p", "check", signed], capture_output=True, text=True)
    if r.returncode:
        raise CheckError(f"SignTool could not sign the copy:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    state_file = Path.home() / ".bohemian-wind" / "app.json"
    demo = scratch / "demo"
    try:
        say("2. Install it")
        t0 = time.time()
        powershell(f"Add-AppxPackage -Path '{signed}'", "Windows did not install the package")
        got = json.loads(powershell(f"Get-AppxPackage -Name '{name}' | Select-Object InstallLocation, PackageFamilyName, Version "
                                    "| ConvertTo-Json -Compress", "the installed package is not listed"))
        where, family = Path(got["InstallLocation"]), got["PackageFamilyName"]
        say(f"   installed in {time.time() - t0:.0f} s, version {got['Version']}, at {where}")
        if got["Version"] != pversion:
            raise CheckError(f"Windows lists version {got['Version']}, the package is {pversion}.")
        for rel in ("python\\pythonw.exe", "python\\python.exe", "licenses\\PACKAGES.txt", "licenses\\Bohemian-Wind-LICENSE.txt",
                    "openfoam", "Assets\\Square44x44Logo.png"):
            if not (where / rel).exists():
                raise CheckError(f"{rel} is not in the installed package.")

        say("3. Start it as the Start-menu entry does, in the package's context")
        if state_file.exists():
            state_file.unlink()
        started = time.time()
        subprocess.run(["explorer.exe", f"shell:AppsFolder\\{family}!App"])  # noqa: S603,S607  (its exit code means nothing)
        if not wait_for(state_file.is_file, 240):
            raise CheckError("the package's Start-menu entry did not start the program (no app.json after four minutes).")
        state = json.loads(state_file.read_text(encoding="utf-8"))
        port, pid = int(state["port"]), int(state["pid"])
        if not wait_for(lambda: ping(port), 30):
            raise CheckError(f"the packaged program wrote its state but does not answer on port {port}.")
        exe = powershell(f"(Get-Process -Id {pid}).Path", "the packaged program's process is not there")
        if not exe.lower().startswith(str(where).lower() + "\\"):
            raise CheckError(f"the program runs from {exe}, not from the package at {where}.")
        with LOCAL.open(f"http://127.0.0.1:{port}/static/app.js", timeout=10) as a:
            if a.status != 200 or not a.read(16):
                raise CheckError("the packaged program does not serve its page.")
        say(f"   ready {time.time() - started:.0f} s after the start, version {state['version']}, from {exe}")
        quit_app(port)
        if not wait_for(lambda: not ping(port), 60):
            raise CheckError("the packaged program did not stop when asked.")

        say("   its second Start-menu entry, \"stop the CFD run\", asks a run to stop")
        ids = powershell(f"((Get-AppxPackage -Name '{name}' | Get-AppxPackageManifest).Package.Applications.Application | ForEach-Object Id) -join ','",
                         "the installed package's entries are not listed")
        if ids != "App,StopCfd":
            raise CheckError(f"the installed package has the Start-menu entries {ids}, not App and StopCfd.")
        me = os.getpid()
        running, halt = state_file.with_name(f"cfd-running-{me}.json"), state_file.with_name(f"cfd-stop-{me}")
        halt.unlink(missing_ok=True)
        running.write_text(json.dumps({"pid": me, "born": processes().born(me), "started": "the check", "what": "run", "solvers": [], "work": None,   # a run that never answers
                                       "stop": halt.name}), encoding="utf-8")
        try:
            powershell(f"Invoke-CommandInDesktopPackage -PackageFamilyName '{family}' -AppId StopCfd "
                       f"-Command '{where / 'python' / 'python.exe'}' -Args '-m bohemian_wind cfd stop --wait 3'",
                       "the stop could not be started inside the package")
            if not wait_for(halt.is_file, 120):
                raise CheckError("\"stop the CFD run\" of the package did not ask the run to stop (no stop request after two minutes).")
        finally:
            time.sleep(5)                                 # its three seconds of waiting are over
            running.unlink(missing_ok=True)
            halt.unlink(missing_ok=True)

        say("4. The demo project, every calculation and its permitting evidence, inside the package's context")
        # A Store app's writes under AppData go to a private copy; the demo folder is elsewhere, as a user's projects are.
        powershell(f"Invoke-CommandInDesktopPackage -PackageFamilyName '{family}' -AppId App "
                   f"-Command '{where / 'python' / 'python.exe'}' -Args '-m bohemian_wind demo {demo}'",
                   "the demo could not be started inside the package")
        if not wait_for(lambda: any((demo / "permitting").glob("pack_*/index.html")), 1200, 5):
            raise CheckError(f"the demo project did not run every calculation and its permitting evidence inside the package (in {demo}).")
        say("   ran every calculation and its permitting evidence")
    finally:
        say("5. Remove it, and the check's certificate")
        subprocess.run(["powershell.exe", "-NoProfile", "-Command",  # noqa: S603,S607
                        f"Get-AppxPackage -Name '{name}' | Remove-AppxPackage; "
                        f"Get-ChildItem Cert:\\LocalMachine\\TrustedPeople, Cert:\\CurrentUser\\My | "
                        f"Where-Object Subject -eq '{publisher}' | Remove-Item"], capture_output=True)
    left = powershell(f"Get-AppxPackage -Name '{name}' | Measure-Object | Select-Object -ExpandProperty Count", "the package list")
    if left != "0":
        raise CheckError("the package is still installed after its removal.")
    shutil.rmtree(scratch, ignore_errors=True)
    say("The Store package installs, starts from its Start-menu entry, runs the demo in its own context, and is removed.")


# ---------- the setup program, run by an ordinary user ----------

STANDARD_USER = "bwcheckuser"
STANDARD_DIR = Path(r"C:\bw-standard-user")

# What the ordinary user runs: install where Setup proposes, ask the installed copy for its version, run the demo,
# uninstall. Whatever happens, result.json says how far it got.
INNER_PS1 = r"""
$ErrorActionPreference = 'Continue'
$w = 'C:\bw-standard-user'
$res = [ordered]@{ stage = 'start' }
try {
  $res.user = (whoami)
  # A process started with a name and password inherits the starter's environment: put the user's own folders in it,
  # as a session of the user's would have them (Setup unpacks into TEMP).
  $env:USERPROFILE = [Environment]::GetFolderPath('UserProfile')
  $env:APPDATA = [Environment]::GetFolderPath('ApplicationData')
  $env:LOCALAPPDATA = [Environment]::GetFolderPath('LocalApplicationData')
  $env:TEMP = Join-Path $env:LOCALAPPDATA 'Temp'
  $env:TMP = $env:TEMP
  $env:USERNAME = [Environment]::UserName
  $env:HOMEDRIVE = Split-Path -Qualifier $env:USERPROFILE
  $env:HOMEPATH = Split-Path -NoQualifier $env:USERPROFILE
  New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null
  Set-Location $w
  $res.profile = $env:USERPROFILE
  $id = [Security.Principal.WindowsIdentity]::GetCurrent()
  $res.admin = ([Security.Principal.WindowsPrincipal]$id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
  $res.stage = 'setup'
  $t0 = Get-Date
  $p = Start-Process -FilePath "$w\setup.exe" -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART','/SP-','/CURRENTUSER',"/LOG=$w\setup.log" -Wait -PassThru
  $res.setup_exit = $p.ExitCode
  $res.setup_seconds = [int]((Get-Date) - $t0).TotalSeconds
  $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\__APP_ID__'
  $loc = (Get-ItemProperty -Path $key -ErrorAction SilentlyContinue).InstallLocation
  $res.install_location = "$loc"
  $res.start_menu = Test-Path (Join-Path $env:APPDATA 'Microsoft\Windows\Start Menu\Programs\Bohemian Wind.lnk')
  if ($loc -and (Test-Path (Join-Path $loc 'python\python.exe'))) {
    $py = Join-Path $loc 'python\python.exe'
    $res.stage = 'version'
    $res.version = "$(& $py -c 'import bohemian_wind; print(bohemian_wind.__version__)' 2>$null)".Trim()
    $res.stage = 'demo'
    $t0 = Get-Date
    & $py -m bohemian_wind demo "$w\demo" *> "$w\demo.log"
    $res.demo_exit = $LASTEXITCODE
    $res.demo_seconds = [int]((Get-Date) - $t0).TotalSeconds
    $res.demo_pack = [bool](Get-ChildItem "$w\demo\permitting\pack_*\index.html" -ErrorAction SilentlyContinue)
    $res.stage = 'uninstall'
    Start-Process -FilePath (Join-Path $loc 'unins000.exe') -ArgumentList '/VERYSILENT','/SUPPRESSMSGBOXES','/NORESTART' -Wait
    for ($i = 0; $i -lt 90 -and (Test-Path $loc); $i++) { Start-Sleep -Seconds 2 }
    $res.removed = -not (Test-Path $loc)
    $res.still_registered = [bool](Get-ItemProperty -Path $key -ErrorAction SilentlyContinue)
  }
  $res.stage = 'done'
} catch {
  $res.error = "$_"
} finally {
  $res | ConvertTo-Json | Set-Content -Path "$w\result.json" -Encoding UTF8
}
"""

# Run by the build server's own (administrator) user: make the ordinary user, let it use the check's folder, and start
# the script above as that user. First the plain way (a process started with the user's name and password, its profile
# loaded); where the build server does not allow that, a scheduled task of the user's, with the right to run one.
OUTER_PS1 = r"""
$user = '__USER__'
$w = 'C:\bw-standard-user'
$pw = $env:BW_CHECK_PW
$sec = ConvertTo-SecureString $pw -AsPlainText -Force
if (Get-LocalUser -Name $user -ErrorAction SilentlyContinue) { Remove-LocalUser -Name $user }
New-LocalUser -Name $user -Password $sec -PasswordNeverExpires -AccountNeverExpires -Description 'Bohemian Wind setup check (temporary)' | Out-Null
Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $user -ErrorAction SilentlyContinue
icacls $w /grant "${user}:(OI)(CI)M" /T /Q | Out-Null
$cmd = "-NoProfile -NonInteractive -ExecutionPolicy Bypass -File $w\inner.ps1"
$how = ''
try {
  $cred = New-Object System.Management.Automation.PSCredential("$env:COMPUTERNAME\$user", $sec)
  Start-Process -FilePath 'powershell.exe' -ArgumentList $cmd -Credential $cred -LoadUserProfile -WorkingDirectory $w | Out-Null
  $how = 'a process started as the user'
} catch {
  Write-Output "Started as the user: not possible here ($_). Trying a scheduled task."
  $sid = (Get-LocalUser -Name $user).SID.Value
  $cfg = Join-Path $w 'rights.inf'
  secedit /export /cfg $cfg /areas USER_RIGHTS | Out-Null
  $lines = Get-Content $cfg
  if ($lines -match '^SeBatchLogonRight') { $lines = $lines -replace '^(SeBatchLogonRight\s*=\s*.*)$', ('$1,*' + $sid) }
  else { $lines = $lines -replace '^\[Privilege Rights\]$', ("[Privilege Rights]`r`nSeBatchLogonRight = *" + $sid) }
  Set-Content -Path $cfg -Value $lines -Encoding Unicode
  secedit /configure /db (Join-Path $w 'rights.sdb') /cfg $cfg /areas USER_RIGHTS | Out-Null
  $action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument $cmd -WorkingDirectory $w
  Register-ScheduledTask -TaskName 'bw-standard-user-check' -Action $action -User "$env:COMPUTERNAME\$user" -Password $pw -RunLevel Limited -Force | Out-Null
  Start-ScheduledTask -TaskName 'bw-standard-user-check'
  $how = 'a scheduled task of the user'
}
Write-Output "STARTED $how"
"""

CLEANUP_PS1 = r"""
$ErrorActionPreference = 'Continue'
Unregister-ScheduledTask -TaskName 'bw-standard-user-check' -Confirm:$false -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process | Where-Object { $_.ExecutablePath -like 'C:\bw-standard-user\*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
$u = Get-LocalUser -Name '__USER__' -ErrorAction SilentlyContinue
if ($u) {
  $sid = $u.SID.Value
  Get-CimInstance Win32_UserProfile | Where-Object { $_.SID -eq $sid } | Remove-CimInstance -ErrorAction SilentlyContinue
  Remove-LocalUser -Name '__USER__' -ErrorAction SilentlyContinue
}
Write-Output ('user left: ' + [bool](Get-LocalUser -Name '__USER__' -ErrorAction SilentlyContinue))
"""


def standard_user_verdict(res: dict, version: str) -> list:
    """What is wrong with an ordinary user's install, as result.json reports it (an empty list: nothing)."""
    bad = []
    if res.get("error"):
        bad.append(f"the user's script stopped at '{res.get('stage')}': {res['error']}")
    if res.get("admin") is not False:
        bad.append("the check did not run as an ordinary user (administrator rights were present, or not reported)")
    if res.get("setup_exit") != 0:
        bad.append(f"the setup program ended with {res.get('setup_exit')} for an ordinary user (see setup.log)")
    elif not res.get("install_location"):
        bad.append("Setup ended with 0 but Windows does not list the installation for the user")
    else:
        if not res.get("start_menu"):
            bad.append("no Start-menu entry was made for the user")
        if res.get("version") != version:
            bad.append(f"the installed copy answers as version {res.get('version')!r}, the setup program is {version}")
        if res.get("demo_exit") != 0 or not res.get("demo_pack"):
            bad.append(f"the demo did not run every calculation and its permitting evidence for the user (exit {res.get('demo_exit')}; see demo.log)")
        if not res.get("removed") or res.get("still_registered"):
            bad.append("the removal left the program or its entry in Windows behind")
    return bad


def standard_user(out: Path) -> None:
    """The setup program, installed, used and removed by a Windows user without administrator rights. For the build
    server only: it makes a local user for the check (a random password that is never written down) and removes the
    user and its profile again."""
    import secrets  # noqa: PLC0415
    exes = sorted(out.glob("BohemianWind-*-Setup.exe"))
    if len(exes) != 1:
        raise CheckError(f"expected one setup program in {out}, found {len(exes)}.")
    if not (os.environ.get("CI") or os.environ.get("BW_ALLOW_STANDARD_USER_CHECK")):
        raise CheckError("this check makes and removes a Windows user: it is for the build server. Set "
                         "BW_ALLOW_STANDARD_USER_CHECK=1 to run it on a test machine of your own.")
    exe = exes[0]
    version = re.sub(r"-trial-[0-9a-f]{7}$", "", exe.name[len("BohemianWind-"):-len("-Setup.exe")])       # a trial carries its commit in the name
    work = STANDARD_DIR
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    shutil.copy2(exe, work / "setup.exe")
    (work / "inner.ps1").write_text(INNER_PS1.replace("__APP_ID__", APP_ID), encoding="utf-8-sig")
    say(f"1. An ordinary Windows user ({STANDARD_USER}, in the group Users only) installs {exe.name}")
    admin_dir = Path(tempfile.mkdtemp(prefix="bw-std-")).resolve()       # the build server's own scripts: not the user's to change
    os.environ["BW_CHECK_PW"] = secrets.token_urlsafe(18) + "aZ9!"
    res, problems = {}, []
    try:
        (admin_dir / "outer.ps1").write_text(OUTER_PS1.replace("__USER__", STANDARD_USER), encoding="utf-8-sig")
        said = powershell(f"& '{admin_dir / 'outer.ps1'}'", "the ordinary user could not be made or started")
        say("   " + said.replace("\n", "\n   "))
        got = wait_for((work / "result.json").is_file, 40 * 60, 5)
        if not got:
            tail = (work / "setup.log").read_text(encoding="utf-8", errors="replace")[-1500:] if (work / "setup.log").is_file() else "no setup.log"
            raise CheckError(f"the ordinary user's run did not finish within 40 minutes.\n{tail}")
        time.sleep(2)
        res = json.loads((work / "result.json").read_text(encoding="utf-8-sig"))
        say("2. What the user's run reports: " + json.dumps(res))
        problems = standard_user_verdict(res, version)
    finally:
        os.environ.pop("BW_CHECK_PW", None)
        try:
            (admin_dir / "cleanup.ps1").write_text(CLEANUP_PS1.replace("__USER__", STANDARD_USER), encoding="utf-8-sig")
            say("3. Remove the user: " + powershell(f"& '{admin_dir / 'cleanup.ps1'}'", "the user could not be removed"))
        except CheckError as e:
            say(f"   {e}")
    if problems:
        for name in ("setup.log", "demo.log"):
            f = work / name
            if f.is_file():
                say(f"--- the end of {name} ---\n" + f.read_text(encoding="utf-8", errors="replace")[-2500:])
        raise CheckError("an ordinary user could not install, use and remove the program: " + "; ".join(problems))
    shutil.rmtree(work, ignore_errors=True)
    shutil.rmtree(admin_dir, ignore_errors=True)
    say(f"An ordinary user installed it in {res.get('setup_seconds')} s without administrator rights, ran the demo in "
        f"{res.get('demo_seconds')} s, and removed it.")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) != 2 or argv[0] not in ("tests", "installer", "msix", "standard-user"):
        print(__doc__)
        return 2
    if sys.platform != "win32":
        raise CheckError("these checks run on Windows.")
    {"tests": tests, "installer": installer, "msix": msix, "standard-user": standard_user}[argv[0]](Path(argv[1]).resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
