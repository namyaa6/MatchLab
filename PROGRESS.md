# Progress

| Phase | Scope | Status |
|---|---|---|
| 0 | Setup, schemas, fixtures, label files | Done |
| 1 | M2 normalization + M1 intent and gates | Done |
| 2 | M3 search + M4 evidence matching + bare Discover | Built; awaiting review (user commits) |
| 3 | M5 + M6 | Not started |
| 4 | M8 + M11 | Not started |
| 5 | Remaining 4 screens | Not started |
| 6 | M15 + docs | Not started |

## Phase 1 state
- 54 raw postings (22 public + 32 synthetic) -> 53 unique jobs (j11 merged into j01). `pytest -q`: 129 passed.
- Normalizer matches `data/labels/expected_fields.json` on every checked field for all 53 jobs (expected fields are authored from the posting text; `other_requirements` free text is not scored).
- Schema additions: `Job.required_skill_groups` (structured any-of), `required_degree_levels`, `duplicate_ids`, `contradictions`; `Candidate.degree_level`.
- `verification_status` is derived by a minimal fixture-driven rule in normalize.py so gates can exclude closed/expired jobs. The real freshness service (TTL, official-link rules, live checks) is still Phase 3.

## Rule conflicts / gaps to resolve (docs/labelling_rules.md vs plan/spec)
- C1 (RESOLVED by user): `config.UNSTATED_START_POLICY = "needs_verification"`. It applies only to queries about the job's start date ("starting January"). "Available from January" never blocks: an unstated job start stays eligible. One test per case, plus a monkeypatched `allow` test.
- C2 (under-specified): "stipend at least N is compared only in INR per month". A stated pay in another currency/period (e.g. USD/hour) or no currency (j05) is treated as needs-verification (`pay_not_comparable`, `currency_unknown`), never converted and never excluded.
- C3 (addition): "remote region excludes India => excluded" is applied even when the query has no region (candidate-country gate). Not in spec/plan; implemented as stated in the rules.
- C4 (schema): spec contract has `required_skills[]` only; any-of groups needed `required_skill_groups[]`. Phase 2 must count a group as one requirement (few-requirements cap, coverage).

## Phase 2 state
- M3: BM25 (rank-bm25) + sentence-transformers (all-MiniLM-L6-v2) + RRF (k=60, pool 50). Gates run first; ranks are computed inside the gated pool. Three orderings: `bm25`, `rrf`, `final` (0.7*fit + 0.3*rrf_norm). Pagination over unique ids.
- M4: states supported / partial / missing / unknown with evidence snippets. `data/related_skills.json` is used for partial only. Each any-of group is one requirement.
- Bare Discover page in `frontend/` (Vite + React + TS + Tailwind v4); `npm run build` passes.
- `pytest -q`: all pass (real-embedder test skipped unless `MATCHLAB_TEST_REAL=1`). Tests use the hashing fallback embedder; the demo CLI ran with the real model.
- `app/tune.py` (dev-only weight grid) is built and tested on synthetic rows but NOT run: it needs the dev labels, and the label CSVs were not opened. Weight stays at the 0.7 default until it is run.

## Hardcoded in Phase 2
- BM25 document = title x2 + skills + description; query = intent text + role terms + candidate's accepted skills.
- RRF pool size 50; min-max rrf_norm within the gated pool.
- Fit weights required .45 / preferred .15 / project_alignment .25 / soft_preference .15 (renormalised over active components); partial credit 0.5.
- project_alignment = share of required requirements with evidence in a project or experience entry; soft_preference = job-side term presence.
- A user-confirmed missing skill wins over any evidence. Group state = best member.
- Evidence = skills list (accepted only), entry titles, "Skills used" lines and bullets. Certifications and education are not evidence.
- Matching is lexical via `data/aliases.json`, so unknown is common (e.g. machine learning is unknown for redacted_real).
- `computed_at` uses the fixture clock. `/search` is stateless. Intent chips are read-only. `resume.py` / PDF parsing is deferred to Phase 3.

## Open items
- Phase 2 needs nothing from labels except for tuning (dev labels). Label CSVs were not opened in this phase.
- Real freshness checks, official-link rules: Phase 3.
