"""Second fidelity pass: real fonts, summary, categories, 'Skills used', bold numbers, tagline and location.
Everything uses a synthetic profile; nothing comes from data/private except the optional leak check at the end."""
import io
import re
import subprocess
import zipfile
from pathlib import Path

import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient

from app import config
from app.ingest import load_jobs
from app.main import app
from app.schemas import Bullet, Candidate, CandidateSkill, Education, Entry, SkillCategory
from app.services import draft as D, export as X, fonts, resume as R, resume_style as S

ROOT = Path(__file__).resolve().parents[1]
SUMMARY = "Sample summary the person wrote about building small Python services."


def profile(with_bold: bool = True) -> Candidate:
    bold = ["42%"] if with_bold else []
    return Candidate(
        id="synth_fidelity", location="Sample City, Country", summary=SUMMARY,
        skills=[CandidateSkill(name=n, accepted_by_user=True) for n in ("python", "sql", "pytorch", "fastapi", "docker", "llm fine-tuning", "llm")],
        skill_categories=[SkillCategory(name="Languages", skills=["python", "sql"]), SkillCategory(name="Tools", skills=["docker", "fastapi", "pytorch", "llm fine-tuning", "llm"])],
        education=[Education(degree="B.Tech Sample", institution="Sample University", grad_year=2028)],
        projects=[Entry(id="p1", title="Sample Project", section="projects", skills_used=["Docker", "PyTorch", "FastAPI"],
                        bullets=[Bullet(id="p1b1", text="Cut errors by 42% with PyTorch and added 600+ tests.", bold=bold),
                                 Bullet(id="p1b2", text="Built a FastAPI service packaged with Docker.")])])


@pytest.fixture(scope="module")
def job():
    return next(j for j in load_jobs()[0] if j.id == "j44")


def with_header(d: D.Draft) -> D.Draft:
    d = d.model_copy(deep=True)
    d.header = D.Header(name="Sample Person", email="sample@example.invalid", phone="000-000-0000", links=["https://example.invalid/sample"],
                        tagline="Sample Role Title", location=d.header.location)
    return d


# ---------------------------------------------------------------- the draft carries what the profile holds
def test_draft_carries_summary_categories_skills_used_bold_and_location(job):
    d = D.build(profile(), job)
    kinds = [s.kind for s in d.sections]
    assert kinds[:2] == ["summary", "skills"]
    assert d.sections[0].items[0].bullets[0].text == SUMMARY and d.sections[0].items[0].bullets[0].source_id == "summary"
    skills = d.sections[1].items
    assert [i.heading for i in skills] == ["Languages", "Tools"]
    assert skills[0].bullets[0].text == "Python, SQL"
    tools = skills[1].bullets[0].text
    assert "LLM fine-tuning" in tools and ", LLM," not in tools + "," and not tools.endswith("LLM")       # the broad term is dropped
    proj = next(s for s in d.sections if s.kind == "projects").items[0]
    assert sorted(proj.skills_used) == ["Docker", "FastAPI", "PyTorch"]                                    # only the entry's own list
    first = next(b for b in proj.bullets if b.id == "p1b1")
    assert first.bold == ["42%"]                                                                           # the resume's own bold, not "600+"
    assert d.header.location == "Sample City, Country" and d.header.tagline.startswith("AI Intern candidate")   # tailored; location prefilled only from the profile
    assert D.validate(profile(), d, job) == []


def test_without_stored_formatting_numbers_with_units_or_percent_are_bolded(job):
    d = D.build(profile(with_bold=False), job)
    proj = next(s for s in d.sections if s.kind == "projects").items[0]
    by_id = {b.id: b for b in proj.bullets}
    assert by_id["p1b1"].bold == ["42%", "600+"] and by_id["p1b2"].bold == []
    assert D.auto_bold("Reached 95% on 13,000 rows in 40 ms, 2x faster, 3 people") == ["95%", "40 ms", "2x"]


def test_regression_an_accepted_multi_word_skill_does_not_make_the_built_draft_fail_its_own_check(job):
    """Found with an uploaded resume: 'Data Structures & Algorithms' was split into two skills the profile 'does not show'."""
    c = profile().model_copy(update={"skills": [*profile().skills, CandidateSkill(name="data structures & algorithms", accepted_by_user=True)],
                                     "skill_categories": []})
    d = D.build(c, job)
    assert "data structures & algorithms" in d.sections[1].items[0].bullets[0].text.lower()
    assert D.validate(c, d, job) == []
    c2 = c.model_copy(update={"confirmed_missing_skills": ["data structures & algorithms"]})
    assert "algorithms" not in D.build(c2, job).sections[1].items[0].bullets[0].text.lower()


def test_profile_without_summary_gets_an_empty_optional_section_and_without_categories_one_line(job):
    c = profile().model_copy(update={"summary": None, "skill_categories": []})
    d = D.build(c, job)
    assert d.sections[0].kind == "summary" and d.sections[0].items[0].bullets[0].text == "" and d.sections[0].items[0].bullets[0].source_id is None
    assert len(d.sections[1].items) == 1 and d.sections[1].items[0].heading == ""
    assert D.validate(c, d, job) == []


def test_nothing_is_invented(job):
    c = profile()
    d = D.build(c, job)
    accepted = {s.name.lower() for s in c.skills}
    line = [t.strip().lower() for s in d.sections if s.kind == "skills" for i in s.items for b in i.bullets for t in b.text.split(",")]
    assert line and set(line) <= accepted
    assert all(u.lower() in {x.lower() for x in c.projects[0].skills_used} for s in d.sections for i in s.items for u in i.skills_used)
    numbers = set(re.findall(r"\d+(?:[.,]\d+)*%?", " ".join(b.text for s in d.sections for i in s.items for b in i.bullets + [type("B", (), {"text": i.heading + " " + i.sub})()])))
    assert numbers <= D._profile_numbers(c) | set(re.findall(r"\d+", SUMMARY)) | {"2028"}
    # typing something the profile doesn't show is refused
    bad = d.model_copy(deep=True)
    next(s for s in bad.sections if s.kind == "projects").items[0].skills_used.append("Kubernetes")
    assert any(r["field"] == "skills_used" for r in D.validate(c, bad, job))
    bad = d.model_copy(deep=True)
    bad.sections[0].items[0].bullets[0].text = "Expert in React and Tableau."
    assert any(r["section_id"] == "summary" for r in D.validate(c, bad, job))
    bad = d.model_copy(deep=True)
    bad.sections[0].items[0].bullets[0].text = "A person who likes small projects. Improved speed by 77%."
    assert any(r["reason"] == "invented_number" for r in D.validate(c, bad, job))


# ---------------------------------------------------------------- exports
def spans(pdf: bytes):
    page = pymupdf.open(stream=pdf, filetype="pdf")[0]
    return [(s["text"], s["font"], s["color"]) for b in page.get_text("dict")["blocks"] if b["type"] == 0 for l in b["lines"] for s in l["spans"]]


def test_pdf_shows_every_new_block_with_the_real_fonts_and_bold_numbers(job):
    d = with_header(D.build(profile(), job))
    sp = spans(X.render_pdf(d, S.default_style()))
    text = " ".join(t for t, *_ in sp)
    for piece in ("SUMMARY", SUMMARY, "Languages:", "Tools:", "Skills used:", "Sample Role Title", "Sample City, Country", "Docker"):
        assert piece in text, piece
    fam = {f.split("+")[-1] for _, f, _ in sp}
    assert {"Montserrat-Bold", "Inter-Regular", "Inter-Bold"} <= fam                                       # the shipped fonts, not Helvetica
    assert next(f for t, f, _ in sp if t.strip() == "42%").endswith("Inter-Bold")                          # bold number
    assert not any(f.split("+")[-1].startswith("Helvetica") for _, f, _ in sp)
    assert next(c for t, f, c in sp if "Languages:" in t) == 0x0E8A8A                                      # label colour from the style


def test_word_shows_every_new_block_with_the_real_font_name_and_bold_numbers(job):
    d = with_header(D.build(profile(), job))
    data = X.render_docx(d, S.default_style())
    doc = Document(io.BytesIO(data))
    text = "\n".join(p.text for p in doc.paragraphs)
    for piece in ("SUMMARY", SUMMARY, "Languages: Python, SQL", "Skills used: ", "Sample Role Title", "Sample City, Country"):
        assert piece in text, piece
    runs = [r for p in doc.paragraphs for r in p.runs]
    assert next(r for r in runs if r.text == "42%").bold is True and next(r for r in runs if r.text.startswith("Cut errors")).bold is not True
    assert next(r for r in runs if "Sample Role Title" in r.text).font.name == "Montserrat"
    assert next(r for r in runs if SUMMARY in r.text).font.name == "Inter"
    z = zipfile.ZipFile(io.BytesIO(data))
    table = z.read("word/fontTable.xml").decode()
    assert 'w:name="Inter"' in table and '<w:altName w:val="Arial"/>' in table                              # Word falls back to Arial
    assert not any(n.startswith("word/fonts/") for n in z.namelist())                                      # nothing is embedded in the file


def test_bullet_squares_sit_at_the_original_height(job):
    d = with_header(D.build(profile(), job))
    page = pymupdf.open(stream=X.render_pdf(d, S.default_style()), filetype="pdf")[0]
    squares = [x["rect"] for x in page.get_drawings() if x.get("fill") and x["rect"].width < 4 and abs(x["rect"].width - x["rect"].height) < 0.5 and x["fill"][0] < 0.3]
    lines = [l for b in page.get_text("dict")["blocks"] if b["type"] == 0 for l in b["lines"]]
    assert squares
    for r in squares:
        cy = (r.y0 + r.y1) / 2
        ln = next(l for l in lines if l["bbox"][0] >= r.x0 and l["bbox"][1] - 1 <= cy <= l["bbox"][3] + 1)
        assert S.default_style().bullet.rise == pytest.approx(ln["spans"][0]["origin"][1] - cy, abs=0.6)


# ---------------------------------------------------------------- fonts
def test_font_files_ship_with_their_licences_and_load():
    for fam, files in fonts.FILES.items():
        for f in files.values():
            assert (fonts.FONT_DIR / f).is_file()
    for lic in ("OFL-Inter.txt", "OFL-Montserrat.txt"):
        assert "SIL Open Font License" in (fonts.FONT_DIR / lic).read_text(encoding="utf-8")
    assert fonts.pdf_font_name("Inter", False) == "Inter-Regular" and fonts.pdf_font_name("montserrat", True) == "Montserrat-Bold"
    assert fonts.pdf_font_name("Georgia", False) is None


def test_missing_font_files_fall_back_to_helvetica(monkeypatch, tmp_path, job):
    monkeypatch.setattr(fonts, "FONT_DIR", tmp_path)
    fonts.reset_cache()
    try:
        assert fonts.pdf_font_name("Inter", False) is None
        assert X.pdf_font(S.Font(font="Inter", bold=True)) == "Helvetica-Bold"
        sp = spans(X.render_pdf(with_header(D.build(profile(), job)), S.default_style()))
        assert {f.split("+")[-1] for _, f, _ in sp} <= {"Helvetica", "Helvetica-Bold"}
    finally:
        monkeypatch.undo()
        fonts.reset_cache()
    assert fonts.pdf_font_name("Inter", False) == "Inter-Regular"


def test_a_broken_font_file_never_breaks_an_export(monkeypatch, tmp_path):
    (tmp_path / "Inter-Regular.ttf").write_bytes(b"not a font")
    monkeypatch.setattr(fonts, "FONT_DIR", tmp_path)
    fonts.reset_cache()
    try:
        assert fonts.pdf_font_name("Inter", False) is None
    finally:
        monkeypatch.undo()
        fonts.reset_cache()


# ---------------------------------------------------------------- upload keeps what the resume holds (synthetic PDF)
def upload_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    reg, bld = pymupdf.Font("helv"), pymupdf.Font("hebo")
    y = [40.0]

    def line(text, x=30, size=9.5, bold=False, dy=13):
        tw = pymupdf.TextWriter(page.rect)
        tw.append((x, y[0]), text, font=bld if bold else reg, fontsize=size)
        tw.write_text(page)
        y[0] += dy

    def mixed(parts, x=46):
        tw = pymupdf.TextWriter(page.rect)
        pos = (x, y[0])
        for text, b in parts:
            pos = tw.append(pos, text, font=bld if b else reg, fontsize=9.5)[1]
        tw.write_text(page)
        y[0] += 13

    line("Sample Person", size=24, bold=True, dy=26)
    line("A made-up tagline", size=12, bold=True, dy=18)
    line("SUMMARY", size=11, bold=True, dy=16)
    line("A short sample summary written for this test about building services in Python.", dy=20)
    line("TECHNICAL SKILLS", size=11, bold=True, dy=16)
    line("Languages: Python, SQL")
    line("Tools: Docker, Git", dy=20)
    line("PROJECTS", size=11, bold=True, dy=16)
    line("Sample Project", bold=True)
    line("Skills used: Python \u00b7 Docker", size=8.6)
    mixed([("Cut errors by ", False), ("42%", True), (" in the Python tests.", False)])
    return doc.tobytes()


def test_parser_keeps_summary_categories_skills_used_and_bold_phrases():
    p = R.parse_pdf(upload_pdf())
    assert p.summary.startswith("A short sample summary") and [c.name for c in p.skill_categories] == ["Languages", "Tools"]
    assert p.skill_categories[0].skills == ["python", "sql"]
    proj = p.projects[0]
    assert proj.skills_used == ["Python", "Docker"] and proj.bullets[0].bold == ["42%"]
    assert p.section_order == ["summary", "skills", "projects"]                                           # the resume's own order
    c = R.to_candidate(p, "upload_x", "resume_x")
    assert c.summary == p.summary and c.skill_categories[1].name == "Tools" and c.projects[0].bullets[0].bold == ["42%"]
    assert not any("tagline" in str(x).lower() for x in (c.summary, c.location))                              # tagline / location are not guessed


def test_draft_follows_the_uploaded_resumes_section_order_and_spelling():
    c = R.to_candidate(R.parse_pdf(upload_pdf()), "upload_x", "resume_x")
    c = c.model_copy(update={"skills": [CandidateSkill(name=s.name, accepted_by_user=True) for s in c.skills]})
    assert [s.kind for s in D.build(c, next(j for j in load_jobs()[0] if j.id == "j44")).sections] == ["summary", "skills", "projects"]
    # a profile that never had an upload keeps the default order
    assert [s.kind for s in D.build(profile(), next(j for j in load_jobs()[0] if j.id == "j44")).sections][:3] == ["summary", "skills", "education"]


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "d.db")
    monkeypatch.setattr(config, "EXPORTS_DIR", tmp_path / "exports")
    with TestClient(app) as c:
        yield c


def test_uploaded_profile_builds_a_draft_and_pdf_with_its_own_content_and_style(client):
    up = client.post("/profiles/upload", params={"filename": "r.pdf"}, content=upload_pdf(), headers={"Content-Type": "application/pdf"}).json()
    cid = up["candidate_id"]
    prof = client.get(f"/profiles/{cid}").json()
    rev = prof["revision"]
    accept = [{"op": "accept_skill", "name": s["name"]} for s in prof["skills"]]
    r = client.patch(f"/profiles/{cid}", json={"expected_revision": rev, "request_id": "t1", "accept_skills": [s["name"] for s in prof["skills"]]})
    assert r.status_code == 200, r.text
    b = client.post(f"/profiles/{cid}/resume-draft/build", json={"job_id": "j44"})
    assert b.status_code == 200, b.text
    d = b.json()["draft"]
    assert d["sections"][0]["items"][0]["bullets"][0]["text"].startswith("A short sample summary")
    assert [i["heading"] for i in next(s for s in d["sections"] if s["kind"] == "skills")["items"]] == ["Languages", "Tools"]
    d["header"].update(name="Sample Person", email="sample@example.invalid")
    sv = client.put(f"/profiles/{cid}/resume-draft", json={"job_id": "j44", "draft": d, "base": b.json()["base"]})
    assert sv.status_code == 200, sv.text
    pdf = client.post(f"/profiles/{cid}/resume-draft/export", params={"job_id": "j44", "format": "pdf"})
    assert pdf.status_code == 200
    sp = spans(pdf.content)
    assert "Skills used:" in " ".join(t for t, *_ in sp) and next(f for t, f, _ in sp if t.strip() == "42%").endswith("Bold")
    # the upload's own look (stored at upload time) was used, not the default: its fonts are Helvetica (the synthetic PDF's), not Inter
    stored = client.get(f"/profiles/{cid}/resume-style").json()["style"]
    assert stored["source"] == "extracted" and stored["body"]["font"] != "Inter"
    assert not any(f.split("+")[-1].startswith("Inter") for _, f, _ in sp)


# ---------------------------------------------------------------- privacy
def test_nothing_from_the_private_resume_is_in_tracked_files():
    real = ROOT / "data" / "private" / "resume.pdf"
    if not real.exists():
        pytest.skip("no private resume on this machine")
    text = "".join(p.get_text() for p in pymupdf.open(real))
    secrets = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text)) | {u for u in re.findall(r"https?://[^\s|]+", text) if "MatchLab" not in u and u.rstrip("/").count("/") >= 4}
    first = text.strip().splitlines()[0].strip()
    secrets.add(first)
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True).stdout.split("\n")
    allowed = {"MatchLab_Project_Specification.md"}             # the specification names its author
    for f in files:
        if not f or f in allowed or f.endswith((".ttf", ".png", ".pdf", ".woff2", ".ico", ".svg")) or not (ROOT / f).is_file():
            continue
        body = (ROOT / f).read_text(encoding="utf-8", errors="ignore")
        for s in secrets:
            if len(s) > 4:
                assert s not in body, f"private text found in tracked file {f}"


# ---------------------------------------------------------------- lowercase stored names are shown with proper display names
def lower_profile() -> Candidate:
    return Candidate(
        id="synth_lower",
        skills=[CandidateSkill(name=n, accepted_by_user=True) for n in ("python", "gemini api", "sqlite", "github actions", "hugging face")],
        projects=[Entry(id="p1", title="Sample Project", section="projects", skills_used=["gemini api", "sqlite", "github actions", "fastapi"],
                        bullets=[Bullet(id="p1b1", text="Built a small Python service.")])])


def test_lowercase_stored_skills_are_shown_with_proper_names_in_draft_pdf_and_word(job):
    c = lower_profile()
    d = with_header(D.build(c, job))
    sk = next(s for s in d.sections if s.kind == "skills").items[0].bullets[0].text
    used = next(s for s in d.sections if s.kind == "projects").items[0].skills_used
    for name in ("Gemini API", "SQLite", "GitHub Actions"):
        assert name in sk and name in used
    assert not re.search(r"\b(gemini api|sqlite|github actions)\b", sk + " ".join(used))
    assert D.validate(c, d, job) == []                                  # case-insensitive matching still passes the no-invention check
    assert [s.name for s in c.skills] == ["python", "gemini api", "sqlite", "github actions", "hugging face"]   # stored names untouched
    pdf = "".join(p.get_text() for p in pymupdf.open(stream=X.render_pdf(d, S.default_style()), filetype="pdf"))
    docx = "\n".join(p.text for p in Document(io.BytesIO(X.render_docx(d, S.default_style()))).paragraphs)
    for text in (pdf, docx):
        assert "Gemini API" in text and "SQLite" in text and "GitHub Actions" in text


def test_lowercase_display_never_lets_an_unlisted_skill_through(job):
    c = lower_profile()
    d = with_header(D.build(c, job))
    next(s for s in d.sections if s.kind == "projects").items[0].skills_used.append("Kubernetes")
    assert any(e["field"] == "skills_used" for e in D.validate(c, d, job))


def test_uploaded_profiles_keep_their_own_spelling(job):
    c = lower_profile().model_copy(update={"id": "upload_abc12345"})
    d = D.build(c, job)
    assert "gemini api" in next(s for s in d.sections if s.kind == "skills").items[0].bullets[0].text
    assert "sqlite" in next(s for s in d.sections if s.kind == "projects").items[0].skills_used
    assert D.validate(c, d, job) == []


def test_display_endpoint_serves_the_extra_names(client):
    disp = client.get("/skills/display").json()
    assert disp["sqlite"] == "SQLite" and disp["gemini api"] == "Gemini API" and disp["github actions"] == "GitHub Actions"
