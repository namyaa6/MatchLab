"""FastAPI entry point. Phase 0 exposes only /health; features arrive per phase."""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from . import config
from .db import connect, init_db
from . import fixtures
from .schemas import Intent
from .services import refresh, resume as resume_mod, search as search_mod
from .services.intent import parse_intent
from .services.llm import default_provider

app = FastAPI(title="MatchLab", version="0.0.3")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "llm_configured": config.GEMINI_API_KEY is not None}


class IntentRequest(BaseModel):
    query: str
    candidate_id: Optional[str] = None


@app.post("/intent", response_model=Intent)
def post_intent(req: IntentRequest) -> Intent:
    """Parse a search into an editable intent. Hard constraints come back unconfirmed."""
    return parse_intent(req.query, provider=default_provider())


def get_conn():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


def _conflict(e: refresh.Conflict) -> HTTPException:
    return HTTPException(409, {"error": "stale_revision", "message": str(e), "current_revision": e.current_revision})


@app.get("/candidates")
def candidates(conn=Depends(get_conn)) -> list[dict]:
    return [{"id": c.id, "revision": c.revision, "grad_year": c.grad_year, "location": c.location,
             "fixture_type": c.fixture_type.value, "skills": len(c.skills)} for c in refresh.list_candidates(conn)]


# ---------------------------------------------------------------- profiles (M5)
def _profile_view(c, conn) -> dict:
    return {**c.model_dump(mode="json"), "stale_records": refresh.stale_count(conn, c.id)}


@app.get("/profiles/{cid}")
def get_profile(cid: str, conn=Depends(get_conn)) -> dict:
    c = refresh.get_candidate(conn, cid)
    if c is None:
        raise HTTPException(404, f"unknown profile {cid}")
    return _profile_view(c, conn)


@app.patch("/profiles/{cid}")
def patch_profile(cid: str, body: refresh.ProfilePatch, conn=Depends(get_conn)) -> dict:
    """Save a profile edit. 409 if the client edited an outdated revision. Recomputes the CURRENT search."""
    try:
        c, changed = refresh.update_profile(conn, cid, body)
    except KeyError:
        raise HTTPException(404, f"unknown profile {cid}")
    except refresh.Conflict as e:
        raise _conflict(e)
    except ValueError as e:
        raise HTTPException(422, str(e))
    sr = refresh.refresh_current(conn, cid, body.request_id) if changed else None
    return {"profile": _profile_view(c, conn), "changed": changed,
            "refresh_ms": sr["refresh_ms"] if sr else None, "search": _search_view(sr) if sr else None}


@app.post("/profiles/upload")
async def upload_profile(request: Request, filename: Optional[str] = None, conn=Depends(get_conn)) -> dict:
    """Raw PDF bytes in the body (no multipart dependency). Stores the original untouched; returns a DRAFT profile."""
    data = await request.body()
    if not data.startswith(b"%PDF"):
        raise HTTPException(422, "body is not a PDF")
    try:
        parsed = resume_mod.parse_pdf(data)
    except Exception as e:   # noqa: BLE001 - corrupt PDFs surface as a clean 422
        raise HTTPException(422, f"could not parse PDF: {e}")
    rid = resume_mod.store_original(conn, data, filename)
    cand = resume_mod.to_candidate(parsed, "upload_" + parsed.sha256[:8], rid)
    if refresh.get_candidate(conn, cand.id) is None:
        refresh.save_candidate(conn, cand)
    return {"resume_id": rid, "sha256": parsed.sha256, "candidate_id": cand.id, "unparsed": parsed.unparsed,
            "dropped_contact_lines": parsed.dropped_contact_lines,
            "note": "Parsed skills are NOT accepted yet; accept the ones that are true via PATCH /profiles/{id}."}


@app.get("/resumes/{rid}/original")
def resume_original(rid: str, conn=Depends(get_conn)) -> Response:
    data = resume_mod.original_bytes(conn, rid)
    if data is None:
        raise HTTPException(404, "unknown resume")
    return Response(content=data, media_type="application/pdf")


@app.get("/resumes/{rid}/verify")
def resume_verify(rid: str, conn=Depends(get_conn)) -> dict:
    res = resume_mod.verify_original(conn, rid)
    if not res["found"]:
        raise HTTPException(404, "unknown resume")
    return res


# ---------------------------------------------------------------- jobs + freshness (M6)
class SearchRequest(BaseModel):
    candidate_id: str
    query: str
    page: int = 1
    page_size: int = config.SEARCH_PAGE_SIZE
    ordering: str = "final"          # bm25 | rrf | final
    request_id: Optional[str] = None            # echoed back so the client can drop outdated responses
    candidate_revision: Optional[int] = None    # the profile revision the client is showing


def _job_view(j) -> dict:
    return {"id": j.id, "revision": j.revision, "title": j.title, "company": j.company, "type": j.type.value,
            "location": j.location, "work_mode": j.work_mode, "remote_region": j.remote_region,
            "pay_status": j.pay_status.value, "pay_min": j.pay_min, "pay_max": j.pay_max, "currency": j.currency,
            "period": j.period, "eligible_grad_years": j.eligible_grad_years, "start_window": j.start_window,
            "expires_at": j.expires_at, "verification_status": j.verification_status.value,
            "checked_at": j.checked_at, "check_stale": j.check_stale, "freshness_reason": j.freshness_reason,
            "official_link_status": j.official_link_status, "apply_url": j.apply_url, "source_url": j.source_url,
            "official_url": j.official_url, "fixture_type": j.fixture_type.value,
            "required_skills": j.required_skills, "preferred_skills": j.preferred_skills,
            "required_skill_groups": [g.model_dump() for g in j.required_skill_groups],
            "required_degree_levels": j.required_degree_levels}


@app.get("/jobs")
def list_jobs(status: Optional[str] = None, conn=Depends(get_conn)) -> list[dict]:
    jobs = refresh.current_jobs(conn)
    return [_job_view(j) for j in jobs if status is None or j.verification_status.value == status]


@app.post("/jobs/{job_id}/verify")
def verify_job(job_id: str, conn=Depends(get_conn)) -> dict:
    """Re-run the fixture-driven freshness check (no network). A change makes a new job revision."""
    try:
        job, changed = refresh.verify_job(conn, job_id)
    except KeyError:
        raise HTTPException(404, f"unknown job {job_id}")
    return {"job": _job_view(job), "changed": changed}


# ---------------------------------------------------------------- search + records
def _hit_view(h: dict) -> dict:
    from .services.match import explain
    return {"rank": h["rank"], "job": _job_view(h["job"]), "record": h["record"].model_dump(mode="json"),
            "explanation": explain(h["record"]), "bm25_rank": h["bm25_rank"], "semantic_rank": h["semantic_rank"],
            "notes": h["notes"], "verify": h["verify"]}


def _search_view(r: dict) -> dict:
    return {"intent": r["intent"].model_dump(mode="json"), "ordering": r["ordering"], "embedder": r["embedder"],
            "candidate_revision": r["candidate_revision"], "request_id": r["request_id"],
            "eligible_count": r["eligible_count"], "needs_verification_count": r["needs_verification_count"],
            "excluded_count": r["excluded_count"], "excluded_by_reason": r["excluded_by_reason"],
            "total_unique_jobs": r["total_unique_jobs"], "pagination": r["pagination"],
            "results": [_hit_view(h) for h in r["results"]],
            "needs_verification": [_hit_view(h) for h in r["needs_verification"]]}


@app.post("/search")
def post_search(req: SearchRequest, conn=Depends(get_conn)) -> dict:
    """Persisted search: gates run before ranking; every returned record is stored and readable at /matches/{id}."""
    if req.ordering not in search_mod.ORDERINGS:
        raise HTTPException(422, f"ordering must be one of {search_mod.ORDERINGS}")
    try:
        r = refresh.run_search(conn, req.candidate_id, req.query, req.page, req.page_size, req.ordering,
                               req.request_id, req.candidate_revision)
    except KeyError:
        raise HTTPException(404, f"unknown candidate {req.candidate_id}")
    except refresh.Conflict as e:
        raise _conflict(e)
    return _search_view(r)


@app.get("/matches/{match_id}")
def get_match(match_id: str, conn=Depends(get_conn)) -> dict:
    from .services.match import explain
    m = refresh.get_match(conn, match_id)
    if m is None:
        raise HTTPException(404, "unknown match record")
    return {"record": m["record"].model_dump(mode="json"), "job": _job_view(m["job"]) if m["job"] else None,
            "explanation": explain(m["record"]), "stale": m["stale"], "stale_reasons": m["stale_reasons"],
            "current_candidate_revision": m["current_candidate_revision"]}
