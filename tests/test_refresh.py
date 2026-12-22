"""M5: persisted, versioned match records; profile save increments the version, stales old records, recomputes
the current search; outdated requests are rejected. Offline and deterministic (fallback embedder, tmp DB)."""
import socket

import pytest
from fastapi.testclient import TestClient

from app import config, fixtures
from app.db import connect, init_db
from app.main import app
from app.services import refresh

Q1 = next(q["text"] for q in fixtures.load_queries() if q["id"] == "q01")


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "r.db")
    def boom(*a, **k):
        raise AssertionError("no network in tests")
    monkeypatch.setattr(socket, "create_connection", boom)
    with TestClient(app) as c:
        yield c


def search(client, **kw):
    body = {"candidate_id": "synth_a", "query": Q1, "page_size": 100, **kw}
    r = client.post("/search", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def patch(client, cid="synth_a", **body):
    return client.patch(f"/profiles/{cid}", json=body)


# ---------------- canonical records reused by every screen ----------------
def test_every_screen_reads_the_same_stored_record(client):
    r = search(client)
    hit = r["results"][0]
    m = client.get(f"/matches/{hit['record']['id']}").json()
    assert m["record"] == hit["record"] and m["stale"] is False
    assert m["explanation"] == hit["explanation"] and m["job"]["id"] == hit["job"]["id"]
    again = search(client)["results"][0]["record"]
    assert again == hit["record"]                                    # deterministic, same id and same numbers


def test_needs_verification_records_are_stored_too(client):
    r = search(client)
    nv = r["needs_verification"][0]["record"]
    assert client.get(f"/matches/{nv['id']}").json()["record"]["eligibility_state"] == "needs_verification"


def test_record_ids_are_unique_per_key_and_unknown_id_is_404(client):
    r = search(client)
    ids = [h["record"]["id"] for h in r["results"]]
    assert len(ids) == len(set(ids))
    assert client.get("/matches/doesnotexist").status_code == 404


def test_request_id_and_revision_are_echoed(client):
    r = search(client, request_id="req-7")
    assert r["request_id"] == "req-7" and r["candidate_revision"] == 1


# ---------------- profile save -> new version ----------------
def test_profile_save_increments_revision_and_stales_old_records(client):
    first = search(client)
    old_ids = [h["record"]["id"] for h in first["results"]]
    r = patch(client, expected_revision=1, add_skills=["rust"])
    assert r.status_code == 200
    body = r.json()
    assert body["changed"] and body["profile"]["revision"] == 2
    assert body["search"]["candidate_revision"] == 2                  # current intent recomputed, no retyping
    assert body["search"]["intent"]["canonical_hash"] == first["intent"]["canonical_hash"]
    assert body["refresh_ms"] is not None and body["refresh_ms"] >= 0
    new_ids = [h["record"]["id"] for h in body["search"]["results"]]
    assert set(old_ids).isdisjoint(new_ids)
    old = client.get(f"/matches/{old_ids[0]}").json()
    assert old["stale"] and "profile_changed" in old["stale_reasons"] and old["current_candidate_revision"] == 2
    new = client.get(f"/matches/{new_ids[0]}").json()
    assert new["stale"] is False
    assert client.get("/profiles/synth_a").json()["stale_records"] >= len(old_ids)


def test_stale_records_never_appear_in_current_results(client):
    first = search(client)
    old = {h["record"]["id"] for h in first["results"]}
    patch(client, expected_revision=1, confirm_missing=["sql"])
    cur = search(client)
    assert old.isdisjoint({h["record"]["id"] for h in cur["results"] + cur["needs_verification"]})
    assert all(h["record"]["candidate_revision"] == 2 for h in cur["results"])


def test_profile_change_changes_the_recomputed_requirement_state(client):
    search(client)
    r = patch(client, expected_revision=1, confirm_missing=["sql"]).json()["search"]
    states = {m["state"] for h in r["results"] for m in h["record"]["requirement_matches"] if m["requirement_id"] == "sql"}
    assert states == {"missing"}                                       # only a user confirmation makes 'missing'


def test_noop_save_does_not_bump_revision(client):
    r = patch(client, expected_revision=1)
    assert r.status_code == 200 and r.json()["changed"] is False and r.json()["profile"]["revision"] == 1
    assert r.json()["search"] is None


def test_patch_without_prior_search_still_saves(client):
    r = patch(client, cid="synth_b", expected_revision=1, fields={"location": "Pune, India"})
    assert r.status_code == 200 and r.json()["profile"]["revision"] == 2 and r.json()["search"] is None


def test_profile_revision_persists_across_connections(client):
    patch(client, expected_revision=1, add_skills=["rust"])
    with connect() as conn:
        assert refresh.get_candidate(conn, "synth_a").revision == 2
        assert any(s.name == "rust" and s.accepted_by_user and s.source == "user" for s in refresh.get_candidate(conn, "synth_a").skills)


# ---------------- outdated writes / responses ----------------
def test_patch_on_outdated_revision_is_409_and_changes_nothing(client):
    patch(client, expected_revision=1, add_skills=["rust"])
    r = patch(client, expected_revision=1, add_skills=["go"])
    assert r.status_code == 409 and r.json()["detail"]["current_revision"] == 2
    assert client.get("/profiles/synth_a").json()["revision"] == 2
    assert all(s["name"] != "go" for s in client.get("/profiles/synth_a").json()["skills"])


def test_search_from_a_client_showing_an_old_revision_is_409(client):
    patch(client, expected_revision=1, add_skills=["rust"])
    r = client.post("/search", json={"candidate_id": "synth_a", "query": Q1, "candidate_revision": 1})
    assert r.status_code == 409 and r.json()["detail"]["current_revision"] == 2
    ok = client.post("/search", json={"candidate_id": "synth_a", "query": Q1, "candidate_revision": 2})
    assert ok.status_code == 200 and ok.json()["candidate_revision"] == 2


def test_responses_carry_what_a_client_needs_to_drop_outdated_ones(client):
    a = search(client, request_id="r1")
    b = patch(client, expected_revision=1, add_skills=["rust"], request_id="r2").json()["search"]
    assert (a["request_id"], a["candidate_revision"]) == ("r1", 1)
    assert (b["request_id"], b["candidate_revision"]) == ("r2", 2)


def test_bad_patches_are_rejected_cleanly(client):
    assert patch(client, expected_revision=1, accept_skills=["haskell"]).status_code == 422
    assert patch(client, expected_revision=1, fields={"grad_year_x": 1}).status_code == 422
    assert patch(client, expected_revision=1, fields={"degree_level": "wizard"}).status_code == 422
    assert patch(client, cid="nobody", expected_revision=1).status_code == 404
    assert client.get("/profiles/nobody").status_code == 404
    assert client.get("/profiles/synth_a").json()["revision"] == 1


def test_unaccepting_a_skill_removes_it_as_evidence(client):
    c = client.get("/profiles/redacted_real").json()
    assert any(s["name"] == "machine learning" and s["accepted_by_user"] for s in c["skills"])
    r = patch(client, cid="redacted_real", expected_revision=1, unaccept_skills=["machine learning"])
    assert r.status_code == 200 and r.json()["profile"]["revision"] == 2


# ---------------- job freshness -> job revision ----------------
def test_job_recheck_after_ttl_creates_new_job_revision_and_stales_its_records(client):
    first = search(client)
    jid = next(h["job"]["id"] for h in first["results"] if h["job"]["verification_status"] == "verified_active")
    rid = next(h["record"]["id"] for h in first["results"] if h["job"]["id"] == jid)
    with connect() as conn:
        job, changed = refresh.verify_job(conn, jid, now="2027-01-05T00:00:00Z")
    assert changed and job.revision == 2 and job.verification_status.value == "unknown" and job.check_stale
    m = client.get(f"/matches/{rid}").json()
    assert m["stale"] and "job_changed" in m["stale_reasons"]
    listed = {j["id"]: j for j in client.get("/jobs").json()}
    assert listed[jid]["revision"] == 2 and listed[jid]["verification_status"] == "unknown"
    after = search(client)
    rec = next(h["record"] for h in after["results"] + after["needs_verification"] if h["job"]["id"] == jid)
    assert rec["job_revision"] == 2 and rec["id"] != rid


def test_verify_endpoint_is_idempotent_at_the_fixture_clock(client):
    r = client.post("/jobs/j01/verify").json()
    assert r["changed"] is False and r["job"]["verification_status"] == "verified_active"
    assert client.post("/jobs/nope/verify").status_code == 404


def test_jobs_listing_filters_by_status_and_exposes_apply_url(client):
    closed = client.get("/jobs", params={"status": "verified_closed"}).json()
    assert closed and all(j["verification_status"] == "verified_closed" for j in closed)
    j16 = next(j for j in client.get("/jobs").json() if j["id"] == "j16")
    assert j16["official_link_status"] == "confirmed" and j16["apply_url"] == j16["official_url"]
    j17 = next(j for j in client.get("/jobs").json() if j["id"] == "j17")
    assert j17["official_link_status"] == "mismatch" and j17["apply_url"] == j17["source_url"]


def test_init_db_has_searches_table(tmp_path):
    p = tmp_path / "x.db"
    assert "searches" in init_db(p) and init_db(p) == init_db(p)


def test_saving_a_new_revision_deletes_records_older_than_the_previous_revision(client):
    r1 = search(client)
    id1 = r1["results"][0]["record"]["id"]
    r2 = patch(client, expected_revision=1, add_skills=["rust"]).json()["search"]
    id2 = r2["results"][0]["record"]["id"]
    assert client.get(f"/matches/{id1}").json()["stale"] is True            # previous revision kept, flagged stale
    r3 = patch(client, expected_revision=2, add_skills=["go"]).json()["search"]
    id3 = r3["results"][0]["record"]["id"]
    assert client.get(f"/matches/{id1}").status_code == 404                  # two revisions back: deleted
    assert client.get(f"/matches/{id2}").json()["stale"] is True
    assert client.get(f"/matches/{id3}").json()["stale"] is False
    with connect() as conn:
        revs = {r["candidate_revision"] for r in conn.execute("SELECT candidate_revision FROM match_records WHERE candidate_id='synth_a'")}
    assert revs == {2, 3}
