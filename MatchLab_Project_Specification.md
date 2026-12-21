# MatchLab — Project specification and implementation blueprint
**Author:** Namya Jain | **Purpose:** TryElip SDE internship product-audit prototype | **Timebox:** 2–3 days

## 1. Scope and objective
Build an independent, runnable prototype that demonstrates how to turn a candidate's natural-language job search into trustworthy, evidence-backed recommendations, with reproducible evaluation. Do not integrate with TryElip's account, copy its proprietary UI, submit applications, or claim to have modified its backend. The scope is exactly M1, M2, M3, M4, M5, M6, M8, M11, M15. No additional modules.

Audit motivations: a paid-only query should not silently return unknown compensation; compensation may be buried in unstructured perks; skill aliases may be inconsistently handled; fit labels need supporting evidence and consistent records; expired listings should not be treated as active; official posting links should take precedence when identified; resume changes should be reviewable and non-destructive. The profile-refresh problem is a user-reported issue to test, not a confirmed universal defect.

Success: a reproducible demo with a sample candidate (redacted resume), 20–40 varied job records, clear provenance, a versioned pipeline, and regression tests. Real-world market-wide coverage and hiring outcome prediction are not claims of this prototype.

## 2. Selected modules

| ID | Implementation | Acceptance criteria |
|---|---|---|
| M1 | Parse free text using structured JSON schema; user-confirmed hard constraints vs soft preferences. Rule-based fallback and editable intent. | Paid-only excludes unknown/unpaid from eligible feed; minimum stipend handles currency and period; remote restrictions, job type and availability checked explicitly. Unknown data is not invented. |
| M2 | Convert raw descriptions into canonical fields with provenance: role, company, type, location, remote region, compensation range/currency/period, requirements, eligibility, link, dates. Normalize aliases such as ML/machine learning, React.js/React. | Compensation in perks is extracted; contradictory sources flagged; unavailable fields remain unknown; duplicate records merged conservatively. |
| M3 | BM25 lexical retrieval + sentence embeddings + reciprocal rank fusion, followed by transparent evidence-based reranking. Apply hard gates before ranking. | Search returns relevant eligible roles; pagination over unique records; each stage is testable; lexical baseline comparison under same gates. |
| M4 | Match each requirement against resume/profile evidence; four states: supported, partial, missing, unknown. Show evidence snippets, provenance, strengths, gaps, fit-label rationale. | No unsupported skills treated as proven; scores reproducible; explanations match stored score components. No probability-of-hire claims. |
| M5 | Canonical, versioned match record, reused by all screens. Profile save increments version and triggers recomputation for current intent. | Change profile skills, observe same query reranked without retyping; Discover and detail agree; old records are marked stale; no outdated asynchronous response displayed. |
| M6 | Record source verification status and checked time; detect expiry, deleted/closed postings; prefer identified official posting over aggregators. | Closed roles excluded from active feed; unknown availability labeled; official link used only for confirmed same role. Fixtures demonstrate edge cases; optional live checks of permitted public links. |
| M8 | Aggregate required and preferred skill gaps across unique eligible/relevant target jobs; show denominator and supporting roles; distinguish missing from unknown. | Skill-gap list reflects selected target set; profile updates cause recomputation; no unsupported market-wide or applicant-comparison claims. |
| M11 | Immutable original resume; evidence-backed patches referencing original bullet IDs; accept/reject and copy/export accepted changes; optional simple DOCX patch if time. | Original hash unchanged; only accepted patches affect export; reject fabricated years, skills, achievements or numbers; original PDF remains downloadable. No claim of arbitrary PDF layout-preserving editing. |
| M15 | Test corpus, labelled queries and expected evidence; baseline vs proposed pipeline; automated regression and metrics dashboard. | Reproducible command produces report; distinguish controlled fixtures from public records and observed results; failures visible; no invented improvements. |

## 3. User-facing screens (one app, six views)
1. **Discover** — natural-language search, editable extracted intent, hard/soft constraint chips, sorted job cards, fit badge, compensation, freshness, source status, exclusion summary, pagination.
2. **Profile** — upload a PDF or plain text; review extracted structured profile; confirm evidence and edit skills; demonstrate automatic profile-revision refresh.
3. **Job Intelligence** — consolidated detail view with requirement matrix, evidence excerpts, weighted score breakdown, official apply link, freshness timestamp, constraints and reasons. No actual application submission.
4. **Skill Intelligence** — target-set selector, gap frequencies, required vs preferred counts, evidence-linked jobs and grounded learning targets.
5. **Resume Tailoring** — original resume preview, per-bullet before/after diff, accept/reject, evidence citation, accepted change export.
6. **Evaluation Lab** — run/import regression report; count constraints violated, freshness errors, ranking metrics, failed scenarios and sample size. Show baseline and enhanced results side by side, including regressions.

Use a distinct visual identity: clean recruiter-neutral workspace, compact job cards, restrained status colors, responsive layout. Avoid reproducing TryElip's UI. Keep navigation simple; do not build a chat platform or recruiter portal.

## 4. Architecture
Frontend: React + TypeScript + Vite + Tailwind (no login required for local demo).
Backend: Python FastAPI, Pydantic, SQLite, PyMuPDF.
Retrieval: rank-bm25, sentence-transformers (small local pretrained embedding model), NumPy cosine similarity, curated aliases/RapidFuzz where useful.
Optional structured LLM extraction and tailoring: Gemini API (environment key; provider interface; deterministic fixture/rules fallback). Validate every model output with Pydantic and evidence checks. Use temperature near zero when supported. No secrets committed.
Freshness: HTTPX + BeautifulSoup for permitted public sources. Network timeouts and bounded concurrency; explicit fixtures for cases requiring inaccessible pages. Avoid scraping login-protected sites and bypassing anti-bot mechanisms.
Tests: pytest; deterministic fixtures independent of LLM availability; optional live integration tests. Evaluation JSON generated by command, not hard-coded. One SQLite database and in-process service layer; no queue, microservices, auth, vector database or distributed cache needed.

Data flow:
- Raw postings -> normalizer -> jobs and field provenance -> dedup/freshness check -> searchable index.
- Resume -> parser -> candidate profile + evidence spans -> candidate revision.
- User request -> intent schema -> validation/confirmation -> hard constraint filter -> hybrid candidate generation -> evidence matcher -> rank -> persisted MatchRecord -> UI.
- Candidate revision change -> invalidate old result -> recompute for active intent -> publish new revision.
- Target job set + evidence matches -> skill gaps.
- Selected job + immutable resume + evidence -> validated proposed patches -> human acceptance -> export.
- Fixtures + labelled expectations -> baseline and enhanced pipeline -> evaluation report.

## 5. Data contracts
- Candidate(id, revision, skills, education, experience, projects, availability, location, resume_id).
- Evidence(id, candidate_id, revision, section, text, page, start/end or stable bullet_id, skill_tags, accepted_by_user).
- Job(id, revision, source_url, official_url?, title, company, description, type, location, remote_region, pay_status, pay_min?, pay_max?, currency?, period?, required_skills[], preferred_skills[], other_requirements[], published_at?, expires_at?, verification_status, checked_at?, provenance).
- Intent(id, query, hard_constraints, soft_preferences, canonical_hash). Constraint keys include role/type, geography and remote eligibility, compensation and availability.
- RequirementMatch(requirement_id, category, state, evidence_ids[], explanation).
- MatchRecord(candidate_id, candidate_revision, job_id, job_revision, intent_hash, matcher_version, component_scores, score, fit_label, eligibility_state, exclusion_reasons[], requirement_matches[], computed_at). Unique key: candidate revision + job revision + intent hash + matcher version (with IDs).
- ResumePatch(id, resume_id, original_bullet_id, original_text, proposed_text, supporting_evidence_ids[], validation_state, decision).
- EvalCase(id, fixture_type, query, candidate, expected_eligible_ids, relevance_labels, expected_fields, expected_requirement_states).

Store raw source excerpts and original field provenance. Keep unsupported details unknown, including salary estimates and unspecified remote countries.

## 6. Matching policy and algorithm
Hard constraints are independent of score. For paid-only: eligible requires evidence that role is paid; amount unknown is acceptable only if no minimum was requested. For a minimum stipend, compare compatible currency and periods; a range entirely below threshold fails, one entirely above passes, and a straddling range is uncertain. Never infer currency conversion, net pay or weekly hours. Unknown mandatory constraints go in a separate needs-verification group, not the eligible feed. Clearly expired/closed postings excluded; unknown freshness labeled separately. Never silently relax requirements.

1. Retrieve lexical BM25 scores and semantic cosine scores over normalized titles, skills and description; build query representation from intent and candidate interests.
2. Fuse ranks via RRF: sum of 1/(60 + rank) for each retrieval list; use a fixed documented candidate-pool size.
3. Run evidence matcher for the union; deduplicate before ranking. Normalize exact aliases; semantic similarity proposes evidence, does not by itself prove competence.
4. Example weighted fit heuristic: 45% required skills, 15% preferred skills, 25% project/experience alignment, 15% verified soft preference alignment. Partial evidence can receive half credit; missing/unknown lack credit but display distinct status. Omit nonapplicable components and renormalize active weights; report unknown coverage. Use retrieval fusion as tie-breaker or small documented rank signal. Freeze weights before held-out testing.
5. Example fit thresholds: Strong >= 80, Good >= 60, Fair >= 40, lower = Limited. Clearly state these are prototype heuristics; inspect ambiguous cases rather than presenting them as ground truth.
6. Each explanation is derived from stored structured components, not an independent LLM-generated verdict. Requirement evidence must point to a real resume/profile excerpt; user-entered skills identify their source.
7. On profile or job revision change, compute new match records, return only matching current revisions; old responses ignored by client. Persist intent so user need not retype.

## 7. Freshness and resume boundaries
Freshness: track verified active, verified closed, expired, unknown, check error. HTTP 200 alone does not prove active. Only call active when content provides affirmative evidence of a matching listing (or a curated verified fixture); 404/410 or explicit closure mark source unavailable/closed as appropriate, not always global vacancy closure if official source differs. Use expiration data and check timestamps with a configurable TTL (e.g., 24h). Manually seed official URLs when verified to correspond to same company, role and posting; never guess careers URLs as exact application links.

Resume: preserve original file bytes/hash. Parse pages/sections into stable bullet IDs. Show proposed edits alongside source text; require confirmation. Use only supplied evidence. Validate unsupported skills, numbers, employer names, dates and achievements; flag ambiguous changes for review. Export accepted bullets or revised plain text/Markdown, original PDF unchanged. Optional DOCX support only on a controlled input template if the core tests pass. Arbitrary PDF font/layout preservation is out of scope; say so explicitly in demo.

## 8. API surface
- POST /profiles/upload — extract resume and profile
- GET /profiles/{id} — profile + version
- PATCH /profiles/{id} — update with revision checks, refresh trigger
- POST /intent — parse and validate search
- POST /search — candidate + intent, ranked match records, exclusion counts
- GET /matches/{id} — canonical match detail
- POST /jobs/{id}/verify — bounded verification, new revision if changed
- GET /profiles/{id}/gaps?intent_id=... — aggregate gaps
- POST /tailor — candidate/job/resume IDs, proposed patches
- PATCH /patches/{id} — record accept/reject
- GET /resumes/{id}/export — accepted changes
- GET /evaluation/latest — generated test report

## 9. Evaluation Lab (build alongside the engine)
Data: aim for 15–25 permitted public-source records with source/date + 15–20 synthetic edge cases. If time is tight, use 20–30 total labelled records. Mark synthetic clearly. Create 3–5 redacted/synthetic candidates, 10–15 representative queries and 20–30 regression scenarios. Split development/held-out cases before tuning. Do not ingest other users' private applications.

Compare two distinct baselines:
- Raw title/keyword matching without gates vs full system for constraint/freshness errors (end-to-end comparison).
- BM25 alone vs hybrid/evidence ranking with identical normalization and eligibility gates (ranking-only comparison).
Neither is the actual TryElip backend.

Metrics: constraint violation rate; unknown mandatory constraint leakage; normalized field accuracy; source/freshness fixture accuracy; Precision@5, Recall@5, NDCG@5 using labelled relevance; evidence support correctness against human-labelled excerpts; consistency across views; profile-refresh latency measured locally; regression pass count; unchanged-original hash check. Report dataset size and actual outputs, no claimed uplift until measured. Zero violations on finite fixtures is a test target, not a guarantee.

Required regression examples:
- stipend in perks; undisclosed pay; unpaid; unknown currency; range overlaps minimum
- location mismatch; remote geography unknown; internship vs full-time
- alias ML/machine learning; React.js/React; relevant project phrasing; skills missing vs unverified
- duplicate; explicit deadline; listing closed; HTTP 200 but closure text; check error; matching official source
- same job displays same fit; profile update recalculates; stale response ignored
- gap denominator counts unique jobs; required vs preferred separated
- tailoring keeps original hash; reject unsupported number/skill; rejected patch excluded from export

## 10. Repository structure
    matchlab/
      frontend/src/{pages,components,api,types}/
      backend/app/{main,schemas,db,models,config}.py
      backend/app/services/{intent,normalize,retrieve,match,freshness,gaps,tailor,refresh}.py
      data/{raw,fixtures,labels}/
      tests/{test_intent,test_normalize,test_retrieve,test_match,test_refresh,test_freshness,test_gaps,test_tailor}.py
      evaluation/{run_eval.py,results.json}
      README.md
      .env.example
      .gitignore

Keep demo data versioned. Redact any personal contact details from the public repo and demo fixtures. Store uploaded real resumes locally, not in Git.

## 11. Execution plan (23–28 focused hours)
### Before coding (1–2h)
Set up GitHub repository. Prepare one redacted resume as candidate, two synthetic candidate profiles, a CSV/JSON schema for jobs, public posting samples and synthetic edge cases. Label several queries manually (e.g., paid AI internship, remote within India, Python + ML, January availability). Prepare screenshots and evidence from your existing audit separately; distinguish observed bugs from hypotheses.

### Day 1 (8–10h): core engine
1. Initialize FastAPI/SQLite, schemas, fixtures, pytest and empty frontend routes.
2. Implement M2 normalization and M1 intent parsing/gates together. Test unknowns explicitly.
3. Implement M3 BM25 and embedding/RRF retrieval.
4. Implement M4 requirement matrix, evidence citations and weighted fit.
5. Implement M5 canonical record and profile refresh. Test via API before polishing UI.
6. Checkpoint: one search with known constraints returns ranked jobs and reproducible evidence; profile edit updates results without a new query.

### Day 2 (8–10h): product experience
1. Build Discover, Profile and Job Intelligence screens on real API responses.
2. Implement M6 source verification service and fixtures, with bounded public checks if possible.
3. Implement M8 target-set skill aggregation, then render Skill Intelligence screen.
4. Implement M11 patch service and side-by-side resume UI. Retain original bytes and validate accepted edits.
5. Start M15 tests during every step; ensure deterministic offline fallback. Checkpoint: complete end-to-end demo using seeded data.

### Day 3 (5–6h): evaluation and delivery
1. Run held-out tests and baseline comparisons. Generate real results.
2. Render Evaluation Lab from report; fix highest-priority failures and edge cases.
3. Document trade-offs, commands, architecture and evidence; verify fresh clone startup.
4. Record Loom, publish repo, optionally deploy if setup is straightforward. Do not spend hours debugging deployment if local demo works.

Two-day fallback: 20–30 fixtures, one main candidate, rules-first intent extractor, local small pretrained embeddings, fixture-first freshness, original PDF + accepted text patches only, basic dashboard and pytest. Keep all modules; cut optional features/polish and deployment, not regression tests.

## 12. Deliverables and demo
- GitHub repo with README, runnable instructions, architecture diagram, fixtures, tests, evaluation report, screenshots.
- Local or live working demo with clearly described scope; use no proprietary interface replication.
- Loom (5–7 minutes): observed audit evidence (1 min), explain trust/ranking approach (45s), search and constraints (1 min), evidence and refresh (1 min), freshness + gaps + tailoring (1–1.5 min), evaluation and trade-offs (1 min).
- Short founder message with Loom and GitHub links; candid statement of demo dataset, what is live vs fixture-based, limitations and next production work.

## 13. Definition of done
Every selected module demonstrated once without manual DB edits; core regression suite runs from README command; actual evaluation metrics saved; explanations trace to evidence; no real applications submitted; original resume unmodified; unknown data visible; project opens from clean setup. A small, reliable implementation is preferable to a broad unfinished clone.
