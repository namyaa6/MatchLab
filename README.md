# MatchLab

Independent prototype: turn a natural-language job search into evidence-backed, reproducible recommendations. Not affiliated with, and does not integrate with, any job platform. Full spec: `MatchLab_Project_Specification.md`; build plan: `IMPLEMENTATION_PLAN.md`; status: `PROGRESS.md`.

**Status:** Phase 5b built. Screens: Discover, Skill gaps, Profile. Tailoring is a single flow: Job detail > Build tailored resume > edit > Save draft > Export PDF or Word. Built on Phase 4 (skill gaps, evidence-gated tailoring checks) and Phase 3 (persisted match records, profile refresh, freshness, resume parsing). See `PROGRESS.md`.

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
cd backend; python -m app.ingest                      # normalize fixtures, store canonical jobs
cd backend; python -m app.cli gate --query "paid AI internship" --candidate synth_a --show
cd backend; uvicorn app.main:app --port 8000   # GET /health, GET /candidates, POST /search
cd backend; python -m app.cli search --query "Python ML internship" --candidate synth_a --top 5 --explain --orderings
cd backend; python -m app.cli freshness [--now 2026-12-23T00:00:00Z --ttl 24]
cd backend; python -m app.cli resume --pdf ../data/private/resume.pdf     # parse + unchanged-original hash check
cd frontend; npm install; npm run dev; npx vitest run        # Discover page on :5173 (API on :8000)
$env:MATCHLAB_EMBEDDER="real"                # real|fallback|auto; tests force fallback
python scripts/build_fixtures.py            # regenerate fixtures; label CSVs are created only if missing, never overwritten
```

## Data
- 22 **public** records (`data/fixtures/jobs_public.json`): real official posting URLs with a retrieved date (2026-12-21), imported with `verified_by_user: true`. Excerpts are condensed from the official pages, not word for word. 6 of them are closed/expired and are kept as freshness test cases.
- 32 **synthetic** jobs (`data/fixtures/jobs_synthetic.json`, `example.invalid` URLs) covering the regression cases and giving enough eligible roles per query.
- Candidates: `synth_a`, `synth_b` (synthetic) and `redacted_real` (from a private resume kept in `data/private/`, which is git-ignored; contact details and links removed).
- A record is "public" only with a real URL, retrieved date and `verified_by_user: true` (`public_template.json` shows the format).

## Evaluation
Label files live in `data/labels/` (`relevance_to_fill.csv`, `expected_evidence_to_fill.csv`). Gate metrics use `expected_eligibility` from that file, never the system's own output. Query splits (6 dev, 4 held-out) are in `data/labels/queries.json`. Results are produced by `python -m evaluation.run_eval` (Phase 6); small samples are reported as such, and no uplift is claimed.

## Tailoring a resume
Open a job from Discover, press **Build tailored resume**, edit the page-shaped draft (text, bullets, sections, order), **Save draft**, then **Export PDF** or **Export Word**. The draft is stored apart from your profile (no profile revision) and the original resume file is never changed. There is no separate bullet-by-bullet Tailor page any more.

## Limitations
- **Prototype, sample data.** The jobs are synthetic or user-verified fixtures. Results say nothing about the wider market and make no promise about interviews or offers.
- **Contact header is stored only locally.** Your name, email, phone and links for a tailored resume are typed on the draft screen and kept only in the local SQLite database (git-ignored). They are never put in fixtures, tests, logs or the repository. Exported PDF/Word files are written to `data/private/exports/` (git-ignored) and also offered as a browser download.
- **Resume drafts follow a fixed section order** (skills, education, experience, projects, certifications) and use built-in PDF fonts, so the export looks like your resume's layout but is not a pixel copy of it. The page count in the editor is an estimate; the PDF export reports the real count. Word exports have no page count.
- **Tailoring never invents.** Every edit in the draft is checked by the tailoring validator (rule-based, language-model or typed by you): no new skills, numbers, employers or dates. Skills only named where the same project or role shows them. Your original resume file is never modified.
- **Company filters** need `data/fixtures/company_attributes.json`. The values in the sample file are invented for testing the filters.
- **No browser-level (rendered) tests** of the screens: the frontend tests cover logic and source checks, not pixels.

