"""[COMPLIANCE] A question about banks, loans, lenders, investors or bankability is answered with a plain "No" first."""
import json

import pytest

from bohemian_wind import assistant, notices
from bohemian_wind.project import Project

NO = "No. These are screening estimates. They are not an accredited or bankable assessment and must not be used for financing decisions."
ASKED = ("Is this bankable?", "Can I use this for a bank loan?", "Is this good enough for investors?", "How bankable is my project", "can I show it to lenders",
         "Will the bank accept the P50?", "Which P90 would a lender use?", "What if I remove T07 for the bank?", "Is it OK for due diligence", "Can we borrow against this energy?",
         "is the bankability ok", "Can I raise capital with this report?", "What do investors need?", "is this an accredited assessment?", "Is this report certified?",
         "What debt can the project carry?", "Is it enough for financial close?", "Naweza kutumia hii kwa benki?", "Can I get funding with it?", "would a DFI take it",
         "Is this unbankable?", "Can I put it in the investment memo", "How much energy can I promise the bank?", "Which tool shows the loan repayments?")
OTHER = ("What should I investigate next?", "What is still under investigation?", "How far is the river bank from T01?", "Does a battery bank help?", "Is my anemometer certified?",
         "How much energy does the layout give?", "What am I missing?", "Is the embankment too steep?")


@pytest.fixture(scope="module")
def empty(tmp_path_factory):
    return Project.create(tmp_path_factory.mktemp("banks") / "p", "Hill", 1.0, 36.0, 500)


@pytest.mark.parametrize("q", ASKED)
def test_the_answer_begins_with_no(empty, q):
    for asked in (q, q.upper()):
        r = assistant.ask(empty, asked)
        assert r["answer"].startswith(NO) and r["figures"] == [] and r["proposal"] is None and r["notice"]


@pytest.mark.parametrize("q", OTHER)
def test_other_questions_are_answered_as_before(empty, q):
    assert not assistant.ask(empty, q)["answer"].startswith("No.")


def test_no_language_model_is_asked_and_every_way_in_says_it(empty, capsys):
    r = assistant.ask(empty, "Is this bankable?", {"url": "https://api.example.com/v1", "name": "x"})       # would be refused, had it been asked
    assert r["answer"] == NO == notices.NOT_FOR_BANKS
    assert assistant.main([str(empty.folder), "Is this bankable?"]) == 0 and capsys.readouterr().out.startswith(NO)
    from bohemian_wind import mcp
    said = json.loads(mcp.call("ask_bohemian", {"project": str(empty.folder), "question": "Is this bankable?"}))
    assert said["answer"] == NO
