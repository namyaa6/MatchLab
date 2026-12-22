"""M11 tailoring. The validator must refuse every attempt to trick it; the original resume is never modified."""
import pytest
from fastapi.testclient import TestClient

from app import config, fixtures
from app.main import app
from app.schemas import CandidateSkill
from app.services import resume, tailor
from app.services.search import load_jobs

from test_resume import PDF

C = {c.id: c for c in fixtures.load_candidates()}
J = {j.id: j for j in load_jobs()}
RR = C["redacted_real"]
# redacted_real facts used below: project p1 (MaskWall) lists pytorch only in "Skills used"; experience e1 names LightGBM
# in a bullet; nothing in the profile mentions java, kubernetes or tensorflow.
P1B1 = next(b for e in RR.projects if e.id == "p1" for b in e.bullets if b.id == "p1b1")
P2B1 = next(b for e in RR.projects if e.id == "p2" for b in e.bullets if b.id == "p2b1")


def try_edit(cand, bullet_id, text):
    return tailor.validate_edit(cand, bullet_id, text)


def plus(text, skills):
    return text.rstrip().rstrip(".") + ", using " + skills + "."


# ---------------- allowed edits ----------------
def test_skill_evidenced_in_the_same_project_may_be_added():
    v = try_edit(RR, "p1b1", plus(P1B1.text, "PyTorch"))
    assert v.ok and v.added_skills == ["pytorch"]
    assert v.evidence and all(e.parent_id == "p1" and e.section == "projects" for e in v.evidence)


def test_rewording_with_no_new_facts_is_allowed():
    v = try_edit(RR, "p1b1", P1B1.text.replace("Fine-tuned and int8-quantized", "Int8-quantized and fine-tuned"))
    assert v.ok and v.added_skills == [] and v.evidence            # relies on the bullet itself


def test_alias_to_canonical_wording_is_allowed():
    c = RR.model_copy(deep=True)
    c.projects[2].bullets[0].text = "Trained an ExtraTrees regressor using sklearn on phone photos."
    v = try_edit(c, "p3b1", "Trained an ExtraTrees regressor using scikit-learn on phone photos.")
    assert v.ok and v.added_skills == []


# ---------------- tricks that MUST be refused ----------------
def test_refuses_a_skill_the_user_confirmed_missing_even_if_evidenced():
    c = RR.model_copy(update={"confirmed_missing_skills": ["pytorch"]})
    v = try_edit(c, "p1b1", plus(P1B1.text, "PyTorch"))
    assert not v.ok and v.reason == "skill_confirmed_missing"


def test_refuses_a_skill_with_no_evidence_unknown():
    v = try_edit(RR, "p1b1", plus(P1B1.text, "Java"))
    assert not v.ok and v.reason == "skill_unknown"


def test_refuses_a_skill_that_appears_only_in_a_certification():
    c = RR.model_copy(update={"certifications": RR.certifications + ["TensorFlow Developer Certificate"]})
    v = try_edit(c, "p1b1", plus(P1B1.text, "TensorFlow"))
    assert not v.ok and v.reason == "certification_only"
    # the shipped certification: 'machine learning' is only in a certification-and-skills-list for this profile
    c2 = RR.model_copy(update={"skills": [s for s in RR.skills if s.name != "machine learning"]})
    v2 = try_edit(c2, "p1b1", plus(P1B1.text, "machine learning"))
    assert not v2.ok and v2.reason == "certification_only"


def test_refuses_a_skill_that_is_only_in_the_skills_list():
    c = RR.model_copy(update={"skills": RR.skills + [CandidateSkill(name="rust", source="user", accepted_by_user=True)]})
    v = try_edit(c, "p1b1", plus(P1B1.text, "Rust"))                 # a word the vocabulary does not know
    assert not v.ok and v.reason == "skills_list_only"
    c2 = RR.model_copy(update={"skills": RR.skills + [CandidateSkill(name="tensorflow", source="user", accepted_by_user=True)]})
    v2 = try_edit(c2, "p1b1", plus(P1B1.text, "TensorFlow"))        # a vocabulary skill, listed but never used
    assert not v2.ok and v2.reason == "skills_list_only"


def test_refuses_a_skill_from_a_different_project():
    # pytorch is evidenced only in project p1; p2 is a different project
    assert try_edit(RR, "p1b1", plus(P1B1.text, "PyTorch")).ok
    v = try_edit(RR, "p2b1", plus(P2B1.text, "PyTorch"))
    assert not v.ok and v.reason == "skill_not_linked_to_context"
    # LightGBM is named in experience e1; it must not move into a project bullet either
    v2 = try_edit(RR, "p3b1", plus(next(b for e in RR.projects if e.id == "p3" for b in e.bullets).text, "LightGBM"))
    assert not v2.ok and v2.reason in ("skill_not_linked_to_context",)


def test_missing_wins_over_every_other_reason():
    c = RR.model_copy(update={"confirmed_missing_skills": ["java"]})
    assert try_edit(c, "p1b1", plus(P1B1.text, "Java")).reason == "skill_confirmed_missing"


@pytest.mark.parametrize("extra,reason", [
    (", cutting latency by 40%", "invented_number"),
    (", saving 3 hours a week", "invented_number"),
    (" in 2025", "invented_number"),
    (", deployed on Kubeflowz", "unsupported_new_content"),            # a tool the vocabulary does not even know
    (", winning first prize", "unsupported_new_content"),               # an invented outcome
])
def test_refuses_invented_metrics_dates_tools_and_outcomes(extra, reason):
    v = try_edit(RR, "p1b1", P1B1.text.rstrip(".") + extra + ".")
    assert not v.ok and v.reason == reason


def test_refuses_changed_numbers_and_empty_or_unknown_targets():
    v = try_edit(RR, "p1b1", P1B1.text.replace("0.905", "0.95"))
    assert not v.ok and v.reason == "invented_number"
    assert try_edit(RR, "p1b1", P1B1.text).reason == "no_change"
    assert try_edit(RR, "p1b1", "  ").reason == "empty_text"
    assert try_edit(RR, "zzz", "anything").reason == "unknown_bullet"


def test_reorder_must_keep_exactly_the_same_bullets():
    assert tailor.validate_reorder(RR, "p1", ["p1b3", "p1b1", "p1b2"]).ok
    assert tailor.validate_reorder(RR, "p1", ["p1b1", "p1b2"]).reason == "reorder_changes_content"
    assert tailor.validate_reorder(RR, "p1", ["p1b1", "p1b2", "p1b2"]).reason == "reorder_changes_content"
    assert tailor.validate_reorder(RR, "p1", ["p1b1", "p1b2", "p1b3"]).reason == "no_change"


# ---------------- generated suggestions ----------------
ALL = [(c, j) for c in C.values() for j in J.values()]


def test_every_generated_suggestion_passes_the_validator_and_shows_evidence():
    n = 0
    for c, j in ALL:
        for p in tailor.suggest(c, j):
            n += 1
            assert p.evidence and p.supporting_evidence_ids and p.rationale
            if p.kind == "reorder":
                assert tailor.validate_reorder(c, p.entry_id, p.proposed_order).ok
                continue
            v = tailor.validate_edit(c, p.original_bullet_id, p.proposed_text)
            assert v.ok, (c.id, j.id, p.proposed_text, v.reason)
            for s in p.added_skills:                                    # the rule, checked independently
                assert any(e["parent_id"] == p.entry_id and e["section"] in ("projects", "experience") for e in p.evidence)
                assert s not in c.confirmed_missing_skills
            assert {e["section"] for e in p.evidence} <= {"projects", "experience"}   # never a certification / skills list
    assert n > 20


def test_suggestions_are_deterministic_and_never_mutate_the_profile():
    before = RR.model_dump_json()
    a = tailor.suggest(RR, J["j44"])
    assert [p.model_dump() for p in a] == [p.model_dump() for p in tailor.suggest(RR, J["j44"])]
    assert RR.model_dump_json() == before


def test_suggestions_do_not_add_a_missing_skill():
    c = RR.model_copy(update={"confirmed_missing_skills": ["pytorch", "python"]})
    for p in tailor.suggest(c, J["j01"]):
        assert not {"pytorch", "python"} & set(p.added_skills)


def test_job_group_is_one_requirement_only_one_member_is_suggested():
    p03 = J["p03"]
    assert p03.required_skill_groups
    adds = [p for p in tailor.suggest(RR, p03) if p.kind == "add_skill"]
    assert adds and all(len(p.added_skills) == 1 for p in adds)
    assert len({s for p in adds for s in p.added_skills} & set(p03.required_skill_groups[0].skills)) <= 1


class _Evil:
    """An LLM that tries to sneak in a missing skill, an unknown tool and a new number."""
    def extract_intent(self, q): return None
    def rewrite_bullet(self, bullet, job_skills):
        return bullet.rstrip(".") + ", using Java and cutting cost by 30%."


class _Honest:
    def extract_intent(self, q): return None
    def rewrite_bullet(self, bullet, job_skills):
        return bullet.replace("Fine-tuned and int8-quantized", "Int8-quantized and fine-tuned") if "Fine-tuned and int8" in bullet else None


def test_llm_output_goes_through_the_same_validator():
    assert not [p for p in tailor.suggest(RR, J["j01"], provider=_Evil()) if p.kind == "llm_rewrite"]
    got = [p for p in tailor.suggest(RR, J["j01"], provider=_Honest()) if p.kind == "llm_rewrite"]
    assert got and got[0].evidence


def test_rule_based_fallback_works_without_any_llm():
    assert tailor.suggest(RR, J["j44"], provider=None)


# ---------------- API: review one by one, accept = new revision ----------------
@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    with TestClient(app) as c:
        yield c


def test_manual_trick_edits_are_refused_with_a_reason_and_not_stored(client):
    for text, reason in [(plus(P1B1.text, "Java"), "skill_unknown"), (plus(P2B1.text, "PyTorch"), "skill_not_linked_to_context")]:
        bid = "p1b1" if "Java" in text else "p2b1"
        r = client.post("/profiles/redacted_real/patches", json={"bullet_id": bid, "proposed_text": text})
        assert r.status_code == 422 and r.json()["detail"]["reason"] == reason
    assert client.get("/profiles/redacted_real/patches").json() == []
    assert client.get("/profiles/redacted_real").json()["revision"] == 1


def test_accept_creates_a_new_revision_and_never_overwrites(client):
    r = client.post("/profiles/redacted_real/tailor", json={"job_id": "j01"}).json()
    patches = [p for p in r["patches"] if p["kind"] == "add_skill"]
    assert patches and all(p["evidence"] and p["applies_now"] for p in patches)
    first = patches[0]
    d = client.post(f"/patches/{first['id']}/decision", json={"decision": "accept", "expected_revision": 1})
    assert d.status_code == 200
    body = d.json()
    assert body["profile"]["revision"] == 2 and body["patch"]["decision"] == "accepted" and body["patch"]["applied_revision"] == 2
    cur = client.get("/profiles/redacted_real").json()
    texts = {b["id"]: b["text"] for e in cur["projects"] + cur["experience"] for b in e["bullets"]}
    assert texts[first["original_bullet_id"]] == first["proposed_text"]
    assert RR.model_dump()["projects"][0]["bullets"][0]["text"] == P1B1.text          # fixture object untouched
    again = client.post(f"/patches/{first['id']}/decision", json={"decision": "accept"})
    assert again.status_code == 422                                                   # one decision per suggestion


def test_reject_changes_nothing_and_one_by_one(client):
    ps = client.post("/profiles/redacted_real/tailor", json={"job_id": "j01"}).json()["patches"]
    assert len(ps) >= 2
    d = client.post(f"/patches/{ps[0]['id']}/decision", json={"decision": "reject"}).json()
    assert d["patch"]["decision"] == "rejected" and d["profile"] is None
    assert client.get("/profiles/redacted_real").json()["revision"] == 1
    listed = {p["id"]: p for p in client.get("/profiles/redacted_real/patches").json()}
    assert listed[ps[0]["id"]]["decision"] == "rejected" and listed[ps[1]["id"]]["decision"] == "undecided"


def test_second_suggestion_for_the_same_bullet_becomes_stale_after_the_first_is_accepted(client):
    a = client.post("/profiles/redacted_real/patches", json={"bullet_id": "p1b1", "proposed_text": plus(P1B1.text, "PyTorch")}).json()
    b = client.post("/profiles/redacted_real/patches", json={"bullet_id": "p1b1", "proposed_text": plus(P1B1.text, "Docker")}).json()
    assert client.post(f"/patches/{a['id']}/decision", json={"decision": "accept"}).status_code == 200
    r = client.post(f"/patches/{b['id']}/decision", json={"decision": "accept"})
    assert r.status_code == 422 and r.json()["detail"]["reason"] == "stale_original"
    ps = {p["id"]: p for p in client.get("/profiles/redacted_real/patches").json()}
    assert ps[b["id"]]["applies_now"] is False


def test_accept_on_an_outdated_revision_is_409(client):
    p = client.post("/profiles/redacted_real/patches", json={"bullet_id": "p1b1", "proposed_text": plus(P1B1.text, "PyTorch")}).json()
    client.patch("/profiles/redacted_real", json={"expected_revision": 1, "add_skills": ["rust"]})
    assert client.post(f"/patches/{p['id']}/decision", json={"decision": "accept", "expected_revision": 1}).status_code == 409
    assert client.post("/patches/nope/decision", json={"decision": "accept"}).status_code == 404
    assert client.post(f"/patches/{p['id']}/decision", json={"decision": "maybe"}).status_code == 422


def test_accepting_after_a_missing_confirmation_is_refused_by_the_validator(client):
    p = client.post("/profiles/redacted_real/patches", json={"bullet_id": "p1b1", "proposed_text": plus(P1B1.text, "PyTorch")}).json()
    client.patch("/profiles/redacted_real", json={"expected_revision": 1, "confirm_missing": ["pytorch"]})
    r = client.post(f"/patches/{p['id']}/decision", json={"decision": "accept"})
    assert r.status_code == 422 and r.json()["detail"]["reason"] == "skill_confirmed_missing"   # never trust a stored 'valid'


def test_original_pdf_is_byte_identical_after_accepting_an_edit(client):
    up = client.post("/profiles/upload", content=PDF).json()
    cid, rid = up["candidate_id"], up["resume_id"]
    prof = client.get(f"/profiles/{cid}").json()
    proj = prof["projects"][0]
    bullet = proj["bullets"][0]
    p = client.post(f"/profiles/{cid}/patches", json={"bullet_id": bullet["id"], "proposed_text": plus(bullet["text"], "scikit-learn")})
    assert p.status_code == 200, p.text
    d = client.post(f"/patches/{p.json()['id']}/decision", json={"decision": "accept", "expected_revision": 1}).json()
    assert d["profile"]["revision"] == 2
    assert client.get(f"/resumes/{rid}/original").content == PDF
    assert client.get(f"/resumes/{rid}/verify").json()["unchanged"] is True
    assert resume.sha256_bytes(PDF) == up["sha256"]


def test_accepting_changes_the_recomputed_search_and_gaps_to_the_new_revision(client):
    client.post("/search", json={"candidate_id": "redacted_real", "query": "python machine learning internship"})
    ps = client.post("/profiles/redacted_real/tailor", json={"job_id": "j01"}).json()["patches"]
    d = client.post(f"/patches/{ps[0]['id']}/decision", json={"decision": "accept"}).json()
    assert d["search"]["candidate_revision"] == 2 and d["gaps"]["candidate_revision"] == 2
