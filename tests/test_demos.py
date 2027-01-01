"""The five demonstrations on real public measurements (World Bank / ESMAP, CC BY 4.0).

Each carries its mast file cut to twelve months, the header beside it, the NASA POWER reference, the terrain grid and
the buildings, so every step runs with the internet blocked. Reference cases: the cut file is the published rows
(its SHA-256 is recorded), and the program's mean at the top height equals the plain mean of the file's own cups.
Run: python -m pytest tests/test_demos.py -q"""
import csv
import hashlib
import io
import json
import lzma
import re
import socket
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demos  # noqa: E402
from bohemian_wind.project import STEPS, ProjectError  # noqa: E402

quiet = lambda m: None  # noqa: E731


@pytest.fixture
def offline(monkeypatch):
    """Any connection away from this computer fails, as on a computer with no internet."""
    real = socket.socket.connect

    def connect(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError("no internet in this test")
        return real(self, addr)
    monkeypatch.setattr(socket.socket, "connect", connect)


def test_five_demonstrations_on_five_kinds_of_ground_each_with_its_sources():
    cat = demos.catalogue()
    assert [d["key"] for d in cat] == list(demos.KEYS) and len(cat) == 5
    assert len({d["terrain"] for d in cat}) == 5 and len({d["country"] for d in cat}) == 5
    for d in cat:
        folder = demos.DATA / d["key"]
        m = json.loads((folder / "demo.json").read_text("utf-8"))
        assert d["window"] and len(d["window"]) == 2 and d["top_height_m"] >= 60
        assert any(f.name.endswith("_qc.csv.xz") for f in (folder / "data").iterdir())
        assert any("_header." in f.name for f in (folder / "data").iterdir())          # the position and time zone travel with it
        for f in ("longterm/power_monthly.json", "longterm/power_daily.json", "longterm/power_daily_measured.json",
                  "terrain/grid.npz", "constraints/buildings.csv"):
            assert (folder / f).is_file(), (d["key"], f)
        assert m["settings"]["longterm"]["source"] == "file" and "energydata.info" in m["selection"]["source"]
    sources = (demos.DATA / "SOURCES.md").read_text("utf-8")
    for credit in ("CC BY 4.0", "ESMAP", "NASA", "SRTM", "OpenStreetMap", "ODbL", "not for financing decisions"):
        assert credit in sources, credit
    assert "not for financing decisions" in demos.__doc__ and "not accredited or bankable" in demos.__doc__


def test_the_cut_file_is_the_published_rows_and_its_mark_is_recorded():
    for key in demos.KEYS:
        folder = demos.DATA / key
        m = json.loads((folder / "demo.json").read_text("utf-8"))
        raw = lzma.decompress(next((folder / "data").glob("*_qc.csv.xz")).read_bytes())
        assert hashlib.sha256(raw).hexdigest() == m["selection"]["trimmed_sha256"], key
        lines = raw.decode("utf-8").splitlines()
        hi = next(i for i, ln in enumerate(lines) if re.match(r"(?i)^(datetime|time)\b", ln))
        assert len(lines) - hi - 1 == m["selection"]["rows"], key
        assert not any(c.endswith("_turbulence_intensity") for c in lines[hi].split(","))       # the one change, said in SOURCES.md


def test_a_demonstration_runs_its_first_steps_with_no_internet_and_reads_the_wind_as_its_file_gives_it(tmp_path, offline):
    p = demos.create("pakistan-sujawal", tmp_path / "Sujawal", log=quiet)
    assert p.s["demo_site"] == "pakistan-sujawal" and not p.s.get("demo")
    assert (tmp_path / "Sujawal" / "README.txt").read_text("utf-8").count("CC BY 4.0") == 1
    d = p.run("data", log=quiet)
    hdr = next((tmp_path / "Sujawal" / "data").glob("*_header.csv")).read_text("utf-8")
    lat = float(re.search(r"Latitude[^:]*:\s*([-\d.]+)", hdr).group(1))
    assert abs(p.site()["lat"] - lat) < 1e-4                                          # the position comes from the published header
    # the program's mean of all valid records at the top height, against the plain mean of the file's top cups
    rows = list(csv.reader(io.StringIO(next((tmp_path / "Sujawal" / "data").glob("*_qc.csv")).read_text("utf-8"))))
    head = rows[0]
    top = [i for i, c in enumerate(head) if re.match(r"^a80[^_]*_wind_speed_mean$", c)]
    vals = []
    for r in rows[1:]:
        v = [float(r[i]) for i in top if r[i] not in ("", "nan")]
        if v:
            vals.append(sum(v) / len(v))
    plain = sum(vals) / len(vals)
    assert d["top_height_m"] == 80 and abs(d["mean_ws"] / plain - 1) < 0.01, (d["mean_ws"], plain)
    lt = p.run("longterm", log=quiet)
    assert lt["vane_check"] is not None                                                # the reanalysis directions came with it
    assert 0.9 < lt["factor"] < 1.1


def test_a_demonstration_runs_all_six_steps_offline_and_keeps_two_scenarios_to_compare(tmp_path, offline, monkeypatch):
    from bohemian_wind.flow import cfd
    monkeypatch.setattr(cfd, "find_openfoam", lambda: None)                          # as on a computer without OpenFOAM
    p = demos.create("png-launakalana", tmp_path / "Launakalana", log=quiet)
    for step in STEPS:
        p.run(step, log=quiet)
    assert all(p.status(s) == "done" for s in STEPS)
    from bohemian_wind import layouts
    names = [k["name"] for k in layouts.listing(p)]
    assert layouts.DEMO_BASE in names                                                  # "Baseline", with "Try a change" beside it
    # The model comparison sets the stored CFD map beside the linear one, with no OpenFOAM on the computer, and says
    # how long that CFD run took, not how long reading it did.
    import json

    from bohemian_wind import toolbox
    rec = toolbox.run("model_lineup", {"project": str(p.folder)}, out=tmp_path / "lineup", log=quiet)
    rows = {r["key"]: r for r in rec["result"]["data"]["flow"]}
    took = json.loads((p.folder / "cfd" / "cfd.json").read_text(encoding="utf-8"))["seconds"]
    assert "cfd" in rows and rows["cfd"]["stored_run_s"] == took and took > 60
    assert "stored_run_s" not in rows[p.s["map"]["engine"]]


def test_a_demonstration_shows_the_same_figures_in_every_year(tmp_path, monkeypatch):
    """A new project takes the next year for its shadow flicker. Opened on 1 January 2027, the demonstrations gave other hours than the day before."""
    from datetime import date

    from bohemian_wind import project

    class Later(date):
        @classmethod
        def today(cls):
            return cls(2031, 6, 1)
    monkeypatch.setattr(project, "date", Later)
    assert project.Project.create(tmp_path / "new", "New").s["environment"]["year"] == 2032
    assert demos.create("ethiopia-adigala", tmp_path / "demo").s["environment"]["year"] == demos.YEAR == 2027


def test_the_application_opens_a_demonstration_by_its_key(tmp_path, monkeypatch, offline):
    from bohemian_wind.app import server
    monkeypatch.setattr(server, "projects_home", lambda: tmp_path / "projects")
    monkeypatch.setattr(server, "CONFIG", tmp_path / "config.json")
    app = server.App()
    st = app.project_action({"action": "demo", "site": "zambia-mpika"})
    assert st["project"]["name"] == "Mpika, Zambia" and st["project"]["demo_site"] == "zambia-mpika"
    assert Path(st["project"]["folder"]).name == "Demo - Mpika, Zambia"
    assert [d["key"] for d in st["app"]["demos"]] == list(demos.KEYS)
    app.project_action({"action": "close"})
    with pytest.raises(ProjectError):
        app.project_action({"action": "demo", "site": "nowhere"})


def test_each_demonstration_carries_its_cfd_map_and_the_stored_run_is_used_without_openfoam(tmp_path, offline, monkeypatch):
    for d in demos.catalogue():
        assert d["cfd"], d["key"]                                                       # the CFD map came with every one
    from bohemian_wind.flow import cfd

    def no_openfoam(*a, **k):
        raise AssertionError("OpenFOAM was started: the stored run should have been used")
    monkeypatch.setattr(cfd, "run", no_openfoam)
    p = demos.create("zambia-mpika", tmp_path / "Mpika", log=quiet)
    for step in ("data", "longterm"):
        p.run(step, log=quiet)
    p.s["map"]["engine"] = "cfd"
    p.save()
    said = []
    r = p.run("map", log=said.append)
    assert any("using the stored run" in m for m in said) and 5 < r["min_ws"] < r["max_ws"] < 9

    # The run belongs to the terrain's content, not to when its file was written: a copy whose files carry other times
    # (another disk, a backup, a synced folder) keeps it. Found when a project was copied and its three-hour run was lost.
    import json
    import os
    import shutil
    from bohemian_wind.project import Project
    copy = tmp_path / "A copy"
    shutil.copytree(p.folder, copy)
    for f in copy.rglob("*"):
        if f.is_file():
            os.utime(f, (1_700_000_000, 1_700_000_000))
    q = Project.open(copy)
    (copy / "maps" / f"windfield_{q.s['map']['height_m']:g}m.json").unlink()      # so that the map is drawn from the CFD run again
    said = []
    again = q.run("map", log=said.append)
    assert any("using the stored run" in m for m in said) and again["max_ws"] == r["max_ws"] and again["min_ws"] == r["min_ws"]

    # A key of an earlier version names the terrain by its file's time: taken while that time still holds, give or take
    # the two seconds some disks keep times to, and named by content from then on. Another time is another terrain.
    kfile, grid = copy / "cfd" / "cfd_key.json", copy / "terrain" / "grid.npz"
    now = json.loads(kfile.read_text(encoding="utf-8"))
    kfile.write_text(json.dumps({**now, "terrain": grid.stat().st_mtime_ns + 900_000_000}), encoding="utf-8")
    (copy / "maps" / f"windfield_{q.s['map']['height_m']:g}m.json").unlink()
    q.run("map", log=quiet)
    assert json.loads(kfile.read_text(encoding="utf-8")) == now
    kfile.write_text(json.dumps({**now, "terrain": grid.stat().st_mtime_ns + 60_000_000_000}), encoding="utf-8")
    (copy / "maps" / f"windfield_{q.s['map']['height_m']:g}m.json").unlink()
    monkeypatch.setattr(cfd, "find_openfoam", lambda: "somewhere")

    def stopped(grid_, centres, out, *a, **k):                       # a new run, stopped before it finishes
        assert not (out / "cfd.npz").is_file() and list((out / "earlier").glob("*/cfd.npz"))       # the earlier run stands aside, whole
        raise cfd.CfdError("stopped")
    monkeypatch.setattr(cfd, "run", stopped)
    with pytest.raises(ProjectError, match="stopped"):
        q.run("map", log=quiet)
    assert (copy / "cfd" / "cfd.npz").is_file() and (copy / "cfd" / "cfd_key.json").is_file()      # and is put back
    assert not list((copy / "cfd" / "earlier").glob("*"))
