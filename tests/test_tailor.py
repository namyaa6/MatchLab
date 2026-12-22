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
