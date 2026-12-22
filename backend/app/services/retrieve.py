"""M3 retrieval: BM25 + embedding cosine -> reciprocal rank fusion. Hard gates run BEFORE this module:
callers pass only the already-gated pool. Each stage is a separate function."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from typing import Optional

import numpy as np
from rank_bm25 import BM25Okapi

from .. import config
from ..schemas import Candidate, Intent, Job
from .embed import Embedder

_STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "for", "on", "with", "is", "are", "be", "as", "at",
         "by", "we", "you", "will", "per", "from", "this", "that", "it", "your"}


def tokenize(text: str) -> list[str]:
    toks = re.findall(r"[a-z0-9+#]+(?:[.\-][a-z0-9+#]+)*", text.lower())
    return [t for t in toks if t not in _STOP]


def job_document(j: Job) -> str:
    """Normalised title + skills + description (spec M3)."""
    skills = j.required_skills + [s for g in j.required_skill_groups for s in g.skills] + j.preferred_skills
    return f"{j.title}. {j.title}. {' '.join(skills)}. {j.description}"


def query_text(intent: Intent, candidate: Optional[Candidate] = None) -> str:
    """Intent query + soft role terms + the candidate's accepted skills (interests)."""
    terms = [t for c in intent.soft_preferences if isinstance(c.value, list) for t in c.value]
    interests = [s.name for s in candidate.skills if s.accepted_by_user] if candidate else []
    return " ".join([intent.query] + terms + interests)


def rank_of(scores: dict[str, float]) -> dict[str, int]:
    """1-based ranks, ties broken by id for determinism."""
    order = sorted(scores, key=lambda k: (-scores[k], k))
    return {k: i + 1 for i, k in enumerate(order)}


def rrf(ranks_lists: list[dict[str, int]], k: int = config.RRF_K, pool_size: int = config.RRF_POOL_SIZE) -> dict[str, float]:
    """Sum of 1/(k + rank) over each list; only the top `pool_size` of each list take part."""
    out: dict[str, float] = {}
    for ranks in ranks_lists:
        for jid, r in ranks.items():
            if r <= pool_size:
                out[jid] = out.get(jid, 0.0) + 1.0 / (k + r)
    return out


def normalize_rrf(rrf_scores: dict[str, float], ids: list[str]) -> dict[str, float]:
    """Min-max within the pool. All equal, or a single job => 1.0."""
    vals = [rrf_scores.get(i, 0.0) for i in ids]
    if not vals:
        return {}
    lo, hi = min(vals), max(vals)
    if len(ids) == 1 or math.isclose(lo, hi, abs_tol=1e-12):
        return {i: 1.0 for i in ids}
    return {i: (rrf_scores.get(i, 0.0) - lo) / (hi - lo) for i in ids}


@dataclass
class Retrieval:
    bm25: dict[str, float]
    cosine: dict[str, float]
    bm25_rank: dict[str, int]
    semantic_rank: dict[str, int]
    rrf: dict[str, float]
    rrf_norm: dict[str, float]

    def order(self, kind: str) -> list[str]:
        """kind: 'bm25' (O1) or 'rrf' (O2). O3 (hybrid + evidence) is built in search.py."""
        if kind == "bm25":
            return sorted(self.bm25, key=lambda i: self.bm25_rank[i])
        if kind == "rrf":
            return sorted(self.rrf_norm, key=lambda i: (-self.rrf.get(i, 0.0), self.bm25_rank[i], i))
        raise ValueError(kind)


class JobIndex:
    """BM25 statistics and embeddings are built once over ALL unique jobs; scoring is then restricted to
    the gated pool, and ranks are computed inside that pool."""

    def __init__(self, jobs: list[Job], embedder: Embedder):
        self.jobs = {j.id: j for j in jobs}
        self.ids = [j.id for j in jobs]
        self.embedder = embedder
        docs = [job_document(j) for j in jobs]
        self.bm25 = BM25Okapi([tokenize(d) for d in docs])
        self.emb = embedder.encode(docs)

    def retrieve(self, qtext: str, pool_ids: list[str]) -> Retrieval:
        idx = {i: n for n, i in enumerate(self.ids)}
        raw = self.bm25.get_scores(tokenize(qtext))
        q = self.embedder.encode([qtext])[0]
        bm = {i: float(raw[idx[i]]) for i in pool_ids}
        cs = {i: float(self.emb[idx[i]] @ q) for i in pool_ids}
        br, sr = rank_of(bm), rank_of(cs)
        fused = rrf([br, sr])
        return Retrieval(bm, cs, br, sr, fused, normalize_rrf(fused, pool_ids))


def paginate(ids: list[str], page: int, page_size: int = config.SEARCH_PAGE_SIZE) -> tuple[list[str], dict]:
    """Pagination over unique ids (callers guarantee uniqueness; asserted here)."""
    assert len(ids) == len(set(ids)), "duplicate ids in result list"
    page = max(1, page)
    start = (page - 1) * page_size
    return ids[start:start + page_size], {"page": page, "page_size": page_size, "total": len(ids),
                                          "pages": max(1, math.ceil(len(ids) / page_size))}
