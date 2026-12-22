"""Metric and split-rule tests for app.evaluation. Tiny made-up inputs only: the label files are never read."""
import json
import math

import pytest

from app import evaluation as E

QUERIES = [{"id": "a1", "split": "dev"}, {"id": "a2", "split": "dev"}, {"id": "h1", "split": "heldout"}]


def test_ndcg_known_values():
    assert E.ndcg_at_k([3, 2, 1, 0]) == pytest.approx(1.0)
    gains = [0, 3]
    expect = (3 / math.log2(3)) / (3 / math.log2(2))
    assert E.ndcg_at_k(gains) == pytest.approx(expect)
    assert E.ndcg_at_k([0, 0, 0]) == 0.0


def test_ndcg_cutoff_and_external_ideal():
    assert E.ndcg_at_k([1, 1, 1], k=1) == pytest.approx(1.0)
    # a relevant item missing from the ranked list lowers the score when the ideal includes it
    assert E.ndcg_at_k([1, 0], k=2, ideal=[3, 1]) < E.ndcg_at_k([1, 0], k=2)


def test_precision_at_k():
    assert E.precision_at_k([3, 2, 1, 0, 2], k=5) == pytest.approx(3 / 5)
    assert E.precision_at_k([3, 0], k=5) == pytest.approx(0.5)       # short list: divide by what exists
    assert E.precision_at_k([], k=5) == 0.0
    assert E.precision_at_k([1, 1], k=2, threshold=1) == 1.0


def test_ranking_valid_rule():
    assert E.ranking_valid(10, 1)
    assert not E.ranking_valid(9, 5)
    assert not E.ranking_valid(20, 0)


def test_summarize():
    s = E.summarize([0.2, 0.6])
    assert s["mean"] == pytest.approx(0.4) and s["min"] == 0.2 and s["max"] == 0.6 and s["n"] == 2
    assert E.summarize([])["mean"] is None


def test_tuner_accepts_only_dev_ids():
    assert E.require_dev_only(["a1", "a2"], QUERIES) == ["a1", "a2"]
    with pytest.raises(ValueError, match="held-out"):
        E.require_dev_only(["a1", "h1"], QUERIES)
    with pytest.raises(ValueError, match="unknown"):
        E.require_dev_only(["zz"], QUERIES)
    with pytest.raises(ValueError):
        E.require_dev_only([], QUERIES)


def test_tune_fails_on_heldout_id_before_writing_anything(tmp_path):
    out = tmp_path / "f.json"
    with pytest.raises(ValueError, match="held-out"):
        E.tune(["a1", "h1"], out=out, queries=QUERIES)
    assert not out.exists()


def test_split_ids_and_real_queries_split_is_6_4():
    from app import fixtures
    qs = fixtures.load_queries()
    assert len(E.split_ids(qs, "dev")) == 6 and len(E.split_ids(qs, "heldout")) == 4
    assert not set(E.split_ids(qs, "dev")) & set(E.split_ids(qs, "heldout"))


def test_load_labels_filters_to_requested_queries_and_skips_duplicates():
    rows = [{"query_id": "a1", "job_id": "x", "relevance": "2", "expected_eligibility": "eligible", "notes": ""},
            {"query_id": "a1", "job_id": "dup", "relevance": "2", "expected_eligibility": "eligible", "notes": ""},
            {"query_id": "h1", "job_id": "x", "relevance": "3", "expected_eligibility": "excluded", "notes": ""}]
    lab = E.load_labels(["a1"], rows=rows, unique_ids={"x"})
    assert set(lab) == {"a1"}                       # the held-out query was never loaded
    assert lab["a1"].relevance == {"x": 2} and lab["a1"].skipped_duplicates == ["dup"]
    with pytest.raises(ValueError):
        E.load_labels(["a1"], rows=[{**rows[0], "relevance": ""}], unique_ids={"x"})


def test_heldout_needs_frozen_file(tmp_path, monkeypatch):
    monkeypatch.setattr(E, "FROZEN_PATH", tmp_path / "missing.json")
    with pytest.raises(FileNotFoundError):
        E.evaluate_split("heldout", [], {}, {"fit_weight": 0.7, "component_weights": E.COMPONENT_VARIANTS["default"]})


def test_use_weights_restores_config():
    from app import config
    before = (config.FIT_WEIGHT, dict(config.FIT_WEIGHTS))
    with E.use_weights(0.5, E.COMPONENT_VARIANTS["even"]):
        assert config.FIT_WEIGHT == 0.5
    assert (config.FIT_WEIGHT, config.FIT_WEIGHTS) == before


def test_grid_contains_defaults_and_is_small():
    g = E.config_grid()
    assert ("default", 0.7) in {(n, w) for n, w, _ in g}
    assert len(g) == 25
    for _, _, comps in g:
        assert set(comps) == set(E.COMPONENT_VARIANTS["default"])
