"""Developer CLI.  Run from backend/:  python -m app.cli <command>

  validate-fixtures   validate jobs, candidates, queries, expected fields, label files
  labels --check      report which label cells you still need to fill, and per-query eligible counts
"""
from __future__ import annotations

import argparse
from collections import defaultdict

from . import config, fixtures
from .models import EligibilityState


def validate_fixtures() -> int:
    jobs = fixtures.load_raw_postings()
    cands = fixtures.load_candidates()
    queries = fixtures.load_queries()
    expected = fixtures.load_expected_fields()
    by_type: dict[str, int] = defaultdict(int)
    for j in jobs:
        by_type[j.fixture_type.value] += 1
    missing = [j.id for j in jobs if j.id not in expected]
    print(f"jobs: {len(jobs)} {dict(by_type)} | candidates: {[c.id for c in cands]} | queries: {len(queries)}")
    if missing:
        print("ERROR: no expected_fields for", missing)
        return 1
    print("fixtures OK")
    return 0


def labels_check() -> int:
    rel = fixtures.relevance_rows()
    evi = fixtures.evidence_rows()
    valid_elig = {e.value for e in EligibilityState}
    q_text = {q["id"]: q for q in fixtures.load_queries()}

    blank_rel = [r for r in rel if not r["relevance"].strip() or not r["expected_eligibility"].strip()]
    bad = [r for r in rel if (r["expected_eligibility"].strip() and r["expected_eligibility"] not in valid_elig)
           or (r["relevance"].strip() and r["relevance"] not in {"0", "1", "2", "3"})]
    blank_evi = [r for r in evi if not r["expected_state"].strip() or not r["evidence_quote_or_bullet_id"].strip()]
    print(f"relevance_to_fill.csv: {len(rel) - len(blank_rel)}/{len(rel)} rows complete, {len(bad)} invalid")
    print(f"expected_evidence_to_fill.csv: {len(evi) - len(blank_evi)}/{len(evi)} rows complete")

    print("\nper-query (from the label files):")
    print(f"{'query':6}{'split':9}{'complete':>10}{'eligible':>10}{'relevant':>10}  ranking_metrics_valid")
    for qid, q in q_text.items():
        rows = [r for r in rel if r["query_id"] == qid]
        done = [r for r in rows if r["relevance"].strip() and r["expected_eligibility"].strip()]
        elig = [r for r in done if r["expected_eligibility"] == "eligible"]
        relevant = [r for r in elig if int(r["relevance"]) >= config.RELEVANT_THRESHOLD]
        complete = len(done) == len(rows)
        valid = complete and len(elig) >= config.RANKING_MIN_ELIGIBLE and len(relevant) >= config.RANKING_MIN_RELEVANT
        print(f"{qid:6}{q['split']:9}{f'{len(done)}/{len(rows)}':>10}{len(elig):>10}{len(relevant):>10}  "
              f"{'yes' if valid else ('no' if complete else 'pending')}")
    return 1 if bad else 0


def main() -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate-fixtures")
    lp = sub.add_parser("labels")
    lp.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.cmd == "validate-fixtures":
        raise SystemExit(validate_fixtures())
    if args.cmd == "labels":
        raise SystemExit(labels_check())


if __name__ == "__main__":
    main()
