# Progress

| Phase | Scope | Status |
|---|---|---|
| 0 | Setup, schemas, fixtures, blank label files | Built; real data imported; nothing committed (user commits) |
| 1 | M2 + M1 | Not started |
| 2 | M3 + M4 + bare Discover | Not started |
| 3 | M5 + M6 | Not started |
| 4 | M8 + M11 | Not started |
| 5 | Remaining 4 screens | Not started |
| 6 | M15 + docs | Not started |

## Phase 0 state
- 40 jobs: 22 public (official_jobs_v2.json, retrieved 2026-12-21, 16 open + 6 closed/expired) + 18 synthetic edge cases. Fixture clock is 2026-12-21.
- Candidates: synth_a, synth_b, redacted_real (from data/private/resume.pdf, git-ignored).
- Label files are BLANK and must stay unfilled by the build.
- `pytest -q`: 31 passed.

## Open items
- Labels supplied externally (400 relevance rows, 54 evidence rows). Needed before Phase 2 tuning.
- redacted_real gaps: see the list given to the user (availability not stated, skills not user-accepted, etc.).
- Many public excerpts name no skills, so many public jobs will be "Insufficient information"; this may leave few queries ranking-valid. Check with `labels --check` once labels exist.
