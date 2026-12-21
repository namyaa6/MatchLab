# MatchLab

Independent prototype: turn a natural-language job search into evidence-backed, reproducible recommendations. Not affiliated with, and does not integrate with, any job platform. Full spec: `MatchLab_Project_Specification.md`; build plan: `IMPLEMENTATION_PLAN.md`; status: `PROGRESS.md`.

**Status:** Phase 0 (setup, schemas, fixtures, blank label files). No search yet.

## Setup (Windows PowerShell)
```
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```
No API key is needed. `GEMINI_API_KEY` is optional and unused until a later phase.

## Commands
```
pytest -q                                   # from repo root
cd backend; python -m app.cli validate-fixtures
cd backend; python -m app.cli labels --check
cd backend; uvicorn app.main:app --port 8000   # GET /health
python scripts/build_fixtures.py            # regenerate fixtures and blank label files (refuses to overwrite filled labels)
```

## Data
- 22 **public** records (`data/fixtures/jobs_public.json`): real official posting URLs with a retrieved date (2026-12-21), imported with `verified_by_user: true`. Excerpts are condensed from the official pages, not word for word. 6 of them are closed/expired and are kept as freshness test cases.
- 18 **synthetic** edge cases (`data/fixtures/jobs_synthetic.json`, `example.invalid` URLs) so every regression case stays covered.
- Candidates: `synth_a`, `synth_b` (synthetic) and `redacted_real` (from a private resume kept in `data/private/`, which is git-ignored; contact details and links removed).
- A record is "public" only with a real URL, retrieved date and `verified_by_user: true` (`public_template.json` shows the format).

## Evaluation
Label files live in `data/labels/` (`relevance_to_fill.csv`, `expected_evidence_to_fill.csv`). Gate metrics use `expected_eligibility` from that file, never the system's own output. Query splits (6 dev, 4 held-out) are in `data/labels/queries.json`. Results are produced by `python -m evaluation.run_eval` (Phase 6); small samples are reported as such, and no uplift is claimed.
