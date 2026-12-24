"""The pages: every link and picture leads somewhere, and the figures the pages quote are the ones in the published tables."""
import csv
import re
import statistics
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
PAGES = [p for p in [*REPO.glob("*.md"), *(REPO / "docs").rglob("*.md"), *(REPO / "tools").rglob("*.md")] if p.is_file()]
TABLES = REPO / "tools" / "public_mast_tests"
LINK = re.compile(r"\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)|(?:href|src)=\"([^\"]+)\"")


def anchor(title: str) -> str:
    """The name GitHub gives a heading: lower case, spaces to dashes, everything but letters, digits, dashes and underscores gone."""
    plain = re.sub(r"[`*]|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", title).strip().lower()
    return re.sub(r"[^\w\- ]", "", plain).replace(" ", "-")


def anchors(page: Path) -> set:
    text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
    return {anchor(m) for m in re.findall(r"^#{1,6}\s+(.+?)\s*$", text, re.M)}


@pytest.mark.parametrize("page", PAGES, ids=lambda p: str(p.relative_to(REPO)))
def test_every_link_inside_the_repository_leads_somewhere(page):
    text = re.sub(r"```.*?```", "", page.read_text(encoding="utf-8"), flags=re.S)
    dead = []
    for a, b in LINK.findall(text):
        to = a or b
        if re.match(r"[a-z]+:", to):
            continue
        path, _, frag = to.partition("#")
        target = (page.parent / path).resolve() if path else page
        if not target.exists():
            dead.append(to)
        elif frag and target.suffix == ".md" and frag not in anchors(target):
            dead.append(f"{to} (no such heading)")
    assert not dead, dead


def _rows(name):
    with open(TABLES / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def _mae(rows, key):
    return statistics.mean(abs(float(r[key])) for r in rows)


def test_the_figures_on_the_pages_are_those_of_the_published_tables():
    page = (REPO / "docs" / "validation" / "public-masts.md").read_text(encoding="utf-8")
    masts, pairs, runs = _rows("extrapolation.csv"), _rows("pairs.csv"), _rows("runs.csv")
    assert len(masts) == len(runs) == 47 and len(pairs) == 10 and len({r["sha256"] for r in masts}) == 47
    e, fixed = _mae(masts, "error_pct"), _mae(masts, "fixed_exponent_error_pct")
    m, none = _mae(pairs, "error_pct"), _mae(pairs, "no_model_error_pct")
    assert f"**{e:.1f} %** | {fixed:.1f} % with a fixed exponent" in page and f"**{m:.1f} %** | {none:.1f} % carrying it unchanged" in page
    assert f"{sum(abs(float(r['error_pct'])) <= 2 for r in masts)} of 47 masts within 2 %" in page
    for r in masts:                                                      # every mast is on the page with its own figure
        assert re.search(rf"\| {re.escape(r['mast'])} \| [\d,]+ \| {float(r['measured_ms']):.2f} \| {float(r['predicted_ms']):.2f} \|", page), r["mast"]
    first = [r for r in runs if r["error_first_run_pct"]]                 # and the run that failed stays there
    assert len(first) == 37 and f"**{_mae(first, 'error_first_run_pct'):.2f}** (fails)" in page and _mae(first, "error_first_run_pct") > 2
    about = (REPO / "docs" / "about.md").read_text(encoding="utf-8")
    assert f"mean error **{e:.1f} %** on 47 masts, against {fixed:.1f} %" in about and f"mean error **{m:.1f} %**, against {none:.1f} % with no model" in about
    assert f"| {e:.1f} % |" in (REPO / "README.md").read_text(encoding="utf-8")


def test_the_notices_stand_on_the_pages_that_give_results():
    for page in ("README.md", "docs/about.md", "docs/validation.md", "docs/validation/public-masts.md", "docs/turbine-cost-scenarios.md", "CHANGELOG.md"):
        text = (REPO / page).read_text(encoding="utf-8")
        assert "[COMPLIANCE]" in text, page
    for page in ("README.md", "docs/about.md"):
        assert re.search(r"[Nn]o model has been independently reviewed yet", (REPO / page).read_text(encoding="utf-8")), page
    assert "not a bankable" not in (REPO / "README.md").read_text(encoding="utf-8")


def test_the_two_turbine_prices_are_called_illustrative_scenarios_and_add_up():
    page = (REPO / "docs" / "turbine-cost-scenarios.md").read_text(encoding="utf-8")
    assert "**illustrative scenarios**" in page and "They are not quotes" in page
    mw, gwh, crf = 20.7, 49.0622, 0.08 * 1.08 ** 25 / (1.08 ** 25 - 1)
    for turbine in (1.2, 1.0, 0.6, 0.5, 0.4):
        tariff = (((turbine + 0.5) * mw + 5) * 1e6 * crf + 45000 * mw) / gwh / 1000
        assert re.search(rf"\| {turbine}[^|]* \| {tariff:.1f} \|", page), (turbine, tariff)


def test_the_privacy_page_names_every_service_the_program_can_ask():
    """Every address in the program that is not its own window, an XML name or a link for the reader stands on the page."""
    import re
    page = (REPO / "docs" / "privacy.md").read_text(encoding="utf-8")
    said = {"s3.amazonaws.com": "elevation-tiles-prod", "esa-worldcover.s3.eu-central-1.amazonaws.com": "esa-worldcover", "dataforgood-fb-data.s3.amazonaws.com": "dataforgood-fb-data",
            "power.larc.nasa.gov": "power.larc.nasa.gov", "overpass-api.de": "Overpass", "overpass.openstreetmap.fr": "Overpass", "overpass.private.coffee": "Overpass",
            "raw.githubusercontent.com": "README on GitHub", "bfppub.blob.core.windows.net": "Azure storage", "minedbuildings.z5.web.core.windows.net": "Azure storage",
            "tile.openstreetmap.org": "tile.openstreetmap.org",
            "www.openstreetmap.org": "opens in your browser when you press it"}                         # the credit on the map: a link
    no_request = {"www.opengis.net", "www.w3.org", "github.com", "localhost", "127.0.0.1", "schemas.openxmlformats.org"}     # names and links
    found = set()
    for f in [*(REPO / "bohemian_wind").rglob("*.py"), *(REPO / "bohemian_wind" / "app" / "static").glob("*.js")]:
        if "vendor" not in f.parts:
            found |= set(re.findall(r"https?://([a-z0-9][a-z0-9.-]*\.[a-z0-9]+)", f.read_text(encoding="utf-8")))
    unknown = sorted(h for h in found - no_request if h not in said)
    assert not unknown, f"not on the privacy page, or not in this list: {unknown}"
    assert all(said[h] in page for h in found & set(said))
