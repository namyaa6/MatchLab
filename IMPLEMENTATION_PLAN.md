# MatchLab — Phase-wise implementation plan (rev 2)

## Context
`d:\Projects2025\MatchLab` holds only `MatchLab_Project_Specification.md` (empty git repo, no commits). The spec defines a 9-module prototype (M1–M6, M8, M11, M15) that turns a natural-language job search into evidence-backed, reproducible recommendations. This plan sequences it in 7 phases, applies the user's clarifications and rev-2 decisions, flags spec problems, and estimates hours. Nothing is built until approved. Repo root = this folder.

## A. Decisions applied

### A1. Original four clarifications
1. **Grad year.** `Candidate.grad_year: int|None`; `Job.eligible_grad_years: list[int]` (empty = not stated). Job states years and candidate's year not in them → excluded (`grad_year_mismatch`). Job states none → eligible, UI shows "Grad year: not stated". **Job states years and candidate has none → needs-verification** (reason `candidate_grad_year_missing`).
2. **Unknown vs missing.** States: supported / partial / unknown / missing. **missing** only when the user confirmed lacking the skill (`Candidate.confirmed_missing_skills`). No evidence → **unknown**. Unknown and missing both earn 0 credit; score reports `unknown_coverage`; M8 counts them separately.
3. **Insufficient information.** No extractable required skills → label "Insufficient information", `score = null`; eligible, listed after scored jobs, excluded from fit/ranking metrics and counted separately.
4. **Eligible counts.** Every `/search` response and eval row carries `eligible_count`, `needs_verification_count`, `excluded_by_reason`. A query is `ranking_metrics_valid` only if `eligible_count >= 10` and `relevant_count >= 1` (config). Others get gate metrics only.

### A2. Rev-2 decisions
1. **Final order reflects the query.** `final_score = 0.7*fit + 0.3*rrf_norm`, with `fit` on a 0–1 scale (thresholds 0.8/0.6/0.4) and `rrf_norm` = RRF score min-max normalized within the eligible pool for that query; if all RRF scores in the pool are equal, or the pool has one job, `rrf_norm = 1`. Weights tuned on **dev queries only** (small grid, default 0.7/0.3), then frozen in `config.py` + recorded in `evaluation/frozen_weights.json` before any held-out run. **`fit_label` is computed from evidence-only `fit` and never sees RRF.** Insufficient-information jobs sort after all scored jobs.
2. **Three orderings** compared under identical gates and normalization: (O1) BM25 only, (O2) hybrid RRF, (O3) hybrid + evidence = final_score. Plus the separate end-to-end comparison "raw keyword, no gates" vs full system for constraint/freshness errors.
3. **Supported vs partial.** A skill (alias-normalized) explicitly mentioned in a project or experience entry = **supported** (full credit). **Partial** (half credit) only when the requirement is not mentioned but a *related* skill from the documented list `data/related_skills.json` is evidenced; the list is versioned and cited in the explanation. A skill present only in the Skills list: supported only if the user accepted it (`accepted_by_user`), badge "self-declared"; otherwise unknown. (Needs your confirmation, see G.)
4. **Few-requirements cap.** A job with fewer than 3 required skills has `fit` capped at 0.79 (79/100) *before* both labelling and ranking, so it can never be Strong; the "limited requirement info" flag is kept. No separate tie rule.
5. Candidate lacks grad year but job states years → needs-verification (see A1).
6. **No invented public postings.** `fixture_type = "public"` is accepted by the loader only if `source_url`, `retrieved_date` and `verified_by_user: true` are all present. Everything I author is `synthetic` and marked so in the UI/report. I will not fabricate or "paraphrase from memory" real postings; you add public ones via a template file. Report states actual public/synthetic counts.
7. **Relevance, eligibility and expected-evidence labels are supplied externally**, before tuning, via simple CSVs (Phase 0). The build never fills them. Scope kept small: **10 queries**; `relevance_to_fill.csv` has `relevance` (0–3) and `expected_eligibility` (eligible / needs_verification / excluded) per query×job; **gate metrics use the label file's `expected_eligibility`, never the system's own output**. `expected_evidence_to_fill.csv` covers **~10 jobs for the redacted_real candidate only**. Dev/held-out split is fixed in `data/labels/queries.json` before any labels are seen. Tuning refuses to run if any dev row is blank.
8. **Embedder recorded.** Report stores `embedder.name`, model id, version, dim. `run_eval --final` aborts unless the real sentence-transformers model loaded; the deterministic fallback is for tests/dev only and is labelled "fallback" in any report it produces.
9. **Tailoring evidence rule.** A patch may add skill S to bullet B only if there is Evidence tagged S whose `parent_id` (project/role) equals B's parent. Otherwise rejected `skill_not_linked_to_context`. (Adds `Evidence.parent_id`.)
10. **Early demo.** A bare Discover page (frontend scaffold + one page) lands at the end of Phase 2, backed by a stateless `POST /search`; Phase 3 upgrades it to persisted records.

## B. Contradictions / gaps in the spec (decisions)

| # | Issue | Resolution |
|---|---|---|
| 1 | Unknown-mandatory policy: pay unknown → needs-verification; job grad year unstated → eligible. | Two gate classes: user-stated intent constraints (unknown → needs-verification) vs candidate-eligibility gates (unstated job year → eligible + label; missing candidate year with stated job years → needs-verification). |
| 2 | M1 needs availability check but `Job` lacks start/duration. | Add `Job.start_window`, `Job.duration_months`. |
| 3 | `MatchRecord` has no `id` but `GET /matches/{id}`. | Add `id` (hash of unique key). |
| 4 | Missing endpoints: original PDF download, confirm-missing-skill, job list. | Add `GET /resumes/{id}/original`; confirmation via PATCH /profiles; `GET /jobs`; eval run is CLI only. |
| 5 | Dedup in M2 and again in §6 step 3. | Dedup once at ingest; rank time asserts uniqueness. |
| 6 | Fusion as "tie-breaker or small signal" was ambiguous. | Resolved by A2.1: fixed 0.3 weight, tuned on dev, frozen. |
| 7 | "Project/experience alignment" 25% was undefined. | Fraction of required skills with supported evidence in a project/experience entry (A2.3); deterministic, no embeddings in the score. |
| 8 | Unknown freshness: feed or needs-verification? | Stays in feed with "unverified" badge; closed/expired excluded. |
| 9 | "Stale response ignored" is client logic, tests are pytest-only. | Server echoes `candidate_revision` + `request_id`; one Vitest test for the guard. |
| 10 | M15 "alongside engine" but scheduled last. | Label templates in Phase 0, tests + labels every phase; Phase 6 builds runner/report/UI only. |
| 11 | Resume parsing/bullet IDs unowned. | `services/resume.py` in Phase 2 (shared with M11). |
| 12 | 23–28h timebox is optimistic. | 38–52h estimated, excluding your labelling time (§E). |
| 13 | Public postings as fixtures: copyright/ToS and fabrication risk. | A2.6: only user-verified real records, short excerpts + URL + date. |
| 14 | ~4 held-out queries. | Allowed, but report states tiny n; no uplift claims. |
| 15 | Few-requirements jobs inflate fit. | Cap fit at 0.79 before label and rank (A2.4); flagged in UI. |
| 16 | Hybrid + evidence now depends on tuned weight, risk of dev overfit. | Frozen before held-out; held-out results reported even if worse. |

## C. Over-engineering trimmed
- **Gemini**: `LLMProvider` interface + `NullProvider` only; optional adapter last, untested live. App never needs a key.
- **sentence-transformers**: needs torch + a one-time model download. `Embedder` interface; deterministic fallback for unit tests/dev; **final eval must use the real model** (A2.8). README documents the install.
- **RapidFuzz** dropped (alias table). **Live HTTP freshness**: fixtures first, one thin httpx checker behind a flag with mock test. **DOCX, deployment** cut.
- **Rule-based tailoring** is limited to templated, evidence-linked edits; the validator is the real deliverable.
- Added files `services/{gates,resume,embed}.py` (approved).

## D. Phases

### Phase 0 — Setup, schemas, fixtures, labelling files (2–3.5h)
**Files:** `backend/requirements.txt`, `pytest.ini`, `.gitignore`, `.env.example`, `README.md` stub, `backend/app/{main,config,db,schemas,models}.py` (all clarification fields, `Evidence.parent_id`, `fixture_type`, `verified_by_user`), `data/fixtures/jobs_synthetic.json` (~40 records, all `synthetic`, authored to cover every §9 regression case and ≥6 queries with ≥10 eligible), `data/fixtures/public_template.json` (blank template for your real postings: url, retrieved_date, excerpt, verified_by_user), `data/fixtures/candidates/{redacted_real,synth_a,synth_b}.json`, `data/fixtures/resumes/`, `data/related_skills.json`, `data/labels/{queries.json,split.json,relevance_to_fill.csv,expected_evidence_to_fill.csv,README_labelling.md}`, `tests/conftest.py`, `tests/test_schemas.py` (smoke).
**Label files (blank, filled externally):** `relevance_to_fill.csv` columns `query_id,job_id,relevance(0-3),expected_eligibility,notes` pre-listed for 10 queries × all jobs (no system scores shown); `expected_evidence_to_fill.csv` columns `candidate_id,job_id,requirement,expected_state,evidence_quote_or_bullet_id` pre-listed for ~10 jobs, redacted_real only. Split: 6 dev / 4 held-out queries. README_labelling explains the 0–3 scale in 5 lines.
**Acceptance:** fixtures validate; loader rejects `public` without url/date/verified flag; init idempotent; `/health` works without env vars; no real contact info.
**Checkpoint:**
```
cd backend && python -m venv .venv && .venv\Scripts\activate && pip install -r requirements.txt
pytest -q
uvicorn app.main:app --port 8000     # curl localhost:8000/health
python -m app.cli labels --check     # lists blank label rows (expected: all blank now)
```

### Phase 1 — M2 normalization + M1 intent/gates (5–7h)
**Files:** `services/normalize.py`, `data/aliases.json`, `services/intent.py`, `services/gates.py` (incl. grad-year rules A1), `services/llm.py` (interface + NullProvider), `app/ingest.py`, `POST /intent`, `tests/{test_normalize,test_intent,test_gates}.py`.
**Acceptance:** perks pay extracted; unknown never invented; paid-only excludes unknown/unpaid; straddling/unknown currency/period → needs-verification; aliases; conservative dedup; grad-year: mismatch excluded, job unstated eligible "not stated", candidate missing year + job states years → needs-verification.
**Tests:** one per §9 regression bullet for pay/location/type/alias/duplicate + the three grad-year cases; field accuracy vs `expected_fields`.
**Checkpoint:**
```
pytest tests/test_normalize.py tests/test_intent.py tests/test_gates.py -q
python -m app.ingest ../data/fixtures/jobs_synthetic.json
python -m app.cli gate --query "paid AI internship remote India" --candidate synth_a
```

### Phase 2 — M3 + M4 + bare Discover (8–11h)
**Prerequisite:** your dev relevance labels filled (needed only for the tuning step; engine work proceeds without them).
**Files:** `services/resume.py`, `services/embed.py`, `services/retrieve.py` (BM25, cosine, RRF k=60, fixed pool, pagination over unique ids, `rrf_norm`), `services/match.py` (supported/partial/unknown/missing per A2.3, related-skills list, weighted fit, `unknown_coverage`, <3-requirements cap and tie rule, `final_score = 0.7*fit+0.3*rrf_norm`, label from fit only, explanations from stored components, `matcher_version`), `app/tune.py` (dev-only grid, writes `evaluation/frozen_weights.json`, refuses on blank dev labels or if held-out touched), stateless `POST /search` + `GET /candidates`, `tests/{test_retrieve,test_match}.py`; `frontend/` Vite+React+TS+Tailwind scaffold with **one page**: `Discover` (query box, candidate picker, intent chips, job cards with fit label, evidence snippets, eligible/needs-verification/excluded counts).
**Acceptance:** gates precede ranking; O1/O2/O3 orderings each callable; explicit project/experience mention = supported; partial only via documented list; skill only in Skills list handled per A2.3; fit label unaffected by RRF; <3-requirements job has fit capped at 0.79 (never Strong); rrf_norm=1 when pool is degenerate; insufficient-info sorts last; deterministic; Discover renders real API results with no Gemini key.
**Tests:** RRF toy math; normalization; no duplicate ids across pages; supported vs partial vs unknown vs missing; cap + tie rule; label invariant under changed RRF weight; determinism; tune refuses on blank labels.
**Checkpoint:**
```
pytest tests/test_retrieve.py tests/test_match.py -q
python -m app.cli search --query "Python ML internship" --candidate synth_a --top 5 --explain --orderings
python -m app.tune --split dev          # only after dev labels are supplied
cd ../frontend && npm install && npm run dev   # open Discover, run a query, see ranked cards
```

### Phase 3 — M5 canonical records/refresh + M6 freshness (6–8h)
Unchanged from rev 1 except: `POST /search` becomes persisted (MatchRecord with 4-part unique key + `id`), Discover reads it, results include `eligible_count`, `candidate_revision`, `request_id`. Files: `db.py`, `services/{refresh,freshness}.py`, endpoints `/profiles/upload`, `/profiles/{id}` (GET/PATCH with 409 on stale revision, `confirmed_missing_skills`), `/search`, `/matches/{id}`, `/jobs/{id}/verify`, `/jobs`; tests `test_refresh`, `test_freshness`.
**Acceptance / tests / checkpoint:** as rev 1 (same fit across views, profile PATCH reranks without retyping, stale marked, HTTP 200 ≠ active, official link rules, refresh latency printed via `scripts/demo_refresh.ps1`).

### Phase 4 — M8 gaps + M11 tailoring (5–6h)
Unchanged except tailoring rule A2.9: validator rejects adding skill S to bullet B unless Evidence tagged S shares B's `parent_id`; also rejects invented numbers/employers/dates. Tests add: same-project skill allowed, different-project skill rejected, rejected patch not exported, hash unchanged. Checkpoint as rev 1.

### Phase 5 — Frontend: remaining four screens (6–8h)
Discover already exists (Phase 2); build Profile, Job Intelligence, Skill Intelligence, Resume Tailoring; polish Discover (needs-verification group, "not stated" grad year, Insufficient information, limited-requirement flag, pagination). API client with revision/request_id guard + Vitest. Checkpoint: `npm run build && npx vitest run`, then manual walkthrough.

### Phase 6 — M15 evaluation + docs (6–8h)
**Files:** `evaluation/run_eval.py`, `evaluation/results.json` (generated), `GET /evaluation/latest`, `EvaluationLab.tsx`, `README.md`, optional Gemini adapter, `tests/test_eval.py`.
**Report contents:** fixture counts by type (public/synthetic), per-query `eligible_count`/`relevant_count`/`ranking_metrics_valid`, **three orderings O1/O2/O3** side by side (P@5, R@5, NDCG@5 on valid queries only), end-to-end no-gates baseline vs full system (constraint violations, unknown leakage, freshness accuracy), evidence-correctness vs the label file, view consistency, refresh latency, regression count, hash check, dev vs held-out separately, frozen weights, **embedder name/version/real-vs-fallback**, failed scenarios.
**Acceptance:** `python -m evaluation.run_eval --final` fails if real embedder unavailable; no hard-coded numbers; regressions visible; clean-clone works.
**Checkpoint:**
```
pytest -q
python -m evaluation.run_eval --final
```

## E. Hour estimates (my work only; your labelling time excluded, expect ~2–4h)
| Phase | Hours |
|---|---|
| 0 | 2–3.5 |
| 1 | 5–7 |
| 2 (incl. bare Discover) | 8–11 |
| 3 | 6–8 |
| 4 | 5–6 |
| 5 | 6–8 |
| 6 | 6–8 |
| **Total** | **38–52** (spec: 23–28) |
Cut list for ~30h: one candidate fewer, skip Vitest, minimal Evaluation Lab, drop Gemini adapter. Never cut regression tests or the held-out freeze.

## F. Verification
Per-phase checkpoints above; end state: `pytest -q` green, `python -m evaluation.run_eval --final` regenerates results with the real embedder, UI walkthrough works with no `GEMINI_API_KEY`.

## G. Confirmed
Skills-section-only skills: supported only if accepted ("self-declared"), else unknown. Weight tuning: small dev-only grid around 0.7/0.3; keep default if labels too sparse. Threshold 10, ~40 jobs, extra files/endpoints approved. Plan approved; build Phase 0 only, then stop and show checkpoint; no commits until confirmed.
