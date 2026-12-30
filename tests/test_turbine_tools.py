"""The turbine tools and a library turbine in a project: what comes out, what is refused, and that nothing else changed.
Run: python -m pytest tests/test_turbine_tools.py -q"""
import csv
import json
import sys
from datetime import date
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

pytest.importorskip("py_wake")

from bohemian_wind import assumptions, demo, modules, toolbox  # noqa: E402
from bohemian_wind.energy import EnergyError, assess  # noqa: E402
from bohemian_wind.energy import turbine as et  # noqa: E402
from bohemian_wind.project import ProjectError, describe  # noqa: E402
from bohemian_wind.turbines import TurbineError, density, energy, invented, library  # noqa: E402

KEYS = ("turbine_import", "turbine_library", "turbine_compare", "turbine_density", "turbine_operation", "turbine_suitability")
quiet = lambda m: None  # noqa: E731
FORBIDDEN = ("approved", "compliant", "ready to", "suitable for this site", "is suitable", "accepted")


def everything(rec) -> str:
    return json.dumps(rec["result"], ensure_ascii=False).lower()


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    root = tmp_path_factory.mktemp("tools")
    return {k: toolbox.run(k, {}, out=root / k, log=quiet, example=True) for k in KEYS}


def test_every_example_runs_and_gives_no_verdict(runs):
    for k, rec in runs.items():
        r = rec["result"]
        folder = Path(rec["folder"])
        assert r["headline"] and r["tables"] and all((folder / f["file"]).is_file() for f in r["files"]), k
        assert "bankable" in rec["notice"] and modules.of(f"tool:{k}") == "turbines"
        assert not [w for w in FORBIDDEN if w in everything(rec)], k
    assert "no maker's curve comes with the program" in modules.get("turbines")["outside"].lower()


def test_import_stores_a_turbine_once_and_keeps_a_faulty_one_out(runs, tmp_path):
    d = runs["turbine_import"]["result"]["data"]
    assert d["new"] and d["version"] == 1 and len(d["sha256"]) == 64
    f = tmp_path / "t.csv"
    v = np.arange(3.0, 26.0)
    p = invented.power(v, 3000.0, 130.0, 1.225)
    f.write_text("wind speed [m/s],power,ct\n" + "".join(f"{a},{b / 1000},{c}\n" for a, b, c in zip(v, p, invented.thrust(p, v, 130.0, 1.225))))
    ask = {"file": str(f), "name": "Invented 3.0", "rated_kw": 3000, "rotor_m": 130, "hub_heights_m": "100; 120", "library": str(tmp_path / "lib"), "kind": "manufacturer-supplied"}
    r = toolbox.run("turbine_import", ask, out=tmp_path / "a", log=quiet)["result"]
    assert "Not stored" in r["headline"] and r["data"]["stored"] is None and not (tmp_path / "lib").exists()
    assert any("looks like MW" in row[2] for row in r["tables"][0]["rows"])
    r = toolbox.run("turbine_import", {**ask, "power_unit": "MW", "air_density": 1.225}, out=tmp_path / "b", log=quiet)["result"]
    assert r["data"]["stored"] == "invented-3.0@1" and r["data"]["private"] and any("not to be passed on" in c for c in r["cautions"])
    got = toolbox.run("turbine_library", {"library": str(tmp_path / "lib"), "turbine": "invented-3.0", "export": "json", "purpose": "for my own use"}, out=tmp_path / "c", log=quiet)
    assert (tmp_path / "c" / "invented-3.0-v1.json").is_file() and got["result"]["data"]["turbines"][0]["private"]
    with pytest.raises(toolbox.ToolError, match="was not exported for sharing"):
        toolbox.run("turbine_library", {"library": str(tmp_path / "lib"), "turbine": "invented-3.0", "export": "json"}, out=tmp_path / "d", log=quiet)
    with pytest.raises(toolbox.ToolError, match="Name the turbine first"):
        toolbox.run("turbine_library", {"library": str(tmp_path / "lib"), "export": "json"}, out=tmp_path / "e", log=quiet)
    kept = toolbox.run("turbine_library", {"library": str(tmp_path / "lib"), "turbine": "reference:iea-3.4-130", "keep": True}, out=tmp_path / "f", log=quiet)["result"]["data"]["kept"]
    assert library.get(kept, tmp_path / "lib").turbine.provenance.kind == "public"


def test_turbines_stand_in_the_order_given_with_the_energy_of_the_integral(runs, tmp_path):
    r = runs["turbine_compare"]["result"]
    d = r["data"]["turbines"]
    assert [x["ref"] for x in d] == ["reference:iea-3.4-130", "reference:nrel-6-170", "example-4.0-mw-150-m-invented@1"] and r["data"]["ranked"] is False
    assert "nothing is ranked" in r["headline"]
    x = d[0]                                                                         # 7.5 m/s at 100 m, exponent 0.14, hub 110 m, the elevation's air
    mean = 7.5 * 1.1 ** 0.14
    A = mean / 0.886226925
    assert x["mean_ws"] == pytest.approx(mean) and x["rho"] == pytest.approx(1.225 * (1 - 2.25577e-5 * 1310) ** 4.25588)
    t = library.get(x["ref"]).turbine
    assert x["gross_mwh"] == pytest.approx(energy.gross_mwh(density.at_density(t, x["rho"]), 1.0, A, 2.0)) and x["capacity_factor"] == pytest.approx(x["gross_mwh"] / 3.37 / 8766)
    with pytest.raises(toolbox.ToolError, match="project, or a mean wind speed"):
        toolbox.run("turbine_compare", {"turbines": "reference:iea-3.4-130"}, out=tmp_path / "a", log=quiet)
    with pytest.raises(toolbox.ToolError, match="no reference turbine"):
        toolbox.run("turbine_compare", {"turbines": "reference:none", "mean_ws": 7}, out=tmp_path / "b", log=quiet)


def test_the_suitability_tool_says_item_by_item_and_never_adds_up(runs, tmp_path):
    r = runs["turbine_suitability"]["result"]
    items = {i["item"]: i for i in r["data"]["items"]}
    assert r["data"]["verdict"] is None and "Only the manufacturer's site suitability assessment settles" in r["headline"]
    assert {"50-year wind, 10-minute mean", "50-year gust, 3 seconds", "Yearly mean wind at the hub", "Turbulence without wakes", "Wind shear exponent", "Inflow angle", "Air density at the hub",
            "Air temperature"} <= set(items)
    assert items["Inflow angle"]["state"] == "not known" and "very little" in " ".join(r["cautions"]) and all(i["state"] in ("within", "outside", "not known") for i in items.values())
    folder = Path(runs["turbine_suitability"]["folder"]) / "example inputs"
    low = {"turbine": "example-4.0-mw-150-m-invented", "library": str(folder / "library"), "timeseries": str(folder / "invented mast.csv")}
    s = toolbox.run("turbine_suitability", {**low, "wind_class": "S", "vref_ms": 30}, out=tmp_path / "s", log=quiet)["result"]
    state = {i["item"]: i["state"] for i in s["data"]["items"]}
    assert state["50-year wind, 10-minute mean"] == "outside" and state["Yearly mean wind at the hub"] == "not known" and "50-year wind, 10-minute mean" in " ".join(s["cautions"])
    with open(folder / "invented mast.csv", encoding="utf-8") as fh:
        head, *rows = list(csv.reader(fh))
    short = tmp_path / "short.csv"
    with open(short, "w", newline="", encoding="utf-8") as fh:
        csv.writer(fh).writerows([head] + rows[:144 * 200])
    q = toolbox.run("turbine_suitability", {**low, "timeseries": str(short)}, out=tmp_path / "q", log=quiet)["result"]
    state = {i["item"]: i["state"] for i in q["data"]["items"]}
    assert state["50-year wind, 10-minute mean"] == state["Yearly mean wind at the hub"] == "not known" and any("No 50-year wind is given" in c for c in q["cautions"])
    assert not q["data"]["extreme"]["ways"]
    with pytest.raises(toolbox.ToolError, match="has no design class"):
        toolbox.run("turbine_suitability", {**low, "turbine": "reference:nrel-5-126"}, out=tmp_path / "n", log=quiet)


# ---------- a library turbine in a layout ----------

def test_the_generic_turbine_and_its_record_are_untouched():
    t = et.Turbine("Generic 4.5 MW / 163 m", 4500, 163, 120)
    assert set(t.as_dict()) == {"name", "rated_kw", "rotor_m", "hub_m", "cut_in", "cut_out", "specific_power_w_m2", "tip_height_m"} and et.from_dict(t.as_dict()) == t
    from py_wake.wind_turbines.generic_wind_turbines import GenericWindTurbine
    v = np.arange(0.0, 30.0, 0.25)
    ours = et.generic_model(t, 1.05, 0.12)
    theirs = GenericWindTurbine("x", diameter=163, hub_height=120, power_norm=4500, turbulence_intensity=0.12, air_density=1.05, ws_cutin=3.0, ws_cutout=25.0)
    assert np.array_equal(ours.power(v), theirs.power(v)) and np.array_equal(ours.ct(v), theirs.ct(v))


@pytest.fixture()
def own(tmp_path, monkeypatch):
    monkeypatch.setenv(library.ENV, str(tmp_path / "library"))
    e, _ = library.add(invented.turbine(private=True))
    return e


def test_a_layout_takes_the_library_curve_at_the_sites_density(own):
    sys.path.insert(0, str(Path(__file__).parent))
    from test_energy import climate, flat_field
    from bohemian_wind import climate as cl
    c = climate()
    wf = flat_field(c)                                                                # at 120 m
    t = library.for_layout(own.project_key, 120.0)
    assert t.library == own.project_key and t.as_dict()["library"] == own.project_key and et.from_dict(t.as_dict()) == t
    res = assess.design(wf, c, None, t, 2, rho_hub=1.0, fixed_xy=([0.0, 0.0], [0.0, 3000.0]))
    _, f, A, k = cl.at_height(c, 120.0)
    alone = energy.gross_mwh(density.at_density(own.turbine, 1.0), f, A, k)
    assert res["positions"][0]["gross_mwh"] == pytest.approx(alone, rel=0.004) and 0 < res["wake_loss_pct"] < 5
    assert res["cautions"][0].startswith(f"This layout was worked out with {own.turbine.name} from the turbine library") and "not to be passed on" in res["cautions"][0]
    assert not any("generic turbine" in c or "turbine generic" in c for c in res["cautions"]) and not any("generic" in k for k in res["uncertainty"]["terms_energy_pct"])
    generic = assess.design(wf, c, None, et.Turbine("Generic", 4000, 150, 120), 2, rho_hub=1.0, fixed_xy=([0.0, 0.0], [0.0, 3000.0]))
    assert generic["cautions"] == [] and "library" not in generic["turbine"]
    with pytest.raises(EnergyError, match="no turbine"):
        et.generic_model(et.Turbine("x", 1, 100, 100, library="Gone [library gone v1]"), 1.0, 0.1)
    with pytest.raises(TurbineError, match="no thrust curve"):
        e, _ = library.add(library.get("reference:nrel-atb-4-150").turbine)
        library.for_layout(e.project_key, 110.0)


def test_a_project_names_a_library_turbine_with_its_version(own, tmp_path):
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    before = p.inputs("layout")
    assert p.turbine().library == "" and p.turbine().name.startswith("Generic")
    listed = {t["key"]: t for t in describe()["turbines"]}
    assert len(listed) == 6 and list(listed)[:5] == list(et.PRESETS) and listed[own.project_key]["rated_kw"] == 4000.0
    p.update("layout", {"turbine": own.project_key, "hub_m": 130.0})
    t = p.turbine()
    assert (t.rated_kw, t.rotor_m, t.hub_m, t.cut_out, t.library) == (4000.0, 150.0, 130.0, 25.0, own.project_key) and p.inputs("layout") != before
    row = next(r for r in assumptions.project_rows(p, ["layout"]) if "power and thrust curves" in str(r))
    assert own.project_key in str(row) and "chosen from the turbine library" in str(row)
    u = invented.turbine(private=True)
    u.mode().tables[0].power_kw[8] += 1
    assert library.add(u)[0].version == 2 and p.turbine().library.endswith("v1]")      # a later import changes no project
    p.update("layout", {"turbine": f"{own.turbine.name} [library {own.id} v2, mode High wind]"})
    assert p.turbine().cut_out == 30.0
    p.s["layout"]["turbine"] = "Someone's 5 MW [library someones-5-mw v3]"                # as a project from another computer may say
    with pytest.raises(ProjectError, match="This project's turbine, Someone's 5 MW, is not in the turbine library on this computer, and the project carries no copy"):
        p.turbine()
    p.update("layout", {"turbine": "4.5 MW, 163 m rotor", "hub_m": 120.0})
    assert p.inputs("layout") == before                                                  # and back: the same mark as before


def test_a_whole_project_with_a_library_turbine(tmp_path, monkeypatch):
    """Invented mast, terrain and turbine: the layout, then every turbine of it beside the class, and the record's losses."""
    monkeypatch.setenv(library.ENV, str(tmp_path / "library"))
    e, _ = library.add(invented.turbine(private=True))
    p = demo.create(tmp_path / "Demo Ridge", today=date(2026, 11, 18))
    p.update("layout", {"turbine": e.project_key, "hub_m": 120.0, "n_turbines": 3, "refine": False})
    for step in ("data", "map", "layout"):
        p.run(step, log=quiet)
    lay = p.result("layout")
    assert lay["turbine"]["library"] == e.project_key and lay["capacity_mw"] == 12.0 and any("from the turbine library on this computer" in w for w in lay["warnings"]) and not any("generic turbine" in w or "turbine generic" in w for w in lay["warnings"])
    assert not (p.folder / "turbines").exists()                                            # its figures may not be passed on: the project does not carry them
    said = (p.folder / "layout" / "hourly_output_README.txt").read_text("utf-8")
    assert "generic" not in said and e.project_key in said and "for a turbine of the library on their computer" in said
    r = toolbox.run("turbine_suitability", {"turbine": e.ref, "project": str(p.folder)}, out=tmp_path / "s", log=quiet)["result"]
    d = r["data"]
    assert [q["id"] for q in d["turbines"]] == ["T01", "T02", "T03"] and "120 m above ground" in r["tables"][0]["title"]        # the project's hub, not the turbine's first
    items = {i["item"]: i["state"] for i in d["items"]}
    assert items["Inflow angle"] == "within" and items["Air density at the hub"] == "within" and d["verdict"] is None
    near = [q for q in d["turbines"] if q["nearest_d"]]
    first = lambda q, name: float(next(i for i in q["items"] if i["item"] == name)["site"].split()[0])  # noqa: E731
    assert near and all(q["nearest_d"] >= 2.9 for q in near) and all(abs(first(q, "Yearly mean wind at the hub") / lay["mast_mean_ws"] - q["ratio_to_mast"]) < 0.002 for q in d["turbines"])
    o = toolbox.run("turbine_operation", {"turbine": e.ref, "project": str(p.folder)}, out=tmp_path / "o", log=quiet)["result"]
    assert o["data"]["hub_m"] == 120.0 and "the project's" in o["notes"][0]
    # the record's normal-mode energy against the layout's gross energy of a turbine with the mast's own wind
    q = min(lay["positions"], key=lambda q: abs(q["ratio_to_mast"] - 1))
    assert o["data"]["normal_mwh"] == pytest.approx(q["gross_mwh"], rel=0.06)
