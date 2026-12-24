"""The tailored tagline: rule-based, deterministic, built only from the job's title, the profile's education and supported required skills."""
from __future__ import annotations

import io

import pymupdf
import pytest
from docx import Document
from fastapi.testclient import TestClient

from app import config, fixtures
from app.ingest import load_jobs
from app.main import app
from app.schemas import Bullet, Candidate, CandidateSkill, Education, Entry, SkillGroup
from app.services import draft as D, export as X, resume_style as S

JOBS = {j.id: j for j in load_jobs()[0]}
FAKE = {"name": "Sample Person", "email": "sample@example.invalid", "phone": "000-000-0000", "links": [], "location": ""}


@pytest.fixture(scope="module")
def real():
    return next(c for c in fixtures.load_candidates() if c.id == "redacted_real")


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "d.db")
    monkeypatch.setattr(config, "EXPORTS_DIR", tmp_path / "exports")
    with TestClient(app) as c:
        yield c


def small(skills_listed=(), project_text="Built a service in Python.", education=True, tagline=None) -> Candidate:
    return Candidate(
        id="synth_tag", tagline=tagline,
        skills=[CandidateSkill(name=n, accepted_by_user=True) for n in skills_listed],
        education=[Education(degree="B.Tech in Artificial Intelligence and Machine Learning", institution="Sample University", grad_year=2028)] if education else [],
        projects=[Entry(id="p1", title="Sample Project", section="projects", skills_used=["Python"], bullets=[Bullet(id="p1b1", text=project_text)])])


def job_with(base: str, **update):
    return JOBS[base].model_copy(update={"title": "Sample Role Intern", "company": "Sample Co", **update})


# ---------------------------------------------------------------- content
def test_tagline_differs_between_two_jobs_for_the_same_profile(real):
    a, b = D.make_tagline(real, JOBS["j44"]), D.make_tagline(real, JOBS["j14"])
    assert a and b and a != b
    assert a.startswith("AI Intern candidate | B.Tech AI & ML | ") and b.startswith("Computer Vision Intern candidate | B.Tech AI & ML | ")
    assert D.build(real, JOBS["j44"]).header.tagline == a                      # it is the draft's tagline


def test_only_supported_required_skills_appear_and_partial_or_unknown_never_do():
    # python: named in the project (supported). pytorch: not mentioned, but tensorflow is evidenced -> partial. docker: unknown.
    c = small(project_text="Built a service in Python and trained a model with TensorFlow.")
    j = job_with("j44", required_skills=["python", "pytorch", "docker", "tensorflow"], required_skill_groups=[], preferred_skills=["sql"])
    tg = D.make_tagline(c, j)
    assert "Python" in tg and "TensorFlow" in tg
    assert "PyTorch" not in tg and "Docker" not in tg and "SQL" not in tg      # partial, unknown and merely preferred are left out
    assert tg.endswith("Python \u00b7 TensorFlow")                             # the job's own order
    assert D.make_tagline(c.model_copy(update={"confirmed_missing_skills": ["python"]}), j).endswith("| TensorFlow")


def test_no_supported_skill_leaves_out_the_skills_part_and_no_education_leaves_out_the_field():
    c = small(education=False, project_text="Wrote documentation.")
    j = job_with("j44", required_skills=["kubernetes", "docker"], required_skill_groups=[])
    assert D.make_tagline(c, j) == "Sample Role Intern candidate"
    assert D.make_tagline(small(project_text="Wrote documentation."), j) == "Sample Role Intern candidate | B.Tech AI & ML"


def test_at_most_three_skills_and_an_any_of_group_counts_once():
    c = small(project_text="Used Python, SQL, Docker, Git and FastAPI.")
    j = job_with("j44", required_skills=["python", "sql", "docker", "git"], required_skill_groups=[])
    assert D.make_tagline(c, j).count("\u00b7") == 2
    j2 = job_with("j44", required_skills=[], required_skill_groups=[SkillGroup(skills=["python", "sql"])])
    assert D.make_tagline(c, j2).endswith("| Python")


def test_title_is_tidied_but_keeps_the_level_word():
    assert D.tidy_title("Software Engineering Intern (Python)") == "Software Engineering Intern"
    assert D.tidy_title("AI Intern, LLM Applications") == "AI Intern"
    assert D.tidy_title("ML Intern at Delta Streams - Remote") == "ML Intern"
    assert D.tidy_title("Data Intern \u20b925,000 stipend", "") == "Data Intern"
    assert D.tidy_title("Orbit Retail Tech Machine Learning Intern", "Orbit Retail Tech") == "Machine Learning Intern"


def test_a_profiles_own_tagline_replaces_the_field_of_study_and_the_skills_are_still_tailored():
    c = small(tagline="Interested in applied NLP")
    j = job_with("j44", required_skills=["python"], required_skill_groups=[])
    assert D.make_tagline(c, j) == "Sample Role Intern candidate | Interested in applied NLP | Python"


# ---------------------------------------------------------------- length and shortening order
def test_length_cap_drops_the_field_of_study_first_then_the_last_skill():
    c = small(project_text="Used Python, PyTorch and Docker.")
    long_role = "Machine Learning Research Engineering Intern"
    j = job_with("j44", title=long_role, required_skills=["python", "pytorch", "docker"], required_skill_groups=[])
    full = f"{long_role} candidate | B.Tech AI & ML | Python \u00b7 PyTorch \u00b7 Docker"
    assert len(full) > D.TAGLINE_MAX
    t = D.make_tagline(c, j)
    assert len(t) <= D.TAGLINE_MAX and "B.Tech" not in t                         # the field of study goes first ...
    assert t == f"{long_role} candidate | Python \u00b7 PyTorch \u00b7 Docker"             # ... and every skill still fits
    j2 = job_with("j44", title="Machine Learning Research Engineering Intern Program Cohort", required_skills=["python", "pytorch", "docker"], required_skill_groups=[])
    t2 = D.make_tagline(c, j2)
    assert len(t2) <= D.TAGLINE_MAX and "Docker" not in t2 and "B.Tech" not in t2
    # a tagline that fits keeps everything
    assert D.make_tagline(c, job_with("j44", required_skills=["python", "pytorch", "docker"], required_skill_groups=[])) == \
        "Sample Role Intern candidate | B.Tech AI & ML | Python \u00b7 PyTorch \u00b7 Docker"


def test_every_fixture_job_gets_a_tagline_within_the_cap(real):
    for j in JOBS.values():
        assert len(D.make_tagline(real, j)) <= D.TAGLINE_MAX, j.id


# ---------------------------------------------------------------- validator
def test_the_generated_tagline_passes_and_a_skill_not_on_the_profile_typed_into_it_is_refused(real):
    j = JOBS["j44"]
    d = D.build(real, j)
    assert D.validate(real, d, j) == []
    bad = d.model_copy(deep=True)
    bad.header.tagline = d.header.tagline + " \u00b7 Tableau"
    r = [x for x in D.validate(real, bad, j) if x["field"] == "tagline"]
    assert r and "Tableau" in r[0]["message"]
    typed = d.model_copy(deep=True)
    typed.header.tagline = "Aspiring engineer who likes Python"                  # user-typed: the ordinary free-text rules apply
    assert D.validate(real, typed, j) == []
    typed.header.tagline = "Engineer with 12 years of experience"                 # an invented number is refused like any free text
    assert any(x["field"] == "tagline" for x in D.validate(real, typed, j))


# ---------------------------------------------------------------- saved edits, start again
def test_user_edits_survive_save_and_reload_and_start_again_regenerates_it(client, real):
    b = client.post("/profiles/redacted_real/resume-draft/build", json={"job_id": "j44"}).json()
    generated = b["draft"]["header"]["tagline"]
    assert generated == D.make_tagline(real, JOBS["j44"])
    d = b["draft"]
    d["header"] = {**FAKE, "tagline": "Aspiring engineer who likes Python"}
    assert client.put("/profiles/redacted_real/resume-draft", json={"job_id": "j44", "draft": d, "base": b["base"]}).status_code == 200
    again = client.get("/profiles/redacted_real/resume-draft", params={"job_id": "j44"}).json()
    assert again["draft"]["header"]["tagline"] == "Aspiring engineer who likes Python"            # not overwritten on reload
    assert again["base"]["header"]["tagline"] == generated                                         # 'Reset whole draft' returns to this
    other = client.post("/profiles/redacted_real/resume-draft/build", json={"job_id": "j14"}).json()["draft"]["header"]
    assert other["tagline"] == D.make_tagline(real, JOBS["j14"]) and other["name"] == "Sample Person"   # the contact header is remembered, the tagline is not
    restart = client.post("/profiles/redacted_real/resume-draft/build", json={"job_id": "j44"}).json()["draft"]["header"]["tagline"]
    assert restart == generated                                                                    # Start again from profile
    refused = {**d, "header": {**FAKE, "tagline": "Python and Tableau candidate"}}
    r = client.put("/profiles/redacted_real/resume-draft", json={"job_id": "j44", "draft": refused, "base": b["base"]})
    assert r.status_code == 422 and any(x["field"] == "tagline" for x in r.json()["detail"]["refusals"])


# ---------------------------------------------------------------- rendering
def test_tagline_renders_in_pdf_and_word_in_the_taglines_style_and_nothing_when_empty(real):
    j = JOBS["j44"]
    d = D.build(real, j)
    d.header = D.Header(**{**d.header.model_dump(), "name": "Sample Person", "email": "sample@example.invalid"})
    st = S.default_style()
    doc = pymupdf.open(stream=X.render_pdf(d, st), filetype="pdf")
    spans = [s for b in doc[0].get_text("dict")["blocks"] for l in b.get("lines", []) for s in l["spans"]]
    tag = [s for s in spans if s["text"].startswith("AI Intern candidate")]
    assert tag and abs(tag[0]["size"] - st.tagline.size) < 0.6
    assert "#%06x" % tag[0]["color"] == st.tagline.color.lower() or abs(tag[0]["color"] - int(st.tagline.color.lstrip("#"), 16)) == 0
    name = next(s for s in spans if s["text"].startswith("Sample Person"))
    assert tag[0]["origin"][1] > name["origin"][1]                                   # sits under the name
    paras = [p.text for p in Document(io.BytesIO(X.render_docx(d, st))).paragraphs]
    assert D.make_tagline(real, j) in paras
    empty = d.model_copy(deep=True)
    empty.header.tagline = ""
    text = "".join(p.get_text() for p in pymupdf.open(stream=X.render_pdf(empty, st), filetype="pdf"))
    assert "candidate |" not in text
    assert all("candidate |" not in p for p in (p.text for p in Document(io.BytesIO(X.render_docx(empty, st))).paragraphs))
