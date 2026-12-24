"""PDF and Word export of a saved resume draft. Files go to data/private/exports/ (git-ignored) and are also returned for download.

Appearance comes from a ResumeStyle (colours, fonts, rules, bullets, margins); the words come only from the draft."""
from __future__ import annotations

import io
import re
from pathlib import Path
from xml.sax.saxutils import escape

from .. import config
from . import fonts
from .draft import Draft
from .resume_style import Font, LabelLine, ResumeStyle, default_style, font_class

_SAFE = re.compile(r"[^A-Za-z0-9 ._-]")


def safe_filename(stem: str, ext: str) -> str:
    """Letters, digits, spaces and . _ - only; never starts with a dot; never empty; no path parts."""
    s = _SAFE.sub("", stem or "")
    s = re.sub(r"\s+", " ", s).strip(" .-_")
    s = re.sub(r"\.{2,}", ".", s)[:80].strip(" .-_") or "resume"
    return f"{s}.{ext}"


def _pdf_text(t: str) -> str:
    return (t or "").encode("cp1252", "replace").decode("cp1252")        # keep to characters both the shipped and the built-in fonts have


def contact_line(d: Draft) -> str:
    h = d.header
    return "  |  ".join(x for x in [h.email, h.phone, *h.links] if x.strip())


# ---------------------------------------------------------------- fonts
# Inter and Montserrat ship with the app (OFL, backend/assets/fonts) and are used in the PDF when the style names them.
# Any other family, or a missing font file, falls back to the closest built-in PDF font. Word files only name the font.
_PDF = {"sans": ("Helvetica", "Helvetica-Bold", "Helvetica-Oblique", "Helvetica-BoldOblique"),
        "serif": ("Times-Roman", "Times-Bold", "Times-Italic", "Times-BoldItalic"),
        "mono": ("Courier", "Courier-Bold", "Courier-Oblique", "Courier-BoldOblique")}
_DOCX_FALLBACK = {"sans": "Arial", "serif": "Times New Roman", "mono": "Courier New"}


def pdf_font(f: Font) -> str:
    real = fonts.pdf_font_name(f.font, f.bold)
    if real:
        return real                                                     # no italic file is shipped: italic text uses the upright face
    return _PDF[font_class(f.font)][(1 if f.bold else 0) + (2 if f.italic else 0)]


def font_substitutions(style: ResumeStyle) -> dict[str, dict[str, str]]:
    """What each family in the style becomes: the font embedded in the PDF, and the font name written into Word files."""
    fams = {f.font for f in (style.name, style.tagline, style.contact, style.heading, style.item, style.sub, style.body,
                             style.skill_label.label, style.skill_label.value, style.used.label, style.used.value)}
    out = {}
    for fam in sorted(fams):
        out[fam] = {"pdf": fonts.pdf_font_name(fam, False) or _PDF[font_class(fam)][0], "word": fam,
                    "word_fallback": _DOCX_FALLBACK[font_class(fam)]}
    return out


def _cased(text: str, case: str) -> str:
    return text.upper() if case == "upper" else (text.title() if case == "title" else text)


def _is_url(t: str) -> bool:
    return bool(re.match(r"^https?://", t.strip(), re.I))


def bold_segments(text: str, phrases: list[str]) -> list[tuple[str, bool]]:
    """Split text into (piece, is_bold). Only phrases that really occur in the text are bold; nothing is added or reworded."""
    mask = [False] * len(text)
    for ph in sorted({p for p in phrases if p}, key=len, reverse=True):
        for m in re.finditer(re.escape(ph), text):
            for i in range(m.start(), m.end()):
                mask[i] = True
    out: list[tuple[str, bool]] = []
    for ch, b in zip(text, mask):
        if out and out[-1][1] == b:
            out[-1] = (out[-1][0] + ch, b)
        else:
            out.append((ch, b))
    return out


def _values(text: str, sep: str) -> str:
    """Comma-joined values re-joined with the style's separator (e.g. a middle dot)."""
    if sep == ",":
        return text
    return f" {sep} ".join(p.strip() for p in text.split(",") if p.strip())


def _list_values(items: list[str], sep: str) -> str:
    return (", " if sep == "," else f" {sep} ").join(i for i in items if i.strip())


def _square_bullet_paragraph(Paragraph, text, style, b):
    """A Paragraph that also draws a solid square bullet at the style's height above the first baseline."""
    class SquareBulletParagraph(Paragraph):
        def draw(self):
            super().draw()
            c = self.canv
            base = self.height - getattr(self.blPara, "ascent", self.style.fontSize)      # baseline of the first line
            c.saveState()
            c.setFillColor(style.bulletColor)
            c.rect(b.marker_x, base + b.rise - b.size / 2, b.size, b.size, stroke=0, fill=1)
            c.restoreState()
    return SquareBulletParagraph(text, style)


def render_pdf(d: Draft, style: ResumeStyle | None = None) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import BaseDocTemplate, Frame, HRFlowable, PageTemplate, Paragraph, Spacer, Table, TableStyle

    st = style or default_style()
    pg = st.page
    C = colors.HexColor
    align = TA_CENTER if st.name.align == "center" else TA_LEFT
    name = ParagraphStyle("name", fontName=pdf_font(st.name), fontSize=st.name.size, leading=st.name.size * 1.12, textColor=C(st.name.color), alignment=align)
    tagline = ParagraphStyle("tagline", fontName=pdf_font(st.tagline), fontSize=st.tagline.size, leading=st.tagline.size * 1.25,
                             textColor=C(st.tagline.color), alignment=align, spaceBefore=1)
    contact = ParagraphStyle("contact", fontName=pdf_font(st.contact), fontSize=st.contact.size, leading=st.contact.size * 1.35,
                             textColor=C(st.contact.color), spaceBefore=2, spaceAfter=2, alignment=align)
    head = ParagraphStyle("head", fontName=pdf_font(st.heading), fontSize=st.heading.size, leading=st.heading.size * 1.2,
                          textColor=C(st.heading.color), spaceBefore=st.heading.space_before + 2)
    item = ParagraphStyle("item", fontName=pdf_font(st.item), fontSize=st.item.size, leading=st.item.size * 1.25, textColor=C(st.item.color))
    sub = ParagraphStyle("sub", fontName=pdf_font(st.sub), fontSize=st.sub.size, leading=st.sub.size * 1.25, textColor=C(st.sub.color), alignment=TA_RIGHT)
    b = st.bullet
    mark = None if b.shape == "square" else (b.char if b.char.encode("cp1252", "ignore") else "\u2022")
    body = ParagraphStyle("body", fontName=pdf_font(st.body), fontSize=st.body.size, leading=st.body.leading, textColor=C(st.body.color),
                          leftIndent=b.text_indent, bulletIndent=b.marker_x, bulletFontName=pdf_font(st.body), bulletFontSize=st.body.size,
                          bulletColor=C(b.color))
    plain = ParagraphStyle("plain", parent=body, leftIndent=0)
    usedp = ParagraphStyle("used", parent=plain, fontName=pdf_font(st.used.value), fontSize=st.used.value.size, leading=st.used.value.size * 1.3,
                           textColor=C(st.used.value.color), spaceBefore=1)
    bold_body = pdf_font(st.body.model_copy(update={"bold": True}))

    def P(t, stl, **kw):
        return Paragraph(escape(_pdf_text(t)), stl, **kw)

    def rich(text: str, phrases: list[str]) -> str:
        return "".join(f'<font name="{bold_body}">{escape(_pdf_text(seg))}</font>' if is_b else escape(_pdf_text(seg))
                       for seg, is_b in bold_segments(text, phrases))

    def span(f: Font, text: str) -> str:
        return f'<font name="{pdf_font(f)}" color="{f.color}" size="{f.size}">{escape(_pdf_text(text))}</font>'

    def label_para(ll: LabelLine, label: str, values: str, stl):
        return Paragraph(f"{span(ll.label, label + ':')} {span(ll.value, values)}", stl)

    def draw_bands(canvas, _doc):
        canvas.saveState()
        for band in st.bands:
            canvas.setFillColor(C(band.color))
            y = pg.height - band.offset - band.height if band.edge == "top" else band.offset
            canvas.rect(0, y, pg.width, band.height, stroke=0, fill=1)
        canvas.restoreState()

    buf = io.BytesIO()
    doc = BaseDocTemplate(buf, pagesize=(pg.width, pg.height), title="Resume", author="",
                          leftMargin=pg.margin_left, rightMargin=pg.margin_right, topMargin=pg.margin_top, bottomMargin=pg.margin_bottom)
    width = pg.width - pg.margin_left - pg.margin_right
    doc.addPageTemplates([PageTemplate(id="p", onPage=draw_bands, frames=[Frame(
        pg.margin_left, pg.margin_bottom, width, pg.height - pg.margin_top - pg.margin_bottom,
        leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0, id="f")])])

    h = d.header
    flow = []
    if h.name.strip():
        flow.append(P(h.name, name))
    if h.tagline.strip():
        flow.append(P(h.tagline, tagline))
    if h.location.strip():
        flow.append(P(h.location, contact))
    parts = [escape(_pdf_text(x)) for x in (h.email, h.phone) if x.strip()]
    for x in h.links:
        if x.strip():
            t = escape(_pdf_text(x))
            inner = f'<font name="{pdf_font(st.contact.model_copy(update={"bold": st.contact.link_bold}))}" color="{st.contact.link_color}">{t}</font>'
            parts.append(f'<a href="{t}">{inner}</a>' if _is_url(x) else inner)
    if parts:
        flow.append(Paragraph(f"&nbsp;&nbsp;{escape(st.contact.separator)}&nbsp;&nbsp;".join(parts), contact))
    for sec in d.sections:
        if not any(i.heading or i.sub or i.skills_used or any(b_.text.strip() for b_ in i.bullets) for i in sec.items):
            continue
        flow.append(P(_cased(sec.title, st.heading.case), head))
        if st.heading.rule:
            flow.append(HRFlowable(width="100%", thickness=st.heading.rule.thickness, color=C(st.heading.rule.color),
                                   spaceBefore=st.heading.space_after, spaceAfter=3))
        for n_item, it in enumerate(sec.items):
            if n_item:
                flow.append(Spacer(1, st.item_gap if sec.kind not in ("skills", "summary") else 1.5))
            if sec.kind == "skills":                                                  # "Category: a, b, c" lines (a plain line when there is no category)
                for bl in it.bullets:
                    if bl.text.strip():
                        flow.append(label_para(st.skill_label, it.heading.strip(), _values(bl.text, st.skill_label.separator), plain)
                                    if it.heading.strip() else P(bl.text, plain))
                continue
            if it.heading or it.sub:
                if st.sub.align == "right" and it.sub:
                    sw = min(width * 0.5, stringWidth(_pdf_text(it.sub), pdf_font(st.sub), st.sub.size) + 6)      # as narrow as the dates allow
                    t = Table([[P(it.heading, item), P(it.sub, sub)]], colWidths=[width - sw, sw])
                    t.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                                           ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
                    flow.append(t)
                else:
                    line = escape(_pdf_text(it.heading))
                    if it.sub:
                        line += " " + span(st.sub, it.sub)
                    flow.append(Paragraph(line, item))
            if it.skills_used:
                flow.append(label_para(st.used, "Skills used", _list_values(it.skills_used, st.used.separator), usedp))
            for bl in it.bullets:
                if not bl.text.strip():
                    continue
                if sec.kind == "summary":
                    flow.append(Paragraph(rich(bl.text, bl.bold), plain))
                elif b.shape == "square":
                    flow.append(_square_bullet_paragraph(Paragraph, rich(bl.text, bl.bold), body, b))
                else:
                    flow.append(Paragraph(rich(bl.text, bl.bold), body, bulletText=mark))
    if not flow:
        flow.append(P("Resume", name))
    doc.build(flow)
    return buf.getvalue()


def _add_alt_font_names(doc, st: ResumeStyle) -> None:
    """Tell Word which installed font to use when the named one (e.g. Inter) is missing: the closest standard family."""
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    part = next((r.target_part for r in doc.part.rels.values() if r.reltype == RT.FONT_TABLE), None)
    if part is None:
        return
    xml = part.blob.decode("utf-8")
    add = ""
    for fam, info in font_substitutions(st).items():
        if f'w:name="{fam}"' not in xml:
            add += (f'<w:font w:name="{escape(fam)}"><w:altName w:val="{info["word_fallback"]}"/>'
                    f'<w:family w:val="{"roman" if font_class(fam) == "serif" else "modern" if font_class(fam) == "mono" else "swiss"}"/></w:font>')
    if add:
        part._blob = xml.replace("</w:fonts>", add + "</w:fonts>").encode("utf-8")


def render_docx(d: Draft, style: ResumeStyle | None = None) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    st = style or default_style()
    pg = st.page
    hexc = lambda c: c.lstrip("#").upper()                                           # noqa: E731
    doc = Document()
    sec0 = doc.sections[0]
    sec0.page_width, sec0.page_height = Pt(pg.width), Pt(pg.height)
    sec0.left_margin, sec0.right_margin = Pt(pg.margin_left), Pt(pg.margin_right)
    sec0.top_margin, sec0.bottom_margin = Pt(pg.margin_top), Pt(pg.margin_bottom)
    sec0.header_distance = sec0.footer_distance = Pt(0)
    normal = doc.styles["Normal"]
    normal.font.name, normal.font.size = st.body.font, Pt(st.body.size)            # the real font name; Word substitutes if it isn't installed
    normal.font.color.rgb = RGBColor.from_string(hexc(st.body.color))
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.line_spacing = Pt(st.body.leading)
    text_w = pg.width - pg.margin_left - pg.margin_right
    _add_alt_font_names(doc, st)

    def style_run(r, f: Font, color=None, bold=None, size=None):
        r.font.name = f.font
        r._r.get_or_add_rPr().rFonts.set(qn("w:eastAsia"), f.font)
        r.bold, r.italic = (f.bold if bold is None else bold), f.italic
        r.font.size = Pt(size or f.size)
        r.font.color.rgb = RGBColor.from_string(hexc(color or f.color))

    def para(before=0, after=0, align=None, leading=None):
        p = doc.add_paragraph()
        p.paragraph_format.space_before, p.paragraph_format.space_after = Pt(before), Pt(after)
        if leading:
            p.paragraph_format.line_spacing = Pt(leading)
        if align:
            p.alignment = align
        return p

    def rich_runs(p, text, phrases, f: Font):
        for seg, is_b in bold_segments(text, phrases):
            style_run(p.add_run(seg), f, bold=True if is_b else None)

    def border_bottom(p, color, thickness):
        bd = OxmlElement("w:pBdr"); b = OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", str(max(2, round(thickness * 8)))), ("w:space", "1"), ("w:color", hexc(color))):
            b.set(qn(k), v)
        bd.append(b); p._p.get_or_add_pPr().append(bd)

    def band_para(container, band):
        p = container.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = pf.space_after = Pt(0)
        pf.left_indent, pf.right_indent = Pt(-pg.margin_left), Pt(-pg.margin_right)       # full width, edge to edge
        pf.line_spacing = Pt(band.height)
        pPr = p._p.get_or_add_pPr()
        sp = pPr.find(qn("w:spacing"))
        if sp is not None:
            sp.set(qn("w:lineRule"), "exact")
        shd = OxmlElement("w:shd")
        for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", hexc(band.color))):
            shd.set(qn(k), v)
        pPr.append(shd)
        r = p.add_run(""); r.font.size = Pt(1)

    top = sorted([b for b in st.bands if b.edge == "top"], key=lambda b: b.offset)
    bottom = sorted([b for b in st.bands if b.edge == "bottom"], key=lambda b: -b.offset)
    for hf, bl in ((sec0.header, top), (sec0.footer, bottom)):
        if bl:
            for e in list(hf.paragraphs):
                e._p.getparent().remove(e._p)
            for band in bl:
                band_para(hf, band)

    centre = WD_ALIGN_PARAGRAPH.CENTER if st.name.align == "center" else None
    h = d.header
    if h.name.strip():
        style_run(para(align=centre, leading=st.name.size * 1.15).add_run(h.name), st.name)
    if h.tagline.strip():
        style_run(para(before=1, align=centre, leading=st.tagline.size * 1.25).add_run(h.tagline), st.tagline)
    if h.location.strip():
        style_run(para(before=2, align=centre, leading=st.contact.size * 1.35).add_run(h.location), st.contact)
    segs = [(x, False) for x in (h.email, h.phone) if x.strip()] + [(x, True) for x in h.links if x.strip()]
    if segs:
        p = para(before=2, after=2, align=centre, leading=st.contact.size * 1.35)
        for k, (t, is_link) in enumerate(segs):
            if k:
                style_run(p.add_run(f"  {st.contact.separator}  "), st.contact)
            style_run(p.add_run(t), st.contact, color=st.contact.link_color if is_link else None, bold=st.contact.link_bold if is_link else None)
    for sec in d.sections:
        if not any(i.heading or i.sub or i.skills_used or any(b.text.strip() for b in i.bullets) for i in sec.items):
            continue
        p = para(before=st.heading.space_before + 2, after=st.heading.space_after + 2, leading=st.heading.size * 1.2)
        p.paragraph_format.keep_with_next = True
        style_run(p.add_run(_cased(sec.title, st.heading.case)), st.heading)
        if st.heading.rule:
            border_bottom(p, st.heading.rule.color, st.heading.rule.thickness)
        for n_item, it in enumerate(sec.items):
            if sec.kind == "skills":
                for bl in it.bullets:
                    if bl.text.strip():
                        p = para(before=(1.5 if n_item else 0))
                        if it.heading.strip():
                            style_run(p.add_run(it.heading.strip() + ": "), st.skill_label.label)
                            style_run(p.add_run(_values(bl.text, st.skill_label.separator)), st.skill_label.value)
                        else:
                            style_run(p.add_run(bl.text), st.body)
                continue
            if it.heading or it.sub:
                p = para(before=(st.item_gap if n_item else 1), leading=st.item.size * 1.25)
                if st.sub.align == "right":
                    p.paragraph_format.tab_stops.add_tab_stop(Pt(text_w), alignment=2)        # right-aligned tab: dates at the right edge
                style_run(p.add_run(it.heading), st.item)
                if it.sub:
                    style_run(p.add_run(("\t" if st.sub.align == "right" else "  ") + it.sub), st.sub)
            if it.skills_used:
                p = para(before=1, leading=st.used.value.size * 1.3)
                style_run(p.add_run("Skills used: "), st.used.label)
                style_run(p.add_run(_list_values(it.skills_used, st.used.separator)), st.used.value)
            for bl in it.bullets:
                if not bl.text.strip():
                    continue
                if sec.kind == "summary":
                    rich_runs(para(), bl.text, bl.bold, st.body)
                    continue
                b = st.bullet
                p = para()
                p.paragraph_format.left_indent = Pt(b.text_indent)
                p.paragraph_format.first_line_indent = Pt(b.marker_x - b.text_indent)
                p.paragraph_format.tab_stops.add_tab_stop(Pt(b.text_indent))
                glyph = "\u25aa" if b.shape == "square" else b.char
                style_run(p.add_run(glyph + "\t"), st.body, color=b.color, size=(b.size * 1.9 if b.shape == "square" else st.body.size))
                rich_runs(p, bl.text, bl.bold, st.body)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def write_export(draft: Draft, job_title: str, fmt: str, style: ResumeStyle | None = None) -> tuple[Path, bytes]:
    data = render_pdf(draft, style) if fmt == "pdf" else render_docx(draft, style)
    name = safe_filename(f"{draft.header.name or 'Resume'} - {job_title} - resume", fmt)
    config.EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    path = config.EXPORTS_DIR / name
    assert path.resolve().parent == config.EXPORTS_DIR.resolve()
    path.write_bytes(data)
    return path, data
