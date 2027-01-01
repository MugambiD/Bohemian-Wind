"""Every layout of a project in one table: energy, losses, lengths, homes, ground, costs, what changed and why, and the developer's own choice.

Until 0.8.0-dev the page of the scenarios, the tool "Alternatives side by side" and the report each held a part of it, the reasons stood nowhere, and nothing
could say which layout the developer had chosen. Everything here is invented."""
import json
import math
import re
import shutil
import sys
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import comparison, decide, demo, landstates, layouts, reporting, review, toolbox, workflows  # noqa: E402
from bohemian_wind.economics import costs, record  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from bohemian_wind.toolbox import econkit  # noqa: E402
from test_the_ground_under_the_turbines import parcels  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
A, B = "A, homes only", "B, further from homes"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """Two layouts of the invented ridge: B keeps 650 m from the homes, has one turbine less and was never screened. B is in use."""
    p = demo.create(tmp_path_factory.mktemp("table") / "Demo Ridge", today=date(2026, 11, 18))
    p.reports_with_runs = False
    p.update("layout", {"refine": False, "n_turbines": 6})
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=quiet)
    layouts.save(p, A)
    p.update("layout", {"rules": {"receptor_setback_m": 650}, "n_turbines": 5})
    p.run("layout", log=quiet)
    layouts.save(p, B)
    pos = p.result("layout")["positions"]
    f = parcels(p.folder / "parcels.geojson", [("P1", "Ann", "signed", pos[0]), ("P2", "Ben", "negotiating", pos[1])])
    toolbox.run("parcels", {"project": str(p.folder), "parcels": str(f)}, out=p.folder / "tools" / "parcels_20260301-000000", log=quiet)
    whole, plain = econkit.example_table(), {"foundations": ("turbine", 90000.0), "export_line": ("in all", 3600000.0)}      # no concrete and no line is known here
    costs.write_csv(replace(whole, items=[replace(i, per=plain[i.key][0], amount=plain[i.key][1], low=None, high=None) if i.key in plain else i for i in whole.items]), p.folder / "my_costs.csv")
    p.update("economics", {"costs": str(p.folder / "my_costs.csv"), "tariff_per_mwh": 60})
    return p.folder


@pytest.fixture
def project(made, tmp_path) -> Project:
    shutil.copytree(made, tmp_path / "Demo Ridge")
    p = Project.open(tmp_path / "Demo Ridge")
    p.update("economics", {"costs": str(p.folder / "my_costs.csv")})
    return p


def by_name(t: dict) -> dict:
    return {x["name"]: x for x in t["layouts"]}


def test_every_figure_is_the_one_of_its_own_record(project):
    t = comparison.table(project)
    x = by_name(t)
    assert {A, B} <= set(x) == {k["name"] for k in layouts.listing(project)} and t["base"] in x      # the first layout of a project is kept by itself, as "Baseline"
    for name in (A, B):
        k, v = layouts.kept(project, name), x[name]["values"]
        assert v["p50_gwh"] == k["figures"]["p50_gwh"] and v["turbines"] == len(k["positions"])
        lay = layouts.layout_of(project, name)
        c = record.figure(project, lay, name)
        assert v["cost_of_energy"] == c["cost_of_energy"] > 0 and v["capital"] == c["capital"] > 0 and v["road_km"] == c["km"]["road"]
        ground = landstates.of(project, lay)["states"]
        assert {s: v[f"land:{s}"] for s in landstates.STATES} == {s: ground[s]["turbines"] for s in landstates.STATES} and sum(ground[s]["turbines"] for s in landstates.STATES) == v["turbines"]
    assert x[B]["in_use"] and not x[A]["in_use"] and x[B]["values"]["turbines"] == 5
    # what one layout has and the other has not is said, and no figure stands in for it
    assert x[A]["values"]["noise_homes_over"] is not None and x[B]["values"].get("noise_homes_over") is None and x[B]["says"]["noise_homes_over"] == "not screened"
    assert {"energy", "lengths", "homes", "land", "money"} == {g for g, _ in t["groups"]} and all(any(r["group"] == g for r in t["rows"]) for g, _ in t["groups"])


def test_the_parts_of_a_change_add_up_to_it(project):
    t = by_name(comparison.table(project, A))
    a, b = t[A]["values"], t[B]["values"]
    parts = comparison._parts(100.0, 91.0, {"x": (2.0, 1.9), "y": (50.0, 91.0 / 1.9)})                    # noqa: SLF001
    assert math.isclose(sum(parts.values()), -9.0, abs_tol=1e-9) and all(v < 0 for v in parts.values())
    assert comparison._parts(100.0, 100.0, {"x": (2.0, 4.0), "y": (50.0, 25.0)}) == pytest.approx({"x": 100 * math.log(2), "y": -100 * math.log(2)})      # noqa: SLF001
    energy = next(w for w in t[B]["why"] if w.startswith("Energy"))
    num = lambda s: float(s.replace("−", "-").replace(",", ""))      # noqa: E731
    whole, told = num(re.search(r"Energy ([+−][\d.,]+) GWh", energy).group(1)), [num(v) for v in re.findall(r"([+−][\d.]+) (?=[a-z\d])", energy.split(": ", 1)[1])]
    assert whole == pytest.approx(b["p50_gwh"] - a["p50_gwh"], abs=0.006) and sum(told) == pytest.approx(whole, abs=0.03 + 0.05 * abs(whole)), energy
    assert "1 turbine fewer" in energy
    money = next(w for w in t[B]["why"] if w.startswith("Cost of energy"))
    whole, told = num(re.search(r"([+−][\d.,]+) \w+ per MWh", money).group(1)), [num(v) for v in re.findall(r"([+−][\d.]+) (?:higher|lower|less|more)", money)]
    assert whole == pytest.approx(b["cost_of_energy"] - a["cost_of_energy"], abs=0.006) and sum(told) == pytest.approx(whole, abs=0.02), money
    assert t[A]["why"] == t[A]["changed"] == [] and t[B]["changed"]


def test_the_lengths_are_there_without_a_cost_table(project):
    """Until the consolidation of January 2027 roads, cables and line had no figure before somebody had given prices."""
    with_costs = by_name(comparison.table(project))
    project.update("economics", {"costs": None})
    project.save()
    without = by_name(comparison.table(Project.open(project.folder)))
    for name in (A, B):
        assert without[name]["values"]["cost_of_energy"] is None and without[name]["lengths"] == with_costs[name]["lengths"] == record.ROUGH
        for km in ("road_km", "cable_km"):
            assert without[name]["values"][km] == with_costs[name]["values"][km] > 0


def test_nothing_is_ranked_and_no_layout_is_recommended(project):
    t = comparison.table(project)
    said = json.dumps(t) + " ".join(comparison.words(t))
    assert not re.search(r"\b(score|rank|best|better|worse|winner|recommend(?!ed\b)|optimal|preferred)", said, re.I), re.search(r".{30}(score|rank|best|better|worse|winner|optimal|preferred).{30}", said, re.I)
    assert not any("chosen" in x and x["chosen"] for x in t["layouts"]) and t["notice"] in comparison.words(t)[-1]


def test_the_developer_marks_one_layout_and_the_reports_name_it(project):
    before = by_name(comparison.table(project))
    assert comparison.which(project) is None and comparison.open_point(project) == []
    t = by_name(comparison.choose(project, A))
    assert [n for n, x in t.items() if x["chosen"]] == [A] and {n: x["values"] for n, x in t.items()} == {n: x["values"] for n, x in before.items()}      # a mark, and no figure
    w = comparison.which(project)
    assert w["name"] == A and w["in_use"] == B and not w["here"] and f"“{B}”" in w["said"]
    point = comparison.open_point(project)
    assert len(point) == 1 and A in point[0] and B in point[0]
    assert any(point[0] in str(s) for s in review.stages(project)), "the review of the stage says that the chosen layout is not the one in use"
    assert A in json.dumps(decide.facts(project), default=str, ensure_ascii=False)
    # the mark goes on to another one, a rename takes it along, and it can be taken off
    comparison.choose(project, B)
    assert comparison.chosen(project)[0] == B and comparison.which(project)["here"] and comparison.open_point(project) == []
    layouts.rename(project, B, "B2")
    assert comparison.chosen(project)[0] == "B2"
    comparison.choose(project, "B2", on=False)
    assert comparison.chosen(project) == (None, None)
    with pytest.raises(layouts.LayoutError):
        comparison.choose(project, "nothing of that name")


def test_the_report_is_the_table_of_the_screen(project):
    comparison.choose(project, A)
    got = reporting.create(project, "scenarios", log=quiet)
    text = re.sub(r"<[^>]+>", " ", (project.folder / got["files"][0]).read_text(encoding="utf-8"))
    t = comparison.table(project)
    for r in t["rows"]:
        assert r["label"] in text, r["label"]
    for x in t["layouts"]:
        assert x["name"] in text and f"{x['values']['p50_gwh']:,.1f}" in text and all(w.split(":")[0] in text for w in x["why"])
    assert "hosen by the developer" in text and "not" in t["notice"] and t["notice"][:60] in text


def test_a_run_that_is_repeated_is_the_same_layout_still(project):
    n = len(layouts.listing(project))
    assert layouts.current(project) == B
    project.run("layout", log=quiet)
    assert layouts.current(project) == B and by_name(comparison.table(project))[B]["in_use"] and len(comparison.table(project)["layouts"]) == n
    project.update("layout", {"n_turbines": 4})
    project.run("layout", log=quiet)
    assert layouts.current(project) is None
    t = comparison.table(project)
    assert t["layouts"][0]["name"] == comparison.IN_USE and t["layouts"][0]["in_use"] and not t["layouts"][0]["kept"] and [x["name"] for x in t["layouts"][1:]] == [x["name"] for x in layouts.listing(project)]


def test_on_the_command_line(project):
    said = []
    assert layouts.main(["table", str(project.folder), "--base", A], say=said.append) in (0, None)
    text = "\n".join(said)
    assert "Net energy, P50" in text and f"{B} against {A}: " in text and "Cost of energy" in text
    said.clear()
    layouts.main(["choose", str(project.folder), A], say=said.append)
    assert f"{A} (chosen)" in "\n".join(said) and comparison.chosen(Project.open(project.folder))[0] == A
    layouts.main(["choose", str(project.folder), A, "--off"], say=quiet)
    assert comparison.chosen(Project.open(project.folder)) == (None, None)


def test_an_empty_project_has_an_empty_table(tmp_path):
    p = Project.create(tmp_path / "New", "New", -1.3, 36.8, 1700)
    t = comparison.table(p)
    assert t["layouts"] == [] and "no layout yet" in comparison.words(t)[0] and workflows.prefill(p, "compare_projects") is not None


def test_the_stamp_of_a_project_follows_what_happens_to_its_layouts(project):
    """The screens ask for the map and for the table again when this stamp changes, and only then."""
    from bohemian_wind import mapdata
    seen = [mapdata.mark(project)]
    for do in (lambda: comparison.choose(project, A), lambda: comparison.choose(project, A, False), lambda: layouts.rename(project, A, "A, renamed"), lambda: layouts.delete(project, "A, renamed")):
        do()
        seen.append(mapdata.mark(project))
    comparison.table(project)
    assert len(set(seen)) == 5 and mapdata.mark(project) == seen[-1]                                 # and to look changes nothing


@pytest.mark.screen
def test_on_its_page(project, tmp_path):
    import on_screen
    with on_screen.Program(tmp_path / "user", project.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1536, 864)
        on_screen.go(page, "scenarios")
        page.wait_for_selector("table.side")
        table = lambda: page.inner_text("table.side")      # noqa: E731
        assert "Net energy, P50" in table() and "Cost of energy" in table() and "not screened" in table()
        assert "Chosen by you" not in table()
        page.locator(f'[data-scn="choose"][data-name="{A}"]').click()
        page.wait_for_function("n => [...document.querySelectorAll('table.side thead th')].some(h => h.innerText.includes(n) && h.innerText.includes('Chosen by you'))", arg=A)          # not the button, which says "Mark as chosen" before the click
        assert comparison.chosen(Project.open(project.folder))[0] == A
        page.locator(f'[data-scn="choose"][data-name="{A}"]').click()                             # and off again: nothing else in the project has changed
        page.wait_for_function("() => !document.querySelector('table.side').innerText.includes('Chosen by you')")
        page.locator(f'[data-scn="rename-open"][data-name="{A}"]').click()
        page.fill("#scn-rename", "A, renamed")
        page.locator('[data-scn="rename"]').click()
        page.wait_for_function("() => [...document.querySelectorAll('table.side thead th b')].some(h => h.innerText === 'A, renamed')")
        assert run.ask("layouts/table?base=" + B.replace(" ", "%20").replace(",", "%2C"))["base"] == B
        assert not page.faults
        page.context.close()


@pytest.mark.screen
def test_the_list_of_reports_follows_the_mark(project, tmp_path):
    """The list was asked for again only after a calculation: a mark, a setting or a tool's run left its open points and its "up to date" as they had been."""
    import on_screen
    with on_screen.Program(tmp_path / "user", project.folder) as run, on_screen.browser() as b:
        page = on_screen.page_of(b, run.url, 1536, 864)
        on_screen.go(page, "reports")
        page.wait_for_selector("table.reports tbody tr")
        on_screen.go(page, "scenarios")
        page.locator(f'[data-scn="choose"][data-name="{A}"]').click()
        page.wait_for_function("() => document.querySelector('table.side').innerText.includes('Chosen by you')")
        on_screen.go(page, "reports")
        rows = [r for r in run.ask("reports")["reports"] if any("has chosen the layout" in p for p in r["open_points"])]
        assert rows, "no report says that the layout in use is not the chosen one"
        page.wait_for_function("([k, n]) => (document.querySelector('#rep-' + k) || { innerText: '' }).innerText.includes(n + ' point')", arg=[rows[0]["key"], str(rows[0]["open"])])
        page.click(f'[data-rep-open="{rows[0]["key"]}"]')
        assert "has chosen the layout" in page.inner_text("tr.rep-points") and not page.faults
