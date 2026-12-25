"""Reports belong to the user who made them: no output names the maker of the program as the preparer, the user's own
name goes where a preparer's name belongs, and a project from an earlier version reads the same afterwards."""
import json
import re
import shutil
import sys
import zipfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import APP_NOTICE, DISCLAIMER, baselines, demos, issuer, notices, reporting, workflows  # noqa: E402
from bohemian_wind.project import Project, ProjectError  # noqa: E402

COMPANY = "Bohemian Renewables"
NAME, ORGANISATION = "Amina Example", "Example Wind Cooperative"
quiet = lambda m: None  # noqa: E731


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(issuer, "home", lambda: tmp_path / "home")
    return tmp_path / "home"


@pytest.fixture()
def logo(tmp_path):
    from PIL import Image
    f = tmp_path / "my logo.jpg"
    Image.new("RGB", (900, 200), (20, 90, 160)).save(f)
    return f


def _texts(folder: Path):
    """Every text in every file of a folder: Word, Excel and Google Earth files are opened, pictures are not read."""
    for f in sorted(folder.rglob("*")):
        if not f.is_file():
            continue
        if f.suffix.lower() in (".docx", ".xlsx", ".kmz", ".zip"):
            with zipfile.ZipFile(f) as z:
                for n in z.namelist():
                    if n.lower().endswith((".xml", ".rels", ".kml", ".txt", ".html")):
                        yield f"{f.relative_to(folder)}!{n}", z.read(n).decode("utf-8", "replace")
        elif f.suffix.lower() in (".html", ".txt", ".csv", ".json", ".geojson", ".kml", ".md", ".prj", ".log"):
            yield str(f.relative_to(folder)), f.read_text(encoding="utf-8", errors="replace")


def test_every_notice_is_in_one_place_and_keeps_its_two_limits():
    root = Path(notices.__file__).parent
    for n in (APP_NOTICE, DISCLAIMER, notices.ESTIMATE_NOTE, notices.HOURLY_NOTE):
        assert "accredited or bankable" in n and "must not be used for financing decisions" in n, n
        assert COMPANY not in n and "prepared by the user with Bohemian Wind, free open-source software" in n
    for n in (notices.FOOT, notices.MAP_FOOT):
        assert n.endswith("Not an accredited or bankable assessment.") and COMPANY not in n
    for f in root.rglob("*.py"):
        text = f.read_text(encoding="utf-8")
        if f.name not in ("notices.py", "__init__.py"):
            assert COMPANY not in text, f"{f.name} names the company: a user's output must not"
    for was, now in notices._OLD:
        assert COMPANY in was and COMPANY not in now and notices.refresh(was) == now


def test_the_word_template_claims_nothing():
    from bohemian_wind.reports import kit
    with zipfile.ZipFile(kit.TEMPLATE) as z:
        assert not [n for n in z.namelist() if n.startswith("word/media/")]                # no logo of anybody's
        for n in z.namelist():
            text = z.read(n).decode("utf-8", "replace")
            assert COMPANY not in text and "may be copied" not in text and "prior consent" not in text, n


def test_no_output_of_a_demonstration_names_the_company_and_the_users_name_is_where_it_belongs(home, logo, tmp_path, monkeypatch):
    """Every output of one demonstration, made without a name and then with an invented one."""
    from docx import Document
    from test_workflows import _site_check_run
    from test_works_report import chain_run
    import socket

    def refuse(*a, **k):
        raise OSError("no internet in this test")
    monkeypatch.setattr(socket, "create_connection", refuse)
    p = demos.create("png-launakalana", tmp_path / "Launakalana", log=quiet)
    for step in ("data", "longterm", "map"):
        p.run(step, log=quiet)
    m = p.site()                                                                              # a small invented baseline, for its own record
    baselines.draw_area(p, [[m["lat"] + a, m["lon"] + b] for a, b in ((-0.03, -0.04), (-0.03, 0.04), (0.03, 0.04), (0.03, -0.04))])
    baselines.add_feature(p, {"kind": "point", "coords": [[m["lat"] + 0.028, m["lon"] + 0.038]], "category": "house", "name": "Farm (invented)", "source": "Field visit"})
    for step in ("layout", "environment"):
        p.run(step, log=quiet)
    workflows.run_one(p, "compare", log=quiet)
    _site_check_run(p)
    chain_run(p)
    figures = json.dumps({k: p.result(k) for k in ("data", "longterm", "map", "layout", "environment")}, default=str, sort_keys=True)

    def write_all():
        return {k: reporting.create(p, k, log=quiet)["files"] for k in reporting.KEYS}
    files = write_all()
    for where, text in _texts(p.folder):
        assert COMPANY not in text, where
        assert "may be copied" not in text, where
    first = {k: p.folder / v[0] for k, v in files.items()}
    for k, f in first.items():
        if f.suffix == ".docx":
            d = Document(str(f))
            assert d.core_properties.author == issuer.NOT_NAMED
            assert issuer.NOT_NAMED in [q.text for q in d.paragraphs[:12]] and "BR-" not in " ".join(q.text for q in d.paragraphs)
        else:
            assert issuer.NOT_NAMED in f.read_text(encoding="utf-8"), k

    issuer.save(p, {"name": NAME, "organisation": ORGANISATION, "logo": str(logo), "prefix": "EWC-", "footer": "Kisumu. Share freely."})
    files = write_all()
    for where, text in _texts(p.folder):
        assert COMPANY not in text, where
    for k, v in files.items():
        f = p.folder / v[0]
        if f.suffix == ".docx":
            d = Document(str(f))
            assert d.core_properties.author == f"{NAME}, {ORGANISATION}"
            cover = [q.text for q in d.paragraphs[:12]]
            assert f"Prepared by {NAME}, {ORGANISATION}" in cover and any(t.startswith("EWC-") for t in cover)
            assert "Kisumu. Share freely." in [q.text for q in d.sections[0].footer.paragraphs]
            with zipfile.ZipFile(f) as z:
                heads = [n for n in z.namelist() if re.match(r"word/header\d\.xml", n)]
                assert heads and all("<pic:pic" in z.read(n).decode("utf-8") for n in heads)   # the user's logo, first page and the rest
                body = z.read("word/document.xml").decode("utf-8")
            assert body.count(NAME) >= 2 and "Prepared by" in body                             # the cover and the document control
            if k != "wind_resource":
                about = {"works_costs": "access roads", "site_baseline": "land left", "restrictions_record": "the land left"}.get(k, "wind")
                assert re.search(rf"{about}[^<]*\. Prepared by {NAME}", body), k               # under a map
        else:
            html = f.read_text(encoding="utf-8")
            assert f"{NAME}, {ORGANISATION}" in html and issuer.NOT_NAMED not in html, k
    assert (p.folder / files["environment"][0]).with_name("logo.png").is_file()
    after = json.dumps({k: p.result(k) for k in ("data", "longterm", "map", "layout", "environment")}, default=str, sort_keys=True)
    assert after == figures and all(p.status(k) == "done" for k in ("data", "longterm", "map", "layout", "environment"))


def test_the_details_are_kept_in_the_project_and_remembered_for_the_next(home, logo, tmp_path):
    a = Project.create(tmp_path / "a", "First", -5, 35)
    assert issuer.who(issuer.details(a)) == issuer.NOT_NAMED and not issuer.named(issuer.details(a))
    issuer.save(a, {"name": f"  {NAME} ", "logo": str(logo)})
    assert issuer.details(Project.open(a.folder))["name"] == NAME
    b = Project.create(tmp_path / "b", "Second", -5, 35)
    got = issuer.details(b)                                                                   # the next project starts with them
    assert got["name"] == NAME and Path(got["logo"]).is_file()
    issuer.save(b, {"name": "Someone Else"}, remember=False)
    assert issuer.details(a)["name"] == NAME and issuer.remembered()["name"] == NAME and issuer.details(b)["name"] == "Someone Else"
    assert issuer.details(b)["logo"].startswith(str(b.folder))                                 # the logo came along
    issuer.save(a, {"logo": ""})                                                               # taken away, the name stays
    assert issuer.details(a)["logo"] == "" and issuer.details(a)["name"] == NAME
    issuer.save(a, {"name": "", "organisation": ""})                                           # cleared: nobody is named
    assert issuer.who(issuer.details(a)) == issuer.NOT_NAMED
    with pytest.raises(issuer.IssuerError, match="too long"):
        issuer.save(a, {"name": "x" * 500})
    bad = tmp_path / "notes.png"
    bad.write_text("not a picture", encoding="utf-8")
    with pytest.raises(issuer.IssuerError, match="not a picture"):
        issuer.save(a, {"logo": str(bad)})
    with pytest.raises(issuer.IssuerError, match="not found"):
        issuer.save(a, {"logo": str(tmp_path / "none.png")})


def test_the_details_from_the_screen_the_command_line_and_the_assistant(home, tmp_path, monkeypatch, capsys):
    from bohemian_wind import mcp
    from bohemian_wind.app import server as srv
    monkeypatch.setattr(srv, "CONFIG", tmp_path / "config.json")
    p = Project.create(tmp_path / "p", "Site", -5, 35)
    app = srv.App()
    app.project = p
    assert app.report_details()["who"] == issuer.NOT_NAMED
    got = app.save_report_details({"name": NAME, "something_else": "ignored"})
    assert got["details"]["who"] == NAME and "something_else" not in p.s["report_details"]
    with pytest.raises(ProjectError):
        app.save_report_details({"logo": str(tmp_path / "none.png")})
    assert reporting.main([str(p.folder), "--organisation", ORGANISATION]) == 0
    assert f"Prepared by: {NAME}, {ORGANISATION}" in capsys.readouterr().out
    out = json.loads(mcp.call("reports", {"folder": str(p.folder), "details": {"organisation": ""}}))
    assert out["prepared_by"] == NAME
    js = (Path(srv.__file__).parent / "static" / "app.js").read_text(encoding="utf-8")
    assert "'/api/report-details'" in js and "detailsCard(REP.by)" in js


def test_a_project_from_an_earlier_version_shows_todays_notice(home, tmp_path):
    """The stored layout and the mast run carry the old wording: the screens and a new report read today's."""
    old_note = "Developer estimate prepared by Bohemian Renewables with open-source tools. It is not an accredited or bankable energy yield assessment and must not be used for financing decisions."
    old_find = "Data-quality screening prepared by Bohemian Renewables with open-source tools. It is not an accredited or bankable assessment and must not be used for financing decisions."
    p = Project.create(tmp_path / "old", "Old", -5, 35)
    p.s["results"]["layout"] = {"estimate_note": old_note, "uncertainty": {"p50": 1.0}, "positions": [], "at": "2026-12-01 10:00:00"}
    p.save()
    before = (p.folder / "project.json").read_text(encoding="utf-8")
    q = Project.open(p.folder)
    assert q.result("layout")["estimate_note"] == notices.ESTIMATE_NOTE and q.result("layout")["at"] == "2026-12-01 10:00:00"
    assert (p.folder / "project.json").read_text(encoding="utf-8") == before                    # opening writes nothing
    assert notices.is_notice(old_find) and notices.is_notice(DISCLAIMER) and not notices.is_notice("V4 WS 40 m: dead for 20 hours.")
    page = f"<p class='muted'>Bohemian Renewables · Bohemian Wind QC v0.3.10-dev</p><div>{old_find}</div>"
    assert COMPANY not in notices.refresh(page) and DISCLAIMER in notices.refresh(page)
    unmeasured = notices.estimate_note({"range": {}})
    assert unmeasured.startswith("An indication from a wind nobody measured") and unmeasured.endswith(notices.ESTIMATE_NOTE)
    shutil.rmtree(p.folder)
