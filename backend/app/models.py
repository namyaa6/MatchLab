"""Shared enums and small constants (no I/O)."""
from __future__ import annotations

from enum import Enum


DEGREE_LEVELS = frozenset({"bachelor", "master", "mba", "phd"})


class FixtureType(str, Enum):
    synthetic = "synthetic"
    public = "public"                  # real URL + retrieved date, verified by the user
    redacted_real = "redacted_real"    # user's own redacted resume


class JobType(str, Enum):
    internship = "internship"
    full_time = "full_time"
    contract = "contract"
    unknown = "unknown"


class PayStatus(str, Enum):
    paid = "paid"
    unpaid = "unpaid"
    unknown = "unknown"


class VerificationStatus(str, Enum):
    verified_active = "verified_active"
    verified_closed = "verified_closed"
    expired = "expired"
    unknown = "unknown"
    check_error = "check_error"


class RequirementState(str, Enum):
    supported = "supported"
    partial = "partial"
    unknown = "unknown"     # no evidence
    missing = "missing"     # ONLY when the user confirmed lacking the skill


class EligibilityState(str, Enum):
    eligible = "eligible"
    needs_verification = "needs_verification"
    excluded = "excluded"


class FitLabel(str, Enum):
    strong = "Strong"
    good = "Good"
    fair = "Fair"
    limited = "Limited"
    insufficient = "Insufficient information"
