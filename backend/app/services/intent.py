"""M1: natural-language search -> structured Intent (hard constraints vs soft preferences).

Rules-first and deterministic. Nothing is invented: a stipend without a stated currency or period keeps
those fields None. Hard constraints start unconfirmed; `confirm()` marks them user-confirmed.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from typing import Optional

from .. import config
from ..schemas import Constraint, Intent
from .llm import LLMProvider, NullProvider
from .normalize import MONTHS, load_vocab

_CUR = {"inr": "INR", "rs": "INR", "rs.": "INR", "\u20b9": "INR", "usd": "USD", "$": "USD"}
_PERIOD = {"month": "month", "week": "week", "hour": "hour", "year": "year"}
_DOMAIN_TERMS = ["data science", "frontend", "front-end", "full-stack", "full stack", "backend", "back-end",
                 "software engineering", "research", "ai"]


def _next_month(name: str, today: date) -> str:
    """'January' -> next occurrence of that month on or after today's month (YYYY-MM)."""
    m = MONTHS[name.lower()]
    y = today.year + (1 if m < today.month else 0)
    return f"{y:04d}-{m:02d}"


def _city(raw: str) -> str:
    v = load_vocab()
    return v.city(raw) or raw.strip().title()


def parse_rules(query: str, today: Optional[date] = None) -> tuple[list[Constraint], list[Constraint]]:
    today = today or date.fromisoformat(config.FIXTURE_NOW[:10])
    q = query.strip()
    low = q.lower()
    hard: list[Constraint] = []
    soft: list[Constraint] = []

    if re.search(r"\binterns(hips?)?\b", low):
        hard.append(Constraint(key="type", value="internship"))
    if re.search(r"\bnot unpaid\b", low) or re.search(r"(?<!un)\bpaid\b", low):
        hard.append(Constraint(key="pay", value="paid"))
    m = re.search(r"stipend\s+(?:of\s+)?(?:at least|minimum|min\.?|>=)\s*(?:(inr|rs\.?|\u20b9|usd|\$)\s*)?([\d,]+(?:\.\d+)?)\s*(k)?"
                  r"(?:\s*(?:per|/|a)\s*(month|week|hour|year))?", low)
    if m:
        amt = float(m.group(2).replace(",", "")) * (1000 if m.group(3) else 1)
        hard.append(Constraint(key="min_pay", value={
            "amount": amt, "currency": _CUR.get(m.group(1)) if m.group(1) else None,
            "period": _PERIOD.get(m.group(4)) if m.group(4) else None}))

    loc = None
    low_for_terms = low
    m = re.search(r"(?:(on-?site)\s+)?in\s+([a-z ]+?)\s+or\s+remote(?:\s+within\s+([a-z]+))?", low)
    if m:
        city_opt = {"city": _city(m.group(2)), "work_mode": "onsite" if m.group(1) else None, "region": None}
        remote_opt = {"city": None, "work_mode": "remote", "region": (m.group(3) or "").title() or None}
        loc = [city_opt, remote_opt]
    else:
        region, span = _remote_region(low)
        if span:
            loc = [{"city": None, "work_mode": "remote", "region": region}]
            low_for_terms = low[:span[0]] + " " + low[span[1]:]
    if loc:
        hard.append(Constraint(key="location", value={"any_of": loc}))

    m = re.search(rf"\bstarting\s+(?:in\s+)?({'|'.join(MONTHS)})\b", low)
    if m:
        hard.append(Constraint(key="start_month", value=_next_month(m.group(1), today)))
    m = re.search(rf"\bavailable\s+from\s+({'|'.join(MONTHS)})\b", low)
    if m:
        hard.append(Constraint(key="available_from", value=_next_month(m.group(1), today)))

    terms: list[str] = []
    stripped = re.sub(r"\bremote within [a-z]+\b|\bstipend at least [^,]*", " ", low_for_terms)
    for mt in load_vocab().find(stripped):
        terms += [t for t in mt.targets if t not in ("go",)]
    for t in _DOMAIN_TERMS:
        if re.search(rf"(?<![\w-]){re.escape(t)}(?![\w-])", stripped):
            terms.append({"front-end": "frontend", "back-end": "backend", "full stack": "full-stack"}.get(t, t))
    if "ai" in terms and "machine learning" in terms:
        pass
    terms = list(dict.fromkeys(terms))
    if terms:
        soft.append(Constraint(key="role_terms", value=terms, hard=False))
    return hard, soft


def conflict_notes(query: str) -> list[str]:
    """Plain-words notes when the text says opposite things. The parser's behaviour is unchanged; this only reports it."""
    low = query.lower()
    notes: list[str] = []
    if re.search(r"(?<!not )\bunpaid\b", low) and (re.search(r"\bnot unpaid\b", low) or re.search(r"(?<!un)\bpaid\b", low)):
        notes.append("You mentioned both paid and unpaid. We used paid. Edit the chips if that's wrong.")
    or_remote = re.search(r"in\s+[a-z ]+?\s+or\s+remote", low)      # "on-site in Pune or remote" is a valid combination
    if not or_remote and re.search(r"\bremote\b", low) and re.search(r"\bon-?site\b|\bin-?office\b", low):
        notes.append("You mentioned both remote and on-site. We used remote. Edit the chips if that's wrong.")
    for word, label in (("starting\\s+(?:in\\s+)?", "start months"), ("available\\s+from\\s+", "available-from months")):
        months = list(dict.fromkeys(m.group(1) for m in re.finditer(rf"\b{word}({'|'.join(MONTHS)})\b", low)))
        if len(months) > 1:
            notes.append(f"You mentioned two {label} ({months[0].title()} and {months[1].title()}). We used {months[0].title()}. Edit the chips if that's wrong.")
    return notes


def _remote_region(low: str):
    """'remote India' | 'remote in India' | 'India remote' | 'remote within India' -> (region, (start, end)).
    'remote' alone -> (None, span). No 'remote' word -> (None, None). A region is only taken from the known list
    (data/aliases.json regions), except after 'within', which accepts any single word."""
    regions = load_vocab().regions
    alt = "|".join(re.escape(k) for k in sorted(regions, key=len, reverse=True))
    m = re.search(rf"\bremote\s+(?:(?:within|in|across|from)\s+)?({alt})\b", low) \
        or re.search(rf"\b({alt})\s+remote\b", low)
    if m:
        return regions[m.group(1)], m.span()
    m = re.search(r"\bremote\s+within\s+([a-z]+)\b", low)
    if m:
        return m.group(1).title(), m.span()
    m = re.search(r"\bremote\b", low)
    return (None, m.span()) if m else (None, None)


def canonical_hash(hard: list[Constraint], soft: list[Constraint]) -> str:
    """Stable across wording, case, punctuation and confirmation state."""
    def norm(c: Constraint):
        v = c.value
        if isinstance(v, list):
            v = sorted(v)
        return [c.key, v, c.hard]
    items = sorted((norm(c) for c in hard + soft), key=lambda x: json.dumps(x, sort_keys=True))
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()[:16]


def parse_intent(query: str, provider: Optional[LLMProvider] = None, today: Optional[date] = None) -> Intent:
    """Use the provider's output only if it validates; otherwise (or with no key) use the rules."""
    hard = soft = None
    prov = provider or NullProvider()
    try:
        out = prov.extract_intent(query)
        if out:
            hard = [Constraint(**c) for c in out["hard_constraints"]]
            soft = [Constraint(**{**c, "hard": False}) for c in out.get("soft_preferences", [])]
    except Exception:
        hard = soft = None
    if hard is None:
        hard, soft = parse_rules(query, today)
    h = canonical_hash(hard, soft)
    return Intent(id=f"intent_{h}", query=query, hard_constraints=hard, soft_preferences=soft, canonical_hash=h,
                  notes=conflict_notes(query))


def confirm(intent: Intent) -> Intent:
    return intent.model_copy(update={
        "hard_constraints": [c.model_copy(update={"confirmed_by_user": True}) for c in intent.hard_constraints]})


def get(intent: Intent, key: str) -> Optional[Constraint]:
    return next((c for c in intent.hard_constraints if c.key == key), None)


# ---------------------------------------------------------------- user-edited chips (suggested vs confirmed)
_TYPES = {"internship", "full_time", "contract"}
_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
HARD_KEYS = {"type", "types", "pay", "min_pay", "location", "start_month", "available_from", "company", "open_only"}
SOFT_KEYS = {"role_terms"}


def validate_constraint(c: Constraint) -> Constraint:
    """Reject malformed user-edited chips. Raises ValueError with a plain message."""
    v = c.value
    if c.key not in HARD_KEYS | SOFT_KEYS:
        raise ValueError(f"unknown constraint '{c.key}'")
    if (c.key in SOFT_KEYS) == c.hard:
        raise ValueError(f"'{c.key}' must be {'a preference' if c.key in SOFT_KEYS else 'a requirement'}")
    if c.key == "type" and v not in _TYPES:
        raise ValueError("type must be internship, full_time or contract")
    if c.key == "types" and not (isinstance(v, list) and v and set(v) <= _TYPES):
        raise ValueError("job types must be a non-empty list of internship, full_time or contract")
    if c.key == "company":
        from .prefs import COMPANY_OPTIONS
        if not isinstance(v, dict) or not v or any(g not in COMPANY_OPTIONS or not isinstance(x, list) or not x or set(x) - set(COMPANY_OPTIONS[g])
                                                    for g, x in v.items()):
            raise ValueError("company filter needs at least one recognised size, funding, business model or customer value")
    if c.key == "open_only" and v is not True:
        raise ValueError("open_only can only be true")
    if c.key == "pay" and v != "paid":
        raise ValueError("pay can only be 'paid'")
    if c.key == "min_pay":
        if not isinstance(v, dict) or not isinstance(v.get("amount"), (int, float)) or v["amount"] <= 0:
            raise ValueError("minimum stipend needs a positive amount")
        if v.get("currency") not in (None, "INR", "USD") or v.get("period") not in (None, "month", "week", "hour", "year"):
            raise ValueError("minimum stipend currency or period is not recognised")
    if c.key == "location":
        opts = v.get("any_of") if isinstance(v, dict) else None
        if not opts or not isinstance(opts, list):
            raise ValueError("location needs at least one option")
        for o in opts:
            if not isinstance(o, dict) or o.get("work_mode") not in (None, "remote", "onsite") or not (o.get("city") or o.get("work_mode")):
                raise ValueError("each location option needs a city or a work mode")
    if c.key in ("start_month", "available_from") and not (isinstance(v, str) and _MONTH.match(v)):
        raise ValueError("month must look like 2027-01")
    if c.key == "role_terms" and not (isinstance(v, list) and v and all(isinstance(t, str) and t.strip() for t in v)):
        raise ValueError("role terms must be a non-empty list of words")
    return c


def build_intent(query: str, hard: list[Constraint], soft: list[Constraint]) -> tuple[Intent, list[Constraint]]:
    """Intent from the user's chips. ONLY confirmed hard constraints become gates; the rest are returned as
    `suggested` and have no effect. The hash covers what is applied, so records for different choices never collide."""
    hard = [validate_constraint(c) for c in hard]
    soft = [validate_constraint(c.model_copy(update={"hard": False})) for c in soft]
    applied = [c for c in hard if c.confirmed_by_user]
    suggested = [c for c in hard if not c.confirmed_by_user]
    h = canonical_hash(applied, soft)
    return Intent(id=f"intent_{h}", query=query, hard_constraints=applied, soft_preferences=soft, canonical_hash=h), suggested
