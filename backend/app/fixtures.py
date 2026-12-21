"""Load and validate fixtures and label files. Template files (*template*) are ignored."""
from __future__ import annotations

import csv
import json
from pathlib import Path

from . import config
from .schemas import Candidate, RawPosting


def _json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def load_raw_postings() -> list[RawPosting]:
    out: list[RawPosting] = []
    for name in ("jobs_synthetic.json", "jobs_public.json"):
        p = config.FIXTURES_DIR / name
        if p.exists():
            out += [RawPosting(**r) for r in _json(p)]
    ids = [r.id for r in out]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate raw posting ids")
    return out


def load_candidates() -> list[Candidate]:
    d = config.FIXTURES_DIR / "candidates"
    return [Candidate(**_json(p)) for p in sorted(d.glob("*.json")) if "template" not in p.name]


def load_queries() -> list[dict]:
    return _json(config.LABELS_DIR / "queries.json")


def load_expected_fields() -> dict[str, dict]:
    return _json(config.LABELS_DIR / "expected_fields.json")


def read_csv(name: str) -> list[dict]:
    with (config.LABELS_DIR / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def relevance_rows() -> list[dict]:
    return read_csv("relevance_to_fill.csv")


def evidence_rows() -> list[dict]:
    return read_csv("expected_evidence_to_fill.csv")
