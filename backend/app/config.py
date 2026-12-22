"""Central configuration. No secrets in code; everything optional comes from the environment."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
FIXTURES_DIR = DATA_DIR / "fixtures"
EXPORTS_DIR = Path(os.environ.get("MATCHLAB_EXPORTS_DIR", DATA_DIR / "private" / "exports"))      # git-ignored; exported resumes contain personal details
COMPANY_ATTRS_PATH = FIXTURES_DIR / "company_attributes.json"
ROLE_CATEGORIES_PATH = DATA_DIR / "role_categories.json"
LABELS_DIR = DATA_DIR / "labels"
DB_PATH = Path(os.environ.get("MATCHLAB_DB", REPO_ROOT / "backend" / "matchlab.db"))

# Optional. The app must work fully without it.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or None

# Freshness: a successful check proves "active" only for this long (spec suggests ~24h).
FRESHNESS_TTL_HOURS = float(os.environ.get("MATCHLAB_FRESHNESS_TTL_HOURS", 24))

# Fixed clock so expiry/freshness fixtures are deterministic.
FIXTURE_NOW = "2026-12-21T00:00:00Z"

# Matching policy (prototype heuristics, see IMPLEMENTATION_PLAN.md A2).
RANKING_MIN_ELIGIBLE = 10     # query is ranking_metrics_valid only if eligible_count >= this
RANKING_MIN_RELEVANT = 1      # ... and relevant_count (relevance >= 2) >= this
RELEVANT_THRESHOLD = 2        # relevance label >= this counts as relevant
FEW_REQUIREMENTS_MIN = 3      # fewer required skills than this => fit capped
FEW_REQUIREMENTS_FIT_CAP = 0.79
FIT_WEIGHT = 0.7              # final_score = FIT_WEIGHT*fit + (1-FIT_WEIGHT)*rrf_norm; frozen after dev tuning
RRF_K = 60
RRF_POOL_SIZE = 50            # top-N of each retrieval list that enter fusion (pool is usually smaller)
EMBEDDER_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
MATCHER_VERSION = "m4-1"
FIT_WEIGHTS = {"required": 0.45, "preferred": 0.15, "project_alignment": 0.25, "soft_preference": 0.15}
PARTIAL_CREDIT = 0.5
SEARCH_PAGE_SIZE = 10
FIT_LABEL_THRESHOLDS = {"Strong": 0.8, "Good": 0.6, "Fair": 0.4}  # below Fair => Limited

# Query about the JOB's start date ("starting January"): a job that states no start date goes to
# needs_verification. This does NOT apply to "available from January" (the candidate's availability):
# there an unstated job start stays eligible. "allow" would keep unstated starts eligible for both.
UNSTATED_START_POLICY = "needs_verification"
