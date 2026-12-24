"""SQLite setup. Idempotent; one database, no ORM."""
from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Optional

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY (id, revision));
CREATE TABLE IF NOT EXISTS candidates (
    id TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL,
    PRIMARY KEY (id, revision));
CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS intents (
    id TEXT PRIMARY KEY, canonical_hash TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS match_records (
    id TEXT PRIMARY KEY, candidate_id TEXT NOT NULL, candidate_revision INTEGER NOT NULL,
    job_id TEXT NOT NULL, job_revision INTEGER NOT NULL, intent_hash TEXT NOT NULL,
    matcher_version TEXT NOT NULL, stale INTEGER NOT NULL DEFAULT 0, body TEXT NOT NULL,
    UNIQUE (candidate_id, candidate_revision, job_id, job_revision, intent_hash, matcher_version));
CREATE TABLE IF NOT EXISTS searches (
    candidate_id TEXT PRIMARY KEY, query TEXT NOT NULL, ordering TEXT NOT NULL, page_size INTEGER NOT NULL,
    intent_hash TEXT NOT NULL, candidate_revision INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS resumes (
    id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, filename TEXT, content BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS search_prefs (
    candidate_id TEXT PRIMARY KEY, body TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resume_drafts (
    candidate_id TEXT NOT NULL, job_id TEXT NOT NULL, body TEXT NOT NULL, base TEXT NOT NULL, saved_at TEXT NOT NULL,
    PRIMARY KEY (candidate_id, job_id));
CREATE TABLE IF NOT EXISTS resume_draft_backups (     -- the previous saved draft, kept when a stale one is rebuilt (one per profile and job)
    candidate_id TEXT NOT NULL, job_id TEXT NOT NULL, body TEXT NOT NULL, base TEXT NOT NULL, saved_at TEXT NOT NULL, backed_up_at TEXT NOT NULL,
    PRIMARY KEY (candidate_id, job_id));
CREATE TABLE IF NOT EXISTS resume_headers (candidate_id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS resume_styles (candidate_id TEXT PRIMARY KEY, body TEXT NOT NULL);   -- look only (colours, sizes, fonts); no resume text
"""


def connect(path: Optional[Path] = None) -> sqlite3.Connection:
    conn = sqlite3.connect(str(path or config.DB_PATH), check_same_thread=False)   # FastAPI runs sync handlers in a thread pool
    conn.row_factory = sqlite3.Row
    return conn


def init_db(path: Optional[Path] = None) -> list[str]:
    """Create tables if missing and return table names. Safe to call repeatedly."""
    with connect(path) as conn:
        conn.executescript(SCHEMA)
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
    return [r["name"] for r in rows]
