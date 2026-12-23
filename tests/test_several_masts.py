"""Several masts in one wind map: through every mast, on shared records, and what the farm test gave."""
import csv
import sys
from pathlib import Path

import numpy as np
import pytest

pd = pytest.importorskip("pandas")
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools" / "public_benchmarks")]
from bohemian_wind import terrain, toolbox  # noqa: E402
from bohemian_wind.flow import crosscheck as cc  # noqa: E402
from bohemian_wind.flow import fields, masts, several  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
CENTRES = np.arange(12) * 30.0


def mast(name, x, factor, g, n=20000, seed=1, gap=slice(0, 0)):
    """A mast x metres east of the reference; factor: [sector] its wind over the main one's."""
    rng = np.random.default_rng(seed)
    t = pd.date_range("2024-01-01", periods=n, freq="10min")
    u, d = 8 * rng.weibull(2, n), rng.uniform(0, 360, n)
    ws = pd.Series(u * np.asarray(factor)[cc.sector_of(d, CENTRES)], index=t)
    ws.iloc[gap] = np.nan
    la, lo = (float(v) for v in g.to_latlon(x, 0.0))
    return cc.Mast(name, la, lo, 80.0, ws, pd.Series(d, index=t))


@pytest.fixture(scope="module")
def flat():
    return terrain.from_function(lambda x, y: np.zeros_like(x), 1.0, 36.0, half_km=6.0, res=200.0)


def listed(folder, ms):
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, m in enumerate(ms):
        pd.DataFrame({"ws_80m": m.ws, "wd_78m": m.wd}).to_csv(folder / f"m{i}.csv", index_label="Timestamp")
        rows.append([m.name, m.lat, m.lon, f"m{i}.csv"])
    with open(folder / "masts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "lat", "lon", "file"])
        w.writerows(rows)
    return folder / "masts.csv"


def test_weights_add_up_to_one_and_a_mast_decides_beside_itself():
    w = several.weights(np.array([0.0, 1000.0, 5000.0]), np.zeros(3), [(0.0, 0.0), (4000.0, 0.0)])
    assert w.sum(axis=0) == pytest.approx(1.0) and w[0, 0] > 0.999
    assert w[:, 1] == pytest.approx([3 / 4, 1 / 4]) and w[:, 2] == pytest.approx([1 / 6, 5 / 6])


def test_the_map_passes_through_every_mast_in_every_direction(flat, tmp_path):
    windy = np.where(CENTRES < 180, 1.12, 0.9)
    f = listed(tmp_path, [mast("Main", 0.0, np.ones(12), flat), mast("East", 4000.0, windy, flat)])
    r = fields._flow_several(fields.FlowContext(grid=flat, centres=CENTRES, height_m=100.0, settings={"masts_file": str(f), "masts_height_m": 80.0}))
    i, j = flat.index(0.0, 0.0), flat.index(4000.0, 0.0)
    assert r.ratio[:, i[0], i[1]] == pytest.approx(1.0, abs=1e-3) and r.ratio[:, j[0], j[1]] == pytest.approx(windy, abs=1e-3)
    k = flat.index(1000.0, 0.0)                                           # flat ground: only the masts speak, three parts to one
    assert r.ratio[:, k[0], k[1]] == pytest.approx(0.75 + 0.25 * windy, abs=2e-3)
    assert "now passes through both" in " ".join(r.notes) and any("calendar months" in c for c in r.cautions)


def test_a_measured_ratio_over_a_hill_fades_with_height_as_the_model_says(tmp_path):
    hill = terrain.from_function(lambda x, y: 80.0 * np.exp(-((x - 3000.0) ** 2 + y ** 2) / 600.0 ** 2), 1.0, 36.0, half_km=6.0, res=100.0)
    k = hill.index(3000.0, 0.0)
    low, high = (fields.linear_ratios(hill, CENTRES, h, 0.05)[:, k[0], k[1]] for h in (80.0, 120.0))
    f = listed(tmp_path, [mast("Main", 0.0, np.ones(12), hill), mast("Top", 3000.0, low * 1.05, hill)])           # the model is 5 % too low everywhere
    for h, model in ((80.0, low), (120.0, high)):
        r = fields._flow_several(fields.FlowContext(grid=hill, centres=CENTRES, height_m=h, settings={"masts_file": str(f), "masts_height_m": 80.0}))
        assert r.ratio[:, k[0], k[1]] == pytest.approx(model * 1.05, rel=2e-3), h
    assert high.max() < low.max()


def test_a_gap_of_one_mast_does_not_tilt_the_ratio_and_a_thin_direction_takes_the_model(flat):
    a = mast("Main", 0.0, np.ones(12), flat)
    a.ws.iloc[:8000] *= 1.4                                               # a windy spell the second mast did not record
    b = mast("East", 4000.0, np.full(12, 1.1), flat, gap=slice(0, 8000))
    t = several.measured(a, b, np.full(12, 1.0), CENTRES)
    assert t.q == pytest.approx(1.1, rel=1e-6) and t.records <= 12000 and t.own.all()
    keep = cc.sector_of(b.wd, CENTRES) != 3
    b.ws = b.ws.where(keep)
    b.ws.iloc[8000:8300] = a.ws.iloc[8000:8300] * 5                       # a few odd records are not a ratio of their own
    model = np.where(CENTRES == 90, 1.5, 1.0)
    t = several.measured(a, b, model, CENTRES)
    assert not t.own[3] and t.q[3] == pytest.approx(1.5 * t.bias)


def test_what_is_wrong_with_a_list_is_said(flat, tmp_path):
    far = listed(tmp_path / "a", [mast("A", 2000.0, np.ones(12), flat), mast("B", 4000.0, np.ones(12), flat)])
    out = listed(tmp_path / "b", [mast("Main", 0.0, np.ones(12), flat), mast("B", 9000.0, np.ones(12), flat)])
    apart = [mast("Main", 0.0, np.ones(12), flat), mast("B", 4000.0, np.ones(12), flat)]
    apart[1].ws.index = apart[1].wd.index = apart[1].ws.index + pd.Timedelta(days=4000)
    never = listed(tmp_path / "c", apart)
    for f, words in ((far, "own mast is not in the list"), (out, "Outside the terrain of the map: B"), (never, "share 0 records")):
        with pytest.raises(fields.FlowError, match=words):
            fields._flow_several(fields.FlowContext(grid=flat, centres=CENTRES, height_m=100.0, settings={"masts_file": str(f), "masts_height_m": 80.0}))
    with pytest.raises(fields.FlowError, match="needs a list of masts"):
        fields._flow_several(fields.FlowContext(grid=flat, centres=CENTRES, height_m=100.0))
    odd = listed(tmp_path / "d", [mast("Main", 0.0, np.ones(12), flat), mast("B", 4000.0, np.full(12, 1.3), flat)])
    r = fields._flow_several(fields.FlowContext(grid=flat, centres=CENTRES, height_m=100.0, settings={"masts_file": str(odd), "masts_height_m": 80.0}))
    assert any("Either the ground is too much" in c for c in r.cautions)


def test_the_tool_finds_the_planted_differences_and_the_project_can_use_the_list(tmp_path):
    rec = toolbox.run("several_masts", example=True, out=tmp_path / "a", log=quiet)
    d = rec["result"]["data"]
    assert d["masts"] == ["Own mast", "North mast", "South mast"] and rec["label"] == "Experimental"
    north, south = d["turbines"][0], d["turbines"][-1]                    # the masts read 4 % more and 3 % less than the model carries there
    assert 2.0 < north["change_pct"] < 4.0 and -3.0 < south["change_pct"] < -2.0
    assert sum(north["weights"].values()) == pytest.approx(1.0)
    alone = {t["name"]: t["alone"][t["nearest"]]["mean_pct"] for t in d["foretold"]}
    assert alone["North mast"] == pytest.approx(-100 * (1 - 1 / 1.04), abs=0.3) and alone["South mast"] == pytest.approx(100 * (1 / 0.97 - 1), abs=0.3)
    p = Project.open(rec["inputs"]["project"])
    p50, before = p.result("layout")["p50_gwh"], p.inputs("map")
    p.s["map"].update(engine="several", masts_file=rec["inputs"]["masts"])
    p.save()
    assert p.inputs("map") != before and p.status("map") == "stale"
    p.run("map", log=quiet)
    p.run("layout", log=quiet)
    assert p.result("map")["engine"] == "several" and p.result("layout")["p50_gwh"] != p50
    f = Path(rec["inputs"]["masts"]).parent / "north.csv"                 # a new series is a new input
    f.write_text(f.read_text(encoding="utf-8").replace("\n", "\n", 1) + "\n", encoding="utf-8")
    assert Project.open(p.folder).status("map") == "stale"
    p.s["map"]["masts_file"] = ""
    with pytest.raises(ProjectError, match="needs a list of masts"):
        p.run("map", log=quiet)


def test_other_projects_do_not_notice_the_new_setting(tmp_path):
    p = Project.create(tmp_path / "p", "Quiet")
    before = p.inputs("map")
    p.s["map"]["masts_file"] = "somewhere.csv"
    assert p.inputs("map") == before


def test_the_page_holds_what_the_farm_test_gives():
    import several_masts as sm
    page = (ROOT / "docs" / "validation" / "flow-models.md").read_text(encoding="utf-8").split("## 5. Two masts, or three")[1]
    table = page.split("| Error, % of wind speed |")[1].split("\n\n")[0].splitlines()
    said = {"nearer mast alone": "Nearer mast alone", "plain mean": "Plain mean", "weights 1/d": "Weights 1/distance (chosen)", "weights 1/d2": "Weights 1/distance²"}
    for col, (farm, n) in enumerate([("Penmanshiel 2018", 2), ("Penmanshiel 2018", 3), ("Hill of Towie 2018", 2), ("Hill of Towie 2018", 3)]):
        s = sm.score(sm.foretold(sm.load(farm), n))
        for k, label in said.items():
            row = next(ln for ln in table if ln.startswith(f"| {label} |"))
            assert float(row.split("|")[2 + col].strip().strip("*")) == pytest.approx(s[k], abs=0.011), (farm, n, k)


def test_a_series_file_or_a_folder_are_both_taken(tmp_path, flat):
    m = mast("Main", 0.0, np.ones(12), flat, n=1500)
    (tmp_path / "run").mkdir()
    pd.DataFrame({"ws_80m": m.ws, "wd_78m": m.wd}).to_csv(tmp_path / "run" / "timeseries_by_height.csv", index_label="Timestamp")
    ws, wd, h = masts.series(tmp_path / "run", 81.0)
    assert h == 80.0 and len(ws) == len(wd) == 1500
    with pytest.raises(cc.CrossCheckError, match="nearest is 80 m"):
        masts.series(tmp_path / "run", 60.0, "Main")


def test_a_question_about_two_masts_leads_to_the_tool():
    from bohemian_wind.ai import find_tool
    for q in ("I have two masts on the site, how do I join them?", "Can I combine several masts?", "How do I use all three of my masts in the wind map?"):
        assert "several_masts" in [t["key"] for t in find_tool.rank(q)], q
