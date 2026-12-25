# Evidence: how to reproduce and show the results

Everything below is read from files in this repository or printed by a command. Nothing in the tables was typed by hand: the evaluation table is the output of `python -m app.cli report`, which reads `eval/results.json`.

## Where the results and reports are

| what | where |
|---|---|
| committed evaluation numbers (raw) | `eval/results.json` |
| weights chosen on the dev queries and recorded | `eval/frozen_weights.json` |
| notes on the evaluation run | `eval/notes.md` |
| evaluation report with every table and disagreement (generated from `eval/results.json`) | `docs/EVALUATION.md` |
| labelling rules the answer key follows | `docs/labelling_rules.md` |
| the answer key (relevance, eligibility, expected evidence) | `data/labels/` (supplied by the project owner, never edited by the code) |
| automated tests on every push | `.github/workflows/ci.yml` (stand-in embedder, offline). The run logs are on the repository's GitHub **Actions** tab; they are not stored in the repo. |
| real-embedder test (manual only) | `.github/workflows/real-embedder.yml` |
| test counts over time | `PROGRESS.md` |

## Commands (Windows PowerShell, from the repository root)

```powershell
# one-time: use the project's virtual environment
backend\.venv\Scripts\Activate.ps1
```

**1. Backend tests, the way CI runs them (fast, offline, stand-in embedder).** Prints one dot per test and a last line like `482 passed, 1 skipped`.

```powershell
$env:MATCHLAB_EMBEDDER = "fallback"
python -m pytest -q
```

**2. Backend tests with the real sentence-transformers model.** Needs the model downloaded once. The test that is skipped in step 1 now runs, so the last line has no "skipped".

```powershell
Remove-Item Env:MATCHLAB_EMBEDDER -ErrorAction SilentlyContinue
$env:MATCHLAB_TEST_REAL = "1"
python -m pytest -q
Remove-Item Env:MATCHLAB_TEST_REAL
```

**3. Frontend tests and production build.** Prints `Test Files ... passed` and `Tests ... passed`, then `built in ...`.

```powershell
cd frontend
npx vitest run
npm run build
cd ..
```

**4. The committed evaluation numbers.** Read-only. Prints the two tables shown below, straight from `eval/results.json`.

```powershell
cd backend
python -m app.cli report
```

**5. Check the committed numbers against a fresh run.** Runs the whole evaluation again with the real embedder into a temporary folder (about two minutes), then prints `fresh run == committed eval/results.json: IDENTICAL` or `DIFFERENT` (exit code 1). It writes nothing in `eval/` or `docs/`.

```powershell
python -m app.cli report --check
cd ..
```

**6. Repository hygiene.** Prints `repo check: clean` when no secrets, personal contact details or private files are tracked or about to be.

```powershell
python scripts/check_repo_clean.py --untracked
```

## Committed evaluation numbers

Printed by `python -m app.cli report` from `eval/results.json`:

| item | committed value |
|---|---|
| embedder | all-MiniLM-L6-v2 6.3.0 (real=True) |
| evaluation date | 2026-12-21 |
| unique jobs / queries | 53 / 10 (dev 6, held-out 4) |
| gate decisions agreeing with the label file | 530 of 530 = 1.000 |
| evidence states agreeing with the expected-evidence file | 69 of 79 = 0.873 |
| normalised fields agreeing | 1.000 |
| frozen weights | switched to required_heavy / fit_weight 0.5: gain 0.0129 (the app's own defaults stay at fit 0.7) |

| split | weights | ordering | ranking-valid queries | mean nDCG@10 | mean P@5 |
|---|---|---|---|---|---|
| dev | defaults | bm25 | 5 | 0.911 | 0.76 |
| dev | defaults | rrf | 5 | 0.912 | 0.76 |
| dev | defaults | final | 5 | 0.904 | 0.72 |
| dev | frozen | bm25 | 5 | 0.911 | 0.76 |
| dev | frozen | rrf | 5 | 0.912 | 0.76 |
| dev | frozen | final | 5 | 0.917 | 0.76 |
| heldout | defaults | bm25 | 4 | 0.772 | 0.70 |
| heldout | defaults | rrf | 4 | 0.797 | 0.70 |
| heldout | defaults | final | 4 | 0.807 | 0.65 |
| heldout | frozen | bm25 | 4 | 0.772 | 0.70 |
| heldout | frozen | rrf | 4 | 0.797 | 0.70 |
| heldout | frozen | final | 4 | 0.767 | 0.70 |

nDCG@10 and P@5 are averaged over the ranking-valid queries only (at least 10 label-eligible jobs and at least one relevant job). The three orderings are BM25 only (`bm25`), hybrid retrieval (`rrf`) and hybrid plus evidence (`final`).

## Latest test results (2026-12-25)

| check | result |
|---|---|
| backend, stand-in embedder (`MATCHLAB_EMBEDDER=fallback`, as CI runs it) | 482 passed, 1 skipped |
| backend, real embedder (`MATCHLAB_TEST_REAL=1`) | 483 passed, 0 skipped |
| frontend (`vitest`) | 140 passed in 15 files |
| production build | built successfully |
| `python -m app.cli report --check` | fresh run identical to the committed `eval/results.json` |
| `scripts/check_repo_clean.py --untracked` | clean |

These counts were captured on that date. Re-run commands 1 to 6 for current numbers; `PROGRESS.md` keeps earlier counts.

## What this does and does not show

It shows that the results are reproducible: the same fixtures, labels and embedder give exactly the same committed numbers on a fresh run, and the tests that guard the rules (no invented skills, no currency conversion, unknown stays unknown) pass.

It does not show that the matching works well in general. The evaluation set is small and labelled by the project owner: 10 queries, 53 unique jobs (22 public postings recorded as fixtures and 31 unique synthetic ones written to cover edge cases; a 32nd synthetic record, j11, duplicates j01 and is merged), and answer keys written from the posting text. Six queries are dev (used for choosing weights) and four are held-out; with 5 and 4 ranking-valid queries, a difference of a few hundredths in a mean is within what a single query can move. Query q02 is kept in the gate table but excluded from ranking (only 3 label-eligible jobs). Gate agreement (530 of 530) shows the code and the key follow the same written rules; it does not show the rules are right, and part of the key (p02 and p07) was corrected after the code was written. Evidence agreement is 69 of 79 rows; the 10 disagreements are listed in `docs/EVALUATION.md` and were not "fixed" by changing the key or the matcher.

The weights found on the dev queries are recorded in `eval/frozen_weights.json`, but they were not adopted: on the held-out queries they score lower than the defaults for the final ordering (see the table), so the app keeps its default weights. The report shows this as it came out and the weights were not retuned.

It makes no claim about uplift, interview or hire probability, or coverage of the job market. The postings are a fixed fixture set, not a live feed.
