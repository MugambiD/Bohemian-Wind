"""Makes tests/data/projects_of_0_6_0.tar.xz: two small projects as Bohemian Wind 0.6.0-dev left them on the disk.

    git worktree add ../bw060 v0.6.0-dev
    cd ../bw060 && python <this file> <an empty folder>

"ridge" is the invented demonstration with less of everything (four months of records, 3 km each way, four turbines), its example
baseline, and runs of two tools in it. "new" was only created. Nothing in them is real. The Word reports, the KMZ files and
the pictures for paper are left out for their size.
"""
import shutil
import sys
import tarfile
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))
import bohemian_wind  # noqa: E402
from bohemian_wind import demo, toolbox, workflows  # noqa: E402
from bohemian_wind.project import Project  # noqa: E402

assert bohemian_wind.__version__ == "0.6.0-dev", bohemian_wind.__version__
out = Path(sys.argv[1]).resolve()
out.mkdir(parents=True, exist_ok=True)
p = demo.create(out / "ridge", today=date(2026, 12, 20), months=4)
p.update("map", {"half_km": 3.0, "res_m": 100.0})
p.update("layout", {"n_turbines": 4})
example = p.baseline_template(example=True)
p.attach("baseline", p.folder / example)
for step in ("data", "longterm", "map", "layout", "environment"):
    p.run(step, log=lambda m: None)
candidates = p.path("constraints", "candidates.csv")
candidates.write_text("name,latitude,longitude\nM1,-5.004,35.001\nM2,-4.996,35.004\nM3,-5.010,34.995\n", encoding="utf-8")
for n, key in enumerate(("visibility", "mast_position")):              # as the program runs a tool that was opened from a project
    given = {**workflows.prefill(p, key), **({"candidates": str(candidates)} if key == "mast_position" else {})}
    toolbox.run(key, given, out=p.folder / "tools" / f"{key}_20261220-12000{n}", log=lambda m: None)
Project.create(out / "new", "Only created", -5.0, 35.0, 1640.0)
for heavy in ("reports", "layouts/.runs/Baseline/reports", *(f.relative_to(out / "ridge").as_posix() for f in out.glob("ridge/runs/*/figures"))):
    shutil.rmtree(out / "ridge" / heavy, ignore_errors=True)
for f in [*out.glob("ridge/**/*_print.png"), *out.glob("ridge/**/*.kmz")]:
    f.unlink()
with tarfile.open(out / "projects_of_0_6_0.tar.xz", "w:xz", preset=9) as t:
    for name in ("ridge", "new"):
        t.add(out / name, name)
print((out / "projects_of_0_6_0.tar.xz").stat().st_size)
