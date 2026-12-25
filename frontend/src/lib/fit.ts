import type { MatchRecord, RequirementMatch } from "../types/api";

export interface Tally { supported: number; partial: number; missing: number; unknown: number; total: number }

export function tally(ms: RequirementMatch[], category?: "required" | "preferred"): Tally {
  const rows = ms.filter((m) => !category || m.category === category);
  const t: Tally = { supported: 0, partial: 0, missing: 0, unknown: 0, total: rows.length };
  rows.forEach((m) => { t[m.state] += 1; });
  return t;
}

const plural = (n: number, w: string) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** One sentence on why the fit label is what it is, from the stored requirement states only. */
export function fitReason(r: MatchRecord): string {
  if (r.fit === null) return "No required skills could be read from this posting, so there is no fit score.";
  const t = tally(r.requirement_matches, "required");
  const bits = [`${t.supported} of ${plural(t.total, "required requirement")} backed by your evidence`];
  if (t.partial) bits.push(`${t.partial} only partly (a related skill)`);
  if (t.missing) bits.push(`${t.missing} you said you don't have`);
  if (t.unknown) bits.push(`${t.unknown} not evidenced yet`);
  let s = `${r.fit_label}: ${bits.join(", ")}.`;
  if (r.limited_requirement_info) s += " The posting lists very few requirements, so the fit is capped and can't be Strong.";
  return s;
}

/** Short line for a result card: "N of M required requirements backed by your evidence", plus "K not evidenced yet" only if K > 0. */
export function cardSummary(r: MatchRecord): string {
  if (r.fit === null) return "The posting lists no required skills, so we can't score it.";
  const t = tally(r.requirement_matches, "required");
  const base = `${t.supported} of ${t.total} required requirement${t.total === 1 ? "" : "s"} backed by your evidence.`;
  return t.unknown > 0 ? `${base} ${t.unknown} not evidenced yet.` : base;
}

/** Explanation lines for the detail view without the ones shown elsewhere (the label badge, per-requirement lines). */
export function explanationLines(lines: string[], r: MatchRecord): string[] {
  return lines.filter((l) => !l.startsWith("Fit label:") && !r.requirement_matches.some((m) => m.explanation === l));
}

export const COMPONENT_NAMES: Record<string, string> = {
  required: "Required skills", preferred: "Preferred skills", project_alignment: "Project and experience alignment", soft_preference: "Role-word match",
};

/** The two numbers on a card, in the same words as Job detail ("Fit (from your evidence)", "Final ranking score"). Display only. */
export const SCORE_HELP = "Fit comes from your evidence. Ranking adds how well the search matches, and sets the order.";
export function scoreLine(r: Pick<MatchRecord, "fit" | "score">): string | null {
  if (r.score === null || r.score === undefined) return null;
  return r.fit === null || r.fit === undefined ? `Ranking ${r.score.toFixed(2)}` : `Fit ${r.fit.toFixed(2)} \u00b7 Ranking ${r.score.toFixed(2)}`;
}
