"""M15 evaluation: gate / ranking / evidence / field-extraction metrics, dev-only tuning, frozen weights.

Labels follow docs/labelling_rules.md. Run from backend/:  python -m app.cli eval [--final]

Rules enforced in code:
  * `tune()` takes ONLY a list of dev query ids and raises if any id is not a dev query (held-out ids, unknown ids).
    It loads label rows for those ids only.
  * `evaluate_split("heldout")` refuses to run unless the frozen-weights file already exists.
  * Text queries are applied as written (confirmed chips), with no saved preferences (same path as the CLI).
  * The evaluation clock is config.FIXTURE_NOW (2026-12-21); it was not given in the label files.
"""
from __future__ import annotations

import contextlib
import json
import math
import statistics
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from . import config, fixtures
from .models import EligibilityState
from .services import gates as gate_mod
from .services import match as match_mod
from .services.embed import Embedder, get_embedder
from .services.intent import confirm, parse_intent
from .services.normalize import load_vocab
from .services.retrieve import JobIndex, query_text
from .services.search import _final_order, load_jobs

EVAL_DIR = config.REPO_ROOT / "eval"
FROZEN_PATH = EVAL_DIR / "frozen_weights.json"
RESULTS_PATH = EVAL_DIR / "results.json"
NOTES_PATH = EVAL_DIR / "notes.md"
REPORT_PATH = config.REPO_ROOT / "docs" / "EVALUATION.md"

K_NDCG, K_PREC = 10, 5
MIN_GAIN = 0.01                       # keep the defaults unless dev nDCG@10 improves by at least this
STATES = ("eligible", "needs_verification", "excluded")
ORDERINGS = ("bm25", "rrf", "final")

FIT_BLEND_GRID = [0.5, 0.6, 0.7, 0.8, 0.9]
COMPONENT_VARIANTS = {
    "default": {"required": 0.45, "preferred": 0.15, "project_alignment": 0.25, "soft_preference": 0.15},
    "required_heavy": {"required": 0.60, "preferred": 0.10, "project_alignment": 0.20, "soft_preference": 0.10},
    "even": {"required": 0.35, "preferred": 0.20, "project_alignment": 0.25, "soft_preference": 0.20},
    "no_soft": {"required": 0.50, "preferred": 0.20, "project_alignment": 0.30, "soft_preference": 0.0},
    "project_heavy": {"required": 0.35, "preferred": 0.15, "project_alignment": 0.40, "soft_preference": 0.10},
}


# ---------------------------------------------------------------- pure metric helpers
def dcg(gains: list[float], k: int) -> float:
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains[:k]))


def ndcg_at_k(gains: list[float], k: int = K_NDCG, ideal: Optional[list[float]] = None) -> float:
    """gains in ranked order. `ideal` = gains of everything that could have been ranked (default: the same list)."""
    best = dcg(sorted(ideal if ideal is not None else gains, reverse=True), k)
    return dcg(gains, k) / best if best else 0.0


def precision_at_k(gains: list[float], k: int = K_PREC, threshold: float = config.RELEVANT_THRESHOLD) -> float:
    top = gains[:k]
    return sum(g >= threshold for g in top) / len(top) if top else 0.0


def ranking_valid(eligible_count: int, relevant_count: int) -> bool:
    return eligible_count >= config.RANKING_MIN_ELIGIBLE and relevant_count >= config.RANKING_MIN_RELEVANT


def summarize(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "mean": None, "min": None, "max": None, "sd": None}
    return {"n": len(values), "mean": sum(values) / len(values), "min": min(values), "max": max(values),
            "sd": statistics.pstdev(values) if len(values) > 1 else 0.0}


def split_ids(queries: list[dict], split: str) -> list[str]:
    return [q["id"] for q in queries if q["split"] == split]


def require_dev_only(ids: Iterable[str], queries: list[dict]) -> list[str]:
    """The tuner's only guard: every id must be a known DEV query."""
    ids = list(ids)
    dev = set(split_ids(queries, "dev"))
    known = {q["id"] for q in queries}
    bad = [i for i in ids if i not in dev]
    if not ids:
        raise ValueError("tuning needs at least one dev query id")
    if bad:
        kind = "held-out" if any(i in known for i in bad) else "unknown"
        raise ValueError(f"tuning is dev-only; refusing {kind} query id(s): {bad}")
    return ids


@contextlib.contextmanager
def use_weights(fit_weight: float, components: dict):
    """Temporarily set the fit/RRF blend and the fit component weights (restored on exit)."""
    old = (config.FIT_WEIGHT, dict(config.FIT_WEIGHTS))
    config.FIT_WEIGHT, config.FIT_WEIGHTS = fit_weight, dict(components)
    try:
        yield
    finally:
        config.FIT_WEIGHT, config.FIT_WEIGHTS = old[0], old[1]


# ---------------------------------------------------------------- labels
@dataclass
class QueryLabels:
    relevance: dict[str, int]
    eligibility: dict[str, str]
    notes: dict[str, str]
    skipped_duplicates: list[str]


def load_labels(query_ids: Iterable[str], rows: Optional[list[dict]] = None, unique_ids: Optional[set] = None) -> dict[str, QueryLabels]:
    """Label rows for the given queries ONLY. Rows for jobs merged into another record (e.g. j11 into j01) are
    skipped because duplicates are counted once (labelling rules)."""
    want = set(query_ids)
    rows = rows if rows is not None else fixtures.relevance_rows()
    unique_ids = unique_ids if unique_ids is not None else {j.id for j in load_jobs()}
    out = {q: QueryLabels({}, {}, {}, []) for q in want}
    for r in rows:
        q = r["query_id"]
        if q not in want:
            continue
        if r["job_id"] not in unique_ids:
            out[q].skipped_duplicates.append(r["job_id"])
            continue
        if r["relevance"].strip() == "" or r["expected_eligibility"].strip() not in STATES:
            raise ValueError(f"blank or invalid label row {q}/{r['job_id']}")
        out[q].relevance[r["job_id"]] = int(r["relevance"])
        out[q].eligibility[r["job_id"]] = r["expected_eligibility"].strip()
        out[q].notes[r["job_id"]] = r.get("notes", "")
    return out


# ---------------------------------------------------------------- per-query preparation (weight independent)
@dataclass
class Prepared:
    q: dict
    cand: object
    gates: dict
    pools: dict
    retr: dict            # state -> Retrieval for the eligible pool only (ranking uses eligible)
    idx: object
    intent: object


def prepare(q: dict, cands: dict, jobs: list, index: JobIndex) -> Prepared:
    cand = cands[q["candidate_id"]]
    intent = confirm(parse_intent(q["text"]))              # text applied as written, no saved preferences
    gates = {g.job_id: g for g in gate_mod.run_gates(jobs, cand, intent)}
    pool = [j for j in jobs if gates[j.id].state == EligibilityState.eligible]
    retr = index.retrieve(query_text(intent, cand), [j.id for j in pool]) if pool else None
    return Prepared(q, cand, gates, {"eligible": pool}, {"eligible": retr}, match_mod.EvidenceIndex(match_mod.build_evidence(cand)), intent)


def orderings(p: Prepared) -> dict[str, list[str]]:
    pool, retr = p.pools["eligible"], p.retr["eligible"]
    if not pool:
        return {o: [] for o in ORDERINGS}
    recs = {j.id: match_mod.build_record(j, p.cand, p.idx, p.intent, p.gates[j.id], retr.rrf_norm[j.id]) for j in pool}
    return {"bm25": retr.order("bm25"), "rrf": retr.order("rrf"), "final": _final_order(recs, retr)}


# ---------------------------------------------------------------- gate metrics
def gate_metrics(preps: list[Prepared], labels: dict[str, QueryLabels], job_by_id: dict) -> dict:
    conf = {a: {b: 0 for b in STATES} for a in STATES}      # conf[label][code]
    per_query, dis = [], []
    for p in preps:
        qid, lab = p.q["id"], labels[p.q["id"]]
        ok = n = 0
        for jid, want in lab.eligibility.items():
            g = p.gates[jid]
            got = g.state.value
            conf[want][got] += 1
            n += 1
            if got == want:
                ok += 1
            else:
                dis.append({"query_id": qid, "split": p.q["split"], "job_id": jid, "job_title": job_by_id[jid].title,
                            "code": got, "label": want,
                            "kind": f"code says {got}, label says {want}",
                            "code_reasons": [r.code for r in g.reasons if r.severity in (gate_mod.EXCLUDE, gate_mod.VERIFY)],
                            "label_note": lab.notes.get(jid, "")})
        per_query.append({"query_id": qid, "split": p.q["split"], "n": n, "agree": ok, "accuracy": ok / n if n else None})
    total = sum(r["n"] for r in per_query)
    agree = sum(r["agree"] for r in per_query)
    kinds: dict[str, int] = {}
    for d in dis:
        kinds[d["kind"]] = kinds.get(d["kind"], 0) + 1
    return {"pairs": total, "agree": agree, "accuracy": agree / total if total else None,
            "confusion_label_rows_code_cols": conf, "disagreement_counts": dict(sorted(kinds.items())),
            "per_query": per_query, "disagreements": dis}


# ---------------------------------------------------------------- ranking metrics
def ranking_for_query(p: Prepared, lab: QueryLabels) -> dict:
    label_elig = [j for j, s in lab.eligibility.items() if s == "eligible"]
    relevant = [j for j in label_elig if lab.relevance[j] >= config.RELEVANT_THRESHOLD]
    sys_elig = [j.id for j in p.pools["eligible"]]
    valid = ranking_valid(len(label_elig), len(relevant))
    row = {"query_id": p.q["id"], "split": p.q["split"], "label_eligible": len(label_elig), "label_relevant": len(relevant),
           "system_eligible": len(sys_elig), "ranking_metrics_valid": valid}
    if not valid:
        row["reason_excluded"] = f"needs >= {config.RANKING_MIN_ELIGIBLE} eligible and >= {config.RANKING_MIN_RELEVANT} relevant (labels)"
        return row
    pool_gain = [float(lab.relevance.get(j, 0)) for j in sys_elig]
    for o, order in orderings(p).items():
        g = [float(lab.relevance.get(j, 0)) for j in order]
        row[o] = {"ndcg@10": ndcg_at_k(g, K_NDCG, ideal=pool_gain), "p@5": precision_at_k(g, K_PREC), "top5": order[:5]}
    return row


def aggregate_ranking(rows: list[dict]) -> dict:
    out = {}
    for split in ("dev", "heldout"):
        valid = [r for r in rows if r["split"] == split and r["ranking_metrics_valid"]]
        out[split] = {"queries": [r["query_id"] for r in valid],
                      **{o: {m: summarize([r[o][m] for r in valid]) for m in ("ndcg@10", "p@5")} for o in ORDERINGS}}
    return out


def mean_dev_ndcg_final(preps: list[Prepared], labels: dict[str, QueryLabels]) -> tuple[Optional[float], int]:
    vals = []
    for p in preps:
        r = ranking_for_query(p, labels[p.q["id"]])
        if r["ranking_metrics_valid"]:
            vals.append(r["final"]["ndcg@10"])
    return (sum(vals) / len(vals) if vals else None), len(vals)


# ---------------------------------------------------------------- evidence + fields
def evidence_metrics(jobs: list, cands: dict, rows: Optional[list[dict]] = None) -> dict:
    rows = rows if rows is not None else fixtures.evidence_rows()
    by_job = {j.id: j for j in jobs}
    vocab = load_vocab()
    cache: dict[str, EvidenceCache] = {}
    ok, dis, n = 0, [], 0
    conf: dict[str, dict[str, int]] = {}
    for r in rows:
        cand = cands[r["candidate_id"]]
        if cand.id not in cache:
            cache[cand.id] = EvidenceCache(cand, vocab)
        ec = cache[cand.id]
        job = by_job.get(r["job_id"])
        want, req = r["expected_state"].strip(), r["requirement"].strip()
        n += 1
        if job is None:
            got, how = "job_not_found", ""
        else:
            rm = ec.match(job, req)
            got, how = (rm.state.value, rm.matched_via or "") if rm else ("requirement_not_found", "")
        conf.setdefault(want, {}).setdefault(got, 0)
        conf[want][got] += 1
        if got == want:
            ok += 1
        else:
            dis.append({"job_id": r["job_id"], "requirement": req, "code": got, "label": want,
                        "label_evidence": r.get("evidence_quote_or_bullet_id", ""), "code_matched_via": how})
    return {"rows": n, "agree": ok, "accuracy": ok / n if n else None, "confusion_label_rows_code_cols": conf,
            "disagreements": dis}


class EvidenceCache:
    def __init__(self, cand, vocab):
        self.cand, self.vocab = cand, vocab
        self.idx = match_mod.EvidenceIndex(match_mod.build_evidence(cand))
        self.missing = {match_mod.canon(s, vocab) for s in cand.confirmed_missing_skills}
        self._by_job: dict[str, list] = {}

    def match(self, job, req):
        if job.id not in self._by_job:
            self._by_job[job.id] = match_mod.requirements(job, self.idx, self.missing, self.vocab)
        for m in self._by_job[job.id]:
            if m.requirement_id == req:
                return m
        for m in self._by_job[job.id]:
            if req in m.group_members:
                return m
        return None


FIELDS = ["type", "location", "work_mode", "remote_region", "pay_status", "pay_min", "pay_max", "currency",
          "period", "required_skills", "required_skill_groups", "preferred_skills", "eligible_grad_years",
          "required_degree_levels", "start_window", "duration_months", "expires_at", "published_at",
          "verification_status", "contradictions"]


def _val(job, f):
    v = getattr(job, f)
    if f == "required_skill_groups":
        return sorted(sorted(g.skills) for g in v)
    if f in ("required_skills", "preferred_skills"):
        return sorted(v)
    return v.value if hasattr(v, "value") else v


def _exp(exp: dict, f):
    v = exp.get(f, [] if f == "contradictions" else None)
    if f == "required_skill_groups":
        return sorted(sorted(g["skills"]) for g in v)
    if f in ("required_skills", "preferred_skills"):
        return sorted(v)
    return v


def field_metrics(jobs: list, expected: Optional[dict] = None) -> dict:
    expected = expected if expected is not None else fixtures.load_expected_fields()
    per, dis = {}, []
    for f in FIELDS:
        ok = n = 0
        for j in jobs:
            if j.id not in expected:
                continue
            n += 1
            got, want = _val(j, f), _exp(expected[j.id], f)
            if got == want:
                ok += 1
            else:
                dis.append({"job_id": j.id, "field": f, "code": got, "label": want})
        per[f] = {"n": n, "agree": ok, "accuracy": ok / n if n else None}
    tot = sum(v["n"] for v in per.values())
    return {"per_field": per, "overall": sum(v["agree"] for v in per.values()) / tot if tot else None,
            "disagreements": dis}


# ---------------------------------------------------------------- tuning (dev only)
def config_grid() -> list[tuple[str, float, dict]]:
    return [(name, w, comps) for name, comps in COMPONENT_VARIANTS.items() for w in FIT_BLEND_GRID]


def tune(dev_query_ids: list[str], embedder: Optional[Embedder] = None, out: Path = FROZEN_PATH,
         queries: Optional[list[dict]] = None, labels: Optional[dict] = None, jobs: Optional[list] = None,
         cands: Optional[dict] = None) -> dict:
    """Dev-only grid search. The ONLY input that selects data is `dev_query_ids`; held-out ids raise."""
    queries = queries if queries is not None else fixtures.load_queries()
    ids = require_dev_only(dev_query_ids, queries)
    jobs = jobs if jobs is not None else load_jobs()
    cands = cands if cands is not None else {c.id: c for c in fixtures.load_candidates()}
    labels = labels if labels is not None else load_labels(ids)
    emb = embedder or get_embedder()
    index = JobIndex(jobs, emb)
    preps = [prepare(q, cands, jobs, index) for q in queries if q["id"] in ids]
    grid = []
    for name, w, comps in config_grid():
        with use_weights(w, comps):
            m, n = mean_dev_ndcg_final(preps, labels)
        grid.append({"components": name, "fit_weight": w, "mean_dev_ndcg@10": m, "ranking_valid_queries": n})
    base = next(g for g in grid if g["components"] == "default" and g["fit_weight"] == config.FIT_WEIGHT)
    scored = [g for g in grid if g["mean_dev_ndcg@10"] is not None]
    best = max(scored, key=lambda g: (round(g["mean_dev_ndcg@10"], 9), g is base)) if scored else base
    gain = (best["mean_dev_ndcg@10"] - base["mean_dev_ndcg@10"]) if scored and base["mean_dev_ndcg@10"] is not None else 0.0
    keep = gain < MIN_GAIN
    chosen = base if keep else best
    rec = {"fit_weight": chosen["fit_weight"], "component_weights": COMPONENT_VARIANTS[chosen["components"]],
           "component_variant": chosen["components"], "differs_from_defaults": not (chosen is base),
           "defaults": {"fit_weight": config.FIT_WEIGHT, "component_weights": COMPONENT_VARIANTS["default"]},
           "best_grid_point": best, "gain_of_best_over_defaults": gain, "min_gain_required": MIN_GAIN,
           "decision": (f"kept defaults: best grid point gains {gain:.4f} < {MIN_GAIN}" if keep
                        else f"switched to {chosen['components']} / fit_weight {chosen['fit_weight']}: gain {gain:.4f}"),
           "dev_query_ids": ids, "selected_by": "mean nDCG@10 of the final ordering over ranking-valid dev queries",
           "grid": grid, "embedder": emb.describe()}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rec, indent=2) + "\n", encoding="utf-8")
    return rec


def load_frozen(path: Optional[Path] = None) -> dict:
    path = path or FROZEN_PATH
    if not path.exists():
        raise FileNotFoundError("frozen weights not found: run the dev tuning first (held-out is never evaluated before it)")
    return json.loads(path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- orchestration
def evaluate_split(split: str, preps: list[Prepared], labels: dict, frozen: dict) -> dict:
    """Rank one split twice: with the original defaults and with the frozen weights."""
    if split == "heldout":
        load_frozen()                      # raises unless the dev tuning already wrote its result
    out = {}
    for name, fw, comps in (("defaults", config.FIT_WEIGHT, COMPONENT_VARIANTS["default"]),
                            ("frozen", frozen["fit_weight"], frozen["component_weights"])):
        with use_weights(fw, comps):
            rows = [ranking_for_query(p, labels[p.q["id"]]) for p in preps if p.q["split"] == split]
        out[name] = {"fit_weight": fw, "component_weights": comps, "per_query": rows,
                     "aggregate": aggregate_ranking(rows)[split]}
    return out


def run(final: bool = False, out: Optional[Path] = None, frozen_out: Path = FROZEN_PATH, heldout: bool = True) -> dict:
    emb = get_embedder("real") if final else get_embedder()
    desc = emb.describe()
    queries = fixtures.load_queries()
    jobs = load_jobs()
    cands = {c.id: c for c in fixtures.load_candidates()}
    job_by_id = {j.id: j for j in jobs}
    dev_ids, held_ids = split_ids(queries, "dev"), split_ids(queries, "heldout")
    index = JobIndex(jobs, emb)
    preps = [prepare(q, cands, jobs, index) for q in queries]
    # 1. dev-only tuning; the frozen file is written BEFORE any held-out ranking is computed
    frozen = tune(dev_ids, embedder=emb, out=frozen_out, queries=queries, jobs=jobs, cands=cands)
    labels = load_labels([q["id"] for q in queries])
    dev = evaluate_split("dev", preps, labels, frozen)
    held = evaluate_split("heldout", preps, labels, frozen) if (heldout and frozen_out.exists()) else None
    gates = gate_metrics(preps, labels, job_by_id)
    results = {
        "setup": {"evaluation_date": config.FIXTURE_NOW[:10], "date_source": "config.FIXTURE_NOW (no date given in the label files)",
                  "embedder": desc, "final_run": final, "unique_jobs": len(jobs), "queries": len(queries),
                  "label_rows_used": sum(len(v.eligibility) for v in labels.values()),
                  "skipped_duplicate_rows": {q: v.skipped_duplicates for q, v in labels.items() if v.skipped_duplicates},
                  "dev_queries": dev_ids, "heldout_queries": held_ids,
                  "query_candidates": {q["id"]: q["candidate_id"] for q in queries},
                  "query_text_applied": "as written, constraints confirmed, no saved preferences",
                  "ranking_k": {"ndcg": K_NDCG, "precision": K_PREC, "relevant_threshold": config.RELEVANT_THRESHOLD}},
        "frozen_weights": frozen,
        "gate": gates,
        "ranking": {"dev": dev, "heldout": held},
        "evidence": evidence_metrics(jobs, cands),
        "fields": field_metrics(jobs),
    }
    path = out or (RESULTS_PATH if desc["is_real"] else EVAL_DIR / "results_fallback.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=2, default=str) + "\n", encoding="utf-8")
    results["_path"] = str(path)
    return results


# ---------------------------------------------------------------- report
def _f(x, d=3):
    return "n/a" if x is None else f"{x:.{d}f}"


def _table(head: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "|".join("---" for _ in head) + "|"]
    lines += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(lines)


def _rows_text(s: dict) -> str:
    skipped = s["skipped_duplicate_rows"]
    ids = sorted({j for v in skipped.values() for j in v})
    n = sum(len(v) for v in skipped.values())
    if not skipped:
        return str(s["label_rows_used"])
    who = ", ".join(ids)
    each = "every query" if len(skipped) == s["queries"] and all(len(v) == len(ids) for v in skipped.values()) else f"{len(skipped)} queries"
    return f"{s['label_rows_used']} ({n} rows for {who}, a merged duplicate of j01, are skipped in {each})" if ids == ["j11"] else \
        f"{s['label_rows_used']} ({n} rows for merged duplicates {who} are skipped in {each})"


def render_report(res: dict, notes: str = "") -> str:
    s, fr, g = res["setup"], res["frozen_weights"], res["gate"]
    e = s["embedder"]
    o = []
    o.append("# MatchLab evaluation (M15)\n")
    o.append("Generated by `python -m app.cli eval --final` from `eval/results.json`. Labels follow `docs/labelling_rules.md`; "
             "gate metrics use the label file, never system output. Numbers below are copied from the results file by code.\n")
    o.append("## Setup\n")
    o.append(_table(["item", "value"], [
        ["evaluation date", f"{s['evaluation_date']} (the repo's fixed fixture date; the label files give none)"],
        ["embedder", f"{e['name']} (model {e.get('model_id')}, dim {e.get('dim')}, real={e['is_real']})"],
        ["unique jobs", s["unique_jobs"]], ["queries", s["queries"]],
        ["label rows compared", _rows_text(s)],
        ["dev queries", ", ".join(s["dev_queries"])], ["held-out queries", ", ".join(s["heldout_queries"])],
        ["query text", s["query_text_applied"]],
        ["ranking metrics", f"nDCG@{K_NDCG} (gain = relevance 0-3), Precision@{K_PREC} (relevant = relevance >= {s['ranking_k']['relevant_threshold']}); "
                            f"only queries with >= {config.RANKING_MIN_ELIGIBLE} label-eligible jobs and >= {config.RANKING_MIN_RELEVANT} relevant"],
    ]))
    o.append("\nThe label file has 540 rows (10 queries x 54 jobs; 53 unique jobs once the duplicate is merged). "
             "The ranked pool is the set of jobs the code calls eligible; the ideal ranking for nDCG is that same pool, "
             "so a relevant job wrongly excluded by a gate shows up in the gate table, not here.\n")
    o.append("## Gate decisions (all 10 queries)\n")
    o.append(f"Agreement: {g['agree']} of {g['pairs']} pairs = {_f(g['accuracy'])}.\n")
    cm = g["confusion_label_rows_code_cols"]
    o.append(_table(["label \\ code"] + list(STATES), [[a] + [cm[a][b] for b in STATES] for a in STATES]))
    o.append("\n" + _table(["query", "split", "pairs", "agree", "accuracy"],
                           [[r["query_id"], r["split"], r["n"], r["agree"], _f(r["accuracy"])] for r in g["per_query"]]))
    o.append("\nDisagreement types: " + (", ".join(f"{k}: {v}" for k, v in g["disagreement_counts"].items()) or "none") + "\n")
    o.append("## Ranking metrics\n")
    for part in ("dev", "heldout"):
        block = res["ranking"][part]
        if not block:
            continue
        for cfg in ("defaults", "frozen"):
            b = block[cfg]
            o.append(f"### {part} / {cfg} weights (fit_weight {b['fit_weight']}, components {b['component_weights']})\n")
            rows = []
            for r in b["per_query"]:
                if r["ranking_metrics_valid"]:
                    rows.append([r["query_id"], r["label_eligible"], r["label_relevant"]] +
                                [f"{_f(r[x]['ndcg@10'])} / {_f(r[x]['p@5'], 2)}" for x in ORDERINGS])
                else:
                    rows.append([r["query_id"], r["label_eligible"], r["label_relevant"], "not valid", "not valid", "not valid"])
            o.append(_table(["query", "label-eligible", "relevant", "bm25 nDCG@10 / P@5", "rrf", "final"], rows))
            agg = b["aggregate"]
            o.append("\n" + _table(["ordering", "n queries", "mean nDCG@10", "min", "max", "sd", "mean P@5"],
                                   [[x, agg[x]["ndcg@10"]["n"], _f(agg[x]["ndcg@10"]["mean"]), _f(agg[x]["ndcg@10"]["min"]),
                                     _f(agg[x]["ndcg@10"]["max"]), _f(agg[x]["ndcg@10"]["sd"]), _f(agg[x]["p@5"]["mean"], 2)]
                                    for x in ORDERINGS]) + "\n")
    o.append("Differences between orderings may be noise: the means are over a handful of queries and about 540 labelled pairs. "
             "Nothing here is a claim of uplift.\n")
    o.append("## Weight tuning (dev queries only)\n")
    o.append(f"Decision: {fr['decision']}. Dev queries used: {', '.join(fr['dev_query_ids'])}. Frozen weights are in `eval/frozen_weights.json` "
             f"and were written before the held-out ranking was computed. Differ from defaults: {fr['differs_from_defaults']}.\n")
    o.append(_table(["components", "fit_weight", "mean dev nDCG@10", "valid queries"],
                    [[x["components"], x["fit_weight"], _f(x["mean_dev_ndcg@10"], 4), x["ranking_valid_queries"]] for x in fr["grid"]]))
    ev = res["evidence"]
    o.append(f"\n## Evidence states (redacted_real, {ev['rows']} rows)\n")
    o.append(f"Agreement: {ev['agree']} of {ev['rows']} = {_f(ev['accuracy'])}.\n")
    states = sorted({k for v in ev["confusion_label_rows_code_cols"].values() for k in v} | set(ev["confusion_label_rows_code_cols"]))
    o.append(_table(["label \\ code"] + states, [[a] + [ev["confusion_label_rows_code_cols"].get(a, {}).get(b, 0) for b in states]
                                                  for a in sorted(ev["confusion_label_rows_code_cols"])]))
    o.append("\n" + _table(["job", "requirement", "code", "label", "label evidence", "code matched via"],
                           [[d["job_id"], d["requirement"], d["code"], d["label"], d["label_evidence"], d["code_matched_via"]]
                            for d in ev["disagreements"]]) + "\n")
    fm = res["fields"]
    o.append("## Field extraction\n")
    o.append(f"Overall field agreement: {_f(fm['overall'])}.\n")
    o.append(_table(["field", "jobs", "agree", "accuracy"], [[k, v["n"], v["agree"], _f(v["accuracy"])] for k, v in fm["per_field"].items()]))
    o.append("\n" + (_table(["job", "field", "code", "label"], [[d["job_id"], d["field"], d["code"], d["label"]] for d in fm["disagreements"]])
                     if fm["disagreements"] else "No field disagreements.") + "\n")
    o.append("## Every gate disagreement\n")
    o.append(_table(["query", "split", "job", "title", "code", "label", "code reasons", "label note"],
                    [[d["query_id"], d["split"], d["job_id"], d["job_title"][:40], d["code"], d["label"],
                      ", ".join(d["code_reasons"]), d["label_note"]] for d in g["disagreements"]]) + "\n")
    if notes:
        o.append(notes.strip() + "\n")
    o.append("## Known limits\n")
    o.append("- The answer key for p02 and p07 was corrected after the code was written.\n"
             "- The key was written from posting text, so a match is a consistency check, not an independent test.\n"
             "- Three tests were changed because their assumptions were wrong.\n"
             "- The real-embedder test is skipped unless `MATCHLAB_TEST_REAL=1`.\n"
             "- 10 queries, 3 candidates, 53 unique jobs: spreads are wide; no uplift, hire-probability or market-wide claim is made.\n")
    return "\n".join(o)


def write_report(res: dict, path: Path = REPORT_PATH, notes_path: Path = NOTES_PATH) -> Path:
    notes = notes_path.read_text(encoding="utf-8") if notes_path.exists() else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_report(res, notes), encoding="utf-8")
    return path
