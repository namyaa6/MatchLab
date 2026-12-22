# MatchLab: instructions for Claude

Read first: `MatchLab_Project_Specification.md` (spec) and `IMPLEMENTATION_PLAN.md` (approved plan, overrides the spec where they differ). Track state in `PROGRESS.md`.

## Rules
- Work one phase at a time. At the end of a phase STOP, show checkpoint results, and wait. Never start the next phase or commit without the user's confirmation.
- App must work with no `GEMINI_API_KEY`. Tests must be deterministic and offline (fallback embedder, fixtures, mocked HTTP).
- Never invent data: no fabricated public postings (a `public` record needs real URL + retrieved date + `verified_by_user`), no invented labels. Relevance, expected_eligibility and expected-evidence files are supplied externally: never fill, guess or pre-populate them. Gate metrics use the label file, not system output.
- Unknown stays unknown. A skill is `missing` only if the user confirmed lacking it; otherwise `unknown`. No currency conversion, no inferred hours or salaries. Never silently relax a hard constraint.
- "Any one of" skill lists are stored as structured `required_skill_groups` (each group counts as ONE requirement), never as separate mandatory skills. Follow `docs/labelling_rules.md` for gate behaviour; if it conflicts with the plan or spec, report it instead of choosing.
- Job with no extractable required skills => "Insufficient information", score null. Fewer than 3 required skills => fit capped at 0.79 before label and rank, with "limited requirement info" flag.
- `final_score = 0.7*fit + 0.3*rrf_norm` (fit 0-1; rrf_norm=1 if pool degenerate). Fit label is evidence-only. Tune weight on dev queries only, freeze before held-out.
- Final evaluation must use the real sentence-transformers model and record which embedder ran.
- Tailoring may add skill S to bullet B only if evidence for S shares B's project/role (`parent_id`).
- No secrets, real resumes or personal contact details in git. Real resumes live in `data/raw/` (ignored).
- Don't claim uplift, hire probability, or market-wide coverage. Report sample sizes.

## Layout / commands
Backend `backend/app`, tests `tests/`, data `data/`, scripts `scripts/`. Run `pytest -q` from repo root using `backend/.venv`. CLI: `cd backend && python -m app.cli ...`.
Windows + PowerShell/Git Bash.
