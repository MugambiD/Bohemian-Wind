"""Every tool runs on its own invented data, as a user meets it: with the packages that the setup holds, in a project folder as deep as
people keep them, on a computer where Windows opens no path of 260 characters.

Found on 31 December 2026 on a Windows laptop: two of the 69 tools stopped there, one for a model that the setup does not hold, the other
for the length of a path. The build server has both, so it saw neither."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
pytest.importorskip("py_wake")

import deep_folder  # noqa: E402
from bohemian_wind import toolbox  # noqa: E402

WITH = [t["key"] for t in toolbox.listing() if t["has_example"]]
WITHOUT = {"screening_profiles", "baseline_compare", "data_rights", "cfd_cell_check", "cfd_solvers"}      # nothing to invent, or a solver of its own


@pytest.fixture(autouse=True)
def as_the_setup_holds_it(monkeypatch):
    for name in ("floris", "foxes", "sklearn"):
        monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setenv("BW_NO_PDF", "1")


def test_a_tool_without_an_example_is_a_known_one():
    assert {t["key"] for t in toolbox.listing()} - set(WITH) == WITHOUT and len(WITH) == 69


@pytest.mark.parametrize("key", WITH)
def test_it_runs_in_a_deep_folder(key, tmp_path_factory):
    home = deep_folder.folder(tmp_path_factory.mktemp("deep"))
    out = home / "tools" / f"{key}_20261231-120000"
    with deep_folder.windows_limit():
        rec = toolbox.run(key, {}, out=out, log=lambda m: None, example=True)
    r = rec["result"]
    assert rec["example"] and r["headline"] and not [f["file"] for f in r.get("files") or [] if not (out / f["file"]).is_file()]
