"""M8 skill gaps: denominator, supporting roles, missing vs unknown kept apart, groups count once, no market claims."""
import pytest
from fastapi.testclient import TestClient

from app import config, fixtures
from app.main import app
from app.services import gaps
from app.services.intent import parse_intent
from app.services.search import load_jobs

C = {c.id: c for c in fixtures.load_candidates()}
Q = {q["id"]: q["text"] for q in fixtures.load_queries()}
JOBS = load_jobs()
BY = {j.id: j for j in JOBS}


def gap(cid="synth_a", q="q01", cand=None, jobs=None):
    return gaps.compute_gaps(cand or C[cid], parse_intent(Q[q]), jobs or JOBS)


def all_items(g):
    return g["missing_confirmed"] + g["unknown"] + g["partial"]


def test_denominator_is_the_number_of_unique_eligible_jobs():
    g = gap()
    targets, summary = gaps.target_jobs(JOBS, C["synth_a"], parse_intent(Q["q01"]))
    assert g["denominator"] == len(targets) == summary["eligible_count"] == g["eligible_count"]
    assert len({j.id for j in targets}) == len(targets)
    assert all(e["denominator"] == g["denominator"] for e in all_items(g))


def test_each_gap_lists_its_supporting_roles_and_counts_match():
    g = gap()
    eligible = {j.id for j in gaps.target_jobs(JOBS, C["synth_a"], parse_intent(Q["q01"]))[0]}
    assert all_items(g)
    for e in all_items(g):
        assert e["required_count"] == len(e["required_in"]) and e["preferred_count"] == len(e["preferred_in"])
        assert e["required_count"] + e["preferred_count"] >= 1
        assert e["required_count"] <= g["denominator"] and e["preferred_count"] <= g["denominator"]
        for r in e["required_in"] + e["preferred_in"]:
            assert r["job_id"] in eligible and r["title"] and r["company"]
        ids = [r["job_id"] for r in e["required_in"]]
        assert len(ids) == len(set(ids))                                       # a role is counted once per gap


def test_supporting_roles_really_require_or_prefer_the_skill():
    g = gap()
    for e in g["unknown"] + g["partial"]:
        if e["kind"] != "single":
            continue
        for r in e["required_in"]:
            assert e["id"] in BY[r["job_id"]].required_skills
        for r in e["preferred_in"]:
            assert e["id"] in BY[r["job_id"]].preferred_skills


def test_needs_verification_and_excluded_jobs_are_never_targets():
    g = gap()
    nv_or_ex = {j.id for j in JOBS} - {j.id for j in gaps.target_jobs(JOBS, C["synth_a"], parse_intent(Q["q01"]))[0]}
    used = {r["job_id"] for e in all_items(g) for r in e["required_in"] + e["preferred_in"]}
    assert not used & nv_or_ex
    assert g["needs_verification_count"] > 0 and g["excluded_count"] > 0


def test_missing_is_only_what_the_user_confirmed_and_is_separate_from_unknown():
    base = gap("synth_a")
    assert base["missing_confirmed"] == []                                    # nothing confirmed yet
    unknown_ids = {e["id"] for e in base["unknown"]}
    assert unknown_ids
    victim = sorted(unknown_ids)[0] if "sql" not in unknown_ids else "sql"
    c = C["synth_a"].model_copy(update={"confirmed_missing_skills": [victim]})
    g = gap(cand=c)
    assert victim in {e["id"] for e in g["missing_confirmed"]}
    assert victim not in {e["id"] for e in g["unknown"]}
    assert all(e["state"] == "missing" for e in g["missing_confirmed"])
    assert all(e["state"] == "unknown" for e in g["unknown"])
    assert {e["id"] for e in g["unknown"]} == unknown_ids - {victim}


def test_unknown_never_claims_the_user_lacks_the_skill():
    for e in gap("redacted_real", "q01")["unknown"]:
        assert "do not have" not in e["explanation"] and "confirmed you" not in e["explanation"]
        assert e["state"] == "unknown"


def test_partial_reports_the_related_skill_it_relies_on():
    c = C["redacted_real"].model_copy(update={"skills": [s for s in C["redacted_real"].skills if s.name != "machine learning"],
                                              "certifications": []})
    g = gap(cand=c, q="q01")
    ml = [e for e in g["partial"] if e["id"] == "machine learning"]
    assert ml and ml[0]["matched_via"] and ml[0]["snippets"]


def test_any_of_group_is_one_requirement_and_members_are_not_double_counted():
    p03 = BY["p03"].model_copy(update={"eligible_grad_years": [], "start_window": None})     # make it eligible for the test
    jobs = [p03, BY["j01"]]
    grp = p03.required_skill_groups[0]
    cand = C["synth_b"].model_copy(update={"skills": [], "projects": [], "experience": [], "certifications": []})
    g = gaps.compute_gaps(cand, parse_intent("software internship"), jobs)
    groups = [e for e in all_items(g) if e["kind"] == "any_of"]
    assert len([e for e in groups if set(e["members"]) == set(grp.skills)]) == 1
    singles = {e["id"] for e in all_items(g) if e["kind"] == "single"}
    assert not (set(grp.skills) & singles) or set(grp.skills) & set(BY["j01"].required_skills + BY["j01"].preferred_skills)
    one = next(e for e in groups if set(e["members"]) == set(grp.skills))
    assert one["required_count"] == 1 and one["label"].startswith("Any one of")


def test_a_supported_requirement_is_not_a_gap_and_no_gap_when_everything_is_evidenced():
    g = gap("redacted_real", "q01")
    assert g["supported_count"] > 0
    listed = {e["id"] for e in all_items(g)}
    assert "python" not in listed


def test_scope_statement_has_no_market_or_applicant_claims():
    g = gap()
    assert "not a market-wide" in g["scope"] and "other applicants" in g["scope"]
    text = repr(g).lower()
    for banned in ("in demand", "most applicants", "top skill", "market share", "percentile", "hire probability"):
        assert banned not in text


def test_gaps_are_deterministic_and_versioned():
    a, b = gap(), gap()
    assert a == b and a["candidate_revision"] == 1 and a["matcher_version"] and a["intent_id"].startswith("intent_")


def test_insufficient_information_roles_are_counted_not_turned_into_gaps():
    blank = BY["j01"].model_copy(update={"id": "jx", "required_skills": [], "required_skill_groups": [], "preferred_skills": []})
    g = gaps.compute_gaps(C["synth_a"], parse_intent("internship"), [blank])
    assert g["denominator"] == 1 and g["insufficient_information_roles"] == 1 and all_items(g) == []


# ---------------- API + profile update recompute ----------------
@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "g.db")
    with TestClient(app) as c:
        yield c


def test_gaps_endpoint_needs_a_search_or_intent_id(client):
    assert client.get("/profiles/synth_a/gaps").status_code == 404
    assert client.get("/profiles/nobody/gaps").status_code == 404
    s = client.post("/search", json={"candidate_id": "synth_a", "query": Q["q01"]}).json()
    default = client.get("/profiles/synth_a/gaps").json()
    by_id = client.get("/profiles/synth_a/gaps", params={"intent_id": s["intent"]["id"]}).json()
    assert default == by_id and default["denominator"] == s["eligible_count"]
    assert client.get("/profiles/synth_a/gaps", params={"intent_id": "intent_nope"}).status_code == 404


def test_gaps_for_an_intent_other_than_the_current_search(client):
    client.post("/search", json={"candidate_id": "synth_a", "query": Q["q01"]})
    other = client.post("/intent", json={"query": Q["q03"]}).json()
    client.post("/search", json={"candidate_id": "synth_b", "query": Q["q03"]})             # stores that intent
    g = client.get("/profiles/synth_a/gaps", params={"intent_id": other["id"]}).json()
    assert g["intent_id"] == other["id"] and g["candidate_id"] == "synth_a"


def test_profile_update_recomputes_gaps(client):
    client.post("/search", json={"candidate_id": "synth_a", "query": Q["q01"]})
    before = client.get("/profiles/synth_a/gaps").json()
    target = before["unknown"][0]["id"]
    r = client.patch("/profiles/synth_a", json={"expected_revision": 1, "confirm_missing": [target]}).json()
    assert r["gaps"]["candidate_revision"] == 2
    assert target in {e["id"] for e in r["gaps"]["missing_confirmed"]} and target not in {e["id"] for e in r["gaps"]["unknown"]}
    assert client.get("/profiles/synth_a/gaps").json() == r["gaps"]
    r2 = client.patch("/profiles/synth_a", json={"expected_revision": 2, "unconfirm_missing": [target], "add_skills": [target]}).json()
    assert target not in {e["id"] for e in r2["gaps"]["unknown"] + r2["gaps"]["missing_confirmed"]}
    assert r2["gaps"]["candidate_revision"] == 3


def test_noop_save_does_not_recompute_gaps(client):
    client.post("/search", json={"candidate_id": "synth_a", "query": Q["q01"]})
    assert client.patch("/profiles/synth_a", json={"expected_revision": 1}).json()["gaps"] is None
