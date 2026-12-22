"""The REAL data/fixtures/company_attributes.json must load, and its values must reach the gates."""
import json
import logging

import pytest

from app import config, fixtures
from app.ingest import load_jobs
from app.schemas import Constraint
from app.services import gates, prefs as P
from app.services.intent import build_intent

REAL = config.FIXTURES_DIR / "company_attributes.json"      # captured at import, before any test patches config


@pytest.fixture(autouse=True)
def real_file(monkeypatch):
    monkeypatch.setattr(config, "COMPANY_ATTRS_PATH", REAL)
    P._read_attrs.cache_clear()


def _gate(company: str, group: str, wanted: list[str]):
    jobs, _ = load_jobs()
    job = next(j for j in jobs if j.company == company)
    cand = fixtures.load_candidates()[0]
    intent, _ = build_intent("x", [Constraint(key="company", value={group: wanted}, hard=True, confirmed_by_user=True)], [])
    return gates.evaluate(job, cand, intent)


def test_all_companies_in_the_job_data_load_with_values():
    attrs = P.company_attributes()
    jobs, _ = load_jobs()
    names = {j.company for j in jobs}
    assert len(attrs) == 44 and names <= set(attrs)
    assert all(attrs[n]["size"] for n in names), "every company has a recognised size"


def test_helix_ai_is_a_startup_and_cedar_analytics_is_mid_size():
    attrs = P.company_attributes()
    assert attrs["Helix AI"] == {"size": "startup", "funding": "early_stage", "business_model": "product", "customers": "b2b"}
    assert attrs["Cedar Analytics"]["size"] == "mid_size"


def test_file_labels_and_ids_are_both_accepted(tmp_path, monkeypatch):
    f = tmp_path / "c.json"
    f.write_text(json.dumps({"A": {"size": "Mid-size", "funding": "early stage", "business_model": "GLOBAL CAPABILITY CENTRE", "customers": "b2b"}}), encoding="utf-8")
    monkeypatch.setattr(config, "COMPANY_ATTRS_PATH", f)
    P._read_attrs.cache_clear()
    assert P.company_attributes()["A"] == {"size": "mid_size", "funding": "early_stage", "business_model": "gcc", "customers": "b2b"}


def test_startup_filter_matches_helix_and_rules_out_cedar_with_the_plain_reason():
    assert not [r for r in _gate("Helix AI", "size", ["startup"]).reasons if r.code.startswith("company_")]
    res = _gate("Cedar Analytics", "size", ["startup"])
    mm = [r for r in res.reasons if r.code == "company_mismatch"]
    assert mm and mm[0].severity == "exclude" and mm[0].detail == "The company is not a startup."
    assert res.state.value == "excluded"


def test_a_company_missing_from_the_file_goes_to_needs_a_check(monkeypatch, tmp_path):
    data = json.loads(REAL.read_text(encoding="utf-8")); data.pop("Helix AI")
    f = tmp_path / "c.json"; f.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(config, "COMPANY_ATTRS_PATH", f)
    P._read_attrs.cache_clear()
    res = _gate("Helix AI", "size", ["startup"])
    codes = {(r.code, r.severity) for r in res.reasons if r.code.startswith("company_")}
    assert codes == {("company_unknown", "verify")}


def test_name_lookup_tolerates_case_and_spacing():
    assert P.lookup(P.company_attributes(), "helix  ai")["size"] == "startup"
    assert P.lookup(P.company_attributes(), "No Such Co") is None


def test_unreadable_or_unrecognised_file_warns_instead_of_silently_going_unknown(monkeypatch, tmp_path, caplog):
    f = tmp_path / "c.json"
    monkeypatch.setattr(config, "COMPANY_ATTRS_PATH", f)
    f.write_text("{not json", encoding="utf-8"); P._read_attrs.cache_clear()
    with caplog.at_level(logging.WARNING, logger="matchlab.company"):
        assert P.company_attributes() == {}
    assert "could not be read" in caplog.text and "OFF" in caplog.text
    caplog.clear()
    f.write_text(json.dumps({"A": {"size": "Gigantic"}, "B": {"size": "Huge"}}), encoding="utf-8"); P._read_attrs.cache_clear()
    with caplog.at_level(logging.WARNING, logger="matchlab.company"):
        P.company_attributes()
    assert "not recognised" in caplog.text and "no recognisable values" in caplog.text


def test_search_reports_the_plain_reason_for_a_ruled_out_company(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "x.db")
    chip = {"key": "company", "value": {"size": ["startup"]}, "hard": True, "confirmed_by_user": True}
    with TestClient(app) as c:
        r = c.post("/search", json={"candidate_id": "synth_a", "query": "roles", "page_size": 100, "intent": {"hard_constraints": [chip], "soft_preferences": []}}).json()
    cedar = [x for x in r["excluded"] if x["job"]["company"] == "Cedar Analytics"]
    assert cedar and cedar[0]["details"]["company_mismatch"] == "The company is not a startup."
