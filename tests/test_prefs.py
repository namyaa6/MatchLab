"""Phase 5a: saved search preferences. Stored apart from the profile, suggested (never applied) until confirmed."""
import json

import pytest
from fastapi.testclient import TestClient

from app import config
from app.db import connect
from app.main import app
from app.schemas import Constraint
from app.services import gates, prefs as P
from app.services.intent import build_intent, parse_intent
from app.ingest import load_jobs

Q = "paid AI internship remote India"


@pytest.fixture()
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "p.db")
    monkeypatch.setattr(config, "COMPANY_ATTRS_PATH", tmp_path / "company_attributes.json")   # tests never depend on the real file
    with TestClient(app) as c:
        yield c


def put(client, cid="synth_a", **kw):
    r = client.put(f"/profiles/{cid}/preferences", json=kw)
    assert r.status_code == 200, r.text
    return r.json()


def intent(client, cid="synth_a", q=Q):
    r = client.post("/intent", json={"query": q, "candidate_id": cid})
    assert r.status_code == 200
    return r.json()


def company_file(tmp_path, data):
    (tmp_path / "company_attributes.json").write_text(json.dumps(data), encoding="utf-8")


# ---------------------------------------------------------------- empty preferences = exactly as before
def test_no_preferences_means_identical_intent_and_results(client):
    plain = client.post("/intent", json={"query": Q}).json()
    assert intent(client) == plain
    put(client)                                           # saved, but every field empty
    assert intent(client) == plain
    body = {"candidate_id": "synth_a", "query": Q, "page_size": 100}
    a = client.post("/search", json={**body, "request_id": "x"}).json()
    b = client.post("/search", json={**body, "request_id": "x", "intent": {"hard_constraints": [{**c, "confirmed_by_user": True} for c in plain["hard_constraints"]], "soft_preferences": plain["soft_preferences"]}}).json()
    assert [h["job"]["id"] for h in a["results"]] == [h["job"]["id"] for h in b["results"]]
    assert a["excluded_by_reason"] == b["excluded_by_reason"]


def test_evaluation_and_cli_paths_do_not_read_preferences():
    import pathlib
    root = pathlib.Path(__file__).resolve().parents[1]
    for f in list((root / "evaluation").glob("*.py")) + [root / "backend/app/cli.py", root / "backend/app/services/search.py"]:
        if f.exists():
            assert "prefs" not in f.read_text(encoding="utf-8"), f


def test_saving_preferences_creates_no_profile_revision(client):
    before = client.get("/profiles/synth_a").json()["revision"]
    put(client, paid_only=True, cities=["Pune"])
    assert client.get("/profiles/synth_a").json()["revision"] == before
    assert client.get("/profiles/synth_a/preferences").json()["paid_only"] is True


# ---------------------------------------------------------------- preference -> chip flow
def test_preferences_become_suggested_chips_marked_from_profile(client):
    put(client, min_stipend_inr_month=20000, job_types=["internship", "contract"], hide_unconfirmed_open=True,
        workplace=["hybrid"], cities=["Pune", "Bengaluru"], roles=["ML engineer"], role_categories=["research"])
    i = intent(client, q="roles")
    by = {c["key"]: c for c in i["hard_constraints"]}
    assert by["min_pay"]["value"] == {"amount": 20000, "currency": "INR", "period": "month"}
    assert by["types"]["value"] == ["internship", "contract"] and by["open_only"]["value"] is True
    assert [o["city"] for o in by["location"]["value"]["any_of"]] == ["Pune", "Bengaluru"]
    pref_chips = [c for c in i["hard_constraints"] if c["source"] == "profile"]
    assert pref_chips and all(c["confirmed_by_user"] is True for c in pref_chips)          # chosen on the Profile page
    assert not any(c["confirmed_by_user"] for c in i["hard_constraints"] if c["source"] is None)   # text chips stay Suggested
    soft = [c for c in i["soft_preferences"] if c["source"] == "profile"]
    assert soft and "ml engineer" in soft[0]["value"] and "research" in soft[0]["value"]


def test_profile_chips_arrive_confirmed_and_filter_but_can_be_unconfirmed(client):
    base = {"candidate_id": "synth_a", "query": "roles", "page_size": 100}
    put(client, min_stipend_inr_month=10_000_000)         # nobody pays this
    i = intent(client, q="roles")
    sent = lambda hard: {**base, "intent": {"hard_constraints": hard, "soft_preferences": i["soft_preferences"]}}
    done = client.post("/search", json=sent(i["hard_constraints"])).json()
    assert done["suggested_not_applied"] == [] and done["eligible_count"] == 0
    off = client.post("/search", json=sent([{**c, "confirmed_by_user": False} for c in i["hard_constraints"]])).json()     # Unconfirm
    assert [c["key"] for c in off["suggested_not_applied"]].count("min_pay") == 1 and off["excluded_count"] < done["excluded_count"]
    assert done["eligible_count"] + done["needs_verification_count"] + done["excluded_count"] == off["eligible_count"] + off["needs_verification_count"] + off["excluded_count"]


def test_search_text_wins_over_a_preference(client):
    put(client, min_stipend_inr_month=5000, workplace=["remote"], country="India", job_types=["full_time"], roles=["data scientist"])
    i = intent(client, q="software engineering internship, not unpaid, on-site in Pune or remote, stipend at least INR 25000 per month")
    keys = [c["key"] for c in i["hard_constraints"]]
    assert keys.count("min_pay") == 1 and keys.count("location") == 1 and "types" not in keys      # text has type + pay + location
    mp = next(c for c in i["hard_constraints"] if c["key"] == "min_pay")
    assert mp["value"]["amount"] == 25000 and mp["source"] is None
    loc = next(c for c in i["hard_constraints"] if c["key"] == "location")
    assert loc["source"] is None and loc["value"]["any_of"][0]["city"] == "Pune"


def test_in_person_without_a_city_makes_no_location_chip(client):
    put(client, workplace=["remote", "onsite"])
    assert not [c for c in intent(client, q="internship")["hard_constraints"] if c["key"] == "location"]
    put(client, workplace=["remote"], country="India")
    loc = next(c for c in intent(client, q="internship")["hard_constraints"] if c["key"] == "location")
    assert loc["value"] == {"any_of": [{"city": None, "work_mode": "remote", "region": "India"}]}


def test_roles_and_categories_never_hide_a_role(client):
    base = {"candidate_id": "synth_a", "query": "internship", "page_size": 100}
    plain = client.post("/search", json=base).json()
    put(client, roles=["zzz nonsense role"], role_categories=["research"])
    i = intent(client, q="internship")
    hard = [{**c, "confirmed_by_user": True} for c in i["hard_constraints"]]
    soft_only = client.post("/search", json={**base, "intent": {"hard_constraints": hard, "soft_preferences": i["soft_preferences"]}}).json()
    assert soft_only["eligible_count"] == plain["eligible_count"] and soft_only["excluded_count"] == plain["excluded_count"]


# ---------------------------------------------------------------- validation and options
def test_only_job_types_in_the_schema_are_offered_and_accepted(client):
    o = client.get("/preferences/options").json()
    assert {t["id"] for t in o["job_types"]} == {"internship", "full_time", "contract"}
    assert client.put("/profiles/synth_a/preferences", json={"job_types": ["part_time"]}).status_code == 422
    assert client.put("/profiles/synth_a/preferences", json={"currency": "USD"}).status_code == 422     # no currency choice
    assert client.put("/profiles/nobody/preferences", json={}).status_code == 404
    assert client.put("/profiles/synth_a/preferences", json={"role_categories": ["astrology"]}).status_code == 422


def test_role_categories_file_and_keyword_map():
    cats = {c["id"]: c for c in P.load_categories()}
    assert {"software_engineering", "data_ai", "research"} <= set(cats)
    assert "data_ai" in P.categories_for_job("Machine Learning Intern", ["pytorch"])
    assert "software_engineering" in P.categories_for_job("Backend Engineering Intern", [])


# ---------------------------------------------------------------- company filters
def test_company_card_hidden_when_file_missing(client):
    assert client.get("/preferences/options").json()["company_attributes_available"] is False
    put(client, company_size=["startup"])
    assert not [c for c in intent(client, q="internship")["hard_constraints"] if c["key"] == "company"]   # no chip, nothing to check against


def test_company_file_lists_every_company_with_the_expected_fields():
    data = json.loads(config.FIXTURES_DIR.joinpath("company_attributes.json").read_text(encoding="utf-8"))
    jobs, _ = load_jobs()
    assert set(data) == {j.company for j in jobs}
    assert all(set(v) == {"size", "funding", "business_model", "customers", "source", "as_of"} for v in data.values())


def test_unknown_company_goes_to_needs_a_check_never_excluded(client, tmp_path):
    jobs, _ = load_jobs()
    names = sorted({j.company for j in jobs})
    blank = {"size": None, "funding": None, "business_model": None, "customers": None, "source": None, "as_of": None}
    data = {n: dict(blank) for n in names}
    data[names[0]].update(size="large", source="test", as_of="2026-01-01")
    data[names[1]].update(size="startup", source="test", as_of="2026-01-01")
    company_file(tmp_path, data)
    P._read_attrs.cache_clear()
    assert client.get("/preferences/options").json()["company_attributes_available"] is True
    put(client, company_size=["large"])
    i = intent(client, q="internship")
    chip = next(c for c in i["hard_constraints"] if c["key"] == "company")
    assert chip["source"] == "profile" and chip["confirmed_by_user"] is True
    conf, _ = build_intent("internship", [Constraint(**{**chip, "confirmed_by_user": True})], [])
    cand = None
    from app.services import refresh
    with connect() as conn:
        cand = refresh.get_candidate(conn, "synth_a")
    by_company: dict[str, set[str]] = {}
    for j in jobs:
        res = gates.evaluate(j, cand, conf)
        by_company.setdefault(j.company, set()).update(r.code for r in res.reasons if r.code.startswith("company_"))
    assert by_company[names[0]] == set()                                    # matches: large
    assert by_company[names[1]] == {"company_mismatch"}                     # known and different: excluded
    assert all(by_company[n] == {"company_unknown"} for n in names[2:])     # null values: needs a check, never excluded
    for j in jobs:
        if j.company in names[2:]:
            r = gates.evaluate(j, cand, conf)
            assert not any(x.severity == "exclude" and x.code.startswith("company_") for x in r.reasons)


def test_customer_filter_b2b_also_accepts_both():
    assert P.company_match({"customers": "both"}, "customers", ["b2b"]) is True
    assert P.company_match({"customers": "b2c"}, "customers", ["b2b"]) is False
    assert P.company_match({"customers": None}, "customers", ["b2b"]) is None
    assert P.company_match(None, "size", ["large"]) is None


def test_hide_unconfirmed_open_excludes_only_when_asked():
    jobs, _ = load_jobs()
    j = next(x for x in jobs if x.verification_status.value == "unknown")
    from app.schemas import Candidate
    from app import fixtures
    cand = fixtures.load_candidates()[0]
    off = parse_intent("internship")
    on, _ = build_intent("internship", [Constraint(key="open_only", value=True, hard=True, confirmed_by_user=True)], [])
    assert "not_confirmed_open" not in gates.evaluate(j, cand, off).codes
    assert "not_confirmed_open" in gates.evaluate(j, cand, on).codes


# ---------------------------------------------------------------- Update results re-reads saved preferences (client flow)
def test_company_preference_saved_after_reading_applies_without_read_my_search(client, tmp_path):
    jobs, _ = load_jobs()
    names = sorted({j.company for j in jobs})
    blank = {"size": None, "funding": None, "business_model": None, "customers": None}
    data = {n: dict(blank) for n in names}
    for n in names:
        data[n]["size"] = "Large"
    data[names[1]]["size"] = "Startup"
    company_file(tmp_path, data); P._read_attrs.cache_clear()
    base = {"candidate_id": "synth_a", "query": "roles", "page_size": 100}
    first = intent(client, q="roles")                                   # "Read my search" before any preference is saved
    assert not [c for c in first["hard_constraints"] if c["key"] == "company"]
    before = client.post("/search", json={**base, "intent": {"hard_constraints": first["hard_constraints"], "soft_preferences": []}}).json()
    put(client, company_size=["startup"])                               # saved on the Profile page afterwards
    fresh = intent(client, q="roles")                                   # what "Update results" fetches first
    chip = next(c for c in fresh["hard_constraints"] if c["key"] == "company")
    assert chip["source"] == "profile" and chip["confirmed_by_user"] is True
    after = client.post("/search", json={**base, "intent": {"hard_constraints": first["hard_constraints"] + [chip], "soft_preferences": []}}).json()
    assert after["excluded_count"] > before["excluded_count"]
    assert any(x["details"].get("company_mismatch") == "The company is not a startup." for x in after["excluded"])
    assert after["eligible_count"] < before["eligible_count"]
    put(client, company_size=["small"])                                 # changed -> the chip's value changes
    assert next(c for c in intent(client, q="roles")["hard_constraints"] if c["key"] == "company")["value"] == {"size": ["small"]}
    put(client, company_size=[])                                        # removed -> no chip
    assert not [c for c in intent(client, q="roles")["hard_constraints"] if c["key"] == "company"]
