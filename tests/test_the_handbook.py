"""The handbook says what the program does: its lists and its numbers come from the code, and every name, link and button in it is there."""
import html
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "tools"), str(ROOT / "tests")]
import handbook  # noqa: E402
from bohemian_wind import definitions, mcp, models, reporting, standing, tasks, toolbox  # noqa: E402
from bohemian_wind.energy import budget  # noqa: E402

CHAPTERS = sorted((ROOT / "docs" / "handbook").glob("*.md"))


@pytest.fixture(scope="module")
def book():
    return handbook.Book()


@pytest.fixture(scope="module")
def page(book):
    return book.page()


def said(book, name: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", book.pages[name].html))


def test_every_link_and_every_name_of_the_code_is_there(book):
    assert book.troubles == []


def test_a_name_that_is_gone_is_found():
    gone = handbook.missing_names("<code>energy.budget.no_such_thing</code><code>toolbox/not_there.py</code><code>energy.budget.Z90</code><code>project.json</code>")
    assert gone == ["energy.budget.no_such_thing is not in the program", "toolbox/not_there.py is not there"]


def test_the_lists_hold_everything_the_program_has(book):
    tools = said(book, "lists.tools")
    for t in toolbox.tools():
        assert f'id="tool-{t.key}"' in book.pages["lists.tools"].html
        assert t.title in tools and all(p.key in tools for p in t.params), t.key
    assert all(m["name"] in said(book, "lists.models") for m in models.catalogue())
    assert all(r[1] in said(book, "lists.reports") for r in reporting.REPORTS)
    assert all(t["name"] in said(book, "lists.assistant") for t in mcp.TOOLS)
    assert all(t["title"] in said(book, "lists.tasks") for t in tasks.TASKS)
    assert all(standing.PARTS[k][0] in said(book, "lists.rests") for ks in standing.READS.values() for k in ks)


def test_every_page_of_the_documents_that_explains_a_method_is_in_it(book):
    for f in (ROOT / "docs" / "methods").glob("*.md"):
        assert f.name == "README.md" or f"methods/{f.name}" in book.pages, f.name


def test_the_numbers_come_from_the_code(book, monkeypatch):
    text = said(book, "handbook/03-how-the-numbers-are-made.md")
    assert f"{budget.Z90:g}" in text and "8,766 hours" in text and f"{definitions.start('steepest_road'):g} %" in text and "{{" not in text
    monkeypatch.setattr(budget, "Z90", 9.87)
    assert handbook.filled("{{energy.budget.Z90}}", book.lists) == "9.87"
    with pytest.raises(AttributeError):
        handbook.filled("{{energy.budget.GONE}}", book.lists)


def test_the_chapters_name_buttons_and_pages_that_are_there():
    """What stands in italics in the chapters for the user is a name on the screen."""
    screens = " ".join(f.read_text(encoding="utf-8") for f in (ROOT / "bohemian_wind" / "app" / "static").glob("*.[jh]*"))
    known = screens + " ".join([t["title"] + t["workspace"] for t in tasks.TASKS] + [t.title for t in toolbox.tools()] + [r[1] for r in reporting.REPORTS] + list(tasks.LEVEL_NAMES.values()))
    from bohemian_wind import modules
    known = (known + " ".join(modules.title(i) for t in tasks.TASKS for lv in tasks.LEVELS for i in t[lv] if not i.startswith("tool:"))).lower()
    free = {"adigala, ethiopia", "present value"}                # a demonstration, and a word that the chapter explains
    for f in CHAPTERS[:5]:
        for name in re.findall(r"(?<![\\w*])\*([^*\n]+)\*(?![\\w*])", f.read_text(encoding="utf-8")):
            assert name.lower() in known or name.lower() in free, f"{f.name}: {name}"


def test_it_stands_alone_and_carries_its_notice(page):
    assert handbook.html.escape(handbook.NOTICE) in page and "<script src" not in page and "<link" not in page
    assert not re.search(r'(?:src|href)="(?!#|https://|mailto:|data:)', page), "something is fetched from beside the page"
    assert not re.search(r'<img[^>]+src="http', page)
    ids = re.findall(r'\bid="([^"]+)"', page)
    assert len(ids) == len(set(ids)), "two places have one name"


def test_it_is_built_by_one_command(tmp_path):
    out = tmp_path / "book.html"
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "handbook.py"), str(out)], capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert out.stat().st_size > 500_000
    assert subprocess.run([sys.executable, str(ROOT / "tools" / "handbook.py"), "--check"], capture_output=True, timeout=300).returncode == 0


@pytest.mark.screen
def test_it_is_searched_and_read_on_a_screen_and_on_a_phone(page, tmp_path):
    import on_screen
    f = tmp_path / "book.html"
    f.write_text(page, encoding="utf-8")
    with on_screen.browser() as b:
        for w, h in ((1366, 860), (390, 800)):
            p = b.new_page(viewport={"width": w, "height": h})
            faults = []
            p.on("pageerror", lambda e, faults=faults: faults.append(str(e)))
            p.goto(f.as_uri())
            assert p.locator("article:visible h1").inner_text() == "Begin here"
            p.fill("#q", "break-even tariff")
            assert p.locator("#found li").count() >= 3
            p.locator("#found a", has_text="Cost of energy and break-even tariff").first.click()
            p.wait_for_selector("#tool-project_economics", state="visible")                      # the page turns a moment after the click
            assert p.locator("article:visible").count() == 1 and p.input_value("#q") == ""
            p.fill("#q", "zzzz")
            assert "Nothing found" in p.locator("#found").inner_text()
            p.goto(f.as_uri() + "#workflow")
            assert p.evaluate("document.documentElement.scrollWidth <= innerWidth") and not faults
            p.close()
