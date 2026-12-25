"""Final bug-fix phase: revision sync contract (1), stipend extraction (2), links (3), score wording data (4), resume pipeline (5).
Offline, deterministic, temp database and temp exports folder."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app import config
from app.main import app

CID = "redacted_real"


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "f.db")
    monkeypatch.setattr(config, "EXPORTS_DIR", tmp_path / "exports")
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------- 1. revision sync: the server's 409 contract the client relies on
def test_stale_search_revision_is_a_409_that_names_the_current_revision_and_a_retry_with_it_works(client):
    body = {"candidate_id": CID, "query": "paid AI internship remote India", "page_size": 10, "request_id": "a"}
    first = client.post("/search", json={**body, "candidate_revision": 1}).json()
    assert first["candidate_revision"] == 1
    top = first["results"][0]
    p = client.patch(f"/profiles/{CID}", json={"expected_revision": 1, "unaccept_skills": ["pytorch"], "request_id": "b"})
    assert p.status_code == 200 and p.json()["profile"]["revision"] == 2
    stale = client.post("/search", json={**body, "request_id": "c", "candidate_revision": 1})          # what the old screen sent
    assert stale.status_code == 409
    d = stale.json()["detail"]
    assert d["error"] == "stale_revision" and d["current_revision"] == 2 and "revision 1" in d["message"] and "current is 2" in d["message"]
    again = client.post("/search", json={**body, "request_id": "d", "candidate_revision": d["current_revision"]})
    assert again.status_code == 200 and again.json()["candidate_revision"] == 2
    # the old match id is marked stale, the same job under the new revision is a different record, and gaps follow the new revision
    old = client.get(f"/matches/{top['record']['id']}").json()
    assert old["stale"] is True and old["current_candidate_revision"] == 2
    new = next(h for h in again.json()["results"] + again.json()["needs_verification"] if h["job"]["id"] == top["job"]["id"])
    assert new["record"]["id"] != top["record"]["id"] and client.get(f"/matches/{new['record']['id']}").json()["stale"] is False
    assert client.get(f"/profiles/{CID}/gaps").json()["candidate_revision"] == 2
    # restoring the skill is revision 3 and behaves the same
    assert client.patch(f"/profiles/{CID}", json={"expected_revision": 2, "accept_skills": ["pytorch"], "request_id": "e"}).json()["profile"]["revision"] == 3
    assert client.post("/search", json={**body, "request_id": "f", "candidate_revision": 2}).status_code == 409


def test_a_concurrent_profile_edit_is_still_rejected(client):
    assert client.patch(f"/profiles/{CID}", json={"expected_revision": 1, "unaccept_skills": ["pytorch"]}).status_code == 200
    r = client.patch(f"/profiles/{CID}", json={"expected_revision": 1, "accept_skills": ["pytorch"]})
    assert r.status_code == 409 and r.json()["detail"]["current_revision"] == 2


# ---------------------------------------------------------------- 2. minimum stipend extraction
from app.services.intent import canonical_hash, conflict_notes, parse_intent, parse_rules  # noqa: E402


def min_pay(q):
    return [c.value for c in parse_rules(q)[0] if c.key == "min_pay"]


INR_M = {"amount": 30000.0, "currency": "INR", "period": "month"}


@pytest.mark.parametrize("q", [
    "paid AI internship remote in India, minimum stipend \u20b930,000 per month",       # the audited query
    "internship, minimum stipend \u20b930000 per month",
    "internship, minimum stipend INR 30000 per month",
    "internship, minimum stipend Rs 30,000 per month",
    "internship, minimum stipend Rs. 30,000/month",
    "internship stipend of at least INR 30000 per month",
    "internship, at least \u20b930,000 per month",
    "internship, min stipend 30k per month",
    "internship, minimum stipend 30K/month",
    "internship, 30k per month minimum",
])
def test_minimum_stipend_in_inr_per_month_becomes_a_chip(q):
    assert min_pay(q) == [INR_M]


def test_the_audited_query_gives_a_suggested_minimum_stipend_chip_with_the_other_chips_unchanged(client):
    q = "paid AI internship remote in India, minimum stipend \u20b930,000 per month"
    body = client.post("/intent", json={"query": q, "candidate_id": CID}).json()
    keys = {c["key"]: c for c in body["hard_constraints"]}
    assert {"type", "pay", "location", "min_pay"} <= set(keys)
    assert keys["min_pay"]["value"] == INR_M and keys["min_pay"]["confirmed_by_user"] is False          # Suggested until confirmed
    assert keys["type"]["value"] == "internship" and keys["pay"]["value"] == "paid"
    assert [t for c in body["soft_preferences"] for t in c["value"]] == ["ai"]


def test_currency_written_without_a_period_or_period_without_a_currency_is_kept_as_written_with_a_note():
    assert min_pay("internship, minimum stipend \u20b930000") == [{"amount": 30000.0, "currency": "INR", "period": None}]
    assert any("no period" in n for n in conflict_notes("internship, minimum stipend \u20b930000"))
    assert min_pay("internship, min stipend 30000") == [{"amount": 30000.0, "currency": None, "period": None}]       # nothing guessed
    assert any("no currency or period" in n for n in conflict_notes("internship, min stipend 30000"))
    assert min_pay("internship, min stipend 30k/month") == [INR_M]
    assert any("read it as INR" in n for n in conflict_notes("internship, min stipend 30k/month"))                 # said plainly, not silently
    assert min_pay("internship, minimum 30k") == [{"amount": 30000.0, "currency": None, "period": None}]


@pytest.mark.parametrize("q", ["internship, at least 30", "internship, minimum 30 hours per week", "paid internship at least 30", "minimum 5 projects",
                               "internship, 30 or more projects", "internship at least 3 months"])
def test_small_or_unitless_numbers_are_never_read_as_a_stipend(q):
    assert min_pay(q) == [] and conflict_notes(q) == []


@pytest.mark.parametrize("q", ["internship, minimum stipend $500 per month", "internship, minimum stipend \u20ac400/month",
                               "internship, minimum stipend \u20b9300000 per year", "internship, minimum stipend \u20b97000 per week", "internship, minimum stipend 30 LPA"])
def test_another_currency_or_period_gives_a_plain_note_and_no_filter(q):
    assert min_pay(q) == []
    assert any(n.startswith("We only compare INR per month") for n in conflict_notes(q))


def test_two_different_minimums_are_reported_and_the_first_is_used():
    q = "internship, minimum stipend \u20b930,000 per month or at least \u20b940,000 per month"
    assert min_pay(q) == [INR_M]
    assert any("two different minimum stipends" in n for n in conflict_notes(q))
    assert not any("two different" in n for n in conflict_notes("internship, minimum stipend \u20b930,000 per month, at least INR 30000 per month"))


def test_existing_queries_and_the_intent_hash_without_a_stipend_are_unchanged():
    assert min_pay("paid AI or ML internship, remote within India, stipend at least INR 20000 per month") == [{"amount": 20000.0, "currency": "INR", "period": "month"}]
    assert min_pay("stipend at least 20000") == [{"amount": 20000.0, "currency": None, "period": None}]
    h, s = parse_rules("paid AI internship remote in India")
    assert [c.key for c in h] == ["type", "pay", "location"]
    assert parse_intent("paid AI internship remote in India").canonical_hash == canonical_hash(h, s)


def test_the_stipend_phrase_is_not_read_as_role_words():
    soft = parse_rules("paid AI internship remote in India, minimum stipend \u20b930,000 per month")[1]
    assert [t for c in soft for t in c.value] == ["ai"]


def test_confirmed_minimum_stipend_is_enforced_by_the_existing_gate_and_nothing_else_changes(client):
    q = "paid AI internship remote in India, minimum stipend \u20b930,000 per month"
    chips = client.post("/intent", json={"query": q, "candidate_id": CID}).json()

    def run(confirm_min: bool):
        hard = [{**c, "confirmed_by_user": c["key"] != "min_pay" or confirm_min} for c in chips["hard_constraints"]]
        r = client.post("/search", json={"candidate_id": CID, "query": q, "page_size": 100, "request_id": "x" + str(confirm_min),
                                         "intent": {"hard_constraints": hard, "soft_preferences": chips["soft_preferences"]}})
        assert r.status_code == 200
        return r.json()

    off, on = run(False), run(True)
    assert any(c["key"] == "min_pay" for c in off["suggested_not_applied"]) and not any(c["key"] == "min_pay" for c in off["intent"]["hard_constraints"])
    assert any(c["key"] == "min_pay" for c in on["intent"]["hard_constraints"])
    assert off["intent"]["canonical_hash"] != on["intent"]["canonical_hash"]                  # a different applied set is a different intent
    ids = lambda r, k: {h["job"]["id"] for h in r[k]}  # noqa: E731
    # a confirmed minimum can only remove roles from "matches" (rule them out or ask for a check); nothing new appears
    assert ids(on, "results") <= ids(off, "results")
    moved = ids(off, "results") - ids(on, "results")
    assert moved, "the minimum should change at least one role"
    assert moved <= ids(on, "needs_verification") | {e["job"]["id"] for e in on["excluded"]}
    assert ids(on, "needs_verification") - ids(off, "needs_verification") <= moved
    for h in on["results"]:                                                                  # every remaining match really pays at least 30,000 INR / month
        j = h["job"]
        assert j["pay_min"] is not None and j["pay_min"] >= 30000 and j["currency"] == "INR" and j["period"] == "month"
    assert any("below_min_pay" in str(e["reasons"]) for e in on["excluded"])
    for k in ("results",):                                                                   # the fit of every role that stays is identical
        a = {h["job"]["id"]: h["record"]["fit"] for h in off[k]}
        assert all(a[h["job"]["id"]] == h["record"]["fit"] for h in on[k])


# ---------------------------------------------------------------- 3. links: stored job rows from an older version must not hide the link
import json as _json  # noqa: E402

from app import db as _db  # noqa: E402


def test_every_public_role_has_a_confirmed_official_link_from_the_fixtures(client):
    jobs = client.get("/jobs").json()
    assert len(jobs) == 53
    public = [j for j in jobs if j["fixture_type"] == "public"]
    assert len(public) == 22
    for j in public:
        assert j["official_url"] and j["official_url"].startswith("https://") and j["official_link_status"] == "confirmed" and j["apply_url"] == j["official_url"], j["id"]
    assert {"p02", "p08"} <= {j["id"] for j in public}
    synth = [j for j in jobs if j["fixture_type"] == "synthetic"]
    assert all(".invalid/" in (j["source_url"] or "") for j in synth)                        # sample postings never carry a real page


def test_rows_stored_by_an_older_version_do_not_hide_the_official_link(client, tmp_path):
    """The audited problem: the local database held every job as revision 1 from an earlier ingest, without the link and freshness
    fields, and that stored copy won over the fixtures. Reproduced here by writing such rows."""
    fresh = {j["id"]: j for j in client.get("/jobs").json()}
    conn = _db.connect(tmp_path / "f.db")
    for jid in ("p02", "p08", "p13"):
        from app.services import refresh as _r
        job = next(j for j in _r.search_mod.load_jobs() if j.id == jid)
        old = job.model_dump(mode="json")
        for k in ("official_link_status", "apply_url", "freshness_reason"):
            old.pop(k, None)
        conn.execute("INSERT OR REPLACE INTO jobs (id, revision, body) VALUES (?,?,?)", (jid, job.revision, _json.dumps(old)))
    conn.commit()
    conn.close()
    after = {j["id"]: j for j in client.get("/jobs").json()}
    for jid in ("p02", "p08", "p13"):
        assert after[jid]["official_link_status"] == "confirmed" and after[jid]["apply_url"] == fresh[jid]["apply_url"] and after[jid]["official_url"], jid


def test_no_role_shows_a_freshness_check_without_a_page_it_could_have_run_against(client):
    for j in client.get("/jobs").json():
        if j["verification_status"] in ("verified_active", "verified_closed") and j["fixture_type"] == "public":
            assert j["official_url"] or j["source_url"], j["id"]


# ---------------------------------------------------------------- 5. resume pipeline, original untouched, "Original vs tailored"
import hashlib  # noqa: E402
import io  # noqa: E402

import pymupdf  # noqa: E402
from docx import Document  # noqa: E402

from test_resume_fidelity import upload_pdf  # noqa: E402


def test_upload_draft_save_export_pdf_and_word_leave_the_original_pdf_unchanged(client):
    data = upload_pdf()
    sha = hashlib.sha256(data).hexdigest()
    up = client.post("/profiles/upload", params={"filename": "r.pdf"}, content=data, headers={"Content-Type": "application/pdf"}).json()
    cid, rid = up["candidate_id"], up["resume_id"]
    assert up["sha256"] == sha
    check = lambda: client.get(f"/resumes/{rid}/verify").json()  # noqa: E731
    assert check()["unchanged"] is True and check()["recorded_sha256"] == sha            # the fingerprint the Profile page shows
    prof = client.get(f"/profiles/{cid}").json()
    client.patch(f"/profiles/{cid}", json={"expected_revision": prof["revision"], "accept_skills": [s["name"] for s in prof["skills"]], "request_id": "a"})
    b = client.post(f"/profiles/{cid}/resume-draft/build", json={"job_id": "j44"}).json()
    d = b["draft"]
    d["header"].update(name="Sample Person", email="sample@example.invalid", phone="000-000-0000")
    assert client.put(f"/profiles/{cid}/resume-draft", json={"job_id": "j44", "draft": d, "base": b["base"]}).status_code == 200
    pdf = client.post(f"/profiles/{cid}/resume-draft/export", params={"job_id": "j44", "format": "pdf"})
    docx = client.post(f"/profiles/{cid}/resume-draft/export", params={"job_id": "j44", "format": "docx"})
    assert pdf.status_code == 200 and int(pdf.headers["x-pages"]) == 1 and docx.status_code == 200
    doc = pymupdf.open(stream=pdf.content, filetype="pdf")
    W, H = doc[0].rect.width, doc[0].rect.height
    for blk in doc[0].get_text("dict")["blocks"]:                                           # nothing runs off the page
        for ln in blk.get("lines", []):
            x0, y0, x1, y1 = ln["bbox"]
            assert x0 >= 0 and y0 >= 0 and x1 <= W + 0.5 and y1 <= H + 0.5
    text = " ".join(doc[0].get_text().split())
    for s in d["sections"]:                                                                  # nothing is clipped: every text is in the PDF
        for it in s["items"]:
            for bl in it["bullets"]:
                if bl["text"].strip():
                    assert " ".join(bl["text"].split())[:40] in text
    assert d["header"]["tagline"] in " ".join(p.text for p in Document(io.BytesIO(docx.content)).paragraphs)
    assert hashlib.sha256(client.get(f"/resumes/{rid}/original").content).hexdigest() == sha
    assert check()["unchanged"] is True


def test_original_vs_tailored_lists_the_changes_per_section_and_changes_nothing(client):
    b = client.post(f"/profiles/{CID}/resume-draft/build", json={"job_id": "j44"}).json()
    d = b["draft"]
    first = client.post(f"/profiles/{CID}/resume-draft/compare", json={"job_id": "j44", "draft": d}).json()
    assert first["against"] == "profile" and "sample profile" in first["note"] and first["changed"] is True       # sample: says what it was built from
    by = {s["id"]: s["lines"] for s in first["sections"]}
    assert any(l.startswith("Tagline:") for l in by["header"])
    assert any("reordered" in l for l in by["projects"]) and any("bullet reworded" in l and "added" in l for l in by["projects"])
    assert any(l.startswith("Skills left out") for l in by["skills"]) and any(l.startswith("Skills reordered") for l in by["skills"])
    assert by["education"] == ["No changes."]
    # the user's own edits show up: a dropped bullet, a typed bullet, a removed skill-used entry, an edited summary
    proj = next(s for s in d["sections"] if s["kind"] == "projects")["items"][0]
    dropped = proj["bullets"].pop()
    proj["bullets"].append({"id": "n1", "text": "Wrote the project documentation.", "source_id": None, "bold": []})
    proj["skills_used"] = proj["skills_used"][:-1]
    next(s for s in d["sections"] if s["kind"] == "summary")["items"][0]["bullets"][0]["text"] = "I like building small tools."
    second = client.post(f"/profiles/{CID}/resume-draft/compare", json={"job_id": "j44", "draft": d}).json()
    lines = [l for s in second["sections"] for l in s["lines"]]
    assert any("bullet dropped" in l for l in lines) and any("bullet added by you" in l and "documentation" in l for l in lines)
    assert any("skills used removed" in l for l in lines) and any(l.startswith("A summary was typed here") for l in lines)
    assert client.get(f"/profiles/{CID}/resume-draft", params={"job_id": "j44"}).status_code == 404       # read-only: nothing saved
    assert dropped["id"]


def test_original_vs_tailored_for_an_uploaded_resume_says_it_compares_with_that_resume(client):
    data = upload_pdf()
    up = client.post("/profiles/upload", params={"filename": "r.pdf"}, content=data, headers={"Content-Type": "application/pdf"}).json()
    b = client.post(f"/profiles/{up['candidate_id']}/resume-draft/build", json={"job_id": "j44"}).json()
    r = client.post(f"/profiles/{up['candidate_id']}/resume-draft/compare", json={"job_id": "j44", "draft": b["draft"]}).json()
    assert r["against"] == "uploaded_resume" and "uploaded resume" in r["note"]


# ---------------------------------------------------------------- 6. evidence report (read-only CLI)
def test_report_prints_the_committed_evaluation_numbers_and_writes_nothing(capsys):
    from app import evaluation as E
    from app.cli import report_cmd
    before = {p: p.read_bytes() for p in (E.RESULTS_PATH, E.FROZEN_PATH, E.REPORT_PATH, E.NOTES_PATH)}
    assert report_cmd(check=False) == 0
    out = capsys.readouterr().out
    res = _json.loads(E.RESULTS_PATH.read_text(encoding="utf-8"))
    g, ev = res["gate"], res["evidence"]
    assert f"{g['agree']} of {g['pairs']} = {g['accuracy']:.3f}" in out and f"{ev['agree']} of {ev['rows']} = {ev['accuracy']:.3f}" in out
    for part in ("dev", "heldout"):
        for cfg in ("defaults", "frozen"):
            a = res["ranking"][part][cfg]["aggregate"]["final"]
            assert f"| {part} | {cfg} | final | {a['ndcg@10']['n']} | {a['ndcg@10']['mean']:.3f} | {a['p@5']['mean']:.2f} |" in out
    assert {p: p.read_bytes() for p in before} == before                                    # nothing in eval/ or docs/ was touched
