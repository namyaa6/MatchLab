"""M6 freshness: fixture-driven, configurable TTL, official link only when confirmed. No network, ever."""
import socket

import pytest

from app import config, fixtures
from app.models import VerificationStatus as VS
from app.schemas import FetchResult, FreshnessFixture
from app.services import freshness, gates
from app.services.intent import parse_intent
from app.services.normalize import normalize_all, normalize_posting

RAW = {r.id: r for r in fixtures.load_raw_postings()}
JOBS = {j.id: j for j in normalize_all(list(RAW.values()))[0]}
CAND = {c.id: c for c in fixtures.load_candidates()}


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("tests must not touch the network")
    monkeypatch.setattr(socket.socket, "connect", boom)
    monkeypatch.setattr(socket, "create_connection", boom)


def A(jid, **kw):
    return freshness.assess(RAW[jid], JOBS[jid].expires_at if jid in JOBS else None, **kw)


def clone(jid, **upd):
    return RAW[jid].model_copy(update=upd, deep=True)


@pytest.mark.parametrize("jid,status", [
    ("j01", VS.verified_active), ("p01", VS.verified_active),
    ("j14", VS.verified_closed),          # HTTP 200 + closure text
    ("p17", VS.verified_closed),          # 404
    ("p18", VS.verified_closed),          # redirected to list: posting not present
    ("j12", VS.expired),                  # explicit deadline in the past
    ("p22", VS.expired),
    ("j15", VS.check_error),              # timeout
    ("j04", VS.unknown),                  # never checked
])
def test_five_states_from_fixtures(jid, status):
    assert A(jid).status == status


def test_http_200_alone_is_not_proof_of_active():
    raw = clone("j01")
    raw.freshness_fixture.source = FetchResult(http_status=200, page_text="Welcome to our careers site.")
    f = freshness.assess(raw, None)
    assert f.status == VS.unknown and f.source_state == "unverified"


def test_active_needs_the_same_role_named_on_the_page():
    raw = clone("j01")
    raw.freshness_fixture.source = FetchResult(http_status=200, page_text="Senior Chef - Northwind Labs. Apply now.")
    assert freshness.assess(raw, None).status == VS.unknown


def test_expiry_date_beats_a_failed_check_and_a_good_page():
    assert freshness.assess(clone("j15"), "2026-01-01").status == VS.expired
    assert freshness.assess(clone("j01"), "2026-01-01").status == VS.expired


# ---------------- TTL ----------------
def test_check_older_than_ttl_no_longer_proves_active():
    f = A("j01", now="2026-12-22T01:00:00Z")                 # 25h after the check, default TTL 24h
    assert f.status == VS.unknown and f.check_stale and "TTL" in f.reason


def test_check_inside_ttl_stays_active():
    f = A("j01", now="2026-12-21T23:00:00Z")
    assert f.status == VS.verified_active and not f.check_stale


def test_ttl_is_configurable_per_call_and_in_config(monkeypatch):
    assert A("j01", now="2026-12-23T00:00:00Z", ttl_hours=72).status == VS.verified_active
    assert A("j01", now="2026-12-23T00:00:00Z", ttl_hours=1).status == VS.unknown
    monkeypatch.setattr(config, "FRESHNESS_TTL_HOURS", 100)
    assert A("j01", now="2026-12-23T00:00:00Z").status == VS.verified_active


def test_recorded_closure_stays_closed_after_ttl_but_is_flagged():
    f = A("j14", now="2027-03-01T00:00:00Z")
    assert f.status == VS.verified_closed and f.check_stale


def test_expired_stays_expired_after_ttl():
    assert A("j12", now="2027-03-01T00:00:00Z").status == VS.expired


def test_jobs_use_the_ttl_default_and_stale_active_never_excludes():
    j = JOBS["j01"]
    assert j.verification_status == VS.verified_active and not j.check_stale
    stale = j.model_copy(update={"verification_status": VS.unknown, "check_stale": True})
    res = gates.evaluate(stale, CAND["synth_a"], parse_intent("ML internship"))
    assert res.state.value != "excluded" or not res.has("closed")
    assert res.has("freshness_unknown")


# ---------------- official link ----------------
def test_official_link_used_only_when_page_confirms_same_role():
    ok = A("j16")
    assert ok.official_link_status == "confirmed" and ok.apply_url == RAW["j16"].official_url
    bad = A("j17")
    assert bad.official_link_status == "mismatch" and bad.apply_url == RAW["j17"].source_url
    assert bad.apply_url != RAW["j17"].official_url


def test_official_url_without_a_confirming_fetch_is_not_used():
    raw = clone("j01", official_url="https://careers.example.invalid/northwind/ml-intern")
    f = freshness.assess(raw, None)
    assert f.official_link_status == "unconfirmed" and f.apply_url == raw.source_url


def test_no_official_url_means_no_link_status_and_source_apply_url():
    f = A("j04")
    assert f.official_link_status == "none" and f.apply_url == RAW["j04"].source_url


def test_user_verified_public_record_is_its_own_official_link():
    f = A("p01")
    assert f.official_link_status == "confirmed" and f.apply_url == RAW["p01"].official_url


def test_same_role_requires_title_and_company():
    raw = RAW["j16"]
    assert freshness.same_role(raw, FetchResult(http_status=200, page_text="Data Engineer Intern - Delta Streams. Apply now."))
    assert not freshness.same_role(raw, FetchResult(http_status=200, page_text="Data Engineer Intern - Other Corp."))
    assert not freshness.same_role(raw, FetchResult(http_status=200, page_text="Senior Data Engineer - Delta Streams."))


def test_aggregator_closure_is_not_global_closure_when_official_is_open():
    raw = clone("j16", source_kind="aggregator")
    raw.freshness_fixture.source = FetchResult(http_status=404, page_text="gone")
    assert freshness.assess(raw, None).status == VS.verified_active
    raw2 = clone("j16", source_kind="company")
    raw2.freshness_fixture.source = FetchResult(http_status=404, page_text="gone")
    assert freshness.assess(raw2, None).status == VS.verified_closed
    raw3 = clone("j16", source_kind="aggregator", official_url="https://careers.example.invalid/x")
    raw3.freshness_fixture = FreshnessFixture(source=FetchResult(http_status=404, page_text="gone"), checked_at=raw.freshness_fixture.checked_at)
    assert freshness.assess(raw3, None).status == VS.verified_closed       # official not confirmed: closure stands


def test_normalized_jobs_carry_freshness_fields():
    j = JOBS["j16"]
    assert j.official_link_status == "confirmed" and j.apply_url == j.official_url and j.freshness_reason
    assert normalize_posting(RAW["j17"]).apply_url == RAW["j17"].source_url


def test_all_fixture_statuses_are_one_of_the_five():
    assert {j.verification_status for j in JOBS.values()} <= set(VS)
    assert {"verified_active", "verified_closed", "expired", "unknown", "check_error"} <= {j.verification_status.value for j in JOBS.values()}
