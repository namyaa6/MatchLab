"""M1 gates. Expected outcomes below were derived by hand from the job texts and docs/labelling_rules.md,
not copied from program output. They do not read the label CSVs."""
import pytest

from app import config, fixtures
from app.models import EligibilityState as S
from app.services import gates
from app.services.intent import parse_intent
from app.services.normalize import normalize_all

JOBS, _ = normalize_all(fixtures.load_raw_postings())
J = {j.id: j for j in JOBS}
C = {c.id: c for c in fixtures.load_candidates()}
Q = {q["id"]: q["text"] for q in fixtures.load_queries()}


def run(qid, cand):
    res = gates.run_gates(JOBS, C[cand], parse_intent(Q[qid]))
    return {g.job_id: g for g in res}


def ids(res, state):
    return {i for i, g in res.items() if g.state == state}


# ---------------- q01 / synth_a: paid, remote within India, stipend >= INR 20000/month ----------------
def test_q01_eligible_set():
    res = run("q01", "synth_a")
    assert ids(res, S.eligible) == {"j01", "j16", "j17", "j41", "j42", "j43", "j44", "j46", "j49", "j50"}


def test_q01_needs_verification_set():
    res = run("q01", "synth_a")
    assert ids(res, S.needs_verification) == {"j06", "j53", "p01", "p02", "p05", "p08", "p10", "p12"}


def test_q01_unknown_mandatory_data_never_reaches_the_eligible_feed():
    res = run("q01", "synth_a")
    for jid in ("j53", "p01", "p02", "p08"):                 # pay not stated
        assert res[jid].has("pay_unknown") and res[jid].state == S.needs_verification
    assert res["p05"].has("amount_unknown") and res["p05"].has("work_mode_unknown")
    assert res["p10"].has("contradictory_work_mode")


def test_q01_straddling_range_is_uncertain_and_entirely_below_is_excluded():
    res = run("q01", "synth_a")
    assert res["j06"].has("range_straddles_min") and res["j06"].state == S.needs_verification   # 15-30k vs 20k
    assert res["j52"].has("below_min_pay") and res["j52"].state == S.excluded                    # 12-18k
    assert res["j01"].state == S.eligible                                                        # 25-30k, entirely above


def test_q01_hard_exclusions():
    res = run("q01", "synth_a")
    expect = {"j04": "unpaid", "j10": "not_internship", "j39": "not_internship", "j12": "expired",
              "j14": "closed", "p17": "closed", "p22": "expired", "j18": "grad_year_mismatch",
              "j54": "grad_year_mismatch", "p04": "degree_level_mismatch", "p11": "degree_level_mismatch",
              "p16": "degree_level_mismatch", "p14": "remote_region_excludes_candidate",
              "j34": "starts_before_availability", "j07": "location_mismatch"}
    for jid, code in expect.items():
        assert res[jid].state == S.excluded and res[jid].has(code), (jid, res[jid].codes)


def test_excluded_takes_priority_over_needs_verification():
    g = run("q01", "synth_a")["j05"]          # Pune on-site (exclude) + currency unknown (verify)
    assert g.has("currency_unknown") and g.has("location_mismatch") and g.state == S.excluded


def test_unknown_or_unchecked_freshness_does_not_exclude():
    res = run("q01", "synth_a")
    assert res["j41"].state == S.eligible and res["j41"].has("freshness_unknown")
    assert not res["j15"].has("closed") and res["j15"].has("freshness_check_error")   # excluded for pay, not freshness


def test_summary_reports_counts_that_add_up():
    s = gates.summarize(list(run("q01", "synth_a").values()))
    assert s["eligible_count"] == 10 and s["needs_verification_count"] == 8
    assert s["eligible_count"] + s["needs_verification_count"] + s["excluded_count"] == s["total"] == len(JOBS)
    assert s["excluded_by_reason"]["closed"] == 6 and s["excluded_by_reason"]["below_min_pay"] >= 1


# ---------------- grad year ----------------
def test_unstated_grad_year_is_eligible_and_noted_not_stated():
    g = run("q01", "synth_a")["j17"]
    assert g.state == S.eligible and g.has("grad_year_not_stated")


def test_candidate_without_grad_year_needs_verification_when_job_states_years():
    cand = C["synth_a"].model_copy(update={"grad_year": None})
    g = gates.evaluate(J["j01"], cand, parse_intent(Q["q08"]))
    assert g.state == S.needs_verification and g.has("candidate_grad_year_missing")


def test_degree_level_unknown_candidate_needs_verification():
    cand = C["synth_a"].model_copy(update={"degree_level": None})
    g = gates.evaluate(J["p04"], cand, parse_intent(Q["q08"]))
    assert g.state == S.needs_verification and g.has("candidate_degree_level_missing")


# ---------------- pay comparability: no conversion, no inferred hours ----------------
@pytest.mark.parametrize("update,code", [
    ({"currency": "USD"}, "pay_not_comparable"), ({"period": "week"}, "pay_not_comparable"),
    ({"currency": None}, "currency_unknown"), ({"pay_min": None, "pay_max": None}, "amount_unknown")])
def test_min_stipend_incomparable_pay_is_needs_verification(update, code):
    g = gates.evaluate(J["j01"].model_copy(update=update), C["synth_a"], parse_intent(Q["q01"]))
    assert g.state == S.needs_verification and g.has(code)


def test_paid_only_query_does_not_need_an_amount():
    j = J["p06"]                                     # "competitive stipend", amount not stated
    res = run("q10", "redacted_real")
    assert j.pay_min is None and res["p06"].state == S.eligible


# ---------------- q02: start month, unstated start policy ----------------
def test_q02_stated_start_other_than_january_is_excluded():
    res = run("q02", "synth_a")
    assert res["j49"].has("start_mismatch") and res["j49"].state == S.excluded      # June 2027
    assert res["j34"].has("start_mismatch") and res["j34"].state == S.excluded      # December 2026
    assert res["j44"].state == S.eligible and res["j01"].state == S.eligible        # January 2027


def test_start_date_query_sends_unstated_job_start_to_needs_verification():
    assert config.UNSTATED_START_POLICY == "needs_verification"
    g = run("q02", "synth_a")["j17"]                       # "starting January"; job states no start
    assert g.state == S.needs_verification and g.has("start_unknown")


def test_available_from_query_keeps_unstated_job_start_eligible():
    assert config.UNSTATED_START_POLICY == "needs_verification"
    g = run("q10", "redacted_real")["j17"]                 # "available from January"; job states no start
    assert g.state == S.eligible and g.has("start_not_stated") and not g.has("start_unknown")


def test_policy_allow_keeps_start_date_query_eligible(monkeypatch):
    monkeypatch.setattr(config, "UNSTATED_START_POLICY", "allow")
    g = run("q02", "synth_a")["j17"]
    assert g.state == S.eligible and g.has("start_not_stated")


# ---------------- q10: availability ----------------
def test_q10_only_a_start_before_availability_is_excluded():
    res = run("q10", "redacted_real")
    assert res["j34"].state == S.excluded and res["j34"].has("starts_before_availability")
    assert res["j50"].state == S.eligible                                           # starts Jan 2027
    assert res["j49"].state == S.eligible                                           # starts later: fine
    assert res["j17"].state == S.eligible                                           # "available from": unstated start allowed


def test_q10_grad_year_and_pay_for_redacted_real():
    res = run("q10", "redacted_real")
    for jid in ("j54", "p03", "p09"):
        assert res[jid].has("grad_year_mismatch")
    assert res["p02"].state == S.needs_verification and res["p02"].has("pay_unknown")


# ---------------- q05 / q07 with synth_b ----------------
def test_q05_remote_region_unknown_needs_verification_and_availability():
    res = run("q05", "synth_b")
    assert res["j45"].state == S.eligible and res["j46"].state == S.eligible
    assert res["j08"].state == S.needs_verification and res["j08"].has("remote_region_unknown")
    assert res["j44"].has("starts_before_availability") and res["j01"].state == S.excluded   # B is free from May


def test_q07_pune_or_remote_applied_as_written():
    res = run("q07", "synth_b")
    assert res["j48"].state == S.eligible                                           # Pune on-site, paid
    assert res["j07"].state == S.excluded and res["j07"].has("location_mismatch")  # Gurugram
    assert res["j08"].state == S.needs_verification                                 # remote, region unknown
    assert res["j53"].has("pay_unknown") and res["j05"].has("grad_year_mismatch")
    assert res["p14"].state == S.excluded                                           # US-only remote


# ---------------- global invariants ----------------
@pytest.mark.parametrize("qid,cand", [("q01", "synth_a"), ("q05", "synth_b"), ("q08", "redacted_real")])
def test_closed_expired_wrong_degree_and_wrong_year_never_eligible(qid, cand):
    res = run(qid, cand)
    for i, g in res.items():
        j = J[i]
        if j.verification_status.value in ("verified_closed", "expired"):
            assert g.state == S.excluded
        if j.required_degree_levels and C[cand].degree_level not in j.required_degree_levels:
            assert g.state == S.excluded
        if j.eligible_grad_years and C[cand].grad_year not in j.eligible_grad_years:
            assert g.state == S.excluded
        if j.pay_status.value == "unpaid":
            assert g.state == S.excluded


def test_gates_are_deterministic():
    a, b = run("q01", "synth_a"), run("q01", "synth_a")
    assert {k: (v.state, v.codes) for k, v in a.items()} == {k: (v.state, v.codes) for k, v in b.items()}


# ---------------- region India + remote job with no stated region ----------------
@pytest.mark.parametrize("q", ["internship remote India", "internship remote in India", "internship India remote",
                               "internship remote within India"])
def test_remote_job_without_stated_region_needs_verification_when_region_is_india(q):
    jobs = [j for j in JOBS if j.work_mode == "remote" and j.remote_region is None]
    assert jobs, "fixtures must contain a remote job with no stated region"
    res = {g.job_id: g for g in gates.run_gates(jobs, C["synth_a"], parse_intent(q))}
    for j in jobs:
        g = res[j.id]
        if g.has("closed") or g.has("expired"):
            continue
        assert g.has("remote_region_unknown")
        assert g.state.value in ("needs_verification", "excluded")
        if g.state.value == "needs_verification":
            assert not any(r.severity == gates.EXCLUDE for r in g.reasons)


def test_j08_remote_geo_unknown_is_needs_verification_for_remote_india():
    res = {g.job_id: g for g in gates.run_gates(JOBS, C["synth_a"], parse_intent("paid internship remote India"))}
    assert res["j08"].has("remote_region_unknown")
