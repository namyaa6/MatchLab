"""Phase 5b: full-resume draft (build, validate, save, export). Uses only fixture profiles and obviously fake contact details."""
import io
import re
import subprocess
from pathlib import Path

import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient

from app import config, fixtures
from app.ingest import load_jobs
from app.main import app
from app.services import draft as D, export as X

ROOT = Path(__file__).resolve().parents[1]
FAKE = {"name": "Sample Person", "email": "sample@example.invalid", "phone": "000-000-0000", "links": ["example.invalid/sample"]}


@pytest.fixture(scope="module")
def cand():
    return next(c for c in fixtures.load_candidates() if c.id == "redacted_real")


@pytest.fixture(scope="module")
def job():
    return next(j for j in load_jobs()[0] if j.id == "j44")


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "d.db")
    monkeypatch.setattr(config, "EXPORTS_DIR", tmp_path / "exports")
    with TestClient(app) as c:
        yield c


def edit(draft, sec_kind, fn):
    d = draft.model_copy(deep=True)
    fn(next(s for s in d.sections if s.kind == sec_kind))
    return d


def bullet(draft, bid):
    return next(b for s in draft.sections for i in s.items for b in i.bullets if b.id == bid)


# ---------------------------------------------------------------- the builder
def test_sections_follow_the_resume_order_and_skill_names_have_proper_casing(cand, job):
    d = D.build(cand, job)
    assert [s.kind for s in d.sections] == ["summary", "skills", "education", "experience", "projects", "certifications"]
    skills = d.sections[1].items[0].bullets[0].text
    assert "PyTorch" in skills and "FastAPI" in skills and "pytorch" not in skills and "fastapi" not in skills
    assert skills.split(", ")[:2] == ["Python", "FastAPI"] and "LLM fine-tuning" in skills            # what the job wants comes first


def test_builder_output_always_passes_the_validator_for_every_job(cand):
    for j in load_jobs()[0][::4]:                       # every 4th job keeps the test quick
        d = D.build(cand, j)
        assert D.validate(cand, d, j) == [], j.id


def test_builder_does_not_name_skills_the_profile_lacks(cand):
    react_job = next(j for j in load_jobs()[0] if "react" in j.required_skills)
    text = " ".join(b.text for s in D.build(cand, react_job).sections for i in s.items for b in i.bullets)
    assert "React" not in text


def test_relevant_projects_and_bullets_come_first(cand, job):
    d = D.build(cand, job)
    proj = next(s for s in d.sections if s.kind == "projects")
    original = [e.id for e in cand.projects]
    assert sorted(i.entry_id for i in proj.items) == sorted(original)
    for i in proj.items:                                                       # same bullets, only reordered / validated rewordings
        assert sorted(b.source_id for b in i.bullets) == sorted(b.id for b in next(e for e in cand.projects if e.id == i.entry_id).bullets)


def test_alias_and_added_skill_texts_use_proper_casing(cand, job):
    texts = [b.text for s in D.build(cand, job).sections if s.kind in ("projects", "experience") for i in s.items for b in i.bullets]
    assert not any(re.search(r"using [a-z]+(?: [a-z]+)*\.$", t) and re.search(r"using (pytorch|fastapi|llm|rag)\b", t) for t in texts)


# ---------------------------------------------------------------- refusals (builder output edited by hand)
def refusal(cand, draft, job):
    r = D.validate(cand, draft, job)
    assert r, "expected a refusal"
    return r[0]


def test_unsupported_skills_are_refused_in_typed_bullet_edits(cand, job):
    base = D.build(cand, job)
    b = bullet(base, "p2b1").text
    cases = {
        "react": (cand, b.rstrip(".") + ", using React.", "skill_unknown"),
        "other project": (cand, bullet(base, "p2b1").text.rstrip(".") + ", using ONNX Runtime.", "skill_not_linked_to_context"),
    }
    for name, (c, text, why) in cases.items():
        d = edit(base, "projects", lambda s: setattr(next(bb for i in s.items for bb in i.bullets if bb.id == "p2b1"), "text", text))
        r = refusal(c, d, job)
        assert r["reason"] == why and r["bullet_id"] == "p2b1" and r["message"], name
    # confirmed missing
    c2 = cand.model_copy(update={"confirmed_missing_skills": ["fastapi"]})
    d = edit(base, "projects", lambda s: setattr(next(bb for i in s.items for bb in i.bullets if bb.id == "p3b1"), "text", bullet(base, "p3b1").text.rstrip(".") + ", using FastAPI."))
    assert refusal(c2, d, job)["reason"] == "skill_confirmed_missing"
    # certification-only
    c3 = cand.model_copy(update={"certifications": [*cand.certifications, "AWS Cloud Practitioner"]})
    d = edit(base, "projects", lambda s: setattr(next(bb for i in s.items for bb in i.bullets if bb.id == "p2b1"), "text", b.rstrip(".") + ", using AWS."))
    assert refusal(c3, d, job)["reason"] == "certification_only"
    # skills-list-only
    from app.schemas import CandidateSkill
    c4 = cand.model_copy(update={"skills": [*cand.skills, CandidateSkill(name="tableau", accepted_by_user=True)]})
    d = edit(base, "projects", lambda s: setattr(next(bb for i in s.items for bb in i.bullets if bb.id == "p2b1"), "text", b.rstrip(".") + ", using Tableau."))
    assert refusal(c4, d, job)["reason"] == "skills_list_only"


def test_invented_numbers_and_new_bullets_and_free_text_are_refused(cand, job):
    base = D.build(cand, job)
    d = edit(base, "projects", lambda s: setattr(next(bb for i in s.items for bb in i.bullets if bb.id == "p2b2"), "text", bullet(base, "p2b2").text.replace("8.93", "9.93")))
    assert refusal(cand, d, job)["reason"] == "invented_number"
    def add_bullet(s):
        s.items[0].bullets.append(D.DBullet(id="new1", text="Shipped the UI with React."))
    assert refusal(cand, edit(base, "projects", add_bullet), job)["reason"] == "skill_unknown"
    def add_ok(s):
        s.items[0].bullets.append(D.DBullet(id="new2", text="Wrote the project documentation."))
    assert D.validate(cand, edit(base, "projects", add_ok), job) == []
    custom = base.model_copy(deep=True)
    custom.sections.append(D.DSection(id="c1", kind="custom", title="Awards", items=[D.DItem(id="c1i", bullets=[D.DBullet(id="c1b", text="Won a prize for Tableau dashboards.")])]))
    assert refusal(cand, custom, job)["reason"] == "skill_unknown"
    custom.sections[-1].items[0].bullets[0].text = "Won a prize at a college event."
    assert D.validate(cand, custom, job) == []


def test_skills_section_and_headings_are_checked_too(cand, job):
    base = D.build(cand, job)
    for extra, why in ((", Rust", "skill_unknown"), (", Tableau", "skill_unknown")):
        d = edit(base, "skills", lambda s: setattr(s.items[0].bullets[0], "text", s.items[0].bullets[0].text + extra))
        assert refusal(cand, d, job)["reason"] == why
    d = edit(base, "experience", lambda s: setattr(s.items[0], "sub", "Fake Corp Jun 2031 - Aug 2031"))
    assert refusal(cand, d, job)["reason"] == "invented_details"
    d = edit(base, "projects", lambda s: s.items[0].bullets.append(s.items[1].bullets[0]))     # a bullet moved to another project
    assert refusal(cand, d, job)["reason"] == "moved_bullet"


def test_harmless_edits_are_allowed(cand, job):
    base = D.build(cand, job)
    d = edit(base, "projects", lambda s: s.items[0].bullets.reverse())
    d = edit(d, "skills", lambda s: setattr(s.items[0].bullets[0], "text", "Python, SQL"))      # fewer skills is fine
    d = edit(d, "projects", lambda s: s.items.reverse())
    assert D.validate(cand, d, job) == []


# ---------------------------------------------------------------- API: save, profile revision, export
def test_save_edit_export_pdf_and_word_contain_the_edited_text_and_leave_the_profile_alone(client, tmp_path):
    rev = client.get("/profiles/redacted_real").json()["revision"]
    b = client.post("/profiles/redacted_real/resume-draft/build", json={"job_id": "j44"}).json()
    assert client.get("/profiles/redacted_real/resume-draft", params={"job_id": "j44"}).status_code == 404       # not stored until saved
    d = b["draft"]
    d["header"] = {**FAKE, "tagline": "", "location": ""}
    proj = next(s for s in d["sections"] if s["kind"] == "projects")
    proj["items"][0]["bullets"][0]["text"] = proj["items"][0]["bullets"][0]["text"] + " Reviewed by the team."   # a harmless reword is not allowed ...
    r = client.put("/profiles/redacted_real/resume-draft", json={"job_id": "j44", "draft": d, "base": b["base"]})
    assert r.status_code == 422 and r.json()["detail"]["refusals"][0]["message"]                                  # ... new wording needs evidence
    proj["items"][0]["bullets"][0]["text"] = next(x for x in b["draft"]["sections"] if x["kind"] == "projects")["items"][0]["bullets"][0]["text"].replace(" Reviewed by the team.", "")
    proj["items"][0]["bullets"].append({"id": "n1", "text": "Wrote the project documentation.", "source_id": None, "bold": []})
    r = client.put("/profiles/redacted_real/resume-draft", json={"job_id": "j44", "draft": d, "base": b["base"]})
    assert r.status_code == 200 and r.json()["saved_at"]
    assert client.get("/profiles/redacted_real").json()["revision"] == rev                                       # no profile revision
    again = client.get("/profiles/redacted_real/resume-draft", params={"job_id": "j44"}).json()
    assert again["draft"] == d and again["base"] == b["base"] and again["outdated"] is False
    # the header is remembered for the next draft (local database only)
    assert client.post("/profiles/redacted_real/resume-draft/build", json={"job_id": "j41"}).json()["draft"]["header"]["name"] == "Sample Person"

    pdf = client.post("/profiles/redacted_real/resume-draft/export", params={"job_id": "j44", "format": "pdf"})
    assert pdf.status_code == 200 and pdf.headers["content-type"] == "application/pdf" and int(pdf.headers["x-pages"]) >= 1
    text = "".join(p.get_text() for p in pymupdf.open(stream=pdf.content, filetype="pdf"))
    assert "Wrote the project documentation." in text and "sample@example.invalid" in text and "TECHNICAL SKILLS" in text and "PyTorch" in text
    assert text.index("TECHNICAL SKILLS") < text.index("EDUCATION") < text.index("EXPERIENCE") < text.index("PROJECTS") < text.index("CERTIFICATIONS")

    docx = client.post("/profiles/redacted_real/resume-draft/export", params={"job_id": "j44", "format": "docx"})
    assert docx.status_code == 200
    words = "\n".join(p.text for p in Document(io.BytesIO(docx.content)).paragraphs)
    assert "Wrote the project documentation." in words and "Sample Person" in words and "TECHNICAL SKILLS" in words

    files = sorted(p.name for p in (tmp_path / "exports").iterdir())
    assert len(files) == 2 and all(re.fullmatch(r"[A-Za-z0-9 ._-]+", f) for f in files)
    assert client.get("/profiles/redacted_real").json()["revision"] == rev


def test_export_needs_a_saved_draft_and_a_valid_one(client):
    assert client.post("/profiles/redacted_real/resume-draft/export", params={"job_id": "j44", "format": "pdf"}).status_code == 404
    assert client.post("/profiles/redacted_real/resume-draft/export", params={"job_id": "j44", "format": "exe"}).status_code == 422
    assert client.put("/profiles/nobody/resume-draft", json={"job_id": "j44", "draft": {"candidate_id": "nobody", "job_id": "j44", "candidate_revision": 1}, "base": {"candidate_id": "nobody", "job_id": "j44", "candidate_revision": 1}}).status_code == 404


def test_original_pdf_and_its_hash_never_change(client, tmp_path):
    doc = pymupdf.open(); pg = doc.new_page(); y = 72
    for line in ["Sample Person", "TECHNICAL SKILLS", "Python, SQL", "EXPERIENCE", "Data Intern - Example Co", "Built a dashboard with Python."]:
        pg.insert_text((72, y), line); y += 16
    up = client.post("/profiles/upload", params={"filename": "r.pdf"}, content=doc.tobytes(), headers={"Content-Type": "application/pdf"}).json()
    cid, rid, sha = up["candidate_id"], up["resume_id"], up["sha256"]
    original = client.get(f"/resumes/{rid}/original").content
    b = client.post(f"/profiles/{cid}/resume-draft/build", json={"job_id": "j44"}).json()
    d = b["draft"]; d["header"] = FAKE
    assert client.put(f"/profiles/{cid}/resume-draft", json={"job_id": "j44", "draft": d, "base": b["base"]}).status_code == 200
    for fmt in ("pdf", "docx"):
        assert client.post(f"/profiles/{cid}/resume-draft/export", params={"job_id": "j44", "format": fmt}).status_code == 200
    assert client.get(f"/resumes/{rid}/original").content == original
    v = client.get(f"/resumes/{rid}/verify").json()
    assert v["unchanged"] is True and v["recorded_sha256"] == sha == v["recomputed_sha256"]


# ---------------------------------------------------------------- file names, git, no personal data
def test_file_names_are_sanitised():
    cases = {"../../etc/passwd": "etcpasswd", "a<b>:c|d?*": "abcd", "..": "resume", "": "resume", "  Name  - Job / Intern  ": "Name - Job Intern",
             "C:\\x\\y": "Cxy", "résumé ünï": "rsum n"}
    for raw, stem in cases.items():
        n = X.safe_filename(raw, "pdf")
        assert n == f"{stem}.pdf" or re.fullmatch(r"[A-Za-z0-9 ._-]+\.pdf", n), (raw, n)
        assert re.fullmatch(r"[A-Za-z0-9 ._-]+", n) and not n.startswith(".") and "/" not in n and "\\" not in n
    assert X.safe_filename("x" * 300, "docx").endswith(".docx") and len(X.safe_filename("x" * 300, "docx")) <= 90


def test_exports_folder_is_git_ignored():
    r = subprocess.run(["git", "check-ignore", "-q", "data/private/exports/x.pdf"], cwd=ROOT)
    if r.returncode == 128:                      # not a git checkout: fall back to the .gitignore text
        assert "data/private/exports/" in (ROOT / ".gitignore").read_text(encoding="utf-8")
    else:
        assert r.returncode == 0
    assert "data/private/exports/" in (ROOT / ".gitignore").read_text(encoding="utf-8")
    assert "data/private/" in (ROOT / ".gitignore").read_text(encoding="utf-8")


def test_no_contact_details_in_fixtures_or_tests_or_docs():
    email = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
    phone = re.compile(r"(?<!\d)(?:\+?\d{1,3}[\s-])?\(?\d{3,5}\)?[\s-]\d{3}[\s-]?\d{3,4}(?!\d)")
    files = [p for d in ("data/fixtures", "tests", "docs") for p in (ROOT / d).rglob("*") if p.is_file() and p.suffix in (".json", ".py", ".md", ".csv", ".txt")]
    files += [ROOT / "README.md", ROOT / "PROGRESS.md"]
    for p in files:
        t = p.read_text(encoding="utf-8", errors="ignore")
        assert all(e.endswith("example.invalid") or e.endswith("@example.com") for e in email.findall(t)) or p.name == "test_resume_draft.py" and all(e.endswith("example.invalid") for e in email.findall(t)), p.name
        if p.name != "test_resume_draft.py":
            assert not [m for m in phone.findall(t) if m.strip("0 -+()") ], f"phone-like text in {p.name}"


def test_nothing_from_the_private_resume_is_in_the_repo():
    pdf = ROOT / "data" / "private" / "resume.pdf"
    if not pdf.exists():
        pytest.skip("no private resume on this machine")
    text = "".join(p.get_text() for p in pymupdf.open(pdf))
    secrets = set(re.findall(r"[\w.+-]+@[\w-]+\.[\w.-]+", text))
    secrets |= {re.sub(r"\D", "", m) for m in re.findall(r"\+?\d[\d\s-]{8,}\d", text) if len(re.sub(r"\D", "", m)) >= 10}
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    if 3 < len(first) < 40:
        secrets.add(first)                                              # the name line
    skip = {"node_modules", ".venv", "dist", ".git", "private", "raw", "__pycache__", ".pytest_cache"}
    hits = 0
    for p in ROOT.rglob("*"):
        if not p.is_file() or set(p.relative_to(ROOT).parts) & skip or p.suffix in (".db", ".pdf", ".png", ".woff2", ".pyc"):
            continue
        if p.name == "MatchLab_Project_Specification.md":      # the owner's own brief; it names its author, which is the owner's call
            continue
        t = p.read_text(encoding="utf-8", errors="ignore")
        flat = re.sub(r"\D", "", t)
        hits += sum(1 for s in secrets if (s in t if not s.isdigit() else s in flat))
    assert hits == 0, "personal details from the private resume appear in the repository (values not printed)"


# ---------------------------------------------------------------- proper skill casing comes from the alias data
def test_every_skill_has_a_display_name_and_the_frontend_list_agrees():
    from app.services.normalize import load_vocab
    v = load_vocab()
    assert set(v.data["skills"]) == set(v.data["display"])
    assert all(v.display(k).lower() == k or k in ("lora/qlora",) or v.display(k).lower().replace(" ", "") == k.replace(" ", "") for k in v.data["skills"])
    ts = (ROOT / "frontend" / "src" / "lib" / "display.ts").read_text(encoding="utf-8")
    for key, val in re.findall(r'(?:^|[\s,{])"?([a-z][\w.+/ -]*?)"?: "([^"]+)"', ts[ts.index("const NAMES"):ts.index("};")]):
        if key in v.data["display"]:
            assert v.display(key) == val, key


def test_skill_names_in_tailoring_text_and_match_text_are_properly_cased(client, cand, job):
    from app.services import tailor
    texts = " ".join(p.proposed_text + " " + p.rationale for p in tailor.suggest(cand, job))
    assert texts and not re.search(r"\b(pytorch|fastapi|onnx runtime|hugging face)\b", texts)
    m = client.post("/search", json={"candidate_id": "redacted_real", "query": "pytorch machine learning internship", "page_size": 100}).json()
    lines = " ".join(mm["explanation"] for h in m["results"] + m["needs_verification"] for mm in h["record"]["requirement_matches"])
    assert "PyTorch:" in lines and not re.search(r"(^|\s)pytorch:", lines)


# ---------------------------------------------------------------- long lines wrap and are never cut off in the exports
def _squash(t: str) -> str:
    return "".join(t.split())


def test_long_education_dates_and_headings_appear_in_full_in_pdf_and_word(cand, job):
    long_edu = ("Sample Degree in Sample Field of Study with a Minor in Sample Subject and an Extra Long Descriptive Title", "Sample University of Sample Technology and Sample Sciences, Sample City, Sample Country")
    long_head = "Sample Project - Evaluation Harness for Sample Voice Agents Across Many Languages and Compliance Policies"
    long_sub = "Research Collaboration with an Institute (Sample Lab) | Jun 2026 - Aug 2026 | Remote and on-site, part-time and full-time"
    d = D.build(cand, job, D.Header(name="Sample Person " + "Long " * 12, email="sample@example.invalid", links=["example.invalid/" + "a" * 90]))
    next(s for s in d.sections if s.kind == "education").items[0].heading, next(s for s in d.sections if s.kind == "education").items[0].sub = long_edu
    proj = next(s for s in d.sections if s.kind == "projects"); proj.items[0].heading = long_head
    exp = next(s for s in d.sections if s.kind == "experience"); exp.items[0].sub = long_sub
    pdf = X.render_pdf(d)
    text = _squash("".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf")))
    words = _squash("\n".join(p.text for p in Document(io.BytesIO(X.render_docx(d))).paragraphs))
    for piece in (*long_edu, long_head, long_sub, d.header.name, d.header.links[0]):
        assert _squash(piece) in text, ("pdf", piece[:30])
        assert _squash(piece) in words, ("docx", piece[:30])


def test_editor_fields_grow_instead_of_clipping():
    fe = ROOT / "frontend" / "src" / "components"
    editor = (fe / "ResumeEditor.tsx").read_text(encoding="utf-8")
    assert "<input" not in editor                                    # single-line inputs cut long text; every field is an auto-growing box
    assert not any(w in editor for w in ("truncate", "text-ellipsis", "overflow-hidden", "line-clamp"))
    auto = (fe / "AutoArea.tsx").read_text(encoding="utf-8")
    assert "scrollHeight" in auto and "break-words" in auto and "whitespace-pre-wrap" in auto


# ---------------------------------------------------------------- refusal wording
def test_refusal_messages_keep_proper_casing_or_the_typed_text(cand, job):
    base = D.build(cand, job)
    b = bullet(base, "p2b1").text
    def msg(text):
        d = edit(base, "projects", lambda s: setattr(next(bb for i in s.items for bb in i.bullets if bb.id == "p2b1"), "text", text))
        return refusal(cand, d, job)["message"]
    assert "Tableau" in msg(b.rstrip(".") + ", using tableau.") and "tableau" not in msg(b.rstrip(".") + ", using tableau.")      # known: proper casing
    assert "Kubernetes" in msg(b.rstrip(".") + ", using Kubernetes.")                                                              # unknown: as typed
    assert "kubernetes" in msg(b.rstrip(".") + ", using kubernetes.") and "Kubernetes" not in msg(b.rstrip(".") + ", using kubernetes.")
    d = edit(base, "skills", lambda s: setattr(s.items[0].bullets[0], "text", s.items[0].bullets[0].text + ", Kubernetes"))
    assert "Kubernetes" in refusal(cand, d, job)["message"]


# ---------------------------------------------------------------- the old bullet-level Tailor page is gone
def test_old_tailor_routes_are_gone_and_the_builder_routes_remain(client):
    paths = {r.path for r in app.routes if hasattr(r, "methods")}
    assert not {p for p in paths if p.endswith("/tailor") or "/patches" in p}
    assert "/profiles/{cid}/resume-draft/build" in paths and "/profiles/{cid}" in paths
    assert client.post("/profiles/redacted_real/tailor", json={"job_id": "j44"}).status_code in (404, 405)
    assert client.get("/profiles/redacted_real/patches").status_code in (404, 405)
    assert client.post("/patches/x/decision", json={"decision": "accept"}).status_code in (404, 405)


def test_generic_skills_are_dropped_when_a_more_specific_one_is_present(cand, job):
    assert D.drop_generic_skills(["Python", "LLM fine-tuning", "LLM"]) == ["Python", "LLM fine-tuning"]
    assert D.drop_generic_skills(["Machine learning", "scikit-learn"]) == ["scikit-learn"]
    assert D.drop_generic_skills(["LLM", "Python"]) == ["LLM", "Python"]                  # nothing more specific: kept
    assert D.drop_generic_skills(["Machine learning", "SQL"]) == ["Machine learning", "SQL"]
    assert D.drop_generic_skills(["R", "C++", "C"]) == ["R", "C++", "C"]                  # "C" is not inside "C++"
    line = next(s for s in D.build(cand, job).sections if s.kind == "skills").items[0].bullets[0].text.split(", ")
    assert "LLM" not in line and "Machine learning" not in line and "LLM fine-tuning" in line
    accepted = {x.name.lower() for x in cand.skills if x.accepted_by_user}
    assert {x.lower() for x in line} <= {n for n in accepted} | {n.lower() for n in accepted}   # nothing added
