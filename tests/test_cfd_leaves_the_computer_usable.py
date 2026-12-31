"""A CFD run goes on in the background: below the priority of other programs, and "Stop" ends it while every solver is
at full work. How many solvers run at a time is in test_cfd_on_a_held_back_computer.py."""
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from bohemian_wind import terrain as tr
from bohemian_wind.app import server as srv
from bohemian_wind.flow import cfd
from bohemian_wind.project import Project
from test_app import _call
from test_desktop import free_port


def test_a_solver_runs_below_the_priority_of_other_programs(tmp_path, monkeypatch):
    f = tmp_path / "say.py"
    f.write_text("import os, sys\n"
                 "if os.name == 'nt':\n"
                 "    import ctypes\n"
                 "    k = ctypes.windll.kernel32\n"
                 "    k.GetCurrentProcess.restype = ctypes.c_void_p\n"
                 "    print('class', k.GetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess())))\n"
                 "else:\n"
                 "    print('nice', os.nice(0))\n", encoding="utf-8")
    here = {"bin": str(os.path.dirname(sys.executable)), "env": dict(os.environ)}
    name = os.path.splitext(os.path.basename(sys.executable))[0]
    said = cfd._run(here, tmp_path, [name, str(f)], "log.say")
    if os.name == "nt":
        assert "class 16384" in said                                                 # BELOW_NORMAL_PRIORITY_CLASS
    else:
        assert int(said.split("nice")[1]) >= os.nice(0) + 10 or int(said.split("nice")[1]) == 19


@pytest.fixture
def busy_solvers(monkeypatch, tmp_path):
    """OpenFOAM's place taken by programs that keep a processor each at full work and never end by themselves."""
    burn = tmp_path / "burn.py"
    burn.write_text("while True:\n    pass\n", encoding="utf-8")
    started = []
    real = subprocess.Popen

    class Seen(real):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            if str(burn) in [str(x) for x in (a[0] if a else k.get("args") or [])]:  # a solver, and not the guard that watches over them
                started.append(self)
    monkeypatch.setattr(cfd.subprocess, "Popen", Seen)
    monkeypatch.setattr(cfd, "find_openfoam", lambda: {"bin": "", "env": dict(os.environ), "label": "none", "version": "v2606"})
    monkeypatch.setattr(cfd, "_command", lambda of, case, args: ["nice", "-n", "10", sys.executable, str(burn)] if os.name != "nt" else [sys.executable, str(burn)])
    monkeypatch.setattr(cfd, "side_by_side", lambda *a, **k: 10)                     # what a 16-thread laptop gets
    yield started
    for p in started:
        if p.poll() is None:
            p.kill()


def test_stop_ends_a_run_while_ten_solvers_are_at_full_work(busy_solvers, monkeypatch, tmp_path):
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    g = tr.from_function(lambda x, y: 1000.0 + 0 * x, 0.0, 30.0, half_km=3, res=100)
    p = Project.create(tmp_path / "p", "Hill", 0.0, 30.0, 1000)

    def step(self, log=print):
        cfd.run(g, [30.0 * i for i in range(12)], tmp_path / "out", 1500.0, cfd.Settings(cell_m=300.0, buffer_m=1500.0, layers=12), log=log, stop=self.halt)
    monkeypatch.setattr(Project, "run_map", step)
    server, app, url = srv.serve(free_port(), open_browser=False, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        app.set_project(p)
        job = app.start(["map"])
        t0 = time.time()
        while len(busy_solvers) < 10 and time.time() - t0 < 60:
            time.sleep(0.2)
        assert len(busy_solvers) == 10 and all(x.poll() is None for x in busy_solvers)
        waits = []
        for _ in range(5):                                                           # the page asks where the run is
            t = time.time()
            assert _call(url + f"api/job?id={job['id']}", token=app.token)[0] == 200
            waits.append(time.time() - t)
        assert max(waits) < 5
        with app.gate:                                                               # and "Stop" waits for no other request
            t = time.time()
            assert _call(url + "api/stop", token=app.token, body={})[0] == 200
            assert time.time() - t < 5
        while app.busy() and time.time() - t < 30:
            time.sleep(0.1)
        assert not app.busy() and all(x.poll() is not None for x in busy_solvers) and time.time() - t < 30
        assert not (tmp_path / "out" / "cfd.npz").exists()
    finally:
        server.shutdown()
        server.server_close()


def test_the_start_menu_stop_ends_a_run_the_application_started(busy_solvers, monkeypatch, tmp_path):
    """The page may not answer while solvers hold the computer: the stop from outside it must do the same as "Stop"."""
    from bohemian_wind import issuer
    from bohemian_wind.flow import solvers
    monkeypatch.setattr(issuer, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    g = tr.from_function(lambda x, y: 1000.0 + 0 * x, 0.0, 30.0, half_km=3, res=100)
    p = Project.create(tmp_path / "p", "Hill", 0.0, 30.0, 1000)

    def step(self, log=print):
        try:
            cfd.run(g, [30.0 * i for i in range(12)], tmp_path / "out", 1500.0, cfd.Settings(cell_m=300.0, buffer_m=1500.0, layers=12), log=log, stop=self.halt)
        except cfd.CfdError as e:
            from bohemian_wind.project import ProjectError
            raise ProjectError("The CFD run was stopped. Nothing of it was kept; run the wind map again to start it afresh." if str(e) == "stopped" else str(e)) from e
    monkeypatch.setattr(Project, "run_map", step)
    server, app, url = srv.serve(free_port(), open_browser=False, quiet=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        app.set_project(p)
        job = app.start(["map"])
        t0 = time.time()
        while (len(busy_solvers) < 10 or len((solvers.going() or {}).get("solvers", [])) < 10) and time.time() - t0 < 60:       # started, and then written down
            time.sleep(0.2)
        assert len(busy_solvers) == 10 and len(solvers.going()["solvers"]) == 10         # each known by its own process number
        said = []
        t = time.time()
        assert solvers.stop_from_outside(10.0, said.append) == 0 and time.time() - t < 10
        while app.busy() and time.time() - t < 30:
            time.sleep(0.1)
        assert not app.busy() and all(x.poll() is not None for x in busy_solvers)
        assert "The CFD run was stopped" in said[0] and solvers.going() is None
        got = _call(url + f"api/job?id={job['id']}", token=app.token)
        view = json.loads(got[1])
        assert got[0] == 200 and view["status"] == "error" and "The CFD run was stopped" in view["error"]
        assert not (tmp_path / "out" / "cfd.npz").exists()
    finally:
        server.shutdown()
        server.server_close()
