"""After a turbine was moved, the longest result is worked out by a second copy of the program, beside the others (bohemian_wind/aside.py).

It changes nothing but the time: the same figures, the same folders, a stop that ends both, and the result also when the second copy is ended
from outside. Everything here is invented."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import aside, demo, sitemap, standing, toolbox, workflows  # noqa: E402
from bohemian_wind.app import server as srv  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from test_twenty_moves_out_and_back import figures  # noqa: E402
from test_works_report import chain_run  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    p = demo.open_or_create(tmp_path_factory.mktemp("beside") / "Demo Ridge")
    for step in ("data", "longterm", "map", "layout", "environment"):
        if not p.result(step):
            p.run(step, log=quiet)
    chain_run(p, costs=True)
    p.update("economics", {"costs": str(p.folder / "my_costs.csv"), "tariff_per_mwh": 70})
    for i, key in enumerate(("loss_budget", "uncertainty_budget", "visibility", "cash_flow")):
        toolbox.run(key, workflows.prefill(p, key), out=p.folder / "tools" / f"{key}_20260102-0000{i:02d}", log=quiet)
    return p.folder


@pytest.fixture
def project(made, tmp_path, monkeypatch):
    shutil.copytree(made, tmp_path / "Demo Ridge")
    p = Project.open(tmp_path / "Demo Ridge")
    p.reports_with_runs = False
    monkeypatch.setattr(aside, "WORTH_S", 0.0)
    monkeypatch.setattr(aside, "FREE_MB", 0)
    monkeypatch.setattr(os, "cpu_count", lambda: 4)
    monkeypatch.delenv("BW_ONE_BY_ONE", raising=False)
    return p


def moved(p, metres: float = 120.0) -> None:
    spots = [{k: q[k] for k in ("id", "lat", "lon")} for q in p.result("layout")["positions"]]
    spots[2]["lat"] += metres / 111_000
    sitemap.save_turbines(p, spots)


def chains(p) -> list:
    return sorted((p.folder / "tools").glob("design_chain_*"))


@pytest.fixture
def helpers(monkeypatch):
    """Every second copy that is started."""
    out, was = [], aside.Helper.__init__

    def init(self, *a, **k):
        was(self, *a, **k)
        out.append(self)
    monkeypatch.setattr(aside.Helper, "__init__", init)
    return out


def result_of(p) -> dict:
    return {r["key"]: figures({k: v for k, v in standing.whole(standing.now(p).run_of(r["key"])[1])["result"].items() if k in ("data", "tables", "tiles")}) for r in standing.listing(p) if r["kind"] == "tool"}


def test_the_figures_are_those_of_one_after_the_other(project, helpers, tmp_path, monkeypatch):
    shutil.copytree(project.folder, tmp_path / "one" / "Demo Ridge")
    alone = Project.open(tmp_path / "one" / "Demo Ridge")
    alone.reports_with_runs = False
    for p in (project, alone):
        monkeypatch.setenv("BW_ONE_BY_ONE", "1" if p is alone else "")
        moved(p)
        log = []
        done = standing.update(p, log=log.append)
        assert not done["failed"] and not standing.plan(p) and "ended without a result" not in " ".join(log)
        assert any("From the layout to its cost" in m for m in log)
    assert len(helpers) == 1 and helpers[0].asked and helpers[0].end == {"ran": True} and helpers[0].p.poll() == 0
    assert result_of(project) == result_of(alone) and sum(map(len, result_of(project).values())) > 200
    assert project.result("layout")["p50_gwh"] == alone.result("layout")["p50_gwh"]


def test_the_window_does_the_same_and_a_stop_ends_both(project, helpers, tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    app = srv.App()
    app.project_action({"action": "open", "folder": str(project.folder)})

    def press(stop: bool = False):
        app.update({})
        job = next(iter(app.jobs.values()))
        t0 = time.time()
        while app.busy():
            if stop and helpers and helpers[-1].out:
                job.halt.set()
            assert time.time() - t0 < 300
            time.sleep(0.02)
        return job
    moved(app.project)
    had = chains(project)
    job = press(stop=True)
    assert job.status == "error" and job.kind == "cancelled" and helpers[-1].p.poll() is not None
    assert chains(project) == had                                                   # nothing half made
    assert standing.plan(app.project)
    job = press()
    assert job.status == "done" and len(chains(project)) == len(had) + 1 and not standing.plan(app.project)
    assert [s for s in job.steps if s == "tool:design_chain"] == ["tool:design_chain"] and len(helpers) == 2


def test_a_second_copy_that_is_ended_from_outside_costs_no_result(project, helpers, monkeypatch):
    was = aside.Helper.bring

    def bring(self, *a, **k):
        self.p.kill()
        return was(self, *a, **k)
    monkeypatch.setattr(aside.Helper, "bring", bring)
    moved(project)
    had, log = chains(project), []
    done = standing.update(project, log=log.append)
    assert not done["failed"] and not standing.plan(project)
    new = [c for c in chains(project) if c not in had]
    assert len(new) == 1 and (new[0] / "run.json").is_file()
    assert "ended without a result" in " ".join(log) or helpers[0].end == {"ran": True}     # killed before its end, or just after it


def test_what_the_tool_says_it_cannot_do_is_said_as_before(project, helpers):
    moved(project)
    f = chains(project)[-1] / "run.json"
    run = json.loads(f.read_text(encoding="utf-8"))
    run["inputs"]["max_gradient_pct"] = "steep"
    f.write_text(json.dumps(run), encoding="utf-8")
    done = standing.update(project, log=quiet)
    assert "From the layout to its cost in one go" in [f["title"] for f in done["failed"]] and helpers[0].p.poll() == 0
    assert all("Traceback" not in f["why"] for f in done["failed"])


def test_a_second_copy_that_stands_still_holds_nobody_up(project, helpers, monkeypatch):
    """Over its time it is ended, and the result is worked out in the first copy. Nothing half made stays."""
    monkeypatch.setattr(aside, "START", "import sys, json, time; sys.stdin.readline(); print(json.dumps({'log': '--- it began ---'}), flush=True); time.sleep(600)")
    monkeypatch.setattr(aside, "BEGIN_S", 3.0)
    moved(project)
    had, log = chains(project), []
    done = standing.update(project, log=log.append)
    assert not done["failed"] and not standing.plan(project) and "ended without a result" in " ".join(log)
    assert len(chains(project)) == len(had) + 1 and helpers[0].p.poll() is not None


def test_what_is_loaded_while_a_word_is_waited_for_does_not_wait_too():
    """The place where a library looks for the standard input is empty, and the words still come. On Windows the calculation stood still there."""
    code = ("import os, sys, threading; sys.path.insert(0, sys.argv[1]); from bohemian_wind import aside\n"
            "words, got = aside._own_words(), []\n"
            "t = threading.Thread(target=lambda: got.append(words.readline())); t.start()\n"
            "import scipy.optimize, scipy.spatial, shapely\n"
            "free = os.read(0, 1) == b'' and os.fstat(0) is not None\n"
            "print('loaded', free, flush=True); t.join(); print(got[0].decode().strip(), flush=True)")
    p = subprocess.Popen([sys.executable, "-c", code, str(Path(aside.__file__).resolve().parents[1])], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    watch = threading.Timer(120, p.kill)
    watch.start()
    try:
        assert p.stdout.readline().split() == ["loaded", "True"]
        p.stdin.write("go\n")
        p.stdin.flush()
        assert p.stdout.readline().strip() == "go" and p.wait(60) == 0
    finally:
        watch.cancel()
        p.kill()


@pytest.mark.parametrize("why, how", [("little memory", {"FREE_MB": 10**9}), ("nothing beside it", {"WORTH_S": 10**9})])
def test_no_second_copy_where_it_gains_nothing_or_has_no_room(project, helpers, monkeypatch, why, how):
    for k, v in how.items():
        monkeypatch.setattr(aside, k, v)
    moved(project)
    assert not standing.update(project, log=quiet)["failed"] and not helpers and not standing.plan(project), why


def test_the_memory_of_this_computer_is_known():
    assert 50 < aside.free_mb() < 4_000_000
