"""Saved search preferences ("Your search"). Stored apart from the evidence profile: saving never creates a
profile revision. On Discover they become SUGGESTED chips (source="profile"); they filter only after the user
confirms them. Roles and categories are ranking words only. Text in the search box wins over a preference.
"""
from __future__ import annotations

import json
import sqlite3
from functools import lru_cache
from datetime import datetime, timezone
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .. import config
from ..schemas import Constraint, Intent
from .intent import canonical_hash

JOB_TYPES = {"internship": "Internship", "full_time": "Full-time", "contract": "Contract"}   # only what the Job schema has
WORKPLACES = {"remote": "Remote", "hybrid": "Hybrid", "onsite": "On-site"}
COMPANY_OPTIONS = {
    "size": {"startup": "Startup", "small": "Small", "mid_size": "Mid-size", "large": "Large"},
    "funding": {"early_stage": "Early stage", "growth": "Growth", "late_stage": "Late stage", "other_funded": "Other funded"},
    "business_model": {"product": "Product", "services": "Services", "gcc": "Global capability centre",
                       "staffing": "Staffing", "marketplace": "Marketplace", "hybrid": "Hybrid"},
    "customers": {"b2b": "B2B", "b2c": "B2C", "both": "Both"},
}
COMPANY_GROUPS = tuple(COMPANY_OPTIONS)


class Prefs(BaseModel):
    """Every field optional; the default is 'no preference'."""
    model_config = ConfigDict(extra="forbid")
    role_categories: list[str] = Field(default_factory=list)
    roles: list[str] = Field(default_factory=list)
    job_types: list[str] = Field(default_factory=list)
    workplace: list[str] = Field(default_factory=list)
    country: Optional[str] = "India"
    cities: list[str] = Field(default_factory=list)
    min_stipend_inr_month: Optional[int] = None
    paid_only: bool = False
    company_size: list[str] = Field(default_factory=list)
    company_funding: list[str] = Field(default_factory=list)
    company_business_model: list[str] = Field(default_factory=list)
    company_customers: list[str] = Field(default_factory=list)
    hide_unconfirmed_open: bool = False

    @field_validator("job_types")
    @classmethod
    def _types(cls, v):
        bad = set(v) - set(JOB_TYPES)
        if bad:
            raise ValueError(f"job type not available: {sorted(bad)}")
        return list(dict.fromkeys(v))

    @field_validator("workplace")
    @classmethod
    def _wp(cls, v):
        bad = set(v) - set(WORKPLACES)
        if bad:
            raise ValueError(f"workplace not recognised: {sorted(bad)}")
        return list(dict.fromkeys(v))

    @field_validator("role_categories")
    @classmethod
    def _cats(cls, v):
        known = {c["id"] for c in load_categories()}
        bad = set(v) - known
        if bad:
            raise ValueError(f"role category not recognised: {sorted(bad)}")
        return list(dict.fromkeys(v))

    @field_validator("min_stipend_inr_month")
    @classmethod
    def _pay(cls, v):
        if v is not None and v < 0:
            raise ValueError("minimum stipend cannot be negative")
        return v or None

    @field_validator("roles", "cities")
    @classmethod
    def _clean(cls, v):
        out, seen = [], set()
        for x in v:
            x = " ".join(str(x).split())
            if x and x.lower() not in seen:
                seen.add(x.lower()); out.append(x)
        return out

    def company_filter(self) -> dict[str, list[str]]:
        raw = {"size": self.company_size, "funding": self.company_funding,
               "business_model": self.company_business_model, "customers": self.company_customers}
        return {g: v for g, v in raw.items() if v}

    @field_validator("company_size", "company_funding", "company_business_model", "company_customers")
    @classmethod
    def _co(cls, v, info):
        group = info.field_name.removeprefix("company_")
        bad = set(v) - set(COMPANY_OPTIONS[group])
        if bad:
            raise ValueError(f"{group} value not recognised: {sorted(bad)}")
        return list(dict.fromkeys(v))

    def is_empty(self) -> bool:
        return self == Prefs(country=self.country)


# ---------------------------------------------------------------- reference data
def load_categories() -> list[dict]:
    return json.loads(config.ROLE_CATEGORIES_PATH.read_text(encoding="utf-8"))["categories"]


def categories_for_job(title: str, skills: list[str]) -> list[str]:
    """Category ids whose keywords appear in the title or skills (display/grouping only; never a filter)."""
    text = " " + " ".join([title.lower(), *[s.lower() for s in skills]]) + " "
    return [c["id"] for c in load_categories() if any(f" {k} " in text or k in title.lower() for k in c["keywords"])]


def company_attributes() -> Optional[dict[str, dict]]:
    """None when the file is missing. Values outside the allowed lists are treated as unknown (None)."""
    p = config.COMPANY_ATTRS_PATH
    if not p.exists():
        return None
    return _read_attrs(str(p), p.stat().st_mtime_ns)


@lru_cache(maxsize=4)
def _read_attrs(path: str, _mtime: int) -> dict[str, dict]:
    raw = json.loads(open(path, encoding="utf-8").read())
    return {name: {g: (a.get(g) if a.get(g) in COMPANY_OPTIONS[g] else None) for g in COMPANY_GROUPS} for name, a in raw.items()}


def company_match(attrs: Optional[dict], group: str, wanted: list[str]) -> Optional[bool]:
    """True/False, or None when the company's value is not known. A B2B filter also accepts 'both'."""
    have = (attrs or {}).get(group)
    if have is None:
        return None
    if group == "customers" and have == "both":
        return any(w in ("b2b", "b2c", "both") for w in wanted)
    return have in wanted


def options() -> dict:
    return {
        "categories": [{"id": c["id"], "label": c["label"], "roles": c["roles"]} for c in load_categories()],
        "job_types": [{"id": k, "label": v} for k, v in JOB_TYPES.items()],
        "workplaces": [{"id": k, "label": v} for k, v in WORKPLACES.items()],
        "company": {g: [{"id": k, "label": v} for k, v in o.items()] for g, o in COMPANY_OPTIONS.items()},
        "company_attributes_available": company_attributes() is not None,
    }


# ---------------------------------------------------------------- storage (no profile revision)
def load(conn: sqlite3.Connection, cid: str) -> Prefs:
    row = conn.execute("SELECT body FROM search_prefs WHERE candidate_id=?", (cid,)).fetchone()
    return Prefs.model_validate_json(row["body"]) if row else Prefs()


def save(conn: sqlite3.Connection, cid: str, p: Prefs) -> Prefs:
    conn.execute("INSERT OR REPLACE INTO search_prefs (candidate_id, body, updated_at) VALUES (?,?,?)",
                 (cid, p.model_dump_json(), datetime.now(timezone.utc).isoformat(timespec="seconds")))
    conn.commit()
    return p


# ---------------------------------------------------------------- preferences -> chips
def _terms(p: Prefs) -> list[str]:
    cats = {c["id"]: c for c in load_categories()}
    out = [r.lower() for r in p.roles]
    for cid in p.role_categories:
        out += [k.lower() for k in cats[cid]["keywords"]]
    return list(dict.fromkeys(out))


def _location(p: Prefs) -> Optional[dict]:
    wp = set(p.workplace)
    opts: list[dict] = []
    in_person = bool(wp & {"hybrid", "onsite"})
    mode = "onsite" if wp & {"onsite"} and "hybrid" not in wp else None
    for city in p.cities:
        if in_person or not wp:
            opts.append({"city": city, "work_mode": mode, "region": None})
    if "remote" in wp:
        opts.append({"city": None, "work_mode": "remote", "region": p.country or None})
    if in_person and not p.cities:
        return None          # an in-person preference needs a city; with none, a remote-only chip would mislead
    return {"any_of": opts} if opts else None


def chips_from_prefs(p: Prefs, *, company_file: bool) -> tuple[list[Constraint], list[Constraint]]:
    """(hard chips, soft chips), all unconfirmed and tagged source='profile'."""
    hard: list[Constraint] = []
    def add(key, value):
        hard.append(Constraint(key=key, value=value, hard=True, confirmed_by_user=False, source="profile"))
    if p.paid_only:
        add("pay", "paid")
    if p.min_stipend_inr_month:
        add("min_pay", {"amount": p.min_stipend_inr_month, "currency": "INR", "period": "month"})
    if p.job_types:
        add("types", list(p.job_types))
    loc = _location(p)
    if loc:
        add("location", loc)
    cf = p.company_filter()
    if cf and company_file:
        add("company", cf)
    if p.hide_unconfirmed_open:
        add("open_only", True)
    soft = []
    t = _terms(p)
    if t:
        soft.append(Constraint(key="role_terms", value=t, hard=False, source="profile"))
    return hard, soft


def merge_into(intent: Intent, p: Prefs) -> Intent:
    """Add preference chips to a parsed intent. If the search text already set that kind of chip, the text wins."""
    hard, soft = chips_from_prefs(p, company_file=company_attributes() is not None)
    have = {c.key for c in intent.hard_constraints}
    # a text 'type' chip and a preference 'types' list say the same thing
    if "type" in have:
        have.add("types")
    hard = [c for c in hard if c.key not in have]
    soft = [c for c in soft if c.key not in {s.key for s in intent.soft_preferences}]
    if not hard and not soft:
        return intent
    hs, ss = intent.hard_constraints + hard, intent.soft_preferences + soft
    h = canonical_hash(hs, ss)
    return intent.model_copy(update={"hard_constraints": hs, "soft_preferences": ss, "canonical_hash": h, "id": f"intent_{h}"})
