"""Two questions at the same moment: the window asks how the project stands while a run is going on, or two windows ask at once. Each part that works a
thing out once has a lock, so that it is not worked out twice. Two locks taken in both orders stop the program for ever: on 1 January 2027 the ground under
the turbines waited for what is out of date, and that for the ground. Nothing was lost on the disk, but no screen got an answer any more."""
import collections
import sys
import threading
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import baselines, comparison, demo, landnow, landstates, mapdata, modules, sitemap, standing, toolbox  # noqa: E402
from bohemian_wind.app import server  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    """A project with a layout, its homes, and a tool that rests on the ground under the turbines."""
    p = demo.create(tmp_path_factory.mktemp("two") / "Demo Ridge", today=date(2026, 11, 18))
    for step in ("data", "longterm", "map", "layout", "environment"):
        p.run(step, log=lambda m: None)
    assert "under" in standing.READS["decision_record"]
    toolbox.run("decision_record", {"project": str(p.folder)}, out=p.folder / "tools" / "decision_record_20990101-000000", log=lambda *a: None)
    return Project.open(p.folder)


def test_the_ground_and_what_is_out_of_date_do_not_wait_for_each_other(project, monkeypatch):
    """Two readers, each stopped at the worst moment: one in the ground, before it asks what stands; the other in what stands, before it asks for the ground."""
    for where, lock in zip((standing, landstates), [threading.RLock()] * 2 if standing._ONE is landstates._ONE else [threading.RLock(), threading.RLock()]):
        monkeypatch.setattr(where, "_ONE", lock)                                                   # locks that stay held harm no other test
    in_ground, in_standing = threading.Event(), threading.Event()
    ground, under = landstates.ground, standing._under

    def slow_ground(p):
        in_ground.set()
        in_standing.wait(2)
        return ground(p)

    def slow_under(p, lay):
        in_standing.set()
        in_ground.wait(2)
        return under(p, lay)
    monkeypatch.setattr(landstates, "ground", slow_ground)
    monkeypatch.setitem(standing.PARTS, "under", (*standing.PARTS["under"][:2], slow_under))
    got = {}
    readers = [threading.Thread(target=lambda: got.update(ground=landstates.of(project)), daemon=True),
               threading.Thread(target=lambda: got.update(under=standing.Now(project).part("under")), daemon=True)]
    for r in readers:
        r.start()
    for r in readers:
        r.join(15)
    assert not any(r.is_alive() for r in readers), "two readers wait for each other"
    assert got["ground"]["states"] and got["under"]


class Watched:
    """A lock that notes which others its thread holds when it is asked for."""

    def __init__(self, name, lock, pairs, mine):
        self.name, self.lock, self.pairs, self.mine, self.used = name, lock, pairs, mine, 0

    def acquire(self, *a, **k):
        held = self.mine.__dict__.setdefault("held", [])
        self.pairs.update((h, self.name) for h in held if h != self.name)
        ok = self.lock.acquire(*a, **k)
        if ok:
            held.append(self.name)
            self.used += 1
        return ok

    def release(self):
        self.lock.release()
        self.mine.held.remove(self.name)

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *a):
        self.release()


def test_no_two_locks_are_taken_in_both_orders(project, monkeypatch):
    pairs, mine, app = collections.Counter(), threading.local(), server.App()
    seen = {}
    for where, name in ((standing, "_ONE"), (landstates, "_ONE"), (baselines, "_LOCK"), (mapdata, "_LOCK"), (landnow, "_LOCK"), (app, "gate"), (app, "lock")):
        lock = getattr(where, name)
        said = seen.setdefault(id(lock), Watched(getattr(where, "__name__", "the program") + "." + name, lock, pairs, mine))      # one lock in two places is one
        monkeypatch.setattr(where, name, said)
    app.set_project(project)
    for ask in (app.state, lambda: sitemap.data(project), lambda: comparison.table(project), lambda: modules.states(project), lambda: landnow.now(project),
                lambda: landstates.of(project), app.state):
        landstates._HELD.clear()
        ask()
    project.update("layout", {"hub_m": 119.0})
    app.state()
    assert standing._ONE.used > 10 and mapdata._LOCK.used and landnow._LOCK.used, "the locks were not asked for: the test sees nothing"
    after = collections.defaultdict(set)
    for a, b in pairs:
        after[a].add(b)

    def reached(a, seen=()):
        return {b for b in after[a] if b not in seen} | {c for b in after[a] if b not in seen for c in reached(b, (*seen, b))}
    assert not [a for a in list(after) if a in reached(a)], f"taken in both orders: {sorted(pairs)}"
