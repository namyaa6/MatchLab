"""Phase 5 backend: editable chips (suggested vs confirmed), per-match constraint results, tidy explanations."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import config, fixtures
from app.main import app
from app.schemas import Constraint
from app.services import intent as intent_mod
from app.services.intent import build_intent, parse_intent, validate_constraint
from app.services.match import explain

ROOT = Path(__file__).resolve().parents[1]
Q = "paid AI internship remote India"


def chips(query=Q, confirm=()):
    i = parse_intent(query)
    hard = [c.model_copy(update={"confirmed_by_user": c.key in confirm}) for c in i.hard_constraints]
    return hard, i.soft_preferences


def payload(hard, soft):
    return {"hard_constraints": [c.model_dump(mode="json") for c in hard], "soft_preferences": [c.model_dump(mode="json") for c in soft]}


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "c.db")
    with TestClient(app) as c:
        yield c


def search(client, hard, soft, cid="synth_a", query=Q, **kw):
    r = client.post("/search", json={"candidate_id": cid, "query": query, "page_size": 100, "intent": payload(hard, soft), **kw})
    assert r.status_code == 200, r.text
    return r.json()


# ---------------- build_intent ----------------
def test_only_confirmed_hard_constraints_become_gates():
    hard, soft = chips(confirm={"pay"})
    intent, suggested = build_intent(Q, hard, soft)
    assert [c.key for c in intent.hard_constraints] == ["pay"]
    assert {c.key for c in suggested} == {c.key for c in hard} - {"pay"} and all(not c.confirmed_by_user for c in suggested)


def test_nothing_confirmed_means_no_gates_at_all():
    hard, soft = chips()
    intent, suggested = build_intent(Q, hard, soft)
    assert intent.hard_constraints == [] and len(suggested) == len(hard) >= 3


def test_hash_covers_what_is_applied_so_records_never_collide():
    a, _ = build_intent(Q, *chips(confirm={"pay"}))
    b, _ = build_intent(Q, *chips(confirm={"pay", "type"}))
    c, _ = build_intent(Q, *chips())
    assert len({a.canonical_hash, b.canonical_hash, c.canonical_hash}) == 3
    full = intent_mod.confirm(parse_intent(Q))
    assert build_intent(Q, full.hard_constraints, full.soft_preferences)[0].canonical_hash == parse_intent(Q).canonical_hash


@pytest.mark.parametrize("c", [
    Constraint(key="salary", value=1), Constraint(key="type", value="gig"), Constraint(key="pay", value="unpaid"),
    Constraint(key="min_pay", value={"amount": -5, "currency": "INR", "period": "month"}),
    Constraint(key="min_pay", value={"amount": 100, "currency": "EUR", "period": "month"}),
    Constraint(key="location", value={"any_of": []}), Constraint(key="location", value={"any_of": [{"city": None, "work_mode": None, "region": "India"}]}),
    Constraint(key="start_month", value="January"), Constraint(key="start_month", value="2027-13"),
    Constraint(key="role_terms", value=["python"], hard=True), Constraint(key="type", value="internship", hard=False),
    Constraint(key="role_terms", value=[], hard=False),
])
def test_invalid_chips_are_rejected(c):
    with pytest.raises(ValueError):
        validate_constraint(c)


def test_valid_edited_chips_pass():
    ok = [Constraint(key="type", value="contract"), Constraint(key="min_pay", value={"amount": 15000, "currency": "INR", "period": None}),
          Constraint(key="location", value={"any_of": [{"city": "Pune", "work_mode": None, "region": None}, {"city": None, "work_mode": "remote", "region": "India"}]}),
          Constraint(key="start_month", value="2027-02"), Constraint(key="role_terms", value=["nlp"], hard=False)]
    for c in ok:
        validate_constraint(c)


# ---------------- API ----------------
def test_unconfirmed_chips_do_not_filter_and_are_reported_as_suggested(client):
    hard, soft = chips()
    none = search(client, hard, soft)
    assert none["intent"]["hard_constraints"] == [] and {c["key"] for c in none["suggested_not_applied"]} == {c.key for c in hard}
    confirmed = search(client, *chips(confirm={"pay", "type", "location", "min_pay"}))
    assert none["eligible_count"] + none["needs_verification_count"] > confirmed["eligible_count"] + confirmed["needs_verification_count"]
    assert confirmed["suggested_not_applied"] == []
    assert none["excluded_count"] <= confirmed["excluded_count"]


def test_confirming_pay_alone_rules_out_unpaid_roles(client):
    r_off = search(client, *chips())
    r_pay = search(client, *chips(confirm={"pay"}))
    ids_off = {h["job"]["id"] for h in r_off["results"]}
    ids_pay = {h["job"]["id"] for h in r_pay["results"]}
    assert "j04" in ids_off and "j04" not in ids_pay                           # j04 is the unpaid fixture
    assert any("unpaid" in x["reasons"] for x in r_pay["excluded"])


def test_editing_a_chip_changes_the_result_and_removing_one_removes_the_effect(client):
    q1 = next(q["text"] for q in fixtures.load_queries() if q["id"] == "q01")
    hard, soft = chips(q1, confirm={"type", "pay", "min_pay", "location"})
    assert "min_pay" in {c.key for c in hard}
    base = search(client, hard, soft, query=q1)
    edited = [c.model_copy(update={"value": {**c.value, "amount": 90000}}) if c.key == "min_pay" else c for c in hard]
    higher = search(client, edited, soft, query=q1)
    assert higher["eligible_count"] <= base["eligible_count"] and higher["intent"]["id"] != base["intent"]["id"]
    removed = search(client, [c for c in hard if c.key != "min_pay"], soft, query=q1)
    assert "min_pay" not in {c["key"] for c in removed["intent"]["hard_constraints"]}
    assert removed["eligible_count"] + removed["needs_verification_count"] >= base["eligible_count"] + base["needs_verification_count"]


def test_invalid_chip_payload_is_a_422_with_a_plain_message(client):
    bad = Constraint(key="type", value="gig", confirmed_by_user=True)
    r = client.post("/search", json={"candidate_id": "synth_a", "query": Q, "intent": payload([bad], [])})
    assert r.status_code == 422 and "internship" in r.json()["detail"]


def test_text_only_search_still_applies_the_query_as_written(client):
    a = client.post("/search", json={"candidate_id": "synth_a", "query": Q, "page_size": 100}).json()
    b = search(client, *chips(confirm={c.key for c in parse_intent(Q).hard_constraints}))
    assert a["intent"]["id"] == b["intent"]["id"] and a["eligible_count"] == b["eligible_count"] and a["suggested_not_applied"] == []


def test_profile_save_recomputes_with_the_users_chips_not_the_query_text(client):
    first = search(client, *chips(confirm={"pay"}))
    r = client.patch("/profiles/synth_a", json={"expected_revision": 1, "add_skills": ["rust"]}).json()
    assert r["search"]["intent"]["id"] == first["intent"]["id"]
    assert [c["key"] for c in r["search"]["intent"]["hard_constraints"]] == ["pay"]


def test_excluded_list_matches_the_count_and_always_has_a_reason(client):
    r = search(client, *chips(confirm={"pay", "type", "location"}))
    assert len(r["excluded"]) == r["excluded_count"] > 0
    assert all(x["reasons"] and x["job"]["title"] for x in r["excluded"])


def test_match_detail_has_constraint_results_and_posting_checks(client):
    r = search(client, *chips(confirm={"pay", "type", "location"}))
    hit = r["results"][0]
    m = client.get(f"/matches/{hit['record']['id']}").json()
    g = m["gate"]
    assert g["state"] == "eligible" and {c["key"] for c in g["constraints"]} == {"pay", "type", "location"}
    assert all(c["status"] == "met" for c in g["constraints"])
    assert m["weights"] == {"fit": config.FIT_WEIGHT, "retrieval": pytest.approx(1 - config.FIT_WEIGHT)}
    assert g["query"] == Q
    nv = r["needs_verification"][0]
    gn = client.get(f"/matches/{nv['record']['id']}").json()["gate"]
    assert any(c["status"] == "needs_check" and c["reasons"] for c in gn["constraints"])


def test_match_detail_without_a_stored_intent_still_works(client):
    r = search(client, *chips())
    m = client.get(f"/matches/{r['results'][0]['record']['id']}").json()
    assert m["gate"]["constraints"] == [] and m["gate"]["state"] == "eligible"


# ---------------- tidy explanations ----------------
def test_explanation_puts_each_fact_on_its_own_line_with_no_run_together_sentences():
    from app.services.search import search as run
    c = next(x for x in fixtures.load_candidates() if x.id == "redacted_real")
    for h in run(c, "python machine learning internship", page_size=100)["results"][:20]:
        lines = explain(h["record"])
        assert not any(re.search(r"[.%]\s*[A-Z]|[a-z]\.[A-Z]", l.rstrip(".")) and l.count(". ") > 1 for l in lines[:6])
        if h["record"].fit is not None:
            assert lines[0].startswith("Fit score ") and any(l.startswith("Fit label: ") for l in lines)
            assert any("of the requirements have no evidence" in l for l in lines) == bool(h["record"].unknown_coverage)
            assert not any(l.startswith("0%") for l in lines)
            assert not any("Label " in l and "Unknown coverage" in l for l in lines)
        assert not any(re.search(r"'p\d+'|'e\d+'", l) for l in lines)           # titles, never internal ids


# ---------------- every reason code the backend can emit has plain-language text in the UI ----------------
def test_every_gate_code_has_a_plain_language_message_in_the_frontend():
    src = (ROOT / "backend" / "app" / "services" / "gates.py").read_text(encoding="utf-8")
    src += (ROOT / "backend" / "app" / "eligibility.py").read_text(encoding="utf-8")
    codes = set(re.findall(r'Reason\("([a-z_]+)"', src)) | set(re.findall(r'return [\w.]+, "([a-z_]+)"', src))
    codes = {c for c in codes if not c.endswith("_")}      # prefixes of built codes, listed explicitly below
    codes |= {"freshness_verified_active", "freshness_unknown", "freshness_check_error"}
    ui = (ROOT / "frontend" / "src" / "lib" / "reasons.ts").read_text(encoding="utf-8")
    missing = sorted(c for c in codes if not re.search(rf"\b{c}\b\s*:", ui))
    assert not missing, f"no plain-language text for: {missing}"
