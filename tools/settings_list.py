"""Write docs/settings.md: every quantity the program asks for, where its starting value is from and what takes its place, from the program itself.

    python tools/settings_list.py            writes the page
    python tools/settings_list.py --check    says whether the page is up to date (used by the tests)

The quantities come from bohemian_wind/definitions.py and the inputs from the tools, so the page cannot say anything else than the program does.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PAGE = ROOT / "docs" / "settings.md"

HEAD = """# Settings and their starting values

> **[COMPLIANCE]** Provisional working values for a first look at a site: engineering assumptions. None is a requirement of the place you work in, none is a price, and no result made with them is accredited, certified or bankable.

This page is drawn from the program (`python tools/settings_list.py`), so it says what the program does. {tools} tools ask for {inputs:,} settings. {numbers} of them are numbers that start with a value, and behind these stand {quantities} quantities. Each quantity has one definition, in `bohemian_wind/definitions.py`: its name, its unit, what it means, the value it starts at, where that value is from and what takes its place.

- **In a project** a tool begins with what the project holds: its turbine, its place, its limits, its first costs. The quantities marked *project* below are filled in from it. A run that exists keeps what it was given.
- **A value of your own** counts for that run. The result says beside each value whether it is the program's starting value or yours.
- **Distances for a first look** can be kept under a name, as a [screening profile](site-baseline.md).
"""


def said(v) -> str:
    if v is None:
        return "asked for"
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        return f"{v:,.0f}" if float(v) == int(v) and 10000 <= abs(v) < 10_000_000 else f"{v:.10g}"
    return str(v)


def with_unit(v, unit: str) -> str:
    return said(v) if v is None else f"{said(v)} {unit}".strip()


def page() -> str:
    from bohemian_wind import definitions, toolbox, workflows
    tools = toolbox.listing()
    title = {t["key"]: t["title"] for t in tools}
    rows = [(t["key"], p) for t in tools for p in t["params"]]
    used: dict = {}
    for tool, p in rows:
        if p["of"]:
            used.setdefault(p["of"], []).append((tool, p))
    numbers = [p for _, p in rows if p["kind"] in ("number", "integer") and p["default"] is not None]
    out = [HEAD.format(tools=len(tools), inputs=len(rows), numbers=len(numbers), quantities=len({p["of"] for p in numbers}))]

    own = [(tool, p) for tool, p in rows if p["why"]]
    out += ["## Where a tool starts at another value", "", "Every other tool that asks for one of these starts at the value of the lists below.", "", "| Tool | Setting | Starts at | Elsewhere | Why |", "|---|---|---|---|---|"]
    for tool, p in sorted(own, key=lambda q: (definitions.QUANTITIES[q[1]["of"]].label, title[q[0]])):
        q = definitions.QUANTITIES[p["of"]]
        out.append(f"| {title[tool]} | {p['label']} | {with_unit(p['default'], q.unit)} | {with_unit(q.start, q.unit)} | {p['why']} |")
    for path, (value, why) in definitions.IN_A_PROJECT.items():
        q = definitions.of_setting(path)
        out.append(f"| A new project | {q.label} | {with_unit(value, q.unit)} | {with_unit(q.start, q.unit)} | {why} |")

    out += ["", "## What a tool does not take from the project", "", "| Tool | Setting | Why |", "|---|---|---|"]
    label = {(t["key"], p["key"]): p["label"] for t in tools for p in t["params"]}
    for tool, names in workflows.NOT_TAKEN.items():
        by: dict = {}
        for n, why in names.items():
            by.setdefault(why, []).append(label[(tool, n)])
        out += [f"| {title[tool]} | {', '.join(ls)} | {why} |" for why, ls in by.items()]

    group = None
    for q in definitions.QUANTITIES.values():
        if q.group != group:
            group = q.group
            out += ["", f"## {group}", "", "| Setting | Starts at | Where that value is from | What takes its place | Asked for by |", "|---|---|---|---|---|"]
        asked = sorted({title[t] for t, _ in used.get(q.key, ())})
        by = "; ".join(asked[:3]) + (f" and {len(asked) - 3} more" if len(asked) > 3 else "") if asked else "a project's settings" if any("." in n for n in q.names) else "the program itself"
        name = f"**{q.label}**" + (f". {q.meaning}" if q.meaning else "")
        start = with_unit(q.start, q.unit) if q.start is not None else f"asked for{', in ' + q.unit if q.unit else ''}"
        out.append(f"| {name} | {start} | {q.source or '–'} | {q.replace or '–'} | {by}{'; *project*' if q.key in definitions.HELD else ''} |")

    out += ["", "## What it was checked against", "",
            "`tests/test_one_definition.py`: a quantity starts at one value in every tool, or the reason stands beside it; every number that starts with a value has a definition with a source; the settings of a new project and the calculations "
            "themselves start at the same values; a tool that is opened in a project begins with what the project holds; this page says what the program does.", "",
            "## Where it stops", "", "- Files, names and texts that a tool asks for are not listed here. The tool's own form says what it takes.",
            "- A setting that starts without a value is asked for, or taken from the project. Its form says which.",
            "- A source named here says where the starting value is from. It does not make the value right for your site."]
    return "\n".join(out).rstrip() + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    text = page()
    if a.check:
        same = PAGE.is_file() and PAGE.read_text(encoding="utf-8") == text
        print("Up to date." if same else "docs/settings.md is behind the program: run python tools/settings_list.py")
        return 0 if same else 1
    PAGE.write_text(text, encoding="utf-8", newline="\n")
    print(f"{PAGE}: {len(text.splitlines())} lines")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
