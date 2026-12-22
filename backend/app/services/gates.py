"""M1 hard gates: eligible / needs_verification / excluded, with explicit reasons.

Hard constraints are independent of score. Excluded takes priority over needs_verification. Nothing is
silently relaxed, and no currency, hours or region is ever inferred. Follows docs/labelling_rules.md.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

from .. import config
from ..eligibility import degree_level_gate
from ..models import EligibilityState, JobType, PayStatus, VerificationStatus
from ..schemas import Candidate, Intent, Job
from .intent import get
from .normalize import load_vocab
from . import prefs as prefs_mod

EXCLUDE, VERIFY, NOTE = "exclude", "verify", "note"


@dataclass
class Reason:
    code: str
    severity: str
    detail: str = ""


@dataclass
class GateResult:
    job_id: str
    state: EligibilityState
    reasons: list[Reason] = field(default_factory=list)

    @property
    def codes(self) -> list[str]:
        return [r.code for r in self.reasons]

    def has(self, code: str) -> bool:
        return code in self.codes


def _month(s: Optional[str]) -> Optional[str]:
    return s[:7] if s else None


def _remote_region_ok(job: Job, country: Optional[str]) -> Optional[bool]:
    """True/False if known, None if the posting or the candidate does not say."""
    if job.remote_region is None or country is None:
        return None
    if job.remote_region in load_vocab().regions_with_india and country == "India":
        return True
    return job.remote_region == country


def _option_match(job: Job, opt: dict, country: Optional[str]) -> tuple[str, str]:
    """-> ('match'|'no'|'unknown', code)"""
    if opt.get("work_mode") == "remote" or (opt.get("city") is None and opt.get("work_mode") is None):
        if job.work_mode == "remote":
            want = opt.get("region")
            if job.remote_region is None:
                return "unknown", "remote_region_unknown"
            if want and job.remote_region not in (want, "Worldwide"):
                return "no", "remote_region_mismatch"
            if not want and _remote_region_ok(job, country) is False:
                return "no", "remote_region_mismatch"
            return "match", ""
        if job.work_mode is None:
            return "unknown", "contradictory_work_mode" if "work_mode" in job.contradictions else "work_mode_unknown"
        return "no", "not_remote"
    city = opt.get("city")
    if job.work_mode == "remote":
        return "no", "not_in_city"
    if job.location is None:
        return "unknown", "location_unknown"
    if job.location != city:
        return "no", "not_in_city"
    if opt.get("work_mode") == "onsite" and job.work_mode not in ("onsite", "hybrid", None):
        return "no", "not_onsite"
    return "match", ""


def _check_pay(job: Job, intent: Intent, out: list[Reason]) -> None:
    pay, minpay = get(intent, "pay"), get(intent, "min_pay")
    if not (pay or minpay):
        return
    if job.pay_status == PayStatus.unpaid:
        out.append(Reason("unpaid", EXCLUDE))
        return
    if job.pay_status == PayStatus.unknown:
        out.append(Reason("pay_unknown", VERIFY, "pay not stated as paid"))
        return
    if not minpay:
        return
    want = minpay.value
    if job.pay_min is None or job.pay_max is None:
        out.append(Reason("amount_unknown", VERIFY))
        return
    if want.get("currency") is None or want.get("period") is None:
        out.append(Reason("query_min_pay_incomplete", VERIFY, "query gave no currency/period"))
        return
    if job.currency is None:
        out.append(Reason("currency_unknown", VERIFY))
        return
    if job.currency != want["currency"] or job.period != want["period"]:
        # Compared only in the query's own currency and period; no conversion, no inferred hours.
        out.append(Reason("pay_not_comparable", VERIFY, f"{job.currency}/{job.period} vs {want['currency']}/{want['period']}"))
        return
    if job.pay_max < want["amount"]:
        out.append(Reason("below_min_pay", EXCLUDE))
    elif job.pay_min >= want["amount"]:
        pass
    else:
        out.append(Reason("range_straddles_min", VERIFY))


def evaluate(job: Job, candidate: Candidate, intent: Intent) -> GateResult:
    r: list[Reason] = []
    country = load_vocab().country_of(candidate.location)

    # freshness: closed/expired excluded; unknown/unchecked/error never excludes
    if job.verification_status == VerificationStatus.verified_closed:
        r.append(Reason("closed", EXCLUDE))
    elif job.verification_status == VerificationStatus.expired:
        r.append(Reason("expired", EXCLUDE))
    else:
        r.append(Reason("freshness_" + job.verification_status.value, NOTE))

    # job type
    t = get(intent, "type")
    if t and job.type != JobType.internship:
        r.append(Reason("not_internship", VERIFY if job.type == JobType.unknown else EXCLUDE))

    ts = get(intent, "types")
    if ts:
        if job.type == JobType.unknown:
            r.append(Reason("type_unknown", VERIFY))
        elif job.type.value not in ts.value:
            r.append(Reason("type_mismatch", EXCLUDE, job.type.value))

    co = get(intent, "company")
    if co:
        attrs = prefs_mod.lookup(prefs_mod.company_attributes(), job.company)
        for group, wanted in co.value.items():
            m = prefs_mod.company_match(attrs, group, wanted)
            if m is None:
                r.append(Reason("company_unknown", VERIFY, f"We have no {group.replace('_', ' ')} for this company."))
            elif not m:
                r.append(Reason("company_mismatch", EXCLUDE, prefs_mod.mismatch_sentence(group, wanted)))

    if get(intent, "open_only") and job.verification_status in (VerificationStatus.unknown, VerificationStatus.check_error):
        r.append(Reason("not_confirmed_open", EXCLUDE))

    # degree level and graduation year (candidate eligibility)
    st, code = degree_level_gate(job.required_degree_levels, candidate.degree_level)
    if code:
        r.append(Reason(code, EXCLUDE if st == EligibilityState.excluded else VERIFY))
    if job.eligible_grad_years:
        if candidate.grad_year is None:
            r.append(Reason("candidate_grad_year_missing", VERIFY))
        elif candidate.grad_year not in job.eligible_grad_years:
            r.append(Reason("grad_year_mismatch", EXCLUDE))
    else:
        r.append(Reason("grad_year_not_stated", NOTE))

    # remote region must include the candidate's country, whether or not the query says so
    if job.work_mode == "remote" and _remote_region_ok(job, country) is False:
        r.append(Reason("remote_region_excludes_candidate", EXCLUDE, f"{job.remote_region}"))

    _check_pay(job, intent, r)

    loc = get(intent, "location")
    if loc:
        res = [_option_match(job, o, country) for o in loc.value["any_of"]]
        if not any(s == "match" for s, _ in res):
            if any(s == "unknown" for s, _ in res):
                r += [Reason(c, VERIFY) for s, c in res if s == "unknown"]
            else:
                r.append(Reason("location_mismatch", EXCLUDE, ",".join(c for _, c in res)))

    # start date: the query's start month, and the candidate's availability (docs/labelling_rules.md)
    start = _month(job.start_window)
    sm, af = get(intent, "start_month"), get(intent, "available_from")
    avail = af.value if af else _month(candidate.availability_from)
    if start is not None:
        if sm and start != sm.value:
            r.append(Reason("start_mismatch", EXCLUDE, f"{start} != {sm.value}"))
        if avail and start < avail:
            r.append(Reason("starts_before_availability", EXCLUDE, f"{start} < {avail}"))
    else:
        if sm:   # the query is about the job's start date: policy applies
            if config.UNSTATED_START_POLICY == "needs_verification":
                r.append(Reason("start_unknown", VERIFY))
            else:
                r.append(Reason("start_not_stated", NOTE))
        elif af:  # "available from X" is about the candidate: an unstated job start never blocks
            r.append(Reason("start_not_stated", NOTE))

    if any(x.severity == EXCLUDE for x in r):
        state = EligibilityState.excluded
    elif any(x.severity == VERIFY for x in r):
        state = EligibilityState.needs_verification
    else:
        state = EligibilityState.eligible
    return GateResult(job.id, state, r)


def run_gates(jobs: list[Job], candidate: Candidate, intent: Intent) -> list[GateResult]:
    return [evaluate(j, candidate, intent) for j in jobs]


def summarize(results: list[GateResult]) -> dict:
    by_state = {s.value: 0 for s in EligibilityState}
    reasons: dict[str, int] = {}
    for g in results:
        by_state[g.state.value] += 1
        if g.state == EligibilityState.excluded:
            for x in g.reasons:
                if x.severity == EXCLUDE:
                    reasons[x.code] = reasons.get(x.code, 0) + 1
    return {"eligible_count": by_state["eligible"], "needs_verification_count": by_state["needs_verification"],
            "excluded_count": by_state["excluded"], "excluded_by_reason": reasons, "total": len(results)}


# which user-set constraint a reason code belongs to (codes not listed are about the posting or the candidate)
CODE_CONSTRAINT = {
    "not_internship": "type", "unpaid": "pay", "pay_unknown": "pay",
    "amount_unknown": "min_pay", "query_min_pay_incomplete": "min_pay", "currency_unknown": "min_pay",
    "pay_not_comparable": "min_pay", "below_min_pay": "min_pay", "range_straddles_min": "min_pay",
    "remote_region_unknown": "location", "remote_region_mismatch": "location", "not_remote": "location",
    "not_in_city": "location", "location_unknown": "location", "work_mode_unknown": "location",
    "contradictory_work_mode": "location", "not_onsite": "location", "location_mismatch": "location",
    "start_mismatch": "start_month", "start_unknown": "start_month",
    "type_unknown": "types", "type_mismatch": "types", "company_unknown": "company", "company_mismatch": "company",
    "not_confirmed_open": "open_only",
}


def constraint_results(intent: Intent, res: GateResult) -> dict:
    """Per applied constraint: met / needs_check / not_met with its reason codes; plus the checks that are about the
    posting or the candidate rather than a constraint the user set."""
    def key_of(r: Reason) -> Optional[str]:
        if r.code == "starts_before_availability":
            return "available_from" if get(intent, "available_from") else None
        if r.code == "start_not_stated":
            return "start_month" if get(intent, "start_month") else "available_from" if get(intent, "available_from") else None
        return CODE_CONSTRAINT.get(r.code)
    mapped = {id(r): key_of(r) for r in res.reasons}
    cons = []
    for c in intent.hard_constraints:
        rs = [r for r in res.reasons if mapped[id(r)] == c.key]
        status = "not_met" if any(r.severity == EXCLUDE for r in rs) else "needs_check" if any(r.severity == VERIFY for r in rs) else "met"
        cons.append({"key": c.key, "value": c.value, "status": status,
                     "reasons": [{"code": r.code, "severity": r.severity, "detail": r.detail} for r in rs]})
    checks = [{"code": r.code, "severity": r.severity, "detail": r.detail} for r in res.reasons if mapped[id(r)] is None]
    return {"state": res.state.value, "constraints": cons, "checks": checks}
