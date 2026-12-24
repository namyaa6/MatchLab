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
- `app/tune.py` was replaced by `app/evaluation.py` in Phase 6a (see below).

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
- M11 `services/tailor.py`: `validate_edit` is the gate for every edit (rule-based suggestion or typed by the user; no language model is used). Refusal reasons: `skill_confirmed_missing`, `skill_unknown`, `certification_only`, `skills_list_only`, `skill_not_linked_to_context`, `invented_number`, `unsupported_new_content`, `reorder_changes_content`, `stale_original`. Suggestion kinds: add an evidenced skill (same `parent_id` only, and only if the entry names it outside the bullets, one bullet per skill), alias -> canonical wording, reorder bullets, optional LLM rewrite (NullProvider by default). (Phase 4's `/tailor`, `/patches` and `/patches/{id}/decision` endpoints were removed with the old Tailor page; see "Single tailoring flow" below.)
- UI (Phase 4 only): a bullet-level Tailor page. Removed; see "Single tailoring flow".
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

## Phase 5 state (frontend completion and restyle)
- **Intent chips.** `POST /intent` returns the unconfirmed parse; Discover shows each constraint as an editable chip (suggested / confirmed / preference) with a plain-language effect line. `/search` takes `intent: {hard_constraints, soft_preferences}`; only `confirmed_by_user` hard chips become gates (`intent.build_intent`), the rest come back as `suggested_not_applied` and change nothing. Invalid edits give a 422 with a plain message. Text-only `/search` (CLI, eval) keeps the old "apply as written" behaviour. A profile-save recompute reuses the stored effective intent, so confirmed chips survive.
- **Job detail.** `GET /matches/{id}` now also returns `gate` (per-constraint met / needs check / not met with reasons) and `weights`. The detail view shows fit label and reason, score breakdown, requirement matrix, constraints, freshness and source. "Apply on official site" appears only for a confirmed link on a verified-open role; MatchLab never applies.
- **Profile screen.** PDF upload, link to the stored original with its SHA-256 and unchanged check, accept/reject skills (with Accept all / Reject all), availability, batched "Apply changes" with 409 handling.
- **Results** are grouped Matches / Needs a check / Ruled out (`excluded` list with reasons in the search response).
- **Plain language.** Every gate/freshness code maps to a sentence in `frontend/src/lib/reasons.ts` (a backend test fails if a new code has no sentence). `explain()` puts each fact on its own line. Revision numbers appear only under Advanced.
- **Style.** Tokens are CSS variables defined once in `index.css`; Newsreader + Inter via @fontsource (no external requests); contrast of the token pairs is asserted in `src/lib/contrast.test.ts`.
- **Tests.** pytest 337 passed, 1 skipped; vitest 57 passed; `npm run build` OK. Frontend tests cover pure logic (chips, reasons, casing, job/fit text, contrast, draft, diff); there is no DOM/jsdom test of components.
- **Not done / limits.** No browser check was possible here: layout at mobile width and keyboard focus are covered by CSS (wrapping flex/grid, global focus ring), not by a rendered test. Contrast was checked for token pairs only. Final evaluation and docs polish remain for Phase 6.

## Phase 5a state (polish and saved search preferences)
- **Discover:** headline "Find internships that actually *fit*"; smooth-scroll to "What we understood" after reading a search, and to "Your results" (with keyboard focus on its heading) after Find roles; both jump without animation under `prefers-reduced-motion` (`lib/scroll.ts`). Above the results: an "Applied filters" line (confirmed chips), "15 matches, 8 need a check, 30 ruled out" with jump links, and "Filters changed. Find roles to update." when chips change after a search.
- **Profile names** (display only, `lib/profileNames.ts`): redacted_real = "My resume (redacted)", synth_a = "Sample: AI/ML student", synth_b = "Sample: Full-stack student", anything else "Uploaded resume" (numbered if several). Selects are wider and the labels shorter.
- **Copy:** cards say "N of M required requirements backed by your evidence", adding "K not evidenced yet" only when K > 0 (the backend explanation no longer prints "0% ..."); detail view drops the duplicate "Fit label" line; Skill gaps shows one plain line per skill; casing list extended (CSS, HTML, MongoDB, REST API, Linux, Spark, Express; the others already existed).
- **Saved search preferences ("Your search" on Profile):** table `search_prefs`, endpoints `GET /preferences/options`, `GET|PUT /profiles/{id}/preferences`, `POST /intent` takes the optional `candidate_id`. Saving never creates a profile revision. They arrive on Discover as unconfirmed chips marked "From your profile"; text in the search box wins when it sets the same kind of chip. Roles and categories are ranking words only (`data/role_categories.json`). New gate keys: `types` (job type list), `company` (size/funding/business model/customers), `open_only`. Company values come from `data/fixtures/company_attributes.json` (template generated by `scripts/make_company_attributes_template.py`, all values null); unknown company = "Needs a check", never excluded; file missing = card hidden with a note and no company chip. Availability quick picks fill the existing availability month inside the batched "Apply changes".
- **Regression:** with nothing saved, `/intent` and `/search` are identical to before (`tests/test_prefs.py`); the evaluation, CLI and `search.py` paths do not import preferences (also tested).
- **Choices to review:** (1) Job type offers Internship / Full-time / Contract only: the job schema has no part-time or freelance. (2) Availability is stored as a month (YYYY-MM), so the "exact date" box is an exact month; "3+ months" fills the month 4 months out. (3) A text-set chip of the same kind replaces the preference chip, including role words. (4) Customers filter "B2B" or "B2C" also accepts a company marked "Both". (5) Hybrid and on-site both turn into city options; with no city entered no location chip is made.
- **Tests:** pytest 352 passed, 1 skipped; vitest 77 passed; build OK. No browser check was possible.

## Discover keeps saved preferences current
- "Update results" (and Find roles) first re-reads the saved preferences, then syncs only the chips marked "From your profile": new ones are added, changed ones updated in place, removed ones dropped (`lib/syncChips.ts`). Unchanged chips, and every chip from the search text or edited by the user, keep their state. Search text still wins over a saved preference of the same kind. A profile chip the user removes stays removed until the saved value changes.
- Profile chips now arrive Confirmed (the user chose them on the Profile page); text chips stay Suggested. Either can be unconfirmed or removed. Editing a profile chip turns it into the user's own chip. "Read my search" re-parses the text and keeps profile chip state. Returning to the Discover tab re-reads the preferences. "Applied filters" is built from the chips on screen.
- Known edge: if the user removes a text chip whose kind a saved preference also sets, the preference chip is not added until the next "Read my search" (the server decides text-wins from the search sentence).

## Phase 5b state (full-resume tailoring, export)
- **Skill casing:** `data/aliases.json` now has a `display` map (PyTorch, FastAPI, ...) for all 112 skills; `GET /skills/display` serves it and the frontend uses it (stored values stay lowercase). Tailor suggestion text, rationales and match explanations are generated with the proper casing.
- **Stipend slider:** it is a real filter (it sets the minimum-stipend chip that arrives Confirmed on Discover, INR per month; other currencies/periods go to "Needs a check"). Only the yearly figure is display text, and the wording now says so. The slider uses the accent colour.
- **Build tailored resume** (Job detail): `services/draft.py` builds a draft with the same sections and order as the candidate's resume (technical skills, education, experience, projects, certifications; learned from the layout of the private resume, no personal text copied), orders projects, bullets and skills by relevance, and applies only validator-approved rewordings. `validate()` checks every text on save and export: bullets against the original bullet (`tailor.validate_edit`), new bullets and free text for unsupported skills and invented numbers, headings/dates for invented details, the skills line against accepted/evidenced skills. Certification-only, skills-list-only, unknown, missing and other-project skills are refused with a plain message.
- **Storage:** tables `resume_drafts` (one per profile and job) and `resume_headers` (the typed contact header) in the local database only; saving creates no profile revision and never touches the original PDF.
- **Editor:** page-shaped inline editor with edited/added markers, reset per section and whole draft, add/remove/reorder bullets, items and sections, page estimate (soft warning past 1 page, hard past 2), Save draft with saved/unsaved state. Export (PDF via reportlab, Word via python-docx) is enabled once saved; files go to `data/private/exports/` (git-ignored, `MATCHLAB_EXPORTS_DIR` overrides) and download in the browser; names are sanitised to letters, digits, spaces and . _ -.
- **Tests:** pytest 379 passed, 1 skipped; vitest 102 passed; build OK.
- **Files created under data/private/:** none by the tests or the build (tests write exports to temp folders). `data/private/exports/` is created only when you export from the app.
- **Found, not changed:** `MatchLab_Project_Specification.md` contains the author's name (the repo scan test skips that one file; your call whether to keep it in git).

## Single tailoring flow (old Tailor page removed)
- Flow: Job detail > Build tailored resume > edit > Save draft > Export PDF or Word. Menu: Discover, Skill gaps, Profile. The old Tailor address (`/tailor`, `#tailor`) lands on Discover.
- **Removed:** `pages/Tailor.tsx`, `DiffView.tsx`, `diff.ts` and its test; client calls `tailor`, `listPatches`, `manualPatch`, `decide`, `getJobs` and `RefusedError`; types `Patch`, `TailorResponse`, `DecisionResponse`; backend `POST /profiles/{id}/tailor`, `GET|POST /profiles/{id}/patches`, `POST /patches/{id}/decision`; `refresh` patch storage and accept/reject (`create_suggestions`, `create_manual_patch`, `decide_patch`, `list_patches`, `get_patch`); `tailor.make_manual_patch`, `applies`, `apply_patch`, `Refused`; the `patches` table (old databases keep an unused table); tests that only covered the page (patch API tests, accept/reject, stale-patch, accepted-edit recompute).
- **Kept:** `tailor.validate_edit`, `validate_reorder`, `suggest` and `refusal_for_skill` (used by the builder), `services/draft.py`/`export.py`, display names, `PATCH /profiles/{id}` with revisions and 409 handling (accepting or undoing skills on Profile), `prune_records`, `/jobs` and `/jobs/{id}/verify`. All validator tests in `tests/test_tailor.py` stay.
- **Editor:** every field (name, contact lines, section titles, headings, date lines, bullets) is an auto-growing box, so long lines wrap instead of being cut off. PDF and Word wrap the same text; a test checks long education, date and heading lines appear in full in both.
- **Refusal wording:** skills use their proper casing when known (Tableau), otherwise the text as the user typed it (Kubernetes / kubernetes).
- **Tests:** pytest 375 passed, 1 skipped; vitest 102 passed; build OK.

## Open items
- Phase 2 needs nothing from labels except for tuning (dev labels). Label CSVs were not opened in this phase.
- Real freshness checks, official-link rules: Phase 3.


## Phase 6a: M15 evaluation (done, awaiting your confirmation)
- `backend/app/evaluation.py`, `python -m app.cli eval [--final]` (run from `backend/`). `--final` requires the real sentence-transformers model; results go to `eval/results.json`, tuned weights to `eval/frozen_weights.json`, report to `docs/EVALUATION.md` (tables generated from the results; hand-written reading in `eval/notes.md`).
- Evaluation date 2026-12-21 (`config.FIXTURE_NOW`; none was given in the label files). Embedder: all-MiniLM-L6-v2 (real).
- Tuning takes only dev query ids and raises on any held-out/unknown id; held-out ranking refuses to run without the frozen file. Tests: `tests/test_evaluation.py` (tiny made-up inputs; label files not read).
- Results: gates 530/530 agree (j11 rows skipped as a merged duplicate); evidence 69/79; fields 100%. Dev tuning picked required_heavy / fit_weight 0.5 (+0.0129 dev nDCG@10, 5 queries); held-out final ordering is lower with those weights than with the defaults. `config.py` was NOT changed: your call.

## Phase 6b: README, clean-setup check, demo script (done)
- README rewritten; `docs/DEMO.md` added; `data/labels/README_labelling.md` row counts corrected (docs only); EVALUATION.md header rows fixed in the generator and regenerated from `eval/results.json` (evaluation not re-run).
- Clean-setup check in a temp copy (tracked + untracked-not-ignored files): fresh venv, pytest 380 passed / 3 skipped (the two private-resume tests and the real-embedder test), vitest 102, build OK, /health and /search OK.
- `.gitignore` gained `*.tsbuildinfo` and `.ruff_cache/`.
