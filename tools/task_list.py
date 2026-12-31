"""Write docs/tasks.md: the sixteen tasks with all they hold, by level, the four jobs of the first page and the twelve modules underneath, from the program itself.

    python tools/task_list.py            writes the page
    python tools/task_list.py --check    says whether the page is up to date (used by the tests)

The tasks come from bohemian_wind/tasks.py and the names from the tools, so the page cannot say anything else than the program does.
"""
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
PAGE = ROOT / "docs" / "tasks.md"

HEAD = """# What you can do: sixteen tasks

> **[COMPLIANCE]** Screening estimates prepared by the user with Bohemian Wind, free open-source software. Not an accredited or bankable assessment; not for financing decisions.

This page is drawn from the program (`python tools/task_list.py`). `bohemian-wind tasks` prints the same list, and `bohemian-wind tasks FOLDER` says where a project stands in each.

**A task is a door and no step.** Each opens by itself, in any order. The twelve modules stay underneath, and every calculation, screen and tool belongs to exactly one task.

**Three levels, and none hides anything.** {levels} The level is a button at the top of every page, and everything is free at every level.

"""


def page() -> str:
    from bohemian_wind import modules, tasks, toolbox
    rows = tasks.listing()
    n = {lv: sum(i["level"] == lv and i["kind"] == "tool" for t in rows for i in t["items"]) for lv in tasks.LEVELS}
    words = " ".join(f"**{tasks.LEVEL_NAMES[lv]}** ({n[lv]} tools): {tasks.LEVEL_WORDS[lv][:1].lower() + tasks.LEVEL_WORDS[lv][1:]}" if lv != "expert" else f"**{tasks.LEVEL_NAMES[lv]}:** all {len(toolbox.tools())} tools and every model, {n[lv]} of them only there."
                     for lv in tasks.LEVELS)
    out = [HEAD.format(levels=words)]
    out += ["## Four jobs from the first page", "", "They need no project and no step before them.", "", "| Job | What goes in, and what comes out | How it begins |", "|---|---|---|"]
    names = {f"tool:{t.key}": t.title for t in toolbox.tools()}
    for j in tasks.jobs():
        how = f"opens *{names[j['opens']]}* on files of your own" if j.get("opens") else "makes a small project of its own and runs " + ", then ".join(f"*{modules.title(k)}*" for k in j["runs"])
        out.append(f"| {j['title']} | {j['text']} | {how[:1].upper() + how[1:]} |")
    ws = None
    for t in rows:
        if t["workspace"] != ws:
            ws = t["workspace"]
            out += ["", f"## {ws}"]
        first = next(i for i in t["items"] if i["key"] == t["first"])
        out += ["", f"### {t['number']}. {t['title']}", "", f"Opens with *{first['title']}*. {t['why']}", ""]
        for lv in tasks.LEVELS:
            mine = [i for i in t["items"] if i["level"] == lv]
            if mine:
                out.append(f"- **{'Only in the expert toolbox' if lv == 'expert' else tasks.LEVEL_NAMES[lv]}:** " + " · ".join(i["title"] + (" (with files of your own)" if i.get("alone") else "") for i in mine))
        out.append("- Underneath: " + ", ".join(modules.get(m)["title"] for m in t["modules"]))
    return "\n".join(out) + "\n"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", action="store_true")
    a = p.parse_args()
    new = page()
    if a.check:
        ok = PAGE.is_file() and PAGE.read_text(encoding="utf-8") == new
        print("docs/tasks.md is up to date" if ok else "docs/tasks.md is not what the program says: run python tools/task_list.py")
        return 0 if ok else 1
    PAGE.write_text(new, encoding="utf-8", newline="\n")
    print(f"wrote {PAGE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
