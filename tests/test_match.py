"""M4: evidence states, any-of groups as one requirement, evidence-only fit. Offline."""
import pytest

from app import config, fixtures
from app.models import FitLabel, RequirementState as RS
from app.schemas import SkillGroup
from app.services import gates
from app.services.intent import parse_intent
from app.services.match import (EvidenceIndex, build_evidence, build_record, explain, load_related, match_group,
                                match_skill, matcher_version, requirements)
from app.services.normalize import load_vocab
from app.services.search import load_jobs

V = load_vocab()
JOBS = {j.id: j for j in load_jobs()}
C = {c.id: c for c in fixtures.load_candidates()}
INTENT = parse_intent("python internship")
ST = {"projects", "experience"}


def idx_of(cid="redacted_real", **upd):
    c = C[cid].model_copy(update=upd)
    return c, EvidenceIndex(build_evidence(c))


def state(skill, cid="redacted_real", **upd):
    c, idx = idx_of(cid, **upd)
    return match_skill(skill, idx, {s for s in c.confirmed_missing_skills}, "required", V)


def record(job, cid="redacted_real", rrf=0.5, **upd):
    c, idx = idx_of(cid, **upd)
    g = gates.evaluate(job, c, INTENT)
    return build_record(job, c, idx, INTENT, g, rrf), idx


# ---------------- evidence ----------------
def test_evidence_is_built_from_the_profile_with_stable_ids_and_provenance():
    c = C["redacted_real"]
    ev = build_evidence(c)
    assert len({e.id for e in ev}) == len(ev) and all(e.candidate_id == c.id and e.revision == c.revision for e in ev)
    bullet = next(e for e in ev if e.bullet_id == "p2b1")
    assert bullet.parent_id == "p2" and bullet.section == "projects" and "bm25" in bullet.skill_tags
    assert "Skills list: python" in next(e for e in ev if e.id.endswith("skill:python")).text


def test_removed_skills_leave_no_evidence_tags():
    tags = {t for e in build_evidence(C["redacted_real"]) for t in e.skill_tags}
    assert not tags & {"react", "typescript", "react native"}


# ---------------- the four states ----------------
def test_supported_when_explicitly_mentioned_in_a_project_or_experience():
    m = state("python")
    assert m.state == RS.supported and m.evidence_ids and m.snippets
    c, idx = idx_of()
    assert any(idx.by_id[i].section in ST for i in m.evidence_ids)
    assert state("retrieval").state == RS.supported       # "...NLP retrieval pipeline..." in experience e1


def test_partial_only_via_the_documented_related_list():
    m = state("tensorflow")                               # related_skills: tensorflow <- pytorch
    assert m.state == RS.partial and m.matched_via == "pytorch" and "related_skills.json" in m.explanation
    assert "pytorch" in load_related()[1]["tensorflow"]
    assert state("aws").state == RS.unknown               # no related evidence, not confirmed missing


def test_a_related_skill_never_makes_a_skill_supported():
    c, idx = idx_of(skills=[s for s in C["redacted_real"].skills if s.name != "sql"])
    m = match_skill("sql", idx, set(), "required", V)     # postgresql (project) is related to sql
    assert m.state == RS.partial and m.matched_via == "postgresql"


def test_unknown_is_not_missing_and_missing_requires_user_confirmation():
    assert state("spark").state == RS.unknown
    assert state("aws", cid="synth_a").state == RS.missing              # synth_a confirmed it lacks aws
    assert state("aws", cid="redacted_real").state == RS.unknown        # redacted_real never confirmed
    assert state("aws", cid="redacted_real", confirmed_missing_skills=["aws"]).state == RS.missing


def test_skills_list_only_counts_when_the_user_accepted_it():
    only_listed = [s for s in C["redacted_real"].skills if s.name == "numpy"]
    acc = state("numpy", skills=only_listed)
    assert acc.state == RS.supported and "self-declared" in acc.explanation
    unacc = state("numpy", skills=[s.model_copy(update={"accepted_by_user": False}) for s in only_listed])
    assert unacc.state == RS.unknown and "not accepted" in unacc.explanation


def test_embeddings_play_no_part_in_matching():
    import app.services.match as m
    assert "embed" not in open(m.__file__, encoding="utf-8").read().lower().replace("embeddings", "")


# ---------------- any-of groups ----------------
def test_any_of_group_is_one_requirement_and_best_member_decides():
    c, idx = idx_of()
    g = SkillGroup(skills=["java", "c", "c++", "scala", "python"])
    m = match_group(g, idx, set(), V)
    assert m.state == RS.supported and m.matched_via in {"c++", "python"} and len(m.group_members) == 5
    assert m.evidence_ids and m.requirement_id == "any_of:c|c++|java|python|scala"


def test_group_states_for_missing_and_unknown_members():
    c, idx = idx_of()
    g = SkillGroup(skills=["c++", "java"])
    assert match_group(g, idx, {"java"}, V).state == RS.supported                  # c++ evidenced beats a confirmed lack of java
    g2 = SkillGroup(skills=["go", "scala"])
    assert match_group(g2, idx, {"go", "scala"}, V).state == RS.missing              # every member confirmed missing
    assert match_group(g2, idx, {"go"}, V).state == RS.unknown                       # only one confirmed, other unknown


def test_p03_counts_its_group_as_a_single_requirement():
    rec, _ = record(JOBS["p03"])
    assert len(rec.requirement_matches) == 1 and rec.requirement_matches[0].state == RS.supported
    assert rec.component_scores["required"] == 1.0 and rec.limited_requirement_info   # 1 requirement < 3


def test_a_group_plus_two_singles_is_three_requirements_not_five():
    job = JOBS["p05"]            # 7 singles + 1 group
    rms = requirements(job, EvidenceIndex(build_evidence(C["redacted_real"])), set(), V)
    assert len([m for m in rms if m.category == "required"]) == len(job.required_skills) + 1


# ---------------- fit ----------------
def test_insufficient_information_has_no_score_or_fit():
    rec, _ = record(JOBS["p14"])
    assert rec.fit is None and rec.score is None and rec.fit_label == FitLabel.insufficient
    assert explain(rec)[0].startswith("Insufficient information")


def test_fewer_than_three_requirements_cap_fit_at_079_before_label_and_ranking():
    rec, _ = record(JOBS["j20"])                       # requires only python; candidate has it
    assert rec.component_scores["fit_uncapped"] > 0.79
    assert rec.fit == config.FEW_REQUIREMENTS_FIT_CAP == 0.79
    assert rec.fit_label == FitLabel.good and rec.limited_requirement_info
    assert rec.score == pytest.approx(0.7 * 0.79 + 0.3 * 0.5, abs=1e-5)


def test_three_supported_requirements_can_be_strong():
    job = JOBS["j01"].model_copy(update={"required_skills": ["python", "pytorch", "fastapi"],
                                         "required_skill_groups": [], "preferred_skills": []})
    rec, _ = record(job)
    assert rec.fit_label == FitLabel.strong and not rec.limited_requirement_info and rec.fit >= 0.8


def test_weights_renormalise_when_components_do_not_apply_and_fit_is_their_weighted_mean():
    job = JOBS["j01"].model_copy(update={"required_skills": ["python", "pytorch", "spark"],
                                         "required_skill_groups": [], "preferred_skills": []})
    rec, _ = record(job)
    c = rec.component_scores
    assert c["preferred"] is None and "w_preferred" not in c
    ws = {k: v for k, v in c.items() if k.startswith("w_")}
    assert sum(ws.values()) == pytest.approx(1.0, abs=1e-5)
    manual = sum(c[k.removeprefix("w_")] * v for k, v in ws.items())
    assert rec.fit == pytest.approx(manual, abs=1e-4) and c["required"] == pytest.approx(2 / 3, abs=1e-5)


def test_unknown_coverage_is_reported_and_unknown_earns_no_credit():
    job = JOBS["j01"].model_copy(update={"required_skills": ["python", "spark"], "required_skill_groups": [],
                                         "preferred_skills": []})
    rec, _ = record(job)
    assert rec.unknown_coverage == 0.5 and rec.component_scores["required"] == 0.5


def test_partial_earns_half_credit():
    job = JOBS["j01"].model_copy(update={"required_skills": ["tensorflow", "python", "pytorch"],
                                         "required_skill_groups": [], "preferred_skills": []})
    rec, _ = record(job)
    assert [m.state for m in rec.requirement_matches] == [RS.partial, RS.supported, RS.supported]
    assert rec.component_scores["required"] == pytest.approx((0.5 + 1 + 1) / 3, abs=1e-5)


# ---------------- reproducibility and explanations ----------------
def test_records_are_reproducible_and_keyed_by_versions():
    a, _ = record(JOBS["j01"])
    b, _ = record(JOBS["j01"])
    assert a == b and a.matcher_version == matcher_version() and a.intent_hash == INTENT.canonical_hash
    other, _ = record(JOBS["j01"], cid="synth_a")
    assert other.id != a.id


def test_explanation_is_derived_from_stored_components_and_cites_real_evidence():
    rec, idx = record(JOBS["j01"])
    lines = explain(rec)
    assert f"{rec.fit:.2f}" in lines[0] and f"{rec.component_scores['required']:.2f}" in lines[0]
    assert f"{rec.score:.2f}" in " ".join(lines)
    for m in rec.requirement_matches:
        assert len(m.evidence_ids) == len(m.snippets)
        for eid, snip in zip(m.evidence_ids, m.snippets):
            assert idx.by_id[eid].text == snip
    assert not any("probab" in l.lower() or "hire" in l.lower() for l in lines)
