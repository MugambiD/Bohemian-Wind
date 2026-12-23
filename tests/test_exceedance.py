"""No P75 or P90 over complex terrain (decided by Danson Mugambi, 22 Dec 2026).

Reference cases: one function decides; a layout with a turbine flagged as complex terrain gives no P75, no P90 and no
energy uncertainty anywhere (screens, reports, files, answers) and says "needs an independent flow study" in their
place, while its P50 and the wind speed uncertainty at each turbine stay; a result too old to hold the flag shows none
either and asks for a new run; a site with no flagged turbine keeps every figure; a site without a mast keeps its
range; a project or a kept layout from before the rule opens up to date and shows no old P90.
Run: python -m pytest tests/test_exceedance.py -q"""
import copy
import csv
import json
import re
import socket
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import demos, workflows  # noqa: E402
from bohemian_wind.energy import budget, exceedance  # noqa: E402

quiet = lambda m: None  # noqa: E731
JS = (Path(__file__).resolve().parents[1] / "bohemian_wind" / "app" / "static" / "app.js").read_text(encoding="utf-8")
FIGURE = re.compile(r"P(?:75|90)\b[^.;\n\d]{0,25}?(?<!P)\d")   # a P75 or P90 followed by a number (not by "P90" itself)
ENERGY_UNC = re.compile(r"\d\s*% of energy|Energy σ|One per cent (?:of wind speed|more wind)|Uncertainty of the energy")


def _layout(flags, with_flag=True):
    u = budget.uncertainty(100.0, 1.5)
    u["by_position"] = {"turbines_complex": sum(flags), "horizontal_range_pct_ws": [3.0, 9.0], "horizontal_pct_ws": 5.0}
    pos = [{"id": f"T{i + 1:02d}", "p50_mwh": 10000.0, "horizontal_unc_pct": 4.0, "sigma_energy_pct": 7.0,
            **({"complex_terrain": f} if with_flag else {})} for i, f in enumerate(flags)]
    return {"p50_gwh": 100.0, "positions": pos, "uncertainty": u, "energy_per_speed": 1.5}


def test_one_function_decides():
    assert exceedance.held_back(_layout([False, False])) is None
    assert exceedance.held_back(_layout([False, True])) == "complex"
    assert exceedance.held_back(_layout([False, False], with_flag=False)) == "old"     # too old to hold the flag
    assert exceedance.held_back({"p50_gwh": 1.0, "positions": [], "uncertainty": None}) is None   # no mast: a range instead
    lay = exceedance.hold_back(_layout([True, False]))
    u = lay["uncertainty"]
    assert u["withheld"] == "complex" and u["instead"] == "needs an independent flow study" and "1 of the 2 turbines" in u["why"]
    assert not any(k.startswith(("p75", "p90")) or k in ("sigma_pct", "terms_energy_pct", "energy_per_speed") for k in u)
    assert "energy_per_speed" not in lay and all("sigma_energy_pct" not in q for q in lay["positions"])
    assert u["p50"] == 100.0 and u["by_position"]["horizontal_range_pct_ws"] == [3.0, 9.0]          # what stays
    assert all(q["horizontal_unc_pct"] == 4.0 for q in lay["positions"])
    again = exceedance.hold_back(copy.deepcopy(lay))
    assert again == lay                                                                             # read again: the same
    ok = exceedance.hold_back(_layout([False, False]))
    assert ok["uncertainty"]["p90_10_year"] < 100.0 and ok["positions"][0]["sigma_energy_pct"] == 7.0  # nothing taken away


def test_a_kept_layout_says_whether_its_p90_stands():
    flat, steep = _layout([False]), _layout([True])
    assert exceedance.kept_layout({"p90_10_year_gwh": 90.0}, flat) == (90.0, None)
    assert exceedance.kept_layout({"p90_10_year_gwh": 90.0}, steep) == (None, "no P90: needs an independent flow study")
    assert exceedance.kept_layout({"p90_10_year_gwh": None, "exceedance_withheld": "complex"}, None)[1] == "no P90: needs an independent flow study"
    assert exceedance.kept_layout({"p90_10_year_gwh": 90.0}, None)[1] == "no P90: run Layout and energy again"   # cannot tell: not shown
    assert exceedance.kept_layout({"p90_10_year_gwh": None}, None)[1] == "no P90: wind not measured"
    assert exceedance.kept_layout({"p90_10_year_gwh": None}, {"uncertainty": None, "positions": []})[1] == "no P90: wind not measured"


@pytest.fixture(scope="module")
def kagbeni(tmp_path_factory):
    """Kagbeni, every turbine on steep ground, run through with the internet blocked; and the same run as a project
    made before the rule, with its full uncertainty in project.json."""
    real = socket.socket.connect

    def connect(self, addr):
        if isinstance(addr, tuple) and addr[0] not in ("127.0.0.1", "::1", "localhost"):
            raise OSError("no internet in this test")
        return real(self, addr)
    socket.socket.connect = connect
    try:
        keep = exceedance.hold_back
        exceedance.hold_back = lambda lay: lay                  # as the program wrote it before the rule
        try:
            p = demos.create("nepal-kagbeni", tmp_path_factory.mktemp("ex") / "Kagbeni", log=quiet)
            for step in workflows.CALCS:
                p.run(step, log=quiet)
            before = json.loads((p.folder / "project.json").read_text(encoding="utf-8"))
        finally:
            exceedance.hold_back = keep
        yield p.folder, before
    finally:
        socket.socket.connect = real


def _text_of(path: Path) -> str:
    if path.suffix == ".docx":
        return re.sub(r"<[^>]+>", " ", zipfile.ZipFile(path).read("word/document.xml").decode("utf-8"))
    return re.sub(r"<[^>]+>", " ", path.read_text(encoding="utf-8", errors="replace"))


def test_kagbeni_gives_no_p75_no_p90_and_no_energy_uncertainty_anywhere(kagbeni):
    from bohemian_wind import assistant, decide, layouts, mcp, reporting, review
    from bohemian_wind.project import STEPS, Project
    folder, before = kagbeni
    old = before["results"]["layout"]
    assert old["uncertainty"]["p90_10_year"] > 0 and all(q["complex_terrain"] for q in old["positions"])   # it was flagged
    p = Project.open(folder)                                   # a project made before the rule opens up to date
    assert all(p.status(s) == "done" for s in STEPS if s != "pack")
    lay = p.result("layout")
    assert lay["p50_gwh"] == old["p50_gwh"]                     # the P50 stays
    assert lay["uncertainty"]["withheld"] == "complex" and "p90_10_year" not in lay["uncertainty"]
    assert "energy_per_speed" not in lay and all("sigma_energy_pct" not in q and q["horizontal_unc_pct"] > 0 for q in lay["positions"])
    p.run("layout", log=quiet)                                 # and run again under the rule
    p.run("environment", log=quiet)
    lay = p.result("layout")
    assert lay["p50_gwh"] == pytest.approx(old["p50_gwh"], rel=1e-9) and lay["uncertainty"]["withheld"] == "complex"
    layouts.save(p, "Steep")
    # every file the run writes
    files = [folder / "project.json", folder / "layout" / "layout.json", folder / "provenance.json"]
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert '"p90_10_year"' not in text and '"p75_10_year"' not in text and '"terms_energy_pct"' not in text, f
        assert '"sigma_energy_pct"' not in text and '"energy_per_speed"' not in text.replace('"range"', ''), f
    rows = list(csv.DictReader((folder / "layout" / "turbines.csv").open(encoding="utf-8")))
    assert all(r["uncertainty_pct_of_energy"] == "" and float(r["horizontal_uncertainty_pct_of_wind"]) > 0 for r in rows)
    # every report, page and answer
    from test_works_report import chain_run  # noqa: PLC0415
    chain_run(p, costs=True)
    made = [reporting.create(p, k, log=quiet)["files"][0] for k in ("wind_resource", "layout_energy", "summary", "environment",
                                                                    "decision", "full", "scenarios", "works_costs")]
    for rel in made:
        text = _text_of(folder / rel)
        assert not FIGURE.search(text), (rel, FIGURE.search(text).group(0))
        listed = re.sub(r"% of energy\s+(?:engineering assumption|regulatory requirement|user-defined|measurement-validated)", "",
                        text)                                     # the list of assumptions stays: it is not a result
        assert not ENERGY_UNC.search(listed), (rel, ENERGY_UNC.search(listed).group(0))
    for rel in made[:6]:
        assert "needs an independent flow study" in _text_of(folder / rel), rel
    stages = " ".join(o for s in review.stages(p) for o in s["open"])
    assert not FIGURE.search(stages)
    facts = json.dumps(decide.facts(p), default=str)
    assert not FIGURE.search(facts) and "needs an independent flow study" in facts
    ans = assistant.ask(p, "What is the P90?")
    said = json.dumps(ans)
    assert "needs an independent flow study" in said and not FIGURE.search(said)
    got = mcp.call("get_results", {"folder": str(folder), "step": "layout"})
    assert '"p90_10_year"' not in got and "needs an independent flow study" in got
    cmp_ = layouts.compare(p, "Steep", "Steep")["rows"]["P90 over 10 years, GWh a year"]
    assert cmp_["a"] is None and cmp_["instead"][0] == "no P90: needs an independent flow study"
    # the screen
    assert "u && u.withheld ? tile('P75 and P90'" in JS and "byPositionHint(u)" in JS and "'Wind uncertainty, %'" in JS


def test_a_kept_layout_from_before_the_rule_shows_no_old_p90(kagbeni, tmp_path):
    import shutil
    from bohemian_wind import layouts
    from bohemian_wind.project import Project
    folder, before = kagbeni
    copy_ = tmp_path / "old"
    shutil.copytree(folder, copy_)
    p = Project.open(copy_)
    k = next(x for x in (json.loads(f.read_text(encoding="utf-8")) for f in (copy_ / "layouts").glob("*.json"))
             if isinstance(x, dict) and "figures" in x)
    k["p90_10_year_gwh"] = 152.0                                # as an older version kept it
    k.pop("exceedance_withheld", None)
    f = copy_ / "layouts" / f"{layouts._key(p, k['name'])}.json"
    f.write_text(json.dumps(k), encoding="utf-8")
    assert layouts.p90(p, layouts.kept(p, k["name"])) == (None, "no P90: needs an independent flow study")   # its run decides
    shutil.rmtree(copy_ / "layouts" / layouts.RUNS)
    assert layouts.p90(p, layouts.kept(p, k["name"])) == (None, "no P90: run Layout and energy again")       # cannot tell: none


def test_a_flat_site_keeps_its_p75_and_p90_and_a_site_without_a_mast_its_range():
    flat = exceedance.hold_back(_layout([False] * 3))
    assert flat["uncertainty"]["p75_10_year"] > flat["uncertainty"]["p90_10_year"] > 0
    nomast = {"p50_gwh": 10.0, "positions": [{"id": "T01", "complex_terrain": True}], "uncertainty": None,
              "range": {"low_gwh": 8.0, "high_gwh": 12.0}}
    assert exceedance.hold_back(nomast)["range"]["low_gwh"] == 8.0 and nomast["uncertainty"] is None
