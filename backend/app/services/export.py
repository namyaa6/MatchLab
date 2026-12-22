"""PDF and Word export of a saved resume draft. Files go to data/private/exports/ (git-ignored) and are also returned for download."""
from __future__ import annotations

import io
import re
from pathlib import Path
from xml.sax.saxutils import escape

from .. import config
from .draft import Draft

_SAFE = re.compile(r"[^A-Za-z0-9 ._-]")


def safe_filename(stem: str, ext: str) -> str:
    """Letters, digits, spaces and . _ - only; never starts with a dot; never empty; no path parts."""
    s = _SAFE.sub("", stem or "")
    s = re.sub(r"\s+", " ", s).strip(" .-_")
    s = re.sub(r"\.{2,}", ".", s)[:80].strip(" .-_") or "resume"
    return f"{s}.{ext}"


def _pdf_text(t: str) -> str:
    return (t or "").encode("cp1252", "replace").decode("cp1252")        # the built-in PDF fonts are Latin-1 style


def contact_line(d: Draft) -> str:
    h = d.header
    return "  |  ".join(x for x in [h.email, h.phone, *h.links] if x.strip())


def render_pdf(d: Draft) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import HRFlowable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    ink, grey = colors.HexColor("#231d17"), colors.HexColor("#4f463d")
    name = ParagraphStyle("name", fontName="Helvetica-Bold", fontSize=24, leading=28, textColor=ink)
    contact = ParagraphStyle("contact", fontName="Helvetica", fontSize=9, leading=12, textColor=grey, spaceAfter=4)
    head = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=11, leading=13, textColor=ink, spaceBefore=8)
    item = ParagraphStyle("item", fontName="Helvetica-Bold", fontSize=9.5, leading=12, textColor=ink)
    sub = ParagraphStyle("sub", fontName="Helvetica", fontSize=9, leading=12, textColor=grey, alignment=TA_RIGHT)
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9.5, leading=12.5, textColor=ink, leftIndent=10, bulletIndent=1)
    plain = ParagraphStyle("plain", parent=body, leftIndent=0)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=28, rightMargin=28, topMargin=28, bottomMargin=28,
                            title="Resume", author="")
    width = A4[0] - doc.leftMargin - doc.rightMargin
    P = lambda t, st, **kw: Paragraph(escape(_pdf_text(t)), st, **kw)           # noqa: E731
    flow = []
    if d.header.name.strip():
        flow.append(P(d.header.name, name))
    if contact_line(d):
        flow.append(P(contact_line(d), contact))
    for sec in d.sections:
        if not any(i.heading or i.sub or any(b.text.strip() for b in i.bullets) for i in sec.items):
            continue
        flow += [P(sec.title.upper(), head), HRFlowable(width="100%", thickness=0.6, color=ink, spaceBefore=1, spaceAfter=3)]
        for it in sec.items:
            if it.heading or it.sub:
                t = Table([[P(it.heading, item), P(it.sub, sub)]], colWidths=[width * 0.66, width * 0.34])
                t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                       ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                flow.append(t)
            for b in it.bullets:
                if b.text.strip():
                    flow.append(P(b.text, plain) if sec.kind == "skills" else Paragraph(escape(_pdf_text(b.text)), body, bulletText="•"))
            flow.append(Spacer(1, 3))
    if not flow:
        flow.append(P("Resume", name))
    doc.build(flow)
    return buf.getvalue()


def render_docx(d: Draft) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Mm, Pt, RGBColor

    doc = Document()
    sec0 = doc.sections[0]
    sec0.page_width, sec0.page_height = Mm(210), Mm(297)
    sec0.left_margin = sec0.right_margin = Mm(11)
    sec0.top_margin = sec0.bottom_margin = Mm(10)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = "Calibri", Pt(10)
    normal.paragraph_format.space_after = Pt(0)

    def para(text="", bold=False, size=None, color=None, align=None, style=None, before=0, after=0):
        p = doc.add_paragraph(style=style)
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
        if align:
            p.alignment = align
        if text:
            r = p.add_run(text)
            r.bold = bold
            if size:
                r.font.size = Pt(size)
            if color:
                r.font.color.rgb = RGBColor.from_string(color)
        return p

    def rule(p):
        bd = OxmlElement("w:pBdr"); b = OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "4"), ("w:space", "1"), ("w:color", "231D17")):
            b.set(qn(k), v)
        bd.append(b); p._p.get_or_add_pPr().append(bd)

    if d.header.name.strip():
        para(d.header.name, bold=True, size=22)
    if contact_line(d):
        para(contact_line(d), size=9, color="4F463D", after=4)
    for sec in d.sections:
        if not any(i.heading or i.sub or any(b.text.strip() for b in i.bullets) for i in sec.items):
            continue
        rule(para(sec.title.upper(), bold=True, size=11, before=8, after=2))
        for it in sec.items:
            if it.heading or it.sub:
                p = para(before=2)
                p.paragraph_format.tab_stops.add_tab_stop(Mm(188), alignment=2)       # right-aligned tab: dates at the right edge
                r = p.add_run(it.heading); r.bold = True
                if it.sub:
                    r2 = p.add_run("\t" + it.sub); r2.font.size = Pt(9)
            for b in it.bullets:
                if b.text.strip():
                    para(b.text, style=None if sec.kind == "skills" else "List Bullet")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def write_export(draft: Draft, job_title: str, fmt: str) -> tuple[Path, bytes]:
    data = render_pdf(draft) if fmt == "pdf" else render_docx(draft)
    name = safe_filename(f"{draft.header.name or 'Resume'} - {job_title} - resume", fmt)
    config.EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.EXPORTS_DIR / name
    assert path.resolve().parent == config.EXPORTS_DIR.resolve()
    path.write_bytes(data)
    return path, data
