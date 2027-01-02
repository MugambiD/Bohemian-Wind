"""On Windows a finished file cannot get its last name while another program looks at it. So no part of the program renames a file without asking again."""
import ast
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bohemian_wind.flow import roughness as rl  # noqa: E402

HOME = Path(__file__).resolve().parents[1] / "bohemian_wind"
# its own loop or its own way out, each of them looked at: the function that asks again; the store of map pictures, which can do without one; the note of a run; a second copy of a project file
KNOWN = {"paths.py": 2, "background.py": 1, "flow/procs.py": 1, "project.py": 1}


def renames(f: Path) -> int:
    """The calls that give a file another name: os.replace and os.rename, and .replace() or .rename() with a path and nothing else."""
    n = 0
    for c in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if not (isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute)) or c.keywords:
            continue
        of_os = isinstance(c.func.value, ast.Name) and c.func.value.id == "os"
        n += (of_os and c.func.attr in ("replace", "rename", "renames")) or (not of_os and c.func.attr == "replace" and len(c.args) == 1 and not (isinstance(c.func.value, ast.Name) and c.func.value.id == "dataclasses"))
    return n


def test_no_file_is_renamed_without_asking_again():
    found = {f.relative_to(HOME).as_posix(): n for f in sorted(HOME.rglob("*.py")) if (n := renames(f))}
    assert found == KNOWN, "use paths.last_name or paths.put_in_place"


@pytest.mark.parametrize("what", ("trees", "land cover"))
def test_a_downloaded_map_that_is_being_looked_at_gets_its_name(what, tmp_path, monkeypatch):
    rasterio = pytest.importorskip("rasterio")
    import numpy as np
    from rasterio.transform import from_bounds
    crs, box = ("EPSG:3857", (3894000.0, -560000.0, 3900000.0, -554000.0)) if what == "trees" else ("EPSG:4326", (34.9, -5.1, 35.1, -4.9))
    tile = tmp_path / "tile.tif"
    with rasterio.open(tile, "w", driver="GTiff", height=60, width=60, count=1, dtype="uint8", crs=crs, transform=from_bounds(*box, 60, 60), nodata=255 if what == "trees" else 0) as d:
        d.write(np.full((60, 60), 7, dtype="uint8"), 1)
    real, real_open, refused = os.replace, rasterio.open, []

    def replace(a, b, **k):
        if str(b).endswith(".tif") and len(refused) < 3:
            refused.append(str(b))
            raise PermissionError(13, "Access is denied", str(b))
        return real(a, b, **k)
    monkeypatch.setattr(os, "replace", replace)
    monkeypatch.setattr(Path, "replace", lambda a, b: os.replace(a, b))
    monkeypatch.setattr(rasterio, "open", lambda f, *a, **k: real_open(tile) if str(f).startswith("/vsicurl/") else real_open(f, *a, **k))
    fetch = rl.fetch_trees if what == "trees" else rl.fetch_worldcover
    got = fetch(-5.0, 35.0, 1.0, tmp_path / "kept", log=lambda m: None)
    assert len(refused) == 3 and Path(got).is_file() and not list((tmp_path / "kept").glob("*.part*"))
