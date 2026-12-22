# Labelling rules

## Relevance (0-3)
Judged on how well the role matches what the query asks for. Eligibility is not counted.
3 = direct match, 2 = strongly related, 1 = loosely related, 0 = unrelated.
Closed postings with no description are judged on title only.

## Eligibility
- excluded: closed or expired; not an internship; degree level or graduation year does not match;
  remote region excludes India; job starts before the candidate is available; fails a stated query constraint.
- needs_verification: a query constraint depends on something the posting does not state
  (pay, amount, currency, work mode, remote region) or states contradictorily, or a pay range straddles the minimum.
- eligible: everything else. Unknown or unchecked freshness does not exclude.
- excluded takes priority over needs_verification.

## Query constraints
- "paid" and "not unpaid": pay must be stated as paid.
- "stipend at least N": compared only in INR per month.
- "remote within India" / "Bengaluru or remote" / "Pune or remote": applied as written.
- "starting January" (q02): a stated start other than January 2027 is excluded; an unstated start is needs_verification (spec: unknown mandatory constraints are never silently relaxed).
- "available from January" (q10): only a start before the candidate's availability is excluded.

## Duplicates
j11 duplicates j01 and is counted once. p08 and p13 are separate postings.

## Evidence states
supported = stated in a project, experience, or accepted skills list. partial = related evidence only.
unknown = no evidence. missing is used only when the candidate confirms it.
