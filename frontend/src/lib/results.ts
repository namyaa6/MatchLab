/** "15 matches, 8 need a check, 30 ruled out" */
export const countsLine = (d: { eligible_count: number; needs_verification_count: number; excluded_count: number }): string =>
  `${d.eligible_count} match${d.eligible_count === 1 ? "" : "es"}, ${d.needs_verification_count} need${d.needs_verification_count === 1 ? "s" : ""} a check, ${d.excluded_count} ruled out`;
