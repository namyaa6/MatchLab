# MatchLab

[![ci](https://github.com/namyaa6/MatchLab/actions/workflows/ci.yml/badge.svg)](https://github.com/namyaa6/MatchLab/actions/workflows/ci.yml)

MatchLab is an independent prototype that turns a plain-words job search ("paid AI internship, remote within India") into a ranked list of internships, each with the evidence behind it. It first rules out jobs you cannot take (and says why), then scores the rest by how well your resume actually shows the skills the job asks for. All matching, evidence, skill-gap and resume-tailoring logic is rule-based and deterministic, and uses a local embedding model (all-MiniLM-L6-v2). No API key is needed and nothing is sent to an outside service at runtime; the only download is the embedding model on first run. That is a deliberate choice: it keeps the app free to run, private and reproducible. It is not affiliated with, and does not connect to, any job platform. Build plan: `IMPLEMENTATION_PLAN.md`; progress: `PROGRESS.md`; original spec: `MatchLab_Project_Specification.md`.

## Screenshots

Screens from the running app, using a sample profile and sample postings.

**1. Discover.** A search typed in plain words ("paid AI internship remote India"). Under "What we understood" the app lists what it read from the search (type, pay, location, company), each marked Suggested or Confirmed, with Confirm, Edit and Remove buttons.

![Discover: a plain-words search and the filters read from it, each with Confirm, Edit and Remove](docs/screenshots/01_discover.png)

**2. Results.** The roles that passed the confirmed filters, with the applied filters and counts of matches, roles that need a check and roles ruled out. Each card shows the company, location, pay, a fit label and score, and a "View details" button.

![Results: applied filters, match counts and the first three role cards](docs/screenshots/02_results.png)

**3. Job detail.** One role with a "Build tailored resume" button, its fit label and a score breakdown (required skills, project and experience alignment, and how the final ranking score is made).

![Job detail: fit label and score breakdown for one role](docs/screenshots/03_job_details.png)

**4. Requirements.** Each requirement of the role marked Supported, with the lines from the profile that back it (skills used in projects, the skills list, or a resume bullet). Below it, the confirmed constraints marked Met.

![Requirements: each requirement with the profile evidence behind it](docs/screenshots/04_requirements.png)

**5. Tailored resume editor.** A resume draft for the chosen role with a one-line tagline under the name, contact fields, and Summary and Technical skills sections that can be edited. A notice at the top says the draft was rebuilt, and the buttons are Save draft, Export PDF, Export Word, Reset whole draft, Start again from profile and Restore earlier version.

![Resume editor: a tailored draft with a tagline, a rebuilt-draft notice and the save, export and restore buttons](docs/screenshots/05_tailored_resume.png)

**6. Skill gaps.** Skills that the matched roles ask for and the profile does not show yet, with how many roles require each. It also shows how many requirements are backed by evidence and a "Confirmed missing" list.

![Skill gaps: skills the matched roles ask for that the profile does not show yet](docs/screenshots/06_skill_gaps.png)

**7. Profile.** The profile picker, a PDF upload box, a note about the original resume, and the "Your search" preferences (role categories and roles).

![Profile: profile picker, resume upload and search preferences](docs/screenshots/07_profile.png)

## The nine modules

| Module | What it does | Where |
|---|---|---|
| M1 Intent and gates | Reads the search, proposes filters, rules jobs in or out | `backend/app/services/intent.py`, `gates.py` |
| M2 Normalization | Turns posting text into structured fields; merges duplicates | `services/normalize.py`, `data/aliases.json` |
| M3 Retrieval | BM25 + embeddings + rank fusion over the jobs that passed the gates | `services/retrieve.py`, `embed.py` |
| M4 Matching | Evidence per required skill, fit score, explanations | `services/match.py`, `data/related_skills.json` |
| M5 Records and refresh | Stored match records; re-rank when the profile changes | `services/refresh.py`, `db.py` |
| M6 Freshness | Open / closed / unknown status for each posting | `services/freshness.py` |
| M8 Skill gaps | Which missing skills would unlock the most jobs | `services/gaps.py` |
| M11 Tailoring | Build, edit and export a tailored resume without inventing anything | `services/tailor.py`, `draft.py`, `export.py` |
| M15 Evaluation | Measures gates, ranking, evidence and extraction against an answer key | `backend/app/evaluation.py`, `eval/`, `docs/EVALUATION.md` |

The API is `backend/app/main.py`; the screens (Discover, Skill gaps, Profile, Resume builder) are in `frontend/src/pages/`.

## Quick start (Windows PowerShell)

Prerequisites (the versions this was tested with): Python 3.13 and Node 22.

First-run expectations: the first `pip install` downloads PyTorch and takes about 10 minutes on a normal connection. The first run downloads the 88 MB embedding model, and the first search takes about 40 seconds while it loads. The first search is slow only once; later searches are quick.

Backend:
```
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```
Run uvicorn **without `--reload`**.

Frontend (second terminal):
```
cd frontend
npm install
npm run dev
```
Open http://localhost:5173. No API key is needed.

Troubleshooting: if port 5173 is busy, close the other process; the backend only allows the frontend on 5173 (the dev server stops with an error instead of picking another port).

Embedder (`MATCHLAB_EMBEDDER`): when it is unset the app uses the real model (sentence-transformers all-MiniLM-L6-v2) if it can load it, and otherwise falls back to a fast stand-in and says which one ran. To force the fast stand-in set `MATCHLAB_EMBEDDER` to `fallback` (see Environment variables). Tests always use the stand-in.

Tests, from the repo root with the backend venv active:
```
pytest -q
cd frontend; npx vitest run; npm run build
```
The real-embedder test is skipped unless `MATCHLAB_TEST_REAL=1`.

Command line: `cd backend; python -m app.cli search --query "paid AI internship" --candidate synth_a --explain --orderings` (also `gate`, `freshness`, `resume`, `labels --check`, `eval`).

## How matching works

1. **Hard gates first.** Before any scoring, each job is checked against what you confirmed: graduation year, degree level, remote region, stipend (compared only in INR per month; no currency conversion and no guessed hours), and open or closed. Each job ends up *eligible*, *needs verification* (the posting does not say) or *excluded* (with the reason). A rule is never relaxed silently.
2. **Evidence per required skill.** Each required skill is *supported* (named in a project, experience or accepted skill), *partial* (only a related skill, from `data/related_skills.json`), *unknown* (no evidence), or *missing* (only if you confirmed you lack it). "Any one of" lists count as one requirement. A job with no extractable required skills shows "Insufficient information" and no score; a job with fewer than three is capped so it can never read "Strong".
3. **The score.** `final = 0.7 x fit + 0.3 x search-rank score`. The fit label (Strong, Good, Fair, Limited) comes from evidence only.
4. **Search stack.** BM25 keyword search and MiniLM embeddings each rank the eligible jobs; reciprocal rank fusion combines them.
5. **You confirm filters.** Suggested chips from your text do nothing until you confirm them. Saved preferences arrive already confirmed and are shown as such.

## Data

- **22 real postings** from official company pages (`data/fixtures/jobs_public.json`): real URL, retrieved date 2026-12-21, checked by the project owner. Excerpts are condensed, not word for word. Six are closed or expired and serve as freshness cases.
- **32 clearly marked sample postings** (`jobs_synthetic.json`, `example.invalid` URLs) covering the edge cases.
- **Company details** (`data/fixtures/company_attributes.json`, 44 companies): 14 real companies with a source link each; 30 sample companies whose values are invented and say so in their `source` field.
- **Candidates:** two synthetic (`synth_a`, `synth_b`) and `redacted_real`, a redacted version of a real resume. The real resume lives only in `data/private/`, which git ignores.

## Tailoring a resume

Open a job, press **Build tailored resume**, edit the page-shaped draft, **Save draft**, then **Export PDF** or **Export Word**. Nothing is invented: every edit passes the validator (no new skills, numbers, employers or dates; a skill goes on a bullet only if the same project or role shows it). Contact details are typed on the draft screen and kept only in the local database. The draft keeps the look of the resume you uploaded: its colours, fonts, headings, bullets and page bands are read from the PDF (style values only, never text) and stored with the profile; sample profiles use a built-in default look. What the draft carries is only what the profile holds: the resume's own Summary, skill categories, each project's "Skills used" list (reordered, never added to) and its own bold phrases; the tagline and location are optional fields you type yourself. Exports go to `data/private/exports/`, which git ignores, and the original resume file is never changed.

### Fonts and licences

The PDF export embeds **Inter** and **Montserrat** when a resume style names them (regular and bold; no italic file is shipped, so italic falls back to the upright face). Both are licensed under the SIL Open Font License 1.1. The static TTF files and their licence texts are in `backend/assets/fonts/`: Inter 4.1 from the official [rsms/inter](https://github.com/rsms/inter) release (`OFL-Inter.txt`) and Montserrat from the official [JulietaUla/Montserrat](https://github.com/JulietaUla/Montserrat) repository (`OFL-Montserrat.txt`). If a font file is missing or unreadable the PDF falls back to Helvetica. Word files only name the font (nothing is embedded): Word uses it when installed and falls back to Arial otherwise. Any other font in a resume style maps to the closest built-in PDF font.

## Evaluation

Commands to reproduce the numbers and the latest test counts: [`docs/EVIDENCE.md`](docs/EVIDENCE.md). Full tables, every disagreement and the method: [`docs/EVALUATION.md`](docs/EVALUATION.md). Raw numbers: `eval/results.json`. Run with the real embedder (all-MiniLM-L6-v2), evaluation date 2026-12-21, 10 queries (6 dev, 4 held-out), 53 unique jobs. Labels follow `docs/labelling_rules.md`.

Mean nDCG@10 (ranking-valid queries only: 5 dev, 4 held-out; q02 has too few eligible jobs):

| | BM25 only | + embeddings (RRF) | + evidence (final, default weights) |
|---|---|---|---|
| dev | 0.911 | 0.912 | 0.904 |
| held-out | 0.772 | 0.797 | 0.807 |

Other measures: eligibility gates agree with the answer key on 530 of 530 pairs; evidence states agree on 69 of 79 rows; field extraction agrees on every compared field.

What this does and does not show:
- **No ordering wins consistently.** The differences are a few hundredths on 4 to 5 queries and may be noise. No uplift is claimed.
- **Gate agreement is a consistency check, not an independent test.** The answer key was written from the posting text, and part of it (p02 and p07) was corrected after the code was written.
- **Tuning experiment.** Dev-only tuning chose different weights (`eval/frozen_weights.json`; dev nDCG@10 0.917 vs 0.904), but on held-out they scored lower (0.767 vs 0.807). The app therefore keeps the default weights; the file is an experiment, not a setting.

## Continuous integration

Every push and pull request to `main` runs three jobs (`.github/workflows/ci.yml`; read-only permissions, no secrets, older runs of the same branch are cancelled):
- **backend:** installs `backend/requirements.txt` and runs the full pytest with the fast stand-in embedder (`MATCHLAB_EMBEDDER=fallback`). Tests that need the private resume skip themselves.
- **frontend:** `npm ci`, one vitest run, and the production build.
- **repo-hygiene:** `scripts/check_repo_clean.py` fails if a tracked file is private or secret (anything under `data/private/`, `.db`/`.sqlite` files, `.env` files other than `.env.example`, exported resumes, key-like strings, or an email address outside `example.invalid`, `example.com` and one fixed example Gmail placeholder). It prints the file and rule, never the matched text.

The same checks locally, from the repo root (PowerShell; the backend venv active):
```
$env:MATCHLAB_EMBEDDER="fallback"; python -m pytest -q
cd frontend; npm ci; npx vitest run; npm run build; cd ..
python scripts/check_repo_clean.py
```
The real-embedder test has its own workflow, `real-embedder.yml`, which only runs when you start it by hand (Actions tab, "Run workflow"). Locally: `$env:MATCHLAB_TEST_REAL="1"; python -m pytest -q tests/test_retrieve.py::test_real_embedder_loads_and_is_semantic`.

Live deployment is not set up yet; the app is designed to run locally.

## Environment variables

The app never reads a `.env` file. Set variables in the shell before starting the backend:

- PowerShell: `$env:MATCHLAB_EMBEDDER="fallback"`
- macOS/Linux: `export MATCHLAB_EMBEDDER=fallback`

`.env.example` is only a reference list of the variables (it is not loaded). All are optional:

| Variable | Meaning |
|---|---|
| `MATCHLAB_EMBEDDER` | `real`, `fallback` or `auto` (unset = auto: the real model if it loads, else the fast stand-in) |
| `MATCHLAB_DB` | location of the local SQLite database (default `backend/matchlab.db`) |
| `MATCHLAB_EXPORTS_DIR` | where exported resumes go (default `data/private/exports`) |
| `MATCHLAB_FRESHNESS_TTL_HOURS` | how long a freshness check counts as current (default 24) |

No key or secret is needed to run, test or build MatchLab.

## Limitations

- Prototype data: results say nothing about the wider job market and promise nothing about interviews or offers.
- The stemmer is a tiny suffix stemmer, so some word forms will not match.
- Match records are stored only for the jobs on the shown page and for needs-verification hits, not for every job.
- The rule for job-aggregator pages was tested only on a modified copy of a posting.
- Three tests were changed because their assumptions were wrong.
- Evidence: 10 of 79 rows disagree with the key. In 9 the code says "unknown" where the key says partial or supported (p02 rag, p02 prompt engineering, p02 rest api, p08 rag, p08 agentic ai, p10 javascript, j49 rest api, j51 statistics, j53 flask); in 1 (j46 node.js) the code says partial and the key says unknown. See `docs/EVALUATION.md`.
- The related-skills list is the only source of partial credit, so relations it lacks count as unknown.
- Location text is parsed only in the form "X or remote"; use the **Cities** preference for "in Pune".
- Availability is stored as a month. Job types are Internship, Full-time and Contract only.
- If you remove a text chip, a saved preference of the same kind comes back only on the next **Read my search**.
- Resume page counts in the editor are estimates; only the PDF export gives the exact count.
- No rendered-screen tests: the frontend tests cover logic, not pixels.
- Edits that add emoji or HTML to a tailored bullet are refused as unsupported new content, by design.
- The frontend was only checked on Windows locally; CI covers Ubuntu for the tests and the build.
- The "Insufficient information" case (a job with no extractable required skills) is covered by unit tests only.
- No language model is used. `backend/app/services/llm.py` holds an unused optional extension point (`NullProvider`); nothing calls a model today.
