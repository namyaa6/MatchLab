"""Optional LLM provider interface. The app never needs a key: NullProvider returns None and the
rule-based parser is used. Any provider output is validated before use (see intent.parse_intent)."""
from __future__ import annotations

from typing import Optional, Protocol


class LLMProvider(Protocol):
    def extract_intent(self, query: str) -> Optional[dict]:
        """Return {"hard_constraints": [...], "soft_preferences": [...]} or None."""

    def rewrite_bullet(self, bullet: str, job_skills: list[str]) -> Optional[str]:
        """Optional: propose a reworded bullet. The tailoring validator checks it exactly like a rule-based edit."""


class NullProvider:
    def extract_intent(self, query: str) -> Optional[dict]:
        return None

    def rewrite_bullet(self, bullet: str, job_skills: list[str]) -> Optional[str]:
        return None


def default_provider() -> LLMProvider:
    return NullProvider()   # a Gemini adapter may be added later behind this function
