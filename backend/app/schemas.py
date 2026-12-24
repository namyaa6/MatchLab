"""Pydantic data contracts (spec section 5 + plan clarifications)."""
from __future__ import annotations

import re
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import (DEGREE_LEVELS, EligibilityState, FitLabel, FixtureType, JobType, PayStatus,
                     RequirementState, VerificationStatus)

_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class Base(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------- raw input (fixtures) ----------
class FetchResult(Base):
    http_status: Optional[int] = None
    error: Optional[str] = None
    page_text: str = ""


class FreshnessFixture(Base):
    source: FetchResult
    official: Optional[FetchResult] = None
    checked_at: str
    curated: bool = False                     # True = verified manually, not fetched by the checker


class RawPosting(Base):
    id: str
    fixture_type: FixtureType
    source_kind: str = "company"            # company | aggregator
    source_url: str
    retrieved_date: Optional[str] = None
    verified_by_user: bool = False
    official_url: Optional[str] = None
    title_raw: str
    company_raw: str
    location_raw: str
    text: str
    freshness_fixture: Optional[FreshnessFixture] = None
    covers: list[str] = Field(default_factory=list)   # regression cases this record exercises
    excerpt_type: Optional[str] = None        # e.g. "condensed from the official page, not word for word"
    observed_status: Optional[str] = None     # open | closed, as recorded on retrieved_date

    @model_validator(mode="after")
    def _public_needs_proof(self) -> "RawPosting":
        if self.fixture_type == FixtureType.public:
            if not (self.source_url.startswith("http") and "example.invalid" not in self.source_url):
                raise ValueError("public record needs a real source_url")
            if not (self.retrieved_date and _DATE.match(self.retrieved_date)):
                raise ValueError("public record needs retrieved_date YYYY-MM-DD")
            if not self.verified_by_user:
                raise ValueError("public record needs verified_by_user=true")
        return self


# ---------- normalized job ----------
class FieldProvenance(Base):
    source_span: Optional[str] = None   # excerpt of the raw text the value came from
    method: str = "rule"                # rule | llm | fixture | unknown


class SkillGroup(Base):
    """Structured "any one of" requirement, e.g. Java, C/C++, Scala or Python."""
    kind: str = "any_of"
    skills: list[str]
    min_required: int = 1

    @model_validator(mode="after")
    def _ok(self) -> "SkillGroup":
        if self.kind != "any_of" or len(set(self.skills)) < 2 or not 1 <= self.min_required <= len(self.skills):
            raise ValueError("any_of group needs >=2 distinct skills and a valid min_required")
        return self


class Job(Base):
    id: str
    revision: int = 1
    fixture_type: FixtureType = FixtureType.synthetic
    source_url: str
    official_url: Optional[str] = None
    title: str
    company: str
    description: str
    type: JobType = JobType.unknown
    location: Optional[str] = None
    work_mode: Optional[str] = None           # remote | onsite | hybrid
    remote_region: Optional[str] = None       # None = unknown
    pay_status: PayStatus = PayStatus.unknown
    pay_min: Optional[float] = None
    pay_max: Optional[float] = None
    currency: Optional[str] = None
    period: Optional[str] = None              # month | week | year | hour
    required_skills: list[str] = Field(default_factory=list)          # individually mandatory
    required_skill_groups: list[SkillGroup] = Field(default_factory=list)  # each group counts as ONE requirement
    preferred_skills: list[str] = Field(default_factory=list)
    other_requirements: list[str] = Field(default_factory=list)
    eligible_grad_years: list[int] = Field(default_factory=list)   # empty = not stated
    required_degree_levels: list[str] = Field(default_factory=list)  # subset of DEGREE_LEVELS; empty = not stated
    start_window: Optional[str] = None        # YYYY-MM
    duration_months: Optional[int] = None
    published_at: Optional[str] = None
    expires_at: Optional[str] = None
    verification_status: VerificationStatus = VerificationStatus.unknown
    checked_at: Optional[str] = None
    check_stale: bool = False                 # last check older than the TTL
    freshness_reason: Optional[str] = None
    official_link_status: str = "none"        # none | unchecked | unconfirmed | confirmed | mismatch
    apply_url: Optional[str] = None           # official_url only when confirmed to be the same role
    duplicate_ids: list[str] = Field(default_factory=list)   # raw ids merged into this record
    contradictions: list[str] = Field(default_factory=list)  # fields where sources disagree
    provenance: dict[str, FieldProvenance] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _levels_valid(self) -> "Job":
        bad = set(self.required_degree_levels) - DEGREE_LEVELS
        if bad:
            raise ValueError(f"unknown degree levels {bad}")
        return self


# ---------- candidate ----------
class Bullet(Base):
    id: str
    text: str
    bold: list[str] = Field(default_factory=list)   # phrases that were bold in the uploaded resume (formatting only; never evidence)


class Entry(Base):
    id: str                                   # project / role id; Evidence.parent_id refers to it
    title: str
    org: Optional[str] = None
    section: str                              # projects | experience
    dates: Optional[str] = None
    skills_used: list[str] = Field(default_factory=list)   # only if the resume states them
    bullets: list[Bullet] = Field(default_factory=list)


class Education(Base):
    degree: str
    institution: str
    grad_year: Optional[int] = None


class CandidateSkill(Base):
    name: str
    source: str = "resume"                    # resume | user
    accepted_by_user: bool = False


class SkillCategory(Base):
    name: str                                 # category label as the resume wrote it, e.g. "Languages"
    skills: list[str] = Field(default_factory=list)


class Candidate(Base):
    id: str
    revision: int = 1
    fixture_type: FixtureType = FixtureType.synthetic
    resume_id: Optional[str] = None
    grad_year: Optional[int] = None
    location: Optional[str] = None
    tagline: Optional[str] = None             # the user's own tagline wording, if the profile carries one (used as the middle part of a tailored tagline)
    summary: Optional[str] = None             # the resume's own Summary text (carried verbatim into drafts, never generated)
    skill_categories: list[SkillCategory] = Field(default_factory=list)   # the resume's skill categories, if it had them
    section_order: list[str] = Field(default_factory=list)   # the resume's own section order, if uploaded (drafts follow it)
    degree_level: Optional[str] = None        # level being pursued/held: bachelor | master | mba | phd
    availability_from: Optional[str] = None   # YYYY-MM or YYYY-MM-DD
    education: list[Education] = Field(default_factory=list)
    skills: list[CandidateSkill] = Field(default_factory=list)
    confirmed_missing_skills: list[str] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    projects: list[Entry] = Field(default_factory=list)
    experience: list[Entry] = Field(default_factory=list)

    @model_validator(mode="after")
    def _level_valid(self) -> "Candidate":
        if self.degree_level is not None and self.degree_level not in DEGREE_LEVELS:
            raise ValueError(f"unknown degree level {self.degree_level}")
        if self.availability_from and not re.match(r"^\d{4}-\d{2}(-\d{2})?$", self.availability_from):
            raise ValueError("availability_from must be YYYY-MM or YYYY-MM-DD")
        return self


class Evidence(Base):
    id: str
    candidate_id: str
    revision: int
    section: str                              # skills | projects | experience | certifications
    parent_id: Optional[str] = None           # project/role entry id
    bullet_id: Optional[str] = None
    start: Optional[int] = None
    end: Optional[int] = None
    page: Optional[int] = None
    text: str
    skill_tags: list[str] = Field(default_factory=list)
    accepted_by_user: bool = False


# ---------- intent & matching ----------
class Constraint(Base):
    key: str                                  # role_type | location | remote | pay | min_pay | availability
    value: Any = None
    hard: bool = True
    confirmed_by_user: bool = False
    source: Optional[str] = None              # 'profile' = suggested from saved search preferences


class Intent(Base):
    id: str
    query: str
    hard_constraints: list[Constraint] = Field(default_factory=list)
    soft_preferences: list[Constraint] = Field(default_factory=list)
    canonical_hash: str
    notes: list[str] = Field(default_factory=list)   # plain-words remarks about the text (e.g. conflicting words); never affects ranking


class RequirementMatch(Base):
    requirement_id: str
    category: str                             # required | preferred
    state: RequirementState
    evidence_ids: list[str] = Field(default_factory=list)
    snippets: list[str] = Field(default_factory=list)       # text of the cited evidence
    group_members: list[str] = Field(default_factory=list)  # any-of group: all members; the group is ONE requirement
    still_supported_by: list[str] = Field(default_factory=list)   # skill listed but NOT accepted, yet shown supported by these projects/roles
    matched_via: Optional[str] = None       # member chosen for a group, or the related skill behind a 'partial'
    explanation: str = ""


class MatchRecord(Base):
    id: str
    candidate_id: str
    candidate_revision: int
    job_id: str
    job_revision: int
    intent_hash: str
    matcher_version: str
    component_scores: dict[str, Optional[float]] = Field(default_factory=dict)
    fit: Optional[float] = None               # 0-1, evidence-only; None => insufficient information
    rrf_norm: Optional[float] = None
    score: Optional[float] = None             # final_score = 0.7*fit + 0.3*rrf_norm
    fit_label: FitLabel
    limited_requirement_info: bool = False
    unknown_coverage: Optional[float] = None
    eligibility_state: EligibilityState
    exclusion_reasons: list[str] = Field(default_factory=list)
    requirement_matches: list[RequirementMatch] = Field(default_factory=list)
    computed_at: str


class ResumePatch(Base):
    id: str
    resume_id: str
    original_bullet_id: str
    original_text: str
    proposed_text: str
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    validation_state: str = "pending"         # pending | valid | rejected_<reason>
    decision: str = "undecided"               # undecided | accepted | rejected
    # M11 additions (all optional so older records stay valid)
    kind: str = "add_skill"                   # add_skill | alias_term | reorder
    candidate_id: Optional[str] = None
    candidate_revision: Optional[int] = None  # profile revision the suggestion was made against
    job_id: Optional[str] = None
    entry_id: Optional[str] = None            # project / role the bullet belongs to (= evidence parent_id)
    added_skills: list[str] = Field(default_factory=list)
    evidence: list[dict] = Field(default_factory=list)   # {id, section, parent_id, text}: what the edit relies on
    original_order: list[str] = Field(default_factory=list)   # reorder only: bullet ids before / after
    proposed_order: list[str] = Field(default_factory=list)
    rationale: str = ""
    applied_revision: Optional[int] = None    # profile revision created when accepted


class EvalCase(Base):
    id: str
    fixture_type: FixtureType
    query: str
    candidate_id: str
    split: str                                # dev | heldout
    expected_eligibility: dict[str, EligibilityState] = Field(default_factory=dict)  # from the label file
    relevance_labels: dict[str, int] = Field(default_factory=dict)                   # from the label file
    expected_fields: dict[str, Any] = Field(default_factory=dict)
    expected_requirement_states: dict[str, str] = Field(default_factory=dict)
