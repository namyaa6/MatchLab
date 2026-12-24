"""Resume look (colours, fonts, bullets, rules): extraction, storage, and the PDF / Word exports. Synthetic PDFs only."""
import io
import json
import re
import zipfile
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import config, db, fixtures
from app.ingest import load_jobs
from app.main import app
from app.services import draft as D, export as X, resume_style as S

ROOT = Path(__file__).resolve().parents[1]
NAVY, TEAL, INK = "#112244", "#cc3300", "#222222"
SECRET_WORDS = ["Zebulon", "Quarkwright", "Fandangle", "Xylophonist", "Marmalade"]        # must never reach the style data


rgb = lambda h: tuple(int(h[i:i + 2], 16) / 255 for i in (1, 3, 5))                      # noqa: E731


def synthetic_pdf() -> bytes:
    """A made-up one-page resume: coloured top band, big navy name, upper-case headings with a coloured rule, square bullets."""
    doc = pymupdf.open()
    pg = doc.new_page(width=595, height=842)
    pg.draw_rect(pymupdf.Rect(0, 0, 595, 12), color=None, fill=rgb(NAVY))
    pg.insert_text((30, 50), SECRET_WORDS[0] + " " + SECRET_WORDS[1], fontname="hebo", fontsize=26, color=rgb(NAVY))
    pg.insert_text((30, 68), "mail@example.invalid  |  000-000-0000", fontname="helv", fontsize=8.5, color=rgb(INK))
    y = 100
    for head in ("EXPERIENCE", "PROJECTS"):
        pg.insert_text((30, y), head, fontname="hebo", fontsize=11, color=rgb(NAVY))
        pg.draw_line((30, y + 4), (565, y + 4), color=rgb(TEAL), width=1.5)
        y += 20
        for k in range(2):
            pg.insert_text((30, y), f"{SECRET_WORDS[2]} {SECRET_WORDS[3]} item {k}", fontname="hebo", fontsize=9.5, color=rgb(NAVY))
            pg.insert_text((470, y), "Jun 2025 - Aug 2025", fontname="helv", fontsize=9.5, color=rgb(INK))
            for _ in range(2):
                y += 12
                pg.draw_rect(pymupdf.Rect(36, y - 6, 39, y - 3), color=None, fill=rgb(INK))
                pg.insert_text((46, y), f"{SECRET_WORDS[4]} text of a bullet that is quite long", fontname="helv", fontsize=9.5, color=rgb(INK))
            y += 20
    return doc.tobytes()


# ---------------------------------------------------------------- extraction
def test_extractor_returns_the_expected_structure_on_a_synthetic_pdf():
    st = S.extract_style(synthetic_pdf())
    assert st.source == "extracted" and st.columns == 1
    assert (st.page.width, st.page.height) == (595.0, 842.0) and st.page.margin_left == pytest.approx(30, abs=1)
    assert st.name.size == 26 and st.name.bold and st.name.color == NAVY and st.name.align == "left"
    assert st.heading.size == 11 and st.heading.bold and st.heading.case == "upper" and st.heading.color == NAVY
    assert st.heading.rule is not None and st.heading.rule.color == TEAL and st.heading.rule.thickness == pytest.approx(1.5, abs=0.1)
    assert st.item.bold and st.item.color == NAVY and st.sub.align == "right" and st.sub.color == INK
    assert st.body.size == 9.5 and st.body.color == INK and not st.body.bold
    assert st.bullet.shape == "square" and st.bullet.color == INK and st.bullet.text_indent == pytest.approx(16, abs=1)
    assert [(b.edge, b.color) for b in st.bands] == [("top", "#112244")] and st.bands[0].height == pytest.approx(12, abs=0.6)
    assert S.ResumeStyle.model_validate_json(st.model_dump_json()) == st          # round-trips as stored JSON


def test_no_resume_text_is_written_into_the_style_data():
    blob = S.extract_style(synthetic_pdf()).model_dump_json()
    for w in SECRET_WORDS + ["mail@", "Jun 2025", "quite long", "EXPERIENCE"]:
        assert w.lower() not in blob.lower(), w
    # every string in a style is a colour, a short enum / font name, or one punctuation character
    def strings(x):
        if isinstance(x, dict):
            for v in x.values():
                yield from strings(v)
        elif isinstance(x, list):
            for v in x:
                yield from strings(v)
        elif isinstance(x, str):
            yield x
    for text in strings(json.loads(blob)):
        assert re.fullmatch(r"#[0-9a-f]{6}|[A-Za-z][A-Za-z ]{0,30}|[^\w\s]", text), text
    default = (config.DATA_DIR / "resume_style_default.json").read_text(encoding="utf-8")
    real = config.DATA_DIR / "private" / "resume.pdf"
    if real.exists():                                           # the private resume's words must not appear in anything tracked or stored
        words = {w.lower() for w in re.findall(r"[A-Za-z]{6,}", "".join(p.get_text() for p in pymupdf.open(real)))}
        common = {"engineering", "science", "machine", "learning"}      # not a leak: these are style-neutral words, but none should be there anyway
        stored = S.extract_style(real.read_bytes()).model_dump_json().lower()
        for w in words:
            assert w not in default.lower() and w not in stored, "resume text leaked into style data"


def test_default_style_file_is_valid_and_style_only():
    st = S.default_style()
    assert st.source == "default" and all(re.fullmatch(r"#[0-9a-f]{6}", c) for c in st.colors())
    assert st.heading.case == "upper" and st.bullet.shape == "square" and st.bands


# ---------------------------------------------------------------- storage and fallback
def test_profile_without_a_stored_style_uses_the_default(tmp_path):
    p = tmp_path / "s.db"
    db.init_db(p)
    with db.connect(p) as conn:
        assert S.load_style(conn, "nobody") == S.default_style()
        st = S.extract_style(synthetic_pdf())
        S.save_style(conn, "someone", st)
        assert S.load_style(conn, "someone") == st and S.load_style(conn, "other") == S.default_style()
        conn.execute("UPDATE resume_styles SET body='not json' WHERE candidate_id='someone'")
        assert S.load_style(conn, "someone") == S.default_style()          # unreadable record: default, never an error


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "d.db")
    monkeypatch.setattr(config, "EXPORTS_DIR", tmp_path / "exports")
    with TestClient(app) as c:
        yield c


def test_upload_stores_the_style_and_the_endpoint_serves_it(client):
    assert client.get("/profiles/redacted_real/resume-style").json()["style"]["source"] == "default"      # built-in sample: default look
    up = client.post("/profiles/upload", params={"filename": "r.pdf"}, content=synthetic_pdf(), headers={"Content-Type": "application/pdf"})
    assert up.status_code == 200
    got = client.get(f"/profiles/{up.json()['candidate_id']}/resume-style").json()
    assert got["style"]["source"] == "extracted" and got["style"]["name"]["color"] == NAVY
    assert got["fonts"]["Helvetica"] == {"pdf": "Helvetica", "word": "Helvetica", "word_fallback": "Arial"}
    assert not any(w.lower() in json.dumps(got).lower() for w in SECRET_WORDS)


# ---------------------------------------------------------------- exports
@pytest.fixture(scope="module")
def draft():
    cand = next(c for c in fixtures.load_candidates() if c.id == "redacted_real")
    job = next(j for j in load_jobs()[0] if j.id == "j44")
    d = D.build(cand, job)
    d.header = D.Header(name="Sample Person", email="sample@example.invalid", phone="000-000-0000", links=["https://example.invalid/sample"])
    return d


def look() -> S.ResumeStyle:
    st = S.default_style()
    return st.model_copy(update={
        "name": st.name.model_copy(update={"color": "#aa0000"}),
        "heading": st.heading.model_copy(update={"color": "#00aa00", "rule": S.Rule(color="#0000aa", thickness=2)}),
        "contact": st.contact.model_copy(update={"link_color": "#aa00aa"}),
        "bullet": st.bullet.model_copy(update={"color": "#00aaaa"}),
        "bands": [S.Band(edge="top", offset=0, height=9, color="#ff8800")]})


def test_pdf_export_applies_colours_headings_bullets_and_bands(draft):
    page = pymupdf.open(stream=X.render_pdf(draft, look()), filetype="pdf")[0]
    spans = [(s["text"], s["color"], s["font"]) for b in page.get_text("dict")["blocks"] if b["type"] == 0 for l in b["lines"] for s in l["spans"]]
    col = lambda t: next(c for text, c, _ in spans if t in text)                           # noqa: E731
    assert col("Sample Person") == 0xAA0000 and col("EXPERIENCE") == 0x00AA00 and col("example.invalid/sample") == 0xAA00AA
    assert not any("Experience" in t for t, *_ in spans)                                   # heading case follows the style (upper)
    fills = {tuple(round(x, 2) for x in d["fill"]) for d in page.get_drawings() if d.get("fill")}
    assert (0.0, 0.67, 0.67) in fills                                                      # coloured square bullets
    strokes = {tuple(round(x, 2) for x in d["color"]) for d in page.get_drawings() if d.get("color")}
    assert (1.0, 0.53, 0.0) in fills and (0.0, 0.0, 0.67) in strokes                       # band fill, rule colour


def test_docx_export_applies_colours_headings_bullets_and_bands(draft):
    z = zipfile.ZipFile(io.BytesIO(X.render_docx(draft, look())))
    body, header = z.read("word/document.xml").decode(), z.read("word/header1.xml").decode()
    assert 'w:val="AA0000"' in body and 'w:val="00AA00"' in body and 'w:val="AA00AA"' in body and 'w:color="0000AA"' in body
    assert 'w:sz="16"' in body                                                             # 2 pt rule
    assert "\u25aa" in body and 'w:val="00AAAA"' in body                                   # square bullet marker in its colour
    assert 'w:fill="FF8800"' in header
    assert "EXPERIENCE" in body and "Experience" not in body


def test_default_look_pdf_matches_the_default_style_and_a_missing_style_uses_it(draft):
    explicit = pymupdf.open(stream=X.render_pdf(draft, S.default_style()), filetype="pdf")
    implicit = pymupdf.open(stream=X.render_pdf(draft), filetype="pdf")
    assert explicit[0].get_text() == implicit[0].get_text() and explicit[0].get_pixmap().samples == implicit[0].get_pixmap().samples
    assert len(explicit) == 1


def test_font_mapping_names_the_shipped_fonts_and_the_fallbacks():
    sub = X.font_substitutions(S.default_style())
    assert sub["Montserrat"]["pdf"] == "Montserrat-Regular" and sub["Inter"]["pdf"] == "Inter-Regular"
    assert sub["Inter"]["word"] == "Inter" and sub["Inter"]["word_fallback"] == "Arial"          # Word: real name, Arial if not installed
    georgia = X.font_substitutions(S.default_style().model_copy(update={"body": S.Body(font="Georgia")}))["Georgia"]
    assert georgia == {"pdf": "Times-Roman", "word": "Georgia", "word_fallback": "Times New Roman"}
