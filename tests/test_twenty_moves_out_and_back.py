"""One turbine after the other is moved, ten times, and the same way back, and after each move the button that brings everything up to date is pressed once, as
somebody does who tries places on the map.

After each move every result of the project is up to date, every earlier result is there as it was, nothing half made is left behind, and on the way back each
place gives the figures that it gave on the way out. The independent test of 2 January 2027 did this on Linux; here it runs wherever the tests do, and so on
Windows too, where a virus scan looks at every file that is written. Everything here is invented."""
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import demo, earlier, land, layouts, standing, terrain, toolbox, workflows  # noqa: E402
from bohemian_wind.app import server as srv  # noqa: E402
from bohemian_wind.economics import record  # noqa: E402
from bohemian_wind.project import SET_ASIDE  # noqa: E402
from test_works_report import chain_run  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
CALC = ("data", "longterm", "map", "layout", "environment")
MOVES = 10
NOT_A_FIGURE = ("at", "ran_at", "seconds", "folder", "file", "files", "made_with", "based_on", "inputs", "settings_used", "run_dir", "run_id", "rests_on", "kmz", "signature", "saved", "warnings", "from", "design")


def figures(d, at="") -> dict:
    """Every number of a result, by the way to it; its times and its files are no figures."""
    if isinstance(d, dict):
        return {k: v for name, x in d.items() if name not in NOT_A_FIGURE for k, v in figures(x, f"{at}/{name}").items()}
    if isinstance(d, (list, tuple)):
        return {k: v for i, x in enumerate(d) for k, v in figures(x, f"{at}[{i}]").items()}
    return {at: d} if isinstance(d, (int, float)) and not isinstance(d, bool) and not (isinstance(d, float) and math.isnan(d)) else {}


def files(folder) -> dict:
    return {f.relative_to(folder).as_posix(): hashlib.sha256(f.read_bytes()).hexdigest() for f in sorted(Path(folder).rglob("*")) if f.is_file()}


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    """A project with a run of each kind of tool that rests on the places of the turbines."""
    p = demo.open_or_create(tmp_path_factory.mktemp("moves") / "Demo Ridge")
    for step in CALC:
        if not p.result(step):
            p.run(step, log=quiet)
    chain_run(p, costs=True)
    p.update("economics", {"costs": str(p.folder / "my_costs.csv"), "tariff_per_mwh": 70})
    layouts.save(p, "As it was"), layouts.save(p, "As it was, again")
    parcels = str(land.invented(p.folder / "parcels.geojson", terrain.Grid.load(p.folder / "terrain" / "grid.npz").to_latlon))
    for i, (key, more) in enumerate((("noise_receptors", {}), ("flicker_schedule", {}), ("visibility", {}), ("loss_budget", {}), ("uncertainty_budget", {}), ("cost_table", {}), ("cash_flow", {}), ("economics_study", {}),
                                     ("parcels", {"parcels": parcels}), ("scenarios", {"parcels": parcels}), ("compare_projects", {}), ("decision_record", {}), ("project_report", {}))):
        toolbox.run(key, {**workflows.prefill(p, key), **more}, out=p.folder / "tools" / f"{key}_20260102-0000{i:02d}", log=quiet)
    return p


class Window:
    """The program as its window uses it: a turbine is moved on the map, and the button is pressed."""

    def __init__(self, folder):
        self.app = srv.App()
        self.app.project_action({"action": "open", "folder": str(folder)})

    @property
    def p(self):
        return self.app.project

    def move(self, spots) -> None:
        self.app.sitemap_action({"action": "turbines", "turbines": spots})

    def press(self) -> list:
        self.app.update({})
        t0 = time.time()
        while self.app.busy():
            assert time.time() - t0 < 600, "the update does not end"
            time.sleep(0.02)
        job = next(iter(self.app.jobs.values()))
        assert job.status == "done", (job.status, job.error)
        return list(job.done)


def places(p) -> list:
    """The eleven sets of places: as the project has them, and after each of the ten moves."""
    spots = [{"id": q["id"], "lat": q["lat"], "lon": q["lon"]} for q in p.result("layout")["positions"]]
    out = [spots]
    for k in range(MOVES):
        i, far, way = (3 * k) % len(spots), 90.0 + 15.0 * k, math.radians(47.0 * k)
        spots = [dict(q) for q in spots]
        spots[i]["lat"] += far * math.cos(way) / 111_000
        spots[i]["lon"] += far * math.sin(way) / (111_000 * math.cos(math.radians(spots[i]["lat"])))
        out.append(spots)
    return out


def found(p) -> dict:
    """The figures of every calculation and every tool as they count now."""
    out = {s: figures(p.result(s)) for s in CALC}
    for r in standing.listing(p):
        if r["kind"] == "tool":
            result = standing.whole(standing.now(p).run_of(r["key"])[1])["result"]
            out[r["key"]] = figures({"data": result.get("data"), "rows": [[row for row in t.get("rows") or []] for t in result.get("tables") or []]})
    return out


def test_ten_moves_out_and_the_same_ten_back(project, tmp_path, monkeypatch):
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    w = Window(project.folder)
    way, at, kept, gone_by = places(w.p), {}, {}, 0
    start = w.p.result("layout")["p50_gwh"], record.of(w.p)["cost_of_energy"]
    assert not [r["key"] for r in standing.listing(w.p) if r["state"] == "stale"]
    runs = {d.name: files(d) for d in (w.p.folder / "tools").iterdir()}
    for n, k in enumerate([*range(1, MOVES + 1), *range(MOVES - 1, -1, -1)], start=1):
        before = {s: files(w.p.folder / earlier.WRITES[s]) for s in ("layout", "environment")}
        if n == MOVES + MOVES // 2:                                                # from here on nothing is taken over from a run that was asked the same: all of it is worked out anew
            monkeypatch.setattr(standing, "answered", lambda *a, **k: None)
        w.move(way[k])
        assert [r["key"] for r in standing.listing(w.p) if r["state"] == "stale"], f"move {n}: nothing is out of date"
        w.press()
        behind = {r["key"]: r["why"] for r in standing.listing(w.p) if r["state"] == "stale"}
        assert not behind, f"move {n}: {behind}"
        # every earlier result as it was when it was the present one
        now = {x["folder"]: x["step"] for x in earlier.listing(w.p)}
        new = [f for f in now if f not in kept]
        assert set(kept) <= set(now) and sorted(now[f] for f in new) == ["environment", "layout"], f"move {n}: {new}"
        for f in new:
            kept[f] = files(w.p.folder / f / "files")
            assert kept[f] == before[now[f]], f"move {n}: the earlier result of {now[f]} is not whole"
        gone_by += 1
        # nothing half made
        left = [f.relative_to(w.p.folder).as_posix() for f in w.p.folder.rglob("*") if f.name.endswith((".part", ".tmp", ".new")) or f.name == SET_ASIDE]
        assert not left, f"move {n}: {left}"
        got = found(w.p)
        if k in at:
            assert got.keys() == at[k].keys()
            other = {t: {q: (at[k][t].get(q), got[t].get(q)) for q in {*at[k][t], *got[t]} if at[k][t].get(q) != got[t].get(q)} for t in got}
            assert not any(other.values()), f"place {k} on the way back: {({t: list(d.items())[:3] for t, d in other.items() if d})}"
            assert sum(map(len, got.values())) > 3000
        at[k] = got
    assert gone_by == 2 * MOVES and len(kept) == 4 * MOVES
    assert all(files(w.p.folder / f / "files") == was for f, was in kept.items())                                          # and still so at the end
    assert all(files(w.p.folder / "tools" / name) == was for name, was in runs.items())
    assert (w.p.result("layout")["p50_gwh"], record.of(w.p)["cost_of_energy"]) == pytest.approx(start, rel=1e-9)
    assert json.loads((w.p.folder / "project.json").read_text(encoding="utf-8"))["results"]["layout"]["p50_gwh"] == w.p.result("layout")["p50_gwh"]
