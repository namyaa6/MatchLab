"""M6 freshness, driven only by fixtures (no network). The same pure function would take a live fetch result.

Statuses: verified_active | verified_closed | expired | unknown | check_error.
Rules (spec section 6 / M6):
  * HTTP 200 alone proves nothing. "active" needs affirmative page content that names the same role.
  * 404/410 or explicit closure text => the SOURCE is closed. For a company source that closes the job; for an
    aggregator source it does not, if a confirmed official page for the same role is still open.
  * An explicit expiry date in the past => expired (checked before a failed fetch).
  * A check older than the TTL (config.FRESHNESS_TTL_HOURS, overridable per call) no longer proves "active":
    it falls back to unknown and is flagged check_stale. A recorded closure stays closed (flagged).
  * The official link is used as the apply link only when a fetch of it (or a user-verified public record that IS
    the official page) confirms the same title and company. Never guessed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from .. import config
from ..models import FixtureType, VerificationStatus as VS
from ..schemas import FetchResult, RawPosting

_CLOSED = re.compile(r"no longer (?:open|accepting|available)|position has been filled|posting not present|"
                     r"might have closed or been removed|has been closed|no longer a", re.I)
_ACTIVE = re.compile(r"apply now|applications are open|open on the official page", re.I)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def parse_ts(s: str) -> datetime:
    s = s.strip()
    if len(s) == 10:
        s += "T00:00:00+00:00"
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


@dataclass(frozen=True)
class Freshness:
    status: VS
    checked_at: Optional[str]
    check_stale: bool
    reason: str
    source_state: str          # unchecked | open | closed | error | unverified
    official_link_status: str  # none | unchecked | unconfirmed | confirmed | mismatch
    apply_url: Optional[str]


def same_role(raw: RawPosting, page: FetchResult) -> bool:
    """The page names this posting's exact title AND company (normalized, case/punctuation-insensitive)."""
    t = _norm(page.page_text)
    return _norm(raw.title_raw) in t and _norm(raw.company_raw) in t


def fetch_state(raw: RawPosting, page: Optional[FetchResult]) -> str:
    if page is None:
        return "unchecked"
    if page.http_status in (404, 410) or _CLOSED.search(page.page_text):
        return "closed"
    if page.error and page.http_status is None:
        return "error"
    if page.http_status in (None, 200) and _ACTIVE.search(page.page_text) and _norm(raw.title_raw) in _norm(page.page_text):
        return "open"
    return "unverified"          # e.g. HTTP 200 with generic content: not proof of anything


def official_status(raw: RawPosting) -> tuple[str, str]:
    """(official_link_status, official_page_state)."""
    fx = raw.freshness_fixture
    if not raw.official_url:
        return "none", "unchecked"
    off = fx.official if fx else None
    if off is not None:
        if not same_role(raw, off):
            return "mismatch", fetch_state(raw, off)
        return "confirmed", fetch_state(raw, off)
    # No separate fetch: the user-verified public record IS the official company page.
    if raw.official_url == raw.source_url and raw.source_kind == "company" and raw.verified_by_user \
            and raw.fixture_type == FixtureType.public:
        return "confirmed", fetch_state(raw, fx.source if fx else None)
    return "unconfirmed", "unchecked"


def assess(raw: RawPosting, expires_at: Optional[str] = None, now: Optional[str] = None,
           ttl_hours: Optional[float] = None) -> Freshness:
    now_dt = parse_ts(now or config.FIXTURE_NOW)
    ttl = timedelta(hours=config.FRESHNESS_TTL_HOURS if ttl_hours is None else ttl_hours)
    fx = raw.freshness_fixture
    checked = fx.checked_at if fx else None
    src = fetch_state(raw, fx.source if fx else None)
    link, off_state = official_status(raw)
    apply_url = raw.official_url if link == "confirmed" else raw.source_url
    stale = bool(checked) and (now_dt - parse_ts(checked)) > ttl
    expired = bool(expires_at) and expires_at < now_dt.date().isoformat()

    def out(status: VS, reason: str) -> Freshness:
        return Freshness(status, checked, stale, reason, src, link, apply_url)

    if src == "closed":
        if raw.source_kind == "aggregator" and link == "confirmed" and off_state == "open":
            return out(VS.unknown if stale else VS.verified_active,
                       "aggregator copy is closed but the confirmed official posting is still open")
        return out(VS.verified_closed, "source reports the posting closed or removed")
    if link == "confirmed" and off_state == "closed":
        return out(VS.verified_closed, "confirmed official posting is closed")
    if expired:
        return out(VS.expired, f"expiry date {expires_at} is before {now_dt.date().isoformat()}")
    if src == "error":
        return out(VS.check_error, "the freshness check failed; this is not evidence either way")
    if src == "open" or (link == "confirmed" and off_state == "open"):
        if stale:
            return out(VS.unknown, "last check is older than the TTL; re-verify before relying on it")
        return out(VS.verified_active, "affirmative page content names the same role")
    if src == "unchecked":
        return out(VS.unknown, "never checked")
    return out(VS.unknown, "page loaded but gave no affirmative evidence of an open role")
