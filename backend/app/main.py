"""FastAPI entry point. Phase 0 exposes only /health; features arrive per phase."""
from __future__ import annotations

from fastapi import FastAPI

from . import config
from .db import init_db

app = FastAPI(title="MatchLab", version="0.0.1")


@app.on_event("startup")
def _startup() -> None:
    init_db()


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "llm_configured": config.GEMINI_API_KEY is not None}
