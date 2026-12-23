"""A CFD run goes on in the background: below the priority of other programs, with processors and memory left free,
and "Stop" ends it while every solver is at full work."""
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


def test_processors_and_memory_stay_free():
    n = cfd.side_by_side
    cells = 288120                                                                  # a quick run: 0.37 GB a direction
    assert n(cells, 12, processors=16, total=32, free=20) == 10                      # 6 of 16 stay free
    assert n(cells, 12, processors=8, total=32, free=20) == 5 and n(cells, 12, processors=2, total=32, free=20) == 1
    assert n(cells, 12, processors=16, total=32, free=2.0) == 4                      # the memory that is free counts, not the total
    assert n(cells, 12, processors=16, total=32, free=0.1) == 1
    assert n(cells, 3, processors=64, total=256, free=200) == 3                      # never more than there are directions
    assert 0 < cfd.memory_gb(free=True) <= cfd.memory_gb()
    assert cfd.estimate(8000.0, cfd.Settings(cell_m=200.0, workers=15), 12)["workers"] == 12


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
