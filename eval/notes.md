## Reading the results

**Gate decisions.** All 530 compared pairs agree (label rows for j11 are skipped because it is merged into j01 and counted once). This is the weakest evidence in the report: the answer key for p02 and p07 was corrected after the code was written, and the key was written from posting text. Agreement shows the gates and the key follow the same rules; it does not show the rules are right.

**Ranking.** Per-query values are in the tables above. With 5 ranking-valid dev queries and 4 held-out queries, a difference of a few hundredths in a mean is within what one query can move. q02 is excluded from ranking (3 label-eligible jobs) but kept in the gate table. q10 is the weakest query for every ordering (it has only 4 relevant jobs among 21 eligible).

**Tuning outcome.** The dev grid's best point (required_heavy components, fit_weight 0.5) beat the defaults by 0.0129 mean dev nDCG@10 (5 queries), just over the 0.01 threshold, so the frozen file records that choice. On held-out, the frozen weights score lower than the defaults for the final ordering, driven mostly by q10. This is reported as it came out; the weights were not retuned. The dev gain and the held-out loss are both small and from very few queries, so neither should be read as a real effect.

**Evidence disagreements (10 of 79).** In 9 of them the code says `unknown` where the key says `partial` or `supported`; in 1 the code says `partial` where the key says `unknown`. Nothing was changed in the matcher or the key after seeing these numbers.

| rows | what the code does | what the key says | likely reason |
|---|---|---|---|
| p02/prompt engineering, p08/agentic ai | `unknown` | `supported` (bullets p2b2, p2b1) | The matcher found no alias or evidence pattern in those bullets. Looks like a real matcher gap. |
| p02/rag, p08/rag | `unknown` | `partial` via "retrieval" | `data/related_skills.json` has no rag/retrieval entry. |
| p02/rest api, j49/rest api | `unknown` | `partial` via FastAPI | no rest api entry in the related list. |
| p10/javascript | `unknown` | `partial` via transformers.js | no javascript entry in the related list. |
| j51/statistics | `unknown` | `partial` via McNemar test | no statistics entry in the related list. |
| j53/flask | `unknown` | `partial` via FastAPI | The list maps fastapi to flask but has no flask key, so the relation only works in one direction. |
| j46/node.js | `partial` via django | `unknown` | The list maps node.js to django; the key does not count it. |

## Labels that look wrong or conflict with a rule (for you to decide; none were edited)

- **Rule conflict, evidence key vs. matcher.** The plan says partial credit comes from the documented list `data/related_skills.json` only. Seven key rows (p02 rag, p02 rest api, p08 rag, p10 javascript, j49 rest api, j51 statistics, j53 flask) give `partial` for relations that are not in that list. Either the key is broader than the plan, or the list is missing entries. I did not choose.
- **j46 / node.js** is `unknown` in the key but the related list does list django as related to node.js. By the plan's rule the code is consistent and the key row is the odd one out.
- No relevance or eligibility label was found to be inconsistent with `docs/labelling_rules.md` during this run (all 530 eligibility labels agree with the gates, so no disagreement was available to inspect). I did not audit the relevance column row by row.
