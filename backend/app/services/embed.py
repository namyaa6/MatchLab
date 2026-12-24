"""Embedder interface. The real model is sentence-transformers; a deterministic hashing embedder exists
only for offline tests/dev and is always labelled as a fallback in any output that records the embedder."""
from __future__ import annotations

import hashlib
import logging
import os
import re
from typing import Optional, Protocol

import numpy as np

from .. import config


class Embedder(Protocol):
    name: str
    is_real: bool

    def encode(self, texts: list[str]) -> np.ndarray: ...
    def describe(self) -> dict: ...


class HashingEmbedder:
    """Signed hashing of word unigrams+bigrams, L2-normalised. Deterministic, no downloads. NOT semantic."""
    is_real = False

    def __init__(self, dim: int = 512, reason: Optional[str] = None):
        self.dim, self.name, self.reason = dim, f"hashing-{dim}", reason

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            toks = re.findall(r"[a-z0-9+#]+", t.lower())
            for g in toks + [f"{a}_{b}" for a, b in zip(toks, toks[1:])]:
                h = int.from_bytes(hashlib.blake2b(g.encode(), digest_size=8).digest(), "big")
                out[i, h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
            n = np.linalg.norm(out[i])
            if n:
                out[i] /= n
        return out

    def describe(self) -> dict:
        return {"name": self.name, "model_id": None, "version": "1", "dim": self.dim, "is_real": False,
                "fallback_reason": self.reason or "requested"}


class SentenceTransformerEmbedder:
    is_real = True

    def __init__(self, model_id: str = config.EMBEDDER_MODEL):
        import sentence_transformers
        self._st = sentence_transformers
        self.model = sentence_transformers.SentenceTransformer(model_id, device="cpu")
        self.model_id, self.name = model_id, model_id.split("/")[-1]
        # newer versions renamed the method; support both
        get_dim = getattr(self.model, "get_embedding_dimension", None) or self.model.get_sentence_embedding_dimension
        self.dim = get_dim()

    def encode(self, texts: list[str]) -> np.ndarray:
        return np.asarray(self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False),
                          dtype=np.float32)

    def describe(self) -> dict:
        return {"name": self.name, "model_id": self.model_id, "version": self._st.__version__,
                "dim": int(self.dim), "is_real": True, "fallback_reason": None}


log = logging.getLogger("uvicorn.error")   # shows in the uvicorn console at startup/search time
_CACHE: dict[str, Embedder] = {}
_LAST: list[Optional[Embedder]] = [None]


def get_embedder(mode: Optional[str] = None) -> Embedder:
    """mode: 'real' (raise if unavailable), 'fallback', or 'auto' (real if it loads, else fallback).
    Default comes from MATCHLAB_EMBEDDER (default 'auto')."""
    mode = (mode or os.environ.get("MATCHLAB_EMBEDDER") or "auto").lower()
    if mode in _CACHE:
        return _CACHE[mode]
    if mode == "fallback":
        emb: Embedder = HashingEmbedder()
        log.info("Embedder: using fallback stand-in embedder (requested with MATCHLAB_EMBEDDER=fallback)")
    else:
        try:
            emb = SentenceTransformerEmbedder()
            log.info("Embedder: using real model %s", emb.model_id)
        except Exception as e:  # missing package, no network/model cache, ...
            if mode == "real":
                raise
            reason = f"{type(e).__name__}: {str(e)[:120]}"
            emb = HashingEmbedder(reason=reason)
            log.warning("Embedder: using fallback stand-in embedder (the real model could not be loaded: %s). "
                        "Search still works but matching is NOT semantic.", reason)
    _CACHE[mode] = emb
    _LAST[0] = emb
    return emb


def active_embedder_info() -> Optional[dict]:
    """What the most recently loaded embedder is, or None if none has loaded yet. Never loads a model."""
    return _LAST[0].describe() if _LAST[0] is not None else None
