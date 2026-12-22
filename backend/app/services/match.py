"""M4 evidence matching and the evidence-only fit score.

States: supported / partial / unknown / missing.
  supported : the skill is explicitly mentioned in a project or experience entry, named in a certification, or is
              in the Skills list AND the user accepted it ("self-declared"). Matching is alias + light stemming.
  partial   : no direct evidence, but a RELATED skill from data/related_skills.json has direct evidence.
  missing   : ONLY if the user confirmed lacking the skill (Candidate.confirmed_missing_skills).
  unknown   : everything else (including skills listed but not accepted).
Semantic similarity never proves a skill. An any-of group is ONE requirement.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from .. import config
from ..models import EligibilityState, FitLabel, RequirementState as RS
from ..schemas import Candidate, Evidence, Intent, Job, MatchRecord, RequirementMatch, SkillGroup
from .gates import EXCLUDE, VERIFY, GateResult
from .normalize import Vocab, load_vocab

STRONG_SECTIONS = ("projects", "experience")
_RANK = {RS.supported: 3, RS.partial: 2, RS.unknown: 1, RS.missing: 0}


@lru_cache(maxsize=1)
def load_related() -> tuple[str, dict[str, list[str]]]:
    d = json.loads((config.DATA_DIR / "related_skills.json").read_text(encoding="utf-8"))
    return d["version"], d["related"]


def matcher_version() -> str:
    alias_v = load_vocab().data.get("version", "0")
    return f"{config.MATCHER_VERSION}+rel{load_related()[0]}+alias{alias_v}"


@lru_cache(maxsize=1)
def evidence_patterns() -> tuple[tuple[str, re.Pattern], ...]:
    """Evidence-only pseudo-skills (e.g. 'trained a regressor') listed in related_skills.json."""
    d = json.loads((config.DATA_DIR / "related_skills.json").read_text(encoding="utf-8"))
    return tuple((k, re.compile("|".join(v), re.I)) for k, v in d.get("evidence_patterns", {}).items())


def tag_text(text: str, vocab: Vocab) -> list[str]:
    """Skill tags for an evidence span: exact aliases + stemmed aliases + documented evidence patterns."""
    found = [x for m in vocab.find(text) for x in m.targets] + [x for m in vocab.find_stemmed(text) for x in m.targets]
    found += [k for k, p in evidence_patterns() if p.search(text)]
    return list(dict.fromkeys(found))


def canon(name: str, vocab: Vocab) -> str:
    ms = vocab.find(name)
    if len(ms) == 1 and len(ms[0].targets) == 1 and ms[0].start == 0 and ms[0].end == len(name.strip()):
        return ms[0].targets[0]
    return name.lower().strip()


# ---------------------------------------------------------------- evidence
def build_evidence(c: Candidate, vocab: Optional[Vocab] = None) -> list[Evidence]:
    """Candidate profile -> citable evidence spans (every state in M4 points at one of these)."""
    vocab = vocab or load_vocab()
    tags = lambda t: tag_text(t, vocab)  # noqa: E731
    out: list[Evidence] = []
    for s in c.skills:
        k = canon(s.name, vocab)
        status = "accepted by user" if s.accepted_by_user else "not accepted by user"
        out.append(Evidence(id=f"{c.id}:skill:{k}", candidate_id=c.id, revision=c.revision, section="skills",
                            text=f"Skills list: {s.name} ({status}; source: {s.source})",
                            skill_tags=[k], accepted_by_user=s.accepted_by_user))
    for e in c.projects + c.experience:
        head = e.title + (f" ({e.org})" if e.org else "")
        out.append(Evidence(id=f"{c.id}:{e.id}:title", candidate_id=c.id, revision=c.revision, section=e.section,
                            parent_id=e.id, text=head, skill_tags=tags(head)))
        if e.skills_used:
            t = "Skills used: " + ", ".join(e.skills_used)
            out.append(Evidence(id=f"{c.id}:{e.id}:skills_used", candidate_id=c.id, revision=c.revision,
                                section=e.section, parent_id=e.id, text=t, skill_tags=tags(t)))
        for b in e.bullets:
            out.append(Evidence(id=f"{c.id}:{e.id}:{b.id}", candidate_id=c.id, revision=c.revision,
                                section=e.section, parent_id=e.id, bullet_id=b.id, text=b.text,
                                skill_tags=tags(b.text)))
    for i, cert in enumerate(c.certifications):
        out.append(Evidence(id=f"{c.id}:cert:{i}", candidate_id=c.id, revision=c.revision, section="certifications",
                            text=cert, skill_tags=tags(cert)))
    return out


class EvidenceIndex:
    def __init__(self, evidence: list[Evidence]):
        self.by_id = {e.id: e for e in evidence}
        self.titles = {e.parent_id: e.text for e in evidence if e.id.endswith(":title") and e.parent_id}
        self.by_tag: dict[str, list[Evidence]] = {}
        for e in evidence:
            for t in e.skill_tags:
                self.by_tag.setdefault(t, []).append(e)

    def direct(self, skill: str) -> list[Evidence]:
        """Evidence that counts as 'supported'. Project/experience mentions first, then accepted skills."""
        ev = self.by_tag.get(skill, [])
        strong = [e for e in ev if e.section in STRONG_SECTIONS]
        listed = [e for e in ev if e.section == "skills" and e.accepted_by_user]
        certs = [e for e in ev if e.section == "certifications"]
        return strong + certs + listed

    def unaccepted_listing(self, skill: str) -> bool:
        return any(e.section == "skills" and not e.accepted_by_user for e in self.by_tag.get(skill, []))


# ---------------------------------------------------------------- requirement matching
def match_skill(skill: str, idx: EvidenceIndex, missing: set[str], category: str, vocab: Vocab) -> RequirementMatch:
    rid = skill
    nm = vocab.display(skill)
    if skill in missing:
        return RequirementMatch(requirement_id=rid, category=category, state=RS.missing,
                                explanation=f"{nm}: you confirmed you do not have this skill.")
    ev = idx.direct(skill)
    if ev:
        ev = ev[:3]
        where = "; ".join(sorted({(f"{e.section.rstrip('s')} '{idx.titles.get(e.parent_id, e.parent_id)}'" if e.parent_id else e.section) for e in ev}))
        listed_only = all(e.section == "skills" for e in ev)
        how = ("self-declared in your accepted Skills list" if listed_only else
               "named in a certification" if all(e.section == "certifications" for e in ev) else f"mentioned in {where}")
        # listed in Skills but not accepted, yet a project/role still shows it: say so (the user can exclude it)
        still = (list(dict.fromkeys(idx.titles.get(e.parent_id, e.parent_id) for e in ev if e.section in STRONG_SECTIONS))
                 if idx.unaccepted_listing(skill) else [])
        return RequirementMatch(requirement_id=rid, category=category, state=RS.supported, still_supported_by=still,
                                evidence_ids=[e.id for e in ev], snippets=[e.text for e in ev],
                                explanation=f"{nm}: supported, {how}.")
    for rel in load_related()[1].get(skill, []):
        ev = idx.direct(rel)[:2]
        if ev:
            return RequirementMatch(requirement_id=rid, category=category, state=RS.partial,
                                    evidence_ids=[e.id for e in ev], snippets=[e.text for e in ev], matched_via=rel,
                                    explanation=f"{nm}: partial, related skill '{vocab.display(rel)}' is evidenced "
                                                f"(related_skills.json); '{nm}' itself is not.")
    note = " It appears in your Skills list but you have not accepted it." if idx.unaccepted_listing(skill) else ""
    return RequirementMatch(requirement_id=rid, category=category, state=RS.unknown,
                            explanation=f"{nm}: unknown, no evidence in your profile.{note}")


def match_group(g: SkillGroup, idx: EvidenceIndex, missing: set[str], vocab: Vocab) -> RequirementMatch:
    members = [match_skill(s, idx, missing, "required", vocab) for s in g.skills]
    rid = "any_of:" + "|".join(sorted(g.skills))
    best = max(members, key=lambda m: _RANK[m.state])          # first member wins ties (list order)
    if all(m.state == RS.missing for m in members):
        state, via = RS.missing, None
    elif best.state == RS.missing:
        state, via = RS.unknown, None
    else:
        state, via = best.state, best.requirement_id
    label = f"Any one of {', '.join(vocab.display(x) for x in g.skills)}"
    expl = (f"{label}: {state.value}" + (f" via {vocab.display(via)}." if via else ".")
            + (" All members are confirmed missing." if state == RS.missing else ""))
    return RequirementMatch(requirement_id=rid, category="required", state=state,
                            evidence_ids=best.evidence_ids if via else [], snippets=best.snippets if via else [],
                            group_members=list(g.skills), matched_via=via, explanation=expl,
                            still_supported_by=best.still_supported_by if via else [])


def requirements(job: Job, idx: EvidenceIndex, missing: set[str], vocab: Vocab) -> list[RequirementMatch]:
    out = [match_skill(s, idx, missing, "required", vocab) for s in job.required_skills]
    out += [match_group(g, idx, missing, vocab) for g in job.required_skill_groups]
    out += [match_skill(s, idx, missing, "preferred", vocab) for s in job.preferred_skills]
    return out


# ---------------------------------------------------------------- scoring
def _credit(m: RequirementMatch) -> float:
    return {RS.supported: 1.0, RS.partial: config.PARTIAL_CREDIT}.get(m.state, 0.0)


def soft_alignment(job: Job, intent: Intent, vocab: Vocab) -> Optional[float]:
    """Share of the query's soft role terms that appear in the job's title, skills or description.
    Computed from job text only; it is not evidence about the candidate."""
    terms = [t for c in intent.soft_preferences if isinstance(c.value, list) for t in c.value]
    if not terms:
        return None
    import re
    skills = set(job.required_skills) | set(job.preferred_skills) | {s for g in job.required_skill_groups for s in g.skills}
    text = f"{job.title} {job.description}".lower()
    text_skills = {x for m in vocab.find(text) for x in m.targets}
    hit = 0
    for t in terms:
        ms = vocab.find(t)
        if len(ms) == 1 and ms[0].start == 0 and ms[0].end == len(t.strip()):   # a known skill term
            target = ms[0].targets[0]
            hit += target in skills or target in text_skills
        else:                                                                   # a domain word: ai, backend, ...
            pat = re.escape(t).replace(r"\-", "[- ]?").replace("\\ ", "[- ]?")
            hit += bool(re.search(rf"(?<![\w-]){pat}(?![\w-])", text))
    return hit / len(terms)


def label_for(fit: Optional[float]) -> FitLabel:
    if fit is None:
        return FitLabel.insufficient
    t = config.FIT_LABEL_THRESHOLDS
    return FitLabel.strong if fit >= t["Strong"] else FitLabel.good if fit >= t["Good"] else \
        FitLabel.fair if fit >= t["Fair"] else FitLabel.limited


def score_fit(job: Job, rms: list[RequirementMatch], idx: EvidenceIndex, soft: Optional[float]) -> dict:
    req = [m for m in rms if m.category == "required"]
    pref = [m for m in rms if m.category == "preferred"]
    comps: dict[str, Optional[float]] = {
        "required": sum(map(_credit, req)) / len(req) if req else None,
        "preferred": sum(map(_credit, pref)) / len(pref) if pref else None,
        "project_alignment": (sum(1 for m in req if m.state == RS.supported and any(
            idx.by_id[i].section in STRONG_SECTIONS for i in m.evidence_ids)) / len(req)) if req else None,
        "soft_preference": soft,
    }
    w = {k: v for k, v in config.FIT_WEIGHTS.items() if comps[k] is not None}
    total = sum(w.values())
    raw = sum(w[k] * comps[k] for k in w) / total if (req and total) else None
    limited = bool(req) and len(req) < config.FEW_REQUIREMENTS_MIN
    fit = None if raw is None else min(raw, config.FEW_REQUIREMENTS_FIT_CAP) if limited else raw
    allm = req + pref
    unknown = (sum(m.state == RS.unknown for m in allm) / len(allm)) if allm else None
    return {"components": comps, "weights": {k: v / total for k, v in w.items()} if total else {},
            "fit_uncapped": raw, "fit": fit, "limited": limited, "unknown_coverage": unknown}


def record_id(cand: Candidate, job: Job, intent_hash: str, version: str) -> str:
    key = f"{cand.id}|{cand.revision}|{job.id}|{job.revision}|{intent_hash}|{version}"
    return hashlib.sha1(key.encode()).hexdigest()[:16]


def build_record(job: Job, cand: Candidate, idx: EvidenceIndex, intent: Intent, gate: GateResult,
                 rrf_norm: Optional[float], vocab: Optional[Vocab] = None) -> MatchRecord:
    vocab = vocab or load_vocab()
    missing = {canon(s, vocab) for s in cand.confirmed_missing_skills}
    rms = requirements(job, idx, missing, vocab)
    sc = score_fit(job, rms, idx, soft_alignment(job, intent, vocab))
    fit = sc["fit"]
    score = None if fit is None or rrf_norm is None else round(
        config.FIT_WEIGHT * fit + (1 - config.FIT_WEIGHT) * rrf_norm, 6)
    ver = matcher_version()
    comps = {k: (None if v is None else round(v, 6)) for k, v in sc["components"].items()}
    comps.update({f"w_{k}": round(v, 6) for k, v in sc["weights"].items()})
    comps["fit_uncapped"] = None if sc["fit_uncapped"] is None else round(sc["fit_uncapped"], 6)
    return MatchRecord(
        id=record_id(cand, job, intent.canonical_hash, ver), candidate_id=cand.id, candidate_revision=cand.revision,
        job_id=job.id, job_revision=job.revision, intent_hash=intent.canonical_hash, matcher_version=ver,
        component_scores=comps, fit=None if fit is None else round(fit, 6),
        rrf_norm=None if rrf_norm is None else round(rrf_norm, 6), score=score, fit_label=label_for(fit),
        limited_requirement_info=sc["limited"],
        unknown_coverage=None if sc["unknown_coverage"] is None else round(sc["unknown_coverage"], 6),
        eligibility_state=gate.state,
        exclusion_reasons=[r.code for r in gate.reasons if r.severity in (EXCLUDE, VERIFY)],
        requirement_matches=rms, computed_at=config.FIXTURE_NOW)


def explain(rec: MatchRecord) -> list[str]:
    """Explanation rebuilt from the stored components only (no separate verdict). One fact per line."""
    c = rec.component_scores
    if rec.fit is None:
        return ["Insufficient information: no required skills could be extracted from this posting, so no fit score is given."]
    names = {"required": "required skills", "preferred": "preferred skills", "project_alignment": "project and experience alignment",
             "soft_preference": "role-term match"}
    parts = [f"{names.get(k.removeprefix('w_'), k.removeprefix('w_'))} {c[k.removeprefix('w_')]:.2f} x {c[k]:.2f}"
             for k in c if k.startswith("w_")]
    lines = [f"Fit score {rec.fit:.2f} = " + " + ".join(parts) + f" (before any cap: {c['fit_uncapped']:.2f})."]
    if rec.limited_requirement_info:
        lines.append(f"Limited requirement info: fewer than {config.FEW_REQUIREMENTS_MIN} required requirements, "
                     f"so the fit is capped at {config.FEW_REQUIREMENTS_FIT_CAP:.2f}.")
    lines.append(f"Fit label: {rec.fit_label.value}.")
    if rec.unknown_coverage:      # never print "0% ... have no evidence"
        lines.append(f"{rec.unknown_coverage:.0%} of the requirements have no evidence in your profile yet.")
    if rec.score is not None:
        lines.append(f"Ranking score {rec.score:.2f} = {config.FIT_WEIGHT:.1f} x fit + "
                     f"{1 - config.FIT_WEIGHT:.1f} x search relevance {rec.rrf_norm:.2f}.")
    lines += [m.explanation for m in rec.requirement_matches]
    return lines
