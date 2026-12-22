"""M11 resume tailoring: reviewable bullet edits for one job. The VALIDATOR is the deliverable.

Hard rules (every edit, whether rule-based, LLM-proposed or typed by the user, passes through `validate_edit`):
  1. A skill may be ADDED to a bullet only if evidence for it shares the bullet's parent_id (the same project or
     role) in a project/experience entry. Certifications, Skills-list-only items, unknown skills, skills from
     another project, and skills the user confirmed missing are always refused.
  2. No new numbers (metrics, dates, years) and no new words other than a few filler words, skills that passed
     rule 1, and canonical names of skills the bullet already names (alias -> canonical rewording).
  3. Reordering and rewording of existing facts is allowed. Nothing is ever applied automatically; the original
     resume PDF and the stored candidate are never edited in place (accepting creates a new profile revision).
Without an LLM the generator is purely rule-based (add evidenced skill, alias -> canonical term, reorder bullets).
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from typing import Optional

from ..schemas import Candidate, Entry, Evidence, Job, ResumePatch
from .llm import LLMProvider, NullProvider
from .match import STRONG_SECTIONS, build_evidence, canon, tag_text
from .normalize import Vocab, load_vocab

FILLER = frozenset({"using", "and", "with", "in", "the", "a", "an", "of", "for", "by", "via", "on", "to", "as", "plus"})
_WORD = re.compile(r"[a-z][a-z0-9+#]*(?:[.\-'][a-z0-9+#]+)*|\d+(?:[.,]\d+)*%?", re.I)
_NUM = re.compile(r"\d+(?:[.,]\d+)*%?")
MAX_SUGGESTIONS = 12


class Refused(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason, self.detail = reason, detail


@dataclass
class Validation:
    ok: bool
    reason: str = "ok"
    detail: str = ""
    added_skills: list[str] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)


def _words(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def find_bullet(cand: Candidate, bullet_id: str) -> Optional[tuple[Entry, int]]:
    for e in cand.projects + cand.experience:
        for i, b in enumerate(e.bullets):
            if b.id == bullet_id:
                return e, i
    return None


def _real_skills(tags: list[str], vocab: Vocab) -> set[str]:
    return {t for t in tags if t in vocab.data["skills"]}


def _linked(ev: list[Evidence], skill: str, parent: str, own_bullet: str) -> list[Evidence]:
    return [e for e in ev if skill in e.skill_tags and e.section in STRONG_SECTIONS and e.parent_id == parent
            and e.bullet_id != own_bullet]


def refusal_for_skill(ev: list[Evidence], skill: str, parent: str, own_bullet: str, missing: set[str]) -> Optional[tuple[str, str]]:
    """None if `skill` may be added to a bullet of entry `parent`; else (reason, human detail)."""
    if skill in missing:
        return "skill_confirmed_missing", f"you confirmed you do not have '{skill}'"
    if _linked(ev, skill, parent, own_bullet):
        return None
    has = [e for e in ev if skill in e.skill_tags]
    if any(e.section in STRONG_SECTIONS for e in has):
        return "skill_not_linked_to_context", f"'{skill}' is evidenced only in a different project or role"
    if any(e.section == "certifications" for e in has):
        return "certification_only", f"'{skill}' appears only in a certification name"
    if any(e.section == "skills" for e in has):
        return "skills_list_only", f"'{skill}' appears only in the Skills list, not in this project or role"
    return "skill_unknown", f"there is no evidence of '{skill}' in your profile"


def validate_edit(cand: Candidate, bullet_id: str, proposed: str, vocab: Optional[Vocab] = None,
                  ev: Optional[list[Evidence]] = None) -> Validation:
    vocab = vocab or load_vocab()
    found = find_bullet(cand, bullet_id)
    if found is None:
        return Validation(False, "unknown_bullet", bullet_id)
    entry, i = found
    original = entry.bullets[i].text
    proposed = proposed.strip()
    if not proposed:
        return Validation(False, "empty_text")
    if proposed == original:
        return Validation(False, "no_change")
    ev = ev if ev is not None else build_evidence(cand, vocab)
    missing = {canon(s, vocab) for s in cand.confirmed_missing_skills}
    t_old, t_new = set(tag_text(original, vocab)), set(tag_text(proposed, vocab))
    added = sorted(t_new - t_old)
    support: list[Evidence] = []
    for s in added:                                                    # rule 1
        bad = refusal_for_skill(ev, s, entry.id, bullet_id, missing)
        if bad:
            return Validation(False, bad[0], bad[1], added)
        support += _linked(ev, s, entry.id, bullet_id)[:2]
    old_nums, new_nums = [n for n in _NUM.findall(original)], [n for n in _NUM.findall(proposed)]
    extra_nums = [n for n in new_nums if n not in old_nums]
    if extra_nums:                                                     # rule 2: no invented metrics/dates
        return Validation(False, "invented_number", ", ".join(extra_nums), added)
    allowed = set(FILLER) | set(_words(original))
    for t in (t_old | set(added)):
        allowed |= set(_words(t))                                      # canonical names of skills already named / validated
    new_words = sorted({w for w in _words(proposed)} - allowed)
    if new_words:
        # Words the vocabulary does not know can still be skills the user listed or a certification title: say which.
        listed = {w for sk in cand.skills for w in _words(sk.name)}
        certs = {w for c in cand.certifications for w in _words(c)}
        hit_l, hit_c = [w for w in new_words if w in listed], [w for w in new_words if w in certs]
        if hit_l:
            return Validation(False, "skills_list_only", f"'{hit_l[0]}' appears only in the Skills list, not in this project or role", added)
        if hit_c:
            return Validation(False, "certification_only", f"'{hit_c[0]}' appears only in a certification name", added)
        return Validation(False, "unsupported_new_content", ", ".join(new_words), added)
    if not support:
        support = [e for e in ev if e.bullet_id == bullet_id][:1]      # rewording relies on the bullet itself
    return Validation(True, "ok", "", added, support)


def validate_reorder(cand: Candidate, entry_id: str, order: list[str]) -> Validation:
    e = next((x for x in cand.projects + cand.experience if x.id == entry_id), None)
    if e is None:
        return Validation(False, "unknown_entry", entry_id)
    if sorted(order) != sorted(b.id for b in e.bullets):
        return Validation(False, "reorder_changes_content", "the new order must contain exactly the same bullets")
    if order == [b.id for b in e.bullets]:
        return Validation(False, "no_change")
    return Validation(True)


# ---------------------------------------------------------------- generation
def _job_skills(job: Job) -> list[tuple[str, int, Optional[int]]]:
    """(skill, priority, group index). Required singles, then group members, then preferred."""
    out = [(s, 0, None) for s in job.required_skills]
    for gi, g in enumerate(job.required_skill_groups):
        out += [(s, 1, gi) for s in g.skills]
    out += [(s, 2, None) for s in job.preferred_skills]
    return out


def _pid(cand: Candidate, job: Job, kind: str, key: str, text: str) -> str:
    return hashlib.sha1(f"{cand.id}|{cand.revision}|{job.id}|{kind}|{key}|{text}".encode()).hexdigest()[:16]


def _joined(skills: list[str]) -> str:
    return skills[0] if len(skills) == 1 else ", ".join(skills[:-1]) + " and " + skills[-1]


def _surface(skill: str, parent: str, ev: list[Evidence], vocab: Vocab) -> str:
    """The skill as the resume itself writes it (e.g. 'PyTorch'), taken from same-entry evidence; else canonical."""
    for e in ev:
        if e.parent_id == parent and skill in e.skill_tags and e.section in STRONG_SECTIONS:
            for m in vocab.find(e.text):
                if m.targets == (skill,):
                    return e.text[m.start:m.end]
    return skill


def _alias_rewrite(text: str, wanted: set[str], vocab: Vocab) -> str:
    out, last = [], 0
    for m in vocab.find(text):
        c = m.targets[0]
        surface = text[m.start:m.end]
        if len(m.targets) == 1 and c in wanted and surface.lower() != c and c not in vocab.data.get("case_sensitive", {}):
            out += [text[last:m.start], c]
            last = m.end
    return "".join(out) + text[last:] if out else text


def suggest(cand: Candidate, job: Job, provider: Optional[LLMProvider] = None, max_n: int = MAX_SUGGESTIONS) -> list[ResumePatch]:
    """Validated, evidence-backed suggestions for `job`. Nothing is applied here."""
    vocab, provider = load_vocab(), provider or NullProvider()
    ev = build_evidence(cand, vocab)
    ev_by_id = {e.id: e for e in ev}
    jskills = _job_skills(job)
    wanted = {s for s, _, _ in jskills}
    missing = {canon(s, vocab) for s in cand.confirmed_missing_skills}
    out: list[tuple[tuple, ResumePatch]] = []

    def mk(kind, entry, bullet, proposed, v, rationale, rank, **kw):
        ev_list = [{"id": e.id, "section": e.section, "parent_id": e.parent_id, "text": e.text} for e in v.evidence]
        p = ResumePatch(id=_pid(cand, job, kind, bullet.id if bullet else entry.id, proposed or ",".join(kw.get("proposed_order", []))),
                        resume_id=cand.resume_id or f"profile:{cand.id}", original_bullet_id=bullet.id if bullet else "",
                        original_text=bullet.text if bullet else "", proposed_text=proposed or "",
                        supporting_evidence_ids=[e.id for e in v.evidence], validation_state="valid", kind=kind,
                        candidate_id=cand.id, candidate_revision=cand.revision, job_id=job.id, entry_id=entry.id,
                        added_skills=v.added_skills, evidence=ev_list, rationale=rationale, **kw)
        out.append((rank, p))

    for entry in cand.projects + cand.experience:
        btags = {b.id: set(tag_text(b.text, vocab)) for b in entry.bullets}
        scores = {bid: len(t & wanted) for bid, t in btags.items()}
        named_in_entry = set().union(*btags.values()) if btags else set()
        proposed_here: set[str] = set()
        for b in sorted(entry.bullets, key=lambda b: -scores[b.id]):          # most job-relevant bullet first
            tags = btags[b.id]
            # (a) surface a skill the entry shows only in its title / "Skills used" line, not in any bullet.
            #     Each skill is proposed for ONE bullet per entry. A group ("any one of") is one requirement.
            have_groups = {gi for s, _, gi in jskills if gi is not None and s in named_in_entry}
            picks: list[str] = []
            picked_groups: set[int] = set()
            for s, pr, gi in jskills:
                if s in named_in_entry or s in proposed_here or s in picks or s in missing:
                    continue
                if gi is not None and (gi in have_groups or gi in picked_groups):
                    continue
                if refusal_for_skill(ev, s, entry.id, b.id, missing) is None:
                    picks.append(s)
                    if gi is not None:
                        picked_groups.add(gi)
                if len(picks) == 2:
                    break
            if picks:
                names = [_surface(s, entry.id, ev, vocab) for s in picks]
                base = b.text.rstrip().rstrip(".")
                proposed = f"{base}, using {_joined(names)}."
                v = validate_edit(cand, b.id, proposed, vocab, ev)
                if v.ok:
                    proposed_here |= set(picks)
                    mk("add_skill", entry, b, proposed, v,
                       f"The job asks for {_joined(names)}; your {entry.title.split(' - ')[0]} entry shows it only outside the bullets. "
                       "Check that this bullet's work really used it before accepting.", (0, -scores[b.id], entry.id, b.id))
            # (b) say it the job's way: alias -> canonical term (same fact, different word)
            alt = _alias_rewrite(b.text, wanted, vocab)
            if alt != b.text:
                v = validate_edit(cand, b.id, alt, vocab, ev)
                if v.ok:
                    mk("alias_term", entry, b, alt, v, "Same fact, worded with the term the job uses.", (1, 0, entry.id, b.id))
            # (c) optional LLM rewrite: same validator, so it cannot add anything the rules forbid
            llm = provider.rewrite_bullet(b.text, sorted(wanted))
            if llm:
                v = validate_edit(cand, b.id, llm, vocab, ev)
                if v.ok:
                    mk("llm_rewrite", entry, b, llm, v, "Reworded by the optional language model; validated like any edit.", (2, 0, entry.id, b.id))
        # (d) put the bullets that match the job first (same bullets, new order)
        order = [b.id for b in sorted(entry.bullets, key=lambda b: -scores[b.id])]     # stable sort keeps ties in order
        if order != [b.id for b in entry.bullets] and validate_reorder(cand, entry.id, order).ok:
            v = Validation(True, evidence=[e for e in ev if e.bullet_id == order[0]][:1])
            mk("reorder", entry, None, None, v, "Moves the bullet that matches this job most to the top; no wording changes.",
               (3, 0, entry.id, ""), original_order=[b.id for b in entry.bullets], proposed_order=order)
    out.sort(key=lambda t: t[0])
    return [p for _, p in out[:max_n]]


# ---------------------------------------------------------------- manual / stored patches
def make_manual_patch(cand: Candidate, job: Optional[Job], bullet_id: str, proposed: str) -> ResumePatch:
    """A user-typed edit. Refused (raises) unless it passes the same validator."""
    v = validate_edit(cand, bullet_id, proposed)
    if not v.ok:
        raise Refused(v.reason, v.detail)
    entry, i = find_bullet(cand, bullet_id)  # type: ignore[misc]
    b = entry.bullets[i]
    key = job.id if job else "manual"
    pid = hashlib.sha1(f"{cand.id}|{cand.revision}|{key}|manual|{bullet_id}|{proposed}".encode()).hexdigest()[:16]
    return ResumePatch(id=pid, resume_id=cand.resume_id or f"profile:{cand.id}", original_bullet_id=bullet_id,
                       original_text=b.text, proposed_text=proposed.strip(), supporting_evidence_ids=[e.id for e in v.evidence],
                       validation_state="valid", kind="manual", candidate_id=cand.id, candidate_revision=cand.revision,
                       job_id=job.id if job else None, entry_id=entry.id, added_skills=v.added_skills,
                       evidence=[{"id": e.id, "section": e.section, "parent_id": e.parent_id, "text": e.text} for e in v.evidence],
                       rationale="Typed by you; passed the same evidence checks as a suggestion.")


def applies(cand: Candidate, p: ResumePatch) -> Optional[str]:
    """None if the patch still applies to this profile revision, else the reason it does not."""
    if p.kind == "reorder":
        e = next((x for x in cand.projects + cand.experience if x.id == p.entry_id), None)
        if e is None or [b.id for b in e.bullets] != p.original_order:
            return "stale_original"
        return None if validate_reorder(cand, p.entry_id or "", p.proposed_order).ok else "reorder_changes_content"
    found = find_bullet(cand, p.original_bullet_id)
    if found is None or found[0].bullets[found[1]].text != p.original_text:
        return "stale_original"
    return None


def apply_patch(cand: Candidate, p: ResumePatch) -> Candidate:
    """Returns a modified COPY (revision is bumped by the caller). Re-validates against the current profile."""
    if p.validation_state != "valid":
        raise Refused("not_valid", p.validation_state)
    why = applies(cand, p)
    if why:
        raise Refused(why, "the bullet changed since this suggestion was made")
    data = cand.model_dump()
    if p.kind == "reorder":
        for sec in ("projects", "experience"):
            for e in data[sec]:
                if e["id"] == p.entry_id:
                    by = {b["id"]: b for b in e["bullets"]}
                    e["bullets"] = [by[i] for i in p.proposed_order]
    else:
        v = validate_edit(cand, p.original_bullet_id, p.proposed_text)       # never trust a stored 'valid'
        if not v.ok:
            raise Refused(v.reason, v.detail)
        for sec in ("projects", "experience"):
            for e in data[sec]:
                for b in e["bullets"]:
                    if b["id"] == p.original_bullet_id:
                        b["text"] = p.proposed_text
    return Candidate.model_validate(data)
