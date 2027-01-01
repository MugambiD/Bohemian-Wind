"""Build the handbook: one page that works without the internet, from the chapters, the methods and the program itself.

    python tools/handbook.py [OUT.html]     builds it (default: Bohemian_Wind_Handbook.html in this folder)
    python tools/handbook.py --check        says what does not hold: a name in the code that is gone, a link to nowhere, a tool without a page

The chapters stand in docs/handbook, the methods and the tests in docs/. The lists of tasks, tools, models, settings, reports, commands and tests
come from the program, and the numbers in the chapters too: {{energy.budget.Z90}} is the constant of that name, {{start:hub_height}} the value a
setting starts at, {{count.tools}} a count. So the handbook cannot say anything else than the program does.

[COMPLIANCE] Screening estimates. No result is accredited, certified or bankable, and none is for financing decisions.
"""
from __future__ import annotations

import argparse
import ast
import base64
import html
import importlib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
DOCS = ROOT / "docs"
SITE = "https://github.com/MugambiD/Bohemian-Wind/blob/main/"
NOTICE = ("[COMPLIANCE] Screening estimates prepared by the user with Bohemian Wind, free open-source software. Not an accredited or bankable assessment; "
          "not for financing decisions.")
# the parts of the book: title, and its pages. A page is a file of docs/ or a list from the program (lists.NAME)
PARTS = (
    ("Begin", ("handbook/01-begin-here.md", "handbook/02-one-project.md", "try-it-on-a-real-mast.md", "files-you-bring.md", "handbook/06-words.md")),
    ("What you can do", ("lists.tasks", "lists.tools", "lists.reports")),
    ("How it is worked out", ("handbook/03-how-the-numbers-are-made.md", "handbook/04-one-source.md", "workflow.md", "lists.models", "settings.md", "lists.rests")),
    ("Every method", ("methods/*",)),
    ("How it was tested", ("validation.md", "validation/*", "lists.tests")),
    ("Inside the program", ("handbook/05-inside-the-program.md", "methods/adding-a-model.md", "lists.commands", "lists.assistant", "ai-and-data.md", "design.md", "privacy.md")),
)
LEFT_OUT = {"methods/README.md"}                         # a list of pages that the book lists itself


# ---------- Markdown, as far as these documents use it ----------

def slug(text: str) -> str:
    return re.sub(r"[^\w]+", "-", re.sub(r"<[^>]+>|[`*]", "", text).lower()).strip("-")


class Page:
    """One page of the book: its text in HTML, its headings, and the links that lead out of it."""

    def __init__(self, name: str, text: str, link):
        self.name, self.key, self.link, self.heads = name, key_of(name), link, []
        self.title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), name)
        self.html = self.blocks(text.replace("\r\n", "\n").split("\n"))

    def words(self, s: str) -> str:
        """Code, links, pictures, bold and italic inside a line."""
        kept = []

        def keep(h: str) -> str:
            kept.append(h)
            return f"\x00{len(kept) - 1}\x00"

        s = re.sub(r"(`+)(.+?)\1", lambda m: keep(f"<code{' class=long' if len(m[2]) > 32 else ''}>{html.escape(m[2].strip())}</code>"), s)
        s = re.sub(r"<(https?://[^>\s]+)>", lambda m: keep(f'<a href="{html.escape(m[1])}">{html.escape(m[1])}</a>'), s)
        s = re.sub(r"</?(?:b|i|br|sub|sup|kbd)\s*/?>", lambda m: keep(m[0]), s)
        s = html.escape(s, quote=False)
        s = re.sub(r"!\[([^\]]*)\]\(([^)\s]+)[^)]*\)", lambda m: keep(self.picture(m[1], m[2])), s)
        s = re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", lambda m: keep(f'<a href="{html.escape(self.link(self.name, m[2]))}">') + m[1] + keep("</a>"), s)
        s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
        s = re.sub(r"(?<![\w*])\*([^*\s](?:[^*]*[^*\s])?)\*(?![\w*])", r"<i>\1</i>", s)
        while "\x00" in s:
            s = re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m[1])], s)
        return s

    def picture(self, alt: str, ref: str) -> str:
        f = (DOCS / self.name).parent / ref
        if ref.startswith("http") or not f.is_file():
            return ""
        kind = {".jpg": "jpeg", ".jpeg": "jpeg", ".png": "png", ".svg": "svg+xml", ".webp": "webp"}[f.suffix.lower()]
        return f'<img alt="{html.escape(html.unescape(alt))}" loading="lazy" src="data:image/{kind};base64,{base64.b64encode(f.read_bytes()).decode()}">'

    def table(self, rows: list) -> str:
        cells = [[c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", r.strip().strip("|"))] for r in rows]
        right = [c.endswith(":") and not c.startswith(":") for c in cells[1]]
        at = lambda i: ' class="num"' if i < len(right) and right[i] else ""      # noqa: E731
        head = "".join(f"<th{at(i)}>{self.words(c)}</th>" for i, c in enumerate(cells[0]))
        body = "".join("<tr>" + "".join(f"<td{at(i)}>{self.words(c)}</td>" for i, c in enumerate(r)) + "</tr>" for r in cells[2:])
        return f'<div class="wide" tabindex="0"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'

    def lists(self, lines: list) -> str:
        """A list, with what stands further in as lists or paragraphs of its items."""
        first = re.match(r"( *)([-*]|\d+\.) ", lines[0])
        depth, tag, items = len(first[1]), "ul" if first[2] in "-*" else "ol", []
        for ln in lines:
            m = re.match(r"( *)([-*]|\d+\.) +(.*)", ln)
            if m and len(m[1]) <= depth:
                items.append([m[3]])
            else:
                items[-1].append(ln)
        out = []
        for it in items:
            head = [it[0]]
            rest = it[1:]
            while rest and rest[0].strip() and not re.match(r" *([-*]|\d+\.) |\s*(```|\|)", rest[0]):
                head.append(rest.pop(0).strip())
            ind = min((len(r) - len(r.lstrip()) for r in rest if r.strip()), default=0)
            out.append(f"<li>{self.words(' '.join(head))}{self.blocks([r[ind:] for r in rest]) if any(r.strip() for r in rest) else ''}</li>")
        start = f' start="{first[2][:-1]}"' if tag == "ol" and first[2] != "1." else ""
        return f"<{tag}{start}>{''.join(out)}</{tag}>"

    def blocks(self, L: list) -> str:
        out, i = [], 0
        while i < len(L):
            ln = L[i]
            if not ln.strip():
                i += 1
            elif ln.lstrip().startswith("```"):
                j = next((k for k in range(i + 1, len(L)) if L[k].strip().startswith("```")), len(L))
                out.append(f'<pre tabindex="0"><code>{html.escape(chr(10).join(L[i + 1:j]))}</code></pre>')
                i = j + 1
            elif ln.startswith("    "):                                  # set in by four: a command or a piece of code
                j = i
                while j < len(L) and (L[j].startswith("    ") or (not L[j].strip() and j + 1 < len(L) and L[j + 1].startswith("    "))):
                    j += 1
                out.append(f'<pre tabindex="0"><code>{html.escape(chr(10).join(x[4:] for x in L[i:j]))}</code></pre>')
                i = j
            elif m := re.match(r"(#{1,6}) +(.*)", ln):
                n, text = len(m[1]), self.words(m[2].strip().rstrip("#").strip())
                hid = f"{self.key}--{slug(m[2])}"
                hid += "-2" * sum(h[1] == hid for h in self.heads)
                self.heads.append((n, hid, re.sub(r"<[^>]+>", "", text)))
                out.append(f'<h{n} id="{hid}">{text}</h{n}>')
                i += 1
            elif ln.startswith(">"):
                j = i
                while j < len(L) and L[j].startswith(">"):
                    j += 1
                inner = [re.sub(r"^> ?", "", x) for x in L[i:j]]
                inner = [x for x in inner if not re.match(r"\[!\w+\]\s*$", x)]
                out.append(f'<aside>{self.blocks(inner)}</aside>')
                i = j
            elif ln.lstrip().startswith("|") and i + 1 < len(L) and re.match(r"\s*\|[\s:|-]+\|\s*$", L[i + 1]):
                j = i
                while j < len(L) and L[j].lstrip().startswith("|"):
                    j += 1
                out.append(self.table(L[i:j]))
                i = j
            elif re.match(r" *([-*]|\d+\.) ", ln):
                j = i + 1
                while j < len(L) and (re.match(r" *([-*]|\d+\.) ", L[j]) or (L[j].strip() and not re.match(r"#|>|\||```", L[j])) or
                                      (not L[j].strip() and j + 1 < len(L) and re.match(r"  +\S| *([-*]|\d+\.) ", L[j + 1]))):
                    j += 1
                out.append(self.lists(L[i:j]))
                i = j
            elif re.match(r"\s*</?(details|summary)", ln):
                out.append(ln.strip())
                i += 1
            elif re.match(r"\s*(<!--|<p|</p|<div|</div|<img|<a |---+\s*$)", ln):         # layout for GitHub's page
                i += 1
            else:
                j = i
                while j < len(L) and L[j].strip() and not (j > i and re.match(r"#{1,6} |>|\s*\||\s*```| *([-*]|\d+\.) ", L[j])):
                    j += 1
                out.append(f"<p>{self.words(' '.join(x.strip() for x in L[i:j]))}</p>")
                i = j
        return "".join(out)


# ---------- what the program says ----------

def cell(text) -> str:
    return " ".join(str(text if text is not None else "").split()).replace("|", "/")


def _value(p) -> str:
    v = p.default
    if v is None or v == "":
        return "asked for" if p.required else ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    words = dict(p.words or {}) if isinstance(p.words, dict) else {}
    v = words.get(v, v)
    if isinstance(v, float):
        v = f"{v:,.6g}" if abs(v) < 1e15 else f"{v:g}"
    return cell(f"{v} {p.unit}".strip())


class Lists:
    """The pages that the program writes itself."""

    def __init__(self):
        from bohemian_wind import mcp, models, modules, reporting, standing, tasks, toolbox  # noqa: PLC0415
        import engineering_register as register  # noqa: PLC0415
        self.tools_ = {t.key: t for t in toolbox.tools()}
        self.mcp, self.models_, self.modules, self.reporting, self.standing, self.tasks_, self.register = mcp, models, modules, reporting, standing, tasks, register

    def tool_link(self, key: str) -> str:
        return f"[{self.tools_[key].title}](#tool-{key})"

    def tasks(self) -> str:
        import task_list  # noqa: PLC0415
        t = task_list.page()
        for key in sorted(self.tools_, key=lambda k: -len(self.tools_[k].title)):       # each tool leads to its own card
            t = re.sub(rf"(?<=[·*] ){re.escape(self.tools_[key].title)}(?= ·| \(|\n|$)", lambda m, k=key: self.tool_link(k), t)
        return t

    def tools(self) -> str:
        out = [f"# Every tool\n\n> {NOTICE}\n\nAll {len(self.tools_)} tools, by module, with what each asks for and gives. A tool runs on its own, from the toolbox, the command line "
               "(`bohemian-wind tool KEY name=value`) or an assistant, and keeps its inputs with its result. In a project it begins with what the project holds.\n"]
        for m in self.modules.MODULES:
            out.append(f"## {m['title']}\n\n{m['question']}\n")
            for key in [i[5:] for i in m["items"] if i.startswith("tool:")]:
                if f"\x01{key}\x01" in "".join(out):
                    continue
                out.append(f"\x01{key}\x01{self.card(key)}")
        return re.sub(r"\x01\w+\x01", "", "\n".join(out))

    def card(self, key: str) -> str:
        t = self.tools_[key]
        task = self.tasks_.of(f"tool:{key}")
        level = self.tasks_.LEVEL_NAMES[self.tasks_.level_of(f"tool:{key}")]
        page = self.register.PAGES.get(key)
        rows = [f"### {t.title} {{#tool-{key}}}\n", f"{t.summary}\n",
                f"**Gives:** {cell(t.gives)}\n" if t.gives else "",
                f"**Task:** {self.tasks_.get(task)['title']} · **Level:** {level} · **Label:** {t.label or 'that of the models it runs'} · **On the command line:** `{key}`"
                + (f" · **Method:** [read the page](methods/{page}.md)" if page else "") + "\n"]
        rows += ["| It asks for | Name | Starts at |", "|---|---|---|"]
        rows += [f"| {cell(p.label)}{' **(needed)**' if p.required else ''} | `{p.key}` | {_value(p)} |" for p in t.params]
        return "\n".join(rows) + "\n"

    def reports(self) -> str:
        out = [f"# Every report\n\n> {NOTICE}\n\nA report reads what the project holds. It calculates nothing new. It names the calculations it is made from, and what is still open stands in it. No report says "
               "that a project is ready, complete, compliant or approved.\n", "| Report | What is in it | It needs | It also shows |", "|---|---|---|---|"]
        names = lambda ks: ", ".join(self.modules.title(k) for k in ks) or "nothing"      # noqa: E731
        out += [f"| **{r[1]}** (`{r[0]}`) | {cell(r[2])} | {names(r[3])} | {names(r[4]) if r[4] else ''} |" for r in self.reporting.REPORTS]
        return "\n".join(out) + "\n\n`bohemian-wind reports FOLDER` lists them with where each stands. `--create NAME` writes one.\n"

    def models(self) -> str:
        rows = self.models_.catalogue()
        out = [f"# Every model\n\n> {NOTICE}\n\nAll {len(rows)} models: how each works, what it leaves out, and what is known of how well it does. *Calculation-verified* means that known answers come out. "
               "It does not mean that the model fits a site. No model is labelled *Measurement-validated* or *Recommended*.\n"]
        for fam in dict.fromkeys(r["family"] for r in rows):
            mine = [r for r in rows if r["family"] == fam]
            out.append(f"## {self.models_.FAMILIES.get(fam, fam) if isinstance(getattr(self.models_, 'FAMILIES', None), dict) else fam.capitalize()}\n")
            for r in mine:
                ref = r["evidence_ref"]
                where = f" ([page]({ref[5:]}))" if ref.startswith("docs/") else ""
                out.append(f"### {r['name']}{' (the starting choice)' if r['default'] else ''}\n\n{cell(r['method'])}\n\n- **Needs:** {cell(r['inputs'])}\n- **Assumes or leaves out:** {cell(r['assumptions'])}\n"
                           f"- **Evidence:** {cell(r['evidence']) or 'None on record.'}{where}\n- **Label:** {r['label']}\n- **Takes:** {cell(r['computing'])}\n- **Licence and source:** {cell(r['licence'])}. {cell(r['source'])}\n")
        return "\n".join(out)

    def rests(self) -> str:
        S, title = self.standing, self.modules.title
        of = lambda names: ", ".join(dict.fromkeys(S.PARTS[n][0] for n in names)) or "its own inputs"      # noqa: E731
        out = ["# What rests on what\n\nThis is how the program knows what is out of date. A result stands as long as each thing in its row is what it was. The clock plays no part.\n",
               "## The calculations of a project\n", "| Calculation | It rests on its settings and on |", "|---|---|"]
        out += [f"| {title(k)} | {of(v)} |" for k, v in S.STEP_READS.items()]
        out += ["", "## The tools in a project\n", "Beside the inputs you give, each tool takes from the project:\n", "| Tool | It rests on |", "|---|---|"]
        out += [f"| {self.tool_link(k)} | {of(v)} |" for k, v in S.READS.items() if k in self.tools_]
        return "\n".join(out) + "\n"

    def commands(self) -> str:
        from bohemian_wind import __main__ as door  # noqa: PLC0415
        rows = [re.split(r"\s{2,}", ln.strip().replace("python -m bohemian_wind", "bohemian-wind"), maxsplit=1) for ln in door.__doc__.splitlines() if ln.startswith("    python")]
        return ("# Every command\n\nWhat the screens do, the command line does too. After the setup program the command is `bohemian-wind`; from the code it is `python main.py`.\n\n| Command | What it does |\n|---|---|\n"
                + "\n".join(f"| `{r[0]}` | {cell(r[1] if len(r) > 1 else '')} |" for r in rows) + "\n\n`bohemian-wind COMMAND --help` says the rest.\n")

    def assistant(self) -> str:
        return (f"# The assistant's {len(self.mcp.TOOLS)} tools\n\nAn AI assistant on your computer can use the program through `bohemian-wind mcp`. It can ask for a run and read what came out. It cannot write a number into a "
                "result. Nothing listens on the network.\n\n| Tool | What it does |\n|---|---|\n" + "\n".join(f"| `{t['name']}` | {cell(t['description'])} |" for t in self.mcp.TOOLS) + "\n")

    def tests(self) -> str:
        """Each file of tests with its own first line and the number of its tests."""
        rows, n = [], 0
        for f in sorted((ROOT / "tests").glob("test_*.py")):
            tree = ast.parse(f.read_text(encoding="utf-8"))
            k = sum(isinstance(x, ast.FunctionDef) and x.name.startswith("test") for x in ast.walk(tree))
            doc = (ast.get_docstring(tree) or "").strip().split("\n\n")[0]
            rows.append(f"| `{f.name}` | {k} | {cell(re.sub(r'(?<=[.]) .*', '', ' '.join(doc.split()))) or cell(f.stem[5:].replace('_', ' '))} |")
            n += k
        return (f"# Every test\n\n{len(rows)} files hold {n} tests, many of them run with several cases. They run on Windows and on Linux after every change. A test proves that the program does what it says. "
                "It does not prove that a model fits a site.\n\n| File | Tests | What it holds |\n|---|---:|---|\n" + "\n".join(rows) + "\n")

    NAMES = ("tasks", "tools", "reports", "models", "rests", "commands", "assistant", "tests")


# ---------- the numbers in the chapters ----------

def value_of(name: str):
    """energy.budget.Z90 -> the constant of the program."""
    mod, _, attr = name.rpartition(".")
    return getattr(importlib.import_module(f"bohemian_wind.{mod}"), attr)


def filled(text: str, lists: Lists) -> str:
    from bohemian_wind import definitions  # noqa: PLC0415
    from bohemian_wind.energy import budget  # noqa: PLC0415
    counts = {"count.tools": len(lists.tools_), "count.models": len(lists.models_.catalogue()), "count.reports": len(lists.reporting.REPORTS), "count.assistant": len(lists.mcp.TOOLS),
              "count.losses": len(budget.DEFAULT_LOSSES), "losses.total": round(100 * (1 - budget.loss_factor()), 1)}
    how = {"pct": lambda v: f"{100 * v:g} %", "thousands": lambda v: f"{v:,.0f}", "km": lambda v: f"{v / 1000:g}", "": lambda v: f"{v:g}" if isinstance(v, (int, float)) else str(v)}

    def one(m) -> str:
        name, _, form = m[1].partition("|")
        if name.startswith("start:"):
            q = definitions.QUANTITIES[name[6:]]
            return f"{q.start:g} {q.unit}".strip()
        return how[form](counts[name] if name in counts else value_of(name))
    return re.sub(r"\{\{([^}]+)\}\}", one, text)


# ---------- the book ----------

def key_of(name: str) -> str:
    return name.replace("lists.", "lists-") if name.startswith("lists.") else slug(re.sub(r"\.md$", "", name))


def names() -> list:
    """[(part, [pages])], the folders written out and each page once."""
    out, seen = [], set(LEFT_OUT)
    for title, pages in PARTS:
        mine = []
        for p in pages:
            for q in sorted(f.relative_to(DOCS).as_posix() for f in (DOCS / p[:-2]).glob("*.md")) if p.endswith("/*") else [p]:
                if q not in seen and not (p.endswith("/*") and any(q in ps for _, ps in PARTS)):
                    seen.add(q)
                    mine.append(q)
        out.append((title, mine))
    return out


class Book:
    def __init__(self):
        self.troubles, self.lists = [], Lists()
        self.parts = names()
        inside = {p for _, ps in self.parts for p in ps}
        self.pages = {}

        def link(page: str, ref: str) -> str:
            if ref.startswith(("http:", "https:", "mailto:", "#tool-", "#lists-")):
                return ref
            if ref.startswith("#"):
                return f"#{key_of(page)}--{slug(ref[1:])}"
            path, _, anchor = ref.partition("#")
            base = DOCS / page if not page.startswith("lists.") else DOCS / "x"
            if path and not (base.parent / path).exists():
                self.troubles.append(f"{page}: the link to {ref} leads nowhere")
                return "#"
            full = (base.parent / path).resolve() if path else base.resolve()
            rel = full.relative_to(DOCS).as_posix() if full.is_relative_to(DOCS) else ""
            if rel in inside:
                return "#" + key_of(rel) + (f"--{slug(anchor)}" if anchor else "")
            return SITE + full.relative_to(ROOT).as_posix() + (f"#{anchor}" if anchor else "")

        for name in [p for _, ps in self.parts for p in ps]:
            text = getattr(self.lists, name[6:])() if name.startswith("lists.") else (DOCS / name).read_text(encoding="utf-8")
            if name.startswith("handbook/"):
                text = filled(text, self.lists)
            page = Page(name, text, link)
            page.html = re.sub(r'<h3 id="[^"]*">(.*?) \{#([\w-]+)\}</h3>', r'<h3 id="\2">\1</h3>', page.html)       # a tool's card has the tool's own name
            page.heads = [(n, m[2], m[1]) if (m := re.match(r"(.*?) \{#([\w-]+)\}$", t)) else (n, h, t) for n, h, t in page.heads]
            self.pages[name] = page
        self.check()

    def check(self) -> None:
        """Every link inside the book leads to a place in it, every name of the code is there, every tool has its card and its page."""
        ids = {p.key for p in self.pages.values()} | {h for p in self.pages.values() for _, h, _ in p.heads}
        for p in self.pages.values():
            for ref in re.findall(r'href="#([^"]+)"', p.html):
                if html.unescape(ref) not in ids:
                    self.troubles.append(f"{p.name}: no place called {ref}")
        for t in self.lists.tools_:
            if f"tool-{t}" not in ids:
                self.troubles.append(f"The tool {t} has no card")
        for name, p in self.pages.items():
            if name.startswith("handbook/"):
                self.troubles += [f"{name}: {x}" for x in missing_names(p.html)]

    def page(self) -> str:
        from bohemian_wind import __version__  # noqa: PLC0415
        nav, body, first = [], [], next(iter(self.pages.values())).key
        for title, ps in self.parts:
            nav.append(f"<h2>{html.escape(title)}</h2><ul>" + "".join(f'<li><a href="#{self.pages[p].key}">{html.escape(self.pages[p].title)}</a></li>' for p in ps) + "</ul>")
            for p in ps:
                g = self.pages[p]
                sub = [(h, t) for n, h, t in g.heads if n == 2]
                here = '<nav class="here" aria-label="On this page"><b>On this page</b>' + "".join(f'<a href="#{h}">{t}</a>' for h, t in sub) + "</nav>" if len(sub) > 3 else ""
                body.append(f'<article id="{g.key}" data-title="{html.escape(g.title)}" data-part="{html.escape(title)}"{"" if g.key == first else " hidden"}><div class="text">{g.html}</div>{here}</article>')
        say = {"title": "Bohemian Wind: the handbook", "version": __version__, "notice": html.escape(NOTICE), "nav": "".join(nav), "body": "\n".join(body), "css": CSS, "js": JS}
        return re.sub(r"@@(\w+)@@", lambda m: say[m[1]], SHELL)


def missing_names(text: str) -> list:
    """The names in code letters that are meant for a place in the program and are not there: energy.record.of, toolbox/storage.py."""
    out, pkg = [], ROOT / "bohemian_wind"
    for c in {html.unescape(x) for x in re.findall(r"<code[^>]*>([^<]+)</code>", text)}:
        if re.fullmatch(r"[\w/]+(\.(py|js))|[\w]+/([\w]+/)*", c):
            if not any((base / c).exists() for base in (pkg, ROOT)) and not re.fullmatch(r"(runs|longterm|terrain|maps|constraints|layout|layouts|environment|tools|reports|earlier)/", c):
                out.append(f"{c} is not there")
        elif re.fullmatch(r"[a-z_0-9]+(\.[A-Za-z_0-9]+)+", c) and not c.endswith((".json", ".md", ".txt")):
            parts = c.split(".")
            for k in range(len(parts), 0, -1):
                try:
                    at = importlib.import_module("bohemian_wind." + ".".join(parts[:k]))
                except ImportError:
                    continue
                break
            else:
                at, k = None, 0
            for name in parts[k:]:
                at = getattr(at, name, None)
            if at is None:
                out.append(f"{c} is not in the program")
    return sorted(out)


CSS = """
:root{color-scheme:light dark;--plane:#F5F5F7;--surface:#fff;--ink:#1D1D1F;--ink2:#424245;--muted:#6E6E73;--line:rgba(0,0,0,.1);--teal:#007A74;--tint:rgba(0,122,116,.09);--code:#F2F2F4;--warn:#FFF8EC;--warnline:rgba(178,94,0,.3)}
@media (prefers-color-scheme:dark){:root{--plane:#0A1210;--surface:#101A17;--ink:#EAF2EE;--ink2:#B4C4BC;--muted:#8DA198;--line:#223530;--teal:#3FB5AC;--tint:rgba(63,181,172,.13);--code:#16231F;--warn:#1b1d12;--warnline:#6b5413}}
*{box-sizing:border-box}html{scroll-padding-top:68px}
body{margin:0;background:var(--plane);color:var(--ink);font:16px/1.6 "Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif}
a{color:var(--teal)}a:focus-visible,button:focus-visible,input:focus-visible,[tabindex]:focus-visible{outline:2px solid var(--teal);outline-offset:2px;border-radius:4px}
header{position:sticky;top:0;z-index:3;display:flex;gap:14px;align-items:center;height:56px;padding:0 18px;background:var(--surface);border-bottom:1px solid var(--line)}
header b{font-size:17px;white-space:nowrap}header .v{color:var(--muted);font-size:13px;white-space:nowrap}
header input{flex:1;max-width:460px;margin-left:auto;font:inherit;padding:7px 12px;border:1px solid var(--line);border-radius:9px;background:var(--plane);color:var(--ink);min-width:0}
header button{font:inherit;font-size:14px;padding:7px 12px;border:0;border-radius:9px;background:var(--code);color:var(--ink);cursor:pointer}#menu{display:none}
main{display:grid;grid-template-columns:270px minmax(0,1fr);max-width:1360px;margin:0 auto}
#nav{position:sticky;top:56px;align-self:start;height:calc(100vh - 56px);overflow:auto;padding:14px 10px 40px 18px;border-right:1px solid var(--line)}
#nav h2{font-size:13px;color:var(--muted);margin:18px 0 4px;font-weight:600}#nav ul{list-style:none;margin:0;padding:0}
#nav a{display:block;padding:4px 10px;border-radius:7px;color:var(--ink2);text-decoration:none;font-size:14.5px;line-height:1.35}#nav a:hover{background:var(--code)}#nav a[aria-current]{background:var(--tint);color:var(--teal);font-weight:600}
#book{padding:26px 40px 90px;min-width:0}#found{max-width:860px}article:not([hidden]){display:grid;grid-template-columns:minmax(0,860px) 190px;gap:0 34px;align-items:start}
h1{font-size:32px;line-height:1.2;margin:.2em 0 .6em;letter-spacing:-.01em}h2{font-size:23px;line-height:1.3;margin:1.7em 0 .5em}h3{font-size:18.5px;margin:1.6em 0 .35em}h4{font-size:16px;margin:1.3em 0 .3em}
p,ul,ol{margin:.6em 0}li{margin:.25em 0}code{font:13.8px/1.5 Consolas,"SF Mono",Menlo,monospace;background:var(--code);padding:.1em .35em;border-radius:5px;overflow-wrap:anywhere}
p>code:only-child{display:block;padding:10px 14px;white-space:pre-wrap;font-size:14.5px;border-radius:9px}
pre{background:var(--code);padding:12px 14px;border-radius:10px;overflow:auto}pre code{background:none;padding:0;white-space:pre;overflow-wrap:normal}
aside{background:var(--warn);border:1px solid var(--warnline);border-radius:10px;padding:4px 16px;margin:1em 0;font-size:15px}
.wide{overflow-x:auto;margin:1em 0;border:1px solid var(--line);border-radius:10px;background:var(--surface)}table{border-collapse:collapse;width:100%;font-size:14.5px;line-height:1.45}
th,td{text-align:left;vertical-align:top;padding:8px 12px;border-bottom:1px solid var(--line)}tr:last-child td{border-bottom:0}td code{white-space:nowrap}td code.long{white-space:normal}th{font-weight:600;color:var(--ink2);background:var(--code)}.num{text-align:right;font-variant-numeric:tabular-nums}
img{max-width:100%;height:auto;border-radius:10px;border:1px solid var(--line)}
.here{position:sticky;top:76px;max-height:calc(100vh - 100px);overflow:auto;padding:4px 0 4px 14px;border-left:2px solid var(--line);font-size:13.5px;line-height:1.35}.here b{display:block;color:var(--muted);margin-bottom:4px}.here a{display:block;padding:3px 0;text-decoration:none;color:var(--ink2)}
#found li{margin:.8em 0}#found small{display:block;color:var(--muted)}mark{background:var(--tint);color:inherit;border-radius:3px}
footer{padding:14px 20px;border-top:1px solid var(--line);color:var(--muted);font-size:13px;text-align:center}
@media (max-width:1180px){article:not([hidden]){display:flex;flex-direction:column;align-items:stretch}.here{position:static;order:-1;max-height:none;margin:0 0 14px}}
@media (max-width:820px){main{display:block}#menu{display:block}header{gap:8px;padding:0 12px}header b,header .v,header .print{display:none}header input{max-width:none;margin:0}.here{display:none}#nav{display:none;position:fixed;inset:56px 0 0;height:auto;background:var(--plane);z-index:2;border:0}body.open #nav{display:block}#nav a{padding:9px 10px;font-size:16px}#book{padding:18px 16px 70px}h1{font-size:26px}h2{font-size:21px}}
@media print{header,#nav,.here{display:none!important}main,article:not([hidden]){display:block}#book{padding:0}body{background:#fff;color:#000;font-size:11pt}article{max-width:none}.wide{overflow:visible}}
"""
JS = """
const $=(s,e=document)=>e.querySelector(s),all=(s,e=document)=>[...e.querySelectorAll(s)],book=$('#book'),found=$('#found'),q=$('#q'),pages=all('article');
const show=()=>{let id=decodeURIComponent(location.hash.slice(1)),at=id&&document.getElementById(id),page=at?at.closest('article'):pages[0];if(id&&!page)return;
 found.hidden=true;pages.forEach(p=>p.hidden=p!==page);all('#nav a').forEach(a=>a.getAttribute('href')==='#'+page.id?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
 document.title=page.dataset.title+' - Bohemian Wind';document.body.classList.remove('open');at&&at!==page?at.scrollIntoView():scrollTo(0,0)};
const said=e=>{const w=document.createTreeWalker(e,4),out=[];while(w.nextNode())out.push(w.currentNode.data);return out.join(e.matches('.wide,ul,ol')?' ':'')};
const text=pages.map(p=>({p,parts:(()=>{const out=[];let now={id:p.id,title:p.dataset.title,words:''};for(const e of $('.text',p).children){if(/^H[123]$/.test(e.tagName)){out.push(now);now={id:e.id||p.id,title:e.textContent,words:''}}else now.words+=' '+said(e)}out.push(now);return out})()}));
const esc=s=>s.replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
const look=()=>{const w=q.value.trim().toLowerCase().split(/\\s+/).filter(Boolean);if(!w.length)return show();const hits=[];
 for(const {p,parts} of text)for(const s of parts){const t=s.title.toLowerCase(),b=s.words.toLowerCase();if(w.every(x=>t.includes(x)||b.includes(x)))hits.push([w.filter(x=>t.includes(x)).length*10+(w.length>1&&b.includes(w.join(' '))?4:0),p,s,b])}
 hits.sort((a,b)=>b[0]-a[0]);pages.forEach(p=>p.hidden=true);found.hidden=false;
 found.innerHTML='<h1>'+(hits.length?hits.length+(hits.length===1?' place':' places'):'Nothing found')+'</h1>'+(hits.length?'<ul>'+hits.slice(0,60).map(([,p,s,b])=>{let i=Math.max(0,b.indexOf(w.find(x=>b.includes(x))||'')-60);if(i)i=s.words.indexOf(' ',i)+1;
 let cut=esc(s.words.slice(i,i+190));for(const x of w)cut=cut.replace(new RegExp(esc(x).replace(/[.*+?^${}()|[\\]\\\\]/g,'\\\\$&'),'gi'),m=>'<mark>'+m+'</mark>');return '<li><a href="#'+s.id+'">'+esc(s.title)+'</a><small>'+esc(p.dataset.part)+': '+esc(p.dataset.title)+'</small>'+cut+' ...</li>'}).join('')+'</ul>':'<p>Try one word, or part of one.</p>');scrollTo(0,0)};
addEventListener('hashchange',()=>{q.value='';show()});q.addEventListener('input',look);found.addEventListener('click',e=>{const a=e.target.closest('a');if(a&&a.getAttribute('href')===location.hash){q.value='';show()}});
addEventListener('keydown',e=>{if(e.key==='/'&&e.target!==q){e.preventDefault();q.focus()}if(e.key==='Escape'&&e.target===q){q.value='';show()}});
$('#menu').addEventListener('click',()=>document.body.classList.toggle('open'));$('.print').addEventListener('click',()=>print());show();
"""
SHELL = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>@@title@@</title><style>@@css@@</style></head>
<body><header><button id="menu" type="button" aria-label="Contents">Contents</button><b>Bohemian Wind handbook</b><span class="v">@@version@@</span><input id="q" type="search" placeholder="Search, or press /" aria-label="Search the handbook"><button class="print" type="button">Print this page</button></header>
<main><nav id="nav" aria-label="Contents">@@nav@@</nav><div id="book"><section id="found" hidden aria-live="polite"></section>
@@body@@
</div></main><footer>@@notice@@</footer><script>@@js@@</script></body></html>
"""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", nargs="?", default="Bohemian_Wind_Handbook.html")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    book = Book()
    for t in book.troubles:
        print(t)
    if a.check or book.troubles:
        print("The handbook holds." if not book.troubles else f"{len(book.troubles)} things do not hold.")
        return 1 if book.troubles else 0
    text = book.page()
    Path(a.out).write_text(text, encoding="utf-8", newline="\n")
    print(f"{a.out}: {len(book.pages)} pages, {len(text.encode()) / 1e6:.1f} MB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
