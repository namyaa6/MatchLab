# Progress

| Phase | Scope | Status |
|---|---|---|
| 0 | Setup, schemas, fixtures, label files | Done |
| 1 | M2 normalization + M1 intent and gates | Done |
| 2 | M3 search + M4 evidence matching + bare Discover | Done (plus matcher fixes below) |
| 3 | M5 records/refresh + M6 freshness + resume.py | Done |
| 4 | M8 skill gaps + M11 tailoring | Built; awaiting review (user commits) |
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
- C5 (user instruction vs plan A2.3): certifications now count as supported evidence. The plan says only project/experience mentions (or accepted listed skills). A certification name shows completion of a course, not applied use, so it is excluded from project_alignment.
- C6 (new): the plan says a skill may be added to a bullet when evidence shares its parent_id; a project's title or "Skills used" line counts as that evidence (it is the same project). A stricter reading (bullet text only) would block most suggestions for resumes that list tools separately.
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

## Matcher fixes after Phase 2 (user request)
- Stemming on both sides for evidence tagging only (`normalize.stem`, `Vocab.find_stemmed`): fine-tuned/fine-tuning, evaluated/evaluation. Job-side normalization is unchanged. Case-sensitive single-letter skills (c, r, go) are never stemmed; no "ion" rule.
- `related_skills.json` v2: `machine learning` is partial via scikit-learn, lightgbm, pytorch, tensorflow, keras or the evidence pattern `supervised model training` (trained ... regressor/classifier). Explicit mention stays supported.
- `redacted_real`: added machine learning, nlp, llm (`source: user`, accepted). Certification names are evidence (section `certifications`, shown as the snippet). They never count toward project_alignment and have no `parent_id`, so tailoring cannot use them.

## Phase 3 state
- M5: `services/refresh.py`. One stored MatchRecord per (candidate, candidate revision, job, job revision, intent hash, matcher version); `GET /matches/{id}` returns the stored record every screen uses. `PATCH /profiles/{id}` needs `expected_revision` (409 otherwise), bumps the revision only if something changed, marks older records stale, recomputes the candidate's current search and reports `refresh_ms`. `POST /search` is persisted and echoes `request_id` and `candidate_revision`; a client showing an older revision gets 409. Frontend `ResponseGuard` (vitest) drops outdated responses.
- M6: `services/freshness.py`, fixture-driven, no network. Five statuses; TTL `config.FRESHNESS_TTL_HOURS` (24, env `MATCHLAB_FRESHNESS_TTL_HOURS`): a check older than the TTL no longer proves active (-> unknown, `check_stale`); recorded closure and expiry stay. `official_url` becomes `apply_url` only when the official page names the same title and company (or the record is a user-verified public posting that is its own official page). `POST /jobs/{id}/verify` creates a new job revision when freshness changed.
- `services/resume.py`: PyMuPDF parsing (sections, entries, bullets, skills_used, dates, grad year), contact lines dropped, parsed skills come back unaccepted. Original stored byte-for-byte with SHA-256; `verify_original` re-hashes the stored bytes (and optionally the file on disk). `POST /profiles/upload` (raw PDF body), `GET /resumes/{id}/original`, `GET /resumes/{id}/verify`. CLI: `python -m app.cli resume`, `python -m app.cli freshness [--now ISO --ttl H]`.
- `pytest -q`: 247 passed, 1 skipped (real-embedder test). `npm run build` and `npx vitest run` (5 tests) pass.

## Hardcoded in Phase 3
- Freshness precedence: closed > expired > check_error > active > unknown. Expiry date beats a failed fetch.
- Active needs affirmative text AND the posting title on the page. Stale closed/expired stay; stale active -> unknown.
- Aggregator closure does not close a job whose confirmed official page is open (no aggregator fixtures exist, tested on a modified copy).
- Only page results and needs-verification hits are stored as records, not every eligible job.
- Records go stale on: profile revision up, job revision up, matcher version change.
- Resume parser is layout-heuristic (size/bold/indent; one column). Uploads create a NEW candidate `upload_<sha8>`; `redacted_real.json` stays the hand-checked fixture.
- Evidence rows keep only the current candidate revision (old revisions live inside stale records).

## Phase 4 state
- Fixes first: remote-region phrasings ("remote India", "remote in India", "India remote", "remote within India") all give region India (`intent._remote_region`, regions from aliases.json; "remote in Pune" invents no region). A remote job with no stated region is `remote_region_unknown` -> needs-verification. UI: readable chips ("Location: remote (India)"), "Remote (India)" on cards, "N% of requirements unchecked", graduation year shown only when the job states one, "I don't have this..." only on hover/focus.
- M8 `services/gaps.py`, `GET /profiles/{id}/gaps?intent_id=` (default: current search's intent). Target set = unique ELIGIBLE jobs (denominator returned and repeated on each gap). Lists: `missing_confirmed` (user-confirmed only), `unknown` (no evidence; explicitly not a claim the user lacks it), `partial`. Every gap lists its supporting required / preferred roles. An any-of group is one item. `scope` states it is not market-wide and not an applicant comparison. `PATCH /profiles/{id}` and accepted edits return recomputed `gaps`.
- M11 `services/tailor.py`: `validate_edit` is the gate for every edit (rule-based, LLM-proposed or typed). Refusal reasons: `skill_confirmed_missing`, `skill_unknown`, `certification_only`, `skills_list_only`, `skill_not_linked_to_context`, `invented_number`, `unsupported_new_content`, `reorder_changes_content`, `stale_original`. Suggestion kinds: add an evidenced skill (same `parent_id` only, and only if the entry names it outside the bullets, one bullet per skill), alias -> canonical wording, reorder bullets, optional LLM rewrite (NullProvider by default). Endpoints: `POST /profiles/{id}/tailor`, `GET|POST /profiles/{id}/patches`, `POST /patches/{id}/decision`. Accept re-validates against the current profile, creates a NEW revision, recomputes search and gaps; the original PDF bytes and hash are untouched (tested).
- UI: tabs Discover / Skill gaps / Tailor resume; word diff, evidence list, accept / reject per suggestion, "try your own wording" box that shows the refusal reason.
- Tests: `pytest -q` and `npm run build` + `npx vitest run` (13 tests).

## Hardcoded in Phase 4
- Added-skill wording is fixed: "<bullet>, using <skill>." (surface form copied from the resume's own evidence text). The user must check the work really used it; the card says so.
- Only skills in the job's required / group / preferred lists are proposed. At most 2 per bullet, a skill once per entry, and only when no bullet of that entry already names it.
- Alias rewording only replaces a surface form with the canonical name in aliases.json when the job asks for that skill.
- New words allowed in an edit: the filler list (using, and, with, in, the, a, an, of, for, by, via, on, to, as, plus), validated skills and canonical names of skills the bullet already names. Anything else, and any new number, is refused.
- Gaps are not stored: they are computed from the current revision, intent and matcher version (deterministic).
- Reorder ranks bullets by the count of job skills they name (stable).

## Fix pass after Phase 4
- Profile panel edits a draft; one "Apply changes" sends ONE patch (`components/draft.ts`, tested). Confirmed-missing skills have a visible "Undo". Revision and stale-record count moved under "Advanced"; the Tailor page no longer shows revision numbers.
- A skill that is unticked (listed but not accepted) yet shown supported by a project/role carries `RequirementMatch.still_supported_by`; the card says "Still shown as supported by <project>. Use 'I don't have this' to exclude it."
- Saving a new revision deletes match records older than the previous revision (`refresh.prune_records`); the previous revision stays, flagged stale.
- Tailoring diff tokenises punctuation separately: "2." -> "2, using pytorch." highlights only ", using pytorch" and strikes nothing.
- Candidate dropdown shows the name once.
- `tests/test_e2e_smoke.py` starts the real app (uvicorn subprocess, temp DB) and walks every endpoint the frontend calls, plus a drift check that every path in `client.ts` is a real route.
- Local DB: `redacted_real` rows (profile revisions, records, search, patches) were deleted from `backend/matchlab.db`; it reseeds from the fixture (revision 1, no confirmed-missing skills). Backup of the previous DB: `%TEMP%\matchlab.db.bak`.

## Open items
- Phase 2 needs nothing from labels except for tuning (dev labels). Label CSVs were not opened in this phase.
- Real freshness checks, official-link rules: Phase 3.
