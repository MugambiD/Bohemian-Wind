"""The Windows setup program: its texts and its lists, checked wherever the tests run (the setup program itself is
built, installed and removed on the build server by packaging/windows/check.py).

Run: python -m pytest tests/test_packaging.py -q
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

from bohemian_wind import APP_NOTICE  # noqa: E402

WIN = REPO / "packaging" / "windows"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"bw_packaging_{name}", WIN / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


build = load("build")
NOTICES = json.loads((WIN / "notices.json").read_text(encoding="utf-8"))


def test_the_notice_is_shown_before_the_installation_word_for_word():
    """[COMPLIANCE] The notice at the foot of the application must not be removed or softened: the same words are
    shown by the setup program before anything is installed, and are written into the README of the installation."""
    assert APP_NOTICE in (WIN / "before-install.txt").read_text(encoding="utf-8")
    assert build.about()[1] == APP_NOTICE


def test_every_pinned_package_has_its_licence_on_the_list_and_the_list_has_nothing_else():
    pins = [build.norm(line.split("==")[0]) for line in (WIN / "requirements.txt").read_text(encoding="utf-8").splitlines()
            if "==" in line and not line.lstrip().startswith("#")]
    assert len(pins) == len(set(pins)) > 30
    assert all(re.fullmatch(r"[A-Za-z0-9_.\-]+==[0-9][A-Za-z0-9.]*", line.strip())
               for line in (WIN / "requirements.txt").read_text(encoding="utf-8").splitlines()
               if line.strip() and not line.lstrip().startswith("#")), "every line pins one exact version"
    assert sorted(pins + ["bohemian-wind"]) == sorted(NOTICES["packages"])


def test_every_library_on_the_list_has_a_licence_a_source_and_its_text():
    names = [lib["name"] for lib in NOTICES["libraries"]]
    assert len(names) == len(set(names))
    for lib in NOTICES["libraries"]:
        assert lib["licence"] and lib["source"].startswith("http") and lib["files"], lib["name"]
        assert lib.get("text") or lib.get("where"), f"{lib['name']}: where is its licence text?"
        if lib.get("text"):
            text = (WIN / "licenses" / lib["text"]).read_text(encoding="utf-8")
            assert len(text) > 300, lib["text"]
    # the libraries whose licences ask more than keeping the notice are said so, by name
    for word in ("GCC runtime library", "GNU libiconv", "GEOS", "SpatiaLite", "FreeXL"):
        assert word in NOTICES["copyleft"]
    stated = (REPO / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    assert all(word in stated for word in ("GCC Runtime Library Exception", "GNU libiconv", "GEOS", "SpatiaLite", "FreeXL"))


def test_library_files_are_recognised_with_and_without_the_mark_wheels_add():
    assert build.library_of("geos_c-ee1211e77d58bd95402e455720af8ce9.dll")["name"] == "GEOS"
    assert build.library_of("libscipy_openblas64_-4e39871015dc1470c682dc512497ee22.dll")["name"].startswith("OpenBLAS")
    assert build.library_of("python314.dll")["name"] == "Python" and build.library_of("VCRUNTIME140_1.dll")["name"].startswith("Microsoft")
    assert build.library_of("iconv-2-ebb8d125e8964d978f001ad727bb1f6a.dll")["name"] == "GNU libiconv"
    assert build.library_of("aws-c-s3-76097067cab8c2e9e8f0917fc495bb55.dll")["name"] == "AWS Common Runtime"
    assert build.library_of("something-new.dll") is None


def fake_package(site: Path, name: str, version: str, licence: str, licence_file: bool = True) -> None:
    info = site / f"{name}-{version}.dist-info"
    info.mkdir(parents=True)
    (info / "METADATA").write_text(f"Metadata-Version: 2.4\nName: {name}\nVersion: {version}\nLicense-Expression: {licence}\n", encoding="utf-8")
    record = [f"{info.name}/METADATA,,"]
    if licence_file:
        (info / "licenses").mkdir()
        (info / "licenses" / "LICENSE.txt").write_text("the text of the licence\n", encoding="utf-8")
        record.append(f"{info.name}/licenses/LICENSE.txt,,")
    (info / "RECORD").write_text("\n".join(record) + "\n", encoding="utf-8")


def test_the_build_stops_at_a_package_nobody_read_and_at_a_licence_that_changed(tmp_path, monkeypatch):
    monkeypatch.setitem(build.NOTICES, "packages", {"alpha": "MIT", "beta": "BSD-3-Clause"})
    site = tmp_path / "ok"
    fake_package(site, "alpha", "1.0", "MIT")
    fake_package(site, "Beta", "2.1", "BSD-3-Clause", licence_file=False)
    rows = build.collect_package_notices(site, tmp_path / "licenses")
    assert [(r[0], r[1], r[4]) for r in rows] == [("alpha", "1.0", 1), ("beta", "2.1", 0)]
    assert (tmp_path / "licenses" / "packages" / "alpha-1.0" / "licenses__LICENSE.txt").is_file()
    listed = (tmp_path / "licenses" / "PACKAGES.txt").read_text(encoding="utf-8")
    assert "alpha" in listed and "BSD-3-Clause" in listed

    stranger = tmp_path / "stranger"
    fake_package(stranger, "alpha", "1.0", "MIT")
    fake_package(stranger, "beta", "2.1", "BSD-3-Clause")
    fake_package(stranger, "gamma", "0.3", "MIT")
    with pytest.raises(SystemExit, match="gamma 0.3"):
        build.collect_package_notices(stranger, tmp_path / "l2")

    changed = tmp_path / "changed"
    fake_package(changed, "alpha", "1.1", "GPL-3.0-only")
    fake_package(changed, "beta", "2.1", "BSD-3-Clause")
    with pytest.raises(SystemExit, match="alpha 1.1 declares 'GPL-3.0-only'"):
        build.collect_package_notices(changed, tmp_path / "l3")

    gone = tmp_path / "gone"
    fake_package(gone, "alpha", "1.0", "MIT")
    with pytest.raises(SystemExit, match="not in the bundle: beta"):
        build.collect_package_notices(gone, tmp_path / "l4")


def test_the_build_stops_at_a_library_file_nobody_identified(tmp_path):
    bundle = tmp_path / "bundle"
    libs = bundle / "python" / "Lib" / "site-packages" / "rasterio.libs"
    libs.mkdir(parents=True)
    (libs / "geos-353ca83806e765757ee1ac85230fad94.dll").write_bytes(b"MZ")
    (bundle / "python" / "python314.dll").write_bytes(b"MZ")
    rows = build.collect_library_notices(bundle, bundle / "licenses")
    assert {r[0] for r in rows} == {"GEOS", "Python"}
    listed = (bundle / "licenses" / "LIBRARIES.txt").read_text(encoding="utf-8")
    assert "LGPL-2.1-or-later" in listed and "libraries/GEOS.txt" in listed and (bundle / "licenses" / "libraries" / "GEOS.txt").is_file()
    (libs / "mystery.dll").write_bytes(b"MZ")
    with pytest.raises(SystemExit, match="mystery.dll"):
        build.collect_library_notices(bundle, tmp_path / "again")


def test_the_setup_script_and_its_check_agree():
    iss = (WIN / "installer.iss").read_text(encoding="utf-8")
    app_id = re.search(r"^AppId=\{(\{[0-9A-F\-]+\})$", iss, re.M).group(1)
    assert load("check").APP_ID == app_id + "_is1"
    assert '#define Start "-m bohemian_wind desktop"' in iss and iss.count("pythonw.exe") >= 4
    assert "PrivilegesRequired=lowest" in iss and "TimeStampRounding=0" in iss
    assert build.numeric_version("0.2.0-dev") == "0.2.0.0" and build.numeric_version("1.12.3") == "1.12.3.0"
    workflow = (REPO / ".github" / "workflows" / "installer.yml").read_text(encoding="utf-8")
    order = [workflow.index(x) for x in ("build.py bundle", "check.py tests", "build.py installer", "check.py installer", "upload-artifact")]
    assert order == sorted(order), "the setup program is offered only after it was tested, installed and removed"


def test_the_tests_of_the_bundle_run_side_by_side_and_none_is_lost(tmp_path, capfd):
    check, out, here = load("check"), tmp_path / "out", [str(Path(pytest.__file__).resolve().parents[1])]       # inside the bundle pytest lies in a folder of its own
    files = {"a": "def test_1(): pass\ndef test_2(): pass\n", "b": "import pytest\n@pytest.mark.skip(reason='not here')\ndef test_3(): pass\ndef test_4(): pass\n",
             "c": "import pytest\npytest.skip('nothing of this file', allow_module_level=True)\n"}
    for k, text in files.items():
        (tmp_path / f"test_{k}.py").write_text(text, encoding="utf-8")
    every = sorted(tmp_path.glob("test_*.py"))
    assert check.side_by_side(sys.executable, every, here, dict(os.environ), out, workers=2) == (3, 2)
    assert "not here" in capfd.readouterr().out                                             # what was left out is told
    (tmp_path / "test_d.py").write_text("def test_5(): assert 1 == 2, 'the reason'\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="tests failed inside the bundle"):
        check.side_by_side(sys.executable, sorted(tmp_path.glob("test_*.py")), here, dict(os.environ), out, workers=2)
    assert "the reason" in capfd.readouterr().out
    (tmp_path / "test_d.py").write_text("import os\ndef test_5(): os._exit(0)\n", encoding="utf-8")      # ended in the middle, with the code of success
    with pytest.raises(SystemExit, match="tests failed inside the bundle"):
        check.side_by_side(sys.executable, sorted(tmp_path.glob("test_*.py")), here, dict(os.environ), out, workers=2)


def test_the_setup_program_says_who_made_it_and_shows_its_logo():
    """Publisher, company and copyright in the setup program's details; every picture the script names is there,
    as a BMP that every Inno Setup 6 reads, at the sizes the wizard expects."""
    from PIL import Image
    iss = (WIN / "installer.iss").read_text(encoding="utf-8")
    for key in ("AppPublisher=", "AppCopyright=", "VersionInfoCompany=", "VersionInfoCopyright="):
        assert re.search(rf"^{key}\S", iss, re.M), key
    named = re.findall(r"\{#SourcePath\}\\([\w.-]+)", iss)
    assert {"before-install.txt", "wizard-small-100.bmp", "wizard-panel-100.bmp"} <= set(named)
    for name in named:
        assert (WIN / name).is_file(), name
    for name in (n for n in named if n.endswith(".bmp")):
        im = Image.open(WIN / name)
        assert im.format == "BMP" and im.mode == "RGB", name
        w, h = im.size
        if name.startswith("wizard-small"):
            assert w == h, name
        else:
            assert abs(w / h - 202 / 386) < 0.01, name


def test_the_store_package_manifest_its_logos_and_its_identity():
    """The Store package (build.py msix): every value of the manifest filled in, every logo it names there at the size
    Windows asks for, Partner Center's identity checked before anything is built, and the package made only after
    the setup program has been built, checked and kept."""
    from PIL import Image
    from xml.dom import minidom
    text = build.msix_manifest(build.TEST_IDENTITY, "0.3.9-dev")
    doc = minidom.parseString(text.encode("utf-8"))
    ident = doc.getElementsByTagName("Identity")[0]
    assert ident.getAttribute("Version") == "1.3.9.0" and ident.getAttribute("ProcessorArchitecture") == "x64"
    assert build.store_version("1.0.0") == "2.0.0.0" and build.store_version("0.10.2-dev") == "1.10.2.0"
    assert not build.msix_name_ok("python\\Lib\\x\\[Content_Types].xml") and not build.msix_name_ok("a\\aux.py")
    assert build.msix_name_ok("openfoam\\bin\\libstdc++-6.dll")
    app = doc.getElementsByTagName("Application")[0]
    assert app.getAttribute("Executable") == "python\\pythonw.exe"
    assert app.getAttribute("uap10:Parameters") == '-m bohemian_wind desktop'
    assert app.getAttribute("EntryPoint") == "Windows.FullTrustApplication"
    apps = doc.getElementsByTagName("Application")                       # the second entry ends a CFD run when its page does not answer
    assert [a.getAttribute("Id") for a in apps] == ["App", "StopCfd"]
    assert apps[1].getAttribute("Executable") == "python\\pythonw.exe" and apps[1].getAttribute("uap10:Parameters") == "-m bohemian_wind cfd stop --window"
    assert apps[1].getElementsByTagName("uap:VisualElements")[0].getAttribute("DisplayName") == "Bohemian Wind - stop the CFD run"
    iss = (WIN / "installer.iss").read_text(encoding="utf-8")
    assert '{#AppName} - stop the CFD run"' in iss and '"-m bohemian_wind cfd stop --window"' in iss
    named = set(re.findall(r'"(Assets\\[\w.]+\.png)"', text)) | set(re.findall(r">(Assets\\[\w.]+\.png)<", text))
    sizes = {"StoreLogo": (50, 50), "Square44x44Logo": (44, 44), "Square150x150Logo": (150, 150), "Wide310x150Logo": (310, 150)}
    assert {n.split("\\")[1][:-4] for n in named} == set(sizes)
    for n in named:
        im = Image.open(WIN / "msix" / n.replace("\\", "/"))
        assert im.size == sizes[Path(n.replace("\\", "/")).stem] and im.mode == "RGBA", n

    weird = build.msix_manifest({**build.TEST_IDENTITY, "PublisherDisplayName": 'A & "B"'}, "1.0.0")
    assert "A &amp; &quot;B&quot;" in weird
    kept = build.msix_identity()
    assert kept["Name"] == "DansonMugambi.BohemianWind" and kept["Publisher"].startswith("CN=") and set(kept) == set(build.TEST_IDENTITY)
    given = build.msix_identity("Bohemian.Wind", "CN=1A2B3C4D-0000-1111-2222-333344445555", "Bohemian Renewables")
    assert given["Name"] == "Bohemian.Wind"
    for bad in (("Bohemian.Wind", "", ""), ("Bo", "CN=X", "Y"), ("Bohemian Wind", "CN=X", "Y"), ("Bohemian.Wind", "X", "Y")):
        with pytest.raises(SystemExit):
            build.msix_identity(*bad)

    workflow = (REPO / ".github" / "workflows" / "installer.yml").read_text(encoding="utf-8")
    order = [workflow.index(x) for x in ("check.py installer", "name: BohemianWind-Setup", "build.py msix", "check.py msix",
                                         "name: BohemianWind-MSIX")]
    assert order == sorted(order), "the Store package is made after the setup program is kept, and kept only once checked"


def test_a_trial_setup_says_so_in_its_name_its_foot_line_and_its_records(tmp_path, monkeypatch):
    """A setup made to be tried carries the word and its commit: on 23 December 2026 two setups of one name lay side by side."""
    from bohemian_wind import project, trial
    assert not (REPO / "bohemian_wind" / "TRIAL.txt").exists() and project.describe()["trial"] == trial.commit()          # the repository is no trial
    assert build.setup_name("0.6.0-dev") == "BohemianWind-0.6.0-dev-Setup.exe"
    assert build.setup_name("0.6.0-dev", "1a2b3c4") == "BohemianWind-0.6.0-dev-trial-1a2b3c4-Setup.exe"
    site = tmp_path / "python" / "Lib" / "site-packages"
    (site / "bohemian_wind").mkdir(parents=True)
    assert build.trial_of(tmp_path) == ""
    assert build.mark_trial(site, "1A2B3C4D5E6F") == "1a2b3c4" == build.trial_of(tmp_path)
    with pytest.raises(SystemExit):
        build.mark_trial(site, "")
    monkeypatch.setattr(trial, "FILE", site / "bohemian_wind" / "TRIAL.txt")
    assert trial.commit() == "1a2b3c4" == project.describe()["trial"]
    iss = (WIN / "installer.iss").read_text(encoding="utf-8")
    assert '#define FileMark AppVersion + "-trial-" + Trial' in iss and "OutputBaseFilename=BohemianWind-{#FileMark}-Setup" in iss and "UninstallDisplayName={#AppName} {#Shown}" in iss
    workflow = (REPO / ".github" / "workflows" / "installer.yml").read_text(encoding="utf-8")
    assert "inputs.publish && !inputs.trial" in workflow and workflow.count("if: ${{ !inputs.trial }}") == 4      # no release and no Store package is made from a trial


def test_a_slow_build_machine_does_not_stop_a_setup():
    """24 December 2026: the tests of one setup took 37 minutes on the build machine of the morning and 77 on the one of the
    evening, and the whole build 84 of the 90 minutes it was allowed. The limit leaves room for a machine twice as slow."""
    workflow = (REPO / ".github" / "workflows" / "installer.yml").read_text(encoding="utf-8")
    job = workflow[workflow.index("\n  installer:\n"):]
    assert int(re.search(r"^    timeout-minutes: (\d+)$", job, re.M).group(1)) >= 150
