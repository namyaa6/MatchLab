"""Normalize fixtures and persist canonical jobs.  Run from backend/:  python -m app.ingest"""
from __future__ import annotations

import json
from collections import Counter

from . import db, fixtures
from .schemas import Job
from .services.normalize import normalize_all


def load_jobs() -> tuple[list[Job], dict[str, str]]:
    return normalize_all(fixtures.load_raw_postings())


def persist(jobs: list[Job], path=None) -> dict:
    """Insert each job; a changed body gets revision+1, an unchanged one is left alone."""
    db.init_db(path)
    new = changed = same = 0
    with db.connect(path) as conn:
        for j in jobs:
            row = conn.execute("SELECT revision, body FROM jobs WHERE id=? ORDER BY revision DESC LIMIT 1", (j.id,)).fetchone()
            body = j.model_copy(update={"revision": 1}).model_dump(mode="json")
            if row is None:
                conn.execute("INSERT INTO jobs VALUES (?,?,?)", (j.id, 1, json.dumps(body)))
                new += 1
            else:
                old = json.loads(row["body"]); old.pop("revision", None); cmp = {k: v for k, v in body.items() if k != "revision"}
                if old == cmp:
                    same += 1
                else:
                    rev = row["revision"] + 1
                    body["revision"] = rev
                    conn.execute("INSERT INTO jobs VALUES (?,?,?)", (j.id, rev, json.dumps(body)))
                    changed += 1
    return {"new": new, "changed": changed, "unchanged": same}


def main() -> None:
    raws = fixtures.load_raw_postings()
    jobs, merged = load_jobs()
    res = persist(jobs)
    unknown = Counter()
    for j in jobs:
        for f in ("location", "work_mode", "remote_region", "currency", "period", "start_window"):
            if getattr(j, f) is None:
                unknown[f] += 1
        if j.pay_status.value == "unknown":
            unknown["pay_status"] += 1
        if not j.required_skills and not j.required_skill_groups:
            unknown["no_required_skills"] += 1
    print(f"raw postings: {len(raws)} | unique jobs: {len(jobs)} | merged duplicates: {merged or 'none'}")
    print(f"db: {res}")
    print("unknown/unstated field counts:", dict(unknown))


if __name__ == "__main__":
    main()
