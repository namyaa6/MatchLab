"""M8 skill gaps for ONE candidate profile revision and ONE intent.

Target set = the unique ELIGIBLE jobs for the intent (needs_verification and excluded jobs are not targets).
Each requirement (a single skill, or an any-of group as ONE requirement) is matched with the same M4 matcher.
Three kinds of gap are kept apart:
  missing : the user CONFIRMED they lack it (never inferred)
  unknown : no evidence in the profile (this is NOT a claim that the user lacks it)
  partial : only a related skill is evidenced
The denominator (number of target jobs) and the supporting roles are always returned. This is a description of the
fixture jobs in this search; it makes no market-wide claim and no comparison with other applicants.
"""
from __future__ import annotations

from typing import Optional

from .. import config
from ..models import EligibilityState, RequirementState as RS
from ..schemas import Candidate, Intent, Job
from . import gates as gate_mod
from .match import EvidenceIndex, build_evidence, canon, match_group, match_skill, matcher_version
from .normalize import load_vocab

SCOPE = ("Counts only the {n} eligible roles in this fixture set for this search. It is not a market-wide statement "
         "and does not compare you with other applicants.")


def target_jobs(jobs: list[Job], cand: Candidate, intent: Intent) -> tuple[list[Job], dict]:
    results = gate_mod.run_gates(jobs, cand, intent)
    summary = gate_mod.summarize(results)
    ok = {g.job_id for g in results if g.state == EligibilityState.eligible}
    return [j for j in jobs if j.id in ok], summary


def compute_gaps(cand: Candidate, intent: Intent, jobs: list[Job]) -> dict:
    vocab = load_vocab()
    targets, summary = target_jobs(jobs, cand, intent)
    idx = EvidenceIndex(build_evidence(cand, vocab))
    missing = {canon(s, vocab) for s in cand.confirmed_missing_skills}
    items: dict[str, dict] = {}

    def add(key: str, m, job: Job, category: str, kind: str, members: list[str]) -> None:
        e = items.setdefault(key, {"id": key, "label": m.requirement_id if kind == "single" else "Any one of " + ", ".join(members),
                                   "kind": kind, "members": members, "state": m.state.value, "matched_via": m.matched_via,
                                   "explanation": m.explanation, "snippets": m.snippets, "required_in": [], "preferred_in": []})
        e[f"{category}_in"].append({"job_id": job.id, "title": job.title, "company": job.company})

    for j in targets:
        for s in j.required_skills:
            add(s, match_skill(s, idx, missing, "required", vocab), j, "required", "single", [])
        for g in j.required_skill_groups:
            m = match_group(g, idx, missing, vocab)
            add(m.requirement_id, m, j, "required", "any_of", list(g.skills))
        for s in j.preferred_skills:
            add(s, match_skill(s, idx, missing, "preferred", vocab), j, "preferred", "single", [])

    n = len(targets)
    rows = []
    for e in items.values():
        e["required_count"], e["preferred_count"] = len(e["required_in"]), len(e["preferred_in"])
        e["denominator"] = n
        rows.append(e)
    rows.sort(key=lambda e: (-e["required_count"], -e["preferred_count"], e["id"]))
    by = lambda st: [e for e in rows if e["state"] == st]  # noqa: E731
    return {
        "candidate_id": cand.id, "candidate_revision": cand.revision, "intent_id": intent.id,
        "intent_hash": intent.canonical_hash, "matcher_version": matcher_version(), "computed_at": config.FIXTURE_NOW,
        "denominator": n, "eligible_count": summary["eligible_count"],
        "needs_verification_count": summary["needs_verification_count"], "excluded_count": summary["excluded_count"],
        "insufficient_information_roles": sum(1 for j in targets if not j.required_skills and not j.required_skill_groups),
        "scope": SCOPE.format(n=n),
        "missing_confirmed": by(RS.missing.value), "unknown": by(RS.unknown.value), "partial": by(RS.partial.value),
        "supported_count": len(by(RS.supported.value)), "requirement_count": len(rows),
    }
