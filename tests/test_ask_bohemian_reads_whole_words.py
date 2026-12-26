"""Ask Bohemian without any language model: whole words, one list of kinds, a question back where two fit, the restrictions
register, no verdict on compliance or approval, and the memory of the last question that only the open panel keeps.
Run: python -m pytest tests/test_ask_bohemian_reads_whole_words.py -q"""
import json
import re
import shutil
from datetime import date
from pathlib import Path

import pytest

import on_screen
import ridge_register
from bohemian_wind import assistant, baselines, demo, mcp, questions
from bohemian_wind.app import server
from bohemian_wind.project import Project

DEVELOPMENT = Path(__file__).parent / "questions" / "development.csv"
quiet = lambda m: None      # noqa: E731


@pytest.fixture(scope="module")
def plain(tmp_path_factory):
    """The invented ridge with its five calculations, all up to date."""
    p = demo.create(tmp_path_factory.mktemp("ask") / "demo-ridge", today=date(2026, 11, 18))
    for s in ("data", "longterm", "map", "layout", "environment"):
        p.run(s, log=quiet)
    return p


@pytest.fixture(scope="module")
def ridge(plain, tmp_path_factory):
    """The same with a desk baseline and a filled register."""
    p = Project.open(shutil.copytree(plain.folder, tmp_path_factory.mktemp("register") / "demo-ridge"))
    baselines.start_desk(p, demo.map_answer(), log=quiet)
    ridge_register.fill(p)
    return p


def files(folder: Path) -> dict:
    return {str(f.relative_to(folder)): (f.stat().st_mtime_ns, f.stat().st_size) for f in folder.rglob("*") if f.is_file()}


def test_words_are_whole_words():
    for q in ("Kuna turbini ngapi?", "The gaping hole in my shoe", "What is a gridlock?", "I like flickering candles on a cake", "Batman"):
        assert questions.read(q).kind is None and not questions.read(q).either, q
    assert questions.read("Which gaps are left?").kind == "missing" and questions.read("curtailment").kind == "losses"
    assert questions.read("What does a turbin cost?").kind == "cost" and questions.spelt("the anemomter and the restrictons") == "the anemometer and the restrictions"


def test_every_kind_stands_in_one_list_with_a_line_and_an_answer():
    keys = [k.key for k in questions.KINDS]
    assert len(keys) == len(set(keys)) == 32 and set(keys) == set(assistant.handlers())
    assert all(k.says.endswith(".") and len(k.says) < 120 and k.name == k.name.strip() for k in questions.KINDS)
    assert {b for k in questions.KINDS for b in k.beats} <= set(keys)
    assert f"The assistant gets {'twenty' if len(mcp.TOOLS) == 20 else len(mcp.TOOLS)} tools" in mcp.__doc__


def test_the_development_questions_are_read_right_and_the_score_counts_what_it_should(tmp_path):
    said = []
    assert assistant.main(["--score", str(DEVELOPMENT), "--sheet", str(tmp_path / "sheet.csv")], said.append) == 0
    got = questions.score(DEVELOPMENT)
    n = sum(got["all"].values())
    assert n >= 400 and got["all"][questions.RIGHT] >= 0.88 * n and got["all"][questions.OTHER] <= 0.02 * n, said[0]          # as read when this was written: a change that reads fewer is a step back
    assert got["by_group"]["asks for a verdict"][questions.RIGHT] == sum(got["by_group"]["asks for a verdict"].values()) >= 40        # not one slips through
    assert len((tmp_path / "sheet.csv").read_text(encoding="utf-8").splitlines()) == n + 1 and "By language" in said[0]
    o = questions.outcome
    assert [o("noise", "noise"), o("noise", "none"), o("noise", "homes"), o("noise", "none", ("noise", "homes")), o("noise", "none", ("cost", "homes"))] == [questions.RIGHT, questions.UNKNOWN, questions.OTHER, questions.ASKED, questions.OTHER]
    assert [o("a+b", "none", ("b", "a")), o("a+b", "a"), o("a|b", "b"), o("none", "cost")] == [questions.RIGHT, questions.ONE_OF_TWO, questions.RIGHT, questions.OTHER]


def test_where_two_kinds_fit_it_asks_and_answers_nothing(ridge):
    r = assistant.ask(ridge, "What are the noise and the shadow flicker at the homes?")
    assert r["intent"] == "which_kind" and r["answer"].startswith("Did you mean ") and r["answer"].endswith("?") and not r["figures"] and not re.search(r"\d", r["answer"])
    assert {c["kind"] for c in r["choices"]} == {"noise", "flicker"} and all(c["name"] and c["says"] for c in r["choices"])
    chosen = assistant.ask(ridge, r["question"], kind="flicker")
    assert chosen["intent"] == "flicker" and chosen["figures"] and not chosen["choices"] and "You chose" in chosen["how"]
    with pytest.raises(assistant.AskError):
        assistant.ask(ridge, r["question"], kind="anything")


def test_a_question_that_follows_is_read_with_the_one_before_and_never_guessed(plain):
    pos = plain.result("layout")["positions"]
    a, b = pos[0]["id"], pos[1]["id"]
    first = assistant.ask(plain, f"Why is {a} producing less?")
    before = {"kind": first["intent"], "turbines": first["turbines"]}
    assert first["turbines"] == [a]
    r = assistant.ask(plain, f"And {b}?", before=before)
    assert r["intent"] == "turbine_low" and b in r["answer"] and r["turbines"] == [b] and "Read with the question before" in r["how"]
    r = assistant.ask(plain, "What if I remove it?", before=before)
    assert r["intent"] == "remove" and r["proposal"]["remove"] == [a]
    assert assistant.ask(plain, f"And {b}?")["intent"] == "none"                                    # nothing came before: nothing is made up
    r = assistant.ask(plain, f"And {b}?", before={"kind": "energy", "turbines": []})
    assert r["intent"] == "which_kind" and {c["kind"] for c in r["choices"]} == {"turbine_low", "remove"}


def test_the_register_answers_with_its_own_counts_and_the_land_of_the_assessment(ridge):
    a, _, _ = baselines.assessment(ridge)
    reg = a["register"]
    was = files(ridge.folder)
    r = assistant.ask(ridge, "How many restrictions are in the register?")
    assert r["intent"] == "restrictions" and f"{reg['active'] + reg['disputed']} entries in force" in r["answer"] and r["figures"][0]["run"].startswith("restrictions register")
    assert f"{reg['disputed']} disputed, {reg['not_known']} with a value not known" in r["figures"][0]["text"]
    for q, n in (("Which restrictions are disputed?", reg["disputed"]), ("Which entries of the register have a value that is not known?", reg["not_known"])):
        r = assistant.ask(ridge, q)
        assert r["answer"].startswith(f"{n} entr") and "does not say that a requirement is met" in r["answer"], q
    r = assistant.ask(ridge, "How much land does each restriction take by itself?")
    rows = {x["id"]: x for x in a["restrictions"]}
    lines = [f["text"] for f in r["figures"][1:]]
    assert r["intent"] == "restrictions_land" and lines and f"{a['left_km2']:.2f} km² is left" in r["figures"][0]["text"]
    for t in lines:
        x = rows[t.split()[0]]
        assert f"by itself {x['takes_km2']:.2f} km²" in t and f"only this one {x['alone_km2']:.2f} km²" in t
    baselines._CACHE.clear()                                                                       # counted afresh, and still nothing is written
    assistant.ask(ridge, "How much land do the restrictions take all together?")
    assert files(ridge.folder) == was


def test_a_confidential_entry_is_counted_and_never_named(ridge, tmp_path):
    from bohemian_wind import register
    p = Project.open(shutil.copytree(ridge.folder, tmp_path / "copy"))
    r0 = next(r for r in register.register(p)["records"] if r["status"] == "active")
    register.put(p, {**r0, "confidential": "area", "name": "The Quiet Grove"})
    for q in ("How many restrictions are in the register?", "Which restrictions are active?", "How much land does each restriction take by itself?", "Is the site compliant?"):
        said = json.dumps(assistant.ask(p, q), ensure_ascii=False)
        assert "Quiet Grove" not in said and r0["name"] not in said, q
    assert "1 confidential entry is counted and not named here" in assistant.ask(p, "How many restrictions are in the register?")["answer"]


def test_no_verdict_on_compliance_or_approval_and_no_word_that_sounds_like_one(ridge):
    for q in ("Is the project compliant?", "Has the layout been approved?", "Does it comply with IFC PS6?", "Did the ESIA pass?", "Are we allowed to build near the river?", "Is it legal to put turbines there?", "Is the site cleared?", "Are the permits granted?"):
        r = assistant.ask(ridge, q)
        assert r["intent"] == "no_verdict" and r["answer"].startswith("No verdict:") and not r["proposal"], q
    assert assistant.ask(ridge, "Is the project compliant and bankable?")["intent"] == "not_for_banks"            # financing is refused first
    for q in ("What permits do I need?", "Which land has been cleared of trees?", "What does the register hold?", "Which tool checks an anemometer?", "Which checks did the data pass?"):
        assert not assistant.asks_for_a_verdict(q), q
    judged = re.compile(r"\b(?:compliant|approved|cleared|passed|permitted|lawful)\b", re.I)
    for q in ("How many restrictions are in the register?", "Which restrictions are active?", "Which restrictions are disputed?", "How much land do the restrictions take all together?"):
        r = assistant.ask(ridge, q)
        own = r["answer"] + " ".join(f["text"] for f in r["figures"][:1])
        assert not judged.search(own), (q, judged.search(own))


def test_the_connector_hands_back_the_two_kinds_and_takes_the_one_that_was_meant(ridge):
    ask = lambda **a: json.loads(mcp.call("ask_bohemian", {"folder": str(ridge.folder), **a}))      # noqa: E731
    q = "What are the noise and the shadow flicker at the homes?"
    assert {c["kind"] for c in ask(question=q)["choices"]} == {"noise", "flicker"} and ask(question=q, kind="noise")["intent"] == "noise"


@pytest.mark.screen
def test_the_panel_asks_back_with_two_buttons_and_remembers_only_while_it_is_open(plain, tmp_path):
    ridge = plain
    with on_screen.browser() as chrome, on_screen.Program(tmp_path / "user", ridge.folder) as app:
        page = on_screen.page_of(chrome, app.url)
        if not page.locator("#ask-in").count():
            page.click('[data-top="ask"]')

        def put(q):
            page.fill("#ask-in", q)
            with page.expect_response(lambda r: r.url.endswith("/api/ask")):
                page.click(".ask-form button")
            page.wait_for_selector("#ask-in:not([disabled])")
            return page.locator(".ask-q").last
        said = put("What are the noise and the shadow flicker at the homes?")
        two = said.locator("[data-ask-kind]")
        assert two.count() == 2 and {two.nth(i).inner_text() for i in (0, 1)} == {"Noise at homes", "Shadow flicker"}
        with page.expect_response(lambda r: r.url.endswith("/api/ask")):
            two.filter(has_text="Shadow flicker").click()
        page.wait_for_selector("#ask-in:not([disabled])")
        assert "hours a year" in page.locator(".ask-q").last.inner_text() and not page.locator("[data-ask-kind]").count()
        pos = ridge.result("layout")["positions"]
        put(f"Why is {pos[0]['id']} producing less?")
        assert "Read with the question before" in put(f"And {pos[1]['id']}?").inner_text()
        page.click("#ask-in")
        page.keyboard.type("Why is ")
        page.click('[data-tab="guide"]')
        page.click('[data-tab="inspect"]')                                                             # the panel drawn again keeps what was typed
        assert page.input_value("#ask-in") == "Why is "
        page.locator(".ask-kinds summary").click()
        assert page.locator(".ask-kinds li").count() == 32
        page.reload()
        page.wait_for_selector("#ask-in")
        assert "did not recognise" in put(f"And {pos[1]['id']}?").inner_text()                     # a new page knows nothing of the last question


def test_the_route_passes_on_what_came_before_and_keeps_nothing(ridge, monkeypatch, tmp_path):
    monkeypatch.setattr(server, "CONFIG", tmp_path / "config.json")
    got = {}
    monkeypatch.setattr(assistant, "ask", lambda p, q, model=None, before=None, kind=None: got.update(q=q, model=model, before=before, kind=kind) or {"intent": "x"})
    app = server.App.__new__(server.App)
    app.need_project = lambda: ridge
    app.ask({"question": "And T02?", "before": {"kind": "turbine_low", "turbines": ["T01"]}, "kind": ""})
    assert got == {"q": "And T02?", "model": None, "before": {"kind": "turbine_low", "turbines": ["T01"]}, "kind": None} and not (tmp_path / "config.json").exists()


def test_the_file_of_questions_is_kept_with_the_program_and_a_missing_one_is_named(tmp_path):
    root = Path(__file__).resolve().parents[1]
    keep = (root / ".gitignore")
    if keep.is_file():                                               # tables are kept out of the repository unless they are named
        assert f"!{DEVELOPMENT.relative_to(root).as_posix()}" in keep.read_text(encoding="utf-8").splitlines()
    said = []
    assert assistant.main(["--score", str(tmp_path / "none.csv")], said.append) == 2 and "No file of questions" in said[0]
