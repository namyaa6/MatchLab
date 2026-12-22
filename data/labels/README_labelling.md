# Label files (format)

The build does not fill these files. They are completed externally before any tuning, without looking at system output. Check progress with `cd backend && python -m app.cli labels --check`.

Jobs are listed in `jobs_for_labelling.md` (p01-p22 public, j* synthetic). Queries are in `queries.json` (6 dev, 4 held-out).

## `relevance_to_fill.csv` (540 rows = 10 queries x 54 jobs; j11 is a merged duplicate of j01, so 53 unique jobs are compared)
**relevance**: how well the job matches the query intent, ignoring whether the candidate may apply.
`0` unrelated, `1` weak, `2` good, `3` ideal.

**expected_eligibility**: for that query's candidate, after the query's hard constraints and the candidate's grad year / location / availability:
- `eligible`: clearly passes every hard constraint
- `needs_verification`: a mandatory fact is unknown (unknown pay, unknown currency/period, straddling pay range, unknown remote region, candidate has no availability or grad year but the job states one)
- `excluded`: clearly fails (unpaid when paid-only, wrong location, grad-year mismatch, degree-level requirement not met such as MBA / Master's / PhD for a bachelor's student, closed/expired, wrong type)

Rules: unstated job grad year = `eligible`. No currency conversion, no inferred hours. Closed/expired = `excluded`. Unknown freshness alone is not a reason to exclude. Public excerpts are condensed, so many state no skills; judge only from the text given.

## `expected_evidence_to_fill.csv` (redacted_real only, 79 rows over 16 jobs)
**expected_state** per required skill, from the candidate's resume: `supported` (explicitly mentioned in a project/experience entry), `partial` (only a related skill from `data/related_skills.json`), `unknown` (no evidence), `missing` (only if the candidate confirmed lacking it; none are confirmed).
**evidence_quote_or_bullet_id**: bullet id from `redacted_real.json` (e.g. `p1b1`) or a short quote; `none` for unknown/missing.

A query supports ranking metrics only with >= 10 eligible and >= 1 relevant (relevance >= 2) jobs.
