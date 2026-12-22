"""resume.py: PDF parsing, contact stripping, original stored byte-for-byte, unchanged-original hash check."""
import re
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import connect, init_db
from app.main import app
from app.services import resume

REAL = Path(__file__).resolve().parents[1] / "data" / "private" / "resume.pdf"


def make_pdf() -> bytes:
    """A synthetic single-column resume with the layout the parser expects (no real person)."""
    doc = pymupdf.open()
    page = doc.new_page()
    y = [30.0]

    def put(text, x=23, size=9.5, bold=False, dy=13, right=None):
        page.insert_text((x, y[0]), text, fontsize=size, fontname="hebo" if bold else "helv")
        if right:
            page.insert_text((470, y[0]), right, fontsize=size, fontname="helv")
        y[0] += dy

    put("Test Person", size=27, bold=True, dy=24)
    put("Software Intern", size=12.5, bold=True, dy=18)
    put("Pune, India", size=8.5)
    put("LinkedIn: https://www.linkedin.com/in/test-person/   |   GitHub: https://github.com/test-person/", size=8.5, bold=True, dy=18)
    put("person@example.invalid   +91 98765 43210", size=8.5, dy=18)
    put("Undergraduate with experience in Python services and machine learning pipelines and evaluation.", dy=20)
    put("TECHNICAL SKILLS", size=11, bold=True, dy=16)
    put("Languages: Python, C++, SQL")
    put("Machine Learning: scikit-learn, LightGBM, PyTorch (basics)")
    put("Backend: FastAPI, Docker, PostgreSQL", dy=20)
    put("EDUCATION", size=11, bold=True, dy=16)
    put("Example Institute of Technology", bold=True)
    put("B.Tech in Computer Science  |  2023 - 2027", bold=True, dy=20)
    put("EXPERIENCE", size=11, bold=True, dy=16)
    put("Acme Labs - Backend Intern", bold=True, right="Jun 2026 - Aug 2026")
    put("Built a FastAPI service that cut report latency from 4s to 1s", x=39)
    put("by caching PostgreSQL queries.", x=39)
    put("Wrote 40 pytest tests for the billing module.", x=39, dy=20)
    put("PROJECTS", size=11, bold=True, dy=16)
    put("Churn Predictor", bold=True)
    put("Skills used: Python  \u00b7  scikit-learn  \u00b7  LightGBM", x=23, size=8.6)
    put("Trained a gradient boosted classifier on 20k rows; F1 0.81 on a held-out split.", x=39)
    put("Live demo: https://churn.example.invalid", size=8.6, dy=20)
    put("CERTIFICATIONS", size=11, bold=True, dy=16)
    put("Machine Learning Specialization - Example Academy")
    return doc.tobytes()


PDF = make_pdf()


@pytest.fixture()
def conn(tmp_path):
    p = tmp_path / "res.db"
    init_db(p)
    c = connect(p)
    yield c
    c.close()


def test_parse_sections_skills_entries_and_bullets():
    r = resume.parse_pdf(PDF)
    assert r.pages == 1 and r.grad_year == 2027 and r.degree_level == "bachelor"
    assert {"python", "c++", "sql", "scikit-learn", "lightgbm", "pytorch", "fastapi", "docker", "postgresql"} <= set(r.skills)
    assert "pytorch (basics)" not in r.skills                                 # parenthetical remark stripped
    assert r.education[0].institution == "Example Institute of Technology" and r.education[0].grad_year == 2027
    (e,) = r.experience
    assert e.id == "e1" and e.title == "Acme Labs - Backend Intern" and e.dates == "Jun 2026 - Aug 2026"
    assert [b.id for b in e.bullets] == ["e1b1", "e1b2"]
    assert e.bullets[0].text.endswith("by caching PostgreSQL queries.")        # wrapped lines joined
    (p,) = r.projects
    assert p.id == "p1" and p.skills_used == ["Python", "scikit-learn", "LightGBM"] and len(p.bullets) == 1
    assert r.certifications == ["Machine Learning Specialization - Example Academy"]


def test_contact_details_never_appear_in_parsed_output():
    r = resume.parse_pdf(PDF)
    blob = r.model_dump_json()
    assert not re.search(r"@|linkedin|github|https?://|Test Person|98765|Pune", blob, re.I)
    assert r.dropped_contact_lines >= 5


def test_parsed_candidate_is_a_draft_nothing_is_accepted():
    r = resume.parse_pdf(PDF)
    c = resume.to_candidate(r, "upload_x", "resume_x")
    assert c.skills and not any(s.accepted_by_user for s in c.skills)
    assert c.availability_from is None and c.location is None and c.confirmed_missing_skills == []
    from app.services.match import EvidenceIndex, build_evidence
    idx = EvidenceIndex(build_evidence(c))
    assert idx.direct("pytorch") == []                                          # unaccepted listing is not evidence
    assert idx.direct("fastapi")                                                # but a bullet mention is
    assert idx.direct("machine learning")                                       # and a certification name is


def test_parsing_is_deterministic():
    assert resume.parse_pdf(PDF) == resume.parse_pdf(PDF)


# ---------------- original + hash ----------------
def test_original_is_stored_byte_for_byte_and_hash_check_passes(conn, tmp_path):
    rid = resume.store_original(conn, PDF, "r.pdf")
    assert resume.original_bytes(conn, rid) == PDF
    disk = tmp_path / "r.pdf"
    disk.write_bytes(PDF)
    chk = resume.verify_original(conn, rid, disk)
    assert chk["unchanged"] and chk["recorded_sha256"] == chk["recomputed_sha256"] == resume.sha256_bytes(PDF)
    assert chk["disk_matches_recorded"]


def test_hash_check_detects_a_modified_original(conn, tmp_path):
    rid = resume.store_original(conn, PDF)
    conn.execute("UPDATE resumes SET content=? WHERE id=?", (PDF + b"x", rid))
    conn.commit()
    assert resume.verify_original(conn, rid)["unchanged"] is False
    rid2 = resume.store_original(conn, PDF + b"\n%edit")
    disk = tmp_path / "d.pdf"
    disk.write_bytes(b"different")
    assert resume.verify_original(conn, rid2, disk)["unchanged"] is False


def test_same_bytes_same_id_and_unknown_id(conn):
    assert resume.store_original(conn, PDF) == resume.store_original(conn, PDF)
    assert conn.execute("SELECT COUNT(*) n FROM resumes").fetchone()["n"] == 1
    assert resume.verify_original(conn, "nope")["found"] is False


def test_profile_edits_never_touch_the_original(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "e.db")
    with TestClient(app) as c:
        up = c.post("/profiles/upload", content=PDF, headers={"content-type": "application/pdf"}).json()
        cid, rid = up["candidate_id"], up["resume_id"]
        before = resume.sha256_bytes(c.get(f"/resumes/{rid}/original").content)
        assert before == up["sha256"] == resume.sha256_bytes(PDF)
        r = c.patch(f"/profiles/{cid}", json={"expected_revision": 1, "accept_skills": ["python"], "add_skills": ["rust"]})
        assert r.status_code == 200 and r.json()["profile"]["revision"] == 2
        assert c.get(f"/resumes/{rid}/original").content == PDF
        assert c.get(f"/resumes/{rid}/verify").json()["unchanged"] is True


def test_upload_endpoint_idempotent_and_rejects_non_pdf(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "u.db")
    with TestClient(app) as c:
        a = c.post("/profiles/upload", content=PDF).json()
        b = c.post("/profiles/upload", content=PDF).json()
        assert a["candidate_id"] == b["candidate_id"] and a["resume_id"] == b["resume_id"]
        prof = c.get(f"/profiles/{a['candidate_id']}").json()
        assert prof["revision"] == 1 and not any(s["accepted_by_user"] for s in prof["skills"])
        assert c.post("/profiles/upload", content=b"not a pdf").status_code == 422
        assert c.get("/resumes/nope/original").status_code == 404 and c.get("/resumes/nope/verify").status_code == 404


@pytest.mark.skipif(not REAL.exists(), reason="data/private/resume.pdf is local-only (git-ignored)")
def test_real_private_resume_parses_without_leaking_contact_details(conn):
    data = REAL.read_bytes()
    r = resume.parse_pdf(data)
    assert r.grad_year == 2028 and r.degree_level == "bachelor"
    assert len(r.experience) == 2 and len(r.projects) == 3 and r.certifications
    assert not re.search(r"@|linkedin\.com|github\.com|https?://", r.model_dump_json(), re.I)
    rid = resume.store_original(conn, data, "resume.pdf")
    assert resume.verify_original(conn, rid, REAL)["unchanged"]
