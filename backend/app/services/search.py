"""Search pipeline: intent -> HARD GATES -> hybrid retrieval over the gated pool -> evidence matcher -> rank.

Only eligible jobs form the ranked feed. needs_verification jobs are returned as a separate group (ranked
inside their own pool). Excluded jobs are counted by reason and never scored."""
from __future__ import annotations

from functools import lru_cache
from typing import Optional

from .. import config, fixtures
from ..models import EligibilityState
from ..schemas import Candidate, Intent, Job, MatchRecord
from . import gates as gate_mod
from .embed import Embedder, get_embedder
from .intent import parse_intent
from .match import EvidenceIndex, build_evidence, build_record
from .normalize import normalize_all
from .retrieve import JobIndex, paginate, query_text

ORDERINGS = ("bm25", "rrf", "final")   # O1 BM25 only, O2 hybrid RRF, O3 hybrid + evidence (final_score)


@lru_cache(maxsize=1)
def load_jobs() -> list[Job]:
    return normalize_all(fixtures.load_raw_postings())[0]


@lru_cache(maxsize=4)
def _index(embedder_key: str) -> JobIndex:
    return JobIndex(load_jobs(), get_embedder(embedder_key))


def _final_order(recs: dict[str, MatchRecord], retr) -> list[str]:
    scored = [i for i, r in recs.items() if r.score is not None]
    unscored = [i for i, r in recs.items() if r.score is None]
    scored.sort(key=lambda i: (-recs[i].score, -(recs[i].fit or 0), i))
    unscored.sort(key=lambda i: (-retr.rrf_norm.get(i, 0.0), i))      # Insufficient information: after all scored
    return scored + unscored


def rank_group(jobs: list[Job], cand: Candidate, intent: Intent, gates: dict, index: JobIndex,
               idx: EvidenceIndex, ordering: str = "final") -> list[dict]:
    """Rank one gated group. Returns hits ordered by `ordering`."""
    if not jobs:
        return []
    ids = [j.id for j in jobs]
    retr = index.retrieve(query_text(intent, cand), ids)
    recs = {j.id: build_record(j, cand, idx, intent, gates[j.id], retr.rrf_norm[j.id]) for j in jobs}
    order = _final_order(recs, retr) if ordering == "final" else retr.order(ordering)
    by = {j.id: j for j in jobs}
    return [{"rank": n + 1, "job": by[i], "record": recs[i], "bm25": retr.bm25[i], "cosine": retr.cosine[i],
             "bm25_rank": retr.bm25_rank[i], "semantic_rank": retr.semantic_rank[i], "rrf": retr.rrf.get(i, 0.0),
             "notes": [r.code for r in gates[i].reasons if r.severity == gate_mod.NOTE],
             "verify": [r.code for r in gates[i].reasons if r.severity == gate_mod.VERIFY]}
            for n, i in enumerate(order)]


def search(cand: Candidate, query: str, page: int = 1, page_size: int = config.SEARCH_PAGE_SIZE,
           ordering: str = "final", embedder: Optional[str] = None, jobs: Optional[list[Job]] = None,
           intent: Optional[Intent] = None) -> dict:
    if ordering not in ORDERINGS:
        raise ValueError(f"ordering must be one of {ORDERINGS}")
    jobs = jobs if jobs is not None else load_jobs()
    same_corpus = [j.id for j in jobs] == [j.id for j in load_jobs()]   # freshness overlays do not change the text index
    index = _index(embedder or "") if same_corpus else JobIndex(jobs, get_embedder(embedder))
    intent = intent or parse_intent(query)
    gates = {g.job_id: g for g in gate_mod.run_gates(jobs, cand, intent)}      # 1. hard gates FIRST
    summary = gate_mod.summarize(list(gates.values()))
    pools = {s: [j for j in jobs if gates[j.id].state == s] for s in EligibilityState}
    idx = EvidenceIndex(build_evidence(cand))
    eligible = rank_group(pools[EligibilityState.eligible], cand, intent, gates, index, idx, ordering)
    verify = rank_group(pools[EligibilityState.needs_verification], cand, intent, gates, index, idx, ordering)
    page_ids, pg = paginate([h["job"].id for h in eligible], page, page_size)
    by = {h["job"].id: h for h in eligible}
    excluded = [{"job": j, "reasons": [r.code for r in gates[j.id].reasons if r.severity == gate_mod.EXCLUDE],
                 "details": {r.code: r.detail for r in gates[j.id].reasons if r.severity == gate_mod.EXCLUDE and r.code == "company_mismatch" and r.detail}}
                for j in pools[EligibilityState.excluded]]
    return {"intent": intent, "ordering": ordering, "excluded": excluded, "embedder": index.embedder.describe(),
            "eligible_count": summary["eligible_count"], "needs_verification_count": summary["needs_verification_count"],
            "excluded_count": summary["excluded_count"], "excluded_by_reason": summary["excluded_by_reason"],
            "total_unique_jobs": summary["total"], "pagination": pg,
            "results": [by[i] for i in page_ids], "needs_verification": verify,
            "evidence": {e.id: e for e in idx.by_id.values()}}
