"""Embedder robustness: dimension lookup works on old and new sentence-transformers; fallback is announced."""
import logging
import sys
import types

from app.services import embed


def _fake_st(model_cls):
    mod = types.ModuleType("sentence_transformers")
    mod.__version__ = "0.test"
    mod.SentenceTransformer = lambda model_id, device="cpu": model_cls()
    return mod


def test_dimension_uses_new_name_when_present(monkeypatch):
    class New:
        def get_embedding_dimension(self): return 7
        def get_sentence_embedding_dimension(self): raise AssertionError("old name must not be used")
    monkeypatch.setitem(sys.modules, "sentence_transformers", _fake_st(New))
    assert embed.SentenceTransformerEmbedder().dim == 7


def test_dimension_falls_back_to_old_name(monkeypatch):
    class Old:
        def get_sentence_embedding_dimension(self): return 5
    monkeypatch.setitem(sys.modules, "sentence_transformers", _fake_st(Old))
    assert embed.SentenceTransformerEmbedder().dim == 5


def test_auto_fallback_is_logged_with_reason_and_reported(monkeypatch, caplog):
    def boom(*a, **k): raise OSError("no model cache")
    monkeypatch.setattr(embed, "SentenceTransformerEmbedder", boom)
    monkeypatch.setattr(embed, "_CACHE", {})
    monkeypatch.setattr(embed, "_LAST", [None])
    monkeypatch.delenv("MATCHLAB_EMBEDDER", raising=False)
    with caplog.at_level(logging.WARNING, logger="uvicorn.error"):
        e = embed.get_embedder("auto")
    assert not e.is_real
    assert "using fallback stand-in embedder" in caplog.text and "no model cache" in caplog.text
    info = embed.active_embedder_info()
    assert info["is_real"] is False and "no model cache" in info["fallback_reason"]
