"""Standards, conditions and promises: numbers beside the layout, questions with their papers, dates; and no verdict in any screen, report or file."""
import csv
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from bohemian_wind import baselines, demo, register, sitecheck, standards, toolbox  # noqa: E402
from bohemian_wind.environment import desk_baseline as dk  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

quiet = lambda m: None  # noqa: E731


@pytest.fixture(autouse=True)
def nothing_is_asked(monkeypatch):
    def no(*a, **k):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(sitecheck, "ask", no)


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=quiet)
    return p.folder


@pytest.fixture
def ridge(built, tmp_path) -> Project:
    shutil.copytree(built, tmp_path / "ridge")
    return Project.open(tmp_path / "ridge")


def home_at(p: Project, times_tip: float) -> tuple:
    """A project whose only mapped home stands so many tip heights west of its northernmost turbine."""
    from bohemian_wind.terrain import metres_per_degree
    lay = p.result("layout")
    t = max(lay["positions"], key=lambda q: q["lat"])
    mx, my = metres_per_degree(t["lat"])
    tip = p._tip_rotor()[0]
    lat, lon = t["lat"] + 0.6 * times_tip * tip / my, t["lon"] - 0.8 * times_tip * tip / mx
    f = p.path("layout", "one home.csv")
    f.write_text(f"name,latitude,longitude\nHome A (invented),{lat:.8f},{lon:.8f}\n", encoding="utf-8")
    p.s["layout"]["receptors_file"], p.s["layout"]["buildings_file"] = p.rel(f), None
    return t, tip


def of(p, key):
    return next(q for q in standards.numbers(p) if q["key"] == key)


# ---------- A: the numbers ----------

@pytest.mark.parametrize("times, state", [(1.4, "not kept"), (1.6, "kept")])
def test_a_home_at_a_share_of_the_tip_height(ridge, monkeypatch, times, state):
    t, tip = home_at(ridge, times)
    monkeypatch.setattr(Project, "stale_reason", lambda self, step: "")                      # the layout is set beside a home that moved
    q = of(ridge, "setback")
    assert q["state"] == state and "paragraph 60" in q["source"]
    assert [(n["place"], n["turbines"][0]) for n in q["named"]] == ([("Home A (invented)", t["id"])] if state == "not kept" else [])
    assert f"{times * tip:,.0f} m" in (q["named"][0]["says"] if q["named"] else q["why"])


def test_without_homes_a_layout_or_a_fresh_one_nothing_is_kept(ridge, monkeypatch):
    p = ridge
    p.s["layout"]["receptors_file"], p.s["layout"]["buildings_file"] = None, None
    with monkeypatch.context() as m:
        m.setattr(Project, "stale_reason", lambda self, step: "")
        got = standards.numbers(p)
        assert {q["state"] for q in got} == {"not known"} and all("does not mean that there is none" in q["why"] for q in got)
    assert {q["state"] for q in standards.numbers(p)} == {"not known"} and "out of date" in standards.numbers(p)[0]["why"]
    p.s["results"].pop("layout")
    assert {q["state"] for q in standards.numbers(p)} == {"not known"} and "no layout yet" in standards.numbers(p)[0]["why"]


def test_the_noise_level_is_judged_only_for_its_own_wind_and_measure(ridge):
    say = lambda **k: (standards.set_noise(ridge, **k), of(ridge, "noise"))[1]  # noqa: E731
    q = say()
    assert q["state"] == "not known" and len(q["not_judged"]) == 2 and re.search(r"goes up to [\d.]+ dB\(A\)", q["why"]) and q["levels"]      # the level stands beside the number all the same
    assert say(wind_ms=8, height_m=10, la90_off_db=2)["state"] == "not known" and say(wind_ms=10, height_m=120, la90_off_db=2)["state"] == "not known"
    assert say(wind_ms=10, height_m=10)["not_judged"] == ["the level of the run is LAeq, and the number is meant as LA90"]
    q = say(wind_ms=10, height_m=10, la90_off_db=2)
    top = max(float(r["level_dba"]) for r in ridge.result("environment")["noise"]["receptors"] if r["distance_m"] <= 2000)
    assert q["state"] == ("not kept" if top - 2 > 35 else "kept") and "no limit" in q["why"] and "paragraph 20" in q["source"]
    if q["state"] == "not kept":
        assert q["named"] and all(n["turbines"][0] for n in q["named"])
    for k in ("flicker_year", "flicker_day"):
        q = of(ridge, k)
        assert q["state"] in ("kept", "not kept") and "worst case" in q["why"].lower()
    with pytest.raises(ProjectError):
        standards.set_noise(ridge, wind_ms="a lot")


# ---------- B: the questions ----------

def test_a_question_without_a_paper_stays_not_known(ridge):
    q = lambda key: next(q for s in standards.questions(Project.open(ridge.folder)) for q in s["questions"] if q["key"] == key)  # noqa: E731
    assert q("8.study")["state"] == "not known"
    standards.set_answer(ridge, "8.study", "yes")
    assert q("8.study")["state"] == "not known" and "no paper named yet" in q("8.study")["why"]
    standards.set_answer(ridge, "8.study", "yes", "Heritage study, 2026 (invented), page 3")
    assert q("8.study")["state"] == "yes" and q("8.study")["paper"]
    standards.set_applies(ridge, "7", "no", "Letter of the district, 2026 (invented)")
    assert next(s for s in standards.questions(ridge) if s["key"] == "7")["applies"]["state"] == "no"
    standards.set_answer(ridge, "8.study", "not known")
    assert q("8.study")["state"] == "not known" and "8.study" not in standards.settings(ridge)["answers"]
    for bad in (lambda: standards.set_answer(ridge, "8.study", "met", "x"), lambda: standards.set_answer(ridge, "9.none", "yes", "x"), lambda: standards.set_applies(ridge, "9", "yes", "x")):
        with pytest.raises(ProjectError):
            bad()


def test_questions_can_be_added_changed_and_taken_out(ridge):
    n = sum(len(s["questions"]) for s in standards.questions(ridge))
    k = standards.put_question(ridge, "4", "Who closes the road when a blade comes?")
    standards.put_question(ridge, "", "Was the ground walked by an archaeologist?", "8.study")
    standards.drop_question(ridge, "2.camps")
    got = {q["key"]: q for s in standards.questions(Project.open(ridge.folder)) for q in s["questions"]}
    assert len(got) == n and got[k]["yours"] and got["8.study"]["reworded"] and got["8.study"]["where"] and "2.camps" not in got
    standards.drop_question(ridge, k)
    standards.bring_back(ridge)
    assert sum(len(s["questions"]) for s in standards.questions(ridge)) == n and not standards.settings(ridge)["taken_out"]


def test_the_list_that_is_shipped():
    d = json.loads(standards.FILE.read_text(encoding="utf-8"))
    assert [s["key"] for s in d["standards"]] == list("12345678") and "examples and not the standard" in d["about"] and d["link"].startswith("https://")
    from bohemian_wind.environment import restrictions as R
    for s in d["standards"]:
        assert len(s["questions"]) >= 5 and set(s["domains"]) <= set(R.DOMAINS)
        for q in s["questions"]:
            assert q["text"].endswith("?") and re.fullmatch(r"paragraphs? \d+(, \d+)*( (to|and) \d+)?", q["where"]), q
    keys = [q["key"] for s in d["standards"] for q in s["questions"]]
    assert len(keys) == len(set(keys))


# ---------- C: conditions and promises ----------

def test_an_approval_past_its_date_is_marked_and_stays(ridge):
    put = lambda **d: register.put(ridge, {"limit": "conditional", "form": "project", "set_by": "authority", "office": "Nature office (invented)", "paper": "Permit 4 (invented)", "date": "2025-01-10", **d})["id"]  # noqa: E731
    old, soon, far = put(name="Permit", maturity="condition", until="2025-12-31"), put(name="Lease", maturity="agreed", until="2027-02-01"), put(name="Talk", maturity="proposal")
    got = {q["id"]: q for q in standards.conditions(ridge, today=date(2026, 12, 25))}
    assert got[old]["time"] == "past its date" and got[soon]["time"] == "ends soon" and far not in got and "Permit 4" in got[old]["paper"]
    assert {q["id"] for q in register.check(ridge, date(2026, 12, 25)) if q["what"] == "date"} >= {old, soon}


# ---------- the words ----------

FORBIDDEN = re.compile(r"\b(compliant|compliance|complies|comply|approved|cleared|passed|bankable|certified|accredited|score|scored|traffic light|rating of the site)\b", re.I)
ALLOWED = ("[COMPLIANCE]", "not an accredited or bankable assessment", "is an accredited or bankable assessment", "accredited or bankable", "passed on",      # the notice of every screen and file
           "Wind turbine, existing or approved")                                                                                 # a neighbour's turbine, by the name of its category


def words_against_us(text: str) -> list:
    for a in ALLOWED:
        text = re.sub(re.escape(a), "", text, flags=re.I)
    return [text[max(0, m.start() - 40):m.end() + 40] for m in FORBIDDEN.finditer(text)]


def test_no_file_of_this_page_gives_a_verdict(ridge, tmp_path):
    from bohemian_wind.environment import invented_site
    baselines.start_desk(ridge, answer=dk.read_answer(Path(__file__).with_name("invented_map_answer.json")), log=quiet)
    for r in invented_site.records():
        if not r["shapes"]:
            register.put(ridge, {k: v for k, v in r.items() if k != "features"})
    standards.set_answer(ridge, "1.plan", "yes", "Plan, 2026 (invented)")
    out = tmp_path / "out"
    register.write_out(ridge, out)
    baselines.write(ridge)
    files = [*out.iterdir(), *(f for f in ridge.path("constraints", "assessment", "x").parent.rglob("*") if f.suffix in (".csv", ".json", ".txt", ".geojson"))]
    assert {"four_numbers.csv", "reviewer_questions.csv", "conditions_and_promises.csv", "restrictions.csv"} <= {f.name for f in files}
    for f in files:
        text = f.read_text(encoding="utf-8-sig")
        assert not words_against_us(text), (f.name, words_against_us(text)[:3])
    for n in ("four_numbers.csv", "reviewer_questions.csv", "conditions_and_promises.csv"):
        rows = list(csv.reader(open(out / n, encoding="utf-8-sig")))
        assert "not for financing decisions" in rows[0][0] and len(rows) > 2
    res = toolbox.run("restrictions_register", {"project": str(ridge.folder)}, out=tmp_path / "tool", log=quiet)["result"]
    a = baselines.assessment(ridge)[0]
    page = standards.page(ridge)
    for name, d in (("tool", res), ("assessment", a), ("page", page)):
        assert not words_against_us(json.dumps(d, ensure_ascii=False, default=str)), (name, words_against_us(json.dumps(d, ensure_ascii=False, default=str))[:3])
    assert "not for financing decisions" in page["notice"] and "not the standard" in page["examples"]
    assert not words_against_us(json.dumps(json.loads(standards.FILE.read_text(encoding="utf-8")), ensure_ascii=False))
