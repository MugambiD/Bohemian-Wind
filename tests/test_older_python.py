"""The program says it runs on Python 3.10. From 3.12 on, Python reads f-strings that 3.10 and 3.11 cannot (the same
quotes again inside the braces, a comment or a backslash there, a line break in a one-line string). Such a line
stopped the reports and the permitting evidence on those versions, with a line in the log and nothing else."""
import shutil
import subprocess
import sys
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FILES = [p for d in ("bohemian_wind", "tools", "tests") for p in sorted((ROOT / d).rglob("*.py"))]


def new_f_strings(path) -> list:
    """Lines whose f-string only Python 3.12 or newer reads. Needs 3.12 itself, whose tokenizer looks inside them."""
    out, stack = [], []
    with open(path, "rb") as fh:
        for t in tokenize.tokenize(fh.readline):
            name = tokenize.tok_name[t.type]
            if name in ("FSTRING_START", "STRING") and stack:
                q = t.string.lstrip("rRbBfFuU")
                q = q[:3] if q[:3] in ('"""', "'''") else q[:1]
                if any(q == s or q[0] * 3 == s[0] * 3 and len(s) == 1 for s in stack):
                    out.append(t.start[0])
                elif "\\" in t.string and name == "STRING":
                    out.append(t.start[0])
            if name == "FSTRING_START":
                q = t.string.lstrip("rRbBfF")
                stack.append(q)
            elif name == "FSTRING_END":
                stack.pop()
            elif stack and (name == "COMMENT" or name in ("NL", "NEWLINE") and len(stack[-1]) == 1):
                out.append(t.start[0])
    return sorted(set(out))


@pytest.mark.skipif(sys.version_info < (3, 12), reason="Python 3.12 or newer looks inside f-strings")
def test_no_line_needs_a_newer_python_than_the_program_says(tmp_path):
    bad = {str(p.relative_to(ROOT)): new_f_strings(p) for p in FILES if p.name != "test_older_python.py"}
    assert not {k: v for k, v in bad.items() if v}
    for i, line in enumerate(('x = f"{a["b"]}"', 'x = f"{f"{a}"}"', "x = f'''{a  # why\n}'''", 'x = f"{a[\n0]}"', 'x = f"{s.join(\'\\n\')}"')):
        (tmp_path / f"{i}.py").write_text(line + "\n")
        assert new_f_strings(tmp_path / f"{i}.py"), line
    (tmp_path / "ok.py").write_text("x = f\"{a['b']} {f'{c}'}\"\n")
    assert not new_f_strings(tmp_path / "ok.py")


@pytest.mark.parametrize("version", ["3.10", "3.11"])
def test_an_older_python_reads_every_file(version):
    exe = shutil.which(f"python{version}")
    if not exe:
        pytest.skip(f"Python {version} is not on this computer")
    code = "import sys\nfor p in sys.stdin.read().split('\\n'):\n    compile(open(p, encoding='utf-8').read(), p, 'exec')"
    r = subprocess.run([exe, "-c", code], input="\n".join(map(str, FILES)), capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-600:]
