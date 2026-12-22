/** Plain-language text for every reason code the server can send. Raw codes are never shown to people. */
export const REASONS: Record<string, string> = {
  // saved search preferences
  type_unknown: "The posting doesn't say what type of role it is.",
  type_mismatch: "It is a different type of role than the ones you chose.",
  company_unknown: "We don't have this company's details (size, funding, business model or customers), so we can't check this filter.",
  company_mismatch: "The company doesn't match your company filter.",
  not_confirmed_open: "We couldn't confirm the role is still open, and you asked to hide those.",
  // pay
  unpaid: "The posting says the role is unpaid.",
  pay_unknown: "The posting doesn't say whether the role is paid.",
  amount_unknown: "It is paid, but the amount isn't stated.",
  query_min_pay_incomplete: "Your minimum stipend has no currency or period yet, so it can't be compared.",
  currency_unknown: "The posting gives a stipend without a currency, so it can't be compared.",
  pay_not_comparable: "The stipend is in a different currency or period than your minimum. MatchLab doesn't convert.",
  below_min_pay: "The stipend is below your minimum.",
  range_straddles_min: "The stipend range spans your minimum, so it may or may not meet it.",
  // freshness
  closed: "The posting has been closed.",
  expired: "The application deadline has passed.",
  freshness_verified_active: "Checked and still open.",
  freshness_unknown: "We couldn't confirm that the posting is still open.",
  freshness_check_error: "The last check failed, so we can't say whether it is still open.",
  // type
  not_internship: "It isn't an internship.",
  // you vs the posting
  candidate_degree_level_missing: "Add your degree level to your profile so this can be checked.",
  degree_level_mismatch: "It asks for a different degree level than yours.",
  candidate_grad_year_missing: "The posting names graduation years, and your profile doesn't have yours yet.",
  grad_year_mismatch: "It is meant for a different graduation year than yours.",
  grad_year_not_stated: "The posting doesn't name a graduation year.",
  remote_region_excludes_candidate: "It is remote, but only for a region that doesn't include where you are.",
  // where
  remote_region_unknown: "It is remote, but the posting doesn't say which region it is open to.",
  remote_region_mismatch: "It is remote, but for a different region than the one you asked for.",
  not_remote: "It isn't a remote role.",
  not_in_city: "It isn't in the city you asked for.",
  location_unknown: "The posting doesn't say where the role is.",
  work_mode_unknown: "The posting doesn't say whether it is remote or on-site.",
  contradictory_work_mode: "The posting contradicts itself about remote versus on-site.",
  not_onsite: "It isn't an on-site role.",
  location_mismatch: "It doesn't match the place you asked for.",
  // when
  start_mismatch: "It starts in a different month than the one you asked for.",
  starts_before_availability: "It starts before you are available.",
  start_unknown: "The posting doesn't say when it starts.",
  start_not_stated: "The posting doesn't state a start date. This doesn't block it.",
};

export const FALLBACK_REASON = "It didn't pass one of the checks.";

export function reasonText(code: string): string {
  return REASONS[code] ?? FALLBACK_REASON;
}

/** {"grad_year_mismatch": 7} -> ["7 roles: It is meant for a different graduation year than yours."] */
export function reasonLines(counts: Record<string, number>): string[] {
  return Object.entries(counts).sort((a, b) => b[1] - a[1]).map(([c, n]) => `${n} role${n === 1 ? "" : "s"}: ${reasonText(c)}`);
}

export const uniqueReasons = (codes: string[]): string[] => [...new Set(codes.map(reasonText))];

/** Codes that only note something (never block). Shown in detail, not as warnings on cards. */
export const NOTE_ONLY = new Set(["grad_year_not_stated", "start_not_stated", "freshness_verified_active"]);
