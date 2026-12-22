"""M3: BM25 + embeddings + RRF, with hard gates applied before ranking. Fallback embedder (offline)."""
import math
import os

import pytest
from fastapi.testclient import TestClient

from app import config, fixtures
from app.main import app
from app.models import EligibilityState as S
from app.services import gates, search as search_mod
from app.services.embed import HashingEmbedder, get_embedder
from app.services.intent import parse_intent
from app.services.retrieve import (JobIndex, normalize_rrf, paginate, query_text, rank_of, rrf, tokenize)

JOBS = search_mod.load_jobs()
C = {c.id: c for c in fixtures.load_candidates()}
Q = {q["id"]: q["text"] for q in fixtures.load_queries()}


# ---------------- each stage in isolation ----------------
def test_rrf_uses_k_60_and_sums_reciprocal_ranks():
    assert config.RRF_K == 60
    a, b = {"x": 1, "y": 2, "z": 3}, {"z": 1, "x": 2, "y": 3}
    out = rrf([a, b])
    assert out["x"] == pytest.approx(1 / 61 + 1 / 62)
    assert out["z"] == pytest.approx(1 / 63 + 1 / 61)
    assert out["y"] == pytest.approx(1 / 62 + 1 / 63)


def test_rrf_pool_size_cuts_each_list():
    out = rrf([{"x": 1, "y": 2, "z": 3}], pool_size=2)
    assert set(out) == {"x", "y"}


def test_rank_of_is_deterministic_on_ties():
    assert rank_of({"b": 1.0, "a": 1.0, "c": 2.0}) == {"c": 1, "a": 2, "b": 3}


def test_rrf_norm_is_minmax_and_degenerate_pools_give_one():
    n = normalize_rrf({"a": 0.03, "b": 0.01, "c": 0.02}, ["a", "b", "c"])
    assert n == {"a": 1.0, "b": 0.0, "c": pytest.approx(0.5)}
    assert normalize_rrf({"a": 0.02, "b": 0.02}, ["a", "b"]) == {"a": 1.0, "b": 1.0}   # all equal
    assert normalize_rrf({"a": 0.02}, ["a"]) == {"a": 1.0}                                # one job
    assert normalize_rrf({}, []) == {}


def test_tokenizer_keeps_tech_tokens():
    assert tokenize("Node.js and C++ with scikit-learn") == ["node.js", "c++", "scikit-learn"]


def test_hashing_embedder_is_deterministic_unit_norm_and_labelled_fallback():
    e = HashingEmbedder()
    v1, v2 = e.encode(["python machine learning"]), e.encode(["python machine learning"])
    assert (v1 == v2).all() and math.isclose(float((v1[0] ** 2).sum()), 1.0, rel_tol=1e-5)
    d = e.describe()
    assert d["is_real"] is False and d["fallback_reason"] and d["name"].startswith("hashing")


def test_unit_tests_run_on_the_fallback_embedder():
    assert get_embedder().is_real is False and os.environ["MATCHLAB_EMBEDDER"] == "fallback"


@pytest.mark.skipif(os.environ.get("MATCHLAB_TEST_REAL") != "1", reason="set MATCHLAB_TEST_REAL=1 to load the real model")
def test_real_embedder_loads_and_is_semantic():
    e = get_embedder("real")
    assert e.is_real and e.describe()["version"]
    v = e.encode(["machine learning intern", "ML engineer internship", "wedding photographer"])
    assert v[0] @ v[1] > v[0] @ v[2]


def test_index_scores_only_the_pool_and_bm25_prefers_matching_jobs():
    idx = JobIndex(JOBS, HashingEmbedder())
    pool = ["j45", "j46", "j51", "j43"]
    r = idx.retrieve("frontend react typescript internship", pool)
    assert set(r.bm25) == set(r.cosine) == set(r.rrf_norm) == set(pool)
    assert r.bm25_rank["j45"] < r.bm25_rank["j51"] and r.bm25_rank["j46"] < r.bm25_rank["j43"]
    assert r.semantic_rank["j45"] < r.semantic_rank["j51"]
    assert set(r.order("bm25")) == set(r.order("rrf")) == set(pool)


def test_query_representation_uses_intent_and_candidate_interests():
    it = parse_intent(Q["q02"])
    t = query_text(it, C["synth_a"])
    assert "starting January" in t and "python" in t and "pytorch" in t       # intent + soft terms + accepted skills


def test_pagination_has_no_duplicates_and_covers_everything():
    ids = [f"j{i}" for i in range(23)]
    seen = []
    for p in (1, 2, 3, 4):
        page, meta = paginate(ids, p, 10)
        seen += page
    assert seen == ids and meta["pages"] == 3 and meta["total"] == 23
    with pytest.raises(AssertionError):
        paginate(["a", "a"], 1)


# ---------------- gates before ranking ----------------
def _gate_states(qid, cand):
    it = parse_intent(Q[qid])
    return {g.job_id: g.state for g in gates.run_gates(JOBS, C[cand], it)}


@pytest.mark.parametrize("qid,cand", [("q01", "synth_a"), ("q05", "synth_b"), ("q10", "redacted_real")])
def test_only_gated_jobs_are_ranked_and_excluded_never_appear(qid, cand):
    st = _gate_states(qid, cand)
    r = search_mod.search(C[cand], Q[qid], page_size=100)
    ranked = {h["job"].id for h in r["results"]}
    verify = {h["job"].id for h in r["needs_verification"]}
    assert ranked == {i for i, s in st.items() if s == S.eligible}
    assert verify == {i for i, s in st.items() if s == S.needs_verification}
    assert not ranked & verify
    assert r["eligible_count"] == len(ranked) and r["needs_verification_count"] == len(verify)
    assert r["eligible_count"] + r["needs_verification_count"] + r["excluded_count"] == r["total_unique_jobs"] == len(JOBS)


def test_eligible_count_is_reported_with_exclusion_reasons():
    r = search_mod.search(C["synth_a"], Q["q01"])
    assert r["eligible_count"] == 10 and r["excluded_by_reason"]["closed"] == 6
    assert r["pagination"]["total"] == 10


def test_three_orderings_rank_the_same_gated_set_under_identical_gates():
    sets, orders = {}, {}
    for o in search_mod.ORDERINGS:
        r = search_mod.search(C["synth_a"], Q["q01"], ordering=o, page_size=100)
        orders[o] = [h["job"].id for h in r["results"]]
        sets[o] = set(orders[o])
        assert [h["rank"] for h in r["results"]] == list(range(1, len(orders[o]) + 1))
    assert sets["bm25"] == sets["rrf"] == sets["final"]
    assert len(set(map(tuple, orders.values()))) >= 2          # the orderings are genuinely different stages


def test_unknown_ordering_is_rejected():
    with pytest.raises(ValueError):
        search_mod.search(C["synth_a"], Q["q01"], ordering="magic")


def test_final_score_blends_fit_and_normalised_rrf_and_label_ignores_rrf():
    r = search_mod.search(C["synth_a"], Q["q02"], page_size=100)
    scored = [h["record"] for h in r["results"] if h["record"].score is not None]
    assert scored
    for rec in scored:
        assert rec.score == pytest.approx(0.7 * rec.fit + 0.3 * rec.rrf_norm, abs=1e-5)
    assert [x.score for x in scored] == sorted((x.score for x in scored), reverse=True)


def test_insufficient_information_jobs_sort_after_every_scored_job():
    by = {j.id: j for j in JOBS}
    blank = by["j01"].model_copy(update={"id": "jx", "title": "Growth Analytics Intern", "required_skills": [],
                                         "required_skill_groups": [], "preferred_skills": []})
    pool = [by["j01"], by["j41"], by["j44"], blank]
    r = search_mod.search(C["synth_a"], Q["q01"], jobs=pool, page_size=100)
    ids = [h["job"].id for h in r["results"]]
    assert set(ids) == {"j01", "j41", "j44", "jx"} and ids[-1] == "jx"
    last = r["results"][-1]["record"]
    assert last.fit_label.value == "Insufficient information" and last.score is None and last.fit is None
    assert all(h["record"].score is not None for h in r["results"][:-1])


def test_single_job_pool_gets_rrf_norm_one():
    j = next(x for x in JOBS if x.id == "j01")
    r = search_mod.search(C["synth_a"], Q["q01"], jobs=[j])
    rec = r["results"][0]["record"]
    assert rec.rrf_norm == 1.0 and rec.score == pytest.approx(0.7 * rec.fit + 0.3, abs=1e-5)


def test_search_is_deterministic():
    a = search_mod.search(C["synth_a"], Q["q01"], page_size=100)
    b = search_mod.search(C["synth_a"], Q["q01"], page_size=100)
    assert [(h["job"].id, h["record"].id, h["record"].score) for h in a["results"]] == \
           [(h["job"].id, h["record"].id, h["record"].score) for h in b["results"]]


def test_result_records_cite_the_embedder_that_ran():
    r = search_mod.search(C["synth_a"], Q["q01"])
    assert r["embedder"]["is_real"] is False and r["embedder"]["fallback_reason"]


# ---------------- API ----------------
@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "s.db")
    with TestClient(app) as c:
        yield c


def test_candidates_endpoint(client):
    ids = {c["id"] for c in client.get("/candidates").json()}
    assert ids == {"synth_a", "synth_b", "redacted_real"}


def test_search_endpoint_returns_ranked_eligible_with_counts_and_evidence(client):
    r = client.post("/search", json={"candidate_id": "synth_a", "query": Q["q01"], "page_size": 100}).json()
    assert r["eligible_count"] == len(r["results"]) == 10 and r["needs_verification_count"] == 8
    assert r["embedder"]["is_real"] is False
    top = r["results"][0]
    assert top["record"]["fit_label"] and top["explanation"] and top["job"]["id"]
    assert all(h["record"]["eligibility_state"] == "eligible" for h in r["results"])
    assert all(h["record"]["eligibility_state"] == "needs_verification" for h in r["needs_verification"])
    assert any(m["snippets"] for h in r["results"] for m in h["record"]["requirement_matches"])


def test_search_endpoint_pagination_and_errors(client):
    body = {"candidate_id": "synth_a", "query": Q["q01"], "page_size": 3}
    p1, p2 = (client.post("/search", json={**body, "page": n}).json() for n in (1, 2))
    ids1, ids2 = [h["job"]["id"] for h in p1["results"]], [h["job"]["id"] for h in p2["results"]]
    assert len(ids1) == 3 and not set(ids1) & set(ids2) and p1["pagination"]["pages"] >= 2
    assert client.post("/search", json={**body, "candidate_id": "nobody"}).status_code == 404
    assert client.post("/search", json={**body, "ordering": "x"}).status_code == 422
