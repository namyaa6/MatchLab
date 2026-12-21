"""Central configuration. No secrets in code; everything optional comes from the environment."""
from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "data"
FIXTURES_DIR = DATA_DIR / "fixtures"
LABELS_DIR = DATA_DIR / "labels"
DB_PATH = Path(os.environ.get("MATCHLAB_DB", REPO_ROOT / "backend" / "matchlab.db"))

# Optional. The app must work fully without it.
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY") or None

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
FIT_LABEL_THRESHOLDS = {"Strong": 0.8, "Good": 0.6, "Fair": 0.4}  # below Fair => Limited
