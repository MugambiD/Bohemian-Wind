"""The Restrictions record in Word, the stage reviews, the map of the register, and the one list behind the page, the record and the
guide. Everything on the invented ridge."""
import json
import re
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import ridge_register  # noqa: E402
from bohemian_wind import baselines, confidential, demo, environment_page, mapdata, modules, register, reporting, review, sitecheck  # noqa: E402
from bohemian_wind.environment import baseline as bl  # noqa: E402
from bohemian_wind.environment import restrictions as R  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402
from test_standards_and_promises import words_against_us  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
quiet = lambda m: None  # noqa: E731


@pytest.fixture(autouse=True)
def nothing_is_asked(monkeypatch):
    def no(*a, **k):
        raise AssertionError("the internet was asked")
    monkeypatch.setattr(sitecheck, "ask", no)
    monkeypatch.setenv("BW_NO_PDF", "1")


@pytest.fixture(scope="module")
def built(tmp_path_factory) -> Path:
    p = demo.create(tmp_path_factory.mktemp("built") / "Demo Ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout"):
        p.run(s, log=quiet)
    baselines.start_desk(p, demo.map_answer(), log=quiet)
    ridge_register.fill(p)
    return p.folder


@pytest.fixture
def ridge(built, tmp_path) -> Project:
    shutil.copytree(built, tmp_path / "ridge")
    return Project.open(tmp_path / "ridge")


def record(p: Project) -> tuple:
    """(the paragraphs, the tables as lists of rows) of the Restrictions record."""
    from docx import Document
    d = Document(str(p.folder / reporting.create(p, "restrictions_record", log=quiet)["files"][0]))
    return [q.text for q in d.paragraphs], [[[c.text for c in r.cells] for r in t.rows] for t in d.tables]


def test_the_record_holds_every_entry_with_its_paper_and_its_three_figures(ridge):
    paras, tables = record(ridge)
    text = "\n".join(paras + [" | ".join(r) for t in tables for r in t])
    a = baselines.assessment(ridge)[0]
    rows = {r[0]: r for t in tables if t[0][0] == "ID" and "The layout" in t[0] for r in t[1:]}
    assert set(rows) == {r["id"] for r in a["restrictions"]} and len(rows) == 9
    for r in a["restrictions"]:
        got = rows[r["id"]]
        assert r["name"] in got[1] and r["who"] in got[2] and r["maturity_text"] in got[2] and (r["paper_text"] or "none named") == got[3]
        assert got[4:6] == ["" if v is None else f"{v:.2f}" for v in (r["takes_km2"], r["alone_km2"])]
    by = {r["name"]: rows[r["id"]] for r in a["restrictions"]}
    assert by["Eagle nest on the cliff (invented)"][6].startswith("not kept: ") and "disputed" in by["Height limit east of the ridge (invented)"][2]
    assert "Recorded, not checked by the program" in by["Environmental approval of the site (invented)"][1] and by["Environmental approval of the site (invented)"][6] == "not checked"
    assert "past its date (2026-12-01)" in by["Environmental approval of the site (invented)"][2] and "superseded by Letter 15" in by["Old quarry road (invented)"][2] and by["Old quarry road (invented)"][6] == "takes nothing"
    assert "value not known, ask the operator of the link" in by["Radio link across the site (invented)"][1]
    # the land: all together, with the disputed and without, and how many distances are not known
    assert f"{a['left_km2']:.2f} km² is left" in text and f"Without it {a['left_without_disputed_km2']:.2f} km² would be left" in text and a["not_known"]["text"][1:] in text
    assert "add up to more than “All together”" in text and "add up to less" in text
    # the notice, the source of every number, and no word of a verdict
    assert text.count("Results are screening estimates, not for financing decisions") >= 1 and text.count("must not be used for financing decisions") >= 1
    assert "World Bank Group" in text and "paragraph 60" in text and "They are not the standard" in text
    own = text.replace("Reviewed | Approved", "").replace("Reviewed and Approved", "")      # the head of the document's own control table
    assert not words_against_us(own), words_against_us(own)[:3]
    heads = [q for q in paras if re.fullmatch(r"(\d+\.\d+\s+)?.* \(\d\d\)", q)]
    assert [h[-3:-1] for h in heads] == sorted(h[-3:-1] for h in heads)                                    # by domain, in their order


def test_the_record_and_the_reviews_hold_nothing_of_a_confidential_entry(ridge):
    nest = next(r for r in register.records(ridge) if r["name"].startswith("Eagle nest"))
    was = baselines.assessment(ridge)[0]["left_km2"]
    for way in ("area", "generalised", "left_out"):
        register.put(ridge, {"id": nest["id"], "confidential": way})
        paras, tables = record(ridge)
        text = "\n".join(paras + [" | ".join(r) for t in tables for r in t]) + "\n".join(o for s in review.stages(ridge) for o in s["open"])
        assert not re.search(r"Eagle|cliff|Bird specialist|Bird study", text), (way, re.search(r"Eagle|cliff|Bird specialist|Bird study", text))
        assert not any(r[0] == nest["id"] for t in tables for r in t) and f"{was:.2f} km² is left" in text
        assert confidential.veil(ridge, ridge.baseline(), ridge.restrictions(ridge.baseline())).said in text
    a = confidential.outward(ridge).a                                                                          # its domain says nothing of it either
    assert not next(d for d in a["domains"] if d["key"] == "04")["restrictions"] if any(d["key"] == "04" for d in a["domains"]) else True


def test_the_stage_review_lists_what_is_open(ridge):
    said = next(s for s in review.stages(ridge) if s["key"] == "explore")["open"]
    text = "\n".join(said)
    n = baselines.assessment(ridge)[0]["not_known"]["n"]
    assert f"{n} distances not known: " in text and "ask the operator of the link" in text and "Nobody has been asked yet about" in text
    assert "disputed" in text and "Height limit east of the ridge (invented)" in text and "Past its date: Environmental approval of the site (invented)" in text


def test_the_economics_receive_no_money_from_the_page(ridge):
    page = environment_page.build(ridge, *(lambda t: (t[0], t[2]))(baselines.assessment(ridge)))
    assert not re.search(r"\b(USD|EUR|KES|cost of|price)\b", json.dumps(page, ensure_ascii=False, default=str).replace("EUR Doc 015", ""))


def test_the_map_shows_the_register(ridge):
    by = {x["key"]: x for x in mapdata.project_map(ridge)["layers"]}
    names = lambda k: {f["properties"]["name"] for f in by[k]["features"]}  # noqa: E731
    assert names("restrictions_not_kept") >= {"Eagle nest on the cliff (invented)", "Height limit east of the ridge (invented)"}
    assert "Radio link across the site (invented)" in names("restrictions_open") and "Environmental approval of the site (invented)" not in json.dumps(by, default=str)
    assert "Old quarry road (invented)" not in json.dumps(by, default=str)                                    # superseded: it takes nothing
    # an area drawn round the nest reaches the distance and the rotor, and no more
    q = next(f for f in by["restrictions_not_kept"]["features"] if f["properties"]["name"].startswith("Eagle"))
    r = next(x for x in register.records(ridge) if x["name"].startswith("Eagle"))
    lat, lon = r["shapes"][0]["coords"][0]
    import math
    far = [math.hypot((p[1] - lat) * 110574, (p[0] - lon) * 111320 * math.cos(math.radians(lat))) for p in q["geometry"]["coordinates"][0]]
    want = 600 + ridge.turbine().rotor_m / 2
    assert want - 20 < min(far) and max(far) < want + 20


def test_one_list_of_domains_for_the_page_the_record_and_the_guide(ridge):
    page = {d["key"]: d for d in environment_page.domains()}
    assert len(page) == 15 and sorted(k for d in page.values() for k in d["categories"]) == sorted(c.key for c in bl.CATEGORIES) and len(bl.CATEGORIES) == 54
    # the guide's table is the program's own print of the categories, in the order of the domains
    guide = (REPO / "docs" / "site-baseline.md").read_text(encoding="utf-8")
    lines = [x for x in guide.splitlines() if re.match(r"\| \d\d ", x)]
    labels = [c.label for d in page.values() for k in d["categories"] for c in bl.CATEGORIES if c.key == k]
    told = [next((q for q in labels if f"| {q} |" in x or f"**{q}**" in x), None) for x in lines]
    assert told == labels, [(x, t) for x, t in zip(lines, told) if t is None][:3]
    assert [re.match(r"\| (\d\d) ", x)[1] for x in lines] == [d["key"] for d in page.values() for _ in d["categories"]]
    # the record names the same domains
    _, tables = record(ridge)
    head = next(t for t in tables if t[0][0] == "Domain")
    for row in head[1:-1]:
        assert row[0] in {f"{d['key']} {d['label']}" for d in page.values()}
    # each domain names things to look for, from public sources, and none is a distance
    for d in page.values():
        assert len(d["look"]) >= 3 and d["study"] and d["sources"] and not re.search(r"\d\s?k?m\b", " ".join(d["look"]) + d["study"]), d["key"]


def test_the_names_of_the_stages_and_of_the_land_figures():
    """"Environmental studies" are what is ruled out, on every screen, in every guide and in every file; the old names are gone."""
    files = [f for r in ("bohemian_wind", "docs") for f in (REPO / r).rglob("*") if f.suffix in (".py", ".js", ".html", ".md", ".json", ".css") and "vendor" not in f.parts]
    assert len(files) > 150
    for f in files:
        text = f.read_text(encoding="utf-8")
        for m in re.finditer(r"environmental studies", text, re.I):
            near = text[max(0, m.start() - 80):m.end() + 80]
            assert re.search(r"what they rule out|say something else|what is ruled out", near), (f.name, near)
        assert not re.search(r"takes alone|energy alone (?!does not choose|the test)", text, re.I), f.name
    assert dict((k, t) for k, t, _ in modules.ENVIRONMENT_PARTS)["there"] == "Baseline studies: what is there"
    everything = [i for _, _, items in modules.ENVIRONMENT_PARTS for i in items]
    assert everything == list(modules.get("environment")["items"]) and len(everything) == len(set(everything)) and set(modules.ENVIRONMENT_WORDS) == {k for k, _, _ in modules.ENVIRONMENT_PARTS}


def test_no_word_of_a_verdict_on_the_pages_own_text():
    """The page's own words, as they stand in its scripts, its lists and its data."""
    for f in ("app/static/parts.js", "app/static/baseline.js", "environment/domains.json", "environment/reviewer_questions.json", "environment_page.py", "standards.py", "reports/restrictions_record.py"):
        text = (REPO / "bohemian_wind" / f).read_text(encoding="utf-8")
        bad = [w for w in words_against_us(text) if not re.search(r"no verdict|gives no|bankable energy yield", w)]
        assert not bad, (f, bad[:3])


def test_the_site_baseline_record_names_its_format_and_the_distances_not_known(ridge):
    from docx import Document
    d = Document(str(ridge.folder / reporting.create(ridge, "site_baseline", log=quiet)["files"][0]))
    text = "\n".join([q.text for q in d.paragraphs] + [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows])
    a = baselines.assessment(ridge)[0]
    assert "Format | 2: " in text and f"{a['not_known']['n']} distances not known" in text and "Airport or airstrip: distance not known, ask the civil aviation authority" in text


def test_a_home_is_named_in_words_beside_the_four_numbers(ridge):
    """As everywhere on the page: what it is called or what it is, where it is, and its ID."""
    from bohemian_wind import standards
    ridge.run("layout", log=quiet)
    ridge.run("environment", log=quiet)
    rows = {q["key"]: q for q in standards.numbers(ridge)}
    assert re.search(r"The nearest of \d+ mapped places is .+ of the middle of the site \(\w+\), [\d,]+ m from T\d+", rows["setback"]["why"])
    assert rows["flicker_year"]["named"] and all(re.search(r" of the middle of the site \(\w+\)$", n["place"]) and n["turbines"] for n in rows["flicker_year"]["named"])


def test_the_stage_the_marks_and_the_foundation_are_settings_and_no_plan(ridge):
    baselines.set_stage(ridge, "5")
    baselines.set_soon_days(ridge, "30")
    baselines.set_foundation(ridge, "9,5")
    a = baselines.assessment(Project.open(ridge.folder))[0]
    assert a["register"]["stage_text"] == R.STAGES[5] and a["register"]["soon_days"] == 30 and Project.open(ridge.folder).foundation_m() == 9.5
    baselines.set_stage(ridge, "")
    baselines.set_foundation(ridge, "")
    assert baselines.assessment(ridge)[0]["register"]["stage"] is None and ridge.foundation_m() is None
    for bad in (lambda: baselines.set_foundation(ridge, "400"), lambda: baselines.set_soon_days(ridge, "x"), lambda: baselines.set_stage(ridge, "99")):
        with pytest.raises(Exception, match="number|stage"):
            bad()
