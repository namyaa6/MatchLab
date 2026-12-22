"""FastAPI entry point. Phase 0 exposes only /health; features arrive per phase."""
from __future__ import annotations

from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from . import config
from .db import init_db
from . import fixtures
from .schemas import Intent
from .services import search as search_mod
from .services.intent import parse_intent
from .services.llm import default_provider

app = FastAPI(title="MatchLab", version="0.0.2")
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


@app.get("/candidates")
def candidates() -> list[dict]:
    return [{"id": c.id, "grad_year": c.grad_year, "location": c.location, "fixture_type": c.fixture_type.value,
             "skills": len(c.skills)} for c in fixtures.load_candidates()]


class SearchRequest(BaseModel):
    candidate_id: str
    query: str
    page: int = 1
    page_size: int = config.SEARCH_PAGE_SIZE
    ordering: str = "final"          # bm25 | rrf | final


def _job_view(j) -> dict:
    return {"id": j.id, "title": j.title, "company": j.company, "type": j.type.value, "location": j.location,
            "work_mode": j.work_mode, "remote_region": j.remote_region, "pay_status": j.pay_status.value,
            "pay_min": j.pay_min, "pay_max": j.pay_max, "currency": j.currency, "period": j.period,
            "eligible_grad_years": j.eligible_grad_years, "start_window": j.start_window,
            "expires_at": j.expires_at, "verification_status": j.verification_status.value,
            "checked_at": j.checked_at, "source_url": j.source_url, "fixture_type": j.fixture_type.value,
            "required_skills": j.required_skills, "preferred_skills": j.preferred_skills,
            "required_skill_groups": [g.model_dump() for g in j.required_skill_groups],
            "required_degree_levels": j.required_degree_levels}


def _hit_view(h: dict) -> dict:
    from .services.match import explain
    return {"rank": h["rank"], "job": _job_view(h["job"]), "record": h["record"].model_dump(mode="json"),
            "explanation": explain(h["record"]), "bm25_rank": h["bm25_rank"], "semantic_rank": h["semantic_rank"],
            "notes": h["notes"], "verify": h["verify"]}


@app.post("/search")
def post_search(req: SearchRequest) -> dict:
    """Stateless Phase 2 search (persisted records arrive with M5). Hard gates run before ranking."""
    cand = next((c for c in fixtures.load_candidates() if c.id == req.candidate_id), None)
    if cand is None:
        raise HTTPException(404, f"unknown candidate {req.candidate_id}")
    if req.ordering not in search_mod.ORDERINGS:
        raise HTTPException(422, f"ordering must be one of {search_mod.ORDERINGS}")
    r = search_mod.search(cand, req.query, req.page, req.page_size, req.ordering)
    return {"intent": r["intent"].model_dump(mode="json"), "ordering": r["ordering"], "embedder": r["embedder"],
            "candidate_revision": cand.revision,
            "eligible_count": r["eligible_count"], "needs_verification_count": r["needs_verification_count"],
            "excluded_count": r["excluded_count"], "excluded_by_reason": r["excluded_by_reason"],
            "total_unique_jobs": r["total_unique_jobs"], "pagination": r["pagination"],
            "results": [_hit_view(h) for h in r["results"]],
            "needs_verification": [_hit_view(h) for h in r["needs_verification"]]}
