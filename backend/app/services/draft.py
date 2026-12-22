"""Full-resume tailoring: a per-job draft that mirrors the candidate's own resume layout.

The draft is stored apart from the evidence profile (saving it never creates a profile revision). Every piece of text goes
through the tailoring validator: bullets of a project or role are checked against the original bullet (`tailor.validate_edit`),
new bullets and free text can't name a skill the same project or role doesn't show, and no new numbers or invented
employers appear. The contact header is typed by the user and lives only in the local, git-ignored database.
"""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from typing import Optional

from pydantic import Field

from ..schemas import Base, Candidate, Job
from . import tailor
from .llm import LLMProvider
from .match import STRONG_SECTIONS, build_evidence, canon, tag_text
from .normalize import Vocab, load_vocab

# Same order as the candidate's resume: skills, education, experience, projects, certifications.
SECTION_ORDER = ["skills", "education", "experience", "projects", "certifications"]
TITLES = {"skills": "Technical skills", "education": "Education", "experience": "Experience", "projects": "Projects",
          "certifications": "Certifications", "custom": "Additional"}
_NUM = re.compile(r"\d+(?:[.,]\d+)*%?")


class DBullet(Base):
    id: str
    text: str
    source_id: Optional[str] = None          # the profile bullet this came from (None = typed here)


class DItem(Base):
    id: str
    heading: str = ""
    sub: str = ""
    entry_id: Optional[str] = None           # the profile project / role (None = added here)
    bullets: list[DBullet] = Field(default_factory=list)


class DSection(Base):
    id: str
    kind: str                                # skills | education | experience | projects | certifications | custom
    title: str
    items: list[DItem] = Field(default_factory=list)


class Header(Base):
    name: str = ""
    email: str = ""
    phone: str = ""
    links: list[str] = Field(default_factory=list)


class Draft(Base):
    candidate_id: str
    job_id: str
    candidate_revision: int
    header: Header = Field(default_factory=Header)
    sections: list[DSection] = Field(default_factory=list)


# ---------------------------------------------------------------- build
def _entry_score(cand: Candidate, entry, wanted: set[str], vocab: Vocab) -> int:
    tags = set()
    for b in entry.bullets:
        tags |= set(tag_text(b.text, vocab))
    tags |= {canon(s, vocab) for s in entry.skills_used}
    return len(tags & wanted)


def build(cand: Candidate, job: Job, header: Optional[Header] = None, provider: Optional[LLMProvider] = None) -> Draft:
    vocab = load_vocab()
    jskills = tailor._job_skills(job)
    wanted = {s for s, _, _ in jskills}
    missing = {canon(s, vocab) for s in cand.confirmed_missing_skills}
    # validated, rule-based rewordings (add an evidenced skill, say it the job's way): first one per bullet wins
    by_bullet = {}
    for p in tailor.suggest(cand, job, provider, max_n=200):
        if p.kind in ("add_skill", "alias_term", "llm_rewrite") and p.original_bullet_id not in by_bullet:
            by_bullet[p.original_bullet_id] = p.proposed_text
    sections: list[DSection] = []

    # skills: accepted, not confirmed missing; the ones the job wants first
    names = [s.name for s in cand.skills if s.accepted_by_user and canon(s.name, vocab) not in missing]
    names.sort(key=lambda n: 0 if canon(n, vocab) in wanted else 1)
    if names:
        text = ", ".join(vocab.display(canon(n, vocab)) if canon(n, vocab) in vocab.data["skills"] else n for n in names)
        sections.append(DSection(id="skills", kind="skills", title=TITLES["skills"],
                                 items=[DItem(id="skills:all", bullets=[DBullet(id="skills:text", text=text, source_id="skills")])]))
    if cand.education:
        sections.append(DSection(id="education", kind="education", title=TITLES["education"], items=[
            DItem(id=f"education:{i}", heading=e.degree, sub=e.institution + (f", {e.grad_year}" if e.grad_year else ""))
            for i, e in enumerate(cand.education)]))
    for kind, entries in (("experience", cand.experience), ("projects", cand.projects)):
        if not entries:
            continue
        ranked = sorted(entries, key=lambda e: -_entry_score(cand, e, wanted, vocab))      # stable: ties keep the resume's order
        items = []
        for e in ranked:
            bl = []
            for b in e.bullets:
                text = by_bullet.get(b.id, b.text)
                if text != b.text and not tailor.validate_edit(cand, b.id, text, vocab).ok:    # never trust a stored suggestion
                    text = b.text
                bl.append(DBullet(id=b.id, text=text, source_id=b.id))
            bl.sort(key=lambda b: -len(set(tag_text(b.text, vocab)) & wanted))
            items.append(DItem(id=f"{kind}:{e.id}", heading=e.title, sub=" | ".join(x for x in (e.org, e.dates) if x), entry_id=e.id, bullets=bl))
        sections.append(DSection(id=kind, kind=kind, title=TITLES[kind], items=items))
    if cand.certifications:
        certs = sorted(cand.certifications, key=lambda c: -len(set(tag_text(c, vocab)) & wanted))
        sections.append(DSection(id="certifications", kind="certifications", title=TITLES["certifications"],
                                 items=[DItem(id=f"certifications:{i}", heading=c) for i, c in enumerate(certs)]))
    order = {k: i for i, k in enumerate(SECTION_ORDER)}
    sections.sort(key=lambda s: order.get(s.kind, 99))
    return Draft(candidate_id=cand.id, job_id=job.id, candidate_revision=cand.revision, header=header or Header(), sections=sections)


# ---------------------------------------------------------------- validate
PLAIN = {
    "skill_confirmed_missing": "You told us you don't have {s}, so it can't be named.",
    "skill_not_linked_to_context": "{s} is shown only in a different project or role, so it can't be added here.",
    "certification_only": "{s} appears only in a certification name, so it can't be added here.",
    "skills_list_only": "{s} is only in your skills list, not in this project or role, so it can't be added here.",
    "skill_unknown": "Nothing in your profile shows {s}.",
    "invented_number": "That adds a number that isn't in your resume: {d}.",
    "unsupported_new_content": "That adds wording your resume doesn't support: {d}.",
    "moved_bullet": "This bullet belongs to a different project or role. Move it back, or retype it here as a new bullet.",
    "invented_details": "That changes details that come from your resume ({d}). Edit your profile instead.",
}


def _typed(raw: str, text: str) -> str:
    """The word as the user typed it (case kept); falls back to the stored form."""
    m = re.search(r"(?<![\w])" + re.escape(raw) + r"(?![\w])", text or "", re.I)
    return m.group(0) if m else raw


def _plain(vocab: Vocab, reason: str, detail: str = "", text: str = "") -> str:
    """A plain sentence. Known skills use their proper casing (PyTorch); anything else is shown as the user typed it."""
    m = re.search(r"'([^']+)'", detail)
    if m:
        raw = m.group(1)
        s = vocab.data.get("display", {}).get(raw) or _typed(raw, text)
    else:
        s = "that skill"
    d = ", ".join(vocab.data.get("display", {}).get(w) or _typed(w, text) for w in [x.strip() for x in detail.split(",")] if w) if not m else detail
    return PLAIN.get(reason, "That change isn't supported by your resume.").format(s=s, d=d)


def _numbers(text: str) -> set[str]:
    return set(_NUM.findall(text))


def _wordset(text: str) -> set[str]:
    return set(tailor._words(text))


def _profile_numbers(cand: Candidate) -> set[str]:
    texts = [b.text for e in cand.projects + cand.experience for b in e.bullets] + [e.dates or "" for e in cand.projects + cand.experience]
    texts += [str(e.grad_year or "") for e in cand.education] + cand.certifications
    return set().union(*(_numbers(t) for t in texts)) if texts else set()


def validate(cand: Candidate, draft: Draft) -> list[dict]:
    """Every problem in the draft, in plain words. An empty list means it may be saved and exported."""
    vocab = load_vocab()
    ev = build_evidence(cand, vocab)
    missing = {canon(s, vocab) for s in cand.confirmed_missing_skills}
    entries = {e.id: e for e in cand.projects + cand.experience}
    out: list[dict] = []

    def bad(sec, item, bullet, field, reason, detail="", text=""):
        out.append({"section_id": sec.id, "item_id": item.id if item else None, "bullet_id": bullet.id if bullet else None,
                    "field": field, "reason": reason, "message": _plain(vocab, reason, detail, text)})

    strong_anywhere = {t for e in ev if e.section in STRONG_SECTIONS for t in e.skill_tags}
    all_nums = _profile_numbers(cand)

    def free_text_skills(sec, item, bullet, field, text):
        for s in sorted(set(tag_text(text, vocab))):
            if s in missing:
                return bad(sec, item, bullet, field, "skill_confirmed_missing", f"'{s}'", text)
            if s not in strong_anywhere:
                r = tailor.refusal_for_skill(ev, s, "", "", missing)
                return bad(sec, item, bullet, field, r[0] if r else "skill_unknown", f"'{s}'", text)
        new = _numbers(text) - all_nums
        if new:
            return bad(sec, item, bullet, field, "invented_number", ", ".join(sorted(new)))

    for sec in draft.sections:
        if sec.kind == "skills":
            accepted = {canon(s.name, vocab) for s in cand.skills if s.accepted_by_user}
            accepted_raw = {s.name.lower() for s in cand.skills if s.accepted_by_user}
            for item in sec.items:
                for b in item.bullets:
                    for tok in [t.strip() for t in re.split(r"[,;\n]", b.text) if t.strip()]:
                        tags = tag_text(tok, vocab)
                        if not tags:
                            if tok.lower() not in accepted_raw:
                                bad(sec, item, b, "skills", "skill_unknown", f"'{tok}'", tok)
                            continue
                        for s in tags:
                            if s in missing:
                                bad(sec, item, b, "skills", "skill_confirmed_missing", f"'{s}'", tok)
                            elif s not in accepted and s not in strong_anywhere:
                                r = tailor.refusal_for_skill(ev, s, "", "", missing)
                                bad(sec, item, b, "skills", r[0] if r else "skill_unknown", f"'{s}'", tok)
            continue
        if sec.kind in ("education", "certifications"):
            if sec.kind == "education":
                orig = [(e.degree, e.institution + (f", {e.grad_year}" if e.grad_year else "")) for e in cand.education]
                allowed = _wordset(" ".join(a + " " + b for a, b in orig)) | tailor.FILLER
                nums = _numbers(" ".join(a + " " + b for a, b in orig))
                text_of = lambda it: it.heading + " " + it.sub                      # noqa: E731
            else:
                allowed = _wordset(" ".join(cand.certifications)) | tailor.FILLER
                nums = _numbers(" ".join(cand.certifications))
                text_of = lambda it: it.heading                                     # noqa: E731
            for item in sec.items:
                t = text_of(item)
                new_w = sorted(_wordset(t) - allowed)
                new_n = sorted(_numbers(t) - nums)
                if new_w or new_n:
                    bad(sec, item, None, "heading", "invented_details", ", ".join(new_w + new_n), t)
            continue
        for item in sec.items:
            entry = entries.get(item.entry_id or "")
            head = item.heading + " " + item.sub
            if entry is not None:                                                    # employer / title / dates come from the resume
                orig = " ".join(x for x in (entry.title, entry.org or "", entry.dates or "") if x)
                new_w = sorted(_wordset(head) - _wordset(orig) - tailor.FILLER)
                new_n = sorted(_numbers(head) - _numbers(orig))
                if new_w or new_n:
                    bad(sec, item, None, "heading", "invented_details", ", ".join(new_w + new_n), head)
            elif sec.kind != "custom" or item.heading:
                free_text_skills(sec, item, None, "heading", head)
            for b in item.bullets:
                text = b.text.strip()
                if not text:
                    continue
                found = tailor.find_bullet(cand, b.source_id) if b.source_id else None
                if found is not None:
                    owner, i = found
                    if entry is None or owner.id != entry.id:
                        bad(sec, item, b, "bullet", "moved_bullet"); continue
                    if text == owner.bullets[i].text.strip():
                        continue
                    v = tailor.validate_edit(cand, b.source_id, text, vocab, ev)
                    if not v.ok and v.reason != "no_change":
                        bad(sec, item, b, "bullet", v.reason, v.detail, text)
                elif entry is not None:                                              # a new bullet inside a real project / role
                    for s in sorted(set(tag_text(text, vocab))):
                        r = tailor.refusal_for_skill(ev, s, entry.id, "", missing)
                        if r:
                            bad(sec, item, b, "bullet", r[0], f"'{s}'", text); break
                    else:
                        own_nums = _numbers(" ".join(x.text for x in entry.bullets) + " " + (entry.dates or "") + " " + entry.title)
                        new = _numbers(text) - own_nums
                        if new:
                            bad(sec, item, b, "bullet", "invented_number", ", ".join(sorted(new)), text)
                else:
                    free_text_skills(sec, item, b, "bullet", text)
    return out


# ---------------------------------------------------------------- storage (local database only)
def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def load_header(conn: sqlite3.Connection, cid: str) -> Header:
    row = conn.execute("SELECT body FROM resume_headers WHERE candidate_id=?", (cid,)).fetchone()
    return Header.model_validate_json(row["body"]) if row else Header()


def get_saved(conn: sqlite3.Connection, cid: str, job_id: str) -> Optional[dict]:
    row = conn.execute("SELECT body, base, saved_at FROM resume_drafts WHERE candidate_id=? AND job_id=?", (cid, job_id)).fetchone()
    if not row:
        return None
    return {"draft": Draft.model_validate_json(row["body"]), "base": Draft.model_validate_json(row["base"]), "saved_at": row["saved_at"]}


def save(conn: sqlite3.Connection, draft: Draft, base: Draft) -> str:
    """One draft per profile and job. Also remembers the header for the next draft. Creates NO profile revision."""
    at = _now()
    conn.execute("INSERT OR REPLACE INTO resume_drafts (candidate_id, job_id, body, base, saved_at) VALUES (?,?,?,?,?)",
                 (draft.candidate_id, draft.job_id, draft.model_dump_json(), base.model_dump_json(), at))
    conn.execute("INSERT OR REPLACE INTO resume_headers (candidate_id, body) VALUES (?,?)",
                 (draft.candidate_id, draft.header.model_dump_json()))
    conn.commit()
    return at
