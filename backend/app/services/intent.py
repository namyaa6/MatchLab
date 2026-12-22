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
    return Intent(id=f"intent_{h}", query=query, hard_constraints=hard, soft_preferences=soft, canonical_hash=h)


def confirm(intent: Intent) -> Intent:
    return intent.model_copy(update={
        "hard_constraints": [c.model_copy(update={"confirmed_by_user": True}) for c in intent.hard_constraints]})


def get(intent: Intent, key: str) -> Optional[Constraint]:
    return next((c for c in intent.hard_constraints if c.key == key), None)
