"""Resume handling: PDF parsing (PyMuPDF) and the unchanged-original hash check.

The original PDF is stored byte-for-byte with its SHA-256 and is NEVER modified. Parsing produces a DRAFT profile:
parsed skills come back unaccepted (`accepted_by_user=False`) so nothing counts as evidence until the user accepts it.
Contact details (name/header block, e-mail, phone, URLs, handles) are dropped at parse time and never stored in the
parsed output. Layout heuristics (size/bold/indent) are tuned for single-column resumes; anything it cannot place
is listed in `unparsed` instead of being guessed.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field

from ..schemas import Bullet, Candidate, CandidateSkill, Education, Entry, SkillCategory
from ..models import FixtureType
from .normalize import load_vocab
from .match import canon

_HEADINGS = {"technical skills": "skills", "skills": "skills", "education": "education", "experience": "experience",
             "work experience": "experience", "projects": "projects", "certifications": "certifications",
             "certificates": "certifications"}
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<!\d)\+?\d[\d\s().-]{8,}\d(?!\d)")
_URL = re.compile(r"https?://\S+|www\.\S+", re.I)
_HANDLE = re.compile(r"\b(?:linkedin|github|leetcode|codechef|portfolio|website|kaggle|twitter)\s*:", re.I)
_LINK_LINE = re.compile(r"^(?:live demo|code|project link|demo|link)\s*:", re.I)
_SEP = re.compile(r"\s*[\u00b7\u2022|\ufffd]\s*|\s{2,}")


class Parsed(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ParsedEntry(Parsed):
    id: str
    section: str
    title: str
    dates: Optional[str] = None
    skills_used: list[str] = Field(default_factory=list)
    bullets: list[Bullet] = Field(default_factory=list)
    pages: list[int] = Field(default_factory=list)


class ParsedResume(Parsed):
    sha256: str
    pages: int
    summary: str = ""
    skills: list[str] = Field(default_factory=list)
    skill_categories: list[SkillCategory] = Field(default_factory=list)
    section_order: list[str] = Field(default_factory=list)       # the resume's own order of sections (summary, education, ...)
    education: list[Education] = Field(default_factory=list)
    experience: list[ParsedEntry] = Field(default_factory=list)
    projects: list[ParsedEntry] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    degree_level: Optional[str] = None
    grad_year: Optional[int] = None
    dropped_contact_lines: int = 0
    unparsed: list[str] = Field(default_factory=list)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------- layout rows
@dataclass
class Row:
    page: int
    y: float
    x: float
    size: float
    bold: bool
    left: str
    right: str = ""
    bold_runs: tuple = ()        # phrases set in bold inside the line (formatting only)


def _rows(data: bytes) -> list[Row]:
    import pymupdf
    doc = pymupdf.open(stream=data, filetype="pdf")
    rows: list[Row] = []
    for pno, page in enumerate(doc):
        lines = []
        for b in page.get_text("dict")["blocks"]:
            if b.get("type") != 0:
                continue
            for l in b["lines"]:
                text = "".join(s["text"] for s in l["spans"]).strip()
                if text and l["spans"]:
                    first = l["spans"][0]
                    runs, cur = [], ""
                    for sp in l["spans"]:                                     # consecutive bold spans form one bold phrase
                        if (sp["flags"] & 16) or re.search(r"bold|black|heavy", sp["font"], re.I):
                            cur += sp["text"]
                        else:
                            if cur.strip():
                                runs.append(re.sub(r"\s+", " ", cur).strip())
                            cur = ""
                    if cur.strip():
                        runs.append(re.sub(r"\s+", " ", cur).strip())
                    lines.append((round(l["bbox"][1]), l["bbox"][0], first["size"], bool(first["flags"] & 16), text, tuple(runs)))
        lines.sort(key=lambda t: (t[0], t[1]))
        for y, x, size, bold, text, runs in lines:
            if rows and rows[-1].page == pno and abs(rows[-1].y - y) <= 2 and x > rows[-1].x + 100:
                rows[-1].right = (rows[-1].right + " " + text).strip()      # right-aligned dates on a title row
            else:
                rows.append(Row(pno, y, x, size, bold, text, bold_runs=runs))
    doc.close()
    return rows


def _has_phone(text: str) -> bool:
    return any(sum(c.isdigit() for c in m.group()) >= 10 and not re.fullmatch(r"\d{4}\s*[-\u2013]\s*\d{4}", m.group().strip())
               for m in _PHONE.finditer(text))


def _is_contact(text: str) -> bool:
    return bool(_EMAIL.search(text) or _has_phone(text) or _URL.search(text) or _HANDLE.search(text))


def _clean(text: str) -> str:
    return re.sub(r"\s{2,}", " ", _URL.sub("", _EMAIL.sub("", text))).strip()


def parse_pdf(data: bytes) -> ParsedResume:
    rows = _rows(data)
    out = ParsedResume(sha256=sha256_bytes(data), pages=max((r.page for r in rows), default=-1) + 1)
    vocab = load_vocab()
    body_x = min((r.x for r in rows if r.size < 10.5), default=0)
    section: Optional[str] = None
    summary: list[str] = []
    skill_lines: list[str] = []
    cur: Optional[ParsedEntry] = None
    prev_text = ""
    counters = {"experience": 0, "projects": 0}
    header = True
    for r in rows:
        low = r.left.lower().strip()
        if r.size >= 10.5 and r.left.isupper() and low in _HEADINGS:
            section, cur, header, prev_text = _HEADINGS[low], None, False, ""
            if section not in out.section_order:
                out.section_order.append(section)
            continue
        if _is_contact(r.left) or _LINK_LINE.match(r.left):
            out.dropped_contact_lines += 1
            continue
        if header:
            if len(r.left) >= 60:
                header = False                          # first long sentence = summary; name/title/location above it dropped
            else:
                out.dropped_contact_lines += 1
                continue
        text = _clean(r.left)
        if not text:
            continue
        if section is None:
            summary.append(text)
        elif section == "skills":
            if re.match(r"^[A-Za-z&/ ]{3,40}:", text) or not skill_lines:
                skill_lines.append(text)
            else:
                skill_lines[-1] += " " + text           # wrapped continuation of the previous category line
        elif section == "education":
            text = (text + " " + _clean(r.right)).strip()
            m = re.search(r"(?:19|20)\d{2}\s*[-\u2013]\s*((?:19|20)\d{2})", text)
            if m:
                out.grad_year = int(m.group(1))
                if re.search(r"b\.?\s?tech|bachelor|b\.?\s?e\b|b\.?sc", text, re.I):
                    out.degree_level = "bachelor"
                elif re.search(r"m\.?\s?tech|master|m\.?sc", text, re.I):
                    out.degree_level = "master"
                inst = out.education[-1].institution if out.education and out.education[-1].degree == "" else ""
                deg = re.split(r"\s*\|\s*", text)[0]
                if out.education and out.education[-1].degree == "":
                    out.education[-1] = Education(degree=deg, institution=inst, grad_year=out.grad_year)
                else:
                    out.education.append(Education(degree=deg, institution="", grad_year=out.grad_year))
            elif r.bold and not text.lower().startswith("cgpa"):
                out.education.append(Education(degree="", institution=text, grad_year=None))
        elif section == "certifications":
            out.certifications.append(text)
        elif section in ("experience", "projects"):
            if re.match(r"^skills used\s*:", text, re.I) and cur is not None:
                cur.skills_used = [s for s in _SEP.split(re.sub(r"^skills used\s*:\s*", "", text, flags=re.I)) if s]
            elif r.x <= body_x + 3 and r.bold:
                counters[section] += 1
                cur = ParsedEntry(id=("e" if section == "experience" else "p") + str(counters[section]),
                                  section=section, title=text, dates=_clean(r.right) or None, pages=[r.page + 1])
                (out.experience if section == "experience" else out.projects).append(cur)
                prev_text = ""
            elif cur is not None and r.x > body_x + 8:
                runs = [x for x in r.bold_runs if x and x != r.left.strip()]   # a fully bold line is a heading, not emphasis
                if cur.bullets and not prev_text.endswith("."):
                    cur.bullets[-1].text += " " + text      # wrapped line of the same bullet
                    cur.bullets[-1].bold += runs
                else:
                    cur.bullets.append(Bullet(id=f"{cur.id}b{len(cur.bullets) + 1}", text=text, bold=runs))
                prev_text = text
            else:
                out.unparsed.append(text)
    out.summary = " ".join(summary)
    if out.summary:
        out.section_order.insert(0, "summary")                   # text before the first heading is the summary
    for e in out.experience + out.projects:                    # keep only bold phrases that survive in the cleaned bullet text
        for b in e.bullets:
            b.bold = list(dict.fromkeys(x for x in (re.sub(r"\s{2,}", " ", x).strip() for x in b.bold) if x and x in b.text))
    out.education = [e for e in out.education if e.degree or e.institution]
    seen: dict[str, str] = {}
    cats: list[SkillCategory] = []
    for line in skill_lines:
        label, _, rest = line.partition(":") if ":" in line else ("", "", line)
        names: list[str] = []
        for part in re.split(r",\s*(?![^()]*\))", rest):
            name = re.sub(r"\s*\([^)]*\)", "", part).strip().strip(".")
            if name:
                seen.setdefault(canon(name, vocab), name)
                key = canon(name, vocab)
                shown = key if key in vocab.data["skills"] else name         # unknown names keep the resume's own spelling
                if shown not in names:
                    names.append(shown)
        if label.strip() and names:
            cats.append(SkillCategory(name=label.strip(), skills=names))
    out.skills = [k if k in vocab.data["skills"] else v for k, v in seen.items()]
    out.skill_categories = cats if len(cats) >= 2 else []        # one lone label is not a category scheme
    return out


def to_candidate(parsed: ParsedResume, candidate_id: str, resume_id: str) -> Candidate:
    """Draft profile. Skills are NOT accepted; availability/location are left unset for the user to state."""
    mk = lambda e: Entry(id=e.id, title=e.title, section=e.section, dates=e.dates,  # noqa: E731
                         skills_used=e.skills_used, bullets=e.bullets)
    return Candidate(id=candidate_id, revision=1, fixture_type=FixtureType.redacted_real, resume_id=resume_id,
                     grad_year=parsed.grad_year, degree_level=parsed.degree_level, education=parsed.education,
                     summary=parsed.summary or None, skill_categories=parsed.skill_categories, section_order=parsed.section_order,
                     skills=[CandidateSkill(name=s, source="resume", accepted_by_user=False) for s in parsed.skills],
                     certifications=parsed.certifications,
                     experience=[mk(e) for e in parsed.experience], projects=[mk(e) for e in parsed.projects])


# ---------------------------------------------------------------- original storage + hash check
def resume_id_for(data: bytes) -> str:
    return "resume_" + sha256_bytes(data)[:12]


def store_original(conn: sqlite3.Connection, data: bytes, filename: Optional[str] = None) -> str:
    """Store the original bytes untouched. Same bytes -> same id (idempotent)."""
    rid = resume_id_for(data)
    conn.execute("INSERT OR IGNORE INTO resumes (id, sha256, filename, content) VALUES (?,?,?,?)",
                 (rid, sha256_bytes(data), filename, data))
    conn.commit()
    return rid


def original_bytes(conn: sqlite3.Connection, resume_id: str) -> Optional[bytes]:
    row = conn.execute("SELECT content FROM resumes WHERE id=?", (resume_id,)).fetchone()
    return None if row is None else bytes(row["content"])


def verify_original(conn: sqlite3.Connection, resume_id: str, disk_path: Optional[Path] = None) -> dict:
    """Unchanged-original check: stored bytes still hash to the recorded SHA-256 (and, optionally, so does the file)."""
    row = conn.execute("SELECT sha256, content FROM resumes WHERE id=?", (resume_id,)).fetchone()
    if row is None:
        return {"resume_id": resume_id, "found": False, "unchanged": False}
    recomputed = sha256_bytes(bytes(row["content"]))
    res = {"resume_id": resume_id, "found": True, "recorded_sha256": row["sha256"], "recomputed_sha256": recomputed,
           "unchanged": recomputed == row["sha256"]}
    if disk_path is not None:
        disk = sha256_bytes(Path(disk_path).read_bytes())
        res.update(disk_sha256=disk, disk_matches_recorded=disk == row["sha256"])
        res["unchanged"] = res["unchanged"] and disk == row["sha256"]
    return res
