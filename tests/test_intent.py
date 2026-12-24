from fastapi.testclient import TestClient

from app import config, fixtures
from app.main import app
from app.services.intent import canonical_hash, confirm, get, parse_intent
from app.services.llm import NullProvider

Q = {q["id"]: q["text"] for q in fixtures.load_queries()}


def _h(qid):
    return {c.key: c.value for c in parse_intent(Q[qid]).hard_constraints}


def test_q01_paid_min_stipend_and_remote_india():
    h = _h("q01")
    assert h["type"] == "internship" and h["pay"] == "paid"
    assert h["min_pay"] == {"amount": 20000.0, "currency": "INR", "period": "month"}
    assert h["location"] == {"any_of": [{"city": None, "work_mode": "remote", "region": "India"}]}


def test_q02_start_month_is_next_january():
    assert _h("q02")["start_month"] == "2027-01"


def test_q03_city_or_remote_within_india():
    opts = _h("q03")["location"]["any_of"]
    assert {"city": "Bengaluru", "work_mode": None, "region": None} in opts
    assert {"city": None, "work_mode": "remote", "region": "India"} in opts


def test_q06_min_stipend_without_a_paid_word():
    assert _h("q06")["min_pay"]["amount"] == 15000.0


def test_q07_not_unpaid_means_paid_and_pune_or_remote():
    h = _h("q07")
    assert h["pay"] == "paid"
    opts = h["location"]["any_of"]
    assert {"city": "Pune", "work_mode": "onsite", "region": None} in opts
    assert {"city": None, "work_mode": "remote", "region": None} in opts


def test_q08_and_q09_and_q10():
    assert _h("q08") == {"type": "internship", "pay": "paid"}
    assert "pay" not in _h("q09") and _h("q09")["location"]["any_of"][0]["region"] == "India"
    assert _h("q10")["available_from"] == "2027-01" and _h("q10")["pay"] == "paid"


def test_soft_preferences_are_separate_and_never_hard():
    it = parse_intent(Q["q02"])
    assert [c.key for c in it.soft_preferences] == ["role_terms"]
    assert "python" in it.soft_preferences[0].value and not it.soft_preferences[0].hard
    assert all(c.hard for c in it.hard_constraints)


def test_nothing_is_invented_when_the_query_is_silent():
    it = parse_intent("python internship")
    assert get(it, "pay") is None and get(it, "min_pay") is None and get(it, "location") is None


def test_min_pay_without_currency_or_period_keeps_them_none():
    c = get(parse_intent("internship, stipend at least 20000"), "min_pay").value
    assert c == {"amount": 20000.0, "currency": None, "period": None}


def test_hard_constraints_start_unconfirmed_and_can_be_confirmed():
    it = parse_intent(Q["q01"])
    assert not any(c.confirmed_by_user for c in it.hard_constraints)
    assert all(c.confirmed_by_user for c in confirm(it).hard_constraints)


def test_canonical_hash_ignores_wording_case_and_confirmation():
    a = parse_intent("Paid AI internship")
    b = parse_intent("paid ai internship.")
    c = confirm(a)
    assert a.canonical_hash == b.canonical_hash == c.canonical_hash == a.id.removeprefix("intent_")
    assert parse_intent("paid AI internship, remote within India").canonical_hash != a.canonical_hash


def test_bad_provider_output_falls_back_to_rules():
    class Bad:
        def extract_intent(self, q):
            return {"hard_constraints": [{"nonsense": 1}]}

    class Boom:
        def extract_intent(self, q):
            raise RuntimeError("no network")
    base = parse_intent(Q["q01"], provider=NullProvider())
    assert parse_intent(Q["q01"], provider=Bad()) == base and parse_intent(Q["q01"], provider=Boom()) == base


def test_intent_endpoint_works_without_any_key(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "i.db")
    with TestClient(app) as c:
        r = c.post("/intent", json={"query": Q["q01"]})
    body = r.json()
    assert r.status_code == 200 and body["canonical_hash"] == parse_intent(Q["q01"]).canonical_hash
    assert {c["key"] for c in body["hard_constraints"]} == {"type", "pay", "min_pay", "location"}
    assert not any(c["confirmed_by_user"] for c in body["hard_constraints"])


# ---------------- remote region phrasings ----------------
import pytest as _pytest


@_pytest.mark.parametrize("q", ["python internship remote India", "python internship remote in India",
                                "India remote python internship", "python internship remote within India",
                                "Python Internship, REMOTE   India"])
def test_all_remote_india_phrasings_set_region_india(q):
    i = parse_intent(q)
    loc = next(c for c in i.hard_constraints if c.key == "location")
    assert loc.value == {"any_of": [{"city": None, "work_mode": "remote", "region": "India"}]}
    assert i.canonical_hash == parse_intent("python internship remote India").canonical_hash


def test_region_words_do_not_leak_into_role_terms_and_bare_remote_has_no_region():
    i = parse_intent("India remote machine learning internship")
    assert next(c for c in i.soft_preferences if c.key == "role_terms").value == ["machine learning"]
    bare = parse_intent("python internship remote")
    assert next(c for c in bare.hard_constraints if c.key == "location").value["any_of"][0]["region"] is None


def test_remote_in_a_city_does_not_invent_a_region():
    loc = next(c for c in parse_intent("internship remote in Pune").hard_constraints if c.key == "location")
    assert loc.value["any_of"][0]["region"] is None


# ---------------- conflicting words in the text: the behaviour is unchanged, a note says so ----------------
from app.services.intent import parse_intent as _pi


def _keys(i):
    return {c.key: c for c in i.hard_constraints}


def test_paid_and_unpaid_gets_a_note_and_still_uses_paid():
    i = _pi("paid and unpaid internship")
    assert i.notes == ["You mentioned both paid and unpaid. We used paid. Edit the chips if that's wrong."]
    assert _keys(i)["pay"].value == "paid"


def test_remote_and_onsite_gets_a_note_and_still_uses_remote():
    i = _pi("remote on-site internship")
    assert i.notes == ["You mentioned both remote and on-site. We used remote. Edit the chips if that's wrong."]
    assert _keys(i)["location"].value["any_of"][0]["work_mode"] == "remote"


def test_two_start_months_and_two_available_months_get_notes_and_use_the_first():
    a = _pi("internship starting January or starting March")
    assert a.notes == ["You mentioned two start months (January and March). We used January. Edit the chips if that's wrong."]
    assert _keys(a)["start_month"].value.endswith("-01")
    b = _pi("internship available from February and available from April")
    assert b.notes == ["You mentioned two available-from months (February and April). We used February. Edit the chips if that's wrong."]
    assert _keys(b)["available_from"].value.endswith("-02")


def test_no_note_for_normal_wording():
    for q in ("paid internship", "unpaid internship", "not unpaid internship", "remote internship",
              "on-site in Pune or remote internship", "internship starting January", "", "paid AI internship, remote within India"):
        assert _pi(q).notes == [], q


def test_notes_do_not_change_the_intent_hash_or_constraints():
    a, b = _pi("paid and unpaid internship"), _pi("paid internship")
    assert a.canonical_hash == b.canonical_hash
    assert [c.model_dump() for c in a.hard_constraints] == [c.model_dump() for c in b.hard_constraints]
