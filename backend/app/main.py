"""FastAPI entry point. Phase 0 exposes only /health; features arrive per phase."""
from __future__ import annotations

from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from . import config
from .db import connect, init_db
from . import fixtures
from .schemas import Constraint, Intent
from .services import draft as draft_mod, export as export_mod, prefs as prefs_mod, refresh, resume as resume_mod, resume_style as style_mod, search as search_mod
from .services.intent import build_intent, confirm, parse_intent
from .services.llm import default_provider

app = FastAPI(title="MatchLab", version="0.0.3")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])


@app.on_event("startup")
def _startup() -> None:
    init_db()
    prefs_mod.check_company_file()


@app.get("/health")
def health() -> dict:
    # "embedder" is null until the first search loads one (health never triggers the slow model load);
    # afterwards it says which is active, including fallback_reason when the stand-in is in use.
    from .services.embed import active_embedder_info
    return {"status": "ok", "llm_configured": config.GEMINI_API_KEY is not None, "embedder": active_embedder_info()}


class IntentRequest(BaseModel):
    query: str
    candidate_id: Optional[str] = None


@app.post("/intent", response_model=Intent)
def post_intent(req: IntentRequest) -> Intent:
    """Parse a search into an editable intent. Hard constraints come back unconfirmed."""
    intent = parse_intent(req.query, provider=default_provider())
    if req.candidate_id:        # saved preferences add SUGGESTED chips; none saved = exactly the plain parse
        with connect() as conn:
            intent = prefs_mod.merge_into(intent, prefs_mod.load(conn, req.candidate_id))
    return intent


def get_conn():
    conn = connect()
    try:
        yield conn
    finally:
        conn.close()


@app.get("/skills/display")
def skills_display() -> dict:
    """Proper casing for skill names (display only; stored values stay lowercase)."""
    from .services.normalize import load_vocab
    return load_vocab().display_all()


@app.get("/preferences/options")
def preference_options() -> dict:
    return prefs_mod.options()


@app.get("/profiles/{cid}/preferences")
def get_preferences(cid: str, conn=Depends(get_conn)) -> dict:
    if refresh.get_candidate(conn, cid) is None:
        raise HTTPException(404, f"unknown profile {cid}")
    return prefs_mod.load(conn, cid).model_dump(mode="json")


@app.put("/profiles/{cid}/preferences")
def put_preferences(cid: str, body: prefs_mod.Prefs, conn=Depends(get_conn)) -> dict:
    """Saved separately from the evidence profile: this never creates a profile revision."""
    if refresh.get_candidate(conn, cid) is None:
        raise HTTPException(404, f"unknown profile {cid}")
    return prefs_mod.save(conn, cid, body).model_dump(mode="json")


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
            "refresh_ms": sr["refresh_ms"] if sr else None, "search": _search_view(sr) if sr else None,
            "gaps": refresh.current_gaps(conn, cid) if changed else None}   # gaps are recomputed with the new revision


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
    try:                                       # look only (colours, sizes, fonts); a style that can't be read never blocks the upload
        style_mod.save_style(conn, cand.id, style_mod.extract_style(data))
    except Exception:  # noqa: BLE001
        pass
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
class IntentPayload(BaseModel):
    """The chips as the user left them. Only hard constraints with confirmed_by_user=true act as gates."""
    hard_constraints: list[Constraint] = []
    soft_preferences: list[Constraint] = []


class SearchRequest(BaseModel):
    candidate_id: str
    query: str
    page: int = 1
    page_size: int = config.SEARCH_PAGE_SIZE
    ordering: str = "final"          # bm25 | rrf | final
    request_id: Optional[str] = None            # echoed back so the client can drop outdated responses
    candidate_revision: Optional[int] = None    # the profile revision the client is showing
    intent: Optional[IntentPayload] = None      # edited chips; absent = the query text is parsed and applied as written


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
            "suggested_not_applied": [c.model_dump(mode="json") for c in r.get("suggested", [])],
            "results": [_hit_view(h) for h in r["results"]],
            "needs_verification": [_hit_view(h) for h in r["needs_verification"]],
            "excluded": [{"job": {"id": x["job"].id, "title": x["job"].title, "company": x["job"].company}, "reasons": x["reasons"], "details": x.get("details", {})}
                         for x in r.get("excluded", [])]}


@app.post("/search")
def post_search(req: SearchRequest, conn=Depends(get_conn)) -> dict:
    """Persisted search: gates run before ranking; every returned record is stored and readable at /matches/{id}."""
    if req.ordering not in search_mod.ORDERINGS:
        raise HTTPException(422, f"ordering must be one of {search_mod.ORDERINGS}")
    intent, suggested = None, []
    try:
        if req.intent is not None:
            intent, suggested = build_intent(req.query, req.intent.hard_constraints, req.intent.soft_preferences)
        else:                               # text only: the query as typed is the user's statement, applied as written
            intent = confirm(parse_intent(req.query))
    except ValueError as e:
        raise HTTPException(422, str(e))
    try:
        r = refresh.run_search(conn, req.candidate_id, req.query, req.page, req.page_size, req.ordering,
                               req.request_id, req.candidate_revision, intent=intent, suggested=suggested)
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
            "current_candidate_revision": m["current_candidate_revision"], "gate": m["gate"],
            "weights": {"fit": config.FIT_WEIGHT, "retrieval": round(1 - config.FIT_WEIGHT, 6)}}


# ---------------------------------------------------------------- M8 skill gaps
@app.get("/profiles/{cid}/gaps")
def profile_gaps(cid: str, intent_id: Optional[str] = None, conn=Depends(get_conn)) -> dict:
    """Skill gaps across the unique eligible target jobs of the intent (default: the current search's intent)."""
    try:
        return refresh.gaps_for(conn, cid, intent_id)
    except KeyError:
        raise HTTPException(404, f"unknown profile {cid}")
    except LookupError as e:
        raise HTTPException(404, str(e))


# ---------------------------------------------------------------- full-resume draft (Build tailored resume)
class DraftBuildRequest(BaseModel):
    job_id: str


class DraftSaveRequest(BaseModel):
    job_id: str
    draft: draft_mod.Draft
    base: draft_mod.Draft              # the draft as first built, so "edited" markers and resets survive a reload


def _draft_ctx(conn, cid: str, job_id: str):
    cand = refresh.get_candidate(conn, cid)
    if cand is None:
        raise HTTPException(404, f"unknown profile {cid}")
    job = next((j for j in refresh.current_jobs(conn) if j.id == job_id), None)
    if job is None:
        raise HTTPException(404, f"unknown job {job_id}")
    return cand, job


def _draft_view(cand, draft, base, saved_at, conn=None, rebuilt: bool = False) -> dict:
    bk = draft_mod.get_backup(conn, cand.id, draft.job_id) if conn is not None else None
    return {"draft": draft.model_dump(mode="json"), "base": base.model_dump(mode="json"), "saved_at": saved_at,
            "outdated": draft.candidate_revision != cand.revision,
            "rebuilt": rebuilt,                                   # True: the saved draft was stale, this is a fresh unsaved build
            "backup_saved_at": bk["saved_at"] if bk else None}     # not None: an earlier version can be restored


@app.get("/profiles/{cid}/resume-style")
def get_resume_style(cid: str, conn=Depends(get_conn)) -> dict:
    """The look used for this profile's exports and the editor preview (stored style, else the tracked default). Style values only."""
    st = style_mod.load_style(conn, cid)
    return {"style": st.model_dump(mode="json"), "fonts": export_mod.font_substitutions(st)}


@app.post("/profiles/{cid}/resume-draft/build")
def build_resume_draft(cid: str, req: DraftBuildRequest, conn=Depends(get_conn)) -> dict:
    """A fresh tailored draft for this job. Not stored until the user saves it."""
    cand, job = _draft_ctx(conn, cid, req.job_id)
    d = draft_mod.build(cand, job, draft_mod.load_header(conn, cid), default_provider())
    return _draft_view(cand, d, d, None, conn)


@app.get("/profiles/{cid}/resume-draft")
def get_resume_draft(cid: str, job_id: str, conn=Depends(get_conn)) -> dict:
    """Open the saved draft for this job. If it was built by older draft rules or from an older profile revision it is stale:
    the old one is copied to the backup slot straight away (the saved copy is untouched) and a fresh draft is built and returned,
    NOT saved. The contact header of the old draft is kept."""
    cand, job = _draft_ctx(conn, cid, job_id)
    saved = draft_mod.get_saved(conn, cid, job_id)
    if saved is None:
        raise HTTPException(404, "no saved draft for this job")
    if draft_mod.is_current(saved["draft"], cand):
        return _draft_view(cand, saved["draft"], saved["base"], saved["saved_at"], conn)
    draft_mod.backup(conn, cid, job_id)
    d = draft_mod.build(cand, job, saved["draft"].header, default_provider())
    return _draft_view(cand, d, d, None, conn, rebuilt=True)


class DraftCompareRequest(BaseModel):
    job_id: str
    draft: draft_mod.Draft


@app.post("/profiles/{cid}/resume-draft/compare")
def compare_resume_draft(cid: str, req: DraftCompareRequest, conn=Depends(get_conn)) -> dict:
    """Original vs tailored, as plain lines per section. Read-only: nothing is generated, saved or changed."""
    cand, _ = _draft_ctx(conn, cid, req.job_id)
    return draft_mod.compare(cand, req.draft, original_available=bool(cand.resume_id) and resume_mod.original_bytes(conn, cand.resume_id) is not None)


@app.post("/profiles/{cid}/resume-draft/restore")
def restore_resume_draft(cid: str, job_id: str, conn=Depends(get_conn)) -> dict:
    """The backed-up earlier version, as an unsaved draft (the base is rebuilt with the current rules). Saving it checks it
    against the current profile like any other draft."""
    cand, job = _draft_ctx(conn, cid, job_id)
    bk = draft_mod.get_backup(conn, cid, job_id)
    if bk is None:
        raise HTTPException(404, "no earlier version for this job")
    base = draft_mod.build(cand, job, bk["draft"].header, default_provider())
    return _draft_view(cand, bk["draft"], base, None, conn)


@app.put("/profiles/{cid}/resume-draft")
def save_resume_draft(cid: str, req: DraftSaveRequest, conn=Depends(get_conn)) -> dict:
    """Save the draft (one per profile and job). Every text goes through the tailoring validator first.
    This never creates a profile revision and never touches the original resume file."""
    cand, job = _draft_ctx(conn, cid, req.job_id)
    if req.draft.candidate_id != cid or req.draft.job_id != req.job_id:
        raise HTTPException(422, "This draft belongs to a different profile or job.")
    problems = draft_mod.validate(cand, req.draft, job)
    if problems:
        raise HTTPException(422, {"error": "draft_refused", "refusals": problems})
    old = draft_mod.get_saved(conn, cid, req.job_id)
    if old is not None and not draft_mod.is_current(old["draft"], cand):
        draft_mod.backup(conn, cid, req.job_id)               # a stale saved draft is never overwritten without a backup
    at = draft_mod.save(conn, req.draft, req.base, cand)
    stamped = draft_mod.get_saved(conn, cid, req.job_id)["draft"]
    return _draft_view(cand, stamped, req.base, at, conn)


@app.post("/profiles/{cid}/resume-draft/export")
def export_resume_draft(cid: str, job_id: str, format: str = "pdf", conn=Depends(get_conn)) -> Response:
    """Export the SAVED draft as PDF or Word. Saved to data/private/exports/ and returned for download."""
    if format not in ("pdf", "docx"):
        raise HTTPException(422, "format must be pdf or docx")
    cand, job = _draft_ctx(conn, cid, job_id)
    saved = draft_mod.get_saved(conn, cid, job_id)
    if saved is None:
        raise HTTPException(404, "Save the draft first, then export it.")
    problems = draft_mod.validate(cand, saved["draft"], job)           # the profile may have changed since it was saved
    if problems:
        raise HTTPException(422, {"error": "draft_refused", "refusals": problems})
    path, data = export_mod.write_export(saved["draft"], job.title, format, style_mod.load_style(conn, cid))
    headers = {"Content-Disposition": f'attachment; filename="{path.name}"', "X-Export-Name": path.name,
               "Access-Control-Expose-Headers": "Content-Disposition, X-Export-Name, X-Pages"}
    if format == "pdf":
        import pymupdf
        headers["X-Pages"] = str(len(pymupdf.open(stream=data, filetype="pdf")))
    mt = "application/pdf" if format == "pdf" else "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    return Response(content=data, media_type=mt, headers=headers)
