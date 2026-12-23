"""The register names every tool and model, with the label the program gives it, and every page it points to exists."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import engineering_register as reg  # noqa: E402


def test_the_register_is_what_the_program_says():
    assert reg.PAGE.read_text(encoding="utf-8") == reg.page(), "run python tools/engineering_register.py"


def test_every_tool_and_model_stands_in_it_and_no_label_is_higher_than_the_programs():
    from bohemian_wind import models, modules, toolbox
    text = reg.PAGE.read_text(encoding="utf-8")
    assert all(t.title in text for t in toolbox.tools()) and all(reg.cell(m["name"]) in text for m in models.catalogue())
    assert set(reg.SIMPLE) == set(reg.MISSING) == {m["key"] for m in modules.MODULES}
    rows = [ln for ln in text.splitlines() if ln.startswith("| ")]
    assert not any(ln.rstrip(" |").endswith(("Measurement-validated", "Recommended")) for ln in rows)


def test_its_links_lead_somewhere():
    for target in re.findall(r"\]\(([^)#]+)", reg.PAGE.read_text(encoding="utf-8")):
        assert (reg.PAGE.parent / target).is_file(), target
