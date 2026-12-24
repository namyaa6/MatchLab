"""M2: raw posting -> canonical Job with provenance. Deterministic, rule-based, offline.

Principles: unknown stays unknown; never infer currency, salary, hours or region; skills a posting says
interns will *learn* are not requirements; "any one of" lists become structured SkillGroups.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from typing import Optional

from .. import config
from ..models import JobType, PayStatus, VerificationStatus
from ..schemas import FieldProvenance, Job, RawPosting, SkillGroup
from . import freshness

MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august", "september",
     "october", "november", "december"], 1)}
_MONTH_RE = "|".join(MONTHS)


# ---------------------------------------------------------------- vocabulary
@dataclass(frozen=True)
class Match:
    start: int
    end: int
    targets: tuple[str, ...]


_TOKEN = re.compile(r"[a-z0-9]+(?:[+#]+)?")
_SUFFIXES = ("ations", "ation", "ingly", "ings", "ing", "edly", "ed", "ers", "er", "es", "s")


def stem(word: str) -> str:
    """Light suffix stripper for EVIDENCE matching only (fine-tuned/fine-tuning, evaluated/evaluation).
    Deliberately tiny and deterministic; no 'ion' rule so 'expression' never matches 'express'."""
    w = word.lower()
    if not w.isalpha() or len(w) < 4:
        return w
    for suf in _SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            break
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    if w.endswith("at") and len(w) > 4:
        w = w[:-2]
    return w


def _stem_tokens(text: str) -> list[tuple[str, int, int]]:
    return [(stem(m.group()), m.start(), m.end()) for m in _TOKEN.finditer(text.lower())]


class Vocab:
    def __init__(self, data: dict):
        self.data = data
        cs = {c: set(a) for c, a in data.get("case_sensitive", {}).items()}
        noslash = set(data.get("no_adjacent_slash", []))
        entries: list[tuple[re.Pattern, tuple[str, ...]]] = []

        def add(alias: str, targets: tuple[str, ...], case_sensitive=False):
            pre = r"(?<![\w+#.\-/])" if alias.lower() in noslash else r"(?<![\w+#.\-])"
            post = r"(?![\w+#\-/]|\.\w)" if alias.lower() in noslash else r"(?![\w+#\-]|\.\w)"
            body = r"\s+".join(re.escape(p) for p in alias.split())
            entries.append((re.compile(pre + body + post, 0 if case_sensitive else re.I), targets))

        for canon, aliases in data["skills"].items():
            if canon in cs:                       # single letters / "Go": exact-case aliases only
                for a in cs[canon]:
                    add(a, (canon,), True)
                continue
            for a in {canon, *aliases}:
                add(a, (canon,))
        for phrase, targets in data.get("phrases", {}).items():
            add(phrase, tuple(targets))
        self.entries = entries
        stem_entries: list[tuple[re.Pattern, tuple[str, ...]]] = []
        for canon, aliases in data["skills"].items():
            if canon in cs:                       # case-sensitive single letters are never stemmed
                continue
            for a in {canon, *aliases}:
                toks = " ".join(t for t, _, _ in _stem_tokens(a))
                if toks:
                    stem_entries.append((re.compile(r"(?<![^ ])" + re.escape(toks) + r"(?![^ ])"), (canon,)))
        self.stem_entries = stem_entries
        self.cities = data["cities"]
        self.city_country = data["city_country"]
        self.regions = data["regions"]
        self.regions_with_india = set(data["regions_including_india"])

    def display(self, skill: str) -> str:
        """Proper casing for people to read (PyTorch, not pytorch). Stored values stay lowercase."""
        return self.data.get("display", {}).get(skill, skill)

    def display_name(self, raw: str) -> str:
        """Display form of a stored skill name. Case-insensitive; display-only (never used for matching).
        Names the vocabulary does not know come from `display_extra`; anything else is returned as stored."""
        key = raw.strip().lower()
        d = self.data.get("display", {})
        if key in d:
            return d[key]
        if key in self.data.get("display_extra", {}):
            return self.data["display_extra"][key]
        for c, al in self.data["skills"].items():
            if key in {a.lower() for a in al}:
                return d.get(c, raw)
        return raw

    def display_all(self) -> dict[str, str]:
        return {**self.data.get("display_extra", {}), **self.data.get("display", {})}

    def find(self, text: str) -> list[Match]:
        cands = [Match(m.start(), m.end(), t) for p, t in self.entries for m in p.finditer(text)]
        cands.sort(key=lambda m: (-(m.end - m.start), m.start))
        taken: list[Match] = []
        for c in cands:
            if all(c.end <= t.start or c.start >= t.end for t in taken):
                taken.append(c)
        return sorted(taken, key=lambda m: m.start)

    def find_stemmed(self, text: str) -> list[Match]:
        """Like find(), but both text and aliases are stemmed first. Offsets are in the stemmed string.
        Used only to tag candidate evidence; job-side normalization keeps the exact find()."""
        st = " ".join(t for t, _, _ in _stem_tokens(text))
        cands = [Match(m.start(), m.end(), t) for p, t in self.stem_entries for m in p.finditer(st)]
        cands.sort(key=lambda m: (-(m.end - m.start), m.start))
        taken: list[Match] = []
        for c in cands:
            if all(c.end <= t.start or c.start >= t.end for t in taken):
                taken.append(c)
        return sorted(taken, key=lambda m: m.start)

    def city(self, text: str) -> Optional[str]:
        low = text.lower()
        best = None
        for k, v in self.cities.items():
            m = re.search(rf"\b{re.escape(k)}\b", low)
            if m and (best is None or m.start() < best[0]):
                best = (m.start(), v)
        return best[1] if best else None

    def country_of(self, location: Optional[str]) -> Optional[str]:
        if not location:
            return None
        if "india" in location.lower():
            return "India"
        c = self.city(location)
        return self.city_country.get(c) if c else None


@lru_cache(maxsize=1)
def load_vocab() -> Vocab:
    return Vocab(json.loads((config.DATA_DIR / "aliases.json").read_text(encoding="utf-8")))


# ---------------------------------------------------------------- skills
_SENT = re.compile(r"(?<=[.!?;])\s+(?=[A-Z0-9$\u20b9(\"'])")
_REQ_MARK = re.compile(r"\b(?:requirements?|required|skills)\s*:", re.I)
_PREF_START = re.compile(r"^\s*(?:nice to have|good to have|preferred|bonus)\s*:?\s*", re.I)
_SKIP = re.compile(r"\blearn\b.*\bon the job\b|\bno (?:required )?skills?\b|\bno skill list\b", re.I)
_CUE = re.compile(r"\b(?:in|of|with)\s+$", re.I)
_LINK = [("or", re.compile(r"^\s*,?\s*or\s+$", re.I)), ("slash", re.compile(r"^\s*/\s*$")),
         ("comma", re.compile(r"^\s*,\s*$"))]


def _link(gap: str) -> Optional[str]:
    for name, rx in _LINK:
        if rx.match(gap):
            return name
    return None


def _flat(ms: list[Match]) -> list[str]:
    return [t for m in ms for t in m.targets]


def _groups_in(zone: str, ms: list[Match], marker: bool) -> list[list[str]]:
    """Runs of matches joined by ',' '/' or 'or'. 'or' makes an any-of group."""
    out: list[list[str]] = []
    i = 0
    while i < len(ms):
        run = [i]
        links: list[str] = []
        while run[-1] + 1 < len(ms):
            lk = _link(zone[ms[run[-1]].end:ms[run[-1] + 1].start])
            if lk is None:
                break
            links.append(lk)
            run.append(run[-1] + 1)
        if len(run) > 1:
            if "or" in links:
                last_or = max(k for k, v in enumerate(links) if v == "or")
                before = zone[:ms[run[0]].start]
                cue = bool(_CUE.search(before)) or (not marker and not before.strip())
                lo = 0 if cue else last_or
                items = [t for k in run[lo:last_or + 2] for t in ms[k].targets]
                out.append(items)
            else:  # slash chains only: C++/Java
                chain = [run[0]]
                for k, lk in enumerate(links):
                    if lk == "slash":
                        chain.append(run[k + 1])
                    else:
                        if len(chain) > 1:
                            out.append([t for c in chain for t in ms[c].targets])
                        chain = [run[k + 1]]
                if len(chain) > 1:
                    out.append([t for c in chain for t in ms[c].targets])
        i = run[-1] + 1
    return [list(dict.fromkeys(g)) for g in out if len(set(g)) > 1]


def extract_skills(text: str, vocab: Vocab) -> tuple[list[str], list[SkillGroup], list[str], str]:
    sents = _SENT.split(text.strip())
    has_marker = any(_REQ_MARK.search(s) for s in sents)
    req: list[str] = []
    pref: list[str] = []
    groups: list[list[str]] = []
    span: list[str] = []
    for s in sents:
        if _SKIP.search(s):
            continue
        mp = _PREF_START.match(s)
        if mp:
            pref += _flat(vocab.find(s[mp.end():]))
            continue
        m = _REQ_MARK.search(s)
        if has_marker and not m:
            continue
        zone = s[m.end():] if m else s
        ms = vocab.find(zone)
        if ms:
            span.append(s.strip())
        groups += _groups_in(zone, ms, bool(m))
        req += _flat(ms)
    in_groups = {t for g in groups for t in g}
    req_single = [t for t in dict.fromkeys(req) if t not in in_groups]
    seen, uniq = set(), []
    for g in groups:
        if frozenset(g) not in seen:
            seen.add(frozenset(g))
            uniq.append(SkillGroup(kind="any_of", skills=g, min_required=1))
    pref_out = [t for t in dict.fromkeys(pref) if t not in req_single and t not in in_groups]
    return req_single, uniq, pref_out, " | ".join(span)


# ---------------------------------------------------------------- pay
_CUR = r"(?:INR|USD|Rs\.?|\u20b9|\$)"
_NUM = r"\d[\d,]*(?:\.\d+)?"
_MONEY = re.compile(
    rf"(?P<c1>{_CUR})?\s?(?P<a>{_NUM})\s?(?:(?P<ka>k|lpa)\b)?"
    rf"(?:\s*(?:-|\u2013|\u2014|to)\s*(?P<c2>{_CUR})?\s?(?P<b>{_NUM})\s?(?:(?P<kb>k|lpa)\b)?)?", re.I)
_PERIOD = re.compile(r"^\s*(?:/|per\s+|a\s+|an\s+)\s*(month|mo|week|hour|hr|year|annum)\b", re.I)
_PERIOD_WORD = {"month": "month", "mo": "month", "week": "week", "hour": "hour", "hr": "hour",
                "year": "year", "annum": "year"}
_CURMAP = {"inr": "INR", "rs": "INR", "rs.": "INR", "\u20b9": "INR", "usd": "USD", "$": "USD"}


def _num(s: str) -> float:
    return float(s.replace(",", ""))


def extract_pay(text: str) -> dict:
    out = dict(pay_status=PayStatus.unknown, pay_min=None, pay_max=None, currency=None, period=None, span=None)
    if re.search(r"(?<!not )\bunpaid\b", text, re.I):
        out["pay_status"] = PayStatus.unpaid
        out["span"] = "unpaid"
        return out
    for m in _MONEY.finditer(text):
        cur = m.group("c1") or m.group("c2")
        a, b = _num(m.group("a")), _num(m.group("b")) if m.group("b") else None
        lpa = (m.group("ka") or "").lower() == "lpa" or (m.group("kb") or "").lower() == "lpa"
        mult_a = {"k": 1000, "lpa": 100000}.get((m.group("ka") or "").lower(), 1)
        mult_b = {"k": 1000, "lpa": 100000}.get((m.group("kb") or "").lower(), 1)
        if lpa:
            mult_a = mult_b = 100000
        tail = text[m.end():m.end() + 30]
        pm = _PERIOD.match(tail)
        period = _PERIOD_WORD[pm.group(1).lower()] if pm else None
        if lpa:
            period = "year"
        if not (cur or period or lpa):
            continue                                    # a bare number (CGPA, year, count) is not pay
        if not cur and not lpa and 1900 <= a <= 2100:
            continue
        if period is None:                              # "monthly stipend of INR 20,000"
            around = text[max(0, m.start() - 40):m.start()]
            wm = re.search(r"\b(monthly|weekly|hourly|annual|yearly)\b", around, re.I)
            if wm:
                period = {"monthly": "month", "weekly": "week", "hourly": "hour", "annual": "year",
                          "yearly": "year"}[wm.group(1).lower()]
        lo = a * mult_a
        hi = (b * mult_b) if b is not None else lo
        if b is not None and not m.group("ka") and m.group("kb"):
            lo = a * mult_b                              # "25-30k" => both thousands
        cur_code = _CURMAP.get((cur or "").lower().rstrip("."), None) if cur else None
        if lpa:
            cur_code = cur_code or "INR"
        out.update(pay_status=PayStatus.paid, pay_min=min(lo, hi), pay_max=max(lo, hi),
                   currency=cur_code, period=period, span=m.group(0).strip() + tail.split(".")[0][:20])
        return out
    if re.search(r"\bcompetitive stipend\b", text, re.I):
        out.update(pay_status=PayStatus.paid, span="competitive stipend")
    return out


# ---------------------------------------------------------------- location / mode
def extract_location(loc_raw: str, text: str, vocab: Vocab) -> dict:
    low = loc_raw.lower()
    scrub = re.sub(r"\bno remote(?: option)?\b", " ", (low + " . " + text.lower()))
    remote_ev = "remote" in low
    onsite_ev = bool(re.search(r"\b(?:on-?site|office)\b", scrub))
    hybrid_ev = "hybrid" in scrub
    city = vocab.city(loc_raw)
    contradictions: list[str] = []
    if remote_ev and onsite_ev:
        contradictions.append("work_mode")
        return dict(location=city, work_mode=None, remote_region=None, contradictions=contradictions)
    if remote_ev:
        rest = re.sub(r"\bremote\b|\bonly\b|\bwithin\b|\bposition\b|[(),\-]", " ", low)
        rest = re.sub(r"\s+", " ", rest).strip()
        region = None
        for k in sorted(vocab.regions, key=len, reverse=True):
            if rest == k or re.search(rf"(?<![\w/]){re.escape(k)}(?![\w/])", rest):
                region = vocab.regions[k]
                break
        return dict(location=None, work_mode="remote", remote_region=region, contradictions=[])
    mode = "hybrid" if hybrid_ev else ("onsite" if onsite_ev else None)
    return dict(location=city, work_mode=mode, remote_region=None, contradictions=[])


# ---------------------------------------------------------------- type, dates, years, degrees
def extract_type(title: str, text: str) -> JobType:
    t, x = title.lower(), text.lower()
    if re.search(r"\bcontract\b", t) or re.search(r"\bcontract\b", x):
        return JobType.contract
    if re.search(r"\bintern(ship)?\b", t):
        return JobType.internship
    if re.search(r"\bfull[- ]time\b", x) or re.search(r"\b(ctc|lpa)\b", x):
        return JobType.full_time
    if re.search(r"\bintern(ship)?\b", x):
        return JobType.internship
    return JobType.unknown


def _ym(month: str, year: str) -> str:
    return f"{int(year):04d}-{MONTHS[month.lower()]:02d}"


def _iso(day: str, month: str, year: str) -> str:
    return f"{int(year):04d}-{MONTHS[month.lower()]:02d}-{int(day):02d}"


def extract_dates(title: str, text: str) -> dict:
    full = f"{title}. {text}"
    out = dict(start_window=None, duration_months=None, expires_at=None, published_at=None)
    m = re.search(rf"\b(?:start(?:s|ing)?(?:\s+date)?:?|available)\s+(?:\d{{1,2}}\s+)?({_MONTH_RE})\s+(?:to\s+({_MONTH_RE})\s+)?(\d{{4}})", full, re.I)
    if m:
        out["start_window"] = _ym(m.group(1), m.group(3))
        if m.group(2):
            out["duration_months"] = MONTHS[m.group(2).lower()] - MONTHS[m.group(1).lower()] + 1
    m = re.search(rf"\b(\d{{1,2}})\s+({_MONTH_RE})\s*-\s*\d{{1,2}}\s+(?:{_MONTH_RE})\s+(\d{{4}})", full, re.I)
    if m and not out["start_window"]:
        out["start_window"] = _ym(m.group(2), m.group(3))
    m = re.search(rf"\(({_MONTH_RE})\s*-\s*({_MONTH_RE})\s+(\d{{4}})\)", full, re.I)
    if m and not out["start_window"]:
        out["start_window"] = _ym(m.group(1), m.group(3))
        out["duration_months"] = MONTHS[m.group(2).lower()] - MONTHS[m.group(1).lower()] + 1
    if out["duration_months"] is None:
        m = re.search(r"\b(\d{1,2})[- ]months?\b(?!\s+(?:ago|before))", full, re.I)
        if m and "within" not in full[max(0, m.start() - 8):m.start()].lower():
            out["duration_months"] = int(m.group(1))
    m = re.search(rf"(?:applications?\s+close[sd]?(?:\s+on)?|closes|deadline|end date)\s+(\d{{1,2}})\s+({_MONTH_RE})\s+(\d{{4}})", full, re.I)
    if m:
        out["expires_at"] = _iso(*m.groups())
    m = re.search(r"\bposted\s+(\d{4}-\d{2}-\d{2})", full, re.I)
    if m:
        out["published_at"] = m.group(1)
    return out


_Y = r"(20\d\d)"


def extract_grad_years(text: str) -> list[int]:
    years: set[int] = set()
    m = re.search(rf"(?:passing out|graduating)\s+between\s+{_Y}\s+and\s+{_Y}", text, re.I)
    if m:
        years |= set(range(int(m.group(1)), int(m.group(2)) + 1))
    list_re = r"20\d\d(?:\s*(?:,|and|or|-|\u2013|to)\s*20\d\d)*"
    for m in re.finditer(rf"({list_re})\s+graduates?\b|(?:graduating|graduates? of)\s+({list_re})", text, re.I):
        seg = m.group(1) or m.group(2)
        ys = [int(y) for y in re.findall(r"20\d\d", seg)]
        if re.search(r"-|\u2013|\bto\b", seg) and len(ys) == 2:
            years |= set(range(ys[0], ys[1] + 1))
        else:
            years |= set(ys)
    return sorted(years)


def extract_degree_levels(text: str) -> list[str]:
    lv = []
    if re.search(r"\bbachelor'?s\b|\bB\.?\s?Tech\b|\bB\.E\b", text, re.I):
        lv.append("bachelor")
    if re.search(r"\bmaster'?s\b|\bMS\b|\bM\.?Tech\b", text) or re.search(r"\bmaster'?s\b", text, re.I):
        lv.append("master")
    if re.search(r"\bMBA\b", text):
        lv.append("mba")
    if re.search(r"\bPh\.?\s?D\b", text, re.I):
        lv.append("phd")
    return lv


# ---------------------------------------------------------------- freshness (M6, fixture-driven)
def derive_status(raw: RawPosting, expires_at: Optional[str]) -> tuple[VerificationStatus, Optional[str]]:
    f = freshness.assess(raw, expires_at)
    return f.status, f.checked_at


# ---------------------------------------------------------------- posting -> Job
def normalize_posting(raw: RawPosting, vocab: Optional[Vocab] = None) -> Job:
    vocab = vocab or load_vocab()
    text = raw.text
    prov: dict[str, FieldProvenance] = {}
    pay = extract_pay(text)
    loc = extract_location(raw.location_raw, text, vocab)
    dates = extract_dates(raw.title_raw, text)
    req, groups, pref, span = extract_skills(text, vocab)
    years = extract_grad_years(text)
    levels = extract_degree_levels(text)
    fr = freshness.assess(raw, dates["expires_at"])
    status, checked = fr.status, fr.checked_at

    def p(name, span_, method="rule"):
        if span_:
            prov[name] = FieldProvenance(source_span=str(span_)[:200], method=method)

    p("pay", pay["span"]); p("skills", span); p("location", raw.location_raw)
    p("eligible_grad_years", ", ".join(map(str, years)) or None)
    p("start_window", dates["start_window"]); p("expires_at", dates["expires_at"])
    return Job(
        id=raw.id, revision=1, fixture_type=raw.fixture_type, source_url=raw.source_url,
        official_url=raw.official_url, title=raw.title_raw, company=raw.company_raw, description=text,
        type=extract_type(raw.title_raw, text), location=loc["location"], work_mode=loc["work_mode"],
        remote_region=loc["remote_region"], pay_status=pay["pay_status"], pay_min=pay["pay_min"],
        pay_max=pay["pay_max"], currency=pay["currency"], period=pay["period"],
        required_skills=req, required_skill_groups=groups, preferred_skills=pref,
        eligible_grad_years=years, required_degree_levels=levels, start_window=dates["start_window"],
        duration_months=dates["duration_months"], published_at=dates["published_at"],
        expires_at=dates["expires_at"], verification_status=status, checked_at=checked,
        check_stale=fr.check_stale, freshness_reason=fr.reason, official_link_status=fr.official_link_status,
        apply_url=fr.apply_url,
        contradictions=loc["contradictions"], provenance=prov)


# ---------------------------------------------------------------- conservative dedup
def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def _sig(j: Job) -> tuple:
    return (_norm(j.title), _norm(j.company), j.work_mode, j.remote_region, j.location)


def _pay_conflict(a: Job, b: Job) -> bool:
    if a.pay_status.value == "unknown" or b.pay_status.value == "unknown":
        return False
    return (a.pay_status, a.pay_min, a.pay_max, a.currency, a.period) != (b.pay_status, b.pay_min, b.pay_max, b.currency, b.period)


def normalize_all(raws: list[RawPosting]) -> tuple[list[Job], dict[str, str]]:
    """Returns (unique jobs, {duplicate_id: canonical_id}). Merges only on identical
    title+company+work mode+region+location with no pay conflict; the lowest id is kept."""
    vocab = load_vocab()
    jobs = sorted((normalize_posting(r, vocab) for r in raws), key=lambda j: j.id)
    kept: list[Job] = []
    merged: dict[str, str] = {}
    for j in jobs:
        twin = next((k for k in kept if _sig(k) == _sig(j) and not _pay_conflict(k, j)), None)
        if twin is None:
            kept.append(j)
        else:
            twin.duplicate_ids.append(j.id)
            merged[j.id] = twin.id
    return kept, merged
