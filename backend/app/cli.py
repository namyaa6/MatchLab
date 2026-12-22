"""Developer CLI.  Run from backend/:  python -m app.cli <command>

  validate-fixtures   validate jobs, candidates, queries, expected fields, label files
  labels --check      report label completion and per-query counts taken from the label files
  ingest              normalize fixtures and store canonical jobs in SQLite
  search --query Q --candidate ID [--top N] [--explain] [--orderings]   gated hybrid search with evidence
  gate --query Q --candidate ID [--show]   parse Q, apply hard gates, print eligible / needs-verification / excluded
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


def search_cmd(query: str, candidate_id: str, top: int, explain: bool, orderings: bool) -> int:
    from .services import search as S
    from .services.match import explain as ex
    cand = next((c for c in fixtures.load_candidates() if c.id == candidate_id), None)
    if cand is None:
        print("unknown candidate", candidate_id)
        return 1
    res = {o: S.search(cand, query, ordering=o, page_size=max(top, 50)) for o in (S.ORDERINGS if orderings else ("final",))}
    r = res["final"]
    emb = r["embedder"]
    print(f"embedder: {emb['name']} (real={emb['is_real']}{'' if emb['is_real'] else ', FALLBACK: ' + str(emb['fallback_reason'])})")
    print(f"eligible={r['eligible_count']} needs_verification={r['needs_verification_count']} "
          f"excluded={r['excluded_count']} of {r['total_unique_jobs']} unique jobs  excluded_by_reason={r['excluded_by_reason']}")
    names = {"bm25": "O1 BM25 only", "rrf": "O2 hybrid RRF", "final": "O3 hybrid + evidence"}
    for o, rr in res.items():
        print(f"\n== {names[o]}: top {top} eligible")
        for h in rr["results"][:top]:
            rec = h["record"]
            sc = "-" if rec.score is None else f"{rec.score:.2f}"
            print(f"  {h['rank']:>2}. {h['job'].id:4} {h['job'].title[:38]:38} fit={rec.fit if rec.fit is None else round(rec.fit, 2)!s:5} "
                  f"score={sc:5} {rec.fit_label.value}" + ("  [limited requirement info]" if rec.limited_requirement_info else ""))
            if explain and o == "final":
                for line in ex(rec)[:12]:
                    print("        " + line)
                for m in rec.requirement_matches:
                    for s in m.snippets[:1]:
                        print(f"        evidence[{m.requirement_id}]: {s[:90]}")
    print(f"\n== needs verification ({r['needs_verification_count']}), not in the ranked feed:")
    for h in r["needs_verification"][:top]:
        print(f"  {h['job'].id:4} {h['job'].title[:38]:38} {', '.join(h['verify'])}")
    return 0


def gate_cmd(query: str, candidate_id: str, show: bool) -> int:
    from .ingest import load_jobs
    from .services import gates, intent as intent_mod
    cand = next((c for c in fixtures.load_candidates() if c.id == candidate_id), None)
    if cand is None:
        print("unknown candidate", candidate_id)
        return 1
    jobs, _ = load_jobs()
    it = intent_mod.parse_intent(query)
    print(f"intent {it.id}")
    for c in it.hard_constraints:
        print(f"  HARD {c.key}: {c.value}  (confirmed={c.confirmed_by_user})")
    for c in it.soft_preferences:
        print(f"  soft {c.key}: {c.value}")
    res = gates.run_gates(jobs, cand, it)
    s = gates.summarize(res)
    print(f"eligible={s['eligible_count']}  needs_verification={s['needs_verification_count']}  "
          f"excluded={s['excluded_count']}  (of {s['total']} unique jobs)")
    print("excluded by reason:", s["excluded_by_reason"])
    by = {j.id: j for j in jobs}
    for state in ("eligible", "needs_verification", "excluded"):
        rows = [g for g in res if g.state.value == state]
        if show or state != "excluded":
            print(f"\n== {state} ({len(rows)})")
            for g in rows:
                codes = [x.code for x in g.reasons if x.severity != gates.NOTE] if state != "eligible" else \
                        [x.code for x in g.reasons if x.severity == gates.NOTE and x.code.startswith(("grad", "start"))]
                print(f"  {g.job_id:5} {by[g.job_id].title[:44]:44} {', '.join(codes)}")
    return 0


def main() -> None:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate-fixtures")
    sub.add_parser("ingest")
    sp = sub.add_parser("search")
    sp.add_argument("--query", required=True)
    sp.add_argument("--candidate", required=True)
    sp.add_argument("--top", type=int, default=5)
    sp.add_argument("--explain", action="store_true")
    sp.add_argument("--orderings", action="store_true", help="show BM25-only, RRF and hybrid+evidence side by side")
    gp = sub.add_parser("gate")
    gp.add_argument("--query", required=True)
    gp.add_argument("--candidate", required=True)
    gp.add_argument("--show", action="store_true", help="list every job with its reasons")
    lp = sub.add_parser("labels")
    lp.add_argument("--check", action="store_true")
    args = p.parse_args()
    if args.cmd == "validate-fixtures":
        raise SystemExit(validate_fixtures())
    if args.cmd == "ingest":
        from . import ingest
        ingest.main()
        raise SystemExit(0)
    if args.cmd == "search":
        raise SystemExit(search_cmd(args.query, args.candidate, args.top, args.explain, args.orderings))
    if args.cmd == "gate":
        raise SystemExit(gate_cmd(args.query, args.candidate, args.show))
    if args.cmd == "labels":
        raise SystemExit(labels_check())


if __name__ == "__main__":
    main()
