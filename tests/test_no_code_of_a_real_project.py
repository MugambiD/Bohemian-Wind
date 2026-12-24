"""An example that names a project names an invented one. Project codes are written as two letters of a country, sometimes an H, and
three digits, with a space between at times; met masts as MM and four digits. Nothing of that form stands in the program, its documents or its tests, apart from
codes that no project can have: XX is no country, and MM0000 no mast."""
import re
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
CODE = re.compile(r"(?<![A-Za-z0-9])(?:[A-Z]{2}H? ?\d{3}|MM ?\d{4})(?![0-9A-Za-z])")
INVENTED = re.compile(r"XXH? ?\d{3}|MM ?0000")
READ = {".py", ".md", ".js", ".html", ".css", ".yml", ".yaml", ".toml", ".txt", ".iss", ".bat", ".ps1", ".json", ".cff", ".xml", ".svg"}


def files() -> list:
    out = []
    for f in REPO.rglob("*"):
        parts = f.relative_to(REPO).parts
        if f.suffix.lower() in READ and f.is_file() and not {"vendor", "node_modules", "build", "dist"} & set(parts) and not any(p.startswith(".") and p != ".github" for p in parts):
            out.append(f)
    return out


def test_no_file_names_a_project_by_its_code():
    found, read = [], files()
    assert len(read) > 200 and any(f.name == "site-baseline.md" for f in read) and any(f.name == "test_baseline.py" for f in read)
    for f in read:
        for m in CODE.finditer(f.read_text(encoding="utf-8", errors="replace")):
            if not INVENTED.fullmatch(m.group(0)):
                found.append(f"{f.relative_to(REPO).as_posix()}: a code of {len(m.group(0))} letters and digits")      # not the code itself: this may be read in public
    assert not found, found[:20]


def test_the_form_is_known_wherever_it_stands():
    q = "".join                                        # put together here, so that this file holds none itself
    for text in (q(["2026_", "KE", "123", "_Baseline"]), q(["the project ", "ZM", "H", "004", "."]), q(["MM", "1234", " data"]), q(["for ", "ZM", " 004!"])):
        assert [m for m in CODE.finditer(text) if not INVENTED.fullmatch(m.group(0))], text
    assert not [m for m in CODE.finditer("20260610_XX001_Baseline2, MM0000_Daily, IEC 61400, UTM36, CR1000X, SHA256") if not INVENTED.fullmatch(m.group(0))]
