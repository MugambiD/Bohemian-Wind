"""Old logger conversions stay out of a new run, and a raw file that could not be converted is told with its real reason.

Until 0.8.0-dev a run read every text in converted/<name of the data folder>/: a second mast whose folder had the same name got the records of the first. A converter that failed without
a note of its own left a line in the working log, and the days stood as a gap in the measurements. NRG's converter is played by a few lines of Python here; the masts are invented."""
import json
import os
import shutil
import sys
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind import convert, intake, mastdata, pipeline  # noqa: E402
from test_engine import _write_profile  # noqa: E402

quiet = lambda *a, **k: None  # noqa: E731
CONVERTER = """import sys, shutil, pathlib
raw, out, texts = map(pathlib.Path, sys.argv[1:4])
for f in sorted(raw.glob('*.rld')):
    t = f.read_text()
    if t.startswith('refuse'):
        (out / (f.stem + '_meas.log')).write_text(t[7:])
    elif t.startswith('text '):
        shutil.copyfile(texts / t[5:], out / (f.stem + '_meas.txt'))
    elif t.startswith('crash'):
        print('Unhandled exception: the licence of this version has ended', file=sys.stderr); sys.exit(3)
"""


@pytest.fixture
def nrg(tmp_path, monkeypatch):
    """A converter on this computer; the texts it gives for the raw files."""
    texts = tmp_path / "texts"
    monkeypatch.setattr(convert, "build_command", lambda exe, folder, out_dir, *_: [sys.executable, "-c", CONVERTER, str(folder), str(out_dir), str(texts)])
    monkeypatch.setattr(pipeline, "find_sympro", lambda *_: "converter")
    texts.mkdir()
    return texts


def mast(texts: Path, tag: str, first: str, days=6) -> list:
    """The texts of a mast, one a day, and the names they go by."""
    out = []
    folder = texts.parent / f"made {tag}"
    folder.mkdir()
    _write_profile(folder, days=days)
    lines = (folder / "profile_meas.txt").read_text(encoding="utf-8").splitlines(keepends=True)
    head = next(i for i, ln in enumerate(lines) if ln.startswith("Timestamp"))
    rows = lines[head + 1:]
    for d in range(days):
        day = pd.Timestamp(first) + pd.Timedelta(days=d)
        body = [ln.replace(ln[:10], f"{day:%Y-%m-%d}", 1) for ln in rows[d * 144:(d + 1) * 144]]
        name = f"{tag}_{day:%Y-%m-%d}_00.00_{d + 1:06d}"
        (texts / f"{name}.txt").write_text("".join([*lines[:head + 1], *body]), encoding="utf-8")
        out.append((name, f"text {name}.txt"))
    return out


def raws(folder: Path, files: list) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, holds in files:
        (folder / f"{name}.rld").write_text(holds, encoding="utf-8")
    return folder


def days_of(res) -> set:
    return set(res["context"]["ds"].data.index.strftime("%Y-%m-%d"))


def go(data, out, **more):
    return pipeline.run(data, out, log=quiet, **more)


def test_a_second_mast_whose_folder_has_the_same_name_gets_none_of_the_first(tmp_path, nrg):
    a, b = mast(nrg, "000001", "2024-01-01"), mast(nrg, "000002", "2025-03-01")
    one, two, out = raws(tmp_path / "A" / "Data", a), raws(tmp_path / "B" / "Data", b), tmp_path / "project"
    first = go(one, out)
    second = go(two, out)
    assert min(days_of(first)) == "2024-01-01" and min(days_of(second)) == "2025-03-01" and len(days_of(second)) == 6
    assert sorted(p.name for p in (out / "converted").iterdir()) == ["Data", "Data-2"]                       # each has a folder of its own, and neither is converted twice
    again = go(one, out)
    assert days_of(again) == days_of(first) and again["context"]["conversion"]["folders_run"] == 0


def test_the_same_names_with_another_content_are_another_mast(tmp_path, nrg):
    a = mast(nrg, "000001", "2024-01-01")
    b = [(name, f"text {other}.txt") for (name, _), (other, _) in zip(a, mast(nrg, "000009", "2025-03-01"))]          # two loggers that number their files alike
    out = tmp_path / "project"
    assert min(days_of(go(raws(tmp_path / "A" / "Data", a), out))) == "2024-01-01"
    assert min(days_of(go(raws(tmp_path / "B" / "Data", b), out))) == "2025-03-01"


def test_a_raw_file_that_is_taken_out_takes_its_text_along(tmp_path, nrg):
    a = mast(nrg, "000001", "2024-01-01")
    data, out = raws(tmp_path / "Data", a), tmp_path / "project"
    assert len(days_of(go(data, out))) == 6
    (data / f"{a[-1][0]}.rld").unlink()
    assert "2024-01-06" not in days_of(go(data, out))
    moved = tmp_path / "Another disk" / "Data"
    shutil.copytree(data, moved)                                                                                # the same files somewhere else: nothing is converted again
    res = go(moved, out)
    assert len(days_of(res)) == 5 and res["context"]["conversion"]["folders_run"] == 0 and len(list((out / "converted").iterdir())) == 1


def test_conversions_of_an_earlier_version_are_taken_where_they_belong(tmp_path, nrg):
    """0.8.0-dev kept no record of what a text was made from. The list of inputs of its run says it, else the name."""
    a, b = mast(nrg, "000001", "2024-01-01"), mast(nrg, "000002", "2025-03-01")
    one, two, out = raws(tmp_path / "A" / "Data", a), raws(tmp_path / "B" / "Data", b), tmp_path / "project"
    go(one, out)
    (out / "converted" / "Data" / convert.RECORD).unlink()
    asked = []
    seen = convert.build_command
    convert.build_command = lambda *k: asked.append(k[1]) or seen(*k)
    try:
        assert min(days_of(go(one, out))) == "2024-01-01" and not asked
        (out / "converted" / "Data" / convert.RECORD).unlink()
        assert min(days_of(go(two, out))) == "2025-03-01" and asked == [two]
        same = [(name, f"text {other}.txt") for (name, _), (other, _) in zip(a, b)]                            # the names of the first mast, the records of the second
        assert min(days_of(go(raws(tmp_path / "C" / "Data", same), out))) == "2025-03-01"
    finally:
        convert.build_command = seen


def test_what_archives_held_stays_with_their_folder(tmp_path):
    """The same for loggers whose files come in archives."""
    from test_unopened_files import daily
    one, two, out = tmp_path / "A" / "Data", tmp_path / "B" / "Data", tmp_path / "project"
    daily(tmp_path / "loose")
    one.mkdir(parents=True), two.mkdir(parents=True)
    with zipfile.ZipFile(one / "month.zip", "w") as z:
        for f in sorted((tmp_path / "loose").rglob("*.dat")):
            z.write(f, f.name)
            (two / f.name).write_text(f.read_text(encoding="utf-8").replace('"2021-', '"2025-'), encoding="utf-8")
    a, b = intake.run_checks(one, out, log=quiet), intake.run_checks(two, out, log=quiet)
    first, last = (json.loads(Path(x["climate"]).read_text(encoding="utf-8"))["period"] for x in (a, b))
    assert first[0][:4] == first[1][:4] == "2021" and last[0][:4] == last[1][:4] == "2025"


@pytest.mark.parametrize("holds, reason", [("refuse Error: no scaling values found", "Error: no scaling values found"), ("refuse Decryption failed", "Decryption failed"),
                                           ("crash", "the licence of this version has ended"), ("silent", "gave no reason")])
def test_a_raw_file_that_is_not_converted_is_told_with_its_real_reason(tmp_path, nrg, holds, reason):
    a = mast(nrg, "000001", "2024-01-01")
    data, out = raws(tmp_path / "Data", [*a[:5], (a[5][0], holds)]), tmp_path / "project"
    got = intake.run_checks(data, out, log=quiet)
    assert got["findings"][0].startswith("1 raw file (.rld) of the data folder was not converted to text") and reason in got["findings"][0] and "06 Jan 2024" in got["findings"][0]
    assert got["warnings"] == got["findings"][:1] and sum("not converted" in f or "could not be converted" in f for f in got["findings"]) == 1


def test_a_whole_folder_that_fails_says_why_and_not_that_a_password_is_missing(tmp_path, nrg):
    data = raws(tmp_path / "Data", [("000001_2024-01-01_00.00_000001", "crash"), ("000001_2024-01-02_00.00_000002", "crash")])
    with pytest.raises(intake.IntakeError, match="none of the 2 .rld files was converted.*the licence of this version has ended.*2 files"):
        intake.run_checks(data, tmp_path / "project", log=quiet)
    assert (tmp_path / "project" / "converted" / "Data" / convert.RECORD).is_file()


def test_without_the_converter_only_the_days_that_nothing_else_covers_are_told(tmp_path, nrg, monkeypatch):
    a = mast(nrg, "000001", "2024-01-01")
    data, out = raws(tmp_path / "Data", a), tmp_path / "project"
    monkeypatch.setattr(pipeline, "find_sympro", lambda *_: None)
    with pytest.raises(pipeline.PipelineError, match="was not found"):
        go(data, out)
    for name, _ in a[:4]:                                                      # somebody exported the first four days elsewhere, under names of his own
        shutil.copyfile(nrg / f"{name}.txt", data / f"by hand {name[7:17]}.txt")
    got = intake.run_checks(data, out, log=quiet)
    assert got["findings"][0].startswith("2 raw files (.rld)") and "was not found on this computer" in got["findings"][0] and "05 Jan 2024 to 06 Jan 2024" in got["findings"][0]


def test_the_mast_tools_read_the_same_records_and_say_the_same(tmp_path, nrg):
    a, b = mast(nrg, "000001", "2024-01-01"), mast(nrg, "000002", "2025-03-01")
    one, two, out = raws(tmp_path / "A" / "Data", a), raws(tmp_path / "B" / "Data", b), tmp_path / "project"
    go(one, out), go(two, out)
    work = out / "tools" / "mast_20260101-000000"
    work.mkdir(parents=True)
    m = mastdata.open_mast(two, work, log=quiet)
    assert str(m.ds.data.index[0])[:10] == "2025-03-01" and not any(".rld" in n for n in m.notes)
    raws(two, [("000002_2025-03-07_00.00_000007", "text of nobody")])
    assert "1 raw file (.rld)" in mastdata.open_mast(two, work, log=quiet).notes[0] and "run Mast data on this folder" in mastdata.open_mast(two, work, log=quiet).notes[0]


def test_a_password_that_is_put_right_leaves_no_old_refusal_behind(tmp_path, nrg):
    a = mast(nrg, "000001", "2024-01-01")
    data, out = raws(tmp_path / "Data", [*a[:5], (a[5][0], "refuse Decryption failed")]), tmp_path / "project"
    assert intake.run_checks(data, out, log=quiet)["warnings"]
    f = data / f"{a[5][0]}.rld"
    f.write_text(a[5][1], encoding="utf-8")                                    # what the converter makes of it once the password is right
    os.utime(f, (1, 1))
    got = intake.run_checks(data, out, log=quiet)
    assert not got.get("warnings") and np.isclose(len(days_of(go(data, out))), 6)
