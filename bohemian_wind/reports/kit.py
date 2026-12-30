"""Word documents from the program's report template.

template.docx beside this file carries the styles, the line under the header and the page foot; this module fills it
with the name, the logo and the foot line of whoever made the report (issuer.py): a cover, document control, numbered headings, tables with the teal header row, figures with captions,
and the notice every estimate carries. Needs the python-docx package.
"""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from .. import issuer, trial
from ..notices import ESTIMATE_NOTE as NOTICE    # [COMPLIANCE] on the cover and under every estimate; never removed

TEMPLATE = Path(__file__).with_name("template.docx")
NAVY, TEAL, TINT, GREY, AMBER_FILL, AMBER = "222952", "008781", "E6F3F2", "7F7F7F", "FFF6DD", "EDA100"
BULLET_NUM_ID = 8                     # a round-bullet list of the template
TEXT_W_CM = 15.9                      # A4 less the template's margins


class ReportError(RuntimeError):
    pass


def available() -> bool:
    try:
        import docx  # noqa: F401, PLC0415
    except ImportError:
        return False
    return TEMPLATE.is_file()


class Report:
    def __init__(self, kind: str, project: str, doc_id: str, lines: list | None = None, date: datetime | None = None,
                 by: dict | None = None):
        """kind: the report's name on the cover ("Wind Resource Analysis"); project: the project's name;
        lines: further cover lines (mast, place); by: who the report is from (issuer.details), else nobody named."""
        try:
            from docx import Document  # noqa: PLC0415
        except ImportError as e:
            raise ReportError("The Word reports need the python-docx package (pip install python-docx).") from e
        if not TEMPLATE.is_file():
            raise ReportError(f"The report template is missing: {TEMPLATE}")
        self.doc = Document(str(TEMPLATE))
        self.by = by or {}
        self.kind, self.project, self.doc_id = kind, project, f"{self.by.get('prefix') or ''}{doc_id}"
        self.date = date or datetime.now()
        self.n_fig = self.n_tab = 0
        self._foot()
        self.doc.core_properties.title = f"{kind}: {project}"
        self.doc.core_properties.author = self.doc.core_properties.last_modified_by = issuer.who(self.by)
        self._from()
        self.doc.core_properties.created = self.doc.core_properties.modified = self.date
        self._cover(lines or [])

    # ---------- pieces of the page ----------

    @staticmethod
    def _dated(p, text: str) -> None:
        """The document's number and date where the template says [Month Year]; the page number beside it stays."""
        for r in p.runs:
            if "[Month Year]" in r.text:
                r.text = text

    def _foot(self) -> None:
        text = f"{self.doc_id}  ·  {self.date:%d %B %Y}"
        for sec in self.doc.sections:
            for part in (sec.footer, sec.first_page_footer, sec.header, sec.first_page_header):
                for p in part.paragraphs:
                    self._dated(p, text)
                for tb in part.tables:
                    for cell in tb._cells:
                        for p in cell.paragraphs:
                            self._dated(p, text)

    def _from(self) -> None:
        """The header and the page foot of whoever made the report: the logo, or the name where there is none, above the
        header's line, and the foot line in the middle of the foot. Nothing where nothing was given."""
        from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: PLC0415
        from docx.shared import Cm, Pt  # noqa: PLC0415
        head = self.by.get("organisation") or self.by.get("name") or ""
        for sec in self.doc.sections:
            for part in (sec.header, sec.first_page_header):
                if not (self.by.get("logo") or head):
                    continue
                p = part.paragraphs[0].insert_paragraph_before()
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
                p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(0)
                if self.by.get("logo"):
                    pic = p.add_run().add_picture(self.by["logo"], height=Cm(0.8))
                    if pic.width > Cm(4.5):                                      # a wide logo: as wide as fits, lower
                        pic.height, pic.width = int(pic.height * Cm(4.5) / pic.width), Cm(4.5)
                else:
                    self._run(p, head, size=8, colour=TEAL)
            for part in (sec.footer, sec.first_page_footer):
                if self.by.get("footer"):
                    p = part.add_paragraph(style=part.paragraphs[0].style)
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                    self._run(p, self.by["footer"], size=8, colour=NAVY)

    def _run(self, p, text: str, *, bold=False, italic=False, size=None, colour=None):
        from docx.shared import Pt, RGBColor  # noqa: PLC0415
        r = p.add_run(text)
        r.bold, r.italic = bold or None, italic or None
        if size:
            r.font.size = Pt(size)
        if colour:
            r.font.color.rgb = RGBColor.from_string(colour)
        return r

    def _para(self, text: str = "", *, align=None, before=0, after=6, keep=False, **run):
        from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: PLC0415
        from docx.shared import Pt  # noqa: PLC0415
        p = self.doc.add_paragraph()
        f = p.paragraph_format
        f.space_before, f.space_after, f.keep_with_next = Pt(before), Pt(after), keep or None
        if align:
            p.alignment = {"center": WD_ALIGN_PARAGRAPH.CENTER, "right": WD_ALIGN_PARAGRAPH.RIGHT}[align]
        if text:
            self._run(p, text, **run)
        return p

    def _cover(self, lines: list) -> None:
        from docx.shared import Cm  # noqa: PLC0415
        self._para(after=30)
        self._para(self.kind, align="center", bold=True, size=20, colour=NAVY, after=8)
        self._para(self.project, align="center", size=14, colour=NAVY, after=4)
        for ln in lines:
            self._para(ln, align="center", size=11, colour=GREY, after=2)
        self._para(f"{self.doc_id}  ·  Rev 00", align="center", size=9, colour=TEAL, before=6, after=40)
        if self.by.get("logo"):
            p = self._para(align="center", after=18)
            pic = p.add_run().add_picture(self.by["logo"], width=Cm(9.5))
            if pic.height > Cm(5):                                               # a square or tall logo
                pic.width, pic.height = int(pic.width * Cm(5) / pic.height), Cm(5)
        self._para(f"Prepared by {issuer.who(self.by)}" if issuer.named(self.by) else issuer.NOT_NAMED, align="center", size=11,
                   colour=NAVY, after=22)
        self._para(f"{self.date:%B %Y}", align="center", italic=True, size=11, colour=GREY, after=60)
        self.flag(NOTICE)
        self._cover_end = self.page_break()

    def control(self, basis: list | None = None) -> None:
        """Document control and what the document rests on."""
        self.title("Document control")
        self.table(["Rev", "Date", "Description", "Prepared by", "Reviewed", "Approved"],
                   [["00", f"{self.date:%d/%m/%Y}", "First issue, generated from the project's results", issuer.who(self.by), "", ""]],
                   widths=[1.2, 2.3, 5.6, 2.9, 1.9, 2.0], caption=None)
        self.small(f"Generated by Bohemian Wind v{trial.version()}, free open-source software. A person named under "
                   "Reviewed and Approved takes the document as their own; until then it is a machine-made draft.")
        if basis:
            self.title("What this document rests on")
            self.kv(basis, caption=None)

    def contents(self) -> None:
        """The list of chapters. It is filled in when the report is saved, from the chapters it then has."""
        self.title("Contents")
        self._contents_end = self.page_break()

    def _fill_contents(self) -> None:
        from docx.shared import Pt  # noqa: PLC0415
        end = getattr(self, "_contents_end", None)
        if end is None:
            return
        chapters = [p.text for p in self.doc.paragraphs if p.style.name == "Heading 1"]
        for i, t in enumerate(chapters, 1):
            p = end.insert_paragraph_before()
            p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(0), Pt(2)
            self._run(p, f"{i}    {t}")
        self._contents_end = None

    def page_break(self):
        from docx.enum.text import WD_BREAK  # noqa: PLC0415
        p = self.doc.add_paragraph()
        p.add_run().add_break(WD_BREAK.PAGE)
        return p

    def cover_note(self, text: str) -> None:
        """A line on the cover, under the notice: how many points are open and where they are listed."""
        from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: PLC0415
        from docx.shared import Pt  # noqa: PLC0415
        end = getattr(self, "_cover_end", None)
        if end is None:
            return
        p = end.insert_paragraph_before()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(10), Pt(0)
        self._run(p, text, bold=True, size=10, colour=NAVY)

    def title(self, text: str) -> None:
        """A heading outside the numbering (document control, contents)."""
        self._para(text, bold=True, size=12, colour=NAVY, before=10, after=6, keep=True)

    def h1(self, text: str) -> None:
        self.doc.add_paragraph(text, style="Heading 1")

    def h2(self, text: str) -> None:
        self.doc.add_paragraph(text, style="Heading 2")

    def p(self, text: str) -> None:
        self._para(text, after=6)

    def small(self, text: str) -> None:
        self._para(text, size=8, colour=GREY, after=6)

    def note(self, text: str) -> None:
        self._para(text, italic=True, size=9, colour=GREY, after=6)

    def bullets(self, items: list) -> None:
        from docx.oxml import OxmlElement  # noqa: PLC0415
        from docx.oxml.ns import qn  # noqa: PLC0415
        for it in items:
            p = self.doc.add_paragraph(str(it), style="List Paragraph")
            num = OxmlElement("w:numPr")
            for tag, val in (("w:ilvl", "0"), ("w:numId", str(BULLET_NUM_ID))):
                e = OxmlElement(tag)
                e.set(qn("w:val"), val)
                num.append(e)
            p._p.get_or_add_pPr().append(num)

    def _shade(self, cell, fill: str) -> None:
        from docx.oxml import OxmlElement  # noqa: PLC0415
        from docx.oxml.ns import qn  # noqa: PLC0415
        sh = OxmlElement("w:shd")
        sh.set(qn("w:val"), "clear")
        sh.set(qn("w:color"), "auto")
        sh.set(qn("w:fill"), fill)
        cell._tc.get_or_add_tcPr().append(sh)

    def _borders(self, table, colour: str = "BFBFBF", left: str | None = None) -> None:
        from docx.oxml import OxmlElement  # noqa: PLC0415
        from docx.oxml.ns import qn  # noqa: PLC0415
        pr = table._tbl.tblPr
        b = OxmlElement("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            e = OxmlElement(f"w:{side}")
            thick = left and side == "left"
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), "24" if thick else "4")
            e.set(qn("w:space"), "0")
            e.set(qn("w:color"), left if thick else colour)
            b.append(e)
        pr.append(b)

    def _widths(self, table, widths_cm: list, header: bool = True) -> None:
        """Fixed column widths (set on the grid and on every cell: Word reads one, LibreOffice the other), rows that
        do not break across pages, and a header row that repeats."""
        from docx.oxml import OxmlElement  # noqa: PLC0415
        from docx.oxml.ns import qn  # noqa: PLC0415
        from docx.shared import Cm  # noqa: PLC0415
        lay = OxmlElement("w:tblLayout")
        lay.set(qn("w:type"), "fixed")
        table._tbl.tblPr.append(lay)
        for i, col in enumerate(table.columns):
            col.width = Cm(widths_cm[i])
        for n, row in enumerate(table.rows):
            pr = row._tr.get_or_add_trPr()
            pr.append(OxmlElement("w:cantSplit"))
            if header and n == 0:
                pr.append(OxmlElement("w:tblHeader"))
            for i, c in enumerate(row.cells):
                c.width = Cm(widths_cm[i])
        self._together(table, header)

    def _together(self, table, header: bool) -> None:
        """No page begins or ends with a heading row or a single row of a table: the heading row and the first two rows stay on one
        page, and so do the last two."""
        rows, first = table.rows, int(header)
        n = len(rows)
        for i in sorted({*range(min(first + 1, n - 1)), *([n - 2] if n - first >= 2 else [])}):
            for c in rows[i].cells:
                for p in c.paragraphs:
                    p.paragraph_format.keep_with_next = True

    def _keep_above(self) -> None:
        """The paragraph right above a table that has no caption of its own stays with it."""
        from docx.oxml.ns import qn  # noqa: PLC0415
        body = [e for e in self.doc.element.body if e.tag != qn("w:sectPr")]
        if body and body[-1].tag == qn("w:p") and self.doc.paragraphs[-1].text.strip():
            self.doc.paragraphs[-1].paragraph_format.keep_with_next = True

    def _cell(self, cell, text, *, bold=False, colour=None, size=8.5, align=None) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH  # noqa: PLC0415
        from docx.shared import Pt  # noqa: PLC0415
        p = cell.paragraphs[0]
        p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(2)
        if align == "right":
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        self._run(p, "" if text is None else str(text), bold=bold, colour=colour, size=size)

    def caption(self, kind: str, text: str) -> None:
        if kind == "Figure":
            self.n_fig += 1
            n = self.n_fig
        else:
            self.n_tab += 1
            n = self.n_tab
        self._para(f"{kind} {n}: {text}", italic=True, size=8.5, colour=GREY, align="center", before=3, after=8,
                   keep=kind == "Table")

    def table(self, head: list, rows: list, widths: list | None = None, caption: str | None = "", numeric_from: int | None = 1,
              size: float = 8.5) -> None:
        """A table with the template's teal header row. widths in cm (they are scaled to the text width);
        numeric_from: columns from this one on are set to the right when their text is a number."""
        from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: PLC0415
        if caption:
            self.caption("Table", caption)
        else:
            self._keep_above()
        n = len(head)
        widths = widths or [TEXT_W_CM / n] * n
        k = TEXT_W_CM / sum(widths)
        t = self.doc.add_table(rows=1, cols=n)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        self._borders(t)
        for i, h in enumerate(head):
            c = t.rows[0].cells[i]
            self._shade(c, TEAL)
            self._cell(c, h, bold=True, colour="FFFFFF", size=size)
        for r in rows:
            cells = t.add_row().cells
            for i, v in enumerate(list(r)[:n]):
                s = "" if v is None else str(v)
                num = numeric_from is not None and i >= numeric_from and s.replace(",", "").replace(".", "").replace("-", "").replace("+", "").replace("%", "").replace(" ", "").isdigit()
                self._cell(cells[i], s, size=size, align="right" if num else None)
        self._widths(t, [w * k for w in widths])
        self._para(after=4)

    def kv(self, rows: list, caption: str | None = "", label_cm: float = 5.4) -> None:
        """Label and value, the label on the template's pale teal."""
        from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: PLC0415
        if caption:
            self.caption("Table", caption)
        else:
            self._keep_above()
        t = self.doc.add_table(rows=0, cols=2)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        self._borders(t)
        for a, b in rows:
            c = t.add_row().cells
            self._shade(c[0], TINT)
            self._cell(c[0], a, bold=True, colour=NAVY)
            self._cell(c[1], b)
        self._widths(t, [label_cm, TEXT_W_CM - label_cm], header=False)
        self._para(after=4)

    def flag(self, text: str, label: str = "[COMPLIANCE]") -> None:
        """A boxed notice: the compliance flag, or a list of things to check."""
        from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: PLC0415
        from docx.shared import Cm, Pt  # noqa: PLC0415
        self._keep_above()
        t = self.doc.add_table(rows=1, cols=1)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        self._borders(t, colour=AMBER_FILL, left=AMBER)
        c = t.rows[0].cells[0]
        c.width = Cm(TEXT_W_CM)
        self._shade(c, AMBER_FILL)
        items = text if isinstance(text, (list, tuple)) else [text]
        for i, it in enumerate(items):
            p = c.paragraphs[0] if i == 0 else c.add_paragraph()
            p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(3)
            if i == 0 and label:
                self._run(p, label + " ", bold=True, size=9)
            self._run(p, str(it), size=9)
        self._para(after=4)

    def figure(self, image, caption: str, width_cm: float = 15.0) -> None:
        """image: PNG bytes, or the path of a picture. A map (a picture from the project's folder) says under it who
        prepared it, when a name was given."""
        from docx.shared import Cm  # noqa: PLC0415
        if image is None:
            return
        if isinstance(image, (str, Path)):
            if not Path(image).is_file():
                return
            src = str(image)
            if issuer.named(self.by):
                caption += f". Prepared by {issuer.who(self.by)}"
        else:
            src = io.BytesIO(image)
        p = self._para(align="center", after=0, keep=True)
        p.add_run().add_picture(src, width=Cm(min(width_cm, TEXT_W_CM)))
        self.caption("Figure", caption)

    def save(self, path) -> Path:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fill_contents()
        self.doc.save(str(path))
        return path
