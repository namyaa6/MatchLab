"""Look-and-feel of a resume (colours, sizes, font names, rules, bullets, margins), kept apart from its words.

`extract_style(pdf_bytes)` reads ONLY style from page 1 of a PDF: it never keeps, returns or stores any text. (The one
character it records is the bullet or contact separator, and only when that character is punctuation.) The result is a small
JSON stored per profile in the local database. Profiles with no stored style use `data/resume_style_default.json`, a tracked
file that holds style values only.
"""
from __future__ import annotations

import json
import re
import sqlite3
import statistics
from collections import Counter
from typing import Literal, Optional

from pydantic import Field

from .. import config
from ..schemas import Base

DEFAULT_PATH = config.DATA_DIR / "resume_style_default.json"
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class Font(Base):
    font: str = "Helvetica"                  # family name as found in the PDF (e.g. "Inter", "Montserrat")
    bold: bool = False
    italic: bool = False
    size: float = 9.5
    color: str = "#000000"


class Name(Font):
    align: Literal["left", "center"] = "left"


class Contact(Font):
    separator: str = "|"
    link_color: str = "#000000"
    link_bold: bool = False


class Rule(Base):
    color: str = "#000000"
    thickness: float = 0.6


class Heading(Font):
    case: Literal["upper", "title", "as_is"] = "upper"
    rule: Optional[Rule] = None
    space_before: float = 8
    space_after: float = 3


class Sub(Font):
    align: Literal["right", "inline"] = "right"


class Body(Font):
    leading: float = 12.5


class Bullet(Base):
    shape: Literal["square", "char"] = "char"
    char: str = "•"
    size: float = 3                          # square side in points (shape == "square")
    color: str = "#000000"
    marker_x: float = 0                      # distance of the marker from the left margin
    rise: float = 2.7                        # height of the marker's centre above the text baseline (square bullets)
    text_indent: float = 10                  # distance of the bullet text from the left margin


class LabelLine(Base):
    """A 'Label: value, value' line, e.g. a skill category or a 'Skills used:' line: the label and the values are styled apart."""
    label: Font = Field(default_factory=lambda: Font(bold=True))
    value: Font = Field(default_factory=Font)
    separator: str = ","                     # between values: "," or a punctuation mark such as the middle dot


class Band(Base):
    edge: Literal["top", "bottom"]
    offset: float = 0                        # distance from the page edge
    height: float
    color: str


class Page(Base):
    width: float = 595.3
    height: float = 841.9
    margin_left: float = 28
    margin_right: float = 28
    margin_top: float = 28
    margin_bottom: float = 28


class ResumeStyle(Base):
    version: int = 1
    source: Literal["default", "extracted"] = "default"
    page: Page = Field(default_factory=Page)
    columns: int = 1
    bands: list[Band] = Field(default_factory=list)
    name: Name = Field(default_factory=lambda: Name(bold=True, size=24))
    contact: Contact = Field(default_factory=lambda: Contact(size=9))
    heading: Heading = Field(default_factory=lambda: Heading(bold=True, size=11))
    tagline: Font = Field(default_factory=lambda: Font(size=11))
    skill_label: LabelLine = Field(default_factory=LabelLine)          # "Languages: Python, ..." in the skills section
    used: LabelLine = Field(default_factory=LabelLine)                 # "Skills used: ..." under a project or role
    item: Font = Field(default_factory=lambda: Font(bold=True))
    sub: Sub = Field(default_factory=Sub)
    body: Body = Field(default_factory=Body)
    bullet: Bullet = Field(default_factory=Bullet)
    item_gap: float = 3

    def colors(self) -> list[str]:
        out = [self.tagline.color, self.skill_label.label.color, self.skill_label.value.color, self.used.label.color, self.used.value.color,
               self.name.color, self.contact.color, self.contact.link_color, self.heading.color, self.item.color,
               self.sub.color, self.body.color, self.bullet.color] + [b.color for b in self.bands]
        if self.heading.rule:
            out.append(self.heading.rule.color)
        return out


# ---------------------------------------------------------------- default
def default_style() -> ResumeStyle:
    return ResumeStyle.model_validate(json.loads(DEFAULT_PATH.read_text(encoding="utf-8")))


# ---------------------------------------------------------------- extraction
def _hex(c) -> str:
    """PyMuPDF colours are an int (text spans) or an RGB / grey / CMYK tuple of floats (drawings)."""
    if isinstance(c, int):
        return "#%06x" % c
    if c is None:
        return "#000000"
    t = [float(x) for x in c]
    if len(t) == 1:
        t = t * 3
    if len(t) == 4:
        t = [(1 - t[i]) * (1 - t[3]) for i in range(3)]
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(x * 255))) for x in t[:3])


def _family(font: str) -> str:
    """'Montserrat-SemiBold' -> 'Montserrat'; 'ABCDEF+Inter18pt-Bold' -> 'Inter'."""
    f = font.split("+")[-1]
    f = re.split(r"[-,]", f)[0]
    f = re.sub(r"\d+pt$", "", f)
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", f).strip() or "Helvetica"


def _is_bold(font: str, flags: int) -> bool:
    return bool(flags & 16) or bool(re.search(r"bold|black|heavy|semibold|demi", font, re.I))


def _is_italic(font: str, flags: int) -> bool:
    return bool(flags & 2) or bool(re.search(r"italic|oblique", font, re.I))


def _mode(values):
    return Counter(values).most_common(1)[0][0] if values else None


def _med(values, default=0.0):
    return float(statistics.median(values)) if values else default


def _is_white(c) -> bool:
    return isinstance(c, (tuple, list)) and all(float(x) > 0.97 for x in c[:3]) if c else False


def _is_black(c) -> bool:
    return isinstance(c, (tuple, list)) and all(float(x) < 0.03 for x in c[:3]) if c else False


def extract_style(data: bytes) -> ResumeStyle:
    """Style of page 1. Text is read only to classify (upper case? bold? right-aligned?) and is never kept."""
    import pymupdf

    doc = pymupdf.open(stream=data, filetype="pdf")
    page = doc[0]
    W, H = page.rect.width, page.rect.height
    links = [pymupdf.Rect(l["from"]) for l in page.get_links() if l.get("from")]

    lines = []                                           # one record per text line, no text kept
    for b in page.get_text("dict")["blocks"]:
        if b["type"] != 0:
            continue
        for ln in b["lines"]:
            sp = [s for s in ln["spans"] if s["text"].strip()]
            if not sp:
                continue
            txt = "".join(s["text"] for s in sp).strip()
            s0 = sp[0]
            lab = val = None
            if len(sp) >= 2 and _is_bold(s0["font"], s0["flags"]) and s0["text"].rstrip().endswith(":"):
                lab = (_family(s0["font"]), True, round(s0["size"], 1), _hex(s0["color"]))
                v = next((x for x in sp[1:] if re.search(r"\w", x["text"]) and not _is_bold(x["font"], x["flags"])), None)
                if v is not None:
                    val = (_family(v["font"]), False, round(v["size"], 1), _hex(v["color"]))
            rest = txt.partition(":")[2]
            sepc = Counter(c for c in rest if c in "·•|,")
            lines.append({"label": lab, "value": val, "sepc": sepc, "origin_y": s0["origin"][1],
                "x0": ln["bbox"][0], "y0": ln["bbox"][1], "x1": ln["bbox"][2], "y1": ln["bbox"][3],
                "font": _family(s0["font"]), "bold": _is_bold(s0["font"], s0["flags"]), "italic": _is_italic(s0["font"], s0["flags"]),
                "size": round(s0["size"], 1), "color": _hex(s0["color"]), "n": len(txt),
                "upper": txt.isupper(), "title": txt.istitle(),
                "spans": [(pymupdf.Rect(s["bbox"]), _hex(s["color"]), _is_bold(s["font"], s["flags"])) for s in sp],
                "pipes": Counter("|" if c in "|│┃｜" else c for c in txt if c in "|│┃｜·•"),
            })
    if not lines:
        return default_style().model_copy(update={"source": "extracted"})
    lines.sort(key=lambda l: (round(l["y0"]), l["x0"]))

    # drawings: rules, bullet squares, full-width bands
    rules, squares, bands = [], [], []
    for d in page.get_drawings():
        r = d["rect"]
        if d["type"] == "f" and d.get("fill") is not None and not _is_white(d["fill"]):
            if r.width >= W - 2 and r.height >= 2 and not _is_black(d["fill"]) and (r.y0 <= 1 or r.y1 >= H - 1 or r.y0 < 40 or r.y1 > H - 40):
                bands.append((r.y0, r.y1, _hex(d["fill"])))
            elif 1.5 <= r.width <= 6 and 1.5 <= r.height <= 6 and abs(r.width - r.height) < 1:
                squares.append((r.x0, r.y0, r.width, _hex(d["fill"])))
        elif d["type"] == "s" and d.get("color") is not None and r.height <= 1.5 and r.width >= 0.5 * W:
            rules.append((r.y0, r.x0, r.x1, float(d.get("width") or 0.6), _hex(d["color"])))

    # body = the commonest regular-weight size
    weight = Counter()
    for l in lines:
        if not l["bold"]:
            weight[(l["size"], l["font"], l["color"])] += l["n"]
    body_size, body_font, body_color = (weight.most_common(1)[0][0] if weight else (9.5, "Helvetica", "#000000"))
    margin_left = min(l["x0"] for l in lines)
    margin_right = W - max(l["x1"] for l in lines)
    rule_x = [(r[1], r[2]) for r in rules]
    if rule_x:                                          # rules usually span the exact text column
        margin_left, margin_right = min(margin_left, min(x[0] for x in rule_x)), min(margin_right, W - max(x[1] for x in rule_x))

    # name = the largest text near the top
    top = [l for l in lines if l["y0"] < H * 0.35]
    nm = max(top, key=lambda l: l["size"])
    centred = abs((nm["x0"] + nm["x1"]) / 2 - W / 2) < W * 0.04 and nm["x0"] - margin_left > W * 0.1
    name = Name(font=nm["font"], bold=nm["bold"], italic=nm["italic"], size=nm["size"], color=nm["color"], align="center" if centred else "left")

    # headings = the line sitting just above each long horizontal rule (else: big, bold, upper-case lines)
    heads = []
    for ry, *_ in rules:
        above = [l for l in lines if -2 <= ry - l["y1"] <= 8]
        if above:
            heads.append(max(above, key=lambda l: l["y1"]))
    if not heads:
        heads = [l for l in lines if l is not nm and l["bold"] and l["upper"] and l["size"] >= body_size]
    heading = Heading()
    if heads:
        h0 = _mode([(h["font"], h["bold"], h["size"], h["color"]) for h in heads])
        case = "upper" if sum(h["upper"] for h in heads) >= len(heads) / 2 else ("title" if sum(h["title"] for h in heads) >= len(heads) / 2 else "as_is")
        gaps = []
        for h in heads:
            prev = [l for l in lines if l["y1"] <= h["y0"] + 0.5 and l is not h]
            if prev:
                gaps.append(h["y0"] - max(p["y1"] for p in prev))
        rule = None
        if rules:
            rule = Rule(color=_mode([r[4] for r in rules]), thickness=round(_med([r[3] for r in rules], 0.6), 2))
        below = [ry - h["y1"] for h in heads for ry, *_ in rules if 0 <= ry - h["y1"] <= 8]
        heading = Heading(font=h0[0], bold=h0[1], size=h0[2], color=h0[3], case=case, rule=rule,
                          space_before=round(max(2.0, _med(gaps, 8) - 1), 1), space_after=round(max(1.0, _med(below, 3)), 1))
    first_head_y = min((h["y0"] for h in heads), default=H)

    # item lines: bold line at the left margin with a regular-weight run at the right edge of the same line
    items, subs = [], []
    for l in lines:
        if l["bold"] and abs(l["x0"] - margin_left) < 2 and l["y0"] > first_head_y and l not in heads and abs(l["size"] - body_size) < 1.2:
            same = [m for m in lines if m is not l and abs(m["y0"] - l["y0"]) < 2 and m["x0"] > l["x1"] and not m["bold"]]
            right = [m for m in same if W - margin_right - m["x1"] < 10]
            if right:
                items.append(l); subs.append(right[0])
    if not items:
        items = [l for l in lines if l["bold"] and l["y0"] > first_head_y and l not in heads and abs(l["size"] - body_size) < 1.2]
    it = _mode([(l["font"], l["bold"], l["size"], l["color"]) for l in items]) or (body_font, True, body_size, body_color)
    item = Font(font=it[0], bold=it[1], size=it[2], color=it[3])
    if subs:
        sb = _mode([(m["font"], m["bold"], m["italic"], m["size"], m["color"]) for m in subs])
        sub = Sub(font=sb[0], bold=sb[1], italic=sb[2], size=sb[3], color=sb[4], align="right")
    else:
        sub = Sub(font=body_font, size=body_size, color=body_color, align="inline")

    # bullets: indented body lines; the marker is a small filled square or a punctuation character
    indented = [l for l in lines if l["y0"] > first_head_y and l["x0"] - margin_left > 5 and not l["bold"] and abs(l["size"] - body_size) < 0.6]
    text_indent = _med([l["x0"] - margin_left for l in indented], 10) if indented else 10
    bullet = Bullet(color=body_color, text_indent=round(text_indent, 1))
    near = [s for s in squares if margin_left <= s[0] < margin_left + text_indent]
    if len(near) >= 2:
        rises = []
        for sq in near:                                    # how far the square's centre sits above the baseline of the line it marks
            cy = sq[1] + sq[2] / 2
            ln = next((l for l in lines if l["x0"] >= sq[0] and l["y0"] - 1 <= cy <= l["y1"] + 1), None)
            if ln is not None:
                rises.append(ln["origin_y"] - cy)
        bullet = Bullet(shape="square", size=round(_med([s[2] for s in near]), 1), color=_mode([s[3] for s in near]),
                        rise=round(_med(rises, 2.7), 1),
                        marker_x=round(_med([s[0] for s in near]) - margin_left, 1), text_indent=round(text_indent, 1))
    else:
        page_text = page.get_text("dict")
        marks = Counter()
        for b in page_text["blocks"]:
            for ln in b.get("lines", []):
                t = "".join(s["text"] for s in ln["spans"]).lstrip()
                if t and not t[0].isalnum() and t[0] in "•▪■◦●-–—·*" and ln["bbox"][0] - margin_left < text_indent:
                    marks[t[0]] += 1
        if marks:
            bullet = Bullet(shape="char", char=marks.most_common(1)[0][0], color=body_color, size=body_size,
                            marker_x=0, text_indent=round(text_indent, 1))

    # contact lines: small lines between the name and the first heading; links are the spans under a link annotation
    contact_lines = [l for l in lines if l is not nm and nm["y1"] <= l["y0"] + 1 and l["y1"] <= first_head_y and l["size"] <= body_size + 0.2]
    c0 = _mode([(l["font"], l["bold"], l["size"], l["color"]) for l in contact_lines if not any(s[0].intersects(k) for s in l["spans"] for k in links)]) \
        or (body_font, False, body_size, body_color)
    link_spans = [(c, b) for l in lines for (r, c, b) in l["spans"] if any(r.intersects(k) for k in links)]
    seps = sum((l["pipes"] for l in contact_lines), Counter())
    contact = Contact(font=c0[0], bold=c0[1], size=c0[2], color=c0[3],
                      separator=(seps.most_common(1)[0][0] if seps else "|"),
                      link_color=(_mode([c for c, _ in link_spans]) or c0[3]), link_bold=bool(link_spans and _mode([b for _, b in link_spans])))

    # tagline: the first larger-than-body line under the name that is not a link line
    below = [l for l in lines if l is not nm and l["y0"] >= nm["y1"] - 1 and l["y1"] <= first_head_y and body_size + 0.5 < l["size"] < nm["size"]]
    tg = min(below, key=lambda l: l["y0"]) if below else None
    tagline = Font(font=tg["font"], bold=tg["bold"], italic=tg["italic"], size=tg["size"], color=tg["color"]) if tg else Font(size=round(body_size + 2, 1), color=name.color)

    # "Label: values" lines: skill categories (body size) and "Skills used:" lines (smaller than the body)
    def label_line(rows_):
        if not rows_:
            return None
        lab = _mode([l["label"] for l in rows_]); val = _mode([l["value"] for l in rows_ if l["value"]]) or (body_font, False, body_size, body_color)
        seps = sum((l["sepc"] for l in rows_), Counter())
        sep = max(("·", "•", "|"), key=lambda c: seps.get(c, 0)) if any(seps.get(c, 0) for c in ("·", "•", "|")) else ","
        return LabelLine(label=Font(font=lab[0], bold=True, size=lab[2], color=lab[3]), value=Font(font=val[0], size=val[2], color=val[3]), separator=sep)
    linked = lambda l: any((sp[0] & k).get_area() > 0.3 * max(sp[0].get_area(), 1) for sp in l["spans"] for k in links)   # noqa: E731
    labelled = [l for l in lines if l["label"] and l["y0"] > first_head_y and not linked(l)]
    skill_label = label_line([l for l in labelled if abs(l["size"] - body_size) < 0.6])
    used = label_line([l for l in labelled if l["size"] < body_size - 0.3])

    # spacing: body leading = commonest step between lines of one wrapped paragraph; item gap = extra space before an item line
    steps = [round(b["y0"] - a["y0"], 1) for a, b in zip(lines, lines[1:]) if abs(a["x0"] - b["x0"]) < 1 and abs(a["size"] - body_size) < 0.6
             and abs(b["size"] - body_size) < 0.6 and 0 < b["y0"] - a["y0"] < body_size * 2]
    leading = round(_mode(steps) or body_size * 1.3, 1)
    igaps = []
    for l in items:
        prev = [m for m in lines if m["y1"] <= l["y0"] + 0.5 and m not in heads]
        if prev:
            igaps.append(l["y0"] - max(m["y1"] for m in prev))
    item_gap = round(max(0.0, min(8.0, _med(igaps, 3))), 1)

    # page bands (coloured strips along the top or bottom edge, e.g. a header bar)
    bl = []
    for y0, y1, col in sorted(bands):
        edge = "top" if y0 < H / 2 else "bottom"
        y0, y1 = max(0.0, y0), min(H, y1)
        bl.append(Band(edge=edge, offset=round(y0 if edge == "top" else H - y1, 1), height=round(y1 - y0, 1), color=col))
    top_band = max((b.offset + b.height for b in bl if b.edge == "top"), default=0)
    bot_band = max((b.offset + b.height for b in bl if b.edge == "bottom"), default=0)
    last_bottom = max(l["y1"] for l in lines)
    pg = Page(width=round(W, 1), height=round(H, 1), margin_left=round(margin_left, 1), margin_right=round(max(0.0, margin_right), 1),
              margin_top=round(max(top_band + 4, min(l["y0"] for l in lines)), 1),
              margin_bottom=round(max(bot_band + 6, H - last_bottom), 1))

    # columns: two clusters of line starts, each narrower than 60% of the page
    xs = sorted({round(l["x0"]) for l in lines if (l["x1"] - l["x0"]) < W * 0.6 and l["n"] > 25})
    cols = 2 if len(xs) >= 2 and max(xs) - min(xs) > W * 0.3 and sum(1 for l in lines if l["x0"] > W * 0.4 and l["n"] > 25) > 5 else 1

    return ResumeStyle(source="extracted", page=pg, columns=cols, bands=bl, name=name, contact=contact, heading=heading,
                       tagline=tagline, skill_label=skill_label or LabelLine(label=Font(font=body_font, bold=True, size=body_size, color=body_color), value=Font(font=body_font, size=body_size, color=body_color)),
                       used=used or LabelLine(label=Font(font=body_font, bold=True, size=body_size, color=body_color), value=Font(font=body_font, size=body_size, color=body_color)),
                       item=item, sub=sub, body=Body(font=body_font, size=body_size, color=body_color, leading=leading),
                       bullet=bullet, item_gap=item_gap)


# ---------------------------------------------------------------- storage (local database only)
def save_style(conn: sqlite3.Connection, candidate_id: str, style: ResumeStyle) -> None:
    conn.execute("INSERT OR REPLACE INTO resume_styles (candidate_id, body) VALUES (?,?)", (candidate_id, style.model_dump_json()))
    conn.commit()


def load_style(conn: sqlite3.Connection, candidate_id: str) -> ResumeStyle:
    """The stored style, or the tracked default. A missing or unreadable record never blocks an export."""
    row = conn.execute("SELECT body FROM resume_styles WHERE candidate_id=?", (candidate_id,)).fetchone()
    if row:
        try:
            return ResumeStyle.model_validate_json(row["body"])
        except Exception:      # noqa: BLE001
            pass
    return default_style()


# ---------------------------------------------------------------- font mapping (shared by PDF, Word and the preview)
SERIF = re.compile(r"times|georgia|garamond|palatino|cambria|serif|minion|book|merriweather|lora|playfair", re.I)
MONO = re.compile(r"courier|mono|consolas|menlo", re.I)


def font_class(family: str) -> str:
    return "mono" if MONO.search(family) and not re.search(r"sans", family, re.I) else ("serif" if SERIF.search(family) and not re.search(r"sans", family, re.I) else "sans")


STANDARD_PDF = {"Helvetica", "Arial", "Times", "Times New Roman", "Courier"}
