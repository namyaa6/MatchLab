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
from .match import STRONG_SECTIONS, EvidenceIndex, build_evidence, canon, tag_text, requirements
from .normalize import Vocab, load_vocab

# Same order as the candidate's resume: skills, education, experience, projects, certifications.
SECTION_ORDER = ["summary", "skills", "education", "experience", "projects", "certifications"]
TITLES = {"summary": "Summary", "skills": "Technical skills", "education": "Education", "experience": "Experience", "projects": "Projects",
          "certifications": "Certifications", "custom": "Additional"}
_NUM = re.compile(r"\d+(?:[.,]\d+)*%?")


class DBullet(Base):
    id: str
    text: str
    source_id: Optional[str] = None          # the profile bullet this came from (None = typed here)
    bold: list[str] = Field(default_factory=list)   # phrases to show in bold (the resume's own emphasis); formatting only


class DItem(Base):
    id: str
    heading: str = ""
    sub: str = ""
    entry_id: Optional[str] = None           # the profile project / role (None = added here)
    skills_used: list[str] = Field(default_factory=list)   # the entry's own "Skills used" list (reordered, never added to)
    bullets: list[DBullet] = Field(default_factory=list)


class DSection(Base):
    id: str
    kind: str                                # summary | skills | education | experience | projects | certifications | custom
    title: str
    items: list[DItem] = Field(default_factory=list)


class Header(Base):
    name: str = ""
    email: str = ""
    phone: str = ""
    links: list[str] = Field(default_factory=list)
    tagline: str = ""                        # typed by the user (e.g. a target role); local database only
    location: str = ""                       # typed by the user, or the profile's location if it holds one


# Bump this whenever the rules that BUILD a draft change (what it contains, how skills are listed, the tagline, ...).
# A saved draft stamped with an older number is stale and is rebuilt when it is opened. Unstamped (old) drafts count as 0.
DRAFT_VERSION = 1


class Draft(Base):
    candidate_id: str
    job_id: str
    candidate_revision: int                  # the profile revision this draft was built from (or last saved against)
    draft_version: int = 0                   # DRAFT_VERSION when it was built; 0 = saved before drafts were stamped
    header: Header = Field(default_factory=Header)
    sections: list[DSection] = Field(default_factory=list)


# ---------------------------------------------------------------- build
# A broad skill name is redundant next to a narrower one that already says it. Containment ("LLM" in "LLM fine-tuning")
# is automatic; "machine learning" has no containing name, so it is covered by this list of narrower ML skills.
_ML_SPECIFIC = {"scikit-learn", "lightgbm", "xgboost", "pytorch", "tensorflow", "keras", "deep learning",
                "hugging face transformers", "peft", "lora/qlora", "llm fine-tuning", "model evaluation"}


# Bold for numbers: when the profile came from an uploaded resume, the resume's own bold phrases are kept. When the profile
# carries no formatting (typed or sample profiles), numbers with a percent sign, a plus sign or a unit are bolded instead.
_METRIC = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?(?:%|\+|\s?(?:MB|GB|KB|ms|x|k|K|M)\b)")


def auto_bold(text: str) -> list[str]:
    return list(dict.fromkeys(m.group(0) for m in _METRIC.finditer(text or "")))


def drop_generic_skills(names: list[str]) -> list[str]:
    """Drop a broad skill from the line when a more specific one is already there. Only removes names, never adds."""
    low = [n.lower() for n in names]

    def covered(i: int) -> bool:
        me = low[i]
        for j, other in enumerate(low):
            if j != i and other != me and re.search(r"(?<![\w+#])" + re.escape(me) + r"(?![\w+#])", other):
                return True
        return me == "machine learning" and any(o in _ML_SPECIFIC for o in low)
    return [n for i, n in enumerate(names) if not covered(i)]


# ---------------------------------------------------------------- tailored tagline (rule-based, deterministic, no LLM)
TAGLINE_MAX = 90
_NOISE_TAIL = re.compile(r"\s*(?:\(.*?\)|\[.*?\]|\s[@|\u2013\u2014-]\s.*$|\sat\s.*$|,.*$)")
_MONEY = re.compile(r"(?:[\u20b9$\u20ac\u00a3]\s?[\d,.]+\w*|\b\d[\d,.]*\s?(?:k|lpa|inr|usd|/\s?(?:mo|month))\b|\bstipend\b|\bpaid\b|\bunpaid\b|\bremote\b|\bhybrid\b|\bon-?site\b)", re.I)
_DEGREES = (("bachelor of technology", "B.Tech"), ("bachelor of engineering", "B.E."), ("bachelor of science", "B.Sc"),
            ("master of technology", "M.Tech"), ("master of science", "M.Sc"))
_FIELD_SHORT = (("artificial intelligence", "AI"), ("machine learning", "ML"), ("computer science", "CS"),
                ("information technology", "IT"), ("data science", "Data Science"))


def tidy_title(title: str, company: str = "") -> str:
    """The job's title without company, brackets, location, pay words or anything after a comma. Level words ('Intern') stay."""
    t = title or ""
    if company:
        t = re.sub(re.escape(company), "", t, flags=re.I)
    t = _MONEY.sub("", t)
    t = _NOISE_TAIL.sub("", t)
    return re.sub(r"\s{2,}", " ", t).strip(" -|,:")


def short_field(cand: Candidate) -> str:
    """Degree plus field from the first education entry, shortened ('B.Tech in Artificial Intelligence and Machine Learning' -> 'B.Tech AI & ML')."""
    if not cand.education:
        return ""
    t = (cand.education[0].degree or "").strip()
    for long, short in _DEGREES:
        t = re.sub(long, short, t, flags=re.I)
    for long, short in _FIELD_SHORT:
        t = re.sub(long, short, t, flags=re.I)
    t = re.sub(r"\s+and\s+", " & ", t, flags=re.I)
    t = re.sub(r"\s+(?:in|of)\s+", " ", t, flags=re.I)
    t = re.sub(r"\s*\([^)]*\)", "", t)
    return re.sub(r"\s{2,}", " ", t).strip()


def tagline_skills(cand: Candidate, job: Job, vocab: Optional[Vocab] = None, limit: int = 3) -> list[str]:
    """Up to `limit` skills the job REQUIRES and the profile SUPPORTS (never partial, unknown or missing), in the job's own order."""
    vocab = vocab or load_vocab()
    missing = {canon(s, vocab) for s in cand.confirmed_missing_skills}
    idx = EvidenceIndex(build_evidence(cand, vocab))
    out: list[str] = []
    for m in requirements(job, idx, missing, vocab):
        if m.category != "required" or m.state.value != "supported":
            continue
        skill = m.matched_via if m.group_members else m.requirement_id          # an any-of group counts once, by the member that is supported
        if skill and skill not in out and skill not in missing:
            out.append(skill)
    names = drop_generic_skills([vocab.display(s) for s in out])
    return names[:limit]


def make_tagline(cand: Candidate, job: Job, vocab: Optional[Vocab] = None) -> str:
    """'<Role> candidate | <field of study> | <skill> · <skill> · <skill>'. Over TAGLINE_MAX the field of study goes first, then the last skill."""
    role = tidy_title(job.title, job.company)
    if not role:
        return ""
    mid = (cand.tagline or "").strip() or short_field(cand)
    skills = tagline_skills(cand, job, vocab)

    def join(m: str, sk: list[str]) -> str:
        return " | ".join(p for p in (f"{role} candidate", m, " \u00b7 ".join(sk)) if p)
    line = join(mid, skills)
    if len(line) > TAGLINE_MAX:
        mid = ""
        line = join(mid, skills)
    while len(line) > TAGLINE_MAX and skills:
        skills = skills[:-1]
        line = join(mid, skills)
    return line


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
    has_format = any(b.bold for e in cand.projects + cand.experience for b in e.bullets)       # did the uploaded resume carry its bold phrases?

    # summary: the resume's own text, verbatim. No summary in the profile = an empty optional section to type into.
    sections.append(DSection(id="summary", kind="summary", title=TITLES["summary"], items=[
        DItem(id="summary:0", bullets=[DBullet(id="summary:text", text=(cand.summary or "").strip(), source_id="summary" if cand.summary else None)])]))

    # skills: accepted, not confirmed missing; the ones the job wants first
    names = [s.name for s in cand.skills if s.accepted_by_user and canon(s.name, vocab) not in missing]
    names.sort(key=lambda n: 0 if canon(n, vocab) in wanted else 1)
    upload = cand.id.startswith("upload_")           # uploads keep the resume's own spelling
    def nice(n: str) -> str:
        return n if upload else (vocab.display(canon(n, vocab)) if canon(n, vocab) in vocab.data["skills"] else vocab.display_name(n))
    shown = {n: nice(n) for n in names}
    keep = set(drop_generic_skills(list(shown.values())))
    names = [n for n in names if shown[n] in keep]
    if names:
        cats = [c for c in cand.skill_categories if c.skills]
        if cats:                                     # the resume's own categories, in its order; a skill sits in the first category that lists it
            placed: set[str] = set()
            items = []
            for ci, c in enumerate(cats):
                members = {canon(x, vocab) for x in c.skills}
                line = [n for n in names if canon(n, vocab) in members and canon(n, vocab) not in placed]
                placed |= {canon(n, vocab) for n in line}
                if line:
                    items.append(DItem(id=f"skills:{ci}", heading=c.name,
                                       bullets=[DBullet(id=f"skills:{ci}:text", text=", ".join(shown[n] for n in line), source_id="skills")]))
            rest = [n for n in names if canon(n, vocab) not in placed]
            if rest:
                items.append(DItem(id="skills:other", heading="Other", bullets=[DBullet(id="skills:other:text", text=", ".join(shown[n] for n in rest), source_id="skills")]))
        else:
            items = [DItem(id="skills:all", bullets=[DBullet(id="skills:text", text=", ".join(shown[n] for n in names), source_id="skills")])]
        sections.append(DSection(id="skills", kind="skills", title=TITLES["skills"], items=items))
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
                bl.append(DBullet(id=b.id, text=text, source_id=b.id,
                                  bold=[x for x in b.bold if x in text] if has_format else auto_bold(text)))
            bl.sort(key=lambda b: -len(set(tag_text(b.text, vocab)) & wanted))
            used = [u for u in e.skills_used if canon(u, vocab) not in missing]
            used.sort(key=lambda u: 0 if canon(u, vocab) in wanted else 1)                       # reordered for the job; nothing added
            used = [nice(u) for u in used]
            items.append(DItem(id=f"{kind}:{e.id}", heading=e.title, sub=" | ".join(x for x in (e.org, e.dates) if x), entry_id=e.id,
                               skills_used=used, bullets=bl))
        sections.append(DSection(id=kind, kind=kind, title=TITLES[kind], items=items))
    if cand.certifications:
        certs = sorted(cand.certifications, key=lambda c: -len(set(tag_text(c, vocab)) & wanted))
        sections.append(DSection(id="certifications", kind="certifications", title=TITLES["certifications"],
                                 items=[DItem(id=f"certifications:{i}", heading=c) for i, c in enumerate(certs)]))
    own = [k for k in cand.section_order if k in SECTION_ORDER]                 # an uploaded resume's own order, else the default
    order = {k: i for i, k in enumerate(own + [k for k in SECTION_ORDER if k not in own])}
    sections.sort(key=lambda s: order.get(s.kind, 99))
    hdr = (header or Header()).model_copy()
    hdr.tagline = make_tagline(cand, job, vocab)        # tailored to this job; a remembered tagline from another job is never carried over
    if not hdr.location and cand.location:
        hdr.location = cand.location                    # prefilled only because the profile already holds it
    return Draft(candidate_id=cand.id, job_id=job.id, candidate_revision=cand.revision, draft_version=DRAFT_VERSION, header=hdr, sections=sections)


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


def validate(cand: Candidate, draft: Draft, job: Optional[Job] = None) -> list[dict]:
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

    # tagline: exactly the one generated for this job from allowed parts (job title, the profile's education or own tagline, supported
    # required skills) is fine; anything else the user typed goes through the same free-text rules as every other text
    tag = draft.header.tagline.strip()
    if tag and not (job is not None and tag == make_tagline(cand, job, vocab)):
        allowed = {short_field(cand), (cand.tagline or "").strip()}               # words that come from the profile's education or own tagline
        if job is not None:
            allowed.add(f"{tidy_title(job.title, job.company)} candidate")          # words that come from the job's title
        rest = " | ".join(p for p in (x.strip() for x in tag.split("|")) if p and p not in allowed)
        free_text_skills(DSection(id="header", kind="header", title="Tagline"), None, None, "tagline", rest)

    for sec in draft.sections:
        if sec.kind == "summary":                    # the profile's own summary is fine as is; anything typed is checked like free text
            for item in sec.items:
                for b in item.bullets:
                    t = b.text.strip()
                    if t and t != (cand.summary or "").strip():
                        free_text_skills(sec, item, b, "bullet", t)
            continue
        if sec.kind == "skills":
            accepted = {canon(s.name, vocab) for s in cand.skills if s.accepted_by_user}
            accepted_raw = {s.name.lower() for s in cand.skills if s.accepted_by_user}
            labels = {c.name.strip().lower() for c in cand.skill_categories} | {"other"}
            for item in sec.items:
                if item.heading.strip() and item.heading.strip().lower() not in labels:      # a typed category label is free text
                    free_text_skills(sec, item, None, "heading", item.heading)
                for b in item.bullets:
                    for tok in [t.strip() for t in re.split(r"[,;\n]", b.text) if t.strip()]:
                        if tok.lower() in accepted_raw and canon(tok, vocab) not in missing:
                            continue                  # the user's own accepted skill, named as they accepted it (e.g. "Data Structures & Algorithms")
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
            if item.skills_used:                                                      # only the entry's own skills, or ones its own bullets show
                own = {u.lower() for u in (entry.skills_used if entry is not None else [])}
                for tok in [t.strip() for t in item.skills_used if t.strip()]:
                    if tok.lower() in own:
                        continue
                    tags = tag_text(tok, vocab)
                    if not tags:
                        bad(sec, item, None, "skills_used", "skill_unknown", f"'{tok}'", tok)
                    for sk in tags:
                        r = ("skill_confirmed_missing",) if sk in missing else (tailor.refusal_for_skill(ev, sk, entry.id if entry is not None else "", "", missing))
                        if r:
                            bad(sec, item, None, "skills_used", r[0], f"'{sk}'", tok)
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


# ---------------------------------------------------------------- "Original vs tailored" (read-only; computed from the draft and the profile, nothing generated)
def _clip(t: str, n: int = 70) -> str:
    t = " ".join((t or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "\u2026"


def _what_changed(old: str, new: str) -> str:
    """The words that were added and removed, e.g. 'added "using Docker."'. Falls back to a short before / after."""
    import difflib
    a, b = old.split(), new.split()
    added, removed = [], []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op in ("insert", "replace"):
            added.append(" ".join(b[j1:j2]))
        if op in ("delete", "replace"):
            removed.append(" ".join(a[i1:i2]))
    parts = ([f"added \u201c{_clip('; '.join(added), 60)}\u201d"] if added else []) + ([f"removed \u201c{_clip('; '.join(removed), 60)}\u201d"] if removed else [])
    return " and ".join(parts) or "whitespace only"


def compare(cand: Candidate, draft: Draft, original_available: bool = False) -> dict:
    """Per section, in plain lines, what differs between the draft and the profile's own content: order, dropped or added items,
    reworded bullets, skills added / removed / reordered. The draft is compared as it is now (including the user's edits)."""
    vocab = load_vocab()
    uploaded = original_available
    out: list[dict] = []

    def add(sec_id: str, title: str, lines: list[str]):
        out.append({"id": sec_id, "title": title, "lines": lines or ["No changes."]})

    h = draft.header
    add("header", "Header", ([f"Tagline: \u201c{_clip(h.tagline, 110)}\u201d (not part of the original)."] if h.tagline.strip() else []))

    for sec in draft.sections:
        lines: list[str] = []
        if sec.kind == "summary":
            now = " ".join((sec.items[0].bullets[0].text if sec.items and sec.items[0].bullets else "").split())
            was = " ".join((cand.summary or "").split())
            if now and not was:
                lines.append("A summary was typed here; the profile has none.")
            elif was and not now:
                lines.append("The summary was removed.")
            elif now != was:
                lines.append("The summary text was edited.")
        elif sec.kind == "skills":
            have = [s.name for s in cand.skills if s.accepted_by_user]
            missing = {canon(x, vocab) for x in cand.confirmed_missing_skills}
            have = [n for n in have if canon(n, vocab) not in missing]
            toks = [t.strip() for it in sec.items for b in it.bullets for t in b.text.split(",") if t.strip()]
            c_have = [canon(n, vocab) for n in have]
            c_now = [canon(t, vocab) for t in toks]
            added = [t for t, c in zip(toks, c_now) if c not in c_have]
            removed = [n for n, c in zip(have, c_have) if c not in c_now]
            if added:
                lines.append("Skills added: " + ", ".join(dict.fromkeys(added)) + ".")
            if removed:
                lines.append("Skills left out: " + ", ".join(vocab.display_name(n) for n in removed) + ".")
            common_now = [c for c in c_now if c in c_have]
            common_was = [c for c in c_have if c in c_now]
            if common_now != common_was:
                lines.append("Skills reordered: the ones this role asks for come first.")
        elif sec.kind in ("experience", "projects"):
            entries = cand.experience if sec.kind == "experience" else cand.projects
            by_id = {e.id: e for e in entries}
            kept = [i.entry_id for i in sec.items if i.entry_id in by_id]
            if kept != [e.id for e in entries if e.id in kept]:
                lines.append(("Roles" if sec.kind == "experience" else "Projects") + " reordered: the most relevant first.")
            for e in entries:
                if e.id not in kept:
                    lines.append(f"Dropped: \u201c{_clip(e.title, 60)}\u201d.")
            for it in sec.items:
                e = by_id.get(it.entry_id or "")
                if e is None:
                    lines.append(f"Added by you: \u201c{_clip(it.heading, 60) or 'a new entry'}\u201d.")
                    continue
                tag = f"{_clip(e.title, 40)}: "
                orig = {b.id: b for b in e.bullets}
                src = [b.source_id for b in it.bullets if b.source_id in orig]
                if src != [b.id for b in e.bullets if b.id in src]:
                    lines.append(tag + "bullets reordered: the most relevant first.")
                for b in e.bullets:
                    if b.id not in src:
                        lines.append(tag + f"bullet dropped: \u201c{_clip(b.text)}\u201d.")
                for b in it.bullets:
                    if b.source_id in orig:
                        if " ".join(b.text.split()) != " ".join(orig[b.source_id].text.split()):
                            lines.append(tag + f"bullet reworded ({_what_changed(orig[b.source_id].text, b.text)}), starting \u201c{_clip(b.text, 40)}\u201d.")
                    elif b.text.strip():
                        lines.append(tag + f"bullet added by you: \u201c{_clip(b.text)}\u201d.")
                if e.skills_used or it.skills_used:
                    cw = [canon(x, vocab) for x in e.skills_used]
                    cn = [canon(x, vocab) for x in it.skills_used if x.strip()]
                    plus = [x for x, c in zip(it.skills_used, cn) if c not in cw]
                    minus = [x for x, c in zip(e.skills_used, cw) if c not in cn]
                    if plus:
                        lines.append(tag + "skills used added: " + ", ".join(plus) + ".")
                    if minus:
                        lines.append(tag + "skills used removed: " + ", ".join(vocab.display_name(x) for x in minus) + ".")
                    if [c for c in cn if c in cw] != [c for c in cw if c in cn]:
                        lines.append(tag + "skills used reordered.")
        elif sec.kind == "education":
            now = [i.heading for i in sec.items]
            was = [e.degree for e in cand.education]
            lines += [f"Education entry dropped: \u201c{_clip(x, 50)}\u201d." for x in was if x not in now]
            lines += [f"Education entry changed or added: \u201c{_clip(x, 50)}\u201d." for x in now if x not in was]
        elif sec.kind == "certifications":
            now = [i.heading for i in sec.items]
            lines += [f"Certification dropped: \u201c{_clip(x, 50)}\u201d." for x in cand.certifications if x not in now]
            lines += [f"Certification changed or added: \u201c{_clip(x, 50)}\u201d." for x in now if x not in cand.certifications]
            kept = [x for x in now if x in cand.certifications]
            if kept != [x for x in cand.certifications if x in kept]:
                lines.append("Certifications reordered.")
        else:
            lines.append("A section added by you.")
        add(sec.id, sec.title, lines)

    shown = {s.id for s in draft.sections}
    for kind, title, has in (("education", "Education", bool(cand.education)), ("experience", "Experience", bool(cand.experience)),
                             ("projects", "Projects", bool(cand.projects)), ("certifications", "Certifications", bool(cand.certifications)),
                             ("skills", "Technical skills", any(s.accepted_by_user for s in cand.skills))):
        if has and kind not in shown:
            out.append({"id": kind, "title": title, "lines": [f"The whole section was removed from the draft."]})
    return {
        "against": "uploaded_resume" if uploaded else "profile",
        "note": ("Compared with the content read from your uploaded resume." if uploaded else
                 "This is a sample profile with no uploaded resume, so the draft is compared with the profile content it was built from."),
        "sections": out,
        "changed": any(l != "No changes." for s in out for l in s["lines"]),
    }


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


def is_current(draft: Draft, cand: Candidate) -> bool:
    """A saved draft is kept as it is only if the draft rules and the profile revision are both unchanged since it was built."""
    return draft.draft_version == DRAFT_VERSION and draft.candidate_revision == cand.revision


def backup(conn: sqlite3.Connection, cid: str, job_id: str) -> bool:
    """Copy the saved draft to its one backup slot (replacing an older backup). The saved draft itself is not touched."""
    row = conn.execute("SELECT body, base, saved_at FROM resume_drafts WHERE candidate_id=? AND job_id=?", (cid, job_id)).fetchone()
    if row is None:
        return False
    conn.execute("INSERT OR REPLACE INTO resume_draft_backups (candidate_id, job_id, body, base, saved_at, backed_up_at) VALUES (?,?,?,?,?,?)",
                 (cid, job_id, row["body"], row["base"], row["saved_at"], _now()))
    conn.commit()
    return True


def get_backup(conn: sqlite3.Connection, cid: str, job_id: str) -> Optional[dict]:
    row = conn.execute("SELECT body, base, saved_at FROM resume_draft_backups WHERE candidate_id=? AND job_id=?", (cid, job_id)).fetchone()
    if not row:
        return None
    return {"draft": Draft.model_validate_json(row["body"]), "base": Draft.model_validate_json(row["base"]), "saved_at": row["saved_at"]}


def save(conn: sqlite3.Connection, draft: Draft, base: Draft, cand: Optional[Candidate] = None) -> str:
    """One draft per profile and job. Also remembers the header for the next draft. Creates NO profile revision.
    The draft is stamped with the current draft version and profile revision: it has just been checked against this profile."""
    if cand is not None:
        draft = draft.model_copy(update={"draft_version": DRAFT_VERSION, "candidate_revision": cand.revision})
    at = _now()
    conn.execute("INSERT OR REPLACE INTO resume_drafts (candidate_id, job_id, body, base, saved_at) VALUES (?,?,?,?,?)",
                 (draft.candidate_id, draft.job_id, draft.model_dump_json(), base.model_dump_json(), at))
    conn.execute("INSERT OR REPLACE INTO resume_headers (candidate_id, body) VALUES (?,?)",
                 (draft.candidate_id, draft.header.model_dump_json()))
    conn.commit()
    return at
