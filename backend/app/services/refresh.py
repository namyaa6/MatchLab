"""M5: versioned, persisted match records and profile refresh.

* One canonical MatchRecord per (candidate, candidate_revision, job, job_revision, intent_hash, matcher_version);
  its id is a hash of that key, so every screen that reads /matches/{id} sees the same fit.
* A profile save is optimistic-concurrency: it needs the revision the client saw (409 otherwise), increments the
  revision, marks every older record stale and recomputes the candidate's CURRENT search.
* A job re-verification that changes freshness creates a new job revision and marks its old records stale.
* Stale records are kept for audit, flagged, and never returned as current results.
"""
from __future__ import annotations

import json
import sqlite3
import time
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from .. import config, fixtures
from ..schemas import Candidate, CandidateSkill, Intent, Job, MatchRecord, ResumePatch
from . import freshness, gaps as gaps_mod, search as search_mod, tailor
from .match import build_evidence, canon, matcher_version
from .normalize import load_vocab

ALLOWED_FIELDS = {"grad_year", "availability_from", "location", "degree_level"}


class Conflict(Exception):
    def __init__(self, message: str, current_revision: int):
        super().__init__(message)
        self.current_revision = current_revision


class ProfilePatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int
    request_id: Optional[str] = None                             # echoed on the recomputed search
    accept_skills: list[str] = Field(default_factory=list)
    unaccept_skills: list[str] = Field(default_factory=list)
    add_skills: list[str] = Field(default_factory=list)          # user-stated skills: source "user", accepted
    confirm_missing: list[str] = Field(default_factory=list)     # the ONLY way a skill becomes 'missing'
    unconfirm_missing: list[str] = Field(default_factory=list)
    fields: dict[str, Any] = Field(default_factory=dict)         # grad_year / availability_from / location / degree_level


# ---------------------------------------------------------------- candidates
def get_candidate(conn: sqlite3.Connection, cid: str) -> Optional[Candidate]:
    row = conn.execute("SELECT body FROM candidates WHERE id=? ORDER BY revision DESC LIMIT 1", (cid,)).fetchone()
    if row:
        return Candidate.model_validate_json(row["body"])
    seed = next((c for c in fixtures.load_candidates() if c.id == cid), None)
    if seed:
        save_candidate(conn, seed)
    return seed


def save_candidate(conn: sqlite3.Connection, c: Candidate) -> None:
    conn.execute("INSERT OR REPLACE INTO candidates (id, revision, body) VALUES (?,?,?)",
                 (c.id, c.revision, c.model_dump_json()))
    conn.execute("DELETE FROM evidence WHERE candidate_id=?", (c.id,))          # evidence of the current revision only
    conn.executemany("INSERT OR REPLACE INTO evidence (id, candidate_id, revision, body) VALUES (?,?,?,?)",
                     [(e.id, c.id, c.revision, e.model_dump_json()) for e in build_evidence(c)])
    conn.commit()


def list_candidates(conn: sqlite3.Connection) -> list[Candidate]:
    ids = [c.id for c in fixtures.load_candidates()]
    ids += [r["id"] for r in conn.execute("SELECT DISTINCT id FROM candidates") if r["id"] not in ids]
    return [c for c in (get_candidate(conn, i) for i in ids) if c]


def _apply(cur: Candidate, p: ProfilePatch) -> Candidate:
    vocab = load_vocab()
    skills = {canon(s.name, vocab): s for s in cur.skills}
    for n in p.add_skills:
        k = canon(n, vocab)
        old = skills.get(k)
        skills[k] = CandidateSkill(name=k, source=old.source if old else "user", accepted_by_user=True)
    for n in p.accept_skills + p.unaccept_skills:
        if canon(n, vocab) not in skills:
            raise ValueError(f"cannot accept or unaccept '{n}': it is not in the profile (use add_skills)")
    for n in p.accept_skills:
        s = skills[canon(n, vocab)]
        skills[canon(n, vocab)] = s.model_copy(update={"accepted_by_user": True})
    for n in p.unaccept_skills:
        s = skills[canon(n, vocab)]
        skills[canon(n, vocab)] = s.model_copy(update={"accepted_by_user": False})
    missing = [canon(m, vocab) for m in cur.confirmed_missing_skills]
    missing += [canon(m, vocab) for m in p.confirm_missing]
    drop = {canon(m, vocab) for m in p.unconfirm_missing}
    missing = [m for m in dict.fromkeys(missing) if m not in drop]
    bad = set(p.fields) - ALLOWED_FIELDS
    if bad:
        raise ValueError(f"fields not editable: {sorted(bad)}")
    data = cur.model_dump()
    data.update(p.fields)
    data["skills"] = [s.model_dump() for s in skills.values()]
    data["confirmed_missing_skills"] = missing
    return Candidate.model_validate(data)         # runs the same validators as a fixture


def prune_records(conn: sqlite3.Connection, cid: str, new_revision: int) -> None:
    """Keep the previous revision's records (so an open screen can say 'stale') and delete anything older."""
    conn.execute("DELETE FROM match_records WHERE candidate_id=? AND candidate_revision<?", (cid, new_revision - 1))


def update_profile(conn: sqlite3.Connection, cid: str, p: ProfilePatch) -> tuple[Candidate, bool]:
    """Returns (candidate, changed). A no-op save does not bump the revision."""
    cur = get_candidate(conn, cid)
    if cur is None:
        raise KeyError(cid)
    if p.expected_revision != cur.revision:
        raise Conflict(f"profile is at revision {cur.revision}, you edited revision {p.expected_revision}", cur.revision)
    new = _apply(cur, p)
    if new.model_dump() == cur.model_dump():
        return cur, False
    new = new.model_copy(update={"revision": cur.revision + 1})
    save_candidate(conn, new)
    conn.execute("UPDATE match_records SET stale=1 WHERE candidate_id=? AND candidate_revision<?", (cid, new.revision))
    prune_records(conn, cid, new.revision)
    conn.commit()
    return new, True


# ---------------------------------------------------------------- jobs (freshness overlay)
def current_jobs(conn: sqlite3.Connection) -> list[Job]:
    over = {}
    for r in conn.execute("SELECT j.id, j.body FROM jobs j JOIN (SELECT id, MAX(revision) m FROM jobs GROUP BY id) x "
                          "ON x.id=j.id AND x.m=j.revision"):
        over[r["id"]] = Job.model_validate_json(r["body"])
    return [over.get(j.id, j) if over.get(j.id, j).revision >= j.revision else j for j in search_mod.load_jobs()]


def verify_job(conn: sqlite3.Connection, job_id: str, now: Optional[str] = None,
               ttl_hours: Optional[float] = None) -> tuple[Job, bool]:
    """Re-run the fixture-driven freshness assessment. A change creates a new job revision."""
    job = next((j for j in current_jobs(conn) if j.id == job_id), None)
    raw = next((r for r in fixtures.load_raw_postings() if r.id == job_id), None)
    if job is None or raw is None:
        raise KeyError(job_id)
    f = freshness.assess(raw, job.expires_at, now, ttl_hours)
    upd = {"verification_status": f.status, "checked_at": f.checked_at, "check_stale": f.check_stale,
           "freshness_reason": f.reason, "official_link_status": f.official_link_status, "apply_url": f.apply_url}
    if all(getattr(job, k) == v for k, v in upd.items()):
        return job, False
    new = job.model_copy(update={**upd, "revision": job.revision + 1})
    conn.execute("INSERT OR REPLACE INTO jobs (id, revision, body) VALUES (?,?,?)", (new.id, new.revision, new.model_dump_json()))
    conn.execute("UPDATE match_records SET stale=1 WHERE job_id=? AND job_revision<?", (job_id, new.revision))
    conn.commit()
    return new, True


# ---------------------------------------------------------------- search + records
def _store_record(conn: sqlite3.Connection, r: MatchRecord) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO match_records (id, candidate_id, candidate_revision, job_id, job_revision, intent_hash, "
        "matcher_version, stale, body) VALUES (?,?,?,?,?,?,?,0,?)",
        (r.id, r.candidate_id, r.candidate_revision, r.job_id, r.job_revision, r.intent_hash, r.matcher_version,
         r.model_dump_json()))


def run_search(conn: sqlite3.Connection, cid: str, query: str, page: int = 1, page_size: int = config.SEARCH_PAGE_SIZE,
               ordering: str = "final", request_id: Optional[str] = None,
               client_revision: Optional[int] = None, intent: Optional[Intent] = None,
               suggested: Optional[list] = None) -> dict:
    """`intent` (already effective: only confirmed constraints) overrides parsing the query text."""
    cand = get_candidate(conn, cid)
    if cand is None:
        raise KeyError(cid)
    if client_revision is not None and client_revision < cand.revision:
        raise Conflict(f"client has profile revision {client_revision}; current is {cand.revision}", cand.revision)
    r = search_mod.search(cand, query, page, page_size, ordering, jobs=current_jobs(conn), intent=intent)
    r["suggested"] = suggested or []
    for h in r["results"] + r["needs_verification"]:
        _store_record(conn, h["record"])
    it = r["intent"]
    conn.execute("INSERT OR REPLACE INTO intents (id, canonical_hash, body) VALUES (?,?,?)",
                 (it.id, it.canonical_hash, it.model_dump_json()))
    conn.execute("INSERT OR REPLACE INTO searches (candidate_id, query, ordering, page_size, intent_hash, candidate_revision) "
                 "VALUES (?,?,?,?,?,?)", (cid, query, ordering, page_size, it.canonical_hash, cand.revision))
    conn.commit()
    r["candidate_revision"], r["request_id"] = cand.revision, request_id
    return r


def refresh_current(conn: sqlite3.Connection, cid: str, request_id: Optional[str] = None) -> Optional[dict]:
    """Recompute the candidate's current search (after a profile save). None if they have not searched yet."""
    s = conn.execute("SELECT query, ordering, page_size FROM searches WHERE candidate_id=?", (cid,)).fetchone()
    if s is None:
        return None
    t0 = time.perf_counter()
    st = conn.execute("SELECT intent_hash FROM searches WHERE candidate_id=?", (cid,)).fetchone()
    row = conn.execute("SELECT body FROM intents WHERE canonical_hash=?", (st["intent_hash"],)).fetchone()
    stored = Intent.model_validate_json(row["body"]) if row else None          # keep the user's confirmed chips
    r = run_search(conn, cid, s["query"], 1, s["page_size"], s["ordering"], request_id, intent=stored)
    r["refresh_ms"] = round((time.perf_counter() - t0) * 1000, 1)
    return r


def get_match(conn: sqlite3.Connection, match_id: str) -> Optional[dict]:
    row = conn.execute("SELECT body, stale FROM match_records WHERE id=?", (match_id,)).fetchone()
    if row is None:
        return None
    rec = MatchRecord.model_validate_json(row["body"])
    cand = get_candidate(conn, rec.candidate_id)
    job = next((j for j in current_jobs(conn) if j.id == rec.job_id), None)
    reasons = []
    if row["stale"] or (cand and rec.candidate_revision < cand.revision):
        reasons.append("profile_changed")
    if job and rec.job_revision < job.revision:
        reasons.append("job_changed")
    if rec.matcher_version != matcher_version():
        reasons.append("matcher_changed")
    gate = None
    irow = conn.execute("SELECT body FROM intents WHERE canonical_hash=?", (rec.intent_hash,)).fetchone()
    if irow and cand and job:
        from . import gates as gate_mod
        intent = Intent.model_validate_json(irow["body"])
        gate = gate_mod.constraint_results(intent, gate_mod.evaluate(job, cand, intent))
        gate["query"] = intent.query
    return {"record": rec, "job": job, "stale": bool(reasons), "stale_reasons": sorted(set(reasons)),
            "current_candidate_revision": cand.revision if cand else None, "gate": gate}


def stale_count(conn: sqlite3.Connection, cid: str) -> int:
    return conn.execute("SELECT COUNT(*) n FROM match_records WHERE candidate_id=? AND stale=1", (cid,)).fetchone()["n"]


# ---------------------------------------------------------------- M8 gaps
def gaps_for(conn: sqlite3.Connection, cid: str, intent_id: Optional[str] = None) -> dict:
    """Gaps for the candidate's CURRENT profile revision. Without intent_id: the current search's intent."""
    cand = get_candidate(conn, cid)
    if cand is None:
        raise KeyError(cid)
    if intent_id:
        row = conn.execute("SELECT body FROM intents WHERE id=?", (intent_id,)).fetchone()
        if row is None:
            raise LookupError(f"unknown intent {intent_id}")
    else:
        s = conn.execute("SELECT intent_hash FROM searches WHERE candidate_id=?", (cid,)).fetchone()
        if s is None:
            raise LookupError("no current search for this profile; search first or pass intent_id")
        row = conn.execute("SELECT body FROM intents WHERE canonical_hash=?", (s["intent_hash"],)).fetchone()
    return gaps_mod.compute_gaps(cand, Intent.model_validate_json(row["body"]), current_jobs(conn))


def current_gaps(conn: sqlite3.Connection, cid: str) -> Optional[dict]:
    try:
        return gaps_for(conn, cid)
    except LookupError:
        return None


# ---------------------------------------------------------------- M11 tailoring
def _save_patch(conn: sqlite3.Connection, p: ResumePatch) -> None:
    conn.execute("INSERT OR REPLACE INTO patches (id, resume_id, body) VALUES (?,?,?)", (p.id, p.resume_id, p.model_dump_json()))


def get_patch(conn: sqlite3.Connection, pid: str) -> Optional[ResumePatch]:
    row = conn.execute("SELECT body FROM patches WHERE id=?", (pid,)).fetchone()
    return ResumePatch.model_validate_json(row["body"]) if row else None


def list_patches(conn: sqlite3.Connection, cid: str, job_id: Optional[str] = None) -> list[dict]:
    cand = get_candidate(conn, cid)
    out = []
    for r in conn.execute("SELECT body FROM patches ORDER BY rowid"):
        p = ResumePatch.model_validate_json(r["body"])
        if p.candidate_id == cid and (job_id is None or p.job_id == job_id):
            out.append({"patch": p, "applies_now": cand is not None and p.decision == "undecided" and tailor.applies(cand, p) is None})
    return out


def create_suggestions(conn: sqlite3.Connection, cid: str, job_id: str) -> list[ResumePatch]:
    cand = get_candidate(conn, cid)
    job = next((j for j in current_jobs(conn) if j.id == job_id), None)
    if cand is None or job is None:
        raise KeyError(cid if cand is None else job_id)
    existing = {p["patch"].id: p["patch"] for p in list_patches(conn, cid, job_id)}
    res = []
    for p in tailor.suggest(cand, job):
        p = existing.get(p.id, p)                       # keep a decision already made on an identical suggestion
        _save_patch(conn, p)
        res.append(p)
    conn.commit()
    return res


def create_manual_patch(conn: sqlite3.Connection, cid: str, bullet_id: str, proposed: str, job_id: Optional[str]) -> ResumePatch:
    cand = get_candidate(conn, cid)
    if cand is None:
        raise KeyError(cid)
    job = next((j for j in current_jobs(conn) if j.id == job_id), None) if job_id else None
    p = tailor.make_manual_patch(cand, job, bullet_id, proposed)      # raises tailor.Refused; refused edits are not stored
    _save_patch(conn, p)
    conn.commit()
    return p


def decide_patch(conn: sqlite3.Connection, pid: str, decision: str, expected_revision: Optional[int] = None) -> tuple[ResumePatch, Optional[Candidate]]:
    """Accept or reject ONE suggestion. Accepting creates a NEW profile revision (the original is never overwritten)."""
    p = get_patch(conn, pid)
    if p is None:
        raise KeyError(pid)
    if decision not in ("accept", "reject"):
        raise ValueError("decision must be accept or reject")
    if p.decision != "undecided":
        raise ValueError(f"already {p.decision}")
    if decision == "reject":
        p = p.model_copy(update={"decision": "rejected"})
        _save_patch(conn, p)
        conn.commit()
        return p, None
    cand = get_candidate(conn, p.candidate_id or "")
    if cand is None:
        raise KeyError(p.candidate_id)
    if expected_revision is not None and expected_revision != cand.revision:
        raise Conflict(f"profile is at revision {cand.revision}, you reviewed revision {expected_revision}", cand.revision)
    new = tailor.apply_patch(cand, p).model_copy(update={"revision": cand.revision + 1})   # may raise tailor.Refused
    save_candidate(conn, new)
    conn.execute("UPDATE match_records SET stale=1 WHERE candidate_id=? AND candidate_revision<?", (cand.id, new.revision))
    prune_records(conn, cand.id, new.revision)
    p = p.model_copy(update={"decision": "accepted", "applied_revision": new.revision})
    _save_patch(conn, p)
    conn.commit()
    return p, new
