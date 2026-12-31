"""Two small points of the test at a real mast, where 100 % data recovery stood above a record of ten months (31 December 2026):
the overview says how long was measured beside the recovery, and a layout of an earlier version says why its missing month cannot be filled.
Run: python -m pytest tests/test_the_months_beside_the_record.py -q"""
import json
import shutil
from datetime import date
from pathlib import Path

import pytest

from bohemian_wind import demo, workflows
from bohemian_wind.energy import hourly
from bohemian_wind.project import Project

quiet = lambda *a: None  # noqa: E731


@pytest.fixture(scope="module")
def ten_months(tmp_path_factory) -> Path:
    """The invented ridge with every November and December taken out of its records, and its layout."""
    p = demo.create(tmp_path_factory.mktemp("months") / "Demo Ridge", today=date(2026, 11, 18))
    folder = Path(p.resolve(p.s["data"]["folder"]))
    for f in folder.rglob("*.dat"):
        lines = f.read_text(encoding="utf-8").splitlines(keepends=True)
        f.write_text("".join(x for i, x in enumerate(lines) if i < 4 or x[6:8] not in ("11", "12")), encoding="utf-8")
    p.update("layout", {"refine": False, "n_turbines": 4})
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    return p.folder


def as_before(folder: Path) -> Project:
    """The same project as version 0.8.0-dev left it: no list of the months, and no table to write the hours from."""
    f = folder / "project.json"
    s = json.loads(f.read_text(encoding="utf-8"))
    lay = s["results"]["layout"]
    del lay["hourly"]["missing_months"]
    lay["made_with"] = "0.8.0-dev"
    f.write_text(json.dumps(s), encoding="utf-8")
    (folder / "layout" / hourly.TABLE).unlink()
    return Project.open(folder)


def test_a_layout_of_an_earlier_version_says_why_nothing_is_offered(ten_months, tmp_path):
    now = Project.open(ten_months).result("layout")["hourly"]
    assert now["missing_months"] == ["November", "December"] and "no_offer" not in now
    p = as_before(shutil.copytree(ten_months, tmp_path / "before"))
    h = p.result("layout")["hourly"]
    assert h["no_offer"].startswith("The mast has no hour in November, December, so there is no typical year yet. This layout was made with version 0.8.0-dev")
    assert "the months cannot be filled in it. Run Layout and energy once more: they can then be filled here" in h["no_offer"]
    assert "says why" in workflows.not_filled(p, "storage")["generation"]
    p.run("layout", log=quiet)                                                    # and once more is enough
    h = p.result("layout")["hourly"]
    assert h["missing_months"] == ["November", "December"] and "no_offer" not in h


@pytest.mark.screen
def test_on_the_pages(ten_months, tmp_path):
    import on_screen
    p = as_before(shutil.copytree(ten_months, tmp_path / "before"))
    d = p.result("data")
    with on_screen.Program(tmp_path / "user", p.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url)
        on_screen.go(page, "home")
        page.wait_for_function("n => [...document.querySelectorAll('.kpi')].some(k => k.innerText.includes('Data recovery') && k.innerText.includes(n))", arg=f"{d['calendar_months']} of the 12 calendar months", timeout=20_000)
        said = page.evaluate("() => [...document.querySelectorAll('.kpi')].find(k => k.innerText.includes('Data recovery')).innerText.replace(/\\s+/g, ' ')")
        assert "Mast data over " in said and " months: " in said, said
        on_screen.go(page, "layout")
        on_screen.show(page, "all")
        page.wait_for_function("() => document.querySelector('main').innerText.includes('This layout was made with version 0.8.0-dev, which did not keep what the hours are made from')", timeout=20_000)
        assert page.query_selector("[data-act='fill-hours']") is None
        assert not page.faults, page.faults
