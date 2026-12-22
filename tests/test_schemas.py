"""Phase 0 smoke tests: fixtures, schemas, label scaffolding, DB init, health."""
import re

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app import config, db, fixtures
from app.main import app
from app.models import EligibilityState, FixtureType
from app.schemas import Candidate, Job, MatchRecord, RawPosting


def test_raw_postings_validate_and_are_unique():
    jobs = fixtures.load_raw_postings()
    assert len(jobs) == 54
    kinds = {t: sum(j.fixture_type == t for j in jobs) for t in ("public", "synthetic")}
    assert kinds == {"public": 22, "synthetic": 32}
    assert len({j.id for j in jobs}) == len(jobs)


def test_every_posting_has_expected_fields():
    expected = fixtures.load_expected_fields()
    assert {j.id for j in fixtures.load_raw_postings()} == set(expected)
    for exp in expected.values():
        Job(id="x", source_url="u", title="t", company="c", description="d",
            **{k: exp[k] for k in ("type", "location", "work_mode", "remote_region", "pay_status",
                                   "pay_min", "pay_max", "currency", "period", "required_skills",
                                   "preferred_skills", "other_requirements", "eligible_grad_years", "required_degree_levels",
                                   "required_skill_groups",
                                   "start_window", "duration_months", "verification_status",
                                   "published_at", "expires_at")})


def test_synthetic_is_never_labelled_public_and_public_is_real():
    for j in fixtures.load_raw_postings():
        if j.fixture_type == FixtureType.synthetic:
            assert "example.invalid" in j.source_url
            assert not j.verified_by_user
        else:
            assert j.fixture_type == FixtureType.public
            assert j.verified_by_user and j.retrieved_date and "example.invalid" not in j.source_url
            assert j.observed_status in {"open", "closed"}


def test_closed_public_records_are_kept_as_closed_cases():
    closed = {j.id for j in fixtures.load_raw_postings() if j.observed_status == "closed"}
    assert closed == {"p17", "p18", "p19", "p20", "p21", "p22"}
    exp = fixtures.load_expected_fields()
    for pid in closed:
        assert exp[pid]["verification_status"] in {"verified_closed", "expired"}
    open_ids = {j.id for j in fixtures.load_raw_postings() if j.observed_status == "open"}
    assert all(exp[i]["verification_status"] == "verified_active" for i in open_ids)


@pytest.mark.parametrize("patch", [
    {"source_url": "https://example.invalid/x"},          # fake url
    {"retrieved_date": None},                             # no date
    {"verified_by_user": False},                          # not verified by user
    {"retrieved_date": "15/12/2026"},                     # bad date format
])
def test_public_record_requires_real_url_date_and_user_verification(patch):
    base = dict(id="p1", fixture_type="public", source_url="https://real.example.com/job/1",
                retrieved_date="2026-12-01", verified_by_user=True, title_raw="t",
                company_raw="c", location_raw="l", text="x")
    RawPosting(**base)  # valid as-is
    with pytest.raises(ValidationError):
        RawPosting(**{**base, **patch})


def test_candidates_load_and_templates_are_ignored():
    cands = fixtures.load_candidates()
    ids = {c.id for c in cands}
    assert {"synth_a", "synth_b", "redacted_real"} <= ids
    assert all(isinstance(c, Candidate) for c in cands)
    assert all(c.grad_year is not None for c in cands if c.id.startswith("synth"))


def test_redacted_real_states_only_what_resume_states():
    c = next(c for c in fixtures.load_candidates() if c.id == "redacted_real")
    assert c.grad_year == 2028 and c.education[0].grad_year == 2028
    assert c.availability_from == "2027-01-01"
    assert c.degree_level == "bachelor"
    assert c.confirmed_missing_skills == []     # nothing confirmed by the user
    assert len(c.skills) == 30 and all(s.accepted_by_user for s in c.skills)
    assert {s.name for s in c.skills if s.source == "user"} == {"machine learning", "nlp", "llm"}   # user-confirmed additions
    assert {"python", "pytorch", "fastapi", "django"} <= {s.name for s in c.skills}
    assert len(c.experience) == 2 and len(c.projects) == 3
    ids = [b.id for e in c.experience + c.projects for b in e.bullets]
    assert len(ids) == len(set(ids)) == 12
    blob = c.model_dump_json().lower()
    assert "namya" not in blob and "http" not in blob and "@" not in blob
    # React / React Native / TypeScript removed from skills, evidence tags and matching text
    assert not re.search(r"react|typescript", blob)


def test_confirmed_missing_is_separate_from_skills():
    a = next(c for c in fixtures.load_candidates() if c.id == "synth_a")
    assert "aws" in a.confirmed_missing_skills
    assert "aws" not in {s.name for s in a.skills}


def test_queries_split_is_6_dev_4_heldout_and_candidates_exist():
    qs = fixtures.load_queries()
    assert len(qs) == 10
    assert sum(q["split"] == "dev" for q in qs) == 6
    assert sum(q["split"] == "heldout" for q in qs) == 4
    assert {q["candidate_id"] for q in qs} <= {"synth_a", "synth_b", "redacted_real"}


def test_fixtures_cover_required_regression_cases():
    covers = {c for j in fixtures.load_raw_postings() for c in j.covers}
    required = {"pay_in_perks", "undisclosed_pay", "unpaid", "unknown_currency", "range_straddles_min",
                "location_mismatch", "remote_geo_unknown", "fulltime_vs_internship", "alias_ml",
                "alias_react", "duplicate", "explicit_deadline", "closed_404", "http200_closure_text",
                "check_error", "official_match", "official_mismatch", "grad_year_mismatch",
                "grad_unstated", "few_requirements", "insufficient_info", "period_mismatch",
                "currency_mismatch", "availability_mismatch", "contract_type", "closed_text",
                "closed_redirect", "expired_deadline", "contradictory_sources",
                "near_duplicate_not_merged", "degree_level_mismatch",
                "taught_on_the_job_not_required"}
    assert required <= covers, required - covers


def test_build_script_never_overwrites_existing_label_files(tmp_path):
    """Uses a temp dir: the real label files are neither read nor written by this test."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_fixtures", config.REPO_ROOT / "scripts" / "build_fixtures.py")
    bf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bf)
    (tmp_path / "data/labels").mkdir(parents=True)
    rel, evi = tmp_path / "data/labels/relevance_to_fill.csv", tmp_path / "data/labels/expected_evidence_to_fill.csv"
    jobs = [{"id": "j01", "title_raw": "t", "company_raw": "c"}]
    qs = [{"id": "q01", "text": "x", "candidate_id": "synth_a"}]
    exp = {j: {"required_skills": ["python"], "required_skill_groups": []} for j in bf.EVIDENCE_JOBS}
    assert set(bf.write_label_templates(tmp_path, jobs, qs, exp)) == {rel.name, evi.name}   # created blank
    rel.write_text("sentinel-rel", encoding="utf-8"); evi.write_text("sentinel-evi", encoding="utf-8")
    assert bf.write_label_templates(tmp_path, jobs, qs, exp) == []                          # untouched
    assert rel.read_text(encoding="utf-8") == "sentinel-rel" and evi.read_text(encoding="utf-8") == "sentinel-evi"


def test_label_template_covers_every_query_and_job():
    rows = fixtures.relevance_rows()
    jobs = {j.id for j in fixtures.load_raw_postings()}
    queries = {q["id"] for q in fixtures.load_queries()}
    assert {(r["query_id"], r["job_id"]) for r in rows} == {(q, j) for q in queries for j in jobs}
    allowed = {e.value for e in EligibilityState}
    bad = sum(r["relevance"] not in {"", "0", "1", "2", "3"} or r["expected_eligibility"] not in allowed | {""}
              for r in rows)
    assert bad == 0, f"{bad} rows have values outside the allowed vocabulary"


def test_expected_evidence_file_is_redacted_real_only_and_references_known_jobs():
    rows = fixtures.evidence_rows()
    assert {r["candidate_id"] for r in rows} == {"redacted_real"}
    assert len({r["job_id"] for r in rows}) >= 10
    jobs = {j.id for j in fixtures.load_raw_postings()}
    assert {r["job_id"] for r in rows} <= jobs


def test_config_policy_constants():
    assert config.FEW_REQUIREMENTS_FIT_CAP == 0.79 < config.FIT_LABEL_THRESHOLDS["Strong"]
    assert config.RANKING_MIN_ELIGIBLE == 10
    assert abs(config.FIT_WEIGHT - 0.7) < 1e-9


def test_match_record_allows_insufficient_information_with_null_score():
    r = MatchRecord(id="m", candidate_id="c", candidate_revision=1, job_id="j", job_revision=1,
                    intent_hash="h", matcher_version="0", fit_label="Insufficient information",
                    eligibility_state="eligible", computed_at="2026-12-15T00:00:00Z")
    assert r.score is None and r.fit is None


def test_db_init_is_idempotent(tmp_path):
    p = tmp_path / "t.db"
    first = db.init_db(p)
    second = db.init_db(p)
    assert first == second
    assert {"jobs", "candidates", "evidence", "match_records", "resumes", "patches"} <= set(first)


def test_health_works_without_any_env(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "h.db")
    with TestClient(app) as c:
        r = c.get("/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_no_contact_details_in_fixtures():
    import json
    from pathlib import Path
    # Public postings are excluded: their real URLs contain long numeric ids, not contact details.
    paths = list((config.FIXTURES_DIR / "candidates").glob("*.json")) + [config.FIXTURES_DIR / "jobs_synthetic.json"]
    blob = "".join(p.read_text(encoding="utf-8") for p in paths)
    assert not re.search(r"[\w.+-]+@[\w-]+\.[\w.]+", blob)
    assert not re.search(r"\+?\d[\d\s-]{9,}\d", blob)


# ---------- degree-level gate (M1 eligibility) ----------
from app.eligibility import degree_level_gate  # noqa: E402


def _btech():
    return next(c for c in fixtures.load_candidates() if c.id == "redacted_real")


@pytest.mark.parametrize("job_id", ["p04", "p11", "p16"])   # MBA; MS or PhD; Master's or PhD
def test_degree_level_requirements_exclude_btech_candidate(job_id):
    c = _btech()
    levels = fixtures.load_expected_fields()[job_id]["required_degree_levels"]
    assert levels and "bachelor" not in levels
    state, reason = degree_level_gate(levels, c.degree_level)
    assert state == EligibilityState.excluded and reason == "degree_level_mismatch"


@pytest.mark.parametrize("job_id", ["p01", "p02", "p03", "p09", "p12"])  # bachelor allowed or unstated
def test_degree_level_gate_keeps_bachelor_friendly_jobs(job_id):
    levels = fixtures.load_expected_fields()[job_id]["required_degree_levels"]
    state, _ = degree_level_gate(levels, "bachelor")
    assert state == EligibilityState.eligible


def test_degree_level_unstated_is_eligible_and_missing_candidate_level_needs_verification():
    assert degree_level_gate([], "bachelor")[0] == EligibilityState.eligible
    assert degree_level_gate([], None)[0] == EligibilityState.eligible
    assert degree_level_gate(["master", "phd"], None) == (
        EligibilityState.needs_verification, "candidate_degree_level_missing")


def test_every_degree_excluded_job_is_flagged_in_fixtures():
    """Any fixture job whose stated levels omit bachelor must be excluded for every bachelor candidate."""
    exp = fixtures.load_expected_fields()
    flagged = {i for i, e in exp.items() if e["required_degree_levels"] and "bachelor" not in e["required_degree_levels"]}
    assert flagged == {"p04", "p11", "p16"}
    for c in fixtures.load_candidates():
        if c.degree_level == "bachelor":
            for i in flagged:
                assert degree_level_gate(exp[i]["required_degree_levels"], c.degree_level)[0] == EligibilityState.excluded
