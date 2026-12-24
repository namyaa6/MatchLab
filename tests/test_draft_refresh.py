"""Saved drafts are stamped with a draft version and the profile revision. A stale one is rebuilt when opened and the old one is kept
as a backup that can be restored. Offline: temp database, temp exports folder, fallback embedder."""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app import config, db
from app.main import app
from app.services import draft as D

CID, JID = "redacted_real", "j44"
URL = f"/profiles/{CID}/resume-draft"
FAKE = {"name": "Sample Person", "email": "sample@example.invalid", "phone": "000-000-0000", "links": [], "location": "Sample City"}


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "d.db")
    monkeypatch.setattr(config, "EXPORTS_DIR", tmp_path / "exports")
    with TestClient(app) as c:
        yield c


def build(c, jid=JID):
    return c.post(f"{URL}/build", json={"job_id": jid}).json()


def save(c, d, base, jid=JID):
    return c.put(URL, json={"job_id": jid, "draft": d, "base": base})


def skills_text(d):
    return next(s for s in d["sections"] if s["kind"] == "skills")["items"][0]["bullets"][0]["text"]


def plant_old_draft(c, tmp_path, header=FAKE):
    """What an earlier version of the app left in the database: no tagline, no stamp, a skills line with a broad duplicate."""
    b = build(c)
    d = json.loads(json.dumps(b["draft"]))
    d["header"] = {**header, "tagline": ""}
    d.pop("draft_version", None)
    next(s for s in d["sections"] if s["kind"] == "skills")["items"][0]["bullets"][0]["text"] = skills_text(d) + ", LLM, Machine learning"
    old_base = json.loads(json.dumps(d))
    conn = db.connect(tmp_path / "d.db")
    conn.execute("INSERT OR REPLACE INTO resume_drafts (candidate_id, job_id, body, base, saved_at) VALUES (?,?,?,?,?)",
                 (CID, JID, json.dumps(d), json.dumps(old_base), "2026-12-22T10:00:00+00:00"))
    conn.commit()
    conn.close()
    return d


# ---------------------------------------------------------------- stale: an old unstamped draft
def test_an_old_unstamped_draft_is_rebuilt_with_tagline_and_clean_skills_and_the_old_one_is_kept_and_restorable(client, tmp_path):
    old = plant_old_draft(client, tmp_path)
    r = client.get(URL, params={"job_id": JID}).json()
    assert r["rebuilt"] is True and r["saved_at"] is None                                  # fresh and not saved
    d = r["draft"]
    assert d["draft_version"] == D.DRAFT_VERSION
    assert d["header"]["tagline"].startswith("AI Intern candidate | B.Tech AI & ML | ")
    assert ", LLM," not in skills_text(d) + "," and "Machine learning" not in skills_text(d)
    assert d["header"]["name"] == "Sample Person" and d["header"]["email"] == "sample@example.invalid" and d["header"]["location"] == "Sample City"   # contact kept
    assert r["backup_saved_at"] == "2026-12-22T10:00:00+00:00"                              # the backup exists immediately
    conn = db.connect(tmp_path / "d.db")
    assert json.loads(conn.execute("SELECT body FROM resume_drafts WHERE candidate_id=? AND job_id=?", (CID, JID)).fetchone()["body"]) == old   # saved copy untouched
    conn.close()
    again = client.get(URL, params={"job_id": JID}).json()                                  # not saved => still rebuilt, backup unchanged
    assert again["rebuilt"] is True and again["backup_saved_at"] == r["backup_saved_at"]

    back = client.post(f"{URL}/restore", params={"job_id": JID}).json()                     # restore the earlier version (unsaved)
    assert back["draft"] == {**old, "draft_version": 0} and back["draft"]["header"]["tagline"] == ""                # exactly what was saved before
    assert "LLM, Machine learning" in skills_text(back["draft"]) and back["saved_at"] is None
    assert back["base"]["header"]["tagline"] and back["base"]["draft_version"] == D.DRAFT_VERSION   # reset goes to the current rules


def test_saving_the_rebuilt_draft_stamps_it_and_then_it_opens_unchanged(client, tmp_path):
    plant_old_draft(client, tmp_path)
    r = client.get(URL, params={"job_id": JID}).json()
    assert save(client, r["draft"], r["base"]).status_code == 200
    s = client.get(URL, params={"job_id": JID}).json()
    assert s["rebuilt"] is False and s["saved_at"] and s["draft"]["draft_version"] == D.DRAFT_VERSION
    assert s["backup_saved_at"] == "2026-12-22T10:00:00+00:00"                              # the backup is still there to restore


def test_a_stale_draft_is_backed_up_even_when_the_old_one_is_overwritten_through_start_again(client, tmp_path):
    plant_old_draft(client, tmp_path)
    b = build(client)                                                                       # Start again from profile, then Save
    assert save(client, b["draft"], b["base"]).status_code == 200
    assert client.get(URL, params={"job_id": JID}).json()["backup_saved_at"] == "2026-12-22T10:00:00+00:00"


def test_restoring_then_saving_checks_the_old_draft_against_the_profile(client, tmp_path):
    plant_old_draft(client, tmp_path)
    client.get(URL, params={"job_id": JID})
    back = client.post(f"{URL}/restore", params={"job_id": JID}).json()
    assert save(client, back["draft"], back["base"]).status_code == 200                     # still valid for this profile
    assert client.get(URL, params={"job_id": JID}).json()["rebuilt"] is False              # restored + saved = current again
    assert client.post(f"{URL}/restore", params={"job_id": "j41"}).status_code == 404       # no backup for another job


# ---------------------------------------------------------------- current: opens unchanged with edits intact
def test_a_current_draft_opens_unchanged_with_the_users_edits_and_no_backup(client):
    b = build(client)
    d = b["draft"]
    d["header"] = {**FAKE, "tagline": "Aspiring engineer who likes Python"}
    next(s for s in d["sections"] if s["kind"] == "projects")["items"][0]["bullets"].append(
        {"id": "n1", "text": "Wrote the project documentation.", "source_id": None, "bold": []})
    assert save(client, d, b["base"]).status_code == 200
    r = client.get(URL, params={"job_id": JID}).json()
    assert r["rebuilt"] is False and r["backup_saved_at"] is None and r["outdated"] is False
    assert r["draft"]["header"]["tagline"] == "Aspiring engineer who likes Python"
    assert any(b_["text"] == "Wrote the project documentation." for s in r["draft"]["sections"] for i in s["items"] for b_ in i["bullets"])
    assert r["draft"]["candidate_revision"] == client.get(f"/profiles/{CID}").json()["revision"]


# ---------------------------------------------------------------- profile revision vs saved search preferences
def test_a_profile_revision_bump_marks_the_draft_stale_and_keeps_edits_in_the_backup(client):
    b = build(client)
    d = b["draft"]
    d["header"] = {**FAKE, "tagline": "Aspiring engineer who likes Python"}
    assert save(client, d, b["base"]).status_code == 200
    rev = client.get(f"/profiles/{CID}").json()["revision"]
    p = client.patch(f"/profiles/{CID}", json={"expected_revision": rev, "add_skills": ["rust"]})
    assert p.status_code == 200 and p.json()["profile"]["revision"] == rev + 1
    r = client.get(URL, params={"job_id": JID}).json()
    assert r["rebuilt"] is True and r["draft"]["candidate_revision"] == rev + 1 and r["draft"]["header"]["name"] == "Sample Person"
    assert r["backup_saved_at"]
    back = client.post(f"{URL}/restore", params={"job_id": JID}).json()
    assert back["draft"]["header"]["tagline"] == "Aspiring engineer who likes Python"       # the earlier edits are not lost


def test_changing_saved_search_preferences_does_not_make_a_draft_stale(client):
    b = build(client)
    assert save(client, b["draft"], b["base"]).status_code == 200
    rev = client.get(f"/profiles/{CID}").json()["revision"]
    prefs = client.get(f"/profiles/{CID}/preferences").json()
    prefs["paid_only"] = not prefs.get("paid_only", False)
    assert client.put(f"/profiles/{CID}/preferences", json=prefs).status_code == 200
    assert client.get(f"/profiles/{CID}").json()["revision"] == rev                         # preferences never bump the revision
    r = client.get(URL, params={"job_id": JID}).json()
    assert r["rebuilt"] is False and r["backup_saved_at"] is None


def test_a_draft_from_an_older_draft_version_is_stale_even_at_the_same_revision(client, monkeypatch):
    b = build(client)
    assert save(client, b["draft"], b["base"]).status_code == 200
    assert client.get(URL, params={"job_id": JID}).json()["rebuilt"] is False
    monkeypatch.setattr(D, "DRAFT_VERSION", D.DRAFT_VERSION + 1)                             # the rules changed
    r = client.get(URL, params={"job_id": JID}).json()
    assert r["rebuilt"] is True and r["draft"]["draft_version"] == D.DRAFT_VERSION and r["backup_saved_at"]


# ---------------------------------------------------------------- start again still works
def test_start_again_still_builds_a_fresh_draft_and_keeps_the_contact_header(client):
    b = build(client)
    d = b["draft"]
    d["header"] = {**FAKE, "tagline": "Aspiring engineer who likes Python"}
    assert save(client, d, b["base"]).status_code == 200
    fresh = build(client)
    assert fresh["rebuilt"] is False and fresh["saved_at"] is None
    assert fresh["draft"]["header"]["name"] == "Sample Person" and fresh["draft"]["header"]["tagline"] == b["base"]["header"]["tagline"]
    assert fresh["draft"]["draft_version"] == D.DRAFT_VERSION
