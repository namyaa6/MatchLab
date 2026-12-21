"""Candidate-eligibility gates (pure functions). Extended into gates.py in Phase 1."""
from __future__ import annotations

from typing import Optional

from .models import EligibilityState


def degree_level_gate(job_levels: list[str], candidate_level: Optional[str]) -> tuple[EligibilityState, Optional[str]]:
    """A stated degree-level requirement must include the candidate's level.

    Job states none            -> eligible (shown as "not stated")
    Job states, candidate none -> needs_verification
    Candidate level not listed -> excluded (e.g. a B.Tech candidate vs MBA / Master's / PhD)
    """
    if not job_levels:
        return EligibilityState.eligible, None
    if candidate_level is None:
        return EligibilityState.needs_verification, "candidate_degree_level_missing"
    if candidate_level in job_levels:
        return EligibilityState.eligible, None
    return EligibilityState.excluded, "degree_level_mismatch"
