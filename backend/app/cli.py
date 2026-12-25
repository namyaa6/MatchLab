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


def resume_cmd(pdf: str) -> int:
    """Parse a resume PDF, store the original, and run the unchanged-original hash check. Prints counts only."""
    from pathlib import Path
    from .db import connect, init_db
    from .services import resume
    path = Path(pdf)
    data = path.read_bytes()
    parsed = resume.parse_pdf(data)
    init_db()
    with connect() as conn:
        rid = resume.store_original(conn, data, path.name)
        chk = resume.verify_original(conn, rid, path)
    print(f"resume {rid}: {parsed.pages} page(s), sha256 {parsed.sha256[:16]}...")
    print(f"parsed: {len(parsed.skills)} skills, {len(parsed.experience)} experience, {len(parsed.projects)} projects, "
          f"{sum(len(e.bullets) for e in parsed.experience + parsed.projects)} bullets, "
          f"{len(parsed.certifications)} certifications, grad_year={parsed.grad_year}, degree_level={parsed.degree_level}")
    print(f"contact lines dropped: {parsed.dropped_contact_lines}; unparsed lines: {len(parsed.unparsed)}")
    print(f"original unchanged: {chk['unchanged']} (stored == recorded: {chk['recomputed_sha256'] == chk['recorded_sha256']}, "
          f"disk == recorded: {chk.get('disk_matches_recorded')})")
    return 0 if chk["unchanged"] else 1


def freshness_cmd(now: str | None, ttl: float | None) -> int:
    """Fixture-driven freshness for every job (no network). --now/--ttl show how the TTL changes the result."""
    from collections import Counter
    from .services import freshness
    from . import fixtures
    from .services.normalize import normalize_all
    raws = {r.id: r for r in fixtures.load_raw_postings()}
    jobs, _ = normalize_all(list(raws.values()))
    c: Counter = Counter()
    for j in jobs:
        f = freshness.assess(raws[j.id], j.expires_at, now, ttl)
        c[f.status.value] += 1
        print(f"{j.id:4} {f.status.value:16} link={f.official_link_status:11} stale={f.check_stale!s:5} {f.reason}")
    print(dict(c))
    return 0


def eval_cmd(final: bool, out: str | None) -> int:
    from pathlib import Path
    from . import evaluation as E
    res = E.run(final=final, out=Path(out) if out else None)
    e = res["setup"]["embedder"]
    print(f"embedder: {e['name']} (real={e['is_real']})  date={res['setup']['evaluation_date']}")
    g = res["gate"]
    print(f"gate agreement {g['agree']}/{g['pairs']}  {g['disagreement_counts']}")
    print("frozen weights:", res["frozen_weights"]["decision"])
    for part in ("dev", "heldout"):
        for cfg in ("defaults", "frozen"):
            agg = res["ranking"][part][cfg]["aggregate"]
            print(f"{part:8}{cfg:9}" + "  ".join(f"{o}={agg[o]['ndcg@10']['mean']:.3f}" for o in E.ORDERINGS if agg[o]['ndcg@10']['mean'] is not None))
    print(f"evidence {res['evidence']['agree']}/{res['evidence']['rows']}  fields {res['fields']['overall']:.3f}")
    print("wrote", res["_path"])
    if final or e["is_real"]:
        print("report:", E.write_report(res))
    return 0


def report_cmd(check: bool, markdown: bool = True) -> int:
    """Print the COMMITTED evaluation numbers (eval/results.json) as tables. With --check, also run the evaluation fresh into a
    temporary folder and say whether it matches the committed file exactly. Read-only: nothing in eval/ or docs/ is written."""
    import json
    import tempfile
    from pathlib import Path
    from . import evaluation as E
    res = json.loads(E.RESULTS_PATH.read_text(encoding="utf-8"))
    st, g, ev, fl, fw = res["setup"], res["gate"], res["evidence"], res["fields"], res["frozen_weights"]
    emb = st["embedder"]
    rows: list[tuple[str, str]] = [
        ("embedder", f"{emb['name']} {emb['version']} (real={emb['is_real']})"), ("evaluation date", st["evaluation_date"]),
        ("unique jobs / queries", f"{st['unique_jobs']} / {st['queries']} (dev {len(st['dev_queries'])}, held-out {len(st['heldout_queries'])})"),
        ("gate decisions agreeing with the label file", f"{g['agree']} of {g['pairs']} = {g['accuracy']:.3f}"),
        ("evidence states agreeing with the expected-evidence file", f"{ev['agree']} of {ev['rows']} = {ev['accuracy']:.3f}"),
        ("normalised fields agreeing", f"{fl['overall']:.3f}"),
        ("frozen weights", f"{fw['decision']} (the app's own defaults stay at fit {fw['defaults']['fit_weight']})"),
    ]
    out: list[str] = []
    out += ["| item | committed value |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows] + [""]
    out += ["| split | weights | ordering | ranking-valid queries | mean nDCG@10 | mean P@5 |", "|---|---|---|---|---|---|"]
    for part in ("dev", "heldout"):
        for cfg in ("defaults", "frozen"):
            agg = res["ranking"][part][cfg]["aggregate"]
            for o in E.ORDERINGS:
                a = agg[o]
                if a["ndcg@10"]["mean"] is None:
                    continue
                out.append(f"| {part} | {cfg} | {o} | {a['ndcg@10']['n']} | {a['ndcg@10']['mean']:.3f} | {a['p@5']['mean']:.2f} |")
    print("\n".join(out))
    if not check:
        print("\n(committed values from eval/results.json; add --check to compare with a fresh run)")
        return 0
    print("\nRunning the evaluation fresh into a temporary folder (real embedder required) ...")
    with tempfile.TemporaryDirectory() as t:
        fresh_path = Path(t) / "results.json"
        E.run(final=True, out=fresh_path, frozen_out=Path(t) / "frozen_weights.json")
        fresh = json.loads(fresh_path.read_text(encoding="utf-8"))
    same = fresh == res
    print("fresh run == committed eval/results.json:", "IDENTICAL" if same else "DIFFERENT")
    return 0 if same else 1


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
    rp = sub.add_parser("resume")
    rp.add_argument("--pdf", default="../data/private/resume.pdf")
    fp = sub.add_parser("freshness")
    fp.add_argument("--now", default=None, help="ISO timestamp to evaluate TTL against (default: fixture clock)")
    fp.add_argument("--ttl", type=float, default=None, help="TTL in hours (default: config.FRESHNESS_TTL_HOURS)")
    ep = sub.add_parser("eval")
    ep.add_argument("--final", action="store_true", help="require the real sentence-transformers embedder")
    ep.add_argument("--out", default=None)
    rep = sub.add_parser("report", help="print the committed evaluation numbers; --check re-runs and compares")
    rep.add_argument("--check", action="store_true", help="also run the evaluation fresh (real embedder) and compare with eval/results.json")
    rep.add_argument("--markdown", action="store_true", help="same tables, markdown")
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
    if args.cmd == "resume":
        raise SystemExit(resume_cmd(args.pdf))
    if args.cmd == "freshness":
        raise SystemExit(freshness_cmd(args.now, args.ttl))
    if args.cmd == "labels":
        raise SystemExit(labels_check())
    if args.cmd == "eval":
        raise SystemExit(eval_cmd(args.final, args.out))
    if args.cmd == "report":
        raise SystemExit(report_cmd(args.check, args.markdown))


if __name__ == "__main__":
    main()
