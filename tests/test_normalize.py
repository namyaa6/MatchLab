"""M2 normalization tests. Expected values come from data/labels/expected_fields.json (authored from the
posting text) plus explicit per-case assertions that do not depend on that file."""
import pytest

from app import fixtures
from app.models import JobType, PayStatus, VerificationStatus
from app.services.normalize import load_vocab, normalize_all, normalize_posting

RAWS = fixtures.load_raw_postings()
JOBS, MERGED = normalize_all(RAWS)
J = {j.id: j for j in JOBS}
EXP = fixtures.load_expected_fields()
FIELDS = ["type", "location", "work_mode", "remote_region", "pay_status", "pay_min", "pay_max", "currency",
          "period", "required_skills", "required_skill_groups", "preferred_skills", "eligible_grad_years",
          "required_degree_levels", "start_window", "duration_months", "expires_at", "published_at",
          "verification_status", "contradictions"]


def _val(job, f):
    v = getattr(job, f)
    if f == "required_skill_groups":
        return sorted(sorted(g.skills) for g in v)
    if f in ("required_skills", "preferred_skills"):
        return sorted(v)
    return v.value if hasattr(v, "value") else v


def _exp(jid, f):
    v = EXP[jid].get(f, [] if f == "contradictions" else None)
    if f == "required_skill_groups":
        return sorted(sorted(g["skills"]) for g in v)
    if f in ("required_skills", "preferred_skills"):
        return sorted(v)
    return v


@pytest.mark.parametrize("field", FIELDS)
def test_field_matches_expected_for_every_unique_job(field):
    wrong = [(j.id, _val(j, field), _exp(j.id, field)) for j in JOBS if _val(j, field) != _exp(j.id, field)]
    assert not wrong, wrong


# ---- pay ----
def test_pay_in_perks_is_extracted_with_currency_and_period():
    j = J["j02"]
    assert (j.pay_status, j.pay_min, j.pay_max, j.currency, j.period) == (PayStatus.paid, 20000, 20000, "INR", "month")


def test_undisclosed_pay_stays_unknown_and_nothing_is_invented():
    for jid in ("j53", "p01", "p02", "p16"):
        j = J[jid]
        assert j.pay_status == PayStatus.unknown
        assert (j.pay_min, j.pay_max, j.currency, j.period) == (None, None, None, None)


def test_unpaid():
    assert J["j04"].pay_status == PayStatus.unpaid and J["j04"].pay_min is None


def test_unknown_currency_is_not_guessed():
    j = J["j05"]
    assert j.pay_min == 20000 and j.currency is None and j.period == "month"


def test_ranges_and_lpa_and_hourly_usd():
    assert (J["j06"].pay_min, J["j06"].pay_max) == (15000, 30000)
    assert (J["j10"].pay_min, J["j10"].pay_max, J["j10"].period) == (2000000, 3000000, "year")
    assert (J["p14"].pay_min, J["p14"].currency, J["p14"].period) == (20, "USD", "hour")


def test_competitive_stipend_is_paid_without_amount():
    for jid in ("p05", "p06"):
        assert J[jid].pay_status == PayStatus.paid and J[jid].pay_min is None


def test_bare_numbers_are_not_pay():
    assert J["p03"].pay_min is None          # "CGPA 8 and above", "2027 graduates"
    assert J["p22"].pay_status == PayStatus.unknown


# ---- aliases and skills ----
def test_aliases_ml_and_react():
    assert "machine learning" in J["j02"].required_skills and "ml" not in J["j02"].required_skills
    assert "react" in J["j08"].required_skills            # React.js
    assert "machine learning" in J["j17"].required_skills


def test_ml_inside_ai_slash_ml_is_not_extracted():
    assert "machine learning" not in J["p08"].required_skills
    assert "machine learning" not in J["p06"].required_skills


def test_skills_taught_on_the_job_are_not_requirements():
    j = J["p15"]
    assert j.required_skills == [] and j.required_skill_groups == [] and j.preferred_skills == []


def test_a_skill_is_never_both_required_and_preferred():
    for j in JOBS:
        assert not set(j.required_skills) & set(j.preferred_skills)


# ---- any-one-of groups are structured ----
@pytest.mark.parametrize("jid,group", [
    ("p03", {"java", "c", "c++", "scala", "python"}),
    ("p05", {"python", "go", "java", "javascript"}),
    ("p06", {"prompting", "fine-tuning", "retrieval", "agents", "evaluation"}),
    ("p11", {"python", "r"}),
    ("p16", {"c++", "java"}),
    ("p02", {"llm", "chatbots", "agents"}),
])
def test_any_of_lists_become_structured_groups(jid, group):
    gs = [g for g in J[jid].required_skill_groups]
    assert any(set(g.skills) == group and g.kind == "any_of" and g.min_required == 1 for g in gs)
    members = {s for g in gs for s in g.skills}
    assert not members & set(J[jid].required_skills)       # group members are not also mandatory singles


def test_p03_has_only_a_group_and_that_counts_as_a_requirement():
    j = J["p03"]
    assert j.required_skills == [] and len(j.required_skill_groups) == 1


# ---- location, work mode, region ----
def test_remote_regions_and_modes():
    assert (J["j01"].work_mode, J["j01"].remote_region) == ("remote", "India")
    assert (J["j08"].work_mode, J["j08"].remote_region) == ("remote", None)      # region not stated
    assert J["p14"].remote_region == "United States" and J["p18"].remote_region == "US and Canada"
    assert (J["j07"].work_mode, J["j07"].location) == ("onsite", "Gurugram")     # "no remote option" is not remote
    assert (J["p03"].work_mode, J["p03"].location) == ("onsite", "Bengaluru")    # Bangalore -> Bengaluru


def test_contradictory_sources_are_flagged_not_resolved():
    j = J["p10"]
    assert j.work_mode is None and j.contradictions == ["work_mode"] and j.location == "Bengaluru"


# ---- type, dates, eligibility ----
def test_job_types():
    assert J["j10"].type == JobType.full_time and J["j39"].type == JobType.contract
    assert J["p06"].type == JobType.internship        # "Full-time onsite" in an Intern posting


def test_grad_years_stated_and_unstated():
    assert J["j01"].eligible_grad_years == [2026, 2027]
    assert J["j18"].eligible_grad_years == [2025] and J["p09"].eligible_grad_years == [2023, 2024, 2025]
    assert J["j02"].eligible_grad_years == []          # "Final-year students" names no year


def test_degree_levels_from_text():
    assert J["p04"].required_degree_levels == ["mba"]
    assert J["p11"].required_degree_levels == ["master", "phd"] and J["p16"].required_degree_levels == ["master", "phd"]
    assert J["p03"].required_degree_levels == ["bachelor", "master"] and J["p02"].required_degree_levels == ["bachelor"]
    assert J["p01"].required_degree_levels == [] and J["p07"].required_degree_levels == []


def test_dates():
    assert (J["j34"].start_window, J["p03"].start_window, J["p03"].duration_months) == ("2026-12", "2027-01", 5)
    assert J["p14"].start_window == "2027-06" and J["p14"].duration_months is None
    assert J["j12"].expires_at == "2026-11-30" and J["p22"].expires_at == "2026-12-06"
    assert J["j16"].published_at == "2026-12-10"
    assert J["j01"].duration_months == 3


# ---- minimal fixture-driven status (full freshness is Phase 3) ----
@pytest.mark.parametrize("jid,status", [
    ("j12", VerificationStatus.expired), ("j14", VerificationStatus.verified_closed),
    ("j15", VerificationStatus.check_error), ("p17", VerificationStatus.verified_closed),
    ("p19", VerificationStatus.verified_closed), ("p22", VerificationStatus.expired),
    ("j01", VerificationStatus.verified_active), ("j41", VerificationStatus.unknown),
])
def test_status_is_only_active_with_affirmative_evidence(jid, status):
    assert J[jid].verification_status == status


def test_http_200_alone_is_not_active():
    raw = next(r for r in RAWS if r.id == "j01").model_copy(deep=True)
    raw.freshness_fixture.source.page_text = "Welcome to our careers site."
    assert normalize_posting(raw).verification_status == VerificationStatus.unknown


# ---- dedup ----
def test_duplicate_merged_conservatively_and_counted_once():
    assert MERGED == {"j11": "j01"}
    assert J["j01"].duplicate_ids == ["j11"] and "j11" not in J
    assert len(JOBS) == len(RAWS) - 1


def test_same_role_in_different_region_is_not_merged():
    assert "p08" in J and "p13" in J and J["p08"].remote_region != J["p13"].remote_region


def test_pay_conflict_prevents_merge():
    a = next(r for r in RAWS if r.id == "j01")
    b = next(r for r in RAWS if r.id == "j11").model_copy(update={"text": "Stipend INR 10,000 per month. Skills: Python."})
    jobs, merged = normalize_all([a, b])
    assert merged == {} and len(jobs) == 2


def test_vocabulary_is_deterministic_and_unknown_words_are_ignored():
    v = load_vocab()
    assert [m.targets for m in v.find("We love cooking and Python.")] == [("python",)]


# ---- ingest persistence ----
def test_ingest_is_idempotent_and_bumps_revision_only_on_change(tmp_path):
    from app import db, ingest
    p = tmp_path / "m.db"
    jobs, _ = ingest.load_jobs()
    assert ingest.persist(jobs, p) == {"new": 53, "changed": 0, "unchanged": 0}
    assert ingest.persist(jobs, p) == {"new": 0, "changed": 0, "unchanged": 53}
    edited = [j.model_copy(update={"pay_min": 99999.0}) if j.id == "j01" else j for j in jobs]
    assert ingest.persist(edited, p) == {"new": 0, "changed": 1, "unchanged": 52}
    with db.connect(p) as c:
        assert [r["revision"] for r in c.execute("SELECT revision FROM jobs WHERE id='j01' ORDER BY revision")] == [1, 2]
