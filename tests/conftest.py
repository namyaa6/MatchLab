import os
import sys
from pathlib import Path

# Make `app` importable even when pytest is launched from another directory.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.pop("GEMINI_API_KEY", None)  # tests must never depend on an LLM key

# Unit tests never download or run the real embedding model (deterministic, offline).
os.environ["MATCHLAB_EMBEDDER"] = "fallback"
