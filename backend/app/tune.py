"""Dev-only tuning of FIT_WEIGHT (final_score = w*fit + (1-w)*rrf_norm).

Reads the label file ONLY when you run it. Refuses if any dev row is blank. Never reads held-out rows.
Run from backend/:  python -m app.tune --split dev
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Optional

from . import config, fixtures
from .services import match as match_mod
from .services import search as search_mod
from .services.embed import get_embedder
from .services.gates import run_gates
from .services.intent import parse_intent
from .services.retrieve import JobIndex, query_text

GRID = [0.5, 0.6, 0.7, 0.8, 0.9]
OUT = config.REPO_ROOT / "evaluation" / "frozen_weights.json"


def ndcg_at_k(gains: list[float], k: int = 5) -> float:
    dcg = sum(g / math.log2(i + 2) for i, g in enumerate(gains[:k]))
    ideal = sum(g / math.log2(i + 2) for i, g in enumerate(sorted(gains, reverse=True)[:k]))
    return dcg / ideal if ideal else 0.0


def blank_rows(rows: list[dict], query_ids: set[str]) -> list[dict]:
    return [r for r in rows if r["query_id"] in query_ids and (not r["relevance"].strip() or not r["expected_eligibility"].strip())]


def evaluate_weight(w: float, queries: list[dict], relevance: dict, cands: dict, jobs, index: JobIndex) -> tuple[Optional[float], int]:
    """Mean NDCG@5 over ranking-valid dev queries (system-eligible >= RANKING_MIN_ELIGIBLE and >=1 relevant)."""
    scores = []
    for q in queries:
        cand, intent = cands[q["candidate_id"]], parse_intent(q["text"])
        gates = {g.job_id: g for g in run_gates(jobs, cand, intent)}
        pool = [j for j in jobs if gates[j.id].state.value == "eligible"]
        rel = {jid: int(v) for (qid, jid), v in relevance.items() if qid == q["id"]}
        if len(pool) < config.RANKING_MIN_ELIGIBLE or not any(rel.get(j.id, 0) >= config.RELEVANT_THRESHOLD for j in pool):
            continue
        retr = index.retrieve(query_text(intent, cand), [j.id for j in pool])
        idx = match_mod.EvidenceIndex(match_mod.build_evidence(cand))
        recs = {j.id: match_mod.build_record(j, cand, idx, intent, gates[j.id], retr.rrf_norm[j.id]) for j in pool}
        order = sorted(recs, key=lambda i: (recs[i].fit is None,
                                            -(w * (recs[i].fit or 0) + (1 - w) * retr.rrf_norm[i]), i))
        scores.append(ndcg_at_k([float(rel.get(i, 0)) for i in order]))
    return (sum(scores) / len(scores) if scores else None), len(scores)


def tune(split: str = "dev", out: Path = OUT, rows: Optional[list[dict]] = None) -> dict:
    if split != "dev":
        raise SystemExit("tuning is dev-only; held-out queries are never read")
    queries = [q for q in fixtures.load_queries() if q["split"] == "dev"]
    rows = rows if rows is not None else fixtures.relevance_rows()
    ids = {q["id"] for q in queries}
    blanks = blank_rows(rows, ids)
    if blanks:
        raise SystemExit(f"refusing to tune: {len(blanks)} dev label rows are blank")
    relevance = {(r["query_id"], r["job_id"]): r["relevance"] for r in rows if r["query_id"] in ids}
    cands = {c.id: c for c in fixtures.load_candidates()}
    jobs = search_mod.load_jobs()
    emb = get_embedder()
    index = JobIndex(jobs, emb)
    results = {w: evaluate_weight(w, queries, relevance, cands, jobs, index) for w in GRID}
    valid_n = max((n for _, n in results.values()), default=0)
    scored = {w: s for w, (s, _) in results.items() if s is not None}
    best = max(scored, key=lambda w: (round(scored[w], 6), -abs(w - config.FIT_WEIGHT))) if scored else config.FIT_WEIGHT
    note = ("kept default: no ranking-valid dev query" if not scored else
            "tied: default kept" if len({round(s, 6) for s in scored.values()}) == 1 else "grid best")
    if len({round(s, 6) for s in scored.values()}) == 1:
        best = config.FIT_WEIGHT
    rec = {"fit_weight": best, "default": config.FIT_WEIGHT, "grid": {str(w): s for w, (s, _) in results.items()},
           "ranking_valid_dev_queries": valid_n, "embedder": emb.describe(), "note": note, "split": "dev"}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    return rec


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="dev")
    print(json.dumps(tune(ap.parse_args().split), indent=2))
